"""WP-10 regression tests: FSRS-6 21-weight closure, zero-PyTorch optimizer, and Mastery Path convergence."""

from __future__ import annotations

import json
import math
import random
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from deeptutor.learning.models import (
    KnowledgeType,
    LearningProgress,
    ReviewStrategyTemplate,
)
from deeptutor.learning.review_strategy import scheduler_for_progress
from deeptutor.learning.scheduler import (
    DEFAULT_FSRS_WEIGHTS,
    FSRSScheduler,
    SpacedRepetitionScheduler,
    fsrs_decay_for_weights,
    fsrs_power_forgetting_curve,
    fsrs_step_specimen_memory,
    normalize_fsrs_weights,
)
from deeptutor.services.practice import fsrs_optimizer_local as opt
from deeptutor.services.practice.scheduler import (
    DAY,
    compute_card_retrievability,
    compute_retrievability,
    schedule,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_wp10_mastery_defaults_to_fsrs6_and_loads_21_weight_personalized_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "sessions.sqlite3"
    from deeptutor.services.path_service import get_path_service

    monkeypatch.setattr(get_path_service(), "get_chat_history_db", lambda: db_path)
    store = SQLiteSessionStore(db_path=db_path)
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: store)

    # Default unbound progress now uses FSRSScheduler (not fixed-interval baseline).
    progress = LearningProgress(book_id="wp10_book", name="Linear Algebra")
    default_sched = scheduler_for_progress(progress)
    assert isinstance(default_sched, FSRSScheduler)
    assert len(default_sched.weights) == 21

    # ReviewStrategyTemplate defaults to scheduler_engine="fsrs"; explicit "baseline" still works.
    tpl = ReviewStrategyTemplate(
        template_id="wp10-default",
        name="WP10 Default",
        intervals={
            KnowledgeType.MEMORY: [0, 1, 3, 7],
            KnowledgeType.CONCEPT: [2, 5, 12],
            KnowledgeType.PROCEDURE: [2, 6, 14],
            KnowledgeType.DESIGN: [7, 21],
        },
    )
    assert tpl.scheduler_engine == "fsrs"

    baseline_tpl = tpl.model_copy(update={"template_id": "wp10-base", "scheduler_engine": "baseline"})
    progress.review_strategy = baseline_tpl.as_binding()
    assert type(scheduler_for_progress(progress)) is SpacedRepetitionScheduler

    # Persist an active 21-weight personalized FSRS-6 profile -> Mastery Path picks it up!
    custom_21 = list(DEFAULT_FSRS_WEIGHTS)
    custom_21[2] = 4.25
    custom_21[20] = 0.28
    with sqlite3.connect(db_path) as conn:
        opt.ensure_personalized_fsrs_table(conn)
        conn.execute(
            """INSERT INTO practice_personalized_fsrs(
                singleton_id, active, weights_json, valid_reviews_at_fit,
                default_holdout_log_loss, personalized_holdout_log_loss, fitted_at
            ) VALUES (1, 1, ?, 500, 0.55, 0.41, 1760000000.0)""",
            (json.dumps(custom_21),),
        )
        conn.commit()

    progress_unbound = LearningProgress(book_id="wp10_book_2", name="Real Analysis")
    sched_21 = scheduler_for_progress(progress_unbound)
    assert isinstance(sched_21, FSRSScheduler)
    assert len(sched_21.weights) == 21
    assert sched_21.weights[2] == pytest.approx(4.25)
    assert sched_21.weights[20] == pytest.approx(0.28)
    assert sched_21._decay == pytest.approx(-0.28)

    # Legacy 19-weight vector migrates cleanly to 21 weights with DEFAULT w19/w20.
    migrated = normalize_fsrs_weights(custom_21[:19])
    assert len(migrated) == 21
    assert migrated[:19] == pytest.approx(custom_21[:19])
    assert migrated[19:] == pytest.approx(DEFAULT_FSRS_WEIGHTS[19:21])


