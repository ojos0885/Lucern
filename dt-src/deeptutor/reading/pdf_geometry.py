"""Pure PDF geometry summary helper using ``deeptutor.services.pdf_backend`` only."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
import math
from pathlib import Path
import re
import statistics
from typing import Any

from deeptutor.services.pdf_backend import PdfDocument, open_pdf


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = max(0.0, min(1.0, q)) * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return float(sorted_vals[lo]) * (1.0 - frac) + float(sorted_vals[hi]) * frac


def _estimate_columns_from_lines(lines: Sequence[Any], page_width: float) -> float:
    if not lines or page_width <= 1.0:
        return 1.0
    x0_norms = []
    for ln in lines:
        bbox = getattr(ln, "bbox", None)
        txt = str(getattr(ln, "text", "") or "").strip()
        if bbox is None or len(txt) < 3:
            continue
        x0_n = max(0.0, min(1.0, float(bbox.x0) / page_width))
        w_n = max(0.0, float(bbox.width) / page_width)
        if w_n <= 0.55:
            x0_norms.append(x0_n)
    if len(x0_norms) < 8:
        return 1.0
    left_band = sum(1 for x in x0_norms if x < 0.35)
    mid_band = sum(1 for x in x0_norms if 0.42 <= x < 0.72)
    right_band = sum(1 for x in x0_norms if x >= 0.68)
    total = len(x0_norms)
    if left_band >= 0.25 * total and mid_band >= 0.25 * total and right_band >= 0.15 * total:
        return 3.0
    if left_band >= 0.25 * total and mid_band >= 0.25 * total:
        return 2.0
    return 1.0


def compute_pdf_geometry_summary(
    pdf_source: PdfDocument | str | Path,
    *,
    max_sample_pages: int = 10,
) -> dict[str, float]:
    """Sample front/middle/tail pages via ``deeptutor.services.pdf_backend`` only (0 pymupdf/pypdfium2)."""
    owns_doc = False
    if isinstance(pdf_source, (str, Path)):
        doc = open_pdf(pdf_source)
        owns_doc = True
    else:
        doc = pdf_source

    try:
        total_pages = max(1, int(getattr(doc, "page_count", 0) or len(doc)))
        n_sample = max(1, min(total_pages, int(max_sample_pages)))
        # Deterministic front + middle + tail sampling indices
        indices: list[int] = []
        front_n = min(3, total_pages)
        indices.extend(range(front_n))
        if total_pages > front_n:
            indices.append(total_pages - 1)
            if total_pages > front_n + 1:
                indices.append(total_pages - 2)
        step = max(1, total_pages // max(1, n_sample))
        idx = front_n
        while len(indices) < n_sample and idx < total_pages:
            if idx not in indices:
                indices.append(idx)
            idx += step
        sample_indices = sorted(set(i for i in indices if 0 <= i < total_pages))[:n_sample]

        aspect_ratios: list[float] = []
        page_areas: list[float] = []
        chars_per_page: list[float] = []
        image_ratios: list[float] = []
        lines_per_page: list[float] = []
        font_sizes: list[float] = []
        short_lines = 0
        total_lines = 0
        drawings_sum = 0.0
        col_estimates: list[float] = []
        boundary_lines: list[str] = []

        for page_idx in sample_indices:
            page = doc[page_idx]
            rect = page.rect
            pw = max(1.0, float(rect.width))
            ph = max(1.0, float(rect.height))
            aspect_ratios.append(pw / ph)
            page_area = pw * ph
            page_areas.append(page_area)

            try:
                t_lines = page.text_lines()
            except Exception:
                t_lines = []
            if t_lines:
                lines_per_page.append(float(len(t_lines)))
                page_chars = 0
                for ln in t_lines:
                    txt = str(getattr(ln, "text", "") or "").strip()
                    page_chars += len(txt)
                    total_lines += 1
                    if len(txt) <= 32:
                        short_lines += 1
                    fs = float(getattr(ln, "max_font_size", 0.0) or 0.0)
                    if 2.0 <= fs <= 144.0:
                        font_sizes.append(fs)
                chars_per_page.append(float(page_chars))
                if page_idx < 3:
                    col_estimates.append(_estimate_columns_from_lines(t_lines, pw))
                first_txt = str(getattr(t_lines[0], "text", "") or "").strip()
                last_txt = str(getattr(t_lines[-1], "text", "") or "").strip()
                if first_txt:
                    boundary_lines.append(re.sub(r"\d+", "#", first_txt.casefold())[:64])
                if last_txt and last_txt != first_txt:
                    boundary_lines.append(re.sub(r"\d+", "#", last_txt.casefold())[:64])
            else:
                try:
                    raw_txt = page.extract_text() or ""
                except Exception:
                    raw_txt = ""
                txt_lines = [ln.strip() for ln in raw_txt.splitlines() if ln.strip()]
                lines_per_page.append(float(len(txt_lines)))
                chars_per_page.append(float(len(raw_txt)))
                total_lines += len(txt_lines)
                short_lines += sum(1 for ln in txt_lines if len(ln) <= 32)
                if txt_lines:
                    boundary_lines.append(re.sub(r"\d+", "#", txt_lines[0].casefold())[:64])
                    if len(txt_lines) > 1:
                        boundary_lines.append(re.sub(r"\d+", "#", txt_lines[-1].casefold())[:64])

            try:
                placements = page.image_placements()
                img_area = sum(float(p.bbox.width) * float(p.bbox.height) for p in placements)
                image_ratios.append(min(1.0, max(0.0, img_area / max(1.0, page_area))))
            except Exception:
                image_ratios.append(0.0)

            try:
                drawings_sum += float(page.drawing_count())
            except Exception:
                pass

        toc_entries = []
        try:
            toc_entries = doc.toc()
        except Exception:
            toc_entries = []

        has_toc = 1.0 if toc_entries else 0.0
        toc_max_depth = float(
            max((int(getattr(e, "level", 1) or 1) for e in toc_entries), default=0)
        )
        toc_chapters = float(
            sum(1 for e in toc_entries if int(getattr(e, "level", 1) or 1) == 1)
        )

        sorted_chars = sorted(chars_per_page)
        sorted_fonts = sorted(font_sizes)
        p50_font = _percentile(sorted_fonts, 0.50) if sorted_fonts else 10.5
        p95_font = _percentile(sorted_fonts, 0.95) if sorted_fonts else p50_font
        if len(page_areas) >= 2:
            mean_area = sum(page_areas) / len(page_areas)
            rel_vars = [((a - mean_area) / max(1.0, mean_area)) ** 2 for a in page_areas]
            size_var = sum(rel_vars) / len(rel_vars)
        else:
            size_var = 0.0

        repeat_ratio = 0.0
        if len(sample_indices) >= 2 and boundary_lines:
            counts = Counter(boundary_lines)
            repeated = sum(c for c in counts.values() if c >= 2)
            repeat_ratio = min(1.0, repeated / max(1, len(boundary_lines)))

        return {
            "page_count": float(total_pages),
            "median_aspect_ratio": statistics.median(aspect_ratios) if aspect_ratios else 0.707,
            "landscape_page_ratio": (
                sum(1 for r in aspect_ratios if r > 1.05) / len(aspect_ratios)
                if aspect_ratios
                else 0.0
            ),
            "page_size_variance": size_var,
            "median_chars_per_page": statistics.median(sorted_chars) if sorted_chars else 0.0,
            "chars_per_page_iqr": (
                _percentile(sorted_chars, 0.75) - _percentile(sorted_chars, 0.25)
                if len(sorted_chars) >= 2
                else 0.0
            ),
            "median_image_area_ratio": statistics.median(image_ratios) if image_ratios else 0.0,
            "has_embedded_toc": has_toc,
            "toc_max_depth": toc_max_depth,
            "toc_chapter_count": toc_chapters,
            "estimated_column_count_p1_p3": (
                max(col_estimates) if col_estimates else 1.0
            ),
            "font_size_p95_to_p50_ratio": (
                min(10.0, max(0.5, p95_font / max(1.0, p50_font))) if sorted_fonts else 1.2
            ),
            "median_font_size_pt": min(72.0, max(4.0, p50_font)),
            "lines_per_page_median": (
                statistics.median(lines_per_page) if lines_per_page else 0.0
            ),
            "short_line_ratio": (short_lines / total_lines) if total_lines > 0 else 0.0,
            "running_header_footer_repeat_ratio": repeat_ratio,
            "table_or_rule_density": drawings_sum / max(1, len(sample_indices)),
        }
    finally:
        if owns_doc:
            doc.close()


__all__ = [
    "compute_pdf_geometry_summary",
]
