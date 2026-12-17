"""
Provider Capabilities
=====================

Centralized configuration for LLM provider capabilities.
This replaces scattered hardcoded checks throughout the codebase.

Usage:
    from deeptutor.services.llm.capabilities import get_capability, supports_response_format

    # Check if a provider supports response_format
    if supports_response_format(binding, model):
        kwargs["response_format"] = {"type": "json_object"}

    # Generic capability check
    if get_capability(binding, "streaming", default=True):
        # use streaming
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import threading

# Provider capabilities configuration
# Keys are binding names (lowercase), values are capability dictionaries
PROVIDER_CAPABILITIES: dict[str, dict[str, object]] = {
    # OpenAI and OpenAI-compatible providers
    "openai": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "system_in_messages": True,  # System prompt goes in messages array
        "newer_models_use_max_completion_tokens": True,
    },
    # Custom / user-defined OpenAI-compatible endpoints
    "custom": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,  # Most OpenAI-compat endpoints support function calling
        "supports_vision": False,  # Per-model; set True via MODEL_OVERRIDES
        "vision_url_supported": True,
        "system_in_messages": True,
        "has_thinking_tags": False,  # Per-model; MODEL_OVERRIDES handles qwen/deepseek etc.
    },
    "azure_openai": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "system_in_messages": True,
        "newer_models_use_max_completion_tokens": True,
        "requires_api_version": True,
    },
    # Anthropic
    "anthropic": {
        "supports_response_format": False,  # Anthropic uses different format
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "vision_url_supported": False,  # Our adapter only emits base64 image source
        "system_in_messages": False,  # System is a separate parameter
        "has_thinking_tags": False,
    },
    "claude": {  # Alias for anthropic
        "supports_response_format": False,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "vision_url_supported": False,
        "system_in_messages": False,
        "has_thinking_tags": False,
    },
    "custom_anthropic": {
        "supports_response_format": False,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "vision_url_supported": False,
        "system_in_messages": False,
        "has_thinking_tags": False,
    },
    "minimax_anthropic": {
        "supports_response_format": False,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "vision_url_supported": False,
        "system_in_messages": False,
        "has_thinking_tags": False,
    },
    # DeepSeek
    "deepseek": {
        "supports_response_format": False,  # DeepSeek doesn't support strict JSON schema yet
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": False,
        "system_in_messages": True,
        "has_thinking_tags": True,  # DeepSeek reasoner has thinking tags
    },
    # SiliconFlow exposes OpenAI-compatible chat completions for hosted models
    # such as DeepSeek and Qwen; model-specific overrides below still govern
    # response_format, thinking tags, and vision.
    "siliconflow": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": False,
        "vision_url_supported": True,
        "system_in_messages": True,
        "has_thinking_tags": False,
    },
    # VolcEngine Ark (Doubao) and BytePlus — OpenAI-compatible gateways that
    # host natively multimodal models (Doubao-Vision). ``supports_vision`` is
    # the Stage-2 fallback hint (see ``multimodal.py``), not a pre-flight gate:
    # marking these True means a transient failure never causes images to be
    # silently dropped. The Ark API expects inline base64 image data, so
    # url-only attachments are resolved to bytes before sending.
    "volcengine": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "vision_url_supported": False,
        "system_in_messages": True,
    },
    "byteplus": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "vision_url_supported": False,
        "system_in_messages": True,
    },
    # OpenRouter (aggregator, generally OpenAI-compatible)
    "openrouter": {
        "supports_response_format": True,  # Depends on underlying model
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,  # Depends on underlying model
        "system_in_messages": True,
    },
    # Groq (fast inference)
    "groq": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "system_in_messages": True,
    },
    # Together AI
    "together": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "system_in_messages": True,
    },
    "together_ai": {  # Alias
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "system_in_messages": True,
    },
    # Mistral
    "mistral": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "system_in_messages": True,
    },
    # xAI Grok: the OpenAI-compatible endpoint supports tools, structured
    # output and image input across the current Grok families.
    "xai": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": True,
        "system_in_messages": True,
        "has_thinking_tags": False,
    },
    # DashScope / Alibaba Cloud (Qwen family)
    # Uses OpenAI-compatible API with native function calling support.
    "dashscope": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": False,  # Per-model; set True via MODEL_OVERRIDES
        "system_in_messages": True,
        "has_thinking_tags": True,  # Qwen reasoner models emit <think/> tags
    },
    # Moonshot / Kimi — vision is per-model (see MODEL_OVERRIDES below).
    # Per the official docs the image input must be base64-encoded inline; URL
    # form is rejected. We therefore force the multimodal layer to resolve any
    # url-only attachment to bytes before sending.
    "moonshot": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": False,
        "vision_url_supported": False,
        "system_in_messages": True,
    },
    # MiniMax's OpenAI-compatible endpoint supports Chat Completions tools /
    # function calling for M-series text models. Response-format support is
    # still disabled by the model override below.
    "minimax": {
        "supports_response_format": False,
        "supports_streaming": True,
        "supports_tools": True,
        "supports_vision": False,
        "system_in_messages": True,
    },
    # Local providers (generally OpenAI-compatible)
    "ollama": {
        "supports_response_format": True,  # Ollama supports JSON mode
        "supports_streaming": True,
        "supports_tools": False,  # Limited tool support
        "supports_vision": False,  # Depends on model; set True via model overrides
        "system_in_messages": True,
    },
    "lm_studio": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": False,
        "supports_vision": False,
        "system_in_messages": True,
    },
    "vllm": {
        "supports_response_format": True,
        "supports_streaming": True,
        "supports_tools": False,
        "supports_vision": False,
        "system_in_messages": True,
    },
    "llama_cpp": {
        "supports_response_format": True,  # llama.cpp server supports JSON grammar
        "supports_streaming": True,
        "supports_tools": False,
        "supports_vision": False,
        "system_in_messages": True,
    },
}

# Default capabilities for unknown providers (assume OpenAI-compatible)
DEFAULT_CAPABILITIES: dict[str, object] = {
    "supports_response_format": True,
    "supports_streaming": True,
    "supports_tools": False,
    "supports_vision": False,
    "vision_url_supported": True,  # Most OpenAI-compat providers accept image_url URLs
    "system_in_messages": True,
    "has_thinking_tags": False,
    "forced_temperature": None,  # None means no forced value, use requested temperature
}

# Exact model IDs with image input on the named binding's API.
_VISION_MODELS_BY_BINDING: dict[str, set[str]] = {
    # https://platform.minimax.io/docs/api-reference/text-openai-api
    "minimax": {"minimax-m3", "minimax-m3.1-flash", "minimax-m4"},
}

# Model-specific overrides
# Format: {model_pattern: {capability: value}}
# Patterns are matched with case-insensitive startswith
MODEL_OVERRIDES: dict[str, dict[str, object]] = {
    # Current native vision model, including the SiliconFlow catalog ID.
    # Keep V4/Pro/R1 text-only defaults unchanged. Explicit user overrides win.
    # https://www.siliconflow.cn/models (verified 2026-11-03)
    "deepseek-ai/deepseek-v4.1-flash": {"supports_vision": True},
    "deepseek-v4.1-flash": {"supports_vision": True},
    "deepseek": {
        "supports_response_format": False,
        "has_thinking_tags": True,
        "supports_vision": False,
    },
    "deepseek-reasoner": {
        "supports_response_format": False,
        "has_thinking_tags": True,
        "supports_vision": False,
    },
    # Qwen text models often share the same provider/gateway as Qwen-VL.
    # Keep thinking-tag handling broad, but only mark explicit VL/vision model
    # names as image-capable so RAG image indexing can fail closed.
    # Qwen3.8-Max is natively multimodal despite not using the historical
    # ``-vl`` suffix. Keep this override narrow so other Qwen text models remain
    # fail-closed.
    # https://help.aliyun.com/zh/model-studio/vision-model
    "qwen3.8-max": {"supports_vision": True},
    "qwen/qwen2.5-vl": {"has_thinking_tags": True, "supports_vision": True},
    "qwen/qwen3-vl": {"has_thinking_tags": True, "supports_vision": True},
    "qwen/qwen2-vl": {"has_thinking_tags": True, "supports_vision": True},
    "qwen/qwen-vl": {"has_thinking_tags": True, "supports_vision": True},
    "qwen2.5-vl": {"has_thinking_tags": True, "supports_vision": True},
    "qwen3-vl": {"has_thinking_tags": True, "supports_vision": True},
    "qwen2-vl": {"has_thinking_tags": True, "supports_vision": True},
    "qwen-vl": {"has_thinking_tags": True, "supports_vision": True},
    "qwen": {
        "has_thinking_tags": True,
        "supports_vision": False,
    },
    "qwq": {
        "has_thinking_tags": True,
        "supports_vision": False,
    },
    "minimax": {
        "supports_response_format": False,
    },
    # NOTE: supports_response_format and system_in_messages are binding-level
    # capabilities, NOT model-level. When using OpenRouter or other OpenAI-compatible
    # proxies (binding="openai"), they handle response_format translation and expect
    # system prompts in messages. The native Anthropic limitations are already
    # handled by PROVIDER_CAPABILITIES["anthropic"] / ["claude"] above.
    # Only model-intrinsic capabilities (like has_thinking_tags) belong here.
    # Reasoning models - only support temperature=1.0
    # See: https://github.com/HKUDS/DeepTutor/issues/141
    "gpt-5": {
        "forced_temperature": 1.0,
    },
    "o1": {
        "forced_temperature": 1.0,
    },
    "o3": {
        "forced_temperature": 1.0,
    },
    # Vision-capable model families
    "gpt-4o": {"supports_vision": True},
    "gpt-4-turbo": {"supports_vision": True},
    "gpt-4-vision": {"supports_vision": True},
    # Anthropic moved to `claude-<family>-<version>` after Claude 3, so no model id
    # begins with "claude-4" and that prefix matched nothing. Every Claude model from
    # 3 onward is multimodal, so match the vendor prefix rather than enumerating
    # versions that go stale. A future text-only model can be excluded by adding a
    # longer, more specific key (longest prefix wins in get_capability).
    "claude-": {"supports_vision": True},
    "gemini": {"supports_vision": True},
    "gemma3-1b": {"supports_vision": False, "supports_response_format": False},
    "gemma3:1b": {"supports_vision": False, "supports_response_format": False},
    "gemma-3-1b": {"supports_vision": False, "supports_response_format": False},
    "gemma-3:1b": {"supports_vision": False, "supports_response_format": False},
    "gemma3": {"supports_vision": True, "supports_response_format": False},
    "gemma-3": {"supports_vision": True, "supports_response_format": False},
    "gemma": {"supports_vision": False, "supports_response_format": False},
    "llava": {"supports_vision": True},
    "bakllava": {"supports_vision": True},
    "moondream": {"supports_vision": True},
    "minicpm-v": {"supports_vision": True},
    "lucern-vl": {"supports_vision": True},
    "gpt-3.5": {"supports_vision": False},
    # Moonshot / Kimi vision models
    # https://platform.kimi.com/docs/guide/use-kimi-vision-model
    "moonshot-v1-8k-vision": {"supports_vision": True},
    "moonshot-v1-32k-vision": {"supports_vision": True},
    "moonshot-v1-128k-vision": {"supports_vision": True},
    "kimi-k2.5": {"supports_vision": True},
    "kimi-k2.6": {"supports_vision": True},
    "kimi-k3": {"supports_vision": True},
}


# Per-model overrides typed by the user in Settings > Models, keyed by the
# catalog's user-facing names and translated to capability names here so the
# rest of this module keeps one vocabulary. The table is replaced wholesale on
# every catalog resolution, so an override removed in Settings stops applying
# without a restart. Lookup is by model id first because the runtime often
# asks under a *normalized* binding (an Anthropic-format custom endpoint is
# asked about as ``anthropic``) while the catalog stores the vendor binding.
CATALOG_CAPABILITY_FIELDS: dict[str, str] = {
    "tools": "supports_tools",
    "vision": "supports_vision",
    "json_output": "supports_response_format",
    "reasoning": "has_reasoning",
}
_CATALOG_OVERRIDES: dict[str, dict[str, dict[str, bool]]] = {}
_catalog_overrides_lock = threading.Lock()
_UI_EFFECTIVE_CAPABILITY_FIELDS: tuple[tuple[str, str], ...] = (
    ("tools", "supports_tools"),
    ("vision", "supports_vision"),
    ("json_output", "supports_response_format"),
)


def set_catalog_capability_overrides(
    entries: Iterable[tuple[str, str, Mapping[str, bool]]],
) -> None:
    """Replace the user-declared overrides with ``(binding, model, caps)`` rows."""
    table: dict[str, dict[str, dict[str, bool]]] = {}
    for binding, model, overrides in entries:
        model_key = (model or "").strip().lower()
        if not model_key:
            continue
        caps = {
            CATALOG_CAPABILITY_FIELDS[key]: bool(value)
            for key, value in overrides.items()
            if key in CATALOG_CAPABILITY_FIELDS and isinstance(value, bool)
        }
        if caps:
            table.setdefault(model_key, {})[(binding or "").strip().lower()] = caps
    with _catalog_overrides_lock:
        _CATALOG_OVERRIDES.clear()
        _CATALOG_OVERRIDES.update(table)


def catalog_capability_override(
    binding: str | None,
    model: str | None,
    capability: str,
) -> bool | None:
    """The user's explicit answer for *capability*, or ``None`` when unset."""
    model_key = (model or "").strip().lower()
    if not model_key:
        return None
    with _catalog_overrides_lock:
        by_binding = _CATALOG_OVERRIDES.get(model_key)
        if not by_binding:
            return None
        caps = by_binding.get((binding or "").strip().lower()) or next(iter(by_binding.values()))
        value = caps.get(capability)
    return value if isinstance(value, bool) else None


