"""First-open schema and data migration for feature tables in shared SQLite stores."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
import logging
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from threading import RLock
import time

from deeptutor.services.storage.sqlite_conn import (
    SQLITE_POOL_ENV,
    checkpoint_and_close_sqlite_pool,
    connect_sqlite,
    pool_cache_epoch,
)


# Known maximum supported lucern_store_versions per feature in this release.
SUPPORTED_STORE_VERSIONS: dict[str, int] = {
    "paper_workbench_cache": 1,
    "paper_audit": 2,
    "deterministic_sync": 1,
    "vision_ocr_cache": 1,
    "reading_outcomes": 1,
    "paper_api_cache": 1,
    "paper_graph_cache": 1,
    "paper_evidence_matrix": 1,
    "paper_matrix": 1,
    "paper_matrix_v2": 1,
    "matrix_overrides": 1,
    "lab_snapshots": 1,
    "stem_atlas_cognition": 1,
    "practice_fire_fusion": 1,
    "encoding_ladder": 2,
    "review_taxonomy": 1,
    "practice_attempt_archive": 1,
    "pdf_region_patches": 1,
    "zotero_sync": 1,
    "citation_stance": 1,
    "personal_wiki": 1,
    "reading_orbit": 1,
    "mistake_triage_v1": 1,
    "bilingual_overlay_cache": 1,
    "exam_heatmap": 1,
    "session_director": 1,
    "calc_drill": 1,
    "focus_ledger": 1,
}

def newer_store_schema(conn: sqlite3.Connection, path: Path) -> dict | None:
    """Inspect a caller-owned read-only connection, without creating or migrating tables."""
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='lucern_store_versions' COLLATE NOCASE"
    ).fetchone():
        return None
    for feature, version in conn.execute("SELECT feature, version FROM lucern_store_versions"):
        if not isinstance(feature, str) or not feature or not str(version).isdecimal():
            raise ValueError("Invalid feature version in lucern_store_versions.")
        supported = SUPPORTED_STORE_VERSIONS.get(feature, 1)
        if int(version) > supported:
            return {
                "db": str(path),
                "feature": str(feature),
                "found_version": int(version),
                "supported_version": supported,
            }
    return None


class NewerStoreSchemaError(ValueError):
    """Raised when an existing SQLite store declares a schema newer than this app supports."""

    def __init__(
        self,
        feature: str,
        found_version: int,
        supported_version: int,
        db_path: Path | str,
    ) -> None:
        self.feature = feature
        self.found_version = int(found_version)
        self.supported_version = int(supported_version)
        self.db_path = Path(db_path)
        super().__init__(
            f"Unsupported newer store schema: {feature} "
            f"(found={self.found_version}, supported={self.supported_version})"
        )


_READ_URI_LOCK = RLock()
_READ_DB_URI_CACHE: dict[str, tuple[str, int, float]] = {}


@contextmanager
def read_database(path: Path, *, offline: bool = False) -> Iterator[sqlite3.Connection]:
    """Read committed WAL frames in live databases. Immutable mode requires an offline image."""
    uri: str | None = None
    use_cache = not offline and os.environ.get(SQLITE_POOL_ENV, "1").strip() != "0"
    if use_cache:
        raw_key = os.fspath(path)
        epoch = pool_cache_epoch()
        now = time.monotonic()
        with _READ_URI_LOCK:
            cached = _READ_DB_URI_CACHE.get(raw_key)
            if cached is not None and cached[1] == epoch and now < cached[2]:
                uri = cached[0]
    if uri is None:
        if not path.is_file():
            raise FileNotFoundError(path)
        uri = path.resolve().as_uri() + ("?mode=ro&immutable=1" if offline else "?mode=ro")
        if use_cache:
            with _READ_URI_LOCK:
                if len(_READ_DB_URI_CACHE) > 1024:
                    _READ_DB_URI_CACHE.clear()
                _READ_DB_URI_CACHE[os.fspath(path)] = (
                    uri,
                    pool_cache_epoch(),
                    time.monotonic() + 1.0,
                )
    with closing(connect_sqlite(uri, uri=True, pooled=not offline)) as connection:
        connection.execute("PRAGMA trusted_schema=OFF")
        yield connection


def record_store_version(conn: sqlite3.Connection, feature: str, version: int) -> None:
    """Record or update a feature schema version in ``lucern_store_versions`` (2-col or 3-col safe)."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS lucern_store_versions (feature TEXT PRIMARY KEY, version INTEGER NOT NULL)"
    )
    cols = {
        str(row[1])
        for row in conn.execute("PRAGMA table_info(lucern_store_versions)").fetchall()
    }
    if "updated_at" in cols:
        conn.execute(
            "INSERT INTO lucern_store_versions (feature, version, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(feature) DO UPDATE SET version=excluded.version, updated_at=excluded.updated_at",
            (feature, int(version), time.time()),
        )
    else:
        conn.execute(
            "INSERT INTO lucern_store_versions (feature, version) VALUES (?, ?) "
            "ON CONFLICT(feature) DO UPDATE SET version=excluded.version",
            (feature, int(version)),
        )


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _copy_tables(target: sqlite3.Connection, source: Path, tables: Sequence[str]) -> None:
    if not source.is_file():
        return
    with read_database(source) as old:
        old.execute("BEGIN")
        for name in tables:
            if not old.execute(
                "SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (name,)
            ).fetchone():
                continue
            table = _quote(name)
            # Table names come from this feature's migration list. Admit source fields only
            # when the current, locally created schema recognizes them.
            metadata = "SELECT name FROM pragma_table_info(?) ORDER BY cid"
            columns = [row[0] for row in old.execute(metadata, (name,))]
            current = {row[0] for row in target.execute(metadata, (name,))}
            if not columns or not set(columns) <= current:
                raise ValueError(f"Unsupported columns in legacy {name}")
            fields = ", ".join(map(_quote, columns))
            values = ", ".join("?" for _ in columns)
            # SQLite cannot bind identifiers. All identifiers below are validated and
            # quoted above; legacy row values are bound separately on every write/check.
            cursor = old.execute(f"SELECT {fields} FROM {table}")  # nosec B608
            while rows := cursor.fetchmany(512):
                if name == "paper_api_cache":
                    # Different workspaces can have independently cached the same provider response.
                    target.executemany(
                        f"INSERT INTO {table} ({fields}) VALUES ({values}) ON CONFLICT(cache_key) "  # nosec B608
                        "DO UPDATE SET provider=excluded.provider, payload_json=excluded.payload_json, "
                        "fetched_at=excluded.fetched_at, expires_at=excluded.expires_at "
                        "WHERE excluded.fetched_at > paper_api_cache.fetched_at",
                        rows,
                    )
                    continue
                # A conflicting row is accepted only when it represents the very same record.
                target.executemany(
                    f"INSERT INTO {table} ({fields}) VALUES ({values}) ON CONFLICT DO NOTHING",  # nosec B608
                    rows,
                )
                match = " AND ".join(f"{_quote(c)} IS ?" for c in columns)
                for row in rows:
                    found = target.execute(f"SELECT 1 FROM {table} WHERE {match}", row)  # nosec B608
                    if not found.fetchone():
                        raise ValueError(f"Conflicting legacy record in {name}")


