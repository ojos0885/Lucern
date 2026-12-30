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
    drain = Mock()
    monkeypatch.setitem(
        guard.loaded_modules,
        "deeptutor.services.storage.sqlite_conn",
        Mock(close_thread_local_connections=drain),
    )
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
    assert drain.call_count == int(aggressive)


@pytest.mark.parametrize("level", [guard.PRESSURE, guard.CRITICAL])
def test_first_pressure_does_not_load_unused_retrieval_caches(monkeypatch, level):
    import builtins
    import sys

    imports = []
    original = builtins.__import__

    def observe(name, *args, **kwargs):
        if name.startswith(("deeptutor.services.rag", "deeptutor.services.storage.sqlite_conn")):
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
        patch.delitem(sys.modules, "deeptutor.services.storage.sqlite_conn", raising=False)
        patch.setattr(builtins, "__import__", observe)
        assert memory.trigger_external_pressure(level) == level
    assert imports == []
    assert memory.is_background_paused()
    notify.assert_called_once_with(level)
    release.assert_called_once_with(aggressive=level == guard.CRITICAL)


@pytest.mark.parametrize("blocking_step", ["sweep", "reclaim", "callback"])
def test_pressure_cleanup_allows_other_threads_to_read_state(monkeypatch, blocking_step):
    import threading

    memory = guard.ResourceGuard()
    entered, inspected = threading.Event(), threading.Event()
    levels = []
    completed = []

    def inspect_from_worker():
        if entered.wait(3):
            levels.append(memory.status_snapshot()["level"])
            inspected.set()

    def unload(*args, **kwargs):
        # A model can hold its own lock while consulting the guard. An unload
        # waiting for that worker must not also hold the guard's state lock.
        entered.set()
        completed.append(inspected.wait(1))

    monkeypatch.setattr(governor, "sweep", unload if blocking_step == "sweep" else Mock())
    monkeypatch.setattr(
        guard, "release_unused_memory", unload if blocking_step == "reclaim" else Mock()
    )
    if blocking_step == "callback":
        memory.add_transition_callback(unload)
    worker = threading.Thread(target=inspect_from_worker)
    worker.start()
    try:
        assert memory.trigger_external_pressure(guard.PRESSURE) == guard.PRESSURE
    finally:
        worker.join(4)
    assert not worker.is_alive()
    assert levels == [guard.PRESSURE]
    assert completed == [True]


def test_suspend_during_eviction_is_published_before_unload_finishes(monkeypatch):
    import threading

    memory = guard.ResourceGuard()
    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    started, finish = threading.Event(), threading.Event()
    seen = []

    def sweep(*, mode):
        started.set()
        finish.wait(3)

    monkeypatch.setattr(governor, "sweep", sweep)
    monkeypatch.setattr(rerank, "clear_reranker_cache", Mock())
    memory.add_transition_callback(seen.append)
    worker = threading.Thread(target=memory.trigger_external_pressure, args=(guard.PRESSURE,))
    worker.start()
    try:
        assert started.wait(2)
        assert memory.on_power_suspend() == memory.level == guard.SUSPENDED
        assert seen == []
    finally:
        finish.set()
        worker.join(4)
    assert not worker.is_alive()
    assert seen == [guard.PRESSURE, guard.SUSPENDED]
    assert memory.on_power_resume(_host_pressure(256)) == guard.CRITICAL
    assert seen[-1] == guard.CRITICAL


def test_nested_pressure_notifications_are_delivered_in_transition_order(monkeypatch):
    memory = guard.ResourceGuard()
    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    monkeypatch.setattr(governor, "sweep", Mock())
    monkeypatch.setattr(rerank, "clear_reranker_cache", Mock())
    seen = []

    def escalate(level):
        if level == guard.PRESSURE:
            memory.trigger_external_pressure(guard.CRITICAL)

    memory.add_transition_callback(escalate)
    memory.add_transition_callback(seen.append)
    level = memory.trigger_external_pressure(guard.PRESSURE)
    assert seen == [guard.PRESSURE, guard.CRITICAL]
    assert level == memory.level == guard.CRITICAL
    assert memory.status_snapshot()["transitions"] == 2


