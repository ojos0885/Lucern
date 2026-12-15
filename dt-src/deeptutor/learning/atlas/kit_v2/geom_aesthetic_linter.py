"""Pure-stdlib 2D SVG visual aesthetic linter and deterministic auto-repair engine.

Performs four mandatory aesthetic quality checks before SVG output:
1. Text-vs-text and text-vs-segment bounding-box overlap detection & spiral auto-avoidance
2. ViewBox out-of-bounds clipping & edge safe-margin check (every edge >= 5%) + auto-expansion
3. Light/dark dual-theme WCAG 2.1 luminance contrast check (forbids dark-on-dark & light-on-light)
4. Stroke-width hierarchy (main > aux dashed >= axis >= grid) & arrowhead proportion validation
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any, Final
import xml.etree.ElementTree as ET

from .label_placer import (
    _point_to_segment_dist,
    _rect_overlap_area,
    estimate_text_size,
)


def _exact_segment_to_rect_dist(
    x1: float, y1: float, x2: float, y2: float,
    rx: float, ry: float, rw: float, rh: float,
) -> float:
    """Exact Euclidean distance from segment ``(x1,y1)-(x2,y2)`` to AABB ``[rx,rx+rw]×[ry,ry+rh]``.

    Uses Liang-Barsky clipping first so any wire/line/tangent bisecting a wide label box
    strictly returns ``0.0`` (unlike corner-only approximations).
    """
    rx1, ry1 = rx + rw, ry + rh
    # 1. Exact Liang-Barsky segment-AABB intersection test
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    intersects = True
    for p, q in (
        (-dx, x1 - rx),
        (dx, rx1 - x1),
        (-dy, y1 - ry),
        (dy, ry1 - y1),
    ):
        if abs(p) <= 1e-12:
            if q < 0.0:
                intersects = False
                break
        else:
            t = q / p
            if p < 0.0:
                if t > t1:
                    intersects = False
                    break
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    intersects = False
                    break
                if t < t1:
                    t1 = t
    if intersects and t0 <= t1:
        return 0.0

    # 2. Disjoint: exact minimum is over 4 rect corners->segment and 2 segment endpoints->rect
    best = min(
        _point_to_segment_dist(rx, ry, x1, y1, x2, y2),
        _point_to_segment_dist(rx1, ry, x1, y1, x2, y2),
        _point_to_segment_dist(rx, ry1, x1, y1, x2, y2),
        _point_to_segment_dist(rx1, ry1, x1, y1, x2, y2),
    )
    for sx, sy in ((x1, y1), (x2, y2)):
        cx = min(max(sx, rx), rx1)
        cy = min(max(sy, ry), ry1)
        best = min(best, math.hypot(sx - cx, sy - cy))
    return best

SVG_NS: Final[str] = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

SAFE_MARGIN_RATIO: Final[float] = 0.05
MIN_TEXT_CONTRAST: Final[float] = 4.5
MIN_STROKE_CONTRAST: Final[float] = 3.0
MIN_ARROW_PX: Final[float] = 6.0
MAX_ARROW_PX: Final[float] = 16.0

_NAMED_COLORS: Final[dict[str, tuple[int, int, int]]] = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
    "darkgray": (169, 169, 169),
    "darkgrey": (169, 169, 169),
    "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211),
    "silver": (192, 192, 192),
    "red": (220, 38, 38),
    "blue": (37, 99, 235),
    "green": (22, 163, 74),
    "orange": (234, 88, 12),
    "yellow": (234, 179, 8),
    "navy": (0, 0, 128),
    "teal": (13, 148, 136),
    "brown": (139, 69, 19),
    "ivory": (255, 255, 240),
    "whitesmoke": (245, 245, 245),
}

_LIGHT_REMAP: Final[dict[str, str]] = {
    "ink": "#1e1b18",
    "surface": "#ffffff",
    "accent": "#a84b18",
    "info": "#255e8f",
    "ok": "#236b44",
    "risk": "#ad342a",
    "muted": "#5c544c",
}

_DARK_REMAP: Final[dict[str, str]] = {
    "ink": "#efeae2",
    "surface": "#201d1a",
    "accent": "#e0834f",
    "info": "#6cb0e8",
    "ok": "#5cc288",
    "risk": "#e87066",
    "muted": "#aba398",
}

_NUM_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_RGB_RE = re.compile(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?")
_BG_STYLE_RE = re.compile(r"background(?:-color)?\s*:\s*([^;\"']+)", re.IGNORECASE)
_STYLE_FILL_RE = re.compile(r"(?:^|;)\s*fill\s*:\s*([^;\"']+)", re.IGNORECASE)
_STYLE_OPACITY_RE = re.compile(r"(?:^|;)\s*(?:fill-)?opacity\s*:\s*([\d.]+)", re.IGNORECASE)
_TRANSFORM_RE = re.compile(r"(translate|rotate|scale)\s*\(([^)]+)\)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class AestheticIssue:
    """Single detected aesthetic defect."""

    rule: str
    severity: str
    target: str
    message: str
    fixed: bool = False


@dataclass
class AestheticLintReport:
    """Output of ``lint_svg_aesthetics`` including metrics and auto-repaired SVG."""

    ok: bool
    svg: str
    issues: list[AestheticIssue] = field(default_factory=list)
    fixes_applied: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


def _local_tag(el: ET.Element) -> str:
    tag = str(el.tag)
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _fmt(v: float) -> str:
    if not math.isfinite(v):
        return "0"
    r = round(v, 2)
    if abs(r) < 1e-9:
        return "0"
    return str(int(r)) if r == int(r) else f"{r:.2f}".rstrip("0").rstrip(".")


def _parse_float(raw: str | None, default: float = 0.0) -> float:
    if not raw:
        return default
    m = _NUM_RE.search(str(raw))
    if not m:
        return default
    try:
        v = float(m.group(0))
        return v if math.isfinite(v) else default
    except ValueError:
        return default


def _parse_color_rgba(raw: str | None) -> tuple[int, int, int, float] | None:
    """Parse hex, rgb/rgba, or named color into ``(r, g, b, alpha)`` with alpha in ``[0, 1]``."""
    if not raw:
        return None
    s = str(raw).strip().lower()
    if not s or s in ("none", "transparent", "inherit", "currentcolor") or s.startswith("url("):
        return None
    if s in _NAMED_COLORS:
        r, g, b = _NAMED_COLORS[s]
        return (r, g, b, 1.0)
    if s.startswith("#"):
        hx = s[1:]
        if len(hx) == 3 and all(c in "0123456789abcdef" for c in hx):
            return (int(hx[0] * 2, 16), int(hx[1] * 2, 16), int(hx[2] * 2, 16), 1.0)
        if len(hx) == 8 and all(c in "0123456789abcdef" for c in hx):
            return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16), int(hx[6:8], 16) / 255.0)
        if len(hx) >= 6 and all(c in "0123456789abcdef" for c in hx[:6]):
            return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16), 1.0)
    m = _RGB_RE.match(s)
    if m:
        alpha = max(0.0, min(1.0, float(m.group(4)))) if m.group(4) is not None else 1.0
        return (
            max(0, min(255, int(round(float(m.group(1)))))),
            max(0, min(255, int(round(float(m.group(2)))))),
            max(0, min(255, int(round(float(m.group(3)))))),
            alpha,
        )
    return None


def _composite_over_bg(rgb: tuple[int, int, int], alpha: float, bg_rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    a = max(0.0, min(1.0, float(alpha)))
    if a >= 0.999:
        return rgb
    return (
        int(round(a * rgb[0] + (1.0 - a) * bg_rgb[0])),
        int(round(a * rgb[1] + (1.0 - a) * bg_rgb[1])),
        int(round(a * rgb[2] + (1.0 - a) * bg_rgb[2])),
    )


def parse_color_rgb(raw: str | None) -> tuple[int, int, int] | None:
    """Parse ``#rgb``, ``#rrggbb``, ``rgb(...)``, or common CSS color name into ``(r, g, b)``."""
    rgba = _parse_color_rgba(raw)
    return (rgba[0], rgba[1], rgba[2]) if rgba is not None else None


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """Compute exact W3C WCAG 2.1 relative luminance in ``[0, 1]``."""
    def _lin(ch: int) -> float:
        c = ch / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = _lin(rgb[0]), _lin(rgb[1]), _lin(rgb[2])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    """Compute WCAG 2.1 contrast ratio in ``[1, 21]``."""
    l1, l2 = relative_luminance(rgb1), relative_luminance(rgb2)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def _pick_theme_replacement(rgb: tuple[int, int, int], dark_bg: bool) -> str:
    pal = _DARK_REMAP if dark_bg else _LIGHT_REMAP
    r, g, b = rgb
    spread = max(r, g, b) - min(r, g, b)
    if spread < 28:
        return pal["ink"]
    if r >= g and r >= b:
        return pal["risk"] if r > g + 55 else pal["accent"]
    if g >= r and g >= b:
        return pal["ok"]
    return pal["info"]


