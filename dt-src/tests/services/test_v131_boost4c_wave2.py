"""Comprehensive tests for Lucern v1.3.1 Boost #4C (DeepTutor Wave 2 Stability & Performance)."""

from __future__ import annotations

import asyncio
from contextlib import closing
import io
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tracemalloc
from types import SimpleNamespace
from typing import Any
import wave

from aiohttp import web
from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api.routers import settings as settings_router
from deeptutor.api.routers.settings_domains import common as settings_common
from deeptutor.services.config.model_catalog import ModelCatalogService
from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config
from deeptutor.services.config.runtime_settings import RuntimeSettingsService
from deeptutor.services.llm import client as llm_client_mod
from deeptutor.services.llm import cloud_provider
from deeptutor.services.llm import config as llm_config_mod
from deeptutor.services.llm import factory as llm_factory
from deeptutor.services.llm.config import (
    LLMConfig,
    preserve_failover_reasoning_effort,
    requires_medium_reasoning_floor,
)
from deeptutor.services.llm.exceptions import (
    LLMAPIError,
    LLMAuthenticationError,
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from deeptutor.services.llm.provider_core.base import LLMResponse
from deeptutor.services.model_router import runtime as mr_runtime
from deeptutor.services.net import ssrf_guard
from deeptutor.services.voice.adapters.dashscope import DashScopeSTTAdapter
from deeptutor.services.voice.audio import _distinct_transcode_paths, normalize_wav, pcm_to_wav
from deeptutor.utils import net_guard, pinned_http
from deeptutor.utils.secrets_vault import get_vault


@pytest.fixture(autouse=True)
def _reset_boost4c_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "workspace"
    data_dir = home / "data"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_dir))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault" / "kek.json"))
    vault = get_vault()
    vault.add_passphrase_slot("boost4c-test-passphrase")
    llm_factory.reset_failover_state()
    llm_config_mod.clear_llm_config_cache()
    llm_client_mod.reset_llm_client()
    mr_runtime._router._failures.clear()
    mr_runtime._router._sticky.clear()


# ===========================================================================
# Deliverable 1: Ordered Multi-Provider Failover + Cooldown Failback
# ===========================================================================


def test_model_catalog_persists_ordered_fallback_chain_and_resolves_configs(
    tmp_path: Path,
) -> None:
    svc = ModelCatalogService(tmp_path / "model_catalog.json")
    catalog = {
        "version": 1,
        "connections": [],
        "services": {
            "llm": {
                "active_profile_id": "p-primary",
                "active_model_id": "m-primary",
                "fallback_chain": [
                    {"profile_id": "p-primary", "model_id": "m-primary"},  # excluded as self
                    {"profile_id": "p-backup-2", "model_id": "m-b2"},
                    {"profile_id": "p-backup-2", "model_id": "m-b2"},  # deduplicated
                    {"profile_id": "", "model_id": "invalid"},  # dropped
                ],
                "profiles": [
                    {
                        "id": "p-primary",
                        "name": "Primary",
                        "binding": "openai",
                        "base_url": "http://127.0.0.1:19101/v1",
                        "api_key": "sk-primary-test-key",
                        "models": [
                            {
                                "id": "m-primary",
                                "name": "Primary Model",
                                "model": "gpt-5",
                                "reasoning_effort": "high",
                                "fallback_models": [
                                    {"profile_id": "p-backup-1", "model_id": "m-b1"},
                                ],
                            }
                        ],
                    },
                    {
                        "id": "p-backup-1",
                        "name": "Backup 1",
                        "binding": "deepseek",
                        "base_url": "http://127.0.0.1:19102/v1",
                        "api_key": "sk-b1-test-key",
                        "models": [
                            {
                                "id": "m-b1",
                                "name": "DeepSeek Backup",
                                "model": "deepseek-v4.1-flash",
                                "reasoning_effort": "low",
                            }
                        ],
                    },
                    {
                        "id": "p-backup-2",
                        "name": "Backup 2",
                        "binding": "custom",
                        "base_url": "http://127.0.0.1:19103/v1",
                        "api_key": "sk-b2-test-key",
                        "models": [
                            {
                                "id": "m-b2",
                                "name": "Backup 2 Model",
                                "model": "qwen3-max",
                            }
                        ],
                    },
                ],
            }
        },
    }
    saved = svc.save(catalog)
    reloaded = svc.load()

    # Invalid/duplicate fallback entries normalized cleanly
    assert saved["services"]["llm"]["fallback_chain"] == [
        {"profile_id": "p-primary", "model_id": "m-primary"},
        {"profile_id": "p-backup-2", "model_id": "m-b2"},
    ]
    assert reloaded["services"]["llm"]["profiles"][0]["models"][0]["fallback_models"] == [
        {"profile_id": "p-backup-1", "model_id": "m-b1"}
    ]

    resolved = resolve_llm_runtime_config(reloaded, service=svc)
    assert resolved.model == "gpt-5"
    assert [fb.model for fb in resolved.fallback_configs] == [
        "deepseek-v4.1-flash",
        "qwen3-max",
    ]
    assert [fb.profile_id for fb in resolved.fallback_configs] == [
        "p-backup-1",
        "p-backup-2",
    ]


def test_reasoning_effort_failover_red_line_never_downgrades_and_enforces_medium_floor() -> None:
    # 1. Forced-thinking / mandatory-reasoning models enforce >= medium even if primary is unset/low.
    for forced_model in (
        "glm-5.3",
        "glm-5.4",
        "gemini-4-pro",
        "deepseek-ai/DeepSeek-V4.1-Flash",
        "deepseek-reasoner",
        "o3-mini",
        "qwq-32b",
    ):
        assert requires_medium_reasoning_floor(forced_model) is True
        cand_none = LLMConfig(model=forced_model, api_key="sk", base_url="http://127.0.0.1:1/v1")
        assert preserve_failover_reasoning_effort(None, cand_none).reasoning_effort == "medium"
        cand_low = LLMConfig(
            model=forced_model,
            api_key="sk",
            base_url="http://127.0.0.1:1/v1",
            reasoning_effort="low",
        )
        assert preserve_failover_reasoning_effort("low", cand_low).reasoning_effort == "medium"
        assert preserve_failover_reasoning_effort("high", cand_low).reasoning_effort == "high"

    # 2. General models NEVER drop below primary's requested reasoning_effort on failover.
    cand_general = LLMConfig(
        model="gpt-4o",
        api_key="sk",
        base_url="http://127.0.0.1:1/v1",
        reasoning_effort="low",
    )
    assert preserve_failover_reasoning_effort("high", cand_general).reasoning_effort == "high"
    assert preserve_failover_reasoning_effort("medium", cand_general).reasoning_effort == "medium"

    # Candidate already higher than primary is preserved (never lowered either).
    cand_high = LLMConfig(
        model="gpt-4o",
        api_key="sk",
        base_url="http://127.0.0.1:1/v1",
        reasoning_effort="high",
    )
    assert preserve_failover_reasoning_effort("medium", cand_high).reasoning_effort == "high"


@pytest.mark.asyncio
async def test_failover_filters_response_format_cooldowns_and_fails_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [100.0]
    probe_calls: list[str] = []

    async def fake_probe(cfg: LLMConfig) -> tuple[bool, str]:
        probe_calls.append(cfg.model)
        return True, "ok"

    coord = llm_factory.ProviderFailoverCoordinator(
        clock=lambda: now[0],
        backoff_schedule=(10.0, 30.0),
        health_probe=fake_probe,
    )
    assert coord.probe_before_failback is True
    monkeypatch.setattr(llm_factory, "_FAILOVER_COORDINATOR", coord)

    calls: list[dict[str, Any]] = []
    primary_should_fail = {"mode": "429"}

    class _FakeProvider:
        def __init__(self, cfg: LLMConfig) -> None:
            self.cfg = cfg

        async def chat_with_retry(self, **kwargs: Any) -> LLMResponse:
            calls.append(
                {
                    "model": self.cfg.model,
                    "binding": self.cfg.binding,
                    "reasoning_effort": kwargs.get("reasoning_effort"),
                    "has_response_format": "response_format" in kwargs,
                    "retry_delays": kwargs.get("retry_delays"),
                }
            )
            if self.cfg.model == "primary-gpt" and primary_should_fail["mode"] == "429":
                raise LLMRateLimitError("rate limited", retry_after=10.0, provider="openai")
            return LLMResponse(content=f"from:{self.cfg.model}", finish_reason="stop")

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr(llm_factory, "build_isolated_provider", lambda cfg: _FakeProvider(cfg))

    backup_deepseek = LLMConfig(
        model="deepseek-reasoner",
        api_key="sk-ds",
        base_url="https://api.deepseek.com/v1",
        binding="deepseek",
        provider_name="deepseek",
        reasoning_effort="low",  # Must be lifted to primary's "high" (>= medium)!
    )
    primary_cfg = LLMConfig(
        model="primary-gpt",
        api_key="sk-prim",
        base_url="https://api.openai.com/v1",
        binding="openai",
        provider_name="openai",
        reasoning_effort="high",
        fallback_configs=(backup_deepseek,),
    )

    # 1. Primary 429 -> seamlessly switches to deepseek-reasoner, strips response_format, preserves reasoning_effort="high"
    out1 = await llm_factory.complete_with_config(
        primary_cfg,
        "Solve x^2=4",
        response_format={"type": "json_object"},
    )
    assert out1 == "from:deepseek-reasoner"
    assert len(calls) == 2
    assert calls[0]["model"] == "primary-gpt"
    assert calls[0]["has_response_format"] is True
    assert calls[0]["retry_delays"] == ()  # Fail-fast when backup exists
    assert calls[1]["model"] == "deepseek-reasoner"
    assert calls[1]["has_response_format"] is False  # Filtered per capability!
    assert calls[1]["reasoning_effort"] == "high"  # Never downgraded!

    # 2. During cooldown window (now=105 < 110), primary is skipped completely -> direct to backup
    now[0] = 105.0
    out2 = await llm_factory.complete_with_config(
        primary_cfg,
        "Second call",
        response_format={"type": "json_object"},
    )
    assert out2 == "from:deepseek-reasoner"
    assert len(calls) == 3
    assert calls[2]["model"] == "deepseek-reasoner"
    assert calls[2]["reasoning_effort"] == "high"

    # 3. Cooldown expires (now=111 >= 110) and primary recovers -> automatic failback to primary!
    primary_should_fail["mode"] = "ok"
    now[0] = 111.0
    out3 = await llm_factory.complete_with_config(
        primary_cfg,
        "Third call after cooldown",
        response_format={"type": "json_object"},
    )
    assert out3 == "from:primary-gpt"
    assert len(calls) == 4
    assert calls[3]["model"] == "primary-gpt"
    assert calls[3]["has_response_format"] is True
    assert probe_calls == ["primary-gpt"]
    assert coord.snapshot() == {}


