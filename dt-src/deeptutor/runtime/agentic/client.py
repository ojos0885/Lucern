"""OpenAI-compatible client factory and completion kwargs.

Lifted from chat's pipeline so any capability that wants a streaming LLM call
with tools can construct the same client + kwargs without re-implementing
provider gating, Azure detection, SSL bypass, or per-model token caps.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
import contextlib
from dataclasses import dataclass, replace
import inspect
import json
from types import SimpleNamespace
from typing import Any

from deeptutor.services.config import load_system_settings as load_system_settings
from deeptutor.services.keypool import KeyPool, primary_api_key
from deeptutor.services.llm import get_token_limit_kwargs, supports_tools
from deeptutor.services.llm.capabilities import (
    catalog_capability_override,
    is_local_tool_capable_model,
)
from deeptutor.services.llm.exceptions import (
    LLMProviderError,
    LLMProviderTransportError,
)
from deeptutor.services.llm.local_concurrency import (
    is_ollama_target,
    merge_ollama_num_ctx_extra_body,
)
from deeptutor.services.llm.openai_http_client import (
    openai_sdk_client_kwargs,
    sanitize_invalid_ssl_env,
)
from deeptutor.services.llm.openai_model_policy import gpt6_family
from deeptutor.services.llm.reasoning_params import (
    build_openai_compatible_reasoning_kwargs,
)
from deeptutor.services.llm.transport_pool import pooled_model_transport
from deeptutor.services.llm.types import (
    complete_tool_arguments,
    finish_allows_tools,
    finish_was_truncated,
)
from deeptutor.services.provider_registry import (
    api_format_for_provider,
    api_format_from_legacy,
    effective_backend,
    find_by_name,
    model_overrides_for,
    normalize_api_format,
    wire_api_for_provider,
    wire_api_from_api_format,
)

# Providers that don't reliably support OpenAI function-calling. The loop
# still runs without tool schemas — the model just produces prose.
_NATIVE_TOOL_BLOCKED_BINDINGS: frozenset[str] = frozenset(
    {"anthropic", "claude", "ollama", "lm_studio", "vllm", "llama_cpp"}
)

# Native provider adapters whose backends speak OpenAI-style function calling
# end to end (schema serialization + tool-call parsing). Backends validated
# here get tools attached regardless of the binding blocklist above.
# Invariant: must be a subset of _NATIVE_ADAPTER_BUILDERS — every tool-gated
# backend needs an adapter branch, or tool schemas would be attached to a plain
# AsyncOpenAI client pointed at a non-OpenAI wire format. github_copilot is
# adapter-routed but deliberately excluded from this set.
_NATIVE_TOOL_BACKENDS: frozenset[str] = frozenset({"anthropic"})


def agentic_client_pool_size() -> int:
    from deeptutor.services.llm.transport_pool import pool_size

    return pool_size()


async def close_agentic_client_pool() -> None:
    from deeptutor.services.llm.transport_pool import close_pool

    await close_pool()


@dataclass(frozen=True)
class LLMClientConfig:
    """Provider-neutral handle for constructing an OpenAI-compatible client."""

    binding: str
    model: str | None
    api_key: str | list[str] | None
    base_url: str | None
    api_version: str | None = None
    extra_headers: dict[str, str] | None = None
    llm_network: dict[str, str] | None = None
    reasoning_effort: str | None = None
    wire_api: str = "auto"
    api_format: str = "auto"
    linked_provider_id: str | None = None
    profile_id: str | None = None
    model_id: str | None = None
    service_name: str | None = None
    max_concurrency: int = 20
    requests_per_minute: int = 600
    context_window: int | None = None
    capabilities: dict[str, bool] | None = None
    fallback_configs: tuple["LLMClientConfig", ...] = ()

    @classmethod
    def from_config(cls, config, *, include_fallbacks: bool = True):
        from dataclasses import fields

        values = {
            item.name: getattr(config, item.name)
            for item in fields(cls)
            if hasattr(config, item.name)
        }
        values["base_url"] = getattr(config, "effective_url", None) or getattr(
            config, "base_url", None
        )
        if not include_fallbacks:
            values["fallback_configs"] = ()
        elif "fallback_configs" in values:
            raw_fallbacks = values["fallback_configs"] or ()
            values["fallback_configs"] = tuple(
                item if isinstance(item, cls) else cls.from_config(item, include_fallbacks=False)
                for item in raw_fallbacks
                if item is not None and str(getattr(item, "model", None) or "").strip()
            )
        return cls(**values)

    def __post_init__(self) -> None:
        from deeptutor.services.provider_registry import require_supported_binding

        require_supported_binding(self.binding)
        from deeptutor.services.model_network import normalize_model_network

        object.__setattr__(self, "llm_network", normalize_model_network(self.llm_network))
        if self.capabilities is not None:
            object.__setattr__(
                self,
                "capabilities",
                {str(k): bool(v) for k, v in self.capabilities.items() if isinstance(v, bool)},
            )
        raw_fallbacks = self.fallback_configs or ()
        normalized_fallbacks: list[LLMClientConfig] = []
        for item in raw_fallbacks:
            if isinstance(item, LLMClientConfig):
                if str(item.model or "").strip():
                    normalized_fallbacks.append(item)
            elif item is not None and str(getattr(item, "model", None) or "").strip():
                normalized_fallbacks.append(type(self).from_config(item, include_fallbacks=False))
        object.__setattr__(self, "fallback_configs", tuple(normalized_fallbacks))
        # Same rule as LLMConfig: an explicit ``api_format`` decides
        # ``wire_api``; a caller that only knows ``wire_api`` gets the format
        # derived from it. The two fields never disagree.
        spec = find_by_name(self.binding)
        if normalize_api_format(self.api_format) == "auto":
            object.__setattr__(self, "api_format", api_format_from_legacy(spec, self.wire_api))
            object.__setattr__(self, "wire_api", wire_api_for_provider(self.wire_api, spec))
        else:
            api_format = api_format_for_provider(self.api_format, spec)
            object.__setattr__(self, "api_format", api_format)
            object.__setattr__(
                self,
                "wire_api",
                wire_api_for_provider(wire_api_from_api_format(api_format), spec),
            )


def AsyncOpenAI(**kwargs: Any) -> Any:
    """Lazy SDK constructor; native turns need only the parameter helpers."""
    from openai import AsyncOpenAI as Client

    return Client(**kwargs)


def AsyncAzureOpenAI(**kwargs: Any) -> Any:
    from openai import AsyncAzureOpenAI as Client

    return Client(**kwargs)


def _build_openai_client(
    config: LLMClientConfig,
    *,
    disable_ssl_verify: bool,
    sdk_max_retries: int | None = 0,
) -> Any:
    with pooled_model_transport(config):
        return _construct_client(config, disable_ssl_verify, sdk_max_retries)


def _construct_client(config, disable_ssl_verify, sdk_max_retries):
    # A stale SSL_CERT_FILE (common with cloned conda envs) makes httpx's
    # create_ssl_context raise FileNotFoundError mid-__init__, aborting client
    # construction. Drop broken CA paths first so TLS uses its default CA config.
    sanitize_invalid_ssl_env()

    from deeptutor.services.model_network import validate_model_network_backend

    validate_model_network_backend(config.binding, config.api_format, config.llm_network)
    if isinstance(config.api_key, list):
        keys = [str(key).strip() for key in config.api_key if str(key or "").strip()]
        clients = {
            key: _build_openai_client(
                replace(config, api_key=key),
                disable_ssl_verify=disable_ssl_verify,
                sdk_max_retries=0,
            )
            for key in keys
        }
        return _KeyRotatingClient(KeyPool(keys), clients)
    spec = find_by_name(config.binding)
    backend = effective_backend(spec, config.api_format)
    wire_api = wire_api_for_provider(config.wire_api, spec)
    if gpt6_family(config.model) and (
        config.binding == "azure_openai" or (config.binding == "openai" and config.api_version)
    ):
        from deeptutor.services.llm.provider_core.azure_openai_provider import AzureOpenAIProvider

        return _ProviderOpenAIAdapter(
            AzureOpenAIProvider(
                api_key=config.api_key,
                api_base=config.base_url,
                default_model=config.model,
                extra_headers=config.extra_headers,
                api_version=config.api_version,
                llm_network=config.llm_network,
            )
        )
    if (
        gpt6_family(config.model)
        and backend == "openai_compat"
        and config.binding in {"openai", "custom"}
        and not config.api_version
    ):
        # The adapter chooses the valid endpoint for each tools/effort request;
        # forcing Chat still gets a clear preflight error when incompatible.
        return _build_direct_openai_adapter(config, spec)
    if spec and spec.name == "ollama":
        return _build_direct_openai_adapter(config, spec)
    if wire_api == "responses":
        from deeptutor.services.llm.provider_core import OpenAICompatProvider

        responses_provider = OpenAICompatProvider(
            api_key=config.api_key,
            api_base=config.base_url or (spec.default_api_base if spec else None),
            default_model=config.model or "gpt-4o-mini",
            extra_headers=config.extra_headers,
            llm_network=config.llm_network,
            spec=spec,
            provider_name=config.binding,
            wire_api="responses",
        )
        return _ProviderOpenAIAdapter(responses_provider)
    if spec and wire_api != "chat_completions":
        native_adapter = _build_native_provider_adapter(config, spec, backend)
        if native_adapter is not None:
            return native_adapter

    # Same constructor recipe as the services-layer provider, so headers, the
    # SDK retry budget and the TLS bypass cannot drift between the two paths.
    sdk_kwargs = openai_sdk_client_kwargs(
        api_key=config.api_key or "sk-no-key-required",
        base_url=config.base_url or None,
        extra_headers=config.extra_headers,
        llm_network=config.llm_network,
        spec=spec,
        disable_ssl_verify=disable_ssl_verify,
        sdk_max_retries=sdk_max_retries,
    )
    if config.binding == "azure_openai" or (config.binding == "openai" and config.api_version):
        sdk_kwargs.pop("base_url", None)
        return AsyncAzureOpenAI(
            azure_endpoint=config.base_url,
            api_version=config.api_version,
            **sdk_kwargs,
        )
    return AsyncOpenAI(**sdk_kwargs)


class _KeyRotatingCompletions:
    def __init__(self, key_pool: KeyPool, clients: dict[str, Any]) -> None:
        self._key_pool = key_pool
        self._clients = clients

    async def create(self, **kwargs: Any) -> Any:
        attempts = max(2, len(self._key_pool))
        for attempt in range(attempts):
            api_key = self._key_pool.next()
            try:
                return await self._clients[api_key].chat.completions.create(**kwargs)
            except Exception as exc:
                from deeptutor.services.llm.error_mapping import http_status, retry_after_seconds

                if (
                    http_status(exc) != 429
                    or getattr(exc, "retryable", None) is False
                    or getattr(exc, "stream_opened", False)
                    or getattr(exc, "partial_response", False)
                ):
                    raise
                self._key_pool.mark_429(api_key, retry_after_s=retry_after_seconds(exc))
                if attempt == attempts - 1:
                    raise
        raise RuntimeError("LLM key rotation exhausted")


class _KeyRotatingClient:
    def __init__(self, key_pool: KeyPool, clients: dict[str, Any]) -> None:
        self._clients = clients
        self.chat = SimpleNamespace(completions=_KeyRotatingCompletions(key_pool, clients))

    async def close(self) -> None:
        await asyncio.gather(*(_close_client(client) for client in self._clients.values()))


async def _close_client(client: Any) -> None:
    close = getattr(client, "aclose", None) or getattr(client, "close", None)
    if not callable(close):
        return
    result = close()
    if inspect.isawaitable(result):
        await result


def _chunk_has_output(chunk: Any) -> bool:
    choices = getattr(chunk, "choices", None) or ()
    for choice in choices:
        delta = getattr(choice, "delta", None)
        if delta is not None:
            if getattr(delta, "content", None):
                return True
            if getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None):
                return True
            if getattr(delta, "tool_calls", None) or getattr(delta, "function_call", None):
                return True
        fields = getattr(choice, "provider_specific_fields", None)
        if isinstance(fields, dict) and (
            fields.get("tool_args_preview")
            or fields.get("thinking_blocks")
            or fields.get("reasoning_content")
        ):
            return True
    return False


def _chunk_is_terminal(chunk: Any) -> bool:
    choices = getattr(chunk, "choices", None) or ()
    return any(bool(getattr(choice, "finish_reason", None)) for choice in choices)


def _extract_pre_output_chunk_error(chunk: Any) -> Exception | None:
    """Detect in-band SSE error frames emitted before any output token."""
    from deeptutor.services.llm.exceptions import (
        LLMAPIError,
        LLMRateLimitError,
    )

    err = getattr(chunk, "error", None)
    finish_reasons = [
        str(getattr(choice, "finish_reason", None) or "").strip().lower()
        for choice in (getattr(chunk, "choices", None) or ())
    ]
    has_error_finish = any(reason in {"error", "failed"} for reason in finish_reasons)
    if not err and not has_error_finish:
        return None

    status_code: int | None = None
    message = ""
    if isinstance(err, dict):
        raw_code = err.get("code") if err.get("code") is not None else err.get("status")
        if isinstance(raw_code, int) and 100 <= raw_code <= 599:
            status_code = raw_code
        elif isinstance(raw_code, str) and raw_code.strip().isdigit():
            parsed = int(raw_code.strip())
            if 100 <= parsed <= 599:
                status_code = parsed
        message = str(err.get("message") or err.get("error") or err)
    elif err is not None:
        raw_code = getattr(err, "status_code", None) or getattr(err, "code", None)
        if isinstance(raw_code, int) and 100 <= raw_code <= 599:
            status_code = raw_code
        message = str(getattr(err, "message", None) or err)
    else:
        message = "Provider stream terminated with error before first token."

    if status_code == 429:
        return LLMRateLimitError(message or "Rate limited in SSE error frame")
    if status_code is not None:
        return LLMAPIError(message or f"Provider SSE error {status_code}", status_code=status_code)
    return LLMProviderTransportError(message)


async def _close_routed_stream(
    iterator: Any,
    raw_stream: Any,
    on_close: Callable[[], Awaitable[None]] | None,
) -> None:
    from anyio import CancelScope

    from deeptutor.core.stream_cleanup import close_stream

    async def release(stream: Any) -> None:
        # An async generator may need to exit its own scope across yield.
        # Other closers can shield their bounded I/O from ASGI cancellation.
        if inspect.isasyncgen(stream):
            await close_stream(stream)
        else:
            with CancelScope(shield=True):
                await close_stream(stream)

    # A cancellation during one release must still unwind the outer owners.
    try:
        try:
            if iterator is not None and iterator is not raw_stream:
                await release(iterator)
        finally:
            await release(raw_stream)
    finally:
        if on_close is not None:
            with CancelScope(shield=True), contextlib.suppress(Exception):
                async with asyncio.timeout(5):
                    await on_close()


class _FailoverStream:
    """Stream wrapper holding pre-first-token primed chunks and forbidding mid-stream failover."""

    def __init__(
        self,
        primed: list[Any],
        iterator: Any,
        raw_stream: Any,
        *,
        emitted_output: bool,
        on_close: Callable[[], Awaitable[None]] | None = None,
        on_midstream_error: Callable[[Exception], None] | None = None,
    ) -> None:
        self._primed = deque(primed)
        self._iterator = iterator
        self._raw_stream = raw_stream
        self._emitted_output = emitted_output
        self._on_close = on_close
        self._on_midstream_error = on_midstream_error
        self._closed = False

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw_stream, name)

    def __aiter__(self) -> "_FailoverStream":
        return self

    async def __anext__(self) -> Any:
        if self._closed:
            raise StopAsyncIteration
        if self._primed:
            chunk = self._primed.popleft()
            if _chunk_has_output(chunk):
                self._emitted_output = True
            return chunk
        try:
            chunk = await self._iterator.__anext__()
        except (StopAsyncIteration, asyncio.CancelledError):
            await self.close()
            raise
        except Exception as exc:
            if self._emitted_output:
                if self._on_midstream_error is not None:
                    with contextlib.suppress(Exception):
                        self._on_midstream_error(exc)
                with contextlib.suppress(Exception):
                    setattr(exc, "partial_response", True)
                    setattr(exc, "retryable", False)
            await self.close()
            raise
        if self._closed:
            # A pending read may still deliver a buffered frame during close.
            raise StopAsyncIteration
        if _chunk_has_output(chunk):
            self._emitted_output = True
        return chunk

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._primed.clear()
        release, self._on_close = self._on_close, None
        await _close_routed_stream(self._iterator, self._raw_stream, release)

    async def aclose(self) -> None:
        await self.close()

    async def __aenter__(self) -> "_FailoverStream":
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.close()


async def _prime_failover_stream(
    raw_stream: Any,
    *,
    read_first: bool = True,
    on_close: Callable[[], Awaitable[None]] | None = None,
    on_midstream_error: Callable[[Exception], None] | None = None,
) -> _FailoverStream:
    """Own the response before acquiring its iterator. Only failover chains read ahead."""
    primed: list[Any] = []
    iterator = None
    emitted_output = False
    try:
        iterator = raw_stream.__aiter__()
        while read_first:
            try:
                chunk = await iterator.__anext__()
            except StopAsyncIteration:
                break
            if _chunk_has_output(chunk):
                primed.append(chunk)
                emitted_output = True
                break
            pre_error = _extract_pre_output_chunk_error(chunk)
            if pre_error is not None:
                raise pre_error
            primed.append(chunk)
            if _chunk_is_terminal(chunk):
                break
    except BaseException:
        with contextlib.suppress(Exception):
            await _close_routed_stream(iterator, raw_stream, on_close)
        raise
    return _FailoverStream(
        primed,
        iterator,
        raw_stream,
        emitted_output=emitted_output,
        on_close=on_close,
        on_midstream_error=on_midstream_error,
    )


def _filter_incompatible_response_format(
    request: dict[str, Any],
    *,
    binding: str,
    model: str,
    base_url: str | None,
    api_format: str = "auto",
    capabilities: dict[str, bool] | None = None,
) -> dict[str, Any]:
    rf = request.get("response_format")
    if rf is None:
        return request
    from deeptutor.services.llm.capabilities import (
        is_response_format_disabled_at_runtime,
        supports_response_format,
    )

    spec = find_by_name(binding)
    backend = effective_backend(spec, api_format)
    cap_binding = (
        "anthropic"
        if backend == "anthropic"
        else "azure_openai"
        if backend == "azure_openai"
        else (spec.name if spec is not None else binding or "openai")
    )
    rf_mode = str(rf.get("type") or "").strip().lower() if isinstance(rf, dict) else None
    explicit_json_cap = capabilities.get("json_output") if isinstance(capabilities, dict) else None
    runtime_disabled = is_response_format_disabled_at_runtime(
        cap_binding, model, mode=rf_mode or None, base_url=base_url
    )
    if (
        runtime_disabled
        or explicit_json_cap is False
        or (
            explicit_json_cap is not True
            and not supports_response_format(
                cap_binding, model, mode=rf_mode or None, base_url=base_url
            )
        )
    ):
        updated = dict(request)
        updated.pop("response_format", None)
        return updated
    return request


def build_openai_client(config: LLMClientConfig) -> Any:
    """Create the request's model view; its transport is shared with services calls."""
    from deeptutor.services.llm.metrics import instrument_client

    client = _build_openai_client(config, disable_ssl_verify=None)
    client = instrument_client(
        client, model=config.model or "", provider=config.binding, config=config
    )
    original = client.chat.completions.create

    async def create(**kwargs):
        from deeptutor.services.llm.config import preserve_failover_reasoning_effort
        from deeptutor.services.llm.factory import (
            _run_with_ordered_failover,
            get_failover_coordinator,
        )
        from deeptutor.services.onboarding.trial_quota import invoke_with_trial_quota

        if kwargs.get("model", config.model) != config.model or kwargs.get("extra_headers"):
            return await invoke_with_trial_quota(config, original, **kwargs)

        requested_effort = kwargs.get("reasoning_effort")
        is_stream = bool(kwargs.get("stream"))

        async def _call_candidate(
            candidate: Any,
            *,
            primary_for_failover: Any,
            is_failover: bool,
            apply_trial_quota: bool,
            prime_stream: bool,
        ) -> Any:
            def _make_midstream_error_recorder(active_cfg: Any) -> Callable[[Exception], None]:
                def _record_midstream(exc: Exception) -> None:
                    from deeptutor.services.llm.error_mapping import (
                        http_status,
                        retry_after_seconds,
                    )
                    from deeptutor.services.llm.exceptions import (
                        LLMRateLimitError,
                        LLMTimeoutError,
                    )
                    from deeptutor.services.llm.factory import is_failover_eligible_error

                    status = http_status(exc)
                    is_transient = (
                        is_failover_eligible_error(exc)
                        or isinstance(
                            exc,
                            (LLMRateLimitError, LLMTimeoutError, LLMProviderTransportError),
                        )
                        or (status is not None and (status in (408, 429) or 500 <= status < 600))
                    )
                    if is_transient:
                        get_failover_coordinator().record_failure(
                            active_cfg,
                            retry_after=retry_after_seconds(exc),
                            reason=f"midstream:{exc}",
                        )

                return _record_midstream

            if candidate is config and not is_failover:
                call_fn = (
                    (lambda: invoke_with_trial_quota(config, original, **kwargs))
                    if apply_trial_quota
                    else (lambda: original(**kwargs))
                )
                result = await call_fn()
                return (
                    await _prime_failover_stream(
                        result,
                        on_midstream_error=_make_midstream_error_recorder(config),
                    )
                    if prime_stream
                    else result
                )

            view = (
                candidate
                if isinstance(candidate, LLMClientConfig)
                else LLMClientConfig.from_config(candidate)
            )
            switched_model = is_failover or (
                view.model != config.model or view.binding != config.binding
            )
            if switched_model:
                view = preserve_failover_reasoning_effort(
                    requested_effort,
                    preserve_failover_reasoning_effort(
                        getattr(primary_for_failover, "reasoning_effort", None),
                        view,
                    ),
                )
            elif requested_effort is not None:
                view = preserve_failover_reasoning_effort(requested_effort, view)
            request = dict(kwargs)
            tokens = request.pop("max_tokens", None) or request.pop("max_completion_tokens", None)
            # A fallback can have a smaller window than the admitted route.
            # Never mutate the first request or silently drop its evidence.
            from deeptutor.services.session.context_builder import (
                _count_model_context_tokens,
                fit_request_output,
                request_window,
            )

            used = sum(_count_model_context_tokens(m) for m in request.get("messages") or [])
            if request.get("tools"):
                used += _count_model_context_tokens(request["tools"])
            tokens = fit_request_output(
                request_window(candidate, view.model or ""), used, tokens or 4096
            )
            request.pop("reasoning_effort", None)
            old_extra = build_provider_extra_kwargs(
                binding=config.binding,
                model=config.model,
                reasoning_effort=requested_effort or config.reasoning_effort,
                base_url=config.base_url,
                context_window=config.context_window,
            )
            if "extra_body" in request and isinstance(request["extra_body"], dict):
                old_body_keys = set((old_extra.get("extra_body") or {}).keys())
                body = {k: v for k, v in request["extra_body"].items() if k not in old_body_keys}
                if body:
                    request["extra_body"] = body
                else:
                    request.pop("extra_body")
            resolved_params = build_completion_kwargs(
                temperature=request.pop("temperature", None),
                model=view.model,
                max_tokens=tokens,
                binding=view.binding,
                reasoning_effort=view.reasoning_effort,
                base_url=view.base_url,
                context_window=view.context_window,
            )
            if "extra_body" in resolved_params:
                existing_body = (
                    request.get("extra_body") if isinstance(request.get("extra_body"), dict) else {}
                )
                resolved_params["extra_body"] = {
                    **existing_body,
                    **resolved_params["extra_body"],
                }
            request = _filter_incompatible_response_format(
                request,
                binding=view.binding,
                model=view.model or "",
                base_url=view.base_url,
                api_format=view.api_format,
                capabilities=view.capabilities,
            )
            merged_request = {**request, **resolved_params, "model": view.model}
            # No transport is needed until the alternate request fits. Once
            # created, we own it even if installing the usage meter fails.
            resolved = _build_openai_client(view, disable_ssl_verify=None)

            async def _close_resolved() -> None:
                await _close_client(resolved)

            try:
                target = instrument_client(
                    resolved, model=view.model or "", provider=view.binding, config=view
                )
                if apply_trial_quota or is_failover:
                    result = await invoke_with_trial_quota(
                        view, target.chat.completions.create, **merged_request
                    )
                else:
                    result = await target.chat.completions.create(**merged_request)
            except BaseException:
                with contextlib.suppress(Exception):
                    await _close_resolved()
                raise

            if is_stream:
                return await _prime_failover_stream(
                    result,
                    read_first=prime_stream,
                    on_close=_close_resolved,
                    on_midstream_error=_make_midstream_error_recorder(view)
                    if prime_stream
                    else None,
                )
            with contextlib.suppress(Exception):
                await _close_resolved()
            return result

        async def _invoke_with_failover(selected: Any, *, apply_trial_quota: bool) -> Any:
            chain = get_failover_coordinator().build_candidate_chain(selected)
            if len(chain) <= 1:
                return await _call_candidate(
                    selected,
                    primary_for_failover=selected,
                    is_failover=False,
                    apply_trial_quota=apply_trial_quota,
                    prime_stream=False,
                )

            async def _invoke_candidate(candidate: Any, _is_last: bool) -> Any:
                return await _call_candidate(
                    candidate,
                    primary_for_failover=selected,
                    is_failover=candidate is not selected,
                    apply_trial_quota=apply_trial_quota,
                    prime_stream=is_stream,
                )

            return await _run_with_ordered_failover(selected, _invoke_candidate)

        if not config.profile_id or not config.model_id:
            return await _invoke_with_failover(config, apply_trial_quota=True)

        from deeptutor.services.model_router.runtime import run_routed

        async def invoke(selected):
            return await _invoke_with_failover(selected, apply_trial_quota=False)

        has_images = any(
            isinstance(m.get("content"), list)
            and any(
                isinstance(part, dict) and part.get("type") in {"image_url", "input_image"}
                for part in m["content"]
            )
            for m in kwargs.get("messages", [])
        )
        return await run_routed(config, invoke, interactive=True, require_vision=has_images)

    client.chat.completions.create = create
    return client


