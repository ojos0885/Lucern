"""Fast VLM-assisted Smart TOC extraction and physical page offset calibration for scanned PDFs."""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import inspect
import io
import logging
from pathlib import Path
import re
import time
from typing import Any, Callable, Literal

from deeptutor.reading.models import OutlineEntry

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT_SECONDS = 75.0
_DEFAULT_MAX_FRONT_PAGES = 18
_DEFAULT_MAX_CANDIDATES = 6
_DEFAULT_DPI = 96
_VLM_IMAGE_MAX_WIDTH = 900
_VLM_JPEG_QUALITY = 68
_VLM_PROBE_MAX_WIDTH = 640
_VLM_PROBE_JPEG_QUALITY = 55
_CALIBRATION_MIN_TIMEOUT_SECONDS = 35.0
_CALIBRATION_MAX_TIMEOUT_SECONDS = 50.0

_TOC_HINT_RE = re.compile(
    r"(?:目\s*录|table\s+of\s+contents|\bcontents\b|第\s*[一二三四五六七八九十0-9]+\s*章|chapter\s+\d+)",
    re.I,
)
_IMAGE_PLACEHOLDER_RE = re.compile(r"\[图片\s*\d+(?::[^\]]*)?\]")


@dataclass(frozen=True, slots=True)
class SmartTocEntry:
    """A printed label is a navigation hint until its physical page is verified."""

    node_id: str
    parent_id: str | None
    level: Literal[1, 2, 3]
    title: str
    printed_page: int | None
    start_page: int | None
    end_page: int | None
    printed_label: str | None = None

    @property
    def calibrated(self) -> bool:
        return self.start_page is not None and self.end_page is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "parent_id": self.parent_id,
            "level": self.level,
            "title": self.title,
            "printed_page": self.printed_page,
            "printed_label": self.printed_label,
            "calibrated": self.calibrated,
            "navigation_only": not self.calibrated,
            "start_page": self.start_page,
            "end_page": self.end_page,
        }

    def to_outline_entry(self) -> OutlineEntry | None:
        if self.start_page is None or not self.calibrated:
            return None
        return OutlineEntry(
            locator=self.start_page,
            title=self.title,
            level=self.level,
            synthesised=False,
            printed_page=self.printed_page,
        )


@dataclass(frozen=True, slots=True)
class SmartTocResult:
    """Outcome of Smart TOC extraction and physical offset calibration."""

    entries: tuple[SmartTocEntry, ...]
    toc_source: Literal["vision_smart_toc", "parse_cache", "none"]
    printed_page_offset: int | None
    candidate_pages: tuple[int, ...] = ()
    error_reason: str | None = None
    calibration_error: str | None = None


_TEXT_TOC_LEADER_RE = re.compile(r"(?:\.{2,}|…+|·{2,})\s*[0-9ivxlcdm]+\s*$", re.I)
_TEXT_L1_HEADING_RE = re.compile(
    r"^\s*(?:"
    r"第\s*[一二三四五六七八九十百零〇两0-9]+\s*(?:章|部分|篇|讲)(?:\s*[:：.\-—]?\s*\S.*)?"
    r"|Chapter\s+\d+(?:\s*[:：.\-—]?\s*\S.*)?"
    r"|Part\s+[IVXLCDM0-9]+(?![A-Za-z])(?:\s*[:：.\-—]?\s*\S.*)?"
    r"|Appendix\s+[A-Z0-9]{1,3}(?![A-Za-z0-9])(?:\s*[:：.\-—]?\s*\S.*)?"
    r"|附录\s*[A-Z0-9一二三四五六七八九十]*(?:\s*[:：.\-—]?\s*\S.*)?"
    r")$",
    re.I,
)
_TEXT_L2_HEADING_RE = re.compile(
    r"^\s*(?:"
    r"§\s*\d+(?:\.\d+)*(?:\s+\S.*)?"
    r"|第\s*[一二三四五六七八九十0-9]+\s*节(?:\s*[:：.\-—]?\s*\S.*)?"
    r"|\d{1,2}\.\d{1,2}(?!\.\d)\s+\S.*"
    r")$",
    re.I,
)


_CONTENTS_LABEL_RE = re.compile(r"(?:目\s*录|(?:table\s+of\s+)?contents)\s*[:：]?", re.I)
_INDEX_PAGE_NUMBER_RE = re.compile(r"\s+\d{1,5}$")
_DECIMAL_BODY_RE = re.compile(
    r"^\d{1,2}\.\d{1,2}\s+(?:[+\-−*/×÷<=>≤≥%°\d]|"
    r"(?:is|was|are|equals?|kg|mg|g|km|cm|mm|m|ml|mph|hz|kwh)\b)",
    re.I,
)


def _is_text_index(lines: list[str]) -> bool:
    """Even a short contents leaf may list titles without dotted leaders."""
    if any(_CONTENTS_LABEL_RE.fullmatch(line) for line in lines[:4]):
        return True
    if sum(bool(_TEXT_TOC_LEADER_RE.search(line)) for line in lines[:40]) >= 4:
        return True
    chapters = [line for line in lines[:35] if len(line) <= 95 and _TEXT_L1_HEADING_RE.match(line)]
    return (
        len(chapters) >= 4
        or sum(bool(_INDEX_PAGE_NUMBER_RE.search(line)) for line in chapters) >= 2
    )


