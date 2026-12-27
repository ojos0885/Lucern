"""Lazy per-page & area-snip PDF VLM OCR with SQLite caching and concurrency guard (R81 Batch 4).

Design goals:
- Zero automatic VLM spend on PDF import: pages are inspected locally during
  extraction (`page_needs_vision_ocr`) and flagged in ``needs_vision_ocr_pages``.
- Lazy on-demand page OCR: renders a single page (or normalized ``bbox`` crop)
  at 150 DPI via PdfBackend, checks a local SQLite cache keyed by
  ``(content_id, page_no, bbox_key, page_hash)``, and invokes the configured VLM
  only on cache miss under a bounded ``asyncio.Semaphore(2)``.
- Short-document batch opt-in: ``ocr_pdf_batch`` strictly enforces
  ``unit_count <= 30`` (``MAX_BATCH_OCR_PAGES``) so a 500-page textbook can
  never trigger runaway API costs.
- Full-page OCR results commit atomically into ``ReadingStore`` via
  ``apply_page_text`` so Q&A, citations, search, and card-making immediately
  read the clean LaTeX/Markdown text.
"""

from __future__ import annotations

import asyncio
import base64
from contextlib import closing
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Awaitable, Callable, Literal, Sequence
from uuid import uuid4
from weakref import WeakValueDictionary

from deeptutor.reading.models import ReadingError
from deeptutor.reading.ocr_evidence import (
    is_garbled_vertical_cjk_ocr as is_garbled_vertical_cjk_ocr,
)
from deeptutor.reading.ocr_evidence import usable_ocr
from deeptutor.reading.page_snapshots import OcrPageBase, apply_page_text, capture_ocr_base
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry, read_database

logger = logging.getLogger(__name__)

MAX_BATCH_OCR_PAGES = 30
DEFAULT_RENDER_DPI = 150
PAPER_RENDER_DPI = 200
CACHE_DB_FILENAME = "vision_ocr_cache.sqlite3"

_PAGE_SEMAPHORES: WeakValueDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    WeakValueDictionary()
)


def get_vlm_page_semaphore() -> asyncio.Semaphore:
    """Share the two available VLM slots among active tasks on the calling loop."""
    loop = asyncio.get_running_loop()
    sem = _PAGE_SEMAPHORES.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(2)
        _PAGE_SEMAPHORES[loop] = sem
    return sem


VisionCaller = Callable[[bytes, str, str], Awaitable[tuple[str, str]]]


def page_needs_vision_ocr(text: str, *, has_images: bool) -> bool:
    """Return True when a PDF page likely needs VLM OCR (scan, broken vertical OCR, or garbled math)."""
    from deeptutor.reading.formula_repair import classify_page_visual_need

    return classify_page_visual_need(text, has_images=has_images) != "clean"


def _normalize_bbox(bbox: Sequence[float] | None) -> tuple[float, float, float, float] | None:
    if bbox is None:
        return None
    if len(bbox) != 4:
        raise ReadingError("bbox must contain 4 numbers: [left, top, right, bottom].")
    try:
        vals = [float(v) for v in bbox]
    except (TypeError, ValueError) as exc:
        raise ReadingError("bbox values must be numeric.") from exc
    scale_div = 1000.0 if max(vals) > 1.5 else 1.0
    left, top, right, bottom = (max(0.0, min(1.0, v / scale_div)) for v in vals)
    if right <= left + 0.01 or bottom <= top + 0.01:
        raise ReadingError("bbox region is too small or inverted.")
    return (round(left, 4), round(top, 4), round(right, 4), round(bottom, 4))


def _bbox_key(bbox: tuple[float, float, float, float] | None) -> str:
    if bbox is None:
        return "full"
    return f"{bbox[0]:.4f},{bbox[1]:.4f},{bbox[2]:.4f},{bbox[3]:.4f}"


def render_pdf_page_png(
    pdf_path: Path,
    locator: int,
    *,
    bbox: Sequence[float] | None = None,
    dpi: int = DEFAULT_RENDER_DPI,
) -> bytes:
    """Render one PDF page (or normalized bbox crop) at ``dpi`` DPI as PNG bytes."""
    from deeptutor.services.pdf_backend import PdfRect, open_pdf

    if not pdf_path.is_file():
        raise ReadingError("Original PDF file is not available for visual OCR.")
    norm_bbox = _normalize_bbox(bbox)
    max_scale = 4.0 if norm_bbox is not None else 3.0
    scale = max(1.0, min(max_scale, float(dpi) / 72.0))
    with open_pdf(pdf_path) as doc:
        if locator < 1 or locator > len(doc):
            raise ReadingError(f"Page {locator} is out of range (1..{len(doc)}).")
        page = doc[locator - 1]
        if norm_bbox is not None:
            rect = page.rect
            crop_w = max(1.0, float(rect.width) * (norm_bbox[2] - norm_bbox[0]))
            crop_h = max(1.0, float(rect.height) * (norm_bbox[3] - norm_bbox[1]))
            max_side = max(crop_w, crop_h)
            if max_side * scale > 2400.0:
                scale = min(scale, 2400.0 / max_side)
        clip = PdfRect(*norm_bbox) if norm_bbox is not None else None
        return page.render_png(
            dpi=scale * 72,
            clip_norm=clip,
            max_pixels=2400 * 2400 if norm_bbox is not None else None,
        )


