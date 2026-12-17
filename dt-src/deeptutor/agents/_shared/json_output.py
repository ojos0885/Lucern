"""Parsing helpers shared by agents that consume structured model output."""

from __future__ import annotations

import json
import re
from typing import Any

from deeptutor.utils.json_parser import parse_json_response
from deeptutor.utils.latex.json_escape import sanitize_latex_json_escapes

_LEADING_THINK_BLOCK_RE = re.compile(
    r"^\s*<think(?:\s[^>]*)?>.*?</think>\s*", re.IGNORECASE | re.DOTALL
)
_UNCLOSED_LEADING_THINK_RE = re.compile(r"^\s*<think(?:\s|>|$)", re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)


def _strip_leading_think_blocks(raw: str) -> tuple[str, bool]:
    """Strip leading ``<think>...</think>`` blocks without touching JSON payloads."""
    stripped = raw
    had_think = False
    while True:
        match = _LEADING_THINK_BLOCK_RE.match(stripped)
        if not match:
            break
        had_think = True
        stripped = stripped[match.end() :]
    if _UNCLOSED_LEADING_THINK_RE.match(stripped):
        # Never fall back to draft JSON inside an unclosed `<think>` reasoning block.
        return "", True
    return stripped.strip(), had_think


def _try_load_object(candidate: str) -> dict[str, Any] | None:
    sanitized = sanitize_latex_json_escapes(candidate)
    sources = (candidate,) if sanitized == candidate else (candidate, sanitized)
    for text in sources:
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except (json.JSONDecodeError, RecursionError):
            continue
    return None


def _scan_top_level_json_objects(text: str) -> list[tuple[int, dict[str, Any]]]:
    """Scan every ``{`` sequentially so prose/LaTeX braces before JSON never jump past it (#3638)."""
    decoder = json.JSONDecoder()
    candidates: list[tuple[int, dict[str, Any]]] = []
    sanitized = sanitize_latex_json_escapes(text)
    sources = (text,) if sanitized == text else (text, sanitized)

    for source in sources:
        pos = 0
        length = len(source)
        while pos < length:
            start = source.find("{", pos)
            if start == -1:
                break
            try:
                value, end = decoder.raw_decode(source, start)
            except (json.JSONDecodeError, RecursionError):
                # Advance by 1 character (never err.pos) so unclosed braces or
                # quotes in natural language / LaTeX prefixes cannot skip the real object.
                pos = start + 1
                continue
            if isinstance(value, dict):
                candidates.append((end - start, value))
                pos = end
            else:
                pos = start + 1
    return candidates


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract a valid top-level JSON object from raw model output.

    Resilient to leading ``<think>...</think>`` reasoning (never falling back to
    JSON inside ``<think>``), Markdown code fences, and prose/LaTeX prefixes
    containing braces such as ``集合 {a, b}`` or ``\\frac{1}{2}`` (#3638).
    """
    raw = (text or "").strip()
    if not raw:
        return {}

    # 1. Fast path: the entire payload is already a single valid JSON object
    #    (preserves literal `<think>` and fenced examples inside JSON strings).
    direct = _try_load_object(raw)
    if direct is not None:
        return direct

    # 2. Strip leading reasoning blocks; never fall back to JSON inside `<think>`.
    body, had_think = _strip_leading_think_blocks(raw)
    if not body:
        raise json.JSONDecodeError("No JSON object found", raw, 0)

    if had_think:
        direct_body = _try_load_object(body)
        if direct_body is not None:
            return direct_body

    # 3. Collect valid JSON objects from both fenced blocks and top-level brace
    #    scans so neither LaTeX/prose braces nor embedded fenced examples inside
    #    a JSON string can shadow the real top-level JSON object (#3638).
    candidates: list[tuple[int, dict[str, Any]]] = []
    for match in _CODE_FENCE_RE.finditer(body):
        block = match.group(1).strip()
        if not block:
            continue
        loaded = _try_load_object(block)
        if loaded is not None:
            candidates.append((len(block), loaded))
        else:
            candidates.extend(_scan_top_level_json_objects(block))

    candidates.extend(_scan_top_level_json_objects(body))
    if candidates:
        return max(candidates, key=lambda item: item[0])[1]

    # 4. Final fallback to shared repair parser on the stripped body only.
    parsed = parse_json_response(body, fallback=None)
    if isinstance(parsed, dict):
        return parsed
    raise json.JSONDecodeError("No JSON object found", raw, 0)


__all__ = ["extract_json_object"]
