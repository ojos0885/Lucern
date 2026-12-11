import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from deeptutor.api.routers import sessions
from deeptutor.services.llm import metrics, turn_performance as perf, usage_ledger as ledger
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.settings import billing_policy


@pytest.mark.asyncio
async def test_turn_admission_markers_reported_and_pending_calls(tmp_path, monkeypatch):
    path = tmp_path / "usage.sqlite3"
    monkeypatch.setattr(ledger, "ledger_path", lambda: path)
    store = SQLiteSessionStore(tmp_path / "sessions.db")
    monkeypatch.setattr(sessions, "get_session_store", lambda: store)
    sid = (await store.create_session())["id"]
    turn = await store.create_turn(sid, "immersive_reading")
    tid, start = turn["id"], turn["created_at"]
    policy = {
        "version": 2,
        "budget": {"amount": "10", "currency": "CNY", "threshold_percent": 80, "timezone": "UTC"},
    }
    monkeypatch.setattr(billing_policy, "read_policy", lambda: policy)
    perf.capture_turn_budget(sid, tid)
    policy.update(version=3, budget=None)
    perf.capture_turn_budget(sid, tid)
    events = [
        {
            "type": "session",
            "source": "turn_runtime",
            "metadata": {"video_study_source": {"config": {"video_study_task": "article"}}},
        },
        {"type": "content", "content": "early commentary"},
        {"type": "tool_result", "content": "tool output"},
        {
            "type": "content",
            "content": "private",
            "metadata": {"call_id": "x", "call_kind": "reason"},
        },
        {"type": "content", "content": "   "},
        {
            "type": "content",
            "content": "article",
            "metadata": {"call_id": "y", "call_kind": "llm_final_response"},
        },
    ]
    for i, event in enumerate(events, 1):
        await store.append_turn_event(tid, {**event, "timestamp": start + i})
    for db_sid, db_tid, call, estimated, status in (
        (sid, tid, "reported", False, "completed"),
        (sid, tid, "estimate", True, "completed"),
        (sid, tid, "unconfirmed", True, "interrupted"),
        ("other", tid, "other_sid", False, "completed"),
        (sid, "other", "other_tid", False, "completed"),
    ):
        ledger.record_call(
            path,
            {
                "call_id": call,
                "operation_id": "op",
                "model": "model",
                "estimated": estimated,
                "status": status,
                "total_tokens": 17,
                "stream_open_seconds": 1,
                "ttft_seconds": 3,
                "reasoning_tokens": 2,
                "cache_read_input_tokens": 0,
            },
            started_at=start,
            session_id=db_sid,
            turn_id=db_tid,
        )
    ledger.record_call_started(
        path, {"call_id": "pending"}, started_at=start, session_id=sid, turn_id=tid
    )
    # An older six-column writer can finish without deleting its start marker.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "INSERT INTO llm_call_starts VALUES (?,?,?,?,?,?)",
            ("reported", start, sid, tid, "", "{}"),
        )
    data = await sessions.get_turn_performance(sid, tid)
    assert data.task_kind == "video_article" and data.first_answer_event_seconds == pytest.approx(6)
    assert data.wall_seconds is None and data.ledger_status == "available"
    assert (data.reported_tokens, data.estimated_tokens, data.pending_calls) == (17, 17, 2)
    indexed = {row.call_id: row for row in data.calls}
    assert set(indexed) == {"reported", "estimate", "unconfirmed", "pending"}
    assert indexed["reported"].open_to_first_delta_seconds == 2
    assert indexed["reported"].cache_read_input_tokens == 0
    assert (
        indexed["estimate"].cache_read_input_tokens is None
        and indexed["pending"].total_tokens is None
    )
    assert (
        indexed["unconfirmed"].usage_state == "unconfirmed"
        and indexed["unconfirmed"].total_tokens is None
    )
    assert (
        data.budget.status == "configured"
        and data.budget.amount == "10"
        and data.budget.policy_version == 2
    )
    assert "private" not in data.model_dump_json()
    with pytest.raises(HTTPException) as exc:
        await sessions.get_turn_performance("other", tid)
    assert exc.value.status_code == 404
    monkeypatch.setattr(perf, "get_current_user", lambda: SimpleNamespace(is_admin=False))
    assert (await sessions.get_turn_performance(sid, tid)).budget == perf.TurnBudget(
        status="restricted"
    )
    backup_store = SimpleNamespace(get_turn_events=store.get_turn_events)
    assert await perf._markers(backup_store, tid) == await perf._markers(store, tid)


@pytest.mark.asyncio
async def test_legacy_and_unavailable_measurements(tmp_path, monkeypatch):
    path = tmp_path / "usage.sqlite3"
    monkeypatch.setattr(ledger, "ledger_path", lambda: path)
    store = SQLiteSessionStore(tmp_path / "sessions.db")
    sid = (await store.create_session())["id"]
    turn = await store.create_turn(sid, "chat")
    old = await perf.performance_for_turn(store, turn)
    assert old.budget.status == "unrecorded" and old.ledger_status == "unrecorded"
    assert old.reported_tokens is None and old.pending_calls is None
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE llm_calls(call_id,started_at,session_id,turn_id,source,usage_json)"
        )
        db.execute(
            "INSERT INTO llm_calls VALUES (?,?,?,?,?,?)",
            (
                "legacy",
                100,
                sid,
                turn["id"],
                "chat",
                json.dumps({"status": "completed", "estimated": False, "total_tokens": 3}),
            ),
        )
    data = await perf.performance_for_turn(store, turn)
    assert data.reported_tokens == 3 and data.first_answer_event_seconds is None
    assert (
        data.calls[0].stream_open_seconds is None and data.calls[0].cache_read_input_tokens is None
    )
    path.write_bytes(b"unreadable")
    data = await perf.performance_for_turn(store, turn)
    assert (
        data.ledger_status == "unavailable"
        and data.reported_tokens is None
        and data.pending_calls is None
    )


@pytest.mark.asyncio
async def test_stream_open_then_reasoning_before_visible_text(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "ledger_path", lambda: tmp_path / "usage.sqlite3")
    collector = metrics.TurnUsage(session_id="s", turn_id="t", source="chat")
    token = metrics.current_usage.set(collector)

    async def callback(_):
        pass

    async def provider(**kwargs):
        metrics.note_stream_open()
        await kwargs["on_reasoning_delta"]("internal")
        metrics.note_stream_open()
        return SimpleNamespace(
            usage={"prompt_tokens": 2, "completion_tokens": 1}, finish_reason="stop"
        )

    try:
        await metrics.measure_provider_call(provider, model="model", on_reasoning_delta=callback)
    finally:
        metrics.current_usage.reset(token)
    calls, _ = perf._ledger_for_turn("s", "t")
    assert len(calls) == 1 and calls[0].usage_state == "reported"
    assert (
        0
        <= calls[0].stream_open_seconds
        <= calls[0].first_model_delta_seconds
        <= calls[0].duration_seconds
    )
    assert calls[0].cache_read_input_tokens is None
