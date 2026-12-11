"""Tests for 11-point Paper FSRS isolation, private scratchpad image ACL & Patch #24 orphan GC."""

from __future__ import annotations

import base64
from pathlib import Path
import sqlite3
import time

from fastapi.testclient import TestClient
import pytest

from deeptutor.learning.assessment import (
    AssessmentRecord,
    _sync_assessment_to_unified_practice_evidence,
)
from deeptutor.services.practice.attempt_artifacts import (
    persist_attempt_artifact,
    prune_orphan_attempt_artifacts,
    resolve_artifact_image_path,
    save_scratchpad_image,
)
from deeptutor.services.practice.card_quality import list_flagged_bad_cards
from deeptutor.services.practice.closed_loop_engine.diagnostics import list_active_blindspots
from deeptutor.services.practice.exam_triage import analyze_exam_triage
from deeptutor.services.practice.exporter import list_export_filters, load_export_rows
from deeptutor.services.practice.learner_model import (
    compute_kc_mastery_states,
    exclude_paper_fsrs_entry_sql,
    paper_digest_entry_sql,
)
from deeptutor.services.practice.retention_engine import (
    get_daily_min_contract,
    smooth_overdue_backlog,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore

_TINY_PNG_B64 = "data:image/png;base64," + base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
).decode("ascii")


