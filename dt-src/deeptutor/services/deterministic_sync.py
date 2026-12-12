"""Three-Tier Deterministic Sync Store: Pocket Captures (Tier 2 LWW) & SHA-256 Blobs (Tier 3) (R88 · M5).

Architecture (No heavy CRDT bloat):
- Tier 1: Append-only + Tombstone Vector Ink (`ReadingInkStore`, Lamport watermark).
- Tier 2: Field-level Lamport LWW Mind-Map (`ReadingMindMapStore`) & Pocket
  Photo-Inbox / Web-Clipper Captures (this module).
- Tier 3: SHA-256 Content-Addressed Immutable Media Blobs (this module) — zero
  duplicate uploads, magic-byte verified, path-traversal impossible.
"""

from __future__ import annotations

from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass, replace
from functools import wraps
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time
from typing import Any, Literal, Sequence
from urllib.parse import urlparse
import uuid

from deeptutor.services.path_service import get_path_service
from deeptutor.services.practice.sync_identity import card_maps, record_conflict, resolve_card
from deeptutor.services.storage.sqlite_conn import connect_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry, adopt_chat_database

CaptureKind = Literal["photo", "web_clip", "quick_note"]
VALID_CAPTURE_KINDS: frozenset[str] = frozenset({"photo", "web_clip", "quick_note"})

SYNC_DB_FILENAME = "deterministic_sync.sqlite3"
BLOBS_DIRNAME = "sync_blobs"
MAX_BLOB_BYTES = 12 * 1024 * 1024  # 12 MB cap for photos / scanned pages
MAX_CAPTURE_BATCH = 200
MAX_CLIENT_LAMPORT_SKEW = 10_000

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_WRITE_LOCK = threading.Lock()

_MAGIC_MIME_EXT: tuple[tuple[bytes, str, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"%PDF-", "application/pdf", ".pdf"),
)


def detect_allowed_blob_type(raw: bytes) -> tuple[str, str]:
    """Validate magic bytes and return ``(mime_type, ext)`` or raise ``ValueError``."""
    if not raw or len(raw) > MAX_BLOB_BYTES:
        raise ValueError(f"Blob size must be between 1 byte and {MAX_BLOB_BYTES // (1024 * 1024)} MB.")
    for magic, mime, ext in _MAGIC_MIME_EXT:
        if raw.startswith(magic):
            return mime, ext
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp", ".webp"
    raise ValueError("Unsupported media blob format; PNG, JPEG, WebP, or PDF is required.")


def validate_safe_http_url(raw_url: str) -> str:
    """Allow empty string or strictly ``http://`` / ``https://`` URLs (blocks ``javascript:``/``data:``)."""
    cleaned = str(raw_url or "").strip()[:2048]
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Web-clipper URL must use http:// or https:// with a valid host.")
    return cleaned


def parse_valid_undone_at(raw: Any) -> float | None:
    """Return the finite positive undo timestamp, or None for an unavailable value."""
    import math as _math

    if not isinstance(raw, (int, float, str)) or isinstance(raw, bool):
        return None
    if isinstance(raw, str) and not raw.strip():
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if not _math.isfinite(val) or val <= 0.0:
        return None
    return val


def validate_sha256_hex(digest: str) -> str:
    cleaned = str(digest or "").strip().lower()
    if not _SHA256_HEX_RE.match(cleaned):
        raise ValueError("Invalid SHA-256 digest format.")
    return cleaned


class SyncStreamReadError(RuntimeError):
    """A failed read is retryable and must never be acknowledged as EOF."""


