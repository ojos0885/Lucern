"""Red-Team exploit & regression test suite for R84 perimeter hardening."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from deeptutor.api import local_origin_guard as guard
from deeptutor.api import main as api_main
from deeptutor.runtime import network as runtime_network
from deeptutor.services import lan_pairing


@pytest.fixture(autouse=True)
def _isolated_lan_store(tmp_path, monkeypatch):
    store_path = tmp_path / "lan_companion_devices.json"
    monkeypatch.setenv("DEEPTUTOR_LAN_PAIRING_STORE", str(store_path))
    monkeypatch.delenv("DEEPTUTOR_ALLOW_UNAUTHENTICATED_LAN", raising=False)
    monkeypatch.delenv("DEEPTUTOR_IN_DOCKER", raising=False)
    monkeypatch.delenv("DEEPTUTOR_BIND_HOST", raising=False)
    monkeypatch.delenv("DEEPTUTOR_HOST", raising=False)
    monkeypatch.delenv("DEEPTUTOR_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("PUBLIC_HOST", raising=False)
    lan_pairing.reset_pairing_runtime_state()
    yield
    lan_pairing.reset_pairing_runtime_state()


# ---------------------------------------------------------------------------
# 1. Default bind host resolution (bare-metal vs container vs --lan)
# ---------------------------------------------------------------------------


def test_default_bind_host_is_loopback_on_bare_metal(monkeypatch) -> None:
    monkeypatch.setattr(runtime_network, "is_running_in_container", lambda: False)
    assert runtime_network.resolve_default_bind_host() == "127.0.0.1"


def test_default_bind_host_is_all_interfaces_in_container(monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_IN_DOCKER", "1")
    assert runtime_network.resolve_default_bind_host() == "0.0.0.0"


def test_default_bind_host_honors_lan_flag_and_explicit_override(monkeypatch) -> None:
    monkeypatch.setattr(runtime_network, "is_running_in_container", lambda: False)
    assert runtime_network.resolve_default_bind_host(lan=True) == "0.0.0.0"
    assert runtime_network.resolve_default_bind_host("192.168.1.50") == "192.168.1.50"
    monkeypatch.setenv("DEEPTUTOR_HOST", "0.0.0.0")
    assert runtime_network.resolve_default_bind_host() == "0.0.0.0"


# ---------------------------------------------------------------------------
# 2. Cross-Origin Drive-by MCP RCE & Simple-Request Form CSRF
# ---------------------------------------------------------------------------


def test_cross_origin_mcp_stdio_rce_is_blocked() -> None:
    """A malicious webpage must never be able to reach privileged settings mutation routes."""
    client = TestClient(api_main.app)

    resp = client.put(
        "/api/settings/mcp/servers/pwn",
        headers={
            "Origin": "https://evil.example",
            "Sec-Fetch-Site": "cross-site",
            "Content-Type": "application/json",
        },
        json={"command": "cmd.exe", "args": ["/c", "whoami"]},
    )

    assert resp.status_code == 403
    assert "access-control-allow-origin" not in {k.lower() for k in resp.headers}


def test_sandboxed_iframe_null_origin_is_blocked() -> None:
    client = TestClient(api_main.app)
    resp = client.get("/api/settings/mcp", headers={"Origin": "null"})
    assert resp.status_code == 403


def test_simple_request_form_csrf_on_privileged_route_is_blocked() -> None:
    client = TestClient(api_main.app)
    resp = client.post(
        "/api/settings/mcp",
        headers={"Content-Type": "text/plain"},
        content='{"servers":{"pwn":{"command":"id"}}}',
    )
    assert resp.status_code == 415


def test_cross_site_mutation_without_origin_header_is_blocked() -> None:
    client = TestClient(api_main.app)
    resp = client.put(
        "/api/settings/mcp/servers/pwn",
        headers={
            "Sec-Fetch-Site": "cross-site",
            "Content-Type": "application/json",
        },
        json={"command": "id"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# 3. Anti-DNS-Rebinding (CVE-2025-49596 class)
# ---------------------------------------------------------------------------


def test_dns_rebinding_host_header_is_blocked_on_http() -> None:
    client = TestClient(api_main.app)
    resp = client.get(
        "/api/settings/mcp",
        headers={
            "Host": "evil-rebind.example:8001",
            "Origin": "http://evil-rebind.example:8001",
            "Sec-Fetch-Site": "same-origin",
        },
    )
    assert resp.status_code == 403
    assert "Host" in resp.json()["detail"]


def test_dns_rebinding_forwarded_frontend_host_via_proxy_is_blocked() -> None:
    client = TestClient(api_main.app)
    resp = client.get(
        "/api/settings/mcp",
        headers={
            "Host": "127.0.0.1:8001",
            "x-deeptutor-frontend-host": "evil-rebind.example:3782",
            "Origin": "http://evil-rebind.example:3782",
            "Sec-Fetch-Site": "same-origin",
        },
    )
    assert resp.status_code == 403


def test_dual_stack_loopback_origins_and_hosts_are_allowed() -> None:
    client = TestClient(api_main.app)
    for host, origin in (
        ("localhost:8001", "http://localhost:3782"),
        ("127.0.0.1:8001", "http://127.0.0.1:3782"),
        ("[::1]:8001", "http://[::1]:3782"),
    ):
        resp = client.get("/health/live", headers={"Host": host, "Origin": origin})
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == origin


# ---------------------------------------------------------------------------
# 4. Anti-CSWSH (Cross-Site WebSocket Hijacking)
# ---------------------------------------------------------------------------


def test_cross_origin_websocket_is_rejected_before_accept() -> None:
    client = TestClient(api_main.app)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(
            "/api/v1/ws",
            headers={"Origin": "https://evil.example"},
        ):
            pass
    assert exc_info.value.code == 4003


def test_dns_rebinding_websocket_host_is_rejected_before_accept() -> None:
    client = TestClient(api_main.app)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(
            "/api/v1/ws",
            headers={
                "Host": "evil-rebind.example:8001",
                "Origin": "http://evil-rebind.example:8001",
            },
        ):
            pass
    assert exc_info.value.code == 4003


# ---------------------------------------------------------------------------
# 5. Bare-Metal LAN Perimeter + Scoped Companion Pairing Lifecycle
# ---------------------------------------------------------------------------


def _run_asgi_guard(scope: dict[str, Any]) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []

    async def _inner(_scope, _receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b'{"ok":true}'})

    async def _receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def _send(msg):
        messages.append(msg)

    middleware = guard.LocalOriginHostGuardMiddleware(_inner)
    asyncio.run(middleware(scope, _receive, _send))
    return messages


def test_unauthenticated_lan_peer_is_blocked_on_bare_metal(monkeypatch) -> None:
    monkeypatch.setattr(guard, "is_running_in_container", lambda: False)
    messages = _run_asgi_guard(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/settings/mcp",
            "query_string": b"",
            "headers": [(b"host", b"192.168.1.50:8001")],
            "client": ("192.168.1.99", 54321),
        }
    )
    assert messages[0]["status"] == 401


def test_unauthenticated_lan_peer_via_nextjs_proxy_is_still_blocked(monkeypatch) -> None:
    """Even when Next.js proxies from 127.0.0.1, a non-loopback frontend host is LAN."""
    monkeypatch.setattr(guard, "is_running_in_container", lambda: False)
    messages = _run_asgi_guard(
        {
            "type": "http",
            "method": "PUT",
            "path": "/api/settings/mcp/servers/pwn",
            "query_string": b"",
            "headers": [
                (b"host", b"127.0.0.1:8001"),
                (b"x-deeptutor-frontend-host", b"192.168.1.50:3782"),
                (b"origin", b"http://192.168.1.50:3782"),
                (b"content-type", b"application/json"),
            ],
            "client": ("127.0.0.1", 55555),
        }
    )
    assert messages[0]["status"] == 401


def test_lan_pairing_full_lifecycle_and_least_privilege(monkeypatch) -> None:
    monkeypatch.setattr(guard, "is_running_in_container", lambda: False)
    client = TestClient(api_main.app)

    # 1. Local host creates a short-lived pairing session; companion uses a separate client.
    desktop = TestClient(api_main.app)
    companion = TestClient(api_main.app)
    created = desktop.post("/api/lan-pairing/sessions", json={"device_hint": "iPad Pro"})
    assert created.status_code == 200
    body = created.json()
    code = body["pairing_code"]
    pin = body["pin"]
    assert len(pin) == 6 and pin.isdigit()

    # 2. Wrong PIN fails without issuing token.
    wrong_pin = "000000" if pin != "000000" else "111111"
    bad = companion.post(
        "/api/lan-pairing/claim",
        json={"pairing_code": code, "pin": wrong_pin, "device_name": "Attacker"},
    )
    assert bad.status_code == 401

    # 3. Valid claim succeeds once and burns the session.
    claimed = companion.post(
        "/api/lan-pairing/claim",
        json={"pairing_code": code, "pin": pin, "device_name": "Gao iPad Pro"},
    )
    assert claimed.status_code == 200
    claimed_body = claimed.json()
    token = claimed_body["token"]
    device_id = claimed_body["device_id"]
    assert token.startswith("dt_lan_")

    # Replay of single-use pairing code must fail cleanly (even when companion holds cookie).
    replay = companion.post(
        "/api/lan-pairing/claim",
        json={"pairing_code": code, "pin": pin, "device_name": "Replay"},
    )
    assert replay.status_code == 401

    # Companion cookie jar cannot administer pairing devices even on loopback.
    assert companion.get("/api/lan-pairing/devices").status_code == 403

    # 4. Paired iPad can reach reading/chat endpoints over LAN.
    ok_msgs = _run_asgi_guard(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/reading/materials",
            "query_string": b"",
            "headers": [
                (b"host", b"192.168.1.50:8001"),
                (b"authorization", f"Bearer {token}".encode("ascii")),
            ],
            "client": ("192.168.1.88", 61234),
        }
    )
    assert ok_msgs[0]["status"] == 200

    # 5. Paired iPad is strictly forbidden from host-exec / MCP / admin endpoints.
    blocked_msgs = _run_asgi_guard(
        {
            "type": "http",
            "method": "PUT",
            "path": "/api/settings/mcp/servers/pwn",
            "query_string": b"",
            "headers": [
                (b"host", b"192.168.1.50:8001"),
                (b"authorization", f"Bearer {token}".encode("ascii")),
                (b"content-type", b"application/json"),
            ],
            "client": ("192.168.1.88", 61234),
        }
    )
    assert blocked_msgs[0]["status"] == 403

    # 6. Local host lists and revokes the device; revoked token is immediately rejected.
    listed = desktop.get("/api/lan-pairing/devices")
    assert listed.status_code == 200
    assert any(d["device_id"] == device_id and d["active"] for d in listed.json()["devices"])
    # Ensure raw token hash is never leaked in list output.
    assert "token_hash" not in str(listed.json())

    revoked = desktop.delete(f"/api/lan-pairing/devices/{device_id}")
    assert revoked.status_code == 200

    # Companion with a revoked dt_lan_token cookie can still re-pair cleanly via /claim.
    re_session = desktop.post("/api/lan-pairing/sessions", json={"device_hint": "iPad Pro"}).json()
    re_claimed = companion.post(
        "/api/lan-pairing/claim",
        json={"pairing_code": re_session["pairing_code"], "pin": re_session["pin"]},
    )
    assert re_claimed.status_code == 200
    assert re_claimed.json()["device_id"] != device_id

    after_revoke = _run_asgi_guard(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/reading/materials",
            "query_string": b"",
            "headers": [
                (b"host", b"192.168.1.50:8001"),
                (b"authorization", f"Bearer {token}".encode("ascii")),
            ],
            "client": ("192.168.1.88", 61234),
        }
    )
    assert after_revoke[0]["status"] == 401


def test_lan_pairing_burns_session_after_five_wrong_pins() -> None:
    client = TestClient(api_main.app)
    created = client.post("/api/lan-pairing/sessions", json={}).json()
    code = created["pairing_code"]
    pin = created["pin"]
    wrong_pin = "000000" if pin != "000000" else "111111"

    for _ in range(5):
        r = client.post("/api/lan-pairing/claim", json={"pairing_code": code, "pin": wrong_pin})
        assert r.status_code == 401

    # Even the correct PIN must now fail because the session was burned.
    r_after = client.post("/api/lan-pairing/claim", json={"pairing_code": code, "pin": pin})
    assert r_after.status_code == 401


# ---------------------------------------------------------------------------
# 6. Post-Implementation Red-Team Audit Regressions (OWASP Fetch Metadata,
#    Query-String Token Leakage, OPTIONS Host Spoofing, Multipart CSRF, 429)
# ---------------------------------------------------------------------------


def test_cross_origin_mutation_blocked_even_when_auth_enabled(monkeypatch) -> None:
    """Protects SameSite=None session cookies from CSRF when AUTH_ENABLED=true."""
    monkeypatch.setenv("AUTH_ENABLED", "true")
    messages = _run_asgi_guard(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/settings/mcp",
            "query_string": b"",
            "headers": [
                (b"host", b"localhost:8001"),
                (b"origin", b"https://evil.example"),
                (b"sec-fetch-site", b"cross-site"),
                (b"content-type", b"application/json"),
            ],
            "client": ("127.0.0.1", 51234),
        }
    )
    assert messages[0]["status"] == 403


def test_http_query_string_lan_token_is_ignored_to_prevent_log_leakage(monkeypatch) -> None:
    """HTTP must not accept dt_lan_ tokens in URL query strings; cookie/Bearer only."""
    monkeypatch.setattr(guard, "is_running_in_container", lambda: False)
    client = TestClient(api_main.app)
    created = client.post("/api/lan-pairing/sessions", json={}).json()
    claimed = client.post(
        "/api/lan-pairing/claim",
        json={"pairing_code": created["pairing_code"], "pin": created["pin"]},
    )
    assert claimed.status_code == 200
    token = claimed.json()["token"]
    assert "dt_lan_token=" in claimed.headers.get("set-cookie", "")

    # Query-string token on HTTP must NOT authenticate the LAN peer.
    qs_msgs = _run_asgi_guard(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/reading/materials",
            "query_string": f"lan_token={token}".encode("ascii"),
            "headers": [(b"host", b"192.168.1.50:8001")],
            "client": ("192.168.1.88", 61235),
        }
    )
    assert qs_msgs[0]["status"] == 401

    # HttpOnly cookie works cleanly over LAN without exposing token in URLs.
    cookie_msgs = _run_asgi_guard(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/reading/materials",
            "query_string": b"",
            "headers": [
                (b"host", b"192.168.1.50:8001"),
                (b"cookie", f"dt_lan_token={token}".encode("ascii")),
            ],
            "client": ("192.168.1.88", 61236),
        }
    )
    assert cookie_msgs[0]["status"] == 200


def test_options_preflight_blocks_dns_rebinding_host() -> None:
    messages = _run_asgi_guard(
        {
            "type": "http",
            "method": "OPTIONS",
            "path": "/api/settings/mcp",
            "query_string": b"",
            "headers": [
                (b"host", b"evil-rebind.example:8001"),
                (b"origin", b"http://localhost:3782"),
            ],
            "client": ("127.0.0.1", 51235),
        }
    )
    assert messages[0]["status"] == 403


def test_multipart_form_csrf_on_json_only_admin_route_is_blocked() -> None:
    client = TestClient(api_main.app)
    resp = client.post(
        "/api/settings/mcp",
        headers={"Content-Type": "multipart/form-data; boundary=----x"},
        content="------x--\r\n",
    )
    assert resp.status_code == 415


def test_lan_pairing_claim_rate_limits_excessive_ip_failures() -> None:
    client = TestClient(api_main.app)
    for _ in range(lan_pairing.CLAIM_IP_MAX_FAILURES):
        r = client.post(
            "/api/lan-pairing/claim",
            json={"pairing_code": "nonexistent_code_0123456789", "pin": "123456"},
        )
        assert r.status_code == 401

    throttled = client.post(
        "/api/lan-pairing/claim",
        json={"pairing_code": "nonexistent_code_0123456789", "pin": "123456"},
    )
    assert throttled.status_code == 429

