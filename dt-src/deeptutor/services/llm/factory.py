"""Unified services-layer LLM factory."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, AsyncGenerator, Mapping
import contextlib
from copy import deepcopy
from dataclasses import dataclass
import logging
import threading
import time
from types import SimpleNamespace
from typing import Any, Literal, TypedDict

import httpx

from deeptutor.config.settings import settings
from deeptutor.services.keypool import primary_api_key
from deeptutor.services.provider_registry import (
    PROVIDERS,
    canonical_provider_name,
    effective_backend,
    find_by_model,
    find_by_name,
    find_gateway,
)

from .attribution import attribution_for_config, call_attribution_scope
from .capabilities import (
    is_response_format_disabled_at_runtime,
    supports_response_format,
    supports_vision,
)
from .config import (
    LLMConfig,
    get_llm_config,
    preserve_failover_reasoning_effort,
)
from .error_mapping import (
    http_status,
    map_error,
    map_response_error,
    retry_after_seconds,
)
from .exceptions import (
    LLMProviderTransportError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from .multimodal import has_image_payload, prepare_multimodal_messages
from .provider_core.base import LLMProvider
from .provider_factory import build_isolated_provider, get_runtime_provider
from .types import StreamOutcome
from .utils import is_local_llm_server

logger = logging.getLogger(__name__)

DEFAULT_MAX_RETRIES = settings.retry.max_retries
DEFAULT_RETRY_DELAY = settings.retry.base_delay
DEFAULT_EXPONENTIAL_BACKOFF = settings.retry.exponential_backoff
DEFAULT_STREAM_COALESCE_CHARS = 64
DEFAULT_STREAM_COALESCE_SECONDS = 0.04
STREAM_CONTROL_TOKENS = {"<think>", "</think>"}
DEFAULT_FAILOVER_BACKOFF_SCHEDULE: tuple[float, ...] = (15.0, 30.0, 60.0, 120.0, 300.0)
MAX_FAILOVER_COOLDOWN_SECONDS = 300.0

CallKwargs = dict[str, Any]
HealthProbeFn = Callable[[Any], Awaitable[tuple[bool, str]]]
_TRANSIENT_SDK_ERROR_NAMES = frozenset({"APITimeoutError", "APIConnectionError"})
_TRANSIENT_SSE_ERROR_TYPES = frozenset(
    {
        "rate_limit_error",
        "rate_limit_exceeded",
        "server_error",
        "internal_server_error",
        "overloaded_error",
        "service_unavailable",
        "timeout",
        "gateway_timeout",
        "bad_gateway",
    }
)


def _sdk_sse_api_error_status(exc: Exception) -> tuple[int | None, str]:
    """Extract structured ``(status_code, error_type)`` from SDK in-band SSE ``APIError``."""
    if not any(cls.__name__ == "APIError" for cls in type(exc).__mro__):
        return None, ""
    body = getattr(exc, "body", None)
    raw_codes: list[Any] = [getattr(exc, "code", None)]
    raw_types: list[Any] = [getattr(exc, "type", None), getattr(exc, "code", None)]
    if isinstance(body, Mapping):
        raw_codes.extend((body.get("code"), body.get("status")))
        raw_types.extend((body.get("type"), body.get("code")))
    for raw in raw_codes:
        if isinstance(raw, int) and not isinstance(raw, bool) and 100 <= raw <= 599:
            return raw, ""
        if isinstance(raw, str) and raw.strip().isdigit():
            parsed = int(raw.strip())
            if 100 <= parsed <= 599:
                return parsed, ""
    for raw in raw_types:
        if isinstance(raw, str) and raw.strip():
            norm = raw.strip().lower()
            if norm in _TRANSIENT_SSE_ERROR_TYPES:
                return None, norm
    return None, ""


def _config_provider_name(config: Any) -> str:
    """Safely resolve a canonical provider/binding label for LLMConfig or LLMClientConfig."""
    prov = str(getattr(config, "provider_name", None) or "").strip().lower()
    if prov and prov != "routing":
        return prov
    return str(getattr(config, "binding", None) or prov or "openai").strip().lower()


def _config_endpoint_url(config: Any) -> str:
    """Safely resolve the normalized endpoint URL for LLMConfig or LLMClientConfig."""
    return (
        str(getattr(config, "effective_url", None) or getattr(config, "base_url", None) or "")
        .strip()
        .rstrip("/")
        .lower()
    )


@dataclass
class _ProviderCooldownEntry:
    state: Literal["closed", "open", "half_open"] = "closed"
    consecutive_failures: int = 0
    cooldown_until: float = 0.0
    last_failure_at: float = 0.0
    last_error: str = ""
    probe_in_flight: bool = False


def is_failover_eligible_error(exc: BaseException) -> bool:
    """Return True if *exc* is a pre-first-token transient failure eligible for failover."""
    if not isinstance(exc, Exception):
        return False
    if (
        getattr(exc, "partial_response", False)
        or getattr(exc, "stream_opened", False)
        or getattr(exc, "retryable", None) is False
    ):
        return False
    if isinstance(exc, (LLMRateLimitError, LLMTimeoutError, LLMProviderTransportError)):
        return True
    status = http_status(exc)
    if status is not None:
        return status in (408, 429) or 500 <= status < 600
    sse_status, sse_type = _sdk_sse_api_error_status(exc)
    if sse_status is not None:
        return sse_status in (408, 429) or 500 <= sse_status < 600
    if sse_type:
        return True
    if isinstance(
        exc,
        (
            TimeoutError,
            asyncio.TimeoutError,
            ConnectionError,
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.RemoteProtocolError,
            httpx.ProxyError,
        ),
    ):
        return True
    return any(cls.__name__ in _TRANSIENT_SDK_ERROR_NAMES for cls in type(exc).__mro__)


class ProviderFailoverCoordinator:
    """Ordered multi-provider failover with exponential cooldown and automatic failback."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] | None = None,
        backoff_schedule: tuple[float, ...] = DEFAULT_FAILOVER_BACKOFF_SCHEDULE,
        min_cooldown_seconds: float = 0.05,
        max_cooldown_seconds: float = MAX_FAILOVER_COOLDOWN_SECONDS,
        probe_before_failback: bool = True,
        health_probe: HealthProbeFn | None = None,
    ) -> None:
        self._clock = clock or time.monotonic
        self._backoff_schedule = tuple(max(0.01, float(x)) for x in backoff_schedule) or (15.0,)
        self._min_cooldown_seconds = max(0.01, float(min_cooldown_seconds))
        self._max_cooldown_seconds = max(self._min_cooldown_seconds, float(max_cooldown_seconds))
        self.probe_before_failback = bool(probe_before_failback)
        self._health_probe = health_probe
        self._lock = threading.RLock()
        self._states: dict[str, _ProviderCooldownEntry] = {}

    @staticmethod
    def provider_key(config: Any) -> str:
        model_part = (
            str(getattr(config, "model_id", None) or getattr(config, "model", None) or "")
            .strip()
            .lower()
        )
        linked = getattr(config, "linked_provider_id", None)
        if linked:
            return f"linked:{linked}:{model_part}"
        profile_id = getattr(config, "profile_id", None)
        if profile_id:
            return f"profile:{profile_id}:{model_part}"
        url = _config_endpoint_url(config)
        prov = _config_provider_name(config)
        if url:
            return f"endpoint:{prov}:{url}:{model_part}"
        return f"endpoint:{prov}:{model_part}"

    @staticmethod
    def _candidate_identity(config: Any) -> tuple[str, str, str, str, str]:
        return (
            str(getattr(config, "profile_id", None) or ""),
            str(getattr(config, "model_id", None) or ""),
            _config_provider_name(config),
            str(getattr(config, "model", None) or "").strip().lower(),
            _config_endpoint_url(config),
        )

    @classmethod
    def build_candidate_chain(cls, primary: Any) -> tuple[Any, ...]:
        raw_fallbacks = getattr(primary, "fallback_configs", ()) or ()
        if not raw_fallbacks:
            return (primary,)
        chain: list[Any] = [primary]
        seen = {cls._candidate_identity(primary)}
        for item in raw_fallbacks:
            if (
                item is None
                or isinstance(item, (str, bytes, Mapping))
                or not str(getattr(item, "model", None) or "").strip()
            ):
                continue
            ident = cls._candidate_identity(item)
            if ident in seen:
                continue
            seen.add(ident)
            chain.append(item)
        return tuple(chain)

    def select_attempts(
        self, chain: tuple[Any, ...]
    ) -> list[tuple[Any, bool, bool]]:
        """Return ordered ``(candidate, is_failover, needs_half_open_probe)`` tuples.

        This method is side-effect-free: probe slots are claimed atomically via
        :meth:`try_acquire_probe` only when a candidate is actually attempted so
        unreached backups never leak ``probe_in_flight=True``.
        """
        now = self._clock()
        ready: list[tuple[LLMConfig, bool, bool]] = []
        cooling: list[tuple[float, int, LLMConfig]] = []
        with self._lock:
            for idx, candidate in enumerate(chain):
                is_failover = idx > 0
                key = self.provider_key(candidate)
                entry = self._states.get(key)
                if entry is None or entry.state == "closed":
                    ready.append((candidate, is_failover, False))
                    continue
                if entry.state == "open":
                    if now >= entry.cooldown_until:
                        ready.append((candidate, is_failover, True))
                    else:
                        cooling.append((entry.cooldown_until, idx, candidate))
                    continue
                # half_open
                if not entry.probe_in_flight:
                    ready.append((candidate, is_failover, True))
                else:
                    cooling.append((entry.cooldown_until, idx, candidate))
        if ready:
            return ready
        cooling.sort(key=lambda item: (item[0], item[1]))
        return [(cand, idx > 0, False) for _, idx, cand in cooling]

    def try_acquire_probe(
        self,
        config: LLMConfig,
        *,
        allow_cooling_fallback: bool = False,
    ) -> Literal["ready", "probe", "skip"]:
        """Atomically inspect/claim a half-open probe slot right before calling *config*."""
        now = self._clock()
        key = self.provider_key(config)
        with self._lock:
            entry = self._states.get(key)
            if entry is None or entry.state == "closed":
                return "ready"
            if entry.state == "open":
                if now >= entry.cooldown_until:
                    entry.state = "half_open"
                    entry.probe_in_flight = True
                    return "probe"
                return "ready" if allow_cooling_fallback else "skip"
            # half_open
            if not entry.probe_in_flight:
                entry.probe_in_flight = True
                return "probe"
            return "ready" if allow_cooling_fallback else "skip"

    def record_failure(
        self,
        config: LLMConfig,
        *,
        retry_after: float | None = None,
        reason: str = "",
    ) -> float:
        now = self._clock()
        key = self.provider_key(config)
        with self._lock:
            entry = self._states.get(key)
            if entry is None:
                entry = _ProviderCooldownEntry()
                self._states[key] = entry
            if entry.last_failure_at and (now - entry.last_failure_at) > 600.0:
                entry.consecutive_failures = 1
            else:
                entry.consecutive_failures = min(16, entry.consecutive_failures + 1)
            if retry_after is not None:
                base_delay = float(retry_after)
            else:
                idx = min(len(self._backoff_schedule) - 1, max(0, entry.consecutive_failures - 1))
                base_delay = self._backoff_schedule[idx]
            delay = min(self._max_cooldown_seconds, max(self._min_cooldown_seconds, base_delay))
            entry.state = "open"
            entry.last_failure_at = now
            entry.cooldown_until = now + delay
            entry.last_error = reason[:200]
            entry.probe_in_flight = False
            return delay

    def record_success(self, config: LLMConfig) -> None:
        key = self.provider_key(config)
        with self._lock:
            self._states.pop(key, None)

    def release_probe(self, config: LLMConfig) -> None:
        key = self.provider_key(config)
        with self._lock:
            entry = self._states.get(key)
            if entry is not None and entry.state == "half_open":
                entry.probe_in_flight = False

    async def probe_provider(
        self,
        config: LLMConfig,
        *,
        probe_fn: HealthProbeFn | None = None,
        close_on_healthy: bool = True,
    ) -> tuple[bool, str]:
        """Actively probe *config* and update its cooldown state accordingly.

        When ``close_on_healthy=False`` (used inside the half-open failback path),
        a healthy probe permits the real LLM call without clearing ``consecutive_failures``
        prematurely — exponential backoff only resets once the actual request succeeds.
        """
        if probe_fn is None:
            if self._health_probe is not None:
                probe_fn = self._health_probe
            else:
                from . import cloud_provider

                probe_fn = cloud_provider.probe_provider_health
        healthy, reason = await probe_fn(config)
        if healthy:
            if close_on_healthy:
                self.record_success(config)
        else:
            self.record_failure(config, reason=f"health_probe:{reason}")
        return healthy, reason

    def snapshot(self) -> dict[str, dict[str, Any]]:
        now = self._clock()
        with self._lock:
            return {
                key: {
                    "state": entry.state,
                    "consecutive_failures": entry.consecutive_failures,
                    "remaining_cooldown_seconds": max(0.0, entry.cooldown_until - now),
                    "probe_in_flight": entry.probe_in_flight,
                    "last_error": entry.last_error,
                }
                for key, entry in self._states.items()
            }

    def reset(self) -> None:
        with self._lock:
            self._states.clear()


