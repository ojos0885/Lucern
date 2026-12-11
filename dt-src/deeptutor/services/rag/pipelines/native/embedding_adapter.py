"""Native embedding adapter backed by DeepTutor's embedding service."""

from __future__ import annotations

import asyncio
from concurrent.futures import Future as ConcurrentFuture, ThreadPoolExecutor
from contextvars import ContextVar, copy_context
from dataclasses import dataclass
from ipaddress import ip_address
import logging
import threading
from typing import Any, Callable, List
from urllib.parse import urlsplit

from deeptutor.knowledge.indexing_run import IndexingCancelled, current_run
from deeptutor.services.config.provider_runtime import EMBEDDING_PROVIDERS
from deeptutor.services.embedding import EmbeddingConfig, get_embedding_client, get_embedding_config
from deeptutor.services.embedding.config import scoped_embedding_config
from deeptutor.services.embedding.local_retrieval_protocol import capability_url
from deeptutor.services.embedding.validation import validate_embedding_batch
from deeptutor.services.rag.chunk_types import NativeEmbeddingBase, Settings

from .config import chunk_geometry


@dataclass
class _IndexingProgress:
    total_batches: int
    provider_batch_size: int
    completed_batches: int = 0


_task_progress_callback: ContextVar[Callable[[int, int], None] | None] = ContextVar(
    "native_rag_progress_callback", default=None
)
_indexing_progress: ContextVar[_IndexingProgress | None] = ContextVar(
    "native_rag_indexing_progress", default=None
)


def _config_fingerprint(config: EmbeddingConfig) -> tuple[Any, ...]:
    """Return the settings fields that affect embedding adapter behavior."""
    return (
        getattr(config, "binding", None),
        getattr(config, "model", None),
        getattr(config, "dim", None),
        getattr(config, "effective_url", None) or getattr(config, "base_url", None),
        getattr(config, "api_version", None),
        getattr(config, "send_dimensions", None),
        getattr(config, "batch_size", 10),
    )


def _provider_batch_size(config: Any) -> int:
    """Use the same item cap as EmbeddingClient, including for local profiles."""
    provider = EMBEDDING_PROVIDERS.get(getattr(config, "binding", ""))
    provider_limit = provider.max_batch_items if provider else 256
    return max(1, min(getattr(config, "batch_size", 10), provider_limit))


def _uses_loopback_endpoint(config: Any) -> bool:
    """Restrict local padding optimization to explicit loopback destinations."""
    endpoint = getattr(config, "effective_url", None) or getattr(config, "base_url", None)
    if not isinstance(endpoint, str):
        return False
    try:
        parsed = urlsplit(endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return False
        if parsed.hostname.lower() == "localhost":
            return True
        return ip_address(parsed.hostname).is_loopback
    except ValueError:
        return False


def _check_indexing_run() -> None:
    """Cancellation is a durable run boundary, not a best-effort UI callback."""
    if run := current_run():
        run.check()


_WORKER_LOOP_LOCK = threading.Lock()
_WORKER_LOOP: asyncio.AbstractEventLoop | None = None
_WORKER_THREAD: threading.Thread | None = None
_WORKER_THREAD_ID: int | None = None


def _get_worker_event_loop() -> tuple[asyncio.AbstractEventLoop, int | None]:
    global _WORKER_LOOP, _WORKER_THREAD, _WORKER_THREAD_ID
    with _WORKER_LOOP_LOCK:
        if (
            _WORKER_LOOP is not None
            and not _WORKER_LOOP.is_closed()
            and _WORKER_THREAD is not None
            and _WORKER_THREAD.is_alive()
        ):
            return _WORKER_LOOP, _WORKER_THREAD_ID
        ready = threading.Event()
        holder: dict[str, Any] = {}

        def _runner() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            holder["loop"] = loop
            holder["tid"] = threading.get_ident()
            ready.set()
            try:
                loop.run_forever()
            finally:
                try:
                    loop.close()
                except Exception:
                    pass

        thread = threading.Thread(target=_runner, name="native-embed-loop", daemon=True)
        thread.start()
        ready.wait(timeout=5.0)
        _WORKER_LOOP = holder.get("loop")
        _WORKER_THREAD = thread
        _WORKER_THREAD_ID = holder.get("tid")
        if _WORKER_LOOP is None:
            raise RuntimeError("Failed to start persistent embedding worker event loop")
        return _WORKER_LOOP, _WORKER_THREAD_ID


def _run_coro_in_fresh_thread(coro):
    ctx = copy_context()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="native-embed-fallback") as pool:
        return pool.submit(ctx.run, asyncio.run, coro).result()


