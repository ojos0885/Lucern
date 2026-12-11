"""Integration tests for Phase 1 Stage 1.2 mounted routes, CBM schemas, and Reading KC bridge."""

from __future__ import annotations

from pathlib import Path
import sqlite3
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.learning.models import (
    KnowledgePoint,
    LearningModule,
    LearningProgress,
    TopicMetadata,
)
from deeptutor.services.path_service import PathService
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _setup_isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from deeptutor.multi_user import paths as multi_paths
    from deeptutor.services.workspace import service as ws_service_mod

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
    fresh_svc = ws_service_mod.ContentWorkspaceService()
    monkeypatch.setattr(ws_service_mod, "_service", fresh_svc)
    monkeypatch.setattr("deeptutor.services.workspace.get_content_workspace_service", lambda: fresh_svc)

    db_path = data_root / "sessions.sqlite3"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    sqlite_store = SQLiteSessionStore(db_path=db_path)
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: sqlite_store)
    monkeypatch.setattr(
        "deeptutor.services.session.sqlite_store.get_sqlite_session_store", lambda: sqlite_store
    )
    from deeptutor.api.routers.practice import closed_loop_routes

    monkeypatch.setattr(closed_loop_routes, "get_sqlite_session_store", lambda: sqlite_store)
    return db_path


def _seed_jchem_path(path_id: str = "path_jchem_stage12") -> None:
    from deeptutor.learning.storage import LearningStore

    store = LearningStore()
    prog = LearningProgress(
        book_id=path_id,
        name="初中化学 · Stage 1.2 测试",
        atlas_subject_id="j_chem",
        modules=[
            LearningModule(
                id="u05",
                name="第五单元 化学反应的定量关系",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="j_chem.u05.t01.s1",
                        name="质量守恒定律的实验探究",
                        type="concept",
                        module_id="u05",
                        atlas_kc_id="j_chem.u05.t01.s1",
                        subject_id="j_chem",
                        tier="A",
                    )
                ],
            )
        ],
    )
    store.save(prog)
    store.put_topic(
        TopicMetadata(path_id=path_id, goal="掌握质量守恒定律"),
        [],
    )


