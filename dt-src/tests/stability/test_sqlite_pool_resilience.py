"""Fault injection for SQLite leases on temporary, pre-existing databases."""

from contextlib import closing
import sqlite3

import pytest

from deeptutor.services.storage import sqlite_conn as db


@pytest.fixture
def existing_db(tmp_path, monkeypatch):
    monkeypatch.setenv(db.SQLITE_POOL_ENV, "1")
    for name in (db.SQLITE_MMAP_SIZE_ENV, db.CLOUD_SYNC_PATHS_ENV, db.READONLY_SCHEMA_MODE_ENV):
        monkeypatch.delenv(name, raising=False)

    path = tmp_path / "旧库.sqlite"
    with closing(sqlite3.connect(path)) as seed, seed:
        seed.execute("PRAGMA journal_mode=WAL")
        seed.execute("PRAGMA user_version=7")
        seed.execute("CREATE TABLE legacy (id INTEGER PRIMARY KEY, body TEXT UNIQUE)")
        seed.execute("INSERT INTO legacy VALUES (1, 'kept')")
    try:
        yield path
    finally:
        db.close_thread_local_connections(path_prefix=tmp_path)
        path.unlink()


@pytest.mark.parametrize("readonly", [False, True])
def test_pool_rechecks_memory_mapping_after_pressure_and_recovery(
    existing_db, monkeypatch, readonly
):
    target = existing_db.as_uri() + "?mode=ro" if readonly else existing_db
    critical = False
    monkeypatch.setattr(db, "_is_critical_resource_level", lambda: critical)

    def settings():
        with db.open_sqlite(target, uri=readonly) as lease:
            assert lease.execute("PRAGMA query_only").fetchone() == (int(readonly),)
            assert lease.execute("PRAGMA user_version").fetchone() == (7,)
            assert lease.execute("SELECT * FROM legacy").fetchall() == [(1, "kept")]
            mapped = lease.execute("PRAGMA mmap_size").fetchone()
            return mapped[0], lease.execute("PRAGMA cache_size").fetchone()[0]

    with closing(sqlite3.connect(existing_db)) as probe:
        supported = probe.execute(f"PRAGMA mmap_size={db.DEFAULT_MMAP_SIZE_BYTES}").fetchone()
        if not supported or not supported[0]:
            pytest.skip("SQLite disabled mmap on this filesystem")
    normal = supported[0]
    assert settings() == (normal, -16000)
    critical = True
    assert settings() == (0, -2000)
    critical = False
    assert settings() == (normal, -16000)
    monkeypatch.setenv(db.SQLITE_MMAP_SIZE_ENV, "0")
    assert settings() == (0, -16000)
