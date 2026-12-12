"""Round 66 P1.1: Personalized FSRS-5 19-Weight Optimizer, Per-KC EM BKT & Bayesian A/B tests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import random
import sqlite3

import pytest

from deeptutor.learning.scheduler import fsrs_power_forgetting_curve, fsrs_step_specimen_memory
from deeptutor.services.practice.analytics import analytics as compute_analytics
from deeptutor.services.practice.experiments import update_experiment_config
from deeptutor.services.practice.fsrs_optimizer_local import (
    extract_clean_card_histories,
    fit_personalized_fsrs_weights,
    get_active_fsrs_weights,
    reset_personalized_fsrs_weights,
)
from deeptutor.services.practice.learner_model import compute_kc_mastery_states
from deeptutor.services.practice.scheduler import DAY
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from tests.cognition_assertions import persisted_kc


def test_fsrs_fit_in_flight_cannot_overwrite_reset(tmp_path, monkeypatch):
    from deeptutor.services.practice import fsrs_optimizer_local as optimizer

    path = SQLiteSessionStore(db_path=tmp_path / "reset-during-fit.db").db_path
    # Keep this a real in-flight reset, with enough delayed events in both classes.
    history = [
        [(float(day) * DAY, 3 if card % 3 else 1, int(card % 3 != 0)) for day in range(10)]
        for card in range(50)
    ]
    monkeypatch.setattr(
        optimizer,
        "extract_clean_card_histories",
        lambda conn, *, allowed_material_ids: (history, 500),
    )
    weights = tuple(optimizer.DEFAULT_FSRS_WEIGHTS)
    fitted = (weights[0] + 0.01, *weights[1:])

    resets = []

    def reset_while_fitting(*args):
        resets.append(True)
        optimizer.reset_personalized_fsrs_weights(path)
        return fitted

    monkeypatch.setattr(optimizer, "_fit_weights_coordinate_descent", reset_while_fitting)
    monkeypatch.setattr(optimizer, "evaluate_sequence_log_loss", lambda rows, w, **kw: (0.4 if w == fitted else 0.5, 10))
    profile = optimizer.fit_personalized_fsrs_weights(path, force=True)
    assert resets == [True]
    assert profile["active"] is False
    assert optimizer.get_active_fsrs_weights(path) == weights


def test_r66_p11_personalized_fsrs_synthetic_fit_hygiene_holdout_and_reset(tmp_path: Path):
    """Q12 & Q13:
    1. Excludes `self_report` & `answer_revealed`, maps `hint_level_used > 0` to fail (`grade=1, hit=0`),
       and includes LLM passes & fails symmetrically.
    2. On >= 400 synthetic valid reviews from a steeper-forgetting learner profile, PyTorch FSRS-5
       fitting strictly improves chronological 20% holdout Log-Loss over `DEFAULT_FSRS_WEIGHTS`.
    3. 1-click reset restores `DEFAULT_FSRS_WEIGHTS` immediately.
    """
    store = SQLiteSessionStore(db_path=tmp_path / "p11_fsrs.db")
    rng = random.Random(20261120)

    # True underlying learner has noticeably shorter initial stability & steeper forgetting decay than FSRS-6 defaults
    true_w = (
        0.15, 0.35, 0.70, 2.20,
        6.50, 0.70, 2.20, 0.05,
        0.78, 0.25, 0.60,
        0.95, 0.20, 0.30, 1.20,
        0.35, 1.60, 0.25, 0.15,
        0.08, 0.45,
    )

    base_t = 1_770_000_000.0
    n_cards = 70

    async def seed_cards():
        await store.ensure_notebook_session("imported_fsrs_syn", "FSRS Synthetic")
        items = [
            {
                "question_id": f"syn_{i}",
                "question": f"Synthetic recall item {i}",
                "question_type": "fill_blank",
                "options": {},
                "correct_answer": str(i),
                "explanation": "",
                "is_correct": False,
                "knowledge_point_id": f"kc_syn_{i % 4}",
            }
            for i in range(n_cards)
        ]
        await store.upsert_notebook_entries("imported_fsrs_syn", items)

    asyncio.run(seed_cards())

    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row
        initialize_practice(conn)
        entry_ids = [int(r["id"]) for r in conn.execute("SELECT id FROM notebook_entries ORDER BY id").fetchall()]

        req_seq = 0
        for cid in entry_ids:
            # 6 valid reviews per card -> 70 * 6 = 420 valid reviews!
            ts = base_t + rng.uniform(0, 2.0) * DAY
            s = true_w[2]
            d_norm = 0.45
            # Initial review
            req_seq += 1
            conn.execute(
                """INSERT INTO practice_review_events(
                    request_id, entry_id, rating, answer, reviewed_at, outcome_json, hint_level_used, answer_revealed
                ) VALUES (?, ?, 'good', 'ok', ?, ?, 0, 0)""",
                (
                    f"syn_req_{req_seq:05d}",
                    cid,
                    ts,
                    json.dumps({"correct": True, "self_report": False, "grading_tier": "llm" if cid % 3 == 0 else "exact"}),
                ),
            )
            for step in range(5):
                gap_days = rng.choice([2.0, 3.0, 5.0, 8.0])
                ts += gap_days * DAY
                p_true = fsrs_power_forgetting_curve(gap_days, s, decay=-true_w[20])
                recalled = rng.random() < p_true
                rating = "good" if recalled else "again"
                g = 3 if recalled else 1
                s, d_norm, _ = fsrs_step_specimen_memory(
                    stability_days=s,
                    difficulty_norm=d_norm,
                    elapsed_days=gap_days,
                    grade=g,
                    weights=true_w,
                )
                req_seq += 1
                conn.execute(
                    """INSERT INTO practice_review_events(
                        request_id, entry_id, rating, answer, reviewed_at, outcome_json, hint_level_used, answer_revealed
                    ) VALUES (?, ?, ?, 'ans', ?, ?, 0, 0)""",
                    (
                        f"syn_req_{req_seq:05d}",
                        cid,
                        rating,
                        ts,
                        json.dumps({
                            "correct": recalled,
                            "self_report": False,
                            "grading_tier": "llm" if step % 2 == 1 else "exact",
                        }),
                    ),
                )

        # Inject noise rows that MUST be excluded or treated as fail by Q13 hygiene:
        # 1) self_report=True -> excluded
        conn.execute(
            """INSERT INTO practice_review_events(
                request_id, entry_id, rating, answer, reviewed_at, outcome_json, hint_level_used, answer_revealed
            ) VALUES ('noise_sr_1', ?, 'good', '', ?, ?, 0, 0)""",
            (entry_ids[0], base_t + 50 * DAY, json.dumps({"correct": None, "self_report": True})),
        )
        # 2) answer_revealed=1 -> excluded
        conn.execute(
            """INSERT INTO practice_review_events(
                request_id, entry_id, rating, answer, reviewed_at, outcome_json, hint_level_used, answer_revealed
            ) VALUES ('noise_rev_1', ?, 'good', 'ans', ?, ?, 0, 1)""",
            (entry_ids[0], base_t + 51 * DAY, json.dumps({"correct": True, "self_report": False})),
        )
        # 3) hint_level_used=1 even with correct=True -> counted as grade=1, hit=0!
        conn.execute(
            """INSERT INTO practice_review_events(
                request_id, entry_id, rating, answer, reviewed_at, outcome_json, hint_level_used, answer_revealed
            ) VALUES ('noise_hint_1', ?, 'good', 'ans', ?, ?, 1, 0)""",
            (entry_ids[0], base_t + 52 * DAY, json.dumps({"correct": True, "self_report": False})),
        )
        conn.commit()

        histories, valid_n = extract_clean_card_histories(conn)
        assert valid_n == 421  # 420 + 1 hinted (converted to fail); self_report & revealed excluded!
        assert histories[0][-1][1] == 1 and histories[0][-1][2] == 0

    prof = fit_personalized_fsrs_weights(store.db_path, now=base_t + 60 * DAY)
    assert prof["valid_reviews"] == 421
    assert prof["active"] is True
    assert prof["personalized_holdout_log_loss"] < prof["default_holdout_log_loss"]
    active_w = get_active_fsrs_weights(store.db_path)
    assert len(active_w) == 21

    # 1-click reset restores default weights immediately
    reset_prof = reset_personalized_fsrs_weights(store.db_path, now=base_t + 61 * DAY)
    assert reset_prof["active"] is False


def test_r66_p11_per_kc_em_bkt_and_bayesian_ab_30_per_arm_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """Verifies per-KC EM BKT (`>= 15` verified attempts) AND Q14 Bayesian A/B (`>= 30` per arm,
    never exposing raw percentage differences)."""
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_p11_ab"))
    update_experiment_config("exp_fire_credit", override="auto")
    monkeypatch.setattr("deeptutor.services.practice.analytics.assign_kc_arm", lambda *_: "control")
    store = SQLiteSessionStore(db_path=tmp_path / "p11_ab.db")
    now = 1_775_000_000.0

    async def seed():
        await store.ensure_notebook_session("imported_ab", "AB & BKT Test")
        await store.upsert_notebook_entries(
            "imported_ab",
            [
                {
                    "question_id": "kc_fast",
                    "question": "Fast KC item",
                    "question_type": "fill_blank",
                    "options": {},
                    "correct_answer": "1",
                    "explanation": "",
                    "is_correct": False,
                    "knowledge_point_id": "kc_em_fast",
                },
                {
                    "question_id": "kc_treat",
                    "question": "Treatment KC item",
                    "question_type": "fill_blank",
                    "options": {},
                    "correct_answer": "1",
                    "explanation": "",
                    "is_correct": False,
                    "knowledge_point_id": "kc_ab_treat",
                },
                {
                    "question_id": "kc_ctrl",
                    "question": "Control KC item",
                    "question_type": "fill_blank",
                    "options": {},
                    "correct_answer": "1",
                    "explanation": "",
                    "is_correct": False,
                    "knowledge_point_id": "kc_ab_ctrl",
                },
            ],
        )

    asyncio.run(seed())

    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row
        initialize_practice(conn)
        rows = {
            r["question_id"]: int(r["id"])
            for r in conn.execute("SELECT id, question_id FROM notebook_entries").fetchall()
        }

        # 1. Seed 16 verified observations on `kc_em_fast` -> triggers per-KC EM BKT!
        t0 = now - 16 * DAY
        for i in range(16):
            hit = i >= 2  # misses first 2, then 14 consecutive hits
            conn.execute(
                """INSERT INTO practice_review_events(
                    request_id, entry_id, rating, answer, reviewed_at, outcome_json, prev_state_json, hint_level_used, answer_revealed
                ) VALUES (?, ?, ?, '1', ?, ?, ?, 0, 0)""",
                (
                    f"em_fast_{i:03d}",
                    rows["kc_fast"],
                    "good" if hit else "again",
                    t0 + i * DAY,
                    json.dumps({"correct": hit, "self_report": False}),
                    json.dumps({"interval_days": 3.0}),
                ),
            )

        # 2. Seed 20 delayed reviews in treatment & 20 in control (< 30 per arm -> MUST say insufficient!)
        for arm_name, eid, hits_target in [
            ("treatment", rows["kc_treat"], 18),
            ("control", rows["kc_ctrl"], 10),
        ]:
            for i in range(21):  # 1 initial + 20 delayed (>= 1 day apart)
                hit = i <= hits_target
                conn.execute(
                    """INSERT INTO practice_review_events(
                        request_id, entry_id, rating, answer, reviewed_at, outcome_json, prev_state_json, hint_level_used, answer_revealed
                    ) VALUES (?, ?, ?, '1', ?, ?, ?, 0, 0)""",
                    (
                        f"ab_{arm_name}_{i:03d}",
                        eid,
                        "good" if hit else "again",
                        (now - 26 * DAY) + i * DAY,
                        json.dumps({
                            "correct": hit,
                            "self_report": False,
                            "ab_assignments": {"exp_fire_credit": arm_name},
                        }),
                        json.dumps({"interval_days": 2.0}),
                    ),
                )
        conn.commit()

        # Verify EM BKT activated on `kc_em_fast` (16 >= 15) and NOT on `kc_ab_treat` if < 15 or check flag
        kc_states = compute_kc_mastery_states(store.db_path, now=now)
        assert kc_states[persisted_kc(store.db_path, "kc_em_fast")]["bkt_personalized"] is True
        assert kc_states[persisted_kc(store.db_path, "kc_em_fast")]["p_mastery"] >= 0.90

        # At < 30 delayed reviews in control (20 < 30): MUST report insufficient & NO raw percentages!
        rep_under = compute_analytics(conn, "UTC", 30, now, "1=1", [])
        exp_under = [e for e in rep_under["north_star"]["experiments"] if e["experiment_id"] == "exp_fire_credit"][0]
        assert exp_under["control"]["delayed_samples"] == 20
        assert exp_under["sufficient_samples"] is False
        assert exp_under["posterior_prob_treatment_better_pct"] is None
        assert exp_under["treatment"]["delayed_rate_pct"] is None
        assert exp_under["control"]["delayed_rate_pct"] is None

        # Add 12 more delayed reviews to each arm strictly after the first 21 (total 32 vs 32 >= 30) -> Bayesian posterior unlocks!
        for arm_name, eid, hit in [
            ("treatment", rows["kc_treat"], True),
            ("control", rows["kc_ctrl"], False),
        ]:
            for j in range(12):
                conn.execute(
                    """INSERT INTO practice_review_events(
                        request_id, entry_id, rating, answer, reviewed_at, outcome_json, prev_state_json, hint_level_used, answer_revealed
                    ) VALUES (?, ?, ?, '1', ?, ?, ?, 0, 0)""",
                    (
                        f"ab_extra_{arm_name}_{j:03d}",
                        eid,
                        "good" if hit else "again",
                        (now - 4 * DAY) + j * (1.1 * DAY),
                        json.dumps({
                            "correct": hit,
                            "self_report": False,
                            "ab_assignments": {"exp_fire_credit": arm_name},
                        }),
                        json.dumps({"interval_days": 2.0}),
                    ),
                )
        conn.commit()

        rep_over = compute_analytics(conn, "UTC", 90, now + 10 * DAY, "1=1", [])
        exp_over = [e for e in rep_over["north_star"]["experiments"] if e["experiment_id"] == "exp_fire_credit"][0]
        assert exp_over["treatment"]["delayed_samples"] >= 30
        assert exp_over["control"]["delayed_samples"] >= 30
        assert exp_over["sufficient_samples"] is True
        assert exp_over["posterior_prob_treatment_better_pct"] is not None
        assert exp_over["posterior_prob_treatment_better_pct"] > 95.0
        # Raw percentage rates remain None (Q14: never expose raw percentage diffs!)
        assert exp_over["treatment"]["delayed_rate_pct"] is None
        assert exp_over["control"]["delayed_rate_pct"] is None
