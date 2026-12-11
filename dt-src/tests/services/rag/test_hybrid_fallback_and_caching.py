"""Tests for hybrid vector->BM25/FTS fail-open fallback and hot-path caching."""

from __future__ import annotations

import asyncio
from contextvars import ContextVar
import json
from pathlib import Path
import socket
import threading
from types import SimpleNamespace
import time

import httpx
import pytest

from deeptutor.capabilities.reading.capability import ReadingCapability
from deeptutor.reading import ReadingStore, service as reading_service
from deeptutor.services.embedding.adapters import openai_compatible as oc_mod
from deeptutor.services.embedding.adapters.base import EmbeddingProviderError
from deeptutor.services.embedding.client import clear_embedding_query_cache, reset_embedding_client
from deeptutor.services.embedding.config import EmbeddingConfig
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.path_service import PathService
from deeptutor.services.rag import vector_retrieval as vr_mod
from deeptutor.services.rag.chunk_types import (
    BaseRetriever,
    Document,
    FUSION_MODES,
    MockEmbedding,
    NodeRelationship,
    NodeWithScore,
    Settings,
    TextNode,
)
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
from deeptutor.services.rag.document_router import DocumentRetrievalRouter
from deeptutor.services.rag.pipelines.native import (
    embedding_adapter as ea_mod,
    evidence_runtime as er_mod,
    rerank as rerank_mod,
    retrievers as ret_mod,
    slab_index as slab_mod,
)
from deeptutor.services.rag.pipelines.native.retrieval_diagnostics import capture_retrieval_trace
from deeptutor.services.rag.pipelines.native.retrievers import NativeDocumentStore as SimpleDocumentStore
from deeptutor.services.rag.vector_slab import VectorSlab
from tests._pdf_fixtures import PdfFixture

fts_compat_mod = ret_mod


@pytest.fixture(autouse=True)
def _clean_state():
    oc_mod.clear_embedding_client_cache()
    clear_embedding_query_cache()
    reset_embedding_client()
    vr_mod.clear_vector_binding_cache()
    slab_mod.clear_slab_cache()
    er_mod.clear_evidence_cache()
    reading_service.clear_reading_fts_cache()
    rerank_mod.clear_reranker_cache()
    yield
    oc_mod.clear_embedding_client_cache()
    clear_embedding_query_cache()
    reset_embedding_client()
    vr_mod.clear_vector_binding_cache()
    slab_mod.clear_slab_cache()
    er_mod.clear_evidence_cache()
    reading_service.clear_reading_fts_cache()
    rerank_mod.clear_reranker_cache()


def _build_hub_and_doc(tmp_path: Path, kb_id: str = "kb1"):
    source = tmp_path / "circuits.pdf"
    with PdfFixture() as pdf:
        p1 = pdf.add_page()
        p1.textbox(
            (40, 40, 540, 780),
            "Kirchhoff current law states algebraic sum of currents at a node equals zero. "
            "Theorem 2.1 proof uses charge conservation.",
            fontsize=11,
        )
        p2 = pdf.add_page()
        p2.textbox(
            (40, 40, 540, 780),
            "Hamiltonian canonical equations govern phase space evolution via symplectic forms.",
            fontsize=11,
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


@pytest.mark.asyncio
async def test_vector_retrieval_and_document_router_degrade_to_fts5_under_300ms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "dt_home"))
    PathService.reset_instance()
    try:
        hub, fts, doc_id = _build_hub_and_doc(tmp_path)
        kb_dir = tmp_path / "knowledge_bases" / "kb1"
        kb_dir.mkdir(parents=True, exist_ok=True)
        # Prepare minimal vector registry + slab so _prepare_search_plan activates vector search.
        from deeptutor.services.doc_hub.models import CHUNK_POLICY
        from deeptutor.services.rag.embedding_signature import signature_from_config

        dead_cfg = EmbeddingConfig(
            model="custom-local-embed",
            api_key="sk-no-key-required",
            base_url="http://127.0.0.1:18123/v1/embeddings",
            effective_url="http://127.0.0.1:18123/v1/embeddings",
            binding="custom",
            provider_name="custom",
            provider_mode="local",
            dim=2,
            send_dimensions=False,
            batch_size=8,
            request_timeout=30,
        )
        sig = signature_from_config(dead_cfg).hash()
        reg = vr_mod._registry(hub)
        from deeptutor.services.storage.sqlite_conn import open_sqlite

        with open_sqlite(reg) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO pools VALUES(?,?,?,?)",
                (sig, CHUNK_POLICY, "text", 2),
            )
        slab = VectorSlab(
            hub.root / "vectors",
            embed_sig_hash=sig,
            chunk_policy_hash=CHUNK_POLICY,
            modality="text",
            dim=2,
        )
        first_chunk = next(hub.iter_chunks(doc_id))
        slab.append(
            kb_id="kb1",
            doc_id=doc_id,
            chunk_ids=[first_chunk["chunk_id"]],
            vectors=[[1.0, 0.0]],
            metadata=[{"locator": first_chunk["locator"], "text": first_chunk["text"]}],
        )
        monkeypatch.setattr(
            vr_mod,
            "_binding",
            lambda _hub, _kb, *, write=False: (sig, dead_cfg),
        )

        post_calls = 0

        class _DeadAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def post(self, *args, **kwargs):
                nonlocal post_calls
                post_calls += 1
                raise httpx.ConnectError("connection refused")

            async def aclose(self):
                pass

        async def _forbid_sleep(_delay: float) -> None:
            raise AssertionError("Loopback ConnectError must not sleep")

        monkeypatch.setattr(oc_mod.httpx, "AsyncClient", _DeadAsyncClient)
        monkeypatch.setattr(asyncio, "sleep", _forbid_sleep)

        # Warm one-time lazy imports, CJK tokenizer, and tmp_path usage.sqlite3 DDL before timing fast-fail retrieval.
        from deeptutor.services import media_budget as mb_mod
        from deeptutor.services.embedding.client import get_embedding_client

        fts.search_units_fts(query="基尔霍夫电流定律", allowed_material_ids={doc_id})
        get_embedding_client(dead_cfg)
        with mb_mod.media_attempt("embedding", dead_cfg, 0, "bytes"):
            pass
        assert post_calls == 0

        router = DocumentRetrievalRouter(hub, fts, vector_search=vr_mod.search_native_vectors_async)
        scope = RetrievalScope(
            frozenset({"kb1"}), frozenset({doc_id}), embedding_ready=True, mode_hint="hybrid"
        )

        # First query: cross-lingual miss bypasses FTS5 early-stop, triggers 1 failed vector attempt (0 retries) in < 300ms.
        t0 = time.perf_counter()
        res1 = await router.retrieve(scope, "基尔霍夫电流定律", TurnRetrievalBudget())
        elapsed1 = time.perf_counter() - t0
        assert elapsed1 < 0.30
        assert post_calls == 1
        assert isinstance(res1.sources, list)

        # Second call within 30s: breaker open -> 0 network calls; embed fast-fails < 50ms and full plan+fallback < 150ms.
        t_embed = time.perf_counter()
        with pytest.raises(EmbeddingProviderError, match="circuit breaker open"):
            await get_embedding_client(dead_cfg).embed(["基尔霍夫电流定律"], input_type="search_query")
        assert (time.perf_counter() - t_embed) < 0.05

        t1 = time.perf_counter()
        vec_hits = await vr_mod.search_native_vectors_async(
            hub, "基尔霍夫电流定律", kb_ids={"kb1"}, allowed_doc_ids={doc_id}
        )
        elapsed_breaker = time.perf_counter() - t1
        assert vec_hits == []
        assert elapsed_breaker < 0.15
        assert post_calls == 1

        res2 = await router.retrieve(scope, "Kirchhoff current law", TurnRetrievalBudget())
        assert post_calls == 1
        assert any(s["locator"] == 1 for s in res2.sources)
    finally:
        PathService.reset_instance()


