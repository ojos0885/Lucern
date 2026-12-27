"""Dual-track (Tier-0 VisualAssetStore + Track A Zero-VLM + Track A.5 Scan + Track B VLM) figure locator."""

from __future__ import annotations

from collections import Counter, OrderedDict
from dataclasses import dataclass, replace
import hashlib
import io
import json
import logging
import math
from pathlib import Path
import re
import threading
import time
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Literal, Mapping, Sequence

from deeptutor.services.file_io import atomic_write_text

if TYPE_CHECKING:
    from deeptutor.reading.store import ReadingStore

logger = logging.getLogger(__name__)

_ASSET_ID_RE = re.compile(r"^[0-9a-f]{64}$")

_CAPTION_LINE_RE = re.compile(
    r"^\s*(?P<kind>图|圖|附图|示意图|Fig(?:ure)?\.?|Diagram|Scheme|Plot|Graph)"
    r"\s*(?P<num>[A-Za-z]?[0-9零〇一二三四五六七八九十百千两兩]+"
    r"(?:[.．·\-][0-9零〇一二三四五六七八九十百千两兩]+)*[a-zA-Z]?)"
    r"(?:\s*[\(（][a-zA-Z0-9一二三四]+[\)）])?"
    r"\s*(?:[:：.．—–\-]|\s|$|(?=[\u4e00-\u9fff]))\s*(?P<desc>.*)$",
    re.IGNORECASE,
)

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]{1,2}")
_LATEX_SYMBOL_RE = re.compile(r"\\[A-Za-z]+|[A-Za-z](?:_[A-Za-z0-9]+)?")


@dataclass(frozen=True, slots=True)
class FigureCandidate:
    locator: int
    bbox_norm: tuple[float, float, float, float]
    track: Literal["visual_asset", "zero_vlm", "vlm", "user_manual"]
    confidence: float
    caption: str = ""
    figure_label: str = ""
    asset_id: str | None = None
    internal_labels: tuple[str, ...] = ()
    is_scan_candidate: bool = False
    integrity: float = 1.0
    issues: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Geometry & Normalization Helpers
# ---------------------------------------------------------------------------


def _normalize_tier0_bbox(
    raw_bbox: Any,
    page_width: float,
    page_height: float,
) -> tuple[float, float, float, float] | None:
    """3-state coordinate normalization ([0..1] / 0..1000 / page.rect)."""
    if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) != 4:
        return None
    try:
        vals = [float(v) for v in raw_bbox]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in vals):
        return None

    max_v = max(abs(v) for v in vals)
    if max_v <= 1.01:
        x0, y0, x1, y1 = vals
    elif max_v <= 1001.0:
        x0, y0, x1, y1 = (v / 1000.0 for v in vals)
    else:
        pw = max(1.0, float(page_width or 1.0))
        ph = max(1.0, float(page_height or 1.0))
        x0, y0, x1, y1 = vals[0] / pw, vals[1] / ph, vals[2] / pw, vals[3] / ph

    x0 = max(0.0, min(1.0, x0))
    y0 = max(0.0, min(1.0, y0))
    x1 = max(0.0, min(1.0, x1))
    y1 = max(0.0, min(1.0, y1))
    if x1 <= x0 or y1 <= y0:
        return None
    return (round(x0, 6), round(y0, 6), round(x1, 6), round(y1, 6))


def _bbox_iou(a: Sequence[float], b: Sequence[float]) -> float:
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