def _build_anthropic_adapter(config: LLMClientConfig, spec: Any) -> Any:
    from deeptutor.services.llm.provider_core import AnthropicProvider

    anthropic_provider = AnthropicProvider(
        api_key=primary_api_key(config.api_key),
        api_base=config.base_url or spec.default_api_base_for(config.api_format) or None,
        default_model=config.model or "claude-sonnet-4-20250514",
        extra_headers=config.extra_headers,
        llm_network=config.llm_network,
        supports_prompt_caching=spec.supports_prompt_caching,
        binding=spec.name,
        respect_output_limit=True,
    )
    return _ProviderOpenAIAdapter(anthropic_provider)


def _build_direct_openai_adapter(config: LLMClientConfig, spec: Any) -> Any:
    from deeptutor.services.llm.provider_core import OpenAICompatProvider

    provider = OpenAICompatProvider(
        api_key=config.api_key,
        api_base=config.base_url or spec.default_api_base or None,
        default_model=config.model or "gpt-5",
        extra_headers=config.extra_headers,
        llm_network=config.llm_network,
        spec=spec,
        provider_name=config.binding,
        wire_api=config.wire_api,
    )
    return _ProviderOpenAIAdapter(provider)


_NATIVE_ADAPTER_BUILDERS: dict[str, Callable[[LLMClientConfig, Any], Any]] = {
    "anthropic": _build_anthropic_adapter,
}


