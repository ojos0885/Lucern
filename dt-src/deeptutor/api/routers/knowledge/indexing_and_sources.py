"""Knowledge Base reindex, progress WebSocket, linked folder sync, GitHub & Web source routes."""

import asyncio
from contextlib import contextmanager
from datetime import datetime
import logging
from pathlib import Path
from typing import Annotated, Any

from anyio import CancelScope
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Form,
    HTTPException,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from deeptutor.api.contracts.responses import knowledge as knowledge_responses
from deeptutor.api.routers._websocket import websocket_io
from deeptutor.api.routers.auth import require_admin
from deeptutor.api.utils.progress_broadcaster import ProgressBroadcaster
from deeptutor.api.utils.task_id_manager import TaskIDManager
from deeptutor.api.utils.task_log_stream import get_task_stream_manager
from deeptutor.core.errors import AccessError
from deeptutor.knowledge.manager import KnowledgeBaseManager
from deeptutor.knowledge.progress_tracker import ProgressStage, ProgressTracker
from deeptutor.multi_user.context import (
    get_current_user,
    reset_current_user,
)
from deeptutor.multi_user.knowledge_access import (
    manager_for_resource,
    resolve_kb,
)
from deeptutor.services.config.lightrag_roles import (
    LightRagIndexingSelection,
)
from deeptutor.services.rag.factory import (
    DEFAULT_PROVIDER,
    LIGHTRAG_PROVIDER,
    normalize_provider_name,
    provider_uses_embedding_versions,
)
from deeptutor.services.web_source.scheduler import get_web_source_sync_scheduler
from deeptutor.services.workspace.knowledge import workspace_id_for_kb_base_dir
from deeptutor.utils.error_utils import format_exception_message
from deeptutor.utils.file_types import FileTypeRouter

logger = logging.getLogger(__name__)

from .shared import (
    IndexingLLMSelectionRequest,
    LinkedFolderInfo,
    LinkFolderRequest,
    SyncFolderResponse,
    _assert_kb_writable_or_409,
    _assert_not_connected_kb,
    _assert_provider_ready,
    _build_unique_task_id,
    _current_kb_base_dir,
    _freeze_append_indexing,
    _load_kb_entry_or_404,
    _mark_kb_queued_for_processing,
    _matching_index_is_valid,
    _resolve_embedding_form,
    _validate_registered_provider,
    _writable_kb,
)
from .tasks import (
    guard_index_job,
    run_reindex_task,
    run_resume_indexing_task,
    run_upload_processing_task,
)

router = APIRouter()
ws_router = APIRouter()


@router.get("/knowledge-bases/{kb_name}/reindex-config")
def get_reindex_config(kb_name: str, embedding_model: str = "") -> dict[str, Any]:
    """Retired endpoint: LightRAG rebuild config is no longer applicable."""
    raise HTTPException(
        status_code=410,
        detail="LightRAG has been retired. Use Native Hybrid or PageIndex OSS.",
    )


@router.post(
    "/knowledge-bases/{kb_name}/reindex",
    response_model=knowledge_responses.ReindexKnowledgeBaseResponse,
    response_model_exclude_unset=True,
)
async def reindex_knowledge_base(
    kb_name: str,
    background_tasks: BackgroundTasks,
    indexing_llm: str = Form(""),
    config_fingerprint: Annotated[str, Form()] = "",
    embedding_model: Annotated[str, Form()] = "",
) -> dict[str, Any]:
    """Re-index ``kb_name`` through its bound RAG provider.

    LlamaIndex keys versions by the selected embedding model. The other
    providers keep synthetic provider-keyed versions, so they should rebuild
    without requiring an embedding-signature precheck.
    """
    from contextlib import nullcontext

    from deeptutor.knowledge import lifecycle
    from deeptutor.knowledge.indexing_run import visible_run
    from deeptutor.services.embedding.config import embedding_config_scope
    from deeptutor.services.rag.embedding_binding import binding_fields
    from deeptutor.services.rag.embedding_signature import (
        signature_from_config,
        signature_from_embedding_config,
    )
    from deeptutor.services.rag.index_probe import has_ready_provider_index
    from deeptutor.services.rag.index_versioning import find_matching_version

    def _prepare_sync() -> tuple[dict[str, Any], dict[str, Any] | None]:
        manager, resolved_name, kb_base_dir = _writable_kb(kb_name)
        kb_entry = _load_kb_entry_or_404(manager, resolved_name)
        _assert_not_connected_kb(resolved_name, kb_entry)
        force_reindex = str(kb_entry.get("status") or "").lower() == "error"

        epoch = lifecycle.generation(kb_base_dir / resolved_name)
        previous_run = visible_run(kb_base_dir / resolved_name)
        if previous_run:
            if previous_run["state"] == "running":
                raise HTTPException(
                    status_code=409, detail="An indexing worker still owns this knowledge base."
                )
            force_reindex = force_reindex or previous_run["state"] in {
                "partial",
                "failed",
                "cancelled",
                "interrupted",
            }
        kb_provider = _validate_registered_provider(
            kb_entry.get("rag_provider") or DEFAULT_PROVIDER
        )
        embedding_selection, embedding_config = _resolve_embedding_form(
            embedding_model, kb_provider, kb_entry
        )
        if isinstance(embedding_model, str) and embedding_model:
            force_reindex = True

        with embedding_config_scope(embedding_config) if embedding_config else nullcontext():
            _assert_provider_ready(kb_provider)
        indexing_snapshot = None
        kb_dir = kb_base_dir / resolved_name
        signature_hash = kb_provider

        if (
            isinstance(embedding_model, str)
            and embedding_model
            and embedding_selection
            and not has_ready_provider_index(kb_dir, kb_provider)
            and not FileTypeRouter.collect_supported_files(kb_dir / "raw", recursive=True)
        ):
            kb_entry.update(binding_fields(embedding_selection, embedding_config))
            kb_entry["needs_reindex"] = False
            kb_entry["status"] = "ready"
            manager._save_config()
            return (
                {
                    "message": "Embedding model updated for the empty knowledge base.",
                    "task_id": None,
                    "noop": True,
                },
                None,
            )
        if provider_uses_embedding_versions(kb_provider):
            signature = (
                signature_from_config(embedding_config)
                if embedding_config
                else signature_from_embedding_config()
            )
            if signature is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "No embedding model is configured. Set up the embedding "
                        "profile in Settings before re-indexing."
                    ),
                )

            signature_hash = signature.hash()
            matching_version = find_matching_version(kb_dir, signature)
            matching_valid = _matching_index_is_valid(resolved_name, matching_version)
            if (
                matching_version
                and matching_version.get("layout") == "flat"
                and matching_valid
                and not force_reindex
            ):
                return (
                    {
                        "message": (
                            f"Knowledge base '{resolved_name}' already has an index for the "
                            "active embedding configuration; no reindex needed."
                        ),
                        "task_id": None,
                        "signature": signature_hash,
                        "noop": True,
                    },
                    None,
                )

        task_id = _build_unique_task_id("kb_reindex", resolved_name)
        get_task_stream_manager().ensure_task(task_id)

        with lifecycle.writer(kb_dir, epoch):
            _mark_kb_queued_for_processing(
                manager, resolved_name, task_id, "Queueing re-index...", status="initializing"
            )

        task_kwargs: dict[str, Any] = {
            "kb_name": resolved_name,
            "base_dir": str(kb_base_dir),
            "task_id": task_id,
            "signature_hash": signature_hash,
            "_epoch": epoch,
            "indexing_snapshot": indexing_snapshot,
            "owner": get_current_user(),
            "storage_workspace_id": workspace_id_for_kb_base_dir(kb_base_dir),
        }
        if embedding_selection:
            task_kwargs["embedding_selection"] = embedding_selection
            task_kwargs["embedding_config"] = embedding_config
        return (
            {
                "message": f"Re-indexing '{resolved_name}' in the background.",
                "task_id": task_id,
                "signature": signature_hash,
                "noop": False,
            },
            task_kwargs,
        )

    try:
        payload, task_kwargs = await asyncio.to_thread(_prepare_sync)
        if task_kwargs is not None:
            target = Path(task_kwargs["base_dir"]) / task_kwargs["kb_name"]
            epoch = task_kwargs.pop("_epoch")
            background_tasks.add_task(
                guard_index_job(run_reindex_task, target, task_kwargs["task_id"], epoch=epoch),
                **task_kwargs,
            )
        return payload
    except (lifecycle.IndexingBusyError, lifecycle.IndexingCancelled) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (HTTPException, AccessError):
        raise
    except Exception as e:
        logger.error(f"Failed to start reindex for '{kb_name}': {e}")
        raise HTTPException(status_code=500, detail=format_exception_message(e))


