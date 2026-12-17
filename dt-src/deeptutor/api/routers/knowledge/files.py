"""Knowledge Base CRUD, raw files, visual assets, source pages & upload routes."""

import asyncio
from contextlib import ExitStack, contextmanager
from datetime import datetime
import json
import logging
import mimetypes
import os
from pathlib import Path
import re
import shutil
import traceback
from typing import Annotated, Any, Literal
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

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import knowledge as knowledge_responses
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
    LIGHTRAG_PROVIDER,
    PAGEINDEX_OSS_PROVIDER,
    normalize_provider_name,
)
from deeptutor.services.rag.linked_kb import (
    LINKABLE_PROVIDERS,
    assert_path_allowed,
    probe_linked_folder,
)
from deeptutor.services.rag.visual_assets import VisualAssetStore
from deeptutor.services.web_source.scheduler import get_web_source_sync_scheduler
from deeptutor.services.workspace.knowledge import qualified_kb_id, workspace_id_for_kb_base_dir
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
    KnowledgeBaseInfo,
    UpdateKbSubjectRequest,
    _DEFAULT_EXTRACT_TEXT_FROM_PATH,
    _assert_kb_writable_or_409,
    _assert_not_connected_kb,
    _assert_provider_ready,
    _build_unique_task_id,
    _current_kb_base_dir,
    _enforce_provider_formats,
    _freeze_append_indexing,
    _freeze_default_indexing_llm,
    _load_kb_entry_or_404,
    _mark_kb_queued_for_processing,
    _overridden_kb_manager,
    _resolve_embedding_form,
    _resolve_registered_kb_name,
    _safe_join_raw,
    _sanitize_rel_subdir,
    _save_uploaded_files_off_loop,
    _validate_registered_provider,
    _validate_upload_batch,
    _writable_kb,
    get_kb_manager,
)
from .tasks import (
    guard_index_job,
    run_initialization_task,
    run_upload_processing_task,
)


router = APIRouter()

def _resource_knowledge_bases() -> list[KnowledgeBaseInfo]:
    result = []
    default_by_dir: dict[str, str | None] = {}
    for access in list_visible_kb_access():
        try:
            resource = resolve_kb(access["id"])
            mgr = manager_for_resource(resource)
            base_key = str(mgr.base_dir)
            if base_key not in default_by_dir:
                default_by_dir[base_key] = mgr.get_default()
            info = mgr.get_info(
                resource.name,
                refresh_config=False,
                default_name=default_by_dir[base_key],
            )
            result.append(
                KnowledgeBaseInfo(
                    **{
                        **info,
                        "id": resource.id,
                        "name": resource.name,
                        "is_default": info.get("is_default", False),
                        "statistics": info.get("statistics", {}),
                        "source": resource.source,
                        "assigned": resource.assigned,
                        "read_only": resource.read_only,
                        "provenance_label": access.get("provenance_label", ""),
                    }
                )
            )
        except (HTTPException, ValueError, OSError):
            result.append(
                KnowledgeBaseInfo(
                    id=access["id"],
                    name=access["name"],
                    is_default=False,
                    statistics={},
                    status="unavailable",
                    available=False,
                    read_only=access.get("read_only", False),
                    provenance_label=access.get("provenance_label", ""),
                )
            )
    return result


@router.get("/knowledge-bases", response_model=list[KnowledgeBaseInfo])
async def list_knowledge_bases():
    """Disk probes must not block the async worker or its other requests (#1711)."""
    return await asyncio.to_thread(_list_knowledge_bases)


