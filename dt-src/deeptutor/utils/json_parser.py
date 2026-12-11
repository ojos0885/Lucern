#!/usr/bin/env python
"""
Robust JSON parsing utilities with automatic repair and markdown extraction.

Provides safe JSON parsing that handles:
- Markdown code block wrapping (```json...```)
- Malformed JSON (missing commas, trailing commas, etc.)
- Unescaped newlines and control characters
- Empty responses
"""

import json
import logging
import re
from typing import Any

_repair_json_fn: Any = None

try:
    from json_repair import repair_json as _repair_json_import
except ImportError:
    pass
else:
    _repair_json_fn = _repair_json_import

# Keep a public alias so tests and callers can patch the repair hook directly.
repair_json = _repair_json_fn

logger = logging.getLogger(__name__)

from deeptutor.utils.latex.json_escape import (
    sanitize_latex_json_escapes as _sanitize_latex_json_escapes,
)

_UNSET = object()

_CLOSED_THINK_RE = re.compile(
    r"(?:<\s*(think(?:ing)?|thought|reasoning)\b[^>]*>.*?<\s*/\s*\1\s*>|<\|begin_of_thought\|>.*?<\|end_of_thought\|>)",
    flags=re.DOTALL | re.IGNORECASE,
)
_OPEN_THINK_RE = re.compile(
    r"(?:<\s*(?:think(?:ing)?|thought|reasoning)\b[^>]*>|<\|begin_of_thought\|>)",
    flags=re.IGNORECASE,
)
_CLOSE_THINK_RE = re.compile(
    r"(?:<\s*/\s*(?:think(?:ing)?|thought|reasoning)\s*>|<\|end_of_thought\|>)",
    flags=re.IGNORECASE,
)


def strip_thinking_blocks(text: str) -> tuple[str, bool]:
    """Strip extended thinking blocks and template-prefilled orphan close tags.

    Returns ``(cleaned_text, had_unclosed_think)``. When an unclosed think block
    is present, only a clean trailing JSON value extending to the exact end of
    *text* (zero trailing prose) is preserved; truncated draft JSON inside an
    aborted thinking trace is rejected (returns ``("", True)``).
    """
    raw = str(text or "")
    if not raw.strip():
        return "", False

    # 1. Strip template-prefilled orphan close tag before any open tag
    open_m = _OPEN_THINK_RE.search(raw)
    close_m = _CLOSE_THINK_RE.search(raw)
    if close_m is not None and (open_m is None or close_m.start() < open_m.start()):
        raw = raw[close_m.end() :]

    # 2. Strip all closed reasoning blocks across the supported tag family
    cleaned = _CLOSED_THINK_RE.sub("", raw)

    # 3. Handle any remaining unclosed opening think tag safely
    unclosed_m = _OPEN_THINK_RE.search(cleaned)
    if unclosed_m is None:
        return cleaned.strip(), False

    prefix = cleaned[: unclosed_m.start()].strip()
    if prefix:
        return prefix, True

    after = cleaned[unclosed_m.end() :].strip()
    if not after:
        return "", True

    # Preserve clean trailing JSON payload after an unclosed prelude ONLY when
    # strict json.JSONDecoder().raw_decode consumes to the exact end (no trailing prose).
    decoder = json.JSONDecoder()
    pos = 0
    while pos < len(after):
        starts = [i for i in (after.find("{", pos), after.find("[", pos)) if i != -1]
        if not starts:
            break
        start = min(starts)
        try:
            _, consumed = decoder.raw_decode(after[start:])
        except (json.JSONDecodeError, RecursionError):
            pos = start + 1
            continue
        if not after[start + consumed :].strip():
            return after[start:].strip(), True
        pos = start + 1

    return "", True


def _decode_longest_json_value(text: str) -> Any:
    """Return the longest top-level JSON value decodable from *text*.

    LLM responses may surround the payload with prose on either side, and that
    prose can itself contain small valid JSON fragments (e.g. schema examples
    in a reasoning prelude — issues #673/#692). Decoding every candidate and
    keeping the longest one picks the actual payload over such fragments.
    Returns ``_UNSET`` when nothing decodes.
    """
    decoder = json.JSONDecoder()
    best: Any = _UNSET
    best_length = 0
    pos = 0
    while True:
        starts = [i for i in (text.find("{", pos), text.find("[", pos)) if i != -1]
        if not starts:
            return best
        start = min(starts)
        try:
            parsed, consumed = decoder.raw_decode(text[start:])
        except json.JSONDecodeError as err:
            # Resume past the failure point: an opener inside the failed span
            # could only yield a fragment of it, and repair handles those.
            pos = start + max(1, err.pos)
            continue
        except RecursionError:
            return best
        if consumed > best_length:
            best, best_length = parsed, consumed
        pos = start + consumed


