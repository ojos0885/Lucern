"""API contract & integration tests for `/api/mastery-paths/atlas-packs/*` and skeleton bridge fallback."""

from __future__ import annotations

import json
from pathlib import Path
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import mastery_packs
from deeptutor.api.routers.learning import mastery_enrichment_routes
from deeptutor.learning.atlas.bridge_resolver import get_cross_subject_skeleton
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.atlas.pack_manager import AtlasPackManager

_ATLAS_SRC = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"


def _make_app() -> FastAPI:
    app = FastAPI()
    app.include_router(mastery_packs.router, prefix="/api/mastery-paths/atlas-packs")
    app.include_router(mastery_enrichment_routes.router, prefix="/api/mastery-paths")
    return app


def test_atlas_packs_api_catalog_errors_and_uninstall_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_atlas = tmp_path / "atlas"
    empty_atlas.mkdir(parents=True)
    for fname in ("atlas_catalog.json", "cross_subject_skeleton.json"):
        (empty_atlas / fname).write_bytes((_ATLAS_SRC / fname).read_bytes())

    reg = AtlasRegistry(v2_root=empty_atlas)
    mgr = AtlasPackManager(
        packs_root=tmp_path / "user" / "atlas_packs",
        app_version="1.2.5",
        registry_getter=lambda: reg,
        offline_only=True,
        builtin_atlas_dir=empty_atlas,
    )
    monkeypatch.setattr(mastery_packs, "get_atlas_pack_manager", lambda: mgr)

    client = TestClient(_make_app())

    # 1. GET /catalog returns 10 bundled subjects with 0 installed on stripped runtime
    resp = client.get("/api/mastery-paths/atlas-packs/catalog")
    assert resp.status_code == 200
    body = resp.json()
    assert body["schema_version"] == "lucern.atlas_catalog.v1"
    assert body["total_count"] == 10
    assert body["installed_count"] == 0
    assert len(body["packs"]) == 10
    ucalc = next(p for p in body["packs"] if p["subject_id"] == "u_calc")
    assert ucalc["installed"] is False
    assert ucalc["size_bytes"] > 0
    assert ucalc["kc_count"] >= 400
    assert ucalc["edition_count"] >= 3
    assert ucalc["r2_url"].startswith("https://packs.lucern.cc/packs/")
    assert all(p["r2_url"].startswith("https://packs.lucern.cc/packs/") for p in body["packs"])
    assert all(".r2.dev" not in p["r2_url"] for p in body["packs"])

    # 2. Invalid subject_id -> 404 on install & uninstall
    assert client.post("/api/mastery-paths/atlas-packs/not-a-subject!/install").status_code == 404
    assert client.post("/api/mastery-paths/atlas-packs/unknown_subj/install").status_code == 404
    assert client.delete("/api/mastery-paths/atlas-packs/not-a-subject!").status_code == 404

    # 3. Unknown task_id -> 404 on poll & cancel
    assert client.get("/api/mastery-paths/atlas-packs/tasks/missing-task-id").status_code == 404
    assert client.post("/api/mastery-paths/atlas-packs/tasks/missing-task-id/cancel").status_code == 404

    # 4. DELETE uninstalled subject succeeds cleanly as no-op with progress preserved
    del_resp = client.delete("/api/mastery-paths/atlas-packs/u_calc")
    assert del_resp.status_code == 200
    assert del_resp.json()["uninstalled"] is False
    assert del_resp.json()["learning_progress_preserved"] is True

    # 5. Version incompatibility -> 409 Conflict
    old_mgr = AtlasPackManager(
        packs_root=tmp_path / "user" / "atlas_packs_old",
        app_version="0.9.0",
        registry_getter=lambda: reg,
        offline_only=True,
        builtin_atlas_dir=empty_atlas,
    )
    monkeypatch.setattr(mastery_packs, "get_atlas_pack_manager", lambda: old_mgr)
    assert client.post("/api/mastery-paths/atlas-packs/u_calc/install").status_code == 409


