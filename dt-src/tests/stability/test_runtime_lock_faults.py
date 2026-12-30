"""Fault injection for the desktop runtime owner. All files live under tmp_path."""

from __future__ import annotations

import os
import sys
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