class VisionOcrCache:
    """Persistent SQLite cache for VLM PDF page & crop transcriptions."""

    def __init__(self, db_path: Path, *, legacy: Path | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        SQLiteStoreRegistry.initialize(
            self.db_path,
            "vision_ocr",
            1,
            self._init_schema,
            legacy=legacy,
            tables=("vision_page_ocr",),
        )

    def _connect(self) -> sqlite3.Connection:
        from deeptutor.services.storage.sqlite_conn import connect_sqlite

        return connect_sqlite(self.db_path, timeout=10.0, row_factory=sqlite3.Row)

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vision_page_ocr (
                    content_id TEXT NOT NULL,
                    page_no INTEGER NOT NULL,
                    bbox_key TEXT NOT NULL DEFAULT 'full',
                    page_hash TEXT NOT NULL,
                    ocr_markdown TEXT NOT NULL,
                    model_used TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (content_id, page_no, bbox_key, page_hash)
                )
                """
            )
            conn.commit()

    def get(
        self,
        *,
        content_id: str,
        page_no: int,
        bbox_key: str,
        page_hash: str,
    ) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT ocr_markdown, model_used, created_at
                FROM vision_page_ocr
                WHERE content_id = ? AND page_no = ? AND bbox_key = ? AND page_hash = ?
                """,
                (content_id, int(page_no), bbox_key, page_hash),
            ).fetchone()
        if row is None:
            return None
        return {
            "ocr_markdown": str(row["ocr_markdown"]),
            "model_used": str(row["model_used"]),
            "created_at": float(row["created_at"]),
        }

    def put(
        self,
        *,
        content_id: str,
        page_no: int,
        bbox_key: str,
        page_hash: str,
        ocr_markdown: str,
        model_used: str,
    ) -> None:
        now = time.time()
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO vision_page_ocr
                (content_id, page_no, bbox_key, page_hash, ocr_markdown, model_used, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    content_id,
                    int(page_no),
                    bbox_key,
                    page_hash,
                    ocr_markdown,
                    model_used,
                    now,
                ),
            )
            conn.commit()


def _cache_for_store(store: Any) -> VisionOcrCache:
    root = Path(store.root)
    return VisionOcrCache(root / "ai_artifact_cache.sqlite3", legacy=root / CACHE_DB_FILENAME)


