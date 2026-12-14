"""Multi-round 30/90-day queue simulations & mathematical invariant property tests for:
1. FSRS Scheduling Suite: O(n log n) Disperse Siblings, Easy Days, Schedule Break.
2. Hard-Misuse Drift Detection & 100% Reversible Batch Remedy.
3. Math Academy FIRe Rules: High-Difficulty Circuit Breaker (`speed < 1`),
   Bounded Upward Penalty Trickle-Up, and Active Domino Compression in Pacing.
"""

from __future__ import annotations

from collections import deque
from datetime import date, datetime, timedelta, timezone
import itertools
import json
import math
from pathlib import Path
import random
import sqlite3
import time
from zoneinfo import ZoneInfo

import pytest

from deeptutor.api.contracts.responses.mastery import WeeklyPacingPlanResponse
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearnerProfile,
    LearningEvidence,
    LearningModule,
    LearningProgress,
    PendingQuestion,
    RepetitionState,
)
from deeptutor.learning.pacing import (
    DailyBudgetAllocator,
    DueReviewCard,
    get_weekly_pacing_plan_for_path,
)
from deeptutor.learning.policy import is_assessed_mastered
from deeptutor.learning.scheduler import (
    DEFAULT_FSRS_WEIGHTS,
    FIRE_PENALTY_CUMULATIVE_FLOOR_RATIO,
    FIRE_PENALTY_MAX_SINGLE_STEP_DECAY,
    FSRS_OVERDUE_DIFFICULTY_MAX_SCALE,
    FSRS_OVERDUE_DIFFICULTY_MIN_SCALE,
    FSRSScheduler,
    compute_fire_penalty_update,
    fsrs_overdue_difficulty_scale,
    fsrs_step_dsr,
)
from deeptutor.learning.service import (
    FIRE_HIGH_DIFFICULTY_NORM_THRESHOLD,
    LearningService,
    _revoke_fire_evidence_for_question,
    should_block_fire_implicit_credit,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.practice.fsrs_optimizer_local import (
    analyze_hard_misuse_events,
    detect_hard_misuse_drift,
    list_hard_misuse_remedies,
    remedy_hard_misuse_range,
    undo_hard_misuse_remedy,
)
from deeptutor.services.practice.scheduler import (
    DAY,
    _shift_timestamp_by_local_days,
    _timestamp_to_local_date,
    apply_easy_days_in_db,
    apply_fsrs_fuzz_load_balance,
    compute_fsrs_fuzz_range,
    compute_sibling_due_range,
    disperse_sibling_group,
    disperse_siblings_in_db,
    find_max_min_gap_and_arrangement,
    get_easy_days_config,
    load_study_target,
    maximize_siblings_due_gap,
    normalize_easy_days_weights,
    plan_easy_days_schedule,
    plan_schedule_break,
    save_easy_days_config,
    save_study_target,
    schedule,
    schedule_break_in_db,
)
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


# ============================================================================
# 1. O(n log n) Disperse Siblings: Exactness, Complexity & Invariants
# ============================================================================


def _brute_force_max_min_gap(windows: list[tuple[int, int]]) -> int:
    """Independent exact oracle for small window sets (n <= 5, span <= 14)."""
    if len(windows) < 2:
        return 0
    best = 0
    for choice in itertools.product(*(range(lo, hi + 1) for lo, hi in windows)):
        ordered = sorted(choice)
        gap = min(b - a for a, b in zip(ordered, ordered[1:]))
        if gap > best:
            best = gap
    return best


def test_disperse_siblings_exact_optimality_against_brute_force_on_nested_windows() -> None:
    """Property test: Algorithm B matches exact brute-force max-min gap on 60 nested instances."""
    rng = random.Random(20261214)

    # Known nested-window traps where naive greedy EDF without forbidden regions fails:
    tricky_cases = [
        [(0, 10), (3, 5), (3, 5)],
        [(0, 12), (4, 6), (4, 8), (5, 7)],
        [(10, 30), (18, 22), (19, 21), (10, 30)],
        [(5, 5), (5, 9), (5, 13)],
    ]
    for windows in tricky_cases:
        gap, arrangement = find_max_min_gap_and_arrangement(windows)
        oracle = _brute_force_max_min_gap(windows)
        assert gap == oracle, f"Suboptimal gap on {windows}: got {gap}, oracle {oracle}"
        for (lo, hi), val in zip(windows, arrangement):
            assert lo <= val <= hi
        ordered = sorted(arrangement)
        assert min(b - a for a, b in zip(ordered, ordered[1:])) == gap

    # 60 randomized nested & overlapping instances
    for _ in range(60):
        n = rng.randint(2, 5)
        windows = []
        for _ in range(n):
            lo = rng.randint(0, 8)
            hi = lo + rng.randint(0, 6)
            windows.append((lo, hi))
        gap, arrangement = find_max_min_gap_and_arrangement(windows)
        oracle = _brute_force_max_min_gap(windows)
        assert gap == oracle, f"Mismatch on {windows}: got {gap}, expected {oracle}"
        for (lo, hi), val in zip(windows, arrangement):
            assert lo <= val <= hi
        ordered = sorted(arrangement)
        assert min(b - a for a, b in zip(ordered, ordered[1:])) == gap

        # maximize_siblings_due_gap preserves optimality after right-shift pass
        gap_map, placed_map = maximize_siblings_due_gap({i: w for i, w in enumerate(windows)})
        assert gap_map == oracle
        for i, (lo, hi) in enumerate(windows):
            assert lo <= placed_map[i] <= hi
        ordered_m = sorted(placed_map.values())
        assert min(b - a for a, b in zip(ordered_m, ordered_m[1:])) == gap_map


def test_disperse_siblings_o_n_log_n_performance_and_degenerate_partial_spread() -> None:
    """Algorithm B handles n=500 nested intervals in <0.5s; degenerate collisions still spread."""
    rng = random.Random(42)
    points = []
    for _ in range(500):
        center = rng.randint(0, 2000)
        half = rng.randint(2, 60)
        points.append((center - half, center + half))

    t0 = time.perf_counter()
    gap, arr = find_max_min_gap_and_arrangement(points)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.5, f"O(n log n) disperse took too long: {elapsed:.3f}s"
    assert gap >= 1
    for (lo, hi), val in zip(points, arr):
        assert lo <= val <= hi
    ordered = sorted(arr)
    assert min(b - a for a, b in zip(ordered, ordered[1:])) >= gap

    # Degenerate collision on huge window: must be O(|placed|) and spread movable card away from 10
    t1 = time.perf_counter()
    gap_deg, placed_deg = maximize_siblings_due_gap({1: (10, 10), 2: (10, 10), 3: (10, 1_000_000)})
    assert time.perf_counter() - t1 < 0.05
    assert gap_deg == 0
    assert placed_deg[1] == 10 and placed_deg[2] == 10
    assert placed_deg[3] == 1_000_000


def test_disperse_siblings_sqlite_preserves_stability_and_exam_deadline_over_30_day_sim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """30-day SQLite simulation: Disperse Siblings maximizes gaps with zero stability or exam-cap drift."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    db_path = tmp_path / "siblings_30d.sqlite3"
    SQLiteSessionStore(db_path=db_path)

    base_dt = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
    t0 = base_dt.timestamp()
    exam_date = (base_dt + timedelta(days=38)).date().isoformat()
    save_study_target(exam_date=exam_date, timezone="UTC", now=t0)

    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        # Seed 8 sibling families x 3 siblings (24 active review cards) + 1 suspended + 1 short-ivl card
        for fam in range(8):
            st_val = 14.0 + fam * 3.0
            for sib in range(3):
                cur = conn.execute(
                    """
                    INSERT INTO notebook_entries(
                        origin_type, origin_ref, question_id, question_type,
                        question, correct_answer, knowledge_point_id, material_id,
                        is_correct, result, suppress_fsrs, created_at, updated_at
                    ) VALUES ('image_occlusion', ?, ?, 'image_occlusion',
                              ?, 'A', ?, 'mat_bio', 1, 'correct', 0, ?, ?)
                    """,
                    (
                        f"occ_group_{fam}",
                        f"q_{fam}_{sib}",
                        f"Mask {sib} of diagram {fam}",
                        f"bio.kp_{fam}",
                        t0 - 10 * DAY,
                        t0 - 10 * DAY,
                    ),
                )
                eid = int(cur.lastrowid)
                # All 3 siblings initially collide on the exact same due day!
                due_at = t0 + (st_val - 4.0) * DAY
                conn.execute(
                    """
                    INSERT INTO practice_review_state(
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                        ease, stability, difficulty, card_state, streak, lapses,
                        review_count, last_review_at, version, suspended
                    ) VALUES (?, 0, ?, ?, ?, 2.5, ?, 4.2, 'review', 3, 0, 3, ?, 1, 0)
                    """,
                    (eid, t0 - 20 * DAY, due_at, st_val, st_val, due_at - st_val * DAY),
                )
        # Add 1 short-interval sibling (ivl=2d) and 1 suspended sibling to verify protection
        for label, ivl, susp in (("short", 2.0, 0), ("susp", 18.0, 1)):
            cur = conn.execute(
                """
                INSERT INTO notebook_entries(
                    origin_type, origin_ref, question_id, question_type,
                    question, correct_answer, knowledge_point_id, material_id,
                    is_correct, result, suppress_fsrs, created_at, updated_at
                ) VALUES ('image_occlusion', 'occ_group_0', ?, 'image_occlusion',
                          'Protected', 'A', 'bio.kp_0', 'mat_bio', 1, 'correct', 0, ?, ?)
                """,
                (f"q_prot_{label}", t0 - 5 * DAY, t0 - 5 * DAY),
            )
            eid = int(cur.lastrowid)
            conn.execute(
                """
                INSERT INTO practice_review_state(
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    ease, stability, difficulty, card_state, streak, lapses,
                    review_count, last_review_at, version, suspended
                ) VALUES (?, 0, ?, ?, ?, 2.5, ?, 4.2, 'review', 1, 0, 1, ?, 1, ?)
                """,
                (eid, t0 - 5 * DAY, t0 + ivl * DAY, ivl, ivl, t0, susp),
            )
        conn.commit()

    # Run 30-day review + periodic sibling dispersion simulation
    rng = random.Random(77)
    exam_ord = date.fromisoformat(exam_date).toordinal()
    exam_cap_ord = exam_ord - 1

    for day_offset in range(0, 30, 5):
        sim_now = t0 + day_offset * DAY
        days_to_exam = max(1, exam_ord - (base_dt + timedelta(days=day_offset)).date().toordinal())

        # Snapshot stability/difficulty/counters BEFORE dispersing
        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            before_rows = {
                int(r["entry_id"]): dict(r)
                for r in conn.execute("SELECT * FROM practice_review_state").fetchall()
            }

        res = disperse_siblings_in_db(
            db_path,
            now=sim_now,
            timezone="UTC",
            desired_retention=0.90,
            days_to_exam=days_to_exam,
        )
        assert res["ok"] is True
        if day_offset == 0:
            assert res["groups_processed"] == 8
            assert res["moved_count"] >= 16
            for ginfo in res["groups"].values():
                assert ginfo["min_gap_days"] >= ginfo["before_min_gap_days"]
                assert ginfo["min_gap_days"] >= 2

        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            after_rows = {
                int(r["entry_id"]): dict(r)
                for r in conn.execute("SELECT * FROM practice_review_state").fetchall()
            }

        for eid, b in before_rows.items():
            a = after_rows[eid]
            # Strict invariance: NEVER mutates stability, difficulty, ease, streak, lapses, review_count, last_review_at
            assert a["stability"] == b["stability"]
            assert a["difficulty"] == b["difficulty"]
            assert a["ease"] == b["ease"]
            assert a["streak"] == b["streak"]
            assert a["lapses"] == b["lapses"]
            assert a["review_count"] == b["review_count"]
            assert a["last_review_at"] == b["last_review_at"]
            if b["suspended"] == 1 or b["stability"] <= 2.5:
                assert a["due_at"] == b["due_at"]
            else:
                b_due_ord = datetime.fromtimestamp(b["due_at"], timezone.utc).date().toordinal()
                a_due_ord = datetime.fromtimestamp(a["due_at"], timezone.utc).date().toordinal()
                if b_due_ord <= exam_cap_ord:
                    assert a_due_ord <= exam_cap_ord, "Disperse siblings violated exam deadline cap!"

        # Simulate due reviews happening on days [day_offset .. day_offset + 4]
        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            due_window = conn.execute(
                "SELECT * FROM practice_review_state WHERE suspended = 0 AND due_at <= ?",
                (sim_now + 5 * DAY,),
            ).fetchall()
            for r in due_window:
                rev_ts = max(sim_now, float(r["due_at"]))
                rating = "good" if rng.random() < 0.85 else "hard"
                nxt = schedule(dict(r), rating, rev_ts, days_to_exam=days_to_exam)
                conn.execute(
                    """
                    UPDATE practice_review_state
                    SET due_at=?, interval_days=?, stability=?, difficulty=?, ease=?,
                        card_state=?, streak=?, lapses=?, review_count=?, last_review_at=?,
                        version=version+1
                    WHERE entry_id=?
                    """,
                    (
                        nxt["due_at"],
                        nxt["interval_days"],
                        nxt["stability"],
                        nxt["difficulty"],
                        nxt["ease"],
                        nxt["card_state"],
                        nxt["streak"],
                        nxt["lapses"],
                        nxt["review_count"],
                        nxt["last_review_at"],
                        int(r["entry_id"]),
                    ),
                )
            conn.commit()


# ============================================================================
# 2. Easy Days: Validation, Fuzz Bounds, Anti-Cliff & 90-Day Queue Simulation
# ============================================================================


def test_easy_days_config_validation_and_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))

    assert normalize_easy_days_weights({"sat": 0.25, "sun": 0.0}) == (
        1.0, 1.0, 1.0, 1.0, 1.0, 0.25, 0.0
    )
    with pytest.raises(ValueError):
        normalize_easy_days_weights([0.0] * 7)
    with pytest.raises(ValueError):
        normalize_easy_days_weights([1.0, 1.0, 1.0])
    with pytest.raises(ValueError):
        normalize_easy_days_weights({"sat": 1.5})
    with pytest.raises(ValueError):
        normalize_easy_days_weights({"sat": float("nan")})

    cfg = save_easy_days_config({"sat": 0.2, "sun": 0.2}, specific_dates=["2026-12-25"])
    assert cfg["active"] is True
    assert cfg["weekday_weights"] == (1.0, 1.0, 1.0, 1.0, 1.0, 0.2, 0.2)
    assert cfg["specific_dates"] == ["2026-12-25"]

    target = load_study_target(timezone="UTC", now=datetime(2026, 12, 14, tzinfo=timezone.utc).timestamp())
    assert target["easy_days_weights"] == [1.0, 1.0, 1.0, 1.0, 1.0, 0.2, 0.2]
    assert target["easy_specific_dates"] == ["2026-12-25"]
    assert get_easy_days_config()["active"] is True


def test_easy_days_90_day_queue_simulation_smooth_load_and_zero_cliff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """90-day FSRS-6 simulation: Easy Days reduces weekend load smoothly without Monday cliff explosion."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    db_path = tmp_path / "easy_90d.sqlite3"
    SQLiteSessionStore(db_path=db_path)

    # Start on a Monday
    start_dt = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)
    assert start_dt.weekday() == 0
    t0 = start_dt.timestamp()
    weekend_light = (1.0, 1.0, 1.0, 1.0, 1.0, 0.20, 0.20)
    save_easy_days_config(weekend_light, now=t0)

    rng = random.Random(20260105)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        # Seed 245 cards spread uniformly across the next 35 days (7 cards/day, stability 10..35d)
        for i in range(245):
            due_offset = i % 35
            stab = float(rng.choice([10.0, 14.0, 18.0, 22.0, 28.0, 34.0]))
            due_at = t0 + due_offset * DAY
            last_rev = due_at - stab * DAY
            cur = conn.execute(
                """
                INSERT INTO notebook_entries(
                    origin_type, origin_ref, question_id, question_type,
                    question, correct_answer, material_id, is_correct, result,
                    suppress_fsrs, created_at, updated_at
                ) VALUES ('manual', 'easy_sim', ?, 'short', 'Q', 'A', 'mat_sim', 1, 'correct', 0, ?, ?)
                """,
                (f"q_e_{i}", last_rev, last_rev),
            )
            eid = int(cur.lastrowid)
            conn.execute(
                """
                INSERT INTO practice_review_state(
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    ease, stability, difficulty, card_state, streak, lapses,
                    review_count, last_review_at, version, suspended
                ) VALUES (?, 0, ?, ?, ?, 2.5, ?, 4.0, 'review', 3, 0, 3, ?, 1, 0)
                """,
                (eid, last_rev, due_at, stab, stab, last_rev),
            )
        conn.commit()

    # Step 1: Initial batch Easy Days smoothing in DB -> verify exact conservation, fuzz legality, stability invariance
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        before_stabs = {
            int(r["entry_id"]): float(r["stability"])
            for r in conn.execute("SELECT entry_id, stability FROM practice_review_state").fetchall()
        }

    batch_res = apply_easy_days_in_db(
        db_path,
        easy_days_weights=weekend_light,
        now=t0,
        timezone="UTC",
        horizon_days=35,
    )
    assert batch_res["ok"] is True
    assert batch_res["rescheduled_count"] > 0
    # Exact card conservation
    assert sum(batch_res["before_per_day"].values()) == sum(batch_res["after_per_day"].values())
    # Weekend load meaningfully reduced
    assert batch_res["after_easy_day_total"] < batch_res["before_easy_day_total"] * 0.55
    # Anti-cliff: Monday peak does NOT explode over normal weekday average
    assert batch_res["next_day_cliff_ratio"] <= 1.35

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        after_stabs = {
            int(r["entry_id"]): float(r["stability"])
            for r in conn.execute("SELECT entry_id, stability FROM practice_review_state").fetchall()
        }
    assert after_stabs == before_stabs
    for info in batch_res["assignments"].values():
        lo, hi = info["due_range"]
        assert lo <= info["new_due_day"] <= hi

    # Step 2: Run full 90-day daily online review loop with apply_fsrs_fuzz_load_balance + Easy Days
    daily_reviewed_by_weekday: dict[int, list[int]] = {wd: [] for wd in range(7)}
    daily_totals: list[int] = []

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        for day_idx in range(90):
            cur_dt = start_dt + timedelta(days=day_idx)
            cur_now = cur_dt.timestamp()
            due_rows = conn.execute(
                """
                SELECT * FROM practice_review_state
                WHERE suspended = 0 AND due_at <= ?
                ORDER BY due_at ASC
                """,
                (cur_now + 12 * 3600,),
            ).fetchall()
            daily_reviewed_by_weekday[cur_dt.weekday()].append(len(due_rows))
            daily_totals.append(len(due_rows))

            for r in due_rows:
                rating = "good" if rng.random() < 0.88 else "hard"
                nxt = schedule(dict(r), rating, cur_now)
                if float(nxt["interval_days"]) >= 4.0:
                    bal_ivl, bal_due = apply_fsrs_fuzz_load_balance(
                        conn,
                        entry_id=int(r["entry_id"]),
                        base_interval_days=float(nxt["interval_days"]),
                        now=cur_now,
                        easy_days_weights=weekend_light,
                        timezone="UTC",
                    )
                    lo_i, hi_i = compute_fsrs_fuzz_range(float(nxt["interval_days"]))
                    assert lo_i <= round(bal_ivl) <= hi_i
                    nxt["interval_days"] = bal_ivl
                    nxt["due_at"] = bal_due
                conn.execute(
                    """
                    UPDATE practice_review_state
                    SET due_at=?, interval_days=?, stability=?, difficulty=?, ease=?,
                        card_state=?, streak=?, lapses=?, review_count=?, last_review_at=?,
                        version=version+1
                    WHERE entry_id=?
                    """,
                    (
                        nxt["due_at"],
                        nxt["interval_days"],
                        nxt["stability"],
                        nxt["difficulty"],
                        nxt["ease"],
                        nxt["card_state"],
                        nxt["streak"],
                        nxt["lapses"],
                        nxt["review_count"],
                        nxt["last_review_at"],
                        int(r["entry_id"]),
                    ),
                )
            conn.commit()

    # Over 90 days (measure steady state days 7..89):
    weekday_means = {
        wd: sum(vals[1:]) / max(1, len(vals[1:]))
        for wd, vals in daily_reviewed_by_weekday.items()
    }
    normal_avg = sum(weekday_means[wd] for wd in range(5)) / 5.0
    weekend_avg = (weekday_means[5] + weekday_means[6]) / 2.0
    monday_avg = weekday_means[0]

    assert weekend_avg < normal_avg * 0.55, f"Weekend not lightened: {weekday_means}"
    assert monday_avg <= normal_avg * 1.35, f"Monday cliff detected: {weekday_means}"
    assert max(daily_totals) <= max(20, int(normal_avg * 2.5)), f"Uncontrolled daily spike: {max(daily_totals)}"


