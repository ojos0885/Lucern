"""Fault injection for the desktop runtime owner. All files live under tmp_path."""

from __future__ import annotations

import errno
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from deeptutor.runtime import process, runtime_lock


@pytest.mark.parametrize(("state", "busy"), [("alive", True), ("dead", False), ("unknown", True)])
def test_missing_psutil_uses_non_destructive_liveness(monkeypatch, state, busy):
    pid = 9876
    queried = []

    def forbidden(*args):
        pytest.fail(f"Runtime ownership checks must not signal processes: {args}")

    def probe(candidate):
        queried.append(candidate)
        return state

    monkeypatch.setitem(sys.modules, "psutil", None)
    monkeypatch.setattr(os, "kill", forbidden)
    monkeypatch.setattr(process, "probe_process_liveness", probe)
    assert runtime_lock.is_runtime_pid_alive({"backend_pid": pid}) is busy
    assert queried == [pid]


@pytest.mark.parametrize(("state", "busy"), [("alive", True), ("dead", False), ("unknown", True)])
def test_inaccessible_process_does_not_grant_a_writer_lease(monkeypatch, state, busy):
    import psutil

    def denied(pid):
        raise psutil.AccessDenied(pid)

    monkeypatch.setattr(psutil, "pid_exists", lambda _: True)
    monkeypatch.setattr(psutil, "Process", denied)
    monkeypatch.setattr(process, "probe_process_liveness", lambda _: state)
    assert runtime_lock.is_runtime_pid_alive({"backend_pid": 9999}) is busy


def test_reused_pid_still_requires_the_recorded_creation_time(monkeypatch):
    fake_psutil = SimpleNamespace(
        pid_exists=lambda pid: True,
        Process=lambda pid: SimpleNamespace(
            is_running=lambda: True, status=lambda: "running", create_time=lambda: 200.0
        ),
        STATUS_ZOMBIE="zombie",
    )
    monkeypatch.setitem(sys.modules, "psutil", fake_psutil)
    assert runtime_lock.is_runtime_pid_alive({"backend_pid": 99, "backend_create_time": 200.0})
    assert not runtime_lock.is_runtime_pid_alive({"backend_pid": 99, "backend_create_time": 50.0})


@pytest.mark.parametrize("fault", ["private_file", "dirty_marker", "metadata"])
def test_failed_owner_publication_releases_lock_and_can_retry(tmp_path, monkeypatch, fault):
    home = tmp_path / "workspace"
    owner = runtime_lock.DesktopRuntimeLock(home, backend_port=18805)
    injected = OSError(errno.ENOSPC, "not enough space")
    original_replace = os.replace

    def replace(tmp, dst):
        if Path(dst).name == (
            runtime_lock.CLEAN_SHUTDOWN_FILENAME
            if fault == "dirty_marker"
            else runtime_lock.META_FILENAME
        ):
            raise injected
        return original_replace(tmp, dst)

    def deny(_path):
        raise PermissionError(errno.EACCES, "private ACL unavailable")

    try:
        with monkeypatch.context() as patch:
            if fault == "private_file":
                patch.setattr(runtime_lock, "ensure_private_file", deny)
            else:
                patch.setattr(os, "replace", replace)
            with pytest.raises(OSError) as caught:
                owner.acquire()
            assert caught.value.errno == (errno.EACCES if fault == "private_file" else errno.ENOSPC)
        assert not runtime_lock.is_desktop_runtime_locked(home)
        assert runtime_lock.read_runtime_metadata(home) is None
        assert not list(runtime_lock.runtime_lock_path(home).parent.glob("*.tmp"))
        with runtime_lock.DesktopRuntimeLock(home) as replacement:
            assert replacement.acquire()
            assert not owner.acquire()
        assert owner.acquire()
        assert runtime_lock.read_runtime_metadata(home)["backend_port"] == 18805
    finally:
        owner.release(clean=False)


def test_clean_marker_failure_still_retires_metadata_and_unlocks(tmp_path, monkeypatch):
    home = tmp_path / "workspace"
    owner = runtime_lock.DesktopRuntimeLock(home)
    assert owner.acquire()

    def reject(_home):
        raise OSError(errno.ENOSPC, "shutdown marker")

    with monkeypatch.context() as patch:
        patch.setattr(runtime_lock, "mark_clean_shutdown", reject)
        with pytest.raises(OSError, match="shutdown marker"):
            owner.release()
    assert not runtime_lock.is_desktop_runtime_locked(home)
    assert not runtime_lock.read_clean_shutdown(home)
    assert runtime_lock.read_runtime_metadata(home) is None
    with runtime_lock.DesktopRuntimeLock(home):
        assert not runtime_lock.read_clean_shutdown(home)
    assert runtime_lock.read_clean_shutdown(home)


