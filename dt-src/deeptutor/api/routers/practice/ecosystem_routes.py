"""Practice ecosystem routes: export/AnkiConnect, TARN Pocket, sample packs, Zotero/Obsidian & study packs."""

from __future__ import annotations

import asyncio
import csv
import io
import sqlite3
import time
from typing import Any, Literal
import zipfile

from defusedxml.ElementTree import ParseError
from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    Request,
    Response,
)
from pydantic import BaseModel, Field

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import practice as practice_responses
from deeptutor.services.practice.answers import check_answer
from deeptutor.services.practice.hints import (
    PROMPT_VERSION,
    HintGenerationError,
    generate_hint,
)
from deeptutor.services.practice.importing import MAX_APKG_BYTES, MAX_BYTES, preview
from deeptutor.services.practice.scheduler import (
    ConfidenceLevel,
    Rating,
    day_bounds,
    enrich_state_with_fsrs,
    load_study_target,
    save_study_target,
)
from deeptutor.services.practice.storage import PracticeStore, ReviewConflict
from deeptutor.services.session import get_sqlite_session_store

from ..question_notebook import NotebookEntryItem, _course_session_ids
from .shared import (
    _practice_scope,
)

router = APIRouter()

class PracticeExportRequest(BaseModel):
    format: Literal["apkg", "markdown", "csv", "worksheet_json"] = "apkg"
    scope: Literal["mistakes", "due", "all"] = "mistakes"
    preset: Literal["default", "top20_frequent"] = "default"
    entry_ids: list[int] | None = None
    material_id: str = Field(default="", max_length=200)
    kc_tag: str = Field(default="", max_length=200)
    grade_band: str = Field(default="", max_length=32)
    subject_id: str = Field(default="", max_length=128)
    module_id: str = Field(default="", max_length=128)
    misconception_code: str = Field(default="", max_length=64)
    deck_name: str = Field(default="Lucern · Spaced Review", max_length=120)
    limit: int = Field(default=200, ge=1, le=500)


class AnkiConnectPushRequest(BaseModel):
    scope: Literal["mistakes", "due", "all"] = "mistakes"
    entry_ids: list[int] | None = None
    material_id: str = Field(default="", max_length=200)
    kc_tag: str = Field(default="", max_length=200)
    deck_name: str = Field(default="Lucern::Spaced Review", max_length=120)
    endpoint: str = Field(default="http://127.0.0.1:8765", max_length=120)
    limit: int = Field(default=200, ge=1, le=500)


class PocketStartRequest(BaseModel):
    language: str = Field(default="zh", max_length=16)
    preferred_ip: str = Field(default="", max_length=64)
    timezone: str = Field(default="UTC", max_length=64)
    partner_id: str = Field(default="linyu", max_length=64)
    force_takeover: bool = False


@router.get(
    "/export/filters",
    response_model=practice_responses.ListPracticeExportFiltersEndpointResponse,
    response_model_exclude_unset=True,
)
async def list_practice_export_filters_endpoint():
    """R71 Batch A (Q4): List available textbooks & knowledge-point tags for scoped export."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.exporter import list_export_filters

    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        list_export_filters,
        db_path,
        allowed_material_ids=assigned_reading_material_ids(),
    )


@router.post(
    "/export",
    response_model=practice_responses.ExportPracticeCardsEndpointResponse,
    response_model_exclude_unset=True,
)
async def export_practice_cards_endpoint(payload: PracticeExportRequest):
    """Phase 2 Batch 2.2 (Q11): Export practice/mistake cards as Anki .apkg, Markdown, CSV, or Worksheet JSON."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.exporter import (
        TOP20_FREQUENT_LIMIT,
        TOP20_FREQUENT_PRESET,
        build_apkg_bytes,
        build_csv_export,
        build_markdown_export,
        compute_worksheet_id,
        load_export_rows,
        sanitize_worksheet_export_rows,
    )

    db_path = Path(get_sqlite_session_store().db_path)
    effective_limit = (
        min(payload.limit, TOP20_FREQUENT_LIMIT)
        if payload.preset == TOP20_FREQUENT_PRESET
        else payload.limit
    )
    rows = await asyncio.to_thread(
        load_export_rows,
        db_path,
        scope=payload.scope,
        preset=payload.preset,
        entry_ids=payload.entry_ids,
        material_id=payload.material_id,
        kc_tag=payload.kc_tag,
        grade_band=payload.grade_band,
        subject_id=payload.subject_id,
        module_id=payload.module_id,
        misconception_code=payload.misconception_code,
        limit=effective_limit,
        allowed_material_ids=assigned_reading_material_ids(),
    )
    if payload.format == "worksheet_json":
        clean_items = await asyncio.to_thread(sanitize_worksheet_export_rows, rows)
        return {
            "total": len(clean_items),
            "actual_count": len(clean_items),
            "requested_limit": effective_limit,
            "preset": payload.preset,
            "worksheet_id": compute_worksheet_id(clean_items),
            "items": clean_items,
        }
    if payload.format == "apkg":
        try:
            apkg_bytes = await asyncio.to_thread(
                build_apkg_bytes, rows, deck_name=payload.deck_name
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return Response(
            content=apkg_bytes,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": 'attachment; filename="lucern-review-deck.apkg"'
            },
        )
    if payload.format == "csv":
        csv_text = await asyncio.to_thread(build_csv_export, rows)
        return Response(
            content=csv_text.encode("utf-8-sig"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="lucern-review-cards.csv"'
            },
        )
    md_text = await asyncio.to_thread(
        build_markdown_export, rows, title=payload.deck_name
    )
    return Response(
        content=md_text.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="lucern-review-cards.md"'
        },
    )


