"""Shared result shaping for literal conversation-history search."""

from __future__ import annotations

import re

MAX_SEARCH_QUERY_CHARS = 200
MAX_SEARCH_EXCERPT_CHARS = 320


def normalize_search_query(value: str) -> str:
    """Trim and bound a user-entered literal history query."""
    return str(value or "").strip()[:MAX_SEARCH_QUERY_CHARS]


def bounded_search_excerpt(content: str, query: str) -> str:
    """Return a short math-safe window around the first literal match."""
    from deeptutor.utils.latex.text_safe import extract_math_safe_window, truncate_math_safe

    text = str(content or "").strip()
    if not text:
        return ""
    match = re.search(re.escape(query), text, flags=re.IGNORECASE) if query else None
    if match is None:
        return truncate_math_safe(text, MAX_SEARCH_EXCERPT_CHARS)

    context_before = 96
    start = max(0, match.start() - context_before)
    end = min(len(text), start + MAX_SEARCH_EXCERPT_CHARS)
    if end - start < MAX_SEARCH_EXCERPT_CHARS:
        start = max(0, end - MAX_SEARCH_EXCERPT_CHARS)
    excerpt = extract_math_safe_window(text, start, end, max_len=MAX_SEARCH_EXCERPT_CHARS)
    if start and not excerpt.startswith("…"):
        excerpt = f"…{excerpt}"
    if end < len(text) and not excerpt.endswith("…"):
        excerpt = f"{excerpt}…"
    return excerpt


__all__ = [
    "MAX_SEARCH_EXCERPT_CHARS",
    "MAX_SEARCH_QUERY_CHARS",
    "bounded_search_excerpt",
    "normalize_search_query",
]