def test_stop_cancels_paused_worker_even_if_the_guard_restarts(monkeypatch):
    from concurrent.futures import CancelledError, ThreadPoolExecutor
    import threading

    memory = guard.ResourceGuard(sampler=lambda _: _host_pressure(210))
    memory.on_power_suspend()
    entered = threading.Event()
    wait = memory._cond.wait

    def observe_wait(*args, **kwargs):
        entered.set()
        return wait(*args, **kwargs)

    monkeypatch.setattr(memory._cond, "wait", observe_wait)
    with ThreadPoolExecutor(max_workers=1) as executor:
        blocked = executor.submit(memory.wait_background_slot_sync, poll_interval=30)
        try:
            assert entered.wait(2)
            # Make the old waiter observe the stop only after the restart.
            with memory._cond:
                memory.stop()
                memory.start()
            with pytest.raises(CancelledError):
                blocked.result(timeout=1)
            assert memory.wait_background_slot_sync(timeout=0) is False
        finally:
            memory.on_power_resume(replace(_host_pressure(220), avail_phys_bytes=8 * guard.GB))
            memory.stop()


@pytest.mark.asyncio
async def test_stop_interrupts_an_async_wait_without_polling_or_resuming_work():
    import asyncio

    memory = guard.ResourceGuard(sampler=lambda _: _host_pressure(210))
    memory.on_power_suspend()
    resumed = []

    async def parse_page():
        await memory.wait_background_slot(poll_interval=30)
        resumed.append(True)

    pages = [asyncio.create_task(parse_page()) for _ in range(4)]
    try:
        await asyncio.sleep(0)
        pages[0].cancel()
        await asyncio.to_thread(memory.stop)
        memory.start()
        _, pending = await asyncio.wait(pages, timeout=1)
        assert not pending
        assert all(page.cancelled() for page in pages)
        assert resumed == []
        assert not await memory.wait_background_slot(timeout=0)
        assert not memory._async_waiters
    finally:
        for page in pages:
            page.cancel()
        await asyncio.gather(*pages, return_exceptions=True)
        memory.stop()


@pytest.mark.asyncio
async def test_normal_memory_notification_wakes_waiters_before_the_next_poll():
    import asyncio

    memory = guard.ResourceGuard()
    memory.on_power_suspend()
    waiting = asyncio.create_task(memory.wait_background_slot(poll_interval=30))
    await asyncio.sleep(0)
    sample = replace(_host_pressure(220), avail_phys_bytes=8 * guard.GB)
    assert await asyncio.to_thread(memory.on_power_resume, sample) == guard.NORMAL
    assert await asyncio.wait_for(waiting, timeout=1)
    assert not memory._async_waiters


@pytest.mark.asyncio
async def test_paused_waiter_timeout_and_cancellation_release_the_event_loop():
    import asyncio

    memory = guard.ResourceGuard()
    memory.on_power_suspend()
    assert not await memory.wait_background_slot(timeout=0.01)
    assert not memory.wait_background_slot_sync(timeout=0.01)
    page = asyncio.create_task(memory.wait_background_slot())
    await asyncio.sleep(0)
    assert memory._async_waiters
    page.cancel()
    with pytest.raises(asyncio.CancelledError):
        await page
    assert not memory._async_waiters
    memory.stop()


def test_guard_does_not_retain_retired_llama_supervisors(monkeypatch):
    import gc
    import weakref

    from deeptutor.services.llm import local_llama_supervisor as llama

    memory = guard.ResourceGuard()
    monkeypatch.setattr(llama, "get_resource_guard", lambda: memory)
    retired = []
    for _ in range(16):
        supervisor = llama.LocalLlamaSupervisor()
        retired.append(weakref.ref(supervisor))
        supervisor.close_hooks()
        del supervisor
    gc.collect()
    assert sum(owner() is not None for owner in retired) == 0
    assert not memory._critical_callbacks


