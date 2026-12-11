from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
from threading import Barrier
import time

import pytest

from deeptutor.services.storage.sqlite_conn import (
    close_thread_local_connections,
    connect_sqlite,
    open_sqlite,
)


@pytest.mark.parametrize("round_id", range(3))
def test_simultaneous_first_connections_enable_wal_and_commit_every_row(tmp_path, round_id):
    path = tmp_path / f"first-{round_id}.sqlite"
    ready = Barrier(12)

    def writer(i):
        ready.wait(timeout=10)
        with open_sqlite(path, timeout=2.5) as db:
            assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
            assert db.execute("PRAGMA busy_timeout").fetchone() == (2500,)
            db.execute("CREATE TABLE IF NOT EXISTS items(i INTEGER PRIMARY KEY)")
            db.execute("INSERT INTO items VALUES (?)", (i,))

    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(writer, range(12)))
    with open_sqlite(path.as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("SELECT i FROM items ORDER BY i").fetchall() == [(i,) for i in range(12)]


def test_journal_upgrade_honors_an_existing_reader_and_original_timeout(tmp_path):
    path = tmp_path / "in-use.sqlite"
    with closing(connect_sqlite(path, wal=False)) as reader:
        reader.execute("CREATE TABLE items(i)")
        reader.execute("BEGIN")
        reader.execute("SELECT i FROM items").fetchall()
        with ThreadPoolExecutor(max_workers=1) as pool:
            started = time.monotonic()
            with pytest.raises(sqlite3.OperationalError) as failure:
                with open_sqlite(path, timeout=0.06):
                    pytest.fail(
                        "The journal must stay in rollback mode while this reader is active"
                    )
            assert failure.value.sqlite_errorcode & 0xFF == sqlite3.SQLITE_BUSY
            assert time.monotonic() - started < 1
            future = pool.submit(connect_sqlite, path, timeout=2.0, check_same_thread=False)
            reader.rollback()
            with closing(future.result(timeout=3)) as writer:
                assert writer.execute("PRAGMA journal_mode").fetchone() == ("wal",)
                assert writer.execute("PRAGMA busy_timeout").fetchone() == (2000,)


def test_connection_defaults_and_release(tmp_path):
    path = tmp_path / "中文.sqlite"
    with open_sqlite(path) as conn:
        for name, value in (
            ("journal_mode", "wal"),
            ("synchronous", 1),
            ("busy_timeout", 15000),
            ("foreign_keys", 1),
            ("cache_size", -16000),
        ):
            assert conn.execute("PRAGMA " + name).fetchone()[0] == value
        conn.execute("create table items(i int)")
        conn.execute("insert into items values (1)")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("select 1")
    with pytest.raises(ValueError):
        with open_sqlite(path) as failed:
            failed.execute("insert into items values (2)")
            raise ValueError("cancelled")
    with open_sqlite(path.as_uri() + "?mode=ro", uri=True) as reading:
        assert reading.execute("select i from items").fetchall() == [(1,)]
    close_thread_local_connections(path_prefix=path, checkpoint=True)
    path.unlink()


def test_rollback_journal_can_exclude_other_clients(tmp_path):
    path = tmp_path / "workspace-activity.sqlite3"
    with closing(connect_sqlite(path, wal=False, timeout=0)) as lease:
        assert lease.execute("pragma journal_mode").fetchone()[0] == "delete"
        lease.execute("BEGIN EXCLUSIVE")
        with pytest.raises(sqlite3.OperationalError):
            with open_sqlite(path, wal=False, timeout=0) as second:
                second.execute("pragma user_version")


def test_evaluation_budget_closes_handles_after_settlement_and_rejection(tmp_path, monkeypatch):
    from deeptutor.eval.budget import EvaluationBudget

    ledger = tmp_path / "eval.sqlite"
    original_connect = sqlite3.connect
    observed = []

    def connect(*args, **kwargs):
        handle = original_connect(*args, **kwargs)
        observed.append(
            handle
        )  # Keep strong references to detect dependence on garbage collection.
        return handle

    monkeypatch.setattr(sqlite3, "connect", connect)
    budget = EvaluationBudget(ledger, limit=100)
    first = budget.reserve(80)
    with pytest.raises(ValueError, match="exhausted"):
        budget.reserve(21)
    with pytest.raises(ValueError, match="outside"):
        budget.settle(first, -10)
    with closing(original_connect(ledger)) as check:
        assert check.execute("SELECT settled FROM costs").fetchone() == (None,)
    budget.settle(first, 55)
    second = budget.reserve(45)
    budget.settle(second, 45)
    with pytest.raises(ValueError, match="outside"):
        budget.settle(second, 45)
    with closing(original_connect(ledger)) as check:
        assert check.execute("SELECT SUM(settled) FROM costs").fetchone() == (100,)
    for handle in observed:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            handle.execute("SELECT 1")
    ledger.unlink()


def test_production_connection_contexts_close_the_handle():
    import ast
    from pathlib import Path

    package = Path(__file__).resolve().parents[2] / "deeptutor"
    leaks = []
    for path in package.rglob("*.py"):
        source = path.read_text(encoding="utf-8-sig")
        if "sqlite3.connect" not in source:
            continue
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.With):
                continue
            for item in node.items:
                call = item.context_expr
                if isinstance(call, ast.Call) and ast.unparse(call.func) == "sqlite3.connect":
                    leaks.append(f"{path.relative_to(package)}:{call.lineno}")
    assert not leaks
