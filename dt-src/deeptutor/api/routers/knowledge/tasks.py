"""Knowledge Base async background workers (init, upload, resume, reindex)."""

import asyncio
from contextlib import contextmanager
from datetime import datetime
import json
import logging
import mimetypes
import os
from pathlib import Path
import re
import shutil
import traceback
from typing import Annotated, Any
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from deeptutor.api.routers.auth import require_admin
from deeptutor.api.utils.progress_broadcaster import ProgressBroadcaster
from deeptutor.api.utils.task_id_manager import TaskIDManager
from deeptutor.api.utils.task_log_stream import capture_task_logs, get_task_stream_manager
from deeptutor.core.errors import AccessError
from deeptutor.knowledge.add_documents import (
    DocumentAdder,
    hashes_for_indexed_files,
    remove_raw_document,
)
from deeptutor.knowledge.initializer import KnowledgeBaseInitializer
from deeptutor.knowledge.kb_types import is_connected_kb, supports_local_raw_files
from deeptutor.knowledge.manager import KnowledgeBaseManager
from deeptutor.knowledge.naming import validate_knowledge_base_name
from deeptutor.knowledge.progress_tracker import ProgressStage, ProgressTracker
from deeptutor.logging import PROCESS_LOG_PRIVATE_ATTR
from deeptutor.multi_user.context import (
    get_current_user,
    get_current_user_or_none,
    reset_current_user,
    set_current_user,
)
from deeptutor.multi_user.knowledge_access import (
    assert_writable,
    current_kb_base_dir,
    current_kb_manager,
    manager_for_resource,
    resolve_kb,
)
from deeptutor.multi_user.knowledge_access import (
    list_visible_knowledge_bases as list_visible_kb_access,
)
from deeptutor.services.config import PROJECT_ROOT, load_config_with_main
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.rag.factory import (
    DEFAULT_PROVIDER,
    GRAPHRAG_PROVIDER,
    LIGHTRAG_PROVIDER,
    PAGEINDEX_OSS_PROVIDER,
    PAGEINDEX_PROVIDER,
    normalize_provider_name,
    provider_uses_embedding_versions,
)
from deeptutor.services.rag.linked_kb import (
    LINKABLE_PROVIDERS,
    assert_path_allowed,
    probe_linked_folder,
)
from deeptutor.services.rag.visual_assets import VisualAssetStore
from deeptutor.services.web_source.scheduler import get_web_source_sync_scheduler
from deeptutor.services.workspace.knowledge import workspace_id_for_kb_base_dir
from deeptutor.utils.document_extractor import (
    MAX_EXTRACTED_CHARS_PER_DOC,
    DocumentExtractionError,
    extract_text_from_path,
    extract_text_from_path_isolated,
)
from deeptutor.utils.document_validator import DocumentValidator
from deeptutor.utils.error_utils import format_exception_message
from deeptutor.utils.file_types import FileTypeRouter

logger = logging.getLogger(__name__)

from .shared import (
    _exception_failure_metadata,
    _server_task_trace,
    _task_log,
    get_kb_manager,
)


def guard_index_job(worker, kb_dir: Path, task_id: str, *, epoch: str | None = None):
    """Capture the generation at enqueue, not after a possibly delayed dispatch."""
    from deeptutor.knowledge import lifecycle

    expected = lifecycle.generation(kb_dir) if epoch is None else epoch

    async def dispatch(*args, **kwargs):
        try:
            with lifecycle.writer(kb_dir, expected):
                return await worker(*args, **kwargs)
        except (lifecycle.IndexingBusyError, lifecycle.IndexingCancelled) as exc:
            TaskIDManager.get_instance().update_task_status(task_id, "error", error=str(exc))
            get_task_stream_manager().emit_failed(task_id, str(exc))

    return dispatch