@router.post(
    "/export/anki-connect",
    response_model=practice_responses.PushPracticeToAnkiConnectEndpointResponse,
    response_model_exclude_unset=True,
)
async def push_practice_to_anki_connect_endpoint(payload: AnkiConnectPushRequest):
    """Phase 2 Batch 2.2 (Q11): Push practice/mistake cards directly to local AnkiConnect (127.0.0.1:8765)."""
    from pathlib import Path
    from deeptutor.services.practice.exporter import load_export_rows, push_to_anki_connect

    _assert_local_ecosystem_admin()
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    db_path = Path(get_sqlite_session_store().db_path)
    rows = await asyncio.to_thread(
        load_export_rows,
        db_path,
        scope=payload.scope,
        entry_ids=payload.entry_ids,
        material_id=payload.material_id,
        kc_tag=payload.kc_tag,
        grade_band=getattr(payload, "grade_band", ""),
        subject_id=getattr(payload, "subject_id", ""),
        module_id=getattr(payload, "module_id", ""),
        misconception_code=getattr(payload, "misconception_code", ""),
        limit=payload.limit,
        allowed_material_ids=assigned_reading_material_ids(),
    )
    try:
        return await asyncio.to_thread(
            push_to_anki_connect,
            rows,
            deck_name=payload.deck_name,
            endpoint=payload.endpoint,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="AnkiConnect unavailable on 127.0.0.1:8765. Verify desktop Anki is running with AnkiConnect enabled.",
        ) from exc


@router.post(
    "/pocket/start",
    response_model=practice_responses.StartTarnPocketEndpointResponse,
    response_model_exclude_unset=True,
)
async def start_tarn_pocket_endpoint(payload: PocketStartRequest | None = None):
    """Phase 2 Batch 2.3 (Q12): Start on-demand isolated TARN Pocket LAN companion."""
    _assert_local_ecosystem_admin()
    from pathlib import Path
    from deeptutor.services.practice.pocket_server import PocketSessionConflict, start_pocket_session

    req = payload or PocketStartRequest()
    owner_id, workspace_id = _practice_scope()
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await start_pocket_session(
            db_path,
            owner_id=owner_id,
            workspace_id=workspace_id,
            language=req.language,
            timezone=req.timezone,
            partner_id=req.partner_id,
            preferred_ip=req.preferred_ip,
            force_takeover=req.force_takeover,
        )
    except PocketSessionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post(
    "/pocket/stop",
    response_model=practice_responses.StopTarnPocketEndpointResponse,
    response_model_exclude_unset=True,
)
async def stop_tarn_pocket_endpoint():
    """Phase 2 Batch 2.3 (Q12): Stop TARN Pocket LAN companion immediately."""
    _assert_local_ecosystem_admin()
    from deeptutor.services.practice.pocket_server import stop_pocket_session

    return await stop_pocket_session(get_sqlite_session_store().db_path)


@router.get(
    "/pocket/status",
    response_model=practice_responses.GetTarnPocketStatusEndpointResponse,
    response_model_exclude_unset=True,
)
def get_tarn_pocket_status_endpoint(include_qr: bool = True):
    """Phase 2 Batch 2.3 (Q12): Get current TARN Pocket status & QR SVG."""
    from deeptutor.services.practice.pocket_server import get_pocket_status

    return get_pocket_status(get_sqlite_session_store().db_path, include_qr=include_qr)


@router.get("/pocket/scratchpad/poll")
def poll_tarn_pocket_scratchpad_endpoint():
    """Phase 2 Batch 2.3 (Q12): Drain wireless handwritten scratchpad photos sent from phone."""
    from deeptutor.services.practice.pocket_server import pop_pocket_scratchpads

    return {"items": pop_pocket_scratchpads(get_sqlite_session_store().db_path)}


from deeptutor.services.practice.sample_packs import SamplePackId


class SamplePackInstallRequest(BaseModel):
    pack_id: SamplePackId = "stem_math"
    language: str = "zh"


@router.get(
    "/sample-packs/status",
    response_model=practice_responses.GetSamplePacksStatusEndpointResponse,
    response_model_exclude_unset=True,
)
async def get_sample_packs_status_endpoint(language: str = Query(default="zh")):
    """R71 Batch B.1: List available Day-1 interactive sample study packs & installed handles."""
    import asyncio
    from pathlib import Path
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.services.practice.sample_packs import get_sample_packs_status

    db_path = Path(get_sqlite_session_store().db_path)
    catalog = ReadingCatalogStore()
    reading_store = ReadingStore(catalog.root)
    return await asyncio.to_thread(
        get_sample_packs_status,
        db_path,
        reading_store=reading_store,
        catalog=catalog,
        language=language,
    )


