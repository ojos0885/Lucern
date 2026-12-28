"""Immersive reading API — materials, unit text, annotations, export.

A thin adapter over :mod:`deeptutor.reading`: it validates HTTP inputs, maps
engine errors to status codes, and streams bytes. No reading logic lives here,
so the router and the capability's tools cannot drift apart — both call the same
service functions.

Per-user isolation comes from the path service, exactly as for notebooks: the
store resolves ``<user workspace>/reading`` at call time, so a request already
scoped to a user by the auth dependency reaches only that user's materials.

The raw-file route returns a ``FileResponse``, which serves HTTP Range requests.
That matters: it is what lets pdf.js load a large PDF incrementally instead of
pulling the whole file before rendering page one.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
from pathlib import Path
import re
import shutil
import tempfile
import time
from typing import Any, Literal
from urllib.parse import quote
import uuid

from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Query, Request, UploadFile
from fastapi.params import File
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, model_validator

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import reading as reading_responses
from deeptutor.learning.storage import LearningStore
from deeptutor.multi_user.learning_access import (
    assert_learning_material,
    assert_learning_material_mutation,
    assigned_reading_content,
    current_learning_policy,
    forget_personal_upload,
    learning_material_allowed,
    record_personal_upload,
)
from deeptutor.multi_user.learning_access import (
    assigned_reading_material_ids as _assigned_material_ids,
)
from deeptutor.reading import (
    ANNOTATION_COLORS,
    Annotation,
    IngestionStatus,
    MaterialNotFound,
    ReadingCatalogStore,
    ReadingError,
    ReadingPosition,
    ReadingStore,
    ReadingUpgradeConflict,
    SourceKind,
    export_material,
    format_outline,
)
from deeptutor.reading.captions import caption_material_media, captions_enabled
from deeptutor.reading.ingestion import (
    RETIRED_VIDEO_MESSAGE,
    ReadingIngestionService,
    normalize_url,
    url_material_id,
    youtube_video_id,
)
from deeptutor.reading.knowledge_capture import (
    organize_workspace_notes,
    send_workspace_to_notebook,
)
from deeptutor.reading.models import MAX_TEXT_SELECTOR_CHARS
from deeptutor.reading.sections import SectionSpanError, derive_section_span
from deeptutor.reading.series_models import VideoSeriesResponse
from deeptutor.reading.subtitle_corrections import (
    SubtitleConflictResponse,
    SubtitleCueDetail,
    SubtitleEditConflict,
    SubtitleEditRequest,
)
from deeptutor.reading.subtitle_models import ChineseSubtitleTrack
from deeptutor.reading.transcript_index import TranscriptPage
from deeptutor.reading.video_clips import ClipDestinations
from deeptutor.reading.video_results import VideoStudyResult
from deeptutor.services.session.workspace_preferences import WORKSPACE_MODE_READING
from deeptutor.utils.document_validator import DocumentValidator

logger = logging.getLogger(__name__)

router = APIRouter()


class PageRepairRequest(BaseModel):
    locator: int = Field(ge=1)
    base_revision: int = Field(ge=1)
    text: str | None = Field(default=None, max_length=64000)
    engine: Literal["native", "configured", "manual", "restore"] = "native"
    rotation: Literal[0, 90, 180, 270] = 0
    crop: tuple[float, float, float, float] = (0, 0, 1, 1)
    source_revision: int | None = Field(default=None, ge=1)


class VisionOcrPageRequest(BaseModel):
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    force: bool = False
    apply_to_store: bool = True
    language: str = Field(default="zh", max_length=16)
    mode: Literal["auto", "formula", "text", "vlm"] = "auto"


class OcrExtractRequest(BaseModel):
    image_base64: str = Field(min_length=1, max_length=28_000_000)
    mode: Literal["auto", "formula", "text", "vlm"] = "auto"
    language: str = Field(default="zh", max_length=16)
    material_id: str | None = Field(default=None, max_length=128)
    page_1based: int | None = Field(default=None, ge=1)
    bbox_norm: list[float] | None = Field(default=None, min_length=4, max_length=4)
    save_to_wiki: bool = False
    wiki_title: str = Field(default="", max_length=200)


class VisionOcrBatchRequest(BaseModel):
    locators: list[int] | None = Field(default=None, max_length=30)
    force: bool = False
    language: str = Field(default="zh", max_length=16)


_CLIP_PATH = "/materials/{material_id}/revisions/{revision}/clips/{first}/{last}"


@router.get(_CLIP_PATH, response_model=ClipDestinations)
def get_video_clip_destinations(
    material_id: str,
    revision: int,
    first: int,
    last: int,
    workspace_id: str = Query(min_length=1, max_length=160),
):
    from deeptutor.reading.video_clips import clip_destinations

    try:
        assert_learning_material(material_id)
        return clip_destinations(material_id, revision, first, last, workspace_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.put(_CLIP_PATH + "/{target}", response_model=ClipDestinations)
def save_video_clip(
    material_id: str,
    revision: int,
    first: int,
    last: int,
    target: Literal["board", "review"],
    workspace_id: str = Query(min_length=1, max_length=160),
):
    from deeptutor.reading.video_clips import clip_destinations

    try:
        assert_learning_material(material_id)
        return clip_destinations(material_id, revision, first, last, workspace_id, target)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/video-study/results/{turn_id}", response_model=VideoStudyResult
)
async def video_study_result(material_id: str, turn_id: str) -> VideoStudyResult:
    from deeptutor.reading.video_results import get_video_result

    try:
        assert_learning_material(material_id)
        return await get_video_result(material_id, turn_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/page-repair-context/{locator}",
    response_model=reading_responses.PageRepairContextResponse,
    response_model_exclude_unset=True,
)
async def page_repair_context(material_id: str, locator: int):
    from deeptutor.reading.page_repair import PageRepairService
    from deeptutor.reading.page_snapshots import page_view

    try:
        assert_learning_material(material_id)
        store = _store()

        def read():
            with store._locked(material_id):
                manifest = store.manifest(material_id)
                return {
                    "revision": manifest.revision,
                    "text": store.revision_unit_text(material_id, manifest.revision, locator),
                    "view": page_view(store, material_id, locator),
                    "revisions": [row.revision for row in store.revisions(material_id)],
                    "tasks": PageRepairService(store).list(material_id, locator),
                }

        return await asyncio.to_thread(read)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/page-image/{locator}",
    response_class=WireResponse,
    responses=media_response("image/png"),
)
async def page_image(
    material_id: str,
    locator: int,
    rotation: int = 0,
    left: float = 0,
    top: float = 0,
    right: float = 1,
    bottom: float = 1,
):
    from deeptutor.reading.page_repair import render_page

    try:
        assert_learning_material(material_id)
        pixels = await asyncio.to_thread(
            render_page,
            _store(),
            material_id,
            locator,
            {"rotation": rotation, "crop": [left, top, right, bottom]},
        )
        return Response(
            content=pixels,
            media_type="image/png",
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/page-repairs")
async def page_repairs(material_id: str, locator: int | None = Query(default=None, ge=1)):
    from deeptutor.reading.page_repair import PageRepairService

    try:
        assert_learning_material(material_id)
        return await asyncio.to_thread(PageRepairService(_store()).list, material_id, locator)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/materials/{material_id}/page-repairs", status_code=202)
async def create_page_repair(
    material_id: str, body: PageRepairRequest, background_tasks: BackgroundTasks
):
    from deeptutor.reading.page_repair import PageRepairService

    try:
        assert_learning_material_mutation(material_id)
        service = PageRepairService(_store())
        task = await asyncio.to_thread(
            service.create,
            material_id,
            locator=body.locator,
            base_revision=body.base_revision,
            text=body.text,
            engine=body.engine,
            view={"rotation": body.rotation, "crop": body.crop},
            source_revision=body.source_revision,
        )
        if task["state"] == "queued":
            background_tasks.add_task(asyncio.to_thread, service.run, material_id, task["id"])
        return task
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/page-repairs/{task_id}")
async def get_page_repair(material_id: str, task_id: str):
    from deeptutor.reading.page_repair import PageRepairService

    try:
        assert_learning_material(material_id)
        return await asyncio.to_thread(PageRepairService(_store()).get, material_id, task_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/materials/{material_id}/page-repairs/{task_id}/cancel")
async def cancel_page_repair(material_id: str, task_id: str):
    from deeptutor.reading.page_repair import PageRepairService

    try:
        assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(PageRepairService(_store()).cancel, material_id, task_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/materials/{material_id}/page-repairs/{task_id}/resume", status_code=202)
async def resume_page_repair(material_id: str, task_id: str, background_tasks: BackgroundTasks):
    from deeptutor.reading.page_repair import PageRepairService

    try:
        assert_learning_material_mutation(material_id)
        service = PageRepairService(_store())
        task = await asyncio.to_thread(service.resume, material_id, task_id)
        background_tasks.add_task(asyncio.to_thread, service.run, material_id, task_id)
        return task
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/materials/{material_id}/page-repairs/{task_id}/apply")
async def apply_page_repair(material_id: str, task_id: str):
    from deeptutor.reading.page_repair import PageRepairService

    try:
        assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(PageRepairService(_store()).apply, material_id, task_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/pages/{locator}/vision-ocr",
    response_model=reading_responses.RunPageVisionOcrResponse,
    response_model_exclude_unset=True,
)
async def run_page_vision_ocr(
    material_id: str,
    locator: int,
    payload: VisionOcrPageRequest | None = None,
) -> dict[str, Any]:
    """R81 Batch 4: Lazy on-demand VLM OCR for one PDF page or bbox crop with SQLite cache."""
    from deeptutor.reading.vision_ocr import ocr_pdf_page

    req = payload or VisionOcrPageRequest()
    try:
        assert_learning_material_mutation(material_id)
        return await ocr_pdf_page(
            _store(),
            material_id,
            locator,
            bbox=req.bbox,
            force=req.force,
            apply_to_store=req.apply_to_store,
            language=req.language,
            mode=req.mode,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/vision-ocr-batch",
    response_model=reading_responses.RunBatchVisionOcrResponse,
    response_model_exclude_unset=True,
)
async def run_batch_vision_ocr(
    material_id: str,
    payload: VisionOcrBatchRequest | None = None,
) -> dict[str, Any]:
    """R81 Batch 4: Explicit batch VLM OCR restricted to short PDFs (<= 30 pages)."""
    from deeptutor.reading.vision_ocr import ocr_pdf_batch

    req = payload or VisionOcrBatchRequest()
    try:
        assert_learning_material_mutation(material_id)
        return await ocr_pdf_batch(
            _store(),
            material_id,
            locators=req.locators,
            force=req.force,
            language=req.language,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


class FormulaHealPageRequest(BaseModel):
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    force: bool = False
    apply_to_store: bool = True
    language: str = Field(default="zh", max_length=16)
    dpi: int = Field(default=220, ge=150, le=300)


class LocalOcrBatchRequest(BaseModel):
    locators: list[int] | None = None
    force: bool = False
    dpi: int = Field(default=150, ge=120, le=220)
    max_pages_per_run: int = Field(default=500, ge=1, le=1000)


@router.get(
    "/materials/{material_id}/formula-anomalies",
    response_model=reading_responses.GetMaterialFormulaAnomaliesResponse,
    response_model_exclude_unset=True,
)
async def get_material_formula_anomalies(
    material_id: str,
    max_pages: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    """Zero-cost local sniffer scanning a PDF material for garbled math or Type1 font shifts."""
    from deeptutor.reading.formula_repair import scan_material_formula_anomalies

    try:
        assert_learning_material(material_id)
        anomalies = await asyncio.to_thread(
            scan_material_formula_anomalies,
            _store(),
            material_id,
            max_pages=max_pages,
        )
        return {"material_id": material_id, "count": len(anomalies), "pages": anomalies}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/pages/{locator}/heal-formulas",
    response_model=reading_responses.HealPageFormulasEndpointResponse,
    response_model_exclude_unset=True,
)
async def heal_page_formulas_endpoint(
    material_id: str,
    locator: int,
    payload: FormulaHealPageRequest | None = None,
) -> dict[str, Any]:
    """Tier-0 Type1 CMap + Tier-2 220-DPI VLM formula self-healing with revision write-back."""
    from deeptutor.reading.formula_repair import heal_page_formulas

    req = payload or FormulaHealPageRequest()
    try:
        assert_learning_material_mutation(material_id)
        return await heal_page_formulas(
            _store(),
            material_id,
            locator,
            bbox=req.bbox,
            force=req.force,
            apply_to_store=req.apply_to_store,
            language=req.language,
            dpi=req.dpi,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/local-ocr-batch",
    response_model=reading_responses.RunLocalOcrBatchEndpointResponse,
    response_model_exclude_unset=True,
)
async def run_local_ocr_batch_endpoint(
    material_id: str,
    payload: LocalOcrBatchRequest | None = None,
) -> dict[str, Any]:
    """Tier-1 offline local CPU OCR at $0 with no 30-page VLM cap."""
    from deeptutor.reading.vision_ocr import local_ocr_pdf_batch

    req = payload or LocalOcrBatchRequest()
    try:
        assert_learning_material_mutation(material_id)
        return await local_ocr_pdf_batch(
            _store(),
            material_id,
            locators=req.locators,
            force=req.force,
            dpi=req.dpi,
            max_pages_per_run=req.max_pages_per_run,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/local-ocr-jobs",
    response_model=reading_responses.StartLocalOcrJobEndpointResponse,
    response_model_exclude_unset=True,
)
async def start_local_ocr_job_endpoint(
    material_id: str,
    payload: LocalOcrBatchRequest | None = None,
    language: str = Query(default="zh"),
) -> dict[str, Any]:
    """WP-B2: Start a non-blocking background Tier-1 local OCR job for long scanned PDFs."""
    from deeptutor.reading.vision_ocr import start_local_ocr_job

    req = payload or LocalOcrBatchRequest()
    try:
        assert_learning_material_mutation(material_id)
        return await start_local_ocr_job(
            _store(),
            material_id,
            locators=req.locators,
            force=req.force,
            dpi=req.dpi,
            max_pages_per_run=req.max_pages_per_run,
            language=language,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


def _resolve_vision_capability_status() -> dict[str, Any]:
    from deeptutor.services.llm.vision_bridge import (
        primary_llm_supports_vision,
        resolve_vision_client,
    )

    source_map = {
        "image_description_model": "dedicated_vlm",
        "active_turn_llm": "primary_llm",
        "primary_llm": "primary_llm",
        "catalog_vision_fallback": "catalog_vlm",
    }
    try:
        client, raw_source = resolve_vision_client()
    except Exception:  # noqa: BLE001
        client, raw_source = None, "none"
    normalized_source = source_map.get(str(raw_source or "").strip(), "none")
    if client is not None and normalized_source != "none":
        model_name = str(getattr(getattr(client, "config", None), "model", "") or "").strip()
        return {
            "vision_model_available": True,
            "vision_model_source": normalized_source,
            "vision_model_name": model_name,
        }
    try:
        if primary_llm_supports_vision():
            primary_name = ""
            try:
                from deeptutor.services.llm import client as llm_client_mod
                from deeptutor.services.llm import config as llm_config_mod

                cfg = llm_config_mod.get_scoped_llm_config() or getattr(
                    llm_client_mod.get_llm_client(), "config", None
                )
                primary_name = str(getattr(cfg, "model", "") or "").strip()
            except Exception:  # noqa: BLE001
                primary_name = ""
            return {
                "vision_model_available": True,
                "vision_model_source": "primary_llm",
                "vision_model_name": primary_name,
            }
    except Exception:  # noqa: BLE001
        pass
    return {
        "vision_model_available": False,
        "vision_model_source": "none",
        "vision_model_name": "",
    }


@router.get(
    "/materials/{material_id}/local-ocr-jobs",
    response_model=reading_responses.GetLocalOcrJobEndpointResponse,
    response_model_exclude_unset=True,
)
async def get_local_ocr_job_endpoint(material_id: str) -> dict[str, Any]:
    """WP-B2: Poll progress of the latest background local OCR job for ``material_id``."""
    from deeptutor.reading.vision_ocr import get_local_ocr_job, is_local_ocr_available
    from deeptutor.services.ocr.umi_ocr import get_ocr_capabilities

    try:
        assert_learning_material(material_id)
        job = get_local_ocr_job(material_id)
        base = job or {
            "material_id": material_id,
            "status": "idle",
            "total": 0,
            "processed": 0,
            "succeeded": 0,
            "local_ocr_available": await asyncio.to_thread(is_local_ocr_available),
        }
        vision_status = await asyncio.to_thread(_resolve_vision_capability_status)
        try:
            ocr_caps = await get_ocr_capabilities(force_probe=False)
        except Exception:  # noqa: BLE001
            ocr_caps = {}
        return {
            **base,
            **vision_status,
            "local_formula_ocr_available": bool(ocr_caps.get("local_formula_ocr_available", False)),
            "umi_ocr_available": bool(ocr_caps.get("umi_ocr_available", False)),
        }
    except Exception as exc:
        raise _http_error(exc) from exc


@router.delete(
    "/materials/{material_id}/local-ocr-jobs",
    response_model=reading_responses.CancelLocalOcrJobEndpointResponse,
    response_model_exclude_unset=True,
)
def cancel_local_ocr_job_endpoint(material_id: str) -> dict[str, Any]:
    """WP-B2: Cancel an active background local OCR job."""
    from deeptutor.reading.vision_ocr import cancel_local_ocr_job

    try:
        assert_learning_material_mutation(material_id)
        return cancel_local_ocr_job(material_id)
    except Exception as exc:
        raise _http_error(exc) from exc


# Paper Workbench, Pass-3 Audit, Evidence Matrix & Closed-Loop routes are mounted
# via `reading_paper_routes.router` at the end of this module (WP-C3 split).

# Streaming upload ceiling. Same number the extractor enforces, so a file that
# passes here cannot then be rejected deeper in with a less helpful message.
MAX_MATERIAL_BYTES = DocumentValidator.MAX_FILE_SIZE
_UPLOAD_CHUNK = 1024 * 1024
_MEDIA_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".mkv",
    ".webm",
    ".m4v",
    ".mp3",
    ".m4a",
    ".wav",
    ".aac",
    ".ogg",
    ".opus",
    ".flac",
}


def _store() -> ReadingStore:
    return ReadingStore()


def _sync_account_material_if_needed(
    store: ReadingStore,
    catalog: ReadingCatalogStore | None,
    *material_ids: str,
) -> None:
    from deeptutor.services.doc_hub.unified_book import ensure_account_unified_material_in_store

    for mid in material_ids:
        if mid and not store.has_manifest(mid):
            try:
                ensure_account_unified_material_in_store(mid, store, catalog)
            except Exception:  # noqa: BLE001
                logger.debug("Account unified material sync skipped for %s", mid, exc_info=True)


def _sync_all_account_unified_materials(
    store: ReadingStore,
    catalog: ReadingCatalogStore | None,
) -> None:
    from deeptutor.services.doc_hub.unified_book import sync_account_unified_materials_to_store

    try:
        sync_account_unified_materials_to_store(store, catalog)
    except Exception:  # noqa: BLE001
        logger.debug("Account unified library sync skipped", exc_info=True)


def _record_reading_position(material_id: str, *, locator: int, percentage: float) -> None:
    LearningStore().record_reading_position(
        material_id,
        locator=locator,
        percentage=percentage,
    )


def _catalog() -> ReadingCatalogStore:
    return ReadingCatalogStore()


def _ingestion() -> ReadingIngestionService:
    catalog = _catalog()
    return ReadingIngestionService(ReadingStore(catalog.root), catalog)


def _new_material_id() -> str:
    return f"rm_{uuid.uuid4().hex[:12]}"


async def _separate_upload(
    store: ReadingStore,
    catalog: ReadingCatalogStore,
    manifest: Any,
    background_tasks: BackgroundTasks,
) -> MaterialDetail:
    """An independent personal row shares bytes but has its own notes and position."""
    record = catalog.upsert_material(
        content_id=manifest.material_id,
        material_id=_new_material_id(),
        filename=manifest.filename,
        title=manifest.title,
        source_kind=SourceKind.FILE,
        mime=manifest.mime,
        render_mode=manifest.render_mode,
        status=IngestionStatus.READY,
    )
    record_personal_upload(record.material_id)
    rm_manifest = store.manifest(record.material_id)
    await asyncio.to_thread(store._sync_fts_material, rm_manifest)
    _schedule_media_captions(background_tasks, store, record.material_id)
    return await _detail_off_loop(store, rm_manifest)


def _schedule_media_captions(
    background_tasks: BackgroundTasks, store: ReadingStore, material_id: str
) -> None:
    """Best-effort: caption a material's embedded figures after ingest.

    The vision model writes one sentence per image back into the store's media
    index so a text-only model can still describe every figure in the book.
    This must never affect the upload result or the ingest status, so any
    failure is only logged.
    """
    if not captions_enabled():
        return
    background_tasks.add_task(_caption_material_best_effort, store, material_id)


async def _caption_material_best_effort(store: ReadingStore, material_id: str) -> None:
    """Run the caption pass without ever letting an error escape."""
    if not captions_enabled():
        return
    try:
        await caption_material_media(material_id, store=store)
    except Exception:  # noqa: BLE001 - captioning is best-effort
        logger.warning("Image captioning failed for %s", material_id, exc_info=True)


def _content_facts(store: ReadingStore, record: Any) -> tuple[int, int]:
    """Stored size and extracted unit count, or zeros while still processing."""
    if getattr(record.status, "value", record.status) != "ready":
        return 0, 0
    try:
        manifest = store.manifest(record.material_id)
    except Exception:  # noqa: BLE001 - a missing manifest is a zero, not a 500
        return 0, 0
    return int(manifest.byte_size), int(manifest.unit_count)


def _http_error(exc: Exception) -> HTTPException:
    """Map an engine error to the status code that describes it.

    404 for "no such material", 400 for everything the caller can fix (bad
    locator, unsupported format, no extractable text). A 500 is reserved for
    failures that are genuinely ours.
    """
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, MaterialNotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ReadingUpgradeConflict):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ReadingError):
        return HTTPException(status_code=400, detail=str(exc))
    logger.warning("unexpected reading error", exc_info=True)
    return HTTPException(status_code=500, detail="The reader could not complete that request.")


def _material_allowed(material_id: str) -> bool:
    return learning_material_allowed(material_id)


def _enforce_learning_materials(*material_ids: str) -> None:
    for material_id in material_ids:
        if material_id:
            assert_learning_material(material_id)


#: ``material_id -> (checked_at, knowledge_base)``; see _material_knowledge_base.
_KB_LINK_CACHE: dict[tuple[str, str, str], tuple[float, str | None]] = {}
_KB_LINK_TTL = 300.0


def _material_knowledge_base(material_id: str) -> str | None:
    """The knowledge base this material was indexed into (L1 inheritance).

    Read off content identity — the KB's ``file_hashes`` against the material's
    ``source_hash`` — never guessed from the filename. Cached briefly because
    the workspace payload is fetched on every reader navigation and each miss
    means walking the knowledge-base tree.
    """
    material = str(material_id or "").strip()
    if not material:
        return None
    now = time.time()
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.services.workspace.context import current_workspace_id

    key = (current_account_id(), current_workspace_id(), material)
    cached = _KB_LINK_CACHE.get(key)
    if cached is not None and now - cached[0] < _KB_LINK_TTL:
        return cached[1]
    try:
        from deeptutor.reading import kb_link

        resolved = kb_link.knowledge_base_for_material(material)
    except Exception:
        logger.debug("reading kb link failed for %s", material, exc_info=True)
        resolved = None
    _KB_LINK_CACHE[key] = (now, resolved)
    return resolved


def _workspace_payload(row: Any, *, navigation: bool = False) -> dict[str, Any]:
    """Hide tabs that are no longer assigned to a learning account."""
    payload = row.to_dict()
    assigned = _assigned_material_ids()
    if assigned is not None:
        payload["tabs"] = [
            tab
            for tab in payload.get("tabs", [])
            if tab.get("material", {}).get("material_id") in assigned
        ]
        if payload.get("active_material_id") not in assigned:
            payload["active_material_id"] = None
    # The composer shows "本书：<KB>" for the material the learner has open, so
    # the reader has to know which library that file belongs to. Same resolver
    # the turn uses (``deeptutor.reading.kb_link``), so the chip cannot claim a
    # book the turn did not actually mount.
    if navigation:
        # Import/open timestamps describe resources, not a saved learning task.
        # Resolve only allowed tabs, and skip expensive KB discovery in navigation.
        store = _store()
        timestamps = []
        for tab in payload.get("tabs", []):
            material = tab.get("material") or {}
            material_id = str(material.get("material_id") or "")
            if material.get("status") == "ready":
                try:
                    position = store.saved_position(
                        material_id, content_id=material.get("content_id")
                    )
                except ReadingError:
                    continue
                if position is not None:
                    timestamps.append(float(position.updated_at or 0))
        payload["last_studied_at"] = max(timestamps, default=0)
        return payload
    store = _store()

    for tab in payload.get("tabs", []) or []:
        material = tab.get("material")
        if isinstance(material, dict):
            mid = str(material.get("material_id") or "")
            material["knowledge_base"] = _material_knowledge_base(mid)
            if mid:
                try:
                    man = store.manifest(mid)
                    pmeta = dict(man.paper_meta or {})
                    material["material_kind"] = man.material_kind
                    material["classification_source"] = man.classification_source
                    material["is_retracted"] = bool(pmeta.get("is_retracted", False))
                    material["retraction_notice"] = str(pmeta.get("retraction_notice") or "")
                    material["integrity_status"] = str(
                        pmeta.get("integrity_status")
                        or ("retracted" if pmeta.get("is_retracted") else "unverified")
                    )
                    material["paper_meta"] = pmeta
                except Exception:  # noqa: BLE001
                    material.setdefault("material_kind", "general")
                    material.setdefault("classification_source", "auto")
                    material.setdefault("is_retracted", False)
    return payload


# === Models ===================================================================


class MaterialInfo(BaseModel):
    material_id: str
    filename: str
    unit: str
    unit_count: int
    mime: str = ""
    title: str = ""
    byte_size: int = 0
    char_count: int = 0
    created_at: float = 0.0
    has_raw_view: bool = False
    render_mode: Literal["text", "pdf", "epub", "video", "audio"] = "text"
    extractor: str = ""
    content_format: Literal["plain_text", "web_markdown"] = "plain_text"
    source_type: str = "upload"
    source_url: str = ""
    revision: int = 1
    annotation_count: int = 0
    #: Knowledge base indexed from this file (content-identity match); the
    #: reader shows it as the inherited book, and the turn mounts it.
    knowledge_base: str | None = None
    #: 1-indexed PDF pages detected locally as sparse scans or garbled formulas.
    needs_vision_ocr_pages: list[int] = Field(default_factory=list)
    scan_empty_pages: list[int] = Field(default_factory=list)
    garbled_text_pages: list[int] = Field(default_factory=list)
    formula_review_pages: list[int] = Field(default_factory=list)
    #: BUG-01: Expose academic paper classification and retraction/citation metadata.
    material_kind: Literal["general", "paper"] = "general"
    classification_source: Literal["auto", "user"] = "auto"
    paper_meta: dict[str, Any] = Field(default_factory=dict)


class MaterialDetail(MaterialInfo):
    outline: list[dict[str, Any]] = Field(default_factory=list)
    outline_text: str = ""
    unit_refs: list[dict[str, Any]] = Field(default_factory=list)
    page_labels: list[str] = Field(default_factory=list)
    uncalibrated_toc_count: int = 0
    can_refresh_text_toc: bool = False


class UnitText(BaseModel):
    locator: int
    unit: str
    text: str


class TextQuoteSelectorPayload(BaseModel):
    type: Literal["TextQuoteSelector"]
    exact: str = Field(min_length=1, max_length=2000)
    prefix: str = Field(default="", max_length=128)
    suffix: str = Field(default="", max_length=128)


class TextPositionSelectorPayload(BaseModel):
    type: Literal["TextPositionSelector"]
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> "TextPositionSelectorPayload":
        if self.end <= self.start:
            raise ValueError("selector end must be greater than start")
        if self.end - self.start > MAX_TEXT_SELECTOR_CHARS:
            raise ValueError(f"selector span must not exceed {MAX_TEXT_SELECTOR_CHARS} characters")
        return self


class AnnotationPayload(BaseModel):
    """An annotation as the reader sends it.

    ``rects`` are normalised to the unit box (0..1, origin top-left) by the
    client, because only the client knows the rendered geometry. They are still
    re-validated server-side — an inverted or out-of-range rectangle is ordered
    and clipped rather than trusted.
    """

    annotation_id: str = ""
    locator: int = Field(ge=1)
    kind: Literal["highlight", "underline", "note", "citation"] = "highlight"
    color: str = "yellow"
    quote: str = Field(default="", max_length=2000)
    note: str = ""
    rects: list[list[float]] = Field(default_factory=list)
    source_anchor: str = Field(default="", max_length=4096)
    selectors: list[TextQuoteSelectorPayload | TextPositionSelectorPayload] = Field(
        default_factory=list,
        max_length=2,
    )

    def to_annotation(self) -> Annotation:
        return Annotation.from_dict(
            {
                "annotation_id": self.annotation_id,
                "locator": self.locator,
                "kind": self.kind,
                "color": self.color if self.color in ANNOTATION_COLORS else "yellow",
                "quote": self.quote,
                "note": self.note,
                "rects": self.rects,
                "source_anchor": self.source_anchor,
                "selectors": [selector.model_dump() for selector in self.selectors],
                "author": "user",
            }
        )


class AnnotationInfo(BaseModel):
    annotation_id: str
    locator: int
    material_revision: int = 1
    resolution: Literal["resolved", "unresolved", "ambiguous"] = "resolved"
    kind: str
    color: str
    quote: str
    note: str
    rects: list[list[float]]
    source_anchor: str = ""
    selectors: list[dict[str, Any]] = Field(default_factory=list)
    author: str
    created_at: float
    updated_at: float


class PositionPayload(BaseModel):
    locator: int = Field(ge=1)
    source_anchor: str = Field(default="", max_length=4096)
    percentage: float | None = Field(default=None, ge=0.0, le=1.0)


class PositionInfo(PositionPayload):
    percentage: float = 0.0
    updated_at: float = 0.0


class BookmarkPayload(BaseModel):
    locator: int = Field(ge=1)
    label: str = Field(default="", max_length=200)
    source_anchor: str = Field(default="", max_length=4096)


class BookmarkInfo(BookmarkPayload):
    bookmark_id: str
    created_at: float = 0.0


class BookmarkList(BaseModel):
    bookmarks: list[BookmarkInfo]


class SupportedFormats(BaseModel):
    extensions: list[str]
    max_bytes: int
    raw_view_extensions: list[str]


class EpubPairingRequest(BaseModel):
    english_material_id: str
    chinese_material_id: str


class MaterialKnowledgeMount(BaseModel):
    knowledge_base: str = Field(min_length=1, max_length=256)


class MaterialKnowledgeMountResult(BaseModel):
    material_id: str
    document_id: str
    knowledge_base: str
    embedded: int
    reused: int
    mode: str


class MaterialEnsureRequest(BaseModel):
    """Citation identity as emitted by retrieval: KB, path inside it, sha256."""

    kb_name: str = Field(default="", max_length=300)
    document_key: str = Field(default="", max_length=2048)
    source_digest: str = Field(default="", max_length=64)
    title: str = Field(default="", max_length=512)


class MaterialEnsureResponse(BaseModel):
    available: bool
    material_id: str = ""
    reason: str = ""
    detail: str = ""
    reused: bool = False


class UrlImportRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=50)
    workspace_id: str = ""
    workspace_title: str = ""
    reuse: bool = True


class VideoStudyRequest(BaseModel):
    url: str = Field(min_length=1, max_length=4096)
    title: str = Field(default="", max_length=300)
    new_collection: bool = False


class ZimArticleImportRequest(BaseModel):
    kb_ref: str = Field(min_length=1, max_length=300)
    article_path: str = Field(min_length=1, max_length=2048)
    title: str = Field(default="", max_length=300)
    workspace_id: str = ""


class WorkspaceCreateRequest(BaseModel):
    request_id: uuid.UUID | None = None
    title: str = Field(default="Untitled collection", max_length=300)
    description: str = Field(default="", max_length=2000)
    color: str = Field(default="", max_length=32)
    material_ids: list[str] = Field(default_factory=list, max_length=100)


class WorkspaceUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=2000)
    color: str | None = Field(default=None, max_length=32)


class WorkspaceMaterialRequest(BaseModel):
    material_id: str
    make_active: bool = False


class WorkspaceReorderRequest(BaseModel):
    material_ids: list[str] = Field(min_length=1, max_length=100)


class ReadingSessionCreateRequest(BaseModel):
    title: str = Field(default="New reading conversation", max_length=100)
    active_material_id: str = ""


class ReadingSessionRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)


class ReadingSessionLinkRequest(BaseModel):
    target_session_id: str


class DuplicateFileQuery(BaseModel):
    filename: str = Field(default="", max_length=512)
    # sha256(bytes)[:16], computed by the browser with the store's algorithm.
    content_id: str = Field(default="", max_length=64)
    size_bytes: int = 0
    mime: str = Field(default="", max_length=128)


class DuplicateCheckRequest(BaseModel):
    files: list[DuplicateFileQuery] = Field(default_factory=list, max_length=50)
    urls: list[str] = Field(default_factory=list, max_length=50)


class OrganizeNotesRequest(BaseModel):
    material_ids: list[str] = Field(default_factory=list, max_length=100)


class NotebookCaptureRequest(OrganizeNotesRequest):
    notebook_ids: list[str] = Field(min_length=1, max_length=20)
    title: str = Field(default="", max_length=300)
    summary: str = Field(default="", max_length=1000)


# === Routes ===================================================================


@router.get("/search")
async def search_reading_content(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(default=6, ge=1, le=20),
) -> dict[str, Any]:
    """R73 P3-1: Full-text search across allowed reading materials (titles, headings, chunks/captions) for ⌘K."""
    needle = " ".join((q or "").split()).strip()
    if not needle:
        return {"hits": []}
    needle_low = needle.lower()
    store = _store()
    catalog = _catalog()

    def _run_search() -> list[dict[str, Any]]:
        from deeptutor.reading.fts_index import indexed_text_hits

        hits: list[dict[str, Any]] = []
        manifests = [m for m in store.list_materials() if _material_allowed(m.material_id)]
        if not manifests:
            return hits
        material_ids = [m.material_id for m in manifests]
        membership = catalog.collections_for_materials(material_ids)
        indexed = indexed_text_hits(store, needle, set(material_ids), limit=limit)
        total_chars_scanned = 0
        max_total_chars = 2_000_000
        for manifest in manifests:
            if len(hits) >= limit:
                break
            mid = manifest.material_id
            title = str(manifest.title or mid)
            cols = membership.get(mid) or []
            ws_id = (
                cols[0]["workspace_id"]
                if cols and isinstance(cols[0], dict) and cols[0].get("workspace_id")
                else ""
            )
            matched_snippet = ""
            matched_section = ""
            matched_page: int | None = None
            if needle_low in title.lower():
                matched_snippet = title
            else:
                # 1. Check outline headings (fast, O(headings))
                outline_entries: list[Any] = []
                try:
                    outline_entries = store.outline(mid)
                except Exception:
                    outline_entries = []
                for entry in outline_entries[:200]:
                    sec_title = str(getattr(entry, "title", "") or "")
                    if needle_low in sec_title.lower():
                        matched_section = sec_title
                        raw_loc = getattr(entry, "locator", None)
                        matched_page = int(raw_loc) if isinstance(raw_loc, int) else None
                        matched_snippet = sec_title
                        break

                # 2. Check user annotations / highlights if no outline hit
                if not matched_snippet:
                    try:
                        for ann in store.annotations(mid)[:200]:
                            note_text = f"{getattr(ann, 'quote', '') or ''} {getattr(ann, 'body', '') or ''}".strip()
                            idx = note_text.lower().find(needle_low)
                            if idx >= 0:
                                start = max(0, idx - 36)
                                end = min(len(note_text), idx + len(needle) + 84)
                                matched_snippet = " ".join(note_text[start:end].split())
                                raw_loc = getattr(ann, "locator", None)
                                matched_page = int(raw_loc) if isinstance(raw_loc, int) else None
                                break
                    except Exception:
                        pass

                # 3. Use the scoped whole-book index first. Retain the bounded
                # scan for partial terms and books without a ready index.
                if not matched_snippet and mid in indexed:
                    matched_page, matched_snippet = indexed[mid]
                if not matched_snippet and total_chars_scanned < max_total_chars:
                    try:
                        unit_scanned = 0
                        for locator, unit_text in store.iter_units(mid):
                            if unit_scanned >= 120 or total_chars_scanned >= max_total_chars:
                                break
                            unit_scanned += 1
                            text_str = str(unit_text or "")
                            total_chars_scanned += len(text_str)
                            idx = text_str.lower().find(needle_low)
                            if idx >= 0:
                                start = max(0, idx - 36)
                                end = min(len(text_str), idx + len(needle) + 84)
                                matched_snippet = " ".join(text_str[start:end].split())
                                matched_page = int(locator) if isinstance(locator, int) else None
                                break
                    except (OSError, ReadingError, UnicodeError):
                        logger.debug(
                            "Reading palette fallback skipped an unavailable source", exc_info=True
                        )
                if matched_page is not None and not matched_section:
                    for entry in outline_entries:
                        eloc = getattr(entry, "locator", None)
                        if isinstance(eloc, int):
                            if eloc > matched_page:
                                break
                            matched_section = str(getattr(entry, "title", "") or "")
            if matched_snippet:
                if ws_id:
                    href = (
                        f"/learning/reading/{quote(ws_id, safe='')}?material={quote(mid, safe='')}"
                    )
                elif matched_page is not None:
                    href = f"/learning/reading/materials?material={quote(mid, safe='')}"
                else:
                    href = f"/learning/reading/materials?search={quote(needle)}"
                if matched_page is not None:
                    href += f"&unit={matched_page}"
                hits.append(
                    {
                        "material_id": mid,
                        "title": title,
                        "section_title": matched_section,
                        "snippet": matched_snippet[:140],
                        "page": matched_page,
                        "href": href,
                    }
                )
        return hits

    hits = await asyncio.to_thread(_run_search)
    return {"hits": hits}


async def _library_material_payloads(catalog, store, rows):
    from deeptutor.services.session import get_sqlite_session_store

    if not rows:
        return []
    ids = [row.material_id for row in rows]
    sessions = await asyncio.to_thread(get_sqlite_session_store)
    reward_totals = await sessions.reading_quiz_reward_totals(ids)
    return await asyncio.to_thread(_enrich_materials, catalog, store, rows, ids, reward_totals)


def _enrich_materials(catalog, store, rows, ids, reward_totals):
    membership = catalog.collections_for_materials(ids)
    materials: list[dict[str, Any]] = []
    for row in rows:
        payload = row.to_dict()
        payload["collections"] = membership.get(row.material_id, [])
        size_bytes, unit_count = _content_facts(store, row)
        payload["size_bytes"] = size_bytes
        payload["unit_count"] = unit_count
        payload["quiz_stars"] = reward_totals.get(row.material_id, 0)
        try:
            manifest = store.manifest(row.material_id)
            pmeta = dict(manifest.paper_meta or {})
            payload["material_kind"] = manifest.material_kind
            payload["classification_source"] = manifest.classification_source
            payload["is_retracted"] = bool(pmeta.get("is_retracted", False))
            payload["retraction_notice"] = str(pmeta.get("retraction_notice") or "")
            payload["integrity_status"] = str(
                pmeta.get("integrity_status")
                or ("retracted" if pmeta.get("is_retracted") else "unverified")
            )
            payload["paper_meta"] = pmeta
        except Exception:  # noqa: BLE001
            payload.setdefault("material_kind", "general")
            payload.setdefault("classification_source", "auto")
            payload.setdefault("is_retracted", False)
            payload.setdefault("retraction_notice", "")
            payload.setdefault("integrity_status", "unverified")
        materials.append(payload)
    return materials


@router.get(
    "/library/materials",
    response_model=reading_responses.ListLibraryMaterialsResponse,
    response_model_exclude_unset=True,
)
async def list_library_materials(
    search: str = Query(default="", max_length=200),
    status: Literal["queued", "processing", "ready", "failed"] | None = None,
    library_filter: Literal["all", "unassigned", "processing", "failed"] = Query(
        default="all", alias="filter"
    ),
) -> dict[str, Any]:
    """Every material the owner has, with the collections holding each one.

    Membership travels with the row because the library view exists to answer
    "where is this used, and what did I upload that is used nowhere" — a
    question the client cannot ask one material at a time.
    """
    catalog = _catalog()
    store = _store()
    try:
        await asyncio.to_thread(_sync_all_account_unified_materials, store, catalog)
        for manifest in store.list_materials():
            if catalog.get_material(manifest.material_id) is None:
                catalog.register_manifest(manifest)
        rows = [
            row
            for row in catalog.list_materials(
                search=search, status=status, library_filter=library_filter
            )
            if _material_allowed(row.material_id)
        ]
        materials = await _library_material_payloads(catalog, store, rows)
        # Counts describe every material this account may see, not only the
        # filtered page and never revoked or unassigned learner material.
        assigned = _assigned_material_ids()
        return {
            "materials": materials,
            "counts": catalog.library_counts(None if assigned is None else sorted(assigned)),
        }
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/library/duplicate-check",
    response_model=reading_responses.DuplicateCheckResponse,
    response_model_exclude_unset=True,
)
def duplicate_check(payload: DuplicateCheckRequest) -> dict[str, Any]:
    """Say what the library already holds, before anything is uploaded.

    Identical bytes are answered from the content id the browser computed;
    a same-name-different-content upload is the genuinely ambiguous case and
    is reported separately so the client can ask instead of guessing.
    """
    catalog = _catalog()
    store = _store()

    def described(record: Any) -> dict[str, Any]:
        """The match, with the facts that let a user tell two copies apart."""
        payload_row = record.to_dict()
        size_bytes, unit_count = _content_facts(store, record)
        payload_row["size_bytes"] = size_bytes
        payload_row["unit_count"] = unit_count
        return payload_row

    try:
        matches: list[dict[str, Any]] = []
        for item in payload.files:
            kind = "same_content"
            record = catalog.find_material_by_content(item.content_id) if item.content_id else None
            if record is None and item.filename:
                record = catalog.find_ready_material_by_filename(item.filename, mime=item.mime)
                kind = "same_name"
            if record is None or not _material_allowed(record.material_id):
                continue
            matches.append(
                {
                    "query": {"filename": item.filename, "url": ""},
                    "kind": kind,
                    "material": described(record),
                    "collections": catalog.collections_for_material(record.material_id),
                }
            )
        for url in payload.urls:
            try:
                material_id = url_material_id(url)
            except Exception:  # noqa: BLE001 - a malformed URL is simply not a match
                continue
            video_id = youtube_video_id(url)
            record = (
                catalog.find_youtube_material(video_id, allowed_ids=_assigned_material_ids())
                if video_id
                else catalog.get_material(material_id)
            )
            if record is None or not _material_allowed(record.material_id):
                continue
            matches.append(
                {
                    "query": {"filename": "", "url": url},
                    "kind": "same_content",
                    "material": described(record),
                    "collections": catalog.collections_for_material(record.material_id),
                }
            )
        return {"matches": matches}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/video-study/lookup",
    response_model=reading_responses.LookupVideoStudyResponse,
    response_model_exclude_unset=True,
)
def lookup_video_study(video_id: str = Query(pattern=r"^[A-Za-z0-9_-]{11}$")):
    material = _ingestion().catalog.find_youtube_material(
        video_id, allowed_ids=_assigned_material_ids()
    )
    if material is not None:
        assert_learning_material(material.material_id)
    return {"saved": material is not None}


@router.post(
    "/video-study/open",
    response_model=reading_responses.OpenVideoStudyResponse,
    response_model_exclude_unset=True,
)
async def open_video_study(
    payload: VideoStudyRequest, background_tasks: BackgroundTasks
) -> dict[str, Any]:
    """Resume a single YouTube or Bilibili multi-P lesson within the caller's content workspace."""
    from deeptutor.reading.video_series import (
        bilibili_episode_id,
        bilibili_episode_url,
        bilibili_video_parts,
        playlist_id,
        remember_source_playlist,
    )
    from deeptutor.services.session import get_session_store

    try:
        bili = bilibili_video_parts(payload.url)
        bili_bvid = ""
        bili_part = 1
        if bili:
            bili_bvid, bili_part = bili
            video_id = bilibili_episode_id(bili_bvid, bili_part)
            source_kind = "bilibili"
            source_url = bilibili_episode_url(bili_bvid, bili_part)
            default_material_id = f"bili_{bili_bvid.lower()}_p{bili_part}"
        else:
            url = normalize_url(payload.url)
            video_id = youtube_video_id(url)
            source_kind = "youtube"
            source_url = ""
            default_material_id = url_material_id(url) if video_id else ""
        if not video_id:
            raise ReadingError("Choose a YouTube or Bilibili video to study.")
        service = _ingestion()
        allowed_ids = _assigned_material_ids()
        existing = service.catalog.find_youtube_material(
            video_id,
            allowed_ids=allowed_ids,
            material_id=default_material_id if source_kind == "bilibili" else "",
        )
        if existing is None or payload.new_collection:
            assert_learning_material("", upload=True)
        if existing is not None:
            assert_learning_material(existing.material_id)
        material, workspace, resumed = service.catalog.open_video_collection(
            video_id,
            default_material_id,
            payload.title.strip(),
            new_collection=payload.new_collection,
            allowed_ids=allowed_ids,
            source_kind=source_kind,
            source_url=source_url,
        )
        if existing is None or material.material_id != existing.material_id:
            record_personal_upload(material.material_id)
        if source_kind == "bilibili":
            # Ensure newly opened multi-P Bilibili sidecar episodes have a valid
            # ReadingStore manifest immediately (process_url intentionally rejects
            # retired Bilibili scraping, so sidecar episodes stay browser-driven).
            store = _store()
            try:
                await asyncio.to_thread(store.manifest, material.material_id)
            except MaterialNotFound:
                episode_title = material.title or f"{bili_bvid} P{bili_part}"
                await asyncio.to_thread(
                    store.ingest_units,
                    material.material_id,
                    filename=f"{bili_bvid}_p{bili_part}.url",
                    title=episode_title,
                    unit="segment",
                    units=[episode_title],
                    render_mode="video",
                    extractor="bilibili-no-subtitles",
                    source_type="url",
                    source_url=source_url,
                )
        source_playlist = playlist_id(payload.url) if source_kind == "youtube" else None
        if source_playlist:
            try:
                await asyncio.to_thread(
                    remember_source_playlist, _store(), video_id, source_playlist
                )
            except OSError:
                logger.warning("Could not save the course link for the opened lesson")
        if source_kind != "bilibili" and material.status.value == "queued":
            background_tasks.add_task(service.process_url, material.material_id, queued_only=True)
        session_id = ""
        if resumed:
            candidates = [
                row.session_id
                for row in service.catalog.list_sessions(workspace.workspace_id)
                if row.active_material_id == material.material_id
            ]
            if candidates:
                summaries = await get_session_store().get_session_summaries(candidates)
                if summaries:
                    latest = max(
                        summaries, key=lambda row: (row.get("updated_at") or 0, row["session_id"])
                    )
                    session_id = latest["session_id"]
        return {
            "workspace_id": workspace.workspace_id,
            "material_id": material.material_id,
            "resumed": resumed,
            "session_id": session_id,
        }
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/library/import-urls", status_code=202)
def import_urls(payload: UrlImportRequest, background_tasks: BackgroundTasks) -> dict[str, Any]:
    """Queue webpage or YouTube imports into a workspace."""
    try:
        assert_learning_material("", upload=True)
    except PermissionError as exc:
        raise _http_error(exc) from exc
    service = _ingestion()
    try:
        urls = [normalize_url(url) for url in payload.urls]
        materials = [service.queue_url(url, reuse=payload.reuse) for url in urls]
        for material in materials:
            record_personal_upload(material.material_id)
        workspace_id = payload.workspace_id.strip()
        if workspace_id:
            for material in materials:
                service.catalog.add_material(workspace_id, material.material_id)
            workspace = service.catalog.get_workspace(workspace_id)
        else:
            # Naming the collection after its first material is what keeps a
            # library from filling up with rows all called "Imported reading".
            workspace = service.catalog.create_workspace(
                payload.workspace_title
                or (materials[0].title if materials else "Reading collection"),
                [row.material_id for row in materials],
            )
        for material in materials:
            if material.status.value == "queued":
                background_tasks.add_task(service.process_url, material.material_id)
        return {
            "materials": [row.to_dict() for row in materials],
            "workspace": workspace.to_dict() if workspace else None,
        }
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/materials/{material_id}/retry", status_code=202)
def retry_import(material_id: str, background_tasks: BackgroundTasks) -> dict[str, Any]:
    service = _ingestion()
    try:
        assert_learning_material(material_id)
        material = service.catalog.get_material(material_id)
        if material is None:
            raise MaterialNotFound(f"material {material_id!r} not found")
        if material.source_kind.value == "bilibili":
            raise ReadingError(RETIRED_VIDEO_MESSAGE)
        service.catalog.update_material_status(material_id, "queued", progress=0)
        background_tasks.add_task(service.retry, material_id)
        return {"material": service.catalog.get_material(material_id).to_dict()}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/workspaces",
    response_model=reading_responses.ListWorkspacesResponse,
    response_model_exclude_unset=True,
)
async def list_workspaces(
    search: str = Query(default="", max_length=200),
    navigation: bool = False,
) -> dict[str, Any]:
    try:
        import asyncio

        def read():
            rows = _catalog().list_workspaces(search=search)
            return {"workspaces": [_workspace_payload(row, navigation=navigation) for row in rows]}

        return await asyncio.to_thread(read)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/workspaces/index")