_FAILOVER_COORDINATOR = ProviderFailoverCoordinator()


def get_failover_coordinator() -> ProviderFailoverCoordinator:
    """Return the process-wide multi-provider failover coordinator."""
    return _FAILOVER_COORDINATOR


def reset_failover_state() -> None:
    """Clear all provider failover cooldown states."""
    _FAILOVER_COORDINATOR.reset()


class ApiProviderPreset(TypedDict, total=False):
    """Typed representation of API provider presets."""

    name: str
    base_url: str
    requires_key: bool
    models: list[str]
    binding: str


class LocalProviderPreset(TypedDict, total=False):
    """Typed representation of local provider presets."""

    name: str
    base_url: str
    requires_key: bool
    default_key: str
    binding: str


ProviderPreset = ApiProviderPreset | LocalProviderPreset
ProviderPresetMap = Mapping[str, ProviderPreset]
ProviderPresetBundle = Mapping[str, ProviderPresetMap]


def _build_retry_delays(
    max_retries: int,
    retry_delay: float,
    exponential_backoff: bool,
) -> tuple[float, ...]:
    if max_retries <= 0:
        return ()
    delays: list[float] = []
    base = max(float(retry_delay), 0.0)
    for attempt in range(max_retries):
        delay = base * (2**attempt) if exponential_backoff else base
        delays.append(min(delay, 120.0))
    return tuple(delays)


