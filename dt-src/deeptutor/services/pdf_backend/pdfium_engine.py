"""Read-only PDF pages. Native handles are opened, used and closed under one lock."""

from __future__ import annotations

from contextlib import contextmanager
import io
import math
from pathlib import Path
import re
import statistics
from threading import RLock
from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .coords import unrotated_norm_to_visual_rect, visual_rect
from .pypdf_ops import StructureReader
from .safe_text import extract_page, inspect_objects, inspect_ocr_signals, inspect_visual_primitives
from .structure_types import PdfImageRef
from .types import PdfEncryptedError, PdfReadError, PdfRect, TextBlock, TextLine

_PDFIUM_LOCK = RLock()
_MAX_PIXELS = 32_000_000


class PdfDocument:
    def __init__(self, source: Path | bytes):
        self._source = source
        self._pdf = None
        self._structure = None
        with _PDFIUM_LOCK:
            try:
                self._pdf = pdfium.PdfDocument(source)
                self.page_count = len(self._pdf)
                self.is_encrypted = raw.FPDF_GetSecurityHandlerRevision(self._pdf) >= 0
            except Exception as exc:
                self.close()
                if getattr(exc, "err_code", None) == raw.FPDF_ERR_PASSWORD:
                    raise PdfEncryptedError("PDF requires a password") from exc
                raise PdfReadError("Cannot open PDF document") from exc

    def __enter__(self):
        with _PDFIUM_LOCK:
            self._require_open()
        return self

    def __exit__(self, *exc):
        self.close()

    def __del__(self):
        self.close()

    def close(self):
        with _PDFIUM_LOCK:
            try:
                if self._structure is not None:
                    self._structure.close()
            finally:
                self._structure = None
                if self._pdf is not None:
                    try:
                        self._pdf.close()
                    finally:
                        self._pdf = None
                        self._source = None

    def _require_open(self):
        if self._pdf is None:
            raise PdfReadError("PDF document is closed")

    @property
    def _reader(self):
        self._require_open()
        if self._structure is None:
            self._structure = StructureReader(self._source)
        return self._structure

    def __len__(self):
        return self.page_count

    def __iter__(self):
        return (self[i] for i in range(len(self)))

    def __getitem__(self, index: int):
        with _PDFIUM_LOCK:
            self._require_open()
            if index < 0:
                index += len(self)
            if not 0 <= index < len(self):
                raise IndexError(index)
            return PdfPage(self, index)

    @property
    def metadata(self):
        with _PDFIUM_LOCK:
            return self._reader.metadata

    def toc(self):
        with _PDFIUM_LOCK:
            return self._reader.toc()

    def page_labels(self):
        with _PDFIUM_LOCK:
            return self._reader.page_labels()

    def inspect_geometry(self, index: int):
        with _PDFIUM_LOCK:
            return self._reader.inspect_geometry(index)

    def image_refs(self, index: int):
        with _PDFIUM_LOCK:
            return tuple(self._reader.image_refs(index))

    def extract_image(self, ref: PdfImageRef):
        with _PDFIUM_LOCK:
            return self._reader.extract_image(ref)

    def extract_images_lowmem(self, index: int, *, min_px: int = 64, max_images: int = 12):
        with _PDFIUM_LOCK:
            return list(
                self._reader.extract_images_lowmem(index, min_px=min_px, max_images=max_images)
            )

    def image_raw_hashes(self, index: int):
        with _PDFIUM_LOCK:
            return self._reader.image_raw_hashes(index)

    def has_inline_images(self, index: int):
        with _PDFIUM_LOCK:
            return self._reader.has_inline_images(index)


