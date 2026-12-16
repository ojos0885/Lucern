"""Pure-stdlib textbook-grade physics vector primitives for Lucern v1.3.0.

Provides six self-contained, dual-theme (Warm Paper / Night Study) SVG vector
primitives with exact physics math, collision-free label placement, interactive
element metadata (``data-elem-*``, ``data-aux``, ``data-params-json``), and
self-contained HTML host rendering:
1. ``inclined_plane`` — inclined plane FBD with gravity decomposition & angle arcs
2. ``pulley_rope`` — Atwood / table / incline pulley-rope tension systems
3. ``spring_oscillator`` — horizontal / vertical SHM spring oscillator
4. ``basic_circuit`` — DC series/parallel, RC, and RLC circuit schematics
5. ``em_field`` — uniform magnetic (cross/dot lattice + cyclotron arc) & electric fields
6. ``optics_lens`` — biconvex/biconcave thin-lens ray tracing & Snell refraction
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import html as html_lib
import json
import math
from typing import Any, Final

from .label_placer import LabelItem, place_labels
from .svg_compiler import _format_math_tspans

PHYSICS_PRIMITIVE_IDS: Final[tuple[str, ...]] = (
    "inclined_plane",
    "pulley_rope",
    "spring_oscillator",
    "basic_circuit",
    "em_field",
    "optics_lens",
)

_PALETTE_LIGHT: Final[dict[str, str]] = {
    "bg": "#f7f5f0",
    "surface": "#ffffff",
    "ink": "#1e1b18",
    "muted": "#5c544c",
    "border": "#dfd8cb",
    "border_bright": "#766e64",
    "accent": "#a84b18",
    "info": "#255e8f",
    "ok": "#236b44",
    "warn": "#8c4f00",
    "risk": "#ad342a",
    "grid": "#e8e2d6",
}

_PALETTE_DARK: Final[dict[str, str]] = {
    "bg": "#161412",
    "surface": "#201d1a",
    "ink": "#efeae2",
    "muted": "#aba398",
    "border": "#36312c",
    "border_bright": "#7a7166",
    "accent": "#e0834f",
    "info": "#6cb0e8",
    "ok": "#5cc288",
    "warn": "#e6b252",
    "risk": "#e87066",
    "grid": "#2c2824",
}

PHYSICS_PRIMITIVE_SPECS: Final[dict[str, dict[str, Any]]] = {
    "inclined_plane": {
        "id": "inclined_plane",
        "title_zh": "斜面滑块受力分解图",
        "title_en": "Inclined Plane Free-Body Diagram",
        "defaults": {"theta_deg": 30.0, "m": 2.0, "g": 9.8, "mu": 0.25, "applied_f": 0.0},
    },
    "pulley_rope": {
        "id": "pulley_rope",
        "title_zh": "滑轮绳系受力与运动图",
        "title_en": "Pulley-Rope System Diagram",
        "defaults": {"mode": "atwood", "m1": 2.0, "m2": 3.5, "g": 9.8, "mu": 0.0, "theta_deg": 30.0},
    },
    "spring_oscillator": {
        "id": "spring_oscillator",
        "title_zh": "简谐弹簧振子受力与位移图",
        "title_en": "Simple Harmonic Spring Oscillator",
        "defaults": {"orientation": "horizontal", "k": 40.0, "m": 1.0, "amplitude": 0.12, "x": 0.075},
    },
    "basic_circuit": {
        "id": "basic_circuit",
        "title_zh": "基础电路原理图",
        "title_en": "Basic Circuit Schematic",
        "defaults": {
            "topology": "rlc_series",
            "emf": 12.0,
            "r_internal": 0.5,
            "R": 10.0,
            "R2": 20.0,
            "L_mH": 50.0,
            "C_uF": 100.0,
            "freq_Hz": 50.0,
            "switch_closed": True,
        },
    },
    "em_field": {
        "id": "em_field",
        "title_zh": "均匀电磁场与带电粒子轨迹",
        "title_en": "Uniform E/B Field & Particle Trajectory",
        "defaults": {
            "mode": "magnetic_cyclotron",
            "field_dir": "in",
            "q": 1.0,
            "m": 1.0,
            "v0": 3.0,
            "B": 1.5,
            "E": 2.0,
            "deflect_deg": 180.0,
        },
    },
    "optics_lens": {
        "id": "optics_lens",
        "title_zh": "光学透镜成像与光线折射图",
        "title_en": "Optical Lens & Ray Refraction Diagram",
        "defaults": {
            "mode": "convex_lens",
            "f": 2.0,
            "u": 3.6,
            "h_obj": 1.3,
            "n1": 1.0,
            "n2": 1.5,
            "theta1_deg": 45.0,
        },
    },
}


def _pal(theme: str) -> dict[str, str]:
    return _PALETTE_DARK if str(theme).strip().lower() == "dark" else _PALETTE_LIGHT


def _fmt(v: float) -> str:
    if not math.isfinite(v):
        return "0"
    r = round(v, 2)
    if abs(r) < 1e-9:
        return "0"
    return str(int(r)) if r == int(r) else f"{r:.2f}".rstrip("0").rstrip(".")


def _esc(val: Any) -> str:
    return html_lib.escape(str(val or "").replace("$", ""), quote=True)


def _num(params: Mapping[str, Any], key: str, default: float) -> float:
    raw = params.get(key, default)
    if isinstance(raw, bool):
        return default
    try:
        v = float(raw)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _elem_attrs(
    eid: str,
    label: str,
    value: str,
    relation: str,
    *,
    rel_group: str = "",
    aux: bool = False,
) -> str:
    parts = [
        f'data-elem-id="{_esc(eid)}"',
        f'data-elem-label="{_esc(label)}"',
        f'data-elem-value="{_esc(value)}"',
        f'data-elem-relation="{_esc(relation)}"',
    ]
    if rel_group:
        parts.append(f'data-rel-group="{_esc(rel_group)}"')
    if aux:
        parts.append('data-aux="true"')
    return " " + " ".join(parts)


def _arrow_head(x1: float, y1: float, x2: float, y2: float, color: str, sz: float = 9.5, extra: str = "") -> str:
    dx, dy = x2 - x1, y2 - y1
    ln = math.hypot(dx, dy)
    if ln < 2.0:
        return ""
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    bx, by = x2 - sz * ux, y2 - sz * uy
    p1x, p1y = bx + 0.40 * sz * nx, by + 0.40 * sz * ny
    p2x, p2y = bx - 0.40 * sz * nx, by - 0.40 * sz * ny
    return (
        f'<polygon data-role="arrowhead" points="{_fmt(x2)},{_fmt(y2)} '
        f'{_fmt(p1x)},{_fmt(p1y)} {_fmt(p2x)},{_fmt(p2y)}" fill="{color}"{extra}/>'
    )


def _vector_arrow(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: str,
    *,
    stroke_w: float = 2.4,
    dashed: bool = False,
    head_sz: float = 9.5,
    extra: str = "",
) -> str:
    dx, dy = x2 - x1, y2 - y1
    ln = math.hypot(dx, dy)
    if ln < 3.0:
        return ""
    ux, uy = dx / ln, dy / ln
    sx2, sy2 = x2 - min(head_sz * 0.72, ln * 0.4) * ux, y2 - min(head_sz * 0.72, ln * 0.4) * uy
    dash = ' stroke-dasharray="5 4"' if dashed else ""
    line = (
        f'<line x1="{_fmt(x1)}" y1="{_fmt(y1)}" x2="{_fmt(sx2)}" y2="{_fmt(sy2)}" '
        f'stroke="{color}" stroke-width="{_fmt(stroke_w)}" stroke-linecap="round"{dash}{extra}/>'
    )
    return line + _arrow_head(x1, y1, x2, y2, color, sz=head_sz, extra=extra)


def _mid_arrow(x1: float, y1: float, x2: float, y2: float, color: str, t: float = 0.52, sz: float = 8.0, extra: str = "") -> str:
    mx = x1 + t * (x2 - x1)
    my = y1 + t * (y2 - y1)
    return _arrow_head(x1, y1, mx, my, color, sz=sz, extra=extra)


def _hatch_line(x1: float, y1: float, x2: float, y2: float, color: str, *, spacing: float = 12.0, tick_len: float = 9.0, side: float = 1.0) -> str:
    dx, dy = x2 - x1, y2 - y1
    ln = math.hypot(dx, dy)
    if ln < 4.0:
        return ""
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy * side, ux * side
    out = [f'<line x1="{_fmt(x1)}" y1="{_fmt(y1)}" x2="{_fmt(x2)}" y2="{_fmt(y2)}" stroke="{color}" stroke-width="1.6"/>']
    steps = max(2, int(ln / spacing))
    for i in range(steps + 1):
        px = x1 + (i / steps) * dx
        py = y1 + (i / steps) * dy
        tx = px + tick_len * (0.55 * nx - 0.65 * ux)
        ty = py + tick_len * (0.55 * ny - 0.65 * uy)
        out.append(f'<line x1="{_fmt(px)}" y1="{_fmt(py)}" x2="{_fmt(tx)}" y2="{_fmt(ty)}" stroke="{color}" stroke-width="1.0" opacity="0.65"/>')
    return "".join(out)


def _angle_arc_svg(
    vx: float,
    vy: float,
    a_deg: float,
    b_deg: float,
    radius: float,
    color: str,
    *,
    stroke_w: float = 1.5,
    extra: str = "",
) -> tuple[str, tuple[float, float]]:
    """Draw shortest circular arc in SVG pixel coordinates (y-down) from angle a_deg to b_deg."""
    a = math.radians(a_deg)
    b = math.radians(b_deg)
    diff = (b - a + math.pi) % (2.0 * math.pi) - math.pi
    b_adj = a + diff
    x1, y1 = vx + radius * math.cos(a), vy + radius * math.sin(a)
    x2, y2 = vx + radius * math.cos(b_adj), vy + radius * math.sin(b_adj)
    sweep = 1 if diff >= 0.0 else 0
    large = 1 if abs(diff) > math.pi else 0
    mid = a + 0.5 * diff
    lx, ly = vx + (radius + 14.0) * math.cos(mid), vy + (radius + 14.0) * math.sin(mid)
    el = (
        f'<path d="M{_fmt(x1)},{_fmt(y1)} A{_fmt(radius)},{_fmt(radius)} 0 {large} {sweep} {_fmt(x2)},{_fmt(y2)}" '
        f'fill="none" stroke="{color}" stroke-width="{_fmt(stroke_w)}"{extra}/>'
    )
    return el, (lx, ly)


def _right_angle_mark(vx: float, vy: float, ux1: float, uy1: float, ux2: float, uy2: float, color: str, sz: float = 10.0, extra: str = "") -> str:
    p1x, p1y = vx + sz * ux1, vy + sz * uy1
    p2x, p2y = p1x + sz * ux2, p1y + sz * uy2
    p3x, p3y = vx + sz * ux2, vy + sz * uy2
    return (
        f'<path d="M{_fmt(p1x)},{_fmt(p1y)} L{_fmt(p2x)},{_fmt(p2y)} L{_fmt(p3x)},{_fmt(p3y)}" '
        f'fill="none" stroke="{color}" stroke-width="1.35"{extra}/>'
    )


def _spring_path(x1: float, y1: float, x2: float, y2: float, coils: int = 9, amp: float = 13.0) -> str:
    dx, dy = x2 - x1, y2 - y1
    ln = math.hypot(dx, dy)
    if ln < 24.0:
        return f"M{_fmt(x1)},{_fmt(y1)} L{_fmt(x2)},{_fmt(y2)}"
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    lead = min(22.0, ln * 0.14)
    body = ln - 2.0 * lead
    pts: list[tuple[float, float]] = [(x1, y1), (x1 + lead * ux, y1 + lead * uy)]
    n_peaks = max(4, coils * 2)
    for k in range(n_peaks):
        frac = (k + 0.5) / n_peaks
        s = lead + frac * body
        sign = 1.0 if (k % 2 == 0) else -1.0
        pts.append((x1 + s * ux + sign * amp * nx, y1 + s * uy + sign * amp * ny))
    pts.append((x2 - lead * ux, y2 - lead * uy))
    pts.append((x2, y2))
    return f"M{_fmt(pts[0][0])},{_fmt(pts[0][1])} " + " ".join(f"L{_fmt(px)},{_fmt(py)}" for px, py in pts[1:])


def _finalize_svg(
    width: float,
    height: float,
    pal: Mapping[str, str],
    layers: Sequence[str],
    labels: Sequence[LabelItem],
    segs_px: Sequence[tuple[float, float, float, float]],
    geom_bboxes: Sequence[tuple[float, float, float, float]],
    *,
    primitive: str,
    params_meta: Sequence[dict[str, Any]] = (),
    static_texts: Sequence[str] = (),
    label_elem_attrs: Mapping[str, str] | None = None,
) -> str:
    pad = max(38.0, 0.065 * min(width, height))
    placed = place_labels(labels, segs_px, width, height, padding_px=pad, geom_bboxes=geom_bboxes)
    vx, vy, vbw, vbh = placed.view_box

    label_els: list[str] = []
    for lbl in placed.labels:
        lc = pal.get(lbl.tone, pal["ink"])
        if lbl.leader_line is not None:
            lx1, ly1, lx2, ly2 = lbl.leader_line
            label_els.append(
                f'<line x1="{_fmt(lx1)}" y1="{_fmt(ly1)}" x2="{_fmt(lx2)}" y2="{_fmt(ly2)}" '
                f'stroke="{pal["border_bright"]}" stroke-width="1" stroke-dasharray="3 2" data-role="leader"/>'
            )
        ty = lbl.y + lbl.height * 0.72
        extra_e = (label_elem_attrs or {}).get(lbl.id, "")
        label_els.append(
            f'<text x="{_fmt(lbl.cx)}" y="{_fmt(ty)}" text-anchor="middle" '
            f'font-size="{_fmt(max(12.0, lbl.font_size))}" font-weight="600" fill="{lc}" '
            f'stroke="{pal["surface"]}" stroke-width="3.6" stroke-linejoin="round" paint-order="stroke"{extra_e}>'
            f'{_format_math_tspans(lbl.text)}</text>'
        )

    bg_rect = (
        f'<rect x="{_fmt(vx)}" y="{_fmt(vy)}" width="{_fmt(vbw)}" height="{_fmt(vbh)}" '
        f'fill="{pal["surface"]}" rx="8" data-role="canvas-bg"/>'
    )
    params_attr = ""
    if params_meta:
        pjson = json.dumps(list(params_meta), ensure_ascii=False, separators=(",", ":"))
        params_attr = f' data-params-json="{_esc(pjson)}"'

    return "".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" class="ve-svg" '
        f'data-lucern-theme="semantic-hex-v1" data-engine="physics" data-primitive="{_esc(primitive)}"'
        f'{params_attr} '
        f'viewBox="{_fmt(vx)} {_fmt(vy)} {_fmt(vbw)} {_fmt(vbh)}" '
        f'style="color:{pal["ink"]};background:{pal["bg"]};font-family:system-ui,-apple-system,sans-serif;'
        f'font-variant-numeric:lining-nums tabular-nums">',
        bg_rect,
        *layers,
        *static_texts,
        *label_els,
        "</svg>",
    ])


# ── 1. Inclined Plane FBD ────────────────────────────────────────────────────


def render_inclined_plane_fbd(
    params: Mapping[str, Any] | None = None,
    *,
    theme: str = "light",
    lang: str = "zh",
    title: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Render inclined-plane block free-body diagram with exact vector decomposition."""
    _ = title
    p = {**PHYSICS_PRIMITIVE_SPECS["inclined_plane"]["defaults"], **(dict(params) if params else {})}
    pal = _pal(theme)
    en = str(lang).lower().startswith("en")

    theta_deg = _num(p, "theta_deg", 30.0)
    if not (0.0 < theta_deg < 90.0):
        theta_deg = max(12.0, min(65.0, theta_deg))
    draw_theta_deg = max(12.0, min(72.0, theta_deg))
    theta = math.radians(theta_deg)
    draw_theta = math.radians(draw_theta_deg)
    m = max(1e-6, _num(p, "m", 2.0))
    g = max(1e-6, _num(p, "g", 9.8))
    mu = max(0.0, _num(p, "mu", 0.25))
    mg = _num(p, "mg", m * g)
    applied_f = _num(p, "applied_f", 0.0)

    gx = mg * math.sin(theta)
    gy = mg * math.cos(theta)
    normal_n = gy
    f_max = mu * normal_n
    net_drive = gx - applied_f
    if abs(net_drive) <= f_max + 1e-9:
        friction_f = abs(net_drive)
        fric_up = net_drive >= 0.0
        accel = 0.0
    else:
        friction_f = f_max
        fric_up = net_drive > 0.0
        accel = (abs(net_drive) - f_max) / (mg / g)

    w, h = 660.0, 400.0
    # Ramp geometry (right triangle resting on horizontal ground y = oy)
    ox, oy = 96.0, 332.0
    slope_len = 436.0
    rx = ox + slope_len * math.cos(draw_theta)
    ry = oy
    tx = rx
    ty = oy - slope_len * math.sin(draw_theta)

    # Unit vectors in SVG pixel space (y-down):
    # up-slope along hypotenuse from O to T, outward normal perpendicular to ramp
    up_x, up_y = math.cos(draw_theta), -math.sin(draw_theta)
    dn_x, dn_y = -up_x, -up_y
    n_x, n_y = -math.sin(draw_theta), -math.cos(draw_theta)

    # Block sits flush on ramp at s = 0.50 * slope_len
    bw, bh = 74.0, 44.0
    s_mid = 0.52 * slope_len
    base_cx = ox + s_mid * up_x
    base_cy = oy + s_mid * up_y
    cm_x = base_cx + 0.5 * bh * n_x
    cm_y = base_cy + 0.5 * bh * n_y

    corners = [
        (base_cx - 0.5 * bw * up_x, base_cy - 0.5 * bw * up_y),
        (base_cx + 0.5 * bw * up_x, base_cy + 0.5 * bw * up_y),
        (base_cx + 0.5 * bw * up_x + bh * n_x, base_cy + 0.5 * bw * up_y + bh * n_y),
        (base_cx - 0.5 * bw * up_x + bh * n_x, base_cy - 0.5 * bw * up_y + bh * n_y),
    ]

    # Force pixel scale: map mg to 128 px
    f_scale = 128.0 / max(1e-6, mg)
    g_tip = (cm_x, cm_y + mg * f_scale)
    gx_tip = (cm_x + gx * f_scale * dn_x, cm_y + gx * f_scale * dn_y)
    gy_tip = (cm_x - gy * f_scale * n_x, cm_y - gy * f_scale * n_y)
    n_tip = (cm_x + normal_n * f_scale * n_x, cm_y + normal_n * f_scale * n_y)
    f_dir_x, f_dir_y = (up_x, up_y) if fric_up else (dn_x, dn_y)
    f_len_px = max(34.0, friction_f * f_scale) if friction_f > 1e-6 else 0.0
    f_tip = (cm_x + f_len_px * f_dir_x, cm_y + f_len_px * f_dir_y)

    layers: list[str] = []
    segs: list[tuple[float, float, float, float]] = [
        (ox, oy, rx, ry), (rx, ry, tx, ty), (ox, oy, tx, ty),
        (cm_x, cm_y, g_tip[0], g_tip[1]), (cm_x, cm_y, n_tip[0], n_tip[1]),
        (cm_x, cm_y, gx_tip[0], gx_tip[1]), (cm_x, cm_y, gy_tip[0], gy_tip[1]),
    ]
    bboxes: list[tuple[float, float, float, float]] = [
        (ox, ty, rx, oy),
        (min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners), max(c[1] for c in corners)),
        (min(cm_x, g_tip[0], n_tip[0], gx_tip[0], gy_tip[0]), min(cm_y, g_tip[1], n_tip[1], gx_tip[1], gy_tip[1]),
         max(cm_x, g_tip[0], n_tip[0], gx_tip[0], gy_tip[0]), max(cm_y, g_tip[1], n_tip[1], gx_tip[1], gy_tip[1])),
    ]

    # Ground + ramp wedge
    layers.append(_hatch_line(ox - 28.0, oy, rx + 28.0, ry, pal["border_bright"], spacing=14.0, tick_len=9.0, side=-1.0))
    layers.append(
        f'<polygon points="{_fmt(ox)},{_fmt(oy)} {_fmt(rx)},{_fmt(ry)} {_fmt(tx)},{_fmt(ty)}" '
        f'fill="{pal["ink"]}" fill-opacity="0.06" stroke="{pal["ink"]}" stroke-width="2.2" stroke-linejoin="round"/>'
    )
    layers.append(_right_angle_mark(rx, ry, -1.0, 0.0, 0.0, -1.0, pal["muted"], sz=11.0))

    # Incline angle arc at O
    arc_o, arc_o_lbl = _angle_arc_svg(ox, oy, 0.0, -draw_theta_deg, 46.0, pal["accent"], stroke_w=1.6)
    layers.append(arc_o)

    # Block on incline
    c_str = " ".join(f"{_fmt(cx)},{_fmt(cy)}" for cx, cy in corners)
    layers.append(
        f'<polygon points="{c_str}" fill="{pal["info"]}" fill-opacity="0.14" '
        f'stroke="{pal["ink"]}" stroke-width="2.1" stroke-linejoin="round" '
        f'{_elem_attrs("block_m", "m", f"{m:.1f} kg", "Block mass on incline", rel_group="fbd")}/>'
    )

    # Auxiliary gravity decomposition vectors + closing right-angle parallelogram
    aux_rel = f"mg sinθ = {gx:.2f} N, mg cosθ = {gy:.2f} N"
    layers.append(
        f'<line x1="{_fmt(gx_tip[0])}" y1="{_fmt(gx_tip[1])}" x2="{_fmt(g_tip[0])}" y2="{_fmt(g_tip[1])}" '
        f'stroke="{pal["muted"]}" stroke-width="1.3" stroke-dasharray="4 3" data-aux="true"/>'
    )
    layers.append(
        f'<line x1="{_fmt(gy_tip[0])}" y1="{_fmt(gy_tip[1])}" x2="{_fmt(g_tip[0])}" y2="{_fmt(g_tip[1])}" '
        f'stroke="{pal["muted"]}" stroke-width="1.3" stroke-dasharray="4 3" data-aux="true"/>'
    )
    layers.append(
        _vector_arrow(
            cm_x, cm_y, gx_tip[0], gx_tip[1], pal["warn"], stroke_w=1.6, dashed=True, head_sz=8.0,
            extra=_elem_attrs("vec_Gx", "mg sinθ", f"{gx:.2f} N", aux_rel, rel_group="gravity", aux=True),
        )
    )
    layers.append(
        _vector_arrow(
            cm_x, cm_y, gy_tip[0], gy_tip[1], pal["warn"], stroke_w=1.6, dashed=True, head_sz=8.0,
            extra=_elem_attrs("vec_Gy", "mg cosθ", f"{gy:.2f} N", aux_rel, rel_group="gravity", aux=True),
        )
    )
    # Decomposition angle arc θ between Gy (down-normal = 90° - θ) and mg (down = +90°)
    arc_g, arc_g_lbl = _angle_arc_svg(cm_x, cm_y, 90.0 - draw_theta_deg, 90.0, 36.0, pal["accent"], stroke_w=1.5, extra=' data-aux="true"')
    layers.append(arc_g)
    layers.append(_right_angle_mark(cm_x, cm_y, up_x, up_y, n_x, n_y, pal["muted"], sz=9.0, extra=' data-aux="true"'))

    # Primary force vectors: G, N, f, optional F
    layers.append(
        _vector_arrow(
            cm_x, cm_y, g_tip[0], g_tip[1], pal["risk"], stroke_w=2.6, head_sz=10.0,
            extra=_elem_attrs("vec_G", "G = mg", f"{mg:.2f} N", "Vertical downward gravity", rel_group="gravity"),
        )
    )
    layers.append(
        _vector_arrow(
            cm_x, cm_y, n_tip[0], n_tip[1], pal["info"], stroke_w=2.5, head_sz=10.0,
            extra=_elem_attrs("vec_N", "N", f"{normal_n:.2f} N", "N = mg cosθ (perpendicular to incline)", rel_group="normal"),
        )
    )
    if f_len_px > 0.0:
        segs.append((cm_x, cm_y, f_tip[0], f_tip[1]))
        bboxes.append((min(cm_x, f_tip[0]), min(cm_y, f_tip[1]), max(cm_x, f_tip[0]), max(cm_y, f_tip[1])))
        f_rel = f"Static equilibrium f = {friction_f:.2f} N" if accel == 0.0 else f"Kinetic friction f = μN = {friction_f:.2f} N"
        layers.append(
            _vector_arrow(
                cm_x, cm_y, f_tip[0], f_tip[1], pal["ok"], stroke_w=2.5, head_sz=10.0,
                extra=_elem_attrs("vec_f", "f", f"{friction_f:.2f} N", f_rel, rel_group="friction"),
            )
        )
    if abs(applied_f) > 1e-6:
        ap_sign = 1.0 if applied_f > 0 else -1.0
        ap_len = max(36.0, abs(applied_f) * f_scale)
        ap_tip = (cm_x + ap_len * ap_sign * up_x, cm_y + ap_len * ap_sign * up_y)
        segs.append((cm_x, cm_y, ap_tip[0], ap_tip[1]))
        layers.append(
            _vector_arrow(
                cm_x, cm_y, ap_tip[0], ap_tip[1], pal["accent"], stroke_w=2.5, head_sz=10.0,
                extra=_elem_attrs("vec_F", "F", f"{abs(applied_f):.2f} N", "External applied force along incline", rel_group="applied"),
            )
        )

    # Center of mass dot
    layers.append(
        f'<circle cx="{_fmt(cm_x)}" cy="{_fmt(cm_y)}" r="4.0" fill="{pal["ink"]}" '
        f'stroke="{pal["surface"]}" stroke-width="1.5"/>'
    )

    labels = [
        LabelItem("lbl_theta_o", f"θ={theta_deg:.0f}°", arc_o_lbl[0], arc_o_lbl[1], 1.0, -0.2, 13.0, "accent"),
        LabelItem("lbl_G", f"mg={_fmt(mg)}N", g_tip[0], g_tip[1], 0.0, 1.0, 13.0, "risk"),
        LabelItem("lbl_N", f"N={_fmt(normal_n)}N", n_tip[0], n_tip[1], n_x, n_y, 13.0, "info"),
        LabelItem("lbl_Gx", "mg sinθ", gx_tip[0], gx_tip[1], dn_x, dn_y, 12.0, "warn"),
        LabelItem("lbl_Gy", "mg cosθ", gy_tip[0], gy_tip[1], -n_x, -n_y, 12.0, "warn"),
        LabelItem("lbl_theta_g", "θ", arc_g_lbl[0], arc_g_lbl[1], 0.35, 1.0, 12.0, "accent"),
    ]
    label_elem_attrs = {
        "lbl_G": _elem_attrs("vec_G", "G = mg", f"{mg:.2f} N", "Vertical downward gravity", rel_group="gravity"),
        "lbl_N": _elem_attrs("vec_N", "N", f"{normal_n:.2f} N", "N = mg cosθ (perpendicular to incline)", rel_group="normal"),
        "lbl_Gx": _elem_attrs("vec_Gx", "mg sinθ", f"{gx:.2f} N", aux_rel, rel_group="gravity", aux=True),
        "lbl_Gy": _elem_attrs("vec_Gy", "mg cosθ", f"{gy:.2f} N", aux_rel, rel_group="gravity", aux=True),
    }
    if f_len_px > 0.0:
        labels.append(LabelItem("lbl_f", f"f={_fmt(friction_f)}N", f_tip[0], f_tip[1], f_dir_x, f_dir_y, 13.0, "ok"))
        label_elem_attrs["lbl_f"] = _elem_attrs("vec_f", "f", f"{friction_f:.2f} N", f_rel, rel_group="friction")
    if abs(applied_f) > 1e-6:
        ap_sign = 1.0 if applied_f > 0 else -1.0
        ap_len = max(36.0, abs(applied_f) * f_scale)
        ap_tip = (cm_x + ap_len * ap_sign * up_x, cm_y + ap_len * ap_sign * up_y)
        labels.append(LabelItem("lbl_F", f"F={_fmt(abs(applied_f))}N", ap_tip[0], ap_tip[1], ap_sign * up_x, ap_sign * up_y, 13.0, "accent"))
        label_elem_attrs["lbl_F"] = _elem_attrs("vec_F", "F", f"{abs(applied_f):.2f} N", "External applied force along incline", rel_group="applied")

    readouts = [
        {"id": "gx", "label_zh": "下滑分力 mg sinθ", "label_en": "Downslope mg sinθ", "value": gx, "text": f"{gx:.2f} N"},
        {"id": "normal", "label_zh": "法向支持力 N", "label_en": "Normal force N", "value": normal_n, "text": f"{normal_n:.2f} N"},
        {"id": "friction", "label_zh": "摩擦力 f", "label_en": "Friction f", "value": friction_f, "text": f"{friction_f:.2f} N"},
        {"id": "accel", "label_zh": "加速度 a", "label_en": "Accel a", "value": accel, "text": f"{accel:.2f} m/s²"},
    ]
    params_meta = [
        {"name": "theta_deg", "label": "Incline θ" if en else "斜面倾角 θ", "min": 15, "max": 60, "step": 1, "value": round(theta_deg, 1), "unit": "°"},
        {"name": "mu", "label": "Friction μ" if en else "摩擦因数 μ", "min": 0, "max": 0.8, "step": 0.05, "value": round(mu, 2), "unit": ""},
    ]
    svg = _finalize_svg(w, h, pal, layers, labels, segs, bboxes, primitive="inclined_plane", params_meta=params_meta, label_elem_attrs=label_elem_attrs)
    return svg, readouts


