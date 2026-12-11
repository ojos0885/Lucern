"""Scope isolation and cache lifecycle with real local FAISS/BM25 engines."""

from concurrent.futures import ThreadPoolExecutor
import os
import threading

from deeptutor.services.rag.chunk_types import MockEmbedding, Settings, TextNode
import pytest

from deeptutor.services.rag.pipelines.native import retrievers, storage
from deeptutor.services.rag.pipelines.native.retrievers import (
    LexicalBM25Retriever,
    VectorStoreIndex,
)
scoped_cache = retrievers


@pytest.fixture(autouse=True)
def clear():
    storage.clear_index_cache()
    yield
    storage.clear_index_cache()


def make_index(*, prefix="", book="wanted.pdf"):
    # These fixtures represent credible semantic hits against MockEmbedding's constant query.
    # Symmetric vectors keep the four in-scope passages tied while the distractor scores higher.
    nodes = [
        TextNode(
            id_=prefix + str(i),
            text=text,
            embedding=vector,
            metadata={"document_key": key, "page_status": status},
        )
        for i, text, vector, key, status in [
            (0, "随机变量的概率分布与期望", [1.0, 0.5, 0.5, 0.5], book, "searchable"),
            (1, "独立事件概率 P(A)P(B)", [0.5, 1.0, 0.5, 0.5], book, "searchable"),
            (2, "方差与数学期望", [0.5, 0.5, 1.0, 0.5], book, "searchable"),
            (3, "条件概率 P(A|B)", [0.5, 0.5, 0.5, 1.0], book, "searchable"),
            (4, "随机变量 概率分布 方差 期望", [1.0, 1.0, 1.0, 1.0], "other.pdf", "searchable"),
            (5, "概率方差", [1.0, 0.5, 1.0, 0.5], book, "unsearchable"),
        ]
    ]
    return VectorStoreIndex(
        nodes=nodes,
        embed_model=MockEmbedding(embed_dim=4),
    )


def identity(hits):
    return [(hit.node.node_id, hit.node.text, hit.score) for hit in hits]


def test_repeated_queries_reuse_corpus_without_embedding_documents(monkeypatch):
    from deeptutor.services.rag.pipelines.native import retrievers as fts_compat

    index = make_index()
    builds = []
    original_index = fts_compat._project

    def counted(*args, **kwargs):
        state = original_index(*args, **kwargs)
        if state == "rebuilt":
            builds.append(state)
        return state

    monkeypatch.setattr(fts_compat, "_project", counted)
    original_embed = MockEmbedding.get_text_embedding_batch

    def no_documents(embed, texts, *args, **kwargs):
        assert not texts, "stored document vectors must be reused"
        return original_embed(embed, texts, *args, **kwargs)

    monkeypatch.setattr(MockEmbedding, "get_text_embedding_batch", no_documents)
    first = retrievers.retrieve_scoped_nodes(index, "概率", ["wanted.pdf"], top_k=3)
    assert len(first) == 3 and {hit.node.node_id for hit in first} <= {"0", "1", "2", "3"}
    assert len(builds) == 1

    # Warm queries must not reconstruct either source or selected docstore.
    def forbidden(store):
        raise AssertionError("warm query deserialized the docstore")

    monkeypatch.setattr(type(index.docstore), "docs", property(forbidden))
    for keys in [["wanted.pdf"], ["wanted.pdf", "wanted.pdf"]]:
        assert identity(retrievers.retrieve_scoped_nodes(index, "概率", keys, top_k=3)) == identity(
            first
        )
    assert len(builds) == 1