class PdfPage:
    """A lightweight page reference. Retaining one does not retain a native page handle."""

    def __init__(self, document: PdfDocument, index: int):
        self.document = document
        self.index = index
        self._objects = None

    @contextmanager
    def _page(self):
        with _PDFIUM_LOCK:
            self.document._require_open()
            try:
                page = self.document._pdf[self.index]
                try:
                    yield page
                finally:
                    page.close()
            except PdfReadError:
                raise
            except Exception as exc:
                raise PdfReadError(f"Cannot read PDF page {self.index + 1}") from exc

    @property
    def rect(self):
        return visual_rect(self.document.inspect_geometry(self.index))

    @property
    def rotation(self):
        return self.document.inspect_geometry(self.index).rotation

    def page_label(self):
        with _PDFIUM_LOCK:
            return self.document._reader.page_label(self.index)

    def internal_links(self):
        with _PDFIUM_LOCK:
            return self.document._reader.internal_links(self.index)

    def _layout(self, clip_norm, sort, *, plain):
        with self._page() as p:
            geom = self.document.inspect_geometry(self.index)
            with self.document._reader.bounded_text_structure(self.index) as structure_page:
                return extract_page(
                    p, structure_page, geom, clip_norm=clip_norm, sort=sort, plain=plain
                )

    def extract_text(self, *, clip_norm=None, sort=False, safe=True) -> str:
        # The visibility policy applies even when an older caller omits or clears safe.
        return self._layout(clip_norm, sort, plain=True)[0]

    def text_layout(self) -> tuple[str, list[TextLine], list[TextBlock]]:
        """Read all three visible text views once, without caching native handles."""
        return self._layout(None, False, plain=True)

    def text_lines(self, *, clip_norm=None):
        return self._layout(clip_norm, False, plain=False)[1]

    def text_blocks(self, *, clip_norm=None, safe=True):
        return self._layout(clip_norm, False, plain=False)[2]

    def _object_counts(self):
        with _PDFIUM_LOCK:
            self.document._require_open()
            if self._objects is None:
                with self._page() as p:
                    _, images, drawings = inspect_objects(
                        p, None, self.document.inspect_geometry(self.index)
                    )
                    self._objects = tuple(images), drawings
            return self._objects

    def image_placements(self):
        return self._object_counts()[0]

    def image_count(self) -> int:
        return len(self.image_placements())

    def drawing_count(self) -> int:
        return self._object_counts()[1]

    def visual_primitives(self) -> dict[str, list[dict[str, Any]]]:
        """Return read-only `FPDF_PAGEOBJ_PATH` and `FPDF_PAGEOBJ_IMAGE` bounding boxes."""
        with _PDFIUM_LOCK:
            self.document._require_open()
            geom = self.document.inspect_geometry(self.index)
            with self._page() as p:
                return inspect_visual_primitives(p, geom)

    def inspect_visual_primitives(
        self, *, visible_only: bool = True
    ) -> dict[str, list[dict[str, Any]]]:
        """Public PdfPage facade returning PDFium path/image primitives (filtering invisible clip paths by default)."""
        raw_prims = self.visual_primitives()
        if not visible_only:
            return raw_prims
        visible_paths = [
            p
            for p in raw_prims.get("paths", ())
            if p.get("filled") or p.get("stroked")
        ]
        return {
            "paths": visible_paths,
            "images": list(raw_prims.get("images", ())),
        }

    def table_boxes(self) -> list[PdfRect]:
        """Detect table bounding boxes via pdfplumber inside pdf_backend only."""
        source = self.document._source
        if source is None:
            return []
        try:
            import pdfplumber

            with (
                pdfplumber.open(io.BytesIO(source))
                if isinstance(source, bytes)
                else pdfplumber.open(source)
            ) as plumber_doc:
                if not 0 <= self.index < len(plumber_doc.pages):
                    return []
                p_page = plumber_doc.pages[self.index]
                tables = p_page.find_tables() or []
                rects: list[PdfRect] = []
                for tbl in tables:
                    bbox = getattr(tbl, "bbox", None)
                    if bbox and len(bbox) == 4:
                        x0, top, x1, bottom = (float(v) for v in bbox)
                        if x1 > x0 and bottom > top:
                            rects.append(PdfRect(x0, top, x1, bottom))
                return rects
        except Exception:
            return []

    def extract_tables(
        self,
        clip_norm: tuple[float, float, float, float] | None = None,
    ) -> list[dict[str, Any]]:
        """Extract structured table rows, bounding boxes, and confidence metadata via pdfplumber."""
        import hashlib
        import json

        source = self.document._source
        if source is None:
            return []
        try:
            import pdfplumber

            with (
                pdfplumber.open(io.BytesIO(source))
                if isinstance(source, bytes)
                else pdfplumber.open(source)
            ) as plumber_doc:
                if not 0 <= self.index < len(plumber_doc.pages):
                    return []
                p_page = plumber_doc.pages[self.index]
                page_w = float(getattr(p_page, "width", 0.0) or 0.0)
                page_h = float(getattr(p_page, "height", 0.0) or 0.0)
                if page_w <= 0 or page_h <= 0:
                    return []

                target_page = p_page
                if clip_norm is not None:
                    if hasattr(clip_norm, "x0"):
                        cx0, cy0, cx1, cy1 = (
                            float(clip_norm.x0),
                            float(clip_norm.y0),
                            float(clip_norm.x1),
                            float(clip_norm.y1),
                        )
                    else:
                        cx0, cy0, cx1, cy1 = (float(v) for v in clip_norm)
                    cx0 = max(0.0, min(1.0, cx0))
                    cy0 = max(0.0, min(1.0, cy0))
                    cx1 = max(0.0, min(1.0, cx1))
                    cy1 = max(0.0, min(1.0, cy1))
                    if cx1 <= cx0 or cy1 <= cy0:
                        return []
                    target_page = p_page.crop((cx0 * page_w, cy0 * page_h, cx1 * page_w, cy1 * page_h))

                attempts: list[tuple[str, float, dict[str, Any] | None]] = [
                    ("lines", 0.95, None),
                    (
                        "lines_text",
                        0.85,
                        {
                            "vertical_strategy": "text",
                            "horizontal_strategy": "lines",
                            "min_words_vertical": 2,
                            "snap_tolerance": 4,
                        },
                    ),
                    (
                        "text",
                        0.72,
                        {
                            "vertical_strategy": "text",
                            "horizontal_strategy": "text",
                            "min_words_vertical": 2,
                            "min_words_horizontal": 1,
                            "snap_tolerance": 4,
                        },
                    ),
                ]

                tables_found: list[Any] = []
                used_strategy = "lines"
                base_conf = 0.95
                for strat_name, strat_conf, settings in attempts:
                    cand = (
                        target_page.find_tables(table_settings=settings)
                        if settings is not None
                        else target_page.find_tables()
                    ) or []
                    if cand:
                        tables_found = list(cand)
                        used_strategy = strat_name
                        base_conf = strat_conf
                        break

                results: list[dict[str, Any]] = []
                for tbl in tables_found:
                    raw_rows = tbl.extract() or []
                    cleaned_rows: list[list[str]] = []
                    for row in raw_rows:
                        cells = [("" if cell is None else " ".join(str(cell).split())) for cell in row]
                        if any(cells):
                            cleaned_rows.append(cells)
                    if not cleaned_rows:
                        continue

                    max_cols = max(len(r) for r in cleaned_rows)
                    normalized_grid = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]
                    total_cells = len(normalized_grid) * max(1, max_cols)
                    non_empty = sum(1 for r in normalized_grid for c in r if c)
                    fill_ratio = non_empty / max(1, total_cells)
                    low_conf_cells = [
                        {"row": r_i, "col": c_i, "reason": "empty_cell"}
                        for r_i, r in enumerate(normalized_grid)
                        for c_i, c in enumerate(r)
                        if not c
                    ]

                    bbox = getattr(tbl, "bbox", None)
                    if bbox and len(bbox) == 4:
                        bx0, by0, bx1, by1 = (float(v) for v in bbox)
                    else:
                        bx0, by0, bx1, by1 = (0.0, 0.0, page_w, page_h)
                    bbox_norm = [
                        round(max(0.0, min(1.0, bx0 / page_w)), 6),
                        round(max(0.0, min(1.0, by0 / page_h)), 6),
                        round(max(0.0, min(1.0, bx1 / page_w)), 6),
                        round(max(0.0, min(1.0, by1 / page_h)), 6),
                    ]
                    confidence = round(max(0.1, min(0.99, base_conf * (0.5 + 0.5 * fill_ratio))), 4)
                    checksum = hashlib.sha256(
                        json.dumps(normalized_grid, ensure_ascii=False).encode("utf-8")
                    ).hexdigest()

                    results.append(
                        {
                            "columns": normalized_grid[0],
                            "rows": normalized_grid[1:] if len(normalized_grid) > 1 else [],
                            "raw_grid": normalized_grid,
                            "bbox": [round(bx0, 3), round(by0, 3), round(bx1, 3), round(by1, 3)],
                            "bbox_norm": bbox_norm,
                            "confidence": confidence,
                            "strategy": used_strategy,
                            "fill_ratio": round(fill_ratio, 4),
                            "low_confidence_cells": low_conf_cells,
                            "row_count": len(normalized_grid),
                            "col_count": max_cols,
                            "checksum": checksum,
                        }
                    )
                return results
        except Exception:
            return []

    def ocr_signals(self) -> dict[str, float]:
        """Return pure-PDFium + pypdf visual/font/overlap signals for 22d OCR routing."""
        with _PDFIUM_LOCK:
            self.document._require_open()
            geom = self.document.inspect_geometry(self.index)
            with self._page() as p:
                signals = inspect_ocr_signals(p, geom)
            math_ratio, missing_to_unicode = self.document._reader.font_stats(self.index)
            signals["math_font_ratio"] = math_ratio
            signals["missing_tounicode_font_ratio"] = missing_to_unicode
            return signals

    def inspect_ocr_signals(self) -> dict[str, float]:
        """Public PdfPage facade returning 22d OCR visual/font/overlap signals."""
        return self.ocr_signals()

    def _render(self, fmt, dpi, clip_norm, max_pixels, rotate_override, quality):
        if not math.isfinite(dpi) or dpi <= 0:
            raise PdfReadError("Invalid rendering resolution")
        limit = min(_MAX_PIXELS, _MAX_PIXELS if max_pixels is None else int(max_pixels))
        if limit <= 0:
            raise PdfReadError("Invalid rendering pixel budget")
        with self._page() as p:
            geom = self.document.inspect_geometry(self.index)
            delta = 0 if rotate_override is None else (rotate_override - geom.rotation) % 360
            if delta not in (0, 90, 180, 270):
                raise PdfReadError("PDF rotation must be a quarter turn")
            norm = unrotated_norm_to_visual_rect(clip_norm or PdfRect(0, 0, 1, 1), delta)
            width, height = p.get_size()
            if delta in (90, 270):
                width, height = height, width
            region = norm.in_page(PdfRect(0, 0, width, height))
            if not region.width or not region.height:
                raise PdfReadError("Empty PDF crop")
            scale = min(
                dpi * geom.user_unit / 72,
                math.sqrt(limit / (region.width * region.height)),
                32760 / max(region.width, region.height),
                2_000_000_000 / max(width, height),
            )
            # Bound actual integer dimensions, including rounding at the pixel edges.
            while math.ceil(region.width * scale) * math.ceil(region.height * scale) > limit:
                scale *= 0.995
            crop = (region.x0, height - region.y1, width - region.x1, region.y0)
            bitmap = p.render(scale=scale, rotation=delta, crop=crop, draw_annots=True)
            try:
                with bitmap.to_pil() as image, io.BytesIO() as out:
                    image.save(out, format=fmt, **({"quality": quality} if fmt == "JPEG" else {}))
                    return out.getvalue()
            finally:
                bitmap.close()

    def render_png(
        self,
        *,
        dpi=144.0,
        clip_norm=None,
        max_pixels=None,
        rotate_override=None,
        respect_backpressure: bool = False,
    ):
        if respect_backpressure:
            from deeptutor.runtime.resource_guard import get_resource_guard

            get_resource_guard().wait_background_slot_sync()
        return self._render("PNG", dpi, clip_norm, max_pixels, rotate_override, None)

    def render_jpeg(
        self,
        *,
        dpi=110.0,
        quality=82,
        clip_norm=None,
        max_pixels=None,
        rotate_override=None,
        respect_backpressure: bool = False,
    ):
        if respect_backpressure:
            from deeptutor.runtime.resource_guard import get_resource_guard

            get_resource_guard().wait_background_slot_sync()
        return self._render("JPEG", dpi, clip_norm, max_pixels, rotate_override, quality)


