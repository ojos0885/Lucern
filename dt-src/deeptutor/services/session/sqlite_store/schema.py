"""Schema creation and idempotent SQLite migrations for SQLiteSessionStore."""

from __future__ import annotations

import sqlite3
import time

from ..workspace_preferences import upgrade_workspace_preferences
from .common import _json_dumps, _json_loads, _migration_lock


class SQLiteSchemaMixin:
    """Create tables/indexes and run idempotent schema migrations."""

    def _migrate_legacy_db(self, path_service) -> None:
        """Move the legacy ``data/chat_history.db`` into ``data/user/`` once."""
        from deeptutor.services.storage.store_registry import adopt_chat_database

        adopt_chat_database(path_service, self.db_path)

    def _initialize(self) -> None:
        with self._connect(pooled=False) as conn:
            if conn.execute("PRAGMA query_only").fetchone()[0]:
                for table, required in {
                    "sessions": {"id", "title"},
                    "messages": {"id", "session_id", "parent_message_id"},
                    "notebook_entries": {"id", "turn_id", "question_id"},
                }.items():
                    columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                    if not required <= columns:
                        raise sqlite3.DatabaseError(f"Incompatible read-only chat table: {table}")
                return
            self._resume_notebook_rebuild(conn)
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT 'New conversation',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    compressed_summary TEXT DEFAULT '',
                    summary_up_to_msg_id INTEGER DEFAULT 0,
                    preferences_json TEXT DEFAULT '{}',
                    subject_id TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL DEFAULT '',
                    capability TEXT DEFAULT '',
                    events_json TEXT DEFAULT '',
                    attachments_json TEXT DEFAULT '',
                    metadata_json TEXT DEFAULT '{}',
                    created_at REAL NOT NULL,
                    -- Edit-branching: NULL for the first message in a session;
                    -- otherwise the immediately preceding message on the path
                    -- this row continues. Siblings (same parent) are alternate
                    -- branches the user can switch between.
                    parent_message_id INTEGER
                );

                CREATE INDEX IF NOT EXISTS idx_messages_session_created
                    ON messages(session_id, created_at, id);
                -- ``idx_messages_parent`` is created after the
                -- parent_message_id migration runs (see below). Putting it
                -- in this script would fail on legacy DBs where the column
                -- gets added by ALTER TABLE further down.

                CREATE INDEX IF NOT EXISTS idx_sessions_updated_at
                    ON sessions(updated_at DESC);

                CREATE TABLE IF NOT EXISTS turns (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    capability TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'running',
                    error TEXT DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    finished_at REAL,
                    owner_id TEXT DEFAULT '',
                    fencing_token INTEGER NOT NULL DEFAULT 0,
                    state_version INTEGER NOT NULL DEFAULT 1,
                    failure_code TEXT DEFAULT '',
                    retryable INTEGER NOT NULL DEFAULT 0,
                    assistant_message_id INTEGER
                );

                CREATE INDEX IF NOT EXISTS idx_turns_session_updated
                    ON turns(session_id, updated_at DESC);

                CREATE INDEX IF NOT EXISTS idx_turns_session_status
                    ON turns(session_id, status, updated_at DESC);

                CREATE TABLE IF NOT EXISTS turn_submissions (
                    client_submission_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT '',
                    request_digest TEXT NOT NULL,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS turn_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
                    seq INTEGER NOT NULL,
                    type TEXT NOT NULL,
                    source TEXT DEFAULT '',
                    stage TEXT DEFAULT '',
                    content TEXT DEFAULT '',
                    metadata_json TEXT DEFAULT '',
                    timestamp REAL NOT NULL,
                    created_at REAL NOT NULL,
                    UNIQUE(turn_id, seq)
                );

                CREATE INDEX IF NOT EXISTS idx_turn_events_turn_seq
                    ON turn_events(turn_id, seq);

                CREATE TABLE IF NOT EXISTS notebook_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
                    origin_type TEXT NOT NULL DEFAULT 'conversation',
                    origin_ref TEXT NOT NULL,
                    turn_id TEXT NOT NULL DEFAULT '',
                    question_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    question_type TEXT DEFAULT '',
                    options_json TEXT DEFAULT '{}',
                    correct_answer TEXT DEFAULT '',
                    explanation TEXT DEFAULT '',
                    difficulty TEXT DEFAULT '',
                    user_answer TEXT DEFAULT '',
                    user_answer_images_json TEXT DEFAULT '[]',
                    source TEXT NOT NULL DEFAULT 'deep_question',
                    material_id TEXT NOT NULL DEFAULT '',
                    material_title TEXT NOT NULL DEFAULT '',
                    section_id TEXT NOT NULL DEFAULT '',
                    section_title TEXT NOT NULL DEFAULT '',
                    score_trend TEXT NOT NULL DEFAULT 'new',
                    assessment_type TEXT NOT NULL DEFAULT '',
                    result TEXT NOT NULL DEFAULT '',
                    mastery_path_id TEXT NOT NULL DEFAULT '',
                    knowledge_point_id TEXT NOT NULL DEFAULT '',
                    attempt_count INTEGER NOT NULL DEFAULT 1,
                    hints_used INTEGER NOT NULL DEFAULT 0,
                    confidence REAL,
                    response_time REAL,
                    quality REAL,
                    is_correct INTEGER DEFAULT 0,
                    resolved INTEGER DEFAULT 0,
                    bookmarked INTEGER DEFAULT 0,
                    followup_session_id TEXT DEFAULT '',
                    ai_judgment TEXT DEFAULT '',
                    suppress_fsrs INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(origin_type, origin_ref, turn_id, question_id)
                );

                CREATE INDEX IF NOT EXISTS idx_notebook_entries_session
                    ON notebook_entries(session_id, created_at DESC);

                CREATE INDEX IF NOT EXISTS idx_notebook_entries_bookmarked
                    ON notebook_entries(bookmarked, created_at DESC);

                CREATE TABLE IF NOT EXISTS assessment_attempts (
                    attempt_id TEXT PRIMARY KEY,
                    notebook_entry_id INTEGER,
                    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
                    origin_type TEXT NOT NULL DEFAULT 'conversation',
                    origin_ref TEXT NOT NULL,
                    turn_id TEXT NOT NULL DEFAULT '',
                    question_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    assessment_type TEXT NOT NULL,
                    result TEXT NOT NULL,
                    mastery_path_id TEXT NOT NULL DEFAULT '',
                    knowledge_point_id TEXT NOT NULL DEFAULT '',
                    occurred_at REAL NOT NULL,
                    assessment_json TEXT NOT NULL,
                    linked_applied INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_assessment_attempts_session_time
                    ON assessment_attempts(session_id, occurred_at DESC);

                CREATE INDEX IF NOT EXISTS idx_assessment_attempts_linkage
                    ON assessment_attempts(mastery_path_id, knowledge_point_id, occurred_at DESC);

                CREATE TABLE IF NOT EXISTS reading_quiz_pending (
                    material_id TEXT NOT NULL,
                    locator INTEGER NOT NULL,
                    question_id TEXT NOT NULL,
                    question_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (material_id, locator, question_id)
                );

                CREATE TABLE IF NOT EXISTS reading_quiz_rewards (
                    material_id TEXT NOT NULL,
                    locator INTEGER NOT NULL,
                    stars INTEGER NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (material_id, locator)
                );

                CREATE TABLE IF NOT EXISTS notebook_categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notebook_entry_categories (
                    entry_id INTEGER NOT NULL REFERENCES notebook_entries(id) ON DELETE CASCADE,
                    category_id INTEGER NOT NULL REFERENCES notebook_categories(id) ON DELETE CASCADE,
                    PRIMARY KEY (entry_id, category_id)
                );
                """
            )
            submission_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(turn_submissions)")
            }
            if "superseded_by" not in submission_columns:
                conn.execute("ALTER TABLE turn_submissions ADD COLUMN superseded_by TEXT")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()}
            if "preferences_json" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN preferences_json TEXT DEFAULT '{}'")
            if "deleted_at" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN deleted_at REAL DEFAULT NULL")
            if "subject_id" not in columns:
                conn.execute("ALTER TABLE sessions ADD COLUMN subject_id TEXT NOT NULL DEFAULT ''")
            self._migrate_workspace_preferences(conn)
            if "kind" in columns:
                try:
                    conn.execute("ALTER TABLE sessions DROP COLUMN kind")
                except sqlite3.OperationalError:
                    # Older SQLite builds may not support DROP COLUMN. The
                    # application no longer reads or writes this legacy field.
                    pass
            message_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(messages)").fetchall()
            }
            if "metadata_json" not in message_columns:
                conn.execute("ALTER TABLE messages ADD COLUMN metadata_json TEXT DEFAULT '{}'")
            conn.commit()
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("CREATE TABLE IF NOT EXISTS session_migrations (name TEXT PRIMARY KEY)")
            marker = "messages_parent_chain_v1"
            has_parent = any(r[1] == "parent_message_id" for r in conn.execute("PRAGMA table_info(messages)"))
            if not has_parent:
                conn.execute("ALTER TABLE messages ADD COLUMN parent_message_id INTEGER")
                conn.execute("INSERT OR IGNORE INTO session_migrations VALUES (?)", (marker + "_pending",))
            # Existing parent columns predate the marker. NULL roots on those
            # branches are intentional unless a migration explicitly marked pending.
            completed = conn.execute(
                "SELECT 1 FROM session_migrations WHERE name = ?", (marker,)
            ).fetchone()
            if not has_parent or (not completed and conn.execute(
                "SELECT 1 FROM session_migrations WHERE name = ?", (marker + "_pending",)
            ).fetchone()):
                conn.execute(
                    "UPDATE messages SET parent_message_id = ("
                    "SELECT max(prev.id) FROM messages prev "
                    "WHERE prev.session_id = messages.session_id AND prev.id < messages.id"
                    ") WHERE parent_message_id IS NULL"
                )
                conn.execute("DELETE FROM session_migrations WHERE name = ?", (marker + "_pending",))
            if not completed:
                conn.execute("INSERT INTO session_migrations(name) VALUES (?)", (marker,))
            conn.commit()
            # Always ensure the parent-lookup index exists — covers both
            # the legacy-migration case (just added the column) and the
            # fresh-DB case (created above without the index inline).
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_parent "
                "ON messages(session_id, parent_message_id)"
            )
            self._migrate_notebook_entries_add_turn_id(conn)
            self._migrate_notebook_entries_add_user_answer_images(conn)
            self._migrate_notebook_entries_add_ai_judgment(conn)
            self._migrate_notebook_entries_add_assessment_review(conn)
            self._migrate_notebook_entries_add_assessment_v2(conn)
            self._migrate_notebook_entry_origins(conn)
            self._migrate_notebook_entries_add_suppress_fsrs(conn)
            self._migrate_notebook_entries_add_review_taxonomy(conn)
            from deeptutor.services.practice.sync_identity import ensure_card_identity

            ensure_card_identity(conn)
            self._migrate_assessment_attempt_origins(conn)
            self._migrate_assessment_attempt_link_state(conn)
            self._migrate_turn_runtime_columns(conn)
            try:
                from deeptutor.services.practice.storage import initialize_practice

                initialize_practice(conn)
            except ModuleNotFoundError:
                pass
            self._ensure_composite_indexes(conn)
            conn.commit()

    @staticmethod
    def _ensure_composite_indexes(conn: sqlite3.Connection) -> None:
        """Create the 17 F1 composite indexes idempotently across fresh and upgraded DBs."""
        for ddl in (
            "CREATE INDEX IF NOT EXISTS idx_nb_mistakes_active ON notebook_entries(updated_at DESC) WHERE is_correct=0 AND suppress_fsrs=0",
            "CREATE INDEX IF NOT EXISTS idx_nb_subject_created ON notebook_entries(subject_id, created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_nb_kp_id ON notebook_entries(knowledge_point_id)",
            "CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session_id, id)",
            "CREATE INDEX IF NOT EXISTS idx_sessions_visible_page ON sessions(updated_at DESC, id) WHERE deleted_at IS NULL",
            "CREATE INDEX IF NOT EXISTS idx_nb_entry_cat_category ON notebook_entry_categories(category_id, entry_id)",
            "CREATE INDEX IF NOT EXISTS idx_sessions_subject_updated ON sessions(subject_id, updated_at DESC) WHERE deleted_at IS NULL",
        ):
            conn.execute(ddl)

        guarded_indexes = (
            (
                "cognitive_kcs",
                "CREATE INDEX IF NOT EXISTS idx_cognitive_kcs_domain ON cognitive_kcs(user_id, workspace_id, domain_tag, status)",
            ),
            (
                "cognitive_kcs",
                "CREATE INDEX IF NOT EXISTS idx_cognitive_kcs_origin ON cognitive_kcs(origin_kind, workspace_id)",
            ),
            (
                "kc_graph_edges",
                "CREATE INDEX IF NOT EXISTS idx_kc_edges_src ON kc_graph_edges(src_kc_id, edge_type)",
            ),
            (
                "kc_graph_edges",
                "CREATE INDEX IF NOT EXISTS idx_kc_edges_dst ON kc_graph_edges(dst_kc_id, edge_type)",
            ),
            (
                "kc_aliases",
                "CREATE INDEX IF NOT EXISTS idx_kc_aliases_kc ON kc_aliases(kc_id)",
            ),
            (
                "kc_objective_links",
                "CREATE INDEX IF NOT EXISTS idx_kc_obj_path ON kc_objective_links(path_id, objective_id)",
            ),
            (
                "kc_objective_links",
                "CREATE INDEX IF NOT EXISTS idx_kc_obj_kc ON kc_objective_links(kc_id)",
            ),
            (
                "cognitive_bitemporal_edges",
                "CREATE INDEX IF NOT EXISTS idx_cbt_scope_kc ON cognitive_bitemporal_edges(user_id, workspace_id, kc_id)",
            ),
            (
                "cognitive_bitemporal_edges",
                "CREATE INDEX IF NOT EXISTS idx_cbt_source_event ON cognitive_bitemporal_edges(user_id, workspace_id, source_event_id)",
            ),
            (
                "practice_feedback_events",
                "CREATE INDEX IF NOT EXISTS idx_feedback_entry ON practice_feedback_events(entry_id)",
            ),
            (
                "wiki_pages",
                "CREATE INDEX IF NOT EXISTS idx_wiki_pages_subject ON wiki_pages(user_id, workspace_id, subject_id, updated_at DESC)",
            ),
        )
        existing_tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        for table_name, ddl in guarded_indexes:
            if table_name not in existing_tables:
                continue
            try:
                conn.execute(ddl)
            except sqlite3.OperationalError:
                pass

    @staticmethod
    def _migrate_workspace_preferences(conn: sqlite3.Connection) -> int:
        """Upgrade workspace metadata and preserve legacy deleted chats as archives.

        Clearing deleted_at only after setting archived keeps old recoverable
        conversations out of the sidebar without discarding their contents.
        Logical timestamps stay unchanged.
        """

        migrated = 0
        rows = conn.execute("SELECT id, preferences_json, deleted_at FROM sessions").fetchall()
        for row in rows:
            current = _json_loads(row["preferences_json"], {})
            if not isinstance(current, dict):
                continue
            upgraded = upgrade_workspace_preferences(current)
            was_deleted = row["deleted_at"] is not None
            if was_deleted:
                upgraded = {**upgraded, "archived": True}
            if upgraded == current and not was_deleted:
                continue
            conn.execute(
                "UPDATE sessions SET preferences_json = ?, deleted_at = NULL WHERE id = ?",
                (_json_dumps(upgraded), row["id"]),
            )
            migrated += 1
        return migrated

    def _migrate_workspace_preferences_sync(self) -> int:
        """Run the idempotent data migration under the cross-process lock."""

        with _migration_lock(self.db_path), self._connect() as conn:
            migrated = self._migrate_workspace_preferences(conn)
            conn.commit()
        return migrated

    async def migrate_workspace_preferences(self) -> int:
        """Upgrade legacy Reading/Mastery session metadata for this user scope."""

        return await self._run(self._migrate_workspace_preferences_sync)

    @staticmethod
    def _migrate_turn_runtime_columns(conn: sqlite3.Connection) -> None:
        """Upgrade legacy turn rows to the v2 concurrency contract.

        A partial unique index is the durable last line of defence against two
        processes starting work for the same session.  Legacy databases may
        already contain duplicate running rows, so resolve those deterministically
        before creating the index.
        """
        columns = {row[1] for row in conn.execute("PRAGMA table_info(turns)").fetchall()}
        additions = {
            "owner_id": "TEXT DEFAULT ''",
            "fencing_token": "INTEGER NOT NULL DEFAULT 0",
            "state_version": "INTEGER NOT NULL DEFAULT 1",
            "failure_code": "TEXT DEFAULT ''",
            "retryable": "INTEGER NOT NULL DEFAULT 0",
        }
        for name, definition in additions.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE turns ADD COLUMN {name} {definition}")
        if "assistant_message_id" not in columns:
            conn.execute("ALTER TABLE turns ADD COLUMN assistant_message_id INTEGER")
            # v1.6.3 already persisted DONE with the assistant row id. Recover
            # those links once so old traces can be served from turn_events.
            conn.execute(
                """
                UPDATE turns
                SET assistant_message_id = (
                    SELECT m.id
                    FROM messages AS m, json_each(m.events_json) AS event
                    WHERE m.session_id = turns.session_id
                      AND m.role = 'assistant'
                      AND json_extract(event.value, '$.type') = 'done'
                      AND json_extract(event.value, '$.turn_id') = turns.id
                      AND json_extract(event.value, '$.metadata.assistant_message_id') IS NOT NULL
                    LIMIT 1
                )
                WHERE assistant_message_id IS NULL
                """
            )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_turns_assistant_message
            ON turns(assistant_message_id)
            WHERE assistant_message_id IS NOT NULL
            """
        )

        duplicate_rows = conn.execute(
            """
            SELECT id, session_id
            FROM turns
            WHERE status IN ('queued', 'running', 'waiting_input')
            ORDER BY session_id, updated_at DESC, id DESC
            """
        ).fetchall()
        seen_sessions: set[str] = set()
        now = time.time()
        for row in duplicate_rows:
            session_id = str(row["session_id"])
            if session_id not in seen_sessions:
                seen_sessions.add(session_id)
                continue
            conn.execute(
                """
                UPDATE turns
                SET status = 'failed', error = ?, failure_code = ?,
                    updated_at = ?, finished_at = ?, state_version = state_version + 1
                WHERE id = ?
                """,
                (
                    "Duplicate active turn resolved during migration",
                    "migration_duplicate_running",
                    now,
                    now,
                    row["id"],
                ),
            )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_turns_one_active_session
            ON turns(session_id)
            WHERE status IN ('queued', 'running', 'waiting_input')
            """
        )

    @staticmethod
    def _resume_notebook_rebuild(conn: sqlite3.Connection) -> None:
        """Reconcile pre-transaction builds without dropping a surviving unique copy."""
        if not conn.execute("PRAGMA table_info(notebook_entries_new)").fetchone():
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            old = {r[1] for r in conn.execute("PRAGMA table_info(notebook_entries)")}
            new = {r[1] for r in conn.execute("PRAGMA table_info(notebook_entries_new)")}
            if not new:
                return
            staged = conn.execute("SELECT 1 FROM notebook_entries_new LIMIT 1").fetchone()
            if not old or (staged and not conn.execute("SELECT 1 FROM notebook_entries LIMIT 1").fetchone()):
                # An intervening boot may have recreated an empty formal table
                # after the old migration committed DROP but before RENAME.
                if not {"id", "session_id", "question_id", "question", "turn_id"} <= new:
                    raise sqlite3.IntegrityError("Incomplete interrupted notebook schema")
                if old:
                    conn.execute("DROP TABLE notebook_entries")
                # Legacy RENAME moved our trigger onto the staging table but
                # left its UPDATE pointing to the missing final table. Rebuild
                # just that trigger inside this transaction, keeping card IDs.
                if conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='trigger' "
                    "AND name='notebook_sync_identity' AND tbl_name='notebook_entries_new'"
                ).fetchone():
                    conn.execute("DROP TRIGGER notebook_sync_identity")
                conn.execute("ALTER TABLE notebook_entries_new RENAME TO notebook_entries")
                from deeptutor.services.practice.sync_identity import ensure_card_identity

                ensure_card_identity(conn)
                if conn.execute("PRAGMA foreign_key_check").fetchone():
                    raise sqlite3.IntegrityError("Invalid interrupted notebook rebuild")
            else:
                if staged:
                    if "id" not in new or not new <= old:
                        raise sqlite3.IntegrityError("Ambiguous interrupted notebook schema")
                    cols = ", ".join('"' + c.replace('"', '""') + '"' for c in sorted(new))
                    if conn.execute(
                        f"SELECT {cols} FROM notebook_entries_new EXCEPT "
                        f"SELECT {cols} FROM notebook_entries LIMIT 1"
                    ).fetchone():
                        raise sqlite3.IntegrityError("Divergent interrupted notebook rows")
                conn.execute("DROP TABLE notebook_entries_new")
            conn.commit()
        finally:
            if conn.in_transaction:
                conn.rollback()

    @staticmethod
    def _migrate_notebook_entries_add_turn_id(conn: sqlite3.Connection) -> None:
        """Add ``turn_id`` to legacy notebook_entries and re-scope the UNIQUE
        constraint to ``(session_id, turn_id, question_id)``.

        The old unique constraint conflated quizzes generated in the same chat
        (issue #487): regenerating a quiz with the same positional
        ``question_id`` (e.g. ``q_1``) would collide with the previous quiz's
        notebook entries and the UI hydrated stale answers. Scoping by
        ``turn_id`` keeps each quiz isolated.
        """
        notebook_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        if not notebook_cols:
            return
        # SQLite stores table-level UNIQUE constraints as auto-indexes whose
        # names start with ``sqlite_autoindex_notebook_entries_``; the columns
        # they cover live in PRAGMA index_info. Detect whether any existing
        # auto-index still covers only (session_id, question_id) and, if so,
        # rebuild the table to swap in the new scope.
        needs_rebuild = False
        for idx_row in conn.execute("PRAGMA index_list(notebook_entries)").fetchall():
            idx_name = idx_row[1]
            if not idx_name.startswith("sqlite_autoindex_notebook_entries_"):
                continue
            cols = [r[2] for r in conn.execute(f"PRAGMA index_info({idx_name})").fetchall()]
            if cols == ["session_id", "question_id"]:
                needs_rebuild = True
                break
        if not needs_rebuild and "turn_id" in notebook_cols:
            return
        conn.commit()
        conn.execute("PRAGMA foreign_keys=OFF")
        try:
            if conn.execute("PRAGMA foreign_keys").fetchone()[0]:
                raise sqlite3.IntegrityError("Cannot isolate notebook migration")
            conn.execute("BEGIN IMMEDIATE")
            if "turn_id" not in notebook_cols:
                conn.execute("ALTER TABLE notebook_entries ADD COLUMN turn_id TEXT NOT NULL DEFAULT ''")
            if needs_rebuild:
                # executescript would commit before the first DDL statement.
                conn.execute("""
                CREATE TABLE notebook_entries_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    turn_id TEXT NOT NULL DEFAULT '',
                    question_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    question_type TEXT DEFAULT '',
                    options_json TEXT DEFAULT '{}',
                    correct_answer TEXT DEFAULT '',
                    explanation TEXT DEFAULT '',
                    difficulty TEXT DEFAULT '',
                    user_answer TEXT DEFAULT '',
                    is_correct INTEGER DEFAULT 0,
                    bookmarked INTEGER DEFAULT 0,
                    followup_session_id TEXT DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(session_id, turn_id, question_id)
                )
                """)
                conn.execute("""
                INSERT INTO notebook_entries_new (
                    id, session_id, turn_id, question_id, question, question_type,
                    options_json, correct_answer, explanation, difficulty,
                    user_answer, is_correct, bookmarked, followup_session_id,
                    created_at, updated_at
                )
                SELECT
                    id, session_id, COALESCE(turn_id, ''), question_id, question,
                    question_type, options_json, correct_answer, explanation,
                    difficulty, user_answer, is_correct, bookmarked,
                    followup_session_id, created_at, updated_at
                FROM notebook_entries
                """)
                if conn.execute(
                    "SELECT id FROM notebook_entries EXCEPT SELECT id FROM notebook_entries_new LIMIT 1"
                ).fetchone():
                    raise sqlite3.IntegrityError("Incomplete notebook migration")
                for column in ("user_answer_images_json", "ai_judgment"):
                    if column in notebook_cols:
                        conn.execute(f"ALTER TABLE notebook_entries_new ADD COLUMN {column} TEXT")
                        conn.execute(
                            f"UPDATE notebook_entries_new SET {column}=(SELECT {column} "
                            "FROM notebook_entries WHERE id=notebook_entries_new.id)"
                        )
                conn.execute("DROP TABLE notebook_entries")
                conn.execute("ALTER TABLE notebook_entries_new RENAME TO notebook_entries")
                conn.execute(
                    "CREATE INDEX idx_notebook_entries_session ON notebook_entries(session_id, created_at DESC)"
                )
                conn.execute(
                    "CREATE INDEX idx_notebook_entries_bookmarked ON notebook_entries(bookmarked, created_at DESC)"
                )
                if conn.execute("PRAGMA foreign_key_check").fetchone():
                    raise sqlite3.IntegrityError("Invalid notebook references after migration")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.execute("PRAGMA foreign_keys=ON")
            if not conn.execute("PRAGMA foreign_keys").fetchone()[0]:
                raise sqlite3.IntegrityError("Failed to restore notebook foreign keys")

    @staticmethod
    def _migrate_notebook_entries_add_user_answer_images(
        conn: sqlite3.Connection,
    ) -> None:
        """Back-fill ``user_answer_images_json`` on legacy DBs.

        The column stores a JSON array of ``{id, url, filename, mime_type}``
        records for image attachments uploaded as part of the learner's
        answer. The bytes themselves live in the AttachmentStore; we only
        keep references in the row so notebook_entries stays lean.
        """
        cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
        if not cols:
            return
        if "user_answer_images_json" not in cols:
            conn.execute(
                "ALTER TABLE notebook_entries ADD COLUMN user_answer_images_json TEXT DEFAULT '[]'"
            )

    @staticmethod
    def _migrate_notebook_entries_add_ai_judgment(
        conn: sqlite3.Connection,
    ) -> None:
        """Back-fill ``ai_judgment`` on legacy DBs.

        Stores the latest AI-judge text per entry as plain markdown. Empty
        string means the learner has not run the AI judge for this entry
        yet.
        """
        cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
        if not cols:
            return
        if "ai_judgment" not in cols:
            conn.execute("ALTER TABLE notebook_entries ADD COLUMN ai_judgment TEXT DEFAULT ''")

    @staticmethod
    def _migrate_notebook_entries_add_assessment_review(
        conn: sqlite3.Connection,
    ) -> None:
        """Add provenance and review-state columns without rewriting history."""
        cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
        if not cols:
            return
        additions = {
            "source": "TEXT NOT NULL DEFAULT 'deep_question'",
            "material_id": "TEXT NOT NULL DEFAULT ''",
            "material_title": "TEXT NOT NULL DEFAULT ''",
            "section_id": "TEXT NOT NULL DEFAULT ''",
            "section_title": "TEXT NOT NULL DEFAULT ''",
            "score_trend": "TEXT NOT NULL DEFAULT 'new'",
            "resolved": "INTEGER DEFAULT 0",
        }
        for name, definition in additions.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE notebook_entries ADD COLUMN {name} {definition}")
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_notebook_entries_review
            ON notebook_entries(source, material_id, resolved, created_at DESC)
            """
        )

    @staticmethod
    def _migrate_notebook_entries_add_assessment_v2(
        conn: sqlite3.Connection,
    ) -> None:
        """Add the cross-surface review columns without rewriting history."""
        cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
        if not cols:
            return
        additions = {
            "assessment_type": "TEXT NOT NULL DEFAULT ''",
            "result": "TEXT NOT NULL DEFAULT ''",
            "mastery_path_id": "TEXT NOT NULL DEFAULT ''",
            "knowledge_point_id": "TEXT NOT NULL DEFAULT ''",
            "attempt_count": "INTEGER NOT NULL DEFAULT 1",
            "hints_used": "INTEGER NOT NULL DEFAULT 0",
            "confidence": "REAL",
            "response_time": "REAL",
            "quality": "REAL",
        }
        for name, definition in additions.items():
            if name not in cols:
                conn.execute(f"ALTER TABLE notebook_entries ADD COLUMN {name} {definition}")
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_notebook_entries_linkage
            ON notebook_entries(mastery_path_id, knowledge_point_id)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reading_quiz_pending (
                material_id TEXT NOT NULL,
                locator INTEGER NOT NULL,
                question_id TEXT NOT NULL,
                question_json TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY (material_id, locator, question_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reading_quiz_rewards (
                material_id TEXT NOT NULL,
                locator INTEGER NOT NULL,
                stars INTEGER NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (material_id, locator)
            )
            """
        )

    @staticmethod
    def _migrate_notebook_entry_origins(conn: sqlite3.Connection) -> None:
        """Detach Question Notebook identity from conversation ownership.

        SQLite cannot relax a ``NOT NULL`` foreign key or replace a table-level
        unique constraint in place, so this migration rebuilds the table once.
        IDs are copied verbatim, which preserves categories, practice state,
        bookmarks, answer images and external references. Existing rows become
        conversation origins; future non-conversation rows may keep
        ``session_id`` NULL without manufacturing a chat.
        """
        info = {
            row[1]: row for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        if not info:
            return
        origin_unique = False
        for index in conn.execute("PRAGMA index_list(notebook_entries)").fetchall():
            if not index[2]:
                continue
            columns = [row[2] for row in conn.execute(f"PRAGMA index_info({index[1]})").fetchall()]
            if columns == ["origin_type", "origin_ref", "turn_id", "question_id"]:
                origin_unique = True
                break
        if (
            "origin_type" in info
            and "origin_ref" in info
            and not bool(info["session_id"][3])
            and origin_unique
        ):
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_notebook_entries_origin "
                "ON notebook_entries(origin_type, origin_ref, created_at DESC)"
            )
            return

        origin_type = (
            "CASE WHEN origin_type IN ('conversation','external_import','document_analysis') "
            "THEN origin_type WHEN session_id IS NOT NULL AND session_id != '' "
            "THEN 'conversation' ELSE 'external_import' END"
            if "origin_type" in info
            else "CASE WHEN session_id IS NOT NULL AND session_id != '' "
            "THEN 'conversation' ELSE 'external_import' END"
        )
        origin_ref = (
            "COALESCE(NULLIF(origin_ref, ''), NULLIF(session_id, ''), 'legacy:' || id)"
            if "origin_ref" in info
            else "COALESCE(NULLIF(session_id, ''), 'legacy:' || id)"
        )
        suppress_fsrs_expr = "COALESCE(suppress_fsrs, 0)" if "suppress_fsrs" in info else "0"

        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DROP TABLE IF EXISTS notebook_entries_new")
            conn.execute(
                """
                CREATE TABLE notebook_entries_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
                    origin_type TEXT NOT NULL DEFAULT 'conversation',
                    origin_ref TEXT NOT NULL,
                    turn_id TEXT NOT NULL DEFAULT '',
                    question_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    question_type TEXT DEFAULT '',
                    options_json TEXT DEFAULT '{}',
                    correct_answer TEXT DEFAULT '',
                    explanation TEXT DEFAULT '',
                    difficulty TEXT DEFAULT '',
                    user_answer TEXT DEFAULT '',
                    user_answer_images_json TEXT DEFAULT '[]',
                    source TEXT NOT NULL DEFAULT 'deep_question',
                    material_id TEXT NOT NULL DEFAULT '',
                    material_title TEXT NOT NULL DEFAULT '',
                    section_id TEXT NOT NULL DEFAULT '',
                    section_title TEXT NOT NULL DEFAULT '',
                    score_trend TEXT NOT NULL DEFAULT 'new',
                    assessment_type TEXT NOT NULL DEFAULT '',
                    result TEXT NOT NULL DEFAULT '',
                    mastery_path_id TEXT NOT NULL DEFAULT '',
                    knowledge_point_id TEXT NOT NULL DEFAULT '',
                    attempt_count INTEGER NOT NULL DEFAULT 1,
                    hints_used INTEGER NOT NULL DEFAULT 0,
                    confidence REAL,
                    response_time REAL,
                    quality REAL,
                    is_correct INTEGER DEFAULT 0,
                    resolved INTEGER DEFAULT 0,
                    bookmarked INTEGER DEFAULT 0,
                    followup_session_id TEXT DEFAULT '',
                    ai_judgment TEXT DEFAULT '',
                    suppress_fsrs INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(origin_type, origin_ref, turn_id, question_id)
                )
                """
            )
            conn.execute(
                f"""
                INSERT INTO notebook_entries_new (
                    id, session_id, origin_type, origin_ref, turn_id, question_id,
                    question, question_type, options_json, correct_answer,
                    explanation, difficulty, user_answer, user_answer_images_json,
                    source, material_id, material_title, section_id, section_title,
                    score_trend, assessment_type, result, mastery_path_id,
                    knowledge_point_id, attempt_count, hints_used, confidence,
                    response_time, quality, is_correct, resolved, bookmarked,
                    followup_session_id, ai_judgment, suppress_fsrs, created_at, updated_at
                )
                SELECT
                    id, CASE WHEN session_id IN (SELECT id FROM sessions)
                             THEN NULLIF(session_id, '') END, {origin_type}, {origin_ref},
                    COALESCE(turn_id, ''), question_id, question, question_type,
                    options_json, correct_answer, explanation, difficulty,
                    user_answer, user_answer_images_json, source, material_id,
                    material_title, section_id, section_title, score_trend,
                    assessment_type, result, mastery_path_id, knowledge_point_id,
                    attempt_count, hints_used, confidence, response_time, quality,
                    is_correct, resolved, bookmarked, followup_session_id,
                    ai_judgment, {suppress_fsrs_expr}, created_at, updated_at
                FROM notebook_entries
                """  # nosec B608 - expressions depend only on inspected schema columns
            )
            conn.execute("DROP TABLE notebook_entries")
            conn.execute("ALTER TABLE notebook_entries_new RENAME TO notebook_entries")
            conn.execute(
                "CREATE INDEX idx_notebook_entries_session "
                "ON notebook_entries(session_id, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX idx_notebook_entries_origin "
                "ON notebook_entries(origin_type, origin_ref, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX idx_notebook_entries_bookmarked "
                "ON notebook_entries(bookmarked, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX idx_notebook_entries_review "
                "ON notebook_entries(source, material_id, resolved, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX idx_notebook_entries_linkage "
                "ON notebook_entries(mastery_path_id, knowledge_point_id)"
            )
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise sqlite3.IntegrityError("Invalid references after table migration")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    @staticmethod
    def _migrate_notebook_entries_add_suppress_fsrs(conn: sqlite3.Connection) -> None:
        """Add ``suppress_fsrs`` flag so paper-origin notebook rows skip FSRS capture triggers."""
        cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
        if not cols:
            return
        if "suppress_fsrs" not in cols:
            conn.execute(
                "ALTER TABLE notebook_entries ADD COLUMN suppress_fsrs INTEGER NOT NULL DEFAULT 0"
            )

    @staticmethod
    def _migrate_notebook_entries_add_review_taxonomy(conn: sqlite3.Connection) -> None:
        """Add 4-level review taxonomy columns and covering indexes to ``notebook_entries``."""
        cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
        if not cols:
            return
        additions = (
            ("grade_band", "TEXT NOT NULL DEFAULT ''"),
            ("subject_id", "TEXT NOT NULL DEFAULT ''"),
            ("module_id", "TEXT NOT NULL DEFAULT ''"),
            ("taxonomy_source", "TEXT NOT NULL DEFAULT ''"),
            ("taxonomy_updated_at", "REAL NOT NULL DEFAULT 0"),
        )
        for col_name, col_def in additions:
            if col_name not in cols:
                conn.execute(f"ALTER TABLE notebook_entries ADD COLUMN {col_name} {col_def}")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_nb_taxonomy_scope "
            "ON notebook_entries(grade_band, subject_id, module_id, suppress_fsrs)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_nb_subject_kc "
            "ON notebook_entries(subject_id, knowledge_point_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_nb_tax_backfill "
            "ON notebook_entries(taxonomy_source, id)"
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS lucern_store_versions (
                feature TEXT PRIMARY KEY,
                version INTEGER NOT NULL
            )"""
        )
        ver_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(lucern_store_versions)").fetchall()
        }
        if {"feature", "version"}.issubset(ver_cols):
            if "updated_at" in ver_cols:
                conn.execute(
                    """INSERT INTO lucern_store_versions (feature, version, updated_at)
                       VALUES ('review_taxonomy', 1, ?)
                       ON CONFLICT(feature) DO UPDATE SET version = excluded.version, updated_at = excluded.updated_at""",
                    (time.time(),),
                )
            else:
                conn.execute(
                    """INSERT INTO lucern_store_versions (feature, version)
                       VALUES ('review_taxonomy', 1)
                       ON CONFLICT(feature) DO UPDATE SET version = excluded.version""",
                )

    @staticmethod
    def _migrate_assessment_attempt_origins(conn: sqlite3.Connection) -> None:
        """Give immutable attempts the same independent origin as their projection."""
        info = {
            row[1]: row for row in conn.execute("PRAGMA table_info(assessment_attempts)").fetchall()
        }
        if not info:
            return
        if "origin_type" in info and "origin_ref" in info and not bool(info["session_id"][3]):
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_assessment_attempts_origin_time "
                "ON assessment_attempts(origin_type, origin_ref, occurred_at DESC)"
            )
            return
        origin_type = (
            "CASE WHEN origin_type IN ('conversation','external_import','document_analysis') "
            "THEN origin_type WHEN session_id IS NOT NULL AND session_id != '' "
            "THEN 'conversation' ELSE 'external_import' END"
            if "origin_type" in info
            else "CASE WHEN session_id IS NOT NULL AND session_id != '' "
            "THEN 'conversation' ELSE 'external_import' END"
        )
        origin_ref = (
            "COALESCE(NULLIF(origin_ref, ''), NULLIF(session_id, ''), 'attempt:' || attempt_id)"
            if "origin_ref" in info
            else "COALESCE(NULLIF(session_id, ''), 'attempt:' || attempt_id)"
        )
        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DROP TABLE IF EXISTS assessment_attempts_new")
            conn.execute(
                """
                CREATE TABLE assessment_attempts_new (
                    attempt_id TEXT PRIMARY KEY,
                    notebook_entry_id INTEGER,
                    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
                    origin_type TEXT NOT NULL DEFAULT 'conversation',
                    origin_ref TEXT NOT NULL,
                    turn_id TEXT NOT NULL DEFAULT '',
                    question_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    assessment_type TEXT NOT NULL,
                    result TEXT NOT NULL,
                    mastery_path_id TEXT NOT NULL DEFAULT '',
                    knowledge_point_id TEXT NOT NULL DEFAULT '',
                    occurred_at REAL NOT NULL,
                    assessment_json TEXT NOT NULL,
                    linked_applied INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                f"""
                INSERT INTO assessment_attempts_new (
                    attempt_id, notebook_entry_id, session_id, origin_type,
                    origin_ref, turn_id, question_id, source, assessment_type,
                    result, mastery_path_id, knowledge_point_id, occurred_at,
                    assessment_json
                )
                SELECT
                    attempt_id, notebook_entry_id, NULLIF(session_id, ''),
                    {origin_type}, {origin_ref}, turn_id, question_id, source,
                    assessment_type, result, mastery_path_id,
                    knowledge_point_id, occurred_at, assessment_json
                FROM assessment_attempts
                """  # nosec B608 - expressions depend only on inspected schema columns
            )
            conn.execute("DROP TABLE assessment_attempts")
            conn.execute("ALTER TABLE assessment_attempts_new RENAME TO assessment_attempts")
            conn.execute(
                "CREATE INDEX idx_assessment_attempts_session_time "
                "ON assessment_attempts(session_id, occurred_at DESC)"
            )
            conn.execute(
                "CREATE INDEX idx_assessment_attempts_origin_time "
                "ON assessment_attempts(origin_type, origin_ref, occurred_at DESC)"
            )
            conn.execute(
                "CREATE INDEX idx_assessment_attempts_linkage "
                "ON assessment_attempts(mastery_path_id, knowledge_point_id, occurred_at DESC)"
            )
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise sqlite3.IntegrityError("Invalid references after table migration")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    @staticmethod
    def _migrate_assessment_attempt_link_state(conn: sqlite3.Connection) -> None:
        columns = {
            row[1] for row in conn.execute("PRAGMA table_info(assessment_attempts)").fetchall()
        }
        if "linked_applied" not in columns:
            conn.execute(
                "ALTER TABLE assessment_attempts ADD COLUMN linked_applied INTEGER NOT NULL DEFAULT 0"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_assessment_attempts_pending_link "
            "ON assessment_attempts(occurred_at) WHERE linked_applied = 0 "
            "AND mastery_path_id != '' AND knowledge_point_id != '' "
            "AND source != 'mastery_path' AND result NOT IN ('ungraded', 'voided')"
        )