def _build_native_provider_adapter(
    config: LLMClientConfig, spec: Any, backend: str | None = None
) -> Any | None:
    endpoint = (config.base_url or spec.default_api_base or "").lower()
    model = (config.model or "").lower()
    if (
        spec.name == "openai"
        and not config.api_version
        and "api.openai.com" in endpoint
        and any(token in model for token in ("gpt-5", "gpt-6", "o1", "o3", "o4"))
    ):
        # Reuse the services provider: it already converts messages, tools,
        # streaming events and token limits for the Responses API.
        return _build_direct_openai_adapter(config, spec)
    native_web_search_models = {
        str(name).strip().lower()
        for name in getattr(spec, "native_web_search_models", ())
        if str(name).strip()
    }
    if model.split("/")[-1] in native_web_search_models and not config.api_version:
        # DeepSeek's native web search is a Responses-only capability. Route
        # the supported model through the provider adapter; sibling models
        # stay on the ordinary Chat Completions client.
        return _build_direct_openai_adapter(config, spec)
    builder = _NATIVE_ADAPTER_BUILDERS.get(backend or spec.backend)
    return builder(config, spec) if builder else None


class _ProviderOpenAIAdapter:
    """OpenAI chat-completions facade backed by a native provider."""

    def __init__(self, provider: Any):
        self._provider = provider
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create_completion))

    async def close(self) -> None:
        close = getattr(self._provider, "aclose", None)
        if callable(close):
            await close()

    async def _create_completion(self, **kwargs: Any) -> Any:
        stream = bool(kwargs.pop("stream", False))
        messages = kwargs.pop("messages", [])
        model = kwargs.pop("model", None)
        tools = kwargs.pop("tools", None)
        tool_choice = kwargs.pop("tool_choice", None)
        if isinstance(tool_choice, dict) and tool_choice.get("type") == "none":
            tool_choice = "none"
        if tool_choice == "none" and isinstance(kwargs.get("extra_body"), dict):
            # Extra wire options must not re-enable tools in a review.
            kwargs["extra_body"] = {
                k: v for k, v in kwargs["extra_body"].items() if k not in {"tools", "tool_choice"}
            }
            if not kwargs["extra_body"]:
                kwargs.pop("extra_body")
        temperature = kwargs.pop("temperature", 0.7)
        max_tokens = kwargs.pop("max_completion_tokens", None)
        if max_tokens is None:
            max_tokens = kwargs.pop("max_tokens", 4096)
        reasoning_effort = kwargs.pop("reasoning_effort", None)
        if getattr(self._provider, "_binding", "") in {"minimax", "minimax_anthropic"} and (
            model or self._provider.default_model
        ).lower() in {"minimax-m3.1-flash", "minimax-m3"}:
            # Convert the facade's OpenAI-only controls back to intent before
            # the native Anthropic provider builds its protocol-specific body.
            extra_body = dict(kwargs.pop("extra_body", None) or {})
            thinking = extra_body.pop("thinking", None)
            extra_body.pop("reasoning_split", None)
            if thinking and reasoning_effort is None:
                reasoning_effort = "none" if thinking.get("type") == "disabled" else "adaptive"
            if extra_body:
                kwargs["extra_body"] = extra_body
        kwargs.pop("stream_options", None)

        if stream:
            return _ProviderOpenAIStream(
                provider=self._provider,
                messages=messages,
                tools=tools,
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                reasoning_effort=reasoning_effort,
                tool_choice=tool_choice,
                extra_kwargs=kwargs,
            )

        response = await self._provider.chat(
            messages=messages,
            tools=tools,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            reasoning_effort=reasoning_effort,
            tool_choice=tool_choice,
            **kwargs,
        )
        if response.finish_reason == "error":
            from deeptutor.services.llm.error_mapping import map_response_error

            raise map_response_error(response)
        response_fields = _response_fields(response)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=response.content or "",
                        tool_calls=[
                            _openai_tool_call(tool_call, index=index)
                            for index, tool_call in enumerate(response.tool_calls or [])
                        ],
                        reasoning_content=response.reasoning_content,
                        thinking_blocks=response.thinking_blocks,
                        provider_specific_fields=response_fields,
                    ),
                    finish_reason=_adapter_finish(response),
                    provider_specific_fields=response_fields,
                )
            ],
            usage=response.usage or None,
            reported_model=getattr(response, "reported_model", None),
        )