# ── 2. Pulley-Rope System ────────────────────────────────────────────────────


def render_pulley_rope_system(
    params: Mapping[str, Any] | None = None,
    *,
    theme: str = "light",
    lang: str = "zh",
    title: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Render Atwood / table / incline pulley-rope system with tension & weight vectors."""
    _ = title
    p = {**PHYSICS_PRIMITIVE_SPECS["pulley_rope"]["defaults"], **(dict(params) if params else {})}
    pal = _pal(theme)
    en = str(lang).lower().startswith("en")
    mode = str(p.get("mode") or "atwood").strip().lower()
    m1 = max(0.1, _num(p, "m1", 2.0))
    m2 = max(0.1, _num(p, "m2", 3.5))
    g = max(0.1, _num(p, "g", 9.8))
    mu = max(0.0, _num(p, "mu", 0.0))

    w, h = 640.0, 430.0
    layers: list[str] = []
    segs: list[tuple[float, float, float, float]] = []
    bboxes: list[tuple[float, float, float, float]] = []
    labels: list[LabelItem] = []

    if mode == "incline_pulley":
        theta_deg = _num(p, "theta_deg", 30.0)
        if not (0.0 < theta_deg < 90.0):
            theta_deg = max(15.0, min(55.0, theta_deg))
        draw_theta_deg = max(15.0, min(58.0, theta_deg))
        theta = math.radians(theta_deg)
        draw_theta = math.radians(draw_theta_deg)
        w1_par = m1 * g * math.sin(theta)
        f_max = mu * m1 * g * math.cos(theta)
        w2 = m2 * g
        net = w2 - w1_par
        if abs(net) <= f_max + 1e-12:
            accel = 0.0
            tension = w2
        elif net > f_max:
            accel = (net - f_max) / (m1 + m2)
            tension = m2 * (g - accel)
        else:
            accel = (net + f_max) / (m1 + m2)
            tension = m2 * (g - accel)
        ox, oy = 84.0, 342.0
        slope_len = 340.0
        rx, ry = ox + slope_len * math.cos(draw_theta), oy
        tx, ty = rx, oy - slope_len * math.sin(draw_theta)
        up_x, up_y = math.cos(draw_theta), -math.sin(draw_theta)
        n_x, n_y = -math.sin(draw_theta), -math.cos(draw_theta)
        pr = 22.0
        pcx, pcy = tx + pr * 0.55, ty - pr * 0.55
        layers.append(_hatch_line(ox - 20.0, oy, rx + 76.0, ry, pal["border_bright"], spacing=14.0, tick_len=8.0, side=-1.0))
        layers.append(f'<polygon points="{_fmt(ox)},{_fmt(oy)} {_fmt(rx)},{_fmt(ry)} {_fmt(tx)},{_fmt(ty)}" fill="{pal["ink"]}" fill-opacity="0.06" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(f'<line x1="{_fmt(tx)}" y1="{_fmt(ty)}" x2="{_fmt(pcx)}" y2="{_fmt(pcy)}" stroke="{pal["muted"]}" stroke-width="2.4"/>')
        layers.append(f'<circle cx="{_fmt(pcx)}" cy="{_fmt(pcy)}" r="{_fmt(pr)}" fill="{pal["bg"]}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(f'<circle cx="{_fmt(pcx)}" cy="{_fmt(pcy)}" r="4.0" fill="{pal["ink"]}"/>')
        bw, bh = 62.0, 38.0
        s_mid = 0.48 * slope_len
        bcx, bcy = ox + s_mid * up_x, oy + s_mid * up_y
        corners = [
            (bcx - 0.5 * bw * up_x, bcy - 0.5 * bw * up_y),
            (bcx + 0.5 * bw * up_x, bcy + 0.5 * bw * up_y),
            (bcx + 0.5 * bw * up_x + bh * n_x, bcy + 0.5 * bw * up_y + bh * n_y),
            (bcx - 0.5 * bw * up_x + bh * n_x, bcy - 0.5 * bw * up_y + bh * n_y),
        ]
        layers.append(f'<polygon points="{" ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in corners)}" fill="{pal["info"]}" fill-opacity="0.16" stroke="{pal["ink"]}" stroke-width="2.1"/>')
        r1x, r1y = bcx + 0.5 * bw * up_x + 0.5 * bh * n_x, bcy + 0.5 * bw * up_y + 0.5 * bh * n_y
        pt_x, pt_y = pcx + pr * n_x, pcy + pr * n_y
        layers.append(f'<line x1="{_fmt(r1x)}" y1="{_fmt(r1y)}" x2="{_fmt(pt_x)}" y2="{_fmt(pt_y)}" stroke="{pal["ink"]}" stroke-width="2.0"/>')
        b2w, b2h = 48.0, 44.0
        b2x, b2y = pcx + pr - b2w * 0.5, 224.0
        layers.append(f'<line x1="{_fmt(pcx + pr)}" y1="{_fmt(pcy)}" x2="{_fmt(pcx + pr)}" y2="{_fmt(b2y)}" stroke="{pal["ink"]}" stroke-width="2.0"/>')
        layers.append(f'<rect x="{_fmt(b2x)}" y="{_fmt(b2y)}" width="{_fmt(b2w)}" height="{_fmt(b2h)}" rx="4" fill="{pal["accent"]}" fill-opacity="0.16" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(_vector_arrow(r1x, r1y, r1x + 56.0 * up_x, r1y + 56.0 * up_y, pal["ok"], stroke_w=2.4, extra=_elem_attrs("T_incline", "T", f"{tension:.2f} N", "Rope tension along incline", rel_group="tension")))
        layers.append(_vector_arrow(pcx + pr, b2y + b2h, pcx + pr, b2y + b2h + 56.0, pal["risk"], stroke_w=2.4, extra=_elem_attrs("G2_inc", "m₂g", f"{m2*g:.2f} N", "Hanging mass weight", rel_group="gravity")))
        arc_i, arc_i_lbl = _angle_arc_svg(ox, oy, 0.0, -draw_theta_deg, 42.0, pal["accent"], stroke_w=1.5)
        layers.append(arc_i)
        segs.extend([(r1x, r1y, pt_x, pt_y), (pcx + pr, pcy, pcx + pr, b2y), (pcx + pr, b2y + b2h, pcx + pr, b2y + b2h + 56.0)])
        bboxes.append((ox, pcy - pr - 8.0, pcx + pr + b2w * 0.5 + 48.0, max(oy + 12.0, b2y + b2h + 64.0)))
        labels.extend([
            LabelItem("lbl_th_i", f"θ={theta_deg:.0f}°", arc_i_lbl[0], arc_i_lbl[1], 1.0, -0.2, 12.5, "accent"),
            LabelItem("m1_i", f"m₁={m1:.1f}kg", bcx + bh * n_x, bcy + bh * n_y, n_x, n_y, 12.5, "info"),
            LabelItem("m2_i", f"m₂={m2:.1f}kg", b2x + b2w + 8.0, b2y + b2h * 0.5, 1.0, 0.0, 12.5, "accent"),
            LabelItem("T_i", f"T={tension:.1f}N", r1x + 36.0 * up_x, r1y + 36.0 * up_y - 8.0, n_x, n_y, 12.5, "ok"),
            LabelItem("G2_i", f"m₂g={m2*g:.1f}N", pcx + pr + 10.0, b2y + b2h + 44.0, 1.0, 0.2, 12.5, "risk"),
        ])
    elif mode == "table_pulley":
        drive = m2 * g - mu * m1 * g
        accel = max(0.0, drive / (m1 + m2))
        tension = m2 * (g - accel)
        # Table edge + corner pulley
        tx0, tx1, ty0 = 96.0, 412.0, 210.0
        pr = 26.0
        pcx, pcy = tx1 + pr * 0.72, ty0 - pr * 0.25
        layers.append(_hatch_line(tx0 - 16.0, ty0, tx1, ty0, pal["border_bright"], spacing=14.0, tick_len=8.0, side=-1.0))
        layers.append(f'<line x1="{_fmt(tx1)}" y1="{_fmt(ty0)}" x2="{_fmt(tx1)}" y2="380" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(f'<line x1="{_fmt(tx1)}" y1="{_fmt(ty0)}" x2="{_fmt(pcx)}" y2="{_fmt(pcy)}" stroke="{pal["muted"]}" stroke-width="2.4"/>')
        # Block m1 on table
        b1x, b1y, b1w, b1h = 195.0, ty0 - 44.0, 74.0, 44.0
        rope_y = pcy - pr
        layers.append(f'<rect x="{_fmt(b1x)}" y="{_fmt(b1y)}" width="{_fmt(b1w)}" height="{_fmt(b1h)}" rx="4" fill="{pal["info"]}" fill-opacity="0.16" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        # Pulley wheel
        layers.append(f'<circle cx="{_fmt(pcx)}" cy="{_fmt(pcy)}" r="{_fmt(pr)}" fill="{pal["bg"]}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(f'<circle cx="{_fmt(pcx)}" cy="{_fmt(pcy)}" r="4.5" fill="{pal["ink"]}"/>')
        # Hanging mass m2
        b2w, b2h = 54.0, 50.0
        b2x = pcx + pr - b2w * 0.5
        b2y = 286.0
        layers.append(f'<rect x="{_fmt(b2x)}" y="{_fmt(b2y)}" width="{_fmt(b2w)}" height="{_fmt(b2h)}" rx="4" fill="{pal["accent"]}" fill-opacity="0.16" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        # Ropes tangent to pulley
        layers.append(f'<line x1="{_fmt(b1x + b1w)}" y1="{_fmt(rope_y)}" x2="{_fmt(pcx)}" y2="{_fmt(rope_y)}" stroke="{pal["ink"]}" stroke-width="2.0"/>')
        layers.append(f'<line x1="{_fmt(pcx + pr)}" y1="{_fmt(pcy)}" x2="{_fmt(pcx + pr)}" y2="{_fmt(b2y)}" stroke="{pal["ink"]}" stroke-width="2.0"/>')
        segs.extend([(b1x + b1w, rope_y, pcx, rope_y), (pcx + pr, pcy, pcx + pr, b2y)])
        # Forces: T on m1, T and m2g on m2
        layers.append(_vector_arrow(b1x + b1w, rope_y, b1x + b1w + 68.0, rope_y, pal["ok"], stroke_w=2.4, extra=_elem_attrs("T1", "T", f"{tension:.2f} N", "Rope tension on m₁", rel_group="tension")))
        layers.append(_vector_arrow(pcx + pr, b2y, pcx + pr, b2y - 62.0, pal["ok"], stroke_w=2.4, extra=_elem_attrs("T2", "T", f"{tension:.2f} N", "Upward rope tension on m₂", rel_group="tension")))
        layers.append(_vector_arrow(pcx + pr, b2y + b2h, pcx + pr, b2y + b2h + 62.0, pal["risk"], stroke_w=2.5, extra=_elem_attrs("G2", "m₂g", f"{m2*g:.2f} N", "Gravity on hanging mass m₂", rel_group="gravity")))
        labels.extend([
            LabelItem("m1", f"m₁={m1:.1f}kg", b1x + b1w * 0.5, b1y - 4.0, 0.0, -1.0, 13.0, "info"),
            LabelItem("m2", f"m₂={m2:.1f}kg", b2x + b2w + 8.0, b2y + b2h * 0.5, 1.0, 0.0, 13.0, "accent"),
            LabelItem("T1_l", f"T={tension:.1f}N", b1x + b1w + 48.0, rope_y - 6.0, 0.0, -1.0, 12.5, "ok"),
            LabelItem("G2_l", f"m₂g={m2*g:.1f}N", pcx + pr + 8.0, b2y + b2h + 44.0, 1.0, 0.3, 12.5, "risk"),
        ])
        bboxes.extend([(tx0, b1y, pcx + pr + 40.0, b2y + b2h + 70.0)])
    else:
        # Classic Atwood machine
        accel = (m2 - m1) * g / (m1 + m2)
        tension = 2.0 * m1 * m2 * g / (m1 + m2)
        pcx, pcy, pr = 320.0, 114.0, 38.0
        ceil_y = 46.0
        layers.append(_hatch_line(210.0, ceil_y, 430.0, ceil_y, pal["border_bright"], spacing=14.0, tick_len=9.0, side=1.0))
        layers.append(f'<line x1="{_fmt(pcx)}" y1="{_fmt(ceil_y)}" x2="{_fmt(pcx)}" y2="{_fmt(pcy)}" stroke="{pal["ink"]}" stroke-width="2.6"/>')
        # Pulley wheel + groove
        layers.append(f'<circle cx="{_fmt(pcx)}" cy="{_fmt(pcy)}" r="{_fmt(pr)}" fill="{pal["bg"]}" stroke="{pal["ink"]}" stroke-width="2.4"/>')
        layers.append(f'<circle cx="{_fmt(pcx)}" cy="{_fmt(pcy)}" r="{_fmt(pr - 5.5)}" fill="none" stroke="{pal["muted"]}" stroke-width="1.1" stroke-dasharray="4 3" data-aux="true"/>')
        layers.append(f'<circle cx="{_fmt(pcx)}" cy="{_fmt(pcy)}" r="5.5" fill="{pal["ink"]}"/>')

        lx, rx = pcx - pr, pcx + pr
        b1w, b1h = 56.0, 48.0
        b2w, b2h = 62.0, 54.0
        b1y = 226.0 if m2 >= m1 else 264.0
        b2y = 264.0 if m2 >= m1 else 226.0
        layers.append(f'<line x1="{_fmt(lx)}" y1="{_fmt(pcy)}" x2="{_fmt(lx)}" y2="{_fmt(b1y)}" stroke="{pal["ink"]}" stroke-width="2.1"/>')
        layers.append(f'<line x1="{_fmt(rx)}" y1="{_fmt(pcy)}" x2="{_fmt(rx)}" y2="{_fmt(b2y)}" stroke="{pal["ink"]}" stroke-width="2.1"/>')
        segs.extend([(lx, pcy, lx, b1y), (rx, pcy, rx, b2y)])

        layers.append(
            f'<rect x="{_fmt(lx - b1w*0.5)}" y="{_fmt(b1y)}" width="{_fmt(b1w)}" height="{_fmt(b1h)}" rx="5" '
            f'fill="{pal["info"]}" fill-opacity="0.16" stroke="{pal["ink"]}" stroke-width="2.2" '
            f'{_elem_attrs("mass_m1", "m₁", f"{m1:.1f} kg", "Left hanging mass", rel_group="m1")}/>'
        )
        layers.append(
            f'<rect x="{_fmt(rx - b2w*0.5)}" y="{_fmt(b2y)}" width="{_fmt(b2w)}" height="{_fmt(b2h)}" rx="5" '
            f'fill="{pal["accent"]}" fill-opacity="0.16" stroke="{pal["ink"]}" stroke-width="2.2" '
            f'{_elem_attrs("mass_m2", "m₂", f"{m2:.1f} kg", "Right hanging mass", rel_group="m2")}/>'
        )

        # Force arrows: T upward on both, m1g & m2g downward
        t_len = 56.0
        g1_len = max(40.0, min(86.0, 62.0 * (m1 / max(m1, m2))))
        g2_len = max(40.0, min(86.0, 62.0 * (m2 / max(m1, m2))))
        layers.append(_vector_arrow(lx, b1y, lx, b1y - t_len, pal["ok"], stroke_w=2.4, extra=_elem_attrs("T_left", "T", f"{tension:.2f} N", "Tension T = 2m₁m₂g/(m₁+m₂)", rel_group="tension")))
        layers.append(_vector_arrow(rx, b2y, rx, b2y - t_len, pal["ok"], stroke_w=2.4, extra=_elem_attrs("T_right", "T", f"{tension:.2f} N", "Equal rope tension T", rel_group="tension")))
        layers.append(_vector_arrow(lx, b1y + b1h, lx, b1y + b1h + g1_len, pal["risk"], stroke_w=2.5, extra=_elem_attrs("G1", "m₁g", f"{m1*g:.2f} N", "Gravity on m₁", rel_group="m1")))
        layers.append(_vector_arrow(rx, b2y + b2h, rx, b2y + b2h + g2_len, pal["risk"], stroke_w=2.5, extra=_elem_attrs("G2", "m₂g", f"{m2*g:.2f} N", "Gravity on m₂", rel_group="m2")))
        segs.extend([(lx, b1y + b1h, lx, b1y + b1h + g1_len), (rx, b2y + b2h, rx, b2y + b2h + g2_len)])

        # Acceleration arrows alongside blocks
        if abs(accel) > 1e-4:
            dir2 = 1.0 if accel > 0 else -1.0
            a_x2 = rx + b2w * 0.5 + 32.0
            a_y0 = b2y + b2h * 0.5 - dir2 * 24.0
            a_y1 = b2y + b2h * 0.5 + dir2 * 24.0
            layers.append(_vector_arrow(a_x2, a_y0, a_x2, a_y1, pal["accent"], stroke_w=2.1, dashed=True, head_sz=8.5, extra=_elem_attrs("accel_a", "a", f"{abs(accel):.2f} m/s²", "System acceleration", rel_group="accel", aux=True)))
            labels.append(LabelItem("lbl_a", f"a={abs(accel):.2f}m/s²", a_x2 + 10.0, 0.5 * (a_y0 + a_y1), 1.0, 0.0, 12.5, "accent"))

        labels.extend([
            LabelItem("m1_lbl", f"m₁={m1:.1f}kg", lx - b1w * 0.5 - 6.0, b1y + b1h * 0.5, -1.0, 0.0, 13.0, "info"),
            LabelItem("m2_lbl", f"m₂={m2:.1f}kg", rx + b2w * 0.5 + 6.0, b2y + b2h * 0.5, 1.0, -0.4, 13.0, "accent"),
            LabelItem("T_l", f"T={tension:.1f}N", lx - 10.0, b1y - t_len * 0.6, -1.0, 0.0, 12.5, "ok"),
            LabelItem("T_r", "T", rx + 10.0, b2y - t_len * 0.6, 1.0, 0.0, 12.5, "ok"),
            LabelItem("G1_l", f"m₁g={m1*g:.1f}N", lx - 6.0, b1y + b1h + g1_len, -1.0, 0.4, 12.5, "risk"),
            LabelItem("G2_l", f"m₂g={m2*g:.1f}N", rx + 6.0, b2y + b2h + g2_len, 1.0, 0.4, 12.5, "risk"),
        ])
        bboxes.append((lx - b1w, ceil_y, rx + b2w + 60.0, max(b1y + b1h + g1_len, b2y + b2h + g2_len)))

    readouts = [
        {"id": "tension", "label_zh": "绳张力 T", "label_en": "Tension T", "value": tension, "text": f"{tension:.2f} N"},
        {"id": "accel", "label_zh": "加速度 a", "label_en": "Accel a", "value": abs(accel), "text": f"{abs(accel):.2f} m/s²"},
    ]
    params_meta = [
        {"name": "m1", "label": "Mass m₁" if en else "质量 m₁", "min": 0.5, "max": 8.0, "step": 0.5, "value": m1, "unit": "kg"},
        {"name": "m2", "label": "Mass m₂" if en else "质量 m₂", "min": 0.5, "max": 8.0, "step": 0.5, "value": m2, "unit": "kg"},
    ]
    svg = _finalize_svg(w, h, pal, layers, labels, segs, bboxes, primitive="pulley_rope", params_meta=params_meta)
    return svg, readouts


# ── 3. Simple Harmonic Spring Oscillator ─────────────────────────────────────


def render_harmonic_spring_oscillator(
    params: Mapping[str, Any] | None = None,
    *,
    theme: str = "light",
    lang: str = "zh",
    title: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Render horizontal/vertical SHM spring oscillator with Hooke force & equilibrium marks."""
    _ = title
    p = {**PHYSICS_PRIMITIVE_SPECS["spring_oscillator"]["defaults"], **(dict(params) if params else {})}
    pal = _pal(theme)
    en = str(lang).lower().startswith("en")
    k = max(0.5, _num(p, "k", 40.0))
    m = max(0.05, _num(p, "m", 1.0))
    amp = max(0.02, abs(_num(p, "amplitude", 0.12)))
    x_disp = max(-amp, min(amp, _num(p, "x", 0.075)))

    omega = math.sqrt(k / m)
    period = 2.0 * math.pi / omega
    force_f = -k * x_disp
    v_mag = omega * math.sqrt(max(0.0, amp * amp - x_disp * x_disp))
    ep = 0.5 * k * x_disp * x_disp
    ek = 0.5 * m * v_mag * v_mag

    orientation = str(p.get("orientation") or "horizontal").strip().lower()
    if orientation == "vertical":
        w, h = 520.0, 420.0
        ceil_y, cx = 56.0, 260.0
        eq_y, amp_px = 224.0, 72.0
        block_w, block_h = 68.0, 48.0
        cy = eq_y + (x_disp / amp) * amp_px
        by = cy - block_h * 0.5
        layers = [
            _hatch_line(146.0, ceil_y, 374.0, ceil_y, pal["border_bright"], spacing=14.0, tick_len=9.0, side=1.0),
            f'<line x1="128" y1="{_fmt(eq_y)}" x2="392" y2="{_fmt(eq_y)}" stroke="{pal["info"]}" stroke-width="1.35" stroke-dasharray="5 4" data-aux="true"/>',
            f'<path d="{_spring_path(cx, ceil_y, cx, by, coils=9, amp=13.0)}" fill="none" stroke="{pal["ink"]}" stroke-width="2.3" stroke-linejoin="round" {_elem_attrs("spring_k", "k", f"{k:.1f} N/m", f"T = {period:.2f} s", rel_group="spring")}/>',
            f'<rect x="{_fmt(cx - block_w*0.5)}" y="{_fmt(by)}" width="{_fmt(block_w)}" height="{_fmt(block_h)}" rx="6" fill="{pal["info"]}" fill-opacity="0.16" stroke="{pal["ink"]}" stroke-width="2.3" {_elem_attrs("mass_m", "m", f"{m:.1f} kg", "Vertical spring mass", rel_group="osc")}/>',
        ]
        segs = [(cx, ceil_y, cx, by), (128.0, eq_y, 392.0, eq_y)]
        bboxes = [(128.0, ceil_y, 400.0, by + block_h + 64.0)]
        labels = [
            LabelItem("lbl_O_v", "O (x=0)", 398.0, eq_y, 1.0, 0.0, 12.5, "info"),
            LabelItem("lbl_k_v", f"k={k:.0f}N/m", cx - 26.0, 0.5 * (ceil_y + by), -1.0, 0.0, 12.5, "ink"),
            LabelItem("lbl_m_v", f"m={m:.1f}kg", cx, cy, 0.0, 0.0, 13.0, "info"),
        ]
        if abs(force_f) > 1e-6:
            f_dir = -1.0 if x_disp > 0 else 1.0
            f_px = max(44.0, min(92.0, abs(x_disp / amp) * 84.0))
            fy1 = by if f_dir < 0 else by + block_h
            fy2 = fy1 + f_dir * f_px
            layers.append(_vector_arrow(cx + 46.0, cy, cx + 46.0, cy + f_dir * f_px, pal["risk"], stroke_w=2.5, head_sz=9.5, extra=_elem_attrs("vec_F", "F=-kx", f"{force_f:+.2f} N", "Restoring force", rel_group="force")))
            labels.append(LabelItem("lbl_F_v", f"F={force_f:+.1f}N", cx + 56.0, cy + 0.5 * f_dir * f_px, 1.0, 0.0, 12.5, "risk"))
        readouts = [
            {"id": "force", "label_zh": "回复力 F=-kx", "label_en": "Restoring F=-kx", "value": force_f, "text": f"{force_f:+.2f} N"},
            {"id": "period", "label_zh": "周期 T", "label_en": "Period T", "value": period, "text": f"{period:.2f} s"},
        ]
        params_meta = [
            {"name": "x", "label": "Displacement x" if en else "位移 x", "min": round(-amp, 3), "max": round(amp, 3), "step": 0.01, "value": round(x_disp, 3), "unit": "m"},
            {"name": "k", "label": "Stiffness k" if en else "劲度系数 k", "min": 10, "max": 100, "step": 5, "value": round(k, 1), "unit": "N/m"},
        ]
        return _finalize_svg(w, h, pal, layers, labels, segs, bboxes, primitive="spring_oscillator", params_meta=params_meta), readouts

    w, h = 660.0, 380.0
    wall_x = 84.0
    floor_y = 250.0
    eq_x = 340.0
    amp_px = 135.0
    block_w, block_h = 74.0, 56.0
    cx = eq_x + (x_disp / amp) * amp_px
    bx = cx - block_w * 0.5
    by = floor_y - block_h
    mid_y = by + block_h * 0.5

    layers: list[str] = []
    segs: list[tuple[float, float, float, float]] = [
        (wall_x, mid_y, bx, mid_y),
        (eq_x, 94.0, eq_x, floor_y + 38.0),
    ]
    bboxes: list[tuple[float, float, float, float]] = [
        (wall_x - 12.0, 94.0, eq_x + amp_px + block_w * 0.5 + 16.0, floor_y + 42.0),
    ]

    # Wall & smooth horizontal track
    layers.append(_hatch_line(wall_x, 128.0, wall_x, floor_y, pal["border_bright"], spacing=13.0, tick_len=9.0, side=-1.0))
    layers.append(_hatch_line(wall_x, floor_y, 588.0, floor_y, pal["border_bright"], spacing=16.0, tick_len=8.0, side=-1.0))

    # Equilibrium & amplitude dashed reference lines
    for rx, rlbl, rtone in (
        (eq_x - amp_px, "-A", "muted"),
        (eq_x, "O (x=0)", "info"),
        (eq_x + amp_px, "+A", "muted"),
    ):
        layers.append(
            f'<line x1="{_fmt(rx)}" y1="108" x2="{_fmt(rx)}" y2="{_fmt(floor_y + 24)}" '
            f'stroke="{pal[rtone]}" stroke-width="1.35" stroke-dasharray="5 4" data-aux="true"/>'
        )

    # Helical spring path
    layers.append(
        f'<path d="{_spring_path(wall_x, mid_y, bx, mid_y, coils=9, amp=13.5)}" '
        f'fill="none" stroke="{pal["ink"]}" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round" '
        f'{_elem_attrs("spring_k", "k", f"{k:.1f} N/m", f"Spring constant k, T = {period:.2f} s", rel_group="spring")}/>'
    )

    # Mass block (label centered cleanly inside block without a colliding dot behind text)
    layers.append(
        f'<rect x="{_fmt(bx)}" y="{_fmt(by)}" width="{_fmt(block_w)}" height="{_fmt(block_h)}" rx="6" '
        f'fill="{pal["info"]}" fill-opacity="0.16" stroke="{pal["ink"]}" stroke-width="2.3" '
        f'{_elem_attrs("mass_m", "m", f"{m:.1f} kg", f"E_k={ek:.3f} J, E_p={ep:.3f} J", rel_group="osc")}/>'
    )
    static_m_text = (
        f'<text x="{_fmt(cx)}" y="{_fmt(mid_y + 4.5)}" text-anchor="middle" font-size="13" font-weight="600" '
        f'fill="{pal["info"]}"{_elem_attrs("mass_m", "m", f"{m:.1f} kg", f"E_k={ek:.3f} J, E_p={ep:.3f} J", rel_group="osc")}>'
        f'm={m:.1f}kg</text>'
    )

    # Displacement arrow x from O to cx (above block)
    x_disp_txt = f"{x_disp:+.3f}".rstrip("0").rstrip(".") + "m"
    labels: list[LabelItem] = [
        LabelItem("lbl_negA", "-A", eq_x - amp_px, 102.0, 0.0, -1.0, 12.5, "muted"),
        LabelItem("lbl_O", "O", eq_x, 102.0, 0.0, -1.0, 13.0, "info"),
        LabelItem("lbl_posA", "+A", eq_x + amp_px, 102.0, 0.0, -1.0, 12.5, "muted"),
        LabelItem("lbl_k", f"k={k:.0f}N/m", 0.5 * (wall_x + bx), mid_y - 24.0, 0.0, -1.0, 12.5, "ink"),
    ]
    if abs(cx - eq_x) >= 12.0:
        dy_bar = by - 26.0
        layers.append(_vector_arrow(eq_x, dy_bar, cx, dy_bar, pal["accent"], stroke_w=2.0, head_sz=8.5, extra=_elem_attrs("vec_x", "x", f"{x_disp:+.3f} m", "Displacement from equilibrium O", rel_group="disp")))
        segs.append((eq_x, dy_bar, cx, dy_bar))
        labels.append(LabelItem("lbl_x", f"x={x_disp_txt}", 0.5 * (eq_x + cx), dy_bar - 6.0, 0.0, -1.0, 12.5, "accent"))

    # Hooke restoring force vector F = -kx drawn cleanly along floor clearance band below block
    if abs(force_f) > 1e-6:
        f_sign = -1.0 if x_disp > 0 else 1.0
        f_px = max(48.0, min(115.0, abs(x_disp / amp) * 104.0))
        fy = floor_y + 24.0
        fx1 = cx
        fx2 = cx + f_sign * f_px
        layers.append(_vector_arrow(fx1, fy, fx2, fy, pal["risk"], stroke_w=2.6, head_sz=10.0, extra=_elem_attrs("vec_F", "F = -kx", f"{force_f:+.2f} N", "Hooke restoring force toward O", rel_group="force")))
        segs.append((fx1, fy, fx2, fy))
        bboxes.append((min(fx1, fx2) - 8.0, fy - 12.0, max(fx1, fx2) + 8.0, fy + 26.0))
        labels.append(LabelItem("lbl_F", f"F={force_f:+.1f}N", 0.5 * (fx1 + fx2), fy + 18.0, 0.0, 1.0, 13.0, "risk"))

    readouts = [
        {"id": "force", "label_zh": "回复力 F=-kx", "label_en": "Restoring F=-kx", "value": force_f, "text": f"{force_f:+.2f} N"},
        {"id": "period", "label_zh": "周期 T", "label_en": "Period T", "value": period, "text": f"{period:.2f} s"},
        {"id": "ep", "label_zh": "弹性势能 E_p", "label_en": "Potential E_p", "value": ep, "text": f"{ep:.3f} J"},
    ]
    params_meta = [
        {"name": "x", "label": "Displacement x" if en else "位移 x", "min": round(-amp, 3), "max": round(amp, 3), "step": 0.01, "value": round(x_disp, 3), "unit": "m"},
        {"name": "k", "label": "Stiffness k" if en else "劲度系数 k", "min": 10, "max": 100, "step": 5, "value": round(k, 1), "unit": "N/m"},
    ]
    svg = _finalize_svg(w, h, pal, layers, labels, segs, bboxes, primitive="spring_oscillator", params_meta=params_meta, static_texts=(static_m_text,))
    return svg, readouts


# ── 4. Basic Circuit Schematic (Source / R / C / L / Switch / Current) ───────


def _draw_resistor(cx: float, cy: float, rw: float, rh: float, color: str, fill_bg: str, extra: str = "") -> str:
    return (
        f'<rect x="{_fmt(cx - rw*0.5)}" y="{_fmt(cy - rh*0.5)}" width="{_fmt(rw)}" height="{_fmt(rh)}" '
        f'rx="2.5" fill="{fill_bg}" stroke="{color}" stroke-width="2.3"{extra}/>'
    )


def _draw_capacitor(cx: float, cy: float, gap: float, plate_h: float, color: str, extra: str = "") -> str:
    x1, x2 = cx - gap * 0.5, cx + gap * 0.5
    return (
        f'<line x1="{_fmt(x1)}" y1="{_fmt(cy - plate_h*0.5)}" x2="{_fmt(x1)}" y2="{_fmt(cy + plate_h*0.5)}" stroke="{color}" stroke-width="2.6"{extra}/>'
        f'<line x1="{_fmt(x2)}" y1="{_fmt(cy - plate_h*0.5)}" x2="{_fmt(x2)}" y2="{_fmt(cy + plate_h*0.5)}" stroke="{color}" stroke-width="2.6"{extra}/>'
    )


def _draw_inductor(x1: float, x2: float, cy: float, arches: int, color: str, extra: str = "") -> str:
    span = x2 - x1
    r = span / (2.0 * max(2, arches))
    cmds = [f"M{_fmt(x1)},{_fmt(cy)}"]
    for i in range(max(2, arches)):
        nx = x1 + (i + 1) * 2.0 * r
        cmds.append(f"A{_fmt(r)},{_fmt(r * 1.15)} 0 0 1 {_fmt(nx)},{_fmt(cy)}")
    return f'<path d="{" ".join(cmds)}" fill="none" stroke="{color}" stroke-width="2.3" stroke-linecap="round"{extra}/>'


def render_basic_circuit(
    params: Mapping[str, Any] | None = None,
    *,
    theme: str = "light",
    lang: str = "zh",
    title: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Render DC series/parallel, RC, or RLC circuit schematic with exact current/impedance."""
    _ = title
    p = {**PHYSICS_PRIMITIVE_SPECS["basic_circuit"]["defaults"], **(dict(params) if params else {})}
    pal = _pal(theme)
    en = str(lang).lower().startswith("en")
    topo = str(p.get("topology") or "rlc_series").strip().lower()
    emf = max(0.5, _num(p, "emf", 12.0))
    r_int = max(0.0, _num(p, "r_internal", 0.5))
    r1 = max(0.1, _num(p, "R", 10.0))
    r2 = max(0.1, _num(p, "R2", 20.0))
    l_mh = max(0.1, _num(p, "L_mH", 50.0))
    c_uf = max(0.1, _num(p, "C_uF", 100.0))
    freq = max(1.0, _num(p, "freq_Hz", 50.0))
    sw_closed = bool(p.get("switch_closed", True))

    w, h = 660.0, 400.0
    xL, xR = 166.0, 514.0
    yT, yB = 104.0, 296.0
    layers: list[str] = []
    segs: list[tuple[float, float, float, float]] = []
    bboxes: list[tuple[float, float, float, float]] = [(xL - 36.0, yT - 34.0, xR + 36.0, yB + 34.0)]
    labels: list[LabelItem] = []

    is_ac = topo == "rlc_series"
    # Left rail: Source (AC circle ~ or DC battery)
    mid_y = 0.5 * (yT + yB)
    layers.append(f'<line x1="{_fmt(xL)}" y1="{_fmt(yT)}" x2="{_fmt(xL)}" y2="{_fmt(mid_y - 22)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
    layers.append(f'<line x1="{_fmt(xL)}" y1="{_fmt(mid_y + 22)}" x2="{_fmt(xL)}" y2="{_fmt(yB)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
    segs.extend([(xL, yT, xL, yB)])
    if is_ac:
        layers.append(
            f'<circle cx="{_fmt(xL)}" cy="{_fmt(mid_y)}" r="22" fill="{pal["surface"]}" stroke="{pal["accent"]}" stroke-width="2.3" '
            f'{_elem_attrs("src_ac", "U", f"{emf:.1f} V, {freq:.0f} Hz", "AC voltage source", rel_group="source")}/>'
        )
        layers.append(
            f'<path d="M{_fmt(xL - 11)},{_fmt(mid_y)} Q{_fmt(xL - 5.5)},{_fmt(mid_y - 10)} {_fmt(xL)},{_fmt(mid_y)} '
            f'T{_fmt(xL + 11)},{_fmt(mid_y)}" fill="none" stroke="{pal["accent"]}" stroke-width="2.0"/>'
        )
        bboxes.append((xL - 24.0, mid_y - 24.0, xL + 24.0, mid_y + 24.0))
        labels.append(LabelItem("lbl_src", f"U={emf:.0f}V, {freq:.0f}Hz", xL - 78.0, mid_y, -1.0, 0.0, 12.5, "accent"))
    else:
        # Battery: long thin top (+), short thick bottom (-)
        layers.append(f'<line x1="{_fmt(xL - 18)}" y1="{_fmt(mid_y - 8)}" x2="{_fmt(xL + 18)}" y2="{_fmt(mid_y - 8)}" stroke="{pal["accent"]}" stroke-width="2.2" {_elem_attrs("src_dc", "E", f"{emf:.1f} V, r={r_int:.1f} Ω", "DC electromotive force", rel_group="source")}/>')
        layers.append(f'<line x1="{_fmt(xL - 10)}" y1="{_fmt(mid_y + 8)}" x2="{_fmt(xL + 10)}" y2="{_fmt(mid_y + 8)}" stroke="{pal["accent"]}" stroke-width="4.2"/>')
        layers.append(f'<line x1="{_fmt(xL)}" y1="{_fmt(mid_y - 22)}" x2="{_fmt(xL)}" y2="{_fmt(mid_y - 8)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(f'<line x1="{_fmt(xL)}" y1="{_fmt(mid_y + 8)}" x2="{_fmt(xL)}" y2="{_fmt(mid_y + 22)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        labels.append(LabelItem("lbl_plus", "+", xL + 20.0, mid_y - 16.0, 1.0, -0.5, 13.0, "accent"))
        labels.append(LabelItem("lbl_src", f"E={emf:.0f}V, r={r_int:.1f}Ω" if r_int > 0 else f"E={emf:.0f}V", xL - 74.0, mid_y, -1.0, 0.0, 12.5, "accent"))

    # Bottom rail with switch S
    sw_x1, sw_x2 = 305.0, 375.0
    layers.append(f'<line x1="{_fmt(xL)}" y1="{_fmt(yB)}" x2="{_fmt(sw_x1)}" y2="{_fmt(yB)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
    layers.append(f'<line x1="{_fmt(sw_x2)}" y1="{_fmt(yB)}" x2="{_fmt(xR)}" y2="{_fmt(yB)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
    segs.append((xL, yB, xR, yB))
    sw_end_y = yB if sw_closed else yB - 24.0
    sw_end_x = sw_x2 if sw_closed else sw_x2 - 8.0
    layers.append(
        f'<line x1="{_fmt(sw_x1)}" y1="{_fmt(yB)}" x2="{_fmt(sw_end_x)}" y2="{_fmt(sw_end_y)}" '
        f'stroke="{pal["ok"] if sw_closed else pal["risk"]}" stroke-width="2.5" stroke-linecap="round" '
        f'{_elem_attrs("switch_S", "S", "Closed" if sw_closed else "Open", "Main circuit switch", rel_group="switch")}/>'
    )
    layers.append(f'<circle cx="{_fmt(sw_x1)}" cy="{_fmt(yB)}" r="3.8" fill="{pal["surface"]}" stroke="{pal["ink"]}" stroke-width="2.0"/>')
    layers.append(f'<circle cx="{_fmt(sw_x2)}" cy="{_fmt(yB)}" r="3.8" fill="{pal["surface"]}" stroke="{pal["ink"]}" stroke-width="2.0"/>')
    labels.append(LabelItem("lbl_S", "S", 0.5 * (sw_x1 + sw_x2), yB + 14.0, 0.0, 1.0, 13.0, "ink"))

    # Right rail & top branch depending on topology
    if topo == "dc_parallel":
        r_eq = (r1 * r2) / (r1 + r2)
        current_i = (emf / (r_eq + r_int)) if sw_closed else 0.0
        u_term = current_i * r_eq
        i1, i2 = u_term / r1, u_term / r2
        y_m = yT + 82.0
        layers.append(f'<line x1="{_fmt(xL)}" y1="{_fmt(yT)}" x2="292" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(f'<line x1="388" y1="{_fmt(yT)}" x2="{_fmt(xR)}" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(_draw_resistor(340.0, yT, 96.0, 28.0, pal["info"], pal["surface"], _elem_attrs("R1", "R₁", f"{r1:.1f} Ω", f"Branch I₁ = {i1:.2f} A", rel_group="r1")))
        # Parallel branch
        bxL, bxR = 232.0, 448.0
        layers.append(f'<line x1="{_fmt(bxL)}" y1="{_fmt(yT)}" x2="{_fmt(bxL)}" y2="{_fmt(y_m)}" stroke="{pal["ink"]}" stroke-width="2.1"/>')
        layers.append(f'<line x1="{_fmt(bxR)}" y1="{_fmt(yT)}" x2="{_fmt(bxR)}" y2="{_fmt(y_m)}" stroke="{pal["ink"]}" stroke-width="2.1"/>')
        layers.append(f'<line x1="{_fmt(bxL)}" y1="{_fmt(y_m)}" x2="292" y2="{_fmt(y_m)}" stroke="{pal["ink"]}" stroke-width="2.1"/>')
        layers.append(f'<line x1="388" y1="{_fmt(y_m)}" x2="{_fmt(bxR)}" y2="{_fmt(y_m)}" stroke="{pal["ink"]}" stroke-width="2.1"/>')
        layers.append(_draw_resistor(340.0, y_m, 96.0, 28.0, pal["ok"], pal["surface"], _elem_attrs("R2", "R₂", f"{r2:.1f} Ω", f"Branch I₂ = {i2:.2f} A", rel_group="r2")))
        layers.append(f'<circle cx="{_fmt(bxL)}" cy="{_fmt(yT)}" r="4.0" fill="{pal["ink"]}"/>')
        layers.append(f'<circle cx="{_fmt(bxR)}" cy="{_fmt(yT)}" r="4.0" fill="{pal["ink"]}"/>')
        layers.append(f'<line x1="{_fmt(xR)}" y1="{_fmt(yT)}" x2="{_fmt(xR)}" y2="{_fmt(yB)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        labels.extend([
            LabelItem("lbl_R1", f"R₁={r1:.0f}Ω", 340.0, yT - 20.0, 0.0, -1.0, 12.5, "info"),
            LabelItem("lbl_R2", f"R₂={r2:.0f}Ω", 340.0, y_m + 20.0, 0.0, 1.0, 12.5, "ok"),
        ])
        z_eff = r_eq + r_int
    elif topo == "dc_series":
        z_eff = r1 + r2 + r_int
        current_i = (emf / z_eff) if sw_closed else 0.0
        layers.append(f'<line x1="{_fmt(xL)}" y1="{_fmt(yT)}" x2="234" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(_draw_resistor(276.0, yT, 84.0, 28.0, pal["info"], pal["surface"], _elem_attrs("R1", "R₁", f"{r1:.1f} Ω", f"U₁ = {current_i*r1:.2f} V", rel_group="r1")))
        layers.append(f'<line x1="318" y1="{_fmt(yT)}" x2="362" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(_draw_resistor(404.0, yT, 84.0, 28.0, pal["ok"], pal["surface"], _elem_attrs("R2", "R₂", f"{r2:.1f} Ω", f"U₂ = {current_i*r2:.2f} V", rel_group="r2")))
        layers.append(f'<line x1="446" y1="{_fmt(yT)}" x2="{_fmt(xR)}" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(f'<line x1="{_fmt(xR)}" y1="{_fmt(yT)}" x2="{_fmt(xR)}" y2="{_fmt(yB)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        labels.extend([
            LabelItem("lbl_R1", f"R₁={r1:.0f}Ω", 276.0, yT - 20.0, 0.0, -1.0, 12.5, "info"),
            LabelItem("lbl_R2", f"R₂={r2:.0f}Ω", 404.0, yT - 20.0, 0.0, -1.0, 12.5, "ok"),
        ])
    elif topo == "rc_circuit":
        z_eff = r1 + r_int
        current_i = (emf / z_eff) if sw_closed else 0.0
        tau_ms = r1 * c_uf * 1e-3
        layers.append(f'<line x1="{_fmt(xL)}" y1="{_fmt(yT)}" x2="242" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(_draw_resistor(288.0, yT, 92.0, 28.0, pal["info"], pal["surface"], _elem_attrs("R1", "R", f"{r1:.1f} Ω", f"τ = RC = {tau_ms:.2f} ms", rel_group="rc")))
        layers.append(f'<line x1="334" y1="{_fmt(yT)}" x2="406" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(_draw_capacitor(414.0, yT, 16.0, 38.0, pal["ok"], _elem_attrs("C1", "C", f"{c_uf:.0f} μF", f"τ = RC = {tau_ms:.2f} ms", rel_group="rc")))
        layers.append(f'<line x1="422" y1="{_fmt(yT)}" x2="{_fmt(xR)}" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(f'<line x1="{_fmt(xR)}" y1="{_fmt(yT)}" x2="{_fmt(xR)}" y2="{_fmt(yB)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        labels.extend([
            LabelItem("lbl_R", f"R={r1:.0f}Ω", 288.0, yT - 20.0, 0.0, -1.0, 12.5, "info"),
            LabelItem("lbl_C", f"C={c_uf:.0f}μF", 414.0, yT - 26.0, 0.0, -1.0, 12.5, "ok"),
        ])
    else:
        # RLC Series circuit
        omega = 2.0 * math.pi * freq
        xl = omega * (l_mh * 1e-3)
        xc = 1.0 / (omega * (c_uf * 1e-6))
        z_eff = math.hypot(r1, xl - xc)
        current_i = (emf / z_eff) if sw_closed else 0.0
        layers.append(f'<line x1="{_fmt(xL)}" y1="{_fmt(yT)}" x2="216" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(_draw_resistor(256.0, yT, 80.0, 28.0, pal["info"], pal["surface"], _elem_attrs("R1", "R", f"{r1:.1f} Ω", f"Z = {z_eff:.2f} Ω", rel_group="rlc")))
        layers.append(f'<line x1="296" y1="{_fmt(yT)}" x2="330" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(_draw_inductor(330.0, 406.0, yT, 4, pal["warn"], _elem_attrs("L1", "L", f"{l_mh:.0f} mH", f"X_L = {xl:.2f} Ω", rel_group="rlc")))
        layers.append(f'<line x1="406" y1="{_fmt(yT)}" x2="447" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(_draw_capacitor(454.0, yT, 14.0, 38.0, pal["ok"], _elem_attrs("C1", "C", f"{c_uf:.0f} μF", f"X_C = {xc:.2f} Ω", rel_group="rlc")))
        layers.append(f'<line x1="461" y1="{_fmt(yT)}" x2="{_fmt(xR)}" y2="{_fmt(yT)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        layers.append(f'<line x1="{_fmt(xR)}" y1="{_fmt(yT)}" x2="{_fmt(xR)}" y2="{_fmt(yB)}" stroke="{pal["ink"]}" stroke-width="2.2"/>')
        labels.extend([
            LabelItem("lbl_R", f"R={r1:.0f}Ω", 256.0, yT - 20.0, 0.0, -1.0, 12.5, "info"),
            LabelItem("lbl_L", f"L={l_mh:.0f}mH", 368.0, yT - 22.0, 0.0, -1.0, 12.5, "warn"),
            LabelItem("lbl_C", f"C={c_uf:.0f}μF", 454.0, yT - 26.0, 0.0, -1.0, 12.5, "ok"),
        ])

    segs.extend([(xL, yT, xR, yT), (xR, yT, xR, yB)])
    # Current direction arrows along top-left & right rails when switch is closed
    if sw_closed and current_i > 1e-6:
        layers.append(_vector_arrow(xL + 10.0, yT - 18.0, xL + 44.0, yT - 18.0, pal["risk"], stroke_w=2.1, head_sz=8.5, extra=_elem_attrs("curr_I", "I", f"{current_i:.2f} A", "Conventional current direction", rel_group="current")))
        layers.append(_mid_arrow(xR, yT + 40.0, xR, yB - 40.0, pal["risk"], t=0.52, sz=9.0))
        labels.append(LabelItem("lbl_I", f"I={current_i:.2f}A", xR + 48.0, mid_y, 1.0, 0.0, 12.5, "risk"))

    readouts = [
        {"id": "current", "label_zh": "回路电流 I", "label_en": "Current I", "value": current_i, "text": f"{current_i:.2f} A"},
        {"id": "impedance", "label_zh": "总阻抗/电阻", "label_en": "Total Z/R", "value": z_eff, "text": f"{z_eff:.2f} Ω"},
    ]
    params_meta = [
        {"name": "R", "label": "Resistance R" if en else "电阻 R", "min": 2, "max": max(50, int(round(r1 * 2))), "step": 2, "value": round(r1, 1), "unit": "Ω"},
        {"name": "emf", "label": "Voltage U/E" if en else "电源电压", "min": 3, "max": max(24, int(round(emf * 1.5))), "step": 1, "value": round(emf, 1), "unit": "V"},
    ]
    svg = _finalize_svg(w, h, pal, layers, labels, segs, bboxes, primitive="basic_circuit", params_meta=params_meta)
    return svg, readouts


# ── 5. Uniform Electric / Magnetic Field & Particle Trajectory ───────────────


def render_uniform_em_field(
    params: Mapping[str, Any] | None = None,
    *,
    theme: str = "light",
    lang: str = "zh",
    title: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Render uniform B-field (cross/dot lattice + cyclotron arc) or uniform E-field deflection."""
    _ = title
    p = {**PHYSICS_PRIMITIVE_SPECS["em_field"]["defaults"], **(dict(params) if params else {})}
    pal = _pal(theme)
    en = str(lang).lower().startswith("en")
    mode = str(p.get("mode") or "magnetic_cyclotron").strip().lower()
    field_dir = str(p.get("field_dir") or "in").strip().lower()
    q = _num(p, "q", 1.0)
    if abs(q) < 1e-9:
        q = 1.0
    m = max(0.05, _num(p, "m", 1.0))
    v0 = max(0.2, _num(p, "v0", 3.0))
    b_mag = max(0.1, _num(p, "B", 1.5))
    e_mag = max(0.1, _num(p, "E", 2.0))
    deflect_deg = max(35.0, min(180.0, _num(p, "deflect_deg", 180.0)))

    w, h = 660.0, 420.0
    layers: list[str] = []
    segs: list[tuple[float, float, float, float]] = []
    bboxes: list[tuple[float, float, float, float]] = []
    labels: list[LabelItem] = []

    if mode == "electric_deflection":
        # Parallel capacitor plates + uniform downward E-field + parabolic trajectory
        px0, px1 = 152.0, 488.0
        y_top, y_bot = 104.0, 314.0
        y_mid = 0.5 * (y_top + y_bot)
        plate_l = max(0.5, _num(p, "plate_length", 4.0))
        accel_e = (q * e_mag) / m
        t_flight = plate_l / v0
        y_deflect = 0.5 * accel_e * t_flight * t_flight

        layers.append(f'<rect x="{_fmt(px0)}" y="{_fmt(y_top - 8)}" width="{_fmt(px1 - px0)}" height="8" rx="2" fill="{pal["risk"]}" fill-opacity="0.78"/>')
        layers.append(f'<rect x="{_fmt(px0)}" y="{_fmt(y_bot)}" width="{_fmt(px1 - px0)}" height="8" rx="2" fill="{pal["info"]}" fill-opacity="0.78"/>')
        # Dashed horizontal midline axis
        layers.append(f'<line x1="{_fmt(px0)}" y1="{_fmt(y_mid)}" x2="{_fmt(px1 + 12)}" y2="{_fmt(y_mid)}" stroke="{pal["muted"]}" stroke-width="1.25" stroke-dasharray="5 4" data-aux="true"/>')
        for k in range(6):
            fx = px0 + (k + 0.5) * (px1 - px0) / 6.0
            layers.append(_vector_arrow(fx, y_top + 14.0, fx, y_bot - 14.0, pal["border_bright"], stroke_w=1.2, head_sz=6.5, extra=' opacity="0.55" data-aux="true"'))
        # Parabolic path
        sign_y = 1.0 if q > 0 else -1.0
        max_px_d = min(84.0, max(36.0, abs(y_deflect) * 26.0))
        pts: list[tuple[float, float]] = []
        for i in range(41):
            u = i / 40.0
            pts.append((px0 + u * (px1 - px0), y_mid + sign_y * max_px_d * (u * u)))
        d_path = f"M{_fmt(pts[0][0])},{_fmt(pts[0][1])} " + " ".join(f"L{_fmt(x)},{_fmt(y)}" for x, y in pts[1:])
        layers.append(f'<line x1="{_fmt(px0 - 52)}" y1="{_fmt(y_mid)}" x2="{_fmt(px0)}" y2="{_fmt(y_mid)}" stroke="{pal["accent"]}" stroke-width="2.4"/>')
        layers.append(_vector_arrow(px0 - 52.0, y_mid, px0 - 6.0, y_mid, pal["accent"], stroke_w=2.4, head_sz=9.0, extra=_elem_attrs("vec_v0", "v₀", f"{v0:.2f} m/s", "Horizontal entry velocity", rel_group="kin")))
        layers.append(f'<path d="{d_path}" fill="none" stroke="{pal["accent"]}" stroke-width="2.6" stroke-linecap="round" {_elem_attrs("parab_path", "Trajectory", f"y = {abs(y_deflect):.2f} m", "Parabolic electric deflection", rel_group="kin")}/>')
        ex, ey = pts[-1]
        layers.append(f'<line x1="{_fmt(ex)}" y1="{_fmt(y_mid)}" x2="{_fmt(ex)}" y2="{_fmt(ey)}" stroke="{pal["ok"]}" stroke-width="1.5" stroke-dasharray="4 3" data-aux="true"/>')
        layers.append(f'<circle cx="{_fmt(ex)}" cy="{_fmt(ey)}" r="4.5" fill="{pal["ok"]}" stroke="{pal["surface"]}" stroke-width="1.5"/>')
        labels.extend([
            LabelItem("lbl_plus", "+", px0 - 16.0, y_top - 4.0, -1.0, 0.0, 13.0, "risk"),
            LabelItem("lbl_minus", "−", px0 - 16.0, y_bot + 4.0, -1.0, 0.0, 13.0, "info"),
            LabelItem("lbl_E", f"E={e_mag:.1f}", px1 + 26.0, y_mid - 26.0, 1.0, -0.4, 13.0, "info"),
            LabelItem("lbl_v0", f"v₀={v0:.1f}", px0 - 30.0, y_mid - 16.0, 0.0, -1.0, 12.5, "accent"),
            LabelItem("lbl_exit", f"y={abs(y_deflect):.2f}", ex + 20.0, 0.5 * (y_mid + ey), 1.0, 0.2, 12.5, "ok"),
        ])
        bboxes.append((px0 - 56.0, y_top - 12.0, px1 + 56.0, y_bot + 14.0))
        readouts = [
            {"id": "deflect", "label_zh": "偏转位移 y", "label_en": "Deflection y", "value": abs(y_deflect), "text": f"{abs(y_deflect):.2f} m"},
            {"id": "accel", "label_zh": "电场加速度 a", "label_en": "E-field accel", "value": abs(accel_e), "text": f"{abs(accel_e):.2f} m/s²"},
        ]
        params_meta = [
            {"name": "v0", "label": "Speed v₀" if en else "入射速度 v₀", "min": 1.0, "max": 8.0, "step": 0.25, "value": round(v0, 2), "unit": "m/s"},
            {"name": "E", "label": "Field E" if en else "电场强度 E", "min": 0.5, "max": 6.0, "step": 0.25, "value": round(e_mag, 2), "unit": "V/m"},
        ]
        label_elem_attrs = {
            "lbl_v0": _elem_attrs("vec_v0", "v₀", f"{v0:.2f} m/s", "Horizontal entry velocity", rel_group="kin"),
            "lbl_exit": _elem_attrs("parab_path", "Trajectory", f"y = {abs(y_deflect):.2f} m", "Parabolic electric deflection", rel_group="kin"),
        }
    else:
        # Uniform Magnetic Field with × / · lattice + exact Left-Hand Rule F_L = q (v × B)
        # Physics coords: +x right, +y up, +z out of page ('out' -> Bz>0, 'in' -> Bz<0).
        # Entry velocity v0 is upward (+y): F_L = q*(v0 ĵ × Bz k̂) = (q * v0 * Bz) î.
        # Therefore q*Bz < 0 (e.g. q>0 in B⊗, or q<0 in B⊙) bends LEFT (CCW in SVG y-down);
        # q*Bz > 0 (e.g. q<0 in B⊗, or q>0 in B⊙) bends RIGHT (CW in SVG y-down).
        r_phys = (m * v0) / (abs(q) * b_mag)
        period = (2.0 * math.pi * m) / (abs(q) * b_mag)
        bz_sign = 1.0 if field_dir == "out" else -1.0
        curves_left = (q * bz_sign) < 0.0

        fx0, fy0, fx1, fy1 = 96.0, 48.0, 564.0, 316.0
        layers.append(
            f'<rect x="{_fmt(fx0)}" y="{_fmt(fy0)}" width="{_fmt(fx1 - fx0)}" height="{_fmt(fy1 - fy0)}" '
            f'rx="8" fill="{pal["info"]}" fill-opacity="0.05" stroke="{pal["border_bright"]}" stroke-width="1.4" stroke-dasharray="6 4"/>'
        )
        bboxes.append((fx0, fy0, fx1, fy1))

        # Horizontally centered semicircle; entry O is on the RIGHT when curving left (CCW) or LEFT when curving right (CW)
        r_px = max(92.0, min(144.0, r_phys * 68.0))
        cx, cy = 0.5 * (fx0 + fx1), fy1
        ox, oy = (cx + r_px, fy1) if curves_left else (cx - r_px, fy1)

        # Uniform B-field lattice (× for into-page, · for out-of-page)
        nx_g, ny_g = 6, 4
        dx_g = (fx1 - fx0) / (nx_g + 1)
        dy_g = (fy1 - fy0) / (ny_g + 1)
        for ix in range(1, nx_g + 1):
            for iy in range(1, ny_g + 1):
                gx = fx0 + ix * dx_g
                gy = fy0 + iy * dy_g
                if math.hypot(gx - cx, gy - cy) < 22.0:
                    continue
                if field_dir == "out":
                    layers.append(f'<circle cx="{_fmt(gx)}" cy="{_fmt(gy)}" r="7.5" fill="none" stroke="{pal["info"]}" stroke-width="1.1" opacity="0.45" data-aux="true"/>')
                    layers.append(f'<circle cx="{_fmt(gx)}" cy="{_fmt(gy)}" r="2.2" fill="{pal["info"]}" opacity="0.6" data-aux="true"/>')
                else:
                    s = 5.2
                    layers.append(
                        f'<path d="M{_fmt(gx - s)},{_fmt(gy - s)} L{_fmt(gx + s)},{_fmt(gy + s)} '
                        f'M{_fmt(gx + s)},{_fmt(gy - s)} L{_fmt(gx - s)},{_fmt(gy + s)}" '
                        f'stroke="{pal["info"]}" stroke-width="1.25" stroke-linecap="round" opacity="0.48" data-aux="true"/>'
                    )

        # Dashed guide circle (auxiliary)
        layers.append(
            f'<circle cx="{_fmt(cx)}" cy="{_fmt(cy)}" r="{_fmt(r_px)}" fill="none" '
            f'stroke="{pal["muted"]}" stroke-width="1.35" stroke-dasharray="5 4" data-aux="true"/>'
        )

        # Solid particle arc following exact Lorentz curvature
        if curves_left:
            a_start = 0.0
            a_end = -math.radians(deflect_deg)
            sweep_flag = 0
        else:
            a_start = math.pi
            a_end = math.pi + math.radians(deflect_deg)
            sweep_flag = 1
        ex = cx + r_px * math.cos(a_end)
        ey = cy + r_px * math.sin(a_end)
        large = 1 if deflect_deg > 180.0 else 0
        layers.append(
            f'<path d="M{_fmt(ox)},{_fmt(oy)} A{_fmt(r_px)},{_fmt(r_px)} 0 {large} {sweep_flag} {_fmt(ex)},{_fmt(ey)}" '
            f'fill="none" stroke="{pal["accent"]}" stroke-width="2.8" stroke-linecap="round" '
            f'{_elem_attrs("arc_orbit", "R", f"R = {r_phys:.2f} m", "Cyclotron orbit R = mv/(|q|B)", rel_group="orbit")}/>'
        )
        for k in range(12):
            aa = a_start + (a_end - a_start) * (k / 12.0)
            ab = a_start + (a_end - a_start) * ((k + 1) / 12.0)
            segs.append((cx + r_px * math.cos(aa), cy + r_px * math.sin(aa), cx + r_px * math.cos(ab), cy + r_px * math.sin(ab)))

        # Mid-orbit particle P with tangent velocity v and inward Lorentz force F_L ⊥ v
        a_mid = a_start + 0.42 * (a_end - a_start)
        px_m = cx + r_px * math.cos(a_mid)
        py_m = cy + r_px * math.sin(a_mid)
        if curves_left:
            # Decreasing angle in SVG y-down: d/da(cos a, sin a) = (-sin a, cos a), negated -> (sin a, -cos a)
            tx_u, ty_u = math.sin(a_mid), -math.cos(a_mid)
        else:
            tx_u, ty_u = -math.sin(a_mid), math.cos(a_mid)
        rx_u, ry_u = -math.cos(a_mid), -math.sin(a_mid)

        # Entry velocity v0 arrow at O (upward into B-field)
        layers.append(_vector_arrow(ox, oy + 48.0, ox, oy - 34.0, pal["ok"], stroke_w=2.3, head_sz=9.0, extra=_elem_attrs("vec_v0", "v₀", f"{v0:.2f} m/s", "Entry velocity perpendicular to B", rel_group="kin")))
        # Velocity tangent v and Lorentz force F_L at P
        v_tip = (px_m + 62.0 * tx_u, py_m + 62.0 * ty_u)
        fl_tip = (px_m + 52.0 * rx_u, py_m + 52.0 * ry_u)
        lorentz_dir_desc = "Left-hand rule F_L = q(v×B) ⊥ v (CCW)" if curves_left else "Left-hand rule F_L = q(v×B) ⊥ v (CW)"
        layers.append(_vector_arrow(px_m, py_m, v_tip[0], v_tip[1], pal["ok"], stroke_w=2.3, head_sz=9.0, extra=_elem_attrs("vec_v", "v", f"{v0:.2f} m/s", "Constant speed tangent velocity", rel_group="kin")))
        layers.append(_vector_arrow(px_m, py_m, fl_tip[0], fl_tip[1], pal["risk"], stroke_w=2.4, head_sz=9.5, extra=_elem_attrs("vec_FL", "F_L = qvB", f"{abs(q)*v0*b_mag:.2f} N", lorentz_dir_desc, rel_group="orbit")))
        layers.append(_right_angle_mark(px_m, py_m, tx_u, ty_u, rx_u, ry_u, pal["muted"], sz=9.0, extra=' data-aux="true"'))
        # Radius lines C-O and C-E
        layers.append(f'<line x1="{_fmt(cx)}" y1="{_fmt(cy)}" x2="{_fmt(ox)}" y2="{_fmt(oy)}" stroke="{pal["info"]}" stroke-width="1.8" stroke-dasharray="4 3" data-aux="true"/>')
        layers.append(f'<line x1="{_fmt(cx)}" y1="{_fmt(cy)}" x2="{_fmt(ex)}" y2="{_fmt(ey)}" stroke="{pal["info"]}" stroke-width="1.8" stroke-dasharray="4 3" data-aux="true"/>')
        segs.extend([(cx, cy, ox, oy), (cx, cy, ex, ey), (px_m, py_m, v_tip[0], v_tip[1]), (px_m, py_m, fl_tip[0], fl_tip[1]), (ox, oy + 48.0, ox, oy - 34.0)])

        # Deflection angle arc at center C
        arc_span = min(175.0, deflect_deg)
        if curves_left:
            arc_c, _ = _angle_arc_svg(cx, cy, 0.0, -arc_span, 26.0, pal["accent"], stroke_w=1.5, extra=' data-aux="true"')
            for k in range(6):
                ca = -math.radians(arc_span) * (k / 6.0)
                cb = -math.radians(arc_span) * ((k + 1) / 6.0)
                segs.append((cx + 26.0 * math.cos(ca), cy + 26.0 * math.sin(ca), cx + 26.0 * math.cos(cb), cy + 26.0 * math.sin(cb)))
        else:
            arc_c, _ = _angle_arc_svg(cx, cy, 180.0, 180.0 + arc_span, 26.0, pal["accent"], stroke_w=1.5, extra=' data-aux="true"')
            for k in range(6):
                ca = math.pi + math.radians(arc_span) * (k / 6.0)
                cb = math.pi + math.radians(arc_span) * ((k + 1) / 6.0)
                segs.append((cx + 26.0 * math.cos(ca), cy + 26.0 * math.sin(ca), cx + 26.0 * math.cos(cb), cy + 26.0 * math.sin(cb)))
        layers.append(arc_c)

        # Key dots: O, C, P, E
        for pt_id, pt_x, pt_y, pt_col, pt_lbl in (
            ("pt_O", ox, oy, pal["ink"], "O"),
            ("pt_C", cx, cy, pal["info"], "C"),
            ("pt_P", px_m, py_m, pal["accent"], "P"),
            ("pt_E", ex, ey, pal["ok"], "E"),
        ):
            layers.append(
                f'<circle cx="{_fmt(pt_x)}" cy="{_fmt(pt_y)}" r="4.2" fill="{pt_col}" stroke="{pal["surface"]}" stroke-width="1.5" '
                f'{_elem_attrs(pt_id, pt_lbl, f"R={r_phys:.2f} m", "Orbit key point", rel_group="orbit")}/>'
            )

        b_sym = "B (⊙)" if field_dir == "out" else "B (⊗)"
        q_tag = f"q={q:+.1f}" if abs(q - round(q)) > 1e-6 else f"q={int(round(q)):+d}"
        fl_mid_x = px_m + 30.0 * rx_u - 18.0 * tx_u
        fl_mid_y = py_m + 30.0 * ry_u - 18.0 * ty_u
        if curves_left:
            labels.extend([
                LabelItem("lbl_B", f"{b_sym}={b_mag:.1f}T ({q_tag})", fx0 + 78.0, fy0 + 22.0, 0.5, 0.5, 13.0, "info"),
                LabelItem("lbl_O", "O", ox + 14.0, oy - 12.0, 1.0, -0.6, 13.0, "ink"),
                LabelItem("lbl_C", "C", cx, cy + 16.0, 0.0, 1.0, 13.0, "info"),
                LabelItem("lbl_E", "E", ex - 16.0, ey + 10.0, -1.0, 0.5, 13.0, "ok"),
                LabelItem("lbl_R", f"R={r_phys:.2f}", 0.5 * (cx + ox), cy - 12.0, 0.0, -1.0, 12.5, "info"),
                LabelItem("lbl_v0", "v₀", ox + 20.0, oy + 26.0, 1.0, 0.3, 12.5, "ok"),
                LabelItem("lbl_v", "v", v_tip[0], v_tip[1], tx_u, ty_u, 12.5, "ok"),
                LabelItem("lbl_FL", "F_L", fl_mid_x, fl_mid_y, -tx_u, -ty_u, 12.5, "risk"),
                LabelItem("lbl_th", f"θ={deflect_deg:.0f}°", cx - 44.0, cy - 32.0, -0.8, -0.6, 12.0, "accent"),
            ])
        else:
            labels.extend([
                LabelItem("lbl_B", f"{b_sym}={b_mag:.1f}T ({q_tag})", fx1 - 78.0, fy0 + 22.0, -0.5, 0.5, 13.0, "info"),
                LabelItem("lbl_O", "O", ox - 14.0, oy - 12.0, -1.0, -0.6, 13.0, "ink"),
                LabelItem("lbl_C", "C", cx, cy + 16.0, 0.0, 1.0, 13.0, "info"),
                LabelItem("lbl_E", "E", ex + 16.0, ey + 10.0, 1.0, 0.5, 13.0, "ok"),
                LabelItem("lbl_R", f"R={r_phys:.2f}", 0.5 * (cx + ox), cy - 12.0, 0.0, -1.0, 12.5, "info"),
                LabelItem("lbl_v0", "v₀", ox - 20.0, oy + 26.0, -1.0, 0.3, 12.5, "ok"),
                LabelItem("lbl_v", "v", v_tip[0], v_tip[1], tx_u, ty_u, 12.5, "ok"),
                LabelItem("lbl_FL", "F_L", fl_mid_x, fl_mid_y, -tx_u, -ty_u, 12.5, "risk"),
                LabelItem("lbl_th", f"θ={deflect_deg:.0f}°", cx + 44.0, cy - 32.0, 0.8, -0.6, 12.0, "accent"),
            ])
        label_elem_attrs = {
            "lbl_v0": _elem_attrs("vec_v0", "v₀", f"{v0:.2f} m/s", "Entry velocity perpendicular to B", rel_group="kin"),
            "lbl_v": _elem_attrs("vec_v", "v", f"{v0:.2f} m/s", "Constant speed tangent velocity", rel_group="kin"),
            "lbl_FL": _elem_attrs("vec_FL", "F_L = qvB", f"{abs(q)*v0*b_mag:.2f} N", lorentz_dir_desc, rel_group="orbit"),
            "lbl_R": _elem_attrs("arc_orbit", "R", f"R = {r_phys:.2f} m", "Cyclotron orbit R = mv/(|q|B)", rel_group="orbit"),
        }
        readouts = [
            {"id": "radius", "label_zh": "回旋半径 R", "label_en": "Cyclotron R", "value": r_phys, "text": f"{r_phys:.2f} m"},
            {"id": "period", "label_zh": "回旋周期 T", "label_en": "Period T", "value": period, "text": f"{period:.2f} s"},
        ]
        params_meta = [
            {"name": "v0", "label": "Speed v₀" if en else "入射速度 v₀", "min": 1.0, "max": 6.0, "step": 0.25, "value": round(v0, 2), "unit": "m/s"},
            {"name": "B", "label": "Field B" if en else "磁感应强度 B", "min": 0.5, "max": 3.5, "step": 0.1, "value": round(b_mag, 2), "unit": "T"},
        ]

    svg = _finalize_svg(w, h, pal, layers, labels, segs, bboxes, primitive="em_field", params_meta=params_meta, label_elem_attrs=label_elem_attrs)
    return svg, readouts


# ── 6. Optical Lens & Snell Refraction ───────────────────────────────────────


def render_optics_lens_refraction(
    params: Mapping[str, Any] | None = None,
    *,
    theme: str = "light",
    lang: str = "zh",
    title: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Render thin biconvex/biconcave lens 3-ray diagram or Snell refraction interface."""
    _ = title
    p = {**PHYSICS_PRIMITIVE_SPECS["optics_lens"]["defaults"], **(dict(params) if params else {})}
    pal = _pal(theme)
    en = str(lang).lower().startswith("en")
    mode = str(p.get("mode") or "convex_lens").strip().lower()

    w, h = 680.0, 400.0
    layers: list[str] = []
    segs: list[tuple[float, float, float, float]] = []
    bboxes: list[tuple[float, float, float, float]] = []
    labels: list[LabelItem] = []

    if mode == "snell_refraction":
        n1 = max(1.0, _num(p, "n1", 1.0))
        n2 = max(1.0, _num(p, "n2", 1.5))
        th1_deg = max(5.0, min(82.0, _num(p, "theta1_deg", 45.0)))
        th1 = math.radians(th1_deg)
        sin_th2 = (n1 / n2) * math.sin(th1)
        tir = sin_th2 > 1.0 + 1e-9
        th2_deg = 90.0 if tir else math.degrees(math.asin(min(1.0, sin_th2)))
        th2 = math.radians(th2_deg)

        ix, iy = 340.0, 200.0
        # Media background split
        layers.append(f'<rect x="64" y="{_fmt(iy)}" width="552" height="156" fill="{pal["info"]}" fill-opacity="0.09" stroke="none"/>')
        layers.append(f'<line x1="64" y1="{_fmt(iy)}" x2="616" y2="{_fmt(iy)}" stroke="{pal["ink"]}" stroke-width="2.0"/>')
        # Normal dashed line
        layers.append(f'<line x1="{_fmt(ix)}" y1="48" x2="{_fmt(ix)}" y2="356" stroke="{pal["muted"]}" stroke-width="1.4" stroke-dasharray="5 4" data-aux="true"/>')
        ray_len = 148.0
        inc_x, inc_y = ix - ray_len * math.sin(th1), iy - ray_len * math.cos(th1)
        ref_x, ref_y = ix + ray_len * math.sin(th1), iy - ray_len * math.cos(th1)
        layers.append(f'<line x1="{_fmt(inc_x)}" y1="{_fmt(inc_y)}" x2="{_fmt(ix)}" y2="{_fmt(iy)}" stroke="{pal["accent"]}" stroke-width="2.5" {_elem_attrs("ray_inc", "θ₁", f"{th1_deg:.1f}°", "Incident ray", rel_group="snell")}/>')
        layers.append(_mid_arrow(inc_x, inc_y, ix, iy, pal["accent"], t=0.55, sz=9.0))
        layers.append(f'<line x1="{_fmt(ix)}" y1="{_fmt(iy)}" x2="{_fmt(ref_x)}" y2="{_fmt(ref_y)}" stroke="{pal["muted"]}" stroke-width="1.6" stroke-dasharray="5 4" data-aux="true"/>')
        layers.append(_mid_arrow(ix, iy, ref_x, ref_y, pal["muted"], t=0.55, sz=7.5, extra=' data-aux="true"'))
        segs.extend([(inc_x, inc_y, ix, iy), (ix, iy, ref_x, ref_y), (ix, 48.0, ix, 356.0)])
        a1_svg, a1_lbl = _angle_arc_svg(ix, iy, -90.0 - th1_deg, -90.0, 44.0, pal["accent"], stroke_w=1.6)
        layers.append(a1_svg)
        labels.extend([
            LabelItem("lbl_n1", f"n₁={n1:.2f}", 118.0, 96.0, 0.0, 0.0, 13.0, "ink"),
            LabelItem("lbl_n2", f"n₂={n2:.2f}", 118.0, 306.0, 0.0, 0.0, 13.0, "info"),
            LabelItem("lbl_th1", f"θ₁={th1_deg:.1f}°", a1_lbl[0], a1_lbl[1], -0.6, -0.8, 12.5, "accent"),
        ])
        if not tir:
            tr_x, tr_y = ix + ray_len * math.sin(th2), iy + ray_len * math.cos(th2)
            layers.append(f'<line x1="{_fmt(ix)}" y1="{_fmt(iy)}" x2="{_fmt(tr_x)}" y2="{_fmt(tr_y)}" stroke="{pal["ok"]}" stroke-width="2.5" {_elem_attrs("ray_refr", "θ₂", f"{th2_deg:.1f}°", "n₁ sinθ₁ = n₂ sinθ₂", rel_group="snell")}/>')
            layers.append(_mid_arrow(ix, iy, tr_x, tr_y, pal["ok"], t=0.55, sz=9.0))
            segs.append((ix, iy, tr_x, tr_y))
            a2_svg, a2_lbl = _angle_arc_svg(ix, iy, 90.0 - th2_deg, 90.0, 48.0, pal["ok"], stroke_w=1.6)
            layers.append(a2_svg)
            labels.append(LabelItem("lbl_th2", f"θ₂={th2_deg:.1f}°", a2_lbl[0], a2_lbl[1], 0.6, 0.8, 12.5, "ok"))
        bboxes.append((64.0, 48.0, 616.0, 356.0))
        readouts = [
            {"id": "theta1", "label_zh": "入射角 θ₁", "label_en": "Incident θ₁", "value": th1_deg, "text": f"{th1_deg:.1f}°"},
            {"id": "theta2", "label_zh": "折射角 θ₂", "label_en": "Refracted θ₂", "value": th2_deg, "text": "全反射" if (tir and not en) else ("TIR" if tir else f"{th2_deg:.1f}°")},
        ]
        params_meta = [
            {"name": "theta1_deg", "label": "Incident θ₁" if en else "入射角 θ₁", "min": 10, "max": 80, "step": 1, "value": round(th1_deg, 1), "unit": "°"},
            {"name": "n2", "label": "Index n₂" if en else "折射率 n₂", "min": 1.0, "max": 2.4, "step": 0.05, "value": round(n2, 2), "unit": ""},
        ]
    else:
        is_concave = mode == "concave_lens"
        f_abs = max(0.6, abs(_num(p, "f", 2.0)))
        f_signed = -f_abs if is_concave else f_abs
        u = max(0.4, _num(p, "u", 3.6))
        if not is_concave and abs(u - f_abs) < 0.08:
            u = f_abs + 0.5
        h_obj = max(0.4, min(2.4, _num(p, "h_obj", 1.3)))
        v = (u * f_signed) / (u - f_signed)
        h_img = -h_obj * (v / u)
        is_virtual = v < 0.0

        # Dynamic world-to-pixel framing so object, focal points & image all stay nicely framed!
        x_world_min = min(-u, -2.0 * f_abs, v if is_virtual else -u) - 0.85
        x_world_max = max(2.0 * f_abs, v if not is_virtual else 2.2 * f_abs) + 0.85
        y_world_lim = max(h_obj, abs(h_img), 1.65) + 0.55
        inner_w, inner_h = w - 88.0, h - 76.0
        sx = inner_w / max(1e-6, x_world_max - x_world_min)
        sy = inner_h / max(1e-6, 2.0 * y_world_lim)
        scale = min(sx, sy * 1.15)
        ox = 48.0 + (0.0 - x_world_min) * (inner_w / (x_world_max - x_world_min))
        oy = h * 0.52

        def _px(wx: float, wy: float) -> tuple[float, float]:
            return (ox + wx * (inner_w / (x_world_max - x_world_min)), oy - wy * min(sy, scale * 1.15))

        # Principal optical axis
        ax_l, ax_r = 44.0, w - 44.0
        layers.append(f'<line x1="{_fmt(ax_l)}" y1="{_fmt(oy)}" x2="{_fmt(ax_r)}" y2="{_fmt(oy)}" stroke="{pal["border_bright"]}" stroke-width="1.4" data-role="axis"/>')
        segs.append((ax_l, oy, ax_r, oy))

        # Double-convex or double-concave lens profile centered at (ox, oy)
        lens_hh = min(132.0, max(82.0, abs(_px(0.0, h_obj)[1] - oy) * 1.48))
        bulge = 18.0
        if is_concave:
            lens_d = (
                f"M{_fmt(ox - 12)},{_fmt(oy - lens_hh)} L{_fmt(ox + 12)},{_fmt(oy - lens_hh)} "
                f"Q{_fmt(ox + 3)},{_fmt(oy)} {_fmt(ox + 12)},{_fmt(oy + lens_hh)} "
                f"L{_fmt(ox - 12)},{_fmt(oy + lens_hh)} Q{_fmt(ox - 3)},{_fmt(oy)} {_fmt(ox - 12)},{_fmt(oy - lens_hh)} Z"
            )
        else:
            lens_d = (
                f"M{_fmt(ox)},{_fmt(oy - lens_hh)} Q{_fmt(ox + bulge)},{_fmt(oy)} {_fmt(ox)},{_fmt(oy + lens_hh)} "
                f"Q{_fmt(ox - bulge)},{_fmt(oy)} {_fmt(ox)},{_fmt(oy - lens_hh)} Z"
            )
        layers.append(
            f'<path d="{lens_d}" fill="{pal["info"]}" fill-opacity="0.14" stroke="{pal["info"]}" stroke-width="2.2" '
            f'{_elem_attrs("lens", "Lens", f"f = {f_signed:+.1f}", "Thin lens 1/u + 1/v = 1/f", rel_group="optics")}/>'
        )
        layers.append(f'<line x1="{_fmt(ox)}" y1="{_fmt(oy - lens_hh - 10)}" x2="{_fmt(ox)}" y2="{_fmt(oy + lens_hh + 10)}" stroke="{pal["info"]}" stroke-width="1.1" stroke-dasharray="4 3" data-aux="true"/>')

        # Focal ticks F1, F2, 2F1, 2F2
        for fx_w, flbl in ((-2 * f_abs, "2F₁"), (-f_abs, "F₁"), (f_abs, "F₂"), (2 * f_abs, "2F₂")):
            fpx, fpy = _px(fx_w, 0.0)
            if ax_l + 8.0 <= fpx <= ax_r - 8.0:
                layers.append(f'<circle cx="{_fmt(fpx)}" cy="{_fmt(fpy)}" r="3.4" fill="{pal["info"]}"/>')
                labels.append(LabelItem(f"lbl_{flbl}", flbl, fpx, fpy + 12.0, 0.0, 1.0, 12.0, "muted"))
        layers.append(f'<circle cx="{_fmt(ox)}" cy="{_fmt(oy)}" r="3.2" fill="{pal["ink"]}"/>')
        labels.append(LabelItem("lbl_O", "O", ox - 10.0, oy + 12.0, -0.8, 0.8, 12.5, "ink"))

        # Object arrow AB & Image arrow A'B'
        ob = _px(-u, 0.0)
        ot = _px(-u, h_obj)
        ib = _px(v, 0.0)
        it = _px(v, h_img)
        hit1 = _px(0.0, h_obj)
        hit3 = _px(0.0, h_img)

        layers.append(_vector_arrow(ob[0], ob[1], ot[0], ot[1], pal["ink"], stroke_w=2.6, head_sz=10.0, extra=_elem_attrs("obj_AB", "AB", f"u={u:.1f}, h={h_obj:.1f}", "Object", rel_group="optics")))
        layers.append(_vector_arrow(ib[0], ib[1], it[0], it[1], pal["ok"], stroke_w=2.6, dashed=is_virtual, head_sz=10.0, extra=_elem_attrs("img_AB", "A'B'", f"v={v:.2f}, M={-v/u:+.2f}", "Virtual upright image" if is_virtual else "Real inverted image", rel_group="optics")))
        segs.extend([(ob[0], ob[1], ot[0], ot[1]), (ib[0], ib[1], it[0], it[1])])

        # Principal rays (with mid-ray arrowheads)
        # Ray 1: parallel to optical axis -> lens hit1 -> refracted through F2 (or diverging from F1) -> through image tip
        layers.append(f'<line x1="{_fmt(ot[0])}" y1="{_fmt(ot[1])}" x2="{_fmt(hit1[0])}" y2="{_fmt(hit1[1])}" stroke="{pal["accent"]}" stroke-width="2.0"/>')
        layers.append(_mid_arrow(ot[0], ot[1], hit1[0], hit1[1], pal["accent"], t=0.5, sz=8.0))
        if not is_virtual:
            layers.append(f'<line x1="{_fmt(hit1[0])}" y1="{_fmt(hit1[1])}" x2="{_fmt(it[0])}" y2="{_fmt(it[1])}" stroke="{pal["accent"]}" stroke-width="2.0"/>')
            layers.append(_mid_arrow(hit1[0], hit1[1], it[0], it[1], pal["accent"], t=0.55, sz=8.0))
            segs.extend([(ot[0], ot[1], hit1[0], hit1[1]), (hit1[0], hit1[1], it[0], it[1])])
        else:
            # Real emergent ray going to the right, dashed virtual extension back to it (and to F1 for concave)
            f_ref = _px(f_signed, 0.0)
            dx_r, dy_r = (f_ref[0] - hit1[0], f_ref[1] - hit1[1]) if not is_concave else (hit1[0] - f_ref[0], hit1[1] - f_ref[1])
            rn = max(1e-6, math.hypot(dx_r, dy_r))
            r_end = (hit1[0] + 180.0 * dx_r / rn, hit1[1] + 180.0 * dy_r / rn)
            layers.append(f'<line x1="{_fmt(hit1[0])}" y1="{_fmt(hit1[1])}" x2="{_fmt(r_end[0])}" y2="{_fmt(r_end[1])}" stroke="{pal["accent"]}" stroke-width="2.0"/>')
            layers.append(_mid_arrow(hit1[0], hit1[1], r_end[0], r_end[1], pal["accent"], t=0.55, sz=8.0))
            ext_target = f_ref if is_concave else it
            layers.append(f'<line x1="{_fmt(hit1[0])}" y1="{_fmt(hit1[1])}" x2="{_fmt(ext_target[0])}" y2="{_fmt(ext_target[1])}" stroke="{pal["accent"]}" stroke-width="1.4" stroke-dasharray="5 4" data-aux="true"/>')
            segs.extend([(ot[0], ot[1], hit1[0], hit1[1]), (hit1[0], hit1[1], r_end[0], r_end[1])])

        # Ray 2: straight through optical center O (real ray -> solid; virtual extension -> dashed)
        if not is_virtual:
            layers.append(f'<line x1="{_fmt(ot[0])}" y1="{_fmt(ot[1])}" x2="{_fmt(it[0])}" y2="{_fmt(it[1])}" stroke="{pal["warn"]}" stroke-width="1.9"/>')
            layers.append(_mid_arrow(ot[0], ot[1], it[0], it[1], pal["warn"], t=0.34, sz=7.5))
            layers.append(_mid_arrow(ot[0], ot[1], it[0], it[1], pal["warn"], t=0.74, sz=7.5))
            segs.append((ot[0], ot[1], it[0], it[1]))
        else:
            dx_o, dy_o = ox - ot[0], oy - ot[1]
            on = max(1e-6, math.hypot(dx_o, dy_o))
            r2_end = (ox + 165.0 * dx_o / on, oy + 165.0 * dy_o / on)
            layers.append(f'<line x1="{_fmt(ot[0])}" y1="{_fmt(ot[1])}" x2="{_fmt(r2_end[0])}" y2="{_fmt(r2_end[1])}" stroke="{pal["warn"]}" stroke-width="1.8"/>')
            layers.append(_mid_arrow(ot[0], ot[1], r2_end[0], r2_end[1], pal["warn"], t=0.36, sz=7.5))
            layers.append(_mid_arrow(ot[0], ot[1], r2_end[0], r2_end[1], pal["warn"], t=0.76, sz=7.5))
            if not is_concave:
                layers.append(f'<line x1="{_fmt(ot[0])}" y1="{_fmt(ot[1])}" x2="{_fmt(it[0])}" y2="{_fmt(it[1])}" stroke="{pal["warn"]}" stroke-width="1.4" stroke-dasharray="5 4" data-aux="true"/>')

        # Ray 3 (for real convex image): real ray through F1 -> parallel to axis to image tip (solid, toggleable aux)
        if not is_virtual and not is_concave and abs(hit3[1] - oy) <= lens_hh + 12.0:
            layers.append(f'<line x1="{_fmt(ot[0])}" y1="{_fmt(ot[1])}" x2="{_fmt(hit3[0])}" y2="{_fmt(hit3[1])}" stroke="{pal["ok"]}" stroke-width="1.8" data-aux="true"/>')
            layers.append(_mid_arrow(ot[0], ot[1], hit3[0], hit3[1], pal["ok"], t=0.52, sz=7.5, extra=' data-aux="true"'))
            layers.append(f'<line x1="{_fmt(hit3[0])}" y1="{_fmt(hit3[1])}" x2="{_fmt(it[0])}" y2="{_fmt(it[1])}" stroke="{pal["ok"]}" stroke-width="1.8" data-aux="true"/>')
            layers.append(_mid_arrow(hit3[0], hit3[1], it[0], it[1], pal["ok"], t=0.54, sz=7.5, extra=' data-aux="true"'))
            segs.extend([(ot[0], ot[1], hit3[0], hit3[1]), (hit3[0], hit3[1], it[0], it[1])])

        labels.extend([
            LabelItem("lbl_A", "A", ob[0], ob[1] + 12.0, 0.0, 1.0, 12.5, "ink"),
            LabelItem("lbl_B", "B", ot[0], ot[1] - 10.0, 0.0, -1.0, 13.0, "ink"),
            LabelItem("lbl_Ap", "A'", ib[0], ib[1] + (-12.0 if h_img < 0 else 12.0), 0.0, -1.0 if h_img < 0 else 1.0, 12.5, "ok"),
            LabelItem("lbl_Bp", "B'", it[0], it[1] + (12.0 if h_img < 0 else -12.0), 0.0, 1.0 if h_img < 0 else -1.0, 13.0, "ok"),
        ])
        bboxes.append((ax_l, oy - lens_hh - 14.0, ax_r, oy + lens_hh + 14.0))
        readouts = [
            {"id": "v_img", "label_zh": "像距 v", "label_en": "Image dist v", "value": v, "text": f"{v:.2f}"},
            {"id": "mag", "label_zh": "放大率 |M|", "label_en": "Mag |M|", "value": abs(v / u), "text": f"{abs(v / u):.2f}×"},
        ]
        params_meta = [
            {"name": "u", "label": "Object u" if en else "物距 u", "min": 1.0, "max": 6.0, "step": 0.2, "value": round(u, 2), "unit": ""},
            {"name": "f", "label": "Focal f" if en else "焦距 f", "min": 1.0, "max": 3.0, "step": 0.1, "value": round(f_abs, 2), "unit": ""},
        ]

    svg = _finalize_svg(w, h, pal, layers, labels, segs, bboxes, primitive="optics_lens", params_meta=params_meta)
    return svg, readouts


# ── Unified Dispatcher & Self-Contained HTML Host ────────────────────────────


_PRIMITIVE_BUILDERS: Final[dict[str, Any]] = {
    "inclined_plane": render_inclined_plane_fbd,
    "pulley_rope": render_pulley_rope_system,
    "spring_oscillator": render_harmonic_spring_oscillator,
    "basic_circuit": render_basic_circuit,
    "em_field": render_uniform_em_field,
    "optics_lens": render_optics_lens_refraction,
}


def _pick_alias(raw: Mapping[str, Any], *aliases: str) -> Any:
    for key in aliases:
        if key in raw and raw[key] is not None:
            return raw[key]
    return None


def normalize_physics_params(
    primitive: str,
    params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize common LLM physics parameter aliases & nested dicts into canonical keys.

    Prevents silent fallback to hardcoded defaults when an LLM emits e.g.
    ``topology="series", r=1, R1=3, R2=6`` or ``incline={"angle_deg":30,"mu":0.2}``.
    """
    key = str(primitive or "").strip().lower()
    raw: dict[str, Any] = dict(params) if params else {}
    out: dict[str, Any] = dict(raw)

    def _set_if_missing(canon: str, *aliases: str) -> None:
        if canon not in out or out[canon] is None:
            val = _pick_alias(raw, *aliases)
            if val is not None:
                out[canon] = val

    if key == "pulley_rope":
        # Flatten nested incline / block specs emitted by LLMs
        incline = raw.get("incline") if isinstance(raw.get("incline"), Mapping) else None
        if incline:
            if "theta_deg" not in out:
                v = _pick_alias(incline, "theta_deg", "angle_deg", "angle", "theta")
                if v is not None:
                    out["theta_deg"] = v
            if "mu" not in out:
                v = _pick_alias(incline, "mu", "friction", "friction_coeff", "mu_k")
                if v is not None:
                    out["mu"] = v
        blocks = raw.get("blocks")
        if isinstance(blocks, (list, tuple)):
            for idx, blk in enumerate(blocks[:2], start=1):
                if isinstance(blk, Mapping):
                    mv = _pick_alias(blk, "m", "mass", f"m{idx}")
                    if mv is not None and f"m{idx}" not in out:
                        out[f"m{idx}"] = mv
        elif isinstance(blocks, Mapping):
            for idx, bname in ((1, "block1"), (2, "block2"), (1, "m1"), (2, "m2"), (1, "incline_block"), (2, "hanging_block")):
                sub = blocks.get(bname)
                if isinstance(sub, Mapping):
                    mv = _pick_alias(sub, "m", "mass", f"m{idx}")
                    if mv is not None and f"m{idx}" not in out:
                        out[f"m{idx}"] = mv
        _set_if_missing("m1", "m_1", "mass1", "mass_1", "mA", "m_a")
        _set_if_missing("m2", "m_2", "mass2", "mass_2", "mB", "m_b")
        _set_if_missing("theta_deg", "angle_deg", "angle", "theta", "incline_angle")
        _set_if_missing("mu", "mu_k", "friction", "friction_coeff")
        raw_mode = str(out.get("mode") or out.get("type") or "").strip().lower()
        if raw_mode in {"incline", "inclined", "inclined_plane", "incline_pulley", "slope_pulley"}:
            out["mode"] = "incline_pulley"
        elif raw_mode in {"table", "horizontal", "table_pulley"}:
            out["mode"] = "table_pulley"
        elif raw_mode in {"atwood", "vertical", "atwood_machine"}:
            out["mode"] = "atwood"
        elif not raw_mode and (incline is not None or "theta_deg" in out):
            out["mode"] = "incline_pulley"

    elif key == "inclined_plane":
        _set_if_missing("m", "mass", "m1")
        _set_if_missing("theta_deg", "angle_deg", "angle", "theta", "incline_angle")
        _set_if_missing("mu", "mu_k", "friction", "friction_coeff")
        _set_if_missing("applied_f", "F", "force", "applied_force")

    elif key == "basic_circuit":
        _set_if_missing("emf", "E", "U", "V", "voltage", "source_voltage")
        _set_if_missing("r_internal", "r", "r_int", "internal_resistance")
        _set_if_missing("R", "R1", "r1", "R_1", "R_load", "resistance")
        _set_if_missing("R2", "r2", "R_2")
        _set_if_missing("L_mH", "L", "inductance_mH", "inductance")
        _set_if_missing("C_uF", "C", "capacitance_uF", "capacitance")
        _set_if_missing("freq_Hz", "freq", "frequency", "f")
        if "switch_closed" not in out and "closed" in raw:
            out["switch_closed"] = bool(raw["closed"])
        # Extract resistors array if provided (e.g. resistors=[{"R":3},{"R":6}])
        resistors = raw.get("resistors")
        if isinstance(resistors, (list, tuple)):
            vals = []
            for item in resistors:
                if isinstance(item, (int, float)) and not isinstance(item, bool):
                    vals.append(float(item))
                elif isinstance(item, Mapping):
                    rv = _pick_alias(item, "R", "r", "value", "resistance", "ohm")
                    if rv is not None:
                        vals.append(float(rv))
            if len(vals) >= 1 and "R" not in out:
                out["R"] = vals[0]
            if len(vals) >= 2 and "R2" not in out:
                out["R2"] = vals[1]
        raw_topo = str(out.get("topology") or out.get("mode") or out.get("circuit_type") or "").strip().lower()
        if raw_topo in {"parallel", "dc_parallel", "parallel_dc"} or "parallel" in raw_topo:
            out["topology"] = "dc_parallel"
        elif raw_topo in {"series", "dc_series", "dc", "closed_dc", "dc_closed", "ohm", "closed_series"}:
            out["topology"] = "dc_series"
        elif raw_topo in {"rc", "rc_circuit"}:
            out["topology"] = "rc_circuit"
        elif raw_topo in {"rlc", "rlc_series", "ac", "ac_rlc"}:
            out["topology"] = "rlc_series"
        elif not raw_topo:
            has_ac = any(k in raw for k in ("L_mH", "L", "C_uF", "C", "freq_Hz", "frequency"))
            if not has_ac and any(k in out for k in ("R2", "r_internal")):
                out["topology"] = "dc_parallel" if bool(raw.get("parallel")) else "dc_series"

    elif key == "optics_lens":
        _set_if_missing("f", "focal_length")
        _set_if_missing("u", "object_distance", "d_o", "do")
        _set_if_missing("h", "object_height", "h_o", "ho")
        _set_if_missing("theta1_deg", "theta1", "incident_angle")
        raw_mode = str(out.get("mode") or out.get("lens_type") or "").strip().lower()
        if raw_mode in {"concave", "concave_lens", "diverging"}:
            out["mode"] = "concave_lens"
        elif raw_mode in {"convex", "convex_lens", "converging"}:
            out["mode"] = "convex_lens"
        elif raw_mode in {"snell", "refraction", "snell_refraction"}:
            out["mode"] = "snell_refraction"

    elif key == "em_field":
        _set_if_missing("v0", "v", "velocity", "speed")
        _set_if_missing("q", "charge")
        _set_if_missing("m", "mass")
        _set_if_missing("B", "magnetic_field", "b_field")
        _set_if_missing("E", "electric_field", "e_field")
        raw_mode = str(out.get("mode") or "").strip().lower()
        if raw_mode in {"electric", "deflection", "electric_deflection"}:
            out["mode"] = "electric_deflection"
        elif raw_mode in {"magnetic", "cyclotron", "lorentz", "magnetic_cyclotron"}:
            out["mode"] = "magnetic_cyclotron"

    elif key == "spring_oscillator":
        _set_if_missing("k", "stiffness", "spring_constant")
        _set_if_missing("m", "mass")
        _set_if_missing("amplitude", "A", "amp")
        _set_if_missing("x", "displacement")

    return out


def render_physics_primitive_svg(
    primitive: str,
    params: Mapping[str, Any] | None = None,
    *,
    theme: str = "light",
    lang: str = "zh",
    title: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Compile one of the 6 textbook physics primitives into ``(svg, readouts)``."""
    key = str(primitive or "").strip().lower()
    if key not in _PRIMITIVE_BUILDERS:
        raise KeyError(f"Unknown physics primitive: {primitive!r}. Valid: {', '.join(PHYSICS_PRIMITIVE_IDS)}")
    norm_params = normalize_physics_params(key, params)
    return _PRIMITIVE_BUILDERS[key](params=norm_params, theme=theme, lang=lang, title=title)


def build_physics_diagram_html(
    primitive: str,
    params: Mapping[str, Any] | None = None,
    *,
    lang: str = "zh",
    title: str | None = None,
    svg_light_override: str | None = None,
    svg_dark_override: str | None = None,
    readouts_override: Sequence[Mapping[str, Any]] | None = None,
) -> str:
    """Build a self-contained Warm Paper / Night Study HTML card (< 64 KiB, 9-red-line clean)."""
    en = str(lang or "zh").strip().lower().startswith("en")
    spec = PHYSICS_PRIMITIVE_SPECS[primitive]
    svg_light, ro_list = (
        (svg_light_override, list(readouts_override or []))
        if svg_light_override is not None
        else render_physics_primitive_svg(primitive, params, theme="light", lang=lang, title=title)
    )
    svg_dark = (
        svg_dark_override
        if svg_dark_override is not None
        else render_physics_primitive_svg(primitive, params, theme="dark", lang=lang, title=title)[0]
    )
    title_txt = str(title or (spec["title_en"] if en else spec["title_zh"])).replace("$", "").replace("^", "")
    html_lang = "en" if en else "zh-CN"
    aux_hide_lbl = "Hide Aux Lines" if en else "隐藏辅助线"
    aux_show_lbl = "Show Aux Lines" if en else "展开辅助线"
    kpi_html = "".join(
        f'<span class="lk-kpi"><span>{_esc(r.get("label_en") if en else r.get("label_zh"))}:</span>'
        f'<b>{_esc(r.get("text"))}</b></span>'
        for r in ro_list
    )
    css = (
        ":root{--bg:#f7f5f0;--surface:#ffffff;--text:#1e1b18;--text-2:#5c544c;--border:#e3ddd1;--accent:#a84b18;--accent-dim:#f3e7dc;}"
        ":root[data-theme=\"dark\"]{--bg:#161412;--surface:#201d1a;--text:#efeae2;--text-2:#aba398;--border:#36312c;--accent:#e0834f;--accent-dim:#3a261c;}"
        "@media (prefers-color-scheme:dark){:root:not([data-theme=\"light\"]){--bg:#161412;--surface:#201d1a;--text:#efeae2;--text-2:#aba398;--border:#36312c;--accent:#e0834f;--accent-dim:#3a261c;}}"
        "html,body{margin:0;overflow-x:hidden;background:var(--bg);color:var(--text);font:400 14px/1.5 system-ui,-apple-system,sans-serif}"
        "body{padding:10px}.kit-card{max-width:44rem;margin:0 auto;display:grid;gap:8px}"
        ".kit-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}"
        ".kit-head h1{margin:0;font-size:15px;font-weight:600}"
        ".ve-stage{background:transparent}.ve-stage svg{width:100%;height:auto;display:block}"
        ".ve-stage[data-hide-aux=\"1\"] [data-aux=\"true\"]{display:none}"
        ".ve-dark{display:none}:root[data-theme=\"dark\"] .ve-light{display:none}:root[data-theme=\"dark\"] .ve-dark{display:block}"
        "@media (prefers-color-scheme:dark){:root:not([data-theme=\"light\"]) .ve-light{display:none}:root:not([data-theme=\"light\"]) .ve-dark{display:block}}"
        ".lk-bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center}"
        ".lk-kpi{display:inline-flex;gap:4px;padding:3px 8px;border-radius:999px;border:1px solid var(--border);background:var(--surface);font-size:12px}"
        ".lk-kpi b{color:var(--accent);font-weight:600}"
        ".lk-btn{padding:3px 10px;border-radius:999px;border:1px solid var(--border);background:var(--surface);color:var(--text-2);font-size:12px;cursor:pointer}"
        ".lk-btn[aria-pressed=\"true\"]{background:var(--accent-dim);color:var(--accent);border-color:var(--accent)}"
        ".lk-note{font-size:12.5px;color:var(--text-2);min-height:18px;padding:2px 4px}"
        "[data-elem-id]{cursor:pointer;transition:opacity .15s ease}"
        ".ve-stage.dt-has-sel [data-elem-id]{opacity:.34}"
        ".ve-stage.dt-has-sel .dt-sel{opacity:1;filter:drop-shadow(0 0 3px var(--accent))}"
    )
    js = (
        "(function(){var r=document.documentElement,st=document.getElementById('stage'),"
        "btn=document.getElementById('auxBtn'),note=document.getElementById('note');"
        f"var lblHide={json.dumps(aux_hide_lbl)},lblShow={json.dumps(aux_show_lbl)};"
        "var selId='';"
        "function clearSel(){selId='';if(!st)return;st.classList.remove('dt-has-sel');"
        "st.querySelectorAll('.dt-sel').forEach(function(x){x.classList.remove('dt-sel');});}"
        "if(btn){btn.onclick=function(){var h=st.getAttribute('data-hide-aux')==='1';"
        "st.setAttribute('data-hide-aux',h?'0':'1');btn.setAttribute('aria-pressed',h?'false':'true');"
        "btn.textContent=h?lblHide:lblShow;};}"
        "if(st){st.onclick=function(e){var el=e.target&&e.target.closest?e.target.closest('[data-elem-id]'):null;"
        "if(!el){clearSel();note.textContent='';return;}"
        "var id=el.getAttribute('data-elem-id')||'',grp=el.getAttribute('data-rel-group')||'';"
        "if(selId&&selId===id){clearSel();note.textContent='';return;}"
        "clearSel();selId=id;st.classList.add('dt-has-sel');"
        "st.querySelectorAll('[data-elem-id]').forEach(function(x){"
        "if((x.getAttribute('data-elem-id')||'')===id||(grp&&(x.getAttribute('data-rel-group')||'')===grp))x.classList.add('dt-sel');});"
        "var l=el.getAttribute('data-elem-label')||'',v=el.getAttribute('data-elem-value')||'',rel=el.getAttribute('data-elem-relation')||'';"
        "note.textContent=[l,v,rel].filter(Boolean).join(' · ');};}"
        "window.addEventListener('message',function(e){var d=e&&e.data;if(!d)return;"
        "if((d.type==='dt:theme-change'||d.type==='lucern-theme'||d.type==='lk:theme')&&(d.mode||d.theme)){"
        "var m=d.mode||d.theme;if(m==='light'||m==='dark')r.dataset.theme=m;}});})();"
    )
    return (
        f"<!doctype html>\n<html lang=\"{html_lang}\" data-register=\"paper\" data-lucern-physics=\"v1\">\n"
        f"<head><meta charset=\"UTF-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">"
        f"<title>{_esc(title_txt)}</title><style>{css}</style></head>\n"
        f"<body><main class=\"kit-card\">"
        f"<header class=\"kit-head\"><h1>{_esc(title_txt)}</h1>"
        f"<button id=\"auxBtn\" type=\"button\" class=\"lk-btn\" aria-pressed=\"false\">{_esc(aux_hide_lbl)}</button></header>"
        f"<div id=\"stage\" class=\"ve-stage\" data-hide-aux=\"0\">"
        f"<div class=\"ve-light\">{svg_light}</div><div class=\"ve-dark\">{svg_dark}</div></div>"
        f"<div id=\"note\" class=\"lk-note\" aria-live=\"polite\"></div>"
        f"<div class=\"lk-bar\">{kpi_html}</div>"
        f"</main><script>{js}</script></body></html>"
    )


__all__ = [
    "PHYSICS_PRIMITIVE_IDS",
    "PHYSICS_PRIMITIVE_SPECS",
    "build_physics_diagram_html",
    "render_basic_circuit",
    "render_harmonic_spring_oscillator",
    "render_inclined_plane_fbd",
    "render_optics_lens_refraction",
    "render_physics_primitive_svg",
    "render_pulley_rope_system",
    "render_uniform_em_field",
]
