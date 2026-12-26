"""Ordinary runner requests exercise authentication, resource ceilings and isolated IPC."""

import asyncio
from contextlib import closing
import http.client
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
import sys
from threading import Thread

import pytest

from deeptutor.runtime import worker_ipc
from deeptutor.services.sandbox.runner import server
from deeptutor.services.sandbox.runner.process_io import capture_limited
from deeptutor.services.sandbox.spec import ExecRequest
from deeptutor.utils.subprocess_env import build_sanitized_env


def test_runner_requires_token_before_dispatch(monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_SANDBOX_RUNNER_TOKEN", "fixture-token")
    calls = []
    monkeypatch.setattr(server, "execute", lambda request: calls.append(request) or {})
    with ThreadingHTTPServer(("127.0.0.1", 0), server._Handler) as httpd:
        thread = Thread(target=httpd.serve_forever)
        thread.start()
        try:
            with closing(http.client.HTTPConnection(*httpd.server_address)) as client:
                client.request("POST", "/exec", "{}")
                assert client.getresponse().status == 401
                client.request("POST", "/exec", "{}", {"Authorization": "Bearer fixture-token"})
                assert client.getresponse().status == 200
            assert calls == [{}]
        finally:
            httpd.shutdown()
            thread.join()


def test_runner_requires_the_command_field_even_for_an_argument_list():
    request = ExecRequest.of_argv([sys.executable, "--version"])
    result = server.execute({"argv": list(request.argv)})
    assert result["error"] == "missing or empty 'command'"
    assert not result["stdout"]


@pytest.mark.skipif(os.name != "posix", reason="Sidecar runs with POSIX resource limits")
def test_runner_child_observes_limits_and_private_scratch(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "_ALLOWED_WORKDIR_ROOTS", [str(tmp_path)])
    request = ExecRequest.of_argv(
        [
            sys.executable,
            "-c",
            "import json, os, resource; print(json.dumps([os.getcwd(),"
            "resource.getrlimit(resource.RLIMIT_AS), resource.getrlimit(resource.RLIMIT_CPU),"
            "os.environ.get('DEEPTUTOR_SANDBOX_RUNNER_TOKEN')]))",
        ]
    )
    result = server.execute(
        {
            "command": request.command,
            "argv": list(request.argv),
            "env": {"DEEPTUTOR_SANDBOX_RUNNER_TOKEN": "private-fixture"},
            "limits": {"memory_mb": 128, "cpu_seconds": 3},
        }
    )
    assert result["exit_code"] == 0 and not result["error"]
    cwd, memory, cpu, token = json.loads(result["stdout"])
    assert os.path.dirname(cwd) == str(tmp_path) and not os.path.exists(cwd)
    assert memory == [128 * 1024**2] * 2 and cpu == [3, 3] and token is None


@pytest.mark.asyncio
async def test_stream_caps_exactly_one_byte_over_limit():
    stream = asyncio.StreamReader()
    stream.feed_data(b"abcdefghi")
    stream.feed_eof()
    result = await capture_limited(stream, 8)
    assert (
        result.startswith(b"abcd") and result.endswith(b"fghi") and b"1 bytes truncated" in result
    )


def test_worker_frame_roundtrip_and_short_read():
    key = b"k" * worker_ipc.KEY_SIZE
    frame = worker_ipc.encode(key, {"lesson": "math"}, b"request")
    assert worker_ipc.decode(key, BytesIO(frame), b"request") == {"lesson": "math"}
    with pytest.raises(ValueError):
        worker_ipc.decode(key, BytesIO(frame[:-1]), b"request")
    with pytest.raises(ValueError):
        worker_ipc.decode(key, BytesIO(frame), b"response")


def test_application_helpers_strip_credentials_and_keep_plain_proxy():
    env = build_sanitized_env(
        {
            "HTTP_PROXY": "http://proxy.local",
            "HTTPS_PROXY": "http://u:p@proxy.local",
            "AUTH_PASSWORD_HASH": "fixture",
            "LC_ALL": "C",
            "PYTHONPATH": "something",
        }
    )
    assert env == {"HTTP_PROXY": "http://proxy.local", "LC_ALL": "C"}
