"""Tests for qualitative anti-gaming gates, 4D confidence scoring, and outbox/store invariants."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from deeptutor.learning.assessment import (
    AssessmentRecord,
    _sync_assessment_to_unified_practice_evidence,
)
from deeptutor.learning.confidence import compute_kc_confidence, confidence_tier_from_score
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.learning.scheduler import normalize_fsrs_weights
from deeptutor.learning.service import LearningService
from deeptutor.learning.storage import LearningStore
from deeptutor.services.cognition.identity import resolve_or_mint_kc
from deeptutor.services.cognition.outbox import drain_cognitive_outbox
from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.cognition.store import _weights, append_cognitive_evidence
from deeptutor.services.practice.scheduler import compute_retrievability
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_confidence_4d_strict_monotonicity_and_fsrs_integration() -> None:
    """4D continuous confidence is strictly monotonic in all 4 dimensions with zero deadzone."""
    # Dimension 1: Mastery (p_known)
    m_scores = [
        compute_kc_confidence(p_known=p, elapsed_days=1.0, stability_days=5.0, verified_attempts=2)["confidence"]
        for p in (0.05, 0.25, 0.50, 0.75, 0.95)
    ]
    assert all(m_scores[i] < m_scores[i + 1] for i in range(len(m_scores) - 1))

    # Dimension 2: Freshness uses FSRS compute_retrievability directly when FSRS state exists
    r_3 = compute_retrievability(3.0, 5.0)
    r_30 = compute_retrievability(30.0, 5.0)
    assert r_3 is not None and r_30 is not None
    c_fresh = compute_kc_confidence(p_known=0.90, elapsed_days=3.0, stability_days=5.0, verified_attempts=2)
    c_stale = compute_kc_confidence(p_known=0.90, elapsed_days=30.0, stability_days=5.0, verified_attempts=2)
    assert abs(c_fresh["factors"]["f_fresh"] - r_3) < 1e-6
    assert abs(c_stale["factors"]["f_fresh"] - r_30) < 1e-6
    assert c_fresh["confidence"] > c_stale["confidence"]

    # Smooth exponential fallback when stability_days is absent
    c_no_fsrs_new = compute_kc_confidence(p_known=0.80, elapsed_days=1.0, verified_attempts=1)
    c_no_fsrs_old = compute_kc_confidence(p_known=0.80, elapsed_days=20.0, verified_attempts=1)
    assert c_no_fsrs_new["factors"]["f_fresh"] > c_no_fsrs_old["factors"]["f_fresh"]
    assert c_no_fsrs_new["confidence"] > c_no_fsrs_old["confidence"]

    # Dimension 3: Evidence strength (unhinted verified attempts + delayed bonus - hints - pending)
    e0 = compute_kc_confidence(p_known=0.80, elapsed_days=1.0, stability_days=5.0, verified_attempts=0)
    e1 = compute_kc_confidence(p_known=0.80, elapsed_days=1.0, stability_days=5.0, verified_attempts=1)
    e3 = compute_kc_confidence(p_known=0.80, elapsed_days=1.0, stability_days=5.0, verified_attempts=3)
    e3_del = compute_kc_confidence(
        p_known=0.80, elapsed_days=1.0, stability_days=5.0, verified_attempts=3, delayed_verified=True
    )
    e_hinted = compute_kc_confidence(
        p_known=0.80, elapsed_days=1.0, stability_days=5.0, verified_attempts=2, assisted_attempts=4
    )
    e_pending = compute_kc_confidence(
        p_known=0.80, elapsed_days=1.0, stability_days=5.0, verified_attempts=2, pending_confirmation=True
    )
    e_clean2 = compute_kc_confidence(p_known=0.80, elapsed_days=1.0, stability_days=5.0, verified_attempts=2)
    assert e0["confidence"] < e1["confidence"] < e3["confidence"] < e3_del["confidence"]
    assert e_hinted["confidence"] < e_clean2["confidence"]
    assert e_pending["confidence"] < e_clean2["confidence"]

    # Dimension 4: Calibration (Brier score, overconfident rate, recent lapses)
    cal_good = compute_kc_confidence(p_known=0.85, elapsed_days=1.0, stability_days=5.0, verified_attempts=2, cbm_brier=0.05)
    cal_mid = compute_kc_confidence(p_known=0.85, elapsed_days=1.0, stability_days=5.0, verified_attempts=2, cbm_brier=0.35)
    cal_bad = compute_kc_confidence(
        p_known=0.85, elapsed_days=1.0, stability_days=5.0, verified_attempts=2, cbm_brier=0.70, overconfident_rate=0.4, recent_lapses=2
    )
    assert cal_good["confidence"] > cal_mid["confidence"] > cal_bad["confidence"]

    assert confidence_tier_from_score(0.85) == "high"
    assert confidence_tier_from_score(0.60) == "medium"
    assert confidence_tier_from_score(0.30) == "low"
    assert confidence_tier_from_score(0.10) == "unverified"


def _setup_cognition_and_path(
    tmp_path: Path, kp_id: str = "kp_concept"
) -> tuple[Path, LearningStore, str, str]:
    db_path = tmp_path / "cognition.sqlite"
    store = LearningStore(root=tmp_path / "learning")
    path_id = "path_anti_gaming"
    progress = LearningProgress(
        book_id=path_id,
        name="Anti Gaming Path",
        modules=[
            LearningModule(
                id="m1",
                name="Module 1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id=kp_id,
                        name="Chain Rule",
                        type=KnowledgeType.CONCEPT,
                        module_id="m1",
                    )
                ],
            )
        ],
        knowledge_types={kp_id: KnowledgeType.CONCEPT},
    )
    store.save(progress)
    with sqlite3.connect(db_path) as conn:
        ensure_cognition_schema(conn)
        kc_id = resolve_or_mint_kc(
            conn,
            workspace_id="default",
            label="Chain Rule",
            user_id="local",
            path_id=path_id,
            objective_id=kp_id,
        )
        conn.commit()
    return db_path, store, path_id, kc_id


def test_outbox_blocks_provisional_qualitative_promotion_and_preserves_baseline(tmp_path: Path) -> None:
    """L5 closure: provisional rubric does NOT unlock qualitative_mastery on clean path,
    confirmation upgrades to confirmed and unlocks, and pre-existing baseline is preserved."""
    db_path, store, path_id, kc_id = _setup_cognition_and_path(tmp_path)
    now = time.time()

    with sqlite3.connect(db_path) as conn:
        append_cognitive_evidence(
            conn,
            user_id="local",
            workspace_id="default",
            event={
                "event_id": "ev_qual_prov_1",
                "kc_id": kc_id,
                "source_brain": "mastery_path",
                "path_id": path_id,
                "objective_id": "kp_concept",
                "event_kind": "qualitative_rubric",
                "is_correct": 1,
                "grading_tier": "rubric_verified",
                "hint_level": 0,
                "observed_at": now,
            },
        )
        row = conn.execute(
            "SELECT qualitative_status, pending_confirmation, epistemic_tier FROM learner_kc_state WHERE kc_id=?",
            (kc_id,),
        ).fetchone()
        assert row == ("provisional", 1, "provisional_mastered")
        conn.commit()

    drained = drain_cognitive_outbox(db_path, user_id="local", workspace_id="default", store=store)
    assert drained >= 1
    clean_prog = store.load(path_id)
    assert clean_prog is not None
    # L5 sealed: provisional rubric must NOT unlock qualitative_mastery or inflate mastery_levels >= 0.9
    assert not clean_prog.qualitative_mastery.get("kp_concept", False)
    assert float(clean_prog.mastery_levels.get("kp_concept", 0.0)) < 0.9

    # Separate clean path: provisional rubric does NOT unlock qualitative_mastery or inflate >= 0.9;
    # delayed confirmation_check upgrades to confirmed and unlocks mastery.
    with sqlite3.connect(db_path) as conn:
        append_cognitive_evidence(
            conn,
            user_id="local",
            workspace_id="default",
            event={
                "event_id": "ev_qual_confirm_1",
                "kc_id": kc_id,
                "source_brain": "closed_book",
                "path_id": path_id,
                "objective_id": "kp_concept",
                "event_kind": "confirmation_check",
                "is_correct": 1,
                "grading_tier": "deterministic",
                "is_closed_book": 1,
                "hint_level": 0,
                "observed_at": now + 90000,
            },
        )
        row2 = conn.execute(
            "SELECT qualitative_status, pending_confirmation FROM learner_kc_state WHERE kc_id=?",
            (kc_id,),
        ).fetchone()
        assert row2 == ("confirmed", 0)
        conn.commit()

    drain_cognitive_outbox(db_path, user_id="local", workspace_id="default", store=store)
    confirmed_prog = store.load(path_id)
    assert confirmed_prog is not None
    assert confirmed_prog.qualitative_mastery.get("kp_concept") is True

    # Separate path with explicit pre-existing baseline BEFORE first cognitive projection:
    # draining provisional rubric MUST preserve pre-existing baseline!
    base_db = tmp_path / "cognition_base.sqlite"
    base_path_id = "path_explicit_baseline"
    base_prog = LearningProgress(
        book_id=base_path_id,
        name="Explicit Baseline",
        modules=[
            LearningModule(
                id="m1",
                name="Module 1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_base",
                        name="Base Concept",
                        type=KnowledgeType.CONCEPT,
                        module_id="m1",
                    )
                ],
            )
        ],
        knowledge_types={"kp_base": KnowledgeType.CONCEPT},
        qualitative_mastery={"kp_base": True},
        mastery_levels={"kp_base": 0.85},
    )
    store.save(base_prog)
    with sqlite3.connect(base_db) as conn:
        ensure_cognition_schema(conn)
        base_kc_id = resolve_or_mint_kc(
            conn,
            workspace_id="default",
            label="Base Concept",
            user_id="local",
            path_id=base_path_id,
            objective_id="kp_base",
        )
        append_cognitive_evidence(
            conn,
            user_id="local",
            workspace_id="default",
            event={
                "event_id": "ev_qual_prov_base",
                "kc_id": base_kc_id,
                "source_brain": "mastery_path",
                "path_id": base_path_id,
                "objective_id": "kp_base",
                "event_kind": "qualitative_rubric",
                "is_correct": 1,
                "grading_tier": "rubric_verified",
                "hint_level": 0,
                "observed_at": now + 10,
            },
        )
        conn.commit()
    drain_cognitive_outbox(base_db, user_id="local", workspace_id="default", store=store)
    preserved = store.load(base_path_id)
    assert preserved is not None
    assert preserved.qualitative_mastery["kp_base"] is True
    assert preserved.mastery_levels["kp_base"] >= 0.85


def test_negative_qualitative_rubric_revokes_provisional_without_quiz_penalty(tmp_path: Path) -> None:
    """Negative qualitative_rubric revokes provisional status without deterministic BKT/FSRS quiz penalty."""
    db_path, _, _, kc_id = _setup_cognition_and_path(tmp_path)
    now = time.time()
    with sqlite3.connect(db_path) as conn:
        # First give one deterministic quiz pass so BKT/verified_attempts are non-trivial
        append_cognitive_evidence(
            conn,
            user_id="local",
            workspace_id="default",
            event={
                "event_id": "ev_det_1",
                "kc_id": kc_id,
                "source_brain": "practice",
                "event_kind": "quiz_attempt",
                "is_correct": 1,
                "grading_tier": "deterministic",
                "observed_at": now,
            },
        )
        append_cognitive_evidence(
            conn,
            user_id="local",
            workspace_id="default",
            event={
                "event_id": "ev_qual_pos",
                "kc_id": kc_id,
                "source_brain": "mastery_path",
                "event_kind": "qualitative_rubric",
                "is_correct": 1,
                "grading_tier": "rubric_verified",
                "observed_at": now + 5,
            },
        )
        before = conn.execute(
            "SELECT bkt_p_known, verified_attempts, qualitative_status, pending_confirmation FROM learner_kc_state WHERE kc_id=?",
            (kc_id,),
        ).fetchone()
        assert before is not None and before[2] == "provisional" and before[3] == 1

        # Now fail a qualitative rubric check
        append_cognitive_evidence(
            conn,
            user_id="local",
            workspace_id="default",
            event={
                "event_id": "ev_qual_neg",
                "kc_id": kc_id,
                "source_brain": "mastery_path",
                "event_kind": "qualitative_rubric",
                "is_correct": 0,
                "grading_tier": "rubric_verified",
                "observed_at": now + 10,
            },
        )
        after = conn.execute(
            "SELECT bkt_p_known, verified_attempts, qualitative_status, pending_confirmation FROM learner_kc_state WHERE kc_id=?",
            (kc_id,),
        ).fetchone()
        assert after is not None
        assert after[2] == "revoked"
        assert after[3] == 0
        # BKT and verified_attempts are unchanged (no deterministic quiz penalty applied)
        assert after[0] == before[0]
        assert after[1] == before[1]


def test_store_weights_resolves_cached_personalized_fsrs_weights(tmp_path: Path) -> None:
    """cognition.store._weights(conn) picks up personalized weights from practice_personalized_fsrs."""
    db_path = tmp_path / "weights.sqlite"
    custom_weights = [round(0.61 + 0.01 * i, 4) for i in range(21)]
    expected_weights = list(normalize_fsrs_weights(custom_weights))
    with sqlite3.connect(db_path) as conn:
        ensure_cognition_schema(conn)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS practice_personalized_fsrs (
                singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
                weights_json TEXT NOT NULL,
                fit_rmse REAL NOT NULL DEFAULT 0.0,
                review_count INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                updated_at REAL NOT NULL
            )"""
        )
        conn.execute(
            "INSERT INTO practice_personalized_fsrs (singleton_id, weights_json, fit_rmse, review_count, active, updated_at) VALUES (1, ?, 0.1, 40, 1, ?)",
            (json.dumps(custom_weights), time.time()),
        )
        conn.commit()
        loaded = _weights(conn)
        assert list(loaded) == expected_weights


