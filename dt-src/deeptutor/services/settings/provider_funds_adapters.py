"""Bounded, read-only official account queries. Never infer balances from usage.

Contracts checked 2026-11-05: api-docs.deepseek.com/api/get-user-balance;
openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key;
docs.siliconflow.cn/docs/release-notes/overview (userinfo retired 2026-08-14).
"""

from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation
import json
import re
from urllib.parse import urlsplit

import httpx

DOCS = {
    "deepseek": "https://api-docs.deepseek.com/api/get-user-balance/",
    "openrouter": "https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key",
    "siliconflow": "https://docs.siliconflow.cn/docs/release-notes/overview",
}
CONSOLES = {
    "deepseek": "https://platform.deepseek.com/",
    "openrouter": "https://openrouter.ai/settings/credits",
    "siliconflow": "https://cloud.siliconflow.cn/",
}
OFFICIAL = {
    "deepseek": ("api.deepseek.com", {"", "/v1"}, "/user/balance"),
    "openrouter": ("openrouter.ai", {"/api/v1"}, "/api/v1/key"),
    "siliconflow": ("api.siliconflow.cn", {"/v1"}, "/v1/models"),
}

OBSERVATION_TTL_SECONDS = 300


def openrouter_free_request_counts(data: dict) -> dict | None:
    counts = data.get("free_model_daily_requests")
    if not isinstance(counts, dict):
        return None
    selected = {key: counts.get(key) for key in ("used", "limit", "remaining")}
    if any(type(n) is not int or not 0 <= n <= 2**53 - 1 for n in selected.values()):
        return None
    if selected["remaining"] != max(0, selected["limit"] - selected["used"]):
        return None
    return selected


