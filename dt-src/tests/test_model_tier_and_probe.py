"""Unit and contract tests for M10 ModelTierProfile (L1-L5), local runtime probes, and model router."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil
from typing import Any

import httpx
import pytest

from deeptutor.services.llm import capabilities as cap_mod
from deeptutor.services.llm import model_tier as mt_mod
from deeptutor.services.llm.local_concurrency import is_local_llm_target
from deeptutor.services.local_runtime_probe import (
    infer_model_capability_profile,
    probe_local_runtimes,
    validate_loopback_runtime_url,
)
from deeptutor.services.model_router import runtime as mr_runtime
from deeptutor.services.model_router.policy import Strategy


@pytest.fixture(autouse=True)
def _clean_catalog_and_hub_state():
    cap_mod.set_catalog_capability_overrides([])
    mt_mod.get_model_tier_circuit_breaker().reset()
    yield
    cap_mod.set_catalog_capability_overrides([])
    mt_mod.get_model_tier_circuit_breaker().reset()


def test_l4_tier_resolution_moe_sub7b_mid_frontier_and_unknown_local() -> None:
    # MoE active parameter parsing -> LOCAL_7B_14B
    qwen_moe = mt_mod.resolve_model_tier("ollama", "qwen3:30b-a3b")
    assert qwen_moe.tier == mt_mod.TIER_LOCAL
    assert qwen_moe.is_local_runtime is True

    mixtral_moe = mt_mod.resolve_model_tier("ollama", "mixtral:8x7b")
    assert mixtral_moe.tier == mt_mod.TIER_LOCAL

    # Sub-7B compact flag
    sub7b = mt_mod.resolve_model_tier("ollama", "qwen2.5:3b")
    assert sub7b.tier == mt_mod.TIER_LOCAL
    assert sub7b.is_compact_sub7b is True

    # Mid tier cloud models
    for binding, model in (
        ("openai", "gpt-4o-mini"),
        ("anthropic", "claude-haiku-4-5"),
        ("openai", "gemini-2.5-flash"),
        ("dashscope", "qwen-plus"),
        ("deepseek", "deepseek-chat"),
    ):
        prof = mt_mod.resolve_model_tier(binding, model)
        assert prof.tier == mt_mod.TIER_MID, f"Expected mid for {binding}/{model}, got {prof.tier}"

    # Frontier tier cloud models
    for binding, model in (
        ("openai", "gpt-5"),
        ("openai", "gpt-4.1"),
        ("anthropic", "claude-opus-4"),
        ("openai", "gemini-2.5-pro"),
        ("deepseek", "deepseek-reasoner"),
        ("openai", "glm-5"),
        ("minimax", "minimax-m3"),
    ):
        prof = mt_mod.resolve_model_tier(binding, model)
        assert prof.tier == mt_mod.TIER_FRONTIER, f"Expected frontier for {binding}/{model}, got {prof.tier}"

    # Unknown custom local model -> conservative LOCAL_7B_14B
    custom_local = mt_mod.resolve_model_tier(
        "custom",
        "my-custom-finetuned-model",
        base_url="http://127.0.0.1:11434/v1",
    )
    assert custom_local.tier == mt_mod.TIER_LOCAL
    assert custom_local.is_local_runtime is True


def test_l1_catalog_overrides_reasoning_tier_and_effective_capabilities() -> None:
    assert cap_mod.CATALOG_CAPABILITY_FIELDS.get("reasoning") == "has_reasoning"

    # effective_capabilities() returns strictly 3 keys and matches supports_tools()
    for binding, model in (
        ("ollama", "qwen2.5:7b"),
        ("ollama", "unknown-legacy-local-model"),
        ("openai", "gpt-4o"),
    ):
        eff = cap_mod.effective_capabilities(binding, model)
        assert set(eff.keys()) == {"tools", "vision", "json_output"}
        assert eff["tools"] is cap_mod.supports_tools(binding, model)

    # L1 catalog has_reasoning override & tier_override precedence
    cap_mod.set_catalog_capability_overrides(
        [("ollama", "qwen2.5:14b", {"reasoning": True, "tools": False})]
    )
    prof = mt_mod.resolve_model_tier(
        "ollama",
        "qwen2.5:14b",
        metadata={"tier_override": "frontier"},
    )
    assert prof.is_reasoning is True
    assert prof.tier == mt_mod.TIER_FRONTIER
    assert prof.tool_surface == "json_only"
    assert prof.source == "L1_catalog_override"

    # Explicitly overriding reasoning=False turns off reasoning on a reasoning model
    cap_mod.set_catalog_capability_overrides(
        [("ollama", "deepseek-r1:14b", {"reasoning": False})]
    )
    prof_off = mt_mod.resolve_model_tier("ollama", "deepseek-r1:14b")
    assert prof_off.is_reasoning is False
    assert prof_off.orphan_close_think_guard is False
    assert prof_off.source == "L1_catalog_override"


def test_l2_model_hub_capabilities_sha256_and_tamper_oversize_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src_hub = Path(r"D:\Lucern-Dev-Forge\gpu_runs\f2_stress\model_hub_capabilities.json")
    hub_copy = tmp_path / "model_hub_capabilities.json"
    if src_hub.is_file():
        shutil.copyfile(src_hub, hub_copy)
    else:
        payload: dict[str, Any] = {
            "schema_version": "lucern.model_hub_capabilities.v1",
            "generated_at_utc": "2026-12-01T00:00:00Z",
            "trained_git_rev": "test",
            "source_waves": {},
            "models_count": 1,
            "global_empirical_findings": {"orphan_close_think_models": ["deepseek-r1-qwen-7b"]},
            "models": {
                "deepseek-r1-qwen-7b": {
                    "model": "deepseek-ai/DeepSeek-R1-Distill-Qwen-7B",
                    "is_reasoning": True,
                    "metrics": {"orphan_close_think_rate": 0.97},
                    "recommended_guards": {
                        "strip_orphan_close_think": True,
                        "force_disable_thinking_on_json": True,
                    },
                }
            },
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        payload["sha256"] = hashlib.sha256(canonical).hexdigest()
        hub_copy.write_text(json.dumps(payload), encoding="utf-8")

    # Verified load succeeds
    loaded = mt_mod.load_model_hub_capabilities(hub_copy)
    assert loaded is not None
    assert loaded["schema_version"] == "lucern.model_hub_capabilities.v1"

    # Point default hub path to verified copy -> resolve_model_tier & infer_model_capability_profile use L2
    monkeypatch.setattr(mt_mod, "_DEFAULT_HUB_PATH", hub_copy)
    prof = mt_mod.resolve_model_tier("ollama", "deepseek-r1:7b")
    assert prof.source == "L2_model_hub"
    assert prof.is_reasoning is True

    inferred = infer_model_capability_profile("deepseek-r1:7b", parameter_size="7B")
    assert inferred.get("benchmark_source") == "model_hub_capabilities_v1"

    # Tampered SHA256 -> clean None fallback (no exception)
    tampered = json.loads(hub_copy.read_text(encoding="utf-8"))
    tampered["models_count"] = 999
    tampered_path = tmp_path / "tampered_hub.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    assert mt_mod.load_model_hub_capabilities(tampered_path) is None

    # > 51,200 B -> clean None fallback
    oversize_path = tmp_path / "oversize_hub.json"
    oversize_path.write_bytes(b"{" + b" " * 51_210 + b"}")
    assert mt_mod.load_model_hub_capabilities(oversize_path) is None


def test_l3_probe_lmstudio_vllm_llamacpp_offline_and_ssrf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # SSRF non-loopback rejection
    for bad_url in (
        "http://169.254.169.254/latest",
        "http://192.168.1.50:11434",
        "https://evil.example.com:8000/v1",
        "ftp://127.0.0.1:8000",
        "http://user:pass@127.0.0.1:8000",
    ):
        with pytest.raises(ValueError):
            validate_loopback_runtime_url(bad_url, "http://127.0.0.1:11434")

    # 1. Offline -> only {ollama, lmstudio} and 3 steps preserved
    def _offline_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    orig_client = httpx.AsyncClient

    def _make_patched_client(handler):
        transport = httpx.MockTransport(handler)

        def _patched(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
            kwargs["transport"] = transport
            return orig_client(*args, **kwargs)

        return _patched

    monkeypatch.setattr("deeptutor.services.local_runtime_probe.httpx.AsyncClient", _make_patched_client(_offline_handler))
    offline_res = asyncio.run(probe_local_runtimes())
    assert offline_res["detected_any"] is False
    assert [rt["id"] for rt in offline_res["runtimes"]] == ["ollama", "lmstudio"]
    assert offline_res["runtimes"][1]["binding"] == "lm_studio"
    assert len(offline_res["steps"]) == 3

    # 2. Online LM Studio + vLLM (8000) + llama.cpp (8080) loopback probes
    def _online_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if ":1234/v1/models" in url:
            return httpx.Response(200, json={"data": [{"id": "qwen2.5-7b-instruct", "max_model_len": 16384}]})
        if ":8000/v1/models" in url:
            return httpx.Response(200, json={"data": [{"id": "Qwen/Qwen3-8B", "max_model_len": 32768}]})
        if ":8080/v1/models" in url:
            return httpx.Response(200, json={"data": [{"id": "llama-3.1-8b.gguf", "meta": {"n_ctx_train": 8192}}]})
        return httpx.Response(404)

    monkeypatch.setattr("deeptutor.services.local_runtime_probe.httpx.AsyncClient", _make_patched_client(_online_handler))
    online_res = asyncio.run(probe_local_runtimes())
    assert online_res["detected_any"] is True
    by_id = {rt["id"]: rt for rt in online_res["runtimes"]}
    assert by_id["lmstudio"]["binding"] == "lm_studio"
    assert by_id["vllm"]["binding"] == "vllm"
    assert by_id["vllm"]["reachable"] is True
    assert by_id["llamacpp"]["binding"] == "llama_cpp"
    assert by_id["llamacpp"]["reachable"] is True
    assert {s["id"] for s in online_res["steps"]} >= {"probe-ollama", "probe-lmstudio", "probe-vllm", "probe-llamacpp", "classify-slots"}


def test_l3_cross_runtime_vision_model_fallback_and_default_hub_loads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hub = mt_mod.load_model_hub_capabilities()
    assert hub is not None
    assert hub["schema_version"] in {
        "lucern.model_hub_capabilities.v1",
        "lucern.model_hub_capabilities.v2",
        "lucern.model_hub_capabilities.v3",
    }
    assert "lucern-tutor-4b-v1" in hub["models"]
    assert "lucern-vl-8b-v1" in hub["models"]
    assert hub["models"]["lucern-vl-8b-v2"]["status"] == "FAILED"
    assert hub["models"]["lucern-vl-8b-v2"]["release"] == "UNVERIFIED"

    orig_client = httpx.AsyncClient

    def _cross_runtime_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if ":11434/api/tags" in url:
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "qwen2.5:7b", "size": 4_000_000_000, "details": {"parameter_size": "7B"}},
                    ]
                },
            )
        if ":11434/api/ps" in url:
            return httpx.Response(200, json={"models": []})
        if ":11434/api/show" in url:
            return httpx.Response(
                200,
                json={"capabilities": ["completion"], "model_info": {"qwen2.context_length": 32768}},
            )
        if ":8080/v1/models" in url:
            return httpx.Response(
                200,
                json={"data": [{"id": "lucern-vl-8b-v1", "meta": {"n_ctx_train": 8192}}]},
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(_cross_runtime_handler)

    def _patched_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return orig_client(*args, **kwargs)

    monkeypatch.setattr("deeptutor.services.local_runtime_probe.httpx.AsyncClient", _patched_client)
    res = asyncio.run(probe_local_runtimes())
    assert res["detected_any"] is True
    rec = res["recommended"]
    assert rec["runtime"] == "ollama"
    assert rec["chat_model"] == "qwen2.5:7b"
    assert rec["vision_model"] == "lucern-vl-8b-v1"
    assert rec["vision_runtime"] == "llamacpp"
    assert rec["vision_binding"] == "llama_cpp"


def test_model_router_is_local_and_policy_invoked_on_explicit_and_single(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # is_local_llm_target covers all local bindings + loopback custom
    for b in ("ollama", "lm_studio", "llama_cpp", "vllm", "lemonade", "ovms"):
        assert is_local_llm_target(b, None) is True
    assert is_local_llm_target("custom", "http://127.0.0.1:8000/v1") is True
    assert is_local_llm_target("openai", "https://api.openai.com/v1") is False

    @dataclass
    class _Cfg:
        binding: str
        model: str
        base_url: str | None = None
        effective_url: str | None = None
        profile_id: str | None = None
        model_id: str | None = None
        max_tokens: int = 512
        reasoning_effort: str | None = None
        metadata: dict[str, Any] | None = None

    monkeypatch.setattr(
        "deeptutor.services.onboarding.trial_quota.invoke_with_trial_quota",
        lambda cfg, invoke, raw_cfg: invoke(cfg),
    )

    policy_calls: list[str] = []
    orig_apply = mr_runtime.apply_model_capability_policy

    def _spy_apply(config, *, task_kind: str = ""):
        policy_calls.append(f"{config.model}:{task_kind}")
        return orig_apply(config, task_kind=task_kind)

    monkeypatch.setattr(mr_runtime, "apply_model_capability_policy", _spy_apply)

    seen_configs: list[Any] = []

    async def _invoke(cfg):
        seen_configs.append(cfg)
        return "ok"

    # 1. explicit branch (profile_id=None, model_id=None)
    cfg_explicit = _Cfg(binding="ollama", model="deepseek-r1:14b", max_tokens=512)
    with mr_runtime.call_attribution_scope(task_kind="json_extract"):
        res1 = asyncio.run(mr_runtime.run_routed(cfg_explicit, _invoke))
    assert res1 == "ok"
    assert len(policy_calls) == 1
    assert seen_configs[-1].max_tokens >= 2048

    # 2. Strategy.SINGLE branch
    monkeypatch.setattr(mr_runtime, "get_policy", lambda: {"strategy": "single", "models": [], "tasks": {}})
    monkeypatch.setattr(mr_runtime, "_level", lambda: 0)
    monkeypatch.setattr("deeptutor.multi_user.context.current_account_id", lambda: "acct_1")
    monkeypatch.setattr("deeptutor.multi_user.model_access.apply_allowed_llm_selection", lambda sel: sel)
    cfg_single = _Cfg(
        binding="vllm",
        model="deepseek-r1:14b",
        profile_id="prof1",
        model_id="mod1",
        max_tokens=512,
    )
    with mr_runtime.call_attribution_scope(task_kind="quiz_grade"):
        res2 = asyncio.run(mr_runtime.run_routed(cfg_single, _invoke))
    assert res2 == "ok"
    assert len(policy_calls) == 2
    assert seen_configs[-1].max_tokens >= 2048


def test_l5_model_tier_circuit_breaker_demotion_and_half_open_recovery() -> None:
    now = [1000.0]
    breaker = mt_mod.ModelTierCircuitBreaker(
        window_size=5,
        ttl_seconds=1800.0,
        clock=lambda: now[0],
    )

    # 1. 2 consecutive failures -> demote 1 tier (frontier -> mid)
    breaker.record("openai", "https://api.openai.com/v1", "gpt-5", success=False)
    tier1, dem1, half1 = breaker.resolve_effective_tier("openai", "https://api.openai.com/v1", "gpt-5", mt_mod.TIER_FRONTIER)
    assert tier1 == mt_mod.TIER_FRONTIER and dem1 is None and half1 is False

    breaker.record("openai", "https://api.openai.com/v1", "gpt-5", success=False)
    tier2, dem2, half2 = breaker.resolve_effective_tier("openai", "https://api.openai.com/v1", "gpt-5", mt_mod.TIER_FRONTIER)
    assert tier2 == mt_mod.TIER_MID and dem2 == mt_mod.TIER_FRONTIER and half2 is False

    # 2. 30m TTL elapsed -> half-open trial probe
    now[0] += 1800.0
    tier3, dem3, half3 = breaker.resolve_effective_tier("openai", "https://api.openai.com/v1", "gpt-5", mt_mod.TIER_FRONTIER)
    assert tier3 == mt_mod.TIER_FRONTIER and dem3 is None and half3 is True

    # Success on half-open closes the circuit
    breaker.record("openai", "https://api.openai.com/v1", "gpt-5", success=True)
    tier4, dem4, half4 = breaker.resolve_effective_tier("openai", "https://api.openai.com/v1", "gpt-5", mt_mod.TIER_FRONTIER)
    assert tier4 == mt_mod.TIER_FRONTIER and dem4 is None and half4 is False

    # 3. >= 40% failure/truncation rate in N=5 window (non-consecutive) -> demotes 1 tier
    key_m = "qwen-plus"
    breaker.record("dashscope", None, key_m, success=False)
    breaker.record("dashscope", None, key_m, success=True)
    breaker.record("dashscope", None, key_m, success=True)
    breaker.record("dashscope", None, key_m, success=True)
    breaker.record("dashscope", None, key_m, success=False)
    tier_w, dem_w, _ = breaker.resolve_effective_tier("dashscope", None, key_m, mt_mod.TIER_MID)
    assert tier_w == mt_mod.TIER_LOCAL and dem_w == mt_mod.TIER_MID

    # Also >= 40% truncation rate in N=5 window -> demotes 1 tier
    key_t = "qwen-turbo"
    breaker.record("dashscope", None, key_t, success=True, truncated=True)
    breaker.record("dashscope", None, key_t, success=True)
    breaker.record("dashscope", None, key_t, success=True)
    breaker.record("dashscope", None, key_t, success=True)
    breaker.record("dashscope", None, key_t, success=True, truncated=True)
    tier_t, dem_t, _ = breaker.resolve_effective_tier("dashscope", None, key_t, mt_mod.TIER_MID)
    assert tier_t == mt_mod.TIER_LOCAL and dem_t == mt_mod.TIER_MID


def test_gemini4_and_deepseek_v4_tier_and_medium_reasoning_floor() -> None:
    for model in ("gemini-4-neon", "gemini-4-hydrogen"):
        prof = mt_mod.resolve_model_tier("gemini", model)
        assert prof.tier == mt_mod.TIER_FRONTIER
        assert prof.is_reasoning is True
        assert prof.is_local_runtime is False
        assert prof.orphan_close_think_guard is False
        assert prof.disable_thinking_for_json is False
        assert mt_mod.ThinkBudgetPolicy.lowest_non_thinking_effort("gemini", model) == "medium"
        assert (
            mt_mod.ThinkBudgetPolicy.resolve_auto_reasoning_effort(
                "What is p-value?", binding="gemini", model=model, explicit_effort="low"
            )
            == "medium"
        )
        decision = mt_mod.ThinkBudgetPolicy.resolve_turn_budget(
            "画个交互图演示阻尼振动",
            binding="gemini",
            model=model,
            task_mode="heavy_tool",
            requested_max_tokens=3200,
        )
        assert decision.max_tokens >= 8192
        assert decision.reasoning_effort in {"medium", "high"}

    ds_prof = mt_mod.resolve_model_tier("siliconflow", "deepseek-ai/DeepSeek-V4.1-flash")
    assert ds_prof.tier == mt_mod.TIER_MID
    assert ds_prof.is_reasoning is True
    assert ds_prof.is_local_runtime is False
    assert ds_prof.orphan_close_think_guard is False
    assert ds_prof.disable_thinking_for_json is False
    assert (
        mt_mod.ThinkBudgetPolicy.lowest_non_thinking_effort(
            "siliconflow", "deepseek-ai/DeepSeek-V4.1-flash"
        )
        == "medium"
    )
    ds_decision = mt_mod.ThinkBudgetPolicy.resolve_turn_budget(
        "生成阻尼振动交互图解",
        binding="siliconflow",
        model="deepseek-ai/DeepSeek-V4.1-flash",
        task_mode="heavy_tool",
        requested_max_tokens=3200,
    )
    assert ds_decision.max_tokens >= 8192
    assert ds_decision.reasoning_effort in {"medium", "high"}

    # Other cloud native-reasoning models must not hold back visible tokens either,
    # whereas local Ollama/vLLM reasoning models keep orphan_close_think_guard=True.
    for binding, model in (
        ("openai", "o3-mini"),
        ("openai", "o4-mini"),
        ("deepseek", "deepseek-reasoner"),
    ):
        cloud_prof = mt_mod.resolve_model_tier(binding, model)
        assert cloud_prof.is_reasoning is True
        assert cloud_prof.orphan_close_think_guard is False

    for binding, model in (
        ("ollama", "deepseek-r1:14b"),
        ("vllm", "deepseek-r1:7b"),
        ("ollama", "qwq:32b"),
    ):
        local_prof = mt_mod.resolve_model_tier(binding, model)
        assert local_prof.is_reasoning is True
        assert local_prof.is_local_runtime is True
        assert local_prof.orphan_close_think_guard is True
