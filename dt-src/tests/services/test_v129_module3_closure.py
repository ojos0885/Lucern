"""Regression tests for v1.2.9 Module 3 closure items:
1. course_study bridge to 10-subject stem_verifiers, FIRe assisted-pass guard & overdue rescue.
2. SocraticDrill immediate same-day isomorphic variant opt-in.
3. 7-30 day anti-churn comeback 15-card detection & post-exam low-maintenance / frozen modes.
4. Turn 4 empathetic de-escalation directive.
5. FSRS-7 second-precision UTC reviewed_at_iso & scheduler_version protocol foundation.
"""

from __future__ import annotations

import asyncio
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import time

import pytest

from deeptutor.learning.models import ProblemStepSpec
from deeptutor.learning.scheduler import ACTIVE_SCHEDULER_VERSION, FSRSScheduler
from deeptutor.services.course_study.attempt_models import AttemptSource
from deeptutor.services.course_study.checks import check_line
from deeptutor.services.course_study.progress_models import CoursePracticeVisit, CourseReviewTask
from deeptutor.services.course_study.review_queue import (
    DAY,
    Observation,
    _due,
    prioritize_overdue_rescue_tasks,
)
from deeptutor.services.practice.retention_engine import (
    apply_maintenance_mode,
    get_daily_min_contract,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.turns.executor import (
    _build_turn4_empathy_directive,
    _needs_turn4_empathy_deescalation,
)


def test_course_study_checks_bridge_10_subject_stem_verifiers() -> None:
    # Physics quantity equivalence via stem:h_phys:phys_quantity
    phys_step = ProblemStepSpec(
        step_id="s_phys",
        step_index=1,
        kc_id="h_phys_kinematics",
        prompt_zh="计算速度",
        action_zh="将 km/h 换算为 m/s",
        why_zh="统一 SI 单位",
        answer_type="symbolic",
        hints=[{"level": 1, "kind": "text_hint", "prompt_zh": "注意 1 m/s = 3.6 km/h"}],
        expected_answer="10 m/s",
        checker="stem:h_phys:phys_quantity",
    )
    ok_res = check_line(phys_step, "36 km/h", "zh")
    assert ok_res.outcome == "match"

    bad_res = check_line(phys_step, "5 m/s", "zh")
    assert bad_res.outcome == "mismatch"

    # Math symbolic equivalence via stem:h_math:math_expr
    math_step = ProblemStepSpec(
        step_id="s_math",
        step_index=1,
        kc_id="h_math_algebra",
        prompt_zh="因式分解",
        action_zh="展开或等价变形",
        why_zh="平方差公式",
        answer_type="symbolic",
        hints=[{"level": 1, "kind": "text_hint", "prompt_zh": "使用平方差公式"}],
        expected_answer="(x - 1)*(x + 1)",
        checker="stem:h_math:math_expr",
    )
    assert check_line(math_step, "x^2 - 1", "en").outcome == "match"
    assert check_line(math_step, "x^2 + 1", "en").outcome == "mismatch"


def test_course_study_fire_assisted_cap_and_overdue_rescue() -> None:
    now = 1_800_000_000.0
    src = AttemptSource(material_id="mat1", revision=1, version=1, item_id="q1")
    sched = FSRSScheduler()

    def _obs(help_count: int, practiced_at: float) -> Observation:
        visit = CoursePracticeVisit(
            attempt_id=f"a_{int(practiced_at)}",
            source=src,
            number="1",
            mode="independent",
            variant="delayed",
            status="submitted",
            updated_at=practiced_at,
            first_exposure=True,
            focus=0,
            steps=1,
            help_count=help_count,
            outcome="verified",
            delayed=True,
        )
        return Observation(visit, "id_1", practiced_at, practiced_at, ("original", "delayed"))

    # Repeated clean independent passes build a longer interval; a trailing hint-assisted pass caps <= 2 days
    assisted_due = _due(
        [_obs(0, now - 10 * DAY), _obs(0, now - 5 * DAY), _obs(2, now)],
        sched,
        exam_at=None,
    )
    assert assisted_due <= now + 2 * DAY

    # Overdue rescue prioritizes most-overdue / lowest-retrievability items once threshold is crossed
    tasks = [
        CourseReviewTask(
            source=AttemptSource(material_id="m", revision=1, version=1, item_id=f"q_{i}"),
            identity=f"id_{i}",
            reason="repeat",
            mode="independent",
            variant="original",
            minutes=5,
            due_at=now - (i + 1) * DAY,
        )
        for i in range(32)
    ]
    rescued, active = prioritize_overdue_rescue_tasks(tasks, now=now)
    assert active is True
    # Most overdue item (q_31, 32 days overdue) has lowest retrievability and comes first
    assert rescued[0].source.item_id == "q_31"


def test_retention_comeback_detection_and_post_exam_maintenance_preserves_fsrs_stability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    import deeptutor.services.cognition.preferences as prefs_mod

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home"))
    db = tmp_path / "practice.db"
    isolated_store = SQLiteSessionStore(db_path=db)
    monkeypatch.setattr(prefs_mod, "get_sqlite_session_store", lambda: isolated_store)
    now = 1_800_000_000.0
    pstore = PracticeStore(db)
    with pstore.connect() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, title TEXT, created_at REAL, updated_at REAL, deleted_at REAL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS notebook_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT, origin_type TEXT, origin_ref TEXT, turn_id TEXT,
                question_id TEXT, question TEXT, question_type TEXT, options_json TEXT,
                correct_answer TEXT, explanation TEXT, difficulty TEXT, user_answer TEXT,
                source TEXT, material_id TEXT, material_title TEXT, section_id TEXT,
                section_title TEXT, score_trend TEXT, assessment_type TEXT, result TEXT,
                mastery_path_id TEXT, knowledge_point_id TEXT, attempt_count INTEGER,
                hints_used INTEGER, is_correct INTEGER, resolved INTEGER, bookmarked INTEGER,
                followup_session_id TEXT, suppress_fsrs INTEGER DEFAULT 0,
                created_at REAL, updated_at REAL
            )"""
        )
        initialize_practice(conn)
        conn.execute("INSERT INTO sessions(id, title, created_at, updated_at) VALUES ('s1', 'T', ?, ?)", (now - 10 * DAY, now - 10 * DAY))
        for i in range(18):
            cur = conn.execute(
                """INSERT INTO notebook_entries(
                    session_id, origin_type, origin_ref, turn_id, question_id, question,
                    question_type, options_json, correct_answer, explanation, difficulty,
                    user_answer, source, material_id, material_title, section_id, section_title,
                    score_trend, assessment_type, result, mastery_path_id, knowledge_point_id,
                    attempt_count, hints_used, is_correct, resolved, bookmarked,
                    followup_session_id, suppress_fsrs, created_at, updated_at
                ) VALUES ('s1','quiz','ref','t',?,?,'short_answer','{}','A','E','medium','','practice','','','','','new','review','incorrect','','',1,0,0,0,0,'',0,?,?)""",
                (f"q_{i}", f"Question {i}", now - 10 * DAY, now - 10 * DAY),
            )
            eid = int(cur.lastrowid)
            conn.execute(
                """INSERT OR REPLACE INTO practice_review_state(
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    ease, stability, difficulty, streak, lapses, review_count, last_review_at, suspended, version
                ) VALUES (?, 1, ?, ?, 5.0, 2.5, 12.5, 5.2, 2, 0, 3, ?, 0, 1)""",
                (eid, now - 10 * DAY, now - 2 * DAY, now - 6 * DAY),
            )
        # Last review was 6 days ago -> triggers comeback_gap_detected with 18 overdue cards (< 30)
        conn.execute(
            """INSERT INTO practice_review_events(
                request_id, entry_id, rating, answer, reviewed_at, outcome_json,
                reviewed_at_iso, scheduler_version
            ) VALUES ('req_old', 1, 'good', 'A', ?, '{}', '2026-12-09T08:00:00Z', ?)""",
            (now - 6 * DAY, ACTIVE_SCHEDULER_VERSION),
        )
        conn.commit()

    contract = get_daily_min_contract(db, now=now)
    assert contract["overdue_count"] == 18
    assert contract["backlog_alert"] is False  # < 30
    assert contract["days_since_last_review"] is not None and contract["days_since_last_review"] >= 3
    assert contract["comeback_gap_detected"] is True
    assert contract["maintenance_mode"] == "standard"

    # Switch to post-exam low maintenance (75%): due_at extends while stability/difficulty stay exact
    pe = apply_maintenance_mode(db, mode="post_exam", now=now)
    assert pe["ok"] is True
    assert pe["desired_retention"] == pytest.approx(0.75)
    assert pe["affected_cards"] == 18
    with pstore.connect() as conn:
        row = conn.execute("SELECT stability, difficulty, due_at, suspended FROM practice_review_state WHERE entry_id = 1").fetchone()
        assert float(row["stability"]) == pytest.approx(12.5)
        assert float(row["difficulty"]) == pytest.approx(5.2)
        assert float(row["due_at"]) > now  # pushed out cleanly at 75% retention
        assert int(row["suspended"]) == 0

    # Freeze/archive mode: suspends cards without losing stability
    fr = apply_maintenance_mode(db, mode="frozen", now=now)
    assert fr["ok"] is True
    assert fr["affected_cards"] == 18
    frozen_contract = get_daily_min_contract(db, now=now)
    assert frozen_contract["maintenance_mode"] == "frozen"
    assert frozen_contract["frozen_count"] == 18
    assert frozen_contract["due_today_count"] == 0

    # Restore standard 90%
    st = apply_maintenance_mode(db, mode="standard", now=now)
    assert st["ok"] is True
    assert st["desired_retention"] == pytest.approx(0.90)
    restored_contract = get_daily_min_contract(db, now=now)
    assert restored_contract["maintenance_mode"] == "standard"
    assert restored_contract["frozen_count"] == 0


def test_fsrs7_second_precision_review_log_columns_and_turn4_empathy(tmp_path: Path) -> None:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db = tmp_path / "fsrs7_log.db"
    SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    with pstore.connect() as conn:
        initialize_practice(conn)
        cols = {row[1] for row in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()}
        assert "reviewed_at_iso" in cols
        assert "scheduler_version" in cols

    from deeptutor.services.practice.storage import _utc_second_iso

    iso = _utc_second_iso(1_800_000_123.789)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", iso)
    assert ACTIVE_SCHEDULER_VERSION == "fsrs-6"

    # v1.4.2 Turn 1+ Affective & Dignity Gate: genuine frustration triggers immediately
    # without waiting for Turn 4, while terse non-emotional skip phrases on Turn 1 do not.
    hist_3 = [
        {"role": "user", "content": "q1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "q2"},
        {"role": "assistant", "content": "a2"},
        {"role": "user", "content": "q3"},
        {"role": "assistant", "content": "a3"},
    ]
    assert _needs_turn4_empathy_deescalation("还是不懂，太难了", hist_3, 0) is True
    assert _needs_turn4_empathy_deescalation("还是不懂，太难了", hist_3[:2], 0) is True
    assert _needs_turn4_empathy_deescalation("算了别绕弯子", hist_3[:2], 0) is False
    assert _needs_turn4_empathy_deescalation("再讲慢一点", hist_3[:2], -2) is True
    assert "共情降温" in _build_turn4_empathy_directive("zh")
    assert "受助过关" not in _build_turn4_empathy_directive("zh")
    assert "Calm Empathy De-escalation" in _build_turn4_empathy_directive("en")


def test_socratic_drill_same_day_variant_opt_in_offline_fallback(tmp_path: Path) -> None:
    from deeptutor.reading.models import OutlineEntry
    from deeptutor.reading.socratic_drill import SocraticDrillService
    from deeptutor.reading.socratic_drill_models import (
        SocraticDrillItemServer,
        SocraticDrillSessionServer,
    )
    from deeptutor.reading.store import ReadingStore

    rstore = ReadingStore(tmp_path / "reading")
    mid = "d129000000000001"
    rstore.ingest_units(
        mid,
        filename="calc.pdf",
        units=["第1页 拉格朗日中值定理要求闭区间连续、开区间可导。"],
        unit="page",
        title="高等数学",
        outline=[OutlineEntry(locator=1, title="第一章 微分中值定理", level=1)],
    )
    db = tmp_path / "socratic.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, title TEXT, created_at REAL, updated_at REAL, deleted_at REAL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS notebook_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT, origin_type TEXT, origin_ref TEXT, turn_id TEXT,
                question_id TEXT, question TEXT, question_type TEXT, options_json TEXT,
                correct_answer TEXT, explanation TEXT, difficulty TEXT, user_answer TEXT,
                source TEXT, material_id TEXT, material_title TEXT, section_id TEXT,
                section_title TEXT, score_trend TEXT, assessment_type TEXT, result TEXT,
                mastery_path_id TEXT, knowledge_point_id TEXT, attempt_count INTEGER,
                hints_used INTEGER, is_correct INTEGER, resolved INTEGER, bookmarked INTEGER,
                followup_session_id TEXT, suppress_fsrs INTEGER DEFAULT 0,
                created_at REAL, updated_at REAL,
                UNIQUE(origin_type, origin_ref, turn_id, question_id)
            )"""
        )
        conn.commit()

    svc = SocraticDrillService(reading_store=rstore, db_path=db)
    now = time.time()
    sess = SocraticDrillSessionServer(
        drill_id="dr_sameday_01",
        material_id=mid,
        material_revision=1,
        track="textbook",
        page_from=1,
        page_to=1,
        language="zh",
        status="completed",
        current_index=0,
        items=[
            SocraticDrillItemServer(
                item_id="it_1",
                index=0,
                question="为什么拉格朗日中值定理不能去掉闭区间连续条件？",
                locator=1,
                expected_key_points=["端点跳跃间断会导致割线斜率无法被内部切线取到"],
                evidence_quote="闭区间连续、开区间可导",
                resolved=True,
                final_verdict="misconception",
                blindspot_summary="忽略端点连续性条件",
            )
        ],
        created_at=now,
        updated_at=now,
    )
    svc._save_session(sess)

    resp = asyncio.run(
        svc.opt_in_memory_and_practice_today(
            "dr_sameday_01",
            item_ids=["it_1"],
            practice_today_variant=True,
        )
    )
    assert resp.committed_count == 1
    assert len(resp.entry_ids) == 1
    assert resp.immediate_practice_ready is True
    assert resp.same_day_variant is not None
    assert resp.same_day_variant.get("entry_id") == resp.entry_ids[0]
    assert "当天同构巩固" in str(resp.same_day_variant.get("question") or "")
