"""Tests for E2 Track T2: 3-Track Exam Date Sync, Safe DR [0.80, 0.90] Guard & Honest-R Vacation Mode."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import time
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import practice as practice_router
from deeptutor.api.routers.practice import closed_loop_routes, core_routes
from deeptutor.learning import pacing as learning_pacing
from deeptutor.learning import storage as learning_storage
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearnerProfile,
    LearningModule,
    LearningProgress,
)
from deeptutor.services.practice import scheduler
from deeptutor.services.practice.daily_session import prepare_daily_learning_session
from deeptutor.services.practice.scheduler import (
    DAY,
    compute_exam_aware_retention,
    end_vacation_and_smooth_ramp,
    get_vacation_mode_state,
    load_study_target,
    save_study_target,
    save_vacation_mode,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[SQLiteSessionStore, learning_storage.LearningStore]:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    monkeypatch.setattr(scheduler, "_study_target_path", lambda: tmp_path / "practice_study_target.json")

    db_path = tmp_path / "sessions.db"
    sess_store = SQLiteSessionStore(db_path=db_path)
    monkeypatch.setattr("deeptutor.services.session.sqlite_store.get_sqlite_session_store", lambda: sess_store)
    monkeypatch.setattr("deeptutor.services.cognition.preferences.get_sqlite_session_store", lambda: sess_store)
    monkeypatch.setattr(core_routes, "get_sqlite_session_store", lambda: sess_store)
    monkeypatch.setattr(closed_loop_routes, "get_sqlite_session_store", lambda: sess_store)

    lstore = learning_storage.LearningStore(root=tmp_path / "learning")
    monkeypatch.setattr(learning_storage, "LearningStore", lambda *a, **k: lstore)
    return sess_store, lstore


def _make_progress(path_id: str, subject_id: str, exam_date: str | None) -> LearningProgress:
    return LearningProgress(
        book_id=path_id,
        name=f"Course {path_id}",
        atlas_subject_id=subject_id,
        learner_profile=LearnerProfile(target_exam_date=exam_date),
        modules=[
            LearningModule(
                id="m1",
                name="Module 1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id=f"{subject_id}.m1.k1",
                        name="Core KC",
                        type=KnowledgeType.CONCEPT,
                        module_id="m1",
                        subject_id=subject_id,
                    )
                ],
            )
        ],
    )


async def _seed_overdue_cards(
    sess_store: SQLiteSessionStore,
    *,
    count: int,
    now_ts: float,
    stability: float = 4.0,
    elapsed_days: float = 12.0,
) -> list[int]:
    await sess_store.ensure_notebook_session("vac_s1", "Vacation Test")
    entries = [
        {
            "question_id": f"vac_q_{idx}",
            "question": f"Review card #{idx}",
            "question_type": "short_answer",
            "options": {},
            "correct_answer": f"ans_{idx}",
            "explanation": "expl",
            "is_correct": False,
            "knowledge_point_id": f"u_calc.m1.k{idx % 3}",
        }
        for idx in range(count)
    ]
    entries.append(
        {
            "question_id": "vac_unseen_bank",
            "question": "Unseen bank card",
            "question_type": "short_answer",
            "options": {},
            "correct_answer": "42",
            "explanation": "bank",
            "is_correct": None,
            "origin_type": "external_import",
            "origin_ref": "batch_vac",
            "source": "import",
            "knowledge_point_id": "u_calc.m2.k1",
        }
    )
    await sess_store.upsert_notebook_entries("vac_s1", entries)
    entry_ids: list[int] = []
    for idx in range(count):
        row = await sess_store.find_notebook_entry("vac_s1", f"vac_q_{idx}")
        assert row is not None
        entry_ids.append(int(row["id"]))

    with sqlite3.connect(sess_store.db_path) as conn:
        initialize_practice(conn)
        for idx, eid in enumerate(entry_ids):
            conn.execute(
                """
                INSERT OR REPLACE INTO practice_review_state
                    (entry_id, is_mistake, first_wrong_at, due_at, interval_days, stability,
                     difficulty, card_state, ease, streak, lapses, review_count, last_review_at, version)
                VALUES (?, 1, ?, ?, ?, ?, 5.0, 'review', 2.5, 1, 1, 3, ?, 3)
                """,
                (
                    eid,
                    now_ts - (elapsed_days + 5) * DAY,
                    now_ts - (idx + 2) * DAY,
                    stability,
                    stability,
                    now_ts - elapsed_days * DAY,
                ),
            )
        conn.commit()
    return entry_ids


def test_d10_discover_nearest_exam_date_from_mastery_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sess_store, lstore = _isolate_env(tmp_path, monkeypatch)
    today = date(2026, 12, 8)
    now_ts = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc).timestamp()

    # Empty store -> none
    empty_target = load_study_target("UTC", now=now_ts)
    assert empty_target["exam_date"] is None
    assert empty_target["exam_source"] == "none"

    # Seed expired (-3d), far (+25d), and near (+9d)
    lstore.save(_make_progress("p_expired", "u_calc", (today - timedelta(days=3)).isoformat()))
    lstore.save(_make_progress("p_far", "u_linalg", (today + timedelta(days=25)).isoformat()))
    lstore.save(_make_progress("p_near", "u_prob", (today + timedelta(days=9)).isoformat()))

    discovered = load_study_target("UTC", now=now_ts)
    assert discovered["exam_date"] == (today + timedelta(days=9)).isoformat()
    assert discovered["exam_source"] == "mastery_path"
    assert discovered["days_to_exam"] == 9


def test_bidirectional_exam_date_sync_and_recursion_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _sess_store, lstore = _isolate_env(tmp_path, monkeypatch)
    today = date(2026, 12, 8)
    now_ts = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc).timestamp()
    target_iso = (today + timedelta(days=15)).isoformat()
    other_iso = (today + timedelta(days=40)).isoformat()

    lstore.save(_make_progress("p_calc", "u_calc", None))
    lstore.save(_make_progress("p_phys", "h_phys", other_iso))

    # Write-through from scheduler -> matching subject_id LearningStore path
    save_study_target(exam_date=target_iso, subject_id="u_calc", timezone="UTC", now=now_ts)
    loaded_calc = lstore.load("p_calc")
    loaded_phys = lstore.load("p_phys")
    assert loaded_calc is not None and loaded_calc.learner_profile.target_exam_date == target_iso
    assert loaded_phys is not None and loaded_phys.learner_profile.target_exam_date == other_iso

    # `_sync_from_pacing=True` MUST NOT trigger update_pacing_preferences_for_path
    called: list[str] = []

    def _boom(*args: Any, **kwargs: Any) -> Any:
        called.append(str(args[0]))
        raise RuntimeError("Should not recurse")

    monkeypatch.setattr(learning_pacing, "update_pacing_preferences_for_path", _boom)
    no_loop_iso = (today + timedelta(days=18)).isoformat()
    res = save_study_target(
        exam_date=no_loop_iso,
        subject_id="u_calc",
        timezone="UTC",
        now=now_ts,
        _sync_from_pacing=True,
    )
    assert res["exam_date"] == no_loop_iso
    assert called == []

    # Even if pacing throws TypeError / RuntimeError, save_study_target never aborts
    res2 = save_study_target(
        exam_date=(today + timedelta(days=12)).isoformat(),
        subject_id="u_calc",
        timezone="UTC",
        now=now_ts,
        _sync_from_pacing=False,
    )
    assert res2["exam_date"] == (today + timedelta(days=12)).isoformat()
    assert called == ["p_calc"]


def test_d21_safe_dr_guard_and_zero_day_clamping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_env(tmp_path, monkeypatch)
    today = date(2026, 12, 8)
    now_ts = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc).timestamp()

    # L204 fix: days_to_exam == 0 MUST clamp, not return raw base > 0.90
    assert compute_exam_aware_retention(0, 0.95) == 0.90
    assert compute_exam_aware_retention(0, 0.75) == 0.80
    assert compute_exam_aware_retention(7, 0.95) == 0.90
    assert compute_exam_aware_retention(14, 0.75) == 0.80
    assert compute_exam_aware_retention(14, 0.85) == 0.85
    assert compute_exam_aware_retention(21, 0.96) == 0.90

    # triage_dr_lock=True clamps lower bound to 0.80 & upper bound to 0.90
    locked_low = save_study_target(
        desired_retention=0.75,
        triage_dr_lock=True,
        timezone="UTC",
        now=now_ts,
    )
    assert locked_low["desired_retention"] == 0.80
    assert locked_low["safe_dr_clamped"] is True

    # tier_governed_retention (L4_mastery95) within <=21d clamps to 0.90 and exposes safe_dr_clamped
    tier_clamped = save_study_target(
        exam_date=(today + timedelta(days=10)).isoformat(),
        active_goal_tier="L4_mastery95",
        desired_retention=0.95,
        triage_dr_lock=False,
        timezone="UTC",
        now=now_ts,
    )
    assert tier_clamped["tier_governed_retention"] is True
    assert tier_clamped["desired_retention"] == 0.90
    assert tier_clamped["safe_dr_clamped"] is True

    # Exam day (days_to_exam == 0) with 0.95 also clamps to 0.90
    day0 = save_study_target(
        exam_date=today.isoformat(),
        active_goal_tier="L4_mastery95",
        desired_retention=0.95,
        timezone="UTC",
        now=now_ts,
    )
    assert day0["days_to_exam"] == 0
    assert day0["desired_retention"] == 0.90
    assert day0["safe_dr_clamped"] is True

    # Within [0.80, 0.90] inside sprint window -> safe_dr_clamped is False
    sprint_ok = save_study_target(
        exam_date=(today + timedelta(days=10)).isoformat(),
        active_goal_tier="L1_pass60",
        desired_retention=0.85,
        timezone="UTC",
        now=now_ts,
    )
    assert sprint_ok["desired_retention"] == 0.85
    assert sprint_ok["safe_dr_clamped"] is False


def test_honest_r_vacation_mode_lifecycle_and_zero_card_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    sess_store, _lstore = _isolate_env(tmp_path, monkeypatch)
    now_ts = time.time()
    entry_ids = asyncio.run(
        _seed_overdue_cards(sess_store, count=6, now_ts=now_ts, stability=4.0, elapsed_days=12.0)
    )

    # Snapshot pre-vacation card state + real FSRS avg_retrievability
    with sqlite3.connect(sess_store.db_path) as conn:
        before_rows = conn.execute(
            "SELECT entry_id, stability, due_at, last_review_at FROM practice_review_state ORDER BY entry_id"
        ).fetchall()

    app = FastAPI()
    app.include_router(practice_router.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    pre_summary = client.get("/api/question-notebook/practice/summary?timezone=UTC").json()
    assert pre_summary["due"] == 6
    assert pre_summary["overdue"] == 6
    real_avg_r = pre_summary["avg_retrievability"]
    assert 0.5 < real_avg_r < 0.95

    # Activate 7-day vacation mode with daily_cap=0
    vac_res = client.post(
        "/api/question-notebook/practice/study-target/vacation",
        json={"days": 7, "daily_cap": 0, "note": "期末周休整", "timezone": "UTC"},
    )
    assert vac_res.status_code == 200
    vac_data = vac_res.json()
    assert vac_data["vacation_active"] is True
    assert vac_data["vacation_days"] == 7
    assert vac_data["vacation_daily_cap"] == 0
    assert vac_data["vacation_note"] == "期末周休整"
    assert vac_data["needs_post_vacation_ramp"] is False

    # Honest-R invariant: ZERO mutations to card stability, due_at, or last_review_at!
    with sqlite3.connect(sess_store.db_path) as conn:
        after_rows = conn.execute(
            "SELECT entry_id, stability, due_at, last_review_at FROM practice_review_state ORDER BY entry_id"
        ).fetchall()
    assert after_rows == before_rows

    # /summary hides red-ink overdue & due while preserving REAL FSRS avg_retrievability!
    vac_summary = client.get("/api/question-notebook/practice/summary?timezone=UTC").json()
    assert vac_summary["vacation_active"] is True
    assert vac_summary["due"] == 0
    assert vac_summary["overdue"] == 0
    assert vac_summary["new_available"] == 0
    assert vac_summary["vacation_suppressed_due_count"] == 6
    assert vac_summary["avg_retrievability"] == pytest.approx(real_avg_r, abs=1e-3)

    # Also verify all_workspaces=True preserves real avg_retrievability & suppresses due
    async def _fake_read_ws(read_fn):
        return await read_fn(), []

    monkeypatch.setattr("deeptutor.services.workspace.navigation.read_workspace_indexes", _fake_read_ws)
    ws_summary = asyncio.run(core_routes.summary(timezone="UTC", all_workspaces=True))
    assert ws_summary["vacation_active"] is True
    assert ws_summary["due"] == 0
    assert ws_summary["overdue"] == 0
    assert ws_summary["new_available"] == 0
    assert ws_summary["vacation_suppressed_due_count"] == 6
    assert ws_summary["avg_retrievability"] == pytest.approx(real_avg_r, abs=1e-3)

    # Expiry auto-transition (8 days later -> today > vacation_until)
    expired_state = get_vacation_mode_state(timezone="UTC", now=now_ts + 8 * DAY)
    assert expired_state["vacation_active"] is False
    assert expired_state["needs_post_vacation_ramp"] is True

    # Resume with smooth ramp -> calls smooth_overdue_backlog, preserves stability/last_review_at
    resume_res = client.post(
        "/api/question-notebook/practice/study-target/vacation/resume",
        json={"spread_days": 3, "keep_today": 5, "timezone": "UTC"},
    )
    assert resume_res.status_code == 200
    resume_data = resume_res.json()
    assert resume_data["ok"] is True
    assert resume_data["vacation_active"] is False
    assert resume_data["needs_post_vacation_ramp"] is False
    assert resume_data["kept_today"] == 5
    assert resume_data["rescheduled_count"] == 1
    assert sum(resume_data["per_day_counts"].values()) == 1

    with sqlite3.connect(sess_store.db_path) as conn:
        post_resume_rows = conn.execute(
            "SELECT entry_id, stability, last_review_at FROM practice_review_state WHERE entry_id IN ({}) ORDER BY entry_id".format(
                ",".join("?" * len(entry_ids))
            ),
            entry_ids,
        ).fetchall()
    assert [(r[0], r[1], r[2]) for r in post_resume_rows] == [
        (r[0], r[1], r[3]) for r in before_rows
    ]


@pytest.mark.asyncio
async def test_vacation_daily_cap_and_daily_session_manual_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sess_store, _lstore = _isolate_env(tmp_path, monkeypatch)
    now_ts = time.time()
    await _seed_overdue_cards(sess_store, count=6, now_ts=now_ts)

    # 1. Vacation with daily_cap=0 -> daily_session suppressed unless manual_override=True
    save_vacation_mode(days=3, daily_cap=0, timezone="UTC", now=now_ts)
    suppressed = await prepare_daily_learning_session(sess_store, timezone="UTC", now=now_ts)
    assert suppressed["entry_ids"] == []
    assert suppressed["vacation_active"] is True
    assert suppressed["vacation_suppressed_due_count"] == 6

    overridden = await prepare_daily_learning_session(
        sess_store, timezone="UTC", now=now_ts, manual_override=True
    )
    assert len(overridden["entry_ids"]) >= 6

    # 2. Vacation with daily_cap=2 -> /summary & daily_session throttle to 2, no new bank cards
    save_vacation_mode(days=3, daily_cap=2, timezone="UTC", now=now_ts)
    capped_summary = await core_routes.summary(timezone="UTC")
    assert capped_summary["vacation_active"] is True
    assert capped_summary["due"] == 2
    assert capped_summary["overdue"] == 2
    assert capped_summary["new_available"] == 0
    assert capped_summary["vacation_suppressed_due_count"] == 4

    capped_session = await prepare_daily_learning_session(sess_store, timezone="UTC", now=now_ts)
    assert len(capped_session["entry_ids"]) == 2
    assert capped_session["counts"]["new_bank"] == 0
    assert capped_session["vacation_suppressed_due_count"] == 4


def test_vacation_validation_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _isolate_env(tmp_path, monkeypatch)
    app = FastAPI()
    app.include_router(practice_router.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    # daily_cap > 20
    r1 = client.post(
        "/api/question-notebook/practice/study-target/vacation",
        json={"days": 3, "daily_cap": 25},
    )
    assert r1.status_code == 422

    # note > 80 chars
    r2 = client.post(
        "/api/question-notebook/practice/study-target/vacation",
        json={"days": 3, "note": "x" * 81},
    )
    assert r2.status_code == 422

    # end_date < start_date
    r3 = client.post(
        "/api/question-notebook/practice/study-target/vacation",
        json={"start_date": "2026-12-15", "end_date": "2026-12-10"},
    )
    assert r3.status_code == 422