@router.put("/knowledge-bases/{kb_name}/indexing-policy")
def update_pending_indexing_policy(
    kb_name: str,
    payload: LightRagIndexingSelection | IndexingLLMSelectionRequest,
) -> dict[str, Any]:
    """Reject obsolete model edits instead of saving a policy that will not apply."""
    manager, kb_name, _ = _writable_kb(kb_name)
    _load_kb_entry_or_404(manager, kb_name)
    raise HTTPException(
        status_code=409,
        detail="Empty LightRAG knowledge bases follow defaults. Configure models in Settings.",
    )


@router.post(
    "/knowledge-bases/{kb_name}/retry",
    response_model=knowledge_responses.RetryKnowledgeBaseResponse,
    response_model_exclude_unset=True,
)
async def retry_knowledge_base(
    kb_name: str,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    """Retry a failed KB initialization/indexing run from its stored raw files."""
    try:
        manager, resolved_name, _ = _writable_kb(kb_name)
        kb_entry = _load_kb_entry_or_404(manager, resolved_name)
        status = str(kb_entry.get("status") or "").lower()
        progress = kb_entry.get("progress") if isinstance(kb_entry.get("progress"), dict) else {}
        progress_stage = str(progress.get("stage") or "").lower()
        if status != "error" and progress_stage != "error":
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Knowledge base '{resolved_name}' is not in an error state. "
                    "Use re-index when you want to rebuild a healthy knowledge base."
                ),
            )
        if normalize_provider_name(kb_entry.get("rag_provider")) == LIGHTRAG_PROVIDER:
            raise HTTPException(
                status_code=409,
                detail="Review current defaults in Index versions and confirm the LightRAG rebuild.",
            )
        return await reindex_knowledge_base(
            kb_name, background_tasks, indexing_llm="", config_fingerprint="", embedding_model=""
        )
    except (HTTPException, AccessError):
        raise
    except Exception as e:
        logger.error(f"Failed to retry KB '{kb_name}': {e}")
        raise HTTPException(status_code=500, detail=format_exception_message(e))


@router.get(
    "/knowledge-bases/{kb_name}/indexing-run",
    response_model=knowledge_responses.GetIndexingRunResponse,
    response_model_exclude_unset=True,
)
def get_indexing_run(kb_name: str):
    """Pure durable diagnostics; reading never recreates a task or retries work."""
    from deeptutor.knowledge.indexing_run import visible_run

    resource = resolve_kb(kb_name)
    return {"run": visible_run(resource.base_dir / resource.name)}


@router.post(
    "/knowledge-bases/{kb_name}/indexing-run/{task_id}/cancel",
    response_model=knowledge_responses.CancelIndexingRunResponse,
    response_model_exclude_unset=True,
)
async def cancel_indexing_run(kb_name: str, task_id: str):
    from deeptutor.knowledge.indexing_run import request_cancel

    def _cancel_sync():
        _, name, base_dir = _writable_kb(kb_name)
        if not request_cancel(base_dir / name, task_id):
            raise HTTPException(status_code=409, detail="This indexing run is no longer active.")
        return {
            "cancel_requested": True,
            "message": "Cancellation takes effect at the next safe boundary; completed parser outputs remain reusable.",
        }

    return await asyncio.to_thread(_cancel_sync)


