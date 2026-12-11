"""Tests for M8-Review Targeted Scheduling, >20 Path Uncap, Batch Queue & Per-Subject Triage Isolation."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import time

import pytest

from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    RepetitionState,
    ReviewTask,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.daily_session import prepare_daily_learning_session
from deeptutor.services.practice.exam_triage import analyze_exam_triage, apply_exam_bleeding_stop
from deeptutor.services.practice.learner_model import get_unified_today_queue
from deeptutor.services.practice.scheduler import load_study_target
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.practice.taxonomy import PracticeScopeFilter
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_targeted_4tier_ordering_and_uncapped_mastery_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    monkeypatch.setattr(
        "deeptutor.services.practice.scheduler._study_target_path",
        lambda: tmp_path / "study_target.json",
    )
    lstore = LearningStore(root=tmp_path / "learning")
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda *a, **k: lstore)

    now = time.time()
    # Create 22 Mastery Paths (>20 legacy slice cap!) with the 22nd matching `h_phys`
    for idx in range(22):
        subj = "h_phys" if idx == 21 else "h_math"
        lstore.save(
            LearningProgress(
                book_id=f"path_{idx:02d}",
                name=f"Course {idx:02d}",
                atlas_subject_id=subj,
                modules=[
                    LearningModule(
                        id="m1",
                        name="Mod 1",
                        order=1,
                        knowledge_points=[
                            KnowledgePoint(
                                id=f"kp_{idx:02d}",
                                name=f"KP {idx:02d}",
                                type="concept",
                                module_id="m1",
                            )
                        ],
                    )
                ],
                review_queue=[
                    ReviewTask(
                        id=f"rt_{idx:02d}",
                        knowledge_point_id=f"kp_{idx:02d}",
                        knowledge_type=KnowledgeType.CONCEPT,
                        due_at=now - 60,
                        priority=1,
                        state=RepetitionState(next_review_at=now - 60),
                    )
                ],
            )
        )

    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path=db_path)
    await store.ensure_notebook_session("sess_sched", "Sched Test")
    await store.upsert_notebook_entries(
        "sess_sched",
        [
            {
                "question_id": "q_due",
                "question": "Overdue physics card",
                "correct_answer": "F=ma",
                "is_correct": False,
                "knowledge_point_id": "h_phys.m2.k1",
            },
            {
                "question_id": "q_mistake_future",
                "question": "Weak mistake not yet due",
                "correct_answer": "p=mv",
                "is_correct": False,
                "knowledge_point_id": "h_phys.m2.k2",
            },
            {
                "question_id": "q_unseen",
                "question": "Unseen physics import",
                "correct_answer": "W=Fs",
                "is_correct": None,
                "origin_type": "external_import",
                "origin_ref": "import_batch_1",
                "source": "import",
                "knowledge_point_id": "h_phys.m3.k1",
            },
            {
                "question_id": "q_consolidation",
                "question": "Recently passed physics card",
                "correct_answer": "E=mc^2",
                "is_correct": True,
                "knowledge_point_id": "h_phys.m4.k1",
            },
            {
                "question_id": "q_other_subj",
                "question": "Calculus card must be filtered out",
                "correct_answer": "2x",
                "is_correct": False,
                "knowledge_point_id": "u_calc.m3.k1",
            },
        ],
    )
    e_due = await store.find_notebook_entry("sess_sched", "q_due")
    e_weak = await store.find_notebook_entry("sess_sched", "q_mistake_future")
    e_unseen = await store.find_notebook_entry_by_origin(
        "external_import", "import_batch_1", "q_unseen"
    )
    e_cons = await store.find_notebook_entry("sess_sched", "q_consolidation")
    assert e_due and e_weak and e_unseen and e_cons

    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        conn.execute(
            "UPDATE practice_review_state SET due_at=?, interval_days=1.0, last_review_at=?, review_count=2 WHERE entry_id=?",
            (now - 7200, now - 86400 * 3, int(e_due["id"])),
        )
        conn.execute(
            "UPDATE practice_review_state SET due_at=?, is_mistake=1, lapses=3, interval_days=4.0, last_review_at=?, review_count=2 WHERE entry_id=?",
            (now + 86400 * 3, now - 86400, int(e_weak["id"])),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state
                (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, streak, lapses, review_count, last_review_at)
            VALUES (?, 0, ?, ?, 10.0, 2.5, 3, 0, 3, ?)
            """,
            (int(e_cons["id"]), now - 864000, now + 86400 * 8, now - 3600),
        )
        conn.commit()

    # 1. `get_unified_today_queue` scoped to `h_phys` discovers path_21 beyond old [:20] slice!
    uqueue = get_unified_today_queue(
        db_path,
        now=now,
        scope_filter=PracticeScopeFilter(subject_id="h_phys"),
    )
    mastery_items = [it for it in uqueue["items"] if it["kind"] == "mastery"]
    assert any(it["id"] == "path_21:kp_21" for it in mastery_items)
    assert all(it["id"] != "path_00:kp_00" for it in mastery_items)

    # 2. `prepare_daily_learning_session(..., mode="targeted")` returns 4-tier ordered h_phys cards only!
    prepared = await prepare_daily_learning_session(
        store,
        limit=10,
        now=now,
        mode="targeted",
        scope_filter=PracticeScopeFilter(subject_id="h_phys"),
    )
    assert len(prepared["entry_ids"]) >= 4
    returned_subjs = {q["entry"]["subject_id"] for q in prepared["questions"]}
    assert returned_subjs == {"h_phys"}
    assert prepared["phase2_new_lesson"] is not None
    assert prepared["phase2_new_lesson"]["path_id"] == "path_21"


