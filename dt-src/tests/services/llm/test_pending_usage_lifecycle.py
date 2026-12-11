import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from deeptutor.services.llm import metrics
from deeptutor.services.llm import usage_ledger as ledger
from deeptutor.services.llm.attribution import call_attribution_scope


def pending(path=None):
    return ledger.unresolved_call_records(0, 9999999999, path=path)


def test_start_survives_new_reader_without_fabricated_usage():
    with call_attribution_scope(
        operation_id="op",
        profile_id="profile",
        model_id="model",
        task_kind="chat",
        source_reference={"material_id": "book"},
    ):
        meter = metrics.CallMeasurement(
            model="requested", provider="provider", messages="private prompt"
        )
    rows = pending()
    assert len(rows) == 1 and rows[0]["call_id"] == meter.call_id
    assert rows[0]["profile_id"] == "profile" and rows[0]["requested_model"] == "requested"
    assert rows[0]["usage_state"] == "unresolved" and rows[0]["reported_usage"] is None
    assert rows[0]["provider_submission"] == "unknown"
    assert "total_tokens" not in rows[0] and "estimated" not in rows[0]
    assert ledger.usage_records(0, 9999999999) == []
    assert ledger.unresolved_call_count(0, 9999999999) == 1


def test_final_record_and_start_removal_are_atomic_and_idempotent():
    meter = metrics.CallMeasurement(model="model")
    response = NS(
        model="served",
        usage={
            "prompt_tokens": 10,
            "completion_tokens": 4,
            "prompt_tokens_details": {"cached_tokens": 3},
            "completion_tokens_details": {"reasoning_tokens": 2},
        },
    )
    meter.finish(response)
    meter.finish(NS(usage={"prompt_tokens": 999, "completion_tokens": 999}))
    assert pending() == []
    records = ledger.usage_records(0, 9999999999)
    assert len(records) == 1
    call = records[0]["summaries"][0]["call_details"][0]
    assert call["total_tokens"] == 14 and call["reasoning_tokens"] == 2
    assert call["cache_read_input_tokens"] == 3 and call["estimated"] is False
    ledger.record_call_started(
        ledger.ledger_path(), {"call_id": meter.call_id}, started_at=meter.started_at
    )
    assert pending() == []  # A delayed duplicate start cannot resurrect a final call.


def test_final_write_failure_retains_start_and_actual_in_memory_usage():
    collector = metrics.TurnUsage(session_id="session", turn_id="turn", source="chat")
    token = metrics.current_usage.set(collector)
    try:
        meter = metrics.CallMeasurement(model="model")
        path = ledger.ledger_path()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TRIGGER reject_final BEFORE INSERT ON llm_calls BEGIN SELECT RAISE(ABORT, 'fixture failure'); END"
            )
        meter.finish(NS(usage={"prompt_tokens": 10, "completion_tokens": 2}))
        assert collector.summary()["total_tokens"] == 12
        assert len(pending()) == 1
        assert ledger.usage_records(0, 9999999999) == []
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DROP TRIGGER reject_final")
        ledger.record_call(
            path,
            collector.calls[0],
            started_at=meter.started_at,
            session_id="session",
            turn_id="turn",
            source="chat",
        )
        assert pending() == []
    finally:
        metrics.current_usage.reset(token)


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["record_call_started", "ledger_path"])
async def test_missing_durable_start_prevents_transport_without_leaking_operation_pending(
    monkeypatch, target
):
    def unavailable(*args, **kwargs):
        raise OSError("fixture storage unavailable")

    monkeypatch.setattr(ledger, target, unavailable)
    provider = AsyncMock()
    with metrics.operation_usage_scope(task_kind="chat") as operation:
        with pytest.raises(ledger.UsageLedgerUnavailableError, match="no provider request"):
            await metrics.measure_provider_call(provider, model="test")
        assert operation.receipt()["pending_calls"] == 0
    provider.assert_not_awaited()
    assert metrics.measurement_active.get() is False