@router.post(
    "/knowledge-bases/{kb_name}/indexing-run/{task_id}/resume",
    response_model=knowledge_responses.ResumeIndexingRunResponse,
    response_model_exclude_unset=True,
)
def resume_indexing_run(kb_name: str, task_id: str, background_tasks: BackgroundTasks):
    """Continue an interrupted run from its durable checkpoint (T16).

    A server restart cannot keep the original asyncio task alive; what it can do
    is keep the journal and resume the *unpublished* documents, reusing the
    parse cache for what was already read. Published documents stay in the new
    journal so each document's result remains visible.
    """
    from deeptutor.knowledge import lifecycle
    from deeptutor.knowledge.indexing_run import visible_run

    manager, resolved_name, kb_base_dir = _writable_kb(kb_name)
    kb_dir = Path(kb_base_dir) / resolved_name
    epoch = lifecycle.generation(kb_dir)
    run = visible_run(kb_dir)
    if not run:
        raise HTTPException(
            status_code=404, detail="No durable indexing run is recorded for this knowledge base."
        )
    if run.get("task_id") != task_id:
        raise HTTPException(
            status_code=409, detail="A newer indexing run owns this knowledge base."
        )
    if run.get("state") == "running":
        raise HTTPException(
            status_code=409, detail="An indexing worker still owns this knowledge base."
        )
    documents = run.get("documents") if isinstance(run.get("documents"), dict) else {}
    remaining: list[str] = []
    for key, doc in documents.items():
        if doc.get("status") in {"completed", "excluded"}:
            continue
        candidate = kb_dir / "raw" / key
        if candidate.is_file() and not candidate.is_symlink():
            remaining.append(str(candidate))
    if not remaining:
        return {
            "resumed": False,
            "reason": "nothing_left",
            "remaining": 0,
            "message": "Every document of this run is already published.",
        }
    kb_entry = _load_kb_entry_or_404(manager, resolved_name)
    kb_provider = _validate_registered_provider(kb_entry.get("rag_provider") or DEFAULT_PROVIDER)
    new_task_id = _build_unique_task_id("kb_resume", resolved_name)
    get_task_stream_manager().ensure_task(new_task_id)
    background_tasks.add_task(
        guard_index_job(run_resume_indexing_task, kb_dir, new_task_id, epoch=epoch),
        kb_name=resolved_name,
        base_dir=str(kb_base_dir),
        file_paths=remaining,
        seed_documents=documents,
        resume_of=task_id,
        rag_provider=kb_provider,
        task_id=new_task_id,
        owner=get_current_user(),
    )
    logger.info(
        "Resuming interrupted indexing for '%s': %s document(s) remaining (task %s -> %s)",
        resolved_name,
        len(remaining),
        task_id,
        new_task_id,
    )
    return {
        "resumed": True,
        "task_id": new_task_id,
        "remaining": len(remaining),
        "documents": [
            key
            for key, doc in documents.items()
            if doc.get("status") not in {"completed", "excluded"}
        ],
    }


@router.get(
    "/knowledge-bases/{kb_name}/indexing-readiness",
    response_model=knowledge_responses.GetIndexingReadinessResponse,
    response_model_exclude_unset=True,
)
async def get_indexing_readiness(kb_name: str):
    from deeptutor.services.embedding.config import get_embedding_config
    from deeptutor.services.parsing import get_parse_service
    from deeptutor.services.parsing.engines.factory import get_parser

    def _readiness_sync():
        resource = resolve_kb(kb_name)
        engine = get_parse_service().active_engine()
        parser = get_parser(engine)
        config = parser.resolve_config()
        report = parser.is_ready(config)
        embedding = get_embedding_config()
        return {
            "parser": engine,
            "ready": report.ready,
            "reason": report.reason,
            "message": report.message,
            "formats": sorted(parser.supported_formats()),
            "mode": getattr(config, "mode", None),
            "device": getattr(config, "device", None),
            "embedding_model": embedding.model,
            "embedding_configured": bool(embedding.model),
            "source_count": len(
                FileTypeRouter.collect_supported_files(
                    resource.base_dir / resource.name / "raw", recursive=True
                )
            ),
            "note": "Readiness checks configuration and local prerequisites; runtime downloads, resource limits and provider responses can still fail.",
        }

    return await asyncio.to_thread(_readiness_sync)


@router.get(
    "/knowledge-bases/{kb_name}/progress",
    response_model=knowledge_responses.GetProgressResponse,
    response_model_exclude_unset=True,
)
def get_progress(kb_name: str):
    """Get initialization progress for a knowledge base"""
    try:
        resource = resolve_kb(kb_name)
        progress_tracker = ProgressTracker(resource.name, resource.base_dir)
        progress = progress_tracker.get_progress()

        if progress is None:
            return {"status": "not_started", "message": "Initialization not started"}

        if isinstance(progress, dict) and "status" not in progress:
            return {
                **progress,
                "status": str(progress.get("stage") or "unknown"),
                "message": str(progress.get("message") or ""),
            }

        return progress
    except (HTTPException, AccessError):
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post(
    "/knowledge-bases/{kb_name}/progress/clear",
    response_model=knowledge_responses.ClearProgressResponse,
    response_model_exclude_unset=True,
)
def clear_progress(kb_name: str):
    """Clear progress file for a knowledge base (useful for stuck states)"""
    try:
        _, resolved_name, base_dir = _writable_kb(kb_name)
        progress_tracker = ProgressTracker(resolved_name, base_dir)
        progress_tracker.clear()
        return {"status": "success", "message": f"Progress cleared for {kb_name}"}
    except (HTTPException, AccessError):
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _progress_age_seconds(timestamp: object) -> float | None:
    """Age of a progress snapshot timestamp in seconds, ``None`` if unknown.

    A malformed timestamp means freshness cannot be determined; callers fall
    back to their inactive/stale handling, and the anomaly is logged so a
    corrupt snapshot cannot silently disable liveness detection.
    """
    if not timestamp:
        return None
    try:
        parsed = datetime.fromisoformat(str(timestamp))
        return (datetime.now() - parsed).total_seconds()
    except (TypeError, ValueError) as exc:
        logger.warning("Cannot determine progress age from timestamp %r: %s", timestamp, exc)
        return None


