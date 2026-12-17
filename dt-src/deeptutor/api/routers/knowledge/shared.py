"""Knowledge Base router shared schemas, manager/path helpers & upload guards."""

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

# Initialize logger with config (tolerate clean checkouts where data/ is not yet bootstrapped)
try:
    config = load_config_with_main("main.yaml", PROJECT_ROOT)
except FileNotFoundError:
    config = {}
log_dir = config.get("paths", {}).get("user_log_dir") or config.get("logging", {}).get("log_dir")
logger = logging.getLogger(__name__)


_DEFAULT_EXTRACT_TEXT_FROM_PATH = extract_text_from_path

# Constants for byte conversions
BYTES_PER_GB = 1024**3
BYTES_PER_MB = 1024**2


def format_bytes_human_readable(size_bytes: int) -> str:
    """Format bytes into human-readable string (GB, MB, or bytes)."""
    if size_bytes >= BYTES_PER_GB:
        return f"{size_bytes / BYTES_PER_GB:.1f} GB"
    elif size_bytes >= BYTES_PER_MB:
        return f"{size_bytes / BYTES_PER_MB:.1f} MB"
    else:
        return f"{size_bytes} bytes"


_kb_base_dir = PROJECT_ROOT / "data" / "knowledge_bases"
DEFAULT_KB_ALIASES = {"", "default", "current", "selected", "默认", "默认知识库", "当前知识库"}

# Lazy initialization
kb_manager = None


def get_kb_manager():
    """Get KnowledgeBaseManager instance (lazy init)"""
    if kb_manager is not None:
        return kb_manager
    return current_kb_manager()


def _overridden_kb_manager() -> KnowledgeBaseManager | None:
    """Return the legacy/test manager when the route-level getter is patched.

    Production multi-user access control goes through ``assert_writable`` and
    ``resolve_kb``. Older tests and single-module integrations patch
    ``get_kb_manager`` directly, so we keep that seam without weakening the
    normal write guard.
    """
    manager = get_kb_manager()
    if kb_manager is not None or manager is not current_kb_manager():
        return manager
    return None


def _current_kb_base_dir() -> Path:
    manager = _overridden_kb_manager()
    if manager is not None:
        return Path(manager.base_dir)
    return current_kb_base_dir()


def _writable_kb(kb_name: str) -> tuple[KnowledgeBaseManager, str, Path]:
    manager = _overridden_kb_manager()
    if manager is not None:
        resolved_name = _resolve_registered_kb_name(manager, kb_name)
        return manager, resolved_name, Path(manager.base_dir)
    resource = assert_writable(kb_name)
    return manager_for_resource(resource), resource.name, resource.base_dir


SUBJECT_IDS = frozenset(
    {
        "j_math",
        "h_math",
        "u_calc",
        "u_linalg",
        "u_prob",
        "j_phys",
        "h_phys",
        "physics_general",
        "j_chem",
        "h_chem",
        "chemistry_general",
        "h_bio",
        "biology_general",
        "math_general",
        "general",
    }
)

MaterialSubjectId = Literal[
    "j_math",
    "h_math",
    "u_calc",
    "u_linalg",
    "u_prob",
    "j_phys",
    "h_phys",
    "physics_general",
    "j_chem",
    "h_chem",
    "chemistry_general",
    "h_bio",
    "biology_general",
    "math_general",
    "general",
]

DocReadinessState = Literal[
    "full_text_ready",
    "smart_toc_ready",
    "scan_unindexed",
    "indexing",
    "error",
]


class UpdateKbSubjectRequest(BaseModel):
    subject_id: MaterialSubjectId


class KnowledgeBaseInfo(BaseModel):
    id: str | None = None
    name: str
    is_default: bool
    statistics: dict
    metadata: dict | None = None
    path: str | None = None
    status: str | None = None
    progress: dict | None = None
    source: str | None = None
    assigned: bool = False
    read_only: bool = False
    provenance_label: str | None = None
    available: bool = True
    subject_id: str | None = None
    subject_source: str | None = None
    readiness_state: DocReadinessState | None = None
    searchable_text_ratio: float | None = None
    toc_source: str | None = None
    printed_page_offset: int | None = None
    outline_count: int | None = None


class LinkFolderRequest(BaseModel):
    """Request model for linking a local folder to a KB."""

    folder_path: str


class LinkedFolderInfo(BaseModel):
    """Response model for linked folder information."""

    id: str
    path: str
    added_at: str
    file_count: int
    last_sync: str | None = None


