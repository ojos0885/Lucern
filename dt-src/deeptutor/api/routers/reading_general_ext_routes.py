"""General-purpose Reading Extensions rescued from ``reading_paper_routes.py``.

Always mounted on :mod:`deeptutor.api.routers.reading` regardless of
``LUCERN_ENABLE_LEGACY_PAPER_STUDIO``:
- Auto-mask boxes (hybrid PDF vector occlusion)
- N4=A viewport-lazy formula-safe bilingual translation
- Unit PNG preview render
- M9-B1 PDF low-confidence region patch inspection, VLM refinement, and CAS decision
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from typing import Any, Literal
import uuid

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import learning as learning_responses
from deeptutor.api.contracts.responses import library as library_responses
from deeptutor.api.contracts.responses import reading_orbit as reading_orbit_responses
from deeptutor.api.contracts.responses import wiki as wiki_responses

router = APIRouter()


def _reading():
    from deeptutor.api.routers import reading as reading_mod

    return reading_mod


class AutoMaskBoxesRequest(BaseModel):
    norm_rect: list[float] = Field(min_length=4, max_length=4)
    use_vlm: bool = False
    language: str = Field(default="zh", max_length=16)


class PageBilingualRequest(BaseModel):
    target_lang: Literal["zh", "en"] = "zh"
    selection_text: str = Field(default="", max_length=2400)
    force: bool = False
    cache_only: bool = False


class RegionPatchItem(BaseModel):
    patch_id: str
    material_id: str
    source_sha256: str = ""
    locator: int
    region_kind: Literal["formula", "table_multicolumn", "mixed"]
    bbox: list[float]
    anchor_block_hashes: list[str] = Field(default_factory=list)
    original_excerpt: str = ""
    repaired_markdown: str = ""
    anomaly_score_before: float = 0.0
    anomaly_score_after: float = 0.0
    ocr_bucket: str = "formula_review"
    ocr_bucket_prob: float = 0.0
    status: Literal[
        "detected",
        "pending_review",
        "confirmed",
        "reverted",
        "dismissed",
        "stale",
    ]
    model_used: str = ""
    applied_revision: int = 0
    created_at: float = 0.0
    updated_at: float = 0.0


class PageRegionPatchesResponse(BaseModel):
    material_id: str
    locator: int
    revision: int
    base_revision: int
    patches: list[RegionPatchItem] = Field(default_factory=list)


class RefineRegionPatchRequest(BaseModel):
    patch_id: str | None = Field(default=None, max_length=64)
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    region_kind: Literal["formula", "table_multicolumn", "mixed"] = "formula"
    dpi: int | None = Field(default=None, ge=150, le=288)
    force: bool = False
    language: str = Field(default="zh", max_length=16)


class RefineRegionPatchResponse(BaseModel):
    ok: bool
    cached: bool = False
    vision_required: bool = False
    reason: str = ""
    detail: str = ""
    message: str = ""
    patch: RegionPatchItem | None = None


class RegionPatchDecisionRequest(BaseModel):
    action: Literal["confirm", "revert", "dismiss"]
    expected_revision: int = Field(ge=1)
    edited_markdown: str | None = Field(default=None, max_length=50_000)


class RegionPatchDecisionResponse(BaseModel):
    ok: bool
    action: Literal["confirm", "revert", "dismiss"]
    revision: int
    applied: bool = False
    fts_reindexed: bool = False
    glossary_entry_count: int = 0
    patch: RegionPatchItem | None = None


class PageOcrBlock(BaseModel):
    text: str
    bbox: list[float] = Field(min_length=4, max_length=4)


class PageOcrBlocksResponse(BaseModel):
    material_id: str
    locator: int
    blocks: list[PageOcrBlock] = Field(default_factory=list)


@router.post(
    "/materials/{material_id}/pages/{locator}/auto-mask-boxes",
    response_model=library_responses.DetectAutoMaskBoxesEndpointResponse,
    response_model_exclude_unset=True,
)
async def detect_auto_mask_boxes_endpoint(
    material_id: str,
    locator: int,
    payload: AutoMaskBoxesRequest,
) -> dict[str, Any]:
    """R82-B1: 3-tier hybrid PDF image occlusion auto-masking (0-Token vector PDF first, opt-in VLM)."""
    from deeptutor.reading.image_occlusion import (
        detect_crop_labels_with_vlm,
        detect_pdf_crop_mask_boxes,
    )

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material_mutation(material_id)
        if payload.use_vlm:
            return await detect_crop_labels_with_vlm(
                reading_mod._store(),
                material_id,
                locator,
                payload.norm_rect,
                language=payload.language,
            )
        return await asyncio.to_thread(
            detect_pdf_crop_mask_boxes,
            reading_mod._store(),
            material_id,
            locator,
            payload.norm_rect,
        )
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/materials/{material_id}/pages/{locator}/bilingual",
    response_model=library_responses.TranslateReadingPageBilingualEndpointResponse,
    response_model_exclude_unset=True,
)
async def translate_reading_page_bilingual_endpoint(
    material_id: str,
    locator: int,
    payload: PageBilingualRequest | None = None,
) -> dict[str, Any]:
    """R82-B2: Viewport-lazy formula-safe bilingual translation with permanent SQLite cache."""
    from deeptutor.reading.bilingual_translate import translate_reading_page_bilingual

    req = payload or PageBilingualRequest()
    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(material_id)
        return await translate_reading_page_bilingual(
            reading_mod._store(),
            material_id,
            locator,
            target_lang=req.target_lang,
            selection_text=req.selection_text,
            force=req.force,
            cache_only=req.cache_only,
        )
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.get(
    "/materials/{material_id}/units/{locator}/render",
    response_class=WireResponse,
    responses=media_response("image/png", "application/json"),
)
async def render_material_unit_preview_endpoint(
    material_id: str,
    locator: int,
    format: Literal["png", "json"] = Query(default="png"),
    dpi: float = Query(default=150.0, ge=72.0, le=300.0),
    quote: str | None = Query(default=None, max_length=600),
) -> Response:
    """Lightweight PDF unit PNG render + text/char-span metadata for 420px Evidence Drawer (0 pdfjs bundle)."""
    from deeptutor.reading._grounding import selection_range
    from deeptutor.reading.page_render import render_studio_region_png

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(material_id)
        store = reading_mod._store()
        manifest = await asyncio.to_thread(store.manifest, material_id)
        unit_text = await asyncio.to_thread(
            store.revision_unit_text, material_id, manifest.revision, locator
        )
        char_span = selection_range(unit_text, quote) if quote else None
        png_bytes = await asyncio.to_thread(
            render_studio_region_png,
            material_id,
            locator,
            crop_norm_01=(0.0, 0.0, 1.0, 1.0),
            dpi=float(dpi),
            store=store,
        )
        if format == "json":
            return JSONResponse(
                content={
                    "material_id": material_id,
                    "locator": locator,
                    "mime_type": "image/png",
                    "rendered": png_bytes is not None,
                    "png_base64": base64.b64encode(png_bytes).decode("ascii")
                    if png_bytes
                    else None,
                    "unit_text": unit_text,
                    "char_span": list(char_span) if char_span is not None else None,
                },
                headers={"X-Content-Type-Options": "nosniff"},
            )
        if not png_bytes:
            raise HTTPException(status_code=404, detail="Unable to render PDF unit preview")
        headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Lucern-Unit-Text-Length": str(len(unit_text)),
            "Cache-Control": "private, max-age=300",
        }
        if char_span is not None:
            headers["X-Lucern-Char-Span"] = f"{char_span[0]},{char_span[1]}"
        return Response(content=png_bytes, media_type="image/png", headers=headers)
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.get(
    "/materials/{material_id}/pages/{locator}/region-patches",
    response_model=PageRegionPatchesResponse,
)
async def list_page_region_patches_endpoint(
    material_id: str,
    locator: int,
) -> dict[str, Any]:
    """M9-B1: 0-Token scan & list of low-confidence formula/table region patches on one PDF page."""
    from deeptutor.reading.region_patches import detect_and_list_page_patches

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(material_id)
        return await asyncio.to_thread(
            detect_and_list_page_patches,
            reading_mod._store(),
            material_id,
            locator,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/materials/{material_id}/pages/{locator}/region-patches/refine",
    response_model=RefineRegionPatchResponse,
)
async def refine_page_region_patch_endpoint(
    material_id: str,
    locator: int,
    payload: RefineRegionPatchRequest,
) -> dict[str, Any]:
    """M9-B1: Trigger 220/260 DPI crop VLM refinement for one region patch (Class A pending_review)."""
    from deeptutor.reading.region_patches import refine_region_patch
    from deeptutor.reading.vision_ocr import get_vlm_page_semaphore

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material_mutation(material_id)
        return await refine_region_patch(
            reading_mod._store(),
            material_id,
            locator,
            patch_id=payload.patch_id,
            bbox=payload.bbox,
            region_kind=payload.region_kind,
            dpi=payload.dpi,
            force=payload.force,
            language=payload.language,
            semaphore=get_vlm_page_semaphore(),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/materials/{material_id}/pages/{locator}/region-patches/{patch_id}/decision",
    response_model=RegionPatchDecisionResponse,
)
async def decide_page_region_patch_endpoint(
    material_id: str,
    locator: int,
    patch_id: str,
    payload: RegionPatchDecisionRequest,
) -> dict[str, Any]:
    """M9-B1: Independently confirm, revert, or dismiss a region patch with CAS & 4-way sync."""
    from deeptutor.reading.region_patches import decide_region_patch

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material_mutation(material_id)
        return await asyncio.to_thread(
            decide_region_patch,
            reading_mod._store(),
            material_id,
            locator,
            patch_id,
            action=payload.action,
            expected_revision=payload.expected_revision,
            edited_markdown=payload.edited_markdown,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


_KC_LINKS_DIR = "kc_links"


class TextbookKcLinkWithAnchorRequest(learning_responses.TextbookKcLinkRequest):
    bbox_norm: list[float] | None = None
    fallback_quote: str = Field(default="", max_length=2000)


class TextbookKcLinkWithAnchorResponse(learning_responses.TextbookKcLinkResponse):
    anchor_id: str = ""
    bbox_norm: list[float] | None = None


class TextbookKcLinkWithAnchorListResponse(learning_responses.StrictLearningPayload):
    links: list[TextbookKcLinkWithAnchorResponse] = Field(default_factory=list)


_KC_LINK_ALLOWED_KEYS = frozenset(TextbookKcLinkWithAnchorResponse.model_fields.keys())


def _normalize_bbox_01(raw_bbox: list[float] | tuple[float, ...] | None) -> list[float] | None:
    if raw_bbox is None:
        return None
    if len(raw_bbox) != 4:
        raise HTTPException(status_code=422, detail="bbox_norm must contain exactly 4 numbers")
    try:
        vals = [float(v) for v in raw_bbox]
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=422, detail="bbox_norm must contain finite numbers"
        ) from exc
    if not all(math.isfinite(v) for v in vals):
        raise HTTPException(status_code=422, detail="bbox_norm must contain finite numbers")
    if max(abs(v) for v in vals) > 1.0:
        vals = [v / 1000.0 for v in vals]
    clamped = [max(0.0, min(1.0, v)) for v in vals]
    x0, x1 = sorted((clamped[0], clamped[2]))
    y0, y1 = sorted((clamped[1], clamped[3]))
    if x1 <= x0 or y1 <= y0:
        raise HTTPException(
            status_code=422, detail="bbox_norm must have non-empty width and height"
        )
    return [round(x0, 6), round(y0, 6), round(x1, 6), round(y1, 6)]


def _normalize_anchor_response(
    anchor: dict[str, Any],
    *,
    reading_mod: Any = None,
) -> dict[str, Any]:
    out = dict(anchor)
    ws = str(out.get("content_workspace_id") or "").strip()
    out["content_workspace_id"] = "" if ws in {"", "default"} else ws
    if "pdf_sha256" in out and not out.get("sha256"):
        out["sha256"] = str(out.get("pdf_sha256") or "")
    quote = str(out.get("fallback_quote") or "")
    if len(quote) > 200:
        out["fallback_quote"] = quote[:200]
    bbox_norm = out.get("bbox_norm")
    if (
        isinstance(bbox_norm, (list, tuple))
        and len(bbox_norm) == 4
        and out.get("bbox_grid_1000") is None
    ):
        out["bbox_grid_1000"] = [round(float(v) * 1000.0, 2) for v in bbox_norm]
    if not str(out.get("reading_collection_id") or "").strip() and out.get("material_id"):
        try:
            catalog = reading_mod._catalog() if reading_mod is not None else None
            if catalog is not None:
                with catalog._connect() as cconn:
                    row = cconn.execute(
                        "SELECT workspace_id FROM reading_workspace_materials "
                        "WHERE material_id = ? ORDER BY added_at DESC LIMIT 1",
                        (str(out["material_id"]),),
                    ).fetchone()
                    if row and row[0]:
                        out["reading_collection_id"] = str(row[0])
        except Exception:
            pass
    return out


def _enqueue_kc_link_wiki_compile(
    conn: Any,
    *,
    user_id: str,
    workspace_id: str,
    subject_id: str,
    atlas_kc_id: str,
    material_id: str,
) -> None:
    try:
        from deeptutor.services.wiki import compiler as wiki_compiler
        from deeptutor.services.wiki.paths import validate_page_key

        candidate_keys: list[str] = []
        raw_kc_key = f"subjects/{subject_id}/{atlas_kc_id}"
        try:
            candidate_keys.append(validate_page_key(raw_kc_key).page_key)
        except ValueError:
            pass
        if material_id:
            rows = conn.execute(
                "SELECT page_key FROM wiki_pages WHERE user_id=? AND workspace_id=? AND material_id=?",
                (user_id, workspace_id, material_id),
            ).fetchall()
            for r in rows:
                if r and r[0]:
                    candidate_keys.append(str(r[0]))
        enqueue_fn = getattr(wiki_compiler, "enqueue_compile_job", None)
        now = time.time()
        for pkey in dict.fromkeys(candidate_keys):
            if callable(enqueue_fn):
                enqueue_fn(
                    conn,
                    pkey,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    trigger_kind="kc_link_bound",
                )
            else:
                conn.execute(
                    "INSERT INTO wiki_compile_outbox "
                    "(job_id, user_id, workspace_id, page_key, mode, trigger_kind, priority, status, attempts, last_error, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 'deterministic', 'kc_link_bound', 60, 'queued', 0, '', ?, ?)",
                    (f"wjob_{uuid.uuid4().hex[:12]}", user_id, workspace_id, pkey, now, now),
                )
    except Exception:
        return


def _read_kc_links_file(store: Any, material_id: str) -> list[dict[str, Any]]:
    path = store._state_path(material_id, _KC_LINKS_DIR)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict) and item.get("link_id"):
            norm = {k: v for k, v in item.items() if k in _KC_LINK_ALLOWED_KEYS}
            norm["fsrs_polluted"] = False
            norm.setdefault("anchor_id", "")
            norm.setdefault("bbox_norm", None)
            out.append(norm)
    return out


def _write_kc_links_file(store: Any, material_id: str, rows: list[dict[str, Any]]) -> None:
    from deeptutor.services.file_io import atomic_write_text

    path = store._state_path(material_id, _KC_LINKS_DIR)
    atomic_write_text(path, json.dumps(rows, ensure_ascii=False, indent=2))


def _mirror_kc_link_to_learning_progress(
    path_id: str,
    link_row: dict[str, Any],
    *,
    remove_link_id: str | None = None,
) -> None:
    clean_pid = str(path_id or "").strip()
    if not clean_pid:
        return
    try:
        from deeptutor.learning.models import TextbookKcLink
        from deeptutor.learning.storage import LearningStore

        lstore = LearningStore()
        if not lstore.exists(clean_pid):
            return
        with lstore.transaction(clean_pid, create=False) as tx:
            if remove_link_id is not None:
                before = len(tx.progress.textbook_kc_links)
                tx.progress.textbook_kc_links = [
                    item for item in tx.progress.textbook_kc_links if item.link_id != remove_link_id
                ]
                if len(tx.progress.textbook_kc_links) != before:
                    tx.touch()
            else:
                link_obj = TextbookKcLink(
                    link_id=str(link_row["link_id"]),
                    material_id=str(link_row["material_id"]),
                    subject_id=str(link_row["subject_id"]),
                    unit_id=str(link_row.get("unit_id") or ""),
                    atlas_kc_id=str(link_row["atlas_kc_id"]),
                    kc_name_zh=str(link_row.get("kc_name_zh") or ""),
                    locator_from=int(link_row.get("locator_from") or 1),
                    locator_to=int(link_row.get("locator_to") or 1),
                    label=str(link_row.get("label") or ""),
                    path_id=clean_pid,
                    created_at=float(link_row.get("created_at") or time.time()),
                )
                tx.progress.textbook_kc_links = [
                    link_obj,
                    *[
                        item
                        for item in tx.progress.textbook_kc_links
                        if item.link_id != link_obj.link_id
                    ],
                ]
                tx.touch()
    except Exception:
        return


@router.get(
    "/materials/{material_id}/kc-links",
    response_model=TextbookKcLinkWithAnchorListResponse,
)
async def list_textbook_kc_links_endpoint(material_id: str) -> dict[str, Any]:
    """List non-FSRS textbook page <-> Atlas KC bridge links for a reading material."""
    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(material_id)
        store = reading_mod._store()

        def _load() -> list[dict[str, Any]]:
            with store._locked(material_id):
                store.manifest(material_id)
                return _read_kc_links_file(store, material_id)

        links = await asyncio.to_thread(_load)
        return {"links": links}
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/materials/{material_id}/kc-links",
    response_model=TextbookKcLinkWithAnchorResponse,
)
async def create_textbook_kc_link_endpoint(
    material_id: str,
    payload: TextbookKcLinkWithAnchorRequest,
) -> dict[str, Any]:
    """Bind a textbook locator slice to an Atlas KC/unit with strictly zero FSRS pollution."""
    if payload.material_id and payload.material_id != material_id:
        raise HTTPException(status_code=422, detail="material_id in body does not match URL")
    norm_bbox = _normalize_bbox_01(payload.bbox_norm)
    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material_mutation(material_id)
        store = reading_mod._store()

        def _create() -> dict[str, Any]:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            reg = get_atlas_registry()
            kc = reg.get_kc_or_none(payload.atlas_kc_id)
            if kc is None:
                try:
                    kc = reg.get_kc_or_alias(payload.atlas_kc_id)
                except KeyError:
                    kc = None
            resolved_kc_name = (
                payload.kc_name_zh.strip()
                or (kc.name_zh if kc is not None else "")
                or payload.atlas_kc_id
            )
            resolved_unit = payload.unit_id.strip() or (
                (kc.unit_id or kc.module_id) if kc is not None else ""
            )
            loc_from = int(payload.locator_from)
            loc_to = max(loc_from, int(payload.locator_to))
            anchor_id = ""
            if norm_bbox is not None:
                from deeptutor.services.cognition.identity import scope_keys
                from deeptutor.services.wiki.anchors import create_or_get_anchor
                from deeptutor.services.wiki.schema import open_wiki_db

                manifest = store.manifest(material_id)
                pdf_sha256 = str(getattr(manifest, "source_hash", "") or "")
                user_id, workspace_id = scope_keys(None, None)
                with open_wiki_db() as conn:
                    anchor = create_or_get_anchor(
                        conn,
                        material_id=material_id,
                        page_1based=loc_from,
                        bbox_norm=norm_bbox,
                        fallback_quote=payload.fallback_quote[:200],
                        pdf_sha256=pdf_sha256,
                        content_workspace_id=workspace_id,
                        source_kind="user_selection",
                        user_id=user_id,
                    )
                    anchor_id = str(anchor.get("anchor_id") or "")
                    _enqueue_kc_link_wiki_compile(
                        conn,
                        user_id=user_id,
                        workspace_id=workspace_id,
                        subject_id=payload.subject_id,
                        atlas_kc_id=payload.atlas_kc_id,
                        material_id=material_id,
                    )
            else:
                try:
                    from deeptutor.services.cognition.identity import scope_keys
                    from deeptutor.services.wiki.schema import open_wiki_db

                    user_id, workspace_id = scope_keys(None, None)
                    with open_wiki_db() as conn:
                        _enqueue_kc_link_wiki_compile(
                            conn,
                            user_id=user_id,
                            workspace_id=workspace_id,
                            subject_id=payload.subject_id,
                            atlas_kc_id=payload.atlas_kc_id,
                            material_id=material_id,
                        )
                except Exception:
                    pass
            record = {
                "link_id": f"tkc_{uuid.uuid4().hex[:12]}",
                "material_id": material_id,
                "subject_id": payload.subject_id,
                "unit_id": resolved_unit,
                "atlas_kc_id": payload.atlas_kc_id,
                "kc_name_zh": resolved_kc_name,
                "locator_from": loc_from,
                "locator_to": loc_to,
                "label": payload.label.strip() or f"p.{loc_from}",
                "path_id": payload.path_id.strip(),
                "created_at": time.time(),
                "fsrs_polluted": False,
                "anchor_id": anchor_id,
                "bbox_norm": norm_bbox,
            }
            with store._locked(material_id):
                store.manifest(material_id)
                existing = _read_kc_links_file(store, material_id)
                _write_kc_links_file(store, material_id, [record, *existing])
            _mirror_kc_link_to_learning_progress(record["path_id"], record)
            return record

        return await asyncio.to_thread(_create)
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.delete(
    "/materials/{material_id}/kc-links/{link_id}",
    response_model=learning_responses.DeleteTextbookKcLinkResponse,
)
async def delete_textbook_kc_link_endpoint(
    material_id: str,
    link_id: str,
) -> dict[str, bool]:
    """Remove a textbook page <-> Atlas KC bridge link without touching FSRS state."""
    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material_mutation(material_id)
        store = reading_mod._store()

        def _delete() -> None:
            with store._locked(material_id):
                store.manifest(material_id)
                existing = _read_kc_links_file(store, material_id)
                removed = next((item for item in existing if item.get("link_id") == link_id), None)
                if removed is None:
                    raise HTTPException(status_code=404, detail="Textbook KC link not found")
                remaining = [item for item in existing if item.get("link_id") != link_id]
                _write_kc_links_file(store, material_id, remaining)
            _mirror_kc_link_to_learning_progress(
                str(removed.get("path_id") or ""),
                removed,
                remove_link_id=link_id,
            )

        await asyncio.to_thread(_delete)
        return {"deleted": True}
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


from collections import OrderedDict
import math
from pathlib import Path
import threading

_OCR_CACHE_LOCK = threading.RLock()
_OCR_PAGES_CACHE: OrderedDict[tuple[str, int], dict[int, list[dict[str, Any]]]] = OrderedDict()
_OCR_CACHE_MAXSIZE = 4


def clear_ocr_blocks_cache() -> None:
    """Clear the in-process MinerU/OCR parsed page cache."""
    with _OCR_CACHE_LOCK:
        _OCR_PAGES_CACHE.clear()


def _extract_ocr_block_text(block: dict[str, Any]) -> str:
    for key in ("text", "content", "latex", "markdown", "html"):
        val = block.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, list):
            joined = " ".join(str(x).strip() for x in val if str(x or "").strip())
            if joined:
                return joined
    return ""


def _clamp_ocr_bbox(raw_bbox: Any) -> list[float] | None:
    if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
        return None
    try:
        vals = [float(v) for v in raw_bbox]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    clamped = [max(0.0, min(1000.0, v)) for v in vals]
    x0, x1 = sorted((clamped[0], clamped[2]))
    y0, y1 = sorted((clamped[1], clamped[3]))
    if x1 <= x0 or y1 <= y0:
        return None
    return [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]


def _extract_middle_line_text(line: dict[str, Any]) -> str:
    spans = line.get("spans")
    if not isinstance(spans, list):
        return ""
    parts: list[str] = []
    for span in spans:
        if not isinstance(span, dict):
            continue
        content = span.get("content")
        if content is None:
            content = span.get("text")
        if content is not None:
            parts.append(str(content))
    return "".join(parts).strip()


def _walk_middle_blocks(
    blocks: Any,
    *,
    width: float,
    height: float,
    out: list[dict[str, Any]],
) -> None:
    if not isinstance(blocks, list):
        return
    for blk in blocks:
        if not isinstance(blk, dict):
            continue
        if str(blk.get("type") or "").strip().lower() == "discarded":
            continue
        nested = blk.get("blocks")
        if isinstance(nested, list) and nested:
            _walk_middle_blocks(nested, width=width, height=height, out=out)
        lines = blk.get("lines")
        if not isinstance(lines, list):
            continue
        for line in lines:
            if not isinstance(line, dict):
                continue
            txt = _extract_middle_line_text(line)
            if not txt:
                continue
            raw_bbox = line.get("bbox")
            if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
                continue
            try:
                x0, y0, x1, y1 = (float(v) for v in raw_bbox)
            except (TypeError, ValueError):
                continue
            norm = [
                (x0 / width) * 1000.0,
                (y0 / height) * 1000.0,
                (x1 / width) * 1000.0,
                (y1 / height) * 1000.0,
            ]
            bbox = _clamp_ocr_bbox(norm)
            if bbox is not None:
                out.append({"text": txt, "bbox": bbox})


def _get_cached_ocr_pages(
    path: Path,
    parser: Any,
) -> dict[int, list[dict[str, Any]]]:
    resolved = str(path.resolve())
    mtime_ns = path.stat().st_mtime_ns
    cache_key = (resolved, mtime_ns)
    with _OCR_CACHE_LOCK:
        cached = _OCR_PAGES_CACHE.get(cache_key)
        if cached is not None:
            _OCR_PAGES_CACHE.move_to_end(cache_key)
            return cached
    parsed = parser(path)
    with _OCR_CACHE_LOCK:
        # Re-check in case a concurrent thread populated the same key.
        existing = _OCR_PAGES_CACHE.get(cache_key)
        if existing is not None:
            _OCR_PAGES_CACHE.move_to_end(cache_key)
            return existing
        _OCR_PAGES_CACHE[cache_key] = parsed
        _OCR_PAGES_CACHE.move_to_end(cache_key)
        while len(_OCR_PAGES_CACHE) > _OCR_CACHE_MAXSIZE:
            _OCR_PAGES_CACHE.popitem(last=False)
    return parsed


def _parse_middle_json_pages(middle_path: Path) -> dict[int, list[dict[str, Any]]]:
    data = json.loads(middle_path.read_bytes())
    pdf_info = data.get("pdf_info") if isinstance(data, dict) else None
    if not isinstance(pdf_info, list):
        return {}
    pages: dict[int, list[dict[str, Any]]] = {}
    for idx, page in enumerate(pdf_info):
        if not isinstance(page, dict):
            continue
        raw_idx = page.get("page_idx")
        try:
            page_idx = int(raw_idx) if raw_idx is not None else idx
        except (TypeError, ValueError):
            page_idx = idx
        page_size = page.get("page_size")
        width, height = 1000.0, 1000.0
        if isinstance(page_size, (list, tuple)) and len(page_size) == 2:
            try:
                w_val, h_val = float(page_size[0]), float(page_size[1])
                if math.isfinite(w_val) and math.isfinite(h_val) and w_val > 0 and h_val > 0:
                    width, height = w_val, h_val
            except (TypeError, ValueError):
                pass
        page_blocks = pages.setdefault(page_idx, [])
        # Walk para_blocks only; strictly ignore discarded_blocks.
        _walk_middle_blocks(
            page.get("para_blocks"),
            width=width,
            height=height,
            out=page_blocks,
        )
    return pages


def _parse_content_list_json_pages(cl_path: Path) -> dict[int, list[dict[str, Any]]]:
    raw_blocks = json.loads(cl_path.read_bytes())
    if not isinstance(raw_blocks, list):
        return {}
    pages: dict[int, list[dict[str, Any]]] = {}
    for blk in raw_blocks:
        if not isinstance(blk, dict):
            continue
        raw_idx = blk.get("page_idx")
        try:
            page_idx = int(raw_idx) if raw_idx is not None else -1
        except (TypeError, ValueError):
            continue
        if page_idx < 0:
            continue
        txt = _extract_ocr_block_text(blk)
        bbox = _clamp_ocr_bbox(blk.get("bbox"))
        if txt and bbox is not None:
            pages.setdefault(page_idx, []).append({"text": txt, "bbox": bbox})
    return pages


@router.get(
    "/materials/{material_id}/pages/{locator}/ocr-blocks",
    response_model=PageOcrBlocksResponse,
    operation_id="get_reading_page_ocr_blocks",
)
async def get_reading_page_ocr_blocks_endpoint(
    material_id: str,
    locator: int,
) -> dict[str, Any]:
    """Return 0-token MinerU/OCR text+bbox[0..1000] blocks for synthetic scanned-PDF textLayer."""
    from deeptutor.services.parsing.cache import find_content_dir, load_ir, lookup_best_ready

    if locator < 1:
        raise HTTPException(status_code=400, detail="locator must be >= 1")
    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(material_id)
        store = reading_mod._store()

        def _load_blocks() -> list[dict[str, Any]]:
            manifest = store.manifest(material_id)
            source_digest = str(getattr(manifest, "source_hash", "") or "").strip().lower()
            out: list[dict[str, Any]] = []
            if source_digest:
                workdir = lookup_best_ready(source_digest)
                if workdir is not None:
                    target_idx = locator - 1
                    content_dir = find_content_dir(workdir)
                    middle_files = sorted(content_dir.glob("*_middle.json"))
                    if not middle_files:
                        middle_files = sorted(workdir.rglob("*_middle.json"))
                    if middle_files:
                        try:
                            pages = _get_cached_ocr_pages(middle_files[0], _parse_middle_json_pages)
                            out = [dict(item) for item in pages.get(target_idx, ())]
                        except Exception:
                            out = []
                    if not out:
                        cl_files = sorted(content_dir.glob("*_content_list.json"))
                        if not cl_files:
                            cl_files = sorted(workdir.rglob("*_content_list.json"))
                        if cl_files:
                            try:
                                pages = _get_cached_ocr_pages(
                                    cl_files[0], _parse_content_list_json_pages
                                )
                                out = [dict(item) for item in pages.get(target_idx, ())]
                            except Exception:
                                out = []
                    if not out and not middle_files and not cl_files:
                        _, raw_blocks, _ = load_ir(workdir)
                        if isinstance(raw_blocks, list):
                            for blk in raw_blocks:
                                if not isinstance(blk, dict):
                                    continue
                                raw_idx = blk.get("page_idx")
                                try:
                                    page_idx = int(raw_idx) if raw_idx is not None else -1
                                except (TypeError, ValueError):
                                    continue
                                if page_idx != target_idx:
                                    continue
                                txt = _extract_ocr_block_text(blk)
                                bbox = _clamp_ocr_bbox(blk.get("bbox"))
                                if txt and bbox is not None:
                                    out.append({"text": txt, "bbox": bbox})
            if not out:
                try:
                    from deeptutor.reading.region_patches import RegionPatchStore

                    patch_store = RegionPatchStore(store)
                    for row in patch_store.list_patches(material_id, locator):
                        txt = str(
                            row.get("repaired_markdown") or row.get("original_excerpt") or ""
                        ).strip()
                        raw_box = row.get("bbox")
                        if txt and isinstance(raw_box, (list, tuple)) and len(raw_box) == 4:
                            scaled = [
                                float(v) * 1000.0
                                if max(float(x) for x in raw_box) <= 1.0
                                else float(v)
                                for v in raw_box
                            ]
                            bbox = _clamp_ocr_bbox(scaled)
                            if bbox is not None:
                                out.append({"text": txt, "bbox": bbox})
                except Exception:
                    pass
            return out

        blocks = await asyncio.to_thread(_load_blocks)
        return {
            "material_id": material_id,
            "locator": locator,
            "blocks": blocks,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/anchors",
    response_model=wiki_responses.PdfPreciseAnchorResponse,
    operation_id="create_reading_anchor",
    openapi_extra={"x-contract-surface": "browser"},
)
async def create_reading_anchor_endpoint(
    payload: wiki_responses.PdfPreciseAnchorRequest,
) -> dict[str, Any]:
    """Create or fetch a site-wide PdfPreciseAnchor with Fail-Closed reading material ACL."""
    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.wiki.anchors import create_or_get_anchor
    from deeptutor.services.wiki.schema import open_wiki_db

    reading_mod = _reading()
    norm_bbox = _normalize_bbox_01(payload.bbox_norm)
    norm_bboxes = (
        [_normalize_bbox_01(b) for b in payload.bboxes if b is not None]
        if payload.bboxes is not None
        else None
    )
    raw_ws = (
        payload.content_workspace_id
        if payload.content_workspace_id is not None
        else payload.reading_workspace_id
    )
    user_id, active_ws = scope_keys(None, None)
    db_ws = "default" if raw_ws in {None, "", "default"} else str(raw_ws).strip()
    if raw_ws is None:
        db_ws = active_ws

    try:
        reading_mod.assert_learning_material(payload.material_id)
        store = reading_mod._store()

        def _create() -> dict[str, Any]:
            pdf_sha256 = str(payload.sha256 or payload.pdf_sha256 or "").strip()
            if not pdf_sha256:
                try:
                    manifest = store.manifest(payload.material_id)
                    pdf_sha256 = str(getattr(manifest, "source_hash", "") or "")
                except Exception:
                    pdf_sha256 = ""
            with open_wiki_db() as conn:
                anchor = create_or_get_anchor(
                    conn,
                    material_id=payload.material_id,
                    page_1based=payload.page_1based,
                    bbox_norm=norm_bbox,
                    bboxes=[b for b in (norm_bboxes or []) if b is not None] or None,
                    fallback_quote=payload.fallback_quote[:200],
                    pdf_sha256=pdf_sha256,
                    reading_collection_id=payload.reading_collection_id,
                    content_workspace_id=db_ws,
                    source_kind=payload.source_kind,
                    user_id=user_id,
                )
            return _normalize_anchor_response(dict(anchor), reading_mod=reading_mod)

        return await asyncio.to_thread(_create)
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/anchors/resolve",
    response_model=wiki_responses.PdfPreciseAnchorResolveResponse,
    operation_id="resolve_reading_anchor",
    openapi_extra={"x-contract-surface": "browser"},
)
async def resolve_reading_anchor_endpoint(
    payload: wiki_responses.PdfPreciseAnchorResolveRequest,
) -> dict[str, Any]:
    """Resolve a PdfPreciseAnchor across L1 (bbox) -> L2 (text layer) -> L3 (pdfium) -> L4 (page)."""
    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.wiki.anchors import resolve_anchor
    from deeptutor.services.wiki.schema import open_wiki_db

    reading_mod = _reading()
    norm_bbox = _normalize_bbox_01(payload.bbox_norm)
    raw_ws = (
        payload.content_workspace_id
        if payload.content_workspace_id is not None
        else payload.reading_workspace_id
    )
    user_id, active_ws = scope_keys(None, None)
    if raw_ws is not None:
        db_ws = "default" if str(raw_ws).strip() in {"", "default"} else str(raw_ws).strip()
    elif payload.anchor_id:
        db_ws = ""
    else:
        db_ws = active_ws

    if payload.material_id:
        try:
            reading_mod.assert_learning_material(payload.material_id)
        except Exception as exc:
            raise reading_mod._http_error(exc) from exc
    elif not payload.anchor_id:
        raise HTTPException(
            status_code=422,
            detail="Either anchor_id or material_id is required.",
        )

    store = reading_mod._store()

    def _resolve() -> dict[str, Any]:
        mid = str(payload.material_id or "").strip()
        pdf_path = None
        pdf_sha256 = str(payload.sha256 or payload.pdf_sha256 or "").strip()
        if mid:
            try:
                pdf_path = store.render_path(mid)
            except Exception:
                pdf_path = None
            if not pdf_sha256:
                try:
                    pdf_sha256 = str(getattr(store.manifest(mid), "source_hash", "") or "")
                except Exception:
                    pdf_sha256 = ""
        with open_wiki_db() as conn:
            resolved = dict(
                resolve_anchor(
                    conn,
                    anchor_id=payload.anchor_id,
                    material_id=mid or None,
                    page_1based=payload.page_1based,
                    bbox_norm=norm_bbox,
                    fallback_quote=payload.fallback_quote[:200],
                    pdf_sha256=pdf_sha256,
                    reading_collection_id=payload.reading_collection_id,
                    content_workspace_id=db_ws,
                    pdf_path=pdf_path,
                    user_id=user_id,
                )
            )
        resolved_mid = str(resolved.get("material_id") or "").strip()
        if not resolved_mid and payload.anchor_id:
            raise HTTPException(status_code=404, detail="Anchor not found")
        if resolved_mid:
            reading_mod.assert_learning_material(resolved_mid)
        return _normalize_anchor_response(resolved, reading_mod=reading_mod)

    try:
        return await asyncio.to_thread(_resolve)
    except HTTPException:
        raise
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.get(
    "/anchors/{anchor_id}",
    response_model=wiki_responses.PdfPreciseAnchorResponse,
    operation_id="get_reading_anchor",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_reading_anchor_endpoint(anchor_id: str) -> dict[str, Any]:
    """Fetch a persisted PdfPreciseAnchor by ID with Fail-Closed reading material ACL."""
    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.wiki.anchors import get_anchor
    from deeptutor.services.wiki.schema import open_wiki_db

    reading_mod = _reading()
    user_id, active_ws = scope_keys(None, None)

    def _get() -> dict[str, Any]:
        with open_wiki_db() as conn:
            anchor = get_anchor(
                conn,
                anchor_id,
                user_id=user_id,
            )
        if anchor is None:
            raise HTTPException(status_code=404, detail="Anchor not found")
        row = dict(anchor)
        mid = str(row.get("material_id") or "").strip()
        if mid:
            reading_mod.assert_learning_material(mid)
        return _normalize_anchor_response(row, reading_mod=reading_mod)

    try:
        return await asyncio.to_thread(_get)
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.get(
    "/materials/{material_id}/pages/{locator}/orbit-prompt",
    response_model=reading_orbit_responses.OrbitPromptPayload,
    operation_id="get_reading_page_orbit_prompt",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_reading_page_orbit_prompt_endpoint(
    material_id: str,
    locator: int,
    allow_llm_generate: bool = False,
    language: str = Query(default="zh", max_length=16),
) -> dict[str, Any]:
    """Return an Orbit micro-quiz prompt for ``(material_id, locator)`` without mutating mastery."""
    if locator < 1:
        raise HTTPException(status_code=422, detail="locator must be >= 1")
    from deeptutor.reading.orbit_quiz import get_page_orbit_prompt

    reading_mod = _reading()
    try:
        await asyncio.to_thread(reading_mod.assert_learning_material, material_id)
        store = reading_mod._store()
        return await get_page_orbit_prompt(
            store,
            material_id,
            locator,
            allow_llm_generate=allow_llm_generate,
            language=language,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/materials/{material_id}/pages/{locator}/orbit-submit",
    response_model=reading_orbit_responses.OrbitSubmitResponse,
    operation_id="submit_reading_page_orbit",
    openapi_extra={"x-contract-surface": "browser"},
)
async def submit_reading_page_orbit_endpoint(
    material_id: str,
    locator: int,
    payload: reading_orbit_responses.OrbitSubmitRequest,
) -> dict[str, Any]:
    """Grade an Orbit response offline, optionally stage to inbox, and log without FSRS pollution."""
    if locator < 1:
        raise HTTPException(status_code=422, detail="locator must be >= 1")
    from deeptutor.reading.orbit_quiz import submit_page_orbit_attempt

    reading_mod = _reading()
    try:

        def _submit() -> dict[str, Any]:
            reading_mod.assert_learning_material(material_id)
            store = reading_mod._store()
            return submit_page_orbit_attempt(
                store,
                material_id,
                locator,
                prompt_key=payload.prompt_key,
                action=payload.action,
                user_answer=payload.user_answer,
                opt_in_fsrs=payload.opt_in_fsrs,
                language=payload.language,
                prompt_snapshot=payload.prompt_snapshot,
            )

        return await asyncio.to_thread(_submit)
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/materials/{material_id}/pages/{locator}/bilingual-overlay",
    response_model=reading_orbit_responses.BilingualOverlayResponse,
    operation_id="translate_reading_page_bilingual_overlay",
    openapi_extra={"x-contract-surface": "browser"},
)
async def translate_reading_page_bilingual_overlay_endpoint(
    material_id: str,
    locator: int,
    payload: reading_orbit_responses.BilingualOverlayRequest,
) -> dict[str, Any]:
    """Extract clean-room layout blocks and translate prose blocks for in-place PDF overlay."""
    if locator < 1:
        raise HTTPException(status_code=422, detail="locator must be >= 1")
    from deeptutor.reading.bilingual_overlay import translate_page_bilingual_overlay

    reading_mod = _reading()
    try:
        await asyncio.to_thread(reading_mod.assert_learning_material, material_id)
        store = reading_mod._store()
        return await translate_page_bilingual_overlay(
            store,
            material_id,
            locator,
            target_lang=payload.target_lang,
            force=payload.force,
            cache_only=payload.cache_only,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


__all__ = [
    "AutoMaskBoxesRequest",
    "PageBilingualRequest",
    "PageOcrBlock",
    "PageOcrBlocksResponse",
    "PageRegionPatchesResponse",
    "RefineRegionPatchRequest",
    "RefineRegionPatchResponse",
    "RegionPatchDecisionRequest",
    "RegionPatchDecisionResponse",
    "RegionPatchItem",
    "TextbookKcLinkWithAnchorListResponse",
    "TextbookKcLinkWithAnchorRequest",
    "TextbookKcLinkWithAnchorResponse",
    "router",
]