class _ProgressSubscription:
    """Give the router ownership of sends made under the broadcaster's lock."""

    def __init__(self, websocket: WebSocket):
        self.websocket = websocket
        self.closed = False
        self._lock = asyncio.Lock()
        self._writing: asyncio.Task[None] | None = None

    async def send_json(self, frame: dict) -> None:
        async with self._lock:
            if self.closed:
                raise WebSocketDisconnect()
            self._writing = asyncio.create_task(self.websocket.send_json(frame))
            try:
                with websocket_io():
                    async with asyncio.timeout(10):
                        await self._writing
            except asyncio.CancelledError:
                # Cancelling just this send must not cancel the shared broadcast.
                caller = asyncio.current_task()
                if self.closed and caller is not None and not caller.cancelling():
                    raise WebSocketDisconnect() from None
                raise
            except WebSocketDisconnect:
                self.closed = True
                raise
            finally:
                self._writing = None

    def stop(self) -> None:
        self.closed = True
        if self._writing is not None:
            self._writing.cancel()


@ws_router.websocket("/knowledge-bases/{kb_name}/progress")
async def websocket_progress(websocket: WebSocket, kb_name: str):
    """WebSocket endpoint for real-time progress updates"""
    from deeptutor.api.routers.auth import ws_auth_failed, ws_authenticate_and_accept

    user_token = await ws_authenticate_and_accept(websocket)
    if user_token is ws_auth_failed:
        return

    broadcaster = None
    subscription_key = kb_name
    subscriber = _ProgressSubscription(websocket)

    async def receive_text():
        with websocket_io():
            return await websocket.receive_text()

    try:
        from deeptutor.services.workspace.knowledge import parse_kb_id

        broadcaster = ProgressBroadcaster.get_instance()
        if parse_kb_id(kb_name) is not None:
            resource = resolve_kb(kb_name)
            base_dir, kb_name = resource.base_dir, resource.name
            # Qualified catalogs use the durable polling path below, avoiding
            # the legacy broadcaster's unqualified name channel.
            subscription_key = f"{base_dir}/{kb_name}"
        else:
            base_dir = _current_kb_base_dir()
        await broadcaster.connect(subscription_key, subscriber)
        progress_tracker = ProgressTracker(kb_name, base_dir)
        initial_progress = progress_tracker.get_progress()
        expected_task_id = websocket.query_params.get("task_id")
        task_manager = TaskIDManager.get_instance()

        try:
            kb_info = KnowledgeBaseManager(base_dir=str(base_dir)).get_info(kb_name)
            kb_is_ready = bool(kb_info.get("statistics", {}).get("rag_initialized"))
        except Exception:
            kb_is_ready = False

        if expected_task_id:
            progress_task_id = initial_progress.get("task_id") if initial_progress else None
            stage = initial_progress.get("stage") if initial_progress else None
            task_metadata = task_manager.get_task_metadata(expected_task_id)

            # A terminal snapshot is durable and authoritative. Always replay
            # it, including completed snapshots for already-ready KBs.
            if progress_task_id == expected_task_id and stage in {"completed", "error"}:
                await subscriber.send_json({"type": "progress", "data": initial_progress})
                return

            if not task_metadata:
                # Task IDs and background asyncio tasks are process-local. If
                # the browser reconnects with an expected id that this process
                # does not know, the server was restarted (or the task was
                # evicted) and it cannot ever produce another event. Convert
                # that orphan into a durable, retryable terminal state so both
                # SSE and WebSocket consumers settle immediately.
                error_message = (
                    "Knowledge-base processing was interrupted by a server restart. "
                    "Retry the operation to continue."
                )
                if progress_task_id == expected_task_id and stage not in {
                    "completed",
                    "error",
                }:
                    progress_tracker.task_id = expected_task_id
                    progress_tracker.update(
                        ProgressStage.ERROR,
                        message=error_message,
                        error=error_message,
                        error_code="knowledge_task_interrupted",
                        retryable=True,
                    )
                    initial_progress = progress_tracker.get_progress()
                else:
                    initial_progress = {
                        "kb_name": kb_name,
                        "task_id": expected_task_id,
                        "stage": "error",
                        "message": error_message,
                        "error": error_message,
                        "error_code": "knowledge_task_interrupted",
                        "retryable": True,
                        "progress_percent": 0,
                        "timestamp": datetime.now().isoformat(),
                    }
                get_task_stream_manager().emit_failed(
                    expected_task_id,
                    error_message,
                    error_code="knowledge_task_interrupted",
                    retryable=True,
                )
                await subscriber.send_json({"type": "progress", "data": initial_progress})
                return

            task_status = str(task_metadata.get("status") or "")
            if task_status in {"completed", "error", "cancelled"}:
                is_completed = task_status == "completed"
                message = (
                    "Knowledge-base processing completed."
                    if is_completed
                    else str(task_metadata.get("error") or "Knowledge-base processing failed.")
                )
                terminal_progress = {
                    "kb_name": kb_name,
                    "task_id": expected_task_id,
                    "stage": "completed" if is_completed else "error",
                    "message": message,
                    "progress_percent": 100 if is_completed else 0,
                    "timestamp": str(
                        task_metadata.get("finished_at") or datetime.now().isoformat()
                    ),
                }
                if not is_completed:
                    terminal_progress.update(
                        {
                            "error": message,
                            "error_code": "knowledge_task_failed",
                            "retryable": True,
                        }
                    )
                await subscriber.send_json({"type": "progress", "data": terminal_progress})
                return

        # Fast path: no active task — send current state and close immediately
        # This prevents infinite polling loops for ready or legacy KBs.
        has_active_task = False
        initial_ts: object = None
        initial_age_seconds: float | None = None
        if initial_progress:
            stage = initial_progress.get("stage")
            if stage not in ("completed", "error", None):
                ts = initial_progress.get("timestamp")
                if ts:
                    initial_ts = ts
                    initial_age_seconds = _progress_age_seconds(ts)
                    if initial_age_seconds is not None:
                        has_active_task = initial_age_seconds < 120

        if not has_active_task and not expected_task_id:
            if kb_is_ready:
                await subscriber.send_json(
                    {
                        "type": "progress",
                        "data": {
                            "stage": "completed",
                            "message": "Knowledge base is ready.",
                            "percent": 100,
                            "current": 1,
                            "total": 1,
                        },
                    }
                )
            else:
                await subscriber.send_json(
                    {
                        "type": "progress",
                        "data": initial_progress
                        or {
                            "stage": "error",
                            "message": "Knowledge base needs reindex or initialization.",
                        },
                    }
                )
            return

        if initial_progress:
            stage = initial_progress.get("stage")
            timestamp = initial_progress.get("timestamp")
            progress_task_id = initial_progress.get("task_id")

            should_send = False
            if expected_task_id and progress_task_id and progress_task_id != expected_task_id:
                should_send = False
            elif expected_task_id and progress_task_id == expected_task_id:
                should_send = True
            elif stage == "error" or not kb_is_ready:
                should_send = True
            elif stage != "completed" and timestamp:
                # The same snapshot timestamp may already have been assessed
                # above; reuse that result so one corrupt timestamp yields one
                # warning instead of one per freshness check.
                age_seconds = (
                    initial_age_seconds
                    if timestamp is initial_ts
                    else _progress_age_seconds(timestamp)
                )
                if age_seconds is not None and age_seconds < 300:
                    should_send = True

            if should_send:
                await subscriber.send_json({"type": "progress", "data": initial_progress})

        last_timestamp = initial_progress.get("timestamp") if initial_progress else None

        while not subscriber.closed:
            try:
                try:
                    await asyncio.wait_for(receive_text(), timeout=1.0)
                except asyncio.TimeoutError:
                    current_progress = progress_tracker.get_progress()
                    if current_progress:
                        progress_task_id = current_progress.get("task_id")
                        if (
                            expected_task_id
                            and progress_task_id
                            and progress_task_id != expected_task_id
                        ):
                            continue
                        current_timestamp = current_progress.get("timestamp")
                        if current_timestamp != last_timestamp:
                            await subscriber.send_json(
                                {"type": "progress", "data": current_progress}
                            )
                            last_timestamp = current_timestamp

                            if current_progress.get("stage") in ["completed", "error"]:
                                await asyncio.sleep(3)
                                break
                    if expected_task_id:
                        task_metadata = task_manager.get_task_metadata(expected_task_id)
                        task_status = str((task_metadata or {}).get("status") or "")
                        if task_status in {"completed", "error", "cancelled"}:
                            is_completed = task_status == "completed"
                            message = (
                                "Knowledge-base processing completed."
                                if is_completed
                                else str(
                                    (task_metadata or {}).get("error")
                                    or "Knowledge-base processing failed."
                                )
                            )
                            await subscriber.send_json(
                                {
                                    "type": "progress",
                                    "data": {
                                        "kb_name": kb_name,
                                        "task_id": expected_task_id,
                                        "stage": "completed" if is_completed else "error",
                                        "message": message,
                                        "error": None if is_completed else message,
                                        "error_code": (
                                            None if is_completed else "knowledge_task_failed"
                                        ),
                                        "retryable": False if is_completed else True,
                                        "progress_percent": 100 if is_completed else 0,
                                        "timestamp": str(
                                            (task_metadata or {}).get("finished_at")
                                            or datetime.now().isoformat()
                                        ),
                                    },
                                }
                            )
                            break
                    continue

            except WebSocketDisconnect:
                break
            except Exception:
                break

    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.debug(f"Progress WS error: {e}")
        try:
            await subscriber.send_json({"type": "error", "message": str(e)})
        except Exception as send_error:
            # Usually a client that is already gone; trace it so a genuinely
            # broken send path cannot vanish.
            logger.debug("Failed to deliver error frame on progress WS: %s", send_error)
    finally:
        # A stalled broadcast can itself own the lock needed by disconnect().
        subscriber.stop()

        async def detach():
            try:
                if broadcaster is not None:
                    await broadcaster.disconnect(subscription_key, subscriber)
            except (ClientDisconnect, WebSocketDisconnect):
                pass
            finally:
                try:
                    async with asyncio.timeout(2):
                        await websocket.close()
                except Exception as close_error:
                    logger.debug("Failed to close progress WS: %s", close_error)

        try:
            with CancelScope(shield=True):
                cleanup = asyncio.create_task(detach())
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    await cleanup
                    raise
        finally:
            # Context tokens must be reset in the task that authenticated the socket.
            if user_token is not None:
                try:
                    reset_current_user(user_token)
                except Exception as reset_error:
                    logger.warning(
                        "Failed to reset user context after progress WS: %s", reset_error
                    )