def test_vector_retrieval_binding_cache_hits_on_unchanged_mtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kb_base = tmp_path / "kbs"
    (kb_base / "kb1").mkdir(parents=True)
    cfg_path = kb_base / "kb_config.json"
    cfg_path.write_text("{}", encoding="utf-8")
    hub = DocumentHub(tmp_path / "account")

    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda _kb: SimpleNamespace(base_dir=str(kb_base), name="kb1"),
    )
    monkeypatch.setattr(
        "deeptutor.services.doc_hub.catalog.DocumentHub.for_kb",
        lambda _d: SimpleNamespace(root=hub.root),
    )
    calls = 0
    from deeptutor.services.config.knowledge_base_config import KnowledgeBaseConfigService

    def _fake_get(self, kb_name: str):
        nonlocal calls
        calls += 1
        return {"embedding_selection": {"provider": "openai", "model": "text-embedding-3-small"}}

    monkeypatch.setattr(KnowledgeBaseConfigService, "get_kb_config", _fake_get)
    monkeypatch.setattr(
        "deeptutor.services.rag.embedding_binding.binding_status",
        lambda _entry: (
            "ready",
            EmbeddingConfig(
                model="text-embedding-3-small",
                api_key="sk-test",
                base_url="https://api.example.com/v1/embeddings",
                effective_url="https://api.example.com/v1/embeddings",
                binding="openai",
                provider_name="openai",
                provider_mode="standard",
                dim=4,
            ),
        ),
    )

    first = vr_mod._binding(hub, "kb1", write=False)
    second = vr_mod._binding(hub, "kb1", write=False)
    assert first is not None and second is not None
    assert first[0] == second[0]
    assert calls == 1

    # Touching kb_config.json with new content invalidates mtime/size cache.
    cfg_path.write_text('{"updated": true}', encoding="utf-8")
    vr_mod._binding(hub, "kb1", write=False)
    assert calls == 2