def test_assessment_gap4_llm_failure_emits_qualitative_rubric_verified(tmp_path: Path) -> None:
    """Gap #4: LLM-only assessment with is_correct=False STILL emits qualitative_rubric + rubric_verified."""
    db_path = tmp_path / "practice_and_cognition.sqlite"
    SQLiteSessionStore(db_path=db_path)
    now = time.time()
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        ensure_cognition_schema(conn)
        conn.execute(
            """INSERT INTO notebook_entries (
                origin_type, origin_ref, turn_id, question_id, question, user_answer,
                material_id, knowledge_point_id, created_at, updated_at
            ) VALUES ('reading', 'ref_1', 't_1', 'q_gap4', 'Explain ATP synthase', 'Wrong', 'mat_bio_1', 'kp_cell_resp', ?, ?)""",
            (now, now),
        )
        entry_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        resolve_or_mint_kc(
            conn,
            workspace_id="default",
            label="ATP Synthase",
            user_id="local",
            objective_id="kp_cell_resp",
        )
        conn.commit()

    rec = AssessmentRecord(
        attempt_id="att_gap4_fail",
        question_id="q_gap4",
        session_id="sess_gap4",
        source="reading",
        material_id="mat_bio_1",
        knowledge_point_id="kp_cell_resp",
        question="Explain ATP synthase",
        user_answer="Wrong explanation",
        assessment_type="qualitative",
        grading_method="model_semantic_assessment",
        result="incorrect",
        created_at=now + 5,
    )
    _sync_assessment_to_unified_practice_evidence(
        db_path,
        record=rec,
        entry_id=entry_id,
        result="incorrect",
        attempt_id="att_gap4_fail",
        mastery_path_id="",
        knowledge_point_id="kp_cell_resp",
    )

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT event_kind, grading_tier, is_correct FROM cognitive_evidence_log WHERE objective_id='kp_cell_resp'"
        ).fetchone()
        assert row == ("qualitative_rubric", "rubric_verified", 0)