async def run_initialization_task(
    initializer: KnowledgeBaseInitializer,
    task_id: str,
    *,
    storage_workspace_id: str | None = None,
):
    """Background task for knowledge base initialization"""
    owner = getattr(initializer, "owner", None)
    if owner is not None and get_current_user_or_none() != owner:
        token = set_current_user(owner)
        try:
            return await run_initialization_task(
                initializer, task_id, storage_workspace_id=storage_workspace_id
            )
        finally:
            reset_current_user(token)

    # FastAPI runs BackgroundTasks after the create route has left its
    # workspace_context. Keep the selected storage scope for the parser,
    # indexer, config service, and final status write, including on failure.
    if storage_workspace_id is not None:
        from deeptutor.services.workspace.context import workspace_context
        from deeptutor.services.workspace.knowledge import library_request

        with workspace_context(storage_workspace_id):
            token = library_request.set(False)
            try:
                return await run_initialization_task(initializer, task_id)
            finally:
                library_request.reset(token)

    task_manager = TaskIDManager.get_instance()
    task_stream_manager = get_task_stream_manager()
    task_stream_manager.ensure_task(task_id)

    with capture_task_logs(task_id):
        try:
            if not initializer.progress_tracker:
                initializer.progress_tracker = ProgressTracker(
                    initializer.kb_name, initializer.base_dir
                )

            initializer.progress_tracker.task_id = task_id

            _task_log(task_id, f"Initializing knowledge base '{initializer.kb_name}'")

            await initializer.process_documents()
            _task_log(task_id, "Document processing complete")
            _task_log(task_id, "Finalizing initialization")
            indexed_count = len(
                FileTypeRouter.collect_supported_files(initializer.raw_dir, recursive=True)
            )
            from deeptutor.knowledge.indexing_run import load_run

            receipt = load_run(initializer.raw_dir.parent)
            if receipt and receipt.get("provider") == "llamaindex":
                indexed_count = sum(
                    doc.get("status") == "completed" for doc in receipt["documents"].values()
                )

            initializer.progress_tracker.update(
                ProgressStage.COMPLETED,
                message_key="Knowledge base initialization complete!",
                current=1,
                total=1,
                indexed_count=indexed_count,
                index_changed=True,
                index_action="create",
            )

            manager = get_kb_manager()
            manager.update_kb_status(
                name=initializer.kb_name,
                status="ready",
                progress={
                    "stage": "completed",
                    "message": "Knowledge base initialization complete!",
                    "percent": 100,
                    "current": 1,
                    "total": 1,
                    "task_id": task_id,
                    "timestamp": datetime.now().isoformat(),
                    "indexed_count": indexed_count,
                    "index_changed": True,
                    "index_action": "create",
                },
            )

            _task_log(
                task_id, f"Knowledge base '{initializer.kb_name}' initialized", level="success"
            )
            task_manager.update_task_status(task_id, "completed")
            task_stream_manager.emit_complete(
                task_id, f"Knowledge base '{initializer.kb_name}' initialization complete"
            )
        except Exception as e:
            import traceback as _tb

            error_msg = str(e)
            trace = _tb.format_exc()
            if getattr(initializer, "index_published", False):
                _task_log(
                    task_id,
                    "LightRAG index was published; final status bookkeeping will be reconciled.",
                    level="warning",
                )
                _server_task_trace(task_id, trace)
                task_manager.update_task_status(task_id, "completed")
                task_stream_manager.emit_complete(
                    task_id,
                    f"Knowledge base '{initializer.kb_name}' index published",
                )
                return
            failure_metadata = _exception_failure_metadata(e)

            _task_log(task_id, f"Initialization failed: {error_msg}", level="error")
            _server_task_trace(task_id, trace)

            task_manager.update_task_status(task_id, "error", error=error_msg)

            manager = get_kb_manager()
            manager.update_kb_status(
                name=initializer.kb_name,
                status="error",
                progress={
                    "stage": "error",
                    "message": f"Initialization failed: {error_msg}",
                    "percent": 0,
                    "error": error_msg,
                    **failure_metadata,
                    "task_id": task_id,
                    "timestamp": datetime.now().isoformat(),
                },
            )

            if initializer.progress_tracker:
                initializer.progress_tracker.update(
                    ProgressStage.ERROR,
                    message_key="Initialization failed: {{error}}",
                    message_params={"error": error_msg},
                    error=error_msg,
                    **failure_metadata,
                )
            task_stream_manager.emit_failed(task_id, error_msg, **failure_metadata)


