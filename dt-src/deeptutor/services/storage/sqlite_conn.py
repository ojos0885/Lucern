"""Consistent SQLite settings, thread-local pooling, WAL cap, cloud-sync safety, and read-only schema enforcement (ADR-A2)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
import os
from os import PathLike
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit
import weakref

DEFAULT_JOURNAL_SIZE_LIMIT_BYTES = 64 * 1024 * 1024
DEFAULT_MMAP_SIZE_BYTES = 134_217_728  # 128 MiB
CLOUD_SYNC_PATHS_ENV = "LUCERN_CLOUD_SYNC_PATHS"
READONLY_SCHEMA_MODE_ENV = "DEEPTUTOR_READONLY_SCHEMA_MODE"
SQLITE_POOL_ENV = "LUCERN_SQLITE_POOL"
SQLITE_MMAP_SIZE_ENV = "LUCERN_SQLITE_MMAP_SIZE"
_MAX_IDLE_PER_THREAD = 16

# Capture original sqlite3.connect at import time so monkeypatching in lifetime tests
# (e.g. test_catalog_connection_lifetime.py) bypasses pooling deterministically.
_ORIGINAL_SQLITE_CONNECT = sqlite3.connect


def _busy(error: sqlite3.OperationalError) -> bool:
    return getattr(error, "sqlite_errorcode", 0) & 0xFF in (
        sqlite3.SQLITE_BUSY,
        sqlite3.SQLITE_LOCKED,
    )


def _set_journal(
    conn: sqlite3.Connection,
    mode: str,
    timeout: float,
    *,
    restore_busy_timeout: bool = True,
) -> None:
    deadline = time.monotonic() + max(0.0, timeout)
    # SQLite can decline to invoke its busy handler during a shared-to-exclusive
    # journal upgrade, and Windows SQLite busy_timeout overshoots small timeouts.
    # Retry within the caller's deadline using busy_timeout=0.
    original_timeout: int | None = None
    if restore_busy_timeout:
        original_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        conn.execute("PRAGMA busy_timeout=0")
    try:
        while True:
            try:
                if conn.execute("PRAGMA journal_mode").fetchone()[0].upper() != mode:
                    conn.execute("PRAGMA journal_mode=" + mode).fetchone()
                return
            except sqlite3.OperationalError as error:
                remaining = deadline - time.monotonic()
                if not _busy(error) or remaining <= 0:
                    raise
                time.sleep(min(0.01, remaining))
    finally:
        if restore_busy_timeout and original_timeout is not None:
            conn.execute(f"PRAGMA busy_timeout={original_timeout}")


def is_readonly_schema_mode() -> bool:
    return os.environ.get(READONLY_SCHEMA_MODE_ENV, "").strip() == "1"


def _extract_fs_path(database: str | PathLike[str], *, uri: bool) -> Path | None:
    raw = str(database)
    if raw == ":memory:" or (uri and "mode=memory" in raw):
        return None
    epoch = _PATH_CACHE_EPOCH
    now = time.monotonic()
    with _RESOLVED_PATH_LOCK:
        cached = _RESOLVED_PATH_CACHE.get(raw)
        if cached is not None and cached[1] == epoch and now < cached[2]:
            return cached[0]
    if uri and raw.startswith("file:"):
        parsed = urlsplit(raw)
        fs_path = unquote(parsed.path)
        if os.name == "nt" and fs_path.startswith("/") and len(fs_path) >= 3 and fs_path[2] == ":":
            fs_path = fs_path[1:]
        candidate = Path(fs_path)
    else:
        candidate = Path(raw)
    try:
        resolved = candidate.resolve()
    except OSError:
        try:
            resolved = Path(os.path.abspath(candidate))
        except OSError:
            return None
    with _RESOLVED_PATH_LOCK:
        if len(_RESOLVED_PATH_CACHE) > 1024:
            _RESOLVED_PATH_CACHE.clear()
        _RESOLVED_PATH_CACHE[raw] = (resolved, _PATH_CACHE_EPOCH, time.monotonic() + 2.0)
    return resolved


def _cloud_sync_roots() -> tuple[Path, ...]:
    raw = os.environ.get(CLOUD_SYNC_PATHS_ENV, "").strip()
    if not raw:
        return ()
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            return ()
    except ValueError:
        parsed = [item.strip() for item in raw.split(os.pathsep) if item.strip()]
    roots: list[Path] = []
    for item in parsed:
        if isinstance(item, str) and item.strip():
            try:
                roots.append(Path(item).resolve())
            except OSError:
                continue
    return tuple(roots)


def _is_in_cloud_sync_path(database: str | PathLike[str], *, uri: bool) -> bool:
    roots = _cloud_sync_roots()
    if not roots:
        return False
    resolved = _extract_fs_path(database, uri=uri)
    if resolved is None:
        return False
    for root in roots:
        try:
            if resolved == root or resolved.is_relative_to(root):
                return True
        except ValueError:
            continue
    return False


def _is_critical_resource_level() -> bool:
    try:
        from deeptutor.runtime.resource_guard import get_resource_guard

        return get_resource_guard().level == "CRITICAL"
    except Exception:
        return False


def _cache_size_pragma() -> int:
    if _is_critical_resource_level():
        return -2000
    return -16000


def _mmap_size_pragma(*, effective_wal: bool) -> int:
    override = os.environ.get(SQLITE_MMAP_SIZE_ENV, "").strip()
    if override:
        try:
            return max(0, int(override))
        except ValueError:
            pass
    if not effective_wal or _is_critical_resource_level():
        return 0
    return DEFAULT_MMAP_SIZE_BYTES


def _to_readonly_uri(database: str | PathLike[str], *, uri: bool) -> tuple[str, bool]:
    raw = str(database)
    if raw == ":memory:" or (uri and "mode=memory" in raw):
        return raw, uri
    if uri:
        if "mode=ro" in raw:
            return raw, True
        sep = "&" if "?" in raw else "?"
        return f"{raw}{sep}mode=ro", True
    return Path(raw).resolve().as_uri() + "?mode=ro", True


def _stat_identity(path: Path) -> tuple[int, int]:
    try:
        st = path.stat()
        return int(st.st_dev), int(st.st_ino)
    except OSError:
        return 0, 0


class _ThreadPoolState:
    def __init__(self) -> None:
        self.idle: dict[tuple[str, bool, int, int], _PoolEntry] = {}
        self.stat_cache: dict[tuple[str, bool], tuple[int, int, int, float]] = {}

    def __del__(self) -> None:
        if sys.is_finalizing() or not getattr(self, "idle", None):
            return
        with _POOL_REGISTRY_LOCK:
            # A global drain may already have claimed a handle while this
            # bucket was being finalized (and its weak reference cleared).
            try:
                entries = [
                    entry for entry in self.idle.values() if _POOL_REGISTRY.get(id(entry)) is entry
                ]
                self.idle.clear()
            except Exception:
                return
            for entry in entries:
                _POOL_REGISTRY.pop(id(entry), None)
                entry.retired = True
        try:
            _close_raw_entries(entries, checkpoint=True)
        except Exception:
            # A worker finalizer has no caller to report checkpoint failure to.
            pass


@dataclass
class _PoolEntry:
    key: tuple[str, bool, int, int]
    path_str: str
    readonly: bool
    raw_conn: sqlite3.Connection
    epoch: int
    owner_tid: int
    bucket_ref: weakref.ref[_ThreadPoolState]
    checked_out: bool = False
    retired: bool = False
    busy_timeout_ms: int = 15000
    journal_size_limit_bytes: int = DEFAULT_JOURNAL_SIZE_LIMIT_BYTES
    cache_size_pragma: int = -16000
    mmap_size_pragma: int = DEFAULT_MMAP_SIZE_BYTES


_POOL_EPOCH: int = 0
_PATH_CACHE_EPOCH: int = 0
# A registry allocation can run cyclic GC inline. Both the thread bucket
# and a leaked lease unregister in __del__ on that same thread.
_POOL_REGISTRY_LOCK = threading.RLock()
_POOL_REGISTRY: dict[int, _PoolEntry] = {}
_THREAD_LOCAL = threading.local()
_RESOLVED_PATH_LOCK = threading.Lock()
_RESOLVED_PATH_CACHE: dict[str, tuple[Path, int, float]] = {}


def pool_cache_epoch() -> int:
    return _PATH_CACHE_EPOCH


def _get_thread_bucket() -> _ThreadPoolState:
    bucket = getattr(_THREAD_LOCAL, "state", None)
    if bucket is None:
        bucket = _ThreadPoolState()
        _THREAD_LOCAL.state = bucket
    return bucket


def _path_matches_prefix(entry_path_str: str, prefix_resolved: Path) -> bool:
    entry_path = Path(entry_path_str)
    if entry_path == prefix_resolved:
        return True
    try:
        return entry_path.is_relative_to(prefix_resolved)
    except ValueError:
        return False


def _close_raw_entry(entry: _PoolEntry, *, checkpoint: bool) -> None:
    try:
        if checkpoint and not entry.readonly:
            try:
                entry.raw_conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
            except sqlite3.Error:
                pass
    finally:
        try:
            entry.raw_conn.close()
        except sqlite3.Error:
            pass


def _close_raw_entries(entries: list[_PoolEntry], *, checkpoint: bool) -> None:
    # All of these entries have already been removed from the registry. If
    # one fails, nobody else can come back to close the remaining handles.
    failure = None
    for entry in entries:
        try:
            _close_raw_entry(entry, checkpoint=checkpoint)
        except BaseException as exc:
            if failure is None:
                failure = exc
    if failure is not None:
        raise failure


def _discard_lease(entry: _PoolEntry) -> None:
    with _POOL_REGISTRY_LOCK:
        bucket = entry.bucket_ref()
        if bucket is not None and bucket.idle.get(entry.key) is entry:
            del bucket.idle[entry.key]
        entry.checked_out = False
        entry.retired = True
        _POOL_REGISTRY.pop(id(entry), None)
    _close_raw_entry(entry, checkpoint=False)


class _PooledSqliteConnection:
    """Thread-affine proxy over a pooled sqlite3.Connection."""

    def __init__(self, entry: _PoolEntry, bucket: _ThreadPoolState) -> None:
        self._entry = entry
        self._bucket = bucket
        self._owner_tid = entry.owner_tid
        self._start_total_changes = entry.raw_conn.total_changes
        self._cursors: list[weakref.ReferenceType[sqlite3.Cursor]] = []
        self._compact_at = 32
        self._closed = False

    def _track(self, cursor: sqlite3.Cursor) -> sqlite3.Cursor:
        # Batch removal of dead references on long leases. Most statements
        # are short-lived and need neither a callback nor a dictionary.
        if isinstance(cursor, sqlite3.Cursor):
            if len(self._cursors) >= self._compact_at:
                self._cursors = [ref for ref in self._cursors if ref() is not None]
                self._compact_at = max(32, 2 * len(self._cursors))
            self._cursors.append(weakref.ref(cursor))
        else:
            # An opaque factory wrapper cannot safely share its handle.
            self._entry.retired = True
        return cursor

    def _close_cursors(self) -> None:
        # Even closing the physical connection can leave a partially stepped
        # statement pinning a WAL snapshot until its cursor is collected.
        for ref in self._cursors:
            cursor = ref()
            if cursor is None:
                continue
            try:
                sqlite3.Cursor.close(cursor)
            except sqlite3.Error:
                self._entry.retired = True
        self._cursors.clear()

    def _check_open_and_thread(self) -> sqlite3.Connection:
        if self._closed:
            raise sqlite3.ProgrammingError("Cannot operate on a closed database.")
        if threading.get_ident() != self._owner_tid:
            raise sqlite3.ProgrammingError(
                "SQLite objects created in a thread can only be used in that same thread"
            )
        return self._entry.raw_conn

    def close(self) -> None:
        if self._closed:
            return
        if threading.get_ident() != self._owner_tid:
            raise sqlite3.ProgrammingError(
                "SQLite objects created in a thread can only be used in that same thread"
            )
        self._closed = True
        try:
            self._return_to_pool()
        except BaseException:
            # A reset or even the idle-dict insertion can run out of memory.
            # Never retry cleanup on a connection already published to a peer.
            if self._entry.checked_out:
                _discard_lease(self._entry)
            raise

    def _return_to_pool(self) -> None:
        entry = self._entry
        raw = entry.raw_conn
        self._close_cursors()
        try:
            if raw.in_transaction:
                raw.rollback()
        except sqlite3.Error:
            entry.retired = True
        try:
            raw.row_factory = None
            raw.text_factory = str
            # Retire changed handles. FK toggles inside a transaction are silent
            # no-ops, so a rollback must precede every PRAGMA check.
            expected = {
                "foreign_keys": 1,
                "query_only": int(entry.readonly),
                "temp_store": 2,
                "ignore_check_constraints": 0,
                "writable_schema": 0,
                "busy_timeout": entry.busy_timeout_ms,
                "cache_size": entry.cache_size_pragma,
            }
            if not entry.readonly:
                expected.update(synchronous=1, wal_autocheckpoint=1000)
            if (
                raw.in_transaction
                or raw.isolation_level != ""
                or any(
                    raw.execute(f"PRAGMA {name}").fetchone() != (value,)
                    for name, value in expected.items()
                )
            ):
                entry.retired = True
        except sqlite3.Error:
            entry.retired = True

        # Keep exclusive ownership until all SQLite calls finish. A concurrent
        # pool drain may retire an active lease but can close an idle one.
        checkpoint_attempted = False
        if not entry.readonly and not entry.retired:
            try:
                if (raw.total_changes - self._start_total_changes) >= 100:
                    checkpoint_attempted = True
                    raw.execute("PRAGMA wal_checkpoint(PASSIVE)")
            except sqlite3.Error:
                pass

        evicted = None
        with _POOL_REGISTRY_LOCK:
            should_close = (
                entry.retired
                or entry.epoch != _POOL_EPOCH
                or sqlite3.connect is not _ORIGINAL_SQLITE_CONNECT
                or entry.key in self._bucket.idle
            )
            if should_close:
                _POOL_REGISTRY.pop(id(entry), None)
            else:
                # Checkout removes the key, so insertion order is last use.
                # Only idle handles count against this worker's cache limit.
                idle = self._bucket.idle
                idle[entry.key] = entry
                if len(idle) > _MAX_IDLE_PER_THREAD:
                    evicted = idle.pop(next(iter(idle)))
                    evicted.retired = True
                    _POOL_REGISTRY.pop(id(evicted), None)
            entry.checked_out = False

        if evicted is not None:
            _close_raw_entry(evicted, checkpoint=False)
        if should_close:
            _close_raw_entry(entry, checkpoint=not checkpoint_attempted)

    def __del__(self) -> None:
        # Avoid __getattr__ on a partially constructed wrapper. Checkout
        # still owns the physical connection until __init__ finishes.
        if self.__dict__.get("_closed", True) or sys.is_finalizing():
            return
        self._closed = True
        entry = getattr(self, "_entry", None)
        if entry is None:
            return
        try:
            try:
                self._close_cursors()
            finally:
                _discard_lease(entry)
        except Exception:
            pass

    def __enter__(self) -> _PooledSqliteConnection:
        raw = self._check_open_and_thread()
        raw.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> Any:
        raw = self._check_open_and_thread()
        return raw.__exit__(exc_type, exc_val, exc_tb)

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        raw = self._check_open_and_thread()
        return self._track(raw.execute(sql, parameters))

    def executemany(self, sql: str, seq_of_parameters: Any, /) -> sqlite3.Cursor:
        raw = self._check_open_and_thread()
        return self._track(raw.executemany(sql, seq_of_parameters))

    def executescript(self, sql_script: str, /) -> sqlite3.Cursor:
        raw = self._check_open_and_thread()
        return self._track(raw.executescript(sql_script))

    def commit(self) -> None:
        raw = self._check_open_and_thread()
        raw.commit()

    def rollback(self) -> None:
        raw = self._check_open_and_thread()
        raw.rollback()

    def cursor(self, factory: Any = None) -> sqlite3.Cursor:
        raw = self._check_open_and_thread()
        if factory is None:
            return self._track(raw.cursor())
        return self._track(raw.cursor(factory))

    def backup(self, target: Any, *args: Any, **kwargs: Any) -> None:
        raw = self._check_open_and_thread()
        if isinstance(target, _PooledSqliteConnection):
            target = target._check_open_and_thread()
        raw.backup(target, *args, **kwargs)

    def iterdump(self) -> Iterator[str]:
        raw = self._check_open_and_thread()
        return raw.iterdump()

    def create_function(self, *args: Any, **kwargs: Any) -> None:
        raw = self._check_open_and_thread()
        raw.create_function(*args, **kwargs)

    def create_aggregate(self, *args: Any, **kwargs: Any) -> None:
        raw = self._check_open_and_thread()
        raw.create_aggregate(*args, **kwargs)

    def create_window_function(self, *args: Any, **kwargs: Any) -> None:
        raw = self._check_open_and_thread()
        raw.create_window_function(*args, **kwargs)

    def create_collation(self, *args: Any, **kwargs: Any) -> None:
        raw = self._check_open_and_thread()
        raw.create_collation(*args, **kwargs)

    def set_authorizer(self, *args: Any, **kwargs: Any) -> None:
        raw = self._check_open_and_thread()
        raw.set_authorizer(*args, **kwargs)
        # These hooks belong to a single request. Keep them in force through
        # rollback, then close the handle instead of sharing callbacks or
        # previously authorized statements with the next lease.
        self._entry.retired = True

    def set_progress_handler(self, *args: Any, **kwargs: Any) -> None:
        raw = self._check_open_and_thread()
        raw.set_progress_handler(*args, **kwargs)
        self._entry.retired = True

    def set_trace_callback(self, *args: Any, **kwargs: Any) -> None:
        raw = self._check_open_and_thread()
        raw.set_trace_callback(*args, **kwargs)
        self._entry.retired = True

    def enable_load_extension(self, enabled: bool, /) -> None:
        raw = self._check_open_and_thread()
        raw.enable_load_extension(enabled)

    def load_extension(self, path: str, /, *args: Any, **kwargs: Any) -> None:
        raw = self._check_open_and_thread()
        raw.load_extension(path, *args, **kwargs)

    def interrupt(self) -> None:
        raw = self._check_open_and_thread()
        raw.interrupt()

    @property
    def in_transaction(self) -> bool:
        raw = self._check_open_and_thread()
        return raw.in_transaction

    @property
    def row_factory(self) -> Any:
        raw = self._check_open_and_thread()
        return raw.row_factory

    @row_factory.setter
    def row_factory(self, value: Any) -> None:
        raw = self._check_open_and_thread()
        raw.row_factory = value

    @property
    def isolation_level(self) -> str | None:
        raw = self._check_open_and_thread()
        return raw.isolation_level

    @isolation_level.setter
    def isolation_level(self, value: str | None) -> None:
        raw = self._check_open_and_thread()
        raw.isolation_level = value

    @property
    def text_factory(self) -> Any:
        raw = self._check_open_and_thread()
        return raw.text_factory

    @text_factory.setter
    def text_factory(self, value: Any) -> None:
        raw = self._check_open_and_thread()
        raw.text_factory = value

    @property
    def total_changes(self) -> int:
        raw = self._check_open_and_thread()
        return raw.total_changes

    def __getattr__(self, name: str) -> Any:
        raw = self._check_open_and_thread()
        return getattr(raw, name)


def close_thread_local_connections(
    path_prefix: str | PathLike[str] | None = None,
    *,
    checkpoint: bool = False,
) -> int:
    """Close idle pooled connections across all threads and retire active ones."""
    global _POOL_EPOCH, _PATH_CACHE_EPOCH
    prefix_resolved: Path | None = None
    if path_prefix is not None:
        try:
            prefix_resolved = Path(path_prefix).resolve()
        except OSError:
            prefix_resolved = Path(os.path.abspath(path_prefix))

    to_close: list[_PoolEntry] = []
    try:
        with _POOL_REGISTRY_LOCK:
            _PATH_CACHE_EPOCH += 1
            if prefix_resolved is None:
                _POOL_EPOCH += 1
            # Finalizers can retire entries while this snapshot is being drained.
            for entry_id, entry in _POOL_REGISTRY.copy().items():
                if prefix_resolved is not None and not _path_matches_prefix(
                    entry.path_str, prefix_resolved
                ):
                    continue
                if _POOL_REGISTRY.get(entry_id) is not entry:
                    continue
                entry.retired = True
                if not entry.checked_out:
                    # Reserve the close slot before giving up registry ownership.
                    to_close.append(entry)
                    _POOL_REGISTRY.pop(entry_id, None)
                    bucket = entry.bucket_ref()
                    if bucket is not None:
                        bucket.idle.pop(entry.key, None)
    finally:
        # Even path matching can fail under pressure. Already detached
        # handles must be closed after dropping the registry lock.
        _close_raw_entries(to_close, checkpoint=checkpoint)
    return len(to_close)


def checkpoint_and_close_sqlite_pool(
    path_prefix: str | PathLike[str] | None = None,
) -> int:
    """Run PASSIVE WAL checkpoint and close all matching pooled connections."""
    return close_thread_local_connections(path_prefix=path_prefix, checkpoint=True)


@contextmanager
def temporary_sqlite_directory(
    *, prefix: str | None = None, dir: str | PathLike[str] | None = None
) -> Iterator[str]:
    """Release pooled handles in this disposable directory before Windows unlinks it."""
    with tempfile.TemporaryDirectory(prefix=prefix, dir=dir) as directory:
        try:
            yield directory
        finally:
            checkpoint_and_close_sqlite_pool(directory)


def _configure_physical_connection(
    conn: sqlite3.Connection,
    *,
    readonly: bool,
    cloud_synced: bool,
    effective_wal: bool,
    effective_timeout: float,
    journal_size_limit_bytes: int,
    deadline: float,
    cache_size_val: int,
    mmap_size_val: int,
) -> None:
    busy_ms = int(max(0.0, effective_timeout) * 1000)
    if readonly:
        conn.execute(f"PRAGMA busy_timeout={busy_ms}")
        conn.execute("PRAGMA query_only=ON")
    else:
        # New sqlite3 connections start with busy_timeout=0, so avoid redundant reads/writes.
        while True:
            try:
                if int(conn.execute("PRAGMA page_count").fetchone()[0]) == 0:
                    conn.execute("PRAGMA auto_vacuum=INCREMENTAL")
                break
            except sqlite3.OperationalError as error:
                remaining = deadline - time.monotonic()
                if not _busy(error):
                    break
                if remaining <= 0:
                    raise
                time.sleep(min(0.01, remaining))
            except sqlite3.Error:
                break
        _set_journal(
            conn,
            "WAL" if effective_wal else "DELETE",
            max(0.0, deadline - time.monotonic()),
            restore_busy_timeout=False,
        )
        conn.execute(f"PRAGMA busy_timeout={busy_ms}")
        conn.execute("PRAGMA synchronous=FULL" if cloud_synced else "PRAGMA synchronous=NORMAL")
        if effective_wal:
            conn.execute("PRAGMA wal_autocheckpoint=1000")
            conn.execute(f"PRAGMA journal_size_limit={int(journal_size_limit_bytes)}")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA cache_size={cache_size_val}")
    # A zero limit must also override a nonzero SQLite build default.
    try:
        conn.execute(f"PRAGMA mmap_size={mmap_size_val}")
    except sqlite3.Error:
        pass


def connect_sqlite(
    database: str | PathLike[str],
    *,
    wal: bool = True,
    timeout: float = 15.0,
    uri: bool = False,
    check_same_thread: bool = True,
    isolation_level: str | None = "",
    row_factory: Any = None,
    journal_size_limit_bytes: int = DEFAULT_JOURNAL_SIZE_LIMIT_BYTES,
    pooled: bool = True,
) -> sqlite3.Connection:
    """Open an explicitly owned connection (or pooled thread-local handle). Prefer open_sqlite for a transaction."""
    params = parse_qs(urlsplit(str(database)).query) if uri else {}
    readonly = "ro" in params.get("mode", ()) or "1" in params.get("immutable", ())
    immutable = "1" in params.get("immutable", ())
    target: str | PathLike[str] = database
    use_uri = uri
    if not readonly and is_readonly_schema_mode():
        raw = str(database)
        if raw != ":memory:" and Path(raw).is_file():
            target, use_uri = _to_readonly_uri(database, uri=uri)
            readonly = True

    cloud_synced = not readonly and _is_in_cloud_sync_path(database, uri=uri)
    effective_timeout = max(float(timeout), 30.0) if cloud_synced else float(timeout)
    effective_wal = False if cloud_synced else bool(wal)

    resolved_path = _extract_fs_path(target, uri=use_uri)
    monkeypatched = sqlite3.connect is not _ORIGINAL_SQLITE_CONNECT
    if (monkeypatched or not effective_wal) and resolved_path is not None:
        # Evict any idle pooled handles for this DB so lifetime tests and WAL->DELETE transitions succeed cleanly.
        close_thread_local_connections(path_prefix=resolved_path, checkpoint=not monkeypatched)

    pool_enabled = (
        pooled
        and os.environ.get(SQLITE_POOL_ENV, "1").strip() != "0"
        and effective_wal
        and check_same_thread
        and isolation_level == ""
        and row_factory in (None, sqlite3.Row)
        and not monkeypatched
        and not immutable
        and resolved_path is not None
    )

    busy_ms = int(max(0.0, effective_timeout) * 1000)
    cache_size_val = _cache_size_pragma()
    mmap_size_val = _mmap_size_pragma(effective_wal=effective_wal)

    if pool_enabled and resolved_path is not None:
        path_str = str(resolved_path)
        bucket = _get_thread_bucket()
        stat_key = (path_str, readonly)
        cache_epoch = _PATH_CACHE_EPOCH
        now = time.monotonic()
        cached_stat = bucket.stat_cache.get(stat_key)
        if cached_stat is not None and cached_stat[2] == cache_epoch and now < cached_stat[3]:
            dev, ino = cached_stat[0], cached_stat[1]
        else:
            dev, ino = _stat_identity(resolved_path)
            if (dev, ino) != (0, 0):
                if len(bucket.stat_cache) > 1024:
                    bucket.stat_cache.clear()
                bucket.stat_cache[stat_key] = (dev, ino, cache_epoch, now + 1.0)
        key = (path_str, readonly, dev, ino)
        stale_entries: list[_PoolEntry] = []
        entry: _PoolEntry | None = None

        with _POOL_REGISTRY_LOCK:
            # Evict any stale-inode idle entries for the same (path, readonly) on this thread.
            for k in list(bucket.idle):
                if k[0] == path_str and k[1] == readonly and k != key:
                    stale = bucket.idle.pop(k)
                    stale.retired = True
                    _POOL_REGISTRY.pop(id(stale), None)
                    stale_entries.append(stale)

            candidate = bucket.idle.pop(key, None)
            if candidate is not None:
                # SQLite can silently ignore a mapping resize while a statement
                # is active. Reopen on policy changes, including low-memory mode.
                if (
                    candidate.retired
                    or candidate.epoch != _POOL_EPOCH
                    or candidate.mmap_size_pragma != mmap_size_val
                ):
                    candidate.retired = True
                    _POOL_REGISTRY.pop(id(candidate), None)
                    stale_entries.append(candidate)
                else:
                    candidate.checked_out = True
                    candidate.owner_tid = threading.get_ident()
                    entry = candidate

        for stale in stale_entries:
            _close_raw_entry(stale, checkpoint=False)

        if entry is not None:
            raw_conn = entry.raw_conn
            try:
                if entry.busy_timeout_ms != busy_ms:
                    raw_conn.execute(f"PRAGMA busy_timeout={busy_ms}")
                    entry.busy_timeout_ms = busy_ms
                if entry.cache_size_pragma != cache_size_val:
                    raw_conn.execute(f"PRAGMA cache_size={cache_size_val}")
                    entry.cache_size_pragma = cache_size_val
                if not readonly and entry.journal_size_limit_bytes != int(journal_size_limit_bytes):
                    raw_conn.execute(f"PRAGMA journal_size_limit={int(journal_size_limit_bytes)}")
                    entry.journal_size_limit_bytes = int(journal_size_limit_bytes)
                raw_conn.row_factory = row_factory
                return _PooledSqliteConnection(entry, bucket)  # type: ignore[return-value]
            except BaseException as exc:
                _discard_lease(entry)
                if not isinstance(exc, sqlite3.Error):
                    raise

        entry = None
        connect_kwargs: dict[str, Any] = {
            "timeout": effective_timeout,
            "uri": use_uri,
            "check_same_thread": False,
        }
        deadline = time.monotonic() + max(0.0, effective_timeout)
        raw_conn = _ORIGINAL_SQLITE_CONNECT(target, **connect_kwargs)
        try:
            _configure_physical_connection(
                raw_conn,
                readonly=readonly,
                cloud_synced=cloud_synced,
                effective_wal=effective_wal,
                effective_timeout=effective_timeout,
                journal_size_limit_bytes=journal_size_limit_bytes,
                deadline=deadline,
                cache_size_val=cache_size_val,
                mmap_size_val=mmap_size_val,
            )
            if row_factory is not None:
                raw_conn.row_factory = row_factory
            post_dev, post_ino = _stat_identity(resolved_path)
            if (post_dev, post_ino) != (0, 0):
                bucket.stat_cache[stat_key] = (
                    post_dev,
                    post_ino,
                    _PATH_CACHE_EPOCH,
                    time.monotonic() + 1.0,
                )
            final_key = (path_str, readonly, post_dev, post_ino)
            with _POOL_REGISTRY_LOCK:
                entry = _PoolEntry(
                    key=final_key,
                    path_str=path_str,
                    readonly=readonly,
                    raw_conn=raw_conn,
                    epoch=_POOL_EPOCH,
                    owner_tid=threading.get_ident(),
                    bucket_ref=weakref.ref(bucket),
                    checked_out=True,
                    busy_timeout_ms=busy_ms,
                    journal_size_limit_bytes=int(journal_size_limit_bytes),
                    cache_size_pragma=cache_size_val,
                    mmap_size_pragma=mmap_size_val,
                )
                _POOL_REGISTRY[id(entry)] = entry
            return _PooledSqliteConnection(entry, bucket)  # type: ignore[return-value]
        except BaseException:
            if entry is not None:
                _discard_lease(entry)
            else:
                try:
                    raw_conn.close()
                except sqlite3.Error:
                    pass
            raise

    connect_kwargs = {
        "timeout": effective_timeout,
        "uri": use_uri,
        "check_same_thread": check_same_thread,
    }
    if isolation_level != "":
        connect_kwargs["isolation_level"] = isolation_level

    deadline = time.monotonic() + max(0.0, effective_timeout)
    conn = sqlite3.connect(target, **connect_kwargs)
    try:
        if row_factory is not None:
            conn.row_factory = row_factory
        _configure_physical_connection(
            conn,
            readonly=readonly,
            cloud_synced=cloud_synced,
            effective_wal=effective_wal,
            effective_timeout=effective_timeout,
            journal_size_limit_bytes=journal_size_limit_bytes,
            deadline=deadline,
            cache_size_val=cache_size_val,
            mmap_size_val=mmap_size_val,
        )
        return conn
    except BaseException:
        conn.close()
        raise


@contextmanager
def open_snapshot_database(
    path: PathLike[str], *, read_only: bool, timeout: float
) -> Iterator[sqlite3.Connection]:
    """Own one handle for backup or integrity check without switching journal modes.

    Never reuse a pooled application transaction or extend a backup lock deadline.
    Writable targets may need to recover an existing journal before backup.
    """
    from contextlib import closing
    from pathlib import Path

    source = Path(path).resolve()
    readonly = read_only or (is_readonly_schema_mode() and source.is_file())
    target = source.as_uri() + "?mode=ro" if readonly else str(source)
    with closing(sqlite3.connect(target, uri=readonly, timeout=timeout)) as conn:
        if readonly:
            conn.execute("PRAGMA query_only=ON")
        yield conn


@contextmanager
def open_sqlite(database: str | PathLike[str], **options) -> Iterator[sqlite3.Connection]:
    """Commit on success, roll back on failure and close in both cases."""
    with closing(connect_sqlite(database, **options)) as conn, conn:
        yield conn
