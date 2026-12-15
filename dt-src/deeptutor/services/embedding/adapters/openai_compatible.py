"""OpenAI-compatible embedding adapter for OpenAI, Azure, HuggingFace, LM Studio, etc."""

from collections import OrderedDict
import hashlib
from ipaddress import ip_address
import json
import logging
import threading
import time
from typing import Any, Dict
from urllib.parse import urlparse
from weakref import WeakKeyDictionary

import httpx

try:
    import anyio._backends._asyncio  # noqa: F401
    import httpcore._async.connection_pool  # noqa: F401
except ImportError:
    pass

from deeptutor.services.embedding.request_options import should_send_embedding_dimensions
from deeptutor.services.embedding import query_cache as local_query_cache
from deeptutor.services.embedding.local_retrieval_protocol import (
    INPUT_TYPES as LOCAL_INPUT_TYPES,
    MODELS as LOCAL_MODELS,
    advertised_protocol,
    capability_url,
    validate_response as validate_local_retrieval_response,
)
from deeptutor.services.llm.error_mapping import parse_retry_after_seconds
from deeptutor.services.llm.openai_http_client import disable_ssl_verify_enabled

from .base import (
    BaseEmbeddingAdapter,
    EmbeddingProviderError,
    EmbeddingRequest,
    EmbeddingResponse,
    looks_like_multimodal_embedding_model,
)

logger = logging.getLogger(__name__)

_REAL_ASYNC_CLIENT = httpx.AsyncClient
_CLIENT_POOL_LOCK = threading.Lock()
_LOOP_CLIENT_POOLS: WeakKeyDictionary[Any, OrderedDict[tuple[str, str, str], httpx.AsyncClient]] = (
    WeakKeyDictionary()
)
_MAX_POOLED_CLIENTS_PER_LOOP = 16

_CLOUD_QUERY_LRU_LOCK = threading.RLock()
_CLOUD_QUERY_LRU: OrderedDict[tuple[Any, ...], tuple[float, list[float], str, int]] = OrderedDict()
_CLOUD_QUERY_LRU_MAXSIZE = 512
_CLOUD_QUERY_LRU_TTL_SECONDS = 600.0

_LOCAL_HEALTH_TTL_SECONDS = 30.0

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


def _is_loopback_breaker_open_readonly(key: tuple[str, str] | None) -> bool:
    if key is None:
        return False
    with _LOOPBACK_BREAKER_LOCK:
        entry = _LOOPBACK_BREAKER.get(key)
        return entry is not None and time.monotonic() < entry["open_until"]


def _acquire_loopback_breaker_slot(key: tuple[str, str] | None) -> tuple[bool, bool]:
    """Return ``(is_open, is_half_open_probe)``."""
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


def clear_embedding_client_cache() -> None:
    """Clear pooled async HTTP clients, query LRU cache, and loopback breaker (for tests)."""
    with _CLOUD_QUERY_LRU_LOCK:
        _CLOUD_QUERY_LRU.clear()
    with _CLIENT_POOL_LOCK:
        _LOOP_CLIENT_POOLS.clear()
    with _LOOPBACK_BREAKER_LOCK:
        _LOOPBACK_BREAKER.clear()


def _get_pooled_async_client(
    *,
    base_url: str,
    api_key: str,
    verify: Any,
    timeout: httpx.Timeout,
) -> tuple[httpx.AsyncClient, bool]:
    """Return ``(client, should_close)``; pools per running event loop when not monkeypatched."""
    import asyncio

    is_loopback = _is_loopback_url(base_url)
    if httpx.AsyncClient is not _REAL_ASYNC_CLIENT:
        try:
            return httpx.AsyncClient(timeout=timeout, verify=verify, trust_env=not is_loopback), True
        except TypeError:
            return httpx.AsyncClient(timeout=timeout, verify=verify), True
    loop = asyncio.get_running_loop()
    key_hash = hashlib.sha256((api_key or "").encode("utf-8")).hexdigest()[:16]
    verify_tag = "0" if verify is False else "tls"
    pool_key = (str(base_url or ""), key_hash, verify_tag)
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
            trust_env=not is_loopback,
            limits=httpx.Limits(
                max_connections=32,
                max_keepalive_connections=16,
                keepalive_expiry=60.0,
            ),
        )
        per_loop[pool_key] = client
        per_loop.move_to_end(pool_key)
        while len(per_loop) > _MAX_POOLED_CLIENTS_PER_LOOP:
            _old_key, _old_client = per_loop.popitem(last=False)
        return client, False


