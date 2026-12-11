import asyncio
from contextvars import ContextVar
from threading import Event

import pytest

from deeptutor.services.rag.service import RAGService


@pytest.mark.asyncio
async def test_pipeline_import_wait_does_not_block_event_loop_or_lose_scope(monkeypatch, tmp_path):
    started, release = Event(), Event()
    scope = ContextVar('rag_request_scope')
    scope.set('bound-user-and-embedding')

    class Pipeline:
        async def search(self, query, kb_name, **kwargs):
            assert scope.get() == 'bound-user-and-embedding'
            return {'content': 'verified evidence', 'sources': []}

    service = RAGService(kb_base_dir=str(tmp_path), provider='llamaindex')

    def load(provider):
        assert scope.get() == 'bound-user-and-embedding'
        started.set()
        assert release.wait(3), 'pipeline import blocked the event loop'
        return Pipeline()

    monkeypatch.setattr(service, '_get_pipeline', load)
    request = asyncio.create_task(RAGService.search.__wrapped__(service, 'query', 'book', rewrite=False))
    try:
        assert await asyncio.to_thread(started.wait, 3)
        release.set()
        assert (await request)['content'] == 'verified evidence'
    finally:
        release.set()