@pytest.mark.asyncio
async def test_paper_track_zero_fsrs_pollution_across_all_readers_and_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path=db_path)
    await store.ensure_notebook_session("sess_iso", "Isolation Test")
    await store.upsert_notebook_entries(
        "sess_iso",
        [
            {
                "question_id": "q_paper_suppressed",
                "question": "What does Theorem 1 prove in this arXiv paper?",
                "correct_answer": "Convergence",
                "is_correct": False,
                "suppress_fsrs": True,
                "material_id": "paper_mat_1",
                "knowledge_point_id": "paper_theorem_1",
            },
            {
                "question_id": "q_paper_digest",
                "question": "[Paper Recall] Key claim of section 2",
                "correct_answer": "Claim",
                "is_correct": False,
                "knowledge_point_id": "paper:abc:claim",
            },
            {
                "question_id": "q_real_stem",
                "question": "Compute d/dx (x^2)",
                "correct_answer": "2x",
                "is_correct": False,
                "knowledge_point_id": "u_calc.m3.k1",
            },
        ],
    )
    paper_sup = await store.find_notebook_entry("sess_iso", "q_paper_suppressed")
    real_card = await store.find_notebook_entry("sess_iso", "q_real_stem")
    assert paper_sup is not None and real_card is not None

    # Force a stale practice_review_state row on paper_sup to verify READ guards block it everywhere
    now = time.time()
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state
                (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, streak, lapses, review_count, last_review_at)
            VALUES (?, 1, ?, ?, 1.0, 2.5, 0, 5, 2, ?)
            """,
            (int(paper_sup["id"]), now - 864000, now - 3600, now - 86400),
        )
        conn.commit()
        assert paper_digest_entry_sql(conn, alias="n")
        cnt = conn.execute(
            f"SELECT COUNT(*) FROM notebook_entries n WHERE {exclude_paper_fsrs_entry_sql(conn, alias='n')}"
        ).fetchone()[0]
        assert cnt == 1

    # Write guard at learning/assessment.py:532 must refuse to write practice_review_events/state
    _sync_assessment_to_unified_practice_evidence(
        db_path,
        record=AssessmentRecord(
            session_id="sess_iso",
            question_id="q_paper_suppressed",
            question="Paper quiz",
            correct_answer="A",
            user_answer="B",
            is_correct=False,
            result="incorrect",
            source="reading",
            material_id="paper_mat_1",
        ),
        entry_id=int(paper_sup["id"]),
        result="incorrect",
        attempt_id="att_paper_blocked",
        mastery_path_id="",
        knowledge_point_id="paper_theorem_1",
    )
    with sqlite3.connect(db_path) as conn:
        ev_cnt = conn.execute(
            "SELECT COUNT(*) FROM practice_review_events WHERE entry_id = ?",
            (int(paper_sup["id"]),),
        ).fetchone()[0]
        assert ev_cnt == 0

    # All 10 read paths must see ONLY q_real_stem (0 paper cards!)
    pstore = PracticeStore(db_path)
    ov = pstore.overview("UTC", now=now)
    assert ov["total"] == 1
    assert pstore.queue("UTC", now=now + 90000) == [int(real_card["id"])]

    triage = analyze_exam_triage(db_path, exam_date="2030-06-01", now_ts=now)
    assert triage["total_active_cards"] == 1
    assert all(c["entry_id"] == int(real_card["id"]) for c in triage["top_risk_cards"])

    contract = get_daily_min_contract(db_path, now=now)
    assert contract["total_cards"] == 1
    smoothed = smooth_overdue_backlog(db_path, now=now)
    assert smoothed["kept_today"] <= 1

    exp_rows = load_export_rows(db_path, scope="all")
    assert [r["id"] for r in exp_rows] == [int(real_card["id"])]
    filters = list_export_filters(db_path)
    assert all(m["id"] != "paper_mat_1" for m in filters["materials"])

    bad = list_flagged_bad_cards(db_path)
    assert bad["total_audited"] == 1

    blind = list_active_blindspots(db_path, user_text="anything")
    assert all(
        "paper_theorem_1" not in b["tag"]
        and "Paper Theorem" not in b["tag"]
        and b["source"] != "Paper Mat"
        for b in blind
    )

    kc_states = compute_kc_mastery_states(db_path, now=now)
    assert "paper_theorem_1" not in kc_states


@pytest.mark.asyncio
async def test_private_scratchpad_acl_and_patch24_orphan_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path=db_path)
    await store.ensure_notebook_session("sess_acl", "ACL Session")
    await store.upsert_notebook_entries(
        "sess_acl",
        [
            {
                "question_id": "q_acl_1",
                "question": "Solve x^2 = 9",
                "correct_answer": "3, -3",
                "is_correct": False,
                "material_id": "mat_secret_book",
            }
        ],
    )
    entry = await store.find_notebook_entry("sess_acl", "q_acl_1")
    assert entry is not None
    eid = int(entry["id"])

    # Invalid image bytes rejected
    with pytest.raises(ValueError, match="Unsupported scratchpad image"):
        save_scratchpad_image(
            db_path,
            entry_id=eid,
            artifact_id="art_badmagic_0001",
            idx=0,
            image_base64="data:image/png;base64," + base64.b64encode(b"NOT_AN_IMAGE").decode("ascii"),
        )

    # Valid PNG persisted privately under <db_dir>/practice_scratchpads/{entry_id}/
    art_id = "art_acl_valid_0001"
    img_meta = save_scratchpad_image(
        db_path, entry_id=eid, artifact_id=art_id, idx=0, image_base64=_TINY_PNG_B64
    )
    assert img_meta["url"] == f"/api/question-notebook/practice/artifacts/{art_id}/image/img_0"
    assert "/files/attachments" not in img_meta["url"]

    persist_attempt_artifact(
        db_path,
        entry_id=eid,
        artifact_id=art_id,
        grading_mode="multimodal_rubric",
        scratchpad_images=[img_meta],
        now=time.time() - 90000,  # older than 24h to test GC later
    )

    _, disk_path, mime = resolve_artifact_image_path(db_path, artifact_id=art_id, image_id="img_0")
    assert disk_path.is_file()
    assert mime == "image/png"
    with pytest.raises(ValueError):
        resolve_artifact_image_path(db_path, artifact_id="../etc", image_id="img_0")
    with pytest.raises(ValueError):
        resolve_artifact_image_path(db_path, artifact_id=art_id, image_id="../secret")

    # HTTP ACL test: learner without grant to mat_secret_book MUST get 403/404; learner with grant gets 200
    from fastapi import FastAPI
    from deeptutor.api.routers.practice import router as practice_router

    app = FastAPI()
    app.include_router(practice_router, prefix="/api/question-notebook/practice")
    monkeypatch.setattr(
        "deeptutor.services.session.get_sqlite_session_store",
        lambda: store,
    )
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.shared.get_sqlite_session_store",
        lambda: store,
    )
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.review_workbench_routes.get_sqlite_session_store",
        lambda: store,
    )
    client = TestClient(app)

    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.current_learning_policy",
        lambda: {"reading": {"material_ids": ["mat_other"]}},
    )
    resp_denied = client.get(f"/api/question-notebook/practice/artifacts/{art_id}/image/img_0")
    assert resp_denied.status_code in {403, 404}

    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.current_learning_policy",
        lambda: {"reading": {"material_ids": ["mat_secret_book"]}},
    )
    resp_ok = client.get(f"/api/question-notebook/practice/artifacts/{art_id}/image/img_0")
    assert resp_ok.status_code == 200
    assert resp_ok.headers.get("X-Content-Type-Options") == "nosniff"
    assert "sandbox" in (resp_ok.headers.get("Content-Security-Policy") or "")

    # Patch #24: Expired unbound artifact + orphan image file pruned cleanly, while deletion removes folder
    art_bound = "art_bound_keep_0001"
    img_bound = save_scratchpad_image(
        db_path, entry_id=eid, artifact_id=art_bound, idx=0, image_base64=_TINY_PNG_B64
    )
    persist_attempt_artifact(
        db_path,
        entry_id=eid,
        artifact_id=art_bound,
        request_id="req_bound_00000001",
        grading_mode="multimodal_rubric",
        scratchpad_images=[img_bound],
        now=time.time() - 90000,
    )
    prune_res = prune_orphan_attempt_artifacts(db_path, max_age_sec=86400, now=time.time())
    assert prune_res["deleted_rows"] == 1
    assert prune_res["deleted_files"] >= 1
    _, bound_path, _ = resolve_artifact_image_path(db_path, artifact_id=art_bound, image_id="img_0")
    assert bound_path.is_file()

    deleted = await store.delete_notebook_entry(eid)
    assert deleted is True
    assert not bound_path.parent.exists()
