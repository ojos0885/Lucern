"""Tests for deduplicating duplicate reading workspaces in /api/dashboard/learning-index."""

from __future__ import annotations

from types import SimpleNamespace

from deeptutor.api.routers import reading
from deeptutor.api.routers.dashboard import _dedupe_navigation_reading_workspaces, router
from tests.services.workspace.test_data_scope import account as account  # noqa: F401
from tests.services.workspace.test_http_scope import scoped_client as scoped_client  # noqa: F401


def test_learning_index_deduplicates_identical_reading_workspaces_and_keeps_separate_courses(
    account, scoped_client, monkeypatch
) -> None:
    scoped_client.app.include_router(router, prefix="/api/dashboard")
    uploaded = scoped_client.post(
        "/api/reading/materials",
        params={"dt_workspace": ""},
        files={"file": ("probability.txt", b"Probability and mathematical statistics.", "text/plain")},
    )
    assert uploaded.status_code == 200, uploaded.text
    material_id = uploaded.json()["material_id"]

    # Simulate 4 duplicate reading workspaces created by repeated quick-open drops
    # alongside a deliberately separate named course sharing the same textbook.
    titles = [
        "概率论与数理统计(浙大四版).pdf",
        "概率论与数理统计(浙大四版)",
        "概率论与数理统计(浙大四版).PDF",
        "  概率论与数理统计(浙大四版).pdf  ",
    ]
    created_ids: list[str] = []
    for title in titles:
        res = scoped_client.post(
            "/api/reading/workspaces",
            params={"dt_workspace": ""},
            json={"title": title, "material_ids": [material_id]},
        )
        assert res.status_code == 201, res.text
        created_ids.append(res.json()["workspace"]["workspace_id"])

    separate = scoped_client.post(
        "/api/reading/workspaces",
        params={"dt_workspace": ""},
        json={"title": "Separate course", "material_ids": [material_id]},
    )
    assert separate.status_code == 201, separate.text
    separate_id = separate.json()["workspace"]["workspace_id"]

    # Reading positions are per-material, so every workspace sharing material_id
    # receives the exact same last_studied_at.
    monkeypatch.setattr(
        reading,
        "_store",
        lambda: SimpleNamespace(
            saved_position=lambda mid, content_id=None: SimpleNamespace(updated_at=1796053000.0)
            if mid == material_id
            else None
        ),
    )

    payload = scoped_client.get("/api/dashboard/learning-index", params={"dt_workspace": ""}).json()
    assert payload["failed"] == []
    reading_rows = payload["sources"]["reading"]
    assert len(reading_rows) == 2

    returned_ids = {row["workspace_id"] for row in reading_rows}
    assert separate_id in returned_ids
    assert len(returned_ids & set(created_ids)) == 1
    assert all(row["last_studied_at"] == 1796053000.0 for row in reading_rows)


def test_dedupe_navigation_reading_workspaces_winner_priority_and_isolation() -> None:
    def row(
        workspace_id: str,
        title: str,
        material_ids: list[str],
        *,
        last_studied_at: float = 100.0,
        active_material_id: str | None = None,
        updated_at: float = 50.0,
        content_workspace_id: str = "",
    ) -> dict:
        return {
            "workspace_id": workspace_id,
            "title": title,
            "last_studied_at": last_studied_at,
            "active_material_id": active_material_id,
            "updated_at": updated_at,
            "content_workspace_id": content_workspace_id,
            "tabs": [
                {
                    "material": {
                        "material_id": mid,
                        "content_id": f"content_{mid}",
                        "status": "ready",
                    }
                }
                for mid in material_ids
            ],
        }

    # 1. Higher last_studied_at wins, then active_material_id in tabs, then updated_at, then tab count, then workspace_id
    rows = [
        row("rw_older", "Calculus.pdf", ["m1"], last_studied_at=100.0, updated_at=999.0),
        row("rw_studied", "Calculus", ["m1"], last_studied_at=200.0, active_material_id=None, updated_at=10.0),
        row("rw_active", "Calculus.PDF", ["m1"], last_studied_at=200.0, active_material_id="m1", updated_at=5.0),
    ]
    assert [r["workspace_id"] for r in _dedupe_navigation_reading_workspaces(rows)] == ["rw_active"]

    # 2. When last_studied_at and active-in-tabs tie, higher updated_at wins; then deterministic workspace_id
    tied_rows = [
        row("rw_b", "Linear Algebra.pdf", ["m2"], last_studied_at=200.0, active_material_id="m2", updated_at=50.0),
        row("rw_a", "Linear Algebra", ["m2"], last_studied_at=200.0, active_material_id="m2", updated_at=50.0),
    ]
    assert [r["workspace_id"] for r in _dedupe_navigation_reading_workspaces(tied_rows)] == ["rw_a"]

    # 3. Empty-tab workspaces and cross-workspace rows are never collapsed together
    preserved = [
        row("rw_empty_1", "Empty", []),
        row("rw_empty_2", "Empty", []),
        row("rw_scope_default", "Book.pdf", ["m3"], content_workspace_id=""),
        row("rw_scope_other", "Book.pdf", ["m3"], content_workspace_id="ws_other"),
    ]
    assert [r["workspace_id"] for r in _dedupe_navigation_reading_workspaces(preserved)] == [
        "rw_empty_1",
        "rw_empty_2",
        "rw_scope_default",
        "rw_scope_other",
    ]