def _resolve_provider_spec(
    *,
    binding: str | None,
    model: str,
    api_key: str | list[str],
    base_url: str | None,
    fallback: str | None,
):
    explicit = find_by_name(binding)
    gateway = find_gateway(
        provider_name=explicit.name if explicit else None,
        api_key=primary_api_key(api_key),
        api_base=base_url or None,
    )
    if explicit and gateway and explicit.name == "openai":
        return gateway
    if explicit:
        return explicit
    if gateway:
        return gateway

    model_spec = find_by_model(model)
    if model_spec:
        return model_spec

    if is_local_llm_server(base_url):
        if base_url and "11434" in base_url:
            return find_by_name("ollama") or find_by_name("vllm")
        return find_by_name("vllm") or find_by_name("ollama")

    return find_by_name(fallback) or find_by_name("openai")


def _url_matches_current(explicit_url: str | None, current: LLMConfig) -> bool:
    if explicit_url is None:
        return True
    return explicit_url in {
        url for url in (current.base_url, current.effective_url) if url is not None
    }


def _binding_matches_current(binding: str | None, current: LLMConfig) -> bool:
    if not binding:
        return True
    canonical = canonical_provider_name(binding) or binding
    return canonical in {current.binding, current.provider_name}


def _matching_current_config(
    *,
    model: str,
    api_key: str | list[str],
    base_url: str | None,
    api_version: str | None,
    binding: str | None,
) -> LLMConfig | None:
    """Return the active config when explicit call fields came from it.

    Several agent call sites pass model/api_key/base_url/binding explicitly
    after reading ``get_llm_config()``. Treat those fields as a partial
    override, not as a request to drop profile-only settings such as
    extra_headers or reasoning_effort.
    """
    with contextlib.suppress(Exception):
        current = get_llm_config()
        if (
            model == current.model
            and api_key == current.api_key
            and _url_matches_current(base_url, current)
            and (api_version is None or api_version == current.api_version)
            and _binding_matches_current(binding, current)
        ):
            return current
    return None


