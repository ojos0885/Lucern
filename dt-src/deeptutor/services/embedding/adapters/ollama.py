"""Ollama Embedding Adapter for local embeddings."""

from collections import OrderedDict
from ipaddress import ip_address
import logging
import threading
import time
from typing import Any, Dict
from urllib.parse import urljoin, urlparse
from weakref import WeakKeyDictionary

import httpx

from deeptutor.services.llm.openai_http_client import disable_ssl_verify_enabled

from .base import BaseEmbeddingAdapter, EmbeddingRequest, EmbeddingResponse
from .openai_compatible import _shared_ssl_context

logger = logging.getLogger(__name__)

_REAL_ASYNC_CLIENT = httpx.AsyncClient
_CLIENT_POOL_LOCK = threading.Lock()
_LOOP_CLIENT_POOLS: WeakKeyDictionary[Any, OrderedDict[tuple[str, str, bool], httpx.AsyncClient]] = (
    WeakKeyDictionary()
)
_MAX_POOLED_CLIENTS_PER_LOOP = 16

_LOOPBACK_BREAKER_LOCK = threading.RLock()
_LOOPBACK_BREAKER_TTL_SECONDS = 30.0
_LOOPBACK_BREAKER: dict[tuple[str, str], dict[str, Any]] = {}


def _is_loopback_url(url: str | None) -> bool:
    if not url:
        return False
    try:
        host = (urlparse(str(url)).hostname or "").strip().lower().rstrip(".")
    except ValueError:
        return False
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _endpoint_key(url: str | None) -> tuple[str, str] | None:
    if not url:
        return None
    try:
        parsed = urlparse(str(url))
    except ValueError:
        return None
    if not parsed.scheme or not parsed.netloc:
        return None
    return (parsed.scheme.lower(), parsed.netloc.lower())


def _acquire_loopback_breaker_slot(key: tuple[str, str] | None) -> tuple[bool, bool]:
    if key is None:
        return False, False
    with _LOOPBACK_BREAKER_LOCK:
        entry = _LOOPBACK_BREAKER.get(key)
        if entry is None:
            return False, False
        now = time.monotonic()
        if now < entry["open_until"]:
            return True, False
        if not entry.get("probe_in_flight", False):
            entry["probe_in_flight"] = True
            return False, True
        return True, False


def _trip_loopback_breaker(key: tuple[str, str] | None) -> None:
    if key is None:
        return
    with _LOOPBACK_BREAKER_LOCK:
        _LOOPBACK_BREAKER[key] = {
            "open_until": time.monotonic() + _LOOPBACK_BREAKER_TTL_SECONDS,
            "probe_in_flight": False,
        }


def _reset_loopback_breaker(key: tuple[str, str] | None) -> None:
    if key is None:
        return
    with _LOOPBACK_BREAKER_LOCK:
        _LOOPBACK_BREAKER.pop(key, None)


def _release_half_open_probe(key: tuple[str, str] | None) -> None:
    if key is None:
        return
    with _LOOPBACK_BREAKER_LOCK:
        entry = _LOOPBACK_BREAKER.get(key)
        if entry is not None:
            entry["probe_in_flight"] = False


def clear_ollama_client_cache() -> None:
    """Clear pooled Ollama async HTTP clients and loopback breaker state."""
    with _CLIENT_POOL_LOCK:
        _LOOP_CLIENT_POOLS.clear()
    with _LOOPBACK_BREAKER_LOCK:
        _LOOPBACK_BREAKER.clear()


def _ollama_ssl_verify(url: str | None) -> Any:
    """Return TLS verification config for *url*: skip CA loading on plain HTTP."""
    if disable_ssl_verify_enabled():
        return False
    if str(url or "").strip().lower().startswith("https://"):
        return _shared_ssl_context()
    return False