class SyncFolderResponse(BaseModel):
    """Response model for a linked-folder sync request."""

    message: str
    folder_path: str | None = None
    files: list[str]
    new_files: int
    modified_files: int
    file_count: int
    task_id: str | None


class SupportedFileTypesInfo(BaseModel):
    """Upload constraints exposed to the web client."""

    extensions: list[str]
    accept: str
    max_file_size_bytes: int
    allow_any_extension: bool = False


from deeptutor.services.config.lightrag_roles import (
    LightRagIndexingSelection,
    LightRagRoleModels,
)


class IndexingLLMSelectionRequest(BaseModel):
    """Secret-free catalog identity for an empty LightRAG knowledge base."""

    profile_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    reasoning_effort: str | None = None


IMAGE_ACCEPT_MIME_TYPES = {
    ".bmp": "image/bmp",
    ".gif": "image/gif",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".webp": "image/webp",
}


_TERMINAL_TASK_STATUSES = frozenset({"completed", "error", "cancelled"})


def generate_fresh_task_id(
    task_type: str,
    task_key: str,
    *,
    task_manager: TaskIDManager | None = None,
) -> str:
    """Issue a task ID for ``task_key``, minting a fresh ID if the prior task ended.

    Active (non-terminal) tasks keep idempotent reuse for the same ``task_key``,
    while terminal tasks (``completed`` / ``error`` / ``cancelled``) release the
    key and detach ``task_key`` from their archived metadata so later cleanup
    never evicts the new running task and runs never collide (#3393).
    """
    manager = task_manager or TaskIDManager.get_instance()
    manager.cleanup_old_tasks()
    with manager._lock:
        existing_id = manager._task_ids.get(task_key)
        if existing_id is not None:
            metadata = manager._task_metadata.get(existing_id)
            status = str((metadata or {}).get("status") or "").lower()
            if metadata is None or status in _TERMINAL_TASK_STATUSES:
                if metadata is not None:
                    metadata["task_key"] = None
                manager._task_ids.pop(task_key, None)
            else:
                return existing_id

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        unique_id = uuid4().hex[:8]
        task_id = f"{task_type}_{timestamp}_{unique_id}"
        manager._task_ids[task_key] = task_id
        manager._task_metadata[task_id] = {
            "task_type": task_type,
            "task_key": task_key,
            "created_at": datetime.now().isoformat(),
            "status": "running",
        }
        return task_id


def _build_unique_task_id(task_type: str, task_key_prefix: str) -> str:
    task_key = f"{task_key_prefix}_{datetime.now().isoformat()}_{uuid4().hex[:8]}"
    return generate_fresh_task_id(task_type, task_key)


def _mark_kb_queued_for_processing(
    manager: KnowledgeBaseManager,
    kb_name: str,
    task_id: str,
    message: str,
    *,
    status: str = "processing",
) -> None:
    """Flip an existing KB to a live processing status before its background task is dispatched.

    ``run_upload_processing_task`` only writes status once it starts running;
    without this pre-dispatch update the KB keeps reporting ``ready`` between
    the accepted upload/sync response and the task's first progress write.
    Mirrors the pre-dispatch update ``create_knowledge_base`` already does.
    ``stage`` must be a member of the frontend's ``LIVE_PROGRESS_STAGES`` set
    (web/lib/knowledge-helpers.ts).
    """
    manager.update_kb_status(
        name=kb_name,
        status=status,
        progress={
            "stage": "starting",
            "message": message,
            "percent": 0,
            "task_id": task_id,
            "timestamp": datetime.now().isoformat(),
        },
    )


