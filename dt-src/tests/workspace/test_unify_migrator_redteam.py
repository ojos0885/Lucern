"""Red-team acceptance & regression suite for Lucern v1.1 F1 unify_migrator & gates.

All tests run strictly against pytest ``tmp_path`` or ``:memory:`` — NEVER
against the real user ``deeptutor-home`` directory.
"""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from deeptutor.services.backup import engine as backup_engine
from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.cognition.store import rebuild_kc_projections
from deeptutor.services.diagnostics import sqlite_preflight
from deeptutor.services.practice.chapter_checkpoint import ensure_chapter_checkpoint_tables
from deeptutor.services.practice.closed_book import ensure_closed_book_tables
from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables
from deeptutor.services.practice.fsrs_optimizer_local import ensure_personalized_fsrs_table
from deeptutor.services.practice.learner_model import ensure_kc_registry_table
from deeptutor.services.practice.reminders import ensure_reminder_prefs_table
from deeptutor.services.practice.sync_identity import ensure_tombstones
from deeptutor.services.practice.tutor_guard import ensure_tutor_guard_tables
from deeptutor.services.rag.vector_slab import VectorSlab
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.storage import sqlite_conn
from deeptutor.services.storage.sqlite_conn import connect_sqlite, open_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry, read_database
from deeptutor.services.wiki.schema import ensure_wiki_schema

SYS_WS_ID = "ws_6188c424000000000000000000bfa370"
GEN_WS_ID = "ws_270fa4f10000000000000000002a208c"
WS_A_ID = "ws_585352670000000000000000000c601b"
WS_B_ID = "ws_5031f692000000000000000000611b26"
REAL_USER_HOME_MARKER = "lucern-production-home"


def _drain_pool() -> None:
    for name in ("checkpoint_and_close_sqlite_pool", "close_thread_local_connections"):
        fn = getattr(sqlite_conn, name, None)
        if callable(fn):
            fn()
            return


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _init_full_chat_db(db_path: Path, *, include_tombstones: bool = True) -> None:
    """Create a schema-complete chat_history.db with core, cognition, wiki & practice tables."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    SQLiteSessionStore(db_path=db_path)
    with open_sqlite(db_path) as conn:
        ensure_cognition_schema(conn)
        ensure_wiki_schema(conn)
        ensure_chapter_checkpoint_tables(conn)
        ensure_closed_book_tables(conn)
        ensure_closed_loop_tables(conn)
        ensure_personalized_fsrs_table(conn)
        ensure_kc_registry_table(conn)
        ensure_reminder_prefs_table(conn)
        ensure_tutor_guard_tables(conn)
        if include_tombstones:
            ensure_tombstones(conn)
        # Ensure remaining lazy tables so schema-coverage & 25-table workspace_id
        # assertions inspect all 79+1 tables even on a clean synthetic home.
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS chem_lab_sessions (
                session_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'local',
                workspace_id TEXT NOT NULL DEFAULT 'default',
                title TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS chem_lab_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES chem_lab_sessions(session_id) ON DELETE CASCADE,
                branch_id TEXT NOT NULL DEFAULT 'main',
                seq_no INTEGER NOT NULL DEFAULT 1,
                event_id TEXT NOT NULL UNIQUE,
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS chem_lab_snapshots (
                snapshot_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES chem_lab_sessions(session_id) ON DELETE CASCADE,
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS daily_activity_log (
                owner_id TEXT NOT NULL DEFAULT 'local',
                workspace_id TEXT NOT NULL DEFAULT '',
                activity_date TEXT NOT NULL,
                reviews_completed INTEGER NOT NULL DEFAULT 0,
                minutes_studied INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (owner_id, workspace_id, activity_date)
            );
            CREATE TABLE IF NOT EXISTS daily_quest_state (
                owner_id TEXT NOT NULL DEFAULT 'local',
                workspace_id TEXT NOT NULL DEFAULT '',
                quest_date TEXT NOT NULL,
                slot INTEGER NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                target INTEGER NOT NULL DEFAULT 1,
                completed INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (owner_id, workspace_id, quest_date, slot)
            );
            CREATE TABLE IF NOT EXISTS goal_graded_study_plans (
                plan_id TEXT PRIMARY KEY,
                subject_id TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS goal_graded_diagnostics (
                diag_id TEXT PRIMARY KEY,
                plan_id TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS goal_graded_node_overrides (
                override_id TEXT PRIMARY KEY,
                plan_id TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS growth_keepsakes (
                keepsake_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS kc_aliases_legacy_v1 (
                alias_id TEXT PRIMARY KEY,
                canonical_kc_id TEXT NOT NULL DEFAULT '',
                alias_text TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS lecture_session_checkpoints (
                checkpoint_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL DEFAULT '',
                session_id TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS partner_bonds (
                bond_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS practice_boss_trials (
                trial_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS practice_distractor_misconceptions (
                item_id TEXT PRIMARY KEY,
                misconception_code TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS practice_verified_variants (
                variant_id TEXT PRIMARY KEY,
                entry_id INTEGER NOT NULL DEFAULT 0,
                question TEXT NOT NULL DEFAULT '',
                correct_answer TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS study_rhythm_prefs (
                owner_id TEXT NOT NULL DEFAULT 'local',
                workspace_id TEXT NOT NULL DEFAULT '',
                pref_key TEXT NOT NULL DEFAULT 'default',
                payload_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (owner_id, workspace_id, pref_key)
            );
            CREATE TABLE IF NOT EXISTS synergy_bitemporal_edges (
                edge_id TEXT PRIMARY KEY,
                linked_entry_id INTEGER,
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS synergy_chapter_outcomes (
                outcome_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS synergy_ecosystem_pool (
                item_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS synergy_outline_bilinks (
                link_id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_kind TEXT NOT NULL DEFAULT '',
                source_id TEXT NOT NULL DEFAULT '',
                target_raw TEXT NOT NULL DEFAULT '',
                updated_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS synergy_routing_ledger (
                ledger_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS synergy_stale_cards (
                card_id TEXT PRIMARY KEY,
                entry_id INTEGER NOT NULL DEFAULT 0,
                reason TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS user_achievements (
                achievement_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL DEFAULT '{}',
                earned_at REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS workspace_preferences (
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                key TEXT NOT NULL,
                value_json TEXT NOT NULL,
                PRIMARY KEY (user_id, workspace_id, key)
            );
            """
        )


def _init_mastery_db(db_path: Path) -> None:
    from deeptutor.learning.storage import LearningStore

    db_path.parent.mkdir(parents=True, exist_ok=True)
    LearningStore(root=db_path.parent)


def _init_doc_catalog_db(db_path: Path) -> None:
    from deeptutor.services.doc_hub.catalog import DocumentHub

    hub = DocumentHub(db_path.parent.parent)
    with hub.connect():
        pass