# ============================================================================
# 3. Schedule Break: Front-Loading, Water-Filling, Retention & 30-Day Sim
# ============================================================================


def test_schedule_break_front_loading_metrics_water_filling_and_stability_invariance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Schedule Break front-loads break_days onto spread_days via water-filling with exact retention metrics."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    db_path = tmp_path / "break_sim.sqlite3"
    SQLiteSessionStore(db_path=db_path)

    base_dt = datetime(2026, 7, 1, 9, 0, tzinfo=timezone.utc)
    t0 = base_dt.timestamp()
    # Spread window = Days 0..4 (5 days); Break window = Days 5..8 (4 days)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        eid_counter = 0
        # Existing uneven load in spread window: Day 0 already has 18 cards; Days 1..4 have 3 each
        spread_loads = [18, 3, 3, 3, 3]
        for d_off, cnt in enumerate(spread_loads):
            for _ in range(cnt):
                eid_counter += 1
                stab = 14.0
                due_at = t0 + d_off * DAY
                cur = conn.execute(
                    """
                    INSERT INTO notebook_entries(
                        origin_type, origin_ref, question_id, question_type,
                        question, correct_answer, material_id, is_correct, result,
                        suppress_fsrs, created_at, updated_at
                    ) VALUES ('manual', 'brk', ?, 'short', 'Q', 'A', 'mat_b', 1, 'correct', 0, ?, ?)
                    """,
                    (f"q_sp_{eid_counter}", due_at - stab * DAY, due_at - stab * DAY),
                )
                eid = int(cur.lastrowid)
                conn.execute(
                    """
                    INSERT INTO practice_review_state(
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                        ease, stability, difficulty, card_state, streak, lapses,
                        review_count, last_review_at, version, suspended
                    ) VALUES (?, 0, ?, ?, ?, 2.5, ?, 4.0, 'review', 2, 0, 2, ?, 1, 0)
                    """,
                    (eid, due_at - stab * DAY, due_at, stab, stab, due_at - stab * DAY),
                )

        # 32 cards due across break window Days 5..8 (8/day), varying stability 8..45d
        for d_off in range(5, 9):
            for j in range(8):
                eid_counter += 1
                stab = float([8.0, 12.0, 16.0, 20.0, 25.0, 30.0, 35.0, 45.0][j])
                due_at = t0 + d_off * DAY
                last_rev = due_at - stab * DAY
                cur = conn.execute(
                    """
                    INSERT INTO notebook_entries(
                        origin_type, origin_ref, question_id, question_type,
                        question, correct_answer, material_id, is_correct, result,
                        suppress_fsrs, created_at, updated_at
                    ) VALUES ('manual', 'brk', ?, 'short', 'Q', 'A', 'mat_b', 1, 'correct', 0, ?, ?)
                    """,
                    (f"q_brk_{eid_counter}", last_rev, last_rev),
                )
                eid = int(cur.lastrowid)
                conn.execute(
                    """
                    INSERT INTO practice_review_state(
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                        ease, stability, difficulty, card_state, streak, lapses,
                        review_count, last_review_at, version, suspended
                    ) VALUES (?, 0, ?, ?, ?, 2.5, ?, 4.0, 'review', 3, 0, 3, ?, 1, 0)
                    """,
                    (eid, last_rev, due_at, stab, stab, last_rev),
                )
        conn.commit()

        before_state = {
            int(r[0]): (float(r[1]), float(r[2]), float(r[3]), float(r[4]))
            for r in conn.execute(
                "SELECT entry_id, stability, difficulty, last_review_at, due_at FROM practice_review_state"
            ).fetchall()
        }

    # Dry-run makes zero DB writes
    preview = schedule_break_in_db(
        db_path, break_days=4, spread_days=5, now=t0, timezone="UTC", dry_run=True
    )
    assert preview["migrated_count"] == 32
    assert preview["skipped_count"] == 0
    assert preview["retention_original"] is not None and preview["retention_new"] is not None
    # Front-loading reviews slightly earlier strictly increases or preserves retrievability!
    assert preview["retention_new"] >= preview["retention_original"]
    assert preview["retention_delta"] >= 0.0
    # Water-filling fills light Days 1..4 first instead of piling onto already-spiky Day 0 (18 cards)!
    assert preview["peak_daily_after"] <= 18
    assert sum(preview["daily_load_before"].values()) == sum(preview["daily_load_after"].values())

    with sqlite3.connect(db_path) as conn:
        mid_due = {
            int(r[0]): float(r[1])
            for r in conn.execute("SELECT entry_id, due_at FROM practice_review_state").fetchall()
        }
    assert all(mid_due[k] == before_state[k][3] for k in before_state)

    # Commit schedule break
    applied = schedule_break_in_db(
        db_path, break_days=4, spread_days=5, now=t0, timezone="UTC", dry_run=False
    )
    assert applied["migrated_count"] == 32
    # Break days 5..8 should now have 0 due cards!
    for d_off in range(5, 9):
        iso = (base_dt + timedelta(days=d_off)).date().isoformat()
        assert applied["daily_load_after"][iso] == 0

    with sqlite3.connect(db_path) as conn:
        after_state = {
            int(r[0]): (float(r[1]), float(r[2]), float(r[3]))
            for r in conn.execute(
                "SELECT entry_id, stability, difficulty, last_review_at FROM practice_review_state"
            ).fetchall()
        }
    # Strict FSRS invariant: zero mutation of stability, difficulty, last_review_at
    for k, (s_b, d_b, lr_b, _) in before_state.items():
        assert after_state[k] == (s_b, d_b, lr_b)

    # Also verify postpone mode reports honest retention drop (retention_new <= retention_original)
    post_cards = [
        {"entry_id": i, "stability": 15.0, "due_at": t0 + (i % 3) * DAY, "last_review_at": t0 - 15 * DAY}
        for i in range(12)
    ]
    post_plan = plan_schedule_break(
        post_cards, break_days=3, spread_days=6, now=t0, timezone="UTC", direction="postpone"
    )
    assert post_plan["migrated_count"] == 12
    assert post_plan["retention_new"] <= post_plan["retention_original"]
    assert post_plan["peak_daily_after"] <= 3


def test_schedule_break_30_day_multi_round_no_pileup() -> None:
    """30-day simulation with a front-loaded 4-day trip keeps post-break load smooth with zero pileup."""
    start_dt = datetime(2026, 8, 3, 9, 0, tzinfo=timezone.utc)
    t0 = start_dt.timestamp()
    rng = random.Random(20260803)

    # 150 cards due smoothly across Days 0..29
    cards: list[dict] = []
    for i in range(150):
        d_off = i % 30
        stab = float(rng.choice([8.0, 12.0, 18.0, 24.0, 30.0]))
        due_at = t0 + d_off * DAY
        cards.append(
            {
                "entry_id": i + 1,
                "stability": stab,
                "difficulty": 4.0,
                "interval_days": stab,
                "ease": 2.5,
                "card_state": "review",
                "streak": 2,
                "lapses": 0,
                "review_count": 2,
                "last_review_at": due_at - stab * DAY,
                "due_at": due_at,
                "version": 1,
                "is_mistake": 0,
            }
        )

    # On Day 4, plan a 4-day break on Days 10..13 front-loaded into Days 4..9 (6 spread days)
    break_start = (start_dt + timedelta(days=10)).date().isoformat()
    daily_reviews: list[int] = []
    for day_idx in range(30):
        cur_now = t0 + day_idx * DAY
        if day_idx == 4:
            plan = plan_schedule_break(
                cards,
                break_days=4,
                spread_days=6,
                now=cur_now,
                timezone="UTC",
                break_start_date=break_start,
                direction="advance",
            )
            assert plan["migrated_count"] > 0
            assert plan["retention_new"] >= plan["retention_original"]
            for c in cards:
                mv = plan["assignments"].get(c["entry_id"])
                if mv:
                    c["due_at"] = mv["new_due_at"]
                    c["interval_days"] = float(mv["new_interval"])

        due_today = [c for c in cards if c["due_at"] <= cur_now + 12 * 3600]
        daily_reviews.append(len(due_today))
        # During break days 10..13, zero reviews should be due!
        if 10 <= day_idx <= 13:
            assert len(due_today) == 0, f"Card leaked onto break day {day_idx}!"

        for c in due_today:
            nxt = schedule(c, "good" if rng.random() < 0.88 else "hard", cur_now)
            c.update(
                {
                    "stability": nxt["stability"],
                    "difficulty": nxt["difficulty"],
                    "interval_days": nxt["interval_days"],
                    "ease": nxt["ease"],
                    "card_state": nxt["card_state"],
                    "streak": nxt["streak"],
                    "lapses": nxt["lapses"],
                    "review_count": nxt["review_count"],
                    "last_review_at": nxt["last_review_at"],
                    "due_at": nxt["due_at"],
                }
            )

    # Post-break days (14..29) should not suffer a post-break backlog avalanche
    assert max(daily_reviews[14:]) <= 18
    assert max(daily_reviews) <= 22


# ============================================================================
# 4. Hard-Misuse Drift Detection & 100% Reversible Batch Remedy
# ============================================================================


def test_hard_misuse_drift_detection_true_positives_and_no_false_alarms() -> None:
    """Detector catches Hard-for-Again misuse while avoiding false positives on honest tough decks."""
    t0 = 1_750_000_000.0

    # 1. Healthy learner: balanced ratings, high post-Hard clean pass
    healthy_events = []
    for c in range(40):
        ts = t0 + c * 3600.0
        r1 = "hard" if c < 8 else ("again" if c < 14 else "good")
        healthy_events.append({"entry_id": c, "rating": r1, "reviewed_at": ts, "correct": r1 != "again"})
        healthy_events.append({"entry_id": c, "rating": "good" if c != 0 else "hard", "reviewed_at": ts + 3 * DAY, "correct": True})
    res_healthy = analyze_hard_misuse_events(healthy_events)
    assert res_healthy["detected"] is False
    assert res_healthy["severity"] == "none"

    # 2. Honest tough-deck learner: lots of Hard AND lots of Again (no Again starvation!)
    tough_events = []
    for c in range(50):
        ts = t0 + c * 3600.0
        r1 = "again" if c < 12 else ("hard" if c < 24 else "good")
        tough_events.append({"entry_id": c, "rating": r1, "reviewed_at": ts, "correct": r1 != "again"})
        r2 = "good" if c % 3 != 0 else ("again" if c % 2 == 0 else "hard")
        tough_events.append({"entry_id": c, "rating": r2, "reviewed_at": ts + 2 * DAY, "correct": r2 != "again"})
    res_tough = analyze_hard_misuse_events(tough_events)
    assert res_tough["detected"] is False

    # 3. Classic Hard-for-Again misuser: Again~0%, Hard~30%, post-Hard repeat-Hard loop & pass drop
    misuse_events = []
    for c in range(60):
        ts = t0 + c * 3600.0
        if c < 20:
            misuse_events.append({"entry_id": c, "rating": "hard", "reviewed_at": ts, "correct": True})
            nxt_r = "hard" if c < 12 else "good"
            misuse_events.append({"entry_id": c, "rating": nxt_r, "reviewed_at": ts + 2 * DAY, "correct": True})
        else:
            misuse_events.append({"entry_id": c, "rating": "good", "reviewed_at": ts, "correct": True})
            misuse_events.append({"entry_id": c, "rating": "good", "reviewed_at": ts + 4 * DAY, "correct": True})
    res_misuse = analyze_hard_misuse_events(misuse_events)
    assert res_misuse["detected"] is True
    assert res_misuse["severity"] == "high"
    assert "again_starvation" in res_misuse["signals"]
    assert "post_hard_repeat_loop" in res_misuse["signals"]
    assert res_misuse["recommended_window"] is not None

    # 4. Contradictory Hard on failed/hinted attempts
    contra_events = [
        {"entry_id": i, "rating": "hard" if i < 10 else "good", "reviewed_at": t0 + i * 3600.0, "correct": i >= 8, "hint_level_used": 1 if i < 6 else 0}
        for i in range(40)
    ]
    res_contra = analyze_hard_misuse_events(contra_events)
    assert res_contra["detected"] is True
    assert "contradictory_hard_on_failure" in res_contra["signals"]

    # 5. Insufficient data guard
    assert analyze_hard_misuse_events(misuse_events[:10])["detected"] is False


