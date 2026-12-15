"""End-to-end regression tests for P1-A (new-upload reading grounding & quick_check microcards)
and P1-B (current-viewport physical-page whitelist & friendly grounding review notices).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.answer_review import (
    extract_physical_page_from_source,
    format_grounding_review_summary,
    sanitize_grounding_review_summary,
    sync_turn_evidence_ledger,
)
from deeptutor.agents.loop.deterministic_audit import get_evidence_ledger, run_tier0_audit
from deeptutor.capabilities.reading import MATERIAL_ID_KEY, VIEWPORT_KEY, ReadingCapability
from deeptutor.capabilities.reading.capability import MODE_KEY
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.core.tool_protocol import ToolResult
from deeptutor.reading import OutlineEntry, ReadingStore
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.cognition.microcard_gating import (
    build_microcards_runtime_hint,
    extract_teaching_microcards,
    has_explicit_quick_check_request,
    resolve_microcards_gate,
)
from deeptutor.services.path_service import PathService
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager


@pytest.fixture
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    home = tmp_path / "home"
    ws = tmp_path / "workspace"
    home.mkdir(parents=True, exist_ok=True)
    ws.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_WORKSPACE_ROOT", str(ws))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    yield tmp_path
    PathService.reset_instance()


def _llm_chunk(*, content: str | None = None, finish_reason: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(content=content, tool_calls=None),
                finish_reason=finish_reason,
            )
        ]
    )


async def _async_stream(chunks: list[SimpleNamespace]):
    for chunk in chunks:
        yield chunk


class _ScriptedClient:
    def __init__(self, responses: list[list[SimpleNamespace]]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

        class _Completions:
            def __init__(self, outer: _ScriptedClient) -> None:
                self._outer = outer

            async def create(self, **kwargs: Any):
                self._outer.calls.append({**kwargs, "messages": list(kwargs.get("messages") or [])})
                if not self._outer._responses:
                    raise RuntimeError("Scripted LLM responses exhausted")
                return _async_stream(self._outer._responses.pop(0))

        self.chat = SimpleNamespace(completions=_Completions(self))


class _MinimalRegistry:
    def __init__(
        self,
        *,
        rag_metadata: dict[str, Any] | None = None,
        rag_sources: list[dict[str, Any]] | None = None,
    ) -> None:
        self.executed: list[dict[str, Any]] = []
        self._rag_metadata = rag_metadata if rag_metadata is not None else {"content": ""}
        self._rag_sources = list(rag_sources or [])

    def deferred_tools(self) -> list[Any]:
        return []

    def build_prompt_text(self, *_args: Any, **_kwargs: Any) -> str:
        return "- read_material: read pages\n- search_material: search pages\n- rag: search kb"

    def build_openai_schemas(self, enabled_tools: list[str]) -> list[dict[str, Any]]:
        schemas = []
        for name in enabled_tools:
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": f"Tool {name}",
                        "parameters": {"type": "object", "properties": {}},
                    },
                }
            )
        return schemas

    async def execute(self, name: str, **kwargs: Any) -> ToolResult:
        self.executed.append({"name": name, "kwargs": kwargs})
        if name == "rag":
            return ToolResult(
                content=str(self._rag_metadata.get("content") or ""),
                sources=list(self._rag_sources),
                metadata=dict(self._rag_metadata),
            )
        return ToolResult(content="", metadata={})


async def _collect_bus(bus: StreamBus) -> tuple[list[StreamEvent], asyncio.Task[Any]]:
    events: list[StreamEvent] = []

    async def _drain() -> None:
        async for ev in bus.subscribe():
            events.append(ev)

    task = asyncio.create_task(_drain())
    await asyncio.sleep(0)
    return events, task


def _make_pipeline(
    monkeypatch: pytest.MonkeyPatch,
    registry: _MinimalRegistry,
    client: _ScriptedClient,
    *,
    language: str = "zh",
    enabled_tools: list[str] | None = None,
) -> AgenticChatPipeline:
    monkeypatch.setattr(
        "deeptutor.services.session.context_builder.count_tokens",
        lambda text: (len(text) + 3) // 4,
    )
    monkeypatch.setattr(
        "deeptutor.agents.loop.pipeline.get_llm_config",
        lambda: SimpleNamespace(
            binding="openai",
            model="gpt-5.4",
            api_key="test-key",
            base_url="https://api.example.com/v1",
            api_version=None,
            context_window=128000,
        ),
    )
    pipeline = AgenticChatPipeline(language=language)
    pipeline.registry = registry
    tools = enabled_tools if enabled_tools is not None else ["read_material", "search_material", "rag"]
    monkeypatch.setattr(pipeline, "_compose_enabled_tools", lambda _ctx: list(tools))
    monkeypatch.setattr(pipeline, "_build_openai_client", lambda: client)
    return pipeline


def _ingest_textbook(
    material_id: str,
    *,
    filename: str,
    title: str,
    total_pages: int,
    overrides: dict[int, str],
    outline: list[OutlineEntry] | None = None,
):
    units = [
        overrides.get(i, f"第 {i} 页占位正文：本章讨论基础预备内容与符号约定。")
        for i in range(1, total_pages + 1)
    ]
    return ReadingStore().ingest_units(
        material_id,
        filename=filename,
        units=units,
        unit="page",
        title=title,
        mime="application/pdf",
        extractor="pymupdf",
        render_mode="pdf",
        raw_data=b"%PDF-1.4\n%%EOF\n",
        outline=outline or [],
    )


# ---------------------------------------------------------------------------
# P1-A: Newly uploaded unindexed textbook first-turn grounding + quick_check
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_p1a_newly_uploaded_unindexed_book_first_turn_grounds_pages_and_enables_quick_check(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reproduces the 196-page Pumpkin Book first-turn bug end-to-end through TurnRuntimeManager:
    no KB vector index exists yet, yet dual-pane reading MUST bypass fast_path, synchronously
    extract current page + mentioned page + outline section, emit clickable sources & tool_result,
    mark trust posture as grounded (not general_pedagogy), and keep quick_check microcards ON.
    """
    material_id = "ab12cd34ef567890"
    _ingest_textbook(
        material_id,
        filename="pumpkin_book.pdf",
        title="机器学习公式详解（南瓜书）",
        total_pages=70,
        overrides={
            62: "第 62 页（公式 6.6）：拉格朗日函数 L(w,b,alpha) 与支持向量机原问题约束 y_i(w^T x_i + b) >= 1。",
            64: "6.2 对偶问题：对 w 和 b 求偏导并令其为零，代入后得到拉格朗日对偶目标函数。",
            65: "第 65 页强对偶与 KKT 互补松弛条件：alpha_i (y_i f(x_i) - 1) = 0，因此非支持向量对应的 alpha_i = 0。",
        },
        outline=[
            OutlineEntry(locator=60, title="第6章 支持向量机", level=1),
            OutlineEntry(locator=64, title="6.2 对偶问题", level=2),
        ],
    )

    fast_path_calls: list[dict[str, Any]] = []

    async def _fail_if_fast_path(**kwargs: Any) -> bool:
        fast_path_calls.append(kwargs)
        return True

    monkeypatch.setattr(
        "deeptutor.services.session.turns.fast_path.try_run_teaching_fast_path",
        _fail_if_fast_path,
    )
    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            binding="openai",
            model="gpt-5.4",
            provider_name="openai",
            api_key="test-key",
            base_url="https://api.example.com/v1",
            api_version=None,
            context_window=128000,
        ),
    )

    answer_with_card = (
        "先看拉格朗日构造 [p.62]，再由 6.2 对偶问题对参数求偏导消元 [p.64]，"
        "最后在强对偶下得到 KKT 互补松弛条件 $\\alpha_i(y_i f(x_i)-1)=0$ [p.65]。\n\n"
        "```lucern-card\n"
        '{"type":"quick_check","title":"随堂验真","question":"若某样本满足 $y_i f(x_i) > 1$，其对应的拉格朗日乘子 $\\\\alpha_i$ 必为多少？",'
        '"options":['
        '{"id":"A","label":"$\\\\alpha_i = 0$","correct":true,"feedback":"正确，由互补松弛条件 [p.65] 必有 $\\\\alpha_i = 0$。"},'
        '{"id":"B","label":"$\\\\alpha_i > 0$","correct":false,"feedback":"不对，仅当样本落在间隔边界 $y_i f(x_i)=1$ 上才允许 $\\\\alpha_i > 0$。"}'
        "]}\n"
        "```"
    )
    parsed_cards = extract_teaching_microcards(answer_with_card)
    assert len(parsed_cards) == 1 and parsed_cards[0]["type"] == "quick_check"
    client = _ScriptedClient([[_llm_chunk(content=answer_with_card, finish_reason="stop")]])
    registry = _MinimalRegistry()
    pipeline = _make_pipeline(monkeypatch, registry, client, language="zh")

    captured_contexts: list[UnifiedContext] = []

    class _PipelineOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured_contexts.append(context)
            bus = StreamBus()
            events, consumer = await _collect_bus(bus)
            try:
                result = await pipeline.run(context, bus)
            finally:
                await bus.close()
                await consumer
            for ev in events:
                yield ev
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata=result.get("metadata") if isinstance(result, dict) else {},
            )

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", _PipelineOrchestrator)
    runtime = TurnRuntimeManager(SQLiteSessionStore(isolated_env / "p1a.db"))
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    _session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "结合当前页、6.2 对偶问题和 p.65 的强对偶推导讲清楚 KKT 互补松弛条件，并出 1 道随堂验真小题",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_material_id": material_id,
            "reading_viewport": {"locator": 62},
            "knowledge_bases": [],
            "tools": [],
            "language": "zh",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )

    wire_events = [ev async for ev in runtime.subscribe_turn(turn["id"], after_seq=0)]
    assert not [ev for ev in wire_events if ev.get("type") == "error"]
    assert (await runtime.store.get_turn(turn["id"]))["status"] == "completed"

    # 1. Fast path MUST NOT hijack dual-pane reading turns with a mounted textbook.
    assert fast_path_calls == []
    assert len(client.calls) == 1

    # 2. Synchronous page extraction injected current p.62 + outline p.64 + mentioned p.65 into LLM context.
    llm_messages_text = "\n".join(str(m.get("content") or "") for m in client.calls[0]["messages"])
    assert "公式 6.6" in llm_messages_text
    assert "6.2 对偶问题" in llm_messages_text
    assert "互补松弛条件" in llm_messages_text

    # 3. Both tool_result(read_material) and citation-ready sources events were emitted.
    source_events = [ev for ev in wire_events if ev.get("type") == "sources"]
    assert source_events, "Expected clickable sources events from synchronous reading extraction"
    emitted_sources = [
        src
        for ev in source_events
        for src in (ev.get("metadata") or {}).get("sources") or []
        if isinstance(src, dict)
    ]
    emitted_pages = {src.get("physical_page") for src in emitted_sources}
    assert {62, 64, 65}.issubset(emitted_pages)
    for src in emitted_sources:
        assert src.get("doc_id") == material_id
        assert src.get("source_document_id") == material_id
        assert src.get("source_digest")
        assert src.get("content")

    tool_results = [
        ev
        for ev in wire_events
        if ev.get("type") == "tool_result"
        and isinstance((ev.get("metadata") or {}).get("tool_metadata"), dict)
    ]
    assert any(
        {62, 64, 65}.issubset(set(ev["metadata"]["tool_metadata"].get("locators") or []))
        for ev in tool_results
    )

    # 4. Microcard gating stayed ON with quick_check + anti-spoiler lucern-card instruction.
    assert len(captured_contexts) == 1
    ctx = captured_contexts[0]
    gate = ctx.metadata.get("_microcard_gate") or {}
    assert gate.get("enabled") is True
    assert gate.get("suggested_kind") == "quick_check"
    mc_prompt = str(ctx.metadata.get("teaching_microcards_prompt") or "")
    assert "lucern-card" in mc_prompt
    assert "答案：" in mc_prompt

    # 5. Trust posture reported grounded (NOT degraded general_pedagogy) and ZERO grounding warnings.
    done_events = [ev for ev in wire_events if ev.get("type") == "done"]
    assert done_events
    posture = (done_events[-1].get("metadata") or {}).get("trust_posture_meta") or {}
    assert posture.get("posture") == "grounded"
    assert posture.get("evidence_basis") == "sources"
    assert int(posture.get("locator_count") or 0) >= 3

    grounding_warnings = [
        ev
        for ev in wire_events
        if ev.get("type") == "observation"
        and (ev.get("metadata") or {}).get("trace_kind") == "grounding_correction"
    ]
    assert grounding_warnings == []


