"""Unified embedding client backed by normalized provider runtime config."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager
import hashlib
import logging
import os
import threading
import time
from typing import Any, Dict, List, Optional

from deeptutor.services.config.embedding_endpoint import (
    redact_embedding_endpoint_for_display,
)
from deeptutor.services.config.provider_runtime import (
    EMBEDDING_PROVIDERS,
    embedding_endpoint_validation_error,
)
from deeptutor.services.embedding.local_retrieval_protocol import capability_url

from .adapters import (
    ADAPTER_BACKENDS,
    BaseEmbeddingAdapter,
    EmbeddingProviderError,
    EmbeddingRequest,
)
from .config import EmbeddingConfig, get_embedding_config
from .validation import validate_embedding_batch


_QUERY_LRU_LOCK = threading.RLock()
_QUERY_LRU: OrderedDict[tuple[Any, ...], tuple[float, list[float]]] = OrderedDict()
_QUERY_LRU_MAXSIZE = 512
_QUERY_LRU_TTL_SECONDS = 600.0
_QUERY_LRU_MAX_CHARS = 2048


def clear_embedding_query_cache() -> None:
    """Clear process-local search_query embedding LRU cache."""
    with _QUERY_LRU_LOCK:
        _QUERY_LRU.clear()


def _resolve_adapter_class(binding: str) -> type[BaseEmbeddingAdapter]:
    provider = (binding or "").strip().lower()
    spec = EMBEDDING_PROVIDERS.get(provider)
    if spec is None:
        supported = sorted(EMBEDDING_PROVIDERS.keys())
        raise ValueError(
            f"Unknown embedding binding: '{binding}'. Supported: {', '.join(supported)}"
        )
    cls = ADAPTER_BACKENDS.get(spec.adapter)
    if cls is None:
        raise ValueError(
            f"No adapter registered for backend '{spec.adapter}' (binding='{binding}')"
        )
    return cls


def _embed_concurrency(total_batches: int) -> int:
    """Provider-batch concurrency (DEEPTUTOR_PATCH: parallel_embedding)."""
    raw = os.getenv("DEEPTUTOR_EMBED_CONCURRENCY", "4").strip() or "4"
    try:
        value = int(raw)
    except ValueError:
        value = 4
    return max(1, min(value, 32, max(1, total_batches)))


class EmbeddingClient:
    """Unified embedding client for RAG and retrieval services."""

    # 全局发帖节流：KB reindex 时 LlamaIndex 用线程池并发调 embedding，
    # 每个线程经 _run_in_new_loop 跑独立 event loop——asyncio.Lock 绑定
    # 创建时的 loop，跨 loop 既不互斥还会挂死。必须用线程级锁。
    _spacing_lock: Any = None
    _last_request_monotonic: float = 0.0
    _thread_guard = threading.Lock()

    @classmethod
    def _global_spacing_lock(cls):
        with cls._thread_guard:
            if cls._spacing_lock is None:
                cls._spacing_lock = threading.Lock()
        return cls._spacing_lock

    @staticmethod
    @asynccontextmanager
    async def _hold_spacing_lock():
        """Acquire the cross-thread lock without blocking the current loop."""
        import asyncio

        lock = EmbeddingClient._global_spacing_lock()
        while not lock.acquire(blocking=False):
            await asyncio.sleep(0.05)
        try:
            yield
        finally:
            lock.release()

    async def _wait_for_request_slot(self) -> None:
        """Space request starts across threads/loops without serializing HTTP.

        Text and multimodal calls share the same clock. No delay means no
        throttling; adapters still enforce their own concurrency/retry policy.
        """
        import asyncio
        from time import monotonic

        delay = self.config.batch_delay
        if delay <= 0:
            return
        async with EmbeddingClient._hold_spacing_lock():
            next_start = EmbeddingClient._last_request_monotonic + delay
            while (remaining := next_start - monotonic()) > 0:
                await asyncio.sleep(remaining)
            EmbeddingClient._last_request_monotonic = monotonic()

    def __init__(self, config: Optional[EmbeddingConfig] = None):
        self.config = config or get_embedding_config()
        self.logger = logging.getLogger(__name__)
        endpoint = self.config.effective_url or self.config.base_url
        problem = embedding_endpoint_validation_error(self.config.binding, endpoint)
        if problem:
            displayed_endpoint = redact_embedding_endpoint_for_display(endpoint)
            raise ValueError(
                f"{problem} Current Settings endpoint is {displayed_endpoint!r}. "
                "DeepTutor sends embedding requests to the Settings URL exactly; "
                "update the visible Endpoint URL instead of relying on hidden path appending."
            )
        adapter_class = _resolve_adapter_class(self.config.binding)
        self.adapter = adapter_class(
            {
                "api_key": self.config.api_key,
                "base_url": self.config.effective_url or self.config.base_url,
                "api_version": self.config.api_version,
                "model": self.config.model,
                "dimensions": self.config.dim,
                "send_dimensions": self.config.send_dimensions,
                "request_timeout": self.config.request_timeout,
                "extra_headers": self.config.extra_headers or {},
            }
        )
        self.logger.info(
            f"Initialized embedding client with {self.config.binding} adapter "
            f"(model: {self.config.model}, dimensions: {self.config.dim})"
        )

    async def embed(
        self,
        texts: List[str],
        progress_callback=None,
        *,
        input_type: str | None = None,
    ) -> List[List[float]]:
        """Embed text batches, optionally identifying their retrieval role."""
        if not texts:
            return []

        # Only adapters that opted in receive the role. Forwarding it to every
        # backend would change the request Jina has always sent (no `task`) and
        # silently invalidate the indexes built from it.
        role = input_type if getattr(self.adapter, "SUPPORTS_INPUT_TYPE", False) else None
        is_query = input_type == "search_query" and len(texts) == 1
        endpoint = self.config.effective_url or self.config.base_url
        query_cache_key: tuple[Any, ...] | None = None
        if (
            is_query
            and len(texts[0]) <= _QUERY_LRU_MAX_CHARS
            and not self.config.extra_headers
            and capability_url(endpoint, self.config.model) is None
        ):
            raw_key = self.config.api_key
            if isinstance(raw_key, list):
                key_material = "|".join(str(k) for k in raw_key)
            else:
                key_material = str(raw_key or "")
            key_hash = hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:16]
            query_cache_key = (
                self.config.binding,
                endpoint or "",
                self.config.model,
                self.config.dim or 0,
                self.config.send_dimensions,
                self.config.api_version or "",
                key_hash,
                texts[0],
            )
            now = time.monotonic()
            with _QUERY_LRU_LOCK:
                cached_entry = _QUERY_LRU.get(query_cache_key)
                if cached_entry is not None:
                    exp, vec = cached_entry
                    if now < exp:
                        _QUERY_LRU.move_to_end(query_cache_key)
                        if progress_callback:
                            try:
                                progress_callback(1, 1)
                            except Exception as exc:
                                self.logger.warning(
                                    "Embedding progress callback failed (batch 1/1): %s",
                                    exc,
                                    exc_info=True,
                                )
                        return [list(vec)]
                    _QUERY_LRU.pop(query_cache_key, None)

        # Clamp configured batch size against the provider's per-request item
        # cap. SiliconFlow Qwen3 family caps at 32; DashScope at 20; others
        # have generous defaults. Without this clamp, indexing a doc with many
        # chunks fails on the second batch even when "Test connection" passes.
        spec = EMBEDDING_PROVIDERS.get(self.config.binding)
        provider_max = spec.max_batch_items if spec else 256
        batch_size = max(1, min(self.config.batch_size, provider_max))
        if batch_size < self.config.batch_size:
            self.logger.info(
                f"Clamped batch_size {self.config.batch_size} -> {batch_size} "
                f"(provider '{self.config.binding}' max={provider_max})"
            )
        all_embeddings: List[List[float]] = []
        expected_dim: int | None = None

        total_batches = (len(texts) + batch_size - 1) // batch_size
        batches = [
            (i, start, texts[start : start + batch_size])
            for i, start in enumerate(range(0, len(texts), batch_size))
        ]
        # DEEPTUTOR_PATCH: parallel_embedding
        concurrency = _embed_concurrency(total_batches)
        semaphore = asyncio.Semaphore(concurrency)

        completed = 0

        async def _embed_batch(i: int, start: int, batch: List[str]):
            nonlocal expected_dim, completed
            request = EmbeddingRequest(
                texts=batch,
                model=self.config.model,
                dimensions=self.config.dim or None,
                input_type=role,
                is_query=is_query,
            )
            async with semaphore:
                breaker_open_fn = getattr(self.adapter, "is_loopback_breaker_open", None)
                try:
                    if callable(breaker_open_fn) and breaker_open_fn():
                        response = await self.adapter.embed(request)
                    else:
                        from deeptutor.services.media_budget import media_attempt

                        with media_attempt(
                            "embedding", self.config, sum(len(t.encode("utf8")) for t in batch), "bytes"
                        ) as meter:
                            await self._wait_for_request_slot()
                            response = await self.adapter.embed(request)
                            counts = getattr(response, "usage", None)
                            if isinstance(counts, dict):
                                meter["total_tokens"] = counts.get("total_tokens")
                    validated = validate_embedding_batch(
                        response.embeddings,
                        expected_count=len(batch),
                        binding=self.config.binding,
                        model=self.config.model,
                        batch_index=i + 1,
                        total_batches=total_batches,
                        start_index=start,
                    )
                    batch_dim = len(validated[0]) if validated else 0
                    if expected_dim is None:
                        expected_dim = batch_dim
                    elif batch_dim != expected_dim:
                        raise ValueError(
                            "Embedding provider returned inconsistent vector dimensions "
                            f"across batches (binding={self.config.binding}, "
                            f"model={self.config.model}): expected {expected_dim}, "
                            f"got {batch_dim} in batch {i + 1}/{total_batches}. "
                            "Use a single embedding model/dimension and re-index the knowledge base."
                        )
                except Exception as exc:
                    exc_text = str(exc)
                    is_loopback_fast_fail = (
                        isinstance(exc, EmbeddingProviderError)
                        and (
                            "circuit breaker open" in exc_text
                            or "Loopback embedding endpoint unreachable" in exc_text
                        )
                    ) or (
                        isinstance(exc, (ConnectionError, TimeoutError))
                        and (
                            "circuit breaker open" in exc_text
                            or "Cannot connect to Ollama" in exc_text
                            or (callable(breaker_open_fn) and breaker_open_fn())
                        )
                    )
                    if is_loopback_fast_fail:
                        self.logger.warning(
                            "Embedding fast-failed on loopback endpoint "
                            "(binding=%s, model=%s): %s",
                            self.config.binding,
                            self.config.model,
                            exc,
                        )
                    else:
                        self.logger.error(
                            "Embedding batch failed (binding=%s, model=%s, batch_index=%s/%s, "
                            "batch_items=%s, longest_chunk_chars=%s): %s",
                            self.config.binding,
                            self.config.model,
                            i + 1,
                            total_batches,
                            len(batch),
                            max((len(t) for t in batch), default=0),
                            exc,
                            exc_info=True,
                        )
                    raise
                # Validation runs before releasing this batch slot, so malformed
                # responses fail promptly and queued work can be cancelled.
                completed += 1
                if progress_callback:
                    try:
                        progress_callback(completed, total_batches)
                    except Exception as exc:
                        self.logger.warning(
                            "Embedding progress callback failed (batch %s/%s): %s",
                            completed,
                            total_batches,
                            exc,
                            exc_info=True,
                        )
            return i, validated

        tasks = [asyncio.create_task(_embed_batch(*item)) for item in batches]
        try:
            gathered = await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        for _, validated in sorted(gathered, key=lambda item: item[0]):
            all_embeddings.extend(validated)

        if query_cache_key is not None and len(all_embeddings) == 1 and all_embeddings[0]:
            with _QUERY_LRU_LOCK:
                _QUERY_LRU[query_cache_key] = (
                    time.monotonic() + _QUERY_LRU_TTL_SECONDS,
                    list(all_embeddings[0]),
                )
                _QUERY_LRU.move_to_end(query_cache_key)
                while len(_QUERY_LRU) > _QUERY_LRU_MAXSIZE:
                    _QUERY_LRU.popitem(last=False)

        self.logger.debug(
            f"Generated {len(all_embeddings)} embeddings using "
            f"{self.config.binding} (batch_size={batch_size})"
        )
        return all_embeddings

    def supports_multimodal_contents(self) -> bool:
        """Return whether the configured adapter/model accepts multimodal contents."""
        try:
            info = self.adapter.get_model_info()
            if "multimodal" in info:
                return bool(info.get("multimodal"))
        except Exception:
            pass

        spec = EMBEDDING_PROVIDERS.get(self.config.binding)
        return bool(spec and spec.multimodal)

    async def embed_contents(
        self,
        contents: List[Dict[str, Any]],
        *,
        progress_callback=None,
    ) -> List[List[float]]:
        """Embed provider-agnostic multimodal content items.

        ``contents`` uses the same simple contract as ``EmbeddingRequest``:
        ``[{"text": "..."}, {"image": "data:...|url"}, {"video": "..."}]``.
        All batches in one call must return the same vector dimension.
        """
        if not contents:
            return []
        if not self.supports_multimodal_contents():
            raise ValueError(
                "Configured embedding provider/model does not support multimodal contents."
            )

        spec = EMBEDDING_PROVIDERS.get(self.config.binding)
        provider_max = spec.max_batch_items if spec else 256
        batch_size = max(1, min(self.config.batch_size, provider_max))
        all_embeddings: List[List[float]] = []
        total_batches = (len(contents) + batch_size - 1) // batch_size
        expected_dim: int | None = None

        for i, start in enumerate(range(0, len(contents), batch_size)):
            batch = contents[start : start + batch_size]
            request = EmbeddingRequest(
                texts=[],
                model=self.config.model,
                dimensions=self.config.dim or None,
                contents=batch,
                enable_fusion=False,
            )
            from deeptutor.services.media_budget import media_attempt

            with media_attempt("embedding", self.config, len(batch), "items") as meter:
                await self._wait_for_request_slot()
                response = await self.adapter.embed(request)
                counts = getattr(response, "usage", None)
                if isinstance(counts, dict):
                    meter["total_tokens"] = counts.get("total_tokens")
            validated = validate_embedding_batch(
                response.embeddings,
                expected_count=len(batch),
                binding=self.config.binding,
                model=self.config.model,
                batch_index=i + 1,
                total_batches=total_batches,
                start_index=start,
            )
            batch_dim = len(validated[0]) if validated else 0
            if expected_dim is None:
                expected_dim = batch_dim
            elif batch_dim != expected_dim:
                raise ValueError(
                    "Embedding provider returned inconsistent vector dimensions "
                    f"across batches (binding={self.config.binding}, "
                    f"model={self.config.model}): expected {expected_dim}, "
                    f"got {batch_dim} in batch {i + 1}/{total_batches}. "
                    "Use a single embedding model/dimension and re-index the knowledge base."
                )
            all_embeddings.extend(validated)

            if progress_callback:
                try:
                    progress_callback(i + 1, total_batches)
                except Exception as exc:
                    # Same contract as embed(): log and continue, so a broken
                    # progress sink cannot stall multimodal indexing invisibly.
                    self.logger.warning(
                        f"Embedding progress callback failed "
                        f"(batch {i + 1}/{total_batches}): {exc}",
                        exc_info=True,
                    )

        return all_embeddings

    def embed_sync(self, texts: List[str]) -> List[List[float]]:
        import asyncio

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.embed(texts))

        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor() as executor:
            future = executor.submit(asyncio.run, self.embed(texts))
            return future.result()


_client: Optional[EmbeddingClient] = None


def get_embedding_client(config: Optional[EmbeddingConfig] = None) -> EmbeddingClient:
    global _client
    resolved_config = config or get_embedding_config()
    client = _client
    if client is None or client.config != resolved_config:
        client = EmbeddingClient(resolved_config)
        _client = client
    # Each caller retains its own client even if another worker changes the cache.
    return client


def reset_embedding_client() -> None:
    global _client
    _client = None
    clear_embedding_query_cache()