def _resolve_call_config(
    *,
    model: str | None,
    api_key: str | list[str] | None,
    base_url: str | None,
    api_version: str | None,
    binding: str | None,
    extra_headers: dict[str, str] | None,
    reasoning_effort: str | None,
    llm_network: dict[str, str] | None = None,
    fallback_configs: tuple[LLMConfig, ...] | list[LLMConfig] | None = None,
) -> tuple[LLMConfig, Any]:
    explicit_fallbacks = tuple(fallback_configs) if fallback_configs is not None else None
    if model and api_key is not None and (base_url is not None or binding is not None):
        current = _matching_current_config(
            model=model,
            api_key=api_key,
            base_url=base_url,
            api_version=api_version,
            binding=binding,
        )
        merged_headers = dict(current.extra_headers or {}) if current is not None else {}
        if extra_headers:
            merged_headers.update(extra_headers)
        resolved_reasoning_effort = (
            reasoning_effort
            if reasoning_effort is not None
            else current.reasoning_effort
            if current is not None
            else None
        )
        provider_spec = _resolve_provider_spec(
            binding=binding,
            model=model,
            api_key=api_key,
            base_url=base_url,
            fallback=binding or "openai",
        )
        provider_name = (
            provider_spec.name
            if provider_spec is not None
            else canonical_provider_name(binding) or binding or "openai"
        )
        provider_mode = provider_spec.mode if provider_spec is not None else "standard"
        metadata_config = (
            current.model_copy(update={
                "extra_headers": merged_headers,
                "llm_network": llm_network if llm_network is not None else current.llm_network or {},
            })
            if current is not None
            else None
        )
        resolved_fallbacks = (
            explicit_fallbacks
            if explicit_fallbacks is not None
            else (getattr(current, "fallback_configs", ()) if current is not None else ())
        )
        config = LLMConfig(
            model=model,
            profile_id=getattr(metadata_config, "profile_id", None),
            model_id=getattr(metadata_config, "model_id", None),
            service_name=getattr(metadata_config, "service_name", None),
            selection_origin=getattr(metadata_config, "selection_origin", None)
            or "explicit_config",
            fallback_reason=getattr(metadata_config, "fallback_reason", None),
            api_key=api_key,
            base_url=base_url,
            effective_url=base_url,
            binding=provider_name,
            provider_name=provider_name,
            provider_mode=provider_mode,
            api_version=api_version,
            extra_headers=merged_headers,
            llm_network=llm_network if llm_network is not None else getattr(current, "llm_network", None),
            wire_api=current.wire_api if current is not None else "auto",
            api_format=current.api_format if current is not None else "auto",
            reasoning_effort=resolved_reasoning_effort,
            capabilities=getattr(current, "capabilities", None) if current is not None else None,
            fallback_configs=resolved_fallbacks,
        )
        return config, provider_spec

    current = get_llm_config()
    merged_headers = dict(getattr(current, "extra_headers", None) or {})
    if extra_headers:
        merged_headers.update(extra_headers)

    resolved_model = model or current.model
    resolved_api_key = current.api_key if api_key is None else api_key
    resolved_base_url = base_url if base_url is not None else current.base_url
    resolved_effective_url = base_url if base_url is not None else current.effective_url
    resolved_api_version = api_version if api_version is not None else current.api_version
    binding_hint = binding or current.provider_name or current.binding
    provider_spec = _resolve_provider_spec(
        binding=binding_hint,
        model=resolved_model,
        api_key=resolved_api_key,
        base_url=resolved_effective_url,
        fallback=current.provider_name or current.binding,
    )
    provider_name = provider_spec.name if provider_spec is not None else current.provider_name
    provider_mode = provider_spec.mode if provider_spec is not None else current.provider_mode
    resolved_binding = provider_name or binding_hint or current.binding or "openai"

    config = current.model_copy(
        update={
            "model": resolved_model,
            "api_key": resolved_api_key,
            "base_url": resolved_base_url,
            "effective_url": resolved_effective_url,
            "binding": resolved_binding,
            "provider_name": provider_name or resolved_binding,
            "provider_mode": provider_mode,
            "api_version": resolved_api_version,
            "extra_headers": merged_headers,
            "llm_network": llm_network if llm_network is not None else current.llm_network or {},
            "wire_api": current.wire_api,
            "api_format": current.api_format,
            "reasoning_effort": (
                reasoning_effort if reasoning_effort is not None else current.reasoning_effort
            ),
            "fallback_configs": (
                explicit_fallbacks
                if explicit_fallbacks is not None
                else getattr(current, "fallback_configs", ())
            ),
        }
    )
    return config, provider_spec


def _capability_binding(config: LLMConfig, provider_spec: Any) -> str:
    backend = effective_backend(provider_spec, config.api_format)
    if backend == "anthropic":
        return "anthropic"
    if backend == "azure_openai":
        return "azure_openai"
    return (
        getattr(provider_spec, "name", None) or config.provider_name or config.binding or "openai"
    )


def _build_messages(
    prompt: str,
    system_prompt: str,
    messages: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    if messages is not None:
        return messages
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]


def _coerce_stream_coalesce_chars(value: Any) -> int:
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return DEFAULT_STREAM_COALESCE_CHARS


def _coerce_stream_coalesce_seconds(value: Any) -> float:
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return DEFAULT_STREAM_COALESCE_SECONDS


def _apply_inline_image_data(
    messages: list[dict[str, Any]],
    *,
    binding: str,
    model: str,
    image_data: str | None,
    image_mime_type: str = "image/png",
    image_filename: str = "image.png",
) -> list[dict[str, Any]]:
    if not image_data:
        return messages

    attachment = SimpleNamespace(
        type="image",
        base64=image_data,
        filename=image_filename,
        mime_type=image_mime_type,
    )
    result = prepare_multimodal_messages(messages, [attachment], binding=binding, model=model)
    return result.messages


def _sanitize_call_kwargs(
    *,
    binding: str,
    model: str,
    kwargs: dict[str, Any],
    base_url: str | None = None,
    capabilities: Mapping[str, bool] | None = None,
) -> CallKwargs:
    extra_kwargs = dict(kwargs)
    for key in (
        "messages",
        "image_data",
        "image_mime_type",
        "image_filename",
        "api_key",
        "base_url",
        "api_version",
        "binding",
        "effective_url",
        "extra_headers",
        "llm_network",
        "provider_mode",
        "provider_name",
        "reasoning_effort",
        "wire_api",
        "fallback_configs",
    ):
        extra_kwargs.pop(key, None)

    rf = extra_kwargs.get("response_format")
    if rf is not None:
        rf_mode = str(rf.get("type") or "").strip().lower() if isinstance(rf, Mapping) else None
        explicit_json_cap = (
            capabilities.get("json_output") if isinstance(capabilities, Mapping) else None
        )
        runtime_disabled = is_response_format_disabled_at_runtime(
            binding, model, mode=rf_mode or None, base_url=base_url
        )
        if runtime_disabled or explicit_json_cap is False or (
            explicit_json_cap is not True
            and not supports_response_format(binding, model, mode=rf_mode or None, base_url=base_url)
        ):
            extra_kwargs.pop("response_format", None)
    return extra_kwargs


_FAILED_RESPONSE_FINISH_REASONS = frozenset(
    {"error", "failed", "aborted", "cancelled", "canceled", "interrupted"}
)