def parse_json_response(
    response: str,
    logger_instance: Any = None,
    fallback: Any = _UNSET,
) -> Any:
    """
    Safely parse JSON from LLM responses with automatic repair.

    Implements a parsing strategy that preserves valid JSON first, then tries
    markdown extraction, embedded values, and automated repair.

    Args:
        response: Raw string response from LLM
        logger_instance: Logger instance for debugging (optional)
        fallback: Value to return if all parsing fails.
                  Pass ``None`` explicitly to get ``None`` on failure;
                  omit the argument (or leave default) to get ``{}``.

    Returns:
        Parsed JSON object, or fallback value if parsing fails

    Example:
        >>> response = '```json\\n{"key": "value"}\\n```'
        >>> data = parse_json_response(response)
        >>> data
        {'key': 'value'}
    """
    log = logger_instance or logger

    if fallback is _UNSET:
        fallback = {}

    # Handle empty response
    if not response or not response.strip():
        log.warning("LLM returned empty response")
        return fallback

    response = _sanitize_latex_json_escapes(response)

    # Parse the complete response before looking for markdown fences. A valid
    # JSON string value can itself contain fenced source code (#825).
    try:
        return json.loads(response)
    except (json.JSONDecodeError, TypeError) as parse_error:
        log.debug(f"Complete response JSON parse failed: {parse_error}")

    # Strip leading closed reasoning blocks and template-prefilled orphan </think>
    # prefixes before looking for markdown fences. Leave tags inside an actual
    # valid JSON string untouched (handled by json.loads above).
    open_m = _OPEN_THINK_RE.search(response)
    close_m = _CLOSE_THINK_RE.search(response)
    if close_m is not None and (open_m is None or close_m.start() < open_m.start()):
        response = response[close_m.end() :]
    leading_reasoning = re.compile(
        r"\s*(?:<\s*(think(?:ing)?|thought|reasoning)\b[^>]*>.*?<\s*/\s*\1\s*>|<\|begin_of_thought\|>.*?<\|end_of_thought\|>)",
        flags=re.DOTALL | re.IGNORECASE,
    )
    start = 0
    while block := leading_reasoning.match(response, start):
        start = block.end()
    response = response[start:]
    if not response.strip():
        log.warning("LLM response contained only <think> reasoning, no JSON payload")
        return fallback

    # Explicit JSON fences take precedence over unlabeled examples. Consume
    # every fence so a closing delimiter cannot masquerade as another opener.
    extracted_response = response
    if "```" in response:
        fence = re.compile(r"```([A-Za-z0-9_-]*)[ \t]*\n?(.*?)```", re.DOTALL)
        matches = list(fence.finditer(response))
        blocks = [m[2].strip() for m in matches if m[1].lower() == "json"]
        if not blocks:
            blocks = [m[2].strip() for m in matches if not m[1]]
        if blocks:
            extracted_response = next(
                (block for block in blocks if block.startswith(("{", "["))), blocks[0]
            )
            log.debug("Extracted JSON from markdown code block")
        elif matches:
            # Other languages are examples, not candidate response payloads.
            extracted_response = fence.sub("", response)

    # Parse an extracted fence before any <think> stripping.
    try:
        return json.loads(extracted_response)
    except (json.JSONDecodeError, TypeError) as parse_error:
        log.debug(f"Direct JSON parse failed: {parse_error}")

    # Strategy 1b: strip extended chain-of-thought blocks and orphan close tags,
    # rejecting truncated draft JSON inside an unclosed <think> while keeping
    # clean trailing JSON payloads intact.
    if _OPEN_THINK_RE.search(extracted_response) or _CLOSE_THINK_RE.search(extracted_response):
        cleaned, had_unclosed = strip_thinking_blocks(extracted_response)
        if not cleaned:
            log.warning("LLM response contained only reasoning or truncated <think> draft")
            return fallback
        if cleaned != extracted_response.strip():
            try:
                return json.loads(cleaned)
            except (json.JSONDecodeError, TypeError):
                if had_unclosed:
                    return fallback
                extracted_response = cleaned

    # Prefer raw_decode before repair so brace-bearing prose around the payload
    # cannot corrupt it (json-repair would wrap payload + trailing prose into
    # an array). The longest decodable value wins, so a schema example inside
    # a reasoning prelude never shadows the real payload behind it (#692).
    if isinstance(extracted_response, str):
        decoded = _decode_longest_json_value(extracted_response)
        if decoded is not _UNSET:
            return decoded

    # Strategy 2: Try json-repair if available
    if repair_json is None:
        log.warning("json-repair library not installed, cannot repair malformed JSON")
        log.debug(f"Response: {extracted_response[:200]}")
        return fallback

    try:
        log.debug("Attempting JSON repair")
        repaired = repair_json(extracted_response)
        result = json.loads(repaired)
        log.info("Successfully repaired malformed JSON")
        return result
    except Exception as repair_error:
        # Most callers use this helper as best-effort parsing with an explicit
        # fallback. Non-JSON prose is common in LLM/tool output and should not
        # look like a backend failure when the caller can safely continue.
        log.debug(f"JSON repair failed: {repair_error}")
        log.debug(f"Response: {extracted_response[:200]}")
        return fallback


def safe_json_loads(data: str, fallback: Any = _UNSET) -> Any:
    """
    Simple wrapper for safe JSON loading.

    Args:
        data: JSON string
        fallback: Value to return on failure (default: {})

    Returns:
        Parsed JSON or fallback value
    """
    if fallback is _UNSET:
        fallback = {}
    try:
        return json.loads(_sanitize_latex_json_escapes(data))
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(f"JSON parse error: {e}")
        return fallback