async def run_upload_processing_task(
    kb_name: str,
    base_dir: str,
    uploaded_file_paths: list[str],
    task_id: str,
    rag_provider: str = None,
    folder_id: str = None,
    folder_root: str = None,
    owner=None,
    accepted_indexing_snapshot=None,
    storage_workspace_id: str | None = None,
):
    """Background task for processing uploaded files.

    Args:
        kb_name: Knowledge base name
        base_dir: Base directory for knowledge bases
        uploaded_file_paths: List of file paths to process
        rag_provider: RAG provider already matched against the KB binding
        folder_id: Optional folder ID for sync state update
        folder_root: Linked folder's own root path, when these files came
            from a folder sync. Preserves each file's path relative to it
            instead of flattening to the bare filename.
    """
    if owner is not None and get_current_user_or_none() != owner:
        token = set_current_user(owner)
        try:
            return await run_upload_processing_task(
                kb_name=kb_name,
                base_dir=base_dir,
                uploaded_file_paths=uploaded_file_paths,
                task_id=task_id,
                rag_provider=rag_provider,
                folder_id=folder_id,
                folder_root=folder_root,
                accepted_indexing_snapshot=accepted_indexing_snapshot,
                storage_workspace_id=storage_workspace_id,
            )
        finally:
            reset_current_user(token)

    if storage_workspace_id is not None:
        from deeptutor.services.workspace.context import workspace_context
        from deeptutor.services.workspace.knowledge import library_request

        with workspace_context(storage_workspace_id):
            token = library_request.set(False)
            try:
                return await run_upload_processing_task(
                    kb_name=kb_name,
                    base_dir=base_dir,
                    uploaded_file_paths=uploaded_file_paths,
                    task_id=task_id,
                    rag_provider=rag_provider,
                    folder_id=folder_id,
                    folder_root=folder_root,
                    accepted_indexing_snapshot=accepted_indexing_snapshot,
                )
            finally:
                library_request.reset(token)

    task_manager = TaskIDManager.get_instance()
    task_stream_manager = get_task_stream_manager()
    task_stream_manager.ensure_task(task_id)
    index_published = False

    progress_tracker = ProgressTracker(kb_name, Path(base_dir))
    progress_tracker.task_id = task_id

    with capture_task_logs(task_id):
        try:
            # Snapshot before staging: changes made while indexing must still
            # appear as modified on the next linked-folder sync.
            source_mtimes = {}
            if folder_id:
                for source_path in uploaded_file_paths:
                    try:
                        source_mtimes[source_path] = datetime.fromtimestamp(
                            Path(source_path).stat().st_mtime
                        ).isoformat()
                    except OSError:
                        pass
            _task_log(task_id, f"Processing {len(uploaded_file_paths)} file(s) for KB '{kb_name}'")
            progress_tracker.update(
                ProgressStage.PROCESSING_DOCUMENTS,
                message_key="Validating {{count}} file(s)...",
                message_params={"count": len(uploaded_file_paths)},
                current=0,
                total=len(uploaded_file_paths),
            )

            adder = DocumentAdder(
                kb_name=kb_name,
                base_dir=base_dir,
                progress_tracker=progress_tracker,
                rag_provider=rag_provider,
                accepted_indexing_snapshot=accepted_indexing_snapshot,
            )

            # Staging blocks: a full-content hash per file, plus a copy for
            # anything not already under raw/. A BackgroundTasks entry declared
            # ``async def`` is awaited ON the event loop — starlette only routes
            # *sync* callables to its threadpool — so doing this inline stalled
            # every other request for the length of the batch (#777).
            staged_files = await asyncio.to_thread(
                adder.add_documents,
                uploaded_file_paths,
                allow_duplicates=False,
                source_root=folder_root,
            )
            _task_log(task_id, f"Staged {len(staged_files)} new file(s)")
            progress_tracker.update(
                ProgressStage.PROCESSING_DOCUMENTS,
                message_key="Staged {{count}} new file(s)",
                message_params={"count": len(staged_files)},
                current=0,
                total=len(staged_files),
            )

            if not staged_files:
                _task_log(task_id, "No new files to process (all duplicates or invalid)")
                if folder_id:
                    try:
                        manager = get_kb_manager()
                        manager.update_folder_sync_state(
                            kb_name, folder_id, uploaded_file_paths, source_mtimes
                        )
                        _task_log(task_id, f"Updated folder sync state: {folder_id}")
                    except Exception as sync_err:
                        _task_log(
                            task_id,
                            f"Folder sync state update failed: {sync_err}",
                            level="warning",
                        )
                progress_tracker.update(
                    ProgressStage.COMPLETED,
                    message_key="No new files to process (all duplicates or invalid)",
                    current=0,
                    total=0,
                )
                task_manager.update_task_status(task_id, "completed")
                task_stream_manager.emit_complete(
                    task_id, "No new files to process (all duplicates or invalid)"
                )
                return

            index_result = await adder.process_new_documents(staged_files)
            _task_log(task_id, f"Indexed {index_result.processed_count} file(s)")

            if index_result.has_failures:
                failure_summary = index_result.failure_summary()
                error_msg = (
                    f"Indexed {index_result.processed_count}/{len(staged_files)} file(s); "
                    f"{index_result.failed_count} failed: {failure_summary}"
                )
                _task_log(task_id, error_msg, level="error")
                for failure in index_result.failures:
                    _task_log(
                        task_id,
                        f"Failed to index {failure.file_path.name}: {failure.error}",
                        level="error",
                    )
                progress_tracker.update(
                    ProgressStage.ERROR,
                    message_key="Processing failed: {{error}}",
                    message_params={"error": error_msg},
                    current=index_result.processed_count,
                    total=len(staged_files),
                    error=error_msg,
                    indexed_count=index_result.processed_count,
                    index_changed=index_result.processed_count > 0,
                    index_action="upload",
                )
                task_manager.update_task_status(task_id, "error", error=error_msg)
                task_stream_manager.emit_failed(
                    task_id,
                    error_msg,
                    details="\n".join(
                        f"{failure.file_path}: {failure.error}" for failure in index_result.failures
                    ),
                )
                return

            index_published = rag_provider == LIGHTRAG_PROVIDER and bool(
                index_result.processed_count
            )

            progress_tracker.update(
                ProgressStage.PROCESSING_DOCUMENTS,
                message_key="Saving metadata...",
                current=index_result.processed_count,
                total=len(staged_files),
            )
            adder.update_metadata(index_result.processed_count)

            if folder_id:
                try:
                    manager = get_kb_manager()
                    # Indexed paths are the staged copies under raw/.
                    # Folder change detection keys state by the original
                    # source paths, so persist the complete successful input
                    # batch instead of the internal staging paths.
                    manager.update_folder_sync_state(
                        kb_name, folder_id, uploaded_file_paths, source_mtimes
                    )
                    _task_log(task_id, f"Updated folder sync state: {folder_id}")
                except Exception as sync_err:
                    _task_log(
                        task_id, f"Folder sync state update failed: {sync_err}", level="warning"
                    )

            num_processed = index_result.processed_count
            progress_tracker.update(
                ProgressStage.COMPLETED,
                message_key="Successfully processed {{count}} files!",
                message_params={"count": num_processed},
                current=num_processed,
                total=num_processed,
                indexed_count=num_processed,
                index_changed=num_processed > 0,
                index_action="upload",
            )

            _task_log(
                task_id, f"Processed {num_processed} file(s) for '{kb_name}'", level="success"
            )
            task_manager.update_task_status(task_id, "completed")
            task_stream_manager.emit_complete(
                task_id, f"Successfully processed {num_processed} files for '{kb_name}'"
            )
        except Exception as e:
            import traceback as _tb

            error_msg = f"Upload processing failed (KB '{kb_name}'): {e}"
            trace = _tb.format_exc()
            if index_published:
                _task_log(
                    task_id,
                    "LightRAG index changes were published; final upload bookkeeping "
                    "will be reconciled.",
                    level="warning",
                )
                _server_task_trace(task_id, trace)
                task_manager.update_task_status(task_id, "completed")
                task_stream_manager.emit_complete(
                    task_id, f"LightRAG changes for '{kb_name}' published"
                )
                return
            failure_metadata = _exception_failure_metadata(e)
            _task_log(task_id, error_msg, level="error")
            _server_task_trace(task_id, trace)

            task_manager.update_task_status(task_id, "error", error=error_msg)

            progress_tracker.update(
                ProgressStage.ERROR,
                message_key="Processing failed: {{error}}",
                message_params={"error": error_msg},
                error=error_msg,
                **failure_metadata,
            )
            task_stream_manager.emit_failed(task_id, error_msg, **failure_metadata)


