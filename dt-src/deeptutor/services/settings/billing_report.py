"""Read the existing durable call ledger once; never back-price older calls."""
from contextlib import closing
from datetime import datetime
from decimal import Decimal
import json
import re
import sqlite3
import time
from zoneinfo import ZoneInfo

from deeptutor.services.llm.attribution import safe_identifier, sanitize_source_reference
from deeptutor.services.llm.billing_prices import safe_billing, settle_billing
from deeptutor.services.llm.usage_ledger import ledger_path
from deeptutor.services.media_budget import safe_media_usage
from deeptutor.services.model_router.policy import Tier

from .billing_policy import read_policy
from .provider_funds_store import FundsUnavailable


def month_bounds(month,timezone):
    if not isinstance(month,str) or not re.fullmatch(r'\d{4}-\d{2}',month):raise ValueError('invalid_month')
    zone=ZoneInfo(timezone);year,number=map(int,month.split('-'))
    if not 1970<=year<=2100 or not 1<=number<=12:raise ValueError('invalid_month')
    start=datetime(year,number,1,tzinfo=zone)
    end=datetime(year+1,1,1,tzinfo=zone) if number==12 else datetime(year,number+1,1,tzinfo=zone)
    return start.timestamp(),end.timestamp()


def iter_ledger_rows(start, end):
    path = ledger_path()
    if not path.exists():
        return []
    try:
        with closing(
            sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=3)
        ) as conn:
            tables = {
                r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if "llm_calls" not in tables:
                return []
            query = "SELECT call_id,started_at,session_id,turn_id,source,usage_json,0 AS pending FROM llm_calls WHERE started_at>=? AND started_at<?"
            args = [start, end]
            if "llm_call_starts" in tables:
                query += " UNION ALL SELECT s.call_id,s.started_at,s.session_id,s.turn_id,s.source,s.metadata_json,1 AS pending FROM llm_call_starts s LEFT JOIN llm_calls c ON c.call_id=s.call_id WHERE c.call_id IS NULL AND s.started_at>=? AND s.started_at<?"
                args += [start, end]
            rows = conn.execute(query + " ORDER BY started_at DESC,call_id DESC", args)
            for call_id, stamp, session, turn, source, raw, pending in rows:
                call = json.loads(raw)
                if not isinstance(call, dict):
                    raise ValueError("invalid_ledger")
                billing = safe_billing(call.get("billing"))
                if pending:
                    cost = None
                    state = "pending"
                    reason = "outcome_unconfirmed"
                elif billing:
                    settled = settle_billing(billing, call, call.get("estimated") is not False)
                    cost, state, reason = settled["cost"], settled["state"], settled.get("reason")
                else:
                    cost = None
                    state = "unknown"
                    reason = "historical_price_unknown"
                identity = (billing or {}).get("identity") or {}
                from deeptutor.services.llm.study_cost_context import safe_context

                material = sanitize_source_reference(call.get("source_reference")) or {}
                status = "unconfirmed" if pending else call.get("status", "unknown")
                if status not in ["completed", "failed", "interrupted", "unconfirmed"]:
                    status = "unknown"
                task = (
                    safe_identifier(call.get("task_kind"))
                    or safe_identifier(source)
                    or "unclassified"
                )
                yield {
                    "call_id": safe_identifier(call_id),
                    "started_at": stamp,
                    "session_id": safe_identifier(session),
                    "turn_id": safe_identifier(turn),
                    "operation_id": safe_identifier(call.get("operation_id")),
                    "task_kind": task,
                    "model": safe_identifier(call.get("requested_model"))
                    or safe_identifier(call.get("model")),
                    "selected_model": safe_identifier(call.get("selected_model")),
                    "reported_model": safe_identifier(call.get("reported_model")),
                    "provider_id": identity.get("provider_id"),
                    "credential_revision": identity.get("credential_revision"),
                    "connection_revision": identity.get("connection_revision"),
                    "service_name": safe_identifier(call.get("service_name")),
                    "profile_id": safe_identifier(call.get("profile_id")),
                    "model_id": safe_identifier(call.get("model_id")),
                    "tier": call.get("tier")
                    if isinstance(call.get("tier"), str) and call["tier"] in Tier._value2member_map_
                    else None,
                    "modality": call.get("modality")
                    if call.get("modality")
                    in ("llm", "tts", "stt", "image", "video", "rerank", "embedding", "ocr")
                    else None,
                    "media_usage": safe_media_usage(call.get("media_usage")),
                    "study_context": safe_context(call.get("study_context")),
                    "finished_at": call.get("finished_at"),
                    "duration_seconds": call.get("duration_seconds"),
                    "material_id": material.get("material_id"),
                    "workspace_id": material.get("workspace_id"),
                    "status": status,
                    "usage_basis": "pending"
                    if pending
                    else "estimated"
                    if call.get("estimated") is not False
                    else "reported",
                    "tokens": None
                    if pending
                    else {
                        k: call.get(k) if type(call.get(k)) is int and call[k] >= 0 else None
                        for k in [
                            "prompt_tokens",
                            "completion_tokens",
                            "total_tokens",
                            "cache_read_input_tokens",
                            "cache_creation_input_tokens",
                            "reasoning_tokens",
                        ]
                    },
                    "cost": cost,
                    "cost_state": state,
                    "cost_reason": reason,
                    "price_snapshot": (billing or {}).get("price"),
                }
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        raise FundsUnavailable("billing_ledger_unavailable") from exc


def ledger_rows(start, end):
    return list(iter_ledger_rows(start, end))


def reported_cache_savings(rows):
    """Price provider-reported cache reads against their own historical input rate."""
    savings = {}
    for row in rows:
        price = row.get("price_snapshot") or {}
        rates = price.get("rates") or {}
        count = (row.get("tokens") or {}).get("cache_read_input_tokens")
        if (
            row.get("usage_basis") != "reported"
            or not row.get("cost")
            or not count
            or not rates.get("cache_read")
            or not rates.get("input")
        ):
            continue
        uncached = [Decimal(v) for v in rates["input"]]
        cached = [Decimal(v) for v in rates["cache_read"]]
        currency = price["currency"]
        bounds = savings.setdefault(currency, [Decimal(0), Decimal(0)])
        bounds[0] += max(Decimal(0), uncached[0] - cached[1]) * count / 1_000_000
        bounds[1] += max(Decimal(0), uncached[1] - cached[0]) * count / 1_000_000
    return [
        {"currency": currency, "lower": format(lo, "f"), "upper": format(hi, "f")}
        for currency, (lo, hi) in sorted(savings.items())
    ]


def summarize(rows):
    currencies={};tokens=0;unknown=0;pending=0;estimated_usage=0
    for row in rows:
        if row["tokens"]:
            tokens += row["tokens"]["total_tokens"] or 0
        pending += row["cost_state"] == "pending"
        unknown += row["cost_state"] == "unknown"
        estimated_usage += row["usage_basis"] == "estimated"
        if cost := row["cost"]:
            item = currencies.setdefault(
                cost["currency"],
                {
                    "currency": cost["currency"],
                    "lower": Decimal(0),
                    "upper": Decimal(0),
                    "priced_calls": 0,
                },
            )
            item["lower"] += Decimal(cost["lower"])
            item["upper"] += Decimal(cost["upper"])
            item["priced_calls"] += 1
    return {
        "total_calls": len(rows),
        "total_tokens": tokens,
        "unknown_cost_calls": unknown,
        "pending_calls": pending,
        "estimated_usage_calls": estimated_usage,
        "currencies": [
            {**item, "lower": format(item["lower"], "f"), "upper": format(item["upper"], "f")}
            for item in currencies.values()
        ],
        "cache_read_savings": reported_cache_savings(rows),
        "provider_confirmed_charge_calls": 0,
    }


class _Subtotal:
    def __init__(self):
        self.counts = dict.fromkeys(
            (
                "total_calls",
                "total_tokens",
                "unknown_cost_calls",
                "pending_calls",
                "estimated_usage_calls",
                "provider_confirmed_charge_calls",
            ),
            0,
        )
        self.sums = {}
        self.savings = {}

    def add(self, summary):
        for key in self.counts:
            self.counts[key] += summary[key]
        for item in summary["currencies"]:
            amounts = self.sums.setdefault(item["currency"], [Decimal(0), Decimal(0), 0])
            amounts[0] += Decimal(item["lower"])
            amounts[1] += Decimal(item["upper"])
            amounts[2] += item["priced_calls"]
        for item in summary["cache_read_savings"]:
            amounts = self.savings.setdefault(item["currency"], [Decimal(0), Decimal(0)])
            amounts[0] += Decimal(item["lower"])
            amounts[1] += Decimal(item["upper"])

    def result(self):
        return {
            **self.counts,
            "currencies": [
                {
                    "currency": cur,
                    "lower": format(lo, "f"),
                    "upper": format(hi, "f"),
                    "priced_calls": n,
                }
                for cur, (lo, hi, n) in self.sums.items()
            ],
            "cache_read_savings": [
                {"currency": cur, "lower": format(lo, "f"), "upper": format(hi, "f")}
                for cur, (lo, hi) in sorted(self.savings.items())
            ],
        }


def report(month, timezone, group_by="task_kind", filters=None, offset=0, limit=50, export=False):
    if group_by not in {"task_kind", "model", "material_id", "session_id", "provider_id", "day"}:
        raise ValueError("invalid_group")
    facets = {
        key: set()
        for key in ("task_kind", "model", "material_id", "session_id", "provider_id", "status")
    }
    selected = {k: v for k, v in (filters or {}).items() if v is not None}
    if any(k not in facets or not safe_identifier(v) for k, v in selected.items()):
        raise ValueError("invalid_filter")
    start, end = month_bounds(month, timezone)
    totals, groups, page = _Subtotal(), {}, []
    zone = ZoneInfo(timezone)
    for row in iter_ledger_rows(start, end):
        for key, values in facets.items():
            if row.get(key):
                values.add(row[key])
        if any(row[key] != value for key, value in selected.items()):
            continue
        number = totals.counts["total_calls"]
        if export or offset <= number < offset + limit:
            page.append(row)
        key = (
            datetime.fromtimestamp(row["started_at"], zone).strftime("%Y-%m-%d")
            if group_by == "day"
            else row.get(group_by)
        )
        if key not in groups:
            groups[key] = _Subtotal()
        summary = summarize([row])
        groups[key].add(summary)
        totals.add(summary)
    return {
        "schema_version": 1,
        "month": month,
        "timezone": timezone,
        "generated_at": time.time(),
        "summary": totals.result(),
        "group_by": group_by,
        "groups": [{"key": k, "summary": v.result()} for k, v in groups.items()],
        "rows": page,
        "offset": offset,
        "limit": len(page) if export else limit,
        "has_more": not export and offset + limit < totals.counts["total_calls"],
        "ledger_scope": "durable_call_ledger_only",
        "official_charges_available": False,
        "filters": {k: sorted(v) for k, v in facets.items()},
    }


def budget_status():
    policy = read_policy()
    budget = policy["budget"]
    if budget is None:
        return {"status": "not_configured", "version": policy["version"], "budget": None}
    month = datetime.now(ZoneInfo(budget["timezone"])).strftime("%Y-%m")
    data = report(month, budget["timezone"], limit=0)["summary"]
    cost = next((x for x in data["currencies"] if x["currency"] == budget["currency"]), None)
    lower = Decimal(cost["lower"]) if cost else Decimal(0)
    upper = Decimal(cost["upper"]) if cost else Decimal(0)
    amount = Decimal(budget["amount"])
    threshold = amount * budget["threshold_percent"] / 100
    if lower >= amount:
        status = "estimated_exceeded"
    elif upper >= amount:
        status = "possibly_exceeded"
    elif lower >= threshold:
        status = "estimated_near_limit"
    elif upper >= threshold:
        status = "possibly_near_limit"
    elif data["unknown_cost_calls"] or data["pending_calls"]:
        status = "incomplete"
    else:
        status = "below_threshold_estimate"
    return {
        "status": status,
        "version": policy["version"],
        "budget": budget,
        "month": month,
        "lower": format(lower, "f"),
        "upper": format(upper, "f"),
        "unknown_cost_calls": data["unknown_cost_calls"],
        "pending_calls": data["pending_calls"],
        "automatic_stop": bool(budget.get("hard_stop", False)),
    }
