"""Persistent File Library — reusable file storage across conversations (issue #1437).

Architecture
------------
Files are stored on disk under a library root (default:
``data/user/workspace/library/files``).  The SQLite database tracks metadata:
id (UUID), sha256, filename, mime_type, size_bytes, library_path (relative
to root), created_at, updated_at, is_deleted, deleted_at.

Deduplication: content is identified by SHA-256.  When ``add_file`` is called,
we compute the hash of the incoming bytes and check if an active (non-deleted)
entry with that hash already exists.  If so, we return the existing entry
without storing a duplicate file on disk.

Soft delete: ``delete_file`` sets ``is_deleted=1`` and records
``deleted_at``.  The file on disk is NOT removed — it can be restored.
``hard_delete_file`` first requires soft-delete, then permanently removes
both the database row and the file from disk.

Listing and search both return only non-deleted entries.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import hashlib
import logging
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Iterator
import uuid

from deeptutor.services.path_service import get_path_service
from deeptutor.services.storage.sqlite_conn import connect_sqlite

logger = logging.getLogger(__name__)

# Default subpath under the user root for library files
_LIBRARY_FILES_SUBDIR = ("workspace", "library", "files")
_LIBRARY_DB_SUBDIR = ("workspace", "library")
# Bound the lock table independently of the number of documents. Hot hits
# on unrelated digests can stream their verification without a SQLite writer.
_DIGEST_LOCKS = tuple(threading.Lock() for _ in range(256))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Schema migrations
# ---------------------------------------------------------------------------

_SCHEMA_VERSION = 1

_MIGRATIONS: list[tuple[int, str]] = [
    # (version, sql)
]


def _current_schema_version(conn) -> int:
    try:
        row = conn.execute("PRAGMA user_version").fetchone()
        return row[0] if row else 0
    except Exception:
        return 0


def _run_migrations(conn) -> None:
    version = _current_schema_version(conn)
    if version > _SCHEMA_VERSION:
        raise RuntimeError(f"File library schema {version} requires a newer DeepTutor version")
    for target_version, sql in _MIGRATIONS:
        if target_version <= version:
            continue
        conn.executescript(sql)
    conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")


# ---------------------------------------------------------------------------
# FileLibraryStore
# ---------------------------------------------------------------------------


class FileLibraryContentConflict(ValueError):
    """Restoring an entry would duplicate another active content hash."""


class FileLibraryStore:
    """Persistent file library store.

    Stores file metadata in a SQLite database and files on disk under a
    configurable root directory.

    Parameters
    ----------
    db_path : Path
        Path to the SQLite database file.
    root : Path, optional
        Root directory for stored files.  Defaults to
        ``data/user/workspace/library/files`` under the path service root.
    """

    def __init__(self, db_path: Path, root: Path | None = None) -> None:
        if root is None:
            root = get_path_service().get_user_root().joinpath(*_LIBRARY_FILES_SUBDIR).resolve()
        self._root = root
        self._db_path = db_path
        self._init_db()

    # ------------------------------------------------------------------
    # Database helpers
    # ------------------------------------------------------------------

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:

        conn = connect_sqlite(self._db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.create_function(
            "unicode_casefold",
            1,
            lambda value: value.casefold() if isinstance(value, str) else value,
            deterministic=True,
        )
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:

        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS library_files (
                    id TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL DEFAULT '',
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    library_path TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    is_deleted INTEGER NOT NULL DEFAULT 0,
                    deleted_at REAL
                )
                """
            )
            # A plain index isn't enough to prevent duplicate active rows for
            # the same content — enforce it at the DB layer too (belt and
            # suspenders alongside the write transaction in _add_file_sync).
            conn.execute("DROP INDEX IF EXISTS idx_library_sha256")
            try:
                conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_library_sha256_active "
                    "ON library_files(sha256) WHERE is_deleted = 0"
                )
            except sqlite3.IntegrityError:
                logger.warning(
                    "Could not create unique active-sha256 index on %s: "
                    "duplicate active rows already exist",
                    self._db_path,
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_library_is_deleted ON library_files(is_deleted)"
            )
            conn.commit()

    # ------------------------------------------------------------------
    # File I/O helpers
    # ------------------------------------------------------------------

    def _file_path(self, library_path: str) -> Path:
        """Return the absolute Path for a relative library_path."""
        path = self._root / library_path
        if path.is_symlink() or not path.resolve().is_relative_to(self._root.resolve()):
            raise ValueError("Invalid file library path")
        return path.resolve()

    def _ensure_root(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)

    def _write_file(self, library_path: str, data: bytes) -> None:
        target = self._file_path(library_path)
        self._ensure_root()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{uuid.uuid4().hex}.tmp")
        try:
            with tmp.open("xb") as fh:
                if fh.write(data) != len(data):
                    raise OSError("Incomplete library file write")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

    def _delete_file(self, library_path: str) -> None:
        target = self._file_path(library_path)
        if target.exists():
            try:
                target.unlink()
            except OSError as exc:
                logger.warning("failed to delete library file %s: %s", target, exc)
            # Try to remove now-empty parent dirs up to (but not including) root
            try:
                for parent in target.parents:
                    if parent == self._root or not parent.is_relative_to(self._root):
                        break
                    if parent.is_dir() and not any(parent.iterdir()):
                        parent.rmdir()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Public API — add / get / delete
    # ------------------------------------------------------------------

    async def add_file(
        self,
        *,
        data: bytes,
        filename: str,
        mime_type: str = "",
    ) -> dict[str, Any]:
        """Add a file to the library, deduplicating by content hash.

        If an active entry with the same SHA-256 already exists, returns that
        entry without storing a duplicate.  Otherwise stores the file on disk
        and creates a new database entry.
        """
        return await asyncio.to_thread(self._add_file_sync, data, filename, mime_type)

    def _add_file_sync(
        self,
        data: bytes,
        filename: str,
        mime_type: str,
    ) -> dict[str, Any]:
        sha = _sha256(data)
        new_path = None
        try:
            # Serialize lookup, verification and repair across store instances
            # and processes, including the case where no row exists yet.
            with _DIGEST_LOCKS[int(sha[:2], 16)], self._connect() as conn:
                hit = conn.execute(
                    "SELECT * FROM library_files WHERE sha256 = ? AND is_deleted = 0",
                    (sha,),
                ).fetchone()
                if (
                    hit is not None
                    and hit["size_bytes"] == len(data)
                    and self._matches(self._file_path(hit["library_path"]), len(data), sha)
                ):
                    return self._row_to_entry(dict(hit))

                # Re-read under the writer lock. Another process may have
                # inserted or repaired the entity during our initial read.
                conn.execute("BEGIN IMMEDIATE")
                existing = conn.execute(
                    "SELECT * FROM library_files WHERE sha256 = ? AND is_deleted = 0",
                    (sha,),
                ).fetchone()
                if existing is not None:
                    row = dict(existing)
                    path = self._file_path(row["library_path"])
                    if not self._matches(path, len(data), sha):
                        self._write_file(row["library_path"], data)
                    if row["size_bytes"] != len(data):
                        conn.execute(
                            "UPDATE library_files SET size_bytes=? WHERE id=?",
                            (len(data), row["id"]),
                        )
                        row["size_bytes"] = len(data)
                    return self._row_to_entry(row)

                file_id = str(uuid.uuid4())
                new_path = f"{file_id}{Path(filename).suffix}"
                self._write_file(new_path, data)
                now = time.time()
                conn.execute(
                    """
                    INSERT INTO library_files
                        (id, sha256, filename, mime_type, size_bytes, library_path,
                         created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (file_id, sha, filename, mime_type, len(data), new_path, now, now),
                )
                row = conn.execute("SELECT * FROM library_files WHERE id=?", (file_id,)).fetchone()
                conn.commit()
                return self._row_to_entry(dict(row))
        except BaseException:
            if new_path is not None:
                self._discard_unreferenced(new_path)
            raise

    @staticmethod
    def _matches(path: Path, size: int, digest: str) -> bool:
        try:
            if path.stat().st_size != size:
                return False
            with path.open("rb") as stream:
                return hashlib.file_digest(stream, "sha256").hexdigest() == digest
        except FileNotFoundError:
            return False

    def _discard_unreferenced(self, library_path: str) -> None:
        # A COMMIT can succeed before its acknowledgement fails. Check on
        # a fresh transaction after closing the writer, including deleted rows.
        try:
            with self._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if not conn.execute(
                    "SELECT 1 FROM library_files WHERE library_path=?", (library_path,)
                ).fetchone():
                    self._delete_file(library_path)
        except Exception:
            logger.exception("Could not establish library file ownership for %s", library_path)

    async def get_file(self, file_id: str) -> dict[str, Any] | None:
        """Return the entry for *file_id*, or None if not found."""
        return await asyncio.to_thread(self._get_file_sync, file_id)

    def _get_file_sync(self, file_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM library_files WHERE id = ?",
                (file_id,),
            ).fetchone()
            if row is None:
                return None
            return self._row_to_entry(dict(row))

    async def delete_file(self, file_id: str) -> bool:
        """Soft-delete a library entry (sets is_deleted=1)."""
        return await asyncio.to_thread(self._delete_file_sync, file_id)

    def _delete_file_sync(self, file_id: str) -> bool:
        now = time.time()
        with self._connect() as conn:
            # Idempotent: return True whether the file was freshly deleted or already deleted.
            exists = conn.execute("SELECT 1 FROM library_files WHERE id = ?", (file_id,)).fetchone()
            if exists is None:
                return False
            conn.execute(
                "UPDATE library_files SET is_deleted = 1, deleted_at = ?, updated_at = ? WHERE id = ? AND is_deleted = 0",
                (now, now, file_id),
            )
            conn.commit()
            return True

    async def hard_delete_file(self, file_id: str) -> bool:
        """Permanently delete — only succeeds for already-soft-deleted entries."""
        return await asyncio.to_thread(self._hard_delete_file_sync, file_id)

    def _hard_delete_file_sync(self, file_id: str) -> bool:
        with self._connect() as conn:
            # Must be soft-deleted first
            row = conn.execute(
                "SELECT library_path FROM library_files WHERE id = ? AND is_deleted = 1",
                (file_id,),
            ).fetchone()
            if row is None:
                return False

            library_path = row["library_path"]

            # Delete from DB
            conn.execute("DELETE FROM library_files WHERE id = ?", (file_id,))
            conn.commit()

        # Delete file from disk (outside the with-block so we don't hold the conn)
        self._delete_file(library_path)
        return True

    async def restore_file(self, file_id: str) -> bool:
        """Restore a soft-deleted entry (clears is_deleted)."""
        return await asyncio.to_thread(self._restore_file_sync, file_id)

    def _restore_file_sync(self, file_id: str) -> bool:
        now = time.time()
        with self._connect() as conn:
            # Idempotent: return True if the file exists (whether already active or restored).
            exists = conn.execute("SELECT 1 FROM library_files WHERE id = ?", (file_id,)).fetchone()
            if exists is None:
                return False
            try:
                conn.execute(
                    "UPDATE library_files SET is_deleted = 0, deleted_at = NULL, updated_at = ? WHERE id = ? AND is_deleted = 1",
                    (now, file_id),
                )
            except sqlite3.IntegrityError as exc:
                if exc.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                    duplicate = conn.execute(
                        "SELECT 1 FROM library_files WHERE is_deleted = 0 AND id != ? "
                        "AND sha256 = (SELECT sha256 FROM library_files WHERE id = ?)",
                        (file_id, file_id),
                    ).fetchone()
                    if duplicate is not None:
                        raise FileLibraryContentConflict(
                            "A file with the same content is already active in your library."
                        ) from exc
                raise
            conn.commit()
            return True

    # ------------------------------------------------------------------
    # Listing and search
    # ------------------------------------------------------------------

    async def list_files(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """List active library entries, newest first."""
        return await asyncio.to_thread(self._list_files_sync, limit, offset)

    def _list_files_sync(self, limit: int, offset: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM library_files
                WHERE is_deleted = 0
                ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
            return [self._row_to_entry(dict(row)) for row in rows]

    async def search_files(self, query: str) -> list[dict[str, Any]]:
        """Search library entries by filename (case-insensitive substring)."""
        return await asyncio.to_thread(self._search_files_sync, query.strip())

    def _search_files_sync(self, query: str) -> list[dict[str, Any]]:
        if not query:
            return []
        # Escape LIKE metacharacters so '_' and '%' in the query match
        # literally (substring search), not as single-char / any-run wildcards.
        escaped = query.casefold().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM library_files
                WHERE is_deleted = 0 AND unicode_casefold(filename) LIKE ? ESCAPE '\\'
                ORDER BY created_at DESC, id DESC
                """,
                (pattern,),
            ).fetchall()
            return [self._row_to_entry(dict(row)) for row in rows]

    # ------------------------------------------------------------------
    # Path resolution
    # ------------------------------------------------------------------

    def resolve_path(self, file_id: str) -> Path | None:
        """Return the absolute Path to the stored file, or None if not found / deleted."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT library_path FROM library_files WHERE id = ? AND is_deleted = 0",
                (file_id,),
            ).fetchone()
            if row is None:
                return None
            path = self._file_path(row["library_path"])
            if not path.is_file():
                return None
            return path

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_entry(row: dict[str, Any]) -> dict[str, Any]:
        """Convert a sqlite3.Row dict to a clean entry dict."""
        return {
            "id": row["id"],
            "sha256": row["sha256"],
            "filename": row["filename"],
            "mime_type": row["mime_type"],
            "size_bytes": row["size_bytes"],
            "library_path": row["library_path"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "is_deleted": bool(row["is_deleted"]),
            "deleted_at": row["deleted_at"],
        }


# ---------------------------------------------------------------------------
# Process-wide singleton
# ---------------------------------------------------------------------------

_instances: dict[str, FileLibraryStore] = {}


def get_file_library_store() -> FileLibraryStore:
    """Return the FileLibraryStore singleton scoped to the current user.

    ``get_path_service().get_user_root()`` is resolved on every call (it is
    request-scoped via a contextvar — see ``deeptutor.multi_user.paths``) and
    the instance cache is keyed by that resolved root, mirroring
    ``get_attachment_store`` in ``attachment_store.py``. Caching under a
    constant key here would pin every user to whichever user's request
    happened to populate the cache first.
    """
    user_root = get_path_service().get_user_root()
    key = str(user_root)
    if key not in _instances:
        db_dir = user_root.joinpath(*_LIBRARY_DB_SUBDIR)
        db_dir.mkdir(parents=True, exist_ok=True)
        db_path = db_dir / "library.db"
        root = user_root.joinpath(*_LIBRARY_FILES_SUBDIR).resolve()
        _instances[key] = FileLibraryStore(db_path=db_path, root=root)
    return _instances[key]


def reset_file_library_store() -> None:
    """Clear the process-wide singleton (for testing)."""
    _instances.clear()
