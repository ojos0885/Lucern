"""Deterministic 2D geometric conflict detection and auto-deconflict for whiteboards & SVG.

Pure Python (zero heavy numerical/vision dependencies) so cold-start budgets stay intact.
Detects:
  1. Pairwise bounding-box overlap (`intersection / min(area_a, area_b) >= threshold`),
  2. Line/arrow segments crossing through non-line element boxes,
  3. Canvas/viewBox boundary clipping (`OUT_OF_CANVAS`).

Provides both concise conflict summaries (for LLM self-correction or audit logs)
and deterministic bounded auto-resolution (canvas clamping + overlap separation).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import re
from typing import Any, Literal, Sequence

import defusedxml.ElementTree as ET

DEFAULT_CANVAS_WIDTH = 1000.0
DEFAULT_CANVAS_HEIGHT = 563.0
DEFAULT_OVERLAP_THRESHOLD = 0.30

ConflictKind = Literal["overlap", "line_crosses", "out_of_canvas"]

_HTML_TAG_RE = re.compile(r"<[^>]*>")
_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
_FONT_SIZE_STYLE_RE = re.compile(r"font-size\s*:\s*([0-9.]+)", re.IGNORECASE)
_OPACITY_STYLE_RE = re.compile(r"(?:^|;)\s*(?:stroke-)?opacity\s*:\s*([0-9.]+)", re.IGNORECASE)
_FILL_STYLE_RE = re.compile(r"(?:^|;)\s*fill\s*:\s*([^;]+)", re.IGNORECASE)
_CJK_CHAR_RE = re.compile(r"[\u3000-\u9fff\uf900-\ufaff]")


@dataclass(frozen=True, slots=True)
class BBox:
    """Axis-aligned 2D bounding box on a whiteboard or SVG canvas."""

    id: str
    type: str
    label: str
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True, slots=True)
class LineSeg:
    """2D line or arrow segment."""

    id: str
    label: str
    x1: float
    y1: float
    x2: float
    y2: float


@dataclass(frozen=True, slots=True)
class LayoutConflict:
    """One deterministic 2D layout conflict."""

    kind: ConflictKind
    message: str
    element_ids: tuple[str, ...] = ()
    overlap_ratio: float | None = None


@dataclass(frozen=True, slots=True)
class LayoutConflictReport:
    """Structured result of a 2D whiteboard/SVG conflict scan."""

    conflicts: tuple[LayoutConflict, ...]
    canvas_width: float
    canvas_height: float
    summary: str

    @property
    def has_conflicts(self) -> bool:
        return bool(self.conflicts)


def _strip_html(raw: str) -> str:
    return _HTML_TAG_RE.sub("", str(raw or "")).strip()


def _short_id(raw_id: str) -> str:
    clean = str(raw_id or "").strip()
    return f"[{clean[:8]}]" if clean else ""


def _parse_float(value: Any, default: float | None = None) -> float | None:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        m = _NUM_RE.search(value.strip())
        if m:
            try:
                return float(m.group(0))
            except ValueError:
                return default
    return default


def _element_label(el: dict[str, Any]) -> str:
    el_type = str(el.get("type") or "element").strip().lower()
    if el_type == "text":
        txt = _strip_html(str(el.get("content") or el.get("text") or ""))[:24]
        ellipsis = "…" if len(txt) >= 24 else ""
        return f'text "{txt}{ellipsis}"'
    if el_type == "latex":
        txt = str(el.get("latex") or "")[:24]
        ellipsis = "…" if len(txt) >= 24 else ""
        return f'latex "{txt}{ellipsis}"'
    if el_type == "shape":
        text_obj = el.get("text")
        txt = ""
        if isinstance(text_obj, dict):
            txt = _strip_html(str(text_obj.get("content") or ""))[:16]
        elif isinstance(text_obj, str):
            txt = _strip_html(text_obj)[:16]
        return f'shape "{txt}"' if txt else "shape"
    if el_type == "table":
        data = el.get("data")
        rows = len(data) if isinstance(data, list) else 0
        cols = len(data[0]) if rows > 0 and isinstance(data[0], list) else 0
        return f"table {rows}×{cols}"
    if el_type == "chart":
        return f"chart[{el.get('chartType') or 'unknown'}]"
    if el_type == "code":
        return f"code({el.get('language') or 'unknown'})"
    if el_type == "line":
        pts = el.get("points")
        if isinstance(pts, list) and any(str(p).lower() == "arrow" for p in pts):
            return "arrow"
        return "line"
    return str(el.get("label") or el_type or "element")


def _to_bbox(el: dict[str, Any]) -> BBox | None:
    if str(el.get("type") or "").strip().lower() == "line":
        return None
    x = _parse_float(el.get("left") if "left" in el else el.get("x"))
    y = _parse_float(el.get("top") if "top" in el else el.get("y"))
    w = _parse_float(el.get("width") if "width" in el else el.get("w"))
    h = _parse_float(el.get("height") if "height" in el else el.get("h"))
    if x is None or y is None or w is None or h is None:
        return None
    if w <= 0 or h <= 0:
        return None
    return BBox(
        id=str(el.get("id") or ""),
        type=str(el.get("type") or "element"),
        label=_element_label(el),
        x=x,
        y=y,
        w=w,
        h=h,
    )


def _to_line_seg(el: dict[str, Any]) -> LineSeg | None:
    if str(el.get("type") or "").strip().lower() != "line":
        return None
    if all(k in el for k in ("x1", "y1", "x2", "y2")):
        x1 = _parse_float(el.get("x1"))
        y1 = _parse_float(el.get("y1"))
        x2 = _parse_float(el.get("x2"))
        y2 = _parse_float(el.get("y2"))
        if None in (x1, y1, x2, y2):
            return None
        return LineSeg(
            id=str(el.get("id") or ""),
            label=_element_label(el),
            x1=float(x1),  # type: ignore[arg-type]
            y1=float(y1),  # type: ignore[arg-type]
            x2=float(x2),  # type: ignore[arg-type]
            y2=float(y2),  # type: ignore[arg-type]
        )
    lx = _parse_float(el.get("left"), 0.0) or 0.0
    ly = _parse_float(el.get("top"), 0.0) or 0.0
    start = el.get("start") if isinstance(el.get("start"), (list, tuple)) else [0, 0]
    end = el.get("end") if isinstance(el.get("end"), (list, tuple)) else [0, 0]
    sx = _parse_float(start[0] if len(start) > 0 else 0.0, 0.0) or 0.0
    sy = _parse_float(start[1] if len(start) > 1 else 0.0, 0.0) or 0.0
    ex = _parse_float(end[0] if len(end) > 0 else 0.0, 0.0) or 0.0
    ey = _parse_float(end[1] if len(end) > 1 else 0.0, 0.0) or 0.0
    return LineSeg(
        id=str(el.get("id") or ""),
        label=_element_label(el),
        x1=lx + sx,
        y1=ly + sy,
        x2=lx + ex,
        y2=ly + ey,
    )


def relative_overlap(a: BBox, b: BBox) -> float:
    """Return ``intersection_area / min(area_a, area_b)`` in ``[0.0, 1.0]``."""
    x1 = max(a.x, b.x)
    y1 = max(a.y, b.y)
    x2 = min(a.x + a.w, b.x + b.w)
    y2 = min(a.y + a.h, b.y + b.h)
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    min_area = min(a.w * a.h, b.w * b.h)
    return inter / min_area if min_area > 0 else 0.0


def point_in_rect(px: float, py: float, b: BBox, *, inset: float = 0.0) -> bool:
    """Return True when ``(px, py)`` lies inside ``b`` (optionally inset by ``inset`` px)."""
    if b.w <= 2 * inset or b.h <= 2 * inset:
        inset = 0.0
    return (
        (b.x + inset) <= px <= (b.x + b.w - inset)
        and (b.y + inset) <= py <= (b.y + b.h - inset)
    )


def segments_intersect(
    ax1: float,
    ay1: float,
    ax2: float,
    ay2: float,
    bx1: float,
    by1: float,
    bx2: float,
    by2: float,
) -> bool:
    """Standard CCW proper segment-segment intersection test."""

    def _ccw(x1: float, y1: float, x2: float, y2: float, x3: float, y3: float) -> float:
        return (y3 - y1) * (x2 - x1) - (x3 - x1) * (y2 - y1)

    d1 = _ccw(bx1, by1, bx2, by2, ax1, ay1)
    d2 = _ccw(bx1, by1, bx2, by2, ax2, ay2)
    d3 = _ccw(ax1, ay1, ax2, ay2, bx1, by1)
    d4 = _ccw(ax1, ay1, ax2, ay2, bx2, by2)
    return ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and (
        (d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)
    )


def line_crosses_bbox(line: LineSeg, b: BBox, *, inset: float = 0.0) -> bool:
    """Return True if ``line`` enters or crosses through ``b`` (Liang-Barsky AABB clip)."""
    eff_inset = inset if (b.w > 2 * inset and b.h > 2 * inset) else 0.0
    x0 = b.x + eff_inset
    y0 = b.y + eff_inset
    x1 = b.x + b.w - eff_inset
    y1 = b.y + b.h - eff_inset
    if (x0 <= line.x1 <= x1 and y0 <= line.y1 <= y1) or (
        x0 <= line.x2 <= x1 and y0 <= line.y2 <= y1
    ):
        return True

    dx = line.x2 - line.x1
    dy = line.y2 - line.y1
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, line.x1 - x0),
        (dx, x1 - line.x1),
        (-dy, line.y1 - y0),
        (dy, y1 - line.y1),
    ):
        if p == 0.0:
            if q < 0.0:
                return False
        else:
            t = q / p
            if p < 0.0:
                if t > t1:
                    return False
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return False
                if t < t1:
                    t1 = t
    return t0 < t1


def build_whiteboard_conflicts_summary(
    conflicts: Sequence[LayoutConflict],
    *,
    language: str = "en",
) -> str:
    """Render detected conflicts as a concise prompt/audit block (empty when clean)."""
    if not conflicts:
        return ""
    bullet_lines = "\n".join(f"  - {c.message}" for c in conflicts)
    if str(language or "en").lower().startswith("zh"):
        return (
            "\n## 白板 2D 几何冲突检测报告\n"
            "以下几何冲突由确定性 2D 检查器直接算得，请优先调整坐标或清理重叠元素：\n"
            f"{bullet_lines}\n"
        )
    return (
        "\n## Layout Conflicts Detected (deterministic 2D check)\n"
        "Each entry below is a verified geometric problem on the current board; "
        "adjust coordinates or remove conflicting elements before adding new items:\n"
        f"{bullet_lines}\n"
    )


def detect_whiteboard_conflicts(
    elements: Sequence[dict[str, Any]] | None,
    *,
    canvas_width: float = DEFAULT_CANVAS_WIDTH,
    canvas_height: float = DEFAULT_CANVAS_HEIGHT,
    canvas_min_x: float = 0.0,
    canvas_min_y: float = 0.0,
    overlap_threshold: float = DEFAULT_OVERLAP_THRESHOLD,
    edge_tolerance: float = 0.0,
    line_inset: float = 0.0,
    language: str = "en",
) -> LayoutConflictReport:
    """Run pairwise overlap, line-crossing, and canvas-clipping checks on board elements."""
    if not elements:
        return LayoutConflictReport(
            conflicts=(),
            canvas_width=canvas_width,
            canvas_height=canvas_height,
            summary="",
        )

    bboxes: list[BBox] = []
    lines: list[LineSeg] = []
    for raw in elements:
        if not isinstance(raw, dict):
            continue
        if str(raw.get("type") or "").strip().lower() == "line":
            seg = _to_line_seg(raw)
            if seg is not None:
                lines.append(seg)
        else:
            box = _to_bbox(raw)
            if box is not None:
                bboxes.append(box)

    conflicts: list[LayoutConflict] = []

    # 1) Pairwise bbox overlap
    for i in range(len(bboxes)):
        for j in range(i + 1, len(bboxes)):
            a, b = bboxes[i], bboxes[j]
            ratio = relative_overlap(a, b)
            if ratio >= overlap_threshold:
                pct = round(ratio * 100)
                conflicts.append(
                    LayoutConflict(
                        kind="overlap",
                        message=(
                            f"OVERLAP: {a.label}{_short_id(a.id)} and {b.label}{_short_id(b.id)} "
                            f"share {pct}% of the smaller element's area."
                        ),
                        element_ids=(a.id, b.id),
                        overlap_ratio=ratio,
                    )
                )

    # 2) Line/arrow crossing element bboxes
    for line in lines:
        for box in bboxes:
            if line_crosses_bbox(line, box, inset=line_inset):
                conflicts.append(
                    LayoutConflict(
                        kind="line_crosses",
                        message=(
                            f"LINE CROSSES: {line.label}{_short_id(line.id)} from "
                            f"({round(line.x1)},{round(line.y1)}) to ({round(line.x2)},{round(line.y2)}) "
                            f"passes through {box.label}{_short_id(box.id)}."
                        ),
                        element_ids=(line.id, box.id),
                    )
                )

    # 3) Canvas-edge clipping
    max_x = canvas_min_x + canvas_width
    max_y = canvas_min_y + canvas_height
    for box in bboxes:
        out_parts: list[str] = []
        if box.x < canvas_min_x - edge_tolerance:
            out_parts.append(f"left edge by {round(canvas_min_x - box.x)}px")
        if box.y < canvas_min_y - edge_tolerance:
            out_parts.append(f"top edge by {round(canvas_min_y - box.y)}px")
        if box.x + box.w > max_x + edge_tolerance:
            out_parts.append(f"right edge by {round(box.x + box.w - max_x)}px")
        if box.y + box.h > max_y + edge_tolerance:
            out_parts.append(f"bottom edge by {round(box.y + box.h - max_y)}px")
        if out_parts:
            conflicts.append(
                LayoutConflict(
                    kind="out_of_canvas",
                    message=(
                        f"OUT OF CANVAS: {box.label}{_short_id(box.id)} extends past "
                        f"{', '.join(out_parts)}."
                    ),
                    element_ids=(box.id,),
                )
            )

    conflict_tuple = tuple(conflicts)
    return LayoutConflictReport(
        conflicts=conflict_tuple,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        summary=build_whiteboard_conflicts_summary(conflict_tuple, language=language),
    )


def build_whiteboard_conflicts(
    elements: Sequence[dict[str, Any]] | None,
    *,
    canvas_width: float = DEFAULT_CANVAS_WIDTH,
    canvas_height: float = DEFAULT_CANVAS_HEIGHT,
    overlap_threshold: float = DEFAULT_OVERLAP_THRESHOLD,
    language: str = "en",
) -> str:
    """Convenience helper matching OpenMAIC's string-returning conflict summary."""
    return detect_whiteboard_conflicts(
        elements,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        overlap_threshold=overlap_threshold,
        language=language,
    ).summary


