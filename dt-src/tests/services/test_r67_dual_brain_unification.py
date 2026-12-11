"""Round 67 P0.1: Dual-Brain Unification tests (Mastery Path <-> Practice FSRS + BKT + Math-Verify)."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace

import pytest

from deeptutor.api.routers.mastery_path import _overlay_kc_states_on_summary
from deeptutor.learning import policy as learning_policy
from deeptutor.learning.assessment import AssessmentRecord, record_assessment
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.learning.review_strategy import scheduler_for_progress
from deeptutor.learning.scheduler import FSRSScheduler
from deeptutor.learning.semantic_assessment import exact_verdict
from deeptutor.services.practice.fsrs_optimizer_local import ensure_personalized_fsrs_table
from deeptutor.services.practice.learner_model import compute_kc_mastery_states
from deeptutor.services.practice.scheduler import DAY
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from tests.cognition_assertions import persisted_kc


def _make_short_question(*, expected: str, accepted: tuple[str, ...] = ()) -> SimpleNamespace:
    return SimpleNamespace(
        question_id="q_sym_1",
        knowledge_point_id="kp_chain_rule",
        module_id="m_calc",
        prompt=r"Compute $\frac{d}{dx}\sin(3x)$.",
        question_type="short_answer",
        expected_answer=expected,
        accepted_answers=accepted,
        explanation="Chain rule gives 3*cos(3*x).",
        visual_context={},
        choice_map={},
    )


def test_mastery_exact_verdict_grades_latex_and_symbolic_deterministically() -> None:
    """Mastery Path `exact_verdict` uses Math-Verify / SymPy / Numeric before any LLM call."""
    q_trig = _make_short_question(expected="3*cos(3*x)")
    verdict = exact_verdict(q_trig, r"3\cos(3x)")
    assert verdict is not None
    assert verdict.result == "correct"
    assert verdict.confidence == 1.0
    receipt = verdict.receipt()
    assert receipt["is_correct"] is True
    assert receipt["grading_method"] in {"math_verify", "sympy"}

    q_num = _make_short_question(expected="1/2")
    verdict_num = exact_verdict(q_num, "0.50")
    assert verdict_num is not None
    assert verdict_num.result == "correct"
    assert verdict_num.receipt()["grading_method"] in {"numeric", "math_verify", "sympy"}

    # Wrong algebraic answer is deterministically rejected by SymPy (never handed to LLM to risk false pass)
    wrong_verdict = exact_verdict(q_trig, r"\cos(3x)")
    assert wrong_verdict is not None
    assert wrong_verdict.result == "incorrect"
    assert wrong_verdict.receipt()["is_correct"] is False


@pytest.mark.asyncio
async def test_older_assessment_preserves_newer_practice_due_date(tmp_path, monkeypatch):
    store = SQLiteSessionStore(db_path=tmp_path / "sessions.db")
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: store)
    await store.create_session(title="Probability review", session_id="prob_revision")
    t0 = 1_760_000_000.0

    def answer(text: str, correct: bool, moment: float) -> AssessmentRecord:
        return AssessmentRecord(
            source="mastery_path", origin_type="conversation", session_id="prob_revision",
            turn_id="exercise", question_id="median", question="Find the median of 1, 2, 6.",
            question_type="short_answer", correct_answer="2", grading_method="exact",
            user_answer=text, is_correct=correct, created_at=moment,
        )

    newer = await record_assessment(answer("2", True, t0 + DAY))
    repo = PracticeStore(store.db_path)
    current = repo.state(newer.entry_id)
    older = await record_assessment(answer("3", False, t0))

    assert older.entry_id == newer.entry_id
    assert older.attempt_recorded
    assert (await store.get_assessment_attempt(older.attempt_id))["created_at"] == t0
    assert repo.state(newer.entry_id) == current
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute(
            "SELECT reviewed_at FROM practice_review_events WHERE entry_id=? ORDER BY reviewed_at",
            (newer.entry_id,),
        ).fetchall() == [(t0 + DAY,)]


@pytest.mark.asyncio
async def test_mastery_llm_pass_sets_pending_confirmation_while_advancing_lesson_and_decay_never_relocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q1 & Q2:
    - LLM semantic pass in Mastery Path creates `pending_confirmation` in unified BKT (`p_mastery < 0.85`)
      and schedules a next-day confirmation prompt, while Mastery Path advances to Lesson 2 immediately.
    - Deterministic passes reach verified mastery, and long-term forgetting surfaces `retention_state == 'decaying'`
      WITHOUT re-locking Lesson 2 (`next_objective` never regresses to lock downstream lessons).
    """
    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path=db_path)
    monkeypatch.setattr(
        "deeptutor.services.session.get_sqlite_session_store",
        lambda: store,
    )

    learning_dir = tmp_path / "learning"
    monkeypatch.setenv("DEEPTUTOR_LEARNING_DIR", str(learning_dir))
    from deeptutor.learning.storage import LearningStore

    lstore = LearningStore(learning_dir)
    monkeypatch.setattr("deeptutor.learning.assessment._get_learning_store", lambda: lstore)

    t0 = 1_760_000_000.0
    progress = LearningProgress(
        book_id="calc_path_r67",
        name="Calculus Mastery",
        modules=[
            LearningModule(
                id="m1",
                name="Derivatives",
                order=0,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_1",
                        name="Chain Rule Concept",
                        type=KnowledgeType.CONCEPT,
                        module_id="m1",
                    ),
                    KnowledgePoint(
                        id="kp_2",
                        name="Implicit Differentiation",
                        type=KnowledgeType.PROCEDURE,
                        module_id="m1",
                        prerequisite_ids=["kp_1"],
                    ),
                ],
            )
        ],
    )
    # Mark kp_1 qualitatively passed inside Mastery Path (as `mastery_assess` / `mastery_grade` does),
    # while recording an LLM-only semantic assessment (`grading_method="model_semantic_assessment"`).
    progress.explained_objectives["kp_1"] = {"at": t0}
    progress.qualitative_mastery["kp_1"] = True
    progress.mastery_levels["kp_1"] = 1.0
    lstore.save(progress)

    await store.create_session(title="Mastery Study", session_id="sess_mp_1")
    outcome = await record_assessment(
        AssessmentRecord(
            source="mastery_path",
            origin_type="conversation",
            session_id="sess_mp_1",
            turn_id="turn_1",
            question_id="q_kp1_sem",
            assessment_type="quiz",
            question="Explain why the chain rule multiplies inner and outer derivatives.",
            question_type="open",
            user_answer="Because small changes compose multiplicatively in linear approximations.",
            correct_answer="Linear approximations compose by multiplying rates of change.",
            result="correct",
            is_correct=True,
            mastery_path_id="calc_path_r67",
            knowledge_point_id="kp_1",
            section_title="Chain Rule Concept",
            grading_method="model_semantic_assessment",
            created_at=t0,
        )
    )
    assert outcome.entry_id > 0

    # Q1: Next objective in Mastery Path advances straight to Lesson 2 (`kp_2`) without blocking!
    loaded = lstore.load("calc_path_r67")
    assert loaded is not None
    nxt = learning_policy.next_objective(loaded, now=t0 + 10)
    assert nxt.knowledge_point_id == "kp_2"

    # Meanwhile, unified BKT caps `kp_1` below 0.85 with `pending_confirmation=True` and schedules J+1 check!
    kc_states = compute_kc_mastery_states(db_path, now=t0 + 10)
    kc_id = persisted_kc(db_path, "kp_1", path_id="calc_path_r67")
    assert kc_id in kc_states
    assert kc_states[kc_id]["pending_confirmation"] is True
    assert kc_states[kc_id]["status"] == "pending_confirmation"
    assert kc_states[kc_id]["p_mastery"] < 0.85

    with sqlite3.connect(db_path) as conn:
        prompt_row = conn.execute(
            "SELECT question FROM practice_confirmation_prompts WHERE entry_id = ?",
            (outcome.entry_id,),
        ).fetchone()
    assert prompt_row is not None
    assert "独立复核" in prompt_row[0]
    entry = await store.get_notebook_entry(outcome.entry_id)
    assert entry is not None
    context = PracticeStore(db_path).confirmation_context(
        outcome.entry_id, entry=entry, now=t0 + DAY + 10, for_grading=True,
    )
    assert context["confirmation_source_request_id"] == f"assess:{outcome.attempt_id}"
    assert context["rephrased_question"] == prompt_row[0]

    overlay_t0 = _overlay_kc_states_on_summary(
        learning_policy.map_summary(loaded, now=t0 + 10),
        kc_states,
        path_id="calc_path_r67",
    )
    kp1_map = overlay_t0["modules"][0]["knowledge_points"][0]
    assert kp1_map["status"] == "mastered"
    assert kp1_map["retention_state"] == "pending_confirmation"

    from deeptutor.services.practice.closed_loop_engine.rubric_and_staging import _issue_grade_token

    answer = "The outer derivative is evaluated at the inner value, then multiplied by the inner derivative."
    # Independent response to the delayed prompt, with a one-use grading receipt.
    with monkeypatch.context() as clock:
        clock.setattr(time, "time", lambda: t0 + DAY + 10)
        token = _issue_grade_token(
            db_path,
            entry=entry,
            user_answer=answer,
            passed=True,
            score_ratio=1.0,
            transcribed_steps=[],
            grading_mode="ai_rubric_strict",
            confirmation_source_request_id=context["confirmation_source_request_id"],
        )
        practice = PracticeStore(db_path)
        with practice.connect() as conn:
            version = conn.execute(
                "SELECT version FROM practice_review_state WHERE entry_id=?", (outcome.entry_id,)
            ).fetchone()[0]
        result = practice.review(
            outcome.entry_id,
            "confirm_calc_kp1",
            version,
            "good",
            answer,
            now=t0 + DAY + 10,
            grade_token=token,
        )
        assert result["confirmed_after_delay"]
    # Now record 3 deterministic passes (`grading_method="math_verify"`) across days so `kp_1` reaches verified mastery
    for idx in range(3):
        await record_assessment(
            AssessmentRecord(
                source="mastery_path",
                origin_type="conversation",
                session_id="sess_mp_1",
                turn_id=f"turn_det_{idx}",
                question_id=f"q_kp1_det_{idx}",
                assessment_type="quiz",
                question=r"Compute $\frac{d}{dx}\sin(3x)$.",
                question_type="short_answer",
                user_answer=r"3\cos(3x)",
                correct_answer="3*cos(3*x)",
                result="correct",
                is_correct=True,
                mastery_path_id="calc_path_r67",
                knowledge_point_id="kp_1",
                section_title="Chain Rule Concept",
                grading_method="math_verify",
                created_at=t0 + (idx + 2) * DAY,
            )
        )

    kc_verified = compute_kc_mastery_states(db_path, now=t0 + 4.1 * DAY)
    assert kc_verified[kc_id]["pending_confirmation"] is False
    assert kc_verified[kc_id]["p_mastery"] >= 0.85

    # Q2: Fast-forward two years without review -> live BKT decays and flags `decaying`,
    # while `kp_2` stays unlocked as `next_objective`!
    t_future = t0 + 730 * DAY
    kc_decayed = compute_kc_mastery_states(db_path, now=t_future)
    assert kc_decayed[kc_id]["decaying"] is True
    assert kc_decayed[kc_id]["p_mastery"] < 0.72

    loaded_future = lstore.load("calc_path_r67")
    assert loaded_future is not None
    # Remove any path-internal review_queue item to verify prerequisite locking specifically:
    loaded_future.review_queue.clear()
    nxt_future = learning_policy.next_objective(loaded_future, now=t_future)
    assert nxt_future.knowledge_point_id == "kp_2"

    overlay_future = _overlay_kc_states_on_summary(
        learning_policy.map_summary(loaded_future, now=t_future),
        kc_decayed,
        path_id="calc_path_r67",
    )
    kp1_future = overlay_future["modules"][0]["knowledge_points"][0]
    assert kp1_future["status"] == "mastered"  # Downstream prerequisites stay unlocked!
    assert kp1_future["retention_state"] == "decaying"


