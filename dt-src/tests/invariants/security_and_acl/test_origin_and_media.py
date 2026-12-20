from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import patch

import pytest

from deeptutor.utils.net_guard import validate_outbound_url

DT_SRC = Path(__file__).resolve().parents[3]


DEEPTUTOR_ROOT = DT_SRC / "deeptutor"


ROUTERS_ROOT = DEEPTUTOR_ROOT / "api" / "routers"


def _collect_all_fastapi_paths() -> set[str]:
    from deeptutor.api.main import app

    paths: set[str] = set()
    # Expand both eager FastAPI routes and lazy _IncludedRouter wrappers cleanly (R23-LOW-04).
    for route in app.routes:
        path = getattr(route, "path", None)
        if isinstance(path, str):
            paths.add(path)
        sub_routes = getattr(route, "routes", None)
        if isinstance(sub_routes, (list, tuple)):
            prefix = str(getattr(route, "prefix", "") or "")
            for sub in sub_routes:
                sub_path = getattr(sub, "path", None)
                if isinstance(sub_path, str):
                    paths.add(f"{prefix}{sub_path}")
    try:
        schema = app.openapi()
        if isinstance(schema, dict) and isinstance(schema.get("paths"), dict):
            paths.update(str(p) for p in schema["paths"].keys())
    except Exception:
        pass
    return paths


def test_local_origin_guard_prefixes_match_real_routes() -> None:
    """SEC-C2 class invariant: no typo'd guard prefix may silently match 0 real routes."""
    from deeptutor.api import local_origin_guard as guard

    all_paths = _collect_all_fastapi_paths()

    # Prefixes intentionally retained as defense-in-depth for optional/stripped modules
    # or exact middleware mounts that may not be mounted in every profile.
    explicit_optional_prefixes = {
        "/api/system/update",
        "/api/clipper/tokens",
        "/api/clipper/ingest",
        "/api/lan-pairing/sessions",
        "/api/lan-pairing/devices",
        "/api/question-notebook/practice/reminders",
        "/api/question-notebook/practice/curated-packs",
        "/api/question-notebook/practice/pocket",
        "/api/video-learning/settings",
        "/api/settings/mcp",
        "/api/settings/models",
        "/api/settings/system",
        "/api/space/cli-apps",
        "/api/space/mcp",
        "/api/v1/ws",
        "/files/attachments",
        "/files/outputs",
    }

    checked = list(guard.HIGH_RISK_MUTATION_PREFIXES) + list(guard._LAN_COMPANION_DENIED_SUBPATHS)
    missing: list[str] = []
    for prefix in checked:
        if prefix in explicit_optional_prefixes:
            continue
        matched = any(p == prefix or p.startswith(prefix + "/") for p in all_paths)
        if not matched:
            missing.append(prefix)

    assert not missing, (
        "local_origin_guard.py contains path prefixes that match ZERO real mounted FastAPI routes "
        f"(likely path typo like SEC-C2): {missing}"
    )

    # Specifically assert the critical WebDAV, AnkiConnect, and browser-repair paths are guarded
    for critical_path in (
        "/api/question-notebook/practice/sync/webdav/pair-link",
        "/api/question-notebook/practice/sync/webdav/config",
        "/api/question-notebook/practice/export/anki-connect",
        "/api/reading/browser-repair",
        "/api/reading/browser-diagnostics",
    ):
        assert not guard.is_lan_companion_allowed_path(critical_path, "POST"), (
            f"Paired LAN companion must be DENIED POST {critical_path}"
        )
        assert not guard.is_lan_companion_allowed_path(critical_path, "GET"), (
            f"Paired LAN companion must be DENIED GET {critical_path}"
        )


@pytest.mark.asyncio
async def test_lan_companion_contextvar_propagates_real_dataclass(monkeypatch) -> None:
    """SEC-C1 class invariant: LocalOriginHostGuardMiddleware propagates real LanCompanionDevice."""
    from deeptutor.api import local_origin_guard as guard
    from deeptutor.services.lan_pairing import LanCompanionDevice

    fake_device = LanCompanionDevice(
        device_id="dev-test-1",
        device_name="Test Phone",
        created_at="2026-11-23T00:00:00+00:00",
        last_seen_at="2026-11-23T00:00:00+00:00",
        scope="companion",
    )
    monkeypatch.setattr(
        guard, "verify_lan_token", lambda tok: fake_device if tok == "dt_lan_valid" else None
    )

    observed: dict[str, object] = {}

    async def inner_app(scope, receive, send):
        observed["companion"] = guard.get_lan_companion_device()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    middleware = guard.LocalOriginHostGuardMiddleware(inner_app)
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/sync/status",
        "headers": [
            (b"host", b"192.168.1.10:8001"),
            (b"authorization", b"Bearer dt_lan_valid"),
        ],
        "client": ("192.168.1.25", 54321),
    }

    sent: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        sent.append(msg)

    await middleware(scope, receive, send)
    assert sent and sent[0]["status"] == 200
    assert observed.get("companion") is not None, (
        "SEC-C1 regression: get_lan_companion_device() returned None for a real LanCompanionDevice!"
    )