def lookup_cached_page_ocr(
    reading_root: Path | str | None,
    source_digest_hex: str,
    page_no: int,
) -> dict[str, Any] | None:
    """Read-only lookup of a cached full-page VLM OCR result for KB indexing reuse.

    Matches both full 64-char SHA-256 digests (used by KB ``source_pages``) and
    16-char Reading content hashes (used by ``ReadingStore`` manifests) so pages
    already recognized in the Reader cost $0 when indexed into a knowledge base.
    Never creates a SQLite file on disk and always fails open to ``None``.
    """
    if not reading_root or not source_digest_hex or page_no < 1:
        return None
    root = Path(reading_root)
    db_path = root / "ai_artifact_cache.sqlite3"
    if not db_path.is_file():
        db_path = root / CACHE_DB_FILENAME
    if not db_path.is_file():
        return None
    digest = str(source_digest_hex).strip().lower()
    if len(digest) < 8:
        return None
    row = None
    for candidate in dict.fromkeys((db_path, root / CACHE_DB_FILENAME)):
        try:
            with read_database(candidate) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    """
                    SELECT ocr_markdown, model_used, created_at
                    FROM vision_page_ocr
                    WHERE content_id IN (?, ?)
                      AND page_no = ?
                      AND bbox_key = 'full'
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    (digest, digest[:16], int(page_no)),
                ).fetchone()
        except (FileNotFoundError, sqlite3.Error):
            continue
        if row is not None:
            break
    if row is None:
        return None
    markdown = str(row["ocr_markdown"] or "").strip()
    if not usable_ocr(markdown, str(row["model_used"])):
        return None
    return {
        "ocr_markdown": markdown,
        "model_used": str(row["model_used"] or "vlm"),
        "created_at": float(row["created_at"] or 0.0),
    }


def linked_kb_for_material(store: Any, material_id: str) -> str | None:
    """Best-effort lookup of a single linked KB for ``material_id`` (fail-open)."""
    try:
        from deeptutor.reading.page_index import linked_kb

        return linked_kb(store, material_id)
    except Exception:
        return None


def _vision_prompts(*, is_crop: bool, language: str, is_paper: bool = False) -> tuple[str, str]:
    zh = (language or "zh").lower().startswith("zh")
    if is_paper:
        if zh:
            sys_p = (
                "你是高精度中文试卷与作业 OCR 引擎。请忠实转写图片中的印刷题干、题号、分值、表格与数学/物理/化学公式"
                "（行内用 `$...$`，独立公式用 `$$...$$`，表格用标准 Markdown 表格），并严格遵守以下 5 条规则：\n"
                "1. 【严禁替学生改错】将学生手写解答、填空或方框订正放入 `【学生手写】...` 块中逐笔原样抄录，"
                "绝对禁止按数学常识自动修正学生写错的数字、运算符号或移项步骤；\n"
                "2. 【精确还原符号】严格区分 `÷` 与 `+`、负号与短横、上标指数与下标（含化学式角标），"
                "切勿将印刷指数或普通数字脑补替换为常见年份；\n"
                "3. 【纯图禁止脑补】对纯图选项、几何图形、电路图或实验装置图，严禁编造文字几何描述，"
                "仅输出简洁锚点（如 `[图：选项A]`、`[图：第11题图]`）；\n"
                "4. 【过滤页面噪音】忽略相邻折页边缘的残缺半句、纸背透字以及页眉页脚（如“第 X 页 共 Y 页”“保留版权”）；\n"
                "5. 【双栏阅读顺序】遇 A3/B4 双栏试卷，先完整从上到下转写左栏全部内容，再转写右栏全部内容。\n"
                "只输出干净的 Markdown 正文，不要添加额外评论或批改意见。"
            )
            usr_p = (
                "请严格按试卷 OCR 规则识别这张选区截图中的印刷题目与手写笔迹（切勿替学生改错）。"
                if is_crop
                else "请严格按试卷 OCR 规则完整转写这一整页试卷中的印刷题目、公式、表格与手写笔迹（切勿替学生改错）。"
            )
        else:
            sys_p = (
                "You are a high-precision exam paper and homework OCR engine. Transcribe printed stems, question numbers, "
                "marks, tables, and STEM formulas faithfully (`$...$` inline, `$$...$$` display, Markdown tables) following 5 rules:\n"
                "1. NEVER auto-correct student mistakes: wrap handwritten work in `[Student Handwriting] ...` verbatim.\n"
                "2. Preserve exact operators (`÷` vs `+`), signs, exponents, and chemical subscripts verbatim.\n"
                "3. For pure-figure options or diagrams, NEVER invent geometry descriptions; emit concise anchors like `[Figure: Option A]`.\n"
                "4. Ignore truncated adjacent-page edge bleed, bleed-through, and running page footers.\n"
                "5. For two-column sheets, transcribe the entire left column top-to-bottom before the right column.\n"
                "Output ONLY clean Markdown with no commentary."
            )
            usr_p = (
                "Transcribe this cropped exam region verbatim without correcting any student handwriting."
                if is_crop
                else "Transcribe this entire exam page verbatim without correcting any student handwriting."
            )
        return sys_p, usr_p

    if zh:
        sys_p = (
            "你是高精度学术教材与论文 OCR 引擎。请忠实转写图片中的全部文字、标题、表格与数学公式。"
            "行内公式用 `$...$`，独立公式用 `$$...$$`，表格用标准 Markdown 表格。"
            "不要添加额外解释或评论，只输出干净的 Markdown 正文。"
        )
        usr_p = (
            "请精准识别并转写这张选区截图中的文字与公式。"
            if is_crop
            else "请精准识别并转写这一整页文档中的文字、结构、表格与数学公式。"
        )
    else:
        sys_p = (
            "You are a high-precision academic textbook and paper OCR engine. "
            "Transcribe all headings, prose, tables, and mathematical formulas faithfully into clean Markdown. "
            "Use `$...$` for inline math, `$$...$$` for display math, and Markdown tables. "
            "Output ONLY the transcribed Markdown with no extra commentary."
        )
        usr_p = (
            "Transcribe all text and formulas in this cropped region accurately."
            if is_crop
            else "Transcribe all text, structure, tables, and math formulas on this page accurately."
        )
    return sys_p, usr_p


async def _default_vision_call(
    png_bytes: bytes,
    system_prompt: str,
    user_prompt: str,
) -> tuple[str, str] | None:
    """Invoke configured VLM client. Returns ``None`` when no VLM is configured."""
    from deeptutor.services.llm.vision_bridge import resolve_vision_client

    if not png_bytes:
        return None
    try:
        client, source_tag = resolve_vision_client()
    except Exception:
        logger.debug("Vision client unavailable", exc_info=True)
        return None
    if client is None:
        return None
    b64 = base64.b64encode(png_bytes).decode("ascii")
    data_url = f"data:image/png;base64,{b64}"
    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        },
    ]
    try:
        text = await asyncio.wait_for(
            client.complete_messages(
                messages,
                temperature=0.1,
                max_tokens=3000,
                require_image=True,
                allow_image_fallback=False,
            ),
            timeout=60.0,
        )
    except Exception:
        logger.debug("Image transcription unavailable", exc_info=True)
        return None
    model_name = str(getattr(getattr(client, "config", None), "model", "") or source_tag)
    return (text or "").strip(), model_name


def _commit_page_markdown(
    store: Any, material_id: str, base: OcrPageBase, markdown: str, *, force: bool = False
) -> dict[str, Any]:
    """Rebase only across independent page edits, under the publication lock."""
    with store._locked(material_id):
        manifest = store.manifest(material_id)
        conflict = {
            "ok": False,
            "applied": False,
            "conflict": True,
            "revision": manifest.revision,
            "markdown": markdown,
            "reason": "revision_conflict",
        }
        if (
            manifest.source_hash != base.source_hash
            or manifest.revision < base.revision
            or base.locator > manifest.unit_count
            or manifest.render_mode != "pdf"
        ):
            return conflict
        current = capture_ocr_base(store, material_id, base.locator)
        if current.page_text_hash != base.page_text_hash or current.edit_id != base.edit_id:
            return conflict
        digest = hashlib.sha256(markdown.encode()).hexdigest()
        if digest == current.page_text_hash and base.locator not in manifest.needs_vision_ocr_pages:
            return {"applied": True, "revision": current.revision}
        # Force can replace an edit known at launch, never one made in flight.
        if base.edit_id and not force:
            return {**conflict, "reason": "page_already_revised"}
        if not current.candidate and re.fullmatch(r"\s*\$\$(?:(?!\$\$).)+\$\$\s*", markdown, re.S):
            return {
                "ok": False,
                "applied": False,
                "reason": "region_required",
                "revision": current.revision,
                "markdown": markdown,
            }
        res = apply_page_text(
            store,
            material_id,
            locator=base.locator,
            text=markdown,
            expected_revision=current.revision,
            repair_id=uuid4().hex,
        )
        return {"applied": True, "revision": res["revision"]}


async def _recognize_page_core(
    store: Any,
    material_id: str,
    base: OcrPageBase,
    *,
    bbox: Sequence[float] | None = None,
    force: bool = False,
    language: str = "zh",
    mode: Literal["auto", "formula", "text", "vlm"] = "auto",
    vision_caller: VisionCaller | None = None,
    semaphore: asyncio.Semaphore | None = None,
) -> dict[str, Any]:
    locator = base.locator
    norm_bbox = _normalize_bbox(bbox)
    base_bkey = _bbox_key(norm_bbox)
    if mode == "formula" and norm_bbox is None:
        return {
            "ok": False,
            "cached": False,
            "vision_required": False,
            "region_required": True,
            "locator": locator,
            "bbox_key": base_bkey,
            "markdown": "",
            "model_used": "",
            "message": "Select a formula region first.",
        }
    content_id = base.source_hash or material_id
    is_paper = False
    try:
        manifest_obj = store.manifest(material_id)
        is_paper = getattr(manifest_obj, "material_kind", "general") == "paper"
    except Exception:
        is_paper = False
    render_dpi = PAPER_RENDER_DPI if is_paper else DEFAULT_RENDER_DPI
    raw_pdf = store.render_path(material_id)
    png_bytes = await asyncio.to_thread(
        render_pdf_page_png,
        raw_pdf,
        locator,
        bbox=norm_bbox,
        dpi=render_dpi,
    )
    page_hash = hashlib.sha256(png_bytes).hexdigest()
    cache = _cache_for_store(store)

    if not png_bytes:
        return {
            "ok": False,
            "cached": False,
            "vision_required": True,
            "locator": locator,
            "bbox_key": base_bkey,
            "page_hash": page_hash,
            "markdown": "",
            "model_used": "",
            "message": "No page image was rendered.",
        }
    if mode != "vlm" and vision_caller is None:
        if norm_bbox is None:
            offline_order: tuple[str, ...] = ("umi_ocr",)
        elif mode == "text":
            offline_order = ("umi_ocr", "formula_onnx")
        else:
            offline_order = ("formula_onnx", "umi_ocr")

        for engine_name in offline_order:
            engine_bkey = f"{engine_name}:{base_bkey}"
            if not force:
                hit = await asyncio.to_thread(
                    cache.get,
                    content_id=content_id,
                    page_no=locator,
                    bbox_key=engine_bkey,
                    page_hash=page_hash,
                )
                if hit and usable_ocr(
                    hit["ocr_markdown"], hit["model_used"], crop=norm_bbox is not None
                ):
                    return {
                        "ok": True,
                        "cached": True,
                        "vision_required": False,
                        "locator": locator,
                        "bbox_key": engine_bkey,
                        "markdown": hit["ocr_markdown"],
                        "model_used": hit["model_used"],
                        "page_hash": page_hash,
                    }

            if engine_name == "formula_onnx":
                try:
                    from deeptutor.services.ocr.formula_onnx import (
                        is_local_formula_ocr_available,
                        recognize_formula_png,
                    )

                    if is_local_formula_ocr_available():
                        ocr_res = await recognize_formula_png(png_bytes)
                        md = str(ocr_res.get("markdown") or "").strip()
                        if ocr_res.get("ok") and usable_ocr(md, crop=True):
                            model_tag = str(ocr_res.get("engine") or "rapid_latex_onnx")
                            await asyncio.to_thread(
                                cache.put,
                                content_id=content_id,
                                page_no=locator,
                                bbox_key=engine_bkey,
                                page_hash=page_hash,
                                ocr_markdown=md,
                                model_used=model_tag,
                            )
                            return {
                                "ok": True,
                                "cached": False,
                                "vision_required": False,
                                "locator": locator,
                                "bbox_key": engine_bkey,
                                "markdown": md,
                                "model_used": model_tag,
                                "page_hash": page_hash,
                            }
                except Exception:  # noqa: BLE001
                    logger.debug("Offline formula_onnx page OCR fallback skipped", exc_info=True)
            elif engine_name == "umi_ocr":
                try:
                    from deeptutor.services.ocr.umi_ocr import (
                        probe_umi_ocr,
                        recognize_image_via_umi_ocr,
                    )

                    probe = await probe_umi_ocr()
                    if probe.get("available"):
                        ocr_res = await recognize_image_via_umi_ocr(png_bytes)
                        md = str(ocr_res.get("markdown") or "").strip()
                        if ocr_res.get("ok") and usable_ocr(md, crop=norm_bbox is not None):
                            await asyncio.to_thread(
                                cache.put,
                                content_id=content_id,
                                page_no=locator,
                                bbox_key=engine_bkey,
                                page_hash=page_hash,
                                ocr_markdown=md,
                                model_used="umi_ocr",
                            )
                            return {
                                "ok": True,
                                "cached": False,
                                "vision_required": False,
                                "locator": locator,
                                "bbox_key": engine_bkey,
                                "markdown": md,
                                "model_used": "umi_ocr",
                                "page_hash": page_hash,
                            }
                except Exception:  # noqa: BLE001
                    logger.debug("Offline umi_ocr page OCR fallback skipped", exc_info=True)

    bkey = base_bkey
    if not force:
        hit = await asyncio.to_thread(
            cache.get,
            content_id=content_id,
            page_no=locator,
            bbox_key=bkey,
            page_hash=page_hash,
        )
        if hit and usable_ocr(hit["ocr_markdown"], hit["model_used"], crop=norm_bbox is not None):
            return {
                "ok": True,
                "cached": True,
                "vision_required": False,
                "locator": locator,
                "bbox_key": bkey,
                "markdown": hit["ocr_markdown"],
                "model_used": hit["model_used"],
                "page_hash": page_hash,
            }

    sys_p, usr_p = _vision_prompts(
        is_crop=norm_bbox is not None,
        language=language,
        is_paper=is_paper,
    )
    sem = semaphore or get_vlm_page_semaphore()
    async with sem:
        if vision_caller is not None:
            called = await vision_caller(png_bytes, sys_p, usr_p)
        else:
            called = await _default_vision_call(png_bytes, sys_p, usr_p)

    if called is None or not usable_ocr(*called, crop=norm_bbox is not None):
        zh = (language or "zh").lower().startswith("zh")
        return {
            "ok": False,
            "cached": False,
            "vision_required": True,
            "locator": locator,
            "bbox_key": bkey,
            "markdown": "",
            "model_used": "",
            "page_hash": page_hash,
            "message": (
                "未获得可用的图像转写。请重试或在「设置 → 模型与视觉」检查视觉模型。"
                if zh
                else "No usable image transcription. Retry or check the vision model in Settings."
            ),
        }

    markdown, model_used = called
    markdown = (markdown or "").strip()
    await asyncio.to_thread(
        cache.put,
        content_id=content_id,
        page_no=locator,
        bbox_key=bkey,
        page_hash=page_hash,
        ocr_markdown=markdown,
        model_used=model_used or "vlm",
    )
    return {
        "ok": True,
        "cached": False,
        "vision_required": False,
        "locator": locator,
        "bbox_key": bkey,
        "markdown": markdown,
        "model_used": model_used or "vlm",
        "page_hash": page_hash,
    }


async def ocr_pdf_page(
    store: Any,
    material_id: str,
    locator: int,
    *,
    bbox: Sequence[float] | None = None,
    force: bool = False,
    apply_to_store: bool = True,
    language: str = "zh",
    mode: Literal["auto", "formula", "text", "vlm"] = "auto",
    vision_caller: VisionCaller | None = None,
    semaphore: asyncio.Semaphore | None = None,
) -> dict[str, Any]:
    """Run lazy OCR on a single PDF page (or bbox crop) with engine-namespaced SQLite cache."""
    base = await asyncio.to_thread(capture_ocr_base, store, material_id, locator)
    result = await _recognize_page_core(
        store,
        material_id,
        base,
        bbox=bbox,
        force=force,
        language=language,
        mode=mode,
        vision_caller=vision_caller,
        semaphore=semaphore,
    )
    manifest = store.manifest(material_id)
    revision = manifest.revision
    applied = False
    fts_reindexed = False
    glossary_entry_count = 0
    if result["ok"] and apply_to_store and bbox is None:
        commit = await asyncio.to_thread(
            _commit_page_markdown, store, material_id, base, result["markdown"], force=force
        )
        result.update(commit)
        revision, applied = commit["revision"], commit["applied"]
    if applied:
        try:
            from deeptutor.reading.fts_index import ReadingFtsIndex

            fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
            await asyncio.to_thread(
                fts.sync_from_reading_store, store, allowed_material_ids={material_id}
            )
            fts_reindexed = True
        except Exception:  # noqa: BLE001
            logger.debug("Post-vision-OCR FTS5 refresh skipped", exc_info=True)
        try:
            from deeptutor.reading.symbol_glossary import get_symbol_glossary

            glossary = await asyncio.to_thread(
                get_symbol_glossary,
                store,
                material_id,
                force_rebuild=True,
            )
            glossary_entry_count = len(glossary.get("entries") or [])
        except Exception:  # noqa: BLE001
            logger.debug("Post-vision-OCR Symbol Glossary refresh skipped", exc_info=True)
    return {
        **result,
        "applied": applied,
        "revision": revision,
        "fts_reindexed": fts_reindexed,
        "glossary_entry_count": glossary_entry_count,
    }


async def ocr_pdf_batch(
    store: Any,
    material_id: str,
    locators: Sequence[int] | None = None,
    *,
    force: bool = False,
    language: str = "zh",
    vision_caller: VisionCaller | None = None,
    semaphore: asyncio.Semaphore | None = None,
) -> dict[str, Any]:
    """Batch-recognize flagged pages of a short PDF (strictly <= 30 pages)."""
    manifest = store.manifest(material_id)
    if manifest.render_mode != "pdf":
        raise ReadingError("Batch VLM OCR is only supported for PDF materials.")
    if manifest.unit_count > MAX_BATCH_OCR_PAGES:
        raise ReadingError(
            f"Batch VLM OCR is limited to short PDFs (<= {MAX_BATCH_OCR_PAGES} pages; "
            f"this PDF has {manifest.unit_count} pages). Use per-page VLM OCR instead."
        )

    if locators:
        targets = sorted(
            {int(p) for p in locators if isinstance(p, int) and 1 <= p <= manifest.unit_count}
        )
    elif manifest.needs_vision_ocr_pages:
        targets = list(manifest.needs_vision_ocr_pages)
    else:
        targets = list(range(1, manifest.unit_count + 1))

    if not targets:
        return {
            "ok": True,
            "total": 0,
            "succeeded": 0,
            "cache_hits": 0,
            "vision_required": False,
            "revision": manifest.revision,
            "pages": [],
        }

    sem = semaphore or get_vlm_page_semaphore()
    bases = await asyncio.to_thread(
        lambda: [capture_ocr_base(store, material_id, loc) for loc in targets]
    )
    raw_results = await asyncio.gather(
        *(
            _recognize_page_core(
                store,
                material_id,
                base,
                force=force,
                language=language,
                vision_caller=vision_caller,
                semaphore=sem,
            )
            for base in bases
        )
    )

    # Step 2: Commit successful full-page results sequentially to keep revision CAS conflict-free.
    pages_out: list[dict[str, Any]] = []
    succeeded = 0
    cache_hits = 0
    vision_required = False
    revision = manifest.revision
    for base, item in zip(bases, raw_results, strict=True):
        if item.get("vision_required"):
            vision_required = True
        if item.get("cached"):
            cache_hits += 1
        commit = {"applied": False, "revision": revision}
        if item.get("ok"):
            commit = await asyncio.to_thread(
                _commit_page_markdown, store, material_id, base, item["markdown"], force=force
            )
            revision = commit["revision"]
            succeeded += int(commit["applied"])
        pages_out.append({**item, **commit})

    fts_reindexed = False
    glossary_entry_count = 0
    if succeeded > 0:
        try:
            from deeptutor.reading.fts_index import ReadingFtsIndex

            fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
            await asyncio.to_thread(
                fts.sync_from_reading_store, store, allowed_material_ids={material_id}
            )
            fts_reindexed = True
        except Exception:  # noqa: BLE001
            logger.debug("Post-batch-OCR FTS5 refresh skipped", exc_info=True)
        try:
            from deeptutor.reading.symbol_glossary import get_symbol_glossary

            glossary = await asyncio.to_thread(
                get_symbol_glossary,
                store,
                material_id,
                force_rebuild=True,
            )
            glossary_entry_count = len(glossary.get("entries") or [])
        except Exception:  # noqa: BLE001
            logger.debug("Post-batch-OCR Symbol Glossary refresh skipped", exc_info=True)

    return {
        "ok": succeeded == len(targets) and not vision_required,
        "total": len(targets),
        "succeeded": succeeded,
        "cache_hits": cache_hits,
        "vision_required": vision_required,
        "revision": revision,
        "fts_reindexed": fts_reindexed,
        "glossary_entry_count": glossary_entry_count,
        "pages": pages_out,
    }


# ---------------------------------------------------------------------------
# Tier 1: Opt-in Local CPU RapidOCR (ONNX) Progressive OCR ($0, No 30-Page Cap)
# ---------------------------------------------------------------------------

LocalOcrCaller = Callable[[bytes], str]
_RAPIDOCR_ENGINE: Any = None
_RAPIDOCR_CHECKED = False


def is_local_ocr_available() -> bool:
    """Return True if optional local RapidOCR (ONNX) is importable in this Python env."""
    for mod in ("rapidocr_onnxruntime", "rapidocr"):
        try:
            __import__(mod)
            return True
        except ImportError:
            continue
    return False


def _get_rapidocr_engine() -> Any | None:
    global _RAPIDOCR_ENGINE, _RAPIDOCR_CHECKED
    if _RAPIDOCR_CHECKED:
        return _RAPIDOCR_ENGINE
    _RAPIDOCR_CHECKED = True
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

        _RAPIDOCR_ENGINE = RapidOCR()
        return _RAPIDOCR_ENGINE
    except ImportError:
        pass
    try:
        from rapidocr import RapidOCR  # type: ignore[import-not-found]

        _RAPIDOCR_ENGINE = RapidOCR()
        return _RAPIDOCR_ENGINE
    except ImportError:
        _RAPIDOCR_ENGINE = None
        return None


def _run_rapidocr_on_png(png_bytes: bytes) -> str:
    engine = _get_rapidocr_engine()
    if engine is None:
        raise RuntimeError("rapidocr_not_installed")
    result, *_ = engine(png_bytes)
    if not result:
        return ""
    lines: list[str] = []
    # RapidOCR returns list of [box, text, score] or object with `.txts`
    if hasattr(result, "txts") and result.txts:
        lines = [str(t).strip() for t in result.txts if str(t).strip()]
    elif isinstance(result, (list, tuple)):
        for row in result:
            if isinstance(row, (list, tuple)) and len(row) >= 2:
                txt = str(row[1] or "").strip()
                if txt:
                    lines.append(txt)
    return "\n".join(lines).strip()


async def _local_page(
    store: Any,
    material_id: str,
    loc: int,
    *,
    cache: VisionOcrCache,
    caller: LocalOcrCaller,
    dpi: int,
    force: bool,
) -> dict[str, Any]:
    base = await asyncio.to_thread(capture_ocr_base, store, material_id, loc)
    png_bytes = await asyncio.to_thread(
        render_pdf_page_png, store.render_path(material_id), loc, dpi=max(120, min(220, int(dpi)))
    )
    key = {
        "content_id": base.source_hash or material_id,
        "page_no": loc,
        "bbox_key": f"local_ocr:{int(dpi)}:full",
        "page_hash": hashlib.sha256(png_bytes).hexdigest(),
    }
    hit = None if force else await asyncio.to_thread(cache.get, **key)
    cached = bool(hit and usable_ocr(hit["ocr_markdown"], hit["model_used"]))
    markdown = (
        hit["ocr_markdown"]
        if cached
        else (await asyncio.to_thread(caller, png_bytes) or "").strip()
    )
    result = {
        "ok": False,
        "applied": False,
        "cached": cached,
        "revision": base.revision,
        "locator": loc,
        "model_used": "rapidocr-onnx",
    }
    if png_bytes and usable_ocr(markdown):
        if not cached:
            await asyncio.to_thread(
                cache.put, **key, ocr_markdown=markdown, model_used="rapidocr-onnx"
            )
        commit = await asyncio.to_thread(
            _commit_page_markdown, store, material_id, base, markdown, force=force
        )
        result.update(commit, ok=commit["applied"])
    return result


async def local_ocr_pdf_batch(
    store: Any,
    material_id: str,
    locators: Sequence[int] | None = None,
    *,
    force: bool = False,
    dpi: int = DEFAULT_RENDER_DPI,
    max_pages_per_run: int = 500,
    language: str = "zh",
    local_ocr_caller: LocalOcrCaller | None = None,
) -> dict[str, Any]:
    """Tier-1 progressive local CPU OCR ($0, supports 400+ page scanned textbooks).

    Unlike paid VLM batch OCR (capped at 30 pages to prevent runaway API spend),
    local ONNX OCR runs completely offline at $0, caches every page in SQLite,
    commits progressively to ``ReadingStore``, and refreshes ``ReadingFtsIndex``.
    """
    from deeptutor.runtime.resource_guard import get_resource_guard

    get_resource_guard().reject_if_critical()
    manifest = store.manifest(material_id)
    if manifest.render_mode != "pdf":
        raise ReadingError("Local OCR is only supported for PDF materials.")

    if local_ocr_caller is None and not is_local_ocr_available():
        zh = str(language or "zh").lower().startswith("zh")
        return {
            "ok": False,
            "local_ocr_available": False,
            "message": (
                "当前环境未启用本地离线批量识别。请直接点击「智能修复本页」按需修复，或在「设置 → AI 模型」中绑定视觉模型。"
                if zh
                else "Offline bulk recognition is not enabled on this device. Use Smart Repair on the current page, or connect a Vision model in Settings -> AI Models."
            ),
            "total": 0,
            "succeeded": 0,
            "cache_hits": 0,
            "revision": manifest.revision,
            "pages": [],
        }

    if locators:
        targets = sorted(
            {int(p) for p in locators if isinstance(p, int) and 1 <= p <= manifest.unit_count}
        )
    elif manifest.needs_vision_ocr_pages:
        targets = list(manifest.needs_vision_ocr_pages)
    else:
        targets = list(range(1, manifest.unit_count + 1))

    cap = max(1, min(1000, int(max_pages_per_run)))
    targets = targets[:cap]
    if not targets:
        return {
            "ok": True,
            "local_ocr_available": True,
            "total": 0,
            "succeeded": 0,
            "cache_hits": 0,
            "revision": manifest.revision,
            "pages": [],
        }

    cache = _cache_for_store(store)
    caller = local_ocr_caller or _run_rapidocr_on_png

    pages_out: list[dict[str, Any]] = []
    succeeded = 0
    cache_hits = 0
    revision = manifest.revision

    for loc in targets:
        item = await _local_page(
            store, material_id, loc, cache=cache, caller=caller, dpi=dpi, force=force
        )
        revision = item["revision"]
        succeeded += int(item["applied"])
        cache_hits += int(item["cached"])
        pages_out.append(item)

    if succeeded > 0:
        try:
            from deeptutor.reading.fts_index import ReadingFtsIndex

            fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
            await asyncio.to_thread(
                fts.sync_from_reading_store, store, allowed_material_ids={material_id}
            )
        except Exception:  # noqa: BLE001
            logger.debug("Post-local-OCR FTS5 refresh skipped", exc_info=True)

    return {
        "ok": succeeded > 0,
        "local_ocr_available": True,
        "total": len(targets),
        "succeeded": succeeded,
        "cache_hits": cache_hits,
        "revision": revision,
        "pages": pages_out,
    }


# ---------------------------------------------------------------------------
# WP-B2: Non-Blocking Background Tier-1 Local OCR Job Queue (Start/Status/Cancel)
# ---------------------------------------------------------------------------

_LOCAL_OCR_JOBS: dict[str, dict[str, Any]] = {}
_LOCAL_OCR_TASKS: dict[str, asyncio.Task[None]] = {}


_PROCESS_STARTED_AT = time.time()


def _catalog_db_for_store(store: Any) -> Path:
    return Path(store.root) / "_catalog.sqlite3"


def _ensure_local_ocr_jobs_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS local_ocr_jobs (
            material_id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL,
            status TEXT NOT NULL,
            targets_json TEXT NOT NULL,
            completed_pages_json TEXT NOT NULL,
            dpi INTEGER NOT NULL,
            force INTEGER NOT NULL DEFAULT 0,
            revision INTEGER NOT NULL DEFAULT 0,
            pid INTEGER NOT NULL DEFAULT 0,
            process_started_at REAL NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL
        )
        """
    )


