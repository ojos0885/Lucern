"""Clean-room zero-AGPL formula-anchored in-place PDF bilingual overlay backend."""

from __future__ import annotations

import asyncio
from contextlib import closing
import hashlib
import inspect
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
import statistics
import time
from typing import TYPE_CHECKING, Any, Literal

from deeptutor.reading.bilingual_translate import (
    _BILINGUAL_STEM_GLOSSARY_EN,
    _BILINGUAL_STEM_GLOSSARY_ZH,
    _extract_single_retry_translation,
    _math_token_multiset,
    _parse_id_keyed_translations,
    preescape_isolated_currency_dollars,
    protect_math_spans,
    restore_math_spans_checked,
)
from deeptutor.reading.models import ReadingError
from deeptutor.services.parsing.cache import (
    find_content_dir,
    lookup_best_ready,
    source_digest_from_path,
)
from deeptutor.services.path_service import get_path_service
from deeptutor.services.rag.source_pages import _PAGE_FURNITURE_TYPES
from deeptutor.services.storage.sqlite_conn import connect_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

if TYPE_CHECKING:
    from deeptutor.reading.store import ReadingStore

logger = logging.getLogger(__name__)

_PROTECTED_BLOCK_TYPES: frozenset[str] = frozenset(
    {"interline_equation", "image", "table", "figure", "equation"}
)
_TRANSLATABLE_BLOCK_TYPES: frozenset[str] = frozenset(
    {"text", "title", "list", "caption", "footnote"}
)
_MAX_BATCH_BLOCKS = 20


def _overlay_cache_db_path() -> Path:
    ps = get_path_service()
    ws_getter = getattr(ps, "get_workspace_dir", None)
    base = Path(ws_getter()) if callable(ws_getter) else Path(ps.get_settings_dir())
    return base / "reading" / "ai_artifact_cache.sqlite3"


class _BilingualOverlayCache:
    """SQLite cache for per-page formula-anchored bilingual overlay blocks."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else _overlay_cache_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        SQLiteStoreRegistry.initialize(
            self.db_path,
            "bilingual_overlay_cache",
            1,
            self._init_schema,
        )

    def _connect(self) -> sqlite3.Connection:
        return connect_sqlite(self.db_path, timeout=15.0, row_factory=sqlite3.Row)

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS page_bilingual_overlay_cache (
                    pdf_sha256             TEXT NOT NULL,
                    page_1based            INTEGER NOT NULL CHECK (page_1based >= 1),
                    target_lang            TEXT NOT NULL CHECK (target_lang IN ('zh','en')),
                    layout_source          TEXT NOT NULL CHECK (layout_source IN ('mineru_middle','pdf_backend_fallback')),
                    layout_hash            TEXT NOT NULL,
                    blocks_json            TEXT NOT NULL,
                    created_at             REAL NOT NULL,
                    updated_at             REAL NOT NULL,
                    PRIMARY KEY (pdf_sha256, page_1based, target_lang, layout_hash)
                );
                CREATE INDEX IF NOT EXISTS idx_bilingual_overlay_lookup
                    ON page_bilingual_overlay_cache(pdf_sha256, page_1based, target_lang, updated_at DESC);
                """
            )

    def get_overlay(
        self,
        pdf_sha256: str,
        page_1based: int,
        target_lang: str,
        layout_hash: str | None = None,
    ) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            if layout_hash is not None:
                row = conn.execute(
                    """SELECT pdf_sha256, page_1based, target_lang, layout_source,
                              layout_hash, blocks_json, created_at, updated_at
                       FROM page_bilingual_overlay_cache
                       WHERE pdf_sha256=? AND page_1based=? AND target_lang=? AND layout_hash=?""",
                    (pdf_sha256, int(page_1based), target_lang, layout_hash),
                ).fetchone()
            else:
                row = conn.execute(
                    """SELECT pdf_sha256, page_1based, target_lang, layout_source,
                              layout_hash, blocks_json, created_at, updated_at
                       FROM page_bilingual_overlay_cache
                       WHERE pdf_sha256=? AND page_1based=? AND target_lang=?
                       ORDER BY updated_at DESC LIMIT 1""",
                    (pdf_sha256, int(page_1based), target_lang),
                ).fetchone()
        if row is None:
            return None
        try:
            blocks = json.loads(str(row["blocks_json"]))
        except ValueError:
            return None
        if not isinstance(blocks, list):
            return None
        return {
            "pdf_sha256": str(row["pdf_sha256"]),
            "page_1based": int(row["page_1based"]),
            "target_lang": str(row["target_lang"]),
            "layout_source": str(row["layout_source"]),
            "layout_hash": str(row["layout_hash"]),
            "blocks": blocks,
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }

    def put_overlay(
        self,
        pdf_sha256: str,
        page_1based: int,
        target_lang: str,
        layout_source: str,
        layout_hash: str,
        blocks: list[dict[str, Any]],
    ) -> None:
        now = time.time()
        payload = json.dumps(blocks, ensure_ascii=False, separators=(",", ":"))
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """INSERT INTO page_bilingual_overlay_cache
                   (pdf_sha256, page_1based, target_lang, layout_source, layout_hash,
                    blocks_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(pdf_sha256, page_1based, target_lang, layout_hash)
                   DO UPDATE SET
                       layout_source=excluded.layout_source,
                       blocks_json=excluded.blocks_json,
                       updated_at=excluded.updated_at""",
                (
                    pdf_sha256,
                    int(page_1based),
                    target_lang,
                    layout_source,
                    layout_hash,
                    payload,
                    now,
                    now,
                ),
            )


