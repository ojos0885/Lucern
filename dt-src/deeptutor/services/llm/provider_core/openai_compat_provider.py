"""OpenAI-compatible provider for all non-Anthropic LLM APIs.

Uses the official ``openai.AsyncOpenAI`` SDK to talk to any OpenAI-compatible
endpoint (OpenAI, DeepSeek, Gemini, Moonshot, MiniMax, gateways, local, etc.).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import hashlib
import inspect
import re
import secrets
import string
import sys
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import json_repair
from loguru import logger
from openai import AsyncOpenAI

from deeptutor.services.keypool import KeyPool, parse_retry_after
from deeptutor.services.llm.capabilities import (
    disable_forced_tool_choice_at_runtime,
    disable_response_format_at_runtime,
    is_forced_tool_choice_disabled_at_runtime,
)
from deeptutor.services.llm.exceptions import LLMConfigError, LLMOperationPaused
from deeptutor.services.llm.local_concurrency import (
    build_ollama_native_chat_payload,
    is_ollama_target,
    merge_ollama_num_ctx_extra_body,
    ollama_native_chat_url,
)
from deeptutor.services.llm.openai_http_client import openai_sdk_client_kwargs
from deeptutor.services.llm.openai_model_policy import (
    apply_gpt6_request_policy,
    gpt6_family,
    openai_reasoning_effort,
    tools_require_responses,
)
from deeptutor.services.llm.prompt_cache import create_with_cache_fallback
from deeptutor.services.llm.provider_core.base import LLMProvider, LLMResponse, ToolCallRequest
from deeptutor.services.llm.provider_core.openai_responses import (
    ToolArgsDeltaHook,
    adapt_chat_kwargs_to_responses,
    consume_sdk_stream,
    convert_messages,
    convert_tool_choice,
    convert_tools,
    mark_stable_history_breakpoint,
    parse_response_output,
    supports_explicit_prompt_cache,
)
from deeptutor.services.llm.provider_core.openai_stream import managed_openai_stream
from deeptutor.services.llm.provider_core.response_recovery import guarded_responses
from deeptutor.services.llm.reasoning_params import (
    build_openai_compatible_reasoning_kwargs,
)
from deeptutor.services.llm.request_compat import (
    close_rejected_response,
    is_forced_tool_choice_unsupported,
    is_response_format_unsupported,
)
from deeptutor.services.llm.stream_progress import (
    DEFAULT_STREAM_IDLE_TIMEOUT_S,
    DEFAULT_STREAM_OPEN_TIMEOUT_S,
    StreamProgressBudget,
    extract_reasoning_effort,
    resolve_stream_timeouts,
)
from deeptutor.services.llm.usage_frame import usage_breakdown
from deeptutor.services.provider_registry import model_overrides_for, normalize_wire_api
from deeptutor.services.session.provider_response_state import (
    normalize_provider_response_state,
)

if TYPE_CHECKING:
    pass

_ALLOWED_MSG_KEYS = frozenset(
    {
        "role",
        "content",
        "tool_calls",
        "tool_call_id",
        "name",
        "reasoning_content",
        "extra_content",
        "_provider_response_state",
        "_responses_output_items",
    }
)
_ALNUM = string.ascii_letters + string.digits

_INTERNAL_RESPONSE_STATE_KEYS = frozenset({"_provider_response_state", "_responses_output_items"})

_RESPONSES_FAILURE_THRESHOLD = 2
_RESPONSES_PROBE_INTERVAL_S = 300.0
STREAM_OPEN_TIMEOUT_S = DEFAULT_STREAM_OPEN_TIMEOUT_S
STREAM_IDLE_TIMEOUT_S = DEFAULT_STREAM_IDLE_TIMEOUT_S
_INPUT_ITEM_STATUS_PARAM = re.compile(r"^input\[(0|[1-9][0-9]*)\]\.status$")
_MAX_INPUT_ITEM_INDEX_DIGITS = len(str(sys.maxsize))


def _short_tool_id() -> str:
    """9-char alphanumeric ID compatible with all providers (incl. Mistral)."""
    return "".join(secrets.choice(_ALNUM) for _ in range(9))


def _get(obj: Any, key: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_call_slot(buffers: dict[int, dict[str, Any]], tc_delta: Any) -> int:
    """Buffer slot for a streamed tool-call delta.

    Providers that omit ``index`` or reuse ``index=0`` across parallel calls
    (Gemini's and Mistral's compatible endpoints) are told apart by ``id``:
    a known ``id`` reuses its slot, a new ``id`` colliding on an occupied slot
    starts the next call, and an id-less delta continues the most recent call
    for that wire index (or the last addressed call when unindexed).
    """
    index = _get(tc_delta, "index")
    tc_id_raw = _get(tc_delta, "id")
    tc_id = str(tc_id_raw) if tc_id_raw else ""

    if tc_id and any(buf["id"] == tc_id for buf in buffers.values()):
        slot = next(key for key, buf in buffers.items() if buf["id"] == tc_id)
    elif index is not None:
        idx = int(index)
        matching = next(
            (key for key in reversed(list(buffers)) if buffers[key].get("_wire_index") == idx),
            idx if idx in buffers else None,
        )
        if matching is not None:
            existing_id = str(buffers[matching].get("id") or "")
            if tc_id and existing_id and existing_id != tc_id:
                slot = max(buffers) + 1
            else:
                slot = matching
        else:
            slot = idx
    elif not buffers:
        slot = 0
    else:
        last = next(reversed(buffers))
        slot = max(buffers) + 1 if tc_id and buffers[last]["id"] else last
    # Recency is independent of the wire index: an id-less fragment continues
    # the last addressed call, including a resumed earlier call. Final responses
    # use sorted slots so this bookkeeping does not reorder calls.
    if slot in buffers:
        buffers[slot] = buffers.pop(slot)
    return slot


def _accumulate_streamed_tool_call(
    buffers: dict[int, dict[str, Any]],
    tc_delta: Any,
) -> dict[str, str] | None:
    """Fold one live ``delta.tool_calls`` entry into *buffers*, return it.

    ``id`` and ``name`` arrive complete on whichever chunk carries them and
    are assigned; ``arguments`` arrives in fragments and is concatenated
    (appending a repeated ``id`` is issue #937). The id falls back to the
    stream index so a provider that streams arguments before an id still
    yields something a consumer can correlate previews by.
    """
    slot = _tool_call_slot(buffers, tc_delta)
    buffer = buffers.setdefault(slot, {"id": "", "name": "", "arguments": ""})
    raw_index = _get(tc_delta, "index")
    if raw_index is not None:
        buffer["_wire_index"] = int(raw_index)
    tc_id = _get(tc_delta, "id")
    if tc_id:
        buffer["id"] = str(tc_id)
    fn = _get(tc_delta, "function")
    if fn is not None:
        fn_name = _get(fn, "name")
        if fn_name:
            buffer["name"] = str(fn_name)
        fn_args = _get(fn, "arguments")
        if fn_args:
            buffer["arguments"] += str(fn_args)
    return {
        "id": buffer["id"] or f"call_{slot}",
        "name": buffer["name"],
        "arguments": buffer["arguments"],
    }


def _coerce_dict(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if isinstance(value, dict):
        return value if value else None
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        dumped = model_dump()
        if isinstance(dumped, dict) and dumped:
            return dumped
    return None


def _provider_state_output_items(message: dict[str, Any]) -> list[dict[str, Any]]:
    state = normalize_provider_response_state(message.get("_provider_response_state"))
    items = state.get("responses_output_items") if state is not None else None
    if not isinstance(items, list):
        legacy_state = normalize_provider_response_state(
            {"responses_output_items": message.get("_responses_output_items")}
        )
        items = legacy_state.get("responses_output_items") if legacy_state is not None else None
    if not isinstance(items, list):
        return []
    return [dict(item) for item in items if isinstance(item, dict)]


def _is_direct_openai_base(api_base: str | None) -> bool:
    if not api_base:
        return False
    base = api_base.lower()
    return "api.openai.com" in base


def _responses_circuit_key(
    model: str | None,
    default_model: str,
    reasoning_effort: str | None,
) -> str:
    model_name = (model or default_model or "").strip().lower()
    effort = (reasoning_effort or "").strip().lower() or "none"
    return f"{model_name}|{effort}"


_SEMANTIC_SILENCE_REPORT_S = 90.0


class _SemanticProgress:
    """Separates event arrival from meaningful output so guarded_responses can bound stalled streams."""

    def __init__(self) -> None:
        self._last_output = time.monotonic()
        self._last_event: str | None = None
        self._reported = False

    def note_output(self) -> None:
        self._last_output = time.monotonic()
        self._reported = False

    def note_event(self, event_type: str | None) -> None:
        self._last_event = event_type

    def report_if_silent(self, window_s: float) -> None:
        if self._reported:
            return
        silent_for = time.monotonic() - self._last_output
        if silent_for < window_s:
            return
        self._reported = True
        logger.warning(
            f"LLM stream has produced no content, reasoning or tool output for "
            f"{silent_for:.0f}s while events keep arriving (last: "
            f"{self._last_event or 'unknown'})."
        )


class OpenAICompatProvider(LLMProvider):
    """Unified provider for all OpenAI-compatible APIs.

    Receives a resolved ``ProviderSpec`` from the caller — no internal
    registry lookups needed.
    """

    def __init__(
        self,
        api_key: str | list[str] | None = None,
        api_base: str | None = None,
        default_model: str = "gpt-4o",
        extra_headers: dict[str, str] | None = None,
        spec: Any = None,
        provider_name: str | None = None,
        wire_api: str = "auto",
        configure_env: bool = True,
        llm_network: dict[str, str] | None = None,
        context_window: int | None = None,
    ):
        keys = api_key if isinstance(api_key, list) else [api_key]
        keys = [str(key).strip() for key in keys if str(key or "").strip()]
        primary_key = keys[0] if keys else None
        super().__init__(primary_key, api_base)
        self._key_pool = KeyPool(keys) if keys else None
        self.default_model = default_model
        self.extra_headers = extra_headers or {}
        self._spec = spec
        self._provider_name = provider_name
        self._wire_api = normalize_wire_api(wire_api)
        self._context_window = context_window

        effective_base = api_base or (spec.default_api_base if spec else None) or None
        self._effective_base = effective_base
        endpoint = (effective_base or "").rstrip("/")
        # api_key may be a list (key pool); only the resolved primary key
        # counts for the configured-key check.
        placeholder_key = primary_key in {None, "", "no-key", "sk-no-key-required"}
        if (
            provider_name == "openai"
            and (not endpoint or endpoint == "https://api.openai.com/v1")
            and placeholder_key
        ):
            raise LLMConfigError(
                "OpenAI API key is not configured. Set it in Settings > Providers, "
                "or select a local provider such as Ollama."
            )
        self._client = AsyncOpenAI(
            **openai_sdk_client_kwargs(
                api_key=primary_key or "no-key",
                base_url=effective_base,
                extra_headers=extra_headers,
                spec=spec,
                sdk_max_retries=0,
                llm_network=llm_network,
            )
        )
        try:
            self._prompt_cache_options_supported = (
                "prompt_cache_options"
                in inspect.signature(self._client.responses.create).parameters
            )
        except (AttributeError, TypeError, ValueError):
            # Test stubs and older SDK facades may expose no Responses client.
            self._prompt_cache_options_supported = False
        self._responses_failures: dict[str, int] = {}
        self._responses_tripped_at: dict[str, float] = {}
        self._responses_without_message_status_models: set[str] = set()
        self._responses_without_prompt_cache_models: set[str] = set()

    @staticmethod
    def _status_code(exc: Exception) -> int | None:
        return getattr(exc, "status_code", None) or getattr(
            getattr(exc, "response", None), "status_code", None
        )

    async def _create_with_key_rotation(self, create, kwargs: dict[str, Any]) -> Any:
        if not self._key_pool:
            return await create_with_cache_fallback(create, kwargs)
        api_key = self._key_pool.next()
        attempts = len(self._key_pool)
        for attempt in range(attempts):
            request = dict(kwargs)
            headers = dict(request.get("extra_headers") or {})
            headers["Authorization"] = f"Bearer {api_key}"
            request["extra_headers"] = headers
            try:
                return await create_with_cache_fallback(create, request)
            except Exception as exc:
                if self._status_code(exc) != 429:
                    raise
                resp_headers = getattr(getattr(exc, "response", None), "headers", None)
                if resp_headers is None:
                    resp_headers = getattr(exc, "headers", None)
                retry_after_s = parse_retry_after(resp_headers)
                if retry_after_s is None:
                    raw_retry = getattr(exc, "retry_after", None)
                    if raw_retry is not None:
                        try:
                            retry_after_s = float(raw_retry)
                        except (TypeError, ValueError):
                            retry_after_s = None
                self._key_pool.mark_429(api_key, retry_after_s=retry_after_s)
                if attempt == attempts - 1:
                    raise
                api_key = self._key_pool.next()
        raise RuntimeError("LLM key rotation exhausted")

    # ------------------------------------------------------------------
    # Prompt caching
    # ------------------------------------------------------------------

    @classmethod
    def _apply_cache_control(cls, messages, tools, *, stable_history_end=True):
        from deeptutor.services.llm.prompt_cache import marked_sections

        return marked_sections(messages, tools, stable=stable_history_end)

    @classmethod
    def supports_prompt_caching_for(cls, model: str | None) -> bool:
        """Whether *model* uses explicit ``cache_control`` breakpoints.

        Anthropic models reached through an OpenAI-compatible gateway cache
        only when the request carries breakpoints, and only those families
        understand the marker. Kept here so the agent loop and the provider
        agree on the same gate.
        """
        name = str(model or "").lower()
        return name.startswith(("anthropic/", "claude"))

    # ------------------------------------------------------------------
    # Message sanitization
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_tool_call_id(tool_call_id: Any) -> Any:
        if not isinstance(tool_call_id, str):
            return tool_call_id
        if len(tool_call_id) == 9 and tool_call_id.isalnum():
            return tool_call_id
        return hashlib.sha256(tool_call_id.encode()).hexdigest()[:9]

    def _sanitize_messages(
        self,
        messages: list[dict[str, Any]],
        *,
        responses_api: bool = False,
    ) -> list[dict[str, Any]]:
        prepared: list[dict[str, Any]] = []
        for message in messages:
            if not isinstance(message, dict):
                prepared.append(message)
                continue
            clean = {
                key: value
                for key, value in message.items()
                if key not in _INTERNAL_RESPONSE_STATE_KEYS
            }
            if responses_api:
                output_items = _provider_state_output_items(message)
                if output_items:
                    clean["_provider_response_state"] = {"responses_output_items": output_items}
            else:
                # Replay the round's own reasoning on the assistant turn that
                # produced it. A thinking model's provider rejects a history
                # that lost it ("the reasoning_content in the thinking mode
                # must be passed back to the API"), and only a provider that
                # SENT ``reasoning_content``/``reasoning`` can have put it in
                # this state — so replaying it is symmetric, never additive.
                #
                # This used to be gated on ``"deepseek" in model``, which is
                # not how a model announces the dialect: Volcengine Ark takes
                # an endpoint id (``ep-…``) as the model name, and Doubao /
                # GLM / Qwen / Kimi thinking models speak the same field under
                # their own names. Every one of them lost its reasoning the
                # moment a turn replayed history, while the *same* round
                # inside one turn kept it (the loop sets the field directly).
                state = normalize_provider_response_state(message.get("_provider_response_state"))
                reasoning_content = state.get("reasoning_content") if state is not None else None
                if isinstance(reasoning_content, str) and reasoning_content:
                    clean.setdefault("reasoning_content", reasoning_content)
            prepared.append(clean)

        sanitized = LLMProvider._sanitize_request_messages(prepared, _ALLOWED_MSG_KEYS)
        if responses_api:
            # Responses function calls use the provider-issued ``call_id`` as
            # a protocol identity. The converter splits DeepTutor's compound
            # ``call_id|item_id`` form itself; hashing it here would make the
            # later function_call_output point at a different call than the
            # replayed native function_call item.
            return sanitized
        id_map: dict[str, str] = {}

        def map_id(value: Any) -> Any:
            if not isinstance(value, str):
                return value
            return id_map.setdefault(value, self._normalize_tool_call_id(value))

        for clean in sanitized:
            if isinstance(clean.get("tool_calls"), list):
                normalized = []
                for tc in clean["tool_calls"]:
                    if not isinstance(tc, dict):
                        normalized.append(tc)
                        continue
                    tc_clean = dict(tc)
                    tc_clean["id"] = map_id(tc_clean.get("id"))
                    normalized.append(tc_clean)
                clean["tool_calls"] = normalized
            if "tool_call_id" in clean and clean["tool_call_id"]:
                clean["tool_call_id"] = map_id(clean["tool_call_id"])
        return sanitized

    # ------------------------------------------------------------------
    # Build kwargs
    # ------------------------------------------------------------------

    @staticmethod
    def _supports_temperature(
        model_name: str,
        reasoning_effort: str | None = None,
    ) -> bool:
        if reasoning_effort and reasoning_effort.lower() != "none":
            return False
        name = model_name.lower()
        family = name.removeprefix("openai/")
        if family == "gpt-6" or family.startswith(("gpt-6-", "gpt-6.")):
            return False
        return not any(token in name for token in ("gpt-5", "o1", "o3", "o4"))

    def _build_kwargs(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        model: str | None,
        max_tokens: int,
        temperature: float,
        reasoning_effort: str | None,
        tool_choice: str | dict[str, Any] | None,
    ) -> dict[str, Any]:
        model_name = model or self.default_model
        spec = self._spec

        if spec and spec.strip_model_prefix:
            model_name = model_name.split("/")[-1]

        kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": self._sanitize_messages(self._sanitize_empty_content(messages)),
        }

        if self._supports_temperature(model_name, reasoning_effort):
            kwargs["temperature"] = temperature

        if spec and getattr(spec, "supports_max_completion_tokens", False):
            kwargs["max_completion_tokens"] = max(1, max_tokens)
        else:
            kwargs["max_tokens"] = max(1, max_tokens)

        for key, value in model_overrides_for(model_name, spec).items():
            # None means "drop this parameter" — e.g. Kimi models reject any
            # explicit temperature and must be sent none.
            if value is None:
                kwargs.pop(key, None)
            else:
                kwargs[key] = value

        kwargs.update(
            build_openai_compatible_reasoning_kwargs(
                spec=spec,
                binding=getattr(spec, "name", None),
                model=model_name,
                reasoning_effort=reasoning_effort,
            )
        )

        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = self._effective_tool_choice(tool_choice, model) or "auto"

        if is_ollama_target(
            binding=self._binding_name(),
            base_url=getattr(self, "_effective_base", None),
        ):
            kwargs["extra_body"] = merge_ollama_num_ctx_extra_body(
                kwargs.get("extra_body") if isinstance(kwargs.get("extra_body"), dict) else None,
                context_window=getattr(self, "_context_window", None),
            )

        from deeptutor.services.llm.prompt_cache import apply_prompt_cache_policy

        apply_prompt_cache_policy(kwargs, getattr(spec, "name", None))
        return kwargs

    def _should_use_ollama_native_api(self) -> bool:
        """Route live Ollama targets to native `/api/chat` so `options.num_ctx` actually applies.

        Ollama's OpenAI-compat `/v1/chat/completions` silently drops `options.num_ctx`.
        Bypassed when tests inject a mock client (not `AsyncOpenAI`) or when explicitly disabled
        via `DEEPTUTOR_OLLAMA_NATIVE_CHAT=0`.
        """
        import os as _os

        if _os.getenv("DEEPTUTOR_OLLAMA_NATIVE_CHAT", "1").strip().lower() in {
            "0",
            "false",
            "no",
            "off",
        }:
            return False
        if not is_ollama_target(
            binding=self._binding_name(),
            base_url=getattr(self, "_effective_base", None),
        ):
            return False
        if not isinstance(AsyncOpenAI, type) or not isinstance(
            getattr(self, "_client", None), AsyncOpenAI
        ):
            return False
        # Only engage native `/api/chat` when the real SDK HTTP client is untouched (not monkeypatched).
        create_fn = getattr(getattr(getattr(self._client, "chat", None), "completions", None), "create", None)
        return inspect.ismethod(create_fn)

    async def _call_ollama_native(
        self,
        request_kwargs: dict[str, Any],
        *,
        stream: bool,
        on_content_delta: Callable[[str], Awaitable[None]] | None = None,
        on_reasoning_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse | None:
        """Execute Ollama native `/api/chat` so `options.num_ctx` & thinking stream natively.

        Returns `None` on HTTP 404/405 so proxies exposing only `/v1/chat/completions` fall back cleanly.
        """
        import json as _json

        import httpx

        url = ollama_native_chat_url(getattr(self, "_effective_base", None))
        payload = build_ollama_native_chat_payload(
            request_kwargs,
            context_window=getattr(self, "_context_window", None),
            stream=stream,
        )
        headers: dict[str, str] = {"Content-Type": "application/json"}
        api_key = getattr(self, "_api_key", None)
        if api_key and str(api_key).strip().lower() not in {"ollama", "dummy", "none", ""}:
            headers["Authorization"] = f"Bearer {api_key}"

        content_parts: list[str] = []
        thinking_parts: list[str] = []
        raw_tool_calls: list[dict[str, Any]] = []
        prompt_tokens = 0
        completion_tokens = 0
        finish_reason = "interrupted" if stream else "stop"

        def _handle_ollama_400(err_body: str) -> bool:
            err_l = (err_body or "").lower()
            if "think" in payload and "think" in err_l:
                payload.pop("think", None)
                return True
            if "format" in payload and any(tok in err_l for tok in ("format", "schema", "json")):
                binding_name = self._binding_name()
                model_name = str(payload.get("model") or "")
                base = getattr(self, "_effective_base", None)
                if isinstance(payload["format"], dict):
                    disable_response_format_at_runtime(
                        binding_name, model_name, mode="json_schema", base_url=base
                    )
                    payload["format"] = "json"
                    return True
                disable_response_format_at_runtime(
                    binding_name, model_name, mode="json_object", base_url=base
                )
                payload.pop("format", None)
                return True
            return False

        timeout = httpx.Timeout(STREAM_IDLE_TIMEOUT_S, connect=STREAM_OPEN_TIMEOUT_S)
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as http:
            if not stream:
                for _attempt in range(3):
                    resp = await http.post(url, json=payload, headers=headers)
                    if resp.status_code in {404, 405}:
                        return None
                    if resp.status_code == 400 and _handle_ollama_400(resp.text):
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    msg = data.get("message") if isinstance(data.get("message"), dict) else {}
                    content_parts.append(str(msg.get("content") or ""))
                    if msg.get("thinking"):
                        thinking_parts.append(str(msg.get("thinking")))
                    if isinstance(msg.get("tool_calls"), list):
                        raw_tool_calls.extend(msg["tool_calls"])
                    prompt_tokens = int(data.get("prompt_eval_count") or 0)
                    completion_tokens = int(data.get("eval_count") or 0)
                    finish_reason = str(data.get("done_reason") or "stop")
                    break
            else:
                for _attempt in range(3):
                    retried = False
                    async with http.stream("POST", url, json=payload, headers=headers) as resp:
                        if resp.status_code in {404, 405}:
                            return None
                        if resp.status_code == 400:
                            err_bytes = await resp.aread()
                            err_text = err_bytes.decode("utf-8", errors="replace")
                            if _handle_ollama_400(err_text):
                                retried = True
                                continue
                        resp.raise_for_status()
                        async for raw_line in resp.aiter_lines():
                            line = (raw_line or "").strip()
                            if not line:
                                continue
                            try:
                                chunk = _json.loads(line)
                            except ValueError:
                                continue
                            if not isinstance(chunk, dict):
                                continue
                            if chunk.get("error"):
                                finish_reason = "error"
                                break
                            msg = chunk.get("message") if isinstance(chunk.get("message"), dict) else {}
                            delta_c = str(msg.get("content") or "")
                            if delta_c:
                                content_parts.append(delta_c)
                                if on_content_delta is not None:
                                    await on_content_delta(delta_c)
                            delta_t = str(msg.get("thinking") or "")
                            if delta_t:
                                thinking_parts.append(delta_t)
                                if on_reasoning_delta is not None:
                                    await on_reasoning_delta(delta_t)
                            if isinstance(msg.get("tool_calls"), list):
                                raw_tool_calls.extend(msg["tool_calls"])
                            if chunk.get("done"):
                                prompt_tokens = int(chunk.get("prompt_eval_count") or prompt_tokens)
                                completion_tokens = int(chunk.get("eval_count") or completion_tokens)
                                finish_reason = str(chunk.get("done_reason") or "stop")
                    if not retried:
                        break

        parsed_tcs: list[ToolCallRequest] = []
        for idx, tc in enumerate(raw_tool_calls if finish_reason in {"stop", "tool_calls"} else []):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
            name = str(fn.get("name") or "").strip()
            if not name:
                continue
            raw_args = fn.get("arguments")
            if isinstance(raw_args, dict):
                args_dict = raw_args
            elif isinstance(raw_args, str):
                try:
                    loaded = json_repair.loads(raw_args)
                    args_dict = loaded if isinstance(loaded, dict) else {}
                except Exception:
                    args_dict = {}
            else:
                args_dict = {}
            parsed_tcs.append(
                ToolCallRequest(
                    id=str(tc.get("id") or f"ollama_tc_{idx}"),
                    name=name,
                    arguments=args_dict,
                )
            )
        if parsed_tcs and finish_reason == "stop":
            finish_reason = "tool_calls"

        usage = usage_breakdown(
            {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            }
        )
        return LLMResponse(
            content="".join(content_parts),
            tool_calls=parsed_tcs,
            finish_reason=finish_reason,
            usage=usage,
            reasoning_content="".join(thinking_parts) or None,
        )

    def _gpt6_policy_applies(self, model: str | None) -> bool:
        binding = getattr(self, "_provider_name", None) or getattr(getattr(self, "_spec", None), "name", None) or "openai"
        return binding in {"openai", "custom", "github_copilot"} and bool(gpt6_family(model or self.default_model))

    def _requires_responses_tools(self, model: str | None, effort: str | None, tools: list[dict[str, Any]] | None) -> bool:
        return bool(tools and self._gpt6_policy_applies(model) and tools_require_responses(model or self.default_model, effort))

    def _should_use_responses_api(
        self,
        model: str | None,
        reasoning_effort: str | None,
        tools: list[dict[str, Any]] | None = None,
    ) -> bool:
        if self._wire_api == "responses":
            return True
        if self._wire_api == "chat_completions":
            if self._requires_responses_tools(model, reasoning_effort, tools):
                raise LLMConfigError("This model requires the Responses API for tools at this reasoning level. Select Auto or Responses in Settings > Language models > API format. 推理工具调用需要 Responses 接口，请在设置→语言模型中将接口格式设为自动或 Responses。")
            return False

        if self._gpt6_policy_applies(model):
            # Falling back to Chat cannot repair an endpoint that requires
            # Responses; it only adds another failed request and loses state.
            return True

        spec = self._spec
        if self._uses_native_web_search(model, tools):
            return self._responses_circuit_allows(model, reasoning_effort)
        if spec and spec.name not in {"openai", "github_copilot"}:
            return False
        if spec is None or spec.name != "github_copilot":
            if not _is_direct_openai_base(self._effective_base):
                return False

        model_name = (model or self.default_model).lower()
        wants_reasoning = bool(reasoning_effort and reasoning_effort.lower() != "none")
        wants_responses = wants_reasoning or any(
            token in model_name for token in ("gpt-5", "o1", "o3", "o4")
        )
        if not wants_responses:
            return False

        return self._responses_circuit_allows(model, reasoning_effort)

    def _responses_circuit_allows(
        self,
        model: str | None,
        reasoning_effort: str | None,
    ) -> bool:
        circuit_key = _responses_circuit_key(model, self.default_model, reasoning_effort)
        failures = self._responses_failures.get(circuit_key, 0)
        if failures >= _RESPONSES_FAILURE_THRESHOLD:
            tripped_at = self._responses_tripped_at.get(circuit_key, 0.0)
            if (time.monotonic() - tripped_at) < _RESPONSES_PROBE_INTERVAL_S:
                return False
        return True

    def _uses_native_web_search(
        self,
        model: str | None,
        tools: list[dict[str, Any]] | None,
    ) -> bool:
        patterns = {
            str(name).strip().lower()
            for name in getattr(self._spec, "native_web_search_models", ())
            if str(name).strip()
        }
        model_name = (model or self.default_model or "").strip().lower().split("/")[-1]
        if model_name not in patterns:
            return False
        return any(
            ((tool.get("function") or {}).get("name") == "web_search")
            for tool in tools or []
            if isinstance(tool, dict) and tool.get("type") == "function"
        )

    def _record_responses_failure(self, model: str | None, reasoning_effort: str | None) -> None:
        circuit_key = _responses_circuit_key(model, self.default_model, reasoning_effort)
        failures = self._responses_failures.get(circuit_key, 0) + 1
        self._responses_failures[circuit_key] = failures
        if failures >= _RESPONSES_FAILURE_THRESHOLD:
            self._responses_tripped_at[circuit_key] = time.monotonic()

    def _record_responses_success(self, model: str | None, reasoning_effort: str | None) -> None:
        circuit_key = _responses_circuit_key(model, self.default_model, reasoning_effort)
        self._responses_failures.pop(circuit_key, None)
        self._responses_tripped_at.pop(circuit_key, None)

    @staticmethod
    def _input_item_status_index(fields: Any) -> int | None:
        parameter = _get(fields, "param")
        match = (
            _INPUT_ITEM_STATUS_PARAM.fullmatch(parameter)
            if _get(fields, "code") == "unknown_parameter" and isinstance(parameter, str)
            else None
        )
        if match is None:
            return None
        index_text = match.group(1)
        if len(index_text) > _MAX_INPUT_ITEM_INDEX_DIGITS:
            return None
        try:
            item_index = int(index_text)
        except ValueError:
            return None
        return item_index if item_index <= sys.maxsize else None

    @classmethod
    def _rejected_input_item_status_index(cls, exc: Exception) -> int | None:
        if cls._status_code(exc) not in {400, 422}:
            return None
        for body in (getattr(exc, "body", None), getattr(exc, "doc", None)):
            if not isinstance(body, dict):
                continue
            error = body.get("error")
            fields: dict[str, Any] = error if isinstance(error, dict) else body
            if (item_index := cls._input_item_status_index(fields)) is not None:
                return item_index
        return None

    @staticmethod
    def _responses_body_without_input_message_status(
        body: dict[str, Any], item_index: int | None = None
    ) -> dict[str, Any] | None:
        input_items = body.get("input")
        if not isinstance(input_items, list):
            return None

        if item_index is not None:
            if item_index >= len(input_items):
                return None
            rejected_item = input_items[item_index]
            if not isinstance(rejected_item, dict) or "status" not in rejected_item:
                return None

        sanitized_items: list[Any] = []
        has_status = False
        for item in input_items:
            if isinstance(item, dict) and "status" in item:
                sanitized_items.append(
                    {key: value for key, value in item.items() if key != "status"}
                )
                has_status = True
            else:
                sanitized_items.append(item)
        return {**body, "input": sanitized_items} if has_status else None

    @staticmethod
    def _responses_body_without_prompt_cache(body: dict[str, Any]) -> dict[str, Any]:
        """Strip explicit-cache fields for a provider that rejected them."""

        sanitized = {
            key: value
            for key, value in body.items()
            if key not in {"prompt_cache_options", "prompt_cache_key"}
        }
        input_items = body.get("input")
        if not isinstance(input_items, list):
            return sanitized
        cleaned_items: list[Any] = []
        for item in input_items:
            if not isinstance(item, dict):
                cleaned_items.append(item)
                continue
            content = item.get("content")
            if not isinstance(content, list):
                cleaned_items.append(item)
                continue
            cleaned_content = []
            for block in content:
                if isinstance(block, dict) and "prompt_cache_breakpoint" in block:
                    cleaned_content.append(
                        {
                            key: value
                            for key, value in block.items()
                            if key != "prompt_cache_breakpoint"
                        }
                    )
                else:
                    cleaned_content.append(block)
            cleaned_items.append({**item, "content": cleaned_content})
        return {**sanitized, "input": cleaned_items}

    @classmethod
    def _is_prompt_cache_rejection(cls, exc: Exception) -> bool:
        status_code = cls._status_code(exc)
        if status_code not in {400, 422}:
            return False
        response = getattr(exc, "response", None)
        body = (
            getattr(exc, "body", None)
            or getattr(exc, "doc", None)
            or (getattr(response, "text", None) if response is not None else None)
        )
        return "prompt_cache" in str(body).lower()

    async def _create_responses_with_status_retry(
        self,
        body: dict[str, Any],
        *,
        lookup_headers: dict[str, Any] | None = None,
    ) -> Any:
        send = self._client.responses.create
        create = send
        if lookup_headers is not None:

            async def create_with_binding(**request: Any) -> Any:
                response = await send(**request)
                for name, value in (request.get("extra_headers") or {}).items():
                    if name.lower() in {"authorization", "openai-organization", "openai-project"}:
                        lookup_headers[name] = value
                return response

            create = create_with_binding
        model_name = str(body.get("model") or self.default_model).strip().lower()
        request_body = body
        if model_name in self._responses_without_message_status_models:
            request_body = self._responses_body_without_input_message_status(body) or body
        try:
            return await self._create_with_key_rotation(create, request_body)
        except Exception as exc:
            if self._is_prompt_cache_rejection(exc):
                await close_rejected_response(exc)
                return await self._retry_without_prompt_cache(model_name, request_body, create)
            item_index = self._rejected_input_item_status_index(exc)
            if item_index is None:
                raise
            retry_body = self._responses_body_without_input_message_status(request_body, item_index)
            if retry_body is None:
                raise
            await close_rejected_response(exc)
            self._responses_without_message_status_models.add(model_name)
            try:
                return await self._create_with_key_rotation(create, retry_body)
            except Exception as retry_exc:
                if not self._is_prompt_cache_rejection(retry_exc):
                    raise
                await close_rejected_response(retry_exc)
                return await self._retry_without_prompt_cache(model_name, retry_body, create)

    async def _retry_without_prompt_cache(
        self, model_name: str, body: dict[str, Any], create: Callable[..., Awaitable[Any]]
    ) -> Any:
        """Retry once without explicit cache fields and remember the refusal."""

        self._responses_without_prompt_cache_models.add(model_name)
        fallback = self._responses_body_without_prompt_cache(body)
        return await self._create_with_key_rotation(create, fallback)

    @staticmethod
    def _should_fallback_from_responses_error(exc: Exception) -> bool:
        response = getattr(exc, "response", None)
        status_code = getattr(exc, "status_code", None)
        if status_code is None and response is not None:
            status_code = getattr(response, "status_code", None)
        if status_code not in {400, 404, 422}:
            return False

        body = (
            getattr(exc, "body", None)
            or getattr(exc, "doc", None)
            or getattr(response, "text", None)
        )
        body_text = str(body).lower() if body is not None else ""
        endpoint_unsupported = any(
            marker in body_text
            for marker in (
                "responses",
                "response api",
                "max_output_tokens",
                "instructions",
                "previous_response",
                "unknown parameter",
                "unrecognized request argument",
                "unsupported",
                "not supported",
            )
        )
        # DeepSeek V4 reports a very specific three-part error when a
        # Responses continuation cannot replay its prior reasoning item.  Keep
        # these markers conjunctive: each phrase on its own is common in
        # unrelated validation errors and must not trip the circuit breaker.
        reasoning_replay_rejected = (
            any(field in body_text for field in ("reasoning_text", "reasoning_content"))
            and "thinking mode" in body_text
            and "passed back" in body_text
        )
        return endpoint_unsupported or reasoning_replay_rejected

    @staticmethod
    def _is_response_format_error(exc: Exception) -> bool:
        return is_response_format_unsupported(exc)

    def _binding_name(self) -> str:
        spec = getattr(self, "_spec", None)
        return getattr(self, "_provider_name", None) or (spec.name if spec else "openai")

    def _effective_tool_choice(
        self,
        tool_choice: str | dict[str, Any] | None,
        model: str | None,
    ) -> str | dict[str, Any] | None:
        """Soften a forced tool for a provider already known to refuse one.

        Naming the tool is an optimisation, not the contract: ``"required"``
        still says a tool must be called, and the loop wraps the model's own
        question into a card if it answers in prose anyway. Only pairs
        recorded by a previous rejection are softened, so a provider that
        honours a forced tool keeps getting one.
        """
        if not self._names_a_tool(tool_choice):
            return tool_choice
        if is_forced_tool_choice_disabled_at_runtime(
            self._binding_name(), model or self.default_model
        ):
            return "required"
        return tool_choice

    @staticmethod
    def _names_a_tool(tool_choice: Any) -> bool:
        if not isinstance(tool_choice, dict):
            return False
        return bool(tool_choice.get("name") or (tool_choice.get("function") or {}).get("name"))

    def _note_forced_tool_choice_rejected(
        self,
        exc: Exception,
        tool_choice: str | dict[str, Any] | None,
        model: str | None,
    ) -> bool:
        """Record a refusal to force one tool; True when a retry is worth it."""
        if not self._names_a_tool(tool_choice):
            return False
        if not is_forced_tool_choice_unsupported(exc):
            return False
        target = model or self.default_model
        # loguru formats with ``{}``, not printf placeholders.
        logger.warning(
            "provider refused a forced tool_choice for model={}; retrying with "
            "tool_choice=required. error={}",
            target,
            str(exc)[:200],
        )
        disable_forced_tool_choice_at_runtime(self._binding_name(), target)
        return True

    def _supports_explicit_prompt_cache(self, model_name: str) -> bool:
        """Gate explicit breakpoints to native OpenAI GPT-5.6+.

        Other OpenAI-compatible endpoints often reject unknown fields, so the
        marker stays off unless the binding is the official endpoint (or a
        custom binding pointed at it).
        """
        if not supports_explicit_prompt_cache(model_name):
            return False
        if not getattr(self, "_prompt_cache_options_supported", False):
            return False
        if str(model_name or "").strip().lower() in self._responses_without_prompt_cache_models:
            return False
        spec_name = str(getattr(self._spec, "name", "") or "").lower()
        if spec_name == "openai":
            return True
        try:
            host = (urlsplit(self._effective_base or "").hostname or "").lower()
        except ValueError:
            return False
        return host == "api.openai.com"

    def _build_responses_body(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        model: str | None,
        max_tokens: int,
        temperature: float,
        reasoning_effort: str | None,
        tool_choice: str | dict[str, Any] | None,
    ) -> dict[str, Any]:
        model_name = model or self.default_model
        if self._spec and self._spec.strip_model_prefix:
            model_name = model_name.split("/")[-1]

        instructions, input_items = convert_messages(
            self._sanitize_messages(self._sanitize_empty_content(messages), responses_api=True)
        )
        body: dict[str, Any] = {
            "model": model_name,
            "instructions": instructions or None,
            "input": input_items,
            "max_output_tokens": max(1, max_tokens),
            "store": False,
            "stream": False,
        }
        from deeptutor.services.llm.prompt_cache import apply_prompt_cache_policy

        routing = {"model": model_name, "messages": messages, "tools": tools}
        apply_prompt_cache_policy(routing, getattr(self._spec, "name", None))
        if (
            routing.get("prompt_cache_key")
            and model_name.lower() not in self._responses_without_prompt_cache_models
        ):
            body["prompt_cache_key"] = routing["prompt_cache_key"]
        if self._supports_explicit_prompt_cache(model_name):
            if mark_stable_history_breakpoint(input_items):
                # Explicit-only mode: the breakpoint above is the reusable
                # prefix. Last-turn assistant text and tool output stay
                # uncached but small; the next turn matches everything before
                # the trailing runtime snapshot (#2297).
                body["prompt_cache_options"] = {"mode": "explicit", "ttl": "30m"}

        if self._supports_temperature(model_name, reasoning_effort):
            body["temperature"] = temperature
        for key, value in model_overrides_for(model_name, self._spec).items():
            if value is None:
                body.pop(key, None)
            else:
                body[key] = value
        reasoning_effort = openai_reasoning_effort(model_name, reasoning_effort) if self._gpt6_policy_applies(model) else reasoning_effort
        if reasoning_effort and (reasoning_effort.lower() != "none" or self._gpt6_policy_applies(model)):
            body["reasoning"] = {"effort": reasoning_effort}
            if reasoning_effort.lower() != "none":
                body["include"] = ["reasoning.encrypted_content"]
        if tools:
            body["tools"] = convert_tools(
                tools,
                native_web_search=self._uses_native_web_search(model, tools),
            )
            body["tool_choice"] = (
                convert_tool_choice(self._effective_tool_choice(tool_choice, model)) or "auto"
            )
        return body

    # ------------------------------------------------------------------
    # Response parsing
    # ------------------------------------------------------------------

    @staticmethod
    def _maybe_mapping(value: Any) -> dict[str, Any] | None:
        if isinstance(value, dict):
            return value
        model_dump = getattr(value, "model_dump", None)
        if callable(model_dump):
            dumped = model_dump()
            if isinstance(dumped, dict):
                return dumped
        return None

    @classmethod
    def _extract_text_content(cls, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            parts: list[str] = []
            for item in value:
                item_map = cls._maybe_mapping(item)
                if item_map:
                    text = item_map.get("text")
                    if isinstance(text, str):
                        parts.append(text)
                        continue
                text = getattr(item, "text", None)
                if isinstance(text, str):
                    parts.append(text)
                    continue
                if isinstance(item, str):
                    parts.append(item)
            return "".join(parts) or None
        return str(value)

    @classmethod
    def _extract_usage(cls, response: Any) -> dict[str, int]:
        response_map = cls._maybe_mapping(response)
        if response_map is not None:
            usage_obj = response_map.get("usage")
        else:
            usage_obj = getattr(response, "usage", None)
        return usage_breakdown(usage_obj)

    def _parse(self, response: Any) -> LLMResponse:
        if isinstance(response, str):
            return LLMResponse(content=response, finish_reason="stop")

        if not response.choices:
            return LLMResponse(content="Error: API returned empty choices.", finish_reason="error")

        choice = response.choices[0]
        msg = choice.message
        content = getattr(msg, "content", None)
        finish_reason = getattr(choice, "finish_reason", None)

        raw_tool_calls: list[Any] = []
        for ch in response.choices:
            m = ch.message
            if getattr(m, "tool_calls", None):
                raw_tool_calls.extend(m.tool_calls)
                ch_finish_reason = getattr(ch, "finish_reason", None)
                if ch_finish_reason in ("tool_calls", "stop"):
                    finish_reason = ch_finish_reason
            m_content = getattr(m, "content", None)
            if not content and m_content:
                content = m_content

        tool_calls = []
        for tc in raw_tool_calls:
            args = tc.function.arguments
            if isinstance(args, str):
                args = json_repair.loads(args)
            tool_calls.append(
                ToolCallRequest(
                    id=_short_tool_id(),
                    name=tc.function.name,
                    arguments=args if isinstance(args, dict) else {},
                    provider_specific_fields=getattr(tc, "provider_specific_fields", None) or None,
                    function_provider_specific_fields=(
                        getattr(tc.function, "provider_specific_fields", None) or None
                    ),
                )
            )

        reasoning_content = getattr(msg, "reasoning_content", None) or None
        if not reasoning_content and getattr(msg, "reasoning", None):
            reasoning_content = msg.reasoning

        # ``reasoning`` is a private trace on gateways such as OpenRouter.  It
        # must never be promoted to visible content when the provider omits a
        # final answer (the old fallback here leaked untagged scratchpads).
        if content and reasoning_content and content == reasoning_content:
            content = None

        usage = self._extract_usage(response)

        return LLMResponse(
            content=content,
            reported_model=getattr(response, "model", None),
            tool_calls=tool_calls,
            finish_reason=finish_reason or "stop",
            usage=usage,
            reasoning_content=reasoning_content,
        )

    @classmethod
    def _parse_chunks(cls, chunks: list[Any]) -> LLMResponse:
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tc_bufs: dict[int, dict[str, Any]] = {}
        finish_reason = "interrupted"
        usage: dict[str, int] = {}
        reported_model = None

        for chunk in chunks:
            reported_model = getattr(chunk, "model", None) or reported_model
            if isinstance(chunk, str):
                content_parts.append(chunk)
                continue

            if getattr(chunk, "error", None):
                finish_reason = "error"
                continue
            if not chunk.choices:
                usage = cls._extract_usage(chunk) or usage
                continue
            # Some providers (CodeBuddy) attach usage to the chunk carrying the
            # last delta rather than to a final choice-less one. Only a report
            # with real numbers replaces what we already have: a gateway that
            # echoes a zero-filled usage object on every delta would otherwise
            # wipe the counts on its way past.
            delta_usage = cls._extract_usage(chunk)
            if delta_usage and any(
                delta_usage.get(key)
                for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            ):
                usage = delta_usage
            choice = chunk.choices[0]
            ch_finish_reason = getattr(choice, "finish_reason", None)
            if ch_finish_reason and finish_reason != "error":
                finish_reason = str(ch_finish_reason).strip().lower() or "interrupted"
            if finish_reason in {"error", "failed"}:
                finish_reason = "error"
                continue
            delta = getattr(choice, "delta", None)
            if delta and getattr(delta, "content", None):
                content_parts.append(delta.content)
            if delta:
                reasoning = getattr(delta, "reasoning_content", None)
                if not reasoning:
                    reasoning = getattr(delta, "reasoning", None)
                if reasoning:
                    reasoning_parts.append(reasoning)
            for tc in (getattr(delta, "tool_calls", None) or []) if delta else []:
                _accumulate_streamed_tool_call(tc_bufs, tc)

        content = "".join(content_parts) or None
        reasoning_content = "".join(reasoning_parts) or None

        return LLMResponse(
            content=content,
            reported_model=reported_model,
            tool_calls=[
                ToolCallRequest(
                    id=b["id"] or _short_tool_id(),
                    name=b["name"],
                    arguments=json_repair.loads(b["arguments"]) if b["arguments"] else {},
                )
                for _, b in sorted(tc_bufs.items())
                if finish_reason in {"stop", "tool_calls"}
            ],
            finish_reason=finish_reason,
            usage=usage,
            reasoning_content=reasoning_content,
        )

    @staticmethod
    def _handle_error(e: Exception) -> LLMResponse:
        body = (
            getattr(e, "doc", None)
            or getattr(e, "body", None)
            or getattr(getattr(e, "response", None), "text", None)
        )
        body_text = body if isinstance(body, str) else str(body) if body is not None else ""
        msg = (
            f"Error: {body_text.strip()[:500]}" if body_text.strip() else f"Error calling LLM: {e}"
        )
        return LLMResponse(content=msg, finish_reason="error")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @staticmethod
    def _is_tool_format_error(e: Exception) -> bool:
        """Detect errors caused by strict tool-argument JSON validation.

        Some endpoints (e.g. DashScope Coding Plan) reject non-streaming
        tool calls with 400 when the model produces malformed arguments.
        Streaming avoids this because the SDK accumulates tokens into a
        well-formed response.
        """
        text = str(getattr(e, "body", None) or getattr(e, "message", None) or e).lower()
        return (
            any(kw in text for kw in ("function.arguments", "must be in json format"))
            # Regex marker — must be searched, not membership-tested, or the
            # ``.*`` is taken literally and the marker never matches.
            or re.search(r"invalid.*parameter.*function", text) is not None
        )

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        reasoning_effort: str | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        **extra_kwargs: Any,
    ) -> LLMResponse:
        rejection = None
        try:
            if self._should_use_responses_api(model, reasoning_effort, tools):
                try:
                    body = self._build_responses_body(
                        messages,
                        tools,
                        model,
                        max_tokens,
                        temperature,
                        reasoning_effort,
                        tool_choice,
                    )
                    body.update(adapt_chat_kwargs_to_responses(extra_kwargs))
                    if self._gpt6_policy_applies(model):
                        apply_gpt6_request_policy(body, model or self.default_model, responses=True)
                    try:
                        raw_response = await self._create_responses_with_status_retry(body)
                    except Exception as exc:
                        rejection = exc
                        raise
                    result = parse_response_output(raw_response)
                    self._record_responses_success(model, reasoning_effort)
                    return result
                except LLMOperationPaused:
                    raise
                except Exception as responses_error:
                    if rejection is not responses_error or is_forced_tool_choice_unsupported(responses_error):
                        raise
                    if self._spec and self._spec.name == "github_copilot":
                        raise
                    if self._wire_api == "responses" or self._requires_responses_tools(model, reasoning_effort, tools):
                        raise
                    if not self._should_fallback_from_responses_error(responses_error):
                        raise
                    await close_rejected_response(responses_error)
                    self._record_responses_failure(model, reasoning_effort)

            request_kwargs = self._build_kwargs(
                messages,
                tools,
                model,
                max_tokens,
                temperature,
                reasoning_effort,
                tool_choice,
            )
            request_kwargs.update({k: v for k, v in extra_kwargs.items() if v is not None})
            if is_ollama_target(
                binding=self._binding_name(),
                base_url=getattr(self, "_effective_base", None),
            ):
                request_kwargs["extra_body"] = merge_ollama_num_ctx_extra_body(
                    request_kwargs.get("extra_body")
                    if isinstance(request_kwargs.get("extra_body"), dict)
                    else None,
                    context_window=getattr(self, "_context_window", None),
                )
            if self._gpt6_policy_applies(model):
                apply_gpt6_request_policy(request_kwargs, model or self.default_model, responses=False)
            if self._should_use_ollama_native_api():
                native_resp = await self._call_ollama_native(request_kwargs, stream=False)
                if native_resp is not None:
                    return native_resp
            try:
                raw_response = await self._create_with_key_rotation(
                    self._client.chat.completions.create, request_kwargs
                )
            except Exception as exc:
                rejection = exc
                if request_kwargs.get(
                    "response_format"
                ) is not None and self._is_response_format_error(exc):
                    binding = self._provider_name or (self._spec.name if self._spec else "openai")
                    rf = request_kwargs.get("response_format")
                    rf_mode = str(rf.get("type") or "json_object") if isinstance(rf, dict) else "json_object"
                    disable_response_format_at_runtime(
                        binding,
                        request_kwargs.get("model"),
                        mode=rf_mode,
                        base_url=getattr(self, "_effective_base", None),
                    )
                    await close_rejected_response(exc)
                    retry_kwargs = dict(request_kwargs)
                    retry_kwargs.pop("response_format", None)
                    return self._parse(
                        await self._create_with_key_rotation(
                            self._client.chat.completions.create, retry_kwargs
                        )
                    )
                raise
            return self._parse(raw_response)
        except Exception as e:
            if rejection is e and self._note_forced_tool_choice_rejected(e, tool_choice, model):
                await close_rejected_response(e)
                # ``"required"`` cannot be refused for the same reason, so this
                # retries at most once.
                return await self.chat(
                    messages,
                    tools,
                    model,
                    max_tokens,
                    temperature,
                    reasoning_effort,
                    "required",
                    **extra_kwargs,
                )
            if rejection is e and tools and self._is_tool_format_error(e):
                await close_rejected_response(e)
                return await self.chat_stream(
                    messages,
                    tools,
                    model,
                    max_tokens,
                    temperature,
                    reasoning_effort,
                    tool_choice,
                    **extra_kwargs,
                )
            return self._handle_error(e)

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.7,
        reasoning_effort: str | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        on_content_delta: Callable[[str], Awaitable[None]] | None = None,
        on_reasoning_delta: Callable[[str], Awaitable[None]] | None = None,
        # Declared, never forwarded to the wire: ``extra_kwargs`` becomes
        # request body below, so a callback passed through it would be
        # serialised into the request.
        on_tool_args_delta: ToolArgsDeltaHook | None = None,
        **extra_kwargs: Any,
    ) -> LLMResponse:
        request_kwargs = self._build_kwargs(
            messages,
            tools,
            model,
            max_tokens,
            temperature,
            reasoning_effort,
            tool_choice,
        )
        request_kwargs.update({k: v for k, v in extra_kwargs.items() if v is not None})
        if is_ollama_target(
            binding=self._binding_name(),
            base_url=getattr(self, "_effective_base", None),
        ):
            request_kwargs["extra_body"] = merge_ollama_num_ctx_extra_body(
                request_kwargs.get("extra_body")
                if isinstance(request_kwargs.get("extra_body"), dict)
                else None,
                context_window=getattr(self, "_context_window", None),
            )
        if self._gpt6_policy_applies(model):
            apply_gpt6_request_policy(request_kwargs, model or self.default_model, responses=False)
        effective_effort = extract_reasoning_effort(request_kwargs, fallback=reasoning_effort)
        open_timeout_s, idle_timeout_s = resolve_stream_timeouts(
            STREAM_OPEN_TIMEOUT_S,
            STREAM_IDLE_TIMEOUT_S,
            reasoning_effort=effective_effort,
        )
        progress = StreamProgressBudget(open_timeout_s, idle_timeout_s)
        stream = None
        responses_stream = None
        stream_iter = None
        rejection = None
        try:
            if self._should_use_ollama_native_api():
                native_stream_resp = await self._call_ollama_native(
                    request_kwargs,
                    stream=True,
                    on_content_delta=on_content_delta,
                    on_reasoning_delta=on_reasoning_delta,
                )
                if native_stream_resp is not None:
                    return native_stream_resp
            if self._should_use_responses_api(model, reasoning_effort, tools):
                try:
                    body = self._build_responses_body(
                        messages,
                        tools,
                        model,
                        max_tokens,
                        temperature,
                        reasoning_effort,
                        tool_choice,
                    )
                    body.update(adapt_chat_kwargs_to_responses(extra_kwargs))
                    if self._gpt6_policy_applies(model):
                        apply_gpt6_request_policy(body, model or self.default_model, responses=True)
                    body["stream"] = True
                    from deeptutor.multi_user.paths import get_account_path_service
                    from deeptutor.services.workspace.context import current_workspace_id

                    def owner():
                        return (
                            str(get_account_path_service().get_user_root()),
                            current_workspace_id(),
                            id(self._client),
                            str(getattr(self._client, "base_url", self._effective_base)),
                            getattr(self._client, "api_key", None),
                        )

                    operation_owner = owner()
                    endpoint = str(
                        getattr(self._client, "base_url", self._effective_base) or ""
                    ).rstrip("/")
                    get_response = (
                        getattr(self._client.responses, "retrieve", None)
                        if body.get("store") is True and endpoint == "https://api.openai.com/v1"
                        else None
                    )
                    lookup_headers: dict[str, Any] = {}

                    async def retrieve(response_id: str):
                        if lookup_headers:
                            return await get_response(response_id, extra_headers=lookup_headers)
                        return await get_response(response_id)

                    try:
                        stream = await asyncio.wait_for(
                            self._create_responses_with_status_retry(
                                body, lookup_headers=lookup_headers if get_response else None
                            ),
                            timeout=progress.remaining(),
                        )
                    except Exception as exc:
                        rejection = exc
                        from deeptutor.services.llm.request_compat import (
                            is_transient_transport_error,
                        )

                        if is_transient_transport_error(exc):
                            raise LLMOperationPaused("the create outcome is unknown") from None
                        raise
                    from ..metrics import note_stream_open

                    note_stream_open()

                    reported_response_model = None
                    responses_stream = stream
                    async with managed_openai_stream(stream):
                        if owner() != operation_owner:
                            raise LLMOperationPaused(
                                "operation ownership or provider configuration changed"
                            )
                        sem_progress = _SemanticProgress()

                        async def _timed_stream():
                            nonlocal reported_response_model
                            from ..attribution import reported_model as extract_reported_model

                            async for event in guarded_responses(
                                stream,
                                progress=sem_progress,
                                retrieve=retrieve if get_response else None,
                                owner=owner,
                                idle_s=idle_timeout_s,
                            ):
                                progress.observe(event)
                                if progress.remaining() <= 0:
                                    raise TimeoutError
                                sem_progress.report_if_silent(_SEMANTIC_SILENCE_REPORT_S)
                                response_metadata = (
                                    event.get("response")
                                    if isinstance(event, dict)
                                    else getattr(event, "response", None)
                                )
                                reported_response_model = (
                                    extract_reported_model(response_metadata)
                                    or reported_response_model
                                )
                                yield event

                        native_output_items: list[dict[str, Any]] = []
                        native_citations: list[dict[str, Any]] = []
                        last_tool_args: dict[str, tuple[str, str]] = {}

                        async def _progress_content(text: str) -> None:
                            if text:
                                sem_progress.note_output()
                            if on_content_delta:
                                await on_content_delta(text)

                        async def _progress_reasoning(text: str) -> None:
                            if text:
                                sem_progress.note_output()
                            if on_reasoning_delta:
                                await on_reasoning_delta(text)

                        async def _progress_tool_args(
                            call_id: str, name: str, arguments: str
                        ) -> None:
                            if last_tool_args.get(call_id) != (name, arguments):
                                last_tool_args[call_id] = (name, arguments)
                                sem_progress.note_output()
                            if on_tool_args_delta:
                                await on_tool_args_delta(call_id, name, arguments)

                        def _collect_provider_event(
                            kind: str,
                            payload: dict[str, Any],
                        ) -> None:
                            if kind == "output_item":
                                if not any(
                                    item.get("id") and item.get("id") == payload.get("id")
                                    for item in native_output_items
                                ):
                                    if payload not in native_output_items:
                                        sem_progress.note_output()
                                        native_output_items.append(payload)
                            elif kind == "citation":
                                if payload not in native_citations:
                                    sem_progress.note_output()
                                    native_citations.append(payload)

                        (
                            content,
                            tool_calls,
                            finish_reason,
                            usage,
                            reasoning_content,
                        ) = await consume_sdk_stream(
                            _timed_stream(),
                            _progress_content,
                            on_reasoning_delta=_progress_reasoning,
                            on_provider_event=_collect_provider_event,
                            on_tool_args_delta=_progress_tool_args,
                        )
                    if not any(item.get("type") == "reasoning" for item in native_output_items):
                        native_output_items = [
                            item
                            for item in native_output_items
                            if item.get("type") in {"web_search_call", "web_search"}
                        ]
                    self._record_responses_success(model, reasoning_effort)
                    return LLMResponse(
                        content=content or None,
                        reported_model=reported_response_model,
                        tool_calls=tool_calls,
                        finish_reason=finish_reason,
                        usage=usage,
                        reasoning_content=reasoning_content,
                        provider_specific_fields=(
                            {
                                "native_output_items": native_output_items,
                                "citations": native_citations,
                            }
                            if native_output_items or native_citations
                            else {}
                        ),
                    )
                except LLMOperationPaused:
                    raise
                except Exception as responses_error:
                    if stream is not None or rejection is not responses_error or is_forced_tool_choice_unsupported(responses_error):
                        raise
                    if self._spec and self._spec.name == "github_copilot":
                        raise
                    if self._wire_api == "responses" or self._requires_responses_tools(model, reasoning_effort, tools):
                        raise
                    if not self._should_fallback_from_responses_error(responses_error):
                        raise
                    await close_rejected_response(responses_error)
                    self._record_responses_failure(model, reasoning_effort)

            request_kwargs["stream"] = True
            if self._spec is None or self._spec.supports_stream_options:
                request_kwargs["stream_options"] = {"include_usage": True}
            try:
                stream = await asyncio.wait_for(
                    self._create_with_key_rotation(
                        self._client.chat.completions.create, request_kwargs
                    ),
                    timeout=progress.remaining(),
                )
            except Exception as exc:
                rejection = exc
                if request_kwargs.get(
                    "response_format"
                ) is not None and self._is_response_format_error(exc):
                    binding = self._provider_name or (self._spec.name if self._spec else "openai")
                    rf = request_kwargs.get("response_format")
                    rf_mode = str(rf.get("type") or "json_object") if isinstance(rf, dict) else "json_object"
                    disable_response_format_at_runtime(
                        binding,
                        request_kwargs.get("model"),
                        mode=rf_mode,
                        base_url=getattr(self, "_effective_base", None),
                    )
                    await close_rejected_response(exc)
                    retry_kwargs = dict(request_kwargs)
                    retry_kwargs.pop("response_format", None)
                    stream = await asyncio.wait_for(
                        self._create_with_key_rotation(
                            self._client.chat.completions.create, retry_kwargs
                        ),
                        timeout=progress.remaining(),
                    )
                else:
                    raise

            from ..metrics import note_stream_open

            note_stream_open()
            chunks: list[Any] = []
            stream_iter = stream.__aiter__()
            # Mirrors the accumulation ``_parse_chunks`` does after the fact,
            # but live, so ``on_tool_args_delta`` can report a call while it is
            # still being written. The authoritative parse stays below.
            streaming_tool_args: dict[int, dict[str, str]] = {}
            while True:
                try:
                    chunk = await asyncio.wait_for(
                        stream_iter.__anext__(),
                        timeout=progress.remaining(),
                    )
                except StopAsyncIteration:
                    break
                chunks.append(chunk)
                progress.observe(chunk)
                if getattr(chunk, "error", None):
                    break
                if chunk.choices:
                    if getattr(chunk.choices[0], "finish_reason", None) in {"error", "failed"}:
                        break
                    delta = chunk.choices[0].delta
                    if on_reasoning_delta and delta is not None:
                        reasoning_text = getattr(delta, "reasoning_content", None) or getattr(
                            delta, "reasoning", None
                        )
                        if reasoning_text:
                            await on_reasoning_delta(reasoning_text)
                    if on_content_delta and delta is not None:
                        text = getattr(delta, "content", None)
                        if text:
                            await on_content_delta(text)
                    if on_tool_args_delta and delta is not None:
                        for tc in getattr(delta, "tool_calls", None) or []:
                            buffered = _accumulate_streamed_tool_call(streaming_tool_args, tc)
                            if buffered is not None and buffered["name"]:
                                await on_tool_args_delta(
                                    buffered["id"],
                                    buffered["name"],
                                    buffered["arguments"],
                                )
            response = self._parse_chunks(chunks)
            if response.finish_reason == "error":
                response.provider_specific_fields["stream_opened"] = True
            return response
        except LLMOperationPaused:
            raise
        except asyncio.TimeoutError:
            return LLMResponse(
                content=(
                    f"Error calling LLM: connection timed out before the response stream opened ({open_timeout_s:g}s)"
                    if stream is None else
                    "Error calling LLM: stream stalled while waiting for model output"
                ),
                provider_specific_fields={"stream_opened": stream is not None},
                finish_reason="error",
            )
        except Exception as e:
            if stream is None and rejection is e and self._note_forced_tool_choice_rejected(e, tool_choice, model):
                await close_rejected_response(e)
                return await self.chat_stream(
                    messages,
                    tools,
                    model,
                    max_tokens,
                    temperature,
                    reasoning_effort,
                    "required",
                    on_content_delta,
                    on_reasoning_delta,
                    on_tool_args_delta,
                    **extra_kwargs,
                )
            response = self._handle_error(e)
            if stream is not None:
                response.provider_specific_fields["stream_opened"] = True
            return response

        finally:
            # Release sockets even after cancellation or a partially delivered
            # response. A stalled stream must not hold pooled connections open.
            if stream is not responses_stream:
                from deeptutor.core.stream_cleanup import close_stream

                if stream_iter is not stream:
                    await close_stream(stream_iter)
                await close_stream(stream)

    def get_default_model(self) -> str:
        return self.default_model
