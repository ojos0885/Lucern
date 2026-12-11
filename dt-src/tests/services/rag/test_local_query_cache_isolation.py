"""Legacy query KV entries must not bypass negotiated local query instructions."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from deeptutor.services.rag.chunk_types import SimpleKVStore
from deeptutor.services.rag.pipelines.native import embedding_adapter as module


def make_embedding(monkeypatch, **overrides):
    config = dict(binding="openai", model="qwen3-embedding-0.6b", batch_size=16,
                  effective_url="http://127.0.0.1:8123/v1/embeddings", api_version=None)
    config.update(overrides)

    class Client:
        def __init__(self):
            self.config = SimpleNamespace(**config)
            self.calls = []
            self.started = self.release = None

        async def embed(self, texts, progress_callback=None, *, input_type=None):
            self.calls.append((list(texts), input_type))
            if self.started is not None:
                self.started.set()
                await self.release.wait()
            return [[1.0, 0.0] for _ in texts]

    client = Client()
    monkeypatch.setattr(module, "get_embedding_client", lambda config=None: client)
    cache = SimpleKVStore()
    cache.put("same text", {"old-query-or-document": [0.0, 1.0]}, collection="embeddings")
    return module.CustomEmbedding(embeddings_cache=cache), client, cache


def test_local_sync_queries_bypass_legacy_cache_without_rewriting_it(monkeypatch):
    embedding, client, cache = make_embedding(monkeypatch)
    before = cache.to_dict()
    assert embedding.get_query_embedding("same text") == [1.0, 0.0]
    assert embedding.get_query_embedding("same text") == [1.0, 0.0]
    assert client.calls == [(["same text"], "search_query")] * 2
    assert embedding.embeddings_cache is cache
    assert cache.to_dict() == before
    assert embedding.get_text_embedding("same text") == [0.0, 1.0]
    assert embedding.get_text_embedding_batch(["same text"]) == [[0.0, 1.0]]
    assert len(client.calls) == 2


@pytest.mark.asyncio
async def test_local_async_query_does_not_mutate_concurrent_document_cache(monkeypatch):
    embedding, client, cache = make_embedding(monkeypatch)
    before = cache.to_dict()
    client.started, client.release = asyncio.Event(), asyncio.Event()
    query = asyncio.create_task(embedding.aget_query_embedding("same text"))
    try:
        await asyncio.wait_for(client.started.wait(), 2)
        assert embedding.embeddings_cache is cache
        assert await embedding.aget_text_embedding("same text") == [0.0, 1.0]
        assert cache.to_dict() == before
    finally:
        client.release.set()
    assert await query == [1.0, 0.0]
    assert client.calls == [(["same text"], "search_query")]
    assert cache.to_dict() == before


@pytest.mark.parametrize("overrides", [
    {"effective_url": "https://example.test/v1/embeddings"},
    {"effective_url": "http://127.0.0.1:8123/other"},
    {"model": "other-model"},
    {"binding": "custom_openai_sdk"},
    {"api_version": "2024-02-01"},
])
def test_other_provider_query_cache_retains_existing_behavior(monkeypatch, overrides):
    embedding, client, cache = make_embedding(monkeypatch, **overrides)
    assert embedding.get_query_embedding("same text") == [0.0, 1.0]
    assert client.calls == []
    assert embedding.embeddings_cache is cache


@pytest.mark.asyncio
async def test_remote_async_query_retains_legacy_cache(monkeypatch):
    embedding, client, _ = make_embedding(monkeypatch, effective_url="https://example.test/v1/embeddings")
    assert await embedding.aget_query_embedding("same text") == [0.0, 1.0]
    assert client.calls == []


def test_local_alternate_validation_port_is_also_isolated(monkeypatch):
    embedding, client, _ = make_embedding(monkeypatch, effective_url="http://127.0.0.1:8124/v1/embeddings")
    assert embedding.get_query_embedding("same text") == [1.0, 0.0]
    assert client.calls == [(["same text"], "search_query")]