def test_hard_misuse_remedy_time_range_and_100pct_lossless_undo(tmp_path: Path) -> None:
    """Batch Hard->Again relabeling stays strictly in [start_ts, end_ts] and undoes 100% bit-for-bit."""
    db_path = tmp_path / "hard_remedy.sqlite3"
    SQLiteSessionStore(db_path=db_path)
    t0 = 1_760_000_000.0

    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        ensure_cognition_schema(conn)
        conn.execute(
            """
            INSERT OR IGNORE INTO cognitive_kcs(
                kc_id, workspace_id, user_id, canonical_slug, display_name,
                created_at, updated_at
            ) VALUES ('kc_test', 'default', 'local', 'kc-test', 'Test KC', ?, ?)
            """,
            (t0, t0),
        )
        # Seed 3 time zones: Week 1 (before), Week 2 (target), Week 3 (after)
        for idx in range(45):
            cur = conn.execute(
                """
                INSERT INTO notebook_entries(
                    origin_type, origin_ref, question_id, question_type,
                    question, correct_answer, material_id, is_correct, result,
                    suppress_fsrs, created_at, updated_at
                ) VALUES ('manual', 'remedy', ?, 'short', 'Q', 'A', 'mat_r', 1, 'correct', 0, ?, ?)
                """,
                (f"q_rem_{idx}", t0, t0),
            )
            eid = int(cur.lastrowid)
            if idx < 15:
                ts = t0 + idx * 3600.0  # Week 1 (before target)
            elif idx < 30:
                ts = t0 + 10 * DAY + (idx - 15) * 3600.0  # Week 2 (target window)
            else:
                ts = t0 + 25 * DAY + (idx - 30) * 3600.0  # Week 3 (after target)

            rating = "hard" if idx % 2 == 0 else "good"
            fr = 2 if rating == "hard" else 3
            outcome = json.dumps(
                {"correct": True, "rating": rating, "custom_tag": f"keep_{idx}", "self_report": False},
                ensure_ascii=False,
            )
            conn.execute(
                """
                INSERT INTO practice_review_events(
                    request_id, entry_id, rating, answer, reviewed_at, outcome_json
                ) VALUES (?, ?, ?, 'ans', ?, ?)
                """,
                (f"req_{idx}", eid, rating, ts, outcome),
            )
            conn.execute(
                """
                INSERT INTO cognitive_evidence_log(
                    event_id, workspace_id, user_id, kc_id, entry_id, source_brain,
                    event_kind, grading_tier, is_correct, fsrs_rating, hint_level,
                    answer_revealed, evidence_weight, observed_at, recorded_at, sync_seq
                ) VALUES (?, 'default', 'local', 'kc_test', ?, 'practice', 'fsrs_review',
                          'deterministic', 1, ?, 0, 0, 1.0, ?, ?, ?)
                """,
                (f"cev_{idx}", eid, fr, ts, ts, idx + 1),
            )
        conn.commit()

        before_events = conn.execute(
            "SELECT request_id, entry_id, rating, answer, reviewed_at, outcome_json "
            "FROM practice_review_events ORDER BY request_id"
        ).fetchall()
        before_cog = conn.execute(
            "SELECT event_id, entry_id, fsrs_rating, is_correct, observed_at "
            "FROM cognitive_evidence_log ORDER BY event_id"
        ).fetchall()

    win_start = t0 + 9 * DAY
    win_end = t0 + 15 * DAY

    # Drift detected in Week 2 (50% Hard, 0% Again)
    drift_before = detect_hard_misuse_drift(db_path, start_ts=win_start, end_ts=win_end, min_reviews=10)
    assert drift_before["detected"] is True

    # Dry-run makes zero mutations
    dry = remedy_hard_misuse_range(db_path, start_ts=win_start, end_ts=win_end, dry_run=True)
    assert dry["affected_event_count"] == 7  # indices 16,18,20,22,24,26,28 (even in 15..29)
    assert dry["affected_cognition_count"] == 7
    with sqlite3.connect(db_path) as conn:
        assert conn.execute(
            "SELECT request_id, entry_id, rating, answer, reviewed_at, outcome_json "
            "FROM practice_review_events ORDER BY request_id"
        ).fetchall() == before_events

    # Commit reversible remedy with JSON audit export
    export_file = tmp_path / "remedy_snapshot.json"
    res = remedy_hard_misuse_range(
        db_path,
        start_ts=win_start,
        end_ts=win_end,
        note="Week 2 accidental Hard presses",
        export_log_path=export_file,
    )
    assert res["ok"] is True and res["batch_id"] is not None
    assert res["affected_event_count"] == 7
    assert res["affected_cognition_count"] == 7
    assert export_file.is_file()
    exported = json.loads(export_file.read_text(encoding="utf-8"))
    assert len(exported["items"]) == 14  # 7 review events + 7 cognition rows

    # Verify ONLY target window Hard rows changed; Week 1 & Week 3 untouched
    with sqlite3.connect(db_path) as conn:
        mid_events = dict(
            conn.execute("SELECT request_id, rating FROM practice_review_events").fetchall()
        )
        for idx in range(45):
            req = f"req_{idx}"
            if 15 <= idx < 30 and idx % 2 == 0:
                assert mid_events[req] == "again"
            else:
                expected = "hard" if idx % 2 == 0 else "good"
                assert mid_events[req] == expected

    # Drift clears in remedied window
    drift_after = detect_hard_misuse_drift(db_path, start_ts=win_start, end_ts=win_end, min_reviews=10)
    assert drift_after["detected"] is False
    assert drift_after["hard_count"] == 0
    assert drift_after["again_count"] == 7

    batches = list_hard_misuse_remedies(db_path)
    assert len(batches) == 1 and batches[0]["active"] is True

    # Undo restores 100% bit-for-bit equality across BOTH tables
    undone = undo_hard_misuse_remedy(db_path, res["batch_id"])
    assert undone["ok"] is True
    assert undone["already_undone"] is False
    assert undone["restored_event_count"] == 7
    assert undone["restored_cognition_count"] == 7

    with sqlite3.connect(db_path) as conn:
        after_events = conn.execute(
            "SELECT request_id, entry_id, rating, answer, reviewed_at, outcome_json "
            "FROM practice_review_events ORDER BY request_id"
        ).fetchall()
        after_cog = conn.execute(
            "SELECT event_id, entry_id, fsrs_rating, is_correct, observed_at "
            "FROM cognitive_evidence_log ORDER BY event_id"
        ).fetchall()
    assert after_events == before_events
    assert after_cog == before_cog

    # Idempotent second undo does nothing
    undone_again = undo_hard_misuse_remedy(db_path, res["batch_id"])
    assert undone_again["ok"] is True
    assert undone_again["already_undone"] is True
    assert undone_again["restored_event_count"] == 0


# ============================================================================
# 5. Math Academy FIRe Rule 1: High-Difficulty & High-Risk Circuit Breaker
# ============================================================================