def _list_knowledge_bases():
    """List all available knowledge bases with their details."""
    from deeptutor.services.workspace.context import current_workspace_id
    from deeptutor.services.workspace.knowledge import library_request
    from deeptutor.services.workspace.resources import current_resources

    if (
        library_request.get()
        or current_resources().knowledge_bases is not None
        or current_workspace_id()
    ):
        return _resource_knowledge_bases()
    try:
        manager = get_kb_manager()
        kb_names = manager.list_knowledge_bases()
        default_name = manager.get_default(available_names=kb_names)
        access_items = list_visible_kb_access()
        access_by_id = {str(item.get("id") or ""): item for item in access_items}
        own_prefix = "admin:kb:" if get_current_user().is_admin else "user:kb:"

        logger.debug(f"Found {len(kb_names)} knowledge bases: {kb_names}")

        result = []
        errors = []

        for name in kb_names:
            try:
                info = manager.get_info(
                    name,
                    refresh_config=False,
                    default_name=default_name,
                )
                logger.debug(f"Successfully got info for KB '{name}': {info.get('statistics', {})}")
                result.append(
                    KnowledgeBaseInfo(
                        id=f"{own_prefix}{info['name']}",
                        name=info["name"],
                        is_default=info["is_default"],
                        statistics=info.get("statistics", {}),
                        metadata=info.get("metadata"),
                        path=info.get("path"),
                        status=info.get("status"),
                        progress=info.get("progress"),
                        source="admin" if get_current_user().is_admin else "user",
                        assigned=False,
                        read_only=False,
                        provenance_label=str(
                            access_by_id.get(f"{own_prefix}{info['name']}", {}).get(
                                "provenance_label"
                            )
                            or ""
                        ),
                        subject_id=info.get("subject_id"),
                        subject_source=info.get("subject_source"),
                        readiness_state=info.get("readiness_state"),
                        searchable_text_ratio=info.get("searchable_text_ratio"),
                        toc_source=info.get("toc_source"),
                        printed_page_offset=info.get("printed_page_offset"),
                        outline_count=info.get("outline_count"),
                    )
                )
            except Exception as e:
                error_msg = f"Error getting info for KB '{name}': {e}"
                errors.append(error_msg)
                logger.warning(f"{error_msg}\n{traceback.format_exc()}")
                try:
                    kb_dir = manager.base_dir / name
                    if kb_dir.exists():
                        logger.debug(f"KB '{name}' directory exists, creating error fallback info")
                        fallback_progress = {
                            "stage": "error",
                            "message": "Failed to load knowledge base info.",
                            "error": error_msg,
                        }
                        result.append(
                            KnowledgeBaseInfo(
                                id=f"{own_prefix}{name}",
                                name=name,
                                is_default=name == default_name,
                                statistics={
                                    "raw_documents": 0,
                                    "images": 0,
                                    "content_lists": 0,
                                    "rag_initialized": False,
                                },
                                metadata={"name": name, "last_error": error_msg},
                                path=str(kb_dir),
                                status="error",
                                progress=fallback_progress,
                                source="admin" if get_current_user().is_admin else "user",
                            )
                        )
                except Exception as fallback_err:
                    logger.error(f"Fallback also failed for KB '{name}': {fallback_err}")

        if errors and not result:
            error_detail = f"Failed to load knowledge bases. Errors: {'; '.join(errors)}"
            logger.error(error_detail)
            raise HTTPException(status_code=500, detail=error_detail)

        if errors:
            logger.warning(
                f"Some KBs had errors, returning {len(result)} results. Errors: {errors}"
            )

        logger.debug(f"Returning {len(result)} knowledge bases")
        if not get_current_user().is_admin:
            assigned_snapshots: dict[str, str | None] = {}
            own_ids = {item.id for item in result}
            for access in access_items:
                if access.get("source") != "admin" or access.get("id") in own_ids:
                    continue
                if not access.get("available", True):
                    result.append(
                        KnowledgeBaseInfo(
                            id=str(access.get("id") or ""),
                            name=str(access.get("name") or ""),
                            is_default=False,
                            statistics={},
                            metadata={},
                            path=None,
                            status="unavailable",
                            progress=None,
                            source="admin",
                            assigned=True,
                            read_only=True,
                            provenance_label=str(access.get("provenance_label") or ""),
                            available=False,
                        )
                    )
                    continue
                resource = resolve_kb(str(access.get("id") or access.get("name") or ""))
                assigned_manager = manager_for_resource(resource)
                try:
                    manager_key = str(assigned_manager.base_dir.resolve())
                    if manager_key not in assigned_snapshots:
                        assigned_names = assigned_manager.list_knowledge_bases()
                        assigned_snapshots[manager_key] = assigned_manager.get_default(
                            available_names=assigned_names
                        )
                    info = assigned_manager.get_info(
                        resource.name,
                        refresh_config=False,
                        default_name=assigned_snapshots[manager_key],
                    )
                    result.append(
                        KnowledgeBaseInfo(
                            id=resource.id,
                            name=info["name"],
                            is_default=False,
                            statistics=info.get("statistics", {}),
                            metadata=info.get("metadata"),
                            path=None,
                            status=info.get("status"),
                            progress=info.get("progress"),
                            source="admin",
                            assigned=True,
                            read_only=True,
                            provenance_label=str(access.get("provenance_label") or ""),
                        )
                    )
                except Exception as exc:
                    error_msg = f"Error getting assigned KB '{resource.name}': {exc}"
                    result.append(
                        KnowledgeBaseInfo(
                            id=resource.id,
                            name=resource.name,
                            is_default=False,
                            statistics={},
                            metadata={"name": resource.name, "last_error": error_msg},
                            status="error",
                            progress={
                                "stage": "error",
                                "message": "Failed to load assigned knowledge base info.",
                                "error": error_msg,
                            },
                            source="admin",
                            assigned=True,
                            read_only=True,
                            provenance_label=str(access.get("provenance_label") or ""),
                        )
                    )
        return result
    except (HTTPException, AccessError):
        raise
    except Exception as e:
        error_msg = f"Error listing knowledge bases: {e}"
        logger.error(f"{error_msg}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Failed to list knowledge bases: {e!s}")


@router.get(
    "/knowledge-bases/list",
    response_model=list[KnowledgeBaseInfo],
    include_in_schema=False,
)
async def list_knowledge_bases_proxy_alias():
    """Proxy-safe alias for the KB list.

    The collection URL is reserved by the frontend's streaming multipart
    create route, which bypasses Next's request-buffering proxy. Browser list
    requests use this path so GET traffic can use the normal backend rewrite.
    """
    return await list_knowledge_bases()


@router.get("/knowledge-bases/{kb_name}")
def get_knowledge_base_details(kb_name: str):
    """Get detailed info for a specific KB."""
    try:
        resource = resolve_kb(kb_name)
        manager = manager_for_resource(resource)
        info = manager.get_info(resource.name)
        info.update(
            {
                "id": resource.id,
                "source": resource.source,
                "assigned": resource.assigned,
                "read_only": resource.read_only,
                "provenance_label": "Assigned by admin" if resource.assigned else "",
            }
        )
        if resource.assigned:
            info.pop("path", None)
        return info
    except (HTTPException, AccessError):
        raise
    except (HTTPException, AccessError):
        raise
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Knowledge base '{kb_name}' not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.patch(
    "/knowledge-bases/{kb_name}/subject",
    response_model=knowledge_responses.UpdateKbSubjectResponse,
    response_model_exclude_unset=True,
)
def update_kb_subject(kb_name: str, payload: UpdateKbSubjectRequest):
    """Persist the learner's subject classification for a writable knowledge base."""
    from contextlib import nullcontext

    manager, resolved_name, kb_base_dir = _writable_kb(kb_name)
    kb_entry = _load_kb_entry_or_404(manager, resolved_name)
    _assert_not_connected_kb(resolved_name, kb_entry)
    lock = getattr(manager, "_catalog_lock", None) or nullcontext()
    with lock:
        manager.config = manager._load_config()
        entry = manager.config.get("knowledge_bases", {}).get(resolved_name)
        if not isinstance(entry, dict):
            raise HTTPException(status_code=404, detail=f"Knowledge base '{kb_name}' not found")
        entry["subject_id"] = payload.subject_id
        entry["subject_source"] = "user_override"
        entry["updated_at"] = datetime.now().isoformat()
        manager._save_config()
        rag_provider = normalize_provider_name(entry.get("rag_provider"))
    workspace_id = workspace_id_for_kb_base_dir(kb_base_dir)
    kb_id = qualified_kb_id(resolved_name, workspace_id or "")
    return {
        "kb_id": kb_id,
        "kb_name": resolved_name,
        "subject_id": payload.subject_id,
        "subject_source": "user_override",
        "rag_provider": rag_provider,
        "provenance_label": "",
    }