def _write_workspaces_catalog(
    home: Path,
    rows: list[dict[str, Any]],
    *,
    metadata: dict[str, Any] | None = None,
) -> Path:
    cat_path = home / "data" / "user" / ".runtime" / "workspaces.sqlite3"
    cat_path.parent.mkdir(parents=True, exist_ok=True)
    with open_sqlite(cat_path) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS workspaces (id TEXT PRIMARY KEY, payload TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute("DELETE FROM workspaces")
        for row in rows:
            conn.execute(
                "INSERT INTO workspaces (id, payload) VALUES (?, ?)",
                (row["workspace_id"], json.dumps(row, ensure_ascii=False)),
            )
        if metadata:
            for key, val in metadata.items():
                conn.execute(
                    "INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)",
                    (key, json.dumps(val, ensure_ascii=False)),
                )
    return cat_path


def _ws_record(
    home: Path,
    ws_id: str,
    *,
    kind: str,
    display_name: str,
    subject_id: str = "",
    owner_id: str = "local-admin",
) -> dict[str, Any]:
    root = home / "data" / "user" / "workspaces" / ws_id
    (root / ".deeptutor" / "data" / "user" / "workspace").mkdir(parents=True, exist_ok=True)
    rec: dict[str, Any] = {
        "workspace_id": ws_id,
        "owner_id": owner_id,
        "path": str(root),
        "display_name": display_name,
        "kind": kind,
        "follows_root": True,
        "archived": False,
        "created_at": "2026-12-01T00:00:00+00:00",
        "resources": {},
        "instructions": "",
    }
    if subject_id:
        rec["subject_id"] = subject_id
    return rec


@pytest.fixture
def isolated_home(tmp_path: Path, mu_isolated_root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a completely isolated synthetic DEEPTUTOR_HOME inside tmp_path."""
    home = tmp_path
    assert REAL_USER_HOME_MARKER not in str(home).lower()
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(home / "data"))

    sys_dir = home / "data" / "user" / "workspaces" / SYS_WS_ID
    gen_dir = home / "data" / "user" / "workspaces" / GEN_WS_ID
    (sys_dir / "settings").mkdir(parents=True, exist_ok=True)
    (sys_dir / "settings" / "configuration.json").write_text("{}", encoding="utf-8")
    (gen_dir / "outputs").mkdir(parents=True, exist_ok=True)
    (home / "data" / "user" / "workspace" / "reading").mkdir(parents=True, exist_ok=True)
    (home / "data" / "user" / "workspace" / "learning").mkdir(parents=True, exist_ok=True)
    (home / "data" / "knowledge_bases").mkdir(parents=True, exist_ok=True)
    (home / "data" / "knowledge_bases" / "kb_config.json").write_text("{}", encoding="utf-8")

    _init_full_chat_db(home / "data" / "user" / "chat_history.db")
    _init_mastery_db(
        home / "data" / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    )
    _write_workspaces_catalog(
        home,
        [
            _ws_record(home, SYS_WS_ID, kind="system", display_name="System workspace"),
            _ws_record(home, GEN_WS_ID, kind="general", display_name="General workspace"),
        ],
    )
    SQLiteStoreRegistry.reset_all()
    try:
        yield home
    finally:
        SQLiteStoreRegistry.reset_all()
        _drain_pool()


def _run_migrator(*argv: str) -> int:
    from deeptutor.services.workspace import unify_migrator

    _drain_pool()
    SQLiteStoreRegistry.reset_all()
    rc = unify_migrator.main(list(argv))
    _drain_pool()
    SQLiteStoreRegistry.reset_all()
    return rc


def _ws_data_root(home: Path, ws_id: str) -> Path:
    return home / "data" / "user" / "workspaces" / ws_id / ".deeptutor" / "data"


def _register_ws(home: Path, ws_id: str, *, display_name: str, subject_id: str) -> Path:
    cat_path = home / "data" / "user" / ".runtime" / "workspaces.sqlite3"
    rec = _ws_record(
        home, ws_id, kind="workspace", display_name=display_name, subject_id=subject_id
    )
    with open_sqlite(cat_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO workspaces (id, payload) VALUES (?, ?)",
            (ws_id, json.dumps(rec, ensure_ascii=False)),
        )
    ws_data = _ws_data_root(home, ws_id)
    _init_full_chat_db(ws_data / "user" / "chat_history.db")
    _init_mastery_db(ws_data / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3")
    return ws_data


def test_redteam_01_int_pk_collision_natural_key_dedup_and_fsrs_replay(isolated_home: Path) -> None:
    """#1: Colliding INT PKs remap cleanly; notebook_entries dedupes by natural key & replays FSRS-6."""
    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="High Math", subject_id="h_math")
    def_db = isolated_home / "data" / "user" / "chat_history.db"
    src_db = ws_data / "user" / "chat_history.db"
    now = 1_700_000_000.0

    with open_sqlite(def_db) as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at, subject_id) VALUES (?, ?, ?, ?, ?)",
            ("s_def", "Default Chat", now, now, "h_math"),
        )
        conn.execute(
            "INSERT INTO messages (id, session_id, role, content, created_at) VALUES (1, 's_def', 'user', 'q0', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO notebook_categories (id, name, created_at) VALUES (1, 'Physics', ?)",
            (now,),
        )
        conn.execute(
            """INSERT INTO notebook_entries
               (id, session_id, origin_type, origin_ref, turn_id, question_id, question,
                correct_answer, is_correct, suppress_fsrs, created_at, updated_at)
               VALUES (1, 's_def', 'conversation', 'shared_ref', 't_shared', 'q_shared',
                       '2+2=?', '4', 0, 0, ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO practice_review_events
               (request_id, entry_id, rating, answer, reviewed_at, outcome_json)
               VALUES ('req_def_1', 1, 'again', '5', ?, '{"correct":false}')""",
            (now + 10,),
        )

    with open_sqlite(src_db) as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at, subject_id) VALUES (?, ?, ?, ?, ?)",
            ("s_wsa", "WS Chat", now, now, "h_math"),
        )
        conn.execute(
            "INSERT INTO messages (id, session_id, role, content, created_at, parent_message_id) "
            "VALUES (1, 's_wsa', 'user', 'hi', ?, NULL)",
            (now,),
        )
        conn.execute(
            "INSERT INTO messages (id, session_id, role, content, created_at, parent_message_id) "
            "VALUES (2, 's_wsa', 'assistant', 'hello', ?, 1)",
            (now + 1,),
        )
        conn.execute(
            "INSERT INTO notebook_categories (id, name, created_at) VALUES (1, 'Physics', ?), (2, 'Calculus', ?)",
            (now, now),
        )
        # Entry 1 collides with default's natural key (origin_type, origin_ref, turn_id, question_id)
        conn.execute(
            """INSERT INTO notebook_entries
               (id, session_id, origin_type, origin_ref, turn_id, question_id, question,
                correct_answer, is_correct, suppress_fsrs, created_at, updated_at)
               VALUES (1, 's_wsa', 'conversation', 'shared_ref', 't_shared', 'q_shared',
                       '2+2=?', '4', 0, 0, ?, ?)""",
            (now, now + 50),
        )
        # Entry 2 is distinct
        conn.execute(
            """INSERT INTO notebook_entries
               (id, session_id, origin_type, origin_ref, turn_id, question_id, question,
                correct_answer, is_correct, suppress_fsrs, created_at, updated_at)
               VALUES (2, 's_wsa', 'conversation', 'ws_only_ref', 't_2', 'q_2',
                       '3+3=?', '6', 0, 0, ?, ?)""",
            (now, now + 60),
        )
        conn.execute(
            "INSERT INTO notebook_entry_categories (entry_id, category_id) VALUES (1, 1), (2, 2)"
        )
        conn.execute(
            """INSERT INTO practice_review_events
               (request_id, entry_id, rating, answer, reviewed_at, outcome_json)
               VALUES ('req_wsa_1', 1, 'good', '4', ?, '{"correct":true}'),
                      ('req_wsa_2', 2, 'again', '7', ?, '{"correct":false}')""",
            (now + 1000, now + 1010),
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    with read_database(def_db) as conn:
        msgs = conn.execute(
            "SELECT id, session_id, content, parent_message_id FROM messages ORDER BY id"
        ).fetchall()
        assert len(msgs) == 3
        wsa_msgs = [m for m in msgs if m[1] == "s_wsa"]
        assert wsa_msgs[1][3] == wsa_msgs[0][0] and wsa_msgs[1][3] != 1

        cats = dict(conn.execute("SELECT name, id FROM notebook_categories").fetchall())
        assert set(cats) == {"Physics", "Calculus"}
        assert cats["Physics"] == 1 and cats["Calculus"] != 1

        entries = conn.execute("SELECT id, origin_ref FROM notebook_entries ORDER BY id").fetchall()
        assert len(entries) == 2
        assert entries[0] == (1, "shared_ref")
        new_entry_id = entries[1][0]
        assert new_entry_id != 1

        events_shared = conn.execute(
            "SELECT request_id FROM practice_review_events WHERE entry_id = 1 ORDER BY reviewed_at"
        ).fetchall()
        assert [r[0] for r in events_shared] == ["req_def_1", "req_wsa_1"]

        state = conn.execute(
            "SELECT review_count, streak, stability FROM practice_review_state WHERE entry_id = 1"
        ).fetchone()
        assert state is not None
        assert state[0] >= 2  # replayed both again + good via FSRS-6
        assert state[2] is not None and state[2] > 0


def test_redteam_02_notebook_triggers_bypass_and_atomic_rollback_restore(
    isolated_home: Path,
) -> None:
    """#2: Bypass all 4 notebook_entries triggers during valid merge & restore them on rollback."""
    ws_a_data = _register_ws(isolated_home, WS_A_ID, display_name="Math", subject_id="h_math")
    def_db = isolated_home / "data" / "user" / "chat_history.db"
    src_a_db = ws_a_data / "user" / "chat_history.db"
    now = 1_700_000_000.0

    with open_sqlite(def_db) as conn:
        trigs = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='notebook_entries'"
            ).fetchall()
        }
        assert trigs == {
            "practice_capture_insert",
            "practice_capture_update",
            "practice_invalidate_question",
            "notebook_sync_identity",
        }

    with open_sqlite(src_a_db) as conn:
        conn.execute(
            """INSERT INTO notebook_entries
               (id, origin_type, origin_ref, turn_id, question_id, question,
                correct_answer, is_correct, suppress_fsrs, created_at, updated_at)
               VALUES (1, 'external_import', 'imp_1', 't1', 'q1', 'Q1', 'A1', 0, 0, ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT OR REPLACE INTO practice_review_state
               (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, streak, version)
               VALUES (1, 1, ?, ?, 21.0, 2.7, 4, 3)""",
            (now, now + 21 * 86400),
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    with read_database(def_db) as conn:
        row = conn.execute(
            "SELECT due_at, interval_days, streak, version FROM practice_review_state WHERE entry_id = 1"
        ).fetchone()
        assert row == pytest.approx((now + 21 * 86400, 21.0, 4, 3))
        trigs_after = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='notebook_entries'"
            ).fetchall()
        }
        assert trigs_after == {
            "practice_capture_insert",
            "practice_capture_update",
            "practice_invalidate_question",
            "notebook_sync_identity",
        }

    # Part B: inject mid-transaction failure AFTER triggers were dropped -> SQLite DDL rollback restores all 4 triggers
    ws_b_data = _register_ws(isolated_home, WS_B_ID, display_name="Bio", subject_id="h_bio")
    with open_sqlite(ws_b_data / "user" / "chat_history.db") as conn:
        conn.execute(
            """INSERT INTO notebook_entries
               (id, origin_type, origin_ref, turn_id, question_id, question,
                correct_answer, is_correct, suppress_fsrs, created_at, updated_at)
               VALUES (1, 'external_import', 'imp_fail', 't2', 'q2', 'Q2', 'A2', 0, 0, ?, ?)""",
            (now, now),
        )
        conn.execute(
            "INSERT INTO study_rhythm_prefs (owner_id, workspace_id, pref_key, payload_json, updated_at) "
            "VALUES ('local', ?, 'k_fail', '{}', ?)",
            (WS_B_ID, now),
        )

    with open_sqlite(def_db) as conn:
        conn.execute(
            """CREATE TRIGGER _test_inject_mid_tx_abort
               BEFORE INSERT ON study_rhythm_prefs
               BEGIN
                   SELECT RAISE(ABORT, 'injected mid-transaction failure');
               END"""
        )

    try:
        with pytest.raises(Exception):
            rc = _run_migrator("--home", str(isolated_home), "--apply")
            if rc != 0:
                raise RuntimeError(f"migrator failed with rc={rc}")
    finally:
        with open_sqlite(def_db) as conn:
            conn.execute("DROP TRIGGER IF EXISTS _test_inject_mid_tx_abort")

    with read_database(def_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0] == 1
        trigs_rolled_back = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='notebook_entries'"
            ).fetchall()
        }
        assert trigs_rolled_back == {
            "practice_capture_insert",
            "practice_capture_update",
            "practice_invalidate_question",
            "notebook_sync_identity",
        }


def _normalize_entry_ref_pairs(raw: Any) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    if isinstance(raw, dict):
        for tbl, cols in raw.items():
            if isinstance(cols, str):
                pairs.add((str(tbl), cols))
            elif isinstance(cols, dict):
                for col in cols:
                    pairs.add((str(tbl), str(col)))
            else:
                for col in cols:
                    pairs.add((str(tbl), str(col)))
    else:
        for item in raw:
            if isinstance(item, (tuple, list)) and len(item) >= 2:
                pairs.add((str(item[0]), str(item[1])))
    return pairs


