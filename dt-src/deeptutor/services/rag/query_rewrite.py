"""Single-query rewrite for retrieval.

Rewrites a conversational or anaphoric user query into one self-contained,
keyword-leaning search query before it reaches the KB pipeline. The layer is
fail-open by design: any LLM error, timeout, or empty output falls back to
the original query so retrieval never fails because of a rewrite.

Only the ``standalone`` strategy exists in v1 (one LLM call, one query).
``multi_query`` is reserved for a follow-up PR; the settings schema already
carries the ``strategy`` field so no migration is needed later.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import logging
import re
import time
from typing import Any, Optional

logger = logging.getLogger(__name__)

#: Rewrite is disabled / was forced off.
STRATEGY_OFF = "off"
#: Single self-contained query produced by one LLM call.
STRATEGY_STANDALONE = "standalone"
#: Multi-query expansion (original + up to 2 semantic variants fused via RRF).
STRATEGY_MULTI_QUERY = "multi_query"

#: Strategies ``maybe_rewrite`` accepts (``off`` forces the pass-through).
KNOWN_STRATEGIES = (STRATEGY_OFF, STRATEGY_STANDALONE, STRATEGY_MULTI_QUERY)

_LIST_PREFIX_RE = re.compile(r"^\s*(?:\d+[.)、]|[-*•+])\s+")
_EXPLICIT_PAGE_OR_FORMULA_RE = re.compile(
    r"(?:\[p\.\d+(?:-\d+)?\]|第\s*\d+\s*页|\bpages?\s+\d+|§\s*\d+(?:\.\d+)*|"
    r"\b(?:equation|eq\.?|formula|theorem|lemma|corollary)\s*[\[(]?\s*\d+(?:\.\d+)*|"
    r"[=^\\]|\$\$)",
    re.I,
)
_ANAPHORA_RE = re.compile(
    r"(?:它|它们|这个|那个|这些|那些|上述|上面|前面|刚才|前者|后者|该式|该定理|"
    r"\b(?:it|its|they|them|their|this|that|these|those|such|above|previous|former|latter|same)\b)",
    re.I,
)


def _should_short_circuit_rewrite(query: str) -> bool:
    """0-LLM bypass for self-contained explicit page/formula queries without anaphora."""
    text = (query or "").strip()
    if not text or _ANAPHORA_RE.search(text):
        return False
    return bool(_EXPLICIT_PAGE_OR_FORMULA_RE.search(text))


def _lowest_non_thinking_effort(binding: str, model: str) -> str | None:
    try:
        from deeptutor.services.llm.query_think_policy import lowest_non_thinking_effort

        return lowest_non_thinking_effort(binding, model)
    except Exception:
        pass
    try:
        from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts

        options = supported_reasoning_efforts(binding or "", model or "")
        return next((v for v in ("none", "minimal", "low") if v in options), None)
    except Exception:
        return None

_SYSTEM_PROMPT = (
    "You rewrite a user question into a single self-contained search query "
    "for a document retrieval engine. Keep the original language (never "
    "translate). Resolve pronouns and conversational context into explicit "
    "keywords. Output ONLY the rewritten query, no quotes, no explanation."
)

_MULTI_QUERY_SYSTEM_PROMPT = (
    "You generate 2 complementary search queries for a textbook/document retrieval engine "
    "to improve recall alongside the user's original query. Keep the original language "
    "(never translate), preserve exact math/technical terms, and vary phrasing or synonyms. "
    "Output ONLY the 2 queries, one per line, with no numbering, bullets, quotes, or explanation."
)


@dataclass(frozen=True)
class RewriteOutcome:
    """What the rewrite layer did to one query."""

    original: str
    rewritten: str
    strategy: str
    latency_ms: float = 0.0
    error: str = ""
    queries: tuple[str, ...] = ()

    @property
    def applied(self) -> bool:
        """True when the query sent to the engine differs from the input."""
        if len(self.queries) > 1:
            return True
        return bool(self.rewritten) and self.rewritten != self.original

    def to_dict(self) -> dict[str, Any]:
        """Serializable form attached to search results and eval reports."""
        data: dict[str, Any] = {
            "original": self.original,
            "rewritten": self.rewritten,
            "strategy": self.strategy,
            "latency_ms": round(self.latency_ms, 1),
            "error": self.error,
        }
        if len(self.queries) > 1:
            data["queries"] = list(self.queries)
        return data


def _clean_rewritten(raw: str) -> str:
    """Take the first non-empty line of LLM output, minus wrapping quotes."""
    for line in (raw or "").splitlines():
        text = line.strip().strip("\"'“”‘’")
        if text:
            return text
    return ""


def parse_multi_queries(original: str, raw: str, *, max_variants: int = 2) -> tuple[str, ...]:
    """Parse LLM multi-query output, always preserving ``original`` at index 0."""
    base = (original or "").strip()
    out: list[str] = [base] if base else []
    seen = {base.casefold()} if base else set()
    for line in (raw or "").splitlines():
        cleaned = _LIST_PREFIX_RE.sub("", line.strip()).strip().strip("\"'“”‘’")
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(cleaned)
        if len(out) >= 1 + max(0, int(max_variants)):
            break
    return tuple(out)


def _is_exact_exercise_query(query: str) -> bool:
    """Skip multi-query expansion on explicit textbook exercise lookups."""
    try:
        from deeptutor.services.rag.pipelines.native.exercise_lookup import requested_exercises

        wanted, _kind = requested_exercises(query)
        return bool(wanted)
    except Exception:
        return False


async def rewrite_query(
    query: str,
    *,
    settings: dict[str, Any] | None = None,
    complete_fn: Callable[..., Awaitable[str]] | None = None,
) -> RewriteOutcome:
    """Rewrite ``query`` per ``settings``; always fail open to the original."""
    original = query if isinstance(query, str) else ""
    started = time.monotonic()
    strategy = STRATEGY_STANDALONE
    try:
        cfg = settings or {}
        strategy = str(cfg.get("strategy") or STRATEGY_STANDALONE).strip().lower()
        if strategy not in KNOWN_STRATEGIES:
            strategy = STRATEGY_STANDALONE
        if not bool(cfg.get("enabled", False)) or strategy == STRATEGY_OFF:
            return RewriteOutcome(original=original, rewritten=original, strategy=STRATEGY_OFF)
        min_chars = int(cfg.get("min_query_chars") or 0)
        if len(original.strip()) < max(0, min_chars):
            return RewriteOutcome(original=original, rewritten=original, strategy=strategy)
        if strategy == STRATEGY_MULTI_QUERY and _is_exact_exercise_query(original):
            return RewriteOutcome(
                original=original,
                rewritten=original,
                strategy=strategy,
                queries=(original,),
            )
        if _should_short_circuit_rewrite(original):
            return RewriteOutcome(
                original=original,
                rewritten=original,
                strategy=strategy,
                queries=(original,) if strategy == STRATEGY_MULTI_QUERY else (),
            )
        raw_timeout = cfg.get("timeout_seconds")
        model = str(cfg.get("model") or "").strip() or None
        system_prompt = (
            _MULTI_QUERY_SYSTEM_PROMPT if strategy == STRATEGY_MULTI_QUERY else _SYSTEM_PROMPT
        )
        if complete_fn is not None:
            timeout = float(raw_timeout or 2.0)
            if model is not None:
                raw = await asyncio.wait_for(
                    complete_fn(query, system_prompt=system_prompt, model=model),
                    timeout=timeout,
                )
            else:
                raw = await asyncio.wait_for(
                    complete_fn(query, system_prompt=system_prompt),
                    timeout=timeout,
                )
        else:
            from deeptutor.services.llm import complete as _default_complete, get_llm_config
            from deeptutor.services.model_selection.tasks import TaskKind, task_llm_scope

            timeout = min(float(raw_timeout or 2.0), 2.0)
            with task_llm_scope(TaskKind.QUERY_REWRITE) as scoped_cfg:
                call_kwargs: dict[str, Any] = {"system_prompt": system_prompt}
                if model is not None:
                    call_kwargs["model"] = model
                cfg_obj = scoped_cfg
                if cfg_obj is None:
                    try:
                        cfg_obj = get_llm_config()
                    except Exception:
                        cfg_obj = None
                if cfg_obj is not None:
                    binding = str(
                        getattr(cfg_obj, "provider_name", None)
                        or getattr(cfg_obj, "binding", None)
                        or ""
                    )
                    resolved_model = model or str(getattr(cfg_obj, "model", None) or "")
                    effort = _lowest_non_thinking_effort(binding, resolved_model)
                    if effort is not None:
                        call_kwargs["reasoning_effort"] = effort
                raw = await asyncio.wait_for(
                    _default_complete(query, **call_kwargs),
                    timeout=timeout,
                )
        if strategy == STRATEGY_MULTI_QUERY:
            queries = parse_multi_queries(original, raw, max_variants=2)
            latency_ms = (time.monotonic() - started) * 1000.0
            if len(queries) <= 1:
                return RewriteOutcome(
                    original=original,
                    rewritten=original,
                    strategy=strategy,
                    latency_ms=latency_ms,
                    error="empty_rewrite" if not raw.strip() else "",
                    queries=(original,),
                )
            return RewriteOutcome(
                original=original,
                rewritten=queries[0],
                strategy=strategy,
                latency_ms=latency_ms,
                queries=queries,
            )
        rewritten = _clean_rewritten(raw)
    except Exception as exc:
        logger.warning("Query rewrite failed (%s); using the original query", type(exc).__name__)
        return RewriteOutcome(
            original=original,
            rewritten=original,
            strategy=strategy,
            latency_ms=(time.monotonic() - started) * 1000.0,
            error=f"{type(exc).__name__}: {exc}",
        )

    latency_ms = (time.monotonic() - started) * 1000.0
    if not rewritten:
        return RewriteOutcome(
            original=original,
            rewritten=original,
            strategy=strategy,
            latency_ms=latency_ms,
            error="empty_rewrite",
        )
    return RewriteOutcome(
        original=original,
        rewritten=rewritten,
        strategy=strategy,
        latency_ms=latency_ms,
    )


async def maybe_rewrite(
    query: str,
    *,
    rewrite: bool | None = None,
    settings: dict[str, Any] | None = None,
    complete_fn: Callable[..., Awaitable[str]] | None = None,
) -> tuple[str, Optional[RewriteOutcome]]:
    """Return ``(effective_query, outcome)`` for :meth:`RAGService.search`.

    ``rewrite`` is the per-call override: True forces the rewrite on, False
    forces it off, None follows the runtime settings. Returns ``(query, None)``
    when the layer is off so callers only attach provenance when active.
    """
    if rewrite is False:
        return query, None
    try:
        cfg = settings
        if cfg is None:
            from deeptutor.services.config import get_runtime_settings_service

            cfg = get_runtime_settings_service().load_query_rewrite()
        cfg = dict(cfg)
        if rewrite is not None:
            cfg["enabled"] = bool(rewrite)
    except Exception as exc:
        logger.warning(
            "Query rewrite settings failed (%s); using the original query", type(exc).__name__
        )
        return query, RewriteOutcome(
            original=query,
            rewritten=query,
            strategy=STRATEGY_OFF,
            error=f"{type(exc).__name__}: {exc}",
        )

    if not bool(cfg.get("enabled", False)):
        return query, None
    outcome = await rewrite_query(query, settings=cfg, complete_fn=complete_fn)
    return outcome.rewritten, outcome


__all__ = [
    "KNOWN_STRATEGIES",
    "STRATEGY_MULTI_QUERY",
    "STRATEGY_OFF",
    "STRATEGY_STANDALONE",
    "RewriteOutcome",
    "maybe_rewrite",
    "parse_multi_queries",
    "rewrite_query",
]