async def run_resume_indexing_task(
    *,
    kb_name: str,
    base_dir: str,
    file_paths: list[str],
    seed_documents: dict,
    resume_of: str,
    rag_provider: str,
    task_id: str,
    owner=None,
):
    """T16: continue an indexing run at the documents a restart left unfinished.

    Only the unpublished documents are sent to the provider; the journal keeps
    the documents the interrupted run had already published, so the per-document
    result list stays complete after the resume.
    """
    if owner is not None and get_current_user_or_none() != owner:
        token = set_current_user(owner)
        try:
            return await run_resume_indexing_task(
                kb_name=kb_name,
                base_dir=base_dir,
                file_paths=file_paths,
                seed_documents=seed_documents,
                resume_of=resume_of,
                rag_provider=rag_provider,
                task_id=task_id,
            )
        finally:
            reset_current_user(token)
    task_manager = TaskIDManager.get_instance()
    task_stream_manager = get_task_stream_manager()
    task_stream_manager.ensure_task(task_id)
    progress_tracker = ProgressTracker(kb_name, Path(base_dir))
    progress_tracker.task_id = task_id
    with capture_task_logs(task_id):
        try:
            _task_log(
                task_id,
                f"Resuming interrupted indexing for '{kb_name}' — "
                f"{len(file_paths)} document(s) still unpublished",
            )
            progress_tracker.update(
                ProgressStage.PROCESSING_DOCUMENTS,
                message_key="Resuming {{count}} file(s)...",
                message_params={"count": len(file_paths)},
                current=0,
                total=len(file_paths),
            )
            from deeptutor.services.rag.service import RAGService

            service = RAGService(kb_base_dir=base_dir, provider=rag_provider)

            def _resume_phase(phase: str) -> None:
                progress_tracker.update(
                    ProgressStage.PROCESSING_DOCUMENTS,
                    message_key={
                        "parsing": "Parsing documents",
                        "chunking": "Chunking",
                        "embedding": "Vectorizing",
                        "publishing": "Publishing index",
                    }.get(phase, "Import phase: {{phase}}"),
                    message_params={"phase": phase},
                    phase=phase,
                )

            def _resume_embedding(current: int, total: int) -> None:
                progress_tracker.update(
                    ProgressStage.PROCESSING_DOCUMENTS,
                    message_key="Embedding batches: {{current}}/{{total}} complete",
                    message_params={"current": current, "total": total},
                    current=current,
                    total=total,
                    phase="embedding",
                )

            success = await service.add_documents(
                kb_name,
                file_paths,
                task_id=task_id,
                seed_documents=seed_documents,
                resume_of=resume_of,
                phase_callback=_resume_phase,
                progress_callback=_resume_embedding,
                parsing_progress_callback=progress_tracker.report_parser_progress,
            )
            if not success:
                raise RuntimeError("The indexing provider reported failure while resuming.")
            progress_tracker.update(
                ProgressStage.COMPLETED,
                message_key="Resumed indexing finished for {{count}} file(s)",
                message_params={"count": len(file_paths)},
                current=len(file_paths),
                total=len(file_paths),
                indexed_count=len(file_paths),
                index_changed=True,
                index_action="upload",
            )
            task_manager.update_task_status(task_id, "completed")
            task_stream_manager.emit_complete(
                task_id, f"Resumed indexing finished for '{kb_name}'"
            )
        except Exception as exc:  # noqa: BLE001 - the learner needs the reason
            import traceback as _tb

            error_msg = f"Resuming indexing failed (KB '{kb_name}'): {exc}"
            failure_metadata = _exception_failure_metadata(exc)
            _task_log(task_id, error_msg, level="error")
            _server_task_trace(task_id, _tb.format_exc())
            task_manager.update_task_status(task_id, "error", error=error_msg)
            progress_tracker.update(
                ProgressStage.ERROR,
                message_key="Processing failed: {{error}}",
                message_params={"error": error_msg},
                error=error_msg,
                **failure_metadata,
            )
            task_stream_manager.emit_failed(task_id, error_msg, **failure_metadata)




