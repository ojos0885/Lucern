"""Comprehensive tests for KnowledgeMap V2, Schedule V2, Outcomes metadata, Cheatsheet pinned notes, and BTW CoreMemoryCard."""

from __future__ import annotations

import ast
from datetime import date
import json
from pathlib import Path
import sqlite3
import time
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses.btw import BtwRequest, BtwResponse
from deeptutor.api.contracts.responses.mastery import (
    KnowledgeMapResponse,
    WeeklyPacingPlanResponse,
)
from deeptutor.api.routers import btw as btw_router
from deeptutor.api.routers import mastery_path as mastery_router
from deeptutor.api.routers import reading_outcomes as outcomes_router
from deeptutor.api.routers.practice import closed_loop_routes
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearnerMasteryOverride,
    LearnerProfile,
    LearningModule,
    LearningProgress,
    RepetitionState,
)
from deeptutor.learning.pacing import get_weekly_pacing_plan_for_path
from deeptutor.learning.storage import LearningStore
from deeptutor.reading import ReadingStore
from deeptutor.reading.outcomes import OutcomeStore
from deeptutor.services.practice.closed_loop_engine import rubric_and_staging
from deeptutor.services.practice.closed_loop_engine.rubric_and_staging import generate_exam_cheatsheet
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session import btw_service
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_knowledge_map_5_states_sugiyama_fire_and_custom_pdf(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lstore = LearningStore(tmp_path / "learning")
    now = 1_800_000_000.0

    # Setup SQLite with 1 active FIRe implicit credit event for u_calc.u01.t01.s1
    practice_db = tmp_path / "practice.sqlite3"
    SQLiteSessionStore(practice_db)
    with sqlite3.connect(str(practice_db)) as conn:
        initialize_practice(conn)
        conn.execute(
            """
            INSERT INTO notebook_entries (
                origin_type, origin_ref, question_id, question,
                mastery_path_id, knowledge_point_id, is_correct, suppress_fsrs,
                created_at, updated_at
            ) VALUES ('quiz', 'ref_src', 'qs', 'src', 'km_ucalc', 'u_calc.u01.t02.s1', 1, 0, ?, ?)
            """,
            (now - 86400.0, now - 86400.0),
        )
        src_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """
            INSERT INTO notebook_entries (
                origin_type, origin_ref, question_id, question,
                mastery_path_id, knowledge_point_id, is_correct, suppress_fsrs,
                created_at, updated_at
            ) VALUES ('quiz', 'ref_tgt', 'qt', 'tgt', 'km_ucalc', 'u_calc.u01.t01.s1', 1, 0, ?, ?)
            """,
            (now - 86400.0, now - 86400.0),
        )
        tgt_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """
            INSERT INTO practice_implicit_credit_events (
                source_entry_id, target_entry_id, prereq_kp_id, gamma,
                prev_due_at, new_due_at, credited_at, revoked_at
            ) VALUES (?, ?, 'u_calc.u01.t01.s1', 0.4, ?, ?, ?, NULL)
            """,
            (src_id, tgt_id, now, now + 86400.0, now - 3600.0),
        )
        conn.commit()

    progress = LearningProgress(
        book_id="km_ucalc",
        atlas_subject_id="u_calc",
        name="高等数学知识图谱",
        delayed_recall_verified_kps=["u_calc.u01.t01.s1"],
        familiar_progress={"u_calc.u01.t01.s2": 0.75},
        learner_mastery_overrides={
            "u_calc.u01.t01.s2": LearnerMasteryOverride(
                knowledge_point_id="u_calc.u01.t01.s2",
                note="已听白板",
                created_at=now,
            )
        },
        repetition_states={
            "u_calc.u01.t02.s1": RepetitionState(
                next_review_at=now - 100.0,
                stability=4.0,
                difficulty=5.0,
                review_count=2,
                lapse_count=1,
            )
        },
        review_decay_warnings={"u_calc.u01.t02.s1": 1},
    )
    lstore.save(progress)

    # Mock live_kc_states with mastered_decaying + practicing
    fake_live_kc = {
        "u_calc.u01.t01.s1": {"epistemic_tier": "mastered_fresh", "verified_attempts": 3, "p_mastery": 0.92},
        "u_calc.u01.t02.s1": {"epistemic_tier": "mastered_decaying", "decaying": True, "verified_attempts": 2, "p_mastery": 0.65},
        "u_calc.u01.t02.s2": {"epistemic_tier": "learning", "total_attempts": 1, "p_mastery": 0.45},
    }
    monkeypatch.setattr(mastery_router, "_load_live_kc_states", lambda _: fake_live_kc)
    monkeypatch.setattr(mastery_router, "LearningStore", lambda: lstore)
    sess_store = SQLiteSessionStore(practice_db)
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: sess_store)
    monkeypatch.setattr("deeptutor.services.session.get_session_store", lambda: sess_store)

    # 1. Verify _resolve_outline_mastery_tier keeps MasteryTier compatibility (mastered_decaying -> verified_mastered)
    assert mastery_router._resolve_outline_mastery_tier("u_calc.u01.t02.s1", progress, fake_live_kc) == "verified_mastered"

    # 2. Verify KnowledgeMap endpoint separates decaying, verified, familiar, practicing, unseen
    app = FastAPI()
    app.include_router(mastery_router.router, prefix="/api/mastery-paths")
    client = TestClient(app)

    resp = client.get("/api/mastery-paths/topics/km_ucalc/knowledge-map")
    assert resp.status_code == 200
    dto = KnowledgeMapResponse.model_validate(resp.json())
    assert dto.source_kind == "stem_atlas_v2"
    assert dto.subject_id == "u_calc"

    by_id = {sk.sub_kc_id: sk for u in dto.units for t in u.topics for sk in t.sub_kcs}
    assert by_id["u_calc.u01.t01.s1"].raw_state == "verified"
    assert by_id["u_calc.u01.t01.s1"].ui_state == "verified"
    assert by_id["u_calc.u01.t01.s1"].fire_implicitly_refreshed is True

    assert by_id["u_calc.u01.t01.s2"].raw_state == "familiar"
    assert by_id["u_calc.u01.t01.s2"].ui_state == "learning"
    assert by_id["u_calc.u01.t01.s2"].familiar_progress == pytest.approx(0.75)

    assert by_id["u_calc.u01.t02.s1"].raw_state == "decaying"
    assert by_id["u_calc.u01.t02.s1"].ui_state == "review_due"
    assert by_id["u_calc.u01.t02.s1"].priority_consolidate is True

    assert by_id["u_calc.u01.t02.s2"].raw_state == "practicing"
    assert by_id["u_calc.u01.t02.s2"].ui_state == "learning"

    # overall_mastery_pct counts verified ONLY (1 out of len(by_id)), never inflated by familiar
    expected_pct = int(round((1 / len(by_id)) * 100))
    assert dto.overall_mastery_pct == expected_pct
    assert dto.current_focus is not None
    assert dto.current_focus.sub_kc_id == "u_calc.u01.t02.s1"

    # Sugiyama layers & 121/121 core_literacy_goals_zh across Atlas v2
    assert any(u.layer >= 1 for u in dto.units)
    assert len(dto.star_map_edges) >= 1
    reg = get_atlas_registry()
    total_v2_units = 0
    for sid in ("j_math", "h_math", "u_calc", "u_linalg", "u_prob", "j_phys", "h_phys", "j_chem", "h_chem", "h_bio"):
        plan = reg.get_v2_plan(sid)
        assert plan is not None
        for u in plan.units:
            total_v2_units += 1
            assert len(u.core_literacy_goals_zh) >= 1
    assert total_v2_units == 121

    # 3. Custom PDF path synthesis
    pdf_prog = LearningProgress(
        book_id="pdf_km_1",
        atlas_subject_id="",
        name="自传线性代数教材",
        modules=[
            LearningModule(
                id="ch1",
                name="第 1 章 行列式",
                order=1,
                objective="掌握二阶三阶行列式展开。",
                knowledge_points=[
                    KnowledgePoint(id="kp_det_1", name="余子式展开", type=KnowledgeType.PROCEDURE, module_id="ch1")
                ],
            ),
            LearningModule(
                id="ch2",
                name="第 2 章 矩阵",
                order=2,
                objective="掌握矩阵乘法与逆矩阵。",
                knowledge_points=[
                    KnowledgePoint(id="kp_mat_1", name="初等行变换求逆", type=KnowledgeType.PROCEDURE, module_id="ch2")
                ],
            ),
        ],
    )
    lstore.save(pdf_prog)
    pdf_resp = client.get("/api/mastery-paths/topics/pdf_km_1/knowledge-map")
    assert pdf_resp.status_code == 200
    pdf_dto = KnowledgeMapResponse.model_validate(pdf_resp.json())
    assert pdf_dto.source_kind == "custom_pdf_path"
    assert pdf_dto.subject_id == "general"
    assert len(pdf_dto.units) == 2
    assert pdf_dto.units[1].layer == 1
    assert pdf_dto.star_map_edges[0].from_unit_id == "ch1"
    assert pdf_dto.star_map_edges[0].to_unit_id == "ch2"