def _parse_viewbox(root: ET.Element) -> tuple[float, float, float, float]:
    vb = root.attrib.get("viewBox") or ""
    nums = [float(x) for x in _NUM_RE.findall(vb)]
    if len(nums) == 4 and nums[2] > 0 and nums[3] > 0:
        return (nums[0], nums[1], nums[2], nums[3])
    w = _parse_float(root.attrib.get("width"), 640.0)
    h = _parse_float(root.attrib.get("height"), 400.0)
    return (0.0, 0.0, max(100.0, w), max(100.0, h))


def _parse_dim(raw: str | None, ref_span: float, default: float = 0.0) -> float:
    if not raw:
        return default
    s = str(raw).strip()
    if s.endswith("%"):
        pct = _parse_float(s[:-1], 0.0)
        return (pct / 100.0) * ref_span
    return _parse_float(s, default)


def _find_canvas_bg_rect(root: ET.Element, vb: tuple[float, float, float, float]) -> ET.Element | None:
    vx, vy, vw, vh = vb
    for el in root.iter():
        if _local_tag(el) != "rect":
            continue
        if el.attrib.get("data-role") == "canvas-bg":
            return el
        rw = _parse_dim(el.attrib.get("width"), vw, 0.0)
        rh = _parse_dim(el.attrib.get("height"), vh, 0.0)
        rx = _parse_dim(el.attrib.get("x"), vw, 0.0)
        ry = _parse_dim(el.attrib.get("y"), vh, 0.0)
        if rw >= 0.85 * vw and rh >= 0.85 * vh and abs(rx - vx) <= 12.0 and abs(ry - vy) <= 12.0:
            return el
    return None


def _detect_background_rgb(root: ET.Element, bg_rect: ET.Element | None, theme: str) -> tuple[tuple[int, int, int], bool]:
    if bg_rect is not None:
        c = parse_color_rgb(bg_rect.attrib.get("fill"))
        if c is not None:
            return c, relative_luminance(c) < 0.35
    style = root.attrib.get("style") or ""
    m = _BG_STYLE_RE.search(style)
    if m:
        c = parse_color_rgb(m.group(1))
        if c is not None:
            return c, relative_luminance(c) < 0.35
    if str(theme).strip().lower() == "dark":
        return (32, 29, 26), True
    return (255, 255, 255), False