def _save_zip_archive(
    file: UploadFile,
    sanitized_filename: str,
    target_dir: Path,
    allowed_extensions: set[str] | None,
    *,
    allow_overwrite: bool = False,
) -> list[Path]:
    """Safely expand an uploaded course ``.zip`` into ``target_dir``.

    The archive itself is never persisted; directory hierarchy is preserved and
    each member is validated and extracted via :func:`extract_course_zip_safe`
    (Zip Slip / symlink / zip-bomb / file-count / extension guards). When
    ``allow_overwrite=True``, existing same-path files are transactionally updated.
    Returns the list of written file paths.
    """
    import tempfile
    import zipfile

    from deeptutor.api.routers.knowledge.course_zip import extract_course_zip_safe
    from deeptutor.utils.archive_extractor import ArchiveTooLargeError

    file.file.seek(0)
    max_size = DocumentValidator.MAX_FILE_SIZE
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            written = 0
            for chunk in iter(lambda: file.file.read(8192), b""):
                written += len(chunk)
                if written > max_size:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Archive '{sanitized_filename}' exceeds maximum size limit of "
                            f"{format_bytes_human_readable(max_size)}"
                        ),
                    )
                tmp.write(chunk)

        try:
            result = extract_course_zip_safe(
                tmp_path,
                target_dir,
                allowed_extensions=allowed_extensions or set(),
                allow_overwrite=allow_overwrite,
            )
        except ArchiveTooLargeError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Rejected archive '{sanitized_filename}': {exc}",
            ) from exc
        except zipfile.BadZipFile as exc:
            raise HTTPException(
                status_code=400,
                detail=f"'{sanitized_filename}' is not a valid zip archive.",
            ) from exc
        except FileExistsError as exc:
            # The extractor refuses to replace a document the KB already holds
            # unless re-import overwrite was explicitly requested. Name the
            # archive-relative member only so the server's path is never leaked.
            existing = str(exc.filename or "").strip() or "a file"
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Archive '{sanitized_filename}' contains '{existing}', which is "
                    "already in this knowledge base. Rename it in the archive, enable "
                    "re-import overwrite, or remove the existing document, then upload again."
                ),
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Rejected archive '{sanitized_filename}': {exc}",
            ) from exc

        if not result.extracted:
            raise HTTPException(
                status_code=400,
                detail=f"Archive '{sanitized_filename}' contained no supported files.",
            )
        return result.extracted
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


# Folder organization is purely a human-facing layout: folders are real
# subdirectories under ``raw/`` (no manifest, no retrieval effect). These
# helpers keep user-supplied relative paths safe before they touch the FS.
_BAD_PATH_CHARS = re.compile(r'[\\:*?"<>|\x00-\x1f]')


def _sanitize_path_segment(segment: str) -> str:
    """Sanitize a single folder/file path segment for safe FS use."""
    cleaned = _BAD_PATH_CHARS.sub("", segment).strip().strip(".")
    return cleaned[:128]


def _sanitize_rel_subdir(rel_path: str | None) -> str:
    """Return a safe POSIX relative subdir (folders only, no traversal).

    A leading/trailing or interior ``..``/absolute marker raises 400 so a
    crafted directory upload can never escape ``raw/``.
    """
    if not rel_path:
        return ""
    parts: list[str] = []
    for raw_seg in str(rel_path).replace("\\", "/").split("/"):
        seg = raw_seg.strip()
        if seg in ("", "."):
            continue
        if seg == "..":
            raise HTTPException(status_code=400, detail="Invalid folder path")
        safe = _sanitize_path_segment(seg)
        if safe:
            parts.append(safe)
    return "/".join(parts)