class SQLiteStoreRegistry:
    """Remember initialized store identities and commit each migration marker with its imported rows."""

    _lock = RLock()
    _seen: set[tuple[Path, int, int, str, int]] = set()
    _seen_ttl: dict[tuple[str, str, int], float] = {}
    _SEEN_TTL_SECONDS = 2.0

    @classmethod
    def reset_all(cls, *, runtime_home: bool = True) -> None:
        with cls._lock:
            cls._seen.clear()
            cls._seen_ttl.clear()
        with _READ_URI_LOCK:
            _READ_DB_URI_CACHE.clear()
        checkpoint_and_close_sqlite_pool()
        for module_name, name in (
            ("deeptutor.learning.storage", "_initialized_db_paths"),
            ("deeptutor.services.session.sqlite_store", "_instances"),
            ("deeptutor.services.storage.file_library", "reset_file_library_store"),
        ):
            module = sys.modules.get(module_name)
            target = getattr(module, name, None)
            if target is not None:
                target() if callable(target) else target.clear()
        if runtime_home:
            _reset_runtime_paths()

    @classmethod
    def _record_seen_ttl(
        cls, raw_key: tuple[str, str, int], resolved_path: Path, feature: str, version: int
    ) -> None:
        now = time.monotonic()
        if len(cls._seen_ttl) > 2048:
            expired = [k for k, exp in cls._seen_ttl.items() if now >= exp]
            for k in expired:
                cls._seen_ttl.pop(k, None)
        deadline = now + cls._SEEN_TTL_SECONDS
        cls._seen_ttl[raw_key] = deadline
        cls._seen_ttl[(str(resolved_path), feature, version)] = deadline

    @classmethod
    def initialize(
        cls,
        path: Path,
        feature: str,
        version: int,
        create: Callable[[], None],
        *,
        legacy: Path | None = None,
        tables: Sequence[str] = (),
    ) -> None:
        raw_key = (os.fspath(path), feature, version)
        now = time.monotonic()
        with cls._lock:
            expires_at = cls._seen_ttl.get(raw_key)
            if expires_at is not None and now < expires_at:
                return
        path = path.resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        with cls._lock:
            if path.is_file():
                st = path.stat()
                if (path, st.st_dev, st.st_ino, feature, version) in cls._seen:
                    cls._record_seen_ttl(raw_key, path, feature, version)
                    return
                # ADR-A2 §0 Trap #6: inspect stored version in ?mode=ro BEFORE any RW lock/DDL.
                if st.st_size > 0:
                    try:
                        with read_database(path) as ro_db:
                            has_table = ro_db.execute(
                                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='lucern_store_versions'"
                            ).fetchone()
                            if has_table:
                                row = ro_db.execute(
                                    "SELECT version FROM lucern_store_versions WHERE feature=?",
                                    (feature,),
                                ).fetchone()
                                if row is not None:
                                    found_version = int(row[0])
                                    if found_version > version:
                                        raise NewerStoreSchemaError(feature, found_version, version, path)
                                    if found_version == version:
                                        cls._seen.add((path, st.st_dev, st.st_ino, feature, version))
                                        cls._record_seen_ttl(raw_key, path, feature, version)
                                        return
                    except NewerStoreSchemaError:
                        raise
                    except sqlite3.Error:
                        # Corrupt or unreadable DBs are handled by preflight or RW open below.
                        pass
            with closing(connect_sqlite(path, timeout=15.0)) as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS lucern_store_versions (feature TEXT PRIMARY KEY, version INTEGER NOT NULL)"
                )

                def stored_version() -> int:
                    row = db.execute(
                        "SELECT version FROM lucern_store_versions WHERE feature=?", (feature,)
                    ).fetchone()
                    return int(row[0]) if row else 0

                found = stored_version()
                if found > version:
                    raise NewerStoreSchemaError(feature, found, version, path)
                if found < version:
                    # DDL callbacks can use executescript; data transfer and its marker run in a separate transaction.
                    create()
                    db.execute("BEGIN IMMEDIATE")
                    if stored_version() < version:
                        if legacy is not None and path != legacy.resolve():
                            _copy_tables(db, legacy, tables)
                        record_store_version(db, feature, version)
                        if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                            db.execute("PRAGMA user_version=1")
                    db.commit()
            st = path.stat()
            cls._seen.add((path, st.st_dev, st.st_ino, feature, version))
            cls._record_seen_ttl(raw_key, path, feature, version)


