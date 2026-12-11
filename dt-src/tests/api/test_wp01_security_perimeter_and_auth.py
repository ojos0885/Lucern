"""WP-01 Red-Team & Regression Suite: LAN Allowlist, Container Gate, JWT Revocation & Learner Access."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi.testclient import TestClient
import pytest

from deeptutor.api import local_origin_guard as guard
from deeptutor.api import main as api_main
from deeptutor.api.routers import auth as auth_router
from deeptutor.api.routers import multi_user as multi_user_router
from deeptutor.multi_user import device_credentials, identity
from deeptutor.services import auth as auth_service
from deeptutor.services import lan_pairing


@pytest.fixture(autouse=True)
def _isolated_security_state(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_LAN_PAIRING_STORE", str(tmp_path / "lan_devices.json"))
    monkeypatch.delenv("DEEPTUTOR_ALLOW_UNAUTHENTICATED_LAN", raising=False)
    monkeypatch.delenv("DEEPTUTOR_IN_DOCKER", raising=False)
    monkeypatch.setattr(identity, "AUTH_DIR", tmp_path / "auth")
    monkeypatch.setattr(identity, "USERS_FILE", tmp_path / "auth" / "users.json")
    monkeypatch.setattr(identity, "SECRET_FILE", tmp_path / "auth" / "auth_secret")
    monkeypatch.setattr(
        device_credentials,
        "DEVICE_CREDENTIALS_FILE",
        tmp_path / "auth" / "device_credentials.json",
    )
    lan_pairing.reset_pairing_runtime_state()
    auth_router.reset_login_rate_limiter()
    yield
    lan_pairing.reset_pairing_runtime_state()
    auth_router.reset_login_rate_limiter()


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


def _mint_lan_token() -> str:
    desktop = TestClient(api_main.app)
    companion = TestClient(api_main.app)
    created = desktop.post("/api/lan-pairing/sessions", json={"device_hint": "Phone"}).json()
    claimed = companion.post(
        "/api/lan-pairing/claim",
        json={"pairing_code": created["pairing_code"], "pin": created["pin"], "device_name": "Phone"},
    )
    assert claimed.status_code == 200
    return claimed.json()["token"]


# ---------------------------------------------------------------------------
# 1. LAN Companion Strict Allowlist (blocks backup, Obsidian/Zotero, catalog)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/settings/backup/health-summary"),
        ("POST", "/api/settings/backup/desktop-ticket"),
        ("GET", "/api/question-notebook/practice/ecosystem/zotero/detect"),
        ("POST", "/api/question-notebook/practice/ecosystem/obsidian/sync"),
        ("POST", "/api/question-notebook/practice/pocket/start"),
        ("GET", "/api/question-notebook/practice/curated-packs"),
        ("PUT", "/api/settings/catalog"),
        ("POST", "/api/settings/test-provider"),
        ("POST", "/api/settings/reset"),
        ("PUT", "/api/video-learning/settings"),
        ("POST", "/api/partners/demo/channel-onboarding/start"),
        ("GET", "/api/partners"),
        ("GET", "/api/lan-pairing/devices"),
        ("GET", "/api/admin/users"),
    ],
)
def test_lan_companion_allowlist_blocks_host_admin_and_ecosystem_routes(
    method: str, path: str
) -> None:
    token = _mint_lan_token()
    msgs = _run_asgi_guard(
        {
            "type": "http",
            "method": method,
            "path": path,
            "query_string": b"",
            "headers": [
                (b"host", b"192.168.1.50:8001"),
                (b"authorization", f"Bearer {token}".encode("ascii")),
                (b"content-type", b"application/json"),
            ],
            "client": ("192.168.1.88", 61234),
        }
    )
    assert msgs[0]["status"] == 403, f"Expected 403 for LAN companion on {method} {path}"


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/reading/materials"),
        ("GET", "/api/sync/delta"),
        ("POST", "/api/sync/captures"),
        ("GET", "/api/question-notebook/practice/due"),
        ("GET", "/api/notebooks"),
        ("GET", "/api/settings/display"),
        ("POST", "/api/clipper/ingest"),
    ],
)
def test_lan_companion_allowlist_permits_legitimate_study_and_sync_routes(
    method: str, path: str
) -> None:
    token = _mint_lan_token()
    msgs = _run_asgi_guard(
        {
            "type": "http",
            "method": method,
            "path": path,
            "query_string": b"",
            "headers": [
                (b"host", b"192.168.1.50:8001"),
                (b"authorization", f"Bearer {token}".encode("ascii")),
                (b"content-type", b"application/json"),
            ],
            "client": ("192.168.1.88", 61234),
        }
    )
    assert msgs[0]["status"] == 200, f"Expected 200 for LAN companion on {method} {path}"


def test_require_admin_rejects_lan_companion_even_when_auth_disabled() -> None:
    token = _mint_lan_token()
    companion = TestClient(api_main.app)
    resp = companion.get(
        "/api/settings/backup/portable/export?include_secrets=true",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# 2. Container deployments must NOT silently bypass LAN perimeter
# ---------------------------------------------------------------------------


def test_container_environment_does_not_bypass_unauthenticated_lan_gate(monkeypatch) -> None:
    monkeypatch.setattr(guard, "is_running_in_container", lambda: True)
    msgs = _run_asgi_guard(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/settings/mcp",
            "query_string": b"",
            "headers": [(b"host", b"192.168.1.50:8001")],
            "client": ("192.168.1.99", 54321),
        }
    )
    assert msgs[0]["status"] == 401


# ---------------------------------------------------------------------------
# 3. Disabled / deleted / password-reset / demoted JWT revocation & login limits
# ---------------------------------------------------------------------------


def test_disabled_deleted_password_changed_and_demoted_users_lose_access_immediately(
    monkeypatch,
) -> None:
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", "wp01-unit-test-secret-0123456789")

    # Seed admin + regular learner user
    identity.save_user("root", auth_service.hash_password("root-pass-1234"), role="admin")
    alice = identity.save_user(
        "alice", auth_service.hash_password("alice-pass-1234"), role="user", preset="learner"
    )
    cred_view, _code, _pin = device_credentials.issue_device_credential(
        user_id=alice["id"],
        device_name="Alice iPad",
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        daily_limit_minutes=60,
    )

    assert auth_service.authenticate("alice", "alice-pass-1234") is not None
    tok1 = auth_service.create_token("alice", "user", alice["id"])
    assert auth_service.decode_token(tok1) is not None

    # 1. Password change bumps token_version -> tok1 immediately invalid
    assert identity.set_password("alice", auth_service.hash_password("alice-new-pass-5678")) is not None
    assert auth_service.decode_token(tok1) is None
    tok2 = auth_service.create_token("alice", "user", alice["id"])
    assert auth_service.decode_token(tok2) is not None

    # 2. Role change bumps token_version -> tok2 immediately invalid
    assert identity.set_role("alice", "admin") is True
    assert auth_service.decode_token(tok2) is None
    tok3 = auth_service.create_token("alice", "admin", alice["id"])
    assert auth_service.decode_token(tok3) is not None

    # 3. Disabling user blocks BOTH login AND active JWT + revokes device creds
    assert identity.set_disabled("alice", True) is True
    assert auth_service.authenticate("alice", "alice-new-pass-5678") is None
    assert auth_service.decode_token(tok3) is None
    creds = device_credentials.list_device_credentials(user_id=alice["id"], include_revoked=True)
    assert any(c["id"] == cred_view["id"] and c["revoked_at"] is not None for c in creds)

    # Re-enable, mint fresh token, then delete user -> token immediately invalid
    assert identity.set_disabled("alice", False) is True
    tok4 = auth_service.create_token("alice", "admin", alice["id"])
    assert auth_service.decode_token(tok4) is not None
    assert identity.delete_user("alice") is True
    assert auth_service.decode_token(tok4) is None


def test_over_72_byte_passwords_fail_with_validation_error_not_500() -> None:
    long_cjk = "密" * 25  # 75 UTF-8 bytes > 72 bcrypt limit
    with pytest.raises(Exception) as reg_exc:
        auth_router.RegisterRequest(username="alice", password=long_cjk)
    assert "72 bytes" in str(reg_exc.value)

    with pytest.raises(Exception) as guard_exc:
        multi_user_router.GuardianCredentialResetPayload(new_password=long_cjk)
    assert "72 bytes" in str(guard_exc.value)


def test_login_endpoint_rate_limits_repeated_failures(monkeypatch) -> None:
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", "wp01-rate-limit-secret-0123456789")
    identity.save_user("alice", auth_service.hash_password("correct-password"), role="admin")

    client = TestClient(api_main.app)
    for _ in range(auth_router._LOGIN_MAX_FAILURES_PER_ACCOUNT):
        r = client.post("/api/auth/login", json={"username": "alice", "password": "wrong-password"})
        assert r.status_code == 401

    blocked = client.post("/api/auth/login", json={"username": "alice", "password": "correct-password"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


# ---------------------------------------------------------------------------
# 4. Learner surface routing: /api/sync permitted & /learning-index enforced
# ---------------------------------------------------------------------------


def test_require_learning_surface_allows_sync_and_blocks_zero_surface_learning_index(
    monkeypatch,
) -> None:
    from starlette.requests import Request as StarletteRequest

    def _make_req(path: str, method: str = "GET") -> StarletteRequest:
        return StarletteRequest(
            {
                "type": "http",
                "method": method,
                "path": path,
                "query_string": b"",
                "headers": [],
            }
        )

    # Learner with reading surface CAN call /api/sync/delta
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.learning_surface_allowed",
        lambda s: s == "reading",
    )
    asyncio.run(auth_router.require_learning_surface(_make_req("/api/sync/delta"), None))

    # Learner with NO granted surfaces MUST be blocked from /api/dashboard/learning-index
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.learning_surface_allowed",
        lambda _s: False,
    )
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assert_learning_surface",
        lambda _s: (_ for _ in ()).throw(PermissionError("No learning surface granted")),
    )
    with pytest.raises(Exception) as exc_info:
        asyncio.run(
            auth_router.require_learning_surface(_make_req("/api/dashboard/learning-index"), None)
        )
    assert getattr(exc_info.value, "status_code", None) == 403
