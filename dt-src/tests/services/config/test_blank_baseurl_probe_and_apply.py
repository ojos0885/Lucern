"""Regression tests for blank-base_url vendor-default providers, probe/apply, and origin guards."""

from __future__ import annotations

from copy import deepcopy
import json
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.main import app
from deeptutor.api.routers import auth as auth_router
from deeptutor.api.routers.settings_domains import catalog as catalog_routes
from deeptutor.api.routers.settings_domains import common
from deeptutor.services.config.model_catalog import (
    CATALOG_SECRET_MASK,
    CatalogCredentialOriginError,
    ModelCatalogService,
    redact_catalog_secrets,
    restore_catalog_secrets,
)
from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config
from deeptutor.services.config.settings_draft import SettingsDraftService, merge_draft_secrets
from deeptutor.services.model_selection.llm import list_llm_options
from deeptutor.utils.secrets_vault import get_vault


@pytest.fixture
def isolated_settings(tmp_path, monkeypatch):
    for name in (
        "DEEPTUTOR_VAULT_STDIN",
        "LUCERN_VAULT_KEY",
        "LUCERN_VAULT_PASSPHRASE_FILE",
        "LUCERN_VAULT_KEY_FILE",
    ):
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "workspace"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(home / "data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault" / "kek.json"))
    get_vault().add_passphrase_slot("test-passphrase-fixture")
    folder = home / "data" / "user" / "settings"
    cat_svc = ModelCatalogService(folder / "model_catalog.json")
    draft_svc = SettingsDraftService(folder / "settings_draft.json")
    monkeypatch.setattr(common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(common, "get_model_catalog_service", lambda: cat_svc)
    monkeypatch.setattr(common, "get_settings_draft_service", lambda: draft_svc)
    return cat_svc, draft_svc


def _seed_catalog(cat_svc: ModelCatalogService) -> dict:
    cat = cat_svc.load()
    cat["connections"] = [
        {
            "id": "conn-gemini",
            "name": "Gemini",
            "provider": "gemini",
            "source_service": "llm",
            "api_key": "AIzaSyGeminiFixtureKey",
            "base_url": "",
            "api_version": "",
            "api_format": "auto",
            "extra_headers": {"X-Existing": "header-secret"},
        },
        {
            "id": "conn-openai",
            "name": "OpenAI",
            "provider": "openai",
            "source_service": "llm",
            "api_key": ["sk-pool-one", "sk-pool-two"],
            "base_url": "",
            "api_version": "",
            "api_format": "auto",
        },
        {
            "id": "conn-minimax",
            "name": "MiniMax",
            "provider": "minimax",
            "source_service": "llm",
            "api_key": "sk-minimax-fixture",
            "base_url": "",
            "api_version": "",
            "api_format": "auto",
        },
        {
            "id": "conn-custom-blank",
            "name": "Custom Blank",
            "provider": "custom",
            "source_service": "llm",
            "api_key": "sk-custom-fixture",
            "base_url": "",
            "api_version": "",
            "api_format": "auto",
        },
        {
            "id": "conn-gemini-relay",
            "name": "Gemini Relay",
            "provider": "gemini",
            "source_service": "llm",
            "api_key": "sk-relay-fixture",
            "base_url": "https://relay.example.test/v1",
            "api_version": "",
            "api_format": "auto",
        },
    ]
    cat["services"]["llm"]["profiles"] = [
        {
            "id": "legacy-deepseek",
            "name": "DeepSeek",
            "binding": "deepseek",
            "base_url": "",
            "api_key": "sk-deepseek-fixture",
            "api_version": "",
            "api_format": "auto",
            "models": [{"id": "m-ds", "name": "deepseek-chat", "model": "deepseek-chat"}],
        },
        {
            "id": "linked-gemini",
            "name": "Gemini",
            "binding": "gemini",
            "provider_ref": {
                "connection_id": "conn-gemini",
                "binding": "gemini",
                "default_base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
            },
            "base_url": "",
            "api_key": "",
            "api_version": "",
            "models": [
                {
                    "id": "m-gem",
                    "name": "gemini-4-neon",
                    "model": "gemini-4-neon",
                    "provider_ref": {
                        "connection_id": "conn-gemini",
                        "binding": "gemini",
                        "default_base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                    },
                }
            ],
        },
    ]
    cat["services"]["llm"]["active_profile_id"] = "legacy-deepseek"
    cat["services"]["llm"]["active_model_id"] = "m-ds"
    cat["services"]["search"]["profiles"] = [
        {
            "id": "search-brave",
            "name": "Brave",
            "provider": "brave",
            "base_url": "",
            "api_key": "brave-fixture-key",
            "api_version": "",
            "proxy": "",
            "models": [],
        }
    ]
    return cat_svc.save(cat)


@pytest.mark.asyncio
async def test_probe_and_fetch_models_work_for_blank_baseurl_builtin_providers(
    isolated_settings, monkeypatch
):
    from deeptutor.services.llm import factory
    from deeptutor.services.settings import provider_probe

    cat_svc, _ = isolated_settings
    _seed_catalog(cat_svc)
    seen_probes: list[tuple[str, str, str, dict]] = []
    seen_search: list[tuple[str, str, str]] = []
    seen_fetches: list[tuple[str, str, str]] = []

    async def fake_probe(binding, base_url, api_key, api_format="auto", extra_headers=None, api_version="", llm_network=None):
        seen_probes.append((binding, base_url, api_key, dict(extra_headers or {})))
        return {"status": "connected", "models": [{"id": f"{binding}-model"}]}

    async def fake_search(binding, base_url, api_key, *, proxy=""):
        seen_search.append((binding, base_url, api_key))
        return {"status": "connected", "models": []}

    async def fake_fetch(binding, base_url, api_key, api_format="auto", llm_network=None):
        seen_fetches.append((binding, base_url, api_key))
        return [f"{binding}-listed"]

    monkeypatch.setattr(provider_probe, "probe_provider", fake_probe)
    monkeypatch.setattr(provider_probe, "probe_search_provider", fake_search)
    monkeypatch.setattr(factory, "fetch_models", fake_fetch)

    # 1. Gemini connection (blank on disk, expanded default URL + masked header JSON string sent)
    res = await catalog_routes.test_provider_connection(
        catalog_routes.ProviderProbePayload(
            connection_id="conn-gemini",
            binding="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            api_key=CATALOG_SECRET_MASK,
            extra_headers=json.dumps({"X-Existing": CATALOG_SECRET_MASK, "X-Added": "ok"}),
            service="llm",
        )
    )
    assert res["status"] == "connected"
    assert seen_probes[-1] == (
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "AIzaSyGeminiFixtureKey",
        {"X-Existing": "header-secret", "X-Added": "ok"},
    )

    # 2. Gemini connection with blank base_url sent directly resolves server-side default URL
    res = await catalog_routes.test_provider_connection(
        catalog_routes.ProviderProbePayload(
            connection_id="conn-gemini",
            binding="gemini",
            base_url="",
            api_key=CATALOG_SECRET_MASK,
            service="llm",
        )
    )
    assert res["status"] == "connected"
    assert seen_probes[-1][1] == "https://generativelanguage.googleapis.com/v1beta/openai/"

    # 3. OpenAI key-pool connection
    res = await catalog_routes.test_provider_connection(
        catalog_routes.ProviderProbePayload(
            connection_id="conn-openai",
            binding="openai",
            base_url="https://api.openai.com/v1",
            api_key=[CATALOG_SECRET_MASK, CATALOG_SECRET_MASK],
            service="llm",
        )
    )
    assert res["status"] == "connected"
    assert seen_probes[-1][2] == "sk-pool-one"

    # 4. MiniMax switched to Anthropic format on same host
    res = await catalog_routes.test_provider_connection(
        catalog_routes.ProviderProbePayload(
            connection_id="conn-minimax",
            binding="minimax",
            api_format="anthropic",
            base_url="https://api.minimax.io/anthropic",
            api_key=CATALOG_SECRET_MASK,
            service="llm",
        )
    )
    assert res["status"] == "connected"
    assert seen_probes[-1][2] == "sk-minimax-fixture"

    # 5. Legacy DeepSeek profile (blank base_url on disk)
    res = await catalog_routes.test_provider_connection(
        catalog_routes.ProviderProbePayload(
            profile_id="legacy-deepseek",
            binding="deepseek",
            base_url="https://api.deepseek.com",
            api_key=CATALOG_SECRET_MASK,
            service="llm",
        )
    )
    assert res["status"] == "connected"
    assert seen_probes[-1][2] == "sk-deepseek-fixture"

    # 6. Search profile (provider="brave", blank base_url)
    res = await catalog_routes.test_provider_connection(
        catalog_routes.ProviderProbePayload(
            profile_id="search-brave",
            binding="brave",
            base_url="",
            api_key=CATALOG_SECRET_MASK,
            service="search",
        )
    )
    assert res["status"] == "connected"
    assert seen_search[-1] == ("brave", "", "brave-fixture-key")

    # 7. POST /fetch-models for blank-base_url legacy profile and connection
    fm1 = await catalog_routes.fetch_models_from_provider(
        catalog_routes.FetchModelsPayload(
            profile_id="legacy-deepseek",
            binding="deepseek",
            base_url="https://api.deepseek.com",
            api_key=CATALOG_SECRET_MASK,
            service="llm",
        )
    )
    assert fm1["models"] == [{"id": "deepseek-listed", "name": "deepseek-listed"}]
    assert seen_fetches[-1][2] == "sk-deepseek-fixture"

    fm2 = await catalog_routes.fetch_models_from_provider(
        catalog_routes.FetchModelsPayload(
            connection_id="conn-gemini",
            binding="gemini",
            base_url="",
            api_key=CATALOG_SECRET_MASK,
            service="llm",
        )
    )
    assert fm2["models"] == [{"id": "gemini-listed", "name": "gemini-listed"}]
    assert seen_fetches[-1] == (
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "AIzaSyGeminiFixtureKey",
    )


@pytest.mark.asyncio
async def test_origin_guard_still_blocks_cross_origin_and_cross_binding_secret_reuse(
    isolated_settings, monkeypatch
):
    from deeptutor.services.settings import provider_probe

    cat_svc, _ = isolated_settings
    _seed_catalog(cat_svc)

    async def forbid_probe(*args, **kwargs):
        pytest.fail("Upstream probe must not be contacted when origin/binding changed")

    monkeypatch.setattr(provider_probe, "probe_provider", forbid_probe)
    monkeypatch.setattr(provider_probe, "probe_search_provider", forbid_probe)

    # Cross-origin URL on blank-base_url Gemini connection
    with pytest.raises(HTTPException) as exc1:
        await catalog_routes.test_provider_connection(
            catalog_routes.ProviderProbePayload(
                connection_id="conn-gemini",
                binding="gemini",
                base_url="https://evil.example.test/v1",
                api_key=CATALOG_SECRET_MASK,
                service="llm",
            )
        )
    assert exc1.value.status_code == 400

    # Switching binding from gemini -> openai with blank URLs
    with pytest.raises(HTTPException) as exc2:
        await catalog_routes.test_provider_connection(
            catalog_routes.ProviderProbePayload(
                connection_id="conn-gemini",
                binding="openai",
                base_url="",
                api_key=CATALOG_SECRET_MASK,
                service="llm",
            )
        )
    assert exc2.value.status_code == 400

    # Custom provider (no default URL) pointing to an external URL
    with pytest.raises(HTTPException) as exc3:
        await catalog_routes.test_provider_connection(
            catalog_routes.ProviderProbePayload(
                connection_id="conn-custom-blank",
                binding="custom",
                base_url="https://evil.example.test/v1",
                api_key=CATALOG_SECRET_MASK,
                service="llm",
            )
        )
    assert exc3.value.status_code == 400

    # Clearing a custom relay URL on Gemini must NOT leak relay key to Google
    with pytest.raises(HTTPException) as exc4:
        await catalog_routes.test_provider_connection(
            catalog_routes.ProviderProbePayload(
                connection_id="conn-gemini-relay",
                binding="gemini",
                base_url="",
                api_key=CATALOG_SECRET_MASK,
                service="llm",
            )
        )
    assert exc4.value.status_code == 400

    # Switching search provider brave -> tavily with blank URLs
    with pytest.raises(HTTPException) as exc5:
        await catalog_routes.test_provider_connection(
            catalog_routes.ProviderProbePayload(
                profile_id="search-brave",
                binding="tavily",
                base_url="",
                api_key=CATALOG_SECRET_MASK,
                service="search",
            )
        )
    assert exc5.value.status_code == 400


@pytest.mark.asyncio
async def test_apply_allows_toggling_blank_and_vendor_default_url_and_preserves_keys_over_stale_draft(
    isolated_settings,
):
    cat_svc, draft_svc = isolated_settings
    _seed_catalog(cat_svc)

    # Save a stale draft where conn-gemini has an empty api_key (must NOT wipe live key)
    stale = cat_svc.load()
    for conn in stale["connections"]:
        if conn["id"] == "conn-gemini":
            conn["api_key"] = ""
    draft_svc.save({"catalog": stale, "extensions": {}})

    # Fill Gemini's official default URL explicitly while keeping api_key="***"
    redacted = redact_catalog_secrets(cat_svc.load())
    for conn in redacted["connections"]:
        if conn["id"] == "conn-gemini":
            conn["base_url"] = "https://generativelanguage.googleapis.com/v1beta/openai/"
    await catalog_routes.apply_catalog(common.CatalogPayload(catalog=redacted))
    after_fill = cat_svc.load()
    gem = next(c for c in after_fill["connections"] if c["id"] == "conn-gemini")
    assert gem["base_url"] == "https://generativelanguage.googleapis.com/v1beta/openai/"
    assert gem["api_key"] == "AIzaSyGeminiFixtureKey"

    # Clear back to blank "" while keeping api_key="***"
    redacted2 = redact_catalog_secrets(after_fill)
    for conn in redacted2["connections"]:
        if conn["id"] == "conn-gemini":
            conn["base_url"] = ""
    await catalog_routes.apply_catalog(common.CatalogPayload(catalog=redacted2))
    after_clear = cat_svc.load()
    gem2 = next(c for c in after_clear["connections"] if c["id"] == "conn-gemini")
    assert gem2["base_url"] == ""
    assert gem2["api_key"] == "AIzaSyGeminiFixtureKey"

    # Verify locked-vault guard_stored_origins also permits "" <-> default URL and blocks cross-origin
    get_vault().lock()
    locked_open = cat_svc.load()
    for conn in locked_open["connections"]:
        if conn["id"] == "conn-gemini":
            conn["base_url"] = "https://generativelanguage.googleapis.com/v1beta/openai/"
    cat_svc.save(locked_open)

    bad = deepcopy(locked_open)
    for conn in bad["connections"]:
        if conn["id"] == "conn-gemini":
            conn["base_url"] = "https://evil.example.test/v1"
    with pytest.raises(CatalogCredentialOriginError):
        cat_svc.save(bad)


def test_get_settings_serializes_key_pool_and_dangling_provider_ref_does_not_crash_models(
    isolated_settings,
):
    cat_svc, _ = isolated_settings
    cat = _seed_catalog(cat_svc)
    cat["services"]["llm"]["profiles"].extend(
        [
            {
                "id": "keypool-profile",
                "name": "OpenAI Pool",
                "binding": "openai",
                "base_url": "",
                "api_key": ["sk-one", "sk-two"],
                "api_version": "",
                "models": [{"id": "kp-1", "name": "gpt-6-astra", "model": "gpt-6-astra"}],
            },
            {
                "id": "broken-linked",
                "name": "Deleted Provider",
                "binding": "gemini",
                "provider_ref": {"connection_id": "conn-deleted", "binding": "gemini"},
                "base_url": "",
                "api_key": "",
                "api_version": "",
                "models": [
                    {
                        "id": "m-broken",
                        "name": "orphan-model",
                        "model": "orphan-model",
                        "provider_ref": {"connection_id": "conn-deleted", "binding": "gemini"},
                    }
                ],
            },
        ]
    )
    cat_svc.save(cat)

    # GET /api/settings must serialize list[str] api_key without 500 ResponseValidationError
    app.dependency_overrides[auth_router.require_admin] = lambda: None
    try:
        client = TestClient(app)
        resp = client.get("/api/settings")
        assert resp.status_code == 200, resp.text
        llm_profiles = resp.json()["catalog"]["services"]["llm"]["profiles"]
        kp = next(p for p in llm_profiles if p["id"] == "keypool-profile")
        assert kp["api_key"] == [CATALOG_SECRET_MASK, CATALOG_SECRET_MASK]
    finally:
        app.dependency_overrides.clear()

    # list_llm_options and resolve_llm_runtime_config skip broken provider_ref instead of crashing
    loaded = cat_svc.load()
    options = list_llm_options(loaded)["options"]
    model_names = [item["model"] for item in options]
    assert "deepseek-chat" in model_names
    assert "gemini-4-neon" in model_names
    assert "gpt-6-astra" in model_names
    assert "orphan-model" not in model_names

    resolved = resolve_llm_runtime_config(
        catalog=loaded,
        llm_selection={"profile_id": "linked-gemini", "model_id": "m-gem"},
    )
    assert resolved.binding == "gemini"
    assert resolved.model == "gemini-4-neon"
    assert resolved.api_key == "AIzaSyGeminiFixtureKey"
    assert resolved.base_url == "https://generativelanguage.googleapis.com/v1beta/openai/"


@pytest.mark.asyncio
async def test_legacy_managed_gateway_returns_actionable_400_instead_of_500(
    isolated_settings, tmp_path, monkeypatch
):
    from deeptutor.services import network_gateway
    from deeptutor.services.llm.error_mapping import map_error
    from deeptutor.services.llm.exceptions import LLMConfigError
    from deeptutor.services.network_gateway import NetworkGateway
    from deeptutor.services.network_gateway_store import GatewayError
    from deeptutor.services.settings.live_provider_catalog import _fetch_models_dev_json

    cat_svc, _ = isolated_settings
    _seed_catalog(cat_svc)

    gw_dir = tmp_path / "legacy-gw"
    gw_dir.mkdir()
    (gw_dir / "gateway.json").write_text(
        json.dumps({"mode": "managed", "revision": "legacy"}), encoding="utf-8"
    )
    gw = NetworkGateway(gw_dir)
    monkeypatch.setattr(network_gateway, "get_network_gateway", lambda: gw)

    # 1. POST /api/settings/test-provider returns actionable HTTP 400 (never HTTP 500)
    with pytest.raises(HTTPException) as probe_exc:
        await catalog_routes.test_provider_connection(
            catalog_routes.ProviderProbePayload(
                connection_id="conn-gemini",
                binding="gemini",
                base_url="",
                api_key=CATALOG_SECRET_MASK,
                service="llm",
            )
        )
    assert probe_exc.value.status_code == 400
    assert "Settings → Network" in str(probe_exc.value.detail)

    # 2. POST /api/settings/fetch-models returns actionable HTTP 400 (never 502 raw code)
    with pytest.raises(HTTPException) as fetch_exc:
        await catalog_routes.fetch_models_from_provider(
            catalog_routes.FetchModelsPayload(
                connection_id="conn-gemini",
                binding="gemini",
                base_url="",
                api_key=CATALOG_SECRET_MASK,
                service="llm",
            )
        )
    assert fetch_exc.value.status_code == 400
    assert "Settings → Network" in str(fetch_exc.value.detail)

    # 3. _fetch_models_dev_json degrades to None instead of crashing onboarding catalog
    assert await _fetch_models_dev_json() is None

    # 4. map_error classifies GatewayError as actionable LLMConfigError
    mapped = map_error(GatewayError("invalid_local_proxy_url"), provider="gemini")
    assert isinstance(mapped, LLMConfigError)
    assert "Settings → Network" in str(mapped)
