"""Model discovery for hosted OpenAI-compatible and Anthropic endpoints.

Chat traffic goes through :mod:`deeptutor.services.llm.factory` and the
``provider_core`` classes; this module only lists what an endpoint serves.
``complete`` / ``stream`` remain as deprecated shims for out-of-tree callers.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Mapping
import logging
import threading
from typing import Any, cast
import warnings

import aiohttp

from deeptutor.services.config import load_system_settings
from deeptutor.services.provider_registry import effective_backend, find_by_name

from .minimax_models import prioritize_model_names
from .utils import build_auth_headers, collect_model_names

logger = logging.getLogger(__name__)

# Thread-safe lock for SSL-warning state
_ssl_warning_lock = threading.Lock()
# Use lowercase to avoid constant redefinition warning
_ssl_warning_logged = False


def _get_aiohttp_connector() -> aiohttp.TCPConnector | None:
    """
    Build an optional aiohttp connector with SSL verification disabled.

    Returns:
        A TCPConnector with SSL verification disabled when DISABLE_SSL_VERIFY
        is truthy; otherwise None to use aiohttp defaults.
    """
    global _ssl_warning_logged

    # Thread-safe check and one-time warning emission
    disable_flag = bool(load_system_settings()["disable_ssl_verify"])
    if not disable_flag:
        return None

    # Emit warning once across threads
    with _ssl_warning_lock:
        if not _ssl_warning_logged:
            logger.warning(
                "SSL verification is disabled via DISABLE_SSL_VERIFY. This is unsafe and must "
                "not be used in production environments."
            )
            _ssl_warning_logged = True
    return aiohttp.TCPConnector(ssl=False)


def _auth_binding(binding: str, api_format: str) -> str:
    """The header style ``/models`` needs: Anthropic Messages endpoints take
    ``x-api-key`` whatever vendor name the profile carries."""
    if effective_backend(find_by_name(binding), api_format) == "anthropic":
        return "anthropic"
    return binding


async def fetch_models(
    base_url: str,
    api_key: str | None = None,
    binding: str = "openai",
    api_format: str = "auto",
    llm_network: dict[str, str] | None = None,
) -> list[str]:
    """
    Fetch available models from cloud provider.

    Args:
        base_url: API endpoint URL
        api_key: API key
        binding: Provider type (openai, anthropic)
        api_format: The profile's API format; decides the auth header style

    Returns:
        List of available model names
    """
    binding = binding.lower()
    base_url = base_url.rstrip("/")

    # Build headers using unified utility
    headers = build_auth_headers(api_key, _auth_binding(binding, api_format))
    # Remove Content-Type for GET request
    headers.pop("Content-Type", None)

    timeout = aiohttp.ClientTimeout(total=30)
    connector = _get_aiohttp_connector()
    from deeptutor.services.model_network import model_route

    route = model_route(base_url, llm_network)
    async with aiohttp.ClientSession(
        timeout=timeout, connector=connector, trust_env=route["mode"] == "inherit"
    ) as session:
        try:
            url = f"{base_url}/models"
            async with session.get(
                url, headers=headers, proxy=route.get("proxy_url"), allow_redirects=False,
            ) as resp:
                if resp.status == 200:
                    payload = await resp.json()
                    if isinstance(payload, Mapping):
                        mapping = cast(Mapping[str, object], payload)
                        items = mapping.get("data")
                        if isinstance(items, list):
                            return prioritize_model_names(
                                collect_model_names(cast(list[object], items)), binding
                            )
                    elif isinstance(payload, list):
                        return prioritize_model_names(
                            collect_model_names(cast(list[object], payload)), binding
                        )
            return []
        except Exception as e:
            logger.error("Error fetching models from %s: %s", base_url, e)
            return []


async def probe_provider_health(
    config: Any,
    *,
    timeout_seconds: float = 3.0,
) -> tuple[bool, str]:
    """Lightweight health probe for a cooling provider before failback.

    Sends a bounded ``GET {base_url}/models`` request using the provider's
    credentials and network routing. Returns ``(True, reason)`` when the
    endpoint answers with HTTP 2xx or a reachable non-transient 404/405
    (some minimal gateways omit ``/models``), and ``(False, reason)`` on
    429 / 5xx / timeout / connection errors.
    """
    provider_mode = str(getattr(config, "provider_mode", "standard") or "standard").strip().lower()
    if provider_mode == "oauth":
        return True, "oauth_probe_skipped"
    base_url = str(getattr(config, "effective_url", None) or getattr(config, "base_url", None) or "").strip().rstrip("/")
    if not base_url:
        return True, "no_endpoint_probe_skipped"

    binding = str(getattr(config, "binding", None) or getattr(config, "provider_name", None) or "openai").lower()
    api_format = str(getattr(config, "api_format", None) or "auto")
    auth_binding = _auth_binding(binding, api_format)
    get_key = getattr(config, "get_api_key", None)
    api_key = get_key() if callable(get_key) else getattr(config, "api_key", None)
    if isinstance(api_key, list):
        api_key = api_key[0] if api_key else ""
    headers = build_auth_headers(api_key, auth_binding)
    headers.pop("Content-Type", None)
    extra_headers = getattr(config, "extra_headers", None)
    if isinstance(extra_headers, Mapping):
        for k, v in extra_headers.items():
            if k and v is not None:
                headers[str(k)] = str(v)

    timeout = aiohttp.ClientTimeout(total=max(0.5, float(timeout_seconds)))
    connector = _get_aiohttp_connector()
    from deeptutor.services.model_network import model_route

    route = model_route(base_url, getattr(config, "llm_network", None))
    api_version = str(getattr(config, "api_version", None) or "").strip()
    if auth_binding == "anthropic" and not base_url.endswith("/v1"):
        url = f"{base_url}/v1/models"
    elif auth_binding in {"azure_openai", "azure"} and api_version:
        prefix = base_url if base_url.endswith("/openai") else f"{base_url}/openai"
        url = f"{prefix}/models?api-version={api_version}"
    else:
        url = f"{base_url}/models"
    try:
        async with aiohttp.ClientSession(
            timeout=timeout,
            connector=connector,
            trust_env=route["mode"] == "inherit",
        ) as session:
            async with session.get(
                url,
                headers=headers,
                proxy=route.get("proxy_url"),
                allow_redirects=False,
            ) as resp:
                status = int(resp.status)
                if 200 <= status < 300:
                    return True, "ok"
                if status in (404, 405):
                    return True, f"http_{status}_reachable"
                if status == 429 or 500 <= status < 600:
                    return False, f"http_{status}"
                # Auth or client errors do not indicate transient unavailability
                # of the gateway itself; let the actual call surface them.
                return True, f"http_{status}"
    except Exception as exc:
        logger.debug("Provider health probe failed for %s: %s", base_url, exc)
        return False, type(exc).__name__


def _warn_deprecated(name: str) -> None:
    warnings.warn(
        f"deeptutor.services.llm.cloud_provider.{name} is deprecated; "
        "use deeptutor.services.llm.complete / stream",
        DeprecationWarning,
        stacklevel=3,
    )


async def complete(prompt: str, **kwargs: Any) -> str:
    """Deprecated: forwards to :func:`deeptutor.services.llm.factory.complete`."""
    _warn_deprecated("complete")
    from . import factory

    return await factory.complete(prompt, **kwargs)


async def stream(prompt: str, **kwargs: Any) -> AsyncGenerator[str, None]:
    """Deprecated: forwards to :func:`deeptutor.services.llm.factory.stream`."""
    _warn_deprecated("stream")
    from . import factory

    async for chunk in factory.stream(prompt, **kwargs):
        yield chunk


__all__ = [
    "complete",
    "stream",
    "fetch_models",
    "probe_provider_health",
]
