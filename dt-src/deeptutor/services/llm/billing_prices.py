"""Versioned per-million-token price observations, never provider charge receipts."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import math

CURRENCIES={'CNY','USD','EUR','GBP','JPY','HKD'}
RATE_KEYS=('input','output','cache_read','cache_write')
# Public tariff verified 2026-11-06 UTC; both advertised time bands are retained.
# The source says time of charge, so a request-start timestamp is not asserted
# to be the provider's authoritative tariff decision.
from pathlib import Path

BUILTIN_TARIFFS = json.loads(
    Path(__file__).with_name("builtin_cn_tariffs.json").read_text(encoding="utf8")
)
BUILTIN = BUILTIN_TARIFFS[0]


def decimal_amount(value):
    if not isinstance(value,str) or len(value)>32:raise ValueError('invalid_amount')
    if not value or any(c not in '0123456789.' for c in value) or value.count('.')>1:raise ValueError('invalid_amount')
    if '.' in value and len(value.split('.')[1])>8:raise ValueError('invalid_amount')
    try:d=Decimal(value)
    except InvalidOperation:raise ValueError('invalid_amount') from None
    if not d.is_finite() or d<0 or d>Decimal('1000000000000'):raise ValueError('invalid_amount')
    return format(d,'f')


def safe_price(value):
    if not isinstance(value,dict) or value.get('schema_version')!=1:return None
    try:
        from .attribution import safe_identifier

        result = {
            k: safe_identifier(value.get(k))
            for k in [
                "price_id",
                "model",
                "channel",
                "range_reason",
                "provider_id",
                "connection_revision",
            ]
        }
        if not result["price_id"] or not result["model"]:
            return None
        result.update(
            schema_version=1,
            currency=value["currency"],
            unit_tokens=1000000,
            source=value["source"],
        )
        if result["currency"] not in CURRENCIES or result["source"] not in [
            "official_public_price",
            "user_price",
            "models_dev_reference",
            "local_zero_cost",
        ]:
            return None
        from urllib.parse import urlsplit
        link=value.get('source_url','');url=urlsplit(link)
        if link and (len(link)>500 or url.scheme!='https' or not url.hostname or url.username or url.password or url.query or url.fragment):return None
        result['source_url']=link
        for k in ['observed_at','valid_from','expires_at']:
            if not isinstance(value[k],(float,int)) or not math.isfinite(value[k]):return None
            result[k]=value[k]
        if result['expires_at']<=result['valid_from']:return None
        result['rates']={}
        for k in RATE_KEYS:
            row=value['rates'].get(k)
            if row is None:result['rates'][k]=None;continue
            if not isinstance(row,list) or len(row)!=2:return None
            lower,upper=[decimal_amount(x) for x in row]
            if Decimal(lower)>Decimal(upper):return None
            result['rates'][k]=[lower,upper]
        if result['rates']['input'] is None or result['rates']['output'] is None:return None
        return result
    except (ValueError,KeyError,TypeError,AttributeError):return None


def select_price(identity,model,stamp):
    if not identity:return None,'transport_unknown'
    from deeptutor.services.settings.billing_policy import read_policy

    policy = read_policy()
    candidates = [
        p
        for p in policy["prices"]
        if p["model"] == model and p.get("provider_id") == identity.get("provider_id")
    ]
    if candidates:
        price=safe_price(candidates[-1])
        if price and price['valid_from']<=stamp<price['expires_at']:return price,None
        return None,'price_expired'
    from .tariff_cache import reference_price

    channel = identity.get("channel")
    if channel == "local":
        return safe_price(
            {
                "schema_version": 1,
                "price_id": "local-zero",
                "model": model,
                "channel": channel,
                "source": "local_zero_cost",
                "currency": "CNY",
                "valid_from": 0,
                "observed_at": 0,
                "expires_at": 2**40,
                "rates": {key: ["0", "0"] for key in RATE_KEYS},
            }
        ), None
    for item in sorted(BUILTIN_TARIFFS, key=lambda price: price["valid_from"], reverse=True):
        if item["channel"] == channel and item["model"] == model and item["valid_from"] <= stamp:
            if stamp >= item["expires_at"]:
                return safe_price({**item, "range_reason": "stale_reference"}), "stale_reference"
            return safe_price(item), None
    reference = reference_price(channel, model, stamp)
    if reference:
        return safe_price(reference), reference.get("range_reason")
    return None, "price_missing"


def begin_billing(identity,model,stamp):
    from .billing_identity import safe_identity
    identity=safe_identity(identity)
    try:price,reason=select_price(identity,model,stamp)
    except Exception:
        # A failed price read does not bypass durable token accounting or stop learning.
        price,reason=None,'pricing_unavailable'
    return {'schema_version':1,'identity':identity,'price':price,'state':'pending','reason':reason,'cost':None}


def settle_billing(billing, counts, estimated):
    value = deepcopy(billing)
    price = safe_price(value.get("price"))
    value.update(state="unknown", cost=None)
    if (counts.get("total_tokens") and not counts.get("prompt_tokens")
            and not counts.get("completion_tokens")):
        value["reason"] = "usage_split_unknown"
        return value
    if not price:
        return value
    value["price"] = price
    if estimated and price["source"] != "local_zero_cost":
        value["reason"] = "usage_estimated"
        return value
    keys = ["prompt_tokens", "completion_tokens"]
    if any(type(counts.get(k)) is not int or counts[k] < 0 for k in keys):
        value["reason"] = "usage_invalid"
        return value
    prompt, output = counts["prompt_tokens"], counts["completion_tokens"]
    read = counts.get("cache_read_input_tokens")
    write = counts.get("cache_creation_input_tokens", 0)
    if type(write) is not int or not 0 <= write <= prompt:
        value["reason"] = "usage_invalid"
        return value
    rates = price["rates"]
    if read is None:
        # Writes are reported separately. Only the remaining prompt tokens can be reads.
        if prompt > write and rates["cache_read"] != rates["input"]:
            value["reason"] = "cache_usage_unknown"
            return value
        read = 0
    if type(read) is not int or not 0<=read<=prompt or read+write>prompt:value['reason']='usage_invalid';return value
    categories={'input':prompt-read-write,'output':output,'cache_read':read,'cache_write':write}
    if any(n and rates[k] is None for k,n in categories.items()):value['reason']='price_incomplete';return value
    sums=[sum(Decimal(n)*Decimal(rates[k][side]) for k,n in categories.items() if n)/Decimal(1000000) for side in (0,1)]
    # Reasoning tokens are already included in completion_tokens; never add them again.
    value.update(state='estimated',reason=price.get('range_reason'),cost={'currency':price['currency'],'lower':format(sums[0],'f'),'upper':format(sums[1],'f'),'basis':'price_snapshot_and_reported_tokens'},categories=categories)
    return value


def safe_billing(value):
    if not isinstance(value,dict) or value.get('schema_version')!=1:return None
    from .billing_identity import safe_identity
    from .attribution import safe_identifier
    # Recalculate cost from stored token facts when reading a bill. This sanitizer
    # intentionally does not trust arbitrary nested charge values.
    cost = value.get("cost")
    clean_cost = None
    if (
        isinstance(cost, dict)
        and set(cost) == {"currency", "lower", "upper", "basis"}
        and isinstance(cost.get("currency"), str)
        and cost.get("currency") in CURRENCIES
        and cost.get("basis") == "price_snapshot_and_reported_tokens"
    ):
        try:
            bounds = [
                Decimal(cost[key])
                if isinstance(cost[key], str)
                and 0 < len(cost[key]) <= 40
                and all(c in "0123456789." for c in cost[key])
                else None
                for key in ("lower", "upper")
            ]
            if all(x is not None and x.is_finite() for x in bounds) and 0 <= bounds[0] <= bounds[1]:
                clean_cost = {
                    **cost,
                    "lower": format(bounds[0], "f"),
                    "upper": format(bounds[1], "f"),
                }
        except InvalidOperation:
            pass
    return {
        "schema_version": 1,
        "identity": safe_identity(value.get("identity")),
        "price": safe_price(value.get("price")),
        "state": value["state"]
        if value.get("state") in ("pending", "unknown", "estimated")
        else "unknown",
        "reason": safe_identifier(value.get("reason")),
        "cost": clean_cost,
    }
