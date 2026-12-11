"""Calibrate actual model groups and cache only the completed retrieval path."""

import asyncio
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from deeptutor.reading.extract import Extraction
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.rag import abstention_calibrator, document_router
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget, scoped_documents
from deeptutor.services.rag.fts_chunks import FtsHit
from deeptutor.services.rag.retrieval_cache import HotBookRetrievalCache, normalize_cache_query
from deeptutor.services.rag.vector_retrieval import _signed_hits
from deeptutor.services.rag.vector_slab import SlabHit


def indexed(tmp_path, name="a"):
    path = tmp_path / f"{name}.pdf"
    path.write_bytes(b"%PDF-1.4\n" + name.encode())
    hub = DocumentHub(tmp_path / "library")
    doc = hub.register(path, extraction=Extraction(
        units=("Kirchhoff current law circuit", "Hamiltonian canonical equations"),
        unit="page", render_mode="pdf", extractor="test", page_labels=("i", "1"),
    ))
    hub.attach(doc, "kb", "math")
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    chunks = list(hub.iter_chunks(doc))
    fts.replace_chunks(kb_id="math", doc_id=doc, revision="1",
                       chunks=((c["chunk_id"], c["locator"], c["text"]) for c in chunks))
    return hub, fts, doc, chunks


def test_model_groups_and_fused_top1_cosine(tmp_path, monkeypatch):
    hub, fts, doc, a = indexed(tmp_path)
    _, _, other, b = indexed(tmp_path, "b")
    scope = RetrievalScope(frozenset({"math"}), frozenset({doc, other}))
    docs = scoped_documents(hub, scope)

    def signed(model, name, chunks, scores):
        cfg = SimpleNamespace(model=model, dim=2, binding="test")
        return list(_signed_hits(cfg, [
            SlabHit(c["chunk_id"], name, "math", score, c["locator"], {})
            for c, score in zip(chunks, scores)
        ]))

    vector = signed("bge-m3", doc, a, [0.92, 0.71]) + signed("qwen3-embedding", other, b, [0.83])
    assert vector[0].metadata["embedding_signature"] != vector[-1].metadata["embedding_signature"]
    lexical = [FtsHit(doc, a[1]["locator"], a[1]["chunk_id"], a[1]["text"], 0.1)]
    calls = {}

    def calibrate(q, nodes, **features):
        calls[features["embedder_model"]] = features
        return {"abstain": features["embedder_model"] == "qwen3-embedding"}

    monkeypatch.setattr(abstention_calibrator, "score_abstention_probability", calibrate)
    router = document_router.DocumentRetrievalRouter(hub, fts)
    results = router._vector_sources(docs, scope, "unrelated", lexical, vector)
    assert calls["bge-m3"]["dense_scores"] == [0.92, 0.71]
    assert calls["bge-m3"]["dense_rr_top1_cosine"] == 0.71
    assert calls["qwen3-embedding"]["dense_rr_top1_cosine"] == 0.83
    assert results[0]["locator"] == a[1]["locator"]
    assert all(r["doc_id"] == doc for r in results)


@pytest.mark.parametrize(("verdict", "score"), [({"abstain": True}, 0.99), (None, 0.3)])
def test_visual_top1_respects_its_own_calibrator_and_fallback(tmp_path, monkeypatch, verdict, score):
    hub, fts, doc, chunks = indexed(tmp_path)
    scope = RetrievalScope(frozenset({"math"}), frozenset({doc}))
    assets = hub.root / "assets"
    assets.mkdir(exist_ok=True)
    digest = sha256(b"image").hexdigest()
    (assets / digest).write_bytes(b"image")
    with hub.connect() as conn:
        conn.execute("INSERT INTO ir_assets VALUES(?,?,?,?,?)", (doc, 1, "figure", "image/png", digest))
    vector = [
        SlabHit(chunks[0]["chunk_id"], doc, "math", score, 1,
                {"asset_name": "figure", "asset_sha256": digest}),
        SlabHit(chunks[1]["chunk_id"], doc, "math", 0.15, 2, {}),
    ]
    modes = {}

    def calibrate(q, nodes, **features):
        modes[features["mode"]] = features["dense_rr_top1_cosine"]
        return verdict if features["mode"] == "image" else {"abstain": True}

    monkeypatch.setattr(abstention_calibrator, "score_abstention_probability", calibrate)
    router = document_router.DocumentRetrievalRouter(hub, fts)
    assert not router._vector_sources(scoped_documents(hub, scope), scope, "triangle", [], vector)
    assert modes == {"image": score, "hybrid": 0.15}


