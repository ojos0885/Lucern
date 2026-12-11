"""Tests for 4D confidence, 1PL BKT, hint evidence, 5-state mastery, interleaving & folded queue filtering."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sqlite3
import time

import pytest

from deeptutor.learning import storage as learning_storage
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    RepetitionState,
    ReviewTask,
)
from deeptutor.services.practice.daily_session import (
    _interleave_entries_by_kc,
    prepare_daily_learning_session,
)
from deeptutor.services.practice.learner_model import (
    _bkt_step,
    _compute_kc_confidence_safe,
    compute_kc_mastery_states,
    get_unified_today_queue,
)
from deeptutor.services.practice.scheduler import DAY
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_4d_confidence_monotonic_and_zero_deadzone() -> None:
    low = _compute_kc_confidence_safe(
        p_known=0.25,
        elapsed_days=30.0,
        stability_days=2.0,
        verified_attempts=0,
        assisted_attempts=1,
        cbm_brier=0.8,
        overconfident_rate=0.5,
        recent_lapses=2,
    )
    mid = _compute_kc_confidence_safe(
        p_known=0.72,
        elapsed_days=3.0,
        stability_days=8.0,
        verified_attempts=2,
        assisted_attempts=0,
        cbm_brier=0.15,
        overconfident_rate=0.0,
        recent_lapses=0,
    )
    high = _compute_kc_confidence_safe(
        p_known=0.95,
        elapsed_days=1.0,
        stability_days=20.0,
        verified_attempts=4,
        assisted_attempts=0,
        delayed_verified=True,
        cbm_brier=0.02,
        overconfident_rate=0.0,
        recent_lapses=0,
    )
    assert 0.0 <= low["confidence"] < mid["confidence"] < high["confidence"] <= 1.0
    assert low["confidence_tier"] == "low"
    assert high["confidence_tier"] == "high"
    # Freshness strictly follows R(t, S): longer elapsed_days lowers confidence smoothly
    stale = _compute_kc_confidence_safe(
        p_known=0.95,
        elapsed_days=25.0,
        stability_days=20.0,
        verified_attempts=4,
        delayed_verified=True,
    )
    assert stale["confidence"] < high["confidence"]
    assert stale["factors"]["f_fresh"] < high["factors"]["f_fresh"]


def test_1pl_bkt_step_monotonic_and_safely_clamped() -> None:
    # Harder item (b > 0) gives larger posterior credit on correct=True & softer penalty on correct=False
    p_easy_ok = _bkt_step(
        0.5,
        correct=True,
        elapsed_days=0.0,
        stability_days=2.0,
        is_generative=False,
        difficulty_b=-1.5,
    )
    p_mid_ok = _bkt_step(
        0.5,
        correct=True,
        elapsed_days=0.0,
        stability_days=2.0,
        is_generative=False,
        difficulty_b=0.0,
    )
    p_hard_ok = _bkt_step(
        0.5,
        correct=True,
        elapsed_days=0.0,
        stability_days=2.0,
        is_generative=False,
        difficulty_b=1.5,
    )
    assert p_easy_ok < p_mid_ok < p_hard_ok

    p_easy_miss = _bkt_step(
        0.7,
        correct=False,
        elapsed_days=0.0,
        stability_days=2.0,
        is_generative=False,
        difficulty_b=-1.5,
    )
    p_hard_miss = _bkt_step(
        0.7,
        correct=False,
        elapsed_days=0.0,
        stability_days=2.0,
        is_generative=False,
        difficulty_b=1.5,
    )
    assert p_easy_miss < p_hard_miss

    # Extreme difficulty still remains bounded in (0.02, 0.995)
    p_ext = _bkt_step(
        0.5,
        correct=True,
        elapsed_days=0.0,
        stability_days=2.0,
        is_generative=True,
        difficulty_b=10.0,
    )
    assert 0.02 <= p_ext <= 0.995


def test_hint_first_class_evidence_and_five_state_mastery_tiers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    store = SQLiteSessionStore(db_path=tmp_path / "bkt_5state.db")

    async def _seed() -> dict[str, int]:
        await store.ensure_notebook_session("sess_5s", "Five State")
        await store.upsert_notebook_entries(
            "sess_5s",
            [
                {
                    "question_id": "q_unseen",
                    "question": "Unseen",
                    "correct_answer": "1",
                    "question_type": "fill_blank",
                    "knowledge_point_id": "kc_unseen",
                },
                {
                    "question_id": "q_hinted",
                    "question": "Hinted",
                    "correct_answer": "1",
                    "question_type": "fill_blank",
                    "knowledge_point_id": "kc_hinted_only",
                },
                {
                    "question_id": "q_prov",
                    "question": "Provisional",
                    "correct_answer": "1",
                    "question_type": "fill_blank",
                    "knowledge_point_id": "kc_prov",
                },
                {
                    "question_id": "q_ver",
                    "question": "Verified",
                    "correct_answer": "1",
                    "question_type": "fill_blank",
                    "knowledge_point_id": "kc_ver",
                },
            ],
        )
        out: dict[str, int] = {}
        for qid in ("q_unseen", "q_hinted", "q_prov", "q_ver"):
            row = await store.find_notebook_entry("sess_5s", qid)
            assert row is not None
            out[qid] = int(row["id"])
        return out

    eids = asyncio.run(_seed())
    now = 1_785_000_000.0

    with sqlite3.connect(store.db_path) as conn:
        initialize_practice(conn)
        # 1. kc_hinted_only: 3 hinted passes (correct=True, hint_level_used=1) -> blocks verified & mastery!
        for i in range(3):
            conn.execute(
                """INSERT INTO practice_review_events(
                    request_id, entry_id, rating, answer, reviewed_at, outcome_json, hint_level_used, answer_revealed
                ) VALUES (?, ?, 'good', '1', ?, ?, 1, 0)""",
                (f"h_{i}", eids["q_hinted"], now - (3 - i) * 3600, json.dumps({"correct": True})),
            )

        # 2. kc_prov: 3 unhinted passes within 1 day (stability < 14d, elapsed < 7d) -> provisional_mastered
        for i in range(3):
            conn.execute(
                """INSERT INTO practice_review_events(
                    request_id, entry_id, rating, answer, reviewed_at, outcome_json, prev_state_json, hint_level_used, answer_revealed
                ) VALUES (?, ?, 'good', '1', ?, ?, ?, 0, 0)""",
                (
                    f"p_{i}",
                    eids["q_prov"],
                    now - (2 - i) * 3600,
                    json.dumps({"correct": True}),
                    json.dumps({"interval_days": 3.0}),
                ),
            )

        # 3. kc_ver: unhinted passes spanning 10 days with stability >= 14d -> verified_mastered
        for i, dt in enumerate((now - 10 * DAY, now - 5 * DAY, now)):
            conn.execute(
                """INSERT INTO practice_review_events(
                    request_id, entry_id, rating, answer, reviewed_at, outcome_json, prev_state_json, hint_level_used, answer_revealed
                ) VALUES (?, ?, 'good', '1', ?, ?, ?, 0, 0)""",
                (
                    f"v_{i}",
                    eids["q_ver"],
                    dt,
                    json.dumps({"correct": True}),
                    json.dumps({"interval_days": 16.0 if i == 2 else 5.0}),
                ),
            )
        conn.execute(
            """INSERT OR REPLACE INTO practice_review_state(
                entry_id, is_mistake, first_wrong_at, due_at, interval_days, stability, review_count, last_review_at
            ) VALUES (?, 0, ?, ?, 16.0, 18.0, 3, ?)""",
            (eids["q_ver"], now - 10 * DAY, now + 16 * DAY, now),
        )
        conn.commit()

    states = compute_kc_mastery_states(store.db_path, now=now)
    from tests.cognition_assertions import persisted_kc

    k_unseen = persisted_kc(store.db_path, "kc_unseen")
    k_hinted = persisted_kc(store.db_path, "kc_hinted_only")
    k_prov = persisted_kc(store.db_path, "kc_prov")
    k_ver = persisted_kc(store.db_path, "kc_ver")

    assert states[k_unseen]["mastery_tier"] == "unseen"
    assert states[k_hinted]["assisted_attempts"] == 3
    assert states[k_hinted]["verified_attempts"] == 0
    assert states[k_hinted]["p_mastery"] <= 0.65
    assert states[k_hinted]["mastery_tier"] == "practiced_assisted"

    assert states[k_prov]["verified_attempts"] == 3
    assert states[k_prov]["p_mastery"] >= 0.85
    assert states[k_prov]["mastery_tier"] == "provisional_mastered"

    assert states[k_ver]["verified_attempts"] == 3
    assert states[k_ver]["mastery_tier"] == "verified_mastered"
    assert states[k_ver]["confidence"] > states[k_hinted]["confidence"]


def test_cross_module_interleaving_and_folded_queue_filtering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Cross-module interleaving (>= 3 KCs, >= 2 modules, zero adjacent same-KC/same-module runs)
    rows = []
    specs = [
        ("m1", "m1.k1", 5),
        ("m1", "m1.k2", 3),
        ("m2", "m2.k1", 3),
        ("m3", "m3.k1", 2),
    ]
    eid = 1
    for mod, kc, count in specs:
        for _ in range(count):
            rows.append({"entry": {"id": eid, "module_id": mod, "knowledge_point_id": kc}})
            eid += 1

    picked = _interleave_entries_by_kc(rows, 6)
    assert len(picked) == 6
    picked_kcs = [r["entry"]["knowledge_point_id"] for r in picked]
    picked_mods = [r["entry"]["module_id"] for r in picked]
    assert len(set(picked_kcs)) >= 3
    assert len(set(picked_mods)) >= 2
    assert all(picked_kcs[i] != picked_kcs[i + 1] for i in range(len(picked_kcs) - 1))
    assert all(picked_mods[i] != picked_mods[i + 1] for i in range(len(picked_mods) - 1))

    # 2. Folded-tier filtering in get_unified_today_queue & prepare_daily_learning_session
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    lstore = learning_storage.LearningStore(root=tmp_path / "learn")
    monkeypatch.setattr(learning_storage, "LearningStore", lambda *a, **k: lstore)

    now = 1_785_100_000.0
    prog = LearningProgress(
        book_id="fold_q_path",
        name="Folded Queue Path",
        atlas_subject_id="h_math",
        active_unfolded_tiers=["A"],
        folded_kc_ids=["h_math.m1.explicit_fold"],
        modules=[
            LearningModule(
                id="h_math.m0",
                name="M0 External",
                order=0,
                knowledge_points=[
                    KnowledgePoint(
                        id="j_math.m1.k1",
                        name="External M0",
                        type=KnowledgeType.CONCEPT,
                        module_id="h_math.m0",
                        subject_id="j_math",
                        tier="C",  # external prereq exempt from tier folding!
                    )
                ],
            ),
            LearningModule(
                id="h_math.m1",
                name="M1 Target",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="h_math.m1.k1",
                        name="Tier A Unfolded",
                        type=KnowledgeType.CONCEPT,
                        module_id="h_math.m1",
                        subject_id="h_math",
                        tier="A",
                    ),
                    KnowledgePoint(
                        id="h_math.m1.k2",
                        name="Tier C Folded",
                        type=KnowledgeType.CONCEPT,
                        module_id="h_math.m1",
                        subject_id="h_math",
                        tier="C",
                    ),
                    KnowledgePoint(
                        id="h_math.m1.explicit_fold",
                        name="Explicitly Folded",
                        type=KnowledgeType.CONCEPT,
                        module_id="h_math.m1",
                        subject_id="h_math",
                        tier="A",
                    ),
                ],
            ),
        ],
        review_queue=[
            ReviewTask(
                id="rt_ext",
                knowledge_point_id="j_math.m1.k1",
                knowledge_type=KnowledgeType.CONCEPT,
                state=RepetitionState(next_review_at=now - 60),
                due_at=now - 60,
                priority=1,
            ),
            ReviewTask(
                id="rt_tier_c",
                knowledge_point_id="h_math.m1.k2",
                knowledge_type=KnowledgeType.CONCEPT,
                state=RepetitionState(next_review_at=now - 60),
                due_at=now - 60,
                priority=2,
            ),
            ReviewTask(
                id="rt_exp_fold",
                knowledge_point_id="h_math.m1.explicit_fold",
                knowledge_type=KnowledgeType.CONCEPT,
                state=RepetitionState(next_review_at=now - 60),
                due_at=now - 60,
                priority=3,
            ),
            ReviewTask(
                id="rt_tier_a",
                knowledge_point_id="h_math.m1.k1",
                knowledge_type=KnowledgeType.CONCEPT,
                state=RepetitionState(next_review_at=now - 60),
                due_at=now - 60,
                priority=4,
            ),
        ],
    )
    lstore.save(prog)

    sstore = SQLiteSessionStore(db_path=tmp_path / "sess_fold.db")
    q_res = get_unified_today_queue(sstore.db_path, now=now)
    queued_kcs = {item["kc_id"] for item in q_res["items"] if item["kind"] == "mastery"}
    assert "h_math.m1.k1" in queued_kcs
    assert "j_math.m1.k1" in queued_kcs  # M0 external prereq exempt from tier folding
    assert "h_math.m1.k2" not in queued_kcs
    assert "h_math.m1.explicit_fold" not in queued_kcs

    # Also verify prepare_daily_learning_session skips folded KCs in review_queue
    async def _prep():
        await sstore.ensure_notebook_session("sess_pre", "Pre")
        await sstore.upsert_notebook_entries(
            "sess_pre",
            [
                {
                    "question_id": "q_re_a",
                    "question": "Tier A?",
                    "correct_answer": "1",
                    "question_type": "fill_blank",
                    "mastery_path_id": "fold_q_path",
                    "knowledge_point_id": "h_math.m1.k1",
                    "is_correct": True,
                },
                {
                    "question_id": "q_re_c",
                    "question": "Tier C?",
                    "correct_answer": "1",
                    "question_type": "fill_blank",
                    "mastery_path_id": "fold_q_path",
                    "knowledge_point_id": "h_math.m1.k2",
                    "is_correct": True,
                },
            ],
        )
        return await prepare_daily_learning_session(sstore, now=now, limit=10)

    daily = asyncio.run(_prep())
    daily_kcs = {q["entry"]["knowledge_point_id"] for q in daily["questions"]}
    assert "h_math.m1.k2" not in daily_kcs
    assert "h_math.m1.explicit_fold" not in daily_kcs


def test_interleave_majority_kc_lookahead_zero_adjacent_and_impossible_fallback() -> None:
    """Bug #1: Majority-KC lookahead prevents trapping duplicate KCs at the tail when zero-adjacent schedule exists."""
    # 1. Exact Challenger Bug #1 case: [3x k1(m1), 1x k2(m1), 1x k3(m2), 1x k4(m2)], limit=6
    rows = [
        {"entry": {"id": 1, "knowledge_point_id": "h_math.m1.k1", "module_id": "m1"}},
        {"entry": {"id": 2, "knowledge_point_id": "h_math.m1.k1", "module_id": "m1"}},
        {"entry": {"id": 3, "knowledge_point_id": "h_math.m1.k1", "module_id": "m1"}},
        {"entry": {"id": 4, "knowledge_point_id": "h_math.m1.k2", "module_id": "m1"}},
        {"entry": {"id": 5, "knowledge_point_id": "h_math.m2.k3", "module_id": "m2"}},
        {"entry": {"id": 6, "knowledge_point_id": "h_math.m2.k4", "module_id": "m2"}},
    ]
    picked = _interleave_entries_by_kc(rows, limit=6)
    kcs = [r["entry"]["knowledge_point_id"] for r in picked]
    mods = [r["entry"]["module_id"] for r in picked]
    assert len(kcs) == 6
    assert all(a != b for a, b in zip(kcs, kcs[1:])), f"Unexpected adjacent KC in {kcs}"
    assert len(set(kcs)) >= 3
    assert len(set(mods)) >= 2

    # 2. Surplus pool where majority KC has > N/2 items total (5x k1 + 3 others, limit=6): still zero adjacent
    surplus_rows = [
        {"entry": {"id": 1, "knowledge_point_id": "h_math.m1.k1", "module_id": "m1"}},
        {"entry": {"id": 2, "knowledge_point_id": "h_math.m1.k1", "module_id": "m1"}},
        {"entry": {"id": 3, "knowledge_point_id": "h_math.m1.k1", "module_id": "m1"}},
        {"entry": {"id": 4, "knowledge_point_id": "h_math.m1.k1", "module_id": "m1"}},
        {"entry": {"id": 5, "knowledge_point_id": "h_math.m1.k1", "module_id": "m1"}},
        {"entry": {"id": 6, "knowledge_point_id": "h_math.m1.k2", "module_id": "m1"}},
        {"entry": {"id": 7, "knowledge_point_id": "h_math.m2.k3", "module_id": "m2"}},
        {"entry": {"id": 8, "knowledge_point_id": "h_math.m2.k4", "module_id": "m2"}},
    ]
    picked_surplus = _interleave_entries_by_kc(surplus_rows, limit=6)
    kcs_surplus = [r["entry"]["knowledge_point_id"] for r in picked_surplus]
    mods_surplus = [r["entry"]["module_id"] for r in picked_surplus]
    assert len(kcs_surplus) == 6
    assert all(a != b for a, b in zip(kcs_surplus, kcs_surplus[1:])), f"Unexpected adjacent KC in {kcs_surplus}"
    assert len(set(kcs_surplus)) >= 3
    assert len(set(mods_surplus)) >= 2

    # 3. Impossible pigeonhole (5x k1 + 1x k2, limit=6): falls back gracefully without error
    impossible_rows = [
        {"entry": {"id": i, "knowledge_point_id": "h_math.m1.k1", "module_id": "m1"}}
        for i in range(1, 6)
    ] + [{"entry": {"id": 6, "knowledge_point_id": "h_math.m1.k2", "module_id": "m1"}}]
    picked_imp = _interleave_entries_by_kc(impossible_rows, limit=6)
    kcs_imp = [r["entry"]["knowledge_point_id"] for r in picked_imp]
    assert len(kcs_imp) == 6
    assert kcs_imp.count("h_math.m1.k1") == 5
    assert kcs_imp.count("h_math.m1.k2") == 1
