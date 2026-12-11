"""Unit & integration tests for P2 Track T2:

- AES-256-GCM + scrypt(32768, 8, 1) setup shortcodes (``lucern://setup`` & ``LUCERN-SETUP-1:``)
- Strict SSRF ``base_url`` validation, plaintext key rejection, zip-bomb cap, warnings & Vault apply
- Scoped LAN ``family_proxy`` tokens, ``local_origin_guard`` scope enforcement & strict-JSON prefixes
- Isolated LAN ``family_proxy_server`` socket listener lifecycle, claim isolation, model whitelist,
  atomic daily quota (429), SSE streaming, and zero credential/base_url leakage
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import secrets
import zlib

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
import pytest

from deeptutor.api import local_origin_guard as guard
from deeptutor.api import main as api_main
from deeptutor.services import lan_pairing, setup_shortcode
from deeptutor.services.config.model_catalog import ModelCatalogService
from deeptutor.services.practice import family_proxy_server
from deeptutor.utils.secrets_vault import LIVE_SECRETS, get_vault


@pytest.fixture(autouse=True)
def _isolated_t2_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    home = tmp_path / "workspace"
    data_dir = home / "data"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_dir))
    monkeypatch.setenv("DEEPTUTOR_LAN_PAIRING_STORE", str(tmp_path / "lan_devices.json"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault" / "kek.json"))
    monkeypatch.delenv("DEEPTUTOR_ALLOW_UNAUTHENTICATED_LAN", raising=False)

    vault = get_vault()
    vault.add_passphrase_slot("p2-t2-test-passphrase")

    catalog_path = data_dir / "user" / "settings" / "model_catalog.json"
    catalog_svc = ModelCatalogService(catalog_path)
    monkeypatch.setattr(setup_shortcode, "get_model_catalog_service", lambda: catalog_svc)

    lan_pairing.reset_pairing_runtime_state()
    family_proxy_server.stop_family_proxy_server()
    yield catalog_svc
    family_proxy_server.stop_family_proxy_server()
    lan_pairing.reset_pairing_runtime_state()


async def _raw_http(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
) -> tuple[int, dict[str, str], bytes]:
    reader, writer = await asyncio.open_connection(host, port)
    try:
        req_headers = {"Host": f"{host}:{port}", "Connection": "close", **(headers or {})}
        if body:
            req_headers["Content-Length"] = str(len(body))
        head = (
            f"{method} {path} HTTP/1.1\r\n"
            + "\r\n".join(f"{k}: {v}" for k, v in req_headers.items())
            + "\r\n\r\n"
        )
        writer.write(head.encode("latin-1") + body)
        await writer.drain()
        raw = await asyncio.wait_for(reader.read(), timeout=10.0)
    finally:
        writer.close()
        await writer.wait_closed()

    header_part, _, resp_body = raw.partition(b"\r\n\r\n")
    lines = header_part.decode("latin-1").split("\r\n")
    status = int(lines[0].split(" ")[1])
    resp_hdrs: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, _, v = line.partition(":")
            resp_hdrs[k.strip().lower()] = v.strip()
    return status, resp_hdrs, resp_body


def _run_asgi_guard(scope: dict) -> list[dict]:
    messages: list[dict] = []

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


# ---------------------------------------------------------------------------
# 1. Setup Shortcode Crypto, SSRF, Zip-Bomb, Warnings, Vault & API Router
# ---------------------------------------------------------------------------


def test_setup_shortcode_encode_preview_apply_roundtrip(
    _isolated_t2_env: ModelCatalogService,
) -> None:
    client = TestClient(api_main.app)
    synthetic_key = "ms-synthetic-fixture-key-0123456789abcdef"

    enc_resp = client.post(
        "/api/setup-shortcode/encode",
        json={
            "mode": "key",
            "pin": "482910",
            "provider": "modelscope",
            "model": "Qwen/Qwen3-8B",
            "base_url": "https://api-inference.modelscope.cn/v1",
            "api_key": synthetic_key,
            "daily_soft_cap": 90,
            "expires_in_days": 14,
        },
    )
    assert enc_resp.status_code == 200
    assert enc_resp.headers.get("cache-control") == "no-store"
    encoded = enc_resp.json()
    assert encoded["uri"].startswith("lucern://setup?v=1&d=")
    assert encoded["shortcode"].startswith("LUCERN-SETUP-1:")
    assert encoded["warnings"] == []
    assert synthetic_key not in json.dumps(encoded)

    # Preview via LUCERN-SETUP-1: format
    prev_resp = client.post(
        "/api/setup-shortcode/preview",
        json={"raw_code": encoded["shortcode"], "pin": "482910"},
    )
    assert prev_resp.status_code == 200
    assert prev_resp.headers.get("cache-control") == "no-store"
    preview = prev_resp.json()
    assert preview["valid"] is True
    assert preview["mode"] == "key"
    assert preview["provider"] == "modelscope"
    assert preview["model"] == "Qwen/Qwen3-8B"
    assert preview["is_official_host"] is True
    assert preview["key_hint"] == encoded["key_hint"]
    assert synthetic_key not in json.dumps(preview)

    # Wrong PIN fails cleanly
    bad_pin = client.post(
        "/api/setup-shortcode/preview",
        json={"raw_code": encoded["uri"], "pin": "000000"},
    )
    assert bad_pin.status_code == 400
    assert bad_pin.json()["detail"]["code"] == "invalid_pin_or_corrupt"

    # Apply via lucern:// URI -> LIVE_SECRETS + sealed vault + model_catalog.json
    apply_resp = client.post(
        "/api/setup-shortcode/apply",
        json={"raw_code": encoded["uri"], "pin": "482910", "activate": True},
    )
    assert apply_resp.status_code == 200
    assert apply_resp.headers.get("cache-control") == "no-store"
    applied = apply_resp.json()
    assert applied["ok"] is True
    assert applied["profile_id"] == "shortcode-modelscope"
    assert synthetic_key not in json.dumps(applied)
    assert LIVE_SECRETS.contains(synthetic_key)

    raw_disk = _isolated_t2_env.path.read_text(encoding="utf-8")
    assert synthetic_key not in raw_disk
    loaded_catalog = _isolated_t2_env.load()
    llm_bucket = loaded_catalog["services"]["llm"]
    assert llm_bucket["active_profile_id"] == "shortcode-modelscope"
    saved_profile = next(p for p in llm_bucket["profiles"] if p["id"] == "shortcode-modelscope")
    assert saved_profile["api_key"] == synthetic_key


def test_setup_shortcode_rejects_plaintext_key_and_zip_bomb_and_ssrf() -> None:
    # 1. Plaintext flags.bit0 == 0 MUST be rejected
    plaintext_payload = zlib.compress(
        json.dumps(
            {
                "mode": "key",
                "provider": "zhipu",
                "model": "glm-4.7-flash",
                "base_url": "https://open.bigmodel.cn/api/paas/v4",
                "api_key": "plaintext-secret-value-0001",
                "exp": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat(),
            }
        ).encode("utf-8")
    )
    envelope = bytes([1, 0]) + secrets.token_bytes(16 + 12) + plaintext_payload
    raw_plain = "LUCERN-SETUP-1:" + base64.urlsafe_b64encode(envelope).rstrip(b"=").decode("ascii")
    with pytest.raises(setup_shortcode.ShortcodeError) as exc_info:
        setup_shortcode.preview_setup_shortcode(raw_code=raw_plain, pin="1234")
    assert exc_info.value.code == "plaintext_key_forbidden"

    # 2. Bounded zlib decompression rejects > 64 KiB zip-bomb
    bomb_bytes = b"A" * (70 * 1024)
    compressed_bomb = zlib.compress(bomb_bytes, 9)
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = setup_shortcode._derive_key("1234", salt)
    ct = AESGCM(key).encrypt(nonce, compressed_bomb, setup_shortcode.AAD)
    bomb_env = bytes([1, 1]) + salt + nonce + ct
    bomb_code = "LUCERN-SETUP-1:" + base64.urlsafe_b64encode(bomb_env).rstrip(b"=").decode("ascii")
    with pytest.raises(setup_shortcode.ShortcodeError) as bomb_exc:
        setup_shortcode.preview_setup_shortcode(raw_code=bomb_code, pin="1234")
    assert bomb_exc.value.code == "invalid_shortcode"

    # 3. SSRF validation
    for bad_key_url in (
        "http://open.bigmodel.cn/api/paas/v4",
        "https://127.0.0.1/v1",
        "https://192.168.1.20:8443/v1",
        "https://169.254.169.254/latest",
        "https://127.0.0.1.nip.io/v1",
        "https://user:pass@openrouter.ai/api/v1",
    ):
        with pytest.raises(setup_shortcode.ShortcodeError) as ssrf_exc:
            setup_shortcode.validate_shortcode_base_url(bad_key_url, mode="key")
        assert ssrf_exc.value.code == "unsafe_base_url"

    for bad_lan_url in (
        "https://192.168.1.10:9000/api/family-proxy/v1",
        "http://127.0.0.1:9000/api/family-proxy/v1",
        "http://8.8.8.8:9000/api/family-proxy/v1",
        "http://169.254.169.254:80/api/family-proxy/v1",
        "http://192.168.1.10:9000/api/settings",
    ):
        with pytest.raises(setup_shortcode.ShortcodeError) as lan_exc:
            setup_shortcode.validate_shortcode_base_url(bad_lan_url, mode="lan_proxy")
        assert lan_exc.value.code == "unsafe_base_url"

    assert (
        setup_shortcode.validate_shortcode_base_url(
            "http://192.168.1.10:9000/api/family-proxy/v1", mode="lan_proxy"
        )
        == "http://192.168.1.10:9000/api/family-proxy/v1"
    )


def test_setup_shortcode_warnings_master_key_and_untrusted_host() -> None:
    enc = setup_shortcode.encode_setup_shortcode(
        mode="key",
        pin="7391",
        provider="openai",
        model="gpt-4o-mini",
        base_url="https://relay.example/v1",
        api_key="sk-proj-synthetic-admin-like-0123456789",
    )
    assert "master_key_detected" in enc["warnings"]
    assert "untrusted_base_url" in enc["warnings"]

    preview = setup_shortcode.preview_setup_shortcode(raw_code=enc["shortcode"], pin="7391")
    assert preview["is_official_host"] is False
    assert "master_key_detected" in preview["warnings"]
    assert "untrusted_base_url" in preview["warnings"]


def test_setup_shortcode_lan_proxy_mints_dt_lan_token_and_applies(
    _isolated_t2_env: ModelCatalogService,
) -> None:
    client = TestClient(api_main.app)
    enc_resp = client.post(
        "/api/setup-shortcode/encode",
        json={
            "mode": "lan_proxy",
            "pin": "5588",
            "provider": "family_proxy",
            "model": "glm-4.7-flash",
            "base_url": "http://192.168.1.22:9123/api/family-proxy/v1",
            "daily_soft_cap": 50,
            "expires_in_days": 7,
            "allowed_models": ["glm-4.7-flash", "Qwen/Qwen3-8B"],
        },
    )
    assert enc_resp.status_code == 200
    assert family_proxy_server.get_family_proxy_port() is not None
    devices = lan_pairing.list_lan_devices()
    assert len(devices) == 1
    assert devices[0]["scope"] == "family_proxy"
    assert devices[0]["allowed_models"] == ["glm-4.7-flash", "Qwen/Qwen3-8B"]

    apply_resp = client.post(
        "/api/setup-shortcode/apply",
        json={"raw_code": enc_resp.json()["uri"], "pin": "5588", "activate": True},
    )
    assert apply_resp.status_code == 200
    applied = apply_resp.json()
    assert applied["mode"] == "lan_proxy"
    assert applied["profile_id"] == "shortcode-family-proxy"
    catalog = _isolated_t2_env.load()
    profile = next(
        p for p in catalog["services"]["llm"]["profiles"] if p["id"] == "shortcode-family-proxy"
    )
    assert profile["api_key"].startswith("dt_lan_")
    assert profile["binding"] == "openai"


# ---------------------------------------------------------------------------
# 2. LocalOriginGuard Scope Isolation & Strict-JSON Prefixes
# ---------------------------------------------------------------------------


def test_local_origin_guard_enforces_family_proxy_scope_and_strict_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    minted = lan_pairing.mint_family_proxy_device_token(
        device_name="Child Tablet",
        allowed_models=["glm-4.7-flash"],
        daily_req_limit=10,
        daily_token_limit=5000,
    )
    fp_token = minted["token"]

    # Allowed family_proxy routes
    for method, path in (
        ("GET", "/api/family-proxy/v1/models"),
        ("GET", "/api/family-proxy/v1/quota"),
        ("POST", "/api/family-proxy/v1/chat/completions"),
    ):
        assert guard.is_lan_family_proxy_allowed_path(path, method) is True
        msgs = _run_asgi_guard(
            {
                "type": "http",
                "method": method,
                "path": path,
                "query_string": b"",
                "headers": [
                    (b"host", b"192.168.1.50:8001"),
                    (b"authorization", f"Bearer {fp_token}".encode("ascii")),
                    (b"content-type", b"application/json"),
                ],
                "client": ("192.168.1.99", 55001),
            }
        )
        assert msgs[0]["status"] == 200, f"Expected 200 on {method} {path}"

    # Blocked routes for family_proxy token (including companion study routes & WS)
    for method, path in (
        ("GET", "/api/settings/display"),
        ("GET", "/api/knowledge-bases"),
        ("GET", "/api/reading/materials"),
        ("GET", "/api/notebooks"),
        ("POST", "/api/chat"),
        ("GET", "/api/lan-pairing/devices"),
        ("POST", "/api/setup-shortcode/encode"),
        ("GET", "/api/family-proxy/v1/chat/completions"),
    ):
        msgs = _run_asgi_guard(
            {
                "type": "http",
                "method": method,
                "path": path,
                "query_string": b"",
                "headers": [
                    (b"host", b"192.168.1.50:8001"),
                    (b"authorization", f"Bearer {fp_token}".encode("ascii")),
                ],
                "client": ("192.168.1.99", 55001),
            }
        )
        assert msgs[0]["status"] == 403, f"Expected 403 on {method} {path}"

    ws_msgs = _run_asgi_guard(
        {
            "type": "websocket",
            "path": "/ws/chat",
            "query_string": b"",
            "headers": [
                (b"host", b"192.168.1.50:8001"),
                (b"authorization", f"Bearer {fp_token}".encode("ascii")),
            ],
            "client": ("192.168.1.99", 55001),
        }
    )
    assert ws_msgs[0]["type"] == "websocket.close"
    assert ws_msgs[0]["code"] == 4003

    # Companion token cannot access /api/family-proxy/*
    comp_sess = lan_pairing.create_pairing_session(scope="companion")
    comp_claimed = lan_pairing.claim_pairing_session(
        pairing_code=comp_sess["pairing_code"],
        pin=comp_sess["pin"],
        device_name="iPad",
    )
    assert comp_claimed is not None
    comp_msgs = _run_asgi_guard(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/family-proxy/v1/models",
            "query_string": b"",
            "headers": [
                (b"host", b"192.168.1.50:8001"),
                (b"authorization", f"Bearer {comp_claimed['token']}".encode("ascii")),
            ],
            "client": ("192.168.1.88", 55002),
        }
    )
    assert comp_msgs[0]["status"] == 403

    # Strict JSON enforcement on /api/setup-shortcode and /api/settings/oauth mutations
    monkeypatch.setattr(guard, "load_auth_settings", lambda: {"enabled": False})
    for mut_path in ("/api/setup-shortcode/encode", "/api/settings/oauth/openrouter/start"):
        form_verdict = guard._evaluate_scope(
            {
                "type": "http",
                "method": "POST",
                "path": mut_path,
                "headers": [
                    (b"host", b"localhost"),
                    (b"content-type", b"multipart/form-data; boundary=x"),
                ],
                "client": ("127.0.0.1", 12345),
            }
        )
        assert form_verdict is not None and form_verdict[0] == 415

    assert (
        guard._evaluate_scope(
            {
                "type": "http",
                "method": "GET",
                "path": "/api/settings/oauth/openrouter/callback",
                "headers": [(b"host", b"localhost")],
                "client": ("127.0.0.1", 12345),
            }
        )
        is None
    )


def test_verify_lan_token_rejects_expired_family_proxy_token() -> None:
    minted = lan_pairing.mint_family_proxy_device_token(
        device_name="Expired Child",
        allowed_models=["glm-4.7-flash"],
    )
    assert lan_pairing.verify_lan_token(minted["token"]) is not None

    # Force expiry into the past on disk
    store_path = lan_pairing.lan_devices_store_path()
    records = json.loads(store_path.read_text(encoding="utf-8"))
    records[0]["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    store_path.write_text(json.dumps(records), encoding="utf-8")

    assert lan_pairing.verify_lan_token(minted["token"]) is None


# ---------------------------------------------------------------------------
# 3. Isolated LAN Family Proxy Listener, Claim, Quota, Streaming & Stop
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_family_proxy_isolated_lan_socket_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Create a companion session and a family_proxy session via API router
    client = TestClient(api_main.app)
    comp_sess = client.post(
        "/api/lan-pairing/sessions",
        json={"device_hint": "Study iPad", "scope": "companion"},
    ).json()
    fp_sess = client.post(
        "/api/lan-pairing/sessions",
        json={
            "device_hint": "Child Laptop",
            "scope": "family_proxy",
            "allowed_models": ["glm-4.7-flash"],
            "daily_req_limit": 2,
            "daily_token_limit": 5000,
            "expires_in_hours": 24,
        },
    ).json()
    assert fp_sess["scope"] == "family_proxy"
    proxy_port = fp_sess["proxy_port"]
    assert isinstance(proxy_port, int) and proxy_port > 0

    # 1. Isolated LAN socket rejects claiming a "companion" session (403)
    status, _, _ = await _raw_http(
        "127.0.0.1",
        proxy_port,
        "POST",
        "/api/lan-pairing/claim",
        headers={"Content-Type": "application/json"},
        body=json.dumps(
            {
                "pairing_code": comp_sess["pairing_code"],
                "pin": comp_sess["pin"],
                "device_name": "Evil",
            }
        ).encode(),
    )
    assert status == 403

    # 2. Isolated LAN socket claims "family_proxy" session -> dt_lan_ token + Set-Cookie + no-store
    status, hdrs, body = await _raw_http(
        "127.0.0.1",
        proxy_port,
        "POST",
        "/api/lan-pairing/claim",
        headers={"Content-Type": "application/json"},
        body=json.dumps(
            {
                "pairing_code": fp_sess["pairing_code"],
                "pin": fp_sess["pin"],
                "device_name": "Child Laptop",
            }
        ).encode(),
    )
    assert status == 200
    assert hdrs.get("cache-control") == "no-store"
    assert "dt_lan_token=" in hdrs.get("set-cookie", "")
    claimed = json.loads(body)
    assert claimed["scope"] == "family_proxy"
    fp_token = claimed["token"]
    device_id = claimed["device_id"]

    # 3. Host admin routes blocked on LAN socket
    status, _, _ = await _raw_http(
        "127.0.0.1",
        proxy_port,
        "GET",
        "/api/settings/catalog",
        headers={"Authorization": f"Bearer {fp_token}"},
    )
    assert status == 403

    # 4. /v1/models lists allowed models only
    status, _, body = await _raw_http(
        "127.0.0.1",
        proxy_port,
        "GET",
        "/api/family-proxy/v1/models",
        headers={"Authorization": f"Bearer {fp_token}"},
    )
    assert status == 200
    assert json.loads(body)["data"] == [{"id": "glm-4.7-flash", "object": "model"}]

    # 5. Disallowed model returns 403 without consuming quota
    status, _, _ = await _raw_http(
        "127.0.0.1",
        proxy_port,
        "POST",
        "/api/family-proxy/v1/chat/completions",
        headers={"Authorization": f"Bearer {fp_token}", "Content-Type": "application/json"},
        body=json.dumps(
            {"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]}
        ).encode(),
    )
    assert status == 403

    # 6. Allowed model proxies cleanly (mocked parent LLM) and updates quota
    parent_secret = "sk-parent-secret-do-not-leak-12345678"
    LIVE_SECRETS.register(parent_secret)

    async def _fake_complete(**kwargs):
        assert kwargs["model"] == "glm-4.7-flash"
        return "Hello from parent proxy!"

    monkeypatch.setattr(family_proxy_server, "invoke_parent_chat_completion", _fake_complete)

    status, _, body = await _raw_http(
        "127.0.0.1",
        proxy_port,
        "POST",
        "/api/family-proxy/v1/chat/completions",
        headers={"Authorization": f"Bearer {fp_token}", "Content-Type": "application/json"},
        body=json.dumps(
            {"model": "glm-4.7-flash", "messages": [{"role": "user", "content": "2+2?"}]}
        ).encode(),
    )
    assert status == 200
    reply = json.loads(body)
    assert reply["choices"][0]["message"]["content"] == "Hello from parent proxy!"
    assert fp_token not in json.dumps(reply)
    assert parent_secret not in json.dumps(reply)

    # 7. SSE streaming (req #2 -> reaches daily_req_limit=2)
    async def _fake_stream(**kwargs):
        yield "Part A "
        yield "Part B"

    monkeypatch.setattr(family_proxy_server, "stream_parent_chat_completion", _fake_stream)
    status, hdrs, sse_body = await _raw_http(
        "127.0.0.1",
        proxy_port,
        "POST",
        "/api/family-proxy/v1/chat/completions",
        headers={"Authorization": f"Bearer {fp_token}", "Content-Type": "application/json"},
        body=json.dumps(
            {
                "model": "glm-4.7-flash",
                "stream": True,
                "messages": [{"role": "user", "content": "stream"}],
            }
        ).encode(),
    )
    assert status == 200
    assert "text/event-stream" in hdrs.get("content-type", "")
    assert b"Part A " in sse_body
    assert b"data: [DONE]" in sse_body

    # 8. Quota exhausted -> 429
    status, _, _ = await _raw_http(
        "127.0.0.1",
        proxy_port,
        "POST",
        "/api/family-proxy/v1/chat/completions",
        headers={"Authorization": f"Bearer {fp_token}", "Content-Type": "application/json"},
        body=json.dumps(
            {"model": "glm-4.7-flash", "messages": [{"role": "user", "content": "over quota"}]}
        ).encode(),
    )
    assert status == 429

    # 9. Quota check via FastAPI TestClient
    q_resp = client.get(
        "/api/family-proxy/v1/quota",
        headers={"Authorization": f"Bearer {fp_token}"},
    )
    assert q_resp.status_code == 200
    assert q_resp.json()["daily_req_used"] == 2
    assert q_resp.json()["daily_req_remaining"] == 0

    # 10. Upstream error sanitization: parent secret and base_url never leak
    async def _failing_complete(**_kwargs):
        raise RuntimeError(
            f"Connection to https://parent-secret-host.example/v1 failed with key {parent_secret}"
        )

    monkeypatch.setattr(family_proxy_server, "invoke_parent_chat_completion", _failing_complete)
    minted2 = lan_pairing.mint_family_proxy_device_token(
        device_name="Child 2",
        allowed_models=["glm-4.7-flash"],
    )
    err_resp = client.post(
        "/api/family-proxy/v1/chat/completions",
        headers={"Authorization": f"Bearer {minted2['token']}"},
        json={"model": "glm-4.7-flash", "messages": [{"role": "user", "content": "err"}]},
    )
    assert err_resp.status_code == 502
    assert parent_secret not in err_resp.text
    assert "parent-secret-host.example" not in err_resp.text

    # 11. Revoking all family_proxy devices stops the isolated LAN listener
    del1 = client.delete(f"/api/lan-pairing/devices/{device_id}")
    assert del1.status_code == 200
    assert family_proxy_server.get_family_proxy_port() is not None  # minted2 still active
    del2 = client.delete(f"/api/lan-pairing/devices/{minted2['device_id']}")
    assert del2.status_code == 200
    assert family_proxy_server.get_family_proxy_port() is None
