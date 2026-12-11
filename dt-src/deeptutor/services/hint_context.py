"""Bounded excerpts for short suggestions, retaining the answer's conclusion."""
from __future__ import annotations


def transcript_excerpt(value: str, limit: int) -> str:
    """Preserve both ends without increasing the existing character budget."""
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    marker = " …[middle omitted]… "
    if limit <= len(marker) + 1:
        return text[:max(0, limit)]
    budget = limit - len(marker)
    head = budget // 3
    return text[:head] + marker + text[-(budget - head):]
