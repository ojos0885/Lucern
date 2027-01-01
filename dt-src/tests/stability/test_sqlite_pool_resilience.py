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


@pytest.mark.parametrize("factory", ["execute", "cursor", "custom", "executemany", "executescript"])
@pytest.mark.parametrize("abandoned", [False, True])
def test_retained_cursor_cannot_pin_wal_or_read_after_lease_ends(existing_db, factory, abandoned):
    import gc

    class CustomCursor(sqlite3.Cursor):
        __hash__ = None

    with closing(sqlite3.connect(existing_db, timeout=0)) as writer:
        writer.executemany("INSERT INTO legacy(body) VALUES (?)", [("row2",), ("row3",)])
        writer.commit()
        writer.execute("PRAGMA wal_autocheckpoint=0")
        lease = db.connect_sqlite(existing_db)
        query = "SELECT body FROM legacy ORDER BY id"
        if factory == "execute":
            cursor = lease.execute(query)
        elif factory == "cursor":
            cursor = lease.cursor().execute(query)
        elif factory == "custom":
            cursor = lease.cursor(CustomCursor).execute(query)
        elif factory == "executemany":
            cursor = lease.executemany("DELETE FROM legacy WHERE id=?", [])
            lease.commit()
            cursor.execute(query)
        else:
            cursor = lease.executescript("SELECT 1;").execute(query)
        try:
            assert cursor.fetchone() == ("kept",)
            writer.execute("INSERT INTO legacy(body) VALUES ('new')")
            writer.commit()
            assert writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 1
            if abandoned:
                del lease
                gc.collect()
            else:
                lease.close()
            assert writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
            with pytest.raises(sqlite3.ProgrammingError):
                cursor.fetchone()
            with db.open_sqlite(existing_db) as later:
                assert later.execute("SELECT COUNT(*) FROM legacy").fetchone() == (4,)
                assert later.execute("PRAGMA quick_check").fetchone() == ("ok",)
                assert later.execute("PRAGMA user_version").fetchone() == (7,)
        finally:
            try:
                cursor.close()
            except sqlite3.ProgrammingError:
                pass


def test_long_sqlite_lease_releases_temporary_cursors_but_closes_live_ones(existing_db):
    import weakref

    with db.open_sqlite(existing_db) as lease:
        raw = lease._entry.raw_conn
        live = [lease.cursor() for _ in range(80)]
        for index in range(1000):
            cursor = lease.execute("SELECT ?", (index,))
            if index == 0:
                first = weakref.ref(cursor)
            assert cursor.fetchone() == (index,)
        assert first() is None
        assert len(lease._cursors) <= 2 * (len(live) + 1)
        assert live[0].execute("SELECT 1").fetchone() == (1,)

    with db.open_sqlite(existing_db) as later:
        assert later._entry.raw_conn is raw
        for cursor in live:
            with pytest.raises(sqlite3.ProgrammingError):
                cursor.execute("SELECT 1")
        assert later.execute("SELECT * FROM legacy").fetchall() == [(1, "kept")]