def _has_incomplete_tool_arguments(response: Any) -> bool:
    for call in getattr(response, "tool_calls", None) or ():
        if not getattr(call, "arguments_complete", True):
            return True
        raw_args = getattr(call, "raw_arguments", None)
        if isinstance(raw_args, str) and raw_args.strip() and not complete_tool_arguments(raw_args):
            return True
        if not isinstance(getattr(call, "arguments", None), dict) or not getattr(call, "name", ""):
            return True
    return False


def _adapter_finish(response: Any) -> str:
    fields = getattr(response, "provider_specific_fields", None)
    raw_provider_reason = (
        str(fields.get("raw_finish_reason") or "").strip() if isinstance(fields, dict) else ""
    )
    reason = str(getattr(response, "finish_reason", None) or "").strip() or "interrupted"
    # Preserve original provider truncation finish_reason (#3608): never coerce
    # a truncated turn (`length`/`max_tokens`/`max_output_tokens`) into `tool_calls`.
    if finish_was_truncated(raw_provider_reason) and not finish_was_truncated(reason):
        return raw_provider_reason
    if finish_was_truncated(reason):
        return reason
    if response.tool_calls and _has_incomplete_tool_arguments(response):
        return reason
    return "tool_calls" if response.tool_calls and finish_allows_tools(reason) else reason