def list_workspace_index() -> dict[str, Any]:
    """Just enough to *name* a collection: id and title.

    The sidebar groups reading conversations under their collection and
    refreshes on every stream end. ``/workspaces`` answers with each
    collection's whole tab list — every material, its cover, its unit
    count — none of which a group heading renders.

    Declared above ``/workspaces/{workspace_id}``: that route matches any
    single segment, so a literal path below it would never be reached.
    """
    try:
        return {
            "collections": [
                {"workspace_id": row.workspace_id, "title": row.title}
                for row in _catalog().list_workspaces()
            ]
        }
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/workspaces", status_code=201)
async def create_workspace(payload: WorkspaceCreateRequest) -> dict[str, Any]:
    try:
        _enforce_learning_materials(*payload.material_ids)
        workspace_id = None
        if payload.request_id is not None:
            from deeptutor.multi_user.context import current_account_id

            # Only retries of the same request and material selection address this collection.
            identity = json.dumps(
                [current_account_id(), payload.request_id.hex, payload.material_ids]
            )
            workspace_id = "rw_" + uuid.uuid5(uuid.NAMESPACE_URL, identity).hex
        await asyncio.to_thread(
            _sync_account_material_if_needed, _store(), _catalog(), *payload.material_ids
        )
        row = _catalog().create_workspace(
            payload.title,
            payload.material_ids,
            description=payload.description,
            color=payload.color,
            workspace_id=workspace_id,
            reuse_on_retry=workspace_id is not None,
        )
        return {"workspace": _workspace_payload(row)}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/workspaces/{workspace_id}",
    response_model=reading_responses.GetWorkspaceResponse,
    response_model_exclude_unset=True,
)
def get_workspace(workspace_id: str, study_video: str = "") -> dict[str, Any]:
    try:
        catalog = _catalog()
        row = catalog.get_workspace(workspace_id)
        if row is None:
            raise MaterialNotFound(f"reading workspace {workspace_id!r} not found")
        if study_video == "@active":
            study_video = row.active_material_id or ""
        if study_video and _material_allowed(study_video):
            if any(
                tab.material.material_id == study_video
                and tab.material.source_kind == SourceKind.YOUTUBE
                for tab in row.tabs
            ):
                catalog.note_video_visit(workspace_id, study_video)
        return {
            "workspace": _workspace_payload(row),
            "sessions": [session.to_dict() for session in catalog.list_sessions(workspace_id)],
        }
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/workspaces/{workspace_id}/ask-hint",
    response_model=reading_responses.GetWorkspaceAskHintResponse,
    response_model_exclude_unset=True,
)
async def get_workspace_ask_hint(
    workspace_id: str,
    session_id: str = "",
    locator: int | None = None,
    selection: str = "",
) -> dict[str, Any]:
    """One question the learner could ask about their current reading context."""
    from deeptutor.services.reading_hints import get_ask_hint

    try:
        return await get_ask_hint(workspace_id, session_id, locator, selection)
    except PermissionError as exc:
        raise _http_error(exc) from exc


