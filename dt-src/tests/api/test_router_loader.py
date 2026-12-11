"""Deferred schemas preserve routing, dependency admission and OpenAPI."""

import json
import sys
from types import ModuleType

from fastapi import APIRouter, Depends, FastAPI, HTTPException, WebSocket
from fastapi.testclient import TestClient
import pytest

from deeptutor.api import router_loader as module


@pytest.fixture
def fixture_router(monkeypatch, tmp_path):
    fixture = ModuleType("_deferred_router_fixture")
    router = APIRouter()

    @router.get("/items/{item_id}", name="fixture_item")
    async def item(item_id: int, q: str = ""):
        return {"id": item_id, "q": q}

    @router.websocket("/socket")
    async def socket(ws: WebSocket):
        await ws.accept()
        await ws.send_json({"ok": True})
        await ws.close()

    fixture.router = router
    monkeypatch.setitem(sys.modules, fixture.__name__, fixture)
    reference = fixture.__name__ + ":router"
    patterns = [
        {"kind": "http", "path": "/items/{item_id}", "name": "fixture_item", "methods": ["GET"]},
        {"kind": "websocket", "path": "/socket", "name": "socket", "methods": []},
    ]
    path = tmp_path / "index.json"
    path.write_text(json.dumps({"fingerprint": "fixture", "routers": {reference: patterns}}))
    monkeypatch.setattr(module, "INDEX_PATH", path)
    monkeypatch.setattr(module, "source_fingerprint", lambda: "fixture")
    return reference, path


def test_lazy_routes_keep_validation_methods_redirects_url_generation_and_websockets(
    fixture_router,
):
    ref, _ = fixture_router
    app = FastAPI()
    loader = module.RouterLoader(app, lazy=True)
    loader.include(ref, prefix="/api", tags=["fixture"])
    deferred = app.routes[-1]
    assert deferred.loaded is None
    assert str(app.url_path_for("fixture_item", item_id=7)) == "/api/items/7"
    with TestClient(app) as client:
        assert client.get("/missing").status_code == 404
        assert deferred.loaded is None
        assert client.post("/api/items/7").status_code == 405
        assert client.head("/api/items/7").status_code == 405
        loaded = deferred.loaded
        assert client.get("/api/items/7?q=value").json() == {"id": 7, "q": "value"}
        assert client.get("/api/items/bad").status_code == 422
        assert client.get("/api/items/7/", follow_redirects=False).status_code == 307
        with client.websocket_connect("/api/socket") as ws:
            assert ws.receive_json() == {"ok": True}
        assert deferred.loaded is loaded


def test_eager_reference_inside_a_lazy_profile(fixture_router):
    reference, _ = fixture_router
    app = FastAPI()
    loader = module.RouterLoader(app, lazy=True, eager_references=(reference,))
    loader.include(reference, prefix="/api")
    assert reference in loader.records
    assert not any(isinstance(route, module.DeferredRouter) for route in app.routes)
    with TestClient(app) as client:
        assert client.get("/api/items/7").json() == {"id": 7, "q": ""}


def test_lazy_route_authentication_is_original_dependency(fixture_router):
    ref, _ = fixture_router
    app = FastAPI()

    async def deny():
        raise HTTPException(403, "fixture denied")

    loader = module.RouterLoader(app, lazy=True)
    loader.include(ref, prefix="/api", dependencies=[Depends(deny)])
    with TestClient(app) as client:
        assert client.get("/api/items/7").status_code == 403
    app.dependency_overrides[deny] = lambda: None
    with TestClient(app) as client:
        assert client.get("/api/items/7").status_code == 200


def test_lazy_and_eager_openapi_identical_and_stale_index_loads_eagerly(fixture_router):
    ref, path = fixture_router
    lazy, eager = FastAPI(), FastAPI()
    module.RouterLoader(lazy, lazy=True).include(ref, prefix="/api", tags=["fixture"])
    module.RouterLoader(eager).include(ref, prefix="/api", tags=["fixture"])
    assert lazy.openapi() == eager.openapi()
    assert not any(isinstance(r, module.DeferredRouter) for r in lazy.routes)
    path.write_text('{"fingerprint":"stale","routers":{}}')
    fallback = FastAPI()
    module.RouterLoader(fallback, lazy=True).include(ref, prefix="/api", tags=["fixture"])
    assert fallback.openapi() == eager.openapi()


