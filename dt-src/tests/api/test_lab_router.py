"""Zero-Mock integration tests for `/api/lab/*` router, SymPy concurrency, readonly-423 & LRU protection."""

from __future__ import annotations

import asyncio
from pathlib import Path
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from deeptutor.api.routers.lab import router as lab_router
from deeptutor.reading.bilinks import ensure_outline_bilink_tables
from deeptutor.services.lab.snapshots import create_lab_snapshot, get_lab_snapshot
from deeptutor.services.lab.verifier import _RATE_BUCKETS
from deeptutor.services.path_service import get_path_service
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry


@pytest.fixture()
def lab_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault"))
    monkeypatch.delenv("DEEPTUTOR_READONLY_SCHEMA_MODE", raising=False)
    SQLiteStoreRegistry.reset_all(runtime_home=True)
    _RATE_BUCKETS.clear()

    app = FastAPI()
    app.include_router(lab_router, prefix="/api/lab")

    @app.get("/health/live")
    async def health_live() -> dict[str, bool]:
        return {"ok": True}

    return app


def test_lab_snapshots_crud_readonly_423_and_backlink_protected_lru(
    lab_app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
):
    client = TestClient(lab_app)

    # 1. Create snapshot
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60"><path d="M0 30 L100 10" fill="none" stroke="currentColor" /></svg>'
    resp = client.post(
        "/api/lab/snapshots",
        json={
            "mode": "math",
            "title": "Derivative Slope",
            "origin": {"source": "reading_formula", "materialId": "mat-1", "locator": 12},
            "state_json": '{"view":{"x_min":-5,"x_max":5,"y_min":-5,"y_max":5}}',
            "summary_metrics": [{"label": "slope", "value": "2.0"}],
            "stdout_excerpt": "",
            "svg_preview": svg,
        },
    )
    assert resp.status_code == 200, resp.text
    created = resp.json()
    snap_id = created["snapshot_id"]
    assert snap_id.startswith("lab_")
    assert len(snap_id) == 30
    assert created["replay_url"] == f"/learning/lab?mode=math&snapshot={snap_id}"

    # 2. List omits large SVG/state_json, Get returns full payload
    listed = client.get("/api/lab/snapshots").json()
    assert listed["total"] == 1
    assert listed["items"][0]["snapshot_id"] == snap_id
    assert "svg_preview" not in listed["items"][0]

    fetched = client.get(f"/api/lab/snapshots/{snap_id}").json()
    assert fetched["schema_version"] == "lucern.lab_snapshot/v1"
    assert fetched["svg_preview"] == svg
    assert fetched["backlink_count"] == 0

    # 3. Reference-protected LRU: link snap_id in synergy_outline_bilinks, create 4 more with max_items=3
    db_path = Path(get_path_service().get_chat_history_db())
    with open_sqlite(db_path) as conn:
        ensure_outline_bilink_tables(conn)
        conn.execute(
            """
            INSERT INTO synergy_outline_bilinks (
              source_kind, source_id, source_title, heading_context,
              target_raw, target_norm, target_kind, target_locator, snippet, updated_at
            ) VALUES ('note', 'doc-1', 'Calculus Notes', 'Ch1', ?, ?, 'lab_snapshot', 0, '', ?)
            """,
            (f"lab:{snap_id}", f"lab:{snap_id}".casefold(), time.time()),
        )

    unlinked_ids = []
    for i in range(4):
        row = create_lab_snapshot(
            mode="math",
            title=f"Unlinked {i}",
            origin={"source": "direct"},
            state_json=f'{{"step":{i}}}',
            summary_metrics=[],
            max_items=3,
        )
        unlinked_ids.append(row["snapshot_id"])

    # Referenced snapshot MUST survive LRU eviction while oldest unlinked snapshots are evicted!
    protected = get_lab_snapshot(snap_id)
    assert protected["backlink_count"] == 1
    assert client.get(f"/api/lab/snapshots/{unlinked_ids[0]}").status_code == 404
    assert client.get(f"/api/lab/snapshots/{unlinked_ids[-1]}").status_code == 200

    # 4. DEEPTUTOR_READONLY_SCHEMA_MODE=1 -> POST/DELETE return 423 Locked, GET stays 200
    monkeypatch.setenv("DEEPTUTOR_READONLY_SCHEMA_MODE", "1")
    ro_post = client.post(
        "/api/lab/snapshots",
        json={
            "mode": "math",
            "title": "Blocked Write",
            "state_json": "{}",
        },
    )
    assert ro_post.status_code == 423
    ro_del = client.delete(f"/api/lab/snapshots/{snap_id}")
    assert ro_del.status_code == 423
    ro_get = client.get(f"/api/lab/snapshots/{snap_id}")
    assert ro_get.status_code == 200

    # 5. Restore RW and delete cleanly
    monkeypatch.delenv("DEEPTUTOR_READONLY_SCHEMA_MODE", raising=False)
    deleted = client.delete(f"/api/lab/snapshots/{snap_id}").json()
    assert deleted == {"deleted": True, "snapshot_id": snap_id}