def test_pressure_callbacks_keep_free_functions_and_only_live_bound_methods():
    import gc

    memory = guard.ResourceGuard()
    events = []

    class Model:
        def __init__(self, name):
            self.name = name

        def unload(self, level):
            events.append((self.name, level))

    live, retired = Model("live"), Model("retired")
    memory.add_transition_callback(live.unload)
    memory.add_transition_callback(retired.unload)
    memory.add_transition_callback(lambda level: events.append(("function", level)))
    memory.add_transition_callback(events.append)
    del retired
    gc.collect()
    assert memory.on_power_suspend() == guard.SUSPENDED
    assert events == [("live", guard.SUSPENDED), ("function", guard.SUSPENDED), guard.SUSPENDED]
    del live
    assert len(memory._critical_callbacks) == 2


def test_pressure_dispatch_tolerates_an_owner_retired_by_an_earlier_callback():
    calls = []

    class Model:
        def unload(self, level):
            calls.append(level)

    class Slotted:
        __slots__ = ()

        def unload(self, level):
            calls.append(("slotted", level))

    memory = guard.ResourceGuard()
    models = [Model()]
    memory.add_transition_callback(lambda level: models.clear())
    memory.add_transition_callback(models[0].unload)
    memory.add_transition_callback(Slotted().unload)
    memory.on_power_suspend()
    assert calls == [("slotted", guard.SUSPENDED)]


@pytest.mark.parametrize(
    ("initial", "recovered"),
    [(guard.CRITICAL, guard.PRESSURE), (guard.PRESSURE, guard.NORMAL)],
)
def test_missing_capacity_breaks_the_memory_recovery_hold(monkeypatch, initial, recovered):
    memory = guard.ResourceGuard()
    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    monkeypatch.setattr(governor, "sweep", Mock())
    monkeypatch.setattr(rerank, "clear_reranker_cache", Mock())
    healthy = replace(_host_pressure(220), avail_phys_bytes=8 * guard.GB)
    missing = guard.HostMemorySample(None, None, None, None, 200 * guard.MB, None, None)
    assert memory.trigger_external_pressure(initial) == initial
    assert memory.evaluate(healthy, now=0) == initial
    assert memory.evaluate(missing, now=24) == initial
    assert memory.evaluate(missing, now=90) == initial
    assert memory.evaluate(healthy, now=91) == initial
    assert memory.evaluate(healthy, now=115.99) == initial
    assert memory.evaluate(healthy, now=116) == recovered


def test_wake_without_telemetry_cannot_resume_work_on_empty_polls(monkeypatch):
    missing = guard.HostMemorySample(None, None, None, None, 0, None, None)
    memory = guard.ResourceGuard(sampler=lambda _: missing)
    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    monkeypatch.setattr(governor, "sweep", Mock())
    memory.on_power_suspend()
    assert memory.on_power_resume() == guard.PRESSURE
    for now in (0, 5, 25, 30, 75):
        assert memory.evaluate(now=now) == guard.PRESSURE
        assert not memory.wait_background_slot_sync(timeout=0)


def test_failed_resample_cannot_count_towards_recovery(monkeypatch):
    memory = guard.ResourceGuard(sampler=Mock(side_effect=OSError("telemetry unavailable")))
    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    monkeypatch.setattr(governor, "sweep", Mock())
    healthy = replace(_host_pressure(220), avail_phys_bytes=8 * guard.GB)
    memory.trigger_external_pressure(guard.PRESSURE)
    assert memory.evaluate(healthy, now=0) == guard.PRESSURE
    assert memory.evaluate(now=20) == guard.PRESSURE
    assert memory.evaluate(healthy, now=26) == guard.PRESSURE
    assert memory.evaluate(healthy, now=51) == guard.NORMAL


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