def test_llamaindex_hybrid_retriever_degrades_on_vector_error_and_soft_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FailingVectorRetriever(BaseRetriever):
        channel_kind = "vector"

        def _retrieve(self, _query_bundle):
            raise EmbeddingProviderError("loopback offline", provider="openai_compat")

    class _SlowVectorRetriever(BaseRetriever):
        channel_kind = "vector"

        def _retrieve(self, _query_bundle):
            time.sleep(0.45)
            return [NodeWithScore(node=TextNode(id_="vec-late", text="late"), score=0.9)]

    class _LexicalRetriever(BaseRetriever):
        channel_kind = "lexical"

        def _retrieve(self, _query_bundle):
            return [
                NodeWithScore(
                    node=TextNode(id_="lex-1", text="Kirchhoff current law conservation"),
                    score=12.5,
                )
            ]

    # 1. Vector EmbeddingProviderError degrades cleanly to lexical RRF + records diagnostic stage.
    fusion_err = ret_mod._ConcurrentRRFQueryFusionRetriever(
        [_FailingVectorRetriever(), ret_mod._MatchedOnlyRetriever(_LexicalRetriever())],
        llm=None,
        mode=FUSION_MODES.RECIPROCAL_RANK,
        similarity_top_k=4,
        num_queries=1,
        use_async=False,
    )
    with capture_retrieval_trace() as trace:
        hits_err = fusion_err.retrieve("Kirchhoff current law")
    assert len(hits_err) == 1
    assert hits_err[0].node.node_id == "lex-1"
    assert abs(hits_err[0].score - (1.0 / 60.0)) < 1e-6
    assert any(
        s["stage"] == "vector" and s["status"] == "fallback:EmbeddingProviderError"
        for s in trace.to_dict()["stages"]
    )
    # Single-channel 1/60 score still passes source support for matching terms, and abstains on trap.
    assert rerank_mod.lacks_hybrid_source_support("Kirchhoff current law", hits_err) is False
    assert (
        rerank_mod.lacks_hybrid_source_support("quantum chromodynamics confinement", hits_err)
        is True
    )

    # 2. Vector soft timeout returns lexical hits promptly without waiting for slow vector worker.
    monkeypatch.setenv("DEEPTUTOR_VECTOR_SOFT_TIMEOUT_S", "0.05")
    fusion_slow = ret_mod._ConcurrentRRFQueryFusionRetriever(
        [_SlowVectorRetriever(), ret_mod._MatchedOnlyRetriever(_LexicalRetriever())],
        llm=None,
        mode=FUSION_MODES.RECIPROCAL_RANK,
        similarity_top_k=4,
        num_queries=1,
        use_async=False,
    )
    t0 = time.perf_counter()
    hits_slow = fusion_slow.retrieve("Kirchhoff current law")
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.25
    assert [h.node.node_id for h in hits_slow] == ["lex-1"]


def test_embedding_adapter_reuses_worker_loop_and_contextvars_and_short_circuits_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loops: list[int] = []
    seen_var: list[str] = []
    marker_var: ContextVar[str] = ContextVar("test_marker", default="unset")

    class _LoopClient:
        def __init__(self, model: str, val: float) -> None:
            self.config = SimpleNamespace(
                binding="openai",
                model=model,
                dim=1,
                effective_url="https://example.test/v1/embeddings",
                base_url="https://example.test/v1/embeddings",
                api_version=None,
                send_dimensions=None,
                batch_size=8,
            )
            self.val = val

        async def embed(self, texts, progress_callback=None, *, input_type=None):
            loops.append(id(asyncio.get_running_loop()))
            seen_var.append(marker_var.get())
            return [[self.val] for _ in texts]

    c1 = _LoopClient("m1", 1.0)
    c2 = _LoopClient("m2", 2.0)
    active = {"client": c1}
    monkeypatch.setattr(ea_mod, "get_embedding_client", lambda config=None: active["client"])

    bind_calls = 0
    orig_bind = ea_mod.CustomEmbedding._bind_client

    def _spy_bind(self, client):
        nonlocal bind_calls
        if client is not self._client:
            bind_calls += 1
        return orig_bind(self, client)

    monkeypatch.setattr(ea_mod.CustomEmbedding, "_bind_client", _spy_bind)

    emb = ea_mod.CustomEmbedding()
    assert bind_calls == 1

    tok = marker_var.set("alpha")
    try:
        assert emb._get_query_embedding("q1") == [1.0]
        assert emb._get_query_embedding("q2") == [1.0]
    finally:
        marker_var.reset(tok)

    # Repeated refresh_client with same client did NOT rebind; same persistent loop was reused.
    assert bind_calls == 1
    assert len(set(loops)) == 1
    assert seen_var == ["alpha", "alpha"]

    # Changing client still refreshes properly.
    active["client"] = c2
    assert emb._get_query_embedding("q3") == [2.0]
    assert bind_calls == 2


def test_slab_index_hybrid_fallback_and_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prev_embed_model = getattr(Settings, "_embed_model", None)
    Settings.embed_model = MockEmbedding(embed_dim=2)
    try:
        storage_dir = tmp_path / "kb" / "version-1"
        storage_dir.mkdir(parents=True)
        doc = Document(
            id_="d1",
            text="Stokes theorem connects surface curl to boundary line integral.",
            metadata={"document_key": "calc.pdf", "page_index": 0, "chunk_id": "c1"},
            embedding=[1.0, 0.0],
        )
        data = {
            "format": 1,
            "embedding": "a" * 64,
            "policy": "b" * 64,
            "sources": {},
        }
        manifest_data = slab_mod.ingest(storage_dir, [doc], data=data)
        assert manifest_data["sources"]["calc.pdf"]["base"]["count"] == 1

        # manifest() and _fts(..., read_only=True) reuse cached objects on unchanged mtime.
        m1 = slab_mod.manifest(storage_dir)
        m2 = slab_mod.manifest(storage_dir)
        assert m1 == m2
        ns = manifest_data["sources"]["calc.pdf"]["base"]["namespace"]
        fts1 = slab_mod._fts(storage_dir, ns, read_only=True)
        fts2 = slab_mod._fts(storage_dir, ns, read_only=True)
        assert fts1 is fts2

        # Hybrid retrieve degrades cleanly to FTS5 when get_query_embedding raises EmbeddingProviderError.
        class _FailingEmbedder:
            def get_query_embedding(self, _q: str):
                raise EmbeddingProviderError("127.0.0.1 offline", provider="openai_compat")

        monkeypatch.setattr(
            "deeptutor.services.rag.pipelines.native.embedding_adapter.current_embedding",
            lambda: _FailingEmbedder(),
        )
        hits = slab_mod.retrieve(storage_dir, "Stokes theorem", top_k=3)
        assert len(hits) == 1
        assert "Stokes theorem" in hits[0].node.get_content()
    finally:
        Settings._embed_model = prev_embed_model


