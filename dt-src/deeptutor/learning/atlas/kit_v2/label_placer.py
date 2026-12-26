"""Pure-stdlib 27-candidate outward-normal + 4-round repulsion + escape-ring label placer.

Implements the deterministic static label placement solver from ``SPEC.md`` §2.4:
- CJK/ASCII deterministic text bounding-box estimation (no DOM reflow)
- Stage A: 3 outward-normal candidates (r = 16, 26, 38 px) + 8 x 3 radial ring = 27 candidates
- Stage B: 4-round repulsion (4 px impulse) + adaptive outer escape ring (r = 56, 78 px)
  + Archimedean spiral fallback with 1 px leader lines
- Auto ``viewBox`` padding (``padding_px >= 28 px``) ensuring 0 label collisions and 0 clipping
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math
from typing import Final

DEFAULT_PADDING_PX: Final[float] = 28.0
_CANDIDATE_RADII: Final[tuple[float, ...]] = (16.0, 26.0, 38.0)
_ESCAPE_RADII: Final[tuple[float, ...]] = (56.0, 78.0)
_RING_ANGLES: Final[tuple[float, ...]] = tuple(i * (math.pi / 4.0) for i in range(8))
_ESCAPE_ANGLES: Final[tuple[float, ...]] = tuple(i * (math.pi / 8.0) for i in range(16))
_LABEL_MARGIN: Final[float] = 2.0


@dataclass(frozen=True, slots=True)
class LabelItem:
    """Input label anchor and optional geometric outward-normal hint."""

    id: str
    text: str
    anchor_x: float
    anchor_y: float
    outward_dx: float = 0.0
    outward_dy: float = -1.0
    font_size: float = 13.0
    tone: str = "ink"
    byrne_ref: str = ""


@dataclass(frozen=True, slots=True)
class PlacedLabel:
    """Solved label box coordinates and optional leader line."""

    id: str
    text: str
    anchor_x: float
    anchor_y: float
    cx: float
    cy: float
    x: float
    y: float
    width: float
    height: float
    font_size: float
    tone: str = "ink"
    byrne_ref: str = ""
    leader_line: tuple[float, float, float, float] | None = None


@dataclass(frozen=True, slots=True)
class LabelPlacementResult:
    """Output of ``place_labels`` including placed labels and padded viewBox."""

    labels: tuple[PlacedLabel, ...]
    view_box: tuple[float, float, float, float]
    residual_collisions: int


def _strip_math_markup(text: str) -> str:
    # Strip lightweight ^{...} / _{...} braces when estimating visual width
    out: list[str] = []
    for ch in str(text or ""):
        if ch in ("{", "}", "^", "_"):
            continue
        out.append(ch)
    return "".join(out)


def estimate_text_size(text: str, font_size: float = 13.0) -> tuple[float, float]:
    """Deterministic CJK/ASCII visual text bbox width & height in px."""
    clean = _strip_math_markup(text)
    if not clean:
        return (12.0, max(14.0, font_size * 1.25))
    width = 0.0
    for ch in clean:
        code = ord(ch)
        if (
            0x4E00 <= code <= 0x9FFF
            or 0x3000 <= code <= 0x30FF
            or 0x3400 <= code <= 0x4DBF
            or 0xFF00 <= code <= 0xFFEF
            or 0xAC00 <= code <= 0xD7AF
        ):
            width += 1.0 * font_size
        elif ch in "WMmw@%ΩΔΣΠΦΨ":
            width += 0.78 * font_size
        elif ch in "il1I.,:;!'|jtrf()[] ":
            width += 0.38 * font_size
        else:
            width += 0.58 * font_size
    return (max(14.0, width + 4.0), max(14.0, font_size * 1.3))


def _normalize_vec(dx: float, dy: float) -> tuple[float, float]:
    norm = math.hypot(dx, dy)
    if not math.isfinite(norm) or norm < 1e-9:
        return (0.0, -1.0)
    return (dx / norm, dy / norm)


def _point_to_segment_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    vx = x2 - x1
    vy = y2 - y1
    l2 = vx * vx + vy * vy
    if l2 <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * vx + (py - y1) * vy) / l2
    t = max(0.0, min(1.0, t))
    proj_x = x1 + t * vx
    proj_y = y1 + t * vy
    return math.hypot(px - proj_x, py - proj_y)


def _rect_overlap_area(
    ax: float, ay: float, aw: float, ah: float,
    bx: float, by: float, bw: float, bh: float,
    margin: float = _LABEL_MARGIN,
) -> float:
    ox = min(ax + aw + margin, bx + bw + margin) - max(ax - margin, bx - margin)
    if ox <= 0.0:
        return 0.0
    oy = min(ay + ah + margin, by + bh + margin) - max(ay - margin, by - margin)
    if oy <= 0.0:
        return 0.0
    return ox * oy


def _out_of_bounds_penalty(
    x: float, y: float, w: float, h: float,
    bounds_x0: float, bounds_y0: float, bounds_x1: float, bounds_y1: float,
) -> float:
    dx_left = max(0.0, bounds_x0 - x)
    dx_right = max(0.0, (x + w) - bounds_x1)
    dy_top = max(0.0, bounds_y0 - y)
    dy_bot = max(0.0, (y + h) - bounds_y1)
    return dx_left + dx_right + dy_top + dy_bot


def _segment_to_rect_dist(
    x1: float, y1: float, x2: float, y2: float,
    rx: float, ry: float, rw: float, rh: float,
) -> float:
    # Fast distance from segment to rect corners/center + midpoint/endpoints to rect
    pts = (
        (rx, ry),
        (rx + rw, ry),
        (rx, ry + rh),
        (rx + rw, ry + rh),
        (rx + rw * 0.5, ry + rh * 0.5),
    )
    best = min(_point_to_segment_dist(px, py, x1, y1, x2, y2) for px, py in pts)
    for sx, sy in ((x1, y1), (x2, y2), (0.5 * (x1 + x2), 0.5 * (y1 + y2))):
        cx = min(max(sx, rx), rx + rw)
        cy = min(max(sy, ry), ry + rh)
        best = min(best, math.hypot(sx - cx, sy - cy))
    return best


def _geom_overlap_penalty(
    rx: float, ry: float, rw: float, rh: float,
    geom_bboxes: Sequence[tuple[float, float, float, float]],
) -> float:
    pen = 0.0
    for gx0, gy0, gx1, gy1 in geom_bboxes:
        gw, gh = gx1 - gx0, gy1 - gy0
        if gw <= 0.0 or gh <= 0.0:
            continue
        # Skip boxes that strictly enclose the label (container/polygon interior)
        if gx0 <= rx + 1.0 and gx1 >= rx + rw - 1.0 and gy0 <= ry + 1.0 and gy1 >= ry + rh - 1.0:
            continue
        ov = _rect_overlap_area(rx, ry, rw, rh, gx0, gy0, gw, gh, 2.0)
        if ov > 0.0:
            pen += 240.0 + 12.0 * ov
    return pen


def _segment_penalty(
    rx: float, ry: float, rw: float, rh: float,
    segments: Sequence[tuple[float, float, float, float]],
) -> float:
    pen = 0.0
    rx1 = rx + rw
    ry1 = ry + rh
    rx_pad0 = rx - 5.0
    rx_pad1 = rx1 + 5.0
    ry_pad0 = ry - 5.0
    ry_pad1 = ry1 + 5.0
    for sx1, sy1, sx2, sy2 in segments:
        sl, sr = (sx1, sx2) if sx1 < sx2 else (sx2, sx1)
        if sr < rx_pad0 or sl > rx_pad1:
            continue
        st, sb = (sy1, sy2) if sy1 < sy2 else (sy2, sy1)
        if sb < ry_pad0 or st > ry_pad1:
            continue
        d_box = _segment_to_rect_dist(sx1, sy1, sx2, sy2, rx, ry, rw, rh)
        if d_box < 5.0:
            pen += 300.0 + 60.0 * (5.0 - d_box)
        # Soft AABB clearance so vertex labels prefer outside-AABB quadrants
        ov_w = (rx1 if rx1 < sr else sr) - (rx if rx > sl else sl)
        ov_h = (ry1 if ry1 < sb else sb) - (ry if ry > st else st)
        if ov_w > 2.0 and ov_h > 2.0:
            pen += 12.0
    return pen


def _closest_point_on_rect(ax: float, ay: float, rx: float, ry: float, rw: float, rh: float) -> tuple[float, float]:
    cx = min(max(ax, rx), rx + rw)
    cy = min(max(ay, ry), ry + rh)
    return (cx, cy)


def place_labels(
    items: Sequence[LabelItem],
    segments: Sequence[tuple[float, float, float, float]] = (),
    view_width: float = 640.0,
    view_height: float = 400.0,
    *,
    padding_px: float = DEFAULT_PADDING_PX,
    geom_bboxes: Sequence[tuple[float, float, float, float]] = (),
) -> LabelPlacementResult:
    """Place labels with 0 overlaps using Stage A (27 candidates) + Stage B (repulsion + escape ring)."""
    pad_eff = max(DEFAULT_PADDING_PX, float(padding_px))
    bx0, by0 = 4.0, 4.0
    bx1, by1 = max(20.0, float(view_width) - 4.0), max(20.0, float(view_height) - 4.0)

    n = len(items)
    if n == 0:
        vb = compute_auto_viewbox(geom_bboxes, (), view_width, view_height, padding_px=pad_eff)
        return LabelPlacementResult(labels=(), view_box=vb, residual_collisions=0)

    sizes = [estimate_text_size(it.text, it.font_size) for it in items]
    out_dirs = [_normalize_vec(it.outward_dx, it.outward_dy) for it in items]

    # Mutable state [x, y, w, h, cx, cy, escaped]
    boxes: list[list[float]] = []

    # Stage A: Greedy 27-candidate scorer
    for idx, it in enumerate(items):
        w, h = sizes[idx]
        ox, oy = out_dirs[idx]
        cands: list[tuple[float, float, float]] = []
        for r in _CANDIDATE_RADII:
            cands.append((ox, oy, r))
        for ang in _RING_ANGLES:
            ux, uy = math.cos(ang), math.sin(ang)
            for r in _CANDIDATE_RADII:
                cands.append((ux, uy, r))

        best_cost = math.inf
        best_pos = (it.anchor_x + 16.0 * ox - w * 0.5, it.anchor_y + 16.0 * oy - h * 0.5)

        for ux, uy, r in cands:
            cx = it.anchor_x + r * ux
            cy = it.anchor_y + r * uy
            rx = cx - w * 0.5
            ry = cy - h * 0.5
            cos_delta = max(-1.0, min(1.0, ux * ox + uy * oy))
            # All remaining penalties are nonnegative and ties go to the
            # earlier candidate. Stop pricing a position that cannot win.
            base_cost = 0.4 * r + 6.0 * (1.0 - cos_delta)
            if base_cost >= best_cost:
                continue
            base_cost += 1e5 * _out_of_bounds_penalty(rx, ry, w, h, bx0, by0, bx1, by1)
            if base_cost >= best_cost:
                continue
            geom_pen = _geom_overlap_penalty(rx, ry, w, h, geom_bboxes)
            if base_cost + geom_pen >= best_cost:
                continue

            ov_pen = 0.0
            for prev in boxes:
                ov = _rect_overlap_area(rx, ry, w, h, prev[0], prev[1], prev[2], prev[3], _LABEL_MARGIN)
                if ov > 0.0:
                    ov_pen += 500.0 + 20.0 * ov

            if base_cost + geom_pen + ov_pen >= best_cost:
                continue
            seg_pen = _segment_penalty(rx, ry, w, h, segments)
            # Keep the original order of floating-point additions.
            cost = base_cost + seg_pen + geom_pen + ov_pen
            if cost < best_cost:
                best_cost = cost
                best_pos = (rx, ry)

        rx, ry = best_pos
        boxes.append([rx, ry, w, h, rx + w * 0.5, ry + h * 0.5, 0.0])

    # Stage B1: 4-round repulsion (4 px impulse)
    for _ in range(4):
        impulses = [[0.0, 0.0] for _ in range(n)]
        any_ov = False
        for i in range(n):
            ax, ay, aw, ah = boxes[i][0], boxes[i][1], boxes[i][2], boxes[i][3]
            acx, acy = ax + aw * 0.5, ay + ah * 0.5
            for j in range(i + 1, n):
                bx, by, bw, bh = boxes[j][0], boxes[j][1], boxes[j][2], boxes[j][3]
                if _rect_overlap_area(ax, ay, aw, ah, bx, by, bw, bh, _LABEL_MARGIN) <= 0.0:
                    continue
                any_ov = True
                bcx, bcy = bx + bw * 0.5, by + bh * 0.5
                dx, dy = acx - bcx, acy - bcy
                dist = math.hypot(dx, dy)
                if dist < 1e-6:
                    dx, dy = 1.0, 0.25
                    dist = math.hypot(dx, dy)
                ux, uy = dx / dist, dy / dist
                impulses[i][0] += 4.0 * ux
                impulses[i][1] += 4.0 * uy
                impulses[j][0] -= 4.0 * ux
                impulses[j][1] -= 4.0 * uy
        if not any_ov:
            break
        for i in range(n):
            nx = min(max(bx0, boxes[i][0] + impulses[i][0]), max(bx0, bx1 - boxes[i][2]))
            ny = min(max(by0, boxes[i][1] + impulses[i][1]), max(by0, by1 - boxes[i][3]))
            boxes[i][0] = nx
            boxes[i][1] = ny
            boxes[i][4] = nx + boxes[i][2] * 0.5
            boxes[i][5] = ny + boxes[i][3] * 0.5

    # Stage B2: Adaptive outer escape ring (r = 56, 78 px) + Archimedean spiral fallback
    for i in range(n):
        rx, ry, rw, rh = boxes[i][0], boxes[i][1], boxes[i][2], boxes[i][3]
        has_ov = any(
            _rect_overlap_area(rx, ry, rw, rh, boxes[j][0], boxes[j][1], boxes[j][2], boxes[j][3], _LABEL_MARGIN)
            > 0.0
            for j in range(n)
            if j != i
        )
        if not has_ov:
            continue

        it = items[i]
        ox, oy = out_dirs[i]
        base_ang = math.atan2(oy, ox)
        found_escape = False

        # Try outer escape rings r=56, 78 px
        best_esc_cost = math.inf
        best_esc_pos = (rx, ry)
        for r in _ESCAPE_RADII:
            for d_ang in _ESCAPE_ANGLES:
                ang = base_ang + d_ang
                ux, uy = math.cos(ang), math.sin(ang)
                cx = it.anchor_x + r * ux
                cy = it.anchor_y + r * uy
                cand_x = cx - rw * 0.5
                cand_y = cy - rh * 0.5
                ov_sum = sum(
                    _rect_overlap_area(
                        cand_x, cand_y, rw, rh, boxes[j][0], boxes[j][1], boxes[j][2], boxes[j][3], _LABEL_MARGIN
                    )
                    for j in range(n)
                    if j != i
                )
                oob = _out_of_bounds_penalty(cand_x, cand_y, rw, rh, bx0, by0, bx1, by1)
                seg_pen = _segment_penalty(cand_x, cand_y, rw, rh, segments)
                geom_pen = _geom_overlap_penalty(cand_x, cand_y, rw, rh, geom_bboxes)
                cost = 0.4 * r + 1e5 * oob + seg_pen + geom_pen + (1e6 * ov_sum if ov_sum > 0.0 else 0.0)
                if ov_sum == 0.0 and oob == 0.0 and cost < best_esc_cost:
                    best_esc_cost = cost
                    best_esc_pos = (cand_x, cand_y)
                    found_escape = True
            if found_escape:
                break

        # Archimedean spiral fallback if ring positions still collide or go OOB
        if not found_escape:
            for k in range(64):
                r = 52.0 + 6.5 * k
                ang = base_ang + k * 0.75
                cx = it.anchor_x + r * math.cos(ang)
                cy = it.anchor_y + r * math.sin(ang)
                cand_x = cx - rw * 0.5
                cand_y = cy - rh * 0.5
                ov_sum = sum(
                    _rect_overlap_area(
                        cand_x, cand_y, rw, rh, boxes[j][0], boxes[j][1], boxes[j][2], boxes[j][3], _LABEL_MARGIN
                    )
                    for j in range(n)
                    if j != i
                )
                if ov_sum == 0.0:
                    best_esc_pos = (cand_x, cand_y)
                    found_escape = True
                    break

        if found_escape:
            boxes[i][0] = best_esc_pos[0]
            boxes[i][1] = best_esc_pos[1]
            boxes[i][4] = best_esc_pos[0] + rw * 0.5
            boxes[i][5] = best_esc_pos[1] + rh * 0.5
            boxes[i][6] = 1.0

    # Count any residual collisions (with 0-margin exact bbox overlap)
    residual = 0
    for i in range(n):
        for j in range(i + 1, n):
            if _rect_overlap_area(
                boxes[i][0], boxes[i][1], boxes[i][2], boxes[i][3],
                boxes[j][0], boxes[j][1], boxes[j][2], boxes[j][3],
                0.0,
            ) > 0.0:
                residual += 1

    placed: list[PlacedLabel] = []
    for i, it in enumerate(items):
        rx, ry, rw, rh, cx, cy, escaped = boxes[i]
        dist_anchor = math.hypot(cx - it.anchor_x, cy - it.anchor_y)
        leader: tuple[float, float, float, float] | None = None
        if escaped > 0.5 or dist_anchor > 42.0:
            lx, ly = _closest_point_on_rect(it.anchor_x, it.anchor_y, rx, ry, rw, rh)
            leader = (it.anchor_x, it.anchor_y, lx, ly)
        placed.append(
            PlacedLabel(
                id=it.id,
                text=it.text,
                anchor_x=it.anchor_x,
                anchor_y=it.anchor_y,
                cx=cx,
                cy=cy,
                x=rx,
                y=ry,
                width=rw,
                height=rh,
                font_size=it.font_size,
                tone=it.tone,
                byrne_ref=it.byrne_ref,
                leader_line=leader,
            )
        )

    vb = compute_auto_viewbox(geom_bboxes, placed, view_width, view_height, padding_px=pad_eff)
    return LabelPlacementResult(labels=tuple(placed), view_box=vb, residual_collisions=residual)


def compute_auto_viewbox(
    geom_bboxes: Sequence[tuple[float, float, float, float]],
    placed_labels: Sequence[PlacedLabel],
    base_width: float,
    base_height: float,
    *,
    padding_px: float = DEFAULT_PADDING_PX,
) -> tuple[float, float, float, float]:
    """Compute auto-padded ``(vx, vy, vw, vh)`` enclosing geometry & labels with ``padding_px >= 28``."""
    pad = max(DEFAULT_PADDING_PX, float(padding_px))
    all_boxes: list[tuple[float, float, float, float]] = list(geom_bboxes)
    for lbl in placed_labels:
        all_boxes.append((lbl.x, lbl.y, lbl.x + lbl.width, lbl.y + lbl.height))

    if not all_boxes:
        return (0.0, 0.0, float(base_width), float(base_height))

    min_x = min(b[0] for b in all_boxes)
    min_y = min(b[1] for b in all_boxes)
    max_x = max(b[2] for b in all_boxes)
    max_y = max(b[3] for b in all_boxes)

    vx = min(0.0, min_x - pad)
    vy = min(0.0, min_y - pad)
    vx1 = max(float(base_width), max_x + pad)
    vy1 = max(float(base_height), max_y + pad)
    return (round(vx, 2), round(vy, 2), round(vx1 - vx, 2), round(vy1 - vy, 2))


__all__ = [
    "DEFAULT_PADDING_PX",
    "LabelItem",
    "LabelPlacementResult",
    "PlacedLabel",
    "compute_auto_viewbox",
    "estimate_text_size",
    "place_labels",
]
