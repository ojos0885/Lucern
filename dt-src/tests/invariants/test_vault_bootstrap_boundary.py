"""Test managed vault bootstrap at the process boundary with isolated workspace paths."""

import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHILD = """
import io
import json
import os
import sys
from deeptutor.utils.secrets_vault import VaultLockedError, bootstrap_from_stdin, get_vault
from deeptutor.utils.subprocess_env import build_sanitized_env

action = sys.argv[1]
if action == "unmanaged":
    stream = io.BytesIO(b"caller-owned-input")
    managed = bootstrap_from_stdin(stream=stream)
    result = {"managed": managed, "input": stream.read().decode()}
else:
    managed = bootstrap_from_stdin(timeout=0.2) if action == "timeout" else bootstrap_from_stdin()
    vault = get_vault()
    result = {"managed": managed, "status": vault.status(),
              "marker_present": "DEEPTUTOR_VAULT_STDIN" in os.environ,
              "key_present": "LUCERN_VAULT_KEY" in os.environ}
    # Normal startup can invoke the bootstrap again when the CLI calls the runner.
    if managed:
        second = io.BytesIO(b"unused-on-reentry")
        result["second_managed"] = bootstrap_from_stdin(stream=second)
        result["second_input"] = second.read().decode()
    try:
        stored = vault.seal("local sample credential", aad_scope="model_catalog")
    except VaultLockedError as exc:
        result["seal_error"] = exc.status_code
    else:
        result["round_trip"] = vault.unseal(stored, aad_scope="model_catalog") == "local sample credential"
        result["encrypted"] = stored.startswith("lucern-vault:v1:")
    env = build_sanitized_env()
    result["child_env_keys"] = [key for key in env if "VAULT" in key.upper() or key.upper() == "DEEPTUTOR_DESKTOP_INSTANCE"]
print(json.dumps(result))
"""


def isolated_env(tmp_path):
    env = {
        key: value
        for key, value in os.environ.items()
        if "VAULT" not in key.upper() and key.upper() != "DEEPTUTOR_DESKTOP_INSTANCE"
    }
    workspace = tmp_path / "workspace"
    env.update(
        DEEPTUTOR_HOME=str(workspace),
        DEEPTUTOR_DATA_DIR=str(workspace / "data"),
        LUCERN_VAULT_PATH=str(tmp_path / "vault/kek.json"),
        PYTHONIOENCODING="utf-8",
        PYTHONDONTWRITEBYTECODE="1",
    )
    return env


def run_child(env, action, frame=b""):
    run = subprocess.run(
        [sys.executable, "-B", "-c", CHILD, action],
        cwd=ROOT,
        env=env,
        input=frame,
        capture_output=True,
        timeout=15,
        check=True,
    )
    return json.loads(run.stdout), run.stdout + run.stderr


def bootstrap_frame():
    key = os.urandom(32)
    return {
        "status": "unlocked",
        "kid": hashlib.sha256(b"lucern-kek-id:v1:" + key).hexdigest()[:8],
        "kek_b64": base64.b64encode(key).decode("ascii"),
    }


def test_ordinary_cli_leaves_caller_stdin_untouched(tmp_path):
    result, _ = run_child(isolated_env(tmp_path), "unmanaged")
    assert result == {"managed": False, "input": "caller-owned-input"}


def test_valid_pipe_unlocks_once_and_only_public_state_leaves_the_process(tmp_path):
    env = isolated_env(tmp_path)
    env.update(DEEPTUTOR_VAULT_STDIN="1", DEEPTUTOR_DESKTOP_INSTANCE="private-instance-marker")
    frame = bootstrap_frame()
    result, output = run_child(env, "stdin", json.dumps(frame).encode() + b"\n")
    assert result["managed"] is result["second_managed"] is True
    assert result["second_input"] == "unused-on-reentry"
    assert result["status"]["status"] == "unlocked"
    assert result["status"]["kid"] == frame["kid"]
    assert result["round_trip"] is result["encrypted"] is True
    assert not result["marker_present"]
    assert not result["child_env_keys"]
    assert frame["kek_b64"].encode() not in output
    assert b"local sample credential" not in output


