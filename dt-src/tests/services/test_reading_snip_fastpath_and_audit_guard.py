from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from deeptutor.agents.loop.agent_loop import AgentLoop
from deeptutor.agents.loop.deterministic_audit import (
    AuditViolation,
    Tier0AuditResult,
    TurnEvidenceLedger,
    get_evidence_ledger,
    run_tier0_audit,
    run_tier1_fast_check,
)
from deeptutor.agents.loop.pipeline import (
    _SNIP_FAST_SOLVE_CONSTRAINTS_ZH,
    AgenticLoopPipeline,
    _is_generic_reading_snip_turn,
)
from deeptutor.api.routers import reading_general_ext_routes
from deeptutor.core.context import Attachment, UnifiedContext
from deeptutor.core.turn_request import TurnRequest
from deeptutor.runtime.stream_bus import StreamBus


def _make_snip_context(
    *,
    message: str = "请直接解析并分步讲解我截图的这部分内容。",
    auto_reading_action: bool = True,
    attachment_id: str = "att_snip_1",
) -> UnifiedContext:
    return UnifiedContext(
        session_id="sess_snip",
        user_message=message,
        language="zh",
        knowledge_bases=["linear_algebra_kb"],
        attachments=[
            Attachment(
                id=attachment_id,
                type="image",
                mime_type="image/png",
                base64="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
            )
        ],
        metadata={
            "auto_reading_action": auto_reading_action,
            "reading_material_id": "mat_1",
            "reading_locator": 3,
        },
    )


def _dummy_pipeline(language: str = "zh") -> AgenticLoopPipeline:
    p = AgenticLoopPipeline.__new__(AgenticLoopPipeline)
    p.language = language
    p.event_source = "tutor"
    p.event_stage = "solve"
    p.binding = "openai"
    p.model = "gpt-5"
    p.llm_config = None
    p.capability_ids = ()
    p.capabilities = ()
    p._context_providers = ()
    p._t = lambda _k, default="", **_kw: default
    return p


@pytest.mark.asyncio
async def test_reading_snip_fastpath_skips_kb_seed_and_injects_constraints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx_snip = _make_snip_context(
        message="请结合第 3 页的框选截图，详细讲解其中的公式推导、图表含义或题目解法。"
    )
    assert _is_generic_reading_snip_turn(ctx_snip) is True
    assert (
        _is_generic_reading_snip_turn(
            _make_snip_context(
                message="Provide a faithful academic translation of the selected region on page 3, preserving all mathematical formulas, notation, and key technical terms."
            )
        )
        is True
    )

    # Cross-chapter cue keeps full KB seed search enabled
    ctx_cross = _make_snip_context(message="请结合上一章和第 12 页的公式对比讲解这张截图。")
    assert _is_generic_reading_snip_turn(ctx_cross) is False

    # rv-* viewport image without user snip is NOT treated as generic snip fast-path
    ctx_viewport = _make_snip_context(attachment_id="rv-page-3")
    assert _is_generic_reading_snip_turn(ctx_viewport) is False

    pipeline = _dummy_pipeline(language="zh")
    search_mock = AsyncMock(
        side_effect=AssertionError("KB search must be skipped on snip fastpath")
    )
    monkeypatch.setattr(pipeline, "_seed_search_one_kb", search_mock, raising=False)

    stream = StreamBus()
    seed_block = await pipeline._retrieve_kb_seed_block(ctx_snip, stream)
    assert seed_block == ""
    assert ctx_snip.extension("kb_lookup").get("skipped_reason") == "reading_snip_fastpath"
    assert search_mock.call_count == 0

    # Prompt constraints are injected into the final user message inside _build_loop_messages
    pipeline._runtime_snapshots = {}
    pipeline._prompts = {}
    pipeline._prompt_assembler = SimpleNamespace(
        user_message=lambda *, context, kb_seed="": context.user_message
    )
    monkeypatch.setattr(pipeline, "_build_system_prompt", lambda *_a, **_kw: "SYS")
    monkeypatch.setattr(pipeline, "_prepare_messages_with_attachments", lambda msgs, _ctx: msgs)
    messages = pipeline._build_loop_messages(
        context=ctx_snip,
        enabled_tools=[],
        kb_seed="",
    )
    user_msgs = [m for m in messages if m.get("role") == "user"]
    assert user_msgs
    final_user_content = str(user_msgs[-1]["content"])
    assert _SNIP_FAST_SOLVE_CONSTRAINTS_ZH in final_user_content


def _build_breakdown_prompt(ctx, monkeypatch, locale="zh"):
    pipeline = _dummy_pipeline()
    pipeline.language = locale
    pipeline._runtime_snapshots = {}
    pipeline._prompts = {}
    pipeline._prompt_assembler = SimpleNamespace(
        user_message=lambda *, context, kb_seed="": context.user_message
    )
    monkeypatch.setattr(pipeline, "_build_system_prompt", lambda *_a, **_kw: "SYS")
    monkeypatch.setattr(pipeline, "_prepare_messages_with_attachments", lambda msgs, _ctx: msgs)
    messages = pipeline._build_loop_messages(context=ctx, enabled_tools=[], kb_seed="")
    prompt = str([m for m in messages if m.get("role") == "user"][-1]["content"])
    return pipeline, prompt