def effective_capabilities(binding: str | None, model: str | None) -> dict[str, bool]:
    """What the built-in tables say for *binding*/*model*, ignoring overrides.

    The settings UI shows these as the value "Auto" currently resolves to.
    """
    resolved_binding = binding or "openai"
    return {
        "tools": _static_supports_tools(resolved_binding, model),
        "vision": bool(_static_capability(resolved_binding, "supports_vision", model, default=False)),
        "json_output": _static_supports_response_format(resolved_binding, model),
    }


def get_capability(
    binding: str,
    capability: str,
    model: str | None = None,
    default: object = None,
) -> object:
    """
    Get a capability value for a provider/model combination.

    Checks in order:
    0. Explicit per-model overrides from the model catalog
    1. Model-specific overrides (matched by prefix)
    2. Provider/binding capabilities
    3. Default capabilities for unknown providers
    4. Explicit default value

    Args:
        binding: Provider binding name (e.g., "openai", "anthropic", "deepseek")
        capability: Capability name (e.g., "supports_response_format")
        model: Optional model name for model-specific overrides
        default: Default value if capability is not defined

    Returns:
        Capability value or default
    """
    declared = catalog_capability_override(binding, model, capability)
    if declared is not None:
        return declared
    return _static_capability(binding, capability, model, default)


