"""Pure-stdlib static warm-paper SVG compiler for ``lucern.geom.v1``.

Outputs self-contained dual-theme vector SVG using ``currentColor`` + semantic hex
palettes (0 ``var(--...)`` so it passes ``zero_css_var`` / ``diagrams_v2`` gates,
0 raw ``$``, 0 external URLs except W3C SVG ``xmlns``, 0 ``feTurbulence``, 0 label collisions).
"""

from __future__ import annotations

from collections.abc import Mapping
import html as html_lib
import math
import re
from typing import Any, Final

from .geom_expr import compile_safe_geom_expr
from .geom_solver import SolvedNode, SolvedScene, ViewportTransform, solve_scene
from .label_placer import DEFAULT_PADDING_PX, LabelItem, PlacedLabel, place_labels

_PALETTE_LIGHT: Final[dict[str, str]] = {
    "bg": "#f7f5f0",
    "surface": "#ffffff",
    "ink": "#1e1b18",
    "muted": "#6e665d",
    "border": "#e3ddd1",
    "border_bright": "#8a8175",
    "accent": "#a84b18",
    "info": "#2c6a9e",
    "ok": "#2a7b4f",
    "warn": "#9a5700",
    "risk": "#b83c32",
    "grid": "#e8e2d6",
}

_PALETTE_DARK: Final[dict[str, str]] = {
    "bg": "#161412",
    "surface": "#201d1a",
    "ink": "#efeae2",
    "muted": "#9e968c",
    "border": "#36312c",
    "border_bright": "#6e665c",
    "accent": "#e0834f",
    "info": "#6cb0e8",
    "ok": "#5cc288",
    "warn": "#e6b252",
    "risk": "#e87066",
    "grid": "#2c2824",
}

_SUB_CHAR_MAP: Final[dict[str, str]] = {
    "\u2080": "0", "\u2081": "1", "\u2082": "2", "\u2083": "3", "\u2084": "4",
    "\u2085": "5", "\u2086": "6", "\u2087": "7", "\u2088": "8", "\u2089": "9",
    "\u2099": "n", "\u2090": "a", "\u1d62": "i", "\u2c7c": "j", "\u2096": "k",
    "\u2098": "m", "\u209a": "p", "\u1d63": "r", "\u209c": "t", "\u2093": "x",
    "\u208b": "-", "\u208a": "+",
}
_SUP_CHAR_MAP: Final[dict[str, str]] = {
    "\u2070": "0", "\u00b9": "1", "\u00b2": "2", "\u00b3": "3", "\u2074": "4",
    "\u2075": "5", "\u2076": "6", "\u2077": "7", "\u2078": "8", "\u2079": "9",
    "\u207f": "n", "\u02e3": "x", "\u1d57": "t", "\u1d56": "p", "\u207b": "-", "\u207a": "+",
}
_SCRIPT_TOKEN_RE = re.compile(
    r"(\^\{[^{}]+\}|\^[A-Za-z0-9+\-]+|_\{[^{}]+\}|_[A-Za-z0-9\u4e00-\u9fff]+"
    r"|[\u2080-\u2089\u2099\u2090\u1d62\u2c7c\u2096\u2098\u209a\u1d63\u209c\u2093\u208b\u208a]+"
    r"|[\u2070\u00b9\u00b2\u00b3\u2074-\u2079\u207f\u02e3\u1d57\u1d56\u207b\u207a]+"
    r"|(?<![A-Za-z0-9])([A-Za-z]\d{1,2})(?![A-Za-z0-9]))"
)


def _esc(val: Any) -> str:
    return html_lib.escape(str(val), quote=True)


def _fmt(v: float) -> str:
    if not math.isfinite(v):
        return "0"
    r = round(v, 2)
    if abs(r) < 1e-9:
        return "0"
    if r == int(r):
        return str(int(r))
    return f"{r:.2f}".rstrip("0").rstrip(".")