def test_repository_index_matches_router_sources():
    index = json.loads(module.INDEX_PATH.read_text())
    assert index["fingerprint"] == module.source_fingerprint(), "Run scripts/build_router_index.py"
    from deeptutor.api.main import _router_loader

    for reference, router in _router_loader.records.items():
        if reference not in index["routers"]:
            continue
        expected = module.index_patterns(router)
        actual = index["routers"][reference]
        assert expected == actual, reference


def test_router_index_is_read_as_utf8_regardless_of_locale(tmp_path, monkeypatch):
    from pathlib import Path

    real = Path.read_text

    def read_text(self, encoding=None, errors=None, *args, **kwargs):
        return real(self, encoding=encoding or "cp1252", errors=errors, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    index_path = tmp_path / "router_index.json"
    index_path.write_text(
        json.dumps(
            {
                "fingerprint": "fixture",
                "routers": {
                    "fixture:router": [
                        {
                            "kind": "http",
                            "path": "/x",
                            "name": "\u00c1LGEBRA",
                            "methods": ["GET"],
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(module, "INDEX_PATH", index_path)
    monkeypatch.setattr(module, "source_fingerprint", lambda: "fixture")

    loader = module.RouterLoader(FastAPI(), lazy=True)
    assert "fixture:router" in loader.index
    assert loader.index["fixture:router"][0]["name"] == "\u00c1LGEBRA"


def test_lazy_routes_keep_excluded_subtrees_hidden_before_and_after_openapi(fixture_router):
    ref, _ = fixture_router
    app = FastAPI()
    loader = module.RouterLoader(app, lazy=True)
    loader.include(ref, prefix="/api", exclude_paths=("/api/items",))
    deferred = app.routes[-1]
    assert deferred.loaded is None
    with TestClient(app) as client:
        assert client.get("/api/items/1").status_code == 404
        assert deferred.loaded is None
        with client.websocket_connect("/api/socket") as ws:
            assert ws.receive_json() == {"ok": True}
        assert "/api/items/{item_id}" not in client.get("/openapi.json").json()["paths"]
        assert client.get("/api/items/1").status_code == 404


def test_composed_default_lifespans_defer_but_custom_or_event_lifespans_remain_eager():
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifecycle(_app):
        yield

    empty = APIRouter()
    empty.include_router(APIRouter())
    outer = APIRouter()
    outer.include_router(empty)
    assert module.deferrable_lifespan(outer)
    inner = APIRouter(lifespan=lifecycle)
    outer.include_router(inner)
    assert not module.deferrable_lifespan(outer)
    events = APIRouter(on_startup=[lambda: None])
    assert not module.deferrable_lifespan(events)


def test_nested_patterns_retain_prefixes_and_suppress_hidden_url_after_expansion(
    monkeypatch, tmp_path
):
    child, parent = APIRouter(), APIRouter()
    child.get("/allowed")(lambda: "okay")
    child.get("/hidden")(lambda: "inaccessible")
    parent.include_router(child, prefix="/nested")
    patterns = module.index_patterns(parent)
    assert [p["path"] for p in patterns] == ["/nested/allowed", "/nested/hidden"]
    ref = "_nested_lucern_fixture:router"
    fixture = ModuleType("_nested_lucern_fixture")
    fixture.router = parent
    monkeypatch.setitem(sys.modules, fixture.__name__, fixture)
    index = tmp_path / "index.json"
    index.write_text(json.dumps({"fingerprint": "test", "routers": {ref: patterns}}))
    monkeypatch.setattr(module, "INDEX_PATH", index)
    monkeypatch.setattr(module, "source_fingerprint", lambda: "test")
    app = FastAPI()
    loader = module.RouterLoader(app, lazy=True)
    loader.include(ref, prefix="/api", exclude_paths=("/api/nested/hidden",))
    with TestClient(app) as client:
        assert client.get("/api/nested/allowed").json() == "okay"
        assert client.get("/api/nested/hidden").status_code == 404
        assert "/api/nested/hidden" not in client.get("/openapi.json").json()["paths"]
        assert client.get("/api/nested/hidden").status_code == 404