@pytest.mark.asyncio
async def test_failover_same_gateway_multi_model_thundering_herd_backoff_and_anthropic_format() -> None:
    from deeptutor.services.llm import capabilities
    from deeptutor.services.llm.provider_core.anthropic_provider import AnthropicProvider

    now = [100.0]
    probe_count = [0]

    async def healthy_probe(_cfg: LLMConfig) -> tuple[bool, str]:
        probe_count[0] += 1
        return True, "ok"

    coord = llm_factory.ProviderFailoverCoordinator(
        clock=lambda: now[0],
        backoff_schedule=(10.0, 30.0, 60.0),
        health_probe=healthy_probe,
    )

    # 1. Same-profile / same-gateway multi-model failover must NOT skip backup model!
    backup_same_gw = LLMConfig(
        model="backup-m",
        profile_id="openrouter",
        model_id="m2",
        api_key="sk-or",
        base_url="http://127.0.0.1:18899/v1",
        binding="custom",
        provider_name="custom",
    )
    primary_same_gw = LLMConfig(
        model="primary-m",
        profile_id="openrouter",
        model_id="m1",
        api_key="sk-or",
        base_url="http://127.0.0.1:18899/v1",
        binding="custom",
        provider_name="custom",
        reasoning_effort="high",
        fallback_configs=(backup_same_gw,),
    )
    seen_models: list[str] = []

    async def fail_primary_429(cand: LLMConfig, _is_last: bool) -> str:
        seen_models.append(cand.model)
        if cand.model == "primary-m":
            raise LLMRateLimitError("429 on primary-m")
        return f"ok:{cand.model}"

    assert await llm_factory._run_with_ordered_failover(
        primary_same_gw, fail_primary_429, coordinator=coord
    ) == "ok:backup-m"
    assert seen_models == ["primary-m", "backup-m"]

    # 2. When /models probe returns 200 OK but /chat still 429s, exponential backoff escalates (10s -> 30s)!
    now[0] = 115.0
    assert await llm_factory._run_with_ordered_failover(
        primary_same_gw, fail_primary_429, coordinator=coord
    ) == "ok:backup-m"
    assert probe_count[0] == 1
    pkey = coord.provider_key(primary_same_gw)
    snap = coord.snapshot()
    assert snap[pkey]["consecutive_failures"] == 2
    assert snap[pkey]["remaining_cooldown_seconds"] == pytest.approx(30.0)

    # 3. No probe_in_flight leak when two expired candidates exist and primary succeeds
    coord.reset()
    b2 = LLMConfig(model="b2", api_key="k", base_url="http://127.0.0.1:22/v1", binding="custom", provider_name="custom")
    p2 = LLMConfig(model="p2", api_key="k", base_url="http://127.0.0.1:21/v1", binding="custom", provider_name="custom", fallback_configs=(b2,))
    coord.record_failure(p2, reason="429")
    coord.record_failure(b2, reason="429")
    now[0] += 20.0
    assert await llm_factory._run_with_ordered_failover(
        p2, lambda cand, _last: asyncio.sleep(0, result=f"ok:{cand.model}"), coordinator=coord
    ) == "ok:p2"
    b2_snap = coord.snapshot()[coord.provider_key(b2)]
    assert b2_snap["probe_in_flight"] is False

    # 4. Concurrent half-open thundering herd: ONLY 1 request probes primary; peers immediately route to backup
    coord.reset()
    coord.record_failure(p2, reason="502")
    now[0] += 20.0
    gate = asyncio.Event()
    primary_hits = [0]
    backup_hits = [0]

    async def slow_primary_probe(cand: LLMConfig, _last: bool) -> str:
        if cand.model == "p2":
            primary_hits[0] += 1
            await gate.wait()
            return "primary-recovered"
        backup_hits[0] += 1
        return "backup-fast"

    async def release_gate() -> None:
        await asyncio.sleep(0.03)
        gate.set()

    results = await asyncio.gather(
        llm_factory._run_with_ordered_failover(p2, slow_primary_probe, coordinator=coord),
        llm_factory._run_with_ordered_failover(p2, slow_primary_probe, coordinator=coord),
        llm_factory._run_with_ordered_failover(p2, slow_primary_probe, coordinator=coord),
        release_gate(),
    )
    assert primary_hits[0] == 1
    assert backup_hits[0] == 2
    assert results[:3].count("primary-recovered") == 1
    assert results[:3].count("backup-fast") == 2

    # 5. Probe crash must release probe_in_flight (zero deadlock)
    async def crash_probe(_cfg: LLMConfig) -> tuple[bool, str]:
        raise RuntimeError("probe boom")

    coord_crash = llm_factory.ProviderFailoverCoordinator(
        clock=lambda: now[0], backoff_schedule=(10.0,), health_probe=crash_probe
    )
    coord_crash.record_failure(p2, reason="502")
    now[0] += 20.0
    with pytest.raises(RuntimeError, match="probe boom"):
        await llm_factory._run_with_ordered_failover(p2, slow_primary_probe, coordinator=coord_crash)
    assert coord_crash.snapshot()[coord_crash.provider_key(p2)]["probe_in_flight"] is False

    # 6. Mid-stream error LLMResponse must NOT close circuit breaker as success
    coord.reset()
    coord.record_failure(p2, reason="502")
    now[0] += 20.0
    mid_res = await llm_factory._run_with_ordered_failover(
        p2,
        lambda _c, _l: asyncio.sleep(
            0,
            result=LLMResponse(
                content="Error: mid-stream drop",
                finish_reason="error",
                provider_specific_fields={"stream_opened": True, "retryable": False},
            ),
        ),
        coordinator=coord,
        output_started=lambda: True,
    )
    assert mid_res.finish_reason == "error"
    p2_snap = coord.snapshot().get(coord.provider_key(p2))
    assert p2_snap is not None and p2_snap["probe_in_flight"] is False

    # 7. Cross-format OpenAI -> Anthropic failover preserves reasoning_effort and strips response_format
    anth_backup = LLMConfig(
        model="claude-sonnet-4-20250514",
        api_key="sk-ant-test",
        base_url="https://api.anthropic.com",
        binding="anthropic",
        provider_name="anthropic",
        api_format="anthropic_messages",
        reasoning_effort="low",
    )
    lifted = preserve_failover_reasoning_effort("high", anth_backup)
    assert lifted.reasoning_effort == "high"
    sanitized_anth = llm_factory._sanitize_call_kwargs(
        binding="anthropic",
        model=anth_backup.model,
        kwargs={"response_format": {"type": "json_object"}},
        base_url=anth_backup.base_url,
    )
    assert "response_format" not in sanitized_anth
    anth_prov = AnthropicProvider(api_key="sk-ant-test", api_base="https://api.anthropic.com")
    anth_kw = anth_prov._build_kwargs(
        [{"role": "user", "content": "Solve"}],
        None,
        lifted.model,
        4096,
        0.7,
        lifted.reasoning_effort,
        None,
    )
    assert anth_kw.get("thinking", {}).get("type") in {"enabled", "adaptive"}

    # 8. Runtime-disabled response_format overrides explicit capabilities.json_output=True
    capabilities.disable_response_format_at_runtime(
        "custom", "rt-disabled-model", mode="json_schema", base_url="http://127.0.0.1:18899/v1"
    )
    sanitized_rt = llm_factory._sanitize_call_kwargs(
        binding="custom",
        model="rt-disabled-model",
        kwargs={"response_format": {"type": "json_schema", "json_schema": {"name": "s"}}},
        base_url="http://127.0.0.1:18899/v1",
        capabilities={"json_output": True},
    )
    assert "response_format" not in sanitized_rt

    # 9. Primary reasoning_effort="auto" must not downgrade candidate to "low"
    cand_low = LLMConfig(model="gpt-4o", api_key="k", base_url="http://127.0.0.1:1/v1", reasoning_effort="low")
    assert preserve_failover_reasoning_effort("auto", cand_low).reasoning_effort == "auto"


@pytest.mark.asyncio
async def test_stream_failover_pre_first_token_and_midstream_no_switch_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [200.0]
    coord = llm_factory.ProviderFailoverCoordinator(clock=lambda: now[0], backoff_schedule=(15.0,))
    monkeypatch.setattr(llm_factory, "_FAILOVER_COORDINATOR", coord)

    mode = {"primary": "pre_502"}
    stream_calls: list[tuple[str, str | None]] = []

    class _FakeStreamProvider:
        def __init__(self, cfg: LLMConfig) -> None:
            self.cfg = cfg

        async def chat_stream_with_retry(
            self,
            *,
            on_content_delta=None,
            reasoning_effort=None,
            **_kwargs: Any,
        ) -> LLMResponse:
            stream_calls.append((self.cfg.model, reasoning_effort))
            if self.cfg.model == "primary-stream":
                if mode["primary"] == "pre_502":
                    raise LLMAPIError("Bad Gateway", status_code=502, provider="openai")
                if mode["primary"] == "mid_502":
                    if on_content_delta:
                        await on_content_delta("First token emitted ")
                    raise LLMAPIError("Mid-stream 502", status_code=502, provider="openai")
            if on_content_delta:
                await on_content_delta("Backup full answer")
            return LLMResponse(content="Backup full answer", finish_reason="stop")

    monkeypatch.setattr(llm_factory, "get_runtime_provider", lambda cfg: _FakeStreamProvider(cfg))

    backup = LLMConfig(
        model="deepseek-v4.1-flash",
        api_key="sk-b",
        base_url="http://127.0.0.1:18899/v1",
        binding="custom",
        provider_name="custom",
        reasoning_effort=None,
    )

    # 1. Pre-first-token 502 -> seamlessly fails over to backup with reasoning_effort >= medium
    chunks: list[str] = []
    async for ch in llm_factory.stream(
        "Hello",
        model="primary-stream",
        api_key="sk-p",
        base_url="http://127.0.0.1:19901/v1",
        binding="openai",
        reasoning_effort="medium",
        fallback_configs=(backup,),
        stream_coalesce_seconds=0,
    ):
        chunks.append(ch)
    assert "".join(chunks) == "Backup full answer"
    assert stream_calls == [
        ("primary-stream", "medium"),
        ("deepseek-v4.1-flash", "medium"),
    ]

    # 2. Post-first-token 502 -> MUST NOT switch mid-stream!
    coord.reset()
    stream_calls.clear()
    mode["primary"] = "mid_502"
    partial_chunks: list[str] = []
    with pytest.raises(LLMError) as exc_info:
        async for ch in llm_factory.stream(
            "Hello",
            model="primary-stream",
            api_key="sk-p",
            base_url="http://127.0.0.1:19901/v1",
            binding="openai",
            reasoning_effort="medium",
            fallback_configs=(backup,),
            stream_coalesce_seconds=0,
        ):
            partial_chunks.append(ch)
    assert "".join(partial_chunks) == "First token emitted "
    assert getattr(exc_info.value, "partial_response", False) is True
    assert stream_calls == [("primary-stream", "medium")]  # Backup NEVER called!

    # 3. Non-transient 401 auth error must NOT trigger failover
    coord.reset()
    stream_calls.clear()

    class _AuthFailProvider:
        def __init__(self, cfg: LLMConfig) -> None:
            self.cfg = cfg

        async def chat_with_retry(self, **_kwargs: Any) -> LLMResponse:
            stream_calls.append((self.cfg.model, None))
            raise LLMAuthenticationError("Invalid API key", provider="openai")

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr(llm_factory, "build_isolated_provider", lambda cfg: _AuthFailProvider(cfg))
    primary_cfg = LLMConfig(
        model="primary-stream",
        api_key="sk-bad",
        base_url="http://127.0.0.1:19901/v1",
        binding="openai",
        provider_name="openai",
        fallback_configs=(backup,),
    )
    with pytest.raises(LLMAuthenticationError):
        await llm_factory.complete_with_config(primary_cfg, "Hi")
    assert stream_calls == [("primary-stream", None)]


