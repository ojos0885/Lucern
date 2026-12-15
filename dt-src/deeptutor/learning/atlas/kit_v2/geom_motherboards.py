"""Pure-stdlib 35 high-frequency parametric motherboards for ``lucern.geom.v1``."""

from __future__ import annotations

from collections.abc import Mapping
import copy
import math
import re
from typing import Any, Final

from .geom_motherboards_extra import (
    EXTRA_MOTHERBOARD_SPECS,
    PHYSICS_MOTHERBOARD_ALIAS_MAP,
    _inv,
    _pf,
    _pi,
    _ro,
    _scene,
    _vp2,
)
from .geom_physics_primitives import PHYSICS_PRIMITIVE_IDS, PHYSICS_PRIMITIVE_SPECS

_HTTP_URL_RE = re.compile(r"https?://", re.IGNORECASE)


def _sanitize_title(raw: str, max_len: int = 120) -> str:
    cleaned = _HTTP_URL_RE.sub("", str(raw or "").replace("$", "")).replace("^", "").strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


# ── Plane Geometry (10, euclid2d) ─────────────────────────────────────────────


def _b_triangle_sss_altitude(hu: bool) -> dict[str, Any]:
    marks = [] if hu else [{"id": "m_ab", "kind": "measure_seg", "a": "A", "b": "B", "prefix": "c=", "value_expr": "c", "precision": 1}]
    marks.append({"id": "ra_H", "kind": "right_angle", "a": "C", "vertex": "H", "c": "B", "tone": "accent"})
    return _scene(
        "mb_triangle_sss_altitude", "euclid2d", "paper",
        "已知三边三角形与高线构造", "SSS Triangle & Altitude",
        "由三边 a, b, c 尺规交轨构造三角形并作底边垂线 CH", "Construct triangle from sides a, b, c and drop altitude CH",
        _vp2([-1.5, 11.0, -1.2, 8.0], grid=False, axes=False),
        [_pf("a", "边 BC=a", "Side BC=a", 3.0, 7.5, 0.2, 5.0), _pf("b", "边 AC=b", "Side AC=b", 3.0, 7.5, 0.2, 6.0), _pf("c", "底边 AB=c", "Base AB=c", 3.5, 9.5, 0.2, 7.0)],
        [
            {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A", "tone": "ink"},
            {"id": "B", "op": "point_expr", "x": "c", "y": "0", "label": "B", "tone": "ink"},
            {"id": "cA", "op": "circle", "center": "A", "radius_expr": "b", "hidden": True},
            {"id": "cB", "op": "circle", "center": "B", "radius_expr": "a", "hidden": True},
            {"id": "C", "op": "intersect_cc", "c1": "cA", "c2": "cB", "branch_lock": 0, "label": "C", "tone": "accent"},
            {"id": "H", "op": "foot_perp", "p": "C", "a": "A", "b": "B", "label": "H", "tone": "info"},
            {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "fill_alpha": 0.08, "tone": "ink", "stroke_w": 2.0},
            {"id": "alt", "op": "segment", "a": "C", "b": "H", "dashed": True, "tone": "accent", "stroke_w": 2.0},
            {"id": "d_AC", "op": "measure_dist", "a": "A", "b": "C"},
            {"id": "d_BC", "op": "measure_dist", "a": "B", "b": "C"},
            {"id": "d_CH", "op": "measure_dist", "a": "C", "b": "H"},
        ],
        [_ro("h_len", "高 CH", "Altitude CH", "d_CH", mask=hu), _ro("area", "面积 S", "Area S", "0.5*c*d_CH", mask=hu)],
        [_inv("side_b", "d_AC - b", skip=["C"]), _inv("side_a", "d_BC - a", skip=["C"]), _inv("alt_perp", "(pt_C_x-pt_H_x)*(pt_B_x-pt_A_x)+(pt_C_y-pt_H_y)*(pt_B_y-pt_A_y)", skip=["C", "H"])],
        marks=marks, hide_unknowns=hu,
    )


def _b_right_triangle_pythagoras(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_right_triangle_pythagoras", "euclid2d", "paper",
        "直角三角形勾股定理与斜边高", "Right Triangle & Altitude",
        "两直角边 a, b 确定斜边 c 及斜边上的高 h", "Right legs a, b determine hypotenuse c and altitude h",
        _vp2([-1.2, 7.2, -1.0, 6.8], grid=False, axes=False),
        [_pf("a", "直角边 a", "Leg a", 2.0, 6.0, 0.2, 3.0), _pf("b", "直角边 b", "Leg b", 2.0, 6.0, 0.2, 4.0)],
        [
            {"id": "C", "op": "point_free", "x": 0.0, "y": 0.0, "label": "C", "tone": "ink"},
            {"id": "A", "op": "point_expr", "x": "a", "y": "0", "label": "A", "tone": "ink"},
            {"id": "B", "op": "point_expr", "x": "0", "y": "b", "label": "B", "tone": "ink"},
            {"id": "H", "op": "foot_perp", "p": "C", "a": "A", "b": "B", "label": "H", "tone": "accent"},
            {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "fill_alpha": 0.08, "tone": "ink", "stroke_w": 2.0},
            {"id": "alt", "op": "segment", "a": "C", "b": "H", "dashed": True, "tone": "accent", "stroke_w": 2.0},
            {"id": "d_AB", "op": "measure_dist", "a": "A", "b": "B"},
            {"id": "d_CH", "op": "measure_dist", "a": "C", "b": "H"},
        ],
        [_ro("hyp_c", "斜边 c", "Hypotenuse c", "d_AB", mask=hu), _ro("alt_h", "斜边高 h", "Altitude h", "d_CH", mask=hu)],
        [_inv("pythagoras", "d_AB*d_AB - (a*a + b*b)"), _inv("area_h", "d_AB*d_CH - a*b")],
        marks=[
            {"id": "ra_C", "kind": "right_angle", "a": "A", "vertex": "C", "c": "B", "tone": "ink"},
            {"id": "ra_H", "kind": "right_angle", "a": "C", "vertex": "H", "c": "B", "tone": "accent"},
        ],
        hide_unknowns=hu,
    )


def _b_circle_chord_tangent(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_circle_chord_tangent", "euclid2d", "paper",
        "圆幂定理与切割线模型", "Circle Tangent-Secant Power",
        "圆外一点 P 作切线 PT 与割线 PAB，满足 PT² = PA · PB", "External point P tangent PT & secant PAB: PT² = PA·PB",
        _vp2([-4.2, 6.8, -3.8, 3.8], grid=False, axes=False),
        [_pf("r", "圆半径 r", "Radius r", 2.0, 3.0, 0.1, 2.4), _pf("d", "圆心距 OP", "Dist OP", 3.6, 5.2, 0.2, 4.4), _pf("alpha_deg", "割线偏角 α", "Secant α", -15.0, 15.0, 1.0, 10.0, unit="°")],
        [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "muted"},
            {"id": "circ", "op": "circle", "center": "O", "radius_expr": "r", "tone": "info", "stroke_w": 2.0},
            {"id": "P", "op": "point_expr", "x": "d", "y": "0", "label": "P", "tone": "accent"},
            {"id": "T", "op": "tangent_points", "circle": "circ", "from": "P", "branch": "upper", "label": "T", "tone": "accent"},
            {"id": "Q", "op": "point_expr", "x": "d - 4*cos(alpha_deg*pi/180)", "y": "-4*sin(alpha_deg*pi/180)", "hidden": True},
            {"id": "A", "op": "intersect_cl", "circle": "circ", "a": "P", "b": "Q", "branch_lock": 0, "label": "A", "tone": "ink"},
            {"id": "B", "op": "intersect_cl", "circle": "circ", "a": "P", "b": "Q", "branch_lock": 1, "label": "B", "tone": "ink"},
            {"id": "seg_PT", "op": "segment", "a": "P", "b": "T", "tone": "accent", "stroke_w": 2.0},
            {"id": "seg_OT", "op": "segment", "a": "O", "b": "T", "dashed": True, "tone": "muted"},
            {"id": "seg_PB", "op": "segment", "a": "P", "b": "B", "tone": "ink", "stroke_w": 1.8},
            {"id": "d_PT", "op": "measure_dist", "a": "P", "b": "T"},
            {"id": "d_PA", "op": "measure_dist", "a": "P", "b": "A"},
            {"id": "d_PB", "op": "measure_dist", "a": "P", "b": "B"},
        ],
        [_ro("pt_len", "切线长 PT", "Tangent PT", "d_PT", mask=hu), _ro("pa_pb", "PA · PB", "PA · PB", "d_PA*d_PB", mask=hu)],
        [_inv("power_law", "d_PT*d_PT - d_PA*d_PB", skip=["T", "A", "B"])],
        marks=[{"id": "ra_T", "kind": "right_angle", "a": "O", "vertex": "T", "c": "P", "tone": "accent"}],
        hide_unknowns=hu,
    )