def _persist_local_ocr_job(
    store: Any,
    state: dict[str, Any],
    *,
    targets: Sequence[int],
    completed_pages: Sequence[int],
    dpi: int,
    force: bool,
) -> None:
    from deeptutor.services.storage.sqlite_conn import connect_sqlite

    db_path = _catalog_db_for_store(store)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(connect_sqlite(db_path, timeout=10.0)) as conn, conn:
            _ensure_local_ocr_jobs_table(conn)
            conn.execute(
                """
                INSERT INTO local_ocr_jobs (
                    material_id, job_id, status, targets_json, completed_pages_json,
                    dpi, force, revision, pid, process_started_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(material_id) DO UPDATE SET
                    job_id=excluded.job_id,
                    status=excluded.status,
                    targets_json=excluded.targets_json,
                    completed_pages_json=excluded.completed_pages_json,
                    dpi=excluded.dpi,
                    force=excluded.force,
                    revision=excluded.revision,
                    pid=excluded.pid,
                    process_started_at=excluded.process_started_at,
                    updated_at=excluded.updated_at
                """,
                (
                    str(state["material_id"]),
                    str(state["job_id"]),
                    str(state["status"]),
                    json.dumps(list(targets)),
                    json.dumps(sorted(set(int(p) for p in completed_pages))),
                    int(dpi),
                    1 if force else 0,
                    int(state.get("revision", 0)),
                    os.getpid(),
                    _PROCESS_STARTED_AT,
                    float(state.get("updated_at", time.time())),
                ),
            )
    except sqlite3.Error:
        logger.debug(
            "Could not persist local_ocr_jobs checkpoint for %s",
            state.get("material_id"),
            exc_info=True,
        )