class CustomEmbedding(NativeEmbeddingBase):
    """Custom native embedding adapter for DeepTutor embedding providers."""

    def __init__(self, **kwargs):
        progress_cb = kwargs.pop("progress_callback", None)
        embedding_config = kwargs.pop("embedding_config", None)
        explicit_outer_batch = "embed_batch_size" in kwargs
        super().__init__(**kwargs)
        self._client: Any = None
        self._binding: Any = None
        self._model: Any = None
        self._fingerprint: Any = None
        self._outer_batch_override = self.embed_batch_size if explicit_outer_batch else None
        self._logger = logging.getLogger(__name__)
        self._progress_callback = progress_cb
        client = (
            get_embedding_client(embedding_config)
            if embedding_config is not None
            else get_embedding_client()
        )
        self._bind_client(client)

    def _bind_client(self, client: Any) -> None:
        if client is self._client:
            return
        self._client = client
        client_config = getattr(self._client, "config", None)
        self._binding = getattr(client_config, "binding", None)
        self._model = getattr(client_config, "model", None)
        if self._model:
            self.model_name = str(self._model)
        self._fingerprint = (
            _config_fingerprint(client_config) if client_config is not None else None
        )
        provider = EMBEDDING_PROVIDERS.get(self._binding)
        provider_limit = provider.max_batch_items if provider else 256
        self.embed_batch_size = (
            min(self._outer_batch_override, provider_limit)
            if self._outer_batch_override is not None
            else _provider_batch_size(client_config)
        )

    def matches_config(self, config: EmbeddingConfig) -> bool:
        """Return whether this adapter was created for the active config."""
        return self._fingerprint == _config_fingerprint(config)

    def refresh_client(self, config: EmbeddingConfig | None = None) -> Any:
        """Refresh the cached client if settings changed while the pipeline lived."""
        client = get_embedding_client(config) if config is not None else get_embedding_client()
        self._bind_client(client)
        return self._client

    def set_progress_callback(self, callback):
        """Set progress callback fn(batch_num, total_batches)."""
        self._progress_callback = callback

    def _query_cache_safe_adapter(self):
        if self.embeddings_cache is None:
            return self
        client = self.refresh_client()
        config = getattr(client, "config", None)
        provider = EMBEDDING_PROVIDERS.get(getattr(config, "binding", ""))
        endpoint = getattr(config, "effective_url", None) or getattr(config, "base_url", None)
        if (
            provider is not None
            and provider.adapter == "openai_compat"
            and not getattr(config, "api_version", None)
            and capability_url(endpoint, getattr(config, "model", None))
        ):
            return self.model_copy(update={"embeddings_cache": None})
        return self

    def get_query_embedding(self, query: str) -> List[float]:
        return super(CustomEmbedding, self._query_cache_safe_adapter()).get_query_embedding(query)

    async def aget_query_embedding(self, query: str) -> List[float]:
        return await super(CustomEmbedding, self._query_cache_safe_adapter()).aget_query_embedding(
            query
        )

    def get_text_embedding_batch(self, texts, show_progress=False, **kwargs):
        """Group local document inputs by length, then restore caller order."""
        _check_indexing_run()
        self.refresh_client()
        if (
            len(texts) <= self.embed_batch_size
            or self.embeddings_cache is not None
            or not _uses_loopback_endpoint(getattr(self._client, "config", None))
        ):
            return super().get_text_embedding_batch(texts, show_progress=show_progress, **kwargs)
        order = sorted(range(len(texts)), key=lambda index: -len(texts[index]))
        grouped = [texts[index] for index in order]
        embeddings = super().get_text_embedding_batch(grouped, show_progress=show_progress, **kwargs)
        if len(embeddings) != len(texts):
            raise ValueError("Embedding result count differs after local length grouping")
        inverse = [0] * len(order)
        for sorted_index, original_index in enumerate(order):
            inverse[original_index] = sorted_index
        return [embeddings[index] for index in inverse]

    def __call__(self, nodes, **kwargs):
        """Count provider batches across the full split-node set once."""
        _check_indexing_run()
        self.refresh_client()
        callback = _task_progress_callback.get() or self._progress_callback
        if callback is None or not nodes:
            return super().__call__(nodes, **kwargs)
        config = getattr(self._client, "config", None)
        batch_size = _provider_batch_size(config)
        outer_size = self.embed_batch_size
        total_batches = sum(
            (min(outer_size, len(nodes) - start) + batch_size - 1) // batch_size
            for start in range(0, len(nodes), outer_size)
        )
        token = _indexing_progress.set(
            _IndexingProgress(total_batches=total_batches, provider_batch_size=batch_size)
        )
        try:
            try:
                callback(0, total_batches)
            except IndexingCancelled:
                raise
            except Exception:
                self._logger.warning("Embedding start callback failed", exc_info=True)
            return super().__call__(nodes, **kwargs)
        finally:
            _indexing_progress.reset(token)

    @classmethod
    def class_name(cls) -> str:
        return "custom_embedding"

    def _run_in_new_loop(self, coro):
        """Run an async coroutine from sync context on the persistent worker event loop."""
        try:
            asyncio.get_running_loop()
            return _run_coro_in_fresh_thread(coro)
        except RuntimeError:
            pass
        try:
            worker_loop, worker_tid = _get_worker_event_loop()
        except Exception:
            worker_loop, worker_tid = None, None
        if worker_loop is None:
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(coro)
            finally:
                loop.close()
        if threading.get_ident() == worker_tid:
            return _run_coro_in_fresh_thread(coro)

        ctx = copy_context()
        done: ConcurrentFuture[Any] = ConcurrentFuture()

        def _schedule() -> None:
            if not done.set_running_or_notify_cancel():
                coro.close()
                return
            try:
                task = worker_loop.create_task(coro)
            except BaseException as exc:
                done.set_exception(exc)
                return

            def _on_done(fut: asyncio.Task[Any]) -> None:
                if fut.cancelled():
                    done.cancel()
                elif (exc := fut.exception()) is not None:
                    done.set_exception(exc)
                else:
                    done.set_result(fut.result())

            task.add_done_callback(_on_done)

        try:
            worker_loop.call_soon_threadsafe(ctx.run, _schedule)
        except RuntimeError:
            try:
                asyncio.get_running_loop()
                return _run_coro_in_fresh_thread(coro)
            except RuntimeError:
                loop = asyncio.new_event_loop()
                try:
                    return loop.run_until_complete(coro)
                finally:
                    loop.close()
        return done.result()

    async def _aget_query_embedding(self, query: str) -> List[float]:
        client = self.refresh_client()
        embeddings = await client.embed([query], input_type="search_query")
        return validate_embedding_batch(
            embeddings,
            expected_count=1,
            binding=self._binding,
            model=self._model,
        )[0]

    async def _aget_text_embedding(self, text: str) -> List[float]:
        client = self.refresh_client()
        embeddings = await client.embed([text], input_type="search_document")
        return validate_embedding_batch(
            embeddings,
            expected_count=1,
            binding=self._binding,
            model=self._model,
        )[0]

    async def _aget_text_embeddings(self, texts: List[str]) -> List[List[float]]:
        _check_indexing_run()
        client = self.refresh_client()
        callback = _task_progress_callback.get() or self._progress_callback
        progress = _indexing_progress.get()
        if progress is not None and callback is not None:
            offset = progress.completed_batches
            sink = callback

            def report(batch_num: int, _total_batches: int) -> None:
                sink(offset + batch_num, progress.total_batches)

            callback = report
        embeddings = await client.embed(
            texts,
            progress_callback=callback,
            input_type="search_document",
        )
        _check_indexing_run()
        if progress is not None:
            progress.completed_batches += (
                len(texts) + progress.provider_batch_size - 1
            ) // progress.provider_batch_size
        return validate_embedding_batch(
            embeddings,
            expected_count=len(texts),
            binding=self._binding,
            model=self._model,
        )

    def _get_query_embedding(self, query: str) -> List[float]:
        return self._run_in_new_loop(self._aget_query_embedding(query))

    def _get_text_embedding(self, text: str) -> List[float]:
        return self._run_in_new_loop(self._aget_text_embedding(text))

    def _get_text_embeddings(self, texts: List[str]) -> List[List[float]]:
        self._logger.info(f"Embedding {len(texts)} text chunks...")
        result = self._run_in_new_loop(self._aget_text_embeddings(texts))
        self._logger.info(f"Embedding complete: {len(result)} vectors")
        return result


