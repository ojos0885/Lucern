"""Exercise the actual packaged, standalone and CLI startup paths up to the listen boundary."""

import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
PASSPHRASE = "entrypoint fixture passphrase"
PROOF = "in-process test credential"
ENTRYPOINTS = {
    "desktop": ("deeptutor.api.desktop_server", ["9"]),
    "server": ("deeptutor.api.run_server", []),
    "cli": ("deeptutor_cli.main", ["serve", "--port", "9", "--reload"]),
    "interactive": ("deeptutor_cli.main", ["--unlock-vault", "serve", "--port", "9", "--reload"]),
}


def _windows_terminal():
    """Supply input to a genuine, hidden Windows console for the stdlib getpass implementation."""
    import ctypes
    from ctypes import wintypes
    import msvcrt

    class KeyInput(ctypes.Structure):
        _fields_ = [
            ("event_type", wintypes.WORD),
            ("pressed", wintypes.BOOL),
            ("repeat", wintypes.WORD),
            ("virtual_key", wintypes.WORD),
            ("scan_code", wintypes.WORD),
            ("character", wintypes.WCHAR),
            ("modifiers", wintypes.DWORD),
        ]

    terminal = open("CONIN$", "r", encoding="utf-8")
    sys.stdin = sys.__stdin__ = terminal
    fd = os.open("CONIN$", os.O_RDWR)
    try:
        write_input = ctypes.WinDLL("kernel32", use_last_error=True).WriteConsoleInputW
        write_input.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(KeyInput),
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        keys = [
            KeyInput(1, True, 1, 13 if char == "\r" else 0, 0, char, 0)
            for char in PASSPHRASE + "\r"
        ]
        records = (KeyInput * len(keys))(*keys)
        written = wintypes.DWORD()
        assert write_input(msvcrt.get_osfhandle(fd), records, len(keys), ctypes.byref(written))
        assert written.value == len(keys)
    finally:
        os.close(fd)


async def _mounted_status(app):
    import httpx

    address = httpx.ASGITransport(app=app, client=("127.0.0.1", 10000))
    async with httpx.AsyncClient(transport=address, base_url="http://127.0.0.1") as client:
        response = await client.get("/api/settings/vault/status")
        response.raise_for_status()
        forbidden = await client.post("/internal/maintenance/vault-unlock", json={})
        assert forbidden.status_code == 404
        foreign = await client.post(
            "/api/settings/vault/unlock",
            json={"passphrase": PASSPHRASE},
            headers={"Origin": "https://foreign.invalid"},
        )
        assert foreign.status_code == 403
        return response.json()


def _probe(entry, work):
    """This fresh process replaces only Uvicorn's actual listen/run calls."""
    import uvicorn
    from uvicorn.importer import import_from_string

    started_pid = os.getpid()
    if entry == "interactive" and os.name == "nt":
        _windows_terminal()

    def observe(app, *, workers, reload, **options):
        from deeptutor.services.config import load_system_settings
        from deeptutor.utils.secrets_vault import get_vault

        vault = get_vault()
        challenge = (work / "challenge").read_text(encoding="utf-8")
        assert vault.unseal(challenge, aad_scope="model_catalog") == PROOF
        mounted = asyncio.run(_mounted_status(import_from_string(app)))
        result = {
            "pid": os.getpid(),
            "parent": os.getppid(),
            "started_pid": started_pid,
            "kid": mounted["kid"],
            "state": mounted["status"],
            "managed": vault.managed,
            "consumed": "DEEPTUTOR_VAULT_STDIN" not in os.environ,
            "configured_workers": load_system_settings()["backend_workers"],
            "workers": workers,
            "reload": reload,
        }
        (work / "observed.json").write_text(json.dumps(result), encoding="utf-8")

    def server_run(server, *args, **kwargs):
        observe(server.config.app, workers=server.config.workers, reload=server.config.reload)

    uvicorn.run = observe
    uvicorn.Server.run = server_run
    module, args = ENTRYPOINTS[entry]
    sys.argv = [module, *args]
    runpy.run_module(module, run_name="__main__")