@router.post(
    "/sample-packs/install",
    response_model=practice_responses.InstallSamplePackEndpointResponse,
    response_model_exclude_unset=True,
)
async def install_sample_pack_endpoint(payload: SamplePackInstallRequest):
    """R71 Batch B.1: Generate & install one offline Day-1 sample study pack."""
    from pathlib import Path
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.services.practice.sample_packs import install_sample_pack

    db_path = Path(get_sqlite_session_store().db_path)
    catalog = ReadingCatalogStore()
    reading_store = ReadingStore(catalog.root)
    try:
        return await install_sample_pack(
            payload.pack_id,
            db_path=db_path,
            reading_store=reading_store,
            catalog=catalog,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete(
    "/sample-packs",
    response_model=practice_responses.RemoveSamplePacksEndpointResponse,
    response_model_exclude_unset=True,
)
async def remove_sample_packs_endpoint(pack_id: str | None = Query(default=None)):
    """R71 Batch B.1: 1-click trace-free removal of installed sample packs."""
    import asyncio
    from pathlib import Path
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.services.practice.sample_packs import remove_sample_packs

    db_path = Path(get_sqlite_session_store().db_path)
    catalog = ReadingCatalogStore()
    reading_store = ReadingStore(catalog.root)
    return await asyncio.to_thread(
        remove_sample_packs,
        db_path=db_path,
        reading_store=reading_store,
        catalog=catalog,
        pack_id=pack_id,
    )


class ObsidianSyncRequest(BaseModel):
    vault_path: str = Field(..., min_length=1, max_length=1024)
    scope: Literal["mistakes", "due", "all"] = "mistakes"
    entry_ids: list[int] | None = None
    material_id: str = ""
    kc_tag: str = ""
    include_materials: bool = True
    limit: int = Field(default=200, ge=1, le=2000)


class ObsidianImportRequest(BaseModel):
    vault_path: str = Field(..., min_length=1, max_length=1024)
    subfolder: str = Field(default="", max_length=240)
    include_highlights: bool = False
    preview_only: bool = False
    limit: int = Field(default=200, ge=1, le=500)


class StudyPackExportRequest(BaseModel):
    title: str = Field(default="My Lucern Study Pack", max_length=120)
    description: str = Field(default="", max_length=500)
    domain: str = Field(default="general", max_length=32)
    persona_name: str = Field(default="", max_length=64)
    kc_tag: str = Field(default="", max_length=128)
    limit: int = Field(default=30, ge=1, le=50)


class StudyPackImportRequest(BaseModel):
    pack_id: str | None = None
    pack: dict[str, Any] | None = None
    apply_daily_quota: bool = False


def _assert_local_ecosystem_admin() -> None:
    """Require host-admin privileges for local-filesystem ecosystem endpoints."""
    from deeptutor.api.local_origin_guard import get_lan_companion_device
    from deeptutor.multi_user.context import get_current_user_or_none
    from deeptutor.services.auth import AUTH_ENABLED

    if get_lan_companion_device() is not None:
        raise HTTPException(
            status_code=403,
            detail="Paired LAN companion devices cannot access host ecosystem endpoints.",
        )
    if not AUTH_ENABLED:
        return
    user = get_current_user_or_none()
    if user is None or not getattr(user, "is_admin", False):
        raise HTTPException(
            status_code=403,
            detail="Local filesystem ecosystem integration requires administrator privileges.",
        )


@router.get(
    "/ecosystem/obsidian/vaults",
    response_model=practice_responses.ListObsidianVaultsEndpointResponse,
    response_model_exclude_unset=True,
)
async def list_obsidian_vaults_endpoint():
    """R71 Batch C.1: List configured Obsidian vaults available for safe bidirectional write-back."""
    import asyncio
    from deeptutor.services.practice.ecosystem_sync import list_configured_obsidian_vaults

    _assert_local_ecosystem_admin()
    return {"vaults": await asyncio.to_thread(list_configured_obsidian_vaults)}


@router.post(
    "/ecosystem/obsidian/sync",
    response_model=practice_responses.SyncToObsidianVaultEndpointResponse,
    response_model_exclude_unset=True,
)
async def sync_to_obsidian_vault_endpoint(payload: ObsidianSyncRequest):
    """R71 Batch C.1: Idempotently write TARN mistakes & highlights into <vault>/TARN/ using fence blocks."""
    import asyncio
    from pathlib import Path
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.services.practice.ecosystem_sync import sync_to_obsidian_vault

    _assert_local_ecosystem_admin()
    db_path = Path(get_sqlite_session_store().db_path)
    catalog = ReadingCatalogStore()
    reading_store = ReadingStore(catalog.root)
    try:
        return await asyncio.to_thread(
            sync_to_obsidian_vault,
            db_path,
            vault_path=payload.vault_path,
            scope=payload.scope,
            entry_ids=payload.entry_ids,
            material_id=payload.material_id,
            kc_tag=payload.kc_tag,
            include_materials=payload.include_materials,
            reading_store=reading_store,
            catalog=catalog,
            limit=payload.limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/ecosystem/obsidian/import",
    response_model=practice_responses.ImportFromObsidianVaultEndpointResponse,
    response_model_exclude_unset=True,
)
async def import_from_obsidian_vault_endpoint(payload: ObsidianImportRequest):
    """R72 Batch 3.1: Reverse-import flashcards from Obsidian notes into Anki V3 paced New Pool."""
    from pathlib import Path
    from deeptutor.services.practice.ecosystem_sync import import_from_obsidian_vault

    _assert_local_ecosystem_admin()
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await import_from_obsidian_vault(
            db_path,
            payload.vault_path,
            subfolder=payload.subfolder,
            include_highlights=payload.include_highlights,
            preview_only=payload.preview_only,
            limit=payload.limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/study-packs/builtins",
    response_model=practice_responses.ListStudyPacksBuiltinsEndpointResponse,
    response_model_exclude_unset=True,
)
async def list_study_packs_builtins_endpoint(language: str = Query(default="zh")):
    """R71 Batch C.2: List the 3 official built-in starter study packs & installed packs."""
    import asyncio
    from pathlib import Path
    from deeptutor.services.practice.study_packs import list_builtin_study_packs

    state_dir = Path(get_sqlite_session_store().db_path).parent / "study_packs"
    return await asyncio.to_thread(list_builtin_study_packs, state_dir, language=language)


@router.post(
    "/study-packs/export",
    response_model=practice_responses.ExportStudyPackEndpointResponse,
    response_model_exclude_unset=True,
)
async def export_study_pack_endpoint(payload: StudyPackExportRequest):
    """R71 Batch C.2: Export declarative tarn-study-pack/v1 JSON (strictly zero API keys/secrets)."""
    import asyncio
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.persona import get_persona_service
    from deeptutor.services.practice.study_packs import export_study_pack

    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        export_study_pack,
        db_path=db_path,
        title=payload.title,
        description=payload.description,
        domain=payload.domain,
        persona_name=payload.persona_name,
        persona_service=get_persona_service(),
        kc_tag=payload.kc_tag,
        limit=payload.limit,
        allowed_material_ids=assigned_reading_material_ids(),
    )