def _extract_path_points_and_segs(d: str) -> tuple[list[tuple[float, float]], list[tuple[float, float, float, float]]]:
    """Parse SVG ``d`` attribute into approximate vertex points and line segments."""
    tokens = re.findall(r"[MmLlHhVvCcQqSsTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d or "")
    pts: list[tuple[float, float]] = []
    segs: list[tuple[float, float, float, float]] = []
    i = 0
    cmd = ""
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    n = len(tokens)

    def _next_f() -> float:
        nonlocal i
        if i >= n:
            return 0.0
        v = float(tokens[i])
        i += 1
        return v

    while i < n:
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in ("Z", "z"):
                if math.hypot(cx - sx, cy - sy) > 1e-6:
                    segs.append((cx, cy, sx, sy))
                cx, cy = sx, sy
                continue
        if cmd in ("M", "m", "L", "l"):
            if i + 1 >= n:
                break
            x, y = _next_f(), _next_f()
            if cmd in ("m", "l"):
                x, y = cx + x, cy + y
            if cmd in ("M", "m"):
                sx, sy = x, y
                cmd = "L" if cmd == "M" else "l"
            else:
                segs.append((cx, cy, x, y))
            cx, cy = x, y
            pts.append((cx, cy))
        elif cmd in ("H", "h"):
            x = _next_f()
            nx = cx + x if cmd == "h" else x
            segs.append((cx, cy, nx, cy))
            cx = nx
            pts.append((cx, cy))
        elif cmd in ("V", "v"):
            y = _next_f()
            ny = cy + y if cmd == "v" else y
            segs.append((cx, cy, cx, ny))
            cy = ny
            pts.append((cx, cy))
        elif cmd in ("Q", "q", "T", "t"):
            step = 4 if cmd in ("Q", "q") else 2
            if i + step - 1 >= n:
                break
            vals = [_next_f() for _ in range(step)]
            nx, ny = vals[-2], vals[-1]
            if cmd in ("q", "t"):
                nx, ny = cx + nx, cy + ny
            segs.append((cx, cy, nx, ny))
            cx, cy = nx, ny
            pts.append((cx, cy))
        elif cmd in ("C", "c", "S", "s"):
            step = 6 if cmd in ("C", "c") else 4
            if i + step - 1 >= n:
                break
            vals = [_next_f() for _ in range(step)]
            nx, ny = vals[-2], vals[-1]
            if cmd in ("c", "s"):
                nx, ny = cx + nx, cy + ny
            segs.append((cx, cy, nx, ny))
            cx, cy = nx, ny
            pts.append((cx, cy))
        elif cmd in ("A", "a"):
            if i + 6 >= n:
                break
            rx, ry, _rot, _la, _sw, ex, ey = (_next_f() for _ in range(7))
            nx, ny = (cx + ex, cy + ey) if cmd == "a" else (ex, ey)
            # Sample midpoint chord for collision awareness
            mx, my = 0.5 * (cx + nx), 0.5 * (cy + ny)
            segs.append((cx, cy, nx, ny))
            pts.extend([(nx, ny), (mx, my)])
            if abs(rx) > 0 and abs(ry) > 0:
                r_cap = min(abs(rx), abs(ry), math.hypot(nx - cx, ny - cy))
                pts.append((mx, my - 0.15 * r_cap))
            cx, cy = nx, ny
        else:
            i += 1
    return pts, segs


def _text_full_content(el: ET.Element) -> str:
    return "".join(el.itertext()).strip()


def _apply_svg_transform_pts(pts: list[tuple[float, float]], transform_str: str) -> list[tuple[float, float]]:
    if not transform_str:
        return pts
    ops = list(_TRANSFORM_RE.finditer(transform_str))
    out = list(pts)
    # Apply right-to-left per SVG spec
    for m in reversed(ops):
        kind = m.group(1).lower()
        nums = [float(v) for v in _NUM_RE.findall(m.group(2))]
        if kind == "translate" and nums:
            tx = nums[0]
            ty = nums[1] if len(nums) >= 2 else 0.0
            out = [(x + tx, y + ty) for x, y in out]
        elif kind == "rotate" and nums:
            ang = math.radians(nums[0])
            cx = nums[1] if len(nums) >= 3 else 0.0
            cy = nums[2] if len(nums) >= 3 else 0.0
            ca, sa = math.cos(ang), math.sin(ang)
            out = [
                (cx + (x - cx) * ca - (y - cy) * sa, cy + (x - cx) * sa + (y - cy) * ca)
                for x, y in out
            ]
        elif kind == "scale" and nums:
            sx = nums[0]
            sy = nums[1] if len(nums) >= 2 else sx
            out = [(x * sx, y * sy) for x, y in out]
    return out


def _text_bbox(el: ET.Element, pmap: dict[ET.Element, ET.Element] | None = None) -> tuple[float, float, float, float]:
    x = _parse_float(el.attrib.get("x"), 0.0)
    y = _parse_float(el.attrib.get("y"), 0.0)
    fs = max(9.0, _parse_float(el.attrib.get("font-size"), 13.0))
    txt = _text_full_content(el)
    tw, th = estimate_text_size(txt, fs)
    # Slight safety margin for bold font-weight="600" glyph widths across OS renderers
    tw = tw * 1.06 + 3.0
    anchor = (el.attrib.get("text-anchor") or "start").strip().lower()
    if anchor == "middle":
        x0 = x - 0.5 * tw
    elif anchor == "end":
        x0 = x - tw
    else:
        x0 = x
    db = (el.attrib.get("dominant-baseline") or "").strip().lower()
    if db in ("middle", "central"):
        y0 = y - 0.5 * th
    elif db in ("hanging", "text-before-edge"):
        y0 = y
    else:
        y0 = y - th * 0.72
    corners = [(x0, y0), (x0 + tw, y0), (x0 + tw, y0 + th), (x0, y0 + th)]
    # Apply local and ancestor SVG transforms (translate / rotate / scale)
    chain: list[ET.Element] = [el]
    if pmap is not None:
        cur = pmap.get(el)
        while cur is not None:
            chain.append(cur)
            cur = pmap.get(cur)
    for node in chain:
        tr = node.attrib.get("transform")
        if tr:
            corners = _apply_svg_transform_pts(corners, tr)
    return (
        min(p[0] for p in corners),
        min(p[1] for p in corners),
        max(p[0] for p in corners),
        max(p[1] for p in corners),
    )


def _parent_map(root: ET.Element) -> dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in parent}


def _in_ancestor(el: ET.Element, pmap: dict[ET.Element, ET.Element], *, tags: set[str] = set(), classes: set[str] = set()) -> bool:
    cur: ET.Element | None = el
    while cur is not None:
        if tags and _local_tag(cur) in tags:
            return True
        cls = set((cur.attrib.get("class") or "").split())
        if classes and (cls & classes):
            return True
        cur = pmap.get(cur)
    return False


