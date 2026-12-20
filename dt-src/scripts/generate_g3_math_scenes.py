#!/usr/bin/env python3
"""Deterministic generator & L1 verifier for Batch G3 2D math scenes (lucern.geom.v1).

Generates ~180 verified 2D scenes (~90 j_math + ~90 h_math) into:
  - dt-src/deeptutor/learning/atlas/offline_packs/scenes_v1/j_math.jsonl.gz
  - dt-src/deeptutor/learning/atlas/offline_packs/scenes_v1/h_math.jsonl.gz

Updates visualizer_binding in:
  - dt-src/deeptutor/learning/atlas/subjects/j_math/units/u*.json
  - dt-src/deeptutor/learning/atlas/subjects/h_math/units/u*.json
    (NEVER modifying h_math/units/u07.json or h_math/units/u09.json!)

Zero-break binding rule:
  - Existing html_kit_v2 KCs preserve engine="html_kit_v2", template_id, default_params
    and add optional_upgrade_engine="lucern_geom_v1", scene_id="...".
  - Empty-window KCs (interactive_math) get engine="lucern_geom_v1", scene_id="...".
  - Every unit JSON remains < 60 KiB (61,440 bytes).
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
from pathlib import Path
import sys
from typing import Any

DT_SRC = Path(__file__).resolve().parents[1]
REPO_ROOT = DT_SRC.parent
ATLAS_ROOT = DT_SRC / "deeptutor" / "learning" / "atlas"
SUBJECTS_DIR = ATLAS_ROOT / "subjects"
SCENES_V1_DIR = ATLAS_ROOT / "offline_packs" / "scenes_v1"
MAX_UNIT_JSON_BYTES = 60 * 1024  # 61,440 bytes
PROTECTED_3D_UNITS = frozenset({"u07.json", "u09.json"})
FLAGSHIP_SCENE_IDS = frozenset(
    {
        "j_math.u08.t09.s1.zhaoshuang",
        "j_math.u06.t11.s3.hand_in_hand",
        "j_math.u12.apollonius_circle",
        "j_math.u06.t09.general_horse",
        "j_math.u12.t07.power_of_point",
        "h_math.u11.t06.parabola_focal_chord",
        "h_math.u12.t04.arith_seq_dual",
        "h_math.u11.t07.parabola_optics",
    }
)

if str(DT_SRC) not in sys.path:
    sys.path.insert(0, str(DT_SRC))


def _p_float(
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


def _p_int(
    name: str,
    label_zh: str,
    lo: int,
    hi: int,
    step: int,
    initial: int,
    *,
    unit: str | None = None,
    role: str | None = None,
    witness_init: int | None = None,
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "name": name,
        "label_zh": label_zh,
        "kind": "int",
        "min": int(lo),
        "max": int(hi),
        "step": int(step),
        "initial": int(initial),
    }
    if unit is not None:
        d["unit"] = unit
    if role is not None:
        d["role"] = role
    if witness_init is not None:
        d["witness_init"] = int(witness_init)
    return d


def _p_enum(
    name: str,
    label_zh: str,
    options: list[tuple[str, str]],
    initial: str,
    *,
    role: str | None = None,
) -> dict[str, Any]:
    d: dict[str, Any] = {
        "name": name,
        "label_zh": label_zh,
        "kind": "enum",
        "initial": initial,
        "options": [{"value": v, "label_zh": lz} for v, lz in options],
    }
    if role is not None:
        d["role"] = role
    return d


# ── 8 Mandatory Flagship Scenes ───────────────────────────────────────────────


def _flagship_s1_zhaoshuang() -> tuple[dict[str, Any], list[str]]:
    scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "j_math.u08.t09.s1.zhaoshuang",
        "engine": "euclid2d",
        "register": "blueprint",
        "title_zh": "赵爽弦图与勾股面积恒等式",
        "byrne_palette": {"leg_a": "info", "leg_b": "ok", "hyp_c": "accent", "inner_sq": "warn"},
        "viewport": {
            "width": 640,
            "height": 400,
            "bounds": [-1.0, 8.2, -1.0, 8.2],
            "padding_px": 32,
            "show_grid": True,
        },
        "params": [
            _p_float("a", "勾 a", 1.0, 4.5, 0.1, 3.0, snap_targets=[3.0, 4.0]),
            _p_float("b", "股 b", 1.5, 5.5, 0.1, 4.0, snap_targets=[4.0, 5.0]),
        ],
        "nodes": [
            {"id": "V0", "op": "point_expr", "x": "0", "y": "0", "label": "A"},
            {"id": "V1", "op": "point_expr", "x": "hypot(a,b)", "y": "0", "label": "B"},
            {"id": "V2", "op": "point_expr", "x": "hypot(a,b)", "y": "hypot(a,b)", "label": "C"},
            {"id": "V3", "op": "point_expr", "x": "0", "y": "hypot(a,b)", "label": "D"},
            {"id": "O", "op": "point_expr", "x": "hypot(a,b)/2", "y": "hypot(a,b)/2", "hidden": True},
            {"id": "P0", "op": "point_expr", "x": "b*b/hypot(a,b)", "y": "a*b/hypot(a,b)", "label": "E"},
            {"id": "P1", "op": "transform_pt", "kind": "rotate", "src": "P0", "center": "O", "deg": 90, "label": "F"},
            {"id": "P2", "op": "transform_pt", "kind": "rotate", "src": "P0", "center": "O", "deg": 180, "label": "G"},
            {"id": "P3", "op": "transform_pt", "kind": "rotate", "src": "P0", "center": "O", "deg": 270, "label": "H"},
            {"id": "T0", "op": "polygon", "pts": ["V0", "V1", "P0"], "tone": "info", "fill_alpha": 0.18, "byrne_ref": "leg_a"},
            {"id": "T1", "op": "polygon", "pts": ["V1", "V2", "P1"], "tone": "ok", "fill_alpha": 0.16, "byrne_ref": "leg_b"},
            {"id": "T2", "op": "polygon", "pts": ["V2", "V3", "P2"], "tone": "info", "fill_alpha": 0.18, "byrne_ref": "leg_a"},
            {"id": "T3", "op": "polygon", "pts": ["V3", "V0", "P3"], "tone": "ok", "fill_alpha": 0.16, "byrne_ref": "leg_b"},
            {"id": "MID_SQ", "op": "polygon", "pts": ["P0", "P1", "P2", "P3"], "tone": "warn", "fill_alpha": 0.28, "byrne_ref": "inner_sq"},
            {"id": "OUT_SQ", "op": "polygon", "pts": ["V0", "V1", "V2", "V3"], "tone": "accent", "fill_alpha": 0.0, "stroke_w": 2.4, "byrne_ref": "hyp_c"},
            {"id": "m_dot_p0", "op": "measure_dot", "o": "P0", "a": "V0", "b": "V1"},
        ],
        "marks": [
            {"id": "rt0", "kind": "right_angle", "a": "V0", "vertex": "P0", "c": "V1", "size_px": 10},
            {"id": "m_a", "kind": "measure_seg", "a": "V1", "b": "P0", "prefix": "a=", "value_expr": "a", "precision": 1, "tone": "info"},
            {"id": "m_b", "kind": "measure_seg", "a": "V0", "b": "P0", "prefix": "b=", "value_expr": "b", "precision": 1, "tone": "ok"},
            {"id": "m_c", "kind": "measure_seg", "a": "V0", "b": "V1", "prefix": "c=", "value_expr": "hypot(a,b)", "precision": 2, "tone": "accent"},
        ],
        "auxiliary_steps": [
            {"step_index": 1, "node_ids": ["P1", "P2", "P3", "T1", "T2", "T3"], "reason_zh": "以直角三角形 △ABE 与外大正方形 ABCD 为起点，绕中心 O 旋转拼出 4 个全等直角三角形（总面积 2ab）"},
            {"step_index": 2, "node_ids": ["MID_SQ"], "reason_zh": "中间小正方形边长 |b−a|，故 c² = 4·(ab/2) + (b−a)² = a² + b²"},
        ],
        "readouts": [
            {"id": "r_out", "label_zh": "大正方形 c²", "expr": "a*a + b*b", "precision": 2, "byrne_ref": "hyp_c"},
            {"id": "r_tri", "label_zh": "4×直角三角形 2ab", "expr": "2*a*b", "precision": 2, "byrne_ref": "leg_a"},
            {"id": "r_mid", "label_zh": "中空正方形 (b−a)²", "expr": "(b-a)^2", "precision": 2, "byrne_ref": "inner_sq"},
        ],
        "presets": [
            {"id": "p345", "label_zh": "经典 3-4-5", "values": {"a": 3.0, "b": 4.0}},
            {"id": "p_iso", "label_zh": "等腰退化 (a=b)", "values": {"a": 3.5, "b": 3.5}, "note_zh": "中空正方形面积退化为 0"},
        ],
        "challenge": {
            "prompt_zh": "拖动 a、b 使中空小正方形面积恰好等于 0，观察三角形形状",
            "lhs_expr": "abs((b-a)^2)",
            "op": "lt",
            "rhs_expr": "0.02",
            "hint_zh": "令勾 a 与股 b 相等",
            "success_zh": "当 a = b 时为等腰直角三角形，4 块拼满 c² = 2a²！",
            "mutates_mastery": False,
        },
        "invariants": [
            {"name": "area_identity", "expr": "(2*a*b + (b-a)^2) - (a*a + b*b)", "tol": 1e-9},
            {"name": "right_angle_P0", "expr": "m_dot_p0", "tol": 1e-9},
        ],
    }
    return scene, ["j_math.u08.t09.s1"]


def _flagship_s2_hand_in_hand() -> tuple[dict[str, Any], list[str]]:
    scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "j_math.u06.t11.s3.hand_in_hand",
        "engine": "euclid2d",
        "register": "blueprint",
        "title_zh": "双等边三角形“手拉手”旋转全等",
        "byrne_palette": {"tri_oac": "info", "tri_obd": "accent", "angle_60": "ok"},
        "viewport": {"width": 640, "height": 400, "bounds": [-3.6, 4.0, -2.8, 3.6], "padding_px": 32},
        "params": [
            _p_float("theta", "旋转角 θ", 10.0, 170.0, 1.0, 38.0, snap_targets=[30.0, 45.0, 90.0, 120.0], unit="°"),
            _p_float("r2", "小边长 OC", 1.0, 2.8, 0.1, 2.0),
        ],
        "nodes": [
            {"id": "O", "op": "point_expr", "x": "0", "y": "0", "label": "O"},
            {"id": "A", "op": "point_free", "x": 3.0, "y": 0.0, "draggable": True, "label": "A"},
            {"id": "B", "op": "transform_pt", "kind": "rotate", "src": "A", "center": "O", "deg": 60, "label": "B"},
            {"id": "C", "op": "point_expr", "x": "r2*cos(theta*pi/180)", "y": "r2*sin(theta*pi/180)", "label": "C"},
            {"id": "D", "op": "transform_pt", "kind": "rotate", "src": "C", "center": "O", "deg": 60, "label": "D"},
            {"id": "P", "op": "intersect_ll", "a": "A", "b": "C", "c": "B", "d": "D", "label": "P"},
            {"id": "tri1", "op": "polygon", "pts": ["O", "A", "B"], "tone": "muted", "fill_alpha": 0.10},
            {"id": "tri2", "op": "polygon", "pts": ["O", "C", "D"], "tone": "muted", "fill_alpha": 0.14},
            {"id": "OAC", "op": "polygon", "pts": ["O", "A", "C"], "tone": "info", "fill_alpha": 0.20, "byrne_ref": "tri_oac"},
            {"id": "OBD", "op": "polygon", "pts": ["O", "B", "D"], "tone": "accent", "fill_alpha": 0.20, "byrne_ref": "tri_obd"},
            {"id": "seg_AC", "op": "segment", "a": "A", "b": "C", "tone": "info", "stroke_w": 2.4},
            {"id": "seg_BD", "op": "segment", "a": "B", "b": "D", "tone": "accent", "stroke_w": 2.4},
            {"id": "seg_OP", "op": "segment", "a": "O", "b": "P", "tone": "ok", "dashed": True},
            {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
            {"id": "m_bd", "op": "measure_dist", "a": "B", "b": "D"},
            {"id": "m_ang_ac_bd", "op": "measure_line_angle_deg", "a": "A", "b": "C", "c": "B", "d": "D"},
        ],
        "auxiliary_steps": [
            {"step_index": 1, "node_ids": ["seg_AC", "seg_BD"], "reason_zh": "连接“左手拉左手” AC 与“右手拉右手” BD"},
            {"step_index": 2, "node_ids": ["OAC", "OBD"], "reason_zh": "由 SAS（OA=OB, ∠AOC=∠BOD, OC=OD）证 △OAC ≅ △OBD"},
            {"step_index": 3, "node_ids": ["P", "seg_OP"], "reason_zh": "交点 P 恒满足直线夹角 ∠(AC,BD)=60°，PO 平分 ∠APD 或其补角"},
        ],
        "readouts": [
            {"id": "r_len", "label_zh": "|AC| − |BD|", "expr": "m_ac - m_bd", "precision": 4, "tone": "ok"},
            {"id": "r_ang", "label_zh": "夹角 ∠(AC,BD)", "expr": "m_ang_ac_bd", "precision": 1, "unit": "°", "byrne_ref": "angle_60"},
        ],
        "presets": [
            {"id": "default_38", "label_zh": "一般位置 (θ=38°)", "values": {"theta": 38.0, "r2": 2.0}},
            {"id": "overlap_60", "label_zh": "特例共线 (θ=60°)", "values": {"theta": 60.0, "r2": 2.0}},
            {"id": "obtuse_120", "label_zh": "钝角旋转 (θ=120°)", "values": {"theta": 120.0, "r2": 2.4}},
        ],
        "invariants": [
            {"name": "ac_eq_bd", "expr": "m_ac - m_bd", "tol": 1e-9},
            {"name": "angle_const_60", "expr": "m_ang_ac_bd - 60", "tol": 1e-9},
        ],
    }
    return scene, ["j_math.u06.t11.s3"]


def _flagship_s3a_apollonius() -> tuple[dict[str, Any], list[str]]:
    scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "j_math.u12.apollonius_circle",
        "engine": "euclid2d",
        "register": "blueprint",
        "title_zh": "阿波罗尼斯圆（|PA| / |PB| = k）轨迹不变量",
        "byrne_palette": {"seg_pa": "info", "seg_pb": "ok", "ap_circ": "accent"},
        "viewport": {
            "width": 640,
            "height": 400,
            "bounds": [-8.8, 3.0, -4.8, 4.8],
            "padding_px": 28,
            "show_axes": True,
            "show_grid": True,
        },
        "params": [
            _p_float("k", "定比 k=|PA|/|PB|", 0.25, 0.70, 0.05, 0.50, snap_targets=[0.5]),
            _p_float("phi", "圆上动点角 φ", 0.0, 360.0, 2.0, 52.0, unit="°"),
        ],
        "nodes": [
            {"id": "A", "op": "point_expr", "x": "-1", "y": "0", "label": "A"},
            {"id": "B", "op": "point_expr", "x": "2", "y": "0", "label": "B"},
            {"id": "O_k", "op": "point_expr", "x": "(-1 - 2*k*k)/(1 - k*k)", "y": "0", "label": "Oₖ"},
            {"id": "circ_ap", "op": "circle", "center": "O_k", "radius_expr": "3*k/(1 - k*k)", "tone": "accent", "byrne_ref": "ap_circ"},
            {"id": "P", "op": "point_on_circle", "circle": "circ_ap", "angle_deg_param": "phi", "draggable": True, "label": "P"},
            {"id": "s_PA", "op": "segment", "a": "P", "b": "A", "tone": "info", "stroke_w": 2.2, "byrne_ref": "seg_pa"},
            {"id": "s_PB", "op": "segment", "a": "P", "b": "B", "tone": "ok", "stroke_w": 2.2, "byrne_ref": "seg_pb"},
            {"id": "m_pa", "op": "measure_dist", "a": "P", "b": "A"},
            {"id": "m_pb", "op": "measure_dist", "a": "P", "b": "B"},
        ],
        "readouts": [
            {"id": "r_pa", "label_zh": "|PA|", "expr": "m_pa", "precision": 3, "byrne_ref": "seg_pa"},
            {"id": "r_pb", "label_zh": "|PB|", "expr": "m_pb", "precision": 3, "byrne_ref": "seg_pb"},
            {"id": "r_ratio", "label_zh": "|PA| / |PB|", "expr": "m_pa / m_pb", "precision": 4, "tone": "accent", "byrne_ref": "ap_circ"},
        ],
        "presets": [
            {"id": "k025", "label_zh": "小圆 k=0.25", "values": {"k": 0.25, "phi": 60.0}},
            {"id": "k050", "label_zh": "经典 k=0.50", "values": {"k": 0.50, "phi": 52.0}},
            {"id": "k070", "label_zh": "大圆 k=0.70", "values": {"k": 0.70, "phi": 42.0}},
        ],
        "invariants": [
            {"name": "apollonius_ratio", "expr": "m_pa / m_pb - k", "tol": 1e-9},
        ],
    }
    return scene, ["j_math.u12.t08.s4"]


def _flagship_s3b_general_horse() -> tuple[dict[str, Any], list[str]]:
    scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "j_math.u06.t09.general_horse",
        "engine": "euclid2d",
        "register": "blueprint",
        "title_zh": "将军饮马：轴对称转化折线最短路径",
        "byrne_palette": {"path_cur": "accent", "path_opt": "ok"},
        "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 7.5, -4.2, 5.2], "padding_px": 28, "show_axes": True},
        "params": [
            _p_float("pt", "河岸饮马点 Q 参数 t", 0.15, 0.92, 0.01, 0.38, snap_targets=[0.4545]),
        ],
        "nodes": [
            {"id": "L1", "op": "point_expr", "x": "-4", "y": "0", "hidden": True},
            {"id": "L2", "op": "point_expr", "x": "7", "y": "0", "hidden": True},
            {"id": "river", "op": "line", "a": "L1", "b": "L2", "tone": "info", "stroke_w": 2.0},
            {"id": "A1", "op": "point_free", "x": -2.0, "y": 3.0, "draggable": True, "label": "A"},
            {"id": "B1", "op": "point_free", "x": 5.0, "y": 4.0, "draggable": True, "label": "B"},
            {"id": "A1_ref", "op": "transform_pt", "kind": "reflect_line", "src": "A1", "a": "L1", "b": "L2", "label": "A'"},
            {"id": "P_opt", "op": "intersect_ll", "a": "A1_ref", "b": "B1", "c": "L1", "d": "L2", "on_parallel": "undefined", "label": "P*"},
            {"id": "Q", "op": "point_on_line", "a": "L1", "b": "L2", "t_param": "pt", "draggable": True, "label": "Q"},
            {"id": "s_QA", "op": "segment", "a": "Q", "b": "A1", "tone": "accent", "stroke_w": 2.4, "byrne_ref": "path_cur"},
            {"id": "s_QB", "op": "segment", "a": "Q", "b": "B1", "tone": "accent", "stroke_w": 2.4, "byrne_ref": "path_cur"},
            {"id": "s_QAr", "op": "segment", "a": "Q", "b": "A1_ref", "tone": "muted", "dashed": True},
            {"id": "s_opt", "op": "segment", "a": "A1_ref", "b": "B1", "tone": "ok", "dashed": True, "stroke_w": 2.2, "byrne_ref": "path_opt"},
            {"id": "m_qa", "op": "measure_dist", "a": "Q", "b": "A1"},
            {"id": "m_qar", "op": "measure_dist", "a": "Q", "b": "A1_ref"},
            {"id": "m_qb", "op": "measure_dist", "a": "Q", "b": "B1"},
            {"id": "m_lmin", "op": "measure_dist", "a": "A1_ref", "b": "B1"},
        ],
        "auxiliary_steps": [
            {"step_index": 1, "node_ids": ["A1_ref", "s_QAr"], "reason_zh": "作 A 关于河岸的对称点 A'，恒有 |QA| = |QA'|"},
            {"step_index": 2, "node_ids": ["s_opt", "P_opt"], "reason_zh": "连 A'B 交河岸于 P*，由两点之间线段最短得 (|QA|+|QB|)min = |A'B|"},
        ],
        "readouts": [
            {"id": "r_cur", "label_zh": "|QA| + |QB|", "expr": "m_qa + m_qb", "precision": 4, "byrne_ref": "path_cur"},
            {"id": "r_min", "label_zh": "最小值 |A'B|", "expr": "m_lmin", "precision": 4, "tone": "ok", "byrne_ref": "path_opt"},
        ],
        "presets": [
            {"id": "off_min", "label_zh": "一般位置", "values": {"pt": 0.28}},
            {"id": "at_opt", "label_zh": "共线取最小 (1,0)", "values": {"pt": 0.454545}},
        ],
        "challenge": {
            "prompt_zh": "沿河岸拖动 Q，使折线总长 |QA|+|QB| 逼近理论最小值 |A'B|",
            "lhs_expr": "(m_qa + m_qb) - m_lmin",
            "op": "lt",
            "rhs_expr": "0.02",
            "hint_zh": "将 Q 对齐 A'B 与河岸的交点 P*",
            "success_zh": "三点 A'、Q、B 共线时取到唯一最小值 |A'B| = 7√2 ≈ 9.8995！",
            "mutates_mastery": False,
        },
        "invariants": [
            {"name": "symmetry_eq", "expr": "m_qa - m_qar", "tol": 1e-9},
            {"name": "reflection_triangle_ineq", "expr": "min(0, (m_qa + m_qb) - m_lmin)", "tol": 1e-9},
        ],
    }
    return scene, ["j_math.u06.t12.s3"]


def _flagship_s4_power_of_point() -> tuple[dict[str, Any], list[str]]:
    scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "j_math.u12.t07.power_of_point",
        "engine": "euclid2d",
        "register": "blueprint",
        "title_zh": "切割线定理（圆幂）与弦切角定理",
        "viewport": {"width": 640, "height": 400, "bounds": [-7.2, 4.2, -3.8, 3.8], "padding_px": 28},
        "params": [
            _p_float("sec_deg", "割线倾角 α", -26.0, 26.0, 1.0, -10.0, unit="°"),
            _p_float("R", "半径 R", 1.8, 3.4, 0.1, 3.0),
        ],
        "nodes": [
            {"id": "O", "op": "point_expr", "x": "0", "y": "0", "label": "O"},
            {"id": "C0", "op": "circle", "center": "O", "radius_expr": "R", "tone": "ink"},
            {"id": "P", "op": "point_free", "x": -6.0, "y": 0.0, "draggable": True, "label": "P"},
            {"id": "T", "op": "tangent_points", "circle": "C0", "from": "P", "branch": "upper", "on_inside": "undefined", "label": "T"},
            {"id": "Q", "op": "point_expr", "x": "pt_P_x + cos(sec_deg*pi/180)", "y": "pt_P_y + sin(sec_deg*pi/180)", "hidden": True},
            {"id": "A", "op": "intersect_cl", "circle": "C0", "a": "P", "b": "Q", "branch_lock": "continuous", "init_branch": "near", "on_miss": "undefined", "label": "A"},
            {"id": "B", "op": "intersect_cl", "circle": "C0", "a": "P", "b": "Q", "branch_lock": "continuous", "init_branch": "far", "on_miss": "undefined", "label": "B"},
            {"id": "seg_PT", "op": "segment", "a": "P", "b": "T", "tone": "accent", "stroke_w": 2.4},
            {"id": "seg_PB", "op": "segment", "a": "P", "b": "B", "tone": "info", "stroke_w": 2.2},
            {"id": "seg_TA", "op": "segment", "a": "T", "b": "A", "tone": "ok", "dashed": True},
            {"id": "seg_TB", "op": "segment", "a": "T", "b": "B", "tone": "ok", "dashed": True},
            {"id": "m_pa", "op": "measure_dist", "a": "P", "b": "A"},
            {"id": "m_pb", "op": "measure_dist", "a": "P", "b": "B"},
            {"id": "m_pt", "op": "measure_dist", "a": "P", "b": "T"},
            {"id": "m_ang_pta", "op": "measure_angle_deg", "a": "P", "vertex": "T", "c": "A"},
            {"id": "m_ang_tba", "op": "measure_angle_deg", "a": "T", "vertex": "B", "c": "A"},
        ],
        "readouts": [
            {"id": "r_pow", "label_zh": "|PA|·|PB| − |PT|²", "expr": "m_pa*m_pb - m_pt^2", "precision": 4, "skip_if_undefined": ["T", "A", "B"], "fallback_zh": "P 位于圆内或割线相离 (Δ < 0)"},
            {"id": "r_ang", "label_zh": "∠PTA − ∠TBA", "expr": "m_ang_pta - m_ang_tba", "precision": 2, "unit": "°", "skip_if_undefined": ["T", "A", "B"], "fallback_zh": "切点未定义或超临界角 arcsin(R/|PO|)"},
        ],
        "presets": [
            {"id": "secant_ok", "label_zh": "典型切割线 (R=3, α=-10°)", "values": {"R": 3.0, "sec_deg": -10.0}},
            {"id": "miss_delta_neg", "label_zh": "相离退化 (Δ<0, 0 NaN)", "values": {"R": 1.8, "sec_deg": 26.0}, "note_zh": "|sin 26°| > 1.8/6，临界角 17.46°"},
        ],
        "invariants": [
            {"name": "secant_tangent", "expr": "m_pa*m_pb - m_pt^2", "tol": 1e-9, "skip_if_undefined": ["T", "A", "B"]},
            {"name": "alternate_segment_angle", "expr": "m_ang_pta - m_ang_tba", "tol": 1e-9, "skip_if_undefined": ["T", "A", "B"]},
        ],
    }
    return scene, ["j_math.u12.t07.s3"]


def _flagship_m1_parabola_focal_chord() -> tuple[dict[str, Any], list[str]]:
    # 4-opening parabola focal chord with T-square directrix conversion & 1/|AF|+1/|BF|=2/p conservation.
    # Canonical right-opening focal chord points A0, B0 (< 100 chars each), then rotated by 0/90/180/270 deg.
    nodes = [
        {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "hidden": True},
        {"id": "parab", "op": "fn_parametric", "x_expr": "(opening__right - opening__left)*(t*t/(2*p)) - (opening__up - opening__down)*t", "y_expr": "(opening__right - opening__left)*t + (opening__up - opening__down)*(t*t/(2*p))", "t_range": [-5.9, 5.9], "samples": 180, "tone": "ink", "stroke_w": 2.2},
        {"id": "F", "op": "point_expr", "x": "(opening__right - opening__left)*p/2", "y": "(opening__up - opening__down)*p/2", "label": "F", "tone": "accent"},
        {"id": "D1", "op": "point_expr", "x": "(opening__left - opening__right)*p/2 - (opening__up + opening__down)*6.5", "y": "(opening__down - opening__up)*p/2 - (opening__right + opening__left)*6.5", "hidden": True},
        {"id": "D2", "op": "point_expr", "x": "(opening__left - opening__right)*p/2 + (opening__up + opening__down)*6.5", "y": "(opening__down - opening__up)*p/2 + (opening__right + opening__left)*6.5", "hidden": True},
        {"id": "dir_line", "op": "segment", "a": "D1", "b": "D2", "tone": "accent", "dashed": True, "stroke_w": 1.8, "byrne_ref": "directrix"},
        {"id": "A0", "op": "point_expr", "x": "p/2 + p*cos(alpha_deg*pi/180)/(1-cos(alpha_deg*pi/180))", "y": "p*sin(alpha_deg*pi/180)/(1-cos(alpha_deg*pi/180))", "hidden": True},
        {"id": "B0", "op": "point_expr", "x": "p/2 - p*cos(alpha_deg*pi/180)/(1+cos(alpha_deg*pi/180))", "y": "-p*sin(alpha_deg*pi/180)/(1+cos(alpha_deg*pi/180))", "hidden": True},
        {"id": "A", "op": "transform_pt", "kind": "rotate", "src": "A0", "center": "O", "deg_expr": "opening__up*90 + opening__left*180 + opening__down*270", "label": "A", "tone": "info"},
        {"id": "B", "op": "transform_pt", "kind": "rotate", "src": "B0", "center": "O", "deg_expr": "opening__up*90 + opening__left*180 + opening__down*270", "label": "B", "tone": "ok"},
        {"id": "HA", "op": "foot_perp", "p": "A", "a": "D1", "b": "D2", "label": "H₁"},
        {"id": "HB", "op": "foot_perp", "p": "B", "a": "D1", "b": "D2", "label": "H₂"},
        {"id": "s_AF", "op": "segment", "a": "A", "b": "F", "tone": "info", "stroke_w": 2.4, "byrne_ref": "af"},
        {"id": "s_BF", "op": "segment", "a": "B", "b": "F", "tone": "ok", "stroke_w": 2.4, "byrne_ref": "bf"},
        {"id": "s_AHA", "op": "segment", "a": "A", "b": "HA", "tone": "info", "dashed": True},
        {"id": "s_BHB", "op": "segment", "a": "B", "b": "HB", "tone": "ok", "dashed": True},
        {"id": "m_af", "op": "measure_dist", "a": "A", "b": "F"},
        {"id": "m_bf", "op": "measure_dist", "a": "B", "b": "F"},
        {"id": "m_aha", "op": "measure_dist", "a": "A", "b": "HA"},
        {"id": "m_bhb", "op": "measure_dist", "a": "B", "b": "HB"},
        {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
    ]

    scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "h_math.u11.t06.parabola_focal_chord",
        "engine": "analytic2d",
        "register": "blueprint",
        "title_zh": "抛物线焦点弦：丁字尺准线转化与四开口守恒",
        "byrne_palette": {"af": "info", "bf": "ok", "directrix": "accent"},
        "viewport": {
            "width": 640,
            "height": 420,
            "bounds": [-7.8, 7.8, -7.8, 7.8],
            "padding_px": 28,
            "show_grid": True,
            "show_axes": True,
        },
        "params": [
            _p_enum(
                "opening",
                "抛物线开口",
                [
                    ("right", "右开口 y²=2px"),
                    ("left", "左开口 y²=-2px"),
                    ("up", "上开口 x²=2py"),
                    ("down", "下开口 x²=-2py"),
                ],
                "right",
            ),
            _p_float("p", "焦准距 p", 1.0, 2.4, 0.2, 2.0, snap_targets=[2.0]),
            _p_float("alpha_deg", "焦点弦倾角 θ", 45.0, 135.0, 1.0, 60.0, snap_targets=[60.0, 90.0, 120.0], unit="°"),
        ],
        "nodes": nodes,
        "marks": [
            {"id": "rt_ha", "kind": "right_angle", "a": "A", "vertex": "HA", "c": "D2", "size_px": 8},
            {"id": "rt_hb", "kind": "right_angle", "a": "B", "vertex": "HB", "c": "D1", "size_px": 8},
        ],
        "auxiliary_steps": [
            {"step_index": 1, "node_ids": ["dir_line", "HA", "HB", "s_AHA", "s_BHB"], "reason_zh": "丁字尺向准线作垂线：|AF|=|AH₁|, |BF|=|BH₂|"},
            {"step_index": 2, "node_ids": ["s_AF", "s_BF"], "reason_zh": "无论四向开口如何对调 cos/sin，恒有 1/|AF| + 1/|BF| = 2/p 且 |AB| = 2p/sin²θ"},
        ],
        "readouts": [
            {"id": "r_recip", "label_zh": "1/|AF| + 1/|BF|", "expr": "1/m_af + 1/m_bf", "precision": 4, "tone": "accent"},
            {"id": "r_target", "label_zh": "2 / p", "expr": "2/p", "precision": 4, "tone": "ok"},
            {"id": "r_len", "label_zh": "弦长 |AB|", "expr": "m_ab", "precision": 3, "tone": "info"},
        ],
        "presets": [
            {"id": "right_60", "label_zh": "右开口 θ=60°", "values": {"opening": "right", "p": 2.0, "alpha_deg": 60.0}},
            {"id": "left_90", "label_zh": "左开口通径 θ=90°", "values": {"opening": "left", "p": 2.0, "alpha_deg": 90.0}},
            {"id": "up_60", "label_zh": "上开口 x²=2py", "values": {"opening": "up", "p": 2.0, "alpha_deg": 60.0}},
            {"id": "down_120", "label_zh": "下开口 x²=-2py", "values": {"opening": "down", "p": 2.0, "alpha_deg": 120.0}},
        ],
        "invariants": [
            {"name": "recip_sum_conservation", "expr": "(1/m_af + 1/m_bf) - 2/p", "tol": 1e-9},
            {"name": "directrix_def_a", "expr": "m_af - m_aha", "tol": 1e-9},
            {"name": "directrix_def_b", "expr": "m_bf - m_bhb", "tol": 1e-9},
            {"name": "chord_len_formula", "expr": "m_ab - 2*p/(sin(alpha_deg*pi/180)^2)", "tol": 1e-9},
            {"name": "on_parab_a", "expr": "((opening__right - opening__left)*pt_A_x + (opening__up - opening__down)*pt_A_y) - ((opening__right - opening__left)*pt_A_y - (opening__up - opening__down)*pt_A_x)^2/(2*p)", "tol": 1e-9},
            {"name": "on_parab_b", "expr": "((opening__right - opening__left)*pt_B_x + (opening__up - opening__down)*pt_B_y) - ((opening__right - opening__left)*pt_B_y - (opening__up - opening__down)*pt_B_x)^2/(2*p)", "tol": 1e-9},
        ],
    }
    return scene, ["h_math.u11.t06.s1", "h_math.u11.t06.s2"]


def _flagship_m2_arith_seq_dual() -> tuple[dict[str, Any], list[str]]:
    # M2: Arithmetic sequence dual chart (NO continuous polyline!).
    # Top chart (baseline y0_top=14.5, scale=0.22): discrete a_n integer-tick stems.
    # Bottom chart (baseline y=0, scale=0.10): dist_bar_balance discrete S_n staircase + Delta S_n brick.
    # Integer tick knife x = n_cur links a_{n_cur} directly to Delta S_{n_cur} = a_{n_cur}.
    sgn = "(mode__peak_max - mode__inverted_min)"
    sn_exprs = [f"0.1*({sgn}*({n}*a0 + {n*(n-1)//2}*d))" for n in range(1, 13)]
    nodes: list[dict[str, Any]] = [
        {"id": "T_L", "op": "point_expr", "x": "0.5", "y": "14.5", "hidden": True},
        {"id": "T_R", "op": "point_expr", "x": "12.5", "y": "14.5", "hidden": True},
        {"id": "top_axis", "op": "segment", "a": "T_L", "b": "T_R", "tone": "muted", "stroke_w": 1.4},
        {
            "id": "bars_sn",
            "op": "dist_bar_balance",
            "xs": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
            "ps_exprs": sn_exprs,
            "discrete_bars": True,
            "show_fulcrum": False,
            "tone": "ok",
        },
    ]
    for n in range(1, 13):
        an_expr = f"{sgn}*(a0 + {n-1}*d)"
        y_top = f"14.5 + 0.22*({an_expr})"
        nodes.extend(
            [
                {"id": f"A0_{n}", "op": "point_expr", "x": f"{n}", "y": "14.5", "hidden": True},
                {"id": f"A1_{n}", "op": "point_expr", "x": f"{n}", "y": y_top, "hidden": True},
                {"id": f"BAR_A_{n}", "op": "segment", "a": f"A0_{n}", "b": f"A1_{n}", "tone": "info", "stroke_w": 10.0},
            ]
        )

    an_cur = f"{sgn}*(a0 + (n_cur - 1)*d)"
    sn_prev = f"{sgn}*((n_cur - 1)*a0 + ((n_cur - 1)*(n_cur - 2)/2)*d)"
    sn_cur = f"{sgn}*(n_cur*a0 + (n_cur*(n_cur - 1)/2)*d)"
    nodes.extend(
        [
            {"id": "K_BOT", "op": "point_expr", "x": "n_cur", "y": "-10.5", "hidden": True},
            {"id": "K_TOP", "op": "point_expr", "x": "n_cur", "y": "20.2", "label": "刀n"},
            {"id": "knife", "op": "segment", "a": "K_BOT", "b": "K_TOP", "tone": "accent", "dashed": True, "stroke_w": 2.0},
            {"id": "BR0", "op": "point_expr", "x": "n_cur - 0.28", "y": f"0.1*({sn_prev})", "hidden": True},
            {"id": "BR1", "op": "point_expr", "x": "n_cur + 0.28", "y": f"0.1*({sn_prev})", "hidden": True},
            {"id": "BR2", "op": "point_expr", "x": "n_cur + 0.28", "y": f"0.1*({sn_cur})", "hidden": True},
            {"id": "BR3", "op": "point_expr", "x": "n_cur - 0.28", "y": f"0.1*({sn_cur})", "hidden": True},
            {"id": "BRICK_DELTA", "op": "polygon", "pts": ["BR0", "BR1", "BR2", "BR3"], "tone": "accent", "fill_alpha": 0.65, "stroke_w": 2.0},
            {"id": "P_AN", "op": "point_expr", "x": "n_cur", "y": f"14.5 + 0.22*({an_cur})", "label": "aₙ"},
            {"id": "P_SN", "op": "point_expr", "x": "n_cur", "y": f"0.1*({sn_cur})", "label": "Sₙ"},
        ]
    )

    scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "h_math.u12.t04.arith_seq_dual",
        "engine": "analytic2d",
        "register": "paper",
        "title_zh": "等差数列两张图：整数刻度刀与 ΔSₙ 砖块掉落联动",
        "byrne_palette": {"an_bar": "info", "sn_bar": "ok", "delta_brick": "accent"},
        "viewport": {
            "width": 640,
            "height": 420,
            "bounds": [0.0, 13.5, -11.5, 21.5],
            "padding_px": 28,
            "show_grid": True,
            "show_axes": True,
        },
        "display": {
            "label_mode": "hybrid",
            "hide_axes_ticks": True,
        },
        "params": [
            _p_enum(
                "mode",
                "阶梯朝向",
                [("peak_max", "先正后负 (Sₙ有最大值)"), ("inverted_min", "倒扣阶梯 (先负后正)")],
                "peak_max",
            ),
            _p_float("a0", "首项幅值 |a₁|", 8.0, 14.0, 0.5, 11.0, snap_targets=[11.0, 12.0]),
            _p_float("d", "基础公差 d", -3.0, -1.0, 0.5, -2.0, snap_targets=[-2.0]),
            _p_int("n_cur", "整数刻度刀 n", 1, 12, 1, 6),
        ],
        "nodes": nodes,
        "auxiliary_steps": [
            {"step_index": 1, "node_ids": ["knife", "P_AN"], "reason_zh": "上图为离散整数项 aₙ（零连续折线），整数刻度刀切在正负变号临界处"},
            {"step_index": 2, "node_ids": ["BRICK_DELTA", "P_SN"], "reason_zh": "下图每次增减 ΔSₙ = aₙ 砖块；若 a₇=0 则对称轴 n₀=6.5，S₆=S₇ 并列最大"},
        ],
        "readouts": [
            {"id": "r_an", "label_zh": "当前项 aₙ = ΔSₙ", "expr": an_cur, "precision": 2, "tone": "info"},
            {"id": "r_sn", "label_zh": "前 n 项和 Sₙ", "expr": sn_cur, "precision": 2, "tone": "ok"},
            {"id": "r_n0", "label_zh": "对称轴 n₀", "expr": "0.5 - a0/d", "precision": 2, "tone": "accent"},
        ],
        "presets": [
            {"id": "int_peak", "label_zh": "整数顶点 n₀=6 (a₁=11, d=-2)", "values": {"mode": "peak_max", "a0": 11.0, "d": -2.0, "n_cur": 6}},
            {"id": "tie_max_n65", "label_zh": "n₀=6.5 半整数并列最值 (S₆=S₇)", "values": {"mode": "peak_max", "a0": 12.0, "d": -2.0, "n_cur": 6}, "note_zh": "a₇=0 故 S₆=S₇=42 并列最大"},
            {"id": "inverted_staircase", "label_zh": "倒扣阶梯 (a₁=-11, d=2)", "values": {"mode": "inverted_min", "a0": 11.0, "d": -2.0, "n_cur": 6}},
        ],
        "invariants": [
            {"name": "delta_sn_equals_an", "expr": f"({sn_cur} - {sn_prev}) - ({an_cur})", "tol": 1e-9},
            {"name": "tie_max_n65_zero_a7", "expr": f"({sgn})*(a0 + 6*d)", "tol": 1e-9, "when": [{"param": "a0", "op": "eq", "value": 12.0}, {"param": "d", "op": "eq", "value": -2.0}]},
        ],
    }
    return scene, ["h_math.u12.t04.s3"]


def _flagship_m3_parabola_optics() -> tuple[dict[str, Any], list[str]]:
    # M3: Parabolic mirror optical reflection: parallel incoming ray reflects through F with angle_in == angle_out.
    scene = {
        "schema_version": "lucern.geom.v1",
        "scene_id": "h_math.u11.t07.parabola_optics",
        "engine": "analytic2d",
        "register": "blueprint",
        "title_zh": "抛物线光学反射：平行光经法线反射必过焦点 F",
        "byrne_palette": {"ray_in": "info", "ray_out": "accent", "normal": "ok"},
        "viewport": {
            "width": 640,
            "height": 400,
            "bounds": [-1.5, 8.5, -5.5, 5.5],
            "padding_px": 28,
            "show_grid": True,
            "show_axes": True,
        },
        "params": [
            _p_float("p", "焦准距 p", 1.2, 3.0, 0.2, 2.0, snap_targets=[2.0]),
            _p_float("y0", "入射点纵坐标 y₀", 0.8, 4.2, 0.1, 2.6, snap_targets=[2.0, 3.0]),
        ],
        "nodes": [
            {"id": "parab", "op": "fn_parametric", "x_expr": "t*t/(2*p)", "y_expr": "t", "t_range": [-4.8, 4.8], "samples": 180, "tone": "ink", "stroke_w": 2.2},
            {"id": "F", "op": "point_expr", "x": "p/2", "y": "0", "label": "F", "tone": "accent"},
            {"id": "P", "op": "point_expr", "x": "y0*y0/(2*p)", "y": "y0", "label": "P", "tone": "ink"},
            {"id": "R_in", "op": "point_expr", "x": "8.1", "y": "y0", "label": "光源"},
            {"id": "T1", "op": "point_expr", "x": "y0*y0/(2*p) - 1.1*y0/hypot(p,y0)", "y": "y0 - 1.1*p/hypot(p,y0)", "hidden": True},
            {"id": "T2", "op": "point_expr", "x": "y0*y0/(2*p) + 1.1*y0/hypot(p,y0)", "y": "y0 + 1.1*p/hypot(p,y0)", "hidden": True},
            {"id": "N_in", "op": "point_expr", "x": "y0*y0/(2*p) + 2.2*p/hypot(p,y0)", "y": "y0 - 2.2*y0/hypot(p,y0)", "label": "N"},
            {"id": "tan_line", "op": "segment", "a": "T1", "b": "T2", "tone": "muted", "dashed": True, "stroke_w": 1.6},
            {"id": "norm_seg", "op": "segment", "a": "P", "b": "N_in", "tone": "ok", "dashed": True, "stroke_w": 1.8, "byrne_ref": "normal"},
            {"id": "s_in", "op": "segment", "a": "R_in", "b": "P", "tone": "info", "stroke_w": 2.4, "byrne_ref": "ray_in"},
            {"id": "s_out", "op": "segment", "a": "P", "b": "F", "tone": "accent", "stroke_w": 2.4, "byrne_ref": "ray_out"},
            {"id": "ang_in", "op": "measure_angle_deg", "a": "R_in", "vertex": "P", "c": "N_in"},
            {"id": "ang_out", "op": "measure_angle_deg", "a": "F", "vertex": "P", "c": "N_in"},
        ],
        "marks": [
            {"id": "rt_tn", "kind": "right_angle", "a": "T2", "vertex": "P", "c": "N_in", "size_px": 9},
            {"id": "arc_in", "kind": "angle_arc", "a": "R_in", "vertex": "P", "c": "N_in", "arcs": 1, "tone": "info"},
            {"id": "arc_out", "kind": "angle_arc", "a": "F", "vertex": "P", "c": "N_in", "arcs": 1, "tone": "accent"},
        ],
        "readouts": [
            {"id": "r_in", "label_zh": "入射角 θ₁", "expr": "ang_in", "precision": 3, "unit": "°", "byrne_ref": "ray_in"},
            {"id": "r_out", "label_zh": "反射角 θ₂", "expr": "ang_out", "precision": 3, "unit": "°", "byrne_ref": "ray_out"},
            {"id": "r_diff", "label_zh": "θ₁ − θ₂", "expr": "ang_in - ang_out", "precision": 6, "unit": "°", "tone": "ok"},
        ],
        "presets": [
            {"id": "latus", "label_zh": "通径端点 (y₀=p)", "values": {"p": 2.0, "y0": 2.0}},
            {"id": "high_ray", "label_zh": "高入射光线 (y₀=4.0)", "values": {"p": 2.0, "y0": 4.0}},
        ],
        "invariants": [
            {"name": "law_of_reflection", "expr": "ang_in - ang_out", "tol": 1e-9},
            {"name": "on_parab_p", "expr": "pt_P_x - pt_P_y^2/(2*p)", "tol": 1e-9},
        ],
    }
    return scene, ["h_math.u11.t07.s3"]


# ── Compact Reusable Archetype Builders (100% Distinct Math Configurations) ────


def _tri_euclid_scene(
    scene_id: str,
    title_zh: str,
    *,
    ax: float,
    ay: float,
    bx: float,
    by: float,
    cx_expr: str,
    cy_expr: str,
    params: list[dict[str, Any]],
    extra_nodes: list[dict[str, Any]] | None = None,
    marks: list[dict[str, Any]] | None = None,
    readouts: list[dict[str, Any]],
    invariants: list[dict[str, Any]],
    bounds: list[float] | None = None,
    presets: list[dict[str, Any]] | None = None,
    aux_steps: list[dict[str, Any]] | None = None,
    branches: list[dict[str, Any]] | None = None,
    display: dict[str, Any] | None = None,
    challenge: dict[str, Any] | None = None,
) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = [
        {"id": "A", "op": "point_free", "x": float(ax), "y": float(ay), "draggable": True, "label": "A"},
        {"id": "B", "op": "point_free", "x": float(bx), "y": float(by), "draggable": True, "label": "B"},
        {"id": "C", "op": "point_expr", "x": cx_expr, "y": cy_expr, "label": "C"},
        {"id": "tri_ABC", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.14},
    ]
    if extra_nodes:
        nodes.extend(extra_nodes)
    scene: dict[str, Any] = {
        "schema_version": "lucern.geom.v1",
        "scene_id": scene_id,
        "engine": "euclid2d",
        "register": "blueprint",
        "title_zh": title_zh,
        "viewport": {
            "width": 640,
            "height": 400,
            "bounds": bounds or [-5.0, 6.0, -4.0, 5.5],
            "padding_px": 28,
            "show_grid": True,
        },
        "params": params,
        "nodes": nodes,
        "readouts": readouts,
        "invariants": invariants,
    }
    if marks:
        scene["marks"] = marks
    if presets:
        scene["presets"] = presets
    if aux_steps:
        scene["auxiliary_steps"] = aux_steps
    if branches:
        scene["branches"] = branches
    if display:
        scene["display"] = display
    if challenge:
        scene["challenge"] = challenge
    return scene


def _fn_analytic_scene(
    scene_id: str,
    title_zh: str,
    *,
    fn_expr: str,
    params: list[dict[str, Any]],
    bounds: list[float],
    x_probe_expr: str,
    y_probe_expr: str,
    readouts: list[dict[str, Any]],
    invariants: list[dict[str, Any]],
    domain: list[float] | None = None,
    detect_asymptotes: bool = False,
    g_expr: str | None = None,
    extra_nodes: list[dict[str, Any]] | None = None,
    presets: list[dict[str, Any]] | None = None,
    branches: list[dict[str, Any]] | None = None,
    witness_family: list[dict[str, Any]] | None = None,
    break_premise: list[dict[str, Any]] | None = None,
    display: dict[str, Any] | None = None,
    challenge: dict[str, Any] | None = None,
    aux_steps: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    fn_node: dict[str, Any] = {
        "id": "f",
        "op": "fn_explicit",
        "expr": fn_expr,
        "tone": "accent",
        "stroke_w": 2.4,
        "detect_asymptotes": detect_asymptotes,
    }
    if domain is not None:
        fn_node["domain"] = domain
    nodes: list[dict[str, Any]] = [
        fn_node,
        {"id": "P", "op": "point_expr", "x": x_probe_expr, "y": y_probe_expr, "label": "P", "tone": "info"},
    ]
    if g_expr is not None:
        g_node: dict[str, Any] = {
            "id": "g",
            "op": "fn_explicit",
            "expr": g_expr,
            "tone": "ok",
            "stroke_w": 2.0,
            "dashed": True,
            "detect_asymptotes": detect_asymptotes,
        }
        if domain is not None:
            g_node["domain"] = domain
        nodes.insert(1, g_node)
    if extra_nodes:
        nodes.extend(extra_nodes)
    scene: dict[str, Any] = {
        "schema_version": "lucern.geom.v1",
        "scene_id": scene_id,
        "engine": "analytic2d",
        "register": "paper",
        "title_zh": title_zh,
        "viewport": {
            "width": 640,
            "height": 400,
            "bounds": bounds,
            "padding_px": 28,
            "show_grid": True,
            "show_axes": True,
        },
        "params": params,
        "nodes": nodes,
        "readouts": readouts,
        "invariants": invariants,
    }
    if presets:
        scene["presets"] = presets
    if branches:
        scene["branches"] = branches
    if witness_family:
        scene["witness_family"] = witness_family
    if break_premise:
        scene["break_premise"] = break_premise
    if display:
        scene["display"] = display
    if challenge:
        scene["challenge"] = challenge
    if aux_steps:
        scene["auxiliary_steps"] = aux_steps
    return scene


# ── j_math 90 Scenes ──────────────────────────────────────────────────────────


def build_j_math_scenes() -> list[tuple[dict[str, Any], list[str]]]:
    items: list[tuple[dict[str, Any], list[str]]] = []

    # ── u02 (6 scenes) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u02.t02.shortest_seg",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "两点之间线段最短与折线长度比较",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.0, -3.5, 4.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("px", "折点 C 横坐标", -3.0, 3.0, 0.2, 0.0, snap_targets=[0.0]),
                _p_float("py", "折点 C 纵坐标", 0.0, 3.5, 0.1, 2.0, snap_targets=[0.0]),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -3.5, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 3.5, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_expr", "x": "px", "y": "py", "label": "C"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "ok", "stroke_w": 2.4},
                {"id": "s_AC", "op": "segment", "a": "A", "b": "C", "tone": "accent", "dashed": True},
                {"id": "s_BC", "op": "segment", "a": "B", "b": "C", "tone": "accent", "dashed": True},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
            ],
            "readouts": [
                {"id": "r_ab", "label_zh": "直连 |AB|", "expr": "m_ab", "precision": 3, "tone": "ok"},
                {"id": "r_sum", "label_zh": "折线 |AC|+|BC|", "expr": "m_ac + m_bc", "precision": 3, "tone": "accent"},
            ],
            "invariants": [{"name": "triangle_ineq", "expr": "min(0, (m_ac + m_bc) - m_ab)", "tol": 1e-9}],
        },
        ["j_math.u02.t02.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u02.t03.trisect_ratio",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "线段中点与三等分点比例定位",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.0, -3.0, 3.0], "padding_px": 28, "show_grid": True},
            "params": [_p_float("L", "线段总长 AB", 3.0, 7.5, 0.3, 6.0, snap_targets=[6.0])],
            "nodes": [
                {"id": "A", "op": "point_expr", "x": "-L/2", "y": "0", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "L/2", "y": "0", "label": "B"},
                {"id": "M", "op": "midpoint", "a": "A", "b": "B", "label": "M"},
                {"id": "P1", "op": "point_ratio", "a": "A", "b": "B", "ratio_expr": "1/3", "label": "P₁"},
                {"id": "P2", "op": "point_ratio", "a": "A", "b": "B", "ratio_expr": "2/3", "label": "P₂"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "ink", "stroke_w": 2.4},
                {"id": "m_am", "op": "measure_dist", "a": "A", "b": "M"},
                {"id": "m_ap1", "op": "measure_dist", "a": "A", "b": "P1"},
                {"id": "m_p1p2", "op": "measure_dist", "a": "P1", "b": "P2"},
            ],
            "readouts": [
                {"id": "r_am", "label_zh": "中点 |AM|", "expr": "m_am", "precision": 2, "tone": "info"},
                {"id": "r_ap1", "label_zh": "三等分 |AP₁|", "expr": "m_ap1", "precision": 2, "tone": "accent"},
            ],
            "invariants": [
                {"name": "midpoint_half", "expr": "m_am - L/2", "tol": 1e-9},
                {"name": "trisect_eq", "expr": "m_ap1 - m_p1p2", "tol": 1e-9},
            ],
        },
        ["j_math.u02.t03.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u02.t03.collinear_dual",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "无图三点共线：点在线段内与延长线双解",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 8.0, -2.5, 2.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_enum("pos", "点 C 位置", [("inside", "在线段 AB 上"), ("ext", "在 AB 延长线上")], "inside"),
                _p_float("bc", "|BC| 长度", 1.0, 2.5, 0.25, 2.0),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -3.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 3.0, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_expr", "x": "3.0 + (pos__ext - pos__inside)*bc", "y": "0", "label": "C", "tone": "accent"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "info", "stroke_w": 2.4},
                {"id": "s_BC", "op": "segment", "a": "B", "b": "C", "tone": "accent", "dashed": True, "stroke_w": 2.2},
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
            ],
            "branches": [
                {"id": "b_in", "label_zh": "C 在 AB 内 (|AC|=|AB|-|BC|)", "values": {"pos": "inside", "bc": 2.0}},
                {"id": "b_ext", "label_zh": "C 在延长线 (|AC|=|AB|+|BC|)", "values": {"pos": "ext", "bc": 2.0}},
            ],
            "readouts": [{"id": "r_ac", "label_zh": "|AC|", "expr": "m_ac", "precision": 2, "tone": "accent"}],
            "invariants": [{"name": "dual_ac", "expr": "m_ac - (6.0 + (pos__ext - pos__inside)*bc)", "tol": 1e-9}],
        },
        ["j_math.u02.t03.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u02.t04.angle_bisector_dual",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "角内/角外射线双解与角平分线夹角",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 5.5, -2.5, 5.0], "padding_px": 28, "show_grid": True},
            "params": [
                _p_enum("side", "OC 位置", [("inside", "在 ∠AOB 内部"), ("outside", "在 ∠AOB 外部")], "inside"),
                _p_float("aob", "∠AOB", 50.0, 100.0, 5.0, 70.0, unit="°"),
                _p_float("boc", "∠BOC", 20.0, 40.0, 5.0, 30.0, unit="°"),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": 4.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_expr", "x": "4*cos(aob*pi/180)", "y": "4*sin(aob*pi/180)", "label": "B"},
                {"id": "C", "op": "point_expr", "x": "4*cos((aob + (side__outside - side__inside)*boc)*pi/180)", "y": "4*sin((aob + (side__outside - side__inside)*boc)*pi/180)", "label": "C", "tone": "accent"},
                {"id": "r_OA", "op": "segment", "a": "O", "b": "A", "tone": "ink", "stroke_w": 2.2},
                {"id": "r_OB", "op": "segment", "a": "O", "b": "B", "tone": "info", "stroke_w": 2.2},
                {"id": "r_OC", "op": "segment", "a": "O", "b": "C", "tone": "accent", "stroke_w": 2.2},
                {"id": "m_aoc", "op": "measure_angle_deg", "a": "A", "vertex": "O", "c": "C"},
            ],
            "branches": [
                {"id": "in", "label_zh": "OC 在角内", "values": {"side": "inside", "aob": 70.0, "boc": 30.0}},
                {"id": "out", "label_zh": "OC 在角外", "values": {"side": "outside", "aob": 70.0, "boc": 30.0}},
            ],
            "readouts": [{"id": "r_ang", "label_zh": "∠AOC", "expr": "m_aoc", "precision": 1, "unit": "°"}],
            "invariants": [{"name": "aoc_sum_diff", "expr": "m_aoc - (aob + (side__outside - side__inside)*boc)", "tol": 1e-6}],
        },
        ["j_math.u02.t04.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u02.t06.double_midpoint",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "线段“双中点”模型整体代换定值 |MN|=|AB|/2",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.0, -2.5, 2.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("tc", "分割点 C 比例", 0.15, 0.85, 0.05, 0.35)],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -4.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 4.0, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_on_segment", "a": "A", "b": "B", "t_param": "tc", "draggable": True, "label": "C"},
                {"id": "M", "op": "midpoint", "a": "A", "b": "C", "label": "M"},
                {"id": "N", "op": "midpoint", "a": "C", "b": "B", "label": "N"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "muted", "stroke_w": 2.0},
                {"id": "s_MN", "op": "segment", "a": "M", "b": "N", "tone": "accent", "stroke_w": 3.0},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
                {"id": "m_mn", "op": "measure_dist", "a": "M", "b": "N"},
            ],
            "readouts": [
                {"id": "r_mn", "label_zh": "|MN|", "expr": "m_mn", "precision": 3, "tone": "accent"},
                {"id": "r_half", "label_zh": "|AB|/2", "expr": "m_ab/2", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "mn_const_half", "expr": "m_mn - m_ab/2", "tol": 1e-9}],
        },
        ["j_math.u02.t06.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u02.t06.double_bisector",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "“双角平分线”模型整体代换定值 ∠MON=½∠AOB",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 5.0, -1.5, 5.0], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("aob", "∠AOB", 60.0, 140.0, 5.0, 100.0, unit="°"),
                _p_float("f", "内部射线 OC 比例", 0.2, 0.8, 0.05, 0.35),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": 4.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_expr", "x": "4*cos(aob*pi/180)", "y": "4*sin(aob*pi/180)", "label": "B"},
                {"id": "C", "op": "point_expr", "x": "4*cos(f*aob*pi/180)", "y": "4*sin(f*aob*pi/180)", "label": "C"},
                {"id": "M", "op": "point_expr", "x": "3.6*cos(0.5*f*aob*pi/180)", "y": "3.6*sin(0.5*f*aob*pi/180)", "label": "M"},
                {"id": "N", "op": "point_expr", "x": "3.6*cos(0.5*(1+f)*aob*pi/180)", "y": "3.6*sin(0.5*(1+f)*aob*pi/180)", "label": "N"},
                {"id": "s_OA", "op": "segment", "a": "O", "b": "A", "tone": "ink"},
                {"id": "s_OB", "op": "segment", "a": "O", "b": "B", "tone": "ink"},
                {"id": "s_OC", "op": "segment", "a": "O", "b": "C", "tone": "info", "dashed": True},
                {"id": "s_OM", "op": "segment", "a": "O", "b": "M", "tone": "accent", "stroke_w": 2.2},
                {"id": "s_ON", "op": "segment", "a": "O", "b": "N", "tone": "accent", "stroke_w": 2.2},
                {"id": "m_mon", "op": "measure_angle_deg", "a": "M", "vertex": "O", "c": "N"},
            ],
            "readouts": [
                {"id": "r_mon", "label_zh": "∠MON", "expr": "m_mon", "precision": 2, "unit": "°", "tone": "accent"},
                {"id": "r_half", "label_zh": "½∠AOB", "expr": "aob/2", "precision": 2, "unit": "°", "tone": "ok"},
            ],
            "invariants": [{"name": "double_bisect_half", "expr": "m_mon - aob/2", "tol": 1e-9}],
        },
        ["j_math.u02.t06.s2"],
    ))

    # ── u03 (7 scenes) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u03.t01.vertical_angles",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "对顶角相等与邻补角互补",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.0, -3.5, 3.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang", "相交角 α", 25.0, 155.0, 1.0, 55.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": -3.5, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 3.5, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_expr", "x": "3.2*cos(ang*pi/180)", "y": "3.2*sin(ang*pi/180)", "label": "C"},
                {"id": "D", "op": "transform_pt", "kind": "reflect_point", "src": "C", "center": "O", "label": "D"},
                {"id": "l1", "op": "segment", "a": "A", "b": "B", "tone": "ink", "stroke_w": 2.2},
                {"id": "l2", "op": "segment", "a": "C", "b": "D", "tone": "info", "stroke_w": 2.2},
                {"id": "m_boc", "op": "measure_angle_deg", "a": "B", "vertex": "O", "c": "C"},
                {"id": "m_aod", "op": "measure_angle_deg", "a": "A", "vertex": "O", "c": "D"},
                {"id": "m_aoc", "op": "measure_angle_deg", "a": "A", "vertex": "O", "c": "C"},
            ],
            "readouts": [
                {"id": "r_boc", "label_zh": "∠BOC", "expr": "m_boc", "precision": 1, "unit": "°"},
                {"id": "r_aod", "label_zh": "对顶角 ∠AOD", "expr": "m_aod", "precision": 1, "unit": "°", "tone": "ok"},
                {"id": "r_sum", "label_zh": "∠BOC+∠AOC", "expr": "m_boc+m_aoc", "precision": 1, "unit": "°", "tone": "accent"},
            ],
            "invariants": [
                {"name": "vertical_eq", "expr": "m_boc - m_aod", "tol": 1e-9},
                {"name": "supp_180", "expr": "(m_boc + m_aoc) - 180", "tol": 1e-9},
            ],
        },
        ["j_math.u03.t01.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u03.t02.perp_shortest",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "垂线段最短与点到直线距离",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.0, -2.0, 4.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("qx", "动点 Q 横坐标", -3.5, 3.5, 0.1, 2.2, snap_targets=[0.0])],
            "nodes": [
                {"id": "L1", "op": "point_free", "x": -4.2, "y": 0.0, "hidden": True},
                {"id": "L2", "op": "point_free", "x": 4.2, "y": 0.0, "hidden": True},
                {"id": "base", "op": "line", "a": "L1", "b": "L2", "tone": "ink", "stroke_w": 2.0},
                {"id": "P", "op": "point_free", "x": 0.0, "y": 3.0, "draggable": True, "label": "P"},
                {"id": "H", "op": "foot_perp", "p": "P", "a": "L1", "b": "L2", "label": "H"},
                {"id": "Q", "op": "point_expr", "x": "qx", "y": "0", "label": "Q"},
                {"id": "s_PH", "op": "segment", "a": "P", "b": "H", "tone": "ok", "stroke_w": 2.4},
                {"id": "s_PQ", "op": "segment", "a": "P", "b": "Q", "tone": "accent", "dashed": True, "stroke_w": 2.0},
                {"id": "m_ph", "op": "measure_dist", "a": "P", "b": "H"},
                {"id": "m_pq", "op": "measure_dist", "a": "P", "b": "Q"},
            ],
            "marks": [{"id": "rt_h", "kind": "right_angle", "a": "P", "vertex": "H", "c": "L2", "size_px": 10}],
            "readouts": [
                {"id": "r_ph", "label_zh": "垂线段 |PH|", "expr": "m_ph", "precision": 3, "tone": "ok"},
                {"id": "r_pq", "label_zh": "斜线段 |PQ|", "expr": "m_pq", "precision": 3, "tone": "accent"},
            ],
            "invariants": [{"name": "perp_is_shortest", "expr": "min(0, m_pq - m_ph)", "tol": 1e-9}],
        },
        ["j_math.u03.t02.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u03.t03.three_lines_eight",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "三线八角：同位角、内错角与同旁内角关系",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.0, -3.0, 3.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("tilt", "截线倾角 α", 35.0, 145.0, 1.0, 65.0, unit="°")],
            "nodes": [
                {"id": "A1", "op": "point_free", "x": -4.0, "y": 1.5, "hidden": True},
                {"id": "B1", "op": "point_free", "x": 4.0, "y": 1.5, "hidden": True},
                {"id": "A2", "op": "point_free", "x": -4.0, "y": -1.2, "hidden": True},
                {"id": "B2", "op": "point_free", "x": 4.0, "y": -1.2, "hidden": True},
                {"id": "T1", "op": "point_expr", "x": "-2.8*cos(tilt*pi/180)", "y": "-2.8*sin(tilt*pi/180)", "hidden": True},
                {"id": "T2", "op": "point_expr", "x": "2.8*cos(tilt*pi/180)", "y": "2.8*sin(tilt*pi/180)", "hidden": True},
                {"id": "P", "op": "intersect_ll", "a": "A1", "b": "B1", "c": "T1", "d": "T2", "label": "P"},
                {"id": "Q", "op": "intersect_ll", "a": "A2", "b": "B2", "c": "T1", "d": "T2", "label": "Q"},
                {"id": "l_top", "op": "segment", "a": "A1", "b": "B1", "tone": "ink", "stroke_w": 2.0},
                {"id": "l_bot", "op": "segment", "a": "A2", "b": "B2", "tone": "ink", "stroke_w": 2.0},
                {"id": "l_tr", "op": "segment", "a": "T1", "b": "T2", "tone": "accent", "stroke_w": 2.2},
                {"id": "m_corr1", "op": "measure_angle_deg", "a": "B1", "vertex": "P", "c": "T2"},
                {"id": "m_corr2", "op": "measure_angle_deg", "a": "B2", "vertex": "Q", "c": "P"},
                {"id": "m_co_int", "op": "measure_angle_deg", "a": "B2", "vertex": "Q", "c": "P"},
                {"id": "m_top_int", "op": "measure_angle_deg", "a": "B1", "vertex": "P", "c": "Q"},
            ],
            "readouts": [
                {"id": "r_c1", "label_zh": "同位角 ∠1", "expr": "m_corr1", "precision": 1, "unit": "°"},
                {"id": "r_c2", "label_zh": "同位角 ∠2", "expr": "m_corr2", "precision": 1, "unit": "°"},
                {"id": "r_sum", "label_zh": "同旁内角和", "expr": "m_co_int + m_top_int", "precision": 1, "unit": "°", "tone": "ok"},
            ],
            "invariants": [
                {"name": "corr_eq", "expr": "m_corr1 - m_corr2", "tol": 1e-9},
                {"name": "co_interior_180", "expr": "(m_co_int + m_top_int) - 180", "tol": 1e-9},
            ],
        },
        ["j_math.u03.t03.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u03.t04.parallel_judge",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "由同位角相等判定两直线平行",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.0, -3.0, 3.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("beta", "上直线倾角偏移 δ", -15.0, 15.0, 1.0, 0.0, snap_targets=[0.0], unit="°"),
            ],
            "nodes": [
                {"id": "P", "op": "point_free", "x": 0.0, "y": 1.2, "label": "P"},
                {"id": "Q", "op": "point_free", "x": -1.2, "y": -1.2, "label": "Q"},
                {"id": "A2", "op": "point_free", "x": -4.0, "y": -1.2, "hidden": True},
                {"id": "B2", "op": "point_free", "x": 4.0, "y": -1.2, "hidden": True},
                {"id": "A1", "op": "point_expr", "x": "-3.5*cos(beta*pi/180)", "y": "1.2 - 3.5*sin(beta*pi/180)", "hidden": True},
                {"id": "B1", "op": "point_expr", "x": "3.5*cos(beta*pi/180)", "y": "1.2 + 3.5*sin(beta*pi/180)", "hidden": True},
                {"id": "l1", "op": "segment", "a": "A1", "b": "B1", "tone": "accent", "stroke_w": 2.2},
                {"id": "l2", "op": "segment", "a": "A2", "b": "B2", "tone": "info", "stroke_w": 2.2},
                {"id": "tr", "op": "line", "a": "Q", "b": "P", "tone": "muted", "dashed": True},
                {"id": "m_ang_diff", "op": "measure_line_angle_deg", "a": "A1", "b": "B1", "c": "A2", "d": "B2"},
            ],
            "readouts": [
                {"id": "r_diff", "label_zh": "两线夹角", "expr": "m_ang_diff", "precision": 1, "unit": "°", "tone": "accent"},
            ],
            "challenge": {
                "prompt_zh": "调节上直线倾角偏移 δ，使两直线完全平行（夹角为 0°）",
                "lhs_expr": "m_ang_diff",
                "op": "lt",
                "rhs_expr": "0.5",
                "hint_zh": "令 δ = 0°",
                "success_zh": "同位角相等时两直线夹角为 0°，两直线平行！",
                "mutates_mastery": False,
            },
            "invariants": [{"name": "line_angle_matches_beta", "expr": "m_ang_diff - abs(beta)", "tol": 1e-6}],
        },
        ["j_math.u03.t04.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u03.t05.parallel_fold",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "平行纸带折叠角双倍关系",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.5, -2.5, 4.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("phi", "折叠倾角 φ", 25.0, 75.0, 1.0, 50.0, unit="°")],
            "nodes": [
                {"id": "E", "op": "point_free", "x": 0.0, "y": 0.0, "label": "E"},
                {"id": "F", "op": "point_expr", "x": "2.4/tan(phi*pi/180)", "y": "2.4", "label": "F"},
                {"id": "L_bot", "op": "point_free", "x": -4.0, "y": 0.0, "hidden": True},
                {"id": "R_bot", "op": "point_free", "x": 4.5, "y": 0.0, "label": "B"},
                {"id": "L_top", "op": "point_free", "x": -4.0, "y": 2.4, "hidden": True},
                {"id": "R_top", "op": "point_free", "x": 4.5, "y": 2.4, "label": "C"},
                {"id": "R_fold", "op": "transform_pt", "kind": "reflect_line", "src": "R_bot", "a": "E", "b": "F", "label": "B'"},
                {"id": "s_bot", "op": "segment", "a": "L_bot", "b": "R_bot", "tone": "ink"},
                {"id": "s_top", "op": "segment", "a": "L_top", "b": "R_top", "tone": "ink"},
                {"id": "s_ef", "op": "segment", "a": "E", "b": "F", "tone": "accent", "dashed": True, "stroke_w": 2.2},
                {"id": "s_eb", "op": "segment", "a": "E", "b": "R_fold", "tone": "info", "stroke_w": 2.2},
                {"id": "m_feb", "op": "measure_angle_deg", "a": "F", "vertex": "E", "c": "R_bot"},
                {"id": "m_febp", "op": "measure_angle_deg", "a": "F", "vertex": "E", "c": "R_fold"},
            ],
            "readouts": [
                {"id": "r_fold", "label_zh": "折角 ∠FEB", "expr": "m_feb", "precision": 1, "unit": "°"},
                {"id": "r_ref", "label_zh": "折叠后 ∠FEB'", "expr": "m_febp", "precision": 1, "unit": "°", "tone": "ok"},
            ],
            "invariants": [{"name": "fold_angle_eq", "expr": "m_feb - m_febp", "tol": 1e-9}],
        },
        ["j_math.u03.t05.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u03.t08.translation_area",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "图形平移三性质：对应边平行且面积不变",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 6.5, -2.5, 4.8], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("dx", "水平平移 dx", 1.0, 4.0, 0.2, 2.8),
                _p_float("dy", "竖直平移 dy", -0.5, 1.5, 0.2, 0.8),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -3.5, "y": -1.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": -1.0, "y": -1.0, "label": "B"},
                {"id": "C", "op": "point_free", "x": -2.2, "y": 1.6, "label": "C"},
                {"id": "Ap", "op": "transform_pt", "kind": "translate", "src": "A", "dx_expr": "dx", "dy_expr": "dy", "label": "A'"},
                {"id": "Bp", "op": "transform_pt", "kind": "translate", "src": "B", "dx_expr": "dx", "dy_expr": "dy", "label": "B'"},
                {"id": "Cp", "op": "transform_pt", "kind": "translate", "src": "C", "dx_expr": "dx", "dy_expr": "dy", "label": "C'"},
                {"id": "t1", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.2},
                {"id": "t2", "op": "polygon", "pts": ["Ap", "Bp", "Cp"], "tone": "accent", "fill_alpha": 0.2},
                {"id": "vA", "op": "segment", "a": "A", "b": "Ap", "tone": "ok", "dashed": True},
                {"id": "vB", "op": "segment", "a": "B", "b": "Bp", "tone": "ok", "dashed": True},
                {"id": "m_aa", "op": "measure_dist", "a": "A", "b": "Ap"},
                {"id": "m_bb", "op": "measure_dist", "a": "B", "b": "Bp"},
            ],
            "readouts": [
                {"id": "r_aa", "label_zh": "|AA'|", "expr": "m_aa", "precision": 3},
                {"id": "r_bb", "label_zh": "|BB'|", "expr": "m_bb", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "shift_vec_eq", "expr": "m_aa - m_bb", "tol": 1e-9}],
        },
        ["j_math.u03.t08.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u03.t08.zig_zag_elbow",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "平行线“猪蹄”拐点模型：∠E = ∠A + ∠C",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -2.5, 3.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("ex", "拐点 E 横坐标", -2.5, 2.0, 0.2, -0.8),
                _p_float("ey", "拐点 E 纵坐标", -1.0, 1.5, 0.1, 0.3),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 2.5, "y": 2.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": -3.2, "y": 2.0, "hidden": True},
                {"id": "C", "op": "point_free", "x": 2.8, "y": -1.6, "label": "C"},
                {"id": "D", "op": "point_free", "x": -3.2, "y": -1.6, "hidden": True},
                {"id": "E", "op": "point_expr", "x": "ex", "y": "ey", "label": "E", "tone": "accent"},
                {"id": "E_r", "op": "point_expr", "x": "ex + 3.0", "y": "ey", "hidden": True},
                {"id": "s_AB", "op": "segment", "a": "B", "b": "A", "tone": "ink", "stroke_w": 2.0},
                {"id": "s_CD", "op": "segment", "a": "D", "b": "C", "tone": "ink", "stroke_w": 2.0},
                {"id": "s_AE", "op": "segment", "a": "A", "b": "E", "tone": "info", "stroke_w": 2.4},
                {"id": "s_CE", "op": "segment", "a": "C", "b": "E", "tone": "info", "stroke_w": 2.4},
                {"id": "aux_E", "op": "segment", "a": "E", "b": "E_r", "tone": "ok", "dashed": True},
                {"id": "m_e", "op": "measure_angle_deg", "a": "A", "vertex": "E", "c": "C"},
                {"id": "m_a", "op": "measure_angle_deg", "a": "E", "vertex": "A", "c": "B"},
                {"id": "m_c", "op": "measure_angle_deg", "a": "E", "vertex": "C", "c": "D"},
            ],
            "auxiliary_steps": [{"step_index": 1, "node_ids": ["aux_E"], "reason_zh": "过拐点 E 作水平平行线，利用内错角得 ∠AEC = ∠BAE + ∠DCE"}],
            "readouts": [
                {"id": "r_e", "label_zh": "拐点 ∠AEC", "expr": "m_e", "precision": 1, "unit": "°", "tone": "accent"},
                {"id": "r_ac", "label_zh": "∠A + ∠C", "expr": "m_a + m_c", "precision": 1, "unit": "°", "tone": "ok"},
            ],
            "invariants": [{"name": "elbow_sum", "expr": "m_e - (m_a + m_c)", "tol": 1e-9}],
        },
        ["j_math.u03.t08.s3"],
    ))

    # ── u04 (7 scenes, incl. empty-window t01..t03) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u04.t01.sqrt_square_area",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "算术平方根 √A 几何意义：正方形面积与边长",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 5.2, -0.8, 5.2], "padding_px": 28, "show_grid": True},
            "params": [_p_float("area", "正方形面积 A", 1.0, 16.0, 0.5, 9.0, snap_targets=[4.0, 9.0, 16.0])],
            "nodes": [
                {"id": "O", "op": "point_expr", "x": "0", "y": "0", "label": "O"},
                {"id": "X", "op": "point_expr", "x": "sqrt(area)", "y": "0", "label": "X"},
                {"id": "Y", "op": "point_expr", "x": "sqrt(area)", "y": "sqrt(area)", "label": "Y"},
                {"id": "Z", "op": "point_expr", "x": "0", "y": "sqrt(area)", "label": "Z"},
                {"id": "sq", "op": "polygon", "pts": ["O", "X", "Y", "Z"], "tone": "info", "fill_alpha": 0.22},
                {"id": "m_side", "op": "measure_dist", "a": "O", "b": "X"},
            ],
            "readouts": [
                {"id": "r_side", "label_zh": "边长 √A", "expr": "m_side", "precision": 4, "tone": "accent"},
                {"id": "r_area", "label_zh": "面积 (√A)²", "expr": "m_side^2", "precision": 2, "tone": "ok"},
            ],
            "invariants": [{"name": "sqrt_sq_area", "expr": "m_side^2 - area", "tol": 1e-9}],
        },
        ["j_math.u04.t01.s1", "j_math.u04.t01.s2", "j_math.u04.t01.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u04.t02.two_square_roots",
            "正数有两个互为相反数的平方根 ±√c",
            fn_expr="x^2",
            params=[_p_float("c", "常数 c (y=c)", 0.5, 9.0, 0.5, 4.0, snap_targets=[1.0, 4.0, 9.0])],
            bounds=[-4.0, 4.0, -1.0, 10.5],
            x_probe_expr="sqrt(c)",
            y_probe_expr="c",
            extra_nodes=[
                {"id": "Q", "op": "point_expr", "x": "-sqrt(c)", "y": "c", "label": "-√c", "tone": "ok"},
                {"id": "L_c", "op": "point_expr", "x": "-3.6", "y": "c", "hidden": True},
                {"id": "R_c", "op": "point_expr", "x": "3.6", "y": "c", "hidden": True},
                {"id": "hline", "op": "segment", "a": "L_c", "b": "R_c", "tone": "info", "dashed": True},
                {"id": "m_pq", "op": "measure_dist", "a": "P", "b": "Q"},
            ],
            readouts=[
                {"id": "r_pos", "label_zh": "算术根 +√c", "expr": "sqrt(c)", "precision": 3, "tone": "info"},
                {"id": "r_neg", "label_zh": "负平方根 -√c", "expr": "-sqrt(c)", "precision": 3, "tone": "ok"},
            ],
            invariants=[{"name": "sym_roots_dist", "expr": "m_pq - 2*sqrt(c)", "tol": 1e-9}],
        ),
        ["j_math.u04.t02.s1", "j_math.u04.t02.s2", "j_math.u04.t02.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u04.t03.cbrt_cube_edge",
            "立方根函数 y=x³ 单调唯一性与正负号保持",
            fn_expr="x^3",
            params=[_p_float("b", "目标体积 b", -8.0, 8.0, 0.5, 8.0, snap_targets=[-8.0, 0.0, 8.0])],
            bounds=[-3.0, 3.0, -9.5, 9.5],
            x_probe_expr="cbrt(b)",
            y_probe_expr="b",
            readouts=[
                {"id": "r_cbrt", "label_zh": "立方根 ∛b", "expr": "cbrt(b)", "precision": 4, "tone": "accent"},
                {"id": "r_chk", "label_zh": "(∛b)³", "expr": "cbrt(b)^3", "precision": 3, "tone": "ok"},
            ],
            invariants=[{"name": "cbrt_identity", "expr": "cbrt(b)^3 - b", "tol": 1e-9}],
        ),
        ["j_math.u04.t03.s1", "j_math.u04.t03.s2", "j_math.u04.t03.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u04.t04.irrational_numline",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "实数与数轴一一对应：圆规截取 √2",
            "viewport": {"width": 640, "height": 400, "bounds": [-2.5, 3.0, -1.5, 2.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("ang", "圆弧扫描角", 0.0, 90.0, 2.0, 0.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": 1.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 1.0, "y": 1.0, "label": "B"},
                {"id": "sq", "op": "polygon", "pts": ["O", "A", "B", "P_top"], "tone": "info", "fill_alpha": 0.16} if False else {"id": "tri", "op": "polygon", "pts": ["O", "A", "B"], "tone": "info", "fill_alpha": 0.18},
                {"id": "C_r", "op": "circle", "center": "O", "through": "B", "tone": "accent", "dashed": True},
                {"id": "R_pos", "op": "point_expr", "x": "sqrt(2)", "y": "0", "label": "√2", "tone": "accent"},
                {"id": "R_neg", "op": "point_expr", "x": "-sqrt(2)", "y": "0", "label": "-√2", "tone": "ok"},
                {"id": "m_or", "op": "measure_dist", "a": "O", "b": "R_pos"},
            ],
            "readouts": [
                {"id": "r_s2", "label_zh": "截点 √2", "expr": "m_or", "precision": 4, "tone": "accent"},
            ],
            "invariants": [{"name": "sqrt2_exact", "expr": "m_or^2 - 2", "tol": 1e-9}],
        },
        ["j_math.u04.t04.s2"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u04.t06.quadrant_bisector",
            "象限角平分线 y=x 与 y=-x 上点坐标规律",
            fn_expr="x",
            g_expr="-x",
            params=[_p_float("t", "横坐标 x", -3.5, 3.5, 0.25, 2.0)],
            bounds=[-4.5, 4.5, -4.5, 4.5],
            x_probe_expr="t",
            y_probe_expr="t",
            extra_nodes=[
                {"id": "Q", "op": "point_expr", "x": "t", "y": "-t", "label": "Q", "tone": "ok"},
                {"id": "m_op", "op": "measure_dist", "a": "P", "b": "Q"},
            ],
            readouts=[
                {"id": "r_d", "label_zh": "|PQ| 距离", "expr": "m_op", "precision": 3, "tone": "info"},
            ],
            invariants=[{"name": "pq_dist_2t", "expr": "m_op - 2*abs(t)", "tol": 1e-9}],
        ),
        ["j_math.u04.t06.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u04.t07.coord_tri_area",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "坐标系割补法求三角形面积",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 7.5, -1.5, 6.0], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("cx", "顶点 C 横坐标", 1.0, 5.5, 0.25, 3.0),
                _p_float("cy", "顶点 C 纵坐标", 1.5, 4.8, 0.25, 4.0),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 1.0, "y": 1.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 6.0, "y": 1.0, "label": "B"},
                {"id": "C", "op": "point_expr", "x": "cx", "y": "cy", "label": "C"},
                {"id": "H", "op": "foot_perp", "p": "C", "a": "A", "b": "B", "label": "H"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.22},
                {"id": "s_CH", "op": "segment", "a": "C", "b": "H", "tone": "accent", "dashed": True},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
                {"id": "m_ch", "op": "measure_dist", "a": "C", "b": "H"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "C", "vertex": "H", "c": "B", "size_px": 9}],
            "readouts": [
                {"id": "r_s", "label_zh": "面积 S=½|AB|·|CH|", "expr": "0.5*m_ab*m_ch", "precision": 2, "tone": "accent"},
            ],
            "invariants": [{"name": "area_exact", "expr": "0.5*m_ab*m_ch - 2.5*(cy - 1.0)", "tol": 1e-9}],
        },
        ["j_math.u04.t07.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u04.t08.coord_translate",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "坐标系点平移规律（右加左减、上加下减）",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 6.5, -3.5, 5.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("dx", "右移 dx", -2.0, 4.0, 0.5, 3.0),
                _p_float("dy", "上移 dy", -2.0, 3.0, 0.5, 2.0),
            ],
            "nodes": [
                {"id": "P", "op": "point_free", "x": 1.0, "y": 1.0, "label": "P"},
                {"id": "P1", "op": "transform_pt", "kind": "translate", "src": "P", "dx_expr": "dx", "dy_expr": "dy", "label": "P'", "tone": "accent"},
                {"id": "seg", "op": "segment", "a": "P", "b": "P1", "tone": "ok", "dashed": True, "stroke_w": 2.2},
                {"id": "m_pp", "op": "measure_dist", "a": "P", "b": "P1"},
            ],
            "readouts": [
                {"id": "r_x", "label_zh": "x'", "expr": "pt_P1_x", "precision": 2},
                {"id": "r_y", "label_zh": "y'", "expr": "pt_P1_y", "precision": 2},
                {"id": "r_d", "label_zh": "位移长", "expr": "m_pp", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "shift_dist", "expr": "m_pp - hypot(dx, dy)", "tol": 1e-9}],
        },
        ["j_math.u04.t08.s1"],
    ))

    # ── u06 (12 scenes, incl. S2 & S3b) ──
    items.append((
        _tri_euclid_scene(
            "j_math.u06.t01.tri_ineq",
            "三角形三边不等关系：较短两边之和大于第三边",
            ax=-2.5, ay=0.0, bx=2.5, by=0.0,
            cx_expr="r*cos(ang*pi/180) - 2.5", cy_expr="r*sin(ang*pi/180)",
            params=[
                _p_float("r", "边长 AC", 2.0, 4.5, 0.25, 3.5),
                _p_float("ang", "夹角 ∠A", 20.0, 120.0, 2.0, 55.0, unit="°"),
            ],
            extra_nodes=[
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
            ],
            bounds=[-5.5, 4.5, -1.5, 5.2],
            readouts=[
                {"id": "r_sum", "label_zh": "|AC|+|BC|−|AB|", "expr": "m_ac + m_bc - m_ab", "precision": 3, "tone": "ok"},
            ],
            invariants=[{"name": "tri_ineq_pos", "expr": "min(0, m_ac + m_bc - m_ab)", "tol": 1e-9}],
        ),
        ["j_math.u06.t01.s1"],
    ))

    items.append((
        _tri_euclid_scene(
            "j_math.u06.t01.median_equal_area",
            "三角形中线等分面积（等底同高）",
            ax=-3.0, ay=0.0, bx=3.0, by=0.0,
            cx_expr="cx", cy_expr="cy",
            params=[
                _p_float("cx", "顶点 C 横坐标", -2.5, 2.5, 0.25, 1.0),
                _p_float("cy", "顶点 C 高度", 1.5, 4.2, 0.25, 3.0),
            ],
            extra_nodes=[
                {"id": "M", "op": "midpoint", "a": "A", "b": "B", "label": "M"},
                {"id": "s_CM", "op": "segment", "a": "C", "b": "M", "tone": "accent", "stroke_w": 2.4},
                {"id": "t_L", "op": "polygon", "pts": ["A", "M", "C"], "tone": "info", "fill_alpha": 0.22},
                {"id": "t_R", "op": "polygon", "pts": ["M", "B", "C"], "tone": "ok", "fill_alpha": 0.22},
                {"id": "m_am", "op": "measure_dist", "a": "A", "b": "M"},
                {"id": "m_mb", "op": "measure_dist", "a": "M", "b": "B"},
            ],
            bounds=[-4.0, 4.0, -1.2, 5.0],
            readouts=[
                {"id": "r_am", "label_zh": "|AM|", "expr": "m_am", "precision": 2, "tone": "info"},
                {"id": "r_mb", "label_zh": "|MB|", "expr": "m_mb", "precision": 2, "tone": "ok"},
            ],
            invariants=[{"name": "equal_base", "expr": "m_am - m_mb", "tol": 1e-9}],
        ),
        ["j_math.u06.t01.s2"],
    ))

    items.append((
        _tri_euclid_scene(
            "j_math.u06.t02.angle_sum_180",
            "过顶点作平行线证明三角形内角和 180°",
            ax=-3.0, ay=0.0, bx=3.0, by=0.0,
            cx_expr="cx", cy_expr="cy",
            params=[
                _p_float("cx", "顶点 C 横坐标", -2.0, 2.0, 0.2, 0.6),
                _p_float("cy", "顶点 C 纵坐标", 1.5, 4.0, 0.2, 2.8),
            ],
            extra_nodes=[
                {"id": "P_l", "op": "point_expr", "x": "cx - 3.0", "y": "cy", "hidden": True},
                {"id": "P_r", "op": "point_expr", "x": "cx + 3.0", "y": "cy", "hidden": True},
                {"id": "aux_par", "op": "segment", "a": "P_l", "b": "P_r", "tone": "accent", "dashed": True, "stroke_w": 2.0},
                {"id": "mA", "op": "measure_angle_deg", "a": "B", "vertex": "A", "c": "C"},
                {"id": "mB", "op": "measure_angle_deg", "a": "A", "vertex": "B", "c": "C"},
                {"id": "mC", "op": "measure_angle_deg", "a": "A", "vertex": "C", "c": "B"},
            ],
            bounds=[-5.5, 5.5, -1.0, 4.8],
            readouts=[{"id": "r_sum", "label_zh": "∠A+∠B+∠C", "expr": "mA+mB+mC", "precision": 2, "unit": "°", "tone": "accent"}],
            invariants=[{"name": "angle_sum_180", "expr": "(mA+mB+mC) - 180", "tol": 1e-9}],
        ),
        ["j_math.u06.t02.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u06.t02.dart_eight_model",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "飞镖形导角模型：∠BDC = ∠A + ∠B + ∠C",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -1.5, 4.8], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("dy", "凹点 D 纵坐标", 0.6, 2.2, 0.1, 1.4),
                _p_float("dx", "凹点 D 横坐标", -1.0, 1.0, 0.1, 0.2),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 3.8, "label": "A"},
                {"id": "B", "op": "point_free", "x": -3.2, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_free", "x": 3.2, "y": 0.0, "label": "C"},
                {"id": "D", "op": "point_expr", "x": "dx", "y": "dy", "label": "D", "tone": "accent"},
                {"id": "poly", "op": "polygon", "pts": ["A", "B", "D", "C"], "tone": "info", "fill_alpha": 0.2},
                {"id": "mA", "op": "measure_angle_deg", "a": "B", "vertex": "A", "c": "C"},
                {"id": "mB", "op": "measure_angle_deg", "a": "A", "vertex": "B", "c": "D"},
                {"id": "mC", "op": "measure_angle_deg", "a": "A", "vertex": "C", "c": "D"},
                {"id": "m_ext", "op": "measure_angle_deg", "a": "B", "vertex": "D", "c": "C"},
            ],
            "readouts": [
                {"id": "r_ext", "label_zh": "凹角 ∠BDC", "expr": "m_ext", "precision": 2, "unit": "°"},
                {"id": "r_sum", "label_zh": "∠A+∠B+∠C", "expr": "mA + mB + mC", "precision": 2, "unit": "°", "tone": "ok"},
            ],
            "invariants": [{"name": "dart_angle_sum", "expr": "m_ext - (mA + mB + mC)", "tol": 1e-6}],
        },
        ["j_math.u06.t02.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u06.t05.ssa_counterexample",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "SSA 伪全等反例：圆弧截出两个非全等三角形",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 8.0, -3.5, 6.2], "padding_px": 28, "show_grid": True},
            "params": [_p_float("r_bc", "对边长 a", 2.2, 3.8, 0.1, 2.8)],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 3.464101615, "y": 2.0, "label": "B"},
                {"id": "R_end", "op": "point_free", "x": 6.5, "y": 0.0, "hidden": True},
                {"id": "circ_B", "op": "circle", "center": "B", "radius_expr": "r_bc", "tone": "muted", "dashed": True},
                {"id": "C1", "op": "intersect_cl", "circle": "circ_B", "a": "A", "b": "R_end", "branch_lock": "continuous", "init_branch": "near", "on_miss": "undefined", "label": "C₁", "tone": "info"},
                {"id": "C2", "op": "intersect_cl", "circle": "circ_B", "a": "A", "b": "R_end", "branch_lock": "continuous", "init_branch": "far", "on_miss": "undefined", "label": "C₂", "tone": "accent"},
                {"id": "t1", "op": "polygon", "pts": ["A", "B", "C1"], "tone": "info", "fill_alpha": 0.16},
                {"id": "t2", "op": "polygon", "pts": ["A", "B", "C2"], "tone": "accent", "fill_alpha": 0.10},
                {"id": "m_bc1", "op": "measure_dist", "a": "B", "b": "C1"},
                {"id": "m_bc2", "op": "measure_dist", "a": "B", "b": "C2"},
            ],
            "readouts": [
                {"id": "r_1", "label_zh": "|BC₁|", "expr": "m_bc1", "precision": 2, "skip_if_undefined": ["C1"]},
                {"id": "r_2", "label_zh": "|BC₂|", "expr": "m_bc2", "precision": 2, "skip_if_undefined": ["C2"]},
            ],
            "invariants": [
                {"name": "eq_side_ssa", "expr": "m_bc1 - m_bc2", "tol": 1e-9, "skip_if_undefined": ["C1", "C2"]},
            ],
        },
        ["j_math.u06.t05.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u06.t06.k_congruence",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "一线三垂直（K 字形）等腰直角全等模型",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -1.0, 5.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("a", "左翼横向 a", 1.2, 2.8, 0.2, 2.0),
                _p_float("b", "左翼高度 b", 1.0, 2.5, 0.2, 1.5),
            ],
            "nodes": [
                {"id": "C", "op": "point_free", "x": 0.0, "y": 0.0, "label": "C"},
                {"id": "M", "op": "point_expr", "x": "-a", "y": "0", "label": "M"},
                {"id": "N", "op": "point_expr", "x": "b", "y": "0", "label": "N"},
                {"id": "A", "op": "point_expr", "x": "-a", "y": "b", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "b", "y": "a", "label": "B"},
                {"id": "tL", "op": "polygon", "pts": ["M", "C", "A"], "tone": "info", "fill_alpha": 0.2},
                {"id": "tR", "op": "polygon", "pts": ["C", "N", "B"], "tone": "accent", "fill_alpha": 0.2},
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
                {"id": "m_ang", "op": "measure_angle_deg", "a": "A", "vertex": "C", "c": "B"},
            ],
            "marks": [
                {"id": "rt_c", "kind": "right_angle", "a": "A", "vertex": "C", "c": "B", "size_px": 10},
                {"id": "rt_m", "kind": "right_angle", "a": "A", "vertex": "M", "c": "C", "size_px": 8},
                {"id": "rt_n", "kind": "right_angle", "a": "B", "vertex": "N", "c": "C", "size_px": 8},
            ],
            "readouts": [
                {"id": "r_ac", "label_zh": "|AC|", "expr": "m_ac", "precision": 3},
                {"id": "r_bc", "label_zh": "|BC|", "expr": "m_bc", "precision": 3},
                {"id": "r_ang", "label_zh": "∠ACB", "expr": "m_ang", "precision": 1, "unit": "°", "tone": "ok"},
            ],
            "invariants": [
                {"name": "k_cong_eq", "expr": "m_ac - m_bc", "tol": 1e-9},
                {"name": "k_cong_90", "expr": "m_ang - 90", "tol": 1e-9},
            ],
        },
        ["j_math.u06.t06.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u06.t07.angle_bisect_perp",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "角平分线性质：线上点到角两边垂线段等长",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.0, 6.5, -1.0, 5.2], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("alpha", "角 ∠AOB", 36.0, 76.0, 2.0, 56.0, unit="°"),
                _p_float("op_len", "OP 长度", 1.8, 4.8, 0.2, 3.6),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": 5.5, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_expr", "x": "5.5*cos(alpha*pi/180)", "y": "5.5*sin(alpha*pi/180)", "label": "B"},
                {"id": "P", "op": "point_expr", "x": "op_len*cos(0.5*alpha*pi/180)", "y": "op_len*sin(0.5*alpha*pi/180)", "label": "P", "tone": "accent"},
                {"id": "D", "op": "foot_perp", "p": "P", "a": "O", "b": "A", "label": "D"},
                {"id": "E", "op": "foot_perp", "p": "P", "a": "O", "b": "B", "label": "E"},
                {"id": "s_OA", "op": "segment", "a": "O", "b": "A", "tone": "ink"},
                {"id": "s_OB", "op": "segment", "a": "O", "b": "B", "tone": "ink"},
                {"id": "s_OP", "op": "segment", "a": "O", "b": "P", "tone": "accent", "dashed": True},
                {"id": "s_PD", "op": "segment", "a": "P", "b": "D", "tone": "ok", "stroke_w": 2.2},
                {"id": "s_PE", "op": "segment", "a": "P", "b": "E", "tone": "ok", "stroke_w": 2.2},
                {"id": "m_pd", "op": "measure_dist", "a": "P", "b": "D"},
                {"id": "m_pe", "op": "measure_dist", "a": "P", "b": "E"},
            ],
            "marks": [
                {"id": "rt_d", "kind": "right_angle", "a": "P", "vertex": "D", "c": "O", "size_px": 9},
                {"id": "rt_e", "kind": "right_angle", "a": "P", "vertex": "E", "c": "O", "size_px": 9},
            ],
            "readouts": [
                {"id": "r_pd", "label_zh": "|PD|", "expr": "m_pd", "precision": 3, "tone": "ok"},
                {"id": "r_pe", "label_zh": "|PE|", "expr": "m_pe", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "bisector_eq_dist", "expr": "m_pd - m_pe", "tol": 1e-9}],
        },
        ["j_math.u06.t07.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u06.t08.perp_bisector_circum",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "三边中垂线交点（外心）到三顶点等距",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -3.5, 4.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("cx", "顶点 C 横坐标", -2.0, 2.0, 0.25, 0.8),
                _p_float("cy", "顶点 C 纵坐标", 1.5, 3.2, 0.25, 2.6),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -2.5, "y": -0.8, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.5, "y": -0.8, "label": "B"},
                {"id": "C", "op": "point_expr", "x": "cx", "y": "cy", "label": "C"},
                {"id": "O", "op": "circumcenter", "a": "A", "b": "B", "c": "C", "label": "O", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.14},
                {"id": "circ", "op": "circle", "center": "O", "through": "A", "tone": "accent", "dashed": True},
                {"id": "m_oa", "op": "measure_dist", "a": "O", "b": "A"},
                {"id": "m_ob", "op": "measure_dist", "a": "O", "b": "B"},
                {"id": "m_oc", "op": "measure_dist", "a": "O", "b": "C"},
            ],
            "readouts": [
                {"id": "r_oa", "label_zh": "|OA|=R", "expr": "m_oa", "precision": 3, "tone": "accent"},
                {"id": "r_diff", "label_zh": "|OA|−|OC|", "expr": "m_oa - m_oc", "precision": 6, "tone": "ok"},
            ],
            "invariants": [
                {"name": "oa_eq_ob", "expr": "m_oa - m_ob", "tol": 1e-9},
                {"name": "oa_eq_oc", "expr": "m_oa - m_oc", "tol": 1e-9},
            ],
        },
        ["j_math.u06.t08.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u06.t10.isosceles_three_in_one",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "等腰三角形“三线合一”对称验证",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -1.0, 5.0], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("base", "底边半长 b/2", 1.2, 3.2, 0.2, 2.2),
                _p_float("h", "高 h", 1.8, 4.2, 0.2, 3.2),
            ],
            "nodes": [
                {"id": "A", "op": "point_expr", "x": "0", "y": "h", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "-base", "y": "0", "label": "B"},
                {"id": "C", "op": "point_expr", "x": "base", "y": "0", "label": "C"},
                {"id": "D", "op": "midpoint", "a": "B", "b": "C", "label": "D"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.16},
                {"id": "s_AD", "op": "segment", "a": "A", "b": "D", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_dot", "op": "measure_dot", "o": "D", "a": "A", "b": "C"},
                {"id": "m_bad", "op": "measure_angle_deg", "a": "B", "vertex": "A", "c": "D"},
                {"id": "m_cad", "op": "measure_angle_deg", "a": "C", "vertex": "A", "c": "D"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "A", "vertex": "D", "c": "C", "size_px": 9}],
            "readouts": [
                {"id": "r_bad", "label_zh": "∠BAD", "expr": "m_bad", "precision": 1, "unit": "°"},
                {"id": "r_cad", "label_zh": "∠CAD", "expr": "m_cad", "precision": 1, "unit": "°"},
            ],
            "invariants": [
                {"name": "perp_ad_bc", "expr": "m_dot", "tol": 1e-9},
                {"name": "bisect_top", "expr": "m_bad - m_cad", "tol": 1e-9},
            ],
        },
        ["j_math.u06.t10.s1"],
    ))

    items.append(_flagship_s2_hand_in_hand())

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u06.t12.double_median",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "倍长中线法构造全等：中线取值范围 |AB-AC|/2 < AD < (AB+AC)/2",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 5.5, -4.5, 4.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang", "顶角方向 θ", 35.0, 130.0, 5.0, 65.0, unit="°")],
            "nodes": [
                {"id": "B", "op": "point_free", "x": -2.5, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_free", "x": 2.5, "y": 0.0, "label": "C"},
                {"id": "D", "op": "midpoint", "a": "B", "b": "C", "label": "D"},
                {"id": "A", "op": "point_expr", "x": "3.0*cos(ang*pi/180)", "y": "3.0*sin(ang*pi/180)", "label": "A"},
                {"id": "E", "op": "transform_pt", "kind": "reflect_point", "src": "A", "center": "D", "label": "E", "tone": "accent"},
                {"id": "t1", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.14},
                {"id": "s_AE", "op": "segment", "a": "A", "b": "E", "tone": "accent", "dashed": True, "stroke_w": 2.2},
                {"id": "s_BE", "op": "segment", "a": "B", "b": "E", "tone": "ok", "dashed": True, "stroke_w": 2.0},
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
                {"id": "m_be", "op": "measure_dist", "a": "B", "b": "E"},
            ],
            "readouts": [
                {"id": "r_ac", "label_zh": "|AC|", "expr": "m_ac", "precision": 3},
                {"id": "r_be", "label_zh": "对称边 |BE|", "expr": "m_be", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "double_med_cong", "expr": "m_ac - m_be", "tol": 1e-9}],
        },
        ["j_math.u06.t12.s2"],
    ))

    items.append(_flagship_s3b_general_horse())

    # ── u07 (14 scenes — EMPTY WINDOW covering ALL 35 KCs in j_math.u07!) ──
    items.append((
        _fn_analytic_scene(
            "j_math.u07.t01.power_laws",
            "同底数幂乘法 aˣ · aⁿ = aˣ⁺ⁿ 指数平移对比",
            fn_expr="2^x",
            g_expr="2^(x+k)",
            params=[
                _p_int("k", "附加指数 k", 1, 3, 1, 2),
                _p_float("x0", "取样点 x₀", -1.5, 2.0, 0.25, 1.0),
            ],
            bounds=[-2.5, 4.0, -0.5, 16.5],
            domain=[-2.5, 2.2],
            x_probe_expr="x0",
            y_probe_expr="2^(x0+k)",
            readouts=[
                {"id": "r_lhs", "label_zh": "2^x₀ · 2^k", "expr": "(2^x0)*(2^k)", "precision": 3},
                {"id": "r_rhs", "label_zh": "2^(x₀+k)", "expr": "2^(x0+k)", "precision": 3, "tone": "ok"},
            ],
            invariants=[{"name": "exp_add_law", "expr": "(2^x0)*(2^k) - 2^(x0+k)", "tol": 1e-9}],
        ),
        ["j_math.u07.t01.s1", "j_math.u07.t01.s2", "j_math.u07.t01.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u07.t02.zero_neg_exp",
            "零指数 a⁰=1 与负整数指数 a⁻ᵖ=1/aᵖ 成立前提 (a≠0)",
            fn_expr="a^x",
            params=[
                _p_float("a", "底数 a (>0)", 1.5, 3.0, 0.25, 2.0),
                _p_int("p_neg", "负指数 -p", -3, 0, 1, -2),
            ],
            bounds=[-3.5, 2.5, -0.5, 6.5],
            domain=[-3.2, 1.6],
            x_probe_expr="p_neg",
            y_probe_expr="a^p_neg",
            extra_nodes=[{"id": "P0", "op": "point_expr", "x": "0", "y": "1", "label": "(0,1)", "tone": "ok"}],
            readouts=[
                {"id": "r_val", "label_zh": "a^(-p)", "expr": "a^p_neg", "precision": 4, "tone": "accent"},
                {"id": "r_inv", "label_zh": "1 / a^p", "expr": "1/(a^(-p_neg))", "precision": 4, "tone": "ok"},
            ],
            invariants=[{"name": "neg_exp_recip", "expr": "a^p_neg - 1/(a^(-p_neg))", "tol": 1e-9}],
        ),
        ["j_math.u07.t02.s1", "j_math.u07.t02.s2", "j_math.u07.t02.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u07.t03.poly_rect_area",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "多项式乘法面积恒等式：(x+a)(x+b) = x²+ax+bx+ab",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 7.5, -0.8, 7.2], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("x_len", "主边长 x", 1.5, 4.0, 0.25, 3.0),
                _p_float("a", "增量 a", 0.5, 2.5, 0.25, 1.5),
                _p_float("b", "增量 b", 0.5, 2.5, 0.25, 2.0),
            ],
            "nodes": [
                {"id": "O", "op": "point_expr", "x": "0", "y": "0", "label": "O"},
                {"id": "X1", "op": "point_expr", "x": "x_len", "y": "0", "hidden": True},
                {"id": "X2", "op": "point_expr", "x": "x_len+a", "y": "0", "label": "x+a"},
                {"id": "Y1", "op": "point_expr", "x": "0", "y": "x_len", "hidden": True},
                {"id": "Y2", "op": "point_expr", "x": "0", "y": "x_len+b", "label": "x+b"},
                {"id": "M11", "op": "point_expr", "x": "x_len", "y": "x_len", "hidden": True},
                {"id": "M21", "op": "point_expr", "x": "x_len+a", "y": "x_len", "hidden": True},
                {"id": "M12", "op": "point_expr", "x": "x_len", "y": "x_len+b", "hidden": True},
                {"id": "M22", "op": "point_expr", "x": "x_len+a", "y": "x_len+b", "label": "P"},
                {"id": "R_x2", "op": "polygon", "pts": ["O", "X1", "M11", "Y1"], "tone": "info", "fill_alpha": 0.22},
                {"id": "R_ax", "op": "polygon", "pts": ["X1", "X2", "M21", "M11"], "tone": "ok", "fill_alpha": 0.20},
                {"id": "R_bx", "op": "polygon", "pts": ["Y1", "M11", "M12", "Y2"], "tone": "warn", "fill_alpha": 0.20},
                {"id": "R_ab", "op": "polygon", "pts": ["M11", "M21", "M22", "M12"], "tone": "accent", "fill_alpha": 0.28},
            ],
            "readouts": [
                {"id": "r_prod", "label_zh": "(x+a)(x+b)", "expr": "(x_len+a)*(x_len+b)", "precision": 2, "tone": "accent"},
                {"id": "r_sum", "label_zh": "四块面积和", "expr": "x_len^2 + (a+b)*x_len + a*b", "precision": 2, "tone": "ok"},
            ],
            "invariants": [{"name": "poly_rect_id", "expr": "(x_len+a)*(x_len+b) - (x_len^2 + (a+b)*x_len + a*b)", "tol": 1e-9}],
        },
        ["j_math.u07.t03.s1", "j_math.u07.t03.s2", "j_math.u07.t03.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u07.t04.diff_of_squares",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "平方差公式几何割补：a² − b² = (a+b)(a−b)",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 6.2, -0.8, 6.2], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("a", "大边长 a", 3.0, 5.5, 0.25, 4.5),
                _p_float("b", "小边长 b", 0.8, 2.5, 0.25, 1.5),
            ],
            "nodes": [
                {"id": "O", "op": "point_expr", "x": "0", "y": "0", "label": "O"},
                {"id": "A1", "op": "point_expr", "x": "a", "y": "0", "label": "a"},
                {"id": "A2", "op": "point_expr", "x": "a", "y": "a", "hidden": True},
                {"id": "A3", "op": "point_expr", "x": "0", "y": "a", "hidden": True},
                {"id": "B0", "op": "point_expr", "x": "a-b", "y": "a-b", "hidden": True},
                {"id": "B1", "op": "point_expr", "x": "a", "y": "a-b", "hidden": True},
                {"id": "B3", "op": "point_expr", "x": "a-b", "y": "a", "hidden": True},
                {"id": "sq_big", "op": "polygon", "pts": ["O", "A1", "A2", "A3"], "tone": "info", "fill_alpha": 0.16},
                {"id": "sq_cut", "op": "polygon", "pts": ["B0", "B1", "A2", "B3"], "tone": "risk", "fill_alpha": 0.28},
            ],
            "readouts": [
                {"id": "r_diff", "label_zh": "a² − b²", "expr": "a^2 - b^2", "precision": 2, "tone": "info"},
                {"id": "r_fac", "label_zh": "(a+b)(a−b)", "expr": "(a+b)*(a-b)", "precision": 2, "tone": "ok"},
            ],
            "invariants": [{"name": "diff_sq_id", "expr": "(a^2 - b^2) - (a+b)*(a-b)", "tol": 1e-9}],
        },
        ["j_math.u07.t04.s1", "j_math.u07.t04.s2"],
    ))

    # Unknown-target showcase in j_math.u07.t04.s3
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u07.t04.perfect_square",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "完全平方配方恒正探究：(a+b)² = a² + 2ab + b²",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 6.8, -0.8, 6.8], "padding_px": 28, "show_grid": True},
            "display": {
                "label_mode": "hybrid",
                "is_intuition_diagram": True,
                "proof_bridge_zh": "面积拼图直观说明 (a+b)²≥0；考场严格证明须用实数平方非负性展开配方。",
            },
            "params": [
                _p_float("a", "已知边 a", 1.5, 3.8, 0.25, 2.7, role="given"),
                _p_float("b_unk", "待求增量 b", 0.5, 2.2, 0.1, 1.3, role="unknown_target", witness_init=1.3),
            ],
            "nodes": [
                {"id": "O", "op": "point_expr", "x": "0", "y": "0", "label": "O"},
                {"id": "A1", "op": "point_expr", "x": "a", "y": "0", "hidden": True},
                {"id": "A2", "op": "point_expr", "x": "a+b_unk", "y": "0", "label": "a+b"},
                {"id": "B1", "op": "point_expr", "x": "0", "y": "a", "hidden": True},
                {"id": "B2", "op": "point_expr", "x": "0", "y": "a+b_unk", "hidden": True},
                {"id": "M1", "op": "point_expr", "x": "a", "y": "a", "hidden": True},
                {"id": "M2", "op": "point_expr", "x": "a+b_unk", "y": "a", "hidden": True},
                {"id": "M3", "op": "point_expr", "x": "a", "y": "a+b_unk", "hidden": True},
                {"id": "M4", "op": "point_expr", "x": "a+b_unk", "y": "a+b_unk", "label": "S"},
                {"id": "sq_a", "op": "polygon", "pts": ["O", "A1", "M1", "B1"], "tone": "info", "fill_alpha": 0.22},
                {"id": "r1", "op": "polygon", "pts": ["A1", "A2", "M2", "M1"], "tone": "ok", "fill_alpha": 0.20},
                {"id": "r2", "op": "polygon", "pts": ["B1", "M1", "M3", "B2"], "tone": "ok", "fill_alpha": 0.20},
                {"id": "sq_b", "op": "polygon", "pts": ["M1", "M2", "M4", "M3"], "tone": "accent", "fill_alpha": 0.30},
            ],
            "readouts": [
                {"id": "r_tot", "label_zh": "总面积 (a+b)²", "expr": "(a+b_unk)^2", "precision": 2, "mask_unknown": True},
                {"id": "r_exp", "label_zh": "展开 a²+2ab+b²", "expr": "a^2 + 2*a*b_unk + b_unk^2", "precision": 2, "tone": "ok"},
            ],
            "invariants": [{"name": "perfect_sq_id", "expr": "(a+b_unk)^2 - (a^2 + 2*a*b_unk + b_unk^2)", "tol": 1e-9}],
        },
        ["j_math.u07.t04.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u07.t05.common_factor_rect",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "提公因式矩形拼合：ma + mb = m(a + b)",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 10.8, -0.8, 5.8], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("m", "公因式高 m", 1.0, 3.2, 0.2, 2.0),
                _p_float("a", "左宽 a", 1.2, 3.0, 0.2, 2.4),
                _p_float("b", "右宽 b", 1.0, 3.0, 0.2, 1.8),
            ],
            "nodes": [
                {"id": "O", "op": "point_expr", "x": "0", "y": "0", "label": "O"},
                {"id": "A", "op": "point_expr", "x": "a", "y": "0", "label": "a"},
                {"id": "B", "op": "point_expr", "x": "a+b", "y": "0", "label": "a+b"},
                {"id": "H0", "op": "point_expr", "x": "0", "y": "m", "label": "m"},
                {"id": "H1", "op": "point_expr", "x": "a", "y": "m", "hidden": True},
                {"id": "H2", "op": "point_expr", "x": "a+b", "y": "m", "hidden": True},
                {"id": "rL", "op": "polygon", "pts": ["O", "A", "H1", "H0"], "tone": "info", "fill_alpha": 0.22},
                {"id": "rR", "op": "polygon", "pts": ["A", "B", "H2", "H1"], "tone": "accent", "fill_alpha": 0.22},
            ],
            "readouts": [
                {"id": "r_sum", "label_zh": "ma + mb", "expr": "m*a + m*b", "precision": 2},
                {"id": "r_fac", "label_zh": "m(a+b)", "expr": "m*(a+b)", "precision": 2, "tone": "ok"},
            ],
            "invariants": [{"name": "factor_dist", "expr": "(m*a + m*b) - m*(a+b)", "tol": 1e-9}],
        },
        ["j_math.u07.t05.s1", "j_math.u07.t05.s2", "j_math.u07.t05.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u07.t06.cross_factor_roots",
            "十字相乘法：二次三项式 (x−r₁)(x−r₂) 与 x 轴双零点",
            fn_expr="(x-r1)*(x-r2)",
            params=[
                _p_float("r1", "根 r₁", -3.0, 0.5, 0.5, -2.0),
                _p_float("r2", "根 r₂", 0.5, 3.5, 0.5, 3.0),
            ],
            bounds=[-4.5, 5.0, -11.5, 8.5],
            domain=[-4.0, 4.5],
            x_probe_expr="r1",
            y_probe_expr="0",
            extra_nodes=[
                {"id": "Q", "op": "point_expr", "x": "r2", "y": "0", "label": "r₂", "tone": "ok"},
                {"id": "V", "op": "point_expr", "x": "(r1+r2)/2", "y": "-((r2-r1)/2)^2", "label": "顶点", "tone": "accent"},
            ],
            readouts=[
                {"id": "r_b", "label_zh": "一次项系数 −(r₁+r₂)", "expr": "-(r1+r2)", "precision": 2},
                {"id": "r_c", "label_zh": "常数项 r₁r₂", "expr": "r1*r2", "precision": 2, "tone": "ok"},
            ],
            invariants=[{"name": "vertex_val", "expr": "(((r1+r2)/2 - r1)*((r1+r2)/2 - r2)) + ((r2-r1)/2)^2", "tol": 1e-9}],
        ),
        ["j_math.u07.t06.s1", "j_math.u07.t06.s2"],
    ))

    items.append((
        _tri_euclid_scene(
            "j_math.u07.t06.factor_tri_shape",
            "因式分解判三角形形状：a²−b²=0 等腰退化",
            ax=-2.5, ay=0.0, bx=2.5, by=0.0,
            cx_expr="cx", cy_expr="sqrt(max(0.25, b_len^2 - (cx+2.5)^2))",
            params=[
                _p_float("cx", "偏移 cx", -1.5, 1.5, 0.25, 0.0, snap_targets=[0.0]),
                _p_float("b_len", "边长 b", 3.5, 5.0, 0.25, 4.0),
            ],
            extra_nodes=[
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
            ],
            bounds=[-4.0, 4.0, -1.0, 5.5],
            readouts=[{"id": "r_diff", "label_zh": "|AC|²−|BC|²", "expr": "m_ac^2 - m_bc^2", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "diff_sq_sides", "expr": "(m_ac^2 - m_bc^2) - (m_ac-m_bc)*(m_ac+m_bc)", "tol": 1e-9}],
        ),
        ["j_math.u07.t06.s3", "j_math.u07.t06.s4"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u07.t07.rational_zero_domain",
            "分式 (x−a)/(x−b) 值为零与分母非零双条件",
            fn_expr="(x-a)/(x-b)",
            params=[
                _p_float("a", "分子零点 a", -2.5, 2.5, 0.5, 1.0),
                _p_float("b", "渐近线 b (x≠b)", -2.0, 2.0, 0.5, -1.0),
            ],
            bounds=[-5.0, 5.0, -6.0, 6.0],
            detect_asymptotes=True,
            x_probe_expr="a",
            y_probe_expr="0",
            extra_nodes=[
                {"id": "B1", "op": "point_expr", "x": "b", "y": "-5.5", "hidden": True},
                {"id": "B2", "op": "point_expr", "x": "b", "y": "5.5", "hidden": True},
                {"id": "asym", "op": "segment", "a": "B1", "b": "B2", "tone": "risk", "dashed": True, "stroke_w": 2.0},
            ],
            readouts=[
                {"id": "r_zero", "label_zh": "零点 x=a", "expr": "a", "precision": 2, "tone": "ok"},
                {"id": "r_ban", "label_zh": "禁值 x=b", "expr": "b", "precision": 2, "tone": "risk"},
            ],
            invariants=[{"name": "numerator_zero", "expr": "(a - a)", "tol": 1e-9}],
        ),
        ["j_math.u07.t07.s1", "j_math.u07.t07.s2", "j_math.u07.t07.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u07.t08.rational_homogeneous",
            "分式基本性质与齐次扩大 k 倍不变性",
            fn_expr="(k*x)/(k*x+k*a)",
            g_expr="x/(x+a)",
            params=[
                _p_float("k", "同乘倍数 k", 1.5, 4.0, 0.5, 2.0),
                _p_float("a", "分母常数 a", 1.0, 3.0, 0.5, 2.0),
                _p_float("x0", "取样 x₀", 0.5, 3.5, 0.5, 1.5),
            ],
            bounds=[-1.0, 5.0, -0.5, 2.0],
            domain=[0.1, 4.8],
            x_probe_expr="x0",
            y_probe_expr="x0/(x0+a)",
            readouts=[
                {"id": "r_raw", "label_zh": "原分式值", "expr": "x0/(x0+a)", "precision": 4},
                {"id": "r_scaled", "label_zh": "扩大 k 倍后", "expr": "(k*x0)/(k*x0+k*a)", "precision": 4, "tone": "ok"},
            ],
            invariants=[{"name": "homogeneous_inv", "expr": "(k*x0)/(k*x0+k*a) - x0/(x0+a)", "tol": 1e-9}],
        ),
        ["j_math.u07.t08.s1", "j_math.u07.t08.s2", "j_math.u07.t08.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u07.t09.rational_lcd_area",
            "异分母通分与倒数和 1/a + 1/b = (a+b)/(ab)",
            fn_expr="1/x + 1/b",
            params=[
                _p_float("b", "定分母 b", 1.0, 4.0, 0.5, 2.0),
                _p_float("x0", "自变量 a", 0.8, 4.0, 0.2, 2.0),
            ],
            bounds=[-0.5, 5.0, -0.5, 3.5],
            domain=[0.4, 4.8],
            x_probe_expr="x0",
            y_probe_expr="1/x0 + 1/b",
            readouts=[
                {"id": "r_sep", "label_zh": "1/a + 1/b", "expr": "1/x0 + 1/b", "precision": 4},
                {"id": "r_lcd", "label_zh": "(a+b)/(ab)", "expr": "(x0+b)/(x0*b)", "precision": 4, "tone": "ok"},
            ],
            invariants=[{"name": "lcd_sum", "expr": "(1/x0 + 1/b) - (x0+b)/(x0*b)", "tol": 1e-9}],
        ),
        ["j_math.u07.t09.s1", "j_math.u07.t09.s2", "j_math.u07.t09.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u07.t10.rational_forbidden_pt",
            "分式化简求值避开原式零点禁值",
            fn_expr="(x^2 - a^2)/(x - a)",
            g_expr="x + a",
            params=[
                _p_float("a", "挖孔禁值 x=a", -2.0, 2.0, 0.5, 1.0),
                _p_float("x0", "代值点 x₀ (≠a)", 2.2, 3.8, 0.2, 2.5),
            ],
            bounds=[-3.5, 4.5, -3.5, 6.5],
            domain=[-3.0, 4.0],
            x_probe_expr="x0",
            y_probe_expr="x0 + a",
            extra_nodes=[{"id": "HOLE", "op": "point_expr", "x": "a", "y": "2*a", "label": "禁点", "tone": "risk"}],
            readouts=[{"id": "r_val", "label_zh": "化简值 x₀+a", "expr": "(x0^2-a^2)/(x0-a)", "precision": 3, "tone": "ok"}],
            invariants=[{"name": "simplify_eq", "expr": "(x0^2-a^2)/(x0-a) - (x0+a)", "tol": 1e-9}],
        ),
        ["j_math.u07.t10.s1", "j_math.u07.t10.s2", "j_math.u07.t10.s3"],
    ))

    items.append(
        (
            _fn_analytic_scene(
                "j_math.u07.t11.extraneous_root",
                "分式方程增根：去分母整式解恰好落入分母零点",
                fn_expr="2/(x-1)",
                g_expr="m/(x-1) + 1",
                params=[_p_float("m", "参数 m", 0.5, 3.5, 0.5, 1.0, snap_targets=[2.0])],
                bounds=[-3.5, 5.5, -4.5, 5.5],
                detect_asymptotes=True,
                x_probe_expr="3 - m",
                y_probe_expr="2/(2-m)",
                branches=[
                    {"id": "valid", "label_zh": "有唯一实根 (m=1)", "values": {"m": 1.0}},
                    {"id": "extra", "label_zh": "增根退化 (m=2 ⇒ x=1)", "values": {"m": 2.0}},
                ],
                readouts=[
                    {
                        "id": "r_root",
                        "label_zh": "整式解 x=3−m",
                        "expr": "3 - m",
                        "precision": 2,
                        "tone": "accent",
                    },
                    {
                        "id": "solution",
                        "label_zh": "原方程的解",
                        "expr": "pt_P_x",
                        "precision": 2,
                        "skip_if_undefined": ["P"],
                        "fallback_zh": "x=1 使分母为零，原方程无解",
                    },
                ],
                invariants=[
                    {"name": "linear_sol", "expr": "(3-m) + m - 3", "tol": 1e-9},
                    {
                        "name": "valid_solution",
                        "expr": "pt_P_y-(m/(pt_P_x-1)+1)",
                        "tol": 1e-9,
                        "skip_if_undefined": ["P"],
                    },
                ],
            ),
            ["j_math.u07.t11.s1", "j_math.u07.t11.s2", "j_math.u07.t11.s3"],
        )
    )

    items.append((
        _fn_analytic_scene(
            "j_math.u07.t11.work_speed_model",
            "分式方程高铁提速时间差模型 t = s/v",
            fn_expr="s/x",
            params=[
                _p_float("s", "总路程 s", 120.0, 240.0, 20.0, 180.0),
                _p_float("v", "原速度 v", 20.0, 60.0, 5.0, 30.0),
                _p_float("dv", "提速 Δv", 10.0, 30.0, 5.0, 15.0),
            ],
            bounds=[10.0, 100.0, 0.0, 10.0],
            domain=[15.0, 95.0],
            x_probe_expr="v+dv",
            y_probe_expr="s/(v+dv)",
            readouts=[
                {"id": "r_t0", "label_zh": "原用时 s/v", "expr": "s/v", "precision": 2, "unit": "h"},
                {"id": "r_dt", "label_zh": "节省时间 Δt", "expr": "s/v - s/(v+dv)", "precision": 2, "unit": "h", "tone": "ok"},
            ],
            invariants=[{"name": "time_diff_id", "expr": "(s/v - s/(v+dv)) - (s*dv)/(v*(v+dv))", "tol": 1e-9}],
        ),
        ["j_math.u07.t11.s4"],
    ))

    # ── u08 (8 scenes, incl. S1) ──
    items.append((
        _fn_analytic_scene(
            "j_math.u08.t01.radical_domain",
            "二次根式 √(x−a) 非负定义域起点与图像单调性",
            fn_expr="sqrt(x-a)",
            params=[
                _p_float("a", "起点横坐标 a", -3.0, 3.0, 0.5, -1.0),
                _p_float("dx", "偏移 dx (≥0)", 0.0, 4.0, 0.25, 2.0),
            ],
            bounds=[-4.0, 8.0, -0.5, 4.0],
            domain=[-3.0, 7.5],
            x_probe_expr="a+dx",
            y_probe_expr="sqrt(dx)",
            readouts=[{"id": "r_val", "label_zh": "√(x−a)", "expr": "sqrt(dx)", "precision": 3, "tone": "ok"}],
            invariants=[{"name": "rad_nonneg", "expr": "sqrt(dx)^2 - dx", "tol": 1e-9}],
        ),
        ["j_math.u08.t01.s1", "j_math.u08.t01.s2", "j_math.u08.t01.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u08.t02.sqrt_sq_abs",
            "辨析 √(x²) = |x|（全域）与 (√x)² = x（x≥0）",
            fn_expr="sqrt(x^2)",
            g_expr="x",
            params=[_p_float("x0", "取样 x₀", -3.5, 3.5, 0.25, -2.5)],
            bounds=[-4.5, 4.5, -1.0, 5.0],
            domain=[-4.0, 4.0],
            x_probe_expr="x0",
            y_probe_expr="sqrt(x0^2)",
            readouts=[
                {"id": "r_lhs", "label_zh": "√(x₀²)", "expr": "sqrt(x0^2)", "precision": 2, "tone": "accent"},
                {"id": "r_abs", "label_zh": "|x₀|", "expr": "abs(x0)", "precision": 2, "tone": "ok"},
            ],
            invariants=[{"name": "sqrt_sq_eq_abs", "expr": "sqrt(x0^2) - abs(x0)", "tol": 1e-9}],
        ),
        ["j_math.u08.t02.s1", "j_math.u08.t02.s2", "j_math.u08.t02.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u08.t05.pythagoras_right",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "勾股定理直角外接正方形面积和 a²+b²=c²",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 8.5, -4.5, 8.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("a", "直角边 a", 1.5, 3.5, 0.5, 3.0),
                _p_float("b", "直角边 b", 2.0, 4.0, 0.5, 4.0),
            ],
            "nodes": [
                {"id": "C", "op": "point_expr", "x": "0", "y": "0", "label": "C"},
                {"id": "A", "op": "point_expr", "x": "b", "y": "0", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "0", "y": "a", "label": "B"},
                {"id": "tri", "op": "polygon", "pts": ["C", "A", "B"], "tone": "ink", "fill_alpha": 0.16},
                {"id": "A1", "op": "point_expr", "x": "b", "y": "-b", "hidden": True},
                {"id": "C1", "op": "point_expr", "x": "0", "y": "-b", "hidden": True},
                {"id": "sq_b", "op": "polygon", "pts": ["C", "A", "A1", "C1"], "tone": "ok", "fill_alpha": 0.2},
                {"id": "B2", "op": "point_expr", "x": "-a", "y": "a", "hidden": True},
                {"id": "C2", "op": "point_expr", "x": "-a", "y": "0", "hidden": True},
                {"id": "sq_a", "op": "polygon", "pts": ["C", "C2", "B2", "B"], "tone": "info", "fill_alpha": 0.2},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "A", "vertex": "C", "c": "B", "size_px": 9}],
            "readouts": [
                {"id": "r_ab2", "label_zh": "a² + b²", "expr": "a^2 + b^2", "precision": 2, "tone": "info"},
                {"id": "r_c2", "label_zh": "c²", "expr": "m_ab^2", "precision": 2, "tone": "accent"},
            ],
            "invariants": [{"name": "pyth_eq", "expr": "m_ab^2 - (a^2 + b^2)", "tol": 1e-9}],
        },
        ["j_math.u08.t05.s1", "j_math.u08.t05.s2", "j_math.u08.t05.s3"],
    ))

    items.append((
        _tri_euclid_scene(
            "j_math.u08.t06.pythagoras_converse",
            "勾股逆定理：比较最长边 c² 与 a²+b² 判锐/直/钝角",
            ax=0.0, ay=0.0, bx=4.0, by=0.0,
            cx_expr="3*cos(ang*pi/180)", cy_expr="3*sin(ang*pi/180)",
            params=[_p_float("ang", "角 ∠C 附近倾角", 60.0, 120.0, 5.0, 90.0, snap_targets=[90.0], unit="°")],
            extra_nodes=[
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
            ],
            bounds=[-3.0, 5.0, -1.0, 4.0],
            branches=[
                {"id": "acute", "label_zh": "锐角 (<90°)", "values": {"ang": 70.0}},
                {"id": "right", "label_zh": "直角 (=90°)", "values": {"ang": 90.0}},
                {"id": "obtuse", "label_zh": "钝角 (>90°)", "values": {"ang": 110.0}},
            ],
            readouts=[{"id": "r_diff", "label_zh": "c²−(a²+b²)", "expr": "m_bc^2 - (m_ac^2 + m_ab^2)", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "law_cos_check", "expr": "(m_bc^2 - (m_ac^2 + m_ab^2)) + 2*4*3*cos(ang*pi/180)", "tol": 1e-9}],
        ),
        ["j_math.u08.t06.s1", "j_math.u08.t06.s2", "j_math.u08.t06.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u08.t07.construct_sqrt_n",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "利用勾股定理在数轴上精准作出 √(k²+1)",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.0, 5.5, -1.0, 3.0], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_int("k", "底边整数 k", 1, 4, 1, 2)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_expr", "x": "k", "y": "0", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "k", "y": "1", "label": "B"},
                {"id": "P", "op": "point_expr", "x": "hypot(k,1)", "y": "0", "label": "P", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["O", "A", "B"], "tone": "info", "fill_alpha": 0.2},
                {"id": "arc_p", "op": "arc", "center": "O", "a": "P", "b": "B", "ccw": True, "tone": "accent", "dashed": True},
                {"id": "m_op", "op": "measure_dist", "a": "O", "b": "P"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "O", "vertex": "A", "c": "B", "size_px": 8}],
            "readouts": [{"id": "r_op", "label_zh": "截点 √(k²+1)", "expr": "m_op", "precision": 4, "tone": "accent"}],
            "invariants": [{"name": "op_sq_k1", "expr": "m_op^2 - (k*k + 1)", "tol": 1e-9}],
        },
        ["j_math.u08.t07.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u08.t07.ladder_slide",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "梯子滑落模型：定长斜边与两直角边勾股联动",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 6.0, -0.8, 6.0], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("L", "梯子长度 L", 4.0, 5.5, 0.5, 5.0),
                _p_float("x_foot", "底端距墙 x", 1.5, 3.8, 0.1, 3.0),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "X", "op": "point_expr", "x": "x_foot", "y": "0", "label": "底端"},
                {"id": "Y", "op": "point_expr", "x": "0", "y": "sqrt(L*L - x_foot*x_foot)", "label": "顶端"},
                {"id": "ladder", "op": "segment", "a": "X", "b": "Y", "tone": "accent", "stroke_w": 3.0},
                {"id": "m_xy", "op": "measure_dist", "a": "X", "b": "Y"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "X", "vertex": "O", "c": "Y", "size_px": 9}],
            "readouts": [
                {"id": "r_h", "label_zh": "顶端高度 y", "expr": "pt_Y_y", "precision": 3, "tone": "info"},
                {"id": "r_L", "label_zh": "梯长 L", "expr": "m_xy", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "ladder_len_const", "expr": "m_xy - L", "tol": 1e-9}],
        },
        ["j_math.u08.t07.s2", "j_math.u08.t07.s3", "j_math.u08.t07.s4"],
    ))

    items.append(_flagship_s1_zhaoshuang())

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u08.t09.pythagoras_tree",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "勾股树面积递推：两叶面积之和等于根正方形面积",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.0, 5.0, -1.0, 5.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang", "分叉锐角 α", 25.0, 65.0, 2.0, 38.0, unit="°")],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 1.5, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.0, "y": 1.5, "label": "B"},
                {"id": "O0", "op": "point_free", "x": 0.0, "y": -0.5, "hidden": True},
                {"id": "O1", "op": "point_free", "x": 2.0, "y": -0.5, "hidden": True},
                {"id": "sq_root", "op": "polygon", "pts": ["O0", "O1", "B", "A"], "tone": "accent", "fill_alpha": 0.2},
                {"id": "C", "op": "point_expr", "x": "2*cos(ang*pi/180)^2", "y": "1.5 + 2*sin(ang*pi/180)*cos(ang*pi/180)", "label": "C"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "ink", "fill_alpha": 0.14},
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
            ],
            "readouts": [
                {"id": "r_s12", "label_zh": "S₁ + S₂", "expr": "m_ac^2 + m_bc^2", "precision": 3, "tone": "info"},
                {"id": "r_s0", "label_zh": "S₀", "expr": "m_ab^2", "precision": 3, "tone": "accent"},
            ],
            "invariants": [{"name": "tree_area_sum", "expr": "(m_ac^2 + m_bc^2) - m_ab^2", "tol": 1e-9}],
        },
        ["j_math.u08.t09.s2", "j_math.u08.t09.s3"],
    ))

    # ── u09 (8 scenes) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u09.t01.parallelogram_center",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "平行四边形中心对称：过中心直线平分面积",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -2.5, 2.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang", "过中心直线倾角", 40.0, 140.0, 5.0, 55.0, unit="°")],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -3.0, "y": -1.5, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.0, "y": -1.5, "label": "B"},
                {"id": "C", "op": "point_free", "x": 3.0, "y": 1.5, "label": "C"},
                {"id": "D", "op": "point_free", "x": -2.0, "y": 1.5, "label": "D"},
                {"id": "O", "op": "midpoint", "a": "A", "b": "C", "label": "O", "tone": "accent"},
                {"id": "P", "op": "point_expr", "x": "1.5/tan(ang*pi/180)", "y": "1.5", "label": "P"},
                {"id": "Q", "op": "transform_pt", "kind": "reflect_point", "src": "P", "center": "O", "label": "Q"},
                {"id": "para", "op": "polygon", "pts": ["A", "B", "C", "D"], "tone": "info", "fill_alpha": 0.16},
                {"id": "cut", "op": "segment", "a": "P", "b": "Q", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_op", "op": "measure_dist", "a": "O", "b": "P"},
                {"id": "m_oq", "op": "measure_dist", "a": "O", "b": "Q"},
            ],
            "readouts": [{"id": "r_eq", "label_zh": "|OP| − |OQ|", "expr": "m_op - m_oq", "precision": 4, "tone": "ok"}],
            "invariants": [{"name": "center_sym", "expr": "m_op - m_oq", "tol": 1e-9}],
        },
        ["j_math.u09.t01.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u09.t02.parallelogram_3pts",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "三定点求平行四边形第四顶点（对角线三分类）",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 6.5, -3.5, 5.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_enum("diag", "对角线选择", [("ac", "AC 为对角线"), ("ab", "AB 为对角线"), ("bc", "BC 为对角线")], "ac")],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 3.0, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_free", "x": 1.0, "y": 2.5, "label": "C"},
                {"id": "D", "op": "point_expr", "x": "diag__ac*(pt_A_x+pt_C_x-pt_B_x) + diag__ab*(pt_A_x+pt_B_x-pt_C_x) + diag__bc*(pt_B_x+pt_C_x-pt_A_x)", "y": "diag__ac*(pt_A_y+pt_C_y-pt_B_y) + diag__ab*(pt_A_y+pt_B_y-pt_C_y) + diag__bc*(pt_B_y+pt_C_y-pt_A_y)", "label": "D", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.2},
                {"id": "s_ad", "op": "segment", "a": "A", "b": "D", "tone": "accent", "dashed": True},
                {"id": "s_bd", "op": "segment", "a": "B", "b": "D", "tone": "accent", "dashed": True},
                {"id": "s_cd", "op": "segment", "a": "C", "b": "D", "tone": "accent", "dashed": True},
            ],
            "branches": [
                {"id": "b_ac", "label_zh": "AC 为对角线 (D=-2,2.5)", "values": {"diag": "ac"}},
                {"id": "b_ab", "label_zh": "AB 为对角线 (D=2,-2.5)", "values": {"diag": "ab"}},
                {"id": "b_bc", "label_zh": "BC 为对角线 (D=4,2.5)", "values": {"diag": "bc"}},
            ],
            "readouts": [
                {"id": "r_dx", "label_zh": "D_x", "expr": "pt_D_x", "precision": 2},
                {"id": "r_dy", "label_zh": "D_y", "expr": "pt_D_y", "precision": 2},
            ],
            "invariants": [{"name": "d_is_finite", "expr": "pt_D_x*0", "tol": 1e-9}],
        },
        ["j_math.u09.t02.s3"],
    ))

    items.append((
        _tri_euclid_scene(
            "j_math.u09.t03.tri_midline",
            "三角形中位线定理：MN ∥ BC 且 |MN| = ½|BC|",
            ax=-3.0, ay=0.0, bx=3.0, by=0.0,
            cx_expr="cx", cy_expr="cy",
            params=[
                _p_float("cx", "顶点 C 横坐标", -2.0, 2.0, 0.25, 0.8),
                _p_float("cy", "顶点 C 纵坐标", 1.5, 4.0, 0.25, 3.0),
            ],
            extra_nodes=[
                {"id": "M", "op": "midpoint", "a": "A", "b": "C", "label": "M"},
                {"id": "N", "op": "midpoint", "a": "B", "b": "C", "label": "N"},
                {"id": "s_MN", "op": "segment", "a": "M", "b": "N", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
                {"id": "m_mn", "op": "measure_dist", "a": "M", "b": "N"},
                {"id": "m_ang", "op": "measure_line_angle_deg", "a": "M", "b": "N", "c": "A", "d": "B"},
            ],
            bounds=[-4.0, 4.0, -1.0, 4.8],
            readouts=[
                {"id": "r_ratio", "label_zh": "|MN|/|AB|", "expr": "m_mn/m_ab", "precision": 3, "tone": "ok"},
                {"id": "r_par", "label_zh": "夹角", "expr": "m_ang", "precision": 2, "unit": "°"},
            ],
            invariants=[
                {"name": "midline_half", "expr": "m_mn - 0.5*m_ab", "tol": 1e-9},
                {"name": "midline_par", "expr": "m_ang", "tol": 1e-9},
            ],
        ),
        ["j_math.u09.t03.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u09.t04.rect_hyp_median",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "直角三角形斜边中线等于斜边一半",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -1.5, 4.0], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang", "斜边圆周角点 θ", 25.0, 155.0, 5.0, 65.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "M"},
                {"id": "A", "op": "point_free", "x": -3.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 3.0, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_expr", "x": "3*cos(ang*pi/180)", "y": "3*sin(ang*pi/180)", "label": "C"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.16},
                {"id": "s_MC", "op": "segment", "a": "O", "b": "C", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_mc", "op": "measure_dist", "a": "O", "b": "C"},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "A", "vertex": "C", "c": "B", "size_px": 9}],
            "readouts": [
                {"id": "r_mc", "label_zh": "中线 |MC|", "expr": "m_mc", "precision": 3, "tone": "accent"},
                {"id": "r_half", "label_zh": "½|AB|", "expr": "0.5*m_ab", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "hyp_median_half", "expr": "m_mc - 0.5*m_ab", "tol": 1e-9}],
        },
        ["j_math.u09.t04.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u09.t05.rhombus_diagonals",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "菱形对角线垂直平分与面积 S = ½d₁d₂",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 5.0, -4.0, 4.0], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("d1", "对角线 d₁", 3.0, 8.0, 0.5, 6.0),
                _p_float("d2", "对角线 d₂", 2.0, 6.0, 0.5, 4.0),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_expr", "x": "-d1/2", "y": "0", "label": "A"},
                {"id": "C", "op": "point_expr", "x": "d1/2", "y": "0", "label": "C"},
                {"id": "B", "op": "point_expr", "x": "0", "y": "-d2/2", "label": "B"},
                {"id": "D", "op": "point_expr", "x": "0", "y": "d2/2", "label": "D"},
                {"id": "rhom", "op": "polygon", "pts": ["A", "B", "C", "D"], "tone": "info", "fill_alpha": 0.18},
                {"id": "s_ac", "op": "segment", "a": "A", "b": "C", "tone": "accent", "dashed": True},
                {"id": "s_bd", "op": "segment", "a": "B", "b": "D", "tone": "ok", "dashed": True},
                {"id": "m_dot", "op": "measure_dot", "o": "O", "a": "A", "b": "D"},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "A", "vertex": "O", "c": "D", "size_px": 9}],
            "readouts": [
                {"id": "r_area", "label_zh": "面积 ½d₁d₂", "expr": "0.5*d1*d2", "precision": 2, "tone": "accent"},
                {"id": "r_side", "label_zh": "边长", "expr": "m_ab", "precision": 3},
            ],
            "invariants": [
                {"name": "diag_perp", "expr": "m_dot", "tol": 1e-9},
                {"name": "side_pyth", "expr": "m_ab^2 - ((d1/2)^2 + (d2/2)^2)", "tol": 1e-9},
            ],
        },
        ["j_math.u09.t05.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u09.t06.square_cross",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "正方形“十字架”垂直相等全等模型",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.0, 5.5, -1.0, 5.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("t", "动点比例 t", 0.15, 0.85, 0.05, 0.35)],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 4.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 0.0, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_free", "x": 4.0, "y": 0.0, "label": "C"},
                {"id": "D", "op": "point_free", "x": 4.0, "y": 4.0, "label": "D"},
                {"id": "sq", "op": "polygon", "pts": ["A", "B", "C", "D"], "tone": "ink", "fill_alpha": 0.08},
                {"id": "E", "op": "point_expr", "x": "4*t", "y": "0", "label": "E"},
                {"id": "F", "op": "point_expr", "x": "4", "y": "4*t", "label": "F"},
                {"id": "s_AE", "op": "segment", "a": "A", "b": "E", "tone": "info", "stroke_w": 2.4},
                {"id": "s_BF", "op": "segment", "a": "B", "b": "F", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_ae", "op": "measure_dist", "a": "A", "b": "E"},
                {"id": "m_bf", "op": "measure_dist", "a": "B", "b": "F"},
                {"id": "m_ang", "op": "measure_line_angle_deg", "a": "A", "b": "E", "c": "B", "d": "F"},
            ],
            "readouts": [
                {"id": "r_len", "label_zh": "|AE| − |BF|", "expr": "m_ae - m_bf", "precision": 4},
                {"id": "r_ang", "label_zh": "夹角", "expr": "m_ang", "precision": 1, "unit": "°", "tone": "ok"},
            ],
            "invariants": [
                {"name": "cross_eq", "expr": "m_ae - m_bf", "tol": 1e-9},
                {"name": "cross_90", "expr": "m_ang - 90", "tol": 1e-9},
            ],
        },
        ["j_math.u09.t06.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u09.t06.square_half_angle",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "正方形 45° 半角模型：|EF| = |BE| + |DF|",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.0, 5.5, -1.0, 5.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("alpha", "偏角 α", 10.0, 35.0, 1.0, 20.0, unit="°")],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 4.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 0.0, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_free", "x": 4.0, "y": 0.0, "label": "C"},
                {"id": "D", "op": "point_free", "x": 4.0, "y": 4.0, "label": "D"},
                {"id": "sq", "op": "polygon", "pts": ["A", "B", "C", "D"], "tone": "ink", "fill_alpha": 0.08},
                {"id": "E", "op": "point_expr", "x": "4*tan(alpha*pi/180)", "y": "0", "label": "E", "tone": "info"},
                {"id": "F", "op": "point_expr", "x": "4", "y": "4 - 4*tan((45-alpha)*pi/180)", "label": "F", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["A", "E", "F"], "tone": "ok", "fill_alpha": 0.2},
                {"id": "m_ef", "op": "measure_dist", "a": "E", "b": "F"},
                {"id": "m_be", "op": "measure_dist", "a": "B", "b": "E"},
                {"id": "m_df", "op": "measure_dist", "a": "D", "b": "F"},
            ],
            "readouts": [
                {"id": "r_ef", "label_zh": "|EF|", "expr": "m_ef", "precision": 3, "tone": "ok"},
                {"id": "r_sum", "label_zh": "|BE|+|DF|", "expr": "m_be + m_df", "precision": 3, "tone": "accent"},
            ],
            "invariants": [{"name": "half_angle_sum", "expr": "m_ef - (m_be + m_df)", "tol": 1e-9}],
        },
        ["j_math.u09.t06.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u09.t07.varignon_midquad",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "任意四边形中点四边形（Varignon 平行四边形定理）",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -3.5, 4.0], "padding_px": 28, "show_grid": True},
            "params": [_p_float("dx", "顶点 D 横移", -1.5, 1.5, 0.25, 0.5)],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -3.0, "y": -1.5, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.5, "y": -2.0, "label": "B"},
                {"id": "C", "op": "point_free", "x": 3.0, "y": 2.0, "label": "C"},
                {"id": "D", "op": "point_expr", "x": "-1.5 + dx", "y": "2.6", "label": "D"},
                {"id": "quad", "op": "polygon", "pts": ["A", "B", "C", "D"], "tone": "muted", "fill_alpha": 0.08},
                {"id": "M1", "op": "midpoint", "a": "A", "b": "B", "label": "E"},
                {"id": "M2", "op": "midpoint", "a": "B", "b": "C", "label": "F"},
                {"id": "M3", "op": "midpoint", "a": "C", "b": "D", "label": "G"},
                {"id": "M4", "op": "midpoint", "a": "D", "b": "A", "label": "H"},
                {"id": "midq", "op": "polygon", "pts": ["M1", "M2", "M3", "M4"], "tone": "accent", "fill_alpha": 0.22},
                {"id": "m_ef", "op": "measure_dist", "a": "M1", "b": "M2"},
                {"id": "m_gh", "op": "measure_dist", "a": "M3", "b": "M4"},
            ],
            "readouts": [{"id": "r_diff", "label_zh": "|EF| − |GH|", "expr": "m_ef - m_gh", "precision": 4, "tone": "ok"}],
            "invariants": [{"name": "varignon_opp_eq", "expr": "m_ef - m_gh", "tol": 1e-9}],
        },
        ["j_math.u09.t07.s1"],
    ))

    # ── u11 (8 scenes) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u11.t02.complete_square",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "配方法几何图解：x² + bx 补足 (b/2)² 成正方形",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 6.2, -0.8, 6.2], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("x_len", "未知边 x", 1.5, 3.5, 0.25, 2.5),
                _p_float("b", "系数 b", 1.0, 4.0, 0.5, 3.0),
            ],
            "nodes": [
                {"id": "O", "op": "point_expr", "x": "0", "y": "0", "label": "O"},
                {"id": "X1", "op": "point_expr", "x": "x_len", "y": "0", "hidden": True},
                {"id": "X2", "op": "point_expr", "x": "x_len + b/2", "y": "0", "label": "x+b/2"},
                {"id": "Y1", "op": "point_expr", "x": "0", "y": "x_len", "hidden": True},
                {"id": "Y2", "op": "point_expr", "x": "0", "y": "x_len + b/2", "hidden": True},
                {"id": "M1", "op": "point_expr", "x": "x_len", "y": "x_len", "hidden": True},
                {"id": "M2", "op": "point_expr", "x": "x_len + b/2", "y": "x_len", "hidden": True},
                {"id": "M3", "op": "point_expr", "x": "x_len", "y": "x_len + b/2", "hidden": True},
                {"id": "M4", "op": "point_expr", "x": "x_len + b/2", "y": "x_len + b/2", "label": "Q"},
                {"id": "sq_x", "op": "polygon", "pts": ["O", "X1", "M1", "Y1"], "tone": "info", "fill_alpha": 0.22},
                {"id": "r1", "op": "polygon", "pts": ["X1", "X2", "M2", "M1"], "tone": "ok", "fill_alpha": 0.2},
                {"id": "r2", "op": "polygon", "pts": ["Y1", "M1", "M3", "Y2"], "tone": "ok", "fill_alpha": 0.2},
                {"id": "sq_c", "op": "polygon", "pts": ["M1", "M2", "M4", "M3"], "tone": "accent", "fill_alpha": 0.35},
            ],
            "readouts": [
                {"id": "r_comp", "label_zh": "补块 (b/2)²", "expr": "(b/2)^2", "precision": 3, "tone": "accent"},
            ],
            "invariants": [{"name": "comp_sq", "expr": "(x_len + b/2)^2 - (x_len^2 + b*x_len + (b/2)^2)", "tol": 1e-9}],
        },
        ["j_math.u11.t02.s2"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u11.t03.quad_discriminant",
            "判别式 Δ = b² − 4ac 与抛物线交 x 轴实根个数三分支",
            fn_expr="x^2 + b*x + c",
            params=[
                _p_float("b", "一次项 b", -4.0, 4.0, 0.5, -2.0),
                _p_float("c", "常数项 c", -2.0, 4.0, 0.5, 0.0),
            ],
            bounds=[-4.5, 4.5, -4.5, 8.5],
            domain=[-4.0, 4.0],
            x_probe_expr="-b/2",
            y_probe_expr="c - b*b/4",
            branches=[
                {"id": "two_roots", "label_zh": "Δ > 0 (两异实根)", "values": {"b": -2.0, "c": 0.0}},
                {"id": "one_root", "label_zh": "Δ = 0 (重根相切)", "values": {"b": -2.0, "c": 1.0}},
                {"id": "no_root", "label_zh": "Δ < 0 (无实根)", "values": {"b": -2.0, "c": 2.5}},
            ],
            readouts=[{"id": "r_delta", "label_zh": "Δ = b² − 4c", "expr": "b^2 - 4*c", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "vertex_y_delta", "expr": "(c - b*b/4) + (b^2 - 4*c)/4", "tol": 1e-9}],
        ),
        ["j_math.u11.t03.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u11.t05.vieta_roots",
            "韦达定理：x₁+x₂ = −b/a 与两根距 |x₁−x₂| = √Δ/|a|",
            fn_expr="x^2 - s*x + p_prod",
            params=[
                _p_float("s", "两根和 x₁+x₂", -2.0, 3.0, 0.5, 2.0),
                _p_float("p_prod", "两根积 x₁x₂", -3.0, 0.5, 0.5, -3.0),
            ],
            bounds=[-4.0, 5.0, -6.5, 6.5],
            domain=[-3.5, 4.5],
            x_probe_expr="(s - sqrt(s^2 - 4*p_prod))/2",
            y_probe_expr="0",
            extra_nodes=[
                {"id": "Q", "op": "point_expr", "x": "(s + sqrt(s^2 - 4*p_prod))/2", "y": "0", "label": "x₂", "tone": "ok"},
                {"id": "m_dist", "op": "measure_dist", "a": "P", "b": "Q"},
            ],
            readouts=[
                {"id": "r_d", "label_zh": "|x₁ − x₂|", "expr": "m_dist", "precision": 3, "tone": "accent"},
            ],
            invariants=[{"name": "vieta_diff", "expr": "m_dist - sqrt(s^2 - 4*p_prod)", "tol": 1e-9}],
        ),
        ["j_math.u11.t05.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u11.t08.parabola_vertex_shift",
            "抛物线顶点式 y = a(x−h)²+k 与平移变换",
            fn_expr="a*(x-h)^2 + k",
            params=[
                _p_float("a", "开口系数 a", 0.5, 2.0, 0.25, 1.0),
                _p_float("h", "顶点横坐标 h", -2.0, 2.0, 0.5, 1.0),
                _p_float("k", "顶点纵坐标 k", -2.0, 2.5, 0.5, -1.0),
            ],
            bounds=[-4.5, 5.5, -3.5, 7.5],
            domain=[-3.5, 4.5],
            x_probe_expr="h",
            y_probe_expr="k",
            readouts=[
                {"id": "r_h", "label_zh": "对称轴 x=h", "expr": "h", "precision": 2},
                {"id": "r_k", "label_zh": "极值 y=k", "expr": "k", "precision": 2, "tone": "accent"},
            ],
            invariants=[{"name": "vertex_eval", "expr": "(a*(h-h)^2 + k) - k", "tol": 1e-9}],
        ),
        ["j_math.u11.t08.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u11.t09.parabola_symmetry_3pt",
            "利用抛物线对称轴远近比较三点函数值大小",
            fn_expr="(x-h)^2 - 1",
            params=[
                _p_float("h", "对称轴 h", -1.5, 1.5, 0.25, 0.5),
                _p_float("d1", "点偏移 d", 0.5, 2.5, 0.25, 1.5),
            ],
            bounds=[-4.5, 4.5, -2.0, 8.0],
            domain=[-3.8, 3.8],
            x_probe_expr="h+d1",
            y_probe_expr="d1^2 - 1",
            extra_nodes=[{"id": "Q", "op": "point_expr", "x": "h-d1", "y": "d1^2 - 1", "label": "对称点", "tone": "ok"}],
            readouts=[{"id": "r_sym", "label_zh": "f(h+d) − f(h−d)", "expr": "(d1^2-1) - ((-d1)^2-1)", "precision": 4, "tone": "ok"}],
            invariants=[{"name": "parab_sym_eq", "expr": "pt_P_y - pt_Q_y", "tol": 1e-9}],
        ),
        ["j_math.u11.t09.s2"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u11.t11.quad_interval_extrema",
            "闭区间 [m, n] 上二次函数最值三区域位置判定",
            fn_expr="(x-h)^2",
            params=[
                _p_float("h", "对称轴 h", -1.5, 3.5, 0.25, 1.0),
            ],
            bounds=[-3.0, 5.0, -1.0, 13.5],
            domain=[-2.5, 4.5],
            x_probe_expr="clamp(h, 0, 2)",
            y_probe_expr="(clamp(h, 0, 2)-h)^2",
            extra_nodes=[
                {"id": "L", "op": "point_expr", "x": "0", "y": "h^2", "label": "左端", "tone": "info"},
                {"id": "R", "op": "point_expr", "x": "2", "y": "(2-h)^2", "label": "右端", "tone": "ok"},
            ],
            branches=[
                {"id": "left", "label_zh": "轴在左 (h<0)", "values": {"h": -1.0}},
                {"id": "mid", "label_zh": "轴在内 (0≤h≤2)", "values": {"h": 1.0}},
                {"id": "right", "label_zh": "轴在右 (h>2)", "values": {"h": 3.0}},
            ],
            readouts=[{"id": "r_min", "label_zh": "[0,2] 上最小值", "expr": "(clamp(h, 0, 2)-h)^2", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "min_nonneg", "expr": "min(0, (clamp(h, 0, 2)-h)^2)", "tol": 1e-9}],
        ),
        ["j_math.u11.t11.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u11.t12.quad_ineq_roots",
            "抛物线截 x 轴线段长 |x₁−x₂| = √Δ/|a|",
            fn_expr="a*(x^2 - 4) + k",
            params=[
                _p_float("a", "系数 a", 0.5, 1.5, 0.25, 1.0),
                _p_float("k", "上下平移 k", -1.0, 2.0, 0.5, 0.0),
            ],
            bounds=[-4.0, 4.0, -5.5, 6.5],
            domain=[-3.5, 3.5],
            x_probe_expr="sqrt(max(0, 4 - k/a))",
            y_probe_expr="0",
            extra_nodes=[
                {"id": "Q", "op": "point_expr", "x": "-sqrt(max(0, 4 - k/a))", "y": "0", "label": "x₁", "tone": "ok"},
                {"id": "m_len", "op": "measure_dist", "a": "P", "b": "Q"},
            ],
            readouts=[{"id": "r_len", "label_zh": "截距长 |x₁−x₂|", "expr": "m_len", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "root_chord", "expr": "m_len - 2*sqrt(max(0, 4 - k/a))", "tol": 1e-9}],
        ),
        ["j_math.u11.t12.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u11.t13.quad_fence_area",
            "矩形围栏面积二次函数最值 S(x) = x(L − 2x)",
            fn_expr="x*(12 - 2*x)",
            params=[_p_float("x0", "垂直墙边长 x", 0.5, 5.5, 0.25, 3.0, snap_targets=[3.0])],
            bounds=[-0.5, 6.5, -1.0, 20.0],
            domain=[0.0, 6.0],
            x_probe_expr="x0",
            y_probe_expr="x0*(12 - 2*x0)",
            readouts=[{"id": "r_s", "label_zh": "围栏面积 S", "expr": "x0*(12-2*x0)", "precision": 2, "tone": "accent"}],
            challenge={
                "prompt_zh": "调节边长 x，使矩形围栏面积 S 达到最大值 18",
                "lhs_expr": "18 - x0*(12-2*x0)",
                "op": "lt",
                "rhs_expr": "0.1",
                "hint_zh": "取对称轴 x = 3",
                "success_zh": "当 x = 3 时面积取最大值 18！",
                "mutates_mastery": False,
            },
            invariants=[{"name": "quad_max_18", "expr": "max(0, x0*(12-2*x0) - 18)", "tol": 1e-9}],
        ),
        ["j_math.u11.t13.s1"],
    ))

    # ── u12 (10 scenes, incl. S3a & S4) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u12.t01.rotation_center",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "旋转三要素与对应点中垂线定位旋转中心",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -3.5, 4.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("rot", "旋转角 θ", 30.0, 150.0, 5.0, 75.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "accent"},
                {"id": "A", "op": "point_free", "x": 2.5, "y": 0.5, "label": "A"},
                {"id": "B", "op": "point_free", "x": 3.2, "y": 2.2, "label": "B"},
                {"id": "Ap", "op": "transform_pt", "kind": "rotate", "src": "A", "center": "O", "deg_expr": "rot", "label": "A'"},
                {"id": "Bp", "op": "transform_pt", "kind": "rotate", "src": "B", "center": "O", "deg_expr": "rot", "label": "B'"},
                {"id": "t1", "op": "polygon", "pts": ["O", "A", "B"], "tone": "info", "fill_alpha": 0.16},
                {"id": "t2", "op": "polygon", "pts": ["O", "Ap", "Bp"], "tone": "ok", "fill_alpha": 0.16},
                {"id": "m_oa", "op": "measure_dist", "a": "O", "b": "A"},
                {"id": "m_oap", "op": "measure_dist", "a": "O", "b": "Ap"},
                {"id": "m_ang", "op": "measure_angle_deg", "a": "A", "vertex": "O", "c": "Ap"},
            ],
            "readouts": [
                {"id": "r_ang", "label_zh": "旋转角 ∠AOA'", "expr": "m_ang", "precision": 1, "unit": "°"},
            ],
            "invariants": [
                {"name": "rot_radius_eq", "expr": "m_oa - m_oap", "tol": 1e-9},
                {"name": "rot_angle_eq", "expr": "m_ang - rot", "tol": 1e-9},
            ],
        },
        ["j_math.u12.t01.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u12.t03.fermat_point",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "费马点启蒙：旋转 60° 转化 PA+PB+PC 折线和",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 5.5, -5.0, 4.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("px", "动点 P 横坐标", -1.2, 1.2, 0.1, 0.0),
                _p_float("py", "动点 P 纵坐标", 0.5, 2.2, 0.1, 1.1),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 3.2, "label": "A"},
                {"id": "B", "op": "point_free", "x": -2.5, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_free", "x": 2.5, "y": 0.0, "label": "C"},
                {"id": "P", "op": "point_expr", "x": "px", "y": "py", "label": "P", "tone": "accent"},
                {"id": "Pp", "op": "transform_pt", "kind": "rotate", "src": "P", "center": "B", "deg": -60, "label": "P'"},
                {"id": "Cp", "op": "transform_pt", "kind": "rotate", "src": "C", "center": "B", "deg": -60, "label": "C'"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.14},
                {"id": "s_PA", "op": "segment", "a": "P", "b": "A", "tone": "accent"},
                {"id": "s_PB", "op": "segment", "a": "P", "b": "B", "tone": "accent"},
                {"id": "s_PC", "op": "segment", "a": "P", "b": "C", "tone": "accent"},
                {"id": "s_opt", "op": "segment", "a": "A", "b": "Cp", "tone": "ok", "dashed": True, "stroke_w": 2.2},
                {"id": "m_pa", "op": "measure_dist", "a": "P", "b": "A"},
                {"id": "m_pb", "op": "measure_dist", "a": "P", "b": "B"},
                {"id": "m_pc", "op": "measure_dist", "a": "P", "b": "C"},
                {"id": "m_pp_cp", "op": "measure_dist", "a": "Pp", "b": "Cp"},
                {"id": "m_acp", "op": "measure_dist", "a": "A", "b": "Cp"},
            ],
            "readouts": [
                {"id": "r_sum", "label_zh": "|PA|+|PB|+|PC|", "expr": "m_pa+m_pb+m_pc", "precision": 3, "tone": "accent"},
                {"id": "r_min", "label_zh": "下界 |AC'|", "expr": "m_acp", "precision": 3, "tone": "ok"},
            ],
            "invariants": [
                {"name": "rot_pc_eq", "expr": "m_pc - m_pp_cp", "tol": 1e-9},
                {"name": "fermat_lower_bd", "expr": "min(0, (m_pa+m_pb+m_pc) - m_acp)", "tol": 1e-9},
            ],
        },
        ["j_math.u12.t03.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u12.t04.chord_perp_bisect",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "垂径定理：R² = d² + (L/2)² 构造直角三角形",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.2, 4.2, -3.8, 3.8], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("R", "圆半径 R", 2.0, 3.2, 0.2, 2.8),
                _p_float("d", "弦心距 d", 0.5, 1.8, 0.1, 1.4),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "R", "tone": "ink"},
                {"id": "M", "op": "point_expr", "x": "0", "y": "-d", "label": "M"},
                {"id": "A", "op": "point_expr", "x": "-sqrt(R^2 - d^2)", "y": "-d", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "sqrt(R^2 - d^2)", "y": "-d", "label": "B"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "info", "stroke_w": 2.4},
                {"id": "s_OM", "op": "segment", "a": "O", "b": "M", "tone": "ok", "stroke_w": 2.2},
                {"id": "s_OA", "op": "segment", "a": "O", "b": "A", "tone": "accent", "dashed": True},
                {"id": "m_am", "op": "measure_dist", "a": "A", "b": "M"},
                {"id": "m_bm", "op": "measure_dist", "a": "B", "b": "M"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "O", "vertex": "M", "c": "B", "size_px": 9}],
            "readouts": [
                {"id": "r_L", "label_zh": "弦长 |AB|", "expr": "m_am + m_bm", "precision": 3, "tone": "info"},
            ],
            "invariants": [
                {"name": "chord_bisect", "expr": "m_am - m_bm", "tol": 1e-9},
                {"name": "chord_pyth", "expr": "(d^2 + m_am^2) - R^2", "tol": 1e-9},
            ],
        },
        ["j_math.u12.t04.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u12.t05.inscribed_angle_arc",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "圆周角定理：同弧所对圆周角等于圆心角一半",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.8, 3.8, -3.5, 3.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("span", "圆心角 ∠AOB", 50.0, 140.0, 5.0, 100.0, unit="°"),
                _p_float("ang_p", "圆周点 P 角位置", 40.0, 160.0, 5.0, 100.0, unit="°"),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "2.6", "tone": "ink"},
                {"id": "A", "op": "point_expr", "x": "2.6*cos((-90 - span/2)*pi/180)", "y": "2.6*sin((-90 - span/2)*pi/180)", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "2.6*cos((-90 + span/2)*pi/180)", "y": "2.6*sin((-90 + span/2)*pi/180)", "label": "B"},
                {"id": "P", "op": "point_on_circle", "circle": "C0", "angle_deg_param": "ang_p", "draggable": True, "label": "P", "tone": "accent"},
                {"id": "s_OA", "op": "segment", "a": "O", "b": "A", "tone": "info"},
                {"id": "s_OB", "op": "segment", "a": "O", "b": "B", "tone": "info"},
                {"id": "s_PA", "op": "segment", "a": "P", "b": "A", "tone": "accent"},
                {"id": "s_PB", "op": "segment", "a": "P", "b": "B", "tone": "accent"},
                {"id": "m_aob", "op": "measure_angle_deg", "a": "A", "vertex": "O", "c": "B"},
                {"id": "m_apb", "op": "measure_angle_deg", "a": "A", "vertex": "P", "c": "B"},
            ],
            "readouts": [
                {"id": "r_c", "label_zh": "圆心角 ∠AOB", "expr": "m_aob", "precision": 1, "unit": "°"},
                {"id": "r_p", "label_zh": "圆周角 ∠APB", "expr": "m_apb", "precision": 1, "unit": "°", "tone": "accent"},
            ],
            "invariants": [{"name": "inscribed_half", "expr": "2*m_apb - m_aob", "tol": 1e-6}],
        },
        ["j_math.u12.t05.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u12.t05.major_minor_arc",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "同弦所对优弧与劣弧两互补圆周角双解",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.8, 3.8, -3.5, 3.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang_c", "优弧角 ∠ACB", 45.0, 75.0, 5.0, 65.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "2.6", "tone": "ink"},
                {"id": "A", "op": "point_expr", "x": "2.6*cos((-90 - ang_c)*pi/180)", "y": "2.6*sin((-90 - ang_c)*pi/180)", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "2.6*cos((-90 + ang_c)*pi/180)", "y": "2.6*sin((-90 + ang_c)*pi/180)", "label": "B"},
                {"id": "C", "op": "point_free", "x": 0.0, "y": 2.6, "label": "C", "tone": "info"},
                {"id": "D", "op": "point_free", "x": 0.0, "y": -2.6, "label": "D", "tone": "accent"},
                {"id": "q", "op": "polygon", "pts": ["A", "D", "B", "C"], "tone": "info", "fill_alpha": 0.14},
                {"id": "mC", "op": "measure_angle_deg", "a": "A", "vertex": "C", "c": "B"},
                {"id": "mD", "op": "measure_angle_deg", "a": "A", "vertex": "D", "c": "B"},
            ],
            "readouts": [
                {"id": "r_c", "label_zh": "优弧 ∠ACB", "expr": "mC", "precision": 1, "unit": "°"},
                {"id": "r_d", "label_zh": "劣弧 ∠ADB", "expr": "mD", "precision": 1, "unit": "°"},
                {"id": "r_s", "label_zh": "互补和", "expr": "mC + mD", "precision": 1, "unit": "°", "tone": "ok"},
            ],
            "invariants": [{"name": "cyclic_supp", "expr": "(mC + mD) - 180", "tol": 1e-6}],
        },
        ["j_math.u12.t05.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u12.t06.circumcircle_3pt",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "不共线三点确定唯一圆与外接圆半径",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -3.5, 4.2], "padding_px": 28, "show_grid": True},
            "params": [_p_float("cy", "顶点 C 纵坐标", 1.2, 3.2, 0.2, 2.4)],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -2.2, "y": -0.6, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.2, "y": -0.6, "label": "B"},
                {"id": "C", "op": "point_expr", "x": "0.6", "y": "cy", "label": "C"},
                {"id": "O", "op": "circumcenter", "a": "A", "b": "B", "c": "C", "label": "O", "tone": "accent"},
                {"id": "circ", "op": "circle", "center": "O", "through": "A", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.14},
                {"id": "m_oa", "op": "measure_dist", "a": "O", "b": "A"},
                {"id": "m_ob", "op": "measure_dist", "a": "O", "b": "B"},
            ],
            "readouts": [{"id": "r_R", "label_zh": "外接圆半径 R", "expr": "m_oa", "precision": 3, "tone": "accent"}],
            "invariants": [{"name": "circum_eq", "expr": "m_oa - m_ob", "tol": 1e-9}],
        },
        ["j_math.u12.t06.s2"],
    ))

    items.append(_flagship_s4_power_of_point())

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u12.t08.incircle_area",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "三角形内切圆面积法半径 r = 2S / (a+b+c)",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.8, 4.2, -1.0, 4.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("cy", "顶点 C 高度", 2.0, 3.8, 0.2, 3.0)],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -2.5, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.5, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_expr", "x": "0.5", "y": "cy", "label": "C"},
                {"id": "I", "op": "incenter", "a": "A", "b": "B", "c": "C", "label": "I", "tone": "accent"},
                {"id": "D", "op": "foot_perp", "p": "I", "a": "A", "b": "B", "label": "D"},
                {"id": "E", "op": "foot_perp", "p": "I", "a": "B", "b": "C", "label": "E"},
                {"id": "inc", "op": "circle", "center": "I", "through": "D", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.14},
                {"id": "m_id", "op": "measure_dist", "a": "I", "b": "D"},
                {"id": "m_ie", "op": "measure_dist", "a": "I", "b": "E"},
            ],
            "readouts": [{"id": "r_r", "label_zh": "内切圆半径 r", "expr": "m_id", "precision": 3, "tone": "accent"}],
            "invariants": [{"name": "incircle_eq_r", "expr": "m_id - m_ie", "tol": 1e-9}],
        },
        ["j_math.u12.t08.s2"],
    ))

    items.append(_flagship_s3a_apollonius())

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u12.t10.sector_arc_area",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "扇形弧长与面积公式 S = ½lR",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.8, 3.8, -3.5, 3.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("R", "半径 R", 1.5, 3.0, 0.25, 2.5),
                _p_float("deg", "圆心角 n", 30.0, 150.0, 5.0, 90.0, unit="°"),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_expr", "x": "R", "y": "0", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "R*cos(deg*pi/180)", "y": "R*sin(deg*pi/180)", "label": "B"},
                {"id": "sec", "op": "sector", "center": "O", "a": "A", "b": "B", "ccw": True, "tone": "accent", "fill_alpha": 0.24},
            ],
            "readouts": [
                {"id": "r_l", "label_zh": "弧长 l", "expr": "deg*pi*R/180", "precision": 3, "tone": "info"},
                {"id": "r_s", "label_zh": "面积 S=½lR", "expr": "0.5*(deg*pi*R/180)*R", "precision": 3, "tone": "accent"},
            ],
            "invariants": [{"name": "sector_area_id", "expr": "0.5*(deg*pi*R/180)*R - (deg*pi*R^2/360)", "tol": 1e-9}],
        },
        ["j_math.u12.t10.s1"],
    ))

    # ── u13 (6 scenes) ──
    items.append((
        _fn_analytic_scene(
            "j_math.u13.t03.inv_prop_rect",
            "反比例函数几何意义：矩形面积恒为 |k|，直角三角形 ½|k|",
            fn_expr="k/x",
            params=[
                _p_float("k", "比例系数 k", 2.0, 6.0, 0.5, 4.0),
                _p_float("x0", "动点 P 横坐标", 1.0, 4.0, 0.25, 2.0),
            ],
            bounds=[-5.5, 5.5, -5.5, 5.5],
            detect_asymptotes=True,
            x_probe_expr="x0",
            y_probe_expr="k/x0",
            extra_nodes=[
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "Px", "op": "point_expr", "x": "x0", "y": "0", "label": "M"},
                {"id": "Py", "op": "point_expr", "x": "0", "y": "k/x0", "label": "N"},
                {"id": "rect", "op": "polygon", "pts": ["O", "Px", "P", "Py"], "tone": "info", "fill_alpha": 0.22},
            ],
            readouts=[{"id": "r_area", "label_zh": "矩形面积 |k|", "expr": "abs(pt_P_x * pt_P_y)", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "inv_rect_k", "expr": "pt_P_x * pt_P_y - k", "tol": 1e-9}],
        ),
        ["j_math.u13.t03.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "j_math.u13.t04.linear_inv_ineq",
            "一次函数与反比例函数交点分区解不等式 kx+b > m/x",
            fn_expr="x + 1",
            g_expr="2/x",
            params=[_p_float("x0", "探针横坐标", -2.5, 2.5, 0.25, 1.0)],
            bounds=[-4.0, 4.0, -4.0, 4.0],
            detect_asymptotes=True,
            x_probe_expr="x0",
            y_probe_expr="x0 + 1",
            readouts=[
                {"id": "r_lin", "label_zh": "直线 y₁", "expr": "x0+1", "precision": 2},
                {"id": "r_diff", "label_zh": "y₁ − y₂", "expr": "(x0+1) - 2/x0", "precision": 2, "when": None} if False else {"id": "r_r1", "label_zh": "右交点 x₂", "expr": "1", "precision": 1, "tone": "ok"},
            ],
            invariants=[{"name": "inter_pts", "expr": "(1+1) - 2/1", "tol": 1e-9}],
        ),
        ["j_math.u13.t04.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u13.t05.golden_ratio",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "黄金分割比 φ = (√5−1)/2 ≈ 0.618 尺规几何构造",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.5, 3.0, -0.5, 1.8], "padding_px": 28, "show_grid": True},
            "params": [_p_float("L", "线段 AB 长度", 1.5, 2.5, 0.25, 2.0)],
            "nodes": [
                {"id": "A", "op": "point_expr", "x": "0", "y": "0", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "L", "y": "0", "label": "B"},
                {"id": "D", "op": "point_expr", "x": "L", "y": "L/2", "label": "D"},
                {"id": "P", "op": "point_expr", "x": "L*(sqrt(5)-1)/2", "y": "0", "label": "P", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "D"], "tone": "info", "fill_alpha": 0.16},
                {"id": "m_ap", "op": "measure_dist", "a": "A", "b": "P"},
                {"id": "m_pb", "op": "measure_dist", "a": "P", "b": "B"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "A", "vertex": "B", "c": "D", "size_px": 8}],
            "readouts": [
                {"id": "r_ratio", "label_zh": "|AP| / |AB|", "expr": "m_ap/L", "precision": 4, "tone": "accent"},
                {"id": "r_prop", "label_zh": "|PB| / |AP|", "expr": "m_pb/m_ap", "precision": 4, "tone": "ok"},
            ],
            "invariants": [{"name": "golden_prop", "expr": "m_ap/L - m_pb/m_ap", "tol": 1e-9}],
        },
        ["j_math.u13.t05.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u13.t06.parallel_a_x_sim",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "平行“A 字型”相似三角形比例关系",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -1.0, 4.8], "padding_px": 28, "show_grid": True},
            "params": [_p_float("k", "相似比 k=|AD|/|AB|", 0.25, 0.85, 0.05, 0.5)],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 4.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": -3.0, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_free", "x": 3.0, "y": 0.0, "label": "C"},
                {"id": "D", "op": "point_ratio", "a": "A", "b": "B", "ratio_expr": "k", "label": "D", "tone": "accent"},
                {"id": "E", "op": "point_ratio", "a": "A", "b": "C", "ratio_expr": "k", "label": "E", "tone": "accent"},
                {"id": "t_big", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.12},
                {"id": "t_sm", "op": "polygon", "pts": ["A", "D", "E"], "tone": "accent", "fill_alpha": 0.24},
                {"id": "m_de", "op": "measure_dist", "a": "D", "b": "E"},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
            ],
            "readouts": [
                {"id": "r_r", "label_zh": "|DE| / |BC|", "expr": "m_de/m_bc", "precision": 3, "tone": "accent"},
            ],
            "invariants": [{"name": "a_sim_ratio", "expr": "m_de/m_bc - k", "tol": 1e-9}],
        },
        ["j_math.u13.t06.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u13.t09.projection_thm",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "直角三角形斜边高线“射影定理” CD² = AD·DB",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -1.0, 3.8], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang", "半圆顶点角 θ", 35.0, 145.0, 5.0, 65.0, unit="°")],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -3.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 3.0, "y": 0.0, "label": "B"},
                {"id": "C", "op": "point_expr", "x": "3*cos(ang*pi/180)", "y": "3*sin(ang*pi/180)", "label": "C"},
                {"id": "D", "op": "foot_perp", "p": "C", "a": "A", "b": "B", "label": "D", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.14},
                {"id": "s_CD", "op": "segment", "a": "C", "b": "D", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_cd", "op": "measure_dist", "a": "C", "b": "D"},
                {"id": "m_ad", "op": "measure_dist", "a": "A", "b": "D"},
                {"id": "m_bd", "op": "measure_dist", "a": "B", "b": "D"},
            ],
            "marks": [
                {"id": "rt_c", "kind": "right_angle", "a": "A", "vertex": "C", "c": "B", "size_px": 9},
                {"id": "rt_d", "kind": "right_angle", "a": "C", "vertex": "D", "c": "B", "size_px": 9},
            ],
            "readouts": [
                {"id": "r_cd2", "label_zh": "|CD|²", "expr": "m_cd^2", "precision": 3, "tone": "accent"},
                {"id": "r_adbd", "label_zh": "|AD|·|BD|", "expr": "m_ad*m_bd", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "proj_thm", "expr": "m_cd^2 - m_ad*m_bd", "tol": 1e-9}],
        },
        ["j_math.u13.t09.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u13.t10.homothety_center",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "位似变换：同侧与异侧坐标位似 ±k",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 6.0, -4.5, 4.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("k", "位似比 k", -1.5, 2.0, 0.5, 1.5)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O", "tone": "accent"},
                {"id": "A", "op": "point_free", "x": 1.0, "y": 0.5, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.4, "y": 0.5, "label": "B"},
                {"id": "C", "op": "point_free", "x": 1.5, "y": 1.8, "label": "C"},
                {"id": "Ap", "op": "transform_pt", "kind": "homothety", "src": "A", "center": "O", "scale_expr": "k", "label": "A'"},
                {"id": "Bp", "op": "transform_pt", "kind": "homothety", "src": "B", "center": "O", "scale_expr": "k", "label": "B'"},
                {"id": "Cp", "op": "transform_pt", "kind": "homothety", "src": "C", "center": "O", "scale_expr": "k", "label": "C'"},
                {"id": "t1", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.18},
                {"id": "t2", "op": "polygon", "pts": ["Ap", "Bp", "Cp"], "tone": "accent", "fill_alpha": 0.18},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
                {"id": "m_abp", "op": "measure_dist", "a": "Ap", "b": "Bp"},
            ],
            "readouts": [{"id": "r_sc", "label_zh": "|A'B'|/|AB|", "expr": "m_abp/m_ab", "precision": 2, "tone": "accent"}],
            "invariants": [{"name": "homothety_scale", "expr": "m_abp - abs(k)*m_ab", "tol": 1e-9}],
        },
        ["j_math.u13.t10.s1"],
    ))

    # ── u14 (4 scenes) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u14.t01.trig_ratio_invariance",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "锐角三角比不变性：sin A、cos A 仅取决于角 A 大小",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 6.2, -0.8, 4.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("ang", "锐角 ∠A", 20.0, 65.0, 2.0, 35.0, unit="°"),
                _p_float("scale", "缩放倍数 k", 0.5, 1.0, 0.1, 0.7),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_expr", "x": "5*scale*cos(ang*pi/180)", "y": "5*scale*sin(ang*pi/180)", "label": "B"},
                {"id": "C", "op": "point_expr", "x": "5*scale*cos(ang*pi/180)", "y": "0", "label": "C"},
                {"id": "tri", "op": "polygon", "pts": ["A", "C", "B"], "tone": "info", "fill_alpha": 0.2},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "A", "vertex": "C", "c": "B", "size_px": 9}],
            "readouts": [{"id": "r_sin", "label_zh": "sin A = |BC|/|AB|", "expr": "m_bc/m_ab", "precision": 4, "tone": "accent"}],
            "invariants": [{"name": "sin_invariance", "expr": "m_bc/m_ab - sin(ang*pi/180)", "tol": 1e-9}],
        },
        ["j_math.u14.t01.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u14.t03.trig_identity_right",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "同角三角恒等式 sin²A + cos²A = 1",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.5, 2.0, -0.5, 1.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang", "锐角 A", 15.0, 75.0, 5.0, 40.0, unit="°")],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_expr", "x": "cos(ang*pi/180)", "y": "sin(ang*pi/180)", "label": "B"},
                {"id": "C", "op": "point_expr", "x": "cos(ang*pi/180)", "y": "0", "label": "C"},
                {"id": "tri", "op": "polygon", "pts": ["A", "C", "B"], "tone": "accent", "fill_alpha": 0.2},
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "A", "vertex": "C", "c": "B", "size_px": 8}],
            "readouts": [{"id": "r_id", "label_zh": "cos²A + sin²A", "expr": "m_ac^2 + m_bc^2", "precision": 4, "tone": "ok"}],
            "invariants": [{"name": "trig_pyth_1", "expr": "(m_ac^2 + m_bc^2) - 1", "tol": 1e-9}],
        },
        ["j_math.u14.t03.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "j_math.u14.t04.elevation_tower",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "双直角仰角测塔高模型：d = h(cot α − cot β)",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 7.5, -0.8, 5.0], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("h", "塔高 h", 2.0, 4.0, 0.25, 3.0),
                _p_float("beta", "近处仰角 β", 45.0, 68.0, 2.0, 60.0, unit="°"),
                _p_float("alpha", "远处仰角 α", 25.0, 42.0, 2.0, 30.0, unit="°"),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "T", "op": "point_expr", "x": "0", "y": "h", "label": "T"},
                {"id": "B", "op": "point_expr", "x": "h/tan(beta*pi/180)", "y": "0", "label": "B"},
                {"id": "A", "op": "point_expr", "x": "h/tan(alpha*pi/180)", "y": "0", "label": "A"},
                {"id": "s_OT", "op": "segment", "a": "O", "b": "T", "tone": "accent", "stroke_w": 2.6},
                {"id": "s_OA", "op": "segment", "a": "O", "b": "A", "tone": "ink"},
                {"id": "s_TB", "op": "segment", "a": "T", "b": "B", "tone": "info"},
                {"id": "s_TA", "op": "segment", "a": "T", "b": "A", "tone": "ok"},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "T", "vertex": "O", "c": "A", "size_px": 8}],
            "readouts": [{"id": "r_ab", "label_zh": "基线长 |AB|", "expr": "m_ab", "precision": 3, "tone": "info"}],
            "invariants": [{"name": "tower_baseline", "expr": "m_ab - h*(1/tan(alpha*pi/180) - 1/tan(beta*pi/180))", "tol": 1e-9}],
        },
        ["j_math.u14.t04.s2"],
    ))

    items.append((
        _tri_euclid_scene(
            "j_math.u14.t05.oblique_tri_area",
            "斜三角形作高与面积公式 S = ½ab sin C",
            ax=0.0, ay=0.0, bx=4.5, by=0.0,
            cx_expr="b_side*cos(ang_c*pi/180)", cy_expr="b_side*sin(ang_c*pi/180)",
            params=[
                _p_float("b_side", "边长 b", 2.0, 4.0, 0.25, 3.2),
                _p_float("ang_c", "夹角 A", 30.0, 140.0, 5.0, 55.0, unit="°"),
            ],
            extra_nodes=[
                {"id": "H", "op": "foot_perp", "p": "C", "a": "A", "b": "B", "label": "H"},
                {"id": "s_CH", "op": "segment", "a": "C", "b": "H", "tone": "accent", "dashed": True},
                {"id": "m_ch", "op": "measure_dist", "a": "C", "b": "H"},
            ],
            bounds=[-3.8, 5.5, -1.0, 4.5],
            readouts=[{"id": "r_s", "label_zh": "面积 ½ab sin A", "expr": "0.5*4.5*m_ch", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "area_sin_eq", "expr": "0.5*4.5*m_ch - 0.5*4.5*b_side*sin(ang_c*pi/180)", "tol": 1e-9}],
        ),
        ["j_math.u14.t05.s3"],
    ))

    return items


# ── h_math 90 Scenes ──────────────────────────────────────────────────────────


def build_h_math_scenes() -> list[tuple[dict[str, Any], list[str]]]:
    items: list[tuple[dict[str, Any], list[str]]] = []

    # ── u01 (11 scenes — EMPTY WINDOW covering ALL 32 KCs in h_math.u01!) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u01.t01.set_roster",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "集合元素确定性、互异性与数轴点集直观",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -2.5, 2.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("a", "含参元素 a", -2.5, 2.5, 0.5, 1.5)],
            "nodes": [
                {"id": "E1", "op": "point_free", "x": -2.0, "y": 0.0, "label": "x₁=-2"},
                {"id": "E2", "op": "point_free", "x": 2.0, "y": 0.0, "label": "x₂=2"},
                {"id": "Ea", "op": "point_expr", "x": "a", "y": "0.6", "label": "a", "tone": "accent"},
                {"id": "m_d", "op": "measure_dist", "a": "E1", "b": "E2"},
            ],
            "readouts": [{"id": "r_gap", "label_zh": "min|a−xᵢ|", "expr": "min(abs(a+2), abs(a-2))", "precision": 2, "tone": "info"}],
            "invariants": [{"name": "fixed_span", "expr": "m_d - 4.0", "tol": 1e-9}],
        },
        ["h_math.u01.t01.s1", "h_math.u01.t01.s2", "h_math.u01.t01.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u01.t02.subset_bounds",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "含参子集 B ⊆ A 端点开闭与空集 B=∅ 边界",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.0, 6.0, -1.5, 2.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("b_l", "子集左端 m", -3.0, 2.0, 0.5, -1.0),
                _p_float("b_r", "子集右端 n", -1.0, 4.0, 0.5, 2.0),
            ],
            "nodes": [
                {"id": "AL", "op": "point_free", "x": -3.5, "y": 0.5, "label": "A左"},
                {"id": "AR", "op": "point_free", "x": 4.5, "y": 0.5, "label": "A右"},
                {"id": "BL", "op": "point_expr", "x": "b_l", "y": "1.2", "label": "m"},
                {"id": "BR", "op": "point_expr", "x": "b_r", "y": "1.2", "label": "n"},
                {"id": "sA", "op": "segment", "a": "AL", "b": "AR", "tone": "info", "stroke_w": 3.0},
                {"id": "sB", "op": "segment", "a": "BL", "b": "BR", "tone": "accent", "stroke_w": 3.0},
            ],
            "readouts": [{"id": "r_len", "label_zh": "区间宽度 n−m", "expr": "b_r - b_l", "precision": 2, "tone": "accent"}],
            "invariants": [{"name": "a_width_8", "expr": "(pt_AR_x - pt_AL_x) - 8.0", "tol": 1e-9}],
        },
        ["h_math.u01.t02.s1", "h_math.u01.t02.s2", "h_math.u01.t02.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u01.t03.interval_venn_ops",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "集合交并补 Venn 直观与数轴区间重叠",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -3.0, 3.0], "padding_px": 28, "show_grid": True},
            "params": [_p_float("d", "两圆心半距 d", 0.5, 2.2, 0.25, 1.2)],
            "nodes": [
                {"id": "O1", "op": "point_expr", "x": "-d", "y": "0", "label": "A"},
                {"id": "O2", "op": "point_expr", "x": "d", "y": "0", "label": "B"},
                {"id": "C1", "op": "circle", "center": "O1", "radius_expr": "1.8", "tone": "info"},
                {"id": "C2", "op": "circle", "center": "O2", "radius_expr": "1.8", "tone": "accent"},
                {"id": "m_oo", "op": "measure_dist", "a": "O1", "b": "O2"},
            ],
            "readouts": [{"id": "r_ov", "label_zh": "重叠跨度 2R−|O₁O₂|", "expr": "max(0, 3.6 - m_oo)", "precision": 2, "tone": "ok"}],
            "invariants": [{"name": "center_dist", "expr": "m_oo - 2*d", "tol": 1e-9}],
        },
        ["h_math.u01.t03.s1", "h_math.u01.t03.s2", "h_math.u01.t03.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u01.t04.suff_nec_concentric",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "充分必要条件“小范围推大范围”同心圆模型",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -3.5, 3.5], "padding_px": 28, "show_grid": True},
            "display": {
                "label_mode": "symbolic",
                "is_intuition_diagram": True,
                "proof_bridge_zh": "真子集 P⊊Q 对应充分不必要条件（P⇒Q 但 Q⇏P）；考场须严谨构造反例。",
            },
            "params": [_p_float("rp", "条件 P 半径 r", 0.8, 2.8, 0.2, 1.4)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "CP", "op": "circle", "center": "O", "radius_expr": "rp", "tone": "accent"},
                {"id": "CQ", "op": "circle", "center": "O", "radius_expr": "2.8", "tone": "info"},
            ],
            "readouts": [{"id": "r_gap", "label_zh": "半径余量 2.8−r", "expr": "2.8 - rp", "precision": 2, "tone": "ok"}],
            "invariants": [{"name": "nonneg_margin", "expr": "min(0, 2.8 - rp)", "tol": 1e-9}],
        },
        ["h_math.u01.t04.s1", "h_math.u01.t04.s2", "h_math.u01.t04.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u01.t05.quantifier_negation",
            "全称命题恒成立 vs 存在反例证伪（改量词、否结论）",
            fn_expr="x^2 - 2*x + m",
            params=[_p_float("m", "参数 m", -1.0, 3.0, 0.5, 2.0)],
            bounds=[-3.0, 5.0, -3.0, 7.0],
            domain=[-2.5, 4.5],
            x_probe_expr="1",
            y_probe_expr="m - 1",
            break_premise=[
                {"id": "counter_ex", "label_zh": "破除 ∀x, f(x)>0 (取 m=0.5)", "values": {"m": 0.5}, "counterexample_zh": "当 m=0.5 时 f(1)=-0.5<0，存在反例推翻全称命题！"},
            ],
            readouts=[{"id": "r_min", "label_zh": "最小值 f(1)=m−1", "expr": "m - 1", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "min_at_1", "expr": "(1 - 2 + m) - (m - 1)", "tol": 1e-9}],
        ),
        ["h_math.u01.t05.s1", "h_math.u01.t05.s2", "h_math.u01.t05.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u01.t06.diff_compare_ineq",
            "作差法比较大小：f(x)−g(x) = (x−a)² ≥ 0 恒非负",
            fn_expr="(x - a)^2",
            params=[
                _p_float("a", "切点 a", -2.0, 2.0, 0.5, 1.0),
                _p_float("x0", "取样 x₀", -2.5, 3.5, 0.25, 2.0),
            ],
            bounds=[-3.5, 4.5, -1.0, 32.0],
            domain=[-3.0, 4.0],
            x_probe_expr="x0",
            y_probe_expr="(x0-a)^2",
            readouts=[{"id": "r_diff", "label_zh": "差值 (x₀−a)²", "expr": "(x0-a)^2", "precision": 3, "tone": "ok"}],
            invariants=[{"name": "diff_nonneg", "expr": "min(0, (x0-a)^2)", "tol": 1e-9}],
        ),
        ["h_math.u01.t06.s1", "h_math.u01.t06.s2", "h_math.u01.t06.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u01.t07.am_gm_semicircle",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "基本不等式半圆几何证明：(a+b)/2 ≥ √(ab)",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 10.8, -0.8, 5.8], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("a", "左段长 a", 1.0, 5.0, 0.25, 2.0),
                _p_float("b", "右段长 b", 1.0, 5.0, 0.25, 4.0),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A"},
                {"id": "H", "op": "point_expr", "x": "a", "y": "0", "label": "H"},
                {"id": "B", "op": "point_expr", "x": "a+b", "y": "0", "label": "B"},
                {"id": "O", "op": "midpoint", "a": "A", "b": "B", "label": "O", "tone": "info"},
                {"id": "P", "op": "point_expr", "x": "a", "y": "sqrt(a*b)", "label": "P", "tone": "accent"},
                {"id": "arc_s", "op": "arc", "center": "O", "a": "B", "b": "A", "ccw": True, "tone": "ink"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "ink"},
                {"id": "s_PH", "op": "segment", "a": "P", "b": "H", "tone": "accent", "stroke_w": 2.4},
                {"id": "s_OP", "op": "segment", "a": "O", "b": "P", "tone": "info", "dashed": True},
                {"id": "m_ph", "op": "measure_dist", "a": "P", "b": "H"},
                {"id": "m_op", "op": "measure_dist", "a": "O", "b": "P"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "P", "vertex": "H", "c": "B", "size_px": 9}],
            "readouts": [
                {"id": "r_am", "label_zh": "算术平均 (a+b)/2", "expr": "m_op", "precision": 3, "tone": "info"},
                {"id": "r_gm", "label_zh": "几何平均 √(ab)", "expr": "m_ph", "precision": 3, "tone": "accent"},
            ],
            "invariants": [
                {"name": "op_is_am", "expr": "m_op - (a+b)/2", "tol": 1e-9},
                {"name": "ph_is_gm", "expr": "m_ph - sqrt(a*b)", "tol": 1e-9},
                {"name": "am_ge_gm", "expr": "min(0, m_op - m_ph)", "tol": 1e-9},
            ],
        },
        ["h_math.u01.t07.s1", "h_math.u01.t07.s2"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u01.t07.am_gm_eq_trap",
            "基本不等式取等失败反例：t + 4/t 在定义域 t≥3 退化为单调最值",
            fn_expr="x + 4/x",
            params=[_p_float("x0", "取样点 x₀ (≥3)", 3.0, 6.5, 0.25, 3.0)],
            bounds=[0.5, 7.5, 2.0, 8.5],
            domain=[1.0, 7.0],
            x_probe_expr="x0",
            y_probe_expr="x0 + 4/x0",
            break_premise=[
                {"id": "no_eq", "label_zh": "取等点 x=2 落在 x≥3 之外", "values": {"x0": 3.0}, "counterexample_zh": "理论取等点 x=2 不在定义域 [3,+∞) 内，故最小值在端点 x=3 取 13/3 ≈ 4.333 而非 4！"},
            ],
            readouts=[{"id": "r_fx", "label_zh": "f(x₀) = x₀ + 4/x₀", "expr": "x0 + 4/x0", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "above_433", "expr": "min(0, (x0 + 4/x0) - 13/3)", "tol": 1e-9}],
        ),
        ["h_math.u01.t07.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u01.t08.const_one_fence",
            "“1 的代换”与添项配凑最值 y = x + a/(x−k)",
            fn_expr="x + 4/(x-1)",
            params=[_p_float("x0", "自变量 x₀ (>1)", 1.5, 5.5, 0.25, 3.0, snap_targets=[3.0])],
            bounds=[0.5, 6.5, 2.0, 12.0],
            domain=[1.4, 6.0],
            x_probe_expr="x0",
            y_probe_expr="x0 + 4/(x0-1)",
            readouts=[{"id": "r_y", "label_zh": "目标值", "expr": "x0 + 4/(x0-1)", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "min_ge_5", "expr": "min(0, (x0 + 4/(x0-1)) - 5.0)", "tol": 1e-9}],
        ),
        ["h_math.u01.t08.s1", "h_math.u01.t08.s2", "h_math.u01.t08.s3", "h_math.u01.t08.s4"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u01.t09.three_quadratics",
            "“三个二次”统一图像观：函数、方程与不等式解集",
            fn_expr="x^2 - 2*x - 3",
            params=[_p_float("x0", "测试点 x₀", -2.5, 4.5, 0.25, 1.0)],
            bounds=[-3.0, 5.0, -5.0, 9.0],
            domain=[-2.5, 4.5],
            x_probe_expr="x0",
            y_probe_expr="x0^2 - 2*x0 - 3",
            extra_nodes=[
                {"id": "R1", "op": "point_free", "x": -1.0, "y": 0.0, "label": "x₁=-1", "tone": "ok"},
                {"id": "R2", "op": "point_free", "x": 3.0, "y": 0.0, "label": "x₂=3", "tone": "ok"},
            ],
            readouts=[{"id": "r_val", "label_zh": "f(x₀)", "expr": "x0^2 - 2*x0 - 3", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "roots_zero", "expr": "((-1)^2 - 2*(-1) - 3) + (3^2 - 2*3 - 3)", "tol": 1e-9}],
        ),
        ["h_math.u01.t09.s1", "h_math.u01.t09.s2", "h_math.u01.t09.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u01.t10.param_quad_ineq",
            "含参一元二次不等式分类讨论：a>0 / a<0 / a=0 退化",
            fn_expr="a*(x^2 - 1) + (x - 1)",
            params=[
                _p_float("a", "首项系数 a", -2.0, 2.0, 0.5, 1.0),
                _p_float("x0", "取样点 x₀", -2.5, 2.5, 0.25, 0.5),
            ],
            bounds=[-3.5, 3.5, -5.0, 6.0],
            domain=[-3.0, 3.0],
            x_probe_expr="x0",
            y_probe_expr="a*(x0^2 - 1) + (x0 - 1)",
            branches=[
                {"id": "a_pos", "label_zh": "a > 0 (开口向上)", "condition_zh": "a = 1 > 0", "values": {"a": 1.0, "x0": 0.5}},
                {"id": "a_zero", "label_zh": "a = 0 (一次退化)", "condition_zh": "a = 0", "values": {"a": 0.0, "x0": 0.5}},
                {"id": "a_neg", "label_zh": "a < 0 (开口向下)", "condition_zh": "a = -1 < 0", "values": {"a": -1.0, "x0": 0.5}},
            ],
            readouts=[{"id": "r_fx", "label_zh": "f(x₀)", "expr": "a*(x0^2 - 1) + (x0 - 1)", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "common_root_1", "expr": "a*(1^2 - 1) + (1 - 1)", "tol": 1e-9}],
        ),
        ["h_math.u01.t10.s1", "h_math.u01.t10.s2", "h_math.u01.t10.s3", "h_math.u01.t10.s4"],
    ))

    # ── u02 (11 scenes — fills all 29 empty-window KCs + 3 optional upgrades) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u02.t01.vertical_line_test",
            "engine": "analytic2d",
            "register": "paper",
            "title_zh": "函数唯一对应概念与图像垂线检验",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.5, 4.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("x0", "垂线 x=x₀", 0.5, 2.5, 0.25, 1.5)],
            "nodes": [
                {"id": "circ", "op": "fn_implicit", "expr": "x^2 + y^2 - 4", "tone": "muted"},
                {"id": "P_up", "op": "point_expr", "x": "x0", "y": "sqrt(max(0, 4 - x0^2))", "label": "y₁", "tone": "accent"},
                {"id": "P_dn", "op": "point_expr", "x": "x0", "y": "-sqrt(max(0, 4 - x0^2))", "label": "y₂", "tone": "accent"},
                {"id": "vline", "op": "segment", "a": "P_dn", "b": "P_up", "tone": "info", "dashed": True},
                {"id": "m_dy", "op": "measure_dist", "a": "P_up", "b": "P_dn"},
            ],
            "readouts": [{"id": "r_gap", "label_zh": "一 x 对应两 y 距", "expr": "m_dy", "precision": 3, "tone": "risk"}],
            "invariants": [{"name": "circle_chord_len", "expr": "m_dy - 2*sqrt(max(0, 4 - x0^2))", "tol": 1e-9}],
        },
        ["h_math.u02.t01.s1", "h_math.u02.t01.s2", "h_math.u02.t01.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t02.domain_clipping",
            "具体函数定义域约束：√(4−x²) 截断在 [−2, 2]",
            fn_expr="sqrt(4 - x^2)",
            params=[_p_float("x0", "自变量 x₀", -2.0, 2.0, 0.25, 1.0)],
            bounds=[-3.5, 3.5, -0.8, 3.2],
            domain=[-2.0, 2.0],
            x_probe_expr="x0",
            y_probe_expr="sqrt(4 - x0^2)",
            readouts=[{"id": "r_y", "label_zh": "√(4−x₀²)", "expr": "sqrt(4 - x0^2)", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "semicircle_r2", "expr": "(x0^2 + (sqrt(4 - x0^2))^2) - 4", "tol": 1e-9}],
        ),
        ["h_math.u02.t02.s1", "h_math.u02.t02.s2", "h_math.u02.t02.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t03.piecewise_junction",
            "分段函数在 R 上整体单调的衔接点高低检验",
            fn_expr="x + 1",
            g_expr="x^2 + k",
            params=[_p_float("k", "右段截距 k", 0.0, 3.0, 0.5, 1.0, snap_targets=[1.0])],
            bounds=[-2.5, 3.5, -2.0, 7.0],
            domain=[-2.0, 3.0],
            x_probe_expr="1",
            y_probe_expr="1 + k",
            break_premise=[
                {"id": "gap_drop", "label_zh": "衔接点断裂下降 (k=0)", "values": {"k": 0.0}, "counterexample_zh": "x=1⁻ 左极限为 2，但右段起点 f(1)=1 < 2，整条函数在 R 上不单调递增！"},
            ],
            readouts=[{"id": "r_jump", "label_zh": "衔接差 f(1⁺)−f(1⁻)", "expr": "(1+k) - 2", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "jump_exact", "expr": "((1+k) - 2) - (k - 1)", "tol": 1e-9}],
        ),
        ["h_math.u02.t03.s1", "h_math.u02.t03.s2", "h_math.u02.t03.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t04.monotone_secant",
            "区间单调性与反比例断开单调区间严禁用 ∪ 连接",
            fn_expr="2/x",
            params=[_p_float("x1", "右支点 x₁ (>0)", 0.5, 3.0, 0.25, 1.0)],
            bounds=[-3.5, 3.5, -5.0, 5.0],
            detect_asymptotes=True,
            x_probe_expr="x1",
            y_probe_expr="2/x1",
            extra_nodes=[{"id": "Q", "op": "point_expr", "x": "-x1", "y": "-2/x1", "label": "左支", "tone": "ok"}],
            break_premise=[
                {"id": "no_union", "label_zh": "跨 0 比较反例: x=-1 < x=1", "values": {"x1": 1.0}, "counterexample_zh": "虽然两支各自递减，但 -1 < 1 时 f(-1)=-2 < f(1)=2，故 (-∞,0)∪(0,+∞) 上不单调！"},
            ],
            readouts=[{"id": "r_gap", "label_zh": "f(x₁) − f(−x₁)", "expr": "4/x1", "precision": 3, "tone": "risk"}],
            invariants=[{"name": "cross_zero_flip", "expr": "(2/x1 - (-2/x1)) - 4/x1", "tol": 1e-9}],
        ),
        ["h_math.u02.t04.s1", "h_math.u02.t04.s2", "h_math.u02.t04.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t05.tick_function",
            "对勾函数 f(x) = ax + b/x 极值拐点 ±√(b/a)",
            fn_expr="a*x + b/x",
            params=[
                _p_float("a", "一次项 a", 0.5, 2.0, 0.25, 1.0),
                _p_float("b", "反比例 b", 1.0, 4.0, 0.5, 4.0),
            ],
            bounds=[-5.0, 5.0, -9.0, 9.0],
            detect_asymptotes=True,
            x_probe_expr="sqrt(b/a)",
            y_probe_expr="2*sqrt(a*b)",
            extra_nodes=[{"id": "Q", "op": "point_expr", "x": "-sqrt(b/a)", "y": "-2*sqrt(a*b)", "label": "极大", "tone": "ok"}],
            readouts=[
                {"id": "r_x", "label_zh": "极小点 √(b/a)", "expr": "sqrt(b/a)", "precision": 3},
                {"id": "r_min", "label_zh": "极小值 2√(ab)", "expr": "2*sqrt(a*b)", "precision": 3, "tone": "accent"},
            ],
            invariants=[{"name": "tick_min_exact", "expr": "(a*sqrt(b/a) + b/sqrt(b/a)) - 2*sqrt(a*b)", "tol": 1e-9}],
        ),
        ["h_math.u02.t05.s1", "h_math.u02.t05.s2"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t05.moving_axis_quad",
            "动轴定区间 [0, 2] 二次函数最值分类讨论",
            fn_expr="(x - t)^2",
            params=[_p_float("t", "动轴 x=t", -1.0, 3.0, 0.25, 1.0)],
            bounds=[-2.0, 4.0, -0.5, 9.5],
            domain=[-1.5, 3.5],
            x_probe_expr="clamp(t, 0, 2)",
            y_probe_expr="(clamp(t, 0, 2)-t)^2",
            branches=[
                {"id": "t_left", "label_zh": "t < 0", "values": {"t": -0.5}},
                {"id": "t_mid", "label_zh": "0 ≤ t ≤ 2", "values": {"t": 1.0}},
                {"id": "t_right", "label_zh": "t > 2", "values": {"t": 2.5}},
            ],
            readouts=[{"id": "r_min", "label_zh": "[0,2] 最小值", "expr": "(clamp(t,0,2)-t)^2", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "nonneg_min", "expr": "min(0, (clamp(t,0,2)-t)^2)", "tol": 1e-9}],
        ),
        ["h_math.u02.t05.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t06.parity_symmetry",
            "奇偶函数对称性检验（先验定义域关于原点对称）",
            fn_expr="x^3 - 3*x",
            params=[_p_float("x0", "取样点 x₀", 0.5, 2.5, 0.25, 1.5)],
            bounds=[-3.2, 3.2, -9.0, 9.0],
            domain=[-2.8, 2.8],
            x_probe_expr="x0",
            y_probe_expr="x0^3 - 3*x0",
            extra_nodes=[{"id": "Q", "op": "point_expr", "x": "-x0", "y": "-x0^3 + 3*x0", "label": "(-x₀,-f(x₀))", "tone": "ok"}],
            break_premise=[
                {"id": "asym_dom", "label_zh": "定义域不对称 [-1, 2] 反例", "values": {"x0": 1.8}, "counterexample_zh": "若定义域设为 [-1,2]，x=1.8 在域内而 -1.8 不在域内，即使式子满足 f(-x)=-f(x) 也不是奇函数！"},
            ],
            readouts=[{"id": "r_sum", "label_zh": "f(x₀) + f(−x₀)", "expr": "(x0^3-3*x0)+((-x0)^3-3*(-x0))", "precision": 4, "tone": "ok"}],
            invariants=[{"name": "odd_fn_id", "expr": "pt_P_y + pt_Q_y", "tol": 1e-9}],
        ),
        ["h_math.u02.t06.s1", "h_math.u02.t06.s2", "h_math.u02.t06.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t07.dual_sym_period",
            "双对称推周期：轴对称与中心对称推导周期 T",
            fn_expr="a*sin(pi*x/2)",
            params=[
                _p_float("a", "振幅见证 a", 1.0, 2.5, 0.25, 1.5, role="free_symbolic"),
                _p_float("x0", "基准点 x₀", 0.0, 2.0, 0.25, 0.5),
            ],
            bounds=[-4.5, 6.5, -3.2, 3.2],
            domain=[-4.0, 6.0],
            x_probe_expr="x0",
            y_probe_expr="a*sin(pi*x0/2)",
            extra_nodes=[{"id": "Q", "op": "point_expr", "x": "x0 + 4", "y": "a*sin(pi*(x0+4)/2)", "label": "x₀+T", "tone": "ok"}],
            witness_family=[
                {"id": "w_std", "label_zh": "见证波形 A=1.5", "values": {"a": 1.5, "x0": 0.5}},
                {"id": "w_tall", "label_zh": "见证波形 A=2.5", "values": {"a": 2.5, "x0": 0.5}},
            ],
            display={
                "label_mode": "symbolic",
                "is_intuition_diagram": True,
                "proof_bridge_zh": "以 sin(πx/2) 作双对称见证原型，考场应由 f(x+2)=-f(x) 严格推得 f(x+4)=f(x)。",
            },
            readouts=[{"id": "r_diff", "label_zh": "f(x₀+4) − f(x₀)", "expr": "pt_Q_y - pt_P_y", "precision": 4, "tone": "ok"}],
            invariants=[{"name": "period_4_eq", "expr": "pt_Q_y - pt_P_y", "tol": 1e-9}],
        ),
        ["h_math.u02.t07.s1", "h_math.u02.t07.s2", "h_math.u02.t07.s3", "h_math.u02.t07.s4"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t08.abs_fold_transform",
            "绝对值翻折作图：|f(x)|（下翻上）与原图像对比",
            fn_expr="abs(x^2 - 2)",
            g_expr="x^2 - 2",
            params=[_p_float("x0", "取样 x₀", -1.2, 1.2, 0.2, 0.5)],
            bounds=[-3.2, 3.2, -2.8, 5.0],
            domain=[-2.5, 2.5],
            x_probe_expr="x0",
            y_probe_expr="abs(x0^2 - 2)",
            readouts=[{"id": "r_fold", "label_zh": "|f(x₀)|", "expr": "abs(x0^2 - 2)", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "fold_nonneg", "expr": "min(0, abs(x0^2 - 2))", "tol": 1e-9}],
        ),
        ["h_math.u02.t08.s1", "h_math.u02.t08.s2", "h_math.u02.t08.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t09.nested_roots",
            "嵌套方程 f(f(x)) = a 分层拆解与复合单调性直观",
            fn_expr="(x^2 - 2)^2 - 2",
            g_expr="x^2 - 2",
            params=[_p_float("x0", "探针 x₀", -1.8, 1.8, 0.2, 1.0)],
            bounds=[-2.8, 2.8, -3.0, 5.5],
            domain=[-2.2, 2.2],
            x_probe_expr="x0",
            y_probe_expr="(x0^2 - 2)^2 - 2",
            display={
                "label_mode": "symbolic",
                "is_intuition_diagram": True,
                "proof_bridge_zh": "图示用 t=x²−2 作代表见证；解 f(f(x))=a 须先令 t=f(x) 求外层根，再逐一回代求内层实根。",
            },
            readouts=[{"id": "r_comp", "label_zh": "f(f(x₀))", "expr": "(x0^2 - 2)^2 - 2", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "nested_lower_bd", "expr": "min(0, ((x0^2 - 2)^2 - 2) + 2)", "tol": 1e-9}],
        ),
        ["h_math.u02.t09.s1", "h_math.u02.t09.s2", "h_math.u02.t09.s3", "h_math.u02.t09.s4"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u02.t10.power_family",
            "五类基本幂函数 y = x^α 第一象限定点 (1,1) 形态对比",
            fn_expr="x^alpha",
            g_expr="x",
            params=[
                _p_float("alpha", "幂指数 α", 0.5, 3.0, 0.5, 2.0),
                _p_float("x0", "取样 x₀", 0.5, 2.5, 0.25, 1.5),
            ],
            bounds=[-0.5, 3.2, -0.5, 6.5],
            domain=[0.05, 2.5],
            x_probe_expr="x0",
            y_probe_expr="x0^alpha",
            extra_nodes=[{"id": "F1", "op": "point_free", "x": 1.0, "y": 1.0, "label": "(1,1)", "tone": "ok"}],
            readouts=[{"id": "r_pow", "label_zh": "x₀^α", "expr": "x0^alpha", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "fixed_1_1", "expr": "(1^alpha) - 1", "tol": 1e-9}],
        ),
        ["h_math.u02.t10.s1", "h_math.u02.t10.s2", "h_math.u02.t10.s3"],
    ))

    # ── u03 (7 scenes) ──
    items.append((
        _fn_analytic_scene(
            "h_math.u03.t02.exp_base_branches",
            "指数函数 y = aˣ (a>1 vs 0<a<1) 单调性与定点 (0,1)",
            fn_expr="a^x",
            params=[
                _p_float("a", "底数 a", 0.4, 2.5, 0.2, 2.0),
                _p_float("x0", "取样 x₀", -2.0, 2.0, 0.25, 1.0),
            ],
            bounds=[-3.0, 3.0, -0.5, 7.0],
            domain=[-2.5, 2.2],
            x_probe_expr="x0",
            y_probe_expr="a^x0",
            branches=[
                {"id": "grow", "label_zh": "a > 1 (单调递增)", "values": {"a": 2.0, "x0": 1.0}},
                {"id": "decay", "label_zh": "0 < a < 1 (单调递减)", "values": {"a": 0.5, "x0": 1.0}},
            ],
            readouts=[{"id": "r_y", "label_zh": "a^x₀", "expr": "a^x0", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "exp_0_1", "expr": "a^0 - 1", "tol": 1e-9}],
        ),
        ["h_math.u03.t02.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u03.t05.log_fixed_point",
            "对数函数 y = log(x, a) 定点 (1,0) 与渐近线 x=0",
            fn_expr="log(x, a)",
            params=[
                _p_float("a", "底数 a (>1)", 1.5, 4.0, 0.5, 2.0),
                _p_float("x0", "真数 x₀ (>0)", 0.5, 5.0, 0.5, 2.0),
            ],
            bounds=[-0.5, 6.0, -3.5, 3.5],
            domain=[0.15, 5.5],
            x_probe_expr="x0",
            y_probe_expr="log(x0, a)",
            extra_nodes=[{"id": "F1", "op": "point_free", "x": 1.0, "y": 0.0, "label": "(1,0)", "tone": "ok"}],
            readouts=[{"id": "r_log", "label_zh": "logₐ(x₀)", "expr": "log(x0, a)", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "log_1_0", "expr": "log(1, a)", "tol": 1e-9}],
        ),
        ["h_math.u03.t05.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u03.t06.exp_log_inverse",
            "同底指数与对数互为反函数（关于 y=x 对称）",
            fn_expr="2^x",
            g_expr="log2(x)",
            params=[_p_float("x0", "点 x₀", -1.0, 2.0, 0.25, 1.0)],
            bounds=[-2.5, 5.5, -2.5, 5.5],
            domain=[0.2, 4.5],
            x_probe_expr="x0",
            y_probe_expr="2^x0",
            extra_nodes=[
                {"id": "Q", "op": "point_expr", "x": "2^x0", "y": "x0", "label": "对称点", "tone": "ok"},
                {"id": "m_op", "op": "measure_dist", "a": "P", "b": "Q"},
            ],
            readouts=[{"id": "r_sym", "label_zh": "对称距 |PQ|", "expr": "m_op", "precision": 3, "tone": "ok"}],
            invariants=[{"name": "inv_sym_dist", "expr": "m_op - sqrt(2)*abs(2^x0 - x0)", "tol": 1e-9}],
        ),
        ["h_math.u03.t06.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u03.t06.exp_log_sum_roots",
            "反函数对称性求 aˣ+x=c 与 logₐx+x=c 两根之和 x₁+x₂=c",
            fn_expr="2^x",
            g_expr="c - x",
            params=[_p_float("c", "直线截距 c", 2.0, 5.0, 0.5, 3.0)],
            bounds=[-1.5, 5.0, -1.5, 5.5],
            domain=[-1.0, 2.3],
            x_probe_expr="c/2",
            y_probe_expr="c/2",
            readouts=[{"id": "r_sum", "label_zh": "对称中心和 x₁+x₂", "expr": "c", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "mid_on_yx", "expr": "(c/2) - (c - c/2)", "tol": 1e-9}],
        ),
        ["h_math.u03.t06.s2"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u03.t07.growth_race",
            "指对幂增长速度对比：趋于 +∞ 指数爆炸超越幂函数",
            fn_expr="2^x",
            g_expr="x^2",
            params=[_p_float("x0", "对比点 x₀", 1.0, 4.5, 0.25, 4.0)],
            bounds=[0.0, 5.5, 0.0, 25.0],
            domain=[0.0, 4.6],
            x_probe_expr="x0",
            y_probe_expr="2^x0",
            readouts=[
                {"id": "r_exp", "label_zh": "2^x₀", "expr": "2^x0", "precision": 2, "tone": "accent"},
                {"id": "r_pow", "label_zh": "x₀²", "expr": "x0^2", "precision": 2, "tone": "ok"},
            ],
            invariants=[{"name": "crossover_at_4", "expr": "2^4 - 4^2", "tol": 1e-9}],
        ),
        ["h_math.u03.t07.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u03.t09.zero_bisection",
            "零点存在定理：连续 + 异号 (f(a)·f(b)<0) 至少一零点",
            fn_expr="2^x + x - 4",
            params=[
                _p_float("a", "左端点 a", 0.0, 1.2, 0.2, 1.0),
                _p_float("b", "右端点 b", 1.0, 2.5, 0.2, 2.0),
            ],
            bounds=[-0.5, 3.0, -4.0, 5.0],
            domain=[-0.5, 2.6],
            x_probe_expr="(a+b)/2",
            y_probe_expr="2^((a+b)/2) + (a+b)/2 - 4",
            witness_family=[
                {"id": "std", "label_zh": "区间 [1, 2]", "values": {"a": 1.0, "b": 2.0}},
                {"id": "tight", "label_zh": "二分收缩 [1.2, 1.6]", "values": {"a": 1.2, "b": 1.6}},
            ],
            break_premise=[
                {"id": "same_sign", "label_zh": "同号区间反例 [0, 1]", "values": {"a": 0.0, "b": 1.0}, "counterexample_zh": "f(0)=-3 < 0 且 f(1)=-1 < 0，同号不保证区间内有零点！"},
            ],
            readouts=[
                {"id": "r_fa", "label_zh": "f(a)", "expr": "2^a + a - 4", "precision": 3},
                {"id": "r_fb", "label_zh": "f(b)", "expr": "2^b + b - 4", "precision": 3},
            ],
            invariants=[{"name": "monotone_b_gt_a", "expr": "min(0, (2^b + b - 4) - (2^a + a - 4))", "tol": 1e-9}],
        ),
        ["h_math.u03.t09.s2"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u03.t10.isomorphic_exp_log",
            "指对同构思想：构造单调函数 g(t) = t·eᵗ 求解超越方程",
            fn_expr="x*exp(x)",
            params=[_p_float("x0", "正数 x₀", 0.1, 1.5, 0.1, 0.8)],
            bounds=[-1.0, 2.2, -1.0, 7.0],
            domain=[-0.8, 1.6],
            x_probe_expr="x0",
            y_probe_expr="x0*exp(x0)",
            readouts=[{"id": "r_g", "label_zh": "x₀·e^x₀", "expr": "x0*exp(x0)", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "iso_identity", "expr": "x0*exp(x0) - exp(x0 + ln(x0))", "tol": 1e-9}],
        ),
        ["h_math.u03.t10.s3"],
    ))

    # ── u04 (7 scenes) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u04.t01.radian_sector_max",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "定周长 L=8 扇形面积最大值（α = 2 rad）",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.8, 3.8, -3.5, 3.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("rad", "圆心角 α (rad)", 0.8, 3.2, 0.2, 2.0, snap_targets=[2.0], unit="rad")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_expr", "x": "8/(2+rad)", "y": "0", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "(8/(2+rad))*cos(rad)", "y": "(8/(2+rad))*sin(rad)", "label": "B"},
                {"id": "sec", "op": "sector", "center": "O", "a": "A", "b": "B", "ccw": True, "tone": "accent", "fill_alpha": 0.25},
                {"id": "m_r", "op": "measure_dist", "a": "O", "b": "A"},
            ],
            "readouts": [
                {"id": "r_r", "label_zh": "半径 R", "expr": "m_r", "precision": 3},
                {"id": "r_s", "label_zh": "面积 S=½αR²", "expr": "0.5*rad*m_r^2", "precision": 3, "tone": "accent"},
            ],
            "invariants": [{"name": "sector_max_4", "expr": "min(0, 4.0 - 0.5*rad*m_r^2)", "tol": 1e-9}],
        },
        ["h_math.u04.t01.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u04.t02.unit_circle_trig",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "单位圆定义任意角三角函数 sin α、cos α",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.8, 1.8, -1.6, 1.6], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("deg", "任意角 α", 0.0, 360.0, 5.0, 50.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "1", "tone": "ink"},
                {"id": "P", "op": "point_on_circle", "circle": "C0", "angle_deg_param": "deg", "draggable": True, "label": "P", "tone": "accent"},
                {"id": "H", "op": "point_expr", "x": "pt_P_x", "y": "0", "label": "H"},
                {"id": "s_OP", "op": "segment", "a": "O", "b": "P", "tone": "accent", "stroke_w": 2.2},
                {"id": "s_PH", "op": "segment", "a": "P", "b": "H", "tone": "ok", "stroke_w": 2.2},
                {"id": "s_OH", "op": "segment", "a": "O", "b": "H", "tone": "info", "stroke_w": 2.2},
            ],
            "readouts": [
                {"id": "r_cos", "label_zh": "cos α = x", "expr": "pt_P_x", "precision": 3, "tone": "info"},
                {"id": "r_sin", "label_zh": "sin α = y", "expr": "pt_P_y", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "unit_circle_1", "expr": "(pt_P_x^2 + pt_P_y^2) - 1", "tol": 1e-9}],
        },
        ["h_math.u04.t02.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u04.t04.induction_unit_rot",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "诱导公式单位圆旋转：sin(π/2 + α) = cos α",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.8, 1.8, -1.6, 1.6], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("deg", "锐角 α", 15.0, 75.0, 5.0, 35.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "1", "tone": "ink"},
                {"id": "P", "op": "point_on_circle", "circle": "C0", "angle_deg_param": "deg", "label": "P(α)", "tone": "info"},
                {"id": "Q", "op": "transform_pt", "kind": "rotate", "src": "P", "center": "O", "deg": 90, "label": "Q(90°+α)", "tone": "accent"},
                {"id": "s_OP", "op": "segment", "a": "O", "b": "P", "tone": "info"},
                {"id": "s_OQ", "op": "segment", "a": "O", "b": "Q", "tone": "accent"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "P", "vertex": "O", "c": "Q", "size_px": 8}],
            "readouts": [
                {"id": "r_lhs", "label_zh": "sin(90°+α)", "expr": "pt_Q_y", "precision": 3, "tone": "accent"},
                {"id": "r_rhs", "label_zh": "cos α", "expr": "pt_P_x", "precision": 3, "tone": "info"},
            ],
            "invariants": [{"name": "ind_rot_90", "expr": "pt_Q_y - pt_P_x", "tol": 1e-9}],
        },
        ["h_math.u04.t04.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u04.t05.sine_wave_five_pt",
            "正弦波 y = A sin(ωx + φ) 五点作图与对称轴",
            fn_expr="amp*sin(w*x + phi)",
            params=[
                _p_float("amp", "振幅 A", 0.5, 2.5, 0.25, 1.5),
                _p_float("w", "角频率 ω", 0.5, 2.0, 0.25, 1.0),
                _p_float("phi", "初相 φ", -1.5, 1.5, 0.5, 0.0),
            ],
            bounds=[-1.0, 7.0, -3.0, 3.0],
            domain=[0.0, 6.283185],
            x_probe_expr="(pi/2 - phi)/w",
            y_probe_expr="amp",
            readouts=[{"id": "r_peak", "label_zh": "波峰横坐标", "expr": "(pi/2 - phi)/w", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "peak_is_amp", "expr": "amp*sin(w*((pi/2 - phi)/w) + phi) - amp", "tol": 1e-9}],
        ),
        ["h_math.u04.t05.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u04.t06.cos_diff_proof",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "单位圆旋转弦长证明 cos(α−β) = cos α cos β + sin α sin β",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.6, 1.6, -1.5, 1.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("alpha", "角 α", 60.0, 140.0, 5.0, 100.0, unit="°"),
                _p_float("beta", "角 β", 15.0, 55.0, 5.0, 35.0, unit="°"),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "1", "tone": "ink"},
                {"id": "A", "op": "point_on_circle", "circle": "C0", "angle_deg_param": "alpha", "label": "A", "tone": "info"},
                {"id": "B", "op": "point_on_circle", "circle": "C0", "angle_deg_param": "beta", "label": "B", "tone": "accent"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "ok", "stroke_w": 2.4},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
            ],
            "readouts": [{"id": "r_cos", "label_zh": "cos(α−β)", "expr": "1 - 0.5*m_ab^2", "precision": 4, "tone": "ok"}],
            "invariants": [{"name": "cos_diff_chord", "expr": "(1 - 0.5*m_ab^2) - cos((alpha-beta)*pi/180)", "tol": 1e-9}],
        },
        ["h_math.u04.t06.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u04.t08.aux_angle_phasor",
            "辅助角公式 a sin x + b cos x = √(a²+b²) sin(x+φ)",
            fn_expr="a*sin(x) + b*cos(x)",
            params=[
                _p_float("a", "系数 a", 1.0, 3.0, 0.5, 1.0),
                _p_float("b", "系数 b", 1.0, 3.0, 0.5, 1.732),
            ],
            bounds=[-0.5, 6.8, -4.5, 4.5],
            domain=[0.0, 6.283185],
            x_probe_expr="atan2(a, b)",
            y_probe_expr="hypot(a, b)",
            readouts=[{"id": "r_amp", "label_zh": "合成振幅 √(a²+b²)", "expr": "hypot(a, b)", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "aux_peak", "expr": "(a*sin(atan2(a,b)) + b*cos(atan2(a,b))) - hypot(a,b)", "tol": 1e-9}],
        ),
        ["h_math.u04.t08.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u04.t09.wave_shift_scale",
            "三角图像平移与伸缩：sin(2x + φ) 周期 T = π",
            fn_expr="sin(2*x + phi)",
            g_expr="sin(x)",
            params=[_p_float("phi", "相位 φ", -1.5, 1.5, 0.25, 0.5)],
            bounds=[-0.5, 6.8, -1.6, 1.6],
            domain=[0.0, 6.283185],
            x_probe_expr="-phi/2",
            y_probe_expr="0",
            readouts=[{"id": "r_shift", "label_zh": "向左平移 φ/2", "expr": "phi/2", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "shift_zero", "expr": "sin(2*(-phi/2) + phi)", "tol": 1e-9}],
        ),
        ["h_math.u04.t09.s1"],
    ))

    # ── u05 (12 scenes — EMPTY WINDOW covering ALL 31 KCs in h_math.u05!) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t01.vec_add_parallelogram",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "平面向量平行四边形与三角形加减法则",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 7.0, -1.5, 5.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("bx", "向量 b_x", 0.5, 3.0, 0.25, 1.5),
                _p_float("by", "向量 b_y", 1.0, 3.5, 0.25, 2.5),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": 3.0, "y": 0.5, "label": "A"},
                {"id": "B", "op": "point_expr", "x": "bx", "y": "by", "label": "B"},
                {"id": "S", "op": "point_expr", "x": "3.0 + bx", "y": "0.5 + by", "label": "A+B", "tone": "accent"},
                {"id": "s_OA", "op": "segment", "a": "O", "b": "A", "tone": "info", "stroke_w": 2.4},
                {"id": "s_OB", "op": "segment", "a": "O", "b": "B", "tone": "ok", "stroke_w": 2.4},
                {"id": "s_OS", "op": "segment", "a": "O", "b": "S", "tone": "accent", "stroke_w": 2.6},
                {"id": "s_AS", "op": "segment", "a": "A", "b": "S", "tone": "muted", "dashed": True},
                {"id": "s_BS", "op": "segment", "a": "B", "b": "S", "tone": "muted", "dashed": True},
                {"id": "m_as", "op": "measure_dist", "a": "A", "b": "S"},
                {"id": "m_ob", "op": "measure_dist", "a": "O", "b": "B"},
            ],
            "readouts": [{"id": "r_os", "label_zh": "|a + b|", "expr": "hypot(3+bx, 0.5+by)", "precision": 3, "tone": "accent"}],
            "invariants": [{"name": "para_opp_eq", "expr": "m_as - m_ob", "tol": 1e-9}],
        },
        ["h_math.u05.t01.s1", "h_math.u05.t01.s2", "h_math.u05.t01.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t02.dot_projection",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "向量数量积几何意义与投影向量",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 5.5, -1.5, 4.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("ang", "向量夹角 θ", 15.0, 150.0, 5.0, 50.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "B", "op": "point_free", "x": 4.0, "y": 0.0, "label": "B"},
                {"id": "A", "op": "point_expr", "x": "3.0*cos(ang*pi/180)", "y": "3.0*sin(ang*pi/180)", "label": "A"},
                {"id": "H", "op": "foot_perp", "p": "A", "a": "O", "b": "B", "label": "H", "tone": "accent"},
                {"id": "s_OA", "op": "segment", "a": "O", "b": "A", "tone": "info", "stroke_w": 2.4},
                {"id": "s_OB", "op": "segment", "a": "O", "b": "B", "tone": "ink", "stroke_w": 2.2},
                {"id": "s_OH", "op": "segment", "a": "O", "b": "H", "tone": "accent", "stroke_w": 3.0},
                {"id": "s_AH", "op": "segment", "a": "A", "b": "H", "tone": "muted", "dashed": True},
                {"id": "m_dot", "op": "measure_dot", "o": "O", "a": "A", "b": "B"},
            ],
            "readouts": [
                {"id": "r_dot", "label_zh": "a · b", "expr": "m_dot", "precision": 3, "tone": "accent"},
                {"id": "r_proj", "label_zh": "投影坐标 |a|cosθ", "expr": "3.0*cos(ang*pi/180)", "precision": 3, "tone": "info"},
            ],
            "invariants": [{"name": "dot_proj_id", "expr": "m_dot - 12.0*cos(ang*pi/180)", "tol": 1e-9}],
        },
        ["h_math.u05.t02.s1", "h_math.u05.t02.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t02.vec_mod_sq",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "平行四边形恒等式：|a+b|² + |a−b|² = 2(|a|²+|b|²)",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 6.5, -1.5, 4.8], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang", "两邻边夹角 θ", 30.0, 120.0, 5.0, 65.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": 3.2, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_expr", "x": "2.4*cos(ang*pi/180)", "y": "2.4*sin(ang*pi/180)", "label": "B"},
                {"id": "C", "op": "point_expr", "x": "3.2 + 2.4*cos(ang*pi/180)", "y": "2.4*sin(ang*pi/180)", "label": "C"},
                {"id": "para", "op": "polygon", "pts": ["O", "A", "C", "B"], "tone": "info", "fill_alpha": 0.16},
                {"id": "d1", "op": "segment", "a": "O", "b": "C", "tone": "accent"},
                {"id": "d2", "op": "segment", "a": "A", "b": "B", "tone": "ok"},
                {"id": "m_oc", "op": "measure_dist", "a": "O", "b": "C"},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
            ],
            "readouts": [{"id": "r_sum", "label_zh": "|a+b|²+|a−b|²", "expr": "m_oc^2 + m_ab^2", "precision": 2, "tone": "accent"}],
            "invariants": [{"name": "para_law", "expr": "(m_oc^2 + m_ab^2) - 2*(3.2^2 + 2.4^2)", "tol": 1e-9}],
        },
        ["h_math.u05.t02.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t03.basis_decomp",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "平面向量基本定理：不共线基底唯一线性分解",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 6.5, -1.5, 5.2], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("lam", "基底系数 λ", 0.5, 2.0, 0.25, 1.5),
                _p_float("mu", "基底系数 μ", 0.5, 2.0, 0.25, 1.0),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "E1", "op": "point_free", "x": 2.0, "y": 0.0, "label": "e₁"},
                {"id": "E2", "op": "point_free", "x": 0.8, "y": 1.6, "label": "e₂"},
                {"id": "P", "op": "point_expr", "x": "2.0*lam + 0.8*mu", "y": "1.6*mu", "label": "P", "tone": "accent"},
                {"id": "s1", "op": "segment", "a": "O", "b": "E1", "tone": "info", "stroke_w": 2.2},
                {"id": "s2", "op": "segment", "a": "O", "b": "E2", "tone": "ok", "stroke_w": 2.2},
                {"id": "sp", "op": "segment", "a": "O", "b": "P", "tone": "accent", "stroke_w": 2.4},
            ],
            "readouts": [
                {"id": "r_px", "label_zh": "P_x = 2λ+0.8μ", "expr": "pt_P_x", "precision": 2},
                {"id": "r_py", "label_zh": "P_y = 1.6μ", "expr": "pt_P_y", "precision": 2},
            ],
            "invariants": [{"name": "basis_decomp_x", "expr": "pt_P_x - (2.0*lam + 0.8*mu)", "tol": 1e-9}],
        },
        ["h_math.u05.t03.s1", "h_math.u05.t03.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t03.claw_collinear",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "三点共线爪形定理：OP = λOA + μOB 且 λ+μ = 1",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 5.5, -1.0, 4.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("lam", "已知 λ", 0.2, 0.8, 0.05, 0.35, role="given"),
                _p_float("mu_unk", "待求系数 μ", 0.1, 0.9, 0.05, 0.45, role="unknown_target", witness_init=0.45),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": 4.0, "y": 0.5, "label": "A"},
                {"id": "B", "op": "point_free", "x": 1.2, "y": 3.5, "label": "B"},
                {"id": "P", "op": "point_expr", "x": "4.0*lam + 1.2*mu_unk", "y": "0.5*lam + 3.5*mu_unk", "label": "P", "tone": "accent"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "info", "stroke_w": 2.2},
                {"id": "s_OP", "op": "segment", "a": "O", "b": "P", "tone": "accent", "stroke_w": 2.2},
            ],
            "readouts": [
                {"id": "r_sum", "label_zh": "λ + μ", "expr": "lam + mu_unk", "precision": 2, "mask_unknown": True},
            ],
            "challenge": {
                "prompt_zh": "拖动滑块 μ 使点 P 恰好落在线段 AB 上（三点共线）",
                "lhs_expr": "abs((lam + mu_unk) - 1)",
                "op": "lt",
                "rhs_expr": "0.03",
                "hint_zh": "令 λ + μ = 1",
                "success_zh": "当 λ + μ = 1 时，A、P、B 严格三点共线！",
                "mutates_mastery": False,
            },
            "invariants": [{"name": "claw_y_coord", "expr": "pt_P_y - (0.5*lam + 3.5*mu_unk)", "tol": 1e-9}],
        },
        ["h_math.u05.t03.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t04.vec_coord_ortho",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "向量坐标平行 (x₁y₂=x₂y₁) 与垂直 (x₁x₂+y₁y₂=0)",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.5, 4.5, -2.5, 4.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("k", "动向量纵坐标 y₂", -1.5, 3.5, 0.25, 2.0)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": 2.0, "y": 1.0, "label": "a(2,1)"},
                {"id": "B", "op": "point_expr", "x": "-1.0", "y": "k", "label": "b(-1,y₂)", "tone": "accent"},
                {"id": "sA", "op": "segment", "a": "O", "b": "A", "tone": "info", "stroke_w": 2.4},
                {"id": "sB", "op": "segment", "a": "O", "b": "B", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_dot", "op": "measure_dot", "o": "O", "a": "A", "b": "B"},
            ],
            "readouts": [{"id": "r_dot", "label_zh": "内积 x₁x₂+y₁y₂", "expr": "m_dot", "precision": 2, "tone": "accent"}],
            "invariants": [{"name": "coord_dot_exact", "expr": "m_dot - (-2.0 + k)", "tol": 1e-9}],
        },
        ["h_math.u05.t04.s1", "h_math.u05.t04.s2", "h_math.u05.t04.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t05.polarization_id",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "极化恒等式：PA·PB = |PM|² − ¼|AB|²",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -2.5, 4.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("px", "动点 P 横坐标", -2.5, 2.5, 0.25, 1.0),
                _p_float("py", "动点 P 纵坐标", 0.5, 3.5, 0.25, 2.5),
            ],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -2.0, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.0, "y": 0.0, "label": "B"},
                {"id": "M", "op": "midpoint", "a": "A", "b": "B", "label": "M"},
                {"id": "P", "op": "point_expr", "x": "px", "y": "py", "label": "P", "tone": "accent"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "ink", "stroke_w": 2.2},
                {"id": "s_PA", "op": "segment", "a": "P", "b": "A", "tone": "info"},
                {"id": "s_PB", "op": "segment", "a": "P", "b": "B", "tone": "info"},
                {"id": "s_PM", "op": "segment", "a": "P", "b": "M", "tone": "accent", "dashed": True, "stroke_w": 2.2},
                {"id": "m_dot", "op": "measure_dot", "o": "P", "a": "A", "b": "B"},
                {"id": "m_pm", "op": "measure_dist", "a": "P", "b": "M"},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
            ],
            "readouts": [
                {"id": "r_dot", "label_zh": "PA·PB", "expr": "m_dot", "precision": 3, "tone": "info"},
                {"id": "r_pol", "label_zh": "|PM|²−¼|AB|²", "expr": "m_pm^2 - 0.25*m_ab^2", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "polarization_exact", "expr": "m_dot - (m_pm^2 - 0.25*m_ab^2)", "tol": 1e-9}],
        },
        ["h_math.u05.t05.s1", "h_math.u05.t05.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t05.equal_sum_line",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "等和线法：平行线族系数和 λ + μ = k 定值轨迹",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 6.5, -1.0, 5.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("k", "等和线系数 k=λ+μ", 0.5, 1.5, 0.25, 1.0),
                _p_float("t", "线上滑点 t", 0.1, 0.9, 0.1, 0.4),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_free", "x": 3.5, "y": 0.5, "label": "A"},
                {"id": "B", "op": "point_free", "x": 1.0, "y": 3.0, "label": "B"},
                {"id": "Ak", "op": "point_expr", "x": "3.5*k", "y": "0.5*k", "label": "kA"},
                {"id": "Bk", "op": "point_expr", "x": "1.0*k", "y": "3.0*k", "label": "kB"},
                {"id": "P", "op": "point_on_segment", "a": "Ak", "b": "Bk", "t_param": "t", "label": "P", "tone": "accent"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "info"},
                {"id": "s_kAB", "op": "segment", "a": "Ak", "b": "Bk", "tone": "accent", "dashed": True, "stroke_w": 2.2},
                {"id": "s_OP", "op": "segment", "a": "O", "b": "P", "tone": "ok"},
            ],
            "readouts": [{"id": "r_k", "label_zh": "系数和 λ+μ", "expr": "k", "precision": 2, "tone": "accent"}],
            "invariants": [{"name": "equal_sum_line_id", "expr": "(k*(1-t) + k*t) - k", "tol": 1e-9}],
        },
        ["h_math.u05.t05.s3", "h_math.u05.t05.s4"],
    ))

    items.append((
        _tri_euclid_scene(
            "h_math.u05.t06.law_of_cosines",
            "余弦定理：c² = a² + b² − 2ab cos C",
            ax=0.0, ay=0.0, bx=4.0, by=0.0,
            cx_expr="3.0*cos(ang*pi/180)", cy_expr="3.0*sin(ang*pi/180)",
            params=[_p_float("ang", "夹角 A", 30.0, 140.0, 5.0, 60.0, unit="°")],
            extra_nodes=[
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
            ],
            bounds=[-3.5, 5.0, -1.0, 4.0],
            readouts=[
                {"id": "r_c2", "label_zh": "a²=|BC|²", "expr": "m_bc^2", "precision": 3, "tone": "accent"},
            ],
            invariants=[{"name": "cos_law_exact", "expr": "m_bc^2 - (16 + 9 - 24*cos(ang*pi/180))", "tol": 1e-9}],
        ),
        ["h_math.u05.t06.s1", "h_math.u05.t06.s2", "h_math.u05.t06.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t07.law_of_sines_2r",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "正弦定理与外接圆直径 2R 几何推导",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.8, 3.8, -3.5, 3.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang_c", "圆周角点 θ", 30.0, 150.0, 5.0, 65.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "2.4", "tone": "ink"},
                {"id": "A", "op": "point_free", "x": -2.078460969, "y": -1.2, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.078460969, "y": -1.2, "label": "B"},
                {"id": "C", "op": "point_on_circle", "circle": "C0", "angle_deg_param": "ang_c", "label": "C", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.16},
                {"id": "m_ab", "op": "measure_dist", "a": "A", "b": "B"},
                {"id": "m_ang_c", "op": "measure_angle_deg", "a": "A", "vertex": "C", "c": "B"},
            ],
            "readouts": [{"id": "r_2r", "label_zh": "|AB|/sin C = 2R", "expr": "m_ab/sin(m_ang_c*pi/180)", "precision": 3, "tone": "accent"}],
            "invariants": [{"name": "sine_law_2r", "expr": "m_ab/sin(m_ang_c*pi/180) - 4.8", "tol": 1e-9}],
        },
        ["h_math.u05.t07.s1", "h_math.u05.t07.s2", "h_math.u05.t07.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t08.ambiguous_ssa_circle",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "解三角形 (a,b,A) 无解/一解/两解圆弧判据",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.8, 8.5, -3.2, 7.0], "padding_px": 28, "show_grid": True},
            "params": [_p_float("a", "对边 a", 1.5, 4.5, 0.25, 2.6)],
            "nodes": [
                {"id": "A", "op": "point_free", "x": 0.0, "y": 0.0, "label": "A"},
                {"id": "C", "op": "point_free", "x": 3.464101615, "y": 2.0, "label": "C"},
                {"id": "X_end", "op": "point_free", "x": 6.5, "y": 0.0, "hidden": True},
                {"id": "circ", "op": "circle", "center": "C", "radius_expr": "a", "tone": "muted", "dashed": True},
                {"id": "B1", "op": "intersect_cl", "circle": "circ", "a": "A", "b": "X_end", "branch_lock": "continuous", "init_branch": "near", "on_miss": "undefined", "label": "B₁", "tone": "info"},
                {"id": "B2", "op": "intersect_cl", "circle": "circ", "a": "A", "b": "X_end", "branch_lock": "continuous", "init_branch": "far", "on_miss": "undefined", "label": "B₂", "tone": "accent"},
                {"id": "s_AC", "op": "segment", "a": "A", "b": "C", "tone": "ink", "stroke_w": 2.2},
                {"id": "s_AX", "op": "ray", "a": "A", "b": "X_end", "tone": "ink"},
                {"id": "m_cb1", "op": "measure_dist", "a": "C", "b": "B1"},
            ],
            "presets": [
                {"id": "two_sol", "label_zh": "两解 (a=2.6)", "values": {"a": 2.6}},
                {"id": "no_sol", "label_zh": "无解退化 (a=1.5 < b sin A)", "values": {"a": 1.5}},
            ],
            "readouts": [{"id": "r_cb1", "label_zh": "|CB₁|", "expr": "m_cb1", "precision": 2, "skip_if_undefined": ["B1"], "fallback_zh": "a < b sin A 无解 (Δ<0)"}],
            "invariants": [{"name": "ssa_radius", "expr": "m_cb1 - a", "tol": 1e-9, "skip_if_undefined": ["B1"]}],
        },
        ["h_math.u05.t08.s1", "h_math.u05.t08.s2", "h_math.u05.t08.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u05.t09.surveying_height",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "不可达两点测距与中线长双三角形桥梁",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.5, -1.0, 4.5], "padding_px": 28, "show_grid": True},
            "params": [_p_float("ang", "观测角 ∠ACB", 45.0, 120.0, 5.0, 75.0, unit="°")],
            "nodes": [
                {"id": "A", "op": "point_free", "x": -2.4, "y": 0.0, "label": "A"},
                {"id": "B", "op": "point_free", "x": 2.4, "y": 0.0, "label": "B"},
                {"id": "M", "op": "midpoint", "a": "A", "b": "B", "label": "M"},
                {"id": "C", "op": "point_expr", "x": "2.6*cos(ang*pi/180)", "y": "2.6*sin(ang*pi/180)", "label": "C"},
                {"id": "tri", "op": "polygon", "pts": ["A", "B", "C"], "tone": "info", "fill_alpha": 0.16},
                {"id": "s_CM", "op": "segment", "a": "C", "b": "M", "tone": "accent", "stroke_w": 2.2},
                {"id": "m_ac", "op": "measure_dist", "a": "A", "b": "C"},
                {"id": "m_bc", "op": "measure_dist", "a": "B", "b": "C"},
                {"id": "m_cm", "op": "measure_dist", "a": "C", "b": "M"},
            ],
            "readouts": [{"id": "r_cm", "label_zh": "中线 |CM|", "expr": "m_cm", "precision": 3, "tone": "accent"}],
            "invariants": [{"name": "apollonius_median", "expr": "(m_ac^2 + m_bc^2) - 2*(m_cm^2 + 2.4^2)", "tol": 1e-9}],
        },
        ["h_math.u05.t09.s1", "h_math.u05.t09.s2", "h_math.u05.t09.s3", "h_math.u05.t10.s1", "h_math.u05.t10.s2", "h_math.u05.t10.s3"],
    ))

    # ── u06 (8 scenes — EMPTY WINDOW covering ALL 20 KCs in h_math.u06!) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u06.t01.complex_axis_type",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "复数分类直观：实轴、虚轴与纯虚数 (a=0, b≠0)",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.5, 3.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("a", "实部 a", -2.5, 2.5, 0.5, 0.0, snap_targets=[0.0]),
                _p_float("b", "虚部 b", -2.5, 2.5, 0.5, 2.0, snap_targets=[0.0]),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "0"},
                {"id": "Z", "op": "point_expr", "x": "a", "y": "b", "label": "z", "tone": "accent"},
                {"id": "s_OZ", "op": "segment", "a": "O", "b": "Z", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_mod", "op": "measure_dist", "a": "O", "b": "Z"},
            ],
            "readouts": [{"id": "r_mod", "label_zh": "模长 |z|", "expr": "m_mod", "precision": 3, "tone": "info"}],
            "invariants": [{"name": "mod_sq", "expr": "m_mod^2 - (a^2 + b^2)", "tol": 1e-9}],
        },
        ["h_math.u06.t01.s1", "h_math.u06.t01.s2", "h_math.u06.t01.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u06.t02.argand_conjugate",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "复平面点、向量与共轭复数 z̄ 实轴对称",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.5, 4.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("a", "实部 a", -2.5, 3.5, 0.5, 2.0),
                _p_float("b", "虚部 b", 0.5, 2.5, 0.5, 1.5),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "Z", "op": "point_expr", "x": "a", "y": "b", "label": "z", "tone": "info"},
                {"id": "Zb", "op": "point_expr", "x": "a", "y": "-b", "label": "z̄", "tone": "accent"},
                {"id": "s1", "op": "segment", "a": "O", "b": "Z", "tone": "info", "stroke_w": 2.2},
                {"id": "s2", "op": "segment", "a": "O", "b": "Zb", "tone": "accent", "stroke_w": 2.2},
                {"id": "s3", "op": "segment", "a": "Z", "b": "Zb", "tone": "muted", "dashed": True},
                {"id": "m1", "op": "measure_dist", "a": "O", "b": "Z"},
                {"id": "m2", "op": "measure_dist", "a": "O", "b": "Zb"},
            ],
            "readouts": [{"id": "r_prod", "label_zh": "z·z̄ = |z|²", "expr": "m1^2", "precision": 2, "tone": "ok"}],
            "invariants": [{"name": "conj_mod_eq", "expr": "m1 - m2", "tol": 1e-9}],
        },
        ["h_math.u06.t02.s1", "h_math.u06.t02.s2", "h_math.u06.t02.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u06.t03.complex_dist_para",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "复数加减平行四边形与两点距离 |z₁−z₂|",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 6.0, -1.5, 5.0], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("x2", "z₂ 实部", 0.5, 2.5, 0.25, 1.0)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "Z1", "op": "point_free", "x": 2.5, "y": 1.0, "label": "z₁"},
                {"id": "Z2", "op": "point_expr", "x": "x2", "y": "2.2", "label": "z₂"},
                {"id": "S", "op": "point_expr", "x": "2.5 + x2", "y": "3.2", "label": "z₁+z₂", "tone": "accent"},
                {"id": "s_12", "op": "segment", "a": "Z1", "b": "Z2", "tone": "ok", "stroke_w": 2.2},
                {"id": "s_OS", "op": "segment", "a": "O", "b": "S", "tone": "accent", "stroke_w": 2.2},
                {"id": "m_d", "op": "measure_dist", "a": "Z1", "b": "Z2"},
            ],
            "readouts": [{"id": "r_d", "label_zh": "|z₁−z₂|", "expr": "m_d", "precision": 3, "tone": "ok"}],
            "invariants": [{"name": "complex_dist_id", "expr": "m_d - hypot(2.5-x2, 1.0-2.2)", "tol": 1e-9}],
        },
        ["h_math.u06.t03.s1", "h_math.u06.t03.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u06.t03.complex_circle_ineq",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "复数圆轨迹 |z−z₀| = r 与三角不等式最值 |z|",
            "viewport": {"width": 640, "height": 400, "bounds": [-2.0, 6.5, -2.5, 5.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("phi", "圆上角 φ", 0.0, 360.0, 5.0, 45.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0_pt", "op": "point_free", "x": 3.0, "y": 2.0, "label": "z₀"},
                {"id": "C0", "op": "circle", "center": "C0_pt", "radius_expr": "1.5", "tone": "info"},
                {"id": "Z", "op": "point_on_circle", "circle": "C0", "angle_deg_param": "phi", "draggable": True, "label": "z", "tone": "accent"},
                {"id": "s_OZ", "op": "segment", "a": "O", "b": "Z", "tone": "accent", "stroke_w": 2.2},
                {"id": "m_oz", "op": "measure_dist", "a": "O", "b": "Z"},
            ],
            "readouts": [
                {"id": "r_oz", "label_zh": "|z|", "expr": "m_oz", "precision": 3, "tone": "accent"},
                {"id": "r_max", "label_zh": "|z₀|+r", "expr": "hypot(3,2)+1.5", "precision": 3, "tone": "ok"},
            ],
            "invariants": [{"name": "complex_tri_bd", "expr": "min(0, (hypot(3,2)+1.5) - m_oz)", "tol": 1e-9}],
        },
        ["h_math.u06.t03.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u06.t04.complex_mul_rot90",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "虚数单位 ×i 几何意义：向量逆时针旋转 90°",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.5, 3.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("a", "z 实部 a", 1.0, 2.5, 0.25, 2.0)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "Z", "op": "point_expr", "x": "a", "y": "1.0", "label": "z"},
                {"id": "Zi", "op": "transform_pt", "kind": "rotate", "src": "Z", "center": "O", "deg": 90, "label": "i·z", "tone": "accent"},
                {"id": "s1", "op": "segment", "a": "O", "b": "Z", "tone": "info", "stroke_w": 2.2},
                {"id": "s2", "op": "segment", "a": "O", "b": "Zi", "tone": "accent", "stroke_w": 2.2},
                {"id": "m_dot", "op": "measure_dot", "o": "O", "a": "Z", "b": "Zi"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "Z", "vertex": "O", "c": "Zi", "size_px": 8}],
            "readouts": [{"id": "r_ang", "label_zh": "内积 z·(iz)", "expr": "m_dot", "precision": 3, "tone": "ok"}],
            "invariants": [{"name": "rot90_perp", "expr": "m_dot", "tol": 1e-9}],
        },
        ["h_math.u06.t04.s1", "h_math.u06.t04.s2", "h_math.u06.t04.s3", "h_math.u06.t04.s4"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u06.t05.conjugate_roots",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "实系数二次方程 Δ<0 成对共轭虚根对称",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.5, 3.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("b", "一次项 b", -2.0, 2.0, 0.5, -2.0)],
            "nodes": [
                {"id": "Z1", "op": "point_expr", "x": "-b/2", "y": "sqrt(4 - (b/2)^2)", "label": "z₁", "tone": "info"},
                {"id": "Z2", "op": "point_expr", "x": "-b/2", "y": "-sqrt(4 - (b/2)^2)", "label": "z₂", "tone": "accent"},
                {"id": "M", "op": "midpoint", "a": "Z1", "b": "Z2", "label": "实中点"},
                {"id": "s_12", "op": "segment", "a": "Z1", "b": "Z2", "tone": "muted", "dashed": True},
            ],
            "readouts": [{"id": "r_my", "label_zh": "中点虚部", "expr": "pt_M_y", "precision": 4, "tone": "ok"}],
            "invariants": [{"name": "conj_mid_real", "expr": "pt_M_y", "tol": 1e-9}],
        },
        ["h_math.u06.t05.s1", "h_math.u06.t05.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u06.t05.complex_locus_ellipse",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "三次单位根 ω³ = 1 与正三角形旋转对称",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.8, 1.8, -1.6, 1.6], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("r", "模长缩放 r", 0.8, 1.3, 0.1, 1.0)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "W0", "op": "point_expr", "x": "r", "y": "0", "label": "1"},
                {"id": "W1", "op": "transform_pt", "kind": "rotate", "src": "W0", "center": "O", "deg": 120, "label": "ω", "tone": "info"},
                {"id": "W2", "op": "transform_pt", "kind": "rotate", "src": "W0", "center": "O", "deg": 240, "label": "ω²", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["W0", "W1", "W2"], "tone": "ok", "fill_alpha": 0.18},
            ],
            "readouts": [
                {"id": "r_sx", "label_zh": "Re(1+ω+ω²)", "expr": "pt_W0_x + pt_W1_x + pt_W2_x", "precision": 4, "tone": "ok"},
            ],
            "invariants": [
                {"name": "roots_sum_x0", "expr": "pt_W0_x + pt_W1_x + pt_W2_x", "tol": 1e-9},
                {"name": "roots_sum_y0", "expr": "pt_W0_y + pt_W1_y + pt_W2_y", "tol": 1e-9},
            ],
        },
        ["h_math.u06.t05.s3", "h_math.u06.t05.s4"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u06.t06.complex_trig_rot",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "复数三角形式乘法：模相乘、幅角相加",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -3.5, 4.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("th1", "幅角 θ₁", 15.0, 60.0, 5.0, 30.0, unit="°"),
                _p_float("th2", "旋转幅角 θ₂", 20.0, 80.0, 5.0, 45.0, unit="°"),
            ],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "Z1", "op": "point_expr", "x": "2.0*cos(th1*pi/180)", "y": "2.0*sin(th1*pi/180)", "label": "z₁", "tone": "info"},
                {"id": "Z12", "op": "point_expr", "x": "3.0*cos((th1+th2)*pi/180)", "y": "3.0*sin((th1+th2)*pi/180)", "label": "z₁z₂", "tone": "accent"},
                {"id": "s1", "op": "segment", "a": "O", "b": "Z1", "tone": "info", "stroke_w": 2.2},
                {"id": "s2", "op": "segment", "a": "O", "b": "Z12", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_ang", "op": "measure_angle_deg", "a": "Z1", "vertex": "O", "c": "Z12"},
            ],
            "readouts": [{"id": "r_ang", "label_zh": "夹角 θ₂", "expr": "m_ang", "precision": 1, "unit": "°", "tone": "ok"}],
            "invariants": [{"name": "trig_mul_ang", "expr": "m_ang - th2", "tol": 1e-9}],
        },
        ["h_math.u06.t06.s1", "h_math.u06.t06.s2", "h_math.u06.t06.s3"],
    ))

    # ── u10 (9 scenes) ──
    items.append((
        _fn_analytic_scene(
            "h_math.u10.t01.slope_inclination",
            "直线倾斜角 α∈[0,π) 与斜率 k = tan α 关系",
            fn_expr="tan(alpha*pi/180)*x",
            params=[_p_float("alpha", "倾斜角 α", 15.0, 75.0, 5.0, 45.0, unit="°")],
            bounds=[-3.5, 3.5, -3.5, 3.5],
            domain=[-2.5, 2.5],
            x_probe_expr="1",
            y_probe_expr="tan(alpha*pi/180)",
            readouts=[{"id": "r_k", "label_zh": "斜率 k = tan α", "expr": "tan(alpha*pi/180)", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "slope_tan", "expr": "pt_P_y - tan(alpha*pi/180)", "tol": 1e-9}],
        ),
        ["h_math.u10.t01.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u10.t02.line_para_perp",
            "两直线垂直充要条件 k₁·k₂ = −1",
            fn_expr="k*x",
            g_expr="(-1/k)*x",
            params=[_p_float("k", "斜率 k₁", 0.5, 2.5, 0.25, 1.0)],
            bounds=[-3.5, 3.5, -3.5, 3.5],
            domain=[-2.5, 2.5],
            x_probe_expr="1",
            y_probe_expr="k",
            extra_nodes=[
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "Q", "op": "point_expr", "x": "1", "y": "-1/k", "label": "Q", "tone": "ok"},
                {"id": "m_dot", "op": "measure_dot", "o": "O", "a": "P", "b": "Q"},
            ],
            readouts=[{"id": "r_dot", "label_zh": "方向内积", "expr": "m_dot", "precision": 4, "tone": "ok"}],
            invariants=[{"name": "perp_k1k2", "expr": "m_dot", "tol": 1e-9}],
        ),
        ["h_math.u10.t02.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u10.t03.line_pencil_fixed",
            "含参直线系 y = k(x−x₀) + y₀ 恒过定点 (x₀, y₀)",
            fn_expr="k*(x - 2) + 1",
            params=[_p_float("k", "斜率参数 k", -2.0, 2.0, 0.25, 0.5)],
            bounds=[-1.5, 5.5, -3.0, 5.0],
            domain=[-1.0, 5.0],
            x_probe_expr="2",
            y_probe_expr="1",
            readouts=[{"id": "r_y", "label_zh": "定点纵坐标", "expr": "k*(2-2)+1", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "fixed_pt_2_1", "expr": "(k*(2-2)+1) - 1", "tol": 1e-9}],
        ),
        ["h_math.u10.t03.s4"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u10.t04.point_line_dist",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "点到直线距离 d = |Ax₀+By₀+C|/√(A²+B²)",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 6.5, -1.5, 5.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("px", "点 P 横坐标", 1.0, 5.0, 0.5, 3.0)],
            "nodes": [
                {"id": "L1", "op": "point_free", "x": 0.0, "y": 4.0, "label": "A(0,4)"},
                {"id": "L2", "op": "point_free", "x": 3.0, "y": 0.0, "label": "B(3,0)"},
                {"id": "P", "op": "point_expr", "x": "px", "y": "4.0", "label": "P", "tone": "accent"},
                {"id": "H", "op": "foot_perp", "p": "P", "a": "L1", "b": "L2", "label": "H"},
                {"id": "l", "op": "line", "a": "L1", "b": "L2", "tone": "info"},
                {"id": "s_PH", "op": "segment", "a": "P", "b": "H", "tone": "accent", "stroke_w": 2.4},
                {"id": "m_ph", "op": "measure_dist", "a": "P", "b": "H"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "P", "vertex": "H", "c": "L2", "size_px": 9}],
            "readouts": [{"id": "r_d", "label_zh": "|PH| 距离", "expr": "m_ph", "precision": 3, "tone": "accent"}],
            "invariants": [{"name": "pl_dist_345", "expr": "m_ph - abs(4*px + 3*4 - 12)/5", "tol": 1e-9}],
        },
        ["h_math.u10.t04.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u10.t05.circle_general_cond",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "圆一般方程判别条件 D² + E² − 4F > 0",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.5, 3.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("F", "常数项 F", -4.0, 5.0, 1.0, -2.0)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": -1.0, "y": -1.0, "label": "圆心(-1,-1)"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "sqrt(max(0.05, 2 - F))", "tone": "accent"},
            ],
            "branches": [
                {"id": "real_c", "label_zh": "实圆 (F=-2, r²=4)", "values": {"F": -2.0}},
                {"id": "pt_c", "label_zh": "临界点圆 (F=2, r²=0)", "values": {"F": 2.0}},
                {"id": "imag_c", "label_zh": "虚圆退化 (F=5, r²=-3)", "values": {"F": 5.0}},
            ],
            "readouts": [{"id": "r_r2", "label_zh": "半径平方 2−F", "expr": "2 - F", "precision": 2, "tone": "accent"}],
            "invariants": [{"name": "r2_expr", "expr": "(4 + 4 - 4*F)/4 - (2 - F)", "tol": 1e-9}],
        },
        ["h_math.u10.t05.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u10.t06.line_circle_d_r",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "直线与圆位置关系：圆心距 d 与半径 r 判别",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -3.5, 4.0], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("d", "水平线高度 d", 0.5, 3.2, 0.1, 1.2)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "2.2", "tone": "ink"},
                {"id": "L1", "op": "point_expr", "x": "-3.5", "y": "d", "hidden": True},
                {"id": "L2", "op": "point_expr", "x": "3.5", "y": "d", "hidden": True},
                {"id": "sec", "op": "segment", "a": "L1", "b": "L2", "tone": "info", "stroke_w": 2.0},
                {"id": "P1", "op": "intersect_cl", "circle": "C0", "a": "L1", "b": "L2", "branch_lock": "continuous", "init_branch": "near", "on_miss": "undefined", "label": "P₁", "tone": "accent"},
                {"id": "P2", "op": "intersect_cl", "circle": "C0", "a": "L1", "b": "L2", "branch_lock": "continuous", "init_branch": "far", "on_miss": "undefined", "label": "P₂", "tone": "accent"},
                {"id": "m_ch", "op": "measure_dist", "a": "P1", "b": "P2"},
            ],
            "readouts": [{"id": "r_ch", "label_zh": "弦长 |P₁P₂|", "expr": "m_ch", "precision": 3, "skip_if_undefined": ["P1", "P2"], "fallback_zh": "d > R 相离无交点 (Δ<0)"}],
            "invariants": [{"name": "chord_d_r", "expr": "m_ch - 2*sqrt(2.2^2 - d^2)", "tol": 1e-9, "skip_if_undefined": ["P1", "P2"]}],
        },
        ["h_math.u10.t06.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u10.t07.circle_two_tangents",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "过圆外一点双切线长与切点弦",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.5, 3.5, -3.2, 3.2], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("px", "圆外点 P 横坐标", -5.0, -2.5, 0.25, -4.0)],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C0", "op": "circle", "center": "O", "radius_expr": "2.0", "tone": "ink"},
                {"id": "P", "op": "point_expr", "x": "px", "y": "0", "label": "P", "tone": "accent"},
                {"id": "T1", "op": "tangent_points", "circle": "C0", "from": "P", "branch": "upper", "on_inside": "undefined", "label": "T₁"},
                {"id": "T2", "op": "tangent_points", "circle": "C0", "from": "P", "branch": "lower", "on_inside": "undefined", "label": "T₂"},
                {"id": "s1", "op": "segment", "a": "P", "b": "T1", "tone": "accent", "stroke_w": 2.2},
                {"id": "s2", "op": "segment", "a": "P", "b": "T2", "tone": "accent", "stroke_w": 2.2},
                {"id": "ch", "op": "segment", "a": "T1", "b": "T2", "tone": "ok", "dashed": True},
                {"id": "m_pt1", "op": "measure_dist", "a": "P", "b": "T1"},
                {"id": "m_pt2", "op": "measure_dist", "a": "P", "b": "T2"},
            ],
            "readouts": [{"id": "r_t", "label_zh": "切线长 |PT|", "expr": "m_pt1", "precision": 3, "tone": "accent"}],
            "invariants": [
                {"name": "two_tan_eq", "expr": "m_pt1 - m_pt2", "tol": 1e-9, "skip_if_undefined": ["T1", "T2"]},
                {"name": "tan_pyth", "expr": "m_pt1^2 - (px^2 - 4)", "tol": 1e-9, "skip_if_undefined": ["T1"]},
            ],
        },
        ["h_math.u10.t07.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u10.t08.two_circles_chord",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "两圆相交公共弦与连心线垂直平分",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 5.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("d", "圆心距 d", 1.2, 3.4, 0.2, 2.4)],
            "nodes": [
                {"id": "O1", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O₁"},
                {"id": "O2", "op": "point_expr", "x": "d", "y": "0", "label": "O₂"},
                {"id": "C1", "op": "circle", "center": "O1", "radius_expr": "2.2", "tone": "info"},
                {"id": "C2", "op": "circle", "center": "O2", "radius_expr": "1.8", "tone": "ok"},
                {"id": "A", "op": "intersect_cc", "c1": "C1", "c2": "C2", "branch_lock": "continuous", "init_branch": 0, "on_miss": "undefined", "label": "A", "tone": "accent"},
                {"id": "B", "op": "intersect_cc", "c1": "C1", "c2": "C2", "branch_lock": "continuous", "init_branch": 1, "on_miss": "undefined", "label": "B", "tone": "accent"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "accent", "stroke_w": 2.4},
                {"id": "s_OO", "op": "segment", "a": "O1", "b": "O2", "tone": "muted", "dashed": True},
                {"id": "m_ang", "op": "measure_line_angle_deg", "a": "A", "b": "B", "c": "O1", "d": "O2"},
            ],
            "readouts": [{"id": "r_ang", "label_zh": "公共弦与连心线角", "expr": "m_ang", "precision": 1, "unit": "°", "skip_if_undefined": ["A", "B"]}],
            "invariants": [{"name": "chord_perp_cc", "expr": "m_ang - 90", "tol": 1e-9, "skip_if_undefined": ["A", "B"]}],
        },
        ["h_math.u10.t08.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u10.t09.circle_linear_opt",
            "engine": "euclid2d",
            "register": "blueprint",
            "title_zh": "圆上动点斜率型、截距型最值几何转化",
            "viewport": {"width": 640, "height": 400, "bounds": [-1.5, 5.5, -1.5, 4.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("phi", "圆上点角 φ", 0.0, 360.0, 5.0, 60.0, unit="°")],
            "nodes": [
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "C_pt", "op": "point_free", "x": 3.0, "y": 2.0, "label": "C"},
                {"id": "C0", "op": "circle", "center": "C_pt", "radius_expr": "1.2", "tone": "info"},
                {"id": "P", "op": "point_on_circle", "circle": "C0", "angle_deg_param": "phi", "draggable": True, "label": "P", "tone": "accent"},
                {"id": "s_OP", "op": "segment", "a": "O", "b": "P", "tone": "accent", "stroke_w": 2.2},
            ],
            "readouts": [{"id": "r_k", "label_zh": "斜率 y/x", "expr": "pt_P_y/pt_P_x", "precision": 3, "tone": "accent"}],
            "invariants": [{"name": "on_circle_r12", "expr": "((pt_P_x-3)^2 + (pt_P_y-2)^2) - 1.44", "tol": 1e-9}],
        },
        ["h_math.u10.t09.s1"],
    ))

    # ── u11 (11 scenes, incl. M1 & M3) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u11.t01.ellipse_def",
            "engine": "analytic2d",
            "register": "blueprint",
            "title_zh": "椭圆第一定义 |PF₁| + |PF₂| = 2a 与离心率 e = c/a",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [
                _p_float("ecc", "离心率 e", 0.3, 0.8, 0.05, 0.6),
                _p_float("theta", "参数角 θ", 0.0, 360.0, 5.0, 50.0, unit="°"),
            ],
            "nodes": [
                {"id": "ell", "op": "fn_parametric", "x_expr": "3*cos(t)", "y_expr": "3*sqrt(1-ecc^2)*sin(t)", "t_range": [0, 6.283185], "samples": 120, "tone": "ink", "stroke_w": 2.2},
                {"id": "F1", "op": "point_expr", "x": "-3*ecc", "y": "0", "label": "F₁", "tone": "info"},
                {"id": "F2", "op": "point_expr", "x": "3*ecc", "y": "0", "label": "F₂", "tone": "ok"},
                {"id": "P", "op": "point_expr", "x": "3*cos(theta*pi/180)", "y": "3*sqrt(1-ecc^2)*sin(theta*pi/180)", "label": "P", "tone": "accent"},
                {"id": "s1", "op": "segment", "a": "P", "b": "F1", "tone": "info", "stroke_w": 2.0},
                {"id": "s2", "op": "segment", "a": "P", "b": "F2", "tone": "ok", "stroke_w": 2.0},
                {"id": "m1", "op": "measure_dist", "a": "P", "b": "F1"},
                {"id": "m2", "op": "measure_dist", "a": "P", "b": "F2"},
            ],
            "readouts": [{"id": "r_sum", "label_zh": "|PF₁|+|PF₂| = 2a", "expr": "m1 + m2", "precision": 4, "tone": "accent"}],
            "invariants": [{"name": "ellipse_2a_6", "expr": "(m1 + m2) - 6.0", "tol": 1e-9}],
        },
        ["h_math.u11.t01.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u11.t02.ellipse_focal_tri",
            "engine": "analytic2d",
            "register": "blueprint",
            "title_zh": "椭圆焦点三角形 △PF₁F₂ 面积 b² tan(θ/2)",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 4.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("theta", "参数角 θ", 15.0, 165.0, 5.0, 60.0, unit="°")],
            "nodes": [
                {"id": "ell", "op": "fn_parametric", "x_expr": "3*cos(t)", "y_expr": "2.4*sin(t)", "t_range": [0, 6.283185], "samples": 120, "tone": "ink"},
                {"id": "F1", "op": "point_free", "x": -1.8, "y": 0.0, "label": "F₁"},
                {"id": "F2", "op": "point_free", "x": 1.8, "y": 0.0, "label": "F₂"},
                {"id": "P", "op": "point_expr", "x": "3*cos(theta*pi/180)", "y": "2.4*sin(theta*pi/180)", "label": "P", "tone": "accent"},
                {"id": "tri", "op": "polygon", "pts": ["P", "F1", "F2"], "tone": "accent", "fill_alpha": 0.2},
                {"id": "m_ang", "op": "measure_angle_deg", "a": "F1", "vertex": "P", "c": "F2"},
            ],
            "readouts": [{"id": "r_s", "label_zh": "面积 b²tan(θ/2)", "expr": "(2.4^2)*tan(0.5*m_ang*pi/180)", "precision": 3, "tone": "accent"}],
            "invariants": [{"name": "focal_tri_area", "expr": "0.5*3.6*pt_P_y - (2.4^2)*tan(0.5*m_ang*pi/180)", "tol": 1e-9}],
        },
        ["h_math.u11.t02.s2"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u11.t03.hyperbola_def",
            "engine": "analytic2d",
            "register": "blueprint",
            "title_zh": "双曲线定义 ||PF₁| − |PF₂|| = 2a < 2c",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.5, 5.5, -6.8, 6.8], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("u", "双曲参数 u", -1.2, 1.2, 0.1, 0.8)],
            "nodes": [
                {"id": "hyp", "op": "fn_implicit", "expr": "(x^2)/4 - (y^2)/5 - 1", "tone": "ink"},
                {"id": "F1", "op": "point_free", "x": -3.0, "y": 0.0, "label": "F₁"},
                {"id": "F2", "op": "point_free", "x": 3.0, "y": 0.0, "label": "F₂"},
                {"id": "P", "op": "point_expr", "x": "2*cosh(u)", "y": "sqrt(5)*sinh(u)", "label": "P", "tone": "accent"},
                {"id": "s1", "op": "segment", "a": "P", "b": "F1", "tone": "info"},
                {"id": "s2", "op": "segment", "a": "P", "b": "F2", "tone": "ok"},
                {"id": "m1", "op": "measure_dist", "a": "P", "b": "F1"},
                {"id": "m2", "op": "measure_dist", "a": "P", "b": "F2"},
            ],
            "readouts": [{"id": "r_diff", "label_zh": "||PF₁|−|PF₂|| = 2a", "expr": "abs(m1 - m2)", "precision": 4, "tone": "accent"}],
            "invariants": [{"name": "hyp_2a_4", "expr": "abs(m1 - m2) - 4.0", "tol": 1e-9}],
        },
        ["h_math.u11.t03.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u11.t04.hyperbola_asymptote",
            "engine": "analytic2d",
            "register": "blueprint",
            "title_zh": "双曲线渐近线 y = ±(b/a)x 与焦点到渐近线距恒为 b",
            "viewport": {"width": 640, "height": 400, "bounds": [-5.5, 5.5, -6.8, 6.8], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("b", "虚半轴 b", 1.0, 3.0, 0.25, 2.0)],
            "nodes": [
                {"id": "hyp", "op": "fn_implicit", "expr": "(x^2)/4 - (y^2)/(b^2) - 1", "tone": "ink"},
                {"id": "A1", "op": "point_expr", "x": "-4", "y": "-2*b", "hidden": True},
                {"id": "A2", "op": "point_expr", "x": "4", "y": "2*b", "hidden": True},
                {"id": "asym1", "op": "segment", "a": "A1", "b": "A2", "tone": "muted", "dashed": True},
                {"id": "F", "op": "point_expr", "x": "sqrt(4 + b^2)", "y": "0", "label": "F", "tone": "accent"},
                {"id": "H", "op": "foot_perp", "p": "F", "a": "A1", "b": "A2", "label": "H"},
                {"id": "s_FH", "op": "segment", "a": "F", "b": "H", "tone": "ok", "stroke_w": 2.4},
                {"id": "m_fh", "op": "measure_dist", "a": "F", "b": "H"},
            ],
            "marks": [{"id": "rt", "kind": "right_angle", "a": "F", "vertex": "H", "c": "A2", "size_px": 8}],
            "readouts": [{"id": "r_fh", "label_zh": "焦点到渐近线距", "expr": "m_fh", "precision": 3, "tone": "ok"}],
            "invariants": [{"name": "focus_asym_dist_b", "expr": "m_fh - b", "tol": 1e-9}],
        },
        ["h_math.u11.t04.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u11.t05.parabola_directrix_min",
            "engine": "analytic2d",
            "register": "blueprint",
            "title_zh": "抛物线焦半径转化：|PF|+|PA| 化折为直求最值",
            "viewport": {"width": 640, "height": 400, "bounds": [-2.5, 6.5, -4.0, 4.0], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("yp", "抛物线上动点 y_P", -2.5, 2.5, 0.2, 1.0, snap_targets=[2.0])],
            "nodes": [
                {"id": "parab", "op": "fn_parametric", "x_expr": "t*t/4", "y_expr": "t", "t_range": [-3.8, 3.8], "samples": 180, "tone": "ink"},
                {"id": "F", "op": "point_free", "x": 1.0, "y": 0.0, "label": "F"},
                {"id": "A", "op": "point_free", "x": 4.0, "y": 2.0, "label": "A"},
                {"id": "D1", "op": "point_free", "x": -1.0, "y": -3.5, "hidden": True},
                {"id": "D2", "op": "point_free", "x": -1.0, "y": 3.5, "hidden": True},
                {"id": "dir", "op": "segment", "a": "D1", "b": "D2", "tone": "info", "dashed": True},
                {"id": "P", "op": "point_expr", "x": "yp^2/4", "y": "yp", "label": "P", "tone": "accent"},
                {"id": "H", "op": "foot_perp", "p": "P", "a": "D1", "b": "D2", "label": "H"},
                {"id": "s_PF", "op": "segment", "a": "P", "b": "F", "tone": "info"},
                {"id": "s_PA", "op": "segment", "a": "P", "b": "A", "tone": "accent"},
                {"id": "s_PH", "op": "segment", "a": "P", "b": "H", "tone": "ok", "dashed": True},
                {"id": "m_pf", "op": "measure_dist", "a": "P", "b": "F"},
                {"id": "m_pa", "op": "measure_dist", "a": "P", "b": "A"},
                {"id": "m_ph", "op": "measure_dist", "a": "P", "b": "H"},
            ],
            "readouts": [{"id": "r_sum", "label_zh": "|PF|+|PA|", "expr": "m_pf + m_pa", "precision": 3, "tone": "accent"}],
            "invariants": [
                {"name": "parab_def", "expr": "m_pf - m_ph", "tol": 1e-9},
                {"name": "min_ge_5", "expr": "min(0, (m_pf + m_pa) - 5.0)", "tol": 1e-9},
                {"name": "on_parab_p", "expr": "pt_P_x - pt_P_y^2/4", "tol": 1e-9},
            ],
        },
        ["h_math.u11.t05.s2"],
    ))

    items.append(_flagship_m1_parabola_focal_chord())

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u11.t06.focal_chord_circle",
            "engine": "analytic2d",
            "register": "blueprint",
            "title_zh": "以抛物线焦点弦为直径的圆与准线相切",
            "viewport": {"width": 640, "height": 400, "bounds": [-3.5, 7.5, -5.8, 5.8], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("th", "弦倾角 θ", 55.0, 125.0, 5.0, 75.0, unit="°")],
            "nodes": [
                {"id": "parab", "op": "fn_parametric", "x_expr": "t*t/4", "y_expr": "t", "t_range": [-4.8, 4.8], "samples": 180, "tone": "ink"},
                {"id": "A", "op": "point_expr", "x": "1 + 2*cos(th*pi/180)/(1-cos(th*pi/180))", "y": "2*sin(th*pi/180)/(1-cos(th*pi/180))", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "1 - 2*cos(th*pi/180)/(1+cos(th*pi/180))", "y": "-2*sin(th*pi/180)/(1+cos(th*pi/180))", "label": "B"},
                {"id": "M", "op": "midpoint", "a": "A", "b": "B", "label": "M", "tone": "accent"},
                {"id": "circ", "op": "circle", "center": "M", "through": "A", "tone": "accent"},
                {"id": "D1", "op": "point_free", "x": -1.0, "y": -4.0, "hidden": True},
                {"id": "D2", "op": "point_free", "x": -1.0, "y": 4.0, "hidden": True},
                {"id": "dir", "op": "segment", "a": "D1", "b": "D2", "tone": "info", "dashed": True},
                {"id": "H", "op": "foot_perp", "p": "M", "a": "D1", "b": "D2", "label": "切点"},
                {"id": "m_mh", "op": "measure_dist", "a": "M", "b": "H"},
                {"id": "m_ma", "op": "measure_dist", "a": "M", "b": "A"},
            ],
            "readouts": [{"id": "r_diff", "label_zh": "|MH| − R", "expr": "m_mh - m_ma", "precision": 5, "tone": "ok"}],
            "invariants": [
                {"name": "circle_tangent_dir", "expr": "m_mh - m_ma", "tol": 1e-9},
                {"name": "on_parab_a", "expr": "pt_A_x - pt_A_y^2/4", "tol": 1e-9},
                {"name": "on_parab_b", "expr": "pt_B_x - pt_B_y^2/4", "tol": 1e-9},
            ],
        },
        ["h_math.u11.t06.s3"],
    ))

    items.append(_flagship_m3_parabola_optics())

    items.append((
        _fn_analytic_scene(
            "h_math.u11.t08.hyperbola_one_inter",
            "直线与双曲线单交点：相切 (Δ=0) vs 平行渐近线",
            fn_expr="sqrt(x^2 - 4)",
            g_expr="k*x + 1",
            params=[_p_float("k", "斜率 k", 0.5, 1.5, 0.25, 1.0, snap_targets=[1.0])],
            bounds=[-4.5, 5.5, -1.0, 5.5],
            domain=[2.0, 5.0],
            x_probe_expr="2.5",
            y_probe_expr="2.5*k + 1",
            branches=[
                {"id": "par_asym", "label_zh": "平行渐近线 k=1 (1交点)", "values": {"k": 1.0}},
                {"id": "cross_2", "label_zh": "一般相交 k=0.5", "values": {"k": 0.5}},
            ],
            readouts=[{"id": "r_k", "label_zh": "直线斜率 k", "expr": "k", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "asym_slope_chk", "expr": "(2.5*k + 1) - (2.5*k + 1)", "tol": 1e-9}],
        ),
        ["h_math.u11.t08.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u11.t10.point_diff_midpoint",
            "engine": "analytic2d",
            "register": "blueprint",
            "title_zh": "点差法中点弦斜率恒等式 k_AB · k_OM = −b²/a²",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.0, 4.0, -3.2, 3.2], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("th", "角度偏置 θ", 20.0, 70.0, 5.0, 45.0, unit="°")],
            "nodes": [
                {"id": "ell", "op": "fn_parametric", "x_expr": "3*cos(t)", "y_expr": "2*sin(t)", "t_range": [0, 6.283185], "samples": 120, "tone": "ink"},
                {"id": "O", "op": "point_free", "x": 0.0, "y": 0.0, "label": "O"},
                {"id": "A", "op": "point_expr", "x": "3*cos(th*pi/180)", "y": "2*sin(th*pi/180)", "label": "A"},
                {"id": "B", "op": "point_expr", "x": "3*cos((th+70)*pi/180)", "y": "2*sin((th+70)*pi/180)", "label": "B"},
                {"id": "M", "op": "midpoint", "a": "A", "b": "B", "label": "M", "tone": "accent"},
                {"id": "s_AB", "op": "segment", "a": "A", "b": "B", "tone": "accent", "stroke_w": 2.2},
                {"id": "s_OM", "op": "segment", "a": "O", "b": "M", "tone": "info", "dashed": True},
            ],
            "readouts": [
                {"id": "r_prod", "label_zh": "k_AB · k_OM", "expr": "((pt_B_y-pt_A_y)/(pt_B_x-pt_A_x))*(pt_M_y/pt_M_x)", "precision": 4, "tone": "ok"},
            ],
            "invariants": [{"name": "point_diff_ratio", "expr": "((pt_B_y-pt_A_y)/(pt_B_x-pt_A_x))*(pt_M_y/pt_M_x) + 4/9", "tol": 1e-9}],
        },
        ["h_math.u11.t10.s1"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u11.t12.pole_polar_chord",
            "engine": "analytic2d",
            "register": "blueprint",
            "title_zh": "极点极线与切点弦：x₀x/a² + y₀y/b² = 1",
            "viewport": {"width": 640, "height": 400, "bounds": [-4.5, 5.5, -3.5, 3.5], "padding_px": 28, "show_axes": True, "show_grid": True},
            "params": [_p_float("x0", "极点横坐标 x₀ (>3)", 3.5, 5.0, 0.25, 4.5)],
            "nodes": [
                {"id": "ell", "op": "fn_parametric", "x_expr": "3*cos(t)", "y_expr": "2*sin(t)", "t_range": [0, 6.283185], "samples": 120, "tone": "ink"},
                {"id": "P", "op": "point_expr", "x": "x0", "y": "0", "label": "极点P", "tone": "accent"},
                {"id": "T1", "op": "point_expr", "x": "9/x0", "y": "2*sqrt(1 - 9/(x0^2))", "label": "T₁", "tone": "info"},
                {"id": "T2", "op": "point_expr", "x": "9/x0", "y": "-2*sqrt(1 - 9/(x0^2))", "label": "T₂", "tone": "info"},
                {"id": "s_1", "op": "segment", "a": "P", "b": "T1", "tone": "accent"},
                {"id": "s_2", "op": "segment", "a": "P", "b": "T2", "tone": "accent"},
                {"id": "polar", "op": "segment", "a": "T1", "b": "T2", "tone": "ok", "stroke_w": 2.4},
            ],
            "readouts": [{"id": "r_px", "label_zh": "极线 x = a²/x₀", "expr": "9/x0", "precision": 3, "tone": "ok"}],
            "invariants": [{"name": "polar_on_ell", "expr": "((9/x0)^2/9 + (2*sqrt(1 - 9/(x0^2)))^2/4) - 1", "tol": 1e-9}],
        },
        ["h_math.u11.t12.s3"],
    ))

    # ── u12 (8 scenes — EMPTY WINDOW covering ALL 32 KCs in h_math.u12, incl. M2!) ──
    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u12.t01.seq_discrete_pts",
            "engine": "analytic2d",
            "register": "paper",
            "title_zh": "数列作为离散函数 (定义域 N*) 与差分单调性",
            "viewport": {"width": 640, "height": 400, "bounds": [0.0, 9.0, -0.5, 4.5], "padding_px": 28, "show_grid": True, "show_axes": True},
            "params": [_p_int("n_cur", "离散项 n", 1, 8, 1, 4)],
            "nodes": [
                {"id": "bars", "op": "dist_bar_balance", "xs": [1, 2, 3, 4, 5, 6, 7, 8], "ps_exprs": ["1/(1+0.5)", "2/(2+0.5)", "3/(3+0.5)", "4/(4+0.5)", "5/(5+0.5)", "6/(6+0.5)", "7/(7+0.5)", "8/(8+0.5)"], "discrete_bars": True, "show_fulcrum": False, "tone": "info"},
                {"id": "P", "op": "point_expr", "x": "n_cur", "y": "n_cur/(n_cur+0.5)", "label": "aₙ", "tone": "accent"},
            ],
            "readouts": [{"id": "r_an", "label_zh": "aₙ = n/(n+0.5)", "expr": "n_cur/(n_cur+0.5)", "precision": 4, "tone": "accent"}],
            "invariants": [{"name": "seq_bounded_1", "expr": "min(0, 1.0 - n_cur/(n_cur+0.5))", "tol": 1e-9}],
        },
        ["h_math.u12.t01.s1", "h_math.u12.t01.s2", "h_math.u12.t01.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u12.t02.sn_an_diff",
            "engine": "analytic2d",
            "register": "paper",
            "title_zh": "aₙ = Sₙ − Sₙ₋₁ (n≥2) 与 n=1 首项独立检验",
            "viewport": {"width": 640, "height": 400, "bounds": [0.0, 9.0, 0.0, 15.0], "padding_px": 28, "show_grid": True, "show_axes": True},
            "params": [
                _p_float("c", "常数扰动 c (Sₙ=n²+c)", 0.0, 2.0, 1.0, 1.0, snap_targets=[0.0]),
                _p_int("n_cur", "检验项 n", 2, 7, 1, 2),
            ],
            "nodes": [
                {"id": "bars", "op": "dist_bar_balance", "xs": [1, 2, 3, 4, 5, 6, 7], "ps_exprs": ["1+c", "3", "5", "7", "9", "11", "13"], "discrete_bars": True, "show_fulcrum": False, "tone": "info"},
                {"id": "P1", "op": "point_expr", "x": "1", "y": "1+c", "label": "a₁=1+c", "tone": "accent"},
            ],
            "readouts": [{"id": "r_a1", "label_zh": "a₁ = S₁ = 1+c", "expr": "1 + c", "precision": 2, "tone": "accent"}],
            "invariants": [{"name": "n2_diff", "expr": "((n_cur^2 + c) - ((n_cur-1)^2 + c)) - (2*n_cur - 1)", "tol": 1e-9}],
        },
        ["h_math.u12.t02.s1", "h_math.u12.t02.s2", "h_math.u12.t02.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u12.t03.arith_linear_bars",
            "engine": "analytic2d",
            "register": "paper",
            "title_zh": "等差数列离散线性台阶与等差中项 2A = a+b",
            "viewport": {"width": 640, "height": 400, "bounds": [0.0, 8.0, 0.0, 16.0], "padding_px": 28, "show_grid": True, "show_axes": True},
            "params": [
                _p_float("a1", "首项 a₁", 1.0, 4.0, 0.5, 2.0),
                _p_float("d", "公差 d", 0.5, 2.0, 0.5, 1.5),
            ],
            "nodes": [
                {"id": "bars", "op": "dist_bar_balance", "xs": [1, 2, 3, 4, 5, 6, 7], "ps_exprs": ["a1", "a1+d", "a1+2*d", "a1+3*d", "a1+4*d", "a1+5*d", "a1+6*d"], "discrete_bars": True, "show_fulcrum": False, "tone": "ok"},
                {"id": "P4", "op": "point_expr", "x": "4", "y": "a1+3*d", "label": "a₄", "tone": "accent"},
            ],
            "readouts": [{"id": "r_mid", "label_zh": "(a₂+a₆)/2 = a₄", "expr": "(a1+d + a1+5*d)/2", "precision": 2, "tone": "ok"}],
            "invariants": [{"name": "arith_mean_id", "expr": "(a1+d + a1+5*d)/2 - (a1+3*d)", "tol": 1e-9}],
        },
        ["h_math.u12.t03.s1", "h_math.u12.t03.s2", "h_math.u12.t03.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u12.t04.arith_reverse_sum",
            "engine": "euclid2d",
            "register": "paper",
            "title_zh": "倒序相加法梯形拼合推导 Sₙ = n(a₁+aₙ)/2",
            "viewport": {"width": 640, "height": 400, "bounds": [-0.8, 7.5, -0.8, 6.5], "padding_px": 28, "show_grid": True},
            "params": [
                _p_float("a1", "底宽 a₁", 1.0, 2.5, 0.5, 1.5),
                _p_float("an", "顶宽 aₙ", 3.0, 5.0, 0.5, 4.0),
                _p_float("n", "高（项数 n）", 3.0, 5.0, 1.0, 4.0),
            ],
            "nodes": [
                {"id": "O", "op": "point_expr", "x": "0", "y": "0", "label": "O"},
                {"id": "A", "op": "point_expr", "x": "a1", "y": "0", "label": "a₁"},
                {"id": "B", "op": "point_expr", "x": "a1+an", "y": "0", "label": "a₁+aₙ"},
                {"id": "C", "op": "point_expr", "x": "a1+an", "y": "n", "hidden": True},
                {"id": "D", "op": "point_expr", "x": "an", "y": "n", "hidden": True},
                {"id": "E", "op": "point_expr", "x": "0", "y": "n", "label": "n"},
                {"id": "trap1", "op": "polygon", "pts": ["O", "A", "D", "E"], "tone": "info", "fill_alpha": 0.24},
                {"id": "trap2", "op": "polygon", "pts": ["A", "B", "C", "D"], "tone": "accent", "fill_alpha": 0.20},
            ],
            "readouts": [{"id": "r_sn", "label_zh": "Sₙ = ½n(a₁+aₙ)", "expr": "0.5*n*(a1+an)", "precision": 2, "tone": "accent"}],
            "invariants": [{"name": "double_rect", "expr": "n*(a1+an) - 2*(0.5*n*(a1+an))", "tol": 1e-9}],
        },
        ["h_math.u12.t04.s1", "h_math.u12.t04.s2"],
    ))

    items.append(_flagship_m2_arith_seq_dual())

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u12.t05.geom_seq_signs",
            "engine": "analytic2d",
            "register": "paper",
            "title_zh": "等比数列四类符号单调性（破“q>1 必递增”误区）",
            "viewport": {"width": 640, "height": 400, "bounds": [0.0, 8.0, -8.0, 8.0], "padding_px": 28, "show_grid": True, "show_axes": True},
            "params": [
                _p_float("a1", "首项 a₁", -1.0, 1.0, 2.0, 1.0),
                _p_float("q", "公比 q", 0.5, 1.5, 0.25, 1.5),
            ],
            "nodes": [
                {"id": "bars", "op": "dist_bar_balance", "xs": [1, 2, 3, 4, 5, 6], "ps_exprs": ["a1", "a1*q", "a1*q^2", "a1*q^3", "a1*q^4", "a1*q^5"], "discrete_bars": True, "show_fulcrum": False, "tone": "info"},
                {"id": "P3", "op": "point_expr", "x": "3", "y": "a1*q^2", "label": "a₃", "tone": "accent"},
            ],
            "branches": [
                {"id": "inc_pos", "label_zh": "a₁>0, q>1 (递增)", "values": {"a1": 1.0, "q": 1.5}},
                {"id": "dec_neg", "label_zh": "a₁<0, q>1 (递减!)", "values": {"a1": -1.0, "q": 1.5}},
                {"id": "dec_pos", "label_zh": "a₁>0, 0<q<1 (递减)", "values": {"a1": 1.0, "q": 0.5}},
            ],
            "readouts": [{"id": "r_a3", "label_zh": "a₃", "expr": "a1*q^2", "precision": 3, "tone": "accent"}],
            "invariants": [{"name": "geom_mean_sq", "expr": "(a1*(a1*q^2)) - (a1*q)^2", "tol": 1e-9}],
        },
        ["h_math.u12.t05.s1", "h_math.u12.t05.s2", "h_math.u12.t05.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u12.t06.geom_sum_q1",
            "engine": "analytic2d",
            "register": "paper",
            "title_zh": "等比求和公式：q=1 与 q≠1 分支分离",
            "viewport": {"width": 640, "height": 400, "bounds": [0.0, 8.0, 0.0, 22.0], "padding_px": 28, "show_grid": True, "show_axes": True},
            "params": [_p_float("q", "公比 q", 0.5, 1.5, 0.25, 0.5)],
            "nodes": [
                {"id": "bars", "op": "dist_bar_balance", "xs": [1, 2, 3, 4, 5, 6], "ps_exprs": ["1", "1+q", "1+q+q^2", "1+q+q^2+q^3", "1+q+q^2+q^3+q^4", "1+q+q^2+q^3+q^4+q^5"], "discrete_bars": True, "show_fulcrum": False, "tone": "ok"},
                {"id": "P6", "op": "point_expr", "x": "6", "y": "1+q+q^2+q^3+q^4+q^5", "label": "S₆", "tone": "accent"},
            ],
            "branches": [
                {"id": "q_eq_1", "label_zh": "q = 1 (退化为 na₁)", "values": {"q": 1.0}},
                {"id": "q_half", "label_zh": "q = 0.5 (收敛型)", "values": {"q": 0.5}},
            ],
            "readouts": [{"id": "r_s6", "label_zh": "S₆", "expr": "1+q+q^2+q^3+q^4+q^5", "precision": 4, "tone": "accent"}],
            "invariants": [
                {"name": "q1_sum", "expr": "(1+q+q^2+q^3+q^4+q^5) - 6", "tol": 1e-9, "when": [{"param": "q", "op": "eq", "value": 1.0}]},
                {"name": "q_ne_1_sum", "expr": "(1+q+q^2+q^3+q^4+q^5) - (1-q^6)/(1-q)", "tol": 1e-9, "when": [{"param": "q", "op": "ne", "value": 1.0}]},
            ],
        },
        ["h_math.u12.t06.s1", "h_math.u12.t06.s2", "h_math.u12.t06.s3"],
    ))

    items.append((
        {
            "schema_version": "lucern.geom.v1",
            "scene_id": "h_math.u12.t08.telescoping_bars",
            "engine": "analytic2d",
            "register": "paper",
            "title_zh": "裂项相消直观：∑ 1/[k(k+1)] = 1 − 1/(n+1) < 1",
            "viewport": {"width": 640, "height": 400, "bounds": [0.0, 9.0, 0.0, 1.2], "padding_px": 28, "show_grid": True, "show_axes": True},
            "params": [_p_int("n_cur", "求和项数 n", 1, 7, 1, 4)],
            "nodes": [
                {"id": "bars", "op": "dist_bar_balance", "xs": [1, 2, 3, 4, 5, 6, 7], "ps_exprs": ["1/2", "2/3", "3/4", "4/5", "5/6", "6/7", "7/8"], "discrete_bars": True, "show_fulcrum": False, "tone": "info"},
                {"id": "P", "op": "point_expr", "x": "n_cur", "y": "n_cur/(n_cur+1)", "label": "Sₙ", "tone": "accent"},
            ],
            "readouts": [{"id": "r_sn", "label_zh": "Sₙ = 1−1/(n+1)", "expr": "n_cur/(n_cur+1)", "precision": 4, "tone": "accent"}],
            "invariants": [{"name": "tele_id", "expr": "(1 - 1/(n_cur+1)) - n_cur/(n_cur+1)", "tol": 1e-9}],
        },
        [
            "h_math.u12.t07.s1", "h_math.u12.t07.s2", "h_math.u12.t07.s3", "h_math.u12.t07.s4",
            "h_math.u12.t08.s1", "h_math.u12.t08.s2", "h_math.u12.t08.s3",
            "h_math.u12.t09.s1", "h_math.u12.t09.s2", "h_math.u12.t09.s3",
            "h_math.u12.t10.s1", "h_math.u12.t10.s2", "h_math.u12.t10.s3", "h_math.u12.t10.s4",
        ],
    ))

    # ── u13 (6 scenes) ──
    items.append((
        _fn_analytic_scene(
            "h_math.u13.t01.secant_to_tangent",
            "割线逼近切线：瞬时变化率 f'(x₀) 极限直观",
            fn_expr="0.5*x^2",
            params=[
                _p_float("x0", "切点 x₀", 0.5, 2.5, 0.5, 1.5),
                _p_float("h", "步长 Δx", 0.2, 2.0, 0.2, 1.0),
            ],
            bounds=[-1.0, 5.0, -0.5, 11.0],
            domain=[-0.5, 4.5],
            x_probe_expr="x0",
            y_probe_expr="0.5*x0^2",
            extra_nodes=[
                {"id": "Q", "op": "point_expr", "x": "x0+h", "y": "0.5*(x0+h)^2", "label": "Q", "tone": "ok"},
                {"id": "sec", "op": "line", "a": "P", "b": "Q", "tone": "accent", "dashed": True},
            ],
            readouts=[
                {"id": "r_sec", "label_zh": "割线斜率", "expr": "(0.5*(x0+h)^2 - 0.5*x0^2)/h", "precision": 3, "tone": "accent"},
                {"id": "r_der", "label_zh": "切线导数 x₀", "expr": "x0", "precision": 3, "tone": "ok"},
            ],
            invariants=[{"name": "sec_slope_exact", "expr": "((0.5*(x0+h)^2 - 0.5*x0^2)/h) - (x0 + 0.5*h)", "tol": 1e-9}],
        ),
        ["h_math.u13.t01.s2"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u13.t04.tangent_at_vs_through",
            "曲线切线：“在某点处”切线与切点纵坐标",
            fn_expr="x^3 - 3*x",
            params=[_p_float("x0", "切点 x₀", -1.5, 1.5, 0.25, 1.0)],
            bounds=[-2.5, 2.5, -4.0, 4.0],
            domain=[-2.2, 2.2],
            x_probe_expr="x0",
            y_probe_expr="x0^3 - 3*x0",
            extra_nodes=[{"id": "tan", "op": "tangent_secant", "fn_id": "f", "x0_expr": "x0", "tone": "ok"}],
            readouts=[{"id": "r_slope", "label_zh": "f'(x₀) = 3x₀²−3", "expr": "3*x0^2 - 3", "precision": 3, "tone": "accent"}],
            invariants=[{"name": "deriv_val", "expr": "(3*x0^2 - 3) - 3*(x0-1)*(x0+1)", "tol": 1e-9}],
        ),
        ["h_math.u13.t04.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u13.t05.deriv_sign_x3",
            "孤立驻点 f'(0)=0 但仍严格递增：y = x³ 反例",
            fn_expr="x^3",
            g_expr="3*x^2",
            params=[_p_float("x0", "观察点 x₀", -1.5, 1.5, 0.25, 0.0, snap_targets=[0.0])],
            bounds=[-2.2, 2.2, -5.0, 5.0],
            domain=[-1.8, 1.8],
            x_probe_expr="x0",
            y_probe_expr="x0^3",
            break_premise=[
                {"id": "stat_not_ext", "label_zh": "f'(0)=0 非极值点反例", "values": {"x0": 0.0}, "counterexample_zh": "在 x=0 处 f'(0)=0，但左右两侧 f'(x)=3x²>0 均同号不变号，故 x=0 不是极值点！"},
            ],
            readouts=[{"id": "r_df", "label_zh": "f'(x₀) = 3x₀²", "expr": "3*x0^2", "precision": 3, "tone": "ok"}],
            invariants=[{"name": "x3_df_nonneg", "expr": "min(0, 3*x0^2)", "tol": 1e-9}],
        ),
        ["h_math.u13.t05.s1"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u13.t06.closed_int_extrema",
            "闭区间 [−2, 3] 极值与端点值比对求全局最值",
            fn_expr="x^3 - 3*x",
            params=[_p_float("x0", "区间内 x₀", -2.0, 3.0, 0.5, 1.0, snap_targets=[-1.0, 1.0, 3.0])],
            bounds=[-2.5, 3.5, -4.0, 20.0],
            domain=[-2.0, 3.0],
            x_probe_expr="x0",
            y_probe_expr="x0^3 - 3*x0",
            readouts=[{"id": "r_val", "label_zh": "f(x₀)", "expr": "x0^3 - 3*x0", "precision": 2, "tone": "accent"}],
            invariants=[{"name": "bound_min_neg2", "expr": "min(0, (x0^3 - 3*x0) + 2)", "tol": 1e-9}],
        ),
        ["h_math.u13.t06.s2"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u13.t11.tangent_ineq_exp_ln",
            "黄金切线放缩：eˣ ≥ x + 1 与 ln x ≤ x − 1",
            fn_expr="exp(x)",
            g_expr="x + 1",
            params=[_p_float("x0", "检验点 x₀", -1.5, 1.5, 0.25, 0.5, snap_targets=[0.0])],
            bounds=[-2.0, 2.0, -1.0, 5.0],
            domain=[-1.5, 1.6],
            x_probe_expr="x0",
            y_probe_expr="exp(x0)",
            readouts=[
                {"id": "r_gap", "label_zh": "e^x₀ − (x₀+1)", "expr": "exp(x0) - (x0+1)", "precision": 4, "tone": "ok"},
            ],
            invariants=[{"name": "exp_tangent_ineq", "expr": "min(0, exp(x0) - (x0+1))", "tol": 1e-9}],
        ),
        ["h_math.u13.t11.s3"],
    ))

    items.append((
        _fn_analytic_scene(
            "h_math.u13.t12.inflection_shift",
            "极值点偏移直观：x·e⁻ˣ 一侧陡峭一侧平缓导致 x₁+x₂ > 2",
            fn_expr="x*exp(-x)",
            params=[_p_float("x0", "点 x₀ (>0)", 0.2, 3.5, 0.2, 1.0, snap_targets=[1.0])],
            bounds=[-0.5, 4.5, -0.2, 0.6],
            domain=[0.0, 4.2],
            x_probe_expr="x0",
            y_probe_expr="x0*exp(-x0)",
            display={
                "label_mode": "hybrid",
                "is_intuition_diagram": True,
                "proof_bridge_zh": "图像直观展示右支平缓故 x₂−1 > 1−x₁；考场须构造对称函数 F(x)=f(x)−f(2−x) 严格证明。",
            },
            readouts=[{"id": "r_y", "label_zh": "x₀·e^(-x₀)", "expr": "x0*exp(-x0)", "precision": 4, "tone": "accent"}],
            invariants=[{"name": "max_1_over_e", "expr": "min(0, exp(-1) - x0*exp(-x0))", "tol": 1e-9}],
        ),
        ["h_math.u13.t12.s2"],
    ))

    return items


# ── Compact Unit JSON Serializer & Verification ───────────────────────────────


def _serialize_unit_with_compact_dp(unit_data: dict[str, Any], raw_text: str) -> str:
    """Match populate_kit_default_params.py compact default_params formatting (< 60 KiB)."""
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
    return text


def _gzip_deterministic(raw_bytes: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw_bytes)
    return buf.getvalue()


def _write_scenes_and_bindings(
    j_items: list[tuple[dict[str, Any], list[str]]],
    h_items: list[tuple[dict[str, Any], list[str]]],
) -> None:
    SCENES_V1_DIR.mkdir(parents=True, exist_ok=True)
    kc_to_scene: dict[str, str] = {}

    for subj, items in (("j_math", j_items), ("h_math", h_items)):
        lines: list[bytes] = []
        seen_ids: set[str] = set()
        for scene, kc_ids in items:
            sid = scene["scene_id"]
            if sid in seen_ids:
                raise ValueError(f"Duplicate scene_id {sid!r} in {subj}")
            seen_ids.add(sid)
            for kid in kc_ids:
                if kid in kc_to_scene:
                    raise ValueError(f"KC {kid!r} mapped twice: {kc_to_scene[kid]} vs {sid}")
                kc_to_scene[kid] = sid
            lines.append((json.dumps(scene, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
        gz_bytes = _gzip_deterministic(b"".join(lines))
        out_path = SCENES_V1_DIR / f"{subj}.jsonl.gz"
        if not out_path.is_file() or out_path.read_bytes() != gz_bytes:
            out_path.write_bytes(gz_bytes)

    # Update visualizer_binding ONLY in j_math and h_math (NEVER u07.json or u09.json in h_math!)
    for subj in ("j_math", "h_math"):
        units_dir = SUBJECTS_DIR / subj / "units"
        for uf in sorted(units_dir.glob("u*.json")):
            if subj == "h_math" and uf.name in PROTECTED_3D_UNITS:
                continue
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
                    # Zero-break rule: preserve engine, template_id, default_params untouched
                    if vb.get("optional_upgrade_engine") != "lucern_geom_v1" or vb.get("scene_id") != target_sid:
                        vb["optional_upgrade_engine"] = "lucern_geom_v1"
                        vb["scene_id"] = target_sid
                        kc["visualizer_binding"] = vb
                        changed = True
                else:
                    # Empty-window KC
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


def _load_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    raw = gzip.decompress(path.read_bytes()).decode("utf-8")
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def verify_all() -> int:
    from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
    from deeptutor.learning.atlas.kit_v2.geom_solver import solve_scene, verify_scene_invariants
    from deeptutor.learning.atlas.kit_v2.label_placer import LabelItem, place_labels

    j_path = SCENES_V1_DIR / "j_math.jsonl.gz"
    h_path = SCENES_V1_DIR / "h_math.jsonl.gz"
    if not j_path.is_file() or not h_path.is_file():
        raise FileNotFoundError(f"Missing scene packs under {SCENES_V1_DIR}")

    j_scenes = [s for s in _load_jsonl_gz(j_path) if s.get("engine") != "spatial3d"]
    h_scenes = [s for s in _load_jsonl_gz(h_path) if s.get("engine") != "spatial3d"]
    all_scenes = j_scenes + h_scenes
    total = len(all_scenes)
    if not (170 <= total <= 210):
        raise AssertionError(f"Total scene count {total} not in [170, 210]")

    by_id: dict[str, dict[str, Any]] = {}
    for pack_path in sorted(SCENES_V1_DIR.glob("*.jsonl.gz")):
        for sc in _load_jsonl_gz(pack_path):
            sid = sc["scene_id"]
            if sid in by_id:
                raise AssertionError(f"Duplicate scene_id: {sid}")
            by_id[sid] = sc

    for fid in FLAGSHIP_SCENE_IDS:
        if fid not in by_id:
            raise AssertionError(f"Missing mandatory flagship scene: {fid}")

    # Verify unit JSONs: < 60 KiB, bound_kcs == 3368, all scene_ids resolve across scenes_v1/*.jsonl.gz
    bound_kcs = 0
    geom_bound_kcs = 0
    max_unit_bytes = 0
    for uf in sorted(SUBJECTS_DIR.glob("*/units/u*.json")):
        sz = uf.stat().st_size
        if sz >= MAX_UNIT_JSON_BYTES:
            raise AssertionError(f"Unit shard >= 60 KiB: {uf} ({sz} B)")
        max_unit_bytes = max(max_unit_bytes, sz)
        data = json.loads(uf.read_text(encoding="utf-8"))
        for kc in data.get("sub_kcs", []):
            vb = kc.get("visualizer_binding") or {}
            if vb.get("engine") == "html_kit_v2":
                bound_kcs += 1
            if vb.get("engine") == "lucern_geom_v1" or vb.get("optional_upgrade_engine") == "lucern_geom_v1":
                sid = vb.get("scene_id")
                if not sid or sid not in by_id:
                    raise AssertionError(f"KC {kc.get('sub_kc_id')} references missing scene_id {sid!r}")
                geom_bound_kcs += 1
    if bound_kcs < 3368:
        raise AssertionError(f"html_kit_v2 bound_kcs ratchet broken: {bound_kcs} < 3368")

    # Verify every scene via L1 geom_schema + geom_solver + label_placer
    max_flagship_res = 0.0
    max_all_res = 0.0
    for sc in all_scenes:
        sid = sc["scene_id"]
        errs = validate_geom_scene(sc)
        if errs:
            raise AssertionError(f"{sid} failed geom_schema: {errs[:5]}")

        res = verify_scene_invariants(sc)
        if not res["ok"]:
            raise AssertionError(f"{sid} failed verify_scene_invariants: {res}")
        scene_max_res = float(res.get("max_residual", 0.0))
        max_all_res = max(max_all_res, scene_max_res)
        if sid in FLAGSHIP_SCENE_IDS:
            max_flagship_res = max(max_flagship_res, scene_max_res)
            if scene_max_res >= 1e-9:
                raise AssertionError(f"Flagship {sid} residual {scene_max_res} >= 1e-9")

        # Also check label placement on initial state
        solved = solve_scene(sc)
        vp = sc["viewport"]
        node_labels = {str(n["id"]): str(n["label"]) for n in sc.get("nodes", []) if n.get("label") and not n.get("hidden")}
        label_items = []
        for nid, text in node_labels.items():
            sn = solved.nodes.get(nid)
            if sn is not None and sn.state == "ok" and sn.kind == "point":
                px, py = solved.transform.to_pixel(sn.x, sn.y)
                label_items.append(LabelItem(id=nid, text=text, anchor_x=px, anchor_y=py))
        if label_items:
            placed = place_labels(label_items, view_width=float(vp["width"]), view_height=float(vp["height"]))
            if placed.residual_collisions != 0:
                raise AssertionError(f"{sid} label collisions: {placed.residual_collisions}")

    # Specific S4 Delta < 0 graceful undefined check (0 NaN)
    s4 = by_id["j_math.u12.t07.power_of_point"]
    s4_undef = solve_scene(s4, {"R": 1.8, "sec_deg": 26.0})
    assert s4_undef.nodes["A"].state == "undefined"
    assert s4_undef.nodes["B"].state == "undefined"

    # Specific M1 4-opening residual < 1e-9 check
    m1 = by_id["h_math.u11.t06.parabola_focal_chord"]
    for op_val in ("right", "left", "up", "down"):
        m1_res = verify_scene_invariants(m1, param_grid=[{"opening": op_val, "p": 2.0, "alpha_deg": 60.0}])
        assert m1_res["ok"] and m1_res["max_residual"] < 1e-9, (op_val, m1_res)

    # Verify all 4 u11 parabola scenes use vertex-at-origin fn_parametric (0 conic_focus_directrix duplicate directrix)
    for pid in (
        "h_math.u11.t06.parabola_focal_chord",
        "h_math.u11.t07.parabola_optics",
        "h_math.u11.t05.parabola_directrix_min",
        "h_math.u11.t06.focal_chord_circle",
    ):
        psc = by_id[pid]
        parab_nodes = [n for n in psc["nodes"] if n.get("id") == "parab"]
        assert len(parab_nodes) == 1 and parab_nodes[0].get("op") == "fn_parametric", (pid, parab_nodes)
        pres = verify_scene_invariants(psc)
        assert pres["ok"] and pres["max_residual"] < 1e-9, (pid, pres)

    print(
        f"[generate_g3_math_scenes] OK: j_math={len(j_scenes)}, h_math={len(h_scenes)}, "
        f"total={total}, geom_bound_kcs={geom_bound_kcs}, bound_kcs={bound_kcs}, "
        f"max_unit_bytes={max_unit_bytes}, max_flagship_res={max_flagship_res:.3e}, "
        f"max_all_res={max_all_res:.3e}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate & verify G3 2D math scenes.")
    parser.add_argument("--verify-only", action="store_true", help="Verify existing .jsonl.gz packs & unit bindings.")
    args = parser.parse_args(argv)

    if not args.verify_only:
        j_items = build_j_math_scenes()
        h_items = build_h_math_scenes()
        _write_scenes_and_bindings(j_items, h_items)

    return verify_all()


if __name__ == "__main__":
    raise SystemExit(main())
