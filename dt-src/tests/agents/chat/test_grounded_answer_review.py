"""Publication, recovery, replay and call-budget checks for textbook answers."""
import asyncio
import json
from pathlib import Path

import pytest
import yaml

from deeptutor.agents.loop.answer_review import (
    formula_absence_conflicts,
    needs_answer_review,
    resolve_answer_review_mode,
    review_messages,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEventType
from deeptutor.core.trace import ANSWER_BEARING_CALL_KINDS
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.llm import LLMProviderTransportError
from deeptutor.services.llm.request_cache import compare_requests, fingerprint_request
from tests.agents.chat.test_agent_loop import _llm_chunk
from tests.agents.chat.test_kb_seed_context import (
    _PASSAGE, _SeedRegistry, _ScriptedChatClient, _collect_bus_events, _make_pipeline,
)


async def run(pipeline, context):
    bus = StreamBus()
    events, consumer = await _collect_bus_events(bus)
    try:
        await pipeline.run(context, bus)
    finally:
        await bus.close()
        await consumer
    return events


def context():
    return UnifiedContext(session_id="review-test", user_message="Explain the book.",
                          knowledge_bases=["book"], language="en",
                          metadata={"turn_id": "t1", "strict_answer_review": True})


_CLAIM_CASES = yaml.safe_load(
    (Path(__file__).resolve().parents[2] / "fixtures" / "grounded_review_claims.yaml").read_text(encoding="utf-8")
)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", _CLAIM_CASES, ids=lambda case: case["id"])
@pytest.mark.parametrize("draft_key", ["supported_answer", "unsupported_answer"])
async def test_claim_review_receives_labeled_draft_evidence_and_localized_rules(monkeypatch, tmp_path, case, draft_key):
    """Replay both labels to inspect the real review request, not a model's grading."""
    from deeptutor.services.path_service import PathService
    from deeptutor.services.rag.pipelines.native.source_context import format_source_context

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setattr(PathService, "_instance", PathService(workspace_root=tmp_path / "data"))
    passages = []
    for position, (page, body) in enumerate(case["pages"].items(), start=1):
        source = {
            "document_key": "study-notes.pdf", "source_digest": "c" * 64, "source_schema_version": 1,
            "page_index": page - 1, "page_status": "searchable",
        }
        passages.append(format_source_context(body, source, position=position))

    registry = _SeedRegistry(metadata={"content": "\n\n".join(passages)})
    client = _ScriptedChatClient([
        [_llm_chunk(content=case[draft_key], finish_reason="stop")],
        [_llm_chunk(content="End of scripted replay.", finish_reason="stop")],
    ])
    pipeline = _make_pipeline(monkeypatch, registry, client, language=case["language"])
    ctx = context()
    ctx.language = case["language"]
    ctx.user_message = case["question"]
    scope = case.get("search_scope", {})
    ctx.metadata["search_scope"] = scope
    await run(pipeline, ctx)

    assert [call["name"] for call in registry.executed] == ["rag"]
    assert all(registry.executed[0]["kwargs"].get(key) == value for key, value in scope.items())
    assert len(client.calls) == 2
    assert any(t["function"]["name"] == "rag" for t in client.calls[0]["tools"])
    review = client.calls[-1]
    assert review.get("tools") == client.calls[0].get("tools")
    assert review.get("tool_choice") == "none"
    diff = compare_requests(
        fingerprint_request(client.calls[0]["messages"], client.calls[0].get("tools"), {"model": "gpt-test"}),
        fingerprint_request(review["messages"], review.get("tools"), {"model": "gpt-test"}),
    )
    assert diff["first_change"] == "append"
    messages = review["messages"]
    evidence = "\n".join(m["content"] for m in messages[:-2] if isinstance(m.get("content"), str))
    assert case["question"] in evidence
    assert all(passage in evidence for passage in passages)
    assert messages[-2]["content"] == case[draft_key]
    rules = {
        "zh": ("行列标题", "真值或参考值", "原文指明的行列", "全书或后文",
               "草稿中已有原文依据的对象及量词", "原文对扩展范围的支持", "统计量行"),
        "en": ("row and column headings", "true or reference value", "rows or columns", "whole book or for what follows",
               "Preserve the draft's objects and quantifiers", "evidence for the wider scope", "statistic rows separately"),
    }
    assert all(rule in messages[-1]["content"] for rule in rules[case["language"]])


@pytest.mark.parametrize("capability,kbs,expected", [
    (None, ["book"], True), ("chat", ["book"], True), (None, [], False),
    ("mastery_path", ["book"], False), ("immersive_reading", ["book"], False),
    ("deep_solve", ["book"], False),
])
def test_review_scope_preserves_other_capability_protocols(capability, kbs, expected):
    ctx = UnifiedContext(
        active_capability=capability,
        knowledge_bases=kbs,
        metadata={"strict_answer_review": True},
    )
    assert needs_answer_review(ctx) is expected


def test_default_review_mode_is_tier1_for_grounded_chat_and_tier0_otherwise():
    assert resolve_answer_review_mode(UnifiedContext(active_capability=None, knowledge_bases=["book"])) == "tier1_async_patch"
    assert resolve_answer_review_mode(UnifiedContext(active_capability="chat", knowledge_bases=["book"])) == "tier1_async_patch"
    assert resolve_answer_review_mode(UnifiedContext(active_capability=None, knowledge_bases=[])) == "tier0_audit"
    assert resolve_answer_review_mode(UnifiedContext(active_capability="deep_solve", knowledge_bases=["book"])) == "tier0_audit"


@pytest.mark.parametrize("capability,material_id,expected", [
    (None, "material-1", True), ("chat", "material-1", True),
    ("chat", "", False), ("chat", "  ", False), ("chat", None, False),
    ("chat", {"id": "not-a-material-id"}, False),
    ("mastery_path", "material-1", False), ("immersive_reading", "material-1", False),
    ("deep_solve", "material-1", False),
])
def test_open_reading_material_is_reviewed_without_a_separate_kb(capability, material_id, expected):
    ctx = UnifiedContext(active_capability=capability, knowledge_bases=[],
                         metadata={"reading_material_id": material_id, "strict_answer_review": True})
    assert needs_answer_review(ctx) is expected


@pytest.mark.parametrize("material_id,grounded", [("reading-1", True), ("", False), ("  ", False), (None, False), ({"id": "bad"}, False)])
def test_active_material_does_not_receive_missing_textbook_notice(material_id, grounded):
    from deeptutor.core.grounding import has_textbook_grounding, should_withhold_local_tools, turn_guard_notice
    args = {"reading_material_id": material_id}
    assert has_textbook_grounding(**args) is grounded
    assert bool(turn_guard_notice(**args, user_text="解释资料第1页", language="zh")) is not grounded
    assert should_withhold_local_tools(**args, user_text="解释资料第1页") is not grounded


@pytest.mark.parametrize("reference", [{"book_references": [{"book_id": "book-1", "page_ids": ["p1"]}]}, {"reading_references": [{"material_id": "reading-1", "revision": 1, "locators": [1]}]}])
def test_real_reference_contracts_count_as_grounding(reference):
    from deeptutor.core.grounding import turn_guard_notice
    assert turn_guard_notice(**reference, user_text="解释资料第1页", language="zh") == ""


@pytest.mark.asyncio
async def test_review_distinguishes_searched_empty_lookup_from_unsearched_source(monkeypatch):
    def responses():
        return _ScriptedChatClient([
            [_llm_chunk(content="A draft.", finish_reason="stop")],
            [_llm_chunk(content="Only the reviewed answer.", finish_reason="stop")],
        ])

    for metadata, expected in [({"evidence_status": "no_match"}, True), ({"error_type": "failed"}, False)]:
        client = responses()
        pipeline = _make_pipeline(monkeypatch, _SeedRegistry(metadata=metadata), client)
        ctx = context()
        ctx.user_message = 'Does this book mention "the printed term"?'
        await run(pipeline, ctx)
        directive = client.calls[-1]["messages"][-1]["content"]
        assert ("The learner is looking up a topic" in directive) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(("metadata", "search_scope", "receipt", "executed"), [
    ({"evidence_status": "no_match"}, {}, "returned no citable passage", True),
    ({"content": "Nearby terminology in a different chapter."}, {}, "Nearby terminology", True),
    ({"error_type": "backend_error"}, {}, "No verified search result yet", True),
    ({"needs_reindex": True}, {}, "No verified search result yet", True),
    ({}, {}, "No verified search result yet", True),
    ({"error_type": "page_scope_unavailable"}, {"scope": "section", "page_from": 2, "page_to": 4},
     "could not be searched", True),
    ({}, {"scope": "selected"}, "has not yet been searched", False),
])
async def test_brief_fallback_reaches_first_request_and_review_with_actual_search_status(
    monkeypatch, metadata, search_scope, receipt, executed,
):
    client = _ScriptedChatClient([
        [_llm_chunk(content="Draft.", finish_reason="stop")],
        [_llm_chunk(content="Checked response.", finish_reason="stop")],
    ])
    registry = _SeedRegistry(metadata=metadata)
    pipeline = _make_pipeline(monkeypatch, registry, client)
    ctx = context()
    topic = "How does drift affect the fitted spectrum"
    ctx.user_message = f"Only use the selected textbook. {topic}? If you can't find it, just say so."
    ctx.metadata.update(search_scope=search_scope, explicit_knowledge_bases=[])
    events = await run(pipeline, ctx)
    assert [c["kwargs"]["query"] for c in registry.executed] == ([topic] if executed else [])
    if executed and search_scope:
        assert registry.executed[0]["kwargs"].items() >= search_scope.items()
    first = client.calls[0]["messages"][-1]["content"]
    review = client.calls[-1]["messages"]
    assert ctx.user_message in first and receipt in first and receipt in json.dumps(review)
    cue = "The learner asks for a direct response"
    assert cue in first and cue in review[-1]["content"]
    assert not (receipt != "returned no citable passage" and "returned no citable passage" in first)
    assert any(t["function"]["name"] == "rag" for t in client.calls[0]["tools"])
    assert len(client.calls) == 2
    assert all(cue not in (event.content or "") for event in events)


@pytest.mark.asyncio
async def test_tool_round_claims_are_checked_before_publication(monkeypatch):
    client = _ScriptedChatClient([
        [_llm_chunk(content="Unchecked tool-round claim.", tool_calls=[{"id": "evidence-call", "name": "rag", "arguments": '{"query":"explain","kb_name":"book"}'}], finish_reason="tool_calls")],
        [_llm_chunk(content="Unchecked final draft.", finish_reason="stop")],
        [_llm_chunk(content="Checked full answer.", finish_reason="stop")],
    ])
    pipeline = _make_pipeline(monkeypatch, _SeedRegistry(), client)
    ctx = context();events = await run(pipeline, ctx)
    assert "".join(e.content for e in events if e.type == StreamEventType.CONTENT) == "Checked full answer."
    assert [e for e in events if e.type == StreamEventType.RESULT][-1].metadata["response"] == "Checked full answer."
    review_input = json.dumps(client.calls[-1]["messages"])
    assert "Unchecked tool-round claim." in review_input and _PASSAGE in review_input
    durable = json.dumps(ctx.runtime.model_turn)
    assert "Unchecked tool-round claim." not in durable and "Unchecked final draft." not in durable
    assert "evidence-call" in durable and _PASSAGE in durable


@pytest.mark.asyncio
async def test_repeated_whole_book_searches_shorten_model_requests_only(monkeypatch):
    import hashlib

    from deeptutor.services.rag.pipelines.native.source_context import format_source_context

    proof = "The reference defines the outcome and its sample space. " * 6
    row = {
        "document_key": "probability.pdf", "source_digest": "c" * 64, "page_index": 24,
        "source_schema_version": 1, "page_status": "searchable", "evidence_text": proof,
        "evidence_sha256": hashlib.sha256(proof.encode()).hexdigest(),
        "evidence_text_characters": len(proof), "evidence_text_truncated": False,
    }
    full = format_source_context(proof, row, position=1)
    registry = _SeedRegistry(metadata={"provider": "llamaindex", "sources": [row], "content": full})
    lookups = [
        {"id": call, "name": "rag", "arguments": json.dumps({"query": query, "kb_name": "book"})}
        for call, query in (("r1", "sample space"), ("r2", "definition and example"))
    ]
    client = _ScriptedChatClient([
        [_llm_chunk(tool_calls=lookups, finish_reason="tool_calls")],
        [_llm_chunk(content="First draft.", finish_reason="stop")],
        [_llm_chunk(content="Checked answer.", finish_reason="stop")],
    ])
    pipeline = _make_pipeline(monkeypatch, registry, client)
    ctx = context()
    events = await run(pipeline, ctx)
    for request in client.calls[1:]:
        tools = [m for m in request["messages"] if m.get("name") == "rag"]
        assert len(tools) == 2
        assert tools[0]["content"] == full
        assert "Identical passage" in tools[1]["content"] and proof not in tools[1]["content"]
        assert tools[1]["tool_call_id"] == "r2" and full.splitlines()[-1] in tools[1]["content"]
    emitted = [e.content for e in events if e.type == StreamEventType.TOOL_RESULT]
    assert emitted == [full, full]
    durable = json.dumps(ctx.runtime.model_turn)
    assert durable.count(proof) >= 2 and "Identical passage" not in durable
    assert "".join(e.content for e in events if e.type == StreamEventType.CONTENT) == "Checked answer."


@pytest.mark.asyncio
async def test_reading_without_kb_withholds_unreviewed_draft(monkeypatch):
    client = _ScriptedChatClient([
        [_llm_chunk(content="Unreviewed reading explanation.", finish_reason="stop")],
        [_llm_chunk(content="Checked reading explanation.", finish_reason="stop")],
    ])
    pipeline = _make_pipeline(monkeypatch, _SeedRegistry(), client)
    ctx = UnifiedContext(session_id="reading-review", user_message="Explain the open material.",
                         knowledge_bases=[], active_capability="chat", language="en",
                         metadata={"reading_material_id": "reading-fixture", "turn_id": "reading-turn", "strict_answer_review": True})
    events = await run(pipeline, ctx)
    published = "".join(e.content for e in events if e.type == StreamEventType.CONTENT)
    assert published == "Checked reading explanation."
    assert [e for e in events if e.type == StreamEventType.RESULT][-1].metadata["response"] == published
    assert client.call_count == 2
    assert "Unreviewed reading explanation." in json.dumps(client.calls[-1]["messages"])
    assert "[p.N]" in client.calls[-1]["messages"][-1]["content"]
    assert client.calls[-1].get("tools") == client.calls[0].get("tools")
    if client.calls[0].get("tools"):
        assert client.calls[-1].get("tool_choice") == "none"
    assert "Unreviewed reading explanation." not in json.dumps(ctx.runtime.model_turn)


def test_review_budget_trimming_cannot_mutate_actual_history():
    messages = [{"role": "user", "content": [{"type": "text", "text": "Evidence"}]}]
    copied = review_messages(messages, "Draft", "Check")
    copied[0]["content"][0]["text"] = "trimmed"
    assert messages[0]["content"][0]["text"] == "Evidence"


@pytest.mark.asyncio
@pytest.mark.parametrize("reading", [False, True])
async def test_reader_instruction_does_not_replace_ordinary_kb_review(monkeypatch, reading):
    client = _ScriptedChatClient([
        [_llm_chunk(content="Unreviewed draft.", finish_reason="stop")],
        [_llm_chunk(content="Reviewed answer.", finish_reason="stop")],
    ])
    pipeline = _make_pipeline(monkeypatch, _SeedRegistry(), client)
    monkeypatch.setitem(pipeline._prompts, "grounded_answer_review", {
        **pipeline._prompts["grounded_answer_review"],
        "instruction": "GENERAL_REVIEW_ONLY", "reading_instruction": "READER_REVIEW_ONLY",
        "reading_citations": "READER_CITATION_RULE",
    })
    ctx = context()
    if reading:
        ctx.metadata["reading_material_id"] = "reading-fixture"
    events = await run(pipeline, ctx)
    directive = client.calls[-1]["messages"][-1]["content"]
    assert directive == ("READER_REVIEW_ONLY\n\nREADER_CITATION_RULE" if reading else "GENERAL_REVIEW_ONLY")
    assert "".join(e.content for e in events if e.type == StreamEventType.CONTENT) == "Reviewed answer."


@pytest.mark.asyncio
async def test_explicitly_empty_reader_review_fails_closed(monkeypatch):
    client = _ScriptedChatClient([[_llm_chunk(content="Private draft.", finish_reason="stop")]])
    pipeline = _make_pipeline(monkeypatch, _SeedRegistry(), client)
    monkeypatch.setitem(pipeline._prompts["grounded_answer_review"], "reading_instruction", "")
    ctx = context();ctx.metadata["reading_material_id"] = "reading-fixture"
    with pytest.raises(LLMProviderTransportError):
        await run(pipeline, ctx)
    assert client.call_count == 1


@pytest.mark.asyncio
async def test_only_reviewed_answer_reaches_content_result_and_model_history(monkeypatch):
    client = _ScriptedChatClient([
        [_llm_chunk(content="Unsupported draft.", finish_reason="stop")],
        [_llm_chunk(content="Corrected answer.", finish_reason="stop")],
    ])
    pipeline = _make_pipeline(monkeypatch, _SeedRegistry(), client)
    ctx = context()
    events = await run(pipeline, ctx)
    contents = [e for e in events if e.type == StreamEventType.CONTENT]
    assert "".join(e.content for e in contents) == "Corrected answer."
    assert all(e.metadata["call_kind"] in ANSWER_BEARING_CALL_KINDS for e in contents)
    assert all(e.metadata.get("grounded_answer_review") is True for e in contents)
    assert [e for e in events if e.type == StreamEventType.RESULT][-1].metadata["response"] == "Corrected answer."
    assert client.call_count == 2
    assert client.calls[1].get("tools") == client.calls[0].get("tools")
    assert client.calls[1].get("tool_choice") == "none"
    assert compare_requests(
        fingerprint_request(client.calls[0]["messages"], client.calls[0].get("tools"), {"model": "gpt-test"}),
        fingerprint_request(client.calls[1]["messages"], client.calls[1].get("tools"), {"model": "gpt-test"}),
    )["first_change"] == "append"
    assert _PASSAGE in json.dumps(client.calls[1]["messages"])
    assert "Unsupported draft." in json.dumps(client.calls[1]["messages"])
    assert "Unsupported draft." not in json.dumps(ctx.runtime.model_turn)
    assert "Corrected answer." in json.dumps(ctx.runtime.model_turn)
    assert ctx.user_message == "Explain the book."
    assert ctx.runtime.provider_response_state is None


@pytest.mark.asyncio
async def test_truncated_draft_is_never_published_or_retained_as_answer(monkeypatch):
    client = _ScriptedChatClient([
        [_llm_chunk(content="Wrong partial ", finish_reason="length")],
        [_llm_chunk(content="continued draft.", finish_reason="stop")],
        [_llm_chunk(content="Checked whole answer.", finish_reason="stop")],
    ])
    pipeline = _make_pipeline(monkeypatch, _SeedRegistry(), client)
    ctx = context()
    events = await run(pipeline, ctx)
    assert "".join(e.content for e in events if e.type == StreamEventType.CONTENT) == "Checked whole answer."
    assert client.call_count == 3
    assert client.calls[-1]["messages"][-2]["content"] == "Wrong partial continued draft."
    history = json.dumps(ctx.runtime.model_turn)
    assert "Wrong partial" not in history and "continued draft" not in history


@pytest.mark.parametrize("review", [
    [_llm_chunk(content="", finish_reason="stop")],
    [_llm_chunk(content="Incomplete check", finish_reason="length")],
    [_llm_chunk(content="定义式 $P_{ij}(n)=P(X_{m+n}=j\\mid X_m=i)$ 中不出现起始时刻 $m$。", finish_reason="stop")],
    [_llm_chunk(tool_calls=[{"id": "rogue", "name": "rag", "arguments": '{"query":"extra","kb_name":"book"}'}], finish_reason="tool_calls")],
])
@pytest.mark.asyncio
async def test_invalid_review_never_publishes_draft_or_executes_review_tools(monkeypatch, review):
    client = _ScriptedChatClient([[_llm_chunk(content="Unchecked draft.", finish_reason="stop")], review])
    registry = _SeedRegistry()
    pipeline = _make_pipeline(monkeypatch, registry, client)
    bus = StreamBus()
    events, consumer = await _collect_bus_events(bus)
    try:
        with pytest.raises(LLMProviderTransportError):
            await pipeline.run(context(), bus)
    finally:
        await bus.close()
        await consumer
    assert client.call_count == 2
    assert [row["name"] for row in registry.executed] == ["rag"]  # seed only
    assert not any(e.type in (StreamEventType.CONTENT, StreamEventType.RESULT) for e in events)


@pytest.mark.asyncio
async def test_ordinary_chat_remains_one_streaming_call(monkeypatch):
    client = _ScriptedChatClient([[_llm_chunk(content="Plain answer.", finish_reason="stop")]])
    pipeline = _make_pipeline(monkeypatch, _SeedRegistry(), client)
    events = await run(pipeline, UnifiedContext(user_message="hello", language="en"))
    assert client.call_count == 1
    assert "".join(e.content for e in events if e.type == StreamEventType.CONTENT) == "Plain answer."


@pytest.mark.parametrize("answer,conflict", [
    ("定义式 $P(X_{m+n}=j\\mid X_m=i)$ 中不出现起始时刻 $m$。", True),
    ("公式 $x+y$ 中不含变量 $x$。", True),
    ("The formula $x+y$ does not contain $x$.", True),
    ("Expression $x+y$ contains no $y$.", True),
    ("公式 $p_i(0)$ 中不含变量 $m$。", False),
    ("公式 $P(A\\mid B)$ 中不含变量 $m$。", False),
    ("公式 $P(n)=P(X_{m+n}=j\\mid X_m=i)$ 的左侧不出现 $m$。", False),
    ("公式 $P(n)=P(X_{m+n}=j\\mid X_m=i)$ 中出现了 $m$。", False),
    ("错误说法：公式 $x+y$ 中不含变量 $x$。实际上含有。", False),
    ("“公式 $x+y$ 中不含变量 $x$”是不正确的。", False),
])
def test_literal_formula_absence_guard_is_narrow(answer, conflict):
    assert formula_absence_conflicts(answer) is conflict