@pytest.mark.asyncio
async def test_real_http_gateway_full_chain_429_502_failover_probe_and_failback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real HTTP end-to-end failover stress test using live aiohttp servers (zero mocked providers)."""
    primary_state = {"mode": "429", "models_status": 503, "chat_hits": 0, "probe_hits": 0}
    backup_seen: list[dict[str, Any]] = []

    async def primary_models(_request: web.Request) -> web.Response:
        primary_state["probe_hits"] += 1
        if primary_state["models_status"] != 200:
            return web.json_response({"error": "unavailable"}, status=primary_state["models_status"])
        return web.json_response({"data": [{"id": "primary-model"}]})

    async def primary_chat(request: web.Request) -> web.StreamResponse:
        primary_state["chat_hits"] += 1
        body = await request.json()
        mode = primary_state["mode"]
        if mode == "429":
            return web.json_response(
                {"error": {"message": "rate limited", "type": "rate_limit_error"}},
                status=429,
                headers={"Retry-After": "1"},
            )
        if mode == "502":
            return web.json_response({"error": {"message": "bad gateway"}}, status=502)
        if mode == "midstream_drop" and body.get("stream"):
            resp = web.StreamResponse(
                status=200,
                headers={"Content-Type": "text/event-stream"},
            )
            await resp.prepare(request)
            first = {
                "id": "cmpl-mid",
                "object": "chat.completion.chunk",
                "model": "primary-model",
                "choices": [{"index": 0, "delta": {"content": "MIDSTREAM_START "}, "finish_reason": None}],
            }
            await resp.write(f"data: {json.dumps(first)}\n\n".encode("utf-8"))
            # Force abrupt truncation without terminal [DONE] or finish_reason
            await resp.write_eof()
            return resp
        if body.get("stream"):
            resp = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream"})
            await resp.prepare(request)
            chunk = {
                "id": "cmpl-p-ok",
                "object": "chat.completion.chunk",
                "model": "primary-model",
                "choices": [{"index": 0, "delta": {"content": "PRIMARY_RECOVERED"}, "finish_reason": "stop"}],
            }
            await resp.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
            await resp.write(b"data: [DONE]\n\n")
            await resp.write_eof()
            return resp
        return web.json_response(
            {
                "id": "cmpl-p",
                "object": "chat.completion",
                "model": "primary-model",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "PRIMARY_OK"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            }
        )

    async def backup_chat(request: web.Request) -> web.StreamResponse:
        body = await request.json()
        backup_seen.append(body)
        if body.get("stream"):
            resp = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream"})
            await resp.prepare(request)
            chunk = {
                "id": "cmpl-b-stream",
                "object": "chat.completion.chunk",
                "model": body.get("model", "backup-model"),
                "choices": [{"index": 0, "delta": {"content": "BACKUP_STREAM_OK"}, "finish_reason": "stop"}],
            }
            await resp.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
            await resp.write(b"data: [DONE]\n\n")
            await resp.write_eof()
            return resp
        return web.json_response(
            {
                "id": "cmpl-b",
                "object": "chat.completion",
                "model": body.get("model", "backup-model"),
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "BACKUP_OK"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            }
        )

    app_primary = web.Application()
    app_primary.router.add_get("/v1/models", primary_models)
    app_primary.router.add_post("/v1/chat/completions", primary_chat)

    app_backup = web.Application()
    app_backup.router.add_post("/v1/chat/completions", backup_chat)

    runner_p = web.AppRunner(app_primary)
    runner_b = web.AppRunner(app_backup)
    await runner_p.setup()
    await runner_b.setup()
    site_p = web.TCPSite(runner_p, "127.0.0.1", 0)
    site_b = web.TCPSite(runner_b, "127.0.0.1", 0)
    await site_p.start()
    await site_b.start()
    port_p = site_p._server.sockets[0].getsockname()[1]
    port_b = site_b._server.sockets[0].getsockname()[1]

    try:
        clock = [500.0]
        coord = llm_factory.ProviderFailoverCoordinator(
            clock=lambda: clock[0],
            backoff_schedule=(2.0, 5.0),
            probe_before_failback=True,
        )
        monkeypatch.setattr(llm_factory, "_FAILOVER_COORDINATOR", coord)

        backup_cfg = LLMConfig(
            model="deepseek-ai/DeepSeek-V4.1-Flash",
            api_key="sk-backup-local",
            base_url=f"http://127.0.0.1:{port_b}/v1",
            binding="custom",
            provider_name="custom",
            reasoning_effort="low",  # Must be lifted to >= primary ("high")!
        )
        primary_cfg = LLMConfig(
            model="primary-model",
            api_key="sk-primary-local",
            base_url=f"http://127.0.0.1:{port_p}/v1",
            binding="custom",
            provider_name="custom",
            reasoning_effort="high",
            fallback_configs=(backup_cfg,),
        )

        # 1. Real HTTP 429 on primary -> automatic failover to backup over real HTTP
        client = llm_client_mod.LLMClient(primary_cfg)
        res1 = await client.complete("Ping 1")
        assert res1 == "BACKUP_OK"
        assert primary_state["chat_hits"] == 1
        assert len(backup_seen) == 1
        # Verify reasoning_effort was NEVER downgraded on the wire!
        assert backup_seen[0].get("reasoning_effort") == "high"

        # 2. During cooldown, primary is NOT hit at all
        res2 = await llm_factory.complete_with_config(primary_cfg, "Ping 2")
        assert res2 == "BACKUP_OK"
        assert primary_state["chat_hits"] == 1
        assert len(backup_seen) == 2

        # 3. Cooldown expires, active health probe hits /v1/models -> still 503 -> stays on backup!
        clock[0] += 3.0
        res3 = await llm_factory.complete_with_config(primary_cfg, "Ping 3")
        assert res3 == "BACKUP_OK"
        assert primary_state["probe_hits"] == 1
        assert primary_state["chat_hits"] == 1

        # 4. Primary recovers (models=200, chat=200) and cooldown expires -> probe succeeds & auto-failback!
        primary_state["models_status"] = 200
        primary_state["mode"] = "ok"
        clock[0] += 10.0
        ok_probe, probe_reason = await cloud_provider.probe_provider_health(primary_cfg)
        assert ok_probe is True
        assert probe_reason == "ok"

        res4 = await llm_factory.complete_with_config(primary_cfg, "Ping 4")
        assert res4 == "PRIMARY_OK"
        assert primary_state["chat_hits"] == 2

        # 5. Real HTTP 502 on streaming -> seamless failover to backup stream
        primary_state["mode"] = "502"
        streamed: list[str] = []
        async for ch in llm_factory.stream(
            "Stream test",
            model=primary_cfg.model,
            api_key=primary_cfg.api_key,
            base_url=primary_cfg.base_url,
            binding=primary_cfg.binding,
            reasoning_effort="high",
            fallback_configs=(backup_cfg,),
            stream_coalesce_seconds=0,
        ):
            streamed.append(ch)
        assert "".join(streamed) == "BACKUP_STREAM_OK"
        assert backup_seen[-1].get("reasoning_effort") == "high"

        # 6. Post-first-token mid-stream drop -> NEVER switch to backup!
        coord.reset()
        primary_state["mode"] = "midstream_drop"
        before_backup_count = len(backup_seen)
        mid_chunks: list[str] = []
        with pytest.raises(LLMError) as mid_exc:
            async for ch in llm_factory.stream(
                "Midstream drop test",
                model=primary_cfg.model,
                api_key=primary_cfg.api_key,
                base_url=primary_cfg.base_url,
                binding=primary_cfg.binding,
                reasoning_effort="high",
                fallback_configs=(backup_cfg,),
                stream_coalesce_seconds=0,
            ):
                mid_chunks.append(ch)
        assert "".join(mid_chunks) == "MIDSTREAM_START "
        assert getattr(mid_exc.value, "partial_response", False) is True
        assert len(backup_seen) == before_backup_count
    finally:
        await runner_p.cleanup()
        await runner_b.cleanup()


@pytest.mark.asyncio
async def test_agentic_client_ordered_failover_429_502_response_format_reasoning_cooldown_and_failback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import openai

    from deeptutor.runtime.agentic import client as agentic_client
    from deeptutor.runtime.agentic.client import LLMClientConfig, build_openai_client

    now = [1000.0]
    probe_state = {"healthy": False, "calls": []}

    async def fake_probe(cfg: Any) -> tuple[bool, str]:
        probe_state["calls"].append(cfg.model)
        return (True, "ok") if probe_state["healthy"] else (False, "http_503")

    coord = llm_factory.ProviderFailoverCoordinator(
        clock=lambda: now[0],
        backoff_schedule=(10.0, 30.0),
        probe_before_failback=True,
        health_probe=fake_probe,
    )
    monkeypatch.setattr(llm_factory, "_FAILOVER_COORDINATOR", coord)

    # Verify provider_key matches identically between LLMConfig and LLMClientConfig (shared cooldown)
    llm_cfg = LLMConfig(
        model="gpt-5",
        api_key="sk-p",
        base_url="http://127.0.0.1:19401/v1",
        binding="custom",
        provider_name="custom",
    )
    client_cfg = LLMClientConfig.from_config(llm_cfg)
    assert coord.provider_key(llm_cfg) == coord.provider_key(client_cfg)

    seen_calls: list[dict[str, Any]] = []
    primary_behavior = {"mode": "429"}

    def _chunk(content: str | None = None, finish_reason: str | None = None) -> Any:
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(content=content, tool_calls=None),
                    finish_reason=finish_reason,
                    provider_specific_fields=None,
                )
            ],
            usage=None,
            reported_model=None,
        )

    class _FakeAgenticSDKClient:
        def __init__(self, cfg: LLMClientConfig) -> None:
            self.cfg = cfg
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        async def _create(self, **kwargs: Any) -> Any:
            seen_calls.append(
                {
                    "model": kwargs.get("model"),
                    "binding": self.cfg.binding,
                    "stream": bool(kwargs.get("stream")),
                    "has_response_format": "response_format" in kwargs,
                    "reasoning_effort": kwargs.get("reasoning_effort"),
                    "extra_body": kwargs.get("extra_body"),
                }
            )
            if self.cfg.model == "gpt-5":
                mode = primary_behavior["mode"]
                req = httpx.Request("POST", f"{self.cfg.base_url}/chat/completions")
                if mode == "429":
                    resp = httpx.Response(429, headers={"Retry-After": "10"}, request=req)
                    raise openai.RateLimitError("rate limited", response=resp, body=None)
                if mode == "timeout":
                    raise openai.APITimeoutError(request=req)
                if mode == "deferred_502_stream":
                    async def _deferred_502():
                        # Empty role-only delta before first token, then 502!
                        yield _chunk(content="")
                        resp = httpx.Response(502, request=req)
                        raise openai.InternalServerError("bad gateway", response=resp, body=None)

                    return _deferred_502()
                if mode == "midstream_502":
                    async def _midstream_502():
                        yield _chunk(content="FIRST_TOKEN ")
                        resp = httpx.Response(502, request=req)
                        raise openai.InternalServerError("midstream 502", response=resp, body=None)

                    return _midstream_502()
                if kwargs.get("stream"):
                    async def _primary_stream():
                        yield _chunk(content="PRIMARY_STREAM", finish_reason="stop")

                    return _primary_stream()
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(content="PRIMARY_OK", tool_calls=[]),
                            finish_reason="stop",
                        )
                    ],
                    usage=None,
                )

            # Backup model responses
            if kwargs.get("stream"):
                async def _backup_stream():
                    yield _chunk(content=f"BACKUP_STREAM:{self.cfg.model}", finish_reason="stop")

                return _backup_stream()
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=f"BACKUP_OK:{self.cfg.model}", tool_calls=[]),
                        finish_reason="stop",
                    )
                ],
                usage=None,
            )

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        agentic_client,
        "_build_openai_client",
        lambda cfg, *, disable_ssl_verify, sdk_max_retries=0: _FakeAgenticSDKClient(cfg),
    )

    backup_deepseek = LLMClientConfig(
        binding="deepseek",
        model="deepseek-reasoner",
        api_key="sk-ds",
        base_url="http://127.0.0.1:19402/v1",
        reasoning_effort="low",  # Must be lifted to primary's "high" (>= medium)!
    )
    backup_cap_disabled = LLMClientConfig(
        binding="custom",
        model="custom-no-json",
        api_key="sk-c",
        base_url="http://127.0.0.1:19403/v1",
        reasoning_effort=None,
        capabilities={"json_output": False},
    )
    # 1. Explicit / non-catalog config (no profile_id / model_id) carrying fallback_configs
    explicit_primary = LLMClientConfig(
        binding="openai",
        model="gpt-5",
        api_key="sk-prim",
        base_url="http://127.0.0.1:19401/v1",
        reasoning_effort="high",
        fallback_configs=(backup_deepseek, backup_cap_disabled),
    )
    explicit_client = build_openai_client(explicit_primary)

    # 1a. Non-streaming 429 -> switches to deepseek-reasoner, strips response_format, preserves reasoning_effort="high"
    res1 = await explicit_client.chat.completions.create(
        model="gpt-5",
        messages=[{"role": "user", "content": "Solve x^2=4"}],
        response_format={"type": "json_object"},
        max_tokens=512,
    )
    assert res1.choices[0].message.content == "BACKUP_OK:deepseek-reasoner"
    assert len(seen_calls) == 2
    assert seen_calls[0]["model"] == "gpt-5"
    assert seen_calls[0]["has_response_format"] is True
    assert seen_calls[1]["model"] == "deepseek-reasoner"
    assert seen_calls[1]["has_response_format"] is False
    assert seen_calls[1]["reasoning_effort"] == "high"

    # 1b. During cooldown window (now=1005 < 1010) -> skips primary completely, hits backup directly
    now[0] = 1005.0
    res2 = await explicit_client.chat.completions.create(
        model="gpt-5",
        messages=[{"role": "user", "content": "Second turn"}],
        response_format={"type": "json_object"},
    )
    assert res2.choices[0].message.content == "BACKUP_OK:deepseek-reasoner"
    assert len(seen_calls) == 3
    assert seen_calls[2]["model"] == "deepseek-reasoner"
    assert seen_calls[2]["reasoning_effort"] == "high"
    assert seen_calls[2]["has_response_format"] is False

    # 1c. Cooldown expires (now=1011), probe returns unhealthy (503) -> stays on backup with escalated 30s backoff
    now[0] = 1011.0
    res3 = await explicit_client.chat.completions.create(
        model="gpt-5",
        messages=[{"role": "user", "content": "Third turn"}],
    )
    assert res3.choices[0].message.content == "BACKUP_OK:deepseek-reasoner"
    assert probe_state["calls"] == ["gpt-5"]
    assert len(seen_calls) == 4
    assert seen_calls[3]["model"] == "deepseek-reasoner"

    # 1d. Escalated cooldown expires (now=1042), probe healthy + primary ok -> automatic failback to primary!
    probe_state["healthy"] = True
    primary_behavior["mode"] = "ok"
    now[0] = 1042.0
    res4 = await explicit_client.chat.completions.create(
        model="gpt-5",
        messages=[{"role": "user", "content": "Failback turn"}],
        response_format={"type": "json_object"},
    )
    assert res4.choices[0].message.content == "PRIMARY_OK"
    assert seen_calls[-1]["model"] == "gpt-5"
    assert seen_calls[-1]["has_response_format"] is True
    assert coord.snapshot() == {}

    # 2. Streaming deferred 502 (after empty delta, BEFORE first token) -> seamlessly fails over!
    seen_calls.clear()
    primary_behavior["mode"] = "deferred_502_stream"
    stream1 = await explicit_client.chat.completions.create(
        model="gpt-5",
        messages=[{"role": "user", "content": "Stream me"}],
        stream=True,
        response_format={"type": "json_object"},
    )
    stream1_text = "".join(
        [(chunk.choices[0].delta.content or "") async for chunk in stream1]
    )
    assert stream1_text == "BACKUP_STREAM:deepseek-reasoner"
    assert [c["model"] for c in seen_calls] == ["gpt-5", "deepseek-reasoner"]
    assert seen_calls[1]["has_response_format"] is False
    assert seen_calls[1]["reasoning_effort"] == "high"

    # 3. APITimeoutError pre-first-token -> fails over to backup with capabilities={"json_output": False} stripping response_format
    coord.reset()
    seen_calls.clear()
    primary_behavior["mode"] = "timeout"
    explicit_cap_primary = LLMClientConfig(
        binding="openai",
        model="gpt-5",
        api_key="sk-prim",
        base_url="http://127.0.0.1:19401/v1",
        reasoning_effort=None,
        fallback_configs=(backup_cap_disabled,),
    )
    cap_client = build_openai_client(explicit_cap_primary)
    res_to = await cap_client.chat.completions.create(
        model="gpt-5",
        messages=[{"role": "user", "content": "Timeout test"}],
        reasoning_effort="high",  # Request-level effort must also be preserved on failover!
        response_format={"type": "json_object"},
    )
    assert res_to.choices[0].message.content == "BACKUP_OK:custom-no-json"
    assert seen_calls[-1]["model"] == "custom-no-json"
    assert seen_calls[-1]["has_response_format"] is False
    assert seen_calls[-1]["reasoning_effort"] == "high"

    # 4. Post-first-token mid-stream 502 -> NEVER switches models mid-stream!
    coord.reset()
    seen_calls.clear()
    primary_behavior["mode"] = "midstream_502"
    stream2 = await explicit_client.chat.completions.create(
        model="gpt-5",
        messages=[{"role": "user", "content": "Midstream drop"}],
        stream=True,
    )
    collected: list[str] = []
    with pytest.raises(openai.InternalServerError) as mid_exc:
        async for chunk in stream2:
            if chunk.choices and chunk.choices[0].delta.content:
                collected.append(chunk.choices[0].delta.content)
    assert "".join(collected) == "FIRST_TOKEN "
    assert getattr(mid_exc.value, "partial_response", False) is True
    assert getattr(mid_exc.value, "retryable", True) is False
    assert [c["model"] for c in seen_calls] == ["gpt-5"]  # Backup NEVER invoked!

    # 5. Catalog config (profile_id + model_id via run_routed) with forced-thinking backup enforces >= medium floor
    coord.reset()
    seen_calls.clear()
    primary_behavior["mode"] = "429"
    monkeypatch.setattr(
        mr_runtime, "get_policy", lambda: {"strategy": "single", "models": [], "tasks": {}}
    )
    monkeypatch.setattr(mr_runtime, "_level", lambda: 0)
    monkeypatch.setattr("deeptutor.multi_user.model_access.apply_allowed_llm_selection", lambda sel: sel)

    forced_backup = LLMClientConfig(
        binding="custom",
        model="deepseek-v4.1-flash",
        api_key="sk-fb",
        base_url="http://127.0.0.1:19404/v1",
        profile_id="p-backup",
        model_id="m-backup",
        reasoning_effort="low",  # Forced-thinking model MUST floor at >= medium!
    )
    catalog_primary = LLMClientConfig(
        binding="openai",
        model="gpt-5",
        api_key="sk-cat",
        base_url="http://127.0.0.1:19401/v1",
        profile_id="p-primary",
        model_id="m-primary",
        service_name="llm",
        reasoning_effort=None,
        fallback_configs=(forced_backup,),
    )
    cat_client = build_openai_client(catalog_primary)
    cat_res = await cat_client.chat.completions.create(
        model="gpt-5",
        messages=[{"role": "user", "content": "Catalog chat"}],
    )
    assert cat_res.choices[0].message.content == "BACKUP_OK:deepseek-v4.1-flash"
    assert [c["model"] for c in seen_calls] == ["gpt-5", "deepseek-v4.1-flash"]
    assert seen_calls[1]["reasoning_effort"] == "medium"


@pytest.mark.asyncio
async def test_agentic_client_real_http_failover_and_pipeline_fallback_propagation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real HTTP end-to-end failover through build_openai_client + pipeline LLMClientConfig propagation."""
    from deeptutor.agents.loop.pipeline import AgenticLoopPipeline
    from deeptutor.agents.question.pipeline import QuestionPipeline
    from deeptutor.capabilities.explore_context.explorer import ContextExplorer
    from deeptutor.runtime.agentic.client import LLMClientConfig, build_openai_client

    primary_state = {"mode": "429", "models_status": 200, "chat_hits": 0, "probe_hits": 0}
    backup_bodies: list[dict[str, Any]] = []

    async def primary_models(_request: web.Request) -> web.Response:
        primary_state["probe_hits"] += 1
        return web.json_response({"data": [{"id": "primary-chat"}]}, status=primary_state["models_status"])

    async def primary_chat(request: web.Request) -> web.StreamResponse:
        primary_state["chat_hits"] += 1
        body = await request.json()
        if primary_state["mode"] == "429":
            return web.json_response(
                {"error": {"message": "rate limited"}},
                status=429,
                headers={"Retry-After": "2"},
            )
        if primary_state["mode"] == "502":
            return web.json_response({"error": {"message": "bad gateway"}}, status=502)
        if primary_state["mode"] in {"sse_502", "sse_400"} and body.get("stream"):
            code = 502 if primary_state["mode"] == "sse_502" else 400
            resp = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream"})
            await resp.prepare(request)
            err_chunk = {
                "id": f"cmpl-sse-{code}",
                "object": "chat.completion.chunk",
                "error": {"code": code, "message": f"upstream {code}"},
                "choices": [{"index": 0, "delta": {}, "finish_reason": "error"}],
            }
            await resp.write(f"data: {json.dumps(err_chunk)}\n\n".encode("utf-8"))
            await resp.write(b"data: [DONE]\n\n")
            await resp.write_eof()
            return resp
        if body.get("stream"):
            resp = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream"})
            await resp.prepare(request)
            chunk = {
                "id": "cmpl-p-s",
                "object": "chat.completion.chunk",
                "model": "primary-chat",
                "choices": [{"index": 0, "delta": {"content": "PRIMARY_LIVE_STREAM"}, "finish_reason": "stop"}],
            }
            await resp.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
            await resp.write(b"data: [DONE]\n\n")
            await resp.write_eof()
            return resp
        return web.json_response(
            {
                "id": "cmpl-p-1",
                "object": "chat.completion",
                "model": "primary-chat",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "PRIMARY_LIVE_OK"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            }
        )

    async def backup_chat(request: web.Request) -> web.StreamResponse:
        body = await request.json()
        backup_bodies.append(body)
        if body.get("stream"):
            resp = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream"})
            await resp.prepare(request)
            chunk = {
                "id": "cmpl-b-s",
                "object": "chat.completion.chunk",
                "model": body.get("model", "backup-chat"),
                "choices": [{"index": 0, "delta": {"content": "BACKUP_LIVE_STREAM"}, "finish_reason": "stop"}],
            }
            await resp.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
            await resp.write(b"data: [DONE]\n\n")
            await resp.write_eof()
            return resp
        return web.json_response(
            {
                "id": "cmpl-b-1",
                "object": "chat.completion",
                "model": body.get("model", "backup-chat"),
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "BACKUP_LIVE_OK"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            }
        )

    app_p = web.Application()
    app_p.router.add_get("/v1/models", primary_models)
    app_p.router.add_post("/v1/chat/completions", primary_chat)
    app_b = web.Application()
    app_b.router.add_post("/v1/chat/completions", backup_chat)
    runner_p = web.AppRunner(app_p)
    runner_b = web.AppRunner(app_b)
    await runner_p.setup()
    await runner_b.setup()
    site_p = web.TCPSite(runner_p, "127.0.0.1", 0)
    site_b = web.TCPSite(runner_b, "127.0.0.1", 0)
    await site_p.start()
    await site_b.start()
    port_p = site_p._server.sockets[0].getsockname()[1]
    port_b = site_b._server.sockets[0].getsockname()[1]

    try:
        clock = [2000.0]
        coord = llm_factory.ProviderFailoverCoordinator(
            clock=lambda: clock[0],
            backoff_schedule=(2.0, 5.0),
            probe_before_failback=True,
        )
        monkeypatch.setattr(llm_factory, "_FAILOVER_COORDINATOR", coord)

        backup_llm = LLMConfig(
            model="deepseek-ai/DeepSeek-V4.1-Flash",
            api_key="sk-live-backup",
            base_url=f"http://127.0.0.1:{port_b}/v1",
            binding="custom",
            provider_name="custom",
            reasoning_effort="low",
            capabilities={"json_output": False},
        )
        primary_llm = LLMConfig(
            model="primary-chat",
            api_key="sk-live-primary",
            base_url=f"http://127.0.0.1:{port_p}/v1",
            binding="custom",
            provider_name="custom",
            reasoning_effort="high",
            capabilities={"json_output": True},
            fallback_configs=(backup_llm,),
        )

        # Verify AgenticLoopPipeline, QuestionPipeline, ContextExplorer all propagate fallback_configs & capabilities
        token = llm_config_mod.set_scoped_llm_config(primary_llm)
        try:
            loop_pipe = AgenticLoopPipeline(language="en")
            assert len(loop_pipe._client_config.fallback_configs) == 1
            assert loop_pipe._client_config.fallback_configs[0].model == backup_llm.model
            assert loop_pipe._client_config.fallback_configs[0].capabilities == {"json_output": False}
            assert loop_pipe._client_config.capabilities == {"json_output": True}

            q_pipe = QuestionPipeline(language="en")
            assert len(q_pipe.client_config.fallback_configs) == 1
            assert q_pipe.client_config.fallback_configs[0].model == backup_llm.model
            assert q_pipe.client_config.capabilities == {"json_output": True}

            explorer = ContextExplorer(language="en", prompts={})
            assert len(explorer._client_config.fallback_configs) == 1
            assert explorer._client_config.fallback_configs[0].model == backup_llm.model
            assert explorer._client_config.capabilities == {"json_output": True}
        finally:
            llm_config_mod.reset_scoped_llm_config(token)

        client = build_openai_client(LLMClientConfig.from_config(primary_llm))

        # 1. Real HTTP 429 -> failover to backup, response_format stripped, reasoning_effort="high" preserved on wire!
        r1 = await client.chat.completions.create(
            model="primary-chat",
            messages=[{"role": "user", "content": "Hello live"}],
            response_format={"type": "json_object"},
        )
        assert r1.choices[0].message.content == "BACKUP_LIVE_OK"
        assert primary_state["chat_hits"] == 1
        assert len(backup_bodies) == 1
        assert "response_format" not in backup_bodies[0]
        assert backup_bodies[0].get("reasoning_effort") == "high"

        # 2. Real HTTP streaming during cooldown -> skips primary, streams directly from backup
        s1 = await client.chat.completions.create(
            model="primary-chat",
            messages=[{"role": "user", "content": "Stream live"}],
            stream=True,
            response_format={"type": "json_object"},
        )
        text_s1 = "".join([(c.choices[0].delta.content or "") async for c in s1])
        assert text_s1 == "BACKUP_LIVE_STREAM"
        assert primary_state["chat_hits"] == 1
        assert len(backup_bodies) == 2
        assert "response_format" not in backup_bodies[1]
        assert backup_bodies[1].get("reasoning_effort") == "high"

        # 3. Cooldown expires + primary healthy -> real /v1/models health probe + failback to primary!
        primary_state["mode"] = "ok"
        clock[0] += 5.0
        s2 = await client.chat.completions.create(
            model="primary-chat",
            messages=[{"role": "user", "content": "Back to primary"}],
            stream=True,
        )
        text_s2 = "".join([(c.choices[0].delta.content or "") async for c in s2])
        assert text_s2 == "PRIMARY_LIVE_STREAM"
        assert primary_state["probe_hits"] == 1
        assert primary_state["chat_hits"] == 2
        assert coord.snapshot() == {}

        # 4. Real HTTP SSE in-band 502 error (real openai.APIError without status_code) -> fails over to backup!
        primary_state["mode"] = "sse_502"
        s3 = await client.chat.completions.create(
            model="primary-chat",
            messages=[{"role": "user", "content": "SSE 502"}],
            stream=True,
        )
        text_s3 = "".join([(c.choices[0].delta.content or "") async for c in s3])
        assert text_s3 == "BACKUP_LIVE_STREAM"
        assert primary_state["chat_hits"] == 3
        assert len(backup_bodies) == 3

        # 5. Real HTTP SSE in-band 400 error (non-transient openai.APIError) -> MUST NOT fail over!
        coord.reset()
        primary_state["mode"] = "sse_400"
        import openai as _openai

        with pytest.raises(_openai.APIError):
            await client.chat.completions.create(
                model="primary-chat",
                messages=[{"role": "user", "content": "SSE 400"}],
                stream=True,
            )
        assert primary_state["chat_hits"] == 4
        assert len(backup_bodies) == 3
        assert coord.snapshot() == {}
    finally:
        await runner_p.cleanup()
        await runner_b.cleanup()


