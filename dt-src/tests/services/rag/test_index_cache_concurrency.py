from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Event

import pytest

from deeptutor.services.rag.pipelines.native import storage


@pytest.fixture(autouse=True)
def clean_cache():
    storage.clear_index_cache()
    yield
    storage.clear_index_cache()


def waiter_signal(monkeypatch):
    joined = Event()

    class TrackedFuture(Future):
        def result(self, timeout=None):
            joined.set()
            return super().result(timeout=3)

    monkeypatch.setattr(storage, 'Future', TrackedFuture)
    return joined


def test_first_queries_share_validation_without_blocking_other_books(monkeypatch, tmp_path):
    started, release = Event(), Event()
    joined = waiter_signal(monkeypatch)
    calls = []

    def load(path):
        calls.append(path.name)
        if path.name == 'book':
            started.set()
            assert release.wait(3)
        return object()

    monkeypatch.setattr(storage, '_load_validated_index', load)
    with ThreadPoolExecutor(3) as pool:
        first = pool.submit(storage._cached_index, tmp_path/'book')
        try:
            assert started.wait(3)
            second = pool.submit(storage._cached_index, tmp_path/'book')
            assert joined.wait(3)
            other = pool.submit(storage._cached_index, tmp_path/'other').result(3)
            assert other is not None and calls == ['book', 'other']
        finally:
            release.set()
        assert first.result(3) is second.result(3)
    assert not storage._INDEX_PENDING


def test_failed_load_wakes_waiters_and_next_request_can_retry(monkeypatch, tmp_path):
    started, release = Event(), Event()
    joined = waiter_signal(monkeypatch)

    def fail(path):
        started.set()
        assert release.wait(3)
        raise ValueError('invalid embedding')

    monkeypatch.setattr(storage, '_load_validated_index', fail)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(storage._cached_index, tmp_path)
        try:
            assert started.wait(3)
            second = pool.submit(storage._cached_index, tmp_path)
            assert joined.wait(3)
        finally:
            release.set()
        for future in (first, second):
            with pytest.raises(ValueError, match='invalid embedding'):
                future.result(3)
    assert not storage._INDEX_CACHE and not storage._INDEX_PENDING
    expected = object()
    monkeypatch.setattr(storage, '_load_validated_index', lambda path: expected)
    assert storage._cached_index(tmp_path) is expected


@pytest.mark.parametrize('invalidate', ['clear', 'publish'])
def test_old_inflight_load_cannot_replace_new_snapshot(monkeypatch, tmp_path, invalidate):
    started, release = Event(), Event()
    old, new = object(), object()
    calls = []

    def load(path):
        calls.append(path)
        if len(calls) == 1:
            started.set()
            assert release.wait(3)
            return old
        return new

    monkeypatch.setattr(storage, '_load_validated_index', load)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(storage._cached_index, tmp_path)
        try:
            assert started.wait(3)
            if invalidate == 'clear':
                storage.clear_index_cache()
            else:
                (tmp_path/'docstore.json').write_text('{}')
            assert pool.submit(storage._cached_index, tmp_path).result(3) is new
        finally:
            release.set()
        assert first.result(3) is old
    assert storage._cached_index(tmp_path) is new
    assert len(calls) == 2 and not storage._INDEX_PENDING


def test_concurrent_credentials_do_not_share_clients(monkeypatch, tmp_path):
    from deeptutor.services.embedding import config

    @dataclass
    class Config:
        api_key: str

    scoped = ContextVar('test_config')
    monkeypatch.setattr(config, 'scoped_embedding_config', lambda: scoped.get())
    started, release = Event(), Event()

    def load(path):
        key = scoped.get().api_key
        if key == 'old-key':
            started.set()
            assert release.wait(3)
        return key

    def query(key):
        scoped.set(Config(key))
        return storage._cached_index(tmp_path)

    monkeypatch.setattr(storage, '_load_validated_index', load)
    with ThreadPoolExecutor(2) as pool:
        old = pool.submit(query, 'old-key')
        try:
            assert started.wait(3)
            assert pool.submit(query, 'new-key').result(3) == 'new-key'
        finally:
            release.set()
        assert old.result(3) == 'old-key'
    assert query('new-key') == 'new-key'
    assert all('old-key' not in str(key) and 'new-key' not in str(key) for key in storage._INDEX_CACHE)
