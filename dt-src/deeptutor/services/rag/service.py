"""Unified RAG service entry point."""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
import os
from pathlib import Path
import shutil
from typing import Any, Dict, List, Optional

from deeptutor.runtime.home import get_runtime_data_root

from .embedding_binding import with_kb_embedding
from .factory import DEFAULT_PROVIDER, get_pipeline, list_pipelines, normalize_provider_name
from .provider_binding import resolve_bound_provider

logger = logging.getLogger(__name__)

DEFAULT_KB_BASE_DIR = str(get_runtime_data_root() / "knowledge_bases")


class RAGService:
    """Unified RAG service that routes to a KB's bound pipeline.

    The provider is resolved per knowledge base: an explicit ``provider`` passed
    to the constructor wins (used at create time); otherwise it is read from
    DeepTutor's authoritative KB config, with metadata as a legacy fallback.
    """

    def __init__(
        self,
        kb_base_dir: Optional[str] = None,
        provider: Optional[str] = None,
    ):
        self.logger = logging.getLogger(__name__)
        if kb_base_dir is None:
            try:
                from deeptutor.services.path_service import get_path_service

                kb_base_dir = str(get_path_service().get_knowledge_bases_root())
            except Exception:
                self.logger.warning(
                    "RAGService falling back to DEFAULT_KB_BASE_DIR (%s); "
                    "this should only happen in single-user / CLI mode. "
                    "Multi-user requests must reach this path with an explicit kb_base_dir.",
                    DEFAULT_KB_BASE_DIR,
                )
                kb_base_dir = DEFAULT_KB_BASE_DIR
        self.kb_base_dir = kb_base_dir
        self._provider_override = normalize_provider_name(provider) if provider else None
        # ``self.provider`` kept for callers that read it directly; the real
        # selection happens per kb_name in ``_resolve_provider``.
        self.provider = self._provider_override or DEFAULT_PROVIDER
        self._pipelines: dict[str, Any] = {}

    def _resolve_provider(self, kb_name: Optional[str]) -> str:
        """Pick the provider for ``kb_name`` from DeepTutor's binding."""
        if self._provider_override:
            return self._provider_override
        return resolve_bound_provider(self.kb_base_dir, kb_name)

    def _get_pipeline(self, provider: str):
        if provider not in self._pipelines:
            self._pipelines[provider] = get_pipeline(name=provider, kb_base_dir=self.kb_base_dir)
        return self._pipelines[provider]

    @with_kb_embedding
    async def initialize(self, kb_name: str, file_paths: List[str], **kwargs) -> bool:
        return await self._index(kb_name, file_paths, "initialize", kwargs)

    @with_kb_embedding
    async def add_documents(self, kb_name: str, file_paths: List[str], **kwargs) -> bool:
        return await self._index(kb_name, file_paths, "add_documents", kwargs)

    async def _index(self, kb_name, file_paths, method, kwargs):
        from deeptutor.knowledge.indexing_run import IndexingRun, current_run

        from .index_probe import latest_ready_provider_version
        from .kb_paths import resolve_kb_dir

        provider = self._resolve_provider(kb_name)
        pipeline = self._get_pipeline(provider)
        operation = getattr(pipeline, method, None) or pipeline.initialize
        if (outer := current_run()) is not None:
            outer.check()
            result = await operation(kb_name=kb_name, file_paths=file_paths, **kwargs)
            outer.check()
            return result
        task_id = kwargs.pop("task_id", "")
        # T16: a resumed run keeps the documents an interrupted run had already
        # finished, so the journal (and the UI's per-document list) stays the
        # complete picture instead of only the leftover work.
        seed_documents = kwargs.pop("seed_documents", None)
        resume_of = kwargs.pop("resume_of", "")
        async with IndexingRun(
            resolve_kb_dir(self.kb_base_dir, kb_name),
            file_paths,
            task_id=task_id,
            action="upload" if method == "add_documents" else "rebuild",
            provider=provider,
            seed_documents=seed_documents,
            resume_of=resume_of,
        ) as run:
            run.check()
            receipt_callback = kwargs.get("indexed_file_callback")

            def indexed(paths):
                for path in paths:
                    run.document(Path(path), "completed")
                if receipt_callback:
                    receipt_callback(paths)

            kwargs["indexed_file_callback"] = indexed
            callback = kwargs.get("progress_callback")
            phase_callback = kwargs.get("phase_callback")

            def progress(current, total):
                run.phase("embedding", current=current, total=total)
                # LlamaIndex emits 0/N before the first request, then actual
                # completed batches. The first provider call belongs to the
                # embedding clock, rather than the preceding chunking phase.
                if phase_callback:
                    try:
                        phase_callback("embedding")
                    except Exception:
                        self.logger.debug("phase callback failed", exc_info=True)
                if callback:
                    callback(current, total)

            kwargs["progress_callback"] = progress
            success = await operation(kb_name=kb_name, file_paths=file_paths, **kwargs)
            # Published providers can no longer honour a late user cancel,
            # but deletion/replacement must always invalidate their receipts.
            if run.data.get("usable_version"):
                run.assert_owner()
            else:
                run.check()
            if not success:
                return False
            version = latest_ready_provider_version(run.kb_dir, provider)
            if version is None:
                raise RuntimeError("Index output did not pass the provider readiness check.")
            partial = any(
                doc.get("status") in {"failed", "unknown", "pending", "parsing", "embedding", "prepared"}
                for doc in run.data["documents"].values()
            )
            run.finish("partial" if partial else "completed", version=version.get("version"))
            return True

    @with_kb_embedding
    async def search(
        self,
        query: str,
        kb_name: str,
        event_sink=None,
        rewrite: bool | None = None,
        **kwargs,
    ) -> Dict[str, Any]:
        provider = self._resolve_provider(kb_name)
        from .factory import PAGEINDEX_OSS_PROVIDER
        from .native_search import search_registered

        native = await search_registered(self.kb_base_dir, kb_name, query, provider, kwargs)
        if native is not None:
            await self._emit_tool_event(
                event_sink,
                "status",
                "Searched the document index",
                {"provider": "document_ir", "retrieval_stage": native["retrieval_stage"]},
            )
            return native

        # Legacy pipeline path: translate optional doc_role into document_keys when supported,
        # and pop doc_role/doc_roles so legacy search() implementations never fail on unknown kwargs.
        legacy_doc_role = kwargs.pop("doc_role", None)
        kwargs.pop("doc_roles", None)
        if legacy_doc_role and kwargs.get("document_keys") is None:
            from deeptutor.knowledge.doc_roles import (
                resolve_doc_role_filter,
                resolve_kb_document_roles,
            )

            from .kb_paths import resolve_kb_dir

            target_roles = resolve_doc_role_filter(str(legacy_doc_role))
            if target_roles is not None:
                kb_dir = resolve_kb_dir(self.kb_base_dir, kb_name)
                roles_map, _ = await asyncio.to_thread(resolve_kb_document_roles, kb_dir)
                matched_keys = [rel for rel, r in roles_map.items() if r in target_roles]
                if not matched_keys:
                    return {
                        "query": query,
                        "content": "",
                        "answer": "",
                        "sources": [],
                        "abstained": True,
                        "provider": provider,
                        "pool_isolation": {
                            "mode": "explicit",
                            "requested_doc_role": str(legacy_doc_role),
                            "active_roles": sorted(target_roles),
                            "fallback_used": False,
                            "matched_docs": 0,
                        },
                    }
                kwargs["document_keys"] = matched_keys

        page_scoped = (
            str(kwargs.get("scope") or "").strip().lower() in {"section", "page", "page_range"}
            or kwargs.get("page_from") is not None or kwargs.get("page_to") is not None
        )
        if page_scoped and provider != DEFAULT_PROVIDER:
            return {
                "query": query, "content": "", "sources": [], "provider": provider,
                "error_type": "page_scope_unsupported",
                "answer": (
                    f"当前检索服务（{provider}）不能限定 PDF 物理页。"
                    "可在阅读器中打开指定页面，或选择带物理页索引的教材。"
                ),
            }

        if provider == PAGEINDEX_OSS_PROVIDER:
            message = (
                "PageIndex uses Reasoning as Retrieval. Read this knowledge base with "
                "its PageIndex tools inside an agent loop instead of RAGService.search()."
            )
            return {
                "query": query,
                "answer": message,
                "content": "",
                "sources": [],
                "provider": provider,
                "error_type": "reasoning_as_retrieval_required",
            }

        pipeline = await asyncio.to_thread(self._get_pipeline, provider)
        if (
            kwargs.get("document_keys") is not None
            and getattr(pipeline, "supports_document_scope", False) is not True
        ):
            return {
                "query": query,
                "answer": "This backend cannot restrict retrieval to selected documents. "
                "Use a knowledge base with document-scoped retrieval support.",
                "content": "",
                "sources": [],
                "provider": provider,
                "error_type": "document_scope_unsupported",
            }

        # Query rewrite layer (fail-open). ``maybe_rewrite`` reads runtime
        # settings when ``rewrite`` is None, honors an explicit True/False
        # override, and returns ``(original, None)`` when the layer is off, so
        # provenance is only attached when a rewrite actually ran.
        from deeptutor.services.rag.query_rewrite import STRATEGY_MULTI_QUERY, maybe_rewrite

        effective_query, rewrite_outcome = await maybe_rewrite(query, rewrite=rewrite)
        if rewrite_outcome is not None:
            label = (
                f"Expanded query ({len(rewrite_outcome.queries)} variants)"
                if rewrite_outcome.strategy == STRATEGY_MULTI_QUERY
                and len(rewrite_outcome.queries) > 1
                else f"Rewritten query: {rewrite_outcome.rewritten}"
            )
            await self._emit_tool_event(
                event_sink,
                "status",
                label,
                {
                    "query": query,
                    "rewrite_outcome": rewrite_outcome.to_dict(),
                    "trace_layer": "summary",
                },
            )

        with self._capture_raw_logs(event_sink):
            await self._emit_tool_event(
                event_sink,
                "status",
                f"Query: {query}",
                {"query": query, "kb_name": kb_name, "trace_layer": "summary"},
            )

            self.logger.info(f"Searching KB '{kb_name}' with query: {query[:50]}...")

            await self._emit_tool_event(
                event_sink,
                "status",
                f"Retrieving from knowledge base '{kb_name}'...",
                {"provider": provider, "trace_layer": "summary"},
            )

            if (
                rewrite_outcome is not None
                and rewrite_outcome.strategy == STRATEGY_MULTI_QUERY
                and len(rewrite_outcome.queries) > 1
            ):
                result = await self._multi_query_search(
                    pipeline=pipeline,
                    original_query=query,
                    queries=rewrite_outcome.queries,
                    kb_name=kb_name,
                    kwargs=kwargs,
                )
            else:
                result = await pipeline.search(query=effective_query, kb_name=kb_name, **kwargs)

            if "query" not in result:
                result["query"] = query
            if "answer" not in result and "content" in result:
                result["answer"] = result["content"]
            if "content" not in result and "answer" in result:
                result["content"] = result["answer"]
            # The service is authoritative about which engine ran (resolved from
            # the KB's binding), so it overwrites whatever the pipeline reports.
            result["provider"] = provider
            if rewrite_outcome is not None:
                result["query_rewrite"] = rewrite_outcome.to_dict()

            if result.get("error_type") or result.get("needs_reindex"):
                await self._emit_tool_event(
                    event_sink,
                    "status",
                    result.get("answer") or result.get("content") or "RAG search failed.",
                    {
                        "provider": provider,
                        "kb_name": kb_name,
                        "trace_layer": "summary",
                        "call_state": "error",
                        "error_type": result.get("error_type"),
                        "needs_reindex": bool(result.get("needs_reindex")),
                    },
                )
                return result

            answer = result.get("answer") or result.get("content") or ""
            await self._emit_tool_event(
                event_sink,
                "status",
                f"Retrieved {len(answer)} characters of grounded context.",
                {
                    "provider": provider,
                    "kb_name": kb_name,
                    "trace_layer": "summary",
                },
            )

            # L1 memory trace — best-effort, never blocks the search path.
            try:
                from deeptutor.services.memory import get_memory_store
                from deeptutor.services.memory.trace import TraceEvent

                await get_memory_store().emit(
                    TraceEvent.new(
                        "kb",
                        "query",
                        {
                            "query": query,
                            "kb_name": kb_name,
                            "answer_chars": len(answer),
                        },
                    )
                )
            except Exception as exc:
                logger.debug("service:L311 fallback skipped: %s", exc)

            return result

    @staticmethod
    def _source_dedupe_key(source: dict[str, Any]) -> str:
        chunk_id = str(source.get("chunk_id") or "").strip()
        if chunk_id:
            return f"chunk:{chunk_id}"
        doc_key = str(source.get("document_key") or source.get("source") or "").strip()
        page = source.get("physical_page") or source.get("page") or ""
        sha = str(source.get("evidence_sha256") or "").strip()
        if sha:
            return f"sha:{doc_key}:{page}:{sha}"
        snippet = str(source.get("content") or source.get("evidence_text") or "")[:100]
        return f"text:{doc_key}:{page}:{snippet}"

    @classmethod
    def _fuse_multi_query_results(
        cls,
        original_query: str,
        results: list[dict[str, Any]],
        *,
        top_k: int,
        rrf_k: int = 60,
    ) -> dict[str, Any]:
        """Fuse ranked source lists from multiple query variants using RRF."""
        valid = [
            res
            for res in results
            if isinstance(res, dict) and not res.get("error_type") and not res.get("needs_reindex")
        ]
        if not valid:
            return results[0] if results else {"query": original_query, "content": "", "answer": "", "sources": []}
        if len(valid) == 1:
            return valid[0]

        scores: dict[str, float] = {}
        best_source: dict[str, dict[str, Any]] = {}
        for variant_idx, res in enumerate(valid):
            # Give the original user query (index 0) a slight edge so recall can never regress.
            weight = 1.15 if variant_idx == 0 else 1.0
            for rank, src in enumerate(res.get("sources") or [], start=1):
                if not isinstance(src, dict):
                    continue
                key = cls._source_dedupe_key(src)
                scores[key] = scores.get(key, 0.0) + weight / (rrf_k + rank)
                if key not in best_source:
                    best_source[key] = dict(src)

        if not best_source:
            return valid[0]

        limit = max(1, int(top_k))
        ranked_keys = sorted(scores, key=lambda k: scores[k], reverse=True)[:limit]
        fused_sources: list[dict[str, Any]] = []
        context_parts: list[str] = []
        for idx, key in enumerate(ranked_keys, start=1):
            src = dict(best_source[key])
            src["rrf_score"] = round(scores[key], 5)
            fused_sources.append(src)
            title = str(src.get("title") or src.get("document_key") or f"Source {idx}")
            page = src.get("physical_page") or src.get("page")
            header = f"[{idx}] {title}" + (f" (p.{page})" if page else "")
            body = str(src.get("evidence_text") or src.get("content") or "").strip()
            if body:
                context_parts.append(f"{header}\n{body}")

        combined = "\n\n".join(context_parts) if context_parts else str(valid[0].get("content") or "")
        base = dict(valid[0])
        base["query"] = original_query
        base["content"] = combined
        base["answer"] = combined
        base["sources"] = fused_sources
        base["retrieval_method"] = "multi_query_rrf"
        return base

    async def _multi_query_search(
        self,
        *,
        pipeline: Any,
        original_query: str,
        queries: tuple[str, ...],
        kb_name: str,
        kwargs: dict[str, Any],
    ) -> dict[str, Any]:
        """Run up to 3 query variants concurrently and fuse via RRF."""
        sem = asyncio.Semaphore(3)

        async def _run_one(q: str) -> dict[str, Any]:
            async with sem:
                return await pipeline.search(query=q, kb_name=kb_name, **kwargs)

        raw = await asyncio.gather(*(_run_one(q) for q in queries[:3]), return_exceptions=True)
        results = [r for r in raw if isinstance(r, dict)]
        if not results:
            for item in raw:
                if isinstance(item, Exception):
                    raise item
            return {"query": original_query, "content": "", "answer": "", "sources": []}
        try:
            from .pipelines.native.config import default_top_k

            fallback_k = default_top_k()
        except Exception:
            fallback_k = 5
        top_k = int(kwargs.get("top_k") or fallback_k)
        return self._fuse_multi_query_results(original_query, results, top_k=top_k)

    async def _emit_tool_event(
        self,
        event_sink,
        event_type: str,
        message: str,
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        if event_sink is None:
            return
        await event_sink(event_type, message, metadata or {})

    def _capture_raw_logs(self, event_sink):
        if event_sink is None:
            return contextlib.nullcontext()

        from deeptutor.logging import ProcessLogEvent, capture_process_logs
        from deeptutor.logging.process_stream import ProcessLogHandler

        def should_skip_noisy_retrieve_log(event: ProcessLogEvent) -> bool:
            if event.level != "INFO":
                return False
            message = event.message.strip()
            logger_name = event.logger
            if logger_name == "nano-vectordb" and (
                message.startswith("Load ") or message.startswith("Init ")
            ):
                return True
            if (
                logger_name.startswith("deeptutor.services.embedding.")
                and (
                    message.startswith("Successfully generated ")
                    or message.startswith("Generated ")
                )
                and "embedding" in message.lower()
            ):
                return True
            return False

        def emit(event):
            if should_skip_noisy_retrieve_log(event):
                return None
            return self._emit_tool_event(
                event_sink,
                "raw_log",
                event.message,
                {
                    "level": event.level,
                    "logger": event.logger,
                    "timestamp": event.timestamp,
                    "trace_layer": "raw",
                    **event.context,
                },
            )

        @contextlib.contextmanager
        def capture_non_propagating_logs():
            handlers: list[tuple[logging.Logger, logging.Handler]] = []
            for logger_name in ("lightrag", "graphrag", "graphrag_llm"):
                if logger_name == "lightrag":
                    with contextlib.suppress(Exception):
                        importlib.import_module("lightrag.utils")
                source_logger = logging.getLogger(logger_name)
                if source_logger.propagate:
                    continue
                handler = ProcessLogHandler(emit, min_level=logging.INFO)
                source_logger.addHandler(handler)
                handlers.append((source_logger, handler))
            try:
                yield
            finally:
                for source_logger, handler in handlers:
                    if handler in source_logger.handlers:
                        source_logger.removeHandler(handler)
                    handler.close()

        @contextlib.contextmanager
        def capture_all_raw_logs():
            with capture_process_logs(emit, min_level=logging.INFO):
                with capture_non_propagating_logs():
                    yield

        return capture_all_raw_logs()

    async def delete(self, kb_name: str) -> bool:
        provider = self._resolve_provider(kb_name)
        self.logger.info(f"Deleting KB '{kb_name}' (provider={provider})")
        from .kb_paths import resolve_kb_dir
        from .native_lifecycle import detach_native_documents

        detach_native_documents(resolve_kb_dir(self.kb_base_dir, kb_name))
        pipeline = self._get_pipeline(provider)

        if hasattr(pipeline, "delete"):
            return await pipeline.delete(kb_name=kb_name)

        kb_dir = Path(self.kb_base_dir) / kb_name
        if kb_dir.exists():
            shutil.rmtree(kb_dir)
            self.logger.info(f"Deleted KB directory: {kb_dir}")
            return True
        return False

    async def smart_retrieve(
        self,
        context: str,
        kb_name: str,
        query_hints: Optional[List[str]] = None,
        max_queries: int = 3,
    ) -> Dict[str, Any]:
        from .smart_retriever import SmartRetriever

        return await SmartRetriever(self.search).retrieve(
            context=context,
            kb_name=kb_name,
            query_hints=query_hints,
            max_queries=max_queries,
        )

    @staticmethod
    def list_providers() -> List[Dict[str, str]]:
        return list_pipelines()

    @staticmethod
    def get_current_provider() -> str:
        # Global default; per-KB selection happens in ``_resolve_provider``.
        return normalize_provider_name(os.getenv("RAG_PROVIDER"))

    @staticmethod
    def has_provider(name: str) -> bool:
        from .factory import KNOWN_PROVIDERS, LEGACY_LLAMAINDEX_PROVIDER, NATIVE_PROVIDER

        return (name or "").strip().lower() in (
            KNOWN_PROVIDERS | {NATIVE_PROVIDER, LEGACY_LLAMAINDEX_PROVIDER}
        )