def test_fts_compat_ro_fast_path_skips_project_on_warm_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = tmp_path / "storage"
    storage.mkdir()
    nodes = [
        TextNode(
            id_="n1",
            text="Noether theorem relates continuous symmetries to conservation laws.",
            metadata={"document_key": "physics.pdf", "page_index": 0},
        )
    ]
    ds = SimpleDocumentStore()
    ds.add_documents(nodes)
    ds.persist(str(storage / "docstore.json"))

    r1, fp1 = fts_compat_mod.open_node_retriever(storage, top_k=4)
    assert r1.sidecar_state == "rebuilt"

    monkeypatch.setattr(
        fts_compat_mod,
        "_project",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("_project must be skipped on warm RO path")),
    )
    r2, fp2 = fts_compat_mod.open_node_retriever(storage, top_k=4)
    assert fp2 == fp1
    assert r2.sidecar_state == "loaded"
    hits = r2.retrieve("Noether theorem")
    assert len(hits) == 1


def test_evidence_runtime_caches_visual_records_and_content_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kb = tmp_path / "kb"
    storage = kb / "version-1"
    storage.mkdir(parents=True)
    (kb / "visual_assets").mkdir()
    (kb / "visual_assets" / "manifest.json").write_text(
        json.dumps({"assets": {"v1": {"source_path": "book.pdf", "page": 1}}}),
        encoding="utf-8",
    )
    root = tmp_path / "parse_cache"
    meta = {
        "document_key": "book.pdf",
        "source_digest": "a" * 64,
        "source_schema_version": 1,
        "page_index": 0,
        "page_count": 1,
        "parser_signature": "b" * 16,
        "file_path": str(kb / "raw" / "book.pdf"),
        "file_name": "book.pdf",
        "page_status": "searchable",
    }
    parent = Document(id_="parent", text="Body text.", metadata=meta)
    child = TextNode(
        id_="child",
        text="Body text.",
        metadata=dict(meta),
        relationships={NodeRelationship.SOURCE: parent.as_related_node_info()},
    )
    work = er_mod.signature_dir(root, "a" * 16, "b" * 16)
    (work / "doc" / "auto").mkdir(parents=True)
    (work / "manifest.json").write_text(
        json.dumps({"created_at": "now", "source_hash": "a" * 16, "signature": "b" * 16}),
        encoding="utf-8",
    )
    content = work / "doc" / "auto" / "book_content_list.json"
    content.write_text(
        json.dumps([{"type": "text", "page_idx": 0, "text": "Body text."}]),
        encoding="utf-8",
    )

    json_calls: list[Path] = []
    orig_json = er_mod._json

    def _spy_json(path, *args, **kwargs):
        json_calls.append(Path(path))
        return orig_json(path, *args, **kwargs)

    monkeypatch.setattr(er_mod, "_json", _spy_json)
    index = SimpleNamespace(docstore=SimpleNamespace(docs={"child": child}))
    hits = [NodeWithScore(node=child, score=0.8)]

    er_mod.evidence_selector(index, storage, (kb, root), candidates=hits)
    first_content_reads = sum(1 for p in json_calls if p.name.endswith("_content_list.json"))
    first_visual_reads = sum(1 for p in json_calls if p.name == "manifest.json" and p.parent.name == "visual_assets")
    assert first_content_reads == 1
    assert first_visual_reads == 1

    er_mod.evidence_selector(index, storage, (kb, root), candidates=hits)
    second_content_reads = sum(1 for p in json_calls if p.name.endswith("_content_list.json"))
    second_visual_reads = sum(1 for p in json_calls if p.name == "manifest.json" and p.parent.name == "visual_assets")
    assert second_content_reads == 1
    assert second_visual_reads == 1

    er_mod.clear_evidence_cache()
    er_mod.evidence_selector(index, storage, (kb, root), candidates=hits)
    assert sum(1 for p in json_calls if p.name.endswith("_content_list.json")) == 2