def _text_heading_level(line: str) -> Literal[1, 2] | None:
    if not 3 <= len(line) <= 95 or line.endswith(("。", "！", "？", ";", "；", ".")):
        return None
    if _TEXT_TOC_LEADER_RE.search(line):
        return None
    if _TEXT_L1_HEADING_RE.match(line):
        return 1
    if _TEXT_L2_HEADING_RE.match(line) and "=" not in line and not _DECIMAL_BODY_RE.match(line):
        return 2
    return None


def is_text_layer_toc(source: object, offset: object) -> bool:
    """Only text-inferred outlines have offset zero and a parse-cache source.

    Bookmarks reused through the parse cache have no printed page offset.
    """
    return source == "parse_cache" and type(offset) is int and offset == 0


def extract_text_layer_smart_toc(extraction: Any) -> SmartTocResult:
    """Extract a calibrated chapter/section TOC directly from a digital-text PDF layer.

    Unlike scanned PDFs, digital-text PDFs (even ones whose math symbols triggered
    ``formula_review_pages``) carry clean extractable text headings and must never
    block on a vision model just to build a table of contents.
    """
    empty = SmartTocResult(entries=(), toc_source="none", printed_page_offset=None)
    if getattr(extraction, "render_mode", "") != "pdf" or getattr(extraction, "unit", "page") != "page":
        return empty
    units = tuple(getattr(extraction, "units", ()) or ())
    unit_count = len(units)
    if unit_count <= 0:
        return empty

    scan_empty = set(getattr(extraction, "scan_empty_pages", ()) or ())
    garbled = set(getattr(extraction, "garbled_text_pages", ()) or ())
    unreadable_ratio = len(scan_empty | garbled) / max(1, unit_count)
    if unreadable_ratio >= 0.35:
        return empty

    non_empty = sum(
        1 for unit in units if _IMAGE_PLACEHOLDER_RE.sub("", str(unit or "")).strip()
    )
    if non_empty / max(1, unit_count) < 0.40:
        return empty

    raw_entries: list[dict[str, Any]] = []
    # Running heads recur between sections. Keep the first physical occurrence
    # and never reparent a later section beneath the repeated header.
    chapters_seen: set[str] = set()
    sections_seen: set[str] = set()
    for page_no, unit in enumerate(units, start=1):
        clean_page = _IMAGE_PLACEHOLDER_RE.sub("", str(unit or ""))
        lines = [" ".join(ln.split()).strip() for ln in clean_page.splitlines()]
        lines = [ln for ln in lines if ln]
        if not lines or _is_text_index(lines):
            continue

        for ln in lines[:25]:
            level = _text_heading_level(ln)
            if level is None:
                continue
            title_cf = ln.casefold()
            seen = chapters_seen if level == 1 else sections_seen
            if title_cf in seen:
                continue
            seen.add(title_cf)
            if level == 1:
                sections_seen.clear()
            raw_entries.append(
                {
                    "level": level,
                    "title": ln[:160],
                    "printed_page": page_no,
                    "printed_label": str(page_no),
                }
            )
            if len(raw_entries) >= 400:
                break
        if len(raw_entries) >= 400:
            break

    if not raw_entries:
        return empty
    if len(raw_entries) < 2 and not (unit_count <= 10 and raw_entries[0]["level"] == 1):
        return empty

    entries = _finalize_entries(raw_entries, offset=0, unit_count=unit_count)
    if not entries:
        return empty
    return SmartTocResult(
        entries=entries,
        toc_source="parse_cache",
        printed_page_offset=0,
    )


def is_scanned_without_toc(extraction: Any) -> bool:
    """Return True when *extraction* is a scanned PDF lacking a real bookmark outline."""
    if getattr(extraction, "render_mode", "") != "pdf" or getattr(extraction, "unit", "page") != "page":
        return False
    units = tuple(getattr(extraction, "units", ()) or ())
    if not units:
        return False
    outline = tuple(getattr(extraction, "outline", ()) or ())
    real_outline = [entry for entry in outline if not getattr(entry, "synthesised", False)]
    if len(real_outline) >= 3:
        return False

    scan_empty_pages = tuple(getattr(extraction, "scan_empty_pages", ()) or ())
    scan_ratio = len(scan_empty_pages) / max(1, len(units))
    if scan_ratio >= 0.55:
        return True

    non_empty = sum(
        1 for unit in units if _IMAGE_PLACEHOLDER_RE.sub("", str(unit or "")).strip()
    )
    searchable_ratio = non_empty / max(1, len(units))
    return searchable_ratio < 0.45