async def run_reindex_task(
    kb_name: str,
    base_dir: str,
    task_id: str,
    signature_hash: str,
    indexing_snapshot=None,
    owner=None,
    embedding_selection=None,
    embedding_config=None,
    storage_workspace_id: str | None = None,
) -> None:
    """Re-index a KB's raw documents with its selected embedding configuration.

    The admitted model snapshot travels with the background job. A successful
    build publishes the new binding; a failed build leaves the previous binding
    and index versions intact.
    """
    if owner is not None and get_current_user_or_none() != owner:
        token = set_current_user(owner)
        try:
            return await run_reindex_task(
                kb_name=kb_name,
                base_dir=base_dir,
                task_id=task_id,
                signature_hash=signature_hash,
                indexing_snapshot=indexing_snapshot,
                embedding_selection=embedding_selection,
                embedding_config=embedding_config,
                storage_workspace_id=storage_workspace_id,
            )
        finally:
            reset_current_user(token)

    if storage_workspace_id is not None:
        from deeptutor.services.workspace.context import workspace_context
        from deeptutor.services.workspace.knowledge import library_request

        with workspace_context(storage_workspace_id):
            token = library_request.set(False)
            try:
                return await run_reindex_task(
                    kb_name=kb_name,
                    base_dir=base_dir,
                    task_id=task_id,
                    signature_hash=signature_hash,
                    indexing_snapshot=indexing_snapshot,
                    embedding_selection=embedding_selection,
                    embedding_config=embedding_config,
                )
            finally:
                library_request.reset(token)

    task_manager = TaskIDManager.get_instance()
    task_stream_manager = get_task_stream_manager()
    task_stream_manager.ensure_task(task_id)
    index_published = False

    with capture_task_logs(task_id):
        try:
            base_path = Path(base_dir)
            kb_dir = base_path / kb_name
            raw_dir = kb_dir / "raw"
            if not raw_dir.is_dir():
                raise FileNotFoundError(f"KB '{kb_name}' has no `raw/` directory; cannot reindex.")
            file_paths = [
                str(path)
                for path in FileTypeRouter.collect_supported_files(raw_dir, recursive=True)
            ]
            if not file_paths:
                raise ValueError(f"KB '{kb_name}' has no source files in `raw/` to reindex.")

            _task_log(
                task_id,
                f"Re-indexing '{kb_name}' ({len(file_paths)} files) against signature {signature_hash}",
            )

            progress_tracker = ProgressTracker(kb_name, base_path)
            progress_tracker.task_id = task_id
            progress_tracker.update(
                ProgressStage.PROCESSING_DOCUMENTS,
                message_key="Re-indexing {{count}} document(s) with the selected embedding model...",
                message_params={"count": len(file_paths)},
                current=0,
                total=len(file_paths),
            )

            from deeptutor.services.rag.service import RAGService

            # provider=None → RAGService resolves the KB's DeepTutor-bound
            # engine, so re-indexing a PageIndex/LightRAG/GraphRAG KB stays on
            # that provider rather than forcing the default pipeline.
            rag_service = RAGService(kb_base_dir=str(base_path), provider=None)

            # Only files represented in the completed index may receive a
            # duplicate-detection hash. LlamaIndex may skip one malformed file
            # while successfully indexing its siblings (#1481).
            requested_files = {str(Path(path).resolve()) for path in file_paths}
            indexed_files: set[str] | None = None
            reindexed_hashes: dict[str, str] | None = None

            def remember_indexed_files(paths: list[str]) -> None:
                nonlocal indexed_files
                confirmed: set[str] = set()
                for path in paths:
                    resolved = str(Path(path).resolve())
                    if resolved in requested_files:
                        confirmed.add(resolved)
                indexed_files = (indexed_files or set()) | confirmed

            def _on_progress(batch_num: int, total_batches: int) -> None:
                progress_tracker.update(
                    ProgressStage.PROCESSING_DOCUMENTS,
                    message_key="Embedding batches: {{current}}/{{total}}",
                    message_params={"current": batch_num, "total": total_batches},
                    current=batch_num,
                    total=total_batches,
                )

            def _on_phase(phase: str) -> None:
                # Each import phase owns its counters; unknown progress is
                # explicit until that phase reports measurable work.
                progress_tracker.update(
                    ProgressStage.PROCESSING_DOCUMENTS,
                    message_key={
                        "parsing": "Parsing documents",
                        "chunking": "Chunking",
                        "embedding": "Vectorizing",
                        "publishing": "Publishing index",
                    }.get(phase, "Import phase: {{phase}}"),
                    message_params={"phase": phase},
                    phase=phase,
                )

            # The pipeline now raises the underlying error (embedding API
            # failure, parse error, etc.) so it surfaces in the task log
            # rather than being swallowed into a generic wrapper. A False
            # return is reserved for "no documents to index" — surface that
            # specifically too.
            def persist_terminal_state(candidate_root=None):
                completed_count = (
                    len(indexed_files) if indexed_files is not None else len(file_paths)
                )
                if candidate_root is None:
                    completed_at = datetime.now().isoformat()
                    metadata_file = kb_dir / "metadata.json"
                    try:
                        metadata = {}
                        if metadata_file.exists():
                            with open(metadata_file, encoding="utf-8") as handle:
                                loaded_metadata = json.load(handle)
                            if isinstance(loaded_metadata, dict):
                                metadata = loaded_metadata
                        metadata["last_updated"] = completed_at
                        metadata["last_indexed_at"] = completed_at
                        metadata["last_indexed_count"] = completed_count
                        metadata["last_indexed_action"] = "reindex"
                        if reindexed_hashes is not None:
                            metadata["file_hashes"] = reindexed_hashes
                        atomic_write_json(metadata_file, metadata, create_parent=False)
                    except Exception:
                        raise

                progress_tracker.update(
                    ProgressStage.COMPLETED,
                    "Re-index complete",
                    current=len(file_paths),
                    total=len(file_paths),
                    indexed_count=completed_count,
                    index_changed=True,
                    index_action="reindex",
                    publication_version=candidate_root.name if candidate_root else None,
                )
                try:
                    with open(progress_tracker.progress_file, encoding="utf-8") as handle:
                        persisted_progress = json.load(handle)
                except Exception as progress_err:
                    raise RuntimeError(
                        f"Re-index terminal state was not persisted for '{kb_name}'."
                    ) from progress_err
                expected_terminal_progress = {
                    "stage": ProgressStage.COMPLETED.value,
                    "task_id": task_id,
                    "progress_percent": 100,
                    "current": len(file_paths),
                    "total": len(file_paths),
                    "indexed_count": completed_count,
                    "index_changed": True,
                    "index_action": "reindex",
                }
                if not isinstance(persisted_progress, dict) or any(
                    persisted_progress.get(key) != value
                    for key, value in expected_terminal_progress.items()
                ):
                    raise RuntimeError(
                        f"Re-index terminal state was not persisted for '{kb_name}'."
                    )
                manager = KnowledgeBaseManager(base_dir=str(base_path))
                # ProgressTracker persists through its own manager instance. Refresh
                # this cached instance before clearing flags so stale processing
                # state cannot overwrite the completed status it just wrote.
                manager.config = manager._load_config()
                # Clear the legacy mismatch / needs_reindex flags now that an
                # index version matching the active config exists on disk.
                kb_entry = manager.config.get("knowledge_bases", {}).get(kb_name) or {}
                if kb_entry.get("status") != ("processing" if candidate_root else "ready"):
                    raise RuntimeError(
                        f"Re-index terminal state was not persisted for '{kb_name}'."
                    )
                if candidate_root is not None:
                    return
                mutated = False
                if signature_hash != LIGHTRAG_PROVIDER and kb_entry.get("needs_reindex"):
                    kb_entry["needs_reindex"] = False
                    mutated = True
                if signature_hash != LIGHTRAG_PROVIDER and kb_entry.get("embedding_mismatch"):
                    kb_entry.pop("embedding_mismatch", None)
                    mutated = True
                if mutated:
                    manager._save_config()

            success = await rag_service.initialize(
                task_id=task_id,
                kb_name=kb_name,
                file_paths=file_paths,
                progress_callback=_on_progress,
                phase_callback=_on_phase,
                parsing_progress_callback=progress_tracker.report_parser_progress,
                indexing_snapshot=indexing_snapshot,
                indexed_file_callback=remember_indexed_files,
                before_publish=persist_terminal_state
                if signature_hash == LIGHTRAG_PROVIDER
                else None,
                **(
                    {
                        "embedding_selection": embedding_selection,
                        "embedding_config": embedding_config,
                    }
                    if embedding_selection
                    else {}
                ),
            )
            if not success:
                raise RuntimeError(f"Re-index found no valid documents to index in '{kb_name}'.")
            index_published = signature_hash == LIGHTRAG_PROVIDER

            if indexed_files is not None:
                reindexed_hashes = await asyncio.to_thread(
                    hashes_for_indexed_files, sorted(indexed_files), raw_dir
                )

            persist_terminal_state()

            if indexed_files is not None and len(indexed_files) < len(file_paths):
                _task_log(
                    task_id,
                    f"Re-index skipped {len(file_paths) - len(indexed_files)} file(s); see parser logs.",
                    level="warning",
                )

            _task_log(task_id, f"Re-index of '{kb_name}' complete", level="success")
            task_manager.update_task_status(task_id, "completed")
            task_stream_manager.emit_complete(task_id, f"Re-index of '{kb_name}' complete")
        except Exception as e:
            import traceback as _tb

            error_msg = str(e)
            trace = _tb.format_exc()
            if index_published:
                _task_log(
                    task_id,
                    "LightRAG version was published; final status bookkeeping will be reconciled.",
                    level="warning",
                )
                _server_task_trace(task_id, trace)
                task_manager.update_task_status(task_id, "completed")
                task_stream_manager.emit_complete(task_id, f"Re-index of '{kb_name}' published")
                return
            failure_metadata = _exception_failure_metadata(e)
            _task_log(task_id, f"Re-index failed: {error_msg}", level="error")
            _server_task_trace(task_id, trace)
            task_manager.update_task_status(task_id, "error", error=error_msg)
            try:
                ProgressTracker(kb_name, Path(base_dir)).update(
                    ProgressStage.ERROR,
                    f"Re-index failed: {error_msg}",
                    error=error_msg,
                    **failure_metadata,
                )
            except Exception as progress_err:
                # The task-level error above stays authoritative; degrade loudly
                # instead of silently, so a stale KB progress view is explainable.
                logger.warning(
                    "[%s] Re-index of '%s' failed, and persisting its error progress "
                    "also failed (%s); the KB progress view may stay stale.",
                    task_id,
                    kb_name,
                    progress_err,
                )
            task_stream_manager.emit_failed(task_id, error_msg, **failure_metadata)


