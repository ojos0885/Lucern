"""Check ownership, retries, exact local-month edges, and concurrent batch allowances."""

from datetime import datetime
import json
from pathlib import Path
import sqlite3

import pytest

from deeptutor.services.llm import usage_ledger
from deeptutor.services.llm.billing_prices import begin_billing
from deeptutor.services.model_router.budget import BudgetExceeded, month_spend
from deeptutor.services.settings import billing_report


def call(id, stamp, operation="batch"):
    price = {
        "schema_version": 1,
        "currency": "CNY",
        "price_id": "test",
        "unit_tokens": 1000000,
        "source": "user_price",
        "valid_from": 0,
        "observed_at": 0,
        "expires_at": 2**34,
        "model": "fixture",
        "channel": "test",
        "rates": {key: ["1", "1"] for key in ("input", "output", "cache_read", "cache_write")},
    }
    return {
        "call_id": id,
        "model": "fixture",
        "provider": "fixture",
        "operation_id": operation,
        "status": "completed",
        "estimated": False,
        "total_tokens": 1_000_000,
        "prompt_tokens": 1_000_000,
        "completion_tokens": 0,
        "billing": {"schema_version": 1, "state": "pending", "price": price, "identity": None},
    }


def test_ledger_legacy_backfill_retry_month_boundary_and_account(tmp_path):
    db = tmp_path / "usage.sqlite3"
    begin, end = billing_report.month_bounds("2026-11", "Asia/Kathmandu")
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE llm_calls(call_id TEXT PRIMARY KEY,started_at REAL,session_id TEXT,turn_id TEXT,source TEXT,usage_json TEXT)"
        )
        conn.execute(
            "INSERT INTO llm_calls VALUES(?,?,?,?,?,?)",
            ("legacy", begin - 1, "", "", "", json.dumps(call("legacy", begin - 1))),
        )
    for key, stamp in (("in", begin), ("in", begin), ("out", end)):
        usage_ledger.record_call(db, call(key, stamp), started_at=stamp)
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT sum(call_count) FROM usage_rollups_hourly").fetchone()[0] == 3
        assert month_spend(conn, begin, end, "CNY") == 1_000_000
        assert month_spend(conn, begin, end, "USD") == 0
    assert not (tmp_path / "different-owner" / "usage.sqlite3").exists()


def test_reservations_caps_and_local_exception(tmp_path):
    db = tmp_path / "usage.sqlite3"
    first = call("one", 100)
    usage_ledger.record_call_started(db, {**first, "_budget": (None, 3_000_000, 0)}, started_at=100)
    with pytest.raises(BudgetExceeded, match="operation_budget_exceeded"):
        usage_ledger.record_call_started(
            db, {**call("two", 101), "_budget": (None, 3_000_000, 0)}, started_at=101
        )
    usage_ledger.record_call(db, first, started_at=100)
    usage_ledger.record_call_started(
        db, {**call("two", 101), "_budget": (None, 3_000_000, 0)}, started_at=101
    )
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT count(*) FROM usage_reservations").fetchone()[0] == 1
    policy = {"currency": "CNY", "amount": "1", "timezone": "UTC", "hard_stop": True}
    with pytest.raises(BudgetExceeded, match="monthly"):
        usage_ledger.record_call_started(
            db, {**call("three", 102), "_budget": (policy, 1, 0)}, started_at=102
        )
    local = call("local", 103)
    local["billing"]["identity"] = {"channel": "local", "transport_revision": "0" * 64}
    usage_ledger.record_call_started(db, {**local, "_budget": (policy, 1, 0)}, started_at=103)


def test_monthly_levels(tmp_path):
    from deeptutor.services.model_router.budget import level

    db = tmp_path / "usage.sqlite3"
    usage_ledger.record_call(db, call("one", 100), started_at=100)
    with sqlite3.connect(db) as c:

        def status(amount, hard=False):
            return level(
                c, {"amount": amount, "currency": "CNY", "timezone": "UTC", "hard_stop": hard}, 100
            )

        assert status("1.26") == 0
        assert status("1.25") == 1
        assert status("1.05") == 2
        assert status("1.00") == 2
        assert status("1.00", True) == 3


