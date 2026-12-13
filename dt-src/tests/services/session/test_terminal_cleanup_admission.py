"""Immediate follow-ups retain the old journal/lease until terminal cleanup ends."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import time
from types import SimpleNamespace

import pytest

from deeptutor.app.service import TurnApplicationService
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.runtime.coordination.memory import MemoryCoordinator
from deeptutor.runtime.coordination.redis import (
    _GET_SESSION_LEASE_LUA,
    CoordinationUnavailableError,
    RedisCoordinator,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from deeptutor.services.session.turns import request_preparer


@pytest.fixture
def runtime_env(tmp_path, monkeypatch):
    from deeptutor.services.path_service import PathService

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setattr(PathService, "_instance", PathService(workspace_root=tmp_path / "data"))
    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())

    class Builder:
        def __init__(self, *args, **kwargs):
            pass

        async def build(self, **kwargs):
            return SimpleNamespace(conversation_history=[], conversation_summary="",
                                   context_text="", token_count=0, budget=0)

    async def noop(*args, **kwargs):
        pass

    monkeypatch.setattr("deeptutor.services.session.context_builder.ContextBuilder", Builder)
    monkeypatch.setattr("deeptutor.services.memory.get_memory_store", lambda: SimpleNamespace(emit=noop))
    monkeypatch.setattr(request_preparer, "_TERMINAL_CLEANUP_POLL_SECONDS", 0.001)


async def terminal_owner(tmp_path, status="completed"):
    store = SQLiteSessionStore(tmp_path / "turns.db")
    coordinator = MemoryCoordinator()
    runtime = TurnRuntimeManager(store, coordinator=coordinator, owner_id="next-worker")
    session = await store.create_session()
    lease = await coordinator.acquire_turn("previous", f"{runtime._coordination_scope}:{session['id']}", "old-worker")
    await store.begin_turn(session["id"], turn_id=lease.turn_id, owner_id=lease.owner_id,
                           fencing_token=lease.fencing_token)
    if status != "running":
        await store.transition_turn(lease.turn_id, status, expected_status="running", fencing_token=lease.fencing_token)
    return store, coordinator, runtime, session, lease


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["completed", "failed", "cancelled"])
async def test_terminal_owner_waits_for_cleanup_and_renewal_is_same_owner(tmp_path, monkeypatch, status):
    store, coordinator, runtime, session, old = await terminal_owner(tmp_path, status)
    monkeypatch.setattr(request_preparer, "_TERMINAL_CLEANUP_POLL_SECONDS", 0.001)
    waiting = asyncio.create_task(runtime._acquire_turn_after_terminal_cleanup("next", session["id"]))
    try:
        # On Windows a 10 ms timer can fire within the original 15.625 ms
        # clock tick. Cross a tick before comparing absolute lease expiries.
        await asyncio.sleep(max(0.01, 2 * time.get_clock_info("monotonic").resolution))
        assert not waiting.done()
        renewed = await coordinator.renew_turn(old)
        assert renewed.expires_at != old.expires_at
        assert await coordinator.get_session_lease(old.session_id) == renewed
        await asyncio.sleep(0.01)
        assert not waiting.done()
        await coordinator.release_turn(renewed)
        new = await asyncio.wait_for(waiting, 1)
        assert new.turn_id == "next" and new.fencing_token > old.fencing_token
        assert not await coordinator.release_turn(old)
        assert await coordinator.get_session_lease(old.session_id) == new
    finally:
        waiting.cancel()
        await asyncio.gather(waiting, return_exceptions=True)
        await runtime.close()
        await coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["running", "waiting_input"])
async def test_active_turns_are_not_queued(tmp_path, status):
    store, coordinator, runtime, session, old = await terminal_owner(tmp_path, status)
    try:
        assert await asyncio.wait_for(runtime._acquire_turn_after_terminal_cleanup("next", session["id"]), 0.5) is None
        assert await coordinator.get_session_lease(old.session_id) == old
    finally:
        await runtime.close()
        await coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ["missing", "wrong_session", "wrong_owner", "wrong_fence"])
async def test_wait_requires_exact_durable_terminal_owner(tmp_path, monkeypatch, invalid):
    store, coordinator, runtime, session, old = await terminal_owner(tmp_path)
    row = dict(await store.get_turn(old.turn_id))
    if invalid == "wrong_session":
        row["session_id"] = "another-session"
    elif invalid == "wrong_owner":
        row["owner_id"] = "another-worker"
    elif invalid == "wrong_fence":
        row["fencing_token"] += 1

    async def get_turn(_):
        return None if invalid == "missing" else row

    monkeypatch.setattr(store, "get_turn", get_turn)
    try:
        assert await runtime._acquire_turn_after_terminal_cleanup("next", session["id"]) is None
    finally:
        await runtime.close()
        await coordinator.close()


@pytest.mark.asyncio
async def test_wait_is_bounded_and_never_steals_old_lease(tmp_path, monkeypatch):
    store, coordinator, runtime, session, old = await terminal_owner(tmp_path)
    monkeypatch.setattr(request_preparer, "_TERMINAL_CLEANUP_WAIT_SECONDS", 0.02)
    try:
        with pytest.raises(RuntimeError, match="Previous turn cleanup has not finished"):
            await runtime._acquire_turn_after_terminal_cleanup("next", session["id"])
        assert await coordinator.get_session_lease(old.session_id) == old
        assert await store.get_turn("next") is None
    finally:
        await runtime.close()
        await coordinator.close()


@pytest.mark.asyncio
async def test_cancel_waiter_preserves_previous_turn_and_lease(tmp_path, monkeypatch):
    store, coordinator, runtime, session, old = await terminal_owner(tmp_path)
    waiting = asyncio.create_task(runtime._acquire_turn_after_terminal_cleanup("next", session["id"]))
    try:
        await asyncio.sleep(0.01)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        assert await coordinator.get_session_lease(old.session_id) == old
        assert await store.get_turn("next") is None
    finally:
        await runtime.close()
        await coordinator.close()


@pytest.mark.asyncio
async def test_cleanup_deadline_cannot_cancel_new_cas_after_release(tmp_path, monkeypatch):
    store, coordinator, runtime, session, old = await terminal_owner(tmp_path)
    monkeypatch.setattr(request_preparer, "_TERMINAL_CLEANUP_WAIT_SECONDS", 0.02)
    original_acquire = coordinator.acquire_turn
    calls = 0

    async def acquire(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            await coordinator.release_turn(old)
            return None  # Release raced the initial rejected CAS.
        lease = await original_acquire(*args)
        await asyncio.sleep(0.04)  # Redis acquired before its response arrived.
        return lease

    monkeypatch.setattr(coordinator, "acquire_turn", acquire)
    try:
        new = await runtime._acquire_turn_after_terminal_cleanup("next", session["id"])
        assert new is not None and calls == 2
        assert await coordinator.get_session_lease(old.session_id) == new
    finally:
        await runtime.close()
        await coordinator.close()


@pytest.mark.asyncio
async def test_cancelled_admission_releases_its_newly_acquired_lease(tmp_path, monkeypatch, runtime_env):
    store = SQLiteSessionStore(tmp_path / "cancel-admission.db")
    coordinator = MemoryCoordinator()
    runtime = TurnRuntimeManager(store, coordinator=coordinator, owner_id="worker")
    session = await store.create_session()

    async def cancel(*args, **kwargs):
        raise asyncio.CancelledError

    monkeypatch.setattr(store, "update_session_preferences", cancel)
    try:
        with pytest.raises(asyncio.CancelledError):
            await runtime.start_turn({"session_id": session["id"], "content": "hello"})
        assert await coordinator.get_session_lease(f"{runtime._coordination_scope}:{session['id']}") is None
        assert await store.get_active_turn(session["id"]) is None
    finally:
        await runtime.close()
        await coordinator.close()


@pytest.mark.asyncio
async def test_competing_followups_admit_only_one_and_do_not_wait_for_new_owner(tmp_path, monkeypatch):
    store, coordinator, runtime, session, old = await terminal_owner(tmp_path)
    monkeypatch.setattr(request_preparer, "_TERMINAL_CLEANUP_POLL_SECONDS", 0.001)
    waiters = [asyncio.create_task(runtime._acquire_turn_after_terminal_cleanup(f"next-{i}", session["id"])) for i in range(2)]
    try:
        await asyncio.sleep(0.01)
        assert all(not task.done() for task in waiters)
        await coordinator.release_turn(old)
        results = await asyncio.wait_for(asyncio.gather(*waiters), 1)
        winners = [lease for lease in results if lease is not None]
        assert len(winners) == 1 and results.count(None) == 1
        assert await coordinator.get_session_lease(old.session_id) == winners[0]
    finally:
        for task in waiters:
            task.cancel()
        await asyncio.gather(*waiters, return_exceptions=True)
        await runtime.close()
        await coordinator.close()


@pytest.mark.asyncio
async def test_memory_lookup_is_read_only_and_ignores_expired_owner():
    coordinator = MemoryCoordinator()
    old = await coordinator.acquire_turn("old", "session", "worker")
    assert await coordinator.get_session_lease("session") == old
    assert await coordinator.get_session_lease("missing") is None
    coordinator._turn_leases[old.turn_id] = replace(old, expires_at=0)
    assert await coordinator.get_session_lease("session") is None
    assert coordinator._session_turns["session"] == old.turn_id
    await coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["active", "absent", "error"])
async def test_redis_lookup_uses_one_read_only_atomic_script(mode):
    calls = []

    class Client:
        async def eval(self, script, key_count, key):
            calls.append((script, key_count, key))
            if mode == "error":
                raise OSError("unavailable")
            return [b"old", b"scope:session", b"worker", b"7", 1000] if mode == "active" else None

    coordinator = RedisCoordinator("", key_prefix="test", client=Client())
    if mode == "error":
        with pytest.raises(CoordinationUnavailableError, match="session lease lookup"):
            await coordinator.get_session_lease("scope:session")
    else:
        lease = await coordinator.get_session_lease("scope:session")
        assert (lease is None) == (mode == "absent")
        if lease:
            assert (lease.turn_id, lease.session_id, lease.owner_id, lease.fencing_token) == ("old", "scope:session", "worker", 7)
    assert calls == [(_GET_SESSION_LEASE_LUA, 1, "test:lease:session:scope:session")]
    assert "redis.call('PTTL'" in _GET_SESSION_LEASE_LUA
    assert "redis.call('HMGET'" in _GET_SESSION_LEASE_LUA


@pytest.mark.asyncio
@pytest.mark.parametrize("remote_worker", [False, True])
async def test_done_then_immediate_followup_waits_for_slow_title_without_journal_conflict(tmp_path, monkeypatch, runtime_env, remote_worker):
    title_started, release_title, next_started, release_next = (asyncio.Event() for _ in range(4))

    class Engine:
        async def execute(self, context):
            if context.user_message == "second":
                next_started.set()
                await release_next.wait()
            yield StreamEvent(type=StreamEventType.CONTENT, content="answer", source="chat")
            yield StreamEvent(type=StreamEventType.DONE, source="chat")

    coordinator = MemoryCoordinator(lease_ttl_seconds=5)
    store = SQLiteSessionStore(tmp_path / "runtime.db")
    owner = TurnRuntimeManager(store, coordinator=coordinator, owner_id="owner", turn_engine=Engine())
    other = TurnRuntimeManager(SQLiteSessionStore(store.db_path), coordinator=coordinator, owner_id="other", turn_engine=Engine())
    followup = other if remote_worker else owner

    async def slow_title(*, execution, session_id, **kwargs):
        if execution.payload["content"] != "first":
            return
        title_started.set()
        await release_title.wait()
        await store.update_session_title(session_id, "safe title")
        await owner._publish_live_event(execution, StreamEvent(type=StreamEventType.SESSION_META, stage="title", content="safe title", metadata={"title": "safe title"}))

    monkeypatch.setattr(owner, "_maybe_generate_session_title", slow_title)
    monkeypatch.setattr(other, "_maybe_generate_session_title", slow_title)
    app = TurnApplicationService(SimpleNamespace(get=lambda: store), SimpleNamespace(get=lambda _store: owner), coordinator)
    session, first = await owner.start_turn({"content": "first", "tools": [], "knowledge_bases": []})
    events = []
    done_seen = asyncio.Event()

    async def collect():
        async for event in app.subscribe_turn(first["id"]):
            events.append(event)
            if event["type"] == "done":
                done_seen.set()

    consumer = asyncio.create_task(collect())
    waiter = None
    try:
        await asyncio.wait_for(done_seen.wait(), 3)
        await asyncio.wait_for(title_started.wait(), 3)
        old_lease = await coordinator.get_lease(first["id"])
        assert old_lease is not None
        old_execution = owner._executions[first["id"]]
        old_task = old_execution.task
        assert (await store.get_turn(first["id"]))["status"] == "completed"
        waiter = asyncio.create_task(followup.start_turn({"session_id": session["id"], "content": "second", "tools": [], "knowledge_bases": []}))
        await asyncio.sleep(0.03)
        assert not waiter.done() and not next_started.is_set()
        assert await coordinator.get_lease(first["id"]) is not None
        release_title.set()
        _, second = await asyncio.wait_for(waiter, 3)
        await asyncio.wait_for(next_started.wait(), 3)
        await asyncio.wait_for(old_task, 3)
        await asyncio.wait_for(consumer, 3)
        durable = await store.get_turn_events(first["id"])
        assert [event["seq"] for event in durable] == list(range(1, len(durable) + 1))
        assert durable == events
        assert "_reply_language" not in events[0]["metadata"]
        done_position = next(i for i, event in enumerate(durable) if event["type"] == "done")
        assert durable[done_position + 1]["type"] == "session_meta"
        assert (await store.get_session(session["id"]))["title"] == "safe title"
        new_lease = await coordinator.get_lease(second["id"])
        assert new_lease is not None and new_lease.fencing_token > old_lease.fencing_token
        assert not await coordinator.release_turn(old_lease)
        assert await coordinator.get_lease(second["id"]) == new_lease
        assert not old_execution.lease_lost
        release_next.set()
        await asyncio.wait_for(followup._executions[second["id"]].task, 3)
    finally:
        release_title.set()
        release_next.set()
        if waiter and not waiter.done():
            waiter.cancel()
        await asyncio.gather(consumer, *([waiter] if waiter else []), return_exceptions=True)
        await owner.close()
        await other.close()
        await coordinator.close()
