from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from threading import Thread
import json
import time

import pytest


@pytest.fixture
def local_app():
    class StatusHandler(BaseHTTPRequestHandler):
        ready = False
        page_ready = False
        warmups = 0

        def do_GET(self):
            if self.path == "/api/warmup":
                type(self).warmups += 1
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"status":"running","progress":37}')
                return
            status = 200 if self.ready and self.path == "/health/ready" else 503
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ready" if status == 200 else "not_ready"}).encode())

        def do_HEAD(self):
            self.send_response(200 if self.page_ready and self.path == "/chat" else 503)
            self.send_header("Content-Type", "text/html")
            self.end_headers()

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), StatusHandler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server.server_port, StatusHandler
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.parametrize("relative_script", [
    "dt-src/apps/desktop/platforms/windows-x64/local-launcher/splash-server.py",
])
def test_first_launch_waits_for_home_and_recovers_without_a_second_click(tmp_path, monkeypatch, local_app, relative_script):
    port, status = local_app
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.setenv("no_proxy", "")
    data = tmp_path / "data"
    data.mkdir()
    (data / "ports.env").write_text(f"BACKEND_PORT={port}\nFRONTEND_PORT={port}\n", encoding="utf-8")
    spec = spec_from_file_location("startup_page", root / relative_script)
    splash = module_from_spec(spec)
    spec.loader.exec_module(splash)
    monkeypatch.setattr(splash, "STARTED_AT", time.monotonic() - 25)

    assert splash._diagnose()["classification"] == "starting"
    monkeypatch.setattr(splash, "STARTED_AT", time.monotonic() - 95)
    late = splash._diagnose()
    assert late["classification"] == "backend-down"
    assert "响应超时" in late["title"]
    status.ready = True
    assert splash._entry_state()["reachable"]
    assert not splash._entry_state()["frontend_ready"]
    status.page_ready = True
    first_run = splash._entry_state()
    assert first_run["frontend_ready"] and not first_run["learning_ready"]
    users = data / "system/auth/users.json"
    users.parent.mkdir(parents=True)
    users.write_text("[]", encoding="utf-8")
    assert splash._entry_state()["learning_ready"]
    assert status.warmups == 0
    assert splash._state_payload()["progress"] == 37
    assert status.warmups == 1