def list_interrupted_local_ocr_jobs(store: Any) -> list[dict[str, Any]]:
    """List durable local_ocr_jobs that have not finished yet (for crash/resume continuation)."""
    from deeptutor.services.storage.sqlite_conn import connect_sqlite

    db_path = _catalog_db_for_store(store)
    if not db_path.is_file():
        return []
    try:
        with closing(connect_sqlite(db_path, timeout=5.0, row_factory=sqlite3.Row)) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_ocr_jobs'"
            ).fetchone():
                return []
            rows = conn.execute(
                "SELECT * FROM local_ocr_jobs WHERE status IN ('running', 'paused') ORDER BY updated_at ASC"
            ).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                targets = json.loads(row["targets_json"] or "[]")
                completed = set(json.loads(row["completed_pages_json"] or "[]"))
                remaining = [int(p) for p in targets if int(p) not in completed]
                if not remaining:
                    continue
                out.append(
                    {
                        "material_id": str(row["material_id"]),
                        "job_id": str(row["job_id"]),
                        "status": str(row["status"]),
                        "targets": targets,
                        "completed_pages": sorted(completed),
                        "remaining_pages": remaining,
                        "dpi": int(row["dpi"]),
                        "force": bool(row["force"]),
                        "revision": int(row["revision"]),
                        "updated_at": float(row["updated_at"]),
                    }
                )
            return out
    except (sqlite3.Error, ValueError):
        return []


