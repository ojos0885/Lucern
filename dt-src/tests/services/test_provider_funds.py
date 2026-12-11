from copy import deepcopy
import json
from types import SimpleNamespace

import httpx
import pytest

from deeptutor.services.settings import provider_funds as funds
from deeptutor.services.settings import provider_funds_adapters as adapters
from deeptutor.services.settings import provider_funds_store as store
from deeptutor.services.settings import provider_funds_usage as usage

NOW = 1793922000.0
REF = {"service": "llm", "profile_id": "profile-one"}


@pytest.fixture
def env(monkeypatch, tmp_path):
    source = {"id": "profile-one", "name": "DeepSeek", "binding": "deepseek", "api_key": "private-key-never-return", "base_url": "https://api.deepseek.com/v1",
              "models": [{"id": "model-one", "model": "deepseek-chat"}]}
    catalog = {"services": {"llm": {"profiles": [source]}}}
    monkeypatch.setattr(funds, "get_model_catalog_service", lambda: SimpleNamespace(load=lambda: deepcopy(catalog)))
    monkeypatch.setattr(funds, "store_path", lambda: tmp_path / "funds.json")
    monkeypatch.setattr(usage, "ledger_path", lambda: tmp_path / "usage.sqlite3")
    clock = [NOW]
    monkeypatch.setattr(funds.time, "time", lambda: clock[0])
    return SimpleNamespace(source=source, catalog=catalog, path=tmp_path / "funds.json", clock=clock, ledger=tmp_path / "usage.sqlite3")


def good_body(total="12.30"):
    return {"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": total, "granted_balance": "2.30", "topped_up_balance": "10.00"}]}


def record(amount="50.25", expires=NOW + 86400):
    return {"amount": amount, "currency": "CNY", "observed_at": NOW - 100, "expires_at": expires}


def test_get_is_local_and_unknown_is_not_zero(env):
    value = funds.view(REF)
    assert value["official"] is None and value["snapshot"] is None and value["budget"] is None
    assert value["recent_call"]["state"] == "no_history"
    assert not env.path.exists()
    assert "private-key" not in json.dumps(value)


@pytest.mark.parametrize("url", ["https://api.deepseek.com.evil.test/v1", "http://api.deepseek.com/v1", "https://api.deepseek.com:444/v1", "https://secret@api.deepseek.com/v1", "https://api.deepseek.com/v1?key=secret", "https://api.deepseek.com/private", "https://api.deepseek.com/v1#fragment"])
def test_official_lookup_never_sends_keys_to_modified_endpoints(env, url):
    spec = adapters.descriptor({**env.source, "base_url": url})
    assert not spec["query_supported"] and spec["query_url"] is None and spec["console_url"] is None


@pytest.mark.parametrize("value", [None, "", "NaN", "Infinity", True, "1e10", "1000000000001", {}, "12.000000001"])
def test_invalid_money_is_not_coerced_to_zero(value):
    with pytest.raises(ValueError):
        adapters.amount(value)


def test_openrouter_limits_are_separate_and_null_is_not_balance():
    value = adapters.parse_official("openrouter", {"data": {"limit": 100, "limit_remaining": 74.5, "effective_budget": {"remaining_usd": 17.5}}})
    assert [r["kind"] for r in value["amounts"]] == ["key_limit", "effective_limit"]
    assert value["provider_available"] is None
    empty = adapters.parse_official("openrouter", {"data": {"limit": None, "limit_remaining": None}})
    assert empty["amounts"] == [] and empty["provider_available"] is None


def test_retired_siliconflow_only_queries_models(env):
    spec = adapters.descriptor({**env.source, "binding": "siliconflow", "base_url": "https://api.siliconflow.cn/v1"})
    assert spec["balance_support"] == "retired" and spec["query_url"] == "https://api.siliconflow.cn/v1/models"
    value = adapters.parse_official("siliconflow", {"data": [{"id": "real-model"}]})
    assert value["amounts"] == [] and value["provider_available"] is None


@pytest.mark.parametrize("key", [[], ["a", "b"], None, "***", ""])
def test_missing_or_multiple_keys_are_not_silently_selected(env, key):
    assert not adapters.descriptor({**env.source, "api_key": key})["query_supported"]


@pytest.mark.asyncio
@pytest.mark.parametrize("code,status,auth", [(401, "unauthorized", "rejected"), (403, "forbidden", "unknown"), (429, "rate_limited", "unknown"), (402, "payment_required", "unknown"), (302, "http_error", "unknown"), (500, "http_error", "unknown")])
async def test_network_errors_do_not_leak_response_or_follow_redirects(env, monkeypatch, code, status, auth):
    calls = []
    async def handle(request):
        calls.append(request)
        return httpx.Response(code, json={"secret": env.source["api_key"]}, headers={"Location": "https://evil.test"})
    original = httpx.AsyncClient
    def client(**kwargs):
        assert kwargs["follow_redirects"] is False and kwargs["trust_env"] is False
        return original(**kwargs, transport=httpx.MockTransport(handle))
    monkeypatch.setattr(adapters.httpx, "AsyncClient", client)
    result = await adapters.query_official(env.source, adapters.descriptor(env.source))
    assert result["status"] == status and result["authentication"] == auth and result["connection"] == "reachable"
    assert len(calls) == 1 and str(calls[0].url) == "https://api.deepseek.com/user/balance"
    assert calls[0].headers["Authorization"] == "Bearer " + env.source["api_key"]
    assert env.source["api_key"] not in json.dumps(result)