@router.post(
    "/study-packs/import",
    response_model=practice_responses.ImportStudyPackEndpointResponse,
    response_model_exclude_unset=True,
)
async def import_study_pack_endpoint(payload: StudyPackImportRequest):
    """R71 Batch C.2: Install an official starter pack or custom tarn-study-pack/v1 JSON bundle."""
    from pathlib import Path
    from deeptutor.services.persona import get_persona_service
    from deeptutor.services.practice.study_packs import OFFICIAL_STUDY_PACKS, import_study_pack

    db_path = Path(get_sqlite_session_store().db_path)
    state_dir = db_path.parent / "study_packs"
    bundle: dict[str, Any] | None = None
    if payload.pack is not None:
        bundle = payload.pack
    elif payload.pack_id:
        bundle = OFFICIAL_STUDY_PACKS.get(payload.pack_id)
    if bundle is None:
        raise HTTPException(status_code=422, detail="Provide a valid official pack_id or declarative pack JSON.")
    try:
        return await import_study_pack(
            bundle,
            db_path=db_path,
            state_dir=state_dir,
            persona_service=get_persona_service(),
            apply_daily_quota=payload.apply_daily_quota,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class WebDavConfigUpdateRequest(BaseModel):
    enabled: bool | None = None
    allow_lan_webdav: bool | None = None
    preset: Literal["jianguoyun", "alist", "nextcloud", "custom"] | None = None
    base_url: str | None = Field(default=None, max_length=512)
    remote_folder: str | None = Field(default=None, max_length=120)
    username: str | None = Field(default=None, max_length=160)
    password: str | None = Field(default=None, max_length=256)
    clear_password: bool = False


class WebDavTestRequest(BaseModel):
    allow_lan_webdav: bool | None = None
    base_url: str | None = Field(default=None, max_length=512)
    remote_folder: str | None = Field(default=None, max_length=120)
    username: str | None = Field(default=None, max_length=160)
    password: str | None = Field(default=None, max_length=256)


class WebDavRollbackRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=128)


@router.get(
    "/sync/webdav/config",
    response_model=practice_responses.GetWebdavSyncConfigEndpointResponse,
    response_model_exclude_unset=True,
)
async def get_webdav_sync_config_endpoint():
    """R76 Batch 3.2: Read masked WebDAV sync settings & local rolling backup list."""
    _assert_local_ecosystem_admin()
    from deeptutor.services.practice.webdav_sync import load_webdav_config_public

    return await asyncio.to_thread(load_webdav_config_public)


@router.put(
    "/sync/webdav/config",
    response_model=practice_responses.UpdateWebdavSyncConfigEndpointResponse,
    response_model_exclude_unset=True,
)
async def update_webdav_sync_config_endpoint(payload: WebDavConfigUpdateRequest):
    """R76 Batch 3.2: Save WebDAV settings (Jianguoyun / Alist / Nextcloud)."""
    _assert_local_ecosystem_admin()
    from deeptutor.services.practice.webdav_sync import WebDavConflict, save_webdav_config

    try:
        return await asyncio.to_thread(save_webdav_config, payload.model_dump(exclude_none=True))
    except WebDavConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/sync/webdav/test",
    response_model=practice_responses.TestWebdavSyncEndpointResponse,
    response_model_exclude_unset=True,
)
async def test_webdav_sync_endpoint(payload: WebDavTestRequest | None = None):
    """R76 Batch 3.2: Probe WebDAV endpoint with PROPFIND."""
    _assert_local_ecosystem_admin()
    from deeptutor.services.practice.webdav_sync import test_webdav_connection

    try:
        override = payload.model_dump(exclude_none=True) if payload else None
        return await test_webdav_connection(override=override)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "status": "network_error", "detail": str(exc)}


