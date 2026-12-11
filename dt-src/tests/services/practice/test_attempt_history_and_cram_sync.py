"""Tests for M8-Review Attempt Archive, Cram Isolation, Multi-Table Dedup, Patch #22 & WebDAV FIRe Protection."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import sqlite3
import time

import pytest

from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.practice.closed_loop_engine.rubric_and_staging import (
    grade_subjective_submission,
)
from deeptutor.services.practice.review_workbench import (
    get_question_attempt_archive,
    list_attempt_history,
)
from deeptutor.services.practice.storage import PracticeStore, initialize_practice
from deeptutor.services.practice.webdav_sync import export_sync_snapshot, merge_sync_snapshot
from deeptutor.services.session.sqlite_store import SQLiteSessionStore

_TINY_PNG_B64 = "data:image/png;base64," + base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
).decode("ascii")


@pytest.mark.asyncio
async def test_rubric_artifact_cram_isolation_history_dedup_and_recap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path=db_path)
    await store.ensure_notebook_session("sess_hist", "History Test")
    # Create 8 cards so round_recap proves >6 items are never truncated.
    cards_in = [
        {
            "question_id": f"q_hist_{i}",
            "question": f"Compute d/dx (x^{i + 1})",
            "question_type": "fill_in_blank",
            "correct_answer": f"{i + 1}*x^{i}",
            "is_correct": False,
            "knowledge_point_id": "u_calc.m3.k1",
        }
        for i in range(8)
    ]
    await store.upsert_notebook_entries("sess_hist", cards_in)
    entries = []
    for i in range(8):
        e = await store.find_notebook_entry("sess_hist", f"q_hist_{i}")
        assert e is not None
        entries.append(e)

    # Mock VLM JSON response for multimodal handwritten rubric grading on entry 0
    from deeptutor.services.practice.closed_loop_engine import rubric_and_staging as ras

    async def _fake_llm_json(*args, **kwargs):
        return {
            "transcribed_steps": ["Step 1: y = x", "Step 2: dy/dx = 0"],
            "rubric_items": [
                {"criterion": "Power rule", "points": 10, "earned": 4, "hit": False, "comment": "Wrong exponent"}
            ],
            "earliest_error_step": 2,
            "earliest_error_text": "dy/dx = 0",
            "error_category": "algebra_slip",
            "bug_tag": "Power Rule Exponent Slip",
            "feedback_summary": "Check the exponent rule n*x^(n-1).",
            "rephrase_question": "",
        }

    monkeypatch.setattr(ras, "_call_llm_json", _fake_llm_json)
    graded = await grade_subjective_submission(
        db_path,
        entry=entries[0],
        image_base64=_TINY_PNG_B64,
        language="en",
    )
    assert graded["artifact_id"]
    assert len(graded["scratchpad_image_urls"]) == 1

    pstore = PracticeStore(db_path)
    now = time.time() + 10.0
    e0_id = int(entries[0]["id"])

    # 1. Regular review binding grade_token + artifact + session_run_id; verify outcome_json < 1.5 KB!
    res_reg = pstore.review(
        e0_id,
        "req_hist_reg_0001",
        0,
        "again",
        "",
        now=now - 5.0,
        grade_token=graded["grade_token"],
        session_run_id="run_round_alpha",
        misconception_code="uc_power_rule",
    )
    assert res_reg["artifact_id"] == graded["artifact_id"]
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        ev_row = conn.execute(
            "SELECT outcome_json, is_cram, session_run_id, artifact_id FROM practice_review_events WHERE request_id='req_hist_reg_0001'"
        ).fetchone()
        assert len(ev_row["outcome_json"].encode("utf-8")) < 1500
        assert ev_row["is_cram"] == 0
        assert ev_row["session_run_id"] == "run_round_alpha"
        assert ev_row["artifact_id"] == graded["artifact_id"]

    # Capture pre-cram FSRS & FIRe state snapshot
    state_before_cram = pstore.state(e0_id)

    # 2. Cram-only review MUST NOT mutate practice_review_state or version!
    res_cram = pstore.review(
        e0_id,
        "req_hist_cram_0002",
        int(state_before_cram["version"]),
        "good",
        "1*x^0",
        now=now - 100,
        cram_only=True,
        session_run_id="run_cram_beta",
    )
    assert res_cram["cram_only"] is True
    assert pstore.state(e0_id) == state_before_cram

    # 3. Undo cram event keeps practice_review_state untouched
    undo_cram = pstore.undo(e0_id, "req_hist_cram_0002", now=now - 50)
    assert undo_cram["undone"] is True
    assert undo_cram["cram_only"] is True
    assert pstore.state(e0_id) == state_before_cram

    # Re-do a live cram attempt + 7 other reviews for recap & pagination checks
    pstore.review(
        e0_id,
        "req_hist_cram_0003",
        int(state_before_cram["version"]),
        "good",
        "1*x^0",
        now=now + 1.0,
        cram_only=True,
        session_run_id="run_round_alpha",
    )
    for idx in range(1, 8):
        pstore.review(
            int(entries[idx]["id"]),
            f"req_hist_loop_{idx:04d}",
            0,
            "good",
            f"{idx + 1}*x^{idx}",
            now=now - 10 + idx,
            session_run_id="run_round_alpha",
        )

    recap = pstore.round_recap([int(e["id"]) for e in entries], session_run_id="run_round_alpha")
    assert len(recap) == 8  # no .slice(0, 6) cap!
    assert recap[0]["last_is_cram"] == 1

    # 4. 3-table dedup check: insert both mirrored `assess:att_mirrored` and unmirrored `att_legacy`
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO assessment_attempts
                (attempt_id, notebook_entry_id, session_id, origin_type, origin_ref, turn_id,
                 question_id, source, assessment_type, result, occurred_at, assessment_json)
            VALUES
                ('att_mirrored', ?, 'sess_hist', 'conversation', 'sess_hist', '', 'q_hist_0', 'mastery_path', 'quiz', 'correct', ?, '{"user_answer":"ans1"}'),
                ('att_legacy', ?, 'sess_hist', 'conversation', 'sess_hist', '', 'q_hist_1', 'mastery_path', 'quiz', 'incorrect', ?, '{"user_answer":"legacy_ans"}')
            """,
            (e0_id, now - 400, int(entries[1]["id"]), now - 450),
        )
        conn.execute(
            """
            INSERT INTO practice_review_events
                (request_id, entry_id, rating, answer, reviewed_at, outcome_json, is_cram)
            VALUES ('assess:att_mirrored', ?, 'good', 'ans1', ?, '{"correct":true}', 0)
            """,
            (e0_id, now - 400),
        )
        conn.commit()

    page1 = list_attempt_history(db_path, limit=5)
    page2 = list_attempt_history(db_path, limit=10, cursor=page1["next_cursor"])
    all_keys = [it["attempt_key"] for it in [*page1["items"], *page2["items"]]]
    assert len(all_keys) == len(set(all_keys))  # zero cursor duplicates!
    assert all_keys.count("ev:assess:att_mirrored") == 1
    assert "assess:att_mirrored" not in all_keys  # Track B skips mirrored row!
    assert "assess:att_legacy" in all_keys  # Track B surfaces unmirrored legacy row!

    # 5. Question attempt archive contains artifact steps & scratchpad URL
    archive = get_question_attempt_archive(db_path, entry_id=e0_id)
    assert len(archive["attempts"]) >= 3
    first_att = next(a for a in archive["attempts"] if a["request_id"] == "req_hist_reg_0001")
    assert first_att["artifact_id"] == graded["artifact_id"]
    assert first_att["scratchpad_image_urls"] == graded["scratchpad_image_urls"]
    assert first_att["earliest_error_step"] == 2