def test_fire_high_difficulty_and_high_risk_circuit_breaker_forces_explicit_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """High-difficulty (`speed < 1`) and high-forgetting-risk prereqs drop downward FIRe credit."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    store = LearningStore(root=tmp_path / "learn_cb")
    service = LearningService(store)
    sched = FSRSScheduler(desired_retention=0.90)
    now = time.time()
    t0 = now - 5.0 * DAY

    kp_healthy = KnowledgePoint(id="kp_healthy", name="Healthy Pre", type=KnowledgeType.CONCEPT, module_id="M1")
    kp_hard = KnowledgePoint(id="kp_hard", name="Hard Pre", type=KnowledgeType.CONCEPT, module_id="M1")
    kp_risky = KnowledgePoint(id="kp_risky", name="Risky Pre", type=KnowledgeType.CONCEPT, module_id="M1")
    kp_top = KnowledgePoint(
        id="kp_top",
        name="Composite",
        type=KnowledgeType.PROCEDURE,
        module_id="M1",
        prerequisite_ids=["kp_healthy", "kp_hard", "kp_risky"],
    )

    st_healthy = RepetitionState(
        stability=10.0, difficulty=0.30, review_count=3, last_review_at=t0,
        last_explicit_stability=10.0, next_review_at=t0 + 10.0 * DAY,
    )
    st_hard = RepetitionState(
        stability=10.0, difficulty=0.72, review_count=3, last_review_at=t0,
        last_explicit_stability=10.0, next_review_at=t0 + 10.0 * DAY,
    )
    st_risky = RepetitionState(
        stability=2.0, difficulty=0.35, review_count=3, lapse_count=2,
        last_review_at=now - 18.0 * DAY, last_explicit_stability=2.0,
        next_review_at=now - 15.0 * DAY,
    )

    progress = LearningProgress(
        book_id="fire_cb_book",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=[kp_healthy, kp_hard, kp_risky, kp_top])],
        knowledge_types={
            "kp_healthy": KnowledgeType.CONCEPT,
            "kp_hard": KnowledgeType.CONCEPT,
            "kp_risky": KnowledgeType.CONCEPT,
            "kp_top": KnowledgeType.PROCEDURE,
        },
        qualitative_mastery={"kp_healthy": True, "kp_hard": True, "kp_risky": True},
        repetition_states={"kp_healthy": st_healthy, "kp_hard": st_hard, "kp_risky": st_risky},
    )
    store.save(progress)

    # Direct boundary probe on should_block_fire_implicit_credit
    blocked_h, reason_h, spd_h = should_block_fire_implicit_credit(st_hard, progress, "kp_hard", sched, now=now)
    assert blocked_h is True and reason_h == "high_difficulty_circuit_breaker" and spd_h < 1.0
    blocked_r, reason_r, _ = should_block_fire_implicit_credit(st_risky, progress, "kp_risky", sched, now=now)
    assert blocked_r is True and reason_r == "high_forgetting_risk_circuit_breaker"
    blocked_ok, _, spd_ok = should_block_fire_implicit_credit(st_healthy, progress, "kp_healthy", sched, now=now)
    assert blocked_ok is False and spd_ok >= 1.0

    # Grade composite child correctly -> ONLY kp_healthy gets FIRe credit; kp_hard & kp_risky are blocked!
    s_hard_before, due_hard_before = st_hard.stability, st_hard.next_review_at
    s_risky_before, due_risky_before = st_risky.stability, st_risky.next_review_at

    pq = PendingQuestion(
        question_id="q_cb_1",
        knowledge_point_id="kp_top",
        module_id="M1",
        prompt="Solve composite",
        question_type="short",
        expected_answer="7",
    )
    service.register_question("fire_cb_book", pq)
    service.grade_interaction("fire_cb_book", answer="7", question_id="q_cb_1", scheduler=sched)

    loaded = store.load("fire_cb_book")
    assert loaded.repetition_states["kp_healthy"].consecutive_implicit_count == 1
    assert loaded.repetition_states["kp_healthy"].stability > 10.0

    # Blocked nodes must retain exact stability, due_at, 0 implicit count, and 0 fire_implicit evidence
    assert loaded.repetition_states["kp_hard"].consecutive_implicit_count == 0
    assert loaded.repetition_states["kp_hard"].stability == s_hard_before
    assert loaded.repetition_states["kp_hard"].next_review_at == due_hard_before

    assert loaded.repetition_states["kp_risky"].consecutive_implicit_count == 0
    assert loaded.repetition_states["kp_risky"].stability == s_risky_before
    assert loaded.repetition_states["kp_risky"].next_review_at == due_risky_before

    fire_targets = {ev.knowledge_point_id for ev in loaded.learning_evidence if ev.source == "fire_implicit"}
    assert fire_targets == {"kp_healthy"}


# ============================================================================
# 6. Math Academy FIRe Rule 2: Bounded Upward Penalty Trickle-Up
# ============================================================================


def test_fire_penalty_trickle_up_dag_cycles_pseudocycles_convergence_and_shield(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Penalty Trickle-Up is cycle-proof, depth-bounded, shields consolidated nodes, converges, and rolls back."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    store = LearningStore(root=tmp_path / "learn_pen")
    service = LearningService(store)
    sched = FSRSScheduler(desired_retention=0.90)
    now = 1_770_000_000.0
    t0 = now - 3.0 * DAY

    # Build graph containing:
    # - 5-hop chain: A -> B -> C -> D -> E
    # - 2-cycle / 3-cycle pseudo-cycle edges: B -> A and C -> A, plus diamond A -> B2 -> C
    # - Shielded high-stability node: S_solid (S=35d, reviews=4) depending on A
    # - Unseen node: U_unseen (review_count=0) depending on A
    kps = [
        KnowledgePoint(id="A", name="Base", type=KnowledgeType.CONCEPT, module_id="M1", prerequisite_ids=["B", "C"]),
        KnowledgePoint(id="B", name="Hop1", type=KnowledgeType.CONCEPT, module_id="M1", prerequisite_ids=["A"]),
        KnowledgePoint(id="B2", name="Hop1b", type=KnowledgeType.CONCEPT, module_id="M1", prerequisite_ids=["A"]),
        KnowledgePoint(id="C", name="Hop2Diamond", type=KnowledgeType.PROCEDURE, module_id="M1", prerequisite_ids=["B", "B2"]),
        KnowledgePoint(id="D", name="Hop3Far", type=KnowledgeType.PROCEDURE, module_id="M1", prerequisite_ids=["C"]),
        KnowledgePoint(id="E", name="Hop4Far", type=KnowledgeType.DESIGN, module_id="M1", prerequisite_ids=["D"]),
        KnowledgePoint(id="S_solid", name="Consolidated", type=KnowledgeType.CONCEPT, module_id="M1", prerequisite_ids=["A"]),
        KnowledgePoint(id="U_unseen", name="Unseen", type=KnowledgeType.CONCEPT, module_id="M1", prerequisite_ids=["A"]),
    ]

    def _mk_state(stab: float, reviews: int = 2) -> RepetitionState:
        return RepetitionState(
            stability=stab,
            difficulty=0.35,
            review_count=reviews,
            lapse_count=0,
            last_review_at=t0,
            last_explicit_stability=stab,
            next_review_at=t0 + stab * DAY,
        )

    rep_states = {
        "A": _mk_state(8.0, 2),
        "B": _mk_state(10.0, 2),
        "B2": _mk_state(10.0, 2),
        "C": _mk_state(12.0, 2),
        "D": _mk_state(12.0, 2),
        "E": _mk_state(12.0, 2),
        "S_solid": _mk_state(35.0, 4),
        "U_unseen": RepetitionState(stability=2.0, review_count=0, next_review_at=now),
    }

    progress = LearningProgress(
        book_id="pen_cycle_book",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=kps)],
        knowledge_types={kp.id: kp.type for kp in kps},
        qualitative_mastery={"A": True, "B": True, "B2": True, "S_solid": True},
        mastery_levels={"C": 0.90, "D": 0.90},
        repetition_states=rep_states,
    )

    # Trigger 1: Cycle & multi-hop & shield & mastery preservation check
    penalized = service._propagate_mastery_fire_penalty(
        progress,
        source_kp_id="A",
        source_question_id="q_fail_1",
        scheduler=sched,
        now=now,
    )
    assert set(penalized) == {"B", "B2", "C"}
    # Origin A is NEVER self-penalized even with cycles B->A, C->A
    assert progress.repetition_states["A"].stability == 8.0
    # Hops >= 3 (D, E) are strictly untouched (no cascade avalanche)
    assert progress.repetition_states["D"].stability == 12.0
    assert progress.repetition_states["E"].stability == 12.0
    # Consolidated high-stability node S_solid is 100% shielded from friendly fire
    assert progress.repetition_states["S_solid"].stability == 35.0
    assert progress.review_decay_warnings.get("S_solid", 0) == 0
    # Unseen node untouched
    assert progress.repetition_states["U_unseen"].stability == 2.0

    # Check single-step upper/lower bounds on B and C
    s_b_after_1 = progress.repetition_states["B"].stability
    assert 10.0 * (1.0 - FIRE_PENALTY_MAX_SINGLE_STEP_DECAY) <= s_b_after_1 < 10.0
    assert progress.repetition_states["B"].lapse_count == 0
    assert progress.repetition_states["B"].review_count == 2
    assert progress.review_decay_warnings["B"] == 1
    assert is_assessed_mastered(progress, kps[1]) is True  # Amber warning (=1) NEVER revokes mastery!

    # Same-day second failure (within 24h) is blocked by per-node cooldown!
    pen_same_day = service._propagate_mastery_fire_penalty(
        progress,
        source_kp_id="A",
        source_question_id="q_fail_same_day",
        scheduler=sched,
        now=now + 3600.0,
    )
    assert pen_same_day == []
    assert progress.repetition_states["B"].stability == s_b_after_1

    # 30-day repeated failures: strict convergence at cumulative lower bound >= 0.50 * S_explicit!
    prev_b = s_b_after_1
    for day_k in range(2, 32):
        service._propagate_mastery_fire_penalty(
            progress,
            source_kp_id="A",
            source_question_id=f"q_fail_d{day_k}",
            scheduler=sched,
            now=now + day_k * 1.5 * DAY,
        )
        cur_b = progress.repetition_states["B"].stability
        assert cur_b <= prev_b + 1e-9
        assert cur_b >= prev_b * (1.0 - FIRE_PENALTY_MAX_SINGLE_STEP_DECAY) - 1e-6
        assert cur_b >= 10.0 * FIRE_PENALTY_CUMULATIVE_FLOOR_RATIO - 1e-6
        assert progress.review_decay_warnings["B"] == 1  # Never escalates to >= 2!
        prev_b = cur_b
    assert math.isclose(progress.repetition_states["B"].stability, 5.0, abs_tol=1e-3)

    # Live grading -> replay parity + repair_question(void) exact rollback!
    kp_pre = KnowledgePoint(id="kp_pre", name="Pre", type=KnowledgeType.CONCEPT, module_id="M1")
    kp_hi = KnowledgePoint(id="kp_hi", name="Hi", type=KnowledgeType.CONCEPT, module_id="M1", prerequisite_ids=["kp_pre"])
    ev_hi_init = LearningEvidence(
        knowledge_point_id="kp_hi",
        timestamp=t0,
        assessment_type="quiz",
        result="correct",
        quality=0.85,
    )
    st_hi = sched.get_initial_state(KnowledgeType.CONCEPT, now=t0)
    sched.schedule_review(st_hi, KnowledgeType.CONCEPT, ev_hi_init)
    st_hi.stability = 10.0
    st_hi.last_explicit_stability = 10.0
    st_hi.next_review_at = t0 + 10.0 * DAY
    ev_hi_2 = LearningEvidence(
        knowledge_point_id="kp_hi",
        timestamp=t0 + 1.5 * DAY,
        assessment_type="review",
        result="correct",
        quality=0.85,
    )
    st_hi_live = sched.replay(KnowledgeType.CONCEPT, [ev_hi_init, ev_hi_2])
    s_hi_before = st_hi_live.stability
    due_hi_before = st_hi_live.next_review_at

    prog_rb = LearningProgress(
        book_id="pen_rollback_book",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=[kp_pre, kp_hi])],
        knowledge_types={"kp_pre": KnowledgeType.CONCEPT, "kp_hi": KnowledgeType.CONCEPT},
        qualitative_mastery={"kp_hi": True},
        learning_evidence=[ev_hi_init, ev_hi_2],
        repetition_states={"kp_hi": st_hi_live},
    )
    store.save(prog_rb)

    pq_fail = PendingQuestion(
        question_id="q_pre_fail_rb",
        knowledge_point_id="kp_pre",
        module_id="M1",
        prompt="Compute 2+2",
        question_type="short",
        expected_answer="4",
    )
    service.register_question("pen_rollback_book", pq_fail)
    service.grade_interaction("pen_rollback_book", answer="999", question_id="q_pre_fail_rb", scheduler=sched)

    mid = store.load("pen_rollback_book")
    assert mid.repetition_states["kp_hi"].stability < s_hi_before
    assert mid.review_decay_warnings.get("kp_hi") == 1
    hi_events = [e for e in mid.learning_evidence if e.knowledge_point_id == "kp_hi"]
    replayed_hi = sched.replay(KnowledgeType.CONCEPT, hi_events)
    assert math.isclose(replayed_hi.stability, mid.repetition_states["kp_hi"].stability, rel_tol=1e-5)
    assert math.isclose(replayed_hi.next_review_at, mid.repetition_states["kp_hi"].next_review_at, rel_tol=1e-5)

    # Repair (void) rolls back upward penalty & clears amber decay warning cleanly
    repaired, _ = service.repair_question(
        "pen_rollback_book",
        "q_pre_fail_rb",
        action="void",
        reason="typo in question",
        scheduler=sched,
    )
    assert math.isclose(repaired.repetition_states["kp_hi"].stability, s_hi_before, rel_tol=1e-5)
    assert math.isclose(repaired.repetition_states["kp_hi"].next_review_at, due_hi_before, rel_tol=1e-5)
    assert repaired.review_decay_warnings.get("kp_hi", 0) == 0


def test_compute_fire_penalty_update_invariants_property() -> None:
    """Property check over 200 random states verifying upper/lower bounds of compute_fire_penalty_update."""
    rng = random.Random(9001)
    t_now = 1_770_000_000.0
    for _ in range(200):
        s_exp = rng.uniform(0.6, 60.0)
        s_cur = rng.uniform(0.3, s_exp)
        rev_cnt = rng.randint(0, 8)
        w_pen = rng.uniform(0.0, 0.8)
        due_offset = rng.uniform(-10.0, 40.0)
        due_cur = t_now + due_offset * DAY
        res = compute_fire_penalty_update(
            stability_days=s_cur,
            last_review_at=t_now - 5.0 * DAY,
            effective_anchor_at=None,
            old_due_at=due_cur,
            last_explicit_stability=s_exp,
            review_count=rev_cnt,
            w_pen=w_pen,
            now=t_now,
        )
        s_new = float(res["s_new"])
        new_due = float(res["new_due"])
        assert s_new <= s_cur + 1e-6
        assert new_due <= due_cur + 1e-6
        assert s_new >= s_cur * (1.0 - FIRE_PENALTY_MAX_SINGLE_STEP_DECAY) - 1e-5
        expected_floor = min(s_cur, max(0.5, FIRE_PENALTY_CUMULATIVE_FLOOR_RATIO * s_exp))
        assert s_new >= expected_floor - 1e-4
        if due_cur > t_now:
            assert new_due >= t_now - 1e-6
        if rev_cnt == 0 or (s_cur >= 30.0 and rev_cnt >= 3) or s_cur >= 45.0:
            assert res["applied"] is False


# ============================================================================
# 7. Math Academy FIRe Rule 3: Active Domino Compression in Pacing
# ============================================================================


def test_active_domino_compression_reduces_redundant_reviews_and_respects_circuit_breaker(
    tmp_path: Path,
) -> None:
    """Domino compression promotes >=2-prereq composite nodes, suppresses redundant due prereqs,
    protects high-difficulty / 7d-delayed prereqs, uses marginal gain, and keeps strict API schema."""
    now = 1_800_000_000.0
    prereq_map = {
        "u_calc.u02.t01.s1": ["u_calc.u01.t01.s1", "u_calc.u01.t01.s2", "u_calc.u01.t02.s1"],
        "u_calc.u03.t01.s1": ["u_calc.u01.t01.s2", "u_calc.u01.t03.s1"],  # shares u01.t01.s2!
    }

    p1 = DueReviewCard(card_id="p1", kc_id="u_calc.u01.t01.s1", review_count=3, last_review_at=now - 5 * DAY, stability=8.0, difficulty=0.30)
    p2 = DueReviewCard(card_id="p2", kc_id="u_calc.u01.t01.s2", review_count=3, last_review_at=now - 5 * DAY, stability=8.0, difficulty=0.35)
    p3_hard = DueReviewCard(card_id="p3", kc_id="u_calc.u01.t02.s1", review_count=3, last_review_at=now - 5 * DAY, stability=8.0, difficulty=0.78)
    p4 = DueReviewCard(card_id="p4", kc_id="u_calc.u01.t03.s1", review_count=3, last_review_at=now - 5 * DAY, stability=8.0, difficulty=0.30)
    h1 = DueReviewCard(card_id="h1", kc_id="u_calc.u02.t01.s1", review_count=3, last_review_at=now - 4 * DAY, stability=10.0, difficulty=0.35)
    h2 = DueReviewCard(card_id="h2", kc_id="u_calc.u03.t01.s1", review_count=3, last_review_at=now - 4 * DAY, stability=10.0, difficulty=0.35)

    due_pool = [p1, p2, p3_hard, p4, h1, h2]
    report: dict = {}
    slot = DailyBudgetAllocator.allocate_day(
        day_index=1,
        daily_budget=40,
        w_new=0.35,
        w_inter=0.45,
        m0_cap=0.20,
        grade_band="high_school",
        due_pool=due_pool,
        m0_queue=deque(),
        new_queue=deque(),
        now=now,
        prerequisite_map=prereq_map,
        domino_report=report,
    )

    # h1 covers {p1, p2} (2 healthy prereqs); p3_hard (d=0.78) is PROTECTED!
    assert "u_calc.u02.t01.s1" in report["boosted_nodes"]
    assert "u_calc.u02.t01.s1" in slot.interleave_review_kcs
    assert report["boosted_nodes"]["u_calc.u02.t01.s1"]["domino_bonus"] > 0.0
    assert set(report["suppressed_kc_ids"]) == {"u_calc.u01.t01.s1", "u_calc.u01.t01.s2"}
    assert "u_calc.u01.t02.s1" in report["protected_high_risk_prereqs"]
    # High-difficulty p3_hard MUST still be scheduled explicitly!
    assert "u_calc.u01.t02.s1" in slot.interleave_review_kcs
    # Suppressed p1 & p2 MUST NOT be scheduled redundantly today
    assert "u_calc.u01.t01.s1" not in slot.interleave_review_kcs
    assert "u_calc.u01.t01.s2" not in slot.interleave_review_kcs
    # Marginal gain: after h1 covers p2, h2 only has 1 uncovered prereq (p4) < 2 -> NOT domino-boosted!
    assert "u_calc.u03.t01.s1" not in report["boosted_nodes"]
    assert report["redundant_reviews_saved"] == 2

    # Near-due promotion: H due tomorrow knocks out 2 due prereqs today
    near_h = DueReviewCard(
        card_id="nh",
        kc_id="u_calc.u02.t01.s1",
        review_count=3,
        last_review_at=now - 8 * DAY,
        stability=9.5,
        difficulty=0.30,
        due_at=now + 1.0 * DAY,
        is_near_due=True,
    )
    due_only_prereqs = [
        DueReviewCard(card_id="dp1", kc_id="u_calc.u01.t01.s1", review_count=3, last_review_at=now - 6 * DAY, stability=8.0, difficulty=0.30),
        DueReviewCard(card_id="dp2", kc_id="u_calc.u01.t01.s2", review_count=3, last_review_at=now - 6 * DAY, stability=8.0, difficulty=0.30),
    ]
    near_pool = [near_h]
    near_rep: dict = {}
    slot_nd = DailyBudgetAllocator.allocate_day(
        day_index=1,
        daily_budget=30,
        w_new=0.40,
        w_inter=0.40,
        m0_cap=0.20,
        grade_band="high_school",
        due_pool=due_only_prereqs,
        m0_queue=deque(),
        new_queue=deque(),
        now=now,
        prerequisite_map=prereq_map,
        near_due_pool=near_pool,
        domino_report=near_rep,
    )
    assert slot_nd.interleave_review_kcs == ["u_calc.u02.t01.s1"]
    assert near_rep["boosted_nodes"]["u_calc.u02.t01.s1"]["promoted_from_near_due"] is True
    assert due_only_prereqs == []  # Both redundant prereqs compressed!

    # Strict WeeklyPacingPlanResponse contract validation (extra="forbid") passes end-to-end
    store = LearningStore(tmp_path / "learn_domino_api")
    prog = LearningProgress(
        book_id="domino_api_path",
        atlas_subject_id="custom_math",
        learner_profile=LearnerProfile(study_goal="self_study", weekly_minutes_budget=200),
        modules=[
            LearningModule(
                id="m1",
                name="Foundations",
                order=1,
                knowledge_points=[
                    KnowledgePoint(id="k_p1", name="P1", type=KnowledgeType.CONCEPT, module_id="m1"),
                    KnowledgePoint(id="k_p2", name="P2", type=KnowledgeType.CONCEPT, module_id="m1"),
                    KnowledgePoint(id="k_hi", name="Composite", type=KnowledgeType.PROCEDURE, module_id="m1", prerequisite_ids=["k_p1", "k_p2"]),
                ],
            )
        ],
        repetition_states={
            "k_p1": RepetitionState(review_count=3, stability=8.0, difficulty=0.3, last_review_at=now - 6 * DAY, next_review_at=now - 3600),
            "k_p2": RepetitionState(review_count=3, stability=8.0, difficulty=0.3, last_review_at=now - 6 * DAY, next_review_at=now - 3600),
            "k_hi": RepetitionState(review_count=3, stability=9.0, difficulty=0.3, last_review_at=now - 8 * DAY, next_review_at=now + 1.0 * DAY),
        },
    )
    store.save(prog)
    resp = get_weekly_pacing_plan_for_path("domino_api_path", learning_store=store, now=now)
    dto = WeeklyPacingPlanResponse.model_validate(resp)
    assert "k_hi" in dto.days[0].interleave_review_kcs
    assert "k_p1" not in dto.days[0].interleave_review_kcs
    assert "k_p2" not in dto.days[0].interleave_review_kcs
    assert dto.overdue_cap_applied is False


def test_active_domino_compression_30_and_90_day_simulations_reduce_review_load() -> None:
    """30-day & 90-day head-to-head FSRS-6 + FIRe curriculum simulations prove Active Domino
    Compression substantially reduces redundant prerequisite & total explicit reviews."""
    from deeptutor.learning.pacing import _domino_near_due_window_days

    t0 = 1_800_000_000.0
    # 3-layer curriculum DAG: 8 units x (3 L0 basics -> 2 L1 mid -> 1 L2 capstone)
    prereq_map: dict[str, list[str]] = {}
    prereq_set: set[str] = set()
    unit_nodes: list[tuple[int, list[str], list[str], str]] = []
    for u in range(8):
        l0 = [f"m_math.u{u:02d}.l0.s{k}" for k in range(3)]
        l1 = [f"m_math.u{u:02d}.l1.s{k}" for k in range(2)]
        l2 = f"m_math.u{u:02d}.l2.s0"
        prereq_map[l1[0]] = [l0[0], l0[1]]
        prereq_map[l1[1]] = [l0[1], l0[2]]
        prereq_map[l2] = [l1[0], l1[1]]
        prereq_set.update(l0)
        prereq_set.update(l1)
        unit_nodes.append((u, l0, l1, l2))

    def _run_sim(days: int, *, use_domino: bool) -> tuple[int, int, float]:
        sched = FSRSScheduler(desired_retention=0.90)
        states: dict[str, RepetitionState] = {}

        def _unlock_unit(u_idx: int, now_ts: float) -> None:
            _, l0, l1, l2 = unit_nodes[u_idx]
            for k, p in enumerate(l0):
                s = 4.5 + 0.5 * k
                states[p] = RepetitionState(
                    review_count=2,
                    stability=s,
                    difficulty=0.32,
                    last_review_at=now_ts - (s - 1.0) * DAY,
                    next_review_at=now_ts + 1.0 * DAY,
                    last_explicit_stability=s,
                )
            for k, m in enumerate(l1):
                s = 5.5 + 0.5 * k
                states[m] = RepetitionState(
                    review_count=2,
                    stability=s,
                    difficulty=0.34,
                    last_review_at=now_ts - (s - 1.5) * DAY,
                    next_review_at=now_ts + 1.5 * DAY,
                    last_explicit_stability=s,
                )
            s = 6.5
            states[l2] = RepetitionState(
                review_count=2,
                stability=s,
                difficulty=0.35,
                last_review_at=now_ts - (s - 2.0) * DAY,
                next_review_at=now_ts + 2.0 * DAY,
                last_explicit_stability=s,
            )

        explicit_reviews = 0
        prereq_reviews = 0
        for day_idx in range(days):
            now = t0 + day_idx * DAY
            if day_idx == 0:
                _unlock_unit(0, now)
                _unlock_unit(1, now)
            elif day_idx % 12 == 0 and (day_idx // 12 + 1) < len(unit_nodes):
                _unlock_unit(day_idx // 12 + 1, now)

            due_cards = [
                DueReviewCard(
                    card_id=kc,
                    kc_id=kc,
                    review_count=st.review_count,
                    last_review_at=st.last_review_at,
                    effective_anchor_at=st.effective_anchor_at,
                    stability=st.stability,
                    difficulty=st.difficulty,
                    due_at=st.next_review_at,
                )
                for kc, st in states.items()
                if st.next_review_at <= now
            ]
            near_cards = [
                DueReviewCard(
                    card_id=f"nd_{kc}",
                    kc_id=kc,
                    review_count=st.review_count,
                    last_review_at=st.last_review_at,
                    effective_anchor_at=st.effective_anchor_at,
                    stability=st.stability,
                    difficulty=st.difficulty,
                    due_at=st.next_review_at,
                    is_near_due=True,
                )
                for kc, st in states.items()
                if now < st.next_review_at <= now + _domino_near_due_window_days(st.stability) * DAY
            ]
            slot = DailyBudgetAllocator.allocate_day(
                day_index=(day_idx % 7) + 1,
                daily_budget=30,
                w_new=0.25,
                w_inter=0.55,
                m0_cap=0.10,
                grade_band="high_school",
                due_pool=due_cards,
                m0_queue=deque(),
                new_queue=deque(),
                now=now,
                prerequisite_map=prereq_map if use_domino else None,
                near_due_pool=near_cards if use_domino else None,
            )
            scheduled_today = list(slot.delayed_recall_kcs) + list(slot.interleave_review_kcs)
            for kc in scheduled_today:
                explicit_reviews += 1
                if kc in prereq_set:
                    prereq_reviews += 1
                # Deterministic per-(kc, week) quality for fair paired comparison
                q_seed = (sum(ord(ch) for ch in kc) * 31 + (day_idx // 7)) % 100
                q = 0.88 if q_seed >= 12 else 0.65
                ev = LearningEvidence(
                    knowledge_point_id=kc,
                    timestamp=now,
                    assessment_type="review",
                    result="correct",
                    quality=q,
                )
                sched.schedule_review(states[kc], KnowledgeType.CONCEPT, ev, now=now)
                # Real 2-hop FIRe downward credit via FSRSScheduler.apply_fire_credit
                for p1 in prereq_map.get(kc, ()):
                    if p1 in states:
                        sched.apply_fire_credit(
                            states[p1],
                            KnowledgeType.CONCEPT,
                            LearningEvidence(
                                knowledge_point_id=p1,
                                timestamp=now,
                                assessment_type="review",
                                result="correct",
                                quality=q,
                                source="fire_implicit",
                                fire_gamma=0.55,
                            ),
                            now=now,
                        )
                    for p2 in prereq_map.get(p1, ()):
                        if p2 in states:
                            sched.apply_fire_credit(
                                states[p2],
                                KnowledgeType.CONCEPT,
                                LearningEvidence(
                                    knowledge_point_id=p2,
                                    timestamp=now,
                                    assessment_type="review",
                                    result="correct",
                                    quality=q,
                                    source="fire_implicit",
                                    fire_gamma=0.30,
                                ),
                                now=now,
                            )

        end_ts = t0 + days * DAY
        mean_r = sum(sched.retrievability(st, now=end_ts) for st in states.values()) / max(1, len(states))
        return explicit_reviews, prereq_reviews, mean_r

    b30_tot, b30_pre, b30_r = _run_sim(30, use_domino=False)
    d30_tot, d30_pre, d30_r = _run_sim(30, use_domino=True)
    assert d30_pre < b30_pre * 0.75, f"30d domino prereq not reduced: {d30_pre} vs {b30_pre}"
    assert d30_tot < b30_tot, f"30d domino total not reduced: {d30_tot} vs {b30_tot}"
    assert d30_r >= 0.85 and b30_r >= 0.85

    b90_tot, b90_pre, b90_r = _run_sim(90, use_domino=False)
    d90_tot, d90_pre, d90_r = _run_sim(90, use_domino=True)
    assert d90_pre < b90_pre * 0.88, f"90d domino prereq not reduced: {d90_pre} vs {b90_pre}"
    assert d90_tot < b90_tot, f"90d domino total not reduced: {d90_tot} vs {b90_tot}"
    assert d90_r >= 0.85 and b90_r >= 0.85


# ============================================================================
# 8. FSRS-6 Bounded Overdue Difficulty Protection & 90-Day Recovery Simulation
# ============================================================================


def test_fsrs6_bounded_overdue_difficulty_protection_invariants_and_symmetry() -> None:
    """Bounded r_prev modulation preserves nominal R=0.90 & same-day FSRS-6 semantics,
    penalizes surprising high-R lapses more, shields severely overdue lapses, and stays symmetric
    across FSRSScheduler and services.practice.scheduler.schedule."""
    # 1. Exact identity at R = 0.90 (on-time nominal FSRS anchor) and short-term / high grades
    assert fsrs_overdue_difficulty_scale(0.90, elapsed_days=10.0, grade=1) == pytest.approx(1.0, abs=1e-12)
    assert fsrs_overdue_difficulty_scale(0.90, elapsed_days=10.0, grade=2) == pytest.approx(1.0, abs=1e-12)
    assert fsrs_overdue_difficulty_scale(0.99, elapsed_days=0.2, grade=1) == pytest.approx(1.0, abs=1e-12)
    assert fsrs_overdue_difficulty_scale(0.20, elapsed_days=0.5, grade=2) == pytest.approx(1.0, abs=1e-12)
    assert fsrs_overdue_difficulty_scale(0.20, elapsed_days=30.0, grade=3) == pytest.approx(1.0, abs=1e-12)
    assert fsrs_overdue_difficulty_scale(0.99, elapsed_days=30.0, grade=4) == pytest.approx(1.0, abs=1e-12)

    # 2. Strict bounds & monotonicity across r_prev in [0, 1]
    prev_scale = 0.0
    for r_step in range(0, 101):
        r_val = r_step / 100.0
        sc = fsrs_overdue_difficulty_scale(r_val, elapsed_days=5.0, grade=1)
        assert FSRS_OVERDUE_DIFFICULTY_MIN_SCALE <= sc <= FSRS_OVERDUE_DIFFICULTY_MAX_SCALE
        assert sc >= prev_scale - 1e-12
        prev_scale = sc

    # 3. Direct fsrs_step_dsr ordering: surprising high-R lapse > on-time lapse > severely overdue lapse
    #    while default (overdue_difficulty_protection=False) preserves exact canonical FSRS-6 reference!
    w = DEFAULT_FSRS_WEIGHTS
    d0 = 5.0
    s0 = 15.0
    for grade in (1, 2):
        _, d_surprising, r_high = fsrs_step_dsr(
            stability_days=s0,
            difficulty_d10=d0,
            elapsed_days=2.0,
            grade=grade,
            weights=w,
            overdue_difficulty_protection=True,
        )
        _, d_ontime, r_mid = fsrs_step_dsr(
            stability_days=s0,
            difficulty_d10=d0,
            elapsed_days=s0,
            grade=grade,
            weights=w,
            overdue_difficulty_protection=True,
        )
        _, d_overdue, r_low = fsrs_step_dsr(
            stability_days=s0,
            difficulty_d10=d0,
            elapsed_days=180.0,
            grade=grade,
            weights=w,
            overdue_difficulty_protection=True,
        )
        _, d_canon_direct, _ = fsrs_step_dsr(
            stability_days=s0, difficulty_d10=d0, elapsed_days=180.0, grade=grade, weights=w
        )
        assert r_high > 0.95
        assert r_mid == pytest.approx(0.90, abs=1e-6)
        assert r_low < 0.70
        assert d_surprising > d_ontime > d_overdue > d0
        assert 1.0 <= d_overdue <= d_ontime <= d_surprising <= 10.0

        # Exact canonical FSRS-6 match at R == 0.90 (t == S) AND for default overdue_difficulty_protection=False
        d0_easy = min(10.0, max(1.0, w[4] - math.exp(w[5] * 3.0) + 1.0))
        d_canon = min(
            10.0,
            max(1.0, w[7] * d0_easy + (1.0 - w[7]) * (d0 - w[6] * (grade - 3.0) * (10.0 - d0) / 9.0)),
        )
        assert d_ontime == pytest.approx(d_canon, abs=1e-9)
        assert d_canon_direct == pytest.approx(d_canon, abs=1e-9)

    # 4. Symmetry across Learning Path FSRSScheduler and Practice Vault schedule()
    now = 1_800_000_000.0
    sched = FSRSScheduler(desired_retention=0.90, weights=w)
    for rating, quality, grade in (("again", 0.10, 1), ("hard", 0.62, 2)):
        for elapsed_days in (2.0, 15.0, 150.0):
            lp_state = RepetitionState(
                review_count=4,
                stability=15.0,
                difficulty=(5.0 - 1.0) / 9.0,
                last_review_at=now - elapsed_days * DAY,
                next_review_at=now,
            )
            ev = LearningEvidence(
                knowledge_point_id="kp_sym",
                timestamp=now,
                assessment_type="review",
                result="incorrect" if grade == 1 else "correct",
                quality=quality,
            )
            sched.schedule_review(lp_state, KnowledgeType.CONCEPT, ev)
            lp_d10 = 1.0 + 9.0 * lp_state.difficulty

            prac_state = {
                "interval_days": 15.0,
                "stability": 15.0,
                "difficulty": 5.0,
                "card_state": "review",
                "ease": 2.4,
                "streak": 3,
                "lapses": 0,
                "review_count": 4,
                "last_review_at": now - elapsed_days * DAY,
                "version": 4,
                "is_mistake": 0,
            }
            prac_next = schedule(prac_state, rating, now, weights=w)
            assert lp_d10 == pytest.approx(prac_next["difficulty"], abs=1e-6)


def test_fsrs6_overdue_difficulty_protection_90_day_backlog_recovery_simulation() -> None:
    """90-day synthetic student simulation: overdue lapses avoid Difficulty Hell while
    repeated high-R surprising failures on truly hard cards still escalate difficulty cleanly."""
    rng = random.Random(20261214)
    # Use a steeper learner profile (w20=0.65) where severe overdue gaps drive R below 0.55
    steep_w = list(DEFAULT_FSRS_WEIGHTS)
    steep_w[20] = 0.65
    w = tuple(steep_w)

    # Simulate a realistic 90-day study arc with 2 lapse events interspersed with recalls:
    # Cohort A: Solid cards forgotten ONLY after severe overdue breaks (75-110d overdue)
    # Cohort B: Truly hard cards unexpectedly forgotten while fresh (1.2-2.2d after review, R > 0.94)
    d_overdue_cohort = [4.5 for _ in range(25)]
    s_overdue_cohort = [8.0 for _ in range(25)]
    d_surprising_cohort = [4.5 for _ in range(25)]
    s_surprising_cohort = [8.0 for _ in range(25)]

    for _cycle in range(2):
        for i in range(25):
            # Overdue lapse (e.g. student returned from long break)
            overdue_gap = rng.uniform(80.0, 120.0)
            s_a, d_a, r_a = fsrs_step_dsr(
                stability_days=s_overdue_cohort[i],
                difficulty_d10=d_overdue_cohort[i],
                elapsed_days=overdue_gap,
                grade=1,
                weights=w,
                overdue_difficulty_protection=True,
            )
            assert r_a < 0.60
            # Follow-up recovery recalls over subsequent weeks (2 Good + 1 Easy)
            for g_rec in (3, 3, 4):
                s_a, d_a, _ = fsrs_step_dsr(
                    stability_days=s_a,
                    difficulty_d10=d_a,
                    elapsed_days=max(2.0, s_a),
                    grade=g_rec,
                    weights=w,
                    overdue_difficulty_protection=True,
                )
            s_overdue_cohort[i], d_overdue_cohort[i] = max(6.0, min(9.0, s_a)), d_a

            # Surprising early lapse (high R > 0.93)
            early_gap = rng.uniform(1.1, 1.8)
            s_b, d_b, r_b = fsrs_step_dsr(
                stability_days=s_surprising_cohort[i],
                difficulty_d10=d_surprising_cohort[i],
                elapsed_days=early_gap,
                grade=1,
                weights=w,
                overdue_difficulty_protection=True,
            )
            assert r_b > 0.93
            for g_rec in (3, 3, 4):
                s_b, d_b, _ = fsrs_step_dsr(
                    stability_days=s_b,
                    difficulty_d10=d_b,
                    elapsed_days=max(2.0, s_b),
                    grade=g_rec,
                    weights=w,
                    overdue_difficulty_protection=True,
                )
            s_surprising_cohort[i], d_surprising_cohort[i] = max(6.0, min(9.0, s_b)), d_b

    mean_d_overdue = sum(d_overdue_cohort) / len(d_overdue_cohort)
    mean_d_surprising = sum(d_surprising_cohort) / len(d_surprising_cohort)

    # Every card stays strictly within valid [1.0, 10.0]
    assert all(1.0 <= d <= 10.0 for d in d_overdue_cohort + d_surprising_cohort)
    # Overdue backlog cohort is materially shielded from Difficulty Hell compared to surprising lapses!
    assert mean_d_surprising - mean_d_overdue >= 1.0, (
        f"Expected clear separation between surprising high-R lapses ({mean_d_surprising:.3f}) "
        f"and overdue lapses ({mean_d_overdue:.3f})"
    )
    assert mean_d_overdue < 8.0
    assert mean_d_surprising > 8.5


# ============================================================================
# 8. Adversarial Edge-Case & Regression Suite (DST, Cliffs, ACL, Conflicts, Replay)
# ============================================================================


def test_dst_and_non_utc_local_day_shifting_and_db_operations() -> None:
    """Verify exact local-date preservation across global DST gaps and DB scheduling helpers."""
    for tz_name in (
        "America/New_York",
        "Europe/London",
        "America/Nuuk",
        "America/Havana",
        "Australia/Lord_Howe",
    ):
        zone = ZoneInfo(tz_name)
        for month, day, hh, mm in (
            (3, 7, 2, 30),
            (3, 7, 0, 0),
            (3, 27, 23, 30),
            (3, 28, 1, 30),
            (10, 3, 2, 15),
            (10, 31, 1, 30),
            (11, 1, 1, 30),
        ):
            ts = datetime(2026, month, day, hh, mm, tzinfo=zone).timestamp()
            base_d = _timestamp_to_local_date(ts, zone)
            for delta in (-1, 1, 7):
                shifted = _shift_timestamp_by_local_days(ts, delta, zone)
                assert _timestamp_to_local_date(shifted, zone) == base_d + timedelta(days=delta)

    # Midnight local-date bucketing in Asia/Shanghai: 50 cards at Sat 00:30 must NOT be counted as Fri!
    z_sh = ZoneInfo("Asia/Shanghai")
    now_sh = datetime(2026, 12, 14, 23, 30, tzinfo=z_sh).timestamp()  # Mon 23:30
    sat_early = datetime(2026, 12, 19, 0, 30, tzinfo=z_sh).timestamp()  # Sat 00:30 (+5 local days)
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE practice_review_state (entry_id INTEGER PRIMARY KEY, due_at REAL, suspended INTEGER DEFAULT 0)"
    )
    for eid in range(1, 51):
        conn.execute("INSERT INTO practice_review_state VALUES (?, ?, 0)", (eid, sat_early))
    bal_ivl, bal_due = apply_fsrs_fuzz_load_balance(
        conn,
        entry_id=999,
        base_interval_days=5.0,
        now=now_sh,
        easy_days_weights=[1.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.5],
        timezone="Asia/Shanghai",
    )
    placed_date = _timestamp_to_local_date(bal_due, z_sh)
    assert placed_date == date(2026, 12, 18)  # Shifted to Friday, NOT piled onto 50-card Saturday
    assert bal_ivl == 4.0
    conn.close()

    # DB scheduling across America/New_York spring-forward weekend (2026-03-08 02:30 gap)
    z_ny = ZoneInfo("America/New_York")
    now_ny = datetime(2026, 3, 2, 2, 30, tzinfo=z_ny).timestamp()
    conn_ny = sqlite3.connect(":memory:")
    conn_ny.execute(
        "CREATE TABLE practice_review_state ("
        "entry_id INTEGER PRIMARY KEY, due_at REAL, interval_days REAL, stability REAL, "
        "review_count INTEGER, last_review_at REAL, card_state TEXT)"
    )
    for eid in range(1, 7):
        due_ny = datetime(2026, 3, 7, 2, 30, tzinfo=z_ny).timestamp()  # Sat before DST
        last_ny = datetime(2026, 2, 25, 2, 30, tzinfo=z_ny).timestamp()
        conn_ny.execute(
            "INSERT INTO practice_review_state VALUES (?, ?, 10, 10, 2, ?, 'review')",
            (eid, due_ny, last_ny),
        )
    # Also validates raw sqlite3.Connection (row_factory=None) and minimal schema (no version/suspended)
    disp = disperse_siblings_in_db(
        conn_ny,
        now=now_ny,
        timezone="America/New_York",
        sibling_groups={"g1": [1, 2, 3], "g2": [3, 4, 5]},  # overlapping eid=3 cleanly deduplicated
    )
    assert disp["ok"] is True
    assert disp["cards_evaluated"] == 5  # 3 in g1 + 2 remaining in g2 (eid=3 not double-counted)
    assert disp["moved_count"] > 0
    assert conn_ny.row_factory is None  # Caller's row_factory restored

    ed = apply_easy_days_in_db(
        conn_ny,
        easy_days_weights=[1.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0],
        now=now_ny,
        timezone="America/New_York",
        horizon_days=21,
    )
    assert ed["ok"] is True

    sb = schedule_break_in_db(
        conn_ny,
        break_days=2,
        spread_days=4,
        now=now_ny,
        timezone="America/New_York",
        direction="advance",
    )
    assert sb["ok"] is True
    conn_ny.close()


def test_easy_days_short_interval_multi_pass_anti_cliff_and_schedule_break_constrained_legal_days() -> None:
    """Short-interval Easy Days must diffuse Friday/Monday cliffs, and constrained Schedule Break
    must balance legal days without dumping onto a single day or zero-weight off-day."""
    base_dt = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)  # Monday
    now_ts = base_dt.timestamp()

    # 21 days x 20 cards/day at 4d interval (narrow +-1d fuzz) with weekends completely off (0.0)
    short_cards = []
    eid = 1
    for d_off in range(21):
        due_ts = (base_dt + timedelta(days=d_off)).timestamp()
        last_ts = (base_dt + timedelta(days=d_off - 4)).timestamp()
        for _ in range(20):
            short_cards.append(
                {
                    "entry_id": eid,
                    "due_at": due_ts,
                    "last_review_at": last_ts,
                    "stability": 4.0,
                    "interval_days": 4.0,
                }
            )
            eid += 1
    plan_ed = plan_easy_days_schedule(
        short_cards,
        easy_days_weights=[1.0, 1.0, 1.0, 1.0, 1.0, 0.0, 0.0],
        now=now_ts,
        horizon_days=21,
    )
    # Single-pass naive sweep produced a 41-card Friday cliff; multi-pass relaxation diffuses to <= 30.
    assert plan_ed["after_easy_day_total"] == 0
    assert plan_ed["after_max_daily"] <= 30
    assert plan_ed["next_day_cliff_ratio"] <= 1.20
    assert sum(plan_ed["before_per_day"].values()) == sum(plan_ed["after_per_day"].values())

    # Schedule Break postpone constrained by days_to_exam=6 (only 3 of 7 spread days legal)
    sb_exam_cards = [
        {
            "entry_id": i + 1,
            "due_at": (base_dt + timedelta(days=i % 3)).timestamp(),
            "last_review_at": (base_dt + timedelta(days=(i % 3) - 10)).timestamp(),
            "stability": 10.0,
            "interval_days": 10.0,
        }
        for i in range(30)
    ]
    plan_exam = plan_schedule_break(
        sb_exam_cards,
        break_days=3,
        spread_days=7,
        now=now_ts,
        direction="postpone",
        days_to_exam=6,
    )
    assert plan_exam["peak_daily_after"] == 10  # Exact 10/10/10 split (was 21/5/4 cliff!)
    assert plan_exam["daily_load_after"]["2026-12-17"] == 10
    assert plan_exam["daily_load_after"]["2026-12-18"] == 10
    assert plan_exam["daily_load_after"]["2026-12-19"] == 10

    # Schedule Break advance where all cards were reviewed today (Mon illegal) AND Fri is off-day=0.0
    sb_today_cards = [
        {
            "entry_id": i + 1,
            "due_at": (base_dt + timedelta(days=5 + (i % 3))).timestamp(),
            "last_review_at": now_ts,
            "stability": 15.0,
            "interval_days": float(5 + (i % 3)),
        }
        for i in range(20)
    ]
    plan_offday = plan_schedule_break(
        sb_today_cards,
        break_days=3,
        spread_days=5,
        now=now_ts,
        direction="advance",
        easy_days_weights=[1.0, 1.0, 1.0, 1.0, 0.0, 1.0, 1.0],  # Friday=0.0
    )
    assert plan_offday["daily_load_after"]["2026-12-14"] == 0  # Mon illegal (reviewed today)
    assert plan_offday["daily_load_after"]["2026-12-18"] == 0  # Fri zero-weight off-day respected!
    assert plan_offday["peak_daily_after"] == 7  # Smooth 7/7/6 across Tue/Wed/Thu

    # Past break_start_date in postpone mode rejected cleanly
    with pytest.raises(ValueError, match="entirely in the past"):
        plan_schedule_break(
            sb_exam_cards[:1],
            break_days=3,
            spread_days=5,
            now=now_ts,
            break_start_date="2020-01-01",
            direction="postpone",
        )


def test_disperse_siblings_adversarial_edge_cases_and_no_phantom_db(tmp_path: Path) -> None:
    """Duplicate IDs, NULL last_review_at, overdue+future mix, days_to_exam=0/1/2, 120 siblings,
    and nonexistent DB paths must all behave safely without crashes or phantom files."""
    now_ts = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc).timestamp()

    # Duplicate entry_id must not crash min()
    dup_card = {"entry_id": 7, "due_at": now_ts + 10 * DAY, "last_review_at": now_ts, "stability": 10.0}
    res_dup = disperse_sibling_group([dup_card, dup_card], now=now_ts)
    assert res_dup["card_count"] == 1 and res_dup["moved_count"] == 0

    # Mixed NULL last_review_at, overdue card, future siblings, and days_to_exam=0/1/2
    mixed_cards = [
        {"entry_id": 1, "due_at": now_ts - 3 * DAY, "last_review_at": None, "interval_days": 12.0, "stability": 12.0},
        {"entry_id": 2, "due_at": now_ts + 10 * DAY, "last_review_at": None, "interval_days": 10.0, "stability": 10.0},
        {"entry_id": 3, "due_at": now_ts + 10 * DAY, "last_review_at": now_ts, "interval_days": 10.0, "stability": 10.0},
    ]
    for exam_d in (0, 1, 2):
        res_ex = disperse_sibling_group(mixed_cards, now=now_ts, days_to_exam=exam_d)
        today_ord = _timestamp_to_local_date(now_ts, ZoneInfo("UTC")).toordinal()
        for cid, a in res_ex["assignments"].items():
            if exam_d <= 1:
                assert a["moved"] is False
            elif a["old_due_day"] <= today_ord + exam_d - 1:
                assert a["new_due_day"] <= today_ord + exam_d - 1

    # 120 siblings in a single note group completes fast and respects all bounds
    big_group = [
        {
            "entry_id": i,
            "due_at": now_ts + (20 + (i % 15)) * DAY,
            "last_review_at": now_ts - 10 * DAY,
            "stability": 30.0 + (i % 20),
            "interval_days": 30.0,
        }
        for i in range(120)
    ]
    res_big = disperse_sibling_group(big_group, now=now_ts)
    assert res_big["card_count"] == 120
    for a in res_big["assignments"].values():
        lo, hi = a["due_range"]
        assert lo <= a["new_due_day"] <= hi

    # Nonexistent DB path must NOT create phantom files on disk
    ghost_db = tmp_path / "never_created.sqlite3"
    assert disperse_siblings_in_db(ghost_db, now=now_ts, dry_run=True)["groups_processed"] == 0
    assert apply_easy_days_in_db(ghost_db, easy_days_weights=[1, 1, 1, 1, 1, 0.5, 0.5], now=now_ts)["evaluated_count"] == 0
    assert schedule_break_in_db(ghost_db, break_days=2, spread_days=4, now=now_ts)["migrated_count"] == 0
    assert not ghost_db.exists()


def test_hard_misuse_acl_isolation_stacked_batches_conflict_safe_undo_and_no_phantom_db(
    tmp_path: Path,
) -> None:
    """Verify multi-user ACL isolation on cognitive_evidence_log, fail-closed missing material_id,
    out-of-order stacked remedy undo, intervening-edit conflict protection, and no phantom DBs."""
    now_ts = 1_760_000_000.0

    # Nonexistent DB path creates zero files
    ghost_db = tmp_path / "ghost_remedy.sqlite3"
    assert remedy_hard_misuse_range(ghost_db, start_ts=0.0, end_ts=now_ts, dry_run=True)["affected_event_count"] == 0
    assert undo_hard_misuse_remedy(ghost_db)["ok"] is False
    assert not ghost_db.exists()

    # Multi-user ACL isolation on cognitive_evidence_log fallback in detect_hard_misuse_drift
    conn_acl = sqlite3.connect(":memory:")
    conn_acl.execute("CREATE TABLE notebook_entries (id INTEGER PRIMARY KEY, material_id TEXT, origin_type TEXT, origin_ref TEXT)")
    conn_acl.execute(
        "CREATE TABLE practice_review_events ("
        "request_id TEXT PRIMARY KEY, entry_id INTEGER, rating TEXT, reviewed_at REAL, "
        "outcome_json TEXT, hint_level_used INTEGER, answer_revealed INTEGER, undone_at REAL, is_cram INTEGER)"
    )
    conn_acl.execute(
        "CREATE TABLE cognitive_evidence_log ("
        "event_id TEXT PRIMARY KEY, entry_id INTEGER, material_id TEXT, fsrs_rating INTEGER, "
        "observed_at REAL, is_correct INTEGER, hint_level INTEGER, answer_revealed INTEGER, voided_at REAL)"
    )
    for i in range(40):
        conn_acl.execute(
            "INSERT INTO cognitive_evidence_log VALUES (?, ?, 'mat_B', ?, ?, ?, 0, 0, NULL)",
            (f"ev_{i}", i + 1, 2 if i < 20 else 3, now_ts - (40 - i) * DAY, 0 if i < 20 else 1),
        )
    # User A (allowed={'mat_A'}) must see ZERO rows from mat_B (raw connection without row_factory too!)
    drift_a = detect_hard_misuse_drift(conn_acl, allowed_material_ids={"mat_A"})
    assert drift_a["total_reviews"] == 0 and drift_a["detected"] is False
    assert conn_acl.row_factory is None
    # User B sees mat_B drift
    drift_b = detect_hard_misuse_drift(conn_acl, allowed_material_ids={"mat_B"})
    assert drift_b["total_reviews"] == 40 and drift_b["detected"] is True
    conn_acl.close()

    # Fail-closed when cognitive_evidence_log lacks material_id column
    conn_nomat = sqlite3.connect(":memory:")
    conn_nomat.execute(
        "CREATE TABLE cognitive_evidence_log (event_id TEXT PRIMARY KEY, entry_id INTEGER, fsrs_rating INTEGER, is_correct INTEGER, observed_at REAL, voided_at REAL)"
    )
    conn_nomat.execute("INSERT INTO cognitive_evidence_log VALUES ('c1', 1, 2, 1, ?, NULL)", (now_ts - DAY,))
    assert remedy_hard_misuse_range(conn_nomat, start_ts=now_ts - 2 * DAY, end_ts=now_ts, allowed_material_ids={"mat_A"})["affected_cognition_count"] == 0
    conn_nomat.close()

    # Stacked overlapping batches + out-of-order undo + intervening edit conflict protection
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE practice_review_events ("
        "request_id TEXT, entry_id INTEGER, rating TEXT, reviewed_at REAL, "
        "outcome_json TEXT, undone_at REAL, is_cram INTEGER DEFAULT 0)"
    )
    for i in range(1, 7):
        req_id = None if i == 6 else f"r{i}"  # Exercise NULL request_id rowid fallback on i=6!
        conn.execute(
            "INSERT INTO practice_review_events VALUES (?, 1, 'hard', ?, ?, NULL, 0)",
            (req_id, now_ts - (10 - i) * DAY, json.dumps({"rating": "hard", "correct": True, "seq": i})),
        )
    b1 = remedy_hard_misuse_range(conn, start_ts=now_ts - 9.5 * DAY, end_ts=now_ts - 5.5 * DAY)  # r1..r4
    b2 = remedy_hard_misuse_range(conn, start_ts=now_ts - 7.5 * DAY, end_ts=now_ts - 3.5 * DAY)  # r5, rowid(6)
    assert b1["affected_event_count"] == 4
    assert b2["affected_event_count"] == 2

    # Intervening user edit on r1 after b1 was applied
    conn.execute(
        "UPDATE practice_review_events SET rating = 'good', outcome_json = '{\"rating\":\"good\",\"edited\":true}' WHERE request_id = 'r1'"
    )
    # Out-of-order undo: undo b1 first (preserves r1 edit, restores r2..r4), then undo b2 (restores r5 & NULL-request_id row 6)
    u1 = undo_hard_misuse_remedy(conn, b1["batch_id"])
    assert u1["ok"] is True
    assert u1["restored_event_count"] == 3
    assert u1["skipped_conflict_count"] == 1
    assert u1["conflicted_keys"] == ["practice_review_events:r1"]
    u2 = undo_hard_misuse_remedy(conn, b2["batch_id"])
    assert u2["ok"] is True and u2["restored_event_count"] == 2 and u2["skipped_conflict_count"] == 0

    rows_after = conn.execute(
        "SELECT request_id, rating, outcome_json FROM practice_review_events ORDER BY rowid"
    ).fetchall()
    assert rows_after[0] == ("r1", "good", '{"rating":"good","edited":true}')
    assert all(r[1] == "hard" for r in rows_after[1:])
    assert rows_after[5][0] is None and rows_after[5][1] == "hard"
    conn.close()


def test_fire_penalty_floor_rounding_multi_warning_revocation_and_domino_edge_cases() -> None:
    """Verify exact cumulative floor after rounding, difficulty=0.0 handling, multi-penalty
    warning lifecycle, and Domino self-blocking emergency + near-due pool cleanup."""
    now_ts = 1_760_000_000.0

    # 1. compute_fire_penalty_update never rounds down below 0.50 * anchor_s
    res_fp = compute_fire_penalty_update(
        stability_days=0.55,
        last_review_at=now_ts - DAY,
        effective_anchor_at=None,
        old_due_at=now_ts + 5 * DAY,
        last_explicit_stability=1.0001,
        review_count=2,
        w_pen=0.30,
        now=now_ts,
    )
    assert res_fp["applied"] is True
    assert float(res_fp["s_new"]) >= FIRE_PENALTY_CUMULATIVE_FLOOR_RATIO * 1.0001

    # 2. should_block_fire_implicit_credit respects difficulty == 0.0 (not coerced to 0.3)
    sched = FSRSScheduler()
    prog = LearningProgress(book_id="b_zero", book_title="ZeroD")
    st_zero = RepetitionState(
        stability=10.0, difficulty=0.0, review_count=2, last_review_at=now_ts - DAY, next_review_at=now_ts + 9 * DAY
    )
    blocked, _, speed_proxy = should_block_fire_implicit_credit(st_zero, prog, "kp", sched, now=now_ts)
    assert blocked is False
    assert speed_proxy == pytest.approx(1.0 + FIRE_HIGH_DIFFICULTY_NORM_THRESHOLD * 1.5, abs=1e-4)

    # 3. Two penalty events raising/sustaining warning: revoking q1 keeps warning, revoking q2 clears it;
    #    external pre-existing warning is never cleared by revoking a FIRe penalty.
    prog.review_decay_warnings["kp_hi"] = 1
    prog.review_decay_warnings["kp_ext"] = 1
    prog.learning_evidence = [
        LearningEvidence(
            evidence_id="p1", question_id="q1", knowledge_point_id="kp_hi", timestamp=now_ts - 2 * DAY,
            source="fire_implicit", assessment_type="review", result="incorrect", quality=0.0,
            fire_source_question_id="q1", fire_source_kp_id="kp_lo", fire_gamma=-0.22, fire_hop=1,
            visual_context={"fire_direction": "penalty_trickle_up", "raised_decay_warning": True},
        ),
        LearningEvidence(
            evidence_id="p2", question_id="q2", knowledge_point_id="kp_hi", timestamp=now_ts,
            source="fire_implicit", assessment_type="review", result="incorrect", quality=0.0,
            fire_source_question_id="q2", fire_source_kp_id="kp_lo", fire_gamma=-0.22, fire_hop=1,
            visual_context={"fire_direction": "penalty_trickle_up", "raised_decay_warning": True},
        ),
        LearningEvidence(
            evidence_id="p_ext", question_id="q_ext", knowledge_point_id="kp_ext", timestamp=now_ts,
            source="fire_implicit", assessment_type="review", result="incorrect", quality=0.0,
            fire_source_question_id="q_ext", fire_source_kp_id="kp_lo", fire_gamma=-0.22, fire_hop=1,
            visual_context={"fire_direction": "penalty_trickle_up", "raised_decay_warning": False},
        ),
    ]
    _revoke_fire_evidence_for_question(prog, "q1")
    assert prog.review_decay_warnings.get("kp_hi") == 1  # q2 still active
    _revoke_fire_evidence_for_question(prog, "q2")
    assert "kp_hi" not in prog.review_decay_warnings  # both cleared
    _revoke_fire_evidence_for_question(prog, "q_ext")
    assert prog.review_decay_warnings.get("kp_ext") == 1  # pre-existing external warning preserved

    # 4. Domino compression must NOT let its own covered prereqs self-block selection under tight max_items
    due_cards = [
        DueReviewCard(
            card_id="c_comp", kc_id="comp", module_id="m1", mastery_tier="verified_mastered",
            review_count=3, last_review_at=now_ts - 10 * DAY, stability=10.0, difficulty=0.3,
        ),
        DueReviewCard(
            card_id="c_p1", kc_id="p1", module_id="m1", mastery_tier="verified_mastered",
            review_count=3, last_review_at=now_ts - 80 * DAY, stability=2.0, difficulty=0.3,
        ),
        DueReviewCard(
            card_id="c_p2", kc_id="p2", module_id="m1", mastery_tier="verified_mastered",
            review_count=3, last_review_at=now_ts - 80 * DAY, stability=2.0, difficulty=0.3,
        ),
    ]
    dom = DailyBudgetAllocator.compute_domino_compression(
        due_cards, prerequisite_map={"comp": ["p1", "p2"]}, now=now_ts, max_items=2
    )
    assert [c.kc_id for c in dom["selected_domino_cards"]] == ["comp"]
    assert dom["redundant_reviews_saved"] == 2

    # 5. allocate_day cleans covered near-due prereqs from near_due_pool so Day 2 never double-counts them
    due_pool = [
        DueReviewCard(
            card_id="dp1", kc_id="p1", module_id="m1", mastery_tier="verified_mastered",
            review_count=3, last_review_at=now_ts - 12 * DAY, stability=10.0, difficulty=0.3,
        ),
        DueReviewCard(
            card_id="dp2", kc_id="p2", module_id="m2", mastery_tier="verified_mastered",
            review_count=3, last_review_at=now_ts - 12 * DAY, stability=10.0, difficulty=0.3,
        ),
    ]
    near_pool = [
        DueReviewCard(
            card_id="nc1", kc_id="comp1", module_id="m1", mastery_tier="verified_mastered",
            review_count=3, last_review_at=now_ts - 9 * DAY, stability=10.0, difficulty=0.3,
            due_at=now_ts + DAY, is_near_due=True,
        ),
        DueReviewCard(
            card_id="nc2", kc_id="comp2", module_id="m2", mastery_tier="verified_mastered",
            review_count=3, last_review_at=now_ts - 9 * DAY, stability=10.0, difficulty=0.3,
            due_at=now_ts + DAY, is_near_due=True,
        ),
        DueReviewCard(
            card_id="npn", kc_id="p_near", module_id="m1", mastery_tier="verified_mastered",
            review_count=3, last_review_at=now_ts - 9 * DAY, stability=10.0, difficulty=0.3,
            due_at=now_ts + DAY, is_near_due=True,
        ),
    ]
    DailyBudgetAllocator.allocate_day(
        day_index=1,
        daily_budget=15,
        w_new=0.5,
        w_inter=0.5,
        m0_cap=0.0,
        grade_band="university",
        due_pool=due_pool,
        m0_queue=[],
        new_queue=[],
        now=now_ts,
        prerequisite_map={"comp1": ["p1", "p_near"], "comp2": ["p2", "p_near"]},
        near_due_pool=near_pool,
    )
    assert "p_near" not in {c.kc_id for c in near_pool}


def test_fire_penalty_repair_question_correct_preserves_when_still_wrong_and_revokes_on_flip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """repair_question(action='correct') must preserve upward penalty when answer remains incorrect,
    revoke it when verdict flips False->True, and maintain exact replay() parity throughout."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data_rep"))
    store = LearningStore(root=tmp_path / "learn_rep")
    service = LearningService(store)
    sched = FSRSScheduler(desired_retention=0.90)
    t0 = time.time() - 5.0 * DAY

    kp_pre = KnowledgePoint(id="kp_pre", name="Pre", type=KnowledgeType.CONCEPT, module_id="M1")
    kp_hi = KnowledgePoint(
        id="kp_hi", name="Hi", type=KnowledgeType.CONCEPT, module_id="M1", prerequisite_ids=["kp_pre"]
    )
    ev1 = LearningEvidence(
        knowledge_point_id="kp_hi",
        timestamp=t0,
        assessment_type="quiz",
        result="correct",
        quality=0.85,
    )
    ev2 = LearningEvidence(
        knowledge_point_id="kp_hi",
        timestamp=t0 + 2.0 * DAY,
        assessment_type="review",
        result="correct",
        quality=0.85,
    )
    st_hi = sched.replay(KnowledgeType.CONCEPT, [ev1, ev2])
    s_before = st_hi.stability
    due_before = st_hi.next_review_at

    prog = LearningProgress(
        book_id="pen_correct_book",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=[kp_pre, kp_hi])],
        knowledge_types={"kp_pre": KnowledgeType.CONCEPT, "kp_hi": KnowledgeType.CONCEPT},
        qualitative_mastery={"kp_hi": True},
        learning_evidence=[ev1, ev2],
        repetition_states={"kp_hi": st_hi},
    )
    store.save(prog)

    pq = PendingQuestion(
        question_id="q_pre_corr",
        knowledge_point_id="kp_pre",
        module_id="M1",
        prompt="Compute 2+2",
        question_type="short",
        expected_answer="4",
        source_evidence={"verified": True},
    )
    service.register_question("pen_correct_book", pq)
    service.grade_interaction("pen_correct_book", answer="999", question_id="q_pre_corr", scheduler=sched)

    after_fail = store.load("pen_correct_book")
    s_penalized = after_fail.repetition_states["kp_hi"].stability
    assert s_penalized < s_before
    assert after_fail.review_decay_warnings.get("kp_hi") == 1

    # Bypass source_evidence validation only for this synthetic test question
    monkeypatch.setattr("deeptutor.learning.lesson_evidence.validate_evidence", lambda *a, **kw: None)

    # 1. Correct answer key 4 -> 5: user answer '999' is STILL incorrect -> penalty MUST stay intact!
    still_wrong, _ = service.repair_question(
        "pen_correct_book",
        "q_pre_corr",
        action="correct",
        expected_answer="5",
        reason="key refined but answer still wrong",
        scheduler=sched,
    )
    assert math.isclose(still_wrong.repetition_states["kp_hi"].stability, s_penalized, rel_tol=1e-6)
    assert still_wrong.review_decay_warnings.get("kp_hi") == 1
    hi_evs_mid = [e for e in still_wrong.learning_evidence if e.knowledge_point_id == "kp_hi"]
    rep_mid = sched.replay(KnowledgeType.CONCEPT, hi_evs_mid)
    assert math.isclose(rep_mid.stability, still_wrong.repetition_states["kp_hi"].stability, rel_tol=1e-6)
    assert math.isclose(rep_mid.next_review_at, still_wrong.repetition_states["kp_hi"].next_review_at, rel_tol=1e-6)

    # 2. Correct answer key to '999': verdict flips False -> True -> penalty & warning cleanly revoked!
    flipped_ok, _ = service.repair_question(
        "pen_correct_book",
        "q_pre_corr",
        action="correct",
        expected_answer="999",
        reason="grading key fixed to match learner answer",
        scheduler=sched,
    )
    assert math.isclose(flipped_ok.repetition_states["kp_hi"].stability, s_before, rel_tol=1e-6)
    assert math.isclose(flipped_ok.repetition_states["kp_hi"].next_review_at, due_before, rel_tol=1e-6)
    assert flipped_ok.review_decay_warnings.get("kp_hi", 0) == 0