@router.post(
    "/sync/webdav/push",
    response_model=practice_responses.PushWebdavSyncEndpointResponse,
    response_model_exclude_unset=True,
)
async def push_webdav_sync_endpoint(request: Request):
    """R76 Batch 3.2: Push compact gzipped FSRS snapshot to WebDAV."""
    _assert_local_ecosystem_admin()
    from pathlib import Path
    from deeptutor.services.practice.webdav_sync import (
        BackupUnavailable, WebDavConflict, push_webdav_snapshot,
    )

    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await push_webdav_snapshot(
            db_path, generation=request.headers.get("X-Lucern-WebDAV-Generation"),
            confirm_legacy=request.headers.get("X-Lucern-Confirm-Legacy", ""),
            round_id=request.headers.get("X-Lucern-WebDAV-Round"),
            confirm_empty=request.headers.get("X-Lucern-Confirm-Empty") == "true",
        )
    except WebDavConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except BackupUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "1"}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post(
    "/sync/webdav/pull",
    response_model=practice_responses.PullWebdavSyncEndpointResponse,
    response_model_exclude_unset=True,
)
async def pull_webdav_sync_endpoint(request: Request):
    """R76 Batch 3.2: Write rolling local backup then pull & idempotently merge remote WebDAV snapshot."""
    _assert_local_ecosystem_admin()
    from pathlib import Path
    from deeptutor.services.practice.webdav_sync import (
        BackupUnavailable, RemoteSnapshotMissing, WebDavConflict, pull_webdav_snapshot,
    )

    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await pull_webdav_snapshot(
            db_path, generation=request.headers.get("X-Lucern-WebDAV-Generation"),
            confirm_legacy=request.headers.get("X-Lucern-Confirm-Legacy", ""),
        )
    except RemoteSnapshotMissing as exc:
        raise HTTPException(status_code=404, detail=exc.detail) from exc
    except WebDavConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except BackupUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={"Retry-After": "1"}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail="Local WebDAV storage unavailable.") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)) from exc


class WebDavPairLinkRequest(BaseModel):
    pocket_url: str = Field(min_length=8, max_length=320)
    base_url: str | None = Field(default=None, max_length=320)
    remote_folder: str | None = Field(default=None, max_length=120)
    username: str | None = Field(default=None, max_length=160)
    password: str | None = Field(default=None, max_length=256)
    preset: Literal["jianguoyun", "alist", "nextcloud", "custom"] | None = None
    include_qr: bool = True


@router.post(
    "/sync/webdav/pair-link",
    response_model=practice_responses.CreateWebdavPairLinkEndpointResponse,
    response_model_exclude_unset=True,
)
async def create_webdav_pair_link_endpoint(payload: WebDavPairLinkRequest):
    """R80 P0-1: Generate a PIN-encrypted `#tarn-pair=` URL + QR SVG for zero-typing Pocket PWA setup."""
    _assert_local_ecosystem_admin()
    from deeptutor.services.practice.webdav_sync import build_webdav_pairing_bundle

    override = payload.model_dump(exclude={"pocket_url", "include_qr"}, exclude_none=True)
    try:
        return await asyncio.to_thread(
            build_webdav_pairing_bundle,
            payload.pocket_url,
            override=override or None,
            include_qr=payload.include_qr,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/sync/webdav/rollback",
    response_model=practice_responses.RollbackWebdavSyncEndpointResponse,
    response_model_exclude_unset=True,
)
async def rollback_webdav_sync_endpoint(payload: WebDavRollbackRequest):
    """R76 Batch 3.2: Restore FSRS state from one of the 5 local pre-sync rolling backups."""
    _assert_local_ecosystem_admin()
    from pathlib import Path
    from deeptutor.services.practice.webdav_sync import WebDavConflict, rollback_from_backup

    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(rollback_from_backup, db_path, payload.filename)
    except WebDavConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class ReminderConfigUpdateRequest(BaseModel):
    enabled: bool | None = None
    channel: Literal["bark", "feishu", "wecom", "serverchan"] | None = None
    webhook_url: str | None = Field(default=None, max_length=512)
    clear_webhook: bool = False
    schedule_times: list[str] | None = None
    timezone: str | None = Field(default=None, max_length=64)
    min_due_count: int | None = Field(default=None, ge=1, le=500)
    language: Literal["en", "zh"] | None = None
    pocket_hint_url: str | None = Field(default=None, max_length=240)


class ReminderTestRequest(BaseModel):
    channel: Literal["bark", "feishu", "wecom", "serverchan"] | None = None
    webhook_url: str | None = Field(default=None, max_length=512)
    language: Literal["en", "zh"] | None = None
    pocket_hint_url: str | None = Field(default=None, max_length=240)
    dry_run: bool = False


@router.get(
    "/reminders/config",
    response_model=practice_responses.GetDueRemindersConfigEndpointResponse,
    response_model_exclude_unset=True,
)
async def get_due_reminders_config_endpoint():
    """R76 Batch 3.3: Read masked lightweight due-reminder configuration."""
    _assert_local_ecosystem_admin()
    from deeptutor.services.practice.due_reminders import load_reminder_config_public

    return await asyncio.to_thread(load_reminder_config_public)