def test_wp10_online_practice_schedule_matches_fsrs6_equations_without_adhoc_drift() -> None:
    now = 1_750_000_000.0
    custom_w = list(DEFAULT_FSRS_WEIGHTS)
    custom_w[20] = 0.35
    weights = tuple(custom_w)
    decay = fsrs_decay_for_weights(weights)

    prior = {
        "interval_days": 12.0,
        "stability": 12.0,
        "difficulty": 5.2,
        "card_state": "review",
        "ease": 2.4,
        "streak": 3,
        "lapses": 0,
        "review_count": 4,
        "last_review_at": now - 18.0 * DAY,  # Overdue review!
        "version": 4,
        "is_mistake": 0,
    }
    res = schedule(prior, "good", now, desired_retention=0.90, weights=weights)

    # Compare directly against canonical fsrs_step_specimen_memory (zero ad-hoc multiplier drift!)
    d_norm = (5.2 - 1.0) / 9.0
    expected_s, _, _ = fsrs_step_specimen_memory(
        stability_days=12.0,
        difficulty_norm=d_norm,
        elapsed_days=18.0,
        grade=3,
        weights=weights,
    )
    assert abs(res["stability"] - round(expected_s, 4)) < 1e-4

    # compute_retrievability & compute_card_retrievability honor personalized decay = -w20.
    r_default = compute_retrievability(24.0, 12.0)
    r_custom = compute_retrievability(24.0, 12.0, weights=weights)
    expected_r_custom = round(fsrs_power_forgetting_curve(24.0, 12.0, decay=decay), 4)
    assert r_custom == pytest.approx(expected_r_custom, abs=1e-6)
    assert r_custom != r_default

    card_r_custom = compute_card_retrievability(prior, now, weights=weights)
    assert card_r_custom == pytest.approx(
        round(fsrs_power_forgetting_curve(18.0, 12.0, decay=decay), 4), abs=1e-6
    )


def test_wp10_zero_pytorch_coordinate_descent_optimizer_beats_default_in_under_3s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Default pure-Python optimizer works with no PyTorch, improves holdout log-loss, and runs < 3s on 1000 events."""
    # Block torch on default path and ensure prefer_torch=True falls back cleanly when torch is absent.
    monkeypatch.setitem(sys.modules, "torch", None)

    def _no_torch(*_args, **_kwargs):
        raise ImportError("torch not installed in lean desktop runtime")

    monkeypatch.setattr(opt, "_fit_weights_torch", _no_torch)

    # Generate 1,000 realistic chronological reviews (250 cards x 4 reviews) from a learner
    # with much faster forgetting (lower initial stability & steeper decay w20=0.45).
    rng = random.Random(20261123)
    true_w = list(DEFAULT_FSRS_WEIGHTS)
    true_w[2] = 0.85   # shorter initial stability for Good
    true_w[8] = 0.85   # slower recall stability growth
    true_w[20] = 0.48  # steeper forgetting decay
    true_decay = fsrs_decay_for_weights(true_w)

    db_path = tmp_path / "wp10_fsrs_opt.sqlite3"
    base_ts = 1_700_000_000.0
    rows_to_insert: list[tuple] = []

    for card_idx in range(1, 251):
        ts = base_ts + card_idx * 3600.0
        s = true_w[2]
        d_norm = 0.45
        # First review (initial learning)
        rows_to_insert.append(
            (card_idx, "good", ts, json.dumps({"correct": True, "self_report": False}), 0, 0, None)
        )
        for step in range(3):
            gap_days = [2.5, 6.0, 14.0][step]
            ts += gap_days * DAY
            r = fsrs_power_forgetting_curve(gap_days, s, decay=true_decay)
            hit = 1 if rng.random() < r else 0
            rating = "good" if hit else "again"
            grade = 3 if hit else 1
            rows_to_insert.append(
                (card_idx, rating, ts, json.dumps({"correct": bool(hit), "self_report": False}), 0, 0, None)
            )
            s, d_norm, _ = fsrs_step_specimen_memory(
                stability_days=s,
                difficulty_norm=d_norm,
                elapsed_days=gap_days,
                grade=grade,
                weights=true_w,
            )

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE practice_review_events (
                entry_id INTEGER NOT NULL,
                rating TEXT NOT NULL,
                reviewed_at REAL NOT NULL,
                outcome_json TEXT,
                hint_level_used INTEGER DEFAULT 0,
                answer_revealed INTEGER DEFAULT 0,
                undone_at REAL
            )
            """
        )
        conn.executemany(
            "INSERT INTO practice_review_events VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows_to_insert,
        )
        conn.commit()

    t0 = time.perf_counter()
    prof = opt.fit_personalized_fsrs_weights(db_path, force=True, min_reviews=400)
    elapsed = time.perf_counter() - t0

    assert elapsed < 3.0, f"Pure-Python FSRS-6 optimizer took too long: {elapsed:.2f}s"
    assert prof["optimizer_backend"] == "coordinate_descent"
    assert prof["active"] is True
    assert prof["fsrs_version"] == 6
    assert len(prof["weights"]) == 21
    assert prof["personalized_holdout_log_loss"] + 1e-3 < prof["default_holdout_log_loss"]

    fallback_prof = opt.fit_personalized_fsrs_weights(
        db_path, force=True, min_reviews=400, prefer_torch=True
    )
    assert fallback_prof["optimizer_backend"] == "coordinate_descent"
    assert fallback_prof["active"] is True
