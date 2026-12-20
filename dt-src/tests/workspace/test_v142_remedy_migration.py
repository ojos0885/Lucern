"""Migrated rating corrections must never undo a different workspace's review."""

import json
import sqlite3

from deeptutor.services.practice.fsrs_optimizer_local import undo_hard_misuse_remedy
from deeptutor.services.workspace import unify_migrator


def _review_database(request, rating, eid, batch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE practice_review_events (
            request_id TEXT PRIMARY KEY, entry_id INTEGER, rating TEXT, outcome_json TEXT, reviewed_at REAL
        );
        CREATE TABLE practice_fsrs_remedy_batches (
            batch_id TEXT PRIMARY KEY, snapshot_meta_json TEXT, created_at REAL, undone_at REAL
        );
        CREATE TABLE practice_fsrs_remedy_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT, table_name TEXT,
            row_key_col TEXT, row_key TEXT, entry_id INTEGER, prev_rating TEXT,
            prev_outcome_json TEXT, new_rating TEXT, new_outcome_json TEXT
        );
    """)
    db.execute("INSERT INTO practice_review_events VALUES (?,?,?, '{}', 1)", (request, eid, rating))
    db.execute(
        "INSERT INTO practice_fsrs_remedy_batches VALUES (?, ?, 2, NULL)",
        (batch, json.dumps({"affected_entry_ids": [eid]})),
    )
    db.execute(
        """INSERT INTO practice_fsrs_remedy_items VALUES
           (1, ?, 'practice_review_events', 'rowid', '1', ?, 'hard', '{}', 'again', '{}')""",
        (batch, eid),
    )
    db.commit()
    return db


def test_remedy_moves_by_event_identity_and_cannot_touch_local_row_one():
    src = _review_database("from-import", "again", 1, "incoming")
    dst = _review_database("already-here", "again", 1, "old")
    dst.execute("INSERT INTO practice_review_events VALUES ('from-import', 7, 'again', '{}', 1)")
    try:
        for _ in range(2):
            unify_migrator._merge_remedy_history(
                src,
                dst,
                {("notebook_entries", 1): 7},
                lambda x: x,
                lambda *a, **k: None,
            )
        assert dst.execute("SELECT count(*) FROM practice_fsrs_remedy_items").fetchone()[0] == 2
        assert dst.execute(
            "SELECT entry_id, row_key_col, row_key FROM practice_fsrs_remedy_items WHERE batch_id='incoming'"
        ).fetchone() == (7, "request_id", "from-import")
        meta = dst.execute(
            "SELECT snapshot_meta_json FROM practice_fsrs_remedy_batches WHERE batch_id='incoming'"
        ).fetchone()[0]
        assert json.loads(meta)["affected_entry_ids"] == [7]
        result = undo_hard_misuse_remedy(dst, batch_id="incoming")
        assert result["ok"]
        assert dict(dst.execute("SELECT request_id, rating FROM practice_review_events")) == {
            "from-import": "hard",
            "already-here": "again",
        }
    finally:
        src.close()
        dst.close()


def test_colliding_request_id_cannot_install_an_undo_on_unrelated_entry():
    src = _review_database("duplicate", "again", 1, "incoming")
    dst = _review_database("duplicate", "again", 1, "local")
    try:
        unify_migrator._merge_remedy_history(
            src,
            dst,
            {("notebook_entries", 1): 9},
            lambda x: x,
            lambda *a, **k: None,
        )
        assert not dst.execute(
            "SELECT 1 FROM practice_fsrs_remedy_items WHERE batch_id='incoming'"
        ).fetchone()
    finally:
        src.close()
        dst.close()


def test_merge_remedy_binds_values_and_preserves_quoted_extension_columns():
    from contextlib import closing

    batch = "a'b"
    with (
        closing(_review_database("local", "again", 1, "old")) as dst,
        closing(_review_database("incoming", "again", 1, batch)) as src,
    ):
        for db in (src, dst):
            db.execute('ALTER TABLE practice_fsrs_remedy_batches ADD COLUMN "note""label" TEXT')
        src.execute('UPDATE practice_fsrs_remedy_batches SET "note""label"=?', ("learner's note",))
        unify_migrator._merge_remedy_history(
            src,
            dst,
            {("notebook_entries", 1): 7},
            lambda x: x,
            lambda *a, **k: None,
        )
        assert dst.execute(
            'SELECT "note""label" FROM practice_fsrs_remedy_batches WHERE batch_id=?', (batch,)
        ).fetchone() == ("learner's note",)
