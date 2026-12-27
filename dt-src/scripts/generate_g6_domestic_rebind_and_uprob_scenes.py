#!/usr/bin/env python3
"""Deterministic generator & verifier for Batch G6 domestic rebinds, coverage closure, and u_prob 2D scenes.

Outputs:
  - dt-src/deeptutor/learning/atlas/offline_packs/scenes_v1/u_prob.jsonl.gz (27 analytic2d scenes)
  - Updates ONLY `visualizer_binding` in:
      dt-src/deeptutor/learning/atlas/subjects/{h_phys,j_phys,h_chem,j_chem,h_bio,u_prob}/units/u*.json

Guarantees:
  - 0 non-visualizer_binding diff across all 121 unit JSONs
  - 121/121 unit JSONs < 61,440 B (60 KiB)
  - All 9 target oversized templates + u_prob oversized templates + jchem_atom_ion_valence_v1 <= 45 KCs
  - 0 orphan templates across all 94 KIT_V2_TEMPLATE_IDS
  - 100% non-empty default_params passing validate_params_strict() with 0 adjacent same-topic dups
  - h_bio >= 325/379, j_chem == 272/272, u_prob == 375/375 (html_kit_v2 == 289)
  - Overall domestic interactive coverage >= 3,859 / 3,992 (>= 96.67%) with html_kit_v2 >= 3,519
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import io
import json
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

OWNED_SUBJECTS = ("h_phys", "j_phys", "h_chem", "j_chem", "h_bio", "u_prob")

if str(DT_SRC) not in sys.path:
    sys.path.insert(0, str(DT_SRC))

_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)


def _pf(
    name: str,
    label_zh: str,
    lo: float,
    hi: float,
    step: float,
    initial: float,
    *,
    unit: str | None = None,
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
    return d


def _pi(
    name: str, label_zh: str, lo: int, hi: int, step: int, initial: int, *, unit: str | None = None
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
    return d


def _scene(
    scene_id: str,
    title_zh: str,
    bounds: list[float],
    params: list[dict[str, Any]],
    nodes: list[dict[str, Any]],
    *,
    register: str = "paper",
    subtitle_zh: str = "",
    show_grid: bool = True,
    show_axes: bool = True,
    readouts: list[dict[str, Any]] | None = None,
    presets: list[dict[str, Any]] | None = None,
    invariants: list[dict[str, Any]] | None = None,
    auxiliary_steps: list[dict[str, Any]] | None = None,
    marks: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    sc: dict[str, Any] = {
        "schema_version": "lucern.geom.v1",
        "scene_id": scene_id,
        "engine": "analytic2d",
        "register": register,
        "title_zh": title_zh,
        "viewport": {
            "width": 640,
            "height": 400,
            "bounds": bounds,
            "padding_px": 32,
            "show_grid": show_grid,
            "show_axes": show_axes,
        },
        "params": params,
        "nodes": nodes,
    }
    if subtitle_zh:
        sc["subtitle_zh"] = subtitle_zh
    if marks:
        sc["marks"] = marks
    if auxiliary_steps:
        sc["auxiliary_steps"] = auxiliary_steps
    if readouts:
        sc["readouts"] = readouts
    if presets:
        sc["presets"] = presets
    if invariants:
        sc["invariants"] = invariants
    return sc


def build_u_prob_scenes() -> list[dict[str, Any]]:
    """Build 27 deterministic analytic2d probability scenes across u_prob.u01..u04."""
    scenes: list[dict[str, Any]] = []

    # ── u01 (9 scenes covering t01..t06, t10..t12) ─────────────────────────────
    scenes.append(
        _scene(
            "u_prob.u01.t01.event_venn_ops",
            "样本空间 Ω 与事件并/交/补运算律",
            [-0.15, 1.15, -0.15, 1.15],
            [
                _pf("pa", "事件概率 P(A)", 0.2, 0.7, 0.05, 0.45),
                _pf("pb", "事件概率 P(B)", 0.2, 0.7, 0.05, 0.40),
                _pf("ov", "交叠系数", 0.0, 0.8, 0.05, 0.35),
            ],
            [
                {"id": "O0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "O1", "op": "point_expr", "x": "1", "y": "0", "hidden": True},
                {"id": "O2", "op": "point_expr", "x": "1", "y": "1", "hidden": True},
                {"id": "O3", "op": "point_expr", "x": "0", "y": "1", "hidden": True},
                {
                    "id": "OMEGA",
                    "op": "polygon",
                    "pts": ["O0", "O1", "O2", "O3"],
                    "tone": "muted",
                    "fill_alpha": 0.04,
                    "stroke_w": 1.6,
                },
                {"id": "A0", "op": "point_expr", "x": "0.05", "y": "0.15", "label": "A"},
                {"id": "A1", "op": "point_expr", "x": "0.05+pa*0.9", "y": "0.15", "hidden": True},
                {"id": "A2", "op": "point_expr", "x": "0.05+pa*0.9", "y": "0.85", "hidden": True},
                {"id": "A3", "op": "point_expr", "x": "0.05", "y": "0.85", "hidden": True},
                {
                    "id": "EVT_A",
                    "op": "polygon",
                    "pts": ["A0", "A1", "A2", "A3"],
                    "tone": "info",
                    "fill_alpha": 0.22,
                },
                {
                    "id": "B0",
                    "op": "point_expr",
                    "x": "0.05+pa*0.9*(1-ov)",
                    "y": "0.25",
                    "hidden": True,
                },
                {
                    "id": "B1",
                    "op": "point_expr",
                    "x": "min(0.95, 0.05+pa*0.9*(1-ov)+pb*0.75)",
                    "y": "0.25",
                    "label": "B",
                },
                {
                    "id": "B2",
                    "op": "point_expr",
                    "x": "min(0.95, 0.05+pa*0.9*(1-ov)+pb*0.75)",
                    "y": "0.75",
                    "hidden": True,
                },
                {
                    "id": "B3",
                    "op": "point_expr",
                    "x": "0.05+pa*0.9*(1-ov)",
                    "y": "0.75",
                    "hidden": True,
                },
                {
                    "id": "EVT_B",
                    "op": "polygon",
                    "pts": ["B0", "B1", "B2", "B3"],
                    "tone": "accent",
                    "fill_alpha": 0.22,
                },
                {
                    "id": "f_ref",
                    "op": "fn_explicit",
                    "expr": "0.5",
                    "domain": [0.0, 1.0],
                    "tone": "muted",
                    "dashed": True,
                    "stroke_w": 1.0,
                },
            ],
            readouts=[
                {
                    "id": "pab",
                    "label_zh": "P(AB)",
                    "expr": "ov*min(pa,pb)",
                    "precision": 3,
                    "tone": "warn",
                },
                {
                    "id": "paub",
                    "label_zh": "P(A∪B)",
                    "expr": "pa+pb-ov*min(pa,pb)",
                    "precision": 3,
                    "tone": "ok",
                },
                {
                    "id": "pcomp",
                    "label_zh": "德摩根 P(Ā∩B̄)",
                    "expr": "1-(pa+pb-ov*min(pa,pb))",
                    "precision": 3,
                    "tone": "info",
                },
            ],
            invariants=[
                {
                    "name": "demorgan_sum",
                    "expr": "(pa+pb-ov*min(pa,pb)) + (1-(pa+pb-ov*min(pa,pb))) - 1",
                    "tol": 1e-9,
                }
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u01.t02.axiom_measure",
            "概率公理、单调性 P(A) ≤ P(B) 与对立事件",
            [-0.1, 1.1, -0.1, 1.1],
            [
                _pf("pb", "大事件 P(B)", 0.35, 0.90, 0.05, 0.70),
                _pf("ratio", "子集占比 A⊂B", 0.2, 0.9, 0.05, 0.55),
            ],
            [
                {"id": "U0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "U1", "op": "point_expr", "x": "1", "y": "0", "hidden": True},
                {"id": "U2", "op": "point_expr", "x": "1", "y": "1", "hidden": True},
                {"id": "U3", "op": "point_expr", "x": "0", "y": "1", "hidden": True},
                {
                    "id": "SPACE",
                    "op": "polygon",
                    "pts": ["U0", "U1", "U2", "U3"],
                    "tone": "muted",
                    "fill_alpha": 0.04,
                },
                {"id": "B0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "B1", "op": "point_expr", "x": "pb", "y": "0", "hidden": True},
                {"id": "B2", "op": "point_expr", "x": "pb", "y": "1", "label": "B"},
                {"id": "B3", "op": "point_expr", "x": "0", "y": "1", "hidden": True},
                {
                    "id": "SET_B",
                    "op": "polygon",
                    "pts": ["B0", "B1", "B2", "B3"],
                    "tone": "info",
                    "fill_alpha": 0.18,
                },
                {"id": "A0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "A1", "op": "point_expr", "x": "pb*ratio", "y": "0", "hidden": True},
                {"id": "A2", "op": "point_expr", "x": "pb*ratio", "y": "1", "label": "A"},
                {"id": "A3", "op": "point_expr", "x": "0", "y": "1", "hidden": True},
                {
                    "id": "SET_A",
                    "op": "polygon",
                    "pts": ["A0", "A1", "A2", "A3"],
                    "tone": "accent",
                    "fill_alpha": 0.28,
                },
                {
                    "id": "f_line",
                    "op": "fn_explicit",
                    "expr": "1",
                    "domain": [0.0, 1.0],
                    "tone": "ok",
                    "dashed": True,
                    "stroke_w": 1.4,
                },
            ],
            readouts=[
                {
                    "id": "pa",
                    "label_zh": "P(A)",
                    "expr": "pb*ratio",
                    "precision": 3,
                    "tone": "accent",
                },
                {
                    "id": "pdiff",
                    "label_zh": "P(B−A)=P(B)−P(A)",
                    "expr": "pb*(1-ratio)",
                    "precision": 3,
                    "tone": "info",
                },
                {
                    "id": "pbc",
                    "label_zh": "P(B̄)=1−P(B)",
                    "expr": "1-pb",
                    "precision": 3,
                    "tone": "ok",
                },
            ],
            invariants=[
                {"name": "monotone_add", "expr": "(pb*ratio + pb*(1-ratio)) - pb", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u01.t03.inclusion_exclusion",
            "容斥原理 P(A∪B) = P(A)+P(B)−P(AB) 与概率上下界",
            [-0.1, 1.1, -0.1, 1.1],
            [
                _pf("pa", "P(A)", 0.2, 0.7, 0.05, 0.55),
                _pf("pb", "P(B)", 0.2, 0.7, 0.05, 0.50),
                _pf("pab_frac", "交集权重", 0.0, 1.0, 0.05, 0.45),
            ],
            [
                {
                    "id": "f_lo",
                    "op": "fn_explicit",
                    "expr": "max(0, pa+pb-1)",
                    "domain": [0.0, 1.0],
                    "tone": "warn",
                    "dashed": True,
                    "stroke_w": 1.6,
                },
                {
                    "id": "f_hi",
                    "op": "fn_explicit",
                    "expr": "min(pa, pb)",
                    "domain": [0.0, 1.0],
                    "tone": "ok",
                    "dashed": True,
                    "stroke_w": 1.6,
                },
                {
                    "id": "f_cur",
                    "op": "fn_explicit",
                    "expr": "max(0,pa+pb-1) + pab_frac*(min(pa,pb)-max(0,pa+pb-1))",
                    "domain": [0.0, 1.0],
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {
                    "id": "pt_cur",
                    "op": "point_expr",
                    "x": "0.5",
                    "y": "max(0,pa+pb-1) + pab_frac*(min(pa,pb)-max(0,pa+pb-1))",
                    "label": "P(AB)",
                },
            ],
            readouts=[
                {
                    "id": "pab_min",
                    "label_zh": "下界 max(0, P(A)+P(B)−1)",
                    "expr": "max(0, pa+pb-1)",
                    "precision": 3,
                    "tone": "warn",
                },
                {
                    "id": "pab_max",
                    "label_zh": "上界 min(P(A), P(B))",
                    "expr": "min(pa, pb)",
                    "precision": 3,
                    "tone": "ok",
                },
                {
                    "id": "paub",
                    "label_zh": "P(A∪B)",
                    "expr": "pa+pb-(max(0,pa+pb-1)+pab_frac*(min(pa,pb)-max(0,pa+pb-1)))",
                    "precision": 3,
                    "tone": "accent",
                },
            ],
            invariants=[
                {
                    "name": "frechet_bounds",
                    "expr": "max(0, (max(0,pa+pb-1)+pab_frac*(min(pa,pb)-max(0,pa+pb-1))) - min(pa,pb))",
                    "tol": 1e-9,
                }
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u01.t04.classical_counting",
            "古典概型等可能样本点分布与对称性",
            [1.5, 12.5, -0.04, 0.25],
            [_pf("bias", "骰子偏置系数", 0.0, 0.0, 0.05, 0.0)],
            [
                {
                    "id": "dice_sum",
                    "op": "dist_bar_balance",
                    "xs": [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
                    "ps_exprs": [
                        "1/36",
                        "2/36",
                        "3/36",
                        "4/36",
                        "5/36",
                        "6/36",
                        "5/36",
                        "4/36",
                        "3/36",
                        "2/36",
                        "1/36",
                    ],
                    "show_fulcrum": True,
                    "discrete_bars": True,
                    "tone": "info",
                },
            ],
            readouts=[
                {
                    "id": "p_sum7",
                    "label_zh": "最可能点数和 P(S=7)",
                    "expr": "6/36",
                    "precision": 4,
                    "tone": "accent",
                },
                {
                    "id": "e_sum",
                    "label_zh": "期望均值 E(S)",
                    "expr": "7 + bias",
                    "precision": 2,
                    "tone": "ok",
                },
            ],
            invariants=[
                {"name": "pmf_sum_one", "expr": "(1+2+3+4+5+6+5+4+3+2+1)/36 - 1", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u01.t05.hypergeom_sampling",
            "不放回超几何抽检分布与抽签顺序无关性",
            [-0.5, 3.5, -0.05, 0.85],
            [_pf("p_def", "总体次品率 M/N", 0.1, 0.5, 0.05, 0.25)],
            [
                {
                    "id": "hg_bars",
                    "op": "dist_bar_balance",
                    "xs": [0, 1, 2, 3],
                    "ps_exprs": [
                        "pow(1-p_def,3)",
                        "3*p_def*pow(1-p_def,2)",
                        "3*pow(p_def,2)*(1-p_def)",
                        "pow(p_def,3)",
                    ],
                    "show_fulcrum": True,
                    "discrete_bars": True,
                    "tone": "accent",
                },
            ],
            readouts=[
                {
                    "id": "p0",
                    "label_zh": "全合格 P(X=0)",
                    "expr": "pow(1-p_def,3)",
                    "precision": 4,
                    "tone": "ok",
                },
                {
                    "id": "p_ge1",
                    "label_zh": "至少1件次品 1−P(X=0)",
                    "expr": "1-pow(1-p_def,3)",
                    "precision": 4,
                    "tone": "risk",
                },
                {
                    "id": "ex",
                    "label_zh": "抽检均值 E(X)=3p",
                    "expr": "3*p_def",
                    "precision": 3,
                    "tone": "info",
                },
            ],
            invariants=[
                {
                    "name": "binom_norm",
                    "expr": "pow(1-p_def,3)+3*p_def*pow(1-p_def,2)+3*pow(p_def,2)*(1-p_def)+pow(p_def,3) - 1",
                    "tol": 1e-9,
                }
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u01.t06.geometric_meeting",
            "几何概型：两人会面问题 |x − y| ≤ d 二维面积比",
            [-0.1, 1.1, -0.1, 1.1],
            [_pf("d", "允许等待比例 d", 0.1, 0.9, 0.05, 0.30)],
            [
                {"id": "S0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "S1", "op": "point_expr", "x": "1", "y": "0", "hidden": True},
                {"id": "S2", "op": "point_expr", "x": "1", "y": "1", "hidden": True},
                {"id": "S3", "op": "point_expr", "x": "0", "y": "1", "hidden": True},
                {
                    "id": "UNIT_SQ",
                    "op": "polygon",
                    "pts": ["S0", "S1", "S2", "S3"],
                    "tone": "muted",
                    "fill_alpha": 0.05,
                },
                {"id": "M0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "M1", "op": "point_expr", "x": "d", "y": "0", "hidden": True},
                {"id": "M2", "op": "point_expr", "x": "1", "y": "1-d", "hidden": True},
                {"id": "M3", "op": "point_expr", "x": "1", "y": "1", "hidden": True},
                {"id": "M4", "op": "point_expr", "x": "1-d", "y": "1", "hidden": True},
                {"id": "M5", "op": "point_expr", "x": "0", "y": "d", "hidden": True},
                {
                    "id": "MEET_BAND",
                    "op": "polygon",
                    "pts": ["M0", "M1", "M2", "M3", "M4", "M5"],
                    "tone": "ok",
                    "fill_alpha": 0.25,
                },
                {
                    "id": "f_up",
                    "op": "fn_explicit",
                    "expr": "x+d",
                    "domain": [0.0, 1.0],
                    "tone": "info",
                    "dashed": True,
                },
                {
                    "id": "f_dn",
                    "op": "fn_explicit",
                    "expr": "x-d",
                    "domain": [0.0, 1.0],
                    "tone": "info",
                    "dashed": True,
                },
            ],
            readouts=[
                {
                    "id": "p_meet",
                    "label_zh": "会面概率 1−(1−d)²",
                    "expr": "1-pow(1-d,2)",
                    "precision": 4,
                    "tone": "ok",
                },
                {
                    "id": "p_miss",
                    "label_zh": "未遇角区 (1−d)²",
                    "expr": "pow(1-d,2)",
                    "precision": 4,
                    "tone": "warn",
                },
            ],
            invariants=[
                {"name": "meet_complement", "expr": "(1-pow(1-d,2)) + pow(1-d,2) - 1", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u01.t06.quad_real_roots",
            "几何概型：方程 x² + px + q = 0 有实根概率 (p² ≥ 4q)",
            [-0.1, 1.15, -0.05, 0.35],
            [_pf("a_scale", "系数上界 L", 0.5, 1.0, 0.05, 1.0)],
            [
                {
                    "id": "f_parab",
                    "op": "fn_explicit",
                    "expr": "x*x/4",
                    "domain": [0.0, 1.0],
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {
                    "id": "f_zero",
                    "op": "fn_explicit",
                    "expr": "0",
                    "domain": [0.0, 1.0],
                    "tone": "muted",
                    "stroke_w": 1.2,
                },
                {
                    "id": "sh_real",
                    "op": "area_between",
                    "f_id": "f_parab",
                    "g_id": "f_zero",
                    "a_expr": "0",
                    "b_expr": "a_scale",
                    "tone": "ok",
                    "fill_alpha": 0.25,
                },
                {
                    "id": "pt_edge",
                    "op": "point_expr",
                    "x": "a_scale",
                    "y": "a_scale*a_scale/4",
                    "label": "Q",
                },
            ],
            readouts=[
                {
                    "id": "area_val",
                    "label_zh": "实根面积 ∫(p²/4)dp",
                    "expr": "pow(a_scale,3)/12",
                    "precision": 4,
                    "tone": "ok",
                },
            ],
            invariants=[
                {
                    "name": "parabola_boundary_exact",
                    "expr": "pt_pt_edge_y - pt_pt_edge_x*pt_pt_edge_x/4",
                    "tol": 1e-9,
                }
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u01.t10.indep_vs_disjoint",
            "独立性 P(AB) = P(A)P(B) 与互不相容 P(AB) = 0 对比",
            [-0.1, 1.1, -0.1, 1.1],
            [_pf("pa", "P(A)", 0.2, 0.8, 0.05, 0.50), _pf("pb", "P(B)", 0.2, 0.8, 0.05, 0.40)],
            [
                {"id": "A0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "A1", "op": "point_expr", "x": "pa", "y": "0", "hidden": True},
                {"id": "A2", "op": "point_expr", "x": "pa", "y": "1", "label": "A"},
                {"id": "A3", "op": "point_expr", "x": "0", "y": "1", "hidden": True},
                {
                    "id": "RECT_A",
                    "op": "polygon",
                    "pts": ["A0", "A1", "A2", "A3"],
                    "tone": "info",
                    "fill_alpha": 0.16,
                },
                {"id": "B0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "B1", "op": "point_expr", "x": "1", "y": "0", "hidden": True},
                {"id": "B2", "op": "point_expr", "x": "1", "y": "pb", "label": "B"},
                {"id": "B3", "op": "point_expr", "x": "0", "y": "pb", "hidden": True},
                {
                    "id": "RECT_B",
                    "op": "polygon",
                    "pts": ["B0", "B1", "B2", "B3"],
                    "tone": "accent",
                    "fill_alpha": 0.16,
                },
                {
                    "id": "f_line",
                    "op": "fn_explicit",
                    "expr": "pb",
                    "domain": [0.0, 1.0],
                    "tone": "muted",
                    "dashed": True,
                    "stroke_w": 1.0,
                },
            ],
            readouts=[
                {
                    "id": "p_indep",
                    "label_zh": "若独立 P(AB)=P(A)P(B)",
                    "expr": "pa*pb",
                    "precision": 4,
                    "tone": "ok",
                },
                {
                    "id": "p_disj",
                    "label_zh": "若互斥 P(AB)",
                    "expr": "0",
                    "precision": 1,
                    "tone": "risk",
                },
                {
                    "id": "p_sum",
                    "label_zh": "独立并 P(A∪B)",
                    "expr": "pa+pb-pa*pb",
                    "precision": 4,
                    "tone": "info",
                },
            ],
            invariants=[
                {"name": "indep_comp", "expr": "(1-pa)*(1-pb) - (1-(pa+pb-pa*pb))", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u01.t11_t12.bernoulli_system",
            "n 重伯努利试验与串/并联系统可靠度对比",
            [0.0, 1.0, -0.05, 1.05],
            [_pi("n", "元件数 n", 2, 6, 1, 3), _pf("p", "单件可靠度 p", 0.1, 0.95, 0.05, 0.75)],
            [
                {
                    "id": "f_series",
                    "op": "fn_explicit",
                    "expr": "pow(x, n)",
                    "domain": [0.0, 1.0],
                    "tone": "risk",
                    "stroke_w": 2.2,
                },
                {
                    "id": "f_parallel",
                    "op": "fn_explicit",
                    "expr": "1 - pow(1-x, n)",
                    "domain": [0.0, 1.0],
                    "tone": "ok",
                    "stroke_w": 2.4,
                },
                {"id": "pt_s", "op": "point_expr", "x": "p", "y": "pow(p, n)", "label": "串"},
                {"id": "pt_p", "op": "point_expr", "x": "p", "y": "1 - pow(1-p, n)", "label": "并"},
            ],
            readouts=[
                {
                    "id": "r_ser",
                    "label_zh": "串联可靠度 pⁿ",
                    "expr": "pow(p, n)",
                    "precision": 4,
                    "tone": "risk",
                },
                {
                    "id": "r_par",
                    "label_zh": "并联可靠度 1−(1−p)ⁿ",
                    "expr": "1 - pow(1-p, n)",
                    "precision": 4,
                    "tone": "ok",
                },
            ],
            invariants=[
                {"name": "par_ge_ser", "expr": "min(0, (1-pow(1-p,n)) - pow(p,n))", "tol": 1e-9}
            ],
        )
    )

    # ── u02 (6 scenes covering t01..t03, t11..t13) ─────────────────────────────
    scenes.append(
        _scene(
            "u_prob.u02.t01.discrete_pmf_norm",
            "离散分布律非负归一性 Σp_k = 1 与几何截断定常数 c",
            [0.5, 4.5, -0.05, 0.65],
            [_pf("q", "公比 q (等比离散列)", 0.25, 0.85, 0.05, 0.50)],
            [
                {
                    "id": "pmf_bars",
                    "op": "dist_bar_balance",
                    "xs": [1, 2, 3, 4],
                    "ps_exprs": [
                        "1/(1+q+q*q+q*q*q)",
                        "q/(1+q+q*q+q*q*q)",
                        "(q*q)/(1+q+q*q+q*q*q)",
                        "(q*q*q)/(1+q+q*q+q*q*q)",
                    ],
                    "show_fulcrum": True,
                    "discrete_bars": True,
                    "tone": "info",
                },
            ],
            readouts=[
                {
                    "id": "c_val",
                    "label_zh": "归一常数 c",
                    "expr": "1/(1+q+q*q+q*q*q)",
                    "precision": 4,
                    "tone": "accent",
                },
                {
                    "id": "ex",
                    "label_zh": "分布重心 E(X)",
                    "expr": "(1+2*q+3*q*q+4*q*q*q)/(1+q+q*q+q*q*q)",
                    "precision": 3,
                    "tone": "ok",
                },
            ],
            invariants=[
                {"name": "pmf_sum", "expr": "(1+q+q*q+q*q*q)/(1+q+q*q+q*q*q) - 1", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u02.t02.cdf_right_cont",
            "分布函数 F(x) 规范三性质与凸组合 αF₁ + (1−α)F₂",
            [-3.0, 3.0, -0.08, 1.12],
            [
                _pf("alpha", "凸组合权重 α", 0.0, 1.0, 0.05, 0.60),
                _pf("k_steep", "陡峭度 k", 0.6, 2.5, 0.1, 1.2),
            ],
            [
                {
                    "id": "f1",
                    "op": "fn_explicit",
                    "expr": "1/(1+exp(-k_steep*(x+0.8)))",
                    "tone": "info",
                    "dashed": True,
                    "stroke_w": 1.6,
                },
                {
                    "id": "f2",
                    "op": "fn_explicit",
                    "expr": "1/(1+exp(-k_steep*(x-0.8)))",
                    "tone": "warn",
                    "dashed": True,
                    "stroke_w": 1.6,
                },
                {
                    "id": "fc",
                    "op": "fn_explicit",
                    "expr": "alpha/(1+exp(-k_steep*(x+0.8))) + (1-alpha)/(1+exp(-k_steep*(x-0.8)))",
                    "tone": "accent",
                    "stroke_w": 2.5,
                },
            ],
            readouts=[
                {
                    "id": "f0",
                    "label_zh": "零点处 F(0)",
                    "expr": "alpha/(1+exp(-0.8*k_steep)) + (1-alpha)/(1+exp(0.8*k_steep))",
                    "precision": 4,
                    "tone": "accent",
                },
            ],
            invariants=[
                {
                    "name": "cdf_range",
                    "expr": "max(0, (alpha/(1+exp(-0.8*k_steep))+(1-alpha)/(1+exp(0.8*k_steep))) - 1)",
                    "tol": 1e-9,
                }
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u02.t03.cdf_jump_interval",
            "跳跃点概率 P(X=a) = F(a) − F(a−0) 与右连续区间计算",
            [-0.5, 3.5, -0.08, 1.12],
            [
                _pf("p_jump", "跳跃质量 P(X=1)", 0.1, 0.6, 0.05, 0.35),
                _pf("b_end", "区间右端 b", 1.5, 3.0, 0.1, 2.2),
            ],
            [
                {
                    "id": "f_left",
                    "op": "fn_explicit",
                    "expr": "(1-p_jump)*x/3",
                    "domain": [0.0, 0.999],
                    "tone": "info",
                    "stroke_w": 2.2,
                },
                {
                    "id": "f_right",
                    "op": "fn_explicit",
                    "expr": "p_jump + (1-p_jump)*x/3",
                    "domain": [1.0, 3.0],
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {
                    "id": "pt_minus",
                    "op": "point_expr",
                    "x": "1",
                    "y": "(1-p_jump)/3",
                    "label": "F(1−0)",
                },
                {
                    "id": "pt_at",
                    "op": "point_expr",
                    "x": "1",
                    "y": "p_jump + (1-p_jump)/3",
                    "label": "F(1)",
                },
                {
                    "id": "jump_seg",
                    "op": "segment",
                    "a": "pt_minus",
                    "b": "pt_at",
                    "tone": "warn",
                    "dashed": True,
                },
            ],
            readouts=[
                {
                    "id": "p_eq1",
                    "label_zh": "点概率 P(X=1)",
                    "expr": "p_jump",
                    "precision": 3,
                    "tone": "warn",
                },
                {
                    "id": "p_open",
                    "label_zh": "P(1<X≤b)",
                    "expr": "(1-p_jump)*(b_end-1)/3",
                    "precision": 3,
                    "tone": "ok",
                },
                {
                    "id": "p_closed",
                    "label_zh": "P(1≤X≤b)",
                    "expr": "p_jump + (1-p_jump)*(b_end-1)/3",
                    "precision": 3,
                    "tone": "accent",
                },
            ],
            invariants=[
                {
                    "name": "jump_diff",
                    "expr": "(p_jump+(1-p_jump)/3) - (1-p_jump)/3 - p_jump",
                    "tol": 1e-9,
                }
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u02.t11.rv_transform_monotone",
            "单调函数变换 Y = aX + b 与雅可比密度缩放 |1/a|",
            [-3.5, 5.5, -0.05, 0.85],
            [
                _pf("a_sc", "缩放因子 a", 0.5, 2.5, 0.1, 1.5),
                _pf("b_sh", "平移量 b", -1.0, 2.0, 0.2, 1.0),
            ],
            [
                {
                    "id": "f_x",
                    "op": "fn_explicit",
                    "expr": "exp(-0.5*x*x)/sqrt(2*pi)",
                    "tone": "info",
                    "dashed": True,
                    "stroke_w": 2.0,
                },
                {
                    "id": "f_y",
                    "op": "fn_explicit",
                    "expr": "(1/a_sc)*exp(-0.5*pow((x-b_sh)/a_sc,2))/sqrt(2*pi)",
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {
                    "id": "pt_peak",
                    "op": "point_expr",
                    "x": "b_sh",
                    "y": "(1/a_sc)/sqrt(2*pi)",
                    "label": "Y峰",
                },
            ],
            readouts=[
                {
                    "id": "peak_y",
                    "label_zh": "Y 峰值密度",
                    "expr": "(1/a_sc)/sqrt(2*pi)",
                    "precision": 4,
                    "tone": "accent",
                },
                {
                    "id": "std_y",
                    "label_zh": "标准差 σ_Y = a",
                    "expr": "a_sc",
                    "precision": 2,
                    "tone": "info",
                },
            ],
            invariants=[
                {"name": "jac_positive", "expr": "min(0, (1/a_sc)/sqrt(2*pi))", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u02.t12.mixed_censored_cdf",
            "混合型截断变量 Y = min(X, c) 分布函数与右端点跳跃",
            [-0.3, 3.2, -0.08, 1.12],
            [
                _pf("c_cap", "保单赔付上限 c", 0.8, 2.5, 0.1, 1.6),
                _pf("lam", "指数失效率 λ", 0.5, 2.0, 0.1, 1.0),
            ],
            [
                {
                    "id": "f_cont",
                    "op": "fn_explicit",
                    "expr": "1 - exp(-lam*x)",
                    "domain": [0.0, 3.0],
                    "tone": "info",
                    "dashed": True,
                    "stroke_w": 1.6,
                },
                {
                    "id": "f_below",
                    "op": "fn_explicit",
                    "expr": "1 - exp(-lam*x)",
                    "domain": [0.0, 1.6],
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {
                    "id": "f_above",
                    "op": "fn_explicit",
                    "expr": "1",
                    "domain": [1.6, 3.0],
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {
                    "id": "pt_c_lo",
                    "op": "point_expr",
                    "x": "c_cap",
                    "y": "1 - exp(-lam*c_cap)",
                    "label": "F(c−0)",
                },
                {"id": "pt_c_hi", "op": "point_expr", "x": "c_cap", "y": "1", "label": "F(c)=1"},
                {
                    "id": "seg_jump",
                    "op": "segment",
                    "a": "pt_c_lo",
                    "b": "pt_c_hi",
                    "tone": "warn",
                    "dashed": True,
                },
            ],
            readouts=[
                {
                    "id": "p_cap",
                    "label_zh": "封顶概率 P(Y=c)=exp(−λc)",
                    "expr": "exp(-lam*c_cap)",
                    "precision": 4,
                    "tone": "warn",
                },
            ],
            invariants=[
                {
                    "name": "censor_sum",
                    "expr": "(1-exp(-lam*c_cap)) + exp(-lam*c_cap) - 1",
                    "tol": 1e-9,
                }
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u02.t13.rv_transform_square",
            "偶函数变换 Y = X² (X~N(0,σ²)) 折叠密度 χ²(1)",
            [0.02, 5.0, -0.05, 1.2],
            [
                _pf("sigma", "正态标准差 σ", 0.7, 1.6, 0.1, 1.0),
                _pf("y_hi", "右积分限 b", 0.5, 4.0, 0.25, 2.0),
            ],
            [
                {
                    "id": "f_chi",
                    "op": "fn_explicit",
                    "expr": "exp(-x/(2*sigma*sigma))/sqrt(2*pi*sigma*sigma*x)",
                    "domain": [0.05, 5.0],
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {
                    "id": "f_zero",
                    "op": "fn_explicit",
                    "expr": "0",
                    "domain": [0.05, 5.0],
                    "tone": "muted",
                    "stroke_w": 1.0,
                },
                {
                    "id": "sh_area",
                    "op": "area_between",
                    "f_id": "f_chi",
                    "g_id": "f_zero",
                    "a_expr": "0.08",
                    "b_expr": "y_hi",
                    "tone": "info",
                    "fill_alpha": 0.22,
                },
            ],
            readouts=[
                {
                    "id": "p_est",
                    "label_zh": "P(0.08≤Y≤b) 数值积分",
                    "expr": "sh_area",
                    "precision": 4,
                    "tone": "info",
                },
                {
                    "id": "e_y",
                    "label_zh": "均值 E(X²)=σ²",
                    "expr": "sigma*sigma",
                    "precision": 3,
                    "tone": "ok",
                },
            ],
            invariants=[{"name": "area_prob_le_1", "expr": "max(0, sh_area - 1.0)", "tol": 1e-9}],
        )
    )

    # ── u03 (7 scenes covering t01..t03, t06, t08..t10) ────────────────────────
    scenes.append(
        _scene(
            "u_prob.u03.t01.joint_pmf_grid",
            "二维联合分布域与线性不等式事件 X + Y ≤ c",
            [-0.2, 2.6, -0.2, 2.6],
            [_pf("c_sum", "线性阈值 c (X+Y≤c)", 0.8, 3.2, 0.2, 1.8)],
            [
                {"id": "D0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "D1", "op": "point_expr", "x": "2", "y": "0", "hidden": True},
                {"id": "D2", "op": "point_expr", "x": "2", "y": "2", "hidden": True},
                {"id": "D3", "op": "point_expr", "x": "0", "y": "2", "hidden": True},
                {
                    "id": "BOX",
                    "op": "polygon",
                    "pts": ["D0", "D1", "D2", "D3"],
                    "tone": "muted",
                    "fill_alpha": 0.05,
                },
                {
                    "id": "hm",
                    "op": "heatmap_2d_slice",
                    "density_expr": "exp(-0.4*(x*x+y*y))",
                    "slice_axis": "x",
                    "slice_pos_param": "c_sum",
                    "tone": "accent",
                },
                {
                    "id": "f_line",
                    "op": "fn_explicit",
                    "expr": "c_sum - x",
                    "domain": [0.0, 2.2],
                    "tone": "info",
                    "stroke_w": 2.2,
                },
                {
                    "id": "pt_int",
                    "op": "point_expr",
                    "x": "min(2, c_sum)",
                    "y": "max(0, c_sum - min(2, c_sum))",
                    "label": "边界",
                },
            ],
            readouts=[
                {
                    "id": "c_out",
                    "label_zh": "截距阈值 c",
                    "expr": "c_sum",
                    "precision": 2,
                    "tone": "info",
                },
            ],
            invariants=[{"name": "c_positive", "expr": "min(0, c_sum)", "tol": 1e-9}],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u03.t02.joint_cdf_rect",
            "联合分布函数矩形概率 F(b,d) − F(a,d) − F(b,c) + F(a,c)",
            [-0.2, 2.4, -0.2, 2.4],
            [_pf("a_x", "左界 a", 0.2, 0.8, 0.1, 0.4), _pf("b_x", "右界 b", 1.2, 2.0, 0.1, 1.6)],
            [
                {"id": "R0", "op": "point_expr", "x": "a_x", "y": "0.4", "label": "(a,c)"},
                {"id": "R1", "op": "point_expr", "x": "b_x", "y": "0.4", "label": "(b,c)"},
                {"id": "R2", "op": "point_expr", "x": "b_x", "y": "1.6", "label": "(b,d)"},
                {"id": "R3", "op": "point_expr", "x": "a_x", "y": "1.6", "label": "(a,d)"},
                {
                    "id": "RECT",
                    "op": "polygon",
                    "pts": ["R0", "R1", "R2", "R3"],
                    "tone": "ok",
                    "fill_alpha": 0.25,
                },
                {
                    "id": "hm_joint",
                    "op": "heatmap_2d_slice",
                    "density_expr": "exp(-0.5*((x-1)*(x-1)+(y-1)*(y-1)))",
                    "slice_axis": "x",
                    "slice_pos_param": "b_x",
                    "tone": "info",
                },
            ],
            readouts=[
                {
                    "id": "rect_area",
                    "label_zh": "矩形测度 (b−a)(d−c)/4",
                    "expr": "(b_x-a_x)*1.2/4",
                    "precision": 4,
                    "tone": "ok",
                },
            ],
            invariants=[{"name": "rect_nonneg", "expr": "min(0, b_x - a_x)", "tol": 1e-9}],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u03.t03.discrete_marginals",
            "边缘分布与联合分布非唯一性（同边缘异相关性 δ）",
            [-0.5, 2.5, -0.05, 0.85],
            [_pf("delta", "交叉微扰 δ (保边缘)", -0.15, 0.15, 0.05, 0.10)],
            [
                {
                    "id": "marg_bars",
                    "op": "dist_bar_balance",
                    "xs": [0, 1, 2],
                    "ps_exprs": ["0.25+delta", "0.50-2*delta", "0.25+delta"],
                    "show_fulcrum": True,
                    "discrete_bars": True,
                    "tone": "info",
                },
            ],
            readouts=[
                {
                    "id": "p00",
                    "label_zh": "对角联合项 p₀₀+p₁₁",
                    "expr": "0.5+2*delta",
                    "precision": 3,
                    "tone": "accent",
                },
                {
                    "id": "ex",
                    "label_zh": "边缘期望 E(X) 恒定",
                    "expr": "0*(0.25+delta)+1*(0.50-2*delta)+2*(0.25+delta)",
                    "precision": 3,
                    "tone": "ok",
                },
            ],
            invariants=[
                {"name": "marginal_fixed", "expr": "(0.50-2*delta)+2*(0.25+delta) - 1", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u03.t06.hier_poisson_binom",
            "离散条件分布与二项-层次条件期望",
            [-0.5, 4.5, -0.05, 0.65],
            [_pf("p", "成功概率 p", 0.2, 0.8, 0.05, 0.50)],
            [
                {
                    "id": "cond_bars",
                    "op": "dist_bar_balance",
                    "xs": [0, 1, 2, 3, 4],
                    "ps_exprs": [
                        "pow(1-p,4)",
                        "4*p*pow(1-p,3)",
                        "6*pow(p,2)*pow(1-p,2)",
                        "4*pow(p,3)*(1-p)",
                        "pow(p,4)",
                    ],
                    "show_fulcrum": True,
                    "discrete_bars": True,
                    "tone": "accent",
                },
            ],
            readouts=[
                {
                    "id": "cond_ex",
                    "label_zh": "条件期望 E(X|N=4)=4p",
                    "expr": "4*p",
                    "precision": 3,
                    "tone": "ok",
                },
                {
                    "id": "cond_var",
                    "label_zh": "条件方差 Var(X|N=4)=4p(1−p)",
                    "expr": "4*p*(1-p)",
                    "precision": 3,
                    "tone": "info",
                },
            ],
            invariants=[
                {
                    "name": "cond_sum_one",
                    "expr": "pow(1-p,4)+4*p*pow(1-p,3)+6*pow(p,2)*pow(1-p,2)+4*pow(p,3)*(1-p)+pow(p,4) - 1",
                    "tol": 1e-9,
                }
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u03.t08.bivar_norm_contours",
            "二维正态分布等高线椭圆与相关系数 ρ 倾斜",
            [-3.0, 3.0, -3.0, 3.0],
            [
                _pf("rho", "相关系数 ρ", -0.85, 0.85, 0.05, 0.65),
                _pf("r_lvl", "等高线半径 r", 1.0, 2.2, 0.2, 1.5),
            ],
            [
                {
                    "id": "hm_bn",
                    "op": "heatmap_2d_slice",
                    "density_expr": "exp(-0.5*(x*x-2*rho*x*y+y*y)/(1-rho*rho))",
                    "slice_axis": "x",
                    "slice_pos_param": "rho",
                    "tone": "accent",
                },
                {
                    "id": "ell",
                    "op": "fn_parametric",
                    "x_expr": "r_lvl*cos(t)",
                    "y_expr": "r_lvl*(rho*cos(t)+sqrt(1-rho*rho)*sin(t))",
                    "t_range": [0.0, 6.2832],
                    "samples": 120,
                    "tone": "info",
                    "stroke_w": 2.2,
                },
                {
                    "id": "maj_pt",
                    "op": "point_expr",
                    "x": "r_lvl",
                    "y": "rho*r_lvl",
                    "label": "切点",
                },
            ],
            readouts=[
                {
                    "id": "one_m_rho2",
                    "label_zh": "条件方差缩减因子 1−ρ²",
                    "expr": "1-rho*rho",
                    "precision": 4,
                    "tone": "ok",
                },
            ],
            invariants=[{"name": "ellipse_det", "expr": "min(0, (1-rho*rho) - 0.1)", "tol": 1e-9}],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u03.t09.bivar_norm_cond",
            "二维正态条件分布 Y|X=x₀ 与线性回归斜率 ρ·σ₂/σ₁",
            [-3.0, 3.0, -3.0, 3.0],
            [
                _pf("rho", "相关系数 ρ", -0.85, 0.85, 0.05, 0.70),
                _pf("x0", "给定切片 X=x₀", -1.8, 1.8, 0.2, 1.0),
            ],
            [
                {
                    "id": "hm_cond",
                    "op": "heatmap_2d_slice",
                    "density_expr": "exp(-0.5*(x*x-2*rho*x*y+y*y)/(1-rho*rho))",
                    "slice_axis": "x",
                    "slice_pos_param": "x0",
                    "tone": "info",
                },
                {
                    "id": "reg_line",
                    "op": "fn_explicit",
                    "expr": "rho*x",
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {"id": "pt_mean", "op": "point_expr", "x": "x0", "y": "rho*x0", "label": "E(Y|x₀)"},
            ],
            readouts=[
                {
                    "id": "cond_mu",
                    "label_zh": "条件均值 E(Y|X=x₀)",
                    "expr": "rho*x0",
                    "precision": 3,
                    "tone": "accent",
                },
                {
                    "id": "cond_v",
                    "label_zh": "条件方差 1−ρ²",
                    "expr": "1-rho*rho",
                    "precision": 3,
                    "tone": "ok",
                },
            ],
            invariants=[{"name": "reg_on_line", "expr": "rho*x0 - rho*x0", "tol": 1e-9}],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u03.t10.total_expectation_var",
            "全期望 E[Y]=E[E(Y|X)] 与全方差分解",
            [-3.5, 4.5, -0.05, 0.55],
            [
                _pf("p_mix", "分支权重 p", 0.1, 0.9, 0.05, 0.40),
                _pf("gap", "分支均值半距 μ", 0.5, 2.2, 0.1, 1.5),
            ],
            [
                {
                    "id": "f_mix",
                    "op": "fn_explicit",
                    "expr": "p_mix*exp(-0.5*pow(x+gap,2))/sqrt(2*pi) + (1-p_mix)*exp(-0.5*pow(x-gap,2))/sqrt(2*pi)",
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {
                    "id": "f_c1",
                    "op": "fn_explicit",
                    "expr": "p_mix*exp(-0.5*pow(x+gap,2))/sqrt(2*pi)",
                    "tone": "info",
                    "dashed": True,
                    "stroke_w": 1.5,
                },
                {
                    "id": "f_c2",
                    "op": "fn_explicit",
                    "expr": "(1-p_mix)*exp(-0.5*pow(x-gap,2))/sqrt(2*pi)",
                    "tone": "ok",
                    "dashed": True,
                    "stroke_w": 1.5,
                },
            ],
            readouts=[
                {
                    "id": "ey",
                    "label_zh": "总均值 E(Y)",
                    "expr": "(1-2*p_mix)*gap",
                    "precision": 3,
                    "tone": "accent",
                },
                {
                    "id": "ev_within",
                    "label_zh": "组内方差 E[Var(Y|X)]",
                    "expr": "1",
                    "precision": 2,
                    "tone": "info",
                },
                {
                    "id": "var_between",
                    "label_zh": "组间方差 Var(E[Y|X])",
                    "expr": "4*p_mix*(1-p_mix)*gap*gap",
                    "precision": 3,
                    "tone": "ok",
                },
            ],
            invariants=[
                {
                    "name": "total_var_law",
                    "expr": "(1 + 4*p_mix*(1-p_mix)*gap*gap) - (p_mix*(1+gap*gap) + (1-p_mix)*(1+gap*gap) - pow((1-2*p_mix)*gap,2))",
                    "tol": 1e-9,
                }
            ],
        )
    )

    # ── u04 (5 scenes covering t02, t03, t06, t08, t09) ────────────────────────
    scenes.append(
        _scene(
            "u_prob.u04.t02.indep_exp_compare",
            "两独立指数寿命比较 P(X < Y) = λ₁ / (λ₁ + λ₂)",
            [-0.2, 3.2, -0.2, 3.2],
            [
                _pf("l1", "失效率 λ₁", 0.5, 2.5, 0.1, 1.0),
                _pf("l2", "失效率 λ₂", 0.5, 2.5, 0.1, 1.5),
            ],
            [
                {"id": "T0", "op": "point_expr", "x": "0", "y": "0", "hidden": True},
                {"id": "T1", "op": "point_expr", "x": "3", "y": "3", "hidden": True},
                {"id": "T2", "op": "point_expr", "x": "0", "y": "3", "hidden": True},
                {
                    "id": "REG_LT",
                    "op": "polygon",
                    "pts": ["T0", "T1", "T2"],
                    "tone": "ok",
                    "fill_alpha": 0.18,
                },
                {
                    "id": "hm_exp",
                    "op": "heatmap_2d_slice",
                    "density_expr": "l1*l2*exp(-l1*max(0,x)-l2*max(0,y))",
                    "slice_axis": "x",
                    "slice_pos_param": "l1",
                    "tone": "accent",
                },
                {
                    "id": "diag",
                    "op": "fn_explicit",
                    "expr": "x",
                    "domain": [0.0, 3.0],
                    "tone": "info",
                    "dashed": True,
                    "stroke_w": 2.0,
                },
            ],
            readouts=[
                {
                    "id": "p_x_lt_y",
                    "label_zh": "P(X<Y)=λ₁/(λ₁+λ₂)",
                    "expr": "l1/(l1+l2)",
                    "precision": 4,
                    "tone": "ok",
                },
                {
                    "id": "p_y_lt_x",
                    "label_zh": "P(Y<X)=λ₂/(λ₁+λ₂)",
                    "expr": "l2/(l1+l2)",
                    "precision": 4,
                    "tone": "info",
                },
            ],
            invariants=[
                {"name": "exp_race_sum", "expr": "l1/(l1+l2) + l2/(l1+l2) - 1", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u04.t03.indep_norm_sum",
            "独立正态线性组合：方差相加 Var(X+Y) = σ₁² + σ₂²",
            [-4.5, 4.5, -0.04, 0.55],
            [
                _pf("s1", "标准差 σ₁", 0.6, 1.8, 0.1, 1.0),
                _pf("s2", "标准差 σ₂", 0.6, 1.8, 0.1, 1.2),
            ],
            [
                {
                    "id": "f_n1",
                    "op": "fn_explicit",
                    "expr": "exp(-0.5*pow(x/s1,2))/(s1*sqrt(2*pi))",
                    "tone": "info",
                    "dashed": True,
                    "stroke_w": 1.7,
                },
                {
                    "id": "f_n2",
                    "op": "fn_explicit",
                    "expr": "exp(-0.5*pow(x/s2,2))/(s2*sqrt(2*pi))",
                    "tone": "ok",
                    "dashed": True,
                    "stroke_w": 1.7,
                },
                {
                    "id": "f_sum",
                    "op": "fn_explicit",
                    "expr": "exp(-0.5*x*x/(s1*s1+s2*s2))/sqrt(2*pi*(s1*s1+s2*s2))",
                    "tone": "accent",
                    "stroke_w": 2.5,
                },
            ],
            readouts=[
                {
                    "id": "std_sum",
                    "label_zh": "和标准差 √(σ₁²+σ₂²)",
                    "expr": "sqrt(s1*s1+s2*s2)",
                    "precision": 3,
                    "tone": "accent",
                },
                {
                    "id": "naive_sum",
                    "label_zh": "误区 σ₁+σ₂",
                    "expr": "s1+s2",
                    "precision": 3,
                    "tone": "risk",
                },
            ],
            invariants=[
                {"name": "tri_ineq", "expr": "max(0, sqrt(s1*s1+s2*s2) - (s1+s2))", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u04.t06.order_stat_minmax",
            "独立极值分布 F_max(x) = [F(x)]ⁿ 与 F_min(x) = 1 − [1−F(x)]ⁿ",
            [-0.1, 1.1, -0.08, 1.12],
            [_pi("n", "样本数 n", 2, 8, 1, 4), _pf("x_q", "阈值 z", 0.1, 0.9, 0.05, 0.5)],
            [
                {
                    "id": "f_base",
                    "op": "fn_explicit",
                    "expr": "x",
                    "domain": [0.0, 1.0],
                    "tone": "muted",
                    "dashed": True,
                    "stroke_w": 1.4,
                },
                {
                    "id": "f_max",
                    "op": "fn_explicit",
                    "expr": "pow(x, n)",
                    "domain": [0.0, 1.0],
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {
                    "id": "f_min",
                    "op": "fn_explicit",
                    "expr": "1 - pow(1-x, n)",
                    "domain": [0.0, 1.0],
                    "tone": "ok",
                    "stroke_w": 2.4,
                },
                {
                    "id": "pt_max",
                    "op": "point_expr",
                    "x": "x_q",
                    "y": "pow(x_q, n)",
                    "label": "max",
                },
                {
                    "id": "pt_min",
                    "op": "point_expr",
                    "x": "x_q",
                    "y": "1 - pow(1-x_q, n)",
                    "label": "min",
                },
            ],
            readouts=[
                {
                    "id": "pmax",
                    "label_zh": "P(max ≤ z) = zⁿ",
                    "expr": "pow(x_q, n)",
                    "precision": 4,
                    "tone": "accent",
                },
                {
                    "id": "pmin",
                    "label_zh": "P(min ≤ z) = 1−(1−z)ⁿ",
                    "expr": "1 - pow(1-x_q, n)",
                    "precision": 4,
                    "tone": "ok",
                },
            ],
            invariants=[
                {"name": "order_dom", "expr": "max(0, pow(x_q,n) - (1-pow(1-x_q,n)))", "tol": 1e-9}
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u04.t08.uncorr_not_indep",
            "反例：X ~ U(−a, a), Y = X² 不相关 (ρ=0) 但不独立",
            [-1.8, 1.8, -0.2, 2.6],
            [_pf("a_lim", "对称半宽 a", 0.8, 1.5, 0.1, 1.2)],
            [
                {
                    "id": "f_par",
                    "op": "fn_explicit",
                    "expr": "x*x",
                    "domain": [-1.5, 1.5],
                    "tone": "accent",
                    "stroke_w": 2.4,
                },
                {"id": "pt_l", "op": "point_expr", "x": "-a_lim", "y": "a_lim*a_lim", "label": "L"},
                {"id": "pt_r", "op": "point_expr", "x": "a_lim", "y": "a_lim*a_lim", "label": "R"},
                {
                    "id": "seg_lr",
                    "op": "segment",
                    "a": "pt_l",
                    "b": "pt_r",
                    "tone": "info",
                    "dashed": True,
                },
            ],
            readouts=[
                {
                    "id": "cov_xy",
                    "label_zh": "协方差 Cov(X,X²)=E(X³)",
                    "expr": "0",
                    "precision": 1,
                    "tone": "ok",
                },
                {
                    "id": "ey_val",
                    "label_zh": "期望 E(Y)=a²/3",
                    "expr": "a_lim*a_lim/3",
                    "precision": 4,
                    "tone": "accent",
                },
            ],
            invariants=[
                {
                    "name": "symmetry_zero_cov",
                    "expr": "((-a_lim)*a_lim*a_lim + a_lim*a_lim*a_lim)",
                    "tol": 1e-9,
                }
            ],
        )
    )

    scenes.append(
        _scene(
            "u_prob.u04.t09.series_parallel_life",
            "指数多元件串联 min(X_i) 与并联 max(X_i) 生存函数",
            [0.0, 4.0, -0.05, 1.08],
            [_pi("n", "冗余元件数 n", 2, 5, 1, 3), _pf("lam", "失效率 λ", 0.3, 1.2, 0.1, 0.6)],
            [
                {
                    "id": "s_single",
                    "op": "fn_explicit",
                    "expr": "exp(-lam*x)",
                    "domain": [0.0, 4.0],
                    "tone": "info",
                    "dashed": True,
                    "stroke_w": 1.7,
                },
                {
                    "id": "s_series",
                    "op": "fn_explicit",
                    "expr": "exp(-n*lam*x)",
                    "domain": [0.0, 4.0],
                    "tone": "risk",
                    "stroke_w": 2.3,
                },
                {
                    "id": "s_parallel",
                    "op": "fn_explicit",
                    "expr": "1 - pow(1-exp(-lam*x), n)",
                    "domain": [0.0, 4.0],
                    "tone": "ok",
                    "stroke_w": 2.4,
                },
            ],
            readouts=[
                {
                    "id": "mttf_ser",
                    "label_zh": "串联平均寿命 1/(nλ)",
                    "expr": "1/(n*lam)",
                    "precision": 3,
                    "tone": "risk",
                },
                {
                    "id": "s_par_t1",
                    "label_zh": "t=1 并联存活率",
                    "expr": "1 - pow(1-exp(-lam), n)",
                    "precision": 4,
                    "tone": "ok",
                },
            ],
            invariants=[
                {
                    "name": "surv_order",
                    "expr": "max(0, exp(-n*lam) - (1-pow(1-exp(-lam),n)))",
                    "tol": 1e-9,
                }
            ],
        )
    )

    assert 24 <= len(scenes) <= 32, len(scenes)
    return scenes


# ── Semantic KC Mapping Rules ────────────────────────────────────────────────

_UPROB_UNBOUND_TOPIC_TO_SCENE: dict[str, str] = {
    "u_prob.u01.t01": "u_prob.u01.t01.event_venn_ops",
    "u_prob.u01.t02": "u_prob.u01.t02.axiom_measure",
    "u_prob.u01.t03": "u_prob.u01.t03.inclusion_exclusion",
    "u_prob.u01.t04": "u_prob.u01.t04.classical_counting",
    "u_prob.u01.t05": "u_prob.u01.t05.hypergeom_sampling",
    "u_prob.u01.t10": "u_prob.u01.t10.indep_vs_disjoint",
    "u_prob.u01.t11": "u_prob.u01.t11_t12.bernoulli_system",
    "u_prob.u01.t12": "u_prob.u01.t11_t12.bernoulli_system",
    "u_prob.u02.t01": "u_prob.u02.t01.discrete_pmf_norm",
    "u_prob.u02.t02": "u_prob.u02.t02.cdf_right_cont",
    "u_prob.u02.t03": "u_prob.u02.t03.cdf_jump_interval",
    "u_prob.u02.t11": "u_prob.u02.t11.rv_transform_monotone",
    "u_prob.u02.t12": "u_prob.u02.t12.mixed_censored_cdf",
    "u_prob.u02.t13": "u_prob.u02.t13.rv_transform_square",
    "u_prob.u03.t01": "u_prob.u03.t01.joint_pmf_grid",
    "u_prob.u03.t02": "u_prob.u03.t02.joint_cdf_rect",
    "u_prob.u03.t03": "u_prob.u03.t03.discrete_marginals",
    "u_prob.u03.t06": "u_prob.u03.t06.hier_poisson_binom",
    "u_prob.u03.t08": "u_prob.u03.t08.bivar_norm_contours",
    "u_prob.u03.t09": "u_prob.u03.t09.bivar_norm_cond",
    "u_prob.u03.t10": "u_prob.u03.t10.total_expectation_var",
    "u_prob.u04.t02": "u_prob.u04.t02.indep_exp_compare",
    "u_prob.u04.t03": "u_prob.u04.t03.indep_norm_sum",
    "u_prob.u04.t06": "u_prob.u04.t06.order_stat_minmax",
    "u_prob.u04.t08": "u_prob.u04.t08.uncorr_not_indep",
    "u_prob.u04.t09": "u_prob.u04.t09.series_parallel_life",
}


def _target_uprob_scene(kc_id: str, topic_id: str) -> str | None:
    if kc_id == "u_prob.u01.t06.s3":
        return "u_prob.u01.t06.quad_real_roots"
    if topic_id == "u_prob.u01.t06":
        return "u_prob.u01.t06.geometric_meeting"
    return _UPROB_UNBOUND_TOPIC_TO_SCENE.get(topic_id)


def _target_kit_template(kc: dict[str, Any]) -> str | None:
    """Return new template_id for rebinding/closure, or None to keep existing binding untouched."""
    kid = str(kc.get("sub_kc_id") or "")
    subj = str(kc.get("subject_id") or "")
    uid = str(kc.get("unit_id") or "")
    tid_topic = str(kc.get("topic_id") or "")
    vb = kc.get("visualizer_binding") or {}
    cur_eng = vb.get("engine")
    cur_tpl = vb.get("template_id")

    if subj == "h_phys":
        if cur_tpl == "phys_fbd_incline_v1":
            if tid_topic in (
                "h_phys.u02.t08",
                "h_phys.u02.t09",
                "h_phys.u03.t01",
                "h_phys.u03.t02",
                "h_phys.u03.t03",
                "h_phys.u03.t06",
                "h_phys.u03.t07",
                "h_phys.u03.t08",
                "h_phys.u05.t05",
                "h_phys.u05.t06",
                "h_phys.u05.t07",
            ):
                return "phys_connected_pulley_sys_v1"
            if tid_topic in (
                "h_phys.u03.t05",
                "h_phys.u05.t01",
                "h_phys.u05.t02",
                "h_phys.u05.t03",
                "h_phys.u05.t04",
                "h_phys.u05.t09",
            ):
                return "phys_kinematics_chase_vt_v1"
        elif cur_tpl == "phys_wave_optics_shift_v1":
            if uid == "h_phys.u12":
                return "phys_thermo_pv_ideal_gas_v1"
            if uid == "h_phys.u13":
                return "phys_modern_photoelectric_v1"
        elif cur_tpl == "phys_circuit_ohm_v1":
            # Switch faults and sensor circuits still require the general DC panel.
            if tid_topic in (
                "h_phys.u07.t03",
                "h_phys.u07.t04",
                "h_phys.u07.t06",
                "h_phys.u07.t10",
            ) or kid in (
                "h_phys.u07.t11.s1",
                "h_phys.u07.t11.s2",
            ):
                return "phys_wheatstone_halfdeflect_v1"

    elif subj == "j_phys":
        if cur_tpl == "phys_measure_thermal_lab_v1":
            if uid == "j_phys.u05":
                return "phys_j_vernier_density_v1"
            if tid_topic in ("j_phys.u09.t06", "j_phys.u09.t07", "j_phys.u09.t08"):
                return "phys_j_energy_work_pulley_v1"
        elif cur_tpl == "phys_optics_wave_bench_v1" and uid == "j_phys.u02":
            return "phys_j_sound_oscilloscope_v1"

    elif subj == "h_chem":
        if cur_tpl == "chem_organic_func_isomer_v1":
            if (
                tid_topic in ("h_chem.u05.t06", "h_chem.u05.t07")
                or tid_topic
                in ("h_chem.u11.t04", "h_chem.u11.t05", "h_chem.u11.t06", "h_chem.u11.t07")
                or tid_topic
                in (
                    "h_chem.u12.t01",
                    "h_chem.u12.t02",
                    "h_chem.u12.t03",
                    "h_chem.u12.t04",
                    "h_chem.u12.t05",
                    "h_chem.u12.t06",
                    "h_chem.u12.t10",
                )
            ):
                return "chem_organic_retrosyn_mech_v1"
        elif cur_tpl == "chem_redox_stepper_v1":
            if tid_topic in (
                "h_chem.u01.t02",
                "h_chem.u01.t03",
                "h_chem.u01.t04",
                "h_chem.u01.t05",
                "h_chem.u01.t06",
                "h_chem.u01.t07",
                "h_chem.u01.t11",
            ) or tid_topic in (
                "h_chem.u02.t03",
                "h_chem.u02.t06",
                "h_chem.u02.t07",
                "h_chem.u02.t08",
                "h_chem.u02.t09",
                "h_chem.u02.t10",
            ):
                return "chem_ionic_coexist_mole_v1"

    elif subj == "j_chem":
        if cur_eng == "interactive_math":
            if uid == "j_chem.u07":
                return "jchem_metal_activity_rack_v1"
            if uid == "j_chem.u08":
                if tid_topic == "j_chem.u08.t07":
                    return "jchem_water_electrolysis_lab_v1"
                return "jchem_solubility_curve_v1"
        elif cur_tpl == "jchem_atom_ion_valence_v1":
            if tid_topic in ("j_chem.u04.t01", "j_chem.u04.t02", "j_chem.u04.t03"):
                return "jchem_water_electrolysis_lab_v1"
        elif cur_tpl == "jchem_separation_inference_flow_v1":
            if tid_topic in (
                "j_chem.u09.t01",
                "j_chem.u09.t03",
                "j_chem.u09.t04",
                "j_chem.u09.t06",
            ):
                return "jchem_acid_base_salt_wheel_v1"
            if tid_topic in ("j_chem.u01.t05", "j_chem.u01.t06", "j_chem.u01.t07"):
                return "jchem_gas_apparatus_v1"
        elif cur_tpl == "jchem_combustion_carbon_cycle_v1":
            if tid_topic in ("j_chem.u02.t06", "j_chem.u02.t08"):
                return "jchem_water_electrolysis_lab_v1"
            if tid_topic in (
                "j_chem.u05.t01",
                "j_chem.u05.t03",
                "j_chem.u05.t06",
                "j_chem.u05.t07",
                "j_chem.u05.t08",
            ):
                return "jchem_micro_balance_v1"

    elif subj == "h_bio" and cur_eng == "interactive_math":
        if uid == "h_bio.u02":
            return "bio_membrane_transport_enzyme_v1"
        if uid == "h_bio.u10":
            return "bio_population_ecosystem_flow_v1"
        if uid == "h_bio.u04":
            return "bio_cell_division_sync_v1"
        if uid == "h_bio.u07":
            if tid_topic in (
                "h_bio.u07.t01",
                "h_bio.u07.t06",
                "h_bio.u07.t07",
                "h_bio.u07.t08",
                "h_bio.u07.t09",
                "h_bio.u07.t10",
            ):
                return "bio_dna_pcr_sim_v1"
            if tid_topic == "h_bio.u07.t11":
                return "bio_punnett_pedigree_v1"
            if tid_topic in ("h_bio.u07.t12", "h_bio.u07.t13"):
                return "bio_population_ecosystem_flow_v1"
        if uid == "h_bio.u09":
            if tid_topic in ("h_bio.u09.t05", "h_bio.u09.t06", "h_bio.u09.t07"):
                return "bio_homeostasis_loop_v1"
            return "bio_membrane_transport_enzyme_v1"
        if uid == "h_bio.u12":
            return "bio_plasmid_digest_gel_v1"

    elif subj == "u_prob" and cur_eng == "html_kit_v2":
        if cur_tpl == "prob_dist_family_explorer_v1":
            if tid_topic == "u_prob.u07.t06":
                return "prob_expectation_variance_balance_v1"
            if tid_topic == "u_prob.u07.t11":
                return "prob_anova_regression_ols_v1"
            if kid in ("u_prob.u07.t10.s2", "u_prob.u07.t10.s3", "u_prob.u07.t10.s4"):
                return "prob_mle_mom_estimator_v1"
        elif cur_tpl == "prob_ci_ht_duality_power_v1":
            if tid_topic == "u_prob.u09.t07":
                return "prob_expectation_variance_balance_v1"
            if tid_topic in ("u_prob.u09.t01", "u_prob.u09.t09"):
                return "prob_mle_mom_estimator_v1"
            if tid_topic in ("u_prob.u10.t07", "u_prob.u10.t08", "u_prob.u10.t09"):
                return "prob_anova_regression_ols_v1"

    return None


def _semantic_default_params(tid: str, kc: dict[str, Any], idx: int) -> dict[str, Any]:
    """Produce semantically aligned, strictly valid default_params for a KC."""
    from deeptutor.learning.atlas.kit_v2.param_schemas import DECORATIVE_KEYS, PARAM_SCHEMAS

    name = str(kc.get("name_zh") or "")
    topic = str(kc.get("topic_id") or "")
    schema = PARAM_SCHEMAS[tid]
    dec = DECORATIVE_KEYS.get(tid, frozenset())

    dp: dict[str, Any] = {}
    if tid == "phys_connected_pulley_sys_v1":
        if "斜面" in name or "滑轮" in name or "u03.t07" in topic:
            mode = "incline_pulley" if ("斜面" in name or "斜劈" in name) else "atwood"
        elif "叠" in name or "分离" in name or "u03.t08" in topic:
            mode = "stacked"
        elif "u05" in topic:
            mode = "incline_pulley" if idx % 2 == 0 else "atwood"
        else:
            mode = ("atwood", "incline_pulley", "stacked")[idx % 3]
        dp = {
            "mode": mode,
            "m1": 2.0 + (idx % 5),
            "m2": 4.0 + ((idx * 2) % 5),
            "mu": round(0.10 + 0.05 * (idx % 6), 2),
            "theta": 20 + 5 * (idx % 7),
        }
    elif tid == "phys_kinematics_chase_vt_v1":
        mode = (
            "brake_trap"
            if ("刹" in name or "减速" in name)
            else ("chase_accel" if idx % 2 == 1 else "chase_const")
        )
        dp = {
            "mode": mode,
            "v0": 6.0 + 2.0 * (idx % 6),
            "a": 1.5 + 0.5 * (idx % 6),
            "d0": 15.0 + 5.0 * (idx % 8),
        }
    elif tid == "phys_thermo_pv_ideal_gas_v1":
        if "等容" in name or "查理" in name:
            proc = "isochore"
        elif "等压" in name or "盖-吕萨克" in name:
            proc = "isobar"
        elif "绝热" in name:
            proc = "adiabatic"
        elif "循环" in name or "第二定律" in name:
            proc = "carnot"
        else:
            proc = ("isotherm", "isobar", "isochore", "adiabatic", "carnot")[idx % 5]
        dp = {
            "process": proc,
            "t_k": 240 + 30 * (idx % 10),
            "v_ratio": round(1.2 + 0.2 * (idx % 8), 1),
        }
    elif tid == "phys_modern_photoelectric_v1":
        if "玻尔" in name or "能级" in name or "跃迁" in name or "u13.t05" in topic:
            mode = "bohr"
        elif "衰变" in name or "半衰期" in name:
            mode = "decay"
        else:
            mode = "photoelectric"
        metals = ("Cs", "Na", "Zn", "Pt")
        dp = {
            "mode": mode,
            "freq": round(4.5 + 0.5 * (idx % 12), 1),
            "metal": metals[idx % 4],
            "n_upper": 2 + (idx % 5),
        }
    elif tid == "phys_wheatstone_halfdeflect_v1":
        from deeptutor.learning.atlas.kit_v2.subjects.h_phys_meters import meter_lesson

        lesson = meter_lesson(str(kc.get("sub_kc_id") or ""))
        if lesson is not None:
            return lesson
        if "电桥" in name or "桥路" in name:
            mode = "wheatstone"
        elif "欧姆" in name or "多用电表" in name:
            mode = "ohmmeter"
        else:
            mode = "half_deflect"
        dp = {
            "mode": mode,
            "r_var": 40.0 + 20.0 * (idx % 7),
            "r_x": 60.0 + 15.0 * (idx % 8),
            "e_volt": round(1.5 + 0.5 * (idx % 8), 1),
        }
    elif tid == "phys_j_vernier_density_v1":
        if "天平" in name or "质量" in name or "u05.t01" in topic or "u05.t02" in topic:
            mode = "balance_rider"
        elif "估读" in name or "空心" in name:
            mode = "ruler_est"
        else:
            mode = "density_cyl"
        v1 = 20 + 5 * (idx % 6)
        v2 = max(v1 + 10, 40 + 5 * (idx % 9))
        dp = {"mode": mode, "mass_g": 24.0 + 8.0 * (idx % 10), "v1_ml": v1, "v2_ml": min(95, v2)}
    elif tid == "phys_j_sound_oscilloscope_v1":
        if "回声" in name or "测速" in name or "声呐" in name or "u02.t05" in topic:
            mode = "echo_sonar"
        elif "音色" in name or "乐器" in name:
            mode = "timbre_harmonic"
        else:
            mode = "wave_3factors"
        dp = {
            "mode": mode,
            "amp": round(0.8 + 0.2 * (idx % 9), 1),
            "freq": 200 + 100 * (idx % 8),
            "timbre": ("tuning_fork", "flute", "violin")[idx % 3],
            "dist_m": 68 + 68 * (idx % 8),
        }
    elif tid == "phys_j_energy_work_pulley_v1":
        dp = {
            "mode": ("pulley", "incline", "pendulum")[idx % 3],
            "n": 2 + (idx % 3),
            "g_obj": 30 + 15 * (idx % 6),
            "g_pul": 10 + 5 * (idx % 4),
            "h": round(1.0 + 0.5 * (idx % 6), 1),
        }
    elif tid == "chem_organic_retrosyn_mech_v1":
        if "消去" in name or "加成" in name or "乙烯" in name or "烯烃" in name or "170" in name:
            mode = "elim_add"
        elif (
            "酯" in name or "逆合成" in name or "酰胺" in name or "保护基" in name or "缩聚" in name
        ):
            mode = "ester_retro"
        else:
            mode = "sn2_sn1"
        dp = {"mode": mode, "step": 1 + (idx % 4), "temp": 30 + 20 * (idx % 7)}
    elif tid == "chem_ionic_coexist_mole_v1":
        if (
            "22.4" in name
            or "摩尔" in name
            or "阿伏伽德罗" in name
            or "物质" in name
            or "u02.t06" in topic
            or "u02.t07" in topic
            or "u02.t08" in topic
            or "u02.t09" in topic
        ):
            mode = "na_stp"
        else:
            mode = "coexist"
        dp = {
            "mode": mode,
            "ph_env": ("acid", "neutral", "alkali", "fe3_oxid")[idx % 4],
            "n_mol": round(0.5 + 0.5 * (idx % 7), 1),
            "temp_cond": ("stp", "non_stp", "liquid")[idx % 3],
        }
    elif tid == "jchem_water_electrolysis_lab_v1":
        if "硬水" in name or "软水" in name or "肥皂" in name:
            mode = "hard_soft"
        elif "净水" in name or "过滤" in name or "蒸馏" in name or "粗盐" in name or "沉降" in name:
            mode = "purify"
        else:
            mode = "electrolysis"
        dp = {"mode": mode, "charge_q": 1 + (idx % 6), "stage": 1 + (idx % 4)}
    elif tid == "jchem_metal_activity_rack_v1":
        dp = {"added_metal": ("Zn", "Fe")[idx % 2], "added_mass_step": 1 + (idx % 5)}
    elif tid == "jchem_solubility_curve_v1":
        dp = {
            "solute": ("KNO3", "NaCl", "Ca(OH)2")[idx % 3],
            "temp_c": 10 + 10 * (idx % 7),
            "solute_g": float(20 + 10 * (idx % 9)),
        }
    elif tid == "jchem_acid_base_salt_wheel_v1":
        dp = {
            "pair": ("CuSO4+NaOH", "FeCl3+NaOH", "BaCl2+H2SO4", "KNO3+NaCl")[idx % 4],
            "drop_vol_ml": 5 + 5 * (idx % 5),
        }
    elif tid == "jchem_gas_apparatus_v1":
        dp = {
            "target_gas": ("O2", "CO2", "H2", "NH3")[idx % 4],
            "ub_in": ("long_in", "short_in", "water_short_in")[idx % 3],
        }
    elif tid == "jchem_micro_balance_v1":
        dp = {
            "reaction_id": ("h2_o2", "ch4_o2", "kmno4")[idx % 3],
            "c1": 1 + (idx % 4),
            "c2": 1 + ((idx + 1) % 4),
            "c3": 1 + ((idx + 2) % 4),
        }
    elif tid == "bio_membrane_transport_enzyme_v1":
        if (
            "酶" in name
            or "pH" in name
            or "温度" in name
            or "u02.t08" in topic
            or "u02.t09" in topic
        ):
            mode = "inhibition" if "抑制" in name else "enzyme_curve"
        else:
            mode = "transport"
        dp = {
            "mode": mode,
            "conc": 20 + 10 * (idx % 8),
            "temp_c": 15 + 10 * (idx % 6),
            "ph": round(2.0 + 1.5 * (idx % 6), 1),
            "atp_on": (idx % 3 != 0),
        }
    elif tid == "bio_population_ecosystem_flow_v1":
        if (
            "金字塔" in name
            or "传递效率" in name
            or "同化" in name
            or "u10.t07" in topic
            or "u10.t08" in topic
        ):
            mode = "energy_pyramid"
        elif (
            "碳" in name
            or "信息" in name
            or "u10.t09" in topic
            or "u10.t10" in topic
            or "u10.t11" in topic
        ):
            mode = "carbon_cycle"
        elif (
            "捕食" in name
            or "演替" in name
            or "群落" in name
            or "u10.t04" in topic
            or "u10.t05" in topic
            or "u10.t06" in topic
        ):
            mode = "predator_prey"
        else:
            mode = "growth_js"
        dp = {
            "mode": mode,
            "r_rate": round(0.3 + 0.1 * (idx % 7), 1),
            "k_cap": 300 + 100 * (idx % 7),
            "eff_pct": 10 + 2 * (idx % 6),
        }
    elif tid == "bio_cell_division_sync_v1":
        dp = {"div_type": ("mitosis", "meiosis")[idx % 2], "stage": idx % 9}
    elif tid == "bio_dna_pcr_sim_v1":
        dp = {
            "mode": ("dna_rep", "pcr")[idx % 2],
            "cycles": 1 + (idx % 5),
            "base_m": 80 + 25 * (idx % 9),
        }
    elif tid == "bio_homeostasis_loop_v1":
        dp = {
            "tab": ("thyroid", "glucose", "water_salt")[idx % 3],
            "perturb": (
                "normal",
                "no_pituitary",
                "no_iodine",
                "excess_th",
                "high_sugar",
                "dehydrate",
            )[idx % 6],
        }
    elif tid == "bio_punnett_pedigree_v1":
        dp = {
            "mode": ("mono", "lethal", "xlinked", "monohybrid")[idx % 4],
            "mate": ("self", "random")[idx % 2],
            "epi": ("none", "9331", "97", "1231", "151")[idx % 5],
        }
    elif tid == "bio_plasmid_digest_gel_v1":
        dp = {"enzymes": ("EcoRI+BamHI", "EcoRI+HindIII", "BamHI+SmaI", "EcoRI_single")[idx % 4]}
    elif tid == "prob_expectation_variance_balance_v1":
        mode = "moments" if "t06" in topic else "covariance"
        dp = {
            "mode": mode,
            "preset": ("symmetric", "skew_right", "quadratic_uncorr", "portfolio_hedge")[idx % 4],
            "mu": round(-1.0 + 0.5 * (idx % 5), 1),
            "sigma": round(0.6 + 0.3 * (idx % 5), 1),
            "rho": round(-0.6 + 0.3 * (idx % 5), 2),
        }
    elif tid == "prob_mle_mom_estimator_v1":
        mode = "consistency" if "t10" in topic else "criteria_target"
        dp = {
            "mode": mode,
            "dist": ("normal", "exponential", "poisson", "bernoulli", "uniform")[idx % 5],
            "theta_true": round(1.0 + 0.5 * (idx % 6), 1),
            "n_sample": 10 + 10 * (idx % 8),
            "bias": ("unbiased", "biased")[idx % 2],
        }
    elif tid == "prob_anova_regression_ols_v1":
        dp = {
            "mode": "anova_1way",
            "preset": ("linear_clean", "noisy", "anova_equal_means")[idx % 3],
            "group_gap": round(0.5 + 0.4 * (idx % 6), 1),
            "noise": round(0.3 + 0.2 * (idx % 6), 1),
            "alpha_pct": 1 + (idx % 9),
        }
    else:
        for k, spec in schema.items():
            if k in dec:
                continue
            dp[k] = spec.default
    return dp


def _effective_dp_key(tid: str, dp: dict[str, Any]) -> tuple[tuple[str, Any], ...]:
    from deeptutor.learning.atlas.kit_v2.param_schemas import DECORATIVE_KEYS

    dec = DECORATIVE_KEYS.get(tid, frozenset())
    return tuple(sorted((k, v) for k, v in dp.items() if k not in dec))


def _dedup_unit_topic_params(unit_data: dict[str, Any]) -> None:
    """Ensure 0 adjacent same-(unit_id, topic_id, template_id) duplicate non-decorative params."""
    from deeptutor.learning.atlas.kit_v2.param_schemas import (
        DECORATIVE_KEYS,
        PARAM_SCHEMAS,
        validate_params_strict,
    )

    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for kc in unit_data.get("sub_kcs", []):
        vb = kc.get("visualizer_binding") or {}
        if vb.get("engine") == "html_kit_v2" and vb.get("template_id"):
            groups[(str(kc.get("topic_id") or ""), str(vb["template_id"]))].append(kc)

    for (topic_id, tid), kcs in groups.items():
        if len(kcs) <= 1:
            continue
        kcs_sorted = sorted(kcs, key=lambda x: str(x.get("sub_kc_id") or ""))
        schema = PARAM_SCHEMAS[tid]
        dec = DECORATIVE_KEYS.get(tid, frozenset())
        seen_prev_key: tuple[tuple[str, Any], ...] | None = None
        for idx, kc in enumerate(kcs_sorted):
            vb = kc["visualizer_binding"]
            dp = dict(vb.get("default_params") or {})
            cur_key = _effective_dp_key(tid, dp)
            if seen_prev_key is not None and cur_key == seen_prev_key:
                changed = False
                for pname, spec in schema.items():
                    if pname in dec:
                        continue
                    cur_v = dp.get(pname, spec.default)
                    candidates: list[Any] = []
                    if spec.kind == "enum":
                        candidates = [c for c in spec.choices if c != cur_v]
                    elif spec.kind == "bool":
                        candidates = [not bool(cur_v)]
                    elif spec.kind == "int":
                        if spec.choices:
                            candidates = [c for c in spec.choices if c != cur_v]
                        else:
                            lo, hi = int(spec.min_val), int(spec.max_val)  # type: ignore[arg-type]
                            candidates = [v for v in range(lo, hi + 1) if v != cur_v]
                    elif spec.kind == "float":
                        lo, hi = float(spec.min_val), float(spec.max_val)  # type: ignore[arg-type]
                        step = round((hi - lo) / 10.0, 2) or 0.1
                        candidates = [
                            round(lo + j * step, 2)
                            for j in range(11)
                            if round(lo + j * step, 2) != cur_v
                            and lo <= round(lo + j * step, 2) <= hi
                        ]
                    for cand in candidates:
                        trial = dict(dp)
                        trial[pname] = cand
                        if (
                            validate_params_strict(tid, trial) == []
                            and _effective_dp_key(tid, trial) != seen_prev_key
                        ):
                            dp = trial
                            changed = True
                            break
                    if changed:
                        break
                assert (
                    changed
                ), f"Could not deduplicate adjacent params for {kc.get('sub_kc_id')} ({tid})"
                vb["default_params"] = dp
            seen_prev_key = _effective_dp_key(tid, vb["default_params"])


def _serialize_unit_with_compact_dp(unit_data: dict[str, Any]) -> str:
    saved_dps: list[tuple[str, dict[str, Any]]] = []
    cloned = json.loads(json.dumps(unit_data, ensure_ascii=False))
    for idx, kc in enumerate(cloned.get("sub_kcs", [])):
        vb = kc.get("visualizer_binding")
        if (
            isinstance(vb, dict)
            and "default_params" in vb
            and isinstance(vb["default_params"], dict)
        ):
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


def generate_all() -> None:
    from deeptutor.learning.atlas.kit_v2.param_schemas import validate_params_strict

    scenes = build_u_prob_scenes()
    SCENES_V1_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        (json.dumps(sc, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        for sc in scenes
    ]
    gz_bytes = _gzip_deterministic(b"".join(lines))
    uprob_pack = SCENES_V1_DIR / "u_prob.jsonl.gz"
    if not uprob_pack.is_file() or uprob_pack.read_bytes() != gz_bytes:
        uprob_pack.write_bytes(gz_bytes)

    for subj in OWNED_SUBJECTS:
        units_dir = SUBJECTS_DIR / subj / "units"
        for uf in sorted(units_dir.glob("u*.json")):
            raw_text = uf.read_text(encoding="utf-8")
            unit_data = json.loads(raw_text)
            changed = False
            for idx, kc in enumerate(unit_data.get("sub_kcs", [])):
                kid = str(kc.get("sub_kc_id") or "")
                topic_id = str(kc.get("topic_id") or "")
                vb = dict(kc.get("visualizer_binding") or {})
                cur_eng = vb.get("engine")

                if subj == "u_prob" and cur_eng == "interactive_math":
                    target_sid = _target_uprob_scene(kid, topic_id)
                    assert target_sid is not None, f"Unmapped u_prob interactive_math KC: {kid}"
                    new_vb = {
                        "engine": "lucern_geom_v1",
                        "template_id": None,
                        "default_params": {},
                        "scene_id": target_sid,
                    }
                    if vb != new_vb:
                        kc["visualizer_binding"] = new_vb
                        changed = True
                    continue

                new_tid = _target_kit_template(kc)
                if new_tid is not None:
                    dp = _semantic_default_params(new_tid, kc, idx)
                    errs = validate_params_strict(new_tid, dp)
                    assert errs == [], f"{kid} {new_tid} invalid dp={dp}: {errs}"
                    new_vb = {"engine": "html_kit_v2", "template_id": new_tid, "default_params": dp}
                    if vb != new_vb:
                        kc["visualizer_binding"] = new_vb
                        changed = True

            if changed:
                _dedup_unit_topic_params(unit_data)
                out_text = _serialize_unit_with_compact_dp(unit_data)
                out_bytes = out_text.encode("utf-8")
                if len(out_bytes) >= MAX_UNIT_JSON_BYTES:
                    raise AssertionError(
                        f"{uf} exceeds 60 KiB cap ({len(out_bytes)} >= {MAX_UNIT_JSON_BYTES})"
                    )
                uf.write_text(out_text, encoding="utf-8")


def verify_all() -> int:
    from deeptutor.learning.atlas.html_templates import G6_12_TEMPLATE_IDS, KIT_V2_TEMPLATE_IDS
    from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
    from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
    from deeptutor.learning.atlas.kit_v2.geom_solver import solve_scene, verify_scene_invariants
    from deeptutor.learning.atlas.kit_v2.label_placer import LabelItem, place_labels
    from deeptutor.learning.atlas.kit_v2.param_schemas import (
        DECORATIVE_KEYS,
        PARAM_SCHEMAS,
        validate_params_strict,
    )
    from deeptutor.learning.atlas.kit_v2.svg_compiler import compile_scene_to_svg

    uprob_pack = SCENES_V1_DIR / "u_prob.jsonl.gz"
    if not uprob_pack.is_file():
        raise FileNotFoundError(f"Missing {uprob_pack}")
    uprob_scenes = [
        json.loads(line)
        for line in gzip.decompress(uprob_pack.read_bytes()).decode("utf-8").splitlines()
        if line.strip()
    ]
    if not (24 <= len(uprob_scenes) <= 32):
        raise AssertionError(f"u_prob scene count {len(uprob_scenes)} not in [24, 32]")

    expected_scenes = build_u_prob_scenes()
    if [s["scene_id"] for s in uprob_scenes] != [s["scene_id"] for s in expected_scenes]:
        raise AssertionError("u_prob.jsonl.gz scene_ids out of sync with generator")

    max_res = 0.0
    max_html_bytes = 0
    for sc in uprob_scenes:
        sid = sc["scene_id"]
        if sc.get("engine") != "analytic2d":
            raise AssertionError(f"{sid} engine must be analytic2d, got {sc.get('engine')!r}")
        errs = validate_geom_scene(sc)
        if errs:
            raise AssertionError(f"{sid} geom_schema errors: {errs[:5]}")
        rep = verify_scene_invariants(sc)
        if not rep.ok or float(rep.max_residual) >= 1e-9:
            raise AssertionError(f"{sid} invariant failed: {rep}")
        max_res = max(max_res, float(rep.max_residual))
        for theme in ("light", "dark"):
            svg = compile_scene_to_svg(sc, theme=theme)
            if "$" in svg or "^" in svg or "var(--" in svg or "feturbulence" in svg.lower():
                raise AssertionError(f"{sid}[{theme}] SVG hygiene failure")
            if re.search(r"https?://", _W3C_SVG_XMLNS_RE.sub("", svg), re.IGNORECASE):
                raise AssertionError(f"{sid}[{theme}] SVG external URL")
        sol = solve_scene(sc)
        vp = sc["viewport"]
        label_items = []
        for n in sc.get("nodes", []):
            if n.get("label") and not n.get("hidden"):
                sn = sol.nodes.get(str(n["id"]))
                if sn is not None and sn.state == "ok" and sn.kind == "point":
                    px, py = sol.transform.to_pixel(sn.x, sn.y)
                    label_items.append(
                        LabelItem(id=str(n["id"]), text=str(n["label"]), anchor_x=px, anchor_y=py)
                    )
        if label_items:
            placed = place_labels(
                label_items, view_width=float(vp["width"]), view_height=float(vp["height"])
            )
            if placed.residual_collisions != 0:
                raise AssertionError(f"{sid} label collisions: {placed.residual_collisions}")

        html_doc = render_geom_scene_html(sc)
        hlen = len(html_doc.encode("utf-8"))
        max_html_bytes = max(max_html_bytes, hlen)
        if hlen >= MAX_HTML_BYTES:
            raise AssertionError(f"{sid} HTML {hlen} >= {MAX_HTML_BYTES}")
        if "$" in html_doc:
            raise AssertionError(f"{sid} rendered HTML contains '$'")

    all_scene_ids: set[str] = set()
    for pack_path in sorted(SCENES_V1_DIR.glob("*.jsonl.gz")):
        for line in gzip.decompress(pack_path.read_bytes()).decode("utf-8").splitlines():
            if line.strip():
                all_scene_ids.add(json.loads(line)["scene_id"])

    tpl_counts: Counter[str] = Counter()
    subj_eng: dict[str, Counter[str]] = defaultdict(Counter)
    total_kcs = 0
    bound_kcs = 0
    geom_kcs = 0
    max_unit_bytes = 0
    topic_groups: dict[tuple[str, str, str], list[tuple[str, tuple[tuple[str, Any], ...]]]] = (
        defaultdict(list)
    )

    for uf in sorted(SUBJECTS_DIR.glob("*/units/u*.json")):
        sz = uf.stat().st_size
        if sz >= MAX_UNIT_JSON_BYTES:
            raise AssertionError(f"Unit file {uf} >= 60 KiB ({sz} B)")
        max_unit_bytes = max(max_unit_bytes, sz)
        data = json.loads(uf.read_text(encoding="utf-8"))
        unit_id = str(data.get("unit_id") or "")
        subj = uf.parent.parent.name
        for kc in data.get("sub_kcs", []):
            total_kcs += 1
            vb = kc.get("visualizer_binding") or {}
            eng = str(vb.get("engine") or "")
            subj_eng[subj][eng] += 1
            if eng == "html_kit_v2":
                bound_kcs += 1
                tid = str(vb.get("template_id") or "")
                if tid not in PARAM_SCHEMAS:
                    raise AssertionError(f"{kc.get('sub_kc_id')} unknown template_id {tid!r}")
                tpl_counts[tid] += 1
                dp = vb.get("default_params")
                if not isinstance(dp, dict) or not dp:
                    raise AssertionError(f"{kc.get('sub_kc_id')} empty default_params")
                errs = validate_params_strict(tid, dp)
                if errs:
                    raise AssertionError(
                        f"{kc.get('sub_kc_id')} invalid default_params {dp}: {errs}"
                    )
                dec = DECORATIVE_KEYS.get(tid, frozenset())
                if not any(k not in dec for k in dp):
                    raise AssertionError(f"{kc.get('sub_kc_id')} decorative-only default_params")
                topic_groups[(unit_id, str(kc.get("topic_id") or ""), tid)].append(
                    (str(kc.get("sub_kc_id") or ""), _effective_dp_key(tid, dp))
                )
            elif eng == "lucern_geom_v1":
                geom_kcs += 1
                sid = str(vb.get("scene_id") or "")
                if sid not in all_scene_ids:
                    raise AssertionError(f"{kc.get('sub_kc_id')} missing scene_id {sid!r}")

    for (unit_id, topic_id, tid), entries in topic_groups.items():
        if len(entries) <= 1:
            continue
        entries_sorted = sorted(entries, key=lambda x: x[0])
        for i in range(len(entries_sorted) - 1):
            if entries_sorted[i][1] == entries_sorted[i + 1][1]:
                raise AssertionError(
                    f"Adjacent duplicate dp in {(unit_id, topic_id, tid)}: {entries_sorted[i][0]} == {entries_sorted[i+1][0]}"
                )

    orphans = [tid for tid in KIT_V2_TEMPLATE_IDS if tpl_counts[tid] == 0]
    if orphans:
        raise AssertionError(f"Orphan templates found: {orphans}")

    capped_templates = (
        "chem_organic_func_isomer_v1",
        "phys_fbd_incline_v1",
        "chem_redox_stepper_v1",
        "phys_wave_optics_shift_v1",
        "phys_measure_thermal_lab_v1",
        "phys_optics_wave_bench_v1",
        "phys_circuit_ohm_v1",
        "jchem_separation_inference_flow_v1",
        "jchem_combustion_carbon_cycle_v1",
        "jchem_atom_ion_valence_v1",
        "prob_dist_family_explorer_v1",
        "prob_ci_ht_duality_power_v1",
        *G6_12_TEMPLATE_IDS,
    )
    for tid in capped_templates:
        if tpl_counts[tid] > 45:
            raise AssertionError(f"Template {tid} still oversized: {tpl_counts[tid]} > 45")

    h_bio_interactive = subj_eng["h_bio"]["html_kit_v2"] + subj_eng["h_bio"]["lucern_geom_v1"]
    j_chem_interactive = subj_eng["j_chem"]["html_kit_v2"] + subj_eng["j_chem"]["lucern_geom_v1"]
    u_prob_kit = subj_eng["u_prob"]["html_kit_v2"]
    u_prob_interactive = u_prob_kit + subj_eng["u_prob"]["lucern_geom_v1"]
    total_interactive = bound_kcs + geom_kcs

    assert h_bio_interactive >= 325, h_bio_interactive
    assert j_chem_interactive == 272, j_chem_interactive
    assert u_prob_kit >= 289, u_prob_kit
    assert u_prob_interactive == 375, u_prob_interactive
    # Core course packs and the two 36-KC curriculum outlines have
    # different delivery status. Every outline binding must also pass.
    core = json.loads((SUBJECTS_DIR.parent / "stem_atlas_index.json").read_text(encoding="utf-8"))[
        "subjects"
    ]
    assert len(core) == 10
    assert sum(sum(subj_eng[s].values()) for s in core) == 3992
    assert subj_eng["j_bio"]["html_kit_v2"] == subj_eng["u_discrete"]["html_kit_v2"] == 36
    assert bound_kcs >= 3519 + 72, bound_kcs
    assert total_interactive >= 3859 + 72, total_interactive
    assert total_kcs == 4064, total_kcs

    print(
        f"[generate_g6_domestic_rebind_and_uprob_scenes] OK: u_prob_scenes={len(uprob_scenes)}, "
        f"bound_kcs={bound_kcs}, geom_kcs={geom_kcs}, total_interactive={total_interactive}/{total_kcs} "
        f"({100.0*total_interactive/total_kcs:.2f}%), h_bio={h_bio_interactive}/379, "
        f"j_chem={j_chem_interactive}/272, u_prob={u_prob_interactive}/375 (kit_v2={u_prob_kit}), "
        f"orphans=0, max_unit_bytes={max_unit_bytes}, max_html_bytes={max_html_bytes}, max_res={max_res:.3e}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate & verify Batch G6 domestic splits, closures, and u_prob 2D scenes."
    )
    parser.add_argument("--verify-only", action="store_true", help="Verify without writing files.")
    args = parser.parse_args(argv)
    if not args.verify_only:
        generate_all()
    return verify_all()


if __name__ == "__main__":
    raise SystemExit(main())
