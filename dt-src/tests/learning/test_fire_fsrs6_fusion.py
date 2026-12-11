"""Comprehensive behavioral & invariant tests for FIRe x FSRS-6 fusion & zero-FSRS guards."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time

import pytest

from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningEvidence,
    LearningModule,
    LearningProgress,
    PendingQuestion,
)
from deeptutor.learning.scheduler import (
    DEFAULT_FSRS_WEIGHTS,
    FSRSScheduler,
    compute_fire_fsrs_update,
)
from deeptutor.learning.service import LearningService
from deeptutor.learning.storage import LearningStore
from deeptutor.reading.store import ReadingStore
from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.cognition.repairs import reconcile_mastery_repair
from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.cognition.store import append_cognitive_evidence, rebuild_kc_projections
from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.practice.closed_loop_engine.diagnostics import (
    propagate_fire_implicit_credit,
)
from deeptutor.services.practice.experiments import assign_kc_arm, update_experiment_config
from deeptutor.services.practice.scheduler import (
    DAY,
    compute_card_retrievability,
    save_study_target,
    schedule,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _seed_material_manifest(
    reading_store: ReadingStore,
    *,
    seed_key: str,
    title: str,
    material_kind: str,
) -> str:
    content_id = hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:16]
    mat_dir = reading_store.root / content_id
    (mat_dir / "units").mkdir(parents=True, exist_ok=True)
    (mat_dir / "units" / "0001.txt").write_text("sample content", encoding="utf-8")
    (mat_dir / "outline.json").write_text("[]", encoding="utf-8")
    manifest = {
        "material_id": content_id,
        "title": title,
        "filename": f"{content_id}.txt",
        "source_type": "upload",
        "source_kind": "file",
        "render_mode": "text",
        "extractor": "plain_text",
        "unit": "page",
        "unit_count": 1,
        "revision": 1,
        "material_kind": material_kind,
        "classification_source": "user",
        "paper_meta": {"title": title} if material_kind == "paper" else {},
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    (mat_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return content_id


def _insert_kc_and_edge(
    conn: sqlite3.Connection,
    *,
    user: str,
    workspace: str,
    src_kc: str,
    dst_kc: str,
    weight: float = 1.0,
) -> None:
    now = 1_700_000_000.0
    for kc in (src_kc, dst_kc):
        conn.execute(
            """INSERT OR IGNORE INTO cognitive_kcs(
                kc_id, workspace_id, user_id, canonical_slug, display_name,
                domain_tag, knowledge_type, status, origin_kind, refinement_tier,
                initial_prior, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'stem_atlas:calc', 'concept', 'active', 'bootstrap', 'structured', 0.25, ?, ?)""",
            (kc, workspace, user, kc, kc, now, now),
        )
    conn.execute(
        """INSERT OR IGNORE INTO kc_graph_edges(
            edge_id, workspace_id, user_id, src_kc_id, dst_kc_id, edge_type, weight,
            source_path_id, created_at
        ) VALUES (?, ?, ?, ?, ?, 'prerequisite_of', ?, '', ?)""",
        (f"edge_{src_kc}_{dst_kc}", workspace, user, src_kc, dst_kc, weight, now),
    )


def _insert_notebook_entry(
    conn: sqlite3.Connection,
    *,
    kc_id: str,
    material_id: str,
    stability: float,
    due_at: float,
    last_review_at: float,
    review_count: int = 2,
    suppress_fsrs: int = 0,
) -> int:
    cur = conn.execute(
        """INSERT INTO notebook_entries(
            origin_type, origin_ref, question_id, question_type, options_json,
            question, correct_answer, knowledge_point_id, material_id,
            is_correct, result, suppress_fsrs, created_at, updated_at
        ) VALUES ('manual', ?, ?, 'choice', '{"A": "42", "B": "0"}', 'Q?', 'A', ?, ?, 1, 'correct', ?, ?, ?)""",
        (
            f"ref_{kc_id}_{material_id}",
            f"qid_{kc_id}_{material_id}",
            kc_id,
            material_id,
            suppress_fsrs,
            last_review_at,
            last_review_at,
        ),
    )
    entry_id = int(cur.lastrowid)
    conn.execute(
        """INSERT INTO practice_review_state(
            entry_id, first_wrong_at, stability, difficulty, card_state, due_at, last_review_at,
            interval_days, review_count, is_mistake, suspended,
            last_explicit_stability, consecutive_implicit_count, version
        ) VALUES (?, ?, ?, 0.4, 'review', ?, ?, ?, ?, 0, 0, ?, 0, 1)""",
        (entry_id, last_review_at, stability, due_at, last_review_at, stability, review_count, stability),
    )
    return entry_id


def test_fire_four_zombie_guards_fractional_anchor_overdue_and_exam_caps() -> None:
    t0 = 1_700_000_000.0
    now = t0 + 8.0 * DAY
    s_cur = 10.0

    # Normal FIRe update: fractional virtual anchor t_eff < now, bounded step <= min(0.35*S, 10d)
    res = compute_fire_fsrs_update(
        stability_days=s_cur,
        difficulty_d10=4.0,
        last_review_at=t0,
        effective_anchor_at=None,
        old_due_at=t0 + 10.0 * DAY,
        last_explicit_stability=s_cur,
        consecutive_implicit_count=0,
        last_fire_credit_at=None,
        w_eff=0.40,
        now=now,
        desired_retention=0.90,
        weights=DEFAULT_FSRS_WEIGHTS,
        seconds_per_unit=DAY,
    )
    assert res["applied"] is True
    assert t0 < res["t_eff"] < now
    assert res["s_new"] <= s_cur + min(0.35 * s_cur, 10.0)
    assert res["s_new"] <= min(1.80 * s_cur, 90.0)
    assert res["new_implicit_count"] == 1

    # Guard 1 & Guard 4: large stability near ceiling is capped at min(0.35*S, 10d) & 1.80*S_exp & 90d
    res_ceil = compute_fire_fsrs_update(
        stability_days=88.0,
        difficulty_d10=2.0,
        last_review_at=t0,
        effective_anchor_at=None,
        old_due_at=t0 + 88.0 * DAY,
        last_explicit_stability=50.0,
        consecutive_implicit_count=0,
        last_fire_credit_at=None,
        w_eff=0.60,
        now=t0 + 70.0 * DAY,
        seconds_per_unit=DAY,
    )
    assert res_ceil["applied"] is True
    assert res_ceil["s_new"] <= min(1.80 * 50.0, 90.0)

    # Guard 2a: daily cooldown (< 24h)
    res_cool = compute_fire_fsrs_update(
        stability_days=s_cur,
        difficulty_d10=4.0,
        last_review_at=t0,
        effective_anchor_at=res["t_eff"],
        old_due_at=res["new_due"],
        last_explicit_stability=s_cur,
        consecutive_implicit_count=1,
        last_fire_credit_at=now - 3600.0,
        w_eff=0.40,
        now=now,
        seconds_per_unit=DAY,
    )
    assert res_cool["applied"] is False
    assert res_cool["reason"] == "cooldown_24h"

    # Guard 2b: cumulative 24h weight sum > 0.75
    res_wcap = compute_fire_fsrs_update(
        stability_days=s_cur,
        difficulty_d10=4.0,
        last_review_at=t0,
        effective_anchor_at=None,
        old_due_at=t0 + 10.0 * DAY,
        last_explicit_stability=s_cur,
        consecutive_implicit_count=0,
        last_fire_credit_at=None,
        w_eff=0.40,
        now=now,
        recent_24h_weight_sum=0.40,
        seconds_per_unit=DAY,
    )
    assert res_wcap["applied"] is False
    assert res_wcap["reason"] == "daily_weight_cap"

    # Guard 3: consecutive_implicit_count >= 2
    res_streak = compute_fire_fsrs_update(
        stability_days=s_cur,
        difficulty_d10=4.0,
        last_review_at=t0,
        effective_anchor_at=res["t_eff"],
        old_due_at=res["new_due"],
        last_explicit_stability=s_cur,
        consecutive_implicit_count=2,
        last_fire_credit_at=now - 2.0 * DAY,
        w_eff=0.40,
        now=now,
        seconds_per_unit=DAY,
    )
    assert res_streak["applied"] is False
    assert res_streak["reason"] == "consecutive_implicit_cap"

    # High retrievability suppression (R > 0.96)
    res_high_r = compute_fire_fsrs_update(
        stability_days=30.0,
        difficulty_d10=4.0,
        last_review_at=t0,
        effective_anchor_at=None,
        old_due_at=t0 + 30.0 * DAY,
        last_explicit_stability=30.0,
        consecutive_implicit_count=0,
        last_fire_credit_at=None,
        w_eff=0.40,
        now=t0 + 0.0005 * DAY,
        seconds_per_unit=DAY,
    )
    assert res_high_r["applied"] is False
    assert res_high_r["reason"] == "recently_reviewed_high_r"

    # Deep overdue protection: never clear debt or push past now
    deep_now = t0 + 25.0 * DAY
    old_due_deep = t0 + 10.0 * DAY
    res_overdue = compute_fire_fsrs_update(
        stability_days=10.0,
        difficulty_d10=4.0,
        last_review_at=t0,
        effective_anchor_at=None,
        old_due_at=old_due_deep,
        last_explicit_stability=10.0,
        consecutive_implicit_count=0,
        last_fire_credit_at=None,
        w_eff=0.40,
        now=deep_now,
        seconds_per_unit=DAY,
    )
    assert res_overdue["applied"] is True
    assert old_due_deep <= res_overdue["new_due"] <= deep_now

    # Exam caps: <=1d freezes due_at; 2..180d caps at now + (days_to_exam - 1) * DAY
    res_exam1 = compute_fire_fsrs_update(
        stability_days=10.0,
        difficulty_d10=4.0,
        last_review_at=t0,
        effective_anchor_at=None,
        old_due_at=t0 + 10.0 * DAY,
        last_explicit_stability=10.0,
        consecutive_implicit_count=0,
        last_fire_credit_at=None,
        w_eff=0.40,
        now=now,
        days_to_exam=1,
        seconds_per_unit=DAY,
    )
    assert res_exam1["applied"] is False
    assert res_exam1["reason"] == "exam_freeze"

    res_exam5 = compute_fire_fsrs_update(
        stability_days=10.0,
        difficulty_d10=4.0,
        last_review_at=t0,
        effective_anchor_at=None,
        old_due_at=t0 + 10.0 * DAY,
        last_explicit_stability=10.0,
        consecutive_implicit_count=0,
        last_fire_credit_at=None,
        w_eff=0.60,
        now=now,
        days_to_exam=5,
        seconds_per_unit=DAY,
    )
    assert res_exam5["applied"] is True
    assert res_exam5["new_due"] <= now + 4.0 * DAY


def test_dual_interval_isolation_self_report_and_replay() -> None:
    sched = FSRSScheduler(desired_retention=0.90)
    t0 = 1_700_000_000.0
    st = sched.get_initial_state(KnowledgeType.CONCEPT, now=t0)
    ev1 = LearningEvidence(
        knowledge_point_id="kp_a",
        timestamp=t0 + 1.0 * DAY,
        assessment_type="quiz",
        result="correct",
        quality=0.85,
    )
    sched.schedule_review(st, KnowledgeType.CONCEPT, ev1)
    s_exp = st.stability
    t_exp = ev1.timestamp
    assert st.last_explicit_stability == pytest.approx(s_exp)
    assert st.effective_anchor_at is None

    # Apply fire_implicit later -> last_review_at unchanged, effective_anchor_at set, replay consumes fire_gamma
    fire_ev = LearningEvidence(
        knowledge_point_id="kp_a",
        timestamp=t_exp + 3.0 * DAY,
        assessment_type="review",
        result="correct",
        quality=0.85,
        source="fire_implicit",
        fire_gamma=0.40,
        fire_source_question_id="q_parent",
    )
    sched.schedule_review(st, KnowledgeType.CONCEPT, fire_ev)
    assert st.last_review_at == t_exp
    assert st.effective_anchor_at is not None and st.effective_anchor_at > t_exp
    assert st.consecutive_implicit_count == 1
    assert st.stability >= s_exp

    # Replay consumes fire_gamma deterministically
    st_replayed = sched.replay(KnowledgeType.CONCEPT, [ev1, fire_ev])
    assert math.isclose(st_replayed.stability, st.stability, rel_tol=1e-6)
    assert math.isclose(st_replayed.next_review_at, st.next_review_at, rel_tol=1e-6)

    # Explicit non-same-session review resets FIRe fields & uses memory_elapsed
    ev2 = LearningEvidence(
        knowledge_point_id="kp_a",
        timestamp=t_exp + 4.0 * DAY,
        assessment_type="review",
        result="correct",
        quality=0.90,
    )
    sched.schedule_review(st, KnowledgeType.CONCEPT, ev2)
    assert st.effective_anchor_at is None
    assert st.consecutive_implicit_count == 0
    assert st.last_explicit_stability == pytest.approx(st.stability)

    # Practice scheduler preserves FIRe fields on self_report and resets on explicit grade
    p_now = t0 + 10.0 * DAY
    card_row = {
        "stability": 12.0,
        "difficulty": 0.4,
        "interval_days": 12.0,
        "due_at": t0 + 12.0 * DAY,
        "last_review_at": t0,
        "review_count": 2,
        "lapse_count": 0,
        "is_mistake": 0,
        "effective_anchor_at": t0 + 3.0 * DAY,
        "last_explicit_stability": 10.0,
        "consecutive_implicit_count": 1,
    }
    assert compute_card_retrievability(card_row, now=p_now) > compute_card_retrievability(
        {**card_row, "effective_anchor_at": None}, now=p_now
    )
    res_self = schedule(card_row, rating="good", now=p_now, self_report=True)
    assert res_self["effective_anchor_at"] == pytest.approx(t0 + 3.0 * DAY)
    assert res_self["consecutive_implicit_count"] == 1
    res_good = schedule(card_row, rating="good", now=p_now, self_report=False)
    assert res_good["effective_anchor_at"] is None
    assert res_good["consecutive_implicit_count"] == 0
    assert res_good["last_explicit_stability"] == pytest.approx(res_good["stability"])


def test_experiment_default_bkt_non_pollution_two_hop_paper_overview_and_undo_sync(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))

    # 1. Experiment arm defaults to treatment
    assert assign_kc_arm("exp_fire_credit", "calc.lim.eval") == "treatment"
    update_experiment_config("exp_fire_credit", override="control")
    assert assign_kc_arm("exp_fire_credit", "calc.lim.eval") == "control"
    update_experiment_config("exp_fire_credit", override="auto")

    db_path = tmp_path / "app.db"
    SQLiteSessionStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        conn.commit()
    rstore = ReadingStore()
    book_mat = _seed_material_manifest(rstore, seed_key="book1", title="Calc Book", material_kind="general")
    paper_mat = _seed_material_manifest(rstore, seed_key="paper1", title="Research Paper", material_kind="paper")
    overview_mat = _seed_material_manifest(rstore, seed_key="ov1", title="Overview Book", material_kind="general")

    t0 = 1_700_000_000.0
    now = t0 + 8.0 * DAY
    save_study_target(overview_only_no_debt=True, material_id=overview_mat, now=now)

    user, workspace = scope_keys(None, None)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        ensure_cognition_schema(conn)
        # Diamond DAG: kc_leaf -> kc_mid1, kc_mid2 -> kc_root
        _insert_kc_and_edge(conn, user=user, workspace=workspace, src_kc="kc_mid1", dst_kc="kc_leaf", weight=1.0)
        _insert_kc_and_edge(conn, user=user, workspace=workspace, src_kc="kc_mid2", dst_kc="kc_leaf", weight=1.0)
        _insert_kc_and_edge(conn, user=user, workspace=workspace, src_kc="kc_root", dst_kc="kc_mid1", weight=1.0)
        _insert_kc_and_edge(conn, user=user, workspace=workspace, src_kc="kc_root", dst_kc="kc_mid2", weight=1.0)
        # Paper and overview edges
        _insert_kc_and_edge(conn, user=user, workspace=workspace, src_kc="kc_paper_p", dst_kc="kc_paper_c", weight=1.0)
        _insert_kc_and_edge(conn, user=user, workspace=workspace, src_kc="kc_ov_p", dst_kc="kc_ov_c", weight=1.0)

        src_id = _insert_notebook_entry(
            conn, kc_id="KC_LEAF", material_id=book_mat, stability=10.0, due_at=t0 + 10.0 * DAY, last_review_at=t0
        )
        mid1_id = _insert_notebook_entry(
            conn, kc_id="kc_mid1", material_id=book_mat, stability=10.0, due_at=t0 + 10.0 * DAY, last_review_at=t0
        )
        _insert_notebook_entry(
            conn, kc_id="kc_mid2", material_id=book_mat, stability=10.0, due_at=t0 + 10.0 * DAY, last_review_at=t0
        )
        root_id = _insert_notebook_entry(
            conn, kc_id="kc_root", material_id=book_mat, stability=10.0, due_at=t0 + 10.0 * DAY, last_review_at=t0
        )
        paper_src_id = _insert_notebook_entry(
            conn, kc_id="kc_paper_c", material_id=paper_mat, stability=10.0, due_at=t0 + 10.0 * DAY, last_review_at=t0
        )
        paper_tgt_id = _insert_notebook_entry(
            conn, kc_id="kc_paper_p", material_id=book_mat, stability=10.0, due_at=t0 + 10.0 * DAY, last_review_at=t0
        )
        ov_src_id = _insert_notebook_entry(
            conn, kc_id="kc_ov_c", material_id=book_mat, stability=10.0, due_at=t0 + 10.0 * DAY, last_review_at=t0
        )
        ov_tgt_id = _insert_notebook_entry(
            conn, kc_id="kc_ov_p", material_id=overview_mat, stability=10.0, due_at=t0 + 10.0 * DAY, last_review_at=t0
        )

        # Case-insensitive .casefold() match ("KC_LEAF" -> "kc_leaf") + 2-hop diamond propagation
        credited = propagate_fire_implicit_credit(
            conn,
            entry={"id": src_id, "knowledge_point_id": "KC_LEAF", "material_id": book_mat},
            request_id="req_fire_1",
            now=now,
            allowed_material_ids={book_mat, paper_mat, overview_mat},
        )
        assert "kc_mid1" in credited and "kc_root" in credited

        ev_root = conn.execute(
            "SELECT gamma, hop_depth FROM practice_implicit_credit_events WHERE target_entry_id = ?",
            (root_id,),
        ).fetchone()
        assert ev_root is not None
        # Diamond 2-hop: 2 paths * 0.15 = 0.30 (within <= 0.60 cap)
        assert math.isclose(ev_root["gamma"], 0.30, rel_tol=1e-4)
        assert ev_root["hop_depth"] == 2

        # BKT zero-pollution: rebuild_kc_projections skips fire_credit before total_attempts/last_evidence_at
        append_cognitive_evidence(
            conn,
            user_id=user,
            workspace_id=workspace,
            event={
                "kc_id": "kc_mid1",
                "material_id": book_mat,
                "source_brain": "mastery_path",
                "event_kind": "quiz_attempt",
                "is_correct": 1,
                "observed_at": t0,
            },
        )
        before_row = conn.execute(
            "SELECT bkt_p_known, total_attempts, last_evidence_at FROM learner_kc_state WHERE kc_id = 'kc_mid1'"
        ).fetchone()
        append_cognitive_evidence(
            conn,
            user_id=user,
            workspace_id=workspace,
            event={
                "kc_id": "kc_mid1",
                "material_id": book_mat,
                "source_brain": "fire_implicit",
                "event_kind": "fire_credit",
                "is_correct": 1,
                "observed_at": now + 50.0,
            },
        )
        rebuild_kc_projections(conn, user_id=user, workspace_id=workspace, kc_id="kc_mid1")
        after_row = conn.execute(
            "SELECT bkt_p_known, total_attempts, last_evidence_at FROM learner_kc_state WHERE kc_id = 'kc_mid1'"
        ).fetchone()
        assert after_row["total_attempts"] == before_row["total_attempts"]
        assert after_row["last_evidence_at"] == before_row["last_evidence_at"]
        assert math.isclose(after_row["bkt_p_known"], before_row["bkt_p_known"], rel_tol=1e-9)

        # Paper source & overview_only_no_debt target receive ZERO FIRe credit
        assert (
            propagate_fire_implicit_credit(
                conn,
                entry={"id": paper_src_id, "knowledge_point_id": "kc_paper_c", "material_id": paper_mat},
                request_id="req_paper",
                now=now,
                allowed_material_ids={book_mat, paper_mat, overview_mat},
            )
            == []
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM practice_implicit_credit_events WHERE target_entry_id = ?",
                (paper_tgt_id,),
            ).fetchone()[0]
            == 0
        )
        propagate_fire_implicit_credit(
            conn,
            entry={"id": ov_src_id, "knowledge_point_id": "kc_ov_c", "material_id": book_mat},
            request_id="req_ov",
            now=now,
            allowed_material_ids={book_mat, paper_mat, overview_mat},
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM practice_implicit_credit_events WHERE target_entry_id = ?",
                (ov_tgt_id,),
            ).fetchone()[0]
            == 0
        )
        conn.commit()

    # Deterministic sync replay preserves unrevoked implicit credit tail on top of explicit revlog
    sync_store = DeterministicSyncStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        sync_row = conn.execute(
            "SELECT due_at, stability, effective_anchor_at, consecutive_implicit_count FROM practice_review_state WHERE entry_id = ?",
            (mid1_id,),
        ).fetchone()
        expected_due = sync_row["due_at"]
    sync_store.replay_fsrs_revlog_idempotent(
        [
            {
                "request_id": "rev_sync_1",
                "entry_id": mid1_id,
                "rating": "good",
                "reviewed_at": t0,
            }
        ],
        session_db_path=db_path,
        allowed_material_ids={book_mat},
    )
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        replayed_row = conn.execute(
            "SELECT due_at, stability, effective_anchor_at, consecutive_implicit_count FROM practice_review_state WHERE entry_id = ?",
            (mid1_id,),
        ).fetchone()
        assert math.isclose(replayed_row["due_at"], expected_due, rel_tol=1e-6)
        assert replayed_row["consecutive_implicit_count"] == 1

    # Practice Undo genuinely reverts FIRe columns created by that review via ORDER BY id DESC
    pstore = PracticeStore(db_path)
    t_undo_rev = now + 2.0 * DAY
    pstore.review(src_id, "req_undo_1", 1, "good", "A", now=t_undo_rev)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        after_rev_state = conn.execute(
            "SELECT due_at, consecutive_implicit_count FROM practice_review_state WHERE entry_id = ?",
            (mid1_id,),
        ).fetchone()
        assert after_rev_state["consecutive_implicit_count"] == 2
        assert after_rev_state["due_at"] >= expected_due
    pstore.undo(src_id, "req_undo_1", now=t_undo_rev + 10.0)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        undone_state = conn.execute(
            "SELECT due_at, effective_anchor_at, stability, consecutive_implicit_count FROM practice_review_state WHERE entry_id = ?",
            (mid1_id,),
        ).fetchone()
        assert math.isclose(undone_state["due_at"], expected_due, rel_tol=1e-6)
        assert undone_state["consecutive_implicit_count"] == 1
        # Cognition repairs revokes fire_credit on void without inserting replacement
        ev_id = append_cognitive_evidence(
            conn,
            user_id=user,
            workspace_id=workspace,
            event={
                "kc_id": "kc_mid1",
                "material_id": book_mat,
                "source_brain": "fire_implicit",
                "event_kind": "fire_credit",
                "path_id": "mastery_p1",
                "source_ref_id": "q_rep_1",
                "is_correct": 1,
                "observed_at": now,
            },
        )
        conn.commit()
    reconcile_mastery_repair(
        db_path,
        path_id="mastery_p1",
        details={"question_id": "q_rep_1", "action": "void", "is_correct": None},
    )
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        voided_row = conn.execute(
            "SELECT voided_at FROM cognitive_evidence_log WHERE event_id = ?",
            (ev_id,),
        ).fetchone()
        assert voided_row["voided_at"] is not None
        rep_cnt = conn.execute(
            "SELECT COUNT(*) FROM cognitive_evidence_log WHERE source_ref_id = 'q_rep_1' AND event_kind != 'undo_reversal' AND voided_at IS NULL"
        ).fetchone()[0]
        assert rep_cnt == 0


def test_mastery_fire_propagation_and_repair_revocation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    store = LearningStore(root=tmp_path / "learn")
    service = LearningService(store)
    kp_pre = KnowledgePoint(
        id="kp_pre",
        name="Pre",
        type=KnowledgeType.CONCEPT,
        module_id="M1",
        atlas_kc_id="hs.func.domain",
    )
    kp_child = KnowledgePoint(
        id="kp_child",
        name="Child",
        type=KnowledgeType.PROCEDURE,
        module_id="M1",
        prerequisite_ids=["kp_pre"],
        atlas_kc_id="calc.lim.eval",
        atlas_prerequisite_ids=["hs.func.domain"],
    )
    t0 = time.time() - 3.0 * DAY
    sched = FSRSScheduler(desired_retention=0.90)
    pre_st = sched.get_initial_state(KnowledgeType.CONCEPT, now=t0)
    pre_ev = LearningEvidence(
        knowledge_point_id="kp_pre",
        timestamp=t0,
        assessment_type="quiz",
        result="correct",
        quality=0.85,
    )
    sched.schedule_review(pre_st, KnowledgeType.CONCEPT, pre_ev)
    s_before_fire = pre_st.stability
    progress = LearningProgress(
        book_id="mastery_fire_book",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=[kp_pre, kp_child])],
        knowledge_types={"kp_pre": KnowledgeType.CONCEPT, "kp_child": KnowledgeType.PROCEDURE},
        qualitative_mastery={"kp_pre": True},
        learning_evidence=[pre_ev],
        repetition_states={"kp_pre": pre_st},
    )
    store.save(progress)

    # Pose & correctly grade child KP after 3 days -> fires FIRe credit onto mastered kp_pre
    pq = PendingQuestion(
        question_id="q_mfire_1",
        knowledge_point_id="kp_child",
        module_id="M1",
        prompt="Compute limit",
        question_type="short",
        expected_answer="2",
    )
    service.register_question("mastery_fire_book", pq)
    service.grade_interaction(
        "mastery_fire_book",
        answer="2",
        question_id="q_mfire_1",
        scheduler=sched,
    )
    prog_mid = store.load("mastery_fire_book")
    assert any(
        ev.source == "fire_implicit" and ev.fire_source_question_id == "q_mfire_1"
        for ev in prog_mid.learning_evidence
    )
    assert prog_mid.repetition_states["kp_pre"].consecutive_implicit_count == 1

    # Repairing q_mfire_1 to void must cascade-revoke fire_implicit evidence and reset kp_pre FSRS state
    prog_repaired, _ = service.repair_question(
        "mastery_fire_book",
        "q_mfire_1",
        action="void",
        reason="bad question",
        scheduler=sched,
    )
    assert not any(
        ev.source == "fire_implicit" and ev.fire_source_question_id == "q_mfire_1"
        for ev in prog_repaired.learning_evidence
    )
    assert prog_repaired.repetition_states["kp_pre"].consecutive_implicit_count == 0
    assert math.isclose(prog_repaired.repetition_states["kp_pre"].stability, s_before_fire, rel_tol=1e-6)

    # Inferred-ancestor placement test-out WITHOUT quiz_attempts or prior learning_evidence
    # MUST keep its RepetitionState when downstream fire_implicit is revoked via repair_question(void)
    from deeptutor.learning.models import PlacementTestOut

    kp_anc = KnowledgePoint(
        id="kp_anc",
        name="Inferred Ancestor",
        type=KnowledgeType.CONCEPT,
        module_id="M1",
        atlas_kc_id="hs.alg.factor",
    )
    kp_desc = KnowledgePoint(
        id="kp_desc",
        name="Descendant",
        type=KnowledgeType.PROCEDURE,
        module_id="M1",
        prerequisite_ids=["kp_anc"],
        atlas_kc_id="calc.lim.eval",
        atlas_prerequisite_ids=["hs.alg.factor"],
    )
    anc_anchor = time.time() - 4.0 * DAY
    anc_st = sched.get_initial_state(KnowledgeType.CONCEPT, now=anc_anchor)
    anc_st.last_review_at = anc_anchor
    anc_st.stability = 2.0
    anc_st.review_count = 1
    anc_st.next_review_at = anc_anchor + 2.0 * DAY
    prog_inf = LearningProgress(
        book_id="inferred_repair_book",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=[kp_anc, kp_desc])],
        knowledge_types={"kp_anc": KnowledgeType.CONCEPT, "kp_desc": KnowledgeType.PROCEDURE},
        placement_completed=True,
        placement_test_outs={
            "kp_anc": PlacementTestOut(mode="inferred_ancestor", posterior=0.88, tested_at=anc_anchor)
        },
        repetition_states={"kp_anc": anc_st},
    )
    store.save(prog_inf)
    service.register_question(
        "inferred_repair_book",
        PendingQuestion(
            question_id="q_desc_void",
            knowledge_point_id="kp_desc",
            module_id="M1",
            prompt="Solve limit",
            question_type="short",
            expected_answer="5",
        ),
    )
    service.grade_interaction(
        "inferred_repair_book",
        answer="5",
        question_id="q_desc_void",
        scheduler=sched,
    )
    prog_mid_inf = store.load("inferred_repair_book")
    assert prog_mid_inf.repetition_states["kp_anc"].consecutive_implicit_count == 1
    prog_voided_inf, _ = service.repair_question(
        "inferred_repair_book",
        "q_desc_void",
        action="void",
        reason="bad item",
        scheduler=sched,
    )
    assert "kp_anc" in prog_voided_inf.repetition_states
    assert prog_voided_inf.repetition_states["kp_anc"].consecutive_implicit_count == 0
    assert prog_voided_inf.repetition_states["kp_anc"].effective_anchor_at is None
