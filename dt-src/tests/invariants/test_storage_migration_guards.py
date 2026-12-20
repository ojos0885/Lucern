from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.services.backup.upgrade_snapshot import create_core_state_v2_snapshot
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.storage.sqlite_conn import connect_sqlite, close_thread_local_connections


def test_external_path_precedence_dedup_and_offline_audit(tmp_path):
    home = tmp_path / "home"
    registry = home / "data/user/.runtime/workspaces.sqlite3"
    registry.parent.mkdir(parents=True)
    external = tmp_path / "course"
    data = external / ".deeptutor/data"
    data.mkdir(parents=True)
    with closing(sqlite3.connect(data / "notes.db")) as db:
        db.execute("CREATE TABLE notes (id INTEGER)")
    offline = tmp_path / "offline"
    with closing(sqlite3.connect(registry)) as db, db:
        db.execute("CREATE TABLE workspaces(id TEXT PRIMARY KEY, payload TEXT)")
        for name, payload in [
            ("1", {"path": str(external), "root": str(offline)}),
            ("2", {"root": str(external)}), ("3", {"root_path": str(offline)}),
        ]:
            db.execute("INSERT INTO workspaces VALUES (?, ?)", (name, json.dumps(payload)))
    result = create_core_state_v2_snapshot(
        runtime_home=home, user_root=tmp_path, runtime_id="test", min_free_bytes=0
    )
    manifest = json.loads((Path(result["backup"]) / "backup-manifest.json").read_text("utf-8"))
    assert [ws["status"] for ws in manifest["workspace_discovery"]] == [
        "captured", "excluded", "inaccessible",
    ]
    assert len(list(Path(result["backup"]).rglob("notes.db"))) == 1
    assert not offline.exists()


@pytest.mark.parametrize("interrupted", ["renamed", "empty_placeholder", "ddl_failure"])
def test_notebook_rebuild_preserves_categories_and_resumes_new(tmp_path, interrupted):
    path = tmp_path / "legacy.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE sessions(id TEXT PRIMARY KEY, title TEXT, created_at REAL, updated_at REAL);
            INSERT INTO sessions VALUES ('s','',1,2);
            CREATE TABLE notebook_entries(
              id INTEGER PRIMARY KEY, session_id TEXT, question_id TEXT, question TEXT,
              question_type TEXT, options_json TEXT, correct_answer TEXT, explanation TEXT,
              difficulty TEXT, user_answer TEXT, is_correct INTEGER, bookmarked INTEGER,
              followup_session_id TEXT, created_at REAL, updated_at REAL, UNIQUE(session_id,question_id));
            INSERT INTO notebook_entries VALUES(7,'s','q','?','','{}','','','','',0,0,'',1,2);
            CREATE TABLE notebook_entries_new AS SELECT * FROM notebook_entries;
            CREATE TABLE notebook_categories(id INTEGER PRIMARY KEY, name TEXT, created_at REAL);
            INSERT INTO notebook_categories VALUES (8,'math',1);
            CREATE TABLE notebook_entry_categories(
              entry_id INTEGER REFERENCES notebook_entries(id) ON DELETE CASCADE,
              category_id INTEGER REFERENCES notebook_categories(id) ON DELETE CASCADE);
            INSERT INTO notebook_entry_categories VALUES(7,8);
        """)
    if interrupted == "ddl_failure":
        from deeptutor.services.session.sqlite_store.schema import SQLiteSchemaMixin

        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            SQLiteSchemaMixin._resume_notebook_rebuild(db)
            db.set_authorizer(lambda action, *args: (
                sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_ALTER_TABLE
                and args[1] == "notebook_entries_new" else sqlite3.SQLITE_OK
            ))
            with pytest.raises(sqlite3.DatabaseError, match="authorized"):
                SQLiteSchemaMixin._migrate_notebook_entries_add_turn_id(db)
            db.set_authorizer(None)
            assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
            assert db.execute("SELECT id FROM notebook_entries").fetchall() == [(7,)]
            assert not db.execute("PRAGMA table_info(notebook_entries_new)").fetchall()
    SQLiteSessionStore(db_path=path)
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute("SELECT * FROM notebook_entry_categories").fetchall() == [(7, 8)]
        db.execute("INSERT INTO messages(session_id,role,created_at) VALUES ('s','user',1),('s','user',2)")
        card_id = db.execute("SELECT sync_entity_id FROM notebook_entries WHERE id=7").fetchone()[0]
        assert card_id
        db.execute("PRAGMA legacy_alter_table=ON")
        db.execute("ALTER TABLE notebook_entries RENAME TO notebook_entries_new")
        if interrupted == "empty_placeholder":
            db.execute("CREATE TABLE notebook_entries(id INTEGER PRIMARY KEY)")
    SQLiteSessionStore(db_path=path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT * FROM notebook_entry_categories").fetchall() == [(7, 8)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT sync_entity_id FROM notebook_entries WHERE id=7").fetchone() == (
            card_id,
        )
        assert db.execute(
            "SELECT tbl_name FROM sqlite_master WHERE type='trigger' AND name='notebook_sync_identity'"
        ).fetchall() == [("notebook_entries",)]
        assert db.execute("SELECT parent_message_id FROM messages").fetchall() == [(None,), (None,)]
        assert db.execute("SELECT name FROM session_migrations").fetchall() == [("messages_parent_chain_v1",)]


@pytest.mark.parametrize("pragma", ["foreign_keys=OFF", "query_only=ON", "ignore_check_constraints=ON"])
def test_pool_discards_mutated_pragmas_after_catalog_init(tmp_path, pragma):
    store = ReadingCatalogStore(tmp_path)
    try:
        with closing(connect_sqlite(store.db_path)) as conn:
            assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)
            conn.execute("CREATE TEMP TABLE leaked(id INTEGER)")
            conn.execute(f"PRAGMA {pragma}")
        with closing(connect_sqlite(store.db_path)) as conn:
            assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)
            assert not conn.execute("SELECT 1 FROM sqlite_temp_master WHERE name='leaked'").fetchone()
    finally:
        close_thread_local_connections(path_prefix=tmp_path)


def test_chat_cloud_delete_and_readonly_no_ddl(tmp_path, monkeypatch):
    path = tmp_path / "cloud.db"
    monkeypatch.setenv("LUCERN_CLOUD_SYNC_PATHS", json.dumps([str(tmp_path)]))
    SQLiteSessionStore(db_path=path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
    original = path.read_bytes()
    monkeypatch.setenv("DEEPTUTOR_READONLY_SCHEMA_MODE", "1")
    SQLiteSessionStore(db_path=path)
    assert path.read_bytes() == original
