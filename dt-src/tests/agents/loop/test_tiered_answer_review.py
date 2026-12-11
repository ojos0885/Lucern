"""Tests for M10-Fast Tier 0/1/2 verification, query think policy, TurnEvidenceLedger,
KV-Cache preservation in loop_host & Tier 2, and same-turn RAG deduplication.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from deeptutor.agents.loop.agent_loop import AgentLoop
from deeptutor.agents.loop.deterministic_audit import (
    TurnEvidenceLedger,
    get_evidence_ledger,
    run_tier0_audit,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEventType
from deeptutor.core.tool_protocol import ToolResult
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.llm.query_think_policy import (
    classify_query_think_class,
    lowest_non_thinking_effort,
    resolve_auto_reasoning_effort,
)
from deeptutor.services.llm.reasoning_params import build_openai_compatible_reasoning_kwargs
from deeptutor.services.llm.request_cache import compare_requests, fingerprint_request
from deeptutor.services.model_router.policy import Tier, task_tier
from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts
from deeptutor.services.model_selection.tasks import TaskKind
from tests.agents.chat.test_agent_loop import _llm_chunk
from tests.agents.chat.test_kb_seed_context import (
    _PASSAGE,
    _ScriptedChatClient,
    _SeedRegistry,
    _collect_bus_events,
    _make_pipeline,
)


# ---------------------------------------------------------------------------
# Fast TaskKind & 0-token QueryThinkPolicy
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kind",
    [
        TaskKind.GROUNDED_FAST_CHECK,
        TaskKind.DOCUMENT_TREE_PLAN,
        TaskKind.QUERY_REWRITE,
    ],
)
def test_new_fast_task_kinds_route_to_fast_tier(kind: TaskKind) -> None:
    assert task_tier(kind.value) == Tier.FAST


def test_lowest_non_thinking_effort_respects_provider_support_matrix() -> None:
    dashscope_effort = lowest_non_thinking_effort("dashscope", "qwen3-235b-a22b")
    assert dashscope_effort in supported_reasoning_efforts("dashscope", "qwen3-235b-a22b")

    openai_o_effort = lowest_non_thinking_effort("openai", "o3-mini")
    supported_o = supported_reasoning_efforts("openai", "o3-mini")
    if supported_o:
        assert openai_o_effort in supported_o
        assert openai_o_effort != "none" or "none" in supported_o

    assert lowest_non_thinking_effort("openai", "gpt-test") is None


def test_classify_query_think_class_handles_skip_proof_and_four_classes() -> None:
    assert classify_query_think_class("第5页公式(3)是什么？") == "fact_lookup"
    assert classify_query_think_class("第5页定理1.2的证明在哪里？不用推导") == "fact_lookup"
    assert classify_query_think_class("请解释极大似然估计的核心思想") == "concept_explain"
    assert classify_query_think_class("请推导并证明高斯-马尔可夫定理") == "derivation_proof"
    assert classify_query_think_class("总结全书第1章到第5章的知识体系") == "cross_chapter_macro"


def test_resolve_auto_reasoning_effort_respects_explicit_override_and_legal_options() -> None:
    assert (
        resolve_auto_reasoning_effort(
            "第5页定义是什么？",
            binding="dashscope",
            model="qwen3-235b-a22b",
            explicit_effort="high",
        )
        == "high"
    )
    auto_effort = resolve_auto_reasoning_effort(
        "第5页定义是什么？",
        binding="dashscope",
        model="qwen3-235b-a22b",
        explicit_effort="auto",
    )
    assert auto_effort == lowest_non_thinking_effort("dashscope", "qwen3-235b-a22b")

    kwargs = build_openai_compatible_reasoning_kwargs(
        spec=None,
        binding="dashscope",
        model="qwen3-235b-a22b",
        reasoning_effort="auto",
        query="第5页定义是什么？",
    )
    assert kwargs == {"extra_body": {"enable_thinking": False}}


# ---------------------------------------------------------------------------
# TurnEvidenceLedger & Tier-0 Deterministic Audit (5 checks + Patch #18)
# ---------------------------------------------------------------------------


def test_turn_evidence_ledger_records_all_contracts() -> None:
    ctx = UnifiedContext(session_id="ledger-1")
    ledger = get_evidence_ledger(ctx)
    assert isinstance(ledger, TurnEvidenceLedger)
    ledger.record_pages("mat-1", [3, 4], texts=["$$E = mc^2$$", "$y = 2x + 3$"], max_unit_count=12)
    ledger.record_source_ids(["S1", "rd-1"])
    ledger.update_confidence(0.85)
    assert ledger.all_allowed_pages() == {3, 4}
    assert ledger.max_unit_count() == 12
    assert "S1" in ledger.allowed_source_ids
    assert ledger.retrieval_confidence == pytest.approx(0.85)
    assert not ledger.searched_whole_book
    ledger.mark_whole_book_searched()
    assert ledger.searched_whole_book


def test_tier0_check1_structured_citations_and_patch18_natural_language() -> None:
    ledger = TurnEvidenceLedger()
    ledger.record_pages("book", [3, 4], texts=["正文提到公式 $y = 2x + 3$"], max_unit_count=12)

    # Valid structured citation passes (<5ms)
    ok = run_tier0_audit("根据教材推导得到结论 [p.3]。", ledger, has_grounding=True)
    assert ok.passed is True
    assert ok.elapsed_ms < 50

    # Hallucinated structured physical page -> Hard violation
    bad = run_tier0_audit("结论见推导 [p.99]。", ledger, has_grounding=True)
    assert bad.passed is False
    assert bad.has_hard_violation is True
    assert bad.invalid_pages == (99,)
    assert any(v.code == "illegal_page_citation" and v.severity == "hard" for v in bad.violations)

    # Patch #18: natural-language `第 1 页` in the SAME sentence as valid `[p.3]` is exempt
    patch18_same_sentence = run_tier0_audit(
        "如 [p.3] 所述，此处延续了原文第 1 页对记号的约定。",
        ledger,
        has_grounding=True,
    )
    assert patch18_same_sentence.passed is True
    assert patch18_same_sentence.has_hard_violation is False

    # Patch #18: standalone natural-language `第 2 页` within [1, max_unit_count=12] is Soft, never Hard
    patch18_soft = run_tier0_audit(
        "文中在前面第 2 页给出了背景介绍。",
        ledger,
        has_grounding=True,
    )
    assert patch18_soft.has_hard_violation is False
    assert any(v.code == "illegal_page_citation" and v.severity == "soft" for v in patch18_soft.violations)

    # Patch #18: natural-language `第 99 页` > max_unit_count=12 is Hard
    patch18_oob = run_tier0_audit(
        "文中在第 99 页给出了完整定理。",
        ledger,
        has_grounding=True,
    )
    assert patch18_oob.has_hard_violation is True


def test_tier0_checks_2_3_4_5() -> None:
    ledger = TurnEvidenceLedger()
    ledger.record_pages(
        "book",
        [5],
        texts=["定理给出公式：$$y = 2x + 3$$，其中 $x > 0$。"],
        max_unit_count=20,
    )
    ledger.update_confidence(0.9)

    # Check 2: formula self-contradiction
    c2 = run_tier0_audit("公式 $x+y$ 中不含变量 $x$。", ledger, has_grounding=True)
    assert c2.has_hard_violation is True
    assert any(v.code == "formula_self_contradiction" for v in c2.violations)

    # Check 3: evidence formula denial conflict
    c3 = run_tier0_audit("本页原文未给出具体公式，只做了文字描述。", ledger, has_grounding=True)
    assert c3.has_hard_violation is True
    assert any(v.code == "evidence_formula_denial" for v in c3.violations)

    # Check 4: unverified global absence before whole_book_searched
    c4 = run_tier0_audit("整本书中都没有提到该定理。", ledger, has_grounding=True)
    assert any(v.code == "unverified_global_absence" for v in c4.violations)
    ledger.mark_whole_book_searched()
    c4_ok = run_tier0_audit("整本书中都没有提到该定理。", ledger, has_grounding=True)
    assert not any(v.code == "unverified_global_absence" for v in c4_ok.violations)

    # Check 5: formula sign/value mismatch
    c5 = run_tier0_audit("根据该页公式为 $y = -2x + 3$。", ledger, has_grounding=True)
    assert any(v.code == "formula_sign_or_value_mismatch" for v in c5.violations)


# ---------------------------------------------------------------------------
# Tier 1 Async Real-time Streaming + Observation Fallback + Turn Latency
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tier1_streams_in_one_call_and_emits_observation_on_timeout_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import deeptutor.services.llm as llm_mod

    async def slow_complete(**_kwargs: Any) -> str:
        await asyncio.sleep(5.0)
        return '{"ok": false, "summary": "never reached"}'

    monkeypatch.setattr(llm_mod, "complete", slow_complete)

    # Use a tiny timeout via patching run_tier1_fast_check default or module constant
    import deeptutor.agents.loop.deterministic_audit as audit_mod

    monkeypatch.setattr(audit_mod, "_TIER1_TIMEOUT_SECONDS", 0.05)

    client = _ScriptedChatClient(
        [
            [
                _llm_chunk(content="根据教材推导，"),
                _llm_chunk(content="该结论见 [p.99]。", finish_reason="stop"),
            ]
        ]
    )
    registry = _SeedRegistry(metadata={"content": _PASSAGE})
    pipeline = _make_pipeline(monkeypatch, registry, client)
    ctx = UnifiedContext(
        session_id="tier1-stream",
        user_message="解释教材第4页的结论",
        knowledge_bases=["book"],
        language="zh",
        metadata={"turn_id": "t-tier1"},
    )
    # Seed page 4 only so [p.99] is an unverified Hard citation violation
    get_evidence_ledger(ctx).record_pages("book", [4], texts=[_PASSAGE], max_unit_count=10)

    bus = StreamBus()
    events, consumer = await _collect_bus_events(bus)
    try:
        payload = await pipeline.run(ctx, bus)
    finally:
        await bus.close()
        await consumer

    assert client.call_count == 1
    assert "".join(e.content for e in events if e.type == StreamEventType.CONTENT) == "根据教材推导，该结论见 [p.99]。"
    observations = [
        e for e in events if e.type == StreamEventType.OBSERVATION
        and (e.metadata or {}).get("trace_kind") == "grounding_correction"
    ]
    assert len(observations) == 1
    assert observations[0].metadata["severity"] == "danger"
    assert any(v["severity"] == "hard" for v in observations[0].metadata["violations"])
    assert 99 in observations[0].metadata["invalid_pages"]
    lat = ctx.extension("turn_latency")
    assert lat["schema"] == "lucern.turn_latency.v1"
    assert lat["review_tier"] == "tier1_async_patch"
    assert lat["llm_calls_count"] == 1
    assert payload["metadata"]["turn_latency"]["review_tier"] == "tier1_async_patch"


# ---------------------------------------------------------------------------
# Tier 2 IRON RULE: tool_choice="none" 400 fallback NEVER falls back to "auto"
# ---------------------------------------------------------------------------


class _Fake400Error(Exception):
    def __init__(self, body: str) -> None:
        super().__init__(body)
        self.status_code = 400
        self.body = body


@pytest.mark.asyncio
async def test_tier2_tool_choice_none_400_strips_tools_and_never_uses_auto(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded_kwargs: list[dict[str, Any]] = []

    async def _chunk_gen(content: str):
        yield _llm_chunk(content=content, finish_reason="stop")

    class _FakeCompletions:
        async def create(self, **kwargs: Any):
            recorded_kwargs.append(dict(kwargs))
            # First call (Round 1) uses tool_choice="auto" -> succeeds with draft
            if len(recorded_kwargs) == 1:
                return _chunk_gen("Unverified draft.")
            # Second call (Tier-2 Review) carries tool_choice="none" -> simulate 400 rejection
            if kwargs.get("tool_choice") == "none":
                raise _Fake400Error("tool_choice: 'none' is not supported by this model")
            # Third call (fallback retry) MUST strip tools and tool_choice (NEVER "auto"!)
            return _chunk_gen("Checked answer after strip.")

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    pipeline = _make_pipeline(monkeypatch, _SeedRegistry(), fake_client)
    ctx = UnifiedContext(
        session_id="tier2-iron-rule",
        user_message="Explain the book.",
        knowledge_bases=["book"],
        language="en",
        metadata={"turn_id": "t-tier2-iron", "strict_answer_review": True},
    )
    bus = StreamBus()
    events, consumer = await _collect_bus_events(bus)
    try:
        await pipeline.run(ctx, bus)
    finally:
        await bus.close()
        await consumer

    assert len(recorded_kwargs) == 3
    assert recorded_kwargs[1].get("tool_choice") == "none"
    assert recorded_kwargs[1].get("tools")
    retry_call = recorded_kwargs[2]
    assert "tools" not in retry_call
    assert "tool_choice" not in retry_call
    assert "".join(e.content for e in events if e.type == StreamEventType.CONTENT) == "Checked answer after strip."


# ---------------------------------------------------------------------------
# loop_host.py keeps _MATERIAL_LOOKUPS in Round 2 schemas for KV-Cache
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_loop_host_keeps_material_lookup_schemas_in_round2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool_schemas = [
        {"type": "function", "function": {"name": "read_material", "parameters": {"type": "object"}}},
        {"type": "function", "function": {"name": "search_material", "parameters": {"type": "object"}}},
        {"type": "function", "function": {"name": "web_search", "parameters": {"type": "object"}}},
    ]

    class _CountingRegistry(_SeedRegistry):
        async def execute(self, name: str, **kwargs: Any) -> ToolResult:
            self.executed.append({"name": name, "kwargs": kwargs})
            return ToolResult(
                content="Short material content",
                metadata={"material_id": "mat-short", "hits": []},
            )

    client = _ScriptedChatClient(
        [
            [
                _llm_chunk(
                    tool_calls=[
                        {
                            "id": "m1",
                            "name": "search_material",
                            "arguments": '{"query": "foo", "material_id": "mat-short"}',
                        }
                    ],
                    finish_reason="tool_calls",
                )
            ],
            [_llm_chunk(content="Grounded answer from checked material.", finish_reason="stop")],
        ]
    )
    pipeline = _make_pipeline(monkeypatch, _CountingRegistry(), client)
    ctx = UnifiedContext(
        session_id="host-cache",
        user_message="Check material",
        language="zh",
        metadata={"turn_id": "t-host"},
    )
    ctx.extension("reading")["short_lookup"] = "mat-short"
    loop = AgentLoop(
        pipeline=pipeline,
        context=ctx,
        stream=StreamBus(),
        client=client,
        enabled_tools=["read_material", "search_material", "web_search"],
        tool_schemas=tool_schemas,
    )
    await loop.run()

    assert client.call_count == 2
    assert client.calls[0].get("tools") == tool_schemas
    assert client.calls[1].get("tools") == tool_schemas
    diff = compare_requests(
        fingerprint_request(client.calls[0]["messages"], client.calls[0].get("tools"), {"model": "gpt-test"}),
        fingerprint_request(client.calls[1]["messages"], client.calls[1].get("tools"), {"model": "gpt-test"}),
    )
    assert diff["first_change"] == "append"
    assert client.calls[1]["messages"][-1]["role"] == "user"
    assert "search_material" in str(client.calls[1]["messages"][-1]["content"])


# ---------------------------------------------------------------------------
# Same-turn RAG deduplication (Jaccard >= 0.85)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_turn_rag_cache_deduplicates_near_identical_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    class _CountingRagRegistry:
        def get(self, name: str):
            return SimpleNamespace(name=name)

        async def execute(self, name: str, **kwargs: Any) -> ToolResult:
            calls.append({"name": name, "kwargs": kwargs})
            return ToolResult(content="RAG passage", metadata={"content": "RAG passage"})

    pipeline = _make_pipeline(monkeypatch, _CountingRagRegistry(), _ScriptedChatClient([]))
    ctx = UnifiedContext(session_id="rag-cache", user_message="test", language="en")
    bus = StreamBus()

    await pipeline._execute_tool_call(
        "rag",
        {"query": "explain gradient descent optimization method", "kb_name": "book"},
        stream=bus,
        context=ctx,
    )
    # Word-reordered near-identical query (Jaccard = 1.0 >= 0.85) -> hits same-turn cache!
    await pipeline._execute_tool_call(
        "rag",
        {"query": "gradient descent optimization method explain", "kb_name": "book"},
        stream=bus,
        context=ctx,
    )
    # Different KB -> does NOT hit cache
    await pipeline._execute_tool_call(
        "rag",
        {"query": "gradient descent optimization method explain", "kb_name": "other_book"},
        stream=bus,
        context=ctx,
    )

    assert len(calls) == 2
    assert ctx.extension("rag_turn_cache")["hits"] == 1