def _static_capability(
    binding: str,
    capability: str,
    model: str | None = None,
    default: object = None,
) -> object:
    binding_lower = (binding or "openai").lower()

    # 1. Check model-specific overrides first (full normalized id, then vendor-stripped leaf)
    if model:
        # Google's model list returns resource names ("models/gemini-2.5-flash")
        # while every MODEL_OVERRIDES key is a bare id, so a catalog-supplied id
        # missed each vendor rule and fell through to the binding default. The
        # embedding layer already strips this prefix (see embedding_endpoint.py
        # and embedding/adapters/gemini.py); match the same normalized form here
        # so "Vision: Auto" resolves identically for both spellings (#1579).
        model_lower = model.strip().lower().removeprefix("models/")
        if capability == "supports_vision" and model_lower in _VISION_MODELS_BY_BINDING.get(
            binding_lower, ()
        ):
            return True
        leaf_lower = model_lower.rsplit("/", 1)[-1] if "/" in model_lower else ""
        # Select the longest matching pattern across (model_lower, leaf_lower),
        # breaking length ties in favor of model_lower.
        candidates = [model_lower] + ([leaf_lower] if leaf_lower else [])
        best_match: tuple[int, int, object] | None = None
        for rank, candidate in enumerate(candidates):
            for pattern, overrides in MODEL_OVERRIDES.items():
                if capability in overrides and candidate.startswith(pattern):
                    score = (len(pattern), -rank)
                    if best_match is None or score > best_match[:2]:
                        best_match = (score[0], score[1], overrides[capability])
        if best_match is not None:
            return best_match[2]

    # 2. Check provider capabilities
    provider_caps = PROVIDER_CAPABILITIES.get(binding_lower, {})
    if capability in provider_caps:
        return provider_caps[capability]

    # 3. Check default capabilities for unknown providers
    if capability in DEFAULT_CAPABILITIES:
        return DEFAULT_CAPABILITIES[capability]

    # 4. Return explicit default
    return default