def _format_math_tspans(text: str) -> str:
    """Format ``^``, ``_``, Unicode sub/superscripts, and ``x1`` tokens into SVG ``<tspan>``."""
    s = str(text or "").replace("$", "")
    parts = [p for p in _SCRIPT_TOKEN_RE.split(s) if p is not None and p != ""]
    if not parts:
        return _esc(s)
    # _SCRIPT_TOKEN_RE has an outer capture group and inner group for [A-Za-z]\d{1,2};
    # use finditer for exact non-overlapping tokenization.
    tokens: list[tuple[str, str]] = []
    pos = 0
    for m in _SCRIPT_TOKEN_RE.finditer(s):
        if m.start() > pos:
            tokens.append(("n", s[pos : m.start()]))
        tok = m.group(1)
        if m.group(2):
            tokens.append(("n", m.group(2)[0]))
            tokens.append(("sub", m.group(2)[1:]))
        elif tok.startswith("^"):
            body = tok[2:-1] if tok.startswith("^{") else tok[1:]
            tokens.append(("sup", body))
        elif tok.startswith("_"):
            body = tok[2:-1] if tok.startswith("_{") else tok[1:]
            tokens.append(("sub", body))
        elif tok[0] in _SUB_CHAR_MAP:
            tokens.append(("sub", "".join(_SUB_CHAR_MAP.get(c, c) for c in tok)))
        elif tok[0] in _SUP_CHAR_MAP:
            tokens.append(("sup", "".join(_SUP_CHAR_MAP.get(c, c) for c in tok)))
        else:
            tokens.append(("n", tok))
        pos = m.end()
    if pos < len(s):
        tokens.append(("n", s[pos:]))

    if all(k == "n" for k, _ in tokens):
        return _esc(s)

    out: list[str] = []
    pending_dy = 0.0
    for kind, body in tokens:
        if not body:
            continue
        if kind == "sup":
            target = -0.29
            dy_val = (target - pending_dy) / 0.72
            out.append(f'<tspan dy="{dy_val:.2f}em" font-size="0.72em">{_esc(body)}</tspan>')
            pending_dy = target
        elif kind == "sub":
            target = 0.20
            dy_val = (target - pending_dy) / 0.72
            out.append(f'<tspan dy="{dy_val:.2f}em" font-size="0.72em">{_esc(body)}</tspan>')
            pending_dy = target
        else:
            if abs(pending_dy) > 1e-6:
                out.append(f'<tspan dy="{-pending_dy:.2f}em">{_esc(body)}</tspan>')
                pending_dy = 0.0
            else:
                out.append(_esc(body))
    return "".join(out)


def _clip_segment_cs(
    x0: float, y0: float, x1: float, y1: float,
    xmin: float, ymin: float, xmax: float, ymax: float,
) -> tuple[float, float, float, float] | None:
    """Cohen-Sutherland exact line clipping inside ``[xmin, xmax] x [ymin, ymax]``."""
    INSIDE, LEFT, RIGHT, BOTTOM, TOP = 0, 1, 2, 4, 8

    def _code(x: float, y: float) -> int:
        c = INSIDE
        if x < xmin:
            c |= LEFT
        elif x > xmax:
            c |= RIGHT
        if y < ymin:
            c |= BOTTOM
        elif y > ymax:
            c |= TOP
        return c

    c0, c1 = _code(x0, y0), _code(x1, y1)
    for _ in range(16):
        if not (c0 | c1):
            return (x0, y0, x1, y1)
        if c0 & c1:
            return None
        cout = c0 if c0 else c1
        dx, dy = x1 - x0, y1 - y0
        if cout & TOP:
            x = x0 + dx * (ymax - y0) / dy if abs(dy) > 1e-12 else x0
            y = ymax
        elif cout & BOTTOM:
            x = x0 + dx * (ymin - y0) / dy if abs(dy) > 1e-12 else x0
            y = ymin
        elif cout & RIGHT:
            y = y0 + dy * (xmax - x0) / dx if abs(dx) > 1e-12 else y0
            x = xmax
        else:
            y = y0 + dy * (xmin - x0) / dx if abs(dx) > 1e-12 else y0
            x = xmin
        if cout == c0:
            x0, y0 = x, y
            c0 = _code(x0, y0)
        else:
            x1, y1 = x, y
            c1 = _code(x1, y1)
    return None


def _tone_hex(palette: Mapping[str, str], tone: Any, default: str = "ink") -> str:
    t = str(tone or default)
    return palette.get(t, palette[default])


