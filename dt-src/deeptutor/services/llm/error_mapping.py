"""
Error Mapping - Map provider-specific errors to unified exceptions.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import logging
import math
import re
from typing import Any

# Import unified exceptions from exceptions.py
from .exceptions import (
    LLMAPIError,
    LLMAuthenticationError,
    LLMConfigError,
    LLMError,
    LLMProviderTransportError,
    LLMRateLimitError,
    LLMTimeoutError,
    ProviderContextWindowError,
)

logger = logging.getLogger(__name__)
RETRYABLE_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504})


def rejection_body(exc: Exception) -> str:
    """Internal classifier input only. An unread streaming body may raise on access."""
    body = getattr(exc, "body", None) or getattr(exc, "doc", None)
    if not body:
        try:
            body = getattr(getattr(exc, "response", None), "text", None)
        except RuntimeError:
            return ""
    return str(body).strip() if body else ""


def http_status(exc: Exception) -> int | None:
    """Read actual HTTP status fields, never numbers echoed in a body."""
    for obj in (exc, getattr(exc, "response", None)):
        value = getattr(obj, "status_code", None)
        if isinstance(value, str) and re.fullmatch(r"[1-5][0-9]{2}", value.strip()):
            return int(value)
        if isinstance(value, int) and 100 <= value <= 599:
            return int(value)
    return None


ErrorClassifier = Callable[[Exception], bool]


@dataclass(frozen=True)
class MappingRule:
    classifier: ErrorClassifier
    factory: Callable[[Exception, str | None], LLMError]


def _instance_of(*types: type[BaseException]) -> ErrorClassifier:
    return lambda exc: isinstance(exc, types)


def _message_contains(*needles: str) -> ErrorClassifier:
    def _classifier(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(needle in msg for needle in needles)

    return _classifier


def _class_named(*names: str) -> ErrorClassifier:
    """Match optional SDK exceptions without importing the SDK at startup."""
    expected = set(names)

    def _classifier(exc: Exception) -> bool:
        return any(cls.__name__ in expected for cls in type(exc).__mro__)

    return _classifier


def parse_retry_after_seconds(
    value: object,
    *,
    now: datetime | None = None,
) -> float | None:
    """Parse a numeric or HTTP-date ``Retry-After`` value into seconds."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            seconds = float(value)
        except OverflowError:
            return None
    elif isinstance(value, str):
        normalized = value.strip()
        if not normalized:
            return None
        try:
            seconds = float(normalized)
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(normalized)
            except (TypeError, ValueError, OverflowError):
                return None
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            current_time = now or datetime.now(timezone.utc)
            if current_time.tzinfo is None:
                current_time = current_time.replace(tzinfo=timezone.utc)
            return max(0.0, (retry_at - current_time).total_seconds())
    else:
        return None

    if not math.isfinite(seconds) or seconds < 0:
        return None
    return seconds