def test_service_record_qualitative_dual_verification_anti_gaming(tmp_path: Path) -> None:
    """Direct explanation or hinted pass cannot unlock qualitative mastery until different-angle unprompted pass."""
    store = LearningStore(root=tmp_path / "learning")
    svc = LearningService(store)
    kp = KnowledgePoint(
        id="kp_thermo",
        name="Second Law",
        type=KnowledgeType.CONCEPT,
        module_id="m1",
    )
    progress = LearningProgress(
        book_id="book_qual_gate",
        name="Thermo",
        modules=[LearningModule(id="m1", name="M1", order=1, knowledge_points=[kp])],
        knowledge_types={"kp_thermo": KnowledgeType.CONCEPT},
        explained_objectives={"kp_thermo": {"angle": "canonical", "coverage": "full"}},
    )
    store.save(progress)

    # 1. Hinted pass -> blocked
    p1 = svc.record_qualitative_for_path(
        "book_qual_gate",
        "kp_thermo",
        passed=True,
        evidence="With hints",
        hints_used=1,
        angle="canonical",
    )
    assert not p1.qualitative_mastery.get("kp_thermo", False)
    assert float(p1.mastery_levels.get("kp_thermo", 0.0)) <= 0.8

    # 2. Single same-angle unhinted pass after direct explanation -> STILL blocked (needs different angle + 2nd independent pass)
    p2 = svc.record_qualitative_for_path(
        "book_qual_gate",
        "kp_thermo",
        passed=True,
        evidence="Repeated canonical wording",
        hints_used=0,
        independent=True,
        unprompted_recall=True,
        angle="canonical",
    )
    assert not p2.qualitative_mastery.get("kp_thermo", False)

    # 3. Independent unprompted pass from a different angle -> unlocks dual verification!
    p3 = svc.record_qualitative_for_path(
        "book_qual_gate",
        "kp_thermo",
        passed=True,
        evidence="Applied entropy increase to irreversible Carnot engine",
        hints_used=0,
        independent=True,
        unprompted_recall=True,
        angle="transfer_counterexample",
    )
    assert p3.qualitative_mastery.get("kp_thermo") is True
    assert p3.mastery_levels["kp_thermo"] >= 1.0