def _read_stream(function):
    @wraps(function)
    def checked(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except SyncStreamReadError:
            raise
        except (sqlite3.Error, OSError, RuntimeError, ValueError, TypeError,
                OverflowError, IndexError, KeyError) as exc:
            raise SyncStreamReadError(f"Cannot read {function.__name__}. Retry sync.") from exc

    return checked


def _tags(value):
    tags = json.loads(value)
    if not isinstance(tags, list):
        raise ValueError("Invalid paper tags")
    return tags


def _review_outcome(value):
    if not isinstance(value, str) or not isinstance(json.loads(value), dict):
        raise ValueError("Invalid review outcome")
    return value


def current_sync_scope(user_id: str, workspace_id: str) -> dict[str, str]:
    from deeptutor.services.auth import AUTH_ENABLED

    return {
        "auth_mode": "authenticated" if AUTH_ENABLED else "local",
        "owner_id": user_id,
        "workspace_id": workspace_id,
    }


def check_sync_scope(declared, actual):
    if declared is None:
        return  # Older clients did not label their batches.
    if not isinstance(declared, dict):
        raise PermissionError("Invalid Pocket scope")
    owner = declared.get("owner_id", declared.get("user_id"))
    if (declared.get("auth_mode") != actual["auth_mode"]
            or owner != actual["owner_id"] or declared.get("user_id", owner) != owner
            or declared.get("workspace_id") != actual["workspace_id"]):
        raise PermissionError("Pocket scope changed. Return to the original account and workspace.")


def capture_batch_key(payload):
    values = [payload.get(name) for name in ("idempotency_key", "batch_id")]
    if any(v is not None and (not isinstance(v, str) or len(v) > 160) for v in values):
        raise ValueError("Invalid capture batch key")
    keys = {v.strip() for v in values if v and v.strip()}
    if len(keys) > 1:
        raise ValueError("Conflicting capture batch keys")
    return next(iter(keys), "")


def capture_retry_metadata(items, key):
    safe = bool(key) or all(str(item.get("id") or "").strip() for item in items)
    return {"retry_safe": True} if safe else {
        "retry_safe": False,
        "retry_warning": "Retry may create duplicates. Supply stable IDs or an idempotency_key.",
    }


def _deletion_id(cid, logical, updated):
    return hashlib.sha256(json.dumps([cid, logical, updated]).encode()).hexdigest()


def _version_digest(payload):
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _tie_decision(conn, kind, key, prior, incoming, result):
    """Return (incoming wins, publish a new decision) for an equal source revision."""
    left, right = _version_digest(prior), _version_digest(incoming)
    if left == right:
        result["status"] = "duplicate"
        return False, False
    # Prefer a confirmed retraction to an older client's missing warning.
    def rank(row, digest):
        return (bool(row.get("is_retracted")), row.get("retraction_checked_at", 0),
                bool(row.get("doi")), bool(row.get("arxiv_id")), digest)

    won = rank(incoming, right) > rank(prior, left)
    before = conn.total_changes
    conflict = record_conflict(conn, kind, key, "equal_version", prior if won else incoming,
                               right if won else left)
    result.update(status="conflict_won" if won else "conflict_lost", conflict=conflict)
    return won, conn.total_changes != before


def capture_feedback(results):
    return {"item_results": results, "conflicts": [r["conflict"] for r in results if "conflict" in r]}


@dataclass(frozen=True, slots=True)
class PocketCaptureRecord:
    id: str
    kind: CaptureKind
    title: str
    content: str
    source_url: str
    blob_sha256: str
    blob_mime: str
    material_id: str
    locator: int
    tags: list[str]
    device_id: str
    created_at: int
    updated_at: int
    lamport_ts: int
    deleted: bool = False
    delete_version: str = ""
    restore_of: str = ""

    def to_wire(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "content": self.content,
            "source_url": self.source_url,
            "blob_sha256": self.blob_sha256,
            "blob_mime": self.blob_mime,
            "material_id": self.material_id,
            "locator": self.locator,
            "tags": self.tags,
            "device_id": self.device_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "lamport_ts": self.lamport_ts,
            "deleted": self.deleted,
            **({"delete_version": self.delete_version} if self.delete_version else {}),
            **({"restore_of": self.restore_of} if self.restore_of else {}),
        }


class DeterministicSyncStore:
    """Workspace-scoped SQLite WAL + SHA-256 content-addressed blob store."""

    def __init__(
        self,
        *,
        db_path: Path | None = None,
        blobs_dir: Path | None = None,
    ) -> None:
        legacy = None
        if db_path is None or blobs_dir is None:
            paths = get_path_service()
            data_dir = paths.get_user_root()
            if db_path is None:
                db_path = data_dir / "chat_history.db"
                adopt_chat_database(paths, db_path)
                legacy = data_dir / SYNC_DB_FILENAME
            if blobs_dir is None:
                blobs_dir = data_dir / BLOBS_DIRNAME
        self.db_path = Path(db_path)
        self.blobs_dir = Path(blobs_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.blobs_dir.mkdir(parents=True, exist_ok=True)
        SQLiteStoreRegistry.initialize(
            self.db_path,
            "deterministic_sync",
            1,
            self._init_schema,
            legacy=legacy,
            tables=("sync_blobs", "pocket_captures", "sync_paper_meta"),
        )

    def _connect(self) -> sqlite3.Connection:
        return connect_sqlite(self.db_path, timeout=10.0, row_factory=sqlite3.Row)

    def _init_schema(self) -> None:
        with _WRITE_LOCK, closing(self._connect()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sync_blobs (
                    sha256 TEXT PRIMARY KEY,
                    mime TEXT NOT NULL,
                    ext TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pocket_captures (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL DEFAULT 'quick_note',
                    title TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    source_url TEXT NOT NULL DEFAULT '',
                    blob_sha256 TEXT NOT NULL DEFAULT '',
                    blob_mime TEXT NOT NULL DEFAULT '',
                    material_id TEXT NOT NULL DEFAULT '',
                    locator INTEGER NOT NULL DEFAULT 0,
                    tags_csv TEXT NOT NULL DEFAULT '',
                    device_id TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    lamport_ts INTEGER NOT NULL,
                    deleted INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_pocket_captures_lamport
                    ON pocket_captures (deleted, lamport_ts DESC);

                CREATE TABLE IF NOT EXISTS sync_paper_meta (
                    material_id TEXT PRIMARY KEY,
                    verdict TEXT NOT NULL DEFAULT 'unread',
                    pass_stage INTEGER NOT NULL DEFAULT 0,
                    citekey TEXT NOT NULL DEFAULT '',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    doi TEXT NOT NULL DEFAULT '',
                    arxiv_id TEXT NOT NULL DEFAULT '',
                    is_retracted INTEGER NOT NULL DEFAULT 0,
                    retraction_notice TEXT NOT NULL DEFAULT '',
                    retraction_checked_at REAL NOT NULL DEFAULT 0,
                    integrity_status TEXT NOT NULL DEFAULT 'unverified',
                    updated_at INTEGER NOT NULL,
                    lamport_ts INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sync_paper_meta_lamport
                    ON sync_paper_meta (lamport_ts DESC);
                """
            )
            # BUG-03: Idempotent schema upgrade for pre-existing sync DBs missing retraction/ID columns
            cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(sync_paper_meta)").fetchall()
            }
            for col_name, col_ddl in (
                ("doi", "TEXT NOT NULL DEFAULT ''"),
                ("arxiv_id", "TEXT NOT NULL DEFAULT ''"),
                ("is_retracted", "INTEGER NOT NULL DEFAULT 0"),
                ("retraction_notice", "TEXT NOT NULL DEFAULT ''"),
                ("retraction_checked_at", "REAL NOT NULL DEFAULT 0"),
                ("integrity_status", "TEXT NOT NULL DEFAULT 'unverified'"),
            ):
                if col_name not in cols:
                    conn.execute(f"ALTER TABLE sync_paper_meta ADD COLUMN {col_name} {col_ddl}")  # nosec B608 - fixed allowlist DDL
            conn.commit()

    def _next_lamport_unlocked(self, conn: sqlite3.Connection) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(lamport_ts), 0) AS mx FROM pocket_captures"
        ).fetchone()
        return int(row["mx"] if row else 0) + 1

    # ── Tier 3: SHA-256 Content-Addressed Immutable Blobs ────────────────────

    @contextmanager
    def write_transaction(self, connection=None, *, db_path=None):
        if connection is not None:
            if not connection.in_transaction:
                raise RuntimeError("Sync import requires an active transaction")
            yield connection
            return
        with (
            _WRITE_LOCK,
            closing(
                connect_sqlite(db_path, timeout=8.0, row_factory=sqlite3.Row)
                if db_path is not None
                else self._connect()
            ) as conn,
        ):
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.rollback()
                raise
            else:
                conn.commit()

    def _blob_path(self, sha256: str, ext: str) -> Path:
        clean_hex = validate_sha256_hex(sha256)
        subdir = self.blobs_dir / clean_hex[:2]
        subdir.mkdir(parents=True, exist_ok=True)
        return subdir / f"{clean_hex}{ext}"

    def put_blob(
        self, raw: bytes, *, connection: sqlite3.Connection | None = None
    ) -> dict[str, Any]:
        mime, ext = detect_allowed_blob_type(raw)
        digest = hashlib.sha256(raw).hexdigest()
        target = self._blob_path(digest, ext)
        now_ms = int(time.time() * 1000)

        with self.write_transaction(connection) as conn:
            existing = conn.execute(
                "SELECT sha256, mime, ext, size_bytes FROM sync_blobs WHERE sha256 = ?",
                (digest,),
            ).fetchone()
            if existing is not None and target.is_file():
                return {
                    "sha256": digest,
                    "mime": str(existing["mime"]),
                    "size_bytes": int(existing["size_bytes"]),
                    "deduplicated": True,
                }

            # Atomic write into content-addressed path (zero partial reads).
            fd, tmp_name = tempfile.mkstemp(prefix=".blob-", dir=str(target.parent))
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(raw)
                os.replace(tmp_name, target)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise

            conn.execute(
                """
                INSERT INTO sync_blobs (sha256, mime, ext, size_bytes, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(sha256) DO NOTHING
                """,
                (digest, mime, ext, len(raw), now_ms),
            )
        return {
            "sha256": digest,
            "mime": mime,
            "size_bytes": len(raw),
            "deduplicated": False,
        }

    def get_blob(self, sha256: str) -> tuple[bytes, str] | None:
        digest = validate_sha256_hex(sha256)
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT mime, ext FROM sync_blobs WHERE sha256 = ?",
                (digest,),
            ).fetchone()
        if row is None:
            return None
        path = self._blob_path(digest, str(row["ext"]))
        try:
            return path.read_bytes(), str(row["mime"])
        except FileNotFoundError:
            return None

    def has_blob(self, sha256: str) -> dict[str, Any] | None:
        digest = validate_sha256_hex(sha256)
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT sha256, mime, ext, size_bytes FROM sync_blobs WHERE sha256 = ?",
                (digest,),
            ).fetchone()
        if row is None:
            return None
        path = self._blob_path(digest, str(row["ext"]))
        if not path.is_file():
            return None
        return {
            "sha256": digest,
            "mime": str(row["mime"]),
            "size_bytes": int(row["size_bytes"]),
        }

    def blob_stats(self) -> dict[str, int]:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(size_bytes), 0) AS total_bytes FROM sync_blobs"
            ).fetchone()
            return {
                "blob_count": int(row["cnt"] if row else 0),
                "total_bytes": int(row["total_bytes"] if row else 0),
            }

    # ── Tier 2: Pocket Photo-Inbox & Web-Clipper Captures (Lamport LWW) ─────

    @staticmethod
    def _capture_columns(conn):
        cols = {r[1] for r in conn.execute("PRAGMA table_info(pocket_captures)")}
        if "source_lamport" not in cols:
            conn.execute("ALTER TABLE pocket_captures ADD COLUMN source_lamport INTEGER")
        if "delete_version" not in cols:
            conn.execute("ALTER TABLE pocket_captures ADD COLUMN delete_version TEXT")
        if "restore_of" not in cols:
            conn.execute("ALTER TABLE pocket_captures ADD COLUMN restore_of TEXT")

    @staticmethod
    def _row_to_capture(row: sqlite3.Row) -> PocketCaptureRecord:
        tags_raw = str(row["tags_csv"] or "").strip()
        tags = [t for t in tags_raw.split(",") if t] if tags_raw else []
        return PocketCaptureRecord(
            id=str(row["id"]),
            kind=str(row["kind"]),  # type: ignore[arg-type]
            title=str(row["title"] or ""),
            content=str(row["content"] or ""),
            source_url=str(row["source_url"] or ""),
            blob_sha256=str(row["blob_sha256"] or ""),
            blob_mime=str(row["blob_mime"] or ""),
            material_id=str(row["material_id"] or ""),
            locator=int(row["locator"] or 0),
            tags=tags,
            device_id=str(row["device_id"] or ""),
            created_at=int(row["created_at"]),
            updated_at=int(row["updated_at"]),
            lamport_ts=int(row["lamport_ts"]),
            deleted=bool(row["deleted"]),
            delete_version=(
                (row["delete_version"] if "delete_version" in row.keys() else "")
                or _deletion_id(row["id"], row["lamport_ts"], row["updated_at"])
            ) if row["deleted"] else "",
            restore_of=(row["restore_of"] or "") if "restore_of" in row.keys() else "",
        )

    @_read_stream
    def list_captures(
        self,
        *,
        since_lamport: int | None = None,
        include_deleted: bool = False,
        limit: int = 100,
        allowed_material_ids: set[str] | None = None,
    ) -> tuple[list[PocketCaptureRecord], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_deleted and since_lamport is None:
            clauses.append("deleted = 0")
        if since_lamport is not None:
            clauses.append("lamport_ts > ?")
            params.append(int(since_lamport))
        if allowed_material_ids is not None:
            if allowed_material_ids:
                placeholders = ",".join("?" for _ in allowed_material_ids)
                clauses.append(f"(material_id = '' OR material_id IN ({placeholders}))")
                params.extend(sorted(allowed_material_ids))
            else:
                clauses.append("material_id = ''")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order_sql = "ORDER BY lamport_ts ASC, id ASC" if since_lamport is not None else "ORDER BY created_at DESC, id ASC"
        eff_limit = max(1, min(500, int(limit)))
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM pocket_captures
                {where_sql}
                {order_sql}
                LIMIT ?
                """,
                [*params, eff_limit],
            ).fetchall()
            if since_lamport is not None:
                # Page-level cursor: NEVER advance past unreturned records when truncated by LIMIT.
                hwm = int(rows[-1]["lamport_ts"]) if rows else max(0, int(since_lamport))
            elif len(rows) < eff_limit:
                hwm = self._next_lamport_unlocked(conn) - 1
            else:
                hwm = max((int(r["lamport_ts"]) for r in rows), default=0)
        return [self._row_to_capture(r) for r in rows], max(0, hwm)

    @_read_stream
    def export_all_captures(
        self,
        *,
        include_deleted: bool = True,
        allowed_material_ids: set[str] | None = None,
    ) -> tuple[list[PocketCaptureRecord], int]:
        """Return ALL captures ordered deterministically by (lamport_ts, id) with zero silent page truncation (H01)."""
        clauses: list[str] = []
        params: list[Any] = []
        if not include_deleted:
            clauses.append("deleted = 0")
        if allowed_material_ids is not None:
            if allowed_material_ids:
                placeholders = ",".join("?" for _ in allowed_material_ids)
                clauses.append(f"(material_id = '' OR material_id IN ({placeholders}))")
                params.extend(sorted(allowed_material_ids))
            else:
                clauses.append("material_id = ''")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM pocket_captures
                {where_sql}
                ORDER BY lamport_ts ASC, id ASC
                """,
                params,
            ).fetchall()
            hwm = max((int(r["lamport_ts"]) for r in rows), default=0)
        return [self._row_to_capture(r) for r in rows], max(0, hwm)

    @staticmethod
    def prepare_capture_batch(conn, items, key, scope):
        """Resolve positions before chunking. The receipt and writes commit together."""
        if not conn.in_transaction:
            raise RuntimeError("Capture receipts require a transaction")
        if not items:
            return [], False
        if key:
            # Existing v1 databases skip _init_schema in SQLiteStoreRegistry.
            # Install the additive receipt table inside the first keyed write.
            conn.execute(
                """CREATE TABLE IF NOT EXISTS pocket_capture_receipts (
                    scope TEXT NOT NULL,
                    batch_key TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    ids_json TEXT NOT NULL,
                    PRIMARY KEY(scope, batch_key)
                )"""
            )
            namespace = json.dumps(scope, sort_keys=True)
            fingerprint = hashlib.sha256(
                json.dumps(items, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            ).hexdigest()
            prior = conn.execute(
                "SELECT fingerprint, ids_json FROM pocket_capture_receipts WHERE scope=? AND batch_key=?",
                (namespace, key),
            ).fetchone()
            if prior:
                if prior[0] != fingerprint:
                    raise ValueError("Capture batch key already used for a different payload")
                ids = json.loads(prior[1])
                return [dict(item, id=cid) for item, cid in zip(items, ids, strict=True)], True
        ids = [str(item.get("id") or "").strip()[:96] or f"cap-{uuid.uuid4().hex}" for item in items]
        if key:
            conn.execute(
                "INSERT INTO pocket_capture_receipts(scope,batch_key,fingerprint,ids_json) VALUES(?,?,?,?)",
                (namespace, key, fingerprint, json.dumps(ids)),
            )
        return [dict(item, id=cid) for item, cid in zip(items, ids, strict=True)], False

    @staticmethod
    def capture_results(conn, scope, key, results, replay, items):
        # Preserve per-item conflict decisions even when the first response is lost.
        cols = {row[1] for row in conn.execute("PRAGMA table_info(pocket_capture_receipts)")}
        if "results_json" not in cols:
            conn.execute("ALTER TABLE pocket_capture_receipts ADD COLUMN results_json TEXT")
        pk = (json.dumps(scope, sort_keys=True), key)
        if replay:
            stored = conn.execute(
                "SELECT results_json FROM pocket_capture_receipts WHERE scope=? AND batch_key=?", pk
            ).fetchone()[0]
            return json.loads(stored) if stored else [
                {"id": item["id"], "status": "replayed"} for item in items
            ]
        conn.execute("UPDATE pocket_capture_receipts SET results_json=? WHERE scope=? AND batch_key=?",
                     (json.dumps(results), *pk))
        return results

    def create_capture(self, row, *, key, scope, authorize):
        results = []
        # Preserve fingerprints of batches acknowledged before restore support.
        row = {k: v for k, v in row.items() if k not in {"restore_of", "delete_version"} or v}
        with self.write_transaction() as conn:
            items, replay = self.prepare_capture_batch(conn, [row], key, scope)
            cid = items[0]["id"]
            authorize(self.get_capture_material_id(cid, connection=conn) or "")
            if replay:
                applied = 0
                hwm = self._next_lamport_unlocked(conn) - 1
            else:
                _, applied, hwm = self.upsert_captures(items, connection=conn, results=results)
            if key:
                results = self.capture_results(conn, scope, key, results, replay, items)
            stored = conn.execute("SELECT * FROM pocket_captures WHERE id=?", (cid,)).fetchone()
            capture = self._row_to_capture(stored).to_wire() if stored else None
        return {
            "capture": capture,
            "acked_ids": [cid],
            "applied": applied,
            "lamport_hwm": hwm,
            **capture_feedback(results),
            **capture_retry_metadata([row], key),
        }

    def upsert_captures(
        self,
        raw_items: Sequence[dict[str, Any]],
        *,
        connection: sqlite3.Connection | None = None,
        results: list | None = None,
    ) -> tuple[list[PocketCaptureRecord], int, int]:
        if len(raw_items) > MAX_CAPTURE_BATCH:
            raise ValueError(f"Capture batch exceeds limit ({MAX_CAPTURE_BATCH}).")

        now_ms = int(time.time() * 1000)
        saved: list[PocketCaptureRecord] = []
        applied = 0
        with self.write_transaction(connection) as conn:
            self._capture_columns(conn)
            next_lamport = self._next_lamport_unlocked(conn)
            for raw in raw_items:
                cid = str(raw.get("id") or "").strip()[:96] or f"cap-{uuid.uuid4().hex}"
                kind = str(raw.get("kind") or "quick_note").strip()
                if kind not in VALID_CAPTURE_KINDS:
                    raise ValueError(f"Unsupported capture kind: {kind!r}")
                source_url = validate_safe_http_url(str(raw.get("source_url") or ""))
                blob_sha = str(raw.get("blob_sha256") or "").strip().lower()
                if blob_sha:
                    blob_sha = validate_sha256_hex(blob_sha)
                client_lamport = max(0, int(raw.get("lamport_ts") or 0))
                updated_at = int(raw["updated_at"]) if raw.get("updated_at") is not None else now_ms
                created_at = int(raw["created_at"]) if raw.get("created_at") is not None else updated_at
                result = {"id": cid, "status": "applied"}
                if results is not None:
                    results.append(result)
                deleted = bool(raw.get("deleted", False))

                existing = conn.execute(
                    "SELECT * FROM pocket_captures WHERE id = ?",
                    (cid,),
                ).fetchone()
                if client_lamport > 2**63 - 1:
                    raise ValueError("Capture version exceeds SQLite integer range")
                clamped_client = min(client_lamport, next_lamport + MAX_CLIENT_LAMPORT_SKEW)
                eff_lamport = max(next_lamport, clamped_client)
                restore = str(raw.get("restore_of") or "")
                token = str(raw.get("delete_version") or "")
                if (restore and not _SHA256_HEX_RE.fullmatch(restore)) or (
                    token and not _SHA256_HEX_RE.fullmatch(token)
                ):
                    raise ValueError("Invalid deletion receipt")
                tags_raw = raw.get("tags") or []
                clean_tags = [
                    str(t).strip().replace(",", "")[:32]
                    for t in (tags_raw if isinstance(tags_raw, list) else [])
                    if str(t).strip()
                ][:10]
                rec = PocketCaptureRecord(
                    id=cid,
                    kind=kind,  # type: ignore[arg-type]
                    title=str(raw.get("title") or "").strip()[:200],
                    content=str(raw.get("content") or "").strip()[:8000],
                    source_url=source_url,
                    blob_sha256=blob_sha,
                    blob_mime=str(raw.get("blob_mime") or "").strip()[:64],
                    material_id=str(raw.get("material_id") or "").strip()[:160],
                    locator=max(0, int(raw.get("locator") or 0)),
                    tags=clean_tags,
                    device_id=str(raw.get("device_id") or "").strip()[:64],
                    created_at=created_at,
                    updated_at=updated_at,
                    lamport_ts=eff_lamport,
                    deleted=deleted,
                    delete_version=(token or _deletion_id(cid, client_lamport, updated_at)) if deleted else "",
                    restore_of="" if deleted else restore,
                )
                if existing is not None:
                    old = self._row_to_capture(existing)
                    # Submitted version and local delivery cursor have different jobs.
                    old_clock = existing["source_lamport"]
                    if old_clock is None:
                        old_clock = old.lamport_ts
                    if old.restore_of and not deleted and not restore:
                        rec = replace(rec, restore_of=old.restore_of)
                    prior = {**old.to_wire(), "lamport_ts": old_clock}
                    incoming = {**rec.to_wire(), "lamport_ts": client_lamport}
                    if old.deleted and not deleted and restore != old.delete_version:
                        result.update(status="blocked_by_delete", delete_version=old.delete_version,
                                      conflict=record_conflict(conn, "capture", cid, "deleted", incoming,
                                                               old.delete_version))
                        continue
                    restoring = old.deleted and not deleted
                    if deleted and old.restore_of == rec.delete_version:
                        result["status"] = "duplicate"
                        continue
                    if old.deleted and rec.deleted and old.delete_version == rec.delete_version:
                        # A transported copy can have another server's delivery cursor.
                        if all(prior.get(k) == v for k, v in incoming.items() if k != "lamport_ts"):
                            result["status"] = "duplicate"
                            continue
                    if raw.get("updated_at") is None and all(
                        prior.get(k) == v for k, v in incoming.items()
                        if k not in {"created_at", "updated_at", "lamport_ts", "delete_version"}
                    ):
                        result["status"] = "duplicate"
                        continue
                    if not restoring and (not deleted or old.deleted):
                        version = (client_lamport, updated_at, deleted)
                        previous = (old_clock, old.updated_at, old.deleted)
                        if client_lamport == 0 and updated_at != old.updated_at:
                            older = updated_at < old.updated_at
                        else:
                            older = version < previous
                        if older:
                            result["status"] = "stale"
                            continue
                        if version == previous:
                            won, publish = _tie_decision(conn, "capture", cid, prior, incoming, result)
                            if not won:
                                # Notify prior cursors once, even when the local value won.
                                if publish:
                                    conn.execute("UPDATE pocket_captures SET lamport_ts=? WHERE id=?",
                                                 (eff_lamport, cid))
                                    next_lamport = eff_lamport + 1
                                continue
                    if restoring:
                        result["status"] = "restored"
                    elif deleted and not old.deleted and (client_lamport, updated_at) <= (old_clock, old.updated_at):
                        result["conflict"] = record_conflict(conn, "capture", cid, "deleted", prior, rec.delete_version)
                next_lamport = eff_lamport + 1
                conn.execute(
                    """
                    INSERT INTO pocket_captures (
                        id, kind, title, content, source_url, blob_sha256, blob_mime,
                        material_id, locator, tags_csv, device_id, created_at,
                        updated_at, lamport_ts, deleted, source_lamport, delete_version, restore_of
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        kind = excluded.kind,
                        title = excluded.title,
                        content = excluded.content,
                        source_url = excluded.source_url,
                        blob_sha256 = excluded.blob_sha256,
                        blob_mime = excluded.blob_mime,
                        material_id = excluded.material_id,
                        locator = excluded.locator,
                        tags_csv = excluded.tags_csv,
                        device_id = excluded.device_id,
                        created_at = excluded.created_at,
                        source_lamport = excluded.source_lamport,
                        delete_version = excluded.delete_version,
                        restore_of = excluded.restore_of,
                        updated_at = excluded.updated_at,
                        lamport_ts = excluded.lamport_ts,
                        deleted = excluded.deleted
                    """,
                    (
                        rec.id,
                        rec.kind,
                        rec.title,
                        rec.content,
                        rec.source_url,
                        rec.blob_sha256,
                        rec.blob_mime,
                        rec.material_id,
                        rec.locator,
                        ",".join(rec.tags),
                        rec.device_id,
                        rec.created_at,
                        rec.updated_at,
                        rec.lamport_ts,
                        1 if rec.deleted else 0,
                        client_lamport, rec.delete_version, rec.restore_of,
                    ),
                )
                saved.append(rec)
                applied += 1
            hwm = self._next_lamport_unlocked(conn) - 1
        return saved, applied, max(0, hwm)

    def get_capture_material_id(self, capture_id: str, *, connection=None) -> str | None:
        cid = str(capture_id or "").strip()
        if not cid:
            return None
        with (
            nullcontext(connection) if connection is not None else closing(self._connect())
        ) as conn:
            row = conn.execute(
                "SELECT material_id FROM pocket_captures WHERE id = ?",
                (cid,),
            ).fetchone()
            return str(row[0] or "") if row else None

    def tombstone_capture(self, capture_id: str) -> tuple[bool, int]:
        cid = str(capture_id or "").strip()
        if not cid:
            return False, 0
        with self.write_transaction() as conn:
            row = conn.execute("SELECT * FROM pocket_captures WHERE id=?", (cid,)).fetchone()
            if row and row["deleted"]:
                return False, self._next_lamport_unlocked(conn) - 1
            item = self._row_to_capture(row).to_wire() if row else {"id": cid}
            item.update(deleted=True, updated_at=int(time.time() * 1000),
                        lamport_ts=self._next_lamport_unlocked(conn))
            _, applied, hwm = self.upsert_captures([item], connection=conn)
            return bool(applied), hwm

    # ── Tier 2C (R91 · RT-05): Paper Meta Lamport LWW + FSRS Revlog Idempotent Replay ──

    def upsert_paper_meta_deltas(
        self,
        items: Sequence[dict[str, Any]],
        *,
        connection: sqlite3.Connection | None = None,
        results: list | None = None,
    ) -> tuple[int, int]:
        """Lamport LWW merge for Paper Meta stream (`verdict`, `pass_stage`, `citekey`, `tags`)."""
        import json as _json

        now_ms = int(time.time() * 1000)
        applied = 0
        with self.write_transaction(connection) as conn:
            if not any(r[1] == "source_lamport" for r in conn.execute("PRAGMA table_info(sync_paper_meta)")):
                conn.execute("ALTER TABLE sync_paper_meta ADD COLUMN source_lamport INTEGER")
            row_mx = conn.execute(
                "SELECT COALESCE(MAX(lamport_ts), 0) AS mx FROM sync_paper_meta"
            ).fetchone()
            next_lamport = int(row_mx["mx"] if row_mx else 0) + 1
            for raw in items:
                mid = str(raw.get("material_id") or "").strip()[:160]
                if not mid:
                    continue
                client_l = max(0, int(raw.get("lamport_ts") or 0))
                updated_at = int(raw["updated_at"]) if raw.get("updated_at") is not None else now_ms
                existing = conn.execute(
                    """
                    SELECT *
                    FROM sync_paper_meta WHERE material_id = ?
                    """,
                    (mid,),
                ).fetchone()
                result = {"id": mid, "status": "applied"}
                if results is not None:
                    results.append(result)
                tie = False
                if existing is not None:
                    source = existing["source_lamport"]
                    ex_l = int(source if source is not None else existing["lamport_ts"])
                    ex_u = int(existing["updated_at"])
                    tie = (client_l, updated_at) == (ex_l, ex_u)
                    if not tie and ((client_l > 0 and (client_l, updated_at) < (ex_l, ex_u))
                                    or (client_l == 0 and updated_at <= ex_u)):
                        result["status"] = "stale"
                        continue
                clamped_client = min(client_l, next_lamport + MAX_CLIENT_LAMPORT_SKEW)
                eff_l = max(next_lamport, clamped_client)
                tags = raw.get("tags") if isinstance(raw.get("tags"), list) else []
                clean_tags = [str(t).strip()[:32] for t in tags if str(t).strip()][:12]
                # Compare complete submitted revisions on a tie. Inheriting
                # from the first arrival here would make its digest order-dependent.
                fallback = None if tie else existing
                # BUG-03: Preserve academic IDs and retraction alerts across devices (never wipe on legacy payload)
                doi_val = str(
                    raw.get("doi") if "doi" in raw else (fallback["doi"] if fallback else "")
                ).strip()[:200]
                arxiv_val = str(
                    raw.get("arxiv_id")
                    if "arxiv_id" in raw
                    else (fallback["arxiv_id"] if fallback else "")
                ).strip()[:80]
                if "is_retracted" in raw:
                    retracted_val = 1 if bool(raw.get("is_retracted")) else 0
                else:
                    retracted_val = int(fallback["is_retracted"] or 0) if fallback else 0
                # Guard: if an older client without retraction_checked_at sends is_retracted=False, keep confirmed retraction!
                if (
                    fallback is not None
                    and int(fallback["is_retracted"] or 0) == 1
                    and retracted_val == 0
                    and not raw.get("retraction_checked_at")
                ):
                    retracted_val = 1
                notice_val = str(
                    raw.get("retraction_notice")
                    if "retraction_notice" in raw
                    else (fallback["retraction_notice"] if fallback else "")
                ).strip()[:500]
                raw_checked = raw.get("retraction_checked_at")
                checked_at_val = float(
                    raw_checked
                    if raw_checked not in (None, "")
                    else (fallback["retraction_checked_at"] if fallback else 0.0)
                )
                status_val = str(
                    raw.get("integrity_status")
                    if raw.get("integrity_status")
                    else (
                        "retracted"
                        if retracted_val
                        else (fallback["integrity_status"] if fallback else "unverified")
                    )
                ).strip()[:32]
                if retracted_val:
                    status_val = "retracted"
                values = {
                    "material_id": mid, "verdict": str(raw.get("verdict") or "unread")[:32],
                    "pass_stage": max(0, min(3, int(raw.get("pass_stage") or 0))),
                    "citekey": str(raw.get("citekey") or "")[:64],
                    "tags_json": _json.dumps(clean_tags, ensure_ascii=False),
                    "doi": doi_val, "arxiv_id": arxiv_val, "is_retracted": retracted_val,
                    "retraction_notice": notice_val, "retraction_checked_at": checked_at_val,
                    "integrity_status": status_val, "updated_at": updated_at, "source_lamport": client_l,
                }
                if tie:
                    prior = {k: existing[k] for k in values}
                    prior["source_lamport"] = client_l
                    won, publish = _tie_decision(conn, "paper_meta", mid, prior, values, result)
                    if not won:
                        if publish:
                            conn.execute("UPDATE sync_paper_meta SET lamport_ts=? WHERE material_id=?", (eff_l, mid))
                            next_lamport = eff_l + 1
                        continue
                next_lamport = eff_l + 1
                conn.execute(
                    """
                    INSERT INTO sync_paper_meta (
                        material_id, verdict, pass_stage, citekey, tags_json,
                        doi, arxiv_id, is_retracted, retraction_notice,
                        retraction_checked_at, integrity_status, updated_at, source_lamport, lamport_ts
                    )
                    VALUES (:material_id,:verdict,:pass_stage,:citekey,:tags_json,:doi,:arxiv_id,
                            :is_retracted,:retraction_notice,:retraction_checked_at,:integrity_status,
                            :updated_at,:source_lamport,:lamport_ts)
                    ON CONFLICT(material_id) DO UPDATE SET
                        verdict = excluded.verdict,
                        pass_stage = excluded.pass_stage,
                        citekey = excluded.citekey,
                        tags_json = excluded.tags_json,
                        doi = excluded.doi,
                        arxiv_id = excluded.arxiv_id,
                        is_retracted = excluded.is_retracted,
                        retraction_notice = excluded.retraction_notice,
                        retraction_checked_at = excluded.retraction_checked_at,
                        integrity_status = excluded.integrity_status,
                        updated_at = excluded.updated_at,
                        source_lamport = excluded.source_lamport,
                        lamport_ts = excluded.lamport_ts
                    """,
                    {**values, "lamport_ts": eff_l},
                )
                applied += 1
            hwm_row = conn.execute(
                "SELECT COALESCE(MAX(lamport_ts), 0) AS mx FROM sync_paper_meta"
            ).fetchone()
            hwm = int(hwm_row["mx"] if hwm_row else 0)
        return applied, hwm

    @_read_stream
    def list_paper_meta_deltas(
        self,
        *,
        since_lamport: int = 0,
        allowed_material_ids: set[str] | None = None,
        limit: int = 200,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses = ["lamport_ts > ?"]
        params: list[Any] = [max(0, int(since_lamport or 0))]
        if allowed_material_ids is not None:
            if not allowed_material_ids:
                return [], max(0, int(since_lamport or 0))
            ph = ",".join("?" for _ in allowed_material_ids)
            clauses.append(f"material_id IN ({ph})")
            params.extend(sorted(allowed_material_ids))
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"""
                SELECT material_id, verdict, pass_stage, citekey, tags_json,
                       doi, arxiv_id, is_retracted, retraction_notice,
                       retraction_checked_at, integrity_status, updated_at, lamport_ts
                FROM sync_paper_meta
                WHERE {' AND '.join(clauses)}
                ORDER BY lamport_ts ASC
                LIMIT ?
                """,
                [*params, max(1, min(500, int(limit)))],
            ).fetchall()
            # Page-level cursor: return last returned row's lamport_ts so multi-page pulls never skip deltas.
            hwm = int(rows[-1]["lamport_ts"]) if rows else max(0, int(since_lamport or 0))
        out: list[dict[str, Any]] = []
        for r in rows:
            tags = _tags(r["tags_json"])
            out.append(
                {
                    "material_id": str(r["material_id"]),
                    "verdict": str(r["verdict"]),
                    "pass_stage": int(r["pass_stage"] or 0),
                    "citekey": str(r["citekey"] or ""),
                    "tags": tags,
                    "doi": str(r["doi"] or ""),
                    "arxiv_id": str(r["arxiv_id"] or ""),
                    "is_retracted": bool(int(r["is_retracted"] or 0)),
                    "retraction_notice": str(r["retraction_notice"] or ""),
                    "retraction_checked_at": float(r["retraction_checked_at"] or 0.0),
                    "integrity_status": str(r["integrity_status"] or "unverified"),
                    "updated_at": int(r["updated_at"]),
                    "lamport_ts": int(r["lamport_ts"]),
                }
            )
        return out, hwm

    @_read_stream
    def export_all_paper_meta(
        self,
        *,
        allowed_material_ids: set[str] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Return ALL paper-meta records ordered by (lamport_ts, material_id) without page cap truncation (H01)."""
        clauses: list[str] = []
        params: list[Any] = []
        if allowed_material_ids is not None:
            if not allowed_material_ids:
                return [], 0
            ph = ",".join("?" for _ in allowed_material_ids)
            clauses.append(f"material_id IN ({ph})")
            params.extend(sorted(allowed_material_ids))
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                f"""
                SELECT material_id, verdict, pass_stage, citekey, tags_json,
                       doi, arxiv_id, is_retracted, retraction_notice,
                       retraction_checked_at, integrity_status, updated_at, lamport_ts
                FROM sync_paper_meta
                {where_sql}
                ORDER BY lamport_ts ASC, material_id ASC
                """,
                params,
            ).fetchall()
            hwm = max((int(r["lamport_ts"]) for r in rows), default=0)
        out: list[dict[str, Any]] = []
        for r in rows:
            tags = _tags(r["tags_json"])
            out.append(
                {
                    "material_id": str(r["material_id"]),
                    "verdict": str(r["verdict"]),
                    "pass_stage": int(r["pass_stage"] or 0),
                    "citekey": str(r["citekey"] or ""),
                    "tags": tags,
                    "doi": str(r["doi"] or ""),
                    "arxiv_id": str(r["arxiv_id"] or ""),
                    "is_retracted": bool(int(r["is_retracted"] or 0)),
                    "retraction_notice": str(r["retraction_notice"] or ""),
                    "retraction_checked_at": float(r["retraction_checked_at"] or 0.0),
                    "integrity_status": str(r["integrity_status"] or "unverified"),
                    "updated_at": int(r["updated_at"] or 0),
                    "lamport_ts": int(r["lamport_ts"] or 0),
                }
            )
        return out, max(0, hwm)

    def _resolve_session_db(self, session_db_path: Path | None = None) -> Path:
        return Path(session_db_path) if session_db_path is not None else self.db_path

    @staticmethod
    def _build_entry_sync_key_maps(
        conn: sqlite3.Connection,
    ) -> tuple[dict[int, str], dict[str, int | None]]:
        """Map local SQLite ``notebook_entries.id`` <-> canonical cross-device ``sync_key``."""
        has_ne = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_ne:
            return {}, {}
        entries = conn.cursor()
        entries.row_factory = sqlite3.Row
        return card_maps(entries.execute("SELECT * FROM notebook_entries"))

    @staticmethod
    def _recompute_fsrs_states_unlocked(
        conn: sqlite3.Connection,
        affected_entry_ids: set[int],
        *,
        db_path: Path,
    ) -> None:
        """Deterministically replay FSRS-6 revlog events into ``practice_review_state``."""
        if not affected_entry_ids:
            return
        has_prs = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
        ).fetchone()
        if not has_prs:
            return
        from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS
        from deeptutor.services.practice.scheduler import schedule as fsrs_schedule

        try:
            from deeptutor.services.practice.fsrs_optimizer_local import get_active_fsrs_weights

            weights = tuple(float(w) for w in get_active_fsrs_weights(db_path))
            if len(weights) not in (19, 21):
                weights = DEFAULT_FSRS_WEIGHTS
        except Exception:
            weights = DEFAULT_FSRS_WEIGHTS

        import json as _json

        ev_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
        }
        prs_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()
        }
        has_undone_col = "undone_at" in ev_cols
        has_is_cram_col = "is_cram" in ev_cols
        has_ckpt_col = "fsrs_checkpoint_json" in prs_cols

        _high_trust_tiers = frozenset(
            {"exact", "math_verify", "sympy", "code_unit_test", "llm_strict"}
        )
        _external_l1_sources = frozenset(
            {"anki_apkg", "anki_connect", "pocket_flashcard", "pocket_lan"}
        )

        def _is_l1_meta(meta: dict[str, Any]) -> bool:
            return (
                bool(meta.get("self_report"))
                or bool(meta.get("familiar_skip"))
                or meta.get("trust_tier") == "L1_flashcard"
                or meta.get("grading_tier") == "self_report"
                or str(meta.get("source") or "") in _external_l1_sources
                or str(meta.get("review_source") or "") in _external_l1_sources
            )

        def _is_high_trust_meta(meta: dict[str, Any]) -> bool:
            if _is_l1_meta(meta):
                return False
            return (
                str(meta.get("grading_tier") or "") in _high_trust_tiers
                or str(meta.get("trust_tier") or "") in _high_trust_tiers
            )

        def _parse_ckpt(raw_val: Any) -> dict[str, Any] | None:
            if not raw_val:
                return None
            try:
                parsed_c = _json.loads(str(raw_val)) if isinstance(raw_val, str) else raw_val
            except ValueError:
                return None
            if not isinstance(parsed_c, dict):
                return None
            ts_val = parsed_c.get("as_of_ts")
            if not isinstance(ts_val, (int, float)) or not math.isfinite(float(ts_val)):
                return None
            return parsed_c

        if has_undone_col:
            conn.create_function("valid_undo", 1, parse_valid_undone_at, deterministic=True)
        for entry_id in sorted(affected_entry_ids):
            undone_clause = "AND valid_undo(undone_at) IS NULL" if has_undone_col else ""
            cram_clause = "AND COALESCE(is_cram, 0) = 0" if has_is_cram_col else ""
            raw_ev_rows = conn.execute(
                f"""
                SELECT request_id, rating, reviewed_at, outcome_json
                FROM practice_review_events
                WHERE entry_id = ? {undone_clause} {cram_clause}
                ORDER BY reviewed_at ASC, request_id ASC
                """,
                (entry_id,),
            ).fetchall()
            ev_rows: list[tuple[Any, dict[str, Any]]] = []
            max_high_trust_ts: float | None = None
            for ev in raw_ev_rows:
                raw_out = ev["outcome_json"]
                parsed_out: dict[str, Any] = {}
                is_cram_meta = False
                if raw_out:
                    try:
                        cand_out = _json.loads(str(raw_out))
                        if isinstance(cand_out, dict):
                            parsed_out = cand_out
                            if parsed_out.get("cram_only") is True or parsed_out.get("is_cram") is True:
                                is_cram_meta = True
                    except ValueError:
                        pass
                if not is_cram_meta:
                    ev_rows.append((ev, parsed_out))
                    if _is_high_trust_meta(parsed_out):
                        ht_ts = float(ev["reviewed_at"] or 0.0)
                        if max_high_trust_ts is None or ht_ts > max_high_trust_ts:
                            max_high_trust_ts = ht_ts

            existing = conn.execute(
                "SELECT * FROM practice_review_state WHERE entry_id = ?",
                (entry_id,),
            ).fetchone()
            ckpt = _parse_ckpt(existing["fsrs_checkpoint_json"]) if (existing is not None and has_ckpt_col) else None

            if ckpt is not None:
                ckpt_ts = float(ckpt["as_of_ts"])
                ckpt_req_id = str(ckpt.get("as_of_request_id") or "")
                ev_rows = [
                    (ev, meta)
                    for ev, meta in ev_rows
                    if (
                        float(ev["reviewed_at"]) > ckpt_ts
                        or (float(ev["reviewed_at"]) == ckpt_ts and str(ev["request_id"]) > ckpt_req_id)
                    )
                ]

            if max_high_trust_ts is not None:
                ev_rows = [
                    (ev, meta)
                    for ev, meta in ev_rows
                    if not (_is_l1_meta(meta) and float(ev["reviewed_at"]) <= max_high_trust_ts)
                ]

            if not ev_rows and ckpt is None:
                # Only clear state if the card actually had a non-cram review undone
                # (Patch #22: cram-only drills or unreviewed mistake rows must NOT delete state).
                has_undone_non_cram = False
                if has_undone_col:
                    undone_rows = conn.execute(
                        f"""
                        SELECT outcome_json FROM practice_review_events
                        WHERE entry_id = ? AND valid_undo(undone_at) IS NOT NULL {cram_clause}
                        """,
                        (entry_id,),
                    ).fetchall()
                    for urow in undone_rows:
                        is_cram_meta = False
                        if urow["outcome_json"]:
                            try:
                                parsed_u = _json.loads(str(urow["outcome_json"]))
                                if isinstance(parsed_u, dict) and parsed_u.get("cram_only") is True:
                                    is_cram_meta = True
                            except ValueError:
                                pass
                        if not is_cram_meta:
                            has_undone_non_cram = True
                            break
                if has_undone_non_cram:
                    conn.execute("DELETE FROM practice_review_state WHERE entry_id = ?", (entry_id,))
                continue

            suspended = int(existing["suspended"]) if existing is not None else 0
            # Compute deterministic earliest mistake timestamp from active non-superseded revlog (never wall clock)
            min_mistake_ev_ts: float | None = None
            for ev, ev_meta in ev_rows:
                ts_ev = float(ev["reviewed_at"])
                r_ev = str(ev["rating"] or "good").lower()
                if r_ev == "again" or ev_meta.get("is_mistake") is True:
                    if min_mistake_ev_ts is None or ts_ev < min_mistake_ev_ts:
                        min_mistake_ev_ts = ts_ev

            if ckpt is not None:
                ckpt_ts = float(ckpt["as_of_ts"])
                is_mistake = int(bool(ckpt.get("is_mistake")) or (min_mistake_ev_ts is not None))
                if ckpt.get("first_wrong_at") is not None:
                    first_wrong_at = float(ckpt["first_wrong_at"])
                elif min_mistake_ev_ts is not None:
                    first_wrong_at = min_mistake_ev_ts
                elif ev_rows:
                    first_wrong_at = float(ev_rows[0][0]["reviewed_at"])
                elif existing is not None and existing["first_wrong_at"] is not None:
                    first_wrong_at = float(existing["first_wrong_at"])
                else:
                    first_wrong_at = float(ckpt.get("last_review_at") or ckpt_ts)
                cur_state: dict[str, Any] = {
                    "interval_days": float(ckpt.get("interval_days") or 1.0),
                    "ease": float(ckpt.get("ease") or 2.5),
                    "stability": ckpt.get("stability"),
                    "difficulty": ckpt.get("difficulty"),
                    "card_state": str(ckpt.get("card_state") or "review"),
                    "streak": int(ckpt.get("streak") or 0),
                    "lapses": int(ckpt.get("lapses") or 0),
                    "review_count": int(ckpt.get("review_count") or 0),
                    "last_review_at": ckpt.get("last_review_at"),
                    "due_at": float(ckpt.get("due_at") or ckpt_ts),
                    "is_mistake": bool(is_mistake),
                    "version": int(ckpt.get("version") or 0),
                }
            else:
                if min_mistake_ev_ts is not None:
                    first_wrong_at = min_mistake_ev_ts
                elif ev_rows:
                    first_wrong_at = float(ev_rows[0][0]["reviewed_at"])
                else:
                    first_wrong_at = 0.0
                is_mistake = 1 if min_mistake_ev_ts is not None else 0
                cur_state = {
                    "interval_days": 1.0,
                    "ease": 2.5,
                    "stability": None,
                    "difficulty": None,
                    "card_state": "new",
                    "streak": 0,
                    "lapses": 0,
                    "review_count": 0,
                    "last_review_at": None,
                    "is_mistake": bool(is_mistake),
                    "version": 0,
                }

            # Replay the active immutable revlog through the canonical FSRS-6 state machine,
            # preserving self_report, confidence, desired_retention, mistake & high-trust firewall semantics.
            for ev, ev_meta in ev_rows:
                ts = float(ev["reviewed_at"])
                ev_self_report = _is_l1_meta(ev_meta)
                if ev_self_report and max_high_trust_ts is not None and ts <= max_high_trust_ts:
                    continue
                rating = str(ev["rating"] or "good").lower()
                if rating not in {"again", "hard", "good", "easy"}:
                    rating = "good"
                ev_conf = ev_meta.get("confidence")
                if ev_conf == "sure":
                    ev_conf = "certain"
                elif ev_conf not in {"guess", "unsure", "certain"}:
                    ev_conf = None
                eff_ret_raw = ev_meta.get("effective_retention")
                sched_kwargs: dict[str, Any] = {
                    "confidence": ev_conf,
                    "self_report": ev_self_report,
                    "weights": weights,
                }
                if isinstance(eff_ret_raw, (int, float)) and 0.70 <= float(eff_ret_raw) <= 0.99:
                    sched_kwargs["desired_retention"] = float(eff_ret_raw)
                if rating == "again" or ev_meta.get("is_mistake") is True:
                    is_mistake = 1
                    cur_state["is_mistake"] = True
                cur_state = fsrs_schedule(
                    cur_state,
                    rating,  # type: ignore[arg-type]
                    ts,
                    **sched_kwargs,
                )

            next_version = max(1, int(cur_state.get("review_count") or 0))

            # Replay local unrevoked FIRe implicit credits applied after the latest explicit review
            # without polluting the cross-device authoritative explicit revlog.
            has_fire_state_cols = {
                "effective_anchor_at",
                "last_explicit_stability",
                "consecutive_implicit_count",
            } <= prs_cols
            last_explicit_ts = float(cur_state.get("last_review_at") or 0.0)
            eff_anchor_val = cur_state.get("effective_anchor_at")
            last_exp_stab_val = cur_state.get("last_explicit_stability")
            imp_count_val = int(cur_state.get("consecutive_implicit_count") or 0)
            has_fire_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_implicit_credit_events'"
            ).fetchone()
            if has_fire_tbl:
                fire_cols = {
                    str(r[1])
                    for r in conn.execute("PRAGMA table_info(practice_implicit_credit_events)").fetchall()
                }
                if {"new_due_at", "new_effective_anchor_at", "new_stability", "new_implicit_count", "revoked_at"} <= fire_cols:
                    imp_rows = conn.execute(
                        """
                        SELECT new_due_at, new_effective_anchor_at, new_stability, new_implicit_count, credited_at
                        FROM practice_implicit_credit_events
                        WHERE target_entry_id = ? AND revoked_at IS NULL AND credited_at >= ?
                        ORDER BY credited_at ASC, id ASC
                        """,
                        (entry_id, last_explicit_ts),
                    ).fetchall()
                    for imp in imp_rows:
                        if imp["new_due_at"] is not None:
                            cur_state["due_at"] = max(float(cur_state["due_at"]), float(imp["new_due_at"]))
                        if imp["new_effective_anchor_at"] is not None:
                            eff_anchor_val = float(imp["new_effective_anchor_at"])
                        if imp["new_stability"] is not None:
                            cur_state["stability"] = float(imp["new_stability"])
                        if imp["new_implicit_count"] is not None:
                            imp_count_val = int(imp["new_implicit_count"])

            last_rev_out = (
                float(cur_state["last_review_at"])
                if cur_state.get("last_review_at") is not None
                else None
            )
            if has_fire_state_cols:
                conn.execute(
                    """
                    INSERT INTO practice_review_state (
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                        ease, stability, difficulty, card_state, streak, lapses,
                        review_count, last_review_at, version, suspended,
                        effective_anchor_at, last_explicit_stability, consecutive_implicit_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        is_mistake = excluded.is_mistake,
                        first_wrong_at = excluded.first_wrong_at,
                        due_at = excluded.due_at,
                        interval_days = excluded.interval_days,
                        ease = excluded.ease,
                        stability = excluded.stability,
                        difficulty = excluded.difficulty,
                        card_state = excluded.card_state,
                        streak = excluded.streak,
                        lapses = excluded.lapses,
                        review_count = excluded.review_count,
                        last_review_at = excluded.last_review_at,
                        version = excluded.version,
                        effective_anchor_at = excluded.effective_anchor_at,
                        last_explicit_stability = excluded.last_explicit_stability,
                        consecutive_implicit_count = excluded.consecutive_implicit_count
                    """,
                    (
                        entry_id,
                        is_mistake,
                        first_wrong_at,
                        float(cur_state["due_at"]),
                        float(cur_state["interval_days"]),
                        float(cur_state["ease"]),
                        float(cur_state["stability"]) if cur_state.get("stability") is not None else None,
                        float(cur_state["difficulty"]) if cur_state.get("difficulty") is not None else None,
                        str(cur_state.get("card_state") or "review"),
                        int(cur_state["streak"]),
                        int(cur_state["lapses"]),
                        int(cur_state["review_count"]),
                        last_rev_out,
                        next_version,
                        suspended,
                        eff_anchor_val,
                        last_exp_stab_val,
                        imp_count_val,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO practice_review_state (
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                        ease, stability, difficulty, card_state, streak, lapses,
                        review_count, last_review_at, version, suspended
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        is_mistake = excluded.is_mistake,
                        first_wrong_at = excluded.first_wrong_at,
                        due_at = excluded.due_at,
                        interval_days = excluded.interval_days,
                        ease = excluded.ease,
                        stability = excluded.stability,
                        difficulty = excluded.difficulty,
                        card_state = excluded.card_state,
                        streak = excluded.streak,
                        lapses = excluded.lapses,
                        review_count = excluded.review_count,
                        last_review_at = excluded.last_review_at,
                        version = excluded.version
                    """,
                    (
                        entry_id,
                        is_mistake,
                        first_wrong_at,
                        float(cur_state["due_at"]),
                        float(cur_state["interval_days"]),
                        float(cur_state["ease"]),
                        float(cur_state["stability"]) if cur_state.get("stability") is not None else None,
                        float(cur_state["difficulty"]) if cur_state.get("difficulty") is not None else None,
                        str(cur_state.get("card_state") or "review"),
                        int(cur_state["streak"]),
                        int(cur_state["lapses"]),
                        int(cur_state["review_count"]),
                        last_rev_out,
                        next_version,
                        suspended,
                    ),
                )

    @_read_stream
    def pull_fsrs_revlog_deltas(
        self,
        *,
        since_reviewed_at: float = 0.0,
        since_seq: int | None = None,
        limit: int = 300,
        session_db_path: Path | None = None,
        allowed_material_ids: set[str] | None = None,
        require_existing: bool = False,
    ) -> tuple[list[dict[str, Any]], int | float]:
        """Scan one durable sequence or the legacy timestamp cursor with unsplit ties."""
        from deeptutor.services.practice.storage import ensure_review_sequence

        cursor = int(since_seq) if since_seq is not None else float(since_reviewed_at or 0)
        allowed_material_ids = self._review_material_scope(allowed_material_ids)
        db_path = self._resolve_session_db(session_db_path)
        try:
            db_path.stat()
        except FileNotFoundError:
            if require_existing:
                raise SyncStreamReadError("Review database disappeared during export. Retry sync.")
            return [], cursor
        with closing(connect_sqlite(db_path, timeout=5.0, row_factory=sqlite3.Row)) as conn:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
            ).fetchone()
            if not exists:
                if require_existing:
                    raise SyncStreamReadError("Review table disappeared during export. Retry sync.")
                return [], cursor
            ensure_review_sequence(conn)
            conn.execute("BEGIN")
            ev_cols = {
                str(r[1])
                for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
            }
            conn.create_function("valid_undo", 1, parse_valid_undone_at, deterministic=True)
            ts_expr = "MAX(e.reviewed_at, COALESCE(valid_undo(e.undone_at), e.reviewed_at))"
            has_nb = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                ).fetchone()
            )
            nb_has_mid = (
                has_nb
                and "material_id"
                in {str(r[1]) for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
            )
            id_to_key, _ = self._build_entry_sync_key_maps(conn)
            eff_limit = max(1, min(1000, int(limit)))
            scope, params = self._notebook_scope(conn, allowed_material_ids)
            if allowed_material_ids is not None and not nb_has_mid:
                return [], cursor
            mat_join = "JOIN notebook_entries n ON n.id = e.entry_id" if nb_has_mid else ""
            extra = "".join(
                ", e." + column if column in ev_cols else ", 0 AS " + column
                for column in ("hint_level_used", "answer_revealed")
            )
            if since_seq is not None:
                # A legacy high row may have been deleted before migration.
                # A cursor beyond this database's durable clock must rescan.
                high = conn.execute("SELECT high_water FROM practice_review_clock WHERE id=1").fetchone()
                if high is None:
                    raise SyncStreamReadError("Review clock missing. Retry sync.")
                if since_seq > high[0]:
                    if require_existing:
                        raise SyncStreamReadError("Review clock regressed during export. Retry sync.")
                    since_seq = 0
                raw_rows = conn.execute(
                    f"""
                    SELECT e.sync_seq AS server_seq, ({ts_expr}) AS effective_ts,
                           e.request_id, e.entry_id, e.rating, e.answer, e.reviewed_at,
                           e.outcome_json, e.undone_at{extra}
                    FROM practice_review_events e
                    {mat_join}
                    WHERE {scope} AND e.sync_seq > ?
                    ORDER BY e.sync_seq ASC
                    LIMIT ?
                    """,  # nosec B608
                    (*params, max(0, int(since_seq)), eff_limit),
                ).fetchall()
                rows = raw_rows
                hwm = int(rows[-1]["server_seq"]) if rows else max(0, int(since_seq))
            else:
                raw_rows = list(
                    conn.execute(
                        f"""
                        SELECT e.sync_seq AS server_seq, ({ts_expr}) AS effective_ts,
                               e.request_id, e.entry_id, e.rating, e.answer, e.reviewed_at,
                               e.outcome_json, e.undone_at{extra}
                        FROM practice_review_events e
                        {mat_join}
                        WHERE {scope} AND ({ts_expr}) > ?
                        ORDER BY ({ts_expr}) ASC, e.sync_seq ASC
                        LIMIT ?
                        """,  # nosec B608
                        (*params, float(since_reviewed_at or 0.0), eff_limit),
                    ).fetchall()
                )
                rows = raw_rows
                # M14: Never split a same-timestamp tie across pages when using legacy `since_reviewed_at` cursor.
                if len(rows) == eff_limit:
                    boundary_ts = float(rows[-1]["effective_ts"])
                    boundary_seq = int(rows[-1]["server_seq"])
                    tie_rows = conn.execute(
                        f"""
                        SELECT e.sync_seq AS server_seq, ({ts_expr}) AS effective_ts,
                               e.request_id, e.entry_id, e.rating, e.answer, e.reviewed_at,
                               e.outcome_json, e.undone_at{extra}
                        FROM practice_review_events e
                        {mat_join}
                        WHERE {scope} AND ({ts_expr}) = ? AND e.sync_seq > ?
                        ORDER BY e.sync_seq ASC
                        """,  # nosec B608
                        (*params, boundary_ts, boundary_seq),
                    ).fetchall()
                    if tie_rows:
                        rows.extend(tie_rows)
                hwm = float(rows[-1]["effective_ts"]) if rows else float(since_reviewed_at or 0.0)
        return [
            {
                "server_seq": int(r["server_seq"]),
                "request_id": str(r["request_id"]),
                "entry_id": int(r["entry_id"]),
                "sync_key": id_to_key.get(int(r["entry_id"]), ""),
                "rating": str(r["rating"]),
                "hint_level_used": int(r["hint_level_used"] or 0),
                "answer_revealed": int(r["answer_revealed"] or 0),
                "answer": str(r["answer"] or ""),
                "reviewed_at": float(r["reviewed_at"]),
                "outcome_json": _review_outcome(r["outcome_json"]),
                "undone_at": parse_valid_undone_at(r["undone_at"]),
            }
            for r in rows
        ], hwm

    @staticmethod
    def _review_material_scope(requested):
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids

        assigned = assigned_reading_material_ids()
        if assigned is None:
            return requested
        return assigned if requested is None else assigned.intersection(requested)

    @staticmethod
    def _notebook_scope(conn, allowed_material_ids):
        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql
        from deeptutor.services.practice.material_scope import material_predicate

        if allowed_material_ids is None:
            return "1", []
        columns = {r[1] for r in conn.execute("PRAGMA table_info(notebook_entries)")}
        if {"material_id", "origin_type", "origin_ref"}.issubset(columns):
            return notebook_entry_acl_sql(allowed_material_ids, alias="n", leading_and=False)
        if "material_id" in columns:
            predicate, params = material_predicate("n.material_id", allowed_material_ids)
            return "n.id IS NOT NULL AND (" + predicate + ")", params
        return "0", []

    @classmethod
    def preflight_review_events(cls, events, *, connection, allowed_material_ids=None):
        """Resolve receipt owners and source access before changing any stream."""
        if not events:
            return
        allowed_material_ids = cls._review_material_scope(allowed_material_ids)
        conn = connection
        id_to_key, key_to_id = cls._build_entry_sync_key_maps(conn)
        visible = None
        if allowed_material_ids is not None and id_to_key:
            predicate, params = cls._notebook_scope(conn, allowed_material_ids)
            visible = {
                int(row[0])
                for row in conn.execute(
                    # Only the notebook grant predicate varies. Material and entry IDs are bound parameters.
                    f"SELECT n.id FROM notebook_entries n WHERE {predicate}",  # nosec B608
                    params,
                )
            }
        has_reviews = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
        ).fetchone()
        stored = {}
        if has_reviews:
            receipts = [str(event.get("request_id") or "").strip()[:120] for event in events]
            stored = dict(
                conn.execute(
                    """SELECT request_id,entry_id FROM practice_review_events
                WHERE request_id IN (SELECT value FROM json_each(?))""",
                    (json.dumps(receipts),),
                )
            )
        owners = {}
        for event in events:
            receipt = str(event.get("request_id") or "").strip()[:120]
            if not receipt:
                continue
            key = str(event.get("sync_key") or "").strip()
            if key:
                entry_id = resolve_card(key_to_id, key)
            else:
                try:
                    entry_id = int(event.get("entry_id"))
                except (TypeError, ValueError, OverflowError):
                    entry_id = None
                key = id_to_key.get(entry_id, "")
            if visible is not None and entry_id in id_to_key and entry_id not in visible:
                raise PermissionError("Cannot import a review outside the assigned materials")
            if receipt in stored and visible is not None and stored[receipt] not in visible:
                raise PermissionError("The review belongs to an unassigned material")
            owner = (key, entry_id)
            if receipt in owners and owners[receipt] != owner:
                raise ValueError("Review receipt belongs to a different card")
            owners[receipt] = owner
            if receipt in stored and (entry_id not in id_to_key or stored[receipt] != entry_id):
                raise ValueError("Review receipt belongs to a different card")

    def replay_fsrs_revlog_idempotent(
        self,
        events: Sequence[dict[str, Any]],
        *,
        session_db_path: Path | None = None,
        connection: sqlite3.Connection | None = None,
        allowed_material_ids: set[str] | None = None,
    ) -> tuple[int, list[str]]:
        """Idempotently merge incoming FSRS revlog rows by ``request_id`` (incl. ``undone_at`` & ``sync_seq``), enforce ACL,
        recompute ``practice_review_state`` via FSRS-6, and return ``acked`` ONLY after commit."""
        if not events:
            return 0, []
        if connection is None and any(event.get("scope") is not None for event in events):
            from deeptutor.multi_user.context import current_account_id
            from deeptutor.services.workspace.context import current_workspace_id

            actual = current_sync_scope(current_account_id(), current_workspace_id())
            for event in events:
                check_sync_scope(event.get("scope"), actual)
        db_path = self._resolve_session_db(session_db_path)
        if connection is None and (not db_path or not db_path.is_file()):
            return 0, []
        applied = 0
        pending_acked: list[str] = []
        affected_entries: set[int] = set()
        valid_ratings = {"again", "hard", "good", "easy"}
        try:
            with self.write_transaction(connection, db_path=db_path) as conn:
                conn.row_factory = sqlite3.Row
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
                ).fetchone()
                if not exists:
                    return 0, []
                from deeptutor.services.practice.storage import ensure_review_sequence

                ensure_review_sequence(conn)
                ev_cols = {
                    str(r[1])
                    for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
                }
                id_to_key, key_to_id = self._build_entry_sync_key_maps(conn)
                existing_entry_ids = set(id_to_key.keys())
                self.preflight_review_events(
                    events, connection=conn, allowed_material_ids=allowed_material_ids
                )

                for ev in events:
                    req_id = str(ev.get("request_id") or "").strip()[:120]
                    rating = str(ev.get("rating") or "").strip().lower()
                    if not req_id or rating not in valid_ratings:
                        continue
                    skey = str(ev.get("sync_key") or "").strip()
                    resolved_entry_id: int | None = None
                    if skey:
                        resolved_entry_id = resolve_card(key_to_id, skey)
                    elif ev.get("entry_id") is not None:
                        try:
                            candidate_id = int(ev.get("entry_id"))
                        except (TypeError, ValueError):
                            candidate_id = None
                        if candidate_id is not None and candidate_id in existing_entry_ids:
                            resolved_entry_id = candidate_id
                    if resolved_entry_id is None:
                        continue
                    try:
                        reviewed_at = float(ev.get("reviewed_at") or time.time())
                    except (TypeError, ValueError):
                        continue
                    undone_at = parse_valid_undone_at(ev.get("undone_at"))
                    outcome_str = str(ev.get("outcome_json") or "{}")
                    parsed_ev_meta = json.loads(outcome_str)
                    if not isinstance(parsed_ev_meta, dict):
                        raise ValueError("Invalid review outcome")
                    ev_is_cram = 1 if (ev.get("is_cram") or parsed_ev_meta.get("cram_only") is True) else 0
                    ev_run_id = str(
                        ev.get("session_run_id") or parsed_ev_meta.get("session_run_id") or ""
                    )[:80]
                    ev_mc_code = str(
                        ev.get("misconception_code") or parsed_ev_meta.get("misconception_code") or ""
                    )[:64]

                    prev_row = conn.execute(
                        "SELECT entry_id, undone_at, outcome_json FROM practice_review_events WHERE request_id = ?",
                        (req_id,),
                    ).fetchone()
                    if prev_row and prev_row["entry_id"] != resolved_entry_id:
                        raise ValueError("Review receipt belongs to a different card")
                    if prev_row is None:
                        cur = conn.execute(
                            """
                            INSERT OR IGNORE INTO practice_review_events
                                (request_id, entry_id, rating, answer, reviewed_at, outcome_json, undone_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                req_id,
                                resolved_entry_id,
                                rating,
                                str(ev.get("answer") or "")[:2000],
                                reviewed_at,
                                outcome_str,
                                undone_at,
                            ),
                        )
                        pending_acked.append(req_id)
                        if cur.rowcount > 0:
                            applied += 1
                            if not ev_is_cram:
                                affected_entries.add(resolved_entry_id)
                            if {"hint_level_used", "answer_revealed"} <= ev_cols:
                                conn.execute(
                                    "UPDATE practice_review_events SET hint_level_used=?, answer_revealed=? WHERE request_id=?",
                                    (
                                        int(ev.get("hint_level_used") or 0),
                                        int(bool(ev.get("answer_revealed"))),
                                        req_id,
                                    ),
                                )
                            if {"is_cram", "session_run_id", "misconception_code"} <= ev_cols:
                                conn.execute(
                                    "UPDATE practice_review_events SET is_cram=?, session_run_id=?, misconception_code=? WHERE request_id=?",
                                    (ev_is_cram, ev_run_id, ev_mc_code, req_id),
                                )
                    else:
                        pending_acked.append(req_id)
                        if (
                            undone_at is not None
                            and parse_valid_undone_at(prev_row["undone_at"]) is None
                        ):
                            conn.execute(
                                "UPDATE practice_review_events SET undone_at = ? WHERE request_id = ? AND entry_id = ?",
                                (undone_at, req_id, resolved_entry_id),
                            )
                            applied += 1
                            prev_is_cram = bool(ev_is_cram)
                            if not prev_is_cram and prev_row["outcome_json"]:
                                try:
                                    p_prev = json.loads(str(prev_row["outcome_json"]))
                                    if isinstance(p_prev, dict) and p_prev.get("cram_only") is True:
                                        prev_is_cram = True
                                except ValueError:
                                    pass
                            if not prev_is_cram:
                                affected_entries.add(resolved_entry_id)

                if affected_entries:
                    self._recompute_fsrs_states_unlocked(
                        conn,
                        affected_entries,
                        db_path=db_path,
                    )
        except PermissionError:
            raise
        except (sqlite3.OperationalError, OSError, RuntimeError):
            if connection is not None:
                raise
            return 0, []
        # Only ack request_ids AFTER the SQLite transaction has durably committed!
        return applied, pending_acked