def _safe_join_raw(raw_dir: Path, rel_path: str) -> Path:
    """Resolve ``rel_path`` under ``raw_dir``, rejecting traversal."""
    target = (raw_dir / rel_path).resolve()
    try:
        target.relative_to(raw_dir.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Access denied") from exc
    return target


def _save_uploaded_files(
    files: list[UploadFile],
    target_dir: Path,
    allowed_extensions: set[str] | None = None,
    kb_name: str | None = None,
    rel_paths: list[str] | None = None,
    dest_subdir: str = "",
    replace_existing: bool = False,
) -> tuple[list[str], list[str]]:
    """
    Save uploaded files to the local raw/ directory.

    """
    uploaded_files: list[str] = []
    uploaded_file_paths: list[str] = []
    written_file_paths: list[Path] = []



    try:
        for idx, file in enumerate(files):
            file_path = None
            original_filename = file.filename or "upload"
            try:
                sanitized_filename = DocumentValidator.validate_upload_safety(
                    original_filename,
                    _get_upload_file_size(file),
                    allowed_extensions=allowed_extensions,
                )
                file.filename = sanitized_filename

                # Directory uploads carry a relative path (folder/sub/file); the
                # folder portion is preserved under raw/ so nested structure is
                # kept verbatim. Single-file uploads have no rel path → root.
                rel = (
                    rel_paths[idx].replace("\\", "/")
                    if rel_paths and idx < len(rel_paths) and rel_paths[idx]
                    else ""
                )
                own_subdir = _sanitize_rel_subdir(rel.rsplit("/", 1)[0]) if "/" in rel else ""
                # A browser folder pick reports paths relative to the chosen
                # directory, so its ancestors are simply not in the payload.
                # dest_subdir is how the caller re-attaches the batch to the
                # place it belongs inside the KB (#866).
                subdir = "/".join(part for part in (dest_subdir, own_subdir) if part)
                dest_dir = target_dir / subdir if subdir else target_dir
                if subdir:
                    dest_dir.mkdir(parents=True, exist_ok=True)
                rel_name = f"{subdir}/{sanitized_filename}" if subdir else sanitized_filename

                suffix = Path(sanitized_filename).suffix.lower()
                if suffix == ".zip" or suffix in FileTypeRouter.MARGINNOTE_ARCHIVES:
                    # Expand the archive in place; register each extracted
                    # member instead of the zip itself.
                    if suffix in FileTypeRouter.MARGINNOTE_ARCHIVES:
                        from deeptutor.knowledge.marginnote_import import import_marginnote

                        paths = import_marginnote(
                            file.file,
                            dest_dir / sanitized_filename,
                            allowed_extensions or FileTypeRouter.get_supported_extensions(),
                            written_file_paths,
                        )
                    else:
                        paths = _save_zip_archive(
                            file,
                            sanitized_filename,
                            dest_dir,
                            allowed_extensions,
                            allow_overwrite=replace_existing,
                        )
                        if not replace_existing:
                            written_file_paths.extend(paths)
                    for dest in paths:
                        uploaded_files.append(dest.relative_to(target_dir).as_posix())
                        uploaded_file_paths.append(str(dest))
                    continue

                file_path = dest_dir / sanitized_filename
                max_size = DocumentValidator.MAX_FILE_SIZE
                written_bytes = 0

                file.file.seek(0)
                with open(file_path, "wb") as buffer:
                    for chunk in iter(lambda: file.file.read(8192), b""):
                        written_bytes += len(chunk)
                        if written_bytes > max_size:
                            size_str = format_bytes_human_readable(max_size)
                            raise HTTPException(
                                status_code=400,
                                detail=(
                                    f"File '{sanitized_filename}' exceeds maximum size "
                                    f"limit of {size_str}"
                                ),
                            )
                        buffer.write(chunk)

                DocumentValidator.validate_upload_safety(
                    sanitized_filename, written_bytes, allowed_extensions=allowed_extensions
                )
                written_file_paths.append(file_path)
                uploaded_files.append(rel_name)
                uploaded_file_paths.append(str(file_path))

            except Exception as e:
                if file_path and file_path.exists():
                    try:
                        os.unlink(file_path)
                    except OSError:
                        pass

                error_message = f"Validation failed for file '{original_filename}': {format_exception_message(e)}"
                logger.error(error_message, exc_info=True)
                raise HTTPException(status_code=400, detail=error_message) from e
    except Exception:
        for written_path in written_file_paths:
            if written_path.exists():
                try:
                    os.unlink(written_path)
                except OSError:
                    pass
        raise

    return uploaded_files, uploaded_file_paths


async def _save_uploaded_files_off_loop(
    files: list[UploadFile],
    target_dir: Path,
    allowed_extensions: set[str] | None = None,
    kb_name: str | None = None,
    rel_paths: list[str] | None = None,
    dest_subdir: str = "",
    replace_existing: bool = False,
) -> tuple[list[str], list[str]]:
    """:func:`_save_uploaded_files` on a worker thread.

    That function blocks end to end — a chunked write of every uploaded byte,
    zip extraction for archive members, and (when PocketBase is enabled) one
    synchronous HTTP upload per file. Called inline from an ``async def``
    route it held the event loop for the whole batch, so every other request
    — chat WebSockets included — stalled until the upload finished (#777).

    Safe to hand to a thread: it only touches ``UploadFile.file``, the plain
    ``SpooledTemporaryFile`` underneath, never the async ``UploadFile`` API.
    """
    write = asyncio.create_task(
        asyncio.to_thread(
            _save_uploaded_files,
            files,
            target_dir,
            allowed_extensions=allowed_extensions,
            kb_name=kb_name,
            rel_paths=rel_paths,
            dest_subdir=dest_subdir,
            replace_existing=replace_existing,
        )
    )
    # A cancelled request must drain its worker before releasing the KB writer.
    try:
        return await asyncio.shield(write)
    except asyncio.CancelledError:
        await write
        raise


def _get_upload_file_size(file: UploadFile) -> int | None:
    """Best-effort byte size detection without consuming the uploaded stream."""
    try:
        current_position = file.file.tell()
        file.file.seek(0, os.SEEK_END)
        size = file.file.tell()
        file.file.seek(current_position)
        return size
    except Exception:
        return None


def _validate_upload_batch(
    files: list[UploadFile],
    allowed_extensions: set[str] | None = None,
    rel_paths: list[str] | None = None,
) -> list[dict[str, int | str | None]]:
    """Validate upload metadata before mutating KB state or writing any files."""
    validated: list[dict[str, int | str | None]] = []
    seen_names: set[str] = set()

    for idx, file in enumerate(files):
        original_filename = file.filename or "upload"
        size_bytes = _get_upload_file_size(file)
        try:
            sanitized_filename = DocumentValidator.validate_upload_safety(
                original_filename,
                size_bytes,
                allowed_extensions=allowed_extensions,
            )
        except Exception as e:
            error_message = (
                f"Validation failed for file '{original_filename}': {format_exception_message(e)}"
            )
            raise HTTPException(status_code=400, detail=error_message) from e

        rel = (
            rel_paths[idx].replace("\\", "/")
            if rel_paths and idx < len(rel_paths) and rel_paths[idx]
            else ""
        )
        subdir = _sanitize_rel_subdir(rel.rsplit("/", 1)[0]) if "/" in rel else ""
        duplicate_key = f"{subdir}/{sanitized_filename}" if subdir else sanitized_filename

        if duplicate_key in seen_names:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Duplicate filename after sanitization: '{duplicate_key}'. "
                    "Rename one of the files and try again."
                ),
            )

        seen_names.add(duplicate_key)
        validated.append(
            {
                "original_filename": original_filename,
                "sanitized_filename": sanitized_filename,
                "path": duplicate_key,
                "size_bytes": size_bytes,
            }
        )

    return validated




