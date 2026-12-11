"""Health check for the whole local DeepTutor stack.

Run with the project venv python:
    .venv\\Scripts\\python.exe tests\\health_check.py

Checks, in order:
  1. local embedding service on 127.0.0.1:8123  (/health AND a real encode)
  2. DeepTutor backend on 127.0.0.1:8001          (auth enabled + llamaindex preflight)
  3. DeepTutor frontend on 127.0.0.1:3782         (GET /login -> 200)
  4. embedding config as resolved by DeepTutor     (must match what the service reports)

Design note: "process alive" is not "usable". A service that answers /health
but has no model loaded (`loaded: false`, `dim: null`) is DOWN for our purposes,
and auth silently disabled is a configuration regression, not a pass. The exit
code is 0 only when every check passes.

Exit codes: 0 = healthy, 1 = at least one failure.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import sys
import urllib.error
import urllib.request

from _paths import add_site_packages, install_root

ROOT = install_root()
add_site_packages(ROOT)

EMBED = "http://127.0.0.1:8123"
BACKEND = "http://127.0.0.1:8001"
FRONTEND = "http://127.0.0.1:3782"

EXPECT_MODEL = "qwen3-embedding-0.6b"
EXPECT_DIM = 1024
EXPECT_AUTH_ENABLED = True

failures: list[str] = []

# With auth enabled the preflight endpoint needs a session cookie. The password is
# taken from --password or DEEPTUTOR_ADMIN_PASSWORD; without it the check fails
# rather than silently passing an unauthenticated 401 as "not applicable".
COOKIE = os.environ.get("DEEPTUTOR_ADMIN_COOKIE", "")
USERNAME = os.environ.get("DEEPTUTOR_ADMIN_USER", "gaoyiyang797@gmail.com")
PASSWORD = os.environ.get("DEEPTUTOR_ADMIN_PASSWORD", "")
# A pre-minted session cookie, for environments where the admin password is not
# available to the checker (the user rotates it, as everyone should).
TOKEN = os.environ.get("DEEPTUTOR_ADMIN_TOKEN", "")


def get(url: str, timeout: float = 10.0, cookie: str | None = None):
    req = urllib.request.Request(url)
    token = cookie if cookie is not None else COOKIE
    if token:
        req.add_header("Cookie", token)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def login() -> tuple[bool, str]:
    """Log in and cache the session cookie; returns (ok, detail)."""
    global COOKIE
    if TOKEN:
        COOKIE = f"dt_token={TOKEN}"
        return True, "using DEEPTUTOR_ADMIN_TOKEN"
    if not PASSWORD:
        return False, "no --password / DEEPTUTOR_ADMIN_PASSWORD provided"
    data = json.dumps({"username": USERNAME, "password": PASSWORD}).encode("utf-8")
    req = urllib.request.Request(f"{BACKEND}/api/auth/login", data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.headers.get("Set-Cookie") or ""
            COOKIE = raw.split(";")[0]
            return bool(COOKIE), f"logged in as {USERNAME}"
    except urllib.error.HTTPError as exc:
        return False, f"login HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return False, repr(exc)


def post_json(url: str, payload: dict, timeout: float = 30.0):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        failures.append(name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--password", default=None, help="admin password (or DEEPTUTOR_ADMIN_PASSWORD)")
    parser.add_argument("--username", default=None, help="admin username")
    parser.add_argument("--token", default=None, help="pre-minted session token (dt_token value)")
    args = parser.parse_args(argv)
    global PASSWORD, USERNAME, TOKEN
    if args.password:
        PASSWORD = args.password
    if args.username:
        USERNAME = args.username
    if args.token:
        TOKEN = args.token

    # ---- 1. embedding service: process alive AND model loaded ----
    service_dim = None
    service_model = None
    try:
        st, body = get(f"{EMBED}/health")
        health = json.loads(body)
        service_model = health.get("model")
        service_dim = health.get("dim")
        loaded = health.get("loaded") is True
        ok = st == 200 and health.get("ok") is True and loaded and isinstance(service_dim, int) and service_dim > 0
        check(
            "embedding service",
            ok,
            f"model={service_model} device={health.get('device')} dim={service_dim} loaded={loaded}",
        )
    except Exception as exc:  # noqa: BLE001
        check("embedding service", False, repr(exc))

    # ---- 1b. embedding service: an actual encode, not just a status flag ----
    if service_dim:
        try:
            st, body = post_json(f"{EMBED}/v1/embeddings", {"input": "health check", "model": EXPECT_MODEL})
            payload = json.loads(body)
            vector = payload["data"][0]["embedding"]
            finite = all(isinstance(v, (int, float)) and math.isfinite(v) for v in vector)
            check(
                "embedding encode",
                st == 200 and len(payload.get("data", [])) == 1 and len(vector) == service_dim and finite,
                f"status={st} dim={len(vector)} finite={finite}",
            )
        except Exception as exc:  # noqa: BLE001
            check("embedding encode", False, repr(exc))

    # ---- 2. backend: auth must be ON, preflight must be green ----
    try:
        st, body = get(f"{BACKEND}/api/auth/status")
        status = json.loads(body)
        enabled = status.get("enabled")
        check(
            "backend auth status",
            st == 200 and enabled is EXPECT_AUTH_ENABLED,
            f"enabled={enabled} (expected {EXPECT_AUTH_ENABLED})",
        )
    except Exception as exc:  # noqa: BLE001
        check("backend auth status", False, repr(exc))

    if EXPECT_AUTH_ENABLED and not COOKIE:
        ok, detail = login()
        if not ok:
            print(f"[note] preflight needs a session: {detail}")

    try:
        st, body = get(f"{BACKEND}/api/knowledge-bases/rag-pipelines/llamaindex/preflight")
        preflight = json.loads(body)
        check("llamaindex preflight", st == 200 and preflight.get("ok") is True, json.dumps(preflight)[:160])
    except Exception as exc:  # noqa: BLE001
        check("llamaindex preflight", False, repr(exc))

    # ---- 3. frontend: a 404 must not pass ----
    try:
        st, _ = get(f"{FRONTEND}/login", timeout=20)
        check("frontend", st == 200, f"status={st}")
    except urllib.error.HTTPError as exc:
        check("frontend", False, f"status={exc.code}")
    except Exception as exc:  # noqa: BLE001
        check("frontend", False, repr(exc))

    # ---- 4. resolved config must agree with the service that is running ----
    try:
        from deeptutor.services.embedding.config import get_embedding_config

        cfg = get_embedding_config()
        detail = f"binding={cfg.binding} model={cfg.model} dim={cfg.dim} batch={cfg.batch_size}"
        ok = bool(cfg.model) and cfg.dim > 0
        if service_dim:
            ok = ok and cfg.dim == service_dim
        if service_model:
            ok = ok and cfg.model == service_model
        check("resolved embedding config", ok, detail)
    except Exception as exc:  # noqa: BLE001
        check("resolved embedding config", False, repr(exc))

    print()
    print("RESULT:", "OK" if not failures else f"{len(failures)} failure(s): {failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
