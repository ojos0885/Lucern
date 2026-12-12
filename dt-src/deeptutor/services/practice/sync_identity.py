"""Stable card identity and monotonic persistent deletion receipts."""

from collections.abc import Mapping
from hashlib import sha256
import json
import math
import sqlite3
from time import time


class AmbiguousCard(ValueError):
    def __init__(self, key):
        super().__init__(f"Ambiguous card identity {key!r}. Sync paused. Use a stable entity ID.")
        self.key = key


def ensure_card_identity(conn: sqlite3.Connection) -> None:
    """Freeze the database's unique source tuple at creation, including the turn.

    This is a portable composite ID, independent of local autoincrement and
    edited text. SQLite writers (including bulk import) need no Python UDF.
    """
    cols = {row[1] for row in conn.execute("PRAGMA table_info(notebook_entries)")}
    required = {"sync_entity_id", "sync_restore_of", "sync_legacy_prefix"}
    if required <= cols and conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='notebook_sync_identity'"
    ).fetchone():
        return
    if not {"origin_ref", "question_id", "origin_type"} <= cols:
        return
    if "sync_entity_id" not in cols:
        conn.execute("ALTER TABLE notebook_entries ADD COLUMN sync_entity_id TEXT")
    if "sync_legacy_prefix" not in cols:
        conn.execute("ALTER TABLE notebook_entries ADD COLUMN sync_legacy_prefix TEXT")
    if "sync_restore_of" not in cols:
        conn.execute("ALTER TABLE notebook_entries ADD COLUMN sync_restore_of REAL")
    turn = "COALESCE(turn_id,'')" if "turn_id" in cols else "''"
    identity = f"json_array(COALESCE(origin_type,''),COALESCE(origin_ref,''),{turn},COALESCE(question_id,''))"
    prefix = "substr(trim(question),1,180)" if "question" in cols else "''"
    conn.execute(f"""UPDATE notebook_entries
        SET sync_entity_id=COALESCE(sync_entity_id,{identity}),sync_legacy_prefix={prefix}
        WHERE sync_entity_id IS NULL OR sync_legacy_prefix IS NULL""")
    conn.execute(f"""CREATE TRIGGER IF NOT EXISTS notebook_sync_identity AFTER INSERT ON notebook_entries
        WHEN NEW.sync_entity_id IS NULL BEGIN
        UPDATE notebook_entries SET sync_entity_id={identity},sync_legacy_prefix={prefix} WHERE id=NEW.id;
    END""")


def entry_sync_key(row: Mapping) -> str:
    entity = row.get("sync_entity_id")
    if not entity and "origin_type" not in row and "turn_id" not in row:
        return legacy_sync_key(row)
    if not entity:
        entity = json.dumps([str(row.get(k) or "") for k in
                             ("origin_type", "origin_ref", "turn_id", "question_id")],
                            ensure_ascii=False, separators=(",", ":"))
    return sha256(("lucern.card.v1:" + entity).encode()).hexdigest()[:24]


def legacy_sync_key(row: Mapping) -> str:
    origin = str(row.get("origin_ref") or "").strip()
    question_id = str(row.get("question_id") or "").strip()
    text = str(row.get("question") or "").strip()[:180]
    return sha256(f"{origin}|{question_id}|{text}".encode()).hexdigest()[:24]


def card_maps(rows):
    ids = {}
    keys = {}
    for row in rows:
        item = dict(row)
        eid = int(item["id"])
        ids[eid] = entry_sync_key(item)
        aliases = {ids[eid], legacy_sync_key(item)}
        if item.get("sync_legacy_prefix") is not None:
            aliases.add(legacy_sync_key(dict(item, question=item["sync_legacy_prefix"])))
        for key in aliases:
            # Retain a collision marker even when a third row matches.
            keys[key] = eid if key not in keys else None
    return ids, keys


def resolve_card(keys, key):
    if key in keys and keys[key] is None:
        raise AmbiguousCard(key)
    return keys.get(key)


def record_conflict(conn, kind, key, reason, losing, winner=""):
    payload = json.dumps(losing, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = sha256(payload.encode()).hexdigest()
    conn.execute("""CREATE TABLE IF NOT EXISTS sync_conflicts(
        kind TEXT NOT NULL, entity_key TEXT NOT NULL, reason TEXT NOT NULL,
        loser_sha256 TEXT NOT NULL, winner_sha256 TEXT NOT NULL, losing_json TEXT NOT NULL,
        PRIMARY KEY(kind,entity_key,reason,loser_sha256,winner_sha256))""")
    conn.execute("INSERT OR IGNORE INTO sync_conflicts VALUES(?,?,?,?,?,?)",
                 (kind, key, reason, digest, winner, payload))
    return {"kind": kind, "id": key, "reason": reason, "loser_sha256": digest, "winner_sha256": winner}


def ensure_tombstones(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS sync_card_tombstones (
        sync_key TEXT PRIMARY KEY, deleted_at REAL NOT NULL, material_id TEXT NOT NULL DEFAULT '', sync_seq INTEGER
    )""")

    columns = {row[1] for row in conn.execute("PRAGMA table_info(sync_card_tombstones)")}
    if "restored" not in columns:
        conn.execute("ALTER TABLE sync_card_tombstones ADD COLUMN restored INTEGER NOT NULL DEFAULT 0")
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
        ON CONFLICT(sync_key) DO UPDATE SET deleted_at=excluded.deleted_at,material_id=excluded.material_id,sync_seq=excluded.sync_seq,restored=0
        WHERE excluded.deleted_at > sync_card_tombstones.deleted_at
    """,
        (key, stamp, material),
    )


def record_card_deletions(conn, rows):
    ensure_tombstones(conn)
    now = time()
    for row in rows:
        row = dict(row)
        if "origin_type" not in row:
            cur = conn.cursor()
            cur.row_factory = sqlite3.Row
            matches = cur.execute(
                "SELECT * FROM notebook_entries WHERE origin_ref=? AND question_id=? AND question=?",
                (row["origin_ref"], row["question_id"], row["question"]),
            ).fetchall()
            if len(matches) > 1:
                raise AmbiguousCard(legacy_sync_key(row))
            if matches:
                row = dict(matches[0])
        key = entry_sync_key(row)
        prior = conn.execute("SELECT deleted_at FROM sync_card_tombstones WHERE sync_key=?", (key,)).fetchone()
        stamp = max(now, math.nextafter(prior[0], math.inf)) if prior else now
        mark_tombstone(conn, key, stamp, str(row.get("material_id") or ""))