@router.post(
    "/knowledge-bases/{kb_name}/link-folder",
    response_model=LinkedFolderInfo,
    dependencies=[Depends(require_admin)],
)
def link_folder(kb_name: str, request: LinkFolderRequest):
    """
    Link a local folder to a knowledge base.

    This allows syncing documents from a local folder (which can be
    synced with SharePoint, Google Drive, OneLake, etc.) to the KB.

    The folder path supports:
    - Absolute paths: /Users/name/Documents or C:\\Users\\name\\Documents
    - Home directory: ~/Documents
    - Relative paths (resolved from server working directory)
    """
    try:
        manager, resolved_name, _ = _writable_kb(kb_name)
        _assert_not_connected_kb(resolved_name, _load_kb_entry_or_404(manager, resolved_name))
        folder_info = manager.link_folder(resolved_name, request.folder_path)
        logger.info(f"Linked folder '{request.folder_path}' to KB '{kb_name}'")
        return LinkedFolderInfo(**folder_info)
    except (HTTPException, AccessError):
        raise
    except ValueError as e:
        error_msg = str(e)
        if "not found" in error_msg.lower():
            raise HTTPException(status_code=404, detail=error_msg)
        raise HTTPException(status_code=400, detail=error_msg)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/knowledge-bases/{kb_name}/linked-folders", response_model=list[LinkedFolderInfo])
