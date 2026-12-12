"""Connection management and initialization entrypoint for SQLiteSessionStore."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Any

from deeptutor.services.storage.sqlite_conn import connect_sqlite
from deeptutor.utils.secret_files import ensure_private_directory, ensure_private_file

from .common import _migration_lock


_READ_FN_NAMES = frozenset({"read"})
_READ_FN_PREFIXES = (
    "_get_",
    "_list_",
    "_find_",
    "_search_",
    "_has_",
    "_pending_",
    "_best_",
    "_reading_quiz_reward_totals",
    "_question_bank_stats",
    "_submission_turn",
)


def _is_read_callable(fn: Any) -> bool:
    name = getattr(fn, "__name__", "")
    return name in _READ_FN_NAMES or name.startswith(_READ_FN_PREFIXES)


class SQLiteConnectionMixin:
    """Provide SQLite connections, write serialization lock with concurrent WAL reads, and store initialization."""

    def __init__(self, db_path: Path | None = None) -> None:
        import deeptutor.services.session.sqlite_store as _pkg

        path_service = _pkg.get_path_service()
        self.db_path = db_path or path_service.get_chat_history_db()
        ensure_private_directory(self.db_path.parent)
        self._migrate_legacy_db(path_service)
        self._write_lock = asyncio.Lock()
        self._lock = self._write_lock
        with _migration_lock(self.db_path):
            self._initialize()
        ensure_private_file(self.db_path)

    async def _run_read(self, fn, *args):
        return await asyncio.to_thread(fn, *args)

    async def _run_write(self, fn, *args):
        async with self._write_lock:
            return await asyncio.to_thread(fn, *args)

    async def _run(self, fn, *args, write: bool | None = None):
        is_write = (not _is_read_callable(fn)) if write is None else bool(write)
        if is_write:
            async with self._write_lock:
                return await asyncio.to_thread(fn, *args)
        return await asyncio.to_thread(fn, *args)

    @contextmanager
    def _connect(self, *, pooled: bool = True) -> Iterator[sqlite3.Connection]:
        # sqlite3.Connection's own context manager commits/rolls back but does
        # NOT close the connection — so naked `with open_sqlite(...)` leaks
        # one FD per call until GC. Wrap it so each call site gets both
        # transaction semantics and deterministic close. The inner `with conn`
        # commits on clean exit and rolls back on exception, so call sites do
        # NOT need an explicit conn.commit() (any remaining ones are no-ops).
        conn = connect_sqlite(self.db_path, timeout=30.0, row_factory=sqlite3.Row, pooled=pooled)
        try:
            with conn:
                yield conn
        finally:
            conn.close()