@pytest.mark.asyncio
async def test_zero_is_preserved_only_when_returned_by_official_api(env, monkeypatch):
    async def query(*args):
        return {"status": "ok", "connection": "reachable", "authentication": "accepted_for_query", **adapters.parse_official("deepseek", good_body("0.00"))}
    monkeypatch.setattr(adapters, "query_official", query)
    before = funds.view(REF)
    after = await funds.refresh(REF, before["connection_revision"])
    assert after["official"]["amounts"][0]["amount"] == "0.00"
    assert not after["official"]["stale"]
    assert "private-key" not in env.path.read_text()


@pytest.mark.asyncio
async def test_refresh_cooldown_and_failure_preserve_but_invalidate_last_snapshot(env, monkeypatch):
    calls = []
    async def query(*args):
        calls.append(1)
        if len(calls) > 1:
            return {"status": "timeout", "connection": "unknown", "authentication": "unknown"}
        return {"status": "ok", "connection": "reachable", "authentication": "accepted_for_query", **adapters.parse_official("deepseek", good_body())}
    monkeypatch.setattr(adapters, "query_official", query)
    revision = funds.view(REF)["connection_revision"]
    await funds.refresh(REF, revision)
    await funds.refresh(REF, revision)
    assert len(calls) == 1
    env.clock[0] += 61
    value = await funds.refresh(REF, revision)
    assert value["official"]["amounts"][0]["amount"] == "12.30"
    assert value["official"]["stale"] and value["attempt"]["status"] == "timeout"


@pytest.mark.asyncio
async def test_key_rotation_during_query_cannot_publish_old_funds(env, monkeypatch):
    async def query(*args):
        env.source["api_key"] = "replacement-key"
        return {"status": "ok", "connection": "reachable", "authentication": "accepted_for_query", **adapters.parse_official("deepseek", good_body())}
    monkeypatch.setattr(adapters, "query_official", query)
    with pytest.raises(store.FundsConflict):
        await funds.refresh(REF, funds.view(REF)["connection_revision"])
    value = funds.view(REF)
    assert value["configuration_changed"] and value["official"] is None


def test_manual_budget_separate_idempotent_versioned_and_expired(env):
    initial = funds.view(REF)
    saved = funds.save_manual(REF, initial["connection_revision"], 0, "snapshot", record(expires=NOW-1), "request-one")
    replay = funds.save_manual(REF, initial["connection_revision"], 0, "snapshot", record(expires=NOW-1), "request-one")
    assert saved == replay and replay["version"] == 1 and replay["snapshot"]["stale"]
    with pytest.raises(store.FundsConflict):
        funds.save_manual(REF, initial["connection_revision"], 0, "snapshot", record("999"), "request-two")
    with pytest.raises(store.FundsConflict):
        funds.save_manual(REF, initial["connection_revision"], 1, "snapshot", record("999"), "request-one")
    value = funds.save_manual(REF, initial["connection_revision"], 1, "budget", record("100"), "request-three")
    assert value["snapshot"]["amount"] == "50.25" and value["budget"]["amount"] == "100"
    assert value["official"] is None and value["budget"]["source"] == "personal_budget"
    clear = funds.save_manual(REF, initial["connection_revision"], 2, "snapshot", None, "request-clear")
    assert clear["snapshot"] is None and clear["budget"]["amount"] == "100"


def test_config_change_hides_previous_manual_funds(env):
    initial = funds.view(REF)
    funds.save_manual(REF, initial["connection_revision"], 0, "snapshot", record(), "request-one")
    env.source["api_key"] = "different-key"
    new = funds.view(REF)
    assert new["configuration_changed"] and new["snapshot"] is None
    with pytest.raises(store.FundsConflict):
        funds.save_manual(REF, initial["connection_revision"], 1, "budget", record(), "request-old")


def test_corrupt_funds_file_is_not_treated_as_empty_or_overwritten(env):
    env.path.write_text('{broken')
    with pytest.raises(store.FundsUnavailable):
        funds.view(REF)
    with pytest.raises(store.FundsUnavailable):
        funds.save_manual(REF, funds.load_source(REF)[3], 0, "snapshot", record(), "request-one")
    assert env.path.read_text() == '{broken'


def test_key_change_after_commit_does_not_false_confirm_or_clear_the_client_draft(env, monkeypatch):
    old = funds.update_store
    def change_after_commit(*args):
        result = old(*args)
        env.source['api_key'] = 'changed-after-commit'
        return result
    monkeypatch.setattr(funds, 'update_store', change_after_commit)
    initial = funds.view(REF)
    with pytest.raises(store.FundsConflict):
        funds.save_manual(REF, initial['connection_revision'], 0, 'snapshot', record(), 'request-race')
    assert funds.view(REF)['snapshot'] is None


def test_recent_call_is_historical_and_unfinished_outcome_is_unknown(env):
    from deeptutor.services.llm.usage_ledger import record_call, record_call_started
    call = {"call_id": "call-one", "profile_id": "profile-one", "model_id": "model-one", "service_name": "llm", "requested_model": "deepseek-chat", "status": "completed", "prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}
    record_call(env.ledger, call, started_at=NOW - 20)
    first = funds.view(REF)["recent_call"]
    assert first["record"]["status"] == "completed" and not first["credential_identity_recorded"]
    record_call_started(env.ledger, {**call, "call_id": "call-two"}, started_at=NOW-10)
    latest = funds.view(REF)["recent_call"]
    assert latest["record"]["status"] == "unconfirmed"
    env.source["models"][0]["model"] = "different-model"
    assert funds.view(REF)["recent_call"]["record"] is None