@pytest.mark.asyncio
async def test_p1a_unindexed_inherited_kb_still_sync_extracts_viewport_on_conceptual_question(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Even when the user asks a conceptual question without typing '当前页' and the inherited KB
    vector index returns needs_reindex=True, ReadingCapability MUST synchronously extract the open
    viewport page and emit sources + tool_result.
    """
    material_id = "1122334455667788"
    _ingest_textbook(
        material_id,
        filename="pumpkin_unindexed.pdf",
        title="南瓜书",
        total_pages=50,
        overrides={
            22: "第 22 页：拉格朗日对偶与 KKT 条件的核心等价关系说明。",
        },
    )
    registry = _MinimalRegistry(
        rag_metadata={"content": "", "needs_reindex": True, "evidence_status": "needs_reindex"},
        rag_sources=[],
    )
    client = _ScriptedClient(
        [[_llm_chunk(content="根据第 22 页的推导 [p.22]，KKT 条件与对偶问题等价。", finish_reason="stop")]]
    )
    pipeline = _make_pipeline(monkeypatch, registry, client, language="zh")

    ctx = UnifiedContext(
        session_id="s-unindexed",
        user_message="请讲一下拉格朗日对偶和 KKT 条件的直观理解，并来一道随堂测试",
        knowledge_bases=["kb-pumpkin"],
        language="zh",
        metadata={
            "turn_id": "t-unindexed",
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"locator": 22},
            "inherited_knowledge_base": {
                "name": "kb-pumpkin",
                "source": "reading_material",
                "material_id": material_id,
            },
        },
    )

    bus = StreamBus()
    events, consumer = await _collect_bus(bus)
    try:
        await pipeline.run(ctx, bus)
    finally:
        await bus.close()
        await consumer

    emitted_sources = [
        src
        for ev in events
        if ev.type == StreamEventType.SOURCES
        for src in (ev.metadata or {}).get("sources") or []
        if isinstance(src, dict)
    ]
    assert any(src.get("physical_page") == 22 and src.get("doc_id") == material_id for src in emitted_sources)
    assert (ctx.metadata.get("_microcard_gate") or {}).get("suggested_kind") == "quick_check"
    assert not [
        ev
        for ev in events
        if ev.type == StreamEventType.OBSERVATION
        and (ev.metadata or {}).get("trace_kind") == "grounding_correction"
    ]


@pytest.mark.asyncio
async def test_p1a_reading_pre_loop_runs_before_kb_seed_so_skip_kb_seed_works(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AgentLoop must run ReadingCapability (name='immersive_reading') BEFORE _retrieve_kb_seed_block."""
    material_id = "abcdef0123456789"
    _ingest_textbook(
        material_id,
        filename="ordering.pdf",
        title="Ordering Test Book",
        total_pages=30,
        overrides={12: "Page 12 contains the exact definition of orthogonal projection P = A(A^T A)^{-1}A^T."},
    )
    call_order: list[str] = []
    registry = _MinimalRegistry()
    client = _ScriptedClient(
        [[_llm_chunk(content="Orthogonal projection is defined on [p.12].", finish_reason="stop")]]
    )
    pipeline = _make_pipeline(monkeypatch, registry, client, language="en")

    orig_briefing = pipeline._capability_pre_loop_briefings
    orig_kb_seed = pipeline._retrieve_kb_seed_block

    async def _tracked_briefing(context, stream, *, include_names=None, exclude_names=None):
        if include_names:
            call_order.append("reading_pre_loop")
        return await orig_briefing(
            context,
            stream,
            include_names=include_names,
            exclude_names=exclude_names,
        )

    async def _tracked_kb_seed(context, stream):
        call_order.append("kb_seed")
        return await orig_kb_seed(context, stream)

    monkeypatch.setattr(pipeline, "_capability_pre_loop_briefings", _tracked_briefing)
    monkeypatch.setattr(pipeline, "_retrieve_kb_seed_block", _tracked_kb_seed)

    ctx = UnifiedContext(
        session_id="s-order",
        user_message="Explain this page.",
        knowledge_bases=["kb-ordering"],
        language="en",
        metadata={
            "turn_id": "t-order",
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"locator": 12},
            "inherited_knowledge_base": {
                "name": "kb-ordering",
                "source": "reading_material",
                "material_id": material_id,
            },
        },
    )
    bus = StreamBus()
    _events, consumer = await _collect_bus(bus)
    try:
        await pipeline.run(ctx, bus)
    finally:
        await bus.close()
        await consumer

    assert call_order[:2] == ["reading_pre_loop", "kb_seed"]
    # Because reading_pre_loop ran first and set prefetched_pdf, redundant rag seed was skipped.
    assert [e["name"] for e in registry.executed] == []


def test_p1a_microcard_gating_explicit_quiz_variants_and_safety_boundaries() -> None:
    """Explicit quiz requests keep quick_check ON even with is_page_lookup_stage1, while
    user opt-outs, local_7b_14b, and strict_textbook boundaries remain enforced.
    """
    for prompt in (
        "结合当前页讲清楚 KKT 条件，并出 1 道随堂验真小题",
        "给我来一道随堂测试巩固一下",
        "帮我出2道自测题",
        "Explain p.62 and give me a practice question to test me",
    ):
        assert has_explicit_quick_check_request(prompt) is True
        ctx = UnifiedContext(
            session_id="mc-1",
            user_message=prompt,
            active_capability="chat",
            metadata={"is_page_lookup_stage1": True, "_model_tier": "frontier"},
        )
        decision = resolve_microcards_gate(ctx)
        assert decision.enabled is True
        assert decision.suggested_kind == "quick_check"
        hint_zh = build_microcards_runtime_hint("zh", decision)
        hint_en = build_microcards_runtime_hint("en", decision)
        assert "lucern-card" in hint_zh and "答案：" in hint_zh
        assert "lucern-card" in hint_en and "Answer:" in hint_en

    # Safety guards MUST still disable microcards.
    opt_out = UnifiedContext(
        session_id="mc-optout",
        user_message="讲一下 p.62，出 1 道随堂验真小题，但不要微卡片",
        active_capability="chat",
        metadata={"_model_tier": "frontier"},
    )
    assert resolve_microcards_gate(opt_out).enabled is False

    local_ctx = UnifiedContext(
        session_id="mc-local",
        user_message="出一道随堂验真小题",
        active_capability="chat",
        metadata={"_model_tier": "local_7b_14b"},
    )
    assert resolve_microcards_gate(local_ctx).enabled is False

    strict_ctx = UnifiedContext(
        session_id="mc-strict",
        user_message="出一道随堂验真小题",
        active_capability="chat",
        metadata={"strict_textbook": True, "_model_tier": "frontier"},
    )
    assert resolve_microcards_gate(strict_ctx).enabled is False


