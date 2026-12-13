"""One retry for a structured call a reasoning model failed to answer.

This is the project's single rule for that failure. Any step that asks a
model for a whole structured payload in one shot should route through it
rather than growing its own retry, because every such step has the same
two indistinguishable outcomes and the same escape hatch.

A reasoning model pays for its hidden tokens out of the same ``max_tokens``
budget as its visible answer. When a prompt is large and the requested payload
is a whole JSON object — a book proposal, a spine, a page plan — the thinking
phase can consume the budget before a single character of JSON is emitted. The
provider does not raise: it returns a truncated body, or none at all, and
``parse_json_response`` hands back the caller's fallback. Every Book stage then
degrades silently — most visibly the spine, which collapses to one placeholder
"Overview" chapter (#1316).

The escape hatch is to ask the same model for the same thing with its thinking
turned down, which frees the budget for the answer — at
:data:`~deeptutor.services.llm.reasoning_params.RETRY_REASONING_EFFORT`, which
is where the choice of level and its reason live.

The streaming half of the same rule lives in
:class:`~deeptutor.runtime.agentic.labeled_step.LabeledStepResult`, whose
``reasoning_only`` flag reports the same starvation for a step that emits
labelled text rather than a payload: a round that produced reasoning, no
visible text and no tool calls. Two detectors, one disease — a budget spent
on hidden tokens — and one remedy, which is to ask again with thinking
turned down.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from deeptutor.services.llm.reasoning_params import RETRY_REASONING_EFFORT
from deeptutor.utils.json_parser import parse_json_response


def json_payload_is_usable(
    payload: Any,
    expected_key: str | None,
    *,
    expected_type: type | tuple[type, ...] | None = None,
) -> bool:
    """Validate JSON field presence without treating zero, false or [] as missing."""
    if not isinstance(payload, dict) or not payload:
        return False
    if expected_key is None:
        return True
    if expected_key not in payload:
        return False
    value = payload[expected_key]
    if expected_type is not None:
        # JSON booleans and numbers are distinct even though bool subclasses int.
        types = expected_type if isinstance(expected_type, tuple) else (expected_type,)
        return type(value) in types
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


async def payload_with_reasoning_retry(
    run: Callable[[str | None], Awaitable[str]],
    *,
    is_usable: Callable[[Any], bool],
    logger_instance: Any = None,
    strict: bool = False,
) -> Any:
    """Run ``run`` for a parsed payload, retrying once at low reasoning effort.

    ``run`` receives the ``reasoning_effort`` to use (``None`` on the first
    attempt = whatever the model is configured for) and returns the raw
    response text.

    ``is_usable`` decides what "the model answered" means for this call site,
    and it belongs to the caller: a step expecting an object keyed by
    ``sections`` and a step that also accepts a bare array cannot share one
    definition, and hard-coding either would make the other silently discard a
    good answer. Strict callers get None if neither result passes. Loose
    callers retain the first non-empty candidate for legacy recovery.
    """
    first = parse_json_response(await run(None), logger_instance=logger_instance, fallback=None)
    if is_usable(first):
        return first

    # Yield to queued cancellation/deadline callbacks before spending the
    # second attempt. Both awaits stay in the caller's operation and scope.
    # Transport errors and uncertain/partial operations propagate untouched.
    await asyncio.sleep(0)
    retried = parse_json_response(
        await run(RETRY_REASONING_EFFORT),
        logger_instance=logger_instance,
        fallback=None,
    )
    if is_usable(retried):
        return retried
    if strict:
        return None

    for candidate in (first, retried):
        if candidate:
            return candidate
    return None


async def json_with_reasoning_retry(
    run: Callable[[str | None], Awaitable[str]],
    *,
    expected_key: str | None = None,
    logger_instance: Any = None,
    strict: bool = False,
    expected_type: type | tuple[type, ...] | None = None,
) -> dict[str, Any]:
    """The object-shaped case of :func:`payload_with_reasoning_retry`.

    Guarantees a ``dict`` — callers index it directly — so a model that
    answered with a bare array is treated as not having answered. Returns
    ``{}`` when neither attempt produced an object, so callers keep their
    existing "empty means fall back" handling. Set strict to require the
    named field even on the last attempt. A type constraint implies strict.
    """
    payload = await payload_with_reasoning_retry(
        run,
        is_usable=lambda value: json_payload_is_usable(
            value, expected_key, expected_type=expected_type
        ),
        logger_instance=logger_instance,
        strict=strict or expected_type is not None,
    )
    return payload if isinstance(payload, dict) else {}


__all__ = [
    "json_payload_is_usable",
    "json_with_reasoning_retry",
    "payload_with_reasoning_retry",
]
