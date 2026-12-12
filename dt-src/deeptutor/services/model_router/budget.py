"""Evaluate and reserve an expected upper bound inside the owner's ledger transaction."""

from datetime import datetime
from decimal import ROUND_CEILING, Decimal
import json
import math
from zoneinfo import ZoneInfo

from deeptutor.services.llm.exceptions import LLMError


class BudgetExceeded(LLMError):
    retryable = False

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _upper_micros(price, prompt, output):
    if not price:
        return 0
    rates = price["rates"]
    input_max = max(Decimal(value[1]) for key, value in rates.items() if key != "output" and value)
    return int(
        (
            Decimal(prompt) * input_max + Decimal(output) * Decimal(rates["output"][1])
        ).to_integral_value(rounding=ROUND_CEILING)
    )


def _settled_micros(raw, currency):
    from deeptutor.services.llm.billing_prices import safe_billing, settle_billing

    call = json.loads(raw)
    billing = safe_billing(call.get("billing"))
    if not billing:
        return 0
    cost = settle_billing(billing, call, call.get("estimated") is not False).get("cost") or {}
    if cost.get("currency") != currency:
        return 0
    return int((Decimal(cost["upper"]) * 1_000_000).to_integral_value(rounding=ROUND_CEILING))


def month_spend(conn, start, end, currency):
    first, last = math.ceil(start / 3600), math.floor(end / 3600)
    full = conn.execute(
        "SELECT coalesce(sum(cost_upper_micros), 0) FROM usage_rollups_hourly WHERE hour_utc>=? AND hour_utc<? AND currency=?",
        (first, last, currency),
    ).fetchone()[0]
    for lo, hi in ((start, first * 3600), (last * 3600, end)):
        if lo < hi:
            full += sum(
                _settled_micros(row[0], currency)
                for row in conn.execute(
                    "SELECT usage_json FROM llm_calls WHERE started_at>=? AND started_at<?",
                    (lo, hi),
                )
            )
    return full


def level(conn, policy, stamp, extra=0):
    if not policy:
        return 0
    from deeptutor.services.settings.billing_report import month_bounds

    month = datetime.fromtimestamp(stamp, ZoneInfo(policy["timezone"])).strftime("%Y-%m")
    currency = policy["currency"]
    start, end = month_bounds(month, policy["timezone"])
    total = month_spend(conn, start, end, currency)
    total += conn.execute(
        """SELECT coalesce(sum(r.upper_micros),0) FROM usage_reservations r
                         LEFT JOIN llm_call_starts s ON s.call_id=r.call_id
                         LEFT JOIN llm_calls c ON c.call_id=r.call_id
                         WHERE coalesce(s.started_at,c.started_at)>=?
                           AND coalesce(s.started_at,c.started_at)<? AND r.currency=?""",
        (start, end, currency),
    ).fetchone()[0]
    cap = Decimal(policy["amount"]) * 1_000_000
    if policy.get("hard_stop") and total + extra >= cap:
        return 3
    if total >= cap * Decimal("0.95"):
        return 2
    if total >= cap * Decimal("0.80"):
        return 1
    return 0


def reserve(conn, call, stamp, policy, prompt_tokens, max_tokens):
    billing = call.get("billing") or {}
    if (billing.get("identity") or {}).get("channel") == "local":
        return 0
    price = billing.get("price")
    currency = (price or {}).get("currency")
    bounded = type(max_tokens) is int and max_tokens > 0
    if policy and policy.get("hard_stop"):
        if level(conn, policy, stamp) == 3:
            raise BudgetExceeded("monthly_budget_exceeded")
        if not price:
            raise BudgetExceeded("budget_price_unknown")
        if currency != policy["currency"]:
            raise BudgetExceeded("budget_currency_mismatch")
        if not bounded:
            raise BudgetExceeded("budget_output_limit_required")
    upper = _upper_micros(price, prompt_tokens, max_tokens if bounded else 4096)
    report_level = level(
        conn, policy, stamp, upper if policy and currency == policy["currency"] else 0
    )
    if report_level == 3:
        raise BudgetExceeded("monthly_budget_exceeded")
    operation = call.get("operation_id")
    if operation and currency in {"USD", "CNY"}:
        existing = sum(
            _settled_micros(row[0], currency)
            for row in conn.execute(
                "SELECT usage_json FROM llm_calls WHERE json_extract(usage_json, '$.operation_id')=?",
                (operation,),
            )
        )
        pending = conn.execute(
            """SELECT coalesce(sum(r.upper_micros),0) FROM usage_reservations r
                               WHERE r.operation_id=? AND r.currency=?""",
            (operation, currency),
        ).fetchone()[0]
        if existing + pending + upper > (5_000_000 if currency == "CNY" else 1_000_000):
            raise BudgetExceeded("operation_budget_exceeded")
    if upper:
        conn.execute(
            "INSERT INTO usage_reservations VALUES(?,?,?,?)",
            (call["call_id"], operation, currency, upper),
        )
    return report_level