@router.patch(
    "/workspaces/{workspace_id}",
    response_model=reading_responses.UpdateWorkspaceResponse,
    response_model_exclude_unset=True,
)
def update_workspace(workspace_id: str, payload: WorkspaceUpdateRequest) -> dict[str, Any]:
    try:
        row = _catalog().update_workspace(
            workspace_id,
            title=payload.title,
            description=payload.description,
            color=payload.color,
        )
        return {"workspace": _workspace_payload(row)}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.delete(
    "/workspaces/{workspace_id}",
    response_model=reading_responses.DeleteWorkspaceResponse,
    response_model_exclude_unset=True,
)
async def delete_workspace(workspace_id: str) -> dict[str, Any]:
    from deeptutor.services.session import get_session_store

    def _delete_ws():
        catalog = _catalog()
        sessions = catalog.list_sessions(workspace_id)
        if not catalog.delete_workspace(workspace_id):
            raise MaterialNotFound(f"reading workspace {workspace_id!r} not found")
        return sessions

    try:
        sessions = await asyncio.to_thread(_delete_ws)
        session_store = get_session_store()
        for session in sessions:
            await session_store.delete_session(session.session_id)
        return {"status": "ok", "workspace_id": workspace_id}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/workspaces/{workspace_id}/materials",
    response_model=reading_responses.AddWorkspaceMaterialResponse,
    response_model_exclude_unset=True,
)
async def add_workspace_material(
    workspace_id: str, payload: WorkspaceMaterialRequest
) -> dict[str, Any]:
    try:
        assert_learning_material(payload.material_id)
        await asyncio.to_thread(
            _sync_account_material_if_needed, _store(), _catalog(), payload.material_id
        )
        row = _catalog().add_material(
            workspace_id, payload.material_id, make_active=payload.make_active
        )
        return {"workspace": _workspace_payload(row)}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.put(
    "/workspaces/{workspace_id}/materials/order",
    response_model=reading_responses.ReorderWorkspaceMaterialsResponse,
    response_model_exclude_unset=True,
)
def reorder_workspace_materials(
    workspace_id: str, payload: WorkspaceReorderRequest
) -> dict[str, Any]:
    try:
        _enforce_learning_materials(*payload.material_ids)
        row = _catalog().reorder_materials(workspace_id, payload.material_ids)
        return {"workspace": _workspace_payload(row)}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.put(
    "/workspaces/{workspace_id}/materials/{material_id}/active",
    response_model=reading_responses.ActivateWorkspaceMaterialResponse,
    response_model_exclude_unset=True,
)
def activate_workspace_material(workspace_id: str, material_id: str) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        row = _catalog().set_active_material(workspace_id, material_id)
        return {"workspace": _workspace_payload(row)}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.delete(
    "/workspaces/{workspace_id}/materials/{material_id}",
    response_model=reading_responses.RemoveWorkspaceMaterialResponse,
    response_model_exclude_unset=True,
)
def remove_workspace_material(workspace_id: str, material_id: str) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        row = _catalog().remove_material(workspace_id, material_id)
        return {"workspace": _workspace_payload(row)}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/workspaces/{workspace_id}/sessions",
    response_model=reading_responses.ListReadingSessionsResponse,
    response_model_exclude_unset=True,
)
async def list_reading_sessions(workspace_id: str) -> dict[str, Any]:
    from deeptutor.services.session import get_session_store

    def _load_sessions_and_links() -> tuple[list[Any], dict[str, list[str]]]:
        catalog = _catalog()
        rows = catalog.list_sessions(workspace_id)
        links_by_session: dict[str, list[str]] = {}
        if rows:
            connect_fn = getattr(catalog, "_connect", None)
            if callable(connect_fn):
                with connect_fn() as conn:
                    link_rows = conn.execute(
                        """SELECT source_session_id, target_session_id
                           FROM reading_session_links
                           WHERE workspace_id = ?
                           ORDER BY created_at""",
                        (workspace_id,),
                    ).fetchall()
                for lrow in link_rows:
                    src = lrow["source_session_id"] if hasattr(lrow, "keys") else lrow[0]
                    tgt = lrow["target_session_id"] if hasattr(lrow, "keys") else lrow[1]
                    links_by_session.setdefault(str(src), []).append(str(tgt))
            else:
                for row in rows:
                    links_by_session[row.session_id] = catalog.list_session_links(
                        workspace_id, row.session_id
                    )
        return rows, links_by_session

    try:
        rows, links_by_session = await asyncio.to_thread(_load_sessions_and_links)
        # The catalog stores the title a conversation was attached with, which
        # is the placeholder every conversation starts life as: the real name
        # is written by the title model *after* that first turn finishes, into
        # the session store. Read it from there so the reader sees the same
        # name the sidebar does instead of a list of "New conversation".
        titles: dict[str, str] = {}
        try:
            summaries = await get_session_store().get_session_summaries(
                [row.session_id for row in rows]
            )
            titles = {
                str(summary.get("session_id") or summary.get("id") or ""): str(
                    summary.get("title") or ""
                )
                for summary in summaries
            }
        except Exception:
            logger.debug("reading sessions: live titles unavailable", exc_info=True)
        return {
            "sessions": [
                row.to_dict()
                | {
                    "title": titles.get(row.session_id) or row.title,
                    "linked_session_ids": links_by_session.get(row.session_id, []),
                }
                for row in rows
            ]
        }
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/workspaces/{workspace_id}/sessions", status_code=201)
async def create_reading_session(
    workspace_id: str, payload: ReadingSessionCreateRequest
) -> dict[str, Any]:
    from deeptutor.services.session import get_session_store

    def _validate_ws() -> tuple[Any, str | None]:
        catalog = _catalog()
        if payload.active_material_id:
            assert_learning_material(payload.active_material_id)
        workspace = catalog.get_workspace(workspace_id)
        if workspace is None:
            raise MaterialNotFound(f"reading workspace {workspace_id!r} not found")
        active_material_id = payload.active_material_id or workspace.active_material_id
        if active_material_id and active_material_id not in {
            tab.material.material_id for tab in workspace.tabs
        }:
            raise ReadingError("active material does not belong to this reading workspace")
        return catalog, active_material_id

    try:
        catalog, active_material_id = await asyncio.to_thread(_validate_ws)
        session_store = get_session_store()
        session = await session_store.create_session(title=payload.title)
        await session_store.update_session_preferences(
            session["id"],
            {
                "capability": "immersive_reading",
                "workspace_mode": WORKSPACE_MODE_READING,
                "session_kind": "immersive_reading",
                "reading_workspace_id": workspace_id,
                "reading_material_id": active_material_id or "",
            },
        )
        reading_session = await asyncio.to_thread(
            catalog.attach_session,
            workspace_id,
            session["id"],
            title=payload.title,
            active_material_id=active_material_id,
        )
        return {"session": reading_session.to_dict()}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.patch("/workspaces/{workspace_id}/sessions/{session_id}")