async def _run_with_ordered_failover(
    primary: Any,
    invoke: Callable[[Any, bool], Awaitable[Any]],
    *,
    coordinator: ProviderFailoverCoordinator | None = None,
    output_started: Callable[[], bool] | None = None,
    on_active_config: Callable[[Any], None] | None = None,
) -> Any:
    """Run *invoke* across *primary* and its ordered ``fallback_configs``.

    - Single-provider configs bypass failover completely for 100% legacy parity.
    - Before first token, 429 / 5xx / timeout / connection failures trigger
      cooldown on the failing provider and immediately switch to the next
      candidate in order.
    - Once ``output_started()`` is True, mid-stream failover is strictly forbidden.
    - Every failover candidate runs through :func:`preserve_failover_reasoning_effort`
      so ``reasoning_effort`` is never downgraded and forced-thinking models keep
      a ``>= medium`` floor.
    """
    coord = coordinator or _FAILOVER_COORDINATOR
    chain = coord.build_candidate_chain(primary)
    if len(chain) <= 1:
        if on_active_config is not None:
            on_active_config(primary)
        return await invoke(primary, True)

    from deeptutor.services.model_router.runtime import _emit_channel_switched

    attempts = coord.select_attempts(chain)
    failed_keys: set[str] = set()
    last_failure: Exception | None = None
    prev_candidate: Any = None
    switch_reason = "transient_error"
    attempted_any = False
    primary_effort = getattr(primary, "reasoning_effort", None)

    for attempt_idx, (raw_candidate, is_failover, _needs_probe) in enumerate(attempts):
        key = coord.provider_key(raw_candidate)
        if key in failed_keys:
            continue

        has_more_candidates = any(
            coord.provider_key(next_cand) not in failed_keys
            and coord.provider_key(next_cand) != key
            for next_cand, _, _ in attempts[attempt_idx + 1 :]
        )
        # Claim probe slot lazily right before trying this specific candidate so
        # concurrent requests deduplicate probes and unreached backups never leak.
        slot_state = coord.try_acquire_probe(
            raw_candidate,
            allow_cooling_fallback=not has_more_candidates and not attempted_any,
        )
        if slot_state == "skip":
            # Another concurrent request is already probing this provider, or it
            # just re-entered cooldown; move seamlessly to the next healthy backup.
            if prev_candidate is None and not is_failover:
                prev_candidate = raw_candidate
                switch_reason = "provider_cooldown"
            continue

        acquired_probe = slot_state == "probe"
        candidate = (
            preserve_failover_reasoning_effort(primary_effort, raw_candidate)
            if is_failover
            else raw_candidate
        )
        cand_provider = _config_provider_name(candidate)
        cand_model = str(getattr(candidate, "model", None) or "")
        settled = False
        try:
            if acquired_probe and coord.probe_before_failback:
                healthy, probe_reason = await coord.probe_provider(
                    candidate, close_on_healthy=False
                )
                if not healthy:
                    settled = True  # probe_provider already recorded failure & cleared probe_in_flight
                    failed_keys.add(key)
                    prev_candidate = candidate
                    switch_reason = "health_probe_failed"
                    logger.info(
                        "Failback health probe failed for %s (%s): %s",
                        cand_provider,
                        cand_model,
                        probe_reason,
                    )
                    continue

            if prev_candidate is not None:
                _emit_channel_switched(
                    None,
                    from_provider=getattr(prev_candidate, "profile_id", None)
                    or _config_provider_name(prev_candidate),
                    to_provider=getattr(candidate, "profile_id", None) or cand_provider,
                    to_model=cand_model,
                    reason=switch_reason,
                )
            elif is_failover and attempt_idx == 0:
                _emit_channel_switched(
                    None,
                    from_provider=getattr(primary, "profile_id", None)
                    or _config_provider_name(primary),
                    to_provider=getattr(candidate, "profile_id", None) or cand_provider,
                    to_model=cand_model,
                    reason="provider_cooldown",
                )

            if on_active_config is not None:
                on_active_config(candidate)

            attempted_any = True
            try:
                result = await invoke(candidate, not has_more_candidates)
            except Exception as exc:
                if output_started and output_started():
                    mapped = map_error(exc, provider=cand_provider)
                    mapped.partial_response = True
                    mapped.retryable = False
                    raise mapped from exc
                if not is_failover_eligible_error(exc):
                    raise
                delay = coord.record_failure(
                    candidate,
                    retry_after=retry_after_seconds(exc),
                    reason=str(exc),
                )
                settled = True
                status = http_status(exc)
                sse_status, sse_type = _sdk_sse_api_error_status(exc)
                is_rate_limit = (
                    status == 429
                    or sse_status == 429
                    or sse_type in {"rate_limit_error", "rate_limit_exceeded"}
                    or isinstance(exc, LLMRateLimitError)
                )
                switch_reason = "rate_limited" if is_rate_limit else "transient_error"
                logger.warning(
                    "LLM provider %s (%s) failed pre-output (%s); cooling down %.1fs and failing over",
                    cand_provider,
                    cand_model,
                    switch_reason,
                    delay,
                )
                failed_keys.add(key)
                prev_candidate = candidate
                last_failure = exc
            else:
                finish_reason = getattr(result, "finish_reason", None)
                if isinstance(finish_reason, str) and finish_reason in _FAILED_RESPONSE_FINISH_REASONS:
                    # Do NOT mark a mid-stream error response as a healthy recovery.
                    return result
                coord.record_success(candidate)
                settled = True
                return result
        finally:
            if acquired_probe and not settled:
                coord.release_probe(candidate)

    if last_failure is not None:
        raise last_failure
    raise LLMProviderTransportError("All configured LLM providers failed.")


