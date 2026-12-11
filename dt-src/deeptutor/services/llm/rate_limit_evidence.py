"""Bounded numeric evidence of an actual upstream HTTP 429, never diagnostics.

The constructor belongs at the physical HTTP response boundary. Local refusal,
exception text, old status codes and directory cooldowns are not evidence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
import math
import re
from typing import Any

from .error_mapping import parse_retry_after_seconds

_MAX_TIMESTAMP = 253402300799  # Last second representable by a four-digit UTC year.
MAX_RETRY_AFTER_SECONDS = 7 * 24 * 60 * 60


def _number(value: Any) -> bool:
    return type(value) in (int, float) and 0 <= value <= _MAX_TIMESTAMP and math.isfinite(value)


def upstream_rate_limit_evidence(retry_after: Any, *, observed_at: float) -> dict | None:
    """Normalize Retry-After only; the caller has already observed HTTP 429.

    RFC delay-seconds and canonical IMF-fixdate HTTP dates are accepted. Expired
    dates, waits beyond seven days, unsafe values and missing headers retain
    unknown waiting. Long waits within that bound are never clamped to SDK
    scheduling limits.
    No header, error body, identity or URL is returned or retained.
    """
    if not _number(observed_at):
        return None
    seconds = None
    if (
        isinstance(retry_after, str)
        and len(retry_after) <= 128
        and retry_after.isascii()
        and not any(ord(char) < 32 or ord(char) == 127 for char in retry_after)
    ):
        value = retry_after.strip()
        if re.fullmatch(r"[0-9]+", value):
            seconds = parse_retry_after_seconds(value)
        elif re.fullmatch(
            r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), [0-9]{2} "
            r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
            r"[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT",
            value,
        ):
            try:
                date = parsedate_to_datetime(value)
                # The email parser accepts trailing junk and ignores weekdays;
                # require the exact HTTP representation before treating a wait
                # as provider evidence. Obsolete email-date forms stay unknown.
                if format_datetime(date, usegmt=True) == value and date.timestamp() > observed_at:
                    seconds = parse_retry_after_seconds(
                        value, now=datetime.fromtimestamp(observed_at, timezone.utc)
                    )
            except (TypeError, ValueError, OverflowError, OSError):
                pass
    retry_at = observed_at + seconds if seconds is not None else None
    if seconds is not None and (
        not _number(seconds) or seconds > MAX_RETRY_AFTER_SECONDS or not _number(retry_at)
    ):
        seconds = retry_at = None
    return {
        "schema_version": 1,
        "http_status": 429,
        "observed_at": observed_at,
        "retry_after_seconds": seconds,
        "retry_at": retry_at,
    }


def sanitize_upstream_rate_limit(
    value: Any, *, started_at: float | None = None, now: float | None = None
) -> dict | None:
    """Read only the explicit new structure; never infer it from legacy fields.

    Historical valid waiting remains historical even after its timestamp passes.
    Consumers must separately determine whether that wait still lies ahead.
    """
    if not isinstance(value, dict):
        return None
    if type(value.get("schema_version")) is not int or value["schema_version"] != 1:
        return None
    if type(value.get("http_status")) is not int or value["http_status"] != 429:
        return None
    observed = value.get("observed_at")
    if not _number(observed):
        return None
    if started_at is not None and (not _number(started_at) or observed < started_at):
        return None
    if now is not None and (not _number(now) or observed > now):
        return None
    seconds, retry_at = value.get("retry_after_seconds"), value.get("retry_at")
    if not (
        _number(seconds)
        and seconds <= MAX_RETRY_AFTER_SECONDS
        and _number(retry_at)
        and retry_at >= observed
        and math.isclose(retry_at - observed, seconds, rel_tol=0, abs_tol=1e-6)
    ):
        seconds = retry_at = None
    return {
        "schema_version": 1,
        "http_status": 429,
        "observed_at": observed,
        "retry_after_seconds": seconds,
        "retry_at": retry_at,
    }