def test_schedule_v2_recompute_and_daily_toggle_zero_pollution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lstore = LearningStore(tmp_path / "learning")
    now = 1_800_000_000.0
    practice_db = tmp_path / "practice.sqlite3"
    SQLiteSessionStore(practice_db)
    with sqlite3.connect(str(practice_db)) as conn:
        initialize_practice(conn)
        conn.execute(
            """
            INSERT INTO notebook_entries (
                origin_type, origin_ref, question_id, question,
                mastery_path_id, knowledge_point_id, is_correct, suppress_fsrs,
                created_at, updated_at
            ) VALUES ('quiz', 'r1', 'q1', 'q', 'sched_p1', 'j_math.u01.t01.s1', 1, 0, ?, ?)
            """,
            (now - 3600.0, now - 3600.0),
        )
        eid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        for i in range(3):
            conn.execute(
                """
                INSERT INTO practice_implicit_credit_events (
                    source_entry_id, target_entry_id, prereq_kp_id, gamma,
                    prev_due_at, new_due_at, credited_at, revoked_at
                ) VALUES (?, ?, ?, 0.4, ?, ?, ?, NULL)
                """,
                (eid, eid, f"j_math.u01.t01.s{i + 1}", now, now + 86400.0, now - 1800.0),
            )
        conn.commit()

    prog = LearningProgress(
        book_id="sched_p1",
        atlas_subject_id="j_math",
        learner_profile=LearnerProfile(
            study_goal="self_study",
            weekly_minutes_budget=200,
            study_days_per_week=5,
            target_exam_date="2026-12-25",
        ),
    )
    lstore.save(prog)

    plan_dict = get_weekly_pacing_plan_for_path(
        "sched_p1",
        learning_store=lstore,
        practice_db_path=practice_db,
        today=date(2026, 12, 5),
        now=now,
    )
    dto = WeeklyPacingPlanResponse.model_validate(plan_dict)
    assert dto.today_iso == "2026-12-05"
    assert dto.kpi_summary.fire_saved_reviews_7d == 3
    assert dto.kpi_summary.exam_countdown_days == 20
    assert len(dto.gantt_stages) >= 1
    assert len(dto.five_phase_milestones) == 5
    assert dto.days[0].iso_date == "2026-12-05"
    assert dto.days[0].weekday_slot == "weekend"
    assert dto.days[0].is_today is True
    assert dto.days[0].why_scheduled_zh
    assert dto.days[0].why_scheduled_en
    assert len(dto.days[0].tasks) >= 1

    monkeypatch.setattr(mastery_router, "LearningStore", lambda: lstore)
    sess_store = SQLiteSessionStore(practice_db)
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: sess_store)
    monkeypatch.setattr("deeptutor.services.session.get_session_store", lambda: sess_store)
    app = FastAPI()
    app.include_router(mastery_router.router, prefix="/api/mastery-paths")
    client = TestClient(app)

    first_task = dto.days[0].tasks[0]
    tog = client.post(
        f"/api/mastery-paths/topics/sched_p1/daily-tasks/{first_task.task_id}/toggle",
        json={"iso_date": dto.days[0].iso_date},
    )
    assert tog.status_code == 200
    assert tog.json()["completed"] is True
    assert tog.json()["mutates_fsrs"] is False
    assert tog.json()["mutates_verified_mastered"] is False

    # A recomputation for the same study day must use the same clock as
    # the plan and toggle above, including when this test runs after the exam.
    from functools import partial

    from deeptutor.learning import pacing

    monkeypatch.setattr(
        pacing,
        "recompute_pacing_plan_for_path",
        partial(
            pacing.recompute_pacing_plan_for_path, today=date.fromisoformat(dto.today_iso), now=now
        ),
    )
    recomp = client.post(
        "/api/mastery-paths/topics/sched_p1/pacing/recompute",
        json={"study_goal": "exam_sprint", "days_inactive_override": 4},
    )
    assert recomp.status_code == 200
    r_dto = WeeklyPacingPlanResponse.model_validate(recomp.json())
    assert r_dto.today_iso == dto.today_iso
    assert r_dto.study_goal == "exam_sprint"
    assert r_dto.burnout_rescheduled is True
    assert r_dto.kpi_summary.today_done_count == 1