def _collect_geometry(
    root: ET.Element,
    bg_rect: ET.Element | None,
    pmap: dict[ET.Element, ET.Element],
) -> tuple[list[tuple[float, float, float, float]], list[tuple[float, float, float, float]]]:
    """Collect foreground segments and element bounding boxes (excluding canvas bg & defs)."""
    segs: list[tuple[float, float, float, float]] = []
    bboxes: list[tuple[float, float, float, float]] = []
    skip_tags = {"defs", "marker", "clippath", "mask", "pattern"}
    grid_classes = {"lk-grid"}

    for el in root.iter():
        if el is bg_rect or el is root:
            continue
        if _in_ancestor(el, pmap, tags=skip_tags):
            continue
        tag = _local_tag(el)
        is_grid = _in_ancestor(el, pmap, classes=grid_classes)
        if tag == "line":
            x1, y1 = _parse_float(el.attrib.get("x1")), _parse_float(el.attrib.get("y1"))
            x2, y2 = _parse_float(el.attrib.get("x2")), _parse_float(el.attrib.get("y2"))
            if not is_grid:
                bboxes.append((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))
                seg_len = math.hypot(x2 - x1, y2 - y1)
                is_axis_tick = seg_len <= 9.0 and _in_ancestor(el, pmap, classes={"lk-axes"})
                if not is_axis_tick and el.attrib.get("stroke-dasharray") != "3 2" and el.attrib.get("data-role") != "leader":
                    segs.append((x1, y1, x2, y2))
        elif tag == "circle":
            cx, cy, r = _parse_float(el.attrib.get("cx")), _parse_float(el.attrib.get("cy")), abs(_parse_float(el.attrib.get("r")))
            if r > 0:
                bboxes.append((cx - r, cy - r, cx + r, cy + r))
                if r >= 12.0 and not is_grid:
                    for k in range(8):
                        a1, a2 = k * math.pi / 4.0, (k + 1) * math.pi / 4.0
                        segs.append((cx + r * math.cos(a1), cy + r * math.sin(a1), cx + r * math.cos(a2), cy + r * math.sin(a2)))
        elif tag == "ellipse":
            cx, cy = _parse_float(el.attrib.get("cx")), _parse_float(el.attrib.get("cy"))
            rx, ry = abs(_parse_float(el.attrib.get("rx"))), abs(_parse_float(el.attrib.get("ry")))
            if rx > 0 and ry > 0:
                bboxes.append((cx - rx, cy - ry, cx + rx, cy + ry))
        elif tag == "rect":
            x, y = _parse_float(el.attrib.get("x")), _parse_float(el.attrib.get("y"))
            rw, rh = abs(_parse_float(el.attrib.get("width"))), abs(_parse_float(el.attrib.get("height")))
            if rw > 0 and rh > 0:
                bboxes.append((x, y, x + rw, y + rh))
                if not is_grid:
                    segs.extend([(x, y, x + rw, y), (x + rw, y, x + rw, y + rh), (x + rw, y + rh, x, y + rh), (x, y + rh, x, y)])
        elif tag in ("polygon", "polyline"):
            nums = [float(v) for v in _NUM_RE.findall(el.attrib.get("points") or "")]
            pts = [(nums[k], nums[k + 1]) for k in range(0, len(nums) - 1, 2)]
            if len(pts) >= 2:
                bboxes.append((min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))
                if not is_grid and el.attrib.get("data-role") != "arrowhead":
                    for k in range(len(pts) - 1):
                        segs.append((pts[k][0], pts[k][1], pts[k + 1][0], pts[k + 1][1]))
                    if tag == "polygon" and len(pts) >= 3:
                        segs.append((pts[-1][0], pts[-1][1], pts[0][0], pts[0][1]))
        elif tag == "path":
            pts, psegs = _extract_path_points_and_segs(el.attrib.get("d") or "")
            if pts:
                bboxes.append((min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))
            if not is_grid:
                segs.extend(psegs)
    return segs, bboxes


def _shift_text_element(el: ET.Element, dx: float, dy: float) -> None:
    old_x = _parse_float(el.attrib.get("x"), 0.0)
    old_y = _parse_float(el.attrib.get("y"), 0.0)
    el.set("x", _fmt(old_x + dx))
    el.set("y", _fmt(old_y + dy))
    for child in el:
        if _local_tag(child) == "tspan" and "x" in child.attrib:
            child.set("x", _fmt(_parse_float(child.attrib.get("x"), old_x) + dx))


def _check_and_fix_overlaps(
    root: ET.Element,
    segs: list[tuple[float, float, float, float]],
    vb: tuple[float, float, float, float],
    pmap: dict[ET.Element, ET.Element],
    issues: list[AestheticIssue],
    fixes: list[str],
    *,
    auto_fix: bool,
) -> tuple[int, int]:
    vx, vy, vw, vh = vb
    texts = [el for el in root.iter() if _local_tag(el) == "text" and _text_full_content(el)]
    if not texts:
        return 0, 0

    boxes = [list(_text_bbox(el, pmap)) for el in texts]
    dots: list[tuple[float, float, float]] = []
    for el in root.iter():
        if _local_tag(el) == "circle":
            cr = abs(_parse_float(el.attrib.get("r"), 0.0))
            if 1.5 <= cr <= 7.0:
                dots.append((_parse_float(el.attrib.get("cx")), _parse_float(el.attrib.get("cy")), cr))

    def _count_overlaps(cur_boxes: list[list[float]]) -> tuple[int, int]:
        ll = 0
        ls = 0
        for i in range(len(cur_boxes)):
            ax0, ay0, ax1, ay1 = cur_boxes[i]
            aw, ah = ax1 - ax0, ay1 - ay0
            for j in range(i + 1, len(cur_boxes)):
                bx0, by0, bx1, by1 = cur_boxes[j]
                if _rect_overlap_area(ax0, ay0, aw, ah, bx0, by0, bx1 - bx0, by1 - by0, 1.5) > 0.0:
                    ll += 1
            for sx1, sy1, sx2, sy2 in segs:
                if _exact_segment_to_rect_dist(sx1, sy1, sx2, sy2, ax0, ay0, aw, ah) < 3.0:
                    ls += 1
                    break
        return ll, ls

    orig_ll, orig_ls = _count_overlaps(boxes)
    if orig_ll == 0 and orig_ls == 0:
        return 0, 0

    if not auto_fix:
        if orig_ll > 0:
            issues.append(AestheticIssue("label_overlap", "error", "text", f"Detected {orig_ll} text-text label bbox overlap(s).", fixed=False))
        if orig_ls > 0:
            issues.append(AestheticIssue("label_segment_overlap", "warn", "text", f"Detected {orig_ls} text label(s) colliding with geometry segments.", fixed=False))
        return orig_ll, orig_ls

    dirs = [(math.cos(k * math.pi / 12.0), math.sin(k * math.pi / 12.0)) for k in range(24)]
    radii = (8.0, 14.0, 20.0, 28.0, 38.0, 50.0, 64.0, 82.0, 102.0, 126.0)

    for _pass in range(2):
        moved_any = False
        for i, el in enumerate(texts):
            ax0, ay0, ax1, ay1 = boxes[i]
            aw, ah = ax1 - ax0, ay1 - ay0
            has_ll = any(
                _rect_overlap_area(ax0, ay0, aw, ah, boxes[j][0], boxes[j][1], boxes[j][2] - boxes[j][0], boxes[j][3] - boxes[j][1], 1.5) > 0.0
                for j in range(len(boxes))
                if j != i
            )
            has_ls = any(_exact_segment_to_rect_dist(sx1, sy1, sx2, sy2, ax0, ay0, aw, ah) < 3.0 for sx1, sy1, sx2, sy2 in segs)
            if not has_ll and not has_ls:
                continue

            best_dx, best_dy = 0.0, 0.0
            best_score = 1e12
            for r in radii:
                found_clean_at_r = False
                for ux, uy in dirs:
                    dx, dy = r * ux, r * uy
                    nx0, ny0 = ax0 + dx, ay0 + dy
                    oob = max(0.0, vx + 8.0 - nx0) + max(0.0, nx0 + aw - (vx + vw - 8.0)) + max(0.0, vy + 8.0 - ny0) + max(0.0, ny0 + ah - (vy + vh - 8.0))
                    ll_pen = sum(
                        500.0 + 20.0 * ov
                        for j in range(len(boxes))
                        if j != i and (ov := _rect_overlap_area(nx0, ny0, aw, ah, boxes[j][0], boxes[j][1], boxes[j][2] - boxes[j][0], boxes[j][3] - boxes[j][1], 2.0)) > 0.0
                    )
                    ls_pen = 0.0
                    min_seg_d = 999.0
                    for sx1, sy1, sx2, sy2 in segs:
                        d = _exact_segment_to_rect_dist(sx1, sy1, sx2, sy2, nx0, ny0, aw, ah)
                        if d < min_seg_d:
                            min_seg_d = d
                        if d < 3.8:
                            ls_pen += 240.0 + 45.0 * (3.8 - d)
                    dot_pen = 0.0
                    for dcx, dcy, dr in dots:
                        clx = min(max(dcx, nx0), nx0 + aw)
                        cly = min(max(dcy, ny0), ny0 + ah)
                        dd = math.hypot(dcx - clx, dcy - cly) - dr
                        if dd < 4.5:
                            dot_pen += 180.0 + 30.0 * (4.5 - dd)
                    clearance_bonus = -min(6.0, min_seg_d) * 0.4
                    score = 0.55 * r + 15.0 * oob + ll_pen + ls_pen + dot_pen + clearance_bonus
                    if score < best_score:
                        best_score = score
                        best_dx, best_dy = dx, dy
                    if ll_pen == 0.0 and ls_pen == 0.0 and dot_pen == 0.0 and oob == 0.0:
                        found_clean_at_r = True
                if found_clean_at_r:
                    break

            if math.hypot(best_dx, best_dy) > 1e-3:
                _shift_text_element(el, best_dx, best_dy)
                boxes[i] = [ax0 + best_dx, ay0 + best_dy, ax1 + best_dx, ay1 + best_dy]
                fixes.append(f"repositioned_label:{_text_full_content(el)[:16]}")
                moved_any = True
        cur_ll, _ = _count_overlaps(boxes)
        if cur_ll == 0 or not moved_any:
            break

    post_ll, post_ls = _count_overlaps(boxes)
    if orig_ll > 0:
        issues.append(AestheticIssue("label_overlap", "error", "text", f"Label-label overlaps: {orig_ll} -> {post_ll}.", fixed=(post_ll == 0)))
    if orig_ls > 0:
        issues.append(AestheticIssue("label_segment_overlap", "warn", "text", f"Label-segment collisions: {orig_ls} -> {post_ls}.", fixed=(post_ls == 0)))
    return post_ll, post_ls


