"""Per-learner, per-workspace study preferences in the owning chat database."""

from contextlib import contextmanager
import json

from deeptutor.services.session.sqlite_store import get_sqlite_session_store
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .identity import scope_keys


def _ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS workspace_preferences(
        user_id TEXT NOT NULL, workspace_id TEXT NOT NULL, key TEXT NOT NULL,value_json TEXT NOT NULL,
        PRIMARY KEY(user_id,workspace_id,key))""")


def read_preference(key, legacy_path=None):
    scope = scope_keys(None, None)
    with open_sqlite(get_sqlite_session_store().db_path) as conn:
        _ensure(conn)
        row = conn.execute(
            "SELECT value_json FROM workspace_preferences WHERE user_id=? AND workspace_id=? AND key=?",
            (*scope, key),
        ).fetchone()
        if row:
            return json.loads(row[0])
        if legacy_path is None or not legacy_path.is_file():
            return {}
        try:
            data = json.loads(legacy_path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return {}
        if not isinstance(data, dict):
            return {}
        conn.execute(
            "INSERT OR IGNORE INTO workspace_preferences VALUES(?,?,?,?)",
            (*scope, key, json.dumps(data)),
        )
        return json.loads(
            conn.execute(
                "SELECT value_json FROM workspace_preferences WHERE user_id=? AND workspace_id=? AND key=?",
                (*scope, key),
            ).fetchone()[0]
        )


@contextmanager
def edit_preference(key, legacy_path=None):
    first = read_preference(key, legacy_path)
    scope = scope_keys(None, None)
    with open_sqlite(get_sqlite_session_store().db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT value_json FROM workspace_preferences WHERE user_id=? AND workspace_id=? AND key=?",
            (*scope, key),
        ).fetchone()
        data = json.loads(row[0]) if row else first
        yield data
        conn.execute(
            "INSERT INTO workspace_preferences VALUES(?,?,?,?) ON CONFLICT(user_id,workspace_id,key) DO UPDATE SET value_json=excluded.value_json",
            (*scope, key, json.dumps(data, ensure_ascii=False)),
        )