@pytest.mark.asyncio
@pytest.mark.parametrize("use_image", [True, False])
async def test_breakdown_uses_only_the_supplied_crop_or_selection(monkeypatch, use_image):
    from deeptutor.capabilities.reading.capability import ReadingCapability

    ctx = _make_snip_context(message="拆解我选中的这道题。")
    ctx.metadata["reading_breakdown"] = "selection"
    ctx.metadata["reading_viewport"] = {"locator": 3, "selection": "[p.3]" if use_image else "f(x)"}
    if not use_image:
        ctx.attachments = []
    cap = ReadingCapability()
    assert cap.skip_kb_seed(ctx)
    assert await cap.pre_loop(ctx, AsyncMock()) is None
    pipeline, prompt = _build_breakdown_prompt(ctx, monkeypatch)
    assert _SNIP_FAST_SOLVE_CONSTRAINTS_ZH not in prompt
    assert "选区" in prompt and "第一步" in prompt
    assert "原式" in prompt and "尚未" in prompt and "A−(B+C)" in prompt
    assert pipeline._compose_enabled_tools(ctx) == []
    assert "3x + 2" not in prompt
    ctx.metadata.pop("reading_breakdown")
    assert not cap.skip_kb_seed(ctx)


@pytest.mark.parametrize("locale", ["zh", "en"])
def test_unit_breakdown_stays_on_the_prefetched_page_or_section(monkeypatch, locale):
    ctx = _make_snip_context(message="拆解本页的第一道题。")
    ctx.metadata["reading_breakdown"] = "unit"
    ctx.attachments = []
    ctx.metadata["reading_viewport"] = {"locator": 2, "selection": "Find the derivative of x^3."}
    pipeline, prompt = _build_breakdown_prompt(ctx, monkeypatch, locale)
    assert ("本页" if locale == "zh" else "this page") in prompt
    assert ("易错" if locale == "zh" else "pitfall") in prompt
    assert ("留空" if locale == "zh" else "unanswered") in prompt
    assert "A−(B+C)" in prompt
    assert pipeline._compose_enabled_tools(ctx) == []


def test_tier0_audit_suppresses_low_confidence_for_read_pages_and_snip_image() -> None:
    claim_answer = (
        "根据式 (2.3) 的定义与矩阵相似对角化定理，任意 n 阶实对称矩阵 A 的特征多项式 "
        "f(λ) = det(λI - A) 在实数域上必有 n 个实特征值（计代数重数），并且属于不同特征值的特征向量彼此正交。"
        "在实际计算过程中，可以先分别求解各特征值对应的齐次线性方程组基础解系，再对同一重特征值的特征向量组执行施密特正交化并单位化，"
        "最终拼装成正交矩阵 Q，使得 Q^T A Q 化为以特征值为对角元的对角标准形，同时二次型的正惯性指数与负惯性指数完全由特征值符号决定。"
    )
    assert len(claim_answer.strip()) >= 200

    # Low retrieval confidence (<0.35), >=200 chars, specific claim, no read_page_texts, no snip image
    ledger_empty = TurnEvidenceLedger(retrieval_confidence=0.2)
    ledger_empty.record_pages("book1", [1], texts=())
    res_uncited = run_tier0_audit(claim_answer, ledger_empty, has_grounding=True)
    assert any(v.code == "low_confidence_specific_claim" for v in res_uncited.violations)

    # With has_user_snip_image=True and zero invalid pages -> suppressed
    res_snip = run_tier0_audit(
        claim_answer,
        ledger_empty,
        has_grounding=True,
        has_user_snip_image=True,
    )
    assert res_snip.passed is True
    assert not any(v.code == "low_confidence_specific_claim" for v in res_snip.violations)

    # With ledger.has_snip_image=True -> suppressed
    ledger_snip = TurnEvidenceLedger(has_snip_image=True, retrieval_confidence=0.2)
    ledger_snip.record_pages("book1", [1], texts=())
    assert run_tier0_audit(claim_answer, ledger_snip, has_grounding=True).passed is True

    # With non-empty read_page_texts -> suppressed
    ledger_text = TurnEvidenceLedger(retrieval_confidence=0.2)
    ledger_text.record_pages("book1", [2], texts=("第二页原文包含矩阵特征值定义",))
    assert run_tier0_audit(claim_answer, ledger_text, has_grounding=True).passed is True

    # Hard violation (fabricated [p.99]) STILL fires even with user snip image
    bad_page_answer = claim_answer + " 详见 [p.99]。"
    res_hard = run_tier0_audit(
        bad_page_answer,
        ledger_empty,
        has_grounding=True,
        has_user_snip_image=True,
    )
    assert res_hard.has_hard_violation is True
    assert 99 in res_hard.invalid_pages