async def rename_reading_session(
    workspace_id: str, session_id: str, payload: ReadingSessionRenameRequest
) -> dict[str, Any]:
    from deeptutor.services.session import get_session_store

    try:
        row = await asyncio.to_thread(
            _catalog().rename_session, workspace_id, session_id, payload.title
        )
        await get_session_store().update_session_title(session_id, payload.title)
        return {"session": row.to_dict()}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.delete(
    "/workspaces/{workspace_id}/sessions/{session_id}",
    response_model=reading_responses.DeleteReadingSessionResponse,
    response_model_exclude_unset=True,
)
async def delete_reading_session(workspace_id: str, session_id: str) -> dict[str, Any]:
    from deeptutor.services.session import get_session_store

    def _detach() -> None:
        if not _catalog().detach_session(workspace_id, session_id):
            raise MaterialNotFound("reading session not found")

    try:
        await asyncio.to_thread(_detach)
        await get_session_store().delete_session(session_id)
        return {"status": "ok", "session_id": session_id}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/workspaces/{workspace_id}/sessions/{session_id}/links",
    response_model=reading_responses.LinkReadingSessionResponse,
    response_model_exclude_unset=True,
)
def link_reading_session(
    workspace_id: str, session_id: str, payload: ReadingSessionLinkRequest
) -> dict[str, Any]:
    try:
        catalog = _catalog()
        catalog.link_session(workspace_id, session_id, payload.target_session_id)
        return {
            "session_id": session_id,
            "linked_session_ids": catalog.list_session_links(workspace_id, session_id),
        }
    except Exception as exc:
        raise _http_error(exc) from exc


@router.delete(
    "/workspaces/{workspace_id}/sessions/{session_id}/links/{target_session_id}",
    response_model=reading_responses.UnlinkReadingSessionResponse,
    response_model_exclude_unset=True,
)
def unlink_reading_session(
    workspace_id: str, session_id: str, target_session_id: str
) -> dict[str, Any]:
    try:
        catalog = _catalog()
        catalog.unlink_session(workspace_id, session_id, target_session_id)
        return {
            "session_id": session_id,
            "linked_session_ids": catalog.list_session_links(workspace_id, session_id),
        }
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/workspaces/{workspace_id}/notes/organize",
    response_model=reading_responses.OrganizeReadingNotesResponse,
    response_model_exclude_unset=True,
)
async def organize_reading_notes(
    workspace_id: str, payload: OrganizeNotesRequest
) -> dict[str, Any]:
    try:
        _enforce_learning_materials(*payload.material_ids)
        catalog = _catalog()
        notes = await asyncio.to_thread(
            organize_workspace_notes,
            workspace_id,
            material_ids=payload.material_ids,
            catalog=catalog,
            reading_store=ReadingStore(catalog.root),
        )
        return {"notes": notes.to_dict()}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/workspaces/{workspace_id}/notebook",
    response_model=reading_responses.CaptureReadingToNotebookResponse,
    response_model_exclude_unset=True,
)
async def capture_reading_to_notebook(
    workspace_id: str, payload: NotebookCaptureRequest
) -> dict[str, Any]:
    try:
        _enforce_learning_materials(*payload.material_ids)
        catalog = _catalog()
        result = await asyncio.to_thread(
            send_workspace_to_notebook,
            workspace_id,
            payload.notebook_ids,
            material_ids=payload.material_ids,
            title=payload.title,
            summary=payload.summary,
            catalog=catalog,
            reading_store=ReadingStore(catalog.root),
        )
        return {"success": True, **result}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/supported-formats", response_model=SupportedFormats)
def supported_formats() -> SupportedFormats:
    """What the reader accepts — the single source of truth for the file picker."""
    from deeptutor.reading.extract import RAW_VIEW_EXTENSIONS
    from deeptutor.utils.document_extractor import SUPPORTED_DOC_EXTENSIONS

    return SupportedFormats(
        extensions=sorted(set(SUPPORTED_DOC_EXTENSIONS) | _MEDIA_EXTENSIONS),
        max_bytes=MAX_MATERIAL_BYTES,
        raw_view_extensions=sorted(set(RAW_VIEW_EXTENSIONS) | _MEDIA_EXTENSIONS),
    )


