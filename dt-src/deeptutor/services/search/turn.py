"""Per-turn web search budget. The state never crosses a UnifiedContext."""

from __future__ import annotations

import asyncio
from contextvars import ContextVar
from copy import deepcopy
import json
import re

from deeptutor.core.tool_protocol import ToolResult

# Context propagates to asyncio.to_thread. Count actual provider invocations,
# including failed fallbacks, without putting callbacks in provider kwargs.
_ATTEMPTS: ContextVar[list[int] | None] = ContextVar("web_search_attempts", default=None)
_PLAIN = re.compile(r"[^\W_]+(?:\s+[^\W_]+)*")
_DOMAINS = {"include_domains", "exclude_domains", "sites", "domains"}


def record_provider_attempt() -> None:
    counter = _ATTEMPTS.get()
    if counter is not None:
        counter[0] += 1


def _search_key(args, language):
    query = args["query"].strip()
    # Keep digits and polarity. Exact phrases, operators, URLs and site restrictions are literal.
    text = query[:-1].rstrip() if query.endswith(("?", "？")) else query
    if _PLAIN.fullmatch(text):
        query = " ".join(text.split()).casefold()
    options = {}
    for name, value in args.items():
        if name.startswith("_") or name in {"query", "output_dir", "verbose", "event_sink"}:
            continue
        if name in _DOMAINS and isinstance(value, (tuple, list)) and all(isinstance(v, str) for v in value):
            value = sorted({v.strip().casefold() for v in value})
        options[name] = value
    options.setdefault("language", language)
    return query, json.dumps(options, sort_keys=True, ensure_ascii=False, default=str)


def _reusable(result):
    meta = result.metadata or {}
    return (
        result.success and bool((result.content or "").strip() or result.sources)
        and not any(meta.get(k) for k in ("error", "error_code", "error_type", "disabled"))
        and not result.pause_for_user and not result.terminate_turn
        and not ("search_results" in meta and not meta["search_results"] and not result.sources)
    )


async def execute_turn_search(context, args, execute):
    research = context.active_capability == "deep_research"
    if not research and context.active_capability not in (None, "", "chat"):
        return await execute()
    namespace = "research_web_search" if research else "web_search"
    state = context.extension(namespace)
    counts = state.setdefault("counts", dict(requested=0, deduplicated=0, executed=0, provider_attempts=0))
    counts["requested"] += 1
    if not isinstance(args.get("query"), str) or not args["query"].strip():
        # Validation belongs to the registered tool. Invalid requests must
        # neither consume a distinct slot nor be merged or cached.
        return await execute()

    key = _search_key(args, context.language)
    cache = state.setdefault("results", {})
    pending = state.setdefault("pending", {})
    admitted = state.setdefault("admitted", set())
    default = None if research else 3
    option = "deep_research_web_search_turn_budget" if research else "web_search_turn_budget"
    limit = (context.config_overrides or {}).get(option, default)
    if type(limit) is not int or limit < 0:
        limit = default

    # No await between admission and publication of the task. Duplicate callers
    # await the same work but get private results and their own trace/call IDs.
    reused = key in cache or key in pending
    if reused:
        counts["deduplicated"] += 1
        result = deepcopy(cache[key] if key in cache else await asyncio.shield(pending[key]))
    elif key not in admitted and limit is not None and len(admitted) >= limit:
        message = (
            "本轮联网搜索预算已用完。请根据已有证据作答，指出仍缺少的信息，不要继续搜索。"
            if str(context.language).lower().startswith("zh") else
            "Web search budget exhausted for this turn. Use the available evidence, state gaps and stop searching."
        )
        result = ToolResult(content=message, success=False, metadata={"search_budget_exhausted": True})
    else:
        admitted.add(key)
        counts["executed"] += 1
        attempts = [0]
        token = _ATTEMPTS.set(attempts)
        try:
            pending[key] = asyncio.create_task(execute())
            result = await pending[key]
            if _reusable(result):
                cache[key] = deepcopy(result)
        finally:
            pending.pop(key, None)
            _ATTEMPTS.reset(token)
            counts["provider_attempts"] += attempts[0]

    result.metadata = {**(result.metadata or {}), "search_reused": reused, "search_counts": counts.copy()}
    return result
