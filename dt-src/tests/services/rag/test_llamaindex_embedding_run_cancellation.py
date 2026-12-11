"""Actual durable indexing cancellation must not depend on UI delivery."""
from __future__ import annotations

import pytest

from tests.services.rag.test_llamaindex_embedding_batch_alignment import _adapter


def test_durable_cancel_before_start_sends_no_request(monkeypatch, tmp_path):
    from deeptutor.services.rag.chunk_types import TextNode
    from deeptutor.knowledge.indexing_run import IndexingCancelled, IndexingRun, load_run, request_cancel

    adapter, _, requests, _, _, _ = _adapter(monkeypatch, batch=2)
    kb = tmp_path / "kb"
    with pytest.raises(IndexingCancelled):
        with IndexingRun(kb, [], task_id="cancel-before"):
            assert request_cancel(kb, "cancel-before")
            adapter([TextNode(text="1")])
    assert requests == []
    assert load_run(kb)["state"] == "cancelled"


@pytest.mark.parametrize("items", [2, 7])
def test_durable_cancel_after_first_response_stops_without_node_assignment(
    monkeypatch, tmp_path, items
):
    from deeptutor.services.rag.chunk_types import TextNode
    from deeptutor.knowledge.indexing_run import IndexingCancelled, IndexingRun, load_run, request_cancel

    adapter, _, requests, _, bridge, _ = _adapter(monkeypatch, batch=2)
    kb = tmp_path / "kb"
    events = []

    def progress(done, total):
        events.append((done, total))
        if done == 1:
            assert request_cancel(kb, "cancel-after")
            # This exact RuntimeError subclass is swallowed by the client's
            # existing best-effort notification handler. The adapter must
            # independently notice the durable cancellation after the request.
            bridge.current_run().check()

    bridge.set_progress_callback(progress)
    nodes = [TextNode(text=str(i)) for i in range(items)]
    try:
        with pytest.raises(IndexingCancelled):
            with IndexingRun(kb, [], task_id="cancel-after"):
                adapter(nodes)
        assert len(requests) == 1
        assert all(node.embedding is None for node in nodes)
        assert bridge._indexing_progress.get() is None
        assert load_run(kb)["state"] == "cancelled"
        assert [done for done, _ in events] == [0, 1]
    finally:
        bridge.set_progress_callback(None)


def test_durable_cancel_is_checked_without_any_progress_callback(monkeypatch, tmp_path):
    from deeptutor.services.rag.chunk_types import TextNode
    from deeptutor.knowledge.indexing_run import IndexingCancelled, IndexingRun, request_cancel

    adapter, active, requests, _, _, _ = _adapter(monkeypatch, batch=2)
    kb = tmp_path / "kb"
    provider = active["client"].adapter.embed

    async def cancel_after_response(request):
        result = await provider(request)
        assert request_cancel(kb, "no-ui")
        return result

    active["client"].adapter.embed = cancel_after_response
    with pytest.raises(IndexingCancelled):
        with IndexingRun(kb, [], task_id="no-ui"):
            adapter([TextNode(text=str(i)) for i in range(7)])
    assert len(requests) == 1


def test_start_callback_indexing_cancelled_propagates(monkeypatch):
    from deeptutor.services.rag.chunk_types import TextNode
    from deeptutor.knowledge.indexing_run import IndexingCancelled

    adapter, _, requests, _, bridge, _ = _adapter(monkeypatch)

    def cancel(*args):
        raise IndexingCancelled("cancelled at start")

    bridge.set_progress_callback(cancel)
    try:
        with pytest.raises(IndexingCancelled, match="cancelled at start"):
            adapter([TextNode(text="1")])
        assert requests == []
        assert bridge._indexing_progress.get() is None
    finally:
        bridge.set_progress_callback(None)


def test_ordinary_ui_callback_exception_remains_nonfatal(monkeypatch):
    from deeptutor.services.rag.chunk_types import TextNode

    adapter, _, requests, _, bridge, _ = _adapter(monkeypatch, batch=2)

    def broken_ui(*args):
        raise RuntimeError("UI unavailable")

    bridge.set_progress_callback(broken_ui)
    try:
        result = adapter([TextNode(text=x) for x in ["1", "20", "3"]])
        assert [node.embedding for node in result] == [[1.0, 1.0], [20.0, 1.0], [3.0, 1.0]]
        assert len(requests) == 2
    finally:
        bridge.set_progress_callback(None)