def _response_fields(response: Any) -> dict[str, Any]:
    fields = dict(response.provider_specific_fields or {})
    if getattr(response, "finish_reason", None):
        fields.setdefault("raw_finish_reason", response.finish_reason)
    if response.tool_calls and _has_incomplete_tool_arguments(response):
        fields["incomplete_tool_arguments"] = True
    return fields


def _provider_streams_tool_args(provider: Any) -> bool:
    """Whether *provider* declares the live tool-argument callback.

    Probed rather than passed unconditionally: every provider in this family
    forwards its unknown keyword arguments into the request body, so handing
    the callback to one that does not name it would serialise a function into
    an API call. A provider that has not opted in simply keeps the old
    behaviour — its tool calls arrive whole.
    """
    chat_stream = getattr(provider, "chat_stream", None)
    if not callable(chat_stream):
        return False
    try:
        parameters = inspect.signature(chat_stream).parameters
    except (TypeError, ValueError):
        return False
    return "on_tool_args_delta" in parameters


class _ProviderOpenAIStream:
    def __init__(
        self,
        *,
        provider: Any,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        model: str | None,
        max_tokens: Any,
        temperature: Any,
        reasoning_effort: str | None,
        tool_choice: str | dict[str, Any] | None,
        extra_kwargs: dict[str, Any],
    ) -> None:
        self._provider = provider
        self._messages = messages
        self._tools = tools
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._reasoning_effort = reasoning_effort
        self._tool_choice = tool_choice
        self._extra_kwargs = extra_kwargs
        self._queue: asyncio.Queue[Any] | None = None
        self._task: asyncio.Task[None] | None = None
        self._closed = False
        self._emitted_content = False
        self._emitted_reasoning = False
        self._emitted_tool_args = False

    def __aiter__(self) -> "_ProviderOpenAIStream":
        if not self._closed and self._queue is None:
            # Slow clients must backpressure the provider, including tool previews.
            self._queue = asyncio.Queue(maxsize=64)
            self._task = asyncio.create_task(self._run())
        return self

    async def __anext__(self) -> Any:
        if self._closed:
            raise StopAsyncIteration
        if self._queue is None:
            self.__aiter__()
        queue = self._queue
        assert queue is not None
        item = await queue.get()
        # If the producer ended with a full queue, the last reader supplies EOF.
        if queue.empty() and (self._closed or (self._task is not None and self._task.done())):
            queue.put_nowait(None)
        if self._closed or item is None:
            self._closed = True
            raise StopAsyncIteration
        if isinstance(item, Exception):
            raise item
        return item

    async def close(self) -> None:
        task = self._task
        if not self._closed:
            self._closed = True
            if task and not task.done():
                task.cancel()
        try:
            if task and not task.done():
                await asyncio.gather(task, return_exceptions=True)
        finally:
            # A cancelled producer might never have entered _run's finally.
            # Wake a waiting reader and drop all unread frames at once.
            queue, self._queue = self._queue, None
            self._task = None
            if queue is not None and queue.empty():
                queue.put_nowait(None)

    def _raise_for_error_response(self, response: Any) -> None:
        """Turn an error-shaped response back into the exception it describes.

        Providers in this family do not raise; they *return* ``finish_reason ==
        "error"`` with an operator-facing string in ``content`` (see
        ``LLMProvider._handle_error`` and the stream-stall branch of
        ``AnthropicProvider.chat_stream``). Forwarded as an ordinary chunk,
        that string streams into the reply as if the model had written it —
        "Error calling LLM: stream stalled for more than 90 seconds" arriving
        as the tutor's answer — and because nothing was raised, neither the
        provider's own retry nor the loop's transport retry ever ran.

        Retrying is left to the caller rather than done here: the loop already
        knows whether this round put text on the wire, and replaying a stream
        that half-succeeded would splice a second attempt onto the visible
        first one.
        """
        if str(getattr(response, "finish_reason", "") or "") != "error":
            return
        fields = getattr(response, "provider_specific_fields", None) or {}
        emitted = self._emitted_content or self._emitted_reasoning or self._emitted_tool_args
        if any(
            k in fields
            for k in (
                "status_code",
                "retryable",
                "retry_after",
                "stream_opened",
                "partial_response",
            )
        ):
            from deeptutor.services.llm.error_mapping import map_response_error

            failure = map_response_error(response, interrupted=emitted)
            if emitted:
                failure.partial_response = True
                failure.retryable = False
            raise failure
        message = str(getattr(response, "content", "") or "").strip()
        detail = message or "The model provider returned an error."
        # A provider may narrow the marker list; fall back to the shared one
        # rather than treating an unclassifiable failure as permanent, which
        # would skip a retry that the base policy would have granted.
        is_transient = getattr(self._provider, "_is_transient_error", None)
        if not callable(is_transient):
            from deeptutor.services.llm.provider_core.base import LLMProvider

            is_transient = LLMProvider._is_transient_error
        if is_transient(message):
            raise LLMProviderTransportError(detail, partial_response=emitted)
        raise LLMProviderError(detail)

    async def _run(self) -> None:
        async def _put(item: Any) -> None:
            # Providers can return a final result or error after cancellation.
            if not self._closed and self._queue is not None:
                await self._queue.put(item)

        async def _on_content_delta(text: str) -> None:
            if text:
                self._emitted_content = True
                await _put(_openai_stream_chunk(content=text))

        async def _on_reasoning_delta(text: str) -> None:
            if text:
                self._emitted_reasoning = True
                await _put(_openai_stream_chunk(reasoning_content=text))

        async def _on_tool_args_delta(call_id: str, name: str, arguments: str) -> None:
            self._emitted_tool_args = True
            # A side channel, not the call itself: the finished tool call is
            # still queued whole below. Consumers that do not know the field
            # see an ordinary chunk with an empty delta and skip it, so this
            # cannot double-count arguments in a tool-call accumulator.
            await _put(
                _openai_stream_chunk(
                    provider_specific_fields={
                        "tool_args_preview": {
                            "id": call_id,
                            "name": name,
                            "arguments": arguments,
                        }
                    }
                )
            )

        extra_call_kwargs: dict[str, Any] = {}
        if _provider_streams_tool_args(self._provider):
            extra_call_kwargs["on_tool_args_delta"] = _on_tool_args_delta

        try:
            response = await self._provider.chat_stream(
                messages=self._messages,
                tools=self._tools,
                model=self._model,
                max_tokens=self._max_tokens,
                temperature=self._temperature,
                reasoning_effort=self._reasoning_effort,
                tool_choice=self._tool_choice,
                on_content_delta=_on_content_delta,
                on_reasoning_delta=_on_reasoning_delta,
                **extra_call_kwargs,
                **self._extra_kwargs,
            )
            self._raise_for_error_response(response)
            # A provider that reports reasoning only on the finished message
            # still gets it onto the thinking channel, once.
            if response.reasoning_content and not self._emitted_reasoning:
                await _put(_openai_stream_chunk(reasoning_content=response.reasoning_content))
            if response.content and not self._emitted_content:
                await _put(_openai_stream_chunk(content=response.content))
            for index, tool_call in enumerate(response.tool_calls or []):
                await _put(_openai_stream_chunk(tool_call=tool_call, index=index))
            provider_fields = _response_fields(response)
            if response.reasoning_content:
                provider_fields["reasoning_content"] = response.reasoning_content
            if response.thinking_blocks:
                # Anthropic requires the *signed* thinking blocks of a turn to
                # be replayed verbatim on the next request. The provider parsed
                # them out, but nothing carried them back, so the loop had no
                # way to return them and every round dropped its signature.
                provider_fields["thinking_blocks"] = response.thinking_blocks
            await _put(
                _openai_stream_chunk(
                    finish_reason=_adapter_finish(response),
                    usage=response.usage or None,
                    provider_specific_fields=provider_fields,
                    reported_model=getattr(response, "reported_model", None),
                )
            )
        except Exception as exc:
            await _put(exc)
        finally:
            # Never wait for a reader during cancellation or loop shutdown.
            queue = self._queue
            if queue is not None and not queue.full():
                queue.put_nowait(None)