def _normalize_bbox_to_01(raw_bbox: Any, page_w: float, page_h: float) -> list[float] | None:
    if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
        return None
    if page_w <= 0 or page_h <= 0:
        return None
    try:
        vals = [float(v) for v in raw_bbox]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    x0 = max(0.0, min(1.0, vals[0] / page_w))
    y0 = max(0.0, min(1.0, vals[1] / page_h))
    x1 = max(0.0, min(1.0, vals[2] / page_w))
    y1 = max(0.0, min(1.0, vals[3] / page_h))
    if x1 <= x0 or y1 <= y0:
        return None
    return [round(x0, 6), round(y0, 6), round(x1, 6), round(y1, 6)]


def _has_math_delimiters(text: str) -> bool:
    s = text.strip()
    if len(s) >= 4 and s.startswith("$$") and s.endswith("$$"):
        return True
    if len(s) >= 2 and s.startswith("$") and s.endswith("$"):
        return True
    if s.startswith(r"\(") and s.endswith(r"\)"):
        return True
    if s.startswith(r"\[") and s.endswith(r"\]"):
        return True
    return False


def _join_span_pieces(pieces: list[str]) -> str:
    out = ""
    for piece in pieces:
        if not piece:
            continue
        if not out:
            out = piece
            continue
        prev_last = out[-1]
        cur_first = piece[0]
        if prev_last.isspace() or cur_first.isspace():
            out += piece
        elif cur_first in ",.;:!?)]}":
            out += piece
        elif prev_last in "([{":
            out += piece
        elif prev_last.isascii() and cur_first.isascii():
            out += " " + piece
        elif (prev_last == "$" and not cur_first.isspace()) or (
            cur_first == "$" and not prev_last.isspace()
        ):
            out += " " + piece
        else:
            out += piece
    return out


def _extract_lines_from_mineru_block(block: dict[str, Any]) -> list[dict[str, Any]]:
    lines = block.get("lines")
    if isinstance(lines, list) and lines:
        return [ln for ln in lines if isinstance(ln, dict)]
    sub_blocks = block.get("blocks")
    if isinstance(sub_blocks, list):
        collected: list[dict[str, Any]] = []
        for sub in sub_blocks:
            if isinstance(sub, dict):
                collected.extend(_extract_lines_from_mineru_block(sub))
        return collected
    return []