def _score_toc_candidate_png(
    png_bytes: bytes, page_no: int, *, unit_text: str = ""
) -> float:
    """Fast visual heuristic for identifying printed TOC pages among front matter."""
    score = 0.0
    clean_text = _IMAGE_PLACEHOLDER_RE.sub("", unit_text or "").strip()
    if clean_text and _TOC_HINT_RE.search(clean_text):
        score += 50.0

    # Front matter printed TOCs rarely live on page 1 (cover).
    if 2 <= page_no <= 12:
        score += 4.0
    elif page_no == 1:
        score -= 3.0

    try:
        from PIL import Image

        with Image.open(io.BytesIO(png_bytes)) as img:
            gray = img.convert("L").resize((200, 280))
            flat_fn = getattr(gray, "get_flattened_data", None)
            pixels = list(flat_fn() if callable(flat_fn) else gray.getdata())
        width, height = 200, 280
        dark_pixels = sum(1 for px in pixels if px < 205)
        ink_ratio = dark_pixels / float(width * height)
        if ink_ratio < 0.012:
            return score - 20.0
        if ink_ratio > 0.48:
            return score - 15.0
        if 0.03 <= ink_ratio <= 0.28:
            score += 12.0
        else:
            score += 4.0

        # Segment horizontal text-line bands and count full-width table borders.
        row_darks: list[int] = []
        solid_rules = 0
        for y in range(height):
            row = pixels[y * width : (y + 1) * width]
            row_dark = sum(1 for px in row if px < 205)
            row_darks.append(row_dark)
            if row_dark > int(width * 0.60):
                solid_rules += 1

        bands: list[tuple[int, int]] = []
        in_band = False
        band_start = 0
        for y, row_dark in enumerate(row_darks):
            has_ink = row_dark >= 4
            if has_ink and not in_band:
                in_band = True
                band_start = y
            elif not has_ink and in_band:
                in_band = False
                if y - band_start >= 2:
                    bands.append((band_start, y))
        if in_band and height - band_start >= 2:
            bands.append((band_start, height))

        line_bands = len(bands)
        if 8 <= line_bands <= 65:
            score += min(25.0, float(line_bands) * 0.65)
        elif line_bands > 0:
            score += min(8.0, float(line_bands) * 0.3)

        # Printed TOC signature: left heading text + sparse/dotted middle gap + compact right page number.
        body_bands = [
            b for b in bands if b[0] >= int(height * 0.10) and b[1] <= int(height * 0.92)
        ]
        x_l0, x_l1 = int(width * 0.08), int(width * 0.52)
        x_m0, x_m1 = int(width * 0.52), int(width * 0.80)
        x_r0, x_r1 = int(width * 0.80), int(width * 0.95)
        toc_like_lines = 0
        for y0, y1 in body_bands:
            bh = max(1, y1 - y0)
            col_dark = [0] * width
            for y in range(y0, y1):
                row = pixels[y * width : (y + 1) * width]
                for x in range(width):
                    if row[x] < 205:
                        col_dark[x] += 1
            left_cols = sum(1 for c in col_dark[x_l0:x_l1] if c > 0)
            right_cols = sum(1 for c in col_dark[x_r0:x_r1] if c > 0)
            left_density = sum(col_dark[x_l0:x_l1]) / float(bh * max(1, x_l1 - x_l0))
            mid_density = sum(col_dark[x_m0:x_m1]) / float(bh * max(1, x_m1 - x_m0))
            if (
                left_cols >= 6
                and 2 <= right_cols <= 18
                and left_density > 0.04
                and mid_density < left_density * 0.55
            ):
                toc_like_lines += 1

        toc_ratio = toc_like_lines / max(1, len(body_bands))
        toc_bonus = min(30.0, toc_like_lines * 1.4) + (
            12.0 if toc_ratio >= 0.45 and toc_like_lines >= 6 else 0.0
        )
        rule_penalty = min(20.0, max(0, solid_rules - 2) * 3.5)
        score += toc_bonus - rule_penalty
    except Exception:  # noqa: BLE001
        pass
    return score


def _encode_vlm_image(
    raw_bytes: bytes,
    *,
    max_width: int = _VLM_IMAGE_MAX_WIDTH,
    quality: int = _VLM_JPEG_QUALITY,
) -> tuple[str, bytes]:
    """Downscale and JPEG-compress a rendered PDF page for fast, reliable VLM upload.

    Raw 150-DPI textbook PNGs run ~900 KB–1.2 MB per page (~7.5 MB base64 for 6 pages),
    causing cloud VLMs to time out. Resizing to <=1024px wide and saving as quality-72
    JPEG cuts payload size by ~10x (~70–100 KB/page) while keeping CJK TOC text sharp.
    Falls back to ``("image/png", raw_bytes)`` if *raw_bytes* is not a valid image
    (e.g. synthetic byte fixtures in unit tests).
    """
    if not raw_bytes:
        return "image/png", raw_bytes
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw_bytes)) as img:
            w, h = img.size
            if w > max_width and max_width > 0:
                new_h = max(1, int(round(h * (max_width / float(w)))))
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
                img = img.resize((max_width, new_h), resample)
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                rgba = img.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[-1])
                rgb = bg
            elif img.mode != "RGB":
                rgb = img.convert("RGB")
            else:
                rgb = img
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=quality, optimize=True)
            encoded = buf.getvalue()
            if encoded:
                return "image/jpeg", encoded
    except Exception:  # noqa: BLE001
        pass
    return "image/png", raw_bytes


def _select_scored_toc_candidates(
    pdf_path: Path,
    extraction: Any,
    *,
    max_front_pages: int = _DEFAULT_MAX_FRONT_PAGES,
    max_candidates: int = _DEFAULT_MAX_CANDIDATES,
    dpi: int = _DEFAULT_DPI,
) -> list[tuple[int, bytes, float]]:
    """Render up to *max_front_pages* at *dpi* DPI and select at most *max_candidates* TOC pages with scores."""
    from deeptutor.reading.vision_ocr import render_pdf_page_png

    units = tuple(getattr(extraction, "units", ()) or ())
    total_pages = len(units)
    if total_pages <= 0:
        return []
    limit = min(max(1, max_front_pages), total_pages)
    rendered: list[tuple[int, bytes, float]] = []
    for page_no in range(1, limit + 1):
        try:
            png_bytes = render_pdf_page_png(pdf_path, page_no, dpi=dpi)
        except Exception:  # noqa: BLE001
            continue
        unit_text = str(units[page_no - 1]) if page_no - 1 < len(units) else ""
        score = _score_toc_candidate_png(png_bytes, page_no, unit_text=unit_text)
        rendered.append((page_no, png_bytes, score))

    if not rendered:
        return []
    if len(rendered) <= max_candidates:
        return rendered

    # When strong printed-TOC pages stand out clearly (e.g. score >= 55 with right-aligned
    # page numbers & dotted leaders), send ONLY that focused TOC cluster instead of padding
    # with unrelated prefaces or chapter tables — cuts VLM tokens & guarantees accurate offset.
    peak_score = max(item[2] for item in rendered)
    if peak_score >= 55.0:
        cutoff = max(48.0, peak_score - 28.0)
        confident = [item for item in rendered if item[2] >= cutoff]
        if confident:
            if len(confident) <= max_candidates:
                return sorted(confident, key=lambda item: item[0])
            ranked_conf = sorted(confident, key=lambda item: (-item[2], item[0]))
            return sorted(ranked_conf[:max_candidates], key=lambda item: item[0])

    ranked = sorted(rendered, key=lambda item: (-item[2], item[0]))
    return sorted(ranked[:max_candidates], key=lambda item: item[0])


