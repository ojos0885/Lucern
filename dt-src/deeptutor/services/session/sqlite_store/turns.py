"""Turn lifecycle, streaming turn events, and trace lookups for SQLiteSessionStore."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.services.session.admission import finish_admission_write
from deeptutor.services.session.protocol import (
    SUBMISSION_ASSISTANT_FIELD,
    SUBMISSION_PREVIOUS_TURN_FIELD,
    SUBMISSION_REPLAY_FIELD,
    SUBMISSION_USER_FIELD,
    ActiveTurnConflict,
)

from .common import (
    ACTIVE_TURN_STATUSES,
    ALL_TURN_STATUSES,
    TERMINAL_TURN_STATUSES,
    TurnRecord,
    _json_dumps,
    _json_loads,
)


class SQLiteTurnsMixin:
    """Manage session turns, event logs, and message-linked traces."""

    @staticmethod
    def _serialize_turn(row: sqlite3.Row) -> dict[str, Any]:
        return TurnRecord(
            id=row["id"],
            session_id=row["session_id"],
            capability=row["capability"] or "",
            status=row["status"] or "running",
            error=row["error"] or "",
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            finished_at=row["finished_at"],
            last_seq=row["last_seq"] if "last_seq" in row.keys() else 0,
            owner_id=row["owner_id"] if "owner_id" in row.keys() else "",
            fencing_token=(int(row["fencing_token"] or 0) if "fencing_token" in row.keys() else 0),
            state_version=(int(row["state_version"] or 1) if "state_version" in row.keys() else 1),
            failure_code=(row["failure_code"] or "" if "failure_code" in row.keys() else ""),
            retryable=(bool(row["retryable"]) if "retryable" in row.keys() else False),
            assistant_message_id=(
                row["assistant_message_id"] if "assistant_message_id" in row.keys() else None
            ),
        ).to_dict()

    def _begin_turn_sync(
        self,
        session_id: str,
        capability: str = "",
        turn_id: str | None = None,
        owner_id: str = "",
        fencing_token: int = 0,
        submission_id: str | None = None,
        retry_terminal: bool = True,
    ) -> dict[str, Any]:
        now = time.time()
        resolved_turn_id = turn_id or f"turn_{int(now * 1000)}_{uuid.uuid4().hex[:10]}"
        replay_fields: dict[str, Any] = {}
        try:
            with self._connect() as conn:
                # Serialize the active-turn check and insert across processes.
                conn.execute("BEGIN IMMEDIATE")
                session = conn.execute(
                    "SELECT id FROM sessions WHERE id = ?", (session_id,)
                ).fetchone()
                if session is None:
                    raise ValueError(f"Session not found: {session_id}")
                if submission_id:
                    reservation = conn.execute(
                        "SELECT * FROM turn_submissions WHERE client_submission_id=?",
                        (submission_id,),
                    ).fetchone()
                    if reservation is not None and reservation["superseded_by"]:
                        raise RuntimeError("This submission was superseded by an edited message.")
                    if reservation is not None and reservation["session_id"] != session_id:
                        raise RuntimeError("This submission belongs to another conversation.")
                    old = conn.execute(
                        "SELECT t.* FROM turns t JOIN turn_submissions s ON s.turn_id=t.id WHERE s.client_submission_id=? AND s.session_id=?",
                        (submission_id, session_id),
                    ).fetchone()
                    if old is not None:
                        if not retry_terminal or old["status"] not in {"failed", "cancelled"}:
                            return {**self._serialize_turn(old), SUBMISSION_REPLAY_FIELD: True}
                        user = conn.execute(
                            "SELECT id FROM messages WHERE session_id=? AND role='user' AND json_valid(metadata_json) AND json_extract(metadata_json, '$.client_submission_id')=? ORDER BY id LIMIT 1",
                            (session_id, submission_id),
                        ).fetchone()
                        if user is not None:
                            replay_fields = {
                                SUBMISSION_USER_FIELD: user["id"],
                                SUBMISSION_ASSISTANT_FIELD: old["assistant_message_id"],
                                SUBMISSION_PREVIOUS_TURN_FIELD: old["id"],
                            }
                active = conn.execute(
                    """
                    SELECT id
                    FROM turns
                    WHERE session_id = ?
                      AND status IN ('queued', 'running', 'waiting_input')
                    ORDER BY updated_at DESC
                    LIMIT 1
                    """,
                    (session_id,),
                ).fetchone()
                if active is not None:
                    raise ActiveTurnConflict(
                        f"Session already has an active turn: {active['id']}",
                        turn_id=str(active["id"]),
                    )
                conn.execute(
                    """
                    INSERT INTO turns (
                        id, session_id, capability, status, error,
                        created_at, updated_at, finished_at, owner_id,
                        fencing_token, state_version, failure_code, retryable
                    ) VALUES (?, ?, ?, 'running', '', ?, ?, NULL, ?, ?, 1, '', 0)
                    """,
                    (
                        resolved_turn_id,
                        session_id,
                        capability or "",
                        now,
                        now,
                        owner_id or "",
                        max(0, int(fencing_token)),
                    ),
                )
                if submission_id:
                    conn.execute(
                        "UPDATE turn_submissions SET turn_id=? WHERE client_submission_id=? AND session_id=?",
                        (resolved_turn_id, submission_id, session_id),
                    )
        except sqlite3.IntegrityError as exc:
            # The partial unique index wins races where another process inserts
            # after our read but before our insert.
            raise ActiveTurnConflict(f"Session already has an active turn: {session_id}") from exc
        return {
            **replay_fields,
            "id": resolved_turn_id,
            "turn_id": resolved_turn_id,
            "session_id": session_id,
            "capability": capability or "",
            "status": "running",
            "error": "",
            "created_at": now,
            "updated_at": now,
            "finished_at": None,
            "last_seq": 0,
            "owner_id": owner_id or "",
            "fencing_token": max(0, int(fencing_token)),
            "state_version": 1,
            "failure_code": "",
            "retryable": False,
        }

    async def begin_turn(
        self,
        session_id: str,
        capability: str = "",
        *,
        turn_id: str | None = None,
        owner_id: str = "",
        fencing_token: int = 0,
        submission_id: str | None = None,
        retry_terminal: bool = True,
    ) -> dict[str, Any]:
        write = self._run(
            self._begin_turn_sync,
            session_id,
            capability,
            turn_id,
            owner_id,
            fencing_token,
            submission_id,
            retry_terminal,
        )
        # The preparer can fence rollback by its preallocated turn id.
        if turn_id is not None:
            return await finish_admission_write(write)
        return await write

    async def create_turn(
        self, session_id: str, capability: str = "", *, submission_id: str | None = None,
        retry_terminal: bool = True,
    ) -> dict[str, Any]:
        return await self.begin_turn(session_id, capability, submission_id=submission_id,
                                     retry_terminal=retry_terminal)

    def _get_turn_sync(self, turn_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    t.*,
                    COALESCE((SELECT MAX(seq) FROM turn_events te WHERE te.turn_id = t.id), 0) AS last_seq
                FROM turns t
                WHERE t.id = ?
                """,
                (turn_id,),
            ).fetchone()
        if row is None:
            return None
        return self._serialize_turn(row)

    async def get_turn(self, turn_id: str) -> dict[str, Any] | None:
        return await self._run(self._get_turn_sync, turn_id)

    def _saved_reply_language(
        self, conn: sqlite3.Connection, session_id: str, turn_id: str | None
    ) -> str:
        # A resumed subscriber may start past SESSION. Do not reload the
        # entire event log or use the session's subsequently changed language.
        if turn_id:
            row = conn.execute(
                """SELECT metadata_json FROM turn_events WHERE turn_id=? AND type='session'
                   AND source='turn_runtime' ORDER BY seq LIMIT 1""",
                (turn_id,),
            ).fetchone()
            language = _json_loads(row[0], {}).get("_reply_language") if row else None
            if not language:
                snapshot = self._turn_request_snapshot(conn, session_id, turn_id)
                language = (snapshot or {}).get("language")
            if language:
                return str(language)
        row = conn.execute(
            "SELECT preferences_json FROM sessions WHERE id=?", (session_id,)
        ).fetchone()
        prefs = _json_loads(row[0], {}) if row else {}
        return str(prefs.get("reply_language_override") or prefs.get("language") or "en")

    def _get_turn_reply_language_sync(self, turn_id: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT session_id FROM turns WHERE id=?", (turn_id,)).fetchone()
            return self._saved_reply_language(conn, row[0], turn_id) if row else None

    async def get_turn_reply_language(self, turn_id: str) -> str | None:
        return await self._run(self._get_turn_reply_language_sync, turn_id)

    def _get_turn_performance_markers_sync(self, turn_id: str):
        from deeptutor.services.llm.turn_performance import video_performance_kind

        from .._turn_runtime_shared import _ANSWER_CONTENT_CALL_KINDS

        with self._connect() as conn:
            conn.execute("BEGIN")
            row = conn.execute(
                """SELECT metadata_json FROM turn_events WHERE turn_id=? AND type='session'
                   AND source='turn_runtime' ORDER BY seq LIMIT 1""", (turn_id,),
            ).fetchone()
            kind = video_performance_kind(_json_loads(row[0], {})) if row else None
            after_seq = 0
            if kind:
                # The video result is the answer following the last tool, not
                # the commentary leading up to a source read or an article save.
                after_seq = conn.execute(
                    """SELECT COALESCE(MAX(seq),0) FROM turn_events WHERE turn_id=?
                       AND type IN ('tool_call','tool_result')""", (turn_id,),
                ).fetchone()[0]
            kinds = tuple(_ANSWER_CONTENT_CALL_KINDS)
            marks = ",".join("?" for _ in kinds)
            row = conn.execute(
                f"""SELECT timestamp FROM turn_events WHERE turn_id=? AND seq>? AND type='content'
                    AND length(trim(content, char(32,9,10,13)))>0 AND
                    (COALESCE(json_extract(metadata_json,'$.call_id'),'')='' OR
                     json_extract(metadata_json,'$.call_kind') IN ({marks}))
                    ORDER BY seq LIMIT 1""", (turn_id, after_seq, *kinds),
            ).fetchone()
        return kind, row[0] if row else None

    async def get_turn_performance_markers(self, turn_id: str):
        return await self._run(self._get_turn_performance_markers_sync, turn_id)

    def _get_turn_request_snapshot_sync(
        self, session_id: str, turn_id: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            turn = conn.execute("SELECT session_id FROM turns WHERE id = ?", (turn_id,)).fetchone()
            if turn is None or turn["session_id"] != session_id:
                raise ValueError("Turn not found in this conversation")
            return self._turn_request_snapshot(conn, session_id, turn_id)

    @staticmethod
    def _turn_request_snapshot(
        conn: sqlite3.Connection, session_id: str, turn_id: str
    ) -> dict[str, Any] | None:
        rows = conn.execute(
            """SELECT metadata_json FROM messages
               WHERE session_id = ? AND role = 'user' AND json_valid(metadata_json)
                 AND json_extract(metadata_json, '$.turn_id') = ?
               ORDER BY id LIMIT 2""",
            (session_id, turn_id),
        ).fetchall()
        # Regenerated/legacy turns without their own saved user request must not
        # borrow a parent request or whichever page the session now displays.
        if len(rows) != 1:
            return None
        metadata = json.loads(rows[0]["metadata_json"])
        snapshot = metadata.get("request_snapshot", metadata.get("requestSnapshot"))
        return snapshot if isinstance(snapshot, dict) else None

    async def get_turn_request_snapshot(
        self, session_id: str, turn_id: str
    ) -> dict[str, Any] | None:
        return await self._run(self._get_turn_request_snapshot_sync, session_id, turn_id)

    def _has_legacy_notebook_turn_sync(self, session_id: str, turn_id: str) -> bool:
        with self._connect() as conn:
            entry = conn.execute(
                """SELECT 1 FROM notebook_entries WHERE session_id = ?
                   AND origin_type = 'conversation' AND turn_id = ? LIMIT 1""",
                (session_id, turn_id),
            ).fetchone()
            if entry is not None:
                return True
            message = conn.execute(
                """SELECT 1 FROM messages m WHERE m.session_id = ? AND (
                    json_extract(CASE WHEN json_valid(m.metadata_json)
                        THEN m.metadata_json ELSE '{}' END, '$.turn_id') = ?
                    OR EXISTS (SELECT 1 FROM json_each(CASE WHEN json_valid(m.events_json)
                        THEN m.events_json ELSE '[]' END) e
                        WHERE json_extract(CASE WHEN e.type = 'object'
                            THEN e.value ELSE '{}' END, '$.turn_id') = ?)
                   ) LIMIT 1""",
                (session_id, turn_id, turn_id),
            ).fetchone()
        return message is not None

    async def has_legacy_notebook_turn(self, session_id: str, turn_id: str) -> bool:
        return await self._run(self._has_legacy_notebook_turn_sync, session_id, turn_id)

    def _get_active_turn_sync(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    t.*,
                    COALESCE((SELECT MAX(seq) FROM turn_events te WHERE te.turn_id = t.id), 0) AS last_seq
                FROM turns t
                WHERE t.session_id = ?
                  AND t.status IN ('queued', 'running', 'waiting_input')
                ORDER BY t.updated_at DESC
                LIMIT 1
                """,
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        return self._serialize_turn(row)

    async def get_active_turn(self, session_id: str) -> dict[str, Any] | None:
        return await self._run(self._get_active_turn_sync, session_id)

    def _list_active_turns_sync(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    t.*,
                    COALESCE((SELECT MAX(seq) FROM turn_events te WHERE te.turn_id = t.id), 0) AS last_seq
                FROM turns t
                WHERE t.session_id = ?
                  AND t.status IN ('queued', 'running', 'waiting_input')
                ORDER BY t.updated_at DESC
                """,
                (session_id,),
            ).fetchall()
        return [self._serialize_turn(row) for row in rows]

    async def list_active_turns(self, session_id: str) -> list[dict[str, Any]]:
        return await self._run(self._list_active_turns_sync, session_id)

    def _list_orphaned_failed_turns_sync(self, session_id: str) -> list[dict[str, Any]]:
        from deeptutor.services.llm.turn_errors import failure_text

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT t.*, 0 AS last_seq,
                       (SELECT metadata_json FROM turn_events
                        WHERE turn_id = t.id AND type = 'error'
                        ORDER BY seq DESC LIMIT 1) AS failure_metadata
                FROM turns t
                WHERE t.session_id = ? AND t.status = 'failed'
                  AND t.assistant_message_id IS NULL
                ORDER BY t.created_at, t.id
                """,
                (session_id,),
            ).fetchall()
            result = []
            for row in rows:
                turn = self._serialize_turn(row)
                metadata = _json_loads(row["failure_metadata"], {})
                metadata.setdefault("error_code", turn["failure_code"])
                metadata.setdefault("retryable", turn["retryable"])
                language = self._saved_reply_language(conn, session_id, turn["id"])
                turn["error"] = failure_text(language, metadata)
                result.append(turn)
            return result

    async def list_orphaned_failed_turns(self, session_id: str) -> list[dict[str, Any]]:
        return await self._run(self._list_orphaned_failed_turns_sync, session_id)

    def _list_nonterminal_turns_sync(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    t.*,
                    COALESCE((SELECT MAX(seq) FROM turn_events te WHERE te.turn_id = t.id), 0)
                        AS last_seq
                FROM turns t
                WHERE t.status IN ('queued', 'running', 'waiting_input')
                ORDER BY t.updated_at ASC
                """
            ).fetchall()
        return [self._serialize_turn(row) for row in rows]

    async def list_nonterminal_turns(self) -> list[dict[str, Any]]:
        return await self._run(self._list_nonterminal_turns_sync)

    def _transition_turn_sync(
        self,
        turn_id: str,
        status: str,
        expected_status: str | None = None,
        fencing_token: int | None = None,
        error: str = "",
        failure_code: str = "",
        retryable: bool = False,
    ) -> bool:
        if status not in ALL_TURN_STATUSES:
            raise ValueError(f"Unsupported turn status: {status}")
        now = time.time()
        finished_at = now if status in TERMINAL_TURN_STATUSES else None
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute(
                "SELECT status, fencing_token FROM turns WHERE id = ?", (turn_id,)
            ).fetchone()
            if current is None:
                return False
            if expected_status is not None and current["status"] != expected_status:
                return False
            if fencing_token is not None and int(current["fencing_token"] or 0) != int(
                fencing_token
            ):
                return False
            if current["status"] in TERMINAL_TURN_STATUSES and current["status"] != status:
                return False
            cur = conn.execute(
                """
                UPDATE turns
                SET status = ?, error = ?, failure_code = ?, updated_at = ?,
                    finished_at = ?, state_version = state_version + 1, retryable = ?
                WHERE id = ?
                """,
                (
                    status,
                    error or "",
                    failure_code or "",
                    now,
                    finished_at,
                    int(bool(retryable)),
                    turn_id,
                ),
            )
        return cur.rowcount > 0

    async def transition_turn(
        self,
        turn_id: str,
        status: str,
        *,
        expected_status: str | None = None,
        fencing_token: int | None = None,
        error: str = "",
        failure_code: str = "",
        retryable: bool = False,
    ) -> bool:
        return await self._run(
            self._transition_turn_sync,
            turn_id,
            status,
            expected_status,
            fencing_token,
            error,
            failure_code,
            retryable,
        )

    async def update_turn_status(self, turn_id: str, status: str, error: str = "") -> bool:
        return await self.transition_turn(turn_id, status, error=error)

    @staticmethod
    def _event_matches_row(event: dict[str, Any], row: sqlite3.Row) -> bool:
        saved = _json_loads(row["metadata_json"], {})
        metadata = event.get("metadata") or {}
        if row["type"] == "session" and "_reply_language" not in metadata:
            saved.pop("_reply_language", None)
        return (
            str(event.get("type", "")) == (row["type"] or "")
            and str(event.get("source", "")) == (row["source"] or "")
            and str(event.get("stage", "")) == (row["stage"] or "")
            and str(event.get("content", "") or "") == (row["content"] or "")
            and metadata == saved
        )

    @staticmethod
    def _turn_event_row_to_payload(row: sqlite3.Row, *, session_id: str = "") -> dict[str, Any]:
        metadata = _json_loads(row["metadata_json"], {})
        if row["type"] == "session":
            metadata.pop("_reply_language", None)
        return {
            "type": row["type"],
            "source": row["source"] or "",
            "stage": row["stage"] or "",
            "content": row["content"] or "",
            "metadata": metadata,
            "session_id": session_id,
            "turn_id": row["turn_id"],
            "seq": row["seq"],
            "timestamp": row["timestamp"],
        }

    def _append_turn_events_sync(
        self,
        turn_id: str,
        events: list[dict[str, Any]],
        fencing_token: int | None = None,
    ) -> list[dict[str, Any]]:
        # Batch variant of _append_turn_event_sync: one transaction for the whole
        # post-stream flush instead of one fsync'd commit per event. On slow
        # storage (e.g. NAS spinning disks) per-event commits stretch a turn's
        # finalisation to minutes while the client spinner keeps running.
        now = time.time()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            turn = conn.execute(
                "SELECT id, session_id, fencing_token FROM turns WHERE id = ?", (turn_id,)
            ).fetchone()
            if turn is None:
                raise ValueError(f"Turn not found: {turn_id}")
            if fencing_token is not None and int(turn["fencing_token"] or 0) != int(fencing_token):
                raise RuntimeError(f"Turn lease lost: {turn_id}")
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS last_seq FROM turn_events WHERE turn_id = ?",
                (turn_id,),
            ).fetchone()
            next_seq = (int(row["last_seq"]) if row else 0) + 1
            payloads: list[dict[str, Any]] = []
            for event in events:
                provided_seq = int(event.get("seq") or 0)
                if provided_seq > 0:
                    seq = provided_seq
                    next_seq = max(next_seq, provided_seq + 1)
                else:
                    seq = next_seq
                    next_seq += 1
                payload = dict(event)
                payload["seq"] = seq
                payload["turn_id"] = payload.get("turn_id") or turn_id
                payload["session_id"] = payload.get("session_id") or turn["session_id"]
                existing = conn.execute(
                    """
                    SELECT type, source, stage, content, metadata_json, timestamp
                    FROM turn_events WHERE turn_id = ? AND seq = ?
                    """,
                    (turn_id, seq),
                ).fetchone()
                if existing is not None:
                    if not self._event_matches_row(payload, existing):
                        raise ValueError(f"Turn event conflict: {turn_id} seq={seq}")
                    payload["timestamp"] = existing["timestamp"]
                    payloads.append(payload)
                    continue
                timestamp = float(payload.get("timestamp") or now)
                payload["timestamp"] = timestamp
                payloads.append(payload)
                conn.execute(
                    """
                    INSERT INTO turn_events (
                        turn_id, seq, type, source, stage, content,
                        metadata_json, timestamp, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        turn_id,
                        seq,
                        payload.get("type", ""),
                        payload.get("source", ""),
                        payload.get("stage", ""),
                        payload.get("content", "") or "",
                        _json_dumps(payload.get("metadata", {})),
                        timestamp,
                        now,
                    ),
                )
            if events:
                conn.execute(
                    "UPDATE turns SET updated_at = ? WHERE id = ?",
                    (now, turn_id),
                )
        return payloads

    async def append_events(
        self,
        turn_id: str,
        events: list[dict[str, Any]],
        *,
        fencing_token: int | None = None,
    ) -> list[dict[str, Any]]:
        return await self._run(
            self._append_turn_events_sync,
            turn_id,
            events,
            fencing_token,
        )

    async def append_turn_event(self, turn_id: str, event: dict[str, Any]) -> dict[str, Any]:
        payloads = await self.append_events(turn_id, [event])
        return payloads[0]

    async def append_turn_events(
        self, turn_id: str, events: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        return await self.append_events(turn_id, events)

    def _get_turn_events_sync(self, turn_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT turn_id, seq, type, source, stage, content, metadata_json, timestamp
                FROM turn_events
                WHERE turn_id = ? AND seq > ?
                ORDER BY seq ASC
                """,
                (turn_id, max(0, int(after_seq))),
            ).fetchall()
            turn = conn.execute("SELECT session_id FROM turns WHERE id = ?", (turn_id,)).fetchone()
        session_id = turn["session_id"] if turn else ""
        return [self._turn_event_row_to_payload(row, session_id=session_id) for row in rows]

    async def get_turn_events(self, turn_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        return await self._run(self._get_turn_events_sync, turn_id, after_seq)

    async def get_events(self, turn_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        return await self.get_turn_events(turn_id, after_seq)

    async def commit_turn_assistant(
        self, turn_id: str, *, session_id: str, owner_id: str, fencing_token: int,
        parent_message_id: int | str | None, content: str, capability: str = "",
        attachments: list[dict[str, Any]] | None = None, metadata: dict[str, Any] | None = None,
    ) -> int:
        """Commit once even when cancellation overtakes an outstanding writer thread."""
        def write() -> int:
            with self._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                turn = conn.execute(
                    "SELECT status, assistant_message_id FROM turns "
                    "WHERE id=? AND session_id=? AND owner_id=? AND fencing_token=?",
                    (turn_id, session_id, owner_id, fencing_token),
                ).fetchone()
                if turn is None:
                    raise RuntimeError("Stale turn owner")
                if turn["assistant_message_id"] is not None:
                    return int(turn["assistant_message_id"])
                if turn["status"] not in ACTIVE_TURN_STATUSES:
                    raise RuntimeError("Turn is no longer active")
                if parent_message_id is not None and not conn.execute(
                    "SELECT 1 FROM messages WHERE id=? AND session_id=?",
                    (parent_message_id, session_id),
                ).fetchone():
                    raise ValueError("Invalid turn parent")
                message_id = self._add_message_sync(
                    session_id, "assistant", content, capability, attachments=attachments,
                    metadata=metadata, parent_message_id=parent_message_id, transaction=conn,
                )
                linked = conn.execute(
                    "UPDATE turns SET assistant_message_id=?, updated_at=? "
                    "WHERE id=? AND session_id=? AND owner_id=? AND fencing_token=? "
                    "AND assistant_message_id IS NULL AND status=?",
                    (message_id, time.time(), turn_id, session_id, owner_id, fencing_token, turn["status"]),
                )
                if linked.rowcount != 1:
                    raise RuntimeError("Turn changed during message commit")
                return message_id

        return await self._run_write(write)

    def _link_turn_message_sync(self, turn_id: str, assistant_message_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE turns
                SET assistant_message_id = ?, updated_at = ?
                WHERE id = ?
                  AND session_id = (SELECT session_id FROM messages WHERE id = ?)
                  AND assistant_message_id IS NULL
                """,
                (int(assistant_message_id), time.time(), turn_id, int(assistant_message_id)),
            )
            conn.commit()
        return cur.rowcount > 0

    async def link_turn_message(self, turn_id: str, assistant_message_id: int | str) -> bool:
        # Widened to match SessionStoreProtocol: PocketBase hands out string
        # ids, and the coercion below already accepts either spelling.
        return await self._run(self._link_turn_message_sync, turn_id, int(assistant_message_id))

    def _localize_trace_failures(
        self,
        conn: sqlite3.Connection,
        events: list[dict[str, Any]],
        session_id: str,
        turn_id: str | None,
        status: str = "",
        code: str = "",
    ) -> None:
        """Trace pages and history previews bypass the live subscription."""
        from deeptutor.services.llm.turn_errors import localized_terminal, terminal_failure_metadata

        language = None
        for event in events:
            if not isinstance(event, dict) or event.get("type") not in ("error", "done"):
                continue
            kind = event["type"]
            metadata = terminal_failure_metadata(
                kind, event.get("metadata") or {}, status=status, code=code
            )
            if metadata is not None:
                language = language or self._saved_reply_language(conn, session_id, turn_id)
                event["content"], event["metadata"] = localized_terminal(kind, language, metadata)

    def _get_message_trace_sync(
        self,
        session_id: str,
        message_id: int,
        after_seq: int = 0,
        limit: int | None = None,
    ) -> dict[str, Any] | None:
        row_limit = 500 if limit is None else min(1000, max(1, int(limit)))
        with self._connect() as conn:
            message = conn.execute(
                """
                SELECT m.id, m.role, t.id AS turn_id, t.status, t.failure_code
                FROM messages AS m
                LEFT JOIN turns AS t ON t.assistant_message_id = m.id AND t.session_id = m.session_id
                WHERE m.id = ? AND m.session_id = ?
                """,
                (int(message_id), session_id),
            ).fetchone()
            if message is None:
                return None
            turn_id = message["turn_id"]
            if turn_id is None:
                return {
                    "session_id": session_id,
                    "message_id": int(message_id),
                    "turn_id": None,
                    "events": [],
                    "total": 0,
                    "last_seq": 0,
                    "next_seq": None,
                    "complete": True,
                }
            stats = conn.execute(
                """
                SELECT COUNT(*) AS total, COALESCE(MAX(seq), 0) AS last_seq
                FROM turn_events WHERE turn_id = ?
                """,
                (turn_id,),
            ).fetchone()
            rows = conn.execute(
                """
                SELECT turn_id, seq, type, source, stage, content, metadata_json, timestamp
                FROM turn_events
                WHERE turn_id = ? AND seq > ?
                ORDER BY seq ASC
                LIMIT ?
                """,
                (turn_id, max(0, int(after_seq)), row_limit),
            ).fetchall()
            events = [self._turn_event_row_to_payload(row, session_id=session_id) for row in rows]
            self._localize_trace_failures(
                conn, events, session_id, turn_id, message["status"], message["failure_code"]
            )
            last_loaded = events[-1]["seq"] if events else int(after_seq)
            complete = last_loaded >= int(stats["last_seq"])
            return {
                "session_id": session_id,
                "message_id": int(message_id),
                "turn_id": turn_id,
                "events": events,
                "total": int(stats["total"]),
                "last_seq": int(stats["last_seq"]),
                "next_seq": None if complete else last_loaded,
                "complete": complete,
            }

    async def get_message_trace(
        self,
        session_id: str,
        message_id: int | str,
        after_seq: int = 0,
        limit: int | None = None,
    ) -> dict[str, Any] | None:
        try:
            resolved_message_id = int(message_id)
        except (TypeError, ValueError):
            return None
        return await self._run(
            self._get_message_trace_sync,
            session_id,
            resolved_message_id,
            after_seq,
            limit,
        )