@pytest.mark.asyncio
async def test_patch22_cram_sync_and_webdav_fire_protection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
        lambda: None,
    )
    src_db = tmp_path / "src.db"
    dst_db = tmp_path / "dst.db"
    sstore = SQLiteSessionStore(db_path=src_db)
    dstore = SQLiteSessionStore(db_path=dst_db)
    for st in (sstore, dstore):
        await st.ensure_notebook_session("sess_sync", "Sync Session")
        await st.upsert_notebook_entries(
            "sess_sync",
            [
                {
                    "question_id": "q_sync_fire",
                    "question": "Chain rule test",
                    "correct_answer": "2x",
                    "is_correct": False,
                    "knowledge_point_id": "u_calc.m3.k3",
                }
            ],
        )
    dst_entry = await dstore.find_notebook_entry("sess_sync", "q_sync_fire")
    src_entry = await sstore.find_notebook_entry("sess_sync", "q_sync_fire")
    assert dst_entry is not None and src_entry is not None
    dst_eid = int(dst_entry["id"])
    src_eid = int(src_entry["id"])

    now = time.time()
    # Set Wave 2 FIRe columns + manual taxonomy on dst_db BEFORE sync merge
    with sqlite3.connect(dst_db) as conn:
        initialize_practice(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state
                (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease,
                 stability, difficulty, streak, lapses, review_count, last_review_at, version,
                 effective_anchor_at, last_explicit_stability, consecutive_implicit_count)
            VALUES (?, 1, ?, ?, 5.0, 2.5, 5.0, 4.0, 2, 0, 2, ?, 3, ?, 4.5, 2)
            """,
            (dst_eid, now - 5000, now + 432000, now - 1000, now - 200),
        )
        conn.execute(
            """
            UPDATE notebook_entries
            SET grade_band='university', subject_id='u_linalg', module_id='u_linalg.m1',
                taxonomy_source='manual', taxonomy_updated_at=?
            WHERE id=?
            """,
            (now + 100, dst_eid),
        )
        conn.commit()

    # Patch #22: Replay a cram_only event via DeterministicSyncStore onto dst_db ->
    # practice_review_state + 3 FIRe cols MUST NOT be deleted or overwritten!
    sync_store = DeterministicSyncStore(db_path=dst_db, blobs_dir=tmp_path / "blobs")
    replay_applied, replay_acked = sync_store.replay_fsrs_revlog_idempotent(
        [
            {
                "request_id": "req_remote_cram_01",
                "entry_id": dst_eid,
                "origin_type": "conversation",
                "origin_ref": "sess_sync",
                "turn_id": "",
                "question_id": "q_sync_fire",
                "rating": "good",
                "answer": "2x",
                "reviewed_at": now - 10,
                "outcome_json": json.dumps({"correct": True, "cram_only": True}),
                "is_cram": 1,
                "session_run_id": "run_remote_cram",
            }
        ],
        session_db_path=dst_db,
        allowed_material_ids=None,
    )
    assert replay_applied == 1
    assert replay_acked == ["req_remote_cram_01"]
    with sqlite3.connect(dst_db) as conn:
        conn.row_factory = sqlite3.Row
        rs = conn.execute(
            "SELECT * FROM practice_review_state WHERE entry_id=?", (dst_eid,)
        ).fetchone()
        assert rs is not None
        assert float(rs["last_explicit_stability"]) == 4.5
        assert int(rs["consecutive_implicit_count"]) == 2
        assert float(rs["effective_anchor_at"]) == pytest.approx(now - 200, abs=1e-3)

    # WebDAV merge_sync_snapshot from src_db (whose review_state lacks FIRe cols) must preserve dst FIRe cols
    # and preserve dst's newer `taxonomy_source='manual'`!
    with sqlite3.connect(src_db) as conn:
        initialize_practice(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state
                (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease,
                 streak, lapses, review_count, last_review_at, version)
            VALUES (?, 1, ?, ?, 10.0, 2.5, 4, 0, 5, ?, 99)
            """,
            (src_eid, now - 5000, now + 864000, now - 50),
        )
        conn.commit()
    snap = export_sync_snapshot(src_db, allowed_ids=None)
    # Simulate an older remote snapshot where FIRe keys are absent
    for ent in snap["entries"]:
        if "review_state" in ent:
            ent["review_state"].pop("effective_anchor_at", None)
            ent["review_state"].pop("last_explicit_stability", None)
            ent["review_state"].pop("consecutive_implicit_count", None)
    merge_sync_snapshot(dst_db, snap, allowed_ids=None)

    with sqlite3.connect(dst_db) as conn:
        conn.row_factory = sqlite3.Row
        rs_after = conn.execute(
            "SELECT * FROM practice_review_state WHERE entry_id=?", (dst_eid,)
        ).fetchone()
        assert float(rs_after["last_explicit_stability"]) == 4.5
        assert int(rs_after["consecutive_implicit_count"]) == 2
        nb_after = conn.execute(
            "SELECT subject_id, taxonomy_source FROM notebook_entries WHERE id=?", (dst_eid,)
        ).fetchone()
        assert nb_after["subject_id"] == "u_linalg"
        assert nb_after["taxonomy_source"] == "manual"