def _environment(tmp_path):
    home = tmp_path / "workspace"
    home.mkdir()
    env = {
        name: value
        for name, value in os.environ.items()
        if name.upper()
        in {
            "PATH",
            "PATHEXT",
            "WINDIR",
            "SYSTEMROOT",
            "APPDATA",
            "LOCALAPPDATA",
            "TMP",
            "TEMP",
            "TMPDIR",
            "USERPROFILE",
            "HOME",
            "LANG",
            "LC_ALL",
        }
    }
    return {
        **env,
        "PYTHONPATH": str(ROOT),
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "DEEPTUTOR_HOME": str(home),
        "DEEPTUTOR_DATA_DIR": str(home / "data"),
        "LUCERN_VAULT_PATH": str(tmp_path / "vault/kek.json"),
        "DEEPTUTOR_BACKEND_WORKERS": "3",
        "DEEPTUTOR_DEV_RELOAD": "1",
        "DEEPTUTOR_DESKTOP_LAZY_ROUTERS": "1",
        "DEEPTUTOR_VERSION_CHECK_ENABLED": "0",
        "BACKEND_PORT": "9",
    }


def _run(entry, work, env, frame=None):
    cmd = [sys.executable, "-B", str(Path(__file__).resolve()), entry, str(work)]
    options = {
        "cwd": env["DEEPTUTOR_HOME"],
        "env": env,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
    }
    if frame is not None:
        options["stdin"] = subprocess.PIPE
    elif os.name == "nt":
        hidden = subprocess.STARTUPINFO()
        hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        hidden.wShowWindow = 0
        options.update(creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=hidden)
    else:
        import pty

        master, slave = pty.openpty()
        options.update(stdin=slave, start_new_session=True)
    try:
        with subprocess.Popen(cmd, **options) as child:
            try:
                if frame is None and os.name != "nt":
                    os.write(master, (PASSPHRASE + "\n").encode())
                output, _ = child.communicate(input=frame, timeout=90)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
                raise
            assert child.returncode == 0, output.decode("utf-8", errors="replace")[-4000:]
            observed = json.loads((work / "observed.json").read_text(encoding="utf-8"))
            assert observed["pid"] == observed["started_pid"]
            # Windows venvs may use a forwarding python.exe to start the actual interpreter.
            if os.name == "nt" and observed["pid"] != child.pid:
                assert observed["parent"] == child.pid
            else:
                assert observed["pid"] == child.pid
            return observed, output
    finally:
        if frame is None and os.name != "nt":
            os.close(master)
            os.close(slave)


@pytest.mark.parametrize("entry", ["desktop", "server", "cli"])
def test_managed_stdin_reaches_the_mounted_application_in_the_launching_process(entry, tmp_path):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    env = _environment(tmp_path)
    env["DEEPTUTOR_VAULT_STDIN"] = "1"
    if entry == "desktop":
        env["DEEPTUTOR_DESKTOP_INSTANCE"] = "entrypoint-test-instance"
    key, nonce = os.urandom(32), os.urandom(12)
    kid = hashlib.sha256(b"lucern-kek-id:v1:" + key).hexdigest()[:8]
    prefix = f"lucern-vault:v1:{kid}:"
    body = AESGCM(key).encrypt(nonce, PROOF.encode(), (prefix + "model_catalog").encode())
    token = prefix + base64.urlsafe_b64encode(nonce + body).rstrip(b"=").decode()
    (tmp_path / "challenge").write_text(token, encoding="utf-8")
    encoded_key = base64.b64encode(key).decode()
    frame = json.dumps({"status": "unlocked", "kid": kid, "kek_b64": encoded_key}).encode() + b"\n"
    received, output = _run(entry, tmp_path, env, frame)
    assert received["managed"] and received["consumed"]
    assert received["kid"] == kid and received["state"] == "unlocked"
    assert received["configured_workers"] == 3
    assert received["workers"] == 1 and received["reload"] is False
    assert encoded_key.encode() not in output and PROOF.encode() not in output


def test_unlock_vault_option_unlocks_the_same_serving_process_via_real_terminal(
    tmp_path, monkeypatch
):
    env = _environment(tmp_path)
    for name in tuple(os.environ):
        if "VAULT" in name.upper():
            monkeypatch.delenv(name)
    for name in ("DEEPTUTOR_HOME", "DEEPTUTOR_DATA_DIR", "LUCERN_VAULT_PATH"):
        monkeypatch.setenv(name, env[name])
    from deeptutor.utils.secrets_vault import SecretsVault

    initial = SecretsVault()
    kid = initial.add_passphrase_slot(PASSPHRASE)["kid"]
    token = initial.seal(PROOF, aad_scope="model_catalog")
    (tmp_path / "challenge").write_text(token, encoding="utf-8")
    received, output = _run("interactive", tmp_path, env)
    assert not received["managed"]
    assert received["kid"] == kid and received["state"] == "unlocked"
    assert received["configured_workers"] == 3
    assert received["workers"] == 1 and received["reload"] is False
    assert PASSPHRASE.encode() not in output and PROOF.encode() not in output


if __name__ == "__main__":
    _probe(sys.argv[1], Path(sys.argv[2]))
