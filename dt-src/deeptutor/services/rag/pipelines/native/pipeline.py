"""Native hybrid RAG pipeline orchestration."""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from contextvars import copy_context
import hashlib
import json
import logging
from pathlib import Path
import threading
import time
import traceback
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.services.embedding import get_embedding_config
from deeptutor.services.rag.embedding_signature import signature_from_embedding_config
from deeptutor.services.rag.index_versioning import (
    EmbeddingSignature,
    resolve_storage_dir_for_read,
    resolve_storage_dir_for_rebuild,
    write_version_meta,
)
from deeptutor.services.rag.kb_paths import resolve_kb_dir
from deeptutor.services.rag.visual_assets import VisualAssetStore

from .config import default_top_k, should_show_progress
from .document_loader import NativeDocumentLoader
from .embedding_adapter import (
    CustomEmbedding,
    bind_operation_embedding,
    configure_llamaindex_settings,
    set_progress_callback,
    verify_embedding_connectivity,
)
from .source_context import format_source_context, physical_page, visual_asset_matches

if TYPE_CHECKING:
    from . import storage


def __getattr__(name: str):
    # Keep the historical pipeline.storage entry point lazy for lexical/IR-only users.
    if name == "storage":
        from . import storage

        return storage
    raise AttributeError(name)


class PageScopeUnavailable(ValueError):
    """The selected index has no verified physical PDF coordinates."""


def _invalid_index_reason(message: str) -> str:
    _, _, detail = message.partition("Details: ")
    return detail.split(". ", 1)[0].rstrip(".") if detail else ""


def search_error_result(query: str, exc: Exception) -> Dict[str, Any]:
    """Convert retrieval failures into actionable tool output."""
    message = str(exc)
    lower = message.lower()

    if isinstance(exc, PageScopeUnavailable):
        return {
            "query": query, "answer": message, "content": "", "sources": [],
            "provider": "native", "error_type": "page_scope_unavailable",
        }

    null_vec = "unsupported operand type(s) for *" in lower and "nonetype" in lower and "float" in lower
    shape_vec = "inhomogeneous shape" in lower or ("shapes" in lower and "not aligned" in lower)
    if "rag index contains invalid embedding vectors" in lower or null_vec or shape_vec:
        reason = _invalid_index_reason(message)
        clause = f" ({reason})" if reason else ""
        return {
            "query": query,
            "answer": (
                f"RAG search failed because this knowledge base index contains invalid embedding vectors{clause}. "
                "Re-index the knowledge base with the current embedding provider/model before querying it again: "
                "open the knowledge base page and run its 'Re-index' action (Index versions → Re-index). "
                "Re-uploading documents reuses the damaged index and cannot repair it."
            ),
            "content": "", "provider": "native", "error": message,
            "error_type": "invalid_embedding_index",
            "log_message": "RAG index contains invalid embedding vectors; re-index required.",
            "needs_reindex": True,
        }

    if "embedding provider returned invalid" in lower:
        return {
            "query": query,
            "answer": f"RAG search failed because the embedding provider returned an invalid query vector: {message}",
            "content": "", "provider": "llamaindex", "error": message,
            "error_type": "invalid_embedding_provider_response",
            "log_message": "Embedding provider returned an invalid query vector; check the embedding provider/model configuration.",
        }

    return {"query": query, "answer": f"Search failed: {message}", "content": "", "provider": "native", "error": message}


def _notify_indexed_files(documents: list[Any], callback: Callable[..., Any] | None) -> None:
    if callback is None:
        return
    paths = {md["file_path"] for d in documents if isinstance(md := getattr(d, "metadata", None), dict) and isinstance(md.get("file_path"), str) and md["file_path"]}
    callback(sorted(paths))


DEFAULT_KB_BASE_DIR = str(get_runtime_data_root() / "knowledge_bases")
_INDEX_STALL_TIMEOUT_SECONDS = 600.0
_INDEX_STALL_POLL_SECONDS = 5.0
_INDEX_WORKERS: dict[str, threading.Event] = {}
_INDEX_WORKERS_LOCK = threading.Lock()
SignatureProvider = Callable[[], EmbeddingSignature | None]


