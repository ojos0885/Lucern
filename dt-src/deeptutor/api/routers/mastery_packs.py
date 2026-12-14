"""On-demand STEM Curriculum Packs router (mounted under ``/api/mastery-paths/atlas-packs``).

Provides catalog discovery, resumable R2/GitHub download & atomic hot-mount tasks,
task progress/cancellation, and non-destructive uninstall (preserving ``chat_history.db``
and all user learning progress / FSRS / error notebook records).
"""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.learning.atlas.pack_manager import (
    PackBusyError,
    PackNotFoundError,
    PackVersionError,
    get_atlas_pack_manager,
)

router = APIRouter()


class AtlasPackTaskModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    subject_id: str
    target_version: str
    status: Literal[
        "queued",
        "downloading",
        "verifying",
        "extracting",
        "mounting",
        "completed",
        "failed",
        "cancelled",
    ]
    stage_message: str = ""
    downloaded_bytes: int = 0
    total_bytes: int = 0
    progress_pct: float = 0.0
    source_used: str = ""
    error_code: str | None = None
    error_message: str | None = None
    started_at: float = 0.0
    updated_at: float = 0.0


class AtlasPackCatalogItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_id: str
    pack_id: str
    name_zh: str
    name_en: str
    grade_band: str
    discipline_family: str
    version: str
    min_app_version: str
    compatible: bool = True
    size_bytes: int = 0
    uncompressed_bytes: int = 0
    sha256: str = ""
    r2_url: str = ""
    github_url: str = ""
    kc_count: int = 0
    unit_count: int = 0
    edition_count: int = 0
    installed: bool = False
    installed_source: Literal["pack", "builtin", "none"] = "none"
    installed_version: str | None = None
    update_available: bool = False
    local_size_bytes: int = 0
    active_task: AtlasPackTaskModel | None = None


class AtlasPackCatalogResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "lucern.atlas_catalog.v1"
    catalog_source: str
    app_version: str
    installed_count: int
    total_count: int
    update_available_count: int = 0
    total_installed_bytes: int = 0
    missing_restored_subjects: list[str] = Field(default_factory=list)
    packs: list[AtlasPackCatalogItem] = Field(default_factory=list)


class AtlasPackUninstallResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_id: str
    uninstalled: bool
    freed_bytes: int = 0
    learning_progress_preserved: bool = True


@router.get(
    "/catalog",
    response_model=AtlasPackCatalogResponse,
    operation_id="list_atlas_packs_catalog",
    openapi_extra={"x-contract-surface": "browser"},
)
async def list_atlas_packs_catalog_endpoint(
    refresh: bool = Query(default=False, description="Force refresh catalog from R2/GitHub"),
) -> AtlasPackCatalogResponse:
    """Return the 10-subject curriculum pack catalog with live install/update state."""
    mgr = get_atlas_pack_manager()
    view = await asyncio.to_thread(mgr.get_catalog_view, force_refresh=refresh)
    return AtlasPackCatalogResponse.model_validate(view)


@router.post(
    "/{subject_id}/install",
    response_model=AtlasPackTaskModel,
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="install_atlas_pack",
    openapi_extra={"x-contract-surface": "browser"},
)
async def install_atlas_pack_endpoint(
    subject_id: str,
    refresh: bool = Query(default=False, description="Refresh catalog metadata before downloading"),
) -> AtlasPackTaskModel:
    """Start (or attach to) an async download, verification, and hot-mount task for a subject."""
    mgr = get_atlas_pack_manager()
    try:
        task = await asyncio.to_thread(
            mgr.start_install, subject_id, force_refresh_catalog=refresh
        )
    except PackNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PackVersionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PackBusyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return AtlasPackTaskModel.model_validate(task.to_dict())


@router.get(
    "/tasks/{task_id}",
    response_model=AtlasPackTaskModel,
    operation_id="get_atlas_pack_task",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_atlas_pack_task_endpoint(task_id: str) -> AtlasPackTaskModel:
    """Poll live download, SHA-256 verification, extraction, and hot-mount progress."""
    mgr = get_atlas_pack_manager()
    task = await asyncio.to_thread(mgr.get_task, task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Atlas pack task not found: {task_id}",
        )
    return AtlasPackTaskModel.model_validate(task.to_dict())


@router.post(
    "/tasks/{task_id}/cancel",
    response_model=AtlasPackTaskModel,
    operation_id="cancel_atlas_pack_task",
    openapi_extra={"x-contract-surface": "browser"},
)
async def cancel_atlas_pack_task_endpoint(task_id: str) -> AtlasPackTaskModel:
    """Cancel an in-progress curriculum pack download/installation task."""
    mgr = get_atlas_pack_manager()
    try:
        task = await asyncio.to_thread(mgr.cancel_task, task_id)
    except PackNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return AtlasPackTaskModel.model_validate(task.to_dict())


@router.delete(
    "/{subject_id}",
    response_model=AtlasPackUninstallResponse,
    operation_id="uninstall_atlas_pack",
    openapi_extra={"x-contract-surface": "browser"},
)
async def uninstall_atlas_pack_endpoint(subject_id: str) -> AtlasPackUninstallResponse:
    """Hot-unmount and remove a downloaded static pack while keeping all learning progress."""
    mgr = get_atlas_pack_manager()
    try:
        result = await asyncio.to_thread(mgr.uninstall, subject_id)
    except PackNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PackBusyError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return AtlasPackUninstallResponse.model_validate(result)