def test_reading_service_caches_fts_index_and_locate_reuses_manifest_and_units(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    try:
        store = ReadingStore()
        pdf = tmp_path / "notes.pdf"
        with PdfFixture() as doc:
            for i in range(1, 13):
                p = doc.add_page()
                p.textbox(
                    (40, 40, 540, 780),
                    f"Page {i}: Gauss divergence theorem connects flux and divergence integral.",
                    fontsize=11,
                )
            doc.save(pdf)
        mat = store.ingest(pdf)

        # 1. search_material caches ReadingFtsIndex (single _connect per warm query).
        from deeptutor.reading import fts_index as rfi_mod

        connect_calls = 0
        orig_connect = rfi_mod.ReadingFtsIndex._connect

        def _spy_connect(self):
            nonlocal connect_calls
            connect_calls += 1
            return orig_connect(self)

        monkeypatch.setattr(rfi_mod.ReadingFtsIndex, "_connect", _spy_connect)
        r1 = reading_service.search_material(store, mat.material_id, "Gauss divergence theorem")
        after_r1 = connect_calls
        r2 = reading_service.search_material(store, mat.material_id, "Gauss divergence theorem")
        assert r1.hits and r2.hits
        assert connect_calls - after_r1 == 1  # Cached ReadingFtsIndex + _df_cache = 1 conn on warm query!

        # 2. ReadingCapability._locate reads manifest once and each unit locator at most once.
        manifest_calls = 0
        unit_reads: list[int] = []
        orig_manifest = ReadingStore.manifest
        orig_unit = ReadingStore.revision_unit_text

        def _spy_manifest(self, material_id: str):
            nonlocal manifest_calls
            manifest_calls += 1
            return orig_manifest(self, material_id)

        def _spy_unit(self, material_id: str, revision: int, locator: int):
            unit_reads.append(locator)
            return orig_unit(self, material_id, revision, locator)

        monkeypatch.setattr(ReadingStore, "manifest", _spy_manifest)
        monkeypatch.setattr(ReadingStore, "revision_unit_text", _spy_unit)

        located = ReadingCapability._locate(
            mat.material_id,
            "Gauss divergence flux",
            skip_pdf=False,
            expected_revision=mat.revision,
        )
        assert located is not None
        assert located[3]["high_confidence"] is True
        # No unit locator is read twice between _evaluate_locate_confidence and one-hop assembly.
        assert len(unit_reads) >= 1
        assert len(unit_reads) == len(set(unit_reads))
        # _locate itself no longer performs the trailing duplicate store.manifest() check.
        assert manifest_calls <= 4
    finally:
        PathService.reset_instance()


def _unbound_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.asyncio
async def test_document_router_real_unbound_socket_trips_breaker_under_300ms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "dt_home"))
    PathService.reset_instance()
    try:
        port = _unbound_loopback_port()
        url = f"http://127.0.0.1:{port}/v1/embeddings"
        hub, fts, doc_id = _build_hub_and_doc(tmp_path)
        from deeptutor.services.doc_hub.models import CHUNK_POLICY
        from deeptutor.services.embedding.client import get_embedding_client
        from deeptutor.services.rag.embedding_signature import signature_from_config
        from deeptutor.services.storage.sqlite_conn import open_sqlite
        import deeptutor.services.media_budget  # noqa: F401

        dead_cfg = EmbeddingConfig(
            model="custom-local-embed",
            api_key="sk-no-key-required",
            base_url=url,
            effective_url=url,
            binding="custom",
            provider_name="custom",
            provider_mode="local",
            dim=2,
            send_dimensions=False,
            batch_size=8,
            request_timeout=30,
        )
        sig = signature_from_config(dead_cfg).hash()
        with open_sqlite(vr_mod._registry(hub)) as conn:
            conn.execute("INSERT OR IGNORE INTO pools VALUES(?,?,?,?)", (sig, CHUNK_POLICY, "text", 2))
        slab = VectorSlab(
            hub.root / "vectors",
            embed_sig_hash=sig,
            chunk_policy_hash=CHUNK_POLICY,
            modality="text",
            dim=2,
        )
        first_chunk = next(hub.iter_chunks(doc_id))
        slab.append(
            kb_id="kb1",
            doc_id=doc_id,
            chunk_ids=[first_chunk["chunk_id"]],
            vectors=[[1.0, 0.0]],
            metadata=[{"locator": first_chunk["locator"], "text": first_chunk["text"]}],
        )
        monkeypatch.setattr(vr_mod, "_binding", lambda _hub, _kb, *, write=False: (sig, dead_cfg))

        fts.search_units_fts(query="基尔霍夫电流定律", allowed_material_ids={doc_id})
        get_embedding_client(dead_cfg)
        # Initialize tmp_path usage.sqlite3 DDL and one-time httpx/httpcore async imports before timing.
        import httpcore._async.connection_pool  # noqa: F401
        from deeptutor.services import media_budget as mb_mod

        with mb_mod.media_attempt("embedding", dead_cfg, 0, "bytes"):
            pass

        router = DocumentRetrievalRouter(hub, fts, vector_search=vr_mod.search_native_vectors_async)
        scope = RetrievalScope(
            frozenset({"kb1"}), frozenset({doc_id}), embedding_ready=True, mode_hint="hybrid"
        )

        t0 = time.perf_counter()
        res1 = await router.retrieve(scope, "基尔霍夫电流定律", TurnRetrievalBudget())
        elapsed1 = time.perf_counter() - t0
        assert elapsed1 < 0.30
        assert isinstance(res1.sources, list)
        assert oc_mod._is_loopback_breaker_open_readonly(("http", f"127.0.0.1:{port}")) is True

        t1 = time.perf_counter()
        res2 = await router.retrieve(scope, "麦克斯韦方程组", TurnRetrievalBudget())
        elapsed2 = time.perf_counter() - t1
        assert elapsed2 < 0.05
        assert isinstance(res2.sources, list)
    finally:
        PathService.reset_instance()


