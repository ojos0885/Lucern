from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3

import pytest

from deeptutor.reading.concept_map import _compute_fsrs_retrievability
from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.settings.beta_telemetry import (
    build_beta_health_export,
    evaluate_beta_cohort_gates,
    record_beta_event,
)
from deeptutor.tools.builtin import ReadSourceTool
from tests.backup_v2_fixture import export_snapshot, restore_snapshot


def test_offline_replay_portable_workspace_and_learning_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # ── Codex H01, H02 & M14: 501 captures export, 301 same-second legacy cursor, self-report & undo replay ──
    sync_a = DeterministicSyncStore(db_path=tmp_path / "sync_a.sqlite3")
    for b_idx in range(3):
        batch = [
            {
                "id": f"cap_{b_idx}_{j}",
                "kind": "quick_note",
                "title": f"Note {b_idx}-{j}",
                "content": "ok",
            }
            for j in range(180 if b_idx < 2 else 141)
        ]
        sync_a.upsert_captures(batch)
    all_caps, _ = sync_a.export_all_captures(include_deleted=True)
    assert len(all_caps) == 501

    sess_src = SQLiteSessionStore(tmp_path / "src_sessions.db")
    sess_dst = SQLiteSessionStore(tmp_path / "dst_sessions.db")

    async def _seed_two_peers():
        for s in (sess_src, sess_dst):
            await s.ensure_notebook_session("s_sync", "Sync")
            await s.upsert_notebook_entries(
                "s_sync",
                [
                    {
                        "question_id": "q_selfrep",
                        "question": "Define metric space",
                        "question_type": "short_answer",
                        "options": {},
                        "correct_answer": "non-negative symmetric triangle inequality",
                        "explanation": "std",
                    },
                    {
                        "question_id": "q_undone",
                        "question": "Define compact set",
                        "question_type": "short_answer",
                        "options": {},
                        "correct_answer": "closed and bounded",
                        "explanation": "std",
                    },
                ],
            )
        return (
            await sess_src.find_notebook_entry("s_sync", "q_selfrep"),
            await sess_src.find_notebook_entry("s_sync", "q_undone"),
            await sess_dst.find_notebook_entry("s_sync", "q_selfrep"),
            await sess_dst.find_notebook_entry("s_sync", "q_undone"),
        )

    e_sr_src, e_un_src, e_sr_dst, e_un_dst = asyncio.run(_seed_two_peers())
    assert e_sr_src and e_un_src and e_sr_dst and e_un_dst
    ps_src = PracticeStore(Path(sess_src.db_path))
    ps_dst = PracticeStore(Path(sess_dst.db_path))
    now_sync = 1_700_050_000.0
    ps_src.review(
        int(e_sr_src["id"]), "req_selfrep_000001", 0, "good", "", now=now_sync, self_report=True
    )
    ps_src.review(
        int(e_un_src["id"]), "req_undone_0000001", 0, "good", "closed and bounded", now=now_sync + 1
    )
    ps_src.undo(int(e_un_src["id"]), "req_undone_0000001", now=now_sync + 2)

    deltas, _ = sync_a.pull_fsrs_revlog_deltas(
        since_seq=0, limit=100, session_db_path=Path(sess_src.db_path)
    )
    applied_n, acked_ids = sync_a.replay_fsrs_revlog_idempotent(
        deltas, session_db_path=Path(sess_dst.db_path)
    )
    assert (
        applied_n >= 2 and "req_selfrep_000001" in acked_ids and "req_undone_0000001" in acked_ids
    )
    st_sr_dst = ps_dst.state(int(e_sr_dst["id"]))
    assert st_sr_dst["card_state"] == "new" and st_sr_dst["stability"] is None, (
        f"Self-report inflated: {st_sr_dst}"
    )
    st_un_dst = ps_dst.state(int(e_un_dst["id"]))
    assert st_un_dst["review_count"] == 0, f"Undone review survived replay: {st_un_dst}"

    # M14: 301 events at identical timestamp must ALL be pulled via legacy since_reviewed_at cursor
    tie_ts = 1_700_060_000.0
    with sqlite3.connect(sess_src.db_path) as conn:
        conn.executemany(
            "INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json) VALUES (?, ?, 'good', 'ok', ?, '{}')",
            [(f"req_tie_{i:04d}", int(e_sr_src["id"]), tie_ts) for i in range(301)],
        )
        conn.commit()
    p1_rows, p1_hwm = sync_a.pull_fsrs_revlog_deltas(
        since_reviewed_at=tie_ts - 1.0, limit=300, session_db_path=Path(sess_src.db_path)
    )
    assert len(p1_rows) == 301 and p1_hwm == tie_ts

    # ── Codex H06: Portable .zip backup/restore preserves workspace Mastery DB + Reading pages ──
    src_user = tmp_path / "portable_src/data/user"
    dst_user = tmp_path / "portable_dst/data/user"
    mastery_db = src_user / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    mastery_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(mastery_db) as conn:
        conn.execute("CREATE TABLE mastery_paths (id TEXT PRIMARY KEY, title TEXT)")
        conn.execute("INSERT INTO mastery_paths VALUES ('mp_1', 'Real Analysis')")
        conn.commit()
    reading_page = src_user / "workspace" / "reading" / "mat_1" / "pages" / "0012.txt"
    reading_page.parent.mkdir(parents=True, exist_ok=True)
    reading_page.write_text("Page 12 verified textbook content.", encoding="utf-8")

    archive, manifest = export_snapshot(src_user.parent.parent)
    members = {item["path"] for item in manifest["files"]}
    assert "data/user/workspace/learning/mastery/mastery.sqlite3" in members
    assert "data/user/workspace/reading/mat_1/pages/0012.txt" in members
    restore_snapshot(archive, dst_user.parent)
    assert (dst_user / "workspace" / "reading" / "mat_1" / "pages" / "0012.txt").read_text(
        encoding="utf-8"
    ) == "Page 12 verified textbook content."
    with sqlite3.connect(
        dst_user / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    ) as conn:
        assert (
            conn.execute("SELECT title FROM mastery_paths WHERE id='mp_1'").fetchone()[0]
            == "Real Analysis"
        )

    # ── Codex M13 & M21 & M11: Concept map personalized w20, ReadSourceTool locator metadata, Beta telemetry D0/dedup ──
    r_def = _compute_fsrs_retrievability(
        10.0, 1_700_000_000.0, 1_700_000_000.0 + 30 * 86400.0, w20=0.1542
    )
    r_custom = _compute_fsrs_retrievability(
        10.0, 1_700_000_000.0, 1_700_000_000.0 + 30 * 86400.0, w20=0.40
    )
    assert r_def is not None and r_custom is not None and abs(r_def - r_custom) > 0.03

    tool_res = asyncio.run(
        ReadSourceTool().execute(
            source_id="rd-mat_abc123-r2-341",
            source_index={"rd-mat_abc123-r2-341": "Page 341 text"},
        )
    )
    assert tool_res.metadata["material_id"] == "mat_abc123"
    assert tool_res.metadata["material_revision"] == 2
    assert tool_res.metadata["locator"] == 341

    tel_db = tmp_path / "tel.sqlite3"
    t0 = 1_700_000_000.0
    record_beta_event("app_first_launch", db_path=tel_db, occurred_at=t0)
    record_beta_event("first_material_imported", db_path=tel_db, occurred_at=t0 + 200_000.0)
    record_beta_event("first_review_completed", db_path=tel_db, occurred_at=t0 + 200_100.0)
    snap_late = build_beta_health_export(db_path=tel_db, now_ts=t0 + 200_200.0)
    assert snap_late["funnel_milestones"]["d0_activated"] is False
    snap_dup1 = {**snap_late, "participant_id": "p_001", "generated_at_utc": "2026-11-25T10:00:00Z"}
    snap_dup2 = {**snap_late, "participant_id": "p_001", "generated_at_utc": "2026-11-25T12:00:00Z"}
    cohort_res = evaluate_beta_cohort_gates([snap_dup1, snap_dup2])
    assert cohort_res["cohort_size"] == 1