@pytest.mark.asyncio
async def test_per_subject_exam_triage_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    monkeypatch.setattr(
        "deeptutor.services.practice.scheduler._study_target_path",
        lambda: tmp_path / "study_target.json",
    )
    pref_store: dict[str, dict] = {}

    def _read_pref(key: str, path=None):
        return dict(pref_store.get(key) or {})

    from contextlib import contextmanager

    @contextmanager
    def _edit_pref(key: str, path=None):
        cur = dict(pref_store.get(key) or {})
        yield cur
        pref_store[key] = cur

    monkeypatch.setattr("deeptutor.services.cognition.preferences.read_preference", _read_pref)
    monkeypatch.setattr("deeptutor.services.cognition.preferences.edit_preference", _edit_pref)

    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path=db_path)
    await store.ensure_notebook_session("sess_tri", "Triage Session")
    await store.upsert_notebook_entries(
        "sess_tri",
        [
            {
                "question_id": "q_tri_phys",
                "question": "Physics card",
                "correct_answer": "F=ma",
                "is_correct": False,
                "knowledge_point_id": "h_phys.m2.k1",
            },
            {
                "question_id": "q_tri_calc",
                "question": "Calculus card",
                "correct_answer": "2x",
                "is_correct": False,
                "knowledge_point_id": "u_calc.m3.k1",
            },
        ],
    )

    now = time.time()
    phys_triage = analyze_exam_triage(
        db_path, exam_date="2030-06-01", subject_id="h_phys", now_ts=now
    )
    assert phys_triage["total_active_cards"] == 1
    assert phys_triage["top_risk_cards"][0]["subject_id"] == "h_phys"

    # Apply stop-bleeding ONLY for h_phys -> must NOT set global new_cards_per_day=0 or pause u_calc!
    stop_res = apply_exam_bleeding_stop(
        db_path, exam_date="2030-06-01", daily_minutes=45, subject_id="h_phys"
    )
    assert stop_res["updated_target"]["new_cards_per_day"] == 0
    assert stop_res["updated_target"]["triage_dr_lock"] is True

    calc_target = load_study_target(subject_id="u_calc", now=now)
    global_target = load_study_target(now=now)
    assert calc_target["new_cards_per_day"] == 15
    assert global_target["new_cards_per_day"] == 15
    assert calc_target["triage_dr_lock"] is False