def test_bridge_enrichment_endpoint_degrades_to_skeleton_without_404(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When `bridges_177` enrichment row is absent and target pack is uninstalled,
    `/api/mastery-paths/enrichment/bridge/{src}/{dst}` degrades to built-in skeleton (HTTP 200, NEVER 404)."""
    empty_atlas = tmp_path / "atlas"
    empty_atlas.mkdir(parents=True)
    for fname in ("atlas_catalog.json", "cross_subject_skeleton.json"):
        (empty_atlas / fname).write_bytes((_ATLAS_SRC / fname).read_bytes())

    zero_reg = AtlasRegistry(v2_root=empty_atlas)
    monkeypatch.setattr(mastery_enrichment_routes, "get_atlas_registry", lambda: zero_reg)
    monkeypatch.setattr(
        "deeptutor.learning.atlas.offline_tutor_store.get_bridge_micro_lesson",
        lambda _edge_id: None,
    )

    sk = get_cross_subject_skeleton()
    edge = next(e for e in sk["edges"] if e["source_subject"] == "u_calc" and e["target_subject"] == "h_math")
    target_kc = edge["target_kc_ids"][0]

    client = TestClient(_make_app())
    resp = client.get(
        f"/api/mastery-paths/enrichment/bridge/{edge['source_kc_id']}/{target_kc}"
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["target_subject_id"] == "h_math"
    assert payload["target_pack_installed"] is False
    assert payload["target_pack_size_bytes"] > 0
    assert payload["download_hint_zh"]


def test_atlas_packs_default_urls_point_to_packs_lucern_cc() -> None:
    import importlib.util

    from deeptutor.learning.atlas import pack_manager

    assert pack_manager.DEFAULT_R2_BASE_URL == "https://packs.lucern.cc"

    bundled = json.loads((_ATLAS_SRC / "atlas_catalog.json").read_text(encoding="utf-8"))
    assert bundled["r2_base_url"] == "https://packs.lucern.cc"
    assert len(bundled["packs"]) == 10
    assert all(p["r2_url"].startswith("https://packs.lucern.cc/packs/") for p in bundled["packs"])
    assert all(".r2.dev" not in p["r2_url"] for p in bundled["packs"])

    script_path = _ATLAS_SRC.parents[2] / "scripts" / "build_atlas_packs.py"
    spec = importlib.util.spec_from_file_location("build_atlas_packs_check", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.DEFAULT_R2_BASE_URL == "https://packs.lucern.cc"


def test_desktop_catalog_rejects_stale_cdn_and_cache_but_respects_configured_mirrors(
    tmp_path,
    monkeypatch,
) -> None:
    from copy import deepcopy

    from deeptutor.learning.atlas import pack_manager as pm

    current = pm._load_bundled_catalog()
    assert current["github_base_url"] == pm.DEFAULT_GITHUB_BASE_URL
    previous = {**current, "version": "1.0.0", "packs": [{"subject_id": "old"}]}
    manager = pm.AtlasPackManager(packs_root=tmp_path)
    calls = []

    def serve_stale(*, cached_etag=None):
        calls.append(cached_etag)
        return previous, "stale-etag", "r2"

    old = {"fetched_at": time.time(), "etag": "old", "catalog": previous}
    monkeypatch.setattr(manager, "_read_catalog_cache", lambda: old)
    monkeypatch.setattr(manager, "_fetch_remote_catalog", serve_stale)
    assert manager.get_raw_catalog() == (current, "bundled")
    assert calls == [None]
    # A stale CDN must never replace an even newer compatible local cache.
    newer = {**current, "version": "2.0.0"}
    old["catalog"] = newer
    assert manager.get_raw_catalog(force_refresh=True) == (newer, "stale_cache")
    assert calls[-1] == "old"
    old["catalog"] = deepcopy(current)
    old["catalog"]["packs"][0]["sha256"] = "0" * 64
    assert manager.get_raw_catalog() == (current, "bundled")
    private = pm.AtlasPackManager(packs_root=tmp_path, r2_base_url="http://localhost:8044")
    monkeypatch.setattr(private, "_fetch_remote_catalog", serve_stale)
    assert private.get_raw_catalog(force_refresh=True) == (previous, "r2")


def test_bundled_course_selection_does_not_wait_for_network(tmp_path, monkeypatch):
    import threading

    from deeptutor.learning.atlas import pack_manager as pm

    current = pm._load_bundled_catalog()
    calls = []
    started, release = threading.Event(), threading.Event()

    def slow_catalog(*, cached_etag=None):
        calls.append(cached_etag)
        started.set()
        assert release.wait(timeout=3)
        return current, "current", "r2"

    mgr = pm.AtlasPackManager(packs_root=tmp_path)
    monkeypatch.setattr(mgr, "_fetch_remote_catalog", slow_catalog)
    try:
        assert mgr._catalog_for_course(force_refresh=False) == (current, "bundled")
        assert started.wait(timeout=2)
        assert mgr.get_catalog_entry("h_chem")["version"] == current["version"]
        assert mgr._catalog_for_course(force_refresh=False) == (current, "bundled")
        assert calls == [None]
    finally:
        release.set()
    # Explicit refresh remains synchronous and serialized with the first check.
    assert mgr.get_raw_catalog(force_refresh=True) == (current, "r2")
    assert calls == [None, "current"]
    assert mgr._catalog_for_course(force_refresh=False) == (current, "cache")
    offline = pm.AtlasPackManager(packs_root=tmp_path / "offline", offline_only=True)
    monkeypatch.setattr(
        offline, "_check_catalog_in_background", lambda: pytest.fail("offline refresh")
    )
    assert offline._catalog_for_course(force_refresh=False) == (current, "bundled")