@pytest.mark.parametrize("case", ["malformed", "excess", "wrong_kid", "locked", "unconfigured"])
def test_unusable_desktop_input_cannot_persist_a_plaintext_fallback(tmp_path, case):
    env = isolated_env(tmp_path)
    env.update(DEEPTUTOR_VAULT_STDIN="1", LUCERN_ALLOW_INSECURE_PLAINTEXT_VAULT="1")
    frame = bootstrap_frame()
    if case == "wrong_kid":
        frame["kid"] = f"{int(frame['kid'], 16) ^ 1:08x}"
    elif case == "excess":
        frame["padding"] = "x" * 4096
    elif case in {"locked", "unconfigured"}:
        frame = {"status": case, "kid": frame["kid"] if case == "locked" else None}
    payload = b"invalid-json" if case == "malformed" else json.dumps(frame).encode()
    result, output = run_child(env, "stdin", payload + b"\n")
    assert result["managed"] and not result["marker_present"]
    assert result["status"]["status"] == ("unconfigured" if case == "unconfigured" else "locked")
    assert result["seal_error"] == 428
    assert not result["child_env_keys"]
    if "kek_b64" in frame:
        assert frame["kek_b64"].encode() not in output
    assert not Path(env["LUCERN_VAULT_PATH"]).exists()


def test_open_silent_pipe_exits_locked_without_waiting_for_eof(tmp_path):
    env = isolated_env(tmp_path)
    env["DEEPTUTOR_VAULT_STDIN"] = "1"
    with subprocess.Popen(
        [sys.executable, "-B", "-c", CHILD, "timeout"],
        cwd=ROOT,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as proc:
        try:
            # Keep stdin open through wait; communicate() would close it and only test EOF.
            assert proc.wait(timeout=10) == 0
            result = json.loads(proc.stdout.read())
        finally:
            if proc.poll() is None:
                proc.kill()
    assert result["managed"] and result["status"]["status"] == "locked"
    assert result["seal_error"] == 428


def test_headless_env_key_is_consumed_and_excluded_from_descendants(tmp_path):
    env = isolated_env(tmp_path)
    frame = bootstrap_frame()
    env["LUCERN_VAULT_KEY"] = frame["kek_b64"]
    result, output = run_child(env, "headless")
    assert result["status"]["kid"] == frame["kid"]
    assert result["round_trip"] and result["encrypted"]
    assert not result["key_present"] and not result["child_env_keys"]
    assert frame["kek_b64"].encode() not in output


def test_recovered_desktop_unlocks_before_loading_the_protected_auth_secret(tmp_path):
    """Exercise the actual lazy ASGI entry point without importing auth in the test runner."""
    env = isolated_env(tmp_path)
    env.update(
        OPEN_DEEPTUTOR_TEST_HOME=env["DEEPTUTOR_HOME"],
        DEEPTUTOR_DESKTOP_LAZY_ROUTERS="1",
        DEEPTUTOR_DESKTOP_INSTANCE="only-this-instance",
    )
    frame = bootstrap_frame()
    child = """
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx

from deeptutor.utils.secret_box import read_protected_text, write_protected_text
from deeptutor.utils.secrets_vault import get_vault

data = Path(os.environ["DEEPTUTOR_DATA_DIR"])
config = data / "user/settings/auth.json"
config.parent.mkdir(parents=True, exist_ok=True)
config.write_text(json.dumps({"enabled": True}), encoding="utf-8")
secret = data / "system/auth/auth_secret"
frame = json.load(sys.stdin)
vault = get_vault()
vault.apply_bootstrap(frame)
write_protected_text(secret, "temporary signing secret")
assert secret.read_bytes().startswith(b"lucern-vault:")
vault.apply_bootstrap({"status": "locked", "kid": frame["kid"]})

from deeptutor.api.main import app, _router_loader

async def check():
    assert _router_loader.index_status == "valid"
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 5678))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        url = "/internal/maintenance/vault-unlock"
        request = {"kid": frame["kid"], "kek_b64": frame["kek_b64"]}
        assert (await client.post(url, json=request)).status_code == 404
        client.headers["x-deeptutor-instance"] = os.environ["DEEPTUTOR_DESKTOP_INSTANCE"]
        assert (await client.post(url, json={"x": "a" * 4096})).status_code == 413
        wrong = dict(request, kid="ffffffff" if frame["kid"] != "ffffffff" else "00000000")
        assert (await client.post(url, json=wrong)).status_code == 428
        assert vault.status()["status"] == "locked"
        assert "deeptutor.services.auth" not in sys.modules
        response = await client.post(url, json=request)
        assert response.status_code == 200 and response.json()["status"] == "unlocked"
        assert response.headers["cache-control"] == "no-store"
        assert frame["kek_b64"] not in response.text
        assert (await client.get("/api/auth/status")).json()["enabled"] is True
        assert read_protected_text(secret) == "temporary signing secret"

asyncio.run(check())
"""
    run = subprocess.run(
        [sys.executable, "-B", "-c", child],
        cwd=ROOT,
        env=env,
        input=json.dumps(frame).encode(),
        capture_output=True,
        timeout=60,
    )
    output = run.stdout + run.stderr
    if frame["kek_b64"].encode() in output or b"temporary signing secret" in output:
        pytest.fail("Sensitive data present in the child output.")
    assert run.returncode == 0, run.stderr.decode(errors="replace")
