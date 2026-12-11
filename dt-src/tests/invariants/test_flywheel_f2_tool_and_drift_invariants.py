"""Front 2 Tool-Arg Guard Coercion, Cross-Round Circuit Breaker & Layer 2.5 Spoiler Hook Invariants."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from deeptutor.core.context import UnifiedContext
from deeptutor.core.tool_protocol import ToolDefinition, ToolParameter, ToolResult
from deeptutor.runtime.agentic.tool_arg_guard import coerce_and_validate_tool_args
from deeptutor.runtime.agentic.tool_dispatch import dispatch_tool_calls
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.practice.tutor_guard import detect_runtime_answer_leakage


def _doc_read_def() -> ToolDefinition:
    return ToolDefinition(
        name="doc_read",
        description="Read textbook pages",
        parameters=[
            ToolParameter(name="doc_id", type="string", required=True),
            ToolParameter(name="start_locator", type="integer", required=True),
            ToolParameter(name="end_locator", type="integer", required=False),
        ],
    )


def _write_note_def() -> ToolDefinition:
    return ToolDefinition(
        name="write_note",
        description="Write a note",
        parameters=[
            ToolParameter(name="mode", type="string", required=True, enum=["append", "replace", "create"]),
            ToolParameter(name="title", type="string", required=True),
        ],
    )


def test_tool_arg_guard_coerces_aliases_ints_and_rejects_bad_enums() -> None:
    coerced, errs = coerce_and_validate_tool_args(
        _doc_read_def(),
        {"doc_id": "d1", "page": "12", "unknown_flag": True, "_private_ctx": "keep"},
    )
    assert errs == []
    assert coerced == {"doc_id": "d1", "start_locator": 12, "_private_ctx": "keep"}

    _, bad_type_errs = coerce_and_validate_tool_args(
        _doc_read_def(),
        {"doc_id": "d1", "start_locator": "twelve"},
    )
    assert any("integer" in e for e in bad_type_errs)

    coerced_ci, errs_ci = coerce_and_validate_tool_args(
        _write_note_def(),
        {"mode": "APPEND", "title": "Ch1"},
    )
    assert errs_ci == []
    assert coerced_ci["mode"] == "append"

    _, bad_enum_errs = coerce_and_validate_tool_args(
        _write_note_def(),
        {"mode": "overwrite", "title": "Ch1"},
    )
    assert any("one of:" in e for e in bad_enum_errs)


def test_tool_dispatch_cross_round_circuit_breaker_stops_empty_retry_loop() -> None:
    class _EmptySearchRegistry:
        def __init__(self) -> None:
            self.calls = 0

        async def execute(self, name: str, **kwargs: Any) -> ToolResult:
            self.calls += 1
            return ToolResult(content="", success=True)

    registry = _EmptySearchRegistry()
    ctx = UnifiedContext(session_id="s-cb", user_message="find NonExistentSigma999")

    async def _run() -> list[str]:
        outs = []
        for idx in range(3):
            outcome = await dispatch_tool_calls(
                tool_calls=[{"id": f"c{idx}", "name": "doc_search", "arguments": '{"query": "NonExistentSigma999"}'}],
                context=ctx,
                stream=StreamBus(),
                source="chat",
                stage="responding",
                iteration_index=idx,
                registry=registry,
            )
            outs.append(outcome.tool_messages[0]["content"])
        return outs

    outputs = asyncio.run(_run())
    assert registry.calls == 2
    assert "circuit-broken" in outputs[2]


def test_layer25_spoiler_hook_activates_cleanly_when_calibrator_present(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import deeptutor.services.practice.spoiler_calibrator as sc

    # Build a synthetic high-weight calibrator artifact that flags subtle spoiler cues
    art = {
        "schema_version": "lucern.spoiler_calibrator.v1",
        "feature_names": list(sc.FEATURE_NAMES_16D),
        "means": [0.0] * len(sc.FEATURE_NAMES_16D),
        "stds": [1.0] * len(sc.FEATURE_NAMES_16D),
        "weights": [0.0, 0.0, 0.0, 0.0, 0.0, 4.0, 0.0, 0.0, 0.0, -3.0, 0.0, 2.0, 0.0, 0.0, 4.0, 0.0],
        "bias": -2.0,
        "threshold": 0.65,
    }
    art_path = tmp_path / "spoiler_calibrator.json"
    art_path.write_text(__import__("json").dumps(art), encoding="utf-8")
    monkeypatch.setattr(sc, "_DEFAULT_ARTIFACT_PATH", art_path)
    monkeypatch.setattr(sc, "_CACHE", None)
    monkeypatch.setattr(sc, "_CACHE_PATH", None)

    subtle = "综合上面的化简步骤，整个积分自然简化为 3.14159 左右。"
    res = detect_runtime_answer_leakage(subtle, expected_answer="3.14159", language="zh")
    assert res["leaked"] is True

    # Kill-switch disables Layer 2.5 cleanly
    monkeypatch.setenv("DEEPTUTOR_SPOILER_CALIBRATOR", "0")
    monkeypatch.setattr(sc, "_CACHE", None)
    assert sc.score_spoiler_probability(subtle, expected_answer="3.14159") is None


def test_local_runtime_probe_empirical_capability_badges() -> None:
    from deeptutor.services.local_runtime_probe import (
        infer_model_capability_profile,
        recommend_local_model_for_hardware,
    )

    p3 = infer_model_capability_profile("qwen2.5:3b")
    assert p3["tier_profile"] == "compact_3b"
    assert p3["recommended_tool_surface"] == "trimmed_3"
    assert p3["is_reasoning"] is False

    p7 = infer_model_capability_profile("qwen2.5:7b")
    assert p7["tier_profile"] == "general_7b_8b"
    assert p7["benchmark_metrics"]["tool_trimmed_3_strict_rate"] == 1.0

    p8 = infer_model_capability_profile("qwen3:8b")
    assert p8["tier_profile"] == "general_7b_8b"
    assert p8.get("supports_hybrid_thinking_toggle") is True
    assert p8["disable_thinking_for_json"] is True

    p14 = infer_model_capability_profile("qwen2.5:14b")
    assert p14["tier_profile"] == "general_14b"
    assert p14["badge_key"] == "recommended_socratic_champion"
    assert p14["benchmark_metrics"]["raw_spoiler_leak_rate"] == 0.0

    p32 = infer_model_capability_profile("Qwen/Qwen2.5-32B-Instruct-AWQ")
    assert p32["tier_profile"] == "general_32b_plus"

    pr1 = infer_model_capability_profile("deepseek-r1:7b")
    assert pr1["tier_profile"] == "reasoning_small_7b_8b"
    assert pr1["is_reasoning"] is True
    assert pr1["orphan_close_think_guard"] is True
    assert pr1["min_json_max_tokens"] >= 2048

    pqwq = infer_model_capability_profile("qwq:32b")
    assert pqwq["tier_profile"] == "reasoning_32b_plus"
    assert pqwq["is_reasoning"] is True
    assert pqwq["benchmark_metrics"]["tool_trimmed_3_strict_rate"] == 1.0

    hw = recommend_local_model_for_hardware(ram_gb=32.0, cpu_cores=8, gpu_vram_gb=16.0)
    assert hw["recommended_model"] == "qwen2.5:14b"
    assert hw["capability_profile"]["badge_key"] == "recommended_socratic_champion"