@pytest.mark.parametrize("readonly", [False, True])
def test_critical_pressure_releases_other_threads_idle_pages_but_keeps_the_writer(
    existing_db, monkeypatch, readonly
):
    from concurrent.futures import ThreadPoolExecutor

    from deeptutor.runtime import resource_guard as guard

    memory = guard.ResourceGuard()
    monkeypatch.setattr(guard, "get_resource_guard", lambda: memory)
    monkeypatch.setattr(guard, "release_unused_memory", lambda **kw: None)
    target = existing_db.as_uri() + "?mode=ro" if readonly else existing_db

    def warm():
        with db.open_sqlite(target, uri=readonly) as other:
            assert other.execute("SELECT body FROM legacy").fetchall() == [("kept",)]
            return other._entry.raw_conn

    with ThreadPoolExecutor(max_workers=1) as pool:
        raw = pool.submit(warm).result(timeout=5)
        with db.open_sqlite(existing_db) as writer:
            writer.execute("INSERT INTO legacy VALUES (2, 'preserved')")
            assert memory.trigger_external_pressure(guard.PRESSURE) == guard.PRESSURE
            assert pool.submit(warm).result(timeout=5) is raw
            assert memory.trigger_external_pressure(guard.CRITICAL) == guard.CRITICAL
            with pytest.raises(sqlite3.ProgrammingError, match="closed"):
                pool.submit(raw.execute, "SELECT 1").result(timeout=5)
            assert writer.in_transaction
            assert writer.execute("SELECT COUNT(*) FROM legacy").fetchone() == (2,)
        with db.open_sqlite(existing_db) as fresh:
            assert fresh.execute("PRAGMA user_version").fetchone() == (7,)
            assert fresh.execute("PRAGMA quick_check").fetchone() == ("ok",)
            assert fresh.execute("SELECT * FROM legacy ORDER BY id").fetchall() == [
                (1, "kept"),
                (2, "preserved"),
            ]
            assert fresh.execute("PRAGMA cache_size").fetchone() == (-2000,)


@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("readonly", [False, True])
def test_lease_allocation_failure_cannot_keep_a_database_checked_out(
    existing_db, monkeypatch, warm, readonly
):
    target = existing_db.as_uri() + "?mode=ro" if readonly else existing_db
    if warm:
        with closing(db.connect_sqlite(target, uri=readonly)) as lease:
            idle = lease._entry
            assert lease.execute("SELECT * FROM legacy").fetchall() == [(1, "kept")]

    captured = []

    def refuse_lease(entry, bucket):
        captured.append(entry)
        raise MemoryError("cannot allocate connection wrapper")

    try:
        with monkeypatch.context() as patch:
            patch.setattr(db, "_PooledSqliteConnection", refuse_lease)
            with pytest.raises(MemoryError, match="connection wrapper"):
                db.connect_sqlite(target, uri=readonly)
        (entry,) = captured
        if warm:
            assert entry is idle
        with db._POOL_REGISTRY_LOCK:
            assert id(entry) not in db._POOL_REGISTRY
            assert not entry.checked_out
            assert entry.key not in db._get_thread_bucket().idle
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            entry.raw_conn.execute("SELECT 1")
        moved = existing_db.with_suffix(".moved")
        existing_db.rename(moved)
        moved.rename(existing_db)
        with db.open_sqlite(target, uri=readonly) as recovered:
            assert recovered.execute("PRAGMA quick_check").fetchone() == ("ok",)
            assert recovered.execute("PRAGMA user_version").fetchone() == (7,)
            assert recovered.execute("SELECT * FROM legacy").fetchall() == [(1, "kept")]
    finally:
        # Even the failing implementation must not leave a Windows handle
        # on a temporary database after the test.
        for entry in captured:
            with db._POOL_REGISTRY_LOCK:
                db._POOL_REGISTRY.pop(id(entry), None)
            entry.raw_conn.close()


def test_partially_allocated_lease_finalizes_without_proxy_lookup():
    # __init__ may have failed before installing even the raw connection.
    partial = object.__new__(db._PooledSqliteConnection)
    try:
        partial.__del__()
    finally:
        partial._closed = True