async def resume_interrupted_local_ocr_jobs(
    store: Any | None = None,
    *,
    local_ocr_caller: LocalOcrCaller | None = None,
) -> list[dict[str, Any]]:
    """Resume interrupted local_ocr_jobs from their saved page checkpoint when ResourceGuard is NORMAL."""
    from deeptutor.runtime.resource_guard import get_resource_guard

    if get_resource_guard().is_background_paused():
        return []
    if store is None:
        try:
            from deeptutor.reading.store import ReadingStore
            from deeptutor.services.path_service import get_path_service

            store = ReadingStore(get_path_service().get_workspace_feature_dir("reading"))
        except Exception:
            return []
    resumed: list[dict[str, Any]] = []
    for record in list_interrupted_local_ocr_jobs(store):
        mid = record["material_id"]
        active_task = _LOCAL_OCR_TASKS.get(mid)
        if active_task is not None and not active_task.done():
            continue
        try:
            snap = await start_local_ocr_job(
                store,
                mid,
                locators=record["remaining_pages"],
                force=record["force"],
                dpi=record["dpi"],
                local_ocr_caller=local_ocr_caller,
            )
            resumed.append(snap)
        except Exception:
            logger.debug("Skipping resume of local_ocr_job %s", mid, exc_info=True)
    return resumed


