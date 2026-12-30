"""Offline suspend/resume faults using synthetic workspaces and local SQLite only."""

from contextlib import closing
import sqlite3

import pytest


@pytest.mark.parametrize(
    "result",
    [
        (1, -1, -1),
        (1, 4, 1),
        (0, -1, -1),
        (0, 8, 7),
        None,
        sqlite3.OperationalError("database is locked"),
    ],
)
def test_suspend_skips_busy_or_incomplete_checkpoints_and_continues(tmp_path, monkeypatch, result):
    from deeptutor.runtime import power_lifecycle

    closed = []
    attempts = []
    root = tmp_path / "data" / "user"
    root.mkdir(parents=True)
    for name in ("chat_history.db", "deterministic_sync.sqlite3"):
        (root / name).touch()

    class Database:
        def __init__(self, path, **kwargs):
            self.name = path.name
            self.row = result if self.name == "chat_history.db" else (0, 3, 3)

        def execute(self, query):
            assert query == "PRAGMA wal_checkpoint(PASSIVE)"
            attempts.append(self.name)
            if isinstance(self.row, Exception):
                raise self.row
            return self

        def fetchall(self):
            return [self.row]

        def fetchone(self):
            return self.row

        def close(self):
            closed.append(self.name)

    monkeypatch.setattr(power_lifecycle, "connect_sqlite", Database)
    assert power_lifecycle._passive_wal_checkpoints(tmp_path) == 1
    assert attempts == ["chat_history.db", "deterministic_sync.sqlite3"]
    assert closed == attempts


def test_suspend_does_not_pin_a_new_handle_or_advance_a_live_reader(tmp_path, monkeypatch):
    from deeptutor.runtime import power_lifecycle
    from deeptutor.services.storage import sqlite_conn

    monkeypatch.setenv(sqlite_conn.SQLITE_POOL_ENV, "1")
    db = tmp_path / "data" / "user" / "chat_history.db"
    db.parent.mkdir(parents=True)
    try:
        with closing(sqlite3.connect(db)) as writer, closing(sqlite3.connect(db)) as reader:
            assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
            writer.execute("PRAGMA wal_autocheckpoint=0")
            writer.execute("PRAGMA user_version=37")
            writer.execute("CREATE TABLE old_rows (value TEXT)")
            writer.execute("INSERT INTO old_rows VALUES ('old')")
            writer.commit()
            reader.execute("BEGIN")
            assert reader.execute("SELECT * FROM old_rows").fetchall() == [("old",)]
            writer.execute("INSERT INTO old_rows VALUES ('new')")
            writer.commit()

            assert power_lifecycle._passive_wal_checkpoints(tmp_path) == 0
            assert reader.execute("SELECT * FROM old_rows").fetchall() == [("old",)]
            reader.rollback()
            assert power_lifecycle._passive_wal_checkpoints(tmp_path) == 1
            assert sqlite_conn.close_thread_local_connections(db) == 0
            assert reader.execute("SELECT * FROM old_rows ORDER BY rowid").fetchall() == [
                ("old",),
                ("new",),
            ]
            assert reader.execute("PRAGMA user_version").fetchone()[0] == 37
            assert reader.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    finally:
        sqlite_conn.close_thread_local_connections(db)