def _task_log(task_id: str, message: str, level: str = "info") -> None:
    manager = get_task_stream_manager()
    manager.ensure_task(task_id)
    manager.emit_log(task_id, message)

    log_method = getattr(logger, level, None)
    if callable(log_method):
        log_method(f"[{task_id}] {message}", extra={PROCESS_LOG_PRIVATE_ATTR: True})
    else:
        logger.info(f"[{task_id}] {message}", extra={PROCESS_LOG_PRIVATE_ATTR: True})


def _server_task_trace(task_id: str, trace: str) -> None:
    """Keep a traceback in server logs while excluding it from browser streams."""
    logger.error(
        "[%s] Stack trace:\n%s",
        task_id,
        trace,
        extra={PROCESS_LOG_PRIVATE_ATTR: True},
    )


def _exception_failure_metadata(exc: Exception) -> dict:
    """Extract stable, user-facing failure metadata from a typed exception."""
    metadata = {}
    error_code = getattr(exc, "code", None)
    retryable = getattr(exc, "retryable", None)
    if isinstance(error_code, str) and error_code:
        metadata["error_code"] = error_code
    if isinstance(retryable, bool):
        metadata["retryable"] = retryable
    return metadata


def _validate_registered_provider(raw_provider: str | None) -> str:
    """Resolve a requested provider to a known engine.

    Empty / legacy / unknown strings coerce to the default (so a stale config or
    a removed engine never selects a missing pipeline). Returning the real,
    canonical provider is what makes the per-KB lock meaningful: the upload route
    compares the requested provider against the KB's bound provider, so asking to
    add to a ``pageindex`` KB with ``llamaindex`` (or vice versa) is rejected.
    """
    return normalize_provider_name(raw_provider)


def _freeze_append_indexing(
    kb_name: str, base_dir: str | Path, provider: str, image_analysis: bool | None = None
) -> Any:
    return None


def _freeze_default_indexing_llm() -> Any:
    return None


def _assert_provider_ready(provider: str) -> None:
    """Block creating/using a KB whose engine isn't ready."""
    if provider == PAGEINDEX_OSS_PROVIDER:
        from deeptutor.services.rag.preflight import engine_preflight

        report = engine_preflight(provider)
        failed_checks = [
            check
            for check in report.get("checks", [])
            if not check.get("optional") and not check.get("ok")
        ]
        if failed_checks:
            details = "; ".join(
                str(check.get("detail") or check.get("label") or "Requirement not met")
                for check in failed_checks
            )
            raise HTTPException(
                status_code=409, detail=f"PageIndex OSS preflight failed: {details}"
            )