def auto_resolve_layout_conflicts(
    elements: Sequence[dict[str, Any]],
    *,
    canvas_width: float = DEFAULT_CANVAS_WIDTH,
    canvas_height: float = DEFAULT_CANVAS_HEIGHT,
    canvas_min_x: float = 0.0,
    canvas_min_y: float = 0.0,
    overlap_threshold: float = DEFAULT_OVERLAP_THRESHOLD,
    padding: float = 8.0,
    max_passes: int = 8,
    language: str = "en",
) -> tuple[list[dict[str, Any]], LayoutConflictReport]:
    """Deterministically clamp out-of-canvas boxes and nudge overlapping boxes apart.

    Returns a deep-copied list of updated elements plus the post-resolution
    :class:`LayoutConflictReport` (never mutates the caller's list).
    """
    resolved = [deepcopy(el) for el in elements if isinstance(el, dict)]
    max_x = canvas_min_x + canvas_width
    max_y = canvas_min_y + canvas_height

    def _get_coords(el: dict[str, Any]) -> tuple[str, str, str, str, float, float, float, float] | None:
        if str(el.get("type") or "").strip().lower() == "line":
            return None
        xk = "left" if "left" in el else "x"
        yk = "top" if "top" in el else "y"
        wk = "width" if "width" in el else "w"
        hk = "height" if "height" in el else "h"
        x = _parse_float(el.get(xk))
        y = _parse_float(el.get(yk))
        w = _parse_float(el.get(wk))
        h = _parse_float(el.get(hk))
        if None in (x, y, w, h) or float(w) <= 0 or float(h) <= 0:  # type: ignore[arg-type]
            return None
        return xk, yk, wk, hk, float(x), float(y), float(w), float(h)  # type: ignore[arg-type]

    def _clamp_box(el: dict[str, Any]) -> None:
        coords = _get_coords(el)
        if coords is None:
            return
        xk, yk, wk, hk, x, y, w, h = coords
        if w > canvas_width:
            w = max(24.0, canvas_width - 2 * padding)
            el[wk] = round(w, 2)
        if h > canvas_height:
            h = max(20.0, canvas_height - 2 * padding)
            el[hk] = round(h, 2)
        x = max(canvas_min_x, min(x, max_x - w))
        y = max(canvas_min_y, min(y, max_y - h))
        el[xk] = round(x, 2)
        el[yk] = round(y, 2)

    def _collides_with_others(
        idx: int,
        cx: float,
        cy: float,
        cw: float,
        ch: float,
    ) -> bool:
        probe = BBox(id="", type="box", label="", x=cx, y=cy, w=cw, h=ch)
        for k, other in enumerate(resolved):
            if k == idx:
                continue
            co = _get_coords(other)
            if co is None:
                continue
            _, _, _, _, ox, oy, ow, oh = co
            if relative_overlap(probe, BBox(id="", type="box", label="", x=ox, y=oy, w=ow, h=oh)) >= overlap_threshold:
                return True
        return False

    def _find_open_slot(
        idx: int,
        bx: float,
        by: float,
        bw: float,
        bh: float,
        ax: float,
        ay: float,
        aw: float,
        ah: float,
    ) -> tuple[float, float] | None:
        # 1) Immediate cardinal neighbors around anchor box A
        neighbors: list[tuple[float, float]] = [
            (bx, ay + ah + padding),  # below A
            (ax + aw + padding, by),  # right of A
            (bx, ay - bh - padding),  # above A
            (ax - bw - padding, by),  # left of A
            (ax - bw - padding, ay - bh - padding),  # top-left diagonal
            (ax + aw + padding, ay - bh - padding),  # top-right diagonal
            (ax - bw - padding, ay + ah + padding),  # bottom-left diagonal
            (ax + aw + padding, ay + ah + padding),  # bottom-right diagonal
        ]
        for cx, cy in neighbors:
            if (
                canvas_min_x <= cx <= max_x - bw
                and canvas_min_y <= cy <= max_y - bh
                and not _collides_with_others(idx, cx, cy, bw, bh)
            ):
                return (cx, cy)

        # 2) Deterministic coarse-grid scan across the canvas, preferring closest open slot
        step_x = max(24.0, min(bw + padding, canvas_width / 6.0))
        step_y = max(20.0, min(bh + padding, canvas_height / 6.0))
        best: tuple[float, float] | None = None
        best_dist = float("inf")
        y = canvas_min_y + padding
        while y <= max_y - bh + 1e-6:
            x = canvas_min_x + padding
            while x <= max_x - bw + 1e-6:
                cx = min(max_x - bw, x)
                cy = min(max_y - bh, y)
                if not _collides_with_others(idx, cx, cy, bw, bh):
                    dist = (cx - bx) ** 2 + (cy - by) ** 2
                    if dist < best_dist:
                        best_dist = dist
                        best = (cx, cy)
                x += step_x
            y += step_y
        return best

    for el in resolved:
        _clamp_box(el)

    for _ in range(max_passes):
        moved = False
        for i in range(len(resolved)):
            ca = _get_coords(resolved[i])
            if ca is None:
                continue
            _, _, _, _, ax, ay, aw, ah = ca
            box_a = BBox(id="", type="box", label="", x=ax, y=ay, w=aw, h=ah)
            for j in range(i + 1, len(resolved)):
                cb = _get_coords(resolved[j])
                if cb is None:
                    continue
                bxk, byk, _, _, bx, by, bw, bh = cb
                box_b = BBox(id="", type="box", label="", x=bx, y=by, w=bw, h=bh)
                if relative_overlap(box_a, box_b) < overlap_threshold:
                    continue

                slot = _find_open_slot(j, bx, by, bw, bh, ax, ay, aw, ah)
                if slot is not None:
                    resolved[j][bxk] = round(slot[0], 2)
                    resolved[j][byk] = round(slot[1], 2)
                    moved = True
                else:
                    # Canvas saturated: try nearest in-bounds shift away from A
                    fallback_candidates = (
                        (bx, ay + ah + padding),
                        (ax + aw + padding, by),
                        (bx, ay - bh - padding),
                        (ax - bw - padding, by),
                    )
                    for cx, cy in fallback_candidates:
                        if canvas_min_x <= cx <= max_x - bw and canvas_min_y <= cy <= max_y - bh:
                            resolved[j][bxk] = round(cx, 2)
                            resolved[j][byk] = round(cy, 2)
                            moved = True
                            break
        if not moved:
            break

    report = detect_whiteboard_conflicts(
        resolved,
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        canvas_min_x=canvas_min_x,
        canvas_min_y=canvas_min_y,
        overlap_threshold=overlap_threshold,
        language=language,
    )
    return resolved, report


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _estimate_svg_text_width(text: str, font_size: float) -> float:
    width = 0.0
    for ch in text:
        if _CJK_CHAR_RE.match(ch):
            width += font_size * 0.96
        elif ch.isspace():
            width += font_size * 0.30
        else:
            width += font_size * 0.56
    return max(font_size * 0.6, width)