@pytest.mark.parametrize(
    ("available_mb", "expected"),
    [(512, guard.CRITICAL), (1900, guard.PRESSURE), (8192, guard.NORMAL)],
)
def test_resume_publishes_only_the_fresh_memory_level(monkeypatch, available_mb, expected):
    sample = replace(_host_pressure(220), avail_phys_bytes=available_mb * guard.MB)
    sampler = Mock(return_value=sample)
    memory = guard.ResourceGuard(sampler=sampler)
    levels = []
    memory.add_transition_callback(levels.append)
    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    monkeypatch.setattr(governor, "sweep", Mock())
    monkeypatch.setattr(rerank, "clear_reranker_cache", Mock())
    memory.record_host_metrics({"total_private_bytes": 4 * guard.GB})
    assert memory.on_power_suspend() == guard.SUSPENDED
    assert memory.on_power_resume() == expected
    assert levels == [guard.SUSPENDED, expected]
    assert memory.last_sample is sample
    sampler.assert_called_once_with(None)
    assert memory.wait_background_slot_sync(timeout=0) is (expected == guard.NORMAL)
    if expected == guard.CRITICAL:
        with pytest.raises(guard.MemoryCriticalError):
            memory.reject_if_critical()
        # A duplicate wake notification must not reset de-escalation hysteresis.
        healthy = replace(sample, avail_phys_bytes=8 * guard.GB)
        assert memory.on_power_resume(healthy) == guard.CRITICAL


def test_failed_resume_sample_defers_background_work_until_recovery(monkeypatch):
    memory = guard.ResourceGuard(sampler=Mock(side_effect=OSError("host telemetry unavailable")))
    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    monkeypatch.setattr(governor, "sweep", Mock())
    memory.on_power_suspend()
    assert memory.on_power_resume() == guard.PRESSURE
    assert memory.is_background_paused()
    healthy = replace(_host_pressure(220), avail_phys_bytes=8 * guard.GB)
    assert memory.evaluate(healthy, now=0) == guard.PRESSURE
    assert memory.evaluate(healthy, now=24.99) == guard.PRESSURE
    assert memory.evaluate(healthy, now=25) == guard.NORMAL


def test_resume_when_both_os_and_psutil_cannot_report_capacity(monkeypatch):
    unknown = guard.HostMemorySample(None, None, None, None, 0, None, None)
    memory = guard.ResourceGuard(sampler=lambda _: unknown)
    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    monkeypatch.setattr(governor, "sweep", Mock())
    memory.on_power_suspend()
    assert memory.on_power_resume() == guard.PRESSURE
    assert memory.last_sample == unknown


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


@pytest.mark.parametrize(
    "invalid",
    [None, True, False, 0, -1, 0.5, 10.5, "4096", float("inf"), float("nan"), 2**53],
)
def test_invalid_host_metrics_neither_clear_nor_refresh_process_tree(invalid):
    now = 0.0
    healthy = replace(_host_pressure(220), avail_phys_bytes=8 * guard.GB)
    memory = guard.ResourceGuard(
        clock=lambda: now,
        sampler=lambda tree: replace(healthy, tree_private_bytes=tree),
    )
    high = 4 * guard.GB
    memory.record_host_metrics({"total_private_bytes": high})
    now = 29.0
    snapshot = memory.record_host_metrics({"total_private_bytes": invalid})
    assert snapshot["tree_private_bytes"] == high
    memory.evaluate()
    assert memory.last_sample.tree_private_bytes == high

    now = 31.0
    memory.evaluate()
    assert memory.last_sample.tree_private_bytes is None
    assert memory.status_snapshot()["tree_private_bytes"] is None


@pytest.mark.parametrize("private", [None, 0, False, -1, float("inf")])
def test_host_metrics_use_working_set_when_private_bytes_unavailable(private):
    memory = guard.ResourceGuard()
    fields = {"total_private_bytes": private, "total_working_set_bytes": 3 * guard.GB}
    assert memory.record_host_metrics(fields)["tree_private_bytes"] == 3 * guard.GB
    fields["total_private_bytes"] = 4096.0
    assert memory.record_host_metrics(fields)["tree_private_bytes"] == 4096