def _snapshot_job(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "job_id": str(state["job_id"]),
        "material_id": str(state["material_id"]),
        "status": str(state["status"]),
        "local_ocr_available": bool(state.get("local_ocr_available", True)),
        "total": int(state.get("total", 0)),
        "processed": int(state.get("processed", 0)),
        "succeeded": int(state.get("succeeded", 0)),
        "cache_hits": int(state.get("cache_hits", 0)),
        "revision": int(state.get("revision", 0)),
        "message": str(state.get("message", "")),
        "unapplied": dict(state.get("unapplied", {})),
        "started_at": float(state.get("started_at", 0.0)),
        "updated_at": float(state.get("updated_at", 0.0)),
    }


def get_local_ocr_job(material_id: str) -> dict[str, Any] | None:
    """Return latest background local OCR job snapshot for ``material_id``."""
    state = _LOCAL_OCR_JOBS.get(str(material_id))
    return _snapshot_job(state) if state is not None else None


def cancel_local_ocr_job(material_id: str) -> dict[str, Any]:
    """Cancel an active background local OCR job for ``material_id``."""
    mid = str(material_id)
    state = _LOCAL_OCR_JOBS.get(mid)
    if state is None:
        return {"material_id": mid, "status": "idle", "cancelled": False}
    state["cancel_requested"] = True
    if state["status"] == "running":
        state["status"] = "cancelled"
        state["updated_at"] = time.time()
    task = _LOCAL_OCR_TASKS.get(mid)
    if task is not None and not task.done():
        task.cancel()
    return {**_snapshot_job(state), "cancelled": True}