def test_all_inline_file_responses_enforce_sandbox_and_nosniff() -> None:
    """SEC-H2 class invariant: every inline FileResponse route must harden CSP: sandbox + nosniff."""
    offenders: list[str] = []
    for py_file in sorted(ROUTERS_ROOT.rglob("*.py")):
        source = py_file.read_text(encoding="utf-8", errors="ignore")
        if "FileResponse(" not in source or "inline" not in source:
            continue
        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            seg = ast.get_source_segment(source, node) or ""
            if "FileResponse(" not in seg:
                continue
            if (
                'content_disposition_type="inline"' not in seg
                and "content_disposition_type='inline'" not in seg
            ):
                continue
            # Check that either headers= sets CSP/nosniff OR calls a shared safe file-response helper
            has_csp = (
                "Content-Security-Policy" in seg or "sandbox" in seg
            ) and "X-Content-Type-Options" in seg
            has_helper = "_safe_inline_file_response" in seg or "safe_inline_file_response" in seg
            if not (has_csp or has_helper):
                offenders.append(f"{py_file.relative_to(DT_SRC)}:{node.lineno}:{node.name}")

    assert not offenders, (
        "SEC-H2 regression: inline FileResponse routes missing CSP: sandbox + X-Content-Type-Options: nosniff: "
        f"{offenders}"
    )


def test_reading_media_routes_enforce_material_authorization() -> None:
    """SEC-H2 IDOR invariant: reading material media routes must call assert_learning_material."""
    reading_py = ROUTERS_ROOT / "reading.py"
    source = reading_py.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for fn_name in ("list_material_media", "get_material_media"):
        fn = next(
            (
                n
                for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == fn_name
            ),
            None,
        )
        assert fn is not None, f"Missing expected handler {fn_name}"
        seg = ast.get_source_segment(source, fn) or ""
        assert "assert_learning_material" in seg, (
            f"SEC-H2 IDOR regression: {fn_name} omits assert_learning_material(material_id)"
        )


def test_login_rate_limiter_resists_spoofed_xff_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    """HIGH-01 invariant: rotating X-Forwarded-For headers from loopback must NEVER bypass login 429."""
    from types import SimpleNamespace

    from fastapi import HTTPException

    from deeptutor.api.routers import auth as auth_mod

    for trust_flag in ("0", "1"):
        monkeypatch.setenv("DEEPTUTOR_TRUST_PROXY_HEADERS", trust_flag)
        auth_mod.reset_login_rate_limiter()
        blocked = False
        for i in range(18):
            fake_req = SimpleNamespace(
                client=SimpleNamespace(host="127.0.0.1"),
                headers={"x-forwarded-for": f"203.0.113.{i + 1}, 198.51.100.{i + 1}"},
            )
            client_ip = auth_mod._login_client_ip(fake_req)  # type: ignore[arg-type]
            if trust_flag == "0":
                assert client_ip == "127.0.0.1"
            else:
                # Must select RIGHTMOST non-loopback IP, never leftmost spoofed entry!
                assert client_ip == f"198.51.100.{i + 1}"
            try:
                auth_mod._check_login_rate_limit(client_ip, "victim_user")
            except HTTPException as exc:
                assert exc.status_code == 429
                blocked = True
                break
            auth_mod._record_login_failure(client_ip, "victim_user")
        assert blocked, (
            f"Login rate limiter bypassed with rotating X-Forwarded-For (trust={trust_flag})"
        )
    auth_mod.reset_login_rate_limiter()


def test_bug42_wildcard_dns_rebinding_blocked_under_fake_ip_proxy():
    fake_ip_dns = [(2, 1, 6, "", ("198.18.4.118", 443))]
    with patch("deeptutor.utils.net_guard.socket.getaddrinfo", return_value=fake_ip_dns):
        for bad in (
            "https://127.0.0.1.nip.io/secret",
            "https://169.254.169.254.nip.io/latest/meta-data/",
            "https://10-0-0-1.sslip.io/admin",
            "https://127-0-0-1.xip.io/",
            "https://0x7f000001.nip.io/",
            "https://7f000001.nip.io/",
            "https://fe80--1.sslip.io/",
            "https://foo.localtest.me/",
            "https://sub.lvh.me/",
        ):
            with pytest.raises(ValueError):
                validate_outbound_url(bad, allow_fake_ip=True, lan_whitelist=[])
        # Exercise both proxy modes without relying on local operator settings.
        public = "https://example.com/docs"
        with pytest.raises(ValueError):
            validate_outbound_url(public, allow_fake_ip=False, lan_whitelist=[])
        assert validate_outbound_url(public, allow_fake_ip=True, lan_whitelist=[]) == public
        with pytest.raises(ValueError):
            validate_outbound_url(
                "https://198.18.4.118/docs", allow_fake_ip=False, lan_whitelist=[]
            )
        with pytest.raises(ValueError):
            validate_outbound_url("https://10.0.0.1/docs", allow_fake_ip=True, lan_whitelist=[])
