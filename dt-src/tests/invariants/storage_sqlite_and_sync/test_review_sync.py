from __future__ import annotations

import ast
import inspect
from pathlib import Path
import sqlite3
import time

DT_SRC = Path(__file__).resolve().parents[3]


DEEPTUTOR_ROOT = DT_SRC / "deeptutor"


def test_deterministic_sync_never_falls_back_to_remote_entry_id_on_unknown_sync_key(
    tmp_path,
) -> None:
    """SYNC-C1 invariant: unknown sync_key must defer without ACKing or corrupting unrelated local cards."""
    from deeptutor.services.deterministic_sync import DeterministicSyncStore
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "chat_history.db"
    SQLiteSessionStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        conn.execute(
            "INSERT INTO notebook_entries(id, origin_type, origin_ref, question_id, question, correct_answer, created_at, updated_at) VALUES (1, 'manual', 'ref-y', 'q-y', 'Local Card Y', 'Ans Y', ?, ?)",
            (time.time(), time.time()),
        )
        conn.commit()

    sync_store = DeterministicSyncStore(db_path=tmp_path / "deterministic_sync.sqlite3")
    applied, acked = sync_store.replay_fsrs_revlog_idempotent(
        [
            {
                "request_id": "req-remote-card-x-1",
                "sync_key": "sha256:nonexistent_remote_card_x",
                "entry_id": 1,  # Remote device's integer ID 1 collides with Local Card Y!
                "rating": "again",
                "reviewed_at": time.time(),
            }
        ],
        session_db_path=db_path,
    )
    assert applied == 0, (
        "SYNC-C1 regression: review for unknown sync_key corrupted unrelated local entry_id=1!"
    )
    assert "req-remote-card-x-1" not in acked, (
        "SYNC-C1 regression: unapplied review for unknown sync_key was permanently ACKed!"
    )
    with sqlite3.connect(db_path) as conn:
        cnt = conn.execute(
            "SELECT COUNT(*) FROM practice_review_events WHERE entry_id = 1"
        ).fetchone()[0]
    assert cnt == 0


def test_deterministic_sync_pull_captures_late_arriving_offline_reviews(tmp_path) -> None:
    """SYNC-H1 invariant: revlog pull must not drop late-arriving offline reviews with older reviewed_at."""
    from deeptutor.services.deterministic_sync import DeterministicSyncStore
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "chat_history.db"
    SQLiteSessionStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        conn.execute(
            "INSERT INTO notebook_entries(id, origin_type, origin_ref, question_id, question, correct_answer, created_at, updated_at) VALUES (1, 'manual', 'ref-a', 'q-a', 'Card A', 'Ans A', 100.0, 100.0)"
        )
        conn.commit()

    sync_store = DeterministicSyncStore(db_path=tmp_path / "deterministic_sync.sqlite3")
    # Device B pushes a review at t=200 first
    sync_store.replay_fsrs_revlog_idempotent(
        [{"request_id": "req-b-200", "entry_id": 1, "rating": "good", "reviewed_at": 200.0}],
        session_db_path=db_path,
    )
    batch1, hwm1 = sync_store.pull_fsrs_revlog_deltas(since_seq=0, session_db_path=db_path)
    assert len(batch1) == 1
    cursor_seq = int(hwm1)

    # Device A reconnects later and pushes an older offline review done at t=150
    sync_store.replay_fsrs_revlog_idempotent(
        [{"request_id": "req-a-150", "entry_id": 1, "rating": "again", "reviewed_at": 150.0}],
        session_db_path=db_path,
    )
    batch2, _ = sync_store.pull_fsrs_revlog_deltas(since_seq=cursor_seq, session_db_path=db_path)
    req_ids = [row["request_id"] for row in batch2]
    assert "req-a-150" in req_ids, (
        "SYNC-H1 regression: late-arriving offline review (t=150 < t=200) was permanently skipped by cursor!"
    )


def test_learning_backup_restores_every_selected_directory(tmp_path):
    from deeptutor.services.backup.engine import INCLUDE_DIRS
    from tests.backup_v2_fixture import export_snapshot, restore_snapshot

    source = tmp_path / "source"
    for directory in INCLUDE_DIRS:
        item = source / "data" / directory / "fixture.json"
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_text('{"learning":true}')
    archive, _ = export_snapshot(source)
    dest = tmp_path / "restored/data"
    restore_snapshot(archive, dest)
    for directory in INCLUDE_DIRS:
        assert (dest / directory / "fixture.json").is_file()