def select_toc_candidate_pages(
    pdf_path: Path,
    extraction: Any,
    *,
    max_front_pages: int = _DEFAULT_MAX_FRONT_PAGES,
    max_candidates: int = _DEFAULT_MAX_CANDIDATES,
    dpi: int = _DEFAULT_DPI,
) -> list[tuple[int, bytes]]:
    """Render up to *max_front_pages* at *dpi* DPI and select at most *max_candidates* TOC pages."""
    scored = _select_scored_toc_candidates(
        pdf_path,
        extraction,
        max_front_pages=max_front_pages,
        max_candidates=max_candidates,
        dpi=dpi,
    )
    return [(page_no, png_bytes) for page_no, png_bytes, _ in scored]


async def _invoke_vlm(
    client: Any,
    *,
    system_prompt: str,
    user_text: str,
    image_bytes_list: list[bytes],
    timeout_sec: float,
    max_tokens: int = 2400,
    semaphore: asyncio.Semaphore | None = None,
    image_max_width: int = _VLM_IMAGE_MAX_WIDTH,
    image_jpeg_quality: int = _VLM_JPEG_QUALITY,
) -> str:
    content: list[dict[str, Any]] = [{"type": "text", "text": user_text}]
    for raw_img in image_bytes_list:
        mime, payload = _encode_vlm_image(
            raw_img,
            max_width=image_max_width,
            quality=image_jpeg_quality,
        )
        b64 = base64.b64encode(payload).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})

    messages = [{"role": "user", "content": content}]
    from deeptutor.reading.vision_ocr import get_vlm_page_semaphore

    gate = semaphore if semaphore is not None else get_vlm_page_semaphore()
    async with gate:
        if hasattr(client, "complete_messages"):
            call_result = client.complete_messages(
                [{"role": "system", "content": system_prompt}, *messages],
                temperature=0.1,
                max_tokens=max_tokens,
                max_retries=0,
                require_image=True,
                allow_image_fallback=False,
            )
        elif hasattr(client, "complete"):
            call_result = client.complete(
                "",
                system_prompt=system_prompt,
                history=messages,
                temperature=0.1,
                max_tokens=max_tokens,
                max_retries=0,
                require_image=True,
                allow_image_fallback=False,
            )
        else:
            raise TypeError("Vision client does not expose complete_messages() or complete()")
        if inspect.isawaitable(call_result):
            raw = await asyncio.wait_for(call_result, timeout=max(0.5, float(timeout_sec)))
        else:
            raw = call_result
    return str(raw or "").strip()


def _coerce_positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 1 else None
    if isinstance(value, float) and value.is_integer():
        iv = int(value)
        return iv if iv >= 1 else None
    if isinstance(value, str):
        cleaned = value.strip()
        if re.fullmatch(r"[0-9]{1,9}", cleaned):
            iv = int(cleaned)
            return iv if iv >= 1 else None
    return None


def _parse_toc_entries_json(raw: str) -> list[dict[str, Any]]:
    from deeptutor.utils.json_parser import parse_json_response

    parsed = parse_json_response(raw, fallback=None)
    if parsed is None:
        return []
    if isinstance(parsed, dict):
        items = parsed.get("entries")
        if not isinstance(items, list):
            return []
    elif isinstance(parsed, list):
        items = parsed
    else:
        return []

    out: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            raw_level = _coerce_positive_int(item[0]) or 1
            title = " ".join(str(item[1] or "").split()).strip()
            label = item[2] if len(item) >= 3 else None
        elif isinstance(item, dict):
            title = " ".join(str(item.get("title") or "").split()).strip()
            raw_level = _coerce_positive_int(item.get("level")) or 1
            label = item.get("printed_page")
        else:
            continue
        if not title:
            continue
        level: Literal[1, 2, 3] = (
            1 if raw_level <= 1 else (2 if raw_level == 2 else 3)
        )
        out.append(
            {
                "level": level,
                "title": title[:160],
                "printed_page": _coerce_positive_int(label),
                "printed_label": str(label).strip() if label is not None else None,
            }
        )
        if len(out) >= 400:
            break
    return out


def _title_match_in_unit(title: str, unit_text: str) -> bool:
    clean = _IMAGE_PLACEHOLDER_RE.sub("", unit_text or "")
    norm_unit = re.sub(r"\s+", " ", clean).strip().casefold()
    if not norm_unit:
        return False
    norm_title = re.sub(r"\s+", " ", title).strip().casefold()
    if len(norm_title) >= 4 and norm_title in norm_unit:
        return True
    # Try core heading text after chapter prefix (e.g. "第1章 概率论的基本概念" -> "概率论的基本概念")
    parts = [p for p in re.split(r"[\s:：]+", norm_title) if len(p) >= 3]
    return any(p in norm_unit for p in parts[-2:])