@router.get("/materials", response_model=list[MaterialInfo])
async def list_materials() -> list[MaterialInfo]:
    store = _store()
    try:

        def _load_all() -> list[MaterialInfo]:
            _sync_all_account_unified_materials(store, _catalog())
            return [
                _info(store, manifest)
                for manifest in store.list_materials()
                if _material_allowed(manifest.material_id)
            ]

        return await asyncio.to_thread(_load_all)
    except Exception as exc:
        raise _http_error(exc) from exc


_IMAGE_UPLOAD_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
_MAX_IMAGE_BUNDLE_PAGES = 30
_MAX_IMAGE_BUNDLE_PIXELS = 64_000_000
_IMAGE_BUNDLE_MAX_EDGE = 2200


def _bundle_image_uploads_to_pdf(image_paths: list[Path], out_pdf: Path) -> Path:
    """Convert one or more uploaded exam/document photos into a single multi-page PDF."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    if not image_paths:
        raise HTTPException(status_code=400, detail="No image files supplied.")
    if len(image_paths) > _MAX_IMAGE_BUNDLE_PAGES:
        raise HTTPException(
            status_code=400,
            detail=f"At most {_MAX_IMAGE_BUNDLE_PAGES} photos can be bundled into one document.",
        )

    pages: list[Any] = []
    try:
        for img_path in image_paths:
            try:
                with Image.open(img_path) as raw_img:
                    width, height = raw_img.size
                    if width <= 0 or height <= 0 or width * height > _MAX_IMAGE_BUNDLE_PIXELS:
                        raise HTTPException(
                            status_code=400,
                            detail=f"{img_path.name} exceeds allowed image dimensions.",
                        )
                    oriented = ImageOps.exif_transpose(raw_img)
                    has_alpha = oriented.mode in {"RGBA", "LA"} or (
                        oriented.mode == "P" and "transparency" in oriented.info
                    )
                    if has_alpha:
                        rgba = oriented.convert("RGBA")
                        rgb = Image.new("RGB", rgba.size, (255, 255, 255))
                        rgb.paste(rgba, mask=rgba.split()[-1])
                        rgba.close()
                    else:
                        rgb = oriented.convert("RGB")
                    if oriented is not raw_img:
                        oriented.close()
            except HTTPException:
                raise
            except (UnidentifiedImageError, OSError, ValueError) as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"{img_path.name} is not a valid image file.",
                ) from exc

            w, h = rgb.size
            longest = max(w, h)
            if longest > _IMAGE_BUNDLE_MAX_EDGE:
                scale = _IMAGE_BUNDLE_MAX_EDGE / float(longest)
                resized = rgb.resize(
                    (max(1, round(w * scale)), max(1, round(h * scale))),
                    Image.Resampling.LANCZOS,
                )
                rgb.close()
                rgb = resized
            pages.append(rgb)

        pages[0].save(
            out_pdf,
            "PDF",
            resolution=150.0,
            save_all=True,
            append_images=pages[1:],
        )
    finally:
        for page in pages:
            try:
                page.close()
            except Exception:
                pass
    return out_pdf


@router.post("/materials", response_model=MaterialDetail)
async def upload_material(
    background_tasks: BackgroundTasks,
    file: UploadFile | None = File(default=None),  # noqa: B008
    reuse: bool = Query(default=True),
    material_kind: Literal["auto", "general", "paper", "textbook"] | None = Query(default=None),
    material_kind_form: Literal["auto", "general", "paper", "textbook"] | None = Form(
        default=None, alias="material_kind"
    ),
    files: list[UploadFile] | None = File(default=None),  # noqa: B008
) -> MaterialDetail:
    """Ingest an uploaded document (or single/multi-page exam photos) and return it ready to read.

    The upload is streamed to a temp file with a running size check, so an
    oversized file is rejected before it is fully buffered rather than after.

    Audio and video answer as soon as the file is stored and transcription is
    queued, the same shape as a URL import. Holding the request open for the
    length of a lecture meant no progress could reach the client, the browser
    or a proxy could time the upload out after the transcription had already
    been paid for, and nothing was left on disk to retry from.
    """
    try:
        assert_learning_material("", upload=True)
    except PermissionError as exc:
        raise _http_error(exc) from exc

    uploads: list[UploadFile] = []
    if isinstance(file, UploadFile):
        uploads.append(file)
    elif file is not None and hasattr(file, "read") and hasattr(file, "filename"):
        uploads.append(file)
    if isinstance(files, list):
        uploads.extend(f for f in files if f is not None and hasattr(f, "read"))
    if not uploads:
        raise HTTPException(status_code=400, detail="No file was uploaded.")

    filenames = [(u.filename or "").strip() for u in uploads]
    if any(not name for name in filenames):
        raise HTTPException(status_code=400, detail="The upload has no filename.")

    is_image_upload = all(
        Path(name).suffix.lower() in _IMAGE_UPLOAD_EXTENSIONS for name in filenames
    )
    if len(uploads) > 1 and not is_image_upload:
        raise HTTPException(
            status_code=400,
            detail="Multi-file upload only supports image files (.jpg, .jpeg, .png, .webp).",
        )
    if is_image_upload and len(uploads) > _MAX_IMAGE_BUNDLE_PAGES:
        raise HTTPException(
            status_code=400,
            detail=f"At most {_MAX_IMAGE_BUNDLE_PAGES} photos can be uploaded together.",
        )

    filename = filenames[0]
    if filename.lower().endswith(".epub.zip"):
        filename = filename[: -len(".zip")]

    digest = hashlib.sha256() if current_learning_policy() is not None else None
    tmp_dir = Path(tempfile.mkdtemp(prefix="dt-reading-"))
    tmp_path = tmp_dir / Path(filename).name
    written = 0
    try:
        saved_paths: list[Path] = []
        for idx, upload in enumerate(uploads):
            target_name = Path(filenames[idx]).name
            dest = tmp_path if len(uploads) == 1 else tmp_dir / f"{idx:03d}_{target_name}"
            file_written = 0
            with dest.open("wb") as sink:
                while chunk := await upload.read(_UPLOAD_CHUNK):
                    written += len(chunk)
                    file_written += len(chunk)
                    if written > MAX_MATERIAL_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail=(
                                f"{filenames[idx]} exceeds the "
                                f"{MAX_MATERIAL_BYTES // (1024 * 1024)} MB limit."
                            ),
                        )
                    sink.write(chunk)
                    if digest is not None and not is_image_upload:
                        digest.update(chunk)
            if file_written == 0:
                raise HTTPException(status_code=400, detail=f"{filenames[idx]} is empty.")
            saved_paths.append(dest)

        if is_image_upload:
            stem = Path(filename).stem or "exam-photos"
            filename = f"{stem}.pdf"
            bundled_pdf = tmp_dir / Path(filename).name
            await asyncio.to_thread(_bundle_image_uploads_to_pdf, saved_paths, bundled_pdf)
            tmp_path = bundled_pdf
            if digest is not None:
                with tmp_path.open("rb") as pdf_fh:
                    while pdf_chunk := pdf_fh.read(_UPLOAD_CHUNK):
                        digest.update(pdf_chunk)

        store = _store()
        if digest is not None:
            # Match ReadingStore's content ID before ingestion can update metadata
            # or replace a protected copy during a repair.
            mid = digest.hexdigest()[:16]
            if assigned_reading_content(mid):
                assert_learning_material(mid)
                existing = store.manifest(mid)
                if reuse:
                    return await _detail_off_loop(store, existing)
                return await _separate_upload(store, _catalog(), existing, background_tasks)
        if Path(filename).suffix.lower() in _MEDIA_EXTENSIONS:
            service = ReadingIngestionService(store, _catalog())
            # Keep the source playable immediately. The learner chooses local
            # transcription or imports subtitles before any audio leaves the device.
            record = await service.queue_media(
                tmp_path, filename=filename, defer_transcription=True
            )
            record_personal_upload(record.material_id)
            try:
                from deeptutor.services.settings.beta_telemetry import record_beta_event

                await asyncio.to_thread(
                    record_beta_event,
                    "first_material_imported",
                    status_code="ok",
                    meta={"surface": "reading_media"},
                )
            except Exception:  # noqa: BLE001
                logger.debug("Beta telemetry first_material_imported skipped", exc_info=True)
            return await _detail_off_loop(store, store.manifest(record.material_id))
        else:
            # Parsing a document walks an entire EPUB spine or every PDF page;
            # run it in a worker thread so the loop keeps serving requests.
            raw_kind = material_kind_form or material_kind
            explicit_kind: Literal["general", "paper"] | None = (
                "paper"
                if raw_kind == "paper"
                else ("general" if raw_kind in {"general", "textbook"} else None)
            )
            explicit_source: Literal["auto", "user"] | None = (
                "user" if explicit_kind is not None else None
            )
            from deeptutor.services.doc_hub.ingest import IR_INPUT_EXTENSIONS
            from deeptutor.services.doc_hub.unified_book import unified_book_ingest
            from deeptutor.services.workspace.context import current_workspace_id

            suffix = Path(filename).suffix.lower()
            if reuse and suffix in IR_INPUT_EXTENSIONS:
                result = await unified_book_ingest(
                    tmp_path,
                    filename=filename,
                    reuse=True,
                    reading_store=store,
                    material_kind=explicit_kind,
                    classification_source=explicit_source,
                    global_reading=not current_workspace_id(),
                )
                try:
                    from deeptutor.services.settings.beta_telemetry import record_beta_event

                    await asyncio.to_thread(
                        record_beta_event,
                        "first_material_imported",
                        status_code="ok",
                        meta={"surface": "reading"},
                    )
                except Exception:  # noqa: BLE001
                    logger.debug("Beta telemetry first_material_imported skipped", exc_info=True)
                record_personal_upload(result.material_id)
                _schedule_media_captions(background_tasks, store, result.material_id)
                return await _detail_off_loop(store, store.manifest(result.material_id))

            manifest = await asyncio.to_thread(
                store.ingest,
                tmp_path,
                filename=filename,
                material_kind=explicit_kind,
                classification_source=explicit_source,
            )
            try:
                from deeptutor.services.settings.beta_telemetry import record_beta_event

                await asyncio.to_thread(
                    record_beta_event,
                    "first_material_imported",
                    status_code="ok",
                    meta={"surface": "reading"},
                )
            except Exception:  # noqa: BLE001
                logger.debug("Beta telemetry first_material_imported skipped", exc_info=True)
            catalog = _catalog()
            if reuse or catalog.get_material(manifest.material_id) is None:
                catalog.register_manifest(manifest)
                record_personal_upload(manifest.material_id)
                _schedule_media_captions(background_tasks, store, manifest.material_id)
                return await _detail_off_loop(store, manifest)
            return await _separate_upload(store, catalog, manifest, background_tasks)
    except HTTPException:
        raise
    except Exception as exc:
        raise _http_error(exc) from exc
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@router.post(
    "/materials/{material_id}/knowledge-bases", response_model=MaterialKnowledgeMountResult
)
async def mount_material_in_knowledge_base(
    material_id: str, payload: MaterialKnowledgeMount
) -> MaterialKnowledgeMountResult:
    from deeptutor.api.routers.knowledge.shared import (
        _assert_kb_writable_or_409,
        _load_kb_entry_or_404,
        _writable_kb,
    )
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.doc_hub.ingest import mount_reading_document

    def _prepare_mount() -> tuple[ReadingStore, Path, set[str] | None]:
        _enforce_learning_materials(material_id)
        manager, kb, _ = _writable_kb(payload.knowledge_base)
        entry = _load_kb_entry_or_404(manager, kb)
        _assert_kb_writable_or_409(kb, entry)
        return _store(), manager.get_knowledge_base_path(kb), assigned_reading_material_ids()

    store, kb_path, allowed_doc_ids = await asyncio.to_thread(_prepare_mount)
    try:
        result = await mount_reading_document(
            store,
            material_id,
            kb_path,
            allowed_doc_ids=allowed_doc_ids,
        )
        return MaterialKnowledgeMountResult(**result)
    except (FileNotFoundError, KeyError) as exc:
        raise HTTPException(404, "Reading source is unavailable") from exc
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/materials/ensure", response_model=MaterialEnsureResponse)
async def ensure_material(
    payload: MaterialEnsureRequest,
    background_tasks: BackgroundTasks,
) -> MaterialEnsureResponse:
    """Register the reading material behind a retrieval citation.

    A book that was indexed into a knowledge base but never opened in the
    reader has no ``reading_materials`` row, so workspace creation rejects its
    id even though the bytes are available. This resolves the cited KB file,
    verifies the digest and runs the same ingest/register path an upload does,
    so the caller can then create the workspace on first click. When the source
    genuinely cannot be read, the response names *why* (missing file, stale
    index, no text layer) instead of collapsing into one generic failure.
    """
    from deeptutor.reading.kb_import import MaterialUnavailable, ensure_reading_material

    try:
        result = await asyncio.to_thread(
            ensure_reading_material,
            kb_name=payload.kb_name,
            document_key=payload.document_key,
            source_digest=payload.source_digest,
            title=payload.title,
        )
        return MaterialEnsureResponse(**result)
    except MaterialUnavailable as exc:
        logger.info(
            "reading material ensure unavailable: reason=%s detail=%s",
            exc.reason,
            exc.detail,
        )
        return MaterialEnsureResponse(available=False, reason=exc.reason, detail=exc.detail)
    except Exception as exc:  # noqa: BLE001 - the client needs a reason, not a 500
        logger.warning("reading material ensure failed", exc_info=True)
        return MaterialEnsureResponse(available=False, reason="ingest_failed", detail=str(exc))


@router.get(
    "/materials/{material_id}/search",
    response_model=reading_responses.SearchSingleMaterialResponse,
    response_model_exclude_unset=True,
)
async def search_single_material(
    material_id: str,
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    """R83 B2: Full-document in-reader Ctrl+F search across all pages of one material.

    Scans every unit (no 120-page global truncation), returns multiple hits per
    page with short snippets, and honestly reports how many pages lack a text
    layer so scanned PDFs never fail silently with 0/0.
    """
    try:
        assert_learning_material(material_id)
    except Exception as exc:
        raise _http_error(exc) from exc
    needle = " ".join((q or "").split()).strip()
    if not needle:
        return {
            "query": "",
            "total_hits": 0,
            "truncated": False,
            "empty_text_pages_count": 0,
            "unit_count": 0,
            "hits": [],
        }
    store = _store()

    def _scan() -> dict[str, Any]:
        from deeptutor.reading.fts_index import bilingual_stem_fallback_queries

        manifest = store.manifest(material_id)
        hits: list[dict[str, Any]] = []
        total_hits = 0
        empty_pages = 0
        cached_units: list[tuple[int, str]] = []

        def _collect_matches(
            units: list[tuple[int, str]],
            term: str,
            seen_positions: set[tuple[int, int]],
        ) -> None:
            nonlocal total_hits
            term_low = term.lower()
            term_len = len(term)
            for loc, text_str in units:
                low = text_str.lower()
                pos = 0
                page_match_idx = 0
                while True:
                    idx = low.find(term_low, pos)
                    if idx < 0:
                        break
                    key = (loc, idx)
                    if key not in seen_positions:
                        seen_positions.add(key)
                        total_hits += 1
                        if len(hits) < limit:
                            start = max(0, idx - 32)
                            end = min(len(text_str), idx + term_len + 64)
                            snippet = " ".join(text_str[start:end].split())
                            hits.append(
                                {
                                    "locator": loc,
                                    "match_index": page_match_idx,
                                    "match_text": text_str[idx : idx + term_len],
                                    "snippet": snippet,
                                }
                            )
                    page_match_idx += 1
                    pos = idx + max(1, term_len)

        seen_positions: set[tuple[int, int]] = set()
        for locator, unit_text in store.iter_units(material_id):
            text_str = str(unit_text or "")
            non_space = "".join(text_str.split())
            if len(non_space) < 20:
                empty_pages += 1
            if not text_str:
                continue
            cached_units.append((int(locator), text_str))

        _collect_matches(cached_units, needle, seen_positions)
        if total_hits == 0:
            for alt_needle in bilingual_stem_fallback_queries(needle):
                _collect_matches(cached_units, alt_needle, seen_positions)
                if total_hits > 0:
                    break
        return {
            "query": needle,
            "total_hits": total_hits,
            "truncated": total_hits > len(hits),
            "empty_text_pages_count": empty_pages,
            "unit_count": int(manifest.unit_count),
            "hits": hits,
        }

    try:
        return await asyncio.to_thread(_scan)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}", response_model=MaterialDetail)
async def get_material(material_id: str) -> MaterialDetail:
    store = _store()
    try:
        assert_learning_material(material_id)
        await asyncio.to_thread(_sync_account_material_if_needed, store, _catalog(), material_id)
        return await _detail_off_loop(store, store.manifest(material_id))
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/epub-pairing-candidates",
    response_model=reading_responses.EpubPairingCandidatesResponse,
    response_model_exclude_unset=True,
)
async def epub_pairing_candidates(material_id: str) -> list[dict[str, Any]]:
    from deeptutor.reading.epub_bilingual import recommend_epub_candidates

    try:
        assert_learning_material(material_id)
        return await asyncio.to_thread(recommend_epub_candidates, _store(), material_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/epub-pairings")
def epub_pairings() -> list[dict[str, Any]]:
    from deeptutor.reading.epub_bilingual import list_epub_pairings

    return list_epub_pairings(_store())


@router.post("/epub-pairings")
async def create_epub_pairing(payload: EpubPairingRequest) -> dict[str, Any]:
    from deeptutor.reading.epub_bilingual import create_epub_pairing

    try:
        _enforce_learning_materials(payload.english_material_id, payload.chinese_material_id)
        pairing = await asyncio.to_thread(
            create_epub_pairing,
            _store(),
            payload.english_material_id,
            payload.chinese_material_id,
        )
        return {"pairing": pairing}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.delete(
    "/epub-pairings/{pairing_id}",
    response_model=reading_responses.RemoveEpubPairingResponse,
    response_model_exclude_unset=True,
)
async def remove_epub_pairing(pairing_id: str) -> dict[str, Any]:
    from deeptutor.reading.epub_bilingual import delete_epub_pairing

    try:
        removed = await asyncio.to_thread(delete_epub_pairing, _store(), pairing_id)
    except Exception as exc:
        raise _http_error(exc) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="EPUB pairing not found")
    return {"status": "ok", "pairing_id": pairing_id}


@router.delete(
    "/materials/{material_id}",
    response_model=reading_responses.DeleteMaterialResponse,
    response_model_exclude_unset=True,
)
def delete_material(material_id: str) -> dict[str, Any]:
    store = _store()
    catalog = _catalog()
    try:
        from deeptutor.video_learning.workbench.transcript_store import delete_transcript_cues

        with store._locked(material_id):
            record = catalog.get_material(material_id)
            removed_from = catalog.collections_for_material(material_id) if record else []
            shared = record is not None and (
                catalog.count_materials_for_content(record.content_id) > 1
                or (
                    record.content_id != material_id and assigned_reading_content(record.content_id)
                )
            )
            assert_learning_material_mutation(material_id, state_only=shared)
            if shared and record is not None:
                # Only the logical material and its personal state belong to this upload.
                store.delete_material_state(material_id, content_id=record.content_id)
                store._delete_fts_material(material_id)
                removed = catalog.delete_material(material_id)
            else:
                with store.staged_delete(material_id) as staged:
                    if staged:
                        catalog.delete_material(material_id)
                removed = staged or bool(record and catalog.delete_material(material_id))
            if removed:
                delete_transcript_cues(store.root, material_id)
                forget_personal_upload(material_id)
    except Exception as exc:
        raise _http_error(exc) from exc
    if not removed:
        raise HTTPException(status_code=404, detail=f"material {material_id!r} not found")
    return {
        "status": "ok",
        "deleted": True,
        "material_id": material_id,
        "removed_from": removed_from,
    }


class LocalTranscriptionRequest(BaseModel):
    base_revision: int = Field(ge=1)
    language: Literal["zh", "en", "auto"] = "zh"


class TimedSubtitleRequest(BaseModel):
    base_revision: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=2 * 1024 * 1024)


@router.get(
    "/materials/{material_id}/local-transcription",
    response_model=reading_responses.LocalTranscriptionStatusResponse,
    response_model_exclude_unset=True,
)
async def local_transcription_status(material_id: str):
    from deeptutor.reading.media_jobs import MediaJobService

    try:
        assert_learning_material(material_id)
        return await asyncio.to_thread(MediaJobService(_store()).status, material_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/materials/{material_id}/local-transcription", status_code=202)
async def start_local_transcription(material_id: str, body: LocalTranscriptionRequest):
    from deeptutor.reading.media_jobs import MediaJobService

    try:
        assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(
            MediaJobService(_store()).start, material_id, **body.model_dump()
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/local-transcription/{job_id}/cancel",
    response_model=reading_responses.CancelLocalTranscriptionResponse,
    response_model_exclude_unset=True,
)
async def cancel_local_transcription(material_id: str, job_id: str):
    from deeptutor.reading.media_jobs import MediaJobService

    try:
        assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(MediaJobService(_store()).cancel, material_id, job_id=job_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.put(
    "/materials/{material_id}/timed-subtitles",
    response_model=reading_responses.ImportTimedSubtitlesResponse,
    response_model_exclude_unset=True,
)
async def import_timed_subtitles(material_id: str, body: TimedSubtitleRequest):
    from deeptutor.reading.media_jobs import MediaJobService

    try:
        assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(
            MediaJobService(_store()).import_captions, material_id, **body.model_dump()
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/materials/{material_id}/cloud-transcribe")
async def cloud_transcribe_material(
    material_id: str,
    file: UploadFile = File(...),
    base_revision: int = Form(...),
    language: str | None = Form(default=None),
):
    """V2-P0 T-13: Cloud STT returning real provider timestamps (eliminates fake 6s VTT)."""
    from deeptutor.reading.media_jobs import MediaJobService
    from deeptutor.services.voice import VoiceProviderError, transcribe_audio_cues

    max_audio_bytes = 25 * 1024 * 1024
    try:
        assert_learning_material_mutation(material_id)
        audio = await file.read(max_audio_bytes + 1)
        if not audio:
            raise HTTPException(status_code=400, detail="Empty audio upload.")
        if len(audio) > max_audio_bytes:
            raise HTTPException(status_code=413, detail="Audio exceeds the 25 MB limit.")
        lang = None if not language or language == "auto" else language
        raw_cues = await transcribe_audio_cues(
            audio,
            filename=file.filename or "audio.webm",
            content_type=file.content_type or "application/octet-stream",
            language=lang,
        )
        cues: list[dict[str, Any]] = []
        timed = False
        cursor = 0.0
        for cue in raw_cues or []:
            text_val = str(getattr(cue, "text", "") or "").strip()
            if not text_val:
                continue
            s_raw = getattr(cue, "start_seconds", None)
            e_raw = getattr(cue, "end_seconds", None)
            if s_raw is not None and e_raw is not None and float(e_raw) > float(s_raw):
                timed = True
                start_s = max(0.0, float(s_raw))
                end_s = max(start_s + 0.25, float(e_raw))
                cues.append({"start": start_s, "end": end_s, "text": text_val})
                cursor = max(cursor, end_s)
            else:
                # Untimed provider fallback: split into readable sentences with proportional duration
                sentences = [
                    p.strip() for p in re.split(r"(?<=[。！？.!?])\s*|\n+", text_val) if p.strip()
                ] or [text_val]
                for sent in sentences:
                    dur = max(2.0, min(12.0, len(sent) / 6.0))
                    cues.append(
                        {"start": round(cursor, 2), "end": round(cursor + dur, 2), "text": sent}
                    )
                    cursor += dur
        if not cues:
            raise HTTPException(status_code=422, detail="video_no_speech")
        applied = await asyncio.to_thread(
            MediaJobService(_store()).apply,
            material_id,
            cues,
            int(base_revision),
            "cloud-stt",
            language=lang,
        )
        return {
            "revision": applied["revision"],
            "segments": applied["segments"],
            "engine": "cloud-stt",
            "timed": timed,
        }
    except HTTPException:
        raise
    except VoiceProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise _http_error(exc) from exc


class KeyframeExtractRequest(BaseModel):
    max_slides: int = Field(default=20, ge=1, le=40)


class KeyframeCaptureRequest(BaseModel):
    seconds: float = Field(ge=0.0, le=14400.0)
    base64_data: str = Field(min_length=16, max_length=9 * 1024 * 1024)
    locator: int | None = Field(default=None, ge=1)
    caption: str = Field(default="", max_length=240)


class KeyframePatchRequest(BaseModel):
    pinned: bool | None = None
    deleted: bool | None = None
    merge_into_id: str | None = Field(default=None, max_length=64)
    caption: str | None = Field(default=None, max_length=240)
    ocr_text: str | None = Field(default=None, max_length=4000)
    archived: bool | None = None
    card_linked: bool | None = None


@router.get(
    "/materials/{material_id}/keyframes",
    response_model=reading_responses.GetMaterialKeyframesResponse,
    response_model_exclude_unset=True,
)
async def get_material_keyframes(material_id: str):
    from deeptutor.reading.video_keyframes import list_video_keyframes

    try:
        assert_learning_material(material_id)
        return await asyncio.to_thread(list_video_keyframes, _store(), material_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/keyframes/extract",
    response_model=reading_responses.ExtractMaterialKeyframesResponse,
    response_model_exclude_unset=True,
)
async def extract_material_keyframes(
    material_id: str,
    body: KeyframeExtractRequest | None = None,
):
    from deeptutor.reading.video_keyframes import extract_video_keyframes

    try:
        assert_learning_material_mutation(material_id)
        limit = body.max_slides if body else 20
        return await asyncio.to_thread(
            extract_video_keyframes,
            _store(),
            material_id,
            max_slides=limit,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/keyframes/capture",
    response_model=reading_responses.CaptureMaterialKeyframeResponse,
    response_model_exclude_unset=True,
)
async def capture_material_keyframe(material_id: str, body: KeyframeCaptureRequest):
    from deeptutor.reading.video_keyframes import save_captured_keyframe

    try:
        assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(
            save_captured_keyframe,
            _store(),
            material_id,
            seconds=body.seconds,
            base64_data=body.base64_data,
            locator=body.locator,
            caption=body.caption,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/keyframes/auto-capture",
    response_model=reading_responses.AutoCaptureMaterialKeyframeResponse,
    response_model_exclude_unset=True,
)
async def auto_capture_material_keyframe(material_id: str, body: KeyframeCaptureRequest):
    """V2-P2 §4.1 & D-VID-3: 0-Token dual-res auto-board ingestion with blur/skin/revisit filtering."""
    from deeptutor.reading.video_keyframes import ingest_auto_board_frame

    try:
        assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(
            ingest_auto_board_frame,
            _store(),
            material_id,
            seconds=body.seconds,
            base64_data=body.base64_data,
            caption=body.caption,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.patch(
    "/materials/{material_id}/keyframes/{keyframe_id}",
    response_model=reading_responses.PatchMaterialKeyframeResponse,
    response_model_exclude_unset=True,
)
async def patch_material_keyframe(
    material_id: str,
    keyframe_id: str,
    body: KeyframePatchRequest,
):
    """V2-P2 §4.1: Pin, delete, merge, annotate, or store on-demand OCR text for a board frame."""
    from deeptutor.reading.video_keyframes import patch_video_keyframe

    try:
        assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(
            patch_video_keyframe,
            _store(),
            material_id,
            keyframe_id,
            pinned=body.pinned,
            deleted=body.deleted,
            merge_into_id=body.merge_into_id,
            caption=body.caption,
            ocr_text=body.ocr_text,
            archived=body.archived,
            card_linked=body.card_linked,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/keyframes/images/{filename}",
    response_class=WireResponse,
    responses=media_response("image/jpeg"),
)
async def serve_material_keyframe_image(material_id: str, filename: str):
    from deeptutor.reading.video_keyframes import resolve_keyframe_image_path

    try:
        assert_learning_material(material_id)
        path = await asyncio.to_thread(
            resolve_keyframe_image_path,
            _store(),
            material_id,
            filename,
        )
        return FileResponse(path, media_type="image/jpeg")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Keyframe image not found") from exc
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/timed-subtitles/{locator}", response_model=SubtitleCueDetail)
async def get_timed_subtitle_cue(
    material_id: str, locator: int, revision: int | None = Query(None, ge=1)
):
    from deeptutor.reading.subtitle_corrections import read_cue

    try:
        assert_learning_material(material_id)
        return await asyncio.to_thread(read_cue, _store(), material_id, locator, revision)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.patch(
    "/materials/{material_id}/timed-subtitles/{locator}",
    response_model=SubtitleCueDetail,
    responses={409: {"model": SubtitleConflictResponse}},
)
async def correct_timed_subtitle(material_id: str, locator: int, body: SubtitleEditRequest):
    from deeptutor.reading.subtitle_corrections import correct_cue

    try:
        assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(
            correct_cue, _store(), material_id, locator, body.base_revision, body.text
        )
    except SubtitleEditConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": exc.code,
                "current_revision": exc.revision,
                "locator": locator,
            },
        ) from exc
    except ReadingUpgradeConflict as exc:
        # A writer may hold the content lease past its deadline. The current
        # revision is unknown until the frontend can read it again.
        raise HTTPException(
            status_code=409,
            detail={
                "code": "material_busy",
                "current_revision": None,
                "locator": locator,
            },
        ) from exc
    except Exception as exc:
        raise _http_error(exc) from exc


class ChineseSubtitleRequest(BaseModel):
    revision: int = Field(ge=1)
    locator: int = Field(default=0, ge=0)
    translate: bool = False
    retry: bool = False


@router.post("/materials/{material_id}/subtitles/zh", response_model=ChineseSubtitleTrack)
async def chinese_subtitle_track(material_id: str, body: ChineseSubtitleRequest):
    from deeptutor.reading.video_subtitles import chinese_subtitles

    def _prepare_subtitles() -> tuple[ReadingStore, Any]:
        if body.translate:
            assert_learning_material_mutation(material_id)
        else:
            assert_learning_material(material_id)
        material = _ingestion().catalog.get_material(material_id)
        if material is None:
            raise MaterialNotFound(material_id)
        if (
            material.render_mode not in {"video", "audio"}
            or material.source_kind.value == "bilibili"
        ):
            raise ReadingError("Choose a playable video or audio material for subtitles.")
        return _store(), material

    try:
        store, material = await asyncio.to_thread(_prepare_subtitles)
        return await chinese_subtitles(
            store, material, body.revision, body.locator, body.translate, body.retry
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/video-series", response_model=VideoSeriesResponse)
async def video_series(material_id: str, playlist: str = "", refresh: bool = False):
    from deeptutor.reading.video_series import bilibili_catalog, bilibili_video_parts, catalog
    from deeptutor.reading.youtube_urls import youtube_video_id

    try:
        assert_learning_material(material_id)
        material = _ingestion().catalog.get_material(material_id)
        if material is None:
            raise MaterialNotFound(material_id)
        video = youtube_video_id(material.source_url)
        if video:
            return await asyncio.to_thread(catalog, _store(), video, playlist, refresh)
        bili = bilibili_video_parts(material.source_url)
        if bili:
            return await asyncio.to_thread(
                bilibili_catalog, _store(), material.source_url, selected=playlist, refresh=refresh
            )
        raise ReadingError("Video series require a YouTube or Bilibili source.")
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/transcript", response_model=dict[str, Any])
def get_transcript(material_id: str) -> Response:
    """Read one subtitle revision without blocking other requests."""
    from time import perf_counter

    from pydantic_core import to_json

    from deeptutor.reading.transcript_index import read_transcript

    started = perf_counter()
    try:
        assert_learning_material(material_id)
        payload, cache = read_transcript(_store(), material_id)
        content = to_json(payload)
        elapsed_ms = (perf_counter() - started) * 1000
        return Response(
            content=content,
            media_type="application/json",
            headers={"Server-Timing": f'transcript;dur={elapsed_ms:.2f};desc="{cache}"'},
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/revisions/{revision}/transcript", response_model=TranscriptPage
)
def get_transcript_page(
    material_id: str,
    revision: int,
    first: int = Query(1, ge=1),
    limit: int = Query(100, ge=1, le=500),
):
    """Read a window from one revision, including a continuation locator when available."""
    from deeptutor.reading.transcript_index import read_transcript_page

    try:
        assert_learning_material(material_id)
        return read_transcript_page(_store(), material_id, revision, first, limit)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/units/{locator}", response_model=UnitText)
async def get_unit(material_id: str, locator: int) -> UnitText:
    """One unit's text — the reader's text view, and the only view for non-PDFs."""
    store = _store()
    try:
        assert_learning_material(material_id)
        await asyncio.to_thread(_sync_account_material_if_needed, store, _catalog(), material_id)
        manifest = store.manifest(material_id)
        return UnitText(
            locator=locator,
            unit=manifest.unit,
            text=store.revision_unit_text(material_id, manifest.revision, locator),
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/revisions")
def list_material_revisions(material_id: str) -> list[dict[str, Any]]:
    """Prior immutable snapshots retained when a URL is cleaned/refetched."""
    store = _store()
    try:
        assert_learning_material(material_id)
        return [row.to_dict() for row in store.revisions(material_id)]
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/revisions/{revision}/units/{locator}",
    response_model=UnitText,
)
def get_revision_unit(material_id: str, revision: int, locator: int) -> UnitText:
    store = _store()
    try:
        assert_learning_material(material_id)
        manifest = next(
            (row for row in store.revisions(material_id) if row.revision == revision),
            None,
        )
        if manifest is None:
            raise MaterialNotFound(f"revision {revision} not found")
        return UnitText(
            locator=locator,
            unit=manifest.unit,
            text=store.revision_unit_text(material_id, revision, locator),
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/raw", response_class=WireResponse, responses=media_response("*/*")
)
async def get_raw(material_id: str) -> FileResponse:
    """The original bytes, for the faithful viewer. Serves Range requests."""
    return await _material_file_response(material_id, browser_ready=False)


@router.get(
    "/materials/{material_id}/render", response_class=WireResponse, responses=media_response("*/*")
)
async def get_render(material_id: str) -> FileResponse:
    """Serve the reader view, preserving the original file for downloads."""
    return await _material_file_response(material_id, browser_ready=True)


async def _material_file_response(material_id: str, *, browser_ready: bool) -> FileResponse:
    def _resolve() -> tuple[Any, Path | None]:
        store = _store()
        assert_learning_material(material_id)
        _sync_account_material_if_needed(store, None, material_id)
        manifest = store.manifest(material_id)
        path = store.render_path(material_id) if browser_ready else store.raw_path(material_id)
        return manifest, path

    try:
        manifest, path = await asyncio.to_thread(_resolve)
    except Exception as exc:
        raise _http_error(exc) from exc
    if path is None or not path.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"{manifest.filename} has no stored original to render.",
        )
    resolved_mime = (
        "application/epub+zip"
        if manifest.render_mode == "epub"
        else (manifest.mime or "application/octet-stream")
    ).lower()
    active_mimes = {
        "text/html",
        "application/xhtml+xml",
        "image/svg+xml",
        "text/xml",
        "application/xml",
    }
    disposition = "attachment" if resolved_mime in active_mimes else "inline"
    return FileResponse(
        path,
        # Old manifests may retain a platform-specific application/epub value.
        media_type=resolved_mime,
        filename=manifest.filename,
        content_disposition_type=disposition,
        headers={
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/materials/{material_id}/assets/{asset_name}",
    response_class=WireResponse,
    responses=media_response("image/*"),
)
def get_snapshot_asset(material_id: str, asset_name: str) -> FileResponse:
    """Serve one authenticated, MIME-sniffed image captured with a web page."""
    from deeptutor.services.web_source.snapshot_assets import snapshot_asset_mime

    store = _store()
    try:
        assert_learning_material(material_id)
        path = store.asset_path(material_id, asset_name)
    except Exception as exc:
        raise _http_error(exc) from exc
    if path is None:
        raise HTTPException(status_code=404, detail="Snapshot image not found.")
    data = path.read_bytes()
    mime = snapshot_asset_mime(data)
    if mime is None:
        raise HTTPException(status_code=404, detail="Snapshot image is invalid.")
    return FileResponse(
        path,
        media_type=mime,
        filename=path.name,
        content_disposition_type="inline",
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/materials/{material_id}/section-span",
    response_model=reading_responses.GetMaterialSectionSpanResponse,
    response_model_exclude_unset=True,
)
async def get_material_section_span(
    material_id: str,
    locator: int = Query(1, ge=1),
) -> dict[str, Any]:
    """The page span of the section this page sits in, from its running header.

    ``span`` is null when the document does not say — a scanned book, a page of
    front matter, or a header that never repeats. Callers keep their narrower
    fallback in that case rather than widening the retrieval range.
    """
    store = _store()
    try:
        assert_learning_material(material_id)
        path = store.render_path(material_id)
        span = None
        if path is not None:
            try:
                span = await asyncio.to_thread(derive_section_span, path, locator)
            except SectionSpanError as exc:
                logger.debug("section span unavailable for %s: %s", material_id, exc)
        return {"locator": locator, "span": span}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/media",
    response_model=reading_responses.ListMaterialMediaResponse,
    response_model_exclude_unset=True,
)
def list_material_media(material_id: str) -> list[dict[str, Any]]:
    """The embedded-image index (name / locator / mime / size), empty if none."""
    store = _store()
    try:
        assert_learning_material(material_id)
        return store.media_items(material_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/media/{name}",
    response_class=WireResponse,
    responses=media_response("*/*"),
)
def get_material_media(material_id: str, name: str) -> FileResponse:
    """One embedded image's bytes, for the reader pane's media strip."""
    store = _store()
    try:
        assert_learning_material(material_id)
        path = store.media_path(material_id, name)
        mime = next(
            (row.get("mime") for row in store.media_items(material_id) if row.get("name") == name),
            "",
        )
    except Exception as exc:
        raise _http_error(exc) from exc
    if path is None:
        raise HTTPException(status_code=404, detail="No such image in this material.")
    resolved_mime = (mime or "image/png").lower()
    disposition = (
        "attachment"
        if resolved_mime in {"image/svg+xml", "text/html", "application/xhtml+xml", "text/xml"}
        else "inline"
    )
    return FileResponse(
        path,
        media_type=resolved_mime,
        filename=name,
        content_disposition_type=disposition,
        headers={
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "X-Content-Type-Options": "nosniff",
        },
    )


symbol_glossary_router = APIRouter()


@symbol_glossary_router.get(
    "/materials/{material_id}/symbol-glossary",
    response_model=reading_responses.GetMaterialSymbolGlossaryResponse,
    response_model_exclude_unset=True,
)
async def get_material_symbol_glossary(material_id: str) -> dict[str, Any]:
    """ScholarPhi-inspired cross-page formula symbol & defined-term glossary."""
    from deeptutor.reading.symbol_glossary import get_symbol_glossary

    store = _store()
    try:
        assert_learning_material(material_id)
        return await asyncio.to_thread(get_symbol_glossary, store, material_id, force_rebuild=False)
    except Exception as exc:
        raise _http_error(exc) from exc


@symbol_glossary_router.post(
    "/materials/{material_id}/symbol-glossary/rebuild",
    response_model=reading_responses.RebuildMaterialSymbolGlossaryResponse,
    response_model_exclude_unset=True,
)
async def rebuild_material_symbol_glossary(material_id: str) -> dict[str, Any]:
    """Force rebuild of the material's cached symbol & term glossary."""
    from deeptutor.reading.symbol_glossary import get_symbol_glossary

    store = _store()
    try:
        assert_learning_material(material_id)
        return await asyncio.to_thread(get_symbol_glossary, store, material_id, force_rebuild=True)
    except Exception as exc:
        raise _http_error(exc) from exc


class SymbolLookupRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=64)
    plain_symbol: str = Field(default="", max_length=64)
    definition: str = Field(default="", max_length=320)
    locator: int = Field(default=1, ge=1)
    first_locator: int | None = Field(default=None, ge=1)
    stage_card: bool = False
    create_fsrs_card: bool = False
    language: str = Field(default="zh", max_length=16)


@symbol_glossary_router.post(
    "/materials/{material_id}/symbol-glossary/lookup",
    response_model=reading_responses.TrackMaterialSymbolLookupResponse,
    response_model_exclude_unset=True,
)
async def track_material_symbol_lookup(
    material_id: str,
    payload: SymbolLookupRequest,
) -> dict[str, Any]:
    """Track repeated symbol lookups and optionally stage a 1-click FSRS-6 symbol card."""
    from deeptutor.reading.symbol_glossary import record_symbol_lookup

    store = _store()
    try:
        assert_learning_material(material_id)
        result = await asyncio.to_thread(
            record_symbol_lookup,
            store,
            material_id,
            payload.symbol,
        )
        should_stage = bool(payload.create_fsrs_card or payload.stage_card)
        effective_locator = int(payload.first_locator or payload.locator or 1)
        display_symbol = (payload.plain_symbol or payload.symbol).strip() or payload.symbol
        if should_stage and payload.definition.strip():
            from deeptutor.services.practice.card_inbox import stage_card_to_inbox
            from deeptutor.services.session.sqlite_store import get_sqlite_session_store

            manifest = store.manifest(material_id)
            zh = payload.language.lower().startswith("zh")
            q = (
                f"【符号速记 · p.{effective_locator}】在《{manifest.title}》中，符号 `{display_symbol}` 表示什么含义？"
                if zh
                else f"[Symbol Recall · p.{effective_locator}] In '{manifest.title}', what does `{display_symbol}` denote?"
            )
            staged = await asyncio.to_thread(
                stage_card_to_inbox,
                Path(get_sqlite_session_store().db_path),
                question=q,
                correct_answer=payload.definition.strip(),
                explanation=f"{manifest.title} · p.{effective_locator}: {display_symbol} = {payload.definition.strip()}",
                source_excerpt=f"{display_symbol}: {payload.definition.strip()}",
                source_kind="symbol_glossary",
                material_id=material_id,
                material_title=manifest.title,
                locator=effective_locator,
                knowledge_point_id=f"symbol:{material_id}:{payload.symbol}",
            )
            result["staged_card"] = staged
            result["staged_card_id"] = str(staged.get("draft_id") or "")
        return result
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/annotations", response_model=list[AnnotationInfo])
async def list_annotations(material_id: str) -> list[AnnotationInfo]:
    store = _store()
    try:
        assert_learning_material(material_id)
        await asyncio.to_thread(_sync_account_material_if_needed, store, _catalog(), material_id)
        return [_annotation_info(row) for row in store.annotations(material_id)]
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/position", response_model=PositionInfo)
async def get_position(material_id: str) -> PositionInfo:
    """Return the user's last durable viewport for this material."""
    store = _store()
    try:
        assert_learning_material(material_id)
        await asyncio.to_thread(_sync_account_material_if_needed, store, _catalog(), material_id)
        return PositionInfo(**store.position(material_id).to_dict())
    except Exception as exc:
        raise _http_error(exc) from exc