@pytest.mark.asyncio
async def test_native_client_does_not_send_when_start_record_fails(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError("fixture")

    monkeypatch.setattr(ledger, "record_call_started", unavailable)
    create = AsyncMock()
    client = metrics.instrument_client(NS(chat=NS(completions=NS(create=create))), model="test")
    with pytest.raises(ledger.UsageLedgerUnavailableError):
        await client.chat.completions.create(messages=[])
    create.assert_not_awaited()


@pytest.mark.asyncio
async def test_provider_observes_start_before_any_work_and_cancellation_finalizes():
    async def provider(**kwargs):
        assert len(pending()) == 1
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await metrics.measure_provider_call(provider, model="test")
    assert pending() == []
    call = ledger.usage_records(0, 9999999999)[0]["summaries"][0]["call_details"][0]
    assert call["status"] == "interrupted" and call["estimated"] is True


@pytest.mark.asyncio
async def test_nested_metering_creates_exactly_one_pending_and_final_row():
    async def inner(**kwargs):
        assert len(pending()) == 1
        return NS(
            content="ok", finish_reason="stop", usage={"prompt_tokens": 2, "completion_tokens": 1}
        )

    async def outer(**kwargs):
        return await metrics.measure_provider_call(inner, model="nested")

    await metrics.measure_provider_call(outer, model="outer")
    assert pending() == [] and len(ledger.usage_records(0, 9999999999)) == 1


def test_rollback_writer_can_use_six_positional_columns_and_settle_start(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    ledger.record_call_started(path, {"call_id": "legacy"}, started_at=1)
    raw = json.dumps(
        {
            "call_id": "legacy",
            "model": "old",
            "status": "completed",
            "estimated": False,
            "prompt_tokens": 3,
            "completion_tokens": 1,
            "total_tokens": 4,
        }
    )
    with closing(sqlite3.connect(path)) as db, db:
        assert len(db.execute("PRAGMA table_info(llm_calls)").fetchall()) == 6
        db.execute(
            "INSERT OR IGNORE INTO llm_calls VALUES (?,?,?,?,?,?)",
            ("legacy", 1, "s", "t", "chat", raw),
        )
        assert db.execute("SELECT COUNT(*) FROM llm_call_starts").fetchone()[0] == 1
    assert pending(path) == [] and ledger.unresolved_call_count(0, 99, path=path) == 0
    ledger.record_call(path, {"call_id": "legacy", "total_tokens": 999}, started_at=1)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT usage_json FROM llm_calls").fetchone()[0] == raw
        assert db.execute("SELECT COUNT(*) FROM llm_call_starts").fetchone()[0] == 0


def test_missing_and_old_database_read_does_not_migrate_or_create(tmp_path):
    path = tmp_path / "old.sqlite3"
    assert pending(path) == [] and not path.exists()
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "CREATE TABLE llm_calls (call_id TEXT PRIMARY KEY,started_at REAL,session_id TEXT,turn_id TEXT,source TEXT,usage_json TEXT)"
        )
    before = path.read_bytes()
    assert pending(path) == [] and ledger.unresolved_call_count(0, 99, path=path) == 0
    assert path.read_bytes() == before


def test_parallel_starts_finishes_and_duplicates_keep_first_usage(tmp_path):
    path = tmp_path / "concurrent.sqlite3"

    def worker(i):
        call = {"call_id": f"c-{i}", "model": "test"}
        ledger.record_call_started(path, call, started_at=i)
        ledger.record_call_started(path, call, started_at=i)
        if i % 2 == 0:
            final = {
                **call,
                "status": "completed",
                "estimated": False,
                "prompt_tokens": 5,
                "completion_tokens": 2,
                "total_tokens": 7,
            }
            ledger.record_call(path, final, started_at=i)
            ledger.record_call(path, {**final, "total_tokens": 999}, started_at=i)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(worker, range(32)))
    assert len(pending(path)) == 16 and ledger.unresolved_call_count(0, 99, path=path) == 16
    records = ledger.usage_records(0, 99, path=path)
    assert len(records) == 16
    assert sum(r["summaries"][0]["total_tokens"] for r in records) == 112


def test_pending_privacy_and_half_open_time_range(tmp_path):
    path = tmp_path / "usage.sqlite3"
    ledger.record_call_started(
        path,
        {
            "call_id": "call",
            "model": "https://private.invalid/key",
            "provider": "sk-secret",
            "prompt": "private question",
            "response": "private answer",
            "total_tokens": 999,
            "profile_id": "profile",
            "source_reference": {"material_id": "book", "url": "https://private.invalid"},
        },
        started_at=10,
        session_id="session",
        turn_id="turn",
        source="chat",
    )
    assert ledger.unresolved_call_count(0, 10, path=path) == 0
    assert ledger.unresolved_call_count(10, 11, path=path) == 1
    row = pending(path)[0]
    assert row["model"] is None and row["provider"] is None
    assert row["source_reference"] == {"material_id": "book"}
    assert "prompt" not in row and "total_tokens" not in row
    with closing(sqlite3.connect(path)) as db:
        raw = db.execute("SELECT metadata_json FROM llm_call_starts").fetchone()[0]
    assert all(value not in raw for value in ["private", "sk-secret", "999"])


@pytest.mark.asyncio
async def test_usage_endpoint_exposes_unresolved_count_separately(monkeypatch):
    from deeptutor.api.routers.settings_domains.diagnostics import get_usage_statistics

    store = NS(usage_records=AsyncMock(return_value=[]))
    monkeypatch.setattr("deeptutor.services.session.get_session_store", lambda: store)
    stamp = datetime(2026, 6, 1, tzinfo=timezone.utc).timestamp()
    ledger.record_call_started(ledger.ledger_path(), {"call_id": "unresolved"}, started_at=stamp)
    ledger.record_call(
        ledger.ledger_path(),
        {
            "call_id": "done",
            "status": "completed",
            "estimated": False,
            "prompt_tokens": 10,
            "completion_tokens": 2,
            "total_tokens": 12,
        },
        started_at=stamp,
    )
    result = await get_usage_statistics(year=2026, timezone="UTC")
    assert result.unresolved_calls == 1
    assert result.totals.total_calls == 1 and result.totals.total_tokens == 12
    other = await get_usage_statistics(year=2025, timezone="UTC")
    assert other.unresolved_calls == other.totals.total_calls == 0