def normalize_cached_toc_hints(hints: Any) -> list[dict[str, Any]]:
    """Convert persisted ``smart_toc_hints`` dicts back into raw TOC entries."""
    if not isinstance(hints, list):
        return []
    rows: list[dict[str, Any]] = []
    for item in hints:
        if not isinstance(item, dict):
            continue
        title = " ".join(str(item.get("title") or "").split()).strip()
        if not title:
            continue
        raw_level = _coerce_positive_int(item.get("level")) or 1
        level: Literal[1, 2, 3] = (
            1 if raw_level <= 1 else (2 if raw_level == 2 else 3)
        )
        printed_page = _coerce_positive_int(item.get("printed_page"))
        printed_label = item.get("printed_label")
        if printed_label is None and printed_page is not None:
            printed_label = str(printed_page)
        rows.append(
            {
                "level": level,
                "title": title[:160],
                "printed_page": printed_page,
                "printed_label": (
                    str(printed_label).strip() if printed_label is not None else None
                ),
            }
        )
        if len(rows) >= 400:
            break
    return rows


def estimate_toc_max_page(
    pdf_path: Path | str,
    extraction: Any,
    *,
    max_front_pages: int = _DEFAULT_MAX_FRONT_PAGES,
    max_candidates: int = _DEFAULT_MAX_CANDIDATES,
    dpi: int = _DEFAULT_DPI,
) -> int:
    """Estimate the last front-matter TOC physical page locally (zero VLM calls)."""
    try:
        scored = _select_scored_toc_candidates(
            Path(pdf_path),
            extraction,
            max_front_pages=max_front_pages,
            max_candidates=max_candidates,
            dpi=dpi,
        )
    except Exception:  # noqa: BLE001
        return 0
    return max((page_no for page_no, _, _ in scored), default=0)