def _svg_text_bounds(
    node: Any,
    x: float,
    y: float,
    font: float,
    vb_w: float,
    vb_h: float,
) -> list[tuple[float, float, float, float]]:
    """Approximate each positioned text chunk. Inline math spans advance along the same line."""
    chunks: list[tuple[float, float, float, float]] = []
    width, top, bottom = 0.0, y, y

    def advance(text: str | None, size: float) -> None:
        nonlocal width, top, bottom
        if not text or not text.strip():
            return
        width += _estimate_svg_text_width(re.sub(r"\s+", " ", text), size)
        top = min(top, y - 0.85 * size)
        bottom = max(bottom, y + 0.30 * size)

    def length(value: str | None, ref: float, em: float, default: float) -> float:
        if value and value.strip().endswith("em"):
            v = _parse_float(value[:-2])
            return default if v is None else v * em
        result = _parse_svg_length(value, reference=ref)
        return default if result is None else result

    advance(node.text, font)
    for child in node:
        attrs = child.attrib
        if _local_tag(child.tag) == "tspan":
            size = length(attrs.get("font-size"), font, font, font)
            # Absolute positioning starts a new text chunk. Relative dy alone
            # is common in superscripts and subscripts, including reset spans.
            positioned = "x" in attrs or "y" in attrs
            if positioned:
                if width:
                    chunks.append((x, top, width, bottom - top))
                x = length(attrs.get("x"), vb_w, size, x + width)
                width = 0.0
                y = length(attrs.get("y"), vb_h, size, y)
            y += length(attrs.get("dy"), vb_h, size, 0.0)
            if positioned:
                top = bottom = y
            advance("".join(child.itertext()), size)
        else:
            advance("".join(child.itertext()), font)
        advance(child.tail, font)
    if width:
        chunks.append((x, top, width, bottom - top))
    return chunks


