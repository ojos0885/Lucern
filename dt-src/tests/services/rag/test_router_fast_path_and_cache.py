"""Tests for M10-Fast RAG fast paths, caches, VectorSlab Patch #19, LlamaIndex fusion/rerank, and tool latency fixes."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import inspect
from pathlib import Path
import sqlite3
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

from deeptutor.services.config.runtime_settings import DEFAULT_LLAMAINDEX_SETTINGS
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.rag.chunk_types import BaseRetriever, NodeWithScore, QueryBundle, TextNode
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
from deeptutor.services.rag.document_router import DocumentRetrievalRouter, _bm25_prefilter_outline
from deeptutor.services.rag.pipelines.native import retrievers as li_retrievers
from deeptutor.services.rag.pipelines.native import rerank as li_rerank
from deeptutor.services.rag.pipelines.native import storage as li_storage
from deeptutor.services.rag.pipelines.native.config import RetrievalConfig
from deeptutor.services.rag.pipelines.native.retrievers import QueryFusionRetriever
from deeptutor.services.rag.query_rewrite import rewrite_query
from deeptutor.services.rag.retrieval_cache import (
    HotBookRetrievalCache,
    get_hot_book_retrieval_cache,
)
from deeptutor.services.rag.source_pages import clear_source_digest_cache, source_digest
from deeptutor.services.rag.vector_slab import VectorSlab, invalidate_slab_init_cache
from tests._pdf_fixtures import PdfFixture


def _build_hub_and_doc(tmp_path: Path, kb_id: str = "kb1"):
    source = tmp_path / "circuits.pdf"
    with PdfFixture() as pdf:
        p1 = pdf.add_page()
        p1.textbox(
            (40, 40, 540, 780),
            "Kirchhoff current law KCL states algebraic sum of currents at a node equals zero. "
            "Theorem 2.1 proof uses charge conservation.",
            fontsize=11,
        )
        p2 = pdf.add_page()
        p2.textbox(
            (40, 40, 540, 780),
            "Hamiltonian canonical equations govern phase space evolution via symplectic forms.",
            fontsize=11,
        )
        pdf.bookmarks(
            [
                [1, "Chapter 1 Circuit Foundations", 1],
                [2, "Section 1.1 Kirchhoff Current Law", 1],
                [2, "Section 1.2 Hamiltonian Dynamics", 2],
            ]
        )
        pdf.save(source)
    hub = DocumentHub(tmp_path / "account")
    doc_id = hub.register(source)
    hub.attach(doc_id, "kb", kb_id)
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    chunks = list(hub.iter_chunks(doc_id))
    fts.replace_chunks(
        kb_id=kb_id,
        doc_id=doc_id,
        revision="1",
        chunks=((c["chunk_id"], c["locator"], c["text"]) for c in chunks),
    )
    return hub, fts, doc_id


@pytest.fixture(autouse=True)
def _clean_caches():
    get_hot_book_retrieval_cache().clear()
    clear_source_digest_cache()
    invalidate_slab_init_cache()
    li_rerank.clear_reranker_cache()
    yield
    get_hot_book_retrieval_cache().clear()
    clear_source_digest_cache()
    invalidate_slab_init_cache()
    li_rerank.clear_reranker_cache()


@pytest.mark.asyncio
async def test_fts5_early_stop_skips_vector_on_exact_term_but_runs_on_cross_lingual(
    tmp_path: Path,
) -> None:
    hub, fts, doc_id = _build_hub_and_doc(tmp_path)
    vector_calls = 0

    async def _vector_spy(*args, **kwargs):
        nonlocal vector_calls
        vector_calls += 1
        return []

    router = DocumentRetrievalRouter(hub, fts, vector_search=_vector_spy)
    scope = RetrievalScope(
        frozenset({"kb1"}), frozenset({doc_id}), embedding_ready=True, mode_hint="hybrid"
    )

    # Exact identifier match ("Kirchhoff") triggers 4-condition FTS5 early stop -> 0 vector calls.
    res = await router.retrieve(scope, "Kirchhoff current law", TurnRetrievalBudget())
    assert res.stage == 1
    assert res.sources and res.sources[0]["locator"] == 1
    assert vector_calls == 0

    # Cross-lingual / synonym miss passes through to vector stage cleanly.
    res_miss = await router.retrieve(scope, "基尔霍夫电流定律", TurnRetrievalBudget())
    assert vector_calls == 1
    assert isinstance(res_miss.sources, list)


@pytest.mark.asyncio
async def test_vector_timeout_degrades_softly_while_notes_run_concurrently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub, fts, doc_id = _build_hub_and_doc(tmp_path)
    from deeptutor.services.rag import document_router as dr_mod

    monkeypatch.setattr(dr_mod, "_VECTOR_SOFT_TIMEOUT_SECONDS", 0.05)

    async def _slow_vector(*args, **kwargs):
        await asyncio.sleep(0.5)
        return []

    router = DocumentRetrievalRouter(hub, fts, vector_search=_slow_vector)
    scope = RetrievalScope(
        frozenset({"kb1"}), frozenset({doc_id}), embedding_ready=True, mode_hint="hybrid"
    )
    started = time.perf_counter()
    res = await router.retrieve(scope, "symplectic evolution missing", TurnRetrievalBudget())
    elapsed = time.perf_counter() - started
    assert elapsed < 0.4
    assert isinstance(res.sources, list)


@pytest.mark.asyncio
async def test_tree_unambiguous_section_skips_llm_and_bm25_prefilters_to_20(
    tmp_path: Path,
) -> None:
    hub, fts, doc_id = _build_hub_and_doc(tmp_path)
    plan_calls = 0

    async def _plan_spy(prompt, system, max_tokens=512):
        nonlocal plan_calls
        plan_calls += 1
        return "[0]"

    router = DocumentRetrievalRouter(hub, fts, plan_windows=_plan_spy)
    scope = RetrievalScope(
        frozenset({"kb1"}), frozenset({doc_id}), embedding_ready=False, mode_hint="tree"
    )

    # Unambiguous section match skips plan_windows LLM call completely.
    res = await router.retrieve(scope, "Section 1.1 Kirchhoff", TurnRetrievalBudget())
    assert plan_calls == 0
    assert res.sources and res.sources[0]["locator"] == 1

    # BM25 outline prefilter reduces 60 outline nodes down to top 20 relevant candidates.
    many_nodes = [
        {"doc_id": "d1", "node_id": f"n{i}", "title": f"Unrelated Appendix Topic {i}"}
        for i in range(59)
    ] + [{"doc_id": "d1", "node_id": "hit", "title": "Symplectic Hamiltonian Mechanics"}]
    filtered = _bm25_prefilter_outline(many_nodes, "Hamiltonian mechanics", limit=20)
    assert len(filtered) == 20
    assert any(n["node_id"] == "hit" for n in filtered)


def test_hot_book_cache_isolates_owner_revisions_and_never_caches_notes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub, fts, doc_id = _build_hub_and_doc(tmp_path)
    from deeptutor.services.rag import document_router as dr_mod

    current_user = {"id": "alice"}
    monkeypatch.setattr(dr_mod, "resolve_cache_owner_id", lambda: current_user["id"])

    calls = 0
    orig_search_chunks = fts.search_chunks

    def _spy_chunks(*args, **kwargs):
        nonlocal calls
        calls += 1
        return orig_search_chunks(*args, **kwargs)

    notes_seen = ["alice-private-note"]
    monkeypatch.setattr(fts, "search_chunks", _spy_chunks)
    monkeypatch.setattr(
        fts,
        "search_annotations_fts",
        lambda **kwargs: [{"note": notes_seen[-1]}],
    )

    router = DocumentRetrievalRouter(hub, fts)
    scope = RetrievalScope(
        frozenset({"kb1"}), frozenset({doc_id}), embedding_ready=False, mode_hint="lexical"
    )

    # First query by alice populates cache; second query hits cache without re-searching chunks,
    # YET live annotations still reflect latest private notes.
    res1 = asyncio.run(router.retrieve(scope, "Kirchhoff current law", TurnRetrievalBudget()))
    assert calls == 1
    assert res1.annotations == [{"note": "alice-private-note"}]

    notes_seen.append("alice-new-note")
    res2 = asyncio.run(router.retrieve(scope, "Kirchhoff current law", TurnRetrievalBudget()))
    assert calls == 1  # cache hit on chunks/sources
    assert res2.annotations == [{"note": "alice-new-note"}]  # live annotations NEVER cached

    # Switching owner_id to bob MUST miss alice's cache entry.
    current_user["id"] = "bob"
    notes_seen.append("bob-note")
    res_bob = asyncio.run(router.retrieve(scope, "Kirchhoff current law", TurnRetrievalBudget()))
    assert calls == 2
    assert res_bob.annotations == [{"note": "bob-note"}]

    # Also verify HotBookRetrievalCache unit key includes (doc_id, active_rev).
    cache = HotBookRetrievalCache()
    k1 = cache.build_key(
        owner_id="alice",
        hub_root=hub.root,
        kb_ids={"kb1"},
        doc_revs=[("book1", 1)],
        scope_key=(None, None, 6, True, None),
        mode="hybrid",
        query="Test",
    )
    k2 = cache.build_key(
        owner_id="alice",
        hub_root=hub.root,
        kb_ids={"kb1"},
        doc_revs=[("book1", 2)],
        scope_key=(None, None, 6, True, None),
        mode="hybrid",
        query="test",
    )
    cache.put(k1, stage=1, sources=[{"locator": 1}])
    assert cache.get(k1) == (1, [{"locator": 1}])
    assert cache.get(k2) is None


def test_vector_slab_patch19_readonly_zero_ddl_and_write_inode_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "vec"
    slab_w = VectorSlab(
        db_path, dim=2, embed_sig_hash="sig1", chunk_policy_hash="pol1", read_only=False
    )
    slab_w.append(
        kb_id="kb1",
        doc_id="doc1",
        chunk_ids=["c1"],
        vectors=[[1.0, 0.0]],
    )
    slab_w.close()
    assert slab_w.present_members(kb_id="kb1", allowed_doc_ids=["doc1", "doc2"]) == {"doc1"}

    # Read-only slab MUST skip DDL completely and still read data via ?mode=ro.
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            VectorSlab,
            "_ensure_schema",
            lambda *a, **k: (_ for _ in ()).throw(AssertionError("DDL on ro!")),
            raising=False,
        )
        slab_ro = VectorSlab(
            db_path, dim=2, embed_sig_hash="sig1", chunk_policy_hash="pol1", read_only=True
        )
        assert slab_ro.present_members(kb_id="kb1", allowed_doc_ids=["doc1", "doc_missing"]) == {"doc1"}

    # Deleting and recreating the DB file on disk MUST invalidate the write-path inode cache.
    # NTFS cannot unlink a database held by an idle pooled reader. Retire only
    # this fixture's handles, leaving the slab's inode cache untouched.
    from deeptutor.services.storage.sqlite_conn import close_thread_local_connections

    close_thread_local_connections(path_prefix=slab_w.db)
    slab_w.db.unlink()
    slab_rebuilt = VectorSlab(
        db_path, dim=2, embed_sig_hash="sig1", chunk_policy_hash="pol1", read_only=False
    )
    slab_rebuilt.append(
        kb_id="kb1",
        doc_id="doc2",
        chunk_ids=["c2"],
        vectors=[[0.0, 1.0]],
    )
    slab_rebuilt.close()
    assert slab_rebuilt.present_members(kb_id="kb1", allowed_doc_ids=["doc1", "doc2"]) == {"doc2"}


def test_source_digest_stat_cache_hits_and_invalidates_on_change(tmp_path: Path) -> None:
    sample = tmp_path / "book.txt"
    sample.write_text("version 1", encoding="utf-8")
    d1 = source_digest(sample)
    d2 = source_digest(sample)
    assert d1 == d2

    sample.write_text("version 2 updated content", encoding="utf-8")
    d3 = source_digest(sample)
    assert d3 != d1


def test_llamaindex_storage_no_double_json_load_and_cache_capacity(tmp_path: Path) -> None:
    assert li_storage._INDEX_CACHE_MAXSIZE == 4
    assert li_storage._INDEX_CACHE_IDLE_SECONDS == 900

    storage_dir = tmp_path / "idx"
    storage_dir.mkdir()
    (storage_dir / "default__vector_store.json").write_text(
        '{"embedding_dict": {"n1": [0.1, 0.2]}}', encoding="utf-8"
    )
    fake_index = SimpleNamespace(
        vector_store=SimpleNamespace(data=SimpleNamespace(embedding_dict={"n1": [0.1, 0.2]}))
    )
    file_iter_calls = 0
    with pytest.MonkeyPatch.context() as mp:
        def _fail_if_file_read(_dir):
            nonlocal file_iter_calls
            file_iter_calls += 1
            return []

        mp.setattr(li_storage, "_iter_file_embedding_dicts", _fail_if_file_read)
        li_storage._validate_persisted_embeddings(fake_index, storage_dir)
    assert file_iter_calls == 0


def test_llamaindex_concurrent_fusion_uses_two_threads_and_skips_high_conf_rerank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _SlowDummyRetriever(BaseRetriever):
        def __init__(self, node_id: str, score: float, delay: float, seen_threads: list[int]):
            super().__init__()
            self._node_id = node_id
            self._score = score
            self._delay = delay
            self._seen = seen_threads

        def _retrieve(self, query_bundle: QueryBundle):
            self._seen.append(threading.get_ident())
            time.sleep(self._delay)
            return [NodeWithScore(node=TextNode(id_=self._node_id, text="body"), score=self._score)]

    seen_threads: list[int] = []
    v_ret = _SlowDummyRetriever("shared-top1", 0.91, 0.12, seen_threads)
    l_ret = _SlowDummyRetriever("shared-top1", 12.4, 0.12, seen_threads)

    class _FakeIndex:
        def as_retriever(self, similarity_top_k: int = 5):
            return v_ret

    # Verify concurrent RRF fusion runs with use_async=False across 2 worker threads.
    monkeypatch.setattr(li_retrievers, "build_bm25_retriever", lambda *a, **k: l_ret)
    capture: list = []
    retriever = li_retrievers.build_retriever(
        _FakeIndex(),
        Path("unused"),
        top_k=4,
        config=RetrievalConfig(profile="hybrid"),
        capture=capture,
    )
    assert isinstance(retriever, QueryFusionRetriever)
    assert retriever.use_async is False
    t0 = time.perf_counter()
    hits = retriever.retrieve("test")
    elapsed = time.perf_counter() - t0
    assert len(set(seen_threads)) == 2
    assert elapsed < 0.22  # parallel, not 0.24s+ serial
    assert hits and hits[0].node.node_id == "shared-top1"

    # High-confidence agreement (cosine >= 0.84 and matching top-1 ID) skips slow local rerank.
    rerank_called = False

    def _forbidden_rerank(*args, **kwargs):
        nonlocal rerank_called
        rerank_called = True
        return []

    monkeypatch.setattr(li_retrievers, "rerank_nodes", _forbidden_rerank)
    monkeypatch.setattr(
        li_retrievers,
        "retrieval_config_from_settings",
        lambda: RetrievalConfig(profile="hybrid", reranker_model="BAAI/bge-reranker-base"),
    )
    out = li_retrievers.retrieve_nodes(
        _FakeIndex(),
        Path("unused"),
        "test",
        top_k=4,
    )
    assert rerank_called is False
    assert out and out[0].node.node_id == "shared-top1"


def test_reranker_defaults_cpu_cap_and_timeout_fallback() -> None:
    assert DEFAULT_LLAMAINDEX_SETTINGS["rerank_top_k"] == 20
    assert RetrievalConfig().rerank_top_k == 20
    assert li_rerank._WINDOW_CAPABILITY_TTL == 60.0
    assert li_rerank._RERANKER_CACHE.ttl == 900

    seen_counts: list[int] = []

    class _FakeModel:
        def predict(self, pairs, **kwargs):
            seen_counts.append(len(pairs))
            return [0.5 - i * 0.01 for i in range(len(pairs))]

    nodes = [NodeWithScore(node=TextNode(id_=f"n{i}", text=f"t{i}"), score=1.0 - i * 0.01) for i in range(25)]
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(li_rerank, "_cross_encoder", lambda *a, **k: _FakeModel())
        mp.setattr(li_rerank, "remote_rerank_enabled", lambda: False)
        res = li_rerank.rerank_nodes("q", nodes, top_k=5, model_name="local-bge")
    assert len(res) == 5
    # CPU candidate cap <= 12
    assert seen_counts == [12]

    class _SlowModel:
        def predict(self, pairs, **kwargs):
            time.sleep(0.3)
            return [0.0 for _ in pairs]

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DEEPTUTOR_RERANK_CPU_TIMEOUT_S", "0.05")
        mp.setattr(li_rerank, "_cross_encoder", lambda *a, **k: _SlowModel())
        mp.setattr(li_rerank, "remote_rerank_enabled", lambda: False)
        fallback = li_rerank.rerank_nodes("q", nodes, top_k=3, model_name="local-bge")
    assert [n.node.node_id for n in fallback] == ["n0", "n1", "n2"]


def test_query_rewrite_short_circuits_self_contained_explicit_queries() -> None:
    llm_calls = 0

    async def _complete_spy(*args, **kwargs):
        nonlocal llm_calls
        llm_calls += 1
        return "rewritten"

    cfg = {"enabled": True, "strategy": "standalone"}
    out1 = asyncio.run(
        rewrite_query(
            "What does Eq. (2.4) on p. 42 state?",
            settings=cfg,
            complete_fn=_complete_spy,
        )
    )
    assert out1.rewritten == "What does Eq. (2.4) on p. 42 state?"
    assert llm_calls == 0

    # Anaphoric follow-up still invokes rewrite.
    out2 = asyncio.run(
        rewrite_query(
            "What does it mean on p. 42?",
            settings=cfg,
            complete_fn=_complete_spy,
        )
    )
    assert out2.rewritten == "rewritten"
    assert llm_calls == 1


def test_openai_compatible_embedder_pools_clients_caches_cloud_and_throttles_health(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.services.embedding.adapters import openai_compatible as oc

    oc.clear_embedding_client_cache()

    async def _run():
        c1, close1 = oc._get_pooled_async_client(
            base_url="https://api.example.com/v1",
            api_key="sk-test",
            verify=True,
            timeout=httpx.Timeout(10.0),
        )
        c2, close2 = oc._get_pooled_async_client(
            base_url="https://api.example.com/v1",
            api_key="sk-test",
            verify=True,
            timeout=httpx.Timeout(10.0),
        )
        assert c1 is c2
        assert close1 is False and close2 is False

    asyncio.run(_run())
    oc.clear_embedding_client_cache()

    # Local health check throttled to 30s TTL after first check.
    local = oc.OpenAICompatibleEmbeddingAdapter(
        {
            "api_key": "sk-no-key-required",
            "base_url": "http://127.0.0.1:8123/v1",
            "model": "bge-m3",
        }
    )
    probes = 0

    class _FakeResp:
        status_code = 200

        def json(self):
            return {"models": ["bge-m3"], "retrieval_protocol": "v1"}

    class _FakeClient:
        async def get(self, *args, **kwargs):
            nonlocal probes
            probes += 1
            return _FakeResp()

    monkeypatch.setattr(oc, "capability_url", lambda url, model: "http://127.0.0.1:8123/health")
    monkeypatch.setattr(oc, "advertised_protocol", lambda body, model: {"query_cache": True})
    fake_client = _FakeClient()
    assert asyncio.run(local._local_retrieval_enabled(fake_client, "http://127.0.0.1:8123/v1/embeddings", "bge-m3")) is True
    assert asyncio.run(local._local_retrieval_enabled(fake_client, "http://127.0.0.1:8123/v1/embeddings", "bge-m3")) is True
    assert probes == 1


def test_visual_on_hit_auto_caps_at_one_and_skips_text_formula_queries() -> None:
    from deeptutor.tools import builtin as bt

    assert bt.MAX_VISUAL_ON_HIT_PAGES == 1
    assert not bt._VISUAL_QUERY_INTENT_RE.search("推导欧拉-拉格朗日公式")
    assert bt._VISUAL_QUERY_INTENT_RE.search("请解释图 3-2 中的电路图")


def test_rag_service_lru_cache_reuses_instance() -> None:
    from deeptutor.tools.rag_tool import clear_rag_service_cache, get_rag_service

    clear_rag_service_cache()
    s1 = get_rag_service(kb_base_dir="kb_root_a", provider="llamaindex")
    s2 = get_rag_service(kb_base_dir="kb_root_a", provider="llamaindex")
    s3 = get_rag_service(kb_base_dir="kb_root_b", provider="llamaindex")
    assert s1 is s2
    assert s1 is not s3
    clear_rag_service_cache()


@pytest.mark.asyncio
async def test_native_vector_async_and_read_session_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.rag import vector_retrieval as vr
    from deeptutor.services.rag import native_search as ns

    hub, fts, doc_id = _build_hub_and_doc(tmp_path)
    # Hub read_session reuses a single read-only SQLite connection per thread.
    with hub.read_session():
        with hub.connect(read_only=True) as c1:
            with hub.connect(read_only=True) as c2:
                assert c1 is c2

    # native_search._plan clamps max_tokens <= 160 cleanly.
    captured_calls: list[dict] = []

    async def _fake_complete(prompt, **kw):
        captured_calls.append({"prompt": prompt, "kw": kw})
        return "[0]"

    monkeypatch.setattr("deeptutor.services.llm.complete", _fake_complete)
    monkeypatch.setattr(
        "deeptutor.services.llm.get_llm_config",
        lambda: SimpleNamespace(binding="openai", model="gpt-4o-mini"),
    )
    out = await ns._plan("find chapter", system="outline prompt", max_tokens=512)
    assert out == "[0]"
    assert captured_calls and captured_calls[0]["kw"]["max_tokens"] <= 160

    # search_native_vectors_async awaits client.embed without invoking asyncio.run.
    monkeypatch.setattr(
        "deeptutor.services.rag.native_search.asyncio.run",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("asyncio.run forbidden")),
        raising=False,
    )
    res = await vr.search_native_vectors_async(
        hub,
        "Kirchhoff law",
        kb_ids={"kb1"},
        allowed_doc_ids={doc_id},
    )
    assert isinstance(res, list)


def test_openai_compatible_cloud_query_lru_caches_search_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.services.embedding.adapters import openai_compatible as oc
    from deeptutor.services.embedding.adapters.base import EmbeddingRequest

    oc.clear_embedding_client_cache()
    assert oc._CLOUD_QUERY_LRU_MAXSIZE == 512
    assert oc._CLOUD_QUERY_LRU_TTL_SECONDS == 600.0

    post_calls = 0

    class _FakeResp:
        status_code = 200

        def json(self):
            return {
                "data": [{"embedding": [0.25, 0.75]}],
                "model": "text-embedding-3-small",
                "usage": {"prompt_tokens": 2, "total_tokens": 2},
            }

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def post(self, *args, **kwargs):
            nonlocal post_calls
            post_calls += 1
            return _FakeResp()

        async def aclose(self):
            pass

    monkeypatch.setattr(oc.httpx, "AsyncClient", _FakeAsyncClient)
    adapter = oc.OpenAICompatibleEmbeddingAdapter(
        {
            "api_key": "sk-test",
            "base_url": "https://api.example.com/v1",
            "model": "text-embedding-3-small",
        }
    )
    req = EmbeddingRequest(
        texts=["Kirchhoff law"],
        model="text-embedding-3-small",
        input_type="search_query",
    )
    r1 = asyncio.run(adapter.embed(req))
    r2 = asyncio.run(adapter.embed(req))
    assert post_calls == 1
    assert r1.embeddings == [[0.25, 0.75]]
    assert r2.embeddings == [[0.25, 0.75]]
    assert r2.usage.get("cache_hit") is True
    oc.clear_embedding_client_cache()