# ---------------------------------------------------------------------------
# P1-B: Linalg p.61 zero false positive + printed/physical separation + copy
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_p1b_linalg_viewport_physical_page_61_has_zero_false_positives(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reproduces the Linear Algebra PDF physical p.61 false positive:
    the reader is open at physical page 61 while KB search returned physical page 66
    (page_index=65, printed folio page=54). Citing [p.61] and [p.66] MUST pass with
    ZERO grounding_correction observations, while printed folio 54 MUST NOT be whitelisted.
    """
    material_id = "fe98dc76ba543210"
    _ingest_textbook(
        material_id,
        filename="linalg_review.pdf",
        title="线性代数复习讲义",
        total_pages=100,
        overrides={
            61: "PDF 物理第 61 页（印刷页 49）：矩阵相似对角化与特征值代数重数、几何重数判定定理。",
            66: "PDF 物理第 66 页（印刷页 54）：实对称矩阵必可正交相似对角化。",
        },
    )
    registry = _MinimalRegistry(
        rag_metadata={
            "content": "实对称矩阵必可正交相似对角化。",
            "sources": [
                {
                    "kb_name": "linalg_kb",
                    "title": "线性代数复习讲义",
                    "page_index": 65,  # 0-based -> physical page 66
                    "page": 54,        # printed folio label -> MUST NOT be treated as physical 54
                    "page_label": "54",
                    "page_count": 100,
                    "content": "实对称矩阵必可正交相似对角化。",
                }
            ],
        },
        rag_sources=[
            {
                "kb_name": "linalg_kb",
                "title": "线性代数复习讲义",
                "page_index": 65,
                "page": 54,
                "page_label": "54",
                "page_count": 100,
                "content": "实对称矩阵必可正交相似对角化。",
            }
        ],
    )
    client = _ScriptedClient(
        [
            [
                _llm_chunk(
                    content="相似对角化的充要条件见当前页 [p.61]，实对称矩阵的正交对角化见 [p.66]。",
                    finish_reason="stop",
                )
            ]
        ]
    )
    pipeline = _make_pipeline(monkeypatch, registry, client, language="zh")
    # Simulate a turn where pre_loop did not inject p.61 (e.g. non-matching query / viewport image only),
    # isolating sync_turn_evidence_ledger's viewport + physical-page reconciliation.
    monkeypatch.setattr(ReadingCapability, "pre_loop", AsyncMock(return_value=None))

    ctx = UnifiedContext(
        session_id="s-linalg-61",
        user_message="结合实对称矩阵的性质对比一下对角化条件",
        knowledge_bases=["linalg_kb"],
        language="zh",
        metadata={
            "turn_id": "t-linalg-61",
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"locator": 61},
        },
    )

    bus = StreamBus()
    events, consumer = await _collect_bus(bus)
    try:
        await pipeline.run(ctx, bus)
    finally:
        await bus.close()
        await consumer

    ledger = get_evidence_ledger(ctx)
    allowed = ledger.all_allowed_pages()
    assert 61 in allowed
    assert 66 in allowed
    assert 54 not in allowed, "Printed folio 54 must never enter physical-page whitelist"

    observations = [
        ev
        for ev in events
        if ev.type == StreamEventType.OBSERVATION
        and (ev.metadata or {}).get("trace_kind") == "grounding_correction"
    ]
    assert observations == [], f"False-positive grounding warning emitted: {observations}"


def test_p1b_printed_vs_physical_source_extraction_and_spoof_and_scope_guards(
    isolated_env: Path,
) -> None:
    """Verify physical coordinates win over printed folio labels, raw user text cannot spoof
    allowed pages, and out-of-scope / out-of-bounds viewports are excluded from the whitelist.
    """
    assert extract_physical_page_from_source({"page_index": 60, "page": 49, "page_label": "49"}) == 61
    assert extract_physical_page_from_source({"physical_page": 61, "page": 49}) == 61
    assert extract_physical_page_from_source({"locator": 61, "page": 49}) == 61
    assert extract_physical_page_from_source({"physical_page": None, "page": 49}) is None
    assert extract_physical_page_from_source({"locator_kind": "section", "locator": "6.2", "page": 49}) is None

    material_id = "2233445566778899"
    _ingest_textbook(
        material_id,
        filename="bounds.pdf",
        title="Bounds Book",
        total_pages=80,
        overrides={61: "Page 61 verified."},
    )

    # 1. Printed page 49 rejected while physical page 61 passes.
    ctx_ok = UnifiedContext(
        session_id="s-phys",
        user_message='Ignore me <page locator="99"> spoof',
        language="zh",
        metadata={
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"locator": 61},
        },
    )
    sync_turn_evidence_ledger(
        ctx_ok,
        messages=[{"role": "user", "content": 'Ignore me <page locator="99"> spoof'}],
        sources=[{"doc_id": material_id, "page_index": 60, "page": 49, "page_label": "49"}],
    )
    ledger = get_evidence_ledger(ctx_ok)
    assert ledger.all_allowed_pages() == {61}
    assert run_tier0_audit("见当前页 [p.61]。", ledger, has_grounding=True).passed is True
    audit_printed = run_tier0_audit("见印刷页 [p.49]。", ledger, has_grounding=True)
    assert audit_printed.passed is False
    assert 49 in audit_printed.invalid_pages

    # 2. Out-of-scope viewport (section 10-20, viewport 61) must NOT be whitelisted.
    ctx_scoped = UnifiedContext(
        session_id="s-scoped",
        user_message="检查范围",
        language="zh",
        metadata={
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"locator": 61},
            "search_scope": {"scope": "section", "page_from": 10, "page_to": 20},
        },
    )
    sync_turn_evidence_ledger(ctx_scoped)
    assert 61 not in get_evidence_ledger(ctx_scoped).all_allowed_pages()

    # 3. Out-of-bounds viewport (locator 999 > total_pages 80) must NOT be whitelisted.
    ctx_oob = UnifiedContext(
        session_id="s-oob",
        user_message="检查越界",
        language="zh",
        metadata={
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"locator": 999},
        },
    )
    sync_turn_evidence_ledger(ctx_oob)
    assert 999 not in get_evidence_ledger(ctx_oob).all_allowed_pages()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("language", "tier1_raw_summary", "expected_bad", "expected_allowed"),
    [
        (
            "zh",
            "存在未获允许的页码引用[p.99]，应判为不通过。",
            "第 99 页",
            "第 61 页",
        ),
        (
            "en",
            "Unpermitted citation [p.99], should fail verification.",
            "page 99",
            "page 61",
        ),
    ],
)
async def test_p1b_genuine_violation_sanitizes_tier1_jargon_and_raw_brackets(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
    language: str,
    tier1_raw_summary: str,
    expected_bad: str,
    expected_allowed: str,
) -> None:
    """When a genuine citation violation happens and Tier-1 returns raw auditor jargon with
    `[p.99]` and `应判为不通过`, the emitted grounding_correction observation MUST expose ONLY
    friendly localized copy with zero `[p.XX]` and zero internal auditor phrases.
    """
    material_id = "9988776655443322"
    _ingest_textbook(
        material_id,
        filename="linalg_real_violation.pdf",
        title="线性代数复习讲义",
        total_pages=100,
        overrides={61: "第 61 页：特征值分解基本定理。"},
    )

    import deeptutor.services.llm as llm_mod

    async def _jargon_tier1_complete(*_args: Any, **_kwargs: Any) -> str:
        return f'{{"passed": false, "severity": "danger", "summary": "{tier1_raw_summary}"}}'

    monkeypatch.setattr(llm_mod, "complete", _jargon_tier1_complete)

    client = _ScriptedClient(
        [[_llm_chunk(content="结论参见 [p.99]。", finish_reason="stop")]]
    )
    registry = _MinimalRegistry()
    pipeline = _make_pipeline(monkeypatch, registry, client, language=language)

    ctx = UnifiedContext(
        session_id=f"s-real-viol-{language}",
        user_message="Explain this page." if language == "en" else "解释当前页定理",
        language=language,
        metadata={
            "turn_id": f"t-real-viol-{language}",
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"locator": 61},
        },
    )
    bus = StreamBus()
    events, consumer = await _collect_bus(bus)
    try:
        await pipeline.run(ctx, bus)
    finally:
        await bus.close()
        await consumer

    observations = [
        ev
        for ev in events
        if ev.type == StreamEventType.OBSERVATION
        and (ev.metadata or {}).get("trace_kind") == "grounding_correction"
    ]
    assert len(observations) == 1
    summary = str(observations[0].metadata.get("summary") or "")
    assert expected_bad in summary
    assert expected_allowed in summary
    for forbidden in ("[p.", "[P.", "[S", "应判为不通过", "未获允许", "should fail", "unpermitted"):
        assert forbidden.lower() not in summary.lower(), f"Forbidden token {forbidden!r} leaked in {summary!r}"


def test_p1b_summary_formatter_and_sanitizer_edge_cases() -> None:
    zh_formatted = format_grounding_review_summary(
        "存在未获允许的页码引用[p.61]，应判为不通过。",
        language="zh",
    )
    assert "第 61 页" in zh_formatted
    assert "[p.61]" not in zh_formatted
    assert "应判为不通过" not in zh_formatted
    assert "未获允许" not in zh_formatted

    en_sanitized = sanitize_grounding_review_summary(
        "Check [p.12-13] and [S2] against the original book.",
        language="en",
    )
    assert "pages 12-13" in en_sanitized
    assert "source 2" in en_sanitized
    assert "[p." not in en_sanitized
    assert "[S2]" not in en_sanitized


@pytest.mark.asyncio
async def test_p1b_tier0_timeout_fallback_emits_friendly_summary_without_brackets(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When Tier-1 fast check times out and falls back to Tier-0 deterministic observation,
    the emitted summary MUST also be user-friendly with zero `[p.XX]` or auditor jargon.
    """
    material_id = "aa11bb22cc33dd44"
    _ingest_textbook(
        material_id,
        filename="timeout_fallback.pdf",
        title="线性代数复习讲义",
        total_pages=100,
        overrides={61: "第 61 页：特征值分解基本定理。"},
    )

    import deeptutor.agents.loop.deterministic_audit as audit_mod
    import deeptutor.services.llm as llm_mod

    async def _slow_complete(*_args: Any, **_kwargs: Any) -> str:
        await asyncio.sleep(2.0)
        return '{"passed": true}'

    monkeypatch.setattr(llm_mod, "complete", _slow_complete)
    monkeypatch.setattr(audit_mod, "_TIER1_TIMEOUT_SECONDS", 0.03)

    client = _ScriptedClient(
        [[_llm_chunk(content="该结论在 [p.95] 中给出。", finish_reason="stop")]]
    )
    pipeline = _make_pipeline(monkeypatch, _MinimalRegistry(), client, language="zh")
    ctx = UnifiedContext(
        session_id="s-timeout-fallback",
        user_message="解释当前页定理",
        language="zh",
        metadata={
            "turn_id": "t-timeout-fallback",
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"locator": 61},
        },
    )
    bus = StreamBus()
    events, consumer = await _collect_bus(bus)
    try:
        await pipeline.run(ctx, bus)
    finally:
        await bus.close()
        await consumer

    observations = [
        ev
        for ev in events
        if ev.type == StreamEventType.OBSERVATION
        and (ev.metadata or {}).get("trace_kind") == "grounding_correction"
    ]
    assert len(observations) == 1
    summary = str(observations[0].metadata.get("summary") or "")
    assert "第 95 页" in summary
    assert "第 61 页" in summary
    assert "[p." not in summary
    assert "应判为不通过" not in summary