def _drop_pooled_async_client(*, base_url: str, api_key: str, verify: Any) -> None:
    import asyncio

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    key_hash = hashlib.sha256((api_key or "").encode("utf-8")).hexdigest()[:16]
    verify_tag = "0" if verify is False else "tls"
    pool_key = (str(base_url or ""), key_hash, verify_tag)
    with _CLIENT_POOL_LOCK:
        per_loop = _LOOP_CLIENT_POOLS.get(loop)
        if per_loop is not None:
            per_loop.pop(pool_key, None)

# DEEPTUTOR_PATCH_SSL_CTX: reuse one TLS context instead of rebuilding it for every request.
_SSL_CONTEXT_LOCK = threading.Lock()
_SSL_CONTEXT: Any = None
_SSL_CONTEXT_KEY: tuple[str | None, str | None] | None = None


def _shared_ssl_context() -> Any:
    """Process-wide TLS context (built once, reused by every AsyncClient)."""
    global _SSL_CONTEXT, _SSL_CONTEXT_KEY
    import os

    key = (os.environ.get("SSL_CERT_FILE") or None, os.environ.get("SSL_CERT_DIR") or None)
    if _SSL_CONTEXT is None or _SSL_CONTEXT_KEY != key:
        with _SSL_CONTEXT_LOCK:
            if _SSL_CONTEXT is None or _SSL_CONTEXT_KEY != key:
                import ssl

                # Mirror httpx: an explicit SSL_CERT_FILE / SSL_CERT_DIR wins
                # (corporate proxy, private CA).  Only when neither is set do we
                # fall back to the certifi bundle.
                cafile, capath = key
                if cafile is None and capath is None:
                    try:
                        import certifi

                        cafile = certifi.where()
                    except ImportError:
                        cafile = None
                # An invalid explicit CA must fail closed, not silently switch trust stores.
                _SSL_CONTEXT = ssl.create_default_context(cafile=cafile, capath=capath)
                _SSL_CONTEXT_KEY = key
    return _SSL_CONTEXT


def _embedding_ssl_verify(url: str) -> Any:
    """The ``verify=`` argument for an embedding request to *url*.

    httpx builds an SSL context (loading every CA) whenever ``verify`` is left
    at its default, which costs ~0.8 s on Windows. Embedding endpoints are
    long-lived, so build that context once. Plain-http endpoints never speak
    TLS, so no context is needed at all.
    """
    if disable_ssl_verify_enabled():
        return False
    if url.lower().startswith("https://"):
        return _shared_ssl_context()
    return False


def rejects_absent_encoding_format(status_code: int, body: str) -> bool:
    """Whether *body* is a gateway refusing the request for lacking the param.

    Two gateways impose opposite requirements and neither can be satisfied by
    picking a default: SiliconFlow rejects `encoding_format` when it is
    present (#651, which is why it is omitted), and ModelScope rejects it when
    absent — it reads the missing field as `''` and answers `encoding_format
    must be 'float' or 'base64', got ''` (#934). Both constraints belong to
    the gateway, not to the model, so a model-family rule would key off the
    wrong thing: the same Qwen3-Embedding weights are served by gateways on
    both sides of the disagreement.

    Recover from what the provider actually said instead. The body must name
    the parameter *and* name the value we are about to send, so a gateway
    complaining that `encoding_format` is unsupported does not trigger a retry
    that would fail the same way.
    """
    if status_code != 400:
        return False
    lowered = body.lower()
    return "encoding_format" in lowered and "float" in lowered


