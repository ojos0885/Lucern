from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tests._pdf_fixtures import PdfFixture


@pytest.mark.asyncio
async def test_persisted_answer_excludes_tools_while_the_live_trace_survives(tmp_path, monkeypatch):
    from deeptutor.core.stream import StreamEvent
    from deeptutor.core.stream import StreamEventType as T
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager
    from tests.services.session.test_capability_routing import _configure_runtime

    _configure_runtime(monkeypatch, {"global_enabled": False}, tmp_path)
    store = SQLiteSessionStore(tmp_path / "answer.sqlite")
    runtime = TurnRuntimeManager(store)

    async def streamed(_context):
        lookup = {"call_id": "lookup", "call_kind": "agent_loop_round"}
        yield StreamEvent(type=T.CONTENT, content="Checking first.", metadata=lookup)
        yield StreamEvent(
            type=T.PROGRESS, metadata={**lookup, "call_state": "complete", "tool_call_count": 1}
        )
        yield StreamEvent(
            type=T.TOOL_CALL, content="read_material", metadata={"tool_name": "read_material"}
        )
        yield StreamEvent(
            type=T.CONTENT,
            content="Answer.",
            metadata={"call_kind": "agent_loop_round", "call_id": "finish"},
        )
        yield StreamEvent(
            type=T.RESULT,
            metadata={"engine": "agent_loop", "response": "Answer.", "completed": True},
        )
        yield StreamEvent(type=T.DONE)

    monkeypatch.setattr(runtime.turn_engine, "execute", streamed)
    session, turn = await runtime.start_turn(
        {
            "content": "Read the passage",
            "capability": "chat",
            "tools": [],
            "language": "en",
        }
    )
    events = [event async for event in runtime.subscribe_turn(turn["id"], after_seq=0)]
    assert any(event.get("content") == "Checking first." for event in events)
    stored = await store.get_messages(session["id"])
    answer = next(msg for msg in stored if msg["role"] == "assistant")
    assert answer["content"] == "Answer."
    anchor = next(event for event in answer["events"] if event["type"] == "tool_call")
    assert anchor["metadata"]["assistant_content_offset"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("page_count", [10, 11])
@pytest.mark.parametrize("repeats_lookup", [False, True])
async def test_first_empty_reading_lookup_closes_in_two_model_rounds(
    tmp_path, monkeypatch, page_count, repeats_lookup
):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.core.context import UnifiedContext
    from deeptutor.reading import ReadingStore
    from deeptutor.services.path_service import PathService
    from tests.agents.chat.test_agent_loop import _llm_chunk, _run, _ScriptedChatClient

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_CHAT_ENGINE", "python")
    PathService.reset_instance()
    item = ReadingStore().ingest_units(
        "b" * 16,
        filename="arithmetic.pdf",
        units=["Simple interest and annual balances."] * page_count,
        unit="page",
        title="Arithmetic",
        mime="application/pdf",
        extractor="test",
    )
    call = {
        "id": "lookup",
        "name": "search_material",
        "arguments": json.dumps({"query": "volcano elevation"}),
    }
    answer = "The checked text contains no supporting passage."
    model = _ScriptedChatClient(
        [
            [_llm_chunk(tool_calls=[call])],
            [
                _llm_chunk(tool_calls=[{**call, "id": "again"}])
                if repeats_lookup
                else _llm_chunk(content=answer)
            ],
        ]
    )
    pipeline = AgenticChatPipeline(language="en")
    monkeypatch.setattr(pipeline, "_build_openai_client", lambda: model)
    monkeypatch.setattr(
        pipeline,
        "_compose_enabled_tools",
        lambda _: ["search_material", "read_material", "reader_annotate"],
    )
    context = UnifiedContext(
        session_id="test",
        user_message="Which volcano is the tallest?",
        active_capability="immersive_reading",
        metadata={"reading_material_id": item.material_id},
    )
    try:
        events = await _run(pipeline, context)
        assert model.call_count == 2
        expected = "I could not verify this in the passages checked." if repeats_lookup else answer
        assert any(event.metadata.get("response") == expected for event in events)
        names = [
            {schema["function"]["name"] for schema in call.get("tools", [])} for call in model.calls
        ]
        assert "search_material" in names[0]
        # M10-Fast §4.1(2): keep Round-2 tool_schemas identical for KV-Cache preservation
        # while closing repeated lookups in 2 rounds.
        assert names[1] == names[0]
        assert "reader_annotate" in names[1]
        assert bool(context.extension("reading").get("short_lookup")) == (page_count <= 10)
    finally:
        PathService.reset_instance()


@pytest.mark.asyncio
@pytest.mark.parametrize("engine_available", [True, False])
@pytest.mark.parametrize("in_kb", [True, False])
async def test_lexical_only_returns_verified_pdf_page_or_abstains(
    tmp_path, monkeypatch, engine_available, in_kb
):
    from deeptutor.services.rag.pipelines.native.retrievers import LexicalBM25Retriever
    from deeptutor.services.rag.pipelines.native.pipeline import NativeRagPipeline as LlamaIndexPipeline
    from deeptutor.services.rag.service import RAGService
    from deeptutor.tools.rag_tool import rag_search

    raw = tmp_path / "kb" / "raw"
    raw.mkdir(parents=True)
    path = (raw if in_kb else tmp_path) / "lecture.pdf"
    with PdfFixture() as pdf:
        for body in [
            "The annual meeting took place in 2019.",
            "Daily and monthly compounding of interest.",
        ]:
            pdf.add_page().text((54, 60), body)
        pdf.add_page().text(
            (54, 60), "课程号 00130201 课程名称：微积分。", fontname="STSong-Light"
        )
        pdf.page_labels([{"startpage": 0, "prefix": "", "style": "D", "firstpagenum": 92}])
        pdf.save(path)
    monkeypatch.setattr(
        LlamaIndexPipeline,
        "_configure_settings_async",
        AsyncMock(side_effect=ValueError("no active embedding")),
    )
    service = RAGService(kb_base_dir=str(tmp_path), provider="llamaindex")
    assert await service.initialize("kb", [str(path)])
    if not engine_available:

        def unavailable(*_):
            raise ImportError("bm25s")

        monkeypatch.setattr(LexicalBM25Retriever, "retrieve", unavailable)
    options = dict(kb_name="kb", kb_base_dir=str(tmp_path), provider="llamaindex", rewrite=False)
    hit = await rag_search(
        "Which balances follow from monthly and daily compounding of interest?", **options
    )
    assert hit["abstained"] is False and [src["physical_page"] for src in hit["sources"]] == [2]
    assert hit["sources"][0]["page_label"] == "93"
    if not in_kb:
        assert "document_key" not in hit["sources"][0]
        assert hit["sources"][0]["page_source"] == "imported_pdf_snapshot"
    miss = await rag_search(
        "Which volcano's summit elevation changed in 2019? Give the measured elevation change.",
        **options,
    )
    assert miss["abstained"] and miss["sources"] == [] and miss["content"] == ""
    zh_hit = await rag_search("课程号 00130201 对应的课程名称是什么？", **options)
    assert zh_hit["abstained"] is False and [src["physical_page"] for src in zh_hit["sources"]] == [
        3
    ]
    zh_miss = await rag_search(
        "哪一座火山在二〇一九年的山顶海拔发生变化？请给出实测高度。", **options
    )
    assert zh_miss["abstained"] and zh_miss["sources"] == [] and zh_miss["content"] == ""


def test_legacy_chunk_recovers_only_its_verified_pdf_parent():
    from deeptutor.services.rag.chunk_types import NodeRelationship, RelatedNodeInfo, TextNode

    from deeptutor.services.rag.pipelines.native.source_context import physical_page
    from deeptutor.services.rag.pipelines.native.storage import _restore_lexical_pdf_locator

    meta = dict(
        document_key="lecture.pdf",
        source_digest="a" * 64,
        page_status="searchable",
        source_schema_version=1,
        page_index=3,
        page_count=8,
        page_label="ii",
    )
    parent = RelatedNodeInfo(node_id=f"pdf-{'a' * 64}-3", metadata=meta)
    for chunk_book, expected in [("lecture.pdf", 4), ("other.pdf", None)]:
        chunk = TextNode(
            text="Source",
            metadata={"document_key": chunk_book, "page": 88},
            relationships={NodeRelationship.SOURCE: parent},
        )
        _restore_lexical_pdf_locator(chunk)
        assert physical_page(chunk.metadata) == expected
