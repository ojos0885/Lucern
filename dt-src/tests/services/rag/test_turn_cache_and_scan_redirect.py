"""Scoped evidence, sparse revisions and the model-facing scanned-book protocol."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from deeptutor.agents.loop.pipeline import AgenticLoopPipeline, _TurnRagCachedRegistry
from deeptutor.reading.extract import Extraction
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
from deeptutor.services.rag.document_router import DocumentRetrievalRouter


def registry(**meta):
    cache = {}
    result = SimpleNamespace(success=True, metadata=meta)
    inner = SimpleNamespace(execute=AsyncMock(return_value=result))
    wrapper = _TurnRagCachedRegistry(inner, SimpleNamespace(extension=lambda _: cache))
    return wrapper, inner.execute


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    {"page": 2}, {"region": [0, 0, 0.5, 1]}, {"source_path": "other.pdf"},
    {"source_hash": "other"}, {"asset_id": "figure1"}, {"doc_role": "answer"},
    {"document_keys": ["other"]}, {"_turn_page_window": (5, 6)}, {"allowed_doc_ids": {"b"}},
    {"query": "A-B"}, {"query": "A+2B"}, {"query": "not A+B"},
])
async def test_selectors_and_formulae_are_distinct(change):
    wrapper, execute = registry(sources=[{"locator": 1}])
    args = dict(query="A+B", page=1, kb_name="kb", source_path="a.pdf")
    await wrapper.execute("rag", **args)
    await wrapper.execute("rag", **{**args, **change})
    assert execute.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("selector", [{"page": 1}, {"region": [0, 0, 1, 1]}, {"source_path": "a.pdf"}])
async def test_explicit_selection_disables_reordering_and_isolates_results(selector):
    wrapper, execute = registry(sources=[{"locator": 1}])
    first = await wrapper.execute("rag", query="explain linear maps", **selector)
    first.metadata["sources"].clear()
    second = await wrapper.execute("rag", query="explain linear maps", **selector)
    assert second.metadata["sources"] == [{"locator": 1}]
    second.metadata["sources"].clear()
    third = await wrapper.execute("rag", query="explain linear maps", **selector)
    assert third.metadata["sources"] == [{"locator": 1}]
    await wrapper.execute("rag", query="linear maps explain", **selector)
    assert execute.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("meta", [
    {}, {"sources": [], "content": "no evidence"}, {"content": "hint", "evidence_status": "no_match"},
    {"content": "retry", "needs_reindex": True}, {"content": "refusal", "abstained": True},
    {"content": "redirect", "scan_pending": True},
])
async def test_evidence_free_results_are_never_replayed(meta):
    wrapper, execute = registry(**meta)
    for _ in range(2):
        await wrapper.execute("rag", query="explain linear maps")
    assert execute.await_count == 2


def book(tmp_path, outline=(), count=20):
    hub = DocumentHub(tmp_path / "hub")
    file = tmp_path / "book.pdf"
    file.write_bytes(b"%PDF-1.4\n%book")
    doc = hub.register(file, extraction=Extraction(
        units=("",) * count, unit="page", render_mode="pdf", extractor="scan_pending", outline=outline,
    ))
    hub.attach(doc, "kb", "math")
    return hub, doc


def test_revise_sparse_ratio_and_threshold(tmp_path):
    hub, doc = book(tmp_path)
    assert hub.active_revision(doc) == 1
    for page, text, rev, expected in [
        (1, "alpha", 2, 0.05), (2, "beta", 3, 0.1), (2, "beta", 3, 0.1),
        (1, "", 4, 0.05), (2, "", 5, 0.0),
    ]:
        assert hub.revise_page(doc, page, text) == rev
        with hub.connect(read_only=True) as conn:
            meta = json.loads(conn.execute(
                "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc,)
            ).fetchone()[0])
        assert meta["searchable_text_ratio"] == expected
        assert meta["readiness_state"] == ("full_text_ready" if expected else "scan_unindexed")


@pytest.mark.asyncio
async def test_redirect_is_bounded_and_reaches_seed(tmp_path):
    hub, doc = book(tmp_path, count=60)
    router = DocumentRetrievalRouter(hub, None)
    scope = RetrievalScope(frozenset({"math"}), frozenset({doc}), page_window=(42, 49))
    query = "请阅读第40至50页"
    result = (await router.retrieve(scope, query, TurnRetrievalBudget())).as_result(query)
    redirect = result["scanned_redirect"]
    assert redirect["toc_status"] == "absent"
    assert redirect["next_tool_call"] == {
        "tool": "kb_files", "action": "read_pages", "kb_name": "math",
        "source_path": "book.pdf", "start_page": 42, "end_page": 45, "include_page_images": True,
    }
    assert result["content"] == result["answer"] == ""
    for lang, expected in [("zh", "暂无可用目录"), ("en", "No indexed TOC")]:
        pipeline = SimpleNamespace(
            language=lang, event_source="chat", event_stage="retrieve", _t=lambda k, default: default,
            _execute_tool_call=AsyncMock(return_value={"metadata": result, "success": True}),
        )
        text, sources = await AgenticLoopPipeline._seed_search_one_kb(pipeline, "math", query, None)
        assert expected in text and "42" in text and "book.pdf" in text
        assert sources == []
    denied = await router.retrieve(scope, "page 20", TurnRetrievalBudget())
    assert denied.as_result("")["scanned_redirect"]["next_tool_call"] is None
    empty = RetrievalScope(scope.kb_ids, frozenset())
    assert (await router.retrieve(empty, query, TurnRetrievalBudget())).empty_shell_short_circuit is None
    hub.revise_page(doc, 42, "repaired text")
    direct = await router.retrieve(scope, "page 42", TurnRetrievalBudget())
    assert direct.sources[0]["locator"] == 42


@pytest.mark.asyncio
async def test_outline_miss_and_match_are_different(tmp_path):
    hub, doc = book(tmp_path, outline=(OutlineEntry(locator=2, title="条件概率", level=1),))
    router = DocumentRetrievalRouter(hub, None)
    scope = RetrievalScope(frozenset({"math"}), frozenset({doc}))
    for query, state in [("条件概率", "matched"), ("photosynthesis", "unmatched")]:
        result = (await router.retrieve(scope, query, TurnRetrievalBudget())).as_result(query)
        assert result["scanned_redirect"]["toc_status"] == state
        if state == "matched":
            assert result["scanned_redirect"]["next_tool_call"]["end_page"] == 5
        else:
            assert "no section matched" in result["empty_shell_short_circuit"]["abstain_hint"]