@pytest.mark.asyncio
async def test_agentic_failover_hardening_sse_error_client_cleanup_ollama_num_ctx_and_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify SSE pre-token errors, secondary client cleanup, Ollama num_ctx,
    request-level reasoning_effort on run_routed copies, mid-stream cooldown reopen,
    _ProviderOpenAIAdapter streaming failover, and asyncio.wait_for cancellation."""
    from dataclasses import replace as dc_replace

    import openai

    from deeptutor.runtime.agentic import client as agentic_client
    from deeptutor.runtime.agentic.client import (
        LLMClientConfig,
        _ProviderOpenAIAdapter,
        build_openai_client,
    )

    now = [3000.0]
    coord = llm_factory.ProviderFailoverCoordinator(
        clock=lambda: now[0],
        backoff_schedule=(15.0, 30.0),
        probe_before_failback=True,
        health_probe=lambda _cfg: asyncio.sleep(0, result=(True, "ok")),
    )
    monkeypatch.setattr(llm_factory, "_FAILOVER_COORDINATOR", coord)

    built_clients: list[Any] = []
    calls: list[dict[str, Any]] = []
    mode_state = {"primary": "sse_502", "hung_closed": False}

    def _mk_chunk(
        *,
        content: str | None = None,
        finish_reason: str | None = None,
        error: Any = None,
    ) -> Any:
        return SimpleNamespace(
            error=error,
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(content=content, tool_calls=None),
                    finish_reason=finish_reason,
                    provider_specific_fields=None,
                )
            ],
            usage=None,
            reported_model=None,
        )

    class _RecordingSDK:
        def __init__(self, cfg: LLMClientConfig) -> None:
            self.cfg = cfg
            self.closed = False
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        async def _create(self, **kwargs: Any) -> Any:
            calls.append(
                {
                    "model": kwargs.get("model"),
                    "binding": self.cfg.binding,
                    "reasoning_effort": kwargs.get("reasoning_effort"),
                    "extra_body": kwargs.get("extra_body"),
                    "has_response_format": "response_format" in kwargs,
                }
            )
            if self.cfg.model == "primary-sse":
                mode = mode_state["primary"]
                req = httpx.Request("POST", f"{self.cfg.base_url}/chat/completions")
                if mode == "sse_502":
                    async def _err_502():
                        yield _mk_chunk(
                            finish_reason="error",
                            error={"code": 502, "message": "upstream bad gateway"},
                        )

                    return _err_502()
                if mode == "sse_400":
                    async def _err_400():
                        yield _mk_chunk(
                            finish_reason="error",
                            error={"code": 400, "message": "invalid prompt schema"},
                        )

                    return _err_400()
                if mode == "hung_stream":
                    class _HungStream:
                        def __aiter__(self):
                            return self

                        async def __anext__(self):
                            await asyncio.sleep(60.0)

                        async def close(self):
                            mode_state["hung_closed"] = True

                    return _HungStream()
                if mode == "half_open_midstream_502":
                    async def _mid():
                        yield _mk_chunk(content="HALF_OPEN_TOKEN ")
                        resp = httpx.Response(502, request=req)
                        raise openai.InternalServerError("midstream drop", response=resp, body=None)

                    return _mid()
                if mode == "timeout":
                    raise openai.APITimeoutError(request=req)

            if kwargs.get("stream"):
                async def _ok_stream():
                    yield _mk_chunk(content=f"STREAM_OK:{self.cfg.model}", finish_reason="stop")

                return _ok_stream()
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=f"OK:{self.cfg.model}", tool_calls=[]),
                        finish_reason="stop",
                    )
                ],
                usage=None,
            )

        async def close(self) -> None:
            self.closed = True

    def _fake_build(cfg: LLMClientConfig, *, disable_ssl_verify: Any, sdk_max_retries: int = 0) -> Any:
        inst = _RecordingSDK(cfg)
        built_clients.append(inst)
        return inst

    monkeypatch.setattr(agentic_client, "_build_openai_client", _fake_build)

    ollama_backup = LLMClientConfig(
        binding="ollama",
        model="qwen3:8b",
        api_key="sk-no-key-required",
        base_url="http://127.0.0.1:11434/v1",
        context_window=32768,
    )
    primary = LLMClientConfig(
        binding="openai",
        model="primary-sse",
        api_key="sk-p",
        base_url="http://127.0.0.1:19501/v1",
        reasoning_effort="high",
        fallback_configs=(ollama_backup,),
    )
    client = build_openai_client(primary)

    # 1. Pre-first-token SSE in-band 502 error chunk -> fails over to Ollama backup, preserves context_window num_ctx=32768, closes backup client on EOF
    stream_sse = await client.chat.completions.create(
        model="primary-sse",
        messages=[{"role": "user", "content": "hi"}],
        stream=True,
    )
    text_sse = "".join([(c.choices[0].delta.content or "") async for c in stream_sse])
    assert text_sse == "STREAM_OK:qwen3:8b"
    assert [c["model"] for c in calls] == ["primary-sse", "qwen3:8b"]
    assert calls[1]["extra_body"]["options"]["num_ctx"] == 32768
    assert built_clients[-1].closed is True
    assert coord.provider_key(primary) in coord.snapshot()

    # 2. Pre-first-token SSE in-band 400 (non-transient) must NOT trigger failover
    coord.reset()
    calls.clear()
    mode_state["primary"] = "sse_400"
    with pytest.raises(LLMAPIError) as err400:
        await client.chat.completions.create(
            model="primary-sse",
            messages=[{"role": "user", "content": "bad"}],
            stream=True,
        )
    assert err400.value.status_code == 400
    assert [c["model"] for c in calls] == ["primary-sse"]

    # 3. Non-streaming failover closes secondary client immediately after response
    coord.reset()
    calls.clear()
    built_clients.clear()
    mode_state["primary"] = "timeout"
    res_ns = await client.chat.completions.create(
        model="primary-sse",
        messages=[{"role": "user", "content": "non-stream"}],
    )
    assert res_ns.choices[0].message.content == "OK:qwen3:8b"
    assert built_clients[-1].closed is True

    # 4. asyncio.wait_for cancellation on hung HTTP 200 SSE stream closes stream AND releases half-open probe_in_flight
    coord.reset()
    coord.record_failure(primary, reason="502")
    now[0] += 20.0
    mode_state["primary"] = "hung_stream"
    mode_state["hung_closed"] = False
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(
            client.chat.completions.create(
                model="primary-sse",
                messages=[{"role": "user", "content": "hang"}],
                stream=True,
            ),
            timeout=0.05,
        )
    assert mode_state["hung_closed"] is True
    snap_hung = coord.snapshot().get(coord.provider_key(primary))
    assert snap_hung is not None and snap_hung["probe_in_flight"] is False

    # 5. Mid-stream 502 after half-open failback forbids mid-stream switch AND reopens cooldown for next turn
    calls.clear()
    mode_state["primary"] = "half_open_midstream_502"
    stream_half = await client.chat.completions.create(
        model="primary-sse",
        messages=[{"role": "user", "content": "half-open"}],
        stream=True,
    )
    seen_chunks: list[str] = []
    with pytest.raises(openai.InternalServerError) as mid_exc:
        async for ch in stream_half:
            if ch.choices and ch.choices[0].delta.content:
                seen_chunks.append(ch.choices[0].delta.content)
    assert "".join(seen_chunks) == "HALF_OPEN_TOKEN "
    assert getattr(mid_exc.value, "partial_response", False) is True
    assert getattr(mid_exc.value, "retryable", True) is False
    assert [c["model"] for c in calls] == ["primary-sse"]
    # Primary must now be in cooldown for the next turn -> routes straight to backup!
    snap_after_mid = coord.snapshot().get(coord.provider_key(primary))
    assert snap_after_mid is not None and snap_after_mid["state"] == "open"
    calls.clear()
    stream_next = await client.chat.completions.create(
        model="primary-sse",
        messages=[{"role": "user", "content": "next turn"}],
        stream=True,
    )
    assert "".join([(c.choices[0].delta.content or "") async for c in stream_next]) == "STREAM_OK:qwen3:8b"
    assert [c["model"] for c in calls] == ["qwen3:8b"]

    # 6. Catalog copy returned by apply_model_capability_policy must NOT wipe request-level reasoning_effort="high"
    coord.reset()
    calls.clear()
    monkeypatch.setattr(
        mr_runtime, "get_policy", lambda: {"strategy": "single", "models": [], "tasks": {}}
    )
    monkeypatch.setattr(mr_runtime, "_level", lambda: 0)
    monkeypatch.setattr("deeptutor.multi_user.model_access.apply_allowed_llm_selection", lambda sel: sel)
    monkeypatch.setattr(
        mr_runtime,
        "apply_model_capability_policy",
        lambda cfg, *, task_kind="": dc_replace(cfg, max_concurrency=12),
    )
    cat_single = LLMClientConfig(
        binding="openai",
        model="gpt-5",
        api_key="sk-cat",
        base_url="http://127.0.0.1:19505/v1",
        profile_id="p-cat",
        model_id="m-cat",
        reasoning_effort=None,
    )
    cat_client = build_openai_client(cat_single)
    await cat_client.chat.completions.create(
        model="gpt-5",
        messages=[{"role": "user", "content": "keep effort"}],
        reasoning_effort="high",
    )
    assert calls[-1]["reasoning_effort"] == "high"

    # 7. _ProviderOpenAIAdapter (Anthropic) bidirectional streaming failover + adapter cleanup
    coord.reset()
    adapter_events: list[dict[str, Any]] = []

    class _FakeNativeAnthropicProvider:
        def __init__(self, *, fail_pre_token: bool) -> None:
            self.fail_pre_token = fail_pre_token
            self.closed = False
            self._binding = "anthropic"
            self.default_model = "claude-sonnet-4-20250514"

        async def chat_stream(self, **kwargs: Any) -> LLMResponse:
            adapter_events.append(
                {
                    "model": kwargs.get("model"),
                    "reasoning_effort": kwargs.get("reasoning_effort"),
                    "has_response_format": "response_format" in kwargs,
                }
            )
            if self.fail_pre_token:
                return LLMResponse(
                    content="Error calling LLM: 429 rate limit",
                    finish_reason="error",
                    provider_specific_fields={"status_code": 429, "retryable": True},
                )
            cb = kwargs.get("on_content_delta")
            if cb:
                await cb("ANTHROPIC_BACKUP_STREAM")
            return LLMResponse(content="ANTHROPIC_BACKUP_STREAM", finish_reason="stop")

        async def aclose(self) -> None:
            self.closed = True

    anth_primary_prov = _FakeNativeAnthropicProvider(fail_pre_token=True)
    anth_backup_prov = _FakeNativeAnthropicProvider(fail_pre_token=False)

    def _adapter_build(cfg: LLMClientConfig, *, disable_ssl_verify: Any, sdk_max_retries: int = 0) -> Any:
        if cfg.binding == "anthropic":
            return _ProviderOpenAIAdapter(
                anth_primary_prov if cfg.model == "claude-primary" else anth_backup_prov
            )
        return _RecordingSDK(cfg)

    monkeypatch.setattr(agentic_client, "_build_openai_client", _adapter_build)

    # 7a. Anthropic primary (_ProviderOpenAIStream 429) -> OpenAI backup
    oai_backup = LLMClientConfig(
        binding="openai",
        model="gpt-5",
        api_key="sk-oai",
        base_url="http://127.0.0.1:19510/v1",
        reasoning_effort="low",
    )
    anth_primary = LLMClientConfig(
        binding="anthropic",
        model="claude-primary",
        api_key="sk-ant",
        base_url="https://api.anthropic.com",
        api_format="anthropic_messages",
        reasoning_effort="high",
        fallback_configs=(oai_backup,),
    )
    calls.clear()
    anth_client = build_openai_client(anth_primary)
    s_a2o = await anth_client.chat.completions.create(
        model="claude-primary",
        messages=[{"role": "user", "content": "ant -> oai"}],
        stream=True,
    )
    assert "".join([(c.choices[0].delta.content or "") async for c in s_a2o]) == "STREAM_OK:gpt-5"
    assert calls[-1]["model"] == "gpt-5"
    assert calls[-1]["reasoning_effort"] == "high"

    # 7b. OpenAI primary (timeout) -> Anthropic _ProviderOpenAIAdapter backup (strips response_format, preserves reasoning_effort="high", closes adapter!)
    coord.reset()
    adapter_events.clear()
    mode_state["primary"] = "timeout"
    anth_backup = LLMClientConfig(
        binding="anthropic",
        model="claude-sonnet-4-20250514",
        api_key="sk-ant",
        base_url="https://api.anthropic.com",
        api_format="anthropic_messages",
        reasoning_effort="low",
    )
    oai_primary = LLMClientConfig(
        binding="openai",
        model="primary-sse",
        api_key="sk-oai",
        base_url="http://127.0.0.1:19511/v1",
        reasoning_effort="high",
        fallback_configs=(anth_backup,),
    )
    o2a_client = build_openai_client(oai_primary)
    s_o2a = await o2a_client.chat.completions.create(
        model="primary-sse",
        messages=[{"role": "user", "content": "oai -> ant"}],
        stream=True,
        response_format={"type": "json_object"},
    )
    assert "".join([(c.choices[0].delta.content or "") async for c in s_o2a]) == "ANTHROPIC_BACKUP_STREAM"
    assert adapter_events[-1]["model"] == "claude-sonnet-4-20250514"
    assert adapter_events[-1]["reasoning_effort"] == "high"
    assert adapter_events[-1]["has_response_format"] is False
    assert anth_backup_prov.closed is True


@pytest.mark.asyncio
async def test_multi_user_failover_authorization_budget_gate_and_pageindex_propagation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Non-admin users must NEVER fail over to ungranted models, budget_exceeded must
    NOT be bypassed by fallback_configs, and PageIndex must propagate fallback_configs."""
    from deeptutor.multi_user import context as mu_ctx
    from deeptutor.multi_user import model_access as mu_ma
    from deeptutor.services.model_router.budget import BudgetExceeded
    from deeptutor.services.rag.pipelines.pageindex import reasoning as pi_reasoning

    svc = ModelCatalogService(tmp_path / "model_catalog.json")
    catalog = {
        "version": 1,
        "connections": [],
        "services": {
            "llm": {
                "active_profile_id": "p-basic",
                "active_model_id": "m-basic",
                "fallback_chain": [
                    {"profile_id": "p-granted-backup", "model_id": "m-granted"},
                    {"profile_id": "p-admin-secret", "model_id": "m-secret"},
                ],
                "profiles": [
                    {
                        "id": "p-basic",
                        "name": "Basic",
                        "binding": "openai",
                        "base_url": "http://127.0.0.1:19601/v1",
                        "api_key": "sk-basic",
                        "models": [{"id": "m-basic", "name": "Basic", "model": "gpt-4o-mini"}],
                    },
                    {
                        "id": "p-granted-backup",
                        "name": "Granted Backup",
                        "binding": "openai",
                        "base_url": "http://127.0.0.1:19602/v1",
                        "api_key": "sk-granted",
                        "models": [{"id": "m-granted", "name": "Granted", "model": "gpt-4o"}],
                    },
                    {
                        "id": "p-admin-secret",
                        "name": "Admin Secret",
                        "binding": "openai",
                        "base_url": "http://127.0.0.1:19603/v1",
                        "api_key": "sk-secret",
                        "models": [{"id": "m-secret", "name": "Secret", "model": "gpt-5-pro"}],
                    },
                ],
            }
        },
    }
    saved = svc.save(catalog)

    # 1. Non-admin user ONLY granted p-basic & p-granted-backup -> p-admin-secret MUST be stripped!
    monkeypatch.setattr(
        mu_ctx,
        "get_current_user_or_none",
        lambda: SimpleNamespace(id="u-learner", is_admin=False),
    )
    monkeypatch.setattr(
        mu_ma,
        "allowed_llm_options",
        lambda: {
            "active": {"profile_id": "p-basic", "model_id": "m-basic"},
            "options": [
                {"profile_id": "p-basic", "model_id": "m-basic", "provider": "openai", "model": "gpt-4o-mini"},
                {"profile_id": "p-granted-backup", "model_id": "m-granted", "provider": "openai", "model": "gpt-4o"},
            ],
        },
    )
    monkeypatch.setattr(mu_ma, "apply_allowed_llm_selection", lambda sel: sel)

    resolved = resolve_llm_runtime_config(
        saved, service=svc, llm_selection={"profile_id": "p-basic", "model_id": "m-basic"}
    )
    assert [(f.profile_id, f.model_id) for f in resolved.fallback_configs] == [
        ("p-granted-backup", "m-granted")
    ]

    # 2. Defense in depth in run_routed: manually constructed unauthorized fallback is also stripped!
    monkeypatch.setattr(
        mr_runtime, "get_policy", lambda: {"strategy": "single", "models": [], "tasks": {}}
    )
    monkeypatch.setattr(mr_runtime, "_level", lambda: 0)
    seen_fallbacks: list[tuple[str | None, ...]] = []
    unauth_fb = LLMConfig(
        model="gpt-5-pro",
        api_key="sk-secret",
        base_url="http://127.0.0.1:19603/v1",
        profile_id="p-admin-secret",
        model_id="m-secret",
    )
    auth_fb = LLMConfig(
        model="gpt-4o",
        api_key="sk-granted",
        base_url="http://127.0.0.1:19602/v1",
        profile_id="p-granted-backup",
        model_id="m-granted",
    )
    prim = LLMConfig(
        model="gpt-4o-mini",
        api_key="sk-basic",
        base_url="http://127.0.0.1:19601/v1",
        profile_id="p-basic",
        model_id="m-basic",
        service_name="llm",
        fallback_configs=(auth_fb, unauth_fb),
    )

    async def _capture_cfg(cfg: LLMConfig) -> str:
        seen_fallbacks.append(tuple(f.model_id for f in cfg.fallback_configs))
        return "ok"

    assert await mr_runtime.run_routed(prim, _capture_cfg) == "ok"
    assert seen_fallbacks == [("m-granted",)]

    # 3. Monthly budget exceeded (level=3) must NOT be bypassed by fallback_configs!
    monkeypatch.setattr(mr_runtime, "_level", lambda: 3)
    with pytest.raises(BudgetExceeded):
        await mr_runtime.run_routed(prim, _capture_cfg)

    # 4. PageIndex reasoning propagates fallback_configs, capabilities, and context_window into LLMClientConfig
    captured_pi_configs: list[Any] = []

    def _capture_pi_client(cfg: Any) -> Any:
        captured_pi_configs.append(cfg)
        raise RuntimeError("stop-after-capture")

    monkeypatch.setattr(pi_reasoning, "build_openai_client", _capture_pi_client)
    monkeypatch.setattr(
        pi_reasoning,
        "build_pageindex_tool_context",
        lambda _kb_name, base_registry=None: asyncio.sleep(0, result=SimpleNamespace()),
    )
    monkeypatch.setattr(
        pi_reasoning,
        "get_llm_config",
        lambda: prim.model_copy(
            update={"context_window": 65536, "capabilities": {"json_output": True}}
        ),
    )
    with pytest.raises(RuntimeError, match="stop-after-capture"):
        await pi_reasoning.read_pageindex_with_agent(
            kb_name="demo-kb",
            system_prompt="You read textbooks.",
            user_prompt="Find chapter 2",
            source="test",
            stage="reading",
        )
    assert len(captured_pi_configs) == 1
    assert captured_pi_configs[0].context_window == 65536
    assert captured_pi_configs[0].capabilities == {"json_output": True}
    assert [f.model for f in captured_pi_configs[0].fallback_configs] == ["gpt-4o", "gpt-5-pro"]