@router.put("/materials/{material_id}/position", response_model=PositionInfo)
async def save_position(material_id: str, payload: PositionPayload) -> PositionInfo:
    """Persist a validated numeric locator plus an optional renderer anchor."""
    store = _store()
    try:
        assert_learning_material(material_id)
        await asyncio.to_thread(_sync_account_material_if_needed, store, _catalog(), material_id)
        saved = store.save_position(
            material_id,
            ReadingPosition(
                locator=payload.locator,
                source_anchor=payload.source_anchor,
                percentage=(
                    payload.percentage
                    if payload.percentage is not None
                    else store.position(material_id).percentage
                ),
            ),
        )
        try:
            await asyncio.to_thread(
                _record_reading_position,
                material_id,
                locator=saved.locator,
                percentage=saved.percentage,
            )
        except Exception:
            logger.exception("Reading position saved, but learning activity recording failed")
        return PositionInfo(**saved.to_dict())
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/bookmarks", response_model=BookmarkList)
def list_bookmarks(material_id: str) -> BookmarkList:
    """Every place the reader has kept in this material, in reading order."""
    store = _store()
    try:
        assert_learning_material(material_id)
        rows = store.bookmarks(material_id)
    except Exception as exc:
        raise _http_error(exc) from exc
    return BookmarkList(bookmarks=[BookmarkInfo(**row.to_dict()) for row in rows])


@router.post("/materials/{material_id}/bookmarks", response_model=BookmarkInfo)
def add_bookmark(material_id: str, payload: BookmarkPayload) -> BookmarkInfo:
    """Keep one place. Bookmarking an already-kept locator returns that one."""
    store = _store()
    try:
        assert_learning_material(material_id)
        saved = store.add_bookmark(
            material_id,
            payload.locator,
            payload.label,
            payload.source_anchor,
        )
    except Exception as exc:
        raise _http_error(exc) from exc
    return BookmarkInfo(**saved.to_dict())


@router.delete("/materials/{material_id}/bookmarks/{bookmark_id}")
def delete_bookmark(material_id: str, bookmark_id: str) -> dict[str, bool]:
    store = _store()
    try:
        assert_learning_material(material_id)
        removed = store.delete_bookmark(material_id, bookmark_id)
    except Exception as exc:
        raise _http_error(exc) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="Bookmark not found")
    return {"ok": True}


@router.put("/materials/{material_id}/annotations", response_model=AnnotationInfo)
def save_annotation(material_id: str, payload: AnnotationPayload) -> AnnotationInfo:
    """Create or update one annotation (id absent = create)."""
    store = _store()
    try:
        assert_learning_material(material_id)
        saved = store.save_annotation(material_id, payload.to_annotation())
    except Exception as exc:
        raise _http_error(exc) from exc
    # R90 (RT-06): Index learner margin notes into epistemically isolated reading_annotations_fts.
    try:
        from deeptutor.reading.fts_index import ReadingFtsIndex

        if (saved.note or "").strip() or (saved.quote or "").strip():
            ReadingFtsIndex().upsert_annotation_entry(
                entry_id=f"ann:{saved.annotation_id}",
                material_id=material_id,
                locator=int(saved.locator or 0),
                source_kind="annotation",
                quote=str(saved.quote or ""),
                text=str(saved.note or ""),
            )
    except Exception:  # noqa: BLE001
        pass
    return _annotation_info(saved)


@router.delete(
    "/materials/{material_id}/annotations/{annotation_id}",
    response_model=reading_responses.DeleteAnnotationResponse,
    response_model_exclude_unset=True,
)
def delete_annotation(material_id: str, annotation_id: str) -> dict[str, Any]:
    store = _store()
    try:
        assert_learning_material(material_id)
        removed = store.delete_annotation(material_id, annotation_id)
    except Exception as exc:
        raise _http_error(exc) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="annotation not found")
    try:
        from deeptutor.reading.fts_index import ReadingFtsIndex

        ReadingFtsIndex().delete_annotation_entry(f"ann:{annotation_id}")
    except Exception:  # noqa: BLE001
        pass
    return {"status": "ok", "annotation_id": annotation_id}


@router.get(
    "/materials/{material_id}/export",
    response_model=reading_responses.ExportResponse,
    response_model_exclude_unset=True,
)
def export(
    material_id: str,
    fmt: Literal["auto", "pdf", "markdown"] = Query("auto"),
) -> Response:
    """Download the material with its annotations applied.

    ``pdf`` writes real PDF annotations into a copy of the original, so the
    export keeps working outside DeepTutor; ``markdown`` returns the marks as
    text, which is what every non-PDF format gets.
    """
    store = _store()
    try:
        assert_learning_material(material_id)
        result = export_material(store, material_id, fmt=fmt)
    except Exception as exc:
        raise _http_error(exc) from exc
    return Response(
        content=result.data,
        media_type=result.media_type,
        headers={
            "Content-Disposition": _attachment_header(result.filename),
            "Content-Length": str(result.byte_size),
        },
    )