@router.put(
    "/reminders/config",
    response_model=practice_responses.UpdateDueRemindersConfigEndpointResponse,
    response_model_exclude_unset=True,
)
async def update_due_reminders_config_endpoint(payload: ReminderConfigUpdateRequest):
    """R76 Batch 3.3: Save Bark / Feishu / WeCom / ServerChan due-reminder settings."""
    _assert_local_ecosystem_admin()
    from deeptutor.services.practice.due_reminders import save_reminder_config

    try:
        return await asyncio.to_thread(save_reminder_config, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/reminders/test",
    response_model=practice_responses.TestDueRemindersEndpointResponse,
    response_model_exclude_unset=True,
)
async def test_due_reminders_endpoint(payload: ReminderTestRequest | None = None):
    """R76 Batch 3.3: Send a privacy-strict test reminder (or dry-run preview)."""
    _assert_local_ecosystem_admin()
    from pathlib import Path
    from deeptutor.services.practice.due_reminders import dispatch_due_reminder

    db_path = Path(get_sqlite_session_store().db_path)
    req = payload or ReminderTestRequest()
    override = req.model_dump(exclude_none=True)
    override.pop("dry_run", None)
    try:
        return await dispatch_due_reminder(
            db_path,
            force=True,
            dry_run=req.dry_run,
            override=override or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get(
    "/reminders/calendar.ics",
    response_class=WireResponse,
    responses=media_response("text/calendar"),
)
async def download_due_reminders_ics_endpoint(
    language: Literal["en", "zh"] | None = Query(default=None),
    timezone: str | None = Query(default=None, max_length=64),
):
    """R80 P0-1: Export an RFC 5545 `.ics` recurring calendar reminder that works when PC is off."""
    _assert_local_ecosystem_admin()
    from deeptutor.services.practice.due_reminders import (
        build_reminder_ics,
        load_reminder_config_raw,
    )

    cfg = await asyncio.to_thread(load_reminder_config_raw)
    if language:
        cfg["language"] = language
    if timezone:
        cfg["timezone"] = timezone
    ics_text = await asyncio.to_thread(build_reminder_ics, cfg)
    return Response(
        content=ics_text,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="lucern-review-reminders.ics"',
            "Cache-Control": "no-store",
        },
    )


class BacklogSmoothRequest(BaseModel):
    spread_days: int = Field(default=3, ge=2, le=14)
    keep_today: int = Field(default=15, ge=5, le=60)
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    all_workspaces: bool = False


class MaintenanceModeRequest(BaseModel):
    mode: Literal["standard", "post_exam", "frozen"] = "post_exam"
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    all_workspaces: bool = False


class CuratedPackInstallRequest(BaseModel):
    pack_id: str = Field(min_length=1, max_length=80)
    language: Literal["en", "zh"] = "zh"
    remote_manifest_url: str = Field(default="", max_length=512)


@router.get(
    "/retention/contract",
    response_model=practice_responses.GetRetentionContractEndpointResponse,
    response_model_exclude_unset=True,
)
async def get_retention_contract_endpoint(
    timezone: str = Query(default="Asia/Shanghai", max_length=64),
    min_cards: int = Query(default=5, ge=1, le=30),
    all_workspaces: bool = Query(default=False),
):
    """R79/R80: Today's 5-minute minimum study contract & backlog pressure status (supports all_workspaces)."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.retention_engine import (
        aggregate_daily_min_contracts,
        get_daily_min_contract,
    )

    allowed_ids = assigned_reading_material_ids()
    if all_workspaces:
        from deeptutor.services.workspace.navigation import read_workspace_indexes

        async def _read() -> list[dict[str, Any]]:
            db_path = Path(get_sqlite_session_store().db_path)
            return [
                await asyncio.to_thread(
                    get_daily_min_contract,
                    db_path,
                    min_cards=min_cards,
                    timezone_name=timezone,
                    allowed_material_ids=allowed_ids,
                )
            ]

        rows, _unavailable = await read_workspace_indexes(_read)
        return aggregate_daily_min_contracts(rows, min_cards=min_cards, timezone_name=timezone)

    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        get_daily_min_contract,
        db_path,
        min_cards=min_cards,
        timezone_name=timezone,
        allowed_material_ids=allowed_ids,
    )


@router.post(
    "/retention/smooth-backlog",
    response_model=practice_responses.SmoothOverdueBacklogEndpointResponse,
    response_model_exclude_unset=True,
)
async def smooth_overdue_backlog_endpoint(payload: BacklogSmoothRequest | None = None):
    """R79/R80: Spread overdue cards smoothly over 3-5 days without amputating FSRS stability."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.retention_engine import smooth_overdue_backlog

    allowed_ids = assigned_reading_material_ids()
    req = payload or BacklogSmoothRequest()
    if req.all_workspaces:
        from deeptutor.services.workspace.navigation import read_workspace_indexes

        async def _smooth_ws() -> list[dict[str, Any]]:
            db_path = Path(get_sqlite_session_store().db_path)
            return [
                await asyncio.to_thread(
                    smooth_overdue_backlog,
                    db_path,
                    spread_days=req.spread_days,
                    keep_today=req.keep_today,
                    timezone_name=req.timezone,
                    allowed_material_ids=allowed_ids,
                )
            ]

        results, _unavailable = await read_workspace_indexes(_smooth_ws)
        merged_per_day: dict[str, int] = {}
        total_moved = 0
        total_kept = 0
        for item in results:
            total_moved += int(item.get("rescheduled_count") or 0)
            total_kept += int(item.get("kept_today") or 0)
            for k, v in (item.get("per_day_counts") or {}).items():
                merged_per_day[str(k)] = merged_per_day.get(str(k), 0) + int(v or 0)
        return {
            "ok": True,
            "rescheduled_count": total_moved,
            "kept_today": total_kept,
            "spread_days": req.spread_days,
            "per_day_counts": merged_per_day,
        }

    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        smooth_overdue_backlog,
        db_path,
        spread_days=req.spread_days,
        keep_today=req.keep_today,
        timezone_name=req.timezone,
        allowed_material_ids=allowed_ids,
    )