def _resolve_embedding_form(value, provider: str, entry: dict | None = None):
    from deeptutor.services.embedding.config import get_embedding_config
    from deeptutor.services.rag.embedding_binding import EMBEDDING_PROVIDERS, default_selection

    value = value if isinstance(value, str) else ""
    if provider not in EMBEDDING_PROVIDERS:
        if value:
            raise HTTPException(
                status_code=400,
                detail="This knowledge engine does not use a local embedding model.",
            )
        return None, None
    try:
        selection = (
            json.loads(value)
            if value
            else (entry or {}).get("embedding_selection") or default_selection()
        )
        if selection is None:
            return None, None  # Old clients keep the existing default behavior.
        if not isinstance(selection, dict) or not all(
            isinstance(selection.get(k), str) and selection[k] for k in ("profile_id", "model_id")
        ):
            raise ValueError("Select a configured embedding model.")
        selection = {k: selection[k] for k in ("profile_id", "model_id")}
        return selection, get_embedding_config(selection)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _enforce_provider_formats(provider: str, files: list[UploadFile]) -> None:
    """Validate native IR parsers before accepting a tree-index upload."""
    if provider != PAGEINDEX_OSS_PROVIDER:
        return
    from deeptutor.services.doc_hub.ingest import IR_INPUT_EXTENSIONS

    extensions = IR_INPUT_EXTENSIONS
    unsupported = [
        f.filename
        for f in files
        if f.filename
        and Path(f.filename).suffix.lower() not in extensions
    ]
    if unsupported:
        supported = ", ".join(sorted(extensions))
        raise HTTPException(
            status_code=400,
            detail=(
                f"PageIndex knowledge bases accept: {supported}. "
                f"Unsupported: {', '.join(unsupported[:5])}."
            ),
        )


def _resolve_registered_kb_name(manager: KnowledgeBaseManager, kb_name: str | None) -> str:
    """Resolve route-level default aliases to the configured default KB."""
    requested = str(kb_name or "").strip()
    kb_names = manager.list_knowledge_bases()
    if requested and requested in kb_names:
        return requested

    if requested.lower() in DEFAULT_KB_ALIASES:
        default_kb = manager.get_default()
        if default_kb and default_kb in kb_names:
            return default_kb
        raise HTTPException(status_code=404, detail="No default knowledge base is configured")

    raise HTTPException(status_code=404, detail=f"Knowledge base '{requested}' not found")


def _load_kb_entry_or_404(manager: KnowledgeBaseManager, kb_name: str) -> dict:
    manager.config = manager._load_config()
    kb_entry = manager.config.get("knowledge_bases", {}).get(kb_name)
    if kb_entry is None:
        raise HTTPException(status_code=404, detail=f"Knowledge base '{kb_name}' not found")
    return kb_entry


def _assert_not_connected_kb(kb_name: str, kb_entry: dict) -> None:
    """Block writes to connected KBs (Obsidian vaults, linked indexes).

    They are read-only pointers to the user's external files — we never write
    into or re-index them.
    """
    if is_connected_kb(kb_entry):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Knowledge base '{kb_name}' is connected to an external resource and is "
                "read-only. Local file operations and re-indexing are not available for it."
            ),
        )


def _assert_kb_writable_or_409(kb_name: str, kb_entry: dict) -> None:
    _assert_not_connected_kb(kb_name, kb_entry)
    if bool(kb_entry.get("needs_reindex", False)):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Knowledge base '{kb_name}' uses legacy index format and needs reindex "
                "before accepting incremental uploads."
            ),
        )


def _matching_index_is_valid(kb_name: str, matching_version: dict | None) -> bool:
    """Return whether a matching active index can safely satisfy retrieval."""
    if not matching_version:
        return False
    try:
        from deeptutor.services.rag.index_probe import inspect_provider_version
        from deeptutor.services.rag.pipelines.native.storage import (
            validate_storage_embeddings,
        )

        probe = inspect_provider_version(matching_version, DEFAULT_PROVIDER)
        if not probe.ready:
            logger.warning(
                "Matching index for KB '%s' is not provider-ready; forcing re-index: %s",
                kb_name,
                probe.failure_summary or probe.diagnostics,
            )
            return False
        validate_storage_embeddings(Path(str(matching_version["storage_path"])))
        return True
    except Exception as exc:
        logger.warning(
            "Matching index for KB '%s' is invalid; forcing re-index: %s",
            kb_name,
            exc,
        )
        return False