def _norm_quote_ws(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


def resolve_quote_bbox_norm(
    pdf_path: Path | bytes,
    page_1based: int,
    quote: str,
) -> tuple[float, float, float, float] | None:
    """Resolve *quote* on *page_1based* via PDFium text lines into normalized ``[0..1]`` bbox.

    Keeps all ``pypdfium2`` access strictly inside ``services/pdf_backend/``.
    """
    from difflib import SequenceMatcher

    needle = _norm_quote_ws(quote)
    if not needle:
        return None
    if isinstance(pdf_path, (str, Path)):
        p = Path(pdf_path)
        if not p.is_file():
            return None
        source: Path | bytes = p
    elif isinstance(pdf_path, (bytes, bytearray)):
        source = bytes(pdf_path)
    else:
        return None

    page_idx = int(page_1based) - 1
    if page_idx < 0:
        return None

    try:
        with PdfDocument(source) as doc:
            if page_idx >= doc.page_count:
                return None
            page = doc[page_idx]
            page_rect = page.rect
            lines = page.text_lines()
    except Exception:
        return None

    if not lines or page_rect.width <= 0 or page_rect.height <= 0:
        return None

    line_norms = [(_norm_quote_ws(ln.text), ln.bbox) for ln in lines if _norm_quote_ws(ln.text)]
    if not line_norms:
        return None

    matched_bbox: PdfRect | None = None

    # 1. Exact substring match on a single line (or line contained in a longer quote)
    for norm_text, bbox in line_norms:
        if needle in norm_text:
            matched_bbox = bbox
            break

    # 2. Multi-line sliding window (2..4 consecutive lines)
    if matched_bbox is None and len(line_norms) > 1:
        for window in (2, 3, 4):
            if len(line_norms) < window:
                break
            for idx in range(len(line_norms) - window + 1):
                joined = " ".join(item[0] for item in line_norms[idx : idx + window])
                if needle in joined:
                    acc = line_norms[idx][1]
                    for _, b in line_norms[idx + 1 : idx + window]:
                        acc = acc.union(b)
                    matched_bbox = acc
                    break
            if matched_bbox is not None:
                break

    # 3. Fuzzy line / multi-line similarity fallback
    if matched_bbox is None:
        needle_tokens = set(needle.split())
        best_score = 0.0
        best_bbox: PdfRect | None = None
        probe = needle[:180]
        for idx, (norm_text, bbox) in enumerate(line_norms):
            ratio = SequenceMatcher(None, probe, norm_text[:180]).ratio()
            toks = set(norm_text.split())
            overlap = (
                len(needle_tokens & toks) / max(1, min(len(needle_tokens), len(toks)))
                if needle_tokens and toks
                else 0.0
            )
            score = max(ratio, 0.85 * overlap)
            if score > best_score:
                best_score = score
                best_bbox = bbox
            if idx + 1 < len(line_norms):
                joined2 = f"{norm_text} {line_norms[idx + 1][0]}"
                r2 = SequenceMatcher(None, probe, joined2[:220]).ratio()
                if r2 > best_score:
                    best_score = r2
                    best_bbox = bbox.union(line_norms[idx + 1][1])
        if best_score >= 0.52 and best_bbox is not None:
            matched_bbox = best_bbox

    if matched_bbox is None:
        return None

    try:
        norm_rect = matched_bbox.normalized(page_rect)
    except Exception:
        return None

    x0 = max(0.0, min(1.0, float(norm_rect.x0)))
    y0 = max(0.0, min(1.0, float(norm_rect.y0)))
    x1 = max(0.0, min(1.0, float(norm_rect.x1)))
    y1 = max(0.0, min(1.0, float(norm_rect.y1)))
    if not (math.isfinite(x0) and math.isfinite(y0) and math.isfinite(x1) and math.isfinite(y1)):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return (round(x0, 6), round(y0, 6), round(x1, 6), round(y1, 6))


_EQ_OP_CHARS = frozenset("=+-*/^_<>±×÷≈≠≤≥≡∑∫∏√∂∇∞∈∉⊂⊆∪∩∀∃→←⇒⇔|°")
_EQ_BRACKETS = frozenset("()[]{}")
_EQ_SUP_SUB = frozenset("²³¹⁰⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿᵢⱼ")
_EQ_CENTRE_OPS = frozenset("=∑∫∏→≈≤≥")
_EQ_TAG_RE = re.compile(r"(?:\(\d+(?:\.\d+)*\)|\[\d+\])\s*$")
_HAS_MATH_TOKEN_RE = re.compile(
    r"[0-9=+*/^_∑∫∏√∂∇≈≠≤≥α-ωΑ-Ω]|(?<![A-Za-z])-|-(?![A-Za-z])|(?<![A-Za-z])[A-Za-z](?![A-Za-z])"
)
_ALPHA_WORD_RE = re.compile(r"[A-Za-z]{4,}")
_MULTI_ALPHA_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_CAMEL_OR_FUNC_MATH_RE = re.compile(
    r"\b(?:[A-Z][a-z]+[A-Z][A-Za-z]*|[A-Za-z_][A-Za-z0-9_]{1,}\s*\()"
)
_PLAIN_LOWER_WORD_RE = re.compile(r"(?<![A-Za-z0-9_])[a-z]{2,}(?![A-Za-z0-9_(\[^])")
_PAGE_NUM_RE = re.compile(r"^\d{1,4}$")
_BULLET_START_RE = re.compile(r"^(?:•|▪|◦|- |\* |\d+[.)]\s)")


def _clamp_norm_box(
    raw_box: Any,
    origin_x: float,
    origin_y: float,
    width: float,
    height: float,
    *,
    allow_zero_height: bool = False,
) -> list[float] | None:
    if hasattr(raw_box, "bounds"):
        rx0, ry0, rx1, ry1 = (float(v) for v in raw_box.bounds)
    elif isinstance(raw_box, (list, tuple)) and len(raw_box) == 4:
        rx0, ry0, rx1, ry1 = (float(v) for v in raw_box)
    else:
        return None
    if not all(math.isfinite(v) for v in (rx0, ry0, rx1, ry1)) or width <= 0 or height <= 0:
        return None
    x0 = max(0.0, min(1.0, (rx0 - origin_x) / width))
    y0 = max(0.0, min(1.0, (ry0 - origin_y) / height))
    x1 = max(0.0, min(1.0, (rx1 - origin_x) / width))
    y1 = max(0.0, min(1.0, (ry1 - origin_y) / height))
    if x1 <= x0:
        return None
    if allow_zero_height:
        if y1 < y0:
            return None
    elif y1 <= y0:
        return None
    return [round(x0, 6), round(y0, 6), round(x1, 6), round(y1, 6)]


def _clamp_already_norm_box(raw_box: Any) -> list[float] | None:
    if not isinstance(raw_box, (list, tuple)) or len(raw_box) != 4:
        return None
    try:
        vals = [float(v) for v in raw_box]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    x0 = max(0.0, min(1.0, vals[0]))
    y0 = max(0.0, min(1.0, vals[1]))
    x1 = max(0.0, min(1.0, vals[2]))
    y1 = max(0.0, min(1.0, vals[3]))
    if x1 <= x0 or y1 <= y0:
        return None
    return [round(x0, 6), round(y0, 6), round(x1, 6), round(y1, 6)]


def _bbox_iou(a: list[float], b: list[float]) -> float:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(1e-12, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1e-12, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / max(1e-12, area_a + area_b - inter)


def _is_math_symbol_char(ch: str, *, include_brackets: bool) -> bool:
    if ch in _EQ_OP_CHARS or ch in _EQ_SUP_SUB:
        return True
    if include_brackets and ch in _EQ_BRACKETS:
        return True
    cp = ord(ch)
    return (
        0x0370 <= cp <= 0x03FF
        or 0x2190 <= cp <= 0x22FF
        or 0x27C0 <= cp <= 0x27EF
        or 0x2980 <= cp <= 0x2BFF
        or 0x1D400 <= cp <= 0x1D7FF
    )


def _is_interline_equation(
    text: str,
    norm_box: list[float],
    fraction_bars: list[list[float]],
    *,
    bar_pad_y: float = 0.010,
) -> bool:
    stripped = str(text or "").strip()
    if not stripped:
        return False
    non_ws = "".join(stripped.split())
    if not non_ws:
        return False

    alpha_words = _ALPHA_WORD_RE.findall(stripped)
    include_brackets = len(alpha_words) < 4
    math_chars = sum(1 for ch in non_ws if _is_math_symbol_char(ch, include_brackets=include_brackets))
    if len(non_ws) >= 2 and (math_chars / len(non_ws)) > 0.32:
        return True

    x0, y0, x1, y1 = norm_box
    x_center = 0.5 * (x0 + x1)
    width_norm = x1 - x0
    has_eq_tag = bool(_EQ_TAG_RE.search(stripped))
    multi_alpha_count = len(_MULTI_ALPHA_WORD_RE.findall(stripped))
    has_centre_op = any(ch in _EQ_CENTRE_OPS for ch in stripped)
    has_camel_or_func = bool(_CAMEL_OR_FUNC_MATH_RE.search(stripped))
    plain_lower_count = len(_PLAIN_LOWER_WORD_RE.findall(stripped))

    if (
        len(stripped) <= 160
        and width_norm <= 0.76
        and (
            (has_eq_tag and len(stripped) <= 120 and width_norm <= 0.72)
            or (
                x0 >= 0.14
                and 0.25 <= x_center <= 0.75
                and has_centre_op
                and (
                    multi_alpha_count < 5
                    or (has_camel_or_func and "=" in stripped and plain_lower_count < 5)
                )
            )
        )
    ):
        return True

    is_full_width_prose = width_norm > 0.50 and multi_alpha_count >= 6
    if fraction_bars and not is_full_width_prose and _HAS_MATH_TOKEN_RE.search(stripped):
        for bx0, by0, bx1, by1 in fraction_bars:
            bar_w = bx1 - bx0
            if bar_w < 0.06 and multi_alpha_count >= 4:
                continue
            if by0 >= 0.88 or by1 <= 0.10:
                continue
            if min(x1, bx1) - max(x0, bx0) > 0.0 and min(y1, by1 + bar_pad_y) >= max(
                y0, by0 - bar_pad_y
            ):
                return True

    return False


def _is_page_furniture(text: str, norm_box: list[float]) -> bool:
    stripped = str(text or "").strip()
    if (norm_box[3] < 0.06 or norm_box[1] > 0.94) and len(stripped) < 90:
        return True
    x_center = 0.5 * (norm_box[0] + norm_box[2])
    if _PAGE_NUM_RE.fullmatch(stripped) and 0.35 <= x_center <= 0.65:
        if norm_box[1] >= 0.91 or norm_box[3] <= 0.08:
            return True
    return False


def _union_norm_boxes(boxes: list[list[float]]) -> list[float]:
    return [
        round(min(b[0] for b in boxes), 6),
        round(min(b[1] for b in boxes), 6),
        round(max(b[2] for b in boxes), 6),
        round(max(b[3] for b in boxes), 6),
    ]


def _plumber_crop_viewport(
    source: Path | bytes,
    page_idx: int,
    geom: Any,
) -> tuple[float, float, float, float] | None:
    """Compute the CropBox viewport (x0, y0, width, height) in pdfplumber's rotated MediaBox space."""
    if geom is None:
        return None
    try:
        ml, mb, mr, mt = (float(v) for v in geom.media_box)
        cl, cb, cr, ct = (float(v) for v in geom.crop_box)
        left, bottom, right, top = max(ml, cl), max(mb, cb), min(mr, cr), min(mt, ct)
        if right <= left or top <= bottom or mr <= ml or mt <= mb:
            return None
        rot = int(geom.rotation) % 360
        if rot == 0:
            vx0, vy0, vx1, vy1 = left - ml, mt - top, right - ml, mt - bottom
            mw, mh = mr - ml, mt - mb
        elif rot == 90:
            vx0, vy0, vx1, vy1 = bottom - mb, left - ml, top - mb, right - ml
            mw, mh = mt - mb, mr - ml
        elif rot == 180:
            vx0, vy0, vx1, vy1 = mr - right, bottom - mb, mr - left, top - mb
            mw, mh = mr - ml, mt - mb
        else:  # 270
            vx0, vy0, vx1, vy1 = mt - top, mr - right, mt - bottom, mr - left
            mw, mh = mt - mb, mr - ml

        import pdfplumber

        with (
            pdfplumber.open(io.BytesIO(source))
            if isinstance(source, bytes)
            else pdfplumber.open(source)
        ) as plumber_doc:
            if not (0 <= page_idx < len(plumber_doc.pages)):
                return None
            p_page = plumber_doc.pages[page_idx]
            p_bbox = getattr(p_page, "bbox", None)
            if p_bbox and len(p_bbox) == 4:
                ox, oy, ox2, oy2 = (float(v) for v in p_bbox)
                pp_w, pp_h = ox2 - ox, oy2 - oy
            else:
                ox, oy = 0.0, 0.0
                pp_w = float(getattr(p_page, "width", 0.0) or 0.0)
                pp_h = float(getattr(p_page, "height", 0.0) or 0.0)
        if pp_w <= 0 or pp_h <= 0 or mw <= 0 or mh <= 0:
            return None
        cx0 = ox + (vx0 / mw) * pp_w
        cy0 = oy + (vy0 / mh) * pp_h
        cw = ((vx1 - vx0) / mw) * pp_w
        ch = ((vy1 - vy0) / mh) * pp_h
        if cw <= 0 or ch <= 0:
            return None
        return (cx0, cy0, cw, ch)
    except Exception:
        return None


def _extract_table_norms(
    page: PdfPage,
    source: Path | bytes,
    page_idx: int,
    fallback_w: float,
    fallback_h: float,
    geom: Any = None,
) -> list[list[float]]:
    table_norms: list[list[float]] = []
    try:
        tables = page.extract_tables() or []
    except Exception:
        tables = []
    filtered_tables = [
        tbl
        for tbl in tables
        if isinstance(tbl, dict) and str(tbl.get("strategy") or "").strip().lower() != "text"
    ]
    if filtered_tables:
        has_raw_bbox = any(
            isinstance(tbl.get("bbox"), (list, tuple)) and len(tbl.get("bbox")) == 4
            for tbl in filtered_tables
        )
        crop_vp = _plumber_crop_viewport(source, page_idx, geom) if has_raw_bbox else None
        for tbl in filtered_tables:
            nb: list[float] | None = None
            raw_bbox = tbl.get("bbox")
            if crop_vp is not None and isinstance(raw_bbox, (list, tuple)) and len(raw_bbox) == 4:
                nb = _clamp_norm_box(raw_bbox, crop_vp[0], crop_vp[1], crop_vp[2], crop_vp[3])
            elif nb is None and crop_vp is None:
                nb = _clamp_already_norm_box(tbl.get("bbox_norm"))
            if nb is not None:
                table_norms.append(nb)
        if table_norms or has_raw_bbox:
            return table_norms

    try:
        raw_boxes = page.table_boxes() or []
    except Exception:
        raw_boxes = []
    if not raw_boxes:
        return []

    crop_vp = _plumber_crop_viewport(source, page_idx, geom)
    if crop_vp is not None:
        ox, oy, tb_w, tb_h = crop_vp
    else:
        ox, oy, tb_w, tb_h = 0.0, 0.0, fallback_w, fallback_h
        try:
            import pdfplumber

            with (
                pdfplumber.open(io.BytesIO(source))
                if isinstance(source, bytes)
                else pdfplumber.open(source)
            ) as plumber_doc:
                if 0 <= page_idx < len(plumber_doc.pages):
                    p_page = plumber_doc.pages[page_idx]
                    cw = float(getattr(p_page, "width", 0.0) or 0.0)
                    ch = float(getattr(p_page, "height", 0.0) or 0.0)
                    if cw > 0 and ch > 0:
                        tb_w, tb_h = cw, ch
        except Exception:
            pass

    for rect in raw_boxes:
        nb = _clamp_norm_box(rect, ox, oy, tb_w, tb_h)
        if nb is not None:
            table_norms.append(nb)
    return table_norms


def _sort_blocks_reading_order(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(blocks) <= 1:
        return list(blocks)
    content = [b for b in blocks if not b.get("protected_zone")]
    if content:
        cross_mid = [
            b
            for b in content
            if b["bbox_norm_01"][0] < 0.50 and b["bbox_norm_01"][2] > 0.50
        ]
        left_multi = [
            b
            for b in content
            if b["bbox_norm_01"][2] <= 0.50 and "\n" in str(b.get("text") or "").strip()
        ]
        right_multi = [
            b
            for b in content
            if b["bbox_norm_01"][0] >= 0.50 and "\n" in str(b.get("text") or "").strip()
        ]
        if (
            (len(cross_mid) / len(content)) < 0.35
            and len(left_multi) >= 3
            and len(right_multi) >= 3
        ):
            ly0 = min(b["bbox_norm_01"][1] for b in left_multi)
            ly1 = max(b["bbox_norm_01"][3] for b in left_multi)
            ry0 = min(b["bbox_norm_01"][1] for b in right_multi)
            ry1 = max(b["bbox_norm_01"][3] for b in right_multi)
            if min(ly1, ry1) > max(ly0, ry0):
                min_col_y = min(ly0, ry0)
                seen_indices: set[int] = set()
                top_spans: list[tuple[int, dict[str, Any]]] = []
                left_all: list[tuple[int, dict[str, Any]]] = []
                right_all: list[tuple[int, dict[str, Any]]] = []
                bottom_spans: list[tuple[int, dict[str, Any]]] = []

                for idx, b in enumerate(blocks):
                    bx0, _by0, bx1, by1 = b["bbox_norm_01"]
                    if bx0 < 0.50 and bx1 > 0.50:
                        if by1 <= min_col_y + 0.03:
                            top_spans.append((idx, b))
                        else:
                            bottom_spans.append((idx, b))
                    elif bx1 <= 0.50:
                        left_all.append((idx, b))
                    else:
                        right_all.append((idx, b))

                ordered: list[dict[str, Any]] = []
                for bucket in (top_spans, left_all, right_all, bottom_spans):
                    bucket.sort(
                        key=lambda item: (
                            item[1]["bbox_norm_01"][1],
                            item[1]["bbox_norm_01"][0],
                        )
                    )
                    for idx, b in bucket:
                        if idx not in seen_indices:
                            seen_indices.add(idx)
                            ordered.append(b)
                return ordered
    return sorted(blocks, key=lambda b: (b["bbox_norm_01"][1], b["bbox_norm_01"][0]))


def _has_two_column_line_gutter(lines: list[dict[str, Any]]) -> bool:
    if len(lines) < 6:
        return False
    cross = [ln for ln in lines if ln["bbox"][0] < 0.50 and ln["bbox"][2] > 0.50]
    if (len(cross) / len(lines)) >= 0.35:
        return False
    left = [ln for ln in lines if ln["bbox"][2] <= 0.50]
    right = [ln for ln in lines if ln["bbox"][0] >= 0.50]
    if len(left) < 3 or len(right) < 3:
        return False
    ly0 = min(ln["bbox"][1] for ln in left)
    ly1 = max(ln["bbox"][3] for ln in left)
    ry0 = min(ln["bbox"][1] for ln in right)
    ry1 = max(ln["bbox"][3] for ln in right)
    return min(ly1, ry1) > max(ly0, ry0)


def _merge_visual_baseline_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(lines) <= 1:
        return list(lines)

    two_col_gutter = _has_two_column_line_gutter(lines)
    sorted_by_yc = sorted(
        lines,
        key=lambda ln: (0.5 * (ln["bbox"][1] + ln["bbox"][3]), ln["bbox"][0]),
    )

    bands: list[dict[str, Any]] = []
    for ln in sorted_by_yc:
        _x0, y0, _x1, y1 = ln["bbox"]
        yc = 0.5 * (y0 + y1)
        h = max(1e-6, y1 - y0)
        placed = False
        for band in reversed(bands):
            if abs(yc - band["anchor_yc"]) <= 0.65 * max(h, band["anchor_h"]):
                band["items"].append(ln)
                if h > band["anchor_h"]:
                    band["anchor_h"] = h
                    band["anchor_yc"] = yc
                placed = True
                break
        if not placed:
            bands.append({"anchor_yc": yc, "anchor_h": h, "items": [ln]})

    merged: list[dict[str, Any]] = []
    for band in bands:
        items = sorted(band["items"], key=lambda ln: (ln["bbox"][0], ln["bbox"][1]))
        cur = dict(items[0])
        cur["bbox"] = list(cur["bbox"])
        for nxt in items[1:]:
            ax0, ay0, ax1, ay1 = cur["bbox"]
            bx0, by0, bx1, by1 = nxt["bbox"]
            ayc = 0.5 * (ay0 + ay1)
            byc = 0.5 * (by0 + by1)
            ah = max(1e-6, ay1 - ay0)
            bh = max(1e-6, by1 - by0)
            gap = bx0 - ax1
            crosses_gutter = two_col_gutter and ax1 <= 0.50 and bx0 >= 0.50
            if (
                not crosses_gutter
                and abs(ayc - byc) <= 0.65 * max(ah, bh)
                and gap <= 0.08
                and bx0 >= ax0 - 0.03
            ):
                sep = (
                    " "
                    if gap > 0.003
                    and not cur["text"].endswith(" ")
                    and not nxt["text"].startswith(" ")
                    else ""
                )
                cur["text"] = f"{cur['text']}{sep}{nxt['text']}".strip()
                cur["bbox"] = _union_norm_boxes([cur["bbox"], nxt["bbox"]])
                cur["font_size"] = max(float(cur["font_size"]), float(nxt["font_size"]))
            else:
                merged.append(cur)
                cur = dict(nxt)
                cur["bbox"] = list(cur["bbox"])
        merged.append(cur)

    merged.sort(key=lambda ln: (ln["bbox"][1], ln["bbox"][0]))
    return merged


def extract_pdfium_layout_blocks(
    pdf_path: Path | bytes | str,
    page_1based: int,
) -> dict[str, Any]:
    """Extract normalized [0..1] layout blocks (prose, equations, images, tables) using PDFium."""
    if isinstance(pdf_path, (bytes, bytearray)):
        source: Path | bytes = bytes(pdf_path)
    elif isinstance(pdf_path, (str, Path)):
        source = Path(pdf_path)
    else:
        raise PdfReadError("Invalid PDF source")

    page_no = int(page_1based)

    with PdfDocument(source) as doc:
        if page_no < 1 or page_no > doc.page_count:
            raise PdfReadError(f"Page {page_no} out of range (1..{doc.page_count})")
        page = doc[page_no - 1]
        page_rect = page.rect
        geom = doc.inspect_geometry(page_no - 1)
        pw = max(1.0, float(page_rect.width))
        ph = max(1.0, float(page_rect.height))
        ox = float(page_rect.x0)
        oy = float(page_rect.y0)

        text_lines = page.text_lines() or []
        text_blocks = page.text_blocks() or []
        images = page.image_placements() or ()
        prims = page.inspect_visual_primitives(visible_only=True) or {}
        table_norms = _extract_table_norms(page, source, page_no - 1, pw, ph, geom=geom)

    non_empty_lines = [ln for ln in text_lines if str(getattr(ln, "text", "") or "").strip()]
    non_empty_blocks = [tb for tb in text_blocks if str(getattr(tb, "text", "") or "").strip()]
    line_chars = sum(len("".join(str(ln.text or "").split())) for ln in non_empty_lines)
    block_chars = sum(len("".join(str(tb.text or "").split())) for tb in non_empty_blocks)
    if (not non_empty_lines and not non_empty_blocks) or max(line_chars, block_chars) < 12:
        return {
            "scan_only": True,
            "page_width": round(pw, 3),
            "page_height": round(ph, 3),
            "blocks": [],
        }

    raw_blocks_out: list[dict[str, Any]] = []

    # 1. Protected image zones (deduplicated between image_placements and visual primitives)
    image_norms: list[list[float]] = []
    for im in images:
        nb = _clamp_norm_box(getattr(im, "bbox", None), ox, oy, pw, ph)
        if nb is not None and not any(_bbox_iou(nb, prev) >= 0.85 for prev in image_norms):
            image_norms.append(nb)
    for pim in prims.get("images", ()) or ():
        cand = pim.get("bbox") or pim.get("bounds")
        nb = _clamp_norm_box(cand, ox, oy, pw, ph)
        if nb is not None and not any(_bbox_iou(nb, prev) >= 0.85 for prev in image_norms):
            image_norms.append(nb)
    for nb in image_norms:
        raw_blocks_out.append(
            {
                "block_type": "image",
                "bbox_norm_01": nb,
                "protected_zone": True,
                "text": "",
                "font_size_ratio": 1.0,
            }
        )

    # 2. Protected table zones
    for nb in table_norms:
        raw_blocks_out.append(
            {
                "block_type": "table",
                "bbox_norm_01": nb,
                "protected_zone": True,
                "text": "",
                "font_size_ratio": 1.0,
            }
        )

    # 3. Horizontal fraction-bar vector paths
    fraction_bars: list[list[float]] = []
    for path_info in prims.get("paths", ()) or ():
        bounds = path_info.get("bounds")
        if bounds is None and hasattr(path_info.get("bbox"), "bounds"):
            bounds = path_info["bbox"].bounds
        if not bounds or len(bounds) != 4:
            continue
        bx0, by0, bx1, by1 = (float(v) for v in bounds)
        if (bx1 - bx0) >= 8.0 and (by1 - by0) <= 3.0:
            bar_norm = _clamp_norm_box(bounds, ox, oy, pw, ph, allow_zero_height=True)
            if bar_norm is not None and (bar_norm[2] - bar_norm[0]) <= 0.65:
                fraction_bars.append(bar_norm)

    # 4. Normalize lines, merge same-visual-baseline fragments, and classify
    font_sizes = [
        float(ln.max_font_size)
        for ln in non_empty_lines
        if getattr(ln, "max_font_size", 0.0) and float(ln.max_font_size) > 0.0
    ]
    median_font = max(1.0, float(statistics.median(font_sizes)) if font_sizes else 10.0)

    raw_norm_lines: list[dict[str, Any]] = []
    for ln in non_empty_lines:
        ln_text = str(ln.text or "").strip()
        nb = _clamp_norm_box(ln.bbox, ox, oy, pw, ph)
        if not ln_text or nb is None:
            continue
        raw_norm_lines.append(
            {
                "text": ln_text,
                "bbox": nb,
                "font_size": float(ln.max_font_size) if getattr(ln, "max_font_size", 0.0) else median_font,
            }
        )

    merged_lines = _merge_visual_baseline_lines(raw_norm_lines)
    protected_media_boxes = [
        b["bbox_norm_01"] for b in raw_blocks_out if b.get("protected_zone")
    ]

    kept_lines: list[dict[str, Any]] = []
    for ln in merged_lines:
        nb = ln["bbox"]
        txt = ln["text"]
        if _is_page_furniture(txt, nb):
            continue
        lx0, ly0, lx1, ly1 = nb
        l_area = max(1e-12, (lx1 - lx0) * (ly1 - ly0))
        in_media = False
        for px0, py0, px1, py1 in protected_media_boxes:
            ix0, iy0 = max(lx0, px0), max(ly0, py0)
            ix1, iy1 = min(lx1, px1), min(ly1, py1)
            if ix1 > ix0 and iy1 > iy0 and (((ix1 - ix0) * (iy1 - iy0)) / l_area) > 0.45:
                in_media = True
                break
        if in_media:
            continue
        ln["is_eq"] = _is_interline_equation(txt, nb, fraction_bars, bar_pad_y=0.012)
        ln["font_ratio"] = max(0.25, round(float(ln["font_size"]) / median_font, 3))
        kept_lines.append(ln)

    # 5. Merge adjacent prose/equation lines within the same column into paragraph blocks
    def reading_order(line):
        return line["bbox"][1], line["bbox"][0]

    two_col_lines = _has_two_column_line_gutter(kept_lines)
    if two_col_lines:
        cross_lines = [ln for ln in kept_lines if ln["bbox"][0] < 0.50 and ln["bbox"][2] > 0.50]
        left_lines = [ln for ln in kept_lines if ln["bbox"][2] <= 0.50]
        right_lines = [ln for ln in kept_lines if ln["bbox"][0] >= 0.50]
        min_col_y = min(ln["bbox"][1] for ln in (left_lines + right_lines))
        ordered_lines = (
            sorted([ln for ln in cross_lines if ln["bbox"][3] <= min_col_y + 0.03], key=reading_order)
            + sorted(left_lines, key=reading_order)
            + sorted(right_lines, key=reading_order)
            + sorted([ln for ln in cross_lines if ln["bbox"][3] > min_col_y + 0.03], key=reading_order)
        )
    else:
        ordered_lines = sorted(kept_lines, key=reading_order)

    def _has_intervening_protected(b1: list[float], b2: list[float]) -> bool:
        if not protected_media_boxes:
            return False
        vx0 = min(b1[0], b2[0])
        vx1 = max(b1[2], b2[2])
        vy0 = b1[3]
        vy1 = b2[1]
        if vy1 <= vy0:
            return False
        for px0, py0, px1, py1 in protected_media_boxes:
            if min(vx1, px1) > max(vx0, px0) and min(vy1, py1) > max(vy0, py0):
                return True
        return False

    grouped_runs: list[list[dict[str, Any]]] = []
    for ln in ordered_lines:
        if not grouped_runs:
            grouped_runs.append([ln])
            continue
        cur_group = grouped_runs[-1]
        prev = cur_group[-1]
        if bool(prev["is_eq"]) != bool(ln["is_eq"]):
            grouped_runs.append([ln])
            continue

        px0, py0, px1, py1 = prev["bbox"]
        cx0, cy0, cx1, cy1 = ln["bbox"]
        ph_ln = max(1e-6, py1 - py0)
        ch_ln = max(1e-6, cy1 - cy0)
        v_gap = cy0 - py1
        max_v_gap = 0.020 if prev["is_eq"] else max(0.022, 1.35 * max(ph_ln, ch_ln))
        horiz_overlap = min(px1, cx1) > max(px0, cx0)
        crosses_col = two_col_lines and (
            (px1 <= 0.50 and cx0 >= 0.50) or (cx1 <= 0.50 and px0 >= 0.50)
        )

        if (
            crosses_col
            or not horiz_overlap
            or v_gap < -0.015
            or v_gap > max_v_gap
            or _has_intervening_protected(prev["bbox"], ln["bbox"])
        ):
            grouped_runs.append([ln])
            continue

        if not prev["is_eq"]:
            grp_x0 = min(item["bbox"][0] for item in cur_group)
            grp_x1 = max(item["bbox"][2] for item in cur_group)
            fs_diff = abs(float(ln["font_size"]) - float(prev["font_size"])) / max(
                1.0, float(ln["font_size"]), float(prev["font_size"])
            )
            is_title_pair = prev["font_ratio"] >= 1.22 or ln["font_ratio"] >= 1.22
            prev_short_end = (
                len(cur_group) >= 1
                and (px1 < grp_x1 - 0.12 or (px1 - px0) < 0.55 * max(1e-6, grp_x1 - grp_x0))
                and prev["text"].rstrip().endswith((".", "!", "?", "。", "！", "？", ":"))
            )
            starts_bullet = bool(_BULLET_START_RE.match(ln["text"]))
            if (
                fs_diff > 0.15
                or is_title_pair
                or prev_short_end
                or starts_bullet
                or abs(cx0 - grp_x0) > 0.08
            ):
                grouped_runs.append([ln])
                continue

        cur_group.append(ln)

    for run_lines in grouped_runs:
        sub_text = "\n".join(ln["text"] for ln in run_lines).strip()
        if not sub_text:
            continue
        sub_box = _union_norm_boxes([ln["bbox"] for ln in run_lines])
        is_eq = bool(run_lines[0]["is_eq"])
        if not is_eq and len(run_lines) <= 3:
            is_eq = _is_interline_equation(sub_text, sub_box, fraction_bars, bar_pad_y=0.008)
        fs_ratio = max(0.25, round(max(float(ln["font_size"]) for ln in run_lines) / median_font, 3))
        if is_eq:
            btype = "interline_equation"
        elif fs_ratio >= 1.22 and len(sub_text) <= 160 and len(run_lines) <= 3:
            btype = "title"
        else:
            btype = "text"
        raw_blocks_out.append(
            {
                "block_type": btype,
                "bbox_norm_01": sub_box,
                "protected_zone": bool(is_eq),
                "text": "" if is_eq else sub_text,
                "font_size_ratio": fs_ratio,
            }
        )

    ordered = _sort_blocks_reading_order(raw_blocks_out)
    for idx, blk in enumerate(ordered):
        blk["block_id"] = f"p{page_no}_b{idx}"

    return {
        "scan_only": False,
        "page_width": round(pw, 3),
        "page_height": round(ph, 3),
        "blocks": ordered,
    }