async def calibrate_printed_page_offset(
    pdf_path: Path,
    raw_entries: list[dict[str, Any]],
    extraction: Any,
    *,
    max_toc_page: int = 0,
    client: Any | None = None,
    timeout_sec: float = _CALIBRATION_MIN_TIMEOUT_SECONDS,
    dpi: int = _DEFAULT_DPI,
    offset_probe_fn: Callable[..., Any] | None = None,
    error_sink: dict[str, str] | None = None,
) -> int | None:
    """Return a verified physical-minus-printed offset; None means unconfirmed."""
    def _record_error(code: str) -> None:
        if error_sink is not None:
            error_sink["error"] = code

    units = tuple(getattr(extraction, "units", ()) or ())
    unit_count = len(units)
    if unit_count <= 0:
        _record_error("offset_not_found")
        return None

    anchor = next(
        (
            e
            for e in raw_entries
            if e.get("level") == 1 and isinstance(e.get("printed_page"), int)
        ),
        None,
    ) or next(
        (e for e in raw_entries if isinstance(e.get("printed_page"), int)),
        None,
    )
    if anchor is None:
        _record_error("offset_not_found")
        return None

    printed_p = int(anchor["printed_page"])
    anchor_title = str(anchor["title"])

    # A TOC is itself a dense list of title matches. Only independent body
    # headings with the same offset count as corroboration.
    votes: dict[int, set[int]] = {}
    headings = [e for e in raw_entries if e.get("level") == 1]
    for entry in (headings if len(headings) >= 2 else raw_entries)[:24]:
        printed = _coerce_positive_int(entry.get("printed_page"))
        title = str(entry.get("title") or "").strip()
        if not printed or not title:
            continue
        matches = []
        for phys in range(max(1, max_toc_page + 1, printed - 3), min(unit_count, printed + 40) + 1):
            lines = str(units[phys - 1] or "").strip().splitlines()[:5]
            if any(_title_match_in_unit(title, line) and not re.search(r"(?:\.{2,}|…+)\s*\d+$", line)
                   for line in lines):
                matches.append(phys)
        if len(matches) == 1:
            votes.setdefault(matches[0] - printed, set()).add(printed)
    if votes:
        best = max(votes, key=lambda k: len(votes[k]))
        if len(votes[best]) >= 2 and len(votes[best]) * 2 > sum(map(len, votes.values())):
            return best

    # 2. Candidate physical pages for visual offset probe.
    # Keep start_cand first so immediate-body books match on index 0, and space out
    # subsequent probes (+2, +6, +12) so trailing TOC/preface/blank pages do not
    # waste all probe slots.
    start_cand = max(1, printed_p, max_toc_page + 1 if max_toc_page > 0 else printed_p)
    cand_pages: list[int] = []
    for delta in (0, 2, 6, 12):
        cand = start_cand + delta
        if 1 <= cand <= unit_count and cand not in cand_pages:
            cand_pages.append(cand)
        if len(cand_pages) >= 4:
            break
    if not cand_pages:
        _record_error("offset_not_found")
        return None

    if offset_probe_fn is not None:
        try:
            probed = offset_probe_fn(pdf_path, anchor, cand_pages)
            if asyncio.iscoroutine(probed):
                probed = await asyncio.wait_for(probed, timeout=max(0.5, timeout_sec))
            if isinstance(probed, int) and not isinstance(probed, bool):
                if max_toc_page < probed <= unit_count:
                    return probed - printed_p
            _record_error("offset_not_found")
        except (TimeoutError, asyncio.TimeoutError) as exc:
            _record_error("offset_calibration_timeout")
            logger.warning("Smart TOC offset probe timed out for %s: %s", pdf_path.name, exc)
            return None
        except Exception as exc:  # noqa: BLE001
            _record_error(f"offset_calibration_error:{type(exc).__name__}")
            logger.warning("Smart TOC offset probe failed for %s: %s", pdf_path.name, exc)
            return None
        return None

    if client is None or timeout_sec < 0.8:
        _record_error("offset_calibration_skipped")
        return None

    try:
        from deeptutor.reading.vision_ocr import render_pdf_page_png

        probe_pages = cand_pages[:3]
        probe_pairs = await asyncio.to_thread(
            lambda: [
                (p, render_pdf_page_png(pdf_path, p, dpi=dpi))
                for p in probe_pages
            ]
        )
        if not probe_pairs:
            _record_error("offset_not_found")
            return None
        sys_p = (
            "You calibrate textbook printed page numbers from page images. "
            "Respond strictly with compact JSON only."
        )
        usr_p = (
            f"Target heading: '{anchor_title}' (printed page {printed_p}). "
            f"We provide {len(probe_pairs)} textbook page images (0-indexed). "
            "For each image, read its Arabic body printed page number from the page header or footer "
            "(use null for blank, cover, preface, Roman-numeral, or Table of Contents pages). "
            "Also set matched_index to the 0-based image index showing the target heading, or null. "
            "Return JSON only: "
            "{\"matched_index\": int_or_null, \"printed_pages\": [{\"index\": int, \"printed_page\": int_or_null}]}"
        )
        raw = await _invoke_vlm(
            client,
            system_prompt=sys_p,
            user_text=usr_p,
            image_bytes_list=[img for _, img in probe_pairs],
            timeout_sec=timeout_sec,
            max_tokens=320,
            image_max_width=_VLM_PROBE_MAX_WIDTH,
            image_jpeg_quality=_VLM_PROBE_JPEG_QUALITY,
        )
        from deeptutor.utils.json_parser import parse_json_response

        parsed = parse_json_response(raw, fallback=None)
        if isinstance(parsed, dict):
            matched_idx = parsed.get("matched_index")
            if (
                isinstance(matched_idx, int)
                and not isinstance(matched_idx, bool)
                and 0 <= matched_idx < len(probe_pairs)
            ):
                cand_offset = probe_pairs[matched_idx][0] - printed_p
                if max_toc_page < printed_p + cand_offset <= unit_count:
                    return cand_offset
            offsets: list[tuple[int, int]] = []
            for row in parsed.get("printed_pages") or ():
                if not isinstance(row, dict):
                    continue
                idx = row.get("index")
                det_p = _coerce_positive_int(row.get("printed_page"))
                if (
                    isinstance(idx, int)
                    and not isinstance(idx, bool)
                    and 0 <= idx < len(probe_pairs)
                    and det_p is not None
                ):
                    cand_offset = probe_pairs[idx][0] - det_p
                    if max_toc_page < printed_p + cand_offset <= unit_count:
                        offsets.append((idx, cand_offset))
            unique_offsets = {off for _, off in offsets}
            if len(offsets) >= 2 and len(unique_offsets) == 1:
                return offsets[0][1]
            if len(offsets) == 1:
                return offsets[0][1]
        _record_error("offset_not_found")
        logger.warning(
            "Smart TOC offset calibration could not confirm printed page offset for %s (candidates=%s)",
            pdf_path.name,
            [p for p, _ in probe_pairs],
        )
    except (TimeoutError, asyncio.TimeoutError) as exc:
        _record_error("offset_calibration_timeout")
        logger.warning(
            "Smart TOC offset calibration timed out for %s after %.1fs: %s",
            pdf_path.name,
            timeout_sec,
            exc,
        )
    except Exception as exc:  # noqa: BLE001
        _record_error(f"offset_calibration_error:{type(exc).__name__}")
        logger.warning(
            "Smart TOC offset calibration failed for %s (%s): %s",
            pdf_path.name,
            type(exc).__name__,
            exc,
        )
    return None


def _finalize_entries(
    raw_entries: list[dict[str, Any]],
    *,
    offset: int | None,
    unit_count: int,
) -> tuple[SmartTocEntry, ...]:
    if not raw_entries or unit_count <= 0:
        return ()

    # Preserve printed order. A restart of Arabic numbering needs a separate
    # calibration; a Roman preface does not consume the body offset.
    positioned = []
    last_verified = 0
    for row in raw_entries:
        printed = _coerce_positive_int(row.get("printed_page"))
        label = row.get("printed_label", row.get("printed_page"))
        start_p = printed + offset if printed and type(offset) is int else None
        if start_p is not None and 1 <= start_p <= unit_count:
            if start_p < last_verified:
                offset = start_p = None
            else:
                last_verified = start_p
        else:
            start_p = None
        positioned.append((start_p, int(row["level"]), str(row["title"]), printed, label))

    finalized: list[SmartTocEntry] = []
    stack: list[tuple[int, str]] = []
    for i, (start_p, level, title, printed, label) in enumerate(positioned):
        end_p = None
        if start_p is not None:
            end_p = unit_count
            for later_start, later_level, *_ in positioned[i + 1 :]:
                if later_start is not None and later_level <= level and later_start > start_p:
                    end_p = later_start - 1
                    break
        while stack and stack[-1][0] >= level:
            stack.pop()
        parent_id = stack[-1][1] if stack else None
        node_id = f"stoc_{i}"
        clamped_level: Literal[1, 2, 3] = 1 if level <= 1 else (2 if level == 2 else 3)
        finalized.append(
            SmartTocEntry(
                node_id=node_id,
                parent_id=parent_id,
                level=clamped_level,
                title=title,
                printed_page=printed,
                printed_label=str(label) if label is not None else None,
                start_page=start_p,
                end_page=end_p,
            )
        )
        stack.append((clamped_level, node_id))
    return tuple(finalized)