@pytest.mark.asyncio
async def test_outcomes_metadata_filter_cheatsheet_pinned_notes_and_btw_core_card(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 0. Verify zero services/practice -> reading import coupling inside generate_exam_cheatsheet
    rubric_src = Path(rubric_and_staging.__file__).read_text(encoding="utf-8")
    tree = ast.parse(rubric_src)
    fn_nodes = [
        n
        for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "generate_exam_cheatsheet"
    ]
    assert len(fn_nodes) == 1
    for node in ast.walk(fn_nodes[0]):
        if isinstance(node, ast.Import):
            for a in node.names:
                assert not a.name.startswith("deeptutor.reading")
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("deeptutor.reading")

    # Verify surfaces.json promoted GET & POST /api/reading/outcomes to browser
    surfaces = json.loads(
        (Path(mastery_router.__file__).resolve().parents[1] / "contracts" / "surfaces.json").read_text(encoding="utf-8")
    )
    assert "GET /api/reading/outcomes" in surfaces["browser"]
    assert "POST /api/reading/outcomes" in surfaces["browser"]
    assert "GET /api/reading/outcomes" not in surfaces["internal"]
    assert "POST /api/reading/outcomes" not in surfaces["internal"]
    assert len(surfaces["browser"]) <= 650

    reading = ReadingStore(tmp_path / "reading")
    ostore = OutcomeStore(reading)
    monkeypatch.setattr(outcomes_router, "_store", lambda: ostore)
    monkeypatch.setattr(outcomes_router, "assert_learning_material", lambda mid: None)

    app = FastAPI()
    app.include_router(outcomes_router.router, prefix="/api/reading")
    app.include_router(closed_loop_routes.router, prefix="/api/question-notebook/practice")
    app.include_router(btw_router.router, prefix="/api/chat")
    client = TestClient(app)

    # Save two distinct notes with different metadata (must not collide!)
    r1 = client.post(
        "/api/reading/outcomes",
        json={
            "kind": "note",
            "title": "极限定理重点",
            "body": "$\\lim_{x\\to 0}\\frac{\\sin x}{x}=1$",
            "confirmed": True,
            "metadata": {"path_id": "p_calc", "kp_id": "u_calc.u01.t01.s1", "frame_id": "f1"},
        },
    )
    r2 = client.post(
        "/api/reading/outcomes",
        json={
            "kind": "note",
            "title": "导数重点",
            "body": "$(\\sin x)' = \\cos x$",
            "confirmed": True,
            "metadata": {"path_id": "p_other", "kp_id": "u_calc.u02.t01.s1", "frame_id": "f2"},
        },
    )
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["id"] != r2.json()["id"]

    filtered = client.get("/api/reading/outcomes?path_id=p_calc&include_body=true")
    assert filtered.status_code == 200
    items = filtered.json()
    assert len(items) == 1
    assert items[0]["body"] == "$\\lim_{x\\to 0}\\frac{\\sin x}{x}=1$"
    assert items[0]["metadata"]["kp_id"] == "u_calc.u01.t01.s1"

    # Cheatsheet prepends pinned notes via router -> generate_exam_cheatsheet
    practice_db = tmp_path / "practice.sqlite3"
    SQLiteSessionStore(practice_db)
    monkeypatch.setattr(closed_loop_routes, "get_sqlite_session_store", lambda: type("S", (), {"db_path": practice_db})())
    monkeypatch.setattr("deeptutor.multi_user.learning_access.assigned_reading_material_ids", lambda: None)
    monkeypatch.setattr(closed_loop_routes, "ReadingStore", lambda: reading, raising=False)
    monkeypatch.setattr("deeptutor.reading.ReadingStore", lambda: reading)

    cs_resp = client.post(
        "/api/question-notebook/practice/exam-cheatsheet",
        json={"path_id": "p_calc", "language": "zh"},
    )
    assert cs_resp.status_code == 200
    assert "## 零、我的课堂精选重点与核心公式" in cs_resp.json()["markdown"]
    assert "极限定理重点" in cs_resp.json()["markdown"]
    assert "导数重点" not in cs_resp.json()["markdown"]

    # Direct service check
    direct_cs = await generate_exam_cheatsheet(
        practice_db,
        language="en",
        pinned_notes=[{"title": "Chain Rule", "body": "dy/dx = dy/du * du/dx", "kp_id": "u_calc.u02.t03.s1"}],
    )
    assert "## 0. Pinned Classroom Keypoints & Core Formulas" in direct_cs["markdown"]

    # BTW: zero DB creation when missing + jump_anchor_id + CoreMemoryCard in user prompt ONLY
    from deeptutor.services.memory.paths import memory_path_service_override

    missing_root = tmp_path / "no_db_dir"
    fake_ps = type(
        "MissingPathService",
        (),
        {
            "get_chat_history_db": lambda self: missing_root / "chat_history.db",
            "get_memory_dir": lambda self: missing_root / "memory",
        },
    )()

    captured: list[dict[str, Any]] = []

    async def fake_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        captured.append({"prompt": prompt, "system_prompt": system_prompt})
        return "简短概念解释。"

    monkeypatch.setattr(btw_service, "complete", fake_complete)
    with memory_path_service_override(fake_ps):  # type: ignore[arg-type]
        btw_res = client.post("/api/chat/btw", json={"question": "为什么？", "frame_id": "f2"})
    assert btw_res.status_code == 200
    b_dto = BtwResponse.model_validate(btw_res.json())
    assert b_dto.jump_anchor_id == "f2"
    assert b_dto.core_memory_card_text == ""
    assert not missing_root.exists()

    # Now create populated cognition DB -> core_memory_card_text attaches to user prompt only
    from deeptutor.services.cognition.memory_claims import MemoryScope
    from deeptutor.services.cognition.store import append_cognitive_evidence, resolve_or_mint_kc

    scope = MemoryScope.current()
    mem_db = scope.database
    now_ts = time.time()
    with scope.connect() as conn:
        owner = {"user_id": scope.user, "workspace_id": scope.workspace}
        kc_id = resolve_or_mint_kc(
            conn, **owner, label="链式求导漏内层导数", domain_tag="u_calc"
        )
        for index in range(2):
            append_cognitive_evidence(
                conn, **owner,
                event={
                    "kc_id": kc_id,
                    "source_brain": "practice",
                    "source_ref_id": f"chain-rule-{index}",
                    "event_kind": "quiz_attempt",
                    "grading_tier": "deterministic",
                    "is_correct": 0,
                    "observed_at": now_ts - 1 + index,
                },
            )

    captured.clear()
    btw_with_mem = await btw_service.answer_btw_question(
        question="这里怎么理解？",
        frame_id="f3",
        memory_db_path=mem_db,
    )
    assert btw_with_mem["jump_anchor_id"] == "f3"
    assert "链式求导漏内层导数" in btw_with_mem["core_memory_card_text"]
    assert len(btw_with_mem["core_memory_card_text"]) <= 120
    assert len(captured) == 1
    assert len(captured[0]["system_prompt"]) <= 420
    assert "链式求导漏内层导数" not in captured[0]["system_prompt"]
    assert "链式求导漏内层导数" in captured[0]["prompt"]


def test_schedule_v2_missing_path_returns_404_without_creating_ghost_row(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lstore = LearningStore(tmp_path / "learning")
    practice_db = tmp_path / "practice.sqlite3"
    sess_store = SQLiteSessionStore(practice_db)
    monkeypatch.setattr(mastery_router, "LearningStore", lambda: lstore)
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: sess_store)
    monkeypatch.setattr("deeptutor.services.session.get_session_store", lambda: sess_store)

    app = FastAPI()
    app.include_router(mastery_router.router, prefix="/api/mastery-paths")
    client = TestClient(app)

    recomp = client.post("/api/mastery-paths/topics/missing_recomp_404/pacing/recompute", json={})
    assert recomp.status_code == 404
    assert lstore.load("missing_recomp_404") is None

    tog = client.post("/api/mastery-paths/topics/missing_toggle_404/daily-tasks/t1/toggle", json={})
    assert tog.status_code == 404
    assert lstore.load("missing_toggle_404") is None