def _get_pooled_async_client(
    *,
    base_url: str,
    verify: Any,
    trust_env: bool,
    timeout: httpx.Timeout,
) -> tuple[httpx.AsyncClient, bool]:
    import asyncio

    if httpx.AsyncClient is not _REAL_ASYNC_CLIENT:
        try:
            return httpx.AsyncClient(timeout=timeout, verify=verify, trust_env=trust_env), True
        except TypeError:
            return httpx.AsyncClient(timeout=timeout, verify=verify), True
    loop = asyncio.get_running_loop()
    verify_tag = "0" if verify is False else "tls"
    pool_key = (str(base_url or ""), verify_tag, bool(trust_env))
    with _CLIENT_POOL_LOCK:
        per_loop = _LOOP_CLIENT_POOLS.get(loop)
        if per_loop is None:
            per_loop = OrderedDict()
            _LOOP_CLIENT_POOLS[loop] = per_loop
        client = per_loop.get(pool_key)
        if client is not None and not getattr(client, "is_closed", False):
            per_loop.move_to_end(pool_key)
            return client, False
        client = httpx.AsyncClient(
            timeout=timeout,
            verify=verify,
            trust_env=trust_env,
            limits=httpx.Limits(
                max_connections=16,
                max_keepalive_connections=8,
                keepalive_expiry=60.0,
            ),
        )
        per_loop[pool_key] = client
        per_loop.move_to_end(pool_key)
        while len(per_loop) > _MAX_POOLED_CLIENTS_PER_LOOP:
            per_loop.popitem(last=False)
        return client, False


def _drop_pooled_async_client(*, base_url: str, verify: Any, trust_env: bool) -> None:
    import asyncio

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    verify_tag = "0" if verify is False else "tls"
    pool_key = (str(base_url or ""), verify_tag, bool(trust_env))
    with _CLIENT_POOL_LOCK:
        per_loop = _LOOP_CLIENT_POOLS.get(loop)
        if per_loop is not None:
            per_loop.pop(pool_key, None)


