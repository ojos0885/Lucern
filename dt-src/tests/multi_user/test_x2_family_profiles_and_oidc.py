"""X2 Track T2 tests: Local Family Profiles, 4-Seam Sharing, Guardian PIN, OIDC & Cold-Start."""

from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import textwrap
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from fastapi import Depends, FastAPI, WebSocket
from fastapi.testclient import TestClient
import httpx
import jwt
import pytest

from deeptutor.api import local_origin_guard as origin_guard
from deeptutor.api.routers import auth as auth_router
from deeptutor.api.routers import oidc as oidc_router
from deeptutor.multi_user import family_profiles, identity
from deeptutor.multi_user import paths as mu_paths
from deeptutor.multi_user.context import get_current_user, reset_current_user, set_current_user
from deeptutor.multi_user.models import LOCAL_ADMIN_ID
from deeptutor.services import auth as auth_service
from deeptutor.services import oidc as oidc_service
from deeptutor.services.cognition.identity import follow_kc
from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.config.model_catalog import get_model_catalog_service
from deeptutor.services.path_service import get_path_service, get_parse_cache_roots
from deeptutor.services.settings import interface_settings
from deeptutor.utils.secrets_vault import _SCOPES


def _build_auth_app() -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router.router, prefix="/api/auth")
    app.include_router(oidc_router.router, prefix="/api/auth/oidc")

    @app.get("/test/whoami")
    async def whoami(_=Depends(auth_router.require_auth)) -> dict:
        user = get_current_user()
        paths = get_path_service()
        return {
            "id": user.id,
            "username": user.username,
            "role": user.role,
            "is_admin": user.is_admin,
            "is_local_family_profile": user.is_local_family_profile,
            "scope_kind": user.scope.kind,
            "chat_db": str(paths.get_chat_history_db()),
            "interface_file": str(paths.get_settings_file("interface")),
            "webdav_file": str(paths.get_settings_file("webdav_sync")),
        }

    @app.websocket("/test/ws-whoami")
    async def ws_whoami(ws: WebSocket) -> None:
        token = await auth_router.ws_require_auth(ws)
        if token is auth_router.ws_auth_failed:
            return
        await ws.accept()
        try:
            user = get_current_user()
            await ws.send_json(
                {
                    "id": user.id,
                    "username": user.username,
                    "is_local_family_profile": user.is_local_family_profile,
                    "chat_db": str(get_path_service().get_chat_history_db()),
                }
            )
        finally:
            reset_current_user(token)

    return app


@contextmanager
def _as_user_ctx(user):
    tok = set_current_user(user)
    try:
        yield
    finally:
        reset_current_user(tok)