@pytest.mark.parametrize("operation", ["poll", "wake"])
@pytest.mark.parametrize("failed", [False, True])
def test_slow_memory_sample_cannot_block_suspend_or_replace_newer_readings(
    monkeypatch, operation, failed
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    monkeypatch.setattr(governor, "sweep", Mock())
    monkeypatch.setattr(rerank, "clear_reranker_cache", Mock())
    started = Event()
    release = Event()
    healthy = replace(_host_pressure(190), avail_phys_bytes=8 * guard.GB)

    def sample(_):
        started.set()
        assert release.wait(10)
        if failed:
            raise OSError("stale telemetry")
        return healthy

    memory = guard.ResourceGuard(sampler=sample)
    if operation == "wake":
        memory.on_power_suspend()
    levels = []
    memory.add_transition_callback(levels.append)
    fresh = _host_pressure(220)
    with ThreadPoolExecutor(max_workers=2) as pool:
        old = pool.submit(memory.evaluate if operation == "poll" else memory.on_power_resume)
        try:
            assert started.wait(3)
            assert pool.submit(memory.on_power_suspend).result(timeout=1) == guard.SUSPENDED
            assert pool.submit(memory.status_snapshot).result(timeout=1)["level"] == guard.SUSPENDED
            assert memory.on_power_resume(fresh) == guard.CRITICAL
        finally:
            release.set()
        assert old.result(timeout=3) == guard.CRITICAL
    assert memory.last_sample is fresh
    assert levels == ([guard.SUSPENDED] if operation == "poll" else []) + [guard.CRITICAL]


@pytest.mark.parametrize("interrupt", ["stop", "reading", "pressure"])
def test_pending_sample_does_not_overwrite_a_newer_decision(monkeypatch, interrupt):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    monkeypatch.setattr(guard, "release_unused_memory", Mock())
    monkeypatch.setattr(governor, "sweep", Mock())
    monkeypatch.setattr(rerank, "clear_reranker_cache", Mock())
    entered = Event()
    release = Event()

    def sample(_):
        entered.set()
        assert release.wait(10)
        return _host_pressure(256)

    memory = guard.ResourceGuard(sampler=sample)
    newer = replace(_host_pressure(180), avail_phys_bytes=6 * guard.GB)
    with ThreadPoolExecutor(max_workers=2) as pool:
        old = pool.submit(memory.evaluate, now=0)
        try:
            assert entered.wait(3)
            if interrupt == "stop":
                pool.submit(memory.stop).result(timeout=1)
            elif interrupt == "reading":
                assert pool.submit(memory.evaluate, newer, now=1).result(timeout=1) == guard.NORMAL
            else:
                pressure = pool.submit(memory.trigger_external_pressure, guard.CRITICAL)
                assert pressure.result(timeout=1) == guard.CRITICAL
        finally:
            release.set()
        assert old.result(timeout=3) == memory.level
    assert memory.last_sample is (newer if interrupt == "reading" else None)


def test_sqlite_reclaim_failure_preserves_oom_recovery_and_notifications(monkeypatch):
    memory = guard.ResourceGuard()
    notify, release = Mock(), Mock()
    storage = Mock()
    storage.close_thread_local_connections.side_effect = OSError("scanner holds the file")
    monkeypatch.setitem(guard.loaded_modules, "deeptutor.services.storage.sqlite_conn", storage)
    monkeypatch.setattr(guard, "release_unused_memory", release)
    memory.add_transition_callback(notify)

    assert memory.trigger_external_pressure(guard.CRITICAL) == guard.CRITICAL
    assert memory.is_background_paused()
    storage.close_thread_local_connections.assert_called_once()
    release.assert_called_once_with(aggressive=True)
    notify.assert_called_once_with(guard.CRITICAL)