def test_lexical_winner_has_no_borrowed_cosine():
    features = abstention_calibrator.extract_abstention_features_28d(
        "test", [{"text": "lexical"}], dense_scores=[0.92], dense_rr_top1_cosine=None,
    )
    assert features["dense_rr_top1_cosine_z"] == 0


@pytest.mark.parametrize(("left", "right", "same"), [
    ("  Kirchhoff   Current Law?", "kirchhoff current law？", True),
    ("条件概率？", "条件概率", True), ("A+B?", "A-B?", False),
    ('"Exact Case"?', '"exact case"?', False), ("site:a.cn", "site:b.cn", False),
    ("x=42?", "x=42？", False),
])
def test_conservative_question_normalization(left, right, same):
    assert (normalize_cache_query(left) == normalize_cache_query(right)) is same


@pytest.mark.asyncio
async def test_timeout_not_cached_and_unrelated_asset_does_not_evict_text(tmp_path, monkeypatch):
    hub, fts, doc, _ = indexed(tmp_path)
    scope = RetrievalScope(frozenset({"math"}), frozenset({doc}), embedding_ready=True, mode_hint="hybrid")
    cache = HotBookRetrievalCache()
    monkeypatch.setattr(document_router, "resolve_cache_owner_id", lambda: "alice")
    monkeypatch.setattr(document_router, "get_hot_book_retrieval_cache", lambda: cache)
    monkeypatch.setattr(document_router, "_VECTOR_SOFT_TIMEOUT_SECONDS", 0.01)
    calls = []

    async def vector(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            await asyncio.sleep(0.1)
        return []

    router = document_router.DocumentRetrievalRouter(hub, fts, vector_search=vector)
    monkeypatch.setattr(router, "_should_early_stop_fts5", lambda **kw: False)
    spy = Mock(wraps=fts.search_chunks)
    monkeypatch.setattr(fts, "search_chunks", spy)
    query = "Kirchhoff current law"
    first = await router.retrieve(scope, query, TurnRetrievalBudget())
    assert first.sources and first.fallback_reason == "vector_soft_timeout"
    second = await router.retrieve(scope, query, TurnRetrievalBudget())
    assert second.sources and second.fallback_reason is None and len(calls) == 2
    assets = hub.root / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "unrelated").write_bytes(b"unrelated")
    third = await router.retrieve(scope, query + "？", TurnRetrievalBudget())
    assert third.sources == second.sources
    assert spy.call_count == 2 and len(calls) == 2


@pytest.mark.asyncio
async def test_only_the_referenced_visual_invalidates_a_cached_result(tmp_path, monkeypatch):
    hub, fts, doc, chunks = indexed(tmp_path)
    scope = RetrievalScope(frozenset({"math"}), frozenset({doc}), embedding_ready=True, mode_hint="vector")
    cache = HotBookRetrievalCache()
    monkeypatch.setattr(document_router, "resolve_cache_owner_id", lambda: "alice")
    monkeypatch.setattr(document_router, "get_hot_book_retrieval_cache", lambda: cache)
    assets = hub.root / "assets"
    assets.mkdir(exist_ok=True)
    calls = []

    def install(data):
        digest = sha256(data).hexdigest()
        (assets / digest).write_bytes(data)
        with hub.connect() as conn:
            conn.execute("INSERT OR REPLACE INTO ir_assets VALUES(?,?,?,?,?)",
                         (doc, 1, "figure", "image/png", digest))
        return digest

    async def vector(*args, **kwargs):
        calls.append(1)
        return [SlabHit(chunks[0]["chunk_id"], doc, "math", 0.98, 1,
                        {"asset_name": "figure", "asset_sha256": digest})]

    router = document_router.DocumentRetrievalRouter(hub, fts, vector_search=vector)

    async def lookup():
        return (await router.retrieve(scope, "Kirchhoff current law", TurnRetrievalBudget())).sources

    digest = install(b"original")
    assert (await lookup())[0]["image_sha256"] == digest
    (assets / "irrelevant").write_bytes(b"other")
    assert (await lookup())[0]["image_sha256"] == digest and len(calls) == 1
    digest = install(b"replaced")
    assert (await lookup())[0]["image_sha256"] == digest and len(calls) == 2
    (assets / digest).unlink()
    assert not any("image_name" in row for row in await lookup()) and len(calls) == 3