class OpenAICompatibleEmbeddingAdapter(BaseEmbeddingAdapter):
    NO_KEY_SENTINEL = "sk-no-key-required"
    PROVIDER_NAME = "openai_compat"

    @property
    def SUPPORTS_INPUT_TYPE(self) -> bool:
        # This only preserves the role until explicit local capability discovery.
        return capability_url(self.base_url, self.model) is not None and not self.api_version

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

    async def _local_retrieval_enabled(self, client, url: str, model: str, *, refresh_cache_identity=False) -> bool:
        health_url = capability_url(url, model)
        if health_url is None:
            return False
        if _is_loopback_breaker_open_readonly(_endpoint_key(url)):
            return False
        cache = getattr(self, "_local_retrieval_capabilities", {})
        details = getattr(self, "_local_retrieval_details", {})
        cache_servers = getattr(self, "_local_query_cache_servers", set())
        checked_at = getattr(self, "_local_health_checked_at", {})
        key = (health_url, model)
        now = time.monotonic()
        cache_advertised = key in cache_servers
        if (
            key not in cache
            or (refresh_cache_identity and cache_advertised)
            or (now - checked_at.get(key, 0.0)) >= _LOCAL_HEALTH_TTL_SECONDS
        ):
            try:
                response = await client.get(
                    health_url,
                    timeout=httpx.Timeout(connect=0.05, read=1.0, write=1.0, pool=1.0),
                    follow_redirects=False,
                )
                body = response.json() if response.status_code == 200 else None
                value = advertised_protocol(body, model)
            except (httpx.HTTPError, json.JSONDecodeError) as exc:
                if _is_loopback_url(url) and (
                    isinstance(exc, httpx.ConnectTimeout)
                    or (isinstance(exc, httpx.ConnectError) and not cache.get(key))
                ):
                    raise
                body = value = None
            checked_at[key] = time.monotonic()
            self._local_health_checked_at = checked_at
            if cache.get(key) and value is None:
                # A failed refresh cannot authorize a cached vector. Keep the
                # already-negotiated request role and require its response ACK.
                details[key] = None
                self._local_retrieval_details = details
                return True
            cache[key] = value is not None
            details[key] = body if value is not None else None
            # A null contract advertises the extension while the model is
            # still loading. Keep refreshing it so a cold first connection
            # does not disable query caching for the adapter's entire lifetime.
            if value is not None and "query_cache" in value:
                cache_servers.add(key)
            self._local_query_cache_servers = cache_servers
            self._local_retrieval_capabilities = cache
            self._local_retrieval_details = details
            if value is None:
                logger.info("Local retrieval protocol not advertised; retaining legacy embedding payload")
        return cache[key]

    MODELS_INFO = {
        "text-embedding-3-large": {"default": 3072, "dimensions": [256, 512, 1024, 3072]},
        "text-embedding-3-small": {"default": 1536, "dimensions": [512, 1536]},
        "text-embedding-ada-002": 1536,
    }

    def _auth_api_key(self) -> str:
        """Return a real API key, suppressing local-provider placeholder keys."""
        key = self._key_pool.next() if self._key_pool else str(self.api_key or "").strip()
        if key == self.NO_KEY_SENTINEL:
            return ""
        return key

    def _set_auth_header(self, headers: dict[str, str], api_key: str) -> None:
        header = "api-key" if self.api_version else "Authorization"
        headers.pop(header, None)
        if api_key:
            headers[header] = api_key if self.api_version else f"Bearer {api_key}"

    @staticmethod
    def _extract_embeddings_from_response(data: Any) -> list[list[float]]:
        """
        Extract embeddings from different OpenAI-compatible response schemas.

        Supported shapes include:
        - {"data": [{"embedding": [...]}, ...]}
        - {"embeddings": [[...], ...]}
        - {"embedding": [...]}  (Ollama /api/embeddings)
        - {"result": {"data": [{"embedding": [...]}, ...]}}
        - {"output": {"embeddings": [[...], ...]}}
        """
        if not isinstance(data, dict):
            raise ValueError(f"Embedding response is not a JSON object: type={type(data).__name__}")

        # Some providers return HTTP 200 with {"error": ...} payload.
        if "error" in data:
            err = data.get("error")
            if isinstance(err, dict):
                msg = (
                    err.get("message")
                    or err.get("msg")
                    or err.get("detail")
                    or json.dumps(err, ensure_ascii=False)
                )
                code = err.get("code")
                etype = err.get("type")
                raise ValueError(
                    f"Embedding provider returned error payload: "
                    f"message={msg}, code={code}, type={etype}"
                )
            raise ValueError(f"Embedding provider returned error payload: {err}")

        candidates = []
        # Standard OpenAI schema
        if isinstance(data.get("data"), list):
            candidates.append(data["data"])
        # Common proxy schema
        if isinstance(data.get("embeddings"), list):
            candidates.append(data["embeddings"])
        # Ollama /api/embeddings returns singular "embedding" as a flat vector
        if isinstance(data.get("embedding"), list):
            emb = data["embedding"]
            if emb and isinstance(emb[0], (int, float)):
                candidates.append([emb])
            else:
                candidates.append(emb)
        # Nested result/output variants
        result = data.get("result")
        if isinstance(result, dict):
            if isinstance(result.get("data"), list):
                candidates.append(result["data"])
            if isinstance(result.get("embeddings"), list):
                candidates.append(result["embeddings"])
        output = data.get("output")
        if isinstance(output, dict):
            if isinstance(output.get("data"), list):
                candidates.append(output["data"])
            if isinstance(output.get("embeddings"), list):
                candidates.append(output["embeddings"])

        for c in candidates:
            if not c:
                continue
            first = c[0]
            # list of {"embedding":[...]}
            if isinstance(first, dict) and "embedding" in first:
                if any(isinstance(item, dict) and "index" in item for item in c):
                    # An explicit provider index identifies the input, not the
                    # position of this row in the response array. Do not let a
                    # partial/duplicate mapping silently attach vectors to the
                    # wrong documents. Index-free proxy schemas retain their
                    # historical positional behavior.
                    indices = [item.get("index") if isinstance(item, dict) else None for item in c]
                    # Google's OpenAI-compatible endpoint can drop the zero
                    # index from one row of an otherwise indexed batch.
                    omitted = [
                        position
                        for position, item in enumerate(c)
                        if isinstance(item, dict) and "index" not in item
                    ]
                    if len(omitted) == 1:
                        indices[omitted[0]] = 0
                    if any(type(index) is not int for index in indices) or set(indices) != set(
                        range(len(c))
                    ):
                        raise ValueError(
                            "Embedding response indices must identify each input exactly once."
                        )
                    return [
                        item.get("embedding") or []
                        for _, item in sorted(zip(indices, c), key=lambda pair: pair[0])
                    ]
                return [item.get("embedding") or [] for item in c if isinstance(item, dict)]
            # list of vectors [[...], ...]
            if isinstance(first, list):
                return [item for item in c if isinstance(item, list)]

        keys = sorted(list(data.keys()))
        raise ValueError(
            "Cannot parse embeddings from response JSON. "
            f"Top-level keys={keys}, expected one of: data/embedding/embeddings/result/output."
        )

    _MAX_RETRIES = 5
    _RETRY_BACKOFF = 1.0
    _RATE_LIMIT_BACKOFF = 5.0

    def _should_send_dimensions(self, model_name: str | None) -> bool:
        """Decide whether to attach `dimensions` to the request payload.

        Tri-state semantics driven by `self.send_dimensions`:
        * ``True``  -> always send (user explicitly opted in)
        * ``False`` -> never send (user explicitly opted out)
        * ``None``  -> auto: send for known model families that accept the
          OpenAI-style ``dimensions`` parameter — OpenAI ``text-embedding-3*``,
          Qwen3-Embedding, Qwen3-VL-Embedding.
        """
        return should_send_embedding_dimensions(
            binding=None,
            model=model_name,
            # ``embed`` only calls this hook when a request dimension exists.
            # Keep the historical one-argument override contract used by
            # provider adapters such as Gemini.
            dimension=self.dimensions or 1,
            send_dimensions=self.send_dimensions,
        )

    def _build_payload(self, request: EmbeddingRequest) -> dict[str, Any]:
        """Build provider parameters independently of the shared HTTP transport."""
        # Multimodal: pass `contents` through as `input` only for model names
        # that clearly advertise image/vision embedding support. This prevents
        # image indexing from accidentally hitting ordinary text-embedding
        # models just because the provider family has some multimodal models.
        model = request.model or self.model
        if request.contents and not looks_like_multimodal_embedding_model(model):
            raise ValueError(
                f"OpenAI-compatible embedding model '{model}' does not support "
                "multimodal `contents`."
            )
        input_payload: Any = request.contents if request.contents else request.texts

        payload = {
            "input": input_payload,
            "model": model,
        }
        # `encoding_format` is opt-in: omit it by default (request default is
        # None) because several OpenAI-compatible gateways (e.g. SiliconFlow)
        # reject the param with HTTP 400. Only forward an explicit choice.
        # Do not add a default here for the gateways that require the param —
        # that trades #934 for #651. The retry below recovers those from the
        # provider's own refusal, leaving every working config untouched.
        if request.encoding_format:
            payload["encoding_format"] = request.encoding_format

        # `dimensions` is opt-in. The user's `send_dimensions` flag wins when set
        # explicitly (True/False); otherwise we fall back to a model-family
        # heuristic since only OpenAI's text-embedding-3* family officially
        # supports the param — other providers (e.g. Qwen text-embedding-v4 via
        # litellm gateway) return HTTP 400 if we send it.
        dim_value = request.dimensions or self.dimensions
        if dim_value and self._should_send_dimensions(model):
            payload["dimensions"] = dim_value
        return payload

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        import asyncio

        headers = {"Content-Type": "application/json"}
        api_key = self._auth_api_key()
        self._set_auth_header(headers, api_key)
        headers.update({str(k): str(v) for k, v in self.extra_headers.items()})
        model = request.model or self.model
        payload = self._build_payload(request)
        dim_value = request.dimensions or self.dimensions

        # URL transparency: hit `base_url` verbatim. Azure's `?api-version=...`
        # is a query param (not a path component) so we still append it.
        url = self.base_url
        if self.api_version:
            if "?" not in url:
                url += f"?api-version={self.api_version}"
            else:
                url += f"&api-version={self.api_version}"

        logger.debug(f"Sending embedding request to {url} with {len(request.texts)} texts")

        cloud_cache_key: tuple[Any, ...] | None = None
        is_cloud_query_cacheable = (
            len(request.texts) == 1
            and not request.contents
            and not self.extra_headers
            and (request.is_query or request.input_type == "search_query")
            and len(request.texts[0]) <= 2048
            and (model or "").strip().lower() not in LOCAL_MODELS
            and capability_url(url, model) is None
        )
        if is_cloud_query_cacheable:
            key_hash = hashlib.sha256((api_key or "").encode("utf-8")).hexdigest()[:16]
            cloud_cache_key = (
                url,
                model,
                dim_value or 0,
                payload.get("encoding_format") or "",
                key_hash,
                request.texts[0],
            )
            now = time.monotonic()
            with _CLOUD_QUERY_LRU_LOCK:
                cached_entry = _CLOUD_QUERY_LRU.get(cloud_cache_key)
                if cached_entry is not None:
                    exp, vec, cached_model, cached_dims = cached_entry
                    if now < exp:
                        _CLOUD_QUERY_LRU.move_to_end(cloud_cache_key)
                        return EmbeddingResponse(
                            embeddings=[list(vec)],
                            model=cached_model,
                            dimensions=cached_dims,
                            usage={"prompt_tokens": 0, "total_tokens": 0, "cache_hit": True},
                        )
                    _CLOUD_QUERY_LRU.pop(cloud_cache_key, None)

        is_loopback = _is_loopback_url(url)
        endpoint_key = _endpoint_key(url) if is_loopback else None
        is_interactive = bool(
            request.is_query
            or request.input_type == "search_query"
            or (len(request.texts) == 1 and request.input_type != "search_document")
        )
        if is_interactive:
            timeout = httpx.Timeout(
                connect=0.12 if is_loopback else 1.5,
                read=min(max(float(self.request_timeout), 5.0), 10.0 if is_loopback else 15.0),
                write=10.0,
                pool=5.0,
            )
        else:
            timeout = httpx.Timeout(
                connect=0.12 if is_loopback else 10.0,
                read=max(float(self.request_timeout), 60.0),
                write=10.0,
                pool=10.0,
            )
        is_half_open_probe = False
        if is_loopback:
            breaker_open, is_half_open_probe = _acquire_loopback_breaker_slot(endpoint_key)
            if breaker_open:
                raise EmbeddingProviderError(
                    f"Loopback embedding circuit breaker open for {url}",
                    model=model,
                    url=url,
                    provider=self.PROVIDER_NAME,
                )
        verify_arg = _embedding_ssl_verify(url)
        last_exc: Exception | None = None
        rate_limit_retries = 0
        negotiated_role = None
        query_cache_state = None
        # 槽位必须 > 限流重试上限：429 的 continue 也消耗 attempt，若循环
        # 先耗尽而 last_exc 仍为 None，会静默落到循环外的 data 引用上
        # （UnboundLocalError）。多给 4 个槽位兜住 8 轮限流 + 网络重试。
        try:
            for attempt in range(1 + max(self._MAX_RETRIES, 10)):
                client, should_close = _get_pooled_async_client(
                    base_url=url,
                    api_key=api_key,
                    verify=verify_arg,
                    timeout=timeout,
                )
                try:
                    query_cache_state = None
                    cache_request = (request.input_type == "search_query" and len(request.texts) == 1
                                     and not request.contents and not self.extra_headers
                                     and request.encoding_format in (None, "float"))
                    if (request.input_type in LOCAL_INPUT_TYPES and not request.contents
                            and await self._local_retrieval_enabled(client, url, model, refresh_cache_identity=cache_request)):
                        negotiated_role = request.input_type
                        payload["input_type"] = negotiated_role
                    if cache_request and negotiated_role == "search_query":
                        health = getattr(self, "_local_retrieval_details", {}).get((capability_url(url, model), model))
                        contract = local_query_cache.cache_contract(health, model)
                        if contract is not None and (not dim_value or dim_value == contract["dimensions"]):
                            store = local_query_cache.current_cache()
                            key = local_query_cache.query_key(endpoint=url, model=model, contract=contract, query=request.texts[0])
                            cached = await asyncio.to_thread(store.get, key, dimension=contract["dimensions"])
                            if cached is not None:
                                return EmbeddingResponse(embeddings=[cached], model=model, dimensions=contract["dimensions"],
                                                         usage={"prompt_tokens": 0, "total_tokens": 0,
                                                                "cache_hit": True, "cache_schema": local_query_cache.SCHEMA})
                            query_cache_state = (store, key, contract)
                    response = await client.post(url, json=payload, headers=headers, timeout=timeout)
                    if is_loopback:
                        _reset_loopback_breaker(endpoint_key)

                    # Handle rate limiting (429) with retry
                    if response.status_code == 429:
                        if self._key_pool:
                            self._key_pool.mark_429(api_key)
                        # 滑动窗口 429 是瞬态的：长跑（全库 reindex 数小时）里
                        # 单次 429 不该报废整跑。最多 8 轮，每轮等窗口滑过
                        # （Retry-After 优先，无头保守 60s）。月度额度耗尽的
                        # 429 会连挂 8 轮后仍然 raise，不会无限空转。
                        if rate_limit_retries < 8:
                            rate_limit_retries += 1
                            retry_after = parse_retry_after_seconds(
                                response.headers.get("Retry-After")
                            )
                            await asyncio.sleep(max(retry_after or 0.0, 60))
                            try:
                                api_key = self._auth_api_key()
                            except RuntimeError:
                                # 池内 key 全在冷却（KeyPool 冷却 60s）。
                                # 等冷却期过后再取一次；仍取不到才认输。
                                await asyncio.sleep(65)
                                api_key = self._auth_api_key()
                            self._set_auth_header(headers, api_key)
                            continue
                        retry_after = parse_retry_after_seconds(response.headers.get("Retry-After"))
                        raise EmbeddingProviderError(
                            "Embedding provider remained rate limited after key rotation"
                            + (f" (Retry-After: {retry_after:g}s)" if retry_after else ""),
                            status=429,
                            model=model,
                            url=url,
                            provider=self.PROVIDER_NAME,
                        )

                    if response.status_code >= 400:
                        body_text = response.text
                        if "encoding_format" not in payload and rejects_absent_encoding_format(
                            response.status_code, body_text
                        ):
                            payload["encoding_format"] = "float"
                            logger.info(
                                "Gateway requires an explicit `encoding_format`; "
                                "retrying once with 'float' (%s)",
                                url,
                            )
                            continue
                        logger.error(f"HTTP {response.status_code} from {url}: {body_text[:2000]}")
                        raise EmbeddingProviderError(
                            f"Embedding provider returned HTTP {response.status_code}",
                            status=response.status_code,
                            body=body_text,
                            model=model,
                            url=url,
                            provider=self.PROVIDER_NAME,
                        )

                    # A 2xx response with non-JSON body usually means the
                    # endpoint/model pairing is wrong or a gateway routed us to
                    # an HTML page. Surface that as structured diagnostics.
                    try:
                        data = response.json()
                    except (json.JSONDecodeError, ValueError) as exc:
                        body_text = response.text
                        content_type = response.headers.get("content-type", "")
                        body_preview = body_text.strip()[:200] or "<empty body>"
                        hint = ""
                        if not body_text.strip():
                            hint = (
                                " The response body was empty — the endpoint may "
                                "not support embeddings or the selected model "
                                "may not be an embedding model."
                            )
                        elif (
                            "text/html" in content_type.lower()
                            or body_preview.lstrip().startswith("<")
                        ):
                            hint = (
                                " The response was HTML, not JSON — the URL is "
                                "likely wrong or the gateway does not expose "
                                "`/v1/embeddings`."
                            )
                        raise EmbeddingProviderError(
                            (
                                f"Embedding provider returned non-JSON response "
                                f"(content-type={content_type!r}): {exc}.{hint}"
                            ),
                            status=response.status_code,
                            body=body_text,
                            model=model,
                            url=url,
                            provider=self.PROVIDER_NAME,
                        ) from exc
                    break
                except httpx.TransportError as exc:
                    _drop_pooled_async_client(base_url=url, api_key=api_key, verify=verify_arg)
                    if is_loopback and isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout)):
                        _trip_loopback_breaker(endpoint_key)
                        logger.warning(
                            "Loopback embedding endpoint unreachable (%s: %s) at %s; "
                            "tripping %ss circuit breaker with 0 retries",
                            type(exc).__name__,
                            exc,
                            url,
                            int(_LOOPBACK_BREAKER_TTL_SECONDS),
                        )
                        raise EmbeddingProviderError(
                            f"Loopback embedding endpoint unreachable ({type(exc).__name__}): {exc}",
                            model=model,
                            url=url,
                            provider=self.PROVIDER_NAME,
                        ) from exc
                    # httpx.TransportError covers all transient transport-layer
                    # failures: ConnectError, ReadError, WriteError, ConnectTimeout,
                    # ReadTimeout, WriteTimeout, PoolTimeout, RemoteProtocolError, etc.
                    # Retrying any of these with backoff is safe and obviates the
                    # need to keep extending an explicit allow-list.
                    last_exc = exc
                    if attempt < self._MAX_RETRIES:
                        wait = self._RETRY_BACKOFF * (2**attempt)
                        logger.warning(
                            f"Embedding request transport error ({type(exc).__name__}: {exc}) "
                            f"on attempt {attempt + 1}/{1 + self._MAX_RETRIES}, "
                            f"retrying in {wait:.1f}s..."
                        )
                        await asyncio.sleep(wait)
                    else:
                        logger.error(
                            f"Embedding request failed after {1 + self._MAX_RETRIES} attempts "
                            f"({type(exc).__name__}: {exc})"
                        )
                        raise
                finally:
                    if should_close:
                        await client.aclose()
            else:
                if last_exc:
                    raise last_exc
        finally:
            if is_half_open_probe:
                _release_half_open_probe(endpoint_key)

        if negotiated_role is not None:
            validate_local_retrieval_response(data, negotiated_role)
        embeddings = self._extract_embeddings_from_response(data)
        if not embeddings:
            raise ValueError("Embedding response parsed successfully but no vectors were found.")

        actual_dims = len(embeddings[0]) if embeddings else 0
        expected_dims = request.dimensions or self.dimensions
        model_name = data.get("model") if isinstance(data, dict) else None
        if not model_name:
            model_name = model

        if query_cache_state is not None:
            store, key, contract = query_cache_state
            acknowledged = data.get("local_retrieval", {}).get("query_cache")
            if (acknowledged == contract and model_name == model and len(embeddings) == 1
                    and actual_dims == contract["dimensions"]):
                from deeptutor.services.embedding.validation import validate_embedding_batch

                verified = validate_embedding_batch(embeddings, expected_count=1, binding="custom", model=model)
                await asyncio.to_thread(store.put, key, verified[0])

        if expected_dims and actual_dims != expected_dims:
            logger.warning(
                f"Dimension mismatch: expected {expected_dims}, got {actual_dims}. "
                f"Model '{model_name}' may not support custom dimensions."
            )

        logger.info(
            f"Successfully generated {len(embeddings)} embeddings "
            f"(model: {model_name}, dimensions: {actual_dims})"
        )

        if (
            cloud_cache_key is not None
            and len(embeddings) == 1
            and actual_dims > 0
            and embeddings[0]
        ):
            with _CLOUD_QUERY_LRU_LOCK:
                _CLOUD_QUERY_LRU[cloud_cache_key] = (
                    time.monotonic() + _CLOUD_QUERY_LRU_TTL_SECONDS,
                    list(embeddings[0]),
                    model_name,
                    actual_dims,
                )
                _CLOUD_QUERY_LRU.move_to_end(cloud_cache_key)
                while len(_CLOUD_QUERY_LRU) > _CLOUD_QUERY_LRU_MAXSIZE:
                    _CLOUD_QUERY_LRU.popitem(last=False)

        return EmbeddingResponse(
            embeddings=embeddings,
            model=model_name,
            dimensions=actual_dims,
            usage=data.get("usage", {}) if isinstance(data, dict) else {},
        )

    def get_model_info(self) -> Dict[str, Any]:
        model_info = self.MODELS_INFO.get(self.model, self.dimensions)

        if isinstance(model_info, dict):
            return {
                "model": self.model,
                "dimensions": model_info.get("default", self.dimensions),
                "supported_dimensions": model_info.get("dimensions", []),
                "supports_variable_dimensions": len(model_info.get("dimensions", [])) > 1,
                "multimodal": looks_like_multimodal_embedding_model(self.model),
                "provider": "openai_compatible",
            }
        else:
            return {
                "model": self.model,
                "dimensions": model_info or self.dimensions,
                "supports_variable_dimensions": False,
                "multimodal": looks_like_multimodal_embedding_model(self.model),
                "provider": "openai_compatible",
            }
