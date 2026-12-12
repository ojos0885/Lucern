from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import study_retests
from deeptutor.services.practice.closed_book import (
    list_due_closed_book_retests,
    register_hint_assisted_solve,
    submit_closed_book_retest,
)
from deeptutor.services.practice.learner_model import apply_closed_book_mastery_cap
from deeptutor.services.session import get_sqlite_session_store


def _reset_path_service_for_tmp(monkeypatch: pytest.MonkeyPatch, tmp_dir: Path) -> None:
    data_root = tmp_dir / "data"
    data_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_root))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_dir))
    from deeptutor.multi_user import paths as mu_paths
    from deeptutor.services import session as sess_mod
    from deeptutor.services.path_service import PathService

    monkeypatch.setattr(mu_paths, "PROJECT_ROOT", tmp_dir, raising=False)
    monkeypatch.setattr(mu_paths, "ADMIN_WORKSPACE_ROOT", data_root, raising=False)
    monkeypatch.setattr(mu_paths, "USERS_ROOT", data_root / "users", raising=False)
    monkeypatch.setattr(mu_paths, "SYSTEM_ROOT", data_root / "system", raising=False)
    monkeypatch.setattr(mu_paths, "_path_services", {}, raising=False)
    monkeypatch.setattr(
        PathService, "_instance", PathService(workspace_root=data_root), raising=False
    )
    monkeypatch.setattr(sess_mod, "_sqlite_store", None, raising=False)


def _make_retest_app() -> FastAPI:
    api = FastAPI()
    api.include_router(study_retests.router, prefix="/api/practice")
    return api


