"""Coercion for provider ``usage`` payloads.

Token counts arrive in three shapes and every reader used to guess for itself:

* a plain dict — DeepTutor's own :class:`~deeptutor.services.llm.types.TutorStreamChunk`
  carries ``usage: dict[str, int]``, and the native adapters build one directly;
* a pydantic model — the OpenAI SDK's ``CompletionUsage``;
* a bare object with attributes — some gateways and the Responses API SDK.

Four call sites each re-derived that guess, so teaching the codebase a new
shape meant finding all four (the bug fixed in #919 was exactly one of them
missing the dict case). This module is the only place the guessing happens.

Key names differ by API dialect — chat completions says ``prompt_tokens`` while
the Responses API says ``input_tokens`` — so :func:`token_counts` takes the
source names and always returns DeepTutor's canonical triple.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import re
from typing import Any

CANONICAL_KEYS: tuple[str, str, str] = ("prompt_tokens", "completion_tokens", "total_tokens")

_IMPLICIT_CACHE_GEMINI_PREFIXES: tuple[str, ...] = (
    "gemini-2.5",
    "gemini-3",
    "gemini-4",
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
    "gemini-pro-latest",
)
_GEMINI_VERSION_RE = re.compile(r"^gemini-(\d+)(?:\.(\d+))?(?:[-_.]|$)")
_NON_CHAT_GEMINI_MARKERS: tuple[str, ...] = ("embedding", "embed", "imagen", "veo", "-tts")


def _is_gemini_25_plus(base_model: str) -> bool:
    if base_model.startswith(_IMPLICIT_CACHE_GEMINI_PREFIXES):
        return True
    match = _GEMINI_VERSION_RE.match(base_model)
    if not match:
        return False
    major = int(match.group(1))
    minor = int(match.group(2) or 0)
    return (major, minor) >= (2, 5)


def supports_implicit_prompt_cache(
    *,
    provider: str | None = None,
    model: str | None = None,
    channel: str | None = None,
) -> bool:
    """Return True when the provider/model reports implicit prefix caching.

    Gemini 2.5+ (including 3.x / 4.x+) chat models enable implicit context
    caching by default and omit ``cached_tokens`` on cold-start cache misses,
    whereas non-Gemini providers and legacy Gemini 1.x/2.0 models do not.
    """
    prov = (provider or "").strip().lower().replace("-", "_")
    chan = (channel or "").strip().lower().replace("-", "_")
    raw_model = (model or "").strip().lower()
    base_model = raw_model.split("/")[-1] if raw_model else ""
    if any(marker in base_model for marker in _NON_CHAT_GEMINI_MARKERS):
        return False
    if _is_gemini_25_plus(base_model):
        return True
    if base_model.startswith("gemini-"):
        return False
    return chan in {"gemini", "google", "google_genai"} or prov in {
        "gemini",
        "google",
        "google_genai",
    }


def usage_mapping(payload: Any, *, keys: Sequence[str] = CANONICAL_KEYS) -> dict[str, Any]:
    """Return *payload* as a plain mapping, or ``{}`` when it carries nothing.

    ``keys`` is only consulted for the bare-object case: a mapping and a
    pydantic model already hand over every field they have, while an arbitrary
    object has to be asked for names.
    """
    if payload is None:
        return {}
    if isinstance(payload, Mapping):
        return dict(payload)
    dump = getattr(payload, "model_dump", None)
    if callable(dump):
        try:
            dumped = dump()
        except Exception:  # a model_dump that needs arguments is not ours to call
            dumped = None
        if isinstance(dumped, Mapping):
            return dict(dumped)
    return {key: getattr(payload, key) for key in keys if hasattr(payload, key)}


def token_counts(
    payload: Any,
    *,
    prompt: str = "prompt_tokens",
    completion: str = "completion_tokens",
    total: str = "total_tokens",
) -> dict[str, int]:
    """Canonical ``{prompt,completion,total}_tokens`` triple from any usage shape.

    Returns ``{}`` when the payload reports no tokens at all, so callers can
    keep using truthiness to mean "this frame had no usage report" — a
    zero-filled dict would look like a real report of zero.

    ``total`` falls back to ``prompt + completion``: providers that omit it
    (or send it as 0) still get a usable total.
    """
    frame = usage_mapping(payload, keys=(prompt, completion, total))
    if not frame:
        return {}
    prompt_tokens = _as_int(frame.get(prompt))
    completion_tokens = _as_int(frame.get(completion))
    total_tokens = _as_int(frame.get(total)) or prompt_tokens + completion_tokens
    if not (prompt_tokens or completion_tokens or total_tokens):
        return {}
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
    }


def usage_breakdown(
    payload: Any,
    *,
    prompt: str = "prompt_tokens",
    completion: str = "completion_tokens",
    total: str = "total_tokens",
    implicit_cache_supported: bool = False,
) -> dict[str, int]:
    """Return canonical token counts plus optional reasoning and cache counts.

    OpenAI-compatible chat completions put the reasoning count under
    ``completion_tokens_details`` while Responses API payloads use
    ``output_tokens_details``, and Gemini gateways may send
    ``thoughts_token_count`` / ``thoughtsTokenCount`` or fold reasoning into
    ``total_tokens`` without detailing it. Keeping the detail in this small
    normalized frame lets diagnostics distinguish a response that spent its
    budget on reasoning from one that generated visible output, without changing
    the accounting contract of :func:`token_counts`.
    """
    frame = usage_mapping(
        payload,
        keys=(
            prompt,
            completion,
            total,
            "input_tokens",
            "output_tokens",
            "promptTokenCount",
            "candidatesTokenCount",
            "totalTokenCount",
            "prompt_token_count",
            "candidates_token_count",
            "total_token_count",
            "reasoning_tokens",
            "thoughts_token_count",
            "thoughtsTokenCount",
            "completion_tokens_details",
            "output_tokens_details",
            "prompt_tokens_details",
            "input_tokens_details",
            "cached_tokens",
            "cache_read_input_tokens",
            "cache_creation_input_tokens",
            "prompt_cache_hit_tokens",
            "prompt_cache_miss_tokens",
            "cached_content_token_count",
            "cachedContentTokenCount",
            "cachedTokens",
            "usage_metadata",
            "usageMetadata",
            "extra_content",
        ),
    )
    if prompt not in frame:
        if "input_tokens" in frame:
            prompt = "input_tokens"
            completion = "output_tokens"
        elif "promptTokenCount" in frame:
            prompt = "promptTokenCount"
            completion = "candidatesTokenCount"
            total = "totalTokenCount"
        elif "prompt_token_count" in frame:
            prompt = "prompt_token_count"
            completion = "candidates_token_count"
            total = "total_token_count"
    counts = token_counts(frame, prompt=prompt, completion=completion, total=total)
    if not counts:
        # A fully cached Anthropic request can report zero uncached input/output.
        if prompt == "input_tokens" and any(
            _as_int(frame.get(k))
            for k in ("cache_read_input_tokens", "cache_creation_input_tokens")
        ):
            counts = dict.fromkeys(CANONICAL_KEYS, 0)
        else:
            return {}
    cached = None
    for key in (
        "cache_read_input_tokens",
        "cached_tokens",
        "cachedTokens",
        "prompt_cache_hit_tokens",
        "cached_content_token_count",
        "cachedContentTokenCount",
    ):
        if frame.get(key) is not None:
            cached = frame[key]
            break
    if cached is None:
        nested_cache_keys = (
            "cached_tokens",
            "cachedTokens",
            "cached_content_token_count",
            "cachedContentTokenCount",
        )
        for key in ("prompt_tokens_details", "input_tokens_details", "usage_metadata", "usageMetadata"):
            details = usage_mapping(frame.get(key), keys=nested_cache_keys)
            for detail_key in nested_cache_keys:
                if details.get(detail_key) is not None:
                    cached = details[detail_key]
                    break
            if cached is not None:
                break
    if cached is None and frame.get("extra_content") is not None:
        extra = usage_mapping(frame.get("extra_content"), keys=("google",))
        google_meta = usage_mapping(extra.get("google"), keys=("usageMetadata", "usage_metadata"))
        for key in ("usageMetadata", "usage_metadata"):
            details = usage_mapping(
                google_meta.get(key),
                keys=("cachedContentTokenCount", "cached_content_token_count", "cached_tokens"),
            )
            for detail_key in ("cachedContentTokenCount", "cached_content_token_count", "cached_tokens"):
                if details.get(detail_key) is not None:
                    cached = details[detail_key]
                    break
            if cached is not None:
                break
    creation = frame.get("cache_creation_input_tokens")
    # Native Anthropic input_tokens excludes cache reads AND cache writes.
    # Canonical/OpenAI prompt_tokens already includes those tokens.
    if prompt == "input_tokens" and ("cache_read_input_tokens" in frame or creation is not None):
        counts["prompt_tokens"] += _as_int(cached) + _as_int(creation)
        counts["total_tokens"] = counts["prompt_tokens"] + counts["completion_tokens"]
    if cached is not None:
        counts["cache_read_input_tokens"] = min(_as_int(cached), counts["prompt_tokens"])
    elif implicit_cache_supported:
        counts["cache_read_input_tokens"] = 0
    if creation is not None:
        counts["cache_creation_input_tokens"] = min(_as_int(creation), counts["prompt_tokens"])
    reasoning = None
    for key in ("reasoning_tokens", "thoughts_token_count", "thoughtsTokenCount"):
        if frame.get(key) is not None:
            reasoning = frame[key]
            break
    if reasoning is None:
        for key in ("completion_tokens_details", "output_tokens_details"):
            details = usage_mapping(
                frame.get(key),
                keys=("reasoning_tokens", "thoughts_token_count", "thoughtsTokenCount"),
            )
            for detail_key in ("reasoning_tokens", "thoughts_token_count", "thoughtsTokenCount"):
                if details.get(detail_key) is not None:
                    reasoning = details.get(detail_key)
                    break
            if reasoning is not None:
                break
    if reasoning is not None:
        counts["reasoning_tokens"] = _as_int(reasoning)
    else:
        remainder = counts["total_tokens"] - (counts["prompt_tokens"] + counts["completion_tokens"])
        if remainder > 0 and (counts["prompt_tokens"] or counts["completion_tokens"]):
            counts["reasoning_tokens"] = remainder
    return counts


def _as_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


__all__ = [
    "CANONICAL_KEYS",
    "supports_implicit_prompt_cache",
    "token_counts",
    "usage_breakdown",
    "usage_mapping",
]
