"""Configured batching must reach the provider without changing node order."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest


def _adapter(monkeypatch, *, batch=16, binding="vllm", outer=None, fail_at=None):
    from deeptutor.services.embedding import client as client_module
    from deeptutor.services.embedding.adapters.base import EmbeddingResponse
    from deeptutor.services.embedding.config import EmbeddingConfig
    from deeptutor.services.rag.pipelines.native import embedding_adapter as bridge

    requests, order = [], []

    class Provider:
        SUPPORTS_INPUT_TYPE = True

        def __init__(self, config):
            self.config = config

        async def embed(self, request):
            texts = list(request.texts)
            requests.append(texts)
            order.append(("provider", texts))
            assert request.input_type == "search_document"
            if fail_at is not None and len(requests) == fail_at:
                raise RuntimeError("provider interrupted")
            # Text markers expose reordering, loss or duplication in actual
            # EmbeddingClient batching, rather than in a replacement client.
            return EmbeddingResponse(
                embeddings=[[float(text), 1.0] for text in texts],
                model=request.model,
                dimensions=2,
                usage={},
            )

    monkeypatch.setattr(client_module, "_resolve_adapter_class", lambda _: Provider)
    config = EmbeddingConfig(
        model="fixture", api_key="", binding=binding, provider_mode="local",
        effective_url="http://127.0.0.1:8123/v1/embeddings", dim=2, batch_size=batch,
    )
    active = {"client": client_module.EmbeddingClient(config)}
    monkeypatch.setattr(bridge, "get_embedding_client", lambda config=None: active["client"])
    kwargs = {} if outer is None else {"embed_batch_size": outer}
    return bridge.CustomEmbedding(**kwargs), active, requests, order, bridge, client_module


@pytest.mark.parametrize(
    ("batch", "binding", "outer", "sizes"),
    [
        (16, "vllm", None, [16, 16, 3]),
        (10, "openai", None, [10, 10, 10, 5]),
        (64, "siliconflow", None, [32, 3]),
        (64, "aliyun", 128, [20, 15]),
        (16, "vllm", 8, [8, 8, 8, 8, 3]),
        (5, "openai", 10, [5, 5, 5, 5, 5, 5, 5]),
    ],
)
def test_actual_provider_requests_respect_config_caps_order_and_progress(
    monkeypatch, batch, binding, outer, sizes
):
    from deeptutor.services.rag.chunk_types import TextNode

    adapter, _, requests, order, bridge, _ = _adapter(
        monkeypatch, batch=batch, binding=binding, outer=outer
    )
    events = []

    def progress(done, total):
        events.append((done, total))
        order.append(("progress", done, total))

    bridge.set_progress_callback(progress)
    try:
        nodes = [TextNode(text=str(i)) for i in range(35)]
        result = adapter(nodes)
    finally:
        bridge.set_progress_callback(None)
    assert [len(request) for request in requests] == sizes
    # Loopback batches group the two-character inputs first, but output nodes
    # retain their original positions. Equal-length strings keep stable order.
    expected_request_order = [str(i) for i in range(10, 35)] + [str(i) for i in range(10)]
    assert [text for request in requests for text in request] == expected_request_order
    assert [node.embedding for node in result] == [[float(i), 1.0] for i in range(35)]
    assert order[0] == ("progress", 0, len(sizes))
    assert events == [(i, len(sizes)) for i in range(len(sizes) + 1)]


def test_changed_batch_config_refreshes_before_outer_loop(monkeypatch):
    from deeptutor.services.rag.chunk_types import TextNode

    adapter, active, requests, _, _, client_module = _adapter(monkeypatch)
    original = active["client"].config
    changed = replace(original, batch_size=8)
    assert adapter.matches_config(original)
    assert not adapter.matches_config(changed)
    active["client"] = client_module.EmbeddingClient(changed)
    adapter([TextNode(text=str(i)) for i in range(19)])
    assert [len(x) for x in requests] == [8, 8, 3]
    assert adapter.embed_batch_size == 8
    assert adapter.matches_config(changed)


def test_failure_does_not_submit_later_groups_or_leak_progress(monkeypatch):
    from deeptutor.services.rag.chunk_types import TextNode

    adapter, _, requests, _, bridge, _ = _adapter(monkeypatch, fail_at=2)
    events = []
    bridge.set_progress_callback(lambda n, total: events.append((n, total)))
    try:
        with pytest.raises(RuntimeError, match="provider interrupted"):
            nodes = [TextNode(text=str(i)) for i in range(35)]
            adapter(nodes)
        assert all(node.embedding is None for node in nodes)
        assert bridge._indexing_progress.get() is None
        assert [len(x) for x in requests] == [16, 16]
        assert events == [(0, 3), (1, 3)]
        events.clear()
        adapter([TextNode(text="1")])
        assert events == [(0, 1), (1, 1)]
    finally:
        bridge.set_progress_callback(None)


def test_cancel_at_start_sends_no_provider_request(monkeypatch):
    from deeptutor.services.rag.chunk_types import TextNode

    adapter, _, requests, _, bridge, _ = _adapter(monkeypatch)

    def cancelled(done, total):
        assert (done, total) == (0, 1)
        raise asyncio.CancelledError

    bridge.set_progress_callback(cancelled)
    try:
        with pytest.raises(asyncio.CancelledError):
            adapter([TextNode(text="1")])
        assert requests == []
        assert bridge._indexing_progress.get() is None
    finally:
        bridge.set_progress_callback(None)


def test_empty_input_does_not_report_or_request(monkeypatch):
    adapter, _, requests, _, bridge, _ = _adapter(monkeypatch)
    events = []
    bridge.set_progress_callback(lambda *args: events.append(args))
    try:
        assert adapter([]) == []
        assert requests == events == []
    finally:
        bridge.set_progress_callback(None)