def _nice_ticks(lo: float, hi: float, target: int = 7) -> list[float]:
    span = hi - lo
    if not math.isfinite(span) or span <= 0.0:
        return [0.0]
    raw_step = span / max(2, target)
    mag = 10.0 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    step = (1.0 if norm < 1.5 else 2.0 if norm < 3.5 else 5.0 if norm < 7.5 else 10.0) * mag
    first = math.ceil(lo / step) * step
    ticks: list[float] = []
    v = first
    while v <= hi + step * 1e-6 and len(ticks) < 32:
        ticks.append(0.0 if abs(v) < step * 1e-9 else round(v, 8))
        v += step
    return ticks


def _polyline_path(pts: list[tuple[float, float]]) -> str:
    if len(pts) < 2:
        return ""
    cmds = [f"M{_fmt(pts[0][0])},{_fmt(pts[0][1])}"]
    for x, y in pts[1:]:
        cmds.append(f"L{_fmt(x)},{_fmt(y)}")
    return " ".join(cmds)


def _outward_hint_for_point(
    nid: str,
    px: float,
    py: float,
    sol: SolvedScene,
    tf: ViewportTransform,
) -> tuple[float, float]:
    # Compute centroid of connected endpoints / polygons to point label outward
    adj_pts: list[tuple[float, float]] = []
    for sn in sol.nodes.values():
        if sn.state != "ok":
            continue
        if sn.kind == "polygon" and sn.pts:
            ppx = [tf.to_pixel(wx, wy) for wx, wy in sn.pts]
            for ax, ay in ppx:
                if math.hypot(ax - px, ay - py) < 2.0:
                    cx = sum(p[0] for p in ppx) / len(ppx)
                    cy = sum(p[1] for p in ppx) / len(ppx)
                    adj_pts.append((cx, cy))
                    break
    if adj_pts:
        mx = sum(p[0] for p in adj_pts) / len(adj_pts)
        my = sum(p[1] for p in adj_pts) / len(adj_pts)
        dx, dy = px - mx, py - my
        if math.hypot(dx, dy) > 1.0:
            return (dx, dy)
    return (0.0, -1.0)