# Runtime cache for response_format incompatibilities discovered at request time.
# Keyed by (binding_lower, base_url_norm, model_lower) -> set[mode], where
# mode is e.g. "json_object", "json_schema", "ollama_format_schema", "llama_cpp_gbnf".
# Populated when a provider rejects one mode (e.g. LM Studio rejecting "json_object"
# for Gemma/Qwen while still supporting "json_schema").
_RUNTIME_DISABLED_RESPONSE_FORMAT: dict[tuple[str, str, str], set[str]] = {}
_runtime_rf_lock = threading.Lock()


def _normalize_base_url(base_url: str | None) -> str:
    return (base_url or "").strip().rstrip("/").lower()


def disable_response_format_at_runtime(
    binding: str | None,
    model: str | None,
    *,
    mode: str = "json_object",
    base_url: str | None = None,
) -> None:
    """Mark *(binding, base_url, model)* as not supporting *mode* ``response_format``.

    Subsequent calls to :func:`supports_response_format` for the same mode
    will return ``False`` without affecting other modes (e.g. ``json_schema``).
    """
    if not binding or not model:
        return
    mode_key = (mode or "json_object").strip().lower()
    key = (binding.strip().lower(), _normalize_base_url(base_url), model.strip().lower())
    with _runtime_rf_lock:
        _RUNTIME_DISABLED_RESPONSE_FORMAT.setdefault(key, set()).add(mode_key)


