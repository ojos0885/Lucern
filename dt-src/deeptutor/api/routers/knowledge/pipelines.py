"""Knowledge Base RAG provider, pipeline config, model options & KB config routes."""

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
from deeptutor.multi_user import context as user_context
from deeptutor.multi_user.context import (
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
    IMAGE_ACCEPT_MIME_TYPES,
    SupportedFileTypesInfo,
    _current_kb_base_dir,
    _validate_registered_provider,
    _writable_kb,
    get_kb_manager,
)


router = APIRouter()


@router.get(
    "/knowledge-bases/health",
    response_model=knowledge_responses.HealthCheckResponse,
    response_model_exclude_unset=True,
)
async def health_check():
    """Count registered KBs without constructing/probing the catalog (#1711)."""
    return await asyncio.to_thread(_knowledge_health)


def _knowledge_health():
    try:
        base_dir = current_kb_base_dir()
        config_file = base_dir / "kb_config.json"
        config_exists = config_file.exists()
        config = (
            json.loads(config_file.read_text(encoding="utf-8").strip() or "{}")
            if config_exists
            else {}
        )
        kb_count = len(config.get("knowledge_bases", {}))
        return {
            "status": "ok",
            "config_file": str(config_file),
            "config_exists": config_exists,
            "base_dir": str(base_dir),
            "base_dir_exists": base_dir.exists(),
            "knowledge_bases_count": kb_count,
        }
    except Exception as e:
        return {"status": "error", "error": str(e), "traceback": traceback.format_exc()}


def _effective_retrieval_profile_lightweight(profile: str | None) -> str:
    """Resolve effective retrieval profile without eagerly importing ``retrievers.py``."""
    import sys

    loaded = sys.modules.get("deeptutor.services.rag.pipelines.native.retrievers")
    if loaded is not None:
        resolver = getattr(loaded, "effective_retrieval_profile", None)
        if callable(resolver):
            return resolver(profile)
    from deeptutor.services.rag.pipelines.native.config import (
        HYBRID_PROFILE,
        VECTOR_PROFILE,
        normalize_retrieval_profile,
    )
    from deeptutor.services.rag.preflight import probe_bm25_available

    norm = normalize_retrieval_profile(profile)
    return VECTOR_PROFILE if norm == HYBRID_PROFILE and not probe_bm25_available() else norm


@router.get(
    "/knowledge-bases/rag-providers",
    response_model=knowledge_responses.GetRagProvidersResponse,
    response_model_exclude_unset=True,
)
async def get_rag_providers():
    """Get list of available RAG providers (offloaded off the FastAPI event loop)."""

    def _load_sync():
        from deeptutor.services.config import get_kb_config_service
        from deeptutor.services.rag.service import RAGService

        providers = RAGService.list_providers()
        kb_config = get_kb_config_service()
        for provider in providers:
            modes = provider.get("modes") or []
            if modes:
                stored = kb_config.get_provider_mode(provider["id"])
                if stored in modes:
                    provider["default_mode"] = stored
            # Whether an existing index for this engine can be linked in place
            # (self-contained on disk). Drives the "link existing folder" UI.
            provider["linkable"] = provider.get("id") in LINKABLE_PROVIDERS
        return {"providers": providers}

    try:
        return await asyncio.to_thread(_load_sync)
    except Exception as e:
        logger.error(f"Error getting RAG providers: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class ProviderModeUpdate(BaseModel):
    """Set an engine's global default retrieval mode (from its engine card)."""

    mode: str


@router.put(
    "/knowledge-bases/rag-providers/{provider}/mode",
    dependencies=[Depends(require_admin)],
    response_model=knowledge_responses.SetRagProviderModeResponse,
    response_model_exclude_unset=True,
)
def set_rag_provider_mode(provider: str, payload: ProviderModeUpdate):
    """Persist the default retrieval mode for a mode-aware engine.

    The mode must be one the engine supports; a KB's own ``search_mode`` still
    overrides this per-KB default.
    """
    from deeptutor.services.config import get_kb_config_service
    from deeptutor.services.rag.service import RAGService

    entry = next((p for p in RAGService.list_providers() if p["id"] == provider), None)
    modes = (entry or {}).get("modes") or []
    if entry is None or not modes:
        raise HTTPException(status_code=404, detail=f"No retrieval modes for engine '{provider}'.")

    mode = (payload.mode or "").strip().lower()
    if mode not in modes:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid mode '{payload.mode}' for {provider}. Choose one of: {', '.join(modes)}.",
        )

    get_kb_config_service().set_provider_mode(provider, mode)
    return {"provider": provider, "mode": mode}