@pytest.mark.asyncio
async def test_tier1_fast_check_returns_none_on_soft_timeout_and_tier2_blocks_strict_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger = TurnEvidenceLedger()
    stream = StreamBus()
    emitted: list[object] = []
    orig_emit = stream.emit

    async def _capture(event):
        emitted.append(event)
        return await orig_emit(event)

    monkeypatch.setattr(stream, "emit", _capture)

    # Soft-only Tier-0 failure + LLM timeout (returns None) -> must return None and emit nothing
    soft_tier0 = Tier0AuditResult(
        passed=False,
        has_hard_violation=False,
        has_soft_signal=True,
        violations=(
            AuditViolation(
                code="low_confidence_specific_claim",
                severity="soft",
                message="Unverified formula claim",
            ),
        ),
        invalid_pages=(),
        allowed_pages=(),
        elapsed_ms=1,
    )
    monkeypatch.setattr(
        "deeptutor.agents.loop.deterministic_audit._invoke_fast_check_llm",
        AsyncMock(return_value=None),
    )
    obs_soft = await run_tier1_fast_check(
        "根据式 (1) 得 x=2",
        ledger,
        soft_tier0,
        context=UnifiedContext(session_id="sess_audit", user_message="hi"),
        stream=stream,
        source="tutor",
        stage="solve",
        can_strict_retry=True,
    )
    assert obs_soft is None
    assert emitted == []

    # AgentLoop in tier2_strict_blocking mode emits grounding_correction with can_strict_retry=False
    ctx_hard = UnifiedContext(
        session_id="sess_t2",
        user_message="解释第 1 页",
        knowledge_bases=["kb1"],
    )
    loop_ledger = get_evidence_ledger(ctx_hard)
    loop_ledger.record_pages("kb1", [1], texts=("第 1 页正文",))

    t2_stream = StreamBus()
    t2_emitted: list[object] = []

    async def _capture_t2(event):
        t2_emitted.append(event)

    monkeypatch.setattr(t2_stream, "emit", _capture_t2)

    loop = AgentLoop.__new__(AgentLoop)
    loop.context = ctx_hard
    loop.stream = t2_stream
    loop.source = "tutor"
    loop.stage = "solve"
    loop.pipeline = _dummy_pipeline("zh")
    loop._review_mode = "tier2_strict_blocking"

    await loop._run_post_answer_audit(answer_text="详见 [p.88] 的证明。")
    assert len(t2_emitted) == 1
    meta = getattr(t2_emitted[0], "metadata", {})
    assert meta["trace_kind"] == "grounding_correction"
    assert meta["can_strict_retry"] is False
    assert 88 in meta["invalid_pages"]


def test_turn_request_guidance_policy_and_ocr_blocks_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    req = TurnRequest(content="请帮我讲一下这题", guidance_policy="direct_walkthrough")
    assert req.guidance_policy == "direct_walkthrough"

    with pytest.raises(ValidationError):
        TurnRequest(content="hi", unexpected_extra_field=123)  # type: ignore[call-arg]

    # Test GET /api/reading/materials/{material_id}/pages/{locator}/ocr-blocks
    fake_store = SimpleNamespace(manifest=lambda _mid: SimpleNamespace(source_hash="deadbeef1234"))
    fake_reading_mod = SimpleNamespace(
        assert_learning_material=lambda _mid: None,
        _store=lambda: fake_store,
        _http_error=lambda exc: exc,
    )
    monkeypatch.setattr(reading_general_ext_routes, "_reading", lambda: fake_reading_mod)
    monkeypatch.setattr(
        "deeptutor.services.parsing.cache.lookup_best_ready",
        lambda _digest: tmp_path,
    )
    monkeypatch.setattr(
        "deeptutor.services.parsing.cache.load_ir",
        lambda _workdir: (
            None,
            [
                # page_idx == 1 corresponds to locator == 2; bbox out-of-range gets clamped [0, 1000]
                {"page_idx": 1, "text": "第二页公式 y = ax^2", "bbox": [-10, 50, 1020, 200]},
                {"page_idx": 0, "text": "第一页干扰内容", "bbox": [10, 10, 100, 100]},
                {"page_idx": 1, "text": "", "bbox": [10, 10, 100, 100]},
            ],
            None,
        ),
    )

    app = FastAPI()
    app.include_router(reading_general_ext_routes.router, prefix="/api/reading")
    client = TestClient(app)

    resp = client.get("/api/reading/materials/mat_1/pages/2/ocr-blocks")
    assert resp.status_code == 200
    data = resp.json()
    assert data["material_id"] == "mat_1"
    assert data["locator"] == 2
    assert data["blocks"] == [{"text": "第二页公式 y = ax^2", "bbox": [0.0, 50.0, 1000.0, 200.0]}]

    bad_loc = client.get("/api/reading/materials/mat_1/pages/0/ocr-blocks")
    assert bad_loc.status_code == 400