def _resolve_kb_raw_dir(kb_name: str, *, allow_unsupported: bool = False) -> Path | None:
    """Resolve a KB's managed ``raw/`` directory without inventing one.

    Connected KBs are external-resource pointers and intentionally have no
    DeepTutor-managed raw directory.  File listing treats that as an empty
    collection for backwards compatibility; endpoints that require a local
    file receive an explicit conflict response.
    """
    manager = _overridden_kb_manager()
    if manager is not None:
        resolved_name = _resolve_registered_kb_name(manager, kb_name)
    else:
        resource = resolve_kb(kb_name)
        manager = manager_for_resource(resource)
        resolved_name = resource.name

    kb_entry = _load_kb_entry_or_404(manager, resolved_name)
    if not supports_local_raw_files(kb_entry):
        if allow_unsupported:
            return None
        raise HTTPException(
            status_code=409,
            detail=(
                f"Knowledge base '{resolved_name}' is connected to an external resource "
                "and has no local files."
            ),
        )

    kb_path = manager.get_knowledge_base_path(resolved_name)
    return kb_path / "raw"


def _resolve_raw_file_or_404(raw_dir: Path, filename: str) -> Path:
    """Resolve a raw KB file within ``raw_dir`` while preventing traversal outside it."""
    if not raw_dir.exists():
        raise HTTPException(status_code=404, detail="File not found")

    raw_resolved = raw_dir.resolve()
    target = (raw_dir / filename).resolve()
    try:
        target.relative_to(raw_resolved)
    except ValueError:
        raise HTTPException(status_code=403, detail="Access denied")

    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    return target


def _resolve_kb_raw_file_or_404(kb_name: str, filename: str) -> Path:
    """Resolve a raw KB file while preventing traversal outside raw/."""
    raw_dir = _resolve_kb_raw_dir(kb_name)
    assert raw_dir is not None  # allow_unsupported=False guarantees a path
    return _resolve_raw_file_or_404(raw_dir, filename)


@router.get(
    "/knowledge-bases/{kb_name}/files",
    response_model=knowledge_responses.ListKbRawFilesResponse,
    response_model_exclude_unset=True,
)
def list_kb_raw_files(kb_name: str):
    """List raw documents under <kb>/raw/, recursing into folders.

    ``name`` is the POSIX path relative to ``raw/`` so the web client can
    rebuild the folder tree. Folders (including empty ones) are returned as
    ``type: "folder"`` entries so user-created/uploaded structure shows even
    before it holds any files. Folders are purely organizational and have no
    effect on indexing or retrieval.
    """
    from deeptutor.knowledge.doc_roles import (
        resolve_kb_document_roles,
        summarize_kb_pools,
    )

    raw_dir = _resolve_kb_raw_dir(kb_name, allow_unsupported=True)
    if raw_dir is None:
        return {"files": []}
    if not raw_dir.exists() or not raw_dir.is_dir():
        return {"files": []}

    kb_dir = raw_dir.parent
    roles_map, role_sources = resolve_kb_document_roles(
        kb_dir, persist_auto=False, sync_hub=False
    )

    files = []
    for entry in sorted(raw_dir.rglob("*"), key=lambda p: str(p).lower()):
        rel = entry.relative_to(raw_dir).as_posix()
        if entry.is_dir():
            files.append({"name": rel, "type": "folder"})
            continue
        if not entry.is_file():
            continue
        try:
            stat = entry.stat()
        except OSError:
            continue
        media_type, _ = mimetypes.guess_type(entry.name)
        item: dict[str, Any] = {
            "name": rel,
            "type": "file",
            "size": stat.st_size,
            "modified": stat.st_mtime,
            "mime_type": media_type,
        }
        if rel in roles_map:
            item["doc_role"] = roles_map[rel]
            item["doc_role_source"] = role_sources.get(rel, "auto")
        files.append(item)
    return {"files": files, "pool_summary": summarize_kb_pools(roles_map)}


class UpdateKbFileRolePayload(BaseModel):
    filename: str = Field(min_length=1)
    doc_role: Literal["syllabus", "past_exam", "slides", "textbook"]


@router.put(
    "/knowledge-bases/{kb_name}/files/role",
    response_model=knowledge_responses.UpdateKbFileRoleResponse,
    response_model_exclude_unset=True,
    operation_id="update_kb_file_role",
)
def update_kb_file_role(kb_name: str, payload: UpdateKbFileRolePayload):
    """Persist a user-selected document role override and sync DocumentHub IR metadata."""
    from deeptutor.knowledge.doc_roles import set_kb_document_role

    manager, resolved_name, _ = _writable_kb(kb_name)
    _assert_kb_writable_or_409(resolved_name, _load_kb_entry_or_404(manager, resolved_name))
    kb_dir = manager.get_knowledge_base_path(resolved_name)
    raw_dir = kb_dir / "raw"
    target = _resolve_raw_file_or_404(raw_dir, payload.filename)
    rel_path = target.relative_to(raw_dir.resolve()).as_posix()
    updated = set_kb_document_role(kb_dir, rel_path, payload.doc_role, manual=True)
    return {"status": "ok", **updated}


class CreateFolderPayload(BaseModel):
    path: str


class MoveFilePayload(BaseModel):
    source: str
    dest_folder: str = ""


