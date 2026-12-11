from __future__ import annotations

import io
import json
from pathlib import Path
import zipfile

import pytest

pytest.importorskip("fastapi")
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import visualizers as visualizers_router
from deeptutor.visualizers.registry import VisualizerRegistry
from deeptutor.visualizers.store import VisualizerStore


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    registry = VisualizerRegistry(
        store=VisualizerStore(
            root=tmp_path / "visualizers",
            state_file=tmp_path / "visualizers.json",
        )
    )
    monkeypatch.setattr(
        visualizers_router,
        "get_visualizer_registry",
        lambda: registry,
    )
    app = FastAPI()
    app.include_router(visualizers_router.router, prefix="/api/visualizers")
    return TestClient(app)


def test_native_visualizer_catalog_and_retired_management(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    items = client.get("/api/visualizers/list").json()["visualizers"]
    assert len(items) == 10 and all(item["enabled"] for item in items)
    assert client.post("/api/visualizers/bundled/geogebra/install").status_code == 404
