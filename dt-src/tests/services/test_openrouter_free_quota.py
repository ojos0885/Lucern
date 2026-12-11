"""Free daily requests and a key's USD spending cap are separate observations."""

from contextlib import nullcontext
import json
from types import SimpleNamespace

from fastapi import FastAPI
import httpx
import pytest

from deeptutor.api.routers import provider_funds as funds_router
from deeptutor.api.routers import settings as settings_router
from deeptutor.api.routers.settings_domains import catalog as settings_catalog
from deeptutor.api.routers.settings_domains import common as settings_common
from deeptutor.services.config.model_catalog import ModelCatalogService
from deeptutor.services.settings import provider_funds as funds
from deeptutor.services.settings import provider_funds_adapters as adapters
from deeptutor.services.settings import provider_funds_usage

MIDNIGHT = 1795046400  # 2026-11-19 00:00 UTC
COUNTS = {"used": 7, "limit": 50, "remaining": 43}
KEY = "quota-unit-test-only"
CONNECTION = {"connection_id": "openrouter-test"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    service = ModelCatalogService(tmp_path / "catalog.json")
    catalog = service.load()
    catalog["connections"].append(
        {
            "id": CONNECTION["connection_id"],
            "name": "OpenRouter",
            "provider": "openrouter",
            "base_url": "https://openrouter.ai/api/v1",
            "api_key": KEY,
            "api_format": "openai_chat",
        }
    )
    service.save(catalog)
    clock = [MIDNIGHT - 60]
    state = SimpleNamespace(
        admin=True,
        status=200,
        elapsed=0,
        outbound=[],
        body={
            "data": {"limit": 0, "limit_remaining": 0, "free_model_daily_requests": dict(COUNTS)}
        },
    )
    monkeypatch.setattr(
        settings_common, "get_current_user", lambda: SimpleNamespace(is_admin=state.admin)
    )
    monkeypatch.setattr(
        funds_router, "get_current_user", lambda: SimpleNamespace(is_admin=state.admin)
    )
    monkeypatch.setattr(settings_common, "get_model_catalog_service", lambda: service)
    monkeypatch.setattr(
        settings_common, "get_settings_draft_service", lambda: SimpleNamespace(load=lambda: {})
    )
    monkeypatch.setattr(settings_catalog, "_runtime_catalog_write", nullcontext)
    monkeypatch.setattr(funds, "get_model_catalog_service", lambda: service)
    monkeypatch.setattr(funds, "store_path", lambda: tmp_path / "funds.json")
    monkeypatch.setattr(provider_funds_usage, "ledger_path", lambda: tmp_path / "usage.sqlite3")
    monkeypatch.setattr(funds.time, "time", lambda: clock[0])

    # Only intercept the two official HTTP resources. The real ASGI handlers
    # still use their own client, account checks and local catalog transactions.
    real_send = httpx.AsyncClient.send

    async def send(self, request, **kwargs):
        if request.url.host == "app.test":
            return await real_send(self, request, **kwargs)

        def reply(status, **payload):
            response = httpx.Response(status, request=request, **payload)
            if kwargs.get("stream"):
                return httpx.Response(
                    status,
                    headers=response.headers,
                    request=request,
                    stream=httpx.ByteStream(response.content),
                )
            return response

        state.outbound.append((request.method, str(request.url)))
        assert request.method == "GET"
        if str(request.url) == "https://openrouter.ai/api/v1" + "/key":
            assert request.headers["Authorization"] == "Bearer " + KEY
            clock[0] += state.elapsed
            return reply(state.status, json=state.body)
        assert str(request.url) == "https://openrouter.ai/api/v1" + "/models"
        return reply(
            200,
            json={
                "data": [
                    {
                        "id": "openrouter/free",
                        "pricing": {"prompt": "0", "completion": "0"},
                        "supported_parameters": ["tools", "tool_choice"],
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    app = FastAPI()
    app.include_router(settings_router.router, prefix="/api/settings")
    app.include_router(funds_router.router, prefix="/api/settings/provider-funds")
    return (
        service,
        state,
        clock,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app.test"),
    )


@pytest.mark.parametrize(
    "counts",
    [
        None,
        {},
        {"used": 7, "limit": 50},
        {**COUNTS, "remaining": False},
        {**COUNTS, "used": 0.0},
        {**COUNTS, "limit": "50"},
        {**COUNTS, "remaining": -1},
        {**COUNTS, "remaining": 42},
        {**COUNTS, "limit": 2**53},
    ],
)
def test_unusable_daily_observation_preserves_the_money_fields(counts):
    actual = adapters.parse_official(
        "openrouter",
        {
            "data": {
                "limit": 0,
                "limit_remaining": 0,
                "free_model_daily_requests": counts,
                "effective_budget": {"remaining_usd": 12.5},
            }
        },
    )
    assert "free_model_daily_requests" not in actual
    assert actual["amounts"] == [
        {"kind": "key_limit", "currency": "USD", "amount": "0"},
        {"kind": "effective_limit", "currency": "USD", "amount": "12.5"},
    ]


@pytest.mark.asyncio
async def test_funds_refresh_persists_the_observed_utc_day_under_the_original_key(env):
    _, state, clock, client = env
    state.body["data"]["account_email"] = "private-at-example.invalid"
    state.body["data"]["free_model_daily_requests"]["private"] = "never-store-this"
    async with client:
        path = "/api/settings/provider-funds"
        old = (await client.get(path, params=CONNECTION)).json()
        result = await client.post(
            path + "/refresh",
            json={"ref": CONNECTION, "connection_revision": old["connection_revision"]},
        )
        assert result.status_code == 200, result.text
        data = result.json()
        snap = data["official"]["free_model_daily_requests"]
        assert snap["remaining"] == 43 and snap["resets_at"] == snap["expires_at"] == MIDNIGHT
        assert "free_model_daily_requests" not in data["attempt"]
        assert len(data["official"]["amounts"]) == 1
        clock[0] = MIDNIGHT
        reopened = (await client.get(path, params=CONNECTION)).json()
        assert reopened["official"]["free_model_daily_requests"] == snap
        assert reopened["observed_at"] >= snap["expires_at"]
        assert reopened["official"]["stale"] is False  # USD observation still within five minutes
        assert len(state.outbound) == 1
        for secret in (KEY, "never-store-this", "private-at-example.invalid"):
            assert (
                secret not in json.dumps(reopened) and secret not in funds.store_path().read_text()
            )
        state.admin = False
        denied = await client.get(path, params=CONNECTION)
        assert denied.status_code == 403 and "free_model_daily_requests" not in denied.text


@pytest.mark.asyncio
async def test_account_key_change_and_stale_attempt_invalidate_counts(env):
    service, state, clock, client = env
    clock[0] = MIDNIGHT - 3600
    async with client:
        path = "/api/settings/provider-funds"
        revision = (await client.get(path, params=CONNECTION)).json()["connection_revision"]
        request = {"ref": CONNECTION, "connection_revision": revision}
        original = (await client.post(path + "/refresh", json=request)).json()["official"]
        assert original["free_model_daily_requests"]["expires_at"] == clock[0] + 300
        clock[0] += 61
        state.status = 429
        failure = (await client.post(path + "/refresh", json=request)).json()
        assert failure["attempt"]["status"] == "rate_limited"
        assert failure["official"]["stale"] is True
        assert (
            failure["official"]["free_model_daily_requests"]
            == original["free_model_daily_requests"]
        )
        catalog = service.load()
        saved = next(
            row for row in catalog["connections"] if row["id"] == CONNECTION["connection_id"]
        )
        saved["api_key"] = "new-unit-test-only"
        service.save(catalog)
        changed = (await client.get(path, params=CONNECTION)).json()
        assert changed["official"] is None and changed["configuration_changed"]
        assert "new-unit-test-only" not in json.dumps(changed)
    assert len(state.outbound) == 2


@pytest.mark.asyncio
async def test_observation_crossing_utc_midnight_is_not_assigned_to_either_day(env):
    service, state, clock, client = env
    state.elapsed = 2
    clock[0] = MIDNIGHT - 1
    async with client:
        rev = (await client.get("/api/settings/provider-funds", params=CONNECTION)).json()[
            "connection_revision"
        ]
        refreshed = (
            await client.post(
                "/api/settings/provider-funds/refresh",
                json={"ref": CONNECTION, "connection_revision": rev},
            )
        ).json()
        assert refreshed["attempt"]["status"] == "ok"
        assert "free_model_daily_requests" not in refreshed["official"]
