"""Runtime helpers for request-scoped model selection."""

from __future__ import annotations

from contextvars import Token
from dataclasses import dataclass
from typing import Any

from deeptutor.services.config.provider_runtime import ResolvedLLMConfig, resolve_llm_runtime_config
from deeptutor.services.llm import config as llm_config_module
from deeptutor.services.llm.attribution import (
    attribution_for_config,
    reset_call_attribution,
    set_call_attribution,
)
from deeptutor.services.llm.config import LLMConfig


def llm_config_from_resolved(resolved: ResolvedLLMConfig) -> LLMConfig:
    """Convert provider-runtime output into the LLM service config shape."""
    raw_fallbacks = getattr(resolved, "fallback_configs", ()) or ()
    fallbacks = tuple(
        llm_config_from_resolved(item)
        for item in raw_fallbacks
        if getattr(item, "model", None)
    )
    return LLMConfig(
        model=resolved.model,
        linked_provider_id=getattr(resolved, "linked_provider_id", None),
        profile_id=getattr(resolved, "profile_id", None),
        model_id=getattr(resolved, "model_id", None),
        service_name=getattr(resolved, "service_name", None),
        selection_origin=getattr(resolved, "selection_origin", None),
        api_key=resolved.api_key,
        base_url=resolved.base_url,
        effective_url=resolved.effective_url,
        binding=resolved.binding,
        provider_name=resolved.provider_name,
        provider_mode=resolved.provider_mode,
        api_version=resolved.api_version,
        extra_headers=resolved.extra_headers,
        llm_network=resolved.llm_network,
        wire_api=resolved.wire_api,
        api_format=resolved.api_format,
        reasoning_effort=resolved.reasoning_effort,
        context_window=resolved.context_window,
        capabilities=dict(getattr(resolved, "capabilities", None) or {}) or None,
        fallback_configs=fallbacks,
    )


def resolve_llm_config_for_selection(selection: Any) -> LLMConfig:
    """Resolve the LLM config for a chat/session selection reference."""
    if selection is None:
        return llm_config_module.get_llm_config()
    return llm_config_from_resolved(resolve_llm_runtime_config(llm_selection=selection))


@dataclass(frozen=True)
class LLMSelectionScopeToken:
    config_token: Token[LLMConfig | None]
    attribution_token: Token


def activate_llm_selection(selection: Any) -> tuple[LLMConfig, LLMSelectionScopeToken]:
    """Resolve and install a scoped LLM config for the current async context."""
    config = resolve_llm_config_for_selection(selection)
    token = llm_config_module.set_scoped_llm_config(config)
    attribution = attribution_for_config(config)
    if selection is not None:
        attribution.update(selection_origin="explicit_selection", fallback_reason=None)
    attribution_token = set_call_attribution(**attribution)
    return config, LLMSelectionScopeToken(token, attribution_token)


def reset_llm_selection(token: LLMSelectionScopeToken | Token[LLMConfig | None] | None) -> None:
    if isinstance(token, LLMSelectionScopeToken):
        try:
            llm_config_module.reset_scoped_llm_config(token.config_token)
        finally:
            reset_call_attribution(token.attribution_token)
    elif token is not None:
        llm_config_module.reset_scoped_llm_config(token)


__all__ = [
    "activate_llm_selection",
    "llm_config_from_resolved",
    "reset_llm_selection",
    "resolve_llm_config_for_selection",
]