def test_source_identity_and_document_scope_remain_isolated():
    one = make_index(prefix="one-")
    two = make_index(prefix="two-")
    for index, prefix in [(one, "one-"), (two, "two-")]:
        hits = retrievers.retrieve_scoped_nodes(index, "概率", ["wanted.pdf"], top_k=4)
        assert len(hits) == 4 and all(hit.node.node_id.startswith(prefix) for hit in hits)
        foreign = retrievers.retrieve_scoped_nodes(index, "概率", ["other.pdf"], top_k=4)
        assert [hit.node.node_id for hit in foreign] == [prefix + "4"]
        assert retrievers.retrieve_scoped_nodes(index, "概率", []) == []
        assert retrievers.retrieve_scoped_nodes(index, "概率", ["missing.pdf"]) == []


def test_physical_window_precedes_both_channels_and_is_part_of_the_cache_key():
    nodes = []
    for name, book, page in [
        ("previous", "book.pdf", 9), ("wanted", "book.pdf", 10),
        ("following", "book.pdf", 11), ("other", "other.pdf", 10),
    ]:
        nodes.append(TextNode(id_=name, text="相同术语", embedding=[1.0] * 4, metadata={
            "document_key": book, "page_status": "searchable", "page_label": "10",
            "source_schema_version": 1, "source_digest": "a" * 64, "page_index": page - 1,
        }))
    nodes.append(TextNode(id_="printed-only", text="相同术语", embedding=[1.0] * 4,
                          metadata={"document_key": "book.pdf", "page_status": "searchable", "page_label": "10"}))
    index = VectorStoreIndex(nodes=nodes, embed_model=MockEmbedding(embed_dim=4))

    def ids(keys, window):
        hits = retrievers.retrieve_scoped_nodes(index, "相同术语", keys, page_window=window, top_k=8)
        return {hit.node.node_id for hit in hits}

    assert ids(None, (10, 10)) == {"wanted", "other"}
    assert ids(["book.pdf"], (10, 10)) == {"wanted"}
    assert ids(["book.pdf"], (9, 10)) == {"previous", "wanted"}
    assert ids(["book.pdf"], (11, 11)) == {"following"}
    assert ids([], (10, 10)) == set()
    assert ids(["book.pdf"], (100, 103)) == set()
    assert ids(None, (10, 10)) == {"wanted", "other"}


def test_legacy_document_without_physical_mapping_cannot_prove_a_page_miss():
    from deeptutor.services.rag.pipelines.native.pipeline import (
        PageScopeUnavailable,
        search_error_result,
    )

    index = make_index()
    with pytest.raises(PageScopeUnavailable) as unavailable:
        retrievers.retrieve_scoped_nodes(index, "概率", ["wanted.pdf"], page_window=(1, 2))
    result = search_error_result("概率", unavailable.value)
    assert result["error_type"] == "page_scope_unavailable" and not result["sources"]
    assert retrievers.retrieve_scoped_nodes(index, "概率", ["wanted.pdf"])


def test_concurrent_top_k_and_queries_do_not_mutate_shared_retriever():
    index = make_index()
    jobs = [(q, k) for q in ["概率", "数学期望", "P(A|B)"] for k in [1, 2, 4]]
    expected = {
        (q, k): identity(retrievers.retrieve_scoped_nodes(index, q, ["wanted.pdf"], top_k=k))
        for q, k in jobs
    }
    storage.clear_index_cache()
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(
                lambda job: identity(
                    retrievers.retrieve_scoped_nodes(index, job[0], ["wanted.pdf"], top_k=job[1])
                ),
                jobs * 3,
            )
        )
    assert results == [expected[job] for job in jobs * 3]


def test_bm25_availability_change_does_not_reuse_vector_only_snapshot(monkeypatch):
    index = make_index()
    monkeypatch.setattr(retrievers, "_import_bm25_retriever", lambda: None)
    assert retrievers.retrieve_scoped_nodes(index, "概率", ["wanted.pdf"], top_k=2)
    monkeypatch.setattr(retrievers, "_import_bm25_retriever", lambda: LexicalBM25Retriever)
    result = retrievers.retrieve_scoped_nodes(index, "P(A|B)", ["wanted.pdf"], top_k=2)
    assert "3" in [hit.node.node_id for hit in result]


