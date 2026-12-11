"""Origin-bound fixtures exercise the normal settings probe and device-login entry points."""

from types import SimpleNamespace

from fastapi import HTTPException, Request, Response
import pytest

from deeptutor.api.routers import auth
from deeptutor.api.routers.settings_domains import catalog as catalog_routes
from deeptutor.api.routers.settings_domains import common, parsing
from deeptutor.services.config.model_catalog import (
    CATALOG_SECRET_MASK,
    CatalogCredentialOriginError,
    restore_catalog_secrets,
)


def catalog(base_url, key):
    return {
        "services": {
            "llm": {
                "profiles": [
                    {
                        "id": "demo-profile",
                        "base_url": base_url,
                        "api_key": key,
                        "extra_headers": {"X-Project": key},
                    }
                ]
            }
        }
    }


def test_same_origin_draft_preserves_key_and_headers_and_cross_origin_requires_reentry():
    current = catalog("https://school.example:443/v1", "fixture")
    same = catalog("https://school.example/v2", CATALOG_SECRET_MASK)
    restored = restore_catalog_secrets(same, current)["services"]["llm"]["profiles"][0]
    assert restored["api_key"] == restored["extra_headers"]["X-Project"] == "fixture"
    with pytest.raises(CatalogCredentialOriginError):
        restore_catalog_secrets(catalog("https://class.example", CATALOG_SECRET_MASK), current)
    replacement = restore_catalog_secrets(catalog("https://class.example", "new-fixture"), current)
    assert replacement["services"]["llm"]["profiles"][0]["api_key"] == "new-fixture"


@pytest.mark.asyncio
async def test_changed_origin_requires_new_probe_credentials_before_dispatch(monkeypatch):
    from deeptutor.services.llm import factory
    from deeptutor.services.parsing.engines.docling import config as docling_config
    from deeptutor.services.parsing.engines.docling import remote
    from deeptutor.services.settings import provider_probe

    def no_call(*args, **kwargs):
        pytest.fail("The provider must not be contacted before credentials match the origin")

    monkeypatch.setattr(common, "_require_settings_admin", lambda: None)
    current = catalog("https://school.example/v1", "fixture")
    monkeypatch.setattr(
        common, "get_model_catalog_service", lambda: SimpleNamespace(load=lambda: current)
    )
    monkeypatch.setattr(
        common, "get_settings_draft_service", lambda: SimpleNamespace(load=lambda: {})
    )
    monkeypatch.setattr(provider_probe, "probe_provider", no_call)
    monkeypatch.setattr(factory, "fetch_models", no_call)
    monkeypatch.setattr(
        docling_config,
        "resolve_docling_config",
        lambda: docling_config.DoclingConfig(
            api_base_url="https://school.example", api_token="fixture"
        ),
    )
    monkeypatch.setattr(remote, "verify_remote", no_call)
    fields = dict(
        profile_id="demo-profile", base_url="https://class.example/v1", api_key=CATALOG_SECRET_MASK
    )
    for route, payload in [
        (catalog_routes.test_provider_connection, catalog_routes.ProviderProbePayload(**fields)),
        (catalog_routes.fetch_models_from_provider, catalog_routes.FetchModelsPayload(**fields)),
        (
            parsing.test_docling_remote_connection,
            parsing.DoclingRemoteTest(api_base_url="https://class.example"),
        ),
    ]:
        with pytest.raises(HTTPException) as rejected:
            await route(payload)
        assert rejected.value.status_code == 400


@pytest.mark.asyncio
async def test_device_login_uses_frontend_policy_and_rate_limiter_before_authentication(
    monkeypatch,
):
    calls = []
    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth, "_require_private_frontend", lambda request: calls.append("private"))
    monkeypatch.setattr(auth, "_login_client_ip", lambda request: "client")

    def limiter(client, subject):
        assert client == "client" and subject.startswith("device:")
        calls.append("limit")
        raise HTTPException(429, "Try again later")

    monkeypatch.setattr(auth, "_check_login_rate_limit", limiter)
    monkeypatch.setattr(
        auth,
        "authenticate_device",
        lambda *args: pytest.fail("Expected the limiter to stop sign-in"),
    )
    request = Request({"type": "http", "method": "POST", "headers": [], "path": "/device-login"})
    response = Response()
    with pytest.raises(HTTPException) as rejected:
        await auth.device_login(
            auth.DeviceLoginRequest(pairing_code="ABCDEFGH", pin="123456"), request, response
        )
    assert rejected.value.status_code == 429
    assert calls == ["private", "limit"] and response.headers["cache-control"] == "no-store"