@router.post(
    "/knowledge-bases/{kb_name}/folders",
    response_model=knowledge_responses.CreateKbFolderResponse,
    response_model_exclude_unset=True,
)
def create_kb_folder(kb_name: str, payload: CreateFolderPayload):
    """Create an (organizational) folder under <kb>/raw/. No retrieval effect."""
    manager, kb_name, _ = _writable_kb(kb_name)
    _assert_kb_writable_or_409(kb_name, _load_kb_entry_or_404(manager, kb_name))
    raw_dir = manager.get_knowledge_base_path(kb_name) / "raw"
    subdir = _sanitize_rel_subdir(payload.path)
    if not subdir:
        raise HTTPException(status_code=400, detail="Folder name is required")
    target = _safe_join_raw(raw_dir, subdir)
    target.mkdir(parents=True, exist_ok=True)
    return {"status": "ok", "path": subdir}


@router.post(
    "/knowledge-bases/{kb_name}/files/move",
    response_model=knowledge_responses.MoveKbFileResponse,
    response_model_exclude_unset=True,
)
def move_kb_file(kb_name: str, payload: MoveFilePayload):
    """Move a file/folder between organizational folders (display only).

    Moving never re-indexes: folders don't affect retrieval, so this is a pure
    filesystem relocation under ``raw/``.
    """
    manager, kb_name, _ = _writable_kb(kb_name)
    _assert_kb_writable_or_409(kb_name, _load_kb_entry_or_404(manager, kb_name))
    raw_dir = manager.get_knowledge_base_path(kb_name) / "raw"

    source_rel = _sanitize_rel_subdir(payload.source)
    if not source_rel:
        raise HTTPException(status_code=400, detail="Source path is required")
    src = _safe_join_raw(raw_dir, source_rel)
    if not src.exists():
        raise HTTPException(status_code=404, detail="Source not found")

    dest_folder = _sanitize_rel_subdir(payload.dest_folder)
    dest_dir = _safe_join_raw(raw_dir, dest_folder) if dest_folder else raw_dir.resolve()
    dest = dest_dir / src.name

    if dest.resolve() == src.resolve():
        return {"status": "ok", "path": source_rel}
    if src.is_dir() and dest_dir.resolve().is_relative_to(src.resolve()):
        raise HTTPException(status_code=400, detail="Cannot move a folder into itself")
    if dest.exists():
        raise HTTPException(
            status_code=409,
            detail=f"'{src.name}' already exists in the target folder",
        )

    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    new_rel = dest.relative_to(raw_dir.resolve()).as_posix()
    VisualAssetStore(manager.get_knowledge_base_path(kb_name)).move_source(
        source_rel, new_rel
    )
    from deeptutor.knowledge.doc_roles import relocate_kb_document_role

    relocate_kb_document_role(manager.get_knowledge_base_path(kb_name), source_rel, new_rel)
    return {"status": "ok", "path": new_rel}


@router.get("/knowledge-bases/{kb_name}/file-preview-text/{filename:path}")
async def serve_kb_raw_file_text_preview(kb_name: str, filename: str):
    """Serve extracted plain text for a raw KB document preview."""
    target = _resolve_kb_raw_file_or_404(kb_name, filename)
    try:
        extraction_kwargs = {
            "max_bytes": DocumentValidator.MAX_FILE_SIZE,
            "max_chars": MAX_EXTRACTED_CHARS_PER_DOC,
        }
        if extract_text_from_path is _DEFAULT_EXTRACT_TEXT_FROM_PATH:
            text = await extract_text_from_path_isolated(target, **extraction_kwargs)
        else:
            # Preserve the router's long-standing monkeypatch/integration seam.
            text = await asyncio.to_thread(extract_text_from_path, target, **extraction_kwargs)
    except DocumentExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=404, detail="File not found") from exc

    return PlainTextResponse(text, media_type="text/plain; charset=utf-8")


@router.get("/knowledge-bases/{kb_name}/files/{filename:path}")
def serve_kb_raw_file(kb_name: str, filename: str):
    """Serve a single raw document for inline preview / download.

    Resolution is sandboxed to the KB's raw/ directory; any path that
    escapes via traversal yields 403. Active web formats are forced to
    attachment and all responses carry CSP sandbox + nosniff headers.
    """
    target = _resolve_kb_raw_file_or_404(kb_name, filename)
    media_type, _ = mimetypes.guess_type(target.name)
    resolved_mime = (media_type or "application/octet-stream").lower()
    active_mimes = {
        "text/html",
        "application/xhtml+xml",
        "image/svg+xml",
        "text/xml",
        "application/xml",
        "application/javascript",
        "text/javascript",
    }
    disposition = "attachment" if resolved_mime in active_mimes else "inline"
    return FileResponse(
        target,
        media_type=resolved_mime,
        filename=target.name,
        content_disposition_type=disposition,
        headers={
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/knowledge-bases/{kb_name}/visual-assets/{asset_id}",
    response_class=WireResponse,
    responses=media_response("image/*"),
)
async def serve_kb_visual_asset(kb_name: str, asset_id: str):
    """Serve a verified source image from an access checked local KB."""
    from deeptutor.services.rag.source_visuals import source_state

    def _load_asset():
        raw_dir = _resolve_kb_raw_dir(kb_name)
        assert raw_dir is not None
        loaded = VisualAssetStore(raw_dir.parent).read(asset_id)
        if loaded is None:
            raise HTTPException(status_code=404, detail="Visual asset not found")
        record, data = loaded
        if source_state(raw_dir.parent, record) in {"changed", "missing"}:
            raise HTTPException(
                status_code=409,
                detail="The referenced source changed or is missing. Select its current version explicitly.",
            )
        return record, data

    record, data = await asyncio.to_thread(_load_asset)
    return Response(
        content=data,
        media_type=record["mime_type"],
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get(
    "/knowledge-bases/{kb_name}/visual-coverage",
    response_model=knowledge_responses.KbVisualCoverageResponse,
    response_model_exclude_unset=True,
)
async def kb_visual_coverage(
    kb_name: str,
    source_path: str = "",
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    from deeptutor.services.rag.visual_coverage import coverage_overview

    raw_dir = _resolve_kb_raw_dir(kb_name)
    assert raw_dir is not None
    try:
        return await asyncio.to_thread(
            coverage_overview, raw_dir.parent, source_path=source_path, offset=offset, limit=limit
        )
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=409,
            detail="Visual coverage is unreadable; original evidence files have been preserved.",
        ) from exc


@router.get(
    "/knowledge-bases/{kb_name}/source-page",
    response_class=WireResponse,
    responses=media_response("image/*"),
)
async def kb_source_page(
    kb_name: str,
    source_path: str,
    page: int = Query(..., ge=1),
    source_hash: str = "",
    region: str = "",
):
    from deeptutor.services.rag.source_visuals import page_image

    raw_dir = _resolve_kb_raw_dir(kb_name)
    assert raw_dir is not None
    resolved_source_path = source_path
    if re.fullmatch(r"[0-9a-fA-F]{16}", source_path.strip()):
        target_id = source_path.strip().lower()
        try:
            from hashlib import file_digest

            for cand in raw_dir.rglob("*"):
                if not cand.is_file():
                    continue
                with cand.open("rb") as fh:
                    if file_digest(fh, "sha256").hexdigest()[:16] == target_id:
                        resolved_source_path = cand.relative_to(raw_dir).as_posix()
                        break
        except OSError:
            pass
    try:
        crop = [float(value) for value in region.split(",")] if region else None
        record, image = await asyncio.to_thread(
            page_image,
            raw_dir.parent,
            resolved_source_path,
            page,
            expected_hash=source_hash,
            region=crop,
            allow_hash_cache=True,
        )
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=image,
        media_type=record["mime_type"],
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Source-Document-ID": record["source_document_id"],
            "X-Page-Count": str(record.get("page_count") or ""),
            "Access-Control-Expose-Headers": "X-Page-Count, X-Source-Document-ID",
        },
    )