async def start_local_ocr_job(
    store: Any,
    material_id: str,
    locators: Sequence[int] | None = None,
    *,
    force: bool = False,
    dpi: int = DEFAULT_RENDER_DPI,
    max_pages_per_run: int = 500,
    language: str = "zh",
    local_ocr_caller: LocalOcrCaller | None = None,
) -> dict[str, Any]:
    """Start (or return active) non-blocking background Tier-1 local OCR job."""
    from deeptutor.runtime.resource_guard import get_resource_guard

    get_resource_guard().reject_if_critical()
    manifest = store.manifest(material_id)
    if manifest.render_mode != "pdf":
        raise ReadingError("Local OCR is only supported for PDF materials.")

    existing = _LOCAL_OCR_JOBS.get(material_id)
    existing_task = _LOCAL_OCR_TASKS.get(material_id)
    if (
        existing is not None
        and existing.get("status") == "running"
        and existing_task
        and not existing_task.done()
    ):
        return _snapshot_job(existing)

    now = time.time()
    if local_ocr_caller is None and not is_local_ocr_available():
        zh = str(language or "zh").lower().startswith("zh")
        unavailable = {
            "job_id": uuid4().hex[:12],
            "material_id": material_id,
            "status": "unavailable",
            "local_ocr_available": False,
            "total": 0,
            "processed": 0,
            "succeeded": 0,
            "cache_hits": 0,
            "revision": manifest.revision,
            "message": (
                "当前环境未启用本地离线批量识别。请直接点击「智能修复本页」按需修复，或在「设置 → AI 模型」中绑定视觉模型。"
                if zh
                else "Offline bulk recognition is not enabled on this device. Use Smart Repair on the current page, or connect a Vision model in Settings -> AI Models."
            ),
            "started_at": now,
            "updated_at": now,
            "cancel_requested": False,
        }
        _LOCAL_OCR_JOBS[material_id] = unavailable
        return _snapshot_job(unavailable)

    if locators:
        targets = sorted(
            {int(p) for p in locators if isinstance(p, int) and 1 <= p <= manifest.unit_count}
        )
    elif manifest.needs_vision_ocr_pages:
        targets = list(manifest.needs_vision_ocr_pages)
    else:
        targets = list(range(1, manifest.unit_count + 1))

    cap = max(1, min(1000, int(max_pages_per_run)))
    targets = targets[:cap]
    state: dict[str, Any] = {
        "job_id": uuid4().hex[:12],
        "material_id": material_id,
        "status": "running" if targets else "completed",
        "local_ocr_available": True,
        "total": len(targets),
        "processed": 0,
        "succeeded": 0,
        "cache_hits": 0,
        "revision": manifest.revision,
        "message": "",
        "started_at": now,
        "updated_at": now,
        "cancel_requested": False,
    }
    _LOCAL_OCR_JOBS[material_id] = state
    if not targets:
        return _snapshot_job(state)

    cache = _cache_for_store(store)
    caller = local_ocr_caller or _run_rapidocr_on_png
    completed_pages: list[int] = []
    _persist_local_ocr_job(
        store,
        state,
        targets=targets,
        completed_pages=completed_pages,
        dpi=int(dpi),
        force=bool(force),
    )

    async def _runner() -> None:
        from deeptutor.runtime.resource_guard import get_resource_guard

        try:
            for loc in targets:
                if state.get("cancel_requested"):
                    state["status"] = "cancelled"
                    state["updated_at"] = time.time()
                    _persist_local_ocr_job(
                        store,
                        state,
                        targets=targets,
                        completed_pages=completed_pages,
                        dpi=int(dpi),
                        force=bool(force),
                    )
                    return
                if get_resource_guard().is_background_paused():
                    state["status"] = "paused"
                    state["updated_at"] = time.time()
                    _persist_local_ocr_job(
                        store,
                        state,
                        targets=targets,
                        completed_pages=completed_pages,
                        dpi=int(dpi),
                        force=bool(force),
                    )
                    await get_resource_guard().wait_background_slot()
                    state["status"] = "running"
                item = await _local_page(
                    store, material_id, loc, cache=cache, caller=caller, dpi=dpi, force=force
                )
                state["revision"] = item["revision"]
                state["succeeded"] += int(item["applied"])
                state["cache_hits"] += int(item["cached"])
                if item.get("reason"):
                    state.setdefault("unapplied", {})[loc] = item
                completed_pages.append(loc)
                state["processed"] += 1
                state["updated_at"] = time.time()
                await asyncio.to_thread(
                    _persist_local_ocr_job,
                    store,
                    state,
                    targets=targets,
                    completed_pages=completed_pages,
                    dpi=int(dpi),
                    force=bool(force),
                )

            if state["succeeded"] > 0:
                try:
                    from deeptutor.reading.fts_index import ReadingFtsIndex

                    fts = ReadingFtsIndex(db_path=Path(store.root) / "reading_fts.sqlite3")
                    await asyncio.to_thread(
                        fts.sync_from_reading_store, store, allowed_material_ids={material_id}
                    )
                except Exception:  # noqa: BLE001
                    logger.debug("Post-background-OCR FTS5 refresh skipped", exc_info=True)
            state["status"] = "completed"
            state["updated_at"] = time.time()
            await asyncio.to_thread(
                _persist_local_ocr_job,
                store,
                state,
                targets=targets,
                completed_pages=completed_pages,
                dpi=int(dpi),
                force=bool(force),
            )
        except asyncio.CancelledError:
            state["status"] = "cancelled"
            state["updated_at"] = time.time()
            _persist_local_ocr_job(
                store,
                state,
                targets=targets,
                completed_pages=completed_pages,
                dpi=int(dpi),
                force=bool(force),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Background local OCR job failed for %s: %s", material_id, exc)
            state["status"] = "failed"
            state["message"] = "Background recognition stopped before completion."
            state["updated_at"] = time.time()
            _persist_local_ocr_job(
                store,
                state,
                targets=targets,
                completed_pages=completed_pages,
                dpi=int(dpi),
                force=bool(force),
            )

    _LOCAL_OCR_TASKS[material_id] = asyncio.create_task(_runner())
    return _snapshot_job(state)
