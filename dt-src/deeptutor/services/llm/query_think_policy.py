"""0-token deterministic query-to-reasoning-effort policy (M10-Fast §5.3 + Patch #20).

Backwards-compatible facade delegating to :class:`ThinkBudgetPolicy` in
``deeptutor.services.llm.model_tier``. All 6 production callers and existing
``QueryThinkPolicy`` tests keep working with unchanged signatures.
"""

from __future__ import annotations

from typing import Any

from deeptutor.services.llm.model_tier import (
    QueryThinkClass,
    ThinkBudgetPolicy,
)


def lowest_non_thinking_effort(
    binding: str | None,
    model: str | None,
    *,
    metadata: dict[str, Any] | None = None,
) -> str | None:
    """Return the lowest legal non-thinking effort supported by *binding*/*model*."""
    return ThinkBudgetPolicy.lowest_non_thinking_effort(
        binding,
        model,
        metadata=metadata,
    )


def classify_query_think_class(
    query: str,
    *,
    metadata: dict[str, Any] | None = None,
    has_sources: bool = False,
) -> QueryThinkClass:
    """Classify *query* into one of four 0-token thinking tiers."""
    return ThinkBudgetPolicy.classify_query_think_class(
        query,
        metadata=metadata,
        has_sources=has_sources,
    )


def resolve_auto_reasoning_effort(
    query: str,
    binding: str | None = None,
    model: str | None = None,
    explicit_effort: str | None = None,
    *,
    metadata: dict[str, Any] | None = None,
    model_metadata: dict[str, Any] | None = None,
    has_sources: bool = False,
) -> str | None:
    """Resolve the reasoning effort for a turn, respecting explicit user locks."""
    return ThinkBudgetPolicy.resolve_auto_reasoning_effort(
        query,
        binding=binding,
        model=model,
        explicit_effort=explicit_effort,
        metadata=metadata,
        model_metadata=model_metadata,
        has_sources=has_sources,
    )


__all__ = [
    "QueryThinkClass",
    "classify_query_think_class",
    "lowest_non_thinking_effort",
    "resolve_auto_reasoning_effort",
]