def _extract_mineru_block_text(block: dict[str, Any]) -> str:
    lines = _extract_lines_from_mineru_block(block)
    line_texts: list[str] = []
    for ln in lines:
        spans = ln.get("spans")
        if isinstance(spans, list) and spans:
            pieces: list[str] = []
            for sp in spans:
                if not isinstance(sp, dict):
                    continue
                stype = str(sp.get("type") or "text").strip().lower()
                raw_val = sp.get("content")
                if raw_val is None:
                    raw_val = sp.get("text")
                if raw_val is None:
                    raw_val = sp.get("latex")
                val = str(raw_val or "")
                if not val:
                    continue
                if stype == "inline_equation":
                    stripped = val.strip()
                    if stripped:
                        val = stripped if _has_math_delimiters(stripped) else f"${stripped}$"
                pieces.append(val)
            joined_line = _join_span_pieces(pieces).strip()
            if joined_line:
                line_texts.append(joined_line)
        else:
            direct = ln.get("content") or ln.get("text") or ""
            if isinstance(direct, str) and direct.strip():
                line_texts.append(direct.strip())
    if line_texts:
        raw_joined = "\n".join(line_texts)
        raw_joined = re.sub(r"-\n([A-Za-z])", r"\1", raw_joined)
        return re.sub(r"\s*\n\s*", " ", raw_joined).strip()
    for key in ("content", "text"):
        val = block.get(key)
        if isinstance(val, str) and val.strip():
            return re.sub(r"\s+", " ", val).strip()
    return ""


def extract_mineru_layout_blocks(
    source_digest: str,
    page_1based: int,
) -> dict[str, Any] | None:
    """Path A: extract normalized layout blocks from cached MinerU ``*_middle.json``."""
    workdir = lookup_best_ready(source_digest)
    if workdir is None:
        return None
    content_dir = find_content_dir(workdir)
    middle_files = sorted(content_dir.glob("*_middle.json"))
    if not middle_files:
        middle_files = sorted(workdir.rglob("*_middle.json"))
    if not middle_files:
        return None

    try:
        data = json.loads(middle_files[0].read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return None

    pages: Any = None
    if isinstance(data, dict):
        pages = data.get("pdf_info")
    elif isinstance(data, list):
        pages = data
    if not isinstance(pages, list) or not pages:
        return None

    target_idx = int(page_1based) - 1
    if target_idx < 0:
        return None

    page_obj: dict[str, Any] | None = None
    for candidate in pages:
        if isinstance(candidate, dict) and candidate.get("page_idx") == target_idx:
            page_obj = candidate
            break
    if page_obj is None and target_idx < len(pages) and isinstance(pages[target_idx], dict):
        if pages[target_idx].get("page_idx") is None:
            page_obj = pages[target_idx]
    if page_obj is None:
        return None

    page_size = page_obj.get("page_size")
    if not isinstance(page_size, (list, tuple)) or len(page_size) != 2:
        return None
    try:
        page_w = float(page_size[0])
        page_h = float(page_size[1])
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(page_w) and math.isfinite(page_h) and page_w > 0 and page_h > 0):
        return None

    para_blocks = page_obj.get("para_blocks")
    if not isinstance(para_blocks, list):
        return {"scan_only": True, "blocks": []}

    raw_items: list[dict[str, Any]] = []
    line_heights: list[float] = []

    for idx, blk in enumerate(para_blocks):
        if not isinstance(blk, dict):
            continue
        raw_type = str(blk.get("type") or "").strip().lower()
        if raw_type in _PAGE_FURNITURE_TYPES or raw_type == "discarded":
            continue
        bbox_norm = _normalize_bbox_to_01(blk.get("bbox"), page_w, page_h)
        if bbox_norm is None:
            continue

        if raw_type in _PROTECTED_BLOCK_TYPES:
            # Keep top-level container blocks intact as protected zones without recursing.
            raw_items.append(
                {
                    "block_id": f"m_p{page_1based}_b{idx}",
                    "block_type": raw_type,
                    "bbox_norm_01": bbox_norm,
                    "protected_zone": True,
                    "text": "",
                    "font_size_ratio": 1.0,
                    "_max_line_h": None,
                }
            )
            continue

        if raw_type in _TRANSLATABLE_BLOCK_TYPES:
            mapped_type = raw_type
        elif raw_type in {"paragraph", "aside_text"}:
            mapped_type = "text"
        elif raw_type == "ref_text":
            mapped_type = "list"
        else:
            mapped_type = "text"

        text = _extract_mineru_block_text(blk)
        if not text:
            continue

        blk_lines = _extract_lines_from_mineru_block(blk)
        blk_line_hs: list[float] = []
        for ln in blk_lines:
            lb = ln.get("bbox")
            if isinstance(lb, (list, tuple)) and len(lb) == 4:
                try:
                    lh = float(lb[3]) - float(lb[1])
                    if math.isfinite(lh) and lh > 0:
                        blk_line_hs.append(lh)
                        line_heights.append(lh)
                except (TypeError, ValueError):
                    pass

        raw_items.append(
            {
                "block_id": f"m_p{page_1based}_b{idx}",
                "block_type": mapped_type,
                "bbox_norm_01": bbox_norm,
                "protected_zone": False,
                "text": text,
                "font_size_ratio": 1.0,
                "_max_line_h": max(blk_line_hs) if blk_line_hs else None,
            }
        )

    if not raw_items:
        return {"scan_only": True, "blocks": []}

    median_lh = statistics.median(line_heights) if line_heights else 0.0
    blocks_out: list[dict[str, Any]] = []
    for item in raw_items:
        max_lh = item.pop("_max_line_h", None)
        if not item["protected_zone"] and median_lh > 0 and max_lh:
            item["font_size_ratio"] = max(0.25, round(max_lh / median_lh, 3))
        blocks_out.append(item)

    return {"scan_only": False, "blocks": blocks_out}