def _reset_empty_kb_artifacts(manager, resolved_name: str, kb_dir: Path) -> None:
    """Clear stale index receipts & TOC fields when the last raw file is removed."""
    (kb_dir / "doc-ir-index.json").unlink(missing_ok=True)
    stale_keys = (
        "searchable_text_ratio",
        "scan_ocr_required",
        "readiness_state",
        "outline_count",
        "toc_source",
        "printed_page_offset",
    )
    meta_path = kb_dir / "metadata.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(meta, dict):
                for key in stale_keys:
                    meta.pop(key, None)
                meta["needs_reindex"] = False
                meta["last_indexed_count"] = 0
                atomic_write_json(meta_path, meta)
        except Exception:
            pass
    try:
        config = manager._load_config()
        entry = (config.get("knowledge_bases") or {}).get(resolved_name)
        if isinstance(entry, dict):
            for key in stale_keys:
                entry.pop(key, None)
            entry["status"] = "ready"
            entry["needs_reindex"] = False
            entry["last_indexed_count"] = 0
            entry["emptied_by_file_delete"] = True
            versions = entry.get("index_versions")
            if isinstance(versions, list):
                entry["index_versions"] = [
                    v
                    for v in versions
                    if not (isinstance(v, dict) and v.get("layout") == "document_ir")
                ]
            manager.config = config
            manager._save_config()
    except Exception:
        pass


def _is_replaceable_empty_kb(manager, name: str) -> bool:
    """Return True when ``name`` is an empty non-connected shell safe to replace on re-import."""
    try:
        config = manager._load_config()
        entry = (config.get("knowledge_bases") or {}).get(name)
        if not isinstance(entry, dict):
            return False
        if is_connected_kb(entry):
            return False
        if str(entry.get("status") or "").lower() in {"initializing", "processing", "indexing"}:
            return False
        if entry.get("linked_folders") or entry.get("web_sources") or entry.get("github_sources"):
            return False
        kb_dir = manager.get_knowledge_base_path(name)
        raw_dir = kb_dir / "raw"
        if raw_dir.is_dir() and any(p.is_file() for p in raw_dir.rglob("*")):
            return False
        return True
    except Exception:
        return False


@router.delete(
    "/knowledge-bases/{kb_name}/files/{filename:path}",
    response_model=knowledge_responses.DeleteKbFileResponse,
    response_model_exclude_unset=True,
)
async def delete_kb_file(kb_name: str, filename: str):
    """Remove a single raw document from a knowledge base.

    Unlike deleting the whole KB, this works while the KB is in an *error*
    state — that is the point: a file that failed to parse (e.g. one that
    exceeds the cloud parser's page limit) can be dropped without deleting and
    rebuilding everything. Connected (read-only) and legacy KBs are still
    rejected. Vectors are not pruned here; ``was_indexed`` tells the caller
    whether a re-index is needed to purge the file from retrieval.
    """
    from deeptutor.services.rag.native_lifecycle import detach_native_documents

    def _delete_sync():
        manager, resolved_name, _ = _writable_kb(kb_name)
        kb_entry = _load_kb_entry_or_404(manager, resolved_name)
        _assert_kb_writable_or_409(resolved_name, kb_entry)

        kb_dir = manager.get_knowledge_base_path(resolved_name)
        raw_dir = kb_dir / "raw"
        target = _resolve_raw_file_or_404(raw_dir, filename)

        detach_native_documents(kb_dir, target)
        rel_target = target.relative_to(raw_dir.resolve()).as_posix()
        VisualAssetStore(kb_dir).remove_source(rel_target)
        from deeptutor.knowledge.doc_roles import remove_kb_document_role

        remove_kb_document_role(Path(kb_dir), rel_target)
        removal = remove_raw_document(Path(kb_dir), target)
        if not raw_dir.is_dir() or not any(p.is_file() for p in raw_dir.rglob("*")):
            _reset_empty_kb_artifacts(manager, resolved_name, kb_dir)
        return {
            "status": "ok",
            "path": removal.rel_path,
            "was_indexed": removal.was_indexed,
        }

    return await asyncio.to_thread(_delete_sync)


