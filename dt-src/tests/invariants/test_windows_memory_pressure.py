"""Keep Windows working sets hot during host pressure without weakening hard recovery."""

from dataclasses import replace
from unittest.mock import Mock

import pytest

from deeptutor.runtime import resource_guard as guard
from deeptutor.services.rag.memory_governor import governor
from deeptutor.services.rag.pipelines.native import rerank


def _host_pressure(rss_mb: int) -> guard.HostMemorySample:
    return guard.HostMemorySample(
        total_phys_bytes=16 * guard.GB,
        avail_phys_bytes=512 * guard.MB,
        avail_commit_bytes=4 * guard.GB,
        macos_vm_pressure=None,
        python_rss_bytes=rss_mb * guard.MB,
        tree_private_bytes=None,
        cgroup_utilization=None,
    )


@pytest.mark.parametrize(
    ("platform", "rss_mb", "high_water_mb", "aggressive"),
    [
        ("win32", 210, 512, False),
        ("win32", 511, 512, False),
        ("win32", 512, 512, True),
        ("win32", 210, 192, True),
        ("win32", 0, 512, True),
        ("linux", 210, 512, True),
    ],
)
def test_critical_host_pressure_preserves_pause_and_cache_eviction(
    monkeypatch, platform, rss_mb, high_water_mb, aggressive
):
    memory = guard.ResourceGuard()
    sample = _host_pressure(rss_mb)
    release, sweep, clear, notify = Mock(), Mock(), Mock(), Mock()
    monkeypatch.setattr(guard, "sys", Mock(platform=platform))
    monkeypatch.setenv("LUCERN_RSS_HIGH_WATER_MB", str(high_water_mb))
    monkeypatch.setattr(guard, "release_unused_memory", release)
    monkeypatch.setattr(governor, "sweep", sweep)
    monkeypatch.setattr(rerank, "clear_reranker_cache", clear)
    memory.add_transition_callback(notify)

    assert memory.evaluate(sample, now=0) == guard.NORMAL
    release.assert_not_called()
    assert memory.evaluate(sample, now=3) == guard.CRITICAL
    assert memory.evaluate(sample, now=8) == guard.CRITICAL
    assert memory.is_background_paused()
    with pytest.raises(guard.MemoryCriticalError):
        memory.reject_if_critical()
    sweep.assert_called_once_with(mode="clear")
    clear.assert_called_once_with()
    notify.assert_called_once_with(guard.CRITICAL)
    release.assert_called_once_with(aggressive=aggressive)


@pytest.mark.parametrize("level", [guard.PRESSURE, guard.CRITICAL])
def test_first_pressure_does_not_load_unused_retrieval_caches(monkeypatch, level):
    import builtins
    import sys

    imports = []
    original = builtins.__import__

    def observe(name, *args, **kwargs):
        if name.startswith("deeptutor.services.rag"):
            imports.append(name)
            raise ImportError("Retrieval has not been used")
        return original(name, *args, **kwargs)

    memory = guard.ResourceGuard()
    release = Mock()
    notify = Mock()
    memory.add_transition_callback(notify)
    monkeypatch.setattr(guard, "release_unused_memory", release)
    with monkeypatch.context() as patch:
        patch.delitem(sys.modules, "deeptutor.services.rag.memory_governor", raising=False)
        patch.delitem(sys.modules, "deeptutor.services.rag.pipelines.native.rerank", raising=False)
        patch.setattr(builtins, "__import__", observe)
        assert memory.trigger_external_pressure(level) == level
    assert imports == []
    assert memory.is_background_paused()
    notify.assert_called_once_with(level)
    release.assert_called_once_with(aggressive=level == guard.CRITICAL)


def test_moderate_pressure_evicts_already_loaded_caches(monkeypatch):
    memory = guard.ResourceGuard()
    release, sweep, clear = Mock(), Mock(), Mock()
    monkeypatch.setattr(guard, "release_unused_memory", release)
    monkeypatch.setattr(governor, "sweep", sweep)
    monkeypatch.setattr(rerank, "clear_reranker_cache", clear)
    memory.trigger_external_pressure(guard.PRESSURE)
    sweep.assert_called_once_with(mode="half")
    clear.assert_not_called()
    release.assert_called_once_with(aggressive=False)


def test_explicit_renderer_pressure_never_reuses_a_stale_small_rss(monkeypatch):
    memory = guard.ResourceGuard()
    release = Mock()
    monkeypatch.setattr(guard, "sys", Mock(platform="win32"))
    monkeypatch.setattr(guard, "release_unused_memory", release)
    monkeypatch.setattr(governor, "sweep", Mock())
    monkeypatch.setattr(rerank, "clear_reranker_cache", Mock())
    sample = replace(_host_pressure(200), avail_phys_bytes=5 * guard.GB)
    assert memory.evaluate(sample, now=0) == guard.NORMAL
    assert memory.trigger_external_pressure(guard.CRITICAL) == guard.CRITICAL
    release.assert_called_once_with(aggressive=True)
