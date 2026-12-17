"""Single-slot local LLM concurrency gate (WP-11).

Consumer GPUs running Ollama, LM Studio, or llama.cpp typically serve one active
decoding slot at a time (``OLLAMA_NUM_PARALLEL=1``). When post-turn background
tasks (title generation, tutor guard, memory summaries, optional flashcard
drafting) fire concurrently with or ahead of foreground chat streaming, they
starve the user's interactive stream and inflate TTFT.

This module provides lightweight per-event-loop async context managers:
- :func:`local_foreground_scope`: marks an interactive foreground turn as active.
- :func:`local_background_slot`: waits for any foreground turn to finish and
  serializes local background LLM jobs to one slot at a time.
Cloud providers bypass the gate completely (zero overhead).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from concurrent.futures import Future
from contextlib import asynccontextmanager
import os
import threading
from typing import Any
from weakref import WeakKeyDictionary

from .utils import is_local_llm_server

LOCAL_CONCURRENCY_BINDINGS: frozenset[str] = frozenset(
    {"ollama", "lm_studio", "llama_cpp", "vllm", "lemonade", "ovms"}
)
DEFAULT_OLLAMA_NUM_CTX = 16384
MIN_OLLAMA_NUM_CTX = 2048
MAX_SAFE_OLLAMA_NUM_CTX = 32768
MAX_EXPLICIT_OLLAMA_NUM_CTX = 131072


def is_ollama_target(binding: str | None = None, base_url: str | None = None) -> bool:
    """Return True when the target endpoint is an Ollama server."""
    if (binding or "").strip().lower() == "ollama":
        return True
    url = (base_url or "").strip().lower()
    return ":11434" in url or "ollama" in url


def resolve_ollama_num_ctx(context_window: int | None = None) -> int:
    """Compute a safe ``options.num_ctx`` value for Ollama OpenAI-compat calls.

    Ollama defaults to a tiny 2048/4096 context window unless ``options.num_ctx``
    is explicitly passed, silently truncating textbook RAG chunks and system
    prompts.  We default to 16384 (or the configured model ``context_window``,
    safely clamped to 32768 so consumer GPUs don't OOM on 128k metadata).
    Users can override via ``DEEPTUTOR_OLLAMA_NUM_CTX``.
    """
    raw_env = (os.getenv("DEEPTUTOR_OLLAMA_NUM_CTX") or "").strip()
    if raw_env:
        try:
            parsed = int(raw_env)
            if parsed >= MIN_OLLAMA_NUM_CTX:
                return min(parsed, MAX_EXPLICIT_OLLAMA_NUM_CTX)
        except ValueError:
            pass
    if isinstance(context_window, int) and context_window >= MIN_OLLAMA_NUM_CTX:
        return min(context_window, MAX_SAFE_OLLAMA_NUM_CTX)
    return DEFAULT_OLLAMA_NUM_CTX


def merge_ollama_num_ctx_extra_body(
    extra_body: dict[str, Any] | None,
    *,
    context_window: int | None = None,
) -> dict[str, Any]:
    """Merge ``options.num_ctx`` into *extra_body* without clobbering caller keys."""
    merged: dict[str, Any] = dict(extra_body) if isinstance(extra_body, dict) else {}
    raw_options = merged.get("options")
    options: dict[str, Any] = dict(raw_options) if isinstance(raw_options, dict) else {}
    options.setdefault("num_ctx", resolve_ollama_num_ctx(context_window))
    merged["options"] = options
    return merged


def ollama_native_chat_url(base_url: str | None) -> str:
    """Convert an Ollama OpenAI-compat base URL (`.../v1`) to native `.../api/chat`."""
    raw = (base_url or "http://localhost:11434").strip().rstrip("/")
    for suffix in ("/v1/chat/completions", "/api/chat", "/v1"):
        if raw.lower().endswith(suffix):
            raw = raw[: -len(suffix)].rstrip("/")
            break
    return f"{raw}/api/chat"


def build_ollama_native_chat_payload(
    request_kwargs: dict[str, Any],
    *,
    context_window: int | None = None,
    stream: bool = False,
) -> dict[str, Any]:
    """Translate OpenAI chat kwargs into Ollama native `/api/chat` JSON so `options.num_ctx` actually takes effect."""
    raw_messages = request_kwargs.get("messages") or []
    native_messages: list[dict[str, Any]] = []
    tool_names: dict[str, str] = {}
    for msg in raw_messages:
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "user")
        content = msg.get("content")
        images: list[str] = []
        if isinstance(content, list):
            text_parts: list[str] = []
            for part in content:
                if not isinstance(part, dict):
                    continue
                ptype = part.get("type")
                if ptype == "text":
                    text_parts.append(str(part.get("text") or ""))
                elif ptype == "image_url":
                    img_obj = part.get("image_url")
                    url = str(img_obj.get("url") if isinstance(img_obj, dict) else img_obj or "")
                    if ";base64," in url:
                        images.append(url.split(";base64,", 1)[1])
            text_content = "\n".join(p for p in text_parts if p)
        else:
            text_content = "" if content is None else str(content)
        out_msg: dict[str, Any] = {"role": role, "content": text_content}
        if role == "tool":
            tool_name = (
                msg.get("tool_name")
                or msg.get("name")
                or tool_names.get(str(msg.get("tool_call_id") or ""))
            )
            if tool_name:
                out_msg["tool_name"] = str(tool_name)
        if images:
            out_msg["images"] = images
        if msg.get("tool_calls"):
            converted_tcs: list[dict[str, Any]] = []
            for tc in msg["tool_calls"]:
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                raw_args = fn.get("arguments", {})
                if isinstance(raw_args, str):
                    try:
                        import json as _json

                        parsed_args = _json.loads(raw_args)
                        args_val = parsed_args if isinstance(parsed_args, dict) else {}
                    except Exception:
                        args_val = {}
                elif isinstance(raw_args, dict):
                    args_val = raw_args
                else:
                    args_val = {}
                if tc.get("id") and fn.get("name"):
                    tool_names[str(tc["id"])] = str(fn["name"])
                converted_tcs.append(
                    {"function": {"name": str(fn.get("name") or ""), "arguments": args_val}}
                )
            if converted_tcs:
                out_msg["tool_calls"] = converted_tcs
        native_messages.append(out_msg)

    extra_body = request_kwargs.get("extra_body") if isinstance(request_kwargs.get("extra_body"), dict) else {}
    raw_opts = extra_body.get("options") if isinstance(extra_body.get("options"), dict) else {}
    options: dict[str, Any] = dict(raw_opts)
    options.setdefault("num_ctx", resolve_ollama_num_ctx(context_window))
    if request_kwargs.get("temperature") is not None:
        options.setdefault("temperature", float(request_kwargs["temperature"]))
    max_tok = request_kwargs.get("max_tokens") or request_kwargs.get("max_completion_tokens")
    if isinstance(max_tok, int) and max_tok > 0:
        options.setdefault("num_predict", max_tok)

    payload: dict[str, Any] = {
        "model": str(request_kwargs.get("model") or ""),
        "messages": native_messages,
        "stream": bool(stream),
        "options": options,
    }
    if request_kwargs.get("tools"):
        payload["tools"] = request_kwargs["tools"]
    # B3: map explicit thinking toggle onto Ollama native top-level `"think": bool`
    think_flag: bool | None = None
    if isinstance(request_kwargs.get("think"), bool):
        think_flag = request_kwargs["think"]
    elif isinstance(extra_body.get("think"), bool):
        think_flag = extra_body["think"]
    elif isinstance(extra_body.get("enable_thinking"), bool):
        think_flag = extra_body["enable_thinking"]
    elif isinstance(extra_body.get("thinking"), dict):
        t_type = str(extra_body["thinking"].get("type") or "").strip().lower()
        if t_type in {"enabled", "disabled"}:
            think_flag = t_type == "enabled"
    elif isinstance(extra_body.get("thinking"), bool):
        think_flag = extra_body["thinking"]
    if think_flag is not None:
        payload["think"] = think_flag

    resp_fmt = request_kwargs.get("response_format")
    if isinstance(resp_fmt, dict):
        if resp_fmt.get("type") == "json_object":
            payload["format"] = "json"
        elif resp_fmt.get("type") == "json_schema" and isinstance(resp_fmt.get("json_schema"), dict):
            schema = resp_fmt["json_schema"].get("schema")
            if isinstance(schema, dict):
                payload["format"] = schema
    return payload


class _LoopLocalGate:
    """Per-event-loop foreground-priority single-slot gate for local LLMs."""

    def __init__(self) -> None:
        self.foreground_active = 0
        self.foreground_idle = asyncio.Event()
        self.foreground_idle.set()
        self.background_semaphore = asyncio.Semaphore(1)
        self.r1_semaphore = asyncio.Semaphore(1)


_LOOP_GATES: WeakKeyDictionary[asyncio.AbstractEventLoop, _LoopLocalGate] = WeakKeyDictionary()
_GATE_LOCK = threading.RLock()
_foreground_count = 0
_foreground_drain: Future[None] | None = None
_switches: set[Future] = set()


def _gate_for_current_loop() -> _LoopLocalGate:
    loop = asyncio.get_running_loop()
    with _GATE_LOCK:
        gate = _LOOP_GATES.get(loop)
        if gate is None:
            gate = _LoopLocalGate()
            _LOOP_GATES[loop] = gate
        return gate


def _reserve_engine_switch(completion: Future) -> Future[None] | None:
    """Atomically observe foreground idleness and prevent a new turn during eviction."""

    def finished(done: Future) -> None:
        with _GATE_LOCK:
            _switches.discard(done)

    with _GATE_LOCK:
        if _foreground_drain is not None:
            return _foreground_drain
        _switches.add(completion)
        completion.add_done_callback(finished)
        return None


async def _enter_foreground() -> None:
    global _foreground_count, _foreground_drain
    while True:
        with _GATE_LOCK:
            switching = next(iter(_switches), None)
            if switching is None:
                if _foreground_count == 0:
                    _foreground_drain = Future()
                _foreground_count += 1
                return
        await asyncio.shield(asyncio.wrap_future(switching))


def _leave_foreground() -> None:
    global _foreground_count, _foreground_drain
    with _GATE_LOCK:
        _foreground_count -= 1
        if _foreground_count:
            return
        drain, _foreground_drain = _foreground_drain, None
    if drain is not None:
        drain.set_result(None)


def is_local_llm_target(binding: str | None = None, base_url: str | None = None) -> bool:
    """Return True when the target provider is a local inference server."""
    normalized = (binding or "").strip().lower()
    if normalized in LOCAL_CONCURRENCY_BINDINGS:
        return True
    return is_local_llm_server(base_url)


def active_config_is_local() -> bool:
    """Best-effort check whether the active default LLM config points to a local server."""
    try:
        from .config import get_llm_config

        cfg = get_llm_config()
        return is_local_llm_target(
            binding=getattr(cfg, "provider_name", None) or getattr(cfg, "binding", None),
            base_url=getattr(cfg, "effective_url", None) or getattr(cfg, "base_url", None),
        )
    except Exception:  # noqa: BLE001
        return False


@asynccontextmanager
async def local_foreground_scope(
    *,
    binding: str | None = None,
    base_url: str | None = None,
    force_local: bool | None = None,
) -> AsyncIterator[None]:
    """Mark an interactive foreground turn on a local LLM so background jobs yield."""
    is_local = (
        force_local
        if force_local is not None
        else (
            is_local_llm_target(binding=binding, base_url=base_url)
            if (binding is not None or base_url is not None)
            else active_config_is_local()
        )
    )
    if not is_local:
        yield
        return

    gate = _gate_for_current_loop()
    await _enter_foreground()
    gate.foreground_active += 1
    gate.foreground_idle.clear()
    try:
        yield
    finally:
        gate.foreground_active = max(0, gate.foreground_active - 1)
        if gate.foreground_active == 0:
            gate.foreground_idle.set()
        _leave_foreground()


def resolve_local_num_ctx(explicit_num_ctx: int | None = None, *, default: int = 16384) -> int:
    """Resolve Ollama num_ctx, downshifting unpinned calls to 8192 under CRITICAL memory pressure."""
    try:
        from deeptutor.runtime.resource_guard import get_resource_guard

        return get_resource_guard().effective_ollama_num_ctx(explicit_num_ctx, default=default)
    except Exception:
        return int(explicit_num_ctx) if explicit_num_ctx and explicit_num_ctx > 0 else int(default)


@asynccontextmanager
async def local_background_slot(
    *,
    binding: str | None = None,
    base_url: str | None = None,
    force_local: bool | None = None,
    wait_timeout_s: float | None = None,
    skip_on_pressure: bool = False,
) -> AsyncIterator[None]:
    """Serialize background local LLM tasks behind foreground turns and ResourceGuard (ADR-A2 Trap #5)."""
    is_local = (
        force_local
        if force_local is not None
        else (
            is_local_llm_target(binding=binding, base_url=base_url)
            if (binding is not None or base_url is not None)
            else active_config_is_local()
        )
    )
    if not is_local:
        yield
        return

    from deeptutor.runtime.resource_guard import MemoryCriticalError, get_resource_guard

    guard = get_resource_guard()
    if guard.is_background_paused():
        if skip_on_pressure:
            raise MemoryCriticalError("Deferring non-critical background local LLM under memory pressure.")
        if not await guard.wait_background_slot(timeout=wait_timeout_s):
            raise TimeoutError("Timed out waiting for host memory pressure to clear.")

    gate = _gate_for_current_loop()
    if wait_timeout_s is not None:
        await asyncio.wait_for(gate.background_semaphore.acquire(), timeout=wait_timeout_s)
    else:
        await gate.background_semaphore.acquire()
    try:
        # ADR-A2 §0 Trap #5: never silently force-through after 30s while foreground Ollama is still running!
        while not gate.foreground_idle.is_set() or guard.is_background_paused():
            if guard.is_background_paused():
                if skip_on_pressure:
                    raise MemoryCriticalError("Deferring non-critical background local LLM under memory pressure.")
                if not await guard.wait_background_slot(timeout=wait_timeout_s):
                    raise TimeoutError("Timed out waiting for host memory pressure to clear.")
                continue
            if wait_timeout_s is not None:
                await asyncio.wait_for(gate.foreground_idle.wait(), timeout=wait_timeout_s)
            else:
                await gate.foreground_idle.wait()
        yield
    finally:
        gate.background_semaphore.release()


@asynccontextmanager
async def local_r1_slot(
    *,
    binding: str | None = None,
    base_url: str | None = None,
    force_local: bool | None = None,
) -> AsyncIterator[None]:
    """Serialize Patch #10 R1 retry calls on local endpoints without deadlocking foreground scope."""
    is_local = (
        force_local
        if force_local is not None
        else (
            is_local_llm_target(binding=binding, base_url=base_url)
            if (binding is not None or base_url is not None)
            else active_config_is_local()
        )
    )
    if not is_local:
        yield
        return

    gate = _gate_for_current_loop()
    async with gate.r1_semaphore:
        yield