def test_codex_h01_h02_and_r13_med01_closed_book_gate_e2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """H02: never leak expected_answer; H01: reject early submission before due_at; R13-MED-01: paraphrase unlocks."""
    _reset_path_service_for_tmp(monkeypatch, tmp_path)
    db_path = Path(get_sqlite_session_store().db_path)
    now = 1_700_000_000.0
    gate = register_hint_assisted_solve(
        db_path,
        entry_id=0,  # Standalone question with no notebook row.
        kc_id="kc_contract_law",
        question="什么是债务履行导致的债的消灭？",
        expected_answer="债务人按照约定履行全部义务，使债权目的实现，债权债务关系终止",
        hints_used=2,
        now_ts=now,
    )
    assert gate["gate_triggered"] is True

    # H02: Both service & live ASGI route MUST NOT expose expected_answer
    retests_svc = list_due_closed_book_retests(db_path, include_upcoming=True, now_ts=now)
    assert len(retests_svc) == 1
    assert "expected_answer" not in retests_svc[0]

    client = TestClient(_make_retest_app())
    resp = client.get("/api/practice/closed-book/retests?include_upcoming=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    assert "expected_answer" not in body["retests"][0]

    # H01: Early submission (10 hours before due_at) MUST be refused even with exact answer!
    early = submit_closed_book_retest(
        db_path,
        retest_id=gate["retest_id"],
        user_answer="债务人按照约定履行全部义务，使债权目的实现，债权债务关系终止",
        hints_used=0,
        now_ts=gate["due_at"] - 36000,
    )
    assert early["early_submission_blocked"] is True
    assert early["closed_book_passed"] is False
    assert early["mastery_unlocked"] is False
    assert early["remaining_hours"] >= 9.5

    # R13-MED-01: Opposite-polarity answer on Day 2 MUST FAIL
    negated = submit_closed_book_retest(
        db_path,
        retest_id=gate["retest_id"],
        user_answer="债务人不履行义务不能使债权债务关系终止",
        hints_used=0,
        now_ts=gate["due_at"] + 60,
    )
    assert negated["closed_book_passed"] is False
    assert negated["mastery_unlocked"] is False

    # R13-MED-01: Authentic subjective paraphrase on the rescheduled next day MUST UNLOCK mastery
    paraphrase = submit_closed_book_retest(
        db_path,
        retest_id=gate["retest_id"],
        user_answer="债务人按约履行义务使债权实现并终止债权债务关系",
        hints_used=0,
        now_ts=gate["due_at"] + 86400 + 120,
    )
    assert paraphrase["closed_book_passed"] is True
    assert paraphrase["mastery_unlocked"] is True


def test_hints_cap_mastery_until_delayed_independent_solve(tmp_path: Path) -> None:
    db = tmp_path / "wave2.db"
    # SYN-34 (WP-P2.2): 24h closed-book hard gate blocks mastery & FSRS stability until 0-hint pass
    gate = register_hint_assisted_solve(
        db,
        entry_id=0,  # Standalone question with no notebook row.
        kc_id="kc_chain_rule",
        question="Differentiate sin(3x)",
        expected_answer="3*cos(3*x)",
        hints_used=1,
        misconception_code="chain_rule_missing_inner",
    )
    assert gate["gate_triggered"] is True
    upcoming_retests = list_due_closed_book_retests(db, include_upcoming=True)
    assert len(upcoming_retests) == 1
    # Codex H02: List payload MUST NEVER leak expected_answer!
    assert "expected_answer" not in upcoming_retests[0]
    capped = apply_closed_book_mastery_cap(
        db, [{"kc_id": "kc_chain_rule", "mastery_prob": 0.94, "status": "mastered"}]
    )
    assert capped[0]["closed_book_blocked"] is True
    assert capped[0]["status"] == "provisional_hinted"
    assert capped[0]["mastery_prob"] <= 0.65

    # Codex H01: Submitting immediately before due_at MUST be blocked (cannot bypass 24h spacing!)
    early_res = submit_closed_book_retest(
        db,
        retest_id=gate["retest_id"],
        user_answer="3*cos(3*x)",
        hints_used=0,
        now_ts=gate["due_at"] - 3600.0,
    )
    assert early_res["mastery_unlocked"] is False
    assert early_res.get("early_submission_blocked") is True
    # Retest at due_at with hint MUST stay blocked
    next_day = gate["due_at"] + 60.0
    blocked_res = submit_closed_book_retest(
        db, retest_id=gate["retest_id"], user_answer="3*cos(3*x)", hints_used=1, now_ts=next_day
    )
    assert blocked_res["mastery_unlocked"] is False
    # Retest at due_at with 0 hints unlocks mastery
    pass_res = submit_closed_book_retest(
        db,
        retest_id=gate["retest_id"],
        user_answer="3*cos(3*x)",
        hints_used=0,
        now_ts=next_day + 86460.0,
    )
    assert pass_res["mastery_unlocked"] is True
    unlocked = apply_closed_book_mastery_cap(
        db, [{"kc_id": "kc_chain_rule", "mastery_prob": 0.94, "status": "mastered"}]
    )
    assert unlocked[0]["closed_book_blocked"] is False
    assert unlocked[0]["status"] == "mastered"


def test_retest_rejects_reversed_antonyms(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ch.3.2 antonym guard + Ch.3.5 MCP lucern_get_pass60_plan read-only tool."""
    _reset_path_service_for_tmp(monkeypatch, tmp_path)
    db_path = Path(get_sqlite_session_store().db_path)
    now = 1_720_000_000.0

    # Antonym swap ("递增" vs "递减") MUST fail closed-book check
    g = register_hint_assisted_solve(
        db_path,
        entry_id=0,  # Standalone question with no notebook row.
        kc_id="kc_mono",
        question="导数恒大于零说明函数具有什么单调性？",
        expected_answer="函数在该开区间内严格单调递增",
        hints_used=1,
        now_ts=now,
    )
    bad = submit_closed_book_retest(
        db_path,
        retest_id=g["retest_id"],
        user_answer="函数在该开区间内严格单调递减",
        hints_used=0,
        now_ts=g["due_at"] + 60,
    )
    assert bad["closed_book_passed"] is False


def test_hinted_solve_caps_estimated_mastery_after_three_independent_reviews(tmp_path):
    import json
    import sqlite3
    import time

    from deeptutor.services.practice.learner_model import compute_kc_mastery_states
    from deeptutor.services.session import SQLiteSessionStore

    db = tmp_path / "r10_invariants.db"
    # R10-HIGH-01: learner_model.compute_kc_mastery_states MUST enforce SYN-34 closed-book cap!
    ss = SQLiteSessionStore(db)
    try:
        with sqlite3.connect(db) as conn:
            conn.execute(
                """INSERT INTO notebook_entries(
                    id, origin_ref, question_id, question, correct_answer, explanation,
                    material_id, material_title, knowledge_point_id, is_correct, created_at, updated_at
                ) VALUES (88, 'ref_88', 'q_88', 'd/dx sin(3x)', '3*cos(3*x)', '',
                          'mat_r10', 'Calc', 'kc_r10_chain', 1, 1.0, 1.0)"""
            )
            conn.execute(
                """UPDATE practice_review_state
                   SET lapses = 0, review_count = 6, stability = 18.0, difficulty = 3.0, suspended = 0
                   WHERE entry_id = 88"""
            )
            now_ts = time.time()
            for idx_ev in range(3):
                conn.execute(
                    """INSERT INTO practice_review_events(
                        request_id, entry_id, rating, answer, reviewed_at,
                        outcome_json, prev_state_json, hint_level_used, answer_revealed
                    ) VALUES (?, 88, 3, '3*cos(3*x)', ?, ?, ?, 0, 0)""",
                    (
                        f"req_r10_{idx_ev}",
                        now_ts - (3 - idx_ev) * 3600,
                        json.dumps({"correct": True, "generative_recall": True}),
                        json.dumps({"interval_days": 5.0}),
                    ),
                )
    finally:
        if hasattr(ss, "close"):
            ss.close()
    # Before hinted solve: KC would legitimately be mastered
    pre_kc = compute_kc_mastery_states(db)["kc_r10_chain"]
    assert pre_kc["p_mastery"] >= 0.85
    assert pre_kc["status"] == "mastered"

    register_hint_assisted_solve(
        db,
        entry_id=88,
        kc_id="kc_r10_chain",
        question="d/dx sin(3x)",
        expected_answer="3*cos(3*x)",
        hints_used=1,
    )
    kc_states = compute_kc_mastery_states(db)
    target_kc = kc_states["kc_r10_chain"]
    assert target_kc["closed_book_blocked"] is True
    assert target_kc["p_mastery"] <= 0.65
    assert target_kc["status"] == "provisional_hinted"
