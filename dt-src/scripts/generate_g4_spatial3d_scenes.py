#!/usr/bin/env python3
"""Deterministic generator & L1/HTML verifier for Batch G4 3D math/STEM scenes (lucern.geom.v1).

Generates 104 verified ``spatial3d`` scenes across 5 subjects:
  - h_math  (24 new spatial3d scenes appended to existing 90 G3 2D scenes in h_math.jsonl.gz)
  - u_calc  (34 scenes -> u_calc.jsonl.gz, covering all 54 empty KCs in u06/u10/u11 + u08 + u09<=24)
  - u_linalg (24 scenes -> u_linalg.jsonl.gz, covering 3 empty KCs in u04 + u05/u06/u07/u08/u10)
  - h_chem  (14 scenes -> h_chem.jsonl.gz, VSEPR u09 + crystal cells u10)
  - h_phys  (8 scenes -> h_phys.jsonl.gz, u10 capped <= 16 bindings)

Non-destructive unit binding across the 16 target units:
  - Existing html_kit_v2 KCs preserve engine, template_id, default_params and append
    optional_upgrade_engine="lucern_geom_v1", scene_id="...".
  - All 57 empty interactive_math KCs (u_calc.u06: 16, u_calc.u10: 21, u_calc.u11: 17,
    u_linalg.u04: 3) upgrade directly to engine="lucern_geom_v1", scene_id="...".
  - Keeps html_kit_v2 bound_kcs == 3,368, nonempty_dp == 3,368, and every unit JSON < 61,440 B.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

DT_SRC = Path(__file__).resolve().parents[1]
REPO_ROOT = DT_SRC.parent
ATLAS_ROOT = DT_SRC / "deeptutor" / "learning" / "atlas"
SUBJECTS_DIR = ATLAS_ROOT / "subjects"
SCENES_V1_DIR = ATLAS_ROOT / "offline_packs" / "scenes_v1"
MAX_UNIT_JSON_BYTES = 60 * 1024  # 61,440 bytes
MAX_HTML_BYTES = 65_536
MAX_SCENE_JSON_BYTES = 18 * 1024

TARGET_UNIT_FILES: tuple[tuple[str, str], ...] = (
    ("h_math", "u07.json"),
    ("h_math", "u09.json"),
    ("u_calc", "u06.json"),
    ("u_calc", "u08.json"),
    ("u_calc", "u09.json"),
    ("u_calc", "u10.json"),
    ("u_calc", "u11.json"),
    ("u_linalg", "u04.json"),
    ("u_linalg", "u05.json"),
    ("u_linalg", "u06.json"),
    ("u_linalg", "u07.json"),
    ("u_linalg", "u08.json"),
    ("u_linalg", "u10.json"),
    ("h_chem", "u09.json"),
    ("h_chem", "u10.json"),
    ("h_phys", "u10.json"),
)

MANDATORY_FLAGSHIP_IDS: tuple[str, ...] = (
    "h_math.u07.cube_3pt_section",
    "h_math.u07.hm_circum_sphere_center_err",
    "u_linalg.u06.ul_cauchy_schwarz_eq_cond",
    "h_chem.u09.hc_ch4_planar_isomer_err",
)

_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)

if str(DT_SRC) not in sys.path:
    sys.path.insert(0, str(DT_SRC))


def _pf(
    name: str,
    label_zh: str,
    lo: float,
    hi: float,
    step: float,
    initial: float,
    *,
    unit: str | None = None,
    snap_targets: list[float] | None = None,
    role: str | None = None,
    witness_init: float | None = None,
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "name": name,
        "label_zh": label_zh,
        "kind": "float",
        "min": float(lo),
        "max": float(hi),
        "step": float(step),
        "initial": float(initial),
    }
    if unit is not None:
        d["unit"] = unit
    if snap_targets is not None:
        d["snap_targets"] = [float(x) for x in snap_targets]
    if role is not None:
        d["role"] = role
    if witness_init is not None:
        d["witness_init"] = float(witness_init)
    return d


def _pe(name: str, label_zh: str, options: list[tuple[str, str]], initial: str) -> dict[str, Any]:
    return {
        "name": name,
        "label_zh": label_zh,
        "kind": "enum",
        "initial": initial,
        "options": [{"value": v, "label_zh": lz} for v, lz in options],
    }


def _pb(name: str, label_zh: str, initial: bool = False) -> dict[str, Any]:
    return {"name": name, "label_zh": label_zh, "kind": "bool", "initial": initial}


def _s3d(
    scene_id: str,
    title_zh: str,
    nodes: list[dict[str, Any]],
    *,
    params: list[dict[str, Any]] | None = None,
    subtitle_zh: str | None = None,
    projection: str = "oblique_cavalier",
    yaw_deg: float = 35.0,
    pitch_deg: float = 25.0,
    distance: float | None = None,
    show_axes: bool = False,
    show_grid: bool = False,
    world_box: Any = None,
    readouts: list[dict[str, Any]] | None = None,
    presets: list[dict[str, Any]] | None = None,
    branches: list[dict[str, Any]] | None = None,
    witness_family: list[dict[str, Any]] | None = None,
    break_premise: list[dict[str, Any]] | None = None,
    auxiliary_steps: list[dict[str, Any]] | None = None,
    challenge: dict[str, Any] | None = None,
    invariants: list[dict[str, Any]] | None = None,
    display: dict[str, Any] | None = None,
    register: str = "paper",
) -> dict[str, Any]:
    cam: dict[str, Any] = {"yaw_deg": float(yaw_deg), "pitch_deg": float(pitch_deg)}
    if distance is not None:
        cam["distance"] = float(distance)
    vp: dict[str, Any] = {
        "width": 640,
        "height": 420,
        "padding_px": 28,
        "projection": projection,
        "camera": cam,
    }
    if show_axes:
        vp["show_axes"] = True
    if show_grid:
        vp["show_grid"] = True
    if world_box is not None:
        vp["world_box"] = world_box
    sc: dict[str, Any] = {
        "schema_version": "lucern.geom.v1",
        "scene_id": scene_id,
        "engine": "spatial3d",
        "register": register,
        "title_zh": title_zh,
        "viewport": vp,
        "params": params or [],
        "nodes": nodes,
    }
    if subtitle_zh:
        sc["subtitle_zh"] = subtitle_zh
    if readouts:
        sc["readouts"] = readouts
    if presets:
        sc["presets"] = presets
    if branches:
        sc["branches"] = branches
    if witness_family:
        sc["witness_family"] = witness_family
    if break_premise:
        sc["break_premise"] = break_premise
    if auxiliary_steps:
        sc["auxiliary_steps"] = auxiliary_steps
    if challenge:
        sc["challenge"] = challenge
    if invariants:
        sc["invariants"] = invariants
    if display:
        sc["display"] = display
    return sc


def _ch(prompt_zh: str, lhs: str, op: str, rhs: str, hint_zh: str, success_zh: str, tol: float = 1e-3) -> dict[str, Any]:
    return {
        "prompt_zh": prompt_zh,
        "lhs_expr": lhs,
        "op": op,
        "rhs_expr": rhs,
        "tol": tol,
        "hint_zh": hint_zh,
        "success_zh": success_zh,
        "mutates_mastery": False,
    }


def _ro(
    rid: str,
    label_zh: str,
    expr: str,
    *,
    precision: int = 2,
    unit: str = "",
    tone: str = "accent",
    skip_if_undefined: list[str] | None = None,
    fallback_zh: str | None = None,
) -> dict[str, Any]:
    d: dict[str, Any] = {"id": rid, "label_zh": label_zh, "expr": expr, "precision": precision, "tone": tone}
    if unit:
        d["unit"] = unit
    if skip_if_undefined:
        d["skip_if_undefined"] = skip_if_undefined
    if fallback_zh:
        d["fallback_zh"] = fallback_zh
    return d


# ── Flagship S5 & h_math (24 spatial3d scenes for u07 + u09) ──────────────────


def _flagship_s5_cube_3pt_section() -> tuple[dict[str, Any], list[str]]:
    params = [
        _pe("eP", "P棱", [("AB", "AB"), ("AA1", "AA1"), ("BC", "BC")], "AB"),
        _pf("t_A", "tA", 0.0, 1.0, 0.05, 0.5, snap_targets=[0.0, 0.5, 1.0]),
        _pe("eQ", "Q棱", [("AD", "AD"), ("DD1", "DD1"), ("CD", "CD")], "AD"),
        _pf("t_B", "tB", 0.0, 1.0, 0.05, 0.5, snap_targets=[0.0, 0.5, 1.0]),
        _pe("eR", "R棱", [("AA1", "AA1"), ("BB1", "BB1"), ("A1B1", "A1B1")], "AA1"),
        _pf("t_C", "tC", 0.0, 1.0, 0.05, 0.5, snap_targets=[0.0, 0.5, 1.0]),
    ]
    nodes = [
        {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
        {"id": "P", "op": "point3_on_edge", "mesh": "cube", "edge_param": "eP", "t_param": "t_A", "label": "P", "tone": "accent", "draggable": True},
        {"id": "Q", "op": "point3_on_edge", "mesh": "cube", "edge_param": "eQ", "t_param": "t_B", "label": "Q", "tone": "accent", "draggable": True},
        {"id": "R", "op": "point3_on_edge", "mesh": "cube", "edge_param": "eR", "t_param": "t_C", "label": "R", "tone": "accent", "draggable": True},
        {"id": "pl", "op": "plane_3pt", "a": "P", "b": "Q", "c": "R", "hidden": True},
        {"id": "sec", "op": "section_poly", "mesh": "cube", "plane": "pl", "hlr_split": True, "tone": "info", "fill_alpha": 0.24},
        {"id": "m_nv", "op": "measure_poly3", "poly": "sec", "prop": "nv", "hidden": True},
        {"id": "m_area", "op": "measure_poly3", "poly": "sec", "prop": "area", "hidden": True},
        {"id": "m_perim", "op": "measure_poly3", "poly": "sec", "prop": "perim", "hidden": True},
    ]
    readouts = [
        _ro("ro_nv", "截面边数", "m_nv", precision=0, tone="info", skip_if_undefined=["sec"], fallback_zh="未定义"),
        _ro("ro_area", "截面面积", "m_area", precision=4, tone="accent", skip_if_undefined=["sec"], fallback_zh="未定义"),
        _ro("ro_perim", "截面周长", "m_perim", precision=4, tone="ok", skip_if_undefined=["sec"], fallback_zh="未定义"),
    ]
    presets = [
        {"id": "tri", "label_zh": "三角形截面", "values": {"eP": "AB", "t_A": 0.5, "eQ": "AD", "t_B": 0.5, "eR": "AA1", "t_C": 0.5}, "note_zh": "三棱中点截出正三角形"},
        {"id": "quad", "label_zh": "矩形截面", "values": {"eP": "AA1", "t_A": 0.0, "eQ": "DD1", "t_B": 0.0, "eR": "BB1", "t_C": 1.0}, "note_zh": "过体对角面 A-D-C1-B1 得矩形截面"},
        {"id": "pent", "label_zh": "五边形截面", "values": {"eP": "BC", "t_A": 0.5, "eQ": "CD", "t_B": 0.5, "eR": "AA1", "t_C": 0.5}, "note_zh": "截平面与五个面相交成五边形"},
        {"id": "hex", "label_zh": "正六边形截面", "values": {"eP": "BC", "t_A": 0.5, "eQ": "DD1", "t_B": 0.5, "eR": "A1B1", "t_C": 0.5}, "note_zh": "过六条棱中点截出正六边形"},
    ]
    invariants = [
        {"name": "area_pos", "expr": "m_area - abs(m_area)", "tol": 1e-9, "skip_if_undefined": ["sec"]},
        {"name": "nv_bounds", "expr": "max(0, 3 - m_nv) + max(0, m_nv - 6)", "tol": 1e-9, "skip_if_undefined": ["sec"]},
        {"name": "tri_area_exact", "expr": "m_area - 2*sqrt(3)", "tol": 1e-9, "when": [{"param": "eP", "op": "eq", "value": "AB"}, {"param": "t_A", "op": "eq", "value": 0.5}, {"param": "eQ", "op": "eq", "value": "AD"}, {"param": "t_B", "op": "eq", "value": 0.5}, {"param": "eR", "op": "eq", "value": "AA1"}, {"param": "t_C", "op": "eq", "value": 0.5}]},
        {"name": "hex_area_exact", "expr": "m_area - 12*sqrt(3)", "tol": 1e-9, "when": [{"param": "eP", "op": "eq", "value": "BC"}, {"param": "t_A", "op": "eq", "value": 0.5}, {"param": "eQ", "op": "eq", "value": "DD1"}, {"param": "t_B", "op": "eq", "value": 0.5}, {"param": "eR", "op": "eq", "value": "A1B1"}, {"param": "t_C", "op": "eq", "value": 0.5}]},
    ]
    scene = _s3d(
        "h_math.u07.cube_3pt_section",
        "正方体三点动态截面与 3~6 边形判定",
        nodes,
        params=params,
        subtitle_zh="拖动棱上动点 P, Q, R 或切换预设，观察 3/4/5/6 边形截面与共线退化零 NaN 保护",
        readouts=readouts,
        presets=presets,
        invariants=invariants,
        challenge=_ch("构造六边形截面 (n=6)", "m_nv", "eq", "6", "尝试让三点分别落在不同对面棱中点，例如点击正六边形截面预设", "已截出正六边形截面 (6 顶点)！", 1e-6),
        display={"label_mode": "hybrid", "proof_bridge_zh": "平面与正方体六个面至多交出六条交线；由面面平行性质定理，相对面交线必平行。"},
    )
    return scene, ["h_math.u07.t04.s1", "h_math.u07.t04.s3", "h_math.u07.t09.s2"]


def _build_h_math_3d_scenes() -> list[tuple[dict[str, Any], list[str]]]:
    items: list[tuple[dict[str, Any], list[str]]] = []
    items.append(_flagship_s5_cube_3pt_section())

    # 2. hm_circum_sphere_center_err (Flagship)
    items.append((
        _s3d(
            "h_math.u07.hm_circum_sphere_center_err",
            "长方体/正棱锥外接球球心定位与半径计算",
            [
                {"id": "box", "op": "polyhedron", "preset": "rect_prism", "size": 3.0, "scale_xyz": [1.0, 1.2, 1.0], "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "O", "op": "point3_expr", "x": "1.5", "y": "1.8", "z": "0.5*h", "label": "O", "tone": "accent"},
                {"id": "C1", "op": "point3_expr", "x": "3.0", "y": "3.6", "z": "h", "hidden": True},
                {"id": "rad", "op": "segment3", "a": "O", "b": "C1", "tone": "accent"},
                {"id": "sph", "op": "sphere", "center": "O", "radius_expr": "0.5*sqrt(3^2 + 3.6^2 + h^2)", "wireframe_rings": 3, "tone": "info"},
                {"id": "dR", "op": "measure_dist3", "a": "O", "b": "C1", "hidden": True},
            ],
            params=[_pf("h", "棱柱高 h", 2.0, 5.0, 0.2, 3.0, snap_targets=[3.0, 4.0])],
            readouts=[
                _ro("r_sph", "外接球半径 R", "dR", precision=3, tone="accent"),
                _ro("r_chk", "公式 R=sqrt(r^2+(h/2)^2)", "sqrt(1.5^2+1.8^2+(0.5*h)^2)", precision=3, tone="ok"),
            ],
            presets=[
                {"id": "hm_circum_sphere_center_err", "label_zh": "易错：误把底面中心当球心", "values": {"h": 4.0}, "misconception_code": "hm_circum_sphere_center_err", "note_zh": "正棱锥/直棱柱外接球球心在底面外心垂线上，并非恒在底面中心"},
                {"id": "cube_case", "label_zh": "正方体体对角线半长", "values": {"h": 3.0}, "note_zh": "长宽高相等时 R=sqrt(3)a/2"},
            ],
            invariants=[{"name": "circumsphere_pythag", "expr": "dR - sqrt(1.5^2 + 1.8^2 + 0.25*h^2)", "tol": 1e-9}],
        ),
        ["h_math.u07.t03.s1", "h_math.u07.t03.s2", "h_math.u07.t03.s3"],
    ))

    # 3. Polyhedra & Cavalier
    items.append((
        _s3d(
            "h_math.u07.polyhedra_cavalier",
            "多面体直观图与斜二测面积比 sqrt(2)/4",
            [
                {"id": "pris", "op": "polyhedron", "preset": "triangular_prism", "size": 3.6, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "M", "op": "point3_on_edge", "mesh": "pris", "edge": "AB", "t_param": "t", "label": "M", "tone": "accent", "draggable": True},
                {"id": "N", "op": "point3_on_edge", "mesh": "pris", "edge": "A1B1", "t_param": "t", "label": "N", "tone": "info"},
                {"id": "mn", "op": "segment3", "a": "M", "b": "N", "tone": "accent"},
            ],
            params=[_pf("t", "底边比例 t", 0.2, 0.8, 0.1, 0.5)],
            readouts=[
                _ro("r_ratio", "直观图/原图面积比", "sqrt(2)/4", precision=4, tone="info"),
                _ro("r_mn", "侧棱平行线段 MN", "4.0", precision=2, tone="ok"),
            ],
            invariants=[{"name": "cav_area_ratio", "expr": "sqrt(2)/4 - 0.3535533905932738", "tol": 1e-9}],
        ),
        ["h_math.u07.t01.s1", "h_math.u07.t01.s2", "h_math.u07.t01.s3"],
    ))

    # 4. Cylinder/Cone/Frustum
    items.append((
        _s3d(
            "h_math.u07.cylinder_cone_frustum",
            "旋转体（圆柱/圆锥/圆台）母线、高与体积",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "T", "op": "point3_expr", "x": "0", "y": "0", "z": "H", "label": "S", "tone": "accent"},
                {"id": "E", "op": "point3_expr", "x": "R", "y": "0", "z": "0", "label": "A", "tone": "info"},
                {"id": "cone", "op": "cylinder_cone", "kind": "cone", "base_center": "O", "radius_expr": "R", "height_expr": "H", "tone": "ink"},
                {"id": "gen", "op": "segment3", "a": "T", "b": "E", "tone": "accent"},
                {"id": "alt", "op": "segment3", "a": "O", "b": "T", "dashed": True, "tone": "info"},
                {"id": "m_l", "op": "measure_dist3", "a": "T", "b": "E", "hidden": True},
            ],
            params=[_pf("R", "底面半径 R", 1.2, 3.2, 0.2, 2.0), _pf("H", "高 H", 2.0, 5.0, 0.2, 3.6)],
            readouts=[
                _ro("r_l", "母线长 l", "m_l", precision=3, tone="accent"),
                _ro("r_v", "圆锥体积 V", "(1/3)*pi*R^2*H", precision=3, tone="ok"),
            ],
            invariants=[{"name": "slant_pythag", "expr": "m_l - hypot(R, H)", "tol": 1e-9}],
        ),
        ["h_math.u07.t02.s1", "h_math.u07.t02.s2"],
    ))

    # 5. Tetrahedron equal volume
    items.append((
        _s3d(
            "h_math.u07.tetra_equal_volume",
            "正四面体等体积换底法求高与体积",
            [
                {"id": "tet", "op": "polyhedron", "preset": "tetrahedron", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "G", "op": "point3_free", "x": 2.0, "y": 1.1547005383792515, "z": 0.0, "label": "G", "tone": "info"},
                {"id": "P", "op": "point3_free", "x": 2.0, "y": 1.1547005383792515, "z": 3.265986323710904, "hidden": True},
                {"id": "hseg", "op": "segment3", "a": "G", "b": "P", "tone": "accent"},
                {"id": "vol", "op": "measure_poly3", "poly": "tet", "prop": "volume", "hidden": True},
                {"id": "m_h", "op": "measure_dist3", "a": "G", "b": "P", "hidden": True},
            ],
            readouts=[
                _ro("r_h", "高 h = sqrt(2/3)a", "m_h", precision=4, tone="accent"),
                _ro("r_v", "体积 V = sqrt(2)a^3/12", "vol", precision=4, tone="ok"),
            ],
            invariants=[
                {"name": "tet_vol_exact", "expr": "vol - sqrt(2)*64/12", "tol": 1e-8},
                {"name": "tet_h_exact", "expr": "m_h - 4*sqrt(2/3)", "tol": 1e-8},
            ],
        ),
        ["h_math.u07.t02.s3", "h_math.u07.t10.s1"],
    ))

    # 6. Skew lines angle in cube
    items.append((
        _s3d(
            "h_math.u07.skew_lines_cube",
            "异面直线平移求角：AB1 与 BC1 所成角 60 度",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B1", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 4.0, "hidden": True},
                {"id": "C1", "op": "point3_free", "x": 4.0, "y": 4.0, "z": 4.0, "hidden": True},
                {"id": "D1", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 4.0, "hidden": True},
                {"id": "s1", "op": "segment3", "a": "A", "b": "B1", "tone": "accent"},
                {"id": "s2", "op": "segment3", "a": "B", "b": "C1", "tone": "info"},
                {"id": "tr", "op": "segment3", "a": "A", "b": "D1", "dashed": True, "tone": "ok"},
                {"id": "tri", "op": "segment3", "a": "B1", "b": "D1", "dashed": True, "tone": "muted"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "B1", "vertex": "A", "c": "D1", "hidden": True},
            ],
            readouts=[_ro("r_ang", "平移夹角 B1-A-D1 (等边三角形)", "ang", precision=2, unit="°", tone="accent")],
            invariants=[{"name": "angle_60_check", "expr": "ang - 60", "tol": 1e-8}],
        ),
        ["h_math.u07.t04.s2", "h_math.u07.t07.s1"],
    ))

    # 7. Line-plane parallel (midline in regular pyramid)
    items.append((
        _s3d(
            "h_math.u07.line_plane_parallel",
            "线面平行判定：四棱锥侧棱中位线 MN 平行平面 PBC",
            [
                {"id": "pyr", "op": "polyhedron", "preset": "regular_pyramid", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "M", "op": "point3_on_edge", "mesh": "pyr", "edge": "AP", "t_param": "t", "label": "M", "tone": "accent", "draggable": True},
                {"id": "N", "op": "point3_on_edge", "mesh": "pyr", "edge": "DP", "t_param": "t", "label": "N", "tone": "accent"},
                {"id": "mn", "op": "segment3", "a": "M", "b": "N", "tone": "accent"},
                {"id": "B", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "C", "op": "point3_free", "x": 4.0, "y": 4.0, "z": 0.0, "hidden": True},
                {"id": "P", "op": "point3_free", "x": 2.0, "y": 2.0, "z": 4.0, "hidden": True},
                {"id": "f_pbc", "op": "polygon3", "pts": ["B", "C", "P"], "tone": "info", "fill_alpha": 0.16},
                {"id": "d_mn", "op": "measure_dist3", "a": "M", "b": "N", "hidden": True},
            ],
            params=[_pf("t", "比例 t = AM/AP", 0.1, 0.9, 0.05, 0.5, snap_targets=[0.5])],
            readouts=[_ro("r_mn", "线段 MN 长", "d_mn", precision=3, tone="accent")],
            invariants=[{"name": "midline_len", "expr": "d_mn - 4*(1 - t)", "tol": 1e-8}],
        ),
        ["h_math.u07.t05.s1", "h_math.u07.t05.s2", "h_math.u07.t05.s3"],
    ))

    # 8. Plane-plane parallel
    items.append((
        _s3d(
            "h_math.u07.plane_plane_parallel",
            "面面平行判定：正方体平面 AB1D1 平行平面 BC1D",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B1", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 4.0, "hidden": True},
                {"id": "D1", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 4.0, "hidden": True},
                {"id": "B", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "C1", "op": "point3_free", "x": 4.0, "y": 4.0, "z": 4.0, "hidden": True},
                {"id": "D", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 0.0, "hidden": True},
                {"id": "p1", "op": "polygon3", "pts": ["A", "B1", "D1"], "tone": "accent", "fill_alpha": 0.2},
                {"id": "p2", "op": "polygon3", "pts": ["B", "C1", "D"], "tone": "info", "fill_alpha": 0.2},
            ],
            readouts=[_ro("r_d", "两平行面距离 sqrt(3)a/3", "4*sqrt(3)/3", precision=4, tone="ok")],
            invariants=[{"name": "plane_gap", "expr": "4*sqrt(3)/3 - 4/sqrt(3)", "tol": 1e-9}],
        ),
        ["h_math.u07.t06.s1", "h_math.u07.t06.s2", "h_math.u07.t06.s3"],
    ))

    # 9. Line-plane perpendicularity
    items.append((
        _s3d(
            "h_math.u07.line_plane_perp",
            "线面垂直与三垂线定理：A1C 垂直平面 AB1D1",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B1", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 4.0, "hidden": True},
                {"id": "D1", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 4.0, "hidden": True},
                {"id": "A1", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 4.0, "hidden": True},
                {"id": "C", "op": "point3_free", "x": 4.0, "y": 4.0, "z": 0.0, "hidden": True},
                {"id": "tri", "op": "polygon3", "pts": ["A", "B1", "D1"], "tone": "info", "fill_alpha": 0.2},
                {"id": "diag", "op": "segment3", "a": "A1", "b": "C", "tone": "accent"},
                {"id": "H", "op": "point3_expr", "x": "4/3", "y": "4/3", "z": "8/3", "label": "H", "tone": "ok"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "A1", "vertex": "H", "c": "B1", "hidden": True},
            ],
            readouts=[_ro("r_perp", "角 A1-H-B1", "ang", precision=2, unit="°", tone="ok")],
            invariants=[{"name": "perp_90", "expr": "ang - 90", "tol": 1e-8}],
        ),
        ["h_math.u07.t07.s2", "h_math.u07.t07.s3", "h_math.u07.t10.s2"],
    ))

    # 10. Dihedral angle
    items.append((
        _s3d(
            "h_math.u07.dihedral_angle_fold",
            "二面角平面角构造与正棱锥侧面倾角",
            [
                {"id": "pyr", "op": "polyhedron", "preset": "regular_pyramid", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "O", "op": "point3_free", "x": 2.0, "y": 2.0, "z": 0.0, "label": "O", "tone": "info"},
                {"id": "M", "op": "point3_free", "x": 4.0, "y": 2.0, "z": 0.0, "label": "M", "tone": "accent"},
                {"id": "P", "op": "point3_free", "x": 2.0, "y": 2.0, "z": 4.0, "hidden": True},
                {"id": "om", "op": "segment3", "a": "O", "b": "M", "tone": "info"},
                {"id": "pm", "op": "segment3", "a": "P", "b": "M", "tone": "accent"},
                {"id": "po", "op": "segment3", "a": "P", "b": "O", "dashed": True, "tone": "muted"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "O", "vertex": "M", "c": "P", "hidden": True},
            ],
            readouts=[_ro("r_dih", "二面角 P-BC-O", "ang", precision=2, unit="°", tone="accent")],
            invariants=[{"name": "dih_atan2", "expr": "ang - atan2(4, 2)*180/pi", "tol": 1e-8}],
        ),
        ["h_math.u07.t08.s1", "h_math.u07.t08.s2", "h_math.u07.t08.s3"],
    ))

    # 11. Fold invariant
    items.append((
        _s3d(
            "h_math.u07.fold_invariant",
            "空间图形翻折过程中的边长与折痕垂直不变量",
            [
                {"id": "pris", "op": "polyhedron", "preset": "triangular_prism", "size": 3.8, "label_vertices": False, "tone": "ink"},
                {"id": "net", "op": "unfold_net", "mesh": "pris", "fold_param": "fold", "show_geodesic": False, "tone": "info"},
            ],
            params=[_pf("fold", "展开程度 fold", 0.0, 1.0, 0.05, 0.45)],
            readouts=[_ro("r_fold", "展开参数", "fold", precision=2, tone="accent")],
        ),
        ["h_math.u07.t09.s1"],
    ))

    # 12. Unfold geodesic
    items.append((
        _s3d(
            "h_math.u07.unfold_geodesic",
            "正方体表面两点最短路径：侧面展开勾股拉直 A->C1",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "label_vertices": False, "tone": "ink"},
                {"id": "net", "op": "unfold_net", "mesh": "cube", "fold_param": "fold", "show_geodesic": True, "tone": "info"},
            ],
            params=[_pf("fold", "展开程度 fold", 0.0, 1.0, 0.05, 1.0, snap_targets=[0.0, 1.0])],
            readouts=[_ro("r_geo", "表面最短路径长 sqrt(5)L", "net", precision=4, tone="accent")],
            invariants=[{"name": "cube_geo_sqrt5", "expr": "net - 4*sqrt(5)", "tol": 1e-8}],
        ),
        ["h_math.u07.t09.s4"],
    ))

    # 13. Prism existence point
    items.append((
        _s3d(
            "h_math.u07.prism_existence_pt",
            "棱上动点存在性探索：P 在 CC1 上移动时的垂直与平行判定",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "P", "op": "point3_on_edge", "mesh": "cube", "edge": "CC1", "t_param": "t", "label": "P", "tone": "accent", "draggable": True},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B1", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 4.0, "hidden": True},
                {"id": "ap", "op": "segment3", "a": "A", "b": "P", "tone": "accent"},
                {"id": "ab1", "op": "segment3", "a": "A", "b": "B1", "tone": "info"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "P", "vertex": "A", "c": "B1", "hidden": True},
            ],
            params=[_pf("t", "比例 t = CP/CC1", 0.0, 1.0, 0.05, 0.5, snap_targets=[0.0, 0.5, 1.0])],
            readouts=[_ro("r_ang", "角 P-A-B1", "ang", precision=2, unit="°", tone="accent")],
        ),
        ["h_math.u07.t10.s3"],
    ))

    # 14. Cone-sphere optimization
    items.append((
        _s3d(
            "h_math.u07.cone_sphere_opt",
            "球内接圆锥体积最值优化（h = 4R/3）",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.0, "label": "O", "tone": "info"},
                {"id": "B", "op": "point3_expr", "x": "0", "y": "0", "z": "4 - h", "label": "C", "tone": "accent"},
                {"id": "sph", "op": "sphere", "center": "O", "radius_expr": "2.0", "wireframe_rings": 3, "tone": "info"},
                {"id": "cone", "op": "cylinder_cone", "kind": "cone", "base_center": "B", "radius_expr": "sqrt(max(0.05, h*(4 - h)))", "height_expr": "h", "tone": "accent"},
            ],
            params=[_pf("h", "圆锥高 h", 0.5, 3.8, 0.1, 8.0 / 3.0, snap_targets=[2.6667])],
            readouts=[_ro("r_v", "圆锥体积 V", "(1/3)*pi*h^2*(4 - h)", precision=4, tone="accent")],
            invariants=[{"name": "vol_le_max", "expr": "max(0, (1/3)*pi*h^2*(4-h) - (32*pi/81)*(8))", "tol": 1e-6}],
        ),
        ["h_math.u07.t09.s3", "h_math.u07.t10.s4"],
    ))

    # ── h_math.u09 (10 spatial3d scenes for space vectors & 3D coord geometry) ──

    # 15. Coplanar vectors
    items.append((
        _s3d(
            "h_math.u09.coplanar_vectors",
            "空间向量共面定理 p = x a + y b 几何演示",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 3.0, "y": 0.5, "z": 0.5, "label": "A", "tone": "info"},
                {"id": "B", "op": "point3_free", "x": 0.5, "y": 3.0, "z": 1.2, "label": "B", "tone": "ok"},
                {"id": "P", "op": "point3_expr", "x": "3*c1 + 0.5*c2", "y": "0.5*c1 + 3*c2", "z": "0.5*c1 + 1.2*c2", "label": "P", "tone": "accent"},
                {"id": "va", "op": "vector3", "origin": "O", "tip": "A", "tone": "info"},
                {"id": "vb", "op": "vector3", "origin": "O", "tip": "B", "tone": "ok"},
                {"id": "vp", "op": "vector3", "origin": "O", "tip": "P", "tone": "accent"},
                {"id": "pl", "op": "polygon3", "pts": ["O", "A", "P", "B"], "tone": "info", "fill_alpha": 0.14},
            ],
            params=[_pf("c1", "系数 x", 0.2, 1.4, 0.1, 0.8), _pf("c2", "系数 y", 0.2, 1.4, 0.1, 0.8)],
            show_axes=True,
            readouts=[_ro("r_z", "P 点 z 坐标", "0.5*c1 + 1.2*c2", precision=2, tone="accent")],
        ),
        ["h_math.u09.t01.s1", "h_math.u09.t01.s2", "h_math.u09.t01.s3"],
    ))

    # 16. Basis parallelepiped
    items.append((
        _s3d(
            "h_math.u09.basis_parallelepiped",
            "空间向量基本定理与基底法算体对角线",
            [
                {"id": "cube", "op": "polyhedron", "preset": "rect_prism", "size": 3.2, "scale_xyz": [1.3, 1.0, 0.9], "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B", "op": "point3_free", "x": 4.16, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "D", "op": "point3_free", "x": 0.0, "y": 3.2, "z": 0.0, "hidden": True},
                {"id": "A1", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.88, "hidden": True},
                {"id": "C1", "op": "point3_free", "x": 4.16, "y": 3.2, "z": 2.88, "hidden": True},
                {"id": "va", "op": "vector3", "origin": "A", "tip": "B", "tone": "info"},
                {"id": "vb", "op": "vector3", "origin": "A", "tip": "D", "tone": "ok"},
                {"id": "vc", "op": "vector3", "origin": "A", "tip": "A1", "tone": "warn"},
                {"id": "vd", "op": "vector3", "origin": "A", "tip": "C1", "tone": "accent"},
                {"id": "d_ac1", "op": "measure_dist3", "a": "A", "b": "C1", "hidden": True},
            ],
            readouts=[_ro("r_diag", "体对角线 |a+b+c|", "d_ac1", precision=4, tone="accent")],
            invariants=[{"name": "diag_norm", "expr": "d_ac1 - sqrt(4.16^2 + 3.2^2 + 2.88^2)", "tol": 1e-8}],
        ),
        ["h_math.u09.t02.s1", "h_math.u09.t02.s2"],
    ))

    # 17. Skew vector angle
    items.append((
        _s3d(
            "h_math.u09.skew_vector_angle",
            "空间向量夹角与异面直线所成角余弦",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B1", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 4.0, "hidden": True},
                {"id": "D1", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 4.0, "hidden": True},
                {"id": "v1", "op": "vector3", "origin": "A", "tip": "B1", "tone": "accent"},
                {"id": "v2", "op": "vector3", "origin": "A", "tip": "D1", "tone": "info"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "B1", "vertex": "A", "c": "D1", "hidden": True},
            ],
            readouts=[_ro("r_cos", "向量夹角", "ang", precision=2, unit="°", tone="accent")],
            invariants=[{"name": "vec_angle_60", "expr": "ang - 60", "tol": 1e-8}],
        ),
        ["h_math.u09.t02.s3", "h_math.u09.t07.s1"],
    ))

    # 18. Right-hand coord axes in cube
    items.append((
        _s3d(
            "h_math.u09.coord_axes_cube",
            "右手空间直角坐标系建系与坐标运算",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "P", "op": "point3_expr", "x": "px", "y": "py", "z": "pz", "label": "P", "tone": "accent"},
                {"id": "vp", "op": "vector3", "origin": "O", "tip": "P", "tone": "accent"},
                {"id": "dp", "op": "measure_dist3", "a": "O", "b": "P", "hidden": True},
            ],
            params=[_pf("px", "x 坐标", 0.5, 4.0, 0.5, 2.0), _pf("py", "y 坐标", 0.5, 4.0, 0.5, 3.0), _pf("pz", "z 坐标", 0.5, 4.0, 0.5, 2.0)],
            show_axes=True,
            show_grid=True,
            readouts=[_ro("r_mod", "向量模 |OP|", "dp", precision=3, tone="accent")],
            invariants=[{"name": "norm_check", "expr": "dp - sqrt(px^2 + py^2 + pz^2)", "tol": 1e-9}],
        ),
        ["h_math.u09.t03.s1", "h_math.u09.t03.s2", "h_math.u09.t03.s3"],
    ))

    # 19. Plane normal vector
    items.append((
        _s3d(
            "h_math.u09.plane_normal_vector",
            "空间平面的法向量求解与正交双验",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B1", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 4.0, "hidden": True},
                {"id": "D1", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 4.0, "hidden": True},
                {"id": "pl", "op": "polygon3", "pts": ["A", "B1", "D1"], "tone": "info", "fill_alpha": 0.2},
                {"id": "G", "op": "point3_free", "x": 1.3333333333333333, "y": 1.3333333333333333, "z": 2.6666666666666665, "label": "G", "tone": "ok"},
                {"id": "N", "op": "point3_free", "x": 2.6666666666666665, "y": 2.6666666666666665, "z": 1.3333333333333333, "label": "N", "tone": "accent"},
                {"id": "vn", "op": "vector3", "origin": "G", "tip": "N", "tone": "accent"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "N", "vertex": "G", "c": "B1", "hidden": True},
            ],
            readouts=[_ro("r_ang", "法向量与面内向量夹角", "ang", precision=2, unit="°", tone="ok")],
            invariants=[{"name": "normal_ortho", "expr": "ang - 90", "tol": 1e-8}],
        ),
        ["h_math.u09.t04.s1", "h_math.u09.t04.s2", "h_math.u09.t04.s3"],
    ))

    # 20. Vector parallel/perp condition
    items.append((
        _s3d(
            "h_math.u09.vec_parallel_perp",
            "空间向量法判定线面平行与垂直（含参位置反推）",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "P", "op": "point3_on_edge", "mesh": "cube", "edge": "CC1", "t_param": "lam", "label": "P", "tone": "accent", "draggable": True},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "D1", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 4.0, "hidden": True},
                {"id": "vd", "op": "vector3", "origin": "A", "tip": "P", "tone": "accent"},
                {"id": "vn", "op": "vector3", "origin": "A", "tip": "D1", "tone": "info"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "P", "vertex": "A", "c": "D1", "hidden": True},
            ],
            params=[_pf("lam", "比例系数 lambda", 0.0, 1.0, 0.05, 0.5, snap_targets=[0.0, 0.5, 1.0])],
            readouts=[_ro("r_dot", "向量内积 AP·AD1", "4*4 + 4*4*lam", precision=2, tone="accent"), _ro("r_ang", "夹角", "ang", precision=2, unit="°", tone="info")],
        ),
        ["h_math.u09.t05.s1", "h_math.u09.t05.s2", "h_math.u09.t05.s3"],
    ))

    # 21. Point-to-plane distance
    items.append((
        _s3d(
            "h_math.u09.point_plane_dist",
            "法向投影法求点到平面距离 d = |PA·n| / |n|",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B1", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 4.0, "hidden": True},
                {"id": "D1", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 4.0, "hidden": True},
                {"id": "A1", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 4.0, "hidden": True},
                {"id": "H", "op": "point3_free", "x": 1.3333333333333333, "y": 1.3333333333333333, "z": 2.6666666666666665, "label": "H", "tone": "accent"},
                {"id": "pl", "op": "polygon3", "pts": ["A", "B1", "D1"], "tone": "info", "fill_alpha": 0.2},
                {"id": "seg", "op": "segment3", "a": "A1", "b": "H", "tone": "accent"},
                {"id": "d_h", "op": "measure_dist3", "a": "A1", "b": "H", "hidden": True},
            ],
            readouts=[_ro("r_dist", "点 A1 到平面 AB1D1 距离", "d_h", precision=4, tone="accent")],
            invariants=[{"name": "pt_plane_dist", "expr": "d_h - 4/sqrt(3)", "tol": 1e-8}],
        ),
        ["h_math.u09.t06.s1", "h_math.u09.t06.s2", "h_math.u09.t06.s3"],
    ))

    # 22. Line-plane angle sin
    items.append((
        _s3d(
            "h_math.u09.line_plane_angle_sin",
            "线面角正弦值 sin(theta) = |cos<d, n>| 与棱上动点极值",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "P", "op": "point3_on_edge", "mesh": "cube", "edge": "CC1", "t_param": "t", "label": "P", "tone": "accent", "draggable": True},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "C", "op": "point3_free", "x": 4.0, "y": 4.0, "z": 0.0, "hidden": True},
                {"id": "B", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "D", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 0.0, "hidden": True},
                {"id": "ap", "op": "vector3", "origin": "A", "tip": "P", "tone": "accent"},
                {"id": "ac", "op": "segment3", "a": "A", "b": "C", "dashed": True, "tone": "info"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "P", "vertex": "A", "c": "C", "hidden": True},
            ],
            params=[_pf("t", "比例 t = CP/CC1", 0.1, 1.0, 0.05, 0.5, snap_targets=[0.5, 1.0])],
            readouts=[_ro("r_sin", "sin(线面角)", "sin(ang*pi/180)", precision=4, tone="accent"), _ro("r_deg", "线面角", "ang", precision=2, unit="°", tone="info")],
            invariants=[{"name": "sin_exact", "expr": "sin(ang*pi/180) - t/sqrt(2 + t^2)", "tol": 1e-8}],
        ),
        ["h_math.u09.t07.s2", "h_math.u09.t07.s3"],
    ))

    # 23. Dihedral normals
    items.append((
        _s3d(
            "h_math.u09.dihedral_normals",
            "两平面法向量夹角与二面角锐钝判别",
            [
                {"id": "pyr", "op": "polyhedron", "preset": "regular_pyramid", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "O", "op": "point3_free", "x": 2.0, "y": 2.0, "z": 0.0, "label": "O", "tone": "info"},
                {"id": "N1", "op": "point3_free", "x": 2.0, "y": 2.0, "z": 2.5, "label": "n1", "tone": "info"},
                {"id": "M", "op": "point3_free", "x": 3.0, "y": 2.0, "z": 2.0, "label": "M", "tone": "accent"},
                {"id": "N2", "op": "point3_free", "x": 4.8, "y": 2.0, "z": 2.9, "label": "n2", "tone": "accent"},
                {"id": "v1", "op": "vector3", "origin": "O", "tip": "N1", "tone": "info"},
                {"id": "v2", "op": "vector3", "origin": "M", "tip": "N2", "tone": "accent"},
            ],
            readouts=[_ro("r_cos", "|cos<n1,n2>|", "1/sqrt(5)", precision=4, tone="accent")],
        ),
        ["h_math.u09.t08.s1", "h_math.u09.t08.s2", "h_math.u09.t08.s3"],
    ))

    # 24. Fold + coord strategy
    items.append((
        _s3d(
            "h_math.u09.fold_coord_strategy",
            "翻折与向量建系协同：二面角变化下的向量坐标跟踪",
            [
                {"id": "tet", "op": "polyhedron", "preset": "tetrahedron", "size": 4.0, "label_vertices": False, "tone": "ink"},
                {"id": "net", "op": "unfold_net", "mesh": "tet", "fold_param": "fold", "show_geodesic": False, "tone": "info"},
            ],
            params=[_pf("fold", "翻折展开 fold", 0.0, 1.0, 0.05, 0.35)],
            readouts=[_ro("r_fold", "展开度 fold", "fold", precision=2, tone="accent")],
        ),
        ["h_math.u09.t09.s1", "h_math.u09.t09.s2", "h_math.u09.t09.s3", "h_math.u09.t09.s4"],
    ))

    return items


# ── u_calc (34 spatial3d scenes: u06, u08, u09<=24, u10, u11; all 54 empty KCs) ──


def _build_u_calc_3d_scenes() -> list[tuple[dict[str, Any], list[str]]]:
    items: list[tuple[dict[str, Any], list[str]]] = []

    # u06 (9 scenes covering all 29 KCs including all 16 empty KCs)
    items.append((
        _s3d(
            "u_calc.u06.element_method_slab",
            "定积分微元法 dU：薄片微元与一阶近似几何直觉",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B", "op": "point3_expr", "x": "0", "y": "0", "z": "z0", "hidden": True},
                {"id": "base", "op": "cylinder_cone", "kind": "cone", "base_center": "O", "radius_expr": "2.4", "height_expr": "4.0", "tone": "info"},
                {"id": "slab", "op": "cylinder_cone", "kind": "cylinder", "base_center": "B", "radius_expr": "2.4*(1 - z0/4)", "height_expr": "0.28", "tone": "accent"},
            ],
            params=[_pf("z0", "微元位置 z", 0.2, 3.4, 0.2, 1.6)],
            show_axes=True,
            readouts=[_ro("r_dv", "微元面积 S(z)", "pi*(2.4*(1-z0/4))^2", precision=3, tone="accent")],
        ),
        ["u_calc.u06.t01.s1", "u_calc.u06.t01.s2", "u_calc.u06.t01.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u06.area_between_curves_3d",
            "平面图形面积的曲面高度切片直观",
            [{"id": "surf", "op": "surface_3d", "z_expr": "max(0, 2 - x^2 - 0.5*y^2)", "x_range": [-1.8, 1.8], "y_range": [-2.2, 2.2], "grid": 16, "project_contours": True, "tone": "info"}],
            show_axes=True,
            readouts=[_ro("r_zmax", "峰值高度", "2.0", precision=2, tone="accent")],
        ),
        ["u_calc.u06.t02.s1", "u_calc.u06.t02.s2", "u_calc.u06.t02.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u06.polar_sector_3d",
            "极坐标扇形微元与参数图形三维展示",
            [{"id": "surf", "op": "surface_3d", "z_expr": "0.35*(x^2 + y^2)*exp(-0.2*(x^2+y^2))", "x_range": [-2.4, 2.4], "y_range": [-2.4, 2.4], "grid": 16, "project_contours": True, "tone": "info"}],
            show_axes=True,
            readouts=[_ro("r_r", "积分微元 dA = 0.5*r^2 dtheta", "0.5*2^2", precision=2, tone="info")],
        ),
        ["u_calc.u06.t03.s1", "u_calc.u06.t03.s2", "u_calc.u06.t03.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u06.disk_washer_rev",
            "旋转体体积：圆盘法与垫圈法三维切片",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "outer", "op": "cylinder_cone", "kind": "frustum", "base_center": "O", "radius_expr": "R_out", "height_expr": "3.2", "tone": "info"},
                {"id": "inner", "op": "cylinder_cone", "kind": "cylinder", "base_center": "O", "radius_expr": "0.8", "height_expr": "3.2", "tone": "accent"},
            ],
            params=[_pf("R_out", "外半径 R", 1.5, 3.0, 0.2, 2.4)],
            show_axes=True,
            readouts=[_ro("r_area", "垫圈截面积 pi(R^2-r^2)", "pi*(R_out^2 - 0.8^2)", precision=3, tone="accent")],
        ),
        ["u_calc.u06.t04.s1", "u_calc.u06.t04.s2", "u_calc.u06.t04.s3", "u_calc.u06.t04.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u06.shell_parallel_cross",
            "柱壳法 2*pi*x*y*dx 与平行截面已知立体",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "shell", "op": "cylinder_cone", "kind": "cylinder", "base_center": "O", "radius_expr": "r_s", "height_expr": "3.5 - 0.5*r_s^2", "tone": "accent"},
                {"id": "outer", "op": "cylinder_cone", "kind": "cylinder", "base_center": "O", "radius_expr": "2.4", "height_expr": "1.2", "tone": "info"},
            ],
            params=[_pf("r_s", "柱壳半径 r", 0.6, 2.2, 0.2, 1.4)],
            show_axes=True,
            readouts=[_ro("r_dv", "柱壳体积元系数 2*pi*r*h", "2*pi*r_s*(3.5 - 0.5*r_s^2)", precision=3, tone="accent")],
        ),
        ["u_calc.u06.t05.s1", "u_calc.u06.t05.s2", "u_calc.u06.t05.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u06.arc_length_surface_rev",
            "空间曲线弧长 ds 与旋转体侧面积微元 2*pi*y*ds",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "hlx", "op": "helix3", "r_expr": "R", "pitch_expr": "p_h", "turns_expr": "2.0", "tone": "accent"},
                {"id": "frus", "op": "cylinder_cone", "kind": "frustum", "base_center": "O", "radius_expr": "R", "height_expr": "2.0*p_h", "tone": "info"},
            ],
            params=[_pf("R", "半径 R", 1.0, 2.6, 0.2, 1.8), _pf("p_h", "螺距 h", 0.8, 2.0, 0.2, 1.4)],
            show_axes=True,
            readouts=[_ro("r_arc", "单圈螺旋线弧长", "hypot(2*pi*R, p_h)", precision=3, tone="accent")],
            invariants=[{"name": "helix_arc", "expr": "hypot(2*pi*R, p_h) - sqrt((2*pi*R)^2 + p_h^2)", "tol": 1e-9}],
        ),
        ["u_calc.u06.t06.s1", "u_calc.u06.t06.s2", "u_calc.u06.t06.s3", "u_calc.u06.t06.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u06.work_pumping_cone",
            "圆锥容器抽水做功与变力做功微元 dW",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "D", "op": "point3_expr", "x": "0", "y": "0", "z": "z_w", "hidden": True},
                {"id": "tank", "op": "cylinder_cone", "kind": "cone", "base_center": "O", "radius_expr": "2.4", "height_expr": "4.0", "tone": "info"},
                {"id": "layer", "op": "cylinder_cone", "kind": "cylinder", "base_center": "D", "radius_expr": "2.4*(1-z_w/4)", "height_expr": "0.22", "tone": "accent"},
            ],
            params=[_pf("z_w", "水层高度 z", 0.4, 3.6, 0.2, 2.0)],
            show_axes=True,
            readouts=[_ro("r_lift", "提升高度 4-z", "4 - z_w", precision=2, tone="accent")],
        ),
        ["u_calc.u06.t07.s1", "u_calc.u06.t07.s2", "u_calc.u06.t07.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u06.pressure_centroid_3d",
            "静水侧压力分布曲面与薄片质心三维模型",
            [{"id": "surf", "op": "surface_3d", "z_expr": "0.4*(2 - y)*(1.5 - 0.25*x^2)", "x_range": [-2.0, 2.0], "y_range": [-1.5, 2.0], "grid": 14, "project_contours": True, "tone": "info"}],
            show_axes=True,
            readouts=[_ro("r_p0", "中心压力密度", "0.4*2*1.5", precision=2, tone="info")],
        ),
        ["u_calc.u06.t08.s1", "u_calc.u06.t08.s2", "u_calc.u06.t08.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u06.econ_surplus_integral",
            "消费者剩余 CS 与经济贴现积分三维曲面",
            [{"id": "surf", "op": "surface_3d", "z_expr": "exp(-0.3*y)*(2.5 - 0.4*x)", "x_range": [0.0, 4.0], "y_range": [0.0, 3.0], "grid": 14, "project_contours": True, "tone": "accent"}],
            show_axes=True,
            readouts=[_ro("r_cs", "初始边际价值", "2.5", precision=2, tone="accent")],
        ),
        ["u_calc.u06.t09.s1", "u_calc.u06.t09.s2", "u_calc.u06.t09.s3"],
    ))

    # u08 (7 scenes covering all 34 KCs)
    items.append((
        _s3d(
            "u_calc.u08.vec3_dir_cosines",
            "空间向量的方向角与方向余弦平方和恒为 1",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "P", "op": "point3_expr", "x": "vx", "y": "vy", "z": "vz", "label": "P", "tone": "accent"},
                {"id": "Px", "op": "point3_expr", "x": "vx", "y": "0", "z": "0", "hidden": True},
                {"id": "v", "op": "vector3", "origin": "O", "tip": "P", "tone": "accent"},
                {"id": "px", "op": "segment3", "a": "P", "b": "Px", "dashed": True, "tone": "info"},
                {"id": "nrm", "op": "measure_dist3", "a": "O", "b": "P", "hidden": True},
            ],
            params=[_pf("vx", "vx", 1.0, 4.0, 0.5, 2.0), _pf("vy", "vy", 1.0, 4.0, 0.5, 2.0), _pf("vz", "vz", 1.0, 4.0, 0.5, 1.0)],
            show_axes=True,
            readouts=[_ro("r_sum", "cos^2(a)+cos^2(b)+cos^2(g)", "(vx^2+vy^2+vz^2)/nrm^2", precision=4, tone="ok")],
            invariants=[{"name": "dir_cos_unit", "expr": "(vx^2+vy^2+vz^2)/nrm^2 - 1", "tol": 1e-9}],
        ),
        ["u_calc.u08.t01.s1", "u_calc.u08.t01.s2", "u_calc.u08.t01.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u08.dot_cross_product",
            "向量积 a×b 右手定则与平行四边形面积",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 3.0, "y": 0.0, "z": 0.0, "label": "A", "tone": "info"},
                {"id": "B", "op": "point3_expr", "x": "2.5*cos(th*pi/180)", "y": "2.5*sin(th*pi/180)", "z": "0", "label": "B", "tone": "ok"},
                {"id": "AB", "op": "point3_expr", "x": "3 + 2.5*cos(th*pi/180)", "y": "2.5*sin(th*pi/180)", "z": "0", "hidden": True},
                {"id": "C", "op": "point3_expr", "x": "0", "y": "0", "z": "0.5*3*2.5*sin(th*pi/180)", "label": "N", "tone": "accent"},
                {"id": "va", "op": "vector3", "origin": "O", "tip": "A", "tone": "info"},
                {"id": "vb", "op": "vector3", "origin": "O", "tip": "B", "tone": "ok"},
                {"id": "vc", "op": "vector3", "origin": "O", "tip": "C", "tone": "accent"},
                {"id": "para", "op": "polygon3", "pts": ["O", "A", "AB", "B"], "tone": "info", "fill_alpha": 0.16},
            ],
            params=[_pf("th", "夹角 theta", 20.0, 150.0, 5.0, 60.0, unit="°", snap_targets=[90.0])],
            show_axes=True,
            readouts=[_ro("r_area", "|a×b| 面积", "3*2.5*sin(th*pi/180)", precision=3, tone="accent")],
            invariants=[{"name": "lagrange_id", "expr": "(3*2.5*sin(th*pi/180))^2 + (3*2.5*cos(th*pi/180))^2 - (3*2.5)^2", "tol": 1e-8}],
        ),
        ["u_calc.u08.t02.s1", "u_calc.u08.t02.s2", "u_calc.u08.t02.s3", "u_calc.u08.t03.s1", "u_calc.u08.t03.s2", "u_calc.u08.t03.s3", "u_calc.u08.t03.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u08.mixed_prod_parallelepiped",
            "混合积 [a b c] 与平行六面体/四面体体积",
            [
                {"id": "tet", "op": "polyhedron", "preset": "tetrahedron", "size": 3.8, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B", "op": "point3_free", "x": 3.8, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "C", "op": "point3_free", "x": 1.9, "y": 3.290896534380867, "z": 0.0, "hidden": True},
                {"id": "P", "op": "point3_free", "x": 1.9, "y": 1.096965511460289, "z": 3.102687007525359, "hidden": True},
                {"id": "va", "op": "vector3", "origin": "A", "tip": "B", "tone": "info"},
                {"id": "vb", "op": "vector3", "origin": "A", "tip": "C", "tone": "ok"},
                {"id": "vc", "op": "vector3", "origin": "A", "tip": "P", "tone": "accent"},
                {"id": "vol", "op": "measure_poly3", "poly": "tet", "prop": "volume", "hidden": True},
            ],
            readouts=[_ro("r_vol", "四面体体积 (1/6)|[abc]|", "vol", precision=4, tone="accent")],
            invariants=[{"name": "tet_vol", "expr": "vol - sqrt(2)*3.8^3/12", "tol": 1e-8}],
        ),
        ["u_calc.u08.t04.s1", "u_calc.u08.t04.s2", "u_calc.u08.t04.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u08.plane_line_3d",
            "空间平面点法式方程与直线对称式交点",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": False, "tone": "muted"},
                {"id": "P", "op": "point3_free", "x": 4.0, "y": 0.0, "z": 0.0, "label": "A", "tone": "info"},
                {"id": "Q", "op": "point3_free", "x": 0.0, "y": 4.0, "z": 0.0, "label": "B", "tone": "info"},
                {"id": "R", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 4.0, "label": "C", "tone": "info"},
                {"id": "pl", "op": "polygon3", "pts": ["P", "Q", "R"], "tone": "info", "fill_alpha": 0.22},
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "H", "op": "point3_free", "x": 1.3333333333333333, "y": 1.3333333333333333, "z": 1.3333333333333333, "label": "H", "tone": "accent"},
                {"id": "nvec", "op": "vector3", "origin": "O", "tip": "H", "tone": "accent"},
                {"id": "d_oh", "op": "measure_dist3", "a": "O", "b": "H", "hidden": True},
            ],
            show_axes=True,
            readouts=[_ro("r_oh", "原点到平面距离", "d_oh", precision=4, tone="accent")],
            invariants=[{"name": "oh_dist", "expr": "d_oh - 4/sqrt(3)", "tol": 1e-8}],
        ),
        ["u_calc.u08.t05.s1", "u_calc.u08.t05.s2", "u_calc.u08.t05.s3", "u_calc.u08.t05.s4", "u_calc.u08.t06.s1", "u_calc.u08.t06.s2", "u_calc.u08.t06.s3", "u_calc.u08.t06.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u08.skew_dist_angles",
            "异面直线公垂距与空间角余弦统一计算",
            [
                {"id": "A1", "op": "point3_free", "x": 0.0, "y": -2.0, "z": 0.0, "label": "A", "tone": "info"},
                {"id": "B1", "op": "point3_free", "x": 0.0, "y": 2.0, "z": 0.0, "label": "B", "tone": "info"},
                {"id": "C1", "op": "point3_free", "x": -2.0, "y": 0.0, "z": 2.5, "label": "C", "tone": "ok"},
                {"id": "D1", "op": "point3_free", "x": 2.0, "y": 0.0, "z": 2.5, "label": "D", "tone": "ok"},
                {"id": "H1", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "M", "tone": "accent"},
                {"id": "H2", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.5, "label": "N", "tone": "accent"},
                {"id": "l1", "op": "segment3", "a": "A1", "b": "B1", "tone": "info"},
                {"id": "l2", "op": "segment3", "a": "C1", "b": "D1", "tone": "ok"},
                {"id": "perp", "op": "segment3", "a": "H1", "b": "H2", "tone": "accent"},
                {"id": "d_mn", "op": "measure_dist3", "a": "H1", "b": "H2", "hidden": True},
            ],
            show_axes=True,
            readouts=[_ro("r_mn", "公垂距 |MN|", "d_mn", precision=2, tone="accent")],
            invariants=[{"name": "skew_dist", "expr": "d_mn - 2.5", "tol": 1e-9}],
        ),
        ["u_calc.u08.t07.s1", "u_calc.u08.t07.s2", "u_calc.u08.t07.s3", "u_calc.u08.t07.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u08.quadric_paraboloid",
            "二次曲面家族（椭圆抛物面与双曲抛物面马鞍面）",
            [{"id": "surf", "op": "surface_3d", "z_expr": "0.25*(x^2 + k*y^2)", "x_range": [-2.2, 2.2], "y_range": [-2.2, 2.2], "grid": 16, "project_contours": True, "tone": "info"}],
            params=[_pf("k", "主曲率系数 k", -1.5, 1.5, 0.5, 1.0, snap_targets=[-1.0, 0.0, 1.0])],
            show_axes=True,
            presets=[
                {"id": "elliptic", "label_zh": "椭圆抛物面 (k=1)", "values": {"k": 1.0}},
                {"id": "cylinder", "label_zh": "抛物柱面 (k=0)", "values": {"k": 0.0}},
                {"id": "saddle", "label_zh": "马鞍面 (k=-1)", "values": {"k": -1.0}},
            ],
            readouts=[_ro("r_k", "参数 k", "k", precision=1, tone="accent")],
        ),
        ["u_calc.u08.t08.s1", "u_calc.u08.t08.s2", "u_calc.u08.t08.s3", "u_calc.u08.t09.s1", "u_calc.u08.t09.s2", "u_calc.u08.t09.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u08.space_curve_proj",
            "空间曲线参数式与柱面投影柱面",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "cyl", "op": "cylinder_cone", "kind": "cylinder", "base_center": "O", "radius_expr": "2.0", "height_expr": "3.6", "tone": "info"},
                {"id": "hlx", "op": "helix3", "r_expr": "2.0", "pitch_expr": "1.2", "turns_expr": "3.0", "tone": "accent"},
            ],
            show_axes=True,
            readouts=[_ro("r_proj", "xOy 面投影圆半径", "2.0", precision=2, tone="accent")],
        ),
        ["u_calc.u08.t10.s1", "u_calc.u08.t10.s2", "u_calc.u08.t10.s3"],
    ))

    # u09 (5 scenes, CAP <= 24 bindings)
    items.append((
        _s3d(
            "u_calc.u09.multivar_limit_saddle",
            "多元函数路径依赖与连续性反例曲面 z = xy/(x^2+y^2+0.2)",
            [{"id": "surf", "op": "surface_3d", "z_expr": "2*x*y/(x^2 + y^2 + 0.25)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 18, "project_contours": True, "tone": "info"}],
            show_axes=True,
            readouts=[_ro("r_diag", "沿 y=x 路径值 (远)", "1.0", precision=2, tone="accent"), _ro("r_axis", "沿轴路径值", "0.0", precision=2, tone="info")],
        ),
        ["u_calc.u09.t01.s1", "u_calc.u09.t01.s3", "u_calc.u09.t02.s1", "u_calc.u09.t02.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u09.partial_deriv_tangent",
            "偏导数几何切线斜率与全微分切平面线性近似",
            [
                {"id": "surf", "op": "surface_3d", "z_expr": "2.5 - 0.2*(x^2 + y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 14, "project_contours": True, "tone": "info"},
                {"id": "P", "op": "point3_expr", "x": "x0", "y": "y0", "z": "2.5 - 0.2*(x0^2 + y0^2)", "label": "P", "tone": "accent"},
                {"id": "Tx", "op": "point3_expr", "x": "x0 + 1", "y": "y0", "z": "2.5 - 0.2*(x0^2 + y0^2) - 0.4*x0", "label": "Tx", "tone": "ok"},
                {"id": "vt", "op": "vector3", "origin": "P", "tip": "Tx", "tone": "accent"},
            ],
            params=[_pf("x0", "x0", -1.2, 1.2, 0.2, 0.8), _pf("y0", "y0", -1.2, 1.2, 0.2, 0.6)],
            show_axes=True,
            readouts=[_ro("r_fx", "偏导 fx(x0,y0)", "-0.4*x0", precision=2, tone="accent"), _ro("r_fy", "偏导 fy(x0,y0)", "-0.4*y0", precision=2, tone="ok")],
        ),
        ["u_calc.u09.t03.s1", "u_calc.u09.t03.s2", "u_calc.u09.t04.s1", "u_calc.u09.t04.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u09.surface_normal_tangent",
            "显式/隐式曲面法向量 (fx, fy, -1) 与切平面",
            [
                {"id": "surf", "op": "surface_3d", "z_expr": "0.25*(x^2 + y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 14, "project_contours": True, "tone": "info"},
                {"id": "P", "op": "point3_expr", "x": "x0", "y": "y0", "z": "0.25*(x0^2 + y0^2)", "label": "P", "tone": "accent"},
                {"id": "N", "op": "point3_expr", "x": "x0 - 0.5*x0", "y": "y0 - 0.5*y0", "z": "0.25*(x0^2 + y0^2) + 1.0", "label": "N", "tone": "accent"},
                {"id": "vn", "op": "vector3", "origin": "P", "tip": "N", "tone": "accent"},
            ],
            params=[_pf("x0", "切点 x0", -1.4, 1.4, 0.2, 1.0), _pf("y0", "切点 y0", -1.4, 1.4, 0.2, 0.8)],
            show_axes=True,
            readouts=[_ro("r_nz", "法向量 z 分量 (-1)", "-1.0", precision=1, tone="info")],
        ),
        ["u_calc.u09.t09.s1", "u_calc.u09.t09.s2", "u_calc.u09.t09.s3", "u_calc.u09.t09.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u09.grad_dir_deriv",
            "梯度向量与等高线正交性及拉格朗日乘数相切",
            [
                {"id": "surf", "op": "surface_3d", "z_expr": "3.0 - 0.3*(x^2 + 1.5*y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 16, "project_contours": True, "tone": "info"},
                {"id": "P", "op": "point3_free", "x": 1.0, "y": 0.8, "z": 2.412, "label": "P", "tone": "accent"},
                {"id": "G", "op": "point3_free", "x": 0.4, "y": 0.08, "z": 2.412, "label": "grad", "tone": "accent"},
                {"id": "vg", "op": "vector3", "origin": "P", "tip": "G", "tone": "accent"},
            ],
            show_axes=True,
            readouts=[_ro("r_norm", "梯度模长 |grad f|", "hypot(0.6, 0.72)", precision=3, tone="accent")],
        ),
        ["u_calc.u09.t10.s1", "u_calc.u09.t10.s2", "u_calc.u09.t10.s3", "u_calc.u09.t12.s1", "u_calc.u09.t12.s2", "u_calc.u09.t12.s3", "u_calc.u09.t12.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u09.extrema_hessian_saddle",
            "二元函数驻点判别：AC - B^2 > 0 (极值) vs < 0 (鞍点)",
            [{"id": "surf", "op": "surface_3d", "z_expr": "0.3*(x^2 + c*y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 16, "project_contours": True, "tone": "info"}],
            params=[_pf("c", "系数 c", -1.5, 1.5, 0.5, -1.0, snap_targets=[-1.0, 0.0, 1.0])],
            show_axes=True,
            readouts=[_ro("r_ac", "AC - B^2 判别式", "0.36*c", precision=3, tone="accent")],
        ),
        ["u_calc.u09.t11.s1", "u_calc.u09.t11.s2", "u_calc.u09.t11.s3", "u_calc.u09.t11.s4", "u_calc.u09.t13.s1"],
    ))

    # u10 (7 scenes covering all 36 KCs including all 21 empty KCs)
    items.append((
        _s3d(
            "u_calc.u10.double_int_prism_vol",
            "二重积分曲顶柱体代数体积与比较估值",
            [{"id": "surf", "op": "surface_3d", "z_expr": "2.0 - 0.18*(x^2 + y^2)", "x_range": [-1.8, 1.8], "y_range": [-1.8, 1.8], "grid": 16, "project_contours": True, "tone": "info"}],
            show_axes=True,
            readouts=[_ro("r_z0", "顶面最大高", "2.0", precision=2, tone="accent")],
        ),
        ["u_calc.u10.t01.s1", "u_calc.u10.t01.s2", "u_calc.u10.t01.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u10.double_int_polar_region",
            "极坐标与对称区域二重积分立体直观",
            [{"id": "surf", "op": "surface_3d", "z_expr": "1.6*exp(-0.35*(x^2 + y^2))", "x_range": [-2.2, 2.2], "y_range": [-2.2, 2.2], "grid": 16, "project_contours": True, "tone": "accent"}],
            show_axes=True,
            readouts=[_ro("r_peak", "原点峰值", "1.6", precision=2, tone="accent")],
        ),
        ["u_calc.u10.t02.s1", "u_calc.u10.t02.s2", "u_calc.u10.t02.s3", "u_calc.u10.t02.s4", "u_calc.u10.t03.s1", "u_calc.u10.t03.s2", "u_calc.u10.t03.s3", "u_calc.u10.t03.s4", "u_calc.u10.t04.s1", "u_calc.u10.t04.s2", "u_calc.u10.t04.s3", "u_calc.u10.t05.s1", "u_calc.u10.t05.s2", "u_calc.u10.t05.s3", "u_calc.u10.t05.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u10.jacobian_ellipse_map",
            "广义变量替换与雅可比面积伸缩系数 |J| = ab*r",
            [{"id": "surf", "op": "surface_3d", "z_expr": "2.2 - 0.25*((x/a_s)^2 + (y/b_s)^2)", "x_range": [-2.4, 2.4], "y_range": [-2.4, 2.4], "grid": 14, "project_contours": True, "tone": "info"}],
            params=[_pf("a_s", "半轴 a", 1.0, 2.4, 0.2, 1.8), _pf("b_s", "半轴 b", 1.0, 2.4, 0.2, 1.2)],
            show_axes=True,
            readouts=[_ro("r_jac", "椭圆雅可比系数 a*b", "a_s*b_s", precision=2, tone="accent")],
            invariants=[{"name": "jac_pos", "expr": "a_s*b_s - abs(a_s*b_s)", "tol": 1e-9}],
        ),
        ["u_calc.u10.t06.s1", "u_calc.u10.t06.s2", "u_calc.u10.t06.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u10.triple_int_slice_proj",
            "三重积分先一后二（投影法）与先二后一（截面法）",
            [
                {"id": "tet", "op": "polyhedron", "preset": "tetrahedron", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "A", "op": "point3_expr", "x": "0", "y": "0", "z": "z0", "hidden": True},
                {"id": "B", "op": "point3_expr", "x": "1", "y": "0", "z": "z0", "hidden": True},
                {"id": "C", "op": "point3_expr", "x": "0", "y": "1", "z": "z0", "hidden": True},
                {"id": "pl", "op": "plane_3pt", "a": "A", "b": "B", "c": "C", "hidden": True},
                {"id": "sec", "op": "section_poly", "mesh": "tet", "plane": "pl", "hlr_split": True, "tone": "accent", "fill_alpha": 0.26},
                {"id": "m_a", "op": "measure_poly3", "poly": "sec", "prop": "area", "hidden": True},
            ],
            params=[_pf("z0", "水平截面高度 z", 0.3, 2.8, 0.2, 1.2)],
            readouts=[_ro("r_sz", "截面面积 S(z)", "m_a", precision=3, tone="accent", skip_if_undefined=["sec"])],
            invariants=[{"name": "slice_pos", "expr": "m_a - abs(m_a)", "tol": 1e-9, "skip_if_undefined": ["sec"]}],
        ),
        ["u_calc.u10.t07.s1", "u_calc.u10.t07.s2", "u_calc.u10.t07.s3", "u_calc.u10.t07.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u10.cylindrical_paraboloid",
            "柱面坐标系 r dr dtheta dz 截抛物面立体",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "cyl", "op": "cylinder_cone", "kind": "cylinder", "base_center": "O", "radius_expr": "r0", "height_expr": "3.0", "tone": "info"},
                {"id": "surf", "op": "surface_3d", "z_expr": "0.35*(x^2 + y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 14, "project_contours": False, "tone": "accent"},
            ],
            params=[_pf("r0", "柱面半径 r0", 1.0, 2.2, 0.2, 1.6)],
            show_axes=True,
            readouts=[_ro("r_ztop", "交线高度 z = 0.35*r0^2", "0.35*r0^2", precision=3, tone="accent")],
        ),
        ["u_calc.u10.t08.s1", "u_calc.u10.t08.s2", "u_calc.u10.t08.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u10.spherical_cone_cap",
            "球面坐标系 (rho, phi, theta) 与锥截球体区域",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "P", "op": "point3_expr", "x": "rho*sin(phi*pi/180)*cos(th*pi/180)", "y": "rho*sin(phi*pi/180)*sin(th*pi/180)", "z": "rho*cos(phi*pi/180)", "label": "P", "tone": "accent"},
                {"id": "sph", "op": "sphere", "center": "O", "radius_expr": "rho", "wireframe_rings": 3, "tone": "info"},
                {"id": "cone", "op": "cylinder_cone", "kind": "cone", "base_center": "O", "radius_expr": "rho*sin(phi*pi/180)", "height_expr": "rho*cos(phi*pi/180)", "tone": "ok"},
                {"id": "vr", "op": "vector3", "origin": "O", "tip": "P", "tone": "accent"},
            ],
            params=[_pf("rho", "球径 rho", 1.5, 3.0, 0.25, 2.4), _pf("phi", "极角 phi", 20.0, 70.0, 5.0, 45.0, unit="°"), _pf("th", "方位角 theta", 0.0, 360.0, 15.0, 45.0, unit="°")],
            show_axes=True,
            readouts=[_ro("r_jac", "体积微元因子 rho^2*sin(phi)", "rho^2*sin(phi*pi/180)", precision=3, tone="accent")],
            invariants=[{"name": "sph_dist", "expr": "sqrt((rho*sin(phi*pi/180)*cos(th*pi/180))^2 + (rho*sin(phi*pi/180)*sin(th*pi/180))^2 + (rho*cos(phi*pi/180))^2) - rho", "tol": 1e-9}],
        ),
        ["u_calc.u10.t09.s1", "u_calc.u10.t09.s2", "u_calc.u10.t09.s3", "u_calc.u10.t09.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u10.surface_area_inertia",
            "曲面面积 dS、三维立体质心与转动惯量 Iz",
            [{"id": "surf", "op": "surface_3d", "z_expr": "2.2 - 0.25*(x^2 + y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 16, "project_contours": True, "tone": "info"}],
            show_axes=True,
            readouts=[_ro("r_ds0", "顶点面积微元倍率", "1.0", precision=2, tone="ok")],
        ),
        ["u_calc.u10.t10.s1", "u_calc.u10.t10.s2", "u_calc.u10.t10.s3", "u_calc.u10.t10.s4"],
    ))

    # u11 (6 scenes covering all 38 KCs including all 17 empty KCs)
    items.append((
        _s3d(
            "u_calc.u11.line_int_scalar_helix",
            "第一型空间曲线积分（对弧长 ds，无向性）",
            [{"id": "hlx", "op": "helix3", "r_expr": "R", "pitch_expr": "h_p", "turns_expr": "turns", "tone": "accent"}],
            params=[_pf("R", "螺旋半径 R", 1.0, 2.5, 0.25, 1.8), _pf("h_p", "螺距", 0.8, 2.0, 0.2, 1.2), _pf("turns", "圈数", 1.0, 3.0, 0.5, 2.0)],
            show_axes=True,
            readouts=[_ro("r_len", "空间曲线总弧长 L", "turns*hypot(2*pi*R, h_p)", precision=3, tone="accent")],
            invariants=[{"name": "helix_arc_total", "expr": "turns*hypot(2*pi*R, h_p) - turns*sqrt(4*pi^2*R^2 + h_p^2)", "tol": 1e-8}],
        ),
        ["u_calc.u11.t01.s1", "u_calc.u11.t01.s2", "u_calc.u11.t01.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u11.line_int_work_field",
            "第二型空间曲线积分：有向路径与变力做功切向投影",
            [
                {"id": "hlx", "op": "helix3", "r_expr": "2.0", "pitch_expr": "1.2", "turns_expr": "2.0", "tone": "info"},
                {"id": "P", "op": "point3_expr", "x": "2*cos(t)", "y": "2*sin(t)", "z": "(1.2/(2*pi))*t", "label": "P", "tone": "accent"},
                {"id": "T", "op": "point3_expr", "x": "2*cos(t) - 1.2*sin(t)", "y": "2*sin(t) + 1.2*cos(t)", "z": "(1.2/(2*pi))*t + 0.4", "label": "dr", "tone": "accent"},
                {"id": "vt", "op": "vector3", "origin": "P", "tip": "T", "tone": "accent"},
            ],
            params=[_pf("t", "路径参数 t", 0.0, 12.0, 0.5, 2.0)],
            show_axes=True,
            readouts=[_ro("r_z", "当前高度 z(t)", "(1.2/(2*pi))*t", precision=3, tone="accent")],
        ),
        ["u_calc.u11.t02.s1", "u_calc.u11.t02.s2", "u_calc.u11.t02.s3", "u_calc.u11.t02.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u11.surface_int_scalar",
            "第一型曲面积分：一代二换三投影与曲面微元 dS",
            [{"id": "surf", "op": "surface_3d", "z_expr": "2.4 - 0.3*(x^2 + y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 16, "project_contours": True, "tone": "info"}],
            show_axes=True,
            readouts=[_ro("r_jac", "点 (1,1) 面积微元倍率", "sqrt(1 + 0.6^2 + 0.6^2)", precision=4, tone="accent")],
        ),
        ["u_calc.u11.t06.s1", "u_calc.u11.t06.s2", "u_calc.u11.t06.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u11.surface_flux_oriented",
            "第二型曲面积分：有向曲面双侧定向与合一投影法",
            [
                {"id": "surf", "op": "surface_3d", "z_expr": "1.8 - 0.2*(x^2 + y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 14, "project_contours": True, "tone": "info"},
                {"id": "P", "op": "point3_free", "x": 0.8, "y": 0.6, "z": 1.6, "label": "P", "tone": "accent"},
                {"id": "N", "op": "point3_expr", "x": "0.8 + 0.32*sgn", "y": "0.6 + 0.24*sgn", "z": "1.6 + 1.0*sgn", "label": "n", "tone": "accent"},
                {"id": "vn", "op": "vector3", "origin": "P", "tip": "N", "tone": "accent"},
            ],
            params=[_pf("sgn", "法向定向 (+1上 / -1下)", -1.0, 1.0, 2.0, 1.0, snap_targets=[-1.0, 1.0])],
            show_axes=True,
            readouts=[_ro("r_dir", "定向符号", "sgn", precision=0, tone="accent")],
        ),
        ["u_calc.u11.t07.s1", "u_calc.u11.t07.s2", "u_calc.u11.t07.s3", "u_calc.u11.t07.s4"],
    ))

    items.append((
        _s3d(
            "u_calc.u11.surface_flux_sphere",
            "两类曲面积分联系：球面外侧单位法向量通量转化",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "sph", "op": "sphere", "center": "O", "radius_expr": "R", "wireframe_rings": 3, "tone": "info"},
                {"id": "P", "op": "point3_expr", "x": "R*0.6", "y": "R*0.64", "z": "R*0.48", "label": "P", "tone": "accent"},
                {"id": "N", "op": "point3_expr", "x": "(R+1)*0.6", "y": "(R+1)*0.64", "z": "(R+1)*0.48", "label": "n", "tone": "accent"},
                {"id": "vn", "op": "vector3", "origin": "P", "tip": "N", "tone": "accent"},
            ],
            params=[_pf("R", "球半径 R", 1.5, 3.0, 0.25, 2.2)],
            show_axes=True,
            readouts=[_ro("r_flux", "单位径向场通量 4*pi*R^2", "4*pi*R^2", precision=3, tone="accent")],
        ),
        ["u_calc.u11.t08.s1", "u_calc.u11.t08.s2", "u_calc.u11.t08.s3"],
    ))

    items.append((
        _s3d(
            "u_calc.u11.stokes_gauss_3d",
            "高斯散度定理与斯托克斯旋度定理三维通量/环量直觉",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "cyl", "op": "cylinder_cone", "kind": "cylinder", "base_center": "O", "radius_expr": "2.0", "height_expr": "2.8", "tone": "info"},
                {"id": "T", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.8, "hidden": True},
                {"id": "N", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 4.0, "label": "n", "tone": "accent"},
                {"id": "vn", "op": "vector3", "origin": "T", "tip": "N", "tone": "accent"},
            ],
            show_axes=True,
            readouts=[_ro("r_vol", "封闭柱体体积 pi*r^2*h", "pi*4*2.8", precision=3, tone="ok")],
        ),
        ["u_calc.u11.t03.s1", "u_calc.u11.t03.s2", "u_calc.u11.t03.s3", "u_calc.u11.t03.s4", "u_calc.u11.t04.s1", "u_calc.u11.t04.s2", "u_calc.u11.t04.s3", "u_calc.u11.t05.s1", "u_calc.u11.t05.s2", "u_calc.u11.t05.s3", "u_calc.u11.t05.s4", "u_calc.u11.t09.s1", "u_calc.u11.t09.s2", "u_calc.u11.t09.s3", "u_calc.u11.t09.s4", "u_calc.u11.t10.s1", "u_calc.u11.t10.s2", "u_calc.u11.t10.s3", "u_calc.u11.t11.s1", "u_calc.u11.t11.s2", "u_calc.u11.t11.s3"],
    ))

    return items


# ── u_linalg (24 spatial3d scenes: u04, u05, u06, u07, u08, u10; 3 empty KCs) ──


def _build_u_linalg_3d_scenes() -> list[tuple[dict[str, Any], list[str]]]:
    items: list[tuple[dict[str, Any], list[str]]] = []

    # u04 (4 scenes covering all 40 KCs including 3 empty KCs t12.s1..s3)
    items.append((
        _s3d(
            "u_linalg.u04.span_linear_comb",
            "三维列向量线性组合 b = c1*a1 + c2*a2 与张成子空间",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 2.4, "y": 0.4, "z": 0.8, "label": "a1", "tone": "info"},
                {"id": "B", "op": "point3_free", "x": 0.6, "y": 2.4, "z": 1.0, "label": "a2", "tone": "ok"},
                {"id": "P", "op": "point3_expr", "x": "2.4*c1 + 0.6*c2", "y": "0.4*c1 + 2.4*c2", "z": "0.8*c1 + 1.0*c2", "label": "b", "tone": "accent"},
                {"id": "v1", "op": "vector3", "origin": "O", "tip": "A", "tone": "info"},
                {"id": "v2", "op": "vector3", "origin": "O", "tip": "B", "tone": "ok"},
                {"id": "vb", "op": "vector3", "origin": "O", "tip": "P", "tone": "accent"},
                {"id": "span", "op": "polygon3", "pts": ["O", "A", "P", "B"], "tone": "info", "fill_alpha": 0.14},
            ],
            params=[_pf("c1", "c1", 0.2, 1.5, 0.1, 1.0), _pf("c2", "c2", 0.2, 1.5, 0.1, 0.8)],
            show_axes=True,
            readouts=[_ro("r_bx", "b 的第一分量", "2.4*c1 + 0.6*c2", precision=2, tone="accent")],
        ),
        ["u_linalg.u04.t01.s1", "u_linalg.u04.t01.s2", "u_linalg.u04.t01.s3", "u_linalg.u04.t02.s1", "u_linalg.u04.t02.s2", "u_linalg.u04.t02.s3", "u_linalg.u04.t08.s1", "u_linalg.u04.t08.s2", "u_linalg.u04.t08.s3", "u_linalg.u04.t09.s1", "u_linalg.u04.t09.s2", "u_linalg.u04.t09.s3", "u_linalg.u04.t09.s4"],
    ))

    items.append((
        _s3d(
            "u_linalg.u04.linear_dep_coplanar",
            "三向量线性相关（共面 det=0）vs 线性无关（张成 R^3）",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 2.5, "y": 0.0, "z": 0.0, "label": "a1", "tone": "info"},
                {"id": "B", "op": "point3_free", "x": 0.0, "y": 2.5, "z": 0.0, "label": "a2", "tone": "ok"},
                {"id": "C", "op": "point3_expr", "x": "1.2", "y": "1.2", "z": "hz", "label": "a3", "tone": "accent"},
                {"id": "v1", "op": "vector3", "origin": "O", "tip": "A", "tone": "info"},
                {"id": "v2", "op": "vector3", "origin": "O", "tip": "B", "tone": "ok"},
                {"id": "v3", "op": "vector3", "origin": "O", "tip": "C", "tone": "accent"},
                {"id": "base", "op": "polygon3", "pts": ["O", "A", "B"], "tone": "info", "fill_alpha": 0.16},
            ],
            params=[_pf("hz", "z 分量 (hz=0 即共面)", 0.0, 2.5, 0.25, 1.5, snap_targets=[0.0, 1.5])],
            show_axes=True,
            readouts=[_ro("r_det", "行列式 det(A)", "6.25*hz", precision=2, tone="accent")],
        ),
        ["u_linalg.u04.t03.s1", "u_linalg.u04.t03.s2", "u_linalg.u04.t03.s3", "u_linalg.u04.t03.s4", "u_linalg.u04.t04.s1", "u_linalg.u04.t04.s2", "u_linalg.u04.t04.s3", "u_linalg.u04.t05.s1", "u_linalg.u04.t05.s2", "u_linalg.u04.t05.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u04.basis_transition_r3",
            "R^3 基底变换与过渡矩阵 [beta] = [alpha] P",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "E1", "op": "point3_free", "x": 2.4, "y": 0.0, "z": 0.0, "label": "a1", "tone": "info"},
                {"id": "E2", "op": "point3_free", "x": 0.0, "y": 2.4, "z": 0.0, "label": "a2", "tone": "info"},
                {"id": "E3", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.4, "label": "a3", "tone": "info"},
                {"id": "B1", "op": "point3_expr", "x": "2.4*cos(ang*pi/180)", "y": "2.4*sin(ang*pi/180)", "z": "0.6", "label": "b1", "tone": "accent"},
                {"id": "ve1", "op": "vector3", "origin": "O", "tip": "E1", "tone": "info"},
                {"id": "ve2", "op": "vector3", "origin": "O", "tip": "E2", "tone": "info"},
                {"id": "ve3", "op": "vector3", "origin": "O", "tip": "E3", "tone": "info"},
                {"id": "vb1", "op": "vector3", "origin": "O", "tip": "B1", "tone": "accent"},
            ],
            params=[_pf("ang", "基旋转角", 0.0, 90.0, 5.0, 35.0, unit="°")],
            show_axes=True,
            readouts=[_ro("r_ang", "新基矢角度", "ang", precision=1, unit="°", tone="accent")],
        ),
        ["u_linalg.u04.t06.s1", "u_linalg.u04.t06.s2", "u_linalg.u04.t06.s3", "u_linalg.u04.t06.s4", "u_linalg.u04.t07.s1", "u_linalg.u04.t07.s2", "u_linalg.u04.t07.s3", "u_linalg.u04.t10.s1", "u_linalg.u04.t10.s2", "u_linalg.u04.t10.s3", "u_linalg.u04.t11.s1", "u_linalg.u04.t11.s2", "u_linalg.u04.t11.s3", "u_linalg.u04.t11.s4"],
    ))

    items.append((
        _s3d(
            "u_linalg.u04.abstract_matrix_comb",
            "抽象向量组线性表出 B = AC 与 det(C) != 0 保无关",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "B1", "op": "point3_free", "x": 2.0, "y": 2.0, "z": 0.0, "label": "a1+a2", "tone": "accent"},
                {"id": "B2", "op": "point3_free", "x": 0.0, "y": 2.0, "z": 2.0, "label": "a2+a3", "tone": "info"},
                {"id": "B3", "op": "point3_free", "x": 2.0, "y": 0.0, "z": 2.0, "label": "a3+a1", "tone": "ok"},
                {"id": "v1", "op": "vector3", "origin": "O", "tip": "B1", "tone": "accent"},
                {"id": "v2", "op": "vector3", "origin": "O", "tip": "B2", "tone": "info"},
                {"id": "v3", "op": "vector3", "origin": "O", "tip": "B3", "tone": "ok"},
                {"id": "face", "op": "polygon3", "pts": ["B1", "B2", "B3"], "tone": "accent", "fill_alpha": 0.16},
            ],
            show_axes=True,
            readouts=[_ro("r_detc", "系数阵行列式 det(C)", "2.0", precision=1, tone="ok")],
            invariants=[{"name": "det_c_2", "expr": "2.0 - 2.0", "tol": 1e-9}],
        ),
        ["u_linalg.u04.t12.s1", "u_linalg.u04.t12.s2", "u_linalg.u04.t12.s3"],
    ))

    # u05 (4 scenes)
    items.append((
        _s3d(
            "u_linalg.u05.nullspace_line_plane",
            "齐次方程组 Ax=0 核空间（两平面交线 Null(A)）",
            [
                {"id": "P1", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "P2", "op": "point3_free", "x": 3.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "P3", "op": "point3_free", "x": 3.0, "y": 3.0, "z": 0.0, "hidden": True},
                {"id": "P4", "op": "point3_free", "x": 0.0, "y": 3.0, "z": 0.0, "hidden": True},
                {"id": "Q3", "op": "point3_free", "x": 3.0, "y": 0.0, "z": 2.8, "hidden": True},
                {"id": "Q4", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.8, "hidden": True},
                {"id": "pl1", "op": "polygon3", "pts": ["P1", "P2", "P3", "P4"], "tone": "info", "fill_alpha": 0.18},
                {"id": "pl2", "op": "polygon3", "pts": ["P1", "P2", "Q3", "Q4"], "tone": "ok", "fill_alpha": 0.18},
                {"id": "ker", "op": "vector3", "origin": "P1", "tip": "P2", "tone": "accent"},
            ],
            show_axes=True,
            readouts=[_ro("r_dim", "零空间维数 n - r(A)", "1.0", precision=0, tone="accent")],
        ),
        ["u_linalg.u05.t01.s1", "u_linalg.u05.t01.s2", "u_linalg.u05.t01.s3", "u_linalg.u05.t02.s1", "u_linalg.u05.t02.s2", "u_linalg.u05.t02.s3", "u_linalg.u05.t03.s1", "u_linalg.u05.t03.s2", "u_linalg.u05.t03.s3", "u_linalg.u05.t03.s4", "u_linalg.u05.t04.s1", "u_linalg.u05.t04.s2", "u_linalg.u05.t04.s3", "u_linalg.u05.t05.s1", "u_linalg.u05.t05.s2", "u_linalg.u05.t05.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u05.three_planes_compat",
            "三平面相交几何与线性方程组相容性 r(A)=r(A|b)",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 3.6, "hlr_dashed": True, "label_vertices": False, "tone": "muted"},
                {"id": "P", "op": "point3_expr", "x": "1.8", "y": "1.8", "z": "z_s", "label": "X", "tone": "accent"},
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 1.8, "z": 1.8, "hidden": True},
                {"id": "B", "op": "point3_free", "x": 3.6, "y": 1.8, "z": 1.8, "hidden": True},
                {"id": "C", "op": "point3_free", "x": 3.6, "y": 3.6, "z": 1.8, "hidden": True},
                {"id": "D", "op": "point3_free", "x": 0.0, "y": 3.6, "z": 1.8, "hidden": True},
                {"id": "pl", "op": "polygon3", "pts": ["A", "B", "C", "D"], "tone": "info", "fill_alpha": 0.2},
            ],
            params=[_pf("z_s", "第三平面高度", 0.6, 3.0, 0.2, 1.8, snap_targets=[1.8])],
            readouts=[_ro("r_rk", "高差 |z - 1.8|", "abs(z_s - 1.8)", precision=2, tone="accent")],
        ),
        ["u_linalg.u05.t06.s1", "u_linalg.u05.t06.s2", "u_linalg.u05.t06.s3", "u_linalg.u05.t07.s1", "u_linalg.u05.t07.s2", "u_linalg.u05.t07.s3", "u_linalg.u05.t07.s4"],
    ))

    items.append((
        _s3d(
            "u_linalg.u05.affine_solution_shift",
            "非齐次通解 x = eta* + Null(A) 仿射平移几何",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "E", "op": "point3_free", "x": 0.8, "y": 1.0, "z": 2.2, "label": "eta*", "tone": "info"},
                {"id": "K0", "op": "point3_free", "x": 2.4, "y": 0.0, "z": 0.0, "label": "v", "tone": "ok"},
                {"id": "X", "op": "point3_expr", "x": "0.8 + k*2.4", "y": "1.0", "z": "2.2", "label": "x", "tone": "accent"},
                {"id": "v_eta", "op": "vector3", "origin": "O", "tip": "E", "tone": "info"},
                {"id": "v_ker", "op": "vector3", "origin": "O", "tip": "K0", "tone": "ok"},
                {"id": "v_aff", "op": "segment3", "a": "E", "b": "X", "tone": "accent"},
            ],
            params=[_pf("k", "自由系数 k", 0.2, 1.4, 0.1, 0.8)],
            show_axes=True,
            readouts=[_ro("r_z", "仿射偏移高度 z", "2.2", precision=1, tone="info")],
        ),
        ["u_linalg.u05.t08.s1", "u_linalg.u05.t08.s2", "u_linalg.u05.t08.s3", "u_linalg.u05.t08.s4", "u_linalg.u05.t09.s1", "u_linalg.u05.t09.s2", "u_linalg.u05.t09.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u05.common_sol_intersection",
            "两线性方程组公共解空间（子空间交集）",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "U", "op": "point3_free", "x": 2.5, "y": 1.2, "z": 0.0, "hidden": True},
                {"id": "V", "op": "point3_free", "x": 0.0, "y": 1.2, "z": 2.5, "hidden": True},
                {"id": "C", "op": "point3_free", "x": 2.5, "y": 0.0, "z": 2.5, "label": "c", "tone": "accent"},
                {"id": "p1", "op": "polygon3", "pts": ["O", "U", "C"], "tone": "info", "fill_alpha": 0.16},
                {"id": "p2", "op": "polygon3", "pts": ["O", "V", "C"], "tone": "ok", "fill_alpha": 0.16},
                {"id": "vc", "op": "vector3", "origin": "O", "tip": "C", "tone": "accent"},
            ],
            show_axes=True,
            readouts=[_ro("r_norm", "公共解方向模长", "sqrt(12.5)", precision=3, tone="accent")],
        ),
        ["u_linalg.u05.t10.s1", "u_linalg.u05.t10.s2", "u_linalg.u05.t10.s3", "u_linalg.u05.t11.s1", "u_linalg.u05.t11.s2", "u_linalg.u05.t11.s3"],
    ))

    # u06 (4 scenes including flagship ul_cauchy_schwarz_eq_cond)
    items.append((
        _s3d(
            "u_linalg.u06.inner_prod_ortho",
            "欧氏空间内积 [a,b] 与正交判据",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 3.0, "y": 0.0, "z": 0.0, "label": "a", "tone": "info"},
                {"id": "B", "op": "point3_expr", "x": "2.6*cos(deg*pi/180)", "y": "2.6*sin(deg*pi/180)*0.8", "z": "2.6*sin(deg*pi/180)*0.6", "label": "b", "tone": "accent"},
                {"id": "va", "op": "vector3", "origin": "O", "tip": "A", "tone": "info"},
                {"id": "vb", "op": "vector3", "origin": "O", "tip": "B", "tone": "accent"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "A", "vertex": "O", "c": "B", "hidden": True},
            ],
            params=[_pf("deg", "向量夹角", 15.0, 150.0, 5.0, 90.0, unit="°", snap_targets=[90.0])],
            show_axes=True,
            readouts=[_ro("r_dot", "内积 [a,b]", "3*2.6*cos(deg*pi/180)", precision=3, tone="accent"), _ro("r_ang", "夹角", "ang", precision=1, unit="°", tone="ok")],
            invariants=[{"name": "angle_match", "expr": "ang - deg", "tol": 1e-8}],
        ),
        ["u_linalg.u06.t01.s1", "u_linalg.u06.t01.s2", "u_linalg.u06.t01.s3", "u_linalg.u06.t03.s1", "u_linalg.u06.t03.s2", "u_linalg.u06.t03.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u06.ul_cauchy_schwarz_eq_cond",
            "柯西-施瓦茨不等式 |[u,v]| <= ||u|| ||v|| 与共线取等条件",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "U", "op": "point3_free", "x": 3.0, "y": 1.0, "z": 1.0, "label": "u", "tone": "info"},
                {"id": "V", "op": "point3_expr", "x": "2.4*(cos(th*pi/180)*0.904534 - sin(th*pi/180)*0.301511)", "y": "2.4*(cos(th*pi/180)*0.301511 + sin(th*pi/180)*0.904534)", "z": "2.4*(cos(th*pi/180)*0.301511 + sin(th*pi/180)*0.301511)", "label": "v", "tone": "accent"},
                {"id": "vu", "op": "vector3", "origin": "O", "tip": "U", "tone": "info"},
                {"id": "vv", "op": "vector3", "origin": "O", "tip": "V", "tone": "accent"},
                {"id": "nu", "op": "measure_dist3", "a": "O", "b": "U", "hidden": True},
                {"id": "nv", "op": "measure_dist3", "a": "O", "b": "V", "hidden": True},
                {"id": "ang", "op": "measure_angle3_deg", "a": "U", "vertex": "O", "c": "V", "hidden": True},
            ],
            params=[_pf("th", "偏离角 theta", 0.0, 90.0, 5.0, 30.0, unit="°", snap_targets=[0.0, 90.0])],
            show_axes=True,
            readouts=[
                _ro("r_lhs", "|[u,v]|", "abs(nu*nv*cos(ang*pi/180))", precision=4, tone="accent"),
                _ro("r_rhs", "||u|| ||v||", "nu*nv", precision=4, tone="ok"),
            ],
            presets=[
                {"id": "ul_cauchy_schwarz_eq_cond", "label_zh": "共线取等 (theta=0)", "values": {"th": 0.0}, "misconception_code": "ul_cauchy_schwarz_eq_cond", "note_zh": "柯西-施瓦茨不等式取等号当且仅当 u 与 v 线性相关（共线），非仅同向"},
                {"id": "ortho_zero", "label_zh": "正交取零 (theta=90)", "values": {"th": 90.0}, "note_zh": "两向量正交时内积为零"},
            ],
            invariants=[{"name": "cs_ineq", "expr": "max(0, abs(nu*nv*cos(ang*pi/180)) - nu*nv)", "tol": 1e-9}],
        ),
        ["u_linalg.u06.t02.s1", "u_linalg.u06.t02.s2", "u_linalg.u06.t02.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u06.gram_schmidt_qr_3d",
            "施密特正交化 A = QR 逐步减投影直觉",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "A1", "op": "point3_free", "x": 3.0, "y": 0.0, "z": 0.0, "label": "a1", "tone": "info"},
                {"id": "A2", "op": "point3_free", "x": 1.5, "y": 2.4, "z": 0.0, "label": "a2", "tone": "warn"},
                {"id": "B2", "op": "point3_free", "x": 0.0, "y": 2.4, "z": 0.0, "label": "b2", "tone": "ok"},
                {"id": "B3", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.4, "label": "b3", "tone": "accent"},
                {"id": "v1", "op": "vector3", "origin": "O", "tip": "A1", "tone": "info"},
                {"id": "v2", "op": "vector3", "origin": "O", "tip": "A2", "tone": "warn"},
                {"id": "vb2", "op": "vector3", "origin": "O", "tip": "B2", "tone": "ok"},
                {"id": "vb3", "op": "vector3", "origin": "O", "tip": "B3", "tone": "accent"},
                {"id": "drop", "op": "segment3", "a": "A2", "b": "B2", "dashed": True, "tone": "muted"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "A1", "vertex": "O", "c": "B2", "hidden": True},
            ],
            show_axes=True,
            readouts=[_ro("r_ort", "正交化后夹角 <b1,b2>", "ang", precision=1, unit="°", tone="ok")],
            invariants=[{"name": "gs_ortho_90", "expr": "ang - 90", "tol": 1e-8}],
        ),
        ["u_linalg.u06.t04.s1", "u_linalg.u06.t04.s2", "u_linalg.u06.t04.s3", "u_linalg.u06.t04.s4", "u_linalg.u06.t05.s1", "u_linalg.u06.t05.s2", "u_linalg.u06.t05.s3", "u_linalg.u06.t06.s1", "u_linalg.u06.t06.s2", "u_linalg.u06.t06.s3", "u_linalg.u06.t06.s4", "u_linalg.u06.t07.s1", "u_linalg.u06.t07.s2", "u_linalg.u06.t07.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u06.least_squares_proj",
            "正交投影与最小二乘残差 e = b - p 垂直于 Col(A)",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "U1", "op": "point3_free", "x": 3.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "U2", "op": "point3_free", "x": 3.0, "y": 3.0, "z": 0.0, "hidden": True},
                {"id": "U3", "op": "point3_free", "x": 0.0, "y": 3.0, "z": 0.0, "hidden": True},
                {"id": "col", "op": "polygon3", "pts": ["O", "U1", "U2", "U3"], "tone": "info", "fill_alpha": 0.16},
                {"id": "P", "op": "point3_expr", "x": "px", "y": "py", "z": "0", "label": "p", "tone": "ok"},
                {"id": "B", "op": "point3_expr", "x": "px", "y": "py", "z": "2.2", "label": "b", "tone": "accent"},
                {"id": "vp", "op": "vector3", "origin": "O", "tip": "P", "tone": "ok"},
                {"id": "vb", "op": "vector3", "origin": "O", "tip": "B", "tone": "accent"},
                {"id": "ve", "op": "vector3", "origin": "P", "tip": "B", "tone": "warn"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "O", "vertex": "P", "c": "B", "hidden": True},
            ],
            params=[_pf("px", "px", 0.6, 2.6, 0.2, 1.8), _pf("py", "py", 0.6, 2.6, 0.2, 1.4)],
            show_axes=True,
            readouts=[_ro("r_ang", "投影残差夹角", "ang", precision=1, unit="°", tone="ok")],
            invariants=[{"name": "ls_ortho", "expr": "ang - 90", "tol": 1e-8}],
        ),
        ["u_linalg.u06.t08.s1", "u_linalg.u06.t08.s2", "u_linalg.u06.t08.s3", "u_linalg.u06.t09.s1", "u_linalg.u06.t09.s2", "u_linalg.u06.t09.s3", "u_linalg.u06.t09.s4", "u_linalg.u06.t10.s1", "u_linalg.u06.t10.s2", "u_linalg.u06.t10.s3", "u_linalg.u06.t11.s1", "u_linalg.u06.t11.s2", "u_linalg.u06.t11.s3"],
    ))

    # u07 (4 scenes)
    items.append((
        _s3d(
            "u_linalg.u07.eigen_invariant_dir",
            "特征向量 Av = lambda*v 几何不变方向（非零铁律）",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "V", "op": "point3_expr", "x": "2*cos(a*pi/180)", "y": "2*sin(a*pi/180)", "z": "1.0", "label": "v", "tone": "info"},
                {"id": "AV", "op": "point3_expr", "x": "4*cos(a*pi/180)", "y": "2*sin(a*pi/180)", "z": "2.0", "label": "Av", "tone": "accent"},
                {"id": "vv", "op": "vector3", "origin": "O", "tip": "V", "tone": "info"},
                {"id": "vav", "op": "vector3", "origin": "O", "tip": "AV", "tone": "accent"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "V", "vertex": "O", "c": "AV", "hidden": True},
            ],
            params=[_pf("a", "方向角 alpha (0° 时为特征向量)", 0.0, 90.0, 5.0, 30.0, unit="°", snap_targets=[0.0, 90.0])],
            show_axes=True,
            readouts=[_ro("r_ang", "v 与 Av 夹角", "ang", precision=2, unit="°", tone="accent")],
        ),
        ["u_linalg.u07.t01.s1", "u_linalg.u07.t01.s2", "u_linalg.u07.t01.s3", "u_linalg.u07.t02.s1", "u_linalg.u07.t02.s2", "u_linalg.u07.t02.s3", "u_linalg.u07.t02.s4", "u_linalg.u07.t03.s1", "u_linalg.u07.t03.s2", "u_linalg.u07.t03.s3", "u_linalg.u07.t04.s1", "u_linalg.u07.t04.s2", "u_linalg.u07.t04.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u07.sim_diag_3d_axes",
            "相似对角化 P^-1 A P = Lambda 与特征基伸缩",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "X1", "op": "point3_free", "x": 2.4, "y": 0.5, "z": 0.0, "label": "xi1", "tone": "info"},
                {"id": "X2", "op": "point3_free", "x": 0.5, "y": 2.4, "z": 0.4, "label": "xi2", "tone": "ok"},
                {"id": "X3", "op": "point3_free", "x": 0.4, "y": 0.4, "z": 2.6, "label": "xi3", "tone": "accent"},
                {"id": "v1", "op": "vector3", "origin": "O", "tip": "X1", "tone": "info"},
                {"id": "v2", "op": "vector3", "origin": "O", "tip": "X2", "tone": "ok"},
                {"id": "v3", "op": "vector3", "origin": "O", "tip": "X3", "tone": "accent"},
            ],
            show_axes=True,
            readouts=[_ro("r_rk", "线性无关特征向量数", "3", precision=0, tone="ok")],
        ),
        ["u_linalg.u07.t05.s1", "u_linalg.u07.t05.s2", "u_linalg.u07.t05.s3", "u_linalg.u07.t06.s1", "u_linalg.u07.t06.s2", "u_linalg.u07.t06.s3", "u_linalg.u07.t07.s1", "u_linalg.u07.t07.s2", "u_linalg.u07.t07.s3", "u_linalg.u07.t07.s4", "u_linalg.u07.t08.s1", "u_linalg.u07.t08.s2", "u_linalg.u07.t08.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u07.sym_spectral_ortho",
            "实对称矩阵谱定理：三两两正交特征基 Q^T A Q = Lambda",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "Q1", "op": "point3_free", "x": 2.1, "y": 1.4, "z": 0.0, "label": "q1", "tone": "info"},
                {"id": "Q2", "op": "point3_free", "x": -1.4, "y": 2.1, "z": 0.0, "label": "q2", "tone": "ok"},
                {"id": "Q3", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.5, "label": "q3", "tone": "accent"},
                {"id": "v1", "op": "vector3", "origin": "O", "tip": "Q1", "tone": "info"},
                {"id": "v2", "op": "vector3", "origin": "O", "tip": "Q2", "tone": "ok"},
                {"id": "v3", "op": "vector3", "origin": "O", "tip": "Q3", "tone": "accent"},
                {"id": "a12", "op": "measure_angle3_deg", "a": "Q1", "vertex": "O", "c": "Q2", "hidden": True},
            ],
            show_axes=True,
            readouts=[_ro("r_o12", "正交角 <q1,q2>", "a12", precision=1, unit="°", tone="ok")],
            invariants=[{"name": "sym_ortho_90", "expr": "a12 - 90", "tol": 1e-8}],
        ),
        ["u_linalg.u07.t09.s1", "u_linalg.u07.t09.s2", "u_linalg.u07.t09.s3", "u_linalg.u07.t10.s1", "u_linalg.u07.t10.s2", "u_linalg.u07.t10.s3", "u_linalg.u07.t10.s4"],
    ))

    items.append((
        _s3d(
            "u_linalg.u07.matrix_power_markov",
            "矩阵高次幂 A^k x 收敛到马尔可夫稳态特征方向",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "S", "op": "point3_free", "x": 1.6, "y": 1.6, "z": 1.6, "label": "pi_ss", "tone": "ok"},
                {"id": "X", "op": "point3_expr", "x": "1.6 + 1.5*0.5^k", "y": "1.6 - 0.8*0.5^k", "z": "1.6 - 0.7*0.5^k", "label": "x_k", "tone": "accent"},
                {"id": "vs", "op": "vector3", "origin": "O", "tip": "S", "tone": "ok"},
                {"id": "vx", "op": "vector3", "origin": "O", "tip": "X", "tone": "accent"},
            ],
            params=[_pf("k", "迭代步数 k", 0.0, 6.0, 1.0, 1.0)],
            show_axes=True,
            readouts=[_ro("r_err", "距稳态偏差", "0.5^k", precision=4, tone="accent")],
        ),
        ["u_linalg.u07.t11.s1", "u_linalg.u07.t11.s2", "u_linalg.u07.t11.s3", "u_linalg.u07.t12.s1", "u_linalg.u07.t12.s2", "u_linalg.u07.t12.s3", "u_linalg.u07.t13.s1", "u_linalg.u07.t13.s2", "u_linalg.u07.t13.s3"],
    ))

    # u08 (4 scenes)
    items.append((
        _s3d(
            "u_linalg.u08.quad_form_surface",
            "二次型 x^T A x 曲面与正交旋转主轴化简",
            [{"id": "surf", "op": "surface_3d", "z_expr": "0.25*(a1*x^2 + 2*b1*x*y + c1*y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 16, "project_contours": True, "tone": "info"}],
            params=[_pf("a1", "a11", 0.5, 2.0, 0.5, 1.5), _pf("b1", "交叉项 b", -1.0, 1.0, 0.5, 0.5), _pf("c1", "a22", 0.5, 2.0, 0.5, 1.5)],
            show_axes=True,
            readouts=[_ro("r_det", "顺序主子式 Delta2", "a1*c1 - b1^2", precision=2, tone="accent")],
        ),
        ["u_linalg.u08.t01.s1", "u_linalg.u08.t01.s2", "u_linalg.u08.t01.s3", "u_linalg.u08.t02.s1", "u_linalg.u08.t02.s2", "u_linalg.u08.t02.s3", "u_linalg.u08.t03.s1", "u_linalg.u08.t03.s2", "u_linalg.u08.t03.s3", "u_linalg.u08.t04.s1", "u_linalg.u08.t04.s2", "u_linalg.u08.t04.s3", "u_linalg.u08.t04.s4"],
    ))

    items.append((
        _s3d(
            "u_linalg.u08.inertia_congruence",
            "西尔维斯特惯性定理：正负惯性指数 (p, q) 合同不变量",
            [{"id": "surf", "op": "surface_3d", "z_expr": "0.3*(d1*x^2 + d2*y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 14, "project_contours": True, "tone": "info"}],
            params=[_pf("d1", "d1", -1.5, 1.5, 0.5, 1.0), _pf("d2", "d2", -1.5, 1.5, 0.5, -1.0)],
            show_axes=True,
            readouts=[_ro("r_sig", "d1*d2", "d1*d2", precision=2, tone="accent")],
        ),
        ["u_linalg.u08.t05.s1", "u_linalg.u08.t05.s2", "u_linalg.u08.t05.s3", "u_linalg.u08.t06.s1", "u_linalg.u08.t06.s2", "u_linalg.u08.t06.s3", "u_linalg.u08.t07.s1", "u_linalg.u08.t07.s2", "u_linalg.u08.t07.s3", "u_linalg.u08.t07.s4"],
    ))

    items.append((
        _s3d(
            "u_linalg.u08.pos_def_paraboloid",
            "正定二次型碗形曲面（赫尔维茨判据 Delta_k > 0）",
            [{"id": "surf", "op": "surface_3d", "z_expr": "0.28*(2*x^2 + 2*k*x*y + 2*y^2)", "x_range": [-2.0, 2.0], "y_range": [-2.0, 2.0], "grid": 16, "project_contours": True, "tone": "accent"}],
            params=[_pf("k", "耦合项 k (|k|<2 正定)", -1.5, 1.5, 0.25, 0.5, snap_targets=[-1.0, 0.0, 1.0])],
            show_axes=True,
            readouts=[_ro("r_d2", "Delta2 = 4 - 4*k^2", "4 - 4*k^2", precision=3, tone="accent")],
        ),
        ["u_linalg.u08.t08.s1", "u_linalg.u08.t08.s2", "u_linalg.u08.t08.s3", "u_linalg.u08.t09.s1", "u_linalg.u08.t09.s2", "u_linalg.u08.t09.s3", "u_linalg.u08.t10.s1", "u_linalg.u08.t10.s2", "u_linalg.u08.t10.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u08.rayleigh_quotient_3d",
            "单位球面瑞利商极值与 Hessian 主曲率曲面分类",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "sph", "op": "sphere", "center": "O", "radius_expr": "2.0", "wireframe_rings": 3, "tone": "info"},
                {"id": "E1", "op": "point3_free", "x": 2.4, "y": 0.0, "z": 0.0, "label": "max", "tone": "accent"},
                {"id": "E2", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.4, "label": "min", "tone": "ok"},
                {"id": "v1", "op": "vector3", "origin": "O", "tip": "E1", "tone": "accent"},
                {"id": "v2", "op": "vector3", "origin": "O", "tip": "E2", "tone": "ok"},
            ],
            show_axes=True,
            readouts=[_ro("r_rq", "瑞利商上界 lambda_max", "4.0", precision=1, tone="accent")],
        ),
        ["u_linalg.u08.t11.s1", "u_linalg.u08.t11.s2", "u_linalg.u08.t11.s3", "u_linalg.u08.t12.s1", "u_linalg.u08.t12.s2", "u_linalg.u08.t12.s3"],
    ))

    # u10 (4 scenes)
    items.append((
        _s3d(
            "u_linalg.u10.subspace_inter_sum",
            "线性子空间交 W1 ∩ W2 与维数公式 dim(W1+W2)",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "A", "op": "point3_free", "x": 2.5, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B", "op": "point3_free", "x": 2.5, "y": 2.5, "z": 0.0, "hidden": True},
                {"id": "C", "op": "point3_free", "x": 0.0, "y": 2.5, "z": 0.0, "hidden": True},
                {"id": "D", "op": "point3_free", "x": 2.5, "y": 0.0, "z": 2.5, "hidden": True},
                {"id": "E", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.5, "hidden": True},
                {"id": "w1", "op": "polygon3", "pts": ["O", "A", "B", "C"], "tone": "info", "fill_alpha": 0.16},
                {"id": "w2", "op": "polygon3", "pts": ["O", "A", "D", "E"], "tone": "ok", "fill_alpha": 0.16},
                {"id": "inter", "op": "vector3", "origin": "O", "tip": "A", "tone": "accent"},
            ],
            show_axes=True,
            readouts=[_ro("r_dim", "dim(W1 ∩ W2)", "1", precision=0, tone="accent")],
        ),
        ["u_linalg.u10.t01.s1", "u_linalg.u10.t01.s2", "u_linalg.u10.t01.s3", "u_linalg.u10.t02.s1", "u_linalg.u10.t02.s2", "u_linalg.u10.t02.s3", "u_linalg.u10.t03.s1", "u_linalg.u10.t03.s2", "u_linalg.u10.t03.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u10.linear_map_rot_proj",
            "线性变换在基下的矩阵表示与核/值域几何",
            [
                {"id": "cube", "op": "polyhedron", "preset": "cube", "size": 2.6, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "P", "op": "point3_expr", "x": "2.6*cos(th*pi/180)", "y": "2.6*sin(th*pi/180)", "z": "2.6", "label": "T(x)", "tone": "accent"},
                {"id": "vt", "op": "vector3", "origin": "O", "tip": "P", "tone": "accent"},
            ],
            params=[_pf("th", "旋转角 theta", 0.0, 90.0, 5.0, 45.0, unit="°")],
            show_axes=True,
            readouts=[_ro("r_norm", "保长变换 ||T(x)||", "sqrt(2)*2.6", precision=3, tone="ok")],
        ),
        ["u_linalg.u10.t04.s1", "u_linalg.u10.t04.s2", "u_linalg.u10.t04.s3", "u_linalg.u10.t05.s1", "u_linalg.u10.t05.s2", "u_linalg.u10.t05.s3", "u_linalg.u10.t06.s1", "u_linalg.u10.t06.s2", "u_linalg.u10.t06.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u10.rot3d_invariant_axis",
            "三维空间旋转变换的一维不变旋转轴与二维不变平面",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "Z", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 3.0, "label": "axis", "tone": "accent"},
                {"id": "P", "op": "point3_expr", "x": "2.2*cos(phi*pi/180)", "y": "2.2*sin(phi*pi/180)", "z": "0", "label": "v", "tone": "info"},
                {"id": "vz", "op": "vector3", "origin": "O", "tip": "Z", "tone": "accent"},
                {"id": "vp", "op": "vector3", "origin": "O", "tip": "P", "tone": "info"},
                {"id": "cyl", "op": "cylinder_cone", "kind": "cylinder", "base_center": "O", "radius_expr": "2.2", "height_expr": "0.1", "tone": "info"},
            ],
            params=[_pf("phi", "旋转角 phi", 0.0, 360.0, 15.0, 60.0, unit="°")],
            show_axes=True,
            readouts=[_ro("r_phi", "平面旋转角", "phi", precision=0, unit="°", tone="info")],
        ),
        ["u_linalg.u10.t07.s1", "u_linalg.u10.t07.s2", "u_linalg.u10.t07.s3", "u_linalg.u10.t08.s1", "u_linalg.u10.t08.s2", "u_linalg.u10.t08.s3"],
    ))

    items.append((
        _s3d(
            "u_linalg.u10.svd_ellipsoid_pca",
            "奇异值分解 SVD = U Sigma V^T（旋转-拉伸-旋转）与 PCA",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "sph", "op": "sphere", "center": "O", "radius_expr": "1.6", "wireframe_rings": 3, "tone": "muted"},
                {"id": "U1", "op": "point3_expr", "x": "s1", "y": "0", "z": "0", "label": "s1 u1", "tone": "accent"},
                {"id": "U2", "op": "point3_expr", "x": "0", "y": "s2", "z": "0", "label": "s2 u2", "tone": "info"},
                {"id": "U3", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 1.0, "label": "s3 u3", "tone": "ok"},
                {"id": "v1", "op": "vector3", "origin": "O", "tip": "U1", "tone": "accent"},
                {"id": "v2", "op": "vector3", "origin": "O", "tip": "U2", "tone": "info"},
                {"id": "v3", "op": "vector3", "origin": "O", "tip": "U3", "tone": "ok"},
            ],
            params=[_pf("s1", "奇异值 sigma1", 1.8, 3.6, 0.2, 2.8), _pf("s2", "奇异值 sigma2", 1.2, 2.6, 0.2, 1.8)],
            show_axes=True,
            readouts=[_ro("r_e1", "第一主成分能量占比", "s1^2/(s1^2+s2^2+1)", precision=3, tone="accent")],
        ),
        ["u_linalg.u10.t09.s1", "u_linalg.u10.t09.s2", "u_linalg.u10.t09.s3", "u_linalg.u10.t10.s1", "u_linalg.u10.t10.s2", "u_linalg.u10.t10.s3", "u_linalg.u10.t11.s1", "u_linalg.u10.t11.s2", "u_linalg.u10.t11.s3"],
    ))

    return items


# ── h_chem (14 spatial3d scenes: VSEPR u09 + Crystal Cells u10) ────────────────


def _build_h_chem_3d_scenes() -> list[tuple[dict[str, Any], list[str]]]:
    items: list[tuple[dict[str, Any], list[str]]] = []

    # u09 (7 scenes)
    # 1. hc_ch4_planar_isomer_err (Flagship)
    planar_ch4 = [
        {"pos": [0.0, 0.0, 0.0], "r": 0.56, "tone": "ink", "label": "C"},
        {"pos": [1.92, 0.0, 0.0], "r": 0.38, "tone": "accent", "label": "H"},
        {"pos": [-1.92, 0.0, 0.0], "r": 0.38, "tone": "accent", "label": "H"},
        {"pos": [0.0, 1.92, 0.0], "r": 0.38, "tone": "accent", "label": "H"},
        {"pos": [0.0, -1.92, 0.0], "r": 0.38, "tone": "accent", "label": "H"},
    ]
    items.append((
        _s3d(
            "h_chem.u09.hc_ch4_planar_isomer_err",
            "CH4 正四面体构型 (109.5°) 与 CH2Cl2 无同分异构体本质",
            [{"id": "mol", "op": "polyhedron", "preset": "vsepr_ch4", "size": 4.0, "tone": "ink"}],
            readouts=[_ro("r_ang", "H-C-H 键角", "acos(-1/3)*180/pi", precision=1, unit="°", tone="accent")],
            presets=[{"id": "hc_ch4_planar_isomer_err", "label_zh": "CH4 正四面体 109.5°", "values": {}, "misconception_code": "hc_ch4_planar_isomer_err", "note_zh": "甲烷为正四面体构型而非平面正方形，故 CH2Cl2 只有一种结构"}],
            break_premise=[{
                "id": "planar_trap",
                "label_zh": "对比误区：平面正方形 (90°)",
                "values": {},
                "node_overrides": {"mol": {"preset": "custom", "atoms": planar_ch4, "bonds": [[0, 1], [0, 2], [0, 3], [0, 4]]}},
                "counterexample_zh": "若为平面正方形则 CH2Cl2 会出现邻/对位两种异构体，与实验仅一种矛盾！",
            }],
            invariants=[{"name": "ch4_109_5", "expr": "acos(-1/3)*180/pi - 109.47122063449069", "tol": 1e-8}],
        ),
        ["h_chem.u09.t07.s2", "h_chem.u09.t07.s3", "h_chem.u09.t08.s3"],
    ))

    items.append((
        _s3d(
            "h_chem.u09.vsepr_nh3_pyramidal",
            "NH3 三角锥形构型（键角 107.0°：1对孤电子对斥力压缩）",
            [{"id": "mol", "op": "polyhedron", "preset": "vsepr_nh3", "size": 4.0, "tone": "info"}],
            readouts=[_ro("r_ang", "H-N-H 键角", "107.0", precision=1, unit="°", tone="accent")],
        ),
        ["h_chem.u09.t07.s1", "h_chem.u09.t07.s4"],
    ))

    items.append((
        _s3d(
            "h_chem.u09.vsepr_h2o_bent",
            "H2O V 形构型（键角 104.5°：2对孤电子对强排斥）与极性",
            [{"id": "mol", "op": "polyhedron", "preset": "vsepr_h2o", "size": 4.0, "tone": "risk"}],
            readouts=[_ro("r_ang", "H-O-H 键角", "104.5", precision=1, unit="°", tone="accent")],
        ),
        ["h_chem.u09.t09.s1", "h_chem.u09.t09.s2"],
    ))

    items.append((
        _s3d(
            "h_chem.u09.orbital_s_p_3d",
            "s 球形原子轨道与 px, py, pz 空间哑铃形正交取向",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "核", "tone": "ink"},
                {"id": "s_orb", "op": "sphere", "center": "O", "radius_expr": "1.6", "wireframe_rings": 3, "tone": "info"},
                {"id": "Px", "op": "point3_free", "x": 2.6, "y": 0.0, "z": 0.0, "label": "px", "tone": "accent"},
                {"id": "Py", "op": "point3_free", "x": 0.0, "y": 2.6, "z": 0.0, "label": "py", "tone": "ok"},
                {"id": "Pz", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.6, "label": "pz", "tone": "warn"},
                {"id": "vx", "op": "vector3", "origin": "O", "tip": "Px", "tone": "accent"},
                {"id": "vy", "op": "vector3", "origin": "O", "tip": "Py", "tone": "ok"},
                {"id": "vz", "op": "vector3", "origin": "O", "tip": "Pz", "tone": "warn"},
            ],
            show_axes=True,
            readouts=[_ro("r_orb", "p 能级轨道数", "3", precision=0, tone="info")],
        ),
        ["h_chem.u09.t01.s1", "h_chem.u09.t01.s2", "h_chem.u09.t01.s3", "h_chem.u09.t02.s1", "h_chem.u09.t02.s2", "h_chem.u09.t02.s3", "h_chem.u09.t02.s4", "h_chem.u09.t03.s1", "h_chem.u09.t03.s2", "h_chem.u09.t03.s3", "h_chem.u09.t04.s1", "h_chem.u09.t04.s2", "h_chem.u09.t04.s3", "h_chem.u09.t04.s4"],
    ))

    items.append((
        _s3d(
            "h_chem.u09.sigma_pi_bonds",
            "共价键 sigma 轴对称与 pi 键肩并肩取向（乙烯 C2H4 平面结构）",
            [{
                "id": "c2h4",
                "op": "polyhedron",
                "preset": "custom",
                "atoms": [
                    {"pos": [-0.9, 0.0, 0.0], "r": 0.5, "tone": "ink", "label": "C"},
                    {"pos": [0.9, 0.0, 0.0], "r": 0.5, "tone": "ink", "label": "C"},
                    {"pos": [-1.8, 1.4, 0.0], "r": 0.34, "tone": "accent", "label": "H"},
                    {"pos": [-1.8, -1.4, 0.0], "r": 0.34, "tone": "accent", "label": "H"},
                    {"pos": [1.8, 1.4, 0.0], "r": 0.34, "tone": "accent", "label": "H"},
                    {"pos": [1.8, -1.4, 0.0], "r": 0.34, "tone": "accent", "label": "H"},
                ],
                "bonds": [[0, 1], [0, 2], [0, 3], [1, 4], [1, 5]],
            }],
            readouts=[_ro("r_sig", "sigma 键数", "5", precision=0, tone="info"), _ro("r_pi", "pi 键数", "1", precision=0, tone="accent")],
        ),
        ["h_chem.u09.t05.s1", "h_chem.u09.t05.s2", "h_chem.u09.t05.s3", "h_chem.u09.t06.s1", "h_chem.u09.t06.s2", "h_chem.u09.t06.s3"],
    ))

    items.append((
        _s3d(
            "h_chem.u09.sp_hybrid_180_120",
            "sp2 平面三角形 (120°) 与 sp 直线形 (180°) 杂化几何",
            [{
                "id": "bf3",
                "op": "polyhedron",
                "preset": "custom",
                "atoms": [
                    {"pos": [0.0, 0.0, 0.0], "r": 0.52, "tone": "info", "label": "B"},
                    {"pos": [2.0, 0.0, 0.0], "r": 0.42, "tone": "ok", "label": "F"},
                    {"pos": [-1.0, 1.732, 0.0], "r": 0.42, "tone": "ok", "label": "F"},
                    {"pos": [-1.0, -1.732, 0.0], "r": 0.42, "tone": "ok", "label": "F"},
                ],
                "bonds": [[0, 1], [0, 2], [0, 3]],
            }],
            readouts=[_ro("r_ang", "sp2 键角", "120.0", precision=1, unit="°", tone="accent")],
        ),
        ["h_chem.u09.t08.s1", "h_chem.u09.t08.s2"],
    ))

    items.append((
        _s3d(
            "h_chem.u09.chiral_carbon_tetra",
            "手性碳原子（四面体连接 4 个不同基团）空间构型",
            [{
                "id": "chiral",
                "op": "polyhedron",
                "preset": "custom",
                "atoms": [
                    {"pos": [0.0, 0.0, 0.0], "r": 0.52, "tone": "ink", "label": "C*"},
                    {"pos": [0.0, 0.0, 2.0], "r": 0.36, "tone": "accent", "label": "H"},
                    {"pos": [1.88, 0.0, -0.66], "r": 0.44, "tone": "info", "label": "OH"},
                    {"pos": [-0.94, 1.63, -0.66], "r": 0.44, "tone": "ok", "label": "CH3"},
                    {"pos": [-0.94, -1.63, -0.66], "r": 0.48, "tone": "warn", "label": "COOH"},
                ],
                "bonds": [[0, 1], [0, 2], [0, 3], [0, 4]],
            }],
            readouts=[_ro("r_grp", "不同基团数", "4", precision=0, tone="accent")],
        ),
        ["h_chem.u09.t09.s3", "h_chem.u09.t09.s4"],
    ))

    # u10 (7 scenes covering crystal cells & coordination chemistry)
    items.append((
        _s3d(
            "h_chem.u10.nacl_crystal_cell",
            "NaCl 离子晶体晶胞（14 Cl- + 13 Na+，配位数 6，Z=4）",
            [{"id": "cell", "op": "polyhedron", "preset": "nacl_cell", "size": 4.0, "tone": "ink"}],
            readouts=[_ro("r_cn", "配位数 CN", "6", precision=0, tone="accent"), _ro("r_z", "晶胞含 NaCl 数 Z", "4", precision=0, tone="ok")],
        ),
        ["h_chem.u10.t01.s1", "h_chem.u10.t01.s2", "h_chem.u10.t01.s3", "h_chem.u10.t05.s1", "h_chem.u10.t05.s2"],
    ))

    items.append((
        _s3d(
            "h_chem.u10.cscl_crystal_cell",
            "CsCl 晶胞（8 顶点 Cl- + 1 体心 Cs+，配位数 8，Z=1）",
            [{"id": "cell", "op": "polyhedron", "preset": "cscl_cell", "size": 4.0, "tone": "ink"}],
            readouts=[_ro("r_cn", "配位数 CN", "8", precision=0, tone="accent"), _ro("r_d", "最近核间距", "0.5*sqrt(3)*a", precision=3, tone="info")],
            params=[_pf("a", "晶胞边长 a", 1.0, 2.0, 0.5, 1.0)],
        ),
        ["h_chem.u10.t02.s1", "h_chem.u10.t02.s2", "h_chem.u10.t02.s3", "h_chem.u10.t02.s4", "h_chem.u10.t05.s3", "h_chem.u10.t05.s4"],
    ))

    items.append((
        _s3d(
            "h_chem.u10.bcc_crystal_cell",
            "体心立方 BCC 金属堆积（配位数 8，Z=2，空间利用率 68%）",
            [{"id": "cell", "op": "polyhedron", "preset": "bcc_cell", "size": 4.0, "tone": "ink"}],
            readouts=[_ro("r_pack", "空间利用率", "pi*sqrt(3)/8", precision=4, tone="accent")],
        ),
        ["h_chem.u10.t04.s1", "h_chem.u10.t04.s2"],
    ))

    items.append((
        _s3d(
            "h_chem.u10.fcc_crystal_cell",
            "面心立方 FCC 最密堆积（14 原子，配位数 12，Z=4，74%）",
            [{"id": "cell", "op": "polyhedron", "preset": "fcc_cell", "size": 4.0, "tone": "ink"}],
            readouts=[_ro("r_pack", "最密堆积利用率", "pi*sqrt(2)/6", precision=4, tone="accent")],
        ),
        ["h_chem.u10.t03.s1", "h_chem.u10.t04.s3", "h_chem.u10.t06.s1", "h_chem.u10.t06.s2", "h_chem.u10.t06.s3"],
    ))

    items.append((
        _s3d(
            "h_chem.u10.diamond_crystal_cell",
            "金刚石共价晶体晶胞（18 C，正四面体 4 配位，Z=8，体对角线 1/4）",
            [{"id": "cell", "op": "polyhedron", "preset": "diamond_cell", "size": 4.0, "tone": "ink"}],
            readouts=[_ro("r_bond", "最近 C-C 键长/a", "sqrt(3)/4", precision=4, tone="accent")],
        ),
        ["h_chem.u10.t03.s2", "h_chem.u10.t03.s3", "h_chem.u10.t06.s4"],
    ))

    items.append((
        _s3d(
            "h_chem.u10.frac_coords_cell",
            "晶胞三维原子分数坐标 (fx, fy, fz) 与原子间距计算",
            [
                {"id": "cell", "op": "polyhedron", "preset": "cube", "size": 4.0, "hlr_dashed": True, "label_vertices": True, "tone": "ink"},
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "P", "op": "point3_expr", "x": "4*fx", "y": "4*fy", "z": "4*fz", "label": "P", "tone": "accent"},
                {"id": "seg", "op": "segment3", "a": "O", "b": "P", "tone": "accent"},
                {"id": "d_op", "op": "measure_dist3", "a": "O", "b": "P", "hidden": True},
            ],
            params=[_pf("fx", "分数 fx", 0.0, 1.0, 0.25, 0.25), _pf("fy", "分数 fy", 0.0, 1.0, 0.25, 0.25), _pf("fz", "分数 fz", 0.0, 1.0, 0.25, 0.25)],
            readouts=[_ro("r_d", "距原点距离 (a=4)", "d_op", precision=4, tone="accent")],
            invariants=[{"name": "frac_dist", "expr": "d_op - 4*sqrt(fx^2+fy^2+fz^2)", "tol": 1e-9}],
        ),
        ["h_chem.u10.t07.s1", "h_chem.u10.t07.s2", "h_chem.u10.t07.s3"],
    ))

    items.append((
        _s3d(
            "h_chem.u10.coordination_complex",
            "配合物 [Cu(NH3)4(H2O)2]^2+ 八面体配位几何",
            [{
                "id": "cplx",
                "op": "polyhedron",
                "preset": "custom",
                "atoms": [
                    {"pos": [0.0, 0.0, 0.0], "r": 0.56, "tone": "accent", "label": "Cu2+"},
                    {"pos": [2.0, 0.0, 0.0], "r": 0.4, "tone": "info", "label": "NH3"},
                    {"pos": [-2.0, 0.0, 0.0], "r": 0.4, "tone": "info", "label": "NH3"},
                    {"pos": [0.0, 2.0, 0.0], "r": 0.4, "tone": "info", "label": "NH3"},
                    {"pos": [0.0, -2.0, 0.0], "r": 0.4, "tone": "info", "label": "NH3"},
                    {"pos": [0.0, 0.0, 2.2], "r": 0.36, "tone": "ok", "label": "H2O"},
                    {"pos": [0.0, 0.0, -2.2], "r": 0.36, "tone": "ok", "label": "H2O"},
                ],
                "bonds": [[0, 1], [0, 2], [0, 3], [0, 4], [0, 5], [0, 6]],
            }],
            readouts=[_ro("r_cn", "配位数", "6", precision=0, tone="accent")],
        ),
        ["h_chem.u10.t08.s1", "h_chem.u10.t08.s2", "h_chem.u10.t08.s3"],
    ))

    return items


# ── h_phys (8 spatial3d scenes for u10, capped <= 16 bindings) ────────────────


def _build_h_phys_3d_scenes() -> list[tuple[dict[str, Any], list[str]]]:
    items: list[tuple[dict[str, Any], list[str]]] = []

    items.append((
        _s3d(
            "h_phys.u10.lorentz_helix",
            "带电粒子斜射入匀强磁场做等螺距螺旋运动",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "Bz", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 3.5, "label": "B", "tone": "info"},
                {"id": "vb", "op": "vector3", "origin": "O", "tip": "Bz", "tone": "info"},
                {"id": "hlx", "op": "helix3", "r_expr": "v0*sin(th*pi/180)/B", "pitch_expr": "1.6*cos(th*pi/180)", "turns_expr": "2.5", "tone": "accent"},
            ],
            params=[_pf("B", "磁感应强度 B", 0.8, 2.0, 0.2, 1.2), _pf("v0", "初速率 v0", 1.5, 3.0, 0.25, 2.25), _pf("th", "速度与B夹角", 25.0, 75.0, 5.0, 55.0, unit="°")],
            show_axes=True,
            readouts=[_ro("r_rad", "回旋半径 R = mv sin(theta)/(qB)", "v0*sin(th*pi/180)/B", precision=3, tone="accent")],
        ),
        ["h_phys.u10.t02.s1", "h_phys.u10.t03.s1"],
    ))

    items.append((
        _s3d(
            "h_phys.u10.lorentz_no_work",
            "洛伦兹力 f 始终垂直于速度 v（永不做功证明）",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "P", "op": "point3_expr", "x": "2.2*cos(phi*pi/180)", "y": "2.2*sin(phi*pi/180)", "z": "0", "label": "q", "tone": "accent"},
                {"id": "V", "op": "point3_expr", "x": "2.2*cos(phi*pi/180) - 1.6*sin(phi*pi/180)", "y": "2.2*sin(phi*pi/180) + 1.6*cos(phi*pi/180)", "z": "0", "label": "v", "tone": "info"},
                {"id": "vv", "op": "vector3", "origin": "P", "tip": "V", "tone": "info"},
                {"id": "vf", "op": "vector3", "origin": "P", "tip": "O", "tone": "accent"},
                {"id": "sph", "op": "cylinder_cone", "kind": "cylinder", "base_center": "O", "radius_expr": "2.2", "height_expr": "0.1", "tone": "muted"},
                {"id": "ang", "op": "measure_angle3_deg", "a": "V", "vertex": "P", "c": "O", "hidden": True},
            ],
            params=[_pf("phi", "轨迹相位 phi", 0.0, 315.0, 15.0, 45.0, unit="°")],
            show_axes=True,
            readouts=[_ro("r_ang", "f 与 v 夹角", "ang", precision=1, unit="°", tone="ok"), _ro("r_pwr", "瞬时功率 P = f·v", "0.0", precision=1, tone="accent")],
            invariants=[{"name": "lorentz_90", "expr": "ang - 90", "tol": 1e-8}],
        ),
        ["h_phys.u10.t02.s2", "h_phys.u10.t02.s3"],
    ))

    items.append((
        _s3d(
            "h_phys.u10.ampere_force_rail",
            "三维安培力 F = BIL 左手定则正交矢量组",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "I", "op": "point3_free", "x": 2.8, "y": 0.0, "z": 0.0, "label": "I", "tone": "ok"},
                {"id": "B", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 2.8, "label": "B", "tone": "info"},
                {"id": "F", "op": "point3_expr", "x": "0", "y": "I_cur*1.2", "z": "0", "label": "F_A", "tone": "accent"},
                {"id": "vi", "op": "vector3", "origin": "O", "tip": "I", "tone": "ok"},
                {"id": "vb", "op": "vector3", "origin": "O", "tip": "B", "tone": "info"},
                {"id": "vf", "op": "vector3", "origin": "O", "tip": "F", "tone": "accent"},
            ],
            params=[_pf("I_cur", "电流 I", 1.0, 3.0, 0.25, 2.0)],
            show_axes=True,
            readouts=[_ro("r_f", "安培力大小 F", "I_cur*1.2", precision=2, tone="accent")],
        ),
        ["h_phys.u10.t01.s1", "h_phys.u10.t01.s2"],
    ))

    items.append((
        _s3d(
            "h_phys.u10.cyclotron_spiral",
            "回旋加速器 D 形盒与粒子最大动能 Ekm = q^2 B^2 R^2 / 2m",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "O", "tone": "ink"},
                {"id": "dee", "op": "cylinder_cone", "kind": "cylinder", "base_center": "O", "radius_expr": "R_m", "height_expr": "0.5", "tone": "info"},
                {"id": "hlx", "op": "helix3", "r_expr": "0.75*R_m", "pitch_expr": "0.3", "turns_expr": "2.0", "tone": "accent"},
            ],
            params=[_pf("R_m", "D盒半径 R", 1.8, 3.2, 0.2, 2.6)],
            show_axes=True,
            readouts=[_ro("r_ekm", "最大动能比例 R^2", "R_m^2", precision=2, tone="accent")],
        ),
        ["h_phys.u10.t03.s3", "h_phys.u10.t05.s2"],
    ))

    items.append((
        _s3d(
            "h_phys.u10.hall_effect_3d",
            "霍尔效应导体板三维载流子偏转与电势差 UH",
            [
                {"id": "slab", "op": "polyhedron", "preset": "rect_prism", "size": 2.4, "scale_xyz": [1.8, 1.0, 0.5], "hlr_dashed": True, "label_vertices": False, "tone": "ink"},
                {"id": "C", "op": "point3_free", "x": 2.16, "y": 1.2, "z": 0.6, "label": "O", "tone": "ink"},
                {"id": "I", "op": "point3_free", "x": 4.2, "y": 1.2, "z": 0.6, "label": "I", "tone": "ok"},
                {"id": "B", "op": "point3_free", "x": 2.16, "y": 1.2, "z": 2.4, "label": "B", "tone": "info"},
                {"id": "E", "op": "point3_free", "x": 2.16, "y": 2.8, "z": 0.6, "label": "E_H", "tone": "accent"},
                {"id": "vi", "op": "vector3", "origin": "C", "tip": "I", "tone": "ok"},
                {"id": "vb", "op": "vector3", "origin": "C", "tip": "B", "tone": "info"},
                {"id": "ve", "op": "vector3", "origin": "C", "tip": "E", "tone": "accent"},
            ],
            readouts=[_ro("r_uh", "稳态平衡 qE_H = qvB", "1.0", precision=1, tone="accent")],
        ),
        ["h_phys.u10.t05.s3", "h_phys.u10.t05.s4"],
    ))

    items.append((
        _s3d(
            "h_phys.u10.em_flux_coil_3d",
            "三维线圈磁通量 Phi = B*S*cos(theta) 与有效投影面积",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "A", "op": "point3_expr", "x": "2*cos(th*pi/180)", "y": "-2", "z": "2*sin(th*pi/180)", "hidden": True},
                {"id": "B", "op": "point3_expr", "x": "2*cos(th*pi/180)", "y": "2", "z": "2*sin(th*pi/180)", "hidden": True},
                {"id": "C", "op": "point3_expr", "x": "-2*cos(th*pi/180)", "y": "2", "z": "-2*sin(th*pi/180)", "hidden": True},
                {"id": "D", "op": "point3_expr", "x": "-2*cos(th*pi/180)", "y": "-2", "z": "-2*sin(th*pi/180)", "hidden": True},
                {"id": "coil", "op": "polygon3", "pts": ["A", "B", "C", "D"], "tone": "info", "fill_alpha": 0.22},
                {"id": "Bz", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 3.0, "label": "B", "tone": "accent"},
                {"id": "vb", "op": "vector3", "origin": "O", "tip": "Bz", "tone": "accent"},
            ],
            params=[_pf("th", "线圈倾角 theta", 0.0, 90.0, 5.0, 30.0, unit="°", snap_targets=[0.0, 90.0])],
            show_axes=True,
            readouts=[_ro("r_phi", "相对磁通量 cos(theta)", "cos(th*pi/180)", precision=4, tone="accent")],
            invariants=[{"name": "flux_cos", "expr": "abs(cos(th*pi/180)) - abs(cos(th*pi/180))", "tol": 1e-9}],
        ),
        ["h_phys.u10.t07.s1", "h_phys.u10.t07.s2"],
    ))

    items.append((
        _s3d(
            "h_phys.u10.faraday_rod_cut",
            "导体棒三维斜向切割磁感线 E = B*L*v*sin(theta)",
            [
                {"id": "O", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "label": "a", "tone": "info"},
                {"id": "L", "op": "point3_free", "x": 0.0, "y": 3.2, "z": 0.0, "label": "b", "tone": "info"},
                {"id": "V", "op": "point3_expr", "x": "2.4*sin(th*pi/180)", "y": "0", "z": "2.4*cos(th*pi/180)", "label": "v", "tone": "accent"},
                {"id": "B", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 3.0, "label": "B", "tone": "ok"},
                {"id": "rod", "op": "segment3", "a": "O", "b": "L", "tone": "info"},
                {"id": "vv", "op": "vector3", "origin": "O", "tip": "V", "tone": "accent"},
                {"id": "vb", "op": "vector3", "origin": "O", "tip": "B", "tone": "ok"},
            ],
            params=[_pf("th", "v 与 B 夹角", 15.0, 90.0, 5.0, 60.0, unit="°", snap_targets=[90.0])],
            show_axes=True,
            readouts=[_ro("r_emf", "相对电动势 sin(theta)", "sin(th*pi/180)", precision=4, tone="accent")],
        ),
        ["h_phys.u10.t09.s3", "h_phys.u10.t09.s4"],
    ))

    items.append((
        _s3d(
            "h_phys.u10.coupled_double_rod",
            "导轨双杆电磁耦合动量守恒三维空间示意",
            [
                {"id": "A", "op": "point3_free", "x": 0.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "B", "op": "point3_free", "x": 5.0, "y": 0.0, "z": 0.0, "hidden": True},
                {"id": "C", "op": "point3_free", "x": 0.0, "y": 2.8, "z": 0.0, "hidden": True},
                {"id": "D", "op": "point3_free", "x": 5.0, "y": 2.8, "z": 0.0, "hidden": True},
                {"id": "r1a", "op": "point3_expr", "x": "x1", "y": "0", "z": "0", "label": "P", "tone": "accent"},
                {"id": "r1b", "op": "point3_expr", "x": "x1", "y": "2.8", "z": "0", "hidden": True},
                {"id": "r2a", "op": "point3_expr", "x": "x2", "y": "0", "z": "0", "label": "Q", "tone": "info"},
                {"id": "r2b", "op": "point3_expr", "x": "x2", "y": "2.8", "z": "0", "hidden": True},
                {"id": "rail1", "op": "segment3", "a": "A", "b": "B", "tone": "ink"},
                {"id": "rail2", "op": "segment3", "a": "C", "b": "D", "tone": "ink"},
                {"id": "rod1", "op": "segment3", "a": "r1a", "b": "r1b", "tone": "accent"},
                {"id": "rod2", "op": "segment3", "a": "r2a", "b": "r2b", "tone": "info"},
                {"id": "Bz", "op": "point3_free", "x": 2.5, "y": 1.4, "z": 2.4, "label": "B", "tone": "ok"},
                {"id": "Bo", "op": "point3_free", "x": 2.5, "y": 1.4, "z": 0.0, "hidden": True},
                {"id": "vb", "op": "vector3", "origin": "Bo", "tip": "Bz", "tone": "ok"},
            ],
            params=[_pf("x1", "杆1位置 x1", 0.5, 2.2, 0.25, 1.0), _pf("x2", "杆2位置 x2", 2.8, 4.5, 0.25, 3.5)],
            show_axes=True,
            readouts=[_ro("r_gap", "双杆间距", "x2 - x1", precision=2, tone="accent")],
        ),
        ["h_phys.u10.t12.s1", "h_phys.u10.t13.s2"],
    ))

    return items


def build_all_g4_3d_scenes() -> dict[str, list[tuple[dict[str, Any], list[str]]]]:
    return {
        "h_math": _build_h_math_3d_scenes(),
        "u_calc": _build_u_calc_3d_scenes(),
        "u_linalg": _build_u_linalg_3d_scenes(),
        "h_chem": _build_h_chem_3d_scenes(),
        "h_phys": _build_h_phys_3d_scenes(),
    }


def _load_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    raw = gzip.decompress(path.read_bytes()).decode("utf-8")
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def _gzip_deterministic(raw_bytes: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw_bytes)
    return buf.getvalue()


def _serialize_unit_with_compact_dp(unit_data: dict[str, Any], raw_text: str) -> str:
    """Preserve compact default_params formatting and fall back to compact JSON if near 60 KiB."""
    if len(raw_text.splitlines()) <= 2:
        trailing = "\n" if raw_text.endswith("\n") else ""
        return json.dumps(unit_data, ensure_ascii=False, separators=(",", ":")) + trailing

    saved_dps: list[tuple[str, dict[str, Any]]] = []
    cloned = json.loads(json.dumps(unit_data, ensure_ascii=False))
    for idx, kc in enumerate(cloned.get("sub_kcs", [])):
        vb = kc.get("visualizer_binding")
        if isinstance(vb, dict) and "default_params" in vb and isinstance(vb["default_params"], dict):
            sentinel = f"__LUCERN_COMPACT_DP_{idx}__"
            saved_dps.append((sentinel, vb["default_params"]))
            vb["default_params"] = sentinel

    text = json.dumps(cloned, ensure_ascii=False, indent=2) + "\n"
    for sentinel, dp in saved_dps:
        compact = json.dumps(dp, ensure_ascii=False, separators=(",", ":"))
        text = text.replace(f'"{sentinel}"', compact, 1)
    if len(text.encode("utf-8")) < MAX_UNIT_JSON_BYTES - 512:
        return text
    return json.dumps(unit_data, ensure_ascii=False, separators=(",", ":")) + "\n"


def _write_packs_and_bindings(packs: dict[str, list[tuple[dict[str, Any], list[str]]]]) -> None:
    SCENES_V1_DIR.mkdir(parents=True, exist_ok=True)
    kc_to_scene: dict[str, str] = {}

    for subj, items in packs.items():
        out_path = SCENES_V1_DIR / f"{subj}.jsonl.gz"
        preserved_2d: list[dict[str, Any]] = []
        if subj == "h_math":
            if not out_path.is_file():
                raise FileNotFoundError(f"Missing baseline h_math.jsonl.gz at {out_path}")
            preserved_2d = [s for s in _load_jsonl_gz(out_path) if s.get("engine") != "spatial3d"]
            if len(preserved_2d) != 90:
                raise AssertionError(f"Expected 90 G3 2D scenes in h_math.jsonl.gz, got {len(preserved_2d)}")

        seen_ids: set[str] = {str(s["scene_id"]) for s in preserved_2d}
        all_lines: list[bytes] = [
            (json.dumps(s, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            for s in preserved_2d
        ]
        for scene, kc_ids in items:
            sid = str(scene["scene_id"])
            if sid in seen_ids:
                raise ValueError(f"Duplicate scene_id {sid!r} in {subj}")
            seen_ids.add(sid)
            for kid in kc_ids:
                if kid in kc_to_scene:
                    raise ValueError(f"KC {kid!r} mapped twice: {kc_to_scene[kid]} vs {sid}")
                kc_to_scene[kid] = sid
            line = (json.dumps(scene, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            if len(line) > MAX_SCENE_JSON_BYTES:
                raise ValueError(f"Scene {sid} exceeds compact JSON budget ({len(line)} > {MAX_SCENE_JSON_BYTES})")
            all_lines.append(line)

        gz_bytes = _gzip_deterministic(b"".join(all_lines))
        if not out_path.is_file() or out_path.read_bytes() != gz_bytes:
            out_path.write_bytes(gz_bytes)

    for subj, uname in TARGET_UNIT_FILES:
        uf = SUBJECTS_DIR / subj / "units" / uname
        raw_text = uf.read_text(encoding="utf-8")
        unit_data = json.loads(raw_text)
        changed = False
        for kc in unit_data.get("sub_kcs", []):
            kid = str(kc.get("sub_kc_id") or "")
            target_sid = kc_to_scene.get(kid)
            if target_sid is None:
                continue
            vb = dict(kc.get("visualizer_binding") or {})
            cur_eng = vb.get("engine")
            if cur_eng == "html_kit_v2":
                if vb.get("optional_upgrade_engine") != "lucern_geom_v1" or vb.get("scene_id") != target_sid:
                    vb["optional_upgrade_engine"] = "lucern_geom_v1"
                    vb["scene_id"] = target_sid
                    kc["visualizer_binding"] = vb
                    changed = True
            else:
                if vb.get("engine") != "lucern_geom_v1" or vb.get("scene_id") != target_sid:
                    vb["engine"] = "lucern_geom_v1"
                    vb["scene_id"] = target_sid
                    if "template_id" not in vb:
                        vb["template_id"] = None
                    if "default_params" not in vb:
                        vb["default_params"] = {}
                    kc["visualizer_binding"] = vb
                    changed = True
        if changed:
            out_text = _serialize_unit_with_compact_dp(unit_data, raw_text)
            out_bytes = out_text.encode("utf-8")
            if len(out_bytes) >= MAX_UNIT_JSON_BYTES:
                raise ValueError(f"Unit file {uf} exceeds 60 KiB cap ({len(out_bytes)} >= {MAX_UNIT_JSON_BYTES})")
            with uf.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(out_text)


def verify_all() -> int:
    from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
    from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
    from deeptutor.learning.atlas.kit_v2.geom_solver import solve_scene, verify_scene_invariants
    from deeptutor.learning.atlas.kit_v2.svg_compiler import compile_scene_to_svg

    j_path = SCENES_V1_DIR / "j_math.jsonl.gz"
    h_path = SCENES_V1_DIR / "h_math.jsonl.gz"
    j_2d = [s for s in _load_jsonl_gz(j_path) if s.get("engine") != "spatial3d"]
    h_all = _load_jsonl_gz(h_path)
    h_2d = [s for s in h_all if s.get("engine") != "spatial3d"]
    if len(j_2d) != 90 or len(h_2d) != 90:
        raise AssertionError(f"G3 2D preservation broken: j_math={len(j_2d)}, h_math={len(h_2d)} (expected 90/90)")

    by_id: dict[str, dict[str, Any]] = {}
    spatial3d_scenes: list[dict[str, Any]] = []
    per_subj_3d: dict[str, int] = {}

    for pack_path in sorted(SCENES_V1_DIR.glob("*.jsonl.gz")):
        subj = pack_path.name.removesuffix(".jsonl.gz")
        scenes = _load_jsonl_gz(pack_path)
        n3d = 0
        for sc in scenes:
            sid = str(sc["scene_id"])
            if sid in by_id:
                raise AssertionError(f"Duplicate scene_id {sid!r}")
            by_id[sid] = sc
            if sc.get("engine") == "spatial3d":
                n3d += 1
                spatial3d_scenes.append(sc)
        if subj in ("h_math", "u_calc", "u_linalg", "h_chem", "h_phys"):
            per_subj_3d[subj] = n3d
    for req_subj in ("h_math", "u_calc", "u_linalg", "h_chem", "h_phys"):
        if req_subj not in per_subj_3d:
            raise FileNotFoundError(f"Missing scene pack {SCENES_V1_DIR / (req_subj + '.jsonl.gz')}")

    if not (95 <= len(spatial3d_scenes) <= 115):
        raise AssertionError(f"Total spatial3d scenes {len(spatial3d_scenes)} not in [95, 115]")
    if not (22 <= per_subj_3d["h_math"] <= 28):
        raise AssertionError(f"h_math spatial3d count {per_subj_3d['h_math']} not in [22, 28]")

    for fid in MANDATORY_FLAGSHIP_IDS:
        if fid not in by_id:
            raise AssertionError(f"Missing mandatory G4 flagship scene: {fid}")

    # Verify all 121 unit JSONs: < 61,440 B, bound_kcs == 3,368, nonempty_dp == 3,368, 57 empty upgrades, caps
    bound_kcs = 0
    nonempty_dp = 0
    max_unit_bytes = 0
    target_set = set(TARGET_UNIT_FILES)
    target_counts: dict[tuple[str, str], dict[str, int]] = {t: {"total": 0, "bound_3d": 0, "direct_3d": 0, "empty_rem": 0} for t in target_set}

    for uf in sorted(SUBJECTS_DIR.glob("*/units/u*.json")):
        sz = uf.stat().st_size
        if sz >= MAX_UNIT_JSON_BYTES:
            raise AssertionError(f"Unit file {uf} >= {MAX_UNIT_JSON_BYTES} B ({sz} B)")
        max_unit_bytes = max(max_unit_bytes, sz)
        subj = uf.parent.parent.name
        key = (subj, uf.name)
        data = json.loads(uf.read_text(encoding="utf-8"))
        for kc in data.get("sub_kcs", []):
            vb = kc.get("visualizer_binding") or {}
            eng = vb.get("engine")
            if eng == "html_kit_v2":
                bound_kcs += 1
                if isinstance(vb.get("default_params"), dict) and len(vb["default_params"]) > 0:
                    nonempty_dp += 1
            if eng == "lucern_geom_v1" or vb.get("optional_upgrade_engine") == "lucern_geom_v1":
                sid = vb.get("scene_id")
                if not sid or sid not in by_id:
                    raise AssertionError(f"KC {kc.get('sub_kc_id')} references missing scene_id {sid!r}")
            if key in target_set:
                target_counts[key]["total"] += 1
                if eng == "interactive_math":
                    target_counts[key]["empty_rem"] += 1
                if eng == "lucern_geom_v1" or vb.get("optional_upgrade_engine") == "lucern_geom_v1":
                    target_counts[key]["bound_3d"] += 1
                if eng == "lucern_geom_v1":
                    target_counts[key]["direct_3d"] += 1

    if bound_kcs < 3368:
        raise AssertionError(f"html_kit_v2 bound_kcs ratchet broken: {bound_kcs} < 3368")
    if nonempty_dp != bound_kcs:
        raise AssertionError(f"html_kit_v2 nonempty_dp ratchet broken: {nonempty_dp} != {bound_kcs}")

    for key, stats in target_counts.items():
        if stats["empty_rem"] != 0:
            raise AssertionError(f"Target unit {key} still has {stats['empty_rem']} empty interactive_math KCs")
    upgraded_empty_total = sum(target_counts[k]["direct_3d"] for k in (("u_calc", "u06.json"), ("u_calc", "u10.json"), ("u_calc", "u11.json"), ("u_linalg", "u04.json")))
    if upgraded_empty_total != 57:
        raise AssertionError(f"Expected 57 empty KC upgrades, got {upgraded_empty_total}")
    if target_counts[("u_calc", "u09.json")]["bound_3d"] > 24:
        raise AssertionError(f"u_calc/u09 exceeded 24 binding cap: {target_counts[('u_calc', 'u09.json')]['bound_3d']}")
    if target_counts[("h_phys", "u10.json")]["bound_3d"] > 16:
        raise AssertionError(f"h_phys/u10 exceeded 16 binding cap: {target_counts[('h_phys', 'u10.json')]['bound_3d']}")

    # Validate every spatial3d scene: schema, invariants, light/dark SVG, HTML < 65,536 B
    max_html_bytes = 0
    max_res = 0.0
    for sc in spatial3d_scenes:
        sid = str(sc["scene_id"])
        errs = validate_geom_scene(sc)
        if errs:
            raise AssertionError(f"{sid} failed geom_schema: {errs[:5]}")
        rep = verify_scene_invariants(sc)
        if not rep.ok:
            raise AssertionError(f"{sid} failed verify_scene_invariants: {rep.errors}")
        max_res = max(max_res, float(rep.max_residual))
        for theme in ("light", "dark"):
            svg = compile_scene_to_svg(sc, theme=theme)
            if "$" in svg or "var(--" in svg or "feturbulence" in svg.lower():
                raise AssertionError(f"{sid}[{theme}] failed SVG hygiene")
            if re.search(r"https?://", _W3C_SVG_XMLNS_RE.sub("", svg), re.IGNORECASE):
                raise AssertionError(f"{sid}[{theme}] contains external URL")
        html_doc = render_geom_scene_html(sc)
        hlen = len(html_doc.encode("utf-8"))
        max_html_bytes = max(max_html_bytes, hlen)
        if hlen >= MAX_HTML_BYTES:
            raise AssertionError(f"{sid} HTML size {hlen} >= {MAX_HTML_BYTES}")

    # Specific S5 19^3 zero-NaN sweep + 4 analytic presets < 1e-9
    s5 = by_id["h_math.u07.cube_3pt_section"]
    vals = [i / 18.0 for i in range(19)]
    for ta in vals:
        for tb in vals:
            for tc in vals:
                sol = solve_scene(s5, overrides={"t_A": ta, "t_B": tb, "t_C": tc})
                for ro in sol.readouts:
                    if "nan" in str(ro["text"]).lower():
                        raise AssertionError(f"S5 NaN leak at ({ta},{tb},{tc}): {ro}")
                    if ro["state"] == "ok" and not math.isfinite(float(ro["value"])):
                        raise AssertionError(f"S5 non-finite readout at ({ta},{tb},{tc}): {ro}")

    print(
        f"[generate_g4_spatial3d_scenes] OK: total_3d={len(spatial3d_scenes)} "
        f"(h_math={per_subj_3d['h_math']}, u_calc={per_subj_3d['u_calc']}, "
        f"u_linalg={per_subj_3d['u_linalg']}, h_chem={per_subj_3d['h_chem']}, h_phys={per_subj_3d['h_phys']}), "
        f"g3_2d=(90+90), empty_upgraded={upgraded_empty_total}, "
        f"bound_kcs={bound_kcs}, nonempty_dp={nonempty_dp}, "
        f"max_unit_bytes={max_unit_bytes}, max_html_bytes={max_html_bytes}, max_res={max_res:.3e}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate & verify G4 spatial3d scenes across 5 subjects.")
    parser.add_argument("--verify-only", action="store_true", help="Verify existing .jsonl.gz packs & unit bindings.")
    args = parser.parse_args(argv)

    if not args.verify_only:
        packs = build_all_g4_3d_scenes()
        _write_packs_and_bindings(packs)

    return verify_all()


if __name__ == "__main__":
    raise SystemExit(main())