_AnthropicOpenAIAdapter = _ProviderOpenAIAdapter
_AnthropicOpenAIStream = _ProviderOpenAIStream


def _openai_tool_call(tool_call: Any, *, index: int) -> Any:
    raw_arguments = getattr(tool_call, "raw_arguments", None)
    arguments_complete = getattr(tool_call, "arguments_complete", True)
    arguments = getattr(tool_call, "arguments", None)
    if (not arguments_complete) and isinstance(raw_arguments, str):
        serialized_arguments = raw_arguments
    elif isinstance(arguments, str):
        serialized_arguments = arguments
    elif (
        isinstance(raw_arguments, str)
        and raw_arguments.strip()
        and not complete_tool_arguments(raw_arguments)
    ):
        serialized_arguments = raw_arguments
    else:
        serialized_arguments = json.dumps(arguments or {}, ensure_ascii=False)
    function = SimpleNamespace(
        name=getattr(tool_call, "name", ""),
        arguments=serialized_arguments,
    )
    return SimpleNamespace(
        index=index,
        id=getattr(tool_call, "id", ""),
        type="function",
        function=function,
    )


def _openai_stream_chunk(
    *,
    content: str | None = None,
    reasoning_content: str | None = None,
    tool_call: Any | None = None,
    index: int = 0,
    finish_reason: str | None = None,
    usage: dict[str, int] | None = None,
    provider_specific_fields: dict[str, Any] | None = None,
    reported_model: str | None = None,
) -> Any:
    tool_calls = None
    if tool_call is not None:
        tool_calls = [_openai_tool_call(tool_call, index=index)]
    # ``reasoning_content`` is read off the delta by the agent loop, the same
    # way an OpenAI-compatible reasoning model reports it. Only set the
    # attribute when there is one, so a plain chunk stays plain.
    delta_fields: dict[str, Any] = {"content": content, "tool_calls": tool_calls}
    if reasoning_content is not None:
        delta_fields["reasoning_content"] = reasoning_content
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(**delta_fields),
                finish_reason=finish_reason,
                provider_specific_fields=provider_specific_fields,
            )
        ],
        usage=usage,
        reported_model=reported_model,
    )