def test_lab_verify_equation_steps_and_runtime_status(lab_app: FastAPI):
    client = TestClient(lab_app)

    eq_ok = client.post(
        "/api/lab/verify-equation",
        json={"expr_a": "sin(x)^2 + cos(x)^2", "expr_b": "1"},
    )
    assert eq_ok.status_code == 200, eq_ok.text
    assert eq_ok.json()["equivalent"] is True

    eq_bad = client.post(
        "/api/lab/verify-equation",
        json={"expr_a": "x^2 + 1", "expr_b": "x^2 + 2"},
    )
    assert eq_bad.status_code == 200
    assert eq_bad.json()["equivalent"] is False

    steps = client.post(
        "/api/lab/verify-steps",
        json={
            "steps_text": "2x + 4 = 10\n2x = 6\nx = 3",
            "expected_answer": "x = 3",
            "language": "en",
        },
    )
    assert steps.status_code == 200, steps.text
    body = steps.json()
    assert body["all_valid"] is True
    assert body["earliest_error_step"] is None
    assert body["error_category"] == "complete"
    assert [item["status"] for item in body["steps"]] == ["valid"] * 3

    status = client.get("/api/lab/runtime-status")
    assert status.status_code == 200
    st = status.json()
    assert st["pressure_level"] in {"NORMAL", "PRESSURE", "CRITICAL", "SUSPENDED"}
    assert isinstance(st["sympy_available"], bool)
    assert isinstance(st["local_pyodide_hint"], bool)


@pytest.mark.parametrize("count", [15, 16, 17, 24])
@pytest.mark.parametrize("layout", ["lines", "arrows", "mixed"])
def test_step_limit_never_certifies_a_prefix(lab_app, count, layout, monkeypatch):
    from deeptutor.services.lab import verifier

    lines = ["x=2"] * (count - 1) + ["x=3"]
    if layout == "mixed":
        text = "\n".join(lines[:3]) + "\n" + " ⇒ ".join(lines[3:])
    else:
        text = ("\n" if layout == "lines" else " -> ").join(lines)
    if count > 16:
        monkeypatch.setattr(verifier, "verify_derivation_steps", lambda *a, **k: pytest.fail("checked prefix"))
    response = TestClient(lab_app).post("/api/lab/verify-steps", json={"steps_text": text})
    if count > 16:
        assert response.status_code == 400
        assert "16" in response.json()["detail"] and "分段" in response.json()["detail"]
        return
    assert response.status_code == 200
    body = response.json()
    assert not body["all_valid"] and body["earliest_error_step"] == count
    assert [step["status"] for step in body["steps"]] == ["valid"] * (count - 1) + ["error"]
    assert body["steps"][-1]["text"] == "x=3"


@pytest.mark.parametrize("missing_engine", [False, True])
def test_lab_unverified_has_no_invented_error(lab_app, monkeypatch, missing_engine):
    import sys

    if missing_engine:
        monkeypatch.setitem(sys.modules, "sympy", None)
    text = "x+1=3\nx=2" if missing_engine else "先观察条件\n再尝试归纳"
    response = TestClient(lab_app).post("/api/lab/verify-steps", json={"steps_text": text})
    assert response.status_code == 200
    body = response.json()
    assert body["all_valid"] is False and body["earliest_error_step"] is None
    assert body["error_category"] == "unverified"
    assert body["verification_tier"] == "heuristic"
    assert [step["status"] for step in body["steps"]] == ["unverified", "unverified"]


@pytest.mark.asyncio
async def test_concurrent_sympy_does_not_block_health_live_event_loop(lab_app: FastAPI):
    """6 concurrent SymPy requests + concurrent /health/live checks must keep /health/live < 100ms."""
    transport = httpx.ASGITransport(app=lab_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        sympy_tasks = [
            ac.post(
                "/api/lab/verify-steps",
                json={
                    "steps_text": "(x + 1)^3 = x^3 + 3*x^2 + 3*x + 1\n(x + 1)^3 - x^3 = 3*x^2 + 3*x + 1",
                    "language": "en",
                },
            )
            for _ in range(6)
        ]

        health_latencies_ms: list[float] = []

        async def probe_health() -> None:
            for _ in range(6):
                t0 = time.perf_counter()
                r = await ac.get("/health/live")
                assert r.status_code == 200
                health_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                await asyncio.sleep(0.005)

        responses = await asyncio.gather(*sympy_tasks, probe_health())
        for res in responses[:6]:
            assert res.status_code == 200
        assert max(health_latencies_ms) < 100.0, f"Event loop blocked: {health_latencies_ms}"
