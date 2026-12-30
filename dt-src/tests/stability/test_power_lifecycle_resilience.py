"""Offline suspend/resume faults using synthetic workspaces and local SQLite only."""

import asyncio
from contextlib import closing
import sqlite3
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize(
    "result",
    [
        (1, -1, -1),
        (1, 4, 1),
        (0, -1, -1),
        (0, 8, 7),
        None,
        sqlite3.OperationalError("database is locked"),
    ],
)
def test_suspend_skips_busy_or_incomplete_checkpoints_and_continues(tmp_path, monkeypatch, result):
    from deeptutor.runtime import power_lifecycle

    closed = []
    attempts = []
    root = tmp_path / "data" / "user"
    root.mkdir(parents=True)
    for name in ("chat_history.db", "deterministic_sync.sqlite3"):
        (root / name).touch()

    class Database:
        def __init__(self, path, **kwargs):
            self.name = path.name
            self.row = result if self.name == "chat_history.db" else (0, 3, 3)

        def execute(self, query):
            assert query == "PRAGMA wal_checkpoint(PASSIVE)"
            attempts.append(self.name)
            if isinstance(self.row, Exception):
                raise self.row
            return self

        def fetchall(self):
            return [self.row]

        def fetchone(self):
            return self.row

        def close(self):
            closed.append(self.name)

    monkeypatch.setattr(power_lifecycle, "connect_sqlite", Database)
    assert power_lifecycle._passive_wal_checkpoints(tmp_path) == 1
    assert attempts == ["chat_history.db", "deterministic_sync.sqlite3"]
    assert closed == attempts


def test_suspend_does_not_pin_a_new_handle_or_advance_a_live_reader(tmp_path, monkeypatch):
    from deeptutor.runtime import power_lifecycle
    from deeptutor.services.storage import sqlite_conn

    monkeypatch.setenv(sqlite_conn.SQLITE_POOL_ENV, "1")
    db = tmp_path / "data" / "user" / "chat_history.db"
    db.parent.mkdir(parents=True)
    try:
        with closing(sqlite3.connect(db)) as writer, closing(sqlite3.connect(db)) as reader:
            assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
            writer.execute("PRAGMA wal_autocheckpoint=0")
            writer.execute("PRAGMA user_version=37")
            writer.execute("CREATE TABLE old_rows (value TEXT)")
            writer.execute("INSERT INTO old_rows VALUES ('old')")
            writer.commit()
            reader.execute("BEGIN")
            assert reader.execute("SELECT * FROM old_rows").fetchall() == [("old",)]
            writer.execute("INSERT INTO old_rows VALUES ('new')")
            writer.commit()

            assert power_lifecycle._passive_wal_checkpoints(tmp_path) == 0
            assert reader.execute("SELECT * FROM old_rows").fetchall() == [("old",)]
            reader.rollback()
            assert power_lifecycle._passive_wal_checkpoints(tmp_path) == 1
            assert sqlite_conn.close_thread_local_connections(db) == 0
            assert reader.execute("SELECT * FROM old_rows ORDER BY rowid").fetchall() == [
                ("old",),
                ("new",),
            ]
            assert reader.execute("PRAGMA user_version").fetchone()[0] == 37
            assert reader.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    finally:
        sqlite_conn.close_thread_local_connections(db)


@pytest.fixture
def simulated_power(tmp_path, monkeypatch):
    from deeptutor.runtime import power_lifecycle as power

    app = SimpleNamespace(state=SimpleNamespace(ready=True))
    events = []
    seen = asyncio.Queue()

    async def catchup(ms, **kwargs):
        events.append(("start", ms))
        seen.put_nowait(ms)
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            events.append(("stop", ms))

    async def notify(*args, **kwargs):
        return None

    guard = SimpleNamespace(
        level="NORMAL", on_power_suspend=lambda: None, on_power_resume=lambda: "NORMAL"
    )
    monkeypatch.setattr(power, "get_resource_guard", lambda: guard)
    monkeypatch.setattr(power, "_SUSPEND_HOOKS", [])
    monkeypatch.setattr(power, "_RESUME_HOOKS", [])
    for name in ("_SUSPENDED", "_SUSPENDED_AT", "_LAST_RESUME_AT", "_RESUME_COUNT"):
        monkeypatch.setattr(power, name, getattr(power, name))
    monkeypatch.setattr(power, "_reset_outbound_pools", lambda: True)
    monkeypatch.setattr(power, "_renew_coordinator_leases", lambda *args: 0)
    monkeypatch.setattr(power, "_renew_web_source_leases", lambda *args: 0)
    monkeypatch.setattr(power, "_notify_llama_supervisor", notify)
    monkeypatch.setattr(power, "_truncate_focus_ledger_on_suspend", lambda home: 0)
    original_catchup = power._post_resume_catchup
    monkeypatch.setattr(power, "_post_resume_catchup", catchup)

    async def emit(state, ms=0):
        return await power.handle_power_event(app, tmp_path, state=state, sleep_duration_ms=ms)

    return SimpleNamespace(
        state=app.state,
        emit=emit,
        seen=seen,
        power=power,
        events=events,
        original_catchup=original_catchup,
    )


@pytest.mark.asyncio
async def test_resume_burst_drains_replaced_work_and_suspend_stops_the_last(simulated_power):
    env = simulated_power
    tasks = []
    try:
        for delay in (5000, 10000):
            await env.emit("resume", delay)
            tasks.append(env.state.power_resume_task)
            assert await asyncio.wait_for(env.seen.get(), 1) == delay
        assert tasks[0].done()
        assert env.events == [("start", 5000), ("stop", 5000), ("start", 10000)]
        await env.emit("suspend")
        assert tasks[1].done()
        assert env.events[-1] == ("stop", 10000)
        assert env.state.power_resume_task is None
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_resume_work_pending_at_shutdown_releases_its_reference(simulated_power, monkeypatch):
    env = simulated_power
    hooks = []
    env.power.register_power_resume_hook(hooks.append)

    async def catchup(ms, **kwargs):
        await env.original_catchup(ms, retry_delays=(0,), **kwargs)

    monkeypatch.setattr(env.power, "_post_resume_catchup", catchup)
    await env.emit("resume", 10000)
    task = env.state.power_resume_task
    env.state.ready = False
    await asyncio.wait_for(task, 2)
    assert not hooks
    assert env.state.power_resume_task is None


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["suspend", "resume", "shutdown"])
async def test_late_resume_ack_cannot_resurrect_stale_network_work(
    simulated_power, interruption, monkeypatch
):
    env = simulated_power
    first_resume = asyncio.Event()
    release = asyncio.Event()

    async def notify(state):
        if state == "resume" and not first_resume.is_set():
            first_resume.set()
            await release.wait()

    monkeypatch.setattr(env.power, "_notify_llama_supervisor", notify)
    slow = asyncio.create_task(env.emit("resume", 3000))
    latest = None
    try:
        await asyncio.wait_for(first_resume.wait(), 1)
        if interruption == "shutdown":
            env.state.ready = False
        else:
            await env.emit(interruption, 7000)
        latest = getattr(env.state, "power_resume_task", None)
        release.set()
        await asyncio.wait_for(slow, 1)
        await asyncio.sleep(0)
        assert getattr(env.state, "power_resume_task", None) is latest
        assert env.events == ([("start", 7000)] if interruption == "resume" else [])
    finally:
        release.set()
        tasks = {slow, latest, getattr(env.state, "power_resume_task", None)} - {None}
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
