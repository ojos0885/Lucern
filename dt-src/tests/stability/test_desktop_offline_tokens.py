"""The first desktop chat must not synchronously download its budget tokenizer."""

import sys
from types import SimpleNamespace

import pytest


@pytest.fixture
def counters(monkeypatch, tmp_path):
    from deeptutor.agents.loop.context_budget import detect_counter_name
    from deeptutor.services.cognition import local_tokenizer, memory_prompt
    from deeptutor.services.session.context_builder import count_tokens
    from deeptutor.services.session.turns.fast_path import _estimate_tokens

    cache = tmp_path / "cache"
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", str(cache))
    monkeypatch.setenv("DEEPTUTOR_DESKTOP_INSTANCE", "isolated")
    monkeypatch.setenv("DEEPTUTOR_DESKTOP_LAZY_ROUTERS", "1")
    monkeypatch.delenv("DEEPTUTOR_DESKTOP_WARM_AFTER_HOME", raising=False)
    monkeypatch.delenv("DEEPTUTOR_SUPERVISOR_PID", raising=False)
    registry = {}
    calls = []

    def download(name):
        calls.append(name)
        raise ConnectionError("offline")

    sdk = SimpleNamespace(
        __file__=str(tmp_path / "tiktoken" / "__init__.py"), get_encoding=download
    )
    monkeypatch.setitem(sys.modules, "tiktoken", sdk)
    monkeypatch.setitem(sys.modules, "tiktoken.registry", SimpleNamespace(ENCODINGS=registry))

    def measure(text="hello world"):
        return count_tokens(text), _estimate_tokens(text), detect_counter_name()

    memory_prompt._encoding.cache_clear()
    try:
        yield SimpleNamespace(
            measure=measure,
            sdk=sdk,
            cache=cache,
            calls=calls,
            registry=registry,
            local=local_tokenizer,
            shared=memory_prompt._encoding,
        )
    finally:
        memory_prompt._encoding.cache_clear()


@pytest.mark.parametrize(
    "profile", ["DESKTOP_LAZY_ROUTERS", "DESKTOP_WARM_AFTER_HOME", "SUPERVISOR_PID"]
)
@pytest.mark.parametrize("corrupt", [True, False])
def test_offline_accounting_never_downloads_or_rewrites_a_table(
    counters, monkeypatch, profile, corrupt
):
    monkeypatch.delenv("DEEPTUTOR_DESKTOP_LAZY_ROUTERS")
    monkeypatch.setenv(f"DEEPTUTOR_{profile}", "1")
    path = counters.cache / counters.local._TABLE
    if corrupt:
        path.parent.mkdir()
        path.write_bytes(b"untrusted table")
    for _ in range(4):
        assert counters.measure() == (2, 6, "heuristic")
    assert counters.calls == []
    if corrupt:
        assert path.read_bytes() == b"untrusted table"
    else:
        assert not path.parent.exists()


def test_existing_registry_wins_even_after_a_cache_miss(counters):
    assert counters.measure() == (2, 6, "heuristic")
    counters.registry["cl100k_base"] = SimpleNamespace(encode=lambda text: [1, 2, 3])
    assert counters.measure() == (3, 3, "cl100k_base")
    assert counters.calls == []


def test_desktop_reuses_the_verified_memory_encoder_without_registry_writes(counters, monkeypatch):
    loaded = []
    ordinary = SimpleNamespace(encode=lambda text: [1, 2, 3])

    def existing(sdk):
        loaded.append(sdk)
        return ordinary

    monkeypatch.setattr(counters.local, "ordinary_encoding", existing)
    assert counters.measure() == (3, 3, "cl100k_base")
    assert counters.shared() is ordinary
    assert counters.measure() == (3, 3, "cl100k_base")
    # The ordinary encoder has no special tokens. Keep the standard
    # cl100k_base encode() rejection and callers' existing estimates.
    assert counters.measure("<|endoftext|>")[:2] == (3, 7)
    assert loaded == [counters.sdk]
    assert not counters.registry
    assert counters.calls == []


@pytest.mark.parametrize("remove", ["INSTANCE", "LAZY_ROUTERS"])
def test_server_keeps_the_existing_sdk_loader(counters, monkeypatch, remove):
    monkeypatch.delenv(f"DEEPTUTOR_DESKTOP_{remove}")

    def load(name):
        counters.calls.append(name)
        return SimpleNamespace(encode=lambda text: [1])

    counters.sdk.get_encoding = load
    assert counters.measure() == (1, 1, "cl100k_base")
    assert counters.calls == ["cl100k_base"] * 3


def test_simultaneous_first_counts_share_one_local_table(counters, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading

    start = threading.Barrier(4)
    duplicate = threading.Event()
    loaded = []

    def build(sdk):
        loaded.append(sdk)
        if len(loaded) > 1:
            duplicate.set()
        # A real read releases the GIL while the lru_cache is still empty.
        duplicate.wait(0.2)
        return SimpleNamespace(encode=lambda text: [1, 2, 3])

    def worker():
        start.wait(5)
        return counters.measure()

    monkeypatch.setattr(counters.local, "ordinary_encoding", build)
    with ThreadPoolExecutor(max_workers=4) as pool:
        counts = [pool.submit(worker) for _ in range(4)]
        assert [future.result(timeout=5) for future in counts] == [(3, 3, "cl100k_base")] * 4
    assert loaded == [counters.sdk]
    assert not counters.calls
