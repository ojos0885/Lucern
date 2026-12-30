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


def test_checkpoint_owns_handle_until_an_overlapping_pool_drain_finishes(existing_db):
    from concurrent.futures import ThreadPoolExecutor

    # Drain from a second thread just before dispatching the SQL. No SQLite
    # functions run concurrently on the same handle, even with the old code.
    observed = []

    class DuringCheckpoint:
        def __init__(self, raw):
            self.raw = raw

        def __getattr__(self, name):
            return getattr(self.raw, name)

        def execute(self, sql, *args):
            if sql == "PRAGMA wal_checkpoint(PASSIVE)":
                future = pool.submit(db.close_thread_local_connections, existing_db)
                observed.append(("drained", future.result(timeout=5)))
            return self.raw.execute(sql, *args)

        def close(self):
            observed.append(("closed", self.raw.in_transaction))
            self.raw.close()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with db.open_sqlite(existing_db) as lease:
            lease.executemany(
                "INSERT INTO legacy(body) VALUES (?)", [(str(i),) for i in range(100)]
            )
            raw = lease._entry.raw_conn
            lease._entry.raw_conn = DuringCheckpoint(raw)

    assert observed == [("drained", 0), ("closed", False)]
    with pytest.raises(sqlite3.ProgrammingError):
        raw.execute("SELECT 1")
    with closing(sqlite3.connect(existing_db)) as check:
        assert check.execute("SELECT body FROM legacy ORDER BY id").fetchall() == [
            ("kept",),
            *((str(i),) for i in range(100)),
        ]
        assert check.execute("PRAGMA quick_check").fetchone() == ("ok",)


def test_workspace_churn_bounds_idle_handles_and_keeps_hot_and_active_leases(
    existing_db, tmp_path, monkeypatch
):
    import threading

    # Simulate a fresh long-lived worker without touching another test's pool.
    monkeypatch.setattr(db, "_THREAD_LOCAL", threading.local())
    hot = tmp_path / "frequent.db"
    cold = [tmp_path / f"workspace-{i}.db" for i in range(20)]
    with db.open_sqlite(existing_db) as active:
        active.execute("UPDATE legacy SET body='pending'")
        with db.open_sqlite(hot) as frequent:
            hot_handle = frequent._entry.raw_conn
        for index, path in enumerate(cold):
            with db.open_sqlite(path) as other:
                other.execute("CREATE TABLE item(value INTEGER)")
                other.execute("INSERT INTO item VALUES (?)", (index,))
                if index == 0:
                    oldest = other._entry.raw_conn
            with db.open_sqlite(hot) as frequent:
                assert frequent._entry.raw_conn is hot_handle
        assert active.execute("SELECT body FROM legacy").fetchone() == ("pending",)
        assert len(db._get_thread_bucket().idle) <= 16
        with pytest.raises(sqlite3.ProgrammingError):
            oldest.execute("SELECT 1")
        moved = cold[0].rename(tmp_path / "evicted.db")
        with closing(sqlite3.connect(moved)) as check:
            assert check.execute("SELECT value FROM item").fetchall() == [(0,)]
    assert db.close_thread_local_connections(tmp_path) == 16
    with closing(sqlite3.connect(existing_db)) as check:
        assert check.execute("SELECT body FROM legacy").fetchone() == ("pending",)


@pytest.mark.parametrize("readonly", [False, True])
@pytest.mark.parametrize("hook", ["progress", "trace", "authorizer"])
def test_returned_lease_does_not_carry_request_callbacks_into_the_next_query(
    existing_db, readonly, hook
):
    import weakref

    target = existing_db.as_uri() + "?mode=ro" if readonly else existing_db
    returned = False
    observed = []

    class Observer:
        def __call__(self, *args):
            if returned:
                observed.append(args)
                if hook == "authorizer":
                    return sqlite3.SQLITE_DENY
                if hook == "progress":
                    return 1
            return sqlite3.SQLITE_OK

    owner = Observer()
    reference = weakref.ref(owner)
    with db.open_sqlite(target, uri=readonly) as first:
        if hook == "authorizer":
            first.set_authorizer(owner)
        elif hook == "progress":
            first.set_progress_handler(owner, 1)
        else:
            first.set_trace_callback(owner)
        assert first.execute("SELECT id FROM legacy").fetchone() == (1,)

    returned = True
    del owner
    with db.open_sqlite(target, uri=readonly) as second:
        assert second.execute("SELECT body FROM legacy").fetchall() == [("kept",)]
        assert second.execute("PRAGMA query_only").fetchone() == (int(readonly),)
        assert second.execute("PRAGMA user_version").fetchone() == (7,)
    assert not observed
    assert reference() is None