def test_scheduler_for_progress_shares_active_personalized_19_weight_fsrs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When local 19-weight FSRS-5 parameters are active, Mastery Path uses them automatically."""
    db_path = tmp_path / "sessions.db"
    from deeptutor.services.path_service import get_path_service

    monkeypatch.setattr(get_path_service(), "get_chat_history_db", lambda: db_path)
    store = SQLiteSessionStore(db_path=db_path)
    monkeypatch.setattr(
        "deeptutor.services.session.get_sqlite_session_store",
        lambda: store,
    )

    custom_weights = [
        0.52, 1.40, 3.60, 16.5, 7.10, 0.51, 1.45, 0.01, 1.55, 0.14,
        1.02, 1.95, 0.11, 0.29, 2.25, 0.24, 2.99, 0.50, 0.65,
    ]
    import json

    with sqlite3.connect(db_path) as conn:
        ensure_personalized_fsrs_table(conn)
        conn.execute(
            """INSERT INTO practice_personalized_fsrs(
                singleton_id, active, weights_json, valid_reviews_at_fit,
                default_holdout_log_loss, personalized_holdout_log_loss, fitted_at
            ) VALUES (1, 1, ?, 120, 0.51, 0.44, 1760000000.0)""",
            (json.dumps(custom_weights),),
        )
        conn.commit()

    progress = LearningProgress(book_id="p_fsrs_shared", name="Shared FSRS")
    sched = scheduler_for_progress(progress)
    assert isinstance(sched, FSRSScheduler)
    assert len(sched.weights) == 21
    assert list(sched.weights[:19]) == pytest.approx(custom_weights)
