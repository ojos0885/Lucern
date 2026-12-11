"""Factory for services-layer provider runtime objects."""

from __future__ import annotations

from deeptutor.services.llm.config import LLMConfig, get_llm_config
from deeptutor.services.llm.provider_core.base import GenerationSettings, LLMProvider
from deeptutor.services.llm.transport_pool import (
    close_pool as close_runtime_provider_pool,
)
from deeptutor.services.llm.transport_pool import (
    pool_size as runtime_provider_pool_size,
)
from deeptutor.services.llm.transport_pool import (
    pooled_model_transport,
)
from deeptutor.services.llm.transport_pool import (
    reset_pool as reset_runtime_provider_pool,
)
from deeptutor.services.provider_registry import effective_backend, find_by_name


def _build_runtime_provider(
    llm_config: LLMConfig,
    *,
    configure_env: bool = False,
) -> LLMProvider:
    """Construct one provider, importing only the selected backend SDK."""

    provider_name = llm_config.provider_name or llm_config.binding
    api_key = llm_config.get_api_key()
    spec = find_by_name(provider_name)
    backend = effective_backend(spec, llm_config.api_format)
    from deeptutor.services.model_network import validate_model_network_backend

    route = validate_model_network_backend(
        provider_name, llm_config.api_format, llm_config.llm_network
    )
    if backend == "openai_compat" and provider_name == "openai" and llm_config.api_version:
        # An OpenAI profile carrying an api_version is an Azure deployment typed
        # under the generic vendor. The agentic client has always sent those to
        # the Azure SDK; the services path must make the same call.
        backend = "azure_openai"

    if backend == "azure_openai":
        from deeptutor.services.llm.provider_core.azure_openai_provider import AzureOpenAIProvider

        provider = AzureOpenAIProvider(
            api_key=api_key,
            api_base=llm_config.effective_url or llm_config.base_url or "",
            default_model=llm_config.model,
            extra_headers=llm_config.extra_headers or None,
            api_version=llm_config.api_version,
            llm_network=route,
        )
    elif backend == "anthropic":
        from deeptutor.services.llm.provider_core.anthropic_provider import AnthropicProvider

        provider = AnthropicProvider(
            api_key=api_key or None,
            api_base=llm_config.effective_url or llm_config.base_url or None,
            default_model=llm_config.model,
            extra_headers=llm_config.extra_headers or None,
            supports_prompt_caching=bool(spec and spec.supports_prompt_caching),
            llm_network=route,
            binding=spec.name if spec else llm_config.binding,
        )
    else:
        from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider

        provider = OpenAICompatProvider(
            api_key=llm_config.api_key or None,
            api_base=llm_config.effective_url or llm_config.base_url or None,
            default_model=llm_config.model,
            extra_headers=llm_config.extra_headers or None,
            spec=spec,
            provider_name=provider_name,
            wire_api=llm_config.wire_api,
            llm_network=route,
            configure_env=configure_env,
            context_window=llm_config.context_window,
        )

    provider.generation = GenerationSettings(
        temperature=llm_config.temperature,
        max_tokens=llm_config.max_tokens,
        reasoning_effort=llm_config.reasoning_effort,
    )
    return provider


def build_isolated_provider(config: LLMConfig) -> LLMProvider:
    """Build an unpooled provider without mutating process-global provider env."""

    return _build_runtime_provider(config, configure_env=False)


def get_runtime_provider(config: LLMConfig | None = None) -> LLMProvider:
    """Build an independent generation view backed by the shared HTTP transport."""
    llm_config = config or get_llm_config()
    with pooled_model_transport(llm_config):
        return _build_runtime_provider(llm_config)


__all__ = [
    "build_isolated_provider",
    "close_runtime_provider_pool",
    "get_runtime_provider",
    "reset_runtime_provider_pool",
    "runtime_provider_pool_size",
]