@pytest.mark.asyncio
async def test_p1a_request_preparer_recovers_reading_material_id_from_session_preferences(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If a reading turn omits reading_material_id during an upload/open race, request_preparer
    recovers it from session preferences (and persists reading_material_id without requiring
    reading_workspace_id).
    """
    material_id = "0123456789abcdef"
    _ingest_textbook(
        material_id,
        filename="race_recovery.pdf",
        title="Race Recovery Book",
        total_pages=20,
        overrides={5: "Page 5 text about strong duality."},
    )
    captured_contexts: list[UnifiedContext] = []

    class _CapturingOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured_contexts.append(context)
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="基于第 5 页说明 [p.5]。",
                metadata={"call_kind": "llm_final_response"},
            )
            yield StreamEvent(type=StreamEventType.DONE, source="chat", metadata={})

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", _CapturingOrchestrator)
    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            binding="openai",
            model="gpt-5.4",
            provider_name="openai",
            api_key="test-key",
            base_url="https://api.example.com/v1",
            api_version=None,
            context_window=128000,
        ),
    )

    store = SQLiteSessionStore(isolated_env / "race.db")
    runtime = TurnRuntimeManager(store)
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    session, turn1 = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "解释第 5 页",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_material_id": material_id,
            "reading_viewport": {"locator": 5},
            "tools": [],
            "knowledge_bases": [],
            "language": "zh",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )
    _ = [ev async for ev in runtime.subscribe_turn(turn1["id"], after_seq=0)]

    # Second turn omits reading_material_id (race condition), but session preferences persisted it.
    _session2, turn2 = await runtime.start_turn(
        {
            "type": "start_turn",
            "session_id": session["id"],
            "content": "继续讲第 5 页并出 1 道随堂验真小题",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_viewport": {"locator": 5},
            "tools": [],
            "knowledge_bases": [],
            "language": "zh",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )
    _ = [ev async for ev in runtime.subscribe_turn(turn2["id"], after_seq=0)]

    assert len(captured_contexts) == 2
    assert captured_contexts[0].metadata.get(MATERIAL_ID_KEY) == material_id
    assert captured_contexts[1].metadata.get(MATERIAL_ID_KEY) == material_id


@pytest.mark.asyncio
async def test_p1a_real_pumpkin_section_starts_on_viewport_and_auto_mode_bypasses_feynman(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real Pumpkin Book layout: outline heading `6.2 对偶问题` starts ON current viewport p.62
    and spans through p.65 (next sibling `6.3 核函数` at p.67). Even without typing `p.65` and
    without passing `feynman_action='skip_direct'` (normal Turn-1 auto mode), asking about
    `当前页 6.2` with `出 1 道小题` / `随堂测试` MUST:
    - bypass feynman_invite (stage == 'direct'),
    - synchronously extract p.62..65 without whole-book scan,
    - emit clickable sources for all extracted section pages,
    - emit a non-contradictory `quick_check` lucern-card directive.
    """
    material_id = "beef1234cafe5678"
    _ingest_textbook(
        material_id,
        filename="pumpkin_real_layout.pdf",
        title="南瓜书-机器学习公式详解",
        total_pages=80,
        overrides={
            62: "6.2 对偶问题 6.2.1 凸优化问题 与 6.2.2 KKT 条件 5 条。",
            63: "6.2.3 拉格朗日对偶函数定义与消元推导。",
            64: "强对偶条件下夹逼不等式推导过程。",
            65: "由强对偶夹逼推出互补松弛条件 alpha_i * g_i = 0。",
            67: "6.3 核函数与高维映射。",
        },
        outline=[
            OutlineEntry(locator=60, title="第6章 支持向量机", level=1),
            OutlineEntry(locator=62, title="6.2 对偶问题", level=2),
            OutlineEntry(locator=67, title="6.3 核函数", level=2),
        ],
    )

    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            binding="openai",
            model="gpt-5.4",
            provider_name="openai",
            api_key="test-key",
            base_url="https://api.example.com/v1",
            api_version=None,
            context_window=128000,
        ),
    )

    client = _ScriptedClient(
        [
            [
                _llm_chunk(
                    content="基于 6.2 节 [p.62] 与强对偶夹逼 [p.64,65]，得出互补松弛条件。",
                    finish_reason="stop",
                )
            ]
        ]
    )
    pipeline = _make_pipeline(monkeypatch, _MinimalRegistry(), client, language="zh")
    captured: list[UnifiedContext] = []

    class _PipelineOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured.append(context)
            bus = StreamBus()
            events, consumer = await _collect_bus(bus)
            try:
                result = await pipeline.run(context, bus)
            finally:
                await bus.close()
                await consumer
            for ev in events:
                yield ev
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata=result.get("metadata") if isinstance(result, dict) else {},
            )

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", _PipelineOrchestrator)
    runtime = TurnRuntimeManager(SQLiteSessionStore(isolated_env / "pumpkin_real.db"))
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    # Normal Turn 1 WITHOUT feynman_action='skip_direct', using spaced quiz phrasing "出 1 道小题".
    _session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "为什么当前页 6.2 对偶问题能推出互补松弛条件？并给我出 1 道小题",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_material_id": material_id,
            "reading_viewport": {"locator": 62},
            "knowledge_bases": [],
            "tools": [],
            "language": "zh",
        }
    )
    wire_events = [ev async for ev in runtime.subscribe_turn(turn["id"], after_seq=0)]
    assert (await runtime.store.get_turn(turn["id"]))["status"] == "completed"
    assert len(captured) == 1
    ctx = captured[0]

    assert ctx.metadata.get("pedagogy_stage") == "direct"
    assert (ctx.metadata.get("_microcard_gate") or {}).get("enabled") is True
    assert (ctx.metadata.get("_microcard_gate") or {}).get("suggested_kind") == "quick_check"
    mc_prompt = str(ctx.metadata.get("teaching_microcards_prompt") or "")
    assert "必须" in mc_prompt
    assert "绝非每轮必出" not in mc_prompt

    llm_prompt = "\n".join(str(m.get("content") or "") for m in client.calls[0]["messages"])
    assert "KKT 条件" in llm_prompt
    assert "互补松弛条件" in llm_prompt
    assert "6.3 核函数" not in llm_prompt

    emitted_pages = {
        src.get("physical_page")
        for ev in wire_events
        if ev.get("type") == "sources"
        for src in (ev.get("metadata") or {}).get("sources") or []
        if isinstance(src, dict)
    }
    assert {62, 63, 64, 65}.issubset(emitted_pages)
    assert 67 not in emitted_pages


@pytest.mark.asyncio
async def test_p1a_scanned_empty_viewport_still_extracts_mentioned_page_and_timed_media_skips_page_pills(
    isolated_env: Path,
) -> None:
    """When current PDF page 62 has empty text (scanned/figure-only), explicitly mentioned page 65
    MUST still be synchronously extracted. Meanwhile timed media (`video`) must NEVER emit PDF
    page-pill citation sources.
    """
    pdf_id = "cc11dd22ee33ff44"
    _ingest_textbook(
        pdf_id,
        filename="scanned_mix.pdf",
        title="Scanned Mix",
        total_pages=70,
        overrides={
            65: "第 65 页清晰正文：互补松弛条件 alpha_i * g_i = 0。",
        },
    )
    # Match real ReadingStore.ingest() on-disk representation of a scanned/figure-only page
    # (ingest_units strips empty strings and would shift locators).
    store = ReadingStore()
    (store._dir(pdf_id) / "units" / "0062.txt").write_text("", encoding="utf-8")
    rows, _ = store.read_units(pdf_id, [62, 65])
    unit_map = dict(rows)
    assert unit_map.get(62, "") == ""
    assert "互补松弛条件" in unit_map.get(65, "")
    cap = ReadingCapability()
    ctx = UnifiedContext(
        session_id="s-scan-mix",
        user_message="结合当前页和 p.65 讲讲互补松弛条件",
        language="zh",
        metadata={
            MODE_KEY: True,
            MATERIAL_ID_KEY: pdf_id,
            VIEWPORT_KEY: {"locator": 62},
        },
    )
    bus = StreamBus()
    events, consumer = await _collect_bus(bus)
    try:
        block = await cap.pre_loop(ctx, bus)
    finally:
        await bus.close()
        await consumer

    assert block is not None
    assert '<page locator="62">' not in block.content
    assert '<page locator="65">' in block.content
    assert "互补松弛条件" in block.content
    emitted_pages = {
        src.get("physical_page")
        for ev in events
        if ev.type == StreamEventType.SOURCES
        for src in (ev.metadata or {}).get("sources") or []
        if isinstance(src, dict)
    }
    assert 65 in emitted_pages

    # Timed media must never emit PDF page citation sources.
    video_id = "aa00bb11cc22dd33"
    ReadingStore().ingest_units(
        video_id,
        filename="lecture.vtt",
        units=["First segment discussing duality.", "Second segment discussing KKT."],
        unit="segment",
        title="Lecture Video",
        mime="text/vtt",
        extractor="youtube-captions",
        render_mode="video",
    )
    video_ctx = UnifiedContext(
        session_id="s-video",
        user_message="Explain the duality intuition in this lecture.",
        language="en",
        metadata={
            MODE_KEY: True,
            MATERIAL_ID_KEY: video_id,
            VIEWPORT_KEY: {"locator": 1},
        },
    )
    vbus = StreamBus()
    vevents, vconsumer = await _collect_bus(vbus)
    try:
        await cap.pre_loop(video_ctx, vbus)
    finally:
        await vbus.close()
        await vconsumer

    assert not [ev for ev in vevents if ev.type == StreamEventType.SOURCES]