async def _complete_with_resolved_config(
    config: LLMConfig,
    provider_spec: Any,
    *,
    prompt: str,
    system_prompt: str,
    messages: list[dict[str, Any]] | None,
    max_retries: int,
    retry_delay: float,
    exponential_backoff: bool,
    allow_image_fallback: bool | None,
    image_data: str | None,
    image_mime_type: str,
    image_filename: str,
    kwargs: dict[str, Any],
    provider: LLMProvider | None = None,
) -> str:
    """Execute one completion from an already resolved configuration."""
    provider = provider or get_runtime_provider(config)
    capability_binding = _capability_binding(config, provider_spec)
    request_messages = _build_messages(prompt, system_prompt, messages)
    # Consume this policy locally, on each routed attempt. Never send it on the wire.
    kwargs = dict(kwargs)
    require_image = kwargs.pop("require_image", False)
    if require_image:
        request_messages = deepcopy(request_messages)
        allow_image_fallback = False
    request_messages = _apply_inline_image_data(
        request_messages,
        binding=capability_binding,
        model=config.model,
        image_data=image_data,
        image_mime_type=str(image_mime_type or "image/png"),
        image_filename=str(image_filename or "image.png"),
    )
    if require_image and not has_image_payload(request_messages):
        raise ValueError("Vision completion requires an image on the current turn.")
    retry_delays = _build_retry_delays(max_retries, retry_delay, exponential_backoff)
    extra_kwargs = _sanitize_call_kwargs(
        binding=capability_binding,
        model=config.model,
        kwargs=kwargs,
        base_url=config.effective_url or config.base_url,
        capabilities=getattr(config, "capabilities", None),
    )
    image_fallback_enabled = (
        not supports_vision(capability_binding, config.model)
        if allow_image_fallback is None
        else allow_image_fallback
    )

    try:
        with call_attribution_scope(**attribution_for_config(config)):
            response = await provider.chat_with_retry(
                messages=request_messages,
                model=config.model,
                reasoning_effort=config.reasoning_effort,
                retry_delays=retry_delays,
                allow_image_fallback=image_fallback_enabled,
                **extra_kwargs,
            )
    except Exception as exc:
        raise map_error(exc, provider=config.provider_name) from exc

    if require_image and response.finish_reason in {"length", "content_filter", "incomplete"}:
        raise ValueError("Incomplete vision completion.")
    if response.finish_reason == "error":
        raise map_response_error(response, provider=config.provider_name)
    # Provider adapters keep hidden reasoning in ``reasoning_content``.  A
    # few gateways duplicate that field into ``content`` when no visible
    # answer is present; never let that duplicate become user-facing text.
    if response.content and response.reasoning_content:
        if response.content == response.reasoning_content:
            return ""
    return response.content or ""


async def complete(
    prompt: str,
    system_prompt: str = "You are a helpful assistant.",
    model: str | None = None,
    api_key: str | list[str] | None = None,
    base_url: str | None = None,
    api_version: str | None = None,
    binding: str | None = None,
    messages: list[dict[str, Any]] | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    exponential_backoff: bool = DEFAULT_EXPONENTIAL_BACKOFF,
    allow_image_fallback: bool | None = None,
    **kwargs: Any,
) -> str:
    caller_extra_headers = kwargs.pop("extra_headers", None)
    caller_network = kwargs.pop("llm_network", None)
    reasoning_effort = kwargs.pop("reasoning_effort", None)
    fallback_configs = kwargs.pop("fallback_configs", None)
    image_data = kwargs.pop("image_data", None)
    image_mime_type = kwargs.pop("image_mime_type", "image/png")
    image_filename = kwargs.pop("image_filename", "image.png")

    config, provider_spec = _resolve_call_config(
        model=model,
        api_key=api_key,
        base_url=base_url,
        api_version=api_version,
        binding=binding,
        extra_headers=caller_extra_headers,
        llm_network=caller_network,
        reasoning_effort=reasoning_effort,
        fallback_configs=fallback_configs,
    )
    from deeptutor.services.model_router.runtime import run_routed

    original = config

    async def invoke(routed_config: LLMConfig) -> str:
        async def _invoke_candidate(candidate: LLMConfig, is_last_candidate: bool) -> str:
            cand_spec = (
                provider_spec
                if candidate is original
                else _resolve_provider_spec(
                    binding=candidate.provider_name or candidate.binding,
                    model=candidate.model,
                    api_key=candidate.api_key,
                    base_url=candidate.effective_url or candidate.base_url,
                    fallback=candidate.provider_name or candidate.binding,
                )
            )
            return await _complete_with_resolved_config(
                candidate,
                cand_spec,
                prompt=prompt,
                system_prompt=system_prompt,
                messages=messages,
                max_retries=max_retries if is_last_candidate else 0,
                retry_delay=retry_delay,
                exponential_backoff=exponential_backoff,
                allow_image_fallback=allow_image_fallback,
                image_data=image_data,
                image_mime_type=str(image_mime_type or "image/png"),
                image_filename=str(image_filename or "image.png"),
                kwargs=kwargs,
            )

        return await _run_with_ordered_failover(routed_config, _invoke_candidate)

    return await run_routed(config, invoke, require_vision=bool(image_data or kwargs.get("require_image")))


async def complete_with_config(
    config: LLMConfig,
    prompt: str,
    system_prompt: str = "You are a helpful assistant.",
    messages: list[dict[str, Any]] | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    exponential_backoff: bool = DEFAULT_EXPONENTIAL_BACKOFF,
    allow_image_fallback: bool | None = None,
    **kwargs: Any,
) -> str:
    """Complete using only the supplied, fully resolved configuration."""
    forbidden = {
        "model",
        "api_key",
        "base_url",
        "api_version",
        "binding",
        "effective_url",
        "extra_headers",
        "llm_network",
        "provider_mode",
        "provider_name",
        "reasoning_effort",
        "wire_api",
    }.intersection(kwargs)
    if forbidden:
        names = ", ".join(sorted(forbidden))
        raise TypeError(f"complete_with_config does not accept config overrides: {names}")

    image_data = kwargs.pop("image_data", None)
    image_mime_type = kwargs.pop("image_mime_type", "image/png")
    image_filename = kwargs.pop("image_filename", "image.png")

    async def _invoke_isolated(candidate: LLMConfig, is_last_candidate: bool) -> str:
        provider_spec = _resolve_provider_spec(
            binding=candidate.provider_name or candidate.binding,
            model=candidate.model,
            api_key=candidate.api_key,
            base_url=candidate.effective_url or candidate.base_url,
            fallback=candidate.provider_name or candidate.binding,
        )
        provider = build_isolated_provider(candidate)
        try:
            return await _complete_with_resolved_config(
                candidate,
                provider_spec,
                prompt=prompt,
                system_prompt=system_prompt,
                messages=messages,
                max_retries=max_retries if is_last_candidate else 0,
                retry_delay=retry_delay,
                exponential_backoff=exponential_backoff,
                allow_image_fallback=allow_image_fallback,
                image_data=image_data,
                image_mime_type=str(image_mime_type or "image/png"),
                image_filename=str(image_filename or "image.png"),
                kwargs=kwargs,
                provider=provider,
            )
        finally:
            await provider.aclose()

    return await _run_with_ordered_failover(config, _invoke_isolated)