def test_family_profiles_http_ws_parity_isolation_and_security_locks(
    mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(mu_isolated_root / "data"))
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", False)
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", False)

    client = TestClient(_build_auth_app())

    # Initial status: only default local-admin exists
    st0 = client.get("/api/auth/status")
    assert st0.status_code == 200
    body0 = st0.json()
    assert body0["enabled"] is False
    assert body0["family_profiles_enabled"] is False
    assert body0["active_family_profile_id"] == LOCAL_ADMIN_ID
    assert len(body0["family_profiles"]) == 1

    # Create child profile
    created = client.post(
        "/api/auth/family-profiles",
        json={"action": "create", "name": "二宝 · 初一", "grade_band": "junior_high", "avatar_color": "sage"},
    )
    assert created.status_code == 200
    child = created.json()["profile"]
    child_id = child["id"]
    assert family_profiles.FAMILY_PROFILE_ID_RE.fullmatch(child_id)

    # Passwordless switch sets HttpOnly SameSite=Lax cookie & writes active_profile_ui.json
    switched = client.post(
        "/api/auth/family-profiles",
        json={"action": "switch", "profile_id": child_id},
    )
    assert switched.status_code == 200
    set_cookie_hdr = switched.headers.get("set-cookie", "")
    assert "dt_local_profile=" in set_cookie_hdr
    assert "httponly" in set_cookie_hdr.lower()
    assert "samesite=lax" in set_cookie_hdr.lower()

    pointer_file = mu_isolated_root / "data" / "system" / "active_profile_ui.json"
    assert pointer_file.is_file()
    pointer = json.loads(pointer_file.read_text(encoding="utf-8"))
    assert pointer["profile_id"] == child_id

    # Status now reports family_profiles_enabled=True & active child
    st1 = client.get("/api/auth/status")
    assert st1.json()["family_profiles_enabled"] is True
    assert st1.json()["active_family_profile_id"] == child_id

    # HTTP & WS resolve to the exact same CurrentUser and isolated paths
    http_who = client.get("/test/whoami").json()
    assert http_who["id"] == child_id
    assert http_who["is_local_family_profile"] is True
    assert http_who["scope_kind"] == "user"
    assert f"users\\{child_id}" in http_who["chat_db"] or f"users/{child_id}" in http_who["chat_db"]

    with client.websocket_connect("/test/ws-whoami") as ws:
        ws_who = ws.receive_json()
    assert ws_who["id"] == http_who["id"]
    assert ws_who["is_local_family_profile"] is True
    assert ws_who["chat_db"] == http_who["chat_db"]

    # Cookie forgery & unlisted IDs fall back silently to local-admin
    for bad_cookie in ("invalid", "../etc/passwd", "fp_deadbeef0000", "local-admin"):
        forged = TestClient(_build_auth_app())
        forged.cookies.set("dt_local_profile", bad_cookie)
        res = forged.get("/test/whoami").json()
        assert res["id"] == LOCAL_ADMIN_ID
        assert res["is_local_family_profile"] is False

    # Non-loopback peer & non-loopback x-deeptutor-frontend-host fall back & are denied 403
    non_loopback_req = SimpleNamespace(
        client=SimpleNamespace(host="192.168.1.44"),
        headers={},
        cookies={"dt_local_profile": child_id},
        scope={},
    )
    assert family_profiles.resolve_local_family_user(non_loopback_req).id == LOCAL_ADMIN_ID

    spoofed_proxy_req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"x-deeptutor-frontend-host": "192.168.1.44:3782"},
        cookies={"dt_local_profile": child_id},
        scope={},
    )
    assert family_profiles.resolve_local_family_user(spoofed_proxy_req).id == LOCAL_ADMIN_ID

    denied_proxy = client.post(
        "/api/auth/family-profiles",
        json={"action": "switch", "profile_id": LOCAL_ADMIN_ID},
        headers={"x-deeptutor-frontend-host": "192.168.1.44:3782"},
    )
    assert denied_proxy.status_code == 403

    # LAN companion blocks resolve_local_family_user, API endpoint, and origin guard
    assert origin_guard.is_lan_companion_allowed_path("/api/auth/family-profiles", "POST") is False
    assert origin_guard._is_strict_json_only_path("/api/auth/family-profiles") is True
    monkeypatch.setattr(origin_guard, "get_lan_companion_device", lambda: {"device_id": "dev_1"})
    monkeypatch.setattr(
        "deeptutor.core.request_context.get_lan_companion_device",
        lambda: {"device_id": "dev_1"},
    )
    loopback_with_cookie = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={},
        cookies={"dt_local_profile": child_id},
        scope={},
    )
    assert family_profiles.resolve_local_family_user(loopback_with_cookie).id == LOCAL_ADMIN_ID
    assert (
        client.post("/api/auth/family-profiles", json={"action": "switch", "profile_id": child_id}).status_code
        == 403
    )