def test_slab_index_real_unbound_socket_qwen3_fast_fails_both_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "dt_home"))
    PathService.reset_instance()
    prev_embed_model = getattr(Settings, "_embed_model", None)
    try:
        import deeptutor.services.media_budget  # noqa: F401
        from deeptutor.services.embedding.client import get_embedding_client

        Settings.embed_model = MockEmbedding(embed_dim=2)
        storage_dir = tmp_path / "kb" / "version-1"
        storage_dir.mkdir(parents=True)
        doc = Document(
            id_="d1",
            text="Stokes theorem connects surface curl to boundary line integral.",
            metadata={"document_key": "calc.pdf", "page_index": 0, "chunk_id": "c1"},
            embedding=[1.0, 0.0],
        )
        manifest_data = slab_mod.ingest(
            storage_dir,
            [doc],
            data={"format": 1, "embedding": "a" * 64, "policy": "b" * 64, "sources": {}},
        )

        port = _unbound_loopback_port()
        url = f"http://127.0.0.1:{port}/v1/embeddings"
        dead_cfg = EmbeddingConfig(
            model="qwen3-embedding-0.6b",
            api_key="",
            base_url=url,
            effective_url=url,
            binding="custom",
            provider_name="custom",
            provider_mode="local",
            dim=2,
            send_dimensions=False,
            batch_size=8,
            request_timeout=30,
        )
        monkeypatch.setattr(
            ea_mod,
            "get_embedding_client",
            lambda config=None: get_embedding_client(dead_cfg if config is None else config),
        )
        Settings.embed_model = ea_mod.CustomEmbedding(embedding_config=dead_cfg)
        ns = manifest_data["sources"]["calc.pdf"]["base"]["namespace"]
        slab_mod._fts(storage_dir, ns, read_only=True)
        ret_mod._vector_fallback_errors()
        get_embedding_client(dead_cfg)
        ea_mod._get_worker_event_loop()
        from deeptutor.services import media_budget as mb_mod

        with mb_mod.media_attempt("embedding", dead_cfg, 0, "bytes"):
            pass

        t0 = time.perf_counter()
        hits1 = slab_mod.retrieve(storage_dir, "Stokes theorem", top_k=3)
        elapsed1 = time.perf_counter() - t0
        assert elapsed1 < 0.30
        assert len(hits1) == 1
        assert oc_mod._is_loopback_breaker_open_readonly(("http", f"127.0.0.1:{port}")) is True

        t1 = time.perf_counter()
        hits2 = slab_mod.retrieve(storage_dir, "Stokes theorem", top_k=3)
        elapsed2 = time.perf_counter() - t1
        assert elapsed2 < 0.05
        assert len(hits2) == 1
    finally:
        Settings._embed_model = prev_embed_model
        PathService.reset_instance()


def test_reading_service_invalidates_cached_fts_on_inplace_db_update(tmp_path: Path) -> None:
    from deeptutor.reading.fts_index import ReadingFtsIndex

    db_path = tmp_path / "doc_fts.sqlite3"
    idx_writer1 = ReadingFtsIndex(db_path)
    idx_writer1.index_material_units(
        material_id="mat1",
        title="Book 1",
        revision="1",
        units=[(1, "w_quantum mechanics wave function")],
    )

    cached1 = reading_service._get_reading_fts_index(db_path)
    assert cached1._document_frequency({"w_quantum"}).get("w_quantum") == 1

    idx_writer2 = ReadingFtsIndex(db_path)
    idx_writer2.index_material_units(
        material_id="mat1",
        title="Book 1",
        revision="2",
        units=[(i, f"page {i} w_quantum mechanics") for i in range(1, 6)],
    )

    cached2 = reading_service._get_reading_fts_index(db_path)
    assert cached2 is not cached1
    assert cached2._document_frequency({"w_quantum"}).get("w_quantum") == 5


def test_embedding_adapter_nested_call_on_worker_loop_does_not_deadlock_or_raise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker_var: ContextVar[str] = ContextVar("nested_marker", default="unset")
    seen: list[tuple[str, str, int]] = []
    emb_holder: dict[str, ea_mod.CustomEmbedding] = {}

    class _NestedClient:
        def __init__(self) -> None:
            self.config = SimpleNamespace(
                binding="openai",
                model="m-nested",
                dim=1,
                effective_url="https://example.test/v1/embeddings",
                base_url="https://example.test/v1/embeddings",
                api_version=None,
                send_dimensions=None,
                batch_size=8,
            )

        async def embed(self, texts, progress_callback=None, *, input_type=None):
            seen.append((texts[0], marker_var.get(), threading.get_ident()))
            if texts[0] == "outer":
                inner_vec = emb_holder["emb"]._get_query_embedding("inner")
                return [[inner_vec[0] + 1.0]]
            return [[2.0]]

    client = _NestedClient()
    monkeypatch.setattr(ea_mod, "get_embedding_client", lambda config=None: client)
    emb = ea_mod.CustomEmbedding()
    emb_holder["emb"] = emb

    tok = marker_var.set("ctx-ok")
    try:
        result = emb._get_query_embedding("outer")
    finally:
        marker_var.reset(tok)

    assert result == [3.0]
    assert [row[:2] for row in seen] == [("outer", "ctx-ok"), ("inner", "ctx-ok")]
    assert seen[0][2] != seen[1][2]