def test_all_fsrs_schedule_writers_persist_dsr_columns() -> None:
    """AI/FSRS invariant: every production SQL writer calling schedule() must persist stability, difficulty, card_state."""
    targets = [
        DEEPTUTOR_ROOT / "learning" / "assessment.py",
        DEEPTUTOR_ROOT / "services" / "practice" / "tutor_guard.py",
    ]
    offenders: list[str] = []
    for path in targets:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            seg = ast.get_source_segment(text, node) or ""
            if "practice_review_state" in seg and "schedule(" in seg:
                for col in ("stability", "difficulty", "card_state"):
                    if col not in seg:
                        offenders.append(
                            f"{path.relative_to(DT_SRC)}:{node.name} missing column '{col}'"
                        )
    assert not offenders, f"FSRS-6 DSR drop regression: {offenders}"


def test_webdav_merge_propagates_newer_explanation_and_tombstones(tmp_path: Path) -> None:
    """SYNC-H3 invariant: WebDAV merge must propagate newer explanations (LWW) and deletion tombstones."""
    from deeptutor.services.practice.webdav_sync import export_sync_snapshot, merge_sync_snapshot

    db_path = tmp_path / "sessions.db"
    snap_v1 = {
        "schema_version": 1,
        "entries": [
            {
                "origin_type": "quiz",
                "question_id": "q-sync-h3-1",
                "question": "Compute d/dx (x^3)",
                "correct_answer": "3x^2",
                "explanation": "Initial draft explanation",
                "created_at": 1000.0,
                "updated_at": 1000.0,
            },
            {
                "origin_type": "quiz",
                "question_id": "q-sync-h3-2",
                "question": "Obsolete duplicate card",
                "correct_answer": "0",
                "explanation": "To be deleted",
                "created_at": 1000.0,
                "updated_at": 1000.0,
            },
        ],
        "events": [],
    }
    res1 = merge_sync_snapshot(db_path, snap_v1)
    assert res1["inserted_cards"] == 2

    exported = export_sync_snapshot(db_path)
    by_qid = {e["question_id"]: e for e in exported["entries"]}
    key1 = by_qid["q-sync-h3-1"]["sync_key"]
    key2 = by_qid["q-sync-h3-2"]["sync_key"]

    snap_v2 = {
        "schema_version": 1,
        "entries": [
            {
                **by_qid["q-sync-h3-1"],
                "explanation": "Refined power-rule proof: d/dx(x^n) = n*x^(n-1)",
                "updated_at": 2000.0,
            },
        ],
        "deleted_sync_keys": {key2: 2000.0},
        "events": [],
    }
    res2 = merge_sync_snapshot(db_path, snap_v2)
    assert res2["updated_cards"] == 1
    assert res2["deleted_cards"] == 1

    after = export_sync_snapshot(db_path)
    after_by_key = {e["sync_key"]: e for e in after["entries"]}
    assert key1 in after_by_key
    assert after_by_key[key1]["explanation"] == "Refined power-rule proof: d/dx(x^n) = n*x^(n-1)"
    assert key2 not in after_by_key


def test_legacy_missing_undo_value_preserves_timestamp_cursor(tmp_path):
    from deeptutor.services.deterministic_sync import DeterministicSyncStore
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    path = SQLiteSessionStore(db_path=tmp_path / "school.db").db_path
    store = DeterministicSyncStore(db_path=path, blobs_dir=tmp_path / "images")
    with sqlite3.connect(path) as conn:
        initialize_practice(conn)
        conn.execute(
            """INSERT INTO notebook_entries(id,origin_type,origin_ref,question_id,question,created_at,updated_at)
            VALUES(1,'manual','notebook','speed','Define speed',100,100)"""
        )
        conn.execute(
            """INSERT INTO practice_review_events(request_id,entry_id,rating,answer,reviewed_at,outcome_json,undone_at)
            VALUES('speed-review',1,'good','distance divided by time',200,'{}','unavailable')"""
        )
    events, cursor = store.pull_fsrs_revlog_deltas(since_reviewed_at=100)
    assert cursor == 200 and [(e["request_id"], e["undone_at"]) for e in events] == [
        ("speed-review", None)
    ]
    assert store.replay_fsrs_revlog_idempotent([{**events[0], "undone_at": 250}]) == (
        1,
        ["speed-review"],
    )
    updated, cursor = store.pull_fsrs_revlog_deltas(since_reviewed_at=cursor)
    assert cursor == 250 and updated[0]["undone_at"] == 250