def is_response_format_disabled_at_runtime(
    binding: str | None,
    model: str | None,
    *,
    mode: str | None = None,
    base_url: str | None = None,
) -> bool:
    """Return True if *(binding, model)* was disabled for *mode* (default ``"json_object"``)."""
    if not binding or not model:
        return False
    b = binding.strip().lower()
    u = _normalize_base_url(base_url)
    m = model.strip().lower()
    target_mode = (mode or "json_object").strip().lower()
    with _runtime_rf_lock:
        if u:
            modes = set(_RUNTIME_DISABLED_RESPONSE_FORMAT.get((b, u, m), ()))
            modes.update(_RUNTIME_DISABLED_RESPONSE_FORMAT.get((b, "", m), ()))
            return target_mode in modes
        return any(
            kb == b and km == m and target_mode in modes
            for (kb, _ku, km), modes in _RUNTIME_DISABLED_RESPONSE_FORMAT.items()
        )


# Runtime cache for providers that refuse to be told *which* tool to call.
# Keyed by (binding_lower, model_lower), populated when a request naming a
# function is rejected (DeepSeek V4 with thinking: "Thinking mode does not
# support this tool_choice"). Recorded so the next forced round asks for
# ``"required"`` up front instead of paying for a failed request first.
_RUNTIME_DISABLED_FORCED_TOOL_CHOICE: set[tuple[str, str]] = set()


def disable_forced_tool_choice_at_runtime(binding: str | None, model: str | None) -> None:
    """Mark a (binding, model) pair as unable to have one tool forced."""
    if not binding or not model:
        return
    _RUNTIME_DISABLED_FORCED_TOOL_CHOICE.add((binding.lower(), model.lower()))


def is_forced_tool_choice_disabled_at_runtime(
    binding: str | None,
    model: str | None,
) -> bool:
    """Whether this pair was recorded by :func:`disable_forced_tool_choice_at_runtime`."""
    if not binding or not model:
        return False
    return (binding.lower(), model.lower()) in _RUNTIME_DISABLED_FORCED_TOOL_CHOICE


def _is_local_target(binding: str | None, base_url: str | None = None) -> bool:
    b_low = (binding or "").strip().lower()
    if b_low in LOCAL_TOOL_CAPABLE_BINDINGS:
        return True
    if base_url:
        from deeptutor.services.llm.utils import is_local_llm_server

        return is_local_llm_server(base_url)
    return False