def test_storage_reload_invalidates_scope_at_same_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(Settings, "_embed_model", MockEmbedding(embed_dim=4))
    first = make_index(prefix="old-")
    first.storage_context.persist(persist_dir=str(tmp_path))
    old = storage.retrieve_nodes(tmp_path, "概率", document_keys=["wanted.pdf"], top_k=2)
    assert all(hit.node.node_id.startswith("old-") for hit in old)
    stamp = (tmp_path / "docstore.json").stat().st_mtime_ns
    replacement = make_index(prefix="new-")
    replacement.storage_context.persist(persist_dir=str(tmp_path))
    os.utime(tmp_path / "docstore.json", ns=(stamp + 1_000_000_000, stamp + 1_000_000_000))
    new = storage.retrieve_nodes(tmp_path, "概率", document_keys=["wanted.pdf"], top_k=2)
    assert new and all(hit.node.node_id.startswith("new-") for hit in new)


def test_lru_idle_expiry_and_storage_clear_release_snapshots(monkeypatch):
    now = [10.0]
    monkeypatch.setattr(scoped_cache.time, "monotonic", lambda: now[0])
    cache = scoped_cache.ScopedCorpusCache(maxsize=2, idle_seconds=10)
    monkeypatch.setattr(retrievers, "_SCOPED_CORPUS_CACHE", cache)
    owners = [object() for _ in range(3)]
    values = [object() for _ in range(3)]

    def get(i):
        return cache.get(owners[i], ("book",), None, lambda: values[i])

    assert get(0) is values[0] and get(1) is values[1]
    assert get(0) is values[0]  # refresh LRU
    assert get(2) is values[2]
    assert {entry.owner for entry in cache._entries.values()} == {owners[0], owners[2]}
    now[0] += 11
    storage.prune_index_cache()
    assert not cache._entries
    get(0)
    storage.clear_index_cache()
    assert not cache._entries


def test_same_cold_key_builds_once_while_other_keys_can_finish():
    cache = scoped_cache.ScopedCorpusCache()
    owner = object()
    entered, release = threading.Event(), threading.Event()
    builds = []

    def slow():
        builds.append(1)
        entered.set()
        assert release.wait(5)
        return object()

    with ThreadPoolExecutor(max_workers=4) as pool:
        first = pool.submit(cache.get, owner, ("a",), None, slow)
        assert entered.wait(5)
        second = pool.submit(cache.get, owner, ("a",), None, slow)
        other = pool.submit(cache.get, owner, ("b",), None, lambda: "other")
        try:
            assert other.result(timeout=5) == "other"
        finally:
            release.set()
        assert first.result(timeout=5) is second.result(timeout=5)
    assert len(builds) == 1


def test_clear_during_build_does_not_republish_old_snapshot():
    cache = scoped_cache.ScopedCorpusCache()
    owner = object()
    entered, release = threading.Event(), threading.Event()

    def slow():
        entered.set()
        assert release.wait(5)
        return "old"

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(cache.get, owner, ("a",), None, slow)
        assert entered.wait(5)
        try:
            cache.clear()
            assert cache.get(owner, ("a",), None, lambda: "new") == "new"
        finally:
            release.set()
        assert pending.result(timeout=5) == "old"
    assert cache.get(owner, ("a",), None, lambda: pytest.fail("unexpected rebuild")) == "new"


def test_failed_build_is_not_cached_and_can_retry():
    cache = scoped_cache.ScopedCorpusCache()
    owner = object()

    def fail():
        raise ValueError("incomplete corpus")

    with pytest.raises(ValueError, match="incomplete corpus"):
        cache.get(owner, (), None, fail)
    assert not cache._entries and not cache._pending
    assert cache.get(owner, (), None, lambda: None) is None
    assert cache.get(owner, (), None, lambda: pytest.fail("empty scope rebuilt")) is None