def retry_after_seconds(
    exc: Exception,
    *,
    now: datetime | None = None,
) -> float | None:
    """Extract a numeric or HTTP-date Retry-After value from an exception."""
    value = getattr(exc, "retry_after", None)
    if value is None:
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", None) or getattr(exc, "headers", None)
        get_header = getattr(headers, "get", None)
        if callable(get_header):
            value = get_header("Retry-After")
            if value is None:
                value = get_header("retry-after")

    from .rate_limit_evidence import MAX_RETRY_AFTER_SECONDS

    if isinstance(value, str):
        if len(value) > 128 or not value.isascii() or not value.isprintable():
            return None
        # Preserve gateways' fractional seconds, but reject trailing junk
        # accepted by email date parsers, signs, exponents and control bytes.
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value.strip()):
            from .rate_limit_evidence import upstream_rate_limit_evidence

            current = now or datetime.now(timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
            evidence = upstream_rate_limit_evidence(value, observed_at=current.timestamp())
            return (evidence or {}).get("retry_after_seconds")
    seconds = parse_retry_after_seconds(value, now=now)
    return seconds if seconds is not None and seconds <= MAX_RETRY_AFTER_SECONDS else None


def provider_error_fields(exc: Exception) -> dict[str, Any]:
    """Only bounded retry evidence may cross the provider response boundary."""
    fields: dict[str, Any] = {}
    status = http_status(exc)
    retryable = getattr(exc, "retryable", None)
    if status is not None:
        fields["status_code"] = status
        retryable = status in RETRYABLE_HTTP_STATUSES and retryable is not False
    elif isinstance(exc, TimeoutError) or type(exc).__name__ in {
        "APITimeoutError", "ConnectTimeout", "ReadTimeout", "WriteTimeout", "PoolTimeout",
    }:
        fields["transport_error"] = "timeout"
        retryable = retryable is not False
    elif isinstance(exc, ConnectionError) or type(exc).__name__ in {"APIConnectionError", "ConnectError"}:
        fields["transport_error"] = "connection"
        retryable = retryable is not False
    for key in ("partial_response", "stream_opened"):
        if getattr(exc, key, False):
            fields[key] = True
            retryable = False
    if isinstance(retryable, bool):
        fields["retryable"] = retryable
    delay = retry_after_seconds(exc)
    if delay is not None:
        fields["retry_after"] = delay
    return fields


def map_response_error(
    response: Any, provider: str | None = None, *, interrupted: bool = False
) -> LLMError:
    """Reconstruct the failure without trusting arbitrary provider metadata."""
    fields = getattr(response, "provider_specific_fields", None) or {}
    message = response.content or "LLM request failed"
    kind = fields.get("transport_error")
    error = {"timeout": TimeoutError, "connection": ConnectionError}.get(kind, RuntimeError)(message)
    for key in ("status_code", "retryable", "retry_after", "stream_opened", "partial_response"):
        if key in fields:
            setattr(error, key, fields[key])
    if not interrupted:
        return map_error(error, provider)
    failure = LLMProviderTransportError("The model stream ended without a successful terminal frame.")
    failure.provider = provider
    for key, value in provider_error_fields(error).items():
        setattr(failure, key, value)
    return failure


def _rate_limit_error(exc: Exception, provider: str | None) -> LLMRateLimitError:
    """Map rate-limit errors without discarding their server retry hint."""
    return LLMRateLimitError(
        str(exc),
        retry_after=retry_after_seconds(exc),
        provider=provider,
    )


def _gateway_config_error(exc: Exception, provider: str | None) -> LLMConfigError:
    from deeptutor.services.network_gateway_store import GatewayError, gateway_error_message

    msg = gateway_error_message(exc) if isinstance(exc, GatewayError) else str(exc)
    return LLMConfigError(msg, provider=provider)


_GLOBAL_RULES: list[MappingRule] = [
    MappingRule(
        classifier=_class_named("GatewayError"),
        factory=_gateway_config_error,
    ),
    MappingRule(
        classifier=_instance_of(asyncio.TimeoutError, TimeoutError),
        factory=lambda exc, provider: LLMTimeoutError(
            str(exc) or "Request timed out", provider=provider
        ),
    ),
    MappingRule(
        classifier=_class_named("AuthenticationError", "AuthenticationStatusError"),
        factory=lambda exc, provider: LLMAuthenticationError(str(exc), provider=provider),
    ),
    MappingRule(
        classifier=_class_named("RateLimitError"),
        factory=_rate_limit_error,
    ),
    MappingRule(
        classifier=_message_contains("rate limit", "429", "quota"),
        factory=_rate_limit_error,
    ),
    MappingRule(
        classifier=_message_contains("context length", "maximum context"),
        factory=lambda exc, provider: ProviderContextWindowError(str(exc), provider=provider),
    ),
]


def map_error(exc: Exception, provider: str | None = None) -> LLMError:
    """Map provider-specific errors to unified internal exceptions.

    An exception that is already an ``LLMError`` is returned *itself*, not a
    replacement: re-running the rules would re-classify a precise error into a
    vaguer one (an ``LLMTimeoutError`` fell out as a bare ``LLMAPIError``), and
    callers such as the LightRAG adapter re-raise the terminal error and
    compare identity. Filling in ``provider`` when the raiser did not know it is
    therefore an in-place write on the caller's exception — deliberate, and the
    only field this function mutates.
    """
    if isinstance(exc, LLMError):
        if exc.provider is None:
            exc.provider = provider
        return exc

    fields = provider_error_fields(exc)
    status = fields.get("status_code")
    if status in (401, 403):
        mapped = LLMAuthenticationError(str(exc), provider=provider)
    elif status == 429:
        mapped = _rate_limit_error(exc, provider)
    elif status in (400, 413, 422) and _message_contains(
        "context length", "maximum context", "context_length_exceeded"
    )(exc):
        mapped = ProviderContextWindowError(str(exc), provider=provider)
    elif status is not None:
        mapped = LLMAPIError(str(exc), status_code=status, provider=provider)
    elif fields.get("transport_error") == "connection":
        mapped = LLMProviderTransportError("Provider connection failed.")
        mapped.provider = provider
    elif fields.get("transport_error") == "timeout":
        mapped = LLMTimeoutError(str(exc) or "Request timed out", provider=provider)
    else:
        for rule in _GLOBAL_RULES:
            if rule.classifier(exc):
                mapped = rule.factory(exc, provider)
                break
        else:
            mapped = LLMAPIError(str(exc), provider=provider)
    for key, value in fields.items():
        setattr(mapped, key, value)
    return mapped