def _static_supports_response_format(
    binding: str,
    model: str | None = None,
    *,
    mode: str | None = None,
    base_url: str | None = None,
) -> bool:
    b_low = (binding or "").strip().lower()
    mode_norm = (mode or "").strip().lower() if mode else None
    if _is_local_target(binding, base_url):
        provider_caps = PROVIDER_CAPABILITIES.get(b_low)
        if provider_caps and provider_caps.get("supports_response_format") is False:
            return False
        if b_low == "lm_studio" and mode_norm in (None, "json_object"):
            return bool(_static_capability(binding, "supports_response_format", model, default=True))
        return True
    return bool(_static_capability(binding, "supports_response_format", model, default=True))


def supports_response_format(
    binding: str,
    model: str | None = None,
    *,
    mode: str | None = None,
    base_url: str | None = None,
) -> bool:
    """
    Check if the provider/model supports response_format parameter.

    This is a convenience function for the most common capability check.
    A runtime override (set via :func:`disable_response_format_at_runtime`)
    always wins over static capability configuration.

    Args:
        binding: Provider binding name
        model: Optional model name for model-specific overrides
        mode: Optional response_format mode (e.g., ``"json_object"``, ``"json_schema"``)
        base_url: Optional endpoint URL to detect loopback custom local servers

    Returns:
        True if response_format is supported
    """
    if is_response_format_disabled_at_runtime(binding, model, mode=mode, base_url=base_url):
        return False
    declared = catalog_capability_override(binding, model, "supports_response_format")
    if declared is not None:
        return declared
    return _static_supports_response_format(binding, model, mode=mode, base_url=base_url)


def supports_streaming(binding: str, model: str | None = None) -> bool:
    """
    Check if the provider/model supports streaming responses.

    Args:
        binding: Provider binding name
        model: Optional model name

    Returns:
        True if streaming is supported
    """
    value = get_capability(binding, "supports_streaming", model, default=True)
    return bool(value)


def system_in_messages(binding: str, model: str | None = None) -> bool:
    """
    Check if system prompt should be in messages array (OpenAI style)
    or as a separate parameter (Anthropic style).

    Args:
        binding: Provider binding name
        model: Optional model name

    Returns:
        True if system prompt goes in messages array
    """
    value = get_capability(binding, "system_in_messages", model, default=True)
    return bool(value)


def has_thinking_tags(binding: str, model: str | None = None) -> bool:
    """
    Check if the model output may contain thinking tags (<think>...</think>).

    Args:
        binding: Provider binding name
        model: Optional model name

    Returns:
        True if thinking tags should be filtered
    """
    value = get_capability(binding, "has_thinking_tags", model, default=False)
    return bool(value)


LOCAL_TOOL_CAPABLE_BINDINGS: frozenset[str] = frozenset(
    {"ollama", "lm_studio", "vllm", "llama_cpp", "lemonade", "ovms"}
)

# Modern local open-weight model families with reliable native tool-calling
# support on Ollama, LM Studio, vLLM, and llama.cpp (WP-11).
LOCAL_TOOL_CAPABLE_MODEL_PREFIXES: tuple[str, ...] = (
    "qwen2.5",
    "qwen3",
    "qwq",
    "llama3.1",
    "llama3.2",
    "llama3.3",
    "llama-3.1",
    "llama-3.2",
    "llama-3.3",
    "llama4",
    "llama-4",
    "mistral",
    "mixtral",
    "ministral",
    "deepseek-r1",
    "deepseek-v3",
    "deepseek-v4",
    "gemma3",
    "gemma-3",
    "gemma4",
    "gemma-4",
    "glm-4",
    "glm4",
    "phi4",
    "phi-4",
    "command-r",
    "gpt-oss",
    "hermes3",
    "granite3",
    "lucern-tutor",
    "lucern-vl",
)


def is_local_tool_capable_model(model: str | None) -> bool:
    """Return True if *model* belongs to a modern local family with native tool support."""
    if not model:
        return False
    normalized = model.strip().lower()
    if not normalized:
        return False
    leaf = normalized.split("/")[-1]
    base = leaf.split(":", 1)[0]
    return any(
        base.startswith(prefix) or leaf.startswith(prefix)
        for prefix in LOCAL_TOOL_CAPABLE_MODEL_PREFIXES
    )