def _check_and_fix_viewbox_margins(
    root: ET.Element,
    bg_rect: ET.Element | None,
    bboxes: list[tuple[float, float, float, float]],
    pmap: dict[ET.Element, ET.Element],
    issues: list[AestheticIssue],
    fixes: list[str],
    *,
    auto_fix: bool,
) -> dict[str, Any]:
    vx, vy, vw, vh = _parse_viewbox(root)
    all_b = list(bboxes)
    for el in root.iter():
        if _local_tag(el) == "text" and _text_full_content(el):
            all_b.append(_text_bbox(el, pmap))
    if not all_b:
        return {"oob_elements": 0, "min_margin_ratio_x": 0.1, "min_margin_ratio_y": 0.1}

    min_x = min(b[0] for b in all_b)
    min_y = min(b[1] for b in all_b)
    max_x = max(b[2] for b in all_b)
    max_y = max(b[3] for b in all_b)

    oob = sum(1 for b in all_b if b[0] < vx - 1e-6 or b[2] > vx + vw + 1e-6 or b[1] < vy - 1e-6 or b[3] > vy + vh + 1e-6)
    ml = (min_x - vx) / max(1.0, vw)
    mr = (vx + vw - max_x) / max(1.0, vw)
    mt = (min_y - vy) / max(1.0, vh)
    mb = (vy + vh - max_y) / max(1.0, vh)
    min_mx = min(ml, mr)
    min_my = min(mt, mb)

    if oob > 0 or min_mx < SAFE_MARGIN_RATIO - 1e-4 or min_my < SAFE_MARGIN_RATIO - 1e-4:
        if auto_fix:
            cw = max(120.0, max_x - min_x)
            ch = max(80.0, max_y - min_y)
            # Guarantee >= 5.5% margin on EVERY side relative to final viewBox width/height:
            # pad / (cw + 2*pad) >= 0.058 => pad >= (0.058 / 0.884) * cw ~= 0.066 * cw
            pad_x = max(0.068 * cw, 24.0)
            pad_y = max(0.068 * ch, 20.0)
            new_vx = min(vx, min_x - pad_x)
            new_vy = min(vy, min_y - pad_y)
            new_vx1 = max(vx + vw, max_x + pad_x)
            new_vy1 = max(vy + vh, max_y + pad_y)
            # Also ensure existing margins on expanded box are >= 5.5%
            new_vw = new_vx1 - new_vx
            new_vh = new_vy1 - new_vy
            if (min_x - new_vx) / new_vw < 0.055:
                new_vx = min_x - 0.065 * new_vw
                new_vw = new_vx1 - new_vx
            if (new_vx1 - max_x) / new_vw < 0.055:
                new_vx1 = max_x + 0.065 * new_vw
                new_vw = new_vx1 - new_vx
            if (min_y - new_vy) / new_vh < 0.055:
                new_vy = min_y - 0.065 * new_vh
                new_vh = new_vy1 - new_vy
            if (new_vy1 - max_y) / new_vh < 0.055:
                new_vy1 = max_y + 0.065 * new_vh
                new_vh = new_vy1 - new_vy

            root.set("viewBox", f"{_fmt(new_vx)} {_fmt(new_vy)} {_fmt(new_vw)} {_fmt(new_vh)}")
            if bg_rect is not None:
                bg_rect.set("x", _fmt(new_vx))
                bg_rect.set("y", _fmt(new_vy))
                bg_rect.set("width", _fmt(new_vw))
                bg_rect.set("height", _fmt(new_vh))
            fixes.append("expanded_viewbox_safe_margin")
            min_mx = min((min_x - new_vx) / new_vw, (new_vx + new_vw - max_x) / new_vw)
            min_my = min((min_y - new_vy) / new_vh, (new_vy + new_vh - max_y) / new_vh)
            issues.append(AestheticIssue("viewbox_margin", "error", "svg", f"Expanded viewBox (oob={oob} -> 0, min margins now {min_mx*100:.1f}%/{min_my*100:.1f}%).", fixed=True))
            return {"oob_elements": 0, "min_margin_ratio_x": round(min_mx, 4), "min_margin_ratio_y": round(min_my, 4)}
        issues.append(AestheticIssue("viewbox_margin", "error", "svg", f"ViewBox clipping/margin violation (oob={oob}, min margins {min_mx*100:.1f}%/{min_my*100:.1f}% < 5%).", fixed=False))

    return {"oob_elements": oob, "min_margin_ratio_x": round(min_mx, 4), "min_margin_ratio_y": round(min_my, 4)}