def build_completion_kwargs(
    *,
    temperature: float | None,
    model: str | None,
    max_tokens: int,
    binding: str | None = None,
    reasoning_effort: str | None = None,
    base_url: str | None = None,
    context_window: int | None = None,
) -> dict[str, Any]:
    """Compose temperature + per-model token-limit kwargs into one dict."""
    kwargs: dict[str, Any] = {} if temperature is None else {"temperature": temperature}
    if model:
        kwargs.update(get_token_limit_kwargs(model, max_tokens))
    kwargs.update(
        build_provider_extra_kwargs(
            binding=binding,
            model=model,
            reasoning_effort=reasoning_effort,
            base_url=base_url,
            context_window=context_window,
        )
    )
    # Apply model-intrinsic overrides last, matching OpenAICompatProvider. A
    # None value drops the parameter instead of serialising JSON null.
    spec = find_by_name(binding)
    for key, value in model_overrides_for(model, spec).items():
        if value is None:
            kwargs.pop(key, None)
        else:
            kwargs[key] = value
    return kwargs


def build_provider_extra_kwargs(
    *,
    binding: str | None,
    model: str | None,
    reasoning_effort: str | None,
    base_url: str | None = None,
    context_window: int | None = None,
) -> dict[str, Any]:
    """Return provider-specific kwargs for raw OpenAI-compatible agent calls.

    Agentic pipelines stream directly through ``AsyncOpenAI`` so tests can
    inject scripted clients. This helper mirrors the small provider-normalized
    subset that is required before those raw calls: reasoning effort,
    provider-specific thinking flags, and Ollama ``num_ctx`` passthrough.
    """
    spec = find_by_name(binding)
    kwargs = build_openai_compatible_reasoning_kwargs(
        spec=spec,
        binding=binding,
        model=model,
        reasoning_effort=reasoning_effort,
    )
    if is_ollama_target(binding=binding, base_url=base_url):
        kwargs = dict(kwargs)
        kwargs["extra_body"] = merge_ollama_num_ctx_extra_body(
            kwargs.get("extra_body") if isinstance(kwargs.get("extra_body"), dict) else None,
            context_window=context_window,
        )
    return kwargs


