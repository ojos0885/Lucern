"""Thread-safe round-robin API key rotation with rate-limit cooldowns."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timezone
from email.utils import parsedate_to_datetime
import math
from threading import Lock
from time import monotonic, time

MAX_RETRY_AFTER_S = 300.0


def parse_retry_after(
    headers: Mapping[str, str] | None,
    *,
    now_epoch: float | None = None,
) -> float | None:
    """Parse an HTTP ``Retry-After`` header (seconds or HTTP-date), clamped to ``[0, 300]``."""
    if not headers:
        return None
    raw_value: str | None = None
    for name, value in headers.items():
        if str(name).strip().lower() == "retry-after":
            raw_value = str(value).strip()
            break
    if not raw_value:
        return None
    try:
        seconds = float(raw_value)
    except (TypeError, ValueError):
        seconds = None
    if seconds is not None:
        if math.isnan(seconds):
            return None
        return max(0.0, min(MAX_RETRY_AFTER_S, seconds))
    try:
        parsed_dt = parsedate_to_datetime(raw_value)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if parsed_dt is None:
        return None
    if parsed_dt.tzinfo is None:
        parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
    ref_now = time() if now_epoch is None else float(now_epoch)
    try:
        delta = parsed_dt.timestamp() - ref_now
    except (OverflowError, OSError, ValueError):
        return None
    return max(0.0, min(MAX_RETRY_AFTER_S, delta))


class KeyPool:
    """Rotate keys and cool a key after two HTTP 429 responses (or immediate Retry-After)."""

    def __init__(self, keys: list[str], cooldown_s: int = 60) -> None:
        self._keys = [str(key).strip() for key in keys if str(key).strip()]
        if not self._keys:
            raise ValueError("KeyPool requires at least one non-empty key")
        self._cooldown_s = max(0, cooldown_s)
        self._next_index = 0
        self._strikes = {key: 0 for key in self._keys}
        self._cooldown_until = {key: 0.0 for key in self._keys}
        self._lock = Lock()

    def __len__(self) -> int:
        """Return the number of configured keys."""
        return len(self._keys)

    def next(self) -> str:
        """Return the next key, preferring one that is not cooling down.

        When every key is cooling we still return the one that recovers
        soonest instead of refusing to serve. The pool spreads load across
        keys; it is not a circuit breaker. Raising here would convert a
        retryable provider 429 into an unretryable application error for the
        whole cooldown window — and for the common single-key setup that means
        every LLM and embedding call failing for a full minute, which is
        strictly worse than letting the provider's own 429 surface and be
        retried. The caller (``_KeyRotatingCompletions.create``) already marks
        the strike and re-raises the real 429 after exhausting its retry budget.
        """
        with self._lock:
            now = monotonic()
            for offset in range(len(self._keys)):
                index = (self._next_index + offset) % len(self._keys)
                key = self._keys[index]
                if self._cooldown_until[key] > now:
                    continue
                if self._cooldown_until[key]:
                    self._cooldown_until[key] = 0.0
                    self._strikes[key] = 0
                self._next_index = (index + 1) % len(self._keys)
                return key
            return min(self._keys, key=lambda candidate: self._cooldown_until[candidate])

    def mark_429(
        self,
        key: str,
        *,
        retry_after_s: float | None = None,
        strikes_to_cool: int = 2,
    ) -> None:
        """Record a rate limit; cool immediately on Retry-After or after ``strikes_to_cool`` strikes."""
        strikes = max(1, int(strikes_to_cool))
        clamped_retry: float | None = None
        if retry_after_s is not None:
            try:
                parsed = float(retry_after_s)
            except (TypeError, ValueError):
                parsed = None
            if parsed is not None and not math.isnan(parsed):
                clamped_retry = max(0.0, min(MAX_RETRY_AFTER_S, parsed))
        with self._lock:
            if key not in self._strikes:
                return
            if clamped_retry is not None and clamped_retry > 0.0:
                self._cooldown_until[key] = monotonic() + clamped_retry
                self._strikes[key] = max(self._strikes[key] + 1, strikes)
                return
            self._strikes[key] += 1
            if self._strikes[key] >= strikes:
                self._cooldown_until[key] = monotonic() + self._cooldown_s

    def is_all_cooling(self) -> bool:
        """Return True iff every configured key is currently inside a cooldown window."""
        with self._lock:
            now = monotonic()
            return all(self._cooldown_until[key] > now for key in self._keys)


def primary_api_key(value: str | list[str] | None) -> str | None:
    """The one key to use where a pool cannot be rotated.

    A configured credential became ``str | list[str]`` when key rotation
    landed, but most consumers take a single key: an auth header, an SDK
    client built once, a pipeline handed a credential. Passing the list
    through would render as ``"['sk-a', 'sk-b']"`` in an ``Authorization``
    header — a 401 whose cause is invisible. Reduce at the boundary instead,
    and reduce in one place so every such boundary agrees which key is first.

    An empty key is not a key, in either shape: ``""``, ``[]`` and ``[""]``
    all answer ``None``, so a caller can test the result rather than having
    to know which spelling the configuration happened to use.
    """
    first = value[0] if isinstance(value, list) and value else value
    return first or None if isinstance(first, str) else None


__all__ = ["MAX_RETRY_AFTER_S", "KeyPool", "parse_retry_after", "primary_api_key"]
