"""Per-KB leases outside the removable directory.

The short state lock orders deletion intent and journal commits. The long
writer lease protects indexing and its bookkeeping. Never wait for the
writer under the state lock: the owner needs that lock to unwind.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

from deeptutor.services.file_io import atomic_write_json, file_write_lock, read_text
from deeptutor.services.parsing.progress import IndexingCancelled

DELETE_TIMEOUT = 5.0
_writer = ContextVar("kb_writer", default=None)


class IndexingBusyError(RuntimeError):
    pass


class CleanupIncomplete(RuntimeError):
    pass


def control(kb: Path) -> Path:
    key = sha256(os.path.normcase(kb.name).encode()).hexdigest()[:24]
    return kb.parent / f".kb-{key}.json"


def _state(kb: Path) -> dict:
    try:
        return json.loads(read_text(control(kb)))
    except FileNotFoundError:
        return {}


def generation(kb: Path) -> str:
    return _state(kb).get("generation", "")


def assert_current(kb: Path, expected: str, *, allow_initial=False):
    state = _state(kb)
    if (state.get("deleting") or state.get("generation", "") != expected
            or (not kb.is_dir() and not allow_initial)):
        raise IndexingCancelled("Knowledge base was removed or replaced. Refresh and retry.")


@contextmanager
def commit_guard(kb: Path, expected: str, *, allow_initial=False):
    with file_write_lock(control(kb)):
        assert_current(kb, expected, allow_initial=allow_initial)
        yield


@contextmanager
def try_lease(path: Path, timeout: float = 0):
    """Cross-process writer admission. Closing the descriptor releases the lease."""
    deadline = time.monotonic() + timeout
    with path.open("a+b") as handle:
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise IndexingBusyError(
                        "Knowledge base is busy. Wait for the active writer to stop and retry."
                    ) from exc
                time.sleep(0.025)
        yield handle


@contextmanager
def writer(kb: Path, expected: str, *, allow_initial=False, bind=True):
    """Keep one lease through the outer job, nested provider work and final metadata."""
    path = control(kb).absolute().with_suffix(".writer")
    active = _writer.get()
    if active and active[0] == path:
        if active[1] != expected or active[2].closed:
            raise IndexingCancelled("Indexing lease expired.")
        assert_current(kb, expected)
        yield
        return
    if allow_initial and not expected:
        kb.parent.mkdir(parents=True, exist_ok=True)
    with try_lease(path) as handle:
        with commit_guard(kb, expected, allow_initial=allow_initial):
            if allow_initial and not kb.exists():
                kb.mkdir()
        token = _writer.set((path, expected, handle)) if bind else None
        try:
            yield
        finally:
            if token is not None:
                _writer.reset(token)


@contextmanager
def deleting(kb: Path):
    """Invalidate queued work and request cooperative cancellation before draining."""
    path = control(kb)
    with try_lease(path.with_suffix(".delete")):
        state = {"generation": uuid4().hex, "deleting": True}
        with file_write_lock(path):
            atomic_write_json(path, state)
        # Busy or partial cleanup leaves the tombstone closed until a successful retry.
        with try_lease(path.with_suffix(".writer"), timeout=DELETE_TIMEOUT):
            yield
            with file_write_lock(path):
                # A job enqueued during cleanup must not own the next library either.
                atomic_write_json(path, {"generation": uuid4().hex, "deleting": False})
