"""Pure-stdlib motherboard builders (analytic2d, spatial3d, physics/prob) for ``lucern.geom.v1``."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def _pf(
    name: str, zh: str, en: str, lo: float, hi: float, step: float, init: float,
    *, unit: str | None = None,
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "name": name, "label_zh": zh, "label_en": en, "kind": "float",
        "min": float(lo), "max": float(hi), "step": float(step), "initial": float(init), "role": "given",
    }
    if unit:
        d["unit"] = unit
    return d


def _pi(name: str, zh: str, en: str, lo: int, hi: int, step: int, init: int) -> dict[str, Any]:
    return {
        "name": name, "label_zh": zh, "label_en": en, "kind": "int",
        "min": int(lo), "max": int(hi), "step": int(step), "initial": int(init), "role": "given",
    }


def _ro(
    rid: str, zh: str, en: str, expr: str, *, prec: int = 2, unit: str = "", mask: bool = False,
    skip: list[str] | None = None,
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": rid, "label_zh": zh, "label_en": en, "expr": expr, "precision": int(prec), "mask_unknown": bool(mask),
    }
    if unit:
        d["unit"] = unit
    if skip:
        d["skip_if_undefined"] = skip
    return d


def _inv(name: str, expr: str, tol: float = 1e-10, skip: list[str] | None = None) -> dict[str, Any]:
    d: dict[str, Any] = {"name": name, "expr": expr, "tol": float(tol)}
    if skip:
        d["skip_if_undefined"] = skip
    return d


def _scene(
    mb_id: str, engine: str, reg: str, tzh: str, ten: str, szh: str, sen: str,
    vp: dict[str, Any], params: list[dict[str, Any]], nodes: list[dict[str, Any]],
    readouts: list[dict[str, Any]], invs: list[dict[str, Any]],
    *, marks: list[dict[str, Any]] | None = None,
    aux: list[dict[str, Any]] | None = None,
    hide_unknowns: bool = False,
) -> dict[str, Any]:
    sc: dict[str, Any] = {
        "schema_version": "lucern.geom.v1",
        "scene_id": f"mb.{mb_id}",
        "engine": engine,
        "register": reg,
        "lang": "zh",
        "title_zh": tzh,
        "title_en": ten,
        "subtitle_zh": szh,
        "subtitle_en": sen,
        "viewport": vp,
        "params": params,
        "nodes": nodes,
        "readouts": readouts,
        "invariants": invs,
        "display": {"label_mode": "symbolic" if hide_unknowns else "hybrid"},
    }
    if marks:
        sc["marks"] = marks
    if aux:
        sc["auxiliary_steps"] = aux
    return sc


def _vp2(bounds: list[float], *, grid: bool = True, axes: bool = True) -> dict[str, Any]:
    return {"width": 640, "height": 400, "bounds": bounds, "padding_px": 28, "show_grid": grid, "show_axes": axes}


def _vp3(proj: str, yaw: float, pitch: float, dist: float, wbox: list[float], *, grid: bool = False, axes: bool = False) -> dict[str, Any]:
    return {
        "width": 640, "height": 400, "padding_px": 28, "projection": proj,
        "camera": {"yaw_deg": yaw, "pitch_deg": pitch, "distance": dist},
        "world_box": wbox, "show_grid": grid, "show_axes": axes,
    }


# ── Analytic Geometry / Functions / Sequences (12, analytic2d) ───────────────


def _b_parabola_focal_chord(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_parabola_focal_chord", "analytic2d", "paper",
        "抛物线焦点弦长模型", "Parabola Focal Chord",
        "过焦点 F(p/2, 0) 的弦 AB 与准线距离恒等式", "Focal chord AB through F(p/2, 0) & directrix",
        _vp2([-2.5, 6.5, -5.0, 5.0]),
        [_pf("p", "焦准距 p", "Param p", 0.8, 1.8, 0.1, 1.4), _pf("theta_deg", "倾角 θ", "Angle θ", 50.0, 130.0, 2.0, 65.0, unit="°")],
        [
            {"id": "parab", "op": "fn_parametric", "x_expr": "t*t/(2*p)", "y_expr": "t", "t_range": [-4.2, 4.2], "samples": 160, "tone": "info", "stroke_w": 2.2},
            {"id": "D1", "op": "point_expr", "x": "-0.5*p", "y": "-4.5", "hidden": True},
            {"id": "D2", "op": "point_expr", "x": "-0.5*p", "y": "4.5", "hidden": True},
            {"id": "dir_line", "op": "line", "a": "D1", "b": "D2", "dashed": True, "tone": "muted"},
            {"id": "F", "op": "point_expr", "x": "0.5*p", "y": "0", "label": "F", "tone": "accent"},
            {"id": "A", "op": "point_expr", "x": "0.5*p + (p/(1-cos(theta_deg*pi/180)))*cos(theta_deg*pi/180)", "y": "(p/(1-cos(theta_deg*pi/180)))*sin(theta_deg*pi/180)", "label": "A", "tone": "ink"},
            {"id": "B", "op": "point_expr", "x": "0.5*p - (p/(1+cos(theta_deg*pi/180)))*cos(theta_deg*pi/180)", "y": "-(p/(1+cos(theta_deg*pi/180)))*sin(theta_deg*pi/180)", "label": "B", "tone": "ink"},
            {"id": "chord", "op": "segment", "a": "A", "b": "B", "tone": "accent", "stroke_w": 2.0},
            {"id": "d_AB", "op": "measure_dist", "a": "A", "b": "B"},
        ],
        [_ro("chord_len", "弦长 |AB|", "Chord |AB|", "d_AB", mask=hu), _ro("focus_x", "焦点横坐标", "Focus x", "0.5*p", mask=False)],
        [_inv("focal_chord_formula", "d_AB - 2*p/(sin(theta_deg*pi/180)*sin(theta_deg*pi/180))"), _inv("on_parabola_A", "pt_A_y*pt_A_y - 2*p*pt_A_x")],
        hide_unknowns=hu,
    )


def _b_ellipse_affine_circle(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_ellipse_affine_circle", "analytic2d", "paper",
        "椭圆仿射压缩与辅助圆", "Ellipse & Auxiliary Circle",
        "椭圆 x²/a² + y²/b² = 1 与圆 x² + y² = a² 伸缩对应", "Affine compression from auxiliary circle",
        _vp2([-8.0, 8.0, -4.8, 4.8]),
        [_pf("a", "半长轴 a", "Semi-major a", 2.6, 4.4, 0.2, 3.8), _pf("b", "半短轴 b", "Semi-minor b", 1.2, 2.4, 0.2, 2.0), _pf("t_deg", "离心角 t", "Eccentric t", 15.0, 165.0, 5.0, 50.0, unit="°")],
        [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "muted"},
            {"id": "aux_c", "op": "circle", "center": "O", "radius_expr": "a", "dashed": True, "tone": "muted"},
            {"id": "ell", "op": "fn_parametric", "x_expr": "a*cos(t)", "y_expr": "b*sin(t)", "t_range": [0.0, 6.2831853], "samples": 160, "tone": "info", "stroke_w": 2.2},
            {"id": "F1", "op": "point_expr", "x": "-sqrt(a*a-b*b)", "y": "0", "label": "F₁", "tone": "accent"},
            {"id": "F2", "op": "point_expr", "x": "sqrt(a*a-b*b)", "y": "0", "label": "F₂", "tone": "accent"},
            {"id": "P", "op": "point_expr", "x": "a*cos(t_deg*pi/180)", "y": "b*sin(t_deg*pi/180)", "label": "P", "tone": "ink"},
            {"id": "Q", "op": "point_expr", "x": "a*cos(t_deg*pi/180)", "y": "a*sin(t_deg*pi/180)", "label": "Q", "tone": "muted"},
            {"id": "s1", "op": "segment", "a": "P", "b": "F1", "tone": "accent"},
            {"id": "s2", "op": "segment", "a": "P", "b": "F2", "tone": "accent"},
            {"id": "drop", "op": "segment", "a": "Q", "b": "P", "dashed": True, "tone": "muted"},
            {"id": "d_PF1", "op": "measure_dist", "a": "P", "b": "F1"},
            {"id": "d_PF2", "op": "measure_dist", "a": "P", "b": "F2"},
        ],
        [_ro("pf_sum", "|PF₁|+|PF₂|", "|PF₁|+|PF₂|", "d_PF1+d_PF2", mask=hu), _ro("ecc", "离心率 e", "Eccentricity e", "sqrt(a*a-b*b)/a", mask=hu)],
        [_inv("ellipse_def", "d_PF1 + d_PF2 - 2*a")],
        hide_unknowns=hu,
    )


def _b_hyperbola_asymptote(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_hyperbola_asymptote", "analytic2d", "paper",
        "双曲线与渐近线", "Hyperbola & Asymptotes",
        "双曲线 x²/a² - y²/b² = 1 与焦点差", "Hyperbola branches, asymptotes & focal diff",
        _vp2([-6.5, 6.5, -5.0, 5.0]),
        [_pf("a", "半实轴 a", "Semi-major a", 1.2, 2.8, 0.1, 2.0), _pf("b", "半虚轴 b", "Semi-minor b", 1.0, 2.5, 0.1, 1.5), _pf("u", "参数 u", "Param u", 0.2, 1.3, 0.05, 0.85)],
        [
            {"id": "hyp_r", "op": "fn_parametric", "x_expr": "a*cosh(t)", "y_expr": "b*sinh(t)", "t_range": [-1.5, 1.5], "samples": 120, "tone": "info", "stroke_w": 2.2},
            {"id": "hyp_l", "op": "fn_parametric", "x_expr": "-a*cosh(t)", "y_expr": "b*sinh(t)", "t_range": [-1.5, 1.5], "samples": 120, "tone": "info", "stroke_w": 2.2},
            {"id": "asym1", "op": "fn_explicit", "expr": "(b/a)*x", "dashed": True, "tone": "muted"},
            {"id": "asym2", "op": "fn_explicit", "expr": "-(b/a)*x", "dashed": True, "tone": "muted"},
            {"id": "F1", "op": "point_expr", "x": "-hypot(a,b)", "y": "0", "label": "F₁", "tone": "accent"},
            {"id": "F2", "op": "point_expr", "x": "hypot(a,b)", "y": "0", "label": "F₂", "tone": "accent"},
            {"id": "P", "op": "point_expr", "x": "a*cosh(u)", "y": "b*sinh(u)", "label": "P", "tone": "ink"},
            {"id": "s1", "op": "segment", "a": "P", "b": "F1", "tone": "accent"},
            {"id": "s2", "op": "segment", "a": "P", "b": "F2", "tone": "accent"},
            {"id": "d_PF1", "op": "measure_dist", "a": "P", "b": "F1"},
            {"id": "d_PF2", "op": "measure_dist", "a": "P", "b": "F2"},
        ],
        [_ro("pf_diff", "||PF₁|-|PF₂||", "||PF₁|-|PF₂||", "abs(d_PF1-d_PF2)", mask=hu), _ro("asym_k", "渐近线斜率 b/a", "Slope b/a", "b/a", mask=hu)],
        [_inv("hyperbola_def", "abs(d_PF1 - d_PF2) - 2*a")],
        hide_unknowns=hu,
    )


def _b_conic_pole_polar(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_conic_pole_polar", "analytic2d", "paper",
        "圆锥曲线极点与极线", "Conic Pole & Polar Line",
        "极点 P(x₀,y₀) 对应椭圆的极线 x₀x/a² + y₀y/b² = 1", "Polar line x₀x/a² + y₀y/b² = 1 of pole P",
        _vp2([-5.0, 6.5, -4.0, 4.0]),
        [_pf("a", "半长轴 a", "Semi-major a", 2.2, 3.5, 0.1, 3.0), _pf("b", "半短轴 b", "Semi-minor b", 1.5, 2.6, 0.1, 2.0), _pf("px", "极点 x₀", "Pole x₀", 3.8, 5.4, 0.1, 4.4), _pf("py", "极点 y₀", "Pole y₀", -1.8, 1.8, 0.1, 1.0)],
        [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "muted"},
            {"id": "ell", "op": "fn_parametric", "x_expr": "a*cos(t)", "y_expr": "b*sin(t)", "t_range": [0.0, 6.2831853], "samples": 160, "tone": "info", "stroke_w": 2.2},
            {"id": "P", "op": "point_expr", "x": "px", "y": "py", "label": "P", "tone": "accent"},
            {"id": "M", "op": "point_expr", "x": "(px/(a*a))/((px/(a*a))*(px/(a*a))+(py/(b*b))*(py/(b*b)))", "y": "(py/(b*b))/((px/(a*a))*(px/(a*a))+(py/(b*b))*(py/(b*b)))", "label": "M", "tone": "ok"},
            {"id": "Q1", "op": "point_expr", "x": "pt_M_x - 4*(py/(b*b))", "y": "pt_M_y + 4*(px/(a*a))", "hidden": True},
            {"id": "Q2", "op": "point_expr", "x": "pt_M_x + 4*(py/(b*b))", "y": "pt_M_y - 4*(px/(a*a))", "hidden": True},
            {"id": "polar", "op": "line", "a": "Q1", "b": "Q2", "tone": "accent", "stroke_w": 2.0},
            {"id": "op_seg", "op": "segment", "a": "O", "b": "P", "dashed": True, "tone": "muted"},
        ],
        [_ro("polar_x_int", "极线 x 截距 a²/x₀", "x-intercept a²/x₀", "(a*a)/px", mask=hu), _ro("mx", "垂足 M 横坐标", "Foot Mx", "pt_M_x", mask=hu)],
        [_inv("polar_eq", "px*pt_M_x/(a*a) + py*pt_M_y/(b*b) - 1")],
        hide_unknowns=hu,
    )


def _b_monge_circle(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_monge_circle", "analytic2d", "paper",
        "椭圆蒙日圆（正交切线轨迹）", "Monge Orthoptic Circle",
        "椭圆两条互相垂直切线的交点 P 轨迹为 x² + y² = a² + b²", "Intersection P of perpendicular tangents lies on x²+y²=a²+b²",
        _vp2([-8.0, 8.0, -4.8, 4.8]),
        [_pf("a", "半长轴 a", "Semi-major a", 2.0, 3.4, 0.2, 2.8), _pf("b", "半短轴 b", "Semi-minor b", 1.2, 2.4, 0.2, 1.8), _pf("phi_deg", "切线角 φ", "Angle φ", 15.0, 75.0, 3.0, 38.0, unit="°")],
        [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "muted"},
            {"id": "monge", "op": "circle", "center": "O", "radius_expr": "hypot(a,b)", "dashed": True, "tone": "ok"},
            {"id": "ell", "op": "fn_parametric", "x_expr": "a*cos(t)", "y_expr": "b*sin(t)", "t_range": [0.0, 6.2831853], "samples": 160, "tone": "info", "stroke_w": 2.2},
            {"id": "T1", "op": "point_expr", "x": "a*a*cos(phi_deg*pi/180)/hypot(a*cos(phi_deg*pi/180), b*sin(phi_deg*pi/180))", "y": "b*b*sin(phi_deg*pi/180)/hypot(a*cos(phi_deg*pi/180), b*sin(phi_deg*pi/180))", "label": "T₁", "tone": "ink"},
            {"id": "T2", "op": "point_expr", "x": "-a*a*sin(phi_deg*pi/180)/hypot(a*sin(phi_deg*pi/180), b*cos(phi_deg*pi/180))", "y": "b*b*cos(phi_deg*pi/180)/hypot(a*sin(phi_deg*pi/180), b*cos(phi_deg*pi/180))", "label": "T₂", "tone": "ink"},
            {"id": "P", "op": "point_expr", "x": "hypot(a*cos(phi_deg*pi/180),b*sin(phi_deg*pi/180))*cos(phi_deg*pi/180) - hypot(a*sin(phi_deg*pi/180),b*cos(phi_deg*pi/180))*sin(phi_deg*pi/180)", "y": "hypot(a*cos(phi_deg*pi/180),b*sin(phi_deg*pi/180))*sin(phi_deg*pi/180) + hypot(a*sin(phi_deg*pi/180),b*cos(phi_deg*pi/180))*cos(phi_deg*pi/180)", "label": "P", "tone": "accent"},
            {"id": "t_l1", "op": "line", "a": "P", "b": "T1", "tone": "accent"},
            {"id": "t_l2", "op": "line", "a": "P", "b": "T2", "tone": "accent"},
            {"id": "d_OP", "op": "measure_dist", "a": "O", "b": "P"},
            {"id": "ang_P", "op": "measure_angle_deg", "a": "T1", "vertex": "P", "c": "T2"},
        ],
        [_ro("monge_r", "蒙日圆半径", "Monge radius", "d_OP", mask=hu), _ro("orth_ang", "切线夹角", "Tangent angle", "ang_P", unit="°", mask=False)],
        [_inv("monge_radius", "d_OP - hypot(a,b)"), _inv("orth_90", "ang_P - 90.0", tol=1e-7)],
        marks=[{"id": "ra_P", "kind": "right_angle", "a": "T1", "vertex": "P", "c": "T2", "tone": "accent"}],
        hide_unknowns=hu,
    )


def _b_quadratic_roots_vertex(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_quadratic_roots_vertex", "analytic2d", "paper",
        "二次函数顶点与判别式", "Quadratic Vertex & Roots",
        "抛物线 y = a(x - h)² + k 的顶点、对称轴与根分布", "Vertex form y = a(x-h)² + k & discriminant",
        _vp2([-5.5, 6.5, -4.5, 6.0]),
        [_pf("a", "开口系数 a", "Coeff a", 0.3, 1.5, 0.1, 0.6), _pf("h", "顶点横坐标 h", "Vertex h", -2.5, 2.5, 0.2, 1.0), _pf("k", "顶点纵坐标 k", "Vertex k", -3.2, 1.5, 0.2, -2.0)],
        [
            {"id": "fn", "op": "fn_explicit", "expr": "a*(x-h)*(x-h)+k", "tone": "info", "stroke_w": 2.2},
            {"id": "V", "op": "point_expr", "x": "h", "y": "k", "label": "V", "tone": "accent"},
            {"id": "Vt", "op": "point_expr", "x": "h", "y": "k+3", "hidden": True},
            {"id": "sym_ax", "op": "line", "a": "V", "b": "Vt", "dashed": True, "tone": "muted"},
        ],
        [_ro("discrim", "判别式 Δ", "Discriminant Δ", "-4*a*k", mask=hu), _ro("root_span", "两根间距", "Root span", "2*sqrt(max(0,-k/a))", mask=hu)],
        [_inv("vertex_on_curve", "a*(pt_V_x-h)*(pt_V_x-h)+k - pt_V_y")],
        hide_unknowns=hu,
    )


def _b_abs_folding_graph(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_abs_folding_graph", "analytic2d", "paper",
        "绝对值翻折函数 y = |x² - a²|", "Absolute Folding Graph",
        "将 y = x² - a² 轴下部分翻折至上方与水平线 y = c 交点", "Folding negative branch upward vs horizontal y = c",
        _vp2([-4.0, 4.0, -0.8, 5.5]),
        [_pf("a", "零点参数 a", "Zero param a", 1.0, 2.2, 0.1, 1.8), _pf("c", "水平线高度 c", "Level c", 0.4, 3.2, 0.2, 1.5)],
        [
            {"id": "curve", "op": "fn_explicit", "expr": "abs(x*x - a*a)", "tone": "info", "stroke_w": 2.2},
            {"id": "hline", "op": "fn_explicit", "expr": "c", "tone": "accent", "dashed": True},
            {"id": "P_peak", "op": "point_expr", "x": "0", "y": "a*a", "label": "M", "tone": "accent"},
            {"id": "Z_l", "op": "point_expr", "x": "-a", "y": "0", "label": "A", "tone": "ink"},
            {"id": "Z_r", "op": "point_expr", "x": "a", "y": "0", "label": "B", "tone": "ink"},
        ],
        [_ro("peak_h", "翻折峰高 a²", "Fold peak a²", "a*a", mask=hu), _ro("zero_span", "两零点间距 2a", "Zero span 2a", "2*a", mask=hu)],
        [_inv("peak_check", "pt_P_peak_y - a*a")],
        hide_unknowns=hu,
    )


def _b_secant_tangent_derivative(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_secant_tangent_derivative", "analytic2d", "paper",
        "割线逼近切线与导数定义", "Secant to Tangent Derivative",
        "当步长 h 趋近 0 时割线 PQ 趋向切线", "Secant slope (f(x₀+h)-f(x₀))/h approaches f'(x₀)",
        _vp2([-1.5, 4.8, -0.5, 6.0]),
        [_pf("x0", "切点 x₀", "Point x₀", 0.5, 2.0, 0.1, 1.2), _pf("h", "增量 h", "Step h", 0.2, 1.8, 0.1, 1.1)],
        [
            {"id": "fn", "op": "fn_explicit", "expr": "0.35*x*x + 0.5", "tone": "info", "stroke_w": 2.2},
            {"id": "tan_line", "op": "tangent_secant", "fn_id": "fn", "x0_expr": "x0", "tone": "ok", "stroke_w": 1.8},
            {"id": "sec_line", "op": "tangent_secant", "fn_id": "fn", "x0_expr": "x0", "h_expr": "h", "tone": "accent", "dashed": True, "stroke_w": 1.8},
            {"id": "P", "op": "point_expr", "x": "x0", "y": "0.35*x0*x0+0.5", "label": "P", "tone": "ok"},
            {"id": "Q", "op": "point_expr", "x": "x0+h", "y": "0.35*(x0+h)*(x0+h)+0.5", "label": "Q", "tone": "accent"},
        ],
        [_ro("sec_k", "割线斜率", "Secant slope", "sec_line", mask=False), _ro("tan_k", "切线导数 f'(x₀)", "Derivative f'(x₀)", "tan_line", mask=hu)],
        [_inv("tan_exact", "tan_line - 0.7*x0", tol=1e-7), _inv("sec_exact", "sec_line - (0.7*x0 + 0.35*h)", tol=1e-7)],
        hide_unknowns=hu,
    )


def _b_riemann_definite_integral(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_riemann_definite_integral", "analytic2d", "paper",
        "黎曼和矩形逼近定积分", "Riemann Sum & Definite Integral",
        "中点矩形和随分割数 n 增大收敛至曲边梯形面积", "Midpoint rectangles converge to definite integral",
        _vp2([-0.8, 4.8, -0.6, 6.0]),
        [_pi("n", "分割数 n", "Subintervals n", 2, 24, 1, 6), _pf("b", "右端点 b", "Upper bound b", 2.0, 4.0, 0.2, 3.0)],
        [
            {"id": "fn", "op": "fn_explicit", "expr": "0.3*x*x + 0.4", "tone": "ink", "stroke_w": 2.2},
            {"id": "rsum", "op": "riemann_sum", "fn_id": "fn", "a_expr": "0", "b_expr": "b", "n_param": "n", "rule": "mid", "tone": "info", "fill_alpha": 0.24},
        ],
        [_ro("riemann_val", "黎曼和近似", "Riemann sum", "rsum", mask=hu), _ro("exact_val", "定积分真值", "Exact integral", "0.1*b*b*b+0.4*b", mask=hu)],
        [_inv("mid_quad_exact", "rsum - (0.1*b*b*b + 0.4*b - 0.025*b*b*b/(n*n))")],
        hide_unknowns=hu,
    )


def _b_arithmetic_sequence_stairs(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_arithmetic_sequence_stairs", "analytic2d", "instrument",
        "等差数列阶梯柱与前 n 项和", "Arithmetic Sequence Stairs",
        "aₙ = a₁ + (n-1)d 线性包络与梯形求面积", "Linear envelope aₙ = a₁ + (n-1)d & partial sum",
        _vp2([0.0, 7.5, 0.0, 8.5]),
        [_pf("a1", "首项 a₁", "First term a₁", 0.5, 2.5, 0.1, 1.0), _pf("d", "公差 d", "Diff d", 0.2, 1.0, 0.1, 0.6)],
        [
            {"id": "bars", "op": "dist_bar_balance", "xs": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], "ps_exprs": ["a1", "a1+d", "a1+2*d", "a1+3*d", "a1+4*d", "a1+5*d"], "show_fulcrum": False, "discrete_bars": True, "tone": "info"},
            {"id": "env", "op": "fn_explicit", "expr": "a1 + (x-1)*d", "domain": [1.0, 6.0], "tone": "accent", "dashed": True, "stroke_w": 1.8},
        ],
        [_ro("a6", "第 6 项 a₆", "Term a₆", "a1+5*d", mask=hu), _ro("s6", "前 6 项和 S₆", "Sum S₆", "6*a1+15*d", mask=hu)],
        [_inv("arith_sum_id", "6*a1 + 15*d - 3*(a1 + (a1+5*d))")],
        hide_unknowns=hu,
    )


def _b_geometric_sequence_decay(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_geometric_sequence_decay", "analytic2d", "instrument",
        "等比数列衰减与无穷级数极限", "Geometric Sequence & Infinite Sum",
        "公比 0 < q < 1 时项指数衰减且部分和趋近 a₁/(1-q)", "Exponential decay aₙ = a₁qⁿ⁻¹ & convergent sum",
        _vp2([0.0, 7.5, 0.0, 6.0]),
        [_pf("a1", "首项 a₁", "First term a₁", 2.0, 5.0, 0.2, 4.0), _pf("q", "公比 q", "Ratio q", 0.3, 0.85, 0.05, 0.6)],
        [
            {"id": "bars", "op": "dist_bar_balance", "xs": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], "ps_exprs": ["a1", "a1*q", "a1*q*q", "a1*q*q*q", "a1*q*q*q*q", "a1*q*q*q*q*q"], "show_fulcrum": False, "discrete_bars": True, "tone": "ok"},
            {"id": "env", "op": "fn_explicit", "expr": "a1*pow(q, x-1)", "domain": [1.0, 6.0], "tone": "accent", "dashed": True, "stroke_w": 1.8},
        ],
        [_ro("s6", "前 6 项和 S₆", "Sum S₆", "a1*(1-pow(q,6))/(1-q)", mask=hu), _ro("sinf", "无穷和 S∞", "Infinite S∞", "a1/(1-q)", mask=hu)],
        [_inv("geom_sum_id", "a1*(1+q+q*q+q*q*q+q*q*q*q+q*q*q*q*q) - a1*(1-pow(q,6))/(1-q)")],
        hide_unknowns=hu,
    )


def _b_trig_unit_circle_wave(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_trig_unit_circle_wave", "analytic2d", "paper",
        "圆周旋转与正弦波联动", "Unit Circle & Sine Wave",
        "旋转半径端点纵坐标实时映射为 y = A sin(ωx)", "Rotating vector projection maps to y = A sin(ωx)",
        _vp2([-3.8, 7.0, -2.8, 2.8]),
        [_pf("A", "振幅 A", "Amplitude A", 0.8, 2.0, 0.1, 1.5), _pf("omega", "角频率 ω", "Freq ω", 0.8, 2.0, 0.1, 1.2), _pf("theta_deg", "相位角 θ", "Phase θ", 15.0, 330.0, 5.0, 50.0, unit="°")],
        [
            {"id": "C", "op": "point_free", "x": -1.6, "y": 0.0, "label": "C", "tone": "muted"},
            {"id": "circ", "op": "circle", "center": "C", "radius_expr": "A", "tone": "muted"},
            {"id": "P", "op": "point_expr", "x": "-1.6 + A*cos(theta_deg*pi/180)", "y": "A*sin(theta_deg*pi/180)", "label": "P", "tone": "accent"},
            {"id": "wave", "op": "fn_explicit", "expr": "A*sin(omega*x)", "domain": [0.0, 6.5], "tone": "info", "stroke_w": 2.2},
            {"id": "Q", "op": "point_expr", "x": "theta_deg*pi/(180*omega)", "y": "A*sin(theta_deg*pi/180)", "label": "Q", "tone": "ink"},
            {"id": "rad", "op": "segment", "a": "C", "b": "P", "tone": "accent", "stroke_w": 2.0},
            {"id": "link", "op": "segment", "a": "P", "b": "Q", "dashed": True, "tone": "accent"},
        ],
        [_ro("y_val", "纵坐标 y", "Value y", "A*sin(theta_deg*pi/180)", mask=hu), _ro("period", "周期 T", "Period T", "2*pi/omega", mask=hu)],
        [_inv("same_height", "pt_P_y - pt_Q_y")],
        hide_unknowns=hu,
    )


# ── Solid Geometry & 3D (7, spatial3d) ───────────────────────────────────────


def _b_cube_three_point_section(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_cube_three_point_section", "spatial3d", "blueprint",
        "正方体三点截面", "Cube Three-Point Section",
        "棱 AB, AD, AA₁ 上动点 P, Q, R 确定的平面截面", "Cross-section of plane through P on AB, Q on AD, R on AA₁",
        _vp3("oblique_cavalier", 35.0, 24.0, 16.0, [0.0, 4.0, 0.0, 4.0, 0.0, 4.0]),
        [_pf("t1", "P 比例 t₁", "Ratio t₁", 0.25, 0.85, 0.05, 0.55), _pf("t2", "Q 比例 t₂", "Ratio t₂", 0.25, 0.85, 0.05, 0.55), _pf("t3", "R 比例 t₃", "Ratio t₃", 0.25, 0.85, 0.05, 0.55)],
        [
            {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
            {"id": "P", "op": "point3_on_edge", "mesh": "cube", "edge": ["A", "B"], "t_param": "t1", "label": "P", "tone": "accent"},
            {"id": "Q", "op": "point3_on_edge", "mesh": "cube", "edge": ["A", "D"], "t_param": "t2", "label": "Q", "tone": "accent"},
            {"id": "R", "op": "point3_on_edge", "mesh": "cube", "edge": ["A", "A1"], "t_param": "t3", "label": "R", "tone": "accent"},
            {"id": "pln", "op": "plane_3pt", "a": "P", "b": "Q", "c": "R"},
            {"id": "sec", "op": "section_poly", "mesh": "cube", "plane": "pln", "hlr_split": True, "tone": "accent", "fill_alpha": 0.24},
            {"id": "m_area", "op": "measure_poly3", "poly": "sec", "prop": "area"},
            {"id": "m_nv", "op": "measure_poly3", "poly": "sec", "prop": "nv"},
        ],
        [_ro("sec_area", "截面面积", "Section area", "m_area", mask=hu), _ro("sec_nv", "边数", "Vertices", "m_nv", prec=0, mask=hu)],
        [_inv("tri_sec_area", "m_area - 8*sqrt(t1*t1*t2*t2 + t2*t2*t3*t3 + t3*t3*t1*t1)")],
        hide_unknowns=hu,
    )


def _b_pyramid_dihedral_angle(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_pyramid_dihedral_angle", "spatial3d", "blueprint",
        "正四棱锥二面角", "Regular Pyramid Dihedral Angle",
        "侧面与底面所成二面角平面角 ∠PMO", "Dihedral plane angle ∠PMO between lateral face and base",
        _vp3("oblique_cavalier", 32.0, 24.0, 16.0, [0.0, 4.0, 0.0, 4.0, 0.0, 5.2]),
        [_pf("h", "棱锥高 h", "Height h", 2.2, 5.0, 0.2, 3.4)],
        [
            {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "A"},
            {"id": "B", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 0.0, "label": "B"},
            {"id": "C", "op": "point3_free", "x": 4.0, "y": 4.0, "z": 0.0, "label": "C"},
            {"id": "D", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 0.0, "label": "D"},
            {"id": "O", "op": "point3_free", "x": 2.0, "y": 2.0, "z": 0.0, "label": "O", "tone": "muted"},
            {"id": "M", "op": "point3_free", "x": 4.0, "y": 2.0, "z": 0.0, "label": "M", "tone": "info"},
            {"id": "P", "op": "point3_expr", "x": "2", "y": "2", "z": "h", "label": "P", "tone": "accent"},
            {"id": "ab", "op": "segment3", "a": "A", "b": "B", "dashed": True}, {"id": "bc", "op": "segment3", "a": "B", "b": "C"},
            {"id": "cd", "op": "segment3", "a": "C", "b": "D"}, {"id": "da", "op": "segment3", "a": "D", "b": "A", "dashed": True},
            {"id": "pa", "op": "segment3", "a": "P", "b": "A", "dashed": True}, {"id": "pb", "op": "segment3", "a": "P", "b": "B"},
            {"id": "pc", "op": "segment3", "a": "P", "b": "C"}, {"id": "pd", "op": "segment3", "a": "P", "b": "D"},
            {"id": "po", "op": "segment3", "a": "P", "b": "O", "dashed": True, "tone": "accent"},
            {"id": "om", "op": "segment3", "a": "O", "b": "M", "dashed": True, "tone": "info"},
            {"id": "pm", "op": "segment3", "a": "P", "b": "M", "tone": "info"},
            {"id": "ang_d", "op": "measure_angle3_deg", "a": "O", "vertex": "M", "c": "P"},
            {"id": "d_pm", "op": "measure_dist3", "a": "P", "b": "M"},
        ],
        [_ro("dihedral", "二面角 ∠PMO", "Dihedral ∠PMO", "ang_d", unit="°", mask=hu), _ro("slant_h", "斜高 PM", "Slant PM", "d_pm", mask=hu)],
        [_inv("dihedral_tan", "ang_d - atan2(h,2)*180/pi"), _inv("slant_pyth", "d_pm - hypot(h,2)")],
        hide_unknowns=hu,
    )


def _b_cylinder_cone_net(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_cylinder_cone_net", "spatial3d", "blueprint",
        "立体展开图与表面最短路径", "Unfolded Net & Shortest Geodesic",
        "沿棱展开立方体面为平面，求解表面两点间测地线", "Rodrigues net unfolding & shortest surface geodesic",
        _vp3("ortho", 35.0, 28.0, 18.0, [-3.0, 9.0, -3.0, 9.0, -1.0, 4.0]),
        [_pf("fold", "展开程度", "Unfold", 0.0, 1.0, 0.05, 0.75)],
        [
            {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 2.5, "hlr_dashed": True, "label_vertices": False, "tone": "ink"},
            {"id": "net", "op": "unfold_net", "mesh": "cube", "fold_param": "fold", "show_geodesic": {"start": "A", "end": "C1"}, "tone": "info"},
        ],
        [_ro("geo_len", "表面最短距离", "Geodesic length", "net", mask=hu)],
        [_inv("geodesic_exact", "net - 2.5*sqrt(5)")],
        hide_unknowns=hu,
    )


def _b_sphere_inscribed_polyhedron(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_sphere_inscribed_polyhedron", "spatial3d", "blueprint",
        "正方体外接球与体对角线", "Circumscribed Sphere of Cube",
        "正方体体对角线即外接球直径 2R = √3 a", "Cube space diagonal equals sphere diameter 2R = √3 a",
        _vp3("ortho", 35.0, 22.0, 16.0, [-1.8, 4.8, -1.8, 4.8, -1.8, 4.8]),
        [_pf("t", "截面高度比例 t", "Height ratio t", 0.15, 0.85, 0.05, 0.5)],
        [
            {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 3.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
            {"id": "O", "op": "point3_free", "x": 1.5, "y": 1.5, "z": 1.5, "label": "O", "tone": "accent"},
            {"id": "sph", "op": "sphere", "center": "O", "radius_expr": "1.5*sqrt(3)", "wireframe_rings": 3, "tone": "info"},
            {"id": "A_pt", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
            {"id": "C1_pt", "op": "point3_free", "x": 3.0, "y": 3.0, "z": 3.0, "hidden": True},
            {"id": "diag", "op": "segment3", "a": "A_pt", "b": "C1_pt", "tone": "accent", "stroke_w": 2.2},
            {"id": "P", "op": "point3_on_edge", "mesh": "cube", "edge": ["A", "A1"], "t_param": "t", "label": "P", "tone": "ok"},
            {"id": "d_diag", "op": "measure_dist3", "a": "A_pt", "b": "C1_pt"},
        ],
        [_ro("sphere_r", "外接球半径 R", "Circumradius R", "0.5*d_diag", mask=hu), _ro("diag_len", "体对角线 AC₁", "Diagonal AC₁", "d_diag", mask=hu)],
        [_inv("cube_diag", "d_diag - 3*sqrt(3)")],
        hide_unknowns=hu,
    )


def _b_space_vectors_projection(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_space_vectors_projection", "spatial3d", "instrument",
        "空间向量投影与夹角", "3D Vector Projection & Angle",
        "空间向量 OA 与 OB 的夹角及 xOy 平面正交投影 OP", "Angle between 3D vectors & xOy projection OP",
        _vp3("oblique_cavalier", 35.0, 25.0, 15.0, [0.0, 4.0, 0.0, 3.5, 0.0, 3.5], grid=True, axes=True),
        [_pf("ax", "向量分量 ax", "Comp ax", 1.0, 3.5, 0.25, 2.5), _pf("ay", "向量分量 ay", "Comp ay", 0.5, 3.0, 0.25, 1.5), _pf("az", "向量分量 az", "Comp az", 1.0, 3.5, 0.25, 2.5)],
        [
            {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "muted"},
            {"id": "A", "op": "point3_expr", "x": "ax", "y": "ay", "z": "az", "label": "A", "tone": "accent"},
            {"id": "B", "op": "point3_free", "x": 3.0, "y": 0.5, "z": 0.0, "label": "B", "tone": "info"},
            {"id": "P", "op": "point3_expr", "x": "ax", "y": "ay", "z": "0", "label": "P", "tone": "ok"},
            {"id": "vecA", "op": "vector3", "origin": "O", "tip": "A", "tone": "accent", "stroke_w": 2.2},
            {"id": "vecB", "op": "vector3", "origin": "O", "tip": "B", "tone": "info", "stroke_w": 2.2},
            {"id": "drop", "op": "segment3", "a": "A", "b": "P", "dashed": True, "tone": "muted"},
            {"id": "proj", "op": "segment3", "a": "O", "b": "P", "tone": "ok"},
            {"id": "d_OA", "op": "measure_dist3", "a": "O", "b": "A"},
            {"id": "ang_AB", "op": "measure_angle3_deg", "a": "A", "vertex": "O", "c": "B"},
        ],
        [_ro("norm_a", "模长 |OA|", "Norm |OA|", "d_OA", mask=hu), _ro("ang_deg", "向量夹角", "Angle(OA,OB)", "ang_AB", unit="°", mask=hu)],
        [_inv("norm3_pyth", "d_OA - sqrt(ax*ax + ay*ay + az*az)")],
        hide_unknowns=hu,
    )


def _b_skew_lines_distance(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_skew_lines_distance", "spatial3d", "blueprint",
        "异面直线距离与公垂线", "Skew Lines & Common Perpendicular",
        "棱 AB 与 CC₁ 公垂线段为 BC，动点连线 PQ ≥ BC", "Common perpendicular BC between skew edges AB and CC₁",
        _vp3("oblique_cavalier", 35.0, 25.0, 16.0, [0.0, 4.0, 0.0, 4.0, 0.0, 4.0]),
        [_pf("t", "动点参数 t", "Param t", 0.15, 0.85, 0.05, 0.5)],
        [
            {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
            {"id": "P", "op": "point3_on_edge", "mesh": "cube", "edge": ["A", "B"], "t_param": "t", "label": "P", "tone": "accent"},
            {"id": "Q", "op": "point3_on_edge", "mesh": "cube", "edge": ["C", "C1"], "t_param": "t", "label": "Q", "tone": "accent"},
            {"id": "Bp", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 0.0, "hidden": True},
            {"id": "Cp", "op": "point3_free", "x": 4.0, "y": 4.0, "z": 0.0, "hidden": True},
            {"id": "pq", "op": "segment3", "a": "P", "b": "Q", "tone": "accent", "stroke_w": 2.2},
            {"id": "bc_perp", "op": "segment3", "a": "Bp", "b": "Cp", "tone": "ok", "stroke_w": 2.4},
            {"id": "d_PQ", "op": "measure_dist3", "a": "P", "b": "Q"},
            {"id": "d_BC", "op": "measure_dist3", "a": "Bp", "b": "Cp"},
        ],
        [_ro("min_d", "异面直线距离", "Skew distance", "d_BC", mask=hu), _ro("pq_d", "动线段 |PQ|", "Segment |PQ|", "d_PQ", mask=False)],
        [_inv("pq_exact", "d_PQ - sqrt((4-4*t)*(4-4*t) + 16 + 16*t*t)")],
        hide_unknowns=hu,
    )


def _b_quadric_saddle_ellipsoid(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_quadric_saddle_ellipsoid", "spatial3d", "instrument",
        "二次曲面形态过渡（马鞍面 / 抛物面）", "Quadric Surface: Saddle & Paraboloid",
        "参数 k 改变二次型 z = 0.35(x² + ky²) 曲率符号", "Quadratic form z = 0.35(x² + ky²) curvature transition",
        _vp3("ortho", 38.0, 26.0, 15.0, [-2.5, 2.5, -2.5, 2.5, -2.5, 3.2], axes=True),
        [_pf("k", "曲率比 k", "Ratio k", -1.2, 1.2, 0.1, -0.8)],
        [
            {"id": "surf", "op": "surface_3d", "z_expr": "0.35*(x*x + k*y*y)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 16, "project_contours": True, "tone": "info"},
            {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "accent"},
        ],
        [_ro("z_corner", "角点高度", "Corner z", "0.35*(4+4*k)", mask=hu), _ro("k_val", "主曲率比 k", "Ratio k", "k", mask=False)],
        [_inv("origin_zero", "pt_O_x*pt_O_x + pt_O_y*pt_O_y + pt_O_z*pt_O_z")],
        hide_unknowns=hu,
    )


# ── Physics & Probability (6, analytic2d / euclid2d) ─────────────────────────


def _b_incline_fbd_vectors(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_incline_fbd_vectors", "euclid2d", "instrument",
        "斜面受力分解与摩擦平衡", "Inclined Plane Free-Body Diagram",
        "重力分解为沿斜面向下分力 mg sinθ 与法向分力 mg cosθ", "Gravity decomposition mg sinθ, normal N & friction f",
        _vp2([-1.5, 8.5, -1.5, 5.5], grid=False, axes=False),
        [
            _pf("theta_deg", "倾角 θ", "Incline θ", 18.0, 48.0, 2.0, 30.0, unit="°"),
            _pf("mg", "重力 mg", "Weight mg", 10.0, 36.0, 2.0, 20.0, unit="N"),
            _pf("mu", "摩擦因数 μ", "Friction μ", 0.1, 0.5, 0.05, 0.25),
        ],
        [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "ink"},
            {"id": "R", "op": "point_expr", "x": "6*cos(theta_deg*pi/180)", "y": "0", "tone": "ink"},
            {"id": "T", "op": "point_expr", "x": "6*cos(theta_deg*pi/180)", "y": "6*sin(theta_deg*pi/180)", "tone": "ink"},
            {"id": "wedge", "op": "polygon", "pts": ["O", "R", "T"], "fill_alpha": 0.08, "tone": "ink"},
            {"id": "M", "op": "point_expr", "x": "3.2*cos(theta_deg*pi/180) - 0.35*sin(theta_deg*pi/180)", "y": "3.2*sin(theta_deg*pi/180) + 0.35*cos(theta_deg*pi/180)", "label": "m", "tone": "ink"},
            {"id": "G_tip", "op": "point_expr", "x": "pt_M_x", "y": "pt_M_y - 0.045*mg", "label": "mg", "tone": "risk"},
            {"id": "N_tip", "op": "point_expr", "x": "pt_M_x - 0.045*mg*cos(theta_deg*pi/180)*sin(theta_deg*pi/180)", "y": "pt_M_y + 0.045*mg*cos(theta_deg*pi/180)*cos(theta_deg*pi/180)", "label": "N", "tone": "info"},
            {"id": "f_tip", "op": "point_expr", "x": "pt_M_x + 0.045*mg*min(sin(theta_deg*pi/180), mu*cos(theta_deg*pi/180))*cos(theta_deg*pi/180)", "y": "pt_M_y + 0.045*mg*min(sin(theta_deg*pi/180), mu*cos(theta_deg*pi/180))*sin(theta_deg*pi/180)", "label": "f", "tone": "ok"},
            {"id": "vec_G", "op": "segment", "a": "M", "b": "G_tip", "tone": "risk", "stroke_w": 2.2},
            {"id": "vec_N", "op": "segment", "a": "M", "b": "N_tip", "tone": "info", "stroke_w": 2.2},
            {"id": "vec_f", "op": "segment", "a": "M", "b": "f_tip", "tone": "ok", "stroke_w": 2.2},
        ],
        [
            _ro("gx", "下滑分力 mg sinθ", "Downslope mg sinθ", "mg*sin(theta_deg*pi/180)", unit="N", mask=hu),
            _ro("fn", "支持力 N", "Normal N", "mg*cos(theta_deg*pi/180)", unit="N", mask=hu),
            _ro("f_max", "最大静摩擦", "Max static f", "mu*mg*cos(theta_deg*pi/180)", unit="N", mask=hu),
        ],
        [_inv("force_norm_sq", "(mg*sin(theta_deg*pi/180))*(mg*sin(theta_deg*pi/180)) + (mg*cos(theta_deg*pi/180))*(mg*cos(theta_deg*pi/180)) - mg*mg")],
        marks=[{"id": "ang_t", "kind": "angle_arc", "a": "R", "vertex": "O", "c": "T", "tone": "accent"}],
        hide_unknowns=hu,
    )


def _b_projectile_parabola_vec(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_projectile_parabola_vec", "analytic2d", "instrument",
        "斜抛运动轨迹与射程", "Projectile Motion Trajectory",
        "初速度 v₀ 与抛射角 α 决定最大高度 H 与水平射程 R", "Initial velocity v₀ & launch angle α govern height H & range R",
        _vp2([-1.0, 22.0, -1.0, 11.0]),
        [_pf("v0", "初速 v₀", "Init v₀", 6.0, 13.0, 0.5, 10.0, unit="m/s"), _pf("alpha_deg", "抛射角 α", "Angle α", 25.0, 70.0, 5.0, 45.0, unit="°"), _pf("g", "重力加速度 g", "Gravity g", 9.8, 10.0, 0.2, 9.8)],
        [
            {"id": "traj", "op": "fn_explicit", "expr": "x*tan(alpha_deg*pi/180) - g*x*x/(2*v0*v0*cos(alpha_deg*pi/180)*cos(alpha_deg*pi/180))", "domain": [0.0, 21.0], "tone": "info", "stroke_w": 2.2},
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "ink"},
            {"id": "H_pt", "op": "point_expr", "x": "v0*v0*sin(2*alpha_deg*pi/180)/(2*g)", "y": "v0*v0*sin(alpha_deg*pi/180)*sin(alpha_deg*pi/180)/(2*g)", "label": "H", "tone": "accent"},
            {"id": "R_pt", "op": "point_expr", "x": "v0*v0*sin(2*alpha_deg*pi/180)/g", "y": "0", "label": "R", "tone": "ok"},
        ],
        [_ro("range_x", "水平射程 R", "Range R", "pt_R_pt_x", unit="m", mask=hu), _ro("max_h", "最大高度 H", "Max height H", "pt_H_pt_y", unit="m", mask=hu)],
        [_inv("symmetry_half", "pt_R_pt_x - 2*pt_H_pt_x")],
        hide_unknowns=hu,
    )


def _b_magnetic_circular_arc(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_magnetic_circular_arc", "euclid2d", "instrument",
        "带电粒子在匀强磁场中的圆周偏转", "Charged Particle Cyclotron Arc",
        "洛伦兹力提供向心力，轨道半径 R = mv/(qB)", "Lorentz force drives circular arc of radius R = mv/(qB)",
        _vp2([-1.5, 8.5, -3.8, 3.8], grid=True, axes=True),
        [_pf("v", "入射速度 v", "Speed v", 1.5, 4.0, 0.25, 3.0), _pf("qB", "乘积 qB", "Factor qB", 1.2, 2.5, 0.1, 1.5), _pf("m", "粒子质量 m", "Mass m", 0.8, 1.5, 0.1, 1.0)],
        [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "ink"},
            {"id": "C", "op": "point_expr", "x": "m*v/qB", "y": "0", "label": "C", "tone": "muted"},
            {"id": "P_exit", "op": "point_expr", "x": "2*m*v/qB", "y": "0", "label": "E", "tone": "ok"},
            {"id": "circ", "op": "circle", "center": "C", "radius_expr": "m*v/qB", "dashed": True, "tone": "muted"},
            {"id": "arc_traj", "op": "arc", "center": "C", "a": "O", "b": "P_exit", "ccw": False, "tone": "accent", "stroke_w": 2.4},
            {"id": "rad_seg", "op": "segment", "a": "C", "b": "O", "tone": "info"},
            {"id": "d_OC", "op": "measure_dist", "a": "O", "b": "C"},
        ],
        [_ro("rad", "轨道半径 R", "Radius R", "d_OC", mask=hu), _ro("period", "回旋周期 T", "Period T", "2*pi*m/qB", mask=hu)],
        [_inv("cyclotron_r", "d_OC - m*v/qB")],
        hide_unknowns=hu,
    )


def _b_lens_ray_tracing(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_lens_ray_tracing", "euclid2d", "instrument",
        "凸透镜成像与光路作图", "Convex Lens Ray Tracing",
        "高斯薄透镜公式 1/u + 1/v = 1/f 与倒立实像放大率", "Thin-lens law 1/u + 1/v = 1/f & principal rays",
        _vp2([-6.5, 9.0, -4.5, 3.5], grid=True, axes=True),
        [_pf("f", "焦距 f", "Focal f", 1.2, 2.4, 0.1, 1.8), _pf("u", "物距 u", "Object u", 2.8, 5.2, 0.2, 3.6), _pf("h_obj", "物高 h", "Height h", 0.8, 2.0, 0.1, 1.4)],
        [
            {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "ink"},
            {"id": "L1", "op": "point_free", "x": 0.0, "y": 2.6, "hidden": True},
            {"id": "L2", "op": "point_free", "x": 0.0, "y": -2.6, "hidden": True},
            {"id": "lens", "op": "segment", "a": "L1", "b": "L2", "tone": "info", "stroke_w": 2.4},
            {"id": "F1", "op": "point_expr", "x": "-f", "y": "0", "label": "F₁", "tone": "muted"},
            {"id": "F2", "op": "point_expr", "x": "f", "y": "0", "label": "F₂", "tone": "muted"},
            {"id": "Ob", "op": "point_expr", "x": "-u", "y": "0", "label": "A", "tone": "ink"},
            {"id": "Ot", "op": "point_expr", "x": "-u", "y": "h_obj", "label": "B", "tone": "ink"},
            {"id": "Ph", "op": "point_expr", "x": "0", "y": "h_obj", "tone": "accent"},
            {"id": "Ib", "op": "point_expr", "x": "u*f/(u-f)", "y": "0", "label": "A'", "tone": "ok"},
            {"id": "It", "op": "point_expr", "x": "u*f/(u-f)", "y": "-h_obj*f/(u-f)", "label": "B'", "tone": "ok"},
            {"id": "obj_seg", "op": "segment", "a": "Ob", "b": "Ot", "tone": "ink", "stroke_w": 2.2},
            {"id": "img_seg", "op": "segment", "a": "Ib", "b": "It", "tone": "ok", "stroke_w": 2.2},
            {"id": "ray1a", "op": "segment", "a": "Ot", "b": "Ph", "tone": "accent"},
            {"id": "ray1b", "op": "segment", "a": "Ph", "b": "It", "tone": "accent"},
            {"id": "ray2", "op": "segment", "a": "Ot", "b": "It", "dashed": True, "tone": "accent"},
        ],
        [_ro("v_img", "像距 v", "Image v", "pt_Ib_x", mask=hu), _ro("mag", "放大率 |M|", "Magnification |M|", "f/(u-f)", mask=hu)],
        [_inv("thin_lens_law", "1/u + 1/pt_Ib_x - 1/f")],
        hide_unknowns=hu,
    )


def _b_normal_distribution_sigma(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_normal_distribution_sigma", "analytic2d", "instrument",
        "正态分布密度与 ±σ 区间概率", "Normal Distribution & 1σ Band",
        "N(μ, σ²) 密度曲线峰值 1/(√(2π)σ) 与 1σ 覆盖面积", "Gaussian PDF N(μ, σ²) & ±1σ shaded probability",
        _vp2([-5.5, 5.5, -0.06, 0.78]),
        [_pf("mu", "均值 μ", "Mean μ", -1.5, 1.5, 0.2, 0.0), _pf("sigma", "标准差 σ", "Std dev σ", 0.6, 1.6, 0.1, 1.0)],
        [
            {"id": "pdf", "op": "fn_explicit", "expr": "(1/(sigma*sqrt(2*pi)))*exp(-0.5*((x-mu)/sigma)*((x-mu)/sigma))", "tone": "info", "stroke_w": 2.2},
            {"id": "band1", "op": "area_between", "f_id": "pdf", "a_expr": "mu-sigma", "b_expr": "mu+sigma", "tone": "info", "fill_alpha": 0.24},
            {"id": "peak", "op": "point_expr", "x": "mu", "y": "1/(sigma*sqrt(2*pi))", "label": "Peak", "tone": "accent"},
        ],
        [_ro("peak_h", "峰值密度", "Peak PDF", "pt_peak_y", prec=3, mask=False), _ro("area_1s", "P(|X-μ|≤σ)", "P(|X-μ|≤σ)", "band1", prec=4, mask=hu)],
        [_inv("gaussian_peak", "pt_peak_y - 1/(sigma*sqrt(2*pi))")],
        hide_unknowns=hu,
    )


def _b_discrete_pmf_balance(hu: bool) -> dict[str, Any]:
    return _scene(
        "mb_discrete_pmf_balance", "analytic2d", "instrument",
        "离散分布柱图与期望支点 E(X)", "Discrete PMF & Expectation Fulcrum",
        "二项分布 B(4, p) 质量分布及力学重心支点 E(X) = 4p", "Binomial B(4, p) PMF bars & expectation balance fulcrum",
        _vp2([-0.8, 4.8, -0.1, 0.72]),
        [_pf("p", "成功概率 p", "Prob p", 0.15, 0.85, 0.05, 0.4)],
        [
            {
                "id": "pmf", "op": "dist_bar_balance",
                "xs": [0.0, 1.0, 2.0, 3.0, 4.0],
                "ps_exprs": ["pow(1-p,4)", "4*p*pow(1-p,3)", "6*p*p*(1-p)*(1-p)", "4*p*p*p*(1-p)", "pow(p,4)"],
                "show_fulcrum": True, "discrete_bars": True, "tone": "info",
            }
        ],
        [_ro("ex_val", "期望 E(X)", "Expectation E(X)", "pmf", mask=hu), _ro("var_val", "方差 Var(X)", "Variance Var(X)", "4*p*(1-p)", mask=hu)],
        [_inv("binom_ex", "pmf - 4*p")],
        hide_unknowns=hu,
    )


EXTRA_MOTHERBOARD_SPECS: dict[str, dict[str, Any]] = {
    "mb_parabola_focal_chord": {"category": "analytic", "engine": "analytic2d", "title_zh": "抛物线焦点弦长模型", "title_en": "Parabola Focal Chord", "description_zh": "过焦点弦长与倾角关系 2p/sin²θ。", "description_en": "Focal chord length 2p/sin²θ and directrix.", "builder": _b_parabola_focal_chord},
    "mb_ellipse_affine_circle": {"category": "analytic", "engine": "analytic2d", "title_zh": "椭圆仿射压缩与辅助圆", "title_en": "Ellipse & Auxiliary Circle", "description_zh": "椭圆由辅助圆纵向压缩 b/a 得到。", "description_en": "Ellipse via b/a affine compression of auxiliary circle.", "builder": _b_ellipse_affine_circle},
    "mb_hyperbola_asymptote": {"category": "analytic", "engine": "analytic2d", "title_zh": "双曲线与渐近线", "title_en": "Hyperbola & Asymptotes", "description_zh": "双曲线两支、渐近线与焦点距离差。", "description_en": "Hyperbola branches, asymptotes, and focal distance difference.", "builder": _b_hyperbola_asymptote},
    "mb_conic_pole_polar": {"category": "analytic", "engine": "analytic2d", "title_zh": "圆锥曲线极点与极线", "title_en": "Conic Pole & Polar Line", "description_zh": "极点对应的椭圆极线调和性质。", "description_en": "Polar line correspondence for a pole wrt ellipse.", "builder": _b_conic_pole_polar},
    "mb_monge_circle": {"category": "analytic", "engine": "analytic2d", "title_zh": "椭圆蒙日圆（正交切线轨迹）", "title_en": "Monge Orthoptic Circle", "description_zh": "互相垂直切线交点位于半径 √(a²+b²) 的圆上。", "description_en": "Perpendicular tangents meet on radius √(a²+b²) circle.", "builder": _b_monge_circle},
    "mb_quadratic_roots_vertex": {"category": "analytic", "engine": "analytic2d", "title_zh": "二次函数顶点与判别式", "title_en": "Quadratic Vertex & Roots", "description_zh": "抛物线顶点式与实根分布可视化。", "description_en": "Vertex form parabola, symmetry axis, and roots.", "builder": _b_quadratic_roots_vertex},
    "mb_abs_folding_graph": {"category": "analytic", "engine": "analytic2d", "title_zh": "绝对值翻折函数 y = |x² - a²|", "title_en": "Absolute Folding Graph", "description_zh": "轴下图像翻折与水平线交点个数分析。", "description_en": "Vertical folding of |x² - a²| and horizontal intersections.", "builder": _b_abs_folding_graph},
    "mb_secant_tangent_derivative": {"category": "analytic", "engine": "analytic2d", "title_zh": "割线逼近切线与导数定义", "title_en": "Secant to Tangent Derivative", "description_zh": "差商斜率随 h→0 收敛至导数切线。", "description_en": "Difference quotient secant converging to tangent slope.", "builder": _b_secant_tangent_derivative},
    "mb_riemann_definite_integral": {"category": "analytic", "engine": "analytic2d", "title_zh": "黎曼和矩形逼近定积分", "title_en": "Riemann Sum & Definite Integral", "description_zh": "矩形分割数增加逼近曲线下方定积分。", "description_en": "Midpoint Riemann rectangles approximating definite integral.", "builder": _b_riemann_definite_integral},
    "mb_arithmetic_sequence_stairs": {"category": "analytic", "engine": "analytic2d", "title_zh": "等差数列阶梯柱与前 n 项和", "title_en": "Arithmetic Sequence Stairs", "description_zh": "等差数列柱状图、线性包络与求和。", "description_en": "Arithmetic sequence bars, linear envelope, and sum.", "builder": _b_arithmetic_sequence_stairs},
    "mb_geometric_sequence_decay": {"category": "analytic", "engine": "analytic2d", "title_zh": "等比数列衰减与无穷级数极限", "title_en": "Geometric Sequence & Infinite Sum", "description_zh": "等比数列指数衰减及部分和收敛。", "description_en": "Geometric decay bars and convergent partial sum.", "builder": _b_geometric_sequence_decay},
    "mb_trig_unit_circle_wave": {"category": "analytic", "engine": "analytic2d", "title_zh": "圆周旋转与正弦波联动", "title_en": "Unit Circle & Sine Wave", "description_zh": "圆周点纵坐标与正弦函数波形实时联动。", "description_en": "Rotating radius projection linked to sine wave.", "builder": _b_trig_unit_circle_wave},
    "mb_cube_three_point_section": {"category": "spatial3d", "engine": "spatial3d", "title_zh": "正方体三点截面", "title_en": "Cube Three-Point Section", "description_zh": "正方体棱上三点确定截面多边形。", "description_en": "3D cross-section of a cube cut by a 3-point plane.", "builder": _b_cube_three_point_section},
    "mb_pyramid_dihedral_angle": {"category": "spatial3d", "engine": "spatial3d", "title_zh": "正四棱锥二面角", "title_en": "Regular Pyramid Dihedral Angle", "description_zh": "正四棱锥侧面与底面的二面角平面角。", "description_en": "Dihedral angle between lateral face and square base.", "builder": _b_pyramid_dihedral_angle},
    "mb_cylinder_cone_net": {"category": "spatial3d", "engine": "spatial3d", "title_zh": "立体展开图与表面最短路径", "title_en": "Unfolded Net & Shortest Geodesic", "description_zh": "立体展开成平面网并显示表面最短测地线。", "description_en": "Rodrigues net unfolding and shortest surface path.", "builder": _b_cylinder_cone_net},
    "mb_sphere_inscribed_polyhedron": {"category": "spatial3d", "engine": "spatial3d", "title_zh": "正方体外接球与体对角线", "title_en": "Circumscribed Sphere of Cube", "description_zh": "外接球直径等于正方体体对角线。", "description_en": "Circumscribed sphere diameter equals cube space diagonal.", "builder": _b_sphere_inscribed_polyhedron},
    "mb_space_vectors_projection": {"category": "spatial3d", "engine": "spatial3d", "title_zh": "空间向量投影与夹角", "title_en": "3D Vector Projection & Angle", "description_zh": "空间向量夹角与坐标平面正交投影。", "description_en": "3D space vectors, angle, and orthogonal projection.", "builder": _b_space_vectors_projection},
    "mb_skew_lines_distance": {"category": "spatial3d", "engine": "spatial3d", "title_zh": "异面直线距离与公垂线", "title_en": "Skew Lines & Common Perpendicular", "description_zh": "立方体中异面直线与最短公垂线段。", "description_en": "Skew edges and minimum distance common perpendicular.", "builder": _b_skew_lines_distance},
    "mb_quadric_saddle_ellipsoid": {"category": "spatial3d", "engine": "spatial3d", "title_zh": "二次曲面形态过渡（马鞍面 / 抛物面）", "title_en": "Quadric Surface: Saddle & Paraboloid", "description_zh": "二次型主曲率比控制抛物面与双曲马鞍面过渡。", "description_en": "Quadric surface transition from saddle to paraboloid.", "builder": _b_quadric_saddle_ellipsoid},
    "mb_incline_fbd_vectors": {"category": "physics_prob", "engine": "euclid2d", "title_zh": "斜面受力分解与摩擦平衡", "title_en": "Inclined Plane Free-Body Diagram", "description_zh": "斜面上物体的重力、支持力与静摩擦力分解。", "description_en": "Gravity, normal force, and friction on an inclined plane.", "builder": _b_incline_fbd_vectors},
    "mb_projectile_parabola_vec": {"category": "physics_prob", "engine": "analytic2d", "title_zh": "斜抛运动轨迹与射程", "title_en": "Projectile Motion Trajectory", "description_zh": "抛射角与初速对斜抛轨迹、射高与射程的影响。", "description_en": "Parabolic projectile trajectory, max height, and range.", "builder": _b_projectile_parabola_vec},
    "mb_magnetic_circular_arc": {"category": "physics_prob", "engine": "euclid2d", "title_zh": "带电粒子在匀强磁场中的圆周偏转", "title_en": "Charged Particle Cyclotron Arc", "description_zh": "匀强磁场中洛伦兹力圆周轨道半径 R = mv/(qB)。", "description_en": "Circular cyclotron arc in uniform magnetic field.", "builder": _b_magnetic_circular_arc},
    "mb_lens_ray_tracing": {"category": "physics_prob", "engine": "euclid2d", "title_zh": "凸透镜成像与光路作图", "title_en": "Convex Lens Ray Tracing", "description_zh": "凸透镜三条主光线作图与实像公式。", "description_en": "Convex lens principal ray tracing and real image law.", "builder": _b_lens_ray_tracing},
    "mb_normal_distribution_sigma": {"category": "physics_prob", "engine": "analytic2d", "title_zh": "正态分布密度与 ±σ 区间概率", "title_en": "Normal Distribution & 1σ Band", "description_zh": "均值 μ 与标准差 σ 对高斯分布峰高与面积的影响。", "description_en": "Gaussian PDF shape and ±1σ shaded probability area.", "builder": _b_normal_distribution_sigma},
    "mb_discrete_pmf_balance": {"category": "physics_prob", "engine": "analytic2d", "title_zh": "离散分布柱图与期望支点 E(X)", "title_en": "Discrete PMF & Expectation Fulcrum", "description_zh": "二项分布质量柱状图与期望支点平衡。", "description_en": "Binomial PMF bars balanced on expectation fulcrum.", "builder": _b_discrete_pmf_balance},
}

PHYSICS_MOTHERBOARD_ALIAS_MAP: dict[str, str] = {
    "phys_incline_fbd": "inclined_plane",
    "phys_pulley_rope": "pulley_rope",
    "phys_spring_oscillator": "spring_oscillator",
    "phys_basic_circuit": "basic_circuit",
    "phys_em_field_particle": "em_field",
    "phys_optics_lens_refraction": "optics_lens",
}

__all__ = ["EXTRA_MOTHERBOARD_SPECS", "PHYSICS_MOTHERBOARD_ALIAS_MAP"]