def _resolve_effective_text_fill(
    el: ET.Element,
    pmap: dict[ET.Element, ET.Element],
) -> tuple[tuple[int, int, int], float, str]:
    """Resolve effective ``(rgb, alpha, raw_label)`` for SVG ``<text>`` including inheritance & default ``#000000``."""
    op_mul = 1.0
    cur_op: ET.Element | None = el
    while cur_op is not None:
        if "opacity" in cur_op.attrib:
            op_mul *= max(0.0, min(1.0, _parse_float(cur_op.attrib.get("opacity"), 1.0)))
        if "fill-opacity" in cur_op.attrib:
            op_mul *= max(0.0, min(1.0, _parse_float(cur_op.attrib.get("fill-opacity"), 1.0)))
        st = cur_op.attrib.get("style") or ""
        for mop in _STYLE_OPACITY_RE.finditer(st):
            op_mul *= max(0.0, min(1.0, _parse_float(mop.group(1), 1.0)))
        cur_op = pmap.get(cur_op)

    cur: ET.Element | None = el
    while cur is not None:
        raw_f = cur.attrib.get("fill")
        if not raw_f:
            st = cur.attrib.get("style") or ""
            mf = _STYLE_FILL_RE.search(st)
            if mf:
                raw_f = mf.group(1).strip()
        if raw_f:
            rgba = _parse_color_rgba(raw_f)
            if rgba is not None:
                return ((rgba[0], rgba[1], rgba[2]), rgba[3] * op_mul, raw_f)
            if str(raw_f).strip().lower() in ("none", "transparent"):
                return ((0, 0, 0), 0.0, raw_f)
        cur = pmap.get(cur)
    # SVG spec default fill for <text> when unspecified is solid black #000000
    return ((0, 0, 0), op_mul, "default(#000000)")


def _check_and_fix_contrast(
    root: ET.Element,
    bg_rect: ET.Element | None,
    theme: str,
    pmap: dict[ET.Element, ET.Element],
    issues: list[AestheticIssue],
    fixes: list[str],
    *,
    auto_fix: bool,
) -> dict[str, Any]:
    bg_rgb, dark_bg = _detect_background_rgb(root, bg_rect, theme)
    pal = _DARK_REMAP if dark_bg else _LIGHT_REMAP
    min_text_cr = 21.0
    contrast_fails = 0

    for el in root.iter():
        if el is bg_rect or el is root:
            continue
        if _in_ancestor(el, pmap, tags={"defs", "marker"}):
            continue
        tag = _local_tag(el)
        if tag == "text":
            if not _text_full_content(el):
                continue
            base_rgb, eff_alpha, raw_fill = _resolve_effective_text_fill(el, pmap)
            eff_rgb = _composite_over_bg(base_rgb, eff_alpha, bg_rgb)
            cr = contrast_ratio(eff_rgb, bg_rgb)
            if cr < MIN_TEXT_CONTRAST:
                if auto_fix:
                    new_hex = _pick_theme_replacement(base_rgb, dark_bg)
                    el.set("fill", new_hex)
                    if "fill-opacity" in el.attrib and _parse_float(el.attrib.get("fill-opacity"), 1.0) < 0.85:
                        el.set("fill-opacity", "1")
                    if "opacity" in el.attrib and _parse_float(el.attrib.get("opacity"), 1.0) < 0.85:
                        el.set("opacity", "1")
                    new_rgb = parse_color_rgb(new_hex) or ((239, 234, 226) if dark_bg else (30, 27, 24))
                    cr = contrast_ratio(new_rgb, bg_rgb)
                    fixes.append(f"fixed_text_contrast:{raw_fill}->{new_hex}")
                    issues.append(AestheticIssue("theme_contrast", "error", "text", f"Fixed low-contrast text {raw_fill} on {'dark' if dark_bg else 'light'} bg -> {new_hex} ({cr:.1f}:1).", fixed=True))
                else:
                    contrast_fails += 1
                    issues.append(AestheticIssue("theme_contrast", "error", "text", f"Low-contrast text {raw_fill} ({cr:.2f}:1 < {MIN_TEXT_CONTRAST}:1) on {'dark' if dark_bg else 'light'} bg.", fixed=False))
            min_text_cr = min(min_text_cr, cr)
            halo = el.attrib.get("stroke")
            halo_rgb = parse_color_rgb(halo)
            if halo_rgb is not None and contrast_ratio(halo_rgb, bg_rgb) > 2.2:
                if auto_fix:
                    el.set("stroke", pal["surface"])
                    fixes.append("synced_text_halo_surface")
                    issues.append(AestheticIssue("text_halo_theme", "warn", "text", f"Synced mismatched text halo {halo} -> {pal['surface']}.", fixed=True))
                else:
                    contrast_fails += 1
                    issues.append(AestheticIssue("text_halo_theme", "warn", "text", f"Text halo {halo} clashes with canvas background.", fixed=False))
        elif tag == "tspan" and el.attrib.get("fill"):
            rgba = _parse_color_rgba(el.attrib.get("fill"))
            if rgba is not None:
                eff_rgb = _composite_over_bg((rgba[0], rgba[1], rgba[2]), rgba[3], bg_rgb)
                cr = contrast_ratio(eff_rgb, bg_rgb)
                if cr < MIN_TEXT_CONTRAST:
                    if auto_fix:
                        new_hex = _pick_theme_replacement((rgba[0], rgba[1], rgba[2]), dark_bg)
                        el.set("fill", new_hex)
                        new_rgb = parse_color_rgb(new_hex) or ((239, 234, 226) if dark_bg else (30, 27, 24))
                        cr = contrast_ratio(new_rgb, bg_rgb)
                        fixes.append(f"fixed_tspan_contrast->{new_hex}")
                        issues.append(AestheticIssue("theme_contrast", "error", "tspan", f"Fixed low-contrast tspan fill -> {new_hex}.", fixed=True))
                    else:
                        contrast_fails += 1
                        issues.append(AestheticIssue("theme_contrast", "error", "tspan", f"Low-contrast tspan fill ({cr:.2f}:1).", fixed=False))
                min_text_cr = min(min_text_cr, cr)
        elif tag in ("line", "path", "polyline", "polygon", "circle", "ellipse"):
            if _in_ancestor(el, pmap, classes={"lk-grid"}):
                continue
            raw_stroke = el.attrib.get("stroke")
            s_rgba = _parse_color_rgba(raw_stroke)
            if s_rgba is None:
                continue
            s_op = s_rgba[3] * _parse_float(el.attrib.get("stroke-opacity"), 1.0) * _parse_float(el.attrib.get("opacity"), 1.0)
            # Deliberately faint decorative lattice/hatching elements with opacity < 0.7 are exempted unless solid
            if s_op < 0.7 and el.attrib.get("data-aux") == "true":
                continue
            s_eff = _composite_over_bg((s_rgba[0], s_rgba[1], s_rgba[2]), s_op, bg_rgb)
            cr_s = contrast_ratio(s_eff, bg_rgb)
            if cr_s < 2.2:
                if auto_fix:
                    new_hex = _pick_theme_replacement((s_rgba[0], s_rgba[1], s_rgba[2]), dark_bg)
                    el.set("stroke", new_hex)
                    fixes.append(f"fixed_stroke_contrast:{raw_stroke}->{new_hex}")
                    issues.append(AestheticIssue("theme_contrast", "error", tag, f"Fixed invisible stroke {raw_stroke} -> {new_hex}.", fixed=True))
                else:
                    contrast_fails += 1
                    issues.append(AestheticIssue("theme_contrast", "error", tag, f"Invisible stroke {raw_stroke} ({cr_s:.2f}:1) on {'dark' if dark_bg else 'light'} bg.", fixed=False))

    return {"min_text_contrast": round(min_text_cr, 2), "contrast_failures": contrast_fails, "detected_dark_bg": dark_bg}