def test_llamaindex_hybrid_retriever_five_run_stress_no_lexical_starvation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _SlowVectorRetriever(BaseRetriever):
        channel_kind = "vector"

        def _retrieve(self, _query_bundle):
            time.sleep(0.45)
            return [NodeWithScore(node=TextNode(id_="vec-late", text="late"), score=0.9)]

    class _LexicalRetriever(BaseRetriever):
        channel_kind = "lexical"

        def _retrieve(self, _query_bundle):
            return [
                NodeWithScore(
                    node=TextNode(id_="lex-1", text="Kirchhoff current law conservation"),
                    score=12.5,
                )
            ]

    monkeypatch.setenv("DEEPTUTOR_VECTOR_SOFT_TIMEOUT_S", "0.05")
    fusion = ret_mod._ConcurrentRRFQueryFusionRetriever(
        [_SlowVectorRetriever(), ret_mod._MatchedOnlyRetriever(_LexicalRetriever())],
        llm=None,
        mode=FUSION_MODES.RECIPROCAL_RANK,
        similarity_top_k=4,
        num_queries=1,
        use_async=False,
    )
    for run_idx in range(5):
        t0 = time.perf_counter()
        hits = fusion.retrieve("Kirchhoff current law")
        elapsed = time.perf_counter() - t0
        assert [h.node.node_id for h in hits] == ["lex-1"], f"run {run_idx} leaked slow vector hit"
        assert elapsed < 0.25, f"run {run_idx} took {elapsed:.4f}s >= 0.25s"


def test_retrieval_config_cache_hits_and_invalidates_on_save_or_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mu_isolated_root: Path,
    isolated_vault_paths: Path,
) -> None:
    from deeptutor.services.config import get_runtime_settings_service, runtime_settings
    from deeptutor.services.rag.pipelines.native import config as rag_cfg

    monkeypatch.delenv("DEEPTUTOR_RAG_RETRIEVAL_PROFILE", raising=False)
    monkeypatch.delenv("RAG_RETRIEVAL_PROFILE", raising=False)
    PathService.reset_instance()
    rag_cfg.clear_retrieval_config_cache()
    try:
        svc = get_runtime_settings_service()
        assert str(svc.settings_dir).startswith(str(mu_isolated_root.resolve()))
        svc.save_llamaindex({"retrieval_profile": "hybrid", "top_k": 5})

        doc_calls = 0
        orig_runtime_document = runtime_settings.runtime_document

        def _spy_runtime_document(*args, **kwargs):
            nonlocal doc_calls
            doc_calls += 1
            return orig_runtime_document(*args, **kwargs)

        monkeypatch.setattr(runtime_settings, "runtime_document", _spy_runtime_document)

        c1 = rag_cfg.retrieval_config_from_settings()
        c2 = rag_cfg.retrieval_config_from_settings()
        assert c1.profile == "hybrid"
        assert c2 == c1
        assert doc_calls == 1

        svc.save_llamaindex({"retrieval_profile": "vector", "top_k": 5})
        c3 = rag_cfg.retrieval_config_from_settings()
        c4 = rag_cfg.retrieval_config_from_settings()
        assert c3.profile == "vector"
        assert c4 == c3
        assert doc_calls == 3  # 1 for save_llamaindex + 1 for cache miss reload, 0 on c4

        monkeypatch.setenv("DEEPTUTOR_RAG_RETRIEVAL_PROFILE", "hybrid")
        c5 = rag_cfg.retrieval_config_from_settings()
        c6 = rag_cfg.retrieval_config_from_settings()
        assert c5.profile == "hybrid"
        assert c6 == c5
        assert doc_calls == 4  # 1 reload for env change, 0 on c6
    finally:
        rag_cfg.clear_retrieval_config_cache()
        PathService.reset_instance()


