"""Durable in-progress answers (T14 「草稿与部分进展」).

Why this exists
---------------
Before T14 a half-written derivation lived only in a component's state: switching
question, collapsing the reader or closing the tab discarded it without a word.
The learner had to trust that they would not lose twenty minutes of work, which
is exactly the kind of silent loss the acceptance method forbids (「静默失败」
审查). The draft therefore lives in the same SQLite database as the review state
so it survives a page refresh, an application restart and a different window.

Scope is deliberately narrow: a draft is a *pre-submit* snapshot keyed by a
stable identity (practice entry id, or quiz + question key). Once the answer is
recorded for real the draft is deleted by the caller, so a stale draft can never
shadow a submitted answer.

Nothing here interprets the payload. The browser owns the shape (``{answer}``,
``{typed}``) and a future field is not a migration.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time

# A draft is a UI convenience, not a document store. 64 KiB holds a long
# derivation with LaTeX and still keeps a runaway client from bloating the DB.
MAX_PAYLOAD_BYTES = 64 * 1024
DRAFT_SCOPES = ("practice", "quiz")


class DraftTooLarge(ValueError):
    """The client sent more than MAX_PAYLOAD_BYTES of draft JSON."""


class DraftConflict(ValueError):
    """A newer draft exists; preserve both copies for the learner to resolve."""


def initialize_drafts(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS practice_drafts (
            scope TEXT NOT NULL,
            draft_key TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL,
            PRIMARY KEY(scope, draft_key)
        );
        CREATE INDEX IF NOT EXISTS idx_practice_drafts_updated
            ON practice_drafts(scope, updated_at DESC);
        """
    )


def _validate_scope(scope: str) -> str:
    if scope not in DRAFT_SCOPES:
        raise ValueError(f"Unknown draft scope: {scope}")
    return scope


def read_draft(conn: sqlite3.Connection, scope: str, key: str) -> dict | None:
    _validate_scope(scope)
    row = conn.execute(
        "SELECT scope, draft_key, payload_json, status, updated_at FROM practice_drafts"
        " WHERE scope=? AND draft_key=?",
        (scope, key),
    ).fetchone()
    return _row(row)


def list_drafts(conn: sqlite3.Connection, scope: str, limit: int = 200) -> list[dict]:
    _validate_scope(scope)
    rows = conn.execute(
        "SELECT scope, draft_key, payload_json, status, updated_at FROM practice_drafts"
        " WHERE scope=? ORDER BY updated_at DESC LIMIT ?",
        (scope, max(1, min(int(limit), 500))),
    ).fetchall()
    return [_row(row) for row in rows]


def save_draft(
    conn: sqlite3.Connection,
    scope: str,
    key: str,
    payload: dict,
    status: str = "",
    now: float | None = None,
    expected_updated_at: float | None = None,
) -> dict:
    _validate_scope(scope)
    try:
        payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Draft payload is not JSON-serialisable: {exc}") from exc
    if len(payload_json.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise DraftTooLarge("Draft is larger than 64 KiB; save a shorter derivation.")
    updated_at = time.time() if now is None else now
    if expected_updated_at is not None:
        if not math.isfinite(expected_updated_at) or expected_updated_at < 0:
            raise ValueError("Invalid draft revision")
        updated_at = max(updated_at, math.nextafter(expected_updated_at, math.inf))
        if expected_updated_at == 0:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO practice_drafts"
                "(scope,draft_key,payload_json,status,updated_at) VALUES(?,?,?,?,?)",
                (scope, key, payload_json, status[:32], updated_at),
            )
        else:
            cursor = conn.execute(
                "UPDATE practice_drafts SET payload_json=?,status=?,updated_at=?"
                " WHERE scope=? AND draft_key=? AND updated_at=?",
                (payload_json, status[:32], updated_at, scope, key, expected_updated_at),
            )
        if cursor.rowcount != 1:
            raise DraftConflict("Draft changed since it was loaded")
    else:
        # Compatibility for older clients. New clients use the atomic revision
        # predicate above; no schema change or data rewrite is required.
        conn.execute(
        """
        INSERT INTO practice_drafts(scope, draft_key, payload_json, status, updated_at)
        VALUES(?, ?, ?, ?, ?)
        ON CONFLICT(scope, draft_key) DO UPDATE SET
            payload_json=excluded.payload_json,
            status=excluded.status,
            updated_at=excluded.updated_at
        """,
        (scope, key, payload_json, status[:32], updated_at),
        )
    return {
        "scope": scope,
        "key": key,
        "payload": payload,
        "status": status[:32],
        "updated_at": updated_at,
    }


def delete_draft(conn: sqlite3.Connection, scope: str, key: str) -> bool:
    _validate_scope(scope)
    cursor = conn.execute(
        "DELETE FROM practice_drafts WHERE scope=? AND draft_key=?", (scope, key)
    )
    return cursor.rowcount > 0


def _row(row) -> dict | None:
    if row is None:
        return None
    try:
        payload = json.loads(row["payload_json"])
    except (TypeError, ValueError):
        # A corrupt row must not take the question down with it: the learner
        # sees "no draft" while the raw text stays in the DB for inspection.
        payload = {}
    return {
        "scope": row["scope"],
        "key": row["draft_key"],
        "payload": payload if isinstance(payload, dict) else {},
        "status": row["status"] or "",
        "updated_at": row["updated_at"],
    }