def test_step_scaffold_pacing_and_outline_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import mastery_path
    from deeptutor.learning.storage import LearningStore

    db_path = _setup_isolated_env(tmp_path, monkeypatch)
    _seed_jchem_path("path_jchem_stage12")
    monkeypatch.setattr(mastery_path, "_cancel_active_learning_turn", AsyncMock(return_value=None))

    app = FastAPI()
    app.include_router(mastery_path.router, prefix="/api/mastery-paths")
    client = TestClient(app)

    # 1. Subject outline (j_chem v2)
    outline_res = client.get(
        "/api/mastery-paths/stem-atlas/subjects/j_chem/outline",
        params={"path_id": "path_jchem_stage12"},
    )
    assert outline_res.status_code == 200, outline_res.text
    outline = outline_res.json()
    assert outline["subject_id"] == "j_chem"
    assert outline["total_units"] == 10
    assert outline["total_sub_kcs"] == 272
    assert len(outline["units"]) == 10

    # 2. Weekly pacing plan + preferences update
    plan_res = client.get("/api/mastery-paths/topics/path_jchem_stage12/weekly-plan")
    assert plan_res.status_code == 200, plan_res.text
    plan = plan_res.json()
    assert plan["path_id"] == "path_jchem_stage12"
    assert plan["subject_id"] == "j_chem"
    assert len(plan["days"]) >= 2

    put_res = client.put(
        "/api/mastery-paths/topics/path_jchem_stage12/pacing-preferences",
        json={
            "study_goal": "exam_sprint",
            "weekly_minutes_budget": 240,
            "study_days_per_week": 6,
            "active_unfolded_tiers": ["A", "B"],
        },
    )
    assert put_res.status_code == 200, put_res.text
    updated_plan = put_res.json()
    assert updated_plan["study_goal"] == "exam_sprint"
    assert updated_plan["weekly_minutes_budget"] == 240
    assert updated_plan["study_days_per_week"] == 6
    assert updated_plan["active_unfolded_tiers"] == ["A", "B"]

    # 3. Start L1 StepScaffold session
    start_l1 = client.post(
        "/api/mastery-paths/topics/path_jchem_stage12/step-scaffold/start",
        json={
            "atlas_kc_id": "j_chem.u05.t01.s1",
            "mode": "L1",
            "seed": 1,
            "language": "zh",
        },
    )
    assert start_l1.status_code == 200, start_l1.text
    l1_data = start_l1.json()
    l1_sid = l1_data["session_id"]
    first_step = l1_data["steps"][0]
    assert l1_data["mode"] == "L1"
    assert first_step["worked_answer"] is None

    # Simulate cold restart by clearing the in-memory session index before GET/hint/submit
    with mastery_path._STEP_SCAFFOLD_SESSION_INDEX_LOCK:
        mastery_path._STEP_SCAFFOLD_SESSION_INDEX.clear()

    get_l1 = client.get(f"/api/mastery-paths/step-scaffold/{l1_sid}")
    assert get_l1.status_code == 200, get_l1.text
    assert get_l1.json()["session_id"] == l1_sid

    # Request Hint 1 on L1
    hint_res = client.post(
        f"/api/mastery-paths/step-scaffold/{l1_sid}/hint",
        json={"session_id": l1_sid, "step_id": first_step["step_id"], "level": 1, "language": "zh"},
    )
    assert hint_res.status_code == 200, hint_res.text
    hint_data = hint_res.json()
    assert hint_data["hint_level_used"] == 1
    assert hint_data["mastery_blocked"] is True

    # Submit step after hint -> must not advance mastery or increment verified_attempts
    sub_l1 = client.post(
        f"/api/mastery-paths/step-scaffold/{l1_sid}/submit",
        json={
            "session_id": l1_sid,
            "step_id": first_step["step_id"],
            "answer": "wrong_answer",
            "language": "zh",
        },
    )
    assert sub_l1.status_code == 200, sub_l1.text
    assert sub_l1.json()["verified_attempts_incremented"] is False
    assert sub_l1.json()["mastery_updated"] is False

    # 4. Start L2 Independent Transfer session -> hint must return 403, submit requires CBM
    start_l2 = client.post(
        "/api/mastery-paths/topics/path_jchem_stage12/step-scaffold/start",
        json={
            "atlas_kc_id": "j_chem.u05.t01.s1",
            "mode": "L2",
            "seed": 2,
            "language": "zh",
        },
    )
    assert start_l2.status_code == 200, start_l2.text
    l2_data = start_l2.json()
    l2_sid = l2_data["session_id"]
    l2_step = l2_data["steps"][0]
    assert l2_data["cbm_required"] is True
    assert l2_data["can_use_hints"] is False

    l2_hint = client.post(
        f"/api/mastery-paths/step-scaffold/{l2_sid}/hint",
        json={"session_id": l2_sid, "step_id": l2_step["step_id"], "level": 1, "language": "zh"},
    )
    assert l2_hint.status_code == 403

    l2_missing_cbm = client.post(
        f"/api/mastery-paths/step-scaffold/{l2_sid}/submit",
        json={"session_id": l2_sid, "step_id": l2_step["step_id"], "answer": "test", "language": "zh"},
    )
    assert l2_missing_cbm.status_code == 422

    l2_submit = client.post(
        f"/api/mastery-paths/step-scaffold/{l2_sid}/submit",
        json={
            "session_id": l2_sid,
            "step_id": l2_step["step_id"],
            "answer": "test",
            "confidence": "certain",
            "language": "zh",
        },
    )
    assert l2_submit.status_code == 200, l2_submit.text
    assert l2_submit.json()["confidence"] == "certain"

    # Verify CBM evidence logged in cognitive_evidence_log and session persisted
    prog = LearningStore().load("path_jchem_stage12")
    assert prog is not None
    assert l2_sid in prog.step_scaffold_sessions
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT confidence, source_ref_id FROM cognitive_evidence_log WHERE confidence = 'certain'"
        ).fetchall()
    assert len(rows) >= 1


