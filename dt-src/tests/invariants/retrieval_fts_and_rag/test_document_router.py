import asyncio
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest

from deeptutor.reading.extract import Extraction
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget, doc_read
from deeptutor.services.rag.document_router import DocumentRetrievalRouter


@pytest.fixture
def library(tmp_path):
    hub = DocumentHub(tmp_path)
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    scope = RetrievalScope(frozenset({"calculus", "survey"}), frozenset({"assigned-alias"}))
    for name in ("assigned", "private"):
        raw = tmp_path / (name + ".pdf")
        raw.write_bytes(name.encode())
        pages = tuple(
            [
                "Chapter 1 Introduction",
                "Exercise 2.13 Compute the compound interest with monthly compounding.",
            ]
            + [f"Page {n} on Riemann integrals." for n in range(3, 19)]
        )
        source = Extraction(
            units=pages,
            unit="page",
            extractor="fixture",
            outline=(OutlineEntry(1, "Chapter 1 Introduction"),),
        )
        doc = hub.register(raw, extraction=source, aliases=[name + "-alias"])
        hub.attach(doc, "kb", "calculus")
        hub.attach(doc, "kb", "survey")
        fts.replace_chunks(
            kb_id="calculus",
            doc_id=doc,
            revision="1",
            chunks=((r["chunk_id"], r["locator"], r["text"]) for r in hub.iter_chunks(doc)),
        )
        fts.attach_document(kb_id="survey", doc_id=doc)
    doc = next(iter(hub.collection_ids("survey", allowed_doc_ids={"assigned-alias"})))
    return hub, fts, scope, doc


def test_structural_read_acl_and_revision(library):
    hub, fts, scope, doc = library
    router = DocumentRetrievalRouter(hub, fts)

    def ask(s, q):
        return asyncio.run(router.retrieve(s, q, TurnRetrievalBudget()))

    assert not ask(replace(scope, allowed_doc_ids=frozenset()), "p.2").sources
    assert not ask(replace(scope, page_window=(4, 8)), "p.2").sources
    assert not doc_read(hub, scope, "private-alias", 1, 2)
    result = ask(scope, "Exercise 2.13")
    assert result.stage == 0 and [(r["doc_id"], r["physical_page"]) for r in result.sources] == [
        (doc, 2)
    ]
    source = result.sources[0]
    assert source["window_sha256"] == sha256(source["evidence_text"].encode()).hexdigest()
    hub.revise_page(doc, 2, "Corrected calculation")
    assert "Exercise 2.13" in ask(scope, "Exercise 2.13").sources[0]["evidence_text"]
    assert doc_read(hub, scope, doc, 2)[0]["evidence_text"] == "Corrected calculation"


def test_lexical_vector_rrf_and_tree_budget(library):
    hub, fts, scope, doc = library
    rows = list(hub.iter_chunks(doc))
    hit = next(r for r in rows if r["locator"] == 2)
    requested = []

    def vectors(h, q, **kwargs):
        requested.append(kwargs)
        return [SimpleNamespace(chunk_id=hit["chunk_id"], doc_id=doc, locator=2, score=0.93)]

    async def planner(prompt, **kwargs):
        return "[0]"

    router = DocumentRetrievalRouter(hub, fts, vector_search=vectors, plan_windows=planner)

    def ask(s, q, b=None):
        return asyncio.run(router.retrieve(s, q, b or TurnRetrievalBudget()))

    assert ask(scope, "compound interest").stage == 1
    auto = ask(replace(scope, embedding_ready=True), "compound interest")
    assert auto.stage == 1 and auto.sources[0]["physical_page"] == 2
    assert not requested  # A verified literal hit needs no vector call in auto mode.
    result = ask(replace(scope, embedding_ready=True, mode_hint="vector"), "compound interest")
    assert result.stage == 2 and result.sources[0]["chunk_id"] == hit["chunk_id"]
    assert (
        result.sources[0]["rrf_score"] == pytest.approx(2 / 61)
        and result.sources[0]["cosine"] == 0.93
    )
    assert requested[0]["allowed_doc_ids"] == {doc}
    budget = TurnRetrievalBudget()
    result = ask(scope, "Give an overview of the whole book", budget)
    assert (
        result.stage == 3
        and 1 <= len(result.sources) <= 4
        and budget.hops == 1
        and 0 < budget.input_tokens <= 12000
    )
    assert all(r["doc_id"] == doc for r in result.sources)
    assert not ask(replace(scope, mode_hint="lexical"), "火山岩浆").sources
    tiny = TurnRetrievalBudget(max_tokens=4)
    ask(scope, "Give an overview of the whole book", tiny)
    assert tiny.hops == 0