class LlamaIndexConfigUpdate(BaseModel):
    """Partial update for the LlamaIndex engine knobs (omitted fields kept)."""

    retrieval_profile: str | None = None
    top_k: int | None = None
    vector_top_k_multiplier: int | None = None
    bm25_top_k_multiplier: int | None = None
    reranker_model: str | None = None
    reranker_api_url: str | None = None
    reranker_api_key: str | None = None
    clear_reranker_api_key: bool | None = None
    rerank_top_k: int | None = None
    visual_on_hit: str | None = None
    vector_index_type: str | None = None
    hnsw_m: int | None = None
    hnsw_ef_construction: int | None = None
    hnsw_ef_search: int | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    image_description_concurrency: int | None = None
    image_description_batch_size: int | None = None
    image_description_timeout_seconds: int | None = None


def _public_llamaindex_config(settings: dict[str, Any]) -> dict[str, Any]:
    """Strip write-only reranker API credentials from HTTP responses."""
    payload = {k: v for k, v in settings.items() if k != "reranker_api_key"}
    payload["reranker_api_key_set"] = bool(str(settings.get("reranker_api_key") or "").strip())
    return payload


@router.get(
    "/knowledge-bases/rag-pipelines/native/config",
    response_model=knowledge_responses.GetLlamaindexPipelineConfigResponse,
    response_model_exclude_unset=True,
)
async def get_native_pipeline_config():
    """Read the Native Hybrid engine's retrieval + chunking knobs."""
    return await get_llamaindex_pipeline_config()