@pytest.mark.parametrize(
    "stage", ["rollback", "reset", "checkpoint", "publish", "cursor", "finalizer"]
)
def test_oom_while_returning_a_lease_releases_the_database(existing_db, monkeypatch, stage):
    lease = db.connect_sqlite(existing_db)
    entry = lease._entry
    bucket = lease._bucket
    raw = entry.raw_conn
    if stage == "rollback":
        lease.execute("INSERT INTO legacy VALUES (2, 'not committed')")
    if stage == "checkpoint":
        lease.executemany("INSERT INTO legacy (body) VALUES (?)", [(str(i),) for i in range(100)])
        lease.commit()

    class Failure:
        def __getattr__(self, name):
            return getattr(raw, name)

        def __setattr__(self, name, value):
            setattr(raw, name, value)

        def rollback(self):
            raise MemoryError("rollback")

        def execute(self, sql, *args):
            if stage == "reset" and sql.startswith("PRAGMA foreign_keys"):
                raise MemoryError(stage)
            if stage == "checkpoint" and "wal_checkpoint" in sql:
                raise MemoryError(stage)
            return raw.execute(sql, *args)

    class Full(dict):
        def __setitem__(self, key, value):
            raise MemoryError("publish")

    try:
        with monkeypatch.context() as patch:
            if stage in {"cursor", "finalizer"}:

                def cannot_reset():
                    raise MemoryError("cursor")

                lease._close_cursors = cannot_reset
            elif stage == "publish":
                patch.setattr(bucket, "idle", Full(bucket.idle))
            else:
                patch.setattr(entry, "raw_conn", Failure())
            if stage == "finalizer":
                import gc

                del lease
                gc.collect()
            else:
                with pytest.raises(MemoryError, match=stage):
                    lease.close()
                lease.close()
            assert entry.key not in bucket.idle
            with db._POOL_REGISTRY_LOCK:
                assert id(entry) not in db._POOL_REGISTRY
            with pytest.raises(sqlite3.ProgrammingError, match="closed"):
                raw.execute("SELECT 1")
        with closing(sqlite3.connect(existing_db)) as check:
            assert check.execute("PRAGMA quick_check").fetchone() == ("ok",)
            assert check.execute("PRAGMA user_version").fetchone() == (7,)
            assert check.execute("SELECT body FROM legacy WHERE id=1").fetchone() == ("kept",)
            expected = 101 if stage == "checkpoint" else 1
            assert check.execute("SELECT count(*) FROM legacy").fetchone() == (expected,)
    finally:
        with db._POOL_REGISTRY_LOCK:
            db._POOL_REGISTRY.pop(id(entry), None)
        raw.close()


@pytest.mark.parametrize("mode", ["drain", "thread"])
def test_checkpoint_oom_cannot_skip_other_idle_handles(existing_db, monkeypatch, mode):
    import gc
    import shutil
    import sys
    import threading

    files = [existing_db]
    for i in range(2):
        files.append(existing_db.with_name(f"next-{i}.db"))
        shutil.copyfile(existing_db, files[-1])

    raw = []
    errors = []
    unraisable = []
    marker = "insufficient memory for WAL checkpoint"

    class FailingCheckpoint:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, sql):
            assert "wal_checkpoint" in sql
            raise MemoryError(marker)

        def close(self):
            self.connection.close()

    def seed():
        try:
            for file in files:
                with closing(db.connect_sqlite(file)) as lease:
                    assert lease.execute("PRAGMA user_version").fetchone() == (7,)
                    item = lease._entry
                    raw.append(item.raw_conn)
                if len(raw) == 1:
                    item.raw_conn = FailingCheckpoint(raw[0])
        except BaseException as exc:
            errors.append(exc)

    try:
        if mode == "thread":
            monkeypatch.setattr(
                sys, "unraisablehook", lambda error: unraisable.append(error.exc_type)
            )
            worker = threading.Thread(target=seed)
            worker.start()
            worker.join(5)
            assert not worker.is_alive()
            gc.collect()
        else:
            seed()
            with pytest.raises(MemoryError, match=marker):
                db.checkpoint_and_close_sqlite_pool(existing_db.parent)
        assert not errors
        assert len(raw) == len(files)
        for handle in raw:
            with pytest.raises(sqlite3.ProgrammingError, match="closed"):
                handle.execute("SELECT 1")
        assert unraisable == []
        for file in files:
            with closing(sqlite3.connect(file)) as check:
                assert check.execute("PRAGMA quick_check").fetchone() == ("ok",)
                assert check.execute("SELECT * FROM legacy").fetchall() == [(1, "kept")]
    finally:
        for handle in raw:
            handle.close()


