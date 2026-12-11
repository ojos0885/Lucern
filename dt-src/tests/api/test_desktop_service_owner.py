from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize("marker,matching_home,expected", [(True, True, "frontend"), (False, True, None), (True, False, None)])
def test_retired_web_build_belongs_to_the_desktop_home(tmp_path, marker, matching_home, expected):
    script = Path(__file__).resolve().parents[2] / "apps/desktop/platforms/windows-x64/local-launcher/local_services.py"
    spec = spec_from_file_location("local_services", script)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    home = tmp_path / "desktop-home"
    desktop = home / "desktop"
    desktop.mkdir(parents=True)
    (desktop / "fast-start.cmd").write_text(f'set "WEB={home / "runtime-current"}"\n')
    old = home / "runtime-previous"
    (old / ".next").mkdir(parents=True)
    (old / ".next/BUILD_ID").write_text("previous")
    if marker:
        (old / ".desktop-relative-api").touch()
    node = home / "node/node.exe"
    proc = SimpleNamespace(
        info={"name": "node.exe"}, exe=lambda: str(node), cwd=lambda: str(old),
        cmdline=lambda: [str(node), str(old / "server.js")],
        environ=lambda: {"DEEPTUTOR_HOME": str(home if matching_home else tmp_path / "another-home")},
    )
    assert module.ServiceOwner(home).classify(proc) == expected


def _load_local_services():
    script = Path(__file__).resolve().parents[2] / "apps/desktop/platforms/windows-x64/local-launcher/local_services.py"
    spec = spec_from_file_location("local_services", script)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_shutdown_backends_uses_tight_wait_procs_timeout(monkeypatch):
    module = _load_local_services()
    wait_calls = []

    class _FakeResp:
        status = 202

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeOpener:
        def open(self, req, timeout=1):
            assert req.get_method() == "POST"
            assert req.full_url.endswith("/internal/maintenance/shutdown")
            return _FakeResp()

    proc = SimpleNamespace(
        cmdline=lambda: ["python.exe", "-m", "uvicorn", "deeptutor.api.main:app", "--port", "18001"],
        environ=lambda: {"DEEPTUTOR_DESKTOP_INSTANCE": "tok-1"},
    )
    monkeypatch.setattr(module.urllib.request, "build_opener", lambda *_a: _FakeOpener())
    monkeypatch.setattr(
        module.psutil,
        "wait_procs",
        lambda procs, timeout=None: wait_calls.append((list(procs), timeout)) or ([], []),
    )

    module._shutdown_backends([(proc, "backend")])
    assert wait_calls == [([proc], 1.5)]


def test_stop_owned_preserves_settlement_and_fast_empty_settle(monkeypatch, tmp_path):
    module = _load_local_services()
    home = tmp_path / "desktop-home"
    (home / "desktop").mkdir(parents=True)

    probe_statuses = [202, 204]
    probe_calls = []

    class _FakeConn:
        def __init__(self, host, port, timeout=None):
            self.port = port

        def request(self, method, path, headers=None):
            probe_calls.append((method, path, self.port, headers))

        def getresponse(self):
            return SimpleNamespace(status=probe_statuses.pop(0) if probe_statuses else 204)

        def close(self):
            pass

    class _FakeProc:
        def __init__(self, pid: int) -> None:
            self.pid = pid

        def cmdline(self):
            return ["python.exe", "-m", "uvicorn", "deeptutor.api.main:app", "--port", "18002"]

        def environ(self):
            return {"DEEPTUTOR_DESKTOP_INSTANCE": "tok-2"}

        def children(self, recursive=True):
            return []

        def terminate(self):
            return None

    monkeypatch.setattr(module.http.client, "HTTPConnection", _FakeConn)
    backend_proc = _FakeProc(4242)
    snapshots = [[(backend_proc, "backend")], [], [], [], []]
    monkeypatch.setattr(module, "owned_processes", lambda _owner: snapshots.pop(0) if snapshots else [])
    monkeypatch.setattr(module, "_shutdown_backends", lambda _live: None)
    monkeypatch.setattr(module.psutil, "wait_procs", lambda *_a, **_kw: ([], []))

    start = time.monotonic()
    result = module.stop_owned(home)
    elapsed = time.monotonic() - start

    assert len(probe_calls) == 2
    assert result == {"stopped": ["backend"], "process_count": 1}
    assert elapsed < 1.0, f"expected fast settle <1.0s, got {elapsed:.2f}s"