# ===========================================================================
# Deliverable 2: Domestic Proxy Fake-IP & LAN SSRF Visual Config
# ===========================================================================


def test_ssrf_fake_ip_and_lan_whitelist_allow_targets_but_hard_block_cloud_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = RuntimeSettingsService(tmp_path / "settings")
    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.get_runtime_settings_service",
        lambda: svc,
    )
    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda include_process_overrides=True: svc.load_system(
            include_process_overrides=include_process_overrides
        ),
    )

    dns_map = {
        "api.openai.com": ["198.18.0.42"],
        "ollama.lan.example": ["192.168.1.50"],
        "mineru.lan.example": ["10.0.0.5"],
        "other-lan.example": ["192.168.2.99"],
        "imds-alias.example": ["169.254.169.254"],
        "aliyun-imds.example": ["100.100.100.200"],
        "aws-v6-imds.example": ["fd00:ec2::254"],
        "dual-stack-evil.example": ["192.168.1.50", "169.254.169.254"],
        "zone-imds.example": ["fd00:ec2::254%12"],
        "169.254.169.254.nip.io": ["198.18.0.42"],
    }

    def fake_getaddrinfo(host: str, port: Any, *args: Any, **kwargs: Any):
        ips = dns_map.get(host, [])
        if not ips:
            raise socket.gaierror(socket.EAI_NONAME, "not found")
        results = []
        for ip in ips:
            fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
            sockaddr = (ip, int(port or 80), 0, 0) if fam == socket.AF_INET6 else (ip, int(port or 80))
            results.append((fam, socket.SOCK_STREAM, 6, "", sockaddr))
        return results

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(pinned_http.socket, "getaddrinfo", fake_getaddrinfo)

    # 1. Default policy: Fake-IP OFF, LAN whitelist empty -> 198.18.x.x & LAN blocked
    with pytest.raises(ValueError):
        net_guard.validate_outbound_url("https://api.openai.com/v1")
    with pytest.raises(ValueError):
        net_guard.validate_outbound_url("http://192.168.1.50:11434/api/tags", allowed_schemes=("http", "https"))
    ok, _ = ssrf_guard.validate_mcp_url("https://api.openai.com/mcp", strict=True)
    assert ok is False
    ok, _ = ssrf_guard.validate_mcp_url("http://192.168.1.50:11434/mcp", strict=True)
    assert ok is False

    # 2. Enable Fake-IP (198.18.0.0/15) + LAN whitelist (192.168.1.0/24, 10.0.0.5)
    current = svc.load_system(include_process_overrides=False)
    svc.save_system(
        {
            **current,
            "ssrf_allow_proxy_fake_ip": True,
            "ssrf_lan_whitelist": ["192.168.1.0/24", "10.0.0.5"],
        }
    )

    # Fake-IP & whitelisted LAN now PASS across net_guard, ssrf_guard, and pinned_http
    assert net_guard.validate_outbound_url("https://api.openai.com/v1") == "https://api.openai.com/v1"
    assert (
        net_guard.validate_outbound_url("http://198.18.0.88:443/v1", allowed_schemes=("http", "https"))
        == "http://198.18.0.88:443/v1"
    )
    assert (
        net_guard.validate_outbound_url("http://192.168.1.50:11434/api/tags", allowed_schemes=("http", "https"))
        == "http://192.168.1.50:11434/api/tags"
    )
    assert (
        net_guard.validate_outbound_url("http://10.0.0.5:8000/parse", allowed_schemes=("http", "https"))
        == "http://10.0.0.5:8000/parse"
    )
    assert ssrf_guard.validate_mcp_url("https://api.openai.com/mcp", strict=True) == (True, "")
    assert ssrf_guard.validate_mcp_url("http://198.18.2.5/mcp", strict=True) == (True, "")
    assert ssrf_guard.validate_mcp_url("http://192.168.1.50:11434/mcp", strict=True) == (True, "")
    assert ssrf_guard.validate_mcp_url("http://10.0.0.5:8000/mcp", strict=True) == (True, "")
    assert pinned_http.resolve_addresses("https://api.openai.com/v1") == ("198.18.0.42",)
    assert pinned_http.resolve_addresses("http://192.168.1.50:11434/api/tags") == ("192.168.1.50",)

    # Non-whitelisted LAN IP remains blocked
    with pytest.raises(ValueError):
        net_guard.validate_outbound_url("http://192.168.2.99:11434/api/tags", allowed_schemes=("http", "https"))
    ok, _ = ssrf_guard.validate_mcp_url("http://192.168.2.99:11434/mcp", strict=True)
    assert ok is False

    # 3. Cloud metadata MUST remain 100% REJECTED under ALL guards & even allow_private=True!
    metadata_urls = (
        "http://169.254.169.254/latest/meta-data/",
        "https://169.254.0.1/",
        "http://[::ffff:169.254.169.254]/latest/meta-data/",
        "http://100.100.100.200/latest/meta-data/",
        "http://[::ffff:100.100.100.200]/latest/meta-data/",
        "http://[64:ff9b::169.254.169.254]/latest/meta-data/",
        "http://[2002:a9fe:a9fe::1]/latest/meta-data/",
        "http://[::169.254.169.254]/latest/meta-data/",
        "http://[fd00:ec2::254]/latest/meta-data/",
        "http://[fe80::1]/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://metadata.azure.internal/metadata/instance",
        "http://metadata.goog/",
        "http://169.254.169.254.nip.io/latest/meta-data/",
        "https://imds-alias.example/latest/meta-data/",
        "https://aliyun-imds.example/latest/meta-data/",
        "https://aws-v6-imds.example/latest/meta-data/",
        "https://dual-stack-evil.example/latest/meta-data/",
        "https://zone-imds.example/latest/meta-data/",
    )
    for url in metadata_urls:
        with pytest.raises(ValueError, match="blocked|not allowed|disallowed"):
            net_guard.validate_outbound_url(
                url,
                allowed_schemes=("http", "https"),
                allow_private=True,
                allow_fake_ip=True,
                lan_whitelist=["192.168.1.0/24"],
            )
        for strict in (False, True):
            ok, _reason = ssrf_guard.validate_mcp_url(
                url, strict=strict, allow_fake_ip=True, lan_whitelist=["192.168.1.0/24"]
            )
            assert ok is False, f"Cloud metadata URL {url} bypassed ssrf_guard (strict={strict})"
        with pytest.raises(pinned_http.DestinationRejected):
            pinned_http.resolve_addresses(url, allow_fake_ip_dns=True)