@router.get(
    "/browser-connection",
    response_model=reading_responses.BrowserConnectionResponse,
    response_model_exclude_unset=True,
)
async def browser_connection(
    refresh: bool = Query(default=False),
    target_url: str = Query(default="", max_length=2048),
) -> dict:
    """Transient connection for the authenticated native browser host.

    No subscription data or model credentials are returned. Never cache this
    response: an application-owned gateway token expires with that process.
    """
    from fastapi.responses import JSONResponse

    from deeptutor.services.browser_connection import resolve_browser_connection

    try:
        assert_learning_material("", upload=True)
        result = await resolve_browser_connection(refresh=refresh, target_url=target_url)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
    except PermissionError as exc:
        raise _http_error(exc) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="browser_connection_failed") from exc


# Browser Sidecar, Lecture Workbench & Browser Diagnostics routes are mounted
# via `reading_browser_sidecar_routes.router` at the end of this module (WP-C3 split).

# === Helpers ==================================================================


def _info(store: ReadingStore, manifest: Any) -> MaterialInfo:
    return MaterialInfo(
        **manifest.to_dict()
        | {
            "annotation_count": len(store.annotations(manifest.material_id)),
            "knowledge_base": _material_knowledge_base(manifest.material_id),
        }
    )


def _material_uncalibrated_toc_count(material_id: str) -> int:
    """Count persisted uncalibrated smart_toc_hints in DocumentHub for a material without an outline."""
    try:
        from deeptutor.multi_user.paths import get_account_path_service
        from deeptutor.services.doc_hub.catalog import DocumentHub

        hub = DocumentHub(get_account_path_service().get_user_root())
        if not hub.db_path.is_file():
            return 0
        with hub.connect(read_only=True) as conn:
            row = conn.execute(
                """SELECT doc_id FROM collection_documents
                   WHERE collection_kind='reading' AND collection_id=? LIMIT 1""",
                (material_id,),
            ).fetchone()
            doc_id = str(row[0]) if row else material_id
            meta_row = conn.execute(
                "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?",
                (doc_id,),
            ).fetchone()
        if not meta_row or not meta_row[0]:
            return 0
        meta = json.loads(meta_row[0])
        hints = meta.get("smart_toc_hints") if isinstance(meta, dict) else None
        return len(hints) if isinstance(hints, list) else 0
    except Exception:  # noqa: BLE001
        return 0


def _detail(store: ReadingStore, manifest: Any) -> MaterialDetail:
    from deeptutor.reading.smart_toc import is_text_layer_toc

    outline = store.outline(manifest.material_id)
    uncalibrated_toc_count = (
        0 if outline else _material_uncalibrated_toc_count(manifest.material_id)
    )
    return MaterialDetail(
        **manifest.to_dict()
        | {
            "annotation_count": len(store.annotations(manifest.material_id)),
            "knowledge_base": _material_knowledge_base(manifest.material_id),
            "outline": [entry.to_dict() for entry in outline],
            # Render from the rows already loaded above: asking render_outline
            # to reload them re-reads outline.json, and for an EPUB whose rows
            # still lack publisher anchors each read can re-parse the whole
            # package (#2054).
            "outline_text": format_outline(manifest, outline),
            "unit_refs": [entry.to_dict() for entry in store.unit_references(manifest.material_id)],
            "page_labels": list(store.page_labels(manifest.material_id)),
            "uncalibrated_toc_count": uncalibrated_toc_count,
            "can_refresh_text_toc": bool(outline)
            and is_text_layer_toc(
                getattr(manifest, "toc_source", None),
                getattr(manifest, "printed_page_offset", None),
            ),
        }
    )


async def _detail_off_loop(store: ReadingStore, manifest: Any) -> MaterialDetail:
    """Build a material detail without parking the API event loop.

    Extracting, reading units and loading an outline are synchronous file and
    parser work. Running them inline in an async route stalls every other
    request on the worker while a large document is read (#2054).
    """
    return await asyncio.to_thread(_detail, store, manifest)


def _annotation_info(row: Annotation) -> AnnotationInfo:
    return AnnotationInfo(**row.to_dict())


def _attachment_header(filename: str) -> str:
    """RFC 5987 disposition so non-ASCII names survive the round trip."""

    ascii_fallback = filename.encode("ascii", "ignore").decode("ascii") or "export"
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename)}"


class ConceptMapAiRequest(BaseModel):
    language: str = Field(default="zh", max_length=16)


@router.get(
    "/materials/{material_id}/concept-map",
    response_model=reading_responses.GetMaterialConceptMapResponse,
    response_model_exclude_unset=True,
)
async def get_material_concept_map(
    material_id: str,
    mode: Literal["auto", "outline", "ai"] = "auto",
    language: str = "zh",
    exam_date: str | None = Query(default=None, max_length=32),
):
    """R72 Batch 3.2 + SYN-01: Return traceable interactive concept map with optional 0-token Exam-Day Risk Lens."""
    from deeptutor.reading.concept_map import build_material_concept_map
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    try:
        assert_learning_material(material_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    store = _store()
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            build_material_concept_map,
            store,
            material_id,
            db_path=db_path,
            language=language,
            mode=mode,
            exam_date=exam_date,
        )
    except MaterialNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/materials/{material_id}/concept-map/export",
    response_model=reading_responses.ExportMaterialConceptMapResponse,
    response_model_exclude_unset=True,
)
async def export_material_concept_map(
    material_id: str,
    fmt: Literal["mermaid", "markdown", "obsidian_canvas"] = "mermaid",
    language: str = "zh",
    exam_date: str | None = Query(default=None, max_length=32),
):
    """Export the Auto-Layout Heatmap Concept Map as Mermaid, Markdown, or Obsidian Canvas JSON."""
    from deeptutor.reading.concept_map import build_material_concept_map, export_concept_map
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    try:
        assert_learning_material(material_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    store = _store()
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        cmap = await asyncio.to_thread(
            build_material_concept_map,
            store,
            material_id,
            db_path=db_path,
            language=language,
            mode="auto",
            exam_date=exam_date,
        )
        content = export_concept_map(cmap, fmt=fmt)
        ext = {"mermaid": "mmd", "markdown": "md", "obsidian_canvas": "canvas"}.get(fmt, "txt")
        return {
            "material_id": material_id,
            "format": fmt,
            "filename": f"{material_id}_concept_map.{ext}",
            "content": content,
        }
    except MaterialNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/materials/{material_id}/concept-map/ai",
    response_model=reading_responses.GenerateMaterialAiConceptMapResponse,
    response_model_exclude_unset=True,
)
async def generate_material_ai_concept_map(
    material_id: str,
    payload: ConceptMapAiRequest,
):
    """R72 Batch 3.2: Optional 1-click AI deep concept synthesis cached per revision."""
    from deeptutor.reading.concept_map import synthesize_ai_concept_map
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    def _prepare_ai_cmap() -> tuple[ReadingStore, Path]:
        assert_learning_material(material_id)
        return _store(), Path(get_sqlite_session_store().db_path)

    try:
        store, db_path = await asyncio.to_thread(_prepare_ai_cmap)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    try:
        return await synthesize_ai_concept_map(
            store,
            material_id,
            db_path=db_path,
            language=payload.language,
        )
    except MaterialNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


_MAX_OCR_IMAGE_BYTES = 20 * 1024 * 1024
_MAX_AUDIO_CHUNK_BYTES = 32 * 1024 * 1024


@router.get(
    "/ocr/capabilities",
    response_model=reading_responses.OcrCapabilitiesResponse,
    operation_id="get_reading_ocr_capabilities",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_reading_ocr_capabilities_endpoint(
    force_probe: bool = Query(default=False),
) -> dict[str, Any]:
    """Return zero-cost offline OCR capabilities (RapidLaTeXOCR ONNX + loopback Umi-OCR + VLM)."""
    from deeptutor.services.ocr.umi_ocr import get_ocr_capabilities

    caps = await get_ocr_capabilities(force_probe=force_probe)
    local_formula = bool(caps.get("local_formula_ocr_available", False))
    umi_avail = bool(caps.get("umi_ocr_available", False))
    vlm_avail = bool(caps.get("vlm_available", False))
    recommended = str(
        caps.get("recommended_engine")
        or (
            "formula"
            if local_formula
            else ("text" if umi_avail else ("vlm" if vlm_avail else "none"))
        )
    )
    return {
        "local_formula_ocr_available": local_formula,
        "umi_ocr_available": umi_avail,
        "umi_ocr_url": str(caps.get("umi_ocr_url") or "http://127.0.0.1:1224"),
        "vlm_available": vlm_avail,
        "active_pack_id": caps.get("active_pack_id")
        or ("ocr-umi-rapid-v1" if local_formula else None),
        "recommended_engine": recommended,
        "probe_reason": str(
            caps.get("umi_ocr_reason") or caps.get("probe_reason") or caps.get("reason") or ""
        ),
    }


@router.post(
    "/ocr/extract",
    response_model=reading_responses.OcrExtractResponse,
    operation_id="extract_reading_ocr",
    openapi_extra={"x-contract-surface": "browser"},
)
async def extract_reading_ocr_endpoint(
    payload: OcrExtractRequest,
) -> dict[str, Any]:
    """Run zero-API offline OCR extraction on a cropped image, with optional Personal Wiki ingest."""
    from deeptutor.services.ocr.umi_ocr import extract_ocr_markdown

    if payload.material_id:
        try:
            assert_learning_material(payload.material_id)
        except Exception as exc:
            raise _http_error(exc) from exc

    raw_b64 = payload.image_base64.strip()
    if "," in raw_b64 and raw_b64[:40].lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1].strip()
    try:
        png_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid base64 image payload.") from exc
    if not png_bytes or len(png_bytes) > _MAX_OCR_IMAGE_BYTES:
        raise HTTPException(
            status_code=400, detail="Image payload is empty or exceeds 20 MiB limit."
        )

    res = await extract_ocr_markdown(
        png_bytes,
        mode=payload.mode,
        language=payload.language,
        material_id=payload.material_id,
        page_1based=payload.page_1based,
        bbox_norm=payload.bbox_norm,
        title=payload.wiki_title,
    )
    ok = bool(res.get("ok"))
    markdown = str(res.get("markdown") or "")
    latex = str(res.get("latex") or "")
    engine = str(res.get("engine") or "")
    elapsed_ms = res.get("elapsed_ms") or 0
    reason = str(res.get("reason") or "")
    ingest_id: str | None = None

    if payload.save_to_wiki and ok and (markdown.strip() or latex.strip()):
        from deeptutor.services.cognition.identity import scope_keys
        from deeptutor.services.path_service import get_path_service
        from deeptutor.services.wiki.ingest import ExternalWikiClipInput, ingest_external_clip
        from deeptutor.services.wiki.schema import open_wiki_db

        excerpt = markdown.strip() or f"$$\n{latex.strip()}\n$$"
        source_kind = "umi_ocr" if engine == "umi_ocr" else "ocr_formula"
        raw_wp = res.get("wiki_ingest_payload")
        digest = hashlib.sha256(png_bytes).hexdigest()[:16]
        idem_key = (
            str(raw_wp.get("idempotency_key") or "").strip() if isinstance(raw_wp, dict) else ""
        ) or f"ocr:{payload.material_id or 'snip'}:{payload.page_1based or 0}:{digest}"
        title = (
            payload.wiki_title.strip()
            or (str(raw_wp.get("title") or "").strip() if isinstance(raw_wp, dict) else "")
            or f"OCR Clip (p.{payload.page_1based or 1})"
        )
        clip_input = ExternalWikiClipInput(
            source_kind=source_kind,
            idempotency_key=idem_key,
            title=title,
            excerpt_markdown=excerpt,
            material_id=str(payload.material_id or ""),
            page_1based=payload.page_1based,
            bbox_norm=payload.bbox_norm,
            fallback_quote=excerpt[:200],
            metadata={
                "mutates_verified_mastered": False,
                "mutates_fsrs": False,
                "ocr_engine": engine,
            },
        )
        user_id, workspace_id = scope_keys(None, None)
        wiki_root = get_path_service().get_wiki_dir()

        def _ingest() -> dict[str, Any]:
            with open_wiki_db() as conn:
                return ingest_external_clip(
                    conn,
                    clip_input,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    wiki_root=wiki_root,
                )

        try:
            ingest_res = await asyncio.to_thread(_ingest)
            ingest_id = str(ingest_res.get("ingest_id") or "") or None
        except Exception as exc:
            raise _http_error(exc) from exc

    return {
        "ok": ok,
        "markdown": markdown,
        "latex": latex,
        "engine": engine,
        "elapsed_ms": elapsed_ms,
        "ingest_id": ingest_id,
        "mutates_verified_mastered": False,
        "mutates_fsrs": False,
        "reason": reason,
    }


@router.post(
    "/materials/{material_id}/audio-chunks",
    response_model=reading_responses.AudioChunkUploadResponse,
    operation_id="upload_reading_audio_chunk",
    openapi_extra={"x-contract-surface": "browser"},
)
async def upload_reading_audio_chunk_endpoint(
    material_id: str,
    request: Request,
    chunk_index: int = Form(..., ge=0),
    total_chunks: int = Form(..., ge=1),
    sample_rate: int = Form(default=16000, ge=8000, le=48000),
    channels: int = Form(default=1, ge=1, le=2),
    chunk_start_ms: int = Form(default=0, ge=0),
    duration_ms: int = Form(default=0, ge=0),
    finalize: bool = Form(default=False),
    language: str = Form(default="auto", max_length=16),
    audio_chunk: UploadFile = File(...),
) -> dict[str, Any]:
    """Receive a pre-decoded PCM16 audio chunk for streaming offline lecture ASR."""
    from deeptutor.reading.media_jobs import MediaJobService

    try:
        assert_learning_material_mutation(material_id)
        # Extra multipart metadata keeps the existing published form contract compatible.
        form = await request.form()
        batch = {}
        if "upload_id" in form:
            batch["upload_id"] = str(form["upload_id"])
            batch["estimated_total"] = form.get("estimated_total") == "true"
        if chunk_index >= total_chunks:
            raise HTTPException(status_code=400, detail="chunk_index must be < total_chunks.")
        chunks: list[bytes] = []
        total_len = 0
        while True:
            part = await audio_chunk.read(1024 * 1024)
            if not part:
                break
            total_len += len(part)
            if total_len > _MAX_AUDIO_CHUNK_BYTES:
                raise HTTPException(status_code=413, detail="Audio chunk exceeds 32 MiB limit.")
            chunks.append(part)
        pcm_bytes = b"".join(chunks)
    except HTTPException:
        raise
    except Exception as exc:
        raise _http_error(exc) from exc
    finally:
        await audio_chunk.close()

    if not pcm_bytes and not finalize:
        raise HTTPException(status_code=400, detail="audio_chunk payload is empty.")

    try:
        service = MediaJobService(_store())
        res = await asyncio.to_thread(
            service.append_audio_chunk,
            material_id,
            chunk_index=chunk_index,
            pcm16_bytes=pcm_bytes,
            sample_rate=sample_rate,
            channels=channels,
            chunk_start_ms=chunk_start_ms,
            duration_ms=duration_ms,
            total_chunks=total_chunks,
            finalize=finalize,
            language=language,
            **batch,
        )
        return {
            "material_id": str(res.get("material_id") or material_id),
            "job_id": str(res.get("job_id") or ""),
            "chunk_index": int(res.get("chunk_index", chunk_index)),
            "received_chunks": int(res.get("received_chunks", chunk_index + 1)),
            "total_chunks": int(res.get("total_chunks", total_chunks)),
            "finalize": bool(finalize),
            "status": str(res["status"]),
            **({"error": res["error"]} if res.get("error") else {}),
        }
    except Exception as exc:
        raise _http_error(exc) from exc


from deeptutor.api.routers.reading_browser_sidecar_routes import router as browser_sidecar_router
from deeptutor.api.routers.reading_general_ext_routes import router as general_ext_router
from deeptutor.api.routers.reading_knowledge_sheet import router as knowledge_sheet_router
from deeptutor.api.routers.reading_outcomes import router as outcomes_router
from deeptutor.api.routers.reading_socratic_drill import router as socratic_drill_router

router.include_router(general_ext_router)
router.include_router(symbol_glossary_router)
router.include_router(browser_sidecar_router)
router.include_router(outcomes_router)
router.include_router(socratic_drill_router)
router.include_router(knowledge_sheet_router)

__all__ = ["MAX_MATERIAL_BYTES", "router"]
