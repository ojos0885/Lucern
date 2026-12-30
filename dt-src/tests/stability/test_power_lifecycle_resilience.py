"""Offline suspend/resume faults using synthetic workspaces and local SQLite only."""

import asyncio
from contextlib import closing
import sqlite3
import sys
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
async def test_suspend_waiting_for_writer_does_not_close_a_resumed_heartbeat(
    tmp_path, simulated_power, monkeypatch
):
    from contextlib import contextmanager
    from threading import Event
    import time

    from deeptutor.services.focus_ledger import service as ledger
    from deeptutor.services.storage.sqlite_conn import SQLITE_POOL_ENV

    monkeypatch.setenv(SQLITE_POOL_ENV, "0")
    env = simulated_power
    db = tmp_path / "data" / "user" / "learning_profile" / "focus_ledger.sqlite3"
    before = time.time() - 5
    cutoff = before + 1
    monkeypatch.setattr(
        env.power, "time", SimpleNamespace(time=lambda: cutoff, monotonic=time.monotonic)
    )
    for label in ("inactive", "at-cutoff", "resumed"):
        ledger.record_heartbeat(
            client_event_id=label,
            surface_kind="reading",
            delta_sec=2,
            observed_at=cutoff if label == "at-cutoff" else before,
            workspace_id=label,
            db_path=db,
        )
    waiting = Event()
    original = ledger.open_sqlite

    @contextmanager
    def observe(*args, **kwargs):
        with original(*args, **kwargs) as conn:
            conn.set_trace_callback(lambda sql: waiting.set() if sql == "BEGIN IMMEDIATE" else None)
            yield conn

    monkeypatch.setattr(ledger, "open_sqlite", observe)
    with closing(sqlite3.connect(db)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        stale = asyncio.create_task(env.emit("suspend"))
        try:
            assert await asyncio.to_thread(waiting.wait, 3)
            await env.emit("resume", 8000)
            assert await asyncio.wait_for(env.seen.get(), 2) == 8000
            writer.execute(
                "UPDATE focus_duration_segments SET last_heartbeat_at = ? WHERE workspace_id = ?",
                (cutoff + 1, "resumed"),
            )
            writer.commit()
            result = await asyncio.wait_for(stale, 3)
            assert dict(
                writer.execute("SELECT workspace_id, status FROM focus_duration_segments")
            ) == {
                "inactive": "truncated_suspend",
                "at-cutoff": "truncated_suspend",
                "resumed": "open",
            }
            assert result["truncated_focus_segments"] == 2
            assert writer.execute("PRAGMA quick_check").fetchone() == ("ok",)
        finally:
            writer.rollback()
            tasks = {stale, getattr(env.state, "power_resume_task", None)} - {None}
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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scenario", "pull_count", "reminder_count"),
    [
        ("offline-then-online", 2, 1),
        ("always-offline", 3, 1),
        ("not-owner", 0, 0),
        ("disabled", 0, 0),
        ("lost-ownership", 1, 0),
    ],
)
async def test_resume_uses_running_scheduler_and_retries_only_failed_sync(
    simulated_power, monkeypatch, tmp_path, scenario, pull_count, reminder_count
):
    from deeptutor.services.practice import due_reminders, webdav_sync
    from deeptutor.services.practice.background_scheduler import PracticeBackgroundScheduler

    env = simulated_power
    db = tmp_path / "practice.db"
    scheduler = PracticeBackgroundScheduler(db_path_resolver=lambda: db)
    scheduler._started = scenario != "not-owner"
    env.state.practice_bg_scheduler = scheduler
    events = []

    async def pull(path, **kwargs):
        assert path == db
        events.append("pull")
        if scenario == "lost-ownership":
            scheduler._started = False
        if scenario in {"always-offline", "lost-ownership"} or events == ["pull"]:
            raise OSError("Wi-Fi offline")
        return {"updated_cards": 0}

    async def remind(path, *, force, slot_override, **kwargs):
        assert path == db and not force and slot_override == "slot"
        events.append("reminder")
        return {"sent": True}

    async def local_jobs():
        events.append("local")

    async def fast_forward(ms, **kwargs):
        await env.original_catchup(ms, retry_delays=(0, 0, 0), **kwargs)

    enabled = scenario != "disabled"
    monkeypatch.setattr(
        webdav_sync,
        "load_webdav_config_raw",
        lambda **kw: {"enabled": enabled, "auto_sync": enabled, "base_url": "https://site.invalid"},
    )
    monkeypatch.setattr(webdav_sync, "pull_webdav_snapshot", pull)
    monkeypatch.setattr(
        due_reminders,
        "load_reminder_config_raw",
        lambda **kw: {"webhook_url": "https://site.invalid"},
    )
    monkeypatch.setattr(
        due_reminders, "matching_due_slot", lambda *args: "slot" if enabled else None
    )
    monkeypatch.setattr(due_reminders, "dispatch_due_reminder", remind)
    monkeypatch.setitem(
        sys.modules,
        "deeptutor.reading.vision_ocr",
        SimpleNamespace(resume_interrupted_local_ocr_jobs=local_jobs),
    )
    monkeypatch.setitem(
        sys.modules,
        "deeptutor.capabilities.audio_overview.checkpoint",
        SimpleNamespace(resume_interrupted_audio_overview_jobs=local_jobs),
    )
    monkeypatch.setattr(env.power, "_post_resume_catchup", fast_forward)
    env.power.register_power_resume_hook(lambda ms: events.append("hook"))
    await env.emit("resume", 5000)
    await asyncio.wait_for(env.state.power_resume_task, 2)
    assert events == ["pull"] * pull_count + ["reminder"] * reminder_count + [
        "hook",
        "local",
        "local",
    ]
    if scenario == "always-offline":
        assert scheduler._startup_pull_blocked
    if scenario == "offline-then-online":
        assert not scheduler._startup_pull_blocked


