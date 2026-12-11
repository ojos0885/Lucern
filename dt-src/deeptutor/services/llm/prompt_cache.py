"""Shape cacheable provider requests without modifying the retained conversation."""

from __future__ import annotations

from contextlib import AsyncExitStack, asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import json
import re
from time import time

from .usage_estimation import estimate_prompt_tokens


@dataclass(frozen=True)
class CacheContext:
    session_id: str = ""
    core_tools: tuple[str, ...] = ()
    long_session: bool = False
    started_at: float = 0
    last_started_at: float = 0


_context = ContextVar("llm_prompt_cache", default=CacheContext())


@contextmanager
def cache_turn(context, core_tools=(), *, capability=None):
    started_at = time()
    previous_start = context.runtime.previous_user_turn_at
    capability = str(capability or context.active_capability or "")
    values = CacheContext(
        session_id=str(context.session_id or ""),
        core_tools=tuple(core_tools),
        long_session=capability in {"immersive_reading", "reading", "research", "deep_research"}
        or bool((context.metadata or {}).get("reading_material_id")),
        started_at=started_at,
        last_started_at=previous_start
        if type(previous_start) in (float, int) and 0 < previous_start < started_at
        else 0,
    )
    token = _context.set(values)
    try:
        yield
    finally:
        _context.reset(token)


def tool_name(schema):
    return str(schema.get("function", schema).get("name", ""))


def tool_anchor(tools):
    if not tools:
        return None
    core = _context.get().core_tools
    if core:
        for index in range(len(tools) - 1, -1, -1):
            if tool_name(tools[index]) in core:
                return index
    # Callers without a live loader can append more tools between requests.
    return 0


def stable_history_end(messages):
    """Last durable assistant turn before trailing user context or tool exchanges."""
    end = next(
        (i for i in range(len(messages) - 1, -1, -1) if messages[i].get("role") == "user"), 0
    )
    while end > 0 and messages[end - 1].get("role") == "user":
        end -= 1
    return next(
        (
            i
            for i in range(end - 1, -1, -1)
            if messages[i].get("role") != "system" and messages[i].get("content")
        ),
        None,
    )


def mark_message(message, marker):
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        content = [{"type": "text", "text": content}]
    if not isinstance(content, list):
        return message
    for index in range(len(content) - 1, -1, -1):
        block = content[index]
        if not isinstance(block, dict) or block.get("type") in {"thinking", "redacted_thinking"}:
            continue
        if block.get("type") == "text" and not str(block.get("text") or "").strip():
            continue
        blocks = list(content)
        blocks[index] = {**block, "cache_control": marker}
        return {**message, "content": blocks}
    return message


def marked_sections(messages, tools, *, stable=True, ttl=None, tool_marker=True):
    marker = {"type": "ephemeral", **({"ttl": ttl} if ttl else {})}
    messages = list(messages)
    indexes = [0] if messages and messages[0].get("role") == "system" else []
    history = stable_history_end(messages) if stable else None
    if history is not None:
        indexes.append(history)
    if messages:
        indexes.append(len(messages) - 1)
    for index in set(indexes):
        messages[index] = mark_message(messages[index], marker)
    anchor = tool_anchor(tools) if tool_marker else None
    if tools:
        # Sort mapping keys, without reordering the admitted tool sequence.
        tools = json.loads(json.dumps(tools, ensure_ascii=False, sort_keys=True))
        if anchor is not None:
            tools[anchor]["cache_control"] = marker
    return messages, tools


_QWEN_CACHE = re.compile(
    r"qwen(?:4-max|3(?:\.\d+)?-(?:max|plus|flash|vl-plus|coder-flash|coder-plus)|-plus|-flash)(?:-\d[\d-]*)?$"
)


def cache_ttl(messages, tools, enabled):
    state = _context.get()
    if not (
        enabled
        and state.long_session
        and state.last_started_at
        and state.started_at - state.last_started_at > 240
    ):
        return None
    history = stable_history_end(messages)
    stable = (
        messages[: history + 1]
        if history is not None
        else [m for m in messages[:1] if m.get("role") == "system"]
    )
    return "1h" if estimate_prompt_tokens([tools or [], *stable]) >= 8000 else None


def cache_key(messages, model, session_id=""):
    from deeptutor.multi_user.context import get_current_user_or_none

    user = get_current_user_or_none()
    scope = str(session_id or _context.get().session_id)
    system = next((m.get("content") for m in messages if m.get("role") == "system"), "")
    digest = hashlib.sha256(
        json.dumps(
            [getattr(user, "id", ""), scope, model, system], ensure_ascii=False, sort_keys=True
        ).encode()
    ).hexdigest()
    return f"lucern-{digest[:48]}"


def apply_prompt_cache_policy(kwargs, binding, *, native=False, session_id=""):
    """Apply transport-specific fields only on recognized provider/model protocols."""
    messages, tools = kwargs.get("messages") or [], kwargs.get("tools")
    model = str(kwargs.get("model") or "").lower()
    binding = str(binding or "").lower()
    openai = binding == "openai" and re.match(r"(?:openai/)?(?:gpt-|chatgpt-|o[134](?:-|$))", model)
    claude = native or binding == "openrouter" and model.startswith(("anthropic/", "claude"))
    qwen = binding == "dashscope" and _QWEN_CACHE.fullmatch(model)
    if not (openai or claude or qwen) or estimate_prompt_tokens([tools or [], *messages]) < 1024:
        return
    if openai:
        kwargs["prompt_cache_key"] = cache_key(messages, model, session_id)
        return
    ttl = cache_ttl(messages, tools, claude or model.startswith("qwen4-"))
    messages, tools = marked_sections(messages, tools, ttl=ttl, tool_marker=bool(claude))
    kwargs["messages"] = messages
    if tools:
        kwargs["tools"] = tools


def _without_markers(kwargs):
    def clear_block(block):
        if isinstance(block, dict) and "cache_control" in block:
            return {key: value for key, value in block.items() if key != "cache_control"}
        return block

    result = dict(kwargs)
    result.pop("prompt_cache_key", None)
    for key in ("tools", "system"):
        if isinstance(result.get(key), list):
            result[key] = [clear_block(block) for block in result[key]]
    if isinstance(result.get("messages"), list):
        result["messages"] = [
            {**m, "content": [clear_block(block) for block in m["content"]]}
            if isinstance(m.get("content"), list)
            else m
            for m in result["messages"]
        ]
    return result


async def create_with_cache_fallback(create, kwargs):
    """Retry once only when the server rejects our cache fields before streaming."""
    try:
        return await create(**kwargs)
    except Exception as exc:
        if (
            getattr(exc, "status_code", None)
            or getattr(getattr(exc, "response", None), "status_code", None)
        ) not in (400, 422):
            raise
        detail = str(
            getattr(exc, "body", None) or getattr(getattr(exc, "response", None), "text", "") or exc
        ).lower()
        if not any(key in detail for key in ("cache_control", "prompt_cache_key")):
            raise
        fallback = _without_markers(kwargs)
        if fallback == kwargs:
            raise
        return await create(**fallback)


@asynccontextmanager
async def stream_with_cache_fallback(create_stream, kwargs):
    async with AsyncExitStack() as stack:

        async def open_stream(**request):
            return await stack.enter_async_context(create_stream(**request))

        yield await create_with_cache_fallback(open_stream, kwargs)