def clip_translatable_blocks_against_protected(
    blocks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Clip translatable boxes against protected zones (>2% overlap) and compute ``safe_gap_below_norm``."""
    out: list[dict[str, Any]] = []
    for blk in blocks:
        copied = dict(blk)
        copied["bbox_norm_01"] = [float(v) for v in blk["bbox_norm_01"]]
        copied["protected_zone"] = bool(blk.get("protected_zone"))
        out.append(copied)

    protected_boxes = [b["bbox_norm_01"] for b in out if b["protected_zone"]]

    for blk in out:
        if blk["protected_zone"]:
            continue
        orig_x0, orig_y0, orig_x1, orig_y1 = blk["bbox_norm_01"]
        x0, y0, x1, y1 = orig_x0, orig_y0, orig_x1, orig_y1

        for px0, py0, px1, py1 in protected_boxes:
            area = max(1e-12, (x1 - x0) * max(0.0, y1 - y0))
            ix0 = max(x0, px0)
            iy0 = max(y0, py0)
            ix1 = min(x1, px1)
            iy1 = min(y1, py1)
            if ix1 > ix0 and iy1 > iy0:
                overlap_ratio = ((ix1 - ix0) * (iy1 - iy0)) / area
                if overlap_ratio > 0.02:
                    above_h = max(0.0, py0 - y0)
                    below_h = max(0.0, y1 - py1)
                    if above_h >= below_h:
                        y1 = min(y1, py0)
                    else:
                        y0 = max(y0, py1)

        rem_h = y1 - y0
        rem_area = max(1e-12, (x1 - x0) * max(0.0, rem_h))
        still_overlapping = False
        if rem_h >= 0.008:
            for px0, py0, px1, py1 in protected_boxes:
                ix0 = max(x0, px0)
                iy0 = max(y0, py0)
                ix1 = min(x1, px1)
                iy1 = min(y1, py1)
                if ix1 > ix0 and iy1 > iy0:
                    if ((ix1 - ix0) * (iy1 - iy0)) / rem_area > 0.02:
                        still_overlapping = True
                        break

        if rem_h < 0.008 or still_overlapping:
            blk["protected_zone"] = True
            blk["bbox_norm_01"] = [
                round(orig_x0, 6),
                round(orig_y0, 6),
                round(orig_x1, 6),
                round(orig_y1, 6),
            ]
        else:
            blk["bbox_norm_01"] = [
                round(x0, 6),
                round(y0, 6),
                round(x1, 6),
                round(y1, 6),
            ]

    for idx, blk in enumerate(out):
        if blk["protected_zone"]:
            blk["safe_gap_below_norm"] = 0.0
            continue
        x0, y0, x1, y1 = blk["bbox_norm_01"]
        next_y0 = 1.0
        for other_idx, other in enumerate(out):
            if other_idx == idx:
                continue
            ox0, oy0, ox1, _oy1 = other["bbox_norm_01"]
            if min(x1, ox1) - max(x0, ox0) > 1e-4 and oy0 > y0:
                if oy0 < next_y0:
                    next_y0 = oy0
        blk["safe_gap_below_norm"] = max(0.0, round(min(1.0, next_y0) - y1, 6))

    return out


async def _call_llm(caller: Any, *, prompt: str, system_prompt: str) -> Any:
    res = caller(prompt=prompt, system_prompt=system_prompt)
    if inspect.isawaitable(res):
        return await res
    return res


def _clean_block_source_text(text: str) -> str:
    cleaned = re.sub(r"-\n([A-Za-z])", r"\1", str(text or "").strip())
    return re.sub(r"\s*\n\s*", " ", cleaned).strip()


async def translate_page_bilingual_overlay(
    store: ReadingStore,
    material_id: str,
    locator: int,
    *,
    target_lang: Literal["zh", "en"] = "zh",
    force: bool = False,
    cache_only: bool = False,
    cache: Any | None = None,
    llm_complete: Any = None,
) -> dict[str, Any]:
    """Extract page layout (MinerU middle.json or PDFium fallback) and translate prose blocks."""
    manifest = await asyncio.to_thread(store.manifest, material_id)
    page_no = int(locator)
    if not 1 <= page_no <= manifest.unit_count:
        raise ReadingError(
            f"{manifest.unit} {page_no} is out of range — this material has {manifest.unit_count}."
        )

    raw_path = await asyncio.to_thread(store.raw_path, material_id)
    if raw_path is not None and raw_path.is_file():
        pdf_sha256 = await asyncio.to_thread(source_digest_from_path, raw_path)
    else:
        pdf_sha256 = str(manifest.source_hash or material_id)

    ov_cache = cache if cache is not None else await asyncio.to_thread(_BilingualOverlayCache)

    if cache_only:
        hit = await asyncio.to_thread(ov_cache.get_overlay, pdf_sha256, page_no, target_lang)
        if hit is not None:
            cached_blocks = hit["blocks"]
            any_rec = any(
                isinstance(b, dict) and b.get("formula_integrity") == "recovered"
                for b in cached_blocks
            )
            return {
                "material_id": material_id,
                "locator": page_no,
                "pdf_sha256": pdf_sha256,
                "target_lang": target_lang,
                "layout_source": hit["layout_source"],
                "layout_hash": hit["layout_hash"],
                "cached": True,
                "cache_miss": False,
                "scan_only": False,
                "needs_model_config": False,
                "formula_integrity": "recovered" if any_rec else "exact",
                "blocks": cached_blocks,
            }
        return {
            "material_id": material_id,
            "locator": page_no,
            "pdf_sha256": pdf_sha256,
            "target_lang": target_lang,
            "layout_source": "mineru_middle",
            "layout_hash": "",
            "cached": False,
            "cache_miss": True,
            "scan_only": False,
            "needs_model_config": False,
            "formula_integrity": "exact",
            "blocks": [],
        }

    # Path A: MinerU *_middle.json from parse_cache
    primary_digest = pdf_sha256 if len(pdf_sha256) == 64 else str(manifest.source_hash or pdf_sha256)
    layout = await asyncio.to_thread(extract_mineru_layout_blocks, primary_digest, page_no)
    if (
        layout is None
        and manifest.source_hash
        and str(manifest.source_hash).strip().lower() != primary_digest.lower()
    ):
        layout = await asyncio.to_thread(
            extract_mineru_layout_blocks, str(manifest.source_hash), page_no
        )

    if layout is not None:
        layout_source: Literal["mineru_middle", "pdf_backend_fallback"] = "mineru_middle"
    else:
        # Path B: Clean-room PDFium layout fallback
        if raw_path is None or not raw_path.is_file() or manifest.render_mode != "pdf":
            return {
                "material_id": material_id,
                "locator": page_no,
                "pdf_sha256": pdf_sha256,
                "target_lang": target_lang,
                "layout_source": "pdf_backend_fallback",
                "layout_hash": "",
                "cached": False,
                "cache_miss": False,
                "scan_only": True,
                "needs_model_config": False,
                "formula_integrity": "exact",
                "blocks": [],
            }
        from deeptutor.services.pdf_backend import extract_pdfium_layout_blocks

        layout = await asyncio.to_thread(extract_pdfium_layout_blocks, raw_path, page_no)
        layout_source = "pdf_backend_fallback"

    if layout.get("scan_only") or not layout.get("blocks"):
        return {
            "material_id": material_id,
            "locator": page_no,
            "pdf_sha256": pdf_sha256,
            "target_lang": target_lang,
            "layout_source": layout_source,
            "layout_hash": "",
            "cached": False,
            "cache_miss": False,
            "scan_only": True,
            "needs_model_config": False,
            "formula_integrity": "exact",
            "blocks": [],
        }

    clipped = clip_translatable_blocks_against_protected(list(layout["blocks"]))
    hash_input = [
        {
            "block_type": b.get("block_type"),
            "bbox_norm_01": b.get("bbox_norm_01"),
            "protected_zone": bool(b.get("protected_zone")),
            "text": "" if b.get("protected_zone") else _clean_block_source_text(str(b.get("text") or "")),
        }
        for b in clipped
    ]
    layout_hash = hashlib.sha256(
        (
            f"v2|{layout_source}|"
            + json.dumps(hash_input, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        ).encode("utf-8")
    ).hexdigest()[:24]

    if not force:
        hit = await asyncio.to_thread(
            ov_cache.get_overlay, pdf_sha256, page_no, target_lang, layout_hash=layout_hash
        )
        if hit is not None:
            cached_blocks = hit["blocks"]
            any_rec = any(
                isinstance(b, dict) and b.get("formula_integrity") == "recovered"
                for b in cached_blocks
            )
            return {
                "material_id": material_id,
                "locator": page_no,
                "pdf_sha256": pdf_sha256,
                "target_lang": target_lang,
                "layout_source": hit["layout_source"],
                "layout_hash": hit["layout_hash"],
                "cached": True,
                "cache_miss": False,
                "scan_only": False,
                "needs_model_config": False,
                "formula_integrity": "recovered" if any_rec else "exact",
                "blocks": cached_blocks,
            }

    translatable_indices = [
        idx
        for idx, b in enumerate(clipped)
        if not b.get("protected_zone") and _clean_block_source_text(str(b.get("text") or ""))
    ]

    if not translatable_indices:
        protected_only = [
            {
                "block_id": str(b.get("block_id") or f"p{page_no}_b{idx}"),
                "block_type": str(b.get("block_type") or "image"),
                "bbox_norm_01": list(b["bbox_norm_01"]),
                "protected_zone": True,
                "source_text": "",
                "translated_text": "",
                "safe_gap_below_norm": float(b.get("safe_gap_below_norm", 0.0)),
                "font_size_ratio": float(b.get("font_size_ratio", 1.0)),
                "protected_math_count": 0,
                "formula_integrity": "exact",
            }
            for idx, b in enumerate(clipped)
        ]
        await asyncio.to_thread(
            ov_cache.put_overlay,
            pdf_sha256,
            page_no,
            target_lang,
            layout_source,
            layout_hash,
            protected_only,
        )
        return {
            "material_id": material_id,
            "locator": page_no,
            "pdf_sha256": pdf_sha256,
            "target_lang": target_lang,
            "layout_source": layout_source,
            "layout_hash": layout_hash,
            "cached": False,
            "cache_miss": False,
            "scan_only": False,
            "needs_model_config": False,
            "formula_integrity": "exact",
            "blocks": protected_only,
        }

    from deeptutor.services.llm import LLMConfigError, get_llm_config
    from deeptutor.services.model_selection.tasks import TaskKind, task_llm_scope
    from deeptutor.utils.json_parser import parse_json_response

    sys_prompt = (
        "你是专业教材与学术双语翻译专家。请将每段带编号 [i] 的原文精准翻译为流畅规范的中文。\n"
        f"{_BILINGUAL_STEM_GLOSSARY_ZH}\n"
        "严格要求：\n"
        "1. 任何形如 [[MATH_0]]、[[MATH_1]] 的公式占位符必须原封不动保留在对应位置，严禁改写、增删或重复；\n"
        '2. 只返回 JSON 对象，按输入编号字符串为键：{"translations": {"0": "第0段译文", "1": "第1段译文"}}，严禁遗漏、合并或错位任何编号。'
        if target_lang == "zh"
        else (
            "You are a precise textbook and academic translator. Translate each numbered paragraph [i] into crisp academic English.\n"
            f"{_BILINGUAL_STEM_GLOSSARY_EN}\n"
            "Rules:\n"
            "1. Keep every formula placeholder [[MATH_0]], [[MATH_1]], ... verbatim without modifying, dropping, or duplicating it;\n"
            '2. Return ONLY a JSON object keyed by input index strings: {"translations": {"0": "para 0 translation", "1": "para 1 translation"}} without omitting, merging, or shifting any index.'
        )
    )

    protected_items: dict[int, tuple[str, str, list[str]]] = {}
    for idx in translatable_indices:
        orig = _clean_block_source_text(str(clipped[idx].get("text") or ""))
        escaped = preescape_isolated_currency_dollars(orig)
        prot, spans = protect_math_spans(escaped)
        protected_items[idx] = (orig, prot, spans)

    translated_results: dict[int, tuple[str, int, bool]] = {}
    any_recovered = False

    with task_llm_scope(TaskKind.READING_TRANSLATION):
        if llm_complete is None:
            try:
                get_llm_config()
            except (LLMConfigError, PermissionError):
                return {
                    "material_id": material_id,
                    "locator": page_no,
                    "pdf_sha256": pdf_sha256,
                    "target_lang": target_lang,
                    "layout_source": layout_source,
                    "layout_hash": layout_hash,
                    "cached": False,
                    "cache_miss": False,
                    "scan_only": False,
                    "needs_model_config": True,
                    "formula_integrity": "exact",
                    "blocks": [],
                }
            from deeptutor.services.llm import complete as default_complete

            caller = default_complete
        else:
            caller = llm_complete

        for start in range(0, len(translatable_indices), _MAX_BATCH_BLOCKS):
            batch_indices = translatable_indices[start : start + _MAX_BATCH_BLOCKS]
            numbered_input = "\n".join(
                f"[{pos}] {protected_items[b_idx][1]}" for pos, b_idx in enumerate(batch_indices)
            )
            try:
                raw_resp = await _call_llm(caller, prompt=numbered_input, system_prompt=sys_prompt)
            except (LLMConfigError, PermissionError):
                return {
                    "material_id": material_id,
                    "locator": page_no,
                    "pdf_sha256": pdf_sha256,
                    "target_lang": target_lang,
                    "layout_source": layout_source,
                    "layout_hash": layout_hash,
                    "cached": False,
                    "cache_miss": False,
                    "scan_only": False,
                    "needs_model_config": True,
                    "formula_integrity": "exact",
                    "blocks": [],
                }
            parsed = parse_json_response(str(raw_resp or ""), fallback=None)
            raw_translations = parsed.get("translations") if isinstance(parsed, dict) else None
            translated_map = _parse_id_keyed_translations(
                raw_translations,
                len(batch_indices),
                error_context="Bilingual overlay translation",
            )

            for pos, b_idx in enumerate(batch_indices):
                _orig, prot, spans = protected_items[b_idx]
                raw_tr = translated_map.get(pos, "")
                expected_tokens = _math_token_multiset(prot)
                actual_tokens = _math_token_multiset(raw_tr)
                if not raw_tr.strip() or actual_tokens != expected_tokens:
                    try:
                        retry_raw = await _call_llm(
                            caller, prompt=f"[0] {prot}", system_prompt=sys_prompt
                        )
                        retry_parsed = parse_json_response(str(retry_raw or ""), fallback=None)
                        candidate_tr = _extract_single_retry_translation(retry_parsed)
                        if candidate_tr and (
                            _math_token_multiset(candidate_tr) == expected_tokens
                            or not raw_tr.strip()
                        ):
                            raw_tr = candidate_tr
                            actual_tokens = _math_token_multiset(raw_tr)
                    except Exception:
                        logger.debug(
                            "Single-block overlay retry failed for locator=%s block=%s",
                            page_no,
                            b_idx,
                            exc_info=True,
                        )

                restored, dropped = restore_math_spans_checked(raw_tr.strip(), spans)
                integrity_recovered = bool(dropped) or (actual_tokens != expected_tokens)
                if integrity_recovered:
                    any_recovered = True
                translated_results[b_idx] = (restored, len(spans), integrity_recovered)

    final_blocks: list[dict[str, Any]] = []
    for idx, b in enumerate(clipped):
        is_protected = bool(b.get("protected_zone"))
        if is_protected or idx not in translated_results:
            final_blocks.append(
                {
                    "block_id": str(b.get("block_id") or f"p{page_no}_b{idx}"),
                    "block_type": str(b.get("block_type") or "text"),
                    "bbox_norm_01": list(b["bbox_norm_01"]),
                    "protected_zone": True if is_protected else False,
                    "source_text": "",
                    "translated_text": "",
                    "safe_gap_below_norm": float(b.get("safe_gap_below_norm", 0.0)),
                    "font_size_ratio": float(b.get("font_size_ratio", 1.0)),
                    "protected_math_count": 0,
                    "formula_integrity": "exact",
                }
            )
        else:
            orig_text = protected_items[idx][0]
            restored_text, math_count, is_rec = translated_results[idx]
            final_blocks.append(
                {
                    "block_id": str(b.get("block_id") or f"p{page_no}_b{idx}"),
                    "block_type": str(b.get("block_type") or "text"),
                    "bbox_norm_01": list(b["bbox_norm_01"]),
                    "protected_zone": False,
                    "source_text": orig_text,
                    "translated_text": restored_text,
                    "safe_gap_below_norm": float(b.get("safe_gap_below_norm", 0.0)),
                    "font_size_ratio": float(b.get("font_size_ratio", 1.0)),
                    "protected_math_count": math_count,
                    "formula_integrity": "recovered" if is_rec else "exact",
                }
            )

    await asyncio.to_thread(
        ov_cache.put_overlay,
        pdf_sha256,
        page_no,
        target_lang,
        layout_source,
        layout_hash,
        final_blocks,
    )

    return {
        "material_id": material_id,
        "locator": page_no,
        "pdf_sha256": pdf_sha256,
        "target_lang": target_lang,
        "layout_source": layout_source,
        "layout_hash": layout_hash,
        "cached": False,
        "cache_miss": False,
        "scan_only": False,
        "needs_model_config": False,
        "formula_integrity": "recovered" if any_recovered else "exact",
        "blocks": final_blocks,
    }


__all__ = [
    "_BilingualOverlayCache",
    "clip_translatable_blocks_against_protected",
    "extract_mineru_layout_blocks",
    "translate_page_bilingual_overlay",
]