def _delete_kb(kb_name: str) -> dict[str, str]:
    """Return a retryable conflict until the entire directory is gone."""
    from deeptutor.knowledge.lifecycle import CleanupIncomplete, IndexingBusyError

    try:
        manager, resolved_name, _ = _writable_kb(kb_name)
        success = manager.delete_knowledge_base(resolved_name, confirm=True)
    except IndexingBusyError as exc:
        raise HTTPException(status_code=409, detail={"code": "kb_busy", "message": str(exc)}) from exc
    except CleanupIncomplete as exc:
        raise HTTPException(status_code=503, detail={"code": "kb_cleanup_incomplete", "message": str(exc)}) from exc
    except (HTTPException, AccessError):
        # Re-raised before the catch-all below, which used to turn a 404 from
        # ``_writable_kb`` into a 500 whose detail read "404: ... not found".
        raise
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Knowledge base '{kb_name}' not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    if not success:
        raise HTTPException(status_code=400, detail="Failed to delete knowledge base")
    logger.info(f"KB '{kb_name}' deleted")
    return {"message": f"Knowledge base '{kb_name}' deleted successfully"}


class DeleteKnowledgeBaseRequest(BaseModel):
    name: str


@router.post(
    "/knowledge-bases/delete",
    response_model=knowledge_responses.DeleteKnowledgeBaseByNameResponse,
    response_model_exclude_unset=True,
)
def delete_knowledge_base_by_name(payload: DeleteKnowledgeBaseRequest):
    """Delete a knowledge base named in the body rather than in the path.

    The path route below cannot reach every registered name. A name is a
    ``kb_config.json`` key, and until the ``register_*`` methods validated it
    the connect-* endpoints wrote whatever the user typed — including a ``/``.
    uvicorn percent-decodes the path before routing, so ``%2F`` becomes a real
    separator and ``{kb_name}`` (compiled to ``[^/]+``) cannot span it: every
    per-KB route 404s and the KB is visible in the list but unreachable.

    A body is never split into path segments, so this reaches those entries.
    Widening the path route to ``{kb_name:path}`` would not do — it is
    declared ahead of the DELETE routes for linked folders, GitHub sources and
    web sources, and a greedy converter would silently swallow all three.
    """
    return _delete_kb(payload.name)


@router.delete(
    "/knowledge-bases/{kb_name}",
    response_model=knowledge_responses.DeleteKnowledgeBaseResponse,
    response_model_exclude_unset=True,
)
def delete_knowledge_base(kb_name: str):
    """Delete a knowledge base."""
    return _delete_kb(kb_name)


@router.get(
    "/knowledge-bases/tasks/{task_id}/stream",
    response_class=WireResponse,
    responses=media_response("text/event-stream"),
)
async def stream_task_logs(task_id: str):
    """Stream task-specific logs for knowledge-base operations."""
    manager = get_task_stream_manager()
    try:
        manager.assert_task_access(task_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="Access denied for this task stream") from exc
    return StreamingResponse(
        manager.stream(task_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/knowledge-bases/{kb_name}/upload",
    response_model=knowledge_responses.UploadFilesResponse,
    response_model_exclude_unset=True,
)
async def upload_files(
    kb_name: str,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    rag_provider: str = Form(None),
    rel_paths: list[str] = Form(None),
    dest_subdir: str = Form(None),
    image_analysis: bool | None = Form(
        None,
        description="Require image analysis with the pinned VLM; false skips images, omitted follows the pinned policy.",
    ),
    replace_existing: bool = Form(
        False,
        description="Allow course .zip re-imports to safely overwrite existing files at the same path.",
    ),
):
    """Upload files to a knowledge base and process them in background.

    ``dest_subdir`` places the whole batch under that folder inside the KB.
    A browser folder pick reports each file's path relative to the chosen
    directory, so the directory's own ancestors never reach the server; this
    is how a caller adding one subtree at a time re-attaches it where it
    belongs instead of piling every batch at the root (#866).
    """
    from deeptutor.knowledge import lifecycle

    writers = ExitStack()
    try:
        manager, kb_name, kb_base_dir = _writable_kb(kb_name)
        requested_provider = None
        if rag_provider is not None and str(rag_provider).strip():
            requested_provider = _validate_registered_provider(rag_provider)

        kb_entry = _load_kb_entry_or_404(manager, kb_name)
        _assert_kb_writable_or_409(kb_name, kb_entry)
        kb_path = manager.get_knowledge_base_path(kb_name)
        raw_dir = kb_path / "raw"
        epoch = lifecycle.generation(kb_path)
        kb_provider = _validate_registered_provider(
            kb_entry.get("rag_provider") or DEFAULT_PROVIDER
        )
        if requested_provider and requested_provider != kb_provider:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Requested provider '{requested_provider}' does not match KB provider '{kb_provider}'. "
                    "A knowledge base is locked to the engine it was created with."
                ),
            )
        from contextlib import nullcontext

        from deeptutor.services.embedding.config import embedding_config_scope
        from deeptutor.services.rag.embedding_binding import binding_status

        binding_state, bound_config = binding_status(kb_entry)
        if binding_state in {"missing", "changed", "unconfigured"}:
            raise HTTPException(
                status_code=409,
                detail="The bound embedding model is unavailable or changed. Check the model settings or select a model to re-index this knowledge base.",
            )
        with embedding_config_scope(bound_config) if bound_config else nullcontext():
            _assert_provider_ready(kb_provider)
            accepted_snapshot = _freeze_append_indexing(
                kb_name, kb_base_dir, kb_provider, image_analysis
            )
        _enforce_provider_formats(kb_provider, files)
        allowed_extensions = FileTypeRouter.accepted_upload_extensions()
        # ``.zip`` is accepted as an upload container; its members are
        # validated against ``allowed_extensions`` during extraction and the
        # archive itself is never indexed (``safe_extract_zip`` skips ``.zip``).
        upload_extensions = (
            allowed_extensions | {".zip"} | FileTypeRouter.MARGINNOTE_ARCHIVES
            if allowed_extensions
            else set()
        )
        _validate_upload_batch(files, allowed_extensions=upload_extensions, rel_paths=rel_paths)
        writers.enter_context(lifecycle.writer(kb_path, epoch))
        raw_dir.mkdir(exist_ok=True)
        allow_replace = replace_existing if isinstance(replace_existing, bool) else False
        uploaded_files, uploaded_file_paths = await _save_uploaded_files_off_loop(
            files,
            raw_dir,
            allowed_extensions=upload_extensions,
            rel_paths=rel_paths,
            dest_subdir=_sanitize_rel_subdir(dest_subdir),
            replace_existing=allow_replace,
        )
        lifecycle.assert_current(kb_path, epoch)
        task_id = _build_unique_task_id("kb_upload", kb_name)
        get_task_stream_manager().ensure_task(task_id)

        logger.info(f"Uploading {len(uploaded_files)} files to KB '{kb_name}'")

        _mark_kb_queued_for_processing(
            manager,
            kb_name,
            task_id,
            f"Processing {len(uploaded_files)} uploaded file(s)...",
        )

        background_tasks.add_task(
            guard_index_job(run_upload_processing_task, kb_path, task_id, epoch=epoch),
            accepted_indexing_snapshot=accepted_snapshot,
            kb_name=kb_name,
            base_dir=str(kb_base_dir),
            uploaded_file_paths=uploaded_file_paths,
            task_id=task_id,
            rag_provider=kb_provider,
            owner=get_current_user(),
            storage_workspace_id=workspace_id_for_kb_base_dir(kb_base_dir),
        )

        return {
            "message": f"Uploaded {len(uploaded_files)} files. Processing in background.",
            "files": uploaded_files,
            "task_id": task_id,
        }
    except (lifecycle.IndexingBusyError, lifecycle.IndexingCancelled) as exc:
        raise HTTPException(status_code=409, detail={"code": "kb_busy", "message": str(exc)}) from exc
    except lifecycle.CleanupIncomplete as exc:
        raise HTTPException(status_code=503, detail={"code": "kb_cleanup_incomplete", "message": str(exc)}) from exc
    except (HTTPException, AccessError):
        raise
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Knowledge base '{kb_name}' not found")
    except Exception as e:
        # Unexpected failure (Server error)
        formatted_error = format_exception_message(e)
        raise HTTPException(status_code=500, detail=formatted_error) from e
    finally:
        writers.close()