@router.get(
    "/knowledge-bases/rag-pipelines/llamaindex/config",
    response_model=knowledge_responses.GetLlamaindexPipelineConfigResponse,
    response_model_exclude_unset=True,
)
async def get_llamaindex_pipeline_config():
    """Read the LlamaIndex engine's retrieval + chunking knobs.

    ``retrieval_profile`` is what is *configured*; ``effective_retrieval_profile``
    is what would actually run — a hybrid configuration degrades to vector-only
    when the BM25 package is missing (e.g. Python 3.14 installs, #1792).
    """

    def _load_sync():
        from deeptutor.services.config import get_runtime_settings_service
        from deeptutor.services.rag.pipelines.native.rerank import (
            get_cloud_rerank_health,
        )

        settings = get_runtime_settings_service().load_llamaindex()
        payload = _public_llamaindex_config(settings)
        payload["effective_retrieval_profile"] = _effective_retrieval_profile_lightweight(
            settings.get("retrieval_profile")
        )
        payload["rerank_health"] = get_cloud_rerank_health()
        return payload

    try:
        return await asyncio.to_thread(_load_sync)
    except Exception as e:
        logger.error(f"Error reading LlamaIndex config: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class LlamaIndexRerankTestRequest(BaseModel):
    """Draft Cloud Rerank connectivity check payload."""

    reranker_api_url: str = ""
    reranker_model: str = ""
    reranker_api_key: str | None = None
    timeout_seconds: float = 5.0


def _url_origin_key(raw_url: str) -> tuple[str, str, int] | None:
    """Return normalized (scheme, hostname, port) for origin equality checks."""
    from urllib.parse import urlsplit

    raw = str(raw_url or "").strip()
    if not raw:
        return None
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    return (parts.scheme.lower(), parts.hostname.lower(), port)


def _require_pipeline_admin() -> None:
    if not user_context.get_current_user().is_admin:
        raise HTTPException(
            status_code=403,
            detail="Pipeline configuration is managed by an administrator.",
        )


@router.put(
    "/knowledge-bases/rag-pipelines/native/config",
    dependencies=[Depends(require_admin)],
    response_model=knowledge_responses.UpdateLlamaindexPipelineConfigResponse,
    response_model_exclude_unset=True,
)
async def update_native_pipeline_config(payload: LlamaIndexConfigUpdate):
    """Persist the Native Hybrid engine knobs."""
    return await update_llamaindex_pipeline_config(payload)


@router.put(
    "/knowledge-bases/rag-pipelines/llamaindex/config",
    dependencies=[Depends(require_admin)],
    response_model=knowledge_responses.UpdateLlamaindexPipelineConfigResponse,
    response_model_exclude_unset=True,
)
async def update_llamaindex_pipeline_config(payload: LlamaIndexConfigUpdate):
    """Persist the LlamaIndex engine knobs.

    Retrieval knobs take effect on the next query; indexing knobs only affect
    documents processed after the save.
    """

    def _update_sync():
        from deeptutor.services.config import get_runtime_settings_service
        from deeptutor.services.rag.pipelines.native.rerank import (
            _validate_rerank_endpoint_url,
            get_cloud_rerank_health,
        )

        service = get_runtime_settings_service()
        current = service.load_llamaindex(include_process_overrides=False)
        # Merge only the provided fields so partial saves never wipe others.
        updates = payload.model_dump(exclude_none=True)
        clear_key = bool(updates.pop("clear_reranker_api_key", False))
        if "reranker_api_url" in updates:
            raw_url = str(updates["reranker_api_url"] or "").strip()
            if raw_url:
                try:
                    raw_url = _validate_rerank_endpoint_url(raw_url)
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            updates["reranker_api_url"] = raw_url
        if clear_key:
            updates["reranker_api_key"] = ""
        elif "reranker_api_key" in updates:
            # Blank password field on form submit preserves the stored key unless cleared explicitly.
            if not str(updates["reranker_api_key"]).strip():
                updates.pop("reranker_api_key", None)
        if (
            "reranker_api_url" in updates
            and "reranker_api_key" not in updates
            and current.get("reranker_api_key")
        ):
            saved_origin = _url_origin_key(current.get("reranker_api_url") or "")
            if saved_origin is None or _url_origin_key(updates["reranker_api_url"]) != saved_origin:
                raise HTTPException(
                    status_code=400,
                    detail="Enter a new reranker API key or clear the saved key when changing endpoint origins.",
                )
        saved = service.save_llamaindex({**current, **updates})
        out = _public_llamaindex_config(saved)
        out["effective_retrieval_profile"] = _effective_retrieval_profile_lightweight(
            saved.get("retrieval_profile")
        )
        out["rerank_health"] = get_cloud_rerank_health()
        return out

    try:
        return await asyncio.to_thread(_update_sync)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating LlamaIndex config: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post(
    "/knowledge-bases/rag-pipelines/native/test-rerank",
    dependencies=[Depends(require_admin)],
    response_model=knowledge_responses.TestLlamaindexRerankResponse,
    response_model_exclude_unset=True,
)
async def test_native_rerank(payload: LlamaIndexRerankTestRequest):
    """Probe a draft or saved Cloud Rerank API endpoint for Native Hybrid."""
    return await test_llamaindex_rerank(payload)


@router.post(
    "/knowledge-bases/rag-pipelines/llamaindex/test-rerank",
    dependencies=[Depends(require_admin)],
    response_model=knowledge_responses.TestLlamaindexRerankResponse,
    response_model_exclude_unset=True,
)
async def test_llamaindex_rerank(payload: LlamaIndexRerankTestRequest):
    """Probe a draft or saved Cloud Rerank API endpoint with a tiny 2-document request.

    Security guarantees:
    - Admin-only (same boundary as model/provider configuration).
    - Never follows HTTP redirects and blocks link-local / cloud metadata IPs.
    - When ``reranker_api_key`` is omitted, only reuses the server-stored key if
      the target URL's origin matches the saved ``reranker_api_url`` origin so
      saved secrets can never be exfiltrated by swapping the target host.
    """
    _require_pipeline_admin()
    from deeptutor.services.config import get_runtime_settings_service
    from deeptutor.services.rag.pipelines.native.rerank import probe_cloud_rerank

    current = get_runtime_settings_service().load_llamaindex()
    target_url = str(payload.reranker_api_url or current.get("reranker_api_url") or "").strip()
    target_model = str(payload.reranker_model or current.get("reranker_model") or "").strip()
    draft_key = str(payload.reranker_api_key or "").strip()
    saved_key = str(current.get("reranker_api_key") or "").strip()
    saved_url = str(current.get("reranker_api_url") or "").strip()

    key_reused = False
    origin_mismatch_skipped_key = False
    if draft_key:
        effective_key = draft_key
    elif saved_key:
        target_origin = _url_origin_key(target_url)
        saved_origin = _url_origin_key(saved_url)
        if target_origin is not None and target_origin == saved_origin:
            effective_key = saved_key
            key_reused = True
        else:
            effective_key = ""
            origin_mismatch_skipped_key = True
    else:
        effective_key = ""

    result = await asyncio.to_thread(
        probe_cloud_rerank,
        target_url,
        target_model,
        api_key=effective_key,
        timeout=payload.timeout_seconds,
    )
    if origin_mismatch_skipped_key and not result.get("ok") and result.get("error_code") == "auth_error":
        result["message"] = (
            "URL host changed from saved config; enter the API key explicitly to test this endpoint."
        )
    result["key_reused"] = key_reused
    return result


@router.get("/knowledge-bases/rag-pipelines/{provider}/preflight", dependencies=[Depends(require_admin)])
async def get_rag_pipeline_preflight(provider: str):
    """Check whether ``provider`` can run in the current environment (off event loop).

    Returns ``{ok, checks:[{key,label,ok,detail,optional}]}`` — package
    install, API key, and active model requirements per engine.
    """

    def _run_preflight():
        from deeptutor.services.rag.preflight import engine_preflight

        return engine_preflight(provider)

    try:
        return await asyncio.to_thread(_run_preflight)
    except Exception as e:
        logger.error(f"Error running preflight for '{provider}': {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Model kinds an engine page is allowed to read/switch. ``vision`` is not a
# catalog service (it rides on the active chat model), so it is intentionally
# excluded here.
_ENGINE_MODEL_KINDS = ("llm", "embedding")


def _model_options_payload(kinds: list[str]) -> dict:
    """Secret-free model options per kind for the engine page picker.

    Exposes only ids / display labels / dimensions — never provider URLs or
    API keys (those stay behind the admin-only catalog endpoint).
    """
    from deeptutor.services.config import get_model_catalog_service

    catalog = get_model_catalog_service().load()
    services = catalog.get("services", {})
    out: dict = {}
    for kind in kinds:
        svc = services.get(kind) or {}
        options = []
        for profile in svc.get("profiles", []) or []:
            pid = profile.get("id")
            pname = profile.get("name") or pid
            for model in profile.get("models", []) or []:
                detail = ""
                if kind == "embedding" and model.get("dimension"):
                    detail = f"{model.get('dimension')}d"
                options.append(
                    {
                        "profile_id": pid,
                        "profile_name": pname,
                        "model_id": model.get("id"),
                        "label": model.get("name") or model.get("model") or model.get("id"),
                        "model": model.get("model") or "",
                        "detail": detail,
                    }
                )
        out[kind] = {
            "active": {
                "profile_id": svc.get("active_profile_id"),
                "model_id": svc.get("active_model_id"),
            },
            "options": options,
        }
    return out


@router.get(
    "/knowledge-bases/rag-pipelines/model-options",
    dependencies=[Depends(require_admin)],
    response_model=knowledge_responses.GetRagModelOptionsResponse,
    response_model_exclude_unset=True,
)
async def get_rag_model_options(kinds: str = "llm,embedding"):
    """List configured models (secret-free) for the requested model kinds."""
    try:
        requested = [
            k.strip() for k in kinds.split(",") if k.strip() in _ENGINE_MODEL_KINDS
        ] or list(_ENGINE_MODEL_KINDS)
        return await asyncio.to_thread(_model_options_payload, requested)
    except Exception as e:
        logger.error(f"Error reading model options: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get(
    "/knowledge-bases/embedding-usage",
    response_model=knowledge_responses.GetEmbeddingUsageResponse,
    response_model_exclude_unset=True,
)
async def get_embedding_usage(resource_library: bool = False):
    """References in this account's workspaces; no provider secrets or other users' KBs."""
    from deeptutor.multi_user.paths import get_account_path_service
    from deeptutor.services.config.knowledge_base_config import KnowledgeBaseConfigService
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.rag.embedding_binding import (
        load_catalog,
        migrate_binding,
        uses_bound_embedding,
    )
    from deeptutor.services.workspace import get_content_workspace_service
    from deeptutor.services.workspace.context import workspace_context

    def _collect_sync():
        roots = {str(_current_kb_base_dir()): ""}
        roots[str(get_account_path_service().get_knowledge_bases_root())] = ""
        for workspace in get_content_workspace_service().list_workspaces():
            # System folders hold configuration, not learning data, and cannot be
            # entered as an application data scope. Archived content still counts.
            if (
                workspace.get("kind") not in {"general", "workspace"}
                or workspace.get("status") != "ready"
            ):
                continue
            with workspace_context(workspace["workspace_id"]):
                roots[str(get_path_service().get_knowledge_bases_root())] = (
                    workspace.get("display_name") or ""
                )
        catalog = load_catalog()
        usage = []
        for root, workspace_name in roots.items():
            entries = (
                KnowledgeBaseConfigService(Path(root) / "kb_config.json")
                .get_all_configs()
                .get("knowledge_bases", {})
            )
            for name, entry in entries.items():
                if not uses_bound_embedding(entry):
                    continue
                migrate_binding(entry, Path(root) / name, catalog)
                if selection := entry.get("embedding_selection"):
                    usage.append({"name": name, "workspace_name": workspace_name, **selection})
        return {"knowledge_bases": usage}

    return await asyncio.to_thread(_collect_sync)


class ActiveModelUpdate(BaseModel):
    """Switch the globally-active model for a kind (llm / embedding)."""

    kind: str
    profile_id: str
    model_id: str


@router.put(
    "/knowledge-bases/rag-pipelines/active-model",
    dependencies=[Depends(require_admin)],
    response_model=knowledge_responses.SetRagActiveModelResponse,
    response_model_exclude_unset=True,
)
def set_rag_active_model(payload: ActiveModelUpdate):
    """Set the active model for an engine's required kind, applied immediately.

    This is the same active selection the model catalog manages; switching it
    here affects every engine that uses that kind (the active model is global).
    """
    if payload.kind not in _ENGINE_MODEL_KINDS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported model kind '{payload.kind}'. Choose one of: {', '.join(_ENGINE_MODEL_KINDS)}.",
        )
    try:
        from deeptutor.services.config import get_model_catalog_service

        service = get_model_catalog_service()
        catalog = service.load()
        svc = (catalog.get("services") or {}).get(payload.kind)
        if not svc:
            raise HTTPException(status_code=404, detail=f"No '{payload.kind}' models configured.")
        profile = next(
            (p for p in svc.get("profiles", []) if p.get("id") == payload.profile_id), None
        )
        if profile is None:
            raise HTTPException(status_code=400, detail="Unknown profile for this kind.")
        if not any(m.get("id") == payload.model_id for m in profile.get("models", [])):
            raise HTTPException(status_code=400, detail="Unknown model for this profile.")
        svc["active_profile_id"] = payload.profile_id
        svc["active_model_id"] = payload.model_id
        service.apply(catalog)
        return _model_options_payload([payload.kind])[payload.kind]
    except (HTTPException, AccessError):
        raise
    except Exception as e:
        logger.error(f"Error setting active model: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/knowledge-bases/supported-file-types", response_model=SupportedFileTypesInfo)
def get_supported_file_types():
    """Return the current upload policy so the web client stays in sync."""
    accepted = FileTypeRouter.accepted_upload_extensions()
    allow_any_extension = not accepted
    extensions = sorted(accepted | FileTypeRouter.MARGINNOTE_ARCHIVES) if accepted else []
    accept_items = (
        []
        if allow_any_extension
        else extensions
        + [
            mime
            for extension, mime in sorted(IMAGE_ACCEPT_MIME_TYPES.items())
            if extension in FileTypeRouter.IMAGE_EXTENSIONS
        ]
    )
    return SupportedFileTypesInfo(
        extensions=extensions,
        accept=",".join(dict.fromkeys(accept_items)),
        max_file_size_bytes=DocumentValidator.MAX_FILE_SIZE,
        allow_any_extension=allow_any_extension,
    )


@router.get("/knowledge-bases/configs")
def get_all_kb_configs():
    """Get all knowledge base configurations from centralized config file."""
    try:
        from deeptutor.services.config import get_kb_config_service

        service = get_kb_config_service()
        return service.get_all_configs()
    except Exception as e:
        logger.error(f"Error getting KB configs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get(
    "/knowledge-bases/{kb_name}/config",
    response_model=knowledge_responses.GetKbConfigResponse,
    response_model_exclude_unset=True,
)
def get_kb_config(kb_name: str):
    """Get configuration for a specific knowledge base."""
    try:
        from deeptutor.services.config import get_kb_config_service

        service = get_kb_config_service()
        config = service.get_kb_config(kb_name)
        return {"kb_name": kb_name, "config": config}
    except Exception as e:
        logger.error(f"Error getting config for KB '{kb_name}': {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put(
    "/knowledge-bases/{kb_name}/config",
    response_model=knowledge_responses.UpdateKbConfigResponse,
    response_model_exclude_unset=True,
)
async def update_kb_config(kb_name: str, config: dict):
    """Update configuration for a specific knowledge base."""
    from deeptutor.services.config import get_kb_config_service
    from deeptutor.services.rag.index_probe import has_ready_provider_index

    def _update_sync():
        merged_config = dict(config or {})
        service = get_kb_config_service()
        current_config = service.get_kb_config(kb_name)
        # Older clients may send back the full GET payload while editing a
        # retrieval setting. Preserve those no-op fields, but disallow rebinding.
        if any(
            key.startswith("embedding_") and value != current_config.get(key)
            for key, value in merged_config.items()
        ):
            raise HTTPException(
                status_code=409,
                detail="Change a knowledge base's embedding model through re-indexing.",
            )
        if "rag_provider" in merged_config:
            requested_provider = _validate_registered_provider(merged_config.get("rag_provider"))
            service = get_kb_config_service()
            current_config = service.get_kb_config(kb_name)
            current_provider = _validate_registered_provider(
                current_config.get("rag_provider") or DEFAULT_PROVIDER
            )
            if requested_provider != current_provider:
                kb_dir = _current_kb_base_dir() / kb_name
                if kb_dir.exists() and has_ready_provider_index(kb_dir, current_provider):
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Knowledge base '{kb_name}' already has a ready "
                            f"{current_provider} index. Provider changes require "
                            "an explicit re-index/migration instead of a silent config edit."
                        ),
                    )
                merged_config["needs_reindex"] = True
                merged_config.setdefault("status", "needs_reindex")
                merged_config["progress"] = {
                    "stage": "needs_reindex",
                    "message": (
                        f"Provider changed from {current_provider} to {requested_provider}; "
                        "re-index this knowledge base before use."
                    ),
                    "percent": 0,
                    "timestamp": datetime.now().isoformat(),
                }
            merged_config["rag_provider"] = requested_provider
        else:
            service = get_kb_config_service()

        service.set_kb_config(kb_name, merged_config)
        return {"status": "success", "kb_name": kb_name, "config": service.get_kb_config(kb_name)}

    try:
        return await asyncio.to_thread(_update_sync)
    except (HTTPException, AccessError):
        raise
    except Exception as e:
        logger.error(f"Error updating config for KB '{kb_name}': {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post(
    "/knowledge-bases/configs/sync",
    response_model=knowledge_responses.SyncConfigsFromMetadataResponse,
    response_model_exclude_unset=True,
)
def sync_configs_from_metadata():
    """Sync all KB configurations from their metadata.json files to centralized config."""
    try:
        from deeptutor.services.config import get_kb_config_service

        service = get_kb_config_service()
        service.sync_all_from_metadata(_current_kb_base_dir())
        return {"status": "success", "message": "Configurations synced from metadata files"}
    except Exception as e:
        logger.error(f"Error syncing configs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/knowledge-bases/default")
def get_default_kb():
    """Get the default knowledge base."""
    try:
        manager = get_kb_manager()
        default_kb = manager.get_default()
        return {"default_kb": default_kb}
    except Exception as e:
        logger.error(f"Error getting default KB: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put(
    "/knowledge-bases/default/{kb_name}",
    response_model=knowledge_responses.SetDefaultKbResponse,
    response_model_exclude_unset=True,
)
def set_default_kb(kb_name: str):
    """Set the default knowledge base."""
    try:
        manager, kb_name, _ = _writable_kb(kb_name)

        # Verify KB exists
        if kb_name not in manager.list_knowledge_bases():
            raise HTTPException(status_code=404, detail=f"Knowledge base '{kb_name}' not found")

        manager.set_default(kb_name)
        return {"status": "success", "default_kb": kb_name}
    except (HTTPException, AccessError):
        raise
    except Exception as e:
        logger.error(f"Error setting default KB: {e}")
        raise HTTPException(status_code=500, detail=str(e))