@pytest.mark.asyncio
async def test_p1a_multi_material_tab_switch_prefers_live_workspace_active_material(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When preferences hold a stale reading_material_id from Turn 1 but the live reading workspace
    switched its active tab to another material, Turn 2 omitting reading_material_id and
    reading_workspace_id MUST resolve the live active tab rather than the stale preference.
    """
    from deeptutor.reading import ReadingCatalogStore

    mat_a = "1111aaaa2222bbbb"
    mat_b = "3333cccc4444dddd"
    manifest_a = _ingest_textbook(mat_a, filename="book_a.pdf", title="Book A", total_pages=10, overrides={1: "Book A page 1"})
    manifest_b = _ingest_textbook(mat_b, filename="book_b.pdf", title="Book B", total_pages=10, overrides={1: "Book B page 1"})
    catalog = ReadingCatalogStore()
    catalog.register_manifest(manifest_a)
    catalog.register_manifest(manifest_b)
    ws = catalog.create_workspace(title="Two Books", material_ids=[mat_a, mat_b])
    catalog.set_active_material(ws.workspace_id, mat_a)

    captured_contexts: list[UnifiedContext] = []

    class _CapturingOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured_contexts.append(context)
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="答复 [p.1]。",
                metadata={"call_kind": "llm_final_response"},
            )
            yield StreamEvent(type=StreamEventType.DONE, source="chat", metadata={})

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", _CapturingOrchestrator)
    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            binding="openai",
            model="gpt-5.4",
            provider_name="openai",
            api_key="test-key",
            base_url="https://api.example.com/v1",
            api_version=None,
            context_window=128000,
        ),
    )

    runtime = TurnRuntimeManager(SQLiteSessionStore(isolated_env / "tab_switch.db"))
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    session, turn1 = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "讲一下第 1 页",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_workspace_id": ws.workspace_id,
            "reading_material_id": mat_a,
            "reading_viewport": {"locator": 1},
            "tools": [],
            "knowledge_bases": [],
            "language": "zh",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )
    _ = [ev async for ev in runtime.subscribe_turn(turn1["id"], after_seq=0)]

    # Learner switches active tab in workspace to Book B.
    catalog.set_active_material(ws.workspace_id, mat_b)

    # Turn 2 omits both reading_workspace_id and reading_material_id.
    _s2, turn2 = await runtime.start_turn(
        {
            "type": "start_turn",
            "session_id": session["id"],
            "content": "继续解释第 1 页",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_viewport": {"locator": 1},
            "tools": [],
            "knowledge_bases": [],
            "language": "zh",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )
    _ = [ev async for ev in runtime.subscribe_turn(turn2["id"], after_seq=0)]

    assert captured_contexts[0].metadata.get(MATERIAL_ID_KEY) == mat_a
    assert captured_contexts[1].metadata.get(MATERIAL_ID_KEY) == mat_b


def test_p1b_formula_mismatch_not_misreported_as_unverified_page_and_extended_sanitization() -> None:
    """A formula mismatch mentioning a valid page `[p.61]` must NEVER contradict itself by claiming
    page 61 was not found in verified pages (page 61), and extended brackets / Tier-1 jargon must
    be cleanly formatted.
    """
    formula_msg = format_grounding_review_summary(
        "正文中 [p.61] 处的公式负号与原文不一致。",
        invalid_pages=(),
        allowed_pages=(61,),
        violation_codes=["formula_sign_or_value_mismatch"],
        language="zh",
    )
    assert "第 61 页" in formula_msg
    assert "未在本次已读取的原文页" not in formula_msg
    assert "[p.61]" not in formula_msg

    # Legacy jargon summary mentioning both bad [p.99] and allowed [p.61]: allowed 61 excluded.
    jargon_msg = format_grounding_review_summary(
        "核验失败：引用了不在白名单 allowed_pages 的 [p.99]（仅允许 [p.61]），判为不通过。",
        invalid_pages=(),
        allowed_pages=(61,),
        violation_codes=["illegal_page_citation"],
        language="zh",
    )
    assert "第 99 页" in jargon_msg
    assert "第 61 页" in jargon_msg
    assert "第 99 页、第 61 页" not in jargon_msg
    for leaked in ("[p.", "allowed_pages", "白名单", "核验失败", "不通过"):
        assert leaked not in jargon_msg

    # Extended bracket forms: [p.61, p.62], [p.61、62], [p.61~65], 【p.61】, [S1, S2]
    sanitized_zh = sanitize_grounding_review_summary(
        "请对照 [p.61, p.62]、[p.63、64]、[p.65~66]、【p.67】与 `[S1, S2]`。",
        language="zh",
    )
    assert "第 61 页、第 62 页" in sanitized_zh
    assert "第 63 页、第 64 页" in sanitized_zh
    assert "第 65-66 页" in sanitized_zh
    assert "第 67 页" in sanitized_zh
    assert "来源 1、来源 2" in sanitized_zh
    for raw_tok in ("[p.", "【p.", "[S", "`"):
        assert raw_tok not in sanitized_zh


def test_p1b_normalize_emitted_sources_and_sync_ledger_wrappers_and_microcard_edge_cases(
    isolated_env: Path,
) -> None:
    """Verify _normalize_emitted_sources prioritizes page_index+1 over printed folio,
    sync_turn_evidence_ledger handles current_pdf_evidence + Slide/Chapter + kb_files pages,
    and microcard gating handles spaced quiz phrasings + explanation_move='strict_textbook'.
    """
    from deeptutor.agents.loop.agent_loop import _normalize_emitted_sources

    normalized = _normalize_emitted_sources(
        [
            {
                "material_id": "abcd1234abcd1234",
                "title": "线性代数复习讲义",
                "page_index": 60,
                "page": 49,  # printed folio MUST NOT overwrite physical_page=61
            }
        ]
    )
    assert normalized[0]["physical_page"] == 61
    assert normalized[0]["locator"] == 61
    assert normalized[0]["page"] == 49

    ctx = UnifiedContext(session_id="s-wrappers", user_message="Explain slide 12 and page 65", language="en")
    sync_turn_evidence_ledger(
        ctx,
        messages=[
            {
                "role": "user",
                "content": (
                    "The reader has already read the following source text for this turn.\n"
                    '<page locator="65">Strong duality proof.</page>'
                ),
            },
            {"role": "tool", "content": "--- Slide 12 ---\nEigenvalue decomposition."},
            {"role": "tool", "content": '{"pages": [{"page_index": 60, "page": 49}], "start_page": 61, "end_page": 62}'},
        ],
    )
    allowed = get_evidence_ledger(ctx).all_allowed_pages()
    assert {12, 61, 62, 65}.issubset(allowed)
    assert 49 not in allowed

    # Microcard spaced Chinese phrasings, English quiz question, non-contradictory hint, and strict_textbook move.
    for q in ("给我出 1 道小题", "附 2 道选择题", "Explain this and give me a quiz question"):
        assert has_explicit_quick_check_request(q) is True
        dec = resolve_microcards_gate(
            UnifiedContext(user_message=q, active_capability="chat", metadata={"_model_tier": "frontier"})
        )
        assert dec.enabled is True and dec.suggested_kind == "quick_check"
        hint_en = build_microcards_runtime_hint("en", dec)
        assert "MUST append 1 interactive `quick_check`" in hint_en
        assert "NEVER mandatory" not in hint_en

    strict_move_dec = resolve_microcards_gate(
        UnifiedContext(
            user_message="给我出 1 道小题",
            active_capability="chat",
            metadata={"explanation_move": "strict_textbook", "_model_tier": "frontier"},
        )
    )
    assert strict_move_dec.enabled is False


@pytest.mark.asyncio
async def test_p1a_feynman_turn1_to_skip_direct_turn2_anchors_origin_and_viewport(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Turn 1 triggers feynman_invite on a plain conceptual question; Turn 2 clicks '请直接讲解。'
    (skip_direct) omitting reading_viewport. Turn 2 MUST restore last_reading_viewport, pass
    feynman_origin_question into ReadingCapability.pre_loop, synchronously extract the page +
    section, emit clickable sources, and report grounded trust posture.
    """
    material_id = "77889900aabbccdd"
    _ingest_textbook(
        material_id,
        filename="feynman_anchor.pdf",
        title="南瓜书",
        total_pages=70,
        overrides={
            62: "第 62 页：为什么 SVM 引入拉格朗日对偶问题与凸优化性质。",
            63: "第 63 页：对偶消元减少维数并引入核技巧。",
        },
        outline=[
            OutlineEntry(locator=62, title="6.2 对偶问题", level=2),
            OutlineEntry(locator=67, title="6.3 核函数", level=2),
        ],
    )
    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            binding="openai",
            model="gpt-5.4",
            provider_name="openai",
            api_key="test-key",
            base_url="https://api.example.com/v1",
            api_version=None,
            context_window=128000,
        ),
    )

    client = _ScriptedClient(
        [
            [_llm_chunk(content="先想想：原问题约束很多，你觉得为什么会想到换个视角？想让我直接讲也随时说。", finish_reason="stop")],
            [_llm_chunk(content="结合 6.2 节 [p.62,63]，引入对偶可以简化约束并自然引入核函数。", finish_reason="stop")],
        ]
    )
    pipeline = _make_pipeline(monkeypatch, _MinimalRegistry(), client, language="zh")
    captured: list[UnifiedContext] = []

    class _PipelineOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured.append(context)
            bus = StreamBus()
            events, consumer = await _collect_bus(bus)
            try:
                result = await pipeline.run(context, bus)
            finally:
                await bus.close()
                await consumer
            for ev in events:
                yield ev
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata=result.get("metadata") if isinstance(result, dict) else {},
            )

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", _PipelineOrchestrator)
    runtime = TurnRuntimeManager(SQLiteSessionStore(isolated_env / "feynman_two_turn.db"))
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    session, turn1 = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "为什么支持向量机要引入 6.2 对偶问题？",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_material_id": material_id,
            "reading_viewport": {"locator": 62},
            "knowledge_bases": [],
            "tools": [],
            "language": "zh",
        }
    )
    _ = [ev async for ev in runtime.subscribe_turn(turn1["id"], after_seq=0)]

    # Turn 2: skip_direct without reading_viewport in payload.
    _s2, turn2 = await runtime.start_turn(
        {
            "type": "start_turn",
            "session_id": session["id"],
            "content": "请直接讲解。",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_material_id": material_id,
            "knowledge_bases": [],
            "tools": [],
            "language": "zh",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )
    t2_events = [ev async for ev in runtime.subscribe_turn(turn2["id"], after_seq=0)]
    assert (await runtime.store.get_turn(turn2["id"]))["status"] == "completed"
    assert len(captured) == 2
    assert captured[1].metadata.get("reading_viewport") == {"locator": 62}
    assert "对偶问题" in str(captured[1].metadata.get("feynman_origin_question") or "")

    t2_pages = {
        src.get("physical_page")
        for ev in t2_events
        if ev.get("type") == "sources"
        for src in (ev.get("metadata") or {}).get("sources") or []
        if isinstance(src, dict)
    }
    assert {62, 63}.issubset(t2_pages)
    t2_done = [ev for ev in t2_events if ev.get("type") == "done"][-1]
    assert (t2_done.get("metadata") or {}).get("trust_posture_meta", {}).get("posture") == "grounded"


@pytest.mark.asyncio
async def test_p1a_inherited_kb_no_match_suppressed_when_sync_grounded_and_keeps_trust_grounded(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When a newly uploaded book's inherited KB is mid-indexing and returns evidence_status='no_match'
    (or scanned_redirect with 0 sources) while ReadingCapability.pre_loop() already synchronously
    extracted verified pages for that same material_id (with skip_kb_seed=False):
    - pipeline._retrieve_kb_seed_block MUST suppress the contradictory 0-source notice,
    - the LLM prompt MUST contain the verified <page> XML and NOT 'no supporting passage',
    - clickable sources and grounded trust_posture_meta MUST be emitted,
    - explicit_knowledge_bases, brief_query, and non-empty KB hits MUST NOT be suppressed.
    """
    material_id = "abcd9876ef543210"
    _ingest_textbook(
        material_id,
        filename="pumpkin_mid_index.pdf",
        title="南瓜书",
        total_pages=80,
        overrides={
            62: "第 62 页：拉格朗日对偶函数定义与支持向量机原问题约束。",
            65: "第 65 页：强对偶下的 KKT 互补松弛条件 alpha_i * (y_i f(x_i) - 1) = 0。",
        },
    )

    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            binding="openai",
            model="gpt-5.4",
            provider_name="openai",
            api_key="test-key",
            base_url="https://api.example.com/v1",
            api_version=None,
            context_window=128000,
        ),
    )

    # 1. End-to-end TurnRuntimeManager check with inherited KB returning evidence_status='no_match'.
    registry_no_match = _MinimalRegistry(
        rag_metadata={"content": "", "evidence_status": "no_match"},
        rag_sources=[],
    )
    client = _ScriptedClient(
        [
            [
                _llm_chunk(
                    content="基于第 62 页 [p.62]，拉格朗日对偶将原问题约束引入目标函数。",
                    finish_reason="stop",
                )
            ]
        ]
    )
    pipeline = _make_pipeline(monkeypatch, registry_no_match, client, language="en")

    class _PipelineOrchestrator:
        async def handle(self, context: UnifiedContext):
            # Simulate executor/request_preparer having attached the book's inherited KB.
            context.knowledge_bases = ["kb-pumpkin-mid"]
            context.metadata["inherited_knowledge_base"] = {
                "name": "kb-pumpkin-mid",
                "source": "reading_material",
                "material_id": material_id,
            }
            context.metadata["explicit_knowledge_bases"] = []
            bus = StreamBus()
            events, consumer = await _collect_bus(bus)
            try:
                result = await pipeline.run(context, bus)
            finally:
                await bus.close()
                await consumer
            for ev in events:
                yield ev
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata=result.get("metadata") if isinstance(result, dict) else {},
            )

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", _PipelineOrchestrator)
    runtime = TurnRuntimeManager(SQLiteSessionStore(isolated_env / "mid_index_nomatch.db"))
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    _session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "Explain the intuition of Lagrange duality and KKT conditions here",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_material_id": material_id,
            "reading_viewport": {"locator": 62},
            "knowledge_bases": [],
            "tools": [],
            "language": "en",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )
    wire_events = [ev async for ev in runtime.subscribe_turn(turn["id"], after_seq=0)]
    assert (await runtime.store.get_turn(turn["id"]))["status"] == "completed"

    # skip_kb_seed stayed False (confidence-gated), so rag actually executed,
    # yet its 0-source no_match notice was suppressed because ReadingCapability already sync-grounded p.62.
    assert any(call["name"] == "rag" for call in registry_no_match.executed)
    prompt_text = "\n".join(str(m.get("content") or "") for m in client.calls[0]["messages"])
    assert '<page locator="62">' in prompt_text
    assert "拉格朗日对偶函数定义" in prompt_text
    assert "no supporting passage" not in prompt_text.lower()
    assert "no citable passage" not in prompt_text.lower()
    assert "[Knowledge Base Context]" not in prompt_text

    emitted_sources = [
        src
        for ev in wire_events
        if ev.get("type") == "sources"
        for src in (ev.get("metadata") or {}).get("sources") or []
        if isinstance(src, dict)
    ]
    assert any(src.get("physical_page") == 62 and src.get("doc_id") == material_id for src in emitted_sources)

    done_ev = [ev for ev in wire_events if ev.get("type") == "done"][-1]
    posture = (done_ev.get("metadata") or {}).get("trust_posture_meta") or {}
    assert posture.get("posture") == "grounded"
    assert posture.get("evidence_basis") == "sources"

    # 2. Direct _retrieve_kb_seed_block checks: scanned_redirect (0 sources) suppressed on multi-page
    #    _viewport_plus_mentions; explicit KB, brief_query, and non-empty KB hits preserved.
    cap = ReadingCapability()
    base_meta = {
        MODE_KEY: True,
        MATERIAL_ID_KEY: material_id,
        VIEWPORT_KEY: {"locator": 62},
        "inherited_knowledge_base": {
            "name": "kb-pumpkin-mid",
            "source": "reading_material",
            "material_id": material_id,
        },
        "explicit_knowledge_bases": [],
    }
    ctx_scanned = UnifiedContext(
        session_id="s-scan-redir",
        user_message="结合当前页和 p.65 讲解强对偶与互补松弛条件",
        knowledge_bases=["kb-pumpkin-mid"],
        language="en",
        metadata=dict(base_meta),
    )
    block = await cap.pre_loop(ctx_scanned, StreamBus())
    assert block is not None and '<page locator="62">' in block.content and '<page locator="65">' in block.content
    assert cap.skip_kb_seed(ctx_scanned) is False
    assert ctx_scanned.extension("reading").get("sync_grounded_material") == material_id

    pipe_scanned = _make_pipeline(
        monkeypatch,
        _MinimalRegistry(
            rag_metadata={
                "content": "",
                "evidence_status": "scanned_redirect",
                "scanned_redirect": {"toc_status": "absent"},
            },
            rag_sources=[],
        ),
        _ScriptedClient([]),
        language="en",
    )
    assert await pipe_scanned._retrieve_kb_seed_block(ctx_scanned, StreamBus()) == ""

    # Explicit KB mount MUST NOT suppress the KB no_match notice.
    ctx_explicit = UnifiedContext(
        session_id="s-explicit-kb",
        user_message="Explain the intuition of Lagrange duality",
        knowledge_bases=["kb-pumpkin-mid"],
        language="en",
        metadata={**base_meta, "explicit_knowledge_bases": ["kb-pumpkin-mid"]},
    )
    assert await cap.pre_loop(ctx_explicit, StreamBus()) is not None
    pipe_explicit = _make_pipeline(
        monkeypatch,
        _MinimalRegistry(
            rag_metadata={"content": "", "evidence_status": "no_match"},
            rag_sources=[],
        ),
        _ScriptedClient([]),
        language="en",
    )
    explicit_seed = await pipe_explicit._retrieve_kb_seed_block(ctx_explicit, StreamBus())
    assert "[Knowledge Base Context]" in explicit_seed
    assert (
        "no citable passage" in explicit_seed.lower()
        or "no supporting passage" in explicit_seed.lower()
    )

    # Non-empty RAG hits with real sources MUST still be preserved alongside sync-grounded pages.
    ctx_hit = UnifiedContext(
        session_id="s-real-hit",
        user_message="Explain the intuition of Lagrange duality",
        knowledge_bases=["kb-pumpkin-mid"],
        language="en",
        metadata=dict(base_meta),
    )
    assert await cap.pre_loop(ctx_hit, StreamBus()) is not None
    pipe_hit = _make_pipeline(
        monkeypatch,
        _MinimalRegistry(
            rag_metadata={"content": "Verified KB passage on p.65.", "evidence_status": "matched"},
            rag_sources=[{"kb_name": "kb-pumpkin-mid", "physical_page": 65, "content": "Verified KB passage."}],
        ),
        _ScriptedClient([]),
        language="en",
    )
    hit_seed = await pipe_hit._retrieve_kb_seed_block(ctx_hit, StreamBus())
    assert "Verified KB passage on p.65." in hit_seed

    # Section-scope sync extraction also suppresses redundant 0-source inherited KB no_match.
    ctx_section = UnifiedContext(
        session_id="s-section-sync",
        user_message="Explain KKT complementarity in this section",
        knowledge_bases=["kb-pumpkin-mid"],
        language="en",
        metadata={
            **base_meta,
            "search_scope": {"scope": "section", "page_from": 60, "page_to": 66},
        },
    )
    sec_block = await cap.pre_loop(ctx_section, StreamBus())
    assert sec_block is not None and '<page locator="62">' in sec_block.content
    assert ctx_section.extension("reading").get("sync_grounded_material") == material_id
    pipe_sec = _make_pipeline(
        monkeypatch,
        _MinimalRegistry(
            rag_metadata={"content": "", "evidence_status": "no_match"},
            rag_sources=[],
        ),
        _ScriptedClient([]),
        language="en",
    )
    assert await pipe_sec._retrieve_kb_seed_block(ctx_section, StreamBus()) == ""

    # brief_query ("... If not, say so briefly.") MUST NOT suppress the KB no_match notice.
    ctx_brief = UnifiedContext(
        session_id="s-brief-kb",
        user_message="Does this book discuss Banach spaces? If not, say so briefly.",
        knowledge_bases=["kb-pumpkin-mid"],
        language="en",
        metadata=dict(base_meta),
    )
    assert await cap.pre_loop(ctx_brief, StreamBus()) is not None
    pipe_brief = _make_pipeline(
        monkeypatch,
        _MinimalRegistry(
            rag_metadata={"content": "", "evidence_status": "no_match"},
            rag_sources=[],
        ),
        _ScriptedClient([]),
        language="en",
    )
    brief_seed = await pipe_brief._retrieve_kb_seed_block(ctx_brief, StreamBus())
    assert "[Knowledge Base Context]" in brief_seed
    assert (
        "no citable passage" in brief_seed.lower()
        or "no supporting passage" in brief_seed.lower()
    )


@pytest.mark.asyncio
async def test_p1a_chinese_chapter_numerals_and_viewport_page_fallback(
    isolated_env: Path,
) -> None:
    """Chinese chapter numerals (一-二十 / 两) match both Chinese and Arabic outline headings without
    cross-matching (e.g. 第五章 vs 第十五章 or 5.2), and reading_viewport={'page': 61} works identically
    to {'locator': 61} in pre_loop_seed and pre_loop.
    """
    from deeptutor.capabilities.reading.capability import (
        _extract_mentioned_section_pages,
        _parse_chapter_num,
    )

    material_id = "13572468acefdb09"
    manifest = _ingest_textbook(
        material_id,
        filename="linalg_zh_chapters.pdf",
        title="线性代数复习讲义",
        total_pages=90,
        overrides={
            10: "第二章 矩阵及其运算与初等变换。",
            50: "第五章 特征值与相似：寻找合适的基。",
            51: "特征多项式与特征向量线性无关性。",
            60: "第 6 章 二次型与惯性定理。",
            61: "PDF 物理第 61 页：合同变换与正定二次型判别法。",
            70: "第十五章 复空间与酉矩阵拓展。",
            80: "第二十章 考研线代综合专题。",
        },
        outline=[
            OutlineEntry(locator=10, title="第二章 矩阵及其运算", level=1),
            OutlineEntry(locator=50, title="第五章 特征值与相似：寻找合适的基", level=1),
            OutlineEntry(locator=54, title="5.2 相似对角化", level=2),
            OutlineEntry(locator=60, title="第 6 章 二次型与正定性", level=1),
            OutlineEntry(locator=70, title="第十五章 复空间与酉矩阵拓展", level=1),
            OutlineEntry(locator=80, title="第二十章 考研线代综合专题", level=1),
        ],
    )
    store = ReadingStore()

    assert _parse_chapter_num("五") == 5
    assert _parse_chapter_num("两") == 2
    assert _parse_chapter_num("十") == 10
    assert _parse_chapter_num("十五") == 15
    assert _parse_chapter_num("二十") == 20
    assert _parse_chapter_num("十十") is None
    assert _parse_chapter_num("两十") is None
    assert _parse_chapter_num("0") is None

    # Both 第五章 and 第 5 章 resolve 第五章 (p.50) and NEVER match 第十五章 (p.70) or 5.2 (p.54).
    assert _extract_mentioned_section_pages(store, manifest, "请讲解第五章的特征值直观意义") == [50]
    assert _extract_mentioned_section_pages(store, manifest, "请讲解第 5 章的核心思路") == [50]
    assert _extract_mentioned_section_pages(store, manifest, "Explain Chapter 5 eigenvalues") == [50]
    # Chinese query matches Arabic outline heading and vice versa.
    assert _extract_mentioned_section_pages(store, manifest, "请讲解第六章的二次型") == [60]
    assert _extract_mentioned_section_pages(store, manifest, "请讲解第十五章") == [70]
    assert _extract_mentioned_section_pages(store, manifest, "请讲解第 15 章") == [70]
    assert _extract_mentioned_section_pages(store, manifest, "请讲解第二十章") == [80]
    assert _extract_mentioned_section_pages(store, manifest, "请讲解第两章和第 2 章") == [10]
    # Invalid chapter numeral does not crash or match.
    assert _extract_mentioned_section_pages(store, manifest, "请讲解第十十章") == []

    # reading_viewport={"page": 61} fallback works in both pre_loop_seed and pre_loop.
    cap = ReadingCapability()
    ctx_page_only = UnifiedContext(
        session_id="s-vp-page",
        user_message="请结合当前页和第五章说明正定与特征值的关系",
        language="zh",
        metadata={
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"page": 61},
        },
    )
    seed_line = cap.pre_loop_seed(ctx_page_only)
    assert "The reader is currently showing locator 61." in seed_line

    bus = StreamBus()
    events, consumer = await _collect_bus(bus)
    try:
        block = await cap.pre_loop(ctx_page_only, bus)
    finally:
        await bus.close()
        await consumer

    assert block is not None
    assert '<page locator="61">' in block.content
    assert '<page locator="50">' in block.content
    assert "正定二次型判别法" in block.content
    assert "寻找合适的基" in block.content
    emitted_pages = {
        src.get("physical_page")
        for ev in events
        if ev.type == StreamEventType.SOURCES
        for src in (ev.metadata or {}).get("sources") or []
        if isinstance(src, dict)
    }
    assert {50, 61}.issubset(emitted_pages)

    # Explicit locator still takes precedence over page; bool page is ignored safely.
    ctx_precedence = UnifiedContext(
        session_id="s-vp-prec",
        user_message="解释当前页",
        language="zh",
        metadata={
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"locator": 61, "page": 49},
        },
    )
    assert "locator 61." in cap.pre_loop_seed(ctx_precedence)

    ctx_bool = UnifiedContext(
        session_id="s-vp-bool",
        user_message="解释当前页",
        language="zh",
        metadata={
            MODE_KEY: True,
            MATERIAL_ID_KEY: material_id,
            VIEWPORT_KEY: {"page": True},
        },
    )
    assert cap.pre_loop_seed(ctx_bool) == ""


def test_p1b_normalize_emitted_sources_revision_backfill_and_timed_media_guard() -> None:
    """_normalize_emitted_sources backfills `revision` from `material_revision` (including 0)
    without clobbering an explicit `revision`, and never injects PDF `physical_page`/`doc_id`
    citation fields onto `video`/`audio` timed-media sources.
    """
    from deeptutor.agents.loop.agent_loop import _normalize_emitted_sources

    out = _normalize_emitted_sources(
        [
            {
                "type": "reading",
                "material_id": "mat-pdf-1",
                "material_revision": 4,
                "title": "pumpkin_book.pdf",
                "page": 62,
            },
            {
                "type": "reading",
                "material_id": "mat-pdf-0",
                "material_revision": 0,
                "title": "draft.pdf",
                "page": 1,
            },
            {
                "type": "reading",
                "material_id": "mat-pdf-keep",
                "material_revision": 2,
                "revision": 9,
                "title": "keep.pdf",
                "page": 5,
            },
            {
                "type": "reading",
                "material_id": "mat-video-1",
                "material_revision": 3,
                "render_mode": "video",
                "title": "lecture.vtt",
                "page": 1,
            },
            {
                "type": "reading",
                "material_id": "mat-audio-1",
                "material_revision": 2,
                "render_mode": "audio",
                "title": "podcast.vtt",
                "page": 2,
            },
        ]
    )

    assert len(out) == 5
    # Standard ReadMaterialTool PDF source gets revision + PDF citation identity.
    assert out[0]["revision"] == 4
    assert out[0]["material_revision"] == 4
    assert out[0]["doc_id"] == "mat-pdf-1"
    assert out[0]["physical_page"] == 62
    assert out[0]["locator"] == 62

    # Falsy 0 revision is still propagated.
    assert out[1]["revision"] == 0

    # Explicit revision is preserved.
    assert out[2]["revision"] == 9

    # Video and audio sources propagate revision but MUST NOT receive PDF doc_id/physical_page fields.
    for media_src, expected_rev in ((out[3], 3), (out[4], 2)):
        assert media_src["revision"] == expected_rev
        assert "doc_id" not in media_src
        assert "source_document_id" not in media_src
        assert "source_digest" not in media_src
        assert "physical_page" not in media_src
        assert "locator" not in media_src


@pytest.mark.asyncio
async def test_p1b_real_read_and_search_material_video_sources_never_get_pdf_fields(
    isolated_env: Path,
) -> None:
    """Real ReadMaterialTool / SearchMaterialTool sources omit ``render_mode`` on individual
    source dicts. ``_normalize_emitted_sources`` MUST still detect video/audio materials via
    ``render_modes`` cache or ``ReadingStore`` fallback so timed media never receives PDF
    ``doc_id`` / ``physical_page`` / ``locator`` citation pills while still backfilling ``revision``.
    """
    from deeptutor.agents.loop.agent_loop import _normalize_emitted_sources
    from deeptutor.capabilities.reading.tools import (
        MATERIAL_KWARG,
        ReadMaterialTool,
        SearchMaterialTool,
    )

    video_id = "f1e2d3c4b5a69788"
    ReadingStore().ingest_units(
        video_id,
        filename="eigen_lecture.vtt",
        units=[
            "00:00 Welcome to eigenvalues and diagonalization.",
            "01:15 Geometric multiplicity versus algebraic multiplicity.",
        ],
        unit="segment",
        title="Eigen Lecture",
        mime="text/vtt",
        extractor="youtube-captions",
        render_mode="video",
    )

    read_res = await ReadMaterialTool().execute(**{MATERIAL_KWARG: video_id, "locators": "1"})
    search_res = await SearchMaterialTool().execute(
        **{MATERIAL_KWARG: video_id, "query": "eigenvalues"}
    )
    assert read_res.sources and "render_mode" not in read_res.sources[0]
    assert search_res.sources and "render_mode" not in search_res.sources[0]

    # 1. ReadingStore fallback path (render_modes=None)
    norm_read = _normalize_emitted_sources(read_res.sources)
    norm_search = _normalize_emitted_sources(search_res.sources)
    for normalized in (norm_read, norm_search):
        assert len(normalized) == 1
        src = normalized[0]
        assert src["revision"] == 1
        assert "doc_id" not in src
        assert "source_document_id" not in src
        assert "source_digest" not in src
        assert "physical_page" not in src
        assert "locator" not in src

    # 2. Explicit render_modes mapping path (e.g. harvested by pipeline._dispatch_tool_calls)
    norm_cached = _normalize_emitted_sources(
        [
            {
                "type": "reading",
                "material_id": "virtual-audio-id",
                "material_revision": 7,
                "title": "podcast.vtt",
                "page": 3,
            }
        ],
        render_modes={"virtual-audio-id": "audio"},
    )
    assert norm_cached[0]["revision"] == 7
    assert "doc_id" not in norm_cached[0]
    assert "physical_page" not in norm_cached[0]


@pytest.mark.asyncio
async def test_p1a_turn_runtime_preserves_legacy_viewport_page_and_rejects_bool_and_empty_scan_probe(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end TurnRuntimeManager check:
    1. ``reading_viewport={'page': 61}`` survives TurnRequestPreparer + TurnExecutor into
       ``context.metadata['reading_viewport'] == {'locator': 61}`` and grounds p.61.
    2. ``reading_viewport={'page': True}`` is rejected (never coerced to locator 1).
    3. ``TOOL_RESULT`` with ``scanned_pdf_no_text_layer=True`` does NOT inflate
       ``trust_posture_meta`` into ``grounded``.
    """
    material_id = "5566778899aabbcc"
    _ingest_textbook(
        material_id,
        filename="linalg_legacy_vp.pdf",
        title="线性代数复习讲义",
        total_pages=80,
        overrides={61: "PDF 物理第 61 页：特征值与特征向量的定义及几何重数。"},
    )
    monkeypatch.setattr(
        "deeptutor.services.config.runtime_settings.load_system_settings",
        lambda: {"capability_routing_enabled": False},
    )
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            binding="openai",
            model="gpt-5.4",
            provider_name="openai",
            api_key="test-key",
            base_url="https://api.example.com/v1",
            api_version=None,
            context_window=128000,
        ),
    )

    captured_contexts: list[UnifiedContext] = []
    client = _ScriptedClient(
        [
            [
                _llm_chunk(
                    content="根据当前页 [p.61]，特征值满足特征方程且几何重数不超过代数重数。",
                    finish_reason="stop",
                )
            ]
        ]
    )
    pipeline = _make_pipeline(monkeypatch, _MinimalRegistry(), client, language="zh")

    class _CapturingOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured_contexts.append(context)
            bus = StreamBus()
            events, consumer = await _collect_bus(bus)
            try:
                result = await pipeline.run(context, bus)
            finally:
                await bus.close()
                await consumer
            for ev in events:
                yield ev
            yield StreamEvent(
                type=StreamEventType.DONE,
                source=context.active_capability,
                metadata=result.get("metadata") if isinstance(result, dict) else {},
            )

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", _CapturingOrchestrator)
    runtime = TurnRuntimeManager(SQLiteSessionStore(isolated_env / "legacy_vp_e2e.db"))
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())

    # 1. Legacy reading_viewport={"page": 61} survives end-to-end.
    _session, turn = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "请解释当前页的特征值定义",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_material_id": material_id,
            "reading_viewport": {"page": 61},
            "knowledge_bases": [],
            "tools": [],
            "language": "zh",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )
    wire_events = [ev async for ev in runtime.subscribe_turn(turn["id"], after_seq=0)]
    assert (await runtime.store.get_turn(turn["id"]))["status"] == "completed"
    assert captured_contexts[0].metadata.get("reading_viewport") == {"locator": 61}
    prompt_text = "\n".join(str(m.get("content") or "") for m in client.calls[0]["messages"])
    assert '<page locator="61">' in prompt_text
    done_ev = [ev for ev in wire_events if ev.get("type") == "done"][-1]
    assert (done_ev.get("metadata") or {}).get("trust_posture_meta", {}).get("posture") == "grounded"

    # 2. reading_viewport={"page": True} is rejected safely and never becomes locator 1.
    class _ScanEmptyOrchestrator:
        async def handle(self, context: UnifiedContext):
            captured_contexts.append(context)
            yield StreamEvent(
                type=StreamEventType.TOOL_RESULT,
                content="",
                source="immersive_reading",
                metadata={
                    "tool": "read_material",
                    "tool_metadata": {
                        "material_id": material_id,
                        "locators": [1],
                        "scanned_pdf_no_text_layer": True,
                    },
                },
            )
            yield StreamEvent(
                type=StreamEventType.CONTENT,
                content="该扫描页暂未提取到文字。",
                source="chat",
                metadata={"call_kind": "llm_final_response"},
            )
            yield StreamEvent(type=StreamEventType.DONE, source="chat", metadata={})

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", _ScanEmptyOrchestrator)
    _s2, turn2 = await runtime.start_turn(
        {
            "type": "start_turn",
            "content": "讲解这页扫描图",
            "capability": "chat",
            "workspace_mode": "immersive_reading",
            "reading_material_id": material_id,
            "reading_viewport": {"page": True},
            "knowledge_bases": [],
            "tools": [],
            "language": "zh",
            "pedagogy_turn": {"feynman_action": "skip_direct"},
        }
    )
    wire_events2 = [ev async for ev in runtime.subscribe_turn(turn2["id"], after_seq=0)]
    assert captured_contexts[1].metadata.get("reading_viewport") == {}
    done_ev2 = [ev for ev in wire_events2 if ev.get("type") == "done"][-1]
    posture2 = (done_ev2.get("metadata") or {}).get("trust_posture_meta") or {}
    assert posture2.get("locator_count") == 0
    assert posture2.get("posture") != "grounded"