def _svg_attr_or_style_float(el: Any, attr: str, style_re: re.Pattern[str], default: float) -> float:
    raw = el.attrib.get(attr)
    val = _parse_float(raw)
    if val is not None:
        return val
    style = str(el.attrib.get("style") or "")
    m = style_re.search(style)
    if m:
        parsed = _parse_float(m.group(1))
        if parsed is not None:
            return parsed
    return default


def _svg_fill_is_none(el: Any) -> bool:
    fill = str(el.attrib.get("fill") or "").strip().lower()
    if not fill:
        style = str(el.attrib.get("style") or "")
        m = _FILL_STYLE_RE.search(style)
        if m:
            fill = m.group(1).strip().lower()
    return fill in {"none", "transparent"}


def _parse_svg_length(
    value: Any,
    *,
    reference: float | None = None,
    default: float | None = None,
) -> float | None:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return default
        if stripped.endswith("%"):
            if reference is None:
                return default
            pct = _parse_float(stripped[:-1])
            return (pct / 100.0) * reference if pct is not None else default
        return _parse_float(stripped, default)
    return default


def _parse_svg_viewbox(root: Any) -> tuple[float, float, float, float]:
    vb = str(root.attrib.get("viewBox") or "").strip()
    nums = [float(m.group(0)) for m in _NUM_RE.finditer(vb)]
    if len(nums) >= 4 and nums[2] > 0 and nums[3] > 0:
        return nums[0], nums[1], nums[2], nums[3]
    w = (
        _parse_svg_length(root.attrib.get("width"), reference=None, default=DEFAULT_CANVAS_WIDTH)
        or DEFAULT_CANVAS_WIDTH
    )
    h = (
        _parse_svg_length(root.attrib.get("height"), reference=None, default=DEFAULT_CANVAS_HEIGHT)
        or DEFAULT_CANVAS_HEIGHT
    )
    return 0.0, 0.0, max(1.0, w), max(1.0, h)


