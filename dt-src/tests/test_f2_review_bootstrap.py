"""Track C (F2-Review-1RTT) tests for GET /api/question-notebook/practice/workbench-bootstrap."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses.practice import ReviewWorkbenchBootstrapResponse
from deeptutor.api.routers.practice import core_routes, review_workbench_routes
from deeptutor.multi_user import paths as multi_paths
from deeptutor.services.cognition.schema import (
    ensure_cognition_schema,
    project_stem_atlas_to_cognition,
)
from deeptutor.services.path_service import PathService
from deeptutor.services.practice import review_workbench as rw
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.workspace import service as ws_service_mod
from deeptutor.services.workspace.context import workspace_context


def _setup_isolated_workspaces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_root = tmp_path / "data"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_root))
    PathService.reset_instance()
    monkeypatch.setattr(PathService, "_instance", None)
    monkeypatch.setattr(multi_paths, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(multi_paths, "ADMIN_WORKSPACE_ROOT", data_root)
    monkeypatch.setattr(multi_paths, "USERS_ROOT", data_root / "users")
    monkeypatch.setattr(multi_paths, "SYSTEM_ROOT", data_root / "system")
    monkeypatch.setattr(multi_paths, "_path_services", {})
    monkeypatch.setattr("deeptutor.services.session.sqlite_store._instances", {})
    fresh_svc = ws_service_mod.ContentWorkspaceService()
    monkeypatch.setattr(ws_service_mod, "_service", fresh_svc)
    monkeypatch.setattr(
        "deeptutor.services.workspace.get_content_workspace_service", lambda: fresh_svc
    )
    monkeypatch.setattr(
        "deeptutor.services.workspace.navigation.get_content_workspace_service",
        lambda: fresh_svc,
    )
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids", lambda: None
    )
    rw.invalidate_review_workbench_cache()
    return fresh_svc


async def _seed_sample_practice_data(db_path: Path, now: float) -> None:
    store = SQLiteSessionStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        ensure_cognition_schema(conn)
        project_stem_atlas_to_cognition(conn, kc_ids=("h_math.m1.k1",))
        conn.commit()

    await store.ensure_notebook_session("sess_hm", "High Math")
    await store.upsert_notebook_entries(
        "sess_hm",
        [
            {
                "question_id": "hm_q1",
                "question": "Solve $x^2 - 4 = 0$",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "x = ±2",
                "is_correct": False,
                "grade_band": "high_school",
                "subject_id": "h_math",
                "module_id": "h_math.m1",
                "knowledge_point_id": "h_math.m1.k1",
            }
        ],
    )
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT id FROM notebook_entries WHERE question_id = 'hm_q1'").fetchone()
        assert row is not None
        eid = int(row[0])
        conn.execute(
            """
            INSERT INTO practice_review_state
                (entry_id, due_at, first_wrong_at, interval_days, ease, review_count, lapses, is_mistake, stability, difficulty)
            VALUES (?, ?, ?, 1.0, 2.5, 1, 1, 1, 2.0, 5.0)
            ON CONFLICT(entry_id) DO UPDATE SET due_at = excluded.due_at, is_mistake = 1
            """,
            (eid, now - 60, now - 120),
        )
        conn.commit()


def _build_client() -> TestClient:
    app = FastAPI()
    app.include_router(core_routes.router, prefix="/api/question-notebook/practice")
    app.include_router(review_workbench_routes.router, prefix="/api/question-notebook/practice")
    return TestClient(app)


@pytest.mark.asyncio
async def test_workbench_bootstrap_aggregates_five_endpoints_and_matches_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_isolated_workspaces(tmp_path, monkeypatch)
    now = time.time()
    db_path = Path(SQLiteSessionStore().db_path)
    await _seed_sample_practice_data(db_path, now)

    client = _build_client()
    boot_resp = client.get(
        "/api/question-notebook/practice/workbench-bootstrap?timezone=UTC&staged_limit=12&all_workspaces=true"
    )
    assert boot_resp.status_code == 200, boot_resp.text
    boot = boot_resp.json()
    parsed = ReviewWorkbenchBootstrapResponse.model_validate(boot)
    assert parsed.degraded_widgets == []

    # Verify parity with the 5 standalone endpoints
    ov_resp = client.get(
        "/api/question-notebook/practice/subjects/overview?timezone=UTC&all_workspaces=true"
    )
    sum_resp = client.get(
        "/api/question-notebook/practice/summary?timezone=UTC&all_workspaces=true"
    )
    staged_resp = client.get("/api/question-notebook/practice/staged-cards?limit=12")
    queue_resp = client.get("/api/question-notebook/practice/today-queue?timezone=UTC")

    assert ov_resp.status_code == 200
    assert sum_resp.status_code == 200
    assert staged_resp.status_code == 200
    assert queue_resp.status_code == 200

    assert boot["subjects_overview"]["total_cards"] == ov_resp.json()["total_cards"]
    assert boot["subjects_overview"]["total_due"] == ov_resp.json()["total_due"]
    assert boot["practice_summary"]["total"] == sum_resp.json()["total"]
    assert boot["practice_summary"]["due"] == sum_resp.json()["due"]
    assert boot["staged_cards"]["pending_count"] == staged_resp.json()["pending_count"]
    assert boot["today_queue"]["total_due"] == queue_resp.json()["total_due"]
    assert boot["reminder_prefs"]["reminder_time"] == "20:00"


@pytest.mark.asyncio
async def test_workbench_bootstrap_supports_workspace_and_subject_scope_and_non_today_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = _setup_isolated_workspaces(tmp_path, monkeypatch)
    ws = svc.create_workspace("Physics Lab")
    ws_id = ws["workspace_id"]
    now = time.time()
    with workspace_context(ws_id):
        await _seed_sample_practice_data(Path(SQLiteSessionStore().db_path), now)

    client = _build_client()

    # Scoped to specific workspace + subject_id, include_today=false
    resp = client.get(
        f"/api/question-notebook/practice/workbench-bootstrap?timezone=UTC&workspace_id={ws_id}&subject_id=h_math&include_today=false"
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["practice_summary"]["total"] == 1
    assert payload["staged_cards"] is None
    assert payload["today_queue"] is None
    assert payload["reminder_prefs"] is None

    # Invalid workspace returns 404
    bad_ws = client.get(
        "/api/question-notebook/practice/workbench-bootstrap?timezone=UTC&workspace_id=nonexistent_ws_999"
    )
    assert bad_ws.status_code == 404

    # Invalid timezone returns 422
    bad_tz = client.get("/api/question-notebook/practice/workbench-bootstrap?timezone=Invalid/Zone")
    assert bad_tz.status_code == 422


@pytest.mark.asyncio
async def test_workbench_bootstrap_partial_resilience_and_no_event_loop_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_isolated_workspaces(tmp_path, monkeypatch)
    now = time.time()
    db_path = Path(SQLiteSessionStore().db_path)
    await _seed_sample_practice_data(db_path, now)

    # Inject transient failure in non-critical reminder_prefs & staged_cards
    def _boom_reminder(*_args, **_kwargs):
        raise RuntimeError("sqlite temporary lock on reminder_prefs")

    def _boom_staged(*_args, **_kwargs):
        raise RuntimeError("staged_cards unavailable")

    monkeypatch.setattr("deeptutor.services.practice.reminders.get_reminder_prefs", _boom_reminder)
    monkeypatch.setattr(
        "deeptutor.services.practice.closed_loop_engine.list_staged_cards",
        _boom_staged,
    )

    to_thread_funcs: list[str] = []
    orig_to_thread = asyncio.to_thread

    async def _spy_to_thread(func, /, *args, **kwargs):
        to_thread_funcs.append(getattr(func, "__name__", str(func)))
        return await orig_to_thread(func, *args, **kwargs)

    monkeypatch.setattr(review_workbench_routes.asyncio, "to_thread", _spy_to_thread)

    client = _build_client()
    resp = client.get("/api/question-notebook/practice/workbench-bootstrap?timezone=UTC")
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert set(payload["degraded_widgets"]) == {"staged_cards", "reminder_prefs"}
    assert payload["reminder_prefs"]["reminder_time"] == "20:00"
    assert payload["reminder_prefs"]["enabled"] is False
    assert payload["staged_cards"]["items"] == []
    assert payload["practice_summary"]["total"] == 1
    # Verify sync DB work was offloaded via asyncio.to_thread
    assert "get_subjects_overview" in to_thread_funcs
    assert "get_unified_today_queue" in to_thread_funcs


def test_workbench_bootstrap_openapi_browser_surface() -> None:
    app = FastAPI()
    app.include_router(review_workbench_routes.router, prefix="/api/question-notebook/practice")
    schema = app.openapi()
    op = schema["paths"]["/api/question-notebook/practice/workbench-bootstrap"]["get"]
    assert op.get("x-contract-surface") == "browser"
    assert op.get("operationId") == "get_practice_workbench_bootstrap"


@pytest.mark.asyncio
async def test_today_queue_reads_cards_while_legacy_staged_cards_await_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables

    _setup_isolated_workspaces(tmp_path, monkeypatch)
    db_path = Path(SQLiteSessionStore().db_path)
    await _seed_sample_practice_data(db_path, time.time())
    with sqlite3.connect(db_path) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute("ALTER TABLE practice_staged_cards DROP COLUMN source_kind")
    with _build_client() as client:
        queue = client.get("/api/question-notebook/practice/today-queue?timezone=UTC")
        assert queue.status_code == 200, queue.text
        assert queue.json()["breakdown"]["practice"] >= 1
        with sqlite3.connect(db_path) as conn:
            ensure_closed_loop_tables(conn)
            ensure_closed_loop_tables(conn)
            assert "source_kind" in {
                r[1] for r in conn.execute("PRAGMA table_info(practice_staged_cards)")
            }
        assert client.get("/api/question-notebook/practice/today-queue").status_code == 200


@pytest.mark.asyncio
async def test_today_queue_counts_legacy_transfers_before_and_after_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables
    from deeptutor.services.practice.learner_model import (
        compute_kc_mastery_states,
        get_unified_today_queue,
    )

    _setup_isolated_workspaces(tmp_path, monkeypatch)
    db_path = Path(SQLiteSessionStore().db_path)
    now = time.time()
    await _seed_sample_practice_data(db_path, now)
    with sqlite3.connect(db_path) as conn:
        ensure_closed_loop_tables(conn)
        conn.executescript("""
            ALTER TABLE practice_transfer_challenges DROP COLUMN question_mode;
            ALTER TABLE practice_transfer_challenges DROP COLUMN expected_answer;
            ALTER TABLE practice_transfer_challenges DROP COLUMN key_concepts_json;
            ALTER TABLE practice_transfer_challenges DROP COLUMN prompt_hint;
        """)
        conn.execute(
            """
            INSERT INTO practice_transfer_challenges
                (challenge_id,entry_id,question,options_json,correct_answer,verified,passed,created_at)
            SELECT 'legacy',id,'Transfer','[]','A',1,1,? FROM notebook_entries WHERE question_id='hm_q1'
            """,
            (now - 30,),
        )
    assert get_unified_today_queue(db_path, now=now)["breakdown"]["practice"] >= 1
    before = compute_kc_mastery_states(db_path, now=now)
    assert sum(item["verified_attempts"] for item in before.values()) == 1
    with sqlite3.connect(db_path) as conn:
        assert "question_mode" not in {
            r[1] for r in conn.execute("PRAGMA table_info(practice_transfer_challenges)")
        }
    with _build_client() as client:
        response = client.get("/api/question-notebook/practice/today-queue")
        assert response.status_code == 200, response.text
    with sqlite3.connect(db_path) as conn:
        ensure_closed_loop_tables(conn)
        ensure_closed_loop_tables(conn)
        assert conn.execute(
            "SELECT question_mode,expected_answer,key_concepts_json,prompt_hint "
            "FROM practice_transfer_challenges WHERE challenge_id='legacy'"
        ).fetchone() == ("choice", "", "[]", "")
    assert compute_kc_mastery_states(db_path, now=now) == before