def _b_circle_inscribed_angle(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_circle_inscribed_angle", "euclid2d", "paper",
        "圆周角与圆心角定理", "Inscribed & Central Angle",
        "同弧 AB 所对圆心角 ∠AOB 恒等于圆周角 ∠APB 的 2 倍", "Central angle ∠AOB = 2 × inscribed angle ∠APB",
        _vp2([-4.2, 4.2, -3.8, 3.8], grid=False, axes=False),
        [_pf("r", "圆半径 r", "Radius r", 2.0, 3.2, 0.2, 2.8), _pf("theta_deg", "圆心角 θ", "Central θ", 40.0, 140.0, 5.0, 90.0, unit="°"), _pf("phi_deg", "顶点角 φ", "Vertex φ", 180.0, 260.0, 5.0, 220.0, unit="°")],
        [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "accent"},
            {"id": "circ", "op": "circle", "center": "O", "radius_expr": "r", "tone": "info", "stroke_w": 2.0},
            {"id": "A", "op": "point_expr", "x": "r", "y": "0", "label": "A", "tone": "ink"},
            {"id": "B", "op": "point_expr", "x": "r*cos(theta_deg*pi/180)", "y": "r*sin(theta_deg*pi/180)", "label": "B", "tone": "ink"},
            {"id": "P", "op": "point_expr", "x": "r*cos(phi_deg*pi/180)", "y": "r*sin(phi_deg*pi/180)", "label": "P", "tone": "ok"},
            {"id": "oa", "op": "segment", "a": "O", "b": "A", "tone": "accent"},
            {"id": "ob", "op": "segment", "a": "O", "b": "B", "tone": "accent"},
            {"id": "pa", "op": "segment", "a": "P", "b": "A", "tone": "ok"},
            {"id": "pb", "op": "segment", "a": "P", "b": "B", "tone": "ok"},
            {"id": "ab", "op": "segment", "a": "A", "b": "B", "dashed": True, "tone": "muted"},
            {"id": "ang_c", "op": "measure_angle_deg", "a": "A", "vertex": "O", "c": "B"},
            {"id": "ang_i", "op": "measure_angle_deg", "a": "A", "vertex": "P", "c": "B"},
        ],
        [_ro("central", "圆心角 ∠AOB", "Central ∠AOB", "ang_c", unit="°", mask=False), _ro("inscribed", "圆周角 ∠APB", "Inscribed ∠APB", "ang_i", unit="°", mask=hu)],
        [_inv("inscribed_half", "ang_c - 2*ang_i")],
        marks=[
            {"id": "arc_O", "kind": "angle_arc", "a": "A", "vertex": "O", "c": "B", "arcs": 2, "tone": "accent"},
            {"id": "arc_P", "kind": "angle_arc", "a": "A", "vertex": "P", "c": "B", "arcs": 1, "tone": "ok"},
        ],
        hide_unknowns=hu,
    )