def compile_scene_to_svg(
    scene: Mapping[str, Any],
    theme: str = "light",
    overrides: Mapping[str, Any] | None = None,
) -> str:
    """Compile a ``lucern.geom.v1`` scene into a self-contained static SVG string."""
    if str(scene.get("engine") or "") == "spatial3d":
        from .svg_spatial3d import compile_spatial3d_svg
        return compile_spatial3d_svg(scene, theme=theme, overrides=overrides)
    pal = _PALETTE_DARK if str(theme).strip().lower() == "dark" else _PALETTE_LIGHT
    sol = solve_scene(scene, overrides=overrides)
    tf = sol.transform
    vp = scene.get("viewport") or {}
    w, h = tf.width, tf.height
    pad = max(DEFAULT_PADDING_PX, tf.pad)
    display = scene.get("display") or {}
    hide_ticks = bool(display.get("hide_axes_ticks", False))
    show_grid = bool(vp.get("show_grid", False))
    show_axes = bool(vp.get("show_axes", False))

    xmin, xmax, ymin, ymax = tf.bounds
    clip_box = (0.0, 0.0, w, h)

    bg_els: list[str] = []
    shape_els: list[str] = []
    mark_els: list[str] = []
    point_els: list[str] = []
    segs_px: list[tuple[float, float, float, float]] = []
    geom_bboxes: list[tuple[float, float, float, float]] = []
    label_items: list[LabelItem] = []

    if show_grid:
        grid_lines: list[str] = []
        for tx in _nice_ticks(xmin, xmax, 8):
            gx, _ = tf.to_pixel(tx, 0.0)
            if 0.0 <= gx <= w:
                grid_lines.append(
                    f'<line x1="{_fmt(gx)}" y1="0" x2="{_fmt(gx)}" y2="{_fmt(h)}" '
                    f'stroke="{pal["grid"]}" stroke-width="1"/>'
                )
        for ty in _nice_ticks(ymin, ymax, 6):
            _, gy = tf.to_pixel(0.0, ty)
            if 0.0 <= gy <= h:
                grid_lines.append(
                    f'<line x1="0" y1="{_fmt(gy)}" x2="{_fmt(w)}" y2="{_fmt(gy)}" '
                    f'stroke="{pal["grid"]}" stroke-width="1"/>'
                )
        if grid_lines:
            bg_els.append(f'<g class="lk-grid">{"".join(grid_lines)}</g>')

    if show_axes:
        ox, oy = tf.to_pixel(0.0, 0.0)
        axis_lines: list[str] = []
        if 0.0 <= oy <= h:
            axis_lines.append(
                f'<line x1="8" y1="{_fmt(oy)}" x2="{_fmt(w - 8)}" y2="{_fmt(oy)}" '
                f'stroke="{pal["border_bright"]}" stroke-width="1.2"/>'
            )
            if not hide_ticks:
                for tx in _nice_ticks(xmin, xmax, 7):
                    if abs(tx) < 1e-9:
                        continue
                    gx, _ = tf.to_pixel(tx, 0.0)
                    if 16.0 <= gx <= w - 16.0:
                        axis_lines.append(
                            f'<line x1="{_fmt(gx)}" y1="{_fmt(oy - 3)}" x2="{_fmt(gx)}" y2="{_fmt(oy + 3)}" '
                            f'stroke="{pal["border_bright"]}" stroke-width="1.2"/>'
                        )
        if 0.0 <= ox <= w:
            axis_lines.append(
                f'<line x1="{_fmt(ox)}" y1="8" x2="{_fmt(ox)}" y2="{_fmt(h - 8)}" '
                f'stroke="{pal["border_bright"]}" stroke-width="1.2"/>'
            )
            if not hide_ticks:
                for ty in _nice_ticks(ymin, ymax, 5):
                    if abs(ty) < 1e-9:
                        continue
                    _, gy = tf.to_pixel(0.0, ty)
                    if 16.0 <= gy <= h - 16.0:
                        axis_lines.append(
                            f'<line x1="{_fmt(ox - 3)}" y1="{_fmt(gy)}" x2="{_fmt(ox + 3)}" y2="{_fmt(gy)}" '
                            f'stroke="{pal["border_bright"]}" stroke-width="1.2"/>'
                        )
        if axis_lines:
            bg_els.append(f'<g class="lk-axes">{"".join(axis_lines)}</g>')

    node_specs = {str(n["id"]): n for n in (scene.get("nodes") or [])}

    for nid in sol.order:
        n = node_specs[nid]
        sn: SolvedNode = sol.nodes[nid]
        if sn.state != "ok" or n.get("hidden"):
            continue
        color = _tone_hex(pal, n.get("tone"), "ink")
        sw = float(n.get("stroke_w", 2.0))
        dash_attr = ' stroke-dasharray="5 4"' if n.get("dashed") else ""
        fa = float(n.get("fill_alpha", 0.0))

        if sn.kind == "polygon" and len(sn.pts) >= 3:
            ppts = [tf.to_pixel(wx, wy) for wx, wy in sn.pts]
            pts_attr = " ".join(f"{_fmt(px)},{_fmt(py)}" for px, py in ppts)
            fill_attr = f'fill="{color}" fill-opacity="{_fmt(fa)}"' if fa > 0.0 else 'fill="none"'
            shape_els.append(
                f'<polygon points="{pts_attr}" {fill_attr} stroke="{color}" stroke-width="{_fmt(sw)}"{dash_attr}/>'
            )
            for i in range(len(ppts)):
                a, b = ppts[i], ppts[(i + 1) % len(ppts)]
                segs_px.append((a[0], a[1], b[0], b[1]))
            geom_bboxes.append((min(p[0] for p in ppts), min(p[1] for p in ppts), max(p[0] for p in ppts), max(p[1] for p in ppts)))

        elif sn.kind == "circle":
            cx, cy = tf.to_pixel(sn.x, sn.y)
            rpx = sn.r * tf.scale_x
            fill_attr = f'fill="{color}" fill-opacity="{_fmt(fa)}"' if fa > 0.0 else 'fill="none"'
            shape_els.append(
                f'<circle cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(rpx)}" '
                f'{fill_attr} stroke="{color}" stroke-width="{_fmt(sw)}"{dash_attr}/>'
            )
            geom_bboxes.append((cx - rpx, cy - rpx, cx + rpx, cy + rpx))
            for k in range(8):
                a1 = k * (math.pi / 4.0)
                a2 = (k + 1) * (math.pi / 4.0)
                segs_px.append((cx + rpx * math.cos(a1), cy + rpx * math.sin(a1), cx + rpx * math.cos(a2), cy + rpx * math.sin(a2)))

        elif sn.kind in ("arc", "sector") and len(sn.pts) == 2:
            cx, cy = tf.to_pixel(sn.x, sn.y)
            ax, ay = tf.to_pixel(*sn.pts[0])
            bx, by = tf.to_pixel(*sn.pts[1])
            rpx = sn.r * tf.scale_x
            ang_a = math.atan2(ay - cy, ax - cx)
            ang_b = math.atan2(by - cy, bx - cx)
            ccw = bool(sn.extra.get("ccw", True))
            sweep = 0 if ccw else 1
            diff = (ang_a - ang_b) % (2.0 * math.pi) if ccw else (ang_b - ang_a) % (2.0 * math.pi)
            large_arc = 1 if diff > math.pi else 0
            if sn.kind == "sector":
                d = (
                    f"M{_fmt(cx)},{_fmt(cy)} L{_fmt(ax)},{_fmt(ay)} "
                    f"A{_fmt(rpx)},{_fmt(rpx)} 0 {large_arc} {sweep} {_fmt(bx)},{_fmt(by)} Z"
                )
                fill_attr = f'fill="{color}" fill-opacity="{_fmt(fa if fa > 0.0 else 0.18)}"'
            else:
                d = f"M{_fmt(ax)},{_fmt(ay)} A{_fmt(rpx)},{_fmt(rpx)} 0 {large_arc} {sweep} {_fmt(bx)},{_fmt(by)}"
                fill_attr = 'fill="none"'
            shape_els.append(
                f'<path d="{d}" {fill_attr} stroke="{color}" stroke-width="{_fmt(sw)}"{dash_attr}/>'
            )

        elif sn.kind in ("segment", "ray", "line"):
            p1 = tf.to_pixel(sn.x, sn.y)
            p2 = tf.to_pixel(sn.x2, sn.y2)
            if sn.kind == "segment":
                clipped = (p1[0], p1[1], p2[0], p2[1])
            else:
                dx, dy = p2[0] - p1[0], p2[1] - p1[1]
                norm = math.hypot(dx, dy)
                if norm < 1e-9:
                    continue
                ux, uy = dx / norm, dy / norm
                ext = max(w, h) * 2.0
                sx, sy = (p1[0], p1[1]) if sn.kind == "ray" else (p1[0] - ext * ux, p1[1] - ext * uy)
                ex, ey = p1[0] + ext * ux, p1[1] + ext * uy
                clipped = _clip_segment_cs(sx, sy, ex, ey, *clip_box)
            if clipped is not None:
                x1, y1, x2, y2 = clipped
                shape_els.append(
                    f'<line x1="{_fmt(x1)}" y1="{_fmt(y1)}" x2="{_fmt(x2)}" y2="{_fmt(y2)}" '
                    f'stroke="{color}" stroke-width="{_fmt(sw)}" stroke-linecap="round"{dash_attr}/>'
                )
                segs_px.append((x1, y1, x2, y2))
                geom_bboxes.append((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))

        elif sn.kind == "locus" and len(sn.pts) >= 2:
            ppts = [tf.to_pixel(wx, wy) for wx, wy in sn.pts]
            d = _polyline_path(ppts)
            shape_els.append(
                f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{_fmt(sw)}" '
                f'stroke-dasharray="4 3"/>'
            )

        elif sn.kind == "analytic":
            if sn.op == "riemann_sum" and sn.rects:
                for rx, ry, rw, rh in sn.rects:
                    p0 = tf.to_pixel(rx, ry + rh)
                    p1 = tf.to_pixel(rx + rw, ry)
                    shape_els.append(
                        f'<rect x="{_fmt(min(p0[0], p1[0]))}" y="{_fmt(min(p0[1], p1[1]))}" '
                        f'width="{_fmt(abs(p1[0] - p0[0]))}" height="{_fmt(abs(p1[1] - p0[1]))}" '
                        f'fill="{color}" fill-opacity="{_fmt(fa if fa > 0 else 0.22)}" '
                        f'stroke="{color}" stroke-width="1.2"/>'
                    )
            if sn.op == "area_between" and len(sn.pts) >= 3:
                ppts = [tf.to_pixel(wx, wy) for wx, wy in sn.pts]
                pts_attr = " ".join(f"{_fmt(px)},{_fmt(py)}" for px, py in ppts)
                shape_els.append(
                    f'<polygon points="{pts_attr}" fill="{color}" fill-opacity="{_fmt(fa if fa > 0 else 0.22)}" stroke="none"/>'
                )
            if sn.op == "dist_bar_balance" and sn.bars:
                xs_b = [b[0] for b in sn.bars]
                bw_world = 0.55 * min((xs_b[i + 1] - xs_b[i] for i in range(len(xs_b) - 1)), default=0.8)
                for xv, yv in sn.bars:
                    p0 = tf.to_pixel(xv - bw_world * 0.5, max(0.0, yv))
                    p1 = tf.to_pixel(xv + bw_world * 0.5, min(0.0, yv))
                    rw = max(4.0, abs(p1[0] - p0[0]))
                    rh = max(1.0, abs(p1[1] - p0[1]))
                    shape_els.append(
                        f'<rect x="{_fmt(min(p0[0], p1[0]))}" y="{_fmt(min(p0[1], p1[1]))}" '
                        f'width="{_fmt(rw)}" height="{_fmt(rh)}" '
                        f'fill="{color}" fill-opacity="0.72" stroke="{color}" stroke-width="1.2"/>'
                    )
                if sn.extra.get("show_fulcrum"):
                    fx, fy = tf.to_pixel(sn.value, 0.0)
                    shape_els.append(
                        f'<polygon points="{_fmt(fx)},{_fmt(fy + 1)} {_fmt(fx - 7)},{_fmt(fy + 13)} {_fmt(fx + 7)},{_fmt(fy + 13)}" '
                        f'fill="{pal["accent"]}" stroke="{pal["ink"]}" stroke-width="1"/>'
                    )
            if sn.op == "conic_focus_directrix":
                dseg = sn.extra.get("directrix")
                if isinstance(dseg, tuple) and len(dseg) == 4:
                    dp1 = tf.to_pixel(dseg[0], dseg[1])
                    dp2 = tf.to_pixel(dseg[2], dseg[3])
                    cl = _clip_segment_cs(dp1[0], dp1[1], dp2[0], dp2[1], *clip_box)
                    if cl:
                        shape_els.append(
                            f'<line x1="{_fmt(cl[0])}" y1="{_fmt(cl[1])}" x2="{_fmt(cl[2])}" y2="{_fmt(cl[3])}" '
                            f'stroke="{pal["muted"]}" stroke-width="1.4" stroke-dasharray="5 4"/>'
                        )
                for aseg in sn.extra.get("asymptotes") or []:
                    if len(aseg) == 2:
                        ap1, ap2 = tf.to_pixel(*aseg[0]), tf.to_pixel(*aseg[1])
                        cl = _clip_segment_cs(ap1[0], ap1[1], ap2[0], ap2[1], *clip_box)
                        if cl:
                            shape_els.append(
                                f'<line x1="{_fmt(cl[0])}" y1="{_fmt(cl[1])}" x2="{_fmt(cl[2])}" y2="{_fmt(cl[3])}" '
                                f'stroke="{pal["muted"]}" stroke-width="1.2" stroke-dasharray="3 3"/>'
                            )
            batch_cmds: list[str] = []
            for poly in sn.polylines:
                if len(poly) < 2:
                    continue
                clipped_seg_pts: list[tuple[float, float]] = []
                for idx in range(len(poly) - 1):
                    p1 = tf.to_pixel(*poly[idx])
                    p2 = tf.to_pixel(*poly[idx + 1])
                    cl = _clip_segment_cs(p1[0], p1[1], p2[0], p2[1], *clip_box)
                    if cl is None:
                        if len(clipped_seg_pts) >= 2:
                            batch_cmds.append(_polyline_path(clipped_seg_pts))
                        clipped_seg_pts = []
                    else:
                        if not clipped_seg_pts:
                            clipped_seg_pts.append((cl[0], cl[1]))
                        clipped_seg_pts.append((cl[2], cl[3]))
                        segs_px.append((cl[0], cl[1], cl[2], cl[3]))
                if len(clipped_seg_pts) >= 2:
                    batch_cmds.append(_polyline_path(clipped_seg_pts))
            for branch_d in batch_cmds:
                shape_els.append(
                    f'<path d="{branch_d}" fill="none" stroke="{color}" stroke-width="{_fmt(sw)}"{dash_attr}/>'
                )

        elif sn.kind == "point":
            px, py = tf.to_pixel(sn.x, sn.y)
            point_els.append(
                f'<circle cx="{_fmt(px)}" cy="{_fmt(py)}" r="4" fill="{color}" '
                f'stroke="{pal["surface"]}" stroke-width="1.5"/>'
            )
            geom_bboxes.append((px - 4.0, py - 4.0, px + 4.0, py + 4.0))
            if n.get("label"):
                odx, ody = _outward_hint_for_point(nid, px, py, sol, tf)
                label_items.append(
                    LabelItem(
                        id=nid,
                        text=str(n["label"]),
                        anchor_x=px,
                        anchor_y=py,
                        outward_dx=odx,
                        outward_dy=ody,
                        font_size=13.0,
                        tone=str(n.get("tone") or "ink"),
                        byrne_ref=str(n.get("byrne_ref") or ""),
                    )
                )

    # Geometric marks (inward right-angle squares, angle arcs, equal-length ticks, parallel arrows, measure_seg)
    for m in scene.get("marks") or []:
        mk = str(m.get("kind"))
        m_color = _tone_hex(pal, m.get("tone"), "muted")
        if mk in ("right_angle", "angle_arc"):
            pa = sol.nodes.get(str(m.get("a")))
            pv = sol.nodes.get(str(m.get("vertex")))
            pc = sol.nodes.get(str(m.get("c")))
            if not (pa and pv and pc and pa.state == "ok" and pv.state == "ok" and pc.state == "ok"):
                continue
            vax, vay = tf.to_pixel(pa.x, pa.y)
            vx, vy = tf.to_pixel(pv.x, pv.y)
            vcx, vcy = tf.to_pixel(pc.x, pc.y)
            u1x, u1y = vax - vx, vay - vy
            u2x, u2y = vcx - vx, vcy - vy
            n1, n2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
            if n1 < 1e-6 or n2 < 1e-6:
                continue
            u1x, u1y = u1x / n1, u1y / n1
            u2x, u2y = u2x / n2, u2y / n2
            if mk == "right_angle":
                sz = float(m.get("size_px", 10.0))
                p1x, p1y = vx + sz * u1x, vy + sz * u1y
                p2x, p2y = p1x + sz * u2x, p1y + sz * u2y
                p3x, p3y = vx + sz * u2x, vy + sz * u2y
                mark_els.append(
                    f'<path d="M{_fmt(p1x)},{_fmt(p1y)} L{_fmt(p2x)},{_fmt(p2y)} L{_fmt(p3x)},{_fmt(p3y)}" '
                    f'fill="none" stroke="{m_color}" stroke-width="1.3"/>'
                )
            else:
                arcs = int(m.get("arcs", 1))
                ang1 = math.atan2(u1y, u1x)
                ang2 = math.atan2(u2y, u2x)
                diff = (ang2 - ang1) % (2.0 * math.pi)
                sweep = 1 if diff <= math.pi else 0
                for k in range(arcs):
                    rk = 16.0 + k * 3.0
                    ax, ay = vx + rk * u1x, vy + rk * u1y
                    bx, by = vx + rk * u2x, vy + rk * u2y
                    mark_els.append(
                        f'<path d="M{_fmt(ax)},{_fmt(ay)} A{_fmt(rk)},{_fmt(rk)} 0 0 {sweep} {_fmt(bx)},{_fmt(by)}" '
                        f'fill="none" stroke="{m_color}" stroke-width="1.3"/>'
                    )
        elif mk in ("tick", "parallel_arrow", "measure_seg"):
            pa = sol.nodes.get(str(m.get("a")))
            pb = sol.nodes.get(str(m.get("b")))
            if not (pa and pb and pa.state == "ok" and pb.state == "ok"):
                continue
            ax, ay = tf.to_pixel(pa.x, pa.y)
            bx, by = tf.to_pixel(pb.x, pb.y)
            mx, my = 0.5 * (ax + bx), 0.5 * (ay + by)
            dx, dy = bx - ax, by - ay
            ln = math.hypot(dx, dy)
            if ln < 1e-6:
                continue
            tx, ty = dx / ln, dy / ln
            nx, ny = -ty, tx
            if mk == "tick":
                cnt = int(m.get("count", 1))
                for k in range(cnt):
                    off = (k - 0.5 * (cnt - 1)) * 4.5
                    cx, cy = mx + off * tx, my + off * ty
                    mark_els.append(
                        f'<line x1="{_fmt(cx - 4.5 * nx)}" y1="{_fmt(cy - 4.5 * ny)}" '
                        f'x2="{_fmt(cx + 4.5 * nx)}" y2="{_fmt(cy + 4.5 * ny)}" '
                        f'stroke="{m_color}" stroke-width="1.5"/>'
                    )
            elif mk == "parallel_arrow":
                cnt = int(m.get("count", 1))
                for k in range(cnt):
                    off = (k - 0.5 * (cnt - 1)) * 6.0
                    cx, cy = mx + off * tx, my + off * ty
                    p1x, p1y = cx - 4.5 * tx + 4.0 * nx, cy - 4.5 * ty + 4.0 * ny
                    p2x, p2y = cx + 3.0 * tx, cy + 3.0 * ty
                    p3x, p3y = cx - 4.5 * tx - 4.0 * nx, cy - 4.5 * ty - 4.0 * ny
                    mark_els.append(
                        f'<path d="M{_fmt(p1x)},{_fmt(p1y)} L{_fmt(p2x)},{_fmt(p2y)} L{_fmt(p3x)},{_fmt(p3y)}" '
                        f'fill="none" stroke="{m_color}" stroke-width="1.5"/>'
                    )
            else:
                val = compile_safe_geom_expr(str(m["value_expr"]))(sol.env)
                if math.isfinite(val):
                    prec = int(m.get("precision", 1))
                    lbl_txt = f"{m.get('prefix', '')}{val:.{prec}f}{m.get('unit', '')}"
                    label_items.append(
                        LabelItem(
                            id=f"mark_{m.get('id', 'm')}",
                            text=lbl_txt,
                            anchor_x=mx,
                            anchor_y=my,
                            outward_dx=nx,
                            outward_dy=ny,
                            font_size=12.0,
                            tone=str(m.get("tone") or "muted"),
                        )
                    )

    placed = place_labels(label_items, segs_px, w, h, padding_px=pad, geom_bboxes=geom_bboxes)
    vx, vy, vbw, vbh = placed.view_box

    label_els: list[str] = []
    for lbl in placed.labels:
        l_color = _tone_hex(pal, lbl.tone, "ink")
        if lbl.leader_line is not None:
            lx1, ly1, lx2, ly2 = lbl.leader_line
            label_els.append(
                f'<line x1="{_fmt(lx1)}" y1="{_fmt(ly1)}" x2="{_fmt(lx2)}" y2="{_fmt(ly2)}" '
                f'stroke="{pal["border_bright"]}" stroke-width="1" stroke-dasharray="3 2"/>'
            )
        ty = lbl.y + lbl.height * 0.72
        label_els.append(
            f'<text x="{_fmt(lbl.cx)}" y="{_fmt(ty)}" text-anchor="middle" '
            f'font-size="{_fmt(lbl.font_size)}" font-weight="600" fill="{l_color}" '
            f'stroke="{pal["surface"]}" stroke-width="3.5" stroke-linejoin="round" paint-order="stroke">'
            f'{_format_math_tspans(lbl.text)}</text>'
        )

    bg_rect = (
        f'<rect x="{_fmt(vx)}" y="{_fmt(vy)}" width="{_fmt(vbw)}" height="{_fmt(vbh)}" '
        f'fill="{pal["surface"]}" rx="8"/>'
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" class="ve-svg" data-lucern-theme="semantic-hex-v1" '
        f'viewBox="{_fmt(vx)} {_fmt(vy)} {_fmt(vbw)} {_fmt(vbh)}" '
        f'style="color:{pal["ink"]};background:{pal["bg"]};font-family:system-ui,-apple-system,sans-serif;font-variant-numeric:lining-nums tabular-nums">',
        bg_rect,
        *bg_els,
        *shape_els,
        *mark_els,
        *point_els,
        *label_els,
        "</svg>",
    ]
    return "".join(parts)


__all__ = ["compile_scene_to_svg"]