def test_network_settings_api_persists_ssrf_policy_and_rejects_metadata_whitelist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = RuntimeSettingsService(tmp_path / "settings")
    monkeypatch.setattr(settings_common, "get_runtime_settings_service", lambda: svc)
    monkeypatch.setattr(settings_common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(
        settings_common,
        "get_current_user",
        lambda: SimpleNamespace(is_admin=True, id="admin-u1", username="admin"),
    )

    app = FastAPI()
    app.include_router(settings_router.router, prefix="/api/settings")
    from deeptutor.api.routers import auth as auth_mod

    app.dependency_overrides[auth_mod.require_admin] = lambda: None

    with TestClient(app, client=("127.0.0.1", 50200)) as client:
        r0 = client.get("/api/settings/network")
        assert r0.status_code == 200
        body0 = r0.json()
        assert body0["settings"]["ssrf_allow_proxy_fake_ip"] is False
        assert body0["settings"]["ssrf_lan_whitelist"] == []

        # Save valid Fake-IP + LAN whitelist
        r1 = client.put(
            "/api/settings/network",
            json={
                "backend_port": 8001,
                "frontend_port": 3782,
                "public_api_base": "",
                "cors_origins": [],
                "ssrf_allow_proxy_fake_ip": True,
                "ssrf_lan_whitelist": ["192.168.1.0/24", "10.0.0.5"],
            },
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["settings"]["ssrf_allow_proxy_fake_ip"] is True
        assert body1["settings"]["ssrf_lan_whitelist"] == ["192.168.1.0/24", "10.0.0.5"]
        assert body1["effective"]["ssrf_allow_proxy_fake_ip"] is True

        # Reject cloud metadata & wildcard /0 CIDRs with HTTP 400
        for forbidden in (
            ["169.254.169.254"],
            ["169.254.0.0/16"],
            ["::ffff:169.254.0.0/112"],
            ["::ffff:100.100.100.200/128"],
            ["::ffff:0:0/96"],
            ["64:ff9b::169.254.0.0/112"],
            ["2002:a9fe::/32"],
            ["100.100.100.200"],
            ["fd00:ec2::254"],
            ["0.0.0.0/0"],
            ["not-an-ip"],
        ):
            bad = client.put(
                "/api/settings/network",
                json={
                    "backend_port": 8001,
                    "frontend_port": 3782,
                    "public_api_base": "",
                    "cors_origins": [],
                    "ssrf_allow_proxy_fake_ip": True,
                    "ssrf_lan_whitelist": forbidden,
                },
            )
            assert bad.status_code == 400, f"Expected 400 for {forbidden}, got {bad.status_code}"


# ===========================================================================
# Deliverable 4: BM25 Peak Memory, KB Event-Loop Unblocking, DashScope STT
# ===========================================================================


def test_bm25_sidecar_strips_embeddings_uses_ro_fast_path_and_avoids_scoped_deep_copy(
    tmp_path: Path,
) -> None:
    from deeptutor.services.rag.chunk_types import TextNode
    from deeptutor.services.rag.pipelines.native import retrievers as ret_mod

    # 120 chunks each carrying a 1536-dim dense embedding (~12 KB floats each in Python)
    nodes = [
        TextNode(
            id_=f"chunk-{i}",
            text=f"Theorem {i}: Fourier transform convergence and Parseval identity in chapter {i % 5}.",
            metadata={"document_key": f"book_{i % 3}.pdf", "page": (i % 20) + 1},
            embedding=[float((i + j) % 17) / 17.0 for j in range(1536)],
        )
        for i in range(120)
    ]
    index = ret_mod.NativeVectorIndex(nodes=nodes)
    storage_dir = tmp_path / "kb_store"
    index.storage_context.persist(storage_dir)

    tracemalloc.start()
    try:
        retriever, _fp = ret_mod.open_node_retriever(
            storage_dir, top_k=5, nodes=lambda: index.docstore.docs.values(), force=True
        )
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert retriever.sidecar_state == "rebuilt"
    # Verify embeddings AND body text were stripped from legacy_node_metadata in SQLite
    db_path = storage_dir / "fts_v4" / "doc_fts.sqlite3"
    with closing(sqlite3.connect(db_path)) as con:
        rows = con.execute("SELECT chunk_id, payload FROM legacy_node_metadata").fetchall()
    assert len(rows) == 120
    for _cid, raw_payload in rows:
        parsed = json.loads(raw_payload)
        data = parsed["__data__"]
        assert "embedding" not in data
        assert "text_embedding" not in data
        assert "text" not in data
    # Stripping embeddings keeps sidecar metadata DB compact (< 1 MB for 120 chunks) and peak RAM modest
    assert db_path.stat().st_size < 1_000_000
    assert peak < 25 * 1024 * 1024

    # Search still returns fully hydrated TextNodes with original text & metadata
    hits = retriever.retrieve_scoped("Parseval identity")
    assert len(hits) > 0
    assert "Parseval identity" in hits[0].node.get_content()

    # Second open with `nodes` callback MUST hit read-only fast path ("loaded")!
    retriever2, _fp2 = ret_mod.open_node_retriever(
        storage_dir, top_k=5, nodes=lambda: index.docstore.docs.values(), force=False
    )
    assert retriever2.sidecar_state == "loaded"
    assert retriever2.index._read_only is True

    # Scoped index MUST NOT deep-copy nodes or duplicate embedding lists
    scoped = ret_mod._scoped_index(index, ("book_0.pdf",))
    assert scoped is not None
    sample_id = next(iter(scoped.docstore.docs))
    assert scoped.docstore.docs[sample_id] is index.docstore.docs[sample_id]
    assert (
        scoped.vector_store.data.embedding_dict[sample_id]
        is index.vector_store.data.embedding_dict[sample_id]
    )

    # Sidecar serialization MUST NOT mutate live node.embedding (thread-safety) and works on ImageNode
    from deeptutor.services.rag.chunk_types import ImageNode

    live_img = ImageNode(
        id_="img-1",
        text="Diagram caption",
        metadata={"document_key": "book_0.pdf", "page": 3},
        embedding=[0.25] * 64,
        text_embedding=[0.5] * 64,
        image_path="fig.png",
    )
    img_payload = ret_mod._sidecar_node_metadata_payload(live_img)
    assert live_img.embedding == [0.25] * 64
    assert live_img.text_embedding == [0.5] * 64
    assert "embedding" not in img_payload["__data__"]
    assert "text_embedding" not in img_payload["__data__"]
    assert img_payload["__data__"]["image_path"] == "fig.png"

    # Borrowed LexicalBM25Retriever wrapper MUST NOT destroy shared engine temp dir on close()
    engine = ret_mod.LexicalBM25Retriever(nodes[:5], top_k=2)
    try:
        shared_dir = Path(engine._temporary.name)
        wrapper = ret_mod.LexicalBM25Retriever((), top_k=2, engine=engine)
        wrapper.close()
        assert shared_dir.exists()
        assert len(engine.retrieve_scoped("Parseval")) > 0
    finally:
        engine.close()


@pytest.mark.asyncio
async def test_kb_preflight_and_pipeline_config_skip_retriever_preload_and_unblock_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.api.routers.knowledge import pipelines as kb_pipelines
    from deeptutor.services.rag import preflight as rag_preflight

    saved_retrievers = sys.modules.pop("deeptutor.services.rag.pipelines.native.retrievers", None)
    try:
        # 1. engine_preflight("native") must NOT import retrievers.py
        report = rag_preflight.engine_preflight("native")
        assert "deeptutor.services.rag.pipelines.native.retrievers" not in sys.modules
        bm25_check = next(c for c in report["checks"] if c["key"] == "bm25")
        assert bm25_check["ok"] is True

        # 2. get_llamaindex_pipeline_config() must NOT import retrievers.py
        cfg = await kb_pipelines.get_llamaindex_pipeline_config()
        assert "deeptutor.services.rag.pipelines.native.retrievers" not in sys.modules
        assert cfg["effective_retrieval_profile"] in {"hybrid", "vector"}

        # 3. Slow engine probe inside preflight must NOT block concurrent event-loop ticks
        import time

        def slow_preflight(_provider: str) -> dict[str, Any]:
            time.sleep(0.15)
            return {"ok": True, "checks": []}

        monkeypatch.setattr(rag_preflight, "engine_preflight", slow_preflight)
        ticks = 0

        async def ticker() -> None:
            nonlocal ticks
            for _ in range(5):
                await asyncio.sleep(0.02)
                ticks += 1

        preflight_res, _ = await asyncio.gather(
            kb_pipelines.get_rag_pipeline_preflight("native"),
            ticker(),
        )
        assert preflight_res == {"ok": True, "checks": []}
        assert ticks >= 4, f"Event loop was blocked during preflight (ticks={ticks})"
    finally:
        if saved_retrievers is not None:
            sys.modules["deeptutor.services.rag.pipelines.native.retrievers"] = saved_retrievers


def _make_wav(sample_rate: int, channels: int, num_frames: int = 160) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x01\x00" * num_frames * channels)
    return buf.getvalue()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("audio.wav", "audio/wav"),
        ("output.wav", "audio/wav"),
        ("transcoded_output.wav", "audio/x-wav"),
        ("../escape/output.wav", "audio/wav"),
        ("C:\\temp\\output.wav", "audio/wav"),
        ("recording.webm", "audio/webm"),
    ],
)
async def test_dashscope_same_path_wav_transcoding_uses_distinct_paths_and_y_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    filename: str,
    content_type: str,
) -> None:
    # Verify helper guarantees strictly distinct paths inside temp dir
    src, dst = _distinct_transcode_paths(tmp_path, filename=filename, content_type=content_type)
    assert src.resolve() != dst.resolve()
    assert src.parent.resolve() == tmp_path.resolve()
    assert dst.parent.resolve() == tmp_path.resolve()

    # Non-canonical stereo 44.1 kHz WAV (cannot bypass ffmpeg!)
    stereo_44k_wav = _make_wav(sample_rate=44100, channels=2)
    expected_16k_wav = pcm_to_wav(b"\x02\x00" * 80, sample_rate=16000)
    captured_cmds: list[tuple[str, ...]] = []

    async def fake_ffmpeg(*args: str, **_kwargs: Any) -> Any:
        captured_cmds.append(tuple(args))
        assert "-y" in args
        in_idx = args.index("-i") + 1
        in_path = Path(args[in_idx])
        out_path = Path(args[-1])
        # Core bug regression check: input and output paths must NEVER collide!
        assert in_path.resolve() != out_path.resolve()
        assert in_path.is_file()
        assert in_path.read_bytes() == stereo_44k_wav
        out_path.write_bytes(expected_16k_wav)

        class _Proc:
            returncode = 0

            async def communicate(self) -> tuple[bytes, bytes]:
                return b"", b""

            async def wait(self) -> int:
                return 0

            def kill(self) -> None:
                return None

        return _Proc()

    monkeypatch.setattr(
        "deeptutor.services.voice.audio.asyncio.create_subprocess_exec",
        fake_ffmpeg,
    )

    out = await DashScopeSTTAdapter()._prepare_wav(stereo_44k_wav, filename, content_type)
    assert out == expected_16k_wav
    assert len(captured_cmds) == 1

    # Canonical 16 kHz mono WAV still bypasses ffmpeg completely
    canonical_16k = _make_wav(sample_rate=16000, channels=1)
    assert await normalize_wav(canonical_16k, filename=filename, content_type=content_type) == canonical_16k
    assert len(captured_cmds) == 1