def test_scheduler_acl_fail_closed_and_minimal_notebook_schema() -> None:
    """Regression: _fetch_eligible_review_cards fails closed when notebook_entries is missing
    or lacks material_id, and supports minimal (id, material_id) schemas without crashing."""
    base_dt = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)  # Monday
    now_ts = base_dt.timestamp()
    sat_due = (base_dt + timedelta(days=5)).timestamp()  # Saturday
    last_rev = (base_dt - timedelta(days=15)).timestamp()

    # 1. Missing notebook_entries table -> fail-closed under any non-None allowed_material_ids
    conn_no_nb = sqlite3.connect(":memory:")
    conn_no_nb.execute(
        "CREATE TABLE practice_review_state ("
        "entry_id INTEGER PRIMARY KEY, due_at REAL, interval_days REAL, stability REAL, "
        "difficulty REAL, card_state TEXT, review_count INTEGER, last_review_at REAL, version INTEGER)"
    )
    conn_no_nb.execute(
        "INSERT INTO practice_review_state VALUES (1, ?, 20.0, 20.0, 5.0, 'review', 3, ?, 1)",
        (sat_due, last_rev),
    )
    conn_no_nb.execute(
        "INSERT INTO practice_review_state VALUES (2, ?, 20.0, 20.0, 5.0, 'review', 3, ?, 1)",
        (sat_due, last_rev),
    )
    disp_closed = disperse_siblings_in_db(
        conn_no_nb,
        now=now_ts,
        sibling_groups={"g1": [1, 2]},
        allowed_material_ids={"mat_A"},
    )
    assert disp_closed["cards_evaluated"] == 0
    assert disp_closed["groups_processed"] == 0
    assert disp_closed["moved_count"] == 0

    ed_closed = apply_easy_days_in_db(
        conn_no_nb,
        easy_days_weights=[1, 1, 1, 1, 1, 0.0, 0.0],
        now=now_ts,
        allowed_material_ids={"mat_A"},
    )
    assert ed_closed["evaluated_count"] == 0
    assert ed_closed["rescheduled_count"] == 0

    brk_closed = schedule_break_in_db(
        conn_no_nb,
        break_days=2,
        spread_days=4,
        break_start_date=date(2026, 6, 6),
        now=now_ts,
        allowed_material_ids=set(),
    )
    assert brk_closed["total_break_cards"] == 0
    assert brk_closed["migrated_count"] == 0
    # Unrestricted (allowed_material_ids=None) still sees the cards
    disp_open = disperse_siblings_in_db(
        conn_no_nb,
        now=now_ts,
        sibling_groups={"g1": [1, 2]},
        dry_run=True,
        allowed_material_ids=None,
    )
    assert disp_open["cards_evaluated"] == 2
    conn_no_nb.close()

    # 2. notebook_entries exists WITHOUT material_id column -> fail-closed
    conn_no_mat = sqlite3.connect(":memory:")
    conn_no_mat.execute("CREATE TABLE notebook_entries (id INTEGER PRIMARY KEY, question TEXT)")
    conn_no_mat.execute(
        "CREATE TABLE practice_review_state ("
        "entry_id INTEGER PRIMARY KEY, due_at REAL, interval_days REAL, stability REAL, "
        "difficulty REAL, card_state TEXT, review_count INTEGER, last_review_at REAL, version INTEGER)"
    )
    conn_no_mat.execute("INSERT INTO notebook_entries VALUES (1, 'Q1')")
    conn_no_mat.execute("INSERT INTO notebook_entries VALUES (2, 'Q2')")
    conn_no_mat.execute(
        "INSERT INTO practice_review_state VALUES (1, ?, 20.0, 20.0, 5.0, 'review', 3, ?, 1)",
        (sat_due, last_rev),
    )
    conn_no_mat.execute(
        "INSERT INTO practice_review_state VALUES (2, ?, 20.0, 20.0, 5.0, 'review', 3, ?, 1)",
        (sat_due, last_rev),
    )
    assert (
        apply_easy_days_in_db(
            conn_no_mat,
            easy_days_weights=[1, 1, 1, 1, 1, 0.0, 0.0],
            now=now_ts,
            allowed_material_ids={"mat_A"},
        )["evaluated_count"]
        == 0
    )
    assert (
        disperse_siblings_in_db(
            conn_no_mat,
            now=now_ts,
            sibling_groups={"g1": [1, 2]},
            allowed_material_ids=set(),
        )["cards_evaluated"]
        == 0
    )
    conn_no_mat.close()

    # 3. Minimal notebook_entries (id, material_id) without origin_type/origin_ref
    #    must filter accurately without sqlite3.OperationalError
    for extra_col_ddl, extra_val_sql in (
        ("", ""),
        (", origin_type TEXT", ", 'reading'"),
    ):
        conn_min = sqlite3.connect(":memory:")
        conn_min.execute(
            f"CREATE TABLE notebook_entries (id INTEGER PRIMARY KEY, material_id TEXT{extra_col_ddl})"
        )
        conn_min.execute(
            "CREATE TABLE practice_review_state ("
            "entry_id INTEGER PRIMARY KEY, due_at REAL, interval_days REAL, stability REAL, "
            "difficulty REAL, card_state TEXT, review_count INTEGER, last_review_at REAL, version INTEGER)"
        )
        # Entries: 1,2 -> mat_A; 3,4 -> mat_B; 5 -> unbound (''); 6 -> orphaned (not in notebook_entries)
        for eid, mid in ((1, "mat_A"), (2, "mat_A"), (3, "mat_B"), (4, "mat_B"), (5, "")):
            conn_min.execute(
                f"INSERT INTO notebook_entries VALUES ({eid}, '{mid}'{extra_val_sql})"
            )
        for eid in range(1, 7):
            conn_min.execute(
                "INSERT INTO practice_review_state VALUES (?, ?, 20.0, 20.0, 5.0, 'review', 3, ?, 1)",
                (eid, sat_due, last_rev),
            )

        ed_a = apply_easy_days_in_db(
            conn_min,
            easy_days_weights=[1, 1, 1, 1, 1, 0.0, 0.0],
            now=now_ts,
            dry_run=True,
            allowed_material_ids={"mat_A"},
        )
        assert ed_a["evaluated_count"] == 3  # entries 1, 2 (mat_A) + 5 (unbound)
        assert set(ed_a["assignments"].keys()) == {1, 2, 5}

        ed_empty = apply_easy_days_in_db(
            conn_min,
            easy_days_weights=[1, 1, 1, 1, 1, 0.0, 0.0],
            now=now_ts,
            dry_run=True,
            allowed_material_ids=set(),
        )
        assert ed_empty["evaluated_count"] == 1  # only unbound entry 5
        assert set(ed_empty["assignments"].keys()) == {5}

        disp_a = disperse_siblings_in_db(
            conn_min,
            now=now_ts,
            sibling_groups={"g_a": [1, 2], "g_b": [3, 4], "g_orphan": [5, 6]},
            allowed_material_ids={"mat_A"},
        )
        assert disp_a["groups_processed"] == 1
        assert disp_a["cards_evaluated"] == 2
        assert list(disp_a["groups"].keys()) == ["g_a"]
        # mat_B & orphan rows untouched in DB
        untouched = conn_min.execute(
            "SELECT entry_id, due_at FROM practice_review_state WHERE entry_id IN (3, 4, 6)"
        ).fetchall()
        assert all(row[1] == sat_due for row in untouched)

        brk_a = schedule_break_in_db(
            conn_min,
            break_days=2,
            spread_days=4,
            break_start_date=date(2026, 6, 6),
            now=now_ts,
            dry_run=True,
            allowed_material_ids={"mat_A"},
        )
        assert set(brk_a["assignments"].keys()).issubset({1, 2, 5})
        assert not (set(brk_a["assignments"].keys()) & {3, 4, 6})
        conn_min.close()