def test_four_sharing_seams_guidance_anchor_and_bootstrap_kc(
    mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(mu_isolated_root / "data"))
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", False)
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", False)

    child = family_profiles.create_family_profile("大宝", grade_band="senior_high")
    child_id = child["id"]
    child_user = family_profiles.resolve_local_family_user(
        SimpleNamespace(
            client=SimpleNamespace(host="127.0.0.1"),
            headers={},
            cookies={"dt_local_profile": child_id},
            scope={},
        )
    )
    assert child_user.is_local_family_profile is True

    # Seed admin model catalog and admin guidance policy
    admin_paths = mu_paths.get_admin_path_service()
    admin_catalog_file = admin_paths.get_settings_file("model_catalog")
    admin_catalog_file.parent.mkdir(parents=True, exist_ok=True)
    admin_catalog_file.write_text(
        json.dumps({"services": {"llm": {"active_profile_id": "p1", "profiles": []}}}),
        encoding="utf-8",
    )
    interface_settings.update_guidance_policy({"new_pin": "2468", "strict_lock_enabled": True})

    with _as_user_ctx(child_user):
        # Seam 1: model_catalog reads admin catalog
        cat_svc = get_model_catalog_service()
        assert Path(cat_svc.path).resolve() == admin_catalog_file.resolve()
        assert cat_svc.load()["services"]["llm"]["active_profile_id"] == "p1"

        # Seam 2: owner_secrets_dir resolves to local-admin
        assert mu_paths.current_owner_id() == LOCAL_ADMIN_ID
        assert mu_paths.get_owner_secrets_dir().name == LOCAL_ADMIN_ID

        # Seam 3: parse_cache_roots includes admin parse_cache fallback
        roots = get_parse_cache_roots()
        assert admin_paths.get_parse_cache_root().resolve() in roots
        assert get_path_service().get_parse_cache_root().resolve() in roots

        # Seam 4: child interface.json updates UI pointer without clobbering admin guidance_policy
        interface_settings.update_ui_settings({"theme": "dark", "language": "zh"})
        pointer = json.loads(
            (mu_isolated_root / "data" / "system" / "active_profile_ui.json").read_text(encoding="utf-8")
        )
        assert pointer["profile_id"] == child_id
        assert pointer["theme"] == "dark"
        assert pointer["language"] == "zh"

        # Child reads anchored admin guidance_policy (strict_lock_enabled=True, has_pin=True)
        gp = interface_settings.get_guidance_policy()
        assert gp["strict_lock_enabled"] is True
        assert gp["strict_lock_has_pin"] is True
        assert get_path_service().get_settings_file("interface").resolve() != admin_paths.get_settings_file("interface").resolve()

    # Bootstrap KCs remain shared across user_ids via origin_kind='bootstrap'
    conn = sqlite3.connect(":memory:")
    ensure_cognition_schema(conn)
    now = time.time()
    conn.execute(
        "INSERT INTO cognitive_kcs(kc_id,user_id,workspace_id,canonical_slug,display_name,domain_tag,origin_kind,status,created_at,updated_at) "
        "VALUES('math.quad','local-admin','default','quadratic','Quadratic Equations','stem_atlas','bootstrap','active',?,?)",
        (now, now),
    )
    assert follow_kc(conn, child_id, "default", "math.quad") == "math.quad"
    conn.close()


def test_guardian_pin_enforcement_cooldown_and_primary_delete_guard(
    mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(mu_isolated_root / "data"))
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", False)
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", False)

    fake_now = [1_700_000_000.0]
    monkeypatch.setattr(interface_settings.time, "time", lambda: fake_now[0])

    interface_settings.update_guidance_policy({"new_pin": "1357"})
    assert interface_settings.has_guardian_pin() is True

    client = TestClient(_build_auth_app())

    # Primary profile deletion is always 400
    del_admin = client.post(
        "/api/auth/family-profiles",
        json={"action": "delete", "profile_id": LOCAL_ADMIN_ID, "guardian_pin": "1357"},
    )
    assert del_admin.status_code == 400

    # Create without PIN -> 403 GUIDANCE_PIN_REQUIRED
    no_pin = client.post("/api/auth/family-profiles", json={"action": "create", "name": "Kid"})
    assert no_pin.status_code == 403
    assert no_pin.json()["detail"]["error_code"] == "GUIDANCE_PIN_REQUIRED"

    # 5 wrong PINs -> 60s cooldown
    for _ in range(4):
        bad = client.post(
            "/api/auth/family-profiles",
            json={"action": "create", "name": "Kid", "guardian_pin": "0000"},
        )
        assert bad.status_code == 403
        assert bad.json()["detail"]["error_code"] == "GUIDANCE_PIN_INVALID"

    locked = client.post(
        "/api/auth/family-profiles",
        json={"action": "create", "name": "Kid", "guardian_pin": "0000"},
    )
    assert locked.status_code == 403
    assert locked.json()["detail"]["error_code"] == "GUIDANCE_PIN_LOCKED_COOLDOWN"
    assert locked.json()["detail"]["retry_after_seconds"] == 60

    # Even valid PIN fails during cooldown
    during_lock = client.post(
        "/api/auth/family-profiles",
        json={"action": "create", "name": "Kid", "guardian_pin": "1357"},
    )
    assert during_lock.status_code == 403
    assert during_lock.json()["detail"]["error_code"] == "GUIDANCE_PIN_LOCKED_COOLDOWN"

    # Advance past cooldown -> valid PIN succeeds
    fake_now[0] += 61.0
    ok = client.post(
        "/api/auth/family-profiles",
        json={"action": "create", "name": "Kid", "guardian_pin": "1357"},
    )
    assert ok.status_code == 200
    kid_id = ok.json()["profile"]["id"]

    # Switch is passwordless even with PIN set
    sw = client.post("/api/auth/family-profiles", json={"action": "switch", "profile_id": kid_id})
    assert sw.status_code == 200

    # Delete active profile requires PIN and resets cookie + pointer to local-admin
    del_missing = client.post("/api/auth/family-profiles", json={"action": "delete", "profile_id": kid_id})
    assert del_missing.status_code == 403
    del_ok = client.post(
        "/api/auth/family-profiles",
        json={"action": "delete", "profile_id": kid_id, "guardian_pin": "1357"},
    )
    assert del_ok.status_code == 200
    assert del_ok.json()["active_profile_id"] == LOCAL_ADMIN_ID
    pointer = json.loads(
        (mu_isolated_root / "data" / "system" / "active_profile_ui.json").read_text(encoding="utf-8")
    )
    assert pointer["profile_id"] == LOCAL_ADMIN_ID