def free_request_snapshot(counts: dict | None, started: float, observed: float) -> dict | None:
    """A provider's UTC-day counter has no reliable day if the read spanned midnight."""
    if counts is None or observed < started or started // 86400 != observed // 86400:
        return None
    resets_at = (int(observed) // 86400 + 1) * 86400
    return {
        **counts,
        "observed_at": observed,
        "expires_at": min(observed + OBSERVATION_TTL_SECONDS, resets_at),
        "resets_at": resets_at,
        "window": "utc_day",
        "source": "openrouter_key_api",
    }


def amount(value, *, manual: bool = False) -> str:
    """Retain decimal precision; missing, non-finite and malformed are never zero."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("invalid_amount")
    text = str(value)
    if len(text) > 40 or not re.fullmatch(r"-?\d+(?:\.\d{1,8})?", text):
        raise ValueError("invalid_amount")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("invalid_amount") from exc
    if not value.is_finite() or abs(value) > Decimal("1000000000000") or (manual and value < 0):
        raise ValueError("invalid_amount")
    return format(value, "f")


def descriptor(source: dict) -> dict:
    provider = str(source.get("binding") or source.get("provider") or "custom")
    raw = str(source.get("base_url") or "").rstrip("/")
    spec = OFFICIAL.get(provider)
    result = {"provider": provider, "balance_support": "not_integrated", "query_supported": False,
              "console_url": None, "documentation_url": None, "query_url": None}
    if not spec:
        return result
    host, paths, endpoint = spec
    if not raw:
        raw = "https://" + host + ("/api/v1" if provider == "openrouter" else "/v1")
    try:
        parsed = urlsplit(raw)
        valid = (parsed.scheme == "https" and parsed.hostname == host and parsed.port in (None, 443)
                 and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
                 and parsed.path.rstrip("/") in paths)
    except ValueError:
        valid = False
    if not valid:
        result["balance_support"] = "custom_endpoint"
        return result
    result.update(console_url=CONSOLES[provider], documentation_url=DOCS[provider],
                  balance_support={"deepseek": "account", "openrouter": "key_limit", "siliconflow": "retired"}[provider])
    key = source.get("api_key")
    if isinstance(key, list):
        result["query_reason"] = "multiple_keys"
    elif not isinstance(key, str) or not key.strip() or key == "***":
        result["query_reason"] = "missing_key"
    elif source.get("extra_headers") not in (None, "", {}, "{}"):
        result["query_reason"] = "custom_headers"
    else:
        result.update(query_supported=True, query_url="https://" + host + endpoint)
    return result


def parse_official(provider: str, body: dict) -> dict:
    rows: list[dict] = []
    available = None
    counters = None
    if provider == "deepseek":
        if type(body.get("is_available")) is not bool:
            raise ValueError("invalid_response")
        entries = body.get("balance_infos")
        if not isinstance(entries, list) or not 1 <= len(entries) <= 16:
            raise ValueError("invalid_response")
        currencies = set()
        for row in entries:
            if not isinstance(row, dict) or row.get("currency") not in {"CNY", "USD"}:
                raise ValueError("invalid_response")
            if row["currency"] in currencies:
                raise ValueError("invalid_response")
            currencies.add(row["currency"])
            rows.append({"kind": "account_balance", "currency": row["currency"],
                         "amount": amount(row.get("total_balance")),
                         "granted": amount(row.get("granted_balance")),
                         "topped_up": amount(row.get("topped_up_balance"))})
        available = body["is_available"]
    elif provider == "openrouter":
        data = body.get("data")
        if not isinstance(data, dict) or "limit_remaining" not in data or "limit" not in data:
            raise ValueError("invalid_response")
        # A null per-key limit is not an infinite account balance. Effective
        # organization/member limits are separate facts and must not be added.
        if data["limit_remaining"] is not None:
            rows.append({"kind": "key_limit", "currency": "USD", "amount": amount(data["limit_remaining"])})
        effective = data.get("effective_budget")
        if isinstance(effective, dict) and effective.get("remaining_usd") is not None:
            rows.append({"kind": "effective_limit", "currency": "USD", "amount": amount(effective["remaining_usd"])})
        counters = openrouter_free_request_counts(data)
    elif provider == "siliconflow":
        if not isinstance(body.get("data"), list) or any(not isinstance(x, dict) or not isinstance(x.get("id"), str) for x in body["data"]):
            raise ValueError("invalid_response")
    else:
        raise ValueError("unsupported_provider")
    result = {"amounts": rows, "provider_available": available}
    if counters is not None:
        result["free_model_daily_requests"] = counters
    return result


async def query_official(source: dict, spec: dict) -> dict:
    """Only the stored key goes to its exact official host; no redirect or retry."""
    if not spec["query_supported"]:
        return {"connection": "unknown", "authentication": "unknown", "status": "unsupported"}
    result = {"connection": "unknown", "authentication": "unknown", "status": "unreachable"}
    try:
        from deeptutor.services.model_network import model_route

        network = model_route(spec["query_url"], source.get("llm_network"))
        options = {
            "trust_env": network["mode"] == "inherit",
            "follow_redirects": False,
            "timeout": 10,
        }
        if network.get("proxy_url"):
            options["proxy"] = network["proxy_url"]
        async with asyncio.timeout(12), httpx.AsyncClient(**options) as client:
            async with client.stream("GET", spec["query_url"], headers={"Authorization": "Bearer " + source["api_key"].strip(), "Accept": "application/json"}) as response:
                result.update(connection="reachable", http_status=response.status_code)
                if response.status_code != 200:
                    status = response.status_code
                    result.update(status={401: "unauthorized", 403: "forbidden", 429: "rate_limited", 402: "payment_required"}.get(status, "http_error"))
                    if status == 401:
                        result["authentication"] = "rejected"
                    return result
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 512_000:
                        raise ValueError("invalid_response")
        body = json.loads(raw, parse_float=Decimal)
        if not isinstance(body, dict):
            raise ValueError("invalid_response")
        parsed = parse_official(spec["provider"], body)
        result.update(status="ok", authentication="accepted_for_query", **parsed)
    except (TimeoutError, httpx.TimeoutException):
        result["status"] = "timeout"
    except (ValueError, TypeError, KeyError, InvalidOperation):
        result["status"] = "invalid_response"
    except httpx.HTTPError:
        result["status"] = "unreachable"
    # No response body, account identity, URL with parameters or exception text.
    return result