def _check_and_fix_strokes_and_arrows(
    root: ET.Element,
    bg_rect: ET.Element | None,
    pmap: dict[ET.Element, ET.Element],
    issues: list[AestheticIssue],
    fixes: list[str],
    *,
    auto_fix: bool,
) -> dict[str, Any]:
    main_els: list[tuple[ET.Element, float]] = []
    aux_els: list[tuple[ET.Element, float]] = []
    axis_els: list[tuple[ET.Element, float]] = []
    grid_els: list[tuple[ET.Element, float]] = []
    arrow_bad = 0

    for el in root.iter():
        if el is bg_rect or el is root:
            continue
        tag = _local_tag(el)
        if tag == "marker":
            mw = _parse_float(el.attrib.get("markerWidth"), 8.0)
            mh = _parse_float(el.attrib.get("markerHeight"), 8.0)
            if mw < MIN_ARROW_PX or mw > MAX_ARROW_PX or mh < MIN_ARROW_PX * 0.6 or mh > MAX_ARROW_PX:
                if auto_fix:
                    el.set("markerWidth", _fmt(max(MIN_ARROW_PX, min(12.0, mw))))
                    el.set("markerHeight", _fmt(max(MIN_ARROW_PX * 0.75, min(12.0, mh))))
                    fixes.append("normalized_marker_arrow")
                    issues.append(AestheticIssue("arrow_ratio", "warn", "marker", f"Normalized out-of-range marker size ({mw}x{mh}).", fixed=True))
                else:
                    arrow_bad += 1
                    issues.append(AestheticIssue("arrow_ratio", "warn", "marker", f"Marker arrow size ({mw}x{mh}) out of [{MIN_ARROW_PX}, {MAX_ARROW_PX}] px.", fixed=False))
            continue

        if _in_ancestor(el, pmap, tags={"defs", "marker"}):
            continue

        is_arrow_poly = False
        if tag == "polygon":
            if el.attrib.get("data-role") == "arrowhead":
                is_arrow_poly = True
            elif (
                el.attrib.get("fill") not in (None, "none", "transparent")
                and el.attrib.get("stroke") in (None, "none", "transparent")
                and _parse_float(el.attrib.get("fill-opacity"), 1.0) >= 0.85
            ):
                nums_p = [float(v) for v in _NUM_RE.findall(el.attrib.get("points") or "")]
                if len(nums_p) == 6:
                    e0 = math.hypot(nums_p[2] - nums_p[0], nums_p[3] - nums_p[1])
                    e1 = math.hypot(nums_p[4] - nums_p[0], nums_p[5] - nums_p[1])
                    if abs(e0 - e1) <= 0.35 * max(e0, e1, 1.0) and max(e0, e1) <= 45.0:
                        is_arrow_poly = True
        if is_arrow_poly:
            nums = [float(v) for v in _NUM_RE.findall(el.attrib.get("points") or "")]
            pts = [(nums[k], nums[k + 1]) for k in range(0, len(nums) - 1, 2)]
            if len(pts) == 3:
                tip = pts[0]
                base_mid = (0.5 * (pts[1][0] + pts[2][0]), 0.5 * (pts[1][1] + pts[2][1]))
                alen = math.hypot(tip[0] - base_mid[0], tip[1] - base_mid[1])
                if alen < MIN_ARROW_PX or alen > MAX_ARROW_PX:
                    if auto_fix and alen > 1e-6:
                        target_len = 9.5
                        sc = target_len / alen
                        new_pts = [tip] + [(tip[0] + (px - tip[0]) * sc, tip[1] + (py - tip[1]) * sc) for px, py in pts[1:]]
                        el.set("points", " ".join(f"{_fmt(px)},{_fmt(py)}" for px, py in new_pts))
                        fixes.append("normalized_polygon_arrowhead")
                        issues.append(AestheticIssue("arrow_ratio", "warn", "polygon", f"Rescaled arrowhead from {alen:.1f}px -> {target_len:.1f}px.", fixed=True))
                    else:
                        arrow_bad += 1
                        issues.append(AestheticIssue("arrow_ratio", "warn", "polygon", f"Arrowhead length {alen:.1f}px outside [{MIN_ARROW_PX}, {MAX_ARROW_PX}] px.", fixed=False))
            continue

        if tag not in ("line", "path", "polyline", "polygon", "circle", "ellipse"):
            continue
        raw_sw = el.attrib.get("stroke-width")
        if raw_sw is None or el.attrib.get("stroke") in (None, "none", "transparent"):
            continue
        sw = _parse_float(raw_sw, 1.5)
        role = (el.attrib.get("data-role") or "").lower()
        is_grid = _in_ancestor(el, pmap, classes={"lk-grid"}) or role == "grid"
        is_axis = _in_ancestor(el, pmap, classes={"lk-axes"}) or role == "axis"
        is_aux = el.attrib.get("data-aux") == "true" or bool(el.attrib.get("stroke-dasharray"))
        if is_grid:
            grid_els.append((el, sw))
        elif is_axis:
            axis_els.append((el, sw))
        elif is_aux:
            aux_els.append((el, sw))
        elif tag != "circle" or _parse_float(el.attrib.get("r"), 0.0) > 6.0:
            main_els.append((el, sw))

    hierarchy_ok = True
    # Check grid <= 1.15, axis <= 1.6, aux_dashed <= 1.7, and main > max(aux_dashed, axis) when present
    for el, sw in grid_els:
        if sw > 1.15:
            if auto_fix:
                el.set("stroke-width", "1")
                fixes.append("trimmed_grid_stroke")
                issues.append(AestheticIssue("stroke_hierarchy", "warn", "grid", f"Trimmed grid stroke {sw} -> 1.0px.", fixed=True))
            else:
                hierarchy_ok = False
                issues.append(AestheticIssue("stroke_hierarchy", "warn", "grid", f"Grid stroke {sw}px too thick (> 1.15px).", fixed=False))

    for el, sw in axis_els:
        if sw > 1.6:
            if auto_fix:
                el.set("stroke-width", "1.3")
                fixes.append("trimmed_axis_stroke")
                issues.append(AestheticIssue("stroke_hierarchy", "warn", "axis", f"Trimmed axis stroke {sw} -> 1.3px.", fixed=True))
            else:
                hierarchy_ok = False
                issues.append(AestheticIssue("stroke_hierarchy", "warn", "axis", f"Axis stroke {sw}px too thick (> 1.6px).", fixed=False))

    max_aux_sw = max((sw for _, sw in aux_els), default=0.0)
    max_axis_sw = max((_parse_float(el.attrib.get("stroke-width"), sw) for el, sw in axis_els), default=0.0)
    ref_lower_sw = max(max_aux_sw, max_axis_sw)
    min_main_sw = min((sw for _, sw in main_els), default=0.0)
    if main_els and (aux_els or axis_els) and min_main_sw <= ref_lower_sw:
        if auto_fix:
            for el, sw in aux_els:
                if sw > 1.65:
                    el.set("stroke-width", "1.45")
                    fixes.append("trimmed_aux_dashed_stroke")
            new_max_aux = max((_parse_float(el.attrib.get("stroke-width"), 1.45) for el, _ in aux_els), default=0.0)
            new_ref = max(new_max_aux, max_axis_sw, 1.45)
            target_main = max(2.1, round(new_ref + 0.55, 2))
            for el, sw in main_els:
                if sw <= new_ref:
                    el.set("stroke-width", _fmt(target_main))
                    fixes.append("boosted_main_stroke")
            issues.append(AestheticIssue("stroke_hierarchy", "warn", "stroke", f"Enforced main ({target_main}px) > aux/axis ({new_ref}px) hierarchy.", fixed=True))
        else:
            hierarchy_ok = False
            issues.append(AestheticIssue("stroke_hierarchy", "warn", "stroke", f"Stroke hierarchy inverted: min main ({min_main_sw}px) <= aux/axis ({ref_lower_sw}px).", fixed=False))

    return {"stroke_hierarchy_ok": hierarchy_ok, "arrow_ratio_ok": arrow_bad == 0}