def test_retrieval_config_and_slab_retrieve_cold_10_thread_storm_singleflight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mu_isolated_root: Path,
    isolated_vault_paths: Path,
) -> None:
    from deeptutor.services.config import get_runtime_settings_service, runtime_settings
    from deeptutor.services.rag.pipelines.native import config as rag_cfg

    monkeypatch.delenv("DEEPTUTOR_RAG_RETRIEVAL_PROFILE", raising=False)
    monkeypatch.delenv("RAG_RETRIEVAL_PROFILE", raising=False)
    monkeypatch.setenv("DEEPTUTOR_VECTOR_SOFT_TIMEOUT_S", "0.05")
    PathService.reset_instance()
    rag_cfg.clear_retrieval_config_cache()
    slab_mod.clear_slab_cache()
    prev_embed_model = getattr(Settings, "_embed_model", None)
    stop_event = threading.Event()

    try:
        svc = get_runtime_settings_service()
        assert str(svc.settings_dir).startswith(str(mu_isolated_root.resolve()))
        settings_path = svc.path_for("llamaindex")
        assert not settings_path.exists()

        count_lock = threading.Lock()
        doc_calls = 0
        orig_runtime_document = runtime_settings.runtime_document

        def _spy_runtime_document(*args, **kwargs):
            nonlocal doc_calls
            with count_lock:
                doc_calls += 1
            return orig_runtime_document(*args, **kwargs)

        monkeypatch.setattr(runtime_settings, "runtime_document", _spy_runtime_document)

        # 1. Cold 10-thread storm on retrieval_config_from_settings() before llamaindex.json exists.
        barrier1 = threading.Barrier(10)
        cfg_latencies_ms: list[float] = [0.0] * 10
        cfg_results: list[object] = [None] * 10
        cfg_errors: list[BaseException | None] = [None] * 10

        def _cfg_worker(idx: int) -> None:
            try:
                barrier1.wait(timeout=5.0)
                t0 = time.perf_counter()
                cfg_results[idx] = rag_cfg.retrieval_config_from_settings()
                cfg_latencies_ms[idx] = (time.perf_counter() - t0) * 1000.0
            except BaseException as exc:  # pragma: no cover - diagnostic capture
                cfg_errors[idx] = exc

        threads1 = [threading.Thread(target=_cfg_worker, args=(i,)) for i in range(10)]
        for t in threads1:
            t.start()
        for t in threads1:
            t.join(timeout=10.0)
            assert not t.is_alive()

        assert all(err is None for err in cfg_errors), cfg_errors
        assert all(getattr(c, "profile", None) == "hybrid" for c in cfg_results)
        assert doc_calls == 1
        assert max(cfg_latencies_ms) < 500.0

        # 2. Prepare a slab and verify 10-thread cold slab_index.retrieve() storm after save_llamaindex().
        Settings.embed_model = MockEmbedding(embed_dim=2)
        storage_dir = tmp_path / "kb" / "version-1"
        storage_dir.mkdir(parents=True)
        doc = Document(
            id_="d1",
            text="Bayes theorem relates conditional probabilities of hypothesis and evidence.",
            metadata={"document_key": "prob.pdf", "page_index": 0, "chunk_id": "c1"},
            embedding=[1.0, 0.0],
        )
        slab_mod.ingest(
            storage_dir,
            [doc],
            data={"format": 1, "embedding": "a" * 64, "policy": "b" * 64, "sources": {}},
        )

        class _SlowEmbedder:
            def get_query_embedding(self, _q: str):
                stop_event.wait(0.5)
                return [1.0, 0.0]

        monkeypatch.setattr(ea_mod, "current_embedding", lambda: _SlowEmbedder())

        svc.save_llamaindex({"retrieval_profile": "hybrid", "top_k": 3})
        with count_lock:
            doc_calls = 0
        rag_cfg.clear_retrieval_config_cache()
        slab_mod.clear_slab_cache()

        barrier2 = threading.Barrier(10)
        slab_latencies_ms: list[float] = [0.0] * 10
        slab_hits: list[list] = [[] for _ in range(10)]
        slab_errors: list[BaseException | None] = [None] * 10

        def _slab_worker(idx: int, barrier: threading.Barrier, lats: list[float], hits_out: list[list], errs: list[BaseException | None]) -> None:
            try:
                barrier.wait(timeout=5.0)
                t0 = time.perf_counter()
                hits_out[idx] = slab_mod.retrieve(storage_dir, "Bayes theorem", top_k=3)
                lats[idx] = (time.perf_counter() - t0) * 1000.0
            except BaseException as exc:  # pragma: no cover - diagnostic capture
                errs[idx] = exc

        threads2 = [
            threading.Thread(
                target=_slab_worker,
                args=(i, barrier2, slab_latencies_ms, slab_hits, slab_errors),
            )
            for i in range(10)
        ]
        for t in threads2:
            t.start()
        for t in threads2:
            t.join(timeout=10.0)
            assert not t.is_alive()
        stop_event.set()

        assert all(err is None for err in slab_errors), slab_errors
        assert all(len(h) == 1 and "Bayes theorem" in h[0].node.get_content() for h in slab_hits)
        assert doc_calls == 1
        assert max(slab_latencies_ms) < 500.0

        # 3. Also verify 10-thread cold slab_index.retrieve() storm when llamaindex.json does not exist.
        settings_path.unlink(missing_ok=True)
        stop_event.clear()
        with count_lock:
            doc_calls = 0
        rag_cfg.clear_retrieval_config_cache()
        slab_mod.clear_slab_cache()

        barrier3 = threading.Barrier(10)
        cold_slab_latencies_ms: list[float] = [0.0] * 10
        cold_slab_hits: list[list] = [[] for _ in range(10)]
        cold_slab_errors: list[BaseException | None] = [None] * 10

        threads3 = [
            threading.Thread(
                target=_slab_worker,
                args=(i, barrier3, cold_slab_latencies_ms, cold_slab_hits, cold_slab_errors),
            )
            for i in range(10)
        ]
        for t in threads3:
            t.start()
        for t in threads3:
            t.join(timeout=10.0)
            assert not t.is_alive()
        stop_event.set()

        assert all(err is None for err in cold_slab_errors), cold_slab_errors
        assert all(len(h) == 1 and "Bayes theorem" in h[0].node.get_content() for h in cold_slab_hits)
        assert doc_calls == 1
        assert max(cold_slab_latencies_ms) < 500.0
    finally:
        stop_event.set()
        Settings._embed_model = prev_embed_model
        rag_cfg.clear_retrieval_config_cache()
        slab_mod.clear_slab_cache()
        PathService.reset_instance()
