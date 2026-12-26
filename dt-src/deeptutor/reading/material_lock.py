"""Short, re-entrant writer leases shared by store instances and processes."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import sys
import threading
import time
from weakref import WeakValueDictionary

from .models import ReadingUpgradeConflict

_guard = threading.Lock()
_locks: WeakValueDictionary = WeakValueDictionary()
_held = threading.local()


@contextmanager
def material_lock(root: Path, content_id: str):
    key = str(root.resolve() / content_id)
    with _guard:
        lock = _locks.setdefault(key, threading.RLock())
    with lock:
        held = getattr(_held, "keys", None)
        if held is None:
            held = _held.keys = set()
        if key in held:
            yield
            return
        directory = root / ".writer-locks"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (content_id + ".lock")
        with path.open("a+b") as handle:
            deadline = time.monotonic() + 10
            while True:
                try:
                    handle.seek(0)
                    if sys.platform == "win32":
                        import msvcrt

                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise ReadingUpgradeConflict(
                            "This material is being updated. Retry shortly."
                        ) from exc
                    time.sleep(0.01)
            held.add(key)
            try:
                if os.fstat(handle.fileno()).st_size == 0:
                    handle.write(b"0")
                    handle.flush()
                yield
            finally:
                held.remove(key)
                handle.seek(0)
                if sys.platform == "win32":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