def _boxes_intersect(a: Sequence[float], b: Sequence[float]) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _overlap_ratio(inner: Sequence[float], outer: Sequence[float]) -> float:
    ix0 = max(inner[0], outer[0])
    iy0 = max(inner[1], outer[1])
    ix1 = min(inner[2], outer[2])
    iy1 = min(inner[3], outer[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_inner = max(1e-12, (inner[2] - inner[0]) * (inner[3] - inner[1]))
    return inter / area_inner


def _in_table_zone(pnb: Sequence[float], tz: Sequence[float], tol: float = 0.004) -> bool:
    """Check whether *pnb* (including 0-height/0-width hairlines) lies on/inside *tz*."""
    px0, py0, px1, py1 = pnb
    tx0, ty0, tx1, ty1 = tz[0] - tol, tz[1] - tol, tz[2] + tol, tz[3] + tol
    if py1 <= py0:
        if not (ty0 <= py0 <= ty1):
            return False
        ix = min(px1, tx1) - max(px0, tx0)
        return ix > 0.0 and (ix / max(1e-9, px1 - px0)) > 0.60
    if px1 <= px0:
        if not (tx0 <= px0 <= tx1):
            return False
        iy = min(py1, ty1) - max(py0, ty0)
        return iy > 0.0 and (iy / max(1e-9, py1 - py0)) > 0.60
    return _overlap_ratio(pnb, (tx0, ty0, tx1, ty1)) > 0.60


def _detect_table_zones(
    norm_paths: Sequence[Mapping[str, Any]],
    merged_lines: Sequence[Mapping[str, Any]],
) -> list[list[float]]:
    """Detect bordered grid/cell tables and 3-line booktabs tables in pure Python (<0.5ms)."""
    if len(norm_paths) < 3:
        return []

    h_segs: list[list[float]] = []
    grid_items: list[tuple[str, list[float]]] = []
    classified_paths: list[tuple[Mapping[str, Any], bool, bool]] = []
    for np_item in norm_paths:
        pnb = np_item["bbox"]
        pw_norm = float(np_item["pw"])
        ph_norm = float(np_item["ph"])
        w_pt = float(np_item["w_pt"])
        h_pt = float(np_item["h_pt"])

        is_h = (h_pt <= 3.5 or ph_norm <= 0.006) and pw_norm >= 0.06
        is_v = (w_pt <= 3.5 or pw_norm <= 0.006) and ph_norm >= 0.025
        if is_h and is_v:
            if pw_norm >= ph_norm:
                is_v = False
            else:
                is_h = False

        classified_paths.append((np_item, is_h, is_v))
        if is_h:
            h_segs.append(pnb)
            grid_items.append(("h", pnb))
        elif is_v:
            grid_items.append(("v", pnb))
        elif np_item.get("stroked") and pw_norm >= 0.03 and ph_norm >= 0.012:
            grid_items.append(("r", pnb))

    zones: list[list[float]] = []

    # 1. Bordered grid / cell-rect table clustering (tol = 0.008)
    n_grid = len(grid_items)
    if n_grid >= 4:
        tol = 0.008
        uf = _UnionFind(n_grid)
        for i in range(n_grid):
            bi = grid_items[i][1]
            ax0, ay0, ax1, ay1 = bi[0] - tol, bi[1] - tol, bi[2] + tol, bi[3] + tol
            for j in range(i + 1, n_grid):
                bj = grid_items[j][1]
                if ax1 >= bj[0] and bj[2] >= ax0 and ay1 >= bj[1] and bj[3] >= ay0:
                    uf.union(i, j)

        comp_map: dict[int, list[tuple[str, list[float]]]] = {}
        for idx, it in enumerate(grid_items):
            comp_map.setdefault(uf.find(idx), []).append(it)

        for comp in comp_map.values():
            tx0 = min(b[0] for _, b in comp)
            ty0 = min(b[1] for _, b in comp)
            tx1 = max(b[2] for _, b in comp)
            ty1 = max(b[3] for _, b in comp)
            tw = max(1e-6, tx1 - tx0)
            th = max(1e-6, ty1 - ty0)

            h_boxes = [b for k, b in comp if k == "h"]
            v_boxes = [b for k, b in comp if k == "v"]
            rects = [b for k, b in comp if k == "r"]

            # Rule 1: Full-span rule consistency (or >= 4 aligned cell rects)
            full_h = sum(1 for b in h_boxes if (b[2] - b[0]) >= 0.65 * tw)
            full_v = sum(1 for b in v_boxes if (b[3] - b[1]) >= 0.55 * th)
            is_grid = full_h >= 3 and full_v >= 2
            if not is_grid and len(rects) >= 4:
                ys = sorted(r[1] for r in rects)
                xs = sorted(r[0] for r in rects)
                y_bands = 1 + sum(1 for k in range(1, len(ys)) if ys[k] - ys[k - 1] > tol)
                x_bands = 1 + sum(1 for k in range(1, len(xs)) if xs[k] - xs[k - 1] > tol)
                is_grid = y_bands >= 2 and x_bands >= 2
            if not is_grid:
                continue

            # Rule 3: Plot/diagram diagonal exclusion when rects < 4
            if len(rects) < 4:
                has_diag_inside = False
                for np_item, item_is_h, item_is_v in classified_paths:
                    if item_is_h or item_is_v or not np_item.get("stroked"):
                        continue
                    pb = np_item["bbox"]
                    if (
                        pb[0] >= tx0 - 0.008
                        and pb[2] <= tx1 + 0.008
                        and pb[1] >= ty0 - 0.008
                        and pb[3] <= ty1 + 0.008
                    ):
                        is_outer_box = (
                            abs(pb[0] - tx0) <= 0.01
                            and abs(pb[1] - ty0) <= 0.01
                            and abs(pb[2] - tx1) <= 0.01
                            and abs(pb[3] - ty1) <= 0.01
                        )
                        if (
                            not is_outer_box
                            and float(np_item["pw"]) >= 0.025
                            and float(np_item["ph"]) >= 0.025
                        ):
                            has_diag_inside = True
                            break
                if has_diag_inside:
                    continue

            # Rule 2: Interior multi-cell text verification (when merged_lines is provided)
            if merged_lines:
                inside_lines = [
                    ln
                    for ln in merged_lines
                    if (tx0 - 0.01) <= 0.5 * (ln["bbox"][0] + ln["bbox"][2]) <= (tx1 + 0.01)
                    and (ty0 - 0.01) <= 0.5 * (ln["bbox"][1] + ln["bbox"][3]) <= (ty1 + 0.01)
                ]
                if len(inside_lines) < 2:
                    continue
                total_chars = sum(len("".join(str(ln["text"]).split())) for ln in inside_lines)
                if total_chars < 4:
                    continue
                y_mids = sorted(0.5 * (ln["bbox"][1] + ln["bbox"][3]) for ln in inside_lines)
                x_mids = sorted(0.5 * (ln["bbox"][0] + ln["bbox"][2]) for ln in inside_lines)
                row_bands = 1 + sum(
                    1 for k in range(1, len(y_mids)) if y_mids[k] - y_mids[k - 1] > 0.012
                )
                col_bands = 1 + sum(
                    1 for k in range(1, len(x_mids)) if x_mids[k] - x_mids[k - 1] > 0.03
                )
                if row_bands < 2 and col_bands < 2:
                    continue

            zones.append([tx0, ty0, tx1, ty1])

    # 2. 3-line booktabs tables: >= 3 aligned horizontal rules with text lines inside
    cand_h = [
        b
        for b in h_segs
        if b[3] >= 0.06
        and b[1] <= 0.94
        and not any(_in_table_zone(b, gz, tol=0.008) for gz in zones)
    ]
    if len(cand_h) >= 3:
        # Group by matching [x0, x1] within tol <= 0.025
        x_tol = 0.025
        used = [False] * len(cand_h)
        for i in range(len(cand_h)):
            if used[i]:
                continue
            bx0, _, bx1, _ = cand_h[i]
            group = [cand_h[i]]
            used[i] = True
            for j in range(i + 1, len(cand_h)):
                if used[j]:
                    continue
                cx0, _, cx1, _ = cand_h[j]
                if abs(cx0 - bx0) <= x_tol and abs(cx1 - bx1) <= x_tol:
                    group.append(cand_h[j])
                    used[j] = True
            if len(group) < 3:
                continue

            # Sort by y_mid and deduplicate double rules within 0.006
            group.sort(key=lambda r: 0.5 * (r[1] + r[3]))
            dedup: list[list[float]] = []
            for r in group:
                ym = 0.5 * (r[1] + r[3])
                if not dedup or abs(ym - 0.5 * (dedup[-1][1] + dedup[-1][3])) > 0.006:
                    dedup.append(r)
            if len(dedup) < 3:
                continue

            # Split separate tables separated by large vertical gap (> 0.45)
            sub_clusters: list[list[list[float]]] = [[dedup[0]]]
            for r in dedup[1:]:
                if (0.5 * (r[1] + r[3])) - (
                    0.5 * (sub_clusters[-1][-1][1] + sub_clusters[-1][-1][3])
                ) > 0.45:
                    sub_clusters.append([r])
                else:
                    sub_clusters[-1].append(r)

            for sub in sub_clusters:
                if len(sub) < 3:
                    continue
                tx0 = min(r[0] for r in sub)
                ty0 = min(r[1] for r in sub)
                tx1 = max(r[2] for r in sub)
                ty1 = max(r[3] for r in sub)
                span_y = ty1 - ty0
                if not (0.04 <= span_y <= 0.65):
                    continue
                inside_cnt = 0
                for ln in merged_lines:
                    lx0, ly0, lx1, ly1 = ln["bbox"]
                    lcx = 0.5 * (lx0 + lx1)
                    lcy = 0.5 * (ly0 + ly1)
                    if (tx0 - 0.015) <= lcx <= (tx1 + 0.015) and ty0 <= lcy <= ty1:
                        inside_cnt += 1
                        if inside_cnt >= 2:
                            break
                if inside_cnt >= 2:
                    zones.append([tx0, ty0, tx1, ty1])

    return zones


def _norm_path_box(
    raw_box: Any,
    origin_x: float,
    origin_y: float,
    width: float,
    height: float,
    clamp_fn: Callable[..., list[float] | None],
) -> list[float] | None:
    """Normalize a PDFium path bbox via _clamp_norm_box, tolerating 1D hairline segments."""
    nb = clamp_fn(raw_box, origin_x, origin_y, width, height, allow_zero_height=True)
    if nb is not None:
        return nb
    if hasattr(raw_box, "bounds"):
        rx0, ry0, rx1, ry1 = (float(v) for v in raw_box.bounds)
    elif isinstance(raw_box, (list, tuple)) and len(raw_box) == 4:
        rx0, ry0, rx1, ry1 = (float(v) for v in raw_box)
    else:
        return None
    if not all(math.isfinite(v) for v in (rx0, ry0, rx1, ry1)) or width <= 0 or height <= 0:
        return None
    if rx1 == rx0 and ry1 > ry0:
        eps = 1e-4 * width
        return clamp_fn(
            (rx0 - eps, ry0, rx1 + eps, ry1),
            origin_x,
            origin_y,
            width,
            height,
            allow_zero_height=True,
        )
    return None


def _tokens(text: str) -> set[str]:
    return {t.casefold() for t in _TOKEN_RE.findall(str(text or "")) if t.strip()}


def _node_search_text(node: Mapping[str, Any]) -> str:
    parts: list[str] = [str(node.get("title") or ""), str(node.get("subtitle") or "")]
    cb = node.get("conditionBadge")
    if isinstance(cb, Mapping):
        parts.extend(str(x) for x in (cb.get("lines") or []))
        parts.append(str(cb.get("latex") or ""))
    slots = node.get("slots")
    if isinstance(slots, Mapping):
        for k in ("features", "laws", "corollaries", "specialCases", "applications"):
            for item in slots.get(k) or ():
                parts.append(str(item or ""))
    rl = node.get("redline")
    if isinstance(rl, Mapping):
        parts.append(str(rl.get("text") or ""))
    for f in node.get("formulas") or ():
        if isinstance(f, Mapping):
            parts.append(str(f.get("latex") or ""))
            parts.append(str(f.get("label") or ""))
    for a in node.get("sourceAnchors") or ():
        if isinstance(a, Mapping):
            parts.append(str(a.get("quote") or ""))
    return " ".join(p for p in parts if p).strip()


def _node_locators(node: Mapping[str, Any]) -> set[int]:
    locs: set[int] = set()
    for a in node.get("sourceAnchors") or ():
        if not isinstance(a, Mapping):
            continue
        loc = a.get("locator")
        if isinstance(loc, int) and not isinstance(loc, bool) and loc >= 1:
            locs.add(loc)
    return locs


def _node_anchor_y(node: Mapping[str, Any], page_1based: int) -> float | None:
    for a in node.get("sourceAnchors") or ():
        if not isinstance(a, Mapping):
            continue
        if a.get("locator") != page_1based:
            continue
        bb = a.get("bboxNorm")
        if isinstance(bb, (list, tuple)) and len(bb) == 4:
            try:
                return 0.5 * (float(bb[1]) + float(bb[3]))
            except (TypeError, ValueError):
                pass
    return None


def _trim_crop_whitespace(
    png_bytes: bytes, *, margin_px: int = 4
) -> tuple[float, float, float, float] | None:
    """Compute tight relative [rx0, ry0, rx1, ry1] inside *png_bytes* with *margin_px* optical margin."""
    try:
        from PIL import Image, ImageChops

        with Image.open(io.BytesIO(png_bytes)) as img:
            gray = img.convert("L")
            w, h = gray.size
            if w <= 8 or h <= 8:
                return None
            # Invert so white (255) becomes 0 and ink becomes > 0
            bg = Image.new("L", (w, h), 248)
            diff = ImageChops.subtract(bg, gray)
            bbox = diff.getbbox()
            if not bbox:
                return None
            x0, y0, x1, y1 = bbox
            x0 = max(0, x0 - margin_px)
            y0 = max(0, y0 - margin_px)
            x1 = min(w, x1 + margin_px)
            y1 = min(h, y1 + margin_px)
            if x1 <= x0 or y1 <= y0:
                return None
            return (x0 / w, y0 / h, x1 / w, y1 / h)
    except Exception:
        return None


def trim_figure_crop_png(png_bytes: bytes, *, margin_px: int = 4) -> bytes:
    """Tighten outer near-white margin around non-white pixels with *margin_px* optical padding."""
    rel = _trim_crop_whitespace(png_bytes, margin_px=margin_px)
    if rel is None:
        return png_bytes
    try:
        from PIL import Image

        with Image.open(io.BytesIO(png_bytes)) as img:
            w, h = img.size
            x0 = max(0, int(round(rel[0] * w)))
            y0 = max(0, int(round(rel[1] * h)))
            x1 = min(w, int(round(rel[2] * w)))
            y1 = min(h, int(round(rel[3] * h)))
            if x1 - x0 < 8 or y1 - y0 < 8:
                return png_bytes
            cropped = img.crop((x0, y0, x1, y1))
            buf = io.BytesIO()
            cropped.save(buf, format="PNG")
            out = buf.getvalue()
            return out or png_bytes
    except Exception:
        return png_bytes


def _crop_gray_stddev(png_bytes: bytes) -> float:
    try:
        from PIL import Image, ImageStat

        with Image.open(io.BytesIO(png_bytes)) as img:
            gray = img.convert("L")
            stat = ImageStat.Stat(gray)
            return float(stat.stddev[0]) if stat.stddev else 0.0
    except Exception:
        return 0.0


# ---------------------------------------------------------------------------
# Tier-0: VisualAssetStore Pass-Through
# ---------------------------------------------------------------------------


def asset_matches_material(record: Mapping[str, Any], material_hash: str) -> bool:
    """A current KB record can still belong to a different book in the same KB."""
    digest = str(material_hash or "").strip().lower()
    source = str(record.get("source_document_id") or "").strip().lower()
    return bool(
        re.fullmatch(r"[0-9a-f]{16,64}", digest)
        and re.fullmatch(r"[0-9a-f]{64}", source)
        and source.startswith(digest)
    )


def _extract_tier0_candidates(
    store: ReadingStore,
    material_id: str,
    page_1based: int,
    *,
    page_width: float = 595.0,
    page_height: float = 842.0,
    manifest: Any = None,
) -> list[FigureCandidate]:
    try:
        from deeptutor.reading.kb_link import knowledge_bases_for_digest
        from deeptutor.services.path_service import get_path_service
        from deeptutor.services.rag.source_visuals import source_state
        from deeptutor.services.rag.visual_assets import VisualAssetStore
    except Exception:
        return []

    if manifest is None:
        try:
            manifest = store.manifest(material_id)
        except Exception:
            manifest = None

    filename = str(getattr(manifest, "filename", "") or "")
    mat_hash = str(getattr(manifest, "source_hash", "") or "").strip().lower()
    if filename or mat_hash:
        matches = knowledge_bases_for_digest(filename, mat_hash)
        kb_name = matches[0] if len(matches) == 1 else None
    else:
        from deeptutor.reading.kb_link import knowledge_base_for_material

        kb_name = knowledge_base_for_material(material_id)
    if not kb_name:
        return []
    kb_dir = get_path_service().get_knowledge_bases_root() / kb_name
    if not kb_dir.is_dir():
        return []

    asset_store = VisualAssetStore(kb_dir)
    records = asset_store.records()
    if not records:
        return []

    out: list[FigureCandidate] = []
    for asset_id, record in records.items():
        if not isinstance(record, Mapping):
            continue
        aid = str(record.get("asset_id") or asset_id or "").strip().lower()
        if not _ASSET_ID_RE.fullmatch(aid):
            continue
        pnum = record.get("page_number")
        if pnum is None:
            pidx = record.get("page_index")
            pnum = int(pidx) + 1 if isinstance(pidx, int) else None
        if pnum != page_1based:
            continue

        state = source_state(kb_dir, dict(record))
        if state != "current" or not asset_matches_material(record, mat_hash):
            continue

        norm_box = _normalize_tier0_bbox(record.get("bbox"), page_width, page_height)
        if norm_box is None:
            # VisualAssetStore schema allows assetId without bboxNorm, keep full-unit sentinel internally
            norm_box = (0.0, 0.0, 1.0, 1.0)
        labels = tuple(
            str(x).strip() for x in (record.get("figure_labels") or ()) if str(x).strip()
        )
        caption = str(record.get("caption") or "").strip()
        fig_label = f"Fig {labels[0]}" if labels else ""
        out.append(
            FigureCandidate(
                locator=page_1based,
                bbox_norm=norm_box,
                track="visual_asset",
                confidence=0.92,
                caption=caption,
                figure_label=fig_label,
                asset_id=aid,
                internal_labels=labels,
                is_scan_candidate=False,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Track A: Zero-VLM Local Extraction (< 25 ms/page)
# ---------------------------------------------------------------------------


def _solve_max_weight_bipartite(
    scores: list[list[float]], min_score: float = 0.48
) -> list[tuple[int, int, float]]:
    """Global max-weight 1-to-1 assignment for M captions x N visual boxes."""
    m = len(scores)
    n = len(scores[0]) if m else 0
    if m == 0 or n == 0:
        return []

    if m <= 10 and n <= 12:
        best_val = 0.0
        best_pairs: list[tuple[int, int, float]] = []
        used_cols: list[bool] = [False] * n
        cur_pairs: list[tuple[int, int, float]] = []

        # Suffix upper bound for branch-and-bound pruning
        row_max = [max([0.0] + [s for s in row if s >= min_score]) for row in scores]
        suffix_ub = [0.0] * (m + 1)
        for r in range(m - 1, -1, -1):
            suffix_ub[r] = suffix_ub[r + 1] + row_max[r]

        def _dfs(r: int, acc: float) -> None:
            nonlocal best_val, best_pairs
            if acc + suffix_ub[r] <= best_val + 1e-9:
                return
            if r == m:
                if acc > best_val:
                    best_val = acc
                    best_pairs = list(cur_pairs)
                return
            # Try matching row r with each eligible col
            cands = [
                (scores[r][c], c)
                for c in range(n)
                if not used_cols[c] and scores[r][c] >= min_score
            ]
            cands.sort(reverse=True)
            for sc, c in cands:
                used_cols[c] = True
                cur_pairs.append((r, c, sc))
                _dfs(r + 1, acc + sc)
                cur_pairs.pop()
                used_cols[c] = False
            # Also try leaving row r unmatched
            _dfs(r + 1, acc)

        _dfs(0, 0.0)
        return best_pairs

    # Greedy fallback for unusually crowded pages
    edges: list[tuple[float, int, int]] = []
    for r in range(m):
        for c in range(n):
            if scores[r][c] >= min_score:
                edges.append((scores[r][c], r, c))
    edges.sort(reverse=True)
    used_r: set[int] = set()
    used_c: set[int] = set()
    out: list[tuple[int, int, float]] = []
    for sc, r, c in edges:
        if r not in used_r and c not in used_c:
            used_r.add(r)
            used_c.add(c)
            out.append((r, c, sc))
    return out


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _caption_match(text: str) -> re.Match[str] | None:
    text = re.sub(
        r"^第\s*([0-9零〇一二三四五六七八九十百千两兩]+)\s*([图圖])", r"\2 \1 ", text.strip()
    )
    return _CAPTION_LINE_RE.match(text)


def _ocr_lines(text: str) -> list[str]:
    """Fold runs of isolated vertical glyphs without joining adjacent paragraphs."""
    result: list[str] = []
    glyphs: list[str] = []
    for line in [*text.splitlines(), ""]:
        part = line.strip()
        if len(part) == 1:
            glyphs.append(part)
            continue
        if glyphs:
            result.append("".join(glyphs))
            glyphs.clear()
        if part:
            result.append(part)
    return result


def _gutter(columns: Sequence[int]) -> float | None:
    """Find an interior whitespace run with substantial ink on both sides."""
    width = len(columns)
    best = 0
    split = None
    last = -1
    total = sum(bool(v) for v in columns)
    seen = 0
    for i, occupied in enumerate(columns):
        if not occupied:
            continue
        gap = i - last - 1
        mid = (i + last + 1) / (2 * width)
        if (
            0.30 < mid < 0.70
            and gap >= width * 0.028
            and gap > best
            and min(seen, total - seen) >= width * 0.09
        ):
            best, split = gap, mid
        seen += 1
        last = i
    return split


def _geometry_gutter(boxes: Sequence[Sequence[float]]) -> float | None:
    columns = bytearray(500)
    for x0, y0, x1, y1 in boxes:
        # Ignore spanning headers and backgrounds when finding the two text columns.
        if y1 < 0.05 or y0 > 0.95 or x1 - x0 > 0.65:
            continue
        a, b = max(0, int(x0 * 500)), min(500, math.ceil(x1 * 500))
        columns[a:b] = b"\1" * (b - a)
    return _gutter(columns)


def _column(box: Sequence[float], gutter: float | None) -> int:
    if gutter is None:
        return 0
    return -1 if box[2] <= gutter else 1 if box[0] >= gutter else 0


def _assess_frame(
    candidate: FigureCandidate,
    gutter: float | None,
    lines: Sequence[Mapping[str, Any]],
    mask: Any,
) -> FigureCandidate:
    """Bound confidence separately from caption relevance, even for exact references."""
    x0, y0, x1, y1 = box = candidate.bbox_norm
    issues = []
    if gutter is not None and x0 < gutter < x1:
        issues.append("cross_column")
    if min(x0, y0, 1 - x1, 1 - y1) < 0.004:
        issues.append("page_edge")
    body_area = 0.0
    body_lines = 0
    prose_at_top = False
    body_boxes = []
    for line in lines:
        rect = line["bbox"]
        overlap = _overlap_ratio(rect, box)
        if not overlap:
            continue
        if len(line["text"].strip()) > 14:
            body_area += overlap * (rect[2] - rect[0]) * (rect[3] - rect[1])
            body_boxes.append(rect)
            body_lines += 1
            if rect[1] < y0 + (y1 - y0) * 0.2 and rect[2] - rect[0] > 0.55 * (x1 - x0):
                prose_at_top = True
        elif overlap < 0.98:
            issues.append("cut_label")
    if prose_at_top or body_lines >= 3 or body_area > 0.09 * (x1 - x0) * (y1 - y0):
        issues.append("body_text")
    if mask is None:
        issues.append("unverified_ink")
    else:
        w, h = mask.size
        left, top = int(w * x0), int(h * y0)
        crop = mask.crop((left, top, math.ceil(w * x1), math.ceil(h * y1)))
        for a, b, c, d in body_boxes:
            crop.paste(
                0,
                (
                    int(w * a) - left,
                    int(h * b) - top,
                    math.ceil(w * c) - left,
                    math.ceil(h * d) - top,
                ),
            )
        density = crop.tobytes().count(255) / max(1, crop.width * crop.height)
        if density < 0.006 or density > 0.975:
            issues.append("insufficient_graphics")
    reasons = tuple(dict.fromkeys(issues))
    integrity = max(0.48, 1.0 - 0.32 * len(reasons))
    return replace(
        candidate,
        confidence=min(candidate.confidence, integrity),
        integrity=integrity,
        issues=reasons,
    )


def _geometry_mask(page: Any) -> Any:
    try:
        from PIL import Image

        data = page.render_jpeg(
            dpi=45.0, quality=80, max_pixels=480_000, respect_backpressure=False
        )
        with Image.open(io.BytesIO(data)) as raw:
            return raw.convert("L").point(_INK_LUT)
    except Exception:
        return None


def _extract_track_a_and_a5(
    raw_pdf_path: Path,
    page_1based: int,
    *,
    unit_text: str = "",
) -> dict[str, Any]:
    """Run Track A (A1 bitmaps + A2 vector clusters + caption matching) and Track A.5 scan fallback."""
    from deeptutor.services.pdf_backend import open_pdf
    from deeptutor.services.pdf_backend import pdfium_engine as pe

    clamp_fn = pe._clamp_norm_box
    merge_lines_fn = pe._merge_visual_baseline_lines
    two_col_fn = pe._has_two_column_line_gutter
    is_eq_fn = pe._is_interline_equation
    is_furniture_fn = pe._is_page_furniture

    with open_pdf(raw_pdf_path) as doc:
        if page_1based < 1 or page_1based > doc.page_count:
            return {
                "candidates": [],
                "fallback_reason": "invalid_page",
                "captions": [],
                "is_fullpage_scan": False,
                "scan_only": False,
                "page_size": (595.0, 842.0),
            }

        page = doc[page_1based - 1]
        page_rect = page.rect
        ox = float(page_rect.x0)
        oy = float(page_rect.y0)
        w_p = max(1.0, float(page_rect.width))
        h_p = max(1.0, float(page_rect.height))

        # Collect primitives & images in one pass
        im_placements = page.image_placements() or ()
        prims = page.inspect_visual_primitives(visible_only=True) or {}
        raw_text_lines = page.text_lines() or []

        # --- Channel A1: Embedded Bitmaps ---
        raw_bitmaps: list[dict[str, Any]] = []
        for im in im_placements:
            nb = clamp_fn(getattr(im, "bbox", None), ox, oy, w_p, h_p)
            if nb is not None:
                raw_bitmaps.append(
                    {
                        "bbox": nb,
                        "w_px": int(getattr(im, "width", 0) or 0),
                        "h_px": int(getattr(im, "height", 0) or 0),
                    }
                )
        for pim in prims.get("images", ()) or ():
            nb = clamp_fn(pim.get("bbox") or pim.get("bounds"), ox, oy, w_p, h_p)
            if nb is None:
                continue
            w_px = int(pim.get("width_px") or 0)
            h_px = int(pim.get("height_px") or 0)
            dup = False
            for prev in raw_bitmaps:
                if _bbox_iou(nb, prev["bbox"]) >= 0.85:
                    if w_px * h_px > prev["w_px"] * prev["h_px"]:
                        prev["w_px"] = w_px
                        prev["h_px"] = h_px
                    dup = True
                    break
            if not dup:
                raw_bitmaps.append({"bbox": nb, "w_px": w_px, "h_px": h_px})

        # 5-Rule Decorative Filter (Rules 1, 2, 4 first; Rule 3 sampling if needed)
        is_fullpage_scan = False
        pre_filtered_bitmaps: list[dict[str, Any]] = []
        for bm in raw_bitmaps:
            bx0, by0, bx1, by1 = bm["bbox"]
            bw = bx1 - bx0
            bh = by1 - by0
            area = bw * bh
            w_px = bm["w_px"]
            h_px = bm["h_px"]
            if area > 0.78:
                is_fullpage_scan = True
                continue
            if w_px < 48 or h_px < 48 or area < 0.008:
                continue
            aspect = bw / max(1e-6, bh)
            if aspect > 12.0 or aspect < (1.0 / 12.0):
                continue
            pre_filtered_bitmaps.append(bm)

        # Rule 3: Repeated header/footer watermark across 5 sampled pages
        kept_bitmaps: list[dict[str, Any]] = []
        if pre_filtered_bitmaps and doc.page_count >= 2:
            n_pages = doc.page_count
            sample_indices = sorted(
                {0, n_pages // 4, n_pages // 2, (3 * n_pages) // 4, n_pages - 1}
            )
            sig_counts: Counter[tuple[float, float, float, float, int, int]] = Counter()
            other_hashes: set[str] | None = None
            cur_hashes: set[str] | None = None

            for s_idx in sample_indices:
                if s_idx == page_1based - 1:
                    sp_im = im_placements
                    sox, soy, sw, sh = ox, oy, w_p, h_p
                else:
                    sp = doc[s_idx]
                    sp_rect = sp.rect
                    sox, soy = float(sp_rect.x0), float(sp_rect.y0)
                    sw, sh = max(1.0, float(sp_rect.width)), max(1.0, float(sp_rect.height))
                    sp_im = sp.image_placements() or ()
                seen_on_page: set[tuple[float, float, float, float, int, int]] = set()
                for sim in sp_im:
                    snb = clamp_fn(getattr(sim, "bbox", None), sox, soy, sw, sh)
                    if snb is None:
                        continue
                    sig = (
                        round(snb[0], 2),
                        round(snb[1], 2),
                        round(snb[2], 2),
                        round(snb[3], 2),
                        int(getattr(sim, "width", 0) or 0),
                        int(getattr(sim, "height", 0) or 0),
                    )
                    if sig not in seen_on_page:
                        seen_on_page.add(sig)
                        sig_counts[sig] += 1

            thresh_count = 0.40 * len(sample_indices)
            for bm in pre_filtered_bitmaps:
                bx0, by0, bx1, by1 = bm["bbox"]
                sig = (
                    round(bx0, 2),
                    round(by0, 2),
                    round(bx1, 2),
                    round(by1, 2),
                    bm["w_px"],
                    bm["h_px"],
                )
                if sig_counts.get(sig, 0) >= thresh_count and sig_counts.get(sig, 0) >= 2:
                    continue
                # Secondary confirmation via raw image hashes in header/footer band
                if not is_fullpage_scan and (by1 < 0.14 or by0 > 0.86):
                    if cur_hashes is None:
                        try:
                            cur_hashes = set(doc.image_raw_hashes(page_1based - 1))
                        except Exception:
                            cur_hashes = set()
                    if other_hashes is None:
                        other_hashes = set()
                        for s_idx in sample_indices:
                            if s_idx == page_1based - 1:
                                continue
                            try:
                                other_hashes.update(doc.image_raw_hashes(s_idx))
                            except Exception:
                                pass
                    if cur_hashes and (cur_hashes & other_hashes):
                        continue
                kept_bitmaps.append(bm)
        else:
            kept_bitmaps = pre_filtered_bitmaps

        # Rule 5: Blank/solid placeholder thumbnail check (fast dpi=64 JPEG probe)
        if kept_bitmaps:
            verified_bitmaps: list[dict[str, Any]] = []
            try:
                from deeptutor.services.pdf_backend import PdfRect
            except Exception:
                PdfRect = None  # type: ignore[assignment]
            for bm in kept_bitmaps:
                if PdfRect is not None:
                    try:
                        bx0, by0, bx1, by1 = bm["bbox"]
                        clip_rect = PdfRect(bx0, by0, bx1, by1)
                        if hasattr(page, "render_jpeg"):
                            try:
                                thumb_bytes = page.render_jpeg(
                                    dpi=64.0,
                                    quality=75,
                                    clip_norm=clip_rect,
                                    max_pixels=200_000,
                                    respect_backpressure=False,
                                )
                            except Exception:
                                thumb_bytes = page.render_png(
                                    dpi=72.0,
                                    clip_norm=clip_rect,
                                    max_pixels=200_000,
                                    respect_backpressure=False,
                                )
                        else:
                            thumb_bytes = page.render_png(
                                dpi=72.0,
                                clip_norm=clip_rect,
                                max_pixels=200_000,
                                respect_backpressure=False,
                            )
                        if _crop_gray_stddev(thumb_bytes) < 4.0:
                            continue
                    except Exception:
                        pass
                verified_bitmaps.append(bm)
            kept_bitmaps = verified_bitmaps

        # --- Normalize & Merge Text Lines ---
        font_sizes = [
            float(ln.max_font_size)
            for ln in raw_text_lines
            if getattr(ln, "max_font_size", 0.0) and float(ln.max_font_size) > 0.0
        ]
        font_sizes.sort()
        median_font = font_sizes[len(font_sizes) // 2] if font_sizes else 10.0

        norm_lines_raw: list[dict[str, Any]] = []
        for ln in raw_text_lines:
            txt = str(getattr(ln, "text", "") or "").strip()
            nb = clamp_fn(getattr(ln, "bbox", None), ox, oy, w_p, h_p)
            if not txt or nb is None:
                continue
            norm_lines_raw.append(
                {
                    "text": txt,
                    "bbox": nb,
                    "font_size": float(getattr(ln, "max_font_size", 0.0) or median_font),
                }
            )
        gutter = _geometry_gutter(
            [
                *(ln["bbox"] for ln in norm_lines_raw),
                *(bm["bbox"] for bm in kept_bitmaps),
                *(
                    b
                    for p in prims.get("paths", ()) or ()
                    if (b := _norm_path_box(p.get("bbox"), ox, oy, w_p, h_p, clamp_fn)) is not None
                ),
            ]
        )
        merged_lines = []
        for col in (-1, 0, 1):
            group_lines = [ln for ln in norm_lines_raw if _column(ln["bbox"], gutter) == col]
            if group_lines:
                merged_lines.extend(merge_lines_fn(group_lines))
        if gutter is None and merged_lines and two_col_fn(merged_lines):
            gutter = 0.5

        # --- Recognize Captions & Continuation Lines ---
        captions: list[dict[str, Any]] = []
        caption_line_indices: set[int] = set()
        idx = 0
        while idx < len(merged_lines):
            ln = merged_lines[idx]
            m = _caption_match(ln["text"])
            if not m:
                idx += 1
                continue
            caption_line_indices.add(idx)
            cap_text = ln["text"]
            cap_box = list(ln["bbox"])
            fig_label = f"{m.group('kind')} {m.group('num')}".strip()
            nxt = idx + 1
            while nxt < len(merged_lines):
                n_ln = merged_lines[nxt]
                if _caption_match(n_ln["text"]) or _column(n_ln["bbox"], gutter) != _column(
                    cap_box, gutter
                ):
                    break
                dy = n_ln["bbox"][1] - cap_box[3]
                dx0 = abs(n_ln["bbox"][0] - cap_box[0])
                if -0.002 <= dy < 0.012 and dx0 <= 0.04 and n_ln["font_size"] <= 1.02 * median_font:
                    caption_line_indices.add(nxt)
                    cap_text = f"{cap_text} {n_ln['text']}".strip()
                    cap_box = [
                        min(cap_box[0], n_ln["bbox"][0]),
                        min(cap_box[1], n_ln["bbox"][1]),
                        max(cap_box[2], n_ln["bbox"][2]),
                        max(cap_box[3], n_ln["bbox"][3]),
                    ]
                    nxt += 1
                else:
                    break
            captions.append(
                {
                    "text": cap_text,
                    "figure_label": fig_label,
                    "bbox": cap_box,
                }
            )
            idx = nxt

        # --- Channel A2: Vector Primitive Clusters ---
        raw_paths = prims.get("paths", ()) or ()
        total_line_chars = sum(len("".join(ln["text"].split())) for ln in norm_lines_raw)
        layout_scan_only = False
        if not is_fullpage_scan and total_line_chars < 12:
            try:
                tbs = page.text_blocks() or []
                block_chars = sum(
                    len("".join(str(getattr(tb, "text", "") or "").split())) for tb in tbs
                )
                layout_scan_only = block_chars < 12
            except Exception:
                layout_scan_only = True

        norm_paths: list[dict[str, Any]] = []
        fraction_bars: list[list[float]] = []
        if len(raw_paths) >= 3:
            for p in raw_paths:
                pnb = _norm_path_box(p.get("bbox"), ox, oy, w_p, h_p, clamp_fn)
                if pnb is None:
                    continue
                px0, py0, px1, py1 = pnb
                pw_norm = px1 - px0
                ph_norm = py1 - py0
                bounds = p.get("bounds")
                if isinstance(bounds, (list, tuple)) and len(bounds) == 4:
                    w_pt = float(bounds[2]) - float(bounds[0])
                    h_pt = float(bounds[3]) - float(bounds[1])
                else:
                    w_pt = pw_norm * w_p
                    h_pt = ph_norm * h_p

                if w_pt >= 8.0 and h_pt <= 3.0 and pw_norm <= 0.65:
                    fraction_bars.append(pnb)

                norm_paths.append(
                    {
                        "bbox": pnb,
                        "pw": pw_norm,
                        "ph": ph_norm,
                        "w_pt": w_pt,
                        "h_pt": h_pt,
                        "stroked": bool(p.get("stroked")),
                        "filled": bool(p.get("filled")),
                    }
                )

        table_zones = _detect_table_zones(norm_paths, merged_lines) if len(norm_paths) >= 3 else []
        eq_zones: list[list[float]] = []
        if fraction_bars and merged_lines:
            for ln in merged_lines:
                nb = ln["bbox"]
                txt = ln["text"]
                if not is_furniture_fn(txt, nb) and is_eq_fn(
                    txt, nb, fraction_bars, bar_pad_y=0.012
                ):
                    eq_zones.append(nb)

        non_caption_lines = [
            ln for i, ln in enumerate(merged_lines) if i not in caption_line_indices
        ]

        kept_paths: list[dict[str, Any]] = []
        if len(norm_paths) >= 3:
            for np_item in norm_paths:
                pnb = np_item["bbox"]
                px0, py0, px1, py1 = pnb
                pw_norm = np_item["pw"]
                ph_norm = np_item["ph"]
                w_pt = np_item["w_pt"]
                h_pt = np_item["h_pt"]

                # 1. Page borders & running rules
                if py1 < 0.06 or py0 > 0.94:
                    continue
                if pw_norm > 0.82 and ph_norm < 0.006:
                    continue

                # 2. Table borders (> 0.60 overlap with table zone, including hairlines)
                if table_zones and any(_in_table_zone(pnb, tz) for tz in table_zones):
                    continue

                # 3. Fraction & radical bars
                if w_pt >= 8.0 and h_pt <= 3.0 and eq_zones:
                    near_eq = False
                    for ez in eq_zones:
                        v_dist = max(0.0, ez[1] - py1, py0 - ez[3])
                        if v_dist < 0.014 and px1 >= ez[0] - 0.02 and px0 <= ez[2] + 0.02:
                            near_eq = True
                            break
                    if near_eq:
                        continue

                # 4. Prose underlines / strikethroughs
                if h_pt < 2.5 and non_caption_lines:
                    is_underline = False
                    for ln in non_caption_lines:
                        lx0, ly0, lx1, ly1 = ln["bbox"]
                        if px1 > lx0 and px0 < lx1:
                            if abs(py0 - ly1) < 0.005 or abs(py1 - ly1) < 0.005:
                                is_underline = True
                                break
                    if is_underline:
                        continue

                is_diag_or_curve = pw_norm > 0.004 and ph_norm > 0.004
                kept_paths.append({"bbox": pnb, "diag": is_diag_or_curve})

        # Union-Find Spatial Clustering (merging kept A1 bitmaps + kept A2 paths)
        clusters: list[dict[str, Any]] = []
        items: list[dict[str, Any]] = []
        for bm in kept_bitmaps:
            items.append({"kind": "bitmap", "bbox": bm["bbox"], "exp": bm["bbox"], "diag": False})
        for kp in kept_paths:
            x0, y0, x1, y1 = kp["bbox"]
            items.append(
                {
                    "kind": "path",
                    "bbox": kp["bbox"],
                    "exp": [
                        max(0.0, x0 - 0.022),
                        max(0.0, y0 - 0.020),
                        min(1.0, x1 + 0.022),
                        min(1.0, y1 + 0.020),
                    ],
                    "diag": kp["diag"],
                }
            )

        if items:
            uf = _UnionFind(len(items))
            for i in range(len(items)):
                ei = items[i]["exp"]
                for j in range(i + 1, len(items)):
                    if _boxes_intersect(ei, items[j]["exp"]) and _column(
                        items[i]["bbox"], gutter
                    ) == _column(items[j]["bbox"], gutter):
                        uf.union(i, j)

            comp_map: dict[int, list[dict[str, Any]]] = {}
            for idx_item, it in enumerate(items):
                comp_map.setdefault(uf.find(idx_item), []).append(it)

            for group in comp_map.values():
                bx0 = min(g["bbox"][0] for g in group)
                by0 = min(g["bbox"][1] for g in group)
                bx1 = max(g["bbox"][2] for g in group)
                by1 = max(g["bbox"][3] for g in group)
                bitmap_cnt = sum(1 for g in group if g["kind"] == "bitmap")
                path_cnt = sum(1 for g in group if g["kind"] == "path")
                diag_cnt = sum(1 for g in group if g["kind"] == "path" and g["diag"])

                # In-diagram short label absorption (len <= 14)
                internal_labels: list[str] = []
                core = (bx0, by0, bx1, by1)
                for ln in non_caption_lines:
                    txt = ln["text"].strip()
                    if len(txt) > 14 or not txt:
                        continue
                    lx0, ly0, lx1, ly1 = ln["bbox"]
                    if _column(ln["bbox"], gutter) != _column(core, gutter):
                        continue
                    dx = max(core[0] - lx1, lx0 - core[2], 0)
                    dy = max(core[1] - ly1, ly0 - core[3], 0)
                    if (dx <= 0.045 and dy == 0) or (dy <= 0.022 and dx == 0):
                        bx0 = min(bx0, lx0)
                        by0 = min(by0, ly0)
                        bx1 = max(bx1, lx1)
                        by1 = max(by1, ly1)
                        internal_labels.append(txt)

                bw = bx1 - bx0
                bh = by1 - by0
                area = bw * bh

                if bitmap_cnt == 0:
                    # Pure vector cluster validity gates
                    if not (path_cnt >= 5 or diag_cnt >= 3):
                        continue
                    if not (0.012 <= area <= 0.55):
                        continue
                    if bw < 0.08 or bh < 0.05:
                        continue
                    # Long-text coverage ratio < 0.55
                    long_cov = 0.0
                    c_box = [bx0, by0, bx1, by1]
                    for ln in non_caption_lines:
                        if len(ln["text"].strip()) > 14:
                            long_cov += _overlap_ratio(ln["bbox"], c_box) * (
                                ((ln["bbox"][2] - ln["bbox"][0]) * (ln["bbox"][3] - ln["bbox"][1]))
                                / max(1e-9, area)
                            )
                    if long_cov >= 0.55:
                        continue

                clusters.append(
                    {
                        "bbox": [bx0, by0, bx1, by1],
                        "internal_labels": tuple(dict.fromkeys(internal_labels)),
                        "has_bitmap": bitmap_cnt > 0,
                    }
                )

        # --- Step 2: Bipartite Scoring & Matching ---
        prose_para_boxes = [
            ln["bbox"]
            for ln in non_caption_lines
            if (ln["bbox"][3] - ln["bbox"][1]) > 0.025 and len(ln["text"].strip()) > 14
        ]
        all_cluster_boxes = [c["bbox"] for c in clusters]

        candidates: list[FigureCandidate] = []
        matched_cluster_indices: set[int] = set()

        if captions and clusters:
            score_mat: list[list[float]] = []
            for cap in captions:
                cx0, cy0, cx1, cy1 = cap["bbox"]
                c_mid = 0.5 * (cx0 + cx1)
                row: list[float] = []
                for cl_idx, cl in enumerate(clusters):
                    vx0, vy0, vx1, vy1 = cl["bbox"]
                    v_mid = 0.5 * (vx0 + vx1)

                    # Vertical direction & distance
                    dy_below = cy0 - vy1
                    dy_above = vy0 - cy1
                    if -0.008 <= dy_below <= 0.085:
                        d_y = dy_below
                        b_dir = 1.0
                        band_y0, band_y1 = vy1, cy0
                    elif -0.008 <= dy_above <= 0.060:
                        d_y = dy_above
                        b_dir = 0.72
                        band_y0, band_y1 = cy1, vy0
                    else:
                        row.append(float("-inf"))
                        continue

                    min_w = max(1e-6, min(cx1 - cx0, vx1 - vx0))
                    overlap_x = (min(cx1, vx1) - max(cx0, vx0)) / min_w
                    align_x = max(overlap_x, math.exp(-abs(c_mid - v_mid) / 0.12))
                    if align_x < 0.25:
                        row.append(float("-inf"))
                        continue

                    # Intervening check
                    intervening = 0.0
                    if band_y1 > band_y0 + 0.002:
                        x_lo, x_hi = min(cx0, vx0), max(cx1, vx1)
                        for pb in prose_para_boxes:
                            if (
                                pb[1] >= band_y0 - 0.002
                                and pb[3] <= band_y1 + 0.002
                                and pb[2] > x_lo
                                and pb[0] < x_hi
                            ):
                                intervening = 1.0
                                break
                        if intervening == 0.0:
                            for o_idx, ob in enumerate(all_cluster_boxes):
                                if o_idx == cl_idx:
                                    continue
                                if (
                                    ob[1] >= band_y0 - 0.002
                                    and ob[3] <= band_y1 + 0.002
                                    and ob[2] > x_lo
                                    and ob[0] < x_hi
                                ):
                                    intervening = 1.0
                                    break

                    if _column(cl["bbox"], gutter) * _column(cap["bbox"], gutter) < 0:
                        row.append(float("-inf"))
                        continue

                    s_val = (
                        0.42 * math.exp(-max(0.0, d_y) / 0.032)
                        + 0.30 * min(1.0, align_x)
                        + 0.16 * b_dir
                        + 0.12
                        - 0.45 * intervening
                    )
                    row.append(s_val)
                score_mat.append(row)

            assignments = _solve_max_weight_bipartite(score_mat, min_score=0.48)
            for cap_i, cl_i, sc in assignments:
                matched_cluster_indices.add(cl_i)
                cl = clusters[cl_i]
                cap = captions[cap_i]
                vx0, vy0, vx1, vy1 = cl["bbox"]
                cx0, cy0, cx1, cy1 = cap["bbox"]
                px0 = max(0.0, vx0 - 0.008)
                py0 = max(0.0, vy0 - 0.008)
                px1 = min(1.0, vx1 + 0.008)
                py1 = min(1.0, vy1 + 0.008)
                # Exclude caption box from crop
                if cy0 >= vy1 - 0.008 and py1 > cy0 - 0.002:
                    py1 = max(vy1, cy0 - 0.002)
                elif cy1 <= vy0 + 0.008 and py0 < cy1 + 0.002:
                    py0 = min(vy0, cy1 + 0.002)
                if px1 > px0 and py1 > py0:
                    candidates.append(
                        FigureCandidate(
                            locator=page_1based,
                            bbox_norm=(round(px0, 6), round(py0, 6), round(px1, 6), round(py1, 6)),
                            track="zero_vlm",
                            confidence=round(min(0.98, max(0.48, sc)), 4),
                            caption=cap["text"],
                            figure_label=cap["figure_label"],
                            internal_labels=cl["internal_labels"],
                            is_scan_candidate=False,
                        )
                    )

        # Unmatched valid visual clusters (eligible for captionless symbol Jaccard mounting)
        for cl_i, cl in enumerate(clusters):
            if cl_i in matched_cluster_indices:
                continue
            vx0, vy0, vx1, vy1 = cl["bbox"]
            px0 = round(max(0.0, vx0 - 0.008), 6)
            py0 = round(max(0.0, vy0 - 0.008), 6)
            px1 = round(min(1.0, vx1 + 0.008), 6)
            py1 = round(min(1.0, vy1 + 0.008), 6)
            if px1 > px0 and py1 > py0:
                candidates.append(
                    FigureCandidate(
                        locator=page_1based,
                        bbox_norm=(px0, py0, px1, py1),
                        track="zero_vlm",
                        confidence=0.55,
                        caption="",
                        figure_label="",
                        internal_labels=cl["internal_labels"],
                        is_scan_candidate=False,
                    )
                )

        # --- Track A.5: Scan-Only Zero-VLM Fallback (< 35 ms/page) ---
        if candidates:
            mask = _geometry_mask(page)
            candidates = [_assess_frame(c, gutter, non_caption_lines, mask) for c in candidates]
        scan_trigger = is_fullpage_scan or (layout_scan_only and len(raw_paths) < 5)
        if scan_trigger and not candidates:
            ocr_captions = list(captions)
            text_lines_ocr = list(merged_lines)
            if not ocr_captions and unit_text:
                raw_u_lines = _ocr_lines(unit_text)
                total_u = max(1, len(raw_u_lines))
                for u_idx, u_ln in enumerate(raw_u_lines):
                    m = _caption_match(u_ln)
                    if m:
                        est_y = min(0.92, max(0.12, (u_idx + 0.5) / total_u))
                        ocr_captions.append(
                            {
                                "text": u_ln,
                                "figure_label": f"{m.group('kind')} {m.group('num')}".strip(),
                                "bbox": [0.15, est_y, 0.85, min(0.98, est_y + 0.03)],
                                "_estimated_bbox": True,
                            }
                        )
            if ocr_captions:
                a5_cands = _run_track_a5_projection(
                    page,
                    page_1based=page_1based,
                    captions=ocr_captions,
                    ocr_lines=text_lines_ocr,
                )
                candidates.extend(a5_cands)

        return {
            "candidates": candidates,
            "fallback_reason": None if candidates else "no_reliable_graphic_manual_crop",
            "captions": captions,
            "is_fullpage_scan": is_fullpage_scan,
            "scan_only": bool(scan_trigger),
            "page_size": (w_p, h_p),
        }


def _passes_non_prose_periodicity_check(band_rows: Sequence[float]) -> bool:
    """Reject uniform horizontal text-line stripes while keeping actual diagrams."""
    n = len(band_rows)
    if n < 12:
        return True
    # Detect horizontal text line segments (row_ink >= 0.015) separated by near-blank gaps (row_ink < 0.008)
    line_heights: list[int] = []
    gap_heights: list[int] = []
    in_line = False
    run = 0
    for r in band_rows:
        is_ink = r >= 0.015
        if is_ink == in_line:
            run += 1
        else:
            if run > 0:
                if in_line:
                    line_heights.append(run)
                else:
                    gap_heights.append(run)
            in_line = is_ink
            run = 1
    if run > 0 and in_line:
        line_heights.append(run)

    # Dense prose paragraph: >= 4 evenly-spaced horizontal text stripes of uniform height (6..24px)
    if len(line_heights) >= 4 and len(gap_heights) >= 3:
        mean_lh = sum(line_heights) / len(line_heights)
        mean_gh = sum(gap_heights) / len(gap_heights)
        if 5.0 <= mean_lh <= 26.0 and 2.0 <= mean_gh <= 24.0:
            var_lh = sum((x - mean_lh) ** 2 for x in line_heights) / len(line_heights)
            if math.sqrt(var_lh) / max(1.0, mean_lh) < 0.35:
                return False
    return True


_INK_LUT: list[int] = [255 if _p < 235 else 0 for _p in range(256)]


def _run_track_a5_projection(
    page: Any,
    *,
    page_1based: int,
    captions: Sequence[Mapping[str, Any]],
    ocr_lines: Sequence[Mapping[str, Any]],
) -> list[FigureCandidate]:
    """Scan-only zero-VLM Pillow whitespace projection (< 35ms/page)."""
    try:
        from PIL import Image

        if hasattr(page, "render_jpeg"):
            try:
                img_bytes = page.render_jpeg(
                    dpi=96.0,
                    quality=75,
                    max_pixels=1_800_000,
                    respect_backpressure=False,
                )
            except Exception:
                img_bytes = page.render_png(
                    dpi=96.0, max_pixels=2_500_000, respect_backpressure=False
                )
        else:
            img_bytes = page.render_png(dpi=96.0, max_pixels=2_500_000, respect_backpressure=False)
        with Image.open(io.BytesIO(img_bytes)) as raw_img:
            gray = raw_img if raw_img.mode == "L" else raw_img.convert("L")
            w, h = gray.size
            if w < 100 or h < 100:
                return []
            ink_mask = gray.point(_INK_LUT)
    except Exception:
        return []

    # Project within each column. getbbox preserves the original left-to-right
    # pixel order, including isolated y-axis labels outside a plot's frame.
    gutter = _gutter(ink_mask.getprojection()[0])
    cuts = [0, round(w * gutter), w] if gutter else [0, w]
    bands = []
    for left, right in zip(cuts, cuts[1:]):
        column = ink_mask.crop((left, 0, right, h))
        buf = column.tobytes()
        width = column.width
        rows = [buf[y * width : (y + 1) * width].count(255) / width for y in range(h)]
        active = [y for y, value in enumerate(rows) if value >= 0.004]
        if not active:
            continue
        start = last = active[0]
        for y in [*active[1:], h * 2]:
            if y - last > max(3, round(h * 0.012)):
                end = last + 1
                heights = rows[start:end]
                if (
                    0.055 * h <= end - start <= 0.50 * h
                    and sum(heights) / len(heights) >= 0.005
                    and _passes_non_prose_periodicity_check(heights)
                ):
                    region = column.crop((0, start, width, end))
                    bounds = region.getbbox()
                    if bounds and bounds[2] - bounds[0] > w * 0.09:
                        # Reject repeated vertical text columns as well as prose rows.
                        stripes = region.transpose(Image.Transpose.TRANSPOSE)
                        data = stripes.tobytes()
                        step = stripes.width
                        cols = [
                            data[i : i + step].count(255) / step for i in range(0, len(data), step)
                        ]
                        if _passes_non_prose_periodicity_check(cols):
                            bands.append(
                                (
                                    max(left / w, (left + bounds[0]) / w - 0.007),
                                    max(0.0, start / h - 0.006),
                                    min(right / w, (left + bounds[2]) / w + 0.007),
                                    min(1.0, end / h + 0.006),
                                )
                            )
                start = y
            last = y

    out = []
    for cap in captions[:4]:
        estimated = cap.get("_estimated_bbox")
        valid = [
            b
            for b in bands
            if estimated
            or (
                _column(b, gutter) * _column(cap["bbox"], gutter) >= 0
                and -0.012 <= cap["bbox"][1] - b[3] <= 0.12
            )
        ]
        if not valid:
            continue
        box = min(valid, key=lambda b: abs(cap["bbox"][1] - b[3]))
        bands.remove(box)
        candidate = FigureCandidate(
            locator=page_1based,
            bbox_norm=tuple(round(n, 6) for n in box),
            track="zero_vlm",
            confidence=0.60,
            caption=cap["text"],
            figure_label=cap["figure_label"],
            is_scan_candidate=True,
        )
        out.append(_assess_frame(candidate, gutter, ocr_lines, ink_mask))
    return out


async def _run_track_b_vlm(
    store: ReadingStore,
    material_id: str,
    raw_pdf_path: Path,
    page_1based: int,
    target_nodes: Sequence[Mapping[str, Any]],
    *,
    vision_client: Any,
) -> dict[str, FigureCandidate]:
    """1-request-per-page VLM batch crop enhancement with pixel anti-hallucination gate."""
    if not target_nodes or vision_client is None:
        return {}
    import asyncio
    import base64

    from deeptutor.reading.page_render import render_studio_region_png
    from deeptutor.reading.smart_toc import _encode_vlm_image
    from deeptutor.services.pdf_backend import open_pdf
    from deeptutor.utils.json_parser import parse_json_response

    def _render_page() -> bytes | None:
        with open_pdf(raw_pdf_path) as doc:
            if not 1 <= page_1based <= doc.page_count:
                return None
            return doc[page_1based - 1].render_png(dpi=150.0, max_pixels=4_000_000)

    png_bytes = await asyncio.to_thread(_render_page)
    if not png_bytes:
        return {}

    mime, img_bytes = await asyncio.to_thread(
        _encode_vlm_image, png_bytes, max_width=900, quality=68
    )
    b64 = base64.b64encode(img_bytes).decode("ascii")
    data_url = f"data:{mime};base64,{b64}"

    batch_nodes = [
        {
            "node_id": str(n.get("id") or ""),
            "title": str(n.get("title") or "")[:80],
            "hint": _node_search_text(n)[:120],
        }
        for n in target_nodes[:4]
        if n.get("id")
    ]
    if not batch_nodes:
        return {}

    prompt = (
        f"Page {page_1based} textbook image + candidate concepts: "
        f"{json.dumps(batch_nodes, ensure_ascii=False)}\n"
        'Return ONLY JSON: {"crops": [{"node_id": "...", "bbox_1000": [x0, y0, x1, y1], "caption": "...", "found": true}]}. '
        "bbox_1000 must tightly enclose ONLY the diagram/plot/circuit (no prose paragraphs). Set found:false if absent."
    )
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        }
    ]
    try:
        raw_resp = await vision_client.complete(
            "",
            system_prompt="Locate textbook diagrams accurately in 0..1000 normalized coordinates. Output JSON only.",
            history=messages,
            temperature=0.1,
            max_tokens=800,
            max_retries=0,
        )
    except Exception as exc:
        logger.debug("Track B VLM call failed on p.%d: %s", page_1based, exc)
        return {}

    parsed = parse_json_response(str(raw_resp or ""), fallback=None)
    if not isinstance(parsed, Mapping) or not isinstance(parsed.get("crops"), list):
        return {}

    results: dict[str, FigureCandidate] = {}
    for item in parsed["crops"]:
        if not isinstance(item, Mapping) or not item.get("found"):
            continue
        nid = str(item.get("node_id") or "").strip()
        bbox_1000 = item.get("bbox_1000")
        if not nid or not isinstance(bbox_1000, (list, tuple)) or len(bbox_1000) != 4:
            continue
        try:
            x0, y0, x1, y1 = (max(0.0, min(1.0, float(v) / 1000.0)) for v in bbox_1000)
        except (TypeError, ValueError):
            continue
        bw = x1 - x0
        bh = y1 - y0
        if bw < 0.06 or bh < 0.05 or (bw * bh) > 0.68:
            continue
        crop_bytes = await asyncio.to_thread(
            render_studio_region_png,
            material_id,
            page_1based,
            clip_norm=(x0, y0, x1, y1),
            dpi=240.0,
            store=store,
        )
        if not crop_bytes:
            continue
        if _crop_gray_stddev(crop_bytes) < 8.0:
            continue
        results[nid] = FigureCandidate(
            locator=page_1based,
            bbox_norm=(round(x0, 6), round(y0, 6), round(x1, 6), round(y1, 6)),
            track="vlm",
            confidence=0.86,
            caption=str(item.get("caption") or "")[:180],
            figure_label="",
        )
    if not results:
        return {}

    def _verify_proposals() -> dict[str, FigureCandidate]:
        from PIL import Image

        from deeptutor.services.pdf_backend import pdfium_engine as pe

        with Image.open(io.BytesIO(png_bytes)) as image:
            mask = image.convert("L").point(_INK_LUT)
        lines = []
        with open_pdf(raw_pdf_path) as doc:
            page = doc[page_1based - 1]
            rect = page.rect
            for line in page.text_lines() or ():
                bbox = pe._clamp_norm_box(line.bbox, rect.x0, rect.y0, rect.width, rect.height)
                if bbox:
                    lines.append({"bbox": bbox, "text": line.text or ""})
        gutter = _gutter(mask.getprojection()[0]) or _geometry_gutter(
            [line["bbox"] for line in lines]
        )
        return {key: _assess_frame(value, gutter, lines, mask) for key, value in results.items()}

    return await asyncio.to_thread(_verify_proposals)


# ---------------------------------------------------------------------------
# Node Assignment, Cache & Schema-Strict FigureCropRef Serialization
# ---------------------------------------------------------------------------


def _candidate_to_alt(cand: FigureCandidate, score: float) -> dict[str, Any]:
    alt: dict[str, Any] = {
        "locator": int(cand.locator),
        "bboxNorm": [round(float(v), 6) for v in cand.bbox_norm],
        "score": round(max(0.0, min(1.0, float(score))), 4),
    }
    if cand.caption:
        alt["caption"] = cand.caption[:120]
    return alt


def _candidate_to_figure_crop_ref(
    cand: FigureCandidate,
    material_id: str,
    *,
    confidence: float | None = None,
    alternatives: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    conf = cand.confidence if confidence is None else float(confidence)
    ref: dict[str, Any] = {
        "track": cand.track,
        "materialId": material_id[:80],
        "locator": int(cand.locator),
        "bboxNorm": [round(float(v), 6) for v in cand.bbox_norm],
        "confidence": round(max(0.0, min(1.0, conf)), 4),
        "placement": "right_rail",
    }
    if cand.asset_id and _ASSET_ID_RE.fullmatch(cand.asset_id):
        ref["assetId"] = cand.asset_id
    if cand.caption:
        ref["caption"] = cand.caption[:180]
    if cand.figure_label:
        ref["figureLabel"] = cand.figure_label[:32]
    if alternatives:
        ref["candidateAlternatives"] = list(alternatives)[:5]
    return ref


def _score_candidate_for_node(
    cand: FigureCandidate,
    node: Mapping[str, Any],
    node_idx: int,
    total_nodes: int,
    page_1based: int,
) -> float:
    association = _association_score(cand, node, node_idx, total_nodes, page_1based)
    return min(cand.integrity, association)


def _association_score(
    cand: FigureCandidate,
    node: Mapping[str, Any],
    node_idx: int,
    total_nodes: int,
    page_1based: int,
) -> float:
    from deeptutor.services.rag.source_visuals import figure_labels, figure_references

    # Track A.5 scan candidates MUST remain medium-confidence (0.60) so UI prompts user confirmation
    if cand.is_scan_candidate:
        return 0.60

    node_text = _node_search_text(node)
    # 1. Explicit figure reference match
    node_fig_refs = set(figure_references(node_text))
    node_fig_nums = set(figure_labels(node_text))
    cand_nums = set(figure_labels(f"{cand.figure_label} {cand.caption}")) | {
        lbl.lower() for lbl in cand.internal_labels if cand.track == "visual_asset"
    }
    if cand_nums and (
        node_fig_nums & cand_nums or any(f"figure:{n}" in node_fig_refs for n in cand_nums)
    ):
        return max(cand.confidence, 0.90)

    # 2. If candidate has a caption, match caption tokens against node text
    if cand.caption or cand.track == "visual_asset":
        c_toks = _tokens(f"{cand.caption} {cand.figure_label}")
        n_toks = _tokens(node_text)
        if c_toks and n_toks:
            jacc = len(c_toks & n_toks) / max(1, len(c_toks | n_toks))
            if cand.track == "visual_asset":
                return min(0.95, 0.88 + 0.10 * jacc) if jacc > 0.05 else 0.0
            if jacc >= 0.08:
                return min(0.96, cand.confidence * (0.85 + 0.35 * min(1.0, jacc * 3.0)))
        if cand.is_scan_candidate:
            return 0.60

    # 3. Captionless symbol Jaccard + vertical proximity mounting ([0.40, 0.82])
    if cand.track == "zero_vlm" and not cand.caption:
        lbl_syms = {
            s.casefold()
            for lbl in cand.internal_labels
            for s in (_LATEX_SYMBOL_RE.findall(lbl) or [lbl.strip()])
            if s.strip()
        }
        node_syms: set[str] = set()
        for f in node.get("formulas") or ():
            if isinstance(f, Mapping):
                node_syms.update(
                    s.casefold() for s in _LATEX_SYMBOL_RE.findall(str(f.get("latex") or ""))
                )
        node_syms.update(
            s.casefold() for s in _LATEX_SYMBOL_RE.findall(str(node.get("title") or ""))
        )
        node_toks = _tokens(node_text)
        lbl_toks = {t for lbl in cand.internal_labels for t in _tokens(lbl)}

        sym_union = lbl_syms | node_syms
        sym_jacc = (len(lbl_syms & node_syms) / len(sym_union)) if sym_union else 0.0
        tok_union = lbl_toks | node_toks
        tok_jacc = (len(lbl_toks & node_toks) / len(tok_union)) if tok_union else 0.0
        sem = max(sym_jacc, tok_jacc)

        fig_y = 0.5 * (cand.bbox_norm[1] + cand.bbox_norm[3])
        anchor_y = _node_anchor_y(node, page_1based)
        if anchor_y is None:
            anchor_y = (node_idx + 0.5) / max(1, total_nodes)
        prox = max(0.0, 1.0 - abs(fig_y - anchor_y) / 0.65)
        raw = 0.42 + 0.20 * prox + 0.36 * min(1.0, sem * 2.5)
        return round(max(0.40, min(0.82, raw)), 4)

    # Caption matched on page, fallback weak match if node has explicit page anchor
    if cand.caption:
        return round(max(0.45, cand.confidence * 0.72), 4)
    return 0.0


_FULL_PAGE = (0.0, 0.0, 1.0, 1.0)


def _cache_key(source: str, mid: str, revision: int, page: int, text: str) -> str:
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.services.workspace.context import current_workspace_id

    # Localization always queries the whole page. Crop rendering has its own region key.
    key = (
        current_account_id(),
        current_workspace_id(),
        mid,
        source,
        revision,
        page,
        _FULL_PAGE,
        text,
    )
    return "geometry-v2:" + hashlib.sha256(json.dumps(key).encode()).hexdigest()


def _read_figure_cache(deck_dir: Path | None) -> dict[str, Any]:
    if deck_dir is None:
        return {}
    cache_path = deck_dir / "figure_cache.json"
    if not cache_path.is_file():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_figure_cache(
    store: ReadingStore,
    material_id: str,
    deck_dir: Path | None,
    key: str,
    entry: Mapping[str, Any],
) -> None:
    if deck_dir is None:
        return
    with store._locked(material_id):
        deck_dir.mkdir(parents=True, exist_ok=True)
        existing = _read_figure_cache(deck_dir)
        existing[key] = dict(entry)
        atomic_write_text(
            deck_dir / "figure_cache.json",
            json.dumps(existing, ensure_ascii=False, indent=2),
        )


def _cand_to_cache_dict(c: FigureCandidate) -> dict[str, Any]:
    return {
        "locator": c.locator,
        "bbox_norm": list(c.bbox_norm),
        "track": c.track,
        "confidence": c.confidence,
        "caption": c.caption,
        "figure_label": c.figure_label,
        "asset_id": c.asset_id,
        "internal_labels": list(c.internal_labels),
        "is_scan_candidate": c.is_scan_candidate,
        "integrity": c.integrity,
        "issues": list(c.issues),
    }


def _cand_from_cache_dict(d: Mapping[str, Any]) -> FigureCandidate | None:
    bb = d.get("bbox_norm")
    if not isinstance(bb, (list, tuple)) or len(bb) != 4:
        return None
    return FigureCandidate(
        locator=int(d.get("locator") or 1),
        bbox_norm=(float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3])),
        track=str(d.get("track") or "zero_vlm"),  # type: ignore[arg-type]
        confidence=float(d.get("confidence") or 0.5),
        caption=str(d.get("caption") or ""),
        figure_label=str(d.get("figure_label") or ""),
        asset_id=str(d["asset_id"]) if d.get("asset_id") else None,
        internal_labels=tuple(str(x) for x in (d.get("internal_labels") or ())),
        is_scan_candidate=bool(d.get("is_scan_candidate", False)),
        integrity=float(d.get("integrity", 1.0)),
        issues=tuple(d.get("issues") or ()),
    )


# Cache only immutable, book-local geometry. Never cache an ACL decision,
# a bitmap, the OCR body or a cross-book asset in this process-wide LRU.
_PAGE_GEOMETRY: OrderedDict[
    tuple[Any, ...], tuple[tuple[FigureCandidate, ...], tuple[float, float], bool]
] = OrderedDict()
_GEOMETRY_LOCK = threading.Lock()


def _page_geometry(path: Path, mid: str, revision: int, page: int, text: str) -> dict[str, Any]:
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.services.workspace.context import current_workspace_id

    stat = path.stat()
    key = (
        current_account_id(),
        current_workspace_id(),
        mid,
        revision,
        page,
        _FULL_PAGE,
        path.resolve(),
        stat.st_ino,
        stat.st_size,
        stat.st_mtime_ns,
        hashlib.sha256(text.encode("utf-8")).digest(),
    )
    with _GEOMETRY_LOCK:
        cached = _PAGE_GEOMETRY.get(key)
        if cached is not None:
            _PAGE_GEOMETRY.move_to_end(key)
            return {"candidates": cached[0], "page_size": cached[1], "is_fullpage_scan": cached[2]}

    result = _extract_track_a_and_a5(path, page, unit_text=text)
    if result.get("candidates"):
        with _GEOMETRY_LOCK:
            _PAGE_GEOMETRY[key] = (
                tuple(result["candidates"]),
                result["page_size"],
                result["is_fullpage_scan"],
            )
            _PAGE_GEOMETRY.move_to_end(key)
            while len(_PAGE_GEOMETRY) > 16:
                _PAGE_GEOMETRY.popitem(last=False)
    return result


async def locate_figures_for_page(
    store: ReadingStore,
    material_id: str,
    page_1based: int,
    nodes: Sequence[Mapping[str, Any]],
    *,
    deck_dir: Path | None = None,
    enable_vlm: bool = True,
    vision_client: Any | None = None,
) -> list[dict[str, Any]]:
    """Return SSE `figure_candidates` attachment dicts: `[{"node_id": str, "figureCrop": FigureCropRefDict}, ...]`."""
    import asyncio

    from deeptutor.multi_user.learning_access import assert_learning_material

    assert_learning_material(material_id)
    mid = store._validate_id(material_id)
    try:
        manifest = await asyncio.to_thread(store.manifest, mid)
    except Exception:
        return []

    mat_rev = max(1, int(manifest.revision or 1))
    sha = str(getattr(manifest, "source_hash", "") or "")
    if not sha:
        sha = hashlib.sha256(mid.encode("utf-8")).hexdigest()[:16]

    try:
        raw_pdf_path = store.render_path(mid)
    except Exception:
        raw_pdf_path = None
    is_pdf = bool(
        manifest.render_mode == "pdf" and raw_pdf_path is not None and raw_pdf_path.is_file()
    )

    unit_txt = ""
    if is_pdf:
        try:
            unit_txt = await asyncio.to_thread(store.revision_unit_text, mid, mat_rev, page_1based)
        except Exception:
            try:
                unit_txt = await asyncio.to_thread(store.unit_text, mid, page_1based)
            except Exception:
                pass
    ckey = _cache_key(sha, mid, mat_rev, page_1based, unit_txt)
    cached_data = _read_figure_cache(deck_dir) if deck_dir is not None else {}
    cached_entry = cached_data.get(ckey) if isinstance(cached_data, dict) else None

    candidates: list[FigureCandidate] = []
    is_fullpage_scan = False
    # A disk cache containing KB references must be resolved against the current KB again.
    if (
        isinstance(cached_entry, Mapping)
        and isinstance(cached_entry.get("candidates"), list)
        and all(
            isinstance(c, Mapping) and not c.get("asset_id") and c.get("track") != "visual_asset"
            for c in cached_entry["candidates"]
        )
    ):
        is_fullpage_scan = bool(cached_entry.get("is_fullpage_scan", False))
        for item in cached_entry["candidates"]:
            if isinstance(item, Mapping):
                parsed_c = _cand_from_cache_dict(item)
                if parsed_c is not None:
                    candidates.append(parsed_c)
    else:

        def _collect_local_sync() -> tuple[list[FigureCandidate], bool]:
            page_w, page_h = 595.0, 842.0
            track_a_res: dict[str, Any] = {"candidates": [], "is_fullpage_scan": False}
            if is_pdf and raw_pdf_path is not None:
                track_a_res = _page_geometry(raw_pdf_path, mid, mat_rev, page_1based, unit_txt)
                page_w, page_h = track_a_res.get("page_size", (595.0, 842.0))

            full_scan = bool(track_a_res.get("is_fullpage_scan", False))
            tier0_cands = _extract_tier0_candidates(
                store,
                mid,
                page_1based,
                page_width=page_w,
                page_height=page_h,
                manifest=manifest,
            )
            merged: list[FigureCandidate] = list(tier0_cands)
            for tc in track_a_res.get("candidates") or ():
                if not any(_bbox_iou(tc.bbox_norm, t0.bbox_norm) >= 0.75 for t0 in tier0_cands):
                    merged.append(tc)

            if deck_dir is not None:
                _write_figure_cache(
                    store,
                    mid,
                    deck_dir,
                    ckey,
                    {
                        "candidates": [_cand_to_cache_dict(c) for c in merged],
                        "is_fullpage_scan": full_scan,
                        "cached_at": time.time(),
                    },
                )
            return merged, full_scan

        candidates, is_fullpage_scan = await asyncio.to_thread(_collect_local_sync)

    eligible_nodes = [
        n for n in nodes if isinstance(n, Mapping) and n.get("id") and n.get("tier") != "root"
    ]
    if not eligible_nodes:
        return []

    # Match existing candidates to page nodes
    node_matches: dict[str, tuple[FigureCandidate, float]] = {}
    used_cand_indices: set[int] = set()
    scored_pairs: list[tuple[float, int, int]] = []
    for n_idx, node in enumerate(eligible_nodes):
        for c_idx, cand in enumerate(candidates):
            sc = _score_candidate_for_node(cand, node, n_idx, len(eligible_nodes), page_1based)
            if sc >= 0.45:
                scored_pairs.append((sc, n_idx, c_idx))
    scored_pairs.sort(reverse=True)
    matched_nodes: set[int] = set()
    for sc, n_idx, c_idx in scored_pairs:
        if n_idx in matched_nodes or c_idx in used_cand_indices:
            continue
        matched_nodes.add(n_idx)
        used_cand_indices.add(c_idx)
        nid = str(eligible_nodes[n_idx]["id"])
        node_matches[nid] = (candidates[c_idx], sc)

    # Track B: Optional VLM page-batch enhancement when configured and needed
    if enable_vlm and is_pdf and raw_pdf_path is not None:
        from deeptutor.services.rag.source_visuals import figure_references

        client = vision_client
        if client is None:
            try:
                from deeptutor.services.llm.vision_bridge import resolve_vision_client

                client, _ = resolve_vision_client()
            except Exception:
                client = None
        if client is not None:
            low_conf_nodes: list[Mapping[str, Any]] = []
            for node in eligible_nodes:
                nid = str(node["id"])
                cur = node_matches.get(nid)
                has_explicit_ref = bool(figure_references(_node_search_text(node)))
                if (
                    is_fullpage_scan
                    or (cur is None and has_explicit_ref)
                    or (cur is not None and cur[1] < 0.78)
                ):
                    low_conf_nodes.append(node)
            if low_conf_nodes:
                vlm_hits = await _run_track_b_vlm(
                    store,
                    mid,
                    raw_pdf_path,
                    page_1based,
                    low_conf_nodes,
                    vision_client=client,
                )
                for nid, vc in vlm_hits.items():
                    prev = node_matches.get(nid)
                    if prev is None or vc.confidence > prev[1]:
                        node_matches[nid] = (vc, vc.confidence)

    # Build FigureCropRef attachments (with up to 5 candidateAlternatives)
    attachments: list[dict[str, Any]] = []
    for n_idx, node in enumerate(eligible_nodes):
        nid = str(node["id"])
        chosen = node_matches.get(nid)
        if chosen is None:
            continue
        best_cand, best_score = chosen
        alts: list[dict[str, Any]] = []
        for c_idx, alt_c in enumerate(candidates):
            if alt_c is best_cand:
                continue
            alt_sc = _score_candidate_for_node(alt_c, node, n_idx, len(eligible_nodes), page_1based)
            alts.append(
                _candidate_to_alt(alt_c, min(alt_c.integrity, max(alt_sc, alt_c.confidence)))
            )
            if len(alts) >= 5:
                break
        fig_ref = _candidate_to_figure_crop_ref(
            best_cand,
            mid,
            confidence=best_score,
            alternatives=alts,
        )
        attachments.append({"node_id": nid, "figureCrop": fig_ref})

    return attachments


async def attach_figures_to_deck(
    store: ReadingStore,
    material_id: str,
    deck: dict[str, Any],
    *,
    deck_dir: Path | None = None,
    enable_vlm: bool = True,
    on_page_candidates: Callable[[str, list[dict[str, Any]]], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    """Locate & attach figures across post-Gate-4 pages; emits per-page attachments via `on_page_candidates`."""
    mid = store._validate_id(material_id)
    pages = deck.get("pages") or []
    if not pages:
        return deck

    vision_client: Any | None = None
    if enable_vlm:
        try:
            from deeptutor.services.llm.vision_bridge import resolve_vision_client

            vision_client, _ = resolve_vision_client()
        except Exception:
            vision_client = None

    for page in pages:
        if not isinstance(page, dict):
            continue
        page_id = str(page.get("pageId") or "")
        nodes = [n for n in (page.get("nodes") or []) if isinstance(n, dict)]
        if not nodes:
            if on_page_candidates is not None and page_id:
                await on_page_candidates(page_id, [])
            continue

        # Group page nodes by their primary physical locator
        nodes_by_loc: dict[int, list[dict[str, Any]]] = {}
        for node in nodes:
            locs = _node_locators(node)
            if locs:
                nodes_by_loc.setdefault(min(locs), []).append(node)
            else:
                span = page.get("pageSpan")
                if isinstance(span, list) and span and isinstance(span[0], int) and span[0] >= 1:
                    nodes_by_loc.setdefault(int(span[0]), []).append(node)

        page_attachments: list[dict[str, Any]] = []
        attached_node_ids: set[str] = set()
        for loc in sorted(nodes_by_loc):
            loc_attachments = await locate_figures_for_page(
                store,
                mid,
                loc,
                nodes_by_loc[loc],
                deck_dir=deck_dir,
                enable_vlm=enable_vlm,
                vision_client=vision_client,
            )
            node_map = {str(n.get("id")): n for n in nodes_by_loc[loc] if n.get("id")}
            for att in loc_attachments:
                nid = str(att.get("node_id") or "")
                fig = att.get("figureCrop")
                if not nid or not isinstance(fig, dict) or nid in attached_node_ids:
                    continue
                target_node = node_map.get(nid)
                if target_node is not None and not target_node.get("figureCrop"):
                    target_node["figureCrop"] = fig
                attached_node_ids.add(nid)
                page_attachments.append(att)

        if on_page_candidates is not None and page_id:
            await on_page_candidates(page_id, page_attachments)

    return deck
