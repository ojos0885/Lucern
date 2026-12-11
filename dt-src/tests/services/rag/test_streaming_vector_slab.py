"""Offline end-to-end vector, lifecycle and concurrent publication contracts."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pytest

from deeptutor.services.rag import vector_slab as slabs
from deeptutor.services.rag import vector_slab_ivf
from deeptutor.services.rag.memory_governor import GovernedCache, RetrievalMemoryGovernor


def test_quantization_ivf_acl_updates_and_compaction(tmp_path, monkeypatch):
    monkeypatch.setattr(slabs, "FP16_LIMIT", 16)
    monkeypatch.setattr(slabs, "IVF_LIMIT", 40)
    monkeypatch.setattr(vector_slab_ivf, "IVF_LIMIT", 40)
    import deeptutor.services.rag.vector_slab_maintenance as maintain

    monkeypatch.setattr(maintain, "FP16_LIMIT", 16)
    pool = slabs.VectorSlab(
        tmp_path / "物理", embed_sig_hash="m1", chunk_policy_hash="split", dim=8
    )
    rng = np.random.default_rng(4096)
    a = rng.normal(size=(65, 8))
    with pool.bulk_ingest():
        pool.append(
            kb_id="one",
            doc_id="handout",
            chunk_ids=["q" + str(i) for i in range(65)],
            vectors=a,
            metadata=[{"locator": i % 5 + 1} for i in range(65)],
        )
        pool.append(kb_id="hidden", doc_id="exam", chunk_ids=["secret"], vectors=[a[31]])
    assert pool.search(a[31], kb_ids=["one"], top_k=1)[0].chunk_id == "q31"
    assert not pool.search(a[31], kb_ids=["one"], allowed_doc_ids=[])
    assert all(
        h.doc_id == "handout"
        for h in pool.search(a[31], kb_ids=["one", "hidden"], allowed_doc_ids=["handout"])
    )
    assert all(h.locator == 2 for h in pool.search(a[31], kb_ids=["one"], page_window=(2, 2)))
    assert pool.attach_existing(kb_id="two", doc_id="handout", chunk_ids=["q31", "absent"]) == [
        "absent"
    ]
    assert pool.existing_chunk_ids(["q31", "absent"]) == {"q31"}
    assert pool.search(a[31], kb_ids=["two"])[0].kb_id == "two"
    with pool.bulk_ingest():
        pool.delete_document(kb_id="one", doc_id="handout")
        assert not pool.search(a[31], kb_ids=["one"])
        assert pool.search(a[31], kb_ids=["two"])[0].chunk_id == "q31"

    def read():
        for _ in range(8):
            assert pool.search(a[31], kb_ids=["two"])[0].chunk_id == "q31"

    with ThreadPoolExecutor(3) as executor:
        jobs = [executor.submit(read), executor.submit(pool.compact), executor.submit(read)]
        for job in jobs:
            job.result()
    assert pool.verify_record(kb_id="two", doc_id="handout")


def test_slab_rollback_and_modality_dimension_boundaries(tmp_path):
    text = slabs.VectorSlab(tmp_path, embed_sig_hash="m", chunk_policy_hash="a", dim=2)
    image = slabs.VectorSlab(
        tmp_path, embed_sig_hash="m", chunk_policy_hash="a", dim=3, modality="image"
    )
    text.append(
        kb_id="k", doc_id="d", chunk_ids=["chapter"], vectors=[[1, 0]], metadata=[{"locator": 2}]
    )
    with pytest.raises(ValueError):
        text.append(
            kb_id="k", doc_id="d", chunk_ids=["chapter"], vectors=[[0, 0]], replace_locator=2
        )
    assert text.search([1, 0], kb_ids=["k"])[0].chunk_id == "chapter"
    assert not image.search([0, 1, 0], kb_ids=["k"])
    text.append(kb_id="k", doc_id="d", chunk_ids=[], vectors=[], replace_locator=2)
    assert text.search([1, 0], kb_ids=["k"]) == []


def test_governor_precise_scope_idle_and_pressure(tmp_path):
    now = [0]
    manager = RetrievalMemoryGovernor(clock=lambda: now[0])
    docs = GovernedCache(capacity=8, location=lambda k: k, manager=manager)
    models = GovernedCache(capacity=1, global_model=True, ttl=180, manager=manager)
    docs[tmp_path / "one" / "file"] = "one"
    docs[tmp_path / "two" / "file"] = "two"
    models["rank"] = "a"
    assert manager.invalidate(directory=tmp_path / "one") == 1
    assert list(docs.values()) == ["two"] and list(models.values()) == ["a"]
    now[0] = 181
    assert manager.sweep(rss=0) == 1 and not models
    for i in range(3):
        docs[tmp_path / str(i)] = i
    assert manager.sweep(rss=1.3 * 1024**3) == 2
    assert manager.sweep(rss=2 * 1024**3) == 2 and not docs


def test_native_kb_write_reload_query_page_and_document_removal(tmp_path, monkeypatch):
    from deeptutor.services.rag.chunk_types import ImageNode, TextNode

    from deeptutor.services.rag.index_probe import _inspect_llamaindex
    from deeptutor.services.rag.pipelines.native import embedding_adapter, slab_index, storage
    from deeptutor.services.rag.pipelines.native.config import RetrievalConfig

    model = SimpleNamespace(model_name="offline", get_query_embedding=lambda q: [1, 0])
    monkeypatch.setattr(embedding_adapter, "current_embedding", lambda: model)
    monkeypatch.setattr(
        "deeptutor.services.rag.embedding_signature.signature_from_embedding_config", lambda: None
    )
    monkeypatch.setattr(
        "deeptutor.services.rag.pipelines.native.config.retrieval_config_from_settings",
        lambda: RetrievalConfig(),
    )
    text = TextNode(
        id_="r1",
        text="Visible geometry angle.",
        metadata={"document_key": "book.md", "page_index": 1, "source_digest": "a" * 64},
        embedding=[1, 0],
    )
    stray = TextNode(
        id_="other",
        text="Hidden geometry angle.",
        metadata={"document_key": "other.md", "page_index": 0},
        embedding=[1, 0],
    )
    image = ImageNode(
        id_="picture",
        text="A page figure",
        metadata={"document_key": "image.md", "page_index": 2},
        embedding=[0, 0, 1],
    )
    old = tmp_path / "kb" / "version-1"
    new = old.parent / "version-2"
    assert storage.create_index([text, stray, image], old) == 3
    assert _inspect_llamaindex(old).ready
    from deeptutor.services.rag.index_probe import latest_ready_provider_version

    published = latest_ready_provider_version(old.parent, "llamaindex")
    assert published["version"] == old.name
    assert published["ready"] and published["probe_diagnostics"]["mode"] == "vector_slab"
    storage.verify_persisted_index(old)
    found = storage.retrieve_nodes(
        old, "geometry angle", document_keys=["book.md"], page_window=(2, 2)
    )
    assert [n.node.node_id for n in found] == ["r1"]
    assert not storage.retrieve_nodes(old, "geometry angle", document_keys=[])
    data = slab_index.manifest(old)
    assert slab_index.page_records(old, data, "a" * 64, 2)[0][0].node_id == "r1"
    corrected = TextNode(
        id_="r2", text="Revised geometry angle.", metadata=text.metadata, embedding=[1, 0]
    )
    slab_index.replace_page(new, data, "book.md", 2, corrected, removed=1)
    assert [
        n.node.node_id
        for n in storage.retrieve_nodes(new, "geometry angle", document_keys=["book.md"])
    ] == ["r2"]
    assert [
        n.node.node_id
        for n in storage.retrieve_nodes(old, "geometry angle", document_keys=["book.md"])
    ] == ["r1"]
    assert slab_index.delete_source(new, "other.md")
    assert not storage.retrieve_nodes(new, "Hidden geometry angle", document_keys=["other.md"])