def _generate_rsa_and_ec_keys():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa

    rsa_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ec_priv = ec.generate_private_key(ec.SECP256R1())
    rsa_pub_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(rsa_priv.public_key()))
    rsa_pub_jwk.update({"kid": "rsa-key-1", "use": "sig", "alg": "RS256"})
    ec_pub_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(ec_priv.public_key()))
    ec_pub_jwk.update({"kid": "ec-key-1", "use": "sig", "alg": "ES256"})
    rsa_pem = rsa_priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    ec_pem = ec_priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return rsa_pem, rsa_pub_jwk, ec_pem, ec_pub_jwk


def test_oidc_pkce_rs256_es256_replay_alg_confusion_and_anti_takeover(
    mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert "oidc_client_secret" in _SCOPES

    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(mu_isolated_root / "data"))
    oidc_service.clear_oidc_caches()
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", "x2-oidc-test-secret-0123456789abcdef")

    monkeypatch.setenv("LUCERN_OIDC_ENABLED", "1")
    monkeypatch.setenv("LUCERN_OIDC_ISSUER_URL", "https://idp.example")
    monkeypatch.setenv("LUCERN_OIDC_CLIENT_ID", "lucern-client")
    monkeypatch.setenv("LUCERN_OIDC_CLIENT_SECRET", "secret-xyz")
    monkeypatch.setenv("LUCERN_OIDC_REDIRECT_URI", "http://testserver/api/auth/oidc/callback")
    monkeypatch.setenv("LUCERN_OIDC_ADMIN_GROUP", "lucern-admins")
    monkeypatch.setenv("LUCERN_OIDC_LABEL", "School SSO")
    monkeypatch.setenv("LUCERN_OIDC_JIT_PROVISION", "true")

    # Seed existing local admin with same email/username to test anti-takeover!
    identity.save_user(
        "admin@school.example",
        auth_service.hash_password("local-admin-pass-123"),
        role="admin",
    )

    rsa_pem, rsa_jwk, ec_pem, ec_jwk = _generate_rsa_and_ec_keys()
    jwks_keys = [rsa_jwk]
    token_queue: list[str] = []
    seen_verifiers: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": "https://idp.example",
                    "authorization_endpoint": "https://idp.example/authorize",
                    "token_endpoint": "https://idp.example/token",
                    "jwks_uri": "https://idp.example/jwks.json",
                },
            )
        if request.url.path == "/jwks.json":
            return httpx.Response(200, json={"keys": list(jwks_keys)})
        if request.url.path == "/token":
            body = parse_qs(request.content.decode("utf-8"))
            seen_verifiers.append(body.get("code_verifier", [""])[0])
            return httpx.Response(200, json={"access_token": "at", "id_token": token_queue.pop(0)})
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    monkeypatch.setattr(oidc_router, "_get_oidc_transport", lambda: transport)

    client = TestClient(_build_auth_app())

    # Status exposes OIDC flag + label when AUTH_ENABLED=True
    st = client.get("/api/auth/status").json()
    assert st["enabled"] is True
    assert st["oidc_enabled"] is True
    assert st["oidc_provider_label"] == "School SSO"

    # Open redirect normalization on login
    bad_next = client.get("/api/auth/oidc/login?next=https://evil.example/phish", follow_redirects=False)
    assert bad_next.status_code == 302

    # Valid login redirect
    login_resp = client.get("/api/auth/oidc/login?next=/chat", follow_redirects=False)
    assert login_resp.status_code == 302
    loc = urlsplit(login_resp.headers["location"])
    params = parse_qs(loc.query)
    assert params["code_challenge_method"] == ["S256"]
    state = params["state"][0]
    nonce = params["nonce"][0]
    challenge = params["code_challenge"][0]
    state_cookie = login_resp.cookies.get("dt_oidc_state")
    assert state_cookie

    # Mint RS256 ID token matching local admin email -> MUST NOT merge onto local admin!
    now = int(time.time())
    id_tok_1 = jwt.encode(
        {
            "iss": "https://idp.example",
            "aud": "lucern-client",
            "sub": "sub-101",
            "email": "admin@school.example",
            "preferred_username": "admin@school.example",
            "nonce": nonce,
            "groups": ["students"],
            "iat": now,
            "exp": now + 300,
        },
        rsa_pem,
        algorithm="RS256",
        headers={"kid": "rsa-key-1"},
    )
    token_queue.append(id_tok_1)

    cb = client.get(
        f"/api/auth/oidc/callback?code=code-1&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert cb.headers["location"] == "/chat"
    assert "dt_token" in cb.cookies
    # Verify PKCE S256 verifier matches challenge
    expected_chal = base64.urlsafe_b64encode(
        hashlib.sha256(seen_verifiers[-1].encode("ascii")).digest()
    ).rstrip(b"=").decode("ascii")
    assert expected_chal == challenge

    # Verify dt_token works on both HTTP require_auth and WS ws_require_auth
    who = client.get("/test/whoami").json()
    assert who["username"] != "admin@school.example"
    assert who["role"] == "user"
    assert who["is_admin"] is False

    with client.websocket_connect("/test/ws-whoami") as ws:
        ws_who = ws.receive_json()
    assert ws_who["username"] == who["username"]

    # State replay MUST be rejected (use isolated replay client so main client.cookies stays clean)
    replay_client = TestClient(_build_auth_app())
    replay_client.cookies.set("dt_oidc_state", state_cookie)
    replay = replay_client.get(
        f"/api/auth/oidc/callback?code=code-1&state={state}", follow_redirects=False
    )
    assert replay.status_code == 400
    assert "already consumed" in replay.json()["detail"]

    # Test ES256 key rotation (unknown kid triggers JWKS refresh) + admin group sync + rejections
    jwks_keys.append(ec_jwk)
    login2 = client.get("/api/auth/oidc/login?next=/settings", follow_redirects=False)
    p2 = parse_qs(urlsplit(login2.headers["location"]).query)

    # Wrong nonce rejected
    bad_nonce_tok = jwt.encode(
        {
            "iss": "https://idp.example",
            "aud": "lucern-client",
            "sub": "sub-101",
            "nonce": "wrong-nonce",
            "iat": now,
            "exp": now + 300,
        },
        ec_pem,
        algorithm="ES256",
        headers={"kid": "ec-key-1"},
    )
    token_queue.append(bad_nonce_tok)
    res_bad_nonce = client.get(
        f"/api/auth/oidc/callback?code=c2&state={p2['state'][0]}", follow_redirects=False
    )
    assert res_bad_nonce.status_code == 400
    assert "nonce mismatch" in res_bad_nonce.json()["detail"]

    # alg=none and alg=HS256 rejected
    none_tok = (
        base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
        + "."
        + base64.urlsafe_b64encode(
            json.dumps({"iss": "https://idp.example", "aud": "lucern-client", "sub": "sub-101"}).encode()
        ).rstrip(b"=").decode()
        + "."
    )
    hs_tok = jwt.encode(
        {
            "iss": "https://idp.example",
            "aud": "lucern-client",
            "sub": "sub-101",
            "nonce": "n",
            "iat": now,
            "exp": now + 300,
        },
        "lucern-client",
        algorithm="HS256",
    )
    for bad_alg_tok in (none_tok, hs_tok):
        l_bad = client.get("/api/auth/oidc/login", follow_redirects=False)
        s_bad = parse_qs(urlsplit(l_bad.headers["location"]).query)["state"][0]
        token_queue.append(bad_alg_tok)
        bad_resp = client.get(
            f"/api/auth/oidc/callback?code=cx&state={s_bad}", follow_redirects=False
        )
        assert bad_resp.status_code == 400
        assert "Disallowed OIDC ID token algorithm" in bad_resp.json()["detail"]

    # Valid ES256 with unknown kid + admin group grants admin role
    login3 = client.get("/api/auth/oidc/login?next=/", follow_redirects=False)
    p3 = parse_qs(urlsplit(login3.headers["location"]).query)
    es_tok = jwt.encode(
        {
            "iss": "https://idp.example",
            "aud": "lucern-client",
            "sub": "sub-101",
            "nonce": p3["nonce"][0],
            "groups": ["lucern-admins"],
            "iat": now,
            "exp": now + 300,
        },
        ec_pem,
        algorithm="ES256",
        headers={"kid": "ec-key-1"},
    )
    token_queue.append(es_tok)
    ok3 = client.get(f"/api/auth/oidc/callback?code=c3&state={p3['state'][0]}", follow_redirects=False)
    assert ok3.status_code == 302
    assert client.get("/test/whoami").json()["role"] == "admin"

    # Disabled OIDC user rejected with 403
    identity.set_disabled(who["username"], True)
    login4 = client.get("/api/auth/oidc/login", follow_redirects=False)
    p4 = parse_qs(urlsplit(login4.headers["location"]).query)
    token_queue.append(
        jwt.encode(
            {
                "iss": "https://idp.example",
                "aud": "lucern-client",
                "sub": "sub-101",
                "nonce": p4["nonce"][0],
                "iat": now,
                "exp": now + 300,
            },
            rsa_pem,
            algorithm="RS256",
            headers={"kid": "rsa-key-1"},
        )
    )
    assert client.get(f"/api/auth/oidc/callback?code=c4&state={p4['state'][0]}", follow_redirects=False).status_code == 403

    # JIT disabled rejects unknown oidc_sub with 403
    monkeypatch.setenv("LUCERN_OIDC_JIT_PROVISION", "false")
    login5 = client.get("/api/auth/oidc/login", follow_redirects=False)
    p5 = parse_qs(urlsplit(login5.headers["location"]).query)
    token_queue.append(
        jwt.encode(
            {
                "iss": "https://idp.example",
                "aud": "lucern-client",
                "sub": "sub-brand-new",
                "nonce": p5["nonce"][0],
                "iat": now,
                "exp": now + 300,
            },
            rsa_pem,
            algorithm="RS256",
            headers={"kid": "rsa-key-1"},
        )
    )
    assert client.get(f"/api/auth/oidc/callback?code=c5&state={p5['state'][0]}", follow_redirects=False).status_code == 403


def test_desktop_cold_start_does_not_import_oidc_or_jwt(tmp_path: Path) -> None:
    dt_src = Path(__file__).resolve().parents[2]
    env = dict(os.environ)
    env["DEEPTUTOR_HOME"] = str(tmp_path / "home")
    env["DEEPTUTOR_DESKTOP_LAZY_ROUTERS"] = "1"
    env.pop("LUCERN_OIDC_ENABLED", None)

    probe = textwrap.dedent(
        """
        import asyncio
        import sys
        from deeptutor.api import main

        async def run():
            async with main.app.router.lifespan_context(main.app):
                pass

        asyncio.run(run())
        bad = [
            m
            for m in ("deeptutor.services.oidc", "deeptutor.api.routers.oidc", "jwt")
            if m in sys.modules
        ]
        print("BAD:", bad)
        raise SystemExit(1 if bad else 0)
        """
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(dt_src),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"Unexpected cold-start imports: {proc.stdout}\n{proc.stderr}"
