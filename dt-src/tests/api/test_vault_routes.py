"""Exercise the installed vault HTTP routes over local ASGI transports."""

import base64
import os

import httpx
import pytest


@pytest.fixture
def isolated_vault(tmp_path, monkeypatch):
    for key in tuple(os.environ):
        if "VAULT" in key.upper() or key.upper() == "DEEPTUTOR_DESKTOP_INSTANCE":
            monkeypatch.delenv(key)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "workspace"))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "workspace/data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault/kek.json"))
    monkeypatch.setenv("DEEPTUTOR_DESKTOP_INSTANCE", "local-test-instance")
    from deeptutor.api import main
    from deeptutor.api.routers import auth
    from deeptutor.api.routers.settings_domains import vault as routes
    from deeptutor.utils.secrets_vault import get_vault

    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    monkeypatch.setattr(routes, "_attempts", routes.deque())
    vault = get_vault()
    vault.apply_bootstrap({"status": "unconfigured"})
    return main.app, vault


def client(app, *, peer="127.0.0.1"):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(peer, 41423)),
        base_url="http://localhost",
        trust_env=False,
    )


@pytest.mark.asyncio
async def test_only_vault_preconditions_signal_unlock_to_the_client(isolated_vault, monkeypatch):
    from fastapi import HTTPException

    from deeptutor.utils.secrets_vault import SecretUnavailable

    # Exercise the installed error boundary. Lazy desktop mode handles this
    # exception in middleware without eagerly importing the secret store.
    example, _ = isolated_vault
    monkeypatch.setattr(example.router, "routes", list(example.router.routes))

    @example.get("/ordinary-precondition", include_in_schema=False)
    def ordinary():
        raise HTTPException(428, "Existing action needs an unrelated precondition.")

    @example.get("/consumer-needing-credential", include_in_schema=False)
    def consumer():
        raise SecretUnavailable("fixture-private-value")

    async with client(example) as api:
        ordinary_response = await api.get("/ordinary-precondition")
        assert (
            ordinary_response.status_code == 428
            and "x-lucern-vault" not in ordinary_response.headers
        )
        locked = await api.get("/consumer-needing-credential")
        assert locked.status_code == 428 and locked.headers["x-lucern-vault"] == "required"
        assert locked.json()["code"] == "vault_locked"
        assert "fixture-private-value" not in locked.text


@pytest.mark.asyncio
async def test_local_admin_configure_unlock_and_compare_and_swap_reset(isolated_vault):
    app, vault = isolated_vault
    prefix = "/api/settings/vault"
    passphrase = "local test passphrase"
    async with client(app) as api:
        initial = await api.get(prefix + "/status")
        assert initial.status_code == 200 and initial.json()["status"] == "unconfigured"
        assert initial.headers["cache-control"] == "no-store"
        configured = await api.post(prefix + "/passphrase", json={"passphrase": passphrase})
        assert configured.status_code == 200
        kid = configured.json()["kid"]
        assert configured.json()["slots"] == ["passphrase"]
        saved = vault.seal("fixture-only credential", aad_scope="model_catalog")
        vault.apply_bootstrap({"status": "locked", "kid": kid})
        refused = await api.post(
            prefix + "/unlock", json={"passphrase": "different test passphrase"}
        )
        assert refused.status_code == 428 and refused.json()["code"] == "vault_locked"
        assert refused.headers["x-lucern-vault"] == "required"
        assert "different test passphrase" not in refused.text
        unlocked = await api.post(prefix + "/unlock", json={"passphrase": passphrase})
        assert unlocked.status_code == 200 and unlocked.json()["kid"] == kid
        assert vault.unseal(saved, aad_scope="model_catalog") == "fixture-only credential"
        stale = f"{int(kid, 16) ^ 1:08x}"
        conflict = await api.post(
            prefix + "/reset",
            json={"confirmed": True, "expected_kid": stale, "passphrase": passphrase},
        )
        assert conflict.status_code == 409 and conflict.json()["code"] == "vault_conflict"
        assert "x-lucern-vault" not in conflict.headers
        assert vault.status()["kid"] == kid
        reset = await api.post(
            prefix + "/reset",
            json={"confirmed": True, "expected_kid": kid, "passphrase": passphrase},
        )
        assert reset.status_code == 200 and reset.json()["kid"] != kid
        assert set(reset.json()) == {"kid", "slots", "status", "reason", "issues"}
        assert passphrase not in reset.text


