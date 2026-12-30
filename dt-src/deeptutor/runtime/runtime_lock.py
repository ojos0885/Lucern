"""OS-level exclusive runtime lock, desktop runtime metadata, and clean-shutdown marker (ADR-A2)."""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import stat
import time
from typing import Any

from deeptutor.utils.secret_files import (
    checked_private_path,
    ensure_private_directory,
    ensure_private_file,
)

logger = logging.getLogger(__name__)

LOCK_FILENAME = "desktop-runtime.lock"
META_FILENAME = "desktop-runtime.json"
CLEAN_SHUTDOWN_FILENAME = "clean-shutdown.json"


def _runtime_dir(home: Path) -> Path:
    return Path(home) / "data" / "user" / ".runtime"


def runtime_lock_path(home: Path) -> Path:
    return _runtime_dir(home) / LOCK_FILENAME


def runtime_meta_path(home: Path) -> Path:
    return _runtime_dir(home) / META_FILENAME


def clean_shutdown_path(home: Path) -> Path:
    return _runtime_dir(home) / CLEAN_SHUTDOWN_FILENAME


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    ensure_private_directory(path.parent)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    try:
        tmp.write_text(text, encoding="utf-8")
        ensure_private_file(tmp)
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


def _acquire_os_lock(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _release_os_lock(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        with contextlib.suppress(OSError):
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)


def _process_create_time(pid: int) -> float | None:
    try:
        import psutil

        return float(psutil.Process(pid).create_time())
    except Exception:
        return None


def _open_runtime_lock(path: Path, *, create: bool) -> int:
    path = checked_private_path(path)
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    if create:
        flags |= os.O_CREAT
    fd = os.open(str(path), flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise OSError("Expected a private desktop runtime lock file")
        return fd
    except BaseException:
        os.close(fd)
        raise


def is_desktop_runtime_locked(home: Path) -> bool:
    """Treat an inaccessible or invalid lock as busy until proven idle."""
    fd = -1
    try:
        fd = _open_runtime_lock(runtime_lock_path(home), create=False)
        try:
            _acquire_os_lock(fd)
        except OSError:
            return True
        else:
            _release_os_lock(fd)
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True
    finally:
        if fd >= 0:
            with contextlib.suppress(OSError):
                os.close(fd)


def read_runtime_metadata(home: Path) -> dict[str, Any] | None:
    meta_file = runtime_meta_path(home)
    if not meta_file.is_file():
        return None
    try:
        data = json.loads(meta_file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def is_runtime_pid_alive(meta: dict[str, Any] | None) -> bool:
    """Verify backend_pid is alive and matches create_time (defends against PID reuse)."""
    if not isinstance(meta, dict):
        return False
    raw_pid = meta.get("backend_pid")
    if not isinstance(raw_pid, int) or raw_pid <= 0:
        return False
    expected_ct = meta.get("backend_create_time")
    try:
        import psutil

        if not psutil.pid_exists(raw_pid):
            return False
        proc = psutil.Process(raw_pid)
        if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
            return False
        if isinstance(expected_ct, (int, float)):
            if abs(float(proc.create_time()) - float(expected_ct)) > 2.5:
                return False
        return True
    except Exception:
        # psutil can be unavailable or denied access. Windows signal zero can
        # terminate the process. Only confirmed exit permits a backup or
        # migration to treat this writer as gone.
        from deeptutor.runtime.process import probe_process_liveness

        return probe_process_liveness(raw_pid) != "dead"


def mark_startup_dirty(home: Path) -> None:
    """Record that the runtime started and has not yet completed a clean shutdown."""
    _atomic_write_json(
        clean_shutdown_path(home),
        {
            "clean": False,
            "pid": os.getpid(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )


def mark_clean_shutdown(home: Path) -> None:
    """Record a clean graceful shutdown (WAL flushed, active turns drained)."""
    _atomic_write_json(
        clean_shutdown_path(home),
        {
            "clean": True,
            "pid": os.getpid(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )


def read_clean_shutdown(home: Path) -> bool:
    """Return True only when the previous run explicitly recorded a clean shutdown."""
    marker = clean_shutdown_path(home)
    if not marker.is_file():
        return False
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        return bool(isinstance(data, dict) and data.get("clean") is True)
    except (OSError, ValueError):
        return False


class DesktopRuntimeLock:
    """Process-lifetime exclusive lock + metadata publisher for the desktop backend."""

    def __init__(
        self,
        home: Path,
        *,
        backend_port: int | None = None,
        frontend_port: int | None = None,
        electron_pid: int | None = None,
        supervisor_pid: int | None = None,
    ) -> None:
        self.home = Path(home)
        self.backend_port = backend_port
        self.frontend_port = frontend_port
        self.electron_pid = electron_pid
        self.supervisor_pid = supervisor_pid
        self._fd: int = -1
        self._acquired = False

    def acquire(self) -> bool:
        if self._acquired:
            return True
        lock_file = runtime_lock_path(self.home)
        ensure_private_directory(lock_file.parent)
        fd = _open_runtime_lock(lock_file, create=True)
        try:
            # Ensure at least 1 byte exists for Windows msvcrt.locking byte-range lock.
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"1")
            _acquire_os_lock(fd)
        except OSError:
            os.close(fd)
            return False
        try:
            self._publish_owner(lock_file)
        except BaseException:
            # __exit__ will not run when acquisition fails during __enter__.
            _release_os_lock(fd)
            with contextlib.suppress(OSError):
                os.close(fd)
            raise
        self._fd = fd
        self._acquired = True
        return True

    def _publish_owner(self, lock_file: Path) -> None:
        ensure_private_file(lock_file)
        mark_startup_dirty(self.home)
        meta: dict[str, Any] = {
            "backend_pid": os.getpid(),
            "backend_create_time": _process_create_time(os.getpid()),
            "backend_port": self.backend_port,
            "frontend_port": self.frontend_port,
            "electron_pid": self.electron_pid,
            "supervisor_pid": self.supervisor_pid,
            "supports_quit_flag": True,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        _atomic_write_json(runtime_meta_path(self.home), meta)

    def release(self, *, clean: bool = True) -> None:
        if not self._acquired:
            return
        try:
            try:
                if clean:
                    mark_clean_shutdown(self.home)
            finally:
                with contextlib.suppress(OSError):
                    runtime_meta_path(self.home).unlink(missing_ok=True)
        finally:
            if self._fd >= 0:
                _release_os_lock(self._fd)
                with contextlib.suppress(OSError):
                    os.close(self._fd)
                self._fd = -1
            self._acquired = False

    def __enter__(self) -> DesktopRuntimeLock:
        if not self.acquire():
            raise RuntimeError("Desktop runtime lock is already held by another Lucern process.")
        return self

    def __exit__(self, exc_type, _exc, _tb) -> None:
        self.release(clean=exc_type is None)