def can_use_native_tool_calling(
    *, binding: str, model: str | None, api_format: str = "auto"
) -> bool:
    """Whether the current provider supports OpenAI-style function calling.

    Resolution order:

    0. A capability the user declared on the model in Settings wins outright —
       that is the whole point of letting them declare it.
    1. Native provider adapters backed by Anthropic or OpenAI Codex support tools.
    2. Local OpenAI-compatible servers (Ollama, vLLM, LM Studio, llama.cpp,
       Lemonade, OVMS, …) enable native tools for modern tool-capable model
       families (Qwen2.5/3, Llama 3.1+, Mistral/Mixtral, DeepSeek R1/V3/V4,
       Gemma 3/4, GLM-4, Phi-4, Command-R, GPT-OSS) while staying conservative
       (False) when the model is unknown/unspecified or legacy.
    3. Anything explicitly in ``_NATIVE_TOOL_BLOCKED_BINDINGS`` (non-local) stays
       opted out.
    4. An explicit ``supports_tools`` capability (provider- or model-level) wins.
    5. Otherwise a registered *cloud* OpenAI-compatible provider is assumed
       tool-capable — function calling is part of that API contract, matching
       the catch-all ``custom`` provider.
    """
    declared = catalog_capability_override(binding, model, "supports_tools")
    if declared is not None:
        return declared
    spec = find_by_name(binding)
    backend = effective_backend(spec, api_format)
    if spec and backend in _NATIVE_TOOL_BACKENDS:
        return True
    if spec and spec.is_local:
        return is_local_tool_capable_model(model)
    if binding in _NATIVE_TOOL_BLOCKED_BINDINGS:
        return False
    if supports_tools(binding, model):
        return True
    return bool(spec and backend == "openai_compat")
