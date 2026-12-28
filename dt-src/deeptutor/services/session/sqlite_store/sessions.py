"""Session CRUD, submission reservation, deletion, search, and preferences."""

from __future__ import annotations

from collections.abc import Sequence
import json
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.services.session.protocol import (
    SUBMISSION_ASSISTANT_FIELD,
    SUBMISSION_PREVIOUS_TURN_FIELD,
    SUBMISSION_REPLAY_FIELD,
    SUBMISSION_USER_FIELD,
    ActiveTurnConflict,
)

from ..provider_response_state import redact_private_message_metadata
from ..search import bounded_search_excerpt, normalize_search_query
from ..workspace_preferences import upgrade_workspace_preferences
from .common import (
    _escape_like,
    _json_dumps,
    _json_loads,
    TurnRecord,
)


class SQLiteSessionsMixin:
    """Manage chat sessions, soft/hard deletion, search, summaries, and preferences."""

    def _create_session_sync(
        self,
        title: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            return self._insert_session(conn, title, session_id)

    def _insert_session(
        self, conn: sqlite3.Connection, title: str | None = None, session_id: str | None = None
    ) -> dict[str, Any]:
        now = time.time()
        resolved_id = session_id or f"unified_{int(now * 1000)}_{uuid.uuid4().hex[:8]}"
        resolved_title = (title or "New conversation").strip() or "New conversation"
        from deeptutor.services.workspace.context import get_workspace_scope

        scope = get_workspace_scope()
        preferences = {"workspace_id": scope.workspace_id} if scope is not None else {}
        conn.execute(
            """INSERT INTO sessions (
                id, title, created_at, updated_at,
                compressed_summary, summary_up_to_msg_id, preferences_json
            ) VALUES (?, ?, ?, ?, '', 0, ?)""",
            (resolved_id, resolved_title[:100], now, now, _json_dumps(preferences)),
        )
        return {
            "id": resolved_id,
            "session_id": resolved_id,
            "title": resolved_title[:100],
            "created_at": now,
            "updated_at": now,
            "compressed_summary": "",
            "summary_up_to_msg_id": 0,
            "preferences": preferences,
        }

    async def create_session(
        self,
        title: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        return await self._run(self._create_session_sync, title, session_id)

    def _reserve_submission_sync(
        self, submission_id: str, digest: str, session_id: str | None
    ) -> str:
        from deeptutor.services.workspace.context import get_workspace_scope

        scope = get_workspace_scope()
        workspace_id = scope.workspace_id if scope is not None else ""
        with self._connect() as conn:
            # #1793: bind a first submission and its conversation atomically,
            # before the transport can lose the SESSION acknowledgement.
            conn.execute("BEGIN IMMEDIATE")
            prior = conn.execute(
                "SELECT * FROM turn_submissions WHERE client_submission_id = ?", (submission_id,)
            ).fetchone()
            if prior is not None:
                if prior["superseded_by"]:
                    raise RuntimeError("This submission was superseded by an edited message.")
                if prior["request_digest"] != digest or prior["workspace_id"] != workspace_id:
                    raise RuntimeError(
                        "This submission ID belongs to a different request or workspace."
                    )
                if session_id and session_id != prior["session_id"]:
                    raise RuntimeError("This submission ID belongs to another conversation.")
                row = conn.execute(
                    "SELECT deleted_at FROM sessions WHERE id = ?", (prior["session_id"],)
                ).fetchone()
                if row is None or row["deleted_at"] is not None:
                    raise RuntimeError(
                        "Restore the original conversation before resending this message."
                    )
                return str(prior["session_id"])
            if session_id:
                row = conn.execute(
                    "SELECT * FROM sessions WHERE id = ? AND deleted_at IS NULL", (session_id,)
                ).fetchone()
                if row is None:
                    raise RuntimeError("Conversation not found in this workspace.")
                preferences = _json_loads(row["preferences_json"], {})
                if str(preferences.get("workspace_id") or "") != workspace_id:
                    raise RuntimeError("The conversation belongs to another workspace.")
            else:
                session_id = str(self._insert_session(conn)["id"])
            conn.execute(
                "INSERT INTO turn_submissions (client_submission_id, workspace_id, request_digest, session_id) VALUES (?, ?, ?, ?)",
                (submission_id, workspace_id, digest, session_id),
            )
            return session_id

    async def reserve_submission(
        self, submission_id: str, digest: str, session_id: str | None = None
    ) -> str:
        return await self._run(self._reserve_submission_sync, submission_id, digest, session_id)

    def _replace_submission_sync(
        self, original_id: str, replacement_id: str, digest: str, session_id: str | None
    ) -> dict[str, Any]:
        """Fence an unadmitted request and reserve its edit in one transaction.

        A transcript is deliberately not consulted to decide admission: a turn
        can already own execution before its user row is written.
        """
        from deeptutor.services.workspace.context import get_workspace_scope

        if original_id == replacement_id:
            raise RuntimeError("An edit requires a new submission ID.")
        scope = get_workspace_scope()
        workspace_id = scope.workspace_id if scope is not None else ""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute(
                "SELECT * FROM turn_submissions WHERE client_submission_id=?", (original_id,)
            ).fetchone()
            if old is not None:
                if old["workspace_id"] != workspace_id or (
                    session_id and old["session_id"] != session_id
                ):
                    raise RuntimeError(
                        "The submission belongs to another conversation or workspace."
                    )
                session_id = old["session_id"]
            if session_id:
                session = conn.execute(
                    "SELECT * FROM sessions WHERE id=?", (session_id,)
                ).fetchone()
                if session is None or session["deleted_at"] is not None:
                    raise RuntimeError(
                        "Restore the original conversation before editing this message."
                    )
                if (
                    str(_json_loads(session["preferences_json"], {}).get("workspace_id") or "")
                    != workspace_id
                ):
                    raise RuntimeError("The conversation belongs to another workspace.")
            else:
                session_id = str(self._insert_session(conn)["id"])
            if old is not None and old["turn_id"]:
                turn = conn.execute("SELECT * FROM turns WHERE id=?", (old["turn_id"],)).fetchone()
                user = conn.execute(
                    "SELECT id FROM messages WHERE session_id=? AND role='user' AND json_valid(metadata_json) AND json_extract(metadata_json, '$.client_submission_id')=? ORDER BY id LIMIT 1",
                    (session_id, original_id),
                ).fetchone()
                return {
                    "status": "admitted",
                    "session_id": session_id,
                    "turn": self._serialize_turn(turn),
                    "user_message_id": user["id"] if user else None,
                }
            replacement = conn.execute(
                "SELECT * FROM turn_submissions WHERE client_submission_id=?", (replacement_id,)
            ).fetchone()
            if old is not None and old["superseded_by"]:
                if old["superseded_by"] != replacement_id:
                    raise RuntimeError("This submission was already superseded by another edit.")
                if (
                    replacement is None
                    or replacement["request_digest"] != digest
                    or replacement["superseded_by"]
                ):
                    raise RuntimeError("This replacement ID belongs to a different request.")
            else:
                if replacement is not None:
                    raise RuntimeError("This replacement ID is already in use.")
                conn.execute(
                    "INSERT INTO turn_submissions (client_submission_id, workspace_id, request_digest, session_id) VALUES (?, ?, ?, ?)",
                    (replacement_id, workspace_id, digest, session_id),
                )
                if old is None:
                    # The original may still be in a delayed transport queue.
                    conn.execute(
                        "INSERT INTO turn_submissions (client_submission_id, workspace_id, request_digest, session_id, superseded_by) VALUES (?, ?, '', ?, ?)",
                        (original_id, workspace_id, session_id, replacement_id),
                    )
                else:
                    conn.execute(
                        "UPDATE turn_submissions SET superseded_by=? WHERE client_submission_id=?",
                        (replacement_id, original_id),
                    )
            return {"status": "reserved", "session_id": session_id, "submission_id": replacement_id}

    async def replace_submission(
        self, original_id: str, replacement_id: str, digest: str, session_id: str | None = None
    ) -> dict[str, Any]:
        return await self._run(
            self._replace_submission_sync, original_id, replacement_id, digest, session_id
        )

    def _submission_turn_sync(self, submission_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT t.* FROM turns t JOIN turn_submissions s ON s.turn_id=t.id WHERE s.client_submission_id=?",
                (submission_id,),
            ).fetchone()
        return self._serialize_turn(row) if row is not None else None

    async def submission_turn(self, submission_id: str) -> dict[str, Any] | None:
        return await self._run(self._submission_turn_sync, submission_id)

    async def ensure_notebook_session(self, session_id: str, title: str) -> bool:
        """Insert a placeholder session row so notebook-only sources can file
        entries against it (partner chat has no rows in this store otherwise).

        Returns ``True`` when a row was created, ``False`` when it existed.
        """
        return await self._run(self._ensure_notebook_session_sync, session_id, title)

    def _ensure_notebook_session_sync(self, session_id: str, title: str) -> bool:
        resolved_id = (session_id or "").strip()
        if not resolved_id:
            raise ValueError("ensure_notebook_session requires a session_id")
        now = time.time()
        with self._connect() as conn:
            exists = conn.execute("SELECT id FROM sessions WHERE id = ?", (resolved_id,)).fetchone()
            if exists is not None:
                return False
            conn.execute(
                """
                INSERT INTO sessions (id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (resolved_id, (title or "New conversation").strip()[:100], now, now),
            )
            conn.commit()
        return True

    def _get_session_sync(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    s.id,
                    s.title,
                    s.created_at,
                    s.updated_at,
                    s.compressed_summary,
                    s.summary_up_to_msg_id,
                    s.preferences_json,
                    s.deleted_at IS NOT NULL AS is_deleted,
                    COALESCE(
                        (
                            SELECT t.status
                            FROM turns t
                            WHERE t.session_id = s.id
                            ORDER BY t.updated_at DESC
                            LIMIT 1
                        ),
                        'idle'
                    ) AS status,
                    COALESCE(
                        (
                            SELECT t.id
                            FROM turns t
                            WHERE t.session_id = s.id
                              AND t.status IN ('queued', 'running', 'waiting_input')
                            ORDER BY t.updated_at DESC
                            LIMIT 1
                        ),
                        ''
                    ) AS active_turn_id,
                    COALESCE(
                        (
                            SELECT t.capability
                            FROM turns t
                            WHERE t.session_id = s.id
                            ORDER BY t.updated_at DESC
                            LIMIT 1
                        ),
                        ''
                    ) AS capability
                FROM sessions
                s
                WHERE s.id = ?
                """,
                (session_id,),
            ).fetchone()
        if not row:
            return None
        payload = dict(row)
        payload["is_deleted"] = bool(payload["is_deleted"])
        payload["session_id"] = payload["id"]
        payload["preferences"] = _json_loads(payload.pop("preferences_json", ""), {})
        return payload

    async def get_session(self, session_id: str) -> dict[str, Any] | None:
        return await self._run(self._get_session_sync, session_id)

    async def ensure_session(
        self,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if session_id:
            session = await self.get_session(session_id)
            if session is not None:
                return session
        return await self.create_session()

    def _update_session_title_sync(self, session_id: str, title: str, only_if_untitled: bool) -> bool:
        query = "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?"
        if only_if_untitled:
            # Test and write in the same statement across every SQLite connection.
            query += " AND deleted_at IS NULL AND TRIM(COALESCE(title, '')) IN ('', 'New conversation')"
        with self._connect() as conn:
            cur = conn.execute(query, ((title.strip() or "New conversation")[:100], time.time(), session_id))
            conn.commit()
        return cur.rowcount > 0

    async def update_session_title(
        self, session_id: str, title: str, *, only_if_untitled: bool = False,
    ) -> bool:
        return await self._run(self._update_session_title_sync, session_id, title, only_if_untitled)

    def _refresh_mastery_title_sync(self, session_id: str, previous: str, title: str) -> bool:
        # The admission journal already records automatic titles from older
        # desktop versions. Compare it and the current title in the same write
        # so a user rename, even a concurrent one, always wins.
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE sessions SET title = ?, updated_at = ?
                WHERE id = ? AND deleted_at IS NULL AND title = ?
                  AND title = (
                    SELECT json_extract(e.metadata_json, '$.title')
                    FROM turns t JOIN turn_events e ON e.turn_id = t.id
                    WHERE t.session_id = sessions.id AND t.capability = 'mastery_path'
                      AND e.type = 'session' AND e.source = 'turn_runtime'
                      AND json_valid(e.metadata_json)
                      AND json_type(e.metadata_json, '$.title') = 'text'
                    ORDER BY e.id DESC LIMIT 1
                  )
                """,
                (title, time.time(), session_id, previous),
            )
            conn.commit()
        return cur.rowcount > 0

    async def refresh_mastery_title(self, session_id: str, previous: str, title: str) -> bool:
        return await self._run(self._refresh_mastery_title_sync, session_id, previous, title)

    def _delete_session_sync(self, session_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            conn.commit()
        return cur.rowcount > 0

    async def delete_session(self, session_id: str) -> bool:
        """Permanently remove a conversation and its stored messages."""
        return await self._run(self._delete_session_sync, session_id)

    def _soft_delete_session_sync(self, session_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE sessions SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                (time.time(), session_id),
            )
            conn.commit()
        return cur.rowcount > 0

    async def soft_delete_session(self, session_id: str) -> bool:
        """Move a session to the recycle bin, where a restore can reach it."""
        return await self._run(self._soft_delete_session_sync, session_id)

    def _restore_session_sync(self, session_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE sessions SET deleted_at = NULL WHERE id = ? AND deleted_at IS NOT NULL",
                (session_id,),
            )
            conn.commit()
        return cur.rowcount > 0

    async def restore_session(self, session_id: str) -> bool:
        return await self._run(self._restore_session_sync, session_id)

    def _hard_delete_session_sync(self, session_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM sessions WHERE id = ? AND deleted_at IS NOT NULL",
                (session_id,),
            )
            conn.commit()
        return cur.rowcount > 0

    async def hard_delete_session(self, session_id: str) -> bool:
        """Delete a session that is already in the recycle bin, permanently."""
        return await self._run(self._hard_delete_session_sync, session_id)

    def _list_deleted_sessions_sync(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return self._list_session_summaries_sync("WHERE s.deleted_at IS NOT NULL", limit, offset)

    async def list_deleted_sessions(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return await self._run(self._list_deleted_sessions_sync, limit, offset)

    # Imported conversations live in the same tables as native chats (so the
    # chat loop can re-open and continue them) but carry an ``imported_`` id
    # prefix. That prefix is the discriminator — it travels with the primary
    # key, so we filter on it instead of adding a column + migration.
    # Materialize keys first: neither offsets nor sorting ever visit the
    # message payloads of skipped sessions. The same index serves cursor seeks.
    _SESSION_PAGE_SQL = """
        WITH page AS MATERIALIZED (
            SELECT s.id FROM sessions s
            {where}
            ORDER BY s.updated_at DESC, s.id
            LIMIT ? OFFSET ?
        )
        SELECT
            s.id,
            s.title,
            s.created_at,
            s.updated_at,
            s.preferences_json,
            {details}
            COALESCE(latest.status, 'idle') AS status,
            COALESCE(latest.id, '') AS latest_turn_id,
            COALESCE(
                (SELECT t.id FROM turns t WHERE t.session_id = s.id
                    AND t.status IN ('queued', 'running', 'waiting_input')
                 ORDER BY t.updated_at DESC LIMIT 1),
                ''
            ) AS active_turn_id,
            COALESCE(latest.capability, '') AS capability
        FROM page CROSS JOIN sessions s ON s.id = page.id
        -- Keep terminal status and identity inseparable. active_turn_id
        -- still names only unfinished work for clients that resume streams.
        LEFT JOIN turns latest ON latest.id = (
            SELECT t.id FROM turns t WHERE t.session_id = s.id
            ORDER BY t.updated_at DESC, t.id DESC LIMIT 1
        )
        ORDER BY s.updated_at DESC, s.id ASC
    """

    # Polling only needs identity, preferences and turn state. Do not count
    # a long conversation or return its text on each timer tick.
    _SESSION_STATUS_SQL = _SESSION_PAGE_SQL.format(where="{where}", details="")
    _SESSION_SUMMARY_SQL = _SESSION_PAGE_SQL.format(
        where="{where}",
        details="""
            s.compressed_summary,
            s.summary_up_to_msg_id,
            (SELECT COUNT(*) FROM messages m
             WHERE m.session_id = s.id AND m.role != 'system') AS message_count,
            COALESCE(
                (SELECT m2.content FROM messages m2
                 WHERE m2.session_id = s.id AND m2.role != 'system'
                   AND TRIM(COALESCE(m2.content, '')) != ''
                 ORDER BY m2.id DESC LIMIT 1),
                ''
            ) AS last_message,
        """,
    )

    # ``ESCAPE '\'`` makes the underscore in ``imported_`` literal rather than
    # the LIKE single-char wildcard.
    #
    # Reading conversations used to be filtered out here. They were hidden
    # because a flat "Recents" list mixed them in with ordinary chats and
    # clicking one dropped the reader into the generic chat surface without
    # their material — but
    # hiding them meant a learner had no way back to a reading conversation
    # except by reopening its collection. The sidebar now files them under
    # their collection and ``sessionRoute`` sends a click back to the reader,
    # so they belong in the list like everything else.
    #
    # Empty shells are hidden from every list surface after a ten-minute
    # grace. A row with no non-system message is a conversation whose first
    # turn never persisted anything; it would otherwise sit in the sidebar as
    # an untitled 「New conversation」 that the learner cannot tell apart from
    # a live draft. The grace keeps the moment between ``create_session`` and
    # the admission write invisible-free, and hiding (rather than deleting)
    # means a late message still revives the same conversation and no data is
    # destroyed by a clock.
    _WHERE_NATIVE = r"""
        WHERE s.id NOT LIKE 'imported\_%' ESCAPE '\'
          AND s.deleted_at IS NULL
          AND (
            s.created_at > CAST(strftime('%s','now') AS REAL) - 600
            OR EXISTS (
              SELECT 1 FROM messages m0
              WHERE m0.session_id = s.id AND m0.role != 'system'
            )
          )
    """
    _WHERE_IMPORTED = r"WHERE s.id LIKE 'imported\_%' ESCAPE '\' AND s.deleted_at IS NULL"

    def _list_session_summaries_sync(
        self, where_sql: str, limit: int, offset: int
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                self._SESSION_SUMMARY_SQL.format(where=where_sql),
                (limit, offset),
            ).fetchall()
        return [self._session_summary_payload(row) for row in rows]

    @staticmethod
    def _session_summary_payload(row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        payload["session_id"] = payload["id"]
        payload["preferences"] = _json_loads(payload.pop("preferences_json", ""), {})
        return payload

    def _get_session_summaries_sync(
        self,
        session_ids: list[str],
    ) -> list[dict[str, Any]]:
        ids = list(dict.fromkeys(str(item or "").strip() for item in session_ids))
        ids = [item for item in ids if item]
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        where = f"WHERE s.id IN ({placeholders})"
        with self._connect() as conn:
            rows = conn.execute(
                self._SESSION_SUMMARY_SQL.format(where=where),
                (*ids, len(ids), 0),
            ).fetchall()
        return [self._session_summary_payload(row) for row in rows]

    async def navigation_keys(
        self, workspace: str, after: tuple[float, str, str] | None, limit: int
    ) -> list[tuple[float, str]]:
        """Resume the global (-updated_at, workspace, id) order within one DB."""
        def read():
            select = "SELECT s.updated_at, s.id FROM sessions s " + self._WHERE_NATIVE
            sql = select
            args = []
            if after is not None:
                stamp, origin, sid = after
                if workspace == origin:
                    # Split the mixed-direction cursor into two index ranges.
                    # Comparing a row value with -updated_at scans the prefix.
                    sql += " AND s.updated_at = ? AND s.id > ? UNION ALL " + select
                    args.extend((stamp, sid))
                sql += " AND s.updated_at <= ?" if workspace > origin else " AND s.updated_at < ?"
                args.append(stamp)
            with self._connect() as conn:
                rows = conn.execute(
                    sql + " ORDER BY updated_at DESC, id LIMIT ?", (*args, limit)
                )
                return [(row[0], row[1]) for row in rows]

        return await self._run_read(read)

    async def visible_summaries(self, ids: list[str], *, polling: bool = False) -> list[dict]:
        """Re-apply native visibility on hydration, including concurrent soft deletes."""
        if not ids:
            return []
        if len(ids) > 200:
            raise ValueError("Too many session identifiers")
        where = self._WHERE_NATIVE + " AND s.id IN (" + ",".join("?" for _ in ids) + ")"
        if polling:
            where += " AND COALESCE(json_extract(s.preferences_json, '$.archived'), 0) = 0"

        def read():
            with self._connect() as conn:
                sql = self._SESSION_STATUS_SQL if polling else self._SESSION_SUMMARY_SQL
                rows = conn.execute(sql.format(where=where), (*ids, len(ids), 0))
                return [self._session_summary_payload(row) for row in rows]

        return await self._run_read(read)

    _WHERE_PICKER = _WHERE_NATIVE + """
        AND COALESCE(json_extract(s.preferences_json, '$.archived'), 0) = 0
    """
    _WHERE_WATCHING = _WHERE_PICKER + """
        AND (json_extract(s.preferences_json, '$.workspace_mode') = 'immersive_watching'
          OR json_extract(s.preferences_json, '$.capability') = 'immersive_watching')
    """

    async def watching_summaries(self) -> list[dict]:
        """Legacy navigation needs all watching rows, never unrelated chats."""
        return await self._run_read(
            self._list_session_summaries_sync, self._WHERE_WATCHING, -1, 0
        )

    async def source_session_page(
        self, *, limit: int, offset: int, search: str, watching: bool = False
    ) -> dict:
        """Filter picker rows before enriching the selected chats."""
        def read():
            where = self._WHERE_WATCHING if watching else self._WHERE_PICKER
            args = []
            if search.strip():
                where += """
                    AND (instr(lower(s.title), lower(?)) OR EXISTS (
                        SELECT 1 FROM messages m WHERE m.session_id = s.id
                        AND m.role IN ('user', 'assistant') AND instr(lower(m.content), lower(?))
                    ))
                """
                args = [search.strip()] * 2
            with self._connect() as conn:
                conn.execute("BEGIN")
                total = conn.execute("SELECT count(*) FROM sessions s " + where, args).fetchone()[0]
                rows = conn.execute(self._SESSION_SUMMARY_SQL.format(where=where), (*args, limit, offset))
                return {"total": total, "items": [self._session_summary_payload(row) for row in rows]}

        return await self._run_read(read)

    def _list_sessions_sync(
        self,
        limit: int = 50,
        offset: int = 0,
        workspace_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if workspace_id is None:
            return self._list_session_summaries_sync(self._WHERE_NATIVE, limit, offset)
        where = (
            self._WHERE_NATIVE
            + """
            AND COALESCE(json_extract(s.preferences_json, '$.workspace_id'), '') = ?
            AND COALESCE(json_extract(s.preferences_json, '$.archived'), 0) = 0
            AND COALESCE(json_extract(s.preferences_json, '$.parent_session_id'), '') = ''
        """
        )
        with self._connect() as conn:
            rows = conn.execute(
                self._SESSION_SUMMARY_SQL.format(where=where),
                (workspace_id, limit, offset),
            ).fetchall()
        return [self._session_summary_payload(row) for row in rows]

    def _list_imported_sessions_sync(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return self._list_session_summaries_sync(self._WHERE_IMPORTED, limit, offset)

    async def list_sessions(
        self,
        limit: int = 50,
        offset: int = 0,
        *,
        workspace_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return await self._run(self._list_sessions_sync, limit, offset, workspace_id)

    def _search_sessions_sync(
        self,
        query: str,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Search native session titles and visible message text literally."""
        normalized = normalize_search_query(query)
        if not normalized:
            return {"sessions": [], "total": 0}

        match_condition = r"""
            s.id NOT LIKE 'imported\_%' ESCAPE '\'
            AND s.deleted_at IS NULL
            AND (
                INSTR(LOWER(COALESCE(s.title, '')), LOWER(?)) > 0
                OR EXISTS (
                    SELECT 1 FROM messages candidate
                    WHERE candidate.session_id = s.id
                      AND candidate.role IN ('user', 'assistant')
                      AND INSTR(LOWER(COALESCE(candidate.content, '')), LOWER(?)) > 0
                )
            )
        """
        with self._connect() as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM sessions s WHERE {match_condition}",  # nosec B608
                    (normalized, normalized),
                ).fetchone()[0]
            )
            rows = conn.execute(
                f"""
                WITH matched_sessions AS (
                    SELECT s.*
                    FROM sessions s
                    WHERE {match_condition}
                    ORDER BY s.updated_at DESC, s.id ASC
                    LIMIT ? OFFSET ?
                ),
                best_messages AS (
                    SELECT m.session_id, m.id, m.role, m.created_at,
                           SUBSTR(
                               m.content,
                               MAX(1, INSTR(LOWER(m.content), LOWER(?)) - 160),
                               520
                           ) AS content
                    FROM messages m
                    JOIN matched_sessions s ON s.id = m.session_id
                    WHERE m.role IN ('user', 'assistant')
                      AND INSTR(LOWER(COALESCE(m.content, '')), LOWER(?)) > 0
                      AND m.id = (
                          SELECT newest.id FROM messages newest
                          WHERE newest.session_id = m.session_id
                            AND newest.role IN ('user', 'assistant')
                            AND INSTR(
                                LOWER(COALESCE(newest.content, '')), LOWER(?)
                            ) > 0
                          ORDER BY newest.created_at DESC, newest.id DESC
                          LIMIT 1
                      )
                )
                SELECT
                    s.id, s.title, s.created_at, s.updated_at,
                    s.compressed_summary, s.summary_up_to_msg_id,
                    s.preferences_json,
                    COUNT(CASE WHEN m.role != 'system' THEN 1 END) AS message_count,
                    COALESCE(
                        (SELECT t.status FROM turns t WHERE t.session_id = s.id
                         ORDER BY t.updated_at DESC LIMIT 1),
                        'idle'
                    ) AS status,
                    COALESCE(
                        (SELECT t.id FROM turns t WHERE t.session_id = s.id
                         AND t.status IN ('queued', 'running', 'waiting_input')
                         ORDER BY t.updated_at DESC LIMIT 1),
                        ''
                    ) AS active_turn_id,
                    COALESCE(
                        (SELECT t.capability FROM turns t WHERE t.session_id = s.id
                         ORDER BY t.updated_at DESC LIMIT 1),
                        ''
                    ) AS capability,
                    COALESCE(
                        (SELECT latest.content FROM messages latest
                         WHERE latest.session_id = s.id AND latest.role != 'system'
                           AND TRIM(COALESCE(latest.content, '')) != ''
                         ORDER BY latest.id DESC LIMIT 1),
                        ''
                    ) AS last_message,
                    bm.id AS match_message_id,
                    bm.role AS match_role,
                    bm.created_at AS match_created_at,
                    COALESCE(bm.content, s.title, '') AS match_content
                FROM matched_sessions s
                LEFT JOIN messages m ON m.session_id = s.id
                LEFT JOIN best_messages bm ON bm.session_id = s.id
                GROUP BY s.id
                ORDER BY s.updated_at DESC, s.id ASC
                """,  # nosec B608 - match_condition is a module-owned SQL literal
                (
                    normalized,
                    normalized,
                    max(1, min(int(limit), 100)),
                    max(0, int(offset)),
                    normalized,
                    normalized,
                    normalized,
                ),
            ).fetchall()

        sessions: list[dict[str, Any]] = []
        for row in rows:
            payload = self._session_summary_payload(row)
            content = str(payload.pop("match_content", "") or "")
            payload["match_excerpt"] = bounded_search_excerpt(content, normalized)
            sessions.append(payload)
        return {"sessions": sessions, "total": total}

    async def search_sessions(
        self,
        query: str,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Return a bounded page of native sessions matching a literal query."""
        return await self._run(self._search_sessions_sync, query, limit, offset)

    async def get_session_summaries(
        self,
        session_ids: list[str],
    ) -> list[dict[str, Any]]:
        return await self._run(self._get_session_summaries_sync, session_ids)

    async def list_imported_sessions(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return await self._run(self._list_imported_sessions_sync, limit, offset)

    def _update_summary_sync(self, session_id: str, summary: str, up_to_msg_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE sessions
                SET compressed_summary = ?, summary_up_to_msg_id = ?, updated_at = updated_at
                WHERE id = ?
                """,
                (summary, max(0, int(up_to_msg_id)), session_id),
            )
            conn.commit()
        return cur.rowcount > 0

    async def update_summary(self, session_id: str, summary: str, up_to_msg_id: int | str) -> bool:
        return await self._run(self._update_summary_sync, session_id, summary, int(up_to_msg_id))

    def _update_session_preferences_sync(
        self, session_id: str, preferences: dict[str, Any], touch: bool = True
    ) -> bool:
        with self._connect() as conn:
            # The merge below is read-modify-write. IMMEDIATE makes concurrent
            # preference writers (a turn, a detach, the backfill) serialize
            # instead of the last writer restoring a stale JSON document.
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute(
                "SELECT preferences_json FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if current is None:
                return False
            merged = {
                **_json_loads(current["preferences_json"], {}),
                **(preferences or {}),
            }
            merged = upgrade_workspace_preferences(merged)
            # ``touch=False`` records metadata (a link, a migration) without
            # making the conversation look recently used.
            cur = conn.execute(
                """
                UPDATE sessions
                SET preferences_json = ?, updated_at = COALESCE(?, updated_at)
                WHERE id = ?
                """,
                (_json_dumps(merged), time.time() if touch else None, session_id),
            )
            conn.commit()
        return cur.rowcount > 0

    def _update_session_preferences_if_unset_sync(
        self,
        session_id: str,
        preferences: dict[str, Any],
        unset: tuple[str, ...],
        touch: bool,
    ) -> bool:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute(
                "SELECT preferences_json FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if current is None:
                return False
            current_preferences = _json_loads(current["preferences_json"], {})
            if any(current_preferences.get(key) for key in unset):
                return False
            merged = upgrade_workspace_preferences({**current_preferences, **(preferences or {})})
            cur = conn.execute(
                """
                UPDATE sessions
                SET preferences_json = ?, updated_at = COALESCE(?, updated_at)
                WHERE id = ?
                """,
                (_json_dumps(merged), time.time() if touch else None, session_id),
            )
            conn.commit()
        return cur.rowcount > 0

    async def update_session_preferences(
        self, session_id: str, preferences: dict[str, Any], *, touch: bool = True
    ) -> bool:
        return await self._run(
            self._update_session_preferences_sync, session_id, preferences, touch
        )

    async def update_session_preferences_if_unset(
        self,
        session_id: str,
        preferences: dict[str, Any],
        *,
        unset: Sequence[str],
        touch: bool = True,
    ) -> bool:
        return await self._run(
            self._update_session_preferences_if_unset_sync,
            session_id,
            preferences,
            tuple(unset),
            touch,
        )

    async def get_session_with_messages(self, session_id: str) -> dict[str, Any] | None:
        session = await self.get_session(session_id)
        if session is None:
            return None
        session["messages"] = await self.get_messages(session_id)
        redact_private_message_metadata(session["messages"])
        session["active_turns"] = await self.list_active_turns(session_id)
        return session
