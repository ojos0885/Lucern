#!/usr/bin/env python3
"""Populate and verify deterministic Kit v2 default_params across all 3,368 bound KCs.

3-Layer Deterministic Pipeline (0 LLM calls, 0 external APIs):
  Step 0: Bind u_prob.{u05,u08,u11} (100 KCs) to engine="html_kit_v2" and their G2 templates.
  Layer 1 (L1): Semantic rule mapping from topic_id, name_zh, misconception_codes,
                verifier_binding.checker, difficulty_tier, and kp_type.
  Layer 2 (L2): Deterministic numeric extraction from banks/<subject>/<unit>.json and
                KC_TEMPLATE_REGISTRY(seed=0), validated against PARAM_SCHEMAS[tid].
  Layer 3 (L3): Deterministic sibling differentiation within (unit_id, topic_id, template_id)
                groups (sorted by sub_kc_id) so no same-topic sub-KCs share identical
                effective non-decorative default_params.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import gzip
import json
import math
from pathlib import Path
import random
import re
import sys
from typing import Any

DT_SRC = Path(__file__).resolve().parents[1]
REPO_ROOT = DT_SRC.parent
ATLAS_ROOT = DT_SRC / "deeptutor" / "learning" / "atlas"
SUBJECTS_DIR = ATLAS_ROOT / "subjects"
BANKS_DIR = ATLAS_ROOT / "banks"
DIAGRAMS_V2_DIR = ATLAS_ROOT / "offline_packs" / "diagrams_v2"
MAX_UNIT_JSON_BYTES = 60 * 1024  # 61,440 bytes
FORBIDDEN_DEV_FORGE = Path(r"D:\Lucern-Dev-Forge")

U_PROB_TARGET_BINDINGS: dict[str, str] = {
    "u_prob.u05": "prob_expectation_variance_balance_v1",
    "u_prob.u08": "prob_mle_mom_estimator_v1",
    "u_prob.u11": "prob_anova_regression_ols_v1",
}

if str(DT_SRC) not in sys.path:
    sys.path.insert(0, str(DT_SRC))

from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY  # noqa: E402
from deeptutor.learning.atlas.kit_v2.param_schemas import (  # noqa: E402
    DECORATIVE_KEYS,
    PARAM_SCHEMAS,
    ParamSpec,
    clamp_and_validate_params,
    validate_params_strict,
)
from deeptutor.learning.atlas.offline_tutor_store import (  # noqa: E402
    instantiate_diagram_v2_svg,
    validate_diagram_v2_visual_quality,
)


def _has_any(text: str, *keywords: str) -> bool:
    return any(kw.lower() in text for kw in keywords)


def _kc_text(kc: dict[str, Any]) -> str:
    checker = str((kc.get("verifier_binding") or {}).get("checker") or "")
    mcs = " ".join(str(m) for m in (kc.get("misconception_codes") or []))
    return " ".join(
        [
            str(kc.get("topic_id") or ""),
            str(kc.get("name_zh") or ""),
            mcs,
            checker,
            str(kc.get("kp_type") or ""),
        ]
    ).lower()


def _tier_pick(tier: int, vals: tuple[Any, ...]) -> Any:
    idx = max(0, min(len(vals) - 1, tier - 1))
    return vals[idx]


def _round_param(spec: ParamSpec, val: float) -> int | float:
    if spec.kind == "int":
        iv = int(round(val))
        if spec.min_val is not None:
            iv = max(int(spec.min_val), iv)
        if spec.max_val is not None:
            iv = min(int(spec.max_val), iv)
        return iv
    fv = float(val)
    if spec.min_val is not None:
        fv = max(float(spec.min_val), fv)
    if spec.max_val is not None:
        fv = min(float(spec.max_val), fv)
    return round(fv, 2)


def _inactive_params(tid: str, merged: dict[str, Any]) -> set[str]:
    """Return parameters ignored by the template JS/builder in its current mode/tab/dist."""
    inactive: set[str] = set()
    if tid == "math_func_linear_quad_inv_v1":
        if merged.get("fn_type") != "linear":
            inactive.add("b")
    elif tid == "linalg_gram_schmidt_proj_v1":
        if merged.get("mode") == "gs":
            inactive.add("by")
    elif tid == "chem_electrochem_membrane_v1":
        if merged.get("mode") != "fuel_cell":
            inactive.add("medium")
    elif tid == "ucalc_deriv_tangent_mvt_v1":
        if merged.get("mode") == "deriv":
            inactive.update({"a", "b"})
        else:
            inactive.update({"x0", "h"})
    elif tid == "ucalc_riemann_rev_3d_v1":
        if merged.get("mode") == "riemann":
            inactive.add("axis_c")
        else:
            inactive.add("rule")
    elif tid == "ucalc_ode_slope_field_v1":
        if merged.get("mode") != "damped":
            inactive.add("zeta")
    elif tid == "prob_dist_family_explorer_v1":
        if merged.get("dist") in ("pois", "exp", "chi2", "t"):
            inactive.add("p2")
    elif tid == "hmath_deriv_param_v1":
        if merged.get("mode") in ("tangent", "cubic"):
            inactive.add("a")
    elif tid == "phys_j_motion_st_vt_graph_v1":
        if merged.get("mode") == "uniform":
            inactive.add("dv")
    elif tid == "ucalc_series_convergence_radius_v1":
        if merged.get("mode") == "power":
            inactive.add("p")
        else:
            inactive.add("x")
    elif tid == "chem_vsepr_crystal_cell_v1":
        if merged.get("tab") == "vsepr":
            inactive.add("cell")
        else:
            inactive.add("mol")
    elif tid == "chem_periodic_amphoteric_v1":
        if merged.get("tab") == "radius_i1":
            inactive.add("naoh")
    elif tid == "prob_ci_ht_duality_power_v1":
        if merged.get("tab") == "ci":
            inactive.add("delta")
    elif tid == "ucalc_taylor_approx_v1":
        inactive.add("zoom_cancel")
    elif tid == "phys_conveyor_plank_v1":
        v0 = float(merged.get("v0", 0.0))
        vb = float(merged.get("vb", 6.0))
        mu = max(0.05, float(merged.get("mu", 0.2)))
        L = float(merged.get("L", 10.0))
        a = mu * 10.0
        t_need = abs(vb - v0) / a
        sgn = 1.0 if vb >= v0 else -1.0
        x_need = v0 * t_need + 0.5 * sgn * a * t_need * t_need
        if L >= x_need:
            inactive.add("L")
    return inactive


def _apply_l1_rules(kc: dict[str, Any], tid: str) -> dict[str, Any]:
    """Layer 1: Deterministic semantic rule mapping for all 82 Kit v2 templates."""
    t = _kc_text(kc)
    tier = int(kc.get("difficulty_tier") or 2)
    kp = str(kc.get("kp_type") or "concept")
    dp: dict[str, Any] = {}

    # ── Junior Math (7) ───────────────────────────────────────────────────────
    if tid == "math_geom_svg_v1":
        if _has_any(t, "勾股", "弦图", "直角三角形三边"):
            dp["mode"] = "pythagoras"
        elif _has_any(t, "相似", "位似", "成比例"):
            dp["mode"] = "similarity"
            dp["k"] = _tier_pick(tier, (1.2, 1.5, 1.8, 2.0, 0.8))
        elif _has_any(t, "正弦", "余弦", "正切", "锐角三角", "解直角", "仰角", "俯角"):
            dp["mode"] = "trig"
            dp["angle"] = 30 if "30" in t else (60 if "60" in t else 45)
        else:
            dp["mode"] = "projection"
            dp["angle"] = _tier_pick(tier, (30, 40, 50, 55, 60))

    elif tid == "math_numline_abs_v1":
        if _has_any(t, "不等式", "解集", "取值范围", "不等"):
            dp["mode"] = "ineq"
            dp["a"] = -2 if tier <= 2 else -4
            dp["b"] = 3 if tier <= 2 else 5
        else:
            dp["mode"] = "abs"
            dp["x"] = _tier_pick(tier, (2.0, -3.0, 4.0, -5.0, 6.0))

    elif tid == "math_func_linear_quad_inv_v1":
        if _has_any(t, "反比例", "双曲线"):
            dp["fn_type"] = "inv"
            dp["k"] = -2.0 if _has_any(t, "二、四", "负", "减小") else 2.0
        elif _has_any(t, "二次", "抛物线", "顶点", "配方法"):
            dp["fn_type"] = "quad"
            dp["k"] = -1.5 if _has_any(t, "向下", "最大") else _tier_pick(tier, (0.8, 1.0, 1.5, 2.0, 2.5))
        elif _has_any(t, "一次", "正比例", "直线", "斜率", "截距"):
            dp["fn_type"] = "linear"
            dp["k"] = -1.5 if _has_any(t, "递减", "减小", "负") else 2.0
            dp["b"] = 1.0 if tier <= 2 else -2.0
        else:
            dp["fn_type"] = "coord"
            dp["k"] = _tier_pick(tier, (1.5, 2.0, -2.0, 3.0, -3.0))

    elif tid == "math_angle_parallel_v1":
        if _has_any(t, "角平分线", "平分"):
            dp["mode"] = "bisector"
        elif _has_any(t, "拐点", "折线", "猪蹄", "铅笔"):
            dp["mode"] = "bend"
        else:
            dp["mode"] = "fz_u"
        dp["angle"] = _tier_pick(tier, (45, 60, 75, 110, 125))

    elif tid == "math_cong_transform_v1":
        if _has_any(t, "展开", "三视图", "视图", "立体", "截面", "几何体"):
            dp["mode"] = "solid_net_view"
        elif _has_any(t, "旋转", "中心对称"):
            dp["mode"] = "rotation"
            dp["rot"] = _tier_pick(tier, (30, 45, 60, 75, 90))
        elif _has_any(t, "ssa", "边边角", "反例", "不能判定"):
            dp["mode"] = "ssa_counter"
        else:
            dp["mode"] = "general_path"
            dp["rot"] = 45 if _has_any(t, "对称", "翻折") else 30

    elif tid == "math_circle_tangent_v1":
        if _has_any(t, "相切", "切线", "切点"):
            dp["radius"] = 6
            dp["d"] = 6.0
        elif _has_any(t, "外离", "相离", "点在圆外"):
            dp["radius"] = 5
            dp["d"] = 9.0
        elif _has_any(t, "弦", "垂径", "圆周角", "相交", "弧"):
            dp["radius"] = 8
            dp["d"] = 5.0
        else:
            dp["radius"] = 7
            dp["d"] = 4.0

    elif tid == "math_stat_prob_tree_v1":
        dp["with_replacement"] = _has_any(t, "有放回", "放回") and not _has_any(t, "不放回")
        dp["n"] = _tier_pick(tier, (3, 4, 5, 6, 6))

    # ── Junior Physics (8) ────────────────────────────────────────────────────
    elif tid == "phys_measure_thermal_lab_v1":
        if _has_any(t, "沸腾", "沸点", "汽化"):
            dp["temp_c"] = 100
        elif _has_any(t, "冰", "熔化", "凝固", "晶体"):
            dp["temp_c"] = 0
        elif _has_any(t, "体温"):
            dp["temp_c"] = 37
        elif _has_any(t, "寒", "零下", "低温"):
            dp["temp_c"] = -10
        else:
            dp["temp_c"] = _tier_pick(tier, (20, 35, 50, 75, 90))
        if _has_any(t, "吸气"):
            dp["stroke"] = 1
        elif _has_any(t, "压缩"):
            dp["stroke"] = 2
        elif _has_any(t, "做功", "冲程", "热机"):
            dp["stroke"] = 3
        elif _has_any(t, "排气"):
            dp["stroke"] = 4

    elif tid == "phys_optics_wave_bench_v1":
        dp["f"] = 10
        if _has_any(t, "遮挡", "挡住", "一半"):
            dp["cover_half"] = True
            dp["u"] = 25
        elif _has_any(t, "放大镜", "正立", "虚像"):
            dp["u"] = 7
        elif _has_any(t, "投影", "幻灯", "倒立放大"):
            dp["u"] = 15
        elif _has_any(t, "照相", "缩小"):
            dp["u"] = 30
        elif _has_any(t, "等大", "二倍焦距"):
            dp["u"] = 20
        else:
            dp["u"] = _tier_pick(tier, (12, 18, 25, 32, 36))

    elif tid == "phys_mech_fbd_lever_v1":
        dp["n"] = _tier_pick(tier, (2, 3, 4, 4, 5))
        dp["push"] = 15 if _has_any(t, "摩擦", "推", "平衡") else 8

    elif tid == "phys_hydro_buoyancy_v1":
        if _has_any(t, "漂浮", "木块", "轮船"):
            dp["rho_obj"] = 0.6
        elif _has_any(t, "悬浮", "潜水"):
            dp["rho_obj"] = 1.0
        elif _has_any(t, "沉底", "下沉", "石块", "铁"):
            dp["rho_obj"] = 1.6
        else:
            dp["rho_obj"] = _tier_pick(tier, (0.7, 0.9, 1.1, 1.4, 1.8))
        dp["depth_cm"] = 24 if _has_any(t, "压强", "深度", "连通器") else 15

    elif tid == "phys_junior_circuit_em_v1":
        if _has_any(t, "断路", "开路"):
            dp["fault"] = "open_r0"
        elif _has_any(t, "短路"):
            dp["fault"] = "short_r0"
        else:
            dp["fault"] = "normal"
        dp["r_rh"] = _tier_pick(tier, (5, 10, 12, 15, 18))

    elif tid == "phys_j_motion_st_vt_graph_v1":
        if _has_any(t, "追及", "相遇"):
            dp["mode"] = "chase"
        elif _has_any(t, "变速", "加速", "平均速度"):
            dp["mode"] = "accel"
        else:
            dp["mode"] = "uniform"
        dp["t"] = _tier_pick(tier, (2.0, 3.0, 4.0, 4.5, 5.0))

    elif tid == "phys_j_energy_work_pulley_v1":
        if _has_any(t, "斜面"):
            dp["mode"] = "incline"
        elif _has_any(t, "摆", "动能", "势能", "机械能"):
            dp["mode"] = "pendulum"
        else:
            dp["mode"] = "pulley"
            dp["n"] = _tier_pick(tier, (2, 3, 3, 4, 4))

    elif tid == "phys_j_em_motor_generator_v1":
        if _has_any(t, "焦耳", "电热", "电功", "电功率"):
            dp["mode"] = "joule"
            dp["r_ohm"] = _tier_pick(tier, (4, 6, 8, 10, 12))
        elif _has_any(t, "发电", "感应"):
            dp["mode"] = "generator"
        else:
            dp["mode"] = "motor"
        dp["theta"] = 45 if tier <= 2 else 90

    # ── Junior Chemistry (8) ──────────────────────────────────────────────────
    elif tid == "jchem_micro_balance_v1":
        if _has_any(t, "高锰酸钾", "分解", "制氧"):
            dp["reaction_id"] = "kmno4"
            dp["c1"] = 2
            dp["c2"] = 1
            dp["c3"] = 1
        elif _has_any(t, "甲烷", "燃烧", "有机"):
            dp["reaction_id"] = "ch4_o2"
            dp["c1"] = 1
            dp["c2"] = 2
            dp["c3"] = 1
        else:
            dp["reaction_id"] = "h2_o2"
            dp["c1"] = 2
            dp["c2"] = 1
            dp["c3"] = 2

    elif tid == "jchem_solubility_curve_v1":
        if _has_any(t, "氢氧化钙", "熟石灰", "气体"):
            dp["solute"] = "Ca(OH)2"
        elif _has_any(t, "氯化钠", "食盐", "蒸发"):
            dp["solute"] = "NaCl"
        else:
            dp["solute"] = "KNO3"
        dp["temp_c"] = _tier_pick(tier, (20, 40, 50, 60, 70))

    elif tid == "jchem_gas_apparatus_v1":
        if _has_any(t, "二氧化碳", "co2", "碳酸钙"):
            dp["target_gas"] = "CO2"
            dp["ub_in"] = "long_in"
        elif _has_any(t, "氢", "h2"):
            dp["target_gas"] = "H2"
            dp["ub_in"] = "short_in"
        elif _has_any(t, "氨", "nh3"):
            dp["target_gas"] = "NH3"
            dp["ub_in"] = "short_in"
        else:
            dp["target_gas"] = "O2"
            dp["ub_in"] = "water_short_in" if _has_any(t, "排水") else "long_in"

    elif tid == "jchem_acid_base_salt_wheel_v1":
        if _has_any(t, "硫酸钡", "钡", "硫酸"):
            dp["pair"] = "BaCl2+H2SO4"
        elif _has_any(t, "铁", "红褐"):
            dp["pair"] = "FeCl3+NaOH"
        elif _has_any(t, "不能", "共存", "复分解"):
            dp["pair"] = "KNO3+NaCl"
        else:
            dp["pair"] = "CuSO4+NaOH"
        dp["drop_vol_ml"] = _tier_pick(tier, (5, 10, 15, 20, 25))

    elif tid == "jchem_metal_activity_rack_v1":
        dp["added_metal"] = "Fe" if _has_any(t, "铁", "fe", "亚铁") else "Zn"
        dp["added_mass_step"] = _tier_pick(tier, (1, 2, 3, 4, 5))

    elif tid == "jchem_atom_ion_valence_v1":
        if _has_any(t, "化合价", "化学式", "交叉"):
            dp["mode"] = "cross"
        elif _has_any(t, "离子", "得失", "阳离子", "阴离子"):
            dp["mode"] = "ion"
        else:
            dp["mode"] = "atom"
        dp["z"] = 17 if _has_any(t, "氯") else (12 if _has_any(t, "镁") else (8 if _has_any(t, "氧") else 11))

    elif tid == "jchem_combustion_carbon_cycle_v1":
        if _has_any(t, "碳", "二氧化碳", "一氧化碳", "温室"):
            dp["mode"] = "carbon"
        elif _has_any(t, "空气", "氧气", "红磷", "含量"):
            dp["mode"] = "o2"
        else:
            dp["mode"] = "fire"
        dp["temp"] = 240 if _has_any(t, "着火点", "高温", "燃烧") else 80

    elif tid == "jchem_separation_inference_flow_v1":
        if _has_any(t, "推断", "鉴别", "检验", "框图"):
            dp["mode"] = "infer"
        elif _has_any(t, "除杂", "提纯"):
            dp["mode"] = "purify"
        else:
            dp["mode"] = "filter"
        dp["step"] = _tier_pick(tier, (1, 2, 3, 4, 4))

    # ── High School Math (6) ──────────────────────────────────────────────────
    elif tid == "hmath_trig_wave_v1":
        dp["path"] = "scale_first" if _has_any(t, "先伸缩", "周期", "omega") else "shift_first"
        dp["A"] = _tier_pick(tier, (1.0, 2.0, 2.5, 1.5, 3.0))
        dp["omega"] = 2.0 if tier <= 2 else 3.0

    elif tid == "hmath_exp_log_inv_v1":
        dp["a"] = 0.5 if _has_any(t, "0<a<1", "减函数", "底数小于1") else 2.0
        dp["show_pow"] = _has_any(t, "幂函数")
        dp["show_diag"] = _has_any(t, "反函数", "对称", "对数") or not dp["show_pow"]

    elif tid == "hmath_conic_ecc_v1":
        if _has_any(t, "双曲线", "渐近线"):
            dp["e"] = 1.5
        elif _has_any(t, "抛物线", "准线"):
            dp["e"] = 1.0
        else:
            dp["e"] = 0.65
        if _has_any(t, "弦", "联立", "韦达", "直线"):
            dp["k"] = 1.0
            dp["m"] = 0.5

    elif tid == "hmath_space_vec_3d_v1":
        dp["flip_n"] = _has_any(t, "二面角", "法向量", "钝角", "互补")
        dp["line_ang"] = _tier_pick(tier, (30, 45, 55, 65, 70))
        dp["yaw"] = 35 if kp == "concept" else 50

    elif tid == "hmath_deriv_param_v1":
        if _has_any(t, "切线", "公切"):
            dp["mode"] = "tangent"
        elif _has_any(t, "三次", "极值", "零点"):
            dp["mode"] = "cubic"
        else:
            dp["mode"] = "param"
        dp["a"] = _tier_pick(tier, (0.5, 1.0, -0.5, 1.5, 2.0))

    elif tid == "hmath_normal_hist_v1":
        if _has_any(t, "正态", "3σ", "bell", "标准正态", "对称性"):
            dp["mode"] = "normal"
            dp["k_sigma"] = 2 if _has_any(t, "2σ", "95%") else (3 if _has_any(t, "3σ", "99%") else 1)
            dp["mu"] = 0.5 if tier >= 3 else 0.0
        else:
            dp["mode"] = "hist"
            dp["p_pct"] = 75 if _has_any(t, "四分位", "75") else (80 if _has_any(t, "80") else 50)

    # ── High School Physics (9) ───────────────────────────────────────────────
    elif tid == "phys_fbd_incline_v1":
        dp["mode"] = "triangle" if _has_any(t, "动态平衡", "矢量三角形", "拉密", "三力") else "incline"
        dp["theta"] = _tier_pick(tier, (30, 37, 45, 53, 30))
        dp["mu"] = 0.0 if _has_any(t, "光滑") else 0.25

    elif tid == "phys_circuit_ohm_v1":
        if _has_any(t, "外接"):
            dp["meter_mode"] = "er_out" if _has_any(t, "误差") else "outer"
        elif _has_any(t, "内接"):
            dp["meter_mode"] = "er_in" if _has_any(t, "误差") else "inner"
        else:
            dp["meter_mode"] = "ideal"
        dp["emf"] = _tier_pick(tier, (6.0, 12.0, 15.0, 18.0, 24.0))

    elif tid == "phys_conveyor_plank_v1":
        if _has_any(t, "木板", "滑块", "板块"):
            dp["v0"] = 6.0
            dp["vb"] = 2.0
        else:
            dp["v0"] = 0.0
            dp["vb"] = _tier_pick(tier, (4.0, 6.0, 7.0, 8.0, 9.0))
        dp["mu"] = 0.25 if tier >= 3 else 0.20

    elif tid == "phys_projectile_circle_v1":
        if _has_any(t, "天体", "万有引力", "卫星", "宇宙速度", "开普勒"):
            dp["mode"] = "orbit"
        elif _has_any(t, "轻杆", "杆"):
            dp["mode"] = "rod"
        elif _has_any(t, "绳", "圆周", "向心", "最高点"):
            dp["mode"] = "rope"
        else:
            dp["mode"] = "proj"
        dp["v0"] = _tier_pick(tier, (6.0, 8.0, 10.0, 12.0, 14.0))

    elif tid == "phys_collision_mom_energy_v1":
        if _has_any(t, "完全非弹性", "共速", "嵌入"):
            dp["e"] = 0.0
        elif _has_any(t, "非弹性") and not _has_any(t, "弹性碰撞"):
            dp["e"] = 0.5
        else:
            dp["e"] = 1.0
        if _has_any(t, "反冲", "爆炸", "人船"):
            dp["v2"] = -2.0
        dp["m1"] = _tier_pick(tier, (2.0, 4.0, 5.0, 6.0, 3.0))

    elif tid == "phys_mag_boundary_circle_v1":
        if _has_any(t, "圆形", "磁聚焦", "磁发散"):
            dp["bound"] = "circle"
        elif _has_any(t, "平行", "有界", "条形", "矩形"):
            dp["bound"] = "parallel"
        else:
            dp["bound"] = "single"
        dp["mode"] = "rotate" if _has_any(t, "旋转圆", "方向变化") else "scale"
        dp["alpha"] = _tier_pick(tier, (30, 45, 53, 60, 37))

    elif tid == "phys_em_rod_coupled_v1":
        if _has_any(t, "双棒", "双杆"):
            dp["mode"] = "double"
        elif _has_any(t, "电容"):
            dp["mode"] = "cap"
        elif _has_any(t, "滑行", "无外力", "初速度"):
            dp["mode"] = "coast"
        else:
            dp["mode"] = "pull"
        dp["B"] = _tier_pick(tier, (0.5, 1.0, 1.2, 1.5, 2.0))

    elif tid == "phys_wave_optics_shift_v1":
        if _has_any(t, "热力学", "内能", "气缸", "气体", "分子", "热"):
            dp["tab"] = "thermo"
        elif _has_any(t, "折射", "全反射", "干涉", "衍射", "光"):
            dp["tab"] = "optics"
            dp["inc_deg"] = _tier_pick(tier, (30, 40, 45, 55, 60))
        else:
            dp["tab"] = "wave"
            dp["dir"] = "left" if _has_any(t, "向左", "负方向") else "right"

    elif tid == "phys_electrostatic_cap_v1":
        dp["mode"] = "field" if _has_any(t, "电场", "电势", "等势", "库仑", "带电粒子") else "cap"
        dp["conn"] = "U_const" if _has_any(t, "接通", "恒压", "电压不变") else "Q_const"
        dp["d_mm"] = _tier_pick(tier, (2, 4, 6, 8, 10))

    # ── High School Chemistry (9) ─────────────────────────────────────────────
    elif tid == "chem_equilibrium_v1":
        if _has_any(t, "恒容", "定容"):
            dp["inert"] = "const_V"
        elif _has_any(t, "恒压", "定压"):
            dp["inert"] = "const_P"
        else:
            dp["inert"] = "none"
        dp["delta_h"] = 92.0 if _has_any(t, "吸热") else -92.0
        dp["k"] = _tier_pick(tier, (2.0, 4.0, 8.0, 12.0, 20.0))

    elif tid == "chem_redox_stepper_v1":
        if _has_any(t, "歧化", "归中"):
            dp["bridge"] = "disprop"
        elif _has_any(t, "单线桥"):
            dp["bridge"] = "single"
        else:
            dp["bridge"] = "double"
        if _has_any(t, "酸性", "h+", "硫酸", "硝酸"):
            dp["medium"] = "acid"
        elif _has_any(t, "碱性", "oh-", "强碱"):
            dp["medium"] = "base"
        else:
            dp["medium"] = "neutral"

    elif tid == "chem_aqueous_delta_ph_v1":
        if _has_any(t, "草酸", "二元"):
            dp["acid"] = "H2C2O4"
        elif _has_any(t, "碳酸", "hco3"):
            dp["acid"] = "H2CO3"
        else:
            dp["acid"] = "CH3COOH"
        if _has_any(t, "碱", "水解", "naoh"):
            dp["ph"] = 9.0
        elif _has_any(t, "中性", "kw", "水的电离"):
            dp["ph"] = 7.0
        else:
            dp["ph"] = 4.5

    elif tid == "chem_electrochem_membrane_v1":
        if _has_any(t, "双极膜"):
            dp["mode"] = "bipolar"
        elif _has_any(t, "氯碱", "电解", "精炼", "电镀"):
            dp["mode"] = "chlor_alkali"
        elif _has_any(t, "燃料"):
            dp["mode"] = "fuel_cell"
        else:
            dp["mode"] = "salt_bridge"
        dp["medium"] = "acid" if _has_any(t, "酸", "质子") else "base"

    elif tid == "chem_vsepr_crystal_cell_v1":
        if _has_any(t, "晶胞", "晶体", "配位", "密度", "均摊", "离子键", "金属键", "晶格"):
            dp["tab"] = "crystal"
            if _has_any(t, "cscl", "氯化铯"):
                dp["cell"] = "CsCl"
            elif _has_any(t, "caf2", "萤石"):
                dp["cell"] = "CaF2"
            elif _has_any(t, "金刚石", "碳化硅", "共价晶体"):
                dp["cell"] = "diamond"
            elif _has_any(t, "干冰", "分子晶体", "范德华", "氢键"):
                dp["cell"] = "dry_ice"
            elif _has_any(t, "六方", "金属", "堆积"):
                dp["cell"] = "hex"
            else:
                dp["cell"] = "NaCl"
        else:
            dp["tab"] = "vsepr"
            if _has_any(t, "甲烷", "ch4", "正四面体", "sp3"):
                dp["mol"] = "CH4"
            elif _has_any(t, "水", "h2o", "v形", "孤对"):
                dp["mol"] = "H2O"
            elif _has_any(t, "bf3", "平面三角", "co3", "no3", "so3", "离域", "sp2"):
                dp["mol"] = "BF3"
            elif _has_any(t, "so2", "二氧化硫"):
                dp["mol"] = "SO2"
            elif _has_any(t, "co2", "直线", "sp", "n2", "炔"):
                dp["mol"] = "CO2"
            else:
                dp["mol"] = "NH3"

    elif tid == "chem_gas_apparatus_chain_v1":
        if _has_any(t, "氨", "nh3"):
            dp["gas"] = "NH3"
            dp["dryer"] = "soda_lime"
        elif _has_any(t, "二氧化硫", "so2"):
            dp["gas"] = "SO2"
        elif _has_any(t, "一氧化氮", "no"):
            dp["gas"] = "NO"
        elif _has_any(t, "乙烯", "c2h4"):
            dp["gas"] = "C2H4"
        elif _has_any(t, "二氧化碳", "co2"):
            dp["gas"] = "CO2"
        else:
            dp["gas"] = "Cl2"
        dp["order"] = "dry_first" if _has_any(t, "先干燥") else "purify_first"
        dp["tail"] = "funnel" if _has_any(t, "防倒吸", "尾气") else "direct"
        if _has_any(t, "短进", "向上", "密度小"):
            dp["tube"] = "short_in"
        elif kp == "procedure":
            dp["tube"] = "long_in"
        elif kp == "design":
            dp["dryer"] = "CaCl2" if "dryer" not in dp else dp["dryer"]

    elif tid == "chem_industrial_flow_ksp_v1":
        dp["oxidize_fe2"] = _has_any(t, "氧化", "fe2+", "双氧水", "h2o2", "氯水")
        dp["ph"] = _tier_pick(tier, (3.2, 4.0, 5.2, 6.5, 8.0))

    elif tid == "chem_periodic_amphoteric_v1":
        if _has_any(t, "铝", "两性", "al", "偏铝酸"):
            dp["tab"] = "amphoteric_al"
            dp["naoh"] = _tier_pick(tier, (1.0, 2.0, 3.0, 4.0, 4.5))
        else:
            dp["tab"] = "radius_i1"
            if _has_any(t, "o2-", "氧"):
                dp["species"] = "O2-"
            elif _has_any(t, "f-", "氟"):
                dp["species"] = "F-"
            elif _has_any(t, "mg", "镁"):
                dp["species"] = "Mg2+"
            elif _has_any(t, "al", "铝"):
                dp["species"] = "Al3+"
            else:
                dp["species"] = "Na+"

    elif tid == "chem_organic_func_isomer_v1":
        if _has_any(t, "合成", "路线", "逆合成"):
            dp["mode"] = "retrosynth"
        elif _has_any(t, "同分异构", "核磁", "氢谱", "手性"):
            dp["mode"] = "isomer_nmr"
        else:
            dp["mode"] = "func_stoich"
        if _has_any(t, "油脂", "皂化"):
            dp["preset"] = "lipid"
        elif _has_any(t, "阿司匹林", "水杨酸"):
            dp["preset"] = "aspirin"
        elif _has_any(t, "醛", "肉桂"):
            dp["preset"] = "cinnamaldehyde"
        else:
            dp["preset"] = "phenol_ester"

    # ── High School Biology (7) ───────────────────────────────────────────────
    elif tid == "bio_punnett_pedigree_v1":
        if _has_any(t, "伴x", "伴性", "红绿色盲", "血友", "系谱"):
            dp["mode"] = "xlinked"
        elif _has_any(t, "致死"):
            dp["mode"] = "lethal"
        elif _has_any(t, "分离", "单基因", "一对"):
            dp["mode"] = "mono"
        else:
            dp["mode"] = "monohybrid"
        dp["mate"] = "random" if _has_any(t, "自由交配", "随机交配") else "self"
        if _has_any(t, "9:7", "9∶7"):
            dp["epi"] = "97"
        elif _has_any(t, "12:3:1"):
            dp["epi"] = "1231"
        elif _has_any(t, "15:1"):
            dp["epi"] = "151"
        elif _has_any(t, "9:3:3:1", "自由组合"):
            dp["epi"] = "9331"
        else:
            dp["epi"] = "none"

    elif tid == "bio_photo_resp_v1":
        if _has_any(t, "缺镁", "叶绿素"):
            dp["perturb"] = "mg_def"
        elif _has_any(t, "停止光照", "黑暗", "遮光"):
            dp["perturb"] = "light_off"
            dp["light"] = 0
        elif _has_any(t, "co2升高", "增加co2"):
            dp["perturb"] = "co2_up"
        elif _has_any(t, "停止co2", "无co2"):
            dp["perturb"] = "co2_off"
        else:
            dp["perturb"] = "normal"
            dp["light"] = _tier_pick(tier, (40, 60, 75, 85, 95))
            if _has_any(t, "呼吸"):
                dp["resp"] = 12

    elif tid == "bio_action_potential_v1":
        if _has_any(t, "突触前"):
            dp["galv_pos"] = "syn_pre"
        elif _has_any(t, "突触"):
            dp["galv_pos"] = "syn_post"
        elif _has_any(t, "偏转", "电流计", "电流表"):
            dp["galv_pos"] = "axon_off"
        else:
            dp["galv_pos"] = "axon_mid"
        dp["stim"] = _tier_pick(tier, (35, 55, 65, 75, 85))

    elif tid == "bio_cell_division_sync_v1":
        dp["div_type"] = "mitosis" if _has_any(t, "有丝分裂") else "meiosis"
        if _has_any(t, "前期"):
            dp["stage"] = 2
        elif _has_any(t, "中期"):
            dp["stage"] = 3
        elif _has_any(t, "后期"):
            dp["stage"] = 4
        elif _has_any(t, "末期", "子细胞"):
            dp["stage"] = 6
        else:
            dp["stage"] = _tier_pick(tier, (1, 2, 4, 5, 7))

    elif tid == "bio_dna_pcr_sim_v1":
        dp["mode"] = "pcr" if _has_any(t, "pcr", "扩增", "引物") else "dna_rep"
        dp["cycles"] = _tier_pick(tier, (2, 3, 4, 4, 5))

    elif tid == "bio_homeostasis_loop_v1":
        if _has_any(t, "血糖", "胰岛素", "胰高血糖素"):
            dp["tab"] = "glucose"
            dp["perturb"] = "high_sugar"
        elif _has_any(t, "水盐", "渗透压", "抗利尿", "肾小管"):
            dp["tab"] = "water_salt"
            dp["perturb"] = "dehydrate"
        else:
            dp["tab"] = "thyroid"
            if _has_any(t, "垂体"):
                dp["perturb"] = "no_pituitary"
            elif _has_any(t, "碘"):
                dp["perturb"] = "no_iodine"
            elif _has_any(t, "甲亢", "过多"):
                dp["perturb"] = "excess_th"
            else:
                dp["perturb"] = "normal"

    elif tid == "bio_plasmid_digest_gel_v1":
        if _has_any(t, "单酶"):
            dp["enzymes"] = "EcoRI_single"
        elif _has_any(t, "hindiii"):
            dp["enzymes"] = "EcoRI+HindIII"
        elif _has_any(t, "smai"):
            dp["enzymes"] = "BamHI+SmaI"
        else:
            dp["enzymes"] = "EcoRI+BamHI"

    # ── University Calculus (12) ──────────────────────────────────────────────
    elif tid == "ucalc_eps_delta_v1":
        if _has_any(t, "跳跃", "左右极限"):
            dp["fn_mode"] = "jump"
        elif _has_any(t, "可去", "间断", "去心"):
            dp["fn_mode"] = "removable"
        else:
            dp["fn_mode"] = "linear"
        dp["eps"] = _tier_pick(tier, (0.50, 0.35, 0.25, 0.15, 0.10))

    elif tid == "ucalc_taylor_approx_v1":
        if _has_any(t, "ln", "对数"):
            dp["fn"] = "ln1p"
        elif _has_any(t, "exp", "e^x", "指数"):
            dp["fn"] = "exp"
        elif _has_any(t, "cos", "余弦"):
            dp["fn"] = "cos"
        else:
            dp["fn"] = "sin"
        dp["order"] = _tier_pick(tier, (2, 3, 4, 5, 6))
        if _has_any(t, "0/0", "抵消", "等价无穷小"):
            dp["zoom_cancel"] = True

    elif tid == "ucalc_riemann_rev_3d_v1":
        if _has_any(t, "柱壳", "绕y轴"):
            dp["mode"] = "shell"
        elif _has_any(t, "旋转", "体积", "圆盘", "垫圈"):
            dp["mode"] = "washer"
        else:
            dp["mode"] = "riemann"
        dp["n"] = _tier_pick(tier, (6, 8, 12, 16, 24))

    elif tid == "ucalc_double_int_polar_v1":
        if _has_any(t, "极坐标", "圆域"):
            dp["scan"] = "polar"
        elif _has_any(t, "y型", "先x后y"):
            dp["scan"] = "y_type"
        else:
            dp["scan"] = "x_type"
        if _has_any(t, "圆环"):
            dp["region"] = "annulus"
        elif _has_any(t, "抛物线"):
            dp["region"] = "parabola"
        elif _has_any(t, "三角"):
            dp["region"] = "triangle"
        else:
            dp["region"] = "ecc_circle"

    elif tid == "ucalc_grad_contour_v1":
        if _has_any(t, "鞍点", "马鞍"):
            dp["surface"] = "saddle"
        elif _has_any(t, "切圆", "等高线"):
            dp["surface"] = "tangent_circle"
        else:
            dp["surface"] = "paraboloid"
        dp["alpha"] = _tier_pick(tier, (30, 45, 60, 120, 150))

    elif tid == "ucalc_green_gauss_hole_v1":
        if _has_any(t, "高斯", "散度", "通量", "曲面积分"):
            dp["scene"] = "gauss_cap"
        elif _has_any(t, "奇点", "挖洞", "原点"):
            dp["scene"] = "origin_hole"
        elif _has_any(t, "补线", "封闭"):
            dp["scene"] = "gap_close"
        else:
            dp["scene"] = "simply_conn"
        dp["eps"] = _tier_pick(tier, (0.45, 0.35, 0.30, 0.25, 0.20))

    elif tid == "ucalc_deriv_tangent_mvt_v1":
        if _has_any(t, "罗尔"):
            dp["mode"] = "rolle"
        elif _has_any(t, "柯西"):
            dp["mode"] = "cauchy"
        elif _has_any(t, "拉格朗日", "中值"):
            dp["mode"] = "lagrange"
        else:
            dp["mode"] = "deriv"
        dp["a"] = -1.0 if tier <= 2 else -1.2
        dp["b"] = 1.6 if tier <= 2 else 2.0

    elif tid == "ucalc_antideriv_ftc_area_v1":
        if _has_any(t, "换元", "分部"):
            dp["mode"] = "subst"
        elif _has_any(t, "原函数", "不定积分", "族"):
            dp["mode"] = "family"
        else:
            dp["mode"] = "ftc"
        dp["x"] = _tier_pick(tier, (1.2, 1.6, 2.0, 2.2, 2.5))

    elif tid == "ucalc_ode_slope_field_v1":
        if _has_any(t, "二阶", "特征方程", "阻尼", "齐次", "特解"):
            dp["mode"] = "damped"
        elif _has_any(t, "logistic", "伯努利"):
            dp["mode"] = "logistic"
        elif _has_any(t, "一阶线性", "常数变易"):
            dp["mode"] = "linear"
        else:
            dp["mode"] = "separable"
        dp["y0"] = _tier_pick(tier, (0.5, 1.0, 1.5, -0.5, 2.0))

    elif tid == "ucalc_space_surface_quadric_v1":
        if _has_any(t, "椭球", "球面"):
            dp["surface"] = "ellipsoid"
        elif _has_any(t, "单叶"):
            dp["surface"] = "hyper1"
        elif _has_any(t, "双叶"):
            dp["surface"] = "hyper2"
        else:
            dp["surface"] = "saddle"
        dp["alpha"] = _tier_pick(tier, (25, 35, 45, 55, 65))

    elif tid == "ucalc_multivar_tangent_extrema_v1":
        if _has_any(t, "拉格朗日", "条件极值"):
            dp["mode"] = "lagrange"
        elif _has_any(t, "极值", "驻点", "黑塞"):
            dp["mode"] = "extrema"
        else:
            dp["mode"] = "tangent"
        dp["x0"] = _tier_pick(tier, (0.6, 0.9, 1.1, -0.8, 1.3))

    elif tid == "ucalc_series_convergence_radius_v1":
        if _has_any(t, "交错", "莱布尼茨", "绝对收敛"):
            dp["mode"] = "alternating"
        elif _has_any(t, "幂级数", "收敛半径", "阿贝尔", "傅里叶"):
            dp["mode"] = "power"
        else:
            dp["mode"] = "p_series"
        dp["n"] = _tier_pick(tier, (6, 10, 14, 18, 20))

    # ── University Linear Algebra (8) ─────────────────────────────────────────
    elif tid == "linalg_transform_det_v1":
        if _has_any(t, "奇异值", "svd"):
            dp["mode"] = "svd"
        elif _has_any(t, "交换", "ab", "乘积"):
            dp["mode"] = "ab_ba"
        elif _has_any(t, "三阶", "体积", "三维"):
            dp["mode"] = "3d_cube"
        else:
            dp["mode"] = "2d_det"
        dp["a"] = _tier_pick(tier, (1.5, 2.0, 1.2, -1.5, 2.2))

    elif tid == "linalg_gauss_rref_stepper_v1":
        dp["mode"] = "inv_ae" if _has_any(t, "逆矩阵", "初等行变换求逆", "ae") else "solve_ab"
        base_step = 1 if kp == "concept" else (3 if kp == "procedure" else 4)
        dp["step"] = min(5, base_step + (1 if tier >= 4 else 0))

    elif tid == "linalg_four_subspaces_v1":
        dp["view"] = "span_3d" if _has_any(t, "三维", "张成", "线性相关", "基") else "strang"
        dp["m"] = 3
        dp["n"] = 4 if tier >= 3 else 3
        dp["r"] = 2 if tier <= 3 else 3

    elif tid == "linalg_eigen_power_iter_v1":
        if _has_any(t, "复特征", "旋转"):
            dp["preset"] = "complex_rot"
        elif _has_any(t, "不可对角化", "亏损", "重特征"):
            dp["preset"] = "shear_defective"
        elif _has_any(t, "对称", "正交"):
            dp["preset"] = "sym_ortho"
        else:
            dp["preset"] = "oblique"
        dp["k_iter"] = _tier_pick(tier, (1, 2, 3, 4, 6))

    elif tid == "linalg_quad_conic_axes_v1":
        dp["tx_mode"] = "congruence" if _has_any(t, "合同", "配方法", "惯性") else "ortho"
        dp["a11"] = _tier_pick(tier, (2.0, 2.5, 1.5, -2.0, 3.0))

    elif tid == "linalg_det_cofactor_volume_v1":
        if _has_any(t, "余子式", "展开", "范德蒙", "拉普拉斯"):
            dp["mode"] = "cofactor"
        elif _has_any(t, "倍加", "初等变换", "性质"):
            dp["mode"] = "shear"
        else:
            dp["mode"] = "volume"
        dp["k"] = _tier_pick(tier, (1.0, 1.2, 1.5, -1.5, 2.0))

    elif tid == "linalg_block_matrix_inverse_v1":
        if _has_any(t, "伴随"):
            dp["mode"] = "adj"
        elif _has_any(t, "反对角", "副对角"):
            dp["mode"] = "anti_inv"
        elif _has_any(t, "对角"):
            dp["mode"] = "diag_inv"
        else:
            dp["mode"] = "mul"
        dp["step"] = _tier_pick(tier, (1, 2, 3, 4, 4))

    elif tid == "linalg_gram_schmidt_proj_v1":
        dp["mode"] = "lstsq" if _has_any(t, "最小二乘", "超定", "投影") else "gs"
        dp["theta"] = _tier_pick(tier, (40, 52, 65, 80, 110))

    # ── University Probability & Statistics (5 existing + 3 G2) ───────────────
    elif tid == "prob_bayes_rect_v1":
        if _has_any(t, "产品", "次品", "机器", "工厂"):
            dp["preset"] = "machine_defect"
            dp["prior"] = 5.0
            dp["tpr"] = 95.0
            dp["fpr"] = 4.0
        elif _has_any(t, "邮件", "垃圾"):
            dp["preset"] = "spam_filter"
            dp["prior"] = 20.0
            dp["tpr"] = 96.0
            dp["fpr"] = 2.0
        else:
            dp["preset"] = "rare_disease"
            dp["prior"] = 1.0
            dp["tpr"] = 99.0
            dp["fpr"] = 5.0

    elif tid == "prob_dist_family_explorer_v1":
        if _has_any(t, "卡方", "chi"):
            dp["dist"] = "chi2"
            dp["p1"] = 5.0
        elif _has_any(t, "t分布"):
            dp["dist"] = "t"
            dp["p1"] = 8.0
        elif _has_any(t, "f分布"):
            dp["dist"] = "f"
            dp["p1"] = 4.0
            dp["p2"] = 8.0
        elif _has_any(t, "泊松"):
            dp["dist"] = "pois"
            dp["p1"] = 3.0
        elif _has_any(t, "二项", "伯努利"):
            dp["dist"] = "binom"
            dp["p1"] = 10.0
            dp["p2"] = 0.4
        elif _has_any(t, "指数", "无记忆"):
            dp["dist"] = "exp"
            dp["p1"] = 1.5
        else:
            dp["dist"] = "norm"
            dp["p1"] = 0.0
            dp["p2"] = 1.0
        if _has_any(t, "双侧"):
            dp["tail"] = "two"
        elif _has_any(t, "左侧", "下分位"):
            dp["tail"] = "left"

    elif tid == "prob_2d_slice_marginal_v1":
        if _has_any(t, "卷积", "z=x+y", "和的分布", "独立和"):
            dp["mode"] = "conv_sum"
        elif _has_any(t, "矩形", "独立"):
            dp["mode"] = "rect_indep"
        elif _has_any(t, "梯形"):
            dp["mode"] = "trapezoid"
        else:
            dp["mode"] = "triangle"
        dp["axis"] = "fy" if _has_any(t, "边缘密度f_y", "对y", "f_y") else "fx"

    elif tid == "prob_clt_sampling_sim_v1":
        if _has_any(t, "伯努利", "0-1", "二项", "频率"):
            dp["pop"] = "bernoulli"
        elif _has_any(t, "均匀"):
            dp["pop"] = "uniform"
        elif _has_any(t, "双峰"):
            dp["pop"] = "bimodal"
        else:
            dp["pop"] = "exp_skew"
        dp["n"] = _tier_pick(tier, (5, 10, 20, 30, 40))

    elif tid == "prob_ci_ht_duality_power_v1":
        dp["tab"] = "ht" if _has_any(t, "检验", "功效", "两类错误", "拒绝域", "p值", "显著") else "ci"
        if _has_any(t, "99%", "0.01"):
            dp["conf"] = 99
            dp["alpha"] = 0.01
        elif _has_any(t, "90%", "0.10"):
            dp["conf"] = 90
            dp["alpha"] = 0.10
        else:
            dp["conf"] = 95
            dp["alpha"] = 0.05

    elif tid == "prob_expectation_variance_balance_v1":
        if _has_any(t, "柯西", "绝对收敛", "期望不存在"):
            dp["mode"] = "variance_inertia"
            dp["preset"] = "cauchy_diverge"
        elif _has_any(t, "切比雪夫", "chebyshev", "马尔可夫", "尾界"):
            dp["mode"] = "chebyshev"
            dp["k_sigma"] = _tier_pick(tier, (1.5, 2.0, 2.5, 3.0, 3.2))
        elif _has_any(t, "协方差", "相关", "投资组合", "对冲", "和差方差"):
            dp["mode"] = "covariance"
            if _has_any(t, "对冲", "负相关"):
                dp["preset"] = "portfolio_hedge"
                dp["rho"] = -0.65
            elif _has_any(t, "不相关", "独立", "二次"):
                dp["preset"] = "quadratic_uncorr"
                dp["rho"] = 0.0
            else:
                dp["rho"] = 0.60
        elif _has_any(t, "原点矩", "中心矩", "偏度", "二阶矩"):
            dp["mode"] = "moments"
            dp["preset"] = "skew_right"
            dp["skew"] = 0.5
        elif _has_any(t, "方差", "标准差", "均方", "线性变换"):
            dp["mode"] = "variance_inertia"
            dp["sigma"] = _tier_pick(tier, (0.8, 1.0, 1.3, 1.6, 2.0))
        else:
            dp["mode"] = "discrete_balance"
            dp["mu"] = _tier_pick(tier, (0.0, 0.5, -0.5, 1.0, -1.0))

    elif tid == "prob_mle_mom_estimator_v1":
        if _has_any(t, "一致", "相合", "样本量", "大样本", "贝塞尔", "n-1"):
            dp["mode"] = "consistency"
            dp["bias"] = "biased" if _has_any(t, "有偏", "除以n") else "unbiased"
        elif _has_any(t, "均方误差", "mse", "有效", "无偏性", "信息"):
            dp["mode"] = "criteria_target"
        elif _has_any(t, "矩估计", "mom"):
            dp["mode"] = "mom_vs_mle"
        else:
            dp["mode"] = "mle_curve"
        if _has_any(t, "均匀", "u(0"):
            dp["dist"] = "uniform"
        elif _has_any(t, "指数"):
            dp["dist"] = "exponential"
        elif _has_any(t, "泊松"):
            dp["dist"] = "poisson"
        elif _has_any(t, "伯努利", "二项", "0-1"):
            dp["dist"] = "bernoulli"
        else:
            dp["dist"] = "normal"
        dp["n_sample"] = _tier_pick(tier, (10, 20, 30, 40, 60))

    elif tid == "prob_anova_regression_ols_v1":
        if _has_any(t, "anova", "方差分析", "单因素", "双因素", "交互效应", "组间"):
            dp["mode"] = "anova_1way"
            if _has_any(t, "等均值", "h0", "无重复"):
                dp["preset"] = "anova_equal_means"
                dp["group_gap"] = 0.3
            else:
                dp["group_gap"] = _tier_pick(tier, (0.8, 1.2, 1.6, 2.0, 2.4))
        elif _has_any(t, "杠杆", "异常", "置信区间", "预测区间", "区间"):
            dp["mode"] = "leverage"
            if _has_any(t, "异常", "杠杆"):
                dp["preset"] = "outlier_leverage"
                dp["outlier_y"] = 2.0
        elif _has_any(t, "sst", "ssr", "决定系数", "r^2", "r²", "正交分解", "残差"):
            dp["mode"] = "r2_decomp"
        else:
            dp["mode"] = "ols_residuals"
            if _has_any(t, "非线性", "指数", "幂"):
                dp["preset"] = "nonlinear_trap"
            elif _has_any(t, "异方差", "噪声"):
                dp["preset"] = "noisy"
                dp["noise"] = 1.2
        if _has_any(t, "0.01", "1%"):
            dp["alpha_pct"] = 1
        elif _has_any(t, "0.10", "10%"):
            dp["alpha_pct"] = 10

    # Guarantee at least 1 non-decorative key is always present in dp
    schema = PARAM_SCHEMAS[tid]
    dec_keys = DECORATIVE_KEYS.get(tid, frozenset())
    if not any(k not in dec_keys for k in dp):
        for name, spec in schema.items():
            if name not in dec_keys:
                dp[name] = spec.default
                break

    # Subtle semantic differentiation by kp_type / misconception focus for L1 rules
    # so concept vs procedure vs design KCs map to distinct pedagogical setups
    mc0 = str((kc.get("misconception_codes") or [""])[0]).lower()
    if kp == "procedure":
        if "step" in schema and "step" not in dp:
            dp["step"] = min(int(schema["step"].max_val or 4), int(schema["step"].default) + 1)
        elif "dt" in schema and "dt" not in dp:
            dp["dt"] = 0.5
        elif "h" in schema and "h" not in dp and tid == "ucalc_deriv_tangent_mvt_v1":
            dp["h"] = 0.4
        elif "x0" in schema and "x0" not in dp:
            dp["x0"] = _round_param(schema["x0"], float(schema["x0"].default) + 0.3)
        elif "rot" in schema and "rot" not in dp:
            dp["rot"] = 30
        elif "n_idx" in schema and "n_idx" not in dp and dp.get("tab") == "optics":
            dp["n_idx"] = 1.6
    elif kp == "design":
        if "step" in schema and "step" not in dp:
            dp["step"] = int(schema["step"].max_val or 4)
        elif "dt" in schema and "dt" not in dp:
            dp["dt"] = 0.75
        elif "x0" in schema and "x0" not in dp:
            dp["x0"] = _round_param(schema["x0"], float(schema["x0"].default) - 0.4)
        elif "rot" in schema and "rot" not in dp:
            dp["rot"] = 75
        elif "delta" in schema and "delta" not in dp and tid == "prob_ci_ht_duality_power_v1":
            dp["delta"] = 1.2
        elif "sigma" in schema and "sigma" not in dp:
            dp["sigma"] = _round_param(schema["sigma"], float(schema["sigma"].default) + 0.4)

    if tid == "chem_redox_stepper_v1":
        if "oxid" in mc0 or _has_any(t, "氧化剂", "还原剂", "强弱", "制备", "胶体"):
            dp["bridge"] = "single" if dp.get("bridge") == "double" else dp["bridge"]
        elif _has_any(t, "转化", "二维图", "价态", "电子转移", "离子"):
            dp["bridge"] = "disprop" if dp.get("bridge") == "double" else dp["bridge"]
        if kp == "design" and dp.get("medium") == "neutral":
            dp["medium"] = "acid"
        elif kp == "procedure" and dp.get("medium") == "neutral":
            dp["medium"] = "base"
        elif tier >= 3 and dp.get("medium") == "neutral":
            dp["medium"] = "acid" if tier == 3 else "base"

    if tid == "chem_organic_func_isomer_v1":
        if _has_any(t, "油脂", "皂化", "酯", "酚"):
            dp["preset"] = "lipid" if _has_any(t, "油脂", "皂化") else "phenol_ester"
        elif _has_any(t, "阿司匹林", "水杨酸", "羧酸"):
            dp["preset"] = "aspirin"
        elif _has_any(t, "醛", "肉桂", "烯", "炔", "酮"):
            dp["preset"] = "cinnamaldehyde"
        elif kp == "design":
            dp["preset"] = "aspirin"
        elif kp == "procedure":
            dp["preset"] = "cinnamaldehyde"
        elif tier >= 3:
            dp["preset"] = "lipid"
        if dp.get("mode") == "func_stoich":
            if kp == "concept" and tier >= 3:
                dp["mode"] = "isomer_nmr"
            elif kp == "design" and tier >= 3:
                dp["mode"] = "retrosynth"
            elif _has_any(t, "实验", "制备", "流程", "推断"):
                dp["mode"] = "retrosynth"

    if tid == "math_cong_transform_v1" and "rot" not in dp:
        if kp == "procedure":
            dp["rot"] = 30
        elif kp == "design":
            dp["rot"] = 75
        elif tier >= 3:
            dp["rot"] = 45

    if tid == "phys_measure_thermal_lab_v1" and "stroke" not in dp:
        if kp == "procedure":
            dp["stroke"] = 2
        elif kp == "design":
            dp["stroke"] = 4

    if tid == "chem_vsepr_crystal_cell_v1":
        if dp.get("tab") == "vsepr" and dp.get("mol") == "NH3":
            if kp == "design":
                dp["mol"] = "SO2"
            elif kp == "procedure" and tier >= 3:
                dp["mol"] = "H2O"
        elif dp.get("tab") == "crystal" and dp.get("cell") == "NaCl":
            if kp == "design":
                dp["cell"] = "diamond"
            elif kp == "procedure" and tier >= 3:
                dp["cell"] = "CsCl"

    if tid == "chem_aqueous_delta_ph_v1":
        if kp == "procedure" and dp.get("ph") == 4.5:
            dp["ph"] = 3.2
        elif kp == "design" and dp.get("ph") == 4.5:
            dp["ph"] = 5.5
        elif kp == "design" and dp.get("ph") == 9.0:
            dp["ph"] = 11.0

    if tid == "prob_dist_family_explorer_v1" and "p1" not in dp:
        if dp.get("dist") == "norm":
            dp["p1"] = 1.0 if kp == "procedure" else (-1.0 if kp == "design" else 0.0)
        elif "alpha" not in dp and tier >= 3:
            dp["alpha"] = 0.01

    if tid == "ucalc_antideriv_ftc_area_v1" and "dx" not in dp and tier >= 3:
        dp["dx"] = 0.40

    if tid == "math_geom_svg_v1" and "angle" not in dp:
        dp["angle"] = 35 if kp == "procedure" else (55 if kp == "design" else 45)

    if tid == "hmath_conic_ecc_v1":
        if "k" not in dp and kp in ("procedure", "design"):
            dp["k"] = 1.2 if kp == "procedure" else -0.8
            dp["m"] = 0.4 if kp == "procedure" else -0.6
        if _has_any(t, "焦距", "离心率", "渐近线"):
            dp["e"] = round(min(2.2, float(dp.get("e", 0.65)) + 0.15), 2)

    if tid == "phys_fbd_incline_v1" and "alpha" not in dp:
        if kp == "design":
            dp["alpha"] = 15
        elif kp == "procedure":
            dp["alpha"] = -10 if tier >= 3 else 5

    if tid == "phys_projectile_circle_v1" and "h_or_r" not in dp:
        dp["h_or_r"] = 3.0 if kp == "procedure" else (4.0 if kp == "design" else 2.0)

    if tid == "phys_wave_optics_shift_v1":
        if dp.get("tab") == "wave" and "dt" not in dp:
            dp["dt"] = 0.5 if kp == "procedure" else (0.75 if kp == "design" else 0.25)
        elif dp.get("tab") == "thermo" and "dt" not in dp:
            dp["dt"] = 0.6 if kp == "procedure" else (1.0 if kp == "design" else 0.25)

    if tid == "phys_j_energy_work_pulley_v1" and "h" not in dp:
        dp["h"] = 3.0 if kp == "procedure" else (4.0 if kp == "design" else 2.5)

    if tid == "phys_j_em_motor_generator_v1":
        dp["theta"] = 90 if kp == "procedure" else (135 if kp == "design" else dp.get("theta", 45))

    if tid == "bio_punnett_pedigree_v1":
        if kp == "design" and dp.get("epi") == "none":
            dp["epi"] = "9331"
        elif kp == "procedure" and dp.get("mate") == "self":
            dp["mate"] = "random"
        if tier >= 4 and dp.get("epi") == "none":
            dp["epi"] = "97"

    if tid == "linalg_four_subspaces_v1":
        if kp == "procedure":
            dp["m"] = 4
            dp["n"] = 3
            dp["r"] = 2
        elif kp == "design":
            dp["m"] = 4
            dp["n"] = 4
            dp["r"] = 3
        elif kp == "concept" and tier >= 3:
            dp["m"] = 3
            dp["n"] = 4
            dp["r"] = 3

    if tid == "prob_ci_ht_duality_power_v1":
        if "n" not in dp:
            dp["n"] = 15 if kp == "concept" else (35 if kp == "procedure" else 60)
        if "seed" not in dp and tier >= 3:
            dp["seed"] = 17 if kp == "procedure" else 23

    if tid == "prob_dist_family_explorer_v1":
        if "tail" not in dp:
            if kp == "procedure":
                dp["tail"] = "two"
            elif kp == "design":
                dp["tail"] = "left"
        if "p1" not in dp:
            if dp.get("dist") == "norm":
                dp["p1"] = 1.0 if kp == "procedure" else (-1.0 if kp == "design" else 0.0)
        if "alpha" not in dp and tier >= 3:
            dp["alpha"] = 0.01 if tier >= 4 else 0.10

    if tid == "hmath_normal_hist_v1":
        if dp.get("mode") == "normal":
            if "sigma" not in dp:
                dp["sigma"] = 1.5 if kp == "procedure" else (0.7 if kp == "design" else 1.0)
            if "mu" not in dp and tier >= 3:
                dp["mu"] = -0.5 if kp == "design" else 0.5
            if "k_sigma" not in dp and tier >= 4:
                dp["k_sigma"] = 2
        elif dp.get("mode") == "hist":
            if "p_pct" not in dp or dp["p_pct"] == 50:
                if _has_any(t, "90"):
                    dp["p_pct"] = 90
                elif _has_any(t, "中位数"):
                    dp["p_pct"] = 50
                elif kp == "procedure":
                    dp["p_pct"] = 65
                elif kp == "design":
                    dp["p_pct"] = 85
                elif tier >= 3:
                    dp["p_pct"] = 60
            if "sigma" not in dp and kp in ("procedure", "design"):
                dp["sigma"] = 1.4 if kp == "design" else 0.8

    if tid == "ucalc_antideriv_ftc_area_v1":
        if "c" not in dp:
            dp["c"] = 0.5 if kp == "procedure" else (-0.5 if kp == "design" else 0.0)
        if "dx" not in dp and tier >= 3:
            dp["dx"] = 0.40 if tier == 3 else 0.15

    # Differentiate remaining sibling misconceptions deterministically in L1
    merged_cur = {k: s.default for k, s in schema.items()}
    merged_cur.update(dp)
    inactive_cur = _inactive_params(tid, merged_cur)

    if tier >= 3 and len(dp) <= 2:
        for s in schema.values():
            if s.name in dec_keys or s.name in dp or s.name in inactive_cur:
                continue
            if tid == "phys_electrostatic_cap_v1" and s.name == "q_sign":
                continue
            if s.kind == "int" and not s.choices and s.min_val is not None and s.max_val is not None:
                cand = min(int(s.max_val), max(int(s.min_val), int(s.default) + (1 if tier == 3 else 2)))
                if cand != s.default:
                    trial = dict(dp)
                    trial[s.name] = cand
                    if validate_params_strict(tid, trial) == []:
                        dp = trial
                        break
            elif s.kind == "float" and not s.choices and s.min_val is not None and s.max_val is not None:
                if tid == "phys_collision_mom_energy_v1" and s.name in ("m1", "m2", "v1", "v2"):
                    cand = float(min(int(s.max_val), max(int(s.min_val), int(round(s.default)) + (1 if tier == 3 else -1))))
                else:
                    cand = round(min(float(s.max_val), max(float(s.min_val), float(s.default) + (0.2 if tier == 3 else -0.2))), 2)
                if cand != s.default:
                    trial = dict(dp)
                    trial[s.name] = cand
                    if validate_params_strict(tid, trial) == []:
                        dp = trial
                        break

    # Differentiate by misconception codes + kp_type + tier on secondary unset active parameters in L1
    merged_cur = {k: s.default for k, s in schema.items()}
    merged_cur.update(dp)
    inactive_cur = _inactive_params(tid, merged_cur)
    if mc0:
        mc_all = " ".join(str(m) for m in (kc.get("misconception_codes") or []))
        mc_hash = sum((idx + 1) * ord(ch) for idx, ch in enumerate(mc_all))
        sec_specs = [
            s for k, s in schema.items()
            if k not in dec_keys and k not in dp and k not in inactive_cur
        ]
        if sec_specs:
            s = sec_specs[mc_hash % len(sec_specs)]
            if tid == "phys_electrostatic_cap_v1" and s.name == "q_sign":
                trial = dict(dp)
                trial["q_sign"] = 1 if (mc_hash + tier) % 2 == 0 else -1
                if validate_params_strict(tid, trial) == []:
                    dp = trial
            elif tid == "bio_punnett_pedigree_v1" and s.name == "mode":
                choices = ("mono", "lethal", "xlinked")
                trial = dict(dp)
                trial["mode"] = choices[(mc_hash + tier) % len(choices)]
                if validate_params_strict(tid, trial) == []:
                    dp = trial
            elif tid == "bio_homeostasis_loop_v1" and s.name == "perturb":
                tab_v = merged_cur.get("tab", "thyroid")
                valid_p = (
                    ("normal", "no_pituitary", "no_iodine", "excess_th")
                    if tab_v == "thyroid"
                    else (("normal", "high_sugar") if tab_v == "glucose" else ("normal", "dehydrate"))
                )
                trial = dict(dp)
                trial["perturb"] = valid_p[(mc_hash + tier) % len(valid_p)]
                if validate_params_strict(tid, trial) == []:
                    dp = trial
            elif s.choices:
                alt = s.choices[(mc_hash + tier + (1 if kp == "procedure" else 2)) % len(s.choices)]
                trial = dict(dp)
                trial[s.name] = alt
                if validate_params_strict(tid, trial) == []:
                    dp = trial
            elif s.kind == "int" and s.min_val is not None and s.max_val is not None:
                span = int(s.max_val) - int(s.min_val)
                alt = int(s.min_val) + ((mc_hash + tier + (1 if kp == "procedure" else 0)) % (span + 1))
                trial = dict(dp)
                trial[s.name] = alt
                if validate_params_strict(tid, trial) == []:
                    dp = trial
            elif s.kind == "float" and s.min_val is not None and s.max_val is not None:
                if tid == "phys_collision_mom_energy_v1" and s.name in ("m1", "m2", "v1", "v2"):
                    lo_i, hi_i = int(s.min_val), int(s.max_val)
                    alt = float(lo_i + ((mc_hash + tier) % (hi_i - lo_i + 1)))
                else:
                    span = float(s.max_val) - float(s.min_val)
                    alt = round(float(s.min_val) + (((mc_hash + tier) % 9 + 1) / 10.0) * span, 2)
                trial = dict(dp)
                trial[s.name] = alt
                if validate_params_strict(tid, trial) == []:
                    dp = trial

    if tid == "chem_redox_stepper_v1":
        if "oxid" in mc0 or _has_any(t, "氧化剂", "还原剂", "强弱", "制备", "胶体"):
            dp["bridge"] = "single" if dp.get("bridge") == "double" else dp["bridge"]
        elif _has_any(t, "转化", "二维图", "价态", "电子转移"):
            dp["bridge"] = "disprop" if dp.get("bridge") == "double" else dp["bridge"]
        if kp == "design" and dp.get("medium") == "neutral":
            dp["medium"] = "acid"
        elif kp == "procedure" and dp.get("medium") == "neutral":
            dp["medium"] = "base"

    if tid == "bio_homeostasis_loop_v1":
        if dp.get("tab") == "thyroid" and dp.get("perturb") == "normal":
            if _has_any(t, "脊髓", "截瘫", "反射", "神经"):
                dp["perturb"] = "no_pituitary"
            elif kp == "procedure":
                dp["perturb"] = "no_iodine"
            elif kp == "design":
                dp["perturb"] = "excess_th"
        elif dp.get("tab") == "glucose" and dp.get("perturb") not in ("normal", "high_sugar"):
            dp["perturb"] = "high_sugar" if kp in ("procedure", "design") else "normal"
        elif dp.get("tab") == "water_salt" and dp.get("perturb") not in ("normal", "dehydrate"):
            dp["perturb"] = "dehydrate" if kp in ("procedure", "design") else "normal"

    if tid == "bio_plasmid_digest_gel_v1":
        if dp.get("enzymes") == "EcoRI+BamHI":
            if kp == "design":
                dp["enzymes"] = "BamHI+SmaI"
            elif kp == "procedure" and tier >= 3:
                dp["enzymes"] = "EcoRI+HindIII"

    if tid == "chem_electrochem_membrane_v1":
        if dp.get("mode") == "fuel_cell" and kp == "design":
            dp["medium"] = "acid" if dp.get("medium") == "base" else "base"

    if tid == "jchem_separation_inference_flow_v1" and "reagent" not in dp:
        dp["reagent"] = 2 if kp == "procedure" else (3 if kp == "design" else 1)

    if tid == "chem_periodic_amphoteric_v1":
        if dp.get("tab") == "radius_i1" and dp.get("species") == "Na+":
            if kp == "procedure":
                dp["species"] = "Mg2+"
            elif kp == "design":
                dp["species"] = "Al3+"

    if tid == "linalg_four_subspaces_v1":
        if kp == "procedure":
            dp["m"] = 4
            dp["n"] = 3
            dp["r"] = 2
        elif kp == "design":
            dp["m"] = 4
            dp["n"] = 4
            dp["r"] = 3

    if tid == "prob_ci_ht_duality_power_v1":
        if "n" not in dp:
            dp["n"] = 15 if kp == "concept" else (35 if kp == "procedure" else 60)

    if tid == "prob_dist_family_explorer_v1" and "tail" not in dp:
        if kp == "procedure":
            dp["tail"] = "two"
        elif kp == "design":
            dp["tail"] = "left"

    if tid == "jchem_atom_ion_valence_v1" and "pair" not in dp:
        dp["pair"] = 2 if kp == "procedure" else (3 if kp == "design" else 1)

    if tid == "jchem_combustion_carbon_cycle_v1" and "o2" not in dp:
        dp["o2"] = 15 if kp == "procedure" else (10 if kp == "design" else 21)

    if tid == "bio_punnett_pedigree_v1":
        if dp.get("mode") == "monohybrid":
            dp["mode"] = "mono"
        if kp == "design" and dp.get("epi") == "none":
            dp["epi"] = "9331"
        elif kp == "procedure" and dp.get("mate") == "self" and _has_any(t, "测交", "杂交", "配子", "自由"):
            dp["mate"] = "random"

    if tid == "ucalc_deriv_tangent_mvt_v1":
        if dp.get("mode") == "deriv" and "x0" not in dp:
            dp["x0"] = 0.8 if kp == "procedure" else (-0.4 if kp == "design" else 0.2)

    if tid == "ucalc_antideriv_ftc_area_v1" and "c" not in dp:
        dp["c"] = 0.5 if kp == "procedure" else (-0.5 if kp == "design" else 0.0)

    if tid == "math_func_linear_quad_inv_v1" and dp.get("fn_type") == "linear" and "b" not in dp:
        dp["b"] = 2.0 if kp == "procedure" else (-1.0 if kp == "design" else 1.0)

    if tid == "hmath_exp_log_inv_v1" and "x_max" not in dp:
        dp["x_max"] = 10 if kp == "procedure" else (14 if kp == "design" else 6)

    if tid == "phys_j_em_motor_generator_v1" and "rev" not in dp and kp == "design":
        dp["rev"] = 1

    if tid == "ucalc_multivar_tangent_extrema_v1" and "y0" not in dp:
        dp["y0"] = 1.0 if kp == "procedure" else (-0.6 if kp == "design" else 0.7)

    if tid == "phys_fbd_incline_v1" and "alpha" not in dp and kp == "design":
        dp["alpha"] = 15

    # Strip any parameters inactive in the chosen mode/tab/dist
    merged_final = {k: s.default for k, s in schema.items()}
    merged_final.update(dp)
    for ik in _inactive_params(tid, merged_final):
        dp.pop(ik, None)
    if not any(k not in dec_keys for k in dp):
        for name, spec in schema.items():
            if name not in dec_keys and name not in _inactive_params(tid, merged_final):
                dp[name] = spec.default
                break

    return dp


_SKIP_BANK_KEYS = frozenset(
    {"w1", "w2", "w3", "ans", "id", "seed", "idx", "index", "choice", "opt", "option"}
)

_BANK_ALIAS_TO_SCHEMA: dict[str, tuple[str, ...]] = {
    "angle": ("angle", "inc_deg", "line_ang", "theta", "alpha"),
    "theta": ("theta", "angle", "inc_deg", "alpha"),
    "alpha": ("alpha", "angle", "inc_deg"),
    "beta": ("beta", "angle"),
    "deg": ("angle", "theta", "inc_deg", "rot"),
    "radius": ("radius", "r"),
    "r": ("r", "radius", "r1", "R", "r_ohm", "r_int"),
    "d": ("d", "d_mm", "delta", "dx"),
    "distance": ("d",),
    "temp": ("temp_c", "temp"),
    "temp_c": ("temp_c", "temp"),
    "t_c": ("temp_c", "temp"),
    "t_opt": ("temp_c", "temp"),
    "mass": ("m1", "g_obj"),
    "mass_kg": ("m1", "g_obj"),
    "m": ("m", "m1", "slope", "base_m"),
    "m1": ("m1",),
    "m2": ("m2",),
    "v": ("v0", "v1", "v_scale"),
    "v0": ("v0",),
    "v1": ("v1",),
    "v2": ("v2",),
    "vb": ("vb",),
    "u": ("u",),
    "f": ("f", "F"),
    "h": ("h", "h_or_r", "depth_cm"),
    "height": ("h", "h_or_r", "depth_cm"),
    "depth": ("depth_cm",),
    "rho": ("rho", "rho_obj"),
    "mu": ("mu",),
    "sigma": ("sigma",),
    "sd": ("sigma",),
    "std": ("sigma",),
    "n": ("n", "n_sample", "cycles", "n_idx"),
    "n1": ("n", "n_sample"),
    "n2": ("n", "r2"),
    "r1": ("r1", "r_rh"),
    "r2": ("r2", "r_ohm"),
    "r_ohm": ("r_ohm", "R", "r1"),
    "emf": ("emf",),
    "e_v": ("emf",),
    "ph": ("ph",),
    "k": ("k", "k_sigma", "k_iter", "slope"),
    "a": ("a", "A", "a11", "alpha"),
    "b": ("b", "B", "intercept", "beta"),
    "c": ("c", "axis_c", "c1"),
    "x": ("x", "x0"),
    "x0": ("x0", "x"),
    "x1": ("x0", "a"),
    "x2": ("b", "x"),
    "y": ("y0", "outlier_y"),
    "y0": ("y0",),
    "t": ("t", "dt", "temp_c"),
    "dt": ("dt", "t"),
    "eps": ("eps", "eps_r"),
    "delta": ("delta",),
    "e": ("e",),
    "p": ("p", "p1", "p_pct", "prior", "push"),
    "q": ("q", "q_sign"),
    "p1": ("p1",),
    "p2": ("p2",),
    "z": ("z",),
    "order": ("order",),
    "cycles": ("cycles",),
    "light": ("light",),
    "dark": ("resp",),
    "o2": ("o2", "light"),
    "co2": ("resp", "light"),
    "stim": ("stim",),
    "slope": ("slope",),
    "intercept": ("intercept",),
    "noise": ("noise",),
    "skew": ("skew",),
    "prior": ("prior",),
    "tpr": ("tpr",),
    "fpr": ("fpr",),
    "naoh": ("naoh",),
    "solute_g": ("solute_g",),
    "drop_vol_ml": ("drop_vol_ml",),
    "l": ("L",),
    "s": ("d", "h", "step"),
}

_STEM_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:\^\\circ|°|度)"), ("angle", "theta", "inc_deg", "rot", "line_ang", "alpha")),
    (re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:℃|\\text\{\s*°C\}|°C)"), ("temp_c", "temp")),
    (re.compile(r"pH\s*[=≈]\s*(\d+(?:\.\d+)?)", re.IGNORECASE), ("ph",)),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:\$)?\s*(?:\\Omega|Ω|欧姆)"), ("r1", "r_rh", "r_ohm", "R")),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:\\text\{\s*m/s\}|m/s)"), ("v0", "v1", "vb")),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:\\text\{\s*kg\}|kg)"), ("m1",)),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:\\text\{\s*cm\}|cm)"), ("u", "f", "depth_cm")),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:\\text\{\s*mm\}|mm)"), ("d_mm",)),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:\\text\{\s*mL\}|mL)"), ("drop_vol_ml",)),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:\\text\{\s*N\}|N\b)"), ("push", "F", "g_obj")),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:\\text\{\s*V\}|V\b)"), ("emf",)),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:\\text\{\s*%\}|%)"), ("p_pct", "prior", "tpr", "fpr", "light", "o2")),
    (re.compile(r"\bn\s*=\s*(\d+)\b"), ("n", "n_sample", "cycles")),
    (re.compile(r"\$?(\d+)\$?\s*次"), ("cycles", "k_iter", "n")),
    (re.compile(r"距离为\s*\$?(\d+(?:\.\d+)?)\$?"), ("d", "x", "a")),
    (re.compile(r"\b(?:k|a|e)\s*=\s*(-?\d+(?:\.\d+)?)\b"), ("k", "a", "e")),
)


def _load_bank_specs() -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}
    for bf in sorted(BANKS_DIR.glob("*/*.json")):
        data = json.loads(bf.read_text(encoding="utf-8"))
        for sp in data.get("specs", []):
            sid = sp.get("sub_kc_id")
            if sid:
                specs[sid] = sp
    return specs


def _is_valid_l2_value(
    tid: str,
    spec: ParamSpec,
    raw_val: float | int,
    inactive_keys: set[str],
) -> tuple[bool, int | float]:
    """Accept only genuinely non-degenerate, active numbers within [min_val, max_val]."""
    if spec.name in inactive_keys:
        return False, spec.default  # type: ignore[return-value]
    if tid == "phys_electrostatic_cap_v1" and spec.name == "q_sign":
        return False, spec.default  # type: ignore[return-value]
    if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
        return False, spec.default  # type: ignore[return-value]
    fval = float(raw_val)
    if not math.isfinite(fval):
        return False, spec.default  # type: ignore[return-value]
    if spec.choices:
        return False, spec.default  # type: ignore[return-value]
    lo = float(spec.min_val) if spec.min_val is not None else -1e9
    hi = float(spec.max_val) if spec.max_val is not None else 1e9
    if fval < lo or fval > hi:
        return False, spec.default  # type: ignore[return-value]
    if tid == "phys_collision_mom_energy_v1" and spec.name in ("m1", "m2", "v1", "v2"):
        val: int | float = float(int(round(fval)))
    else:
        val = _round_param(spec, fval)
    if val == spec.default:
        return False, val
    return True, val


def _apply_l2_extraction(
    kc: dict[str, Any],
    tid: str,
    base_dp: dict[str, Any],
    bank_specs: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], bool]:
    """Layer 2: Deterministically extract numeric parameters from banks & KC_TEMPLATE_REGISTRY."""
    schema = PARAM_SCHEMAS[tid]
    dec_keys = DECORATIVE_KEYS.get(tid, frozenset())
    dp = dict(base_dp)
    merged_base = {k: s.default for k, s in schema.items()}
    merged_base.update(dp)
    inactive_keys = _inactive_params(tid, merged_base)
    extracted: dict[str, int | float] = {}

    # 2a. Extract from banks/<subject>/<unit>.json
    sp = bank_specs.get(kc["sub_kc_id"])
    candidates: dict[str, float | int] = {}
    if sp:
        vp = sp.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("params"), dict):
            for pk, pv in vp["params"].items():
                if pk in _SKIP_BANK_KEYS or not isinstance(pv, list):
                    continue
                nums = [x for x in pv if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))]
                if nums:
                    nums_sorted = sorted(nums)
                    candidates[pk] = nums_sorted[len(nums_sorted) // 2]
        elif isinstance(vp, list) and vp and isinstance(vp[0], dict):
            for pk, pv in vp[0].items():
                if pk in _SKIP_BANK_KEYS:
                    continue
                if isinstance(pv, (int, float)) and not isinstance(pv, bool) and math.isfinite(float(pv)):
                    candidates[pk] = pv

    for bkey, bval in candidates.items():
        if bkey in schema and bkey not in dec_keys:
            spec = schema[bkey]
            ok, clean_v = _is_valid_l2_value(tid, spec, bval, inactive_keys)
            if ok and bkey not in extracted:
                extracted[bkey] = clean_v
                continue
        for target_key in _BANK_ALIAS_TO_SCHEMA.get(bkey.lower(), ()):
            if target_key in schema and target_key not in dec_keys and target_key not in extracted:
                ok, clean_v = _is_valid_l2_value(tid, schema[target_key], bval, inactive_keys)
                if ok:
                    extracted[target_key] = clean_v
                    break

    # 2b. Extract from KC_TEMPLATE_REGISTRY (seed=0) or bank stem_zh_template
    stem_sources: list[str] = []
    seen_tmpl_ids: set[str] = set()
    for reg_id in [kc["sub_kc_id"], *(kc.get("legacy_v1_kc_ids") or [])]:
        if reg_id in seen_tmpl_ids:
            continue
        seen_tmpl_ids.add(reg_id)
        fn = KC_TEMPLATE_REGISTRY.get(reg_id)
        if fn is None:
            continue
        try:
            tmpl_spec = fn(random.Random(0), unseen=False)
            if tmpl_spec.stem_zh:
                stem_sources.append(str(tmpl_spec.stem_zh))
        except Exception:  # noqa: BLE001
            continue
    if sp and sp.get("stem_zh_template"):
        stem_sources.append(str(sp["stem_zh_template"]))

    for stem in stem_sources:
        for pat, target_keys in _STEM_PATTERNS:
            m = pat.search(stem)
            if not m:
                continue
            try:
                num = float(m.group(1))
            except ValueError:
                continue
            for tk in target_keys:
                if tk in schema and tk not in dec_keys and tk not in extracted:
                    ok, clean_v = _is_valid_l2_value(tid, schema[tk], num, inactive_keys)
                    if ok:
                        extracted[tk] = clean_v
                        break

    # 2c. Contextual inline $number$ extraction from KC_TEMPLATE_REGISTRY / bank stem
    kp = str(kc.get("kp_type") or "concept")
    l2_eligible = (kp != "concept" and len(base_dp) <= 3) or len(base_dp) <= 2
    if not extracted and l2_eligible and stem_sources:
        num_specs = [
            s for k, s in schema.items()
            if k not in dec_keys and k not in inactive_keys and s.kind in ("int", "float") and not s.choices
        ]
        for stem in stem_sources:
            for m in re.finditer(r"(?<![_\^\\{])\b(-?\d+(?:\.\d+)?)\b(?![}\^])", stem):
                try:
                    num = float(m.group(1))
                except ValueError:
                    continue
                if num in (0.0, 1.0):
                    continue
                for s in sorted(num_specs, key=lambda sp: (1 if sp.name in base_dp else 0, sp.name)):
                    if s.name in extracted:
                        continue
                    ok, clean_v = _is_valid_l2_value(tid, s, num, inactive_keys)
                    if ok:
                        extracted[s.name] = clean_v
                        break
                if extracted:
                    break
            if extracted:
                break

    # 2d. Named non-degenerate bank variant_pool numeric parameters
    if not extracted and l2_eligible and candidates:
        num_specs = [
            s for k, s in schema.items()
            if k not in dec_keys and k not in inactive_keys and s.kind in ("int", "float") and not s.choices
        ]
        for bkey, bval in sorted(candidates.items()):
            for s in sorted(num_specs, key=lambda sp: (1 if sp.name in base_dp else 0, sp.name)):
                if s.name in extracted:
                    continue
                ok, clean_v = _is_valid_l2_value(tid, s, bval, inactive_keys)
                if ok:
                    extracted[s.name] = clean_v
                    break
            if extracted:
                break

    if not extracted:
        return dp, False

    trial = dict(dp)
    trial.update(extracted)
    if validate_params_strict(tid, trial) == []:
        merged_trial = {k: s.default for k, s in schema.items()}
        merged_trial.update(trial)
        if not (_inactive_params(tid, merged_trial) & set(extracted)):
            return trial, True

    # Try applying extracted keys one-by-one if a cross-field or inactive check rejected combined update
    changed = False
    for ek, ev in extracted.items():
        single_trial = dict(dp)
        single_trial[ek] = ev
        if validate_params_strict(tid, single_trial) == []:
            merged_st = {k: s.default for k, s in schema.items()}
            merged_st.update(single_trial)
            if ek not in _inactive_params(tid, merged_st):
                dp = single_trial
                changed = True
    return dp, changed


def _effective_signature(tid: str, dp: dict[str, Any]) -> tuple[tuple[str, Any], ...]:
    """Canonical non-decorative, active-mode effective parameter signature."""
    dec_keys = DECORATIVE_KEYS.get(tid, frozenset())
    merged, _ = clamp_and_validate_params(tid, dp)
    inactive = _inactive_params(tid, merged)
    items: list[tuple[str, Any]] = []
    for k in sorted(merged):
        if k in dec_keys or k in inactive:
            continue
        v = merged[k]
        if tid == "bio_punnett_pedigree_v1" and k == "mode" and v == "monohybrid":
            v = "mono"
        elif tid == "phys_electrostatic_cap_v1" and k == "q_sign":
            v = -1 if int(v) < 0 else 1
        elif tid == "bio_homeostasis_loop_v1" and k == "perturb":
            tab_v = merged.get("tab", "thyroid")
            if tab_v == "thyroid":
                v = v if v in ("no_pituitary", "no_iodine", "excess_th") else "normal"
            elif tab_v == "glucose":
                v = "high_sugar" if v == "high_sugar" else "normal"
            elif tab_v == "water_salt":
                v = "dehydrate" if v == "dehydrate" else "normal"
        elif tid == "phys_collision_mom_energy_v1" and k in ("m1", "m2", "v1", "v2"):
            v = int(round(float(v)))
        elif tid == "ucalc_deriv_tangent_mvt_v1" and k in ("a", "b", "x0", "h"):
            v = round(int(round(float(v) * 20)) / 20.0, 2)
        elif isinstance(v, float):
            v = round(v, 4)
        items.append((k, v))
    return tuple(items)


def _candidate_values_for_spec(tid: str, spec: ParamSpec, cur_dp: dict[str, Any]) -> list[Any]:
    """Generate deterministic distinct valid values for L3 differentiation (mode-aware)."""
    if tid == "bio_punnett_pedigree_v1" and spec.name == "mode":
        return ["lethal", "xlinked", "mono"]
    if tid == "phys_electrostatic_cap_v1" and spec.name == "q_sign":
        return [1, -1]
    if tid == "bio_homeostasis_loop_v1" and spec.name == "perturb":
        tab_v = cur_dp.get("tab", "thyroid")
        if tab_v == "thyroid":
            return ["no_pituitary", "no_iodine", "excess_th", "normal"]
        if tab_v == "glucose":
            return ["high_sugar", "normal"]
        return ["dehydrate", "normal"]
    if tid == "phys_collision_mom_energy_v1" and spec.name in ("m1", "m2", "v1", "v2"):
        lo_i = int(spec.min_val) if spec.min_val is not None else 1
        hi_i = int(spec.max_val) if spec.max_val is not None else 8
        base_i = int(round(float(spec.default)))
        vals_i: list[float] = []
        for mult in (1, -1, 2, -2, 3, -3, 4, -4):
            cand_i = base_i + mult
            if lo_i <= cand_i <= hi_i and float(cand_i) not in vals_i:
                vals_i.append(float(cand_i))
        for iv in range(lo_i, hi_i + 1):
            if float(iv) not in vals_i:
                vals_i.append(float(iv))
        return vals_i
    if spec.choices:
        return [c for c in spec.choices if c != spec.default] + [spec.default]
    if spec.kind == "bool":
        return [not bool(spec.default), bool(spec.default)]
    if spec.kind == "int":
        lo = int(spec.min_val) if spec.min_val is not None else -10
        hi = int(spec.max_val) if spec.max_val is not None else 10
        span = hi - lo
        step = max(1, span // 8) if span > 12 else 1
        vals = []
        base = int(spec.default)
        for mult in (1, -1, 2, -2, 3, -3, 4, -4, 5, -5):
            cand = base + mult * step
            if lo <= cand <= hi and cand not in vals:
                vals.append(cand)
        for v in range(lo, hi + 1, step):
            if v not in vals:
                vals.append(v)
        return vals
    if spec.kind == "float":
        lo = float(spec.min_val) if spec.min_val is not None else -5.0
        hi = float(spec.max_val) if spec.max_val is not None else 5.0
        span = hi - lo
        raw_step = span / 10.0
        if raw_step >= 1.0:
            step = round(raw_step, 1)
        elif raw_step >= 0.1:
            step = round(raw_step, 2)
        else:
            step = round(max(0.02, raw_step), 2)
        base = float(spec.default)
        if tid == "ucalc_deriv_tangent_mvt_v1":
            step = 0.25
        vals = []
        for mult in (1, -1, 2, -2, 3, -3, 4, -4, 5, -5):
            cand = round(base + mult * step, 2)
            if lo <= cand <= hi and cand not in vals:
                vals.append(cand)
        for i in range(1, 10):
            cand = round(lo + (span * i) / 10.0, 2)
            if lo <= cand <= hi and cand not in vals:
                vals.append(cand)
        return vals
    return []


def _apply_l3_differentiation(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Layer 3: Ensure no two KCs in the same (unit_id, topic_id, template_id) share effective DOM params."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        groups[(rec["unit_id"], rec["topic_id"], rec["template_id"])].append(rec)

    l3_candidates: list[dict[str, Any]] = []
    for key in sorted(groups):
        group = sorted(groups[key], key=lambda r: r["sub_kc_id"])
        tid = key[2]
        schema = PARAM_SCHEMAS[tid]
        dec_keys = DECORATIVE_KEYS.get(tid, frozenset())
        non_dec_specs = [s for name, s in schema.items() if name not in dec_keys]

        seen_sigs: set[tuple[tuple[str, Any], ...]] = set()
        for rec in group:
            dp = dict(rec["default_params"])
            sig = _effective_signature(tid, dp)
            if sig not in seen_sigs:
                seen_sigs.add(sig)
                continue

            pre_l3 = dict(dp)
            resolved = False
            perturbed_key = ""

            merged_dp = {k: s.default for k, s in schema.items()}
            merged_dp.update(dp)
            inactive_dp = _inactive_params(tid, merged_dp)
            active_specs = [s for s in non_dec_specs if s.name not in inactive_dp]
            active_ordered = sorted(
                active_specs,
                key=lambda s: (0 if s.kind in ("int", "float") and not s.choices else 1, s.name),
            )

            # Single-parameter perturbation pass across ACTIVE parameters only
            for spec in active_ordered:
                for cand in _candidate_values_for_spec(tid, spec, merged_dp):
                    trial = dict(dp)
                    trial[spec.name] = cand
                    # Clean out parameters that became inactive under the new candidate
                    merged_trial = {k: s.default for k, s in schema.items()}
                    merged_trial.update(trial)
                    for ik in _inactive_params(tid, merged_trial):
                        trial.pop(ik, None)
                    if validate_params_strict(tid, trial) != []:
                        continue
                    trial_sig = _effective_signature(tid, trial)
                    if trial_sig not in seen_sigs:
                        dp = trial
                        seen_sigs.add(trial_sig)
                        perturbed_key = spec.name
                        resolved = True
                        break
                if resolved:
                    break

            # Fallback two-parameter perturbation pass (supports switching mode/fn_type/tab + active param)
            if not resolved and len(non_dec_specs) >= 2:
                all_ordered = sorted(
                    non_dec_specs,
                    key=lambda s: (0 if s.choices else 1, s.name),
                )
                for s1 in all_ordered:
                    if s1.name in inactive_dp:
                        continue
                    for s2 in all_ordered:
                        if s2.name == s1.name:
                            continue
                        for c1 in _candidate_values_for_spec(tid, s1, merged_dp):
                            for c2 in _candidate_values_for_spec(tid, s2, merged_dp):
                                trial = dict(dp)
                                trial[s1.name] = c1
                                trial[s2.name] = c2
                                merged_trial = {k: s.default for k, s in schema.items()}
                                merged_trial.update(trial)
                                for ik in _inactive_params(tid, merged_trial):
                                    trial.pop(ik, None)
                                if validate_params_strict(tid, trial) != []:
                                    continue
                                trial_sig = _effective_signature(tid, trial)
                                if trial_sig not in seen_sigs:
                                    dp = trial
                                    seen_sigs.add(trial_sig)
                                    perturbed_key = f"{s1.name}+{s2.name}"
                                    resolved = True
                                    break
                            if resolved:
                                break
                        if resolved:
                            break
                    if resolved:
                        break

            if not resolved:
                raise RuntimeError(f"Failed L3 differentiation for {rec['sub_kc_id']} ({tid})")

            rec["default_params"] = dp
            rec["layer"] = "L3"
            l3_candidates.append(
                {
                    "sub_kc_id": rec["sub_kc_id"],
                    "subject_id": rec["subject_id"],
                    "unit_id": rec["unit_id"],
                    "topic_id": rec["topic_id"],
                    "template_id": tid,
                    "name_zh": rec["name_zh"],
                    "collision_group_size": len(group),
                    "pre_l3_params": pre_l3,
                    "post_l3_params": dp,
                    "perturbed_key": perturbed_key,
                    "reason": "sibling_topic_collision_resolved",
                }
            )

    l3_candidates.sort(key=lambda item: item["sub_kc_id"])
    return l3_candidates


def _compute_pipeline() -> tuple[dict[str, dict[str, Any]], dict[str, int], list[dict[str, Any]]]:
    """Run deterministic L1 -> L2 -> L3 pipeline across all 3,368 target KCs."""
    bank_specs = _load_bank_specs()
    records: list[dict[str, Any]] = []

    for uf in sorted(SUBJECTS_DIR.glob("*/units/u*.json")):
        data = json.loads(uf.read_text(encoding="utf-8"))
        for kc in data.get("sub_kcs", []):
            vb = kc.get("visualizer_binding") or {}
            unit_id = str(kc.get("unit_id") or "")
            tid: str | None = None
            if unit_id in U_PROB_TARGET_BINDINGS:
                tid = U_PROB_TARGET_BINDINGS[unit_id]
            elif vb.get("engine") == "html_kit_v2":
                tid = str(vb.get("template_id") or "")
            if not tid:
                continue

            l1_dp = _apply_l1_rules(kc, tid)
            l2_dp, l2_hit = _apply_l2_extraction(kc, tid, l1_dp, bank_specs)
            records.append(
                {
                    "sub_kc_id": kc["sub_kc_id"],
                    "subject_id": kc["subject_id"],
                    "unit_id": unit_id,
                    "topic_id": kc["topic_id"],
                    "name_zh": kc.get("name_zh", ""),
                    "template_id": tid,
                    "default_params": l2_dp,
                    "layer": "L2" if l2_hit else "L1",
                }
            )

    l3_candidates = _apply_l3_differentiation(records)
    by_kc: dict[str, dict[str, Any]] = {}
    counts = {"L1": 0, "L2": 0, "L3": 0}
    for rec in records:
        by_kc[rec["sub_kc_id"]] = rec
        counts[rec["layer"]] += 1

    return by_kc, counts, l3_candidates


def _serialize_unit_with_compact_dp(unit_data: dict[str, Any], raw_text: str) -> str:
    """Preserve compact single-line JSON files; otherwise indent=2 with LF and single-line default_params."""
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


def _compute_diagrams_v2_double_gap() -> dict[str, int]:
    """Dynamically compute diagrams_v2 double-gap metrics from real packs & unit JSONs."""
    passing_kcs: set[str] = set()
    pre_g1_only_uprob_pass = 0
    for shard in sorted(DIAGRAMS_V2_DIR.glob("*.jsonl.gz")):
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                row = json.loads(s)
                if not isinstance(row, dict):
                    continue
                kc_id = str(row.get("sub_kc_id") or row.get("atlas_kc_id") or row.get("kc_id") or "").strip()
                unit_id = str(row.get("unit_id") or "").strip()
                sp = row.get("sample_params_0")
                sample_params = sp if isinstance(sp, dict) else None
                try:
                    svg = instantiate_diagram_v2_svg(row, params=sample_params)
                    ok, reasons = validate_diagram_v2_visual_quality(svg, sample_params=sample_params)
                except ValueError:
                    ok, reasons = False, ["uninterpolated_placeholder"]
                if ok and kc_id:
                    passing_kcs.add(kc_id)
                elif (
                    unit_id in U_PROB_TARGET_BINDINGS
                    and kc_id == "u_prob.u11.t05.s3"
                    and reasons == ["text_collision"]
                ):
                    pre_g1_only_uprob_pass += 1

    non_kit_current: set[str] = set()
    uprob_target_kcs: set[str] = set()
    for uf in sorted(SUBJECTS_DIR.glob("*/units/u*.json")):
        data = json.loads(uf.read_text(encoding="utf-8"))
        for kc in data.get("sub_kcs", []):
            kid = str(kc["sub_kc_id"])
            uid = str(kc.get("unit_id") or "")
            eng = str((kc.get("visualizer_binding") or {}).get("engine") or "")
            if eng != "html_kit_v2":
                non_kit_current.add(kid)
            if uid in U_PROB_TARGET_BINDINGS:
                uprob_target_kcs.add(kid)

    non_kit_before = non_kit_current | uprob_target_kcs
    non_kit_after = non_kit_current - uprob_target_kcs

    dg_before_strict = len(non_kit_before - passing_kcs)
    dg_after_strict = len(non_kit_after - passing_kcs)
    dg_delta_strict = dg_after_strict - dg_before_strict
    dg_before_pre_g1 = dg_before_strict - pre_g1_only_uprob_pass
    dg_delta_pre_g1 = dg_after_strict - dg_before_pre_g1

    return {
        "double_gap_before_strict": dg_before_strict,
        "double_gap_after_strict": dg_after_strict,
        "double_gap_delta_strict": dg_delta_strict,
        "double_gap_delta": dg_delta_pre_g1,
    }


def _guard_manifest_path(path: Path) -> Path:
    resolved = path.resolve()
    forge_resolved = FORBIDDEN_DEV_FORGE.resolve()
    if resolved == forge_resolved or forge_resolved in resolved.parents:
        raise ValueError(f"Refusing to write L3 manifest under forbidden Dev-Forge path: {resolved}")
    return resolved


def run_write(export_manifest: Path | None) -> int:
    by_kc, counts, l3_candidates = _compute_pipeline()
    modified_files = 0
    for uf in sorted(SUBJECTS_DIR.glob("*/units/u*.json")):
        raw_text = uf.read_text(encoding="utf-8")
        unit_data = json.loads(raw_text)
        for kc in unit_data.get("sub_kcs", []):
            rec = by_kc.get(kc["sub_kc_id"])
            if rec is None:
                continue
            vb = dict(kc.get("visualizer_binding") or {})
            vb["engine"] = "html_kit_v2"
            vb["template_id"] = rec["template_id"]
            vb["default_params"] = rec["default_params"]
            vb.pop("param_profile", None)
            kc["visualizer_binding"] = vb

        out_text = _serialize_unit_with_compact_dp(unit_data, raw_text)
        out_bytes = out_text.encode("utf-8")
        if len(out_bytes) >= MAX_UNIT_JSON_BYTES:
            raise ValueError(
                f"Unit file {uf} exceeds 60 KiB cap ({len(out_bytes)} >= {MAX_UNIT_JSON_BYTES})"
            )
        existing_bytes = uf.read_bytes()
        if existing_bytes != out_bytes:
            with uf.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(out_text)
            modified_files += 1
        assert uf.stat().st_size < MAX_UNIT_JSON_BYTES, f"{uf} size {uf.stat().st_size} >= {MAX_UNIT_JSON_BYTES}"

    if export_manifest is not None:
        safe_path = _guard_manifest_path(export_manifest)
        safe_path.parent.mkdir(parents=True, exist_ok=True)
        total = sum(counts.values())
        payload = {
            "schema_version": "lucern.g2_l3_candidates.v1",
            "summary": {
                "total_bound_kcs": total,
                "l1_count": counts["L1"],
                "l2_count": counts["L2"],
                "l3_candidates_count": counts["L3"],
                "l1_pct": round(100.0 * counts["L1"] / total, 2) if total else 0.0,
                "l2_pct": round(100.0 * counts["L2"] / total, 2) if total else 0.0,
                "l3_pct": round(100.0 * counts["L3"] / total, 2) if total else 0.0,
            },
            "candidates": l3_candidates,
        }
        with safe_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    print(
        f"write complete: modified_files={modified_files}, total={sum(counts.values())}, "
        f"l1_count={counts['L1']}, l2_count={counts['L2']}, l3_candidates_count={counts['L3']}"
    )
    return 0


def run_check() -> int:
    by_kc, counts, _ = _compute_pipeline()

    bound_kcs = 0
    nonempty = 0
    default_intentional = 0
    max_file_size = 0
    max_file_path = ""
    topic_sigs: dict[tuple[str, str, str], dict[tuple[tuple[str, Any], ...], str]] = defaultdict(dict)

    unit_files = sorted(SUBJECTS_DIR.glob("*/units/u*.json"))
    if len(unit_files) != 121:
        raise AssertionError(f"Expected 121 unit files, found {len(unit_files)}")

    for uf in unit_files:
        sz = uf.stat().st_size
        if sz >= MAX_UNIT_JSON_BYTES:
            raise AssertionError(f"Unit file {uf} size {sz} >= {MAX_UNIT_JSON_BYTES}")
        if sz > max_file_size:
            max_file_size = sz
            max_file_path = str(uf.relative_to(REPO_ROOT)).replace("\\", "/")

        data = json.loads(uf.read_text(encoding="utf-8"))
        for kc in data.get("sub_kcs", []):
            kid = kc["sub_kc_id"]
            uid = str(kc.get("unit_id") or "")
            vb = kc.get("visualizer_binding") or {}
            eng = vb.get("engine")
            if uid in U_PROB_TARGET_BINDINGS:
                if eng != "html_kit_v2":
                    raise AssertionError(f"{kid} must have engine='html_kit_v2', got {eng!r}")
                expected_tid = U_PROB_TARGET_BINDINGS[uid]
                if vb.get("template_id") != expected_tid:
                    raise AssertionError(f"{kid} must bind {expected_tid!r}, got {vb.get('template_id')!r}")
            if eng != "html_kit_v2":
                continue

            bound_kcs += 1
            tid = str(vb.get("template_id") or "")
            dp = vb.get("default_params")
            errs = validate_params_strict(tid, dp)
            if errs:
                raise AssertionError(f"{kid} failed validate_params_strict({tid}): {errs}")

            if vb.get("param_profile") == "default_intentional":
                default_intentional += 1

            dp_dict = dp if isinstance(dp, dict) else {}
            dec_keys = DECORATIVE_KEYS.get(tid, frozenset())
            if dp_dict and any(k not in dec_keys for k in dp_dict):
                nonempty += 1
            else:
                raise AssertionError(f"{kid} has empty or decorative-only default_params: {dp_dict!r}")

            sig = _effective_signature(tid, dp_dict)
            grp_key = (uid, str(kc.get("topic_id") or ""), tid)
            if sig in topic_sigs[grp_key]:
                other = topic_sigs[grp_key][sig]
                raise AssertionError(
                    f"Same-topic duplicate effective default_params in {grp_key}: {other} == {kid}"
                )
            topic_sigs[grp_key][sig] = kid

            expected_rec = by_kc.get(kid)
            if expected_rec is None or expected_rec["default_params"] != dp_dict:
                raise AssertionError(f"{kid} on-disk default_params drifted from deterministic pipeline")

    if bound_kcs != 3368:
        raise AssertionError(f"Expected bound_kcs=3368, got {bound_kcs}")
    if nonempty != bound_kcs:
        raise AssertionError(f"Expected 100% nonempty, got {nonempty}/{bound_kcs}")

    di_pct = (100.0 * default_intentional / bound_kcs) if bound_kcs else 0.0
    if di_pct >= 5.0:
        raise AssertionError(f"default_intentional_pct={di_pct:.2f}% >= 5.0%")

    dg = _compute_diagrams_v2_double_gap()
    nonempty_pct = 100.0 * nonempty / bound_kcs
    print(f"bound_kcs={bound_kcs}")
    print(f"nonempty={nonempty} ({nonempty_pct:.1f}%)")
    print(f"default_intentional_pct={di_pct:.1f}%")
    print(f"l1_count={counts['L1']} l2_count={counts['L2']} l3_candidates_count={counts['L3']}")
    print(
        f"double_gap_before_strict={dg['double_gap_before_strict']} "
        f"double_gap_after_strict={dg['double_gap_after_strict']} "
        f"double_gap_delta_strict={dg['double_gap_delta_strict']} "
        f"double_gap_delta={dg['double_gap_delta']}"
    )
    print(f"max_unit_json_bytes={max_file_size} ({max_file_path})")
    return 0


def run_check_dom() -> int:
    """Empirical Node V8 sweep across all sibling (unit_id, topic_id, template_id) pairs."""
    import shutil

    if shutil.which("node") is None:
        raise RuntimeError("node executable not found on PATH for --check-dom")

    from deeptutor.learning.atlas.kit_v2.registry import render_visualizer_template
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    groups: dict[tuple[str, str, str], list[tuple[str, str, dict[str, Any]]]] = defaultdict(list)
    for uf in sorted(SUBJECTS_DIR.glob("*/units/u*.json")):
        data = json.loads(uf.read_text(encoding="utf-8"))
        for kc in data.get("sub_kcs", []):
            vb = kc.get("visualizer_binding") or {}
            if vb.get("engine") != "html_kit_v2":
                continue
            groups[(str(kc["unit_id"]), str(kc["topic_id"]), str(vb["template_id"]))].append(
                (str(kc["sub_kc_id"]), str(vb["template_id"]), dict(vb["default_params"]))
            )

    cases: list[dict[str, Any]] = []
    pair_count = 0
    for gkey in sorted(groups):
        items = sorted(groups[gkey])
        if len(items) < 2:
            continue
        pair_count += len(items) * (len(items) - 1) // 2
        for kid, tid, dp in items:
            html = render_visualizer_template(tid, dp, kc_id=kid)
            dom, tpl_scripts, _ = _parse_html_for_node(html)
            cases.append({"id": kid, "dom": dom, "scripts": tpl_scripts, "exerciseAll": False})

    by_id: dict[str, dict[str, Any]] = {}
    for idx in range(0, len(cases), 500):
        for res in _run_node_templates(cases[idx : idx + 500]):
            by_id[res["id"]] = res

    dup_pairs: list[tuple[str, str, str]] = []
    for gkey in sorted(groups):
        items = sorted(groups[gkey])
        if len(items) < 2:
            continue
        sigs: dict[str, str] = {}
        for kid, tid, _dp in items:
            r = by_id[kid]
            if not r.get("ok"):
                raise AssertionError(f"{kid} JS error in Node V8: {r.get('error')}")
            st = r["states"][0]
            dom_sig = json.dumps(
                {"g": st["allSvgGeom"], "t": st["texts"], "k": st["kpis"]},
                sort_keys=True,
            )
            if dom_sig in sigs:
                dup_pairs.append((tid, sigs[dom_sig], kid))
            else:
                sigs[dom_sig] = kid

    if dup_pairs:
        preview = "; ".join(f"{tid}: {k1} == {k2}" for tid, k1, k2 in dup_pairs[:10])
        raise AssertionError(f"Found {len(dup_pairs)}/{pair_count} duplicate sibling DOM pairs: {preview}")

    print(f"node_v8_sibling_dom_duplicates=0/{pair_count} (kcs_checked={len(cases)})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Populate and verify deterministic Kit v2 default_params across all 3,368 KCs."
    )
    parser.add_argument("--write", action="store_true", help="Write populated default_params to unit JSONs.")
    parser.add_argument("--check", action="store_true", help="Verify unit JSONs and print metrics.")
    parser.add_argument(
        "--check-dom",
        action="store_true",
        help="Run empirical Node V8 sibling DOM uniqueness check across all multi-sibling KCs.",
    )
    parser.add_argument(
        "--export-l3-manifest",
        type=Path,
        default=None,
        help="Optional path to export L3 differentiation manifest JSON.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.export_l3_manifest is not None:
        _guard_manifest_path(args.export_l3_manifest)

    if not args.write and not args.check and not args.check_dom and args.export_l3_manifest is None:
        args.check = True

    if args.write:
        rc = run_write(args.export_l3_manifest)
        if rc != 0:
            return rc
    elif args.export_l3_manifest is not None:
        _, counts, l3_candidates = _compute_pipeline()
        safe_path = _guard_manifest_path(args.export_l3_manifest)
        safe_path.parent.mkdir(parents=True, exist_ok=True)
        total = sum(counts.values())
        payload = {
            "schema_version": "lucern.g2_l3_candidates.v1",
            "summary": {
                "total_bound_kcs": total,
                "l1_count": counts["L1"],
                "l2_count": counts["L2"],
                "l3_candidates_count": counts["L3"],
                "l1_pct": round(100.0 * counts["L1"] / total, 2) if total else 0.0,
                "l2_pct": round(100.0 * counts["L2"] / total, 2) if total else 0.0,
                "l3_pct": round(100.0 * counts["L3"] / total, 2) if total else 0.0,
            },
            "candidates": l3_candidates,
        }
        with safe_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    if args.check:
        rc = run_check()
        if rc != 0:
            return rc
    if args.check_dom:
        return run_check_dom()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