@pytest.mark.asyncio
@pytest.mark.parametrize("blocked", ["hook", "supervisor"])
async def test_late_suspend_cannot_truncate_post_resume_activity(
    tmp_path, simulated_power, monkeypatch, blocked
):
    from deeptutor.services.focus_ledger.service import record_heartbeat
    from deeptutor.services.storage.sqlite_conn import SQLITE_POOL_ENV

    env = simulated_power
    monkeypatch.setenv(SQLITE_POOL_ENV, "0")
    calls = []
    entered = asyncio.Event()
    release = asyncio.Event()

    async def slow_step(name):
        if blocked == name and not entered.is_set():
            entered.set()
            await release.wait()

    async def notify(state):
        calls.append(state)
        if state == "suspend":
            await slow_step("supervisor")

    async def hook():
        await slow_step("hook")

    monkeypatch.setattr(env.power, "_SUSPEND_HOOKS", [hook, lambda: calls.append("second")])
    monkeypatch.setattr(env.power, "_notify_llama_supervisor", notify)
    db = tmp_path / "data" / "user" / "learning_profile" / "focus_ledger.sqlite3"
    stale = asyncio.create_task(env.emit("suspend"))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        await env.emit("resume", 9000)
        assert await asyncio.wait_for(env.seen.get(), 2) == 9000
        record_heartbeat(
            client_event_id="after-wake", surface_kind="reading", delta_sec=15, db_path=db
        )
        release.set()
        result = await asyncio.wait_for(stale, 3)
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute("SELECT status FROM focus_duration_segments").fetchall() == [
                ("open",)
            ]
        assert calls == (["resume"] if blocked == "hook" else ["second", "suspend", "resume"])
        assert result["truncated_focus_segments"] == result["checkpointed_dbs"] == 0
        assert not env.state.power_resume_task.done()
        assert (await env.emit("suspend"))["truncated_focus_segments"] == 1
    finally:
        release.set()
        tasks = {stale, getattr(env.state, "power_resume_task", None)} - {None}
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
