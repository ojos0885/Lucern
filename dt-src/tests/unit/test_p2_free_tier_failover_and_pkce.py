"""Unit tests for Lucern v1.1 Batch P2 Track T1 (Catalog, Traps #1-#5, PKCE, Silent Discovery)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import hashlib
import base64
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import openai
import pytest

from deeptutor.api.contracts.responses.settings import (
    OnboardingReadinessResponseBeginnerCloudProvidersItem,
    ProbeLocalModelRuntimesResponse,
    SilentLocalDiscoveryResponse,
)
from deeptutor.api.routers import settings as settings_router
from deeptutor.api.routers.settings_domains import common as settings_common
from deeptutor.api.routers.settings_domains import diagnostics, oauth_openrouter
from deeptutor.services import keypool as keypool_mod
from deeptutor.services import local_runtime_probe as probe_mod
from deeptutor.services.config.model_catalog import ModelCatalogService
from deeptutor.services.llm import model_tier as mt_mod
from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider
from deeptutor.services.model_router import policy as mr_policy
from deeptutor.services.model_router import runtime as mr_runtime
from deeptutor.services.model_router import settings as mr_settings
from deeptutor.services.onboarding.free_tier_catalog import BY_ID, PROVIDERS
from deeptutor.services.onboarding.zero_key_onboarding import BEGINNER_CLOUD_PROVIDERS
from deeptutor.services.provider_registry import find_by_name, find_gateway
from deeptutor.utils.secrets_vault import LIVE_SECRETS, get_vault


@pytest.fixture(autouse=True)
def _isolated_t1_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "workspace"
    data_dir = home / "data"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_dir))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault" / "kek.json"))
    vault = get_vault()
    vault.add_passphrase_slot("p2-t1-test-passphrase")


def test_provider_registry_modelscope_groq_and_free_tier_catalog() -> None:
    ms = find_by_name("modelscope")
    assert ms is not None
    assert ms.is_gateway is True
    assert ms.detect_by_key_prefix == "ms-"
    assert ms.detect_by_base_keyword == "modelscope"
    assert ms.default_api_base == "https://api-inference.modelscope.cn/v1"
    assert ms.default_model == "Qwen/Qwen3-8B"

    groq = find_by_name("groq")
    assert groq is not None
    assert groq.detect_by_key_prefix == "gsk_"

    assert find_gateway(api_key="ms-" + "unittesttoken123456").name == "modelscope"
    assert find_gateway(api_key="gsk_" + "unittesttoken123456").name == "groq"
    assert find_gateway(api_key="sk-or-" + "unittesttoken123456").name == "openrouter"

    assert BY_ID["modelscope"].binding == "modelscope"
    assert BY_ID["modelscope"].recommended_model == "Qwen/Qwen3-8B"
    assert BY_ID["openrouter"].oauth_pkce_supported is True
    assert BY_ID["zhipu"].requires_credit_card is False

    for entry in BEGINNER_CLOUD_PROVIDERS:
        validated = OnboardingReadinessResponseBeginnerCloudProvidersItem.model_validate(entry)
        assert validated.quota_summary_zh
        assert validated.quota_summary_en
        assert validated.setup_minutes >= 1
        assert validated.channel_priority >= 1
        assert validated.requires_credit_card is False
    assert [p.id for p in PROVIDERS if p.region == "domestic" and p.tier_kind != "low_cost_paid"] == [
        "zhipu",
        "siliconflow",
        "dashscope",
        "modelscope",
    ]


def test_trap1_model_tier_does_not_misclassify_cloud_moe_or_modelscope() -> None:
    nemotron = mt_mod.resolve_model_tier("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free")
    assert nemotron.is_local_runtime is False
    assert nemotron.tier == mt_mod.TIER_MID

    ms_qwen = mt_mod.resolve_model_tier(
        "modelscope",
        "Qwen/Qwen3-8B",
        base_url="https://api-inference.modelscope.cn/v1",
    )
    assert ms_qwen.is_local_runtime is False
    assert ms_qwen.tier == mt_mod.TIER_MID

    # Existing local classifications remain intact
    assert mt_mod.resolve_model_tier("ollama", "qwen3:30b-a3b").tier == mt_mod.TIER_LOCAL
    assert mt_mod.resolve_model_tier("ollama", "mixtral:8x7b").tier == mt_mod.TIER_LOCAL
    assert mt_mod.resolve_model_tier("ollama", "qwen2.5:3b").tier == mt_mod.TIER_LOCAL


def test_trap2_keypool_parse_retry_after_and_is_all_cooling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert keypool_mod.MAX_RETRY_AFTER_S == 300.0
    assert keypool_mod.parse_retry_after({"Retry-After": "42"}) == 42.0
    assert keypool_mod.parse_retry_after({"retry-after": "1.5"}) == 1.5
    assert keypool_mod.parse_retry_after({"RETRY-AFTER": "999"}) == 300.0
    assert keypool_mod.parse_retry_after({"Retry-After": "-10"}) == 0.0
    assert keypool_mod.parse_retry_after({"Retry-After": "not-a-date"}) is None
    assert keypool_mod.parse_retry_after(None) is None

    base = datetime(2026, 12, 7, 8, 0, 0, tzinfo=timezone.utc)
    future_hdr = format_datetime(base + timedelta(seconds=75), usegmt=True)
    assert keypool_mod.parse_retry_after({"Retry-After": future_hdr}, now_epoch=base.timestamp()) == pytest.approx(75.0, abs=1.0)
    far_future_hdr = format_datetime(base + timedelta(seconds=900), usegmt=True)
    assert keypool_mod.parse_retry_after({"Retry-After": far_future_hdr}, now_epoch=base.timestamp()) == 300.0

    now = [100.0]
    monkeypatch.setattr(keypool_mod, "monotonic", lambda: now[0])
    pool = keypool_mod.KeyPool(["k-one", "k-two"], cooldown_s=60)
    assert pool.is_all_cooling() is False

    # Immediate cool via retry_after_s on first strike
    pool.mark_429("k-one", retry_after_s=12.0)
    assert pool.is_all_cooling() is False
    assert pool.next() == "k-two"

    # strikes_to_cool=1 also cools immediately
    pool.mark_429("k-two", strikes_to_cool=1)
    assert pool.is_all_cooling() is True

    now[0] += 13.0
    assert pool.is_all_cooling() is False
    assert pool.next() == "k-one"


@pytest.mark.asyncio
async def test_trap2_openai_compat_single_key_no_double_tap_and_passes_retry_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [500.0]
    monkeypatch.setattr(keypool_mod, "monotonic", lambda: now[0])

    provider = OpenAICompatProvider(
        api_key="test-key-single",
        api_base="https://api-inference.modelscope.cn/v1",
        default_model="Qwen/Qwen3-8B",
    )
    req = httpx.Request("POST", "https://api-inference.modelscope.cn/v1/chat/completions")
    resp = httpx.Response(429, headers={"Retry-After": "45"}, request=req)
    calls = 0

    async def always_429(**_kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        raise openai.RateLimitError("rate limited", response=resp, body=None)

    with pytest.raises(openai.RateLimitError):
        await provider._create_with_key_rotation(always_429, {})

    assert calls == 1  # No 0ms double-tap for single-key pool
    assert provider._key_pool is not None
    assert provider._key_pool.is_all_cooling() is True
    now[0] += 46.0
    assert provider._key_pool.is_all_cooling() is False


def test_trap3_policy_free_failover_ranking_and_backoff_schedule() -> None:
    assert mr_settings._validated({"strategy": "free_failover"})["strategy"] == "free_failover"
    assert mr_settings._validated({"free_failover_enabled": True})["strategy"] == "free_failover"

    t = [10.0]
    router = mr_policy.ModelRouter(clock=lambda: t[0], capacity=16)
    primary = mr_policy.ModelReference("openrouter", "nemotron:free", mr_policy.Tier.BALANCED, local=False)
    backup_cloud = mr_policy.ModelReference("modelscope", "Qwen/Qwen3-8B", mr_policy.Tier.BALANCED, local=False)
    local_ref = mr_policy.ModelReference("ollama", "qwen2.5:7b", mr_policy.Tier.LOCAL, local=True)

    # Even for Tier.LOCAL task (session_title), FREE_FAILOVER pins primary first, then cloud, then local
    plan = router.plan(
        owner="u1",
        session_id="s1",
        task="session_title",
        strategy=mr_policy.Strategy.FREE_FAILOVER,
        primary=primary,
        candidates=(local_ref, backup_cloud, primary),
    )
    assert plan.attempts == (primary, backup_cloud, local_ref)

    # 30s -> 120s -> 300s backoff schedule
    schedule = (30.0, 120.0, 300.0)
    router.transient_failure("u1", "openrouter", backoff_schedule=schedule)
    assert router.health("u1")[0]["retry_after_seconds"] == pytest.approx(30.0)
    t[0] += 31.0
    router.transient_failure("u1", "openrouter", backoff_schedule=schedule)
    assert router.health("u1")[0]["retry_after_seconds"] == pytest.approx(120.0)
    t[0] += 121.0
    router.transient_failure("u1", "openrouter", backoff_schedule=schedule)
    assert router.health("u1")[0]["retry_after_seconds"] == pytest.approx(300.0)


@pytest.mark.asyncio
async def test_trap3_run_routed_free_failover_and_midstream_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mr_runtime._router._failures.clear()
    mr_runtime._router._sticky.clear()

    @dataclass
    class _Cfg:
        profile_id: str
        model_id: str
        binding: str
        model: str
        api_key: str = "secret-should-never-leak"
        base_url: str = "https://openrouter.ai/api/v1"
        effective_url: str = "https://openrouter.ai/api/v1"
        service_name: str = "llm"
        max_tokens: int = 512
        reasoning_effort: str | None = None
        metadata: dict[str, Any] | None = None

    primary_cfg = _Cfg("p-openrouter", "m-free", "openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free")
    backup_cfg = _Cfg(
        "p-modelscope",
        "m-qwen",
        "modelscope",
        "Qwen/Qwen3-8B",
        base_url="https://api-inference.modelscope.cn/v1",
        effective_url="https://api-inference.modelscope.cn/v1",
    )

    monkeypatch.setattr(
        "deeptutor.services.onboarding.trial_quota.invoke_with_trial_quota",
        lambda cfg, invoke, raw_cfg: invoke(cfg),
    )
    monkeypatch.setattr(mr_runtime, "get_policy", lambda: {"strategy": "free_failover", "models": [], "tasks": {}})
    monkeypatch.setattr(mr_runtime, "_level", lambda: 0)
    monkeypatch.setattr("deeptutor.multi_user.context.current_account_id", lambda: "acct_p2")
    monkeypatch.setattr("deeptutor.multi_user.model_access.apply_allowed_llm_selection", lambda sel: sel)
    monkeypatch.setattr(
        "deeptutor.multi_user.model_access.allowed_llm_options",
        lambda: {
            "options": [
                {"profile_id": "p-openrouter", "model_id": "m-free", "provider": "openrouter", "model": primary_cfg.model},
                {"profile_id": "p-modelscope", "model_id": "m-qwen", "provider": "modelscope", "model": backup_cfg.model},
            ]
        },
    )
    monkeypatch.setattr(
        "deeptutor.services.model_selection.runtime.resolve_llm_config_for_selection",
        lambda sel: backup_cfg if sel["profile_id"] == "p-modelscope" else primary_cfg,
    )

    events: list[dict[str, Any]] = []
    attributions: list[dict[str, Any]] = []
    req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    resp = httpx.Response(429, headers={"Retry-After": "45"}, request=req)

    async def invoke_failover(cfg: _Cfg) -> str:
        attributions.append(mr_runtime.current_call_attribution())
        if cfg.profile_id == "p-openrouter":
            raise openai.RateLimitError("429", response=resp, body=None)
        return f"ok:{cfg.model}"

    with mr_runtime.channel_switched_scope(events.append):
        out = await mr_runtime.run_routed(primary_cfg, invoke_failover, output_started=lambda: False)

    assert out == "ok:Qwen/Qwen3-8B"
    assert len(events) == 1
    assert events[0] == {
        "type": "channel_switched",
        "from_provider": "p-openrouter",
        "to_provider": "p-modelscope",
        "to_model": "Qwen/Qwen3-8B",
        "reason": "rate_limited",
    }
    assert "secret-should-never-leak" not in str(events[0])
    assert "http" not in str(events[0])
    assert attributions[-1]["fallback_reason"] == "free_model_failover"

    # Mid-stream guard: once output_started() is True, NEVER switch channels
    mr_runtime._router._failures.clear()
    calls: list[str] = []

    async def invoke_midstream(cfg: _Cfg) -> str:
        calls.append(cfg.profile_id)
        raise openai.RateLimitError("429 midstream", response=resp, body=None)

    with pytest.raises(openai.RateLimitError):
        await mr_runtime.run_routed(primary_cfg, invoke_midstream, output_started=lambda: True)
    assert calls == ["p-openrouter"]


def test_trap4_openrouter_pkce_flow_auth_and_security(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oauth_openrouter._PKCE_STORE.clear()
    catalog_svc = ModelCatalogService(tmp_path / "model_catalog.json")
    monkeypatch.setattr(settings_common, "get_model_catalog_service", lambda: catalog_svc)
    monkeypatch.setattr(settings_common, "_require_settings_admin", lambda: None)

    admin_user = SimpleNamespace(is_admin=True, id="admin-u1", username="admin")
    learner_user = SimpleNamespace(is_admin=False, id="learner-u2", username="learner")
    current_user = {"user": admin_user}
    monkeypatch.setattr(settings_common, "get_current_user", lambda: current_user["user"])

    app = FastAPI()
    app.include_router(settings_router.router, prefix="/api/settings")
    app.include_router(settings_router.public_router, prefix="/api/settings")
    app.dependency_overrides[oauth_openrouter.require_admin] = lambda: (
        None if current_user["user"].is_admin else (_ for _ in ()).throw(
            oauth_openrouter.HTTPException(403, "Admin required")
        )
    )

    fake_key = "test-or-pkce-key-000111222"
    seen_exchanges: list[dict[str, Any]] = []

    def _mock_or_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == oauth_openrouter.OPENROUTER_KEY_EXCHANGE_URL:
            import json as _json

            body = _json.loads(request.content.decode("utf-8"))
            seen_exchanges.append(body)
            if body.get("code") == "null-key-code":
                return httpx.Response(200, json={"key": None})
            if body.get("code") == "empty-obj-code":
                return httpx.Response(200, json={})
            return httpx.Response(200, json={"key": fake_key})
        return httpx.Response(404)

    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        oauth_openrouter,
        "pinned_async_client",
        lambda **kwargs: orig_async_client(
            transport=httpx.MockTransport(_mock_or_handler),
            timeout=kwargs.get("timeout", 15.0),
        ),
    )

    with TestClient(app, client=("127.0.0.1", 50123)) as client:
        # 1. Non-admin blocked on /start
        current_user["user"] = learner_user
        assert client.post("/api/settings/oauth/openrouter/start", json={}).status_code == 403
        current_user["user"] = admin_user

        # 2. Invalid non-loopback callback_base_url rejected
        bad_start = client.post(
            "/api/settings/oauth/openrouter/start",
            json={"callback_base_url": "https://evil.example.com"},
        )
        assert bad_start.status_code == 400

        # 3. Valid /start
        start_res = client.post(
            "/api/settings/oauth/openrouter/start",
            json={"callback_base_url": "http://127.0.0.1:8001"},
        )
        assert start_res.status_code == 200
        assert start_res.headers.get("cache-control") == "no-store"
        start_data = start_res.json()
        assert "code_verifier" not in start_data
        state = start_data["state"]
        assert start_data["expires_in_seconds"] == 300
        assert "code_challenge_method=S256" in start_data["authorize_url"]
        assert start_data["callback_url"].startswith(
            "http://127.0.0.1:8001/api/settings/oauth/openrouter/callback?"
        )

        # Pending status
        st_pending = client.get(f"/api/settings/oauth/openrouter/status?state={state}")
        assert st_pending.status_code == 200
        assert st_pending.json()["status"] == "pending"

        # 4. Callback on public_router (even with AUTH_ENABLED=true / no session cookie)
        cb_res = client.get(
            f"/api/settings/oauth/openrouter/callback?state={state}&code=auth-code-123"
        )
        assert cb_res.status_code == 200
        assert cb_res.headers.get("cache-control") == "no-store"
        assert "text/html" in cb_res.headers.get("content-type", "")
        assert fake_key not in cb_res.text
        assert "auth-code-123" not in cb_res.text
        assert "https://" not in cb_res.text  # 0 external CDN
        assert "http://" not in cb_res.text

        # Verify S256 verifier matches challenge
        assert len(seen_exchanges) == 1
        verifier = seen_exchanges[0]["code_verifier"]
        expected_challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        auth_q = parse_qs(urlparse(start_data["authorize_url"]).query)
        assert auth_q["code_challenge"][0] == expected_challenge

        # Key registered in LIVE_SECRETS & persisted in catalog
        assert LIVE_SECRETS.contains(fake_key)
        loaded_cat = catalog_svc.load()
        prof = next(
            p
            for p in loaded_cat["services"]["llm"]["profiles"]
            if p["id"] == oauth_openrouter.OPENROUTER_PKCE_PROFILE_ID
        )
        assert prof["binding"] == "openrouter"
        assert prof["api_key"] == fake_key
        assert prof["models"][0]["model"] == oauth_openrouter.DEFAULT_OPENROUTER_FREE_MODEL

        # Status is now completed with 0 credentials
        st_done = client.get(f"/api/settings/oauth/openrouter/status?state={state}")
        assert st_done.status_code == 200
        assert st_done.json() == {
            "status": "completed",
            "provider_id": "openrouter",
            "model_id": oauth_openrouter.DEFAULT_OPENROUTER_FREE_MODEL,
        }
        assert fake_key not in st_done.text

        # 5. Burn-on-first-use: replaying the same state fails
        replay = client.get(
            f"/api/settings/oauth/openrouter/callback?state={state}&code=auth-code-123"
        )
        assert replay.status_code == 400

        # 6. Manual /complete fallback via pasted callback_url
        start2 = client.post(
            "/api/settings/oauth/openrouter/start",
            json={"callback_base_url": "http://127.0.0.1:8001"},
        ).json()
        comp = client.post(
            "/api/settings/oauth/openrouter/complete",
            json={
                "state": "",
                "callback_url": f"http://127.0.0.1:8001/api/settings/oauth/openrouter/callback?state={start2['state']}&code=manual-code-9",
            },
        )
        assert comp.status_code == 200
        assert comp.headers.get("cache-control") == "no-store"
        assert comp.json() == {
            "ok": True,
            "provider_id": "openrouter",
            "model_id": oauth_openrouter.DEFAULT_OPENROUTER_FREE_MODEL,
        }

        # 6b. Null / missing key in HTTP 200 exchange payload is rejected cleanly (never "None")
        for bad_code in ("null-key-code", "empty-obj-code"):
            start_bad = client.post(
                "/api/settings/oauth/openrouter/start",
                json={"callback_base_url": "http://127.0.0.1:8001"},
            ).json()
            bad_cb = client.get(
                f"/api/settings/oauth/openrouter/callback?state={start_bad['state']}&code={bad_code}"
            )
            assert bad_cb.status_code == 400
            st_err = client.get(
                f"/api/settings/oauth/openrouter/status?state={start_bad['state']}"
            )
            assert st_err.status_code == 200
            assert st_err.json() == {
                "status": "error",
                "error_code": "token_exchange_failed",
            }
        assert not LIVE_SECRETS.contains("None")

    # 7. Non-loopback callback rejected with 403
    with TestClient(app, client=("192.0.2.9", 50123)) as remote_client:
        denied = remote_client.get(
            "/api/settings/oauth/openrouter/callback?state=abc&code=def"
        )
        assert denied.status_code == 403


def test_trap5_jan_lightweight_probe_and_silent_local_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with probe_mod._silent_discovery_lock:
        probe_mod._silent_discovery_cache = None
        probe_mod._silent_discovery_at = 0.0

    seen_paths: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen_paths.append(url)
        if ":11434/api/tags" in url:
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:7b"}]})
        if ":1337/v1/models" in url:
            return httpx.Response(200, json={"data": [{"id": "jan-qwen3-8b"}]})
        if ":8080/v1/models" in url:
            return httpx.Response(200, json={"data": [{"id": "llava-v1.6"}]})
        return httpx.Response(404)

    orig_client = httpx.AsyncClient
    monkeypatch.setattr(
        probe_mod.httpx,
        "AsyncClient",
        lambda **kwargs: orig_client(
            transport=httpx.MockTransport(_handler),
            timeout=kwargs.get("timeout", 0.25),
        ),
    )

    # 1. lightweight=True skips /api/show on Ollama and skips /chat/completions on llama.cpp
    probe_res = asyncio.run(probe_mod.probe_local_runtimes(lightweight=True))
    assert any(rt["id"] == "jan" and rt["reachable"] for rt in probe_res["runtimes"])
    assert not any("/api/show" in p for p in seen_paths)
    assert not any("/chat/completions" in p for p in seen_paths)

    # 2. Cold cache check is non-blocking and reports probed=False
    assert probe_mod.get_cached_silent_discovery()["probed"] is False

    # 3. Silent discovery probes Ollama + LM Studio + Jan and populates 60s cache
    snap = asyncio.run(probe_mod.run_silent_local_discovery())
    SilentLocalDiscoveryResponse.model_validate(snap)
    assert snap["probed"] is True
    assert snap["cached"] is False
    assert snap["detected_any"] is True
    assert {rt["id"] for rt in snap["runtimes"]} == {"ollama", "lmstudio", "jan"}

    cached = probe_mod.get_cached_silent_discovery()
    assert cached["probed"] is True
    assert cached["cached"] is True

    # 4. API endpoints preserve ProbeLocalModelRuntimesResponse contract & expose silent-discovery
    monkeypatch.setattr(
        settings_common,
        "get_current_user",
        lambda: SimpleNamespace(is_admin=True, id="admin-u1", username="admin"),
    )
    monkeypatch.setattr(settings_common, "_require_settings_admin", lambda: None)

    app = FastAPI()
    app.include_router(diagnostics.router, prefix="/api/settings")
    app.dependency_overrides[diagnostics.require_admin] = lambda: None

    with TestClient(app, client=("127.0.0.1", 50123)) as client:
        r_probe = client.get("/api/settings/local-runtimes/probe?lightweight=true")
        assert r_probe.status_code == 200
        parsed_probe = ProbeLocalModelRuntimesResponse.model_validate(r_probe.json())
        assert {rt.id for rt in parsed_probe.runtimes} == {"ollama", "lmstudio"}
        assert parsed_probe.extra_runtimes is not None
        assert parsed_probe.extra_runtimes[0].id == "jan"

        r_silent = client.get("/api/settings/local-runtimes/silent-discovery")
        assert r_silent.status_code == 200
        parsed_silent = SilentLocalDiscoveryResponse.model_validate(r_silent.json())
        assert parsed_silent.cached is True
        assert parsed_silent.detected_any is True