def test_large_month_paginates_without_losing_partial_hour(monkeypatch, tmp_path):
    db = tmp_path / "usage.sqlite3"
    start, _ = billing_report.month_bounds("2026-11", "UTC")
    raw = json.dumps(call("old", start))
    with sqlite3.connect(db) as c:
        c.execute(
            "CREATE TABLE llm_calls(call_id TEXT PRIMARY KEY,started_at REAL,session_id TEXT,turn_id TEXT,source TEXT,usage_json TEXT)"
        )
        c.executemany(
            "INSERT INTO llm_calls VALUES(?,?,?,?,?,?)",
            ((str(i), start + i, "", "", "", raw) for i in range(10003)),
        )
    monkeypatch.setattr(billing_report, "ledger_path", lambda: db)
    page = billing_report.report("2026-11", "UTC", offset=10_000, limit=2)
    assert page["summary"]["total_calls"] == 10003 and len(page["rows"]) == 2
    assert page["has_more"] and len(page["groups"]) == 1


@pytest.mark.asyncio
async def test_whole_brief_synthesizes_across_provider_limit_and_preserves_frames(tmp_path):
    import io
    import wave

    from deeptutor.services.practice.audio_overview import _synthesize_via_unified_engine

    chunks = []

    async def synth(text, voice):
        chunks.append(text)
        audio = io.BytesIO()
        with wave.open(audio, "wb") as w:
            w.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            w.writeframes(b"ab" * len(text))
        return audio.getvalue(), "audio/wav"

    script = "Unit A. " * 1080
    await _synthesize_via_unified_engine(
        segments=[{"text": script, "kind": "monologue", "pause_seconds": 0.0}],
        language="en",
        voice="host",
        directory=tmp_path,
        brief_id="lesson",
        tts_caller=synth,
    )
    assert len(chunks) >= 2
    assert "".join(chunks).count("Unit A.") == 1080
    assert max(map(len, chunks)) <= 4096
    with wave.open(str(tmp_path / "lesson.wav"), "rb") as r:
        assert r.getnframes() == sum(len(c) for c in chunks)


def test_audio_lru_counts_two_workspaces_of_one_owner(tmp_path):
    import os

    from deeptutor.services.media_budget import audio_cache_prune

    root = tmp_path / "owner-a" / "audio_brief_cache"
    dirs = [root / (letter * 24) for letter in "ab"]
    for directory in dirs:
        directory.mkdir(parents=True)
    for i, directory in enumerate(dirs):
        clip = directory / "sample.mp3"
        clip.write_bytes(b"audio")
        os.utime(clip, (100 + i, 100 + i))
    audio_cache_prune(dirs[1], now=102, max_bytes=6)
    assert not (dirs[0] / "sample.mp3").exists()
    assert (dirs[1] / "sample.mp3").read_bytes() == b"audio"


def test_total_only_unknown_and_hard_stop_retains_exposure(tmp_path):
    from deeptutor.services.llm.billing_prices import settle_billing
    from deeptutor.services.llm.usage_frame import usage_breakdown

    db = tmp_path / "usage.sqlite3"
    policy = {"currency": "CNY", "amount": "1", "timezone": "UTC", "hard_stop": True}
    first = call("one", 100)
    counts = usage_breakdown(usage_breakdown({"total_tokens": 900}))
    assert counts["total_tokens"] == 900 and "reasoning_tokens" not in counts
    cost = settle_billing(first["billing"], counts, False)
    assert cost["state"] == "unknown" and cost["reason"] == "usage_split_unknown"
    assert cost["cost"] is None
    for price, bound, reason in [
        (None, 10, "price_unknown"),
        ({**first["billing"]["price"], "currency": "USD"}, 10, "currency_mismatch"),
        (first["billing"]["price"], None, "limit_required"),
    ]:
        attempt = {**first, "billing": {**first["billing"], "price": price}}
        with pytest.raises(BudgetExceeded, match=reason):
            usage_ledger.record_call_started(db, {**attempt, "_budget": (policy, 1, bound)}, started_at=100)
    usage_ledger.record_call_started(db, {**first, "_budget": (policy, 1, 600000)}, started_at=100)
    usage_ledger.record_call(db, {**first, **counts}, started_at=100)
    usage_ledger.record_call(db, first, started_at=100)
    assert usage_ledger.unresolved_call_records(0, 1000, path=db) == []
    with pytest.raises(BudgetExceeded, match="monthly"):
        usage_ledger.record_call_started(
            db, {**call("next", 101), "_budget": (policy, 1, 600000)}, started_at=101
        )
