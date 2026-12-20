from __future__ import annotations

import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import time

import pytest

from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_r11_redteam_orphan_cascade_and_closed_loop_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R11 certification regressions:
    - R11-MAJOR-01: Orphaned practice_step_diagnoses & practice_transfer_challenges rows MUST NOT
      bypass ACL via LEFT JOIN notebook_entries; delete_notebook_entry cascades child rows.
    - R11-MINOR-01: get_closed_loop_stats & generate_exam_cheatsheet fail closed when
      notebook_entries is absent AND default to assigned_reading_material_ids() on direct calls.
    """
    import deeptutor.learning.storage as ls_mod
    import deeptutor.multi_user.learning_access as la
    from deeptutor.services.path_service import PathService
    from deeptutor.services.practice.closed_loop_engine.capture_and_remediation import (
        get_cognitive_habit_ledger,
    )
    from deeptutor.services.practice.closed_loop_engine.diagnostics import (
        build_learner_blindspot_radar,
        list_active_blindspots,
    )
    from deeptutor.services.practice.closed_loop_engine.micro_checks import (
        ensure_closed_loop_tables,
        get_closed_loop_stats,
    )
    from deeptutor.services.practice.closed_loop_engine.rubric_and_staging import (
        generate_exam_cheatsheet,
    )
    from deeptutor.services.practice.misconceptions import ensure_misconception_tables

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r11_data"))
    monkeypatch.setattr(ls_mod, "get_path_service", lambda: PathService(tmp_path / "r11_data"))

    db = tmp_path / "r11.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_del_r11",
                    "question": "Will be deleted revoked entry",
                    "correct_answer": "SECRET_DEL",
                    "material_id": "mat_rev",
                    "is_correct": False,
                }
            ],
        )
    )
    e_del = int(
        asyncio.run(
            sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_del_r11")
        )["id"]
    )
    with pstore.connect() as conn:
        ensure_closed_loop_tables(conn)
        ensure_misconception_tables(conn)
        # Seed child rows attached to e_del (to verify delete cascade) AND pre-existing orphaned entry_id=99991 (to verify SQL n.id IS NOT NULL guard)
        conn.execute(
            "INSERT INTO practice_step_diagnoses(diag_id, entry_id, broken_step_number, broken_step_text, bug_tag, diagnosis, fix_guide, created_at) "
            "VALUES ('sd_del_r11', ?, 1, 'x', 'DEL_CASCADE_BUG', 'd', 'f', ?), "
            "       ('sd_orp_r11', 99991, 1, 'x', 'ORPHAN_SECRET_BUG_R11', 'orphan diag', 'f', ?)",
            (e_del, now, now),
        )
        conn.execute(
            "INSERT INTO practice_transfer_challenges(challenge_id, entry_id, diagnosis_tag, diagnosis_detail, question, options_json, correct_answer, explanation, was_original_correct, verified, passed, user_answer, created_at, verified_at) "
            "VALUES ('tc_del_r11', ?, 'DEL_TC_TAG', 'DEL_TC_DETAIL', 'Q', '{}', 'A', 'E', 1, 1, 0, 'B', ?, ?), "
            "       ('tc_orp_r11', 99991, 'ORPHAN_SECRET_TC_R11', 'ORPHAN_TC_DETAIL_R11', 'Q', '{}', 'A', 'E', 1, 1, 0, 'B', ?, ?)",
            (e_del, now, now, now, now),
        )
        conn.execute(
            "INSERT INTO practice_distractor_misconceptions(owner_kind, owner_id, option_key, code, tag, reason, bridge, updated_at) "
            "VALUES ('entry', ?, 'A', 'c1', 'DEL_MISC', 'r', 'b', ?)",
            (str(e_del), now),
        )

    # 1) Verify delete_notebook_entry cascade-deletes child rows for e_del
    assert asyncio.run(sstore.delete_notebook_entry(e_del)) is True
    with pstore.connect() as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM practice_step_diagnoses WHERE entry_id = ?", (e_del,)
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM practice_transfer_challenges WHERE entry_id = ?", (e_del,)
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM practice_distractor_misconceptions WHERE owner_id = ?",
                (str(e_del),),
            ).fetchone()[0]
            == 0
        )

    # 2) Verify pre-existing orphan entry_id=99991 is blocked across ALL 4 surfaces under restricted learner (even without passing explicit allowed_material_ids!)
    allowed_set = {"mat_ok"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))

    assert "ORPHAN_SECRET_BUG_R11" not in str(list_active_blindspots(db, limit=20))
    assert "ORPHAN_SECRET_BUG_R11" not in str(build_learner_blindspot_radar(db, language="en"))

    ledger = get_cognitive_habit_ledger(db, language="zh")
    assert ledger["total_transfer_tested"] == 0 and ledger["cognitive_habits"] == []

    stats = get_closed_loop_stats(db)
    assert stats["illusions_caught_count"] == 0 and "ORPHAN_SECRET_BUG_R11" not in str(stats)

    cheat = asyncio.run(generate_exam_cheatsheet(db, language="zh"))
    assert "ORPHAN_SECRET_TC_R11" not in str(cheat) and "ORPHAN_TC_DETAIL_R11" not in str(cheat)

    # 3) Verify missing notebook_entries table fails closed in get_closed_loop_stats & generate_exam_cheatsheet
    db_nonb = tmp_path / "r11_nonb.sqlite3"
    with closing(sqlite3.connect(db_nonb)) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            "INSERT INTO practice_transfer_challenges(challenge_id, entry_id, diagnosis_tag, diagnosis_detail, question, options_json, correct_answer, explanation, was_original_correct, verified, passed, user_answer, created_at, verified_at) "
            "VALUES ('tc_nonb_r11', 77, 'NONB_SECRET_TC_R11', 'NONB_DETAIL', 'Q', '{}', 'A', 'E', 1, 1, 0, 'B', ?, ?)",
            (now, now),
        )
        conn.commit()
    stats_nonb = get_closed_loop_stats(db_nonb, allowed_material_ids=allowed_set)
    assert stats_nonb["illusions_caught_count"] == 0 and stats_nonb["transfer_verified_count"] == 0
    cheat_nonb = asyncio.run(
        generate_exam_cheatsheet(db_nonb, language="zh", allowed_material_ids=allowed_set)
    )
    assert "NONB_SECRET_TC_R11" not in str(cheat_nonb)


def test_r12_redteam_sync_orphan_and_minors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R12 certification regressions covering R12-MAJOR-01 and R12-MINOR-01..03."""
    import deeptutor.learning.storage as ls_mod
    import deeptutor.multi_user.learning_access as la
    from deeptutor.services.path_service import PathService
    from deeptutor.services.practice.closed_loop_engine.micro_checks import (
        ensure_closed_loop_tables,
        get_closed_loop_stats,
    )
    from deeptutor.services.practice.fsrs_optimizer_local import extract_clean_card_histories
    from deeptutor.services.practice.misconceptions import ensure_misconception_tables

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r12_data"))
    monkeypatch.setattr(ls_mod, "get_path_service", lambda: PathService(tmp_path / "r12_data"))

    db = tmp_path / "r12.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "q_ok_r12",
                    "question": "Allowed R12 Q",
                    "correct_answer": "1",
                    "material_id": "mat_ok",
                    "knowledge_point_id": "KC_OK_R12",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_r12",
                    "question": "Revoked R12 Q",
                    "correct_answer": "9",
                    "material_id": "mat_rev",
                    "knowledge_point_id": "KC_REV_SECRET_R12",
                    "is_correct": False,
                },
            ],
        )
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "q_ok_r12"))[
            "id"
        ]
    )
    e_rev = int(
        asyncio.run(
            sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_r12")
        )["id"]
    )
    with pstore.connect() as conn:
        ensure_closed_loop_tables(conn)
        ensure_misconception_tables(conn)
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, lapses, due_at, review_count) VALUES (?, 1, ?, 1, ?, 1), (?, 1, ?, 5, ?, 5)",
            (e_ok, now - 86400, now - 60, e_rev, now - 86400, now - 60),
        )
        # Seed revlog for allowed e_ok and revoked e_rev
        conn.execute(
            """INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json)
               VALUES ('req_ok_r12', ?, 'good', '1', ?, '{"correct": true}'),
                      ('req_rev_r12', ?, 'again', '0', ?, '{"correct": false}')""",
            (e_ok, now - 30, e_rev, now - 20),
        )
        # Seed transfer challenge + owner_kind='transfer' misconception on e_rev (R12-MINOR-03)
        conn.execute(
            "INSERT INTO practice_transfer_challenges(challenge_id, entry_id, diagnosis_tag, diagnosis_detail, question, options_json, correct_answer, explanation, was_original_correct, verified, passed, user_answer, created_at, verified_at) "
            "VALUES ('tc_r12_del', ?, 'TAG', 'DET', 'Q', '{}', 'A', 'E', 1, 1, 0, 'B', ?, ?)",
            (e_rev, now, now),
        )
        conn.execute(
            "INSERT INTO practice_distractor_misconceptions(owner_kind, owner_id, option_key, code, tag, reason, bridge, updated_at) "
            "VALUES ('transfer', 'tc_r12_del', 'A', 'c_tr', 'TR_MISC', 'r', 'b', ?)",
            (now,),
        )
    # Inject pre-existing orphaned revlog row (entry_id=99991) with default FK off (R12-MAJOR-01)
    with closing(sqlite3.connect(db)) as raw_conn:
        raw_conn.execute(
            """INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json)
               VALUES ('req_orp_r12', 99991, 'again', 'ORPHAN_SECRET_ANS', ?, '{"correct": false}')""",
            (now - 10,),
        )
        raw_conn.commit()

    allowed_set = {"mat_ok"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))

    # --- R12-MAJOR-01: pull_fsrs_revlog_deltas blocks orphaned revlog AND fails closed without notebook_entries ---
    sync_store = DeterministicSyncStore(
        db_path=tmp_path / "sync_r12.sqlite3", blobs_dir=tmp_path / "blobs_r12"
    )
    deltas, _ = sync_store.pull_fsrs_revlog_deltas(
        since_seq=0,
        session_db_path=db,
        allowed_material_ids=allowed_set,
    )
    assert [int(d["entry_id"]) for d in deltas] == [e_ok]
    assert "ORPHAN_SECRET_ANS" not in str(deltas)

    # DB without notebook_entries table MUST fail closed in both pull_fsrs_revlog_deltas and fsrs_optimizer_local
    db_nonb = tmp_path / "r12_nonb.sqlite3"
    with closing(sqlite3.connect(db_nonb)) as conn:
        conn.execute(
            """CREATE TABLE practice_review_events(
                request_id TEXT PRIMARY KEY, entry_id INTEGER, rating TEXT, answer TEXT,
                reviewed_at REAL, outcome_json TEXT, hint_level_used INTEGER DEFAULT 0,
                answer_revealed INTEGER DEFAULT 0, undone_at REAL DEFAULT NULL
            )"""
        )
        conn.execute(
            """INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json)
               VALUES ('r_nonb_1', 1, 'good', 'SECRET', ?, '{"correct": true}'),
                      ('r_nonb_2', 1, 'good', 'SECRET', ?, '{"correct": true}')""",
            (now - 200, now - 100),
        )
        conn.commit()
    deltas_nonb, _ = sync_store.pull_fsrs_revlog_deltas(
        since_seq=0, session_db_path=db_nonb, allowed_material_ids=allowed_set
    )
    assert deltas_nonb == []

    # --- R12-MINOR-02: fsrs_optimizer_local fails closed without notebook_entries ---
    with closing(sqlite3.connect(db_nonb)) as conn:
        conn.row_factory = sqlite3.Row
        assert extract_clean_card_histories(conn, allowed_material_ids=allowed_set) == ([], 0)

    # --- R12-MINOR-01: direct get_closed_loop_stats(db) omitting allowed_material_ids excludes revoked KCs in top_roi_weaknesses ---
    direct_stats = get_closed_loop_stats(db)
    assert "KC_REV_SECRET_R12" not in str(direct_stats.get("top_roi_weaknesses") or [])

    # --- R12-MINOR-03: delete_notebook_entry cascades owner_kind='transfer' misconceptions too ---
    assert asyncio.run(sstore.delete_notebook_entry(e_rev)) is True
    with pstore.connect() as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM practice_distractor_misconceptions WHERE owner_kind = 'transfer' AND owner_id = 'tc_r12_del'"
            ).fetchone()[0]
            == 0
        )

    # --- R13-MINOR-01: maybe_schedule_idle_fsrs_refit captures calling-thread ACL before spawning worker ---
    import deeptutor.services.practice.fsrs_optimizer_local as fsrs_opt

    # A single review cannot qualify for fitting. Add one delayed transition
    # on the authorized card after the delta-count assertions above.
    with pstore.connect() as conn:
        conn.execute(
            """INSERT INTO practice_review_events(request_id, entry_id, rating, answer, reviewed_at, outcome_json)
               VALUES ('req_earlier_r12', ?, 'again', '0', ?, '{"correct": false}')""",
            (e_ok, now - 2 * 86400),
        )
    captured_calls: list[set[str] | None] = []
    done_evt = __import__("threading").Event()

    def _fake_fit(path: Path, *, force: bool = False, allowed_material_ids=None):
        captured_calls.append(allowed_material_ids)
        done_evt.set()
        return {}

    monkeypatch.setattr(fsrs_opt.time, "sleep", lambda _s: None)
    monkeypatch.setattr(fsrs_opt, "MIN_VALID_REVIEWS_FOR_FIT", 1)
    monkeypatch.setattr(fsrs_opt, "fit_personalized_fsrs_weights", _fake_fit)
    fsrs_opt.maybe_schedule_idle_fsrs_refit(db)
    assert done_evt.wait(timeout=5.0)
    assert captured_calls == [{"mat_ok"}]