_SVG_BLOCK_RE = re.compile(r"<svg\b[^>]*>[\s\S]*?</svg>", re.IGNORECASE)
_BARE_AMP_RE = re.compile(r"&(?!#?\w+;)")


def _parse_svg_element(snippet: str) -> Any | None:
    try:
        root = ET.fromstring(snippet)
        return root if _local_tag(root.tag) == "svg" else None
    except ET.ParseError:
        escaped = _BARE_AMP_RE.sub("&amp;", snippet)
        if escaped != snippet:
            try:
                root = ET.fromstring(escaped)
                return root if _local_tag(root.tag) == "svg" else None
            except ET.ParseError:
                return None
        return None


def _extract_svg_roots(raw: str) -> list[Any]:
    blocks = _SVG_BLOCK_RE.findall(raw)
    if not blocks:
        root = _parse_svg_element(raw)
        return [root] if root is not None else []
    roots: list[Any] = []
    for block in blocks:
        root = _parse_svg_element(block)
        if root is not None:
            roots.append(root)
    return roots


def _scan_single_svg_root(
    root: Any,
    *,
    overlap_threshold: float,
    edge_tolerance: float,
) -> tuple[list[LayoutConflict], float, float]:
    vb_x, vb_y, vb_w, vb_h = _parse_svg_viewbox(root)
    canvas_area = max(1.0, vb_w * vb_h)

    text_boxes: list[BBox] = []
    shape_boxes: list[BBox] = []
    lines: list[LineSeg] = []

    skip_containers = {"defs", "clippath", "mask", "marker", "pattern", "symbol", "lineargradient", "radialgradient"}

    idx_counter = [0]

    def _walk(node: Any, tx: float = 0.0, ty: float = 0.0) -> None:
        tag = _local_tag(node.tag)
        if tag in skip_containers:
            return
        # An SVG may keep several interactive panels at the same coordinates.
        # display:none removes the subtree from this render. A CSS declaration
        # on the element takes precedence over the presentation attribute.
        display = str(node.attrib.get("display") or "")
        for declaration in str(node.attrib.get("style") or "").split(";"):
            prop, _, value = declaration.partition(":")
            if prop.strip().lower() == "display":
                display = value
        if display.partition("!")[0].strip().lower() == "none":
            return
        # Handle simple translate(dx, dy) transforms cleanly
        transform = str(node.attrib.get("transform") or "")
        dx, dy = 0.0, 0.0
        if "translate(" in transform:
            for m in re.finditer(
                r"translate\(\s*([-+]?\d+(?:\.\d+)?)(?:[\s,]+([-+]?\d+(?:\.\d+)?))?\s*\)",
                transform,
            ):
                dx += float(m.group(1))
                dy += float(m.group(2)) if m.group(2) is not None else 0.0
        cur_tx = tx + dx
        cur_ty = ty + dy

        idx_counter[0] += 1
        nid = str(node.attrib.get("id") or f"{tag}_{idx_counter[0]}")

        if tag == "text":
            full_text = "".join(node.itertext()).strip()
            x = _parse_svg_length(node.attrib.get("x"), reference=vb_w)
            y = _parse_svg_length(node.attrib.get("y"), reference=vb_h)
            if full_text and x is not None and y is not None:
                font_size = _svg_attr_or_style_float(node, "font-size", _FONT_SIZE_STYLE_RE, 14.0)
                anchor = str(node.attrib.get("text-anchor") or "start").strip().lower()
                for declaration in str(node.attrib.get("style") or "").split(";"):
                    key, _, value = declaration.partition(":")
                    if key.strip().lower() == "text-anchor":
                        anchor = value.partition("!")[0].strip().lower()
                snippet_lbl = re.sub(r"\s+", " ", full_text)[:20]
                chunks = _svg_text_bounds(node, x, y, font_size, vb_w, vb_h)
                for index, (x0, top, w, h) in enumerate(chunks):
                    bx = x0 + cur_tx
                    if anchor == "middle":
                        bx -= w / 2.0
                    elif anchor == "end":
                        bx -= w
                    text_boxes.append(
                        BBox(
                            id=nid if index == 0 else f"{nid}_{index}",
                            type="text",
                            label=f'svg-text "{snippet_lbl}"',
                            x=bx,
                            y=top + cur_ty,
                            w=w,
                            h=h,
                        )
                    )
            return

        if tag == "rect":
            x = _parse_svg_length(node.attrib.get("x"), reference=vb_w, default=0.0) or 0.0
            y = _parse_svg_length(node.attrib.get("y"), reference=vb_h, default=0.0) or 0.0
            w = _parse_svg_length(node.attrib.get("width"), reference=vb_w)
            h = _parse_svg_length(node.attrib.get("height"), reference=vb_h)
            if w and h and w > 0 and h > 0:
                area = w * h
                # Ignore full-canvas backdrops and transparent framing boxes
                if area < 0.75 * canvas_area and not _svg_fill_is_none(node):
                    shape_boxes.append(
                        BBox(
                            id=nid,
                            type="rect",
                            label="svg-rect",
                            x=x + cur_tx,
                            y=y + cur_ty,
                            w=w,
                            h=h,
                        )
                    )
        elif tag == "circle":
            cx = _parse_svg_length(node.attrib.get("cx"), reference=vb_w)
            cy = _parse_svg_length(node.attrib.get("cy"), reference=vb_h)
            r = _parse_svg_length(node.attrib.get("r"), reference=min(vb_w, vb_h))
            if cx is not None and cy is not None and r is not None and r > 5.0 and not _svg_fill_is_none(node):
                shape_boxes.append(
                    BBox(
                        id=nid,
                        type="circle",
                        label="svg-circle",
                        x=cx + cur_tx - r,
                        y=cy + cur_ty - r,
                        w=2 * r,
                        h=2 * r,
                    )
                )
        elif tag == "ellipse":
            cx = _parse_svg_length(node.attrib.get("cx"), reference=vb_w)
            cy = _parse_svg_length(node.attrib.get("cy"), reference=vb_h)
            rx = _parse_svg_length(node.attrib.get("rx"), reference=vb_w)
            ry = _parse_svg_length(node.attrib.get("ry"), reference=vb_h)
            if None not in (cx, cy, rx, ry) and float(rx) > 5.0 and float(ry) > 5.0 and not _svg_fill_is_none(node):  # type: ignore[arg-type]
                shape_boxes.append(
                    BBox(
                        id=nid,
                        type="ellipse",
                        label="svg-ellipse",
                        x=float(cx) + cur_tx - float(rx),  # type: ignore[arg-type]
                        y=float(cy) + cur_ty - float(ry),  # type: ignore[arg-type]
                        w=2 * float(rx),  # type: ignore[arg-type]
                        h=2 * float(ry),  # type: ignore[arg-type]
                    )
                )
        elif tag == "line":
            x1 = _parse_svg_length(node.attrib.get("x1"), reference=vb_w)
            y1 = _parse_svg_length(node.attrib.get("y1"), reference=vb_h)
            x2 = _parse_svg_length(node.attrib.get("x2"), reference=vb_w)
            y2 = _parse_svg_length(node.attrib.get("y2"), reference=vb_h)
            opacity = _svg_attr_or_style_float(node, "opacity", _OPACITY_STYLE_RE, 1.0)
            is_grid = bool(node.attrib.get("stroke-dasharray")) and opacity <= 0.45
            if None not in (x1, y1, x2, y2) and not is_grid and opacity >= 0.35:
                lines.append(
                    LineSeg(
                        id=nid,
                        label="svg-line",
                        x1=float(x1) + cur_tx,  # type: ignore[arg-type]
                        y1=float(y1) + cur_ty,  # type: ignore[arg-type]
                        x2=float(x2) + cur_tx,  # type: ignore[arg-type]
                        y2=float(y2) + cur_ty,  # type: ignore[arg-type]
                    )
                )

        for child in list(node):
            _walk(child, cur_tx, cur_ty)

    _walk(root, 0.0, 0.0)

    conflicts: list[LayoutConflict] = []

    # 1) Text-on-text overlaps (highest visual legibility impact)
    for i in range(len(text_boxes)):
        for j in range(i + 1, len(text_boxes)):
            a, b = text_boxes[i], text_boxes[j]
            ratio = relative_overlap(a, b)
            if ratio >= overlap_threshold:
                conflicts.append(
                    LayoutConflict(
                        kind="overlap",
                        message=(
                            f"OVERLAP: {a.label}{_short_id(a.id)} and {b.label}{_short_id(b.id)} "
                            f"overlap by {round(ratio * 100)}%."
                        ),
                        element_ids=(a.id, b.id),
                        overlap_ratio=ratio,
                    )
                )

    # 2) Solid shape-on-shape overlaps (ignore nested containers where one fully contains a smaller pill)
    for i in range(len(shape_boxes)):
        for j in range(i + 1, len(shape_boxes)):
            a, b = shape_boxes[i], shape_boxes[j]
            area_a, area_b = a.w * a.h, b.w * b.h
            size_ratio = max(area_a, area_b) / max(1.0, min(area_a, area_b))
            if size_ratio >= 4.0:
                continue  # Likely outer card + inner sub-element
            ratio = relative_overlap(a, b)
            if ratio >= overlap_threshold:
                conflicts.append(
                    LayoutConflict(
                        kind="overlap",
                        message=(
                            f"OVERLAP: {a.label}{_short_id(a.id)} and {b.label}{_short_id(b.id)} "
                            f"share {round(ratio * 100)}% of the smaller shape's area."
                        ),
                        element_ids=(a.id, b.id),
                        overlap_ratio=ratio,
                    )
                )

    # 3) Line crossing through SVG text labels
    for line in lines:
        for tbox in text_boxes:
            if line_crosses_bbox(line, tbox, inset=1.0):
                conflicts.append(
                    LayoutConflict(
                        kind="line_crosses",
                        message=(
                            f"LINE CROSSES: {line.label}{_short_id(line.id)} crosses "
                            f"{tbox.label}{_short_id(tbox.id)}."
                        ),
                        element_ids=(line.id, tbox.id),
                    )
                )

    # 4) Elements clipped outside viewBox
    max_x = vb_x + vb_w
    max_y = vb_y + vb_h
    for box in (*text_boxes, *shape_boxes):
        out_parts: list[str] = []
        if box.x < vb_x - edge_tolerance:
            out_parts.append(f"left edge by {round(vb_x - box.x)}px")
        if box.y < vb_y - edge_tolerance:
            out_parts.append(f"top edge by {round(vb_y - box.y)}px")
        if box.x + box.w > max_x + edge_tolerance:
            out_parts.append(f"right edge by {round(box.x + box.w - max_x)}px")
        if box.y + box.h > max_y + edge_tolerance:
            out_parts.append(f"bottom edge by {round(box.y + box.h - max_y)}px")
        if out_parts:
            conflicts.append(
                LayoutConflict(
                    kind="out_of_canvas",
                    message=(
                        f"OUT OF CANVAS: {box.label}{_short_id(box.id)} extends past "
                        f"{', '.join(out_parts)} of viewBox."
                    ),
                    element_ids=(box.id,),
                )
            )

    return conflicts, vb_w, vb_h