def test_hard_misuse_minimal_notebook_schema_acl_and_fail_closed() -> None:
    """Regression: detect_hard_misuse_drift & remedy_hard_misuse_range work on minimal
    notebook_entries (id, material_id) without origin_type/origin_ref and fail closed
    when notebook_entries lacks material_id or is absent."""
    now_ts = 1_760_000_000.0

    # 1. Minimal notebook_entries (id, material_id) without origin_type/origin_ref
    for extra_col_ddl, extra_val_sql in (
        ("", ""),
        (", origin_type TEXT", ", 'reading'"),
    ):
        conn = sqlite3.connect(":memory:")
        conn.execute(
            f"CREATE TABLE notebook_entries (id INTEGER PRIMARY KEY, material_id TEXT{extra_col_ddl})"
        )
        conn.execute(
            "CREATE TABLE practice_review_events ("
            "request_id TEXT PRIMARY KEY, entry_id INTEGER, rating TEXT, reviewed_at REAL, "
            "outcome_json TEXT, hint_level_used INTEGER, answer_revealed INTEGER, undone_at REAL, is_cram INTEGER)"
        )
        conn.execute(f"INSERT INTO notebook_entries VALUES (1, 'mat_A'{extra_val_sql})")
        conn.execute(f"INSERT INTO notebook_entries VALUES (2, 'mat_B'{extra_val_sql})")
        conn.execute(f"INSERT INTO notebook_entries VALUES (3, ''{extra_val_sql})")
        # 20 hard-misuse events on mat_A (entry 1), 20 on mat_B (entry 2), 2 unbound (entry 3), 5 orphaned (entry 99)
        idx = 0
        for eid, n_ev in ((1, 20), (2, 20), (3, 2), (99, 5)):
            for j in range(n_ev):
                idx += 1
                is_hard = j < max(1, n_ev // 2)
                rating = "hard" if is_hard else "good"
                outcome = json.dumps({"rating": rating, "correct": not is_hard})
                conn.execute(
                    "INSERT INTO practice_review_events VALUES (?, ?, ?, ?, ?, 0, 0, NULL, 0)",
                    (f"req_{idx}", eid, rating, now_ts - (100 - idx) * 3600.0, outcome),
                )

        drift_a = detect_hard_misuse_drift(conn, min_reviews=10, allowed_material_ids={"mat_A"})
        assert drift_a["total_reviews"] == 22  # 20 mat_A + 2 unbound; excludes 20 mat_B & 5 orphans
        assert drift_a["detected"] is True

        drift_empty = detect_hard_misuse_drift(conn, min_reviews=10, allowed_material_ids=set())
        assert drift_empty["total_reviews"] == 2  # only unbound entry 3

        rem_a = remedy_hard_misuse_range(
            conn,
            start_ts=now_ts - 200 * 3600.0,
            end_ts=now_ts,
            allowed_material_ids={"mat_A"},
        )
        assert rem_a["affected_event_count"] == 11  # 10 mat_A + 1 unbound
        assert set(rem_a["affected_entry_ids"]) == {1, 3}
        # mat_B & orphan hard rows strictly untouched
        mat_b_hard = conn.execute(
            "SELECT COUNT(*) FROM practice_review_events WHERE entry_id = 2 AND rating = 'hard'"
        ).fetchone()[0]
        orphan_hard = conn.execute(
            "SELECT COUNT(*) FROM practice_review_events WHERE entry_id = 99 AND rating = 'hard'"
        ).fetchone()[0]
        assert mat_b_hard == 10
        assert orphan_hard == 2

        undone = undo_hard_misuse_remedy(conn, rem_a["batch_id"])
        assert undone["ok"] is True and undone["restored_event_count"] == 11
        conn.close()

    # 2. notebook_entries exists WITHOUT material_id -> fail closed (0 events, 0 mutations)
    conn_nomat = sqlite3.connect(":memory:")
    conn_nomat.execute("CREATE TABLE notebook_entries (id INTEGER PRIMARY KEY, question TEXT)")
    conn_nomat.execute(
        "CREATE TABLE practice_review_events ("
        "request_id TEXT PRIMARY KEY, entry_id INTEGER, rating TEXT, reviewed_at REAL, "
        "outcome_json TEXT, hint_level_used INTEGER, answer_revealed INTEGER, undone_at REAL, is_cram INTEGER)"
    )
    conn_nomat.execute("INSERT INTO notebook_entries VALUES (1, 'Q1')")
    for i in range(15):
        conn_nomat.execute(
            "INSERT INTO practice_review_events VALUES (?, 1, 'hard', ?, '{\"correct\": false}', 0, 0, NULL, 0)",
            (f"r_{i}", now_ts - (20 - i) * DAY),
        )
    drift_closed = detect_hard_misuse_drift(conn_nomat, min_reviews=5, allowed_material_ids={"mat_A"})
    assert drift_closed["total_reviews"] == 0 and drift_closed["detected"] is False
    rem_closed = remedy_hard_misuse_range(
        conn_nomat, start_ts=now_ts - 30 * DAY, end_ts=now_ts, allowed_material_ids={"mat_A"}
    )
    assert rem_closed["affected_event_count"] == 0
    assert (
        conn_nomat.execute(
            "SELECT COUNT(*) FROM practice_review_events WHERE rating = 'hard'"
        ).fetchone()[0]
        == 15
    )
    conn_nomat.close()

    # 3. Missing notebook_entries table -> fail closed under non-None allowed_material_ids
    conn_nonb = sqlite3.connect(":memory:")
    conn_nonb.execute(
        "CREATE TABLE practice_review_events ("
        "request_id TEXT PRIMARY KEY, entry_id INTEGER, rating TEXT, reviewed_at REAL, "
        "outcome_json TEXT, hint_level_used INTEGER, answer_revealed INTEGER, undone_at REAL, is_cram INTEGER)"
    )
    conn_nonb.execute(
        "INSERT INTO practice_review_events VALUES ('r1', 1, 'hard', ?, '{\"correct\": false}', 0, 0, NULL, 0)",
        (now_ts - DAY,),
    )
    assert detect_hard_misuse_drift(conn_nonb, min_reviews=1, allowed_material_ids={"mat_A"})["total_reviews"] == 0
    assert (
        remedy_hard_misuse_range(
            conn_nonb, start_ts=now_ts - 2 * DAY, end_ts=now_ts, allowed_material_ids=set()
        )["affected_event_count"]
        == 0
    )
    conn_nonb.close()


def test_plan_easy_days_schedule_deduplicates_card_ids() -> None:
    """Regression: duplicate entry_id / card_id items must not be double-counted in
    evaluated_count, daily histograms, or rescheduled_count."""
    base_dt = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)  # Monday
    now_ts = base_dt.timestamp()
    sat_due = (base_dt + timedelta(days=5)).timestamp()  # Saturday
    last_rev = (base_dt - timedelta(days=15)).timestamp()

    # 1. Two identical movable entry_id cards
    dup_card = {
        "entry_id": 101,
        "due_at": sat_due,
        "last_review_at": last_rev,
        "interval_days": 20.0,
        "stability": 20.0,
    }
    plan = plan_easy_days_schedule(
        [dup_card, dict(dup_card)],
        easy_days_weights=[1, 1, 1, 1, 1, 0.0, 0.0],
        now=now_ts,
        timezone="UTC",
    )
    assert plan["evaluated_count"] == 1
    assert len(plan["assignments"]) == 1
    assert sum(plan["before_per_day"].values()) == 1
    assert sum(plan["after_per_day"].values()) == 1
    assert plan["before_easy_day_total"] == 1
    assert plan["after_easy_day_total"] == 0
    assert plan["rescheduled_count"] == 1

    # 2. Duplicate card_id with entry_id=None + falsy entry_id=0 + distinct card_id
    cards = [
        {"entry_id": None, "card_id": "c_dup", "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0},
        {"entry_id": None, "card_id": "c_dup", "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0},
        {"entry_id": None, "card_id": "c_other", "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0},
        {"entry_id": 0, "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0},
        {"entry_id": 0, "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0},
    ]
    plan2 = plan_easy_days_schedule(
        cards,
        easy_days_weights=[1, 1, 1, 1, 1, 0.0, 0.0],
        now=now_ts,
        timezone="UTC",
    )
    assert plan2["evaluated_count"] == 3
    assert set(plan2["assignments"].keys()) == {"c_dup", "c_other", 0}
    assert sum(plan2["before_per_day"].values()) == 3
    assert sum(plan2["after_per_day"].values()) == 3
    assert plan2["rescheduled_count"] == 3


def test_scheduler_missing_due_at_identity_collisions_suspended_and_postpone_clamp() -> None:
    """Regression: missing due_at must not compute Year-3995 ordinal timestamps; anonymous card
    fallback indices and blank string entry_ids must never collide with explicit IDs; suspended
    cards must be ignored by disperse_sibling_group; postpone break spread must never land in the past."""
    base_dt = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)  # Monday
    now_ts = base_dt.timestamp()
    sat_due = (base_dt + timedelta(days=5)).timestamp()
    last_rev = (base_dt - timedelta(days=15)).timestamp()

    # 1. Missing due_at defaults cleanly to today_ord (no OSError / Year-3995)
    today_ord = date(2026, 6, 1).toordinal()
    due_rng, _, cur_ord = compute_sibling_due_range(
        {"entry_id": 1, "stability": 20.0},
        today_ord=today_ord,
        zone=ZoneInfo("UTC"),
    )
    assert cur_ord == today_ord
    assert due_rng[0] <= due_rng[1]

    # 2. Explicit ID vs positional fallback_idx collision (both orders) + blank string entry_id
    c_exp = {"entry_id": 1, "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0}
    c_anon = {"due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0}
    c_zero = {"entry_id": 0, "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0}
    c_blank1 = {"entry_id": "", "card_id": "k1", "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0}
    c_blank2 = {"entry_id": "   ", "card_id": "k2", "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0}

    ed1 = plan_easy_days_schedule([c_exp, c_anon], easy_days_weights=[1, 1, 1, 1, 1, 0, 0], now=now_ts)
    assert ed1["evaluated_count"] == 2 and len(ed1["assignments"]) == 2
    ed2 = plan_easy_days_schedule([c_anon, c_zero], easy_days_weights=[1, 1, 1, 1, 1, 0, 0], now=now_ts)
    assert ed2["evaluated_count"] == 2 and 0 in ed2["assignments"]
    ed3 = plan_easy_days_schedule([c_blank1, c_blank2], easy_days_weights=[1, 1, 1, 1, 1, 0, 0], now=now_ts)
    assert ed3["evaluated_count"] == 2 and set(ed3["assignments"].keys()) == {"k1", "k2"}

    disp_mix = disperse_sibling_group([c_exp, c_anon], now=now_ts)
    assert disp_mix["card_count"] == 2 and len(disp_mix["assignments"]) == 2
    brk_mix = plan_schedule_break(
        [c_exp, c_anon], break_days=2, spread_days=4, break_start_date=date(2026, 6, 6), now=now_ts
    )
    assert brk_mix["total_break_cards"] == 2 and brk_mix["migrated_count"] == 2

    # 3. disperse_sibling_group ignores suspended cards
    disp_susp = disperse_sibling_group(
        [
            {"entry_id": 1, "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0, "suspended": False},
            {"entry_id": 2, "due_at": sat_due, "last_review_at": last_rev, "interval_days": 20.0, "stability": 20.0, "suspended": True},
        ],
        now=now_ts,
    )
    assert disp_susp["card_count"] == 1 and disp_susp["moved_count"] == 0 and disp_susp["assignments"] == {}

    # 4. Postpone break clamps spread_start_date to today (never schedules into the past)
    past_break_card = {
        "entry_id": 1,
        "due_at": (base_dt - timedelta(days=4)).timestamp(),
        "last_review_at": (base_dt - timedelta(days=20)).timestamp(),
        "interval_days": 16.0,
        "stability": 16.0,
    }
    brk_post = plan_schedule_break(
        [past_break_card],
        break_days=2,
        spread_days=7,
        break_start_date=date(2026, 5, 27),
        direction="postpone",
        now=now_ts,
    )
    assert brk_post["spread_start_date"] == "2026-06-01"
    assert brk_post["card_moves"][0]["new_due_date"] >= "2026-06-01"


def test_ambient_acl_uppercase_sqlite_cog_leak_and_conflict_force_undo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: enforce ambient assigned_reading_material_ids() across all DB entrypoints,
    handle uppercase SQLite column names & whitespace-padded frozensets, block unbackfilled
    cognitive_evidence_log leaks & fire_credit mutation, preserve edited NULL outcome_json,
    and allow force=True undo recovery after conflicted force=False undo."""
    base_dt = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
    now_ts = base_dt.timestamp()
    sat_due = (base_dt + timedelta(days=5)).timestamp()
    last_rev = (base_dt - timedelta(days=15)).timestamp()

    # 1. Uppercase SQLite columns + whitespace-padded frozenset + ambient learner ACL intersection
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE notebook_entries (ID INTEGER PRIMARY KEY, MATERIAL_ID TEXT)")
    conn.execute(
        "CREATE TABLE practice_review_state ("
        "ENTRY_ID INTEGER PRIMARY KEY, DUE_AT REAL, INTERVAL_DAYS REAL, STABILITY REAL, "
        "DIFFICULTY REAL, CARD_STATE TEXT, REVIEW_COUNT INTEGER, LAST_REVIEW_AT REAL, VERSION INTEGER)"
    )
    conn.execute(
        "CREATE TABLE practice_review_events ("
        "REQUEST_ID TEXT PRIMARY KEY, ENTRY_ID INTEGER, RATING TEXT, REVIEWED_AT REAL, "
        "OUTCOME_JSON TEXT, HINT_LEVEL_USED INTEGER, ANSWER_REVEALED INTEGER, UNDONE_AT REAL, IS_CRAM INTEGER)"
    )
    conn.execute("INSERT INTO notebook_entries VALUES (1, 'mat_A'), (2, 'mat_B')")
    conn.execute("INSERT INTO practice_review_state VALUES (1, ?, 20, 20, 5, 'review', 2, ?, 1)", (sat_due, last_rev))
    conn.execute("INSERT INTO practice_review_state VALUES (2, ?, 20, 20, 5, 'review', 2, ?, 1)", (sat_due, last_rev))
    conn.execute("INSERT INTO practice_review_events VALUES ('ra', 1, 'hard', ?, '{\"correct\": false}', 0, 0, NULL, 0)", (now_ts - DAY,))
    conn.execute("INSERT INTO practice_review_events VALUES ('rb', 2, 'hard', ?, '{\"correct\": false}', 0, 0, NULL, 0)", (now_ts - DAY,))

    # Direct call with uppercase schema + whitespace-padded frozenset
    ed_uc = apply_easy_days_in_db(
        conn,
        easy_days_weights=[1, 1, 1, 1, 1, 0, 0],
        now=now_ts,
        dry_run=True,
        allowed_material_ids=frozenset({" mat_A "}),
    )
    assert ed_uc["evaluated_count"] == 1

    # Ambient learner policy restricts to mat_A even when caller omits or widens allowed_material_ids
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: {"mat_A"},
    )
    assert apply_easy_days_in_db(conn, easy_days_weights=[1, 1, 1, 1, 1, 0, 0], now=now_ts, dry_run=True)["evaluated_count"] == 1
    assert apply_easy_days_in_db(
        conn, easy_days_weights=[1, 1, 1, 1, 1, 0, 0], now=now_ts, dry_run=True, allowed_material_ids={"mat_A", "mat_B"}
    )["evaluated_count"] == 1
    assert disperse_siblings_in_db(conn, now=now_ts, sibling_groups={"g": [1, 2]}, dry_run=True)["cards_evaluated"] == 0
    assert schedule_break_in_db(
        conn, break_days=2, spread_days=4, break_start_date=date(2026, 6, 6), now=now_ts, dry_run=True
    )["total_break_cards"] == 1
    assert detect_hard_misuse_drift(conn, min_reviews=1)["total_reviews"] == 1
    assert remedy_hard_misuse_range(conn, start_ts=now_ts - 2 * DAY, end_ts=now_ts, dry_run=True)["affected_event_count"] == 1
    monkeypatch.undo()
    conn.close()

    # 2. cognitive_evidence_log: unbackfilled material_id="" denied via notebook_entries,
    #    trimmed material_id matched, orphan entry_id denied, fire_credit skipped
    conn_cog = sqlite3.connect(":memory:")
    conn_cog.execute("CREATE TABLE notebook_entries (id INTEGER PRIMARY KEY, material_id TEXT)")
    conn_cog.execute("INSERT INTO notebook_entries VALUES (1, ''), (2, 'mat_B'), (3, 'mat_A')")
    conn_cog.execute(
        "CREATE TABLE cognitive_evidence_log ("
        "event_id TEXT PRIMARY KEY, entry_id INTEGER, material_id TEXT, event_kind TEXT, "
        "fsrs_rating INTEGER, is_correct INTEGER, observed_at REAL, voided_at REAL)"
    )
    conn_cog.execute("INSERT INTO cognitive_evidence_log VALUES ('e_denied', 2, '', 'fsrs_review', 2, 1, ?, NULL)", (now_ts - DAY,))
    conn_cog.execute("INSERT INTO cognitive_evidence_log VALUES ('e_personal', 1, '', 'fsrs_review', 2, 1, ?, NULL)", (now_ts - DAY,))
    conn_cog.execute("INSERT INTO cognitive_evidence_log VALUES ('e_trim', 3, ' mat_A ', 'fsrs_review', 2, 1, ?, NULL)", (now_ts - DAY,))
    conn_cog.execute("INSERT INTO cognitive_evidence_log VALUES ('e_fire', 3, 'mat_A', 'fire_credit', 2, 1, ?, NULL)", (now_ts - DAY,))
    conn_cog.execute("INSERT INTO cognitive_evidence_log VALUES ('e_orphan', 999, '', 'fsrs_review', 2, 1, ?, NULL)", (now_ts - DAY,))
    assert detect_hard_misuse_drift(conn_cog, min_reviews=1, allowed_material_ids={"mat_A"})["total_reviews"] == 2
    rm_cog = remedy_hard_misuse_range(conn_cog, start_ts=now_ts - 2 * DAY, end_ts=now_ts, allowed_material_ids={"mat_A"})
    assert rm_cog["affected_cognition_count"] == 2
    assert conn_cog.execute("SELECT fsrs_rating FROM cognitive_evidence_log WHERE event_id = 'e_denied'").fetchone()[0] == 2
    assert conn_cog.execute("SELECT fsrs_rating FROM cognitive_evidence_log WHERE event_id = 'e_fire'").fetchone()[0] == 2
    assert conn_cog.execute("SELECT fsrs_rating FROM cognitive_evidence_log WHERE event_id = 'e_orphan'").fetchone()[0] == 2
    conn_cog.close()

    # 3. undo_hard_misuse_remedy: NULL outcome_json edit conflict + force=True recovery (full & partial)
    conn_u = sqlite3.connect(":memory:")
    conn_u.execute(
        "CREATE TABLE practice_review_events ("
        "request_id TEXT PRIMARY KEY, entry_id INTEGER, rating TEXT, reviewed_at REAL, "
        "outcome_json TEXT, undone_at REAL, is_cram INTEGER)"
    )
    conn_u.execute("INSERT INTO practice_review_events VALUES ('r1', 1, 'hard', ?, NULL, NULL, 0)", (now_ts - DAY,))
    b1 = remedy_hard_misuse_range(conn_u, start_ts=now_ts - 2 * DAY, end_ts=now_ts)
    conn_u.execute("UPDATE practice_review_events SET outcome_json = '{\"edited\":true}' WHERE request_id = 'r1'")
    u_safe = undo_hard_misuse_remedy(conn_u, b1["batch_id"], force=False)
    assert u_safe["restored_event_count"] == 0 and u_safe["skipped_conflict_count"] == 1
    assert u_safe["undone_at"] is None
    assert conn_u.execute("SELECT rating, outcome_json FROM practice_review_events WHERE request_id = 'r1'").fetchone() == (
        "again",
        '{"edited":true}',
    )
    u_force = undo_hard_misuse_remedy(conn_u, b1["batch_id"], force=True)
    assert u_force["already_undone"] is False and u_force["restored_event_count"] == 1 and u_force["undone_at"] is not None
    assert conn_u.execute("SELECT rating, outcome_json FROM practice_review_events WHERE request_id = 'r1'").fetchone() == ("hard", None)
    assert undo_hard_misuse_remedy(conn_u, b1["batch_id"], force=True)["already_undone"] is True

    # Partial conflict: force=True restores ONLY the previously skipped row
    conn_u.execute("INSERT INTO practice_review_events VALUES ('r2', 1, 'hard', ?, '{}', NULL, 0)", (now_ts - DAY,))
    b2 = remedy_hard_misuse_range(conn_u, start_ts=now_ts - 2 * DAY, end_ts=now_ts)
    conn_u.execute("UPDATE practice_review_events SET rating = 'good' WHERE request_id = 'r2'")
    u_part = undo_hard_misuse_remedy(conn_u, b2["batch_id"], force=False)
    assert u_part["restored_event_count"] == 1 and u_part["skipped_conflict_count"] == 1
    conn_u.execute("UPDATE practice_review_events SET rating = 'easy' WHERE request_id = 'r1'")
    u_part_force = undo_hard_misuse_remedy(conn_u, b2["batch_id"], force=True)
    assert u_part_force["already_undone"] is False and u_part_force["restored_event_count"] == 1
    assert conn_u.execute("SELECT rating FROM practice_review_events WHERE request_id = 'r1'").fetchone()[0] == "easy"
    assert conn_u.execute("SELECT rating FROM practice_review_events WHERE request_id = 'r2'").fetchone()[0] == "hard"
    assert undo_hard_misuse_remedy(conn_u, b2["batch_id"], force=True)["already_undone"] is True
    conn_u.close()


def test_fire_warning_revocation_ignores_penalties_superseded_by_explicit_pass() -> None:
    """Regression: revoking a recent FIRe penalty after an earlier explicit pass must clear
    the amber decay warning instead of keeping it alive via pre-pass historical penalties."""
    now_ts = 1_760_000_000.0
    prog = LearningProgress(book_id="b_warn_pass", book_title="WarnPass")
    prog.review_decay_warnings["kp_hi"] = 1
    prog.learning_evidence = [
        LearningEvidence(
            evidence_id="p_old",
            question_id="q_old",
            knowledge_point_id="kp_hi",
            timestamp=now_ts - 10 * DAY,
            source="fire_implicit",
            assessment_type="review",
            result="incorrect",
            quality=0.0,
            fire_source_question_id="q_old",
            fire_source_kp_id="kp_lo",
            fire_gamma=-0.22,
            fire_hop=1,
            visual_context={"fire_direction": "penalty_trickle_up", "raised_decay_warning": True},
        ),
        LearningEvidence(
            evidence_id="exp_pass",
            question_id="q_pass",
            knowledge_point_id="kp_hi",
            timestamp=now_ts - 5 * DAY,
            source="quiz",
            assessment_type="review",
            result="correct",
            quality=0.9,
        ),
        LearningEvidence(
            evidence_id="p_new",
            question_id="q_new",
            knowledge_point_id="kp_hi",
            timestamp=now_ts - DAY,
            source="fire_implicit",
            assessment_type="review",
            result="incorrect",
            quality=0.0,
            fire_source_question_id="q_new",
            fire_source_kp_id="kp_lo",
            fire_gamma=-0.22,
            fire_hop=1,
            visual_context={"fire_direction": "penalty_trickle_up", "raised_decay_warning": True},
        ),
    ]
    _revoke_fire_evidence_for_question(prog, "q_new")
    assert "kp_hi" not in prog.review_decay_warnings

    # Non-finite difficulty explicitly blocked by circuit breaker
    sched = FSRSScheduler()
    st_nan = RepetitionState(
        stability=10.0,
        difficulty=0.3,
        review_count=2,
        last_review_at=now_ts - DAY,
        next_review_at=now_ts + 9 * DAY,
    )
    st_nan.difficulty = float("nan")
    assert should_block_fire_implicit_credit(st_nan, prog, "kp_hi", sched, now=now_ts) == (
        True,
        "high_difficulty_circuit_breaker",
        0.0,
    )