def test_placement_and_chapter_checkpoint_cbm_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import mastery_path
    from deeptutor.api.routers.practice import closed_loop_routes
    from deeptutor.services.practice.chapter_checkpoint import ensure_chapter_checkpoint_tables

    db_path = _setup_isolated_env(tmp_path, monkeypatch)
    _seed_jchem_path("path_jchem_cbm")
    monkeypatch.setattr(mastery_path, "_cancel_active_learning_turn", AsyncMock(return_value=None))

    app = FastAPI()
    app.include_router(mastery_path.router, prefix="/api/mastery-paths")
    app.include_router(closed_loop_routes.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    # 1. Placement start + answer with CBM confidence (must NOT 422)
    p_start = client.post(
        "/api/mastery-paths/stem-atlas/placement/start",
        json={"path_id": "path_jchem_cbm", "subject_id": "j_chem", "language": "zh"},
    )
    assert p_start.status_code == 200, p_start.text
    p_data = p_start.json()
    token = p_data["session_token"]
    item = p_data["current_item"]
    assert item is not None

    p_ans = client.post(
        "/api/mastery-paths/stem-atlas/placement/answer",
        json={
            "session_token": token,
            "item_id": item["item_id"],
            "answer": "wrong_option_value",
            "skipped": False,
            "confidence": "certain",
            "language": "zh",
        },
    )
    assert p_ans.status_code == 200, p_ans.text

    with sqlite3.connect(db_path) as conn:
        plc_rows = conn.execute(
            "SELECT confidence FROM cognitive_evidence_log WHERE source_ref_id = ? AND confidence != ''",
            (token,),
        ).fetchall()
    assert len(plc_rows) == 1
    assert plc_rows[0][0] == "certain"

    # 2. Chapter checkpoint submit with per-item confidences
    with sqlite3.connect(db_path) as conn:
        ensure_chapter_checkpoint_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_chapter_checkpoints(
                checkpoint_id, path_id, module_id, module_name, questions_json,
                time_limit_sec, started_at, verifiable, mode
            ) VALUES (?, ?, ?, ?, ?, 300, 1700000000.0, 1, 'boss')
            """,
            (
                "ckpt_stage12_test",
                "path_jchem_cbm",
                "u05",
                "第五单元",
                '[{"item_id":"q1","kc_id":"j_chem.u05.t01.s1","kc_name":"质量守恒定律","question":"1+1=?","options":{"A":"2","B":"3"},"expected_answer":"A","question_type":"single_choice","is_unseen_transfer":false,"explanation":"基础"}]',
            ),
        )
        conn.commit()

    ckpt_res = client.post(
        "/api/question-notebook/practice/chapter-checkpoint/ckpt_stage12_test/submit",
        json={
            "answers": {"q1": "B"},
            "confidences": {"q1": "certain"},
            "elapsed_sec": 25,
            "language": "zh",
        },
    )
    assert ckpt_res.status_code == 200, ckpt_res.text
    assert ckpt_res.json()["passed"] is False

    with sqlite3.connect(db_path) as conn:
        boss_rows = conn.execute(
            "SELECT is_correct, confidence FROM cognitive_evidence_log WHERE source_ref_id = 'ckpt_stage12_test'"
        ).fetchall()
    assert boss_rows == [(0, "certain")]


def test_reading_textbook_kc_links_zero_fsrs_pollution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import reading as reading_router
    from deeptutor.learning.storage import LearningStore
    from deeptutor.reading.store import ReadingStore

    db_path = _setup_isolated_env(tmp_path, monkeypatch)
    _seed_jchem_path("path_jchem_bridge")

    rstore = ReadingStore(tmp_path / "reading")
    md_file = tmp_path / "chem_u05.md"
    md_file.write_text("# 第五单元 质量守恒定律\n\n化学反应前后各物质的质量总和相等。", encoding="utf-8")
    manifest = rstore.ingest(md_file)
    mat_id = manifest.material_id

    monkeypatch.setattr(reading_router, "_store", lambda: rstore)
    monkeypatch.setattr(reading_router, "assert_learning_material", lambda _: None)
    monkeypatch.setattr(reading_router, "assert_learning_material_mutation", lambda _: None)

    app = FastAPI()
    app.include_router(reading_router.router, prefix="/api/reading")
    client = TestClient(app)

    # Empty initially
    empty_res = client.get(f"/api/reading/materials/{mat_id}/kc-links")
    assert empty_res.status_code == 200, empty_res.text
    assert empty_res.json() == {"links": []}

    # Create textbook KC link
    create_res = client.post(
        f"/api/reading/materials/{mat_id}/kc-links",
        json={
            "material_id": mat_id,
            "subject_id": "j_chem",
            "unit_id": "u05",
            "atlas_kc_id": "j_chem.u05.t01.s1",
            "locator_from": 1,
            "locator_to": 1,
            "label": "质量守恒定律 p.1",
            "path_id": "path_jchem_bridge",
        },
    )
    assert create_res.status_code == 200, create_res.text
    created = create_res.json()
    assert created["fsrs_polluted"] is False
    assert created["material_id"] == mat_id
    assert created["atlas_kc_id"] == "j_chem.u05.t01.s1"
    assert created["kc_name_zh"]
    link_id = created["link_id"]

    # List returns persisted link
    list_res = client.get(f"/api/reading/materials/{mat_id}/kc-links")
    assert list_res.status_code == 200
    assert len(list_res.json()["links"]) == 1
    assert list_res.json()["links"][0]["link_id"] == link_id

    # Mirrored on LearningProgress without polluting FSRS / practice_review_state
    prog = LearningStore().load("path_jchem_bridge")
    assert prog is not None
    assert len(prog.textbook_kc_links) == 1
    assert prog.repetition_states == {}
    assert prog.review_queue == []
    with sqlite3.connect(db_path) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM practice_review_state").fetchone()[0]
        assert cnt == 0

    # Delete link
    del_res = client.delete(f"/api/reading/materials/{mat_id}/kc-links/{link_id}")
    assert del_res.status_code == 200, del_res.text
    assert del_res.json() == {"deleted": True}

    assert client.get(f"/api/reading/materials/{mat_id}/kc-links").json() == {"links": []}
    assert client.delete(f"/api/reading/materials/{mat_id}/kc-links/{link_id}").status_code == 404