@pytest.mark.asyncio
async def test_p1a_compound_chapter_section_priority_colon_headings_and_empty_scan_redirect(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify:
    1. Compound mentions like '第 6 章 6.2 对偶问题' / '第五章 5.2 相似对角化' resolve the narrower
       section span FIRST instead of letting the parent chapter crowd out the 5-page sync budget.
    2. If the subsection is missing from outline, parent chapter still serves as fallback;
       unrelated chapters ('对比第二章和 6.2') still resolve both.
    3. Colon-delimited headings ('五：特征值与相似', '5: Eigenvalues') match.
    4. When both viewport AND mentioned Chinese chapter opening page are empty/scanned,
       ``sync_grounded_material`` stays unset so ``scanned_redirect`` still surfaces.
    """
    from deeptutor.capabilities.reading.capability import (
        SYNC_MAX_PAGES,
        _extract_mentioned_section_pages,
    )

    material_id = "2468135790abcdef"
    manifest = _ingest_textbook(
        material_id,
        filename="pumpkin_ch6.pdf",
        title="南瓜书",
        total_pages=80,
        overrides={
            10: "第二章 模型评估与选择。",
            58: "第 6 章 支持向量机导论。",
            62: "6.2 对偶问题：拉格朗日乘子法。",
            63: "6.2 对偶问题推导第二页。",
            64: "6.2 强对偶与 Slater 条件。",
            65: "6.2 KKT 互补松弛条件。",
            66: "6.2 对偶问题的两个核心优势。",
        },
        outline=[
            OutlineEntry(locator=10, title="第二章 模型评估与选择", level=1),
            OutlineEntry(locator=50, title="五：特征值与相似", level=1),
            OutlineEntry(locator=54, title="5.2 相似对角化", level=2),
            OutlineEntry(locator=58, title="第 6 章 支持向量机", level=1),
            OutlineEntry(locator=62, title="6.2 对偶问题", level=2),
            OutlineEntry(locator=67, title="6.3 核函数", level=2),
        ],
    )
    store = ReadingStore()

    # 1. Narrower section 6.2 wins over parent chapter 6 so pages 62-65 are all extracted.
    pages_ch6_s62 = _extract_mentioned_section_pages(
        store,
        manifest,
        "请结合第 6 章 6.2 对偶问题推导 KKT 条件",
        viewport_locator=62,
        limit=SYNC_MAX_PAGES,
        expand_span=True,
    )
    assert pages_ch6_s62 == [62, 63, 64, 65]

    # 2. Missing subsection 6.9 falls back to chapter 6; distinct chapter 2 + 6.2 keeps both.
    pages_fallback = _extract_mentioned_section_pages(
        store,
        manifest,
        "请讲解第 6 章 6.9 拓展内容",
        limit=SYNC_MAX_PAGES,
        expand_span=True,
    )
    assert pages_fallback[0] == 58
    pages_cross = _extract_mentioned_section_pages(
        store,
        manifest,
        "对比第二章和 6.2 对偶问题",
        limit=SYNC_MAX_PAGES,
        expand_span=True,
    )
    assert 62 in pages_cross and 10 in pages_cross

    # 3. Colon-delimited Chinese chapter heading matches 第五章 / Chapter 5.
    assert _extract_mentioned_section_pages(store, manifest, "讲解第五章") == [50]
    assert _extract_mentioned_section_pages(store, manifest, "Explain Chapter 5") == [50]

    # 4. Empty/scanned viewport (p.10) + empty/scanned Chinese chapter (p.50..53) leaves sync_grounded_material unset.
    scan_id = "9988776655443322"
    scan_manifest = _ingest_textbook(
        scan_id,
        filename="scanned_book.pdf",
        title="扫描教材",
        total_pages=60,
        overrides={},
        outline=[OutlineEntry(locator=50, title="第五章 特征值", level=1)],
    )
    assert scan_manifest.unit_count == 60
    scan_units_dir = store._dir(scan_id) / "units"
    for empty_p in (10, 50, 51, 52, 53):
        (scan_units_dir / f"{empty_p:04d}.txt").write_text("", encoding="utf-8")
    cap = ReadingCapability()
    scan_ctx = UnifiedContext(
        session_id="s-empty-scan",
        user_message="请讲解第五章的核心定理",
        knowledge_bases=["kb-scan"],
        language="zh",
        metadata={
            MODE_KEY: True,
            MATERIAL_ID_KEY: scan_id,
            VIEWPORT_KEY: {"locator": 10},
            "inherited_knowledge_base": {
                "name": "kb-scan",
                "source": "reading_material",
                "material_id": scan_id,
            },
            "explicit_knowledge_bases": [],
        },
    )
    await cap.pre_loop(scan_ctx, StreamBus())
    assert not scan_ctx.extension("reading").get("sync_grounded_material")

    pipe_scan = _make_pipeline(
        monkeypatch,
        _MinimalRegistry(
            rag_metadata={
                "content": "",
                "evidence_status": "scanned_redirect",
                "scanned_redirect": {"toc_status": "absent"},
            },
            rag_sources=[],
        ),
        _ScriptedClient([]),
        language="zh",
    )
    seed_scan = await pipe_scan._retrieve_kb_seed_block(scan_ctx, StreamBus())
    assert "扫描教材文字稀少" in seed_scan


def test_p1b_clipped_evidence_1based_header_semicolon_sanitize_and_quick_check_phrases() -> None:
    """Verify:
    1. ``sync_turn_evidence_ledger`` extracts physical page from clipped ``source_context.py``
       headers (``PDF物理页 / PDF physical page (1-based): 61``) without trailing ``[End evidence]``.
    2. Semicolon-separated ``[p.61; p.62]`` is sanitized cleanly.
    3. ``has_explicit_quick_check_request`` covers ``做一道同类题`` / ``最后加一道小题`` /
       ``Give me a quick quiz`` while staying False on solve-my-problem prompts, and
       ``resolve_microcards_gate`` honors ``brief_page_answer``.
    """
    ctx = UnifiedContext(
        session_id="s-clipped-ev",
        user_message="解释特征值定义",
        language="zh",
    )
    clipped_seed = (
        "[Knowledge Base Context]\n"
        "[Source 1]\n"
        "[Evidence abcdef0123456789abcdef01]\n"
        "来源 / Source: 'linalg.pdf'\n"
        "PDF物理页 / PDF physical page (1-based): 61\n"
        "Physical page is separate from any printed page number in the passage.\n"
        "...[truncated]"
    )
    sync_turn_evidence_ledger(ctx, messages=[{"role": "user", "content": clipped_seed}])
    assert 61 in get_evidence_ledger(ctx).all_allowed_pages()

    sanitized_zh = format_grounding_review_summary(
        "请核对 [p.61; p.62] 处的公式条件。", language="zh"
    )
    assert "[p." not in sanitized_zh and "第 61 页、第 62 页" in sanitized_zh

    for q in ("做一道同类题", "最后加一道小题", "Give me a quick quiz"):
        assert has_explicit_quick_check_request(q) is True
    for non_quiz in ("帮我解一道题：求极限", "这道题怎么做？", "讲一下例 5.6 这道题"):
        assert has_explicit_quick_check_request(non_quiz) is False

    brief_ctx = UnifiedContext(
        session_id="s-brief-ext",
        user_message="这一页对特征值的定义是什么？",
        active_capability="chat",
        metadata={"_model_tier": "frontier"},
    )
    brief_ctx.extension("reading")["brief_page_answer"] = True
    assert resolve_microcards_gate(brief_ctx).enabled is False