def adopt_chat_database(path_service, destination: Path) -> None:
    """Publish a consistent snapshot of an older account's chat file before another store creates it."""
    from deeptutor.multi_user.paths import get_account_path_service
    from deeptutor.utils.file_lock import exclusive_lock

    if destination != get_account_path_service().get_chat_history_db():
        return
    source = path_service.project_root / "data/chat_history.db"
    if source == destination or not source.is_file() or destination.exists():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(destination.with_name(".chat-adoption.lock")):
        if destination.exists():
            return
        fd, raw = tempfile.mkstemp(dir=destination.parent, suffix=".tmp")
        os.close(fd)
        stage = Path(raw)
        try:
            with read_database(source) as old, closing(connect_sqlite(stage, wal=False)) as new:
                old.backup(new)
                if new.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                    raise sqlite3.DatabaseError("Could not seal the legacy chat snapshot")
                if new.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise sqlite3.DatabaseError("The legacy chat database is damaged")
            os.replace(stage, destination)
        finally:
            stage.unlink(missing_ok=True)


def _reset_runtime_paths() -> None:
    logger = logging.getLogger(__name__)
    try:
        from deeptutor.services.path_service import PathService

        PathService.reset_instance()
    except Exception:
        logger.exception(
            "PathService reset failed; the runtime may keep writing to the "
            "previous DEEPTUTOR_HOME instead of the selected one"
        )
    try:
        from deeptutor.services.config.runtime_settings import RuntimeSettingsService

        RuntimeSettingsService._instances.clear()
    except Exception:
        logger.warning(
            "RuntimeSettings cache reset failed; settings cached for the "
            "previous DEEPTUTOR_HOME may be reused",
            exc_info=True,
        )
    try:
        from deeptutor.services.config.model_catalog import ModelCatalogService

        ModelCatalogService._instances.clear()
    except Exception:
        logger.warning(
            "ModelCatalog cache reset failed; model catalog cached for the "
            "previous DEEPTUTOR_HOME may be reused",
            exc_info=True,
        )
    # CLI setup can select --home after multi-user paths were imported.
    # Keep the shared reset seam responsible for every cached home boundary.
    if sys.modules.get("deeptutor.multi_user.paths") is not None:
        try:
            from deeptutor.multi_user import paths
            from deeptutor.runtime.home import get_runtime_home

            paths.PROJECT_ROOT = get_runtime_home()
            paths.ADMIN_WORKSPACE_ROOT = paths.PROJECT_ROOT / "data"
            paths.USERS_ROOT = paths.ADMIN_WORKSPACE_ROOT / "users"
            paths.SYSTEM_ROOT = paths.ADMIN_WORKSPACE_ROOT / "system"
            paths.LEGACY_MULTI_USER_ROOT = paths.PROJECT_ROOT / "multi-user"
            paths._path_services.clear()
            paths._legacy_migration_done = False
        except Exception:
            logger.warning(
                "Multi-user path cache reset failed; owner paths may retain the previous runtime home",
                exc_info=True,
            )