async def stream(
    prompt: str,
    system_prompt: str = "You are a helpful assistant.",
    model: str | None = None,
    api_key: str | list[str] | None = None,
    base_url: str | None = None,
    api_version: str | None = None,
    binding: str | None = None,
    messages: list[dict[str, Any]] | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    exponential_backoff: bool = DEFAULT_EXPONENTIAL_BACKOFF,
    allow_image_fallback: bool | None = None,
    outcome: StreamOutcome | None = None,
    **kwargs: Any,
) -> AsyncGenerator[str, None]:
    """Stream a completion as text chunks.

    ``outcome``, when given, is filled with the provider's terminal reason and
    usage once the stream ends. A caller that parses the streamed text needs it
    to tell a complete response from one cut off at ``max_tokens`` (#1545).
    """
    caller_extra_headers = kwargs.pop("extra_headers", None)
    caller_network = kwargs.pop("llm_network", None)
    reasoning_effort = kwargs.pop("reasoning_effort", None)
    fallback_configs = kwargs.pop("fallback_configs", None)
    image_data = kwargs.pop("image_data", None)
    image_mime_type = kwargs.pop("image_mime_type", "image/png")
    image_filename = kwargs.pop("image_filename", "image.png")
    stream_coalesce_chars = _coerce_stream_coalesce_chars(
        kwargs.pop("stream_coalesce_chars", DEFAULT_STREAM_COALESCE_CHARS)
    )
    stream_coalesce_seconds = _coerce_stream_coalesce_seconds(
        kwargs.pop("stream_coalesce_seconds", DEFAULT_STREAM_COALESCE_SECONDS)
    )

    config, provider_spec = _resolve_call_config(
        model=model,
        api_key=api_key,
        base_url=base_url,
        api_version=api_version,
        binding=binding,
        extra_headers=caller_extra_headers,
        llm_network=caller_network,
        reasoning_effort=reasoning_effort,
        fallback_configs=fallback_configs,
    )
    from deeptutor.services.model_router.runtime import run_routed

    original_config = config
    original_spec = provider_spec
    active_config = config

    queue: asyncio.Queue[str | BaseException | None] = asyncio.Queue()
    saw_output = False
    saw_content = False
    in_think_block = False

    async def _on_reasoning_delta(chunk: str) -> None:
        nonlocal saw_output, in_think_block
        if not chunk:
            return
        saw_output = True
        if not in_think_block:
            in_think_block = True
            await queue.put("<think>")
        await queue.put(chunk)

    async def _on_content_delta(chunk: str) -> None:
        nonlocal saw_output, saw_content, in_think_block
        if not chunk:
            return
        saw_output = True
        saw_content = True
        if in_think_block:
            in_think_block = False
            await queue.put("</think>")
        await queue.put(chunk)

    async def _runner() -> None:
        nonlocal saw_output, in_think_block, active_config
        try:

            async def invoke(routed_config: LLMConfig):
                async def _invoke_candidate(candidate: LLMConfig, is_last_candidate: bool):
                    nonlocal active_config
                    active_config = candidate
                    cand_spec = (
                        original_spec
                        if candidate is original_config
                        else _resolve_provider_spec(
                            binding=candidate.provider_name or candidate.binding,
                            model=candidate.model,
                            api_key=candidate.api_key,
                            base_url=candidate.effective_url or candidate.base_url,
                            fallback=candidate.provider_name or candidate.binding,
                        )
                    )
                    provider = get_runtime_provider(candidate)
                    capability_binding = _capability_binding(candidate, cand_spec)
                    request_messages = _build_messages(prompt, system_prompt, messages)
                    request_messages = _apply_inline_image_data(
                        request_messages,
                        binding=capability_binding,
                        model=candidate.model,
                        image_data=image_data,
                        image_mime_type=str(image_mime_type or "image/png"),
                        image_filename=str(image_filename or "image.png"),
                    )
                    retry_delays = (
                        _build_retry_delays(max_retries, retry_delay, exponential_backoff)
                        if is_last_candidate
                        else ()
                    )
                    extra_kwargs = _sanitize_call_kwargs(
                        binding=capability_binding,
                        model=candidate.model,
                        kwargs=kwargs,
                        base_url=candidate.effective_url or candidate.base_url,
                        capabilities=getattr(candidate, "capabilities", None),
                    )
                    image_fallback_enabled = (
                        not supports_vision(capability_binding, candidate.model)
                        if allow_image_fallback is None
                        else allow_image_fallback
                    )

                    with call_attribution_scope(**attribution_for_config(candidate)):
                        response = await provider.chat_stream_with_retry(
                            messages=request_messages,
                            model=candidate.model,
                            reasoning_effort=candidate.reasoning_effort,
                            on_content_delta=_on_content_delta,
                            on_reasoning_delta=_on_reasoning_delta,
                            retry_delays=retry_delays,
                            allow_image_fallback=image_fallback_enabled,
                            **extra_kwargs,
                        )
                    if (
                        response.finish_reason == "error"
                        and not saw_output
                        and not (getattr(response, "provider_specific_fields", None) or {}).get(
                            "stream_opened"
                        )
                    ):
                        raise map_response_error(response, provider=candidate.provider_name)
                    return response

                return await _run_with_ordered_failover(
                    routed_config,
                    _invoke_candidate,
                    output_started=lambda: saw_output,
                    on_active_config=lambda cfg: None,
                )

            response = await run_routed(
                original_config,
                invoke,
                interactive=True,
                require_vision=bool(image_data),
                output_started=lambda: saw_output,
            )
            if outcome is not None:
                outcome.finish_reason = str(response.finish_reason or "")
                outcome.has_tool_calls = bool(getattr(response, "tool_calls", ()))
                outcome.usage = dict(response.usage or {})
                outcome.reported_model = getattr(response, "reported_model", None)
            if in_think_block:
                in_think_block = False
                await queue.put("</think>")
            # Some providers synthesize a final response only after the stream.
            # Do not replay reasoning_content as user-visible answer text, and
            # never surface an error-shaped response's operator message as if
            # the model had written it: that case is raised below instead.
            failed_stream = response.finish_reason in {
                "error", "failed", "aborted", "cancelled", "canceled", "interrupted", "", None,
            }
            if (
                not failed_stream
                and not saw_content
                and response.content
                and response.content != response.reasoning_content
            ):
                saw_output = True
                await queue.put(response.content)
            if failed_stream:
                failure = map_response_error(
                    response, provider=active_config.provider_name,
                    interrupted=response.finish_reason != "error" or saw_content,
                )
                if saw_output or getattr(failure, "stream_opened", False):
                    failure.partial_response = True
                    failure.retryable = False
                await queue.put(failure)
        except Exception as exc:
            await queue.put(map_error(exc, provider=active_config.provider_name))
        finally:
            await queue.put(None)

    task = asyncio.create_task(_runner())
    try:
        sent_first_text_chunk = False
        buffered_chunks: list[str] = []
        buffered_chars = 0

        def _flush_buffer() -> str:
            nonlocal buffered_chars
            text = "".join(buffered_chunks)
            buffered_chunks.clear()
            buffered_chars = 0
            return text

        async def _queue_get(timeout: float | None = None) -> str | BaseException | None:
            if timeout is None:
                return await queue.get()
            return await asyncio.wait_for(queue.get(), timeout=timeout)

        while True:
            item = await queue.get()
            if item is None:
                if buffered_chunks:
                    yield _flush_buffer()
                break
            if isinstance(item, BaseException):
                if buffered_chunks:
                    yield _flush_buffer()
                raise item
            if item in STREAM_CONTROL_TOKENS or stream_coalesce_seconds <= 0:
                if buffered_chunks:
                    yield _flush_buffer()
                yield item
                continue
            if not sent_first_text_chunk:
                sent_first_text_chunk = True
                yield item
                continue
            buffered_chunks.append(item)
            buffered_chars += len(item)
            deadline = asyncio.get_running_loop().time() + stream_coalesce_seconds
            while buffered_chunks and buffered_chars < stream_coalesce_chars:
                timeout = deadline - asyncio.get_running_loop().time()
                if timeout <= 0:
                    break
                try:
                    next_item = await _queue_get(timeout)
                except asyncio.TimeoutError:
                    break
                if next_item is None:
                    if buffered_chunks:
                        yield _flush_buffer()
                    await task
                    return
                if isinstance(next_item, BaseException):
                    if buffered_chunks:
                        yield _flush_buffer()
                    raise next_item
                if next_item in STREAM_CONTROL_TOKENS:
                    if buffered_chunks:
                        yield _flush_buffer()
                    yield next_item
                    break
                buffered_chunks.append(next_item)
                buffered_chars += len(next_item)
            if buffered_chunks:
                yield _flush_buffer()
        await task
    finally:
        if not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


