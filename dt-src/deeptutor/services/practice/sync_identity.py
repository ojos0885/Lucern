"""Stable card identity and monotonic persistent deletion receipts."""

from collections.abc import Mapping
from hashlib import sha256
import sqlite3
from time import time


def entry_sync_key(row: Mapping) -> str:
    origin = str(row.get("origin_ref") or "").strip()
    question_id = str(row.get("question_id") or "").strip()
    text = str(row.get("question") or "").strip()[:180]
    return sha256(f"{origin}|{question_id}|{text}".encode()).hexdigest()[:24]


def ensure_tombstones(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS sync_card_tombstones (
        sync_key TEXT PRIMARY KEY, deleted_at REAL NOT NULL, material_id TEXT NOT NULL DEFAULT '', sync_seq INTEGER
    )""")

    columns = {row[1] for row in conn.execute("PRAGMA table_info(sync_card_tombstones)")}
    if "sync_seq" not in columns:
        conn.execute("ALTER TABLE sync_card_tombstones ADD COLUMN sync_seq INTEGER")
    if conn.execute("SELECT 1 FROM sync_card_tombstones WHERE sync_seq IS NULL LIMIT 1").fetchone():
        highest = conn.execute(
            "SELECT COALESCE(MAX(sync_seq),0) FROM sync_card_tombstones"
        ).fetchone()[0]
        conn.execute(
            "UPDATE sync_card_tombstones SET sync_seq=?+rowid WHERE sync_seq IS NULL", (highest,)
        )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_sync_card_deletions_seq ON sync_card_tombstones(sync_seq)"
    )


def mark_tombstone(conn, key, stamp, material):
    conn.execute(
        """INSERT INTO sync_card_tombstones(sync_key,deleted_at,material_id,sync_seq)
        VALUES(?,?,?,(SELECT COALESCE(MAX(sync_seq),0)+1 FROM sync_card_tombstones))
        ON CONFLICT(sync_key) DO UPDATE SET deleted_at=excluded.deleted_at,material_id=excluded.material_id,sync_seq=excluded.sync_seq
        WHERE excluded.deleted_at > sync_card_tombstones.deleted_at
    """,
        (key, stamp, material),
    )


def record_card_deletions(conn, rows):
    ensure_tombstones(conn)
    now = time()
    for row in rows:
        row = dict(row)
        mark_tombstone(conn, entry_sync_key(row), now, str(row.get("material_id") or ""))