def test_native_turn_tools_and_durable_detach(library, tmp_path, monkeypatch):
    import json

    from deeptutor.services.rag.document_tools import native_tool_bundle
    from deeptutor.services.rag.native_lifecycle import detach_native_documents

    hub, fts, scope, doc = library
    kb = tmp_path / "knowledge_bases" / "survey"
    (kb / "raw").mkdir(parents=True)
    receipt = kb / "doc-ir-index.json"
    receipt.write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": [doc]})
    )
    monkeypatch.setattr(
        "deeptutor.services.rag.native_search.assigned_reading_material_ids",
        lambda: {"assigned-alias"},
    )
    bundle = native_tool_bundle(kb.parent, "survey", "pageindex-oss")
    assert bundle.documents == {"assigned.pdf": doc}
    tools = {tool.name: tool for tool in bundle.tools}
    assert set(tools) == {"doc_search", "doc_outline", "doc_read"}
    assert "Chapter 1" in asyncio.run(tools["doc_outline"].execute()).content
    result = asyncio.run(tools["doc_read"].execute(doc_id=doc, start_locator=2))
    assert result.sources[0]["physical_page"] == 2
    assert (
        asyncio.run(tools["doc_read"].execute(doc_id="private-alias", start_locator=2)).sources
        == []
    )
    searched = asyncio.run(tools["doc_search"].execute(query="Exercise 2.13"))
    assert [row["physical_page"] for row in searched.sources] == [2]
    source = kb / "raw" / "assigned.pdf"
    source.write_bytes(b"assigned")
    assert detach_native_documents(kb, source) == {doc}
    assert json.loads(receipt.read_text())["documents"] == []
    assert doc not in hub.collection_ids("survey")
    assert doc in hub.collection_ids("calculus")


def test_two_native_kbs_share_a_turn_and_restrict_materials(library, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from deeptutor.services.rag.document_tools import selected_document_bundles
    from deeptutor.services.rag.pipelines.pageindex import validate_pageindex_oss_selection

    hub, _, _, doc = library
    base = tmp_path / "knowledge_bases"
    for name in ("calculus", "survey"):
        (base / name).mkdir(parents=True)
    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_kb",
        lambda name, **kw: SimpleNamespace(base_dir=base, name=name),
    )
    monkeypatch.setattr(
        "deeptutor.services.rag.provider_binding.resolve_bound_provider",
        lambda *args: "pageindex-oss",
    )
    monkeypatch.setattr(
        "deeptutor.services.rag.native_search.assigned_reading_material_ids",
        lambda: {"assigned-alias"},
    )
    validate_pageindex_oss_selection(["calculus", "survey"])
    bundles = asyncio.run(selected_document_bundles(["calculus", "survey"]))
    assert len(bundles) == 1
    tools = {tool.name: tool for tool in bundles[0][1].tools}
    result = asyncio.run(tools["doc_search"].execute(query="Exercise 2.13"))
    assert [(source["doc_id"], source["physical_page"]) for source in result.sources] == [(doc, 2)]


def test_unavailable_explicit_page_never_falls_through_to_hybrid(library):
    hub, fts, scope, _ = library

    def unexpected(*args, **kwargs):
        pytest.fail("An explicit unavailable page cannot nominate evidence from another page")

    router = DocumentRetrievalRouter(hub, fts, vector_search=unexpected)
    scope = replace(scope, page_window=(3, 4), embedding_ready=True)
    for question in ("p.2", "第2页是什么内容？", "page 95"):
        answer = asyncio.run(router.retrieve(scope, question, TurnRetrievalBudget()))
        assert answer.stage == 0 and answer.sources == []
