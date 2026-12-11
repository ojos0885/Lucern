"""Local padding optimization preserves inputs and caller-visible identity."""
from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from tests.services.rag.test_llamaindex_embedding_batch_alignment import _adapter


def test_direct_bulk_call_groups_stably_and_restores_duplicate_positions(monkeypatch):
    adapter, _, requests, _, _, _ = _adapter(monkeypatch, batch=2)
    texts = ["1", "20", "3", "40", "005", "006", "1"]
    original = list(texts)
    result = adapter.get_text_embedding_batch(texts)
    assert requests == [["005", "006"], ["20", "40"], ["1", "3"], ["1"]]
    assert result == [[float(x), 1.0] for x in original]
    assert texts == original


@pytest.mark.parametrize(
    ("endpoint", "grouped"),
    [
        ("http://127.0.0.1:8123/v1/embeddings", True),
        ("http://localhost:8123/v1/embeddings", True),
        ("http://[::1]:8123/v1/embeddings", True),
        ("https://example.test/v1/embeddings", False),
        ("http://192.168.1.10:8123/v1/embeddings", False),
        ("https://127.0.0.1.example.test/v1/embeddings", False),
    ],
)
def test_only_explicit_loopback_destinations_are_reordered(monkeypatch, endpoint, grouped):
    adapter, active, requests, _, _, client_module = _adapter(monkeypatch, batch=2)
    active["client"] = client_module.EmbeddingClient(
        replace(active["client"].config, effective_url=endpoint)
    )
    texts = ["1", "200", "3", "40"]
    assert adapter.get_text_embedding_batch(texts) == [[float(x), 1.0] for x in texts]
    assert requests == ([["200", "40"], ["1", "3"]] if grouped else [["1", "200"], ["3", "40"]])


def test_optional_llamaindex_cache_keeps_existing_request_behavior(monkeypatch):
    from deeptutor.services.rag.chunk_types import SimpleKVStore

    adapter, _, requests, _, _, _ = _adapter(monkeypatch, batch=2)
    cache = SimpleKVStore()
    cache.put("20", {"cached": [20.0, 1.0]}, collection="embeddings")
    adapter.embeddings_cache = cache
    texts = ["1", "20", "3", "40", "5"]
    assert adapter.get_text_embedding_batch(texts) == [[float(x), 1.0] for x in texts]
    assert requests == [["1"], ["3", "40"], ["5"]]
    requests.clear()
    assert adapter.get_text_embedding_batch(texts) == [[float(x), 1.0] for x in texts]
    assert requests == []


def test_preembedded_nodes_bypass_transform_and_keep_their_vector(monkeypatch):
    from deeptutor.services.rag.chunk_types import Document, TextNode
    from deeptutor.services.rag.pipelines.native import embedding_adapter, slab_index

    adapter, _, requests, _, _, _ = _adapter(monkeypatch, batch=2)
    monkeypatch.setattr(embedding_adapter, "current_embedding", lambda: adapter)
    existing = TextNode(text="already embedded", embedding=[77.0, 1.0])
    texts = ["1", "200", "3", "40", "5"]
    result = slab_index.documents_to_nodes(
        [existing] + [Document(text=x) for x in texts], show_progress=False
    )
    assert [node.get_content() for node in result[:-1]] == texts
    assert [node.embedding for node in result[:-1]] == [[float(x), 1.0] for x in texts]
    assert result[-1] is existing and existing.embedding == [77.0, 1.0]
    assert [x for batch in requests for x in batch] == ["200", "40", "1", "3", "5"]


def test_async_bulk_path_retains_existing_request_order(monkeypatch):
    adapter, _, requests, _, _, _ = _adapter(monkeypatch, batch=2)
    texts = ["1", "200", "3", "40"]
    result = asyncio.run(adapter.aget_text_embedding_batch(texts))
    assert result == [[float(x), 1.0] for x in texts]
    assert requests == [["1", "200"], ["3", "40"]]


def test_query_and_rate_limiter_behavior_are_preserved(monkeypatch):
    from deeptutor.services.embedding.adapters.base import EmbeddingResponse

    adapter, active, requests, _, _, _ = _adapter(monkeypatch, batch=2)
    calls = []

    async def provider(request):
        calls.append((list(request.texts), request.input_type))
        return EmbeddingResponse([[float(t), 1.0] for t in request.texts], request.model, 2, {})

    class Limiter:
        count = 0

        def acquire(self):
            self.count += 1

    active["client"].adapter.embed = provider
    limiter = Limiter()
    adapter.rate_limiter = limiter
    assert adapter.get_query_embedding("200") == [200.0, 1.0]
    assert calls == [(["200"], "search_query")]
    assert limiter.count == 1
    adapter.get_text_embedding_batch(["1", "200", "3", "40", "5"])
    assert limiter.count == 4  # One acquire for each unchanged-size request.
    assert all(role == "search_document" for _, role in calls[1:])
    assert requests == []