@pytest.mark.parametrize("error", [errno.EIO, errno.EBUSY, errno.EMFILE, errno.EACCES])
def test_failed_lock_probe_is_not_evidence_that_the_workspace_is_idle(tmp_path, monkeypatch, error):
    home = tmp_path / "workspace"
    lock = runtime_lock.runtime_lock_path(home)
    assert not runtime_lock.is_desktop_runtime_locked(home)
    lock.parent.mkdir(parents=True)
    lock.write_bytes(b"1")
    original = os.open

    def unavailable(file, flags, *args, **kwargs):
        if Path(file) == lock:
            raise OSError(error, "lock file unavailable")
        return original(file, flags, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", unavailable)
        assert runtime_lock.is_desktop_runtime_locked(home)
    assert not runtime_lock.is_desktop_runtime_locked(home)


def test_non_regular_lock_is_not_an_idle_runtime(tmp_path):
    home = tmp_path / "workspace"
    lock = runtime_lock.runtime_lock_path(home)
    lock.mkdir(parents=True)
    assert runtime_lock.is_desktop_runtime_locked(home)


def test_redirected_lock_cannot_be_used_or_written_before_validation(tmp_path):
    home = tmp_path / "workspace"
    lock = runtime_lock.runtime_lock_path(home)
    lock.parent.mkdir(parents=True)
    other = tmp_path / "unrelated"
    other.touch()
    os.link(other, lock)
    owner = runtime_lock.DesktopRuntimeLock(home)
    try:
        with pytest.raises(OSError):
            owner.acquire()
        assert runtime_lock.is_desktop_runtime_locked(home)
        assert other.read_bytes() == b""
    finally:
        owner.release(clean=False)


def test_three_competing_backends_survive_abrupt_owner_exit(tmp_path):
    home = tmp_path / "workspace"
    script = """
import os, sys
from pathlib import Path
from deeptutor.runtime.runtime_lock import DesktopRuntimeLock

lock = DesktopRuntimeLock(Path(sys.argv[1]), backend_port=int(sys.argv[3]))
if sys.stdin.readline().strip() == "start":
    acquired = lock.acquire()
    Path(sys.argv[2]).write_text(str(os.getpid()) if acquired else "busy", encoding="utf-8")
    if acquired:
        sys.stdin.readline()
        os._exit(73)
"""
    children = []
    try:
        for index in range(3):
            status = tmp_path / f"{index}.txt"
            proc = subprocess.Popen(
                [sys.executable, "-B", "-c", script, str(home), str(status), str(18805 + index)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            children.append((proc, status))
        for proc, _status in children:
            proc.stdin.write("start\n")
            proc.stdin.flush()
        deadline = time.monotonic() + 30
        while not all(status.exists() and status.stat().st_size for _, status in children):
            for proc, _ in children:
                if proc.poll() not in (None, 0):
                    pytest.fail(proc.stderr.read())
            assert time.monotonic() < deadline, "runtime lock contention stalled"
            time.sleep(0.02)
        states = [status.read_text(encoding="utf-8") for _, status in children]
        assert states.count("busy") == 2
        index = next(i for i, value in enumerate(states) if value != "busy")
        winner = children[index][0]
        meta = runtime_lock.read_runtime_metadata(home)
        # Windows virtual environments may start a redirector as Popen.pid.
        assert meta["backend_pid"] == int(states[index])
        assert meta["backend_port"] == 18805 + index
        assert runtime_lock.is_desktop_runtime_locked(home)
        assert not runtime_lock.read_clean_shutdown(home)
        winner.stdin.write("crash\n")
        winner.stdin.flush()
        assert winner.wait(timeout=10) == 73
        assert not runtime_lock.is_desktop_runtime_locked(home)
        assert not runtime_lock.read_clean_shutdown(home)
        with runtime_lock.DesktopRuntimeLock(home):
            assert runtime_lock.read_runtime_metadata(home)["backend_pid"] == os.getpid()
        assert runtime_lock.read_clean_shutdown(home)
    finally:
        for proc, _ in children:
            try:
                proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate(timeout=10)