async def extract_smart_toc(
    pdf_path: Path | str,
    extraction: Any,
    *,
    max_front_pages: int = _DEFAULT_MAX_FRONT_PAGES,
    max_candidates: int = _DEFAULT_MAX_CANDIDATES,
    timeout_sec: float = _DEFAULT_TIMEOUT_SECONDS,
    dpi: int = _DEFAULT_DPI,
    vision_client: Any | None = None,
    allow_client_resolution: bool = True,
    offset_probe_fn: Callable[..., Any] | None = None,
    manual_offset: int | None = None,
    on_progress: Callable[[str, int, int], None] | None = None,
) -> SmartTocResult:
    """Extract a calibrated Smart TOC from front-matter pages of a scanned PDF (fail-open)."""
    def _report_progress(stage: str, current: int, total: int) -> None:
        if on_progress is None:
            return
        try:
            on_progress(stage, int(current), int(total))
        except Exception:  # noqa: BLE001
            pass

    empty = SmartTocResult(entries=(), toc_source="none", printed_page_offset=None)
    source = Path(pdf_path)
    units = tuple(getattr(extraction, "units", ()) or ())
    unit_count = len(units)
    if unit_count <= 0 or not source.is_file():
        return empty

    started = time.perf_counter()

    client = vision_client
    if client is None and not allow_client_resolution:
        # A sparse cached parse may need a TOC, but does not authorize a paid call.
        return empty
    if client is None:
        try:
            from deeptutor.services.llm.vision_bridge import resolve_vision_client

            client, _ = await asyncio.to_thread(resolve_vision_client)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Smart TOC vision client resolution failed: %s", exc)
            return empty
    if client is None:
        return empty

    try:
        scored_candidates = await asyncio.to_thread(
            _select_scored_toc_candidates,
            source,
            extraction,
            max_front_pages=max_front_pages,
            max_candidates=max_candidates,
            dpi=dpi,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Smart TOC candidate page selection failed for %s: %s", source.name, exc)
        return SmartTocResult(
            entries=(),
            toc_source="none",
            printed_page_offset=None,
            error_reason=f"render_failed:{type(exc).__name__}",
        )

    if not scored_candidates:
        return empty

    candidate_pages = tuple(page_no for page_no, _, _ in scored_candidates)
    _report_progress("scan_candidates", 0, len(scored_candidates))
    remaining = timeout_sec - (time.perf_counter() - started)
    if remaining <= 0.3:
        return SmartTocResult(
            entries=(),
            toc_source="none",
            printed_page_offset=None,
            candidate_pages=candidate_pages,
            error_reason="timeout",
        )

    sys_prompt = (
        "You extract structured Table of Contents entries from textbook page images. "
        "Output ONLY compact valid JSON with key 'entries' as a list of 3-item arrays "
        "[level, title, printed_page], where level is 1 (chapter/part), 2 (section), or 3 (subsection), "
        "and printed_page is the exact printed label (including Roman numerals) or null. Example: "
        "{\"entries\":[[1,\"第1章 概率论的基本概念\",1],[2,\"§1 随机试验\",1]]}. "
        "If none of the images contain a Table of Contents, return {\"entries\":[]}."
    )

    confirmed_toc_pages: set[int] = set()

    async def _run_batch(
        batch: list[tuple[int, bytes, float]],
        call_timeout: float,
        *,
        max_tokens: int = 2200,
        semaphore: asyncio.Semaphore | None = None,
    ) -> str:
        pages_label = ", ".join(str(p) for p, _, _ in batch)
        user_text = (
            "Extract the complete Table of Contents hierarchy and printed page numbers from "
            f"{len(batch)} front-matter page image(s) (PDF page {pages_label}). "
            "Include toc_pages with only the PDF page numbers that contain TOC entries. Return compact JSON only."
        )
        response = await _invoke_vlm(
            client,
            system_prompt=sys_prompt,
            user_text=user_text,
            image_bytes_list=[img for _, img, _ in batch],
            timeout_sec=call_timeout,
            max_tokens=max_tokens,
            semaphore=semaphore,
        )
        if _parse_toc_entries_json(response):
            if len(batch) == 1:
                confirmed_toc_pages.add(batch[0][0])
            else:
                from deeptutor.utils.json_parser import parse_json_response

                parsed = parse_json_response(response, fallback=None)
                declared = parsed.get("toc_pages") if isinstance(parsed, dict) else None
                if isinstance(declared, list):
                    allowed = {p for p, _, _ in batch}
                    confirmed_toc_pages.update(p for p in declared if type(p) is int and p in allowed)
        return response

    def _merge_parsed_responses(responses: list[Any]) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen_keys: set[tuple[int, str, str | None]] = set()
        for res in responses:
            if isinstance(res, Exception):
                continue
            for row in _parse_toc_entries_json(str(res or "")):
                dedup_key = (int(row["level"]), str(row["title"]), row.get("printed_label"))
                if dedup_key not in seen_keys:
                    seen_keys.add(dedup_key)
                    merged.append(row)
        return merged

    raw_entries: list[dict[str, Any]] = []
    last_error: str | None = None
    peak_score = max(item[2] for item in scored_candidates)

    # For confident multi-page printed TOCs (>= 2 dense TOC pages), run 1-page-per-request
    # concurrently right from t=0 (up to 4 slots, ~1000 max_tokens/page) instead of burning
    # 45-55s on one monolithic multi-page decode that starves fallback under peak API load.
    if len(scored_candidates) >= 2 and peak_score >= 55.0:
        toc_sem = asyncio.Semaphore(min(4, len(scored_candidates)))
        per_page_timeout = min(max(8.0, remaining - 5.0), 50.0)
        completed_pages = 0
        total_toc_pages = len(scored_candidates)

        async def _extract_single_page(
            idx: int, item: tuple[int, bytes, float]
        ) -> str:
            nonlocal completed_pages
            if idx > 0:
                await asyncio.sleep(0.12 * idx)
            try:
                return await _run_batch(
                    [item],
                    per_page_timeout,
                    max_tokens=1100,
                    semaphore=toc_sem,
                )
            finally:
                completed_pages += 1
                _report_progress("toc_page", completed_pages, total_toc_pages)

        page_results = await asyncio.gather(
            *(_extract_single_page(i, item) for i, item in enumerate(scored_candidates)),
            return_exceptions=True,
        )
        for item, res in zip(scored_candidates, page_results):
            if isinstance(res, Exception):
                logger.warning(
                    "Smart TOC page %s extraction failed for %s (%s): %s",
                    item[0],
                    source.name,
                    type(res).__name__,
                    res,
                )
        raw_entries = _merge_parsed_responses(list(page_results))
        if not raw_entries:
            first_exc = next((r for r in page_results if isinstance(r, Exception)), None)
            if first_exc is not None:
                last_error = (
                    "timeout"
                    if isinstance(first_exc, (TimeoutError, asyncio.TimeoutError))
                    else f"vlm_error:{type(first_exc).__name__}"
                )
    else:
        first_timeout = min(remaining, max(1.0, timeout_sec * 0.55))
        try:
            raw_response = await _run_batch(scored_candidates, first_timeout)
            raw_entries = _parse_toc_entries_json(raw_response)
        except Exception as exc:  # noqa: BLE001
            last_error = (
                "timeout"
                if isinstance(exc, (TimeoutError, asyncio.TimeoutError))
                else f"vlm_error:{type(exc).__name__}"
            )
            logger.warning(
                "Smart TOC VLM extraction failed for %s (%s): %s",
                source.name,
                type(exc).__name__,
                exc,
            )
            remaining_after = timeout_sec - (time.perf_counter() - started)
            if len(scored_candidates) >= 2 and remaining_after >= 8.0:
                toc_sem = asyncio.Semaphore(min(4, len(scored_candidates)))
                chunk_timeout = min(max(8.0, remaining_after * 0.85), 40.0)
                chunk_results = await asyncio.gather(
                    *(
                        _run_batch(
                            [item],
                            chunk_timeout,
                            max_tokens=1100,
                            semaphore=toc_sem,
                        )
                        for item in scored_candidates
                    ),
                    return_exceptions=True,
                )
                for item, chunk_res in zip(scored_candidates, chunk_results):
                    if isinstance(chunk_res, Exception):
                        logger.warning(
                            "Smart TOC page %s fallback failed for %s (%s): %s",
                            item[0],
                            source.name,
                            type(chunk_res).__name__,
                            chunk_res,
                        )
                merged = _merge_parsed_responses(list(chunk_results))
                if merged:
                    raw_entries = merged
                    last_error = None

    if last_error is not None:
        return SmartTocResult(
            entries=(),
            toc_source="none",
            printed_page_offset=None,
            candidate_pages=candidate_pages,
            error_reason=last_error,
        )

    if not raw_entries:
        logger.warning(
            "Smart TOC VLM returned 0 parseable entries for %s (pages=%s)",
            source.name,
            candidate_pages,
        )
        return empty

    remaining = timeout_sec - (time.perf_counter() - started)
    _report_progress("calibrate_offset", len(scored_candidates), len(scored_candidates))
    calibration_diag: dict[str, str] = {}
    if manual_offset is not None:
        offset: int | None = int(manual_offset)
    else:
        if timeout_sec >= _CALIBRATION_MIN_TIMEOUT_SECONDS:
            calibration_timeout = max(
                _CALIBRATION_MIN_TIMEOUT_SECONDS,
                min(_CALIBRATION_MAX_TIMEOUT_SECONDS, remaining),
            )
        else:
            calibration_timeout = max(
                0.8,
                min(timeout_sec, max(remaining, timeout_sec * 0.5)),
            )
        offset = await calibrate_printed_page_offset(
            source,
            raw_entries,
            extraction,
            max_toc_page=max(confirmed_toc_pages, default=0),
            client=client,
            timeout_sec=calibration_timeout,
            dpi=dpi,
            offset_probe_fn=offset_probe_fn,
            error_sink=calibration_diag,
        )

    entries = _finalize_entries(raw_entries, offset=offset, unit_count=unit_count)
    if not entries:
        return empty

    cal_error = calibration_diag.get("error") if offset is None else None
    return SmartTocResult(
        entries=entries,
        toc_source="vision_smart_toc",
        printed_page_offset=offset,
        candidate_pages=candidate_pages,
        error_reason=cal_error,
        calibration_error=cal_error,
    )


finalize_smart_toc_entries = _finalize_entries


__all__ = [
    "SmartTocEntry",
    "SmartTocResult",
    "calibrate_printed_page_offset",
    "estimate_toc_max_page",
    "extract_smart_toc",
    "extract_text_layer_smart_toc",
    "finalize_smart_toc_entries",
    "is_scanned_without_toc",
    "is_text_layer_toc",
    "normalize_cached_toc_hints",
    "select_toc_candidate_pages",
]