class OllamaEmbeddingAdapter(BaseEmbeddingAdapter):
    MODELS_INFO = {
        "all-minilm": 384,
        "all-mpnet-base-v2": 768,
        "nomic-embed-text": 768,
        "mxbai-embed-large": 1024,
        "snowflake-arctic-embed": 1024,
    }

    def _should_send_dimensions(self) -> bool:
        # Ollama models historically ignore the param, so default to NOT
        # sending unless the user explicitly opts in.
        return self.send_dimensions is True

    def is_loopback_breaker_open(self) -> bool:
        url = self.base_url
        if not _is_loopback_url(url):
            return False
        key = _endpoint_key(url)
        if key is None:
            return False
        with _LOOPBACK_BREAKER_LOCK:
            entry = _LOOPBACK_BREAKER.get(key)
            if entry is None:
                return False
            return time.monotonic() < entry["open_until"] or bool(entry.get("probe_in_flight", False))

    def _tags_url(self) -> str:
        # Probe `/api/tags` on the same host as the configured embed URL,
        # regardless of which embed path the user chose.
        parsed = urlparse(self.base_url)
        if parsed.scheme and parsed.netloc:
            return urljoin(f"{parsed.scheme}://{parsed.netloc}", "/api/tags")
        return urljoin(self.base_url, "/api/tags")

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        if request.contents:
            raise ValueError(
                "Ollama embedding adapter does not support multimodal `contents` input."
            )

        payload = {
            "model": request.model or self.model,
            "input": request.texts,
        }

        dim_value = request.dimensions or self.dimensions
        if dim_value and self._should_send_dimensions():
            payload["dimensions"] = dim_value

        if request.truncate is not None:
            payload["truncate"] = request.truncate

        payload["keep_alive"] = "5m"

        url = self.base_url

        logger.debug(f"Sending embedding request to {url} with {len(request.texts)} texts")

        is_loopback = _is_loopback_url(url)
        endpoint_key = _endpoint_key(url) if is_loopback else None
        is_interactive = bool(
            request.is_query
            or request.input_type == "search_query"
            or (len(request.texts) == 1 and request.input_type != "search_document")
        )
        if is_loopback or is_interactive:
            timeout = httpx.Timeout(
                connect=0.12 if is_loopback else 1.5,
                read=min(float(self.request_timeout), 10.0),
                write=10.0,
                pool=5.0,
            )
        else:
            timeout = httpx.Timeout(
                connect=10.0,
                read=float(self.request_timeout),
                write=10.0,
                pool=10.0,
            )

        is_half_open_probe = False
        if is_loopback:
            breaker_open, is_half_open_probe = _acquire_loopback_breaker_slot(endpoint_key)
            if breaker_open:
                raise ConnectionError(
                    f"Cannot connect to Ollama at {self.base_url} (loopback circuit breaker open). "
                    f"Make sure Ollama is running. Start it with: ollama serve"
                )

        verify_arg = _ollama_ssl_verify(url)
        trust_env_arg = not is_loopback
        client, should_close = _get_pooled_async_client(
            base_url=url or "",
            verify=verify_arg,
            trust_env=trust_env_arg,
            timeout=timeout,
        )
        try:
            response = await client.post(
                url,
                json=payload,
                headers={str(k): str(v) for k, v in self.extra_headers.items()},
                timeout=timeout,
            )
            if is_loopback:
                _reset_loopback_breaker(endpoint_key)

            if response.status_code == 404:
                try:
                    health_check = await client.get(self._tags_url(), timeout=timeout)
                    if health_check.status_code == 200:
                        available_models = [
                            m.get("name", "") for m in health_check.json().get("models", [])
                        ]
                        raise ValueError(
                            f"Model '{payload['model']}' not found in Ollama. "
                            f"Available models: {', '.join(available_models[:10])}. "
                            f"Download it with: ollama pull {payload['model']}"
                        )
                except httpx.HTTPError:
                    pass

                raise ValueError(
                    f"Model '{payload['model']}' not found. "
                    f"Download it with: ollama pull {payload['model']}"
                )

            response.raise_for_status()
            data = response.json()

        except httpx.ConnectError as e:
            _drop_pooled_async_client(
                base_url=url or "", verify=verify_arg, trust_env=trust_env_arg
            )
            if is_loopback:
                _trip_loopback_breaker(endpoint_key)
            raise ConnectionError(
                f"Cannot connect to Ollama at {self.base_url}. "
                f"Make sure Ollama is running. Start it with: ollama serve"
            ) from e

        except httpx.ConnectTimeout as e:
            _drop_pooled_async_client(
                base_url=url or "", verify=verify_arg, trust_env=trust_env_arg
            )
            if is_loopback:
                _trip_loopback_breaker(endpoint_key)
            raise TimeoutError(
                f"Request to Ollama timed out after {self.request_timeout}s. "
                f"The model might be too large or the server is overloaded."
            ) from e

        except httpx.TimeoutException as e:
            _drop_pooled_async_client(
                base_url=url or "", verify=verify_arg, trust_env=trust_env_arg
            )
            raise TimeoutError(
                f"Request to Ollama timed out after {self.request_timeout}s. "
                f"The model might be too large or the server is overloaded."
            ) from e

        except httpx.HTTPError as e:
            _drop_pooled_async_client(
                base_url=url or "", verify=verify_arg, trust_env=trust_env_arg
            )
            logger.error(f"Ollama API error: {e}")
            raise

        finally:
            if is_half_open_probe:
                _release_half_open_probe(endpoint_key)
            if should_close:
                await client.aclose()

        embeddings = data["embeddings"]

        actual_dims = len(embeddings[0]) if embeddings else 0
        expected_dims = request.dimensions or self.dimensions

        if expected_dims and actual_dims != expected_dims:
            logger.warning(
                f"Dimension mismatch: expected {expected_dims}, got {actual_dims}. "
                f"Model '{payload['model']}' may not support custom dimensions."
            )

        logger.info(
            f"Successfully generated {len(embeddings)} embeddings "
            f"(model: {data.get('model', self.model)}, dimensions: {actual_dims})"
        )

        return EmbeddingResponse(
            embeddings=embeddings,
            model=data.get("model", self.model),
            dimensions=actual_dims,
            usage={
                "prompt_eval_count": data.get("prompt_eval_count", 0),
                "total_duration": data.get("total_duration", 0),
            },
        )

    def get_model_info(self) -> Dict[str, Any]:
        return {
            "model": self.model,
            "dimensions": self.MODELS_INFO.get(self.model, self.dimensions),
            "local": True,
            "supports_variable_dimensions": False,
            "multimodal": False,
            "provider": "ollama",
        }
