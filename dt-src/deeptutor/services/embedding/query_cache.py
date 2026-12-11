"""Bounded local-query vectors, isolated from document and legacy KV caches.

A fresh server identity is required before lookup. No query text or credential
is persisted. Cache failure is a miss, never a reason to lose a user's query.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
import struct
import time

from deeptutor.services.storage.sqlite_conn import connect_sqlite

from .local_retrieval_protocol import advertised_protocol, capability_url

logger = logging.getLogger(__name__)
SCHEMA = "local-query-cache-v1"
MAX_PAYLOAD_BYTES = 8 * 1024**2
MAX_ENTRIES = 2048
MAX_DATABASE_BYTES = 16 * 1024**2
_HASH = re.compile(r"[a-f0-9]{64}\Z")


def cache_contract(health: object, model: str) -> dict | None:
    """An optional extension: old servers remain valid but cannot be cached."""
    protocol = advertised_protocol(health, model)
    if protocol is None or health.get("loaded") is not True:
        return None
    value = protocol.get("query_cache")
    if not isinstance(value, dict) or set(value) != {
        "schema", "instance_id", "model", "query_instruction_id", "dimensions", "max_tokens", "normalize"
    }:
        return None
    if (value["schema"] != SCHEMA or value["query_instruction_id"] != protocol.get("query_instruction_id")
            or value["model"] != model or value["normalize"] is not True
            or not isinstance(value["instance_id"], str) or not _HASH.fullmatch(value["instance_id"])
            or type(value["dimensions"]) is not int or not 1 <= value["dimensions"] <= 32768
            or type(value["max_tokens"]) is not int or not 1 <= value["max_tokens"] <= 1_048_576
            or health.get("dim") != value["dimensions"]):
        return None
    return dict(value)


def query_key(*, endpoint: str, model: str, contract: dict, query: str) -> str:
    if capability_url(endpoint, model) is None or not isinstance(query, str):
        raise ValueError("Versioned query cache requires an explicit supported loopback endpoint")
    payload = {"schema": SCHEMA, "role": "search_query", "endpoint": endpoint,
               "model": model, "contract": contract, "query_sha256": hashlib.sha256(query.encode('utf8')).hexdigest()}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':'), allow_nan=False).encode('utf8')).hexdigest()


def current_cache() -> "QueryVectorCache":
    # Resolve on every operation: a long-lived adapter must not retain another
    # account's or workspace's cache path when context switches.
    from deeptutor.multi_user.paths import get_current_path_service

    root = get_current_path_service().get_runtime_state_dir()
    return QueryVectorCache(root / 'embedding-cache' / 'queries-v1.sqlite3')


class QueryVectorCache:
    def __init__(self, path: Path, *, max_entries: int = MAX_ENTRIES, max_payload_bytes: int = MAX_PAYLOAD_BYTES):
        if type(max_entries) is not int or not 1 <= max_entries <= MAX_ENTRIES:
            raise ValueError("Invalid cache entry limit")
        if type(max_payload_bytes) is not int or not 1 <= max_payload_bytes <= MAX_PAYLOAD_BYTES:
            raise ValueError("Invalid cache payload limit")
        self.path = Path(path)
        self.max_entries = max_entries
        self.max_payload_bytes = max_payload_bytes

    def _connect(self, *, create: bool):
        if self.path.is_symlink() or self.path.is_junction():
            raise OSError("Linked query cache is not supported")
        if not create and not self.path.is_file():
            return None
        if create:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        # mode=rw prevents a racing missing-file read from creating an empty DB.
        uri = self.path.resolve().as_uri() + ("?mode=rwc" if create else "?mode=rw")
        conn = connect_sqlite(uri, uri=True, timeout=0.25, wal=False)
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise sqlite3.DatabaseError("Unknown query cache schema")
            if create:
                conn.execute("BEGIN IMMEDIATE")
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                if version == 0 and tables:
                    raise sqlite3.DatabaseError("Refusing to adopt an unrelated cache database")
                if version == 1 and tables != [('query_vectors',)]:
                    raise sqlite3.DatabaseError("Unexpected query cache tables")
                conn.execute("PRAGMA max_page_count=4096")
                page_size = conn.execute("PRAGMA page_size").fetchone()[0]
                if page_size * 4096 > MAX_DATABASE_BYTES:
                    conn.execute(f"PRAGMA max_page_count={MAX_DATABASE_BYTES // page_size}")
                conn.execute("CREATE TABLE IF NOT EXISTS query_vectors (key TEXT PRIMARY KEY, dimension INTEGER NOT NULL, vector BLOB NOT NULL, checksum TEXT NOT NULL, created_ns INTEGER NOT NULL)")
                conn.execute("PRAGMA user_version=1")
            elif version != 1:
                raise sqlite3.DatabaseError("Uninitialized query cache")
            return conn
        except BaseException:
            conn.close()
            raise

    @staticmethod
    def _valid_key(key):
        if not isinstance(key, str) or not _HASH.fullmatch(key):
            raise ValueError("Invalid query cache key")

    def get(self, key: str, *, dimension: int) -> list[float] | None:
        self._valid_key(key)
        if type(dimension) is not int or not 1 <= dimension <= 32768:
            raise ValueError("Invalid query vector dimension")
        conn = None
        try:
            conn = self._connect(create=False)
            if conn is None:
                return None
            row = conn.execute("SELECT dimension,vector,checksum FROM query_vectors WHERE key=?", (key,)).fetchone()
            if row is None or row[0] != dimension or not isinstance(row[1], bytes) or len(row[1]) != dimension * 8:
                return None
            if hashlib.sha256(key.encode('ascii') + row[1]).hexdigest() != row[2]:
                return None
            vector = list(struct.unpack(f'<{dimension}d', row[1]))
            return vector if all(math.isfinite(v) for v in vector) else None
        except (OSError, sqlite3.Error):
            logger.warning("Local query cache read unavailable; treating as a cache miss")
            return None
        finally:
            if conn is not None:
                conn.close()

    def put(self, key: str, vector: list[float]) -> bool:
        self._valid_key(key)
        if (not isinstance(vector, list) or not 1 <= len(vector) <= 32768
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in vector)):
            raise ValueError("Cannot cache an invalid query vector")
        raw = struct.pack(f'<{len(vector)}d', *vector)
        if len(raw) > self.max_payload_bytes:
            return False
        checksum = hashlib.sha256(key.encode('ascii') + raw).hexdigest()
        conn = None
        try:
            conn = self._connect(create=True)
            conn.execute("INSERT OR REPLACE INTO query_vectors VALUES (?,?,?,?,?)",
                         (key, len(vector), raw, checksum, time.time_ns()))
            rows = conn.execute("SELECT key,length(vector) FROM query_vectors ORDER BY created_ns DESC,key DESC").fetchall()
            retained, total = 0, 0
            for old_key, size in rows:
                if retained < self.max_entries and total + size <= self.max_payload_bytes:
                    retained += 1
                    total += size
                else:
                    conn.execute("DELETE FROM query_vectors WHERE key=?", (old_key,))
            conn.commit()
            return True
        except (OSError, sqlite3.Error):
            logger.warning("Local query cache write unavailable; returning the computed vector without caching")
            return False
        finally:
            if conn is not None:
                conn.close()