@router.post(
    "/retention/maintenance-mode",
    response_model=practice_responses.SetMaintenanceModeEndpointResponse,
    response_model_exclude_unset=True,
)
async def set_retention_maintenance_mode_endpoint(payload: MaintenanceModeRequest):
    """Switch between standard (90%), post-exam low-maintenance (75%), and frozen mode without FSRS loss."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.retention_engine import apply_maintenance_mode

    allowed_ids = assigned_reading_material_ids()
    if payload.all_workspaces:
        from deeptutor.services.workspace.navigation import read_workspace_indexes

        async def _apply_ws() -> list[dict[str, Any]]:
            db_path = Path(get_sqlite_session_store().db_path)
            return [
                await asyncio.to_thread(
                    apply_maintenance_mode,
                    db_path,
                    mode=payload.mode,
                    timezone_name=payload.timezone,
                    allowed_material_ids=allowed_ids,
                )
            ]

        results, _unavailable = await read_workspace_indexes(_apply_ws)
        total_affected = sum(int(item.get("affected_cards") or 0) for item in results)
        desired = float(results[0].get("desired_retention") or 0.9) if results else 0.9
        return {
            "ok": True,
            "mode": payload.mode,
            "desired_retention": desired,
            "affected_cards": total_affected,
        }

    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        apply_maintenance_mode,
        db_path,
        mode=payload.mode,
        timezone_name=payload.timezone,
        allowed_material_ids=allowed_ids,
    )


@router.get(
    "/curated-packs",
    response_model=practice_responses.ListCuratedPacksEndpointResponse,
    response_model_exclude_unset=True,
)
async def list_curated_packs_endpoint(
    language: Literal["en", "zh"] = Query(default="zh"),
    remote_manifest_url: str = Query(default="", max_length=512),
):
    """R79 Batch 79.3: List built-in bilingual curated starter packs + optional remote JSON catalog."""
    from pathlib import Path
    from deeptutor.services.practice.curated_packs import list_curated_packs

    if (remote_manifest_url or "").strip():
        _assert_local_ecosystem_admin()
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            list_curated_packs,
            db_path,
            language=language,
            remote_manifest_url=remote_manifest_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/curated-packs/install",
    response_model=practice_responses.InstallCuratedPackEndpointResponse,
    response_model_exclude_unset=True,
)
async def install_curated_pack_endpoint(payload: CuratedPackInstallRequest):
    """R79 Batch 79.3: Install a curated starter pack idempotently into FSRS Practice."""
    from pathlib import Path
    from deeptutor.services.practice.curated_packs import install_curated_pack

    if (payload.remote_manifest_url or "").strip():
        _assert_local_ecosystem_admin()

    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await install_curated_pack(
            db_path,
            payload.pack_id,
            language=payload.language,
            remote_manifest_url=payload.remote_manifest_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete(
    "/curated-packs/{pack_id}",
    response_model=practice_responses.RemoveCuratedPackEndpointResponse,
    response_model_exclude_unset=True,
)
async def remove_curated_pack_endpoint(pack_id: str):
    """R79 Batch 79.3: Remove ONLY cards belonging to a curated pack without touching user notes."""
    from pathlib import Path
    from deeptutor.services.practice.curated_packs import remove_curated_pack

    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(remove_curated_pack, db_path, pack_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ── R83-B1: 3-Min Active-Pause Audio Brief, Blank Self-Test & Obsidian Paper Sync ─


class AudioBriefGenerateRequest(BaseModel):
    mode: Literal["daily_mistakes", "paper"] = "daily_mistakes"
    material_id: str = Field(default="", max_length=160)
    language: str = Field(default="zh", max_length=16)
    voice: str | None = Field(default=None, max_length=80)
    synthesize_audio: bool = True
    entry_ids: list[int] | None = Field(default=None, max_length=20)
    exam_date: str = Field(default="", max_length=32)
    cram_only: bool = False


class BlankSelfTestExportRequest(BaseModel):
    scope: Literal["mistakes", "due", "all"] = "mistakes"
    preset: Literal["default", "top20_frequent"] = "default"
    format: Literal["html", "markdown"] = "html"
    entry_ids: list[int] | None = None
    material_id: str = Field(default="", max_length=160)
    kc_tag: str = Field(default="", max_length=160)
    grade_band: str = Field(default="", max_length=32)
    subject_id: str = Field(default="", max_length=128)
    module_id: str = Field(default="", max_length=128)
    misconception_code: str = Field(default="", max_length=64)
    title: str = Field(default="", max_length=160)
    language: str = Field(default="zh", max_length=16)
    limit: int = Field(default=30, ge=1, le=100)
    include_qr: bool | None = None


@router.post(
    "/audio-brief/generate",
    response_model=practice_responses.GenerateAudioBriefEndpointResponse,
    response_model_exclude_unset=True,
)
async def generate_audio_brief_endpoint(payload: AudioBriefGenerateRequest | None = None):
    """R83-B1: Build a 3-min Pimsleur Active-Pause Audio Brief (mistakes or paper) with 3-tier TTS fallback."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import (
        assert_learning_material,
        assigned_reading_material_ids,
    )
    from deeptutor.reading import ReadingStore
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.practice.audio_overview import generate_active_pause_audio_brief

    req = payload or AudioBriefGenerateRequest()
    if req.material_id.strip():
        try:
            assert_learning_material(req.material_id.strip())
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
    db_path = Path(get_sqlite_session_store().db_path)
    r_store = ReadingStore(get_path_service().get_reading_dir()) if req.mode == "paper" else None
    try:
        return await generate_active_pause_audio_brief(
            mode=req.mode,
            db_path=db_path,
            reading_store=r_store,
            material_id=req.material_id,
            language=req.language,
            voice=req.voice,
            synthesize_audio=req.synthesize_audio,
            entry_ids=req.entry_ids,
            exam_date=req.exam_date,
            cram_only=req.cram_only,
            allowed_material_ids=assigned_reading_material_ids(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/audio-brief/{brief_id}/audio",
    response_class=WireResponse,
    responses=media_response("audio/*"),
)
def get_audio_brief_file_endpoint(brief_id: str):
    """R83-B1: Stream cached MP3/WAV audio for a generated Pimsleur Audio Brief."""
    from fastapi.responses import FileResponse
    from deeptutor.services.practice.audio_overview import resolve_cached_audio_brief_file

    found = resolve_cached_audio_brief_file(brief_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Audio brief file not found")
    path, media_type = found
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.post(
    "/export/blank-self-test",
    response_class=WireResponse,
    responses=media_response("text/html", "text/markdown"),
)
async def export_blank_self_test_endpoint(payload: BlankSelfTestExportRequest | None = None):
    """R83-B1: Generate 0-Token A4 Blank Self-Test Sheet (HTML or Markdown, answer key on final page)."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.exporter import (
        TOP20_FREQUENT_LIMIT,
        TOP20_FREQUENT_PRESET,
        build_blank_self_test_html,
        build_blank_self_test_markdown,
        compute_worksheet_id,
        load_export_rows,
    )

    req = payload or BlankSelfTestExportRequest()
    is_top20 = req.preset == TOP20_FREQUENT_PRESET
    effective_limit = min(req.limit, TOP20_FREQUENT_LIMIT) if is_top20 else req.limit
    db_path = Path(get_sqlite_session_store().db_path)
    rows = await asyncio.to_thread(
        load_export_rows,
        db_path,
        scope=req.scope,
        preset=req.preset,
        entry_ids=req.entry_ids,
        material_id=req.material_id,
        kc_tag=req.kc_tag,
        grade_band=req.grade_band,
        subject_id=req.subject_id,
        module_id=req.module_id,
        misconception_code=req.misconception_code,
        limit=effective_limit,
        allowed_material_ids=assigned_reading_material_ids(),
    )
    if not rows:
        is_zh = str(req.language or "zh").strip().lower().startswith("zh")
        detail_msg = (
            "当前筛选范围内暂无可导出的题目，请先完成练习或切换导出范围。"
            if is_zh
            else "No matching practice items to export."
        )
        raise HTTPException(status_code=404, detail=detail_msg)
    ws_id = compute_worksheet_id(rows)
    is_zh = str(req.language or "zh").strip().lower().startswith("zh")
    resolved_title = (req.title or "").strip()
    if not resolved_title and is_top20:
        resolved_title = (
            f"Lucern 高频错题 A4 重做卷（Top {len(rows)}）"
            if is_zh
            else f"Lucern Top {len(rows)} Frequent Mistakes A4 Redo Worksheet"
        )
    common_headers = {
        "X-Lucern-Worksheet-Id": ws_id,
        "X-Lucern-Item-Count": str(len(rows)),
        "X-Lucern-Preset": req.preset,
    }
    if req.format == "markdown":
        md = build_blank_self_test_markdown(rows, title=resolved_title, language=req.language)
        filename = "lucern_top20_frequent_mistakes.md" if is_top20 else "lucern_blank_self_test.md"
        return Response(
            content=md.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                **common_headers,
            },
        )
    effective_include_qr = is_top20 if req.include_qr is None else bool(req.include_qr)
    doc_html = await asyncio.to_thread(
        build_blank_self_test_html,
        rows,
        title=resolved_title,
        language=req.language,
        worksheet_id=ws_id,
        include_qr=effective_include_qr,
    )
    filename = "lucern_top20_frequent_mistakes.html" if is_top20 else "lucern_blank_self_test.html"
    return Response(
        content=doc_html.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            **common_headers,
        },
    )