def _b_triangle_inscribed_circle(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_triangle_inscribed_circle", "euclid2d", "paper",
        "三角形内心与内切圆", "Triangle Incenter & Incircle",
        "角平分线交于内心 I，内切圆半径 r = 2S / (a+b+c)", "Angle bisectors meet at incenter I with r = 2S/(a+b+c)",
        _vp2([-1.2, 7.6, -1.0, 5.8], grid=False, axes=False),
        [_pf("bx", "底边 Bx", "Base Bx", 3.5, 6.4, 0.2, 5.0), _pf("cx", "顶点 Cx", "Apex Cx", 1.0, 4.5, 0.2, 2.0), _pf("cy", "顶点 Cy", "Apex Cy", 2.5, 4.8, 0.2, 4.0)],
        [
            {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A", "tone": "ink"},
            {"id": "B", "op": "point_expr", "x": "bx", "y": "0", "label": "B", "tone": "ink"},
            {"id": "C", "op": "point_expr", "x": "cx", "y": "cy", "label": "C", "tone": "ink"},
            {"id": "I", "op": "incenter", "a": "A", "b": "B", "c": "C", "label": "I", "tone": "accent"},
            {"id": "H", "op": "foot_perp", "p": "I", "a": "A", "b": "B", "label": "H", "tone": "info"},
            {"id": "inc", "op": "circle", "center": "I", "through": "H", "tone": "accent", "stroke_w": 1.8},
            {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "fill_alpha": 0.06, "tone": "ink", "stroke_w": 2.0},
            {"id": "r_seg", "op": "segment", "a": "I", "b": "H", "dashed": True, "tone": "accent"},
            {"id": "r_in", "op": "measure_dist", "a": "I", "b": "H"},
            {"id": "d_AB", "op": "measure_dist", "a": "A", "b": "B"},
            {"id": "d_BC", "op": "measure_dist", "a": "B", "b": "C"},
            {"id": "d_CA", "op": "measure_dist", "a": "C", "b": "A"},
        ],
        [_ro("inrad", "内切圆半径 r", "Inradius r", "r_in", mask=hu), _ro("perim", "周长 L", "Perimeter", "d_AB+d_BC+d_CA", mask=False)],
        [_inv("inradius_area", "r_in*(d_AB+d_BC+d_CA) - bx*cy")],
        marks=[{"id": "ra_H", "kind": "right_angle", "a": "I", "vertex": "H", "c": "B", "tone": "accent"}],
        hide_unknowns=hu,
    )


def _b_triangle_circumcircle_euler(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_triangle_circumcircle_euler", "euclid2d", "paper",
        "外心、重心、垂心与欧拉线", "Circumcircle & Euler Line",
        "外心 O、重心 G、垂心 H 三点共线且 GH = 2 OG", "Circumcenter O, centroid G, orthocenter H are collinear with GH=2OG",
        _vp2([-2.5, 9.0, -3.2, 6.8], grid=False, axes=False),
        [_pf("bx", "底边 Bx", "Base Bx", 4.0, 6.2, 0.2, 5.0), _pf("cx", "顶点 Cx", "Apex Cx", 1.2, 3.6, 0.2, 1.8), _pf("cy", "顶点 Cy", "Apex Cy", 2.6, 4.4, 0.2, 3.8)],
        [
            {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A", "tone": "ink"},
            {"id": "B", "op": "point_expr", "x": "bx", "y": "0", "label": "B", "tone": "ink"},
            {"id": "C", "op": "point_expr", "x": "cx", "y": "cy", "label": "C", "tone": "ink"},
            {"id": "O", "op": "circumcenter", "a": "A", "b": "B", "c": "C", "label": "O", "tone": "info"},
            {"id": "G", "op": "centroid", "a": "A", "b": "B", "c": "C", "label": "G", "tone": "ok"},
            {"id": "H", "op": "orthocenter", "a": "A", "b": "B", "c": "C", "label": "H", "tone": "accent"},
            {"id": "circ", "op": "circle", "center": "O", "through": "A", "dashed": True, "tone": "info"},
            {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "fill_alpha": 0.06, "tone": "ink", "stroke_w": 2.0},
            {"id": "euler", "op": "segment", "a": "O", "b": "H", "tone": "accent", "stroke_w": 2.0},
            {"id": "d_OG", "op": "measure_dist", "a": "O", "b": "G"},
            {"id": "d_GH", "op": "measure_dist", "a": "G", "b": "H"},
        ],
        [_ro("og_len", "OG 长度", "Dist OG", "d_OG", mask=False), _ro("gh_len", "GH 长度", "Dist GH", "d_GH", mask=hu)],
        [_inv("euler_ratio", "d_GH - 2*d_OG")],
        hide_unknowns=hu,
    )


def _b_parallel_transversal(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_parallel_transversal", "euclid2d", "paper",
        "平行线与截线同位角模型", "Parallel Lines & Transversal",
        "两条平行线被第三条直线所截，同位角与内错角相等", "Parallel lines cut by transversal preserve corresponding angles",
        _vp2([-4.5, 5.5, -1.5, 5.0], grid=False, axes=False),
        [_pf("gap", "平行线间距", "Line gap", 1.6, 3.4, 0.2, 2.4), _pf("theta_deg", "截线倾角 θ", "Angle θ", 40.0, 130.0, 5.0, 62.0, unit="°")],
        [
            {"id": "L1A", "op": "point_free", "x": -3.5, "y": 0.0, "hidden": True},
            {"id": "L1B", "op": "point_free", "x": 4.5, "y": 0.0, "hidden": True},
            {"id": "L2A", "op": "point_expr", "x": "-3.5", "y": "gap", "hidden": True},
            {"id": "L2B", "op": "point_expr", "x": "4.5", "y": "gap", "hidden": True},
            {"id": "P", "op": "point_free", "x": 0.0, "y": 0.0, "label": "P", "tone": "ink"},
            {"id": "Q", "op": "point_expr", "x": "gap/tan(theta_deg*pi/180)", "y": "gap", "label": "Q", "tone": "accent"},
            {"id": "Pr", "op": "point_free", "x": 2.5, "y": 0.0, "hidden": True},
            {"id": "Qr", "op": "point_expr", "x": "pt_Q_x + 2.0", "y": "gap", "hidden": True},
            {"id": "Qt", "op": "point_expr", "x": "pt_Q_x + 1.5*cos(theta_deg*pi/180)", "y": "gap + 1.5*sin(theta_deg*pi/180)", "hidden": True},
            {"id": "l1", "op": "line", "a": "L1A", "b": "L1B", "tone": "info", "stroke_w": 2.0},
            {"id": "l2", "op": "line", "a": "L2A", "b": "L2B", "tone": "info", "stroke_w": 2.0},
            {"id": "tr", "op": "line", "a": "P", "b": "Q", "tone": "accent", "stroke_w": 2.0},
            {"id": "ang_p", "op": "measure_angle_deg", "a": "Pr", "vertex": "P", "c": "Q"},
            {"id": "ang_q", "op": "measure_angle_deg", "a": "Qr", "vertex": "Q", "c": "Qt"},
        ],
        [_ro("ang_base", "底线截角", "Lower angle", "ang_p", unit="°", mask=False), _ro("ang_corr", "同位角", "Corresponding", "ang_q", unit="°", mask=hu)],
        [_inv("corr_equal", "ang_p - ang_q")],
        marks=[
            {"id": "pa1", "kind": "parallel_arrow", "a": "L1A", "b": "L1B", "tone": "info"},
            {"id": "pa2", "kind": "parallel_arrow", "a": "L2A", "b": "L2B", "tone": "info"},
            {"id": "aa1", "kind": "angle_arc", "a": "Pr", "vertex": "P", "c": "Q", "tone": "accent"},
            {"id": "aa2", "kind": "angle_arc", "a": "Qr", "vertex": "Q", "c": "Qt", "tone": "accent"},
        ],
        hide_unknowns=hu,
    )


def _b_similar_triangles_a_x(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_similar_triangles_a_x", "euclid2d", "paper",
        "相似三角形 A 字形模型", "Similar Triangles (A-Frame)",
        "平行截线 DE ∥ BC 构成 △ADE ∽ △ABC，相似比 k = AD/AB", "Parallel segment DE || BC gives △ADE ~ △ABC with ratio k",
        _vp2([-1.2, 7.2, -1.0, 5.6], grid=False, axes=False),
        [_pf("k", "相似比 k", "Ratio k", 0.35, 0.85, 0.05, 0.6), _pf("bx", "底边 BC", "Base BC", 4.0, 6.4, 0.2, 5.2), _pf("cy", "顶点高", "Height", 3.0, 4.8, 0.2, 4.0)],
        [
            {"id": "A", "op": "point_expr", "x": "2.0", "y": "cy", "label": "A", "tone": "ink"},
            {"id": "B", "op": "point_free", "x": 0.0, "y": 0.0, "label": "B", "tone": "ink"},
            {"id": "C", "op": "point_expr", "x": "bx", "y": "0", "label": "C", "tone": "ink"},
            {"id": "D", "op": "point_ratio", "a": "A", "b": "B", "ratio_expr": "k", "label": "D", "tone": "accent"},
            {"id": "E", "op": "point_ratio", "a": "A", "b": "C", "ratio_expr": "k", "label": "E", "tone": "accent"},
            {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "fill_alpha": 0.06, "tone": "ink", "stroke_w": 2.0},
            {"id": "de_seg", "op": "segment", "a": "D", "b": "E", "tone": "accent", "stroke_w": 2.2},
            {"id": "d_DE", "op": "measure_dist", "a": "D", "b": "E"},
            {"id": "d_BC", "op": "measure_dist", "a": "B", "b": "C"},
        ],
        [_ro("de_len", "截线长 DE", "Segment DE", "d_DE", mask=hu), _ro("area_ratio", "面积比 k²", "Area ratio k²", "k*k", mask=hu)],
        [_inv("similar_ratio", "d_DE - k*d_BC")],
        marks=[
            {"id": "pa_de", "kind": "parallel_arrow", "a": "D", "b": "E", "tone": "accent"},
            {"id": "pa_bc", "kind": "parallel_arrow", "a": "B", "b": "C", "tone": "ink"},
        ],
        hide_unknowns=hu,
    )


def _b_parallelogram_midsegment(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_parallelogram_midsegment", "euclid2d", "paper",
        "平行四边形对角线与中位线", "Parallelogram & Midsegment",
        "对角线 AC, BD 互相平分于 M，三角形中位线 PN ∥ AB 且 PN = AB/2", "Diagonals bisect at M and midsegment PN = AB/2",
        _vp2([-1.0, 9.2, -1.0, 5.0], grid=False, axes=False),
        [_pf("b", "底边 AB", "Base AB", 3.0, 6.0, 0.2, 4.5), _pf("sx", "偏移量 sx", "Skew sx", 0.8, 2.4, 0.2, 1.6), _pf("h", "高 h", "Height h", 2.0, 4.0, 0.2, 3.0)],
        [
            {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A", "tone": "ink"},
            {"id": "B", "op": "point_expr", "x": "b", "y": "0", "label": "B", "tone": "ink"},
            {"id": "D", "op": "point_expr", "x": "sx", "y": "h", "label": "D", "tone": "ink"},
            {"id": "C", "op": "point_expr", "x": "b+sx", "y": "h", "label": "C", "tone": "ink"},
            {"id": "M", "op": "midpoint", "a": "A", "b": "C", "label": "M", "tone": "info"},
            {"id": "P", "op": "midpoint", "a": "A", "b": "D", "label": "P", "tone": "accent"},
            {"id": "N", "op": "midpoint", "a": "B", "b": "C", "label": "N", "tone": "accent"},
            {"id": "para", "op": "polygon", "pts": ["A", "B", "C", "D"], "fill_alpha": 0.06, "tone": "ink", "stroke_w": 2.0},
            {"id": "d1", "op": "segment", "a": "A", "b": "C", "dashed": True, "tone": "info"},
            {"id": "d2", "op": "segment", "a": "B", "b": "D", "dashed": True, "tone": "info"},
            {"id": "mid", "op": "segment", "a": "P", "b": "N", "tone": "accent", "stroke_w": 2.2},
            {"id": "d_AM", "op": "measure_dist", "a": "A", "b": "M"},
            {"id": "d_MC", "op": "measure_dist", "a": "M", "b": "C"},
            {"id": "d_PN", "op": "measure_dist", "a": "P", "b": "N"},
        ],
        [_ro("pn_len", "中连线 PN", "Midline PN", "d_PN", mask=hu), _ro("am_len", "半对角线 AM", "Half-diag AM", "d_AM", mask=False)],
        [_inv("diag_bisect", "d_AM - d_MC"), _inv("mid_eq", "d_PN - b")],
        hide_unknowns=hu,
    )


def _b_regular_polygon_symmetry(hu: bool) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = [
        {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "muted"},
        {"id": "circ", "op": "circle", "center": "O", "radius_expr": "r", "dashed": True, "tone": "muted"},
    ]
    pts_ids: list[str] = []
    for k in range(8):
        pid = f"P{k}"
        pts_ids.append(pid)
        nd: dict[str, Any] = {
            "id": pid, "op": "point_expr",
            "x": f"r*cos(2*pi*min({k}, n-1)/n)",
            "y": f"r*sin(2*pi*min({k}, n-1)/n)",
            "tone": "ink",
        }
        if k < 3:
            nd["label"] = f"P{k}"
        else:
            nd["hidden"] = True
        nodes.append(nd)
    nodes.extend([
        {"id": "poly", "op": "polygon", "pts": pts_ids, "fill_alpha": 0.1, "tone": "info", "stroke_w": 2.2},
        {"id": "r0", "op": "segment", "a": "O", "b": "P0", "dashed": True, "tone": "accent"},
        {"id": "r1", "op": "segment", "a": "O", "b": "P1", "dashed": True, "tone": "accent"},
        {"id": "side01", "op": "measure_dist", "a": "P0", "b": "P1"},
    ])
    return _scene(
        "mb_regular_polygon_symmetry", "euclid2d", "paper",
        "正 n 边形外接圆与对称性", "Regular n-Gon & Symmetry",
        "正 n 边形边长 a = 2R sin(π/n) 与内角 (n-2)·180°/n", "Regular n-gon side 2R sin(π/n) & interior angle",
        _vp2([-4.0, 4.0, -3.6, 3.6], grid=False, axes=False),
        [_pi("n", "边数 n", "Sides n", 3, 8, 1, 6), _pf("r", "外接圆半径 R", "Radius R", 1.8, 3.2, 0.2, 2.6)],
        nodes,
        [_ro("side_a", "边长 a", "Side a", "side01", mask=hu), _ro("int_ang", "内角", "Interior angle", "180*(n-2)/n", unit="°", mask=hu)],
        [_inv("chord_side", "side01 - 2*r*sin(pi/n)")],
        hide_unknowns=hu,
    )


_PLANE_SPECS: dict[str, dict[str, Any]] = {
    "mb_triangle_sss_altitude": {"category": "plane", "engine": "euclid2d", "title_zh": "已知三边三角形与高线构造", "title_en": "SSS Triangle & Altitude", "description_zh": "由三边 a, b, c 交轨构造三角形与底边高。", "description_en": "SSS triangle construction by circle intersection and altitude.", "builder": _b_triangle_sss_altitude},
    "mb_right_triangle_pythagoras": {"category": "plane", "engine": "euclid2d", "title_zh": "直角三角形勾股定理与斜边高", "title_en": "Right Triangle & Altitude", "description_zh": "直角边求斜边与斜边上的高（射影定理基础）。", "description_en": "Right triangle hypotenuse and altitude on hypotenuse.", "builder": _b_right_triangle_pythagoras},
    "mb_circle_chord_tangent": {"category": "plane", "engine": "euclid2d", "title_zh": "圆幂定理与切割线模型", "title_en": "Circle Tangent-Secant Power", "description_zh": "切线长平方等于割线两段乘积 PT² = PA·PB。", "description_en": "Power of a point: tangent squared equals secant product.", "builder": _b_circle_chord_tangent},
    "mb_circle_inscribed_angle": {"category": "plane", "engine": "euclid2d", "title_zh": "圆周角与圆心角定理", "title_en": "Inscribed & Central Angle", "description_zh": "同弧所对圆心角等于圆周角二倍。", "description_en": "Central angle is twice the inscribed angle on the same arc.", "builder": _b_circle_inscribed_angle},
    "mb_triangle_inscribed_circle": {"category": "plane", "engine": "euclid2d", "title_zh": "三角形内心与内切圆", "title_en": "Triangle Incenter & Incircle", "description_zh": "三角形内心构造及内切圆半径面积公式。", "description_en": "Triangle incenter, incircle, and r = 2S/(a+b+c).", "builder": _b_triangle_inscribed_circle},
    "mb_triangle_circumcircle_euler": {"category": "plane", "engine": "euclid2d", "title_zh": "外心、重心、垂心与欧拉线", "title_en": "Circumcircle & Euler Line", "description_zh": "三角形三心共线且 GH = 2 OG。", "description_en": "Collinear O, G, H on Euler line with GH = 2 OG.", "builder": _b_triangle_circumcircle_euler},
    "mb_parallel_transversal": {"category": "plane", "engine": "euclid2d", "title_zh": "平行线与截线同位角模型", "title_en": "Parallel Lines & Transversal", "description_zh": "平行线同位角相等及内错角性质。", "description_en": "Corresponding and alternate angles on parallel lines.", "builder": _b_parallel_transversal},
    "mb_similar_triangles_a_x": {"category": "plane", "engine": "euclid2d", "title_zh": "相似三角形 A 字形模型", "title_en": "Similar Triangles (A-Frame)", "description_zh": "平行截线产生 A 字形相似及面积比 k²。", "description_en": "Parallel cut forming A-frame similar triangles.", "builder": _b_similar_triangles_a_x},
    "mb_parallelogram_midsegment": {"category": "plane", "engine": "euclid2d", "title_zh": "平行四边形对角线与中位线", "title_en": "Parallelogram & Midsegment", "description_zh": "对角线互相平分与中位线平行等长。", "description_en": "Bisecting diagonals and midsegment properties.", "builder": _b_parallelogram_midsegment},
    "mb_regular_polygon_symmetry": {"category": "plane", "engine": "euclid2d", "title_zh": "正 n 边形外接圆与对称性", "title_en": "Regular n-Gon & Symmetry", "description_zh": "正 n 边形内角、中心角与弦长关系。", "description_en": "Regular n-gon inscribed in circle with central angle 2π/n.", "builder": _b_regular_polygon_symmetry},
}

_ALL_SPECS: Final[dict[str, dict[str, Any]]] = {**_PLANE_SPECS, **EXTRA_MOTHERBOARD_SPECS}

LIST_MOTHERBOARD_IDS: Final[tuple[str, ...]] = (
    # Plane (10, euclid2d)
    "mb_triangle_sss_altitude",
    "mb_right_triangle_pythagoras",
    "mb_circle_chord_tangent",
    "mb_circle_inscribed_angle",
    "mb_triangle_inscribed_circle",
    "mb_triangle_circumcircle_euler",
    "mb_parallel_transversal",
    "mb_similar_triangles_a_x",
    "mb_parallelogram_midsegment",
    "mb_regular_polygon_symmetry",
    # Analytic / Functions / Sequences (12, analytic2d)
    "mb_parabola_focal_chord",
    "mb_ellipse_affine_circle",
    "mb_hyperbola_asymptote",
    "mb_conic_pole_polar",
    "mb_monge_circle",
    "mb_quadratic_roots_vertex",
    "mb_abs_folding_graph",
    "mb_secant_tangent_derivative",
    "mb_riemann_definite_integral",
    "mb_arithmetic_sequence_stairs",
    "mb_geometric_sequence_decay",
    "mb_trig_unit_circle_wave",
    # Solid 3D (7, spatial3d)
    "mb_cube_three_point_section",
    "mb_pyramid_dihedral_angle",
    "mb_cylinder_cone_net",
    "mb_sphere_inscribed_polyhedron",
    "mb_space_vectors_projection",
    "mb_skew_lines_distance",
    "mb_quadric_saddle_ellipsoid",
    # Physics & Probability (6, analytic2d / euclid2d)
    "mb_incline_fbd_vectors",
    "mb_projectile_parabola_vec",
    "mb_magnetic_circular_arc",
    "mb_lens_ray_tracing",
    "mb_normal_distribution_sigma",
    "mb_discrete_pmf_balance",
)

PHYSICS_MOTHERBOARD_IDS: Final[tuple[str, ...]] = tuple(PHYSICS_MOTHERBOARD_ALIAS_MAP.keys())
EXTENDED_MOTHERBOARD_IDS: Final[tuple[str, ...]] = LIST_MOTHERBOARD_IDS + PHYSICS_MOTHERBOARD_IDS


def resolve_physics_primitive_id(template_or_primitive: str) -> str | None:
    """Resolve a ``phys_*`` motherboard ID or raw physics primitive name to its canonical primitive ID."""
    key = str(template_or_primitive or "").strip().lower()
    if key in PHYSICS_PRIMITIVE_IDS:
        return key
    return PHYSICS_MOTHERBOARD_ALIAS_MAP.get(key)


def instantiate_physics_primitive(
    template_or_primitive: str,
    params: Mapping[str, Any] | None = None,
    *,
    lang: str = "zh",
    title: str | None = None,
) -> dict[str, Any]:
    """Build a normalized ``lucern.physics.v1`` problem-specific payload for one of the 6 physics primitives."""
    prim = resolve_physics_primitive_id(template_or_primitive)
    if prim is None:
        raise KeyError(f"Unknown physics primitive or template ID: {template_or_primitive!r}")
    spec = PHYSICS_PRIMITIVE_SPECS[prim]
    eff_lang = "en" if str(lang or "zh").strip().lower().startswith("en") else "zh"
    merged_params = dict(spec["defaults"])
    if isinstance(params, Mapping):
        for k, v in params.items():
            if v is not None:
                merged_params[str(k)] = v
    safe_title = _sanitize_title(title) if title else (spec["title_en"] if eff_lang == "en" else spec["title_zh"])
    return {
        "schema_version": "lucern.physics.v1",
        "primitive": prim,
        "lang": eff_lang,
        "title": safe_title,
        "params": merged_params,
    }


def get_motherboard_spec(mb_id: str) -> dict[str, Any]:
    """Return metadata and parameter schema for one of the 35 built-in motherboards."""
    key = str(mb_id or "").strip()
    if key not in _ALL_SPECS:
        raise KeyError(f"Unknown motherboard_id: {mb_id!r}")
    meta = _ALL_SPECS[key]
    sample_scene = meta["builder"](False)
    param_defaults: dict[str, Any] = {}
    param_schema: dict[str, dict[str, Any]] = {}
    for p in sample_scene.get("params") or []:
        pname = str(p["name"])
        param_defaults[pname] = p["initial"]
        param_schema[pname] = {
            k: p[k]
            for k in ("kind", "initial", "min", "max", "step", "unit", "label_zh", "label_en")
            if k in p
        }
    return {
        "id": key,
        "category": meta["category"],
        "engine": meta["engine"],
        "title_zh": meta["title_zh"],
        "title_en": meta["title_en"],
        "description_zh": meta["description_zh"],
        "description_en": meta["description_en"],
        "param_defaults": param_defaults,
        "param_schema": param_schema,
    }


def instantiate_motherboard(
    mb_id: str,
    params: Mapping[str, Any] | None = None,
    *,
    lang: str = "zh",
    hide_unknowns: bool = False,
    title: str | None = None,
    custom_labels: Mapping[str, str] | None = None,
    camera: Mapping[str, Any] | None = None,
    bounds: list[float] | tuple[float, ...] | None = None,
) -> dict[str, Any]:
    """Deterministically compile a motherboard ID + parameter overrides into a ``lucern.geom.v1`` dict."""
    key = str(mb_id or "").strip()
    if key not in _ALL_SPECS:
        raise KeyError(f"Unknown motherboard_id: {mb_id!r}")

    eff_lang = "en" if str(lang or "zh").strip().lower().startswith("en") else "zh"
    scene = copy.deepcopy(_ALL_SPECS[key]["builder"](bool(hide_unknowns)))
    scene["lang"] = eff_lang

    if isinstance(params, Mapping) and params:
        for p in scene.get("params") or []:
            pname = str(p["name"])
            if pname not in params:
                continue
            raw_v = params[pname]
            kind = str(p["kind"])
            if kind == "bool":
                if isinstance(raw_v, bool):
                    p["initial"] = raw_v
            elif kind == "enum":
                opts = {str(o["value"]) for o in (p.get("options") or [])}
                if str(raw_v) in opts:
                    p["initial"] = str(raw_v)
            elif kind in ("int", "float"):
                if isinstance(raw_v, bool):
                    continue
                try:
                    fv = float(raw_v)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(fv):
                    continue
                if p.get("min") is not None:
                    fv = max(float(p["min"]), fv)
                if p.get("max") is not None:
                    fv = min(float(p["max"]), fv)
                p["initial"] = int(round(fv)) if kind == "int" else fv

    if hide_unknowns:
        disp = dict(scene.get("display") or {})
        disp["label_mode"] = "symbolic"
        disp["is_intuition_diagram"] = True
        scene["display"] = disp
        # Ensure at least one readout is masked and strip any measure_seg marks
        readouts = scene.get("readouts") or []
        if readouts and not any(bool(ro.get("mask_unknown")) for ro in readouts):
            readouts[0]["mask_unknown"] = True
        if scene.get("marks"):
            scene["marks"] = [m for m in scene["marks"] if m.get("kind") != "measure_seg"]

    if title is not None:
        safe_t = _sanitize_title(title)
        if safe_t:
            if eff_lang == "en":
                scene["title_en"] = safe_t
            else:
                scene["title_zh"] = safe_t

    if eff_lang == "en":
        for ro in scene.get("readouts") or []:
            if ro.get("label_en"):
                ro["label_zh"] = ro["label_en"]
        for p in scene.get("params") or []:
            if p.get("label_en"):
                p["label_zh"] = p["label_en"]

    # Per-problem customization hooks ("一题一图"): relabel nodes, fine-tune 3D camera, or adjust 2D bounds
    if isinstance(custom_labels, Mapping) and custom_labels:
        for node in scene.get("nodes") or []:
            nid = str(node.get("id") or "")
            if nid in custom_labels:
                safe_lbl = _sanitize_title(str(custom_labels[nid]), max_len=40)
                if safe_lbl:
                    node["label"] = safe_lbl

    if isinstance(camera, Mapping) and scene.get("engine") == "spatial3d":
        vp = dict(scene.get("viewport") or {})
        cam_cfg = dict(vp.get("camera") or {})
        for ck in ("yaw_deg", "pitch_deg", "fov_deg", "distance"):
            if ck in camera and isinstance(camera[ck], (int, float)) and not isinstance(camera[ck], bool) and math.isfinite(float(camera[ck])):
                cam_cfg[ck] = float(camera[ck])
        if camera.get("projection") in ("oblique_cavalier", "oblique_cabinet", "ortho", "perspective"):
            vp["projection"] = str(camera["projection"])
        vp["camera"] = cam_cfg
        scene["viewport"] = vp

    if isinstance(bounds, (list, tuple)) and len(bounds) == 4 and scene.get("engine") in ("euclid2d", "analytic2d"):
        try:
            bvals = [float(x) for x in bounds]
            if all(math.isfinite(x) for x in bvals) and bvals[0] < bvals[1] and bvals[2] < bvals[3]:
                vp = dict(scene.get("viewport") or {})
                vp["bounds"] = bvals
                scene["viewport"] = vp
        except (TypeError, ValueError):
            pass

    return scene


__all__ = [
    "EXTENDED_MOTHERBOARD_IDS",
    "LIST_MOTHERBOARD_IDS",
    "PHYSICS_MOTHERBOARD_IDS",
    "get_motherboard_spec",
    "instantiate_motherboard",
    "instantiate_physics_primitive",
    "resolve_physics_primitive_id",
]
