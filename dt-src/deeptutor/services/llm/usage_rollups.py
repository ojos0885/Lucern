"""Hourly per-owner usage totals. The enclosing ledger transaction owns all writes."""

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
import json

from .attribution import safe_identifier
from .billing_prices import safe_billing, settle_billing

_DIMENSIONS = (
    "hour_utc",
    "modality",
    "tier",
    "task_kind",
    "provider_id",
    "model",
    "material_id",
    "currency",
)
_METRICS = (
    "call_count",
    "priced_calls",
    "unpriced_calls",
    "downgraded_calls",
    "prompt_tokens",
    "completion_tokens",
    "cache_read_tokens",
    "reasoning_tokens",
    "cost_lower_micros",
    "cost_upper_micros",
    "cache_saved_micros",
)
_SCHEMA = (
    "CREATE TABLE usage_rollups_hourly(hour_utc INTEGER NOT NULL, "
    + ", ".join(name + " TEXT NOT NULL" for name in _DIMENSIONS[1:])
    + ", "
    + ", ".join(name + " INTEGER NOT NULL DEFAULT 0" for name in _METRICS)
    + ", PRIMARY KEY("
    + ",".join(_DIMENSIONS)
    + ")) WITHOUT ROWID"
)
_UPSERT = """
    INSERT INTO usage_rollups_hourly VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT DO UPDATE SET
        call_count=call_count+excluded.call_count,
        priced_calls=priced_calls+excluded.priced_calls,
        unpriced_calls=unpriced_calls+excluded.unpriced_calls,
        downgraded_calls=downgraded_calls+excluded.downgraded_calls,
        prompt_tokens=prompt_tokens+excluded.prompt_tokens,
        completion_tokens=completion_tokens+excluded.completion_tokens,
        cache_read_tokens=cache_read_tokens+excluded.cache_read_tokens,
        reasoning_tokens=reasoning_tokens+excluded.reasoning_tokens,
        cost_lower_micros=cost_lower_micros+excluded.cost_lower_micros,
        cost_upper_micros=cost_upper_micros+excluded.cost_upper_micros,
        cache_saved_micros=cache_saved_micros+excluded.cache_saved_micros
"""


def initialize(conn):
    conn.execute(_SCHEMA)
    conn.execute(
        "CREATE TABLE usage_reservations(call_id TEXT PRIMARY KEY, operation_id TEXT, currency TEXT NOT NULL, upper_micros INTEGER NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX usage_reservation_operation ON usage_reservations(operation_id,currency)"
    )
    conn.execute(
        "CREATE TABLE usage_rollup_state (id INTEGER PRIMARY KEY CHECK(id=1), last_rowid INTEGER NOT NULL)"
    )
    conn.execute("INSERT INTO usage_rollup_state VALUES(1, 0)")


def _micros(amount, rounding):
    return int((Decimal(amount) * 1_000_000).to_integral_value(rounding=rounding))


def record(conn, stamp, call, source):
    billing = safe_billing(call.get("billing"))
    result = settle_billing(billing, call, call.get("estimated") is not False) if billing else {}
    cost = result.get("cost") or {}
    identity = (billing or {}).get("identity") or {}
    price = (billing or {}).get("price") or {}
    rates = price.get("rates") or {}

    def count(field):
        value = call.get(field)
        return value if type(value) is int and value >= 0 else 0

    saved = 0
    if cost and rates.get("cache_read") and rates.get("input"):
        delta = Decimal(rates["input"][0]) - Decimal(rates["cache_read"][1])
        saved = max(0, int(delta * count("cache_read_input_tokens")))
    ref = call.get("source_reference") or {}
    dims = (
        int(stamp // 3600),
        safe_identifier(call.get("modality")) or "llm",
        safe_identifier(call.get("tier")) or "unclassified",
        safe_identifier(call.get("task_kind")) or safe_identifier(source) or "unclassified",
        identity.get("provider_id") or safe_identifier(call.get("provider")) or "",
        safe_identifier(call.get("requested_model")) or safe_identifier(call.get("model")) or "",
        safe_identifier(ref.get("material_id")) if isinstance(ref, dict) else "",
        cost.get("currency", "NONE"),
    )
    metrics = (
        1,
        int(bool(cost)),
        int(not cost),
        int(call.get("fallback_reason") == "budget_downgrade"),
        count("prompt_tokens"),
        count("completion_tokens"),
        count("cache_read_input_tokens"),
        count("reasoning_tokens"),
        _micros(cost.get("lower", 0), ROUND_FLOOR),
        _micros(cost.get("upper", 0), ROUND_CEILING),
        saved,
    )
    conn.execute(_UPSERT, (*[v if v is not None else "" for v in dims], *metrics))
    return cost.get("currency")


def catch_up(conn):
    """Incrementally include calls finalized by releases using the six-column ledger."""
    watermark = conn.execute("SELECT last_rowid FROM usage_rollup_state WHERE id=1").fetchone()[0]
    last = watermark
    for last, stamp, source, raw in conn.execute(
        "SELECT rowid,started_at,source,usage_json FROM llm_calls WHERE rowid>? ORDER BY rowid",
        (watermark,),
    ):
        record(conn, stamp, json.loads(raw), source)
    if last != watermark:
        conn.execute("UPDATE usage_rollup_state SET last_rowid=? WHERE id=1", (last,))