def _static_supports_tools(binding: str, model: str | None = None) -> bool:
    value = _static_capability(binding, "supports_tools", model, default=False)
    if bool(value):
        return True
    normalized_binding = (binding or "").strip().lower()
    if normalized_binding in LOCAL_TOOL_CAPABLE_BINDINGS and is_local_tool_capable_model(model):
        return True
    return False


def supports_tools(binding: str, model: str | None = None) -> bool:
    """
    Check if the provider/model supports function calling / tools.

    Args:
        binding: Provider binding name
        model: Optional model name

    Returns:
        True if tools/function calling is supported
    """
    declared = catalog_capability_override(binding, model, "supports_tools")
    if declared is not None:
        return declared
    return _static_supports_tools(binding, model)


def supports_vision(binding: str, model: str | None = None) -> bool:
    """
    Check if the provider/model supports multimodal (image) input.

    Args:
        binding: Provider binding name
        model: Optional model name for model-specific overrides

    Returns:
        True if the model can accept image content in messages
    """
    value = get_capability(binding, "supports_vision", model, default=False)
    return bool(value)


def supports_vision_declared(
    declared: object, binding: str | None, model: str | None = None
) -> bool:
    """Vision support, with a model's own declaration winning over the tables.

    Catalog capability overrides register against the provider the runtime may
    detect from ``base_url``, which is not always the profile's declared
    binding, so the declaration has to be honoured before the lookup. The
    settings picker and the save-time gate both use this rule, otherwise they
    disagree about the same model (#2037 follow-up).
    """
    if type(declared) is bool:
        return declared
    return supports_vision(binding, model)


def supports_vision_url(binding: str, model: str | None = None) -> bool:
    """Whether the provider accepts remote URL image references.

    Some providers (Moonshot, our Anthropic adapter) only accept inline
    base64-encoded image bytes. The multimodal layer consults this flag to
    decide whether url-only attachments need to be resolved to bytes before
    being forwarded.
    """
    value = get_capability(binding, "vision_url_supported", model, default=True)
    return bool(value)


def requires_api_version(binding: str, model: str | None = None) -> bool:
    """
    Check if the provider requires an API version parameter (e.g., Azure OpenAI).

    Args:
        binding: Provider binding name
        model: Optional model name

    Returns:
        True if api_version is required
    """
    value = get_capability(binding, "requires_api_version", model, default=False)
    return bool(value)


def get_effective_temperature(
    binding: str,
    model: str | None = None,
    requested_temp: float = 0.7,
) -> float:
    """
    Get the effective temperature value for a model.

    Some models (e.g., o1, o3, gpt-5) only support a fixed temperature value (1.0).
    This function returns the forced temperature if defined, otherwise the requested value.

    Args:
        binding: Provider binding name
        model: Optional model name for model-specific overrides
        requested_temp: The temperature value requested by the caller (default: 0.7)

    Returns:
        The effective temperature to use for the API call
    """
    forced_temp = get_capability(binding, "forced_temperature", model)
    if isinstance(forced_temp, (int, float)):
        return float(forced_temp)
    return requested_temp


__all__ = [
    "CATALOG_CAPABILITY_FIELDS",
    "PROVIDER_CAPABILITIES",
    "MODEL_OVERRIDES",
    "DEFAULT_CAPABILITIES",
    "catalog_capability_override",
    "effective_capabilities",
    "get_capability",
    "set_catalog_capability_overrides",
    "supports_response_format",
    "supports_streaming",
    "system_in_messages",
    "has_thinking_tags",
    "LOCAL_TOOL_CAPABLE_BINDINGS",
    "LOCAL_TOOL_CAPABLE_MODEL_PREFIXES",
    "is_local_tool_capable_model",
    "supports_tools",
    "supports_vision",
    "requires_api_version",
    "get_effective_temperature",
    "disable_response_format_at_runtime",
    "is_response_format_disabled_at_runtime",
    "disable_forced_tool_choice_at_runtime",
    "is_forced_tool_choice_disabled_at_runtime",
]
