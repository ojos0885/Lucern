#!/usr/bin/env python
"""Pick free ports for the DeepTutor desktop client (A10).

Writes two files into data/:

    ports.env    KEY=VALUE lines that the .cmd launchers can parse with `for /f`
    ports.json   same values, for splash-server.py and the splash page

Rules:
  * preferred ports come from the environment (DT_BACKEND_PORT / DT_FRONTEND_PORT)
    or default to 8001 / 3782;
  * a port counts as "ours" and is reused when something already answers on it
    with the DeepTutor health payload -- that is the single-instance case and we
    must not silently move to another port;
  * if the port is taken by a *foreign* process we walk forward until a free one
    is found (never further than +20) and remember it in the env file.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
MAX_STEP = 20


def _free(port: int) -> bool:
    """Exclusively bind on Windows so existing listeners on any interface are respected."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            if os.name == "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


def _ours(port: int, path: str) -> bool:
    """True when a DeepTutor process of ours already listens on this port.

    Probe the *API* endpoints, not the pages: ``/`` is server-rendered and the
    word "DeepTutor" can sit past the first few KB (measured: not within the
    first 3 KB), which made a running frontend look foreign and shifted it to
    3783 -- the splash page then pointed at a port nothing listened on.
    The frontend proxy answers ``/api/warmup`` with the backend's JSON, so that
    is a reliable "this is us" signal for both ports.
    """
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2.0) as resp:
            body = resp.read(4000).decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False
    if path == "/api/warmup":
        return '"status"' in body
    if path == "/health":
        return '"ok"' in body
    return "<title>DeepTutor" in body or "DeepTutor" in body


def _choose(preferred: int, path: str, reserved: set[int]) -> tuple[int, str]:
    """Return (port, state) where state is free|ours|shifted."""
    if preferred not in reserved and _free(preferred):
        return preferred, "free"
    if preferred not in reserved and _ours(preferred, path):
        return preferred, "ours"
    for offset in range(1, MAX_STEP + 1):
        candidate = preferred + offset
        if candidate <= 65535 and candidate not in reserved and _free(candidate):
            return candidate, "shifted"
    return preferred, "blocked"


def select_ports() -> dict[str, str]:
    backend_pref = int(os.environ.get("DT_BACKEND_PORT", "8001"))
    frontend_pref = int(os.environ.get("DT_FRONTEND_PORT", "3782"))
    splash_pref = int(os.environ.get("DT_SPLASH_PORT", "8099"))

    if not all(1 <= value <= 65535 for value in (backend_pref, frontend_pref, splash_pref)):
        raise ValueError("Desktop ports must be between 1 and 65535")

    backend, backend_state = _choose(backend_pref, "/api/warmup", set())
    frontend, frontend_state = _choose(frontend_pref, "/api/warmup", {backend})
    splash, splash_state = _choose(splash_pref, "/health", {backend, frontend})

    return {
        "BACKEND_PORT": str(backend),
        "FRONTEND_PORT": str(frontend),
        "SPLASH_PORT": str(splash),
        "BACKEND_PREFERRED": str(backend_pref),
        "FRONTEND_PREFERRED": str(frontend_pref),
        "SPLASH_PREFERRED": str(splash_pref),
        "BACKEND_STATE": backend_state,
        "FRONTEND_STATE": frontend_state,
        "SPLASH_STATE": splash_state,
    }


def save_ports(values: dict[str, str]) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "ports.env").write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8"
    )
    (DATA / "ports.json").write_text(json.dumps(values, indent=2), encoding="utf-8")


def main() -> int:
    values = select_ports()
    save_ports(values)
    for name in ("BACKEND", "FRONTEND", "SPLASH"):
        print(f"{name.lower()}={values[name + '_PORT']}({values[name + '_STATE']})", flush=True)
    return 3 if "blocked" in values.values() else 0


if __name__ == "__main__":
    sys.exit(main())