_operation_adapter: ContextVar[CustomEmbedding | None] = ContextVar(
    "native_rag_embedding", default=None
)


def current_embedding():
    if scoped_embedding_config() is not None and _operation_adapter.get() is not None:
        return _operation_adapter.get()
    return Settings.embed_model


_settings_lock = threading.Lock()


def bind_operation_embedding(adapter: CustomEmbedding) -> None:
    _operation_adapter.set(adapter)


def configure_llamaindex_settings(logger=None) -> CustomEmbedding | None:
    """Configure global embedding/chunk settings for DeepTutor's active embedding config."""
    embedding_cfg = get_embedding_config()

    with _settings_lock:
        scoped = scoped_embedding_config() is not None
        current = None if scoped else getattr(Settings, "_embed_model", None)
        configured = False
        if isinstance(current, CustomEmbedding) and current.matches_config(embedding_cfg):
            current.refresh_client(embedding_cfg)
            adapter = current
        else:
            adapter = CustomEmbedding(embedding_config=embedding_cfg)
            if not scoped:
                Settings.embed_model = adapter
            configured = True
        chunk_size, chunk_overlap = chunk_geometry()
        Settings.chunk_size = chunk_size
        Settings.chunk_overlap = chunk_overlap

    if logger is not None:
        message = (
            f"Native RAG configured: embedding={embedding_cfg.model} "
            f"({embedding_cfg.dim}D, {embedding_cfg.binding}), chunk_size={chunk_size}"
        )
        if configured:
            logger.info(message)
        else:
            logger.debug(message)

    return adapter if scoped else None


configure_native_settings = configure_llamaindex_settings


def set_progress_callback(callback) -> None:
    """Bind a callback to this indexing context, not a shared adapter slot."""
    _task_progress_callback.set(callback)


async def verify_embedding_connectivity(logger=None) -> None:
    """Quick smoke-test to catch embedding config/network issues before indexing."""
    if logger is not None:
        logger.info("Verifying embedding API connectivity...")
    try:
        client = get_embedding_client()
        result = await client.embed(["connectivity test"])
        validated = validate_embedding_batch(
            result,
            expected_count=1,
            binding=getattr(client.config, "binding", None),
            model=getattr(client.config, "model", None),
        )
        if logger is not None:
            logger.info(f"Embedding API OK (returned {len(validated[0])}-dim vector)")
    except Exception as exc:
        if logger is not None:
            logger.error(f"Embedding API connectivity check failed: {exc}")
        raise RuntimeError(
            f"Cannot reach embedding API. Please check your embedding configuration. Error: {exc}"
        ) from exc


__all__ = [
    "CustomEmbedding",
    "bind_operation_embedding",
    "configure_llamaindex_settings",
    "configure_native_settings",
    "current_embedding",
    "set_progress_callback",
    "verify_embedding_connectivity",
]
