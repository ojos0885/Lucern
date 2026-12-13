"""Message persistence, branching, imports, trace previews, and context loading."""

from __future__ import annotations

from contextlib import nullcontext
import sqlite3
import time
from typing import Any

from ..ask_user_trace import select_ask_user_events
from ..event_preview import MAX_TRACE_PREVIEW_EVENTS, QUIZ_CARD_WHITESPACE, compact_trace_preview
from ..thread_attribution import BACKFILL_ATTEMPTED_KEY, TUTOR_SOURCE_KEY
from .common import (
    _PARENT_AUTO,
    ACTIVE_TURN_STATUSES,
    _json_dumps,
    _json_loads,
    _trace_bounds,
    _Unset,
)


class SQLiteMessagesMixin:
    """Manage message rows, branching paths, session import, and trace previews."""

    def _add_message_sync(
        self,
        session_id: str,
        role: str,
        content: str,
        capability: str = "",
        events: list[dict[str, Any]] | None = None,
        attachments: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
        parent_message_id: int | str | None | _Unset = _PARENT_AUTO,
        *,
        transaction: sqlite3.Connection | None = None,
    ) -> int:
        now = time.time()
        with (self._connect() if transaction is None else nullcontext(transaction)) as conn:
            session = conn.execute(
                "SELECT id, title FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if session is None:
                raise ValueError(f"Session not found: {session_id}")

            resolved_parent_id: int | None
            if isinstance(parent_message_id, _Unset):
                # Legacy auto-append path: chain off the latest row in the
                # session so the linear thread stays connected.
                last_row = conn.execute(
                    "SELECT id FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                    (session_id,),
                ).fetchone()
                resolved_parent_id = int(last_row["id"]) if last_row is not None else None
            else:
                # Caller pinned a parent explicitly — including ``None``,
                # which means "attach at the session root" (used by edits
                # of the very first message in a session).
                resolved_parent_id = (
                    int(parent_message_id) if parent_message_id is not None else None
                )

            cur = conn.execute(
                """
                INSERT INTO messages (
                    session_id, role, content, capability, events_json,
                    attachments_json, metadata_json, created_at, parent_message_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    role,
                    content or "",
                    capability or "",
                    _json_dumps(events or []),
                    _json_dumps(attachments or []),
                    _json_dumps(metadata or {}),
                    now,
                    resolved_parent_id,
                ),
            )

            # Title is no longer derived from the first user message — the
            # turn runtime calls an LLM to generate a real summary title
            # once the first user+assistant pair is complete. Until then
            # the session keeps the default sentinel ``New conversation``
            # which the frontend renders as a breathing "New chat" chip.
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )
            return int(cur.lastrowid)

    async def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        capability: str = "",
        events: list[dict[str, Any]] | None = None,
        attachments: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
        # ``str`` satisfies SessionStoreProtocol (PocketBase parents are string
        # record ids); on the SQLite backend a non-None parent is always the
        # integer rowid this store itself returned.
        parent_message_id: int | str | None | _Unset = _PARENT_AUTO,
    ) -> int:
        return await self._run(
            self._add_message_sync,
            session_id,
            role,
            content,
            capability,
            events,
            attachments,
            metadata,
            parent_message_id,
        )

    def _update_message_metadata_sync(
        self,
        session_id: str,
        message_id: int,
        patch: dict[str, Any],
    ) -> bool:
        if not patch:
            return False
        with self._connect() as conn:
            row = conn.execute(
                "SELECT metadata_json FROM messages WHERE id = ? AND session_id = ?",
                (int(message_id), session_id),
            ).fetchone()
            if row is None:
                return False
            current = _json_loads(row["metadata_json"], {})
            merged = dict(current) if isinstance(current, dict) else {}
            merged.update(patch)
            conn.execute(
                "UPDATE messages SET metadata_json = ? WHERE id = ? AND session_id = ?",
                (_json_dumps(merged), int(message_id), session_id),
            )
            conn.commit()
        return True

    async def update_message_metadata(
        self,
        session_id: str,
        message_id: int,
        patch: dict[str, Any],
    ) -> bool:
        return await self._run(
            self._update_message_metadata_sync,
            session_id,
            int(message_id),
            dict(patch),
        )

    @staticmethod
    def _backfill_import_meta_sync(
        conn: sqlite3.Connection,
        session_id: str,
        current_prefs_json: str | None,
        incoming_prefs: dict[str, Any],
    ) -> bool:
        """Merge agent attribution from a re-import into an existing session's
        ``preferences.import`` block, leaving everything else untouched. Returns
        whether anything changed (so the caller can skip a needless write)."""
        incoming_import = (incoming_prefs or {}).get("import") or {}
        if not incoming_import:
            return False
        prefs = _json_loads(current_prefs_json, {})
        if not isinstance(prefs, dict):
            prefs = {}
        meta = dict(prefs.get("import") or {})
        changed = False
        # Only attribution fields propagate on re-import; source/external_id are
        # part of the dedup identity and never change for a given session.
        for key in ("agent_id", "agent_name", "source_cwd"):
            value = incoming_import.get(key)
            if value and meta.get(key) != value:
                meta[key] = value
                changed = True
        if not changed:
            return False
        prefs["import"] = meta
        conn.execute(
            "UPDATE sessions SET preferences_json = ? WHERE id = ?",
            (_json_dumps(prefs), session_id),
        )
        return True

    def _import_session_sync(
        self,
        session_id: str,
        title: str,
        created_at: float,
        updated_at: float,
        preferences: dict[str, Any],
        messages: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT preferences_json FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if existing is not None:
                # Idempotent on content: a session imported before keeps its
                # (possibly already-continued) state — re-importing the same
                # folder never duplicates rows or clobbers the user's edits.
                # We do, however, backfill agent attribution (agent_id /
                # agent_name) so re-syncing re-tags conversations that were
                # imported before the agent model existed, and an agent rename
                # propagates. This only touches the ``import`` metadata block.
                updated = self._backfill_import_meta_sync(
                    conn, session_id, existing["preferences_json"], preferences
                )
                if updated:
                    conn.commit()
                return {
                    "session_id": session_id,
                    "imported": False,
                    "updated": updated,
                    "message_count": 0,
                }
            safe_title = (title or "").strip()[:100] or "Imported conversation"
            conn.execute(
                """
                INSERT INTO sessions (
                    id, title, created_at, updated_at,
                    compressed_summary, summary_up_to_msg_id, preferences_json
                ) VALUES (?, ?, ?, ?, '', 0, ?)
                """,
                (session_id, safe_title, created_at, updated_at, _json_dumps(preferences or {})),
            )
            prev_id: int | None = None
            count = 0
            for msg in messages:
                cur = conn.execute(
                    """
                    INSERT INTO messages (
                        session_id, role, content, capability, events_json,
                        attachments_json, metadata_json, created_at, parent_message_id
                    ) VALUES (?, ?, ?, '', '[]', '[]', ?, ?, ?)
                    """,
                    (
                        session_id,
                        msg.get("role") or "user",
                        msg.get("content") or "",
                        _json_dumps(msg.get("metadata") or {}),
                        float(msg.get("created_at") or created_at),
                        prev_id,
                    ),
                )
                prev_id = int(cur.lastrowid)
                count += 1
            conn.commit()
        return {"session_id": session_id, "imported": True, "message_count": count}

    async def import_session(
        self,
        session_id: str,
        title: str,
        created_at: float,
        updated_at: float,
        preferences: dict[str, Any] | None,
        messages: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Persist a pre-existing conversation (imported from an external CLI
        such as Claude Code or Codex) as a normal session, so the chat loop can
        re-open and continue it. ``session_id`` must carry the ``imported_``
        prefix (see :data:`_IMPORTED_ID_PREFIX`). Idempotent by id: a session
        already present is left untouched.
        """
        return await self._run(
            self._import_session_sync,
            session_id,
            title,
            created_at,
            updated_at,
            preferences or {},
            messages,
        )

    async def import_legacy_session(
        self,
        session_id: str,
        title: str,
        created_at: float,
        updated_at: float,
        preferences: dict[str, Any],
        messages: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Import one v1 JSON chat without overwriting an existing session."""

        return await self.import_session(
            session_id,
            title,
            created_at,
            updated_at,
            preferences,
            messages,
        )

    def _detach_threads_for_messages_sync(
        self,
        conn: sqlite3.Connection,
        session_id: str,
        message_ids: list[int],
    ) -> list[str]:
        """Detach tutor threads anchored to messages this delete removed.

        The thread itself survives (it is a conversation), but a dangling
        anchor would hide it from every message. Clearing the anchor keeps it
        reachable from the viewer and the attempted flag keeps the backfill
        from attaching it to some other message later.
        """
        deleted = {str(message_id) for message_id in message_ids}
        if not deleted:
            return []
        rows = conn.execute(
            """
            SELECT id, preferences_json FROM sessions
            WHERE id != ? AND json_extract(preferences_json, '$.parent_session_id') = ?
            """,
            (session_id, session_id),
        ).fetchall()
        detached: list[str] = []
        for row in rows:
            preferences = _json_loads(row["preferences_json"], {})
            if str(preferences.get(TUTOR_SOURCE_KEY) or "") not in deleted:
                continue
            preferences[TUTOR_SOURCE_KEY] = ""
            preferences[BACKFILL_ATTEMPTED_KEY] = True
            conn.execute(
                "UPDATE sessions SET preferences_json = ? WHERE id = ?",
                (_json_dumps(preferences), row["id"]),
            )
            detached.append(row["id"])
        return detached

    def _delete_message_sync(self, message_id: int | str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT session_id FROM messages WHERE id = ?", (int(message_id),)
            ).fetchone()
            cur = conn.execute("DELETE FROM messages WHERE id = ?", (int(message_id),))
            if cur.rowcount > 0 and row is not None:
                self._detach_threads_for_messages_sync(
                    conn, str(row["session_id"]), [int(message_id)]
                )
            conn.commit()
        return cur.rowcount > 0

    async def delete_message(self, message_id: int | str) -> bool:
        return await self._run(self._delete_message_sync, message_id)

    def _delete_turn_by_message_sync(self, session_id: str, message_id: int) -> dict[str, Any]:
        with self._connect() as conn:
            msg = conn.execute(
                """
                SELECT id, session_id, role, attachments_json, metadata_json, created_at, parent_message_id
                FROM messages
                WHERE id = ?
                """,
                (int(message_id),),
            ).fetchone()
            if msg is None or msg["session_id"] != session_id:
                return {
                    "deleted": False,
                    "attachment_ids": [],
                    "turn_id": None,
                    "was_active": False,
                }

            role = msg["role"]
            paired_msg = None
            if role == "user":
                paired_msg = conn.execute(
                    """
                    SELECT id, session_id, role, attachments_json, metadata_json, created_at, parent_message_id
                    FROM messages
                    WHERE session_id = ? AND role = 'assistant' AND parent_message_id = ?
                    ORDER BY id ASC
                    LIMIT 1
                    """,
                    (session_id, int(message_id)),
                ).fetchone()
            elif role == "assistant":
                paired_msg = conn.execute(
                    """
                    SELECT id, session_id, role, attachments_json, metadata_json, created_at, parent_message_id
                    FROM messages
                    WHERE session_id = ? AND role = 'user' AND id = ?
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (session_id, msg["parent_message_id"]),
                ).fetchone()

            user_msg = msg if role == "user" else paired_msg
            turn_row = None
            if role == "assistant":
                # An assistant row is linked to the turn that produced it,
                # which stays authoritative when ordering alone cannot tell
                # (a regenerated answer shares its user row with the old turn).
                turn_row = conn.execute(
                    """
                    SELECT id, status
                    FROM turns
                    WHERE session_id = ? AND assistant_message_id = ?
                    LIMIT 1
                    """,
                    (session_id, int(message_id)),
                ).fetchone()

            if turn_row is None and user_msg is not None:
                # Production stamps the owning turn id on the user row
                # (executor writes metadata.turn_id), including the recovered
                # worker_lost case that never gets an assistant row.
                stamped_turn_id = ""
                metadata = _json_loads(user_msg["metadata_json"], {})
                if isinstance(metadata, dict):
                    stamped_turn_id = str(metadata.get("turn_id") or "").strip()
                if stamped_turn_id:
                    turn_row = conn.execute(
                        """
                        SELECT id, status
                        FROM turns
                        WHERE session_id = ? AND id = ?
                        LIMIT 1
                        """,
                        (session_id, stamped_turn_id),
                    ).fetchone()

            if turn_row is None and user_msg is not None:
                # Legacy rows predate the stamp: the owning turn is the last
                # one created at or before the user row. A turn row is always
                # written before its user row, so a later turn must never match.
                turn_row = conn.execute(
                    """
                    SELECT id, status
                    FROM turns
                    WHERE session_id = ? AND created_at <= ?
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    (session_id, user_msg["created_at"]),
                ).fetchone()

            turn_id = None
            was_active = False
            if turn_row is not None:
                turn_id = turn_row["id"]
                was_active = turn_row["status"] in ACTIVE_TURN_STATUSES

            if was_active:
                return {
                    "deleted": False,
                    "attachment_ids": [],
                    "turn_id": turn_id,
                    "was_active": True,
                }

            if role == "assistant" and paired_msg is not None:
                # Regenerated answers share their question with sibling answers.
                # Deleting one branch must keep the question those siblings use.
                sibling = conn.execute(
                    """
                    SELECT 1 FROM messages
                    WHERE session_id = ? AND role = 'assistant'
                      AND parent_message_id = ? AND id != ?
                    LIMIT 1
                    """,
                    (session_id, paired_msg["id"], int(message_id)),
                ).fetchone()
                if sibling is not None:
                    paired_msg = None

            attachment_ids: list[str] = []
            for m in [msg, paired_msg]:
                if m is not None:
                    atts = _json_loads(m["attachments_json"], [])
                    for att in atts:
                        aid = att.get("id") or att.get("attachment_id")
                        if aid:
                            attachment_ids.append(aid)

            if turn_id is not None:
                conn.execute("DELETE FROM turn_events WHERE turn_id = ?", (turn_id,))
                conn.execute("DELETE FROM turns WHERE id = ?", (turn_id,))

            ids_to_delete = [int(message_id)]
            if paired_msg is not None:
                ids_to_delete.append(int(paired_msg["id"]))

            # Splice the deleted rows out of the parent-pointer tree: children
            # of a deleted row inherit its parent, in descending id order so a
            # pair's subtree rides up to the pair's parent in one pass (#912).
            for mid in sorted(ids_to_delete, reverse=True):
                conn.execute(
                    """
                    UPDATE messages
                    SET parent_message_id = (
                        SELECT parent_message_id FROM messages WHERE id = ?
                    )
                    WHERE session_id = ? AND parent_message_id = ?
                    """,
                    (mid, session_id, mid),
                )

            conn.execute(
                f"DELETE FROM messages WHERE id IN ({','.join('?' * len(ids_to_delete))})",  # nosec B608
                tuple(ids_to_delete),
            )
            detached_thread_ids = self._detach_threads_for_messages_sync(
                conn, session_id, ids_to_delete
            )

            session_row = conn.execute(
                "SELECT summary_up_to_msg_id FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if session_row is not None:
                summary_up_to = int(session_row["summary_up_to_msg_id"])
                if any(mid <= summary_up_to for mid in ids_to_delete):
                    conn.execute(
                        "UPDATE sessions SET summary_up_to_msg_id = 0 WHERE id = ?",
                        (session_id,),
                    )

            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (time.time(), session_id),
            )
            conn.commit()

        return {
            "deleted": True,
            "attachment_ids": attachment_ids,
            "turn_id": turn_id,
            "was_active": was_active,
            "deleted_message_ids": ids_to_delete,
            "detached_thread_ids": detached_thread_ids,
        }

    async def delete_turn_by_message(self, session_id: str, message_id: int) -> dict[str, Any]:
        return await self._run(self._delete_turn_by_message_sync, session_id, message_id)

    def _get_last_message_sync(
        self, session_id: str, role: str | None = None
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            if role is None:
                row = conn.execute(
                    """
                    SELECT id, session_id, role, content, capability, events_json,
                           attachments_json, metadata_json, created_at, parent_message_id
                    FROM messages
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (session_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT id, session_id, role, content, capability, events_json,
                           attachments_json, metadata_json, created_at, parent_message_id
                    FROM messages
                    WHERE session_id = ? AND role = ?
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (session_id, role),
                ).fetchone()
        if row is None:
            return None
        return self._serialize_message(row)

    async def get_last_message(
        self, session_id: str, role: str | None = None
    ) -> dict[str, Any] | None:
        return await self._run(self._get_last_message_sync, session_id, role)

    def _serialize_message(
        self,
        row: sqlite3.Row,
        events: list[dict[str, Any]] | None = None,
        trace: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        row_keys = row.keys()
        parent_id = row["parent_message_id"] if "parent_message_id" in row_keys else None
        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "role": row["role"],
            "content": row["content"],
            "capability": row["capability"] or "",
            "events": _json_loads(row["events_json"], []) if events is None else events,
            "attachments": _json_loads(row["attachments_json"], []),
            "metadata": _json_loads(row["metadata_json"], {}),
            "created_at": row["created_at"],
            "parent_message_id": int(parent_id) if parent_id is not None else None,
            **({"trace": trace} if trace is not None else {}),
        }

    def _canonical_trace_preview_sync(
        self,
        conn: sqlite3.Connection,
        turn_id: str,
        session_id: str,
        status: str = "",
        code: str = "",
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        stats = conn.execute(
            """
            SELECT COUNT(*) AS total, COALESCE(MAX(seq), 0) AS last_seq,
                   MIN(timestamp) AS started_at, MAX(timestamp) AS ended_at
            FROM turn_events WHERE turn_id = ?
            """,
            (turn_id,),
        ).fetchone()
        # Preview queries stay bounded even for a very long agentic turn. The
        # critical query reserves older terminal/result/card state; the
        # semantic query fills the remaining tail with tool activity. Include
        # emitted quiz cards even when a later question fails before a result.
        # Use the compactor's exact trim set so whitespace-only pseudo-cards
        # cannot crowd real cards out of this bounded SQL preselection.
        columns = "turn_id, seq, type, source, stage, content, metadata_json, timestamp"
        quiz_whitespace_hex = QUIZ_CARD_WHITESPACE.encode("utf-8").hex()
        cards = f"""
            json_extract(metadata_json, '$.ask_user') IS NOT NULL
            OR json_extract(metadata_json, '$.ask_user_resolved') IS NOT NULL
            OR json_extract(metadata_json, '$.tool_metadata.ask_user') IS NOT NULL
            OR json_extract(metadata_json, '$.mastery_question') IS NOT NULL
            OR json_extract(metadata_json, '$.tool_metadata.mastery_question') IS NOT NULL
            OR json_extract(metadata_json, '$.study_plan_proposal') IS NOT NULL
            OR json_extract(metadata_json, '$.tool_metadata.study_plan_proposal') IS NOT NULL
            OR json_extract(metadata_json, '$.mastery_course_proposal') IS NOT NULL
            OR json_extract(metadata_json, '$.tool_metadata.mastery_course_proposal') IS NOT NULL
            OR json_extract(metadata_json, '$.inline_visual') IS NOT NULL
            OR json_extract(metadata_json, '$.tool_metadata.inline_visual') IS NOT NULL
            OR (
                type = 'content'
                AND json_extract(metadata_json, '$.call_kind') = 'quiz_question_emitted'
                AND json_type(metadata_json, '$.qa_pair') = 'object'
                AND json_type(metadata_json, '$.qa_pair.question') = 'text'
                AND trim(
                    json_extract(metadata_json, '$.qa_pair.question'),
                    CAST(X'{quiz_whitespace_hex}' AS TEXT)
                ) != ''
            )
            OR json_extract(metadata_json, '$.trace_kind') = 'user_input'
        """
        conditions = (
            f"type IN ('done', 'error', 'cancelled', 'result') OR {cards}",
            f"type IN ('done', 'error', 'cancelled', 'result', 'tool_call', 'tool_result') OR {cards}",
        )
        rows_by_seq: dict[int, sqlite3.Row] = {}
        for condition in conditions:
            rows = conn.execute(
                f"""
                SELECT {columns}
                FROM turn_events
                WHERE turn_id = ? AND ({condition})
                ORDER BY seq DESC
                LIMIT ?
                """,  # nosec B608 - columns/condition are literals; every value binds via ?
                (turn_id, MAX_TRACE_PREVIEW_EVENTS),
            ).fetchall()
            rows_by_seq.update({int(row["seq"]): row for row in rows})
        events = [self._turn_event_row_to_payload(rows_by_seq[seq]) for seq in sorted(rows_by_seq)]
        for event in events:
            event["session_id"] = session_id
        self._localize_trace_failures(conn, events, session_id, turn_id, status, code)
        preview, compacted = compact_trace_preview(events)
        total = int(stats["total"])
        metadata = {
            "turn_id": turn_id,
            "total": total,
            "last_seq": int(stats["last_seq"]),
            "truncated": compacted or total != len(preview),
            # How long the turn actually took, measured over *every* event
            # rather than the preview. The preview deliberately keeps only
            # tool and terminal events, so the moment the turn began — the
            # ``session`` / ``stage_start`` pair — is never in it. Timing the
            # preview therefore starts the clock at the first tool call and
            # silently drops however long the model spent thinking before it,
            # which for a round that thinks and then answers in one burst is
            # the whole turn (it renders as "0s").
            **_trace_bounds(stats["started_at"], stats["ended_at"]),
        }
        return preview, metadata

    def _legacy_trace_preview_sync(
        self, events: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        preview, omitted = compact_trace_preview(events)
        stamps = [
            value for event in events if isinstance(value := event.get("timestamp"), (int, float))
        ]
        return preview, {
            "turn_id": None,
            "total": len(events),
            "last_seq": max([int(event.get("seq") or 0) for event in events] or [0]),
            "truncated": omitted,
            **_trace_bounds(min(stamps, default=None), max(stamps, default=None)),
        }

    def _ask_user_events_sync(
        self, conn: sqlite3.Connection, turn_id: str, session_id: str
    ) -> list[dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT turn_id, seq, type, source, stage, content, metadata_json, timestamp
            FROM turn_events
            WHERE turn_id = ?
              AND (
                json_extract(metadata_json, '$.ask_user') IS NOT NULL
                OR json_extract(metadata_json, '$.ask_user_resolved') IS NOT NULL
                OR json_extract(metadata_json, '$.tool_metadata.ask_user') IS NOT NULL
              )
            ORDER BY seq DESC
            LIMIT ?
            """,
            (turn_id, MAX_TRACE_PREVIEW_EVENTS),
        ).fetchall()
        events = [self._turn_event_row_to_payload(row) for row in reversed(rows)]
        for event in events:
            event["session_id"] = session_id
        return events

    def _get_messages_sync(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.id, m.session_id, m.role, m.content, m.capability,
                       m.events_json, m.attachments_json, m.metadata_json,
                       m.created_at, m.parent_message_id, t.id AS trace_turn_id, t.status, t.failure_code
                FROM messages AS m
                LEFT JOIN turns AS t ON t.assistant_message_id = m.id AND t.session_id = m.session_id
                WHERE m.session_id = ?
                ORDER BY m.id ASC
                """,
                (session_id,),
            ).fetchall()
            result: list[dict[str, Any]] = []
            for row in rows:
                turn_id = row["trace_turn_id"]
                if row["role"] == "assistant" and turn_id is not None:
                    events, trace = self._canonical_trace_preview_sync(
                        conn, turn_id, session_id, row["status"], row["failure_code"]
                    )
                    result.append(self._serialize_message(row, events=events, trace=trace))
                    continue
                legacy_events = _json_loads(row["events_json"], [])
                if row["role"] == "assistant" and isinstance(legacy_events, list):
                    self._localize_trace_failures(conn, legacy_events, session_id, None)
                    events, trace = self._legacy_trace_preview_sync(legacy_events)
                    result.append(
                        self._serialize_message(
                            row,
                            events=events,
                            trace=trace,
                        )
                    )
                    continue
                result.append(self._serialize_message(row))
        return result

    def _get_message_path_sync(self, session_id: str, leaf_message_id: int) -> list[dict[str, Any]]:
        """Return the chain of messages from the session root down to
        ``leaf_message_id`` (inclusive), in chronological order.

        Used by the turn runtime to build LLM context for a branched
        re-run: only ancestors of the new user message are included, so
        sibling branches at any depth are excluded.
        """
        with self._connect() as conn:
            chain: list[dict[str, Any]] = []
            current: int | None = int(leaf_message_id)
            # Bound the walk defensively in case of corrupted parent pointers.
            safety = 10_000
            while current is not None and safety > 0:
                row = conn.execute(
                    """
                    SELECT id, session_id, role, content, capability, events_json,
                           attachments_json, metadata_json, created_at, parent_message_id
                    FROM messages
                    WHERE id = ? AND session_id = ?
                    """,
                    (current, session_id),
                ).fetchone()
                if row is None:
                    break
                chain.append(self._serialize_message(row))
                parent = row["parent_message_id"]
                current = int(parent) if parent is not None else None
                safety -= 1
        chain.reverse()
        return chain

    async def get_message_path(self, session_id: str, leaf_message_id: int) -> list[dict[str, Any]]:
        return await self._run(self._get_message_path_sync, session_id, int(leaf_message_id))

    async def usage_records(self, start_at: float, end_at: float) -> list[dict[str, Any]]:
        """Read usage from canonical turn events, with legacy message fallback."""
        from ..usage_statistics import summaries_from_events

        def read() -> list[dict[str, Any]]:
            with self._connect() as conn:
                # Keep the message and its canonical events in the same snapshot.
                # Sorting a message/event join duplicates the potentially large
                # legacy events_json once per event and can exhaust temp storage.
                # The unique assistant-message index makes this a one-to-one join;
                # only the small usage records are sorted after reading.
                conn.execute("BEGIN")
                rows = conn.execute(
                    """SELECT m.id, m.session_id, m.created_at, m.events_json,
                              m.metadata_json AS message_metadata, t.id AS turn_id
                       FROM messages AS m
                       LEFT JOIN turns AS t
                         ON t.assistant_message_id = m.id AND t.session_id = m.session_id
                       WHERE m.role = 'assistant' AND m.created_at >= ? AND m.created_at < ?
                         AND substr(m.session_id, 1, 9) != 'imported_'""",
                    (start_at, end_at),
                )
                records: list[tuple[int, dict[str, Any]]] = []
                for row in rows:
                    metadata = _json_loads(row["message_metadata"], {})
                    events = []
                    if row["turn_id"] is not None:
                        # (turn_id, seq) is indexed, so ordering these small rows
                        # needs no global sorter containing legacy message blobs.
                        events = [
                            {
                                "type": event["type"],
                                "metadata": _json_loads(event["metadata_json"], {}),
                            }
                            for event in conn.execute(
                                """SELECT type, metadata_json FROM turn_events
                                   WHERE turn_id = ? AND
                                     (type IN ('result', 'done') OR json_extract(metadata_json, '$.model') IS NOT NULL)
                                   ORDER BY seq""",
                                (row["turn_id"],),
                            )
                        ]
                    summaries = summaries_from_events(events, metadata)
                    if not summaries:
                        summaries = summaries_from_events(
                            _json_loads(row["events_json"], []), metadata
                        )
                    records.append(
                        (
                            row["id"],
                            {
                                "session_id": row["session_id"],
                                "turn_id": row["turn_id"],
                                "created_at": row["created_at"],
                                "summaries": summaries,
                            },
                        )
                    )
                records.sort(key=lambda item: (item[1]["created_at"], item[0]))
                return [record for _, record in records]

        return await self._run(read)

    async def get_messages(self, session_id: str) -> list[dict[str, Any]]:
        return await self._run(self._get_messages_sync, session_id)

    def _get_message_role_sync(self, session_id: str, message_id: int | str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT role FROM messages WHERE id = ? AND session_id = ?",
                (int(message_id), session_id),
            ).fetchone()
        return str(row["role"]) if row is not None else None

    async def get_message_role(self, session_id: str, message_id: int | str) -> str | None:
        try:
            numeric_id = int(message_id)
        except (TypeError, ValueError):
            return None
        return await self._run(self._get_message_role_sync, session_id, numeric_id)

    def _get_messages_for_context_sync(
        self, session_id: str, leaf_message_id: int | None = None
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if leaf_message_id is None:
                rows = conn.execute(
                    """
                    SELECT m.id, m.role, m.content, m.created_at, m.events_json, m.metadata_json, t.id AS turn_id
                    FROM messages AS m
                    LEFT JOIN turns AS t ON t.assistant_message_id = m.id
                    WHERE m.session_id = ?
                      AND m.role IN ('user', 'assistant', 'system')
                    ORDER BY m.id ASC
                    """,
                    (session_id,),
                ).fetchall()
                return [
                    {
                        "id": row["id"],
                        "role": row["role"],
                        "created_at": row["created_at"],
                        "content": row["content"] or "",
                        "events": (
                            self._ask_user_events_sync(conn, row["turn_id"], session_id)
                            if row["turn_id"] is not None
                            else select_ask_user_events(row["events_json"])
                        ),
                        "metadata": _json_loads(row["metadata_json"], {}),
                    }
                    for row in rows
                ]
            # Branch-aware path walk: include only ancestors (+ leaf) so
            # sibling branches at any depth are excluded from LLM context.
            chain: list[dict[str, Any]] = []
            current: int | None = int(leaf_message_id)
            safety = 10_000
            while current is not None and safety > 0:
                row = conn.execute(
                    """
                    SELECT m.id, m.role, m.content, m.created_at, m.events_json, m.metadata_json,
                           m.parent_message_id, t.id AS turn_id
                    FROM messages AS m
                    LEFT JOIN turns AS t ON t.assistant_message_id = m.id
                    WHERE m.id = ? AND m.session_id = ?
                      AND m.role IN ('user', 'assistant', 'system')
                    """,
                    (current, session_id),
                ).fetchone()
                if row is None:
                    break
                chain.append(
                    {
                        "id": row["id"],
                        "role": row["role"],
                        "created_at": row["created_at"],
                        "content": row["content"] or "",
                        "events": (
                            self._ask_user_events_sync(conn, row["turn_id"], session_id)
                            if row["turn_id"] is not None
                            else select_ask_user_events(row["events_json"])
                        ),
                        "metadata": _json_loads(row["metadata_json"], {}),
                    }
                )
                parent = row["parent_message_id"]
                current = int(parent) if parent is not None else None
                safety -= 1
        chain.reverse()
        return chain

    async def get_messages_for_context(
        self, session_id: str, leaf_message_id: int | None = None
    ) -> list[dict[str, Any]]:
        return await self._run(self._get_messages_for_context_sync, session_id, leaf_message_id)

    def _get_recent_branch_assistant_pedagogy_meta_sync(
        self,
        session_id: str,
        leaf_message_id: int | None = None,
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        """Walk ``parent_message_id`` backward on the active branch over the last *limit* assistant rows."""
        cap = max(1, int(limit))
        results: list[dict[str, Any]] = []
        with self._connect() as conn:
            if leaf_message_id is not None:
                current: int | None = int(leaf_message_id)
            else:
                tip = conn.execute(
                    "SELECT id FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                    (session_id,),
                ).fetchone()
                current = int(tip["id"]) if tip is not None else None

            visited: set[int] = set()
            safety = 10_000
            while current is not None and current not in visited and safety > 0 and len(results) < cap:
                visited.add(current)
                row = conn.execute(
                    """
                    SELECT id, role, metadata_json, parent_message_id
                    FROM messages
                    WHERE id = ? AND session_id = ?
                    """,
                    (current, session_id),
                ).fetchone()
                if row is None:
                    break
                if row["role"] == "assistant":
                    meta = _json_loads(row["metadata_json"], {})
                    pedagogy_meta = (
                        meta.get("turn_pedagogy_meta") if isinstance(meta, dict) else None
                    )
                    results.append(
                        {
                            "message_id": int(row["id"]),
                            "turn_pedagogy_meta": (
                                dict(pedagogy_meta) if isinstance(pedagogy_meta, dict) else {}
                            ),
                        }
                    )
                parent = row["parent_message_id"]
                current = int(parent) if parent is not None else None
                safety -= 1
        results.reverse()
        return results

    async def get_recent_branch_assistant_pedagogy_meta(
        self,
        session_id: str,
        leaf_message_id: int | None = None,
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        return await self._run(
            self._get_recent_branch_assistant_pedagogy_meta_sync,
            session_id,
            leaf_message_id,
            limit,
        )