def lint_svg_aesthetics(
    svg: str,
    *,
    theme: str = "light",
    auto_fix: bool = True,
) -> AestheticLintReport:
    """Scan an SVG string for 2D aesthetic quality defects and optionally auto-repair them."""
    raw = str(svg or "").strip()
    if not raw.startswith("<svg"):
        return AestheticLintReport(
            ok=False,
            svg=raw,
            issues=[AestheticIssue("svg_root", "error", "svg", "Input does not start with <svg>.", fixed=False)],
        )

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return AestheticLintReport(
            ok=False,
            svg=raw,
            issues=[AestheticIssue("svg_xml", "error", "svg", f"Malformed SVG XML: {exc}", fixed=False)],
        )

    issues: list[AestheticIssue] = []
    fixes: list[str] = []
    vb = _parse_viewbox(root)
    bg_rect = _find_canvas_bg_rect(root, vb)
    pmap = _parent_map(root)

    # Pass 1: Contrast & dual-theme hygiene
    contrast_m = _check_and_fix_contrast(root, bg_rect, theme, pmap, issues, fixes, auto_fix=auto_fix)

    # Pass 2: Stroke-width hierarchy & arrowhead size ratio
    stroke_m = _check_and_fix_strokes_and_arrows(root, bg_rect, pmap, issues, fixes, auto_fix=auto_fix)

    # Pass 3: Text-vs-text & text-vs-segment overlap avoidance
    segs, bboxes = _collect_geometry(root, bg_rect, pmap)
    post_ll, post_ls = _check_and_fix_overlaps(root, segs, vb, pmap, issues, fixes, auto_fix=auto_fix)

    # Pass 4: ViewBox OOB clipping & >= 5% safe margin check (runs AFTER label moves so moved labels stay inside!)
    vb_m = _check_and_fix_viewbox_margins(root, bg_rect, bboxes, pmap, issues, fixes, auto_fix=auto_fix)

    out_svg = ET.tostring(root, encoding="unicode")
    # Clean any accidental ns0 prefix from ElementTree
    if "ns0:" in out_svg:
        out_svg = out_svg.replace("xmlns:ns0=", "xmlns=").replace("<ns0:", "<").replace("</ns0:", "</")

    hard_unfixed = any((not iss.fixed) and iss.severity == "error" for iss in issues)
    metrics = {
        "label_label_overlaps": post_ll,
        "label_segment_overlaps": post_ls,
        **vb_m,
        **contrast_m,
        **stroke_m,
    }
    ok = (
        not hard_unfixed
        and post_ll == 0
        and vb_m["oob_elements"] == 0
        and vb_m["min_margin_ratio_x"] >= SAFE_MARGIN_RATIO - 1e-4
        and vb_m["min_margin_ratio_y"] >= SAFE_MARGIN_RATIO - 1e-4
        and contrast_m["contrast_failures"] == 0
        and stroke_m["stroke_hierarchy_ok"]
        and stroke_m["arrow_ratio_ok"]
    )
    return AestheticLintReport(ok=ok, svg=out_svg, issues=issues, fixes_applied=fixes, metrics=metrics)


__all__ = [
    "AestheticIssue",
    "AestheticLintReport",
    "MIN_TEXT_CONTRAST",
    "SAFE_MARGIN_RATIO",
    "contrast_ratio",
    "lint_svg_aesthetics",
    "parse_color_rgb",
    "relative_luminance",
]