def test_review_confidence_and_undo_survive_both_sync_cursors(tmp_path, monkeypatch):
    from deeptutor.services.practice.scheduler import load_study_target, save_study_target

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home"))
    sess_a = SQLiteSessionStore(tmp_path / "peer_a.db")
    sess_b = SQLiteSessionStore(tmp_path / "peer_b.db")

    async def _seed_peers():
        for s in (sess_a, sess_b):
            await s.ensure_notebook_session("s1", "S1")
            await s.upsert_notebook_entries(
                "s1",
                [
                    {
                        "question_id": "q_sec",
                        "question": "SECRET_REVOKED_Q",
                        "question_type": "short_answer",
                        "options": {},
                        "correct_answer": "SECRET_ANS",
                        "explanation": "Secret explanation.",
                        "material_id": "mat_revoked",
                    },
                    {
                        "question_id": "q_ok",
                        "question": "PUBLIC_ALLOWED_Q",
                        "question_type": "short_answer",
                        "options": {},
                        "correct_answer": "42",
                        "explanation": "Allowed explanation.",
                        "material_id": "mat_ok",
                    },
                ],
            )
        return (
            await sess_a.find_notebook_entry("s1", "q_sec"),
            await sess_a.find_notebook_entry("s1", "q_ok"),
            await sess_b.find_notebook_entry("s1", "q_sec"),
            await sess_b.find_notebook_entry("s1", "q_ok"),
        )

    sec_a, ok_a, sec_b, ok_b = asyncio.run(_seed_peers())
    assert sec_a and ok_a and sec_b and ok_b
    ps_a = PracticeStore(Path(sess_a.db_path))
    ps_b = PracticeStore(Path(sess_b.db_path))
    sync_store = DeterministicSyncStore(db_path=tmp_path / "sync_v21_5.sqlite3")
    now_t = 1_700_200_000.0

    # Review allowed card with confidence="certain" & wrong rating (Hypercorrection Trap) -> verify 0.0000 drift (R23-MED-02)
    ps_a.review(int(ok_a["id"]), "req_cert_1", 0, "again", "wrong", now=now_t, confidence="certain")
    st_cert_a = ps_a.state(int(ok_a["id"]))
    d_batch1, seq1 = sync_store.pull_fsrs_revlog_deltas(
        since_seq=0, session_db_path=Path(sess_a.db_path)
    )
    assert len(d_batch1) == 1
    sync_store.replay_fsrs_revlog_idempotent(d_batch1, session_db_path=Path(sess_b.db_path))
    st_cert_b = ps_b.state(int(ok_b["id"]))
    assert abs(float(st_cert_a["difficulty"]) - float(st_cert_b["difficulty"])) < 1e-4, (
        f"R23-MED-02 confidence='certain' drift: A={st_cert_a['difficulty']} vs B={st_cert_b['difficulty']}"
    )

    # Post-sync Undo MUST be emitted by BOTH incremental since_seq AND since_reviewed_at cursors (R23-MED-01)
    ps_a.undo(int(ok_a["id"]), "req_cert_1", now=now_t + 30.0)
    inc_seq_rows, _ = sync_store.pull_fsrs_revlog_deltas(
        since_seq=int(seq1), session_db_path=Path(sess_a.db_path)
    )
    inc_ts_rows, _ = sync_store.pull_fsrs_revlog_deltas(
        since_reviewed_at=now_t, session_db_path=Path(sess_a.db_path)
    )
    assert len(inc_seq_rows) == 1 and inc_seq_rows[0]["undone_at"] is not None, (
        f"R23-MED-01 since_seq dropped undo: {inc_seq_rows}"
    )
    assert len(inc_ts_rows) == 1 and inc_ts_rows[0]["undone_at"] is not None, (
        f"R23-MED-01 since_ts dropped undo: {inc_ts_rows}"
    )
    sync_store.replay_fsrs_revlog_idempotent(inc_seq_rows, session_db_path=Path(sess_b.db_path))
    assert ps_b.state(int(ok_b["id"]))["review_count"] == 0

    # Revoked material ACL across Sync Revlog, Scratchpad, Leech, Lineage, Autopilot & Pass60 (R23-HIGH-03)
    ps_a.review(int(sec_a["id"]), "req_sec_1", 0, "again", "SECRET_ANS", now=now_t + 60.0)
    with sqlite3.connect(sess_a.db_path) as conn:
        conn.execute(
            "UPDATE practice_review_state SET lapses = 6, due_at = ? WHERE entry_id = ?",
            (now_t - 60.0, int(sec_a["id"])),
        )
        conn.commit()
    rev_scoped, _ = sync_store.pull_fsrs_revlog_deltas(
        since_seq=0, session_db_path=Path(sess_a.db_path), allowed_material_ids={"mat_ok"}
    )
    assert all(r["request_id"] != "req_sec_1" for r in rev_scoped), (
        f"Revlog leaked revoked material: {rev_scoped}"
    )
    rev_all, _ = sync_store.pull_fsrs_revlog_deltas(
        since_seq=0, session_db_path=Path(sess_a.db_path)
    )
    sec_ev = [r for r in rev_all if r["request_id"] == "req_sec_1"]
    with pytest.raises(PermissionError):
        sync_store.replay_fsrs_revlog_idempotent(
            sec_ev, session_db_path=Path(sess_b.db_path), allowed_material_ids={"mat_ok"}
        )
    with sqlite3.connect(sess_a.db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, card_state, streak, lapses, review_count, version) VALUES (?, 1, ?, ?, 1.0, 2.5, 'review', 0, 1, 1, 1)",
            (int(ok_a["id"]), now_t - 7200, now_t - 60),
        )
        conn.commit()
    # Mixing an L2 exam textbook alongside an L0 reference book preserves per-material L2 reviews while keeping L0 zero-debt!
    save_study_target(
        active_goal_tier="L2_solid80", overview_only_no_debt=False, material_id="mat_ok"
    )
    save_study_target(
        active_goal_tier="L0_overview", overview_only_no_debt=True, material_id="mat_ref_casual"
    )
    assert load_study_target(material_id="mat_ok")["overview_only_no_debt"] is False
    assert load_study_target(material_id="mat_ref_casual")["overview_only_no_debt"] is True
    assert int(ok_a["id"]) in ps_a.queue("UTC", limit=10, now=now_t + 120.0)