@pytest.mark.asyncio
async def test_vault_body_errors_are_value_free_and_foreign_origins_blocked(isolated_vault):
    app, _ = isolated_vault
    marker = "invalid-private-input-for-the-vault"
    async with client(app) as api:
        for body in ({"passphrase": [marker]}, {"passphrase": marker, marker: marker}):
            invalid = await api.post("/api/settings/vault/passphrase", json=body)
            assert invalid.status_code == 422
            assert marker not in invalid.text and "input" not in invalid.text
            assert "x-lucern-vault" not in invalid.headers
        oversized = await api.post("/api/settings/vault/unlock", json={"passphrase": marker * 2048})
        assert oversized.status_code == 413 and marker not in oversized.text
        foreign = await api.post(
            "/api/settings/vault/unlock",
            json={"passphrase": marker},
            headers={"Origin": "https://foreign.invalid"},
        )
        assert foreign.status_code == 403 and marker not in foreign.text
        paired = await api.get(
            "/api/settings/vault/status", headers={"Authorization": "Bearer dt_lan_unissued"}
        )
        assert paired.status_code in {401, 403}


@pytest.mark.asyncio
async def test_public_vault_attempts_are_rate_limited_without_blocking_status(
    isolated_vault, monkeypatch
):
    app, _ = isolated_vault
    from deeptutor.api.routers.settings_domains import vault as routes

    monkeypatch.setattr(routes, "RATE_CAP", 2)
    async with client(app) as api:
        for _ in range(2):
            response = await api.post(
                "/api/settings/vault/unlock", json={"passphrase": "fixture-only"}
            )
            assert response.status_code == 428
        limited = await api.post("/api/settings/vault/unlock", json={"passphrase": "fixture-only"})
        assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0
        assert "x-lucern-vault" not in limited.headers
        assert (await api.get("/api/settings/vault/status")).status_code == 200


@pytest.mark.asyncio
async def test_internal_unlock_requires_both_loopback_and_instance_and_keeps_old_key(
    isolated_vault,
):
    app, vault = isolated_vault
    from deeptutor.utils.secrets_vault import key_id

    key = os.urandom(32)
    payload = {
        "kid": key_id(key),
        "kek_b64": base64.b64encode(key).decode(),
        "source": "electron_safestorage",
    }
    path = "/internal/maintenance/vault-unlock"
    async with client(app) as local, client(app, peer="192.0.2.10") as remote:
        headers = {"X-DeepTutor-Instance": "local-test-instance"}
        assert (await local.post(path, json=payload)).status_code == 404
        assert (await remote.post(path, json=payload, headers=headers)).status_code == 401
        accepted = await local.post(path, json=payload, headers=headers)
        assert accepted.status_code == 200 and accepted.json()["kid"] == payload["kid"]
        assert payload["kek_b64"] not in accepted.text
        invalid = await local.post(
            path, json={**payload, "unexpected": payload["kek_b64"]}, headers=headers
        )
        assert invalid.status_code == 422 and payload["kek_b64"] not in invalid.text
        wrong = {**payload, "kid": f"{int(payload['kid'], 16) ^ 1:08x}"}
        denied = await local.post(path, json=wrong, headers=headers)
        assert denied.status_code == 428 and payload["kek_b64"] not in denied.text
        assert vault.status()["kid"] == payload["kid"]


@pytest.mark.asyncio
async def test_authenticated_remote_admin_still_cannot_unlock_desktop_instance(
    isolated_vault, monkeypatch
):
    from deeptutor.api import local_origin_guard
    from deeptutor.api.routers import auth
    from deeptutor.services import auth as auth_service
    from deeptutor.utils.secrets_vault import key_id

    app, vault = isolated_vault
    config = {**local_origin_guard.load_auth_settings(), "enabled": True}
    monkeypatch.setattr(local_origin_guard, "load_auth_settings", lambda: config)
    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", os.urandom(32).hex())
    token = auth_service.create_token("vault-test-admin", role="admin")
    headers = {"Authorization": f"Bearer {token}", "X-DeepTutor-Instance": "local-test-instance"}
    learner = {
        "Authorization": "Bearer " + auth_service.create_token("vault-test-learner", role="user")
    }
    key = os.urandom(32)
    payload = {"kid": key_id(key), "kek_b64": base64.b64encode(key).decode()}
    async with client(app, peer="192.0.2.10") as remote:
        assert (await remote.get("/api/settings/vault/status")).status_code == 401
        assert (await remote.get("/api/settings/vault/status", headers=learner)).status_code == 403
        assert (
            await remote.post(
                "/api/settings/vault/passphrase",
                headers=learner,
                json={"passphrase": "learner-test-only"},
            )
        ).status_code == 403
        assert (await remote.get("/api/settings/vault/status", headers=headers)).status_code == 200
        denied = await remote.post(
            "/internal/maintenance/vault-unlock", json=payload, headers=headers
        )
        assert denied.status_code == 404
        assert vault.status()["status"] == "unconfigured"