async def fetch_models(
    binding: str,
    base_url: str = "",
    api_key: str | None = None,
    api_format: str = "auto",
    llm_network: dict[str, str] | None = None,
) -> list[str]:
    from deeptutor.services.model_network import validate_model_network_backend

    validate_model_network_backend(binding, api_format, llm_network)
    from deeptutor.services.provider_registry import require_supported_binding

    require_supported_binding(binding)
    if is_local_llm_server(base_url):
        from . import local_provider

        return await local_provider.fetch_models(base_url, api_key)

    from . import cloud_provider

    return await cloud_provider.fetch_models(
        base_url, api_key, binding, api_format=api_format, llm_network=llm_network,
    )


def _build_api_provider_presets() -> dict[str, ApiProviderPreset]:
    presets: dict[str, ApiProviderPreset] = {}
    for spec in PROVIDERS:
        if spec.is_local:
            continue
        presets[spec.name] = {
            "name": spec.label,
            "base_url": spec.default_api_base,
            "requires_key": not spec.is_oauth,
            "models": [],
            "binding": spec.name,
        }
    return presets


def _build_local_provider_presets() -> dict[str, LocalProviderPreset]:
    presets: dict[str, LocalProviderPreset] = {}
    for spec in PROVIDERS:
        if not spec.is_local:
            continue
        presets[spec.name] = {
            "name": spec.label,
            "base_url": spec.default_api_base,
            "requires_key": False,
            "default_key": "sk-no-key-required",
            "binding": spec.name,
        }
    return presets


API_PROVIDER_PRESETS: dict[str, ApiProviderPreset] = _build_api_provider_presets()
LOCAL_PROVIDER_PRESETS: dict[str, LocalProviderPreset] = _build_local_provider_presets()


def get_provider_presets() -> ProviderPresetBundle:
    return {
        "api": API_PROVIDER_PRESETS,
        "local": LOCAL_PROVIDER_PRESETS,
    }


__all__ = [
    "complete",
    "stream",
    "fetch_models",
    "get_provider_presets",
    "API_PROVIDER_PRESETS",
    "LOCAL_PROVIDER_PRESETS",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_RETRY_DELAY",
    "DEFAULT_EXPONENTIAL_BACKOFF",
    "LLMFactory",
    "ProviderFailoverCoordinator",
    "get_failover_coordinator",
    "reset_failover_state",
    "is_failover_eligible_error",
]


class LLMFactory:
    """Compatibility factory for legacy integrations."""

    @staticmethod
    def get_provider(config: LLMConfig):
        return get_runtime_provider(config)