@router.post(
    "/knowledge-bases",
    response_model=knowledge_responses.CreateKnowledgeBaseResponse,
    response_model_exclude_unset=True,
)
async def create_knowledge_base(
    background_tasks: BackgroundTasks,
    name: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    rag_provider: str = Form(DEFAULT_PROVIDER),
    pageindex_mode: str = Form(""),
    search_mode: str = Form(""),
    rel_paths: list[str] = Form(None),
    indexing_llm: str = Form(""),
    embedding_model: str = Form(""),
    storage_workspace_id: str | None = Form(None),
):
    from contextlib import nullcontext

    from deeptutor.services.workspace.context import workspace_context
    from deeptutor.services.workspace.knowledge import (
        canonical_kb_id,
        library_request,
        qualified_kb_id,
    )
    from deeptutor.services.workspace.models import WorkspaceError

    # Direct SDK/test callers receive FastAPI's Form marker when this optional
    # field is omitted; omitting or passing "" defaults to global account:kb:<name>.
    if not isinstance(storage_workspace_id, str):
        storage_workspace_id = ""
    target_workspace_id = storage_workspace_id.strip()
    try:
        valid_name = validate_knowledge_base_name(name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        with workspace_context(target_workspace_id) as selected_scope:
            token = library_request.set(False)
            try:
                if selected_scope.archived:
                    raise WorkspaceError(
                        "Restore the storage workspace before creating a knowledge base."
                    )
                from deeptutor.services.workspace.context import current_workspace_id

                resource_id = qualified_kb_id(valid_name, current_workspace_id())
                if canonical_kb_id(resource_id) != resource_id:
                    raise WorkspaceError("This knowledge base ID is reserved by an earlier move.")
                ownership = nullcontext()
                with ownership:
                    result = await _create_knowledge_base_owned(
                        background_tasks,
                        name,
                        files,
                        rag_provider,
                        pageindex_mode,
                        search_mode,
                        rel_paths,
                        indexing_llm,
                        embedding_model,
                    )
                result["id"] = resource_id
                return result
            finally:
                library_request.reset(token)
    except WorkspaceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def _create_knowledge_base_owned(
    background_tasks: BackgroundTasks,
    name: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    rag_provider: str = Form(DEFAULT_PROVIDER),
    pageindex_mode: str = Form(""),
    search_mode: str = Form(""),
    rel_paths: list[str] = Form(None),
    indexing_llm: str = Form(""),
    embedding_model: str = Form(""),
) -> dict[str, Any]:
    """Create a new knowledge base and initialize it with files."""
    from deeptutor.knowledge import lifecycle

    writers = ExitStack()
    try:
        try:
            name = validate_knowledge_base_name(name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        manager = get_kb_manager()
        kb_base_dir = _current_kb_base_dir()
        if name in manager.list_knowledge_bases():
            if files and _is_replaceable_empty_kb(manager, name):
                logger.info(f"Replacing empty KB shell '{name}' during re-import")
                manager.delete_knowledge_base(name, confirm=True)
            else:
                raise HTTPException(status_code=400, detail=f"Knowledge base '{name}' already exists")

        rag_provider = _validate_registered_provider(rag_provider)
        embedding_selection, embedding_config = _resolve_embedding_form(
            embedding_model, rag_provider
        )
        indexing_snapshot = None
        if indexing_llm:
            raise HTTPException(
                status_code=400,
                detail="Configure LightRAG models in Settings; per-knowledge-base overrides are no longer supported.",
            )
        if rag_provider == LIGHTRAG_PROVIDER:
            from deeptutor.services.embedding.config import embedding_config_scope

            with embedding_config_scope(embedding_config):
                indexing_snapshot = _freeze_default_indexing_llm()
        pageindex_mode = str(pageindex_mode or "").strip().lower()
        if rag_provider == PAGEINDEX_OSS_PROVIDER and pageindex_mode not in {
            "",
            "flash",
            "standard",
        }:
            raise HTTPException(
                status_code=400,
                detail="PageIndex OSS mode must be 'flash', 'standard', or omitted.",
            )
        from contextlib import nullcontext

        from deeptutor.services.embedding.config import embedding_config_scope

        with embedding_config_scope(embedding_config) if embedding_config else nullcontext():
            _assert_provider_ready(rag_provider)
        search_mode = str(search_mode or "").strip().lower()
        if search_mode:
            from deeptutor.services.rag.service import RAGService

            provider_entry = next(
                (item for item in RAGService.list_providers() if item["id"] == rag_provider),
                None,
            )
            supported_modes = (provider_entry or {}).get("modes") or []
            if search_mode not in supported_modes:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Invalid search mode '{search_mode}' for {rag_provider}. "
                        f"Choose one of: {', '.join(supported_modes)}."
                    ),
                )
        _enforce_provider_formats(rag_provider, files)
        allowed_extensions = FileTypeRouter.accepted_upload_extensions()
        if allowed_extensions:
            allowed_extensions = allowed_extensions | {".zip"} | FileTypeRouter.MARGINNOTE_ARCHIVES
        _validate_upload_batch(files, allowed_extensions=allowed_extensions, rel_paths=rel_paths)

        kb_path = Path(kb_base_dir) / name
        epoch = lifecycle.generation(kb_path)
        writers.enter_context(lifecycle.writer(kb_path, epoch, allow_initial=True))
        logger.info(f"Creating KB: {name} (provider={rag_provider})")
        task_id = _build_unique_task_id("kb_init", name)
        get_task_stream_manager().ensure_task(task_id)

        # Register KB to kb_config.json immediately with "initializing" status
        # This ensures the KB appears in the list right away
        manager.update_kb_status(
            name=name,
            status="initializing",
            progress={
                "stage": "initializing",
                "message": "Initializing knowledge base...",
                "percent": 0,
                "current": 0,
                "total": len(files),
                "task_id": task_id,
            },
        )
        # Also store rag_provider in config (reload and update)
        manager.config = manager._load_config()
        if name in manager.config.get("knowledge_bases", {}):
            manager.config["knowledge_bases"][name]["rag_provider"] = rag_provider
            manager.config["knowledge_bases"][name]["needs_reindex"] = False
            if embedding_selection:
                from deeptutor.services.rag.embedding_binding import binding_fields

                manager.config["knowledge_bases"][name].update(
                    binding_fields(embedding_selection, embedding_config)
                )
            if rag_provider == PAGEINDEX_OSS_PROVIDER and pageindex_mode:
                manager.config["knowledge_bases"][name]["pageindex_mode"] = pageindex_mode
            if search_mode:
                manager.config["knowledge_bases"][name]["search_mode"] = search_mode
            if indexing_snapshot is not None and files:
                pending_policy = indexing_snapshot.persisted_policy()
                pending_policy["policy"] = "pending_pinned"
                manager.config["knowledge_bases"][name]["pending_indexing_policy"] = pending_policy
            manager._save_config()

        progress_tracker = ProgressTracker(name, kb_base_dir)

        initializer = KnowledgeBaseInitializer(
            kb_name=name,
            base_dir=str(kb_base_dir),
            progress_tracker=progress_tracker,
            rag_provider=rag_provider,
            indexing_snapshot=indexing_snapshot,
            owner=get_current_user(),
        )

        initializer.create_directory_structure()
        progress_tracker.task_id = task_id

        manager = get_kb_manager()
        if name not in manager.list_knowledge_bases():
            logger.warning(f"KB {name} not found in config, registering manually")
            initializer._register_to_config()

        # Fast path: no files uploaded — create an empty KB ready for web
        # sources, GitHub sources, or later document uploads.
        if not files:
            progress_tracker.update(
                ProgressStage.COMPLETED,
                "Knowledge base created (no documents yet).",
                current=0,
                total=0,
            )
            manager.update_kb_status(
                name=name,
                status="ready",
                progress={
                    "stage": "completed",
                    "message": "Knowledge base created (no documents yet).",
                    "percent": 100,
                    "current": 0,
                    "total": 0,
                    "timestamp": datetime.now().isoformat(),
                    "index_changed": True,
                    "index_action": "create",
                },
            )
            logger.info(f"KB '{name}' created (no documents yet)")
            return {
                "message": f"Knowledge base '{name}' created (no documents yet).",
                "name": name,
                "files": [],
                "task_id": None,
            }

        uploaded_files, _ = await _save_uploaded_files_off_loop(
            files, initializer.raw_dir, allowed_extensions=allowed_extensions, rel_paths=rel_paths
        )

        lifecycle.assert_current(kb_path, epoch)
        progress_tracker.update(
            ProgressStage.PROCESSING_DOCUMENTS,
            message_key="Saved {{count}} files, preparing to process...",
            message_params={"count": len(uploaded_files)},
            current=0,
            total=len(uploaded_files),
        )

        from deeptutor.services.workspace.context import current_workspace_id

        background_tasks.add_task(
            guard_index_job(run_initialization_task, kb_path, task_id, epoch=epoch),
            initializer,
            task_id,
            storage_workspace_id=current_workspace_id(),
        )

        logger.info(f"KB '{name}' created, processing {len(uploaded_files)} files in background")

        return {
            "message": f"Knowledge base '{name}' created. Processing {len(uploaded_files)} files in background.",
            "name": name,
            "files": uploaded_files,
            "task_id": task_id,
        }

    except (lifecycle.IndexingBusyError, lifecycle.IndexingCancelled) as exc:
        raise HTTPException(status_code=409, detail={"code": "kb_busy", "message": str(exc)}) from exc
    except lifecycle.CleanupIncomplete as exc:
        raise HTTPException(status_code=503, detail={"code": "kb_cleanup_incomplete", "message": str(exc)}) from exc
    except (HTTPException, AccessError):
        raise
    except Exception as e:
        logger.error(f"Failed to create KB: {e}")
        logger.debug(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        writers.close()
