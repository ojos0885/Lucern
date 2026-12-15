"""One silent-wait deadline, shared by response headers and streamed frames."""
from __future__ import annotations

import asyncio
from typing import Any

# Default stream budgets give thinking/reasoning models (e.g. Gemini medium)
# enough headroom before the first streamed frame arrives without hanging
# broken connections forever.
DEFAULT_STREAM_OPEN_TIMEOUT_S = 120.0
DEFAULT_STREAM_IDLE_TIMEOUT_S = 120.0
HIGH_REASONING_STREAM_OPEN_TIMEOUT_S = 240.0
HIGH_REASONING_STREAM_IDLE_TIMEOUT_S = 240.0

_HIGH_REASONING_EFFORTS = frozenset({"high", "xhigh", "max"})


def extract_reasoning_effort(
    request_kwargs: dict[str, Any] | None = None,
    *,
    fallback: str | None = None,
) -> str | None:
    """Read the effective reasoning effort from OpenAI/Gemini/extra_body kwargs."""
    if isinstance(request_kwargs, dict):
        direct = request_kwargs.get("reasoning_effort")
        if isinstance(direct, str) and direct.strip():
            return direct.strip().lower()
        reasoning = request_kwargs.get("reasoning")
        if isinstance(reasoning, dict):
            eff = reasoning.get("effort")
            if isinstance(eff, str) and eff.strip():
                return eff.strip().lower()
        extra_body = request_kwargs.get("extra_body")
        if isinstance(extra_body, dict):
            eb_direct = extra_body.get("reasoning_effort")
            if isinstance(eb_direct, str) and eb_direct.strip():
                return eb_direct.strip().lower()
            eb_reasoning = extra_body.get("reasoning")
            if isinstance(eb_reasoning, dict):
                eff = eb_reasoning.get("effort")
                if isinstance(eff, str) and eff.strip():
                    return eff.strip().lower()
            eb_google = extra_body.get("google")
            if isinstance(eb_google, dict):
                tc = eb_google.get("thinking_config")
                if isinstance(tc, dict):
                    lvl = tc.get("thinking_level")
                    if isinstance(lvl, str) and lvl.strip():
                        return lvl.strip().lower()
    if isinstance(fallback, str) and fallback.strip():
        return fallback.strip().lower()
    return None


def effective_stream_base_timeouts(
    open_override: float,
    idle_override: float,
    *,
    default_open_s: float = DEFAULT_STREAM_OPEN_TIMEOUT_S,
    default_idle_s: float = DEFAULT_STREAM_IDLE_TIMEOUT_S,
) -> tuple[float, float]:
    """Read configured stream idle timeout unless a test tightened module defaults."""
    from deeptutor.services.llm.stream_timeout import get_stream_idle_timeout_seconds

    configured = float(get_stream_idle_timeout_seconds())
    base_open = configured if open_override == default_open_s else float(open_override)
    base_idle = configured if idle_override == default_idle_s else float(idle_override)
    return base_open, base_idle


def resolve_stream_timeouts(
    base_open_s: float,
    base_idle_s: float,
    *,
    reasoning_effort: str | None = None,
) -> tuple[float, float]:
    """Scale stream open/idle timeouts for high reasoning efforts.

    Preserves tight unit-test monkeypatches (``base < 10s``) untouched so
    deterministic timeout tests finish immediately.
    """
    open_s = float(base_open_s)
    idle_s = float(base_idle_s)
    effort = str(reasoning_effort or "").strip().lower()
    if effort in _HIGH_REASONING_EFFORTS and open_s >= 10.0 and idle_s >= 10.0:
        open_s = max(open_s, HIGH_REASONING_STREAM_OPEN_TIMEOUT_S)
        idle_s = max(idle_s, HIGH_REASONING_STREAM_IDLE_TIMEOUT_S)
    return open_s, idle_s


def _field(value, name, default=None):
    return value.get(name, default) if isinstance(value, dict) else getattr(value, name, default)


class StreamProgressBudget:
    def __init__(self, first_timeout: float, idle_timeout: float):
        self.idle_timeout = idle_timeout
        self.deadline = asyncio.get_running_loop().time() + min(first_timeout, idle_timeout)

    def remaining(self) -> float:
        return max(0.0, self.deadline - asyncio.get_running_loop().time())

    def observe(self, frame) -> None:
        # Empty role/heartbeat/status frames must not keep a failed request
        # alive indefinitely. Actual reasoning is progress even without prose.
        kind = _field(frame, "type", "") or ""
        meaningful = bool(kind.endswith(".delta") and _field(frame, "delta"))
        meaningful = meaningful or bool(_field(frame, "usage"))
        meaningful = meaningful or kind in {"response.completed", "response.failed", "response.incomplete"}
        if kind in {"response.output_item.added", "response.output_item.done"}:
            item = _field(frame, "item", {})
            meaningful = meaningful or bool(_field(item, "content") or _field(item, "name"))
        for choice in _field(frame, "choices", ()) or ():
            delta = _field(choice, "delta", {})
            meaningful = meaningful or bool(_field(choice, "finish_reason"))
            meaningful = meaningful or any(_field(delta, key) for key in (
                "content", "reasoning_content", "reasoning", "tool_calls", "function_call",
            ))
            provider = _field(choice, "provider_specific_fields", {}) or {}
            preview = _field(provider, "tool_args_preview", {}) or {}
            meaningful = meaningful or bool(
                _field(provider, "reasoning_content") or _field(preview, "arguments")
            )
        if meaningful:
            self.deadline = asyncio.get_running_loop().time() + self.idle_timeout
