import asyncio
from types import SimpleNamespace
from threading import Event

import httpx
import pytest
from fastapi import FastAPI

from deeptutor.api.routers.capabilities import router
from deeptutor.modules import catalog
from deeptutor.runtime.registry import capability_registry


@pytest.mark.asyncio
async def test_discovery_does_not_block_other_requests_and_selection_is_request_scoped(monkeypatch):
    started, release = Event(), Event()
    selected, reads, observed = {}, [], []
    monkeypatch.setattr(catalog, 'source_checkout', lambda: True)

    def selection():
        reads.append(True)
        return dict(selected)

    def manifests():
        started.set()
        assert release.wait(3)
        observed.append((catalog.module_enabled('solve'), catalog.module_enabled('solve')))
        return []

    monkeypatch.setattr(catalog, 'selection', selection)
    monkeypatch.setattr(capability_registry, 'get_capability_registry', lambda: SimpleNamespace(get_manifests=manifests))
    app = FastAPI()
    app.include_router(router, prefix='/capabilities')

    @app.get('/ping')
    async def ping():
        assert started.is_set()
        release.set()
        return {'ok': True}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        discovery = asyncio.create_task(client.get('/capabilities/registered'))
        try:
            assert await asyncio.to_thread(started.wait, 3)
            assert (await client.get('/ping')).json() == {'ok': True}
            assert (await discovery).status_code == 200
        finally:
            release.set()
        selected['solve'] = False
        assert (await client.get('/capabilities/registered')).status_code == 200
    assert observed == [(True, True), (False, False)]
    assert len(reads) == 2