class IndexingStallError(RuntimeError):
    """Raised when an indexing operation makes no progress for too long."""


def _resolve_bbox_space(meta: dict[str, Any], visual: dict[str, Any] | None, bbox: Any) -> str | None:
    explicit = meta.get("bbox_space") or (visual.get("bbox_space") if isinstance(visual, dict) else None)
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
        return None
    try:
        vals = [float(v) for v in bbox[:4]]
    except (TypeError, ValueError):
        return None
    if min(vals) >= 0.0 and max(vals) <= 1.05:
        return "normalized_0_1"
    locator = str(meta.get("source_locator") or (visual.get("source_locator") if isinstance(visual, dict) else "") or "")
    if locator.startswith("blocks.json") and min(vals) >= 0.0 and max(vals) <= 1000.0:
        return "normalized_0_1000"
    return "pdf_points"


def _phase_reporter(kwargs: dict[str, Any]) -> Callable[[str], None]:
    callback = kwargs.get("phase_callback")

    def report(name: str) -> None:
        from deeptutor.knowledge.indexing_run import current_run

        if run := current_run():
            run.phase(name)
        if callback is not None:
            try:
                callback(name)
            except Exception:
                logging.getLogger(__name__).debug("phase callback failed", exc_info=True)

    return report


def _worker_busy_error() -> IndexingStallError:
    return IndexingStallError("A previous indexing worker for this knowledge base is still running. Wait for it to finish or restart DeepTutor before retrying.")


def _ensure_index_worker_available(key: str) -> None:
    with _INDEX_WORKERS_LOCK:
        marker = _INDEX_WORKERS.get(key)
        if marker is not None and not marker.is_set():
            raise _worker_busy_error()


def _claim_index_worker(key: str | None) -> threading.Event | None:
    if key is None:
        return None
    with _INDEX_WORKERS_LOCK:
        previous = _INDEX_WORKERS.get(key)
        if previous is not None and not previous.is_set():
            raise _worker_busy_error()
        marker = threading.Event()
        _INDEX_WORKERS[key] = marker
        return marker


def _release_index_worker(key: str | None, marker: threading.Event | None) -> None:
    if key is None or marker is None:
        return
    marker.set()
    with _INDEX_WORKERS_LOCK:
        if _INDEX_WORKERS.get(key) is marker:
            _INDEX_WORKERS.pop(key, None)


async def _run_with_stall_guard(
    fn: Callable[[], Any],
    *,
    progress_callback: Optional[Callable[..., Any]] = None,
    stall_timeout: Optional[float] = None,
    worker_key: str | None = None,
) -> Any:
    if stall_timeout is None:
        stall_timeout = _INDEX_STALL_TIMEOUT_SECONDS
    worker_marker = _claim_index_worker(worker_key)
    progress_live = threading.Event()
    progress_live.set()
    last_progress = {"at": time.monotonic()}

    def _heartbeat(*args: Any, **kwargs: Any) -> None:
        if not progress_live.is_set():
            return
        last_progress["at"] = time.monotonic()
        if progress_callback is not None:
            progress_callback(*args, **kwargs)

    def _work() -> Any:
        try:
            return fn()
        finally:
            _release_index_worker(worker_key, worker_marker)

    set_progress_callback(_heartbeat)
    try:
        future = asyncio.get_running_loop().run_in_executor(None, copy_context().run, _work)
    except BaseException:
        progress_live.clear()
        _release_index_worker(worker_key, worker_marker)
        raise

    def _consume_terminal_exception(fut: "asyncio.Future[Any]") -> None:
        if not fut.cancelled():
            fut.exception()

    try:
        while True:
            done, _ = await asyncio.wait({future}, timeout=_INDEX_STALL_POLL_SECONDS)
            if done:
                return future.result()
            stalled_for = time.monotonic() - last_progress["at"]
            if stalled_for > stall_timeout:
                raise IndexingStallError(
                    f"Indexing made no progress for {stalled_for:.0f}s while embedding documents. "
                    "Check the embedding endpoint; wait for the worker to finish or restart DeepTutor before retrying."
                )
    finally:
        progress_live.clear()
        if not future.done():
            future.add_done_callback(_consume_terminal_exception)