def test_redteam_03_undeclared_fk_coverage_and_remapping(isolated_home: Path) -> None:
    """#3: Dynamic PRAGMA inspection confirms 13 scalar + 1 JSON entry_id refs & 4 message_id refs."""
    from deeptutor.services.workspace import unify_migrator

    expected_scalar_entry_refs = {
        ("assessment_attempts", "notebook_entry_id"),
        ("cognitive_evidence_log", "entry_id"),
        ("practice_attempt_artifacts", "entry_id"),
        ("practice_closed_book_retests", "entry_id"),
        ("practice_feedback_events", "entry_id"),
        ("practice_fsrs_remedy_items", "entry_id"),
        ("practice_micro_checks", "committed_entry_id"),
        ("practice_staged_cards", "committed_entry_id"),
        ("practice_step_diagnoses", "entry_id"),
        ("practice_transfer_challenges", "entry_id"),
        ("practice_verified_variants", "entry_id"),
        ("synergy_bitemporal_edges", "linked_entry_id"),
        ("synergy_stale_cards", "entry_id"),
    }
    expected_json_entry_ref = ("practice_chapter_checkpoints", "queued_entry_ids_json")
    expected_msg_refs = {
        ("messages", "parent_message_id"),
        ("turns", "assistant_message_id"),
        ("practice_turn_reference_solutions", "assistant_message_id"),
        ("sessions", "summary_up_to_msg_id"),
    }

    undeclared = _normalize_entry_ref_pairs(getattr(unify_migrator, "UNDECLARED_ENTRY_ID_REFS"))
    assert expected_scalar_entry_refs <= undeclared
    if expected_json_entry_ref not in undeclared:
        json_refs = _normalize_entry_ref_pairs(
            getattr(unify_migrator, "UNDECLARED_ENTRY_ID_JSON_REFS", ())
        )
        assert expected_json_entry_ref in json_refs

    # Dynamically inspect ALL tables in chat_history.db
    def_db = isolated_home / "data" / "user" / "chat_history.db"
    with read_database(def_db) as conn:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        discovered_entry_cols: set[tuple[str, str]] = set()
        declared_entry_fks: set[tuple[str, str]] = set()
        discovered_msg_cols: set[tuple[str, str]] = set()
        for tbl in tables:
            for fk in conn.execute(f'PRAGMA foreign_key_list("{tbl}")').fetchall():
                if fk[2] == "notebook_entries" and fk[4] == "id":
                    declared_entry_fks.add((tbl, fk[3]))
            for col in conn.execute(f'PRAGMA table_info("{tbl}")').fetchall():
                cname = str(col[1])
                if "entry_id" in cname:
                    discovered_entry_cols.add((tbl, cname))
                if "message_id" in cname or "msg_id" in cname:
                    discovered_msg_cols.add((tbl, cname))

        known_entry = (
            declared_entry_fks
            | expected_scalar_entry_refs
            | {expected_json_entry_ref}
            | {("memory_claims_index", "entry_id")}
        )
        unmapped_entry = discovered_entry_cols - known_entry
        assert not unmapped_entry, f"Unregistered *entry_id* columns: {unmapped_entry}"
        assert expected_msg_refs <= discovered_msg_cols

    # End-to-end remapping check across JSON array, undeclared scalar, message refs, and memory_claims_index
    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="Chem", subject_id="h_chem")
    now = 1_700_000_000.0
    with open_sqlite(def_db) as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at) VALUES ('s_d', 'd', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO messages (id, session_id, role, content, created_at) VALUES (1, 's_d', 'user', 'd', ?)",
            (now,),
        )
        conn.execute(
            """INSERT INTO notebook_entries
               (id, origin_type, origin_ref, turn_id, question_id, question, created_at, updated_at)
               VALUES (1, 'external_import', 'd_ref', 't0', 'q0', 'QD', ?, ?)""",
            (now, now),
        )

    with open_sqlite(ws_data / "user" / "chat_history.db") as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at, summary_up_to_msg_id) "
            "VALUES ('s_w', 'w', ?, ?, 1)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO messages (id, session_id, role, content, created_at) VALUES (1, 's_w', 'assistant', 'w', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO turns (id, session_id, status, created_at, updated_at, assistant_message_id) "
            "VALUES ('turn_w', 's_w', 'done', ?, ?, 1)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO practice_turn_reference_solutions (turn_id, session_id, assistant_message_id, created_at, updated_at) "
            "VALUES ('turn_w', 's_w', 1, ?, ?)",
            (now, now),
        )
        conn.execute(
            """INSERT INTO notebook_entries
               (id, origin_type, origin_ref, turn_id, question_id, question, created_at, updated_at)
               VALUES (1, 'external_import', 'w_ref', 't1', 'q1', 'QW', ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO practice_chapter_checkpoints
               (checkpoint_id, path_id, module_id, started_at, queued_entry_ids_json)
               VALUES ('chk_1', 'p1', 'm1', ?, '[1]')""",
            (now,),
        )
        conn.execute(
            """INSERT INTO practice_closed_book_retests
               (retest_id, entry_id, question, expected_answer, triggered_at, due_at)
               VALUES ('ret_1', 1, 'Q', 'A', ?, ?)""",
            (now, now + 60),
        )
        conn.execute(
            """INSERT INTO memory_claims_index
               (claim_id, workspace_id, user_id, layer, doc_key, entry_id, claim_kind, authority_tier,
                raw_text_hash, evaluated_at)
               VALUES ('cl_old', '*', 'local', 'L2', 'journal', '1', 'mastery_claim', 3, 'h1', ?)""",
            (now,),
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    with read_database(def_db) as conn:
        new_msg_id = conn.execute("SELECT id FROM messages WHERE session_id = 's_w'").fetchone()[0]
        assert new_msg_id != 1
        assert (
            conn.execute("SELECT summary_up_to_msg_id FROM sessions WHERE id = 's_w'").fetchone()[0]
            == new_msg_id
        )
        assert (
            conn.execute("SELECT assistant_message_id FROM turns WHERE id = 'turn_w'").fetchone()[0]
            == new_msg_id
        )
        assert (
            conn.execute(
                "SELECT assistant_message_id FROM practice_turn_reference_solutions WHERE turn_id = 'turn_w'"
            ).fetchone()[0]
            == new_msg_id
        )

        new_entry_id = conn.execute(
            "SELECT id FROM notebook_entries WHERE origin_ref = 'w_ref'"
        ).fetchone()[0]
        assert new_entry_id != 1
        assert json.loads(
            conn.execute(
                "SELECT queued_entry_ids_json FROM practice_chapter_checkpoints WHERE checkpoint_id = 'chk_1'"
            ).fetchone()[0]
        ) == [new_entry_id]
        assert (
            conn.execute(
                "SELECT entry_id FROM practice_closed_book_retests WHERE retest_id = 'ret_1'"
            ).fetchone()[0]
            == new_entry_id
        )
        # memory_claims_index.entry_id is TEXT, must remain '1'
        assert (
            conn.execute(
                "SELECT entry_id FROM memory_claims_index WHERE claim_id = 'cl_old'"
            ).fetchone()[0]
            == "1"
        )


def test_redteam_04_25_table_workspace_id_canonical_and_claim_cascade(isolated_home: Path) -> None:
    """#4: 25-table workspace_id canonical defaults ('' / '*' / 'default'), claim_id cascade & user_id kept."""
    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="Calc", subject_id="u_calc")
    def_db = isolated_home / "data" / "user" / "chat_history.db"
    now = 1_700_000_000.0
    uid = "u_second_learner"

    expected_empty = {
        "daily_activity_log",
        "daily_quest_state",
        "lecture_session_checkpoints",
        "practice_attempt_artifacts",
        "practice_feedback_events",
        "study_rhythm_prefs",
        "turn_submissions",
    }
    expected_star = {"memory_claims_index"}
    expected_default = {
        "chem_lab_sessions",
        "cognitive_bitemporal_edges",
        "cognitive_evidence_log",
        "cognitive_kcs",
        "cognitive_projection_outbox",
        "kc_aliases",
        "kc_graph_edges",
        "kc_objective_links",
        "learner_kc_state",
        "pdf_precise_anchors",
        "wiki_compile_outbox",
        "wiki_external_ingest_items",
        "wiki_lint_findings",
        "wiki_obsidian_mirror_state",
        "wiki_page_revisions",
        "wiki_pages",
        "workspace_preferences",
    }
    assert len(expected_empty) == 7
    assert len(expected_star) == 1
    assert len(expected_default) == 17

    with read_database(def_db) as conn:
        ws_tables: set[str] = set()
        for (tbl,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall():
            cols = {c[1] for c in conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()}
            if "workspace_id" in cols or "content_workspace_id" in cols:
                ws_tables.add(tbl)
        assert ws_tables == (expected_empty | expected_star | expected_default)

    old_claim_id = hashlib.sha256(
        json.dumps([uid, WS_A_ID, "L2", "profile", "mem_1"], ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    expected_new_claim_id = hashlib.sha256(
        json.dumps([uid, "*", "L2", "profile", "mem_1"], ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    with open_sqlite(ws_data / "user" / "chat_history.db") as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at) VALUES ('s_c', 'c', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO turn_submissions (client_submission_id, workspace_id, request_digest, session_id) "
            "VALUES ('sub_1', ?, 'dig1', 's_c')",
            (WS_A_ID,),
        )
        conn.execute(
            "INSERT INTO cognitive_kcs (kc_id, workspace_id, user_id, canonical_slug, display_name, origin_kind, created_at, updated_at) "
            "VALUES ('kc_p1', ?, ?, 'kc_p1', 'Chain Rule', 'practice', ?, ?)",
            (WS_A_ID, uid, now, now),
        )
        conn.execute(
            """INSERT INTO cognitive_evidence_log
               (event_id, workspace_id, user_id, kc_id, source_brain, event_kind, observed_at, recorded_at, sync_seq)
               VALUES ('ev_c1', ?, ?, 'kc_p1', 'practice', 'quiz_attempt', ?, ?, 1)""",
            (WS_A_ID, uid, now, now),
        )
        conn.execute(
            """INSERT INTO memory_claims_index
               (claim_id, workspace_id, user_id, layer, doc_key, entry_id, claim_kind, authority_tier,
                raw_text_hash, evaluated_at)
               VALUES (?, ?, ?, 'L2', 'profile', 'mem_1', 'mastery_claim', 4, 'h_raw', ?)""",
            (old_claim_id, WS_A_ID, uid, now),
        )
        conn.execute(
            """INSERT INTO cognitive_projection_outbox
               (user_id, workspace_id, target_store, target_id, event_id, payload_json, created_at)
               VALUES (?, ?, 'memory_audit', ?, 'ev_c1', '{}', ?)""",
            (uid, WS_A_ID, old_claim_id, now),
        )
        conn.execute(
            """INSERT INTO pdf_precise_anchors
               (anchor_id, user_id, content_workspace_id, reading_collection_id, material_id, page_1based, created_at, updated_at)
               VALUES ('anc_1', ?, ?, 'col_keep', 'mat_1', 3, ?, ?)""",
            (uid, WS_A_ID, now, now),
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    with read_database(def_db) as conn:
        assert (
            conn.execute(
                "SELECT workspace_id FROM turn_submissions WHERE client_submission_id = 'sub_1'"
            ).fetchone()[0]
            == ""
        )
        assert conn.execute(
            "SELECT workspace_id, user_id FROM cognitive_evidence_log WHERE event_id = 'ev_c1'"
        ).fetchone() == ("default", uid)
        assert conn.execute(
            "SELECT content_workspace_id, reading_collection_id, user_id FROM pdf_precise_anchors WHERE anchor_id = 'anc_1'"
        ).fetchone() == ("default", "col_keep", uid)
        claim_row = conn.execute(
            "SELECT claim_id, workspace_id, user_id FROM memory_claims_index WHERE entry_id = 'mem_1'"
        ).fetchone()
        assert claim_row == (expected_new_claim_id, "*", uid)
        outbox_row = conn.execute(
            "SELECT target_id, workspace_id, user_id FROM cognitive_projection_outbox WHERE event_id = 'ev_c1'"
        ).fetchone()
        assert outbox_row == (expected_new_claim_id, "default", uid)


def test_redteam_05_stem_atlas_skip_kc_collapse_and_practice_kc_preserved(
    isolated_home: Path,
) -> None:
    """#5: Skip stem_atlas_v1/v2 edges & legacy_kc_id aliases, collapse 0-ev mastery_path kc_*, keep practice/allowlisted KCs."""
    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="JMath", subject_id="j_math")
    def_db = isolated_home / "data" / "user" / "chat_history.db"
    now = 1_700_000_000.0

    with open_sqlite(def_db) as conn:
        conn.execute(
            "INSERT INTO cognitive_kcs (kc_id, workspace_id, user_id, canonical_slug, display_name, domain_tag, origin_kind, created_at, updated_at) "
            "VALUES ('j_math.u01.t01.s1', 'default', 'local', 'j_math.u01.t01.s1', '一次方程', 'stem_atlas:j_math', 'bootstrap', ?, ?)",
            (now, now),
        )

    with open_sqlite(ws_data / "user" / "chat_history.db") as conn:
        conn.executemany(
            "INSERT INTO cognitive_kcs (kc_id, workspace_id, user_id, canonical_slug, display_name, domain_tag, origin_kind, created_at, updated_at) "
            "VALUES (?, ?, 'local', ?, ?, ?, ?, ?, ?)",
            [
                (
                    "j_math.u01.t01.s1",
                    WS_A_ID,
                    "j_math.u01.t01.s1",
                    "一次方程",
                    "stem_atlas:j_math",
                    "bootstrap",
                    now,
                    now,
                ),
                (
                    "j_math.u01.t01.s2",
                    WS_A_ID,
                    "j_math.u01.t01.s2",
                    "二次方程",
                    "stem_atlas:j_math",
                    "bootstrap",
                    now,
                    now,
                ),
                (
                    "old.atlas.ev_ref",
                    WS_A_ID,
                    "old.atlas.ev_ref",
                    "Old Ref KC",
                    "stem_atlas:j_math",
                    "bootstrap",
                    now,
                    now,
                ),
                (
                    "kc_dup123456789",
                    WS_A_ID,
                    "kc_dup123456789",
                    "一次方程",
                    "",
                    "mastery_path",
                    now,
                    now,
                ),
                (
                    "kc_prac98765432",
                    WS_A_ID,
                    "kc_prac98765432",
                    "Custom Practice KC",
                    "",
                    "practice",
                    now,
                    now,
                ),
            ],
        )
        conn.executemany(
            "INSERT INTO kc_graph_edges (user_id, edge_id, workspace_id, src_kc_id, dst_kc_id, edge_type, source_path_id, created_at) "
            "VALUES ('local', ?, ?, ?, ?, 'prerequisite_of', ?, ?)",
            [
                (
                    "edge_v1",
                    WS_A_ID,
                    "j_math.u01.t01.s1",
                    "j_math.u01.t01.s2",
                    "stem_atlas_v1",
                    now,
                ),
                (
                    "edge_v2",
                    WS_A_ID,
                    "j_math.u01.t01.s2",
                    "j_math.u01.t01.s1",
                    "stem_atlas_v2",
                    now,
                ),
                (
                    "edge_collapsed",
                    WS_A_ID,
                    "kc_dup123456789",
                    "kc_prac98765432",
                    "stem_j_math_p1",
                    now,
                ),
                (
                    "edge_surviving",
                    WS_A_ID,
                    "old.atlas.ev_ref",
                    "kc_prac98765432",
                    "stem_j_math_p1",
                    now,
                ),
            ],
        )
        conn.execute(
            "INSERT INTO kc_aliases (user_id, alias_norm, workspace_id, domain_tag, kc_id, alias_kind, created_at, updated_at) "
            "VALUES ('local', 'legacy_1', ?, 'stem_atlas:j_math', 'j_math.u01.t01.s1', 'legacy_kc_id', ?, ?)",
            (WS_A_ID, now, now),
        )
        conn.execute(
            "INSERT INTO kc_objective_links (user_id, workspace_id, path_id, objective_id, kc_id, created_at, updated_at) "
            "VALUES ('local', ?, 'stem_j_math_p1', 'obj_1', 'kc_dup123456789', ?, ?)",
            (WS_A_ID, now, now),
        )
        conn.execute(
            """INSERT INTO cognitive_evidence_log
               (event_id, workspace_id, user_id, kc_id, source_brain, event_kind, observed_at, recorded_at, sync_seq)
               VALUES ('ev_old_ref', ?, 'local', 'old.atlas.ev_ref', 'practice', 'quiz_attempt', ?, ?, 1)""",
            (WS_A_ID, now, now),
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    with read_database(def_db) as conn:
        kcs = {r[0] for r in conn.execute("SELECT kc_id FROM cognitive_kcs").fetchall()}
        assert "j_math.u01.t01.s1" in kcs
        assert "j_math.u01.t01.s2" not in kcs  # unreferenced bootstrap skipped
        assert "kc_dup123456789" not in kcs  # collapsed into j_math.u01.t01.s1
        assert "kc_prac98765432" in kcs  # practice KC preserved
        assert "old.atlas.ev_ref" in kcs  # referenced by evidence -> preserved

        edges = conn.execute(
            "SELECT edge_id, src_kc_id, dst_kc_id, source_path_id FROM kc_graph_edges"
        ).fetchall()
        edge_ids = {r[0] for r in edges}
        assert "edge_v1" not in edge_ids and "edge_v2" not in edge_ids
        assert "edge_collapsed" not in edge_ids
        assert ("edge_surviving", "old.atlas.ev_ref", "kc_prac98765432", "stem_j_math_p1") in edges

        assert not conn.execute(
            "SELECT 1 FROM kc_aliases WHERE alias_kind = 'legacy_kc_id'"
        ).fetchall()
        assert (
            conn.execute(
                "SELECT kc_id FROM kc_objective_links WHERE objective_id = 'obj_1'"
            ).fetchone()[0]
            == "j_math.u01.t01.s1"
        )


def test_redteam_06_sync_seq_reindexing_and_tombstone_max_merge(isolated_home: Path) -> None:
    """#6: Re-index colliding sync_seq on cognitive_evidence_log & 80th table sync_card_tombstones (MAX deleted_at)."""
    ws_a_data = _register_ws(isolated_home, WS_A_ID, display_name="Phys", subject_id="j_phys")
    ws_b_data = _register_ws(isolated_home, WS_B_ID, display_name="Calc", subject_id="u_calc")
    def_db = isolated_home / "data" / "user" / "chat_history.db"
    now = 1_700_000_000.0

    with open_sqlite(def_db) as conn:
        conn.execute(
            "INSERT INTO cognitive_kcs (kc_id, workspace_id, user_id, canonical_slug, display_name, origin_kind, created_at, updated_at) "
            "VALUES ('kc_s', 'default', 'local', 'kc_s', 'Force', 'practice', ?, ?)",
            (now, now),
        )
        conn.executemany(
            """INSERT INTO cognitive_evidence_log
               (event_id, workspace_id, user_id, kc_id, source_brain, event_kind, observed_at, recorded_at, sync_seq)
               VALUES (?, 'default', 'local', 'kc_s', 'practice', 'quiz_attempt', ?, ?, ?)""",
            [("ev_d1", now + 10, now + 10, 1), ("ev_d2", now + 30, now + 30, 2)],
        )
        conn.executemany(
            "INSERT INTO sync_card_tombstones (sync_key, deleted_at, material_id, sync_seq) VALUES (?, ?, 'm1', ?)",
            [("k1", 100.0, 1), ("k2", 200.0, 2)],
        )

    with open_sqlite(ws_a_data / "user" / "chat_history.db") as conn:
        conn.execute(
            "INSERT INTO cognitive_kcs (kc_id, workspace_id, user_id, canonical_slug, display_name, origin_kind, created_at, updated_at) "
            "VALUES ('kc_s', ?, 'local', 'kc_s', 'Force', 'practice', ?, ?)",
            (WS_A_ID, now, now),
        )
        conn.executemany(
            """INSERT INTO cognitive_evidence_log
               (event_id, workspace_id, user_id, kc_id, source_brain, event_kind, observed_at, recorded_at, sync_seq)
               VALUES (?, ?, 'local', 'kc_s', 'practice', 'quiz_attempt', ?, ?, ?)""",
            [("ev_a1", WS_A_ID, now + 20, now + 20, 1), ("ev_a2", WS_A_ID, now + 40, now + 40, 2)],
        )
        conn.executemany(
            "INSERT INTO sync_card_tombstones (sync_key, deleted_at, material_id, sync_seq) VALUES (?, ?, 'm1', ?)",
            [("k1", 150.0, 1), ("k2", 50.0, 2), ("k3", 300.0, 3)],
        )

    # ws_b lacks sync_card_tombstones (41-table lazy DB case)
    with open_sqlite(ws_b_data / "user" / "chat_history.db") as conn:
        conn.execute("DROP TABLE IF EXISTS sync_card_tombstones")

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    with read_database(def_db) as conn:
        ev_seqs = conn.execute(
            "SELECT event_id, sync_seq FROM cognitive_evidence_log ORDER BY sync_seq ASC"
        ).fetchall()
        assert len(ev_seqs) == 4
        assert [r[1] for r in ev_seqs] == list(range(1, 5))

        tombstones = dict(
            conn.execute("SELECT sync_key, deleted_at FROM sync_card_tombstones").fetchall()
        )
        assert tombstones == {"k1": 150.0, "k2": 200.0, "k3": 300.0}
        tomb_seqs = [
            r[0]
            for r in conn.execute(
                "SELECT sync_seq FROM sync_card_tombstones ORDER BY sync_seq ASC"
            ).fetchall()
        ]
        assert len(tomb_seqs) == 3 and len(set(tomb_seqs)) == 3


def test_redteam_07_cognition_deterministic_replay_and_manual_bitemporal_edges(
    isolated_home: Path,
) -> None:
    """#7: learner_kc_state matches deterministic rebuild_kc_projections() & manual source_event_id IS NULL edges survive."""
    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="Chem", subject_id="h_chem")
    def_db = isolated_home / "data" / "user" / "chat_history.db"
    now = 1_700_000_000.0

    with open_sqlite(ws_data / "user" / "chat_history.db") as conn:
        conn.execute(
            "INSERT INTO cognitive_kcs (kc_id, workspace_id, user_id, canonical_slug, display_name, origin_kind, created_at, updated_at) "
            "VALUES ('kc_honest', ?, 'local', 'kc_honest', 'Equilibrium', 'practice', ?, ?)",
            (WS_A_ID, now, now),
        )
        conn.executemany(
            """INSERT INTO cognitive_evidence_log
               (event_id, workspace_id, user_id, kc_id, source_brain, event_kind, is_correct, observed_at, recorded_at, sync_seq)
               VALUES (?, ?, 'local', 'kc_honest', 'practice', 'quiz_attempt', ?, ?, ?, ?)""",
            [
                ("ev_h1", WS_A_ID, 1, now + 1, now + 1, 1),
                ("ev_h2", WS_A_ID, 0, now + 2, now + 2, 2),
                ("ev_h3", WS_A_ID, 1, now + 3, now + 3, 3),
            ],
        )
        # Deliberately corrupted learner_kc_state in source: migrator MUST NOT copy 0.999!
        conn.execute(
            "INSERT INTO learner_kc_state (workspace_id, user_id, kc_id, bkt_p_known, epistemic_tier, updated_at) "
            "VALUES (?, 'local', 'kc_honest', 0.999, 'mastered_fresh', ?)",
            (WS_A_ID, now),
        )
        # Manual bitemporal edge chain (source_event_id IS NULL)
        conn.execute(
            """INSERT INTO cognitive_bitemporal_edges
               (edge_id, workspace_id, user_id, kc_id, surface, epistemic_state, summary,
                source_event_id, valid_from, recorded_at, supersedes_edge_id, superseded_by_edge_id)
               VALUES ('m_edge_1', ?, 'local', 'kc_honest', 'practice', 'fragile', 'first note', NULL, ?, ?, NULL, NULL)""",
            (WS_A_ID, now, now),
        )
        conn.execute(
            """INSERT INTO cognitive_bitemporal_edges
               (edge_id, workspace_id, user_id, kc_id, surface, epistemic_state, summary,
                source_event_id, valid_from, recorded_at, supersedes_edge_id, superseded_by_edge_id)
               VALUES ('m_edge_2', ?, 'local', 'kc_honest', 'practice', 'provisional', 'second note', NULL, ?, ?, 'm_edge_1', NULL)""",
            (WS_A_ID, now + 5, now + 5),
        )
        conn.execute(
            "UPDATE cognitive_bitemporal_edges SET superseded_by_edge_id = 'm_edge_2' WHERE edge_id = 'm_edge_1'"
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    # Compute ground truth in a fresh in-memory DB using rebuild_kc_projections()
    with closing(connect_sqlite(":memory:")) as ref_conn:
        ensure_cognition_schema(ref_conn)
        ref_conn.execute(
            "INSERT INTO cognitive_kcs (kc_id, workspace_id, user_id, canonical_slug, display_name, origin_kind, created_at, updated_at) "
            "VALUES ('kc_honest', 'default', 'local', 'kc_honest', 'Equilibrium', 'practice', ?, ?)",
            (now, now),
        )
        ref_conn.executemany(
            """INSERT INTO cognitive_evidence_log
               (event_id, workspace_id, user_id, kc_id, source_brain, event_kind, is_correct, observed_at, recorded_at, sync_seq)
               VALUES (?, 'default', 'local', 'kc_honest', 'practice', 'quiz_attempt', ?, ?, ?, ?)""",
            [
                ("ev_h1", 1, now + 1, now + 1, 1),
                ("ev_h2", 0, now + 2, now + 2, 2),
                ("ev_h3", 1, now + 3, now + 3, 3),
            ],
        )
        expected = rebuild_kc_projections(
            ref_conn, user_id="local", workspace_id="default", kc_id="kc_honest"
        )

    with read_database(def_db) as conn:
        actual = conn.execute(
            "SELECT bkt_p_known, verified_attempts, total_attempts, epistemic_tier "
            "FROM learner_kc_state WHERE workspace_id = 'default' AND user_id = 'local' AND kc_id = 'kc_honest'"
        ).fetchone()
        assert actual is not None
        assert actual[0] != pytest.approx(0.999)
        assert actual[0] == pytest.approx(expected["bkt_p_known"])
        assert actual[1] == expected["verified_attempts"]
        assert actual[2] == expected["total_attempts"]
        assert actual[3] == expected["epistemic_tier"]

        e1 = conn.execute(
            "SELECT workspace_id, superseded_by_edge_id FROM cognitive_bitemporal_edges WHERE edge_id = 'm_edge_1'"
        ).fetchone()
        e2 = conn.execute(
            "SELECT workspace_id, supersedes_edge_id FROM cognitive_bitemporal_edges WHERE edge_id = 'm_edge_2'"
        ).fetchone()
        assert e1 == ("default", "m_edge_2")
        assert e2 == ("default", "m_edge_1")


def test_redteam_08_mastery_sqlite_12_table_split_brain_merge(isolated_home: Path) -> None:
    """#8: mastery.sqlite3 merges duplicate paths by (ev_count, revision, updated_at), unions state_json, repoints all child tables & chat_history path_id."""
    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="HMath", subject_id="h_math")
    def_mastery = (
        isolated_home / "data" / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    )
    src_mastery = ws_data / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    def_chat = isolated_home / "data" / "user" / "chat_history.db"
    src_chat = ws_data / "user" / "chat_history.db"
    now = 1_700_000_000.0

    def _state(kps: list[dict[str, Any]], rev: int, mastery_levels: dict[str, float]) -> str:
        return json.dumps(
            {
                "book_id": "placeholder",
                "atlas_subject_id": "h_math",
                "version": rev,
                "mastery_levels": mastery_levels,
                "modules": [{"module_id": "m1", "title": "M1", "knowledge_points": kps}],
            },
            ensure_ascii=False,
        )

    with open_sqlite(def_mastery) as conn:
        conn.execute(
            "INSERT INTO mastery_paths (path_id, state_json, revision, created_at, updated_at) "
            "VALUES ('path_def', ?, 7, ?, ?)",
            (_state([{"id": "kp_1", "name": "KP1"}], 7, {"kp_1": 0.9}), now, now),
        )
        conn.execute(
            "INSERT INTO mastery_topic_meta (path_id, goal, description, emoji, map_seed, status, created_at, updated_at) "
            "VALUES ('path_def', '', 'def desc', '🧭', 1, 'active', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO mastery_path_sessions (path_id, session_id, created_at, last_seen_at) "
            "VALUES ('path_def', 'sess_def', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO mastery_events (path_id, revision, event_type, payload_json, created_at) "
            "VALUES ('path_def', 1, 'path.created', '{}', ?)",
            (now,),
        )

    with open_sqlite(def_chat) as conn:
        conn.execute(
            "INSERT INTO notebook_entries (id, origin_type, origin_ref, turn_id, question_id, question, mastery_path_id, created_at, updated_at) "
            "VALUES (1, 'external_import', 'ref_d', 't1', 'q1', 'Q', 'path_def', ?, ?)",
            (now, now),
        )

    with open_sqlite(src_mastery) as conn:
        conn.execute(
            "INSERT INTO mastery_paths (path_id, state_json, revision, created_at, updated_at) "
            "VALUES ('path_wsa', ?, 29, ?, ?)",
            (
                _state(
                    [{"id": "kp_1", "name": "KP1"}, {"id": "kp_2", "name": "KP2"}],
                    29,
                    {"kp_1": 0.2, "kp_2": 0.8},
                ),
                now,
                now + 10,
            ),
        )
        conn.execute(
            "INSERT INTO mastery_topic_meta (path_id, goal, description, emoji, map_seed, status, created_at, updated_at) "
            "VALUES ('path_wsa', 'Ace Math', '', '📐', 2, 'active', ?, ?)",
            (now, now + 10),
        )
        conn.execute(
            "INSERT INTO mastery_topic_sources (source_id, path_id, kind, label, created_at) "
            "VALUES ('src_1', 'path_wsa', 'book', 'Textbook', ?)",
            (now,),
        )
        conn.executemany(
            """INSERT INTO mastery_learning_evidence
               (path_id, ordinal, knowledge_point_id, timestamp, source, assessment_type, result, evidence_json)
               VALUES ('path_wsa', ?, 'kp_2', ?, 'mastery_path', 'quiz', 'correct', '{}')""",
            [(i, now + i) for i in range(1, 5)],
        )
        conn.execute(
            "INSERT INTO mastery_events (path_id, revision, event_type, payload_json, created_at) "
            "VALUES ('path_wsa', 1, 'path.created', '{}', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO mastery_path_leases (path_id, session_id, turn_id, acquired_at) "
            "VALUES ('path_wsa', 'sess_wsa', 'turn_lease_1', ?)",
            (now,),
        )

    with open_sqlite(src_chat) as conn:
        conn.execute(
            "INSERT INTO cognitive_kcs (kc_id, workspace_id, user_id, canonical_slug, display_name, origin_kind, created_at, updated_at) "
            "VALUES ('kc_m1', ?, 'local', 'kc_m1', 'KP2', 'practice', ?, ?)",
            (WS_A_ID, now, now),
        )
        conn.execute(
            """INSERT INTO cognitive_evidence_log
               (event_id, workspace_id, user_id, kc_id, source_brain, path_id, event_kind, observed_at, recorded_at, sync_seq)
               VALUES ('ev_m1', ?, 'local', 'kc_m1', 'mastery_path', 'path_wsa', 'quiz_attempt', ?, ?, 1)""",
            (WS_A_ID, now, now),
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    with read_database(def_mastery) as conn:
        paths = conn.execute("SELECT path_id, state_json, revision FROM mastery_paths").fetchall()
        assert len(paths) == 1
        winner_id, state_raw, rev = paths[0]
        assert winner_id == "path_wsa"
        assert rev >= 30
        state = json.loads(state_raw)
        kps = state["mastery_levels"]
        assert kps["kp_1"] == pytest.approx(0.9)
        assert kps["kp_2"] == pytest.approx(0.8)

        assert (
            conn.execute(
                "SELECT path_id FROM mastery_path_sessions WHERE session_id = 'sess_def'"
            ).fetchone()[0]
            == "path_wsa"
        )
        meta = conn.execute(
            "SELECT goal, description FROM mastery_topic_meta WHERE path_id = 'path_wsa'"
        ).fetchone()
        assert meta[0] == "Ace Math" and meta[1] == "def desc"
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM mastery_learning_evidence WHERE path_id = 'path_wsa'"
            ).fetchone()[0]
            == 4
        )
        assert (
            conn.execute(
                "SELECT path_id FROM mastery_topic_sources WHERE source_id = 'src_1'"
            ).fetchone()[0]
            == "path_wsa"
        )

    with read_database(def_chat) as conn:
        assert (
            conn.execute(
                "SELECT mastery_path_id FROM notebook_entries WHERE origin_ref = 'ref_d'"
            ).fetchone()[0]
            == "path_wsa"
        )
        assert (
            conn.execute(
                "SELECT path_id FROM cognitive_evidence_log WHERE event_id = 'ev_m1'"
            ).fetchone()[0]
            == "path_wsa"
        )


def test_redteam_09_vector_pool_slot_offset_and_ivf_cutoff_reset(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#9: vector_meta.sqlite3 merges slots cleanly AND clears ivf_toc + ivf_id/ivf_cutoff/ivf_centers + files so slot <= old_cutoff remains searchable."""
    from deeptutor.services.rag import vector_slab

    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="JMath", subject_id="j_math")
    def_vec_root = isolated_home / "data" / "user" / "doc_hub" / "vectors"
    src_vec_root = ws_data / "user" / "doc_hub" / "vectors"

    def_slab = VectorSlab(
        def_vec_root, embed_sig_hash="sig1", chunk_policy_hash="pol1", modality="text", dim=4
    )
    src_slab = VectorSlab(
        src_vec_root, embed_sig_hash="sig1", chunk_policy_hash="pol1", modality="text", dim=4
    )
    def_pool_dir = def_slab.directory

    def_vecs = np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]], dtype=np.float32)
    src_vecs = np.array([[0, 0, 0, 1], [0.707, 0.707, 0, 0]], dtype=np.float32)
    def_slab.append(
        kb_id="kb1",
        doc_id="doc_def",
        chunk_ids=["c1", "c2", "c3"],
        vectors=def_vecs,
        metadata=[{"locator": 1}, {"locator": 2}, {"locator": 3}],
    )
    src_slab.append(
        kb_id="kb1",
        doc_id="doc_wsa",
        chunk_ids=["c4", "c5"],
        vectors=src_vecs,
        metadata=[{"locator": 1}, {"locator": 2}],
    )
    def_slab.close()
    src_slab.close()

    # Plant stale IVF metadata & files in default pool with ivf_cutoff = 3
    fake_token = "deadbeef1234"
    (def_pool_dir / f"{fake_token}.centroids.f32").write_bytes(b"\x00" * 32)
    (def_pool_dir / f"{fake_token}.ivf_lists.i8s").write_bytes(b"\x00" * 32)
    with open_sqlite(def_slab.db) as conn:
        conn.execute("INSERT INTO ivf_toc (list_id, first_row, rows) VALUES (0, 0, 0)")
        conn.executemany(
            "INSERT OR REPLACE INTO properties (key, value) VALUES (?, ?)",
            [("ivf_id", fake_token), ("ivf_cutoff", "3"), ("ivf_centers", "1")],
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    with read_database(def_slab.db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM ivf_toc").fetchone()[0] == 0
        ivf_props = conn.execute(
            "SELECT key FROM properties WHERE key IN ('ivf_id', 'ivf_cutoff', 'ivf_centers')"
        ).fetchall()
        assert ivf_props == []
        slots = [r[0] for r in conn.execute("SELECT slot FROM chunks ORDER BY slot").fetchall()]
        assert slots == [1, 2, 3, 4, 5]
        first_rows = [
            (r[0], r[1])
            for r in conn.execute(
                "SELECT first_slot, first_row FROM extents ORDER BY first_slot"
            ).fetchall()
        ]
        assert first_rows == [(1, 0), (4, 0)]

    assert not (def_pool_dir / f"{fake_token}.centroids.f32").exists()
    assert not (def_pool_dir / f"{fake_token}.ivf_lists.i8s").exists()

    # Force IVF branch threshold low so we prove slots <= old_cutoff (1..3) & new slots (4..5) both match
    monkeypatch.setattr(vector_slab, "IVF_LIMIT", 1)
    ro_slab = VectorSlab(
        def_vec_root,
        embed_sig_hash="sig1",
        chunk_policy_hash="pol1",
        modality="text",
        dim=4,
        read_only=True,
    )
    hits_def = ro_slab.search([1.0, 0.0, 0.0, 0.0], kb_ids={"kb1"}, top_k=3)
    assert any(h.chunk_id == "c1" and h.doc_id == "doc_def" for h in hits_def)
    hits_src = ro_slab.search([0.0, 0.0, 0.0, 1.0], kb_ids={"kb1"}, top_k=3)
    assert any(h.chunk_id == "c4" and h.doc_id == "doc_wsa" for h in hits_src)


def test_redteam_10_backup_export_and_restore_preserves_workspaces_archive(
    isolated_home: Path, backup_loopback_ports: dict[int, int]
) -> None:
    """#10: backup export succeeds (no phantom ws_* rows), metadata['migration'] unused, restore --apply preserves user/workspaces_archive."""
    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="Phys", subject_id="j_phys")
    marker = ws_data / "user" / "workspace" / "notebook" / "keep.json"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text('{"from":"ws_a"}', encoding="utf-8")

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    cat_path = isolated_home / "data" / "user" / ".runtime" / "workspaces.sqlite3"
    with read_database(cat_path) as conn:
        ids = {r[0] for r in conn.execute("SELECT id FROM workspaces").fetchall()}
        assert WS_A_ID not in ids
        assert {SYS_WS_ID, GEN_WS_ID} <= ids
        meta = dict(conn.execute("SELECT key, value FROM metadata").fetchall())
        assert "migration" not in meta
        assert "unified_merge_history" in meta

    archive_root = isolated_home / "data" / "user" / "workspaces_archive"
    archived_dirs = [p for p in archive_root.iterdir() if p.is_dir()]
    assert len(archived_dirs) == 1
    assert (archived_dirs[0] / WS_A_ID).is_dir()

    # Export full backup
    assert (
        backup_engine.cmd_export(
            SimpleNamespace(
                home=str(isolated_home), snapshot=None, out=None, profile="full", no_secrets=True
            )
        )
        == 0
    )
    archive_zip = next((isolated_home / "backups").glob("*.zip"))

    # Mutate live workspace then restore --apply; archive must survive!
    note_file = isolated_home / "data" / "user" / "workspace" / "live_note.txt"
    note_file.write_text("before-backup-edit", encoding="utf-8")
    args = SimpleNamespace(
        home=str(isolated_home), zip=str(archive_zip), into=None, apply=True, force=True
    )
    # A live backend must block even a forced restore and leave the workspace untouched.
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as backend:
        backend.bind(("127.0.0.1", 0))
        backend.listen()
        offline = backup_loopback_ports[8001]
        backup_loopback_ports[8001] = backend.getsockname()[1]
        assert backup_engine.services_running(isolated_home) == [8001]
        assert backup_engine.cmd_restore(args) != 0
        assert note_file.read_text(encoding="utf-8") == "before-backup-edit"
        backup_loopback_ports[8001] = offline
    assert backup_engine.cmd_restore(args) == 0
    assert not note_file.exists()
    assert (archived_dirs[0] / WS_A_ID).is_dir()


def test_redteam_11_security_uri_aliases_idempotent_rollback_and_orphan_prune(
    isolated_home: Path,
) -> None:
    """#11: Path traversal rejected, <att_id>_<filename> 0 broken links, URI & file_preview aliases, 2/3-col versions, idempotent --apply, --rollback & --prune-orphan-outputs."""
    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="Math", subject_id="j_math")
    def_db = isolated_home / "data" / "user" / "chat_history.db"
    src_db = ws_data / "user" / "chat_history.db"
    pre_def_sha = _sha256(def_db)
    now = 1_700_000_000.0

    # Valid attachment <att_id>_<filename>
    att_file = (
        isolated_home
        / "data"
        / "user"
        / "workspaces"
        / WS_A_ID
        / "chat"
        / "attachments"
        / "sess_att"
        / "7a8afd40d060_page-65-snip.png"
    )
    att_file.parent.mkdir(parents=True, exist_ok=True)
    att_file.write_bytes(b"\x89PNG\r\n\x1a\n")

    gen_att_file = (
        isolated_home
        / "data"
        / "user"
        / "workspaces"
        / GEN_WS_ID
        / "chat"
        / "attachments"
        / "s"
        / "a_b.png"
    )
    gen_att_file.parent.mkdir(parents=True, exist_ok=True)
    gen_att_file.write_bytes(b"\x89PNG\r\n\x1a\n")

    # Published presentation item in workspace_presentations/<WS_A_ID>/
    pres_root = isolated_home / "data" / "user" / ".runtime" / "workspace_presentations" / WS_A_ID
    (pres_root / "blobs").mkdir(parents=True, exist_ok=True)
    (pres_root / "items").mkdir(parents=True, exist_ok=True)
    blob_bytes = b"presentation content"
    blob_sha = hashlib.sha256(blob_bytes).hexdigest()
    (pres_root / "blobs" / blob_sha).write_bytes(blob_bytes)
    wsi_id = "wsi_" + ("a" * 32)
    (pres_root / "items" / f"{wsi_id}.json").write_text(
        json.dumps(
            {
                "workspace_id": WS_A_ID,
                "workspace_item_id": wsi_id,
                "relative_path": "notes.md",
                "filename": "notes.md",
                "mime_type": "text/markdown",
                "size_bytes": len(blob_bytes),
                "sha256": blob_sha,
                "url": f"/files/workspace-items/{WS_A_ID}/{wsi_id}",
                "title": "Notes",
                "caption": "",
                "generated": False,
                "data_workspace_id": WS_A_ID,
            }
        ),
        encoding="utf-8",
    )

    # Seed orphan turn vs active turn under general workspace outputs/
    gen_outputs = isolated_home / "data" / "user" / "workspaces" / GEN_WS_ID / "outputs" / "chat"
    orphan_turn = gen_outputs / "orphan_sid_999" / "turn_orphan"
    orphan_turn.mkdir(parents=True, exist_ok=True)
    (orphan_turn / "junk.bin").write_bytes(b"x" * 2048)

    active_turn = gen_outputs / "active_sid_1" / "turn_ok"
    active_turn.mkdir(parents=True, exist_ok=True)
    (active_turn / "keep.txt").write_text("active", encoding="utf-8")

    with open_sqlite(src_db) as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at) VALUES ('active_sid_1', 'A', ?, ?)",
            (now, now),
        )
        msg_content = (
            f"![snip](/files/attachments/sess_att/7a8afd40d060/page-65-snip.png?dt_workspace={WS_A_ID}) "
            f"and [gen](/files/attachments/s/a/b.png?dt_workspace={GEN_WS_ID}) "
            f"and [item](/files/workspace-items/{WS_A_ID}/{wsi_id})"
        )
        conn.execute(
            "INSERT INTO messages (id, session_id, role, content, created_at) VALUES (1, 'active_sid_1', 'assistant', ?, ?)",
            (msg_content, now),
        )
        # 2-col vs 3-col lucern_store_versions check
        conn.execute(
            "INSERT OR REPLACE INTO lucern_store_versions (feature, version) VALUES ('personal_wiki', 1)"
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    # Verify builtin system + general preserved, URI rewritten, general workspace ID untouched, zero broken links
    with read_database(def_db) as conn:
        rewritten = conn.execute(
            "SELECT content FROM messages WHERE session_id = 'active_sid_1'"
        ).fetchone()[0]
        assert f"dt_workspace={WS_A_ID}" not in rewritten
        assert (
            "dt_workspace=&" in rewritten
            or "dt_workspace=)" in rewritten
            or "dt_workspace= " in rewritten
        )
        assert f"dt_workspace={GEN_WS_ID}" in rewritten
        assert f"/files/workspace-items/{GEN_WS_ID}/{wsi_id}" in rewritten

    moved_att = (
        isolated_home
        / "data"
        / "user"
        / "workspaces"
        / GEN_WS_ID
        / "chat"
        / "attachments"
        / "sess_att"
        / "7a8afd40d060_page-65-snip.png"
    )
    assert moved_att.is_file()

    # Alias file exists and resolves merged ws_id -> general_ws_id, including file_preview fallback
    alias_file = isolated_home / "data" / "user" / ".runtime" / "workspace_migration_aliases.json"
    assert alias_file.is_file()
    alias_data = json.loads(alias_file.read_text(encoding="utf-8"))
    assert alias_data["aliases"][WS_A_ID] == GEN_WS_ID

    from deeptutor.api.routers import file_preview
    from deeptutor.services.workspace.context import workspace_context

    with workspace_context(""):
        resolved_blob, resolved_name = file_preview._resolve_authorized_file(
            f"/files/workspace-items/{WS_A_ID}/{wsi_id}", {}
        )
        assert resolved_blob.is_file()
        assert resolved_name == "notes.md"

    # 3-col lucern_store_versions compatibility + newer-schema abort check
    with open_sqlite(def_db) as conn:
        ver_cols = {
            r[1] for r in conn.execute("PRAGMA table_info(lucern_store_versions)").fetchall()
        }
        if "updated_at" not in ver_cols:
            conn.execute("ALTER TABLE lucern_store_versions ADD COLUMN updated_at REAL")
        conn.execute(
            "INSERT OR REPLACE INTO lucern_store_versions (feature, version, updated_at) VALUES ('personal_wiki', 1, ?)",
            (now,),
        )

    # Idempotent second --apply
    assert _run_migrator("--home", str(isolated_home), "--apply") == 0
    with read_database(def_db) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM messages WHERE session_id = 'active_sid_1'"
            ).fetchone()[0]
            == 1
        )

    # Prune orphan outputs only when explicitly requested
    assert orphan_turn.is_dir() and active_turn.is_dir()
    assert _run_migrator("--home", str(isolated_home), "--apply", "--prune-orphan-outputs") == 0
    assert not orphan_turn.exists()
    assert active_turn.is_dir()

    # Rollback restores default DB & workspace catalog & moves WS_A back
    archive_ts = sorted(
        p.name
        for p in (isolated_home / "data" / "user" / "workspaces_archive").iterdir()
        if p.is_dir() and (p / "manifest.json").is_file()
    )[0]
    manifest = json.loads(
        (
            isolated_home / "data" / "user" / "workspaces_archive" / archive_ts / "manifest.json"
        ).read_text(encoding="utf-8")
    )
    pre_chat_entry = next(
        e for e in manifest["default_pre_merge"] if e["rel"] == "user/chat_history.db"
    )
    assert _run_migrator("--home", str(isolated_home), "--rollback", archive_ts) == 0
    assert _sha256(def_db) == pre_chat_entry["sha256"]
    assert pre_def_sha  # initial DB existed before migration
    with read_database(def_db) as conn:
        assert (
            conn.execute("SELECT COUNT(*) FROM sessions WHERE id = 'active_sid_1'").fetchone()[0]
            == 0
        )
    assert (isolated_home / "data" / "user" / "workspaces" / WS_A_ID).is_dir()

    # Path traversal rejection check: symlink inside workspace attachments escaping root must be rejected
    outside_secret = isolated_home / "outside_secret.txt"
    outside_secret.write_text("do-not-copy", encoding="utf-8")
    ws_b_data = _register_ws(isolated_home, WS_B_ID, display_name="SecTest", subject_id="h_bio")
    escape_link = (
        isolated_home
        / "data"
        / "user"
        / "workspaces"
        / WS_B_ID
        / "chat"
        / "attachments"
        / "sess_bad"
        / "att1_escape.txt"
    )
    escape_link.parent.mkdir(parents=True, exist_ok=True)
    symlink_created = False
    try:
        escape_link.symlink_to(outside_secret)
        symlink_created = True
    except OSError:
        pass

    if symlink_created:
        with pytest.raises(Exception):
            rc = _run_migrator("--home", str(isolated_home), "--apply")
            if rc != 0:
                raise RuntimeError(f"rejected traversal with rc={rc}")
        assert not (
            isolated_home
            / "data"
            / "user"
            / "workspaces"
            / GEN_WS_ID
            / "chat"
            / "attachments"
            / "sess_bad"
            / "att1_escape.txt"
        ).exists()
    else:
        # Even when OS disables symlinks, newer unsupported lucern_store_versions must abort safely
        with open_sqlite(ws_b_data / "user" / "chat_history.db") as conn:
            conn.execute(
                "INSERT OR REPLACE INTO lucern_store_versions (feature, version) VALUES ('personal_wiki', 999)"
            )
        with pytest.raises(Exception):
            rc = _run_migrator("--home", str(isolated_home), "--apply")
            if rc != 0:
                raise RuntimeError(f"aborted on newer schema rc={rc}")