def get_linked_folders(kb_name: str):
    """Get list of linked folders for a knowledge base."""
    try:
        resource = resolve_kb(kb_name)
        manager = manager_for_resource(resource)
        folders = manager.get_linked_folders(resource.name)
        return [LinkedFolderInfo(**f) for f in folders]
    except (HTTPException, AccessError):
        raise
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Knowledge base '{kb_name}' not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete(
    "/knowledge-bases/{kb_name}/linked-folders/{folder_id}",
    response_model=knowledge_responses.UnlinkFolderResponse,
    response_model_exclude_unset=True,
)
def unlink_folder(kb_name: str, folder_id: str):
    """Unlink a folder from a knowledge base."""
    try:
        manager, resolved_name, _ = _writable_kb(kb_name)
        _assert_not_connected_kb(resolved_name, _load_kb_entry_or_404(manager, resolved_name))
        success = manager.unlink_folder(resolved_name, folder_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Folder '{folder_id}' not found")
        logger.info(f"Unlinked folder '{folder_id}' from KB '{kb_name}'")
        return {"message": "Folder unlinked successfully", "folder_id": folder_id}
    except (HTTPException, AccessError):
        raise
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Knowledge base '{kb_name}' not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post(
    "/knowledge-bases/{kb_name}/sync-folder/{folder_id}",
    response_model=SyncFolderResponse,
)
def sync_folder(kb_name: str, folder_id: str, background_tasks: BackgroundTasks):
    """
    Sync files from a linked folder to the knowledge base.

    This scans the linked folder for supported documents and processes
    any new files that haven't been added yet.
    """
    from deeptutor.knowledge import lifecycle

    try:
        manager, kb_name, kb_base_dir = _writable_kb(kb_name)
        kb_dir = Path(kb_base_dir) / kb_name
        epoch = lifecycle.generation(kb_dir)
        kb_entry = _load_kb_entry_or_404(manager, kb_name)
        _assert_kb_writable_or_409(kb_name, kb_entry)
        kb_provider = _validate_registered_provider(
            kb_entry.get("rag_provider") or DEFAULT_PROVIDER
        )

        # Get linked folders and find the one with matching ID
        folders = manager.get_linked_folders(kb_name)
        folder_info = next((f for f in folders if f["id"] == folder_id), None)

        if not folder_info:
            raise HTTPException(status_code=404, detail=f"Linked folder '{folder_id}' not found")

        folder_path = folder_info["path"]

        # Check for changes (new or modified files)
        changes = manager.detect_folder_changes(kb_name, folder_id)
        files_to_process = changes["new_files"] + changes["modified_files"]

        if not files_to_process:
            # A completed scan is a successful sync even when it found no work.
            # Persisting this timestamp makes the UI's "last successful sync"
            # truthful for empty and already-current folders as well.
            with lifecycle.writer(kb_dir, epoch):
                manager.update_folder_sync_state(kb_name, folder_id, [])
            return SyncFolderResponse(
                message="No new or modified files to sync",
                folder_path=folder_path,
                files=[],
                new_files=0,
                modified_files=0,
                file_count=0,
                task_id=None,
            )

        logger.info(
            f"Syncing {len(files_to_process)} files from folder '{folder_path}' to KB '{kb_name}'"
        )
        task_id = _build_unique_task_id("kb_upload", f"{kb_name}_folder_{folder_id}")
        get_task_stream_manager().ensure_task(task_id)

        # NOTE: We DO NOT update sync state here anymore.
        # It is updated in run_upload_processing_task only after successful processing.
        # This prevents marking files as synced if processing fails (race condition fix).

        with lifecycle.writer(kb_dir, epoch):
            _mark_kb_queued_for_processing(
                manager,
                kb_name,
                task_id,
                f"Syncing {len(files_to_process)} file(s) from linked folder...",
            )

        # Add background task to process files
        accepted_snapshot = _freeze_append_indexing(kb_name, kb_base_dir, kb_provider)
        background_tasks.add_task(
            guard_index_job(run_upload_processing_task, kb_dir, task_id, epoch=epoch),
            accepted_indexing_snapshot=accepted_snapshot,
            kb_name=kb_name,
            base_dir=str(kb_base_dir),
            uploaded_file_paths=files_to_process,
            task_id=task_id,
            rag_provider=kb_provider,
            folder_id=folder_id,  # Pass folder_id to update state on success
            folder_root=folder_path,  # Preserve each file's path relative to this root
            owner=get_current_user(),
            storage_workspace_id=workspace_id_for_kb_base_dir(kb_base_dir),
        )

        return SyncFolderResponse(
            message=f"Syncing {len(files_to_process)} files from linked folder",
            folder_path=folder_path,
            files=files_to_process,
            new_files=changes["new_count"],
            modified_files=changes["modified_count"],
            file_count=len(files_to_process),
            task_id=task_id,
        )
    except (lifecycle.IndexingBusyError, lifecycle.IndexingCancelled) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (HTTPException, AccessError):
        raise
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Knowledge base '{kb_name}' not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class AddGitHubSourceRequest(BaseModel):
    repo: str
    branch: str = "main"
    path: str = ""
    glob: str = "*.md"


class GitHubSourceInfo(BaseModel):
    id: str
    repo: str
    branch: str
    path: str
    glob: str
    enabled: bool = True
    last_synced_sha: str = ""
    last_synced_at: str = ""
    last_sync_status: str = "pending"
    last_sync_error: str | None = None
    files_synced: int = 0
    added_at: str = ""


class AddWebSourceRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    max_depth: int = Field(default=3, ge=1, le=5)
    max_pages: int = Field(default=200, ge=1, le=200)


class BilingualPairingInfo(BaseModel):
    pairing_id: str
    source_url: str
    target_url: str
    source_file: str = ""
    target_file: str = ""
    source_lang: str = ""
    target_lang: str = ""
    pairing_method: str = "hreflang"
    updated_at: int = 0


class WebSourceInfo(BaseModel):
    id: str
    url: str
    max_depth: int = 3
    max_pages: int = 200
    enabled: bool = True
    auto_sync_enabled: bool = True
    sync_interval_hours: int = Field(default=24, ge=1, le=168)
    page_count: int = 0
    last_synced_at: str = ""
    last_sync_status: str = "pending"
    last_sync_error: str | None = None
    added_at: str = ""
    navigation: dict | None = None
    bilingual_pairings: list[dict[str, Any]] = Field(default_factory=list)


class WebSourceScheduleUpdate(BaseModel):
    auto_sync_enabled: bool
    sync_interval_hours: int = Field(default=24, ge=1, le=168)


class WebSourceSyncJobInfo(BaseModel):
    owner_id: str
    kb_name: str
    source_id: str
    state: str
    next_run_at: int
    last_run_at: int | None = None
    attempt: int = 0
    error: str | None = None
    cancel_requested: bool = False


@contextmanager
def _knowledge_source_errors(kb_name: str, *, validation_status: int = 404):
    """Translate source-service failures without duplicating route ladders."""
    from deeptutor.knowledge.lifecycle import IndexingBusyError, IndexingCancelled

    try:
        yield
    except (HTTPException, AccessError):
        raise
    except (IndexingBusyError, IndexingCancelled) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        detail = str(exc)
        status_code = (
            404 if validation_status == 404 or "not found" in detail.lower() else validation_status
        )
        if validation_status == 404:
            detail = f"KB '{kb_name}' not found"
        raise HTTPException(status_code=status_code, detail=detail) from exc
    except Exception as exc:
        logger.exception("Knowledge source operation failed for %s", kb_name)
        raise HTTPException(status_code=500, detail="Knowledge source operation failed") from exc


@router.post("/knowledge-bases/{kb_name}/github-source", response_model=GitHubSourceInfo)
def add_github_source(kb_name: str, request: AddGitHubSourceRequest):
    with _knowledge_source_errors(kb_name, validation_status=400):
        manager, resolved_name, _ = _writable_kb(kb_name)
        info = manager.add_github_source(
            resolved_name, request.repo, request.branch, request.path, request.glob
        )
        return GitHubSourceInfo(**info)


@router.get("/knowledge-bases/{kb_name}/github-sources", response_model=list[GitHubSourceInfo])
def get_github_sources(kb_name: str):
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, _ = _writable_kb(kb_name)
        return [GitHubSourceInfo(**s) for s in manager.get_github_sources(resolved_name)]


@router.delete(
    "/knowledge-bases/{kb_name}/github-source/{source_id}",
    response_model=knowledge_responses.RemoveGithubSourceResponse,
    response_model_exclude_unset=True,
)
def remove_github_source(kb_name: str, source_id: str):
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, _ = _writable_kb(kb_name)
        if not manager.remove_github_source(resolved_name, source_id):
            raise HTTPException(status_code=404, detail=f"Source '{source_id}' not found")
        return {"message": "Removed", "source_id": source_id}


@router.post(
    "/knowledge-bases/{kb_name}/sync-github",
    response_model=knowledge_responses.SyncGithubSourcesResponse,
    response_model_exclude_unset=True,
)
async def sync_github_sources(kb_name: str):
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, kb_base_dir = _writable_kb(kb_name)
        sources = await asyncio.to_thread(manager.get_github_sources, resolved_name)
        if not sources:
            return {"message": "No GitHub sources", "results": []}
        from deeptutor.services.github_source.sync import sync_source

        results = []
        for src in sources:
            if not src.get("enabled", True):
                continue
            r = await sync_source(kb_name=resolved_name, source=src, base_dir=str(kb_base_dir))
            results.append(
                {
                    "source_id": src.get("id"),
                    "repo": src.get("repo"),
                    "ok": r.ok,
                    "skipped": r.skipped,
                    "files_added": r.files_added,
                    "files_updated": r.files_updated,
                    "files_removed": r.files_removed,
                    "error": r.error or None,
                }
            )
        synced = sum(item["ok"] and not item["skipped"] for item in results)
        return {"message": f"Synced {synced} of {len(results)} source(s)", "results": results}


@router.post("/knowledge-bases/{kb_name}/web-source", response_model=WebSourceInfo)
def add_web_source(kb_name: str, request: AddWebSourceRequest):
    with _knowledge_source_errors(kb_name, validation_status=400):
        manager, resolved_name, _ = _writable_kb(kb_name)
        info = manager.add_web_source(
            resolved_name, request.url, request.max_depth, request.max_pages
        )
        scheduler = get_web_source_sync_scheduler()
        scheduler.repo.ensure_source((get_current_user().id, resolved_name, str(info["id"])))
        return WebSourceInfo(**info)


@router.get("/knowledge-bases/{kb_name}/web-sources", response_model=list[WebSourceInfo])
def get_web_sources(kb_name: str):
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, _ = _writable_kb(kb_name)
        return [WebSourceInfo(**s) for s in manager.get_web_sources(resolved_name)]


@router.delete(
    "/knowledge-bases/{kb_name}/web-source/{source_id}",
    response_model=knowledge_responses.RemoveWebSourceResponse,
    response_model_exclude_unset=True,
)
async def remove_web_source(kb_name: str, source_id: str):
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, _ = _writable_kb(kb_name)
        if not manager.remove_web_source(resolved_name, source_id):
            raise HTTPException(status_code=404, detail=f"Source '{source_id}' not found")
        await get_web_source_sync_scheduler().request_cancel(
            get_current_user().id, resolved_name, source_id
        )
        get_web_source_sync_scheduler().repo.delete(
            (get_current_user().id, resolved_name, source_id)
        )
        return {"message": "Removed", "source_id": source_id}


@router.get(
    "/knowledge-bases/{kb_name}/web-source-sync",
    response_model=list[WebSourceSyncJobInfo],
)
def get_web_source_sync_jobs(kb_name: str):
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, _ = _writable_kb(kb_name)
        scheduler = get_web_source_sync_scheduler()
        jobs = scheduler.repo.list_jobs(get_current_user().id, resolved_name)
        return [WebSourceSyncJobInfo(**job.public_dict()) for job in jobs]


@router.get(
    "/knowledge-bases/{kb_name}/web-source/{source_id}/pairings",
    response_model=list[BilingualPairingInfo],
)
def get_web_source_pairings(kb_name: str, source_id: str):
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, _ = _writable_kb(kb_name)
        source = next(
            (
                item
                for item in manager.get_web_sources(resolved_name)
                if item.get("id") == source_id
            ),
            None,
        )
        if source is None:
            raise HTTPException(status_code=404, detail=f"Source '{source_id}' not found")
        scheduler = get_web_source_sync_scheduler()
        repo_pairings = scheduler.repo.list_pairings(
            get_current_user().id, resolved_name, source_id
        )
        if repo_pairings:
            return [BilingualPairingInfo(**p.public_dict()) for p in repo_pairings]
        meta_pairings = source.get("bilingual_pairings") or []
        return [BilingualPairingInfo(**p) for p in meta_pairings]


@router.put(
    "/knowledge-bases/{kb_name}/web-source/{source_id}/schedule",
    response_model=WebSourceInfo,
)
async def update_web_source_schedule(
    kb_name: str,
    source_id: str,
    request: WebSourceScheduleUpdate,
):
    with _knowledge_source_errors(kb_name, validation_status=400):
        manager, resolved_name, _ = _writable_kb(kb_name)
        info = manager.update_web_source_schedule(
            resolved_name,
            source_id,
            auto_sync_enabled=request.auto_sync_enabled,
            sync_interval_hours=request.sync_interval_hours,
        )
        scheduler = get_web_source_sync_scheduler()
        job_key = (get_current_user().id, resolved_name, source_id)
        if request.auto_sync_enabled:
            scheduler.repo.ensure_source(job_key)
        else:
            await scheduler.request_cancel(*job_key)
            scheduler.repo.delete(job_key)
        return WebSourceInfo(**info)


@router.post(
    "/knowledge-bases/{kb_name}/web-source/{source_id}/cancel",
    response_model=knowledge_responses.CancelWebSourceSyncResponse,
    response_model_exclude_unset=True,
)
async def cancel_web_source_sync(kb_name: str, source_id: str):
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, _ = _writable_kb(kb_name)
        if not any(item.get("id") == source_id for item in manager.get_web_sources(resolved_name)):
            raise HTTPException(status_code=404, detail=f"Source '{source_id}' not found")
        cancelled = await get_web_source_sync_scheduler().request_cancel(
            get_current_user().id, resolved_name, source_id
        )
        if not cancelled:
            raise HTTPException(status_code=409, detail="Synchronization job cannot be cancelled")
        return {"message": "Cancellation requested", "source_id": source_id}


@router.post(
    "/knowledge-bases/{kb_name}/web-source/{source_id}/retry",
    response_model=knowledge_responses.RetryWebSourceSyncResponse,
    response_model_exclude_unset=True,
)
async def retry_web_source_sync(kb_name: str, source_id: str):
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, _ = _writable_kb(kb_name)
        source = next(
            (
                item
                for item in manager.get_web_sources(resolved_name)
                if item.get("id") == source_id
            ),
            None,
        )
        if source is None:
            raise HTTPException(status_code=404, detail=f"Source '{source_id}' not found")
        if not source.get("enabled", True) or not source.get("auto_sync_enabled", True):
            raise HTTPException(
                status_code=409,
                detail="Enable the source and automatic synchronization before retrying",
            )
        retried = await get_web_source_sync_scheduler().retry(
            get_current_user().id, resolved_name, source_id
        )
        if not retried:
            raise HTTPException(status_code=404, detail="Synchronization job not found")
        return {"message": "Retry scheduled", "source_id": source_id}


@router.post(
    "/knowledge-bases/{kb_name}/sync-web",
    response_model=knowledge_responses.SyncWebSourcesResponse,
    response_model_exclude_unset=True,
)
async def sync_web_sources(kb_name: str):
    """Run one bounded crawl-and-sync pass for every enabled web source."""
    with _knowledge_source_errors(kb_name):
        manager, resolved_name, kb_base_dir = _writable_kb(kb_name)
        sources = manager.get_web_sources(resolved_name)
        if not sources:
            return {"message": "No web sources", "results": []}
        from deeptutor.services.web_source.sync import sync_source

        enabled = [s for s in sources if s.get("enabled", True)]
        if not enabled:
            return {"message": "No enabled web sources", "results": []}

        results = []
        for source in enabled:
            result = await sync_source(
                kb_name=resolved_name,
                source=source,
                base_dir=str(kb_base_dir),
                max_depth=source.get("max_depth"),
                max_pages=source.get("max_pages"),
            )
            refreshed = manager.get_web_sources(resolved_name)
            page_count = next(
                (
                    item.get("page_count", 0)
                    for item in refreshed
                    if item.get("id") == source.get("id")
                ),
                source.get("page_count", 0),
            )
            results.append(
                {
                    "source_id": source.get("id"),
                    "url": source.get("url"),
                    "ok": result.ok,
                    "page_count": page_count,
                    "pages_added": result.pages_added,
                    "pages_updated": result.pages_updated,
                    "pages_removed": result.pages_removed,
                    "pages_unchanged": result.pages_unchanged,
                    "error": result.error or None,
                }
            )

        return {
            "message": f"Synced {len(results)} source(s)",
            "ok": all(result["ok"] for result in results),
            "results": results,
        }