def detect_svg_layout_conflicts(
    svg_xml: str,
    *,
    overlap_threshold: float = DEFAULT_OVERLAP_THRESHOLD,
    edge_tolerance: float = 2.5,
    language: str = "en",
) -> LayoutConflictReport:
    """Detect deterministic 2D text/shape overlaps, line-over-text crossings, and viewBox clipping in SVG.

    Supports both standalone SVG documents and HTML documents embedding multiple ``<svg>``
    elements (e.g., button icons alongside the main diagram) by parsing each ``<svg>`` block
    independently.
    """
    raw = str(svg_xml or "").strip()
    if not raw or "<svg" not in raw.lower():
        return LayoutConflictReport(
            conflicts=(),
            canvas_width=DEFAULT_CANVAS_WIDTH,
            canvas_height=DEFAULT_CANVAS_HEIGHT,
            summary="",
        )

    roots = _extract_svg_roots(raw)
    if not roots:
        return LayoutConflictReport(
            conflicts=(),
            canvas_width=DEFAULT_CANVAS_WIDTH,
            canvas_height=DEFAULT_CANVAS_HEIGHT,
            summary="",
        )

    all_conflicts: list[LayoutConflict] = []
    primary_w = DEFAULT_CANVAS_WIDTH
    primary_h = DEFAULT_CANVAS_HEIGHT
    largest_area = -1.0
    for root in roots:
        sub_conflicts, vb_w, vb_h = _scan_single_svg_root(
            root,
            overlap_threshold=overlap_threshold,
            edge_tolerance=edge_tolerance,
        )
        all_conflicts.extend(sub_conflicts)
        area = vb_w * vb_h
        if area > largest_area:
            largest_area = area
            primary_w, primary_h = vb_w, vb_h

    conflict_tuple = tuple(all_conflicts)
    return LayoutConflictReport(
        conflicts=conflict_tuple,
        canvas_width=primary_w,
        canvas_height=primary_h,
        summary=build_whiteboard_conflicts_summary(conflict_tuple, language=language),
    )


__all__ = [
    "BBox",
    "DEFAULT_CANVAS_HEIGHT",
    "DEFAULT_CANVAS_WIDTH",
    "DEFAULT_OVERLAP_THRESHOLD",
    "LayoutConflict",
    "LayoutConflictReport",
    "LineSeg",
    "auto_resolve_layout_conflicts",
    "build_whiteboard_conflicts",
    "build_whiteboard_conflicts_summary",
    "detect_svg_layout_conflicts",
    "detect_whiteboard_conflicts",
    "line_crosses_bbox",
    "point_in_rect",
    "relative_overlap",
    "segments_intersect",
]