def test_windows_ntfs_mmap_size_handle_release(tmp_path: Path) -> None:
    """Probe SQLite mmap_size / pool drain against Windows NTFS os.replace, backup, and unlink."""
    db_path = tmp_path / "mmap_probe.sqlite3"
    backup_path = tmp_path / "mmap_backup.sqlite3"
    replaced_path = tmp_path / "mmap_replaced.sqlite3"

    with open_sqlite(db_path) as conn:
        conn.execute("CREATE TABLE probe (id INTEGER PRIMARY KEY, body TEXT)")
        conn.executemany("INSERT INTO probe VALUES (?, ?)", [(i, f"row-{i}") for i in range(50)])
    with read_database(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM probe").fetchone()[0] == 50

    _drain_pool()
    with open_sqlite(db_path) as src, open_sqlite(backup_path, wal=False) as dst:
        src.backup(dst)
    _drain_pool()

    os.replace(db_path, replaced_path)
    for suffix in ("-wal", "-shm", "-journal"):
        db_path.with_name(db_path.name + suffix).unlink(missing_ok=True)
    replaced_path.unlink()
    backup_path.unlink()


def test_single_workspace_stop_and_fast_path(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ensure_subject_workspace defaults to General '' without creating ws_*; LUCERN_LEGACY_SUBJECT_WORKSPACES=1 restores legacy."""
    from deeptutor.services.workspace import get_content_workspace_service

    svc = get_content_workspace_service()
    assert svc.is_single_workspace_mode() is True

    binding = svc.ensure_subject_workspace("h_math", "高中数学")
    assert binding["workspace_id"] == ""
    assert binding["kind"] == "general"
    assert binding["subject_id"] == "h_math"
    assert svc.is_single_workspace_mode() is True
    ws_rows = [r for r in svc.list_workspaces() if r.get("kind") == "workspace"]
    assert ws_rows == []
    ws_dirs = {
        p.name for p in (isolated_home / "data" / "user" / "workspaces").iterdir() if p.is_dir()
    }
    assert ws_dirs <= {SYS_WS_ID, GEN_WS_ID, svc._builtin_id("system"), svc._builtin_id("general")}

    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    legacy = svc.ensure_subject_workspace("h_phys", "高中物理")
    assert legacy["workspace_id"].startswith("ws_")
    assert legacy["kind"] == "workspace"
    assert svc.is_single_workspace_mode() is False


def test_sqlite_preflight_path_key_exclusions_bbolt_and_class_a_fingerprint(
    isolated_home: Path,
) -> None:
    """Verify sqlite_preflight: 'path' key, backup/workspaces_archive/network-gateway exclusion, bbolt non-quarantine, and Class A fingerprint cache."""
    # 1. External workspace registered with "path" key
    ext_root = isolated_home / "external_proj"
    ext_db = ext_root / ".deeptutor" / "data" / "user" / "custom.sqlite3"
    ext_db.parent.mkdir(parents=True, exist_ok=True)
    with open_sqlite(ext_db) as conn:
        conn.execute("CREATE TABLE t (x INT)")

    cat_path = isolated_home / "data" / "user" / ".runtime" / "workspaces.sqlite3"
    with open_sqlite(cat_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (id, payload) VALUES (?, ?)",
            (
                "ws_ext1234567890abcdef1234567890",
                json.dumps(
                    {
                        "workspace_id": "ws_ext1234567890abcdef1234567890",
                        "owner_id": "local-admin",
                        "path": str(ext_root),
                        "display_name": "External",
                        "kind": "workspace",
                        "archived": False,
                    }
                ),
            ),
        )

    # 2. Non-SQLite Go bbolt v2 cache.db under network-gateway/runtime + backup/ & workspaces_archive/
    bbolt_db = (
        isolated_home / "data" / "user" / "settings" / "network-gateway" / "runtime" / "cache.db"
    )
    bbolt_db.parent.mkdir(parents=True, exist_ok=True)
    bbolt_header = b"\x00\x00\x00\x00\xed\xda\x0c\xed\x02\x00\x00\x00" + (b"\x00" * 4084)
    bbolt_db.write_bytes(bbolt_header)

    for excluded_dir in ("backup", "workspaces_archive"):
        d = isolated_home / "data" / "user" / excluded_dir / "snap"
        d.mkdir(parents=True, exist_ok=True)
        (d / "bad.sqlite3").write_bytes(b"not-a-sqlite-file")

    # 3. Class A FTS5 DB (fts_collection_documents >= 1 -> _requires_index_backup True)
    fts_db = isolated_home / "data" / "user" / "workspace" / "reading" / "doc_fts.sqlite3"
    with open_sqlite(fts_db) as conn:
        conn.execute("CREATE TABLE fts_collection_documents (doc_id TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO fts_collection_documents VALUES ('doc_1')")
        conn.execute(
            "CREATE TABLE lucern_store_versions (feature TEXT PRIMARY KEY, version INTEGER NOT NULL)"
        )
        conn.execute("INSERT INTO lucern_store_versions VALUES ('doc_fts', 1)")

    # Mark clean shutdown so Class A fingerprint cache activates
    from deeptutor.runtime.runtime_lock import mark_clean_shutdown

    mark_clean_shutdown(isolated_home)

    _drain_pool()
    dbs, ext_roots = sqlite_preflight._discover_databases(isolated_home)
    assert ext_db.resolve() in dbs
    assert (ext_root / ".deeptutor" / "data").resolve() in ext_roots
    assert bbolt_db.resolve() not in dbs

    summary = sqlite_preflight.run_sqlite_preflight(isolated_home)
    assert summary["incidents"] == []
    assert bbolt_db.is_file()  # never quarantined!
    assert not (isolated_home / "data" / ".quarantine").exists()

    fp_file = isolated_home / "data" / "user" / ".runtime" / "sqlite_preflight_fingerprints.json"
    assert fp_file.is_file()
    fp_data = json.loads(fp_file.read_text(encoding="utf-8"))
    assert str(fts_db.resolve()) in fp_data.get("entries", {})
    summary_2 = sqlite_preflight.run_sqlite_preflight(isolated_home)
    assert summary_2["incidents"] == []


def test_placement_sessions_and_assessment_attempts_survive_apply(isolated_home: Path) -> None:
    """Regression: practice_placement_sessions (with mastery winner path_id remap) & assessment_attempts.mastery_path_id survive --apply."""
    ws_data = _register_ws(isolated_home, WS_A_ID, display_name="HMath", subject_id="h_math")
    def_mastery = (
        isolated_home / "data" / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    )
    src_mastery = ws_data / "user" / "workspace" / "learning" / "mastery" / "mastery.sqlite3"
    def_chat = isolated_home / "data" / "user" / "chat_history.db"
    src_chat = ws_data / "user" / "chat_history.db"
    now = 1_700_000_000.0

    def _state(rev: int, kp_id: str, prob: float) -> str:
        return json.dumps(
            {
                "book_id": "placeholder",
                "atlas_subject_id": "h_math",
                "version": rev,
                "mastery_levels": {kp_id: prob},
                "modules": [
                    {
                        "module_id": "m1",
                        "title": "M1",
                        "knowledge_points": [{"id": kp_id, "name": kp_id}],
                    }
                ],
            },
            ensure_ascii=False,
        )

    with open_sqlite(def_mastery) as conn:
        conn.execute(
            "INSERT INTO mastery_paths (path_id, state_json, revision, created_at, updated_at) "
            "VALUES ('path_def', ?, 7, ?, ?)",
            (_state(7, "kp_1", 0.4), now, now),
        )

    with open_sqlite(src_mastery) as conn:
        conn.execute(
            "INSERT INTO mastery_paths (path_id, state_json, revision, created_at, updated_at) "
            "VALUES ('path_wsa', ?, 29, ?, ?)",
            (_state(29, "kp_1", 0.8), now, now + 10),
        )

    with open_sqlite(def_chat) as conn:
        conn.execute(
            "INSERT INTO practice_placement_sessions "
            "(token, path_id, items_json, submitted, cascaded_saved, created_at) "
            "VALUES ('tok_def', 'path_def', ?, 1, 2, ?)",
            (json.dumps([{"kp": "kp_1"}]), now),
        )
        conn.execute(
            "INSERT INTO assessment_attempts "
            "(attempt_id, notebook_entry_id, session_id, origin_type, origin_ref, turn_id, "
            "question_id, source, assessment_type, result, mastery_path_id, knowledge_point_id, occurred_at, assessment_json) "
            "VALUES ('att_def', NULL, NULL, 'conversation', 'ref_def', 't1', 'q1', "
            "'practice', 'quiz', 'correct', 'path_def', 'kp_1', ?, '{}')",
            (now,),
        )

    with open_sqlite(src_chat) as conn:
        conn.execute(
            "INSERT INTO practice_placement_sessions "
            "(token, path_id, items_json, submitted, cascaded_saved, created_at) "
            "VALUES ('tok_src_remap', 'path_def', ?, 0, 0, ?)",
            (json.dumps([{"kp": "kp_1"}]), now + 1),
        )
        conn.execute(
            "INSERT INTO practice_placement_sessions "
            "(token, path_id, items_json, submitted, cascaded_saved, created_at) "
            "VALUES ('tok_src_win', 'path_wsa', ?, 1, 1, ?)",
            (json.dumps([{"kp": "kp_2"}]), now + 2),
        )
        conn.execute(
            "INSERT INTO assessment_attempts "
            "(attempt_id, notebook_entry_id, session_id, origin_type, origin_ref, turn_id, "
            "question_id, source, assessment_type, result, mastery_path_id, knowledge_point_id, occurred_at, assessment_json) "
            "VALUES ('att_src_remap', NULL, NULL, 'conversation', 'ref_src_1', 't2', 'q2', "
            "'practice', 'quiz', 'wrong', 'path_def', 'kp_1', ?, '{}')",
            (now + 1,),
        )
        conn.execute(
            "INSERT INTO assessment_attempts "
            "(attempt_id, notebook_entry_id, session_id, origin_type, origin_ref, turn_id, "
            "question_id, source, assessment_type, result, mastery_path_id, knowledge_point_id, occurred_at, assessment_json) "
            "VALUES ('att_src_win', NULL, NULL, 'conversation', 'ref_src_2', 't3', 'q3', "
            "'practice', 'quiz', 'correct', 'path_wsa', 'kp_2', ?, '{}')",
            (now + 2,),
        )

    assert _run_migrator("--home", str(isolated_home), "--apply") == 0

    with read_database(def_chat) as conn:
        placements = {
            row[0]: (row[1], row[2], row[3], row[4])
            for row in conn.execute(
                "SELECT token, path_id, items_json, submitted, cascaded_saved "
                "FROM practice_placement_sessions"
            ).fetchall()
        }
        assert set(placements.keys()) == {"tok_def", "tok_src_remap", "tok_src_win"}
        assert placements["tok_def"] == ("path_wsa", json.dumps([{"kp": "kp_1"}]), 1, 2)
        assert placements["tok_src_remap"] == ("path_wsa", json.dumps([{"kp": "kp_1"}]), 0, 0)
        assert placements["tok_src_win"] == ("path_wsa", json.dumps([{"kp": "kp_2"}]), 1, 1)

        attempts = {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT attempt_id, mastery_path_id FROM assessment_attempts"
            ).fetchall()
        }
        assert attempts == {
            "att_def": "path_wsa",
            "att_src_remap": "path_wsa",
            "att_src_win": "path_wsa",
        }
