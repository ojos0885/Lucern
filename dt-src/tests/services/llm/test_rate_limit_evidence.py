"""HTTP evidence contains only verified numeric metadata, not provider prose."""

from datetime import datetime, timezone
from email.utils import format_datetime
import json
import sqlite3

import pytest

from deeptutor.services.llm import usage_ledger
from deeptutor.services.llm.rate_limit_evidence import (
    sanitize_upstream_rate_limit,
    upstream_rate_limit_evidence,
)

NOW = 1794988800.0


@pytest.mark.parametrize(
    "header,delay",
    [
        ("7", 7.0),
        ("0", 0.0),
        (" 60 ", 60.0),
        ("86400", 86400.0),
        ("604800", 604800.0),
        (format_datetime(datetime.fromtimestamp(NOW + 80, timezone.utc), usegmt=True), 80.0),
    ],
)
def test_retry_after_valid_delay_or_future_date(header, delay):
    value = upstream_rate_limit_evidence(header, observed_at=NOW)
    assert value == {
        "schema_version": 1,
        "http_status": 429,
        "observed_at": NOW,
        "retry_after_seconds": delay,
        "retry_at": NOW + delay,
    }


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "private upstream text",
        "-1",
        "1.5",
        "NaN",
        "Inf",
        "1e3",
        "604801",
        "9" * 129,
        "9" * 128,
        True,
        3,
        "3\n",
        "3\x00",
        "３",
        format_datetime(datetime.fromtimestamp(NOW - 1, timezone.utc), usegmt=True),
        format_datetime(datetime.fromtimestamp(NOW, timezone.utc), usegmt=True),
        "Wed, 18 Nov 2026 08:01:00",
        "Wed, 18 Nov 2026 08:01:20 GMT unexpected",
        "18 Nov 2026 08:01:20 GMT",
        "Wed, 18 Nov 2026 08:01:20 GMT, 60",
        "Wed, 18 Nov 2026 08:01:20 +0000",
        "Wed, 18 Nov 2026 08:01:20 UTC",
        "Thu, 18 Nov 2026 08:01:20 GMT",
        "Wednesday, 18-Nov-26 08:01:20 GMT",
        "Wed Nov 18 08:01:20 2026",
    ],
)
def test_unknown_or_expired_header_never_infers_wait(header):
    value = upstream_rate_limit_evidence(header, observed_at=NOW)
    assert value["http_status"] == 429 and value["observed_at"] == NOW
    assert value["retry_after_seconds"] is value["retry_at"] is None


@pytest.mark.parametrize("value", [None, True, -1, float("nan"), float("inf"), 10**400])
def test_invalid_observation_clock_not_persisted(value):
    assert upstream_rate_limit_evidence("7", observed_at=value) is None


def test_safe_reader_drops_forbidden_fields_and_keeps_historical_wait():
    value = upstream_rate_limit_evidence("7", observed_at=NOW)
    value.update(
        raw="private", headers={"authorization": "private"}, account="private", ip="private"
    )
    safe = sanitize_upstream_rate_limit(value, started_at=NOW - 1, now=NOW + 100)
    assert safe == upstream_rate_limit_evidence("7", observed_at=NOW)
    assert "private" not in json.dumps(safe)


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", True),
        ("schema_version", 2),
        ("http_status", 404),
        ("http_status", "429"),
        ("observed_at", NOW - 2),
        ("observed_at", NOW + 1),
        ("observed_at", float("nan")),
    ],
)
def test_untrusted_record_rejected(field, value):
    evidence = upstream_rate_limit_evidence("7", observed_at=NOW)
    evidence[field] = value
    assert sanitize_upstream_rate_limit(evidence, started_at=NOW - 1, now=NOW) is None


@pytest.mark.parametrize(
    "seconds,retry_at",
    [
        (True, NOW + 1),
        (7, NOW - 1),
        (7, NOW + 8),
        (None, NOW + 7),
        ("7", NOW + 7),
        (7, float("inf")),
        (604801, NOW + 604801),
        (10**400, 10**400),
    ],
)
def test_invalid_wait_keeps_known_429_but_unknown_wait(seconds, retry_at):
    evidence = upstream_rate_limit_evidence("7", observed_at=NOW)
    evidence.update(retry_after_seconds=seconds, retry_at=retry_at)
    safe = sanitize_upstream_rate_limit(evidence, started_at=NOW - 1, now=NOW)
    assert safe["observed_at"] == NOW
    assert safe["retry_after_seconds"] is safe["retry_at"] is None


def test_ledger_whitelist_idempotency_and_no_old_backfill(tmp_path, monkeypatch):
    monkeypatch.setattr(usage_ledger.time, "time", lambda: NOW + 1)
    db = tmp_path / "usage.sqlite3"
    evidence = upstream_rate_limit_evidence("7", observed_at=NOW)
    value = {
        "call_id": "new",
        "provider": "kilo_free",
        "status": "failed",
        "upstream_rate_limit": {**evidence, "raw": "private", "headers": {"secret": "private"}},
    }
    usage_ledger.record_call(db, value, started_at=NOW - 1)
    usage_ledger.record_call(
        db,
        {**value, "upstream_rate_limit": upstream_rate_limit_evidence("9", observed_at=NOW)},
        started_at=NOW - 1,
    )
    for code in [404, 429]:
        usage_ledger.record_call(
            db,
            {
                "call_id": f"old-{code}",
                "provider": "kilo_free",
                "status": "failed",
                "status_code": code,
                "retry_after": "8",
            },
            started_at=NOW - 1,
        )
    usage_ledger.record_call(
        db, {**value, "call_id": "other-provider", "provider": "openai"}, started_at=NOW - 1
    )
    with sqlite3.connect(db) as conn:
        rows = {
            r[0]: json.loads(r[1]) for r in conn.execute("SELECT call_id,usage_json FROM llm_calls")
        }
    assert rows["new"]["upstream_rate_limit"] == evidence
    assert all(
        "upstream_rate_limit" not in rows[k] for k in ["old-404", "old-429", "other-provider"]
    )
    assert "private" not in json.dumps(rows)
    assert len(rows) == 4


@pytest.mark.parametrize("status", ["completed", "interrupted", "running", "unknown", None])
def test_ledger_rejects_evidence_on_non_failed_terminal_state(tmp_path, monkeypatch, status):
    monkeypatch.setattr(usage_ledger.time, "time", lambda: NOW + 1)
    db = tmp_path / "usage.sqlite3"
    usage_ledger.record_call(
        db,
        {
            "call_id": "invalid-state",
            "provider": "kilo_free",
            "status": status,
            "upstream_rate_limit": upstream_rate_limit_evidence("80", observed_at=NOW),
        },
        started_at=NOW - 1,
    )
    with sqlite3.connect(db) as conn:
        value = json.loads(conn.execute("SELECT usage_json FROM llm_calls").fetchone()[0])
    assert "upstream_rate_limit" not in value
