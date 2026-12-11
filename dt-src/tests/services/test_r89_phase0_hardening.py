"""Phase 0 P0 Security, Multi-User Isolation & Path Hardening Regression Tests (RT-01, RT-26)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from deeptutor.api import main as api_main
from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.path_service import PathService


def test_openapi_has_zero_duplicate_operation_ids_and_single_admin_reset() -> None:
    """RT-01: No shadowed PUT /users/{username}/password and zero duplicate operationIds."""
    from fastapi import FastAPI
    from deeptutor.api.routers import auth as auth_router

    reset_routes = [
        r
        for r in auth_router.router.routes
        if getattr(r, "path", None) == "/users/{username}/password"
        and "PUT" in (getattr(r, "methods", None) or set())
    ]
    assert len(reset_routes) == 1, f"Expected 1 canonical reset route, got {len(reset_routes)}"
    assert reset_routes[0].endpoint.__name__ == "admin_reset_password"

    # Build a full OpenAPI schema including auth router and verify zero duplicate operationIds.
    probe = FastAPI()
    probe.include_router(auth_router.router, prefix="/api/auth")
    schema = probe.openapi()
    op_ids: list[str] = []
    for _path, methods in schema.get("paths", {}).items():
        for _method, spec in methods.items():
            if isinstance(spec, dict) and spec.get("operationId"):
                op_ids.append(spec["operationId"])
    assert len(op_ids) == len(set(op_ids)), f"Duplicate auth OpenAPI operationIds: {op_ids}"
    # Confirm no two routes in auth_router share the same (method, path) pair.
    pairs = [
        (m, getattr(r, "path", ""))
        for r in auth_router.router.routes
        for m in (getattr(r, "methods", None) or set())
    ]
    assert len(pairs) == len(set(pairs)), f"Duplicate (method, path) routes in auth_router: {pairs}"


def test_path_service_reading_dir_and_tenant_isolated_sync_store(tmp_path, monkeypatch) -> None:
    """RT-26 + live crash fix: PathService.get_reading_dir() & per-user DeterministicSyncStore."""
    ps_a = PathService(tmp_path / "users" / "alice")
    ps_b = PathService(tmp_path / "users" / "bob")

    assert ps_a.get_reading_dir() == (tmp_path / "users" / "alice" / "user" / "workspace" / "reading").resolve()
    assert ps_b.get_reading_dir() != ps_a.get_reading_dir()

    monkeypatch.setattr("deeptutor.services.deterministic_sync.get_path_service", lambda: ps_a)
    store_a = DeterministicSyncStore()
    store_a.upsert_captures([{"id": "cap-a", "kind": "quick_note", "title": "Alice Secret"}])

    monkeypatch.setattr("deeptutor.services.deterministic_sync.get_path_service", lambda: ps_b)
    store_b = DeterministicSyncStore()
    caps_b, _ = store_b.list_captures()
    assert caps_b == [], "Bob's default sync store must be physically isolated from Alice's"
    assert store_a.db_path != store_b.db_path
    assert store_a.blobs_dir != store_b.blobs_dir


def test_sync_engine_filters_captures_by_assigned_materials(tmp_path, monkeypatch) -> None:
    """RT-26: /api/sync/captures enforces assigned material allowlist."""
    sync_store = DeterministicSyncStore(
        db_path=tmp_path / "sync.sqlite3",
        blobs_dir=tmp_path / "blobs",
    )

    sync_store.upsert_captures(
        [
            {"id": "c-pub", "kind": "quick_note", "title": "General Note", "material_id": ""},
            {"id": "c-ok", "kind": "quick_note", "title": "Assigned Note", "material_id": "mat-ok"},
            {"id": "c-priv", "kind": "quick_note", "title": "Private Note", "material_id": "mat-private"},
        ]
    )

    monkeypatch.setattr("deeptutor.api.routers.sync_engine.DeterministicSyncStore", lambda: sync_store)
    monkeypatch.setattr("deeptutor.api.routers.sync_engine.assert_learning_surface", lambda _s: None)
    monkeypatch.setattr(
        "deeptutor.api.routers.sync_engine.assigned_reading_material_ids",
        lambda: {"mat-ok"},
    )

    client = TestClient(api_main.app)

    # GET /api/sync/captures returns ONLY general + assigned material captures.
    r_caps = client.get("/api/sync/captures")
    assert r_caps.status_code == 200
    cap_ids = {c["id"] for c in r_caps.json()["captures"]}
    assert cap_ids == {"c-pub", "c-ok"}