def test_worker_exit_racing_a_global_drain_has_one_checkpoint_owner(existing_db, monkeypatch):
    import threading

    ready = threading.Event()
    finish = threading.Event()
    waiting = threading.Event()
    events = []
    errors = []
    raw = []
    lock = db._POOL_REGISTRY_LOCK
    owner = None

    class ObserveRegistry:
        def __enter__(self):
            if finish.is_set() and threading.get_ident() == owner:
                waiting.set()
            return lock.__enter__()

        def __exit__(self, *args):
            return lock.__exit__(*args)

    class Tracked:
        def execute(self, sql):
            assert "wal_checkpoint" in sql
            events.append("checkpoint")
            return raw[0].execute(sql)

        def close(self):
            events.append("close")
            raw[0].close()

    def worker():
        nonlocal owner
        owner = threading.get_ident()
        try:
            with closing(db.connect_sqlite(existing_db)) as lease:
                entry = lease._entry
                raw.append(entry.raw_conn)
            entry.raw_conn = Tracked()
            ready.set()
            assert finish.wait(5)
        except BaseException as exc:
            errors.append(exc)

    monkeypatch.setattr(db, "_POOL_REGISTRY_LOCK", ObserveRegistry())
    thread = threading.Thread(target=worker)
    thread.start()
    try:
        assert ready.wait(5)
        with lock:
            finish.set()
            # The worker is in its finalizer, contending for this same lock.
            assert waiting.wait(5)
            assert db.checkpoint_and_close_sqlite_pool(existing_db) == 1
        thread.join(5)
        assert not thread.is_alive()
        assert not errors
        assert events == ["checkpoint", "close"]
        assert db.checkpoint_and_close_sqlite_pool(existing_db) == 0
        with closing(sqlite3.connect(existing_db)) as check:
            assert check.execute("PRAGMA quick_check").fetchone() == ("ok",)
            assert check.execute("SELECT * FROM legacy").fetchall() == [(1, "kept")]
    finally:
        finish.set()
        thread.join(5)
        for handle in raw:
            handle.close()


@pytest.mark.parametrize("checkpoint", [False, True])
def test_interrupted_path_scan_does_not_orphan_already_retired_handles(
    existing_db, monkeypatch, checkpoint
):
    root = existing_db.parent
    paths = [existing_db, root / "second.db", root / "third.db"]
    raw = []
    for path in paths:
        with closing(db.connect_sqlite(path)) as conn:
            raw.append(conn._entry.raw_conn)
            conn.execute("CREATE TABLE IF NOT EXISTS preserved (v INTEGER)")
            conn.commit()

    match = db._path_matches_prefix
    scanned = []

    def interrupted(path, prefix):
        if match(path, root):
            scanned.append(path)
            if len(scanned) == 2:
                raise MemoryError("matching paths")
        return match(path, prefix)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(db, "_path_matches_prefix", interrupted)
            with pytest.raises(MemoryError, match="matching paths"):
                db.close_thread_local_connections(root, checkpoint=checkpoint)
        assert len(scanned) == 2
        db.checkpoint_and_close_sqlite_pool(root)
        for handle in raw:
            with pytest.raises(sqlite3.ProgrammingError, match="closed"):
                handle.execute("SELECT 1")
        for path in paths:
            moved = path.rename(path.with_suffix(".moved"))
            moved.rename(path)
        with closing(sqlite3.connect(existing_db)) as check:
            assert check.execute("PRAGMA quick_check").fetchone() == ("ok",)
            assert check.execute("SELECT * FROM legacy").fetchall() == [(1, "kept")]
    finally:
        db.close_thread_local_connections(root)
        for handle in raw:
            handle.close()