def _is_unconfigured_embedding_error(exc: Exception) -> bool:
    if not isinstance(exc, ValueError):
        return False
    msg = str(exc).lower()
    return "embedding" in msg and ("no active" in msg or "not configured" in msg or "missing" in msg)


class NativeRagPipeline:
    """Pipeline that indexes and retrieves KB content via native vector slabs and FTS5."""

    supports_document_scope = True

    def __init__(
        self,
        kb_base_dir: Optional[str] = None,
        *,
        signature_provider: SignatureProvider | None = None,
        document_loader: NativeDocumentLoader | None = None,
    ):
        self.logger = logging.getLogger(__name__)
        self.kb_base_dir = kb_base_dir or DEFAULT_KB_BASE_DIR
        self._signature_provider = signature_provider or signature_from_embedding_config
        self.document_loader = document_loader or NativeDocumentLoader(self.logger)

    def _configure_settings(self) -> CustomEmbedding | None:
        return configure_llamaindex_settings(self.logger)

    async def _configure_settings_async(self) -> None:
        if (adapter := await asyncio.to_thread(self._configure_settings)) is not None:
            bind_operation_embedding(adapter)

    async def _verify_embedding_connectivity(self) -> None:
        await verify_embedding_connectivity(self.logger)

    def _current_signature(self) -> EmbeddingSignature | None:
        return self._signature_provider()

    def _cleanup_failed_version_dir(self, storage_dir: Path, signature: Optional[Any]) -> None:
        _ = signature
        try:
            from . import storage

            if storage.cleanup_failed_version_dir(storage_dir):
                self.logger.info(f"Removed empty version dir after failed pipeline run: {storage_dir}")
        except Exception as cleanup_exc:  # pragma: no cover
            self.logger.warning(f"Could not clean up failed version dir for {storage_dir}: {cleanup_exc}")

    @staticmethod
    def _embedding_source_records(run: Any) -> dict[str, storage.EmbeddingSourceRecord]:
        from . import storage

        return {k: storage.EmbeddingSourceRecord(key=k, path=p, source_hash=h) for k, (p, h) in run.source_receipts().items()}

    async def initialize(self, kb_name: str, file_paths: List[str], **kwargs) -> bool:
        from deeptutor.knowledge.indexing_run import current_run
        from deeptutor.services.doc_hub.ingest import ingest_kb_sources

        progress_callback = kwargs.get("progress_callback")
        image_progress_callback = kwargs.get("image_progress_callback")
        report_phase = _phase_reporter(kwargs)
        kb_dir = resolve_kb_dir(self.kb_base_dir, kb_name)

        if await ingest_kb_sources(
            kb_dir,
            file_paths,
            replace=True,
            run=current_run(),
            indexed_file_callback=kwargs.get("indexed_file_callback"),
            progress_callback=progress_callback,
            phase_callback=report_phase,
            parsing_progress_callback=kwargs.get("parsing_progress_callback"),
        ):
            return True

        _ensure_index_worker_available(str(kb_dir.resolve()))
        lexical_fallback = False
        try:
            await self._configure_settings_async()
        except Exception as exc:
            if not _is_unconfigured_embedding_error(exc):
                raise
            lexical_fallback = True
            self.logger.info("No active embedding model configured; using local lexical FTS5 fallback for KB '%s'", kb_name)

        self.logger.info(
            f"Initializing KB '{kb_name}' with {len(file_paths)} files using NativeHybrid"
            + (" (lexical FTS5 fallback)" if lexical_fallback else "")
        )
        from . import storage

        signature = storage.LEXICAL_FALLBACK_SIGNATURE if lexical_fallback else self._current_signature()
        run = current_run()
        source_records = self._embedding_source_records(run) if run is not None else {}
        storage_dir = None if lexical_fallback else storage.resolve_resumable_rebuild_dir(
            kb_dir, signature, previous_run=run.previous_run if run is not None else None, source_records=source_records
        )
        resumed = storage_dir is not None
        if storage_dir is None:
            storage_dir = resolve_storage_dir_for_rebuild(kb_dir, signature, publication_guard=True)
        if run is not None:
            run.set_candidate_storage(storage_dir)

        try:
            if not lexical_fallback:
                await self._verify_embedding_connectivity()
            report_phase("parsing")
            visual_candidates: list[Any] = []
            documents = await self.document_loader.load(
                file_paths, image_progress_callback=image_progress_callback, kb_dir=kb_dir,
                visual_candidates=visual_candidates, parsing_progress_callback=kwargs.get("parsing_progress_callback"),
            )
            if not documents:
                self.logger.error("No valid documents found")
                return False

            VisualAssetStore(kb_dir).publish(visual_candidates, prune_missing=True)
            report_phase("chunking")

            def checkpoint_document(path: Path, embedding_reused: bool) -> None:
                if run is not None:
                    # External archives retain independent resumable Slab checkpoints.
                    # Managed sources defer document completion to the verified publication.
                    external = not path.resolve().is_relative_to((kb_dir / "raw").resolve())
                    run.document(
                        path,
                        "completed" if external else "prepared",
                        embedding_checkpoint=True,
                        embedding_reused=embedding_reused,
                    )

            if lexical_fallback:
                await _run_with_stall_guard(
                    lambda: storage.create_lexical_only_index(
                        documents, storage_dir, show_progress=should_show_progress()
                    ),
                    progress_callback=progress_callback,
                    worker_key=str(kb_dir.resolve()),
                )
            else:
                self.logger.info(f"Creating native hybrid index with {len(documents)} documents (chunking + embedding)...")
                await _run_with_stall_guard(
                    lambda: storage.create_resumable_index(
                        documents, storage_dir, source_records=source_records, signature=signature,
                        show_progress=should_show_progress(), checkpoint_callback=checkpoint_document if run is not None else None,
                    ),
                    progress_callback=progress_callback, worker_key=str(kb_dir.resolve()),
                )

            self.logger.info(f"Index persisted to {storage_dir}")
            if resumed:
                self.logger.info(f"Resumed interrupted candidate at {storage_dir}")
            report_phase("publishing")
            await self._publish_verified(kb_dir, storage_dir, signature, documents)
            _notify_indexed_files(documents, kwargs.get("indexed_file_callback"))
            self.logger.info(f"KB '{kb_name}' initialized successfully with NativeHybrid")
            return True
        except Exception as exc:
            self.logger.error(f"Failed to initialize KB: {exc}")
            self.logger.error(traceback.format_exc())
            if not isinstance(exc, IndexingStallError):
                self._cleanup_failed_version_dir(storage_dir, signature)
            raise
        finally:
            set_progress_callback(None)

    async def search(self, query: str, kb_name: str, **kwargs) -> Dict[str, Any]:
        kwargs.pop("mode", None)
        from .exercise_lookup import lookup_exercises, requested_exercises

        document_keys = kwargs.get("document_keys")
        if document_keys is not None and not document_keys:
            return self._nodes_to_result(query, [])
        page_from, page_to = kwargs.get("page_from"), kwargs.get("page_to")
        scope = str(kwargs.get("scope") or "").strip().lower()
        window = None
        if scope in {"section", "page", "page_range"} or page_from is not None or page_to is not None:
            bounds = [v for v in (page_from, page_to) if v is not None]
            if bounds and all(type(value) in (int, str) for value in bounds):
                try:
                    window = (int(page_from) if page_from is not None else 1, int(page_to) if page_to is not None else 10**6)
                except ValueError:
                    pass
            if window is None or not 1 <= window[0] <= window[1]:
                return {
                    "query": query, "answer": "请提供有效的 PDF 物理页范围，起始页从 1 开始。",
                    "content": "", "sources": [], "provider": "native", "error_type": "invalid_page_scope",
                }
        exact_request = bool(requested_exercises(query)[0])
        if exact_request and document_keys is None:
            kb_dir = resolve_kb_dir(self.kb_base_dir, kb_name)
            try:
                exact = await asyncio.to_thread(
                    lookup_exercises, query, kb_dir, Path(self.kb_base_dir).parent / "parse_cache",
                    **({"page_window": window} if window else {}),
                )
            except Exception:
                self.logger.exception("Exercise lookup unavailable; using normal retrieval")
            else:
                if exact is not None:
                    return exact
        lexical_fallback = False
        try:
            await self._configure_settings_async()
        except Exception as exc:
            if not _is_unconfigured_embedding_error(exc):
                raise
            lexical_fallback = True
        self.logger.info("Searching selected knowledge base (query_chars=%d)", len(query))

        kb_dir = resolve_kb_dir(self.kb_base_dir, kb_name)
        from . import storage

        signature = storage.LEXICAL_FALLBACK_SIGNATURE if lexical_fallback else self._current_signature()
        storage_dir = resolve_storage_dir_for_read(kb_dir, signature)
        if storage_dir is None and not lexical_fallback:
            storage_dir = resolve_storage_dir_for_read(kb_dir, storage.LEXICAL_FALLBACK_SIGNATURE)
        if storage_dir is None and lexical_fallback:
            from deeptutor.services.rag.index_probe import latest_ready_provider_version

            latest = latest_ready_provider_version(kb_dir, "native")
            if latest and latest.get("storage_path"):
                candidate_dir = Path(str(latest["storage_path"]))
                if any((candidate_dir / name).is_file() for name in ("docstore.json", "vector_slab.json")):
                    storage_dir = candidate_dir

        if storage_dir is None or not any((storage_dir / name).is_file() for name in ("docstore.json", "vector_slab.json")):
            self.logger.warning(f"No matching index found for KB '{kb_name}' at signature {signature.hash() if signature else 'n/a'}")
            return {
                "query": query,
                "answer": "This knowledge base has no index for its selected embedding model. Re-index it (or switch back to a previously-used embedding model) before querying.",
                "content": "", "provider": "native", "needs_reindex": True,
            }

        if exact_request and document_keys is not None:
            try:
                exact = await asyncio.to_thread(
                    lookup_exercises, query, kb_dir, Path(self.kb_base_dir).parent / "parse_cache",
                    document_keys=document_keys, storage_dir=storage_dir, **({"page_window": window} if window else {}),
                )
            except Exception:
                self.logger.exception("Scoped exercise evidence unavailable; using normal retrieval")
            else:
                if exact is not None and (
                    exact.get("sources") or any(row.get("status") == "not_found" for row in (exact.get("exercise_status") or []) if isinstance(row, dict))
                ):
                    return exact

        embedding_mismatch_warning = self._embedding_mismatch_warning(kb_name)
        try:
            loop = asyncio.get_running_loop()
            top_k = kwargs.get("top_k") or default_top_k()
            lexical_only = lexical_fallback or storage.uses_lexical_reader(storage_dir)
            if lexical_only and (storage_dir / "vector_slab.json").is_file():
                from .slab_index import retrieve

                nodes = await asyncio.to_thread(retrieve, storage_dir, query, top_k=top_k, document_keys=document_keys, page_window=window, lexical_only=True)
            else:
                nodes = await loop.run_in_executor(
                    None,
                    copy_context().run,
                    lambda: (
                        storage.retrieve_lexical_only_nodes(storage_dir, query, top_k=top_k, document_keys=document_keys, page_window=window)
                        if lexical_only
                        else storage.retrieve_nodes(
                            storage_dir, query, top_k=top_k, document_keys=document_keys,
                            raw_root=(kb_dir / "raw") if document_keys is not None else None,
                            evidence_context=(kb_dir, Path(self.kb_base_dir).parent / "parse_cache"),
                            **({"page_window": window} if window else {}),
                        )
                    ),
                )

            def format_result():
                records = (
                    VisualAssetStore(kb_dir).records()
                    if any((node.node.metadata or {}).get("content_type") == "source_visual" for node in nodes)
                    else {}
                )
                if window is None:
                    return self._nodes_to_result(query, nodes, visual_records=records)
                lo, hi = window
                scoped_nodes, pages = [], []
                for node in nodes:
                    meta = node.node.metadata or {}
                    page = physical_page(meta, visual_record=records.get(meta.get("visual_asset_id")))
                    if page is not None and lo <= page <= hi:
                        scoped_nodes.append(node)
                        pages.append(page)
                result = self._nodes_to_result(query, scoped_nodes, visual_records=records)
                result["scope"] = {"page_from": lo, "page_to": hi}
                for source, page in zip(result["sources"], pages):
                    source["page"] = page
                if not scoped_nodes:
                    result.update(retrieval_method="scope_empty", answer=f"在 PDF 第 {lo}–{hi} 页的可核验正文中，本次检索未找到支持该问题的段落。")
                return result

            result = await asyncio.to_thread(format_result)
            if lexical_only:
                result.setdefault("retrieval_method", "lexical_only")
                result["abstained"] = not bool(result["sources"])
            if embedding_mismatch_warning:
                result["warning"] = embedding_mismatch_warning
            return result
        except Exception as exc:
            result = search_error_result(query, exc)
            if result.get("error_type"):
                self.logger.warning(f"Search failed ({result['error_type']}): {result.get('log_message') or exc}")
            else:
                self.logger.error(f"Search failed: {exc}")
                self.logger.error(traceback.format_exc())
            return result

    def _embedding_mismatch_warning(self, kb_name: str) -> str:
        try:
            cfg_path = Path(self.kb_base_dir) / "kb_config.json"
            if not cfg_path.exists():
                return ""
            with open(cfg_path, encoding="utf-8") as handle:
                kb_entry = json.load(handle).get("knowledge_bases", {}).get(kb_name, {})
            if not kb_entry.get("embedding_mismatch"):
                return ""
            warning = f"Warning: KB '{kb_name}' was indexed with '{kb_entry.get('embedding_model', 'unknown')}' but current model is '{get_embedding_config().model}'. Re-index recommended."
            self.logger.warning(warning)
            return warning
        except Exception:
            return ""

    def _nodes_to_result(self, query: str, nodes: list[Any], *, visual_records: dict | None = None) -> Dict[str, Any]:
        context_parts: list[str] = []
        sources: list[dict[str, Any]] = []
        for i, node in enumerate(nodes):
            meta = node.node.metadata or {}
            visual = (visual_records or {}).get(meta.get("visual_asset_id"))
            verified_asset = visual_asset_matches(meta, visual)
            verified_page = physical_page(meta, visual_record=visual)
            visual_page = verified_page if meta.get("content_type") == "source_visual" else None
            page_identity = (
                {"document_key": meta["document_key"]}
                if meta.get("document_key")
                else {k: meta.get(k) for k in ("page_source", "file_name", "page_count")}
                if meta.get("page_source") == "imported_pdf_snapshot"
                else {}
            )
            context_parts.append(format_source_context(node.node.text, meta, position=i + 1, visual_record=visual))
            text_sha = hashlib.sha256(node.node.text.encode("utf-8")).hexdigest()
            row: dict[str, Any] = {
                "title": meta.get("file_name", meta.get("title", f"Document {i + 1}")),
                "content": node.node.text[:200],
                "source": meta.get("file_path", meta.get("file_name", "")),
                "physical_page": verified_page,
                "page": meta.get("page_label") or meta.get("page") or (meta["page_index"] + 1 if isinstance(meta.get("page_index"), int) else ""),
                "chunk_id": node.node.node_id or str(i),
                "score": round(node.score, 4) if node.score is not None else "",
                "evidence_text": node.node.text[:6000],
                "evidence_text_truncated": len(node.node.text) > 6000,
                "evidence_text_characters": len(node.node.text),
                "evidence_sha256": text_sha,
            }
            if meta.get("page_table_source"):
                row["page_table_source"] = meta["page_table_source"]
            if (
                isinstance(meta.get("evidence_window"), dict)
                and meta["evidence_window"].get("schema") == "indexed-source-window-v1"
                and meta["evidence_window"].get("source_text_sha256") == text_sha
            ):
                row["evidence_window"] = meta["evidence_window"]
            if isinstance(meta.get("evidence_selection"), dict):
                row["evidence_selection"] = meta["evidence_selection"]
            if page_identity:
                row.update({
                    **page_identity,
                    "source_digest": meta.get("source_digest", ""),
                    "source_schema_version": meta.get("source_schema_version", 0),
                    "page_index": meta.get("page_index"),
                    "page_label": meta.get("page_label", ""),
                    "parser_signature": meta.get("parser_signature", ""),
                    "page_status": meta.get("page_status", "unlocated"),
                    "visual_status": meta.get("visual_status", "unknown"),
                })
            if meta.get("visual_asset_id"):
                row.update({
                    "visual_asset_id": meta["visual_asset_id"],
                    "source_document_id": meta.get("source_document_id", ""),
                    "bbox": meta.get("bbox"),
                    "caption": meta.get("caption", ""),
                    "source_locator": meta.get("source_locator", ""),
                    "content_type": meta.get("content_type", ""),
                    "page": visual_page if visual_page is not None else "",
                    "page_index": visual_page - 1 if visual_page is not None else None,
                    "source_locator_status": "verified_visual_manifest" if visual_page is not None else "verified_visual_asset" if verified_asset else "unverified",
                })
                if bbox_space := _resolve_bbox_space(meta, visual, meta.get("bbox")):
                    row["bbox_space"] = bbox_space
                if verified_asset and visual_page is None:
                    row["visual_source_path"] = visual["source_path"]
                if visual_page is not None:
                    row.update({
                        "document_key": visual["source_path"],
                        "source_digest": meta["source_document_id"],
                        "source_schema_version": 1,
                        "page_status": "visual_located",
                    })
            sources.append(row)

        content = "\n\n".join(context_parts) if context_parts else ""
        result_payload: Dict[str, Any] = {"query": query, "answer": content, "content": content, "sources": sources, "provider": "native"}
        if not sources:
            result_payload["abstained"] = True
            result_payload["abstain_hint"] = (
                "No supporting passage was retrieved for this query in the checked source excerpts. "
                "Only perform at most one synonym/original-term retry if you have a concrete alias; "
                "otherwise stop searching and state clearly that no supporting excerpt was found here, "
                "without extrapolating local notation or absence to the entire textbook."
            )
        return result_payload

    async def add_documents(self, kb_name: str, file_paths: List[str], **kwargs) -> bool:
        from deeptutor.knowledge.indexing_run import current_run
        from deeptutor.services.doc_hub.ingest import ingest_kb_sources
        from deeptutor.services.rag.index_probe import requires_legacy_append

        progress_callback = kwargs.get("progress_callback")
        image_progress_callback = kwargs.get("image_progress_callback")
        report_phase = _phase_reporter(kwargs)
        kb_dir = resolve_kb_dir(self.kb_base_dir, kb_name)

        if not requires_legacy_append(kb_dir, "native") and await ingest_kb_sources(
            kb_dir,
            file_paths,
            replace=False,
            run=current_run(),
            indexed_file_callback=kwargs.get("indexed_file_callback"),
            progress_callback=progress_callback,
            phase_callback=report_phase,
            parsing_progress_callback=kwargs.get("parsing_progress_callback"),
        ):
            return True

        _ensure_index_worker_available(str(kb_dir.resolve()))
        lexical_fallback = False
        try:
            await self._configure_settings_async()
        except Exception as exc:
            if not _is_unconfigured_embedding_error(exc):
                raise
            lexical_fallback = True

        self.logger.info(f"Adding {len(file_paths)} documents to KB '{kb_name}' using NativeHybrid")
        from . import storage

        signature = storage.LEXICAL_FALLBACK_SIGNATURE if lexical_fallback else self._current_signature()
        plan = storage.resolve_add_storage_plan(kb_dir, signature)

        try:
            if not lexical_fallback:
                await self._verify_embedding_connectivity()
            report_phase("parsing")
            visual_candidates: list[Any] = []
            documents = await self.document_loader.load(
                file_paths, image_progress_callback=image_progress_callback, kb_dir=kb_dir,
                visual_candidates=visual_candidates, parsing_progress_callback=kwargs.get("parsing_progress_callback"),
            )
            if not documents:
                self.logger.warning("No valid documents to add")
                return False

            VisualAssetStore(kb_dir).publish(visual_candidates)
            report_phase("chunking")
            if lexical_fallback:
                plan.storage_dir.mkdir(parents=True, exist_ok=True)
                num_added = await _run_with_stall_guard(
                    lambda: storage.create_lexical_only_index(documents, plan.storage_dir, existing_storage=plan.existing_storage, show_progress=should_show_progress()),
                    progress_callback=progress_callback, worker_key=str(kb_dir.resolve()),
                )
            elif plan.existing_storage is not None:
                self.logger.info(f"Loading existing index from {plan.existing_storage}...")
                num_added = await _run_with_stall_guard(
                    lambda: storage.insert_documents(plan.existing_storage, plan.storage_dir, documents),
                    progress_callback=progress_callback, worker_key=str(kb_dir.resolve()),
                )
                self.logger.info(f"Added {num_added} documents to existing index")
            else:
                self.logger.info(f"Creating new index with {len(documents)} documents...")
                plan.storage_dir.mkdir(parents=True, exist_ok=True)
                num_added = await _run_with_stall_guard(
                    lambda: storage.create_index(documents, plan.storage_dir, show_progress=should_show_progress()),
                    progress_callback=progress_callback, worker_key=str(kb_dir.resolve()),
                )
                self.logger.info(f"Created new index with {num_added} documents")

            report_phase("publishing")
            await self._publish_verified(kb_dir, plan.storage_dir, signature, documents)
            _notify_indexed_files(documents, kwargs.get("indexed_file_callback"))
            self.logger.info(f"Successfully added documents to KB '{kb_name}'")
            return True
        except Exception as exc:
            self.logger.error(f"Failed to add documents: {exc}")
            self.logger.error(traceback.format_exc())
            if not isinstance(exc, IndexingStallError) and (plan.existing_storage is None or plan.storage_dir != plan.existing_storage):
                self._cleanup_failed_version_dir(plan.storage_dir, signature)
            raise
        finally:
            set_progress_callback(None)

    async def _publish_verified(self, kb_dir, storage_dir, signature, documents):
        from deeptutor.knowledge.indexing_run import current_run
        from deeptutor.services.doc_hub.ingest import settle_worker
        from deeptutor.services.file_io import atomic_write_json

        from . import storage

        run = current_run()
        if run:
            run.phase("verifying")
        await settle_worker(asyncio.to_thread(storage.verify_persisted_index, storage_dir))
        if run:
            await settle_worker(asyncio.to_thread(run.verify_sources))
        with run.publication() if run else nullcontext():
            if signature is not None:
                write_version_meta(kb_dir, signature, storage_dir=storage_dir)
            else:
                atomic_write_json(
                    storage_dir / "meta.json",
                    {
                        "version": storage_dir.name,
                        "provider": "native",
                        "state": "published",
                        "readiness_verified": True,
                    },
                )
            if run:
                run.data["usable_version"] = storage_dir.name
        if run:
            for document in documents:
                path = (getattr(document, "metadata", None) or {}).get("file_path")
                if path:
                    run.document(Path(path), "completed")

    async def delete(self, kb_name: str) -> bool:
        kb_dir = resolve_kb_dir(self.kb_base_dir, kb_name)
        from . import storage

        deleted = storage.delete_kb_dir(kb_dir)
        if deleted:
            self.logger.info(f"Deleted KB '{kb_name}'")
        return deleted


LlamaIndexPipeline = NativeRagPipeline

__all__ = [
    "DEFAULT_KB_BASE_DIR", "IndexingStallError", "LlamaIndexPipeline", "NativeRagPipeline",
    "PageScopeUnavailable", "SignatureProvider", "search_error_result",
]
