"""Stage 1.1 Track 1B comprehensive behavioral tests for the 62 junior verifiers,
rubric handlers, zero-leak guards, and junior KC/diagnostic templates.
"""

from __future__ import annotations

import json
import random
import re

import pytest

from deeptutor.learning.atlas import loader
from deeptutor.learning.atlas.diagnostic_templates import (
    _SPECIALIZED_DIAG_CHECKERS,
    MISCONCEPTION_TAXONOMY,
    _gen_j_chem,
    _gen_j_math,
    _gen_j_phys,
    get_template_quality,
    render_diagnostic_item,
)
from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY
from deeptutor.services.practice.stem_verifiers import (
    chemistry,
    dispatch_stem_answer,
    dispatch_stem_steps,
    math_school,
    physics,
)

# ---------------------------------------------------------------------------
# Inventory of all 62 Junior Verifiers (31 j_math + 22 j_phys + 9 j_chem)
# ---------------------------------------------------------------------------

J_MATH_31_CHECKERS: tuple[str, ...] = (
    # 26 domain checkers + 5 channels
    "check_abs_branches",
    "check_angle_dms_calc",
    "check_circle_angle",
    "check_coord_stat",
    "check_denom_nonzero",
    "check_factor_complete",
    "check_frac_addition",
    "check_freshman_dream",
    "check_geom_proof_chain",
    "check_illegal_cancel",
    "check_ineq_flip",
    "check_ineq_system",
    "check_inv_prop_area",
    "check_like_terms",
    "check_line_params",
    "check_linear_solve",
    "check_linear_system",
    "check_neg_order",
    "check_pythagoras",
    "check_quad_degenerate",
    "check_quad_interval",
    "check_quad_vertex",
    "check_radical_simplest",
    "check_right_trig",
    "check_sign_flip",
    "check_similarity_scale",
    "check_solid_net_view",
    "check_sqrt_square_abs",
    "check_triangle_cong",
    "check_vieta_delta",
    "check_frac_ops",
)

J_PHYS_22_CHECKERS: tuple[str, ...] = (
    # 20 domain + 2 channels (instrument_reading + symbolic_formula)
    "check_acoustics_wave",
    "check_archimedes_vdisp",
    "check_avg_velocity",
    "check_buoyancy_float_sink",
    "check_circuit_fault_tree",
    "check_closed_choice",
    "check_dynamic_circuit_rheostat",
    "check_electromagnetism_rules",
    "check_force_friction_balance",
    "check_heater_joule_power",
    "check_hydrostatic_p",
    "check_instrument_reading",
    "check_ohm_correspondence",
    "check_optics_ray_lens",
    "check_power_formula",
    "check_series_parallel_r",
    "check_si_dimensions",
    "check_simple_machine_work_eff",
    "check_solid_liquid_pressure",
    "check_symbolic_formula",
    "check_thermal_calorimetry",
    "check_gravity_force",
)

J_CHEM_9_CHECKERS: tuple[str, ...] = (
    "check_jchem_double_disp",
    "check_jchem_equation",
    "check_jchem_formula_mass",
    "check_jchem_formula_valence",
    "check_jchem_gas_apparatus",
    "check_jchem_impurity",
    "check_jchem_metal_disp",
    "check_jchem_numeric_ratio",
    "check_jchem_solubility",
)


def test_62_junior_verifier_inventory_registered() -> None:
    assert len(J_MATH_31_CHECKERS) == 31
    assert len(J_PHYS_22_CHECKERS) == 22
    assert len(J_CHEM_9_CHECKERS) == 9
    assert len(set(J_MATH_31_CHECKERS)) + len(set(J_PHYS_22_CHECKERS)) + len(set(J_CHEM_9_CHECKERS)) == 62

    for chk in J_MATH_31_CHECKERS:
        assert chk in math_school.MATH_SCHOOL_CHECKER_NAMES, f"Missing math_school checker: {chk}"
    for chk in J_PHYS_22_CHECKERS:
        assert chk in physics.PHYSICS_CHECKER_NAMES, f"Missing physics checker: {chk}"
        assert chk in physics._PHYSICS_HANDLERS, f"Missing physics handler: {chk}"
    for chk in J_CHEM_9_CHECKERS:
        assert chk in chemistry.CHEMISTRY_CHECKER_NAMES, f"Missing chemistry checker: {chk}"


# ---------------------------------------------------------------------------
# j_math: JSON bypass, 4 missing checkers, AST anti-parrot, kv, 0 hm_* leaks
# ---------------------------------------------------------------------------


def test_jmath_json_bypass_geom_proof_chain_and_triangle_cong_alias() -> None:
    exp_json = json.dumps(
        {
            "tri1": "ABC",
            "tri2": "DCB",
            "theorem": "SSS",
            "aux_line": "BC",
            "steps": ["AB=DC", "AC=DB", "BC=CB", "SSS全等"],
        },
        ensure_ascii=False,
    )
    ok_json = json.dumps(
        {
            "tri1": "ABC",
            "tri2": "DCB",
            "theorem": "SSS",
            "aux_line": "CB",
            "steps": ["AB=DC", "AC=DB", "BC=CB"],
        },
        ensure_ascii=False,
    )
    bad_ssa = json.dumps(
        {
            "tri1": "ABC",
            "tri2": "DCB",
            "theorem": "SSA",
            "aux_line": "CB",
            "steps": ["SSA"],
        },
        ensure_ascii=False,
    )
    bad_vertex = json.dumps(
        {
            "tri1": "ABC",
            "tri2": "DBC",  # B/C swapped!
            "theorem": "SSS",
            "aux_line": "BC",
            "steps": ["AB=DC"],
        },
        ensure_ascii=False,
    )
    for chk in ("check_geom_proof_chain", "check_triangle_cong"):
        r_ok = dispatch_stem_answer(exp_json, ok_json, subject_id="j_math", verifier_plugin="math_school", checker=chk)
        assert r_ok is not None and r_ok.passed is True

        r_ssa = dispatch_stem_answer(exp_json, bad_ssa, subject_id="j_math", verifier_plugin="math_school", checker=chk)
        assert r_ssa is not None and r_ssa.passed is False
        assert not r_ssa.misconception_code.startswith("hm_")

        r_vtx = dispatch_stem_answer(exp_json, bad_vertex, subject_id="j_math", verifier_plugin="math_school", checker=chk)
        assert r_vtx is not None and r_vtx.passed is False
        assert not r_vtx.misconception_code.startswith("hm_")

        # Bug 2 regression: incomplete steps when tri1 is present, and duplicate-step padding
        bad_incomplete = json.dumps(
            {
                "tri1": "ABC",
                "tri2": "DCB",
                "theorem": "SSS",
                "aux_line": "BC",
                "steps": ["AB=DC"],
            },
            ensure_ascii=False,
        )
        r_inc = dispatch_stem_answer(exp_json, bad_incomplete, subject_id="j_math", verifier_plugin="math_school", checker=chk)
        assert r_inc is not None and r_inc.passed is False
        assert not r_inc.misconception_code.startswith("hm_")

        bad_dup_steps = json.dumps(
            {
                "tri1": "ABC",
                "tri2": "DCB",
                "theorem": "SSS",
                "aux_line": "BC",
                "steps": ["AB=DC", "AB=DC", "AB=DC"],
            },
            ensure_ascii=False,
        )
        r_dup = dispatch_stem_answer(exp_json, bad_dup_steps, subject_id="j_math", verifier_plugin="math_school", checker=chk)
        assert r_dup is not None and r_dup.passed is False


def test_jmath_solid_net_view_net_and_height_matrix() -> None:
    # 1-4-1 standard cube net opposite pairs: (A, C), (B, D), (E, F)
    exp_net = json.dumps(
        {
            "net": [
                [None, "E", None, None],
                ["A", "B", "C", "D"],
                [None, "F", None, None],
            ]
        }
    )
    ans_pairs_ok = json.dumps({"opposite_faces": [["A", "C"], ["B", "D"], ["E", "F"]]})
    ans_pairs_bad = json.dumps({"opposite_faces": [["A", "B"], ["C", "D"], ["E", "F"]]})

    r_ok = dispatch_stem_answer(
        exp_net, ans_pairs_ok, subject_id="j_math", verifier_plugin="math_school", checker="check_solid_net_view"
    )
    assert r_ok is not None and r_ok.passed is True

    r_bad = dispatch_stem_answer(
        exp_net, ans_pairs_bad, subject_id="j_math", verifier_plugin="math_school", checker="check_solid_net_view"
    )
    assert r_bad is not None and r_bad.passed is False

    # Height-matrix 3-views mode
    exp_mat = json.dumps({"height_matrix": [[2, 1], [1, 0]]})
    # front=[2, 1], left=[2, 1], top=[[1, 1], [1, 0]]
    ans_views_ok = json.dumps({"front": [2, 1], "left": [2, 1], "top": [[1, 1], [1, 0]]})
    ans_views_bad = json.dumps({"front": [1, 1], "left": [2, 1], "top": [[1, 1], [1, 0]]})
    assert dispatch_stem_answer(
        exp_mat, ans_views_ok, subject_id="j_math", verifier_plugin="math_school", checker="check_solid_net_view"
    ).passed is True
    assert dispatch_stem_answer(
        exp_mat, ans_views_bad, subject_id="j_math", verifier_plugin="math_school", checker="check_solid_net_view"
    ).passed is False


def test_jmath_angle_dms_calc_base60_and_traps() -> None:
    r_ok = dispatch_stem_answer(
        "54°36'", "54度36分0秒", subject_id="j_math", verifier_plugin="math_school", checker="check_angle_dms_calc"
    )
    assert r_ok is not None and r_ok.passed is True

    # Fractional DMS equivalence: 30°15' == 30.25°
    r_eq = dispatch_stem_answer(
        "30°15'", "30.25°", subject_id="j_math", verifier_plugin="math_school", checker="check_angle_dms_calc"
    )
    assert r_eq is not None and r_eq.passed is True

    # Base-100 trap: 90° - 35°24' erroneously done as 54°76' (difference = 40')
    r_base100 = dispatch_stem_answer(
        "54°36'", "54°76'", subject_id="j_math", verifier_plugin="math_school", checker="check_angle_dms_calc"
    )
    assert r_base100 is not None and r_base100.passed is False

    # Missing multi-ray branch
    r_ray = dispatch_stem_answer(
        "20°, 80°", "80°", subject_id="j_math", verifier_plugin="math_school", checker="check_angle_dms_calc"
    )
    assert r_ray is not None and r_ray.passed is False

    # Comp/supp swap (90° difference)
    r_swap = dispatch_stem_answer(
        "54°36'", "144°36'", subject_id="j_math", verifier_plugin="math_school", checker="check_angle_dms_calc"
    )
    assert r_swap is not None and r_swap.passed is False


def test_jmath_inv_prop_area_and_radical_simplest() -> None:
    # Chain partial order for inverse proportion
    r_ord_ok = dispatch_stem_answer(
        "y2 < y1 < y3", "y3 > y1 > y2", subject_id="j_math", verifier_plugin="math_school", checker="check_inv_prop_area"
    )
    assert r_ord_ok is not None and r_ord_ok.passed is True

    r_ord_bad = dispatch_stem_answer(
        "y2 < y1 < y3", "y1 < y2 < y3", subject_id="j_math", verifier_plugin="math_school", checker="check_inv_prop_area"
    )
    assert r_ord_bad is not None and r_ord_bad.passed is False

    # Sign & area factor-of-2 trap
    assert dispatch_stem_answer(
        "k=-6", "k=6", subject_id="j_math", verifier_plugin="math_school", checker="check_inv_prop_area"
    ).passed is False
    assert dispatch_stem_answer(
        "k=-6", "k=-3", subject_id="j_math", verifier_plugin="math_school", checker="check_inv_prop_area"
    ).passed is False

    # check_radical_simplest: must be simplest form
    assert dispatch_stem_answer(
        r"2\sqrt{3}", "2*sqrt(3)", subject_id="j_math", verifier_plugin="math_school", checker="check_radical_simplest"
    ).passed is True
    for unsimplified in (r"\sqrt{12}", "sqrt(12)", r"\frac{\sqrt{6}}{\sqrt{2}}"):
        res = dispatch_stem_answer(
            r"2\sqrt{3}", unsimplified, subject_id="j_math", verifier_plugin="math_school", checker="check_radical_simplest"
        )
        assert res is not None and res.passed is False
    assert dispatch_stem_answer(
        r"\frac{\sqrt{2}}{2}", r"\frac{1}{\sqrt{2}}", subject_id="j_math", verifier_plugin="math_school", checker="check_radical_simplest"
    ).passed is False
    assert dispatch_stem_answer(
        r"\frac{\sqrt{2}}{2}", r"\sqrt{\frac{1}{2}}", subject_id="j_math", verifier_plugin="math_school", checker="check_radical_simplest"
    ).passed is False
    assert dispatch_stem_answer(
        r"3\sqrt{2}", r"\sqrt{2}+\sqrt{8}", subject_id="j_math", verifier_plugin="math_school", checker="check_radical_simplest"
    ).passed is False
    # Bug 3 regression: symbolic/multiplicative radicands with square factors must fail; simplified forms pass
    for bad_rad_exp, bad_rad_ans in (
        ("2*abs(x)*sqrt(2)", "sqrt(8*x^2)"),
        ("x*sqrt(x)", "sqrt(x^3)"),
        ("2*sqrt(x+1)", "sqrt(4*x+4)"),
    ):
        r_rad_bad = dispatch_stem_answer(
            bad_rad_exp, bad_rad_ans, subject_id="j_math", verifier_plugin="math_school", checker="check_radical_simplest"
        )
        assert r_rad_bad is not None and r_rad_bad.passed is False
    assert dispatch_stem_answer(
        "2*abs(x)*sqrt(2)", "2*abs(x)*sqrt(2)", subject_id="j_math", verifier_plugin="math_school", checker="check_radical_simplest"
    ).passed is True
    assert dispatch_stem_answer(
        "sqrt(x^2+1)", "sqrt(x^2+1)", subject_id="j_math", verifier_plugin="math_school", checker="check_radical_simplest"
    ).passed is True


def test_jmath_anti_parrot_ast_checks_similarity_kv_and_no_hm_leak() -> None:
    # AST anti-parrot rejections
    assert dispatch_stem_answer(
        "-2x + 3", "-(2x - 3)", subject_id="j_math", verifier_plugin="math_school", checker="check_sign_flip"
    ).passed is False
    assert dispatch_stem_answer(
        "2 - x", "sqrt((x - 2)^2)", subject_id="j_math", verifier_plugin="math_school", checker="check_sqrt_square_abs"
    ).passed is False
    assert dispatch_stem_answer(
        "x^2 + 6x + 9", "(x + 3)^2", subject_id="j_math", verifier_plugin="math_school", checker="check_freshman_dream"
    ).passed is False
    assert dispatch_stem_answer(
        "x^2 + 2xy + y^2", "x^2 + y^2", subject_id="j_math", verifier_plugin="math_school", checker="check_freshman_dream"
    ).passed is False
    assert dispatch_stem_answer(
        "5/6", "1/2 + 1/3", subject_id="j_math", verifier_plugin="math_school", checker="check_frac_addition"
    ).passed is False
    assert dispatch_stem_answer(
        "2(x - 2)(x + 2)", "2(x^2 - 4)", subject_id="j_math", verifier_plugin="math_school", checker="check_factor_complete"
    ).passed is False
    assert dispatch_stem_answer(
        "2(x - 2)(x + 2)", "2*(x-2)*(x+2)", subject_id="j_math", verifier_plugin="math_school", checker="check_factor_complete"
    ).passed is True
    # Bug 1 regression: unfactored integer-GCF expressions must fail; commutative reordered factors pass
    assert dispatch_stem_answer(
        "2*(x+1)", "2*x+2", subject_id="j_math", verifier_plugin="math_school", checker="check_factor_complete"
    ).passed is False
    assert dispatch_stem_answer(
        "2*(x+1)*(x+2)", "(2*x+2)*(x+2)", subject_id="j_math", verifier_plugin="math_school", checker="check_factor_complete"
    ).passed is False
    assert dispatch_stem_answer(
        "2*(x+1)*(x+2)", "2*(x+2)*(x+1)", subject_id="j_math", verifier_plugin="math_school", checker="check_factor_complete"
    ).passed is True
    assert dispatch_stem_answer(
        "x + 1", "(x^2 - 1)/(x - 1)", subject_id="j_math", verifier_plugin="math_school", checker="check_illegal_cancel"
    ).passed is False

    # Similarity scale supporting fractions & irrationals
    assert dispatch_stem_answer(
        r"1:\sqrt{2}", r"\sqrt{2}:2", subject_id="j_math", verifier_plugin="math_school", checker="check_similarity_scale"
    ).passed is True
    assert dispatch_stem_answer(
        "1:4", "1/4", subject_id="j_math", verifier_plugin="math_school", checker="check_similarity_scale"
    ).passed is True
    assert dispatch_stem_answer(
        "1:4", "1:2", subject_id="j_math", verifier_plugin="math_school", checker="check_similarity_scale"
    ).passed is False

    # Multi-kv strict binding before branch splitting
    r_kv_ok = dispatch_stem_answer(
        "Delta=17, x1+x2=5, x1*x2=2",
        "x1*x2=2, x1+x2=5, Delta=17",
        subject_id="j_math",
        verifier_plugin="math_school",
        checker="check_vieta_delta",
    )
    assert r_kv_ok is not None and r_kv_ok.passed is True
    r_kv_swap = dispatch_stem_answer(
        "Delta=17, x1+x2=5, x1*x2=2",
        "Delta=17, x1+x2=2, x1*x2=5",
        subject_id="j_math",
        verifier_plugin="math_school",
        checker="check_vieta_delta",
    )
    assert r_kv_swap is not None and r_kv_swap.passed is False

    r_mm_ok = dispatch_stem_answer(
        "min=0@3, max=8@5", "max=8@5, min=0@3", subject_id="j_math", verifier_plugin="math_school", checker="check_quad_interval"
    )
    assert r_mm_ok is not None and r_mm_ok.passed is True
    r_mm_bad = dispatch_stem_answer(
        "min=0@3, max=8@5", "min=0@5, max=8@3", subject_id="j_math", verifier_plugin="math_school", checker="check_quad_interval"
    )
    assert r_mm_bad is not None and r_mm_bad.passed is False

    # Every single one of the 31 j_math checkers must NEVER return hm_* under subject_id="j_math"
    for chk in J_MATH_31_CHECKERS:
        res = dispatch_stem_answer(
            "42",
            "999",
            subject_id="j_math",
            verifier_plugin="math_school",
            checker=chk,
        )
        assert res is not None and res.passed is False
        assert not res.misconception_code.startswith("hm_"), f"{chk} leaked {res.misconception_code}"


# ---------------------------------------------------------------------------
# j_phys: all 22 checkers, units, temp_point, unit_family, symbolic, 0 hp_*
# ---------------------------------------------------------------------------


def test_jphys_all_22_checkers_and_no_hp_leak() -> None:
    samples: dict[str, tuple[str, str, str]] = {
        "check_acoustics_wave": ("20 Hz", "20 Hz", "50 Hz"),
        "check_archimedes_vdisp": ("4 N", "4 N", "8 N"),
        "check_avg_velocity": ("6 m/s", "6.0 m/s", "8 m/s"),
        "check_buoyancy_float_sink": ("漂浮", "漂浮", "下沉"),
        "check_circuit_fault_tree": ("L1断路", "L1断路", "L2短路"),
        "check_closed_choice": ("B", "B", "A"),
        "check_dynamic_circuit_rheostat": ("变小", "变小", "变大"),
        "check_electromagnetism_rules": ("左N右S", "左N右S", "左S右N"),
        "check_force_friction_balance": ("20 N", "20 N", "30 N"),
        "check_heater_joule_power": ("2400 J", "2.4 kJ", "1200 J"),
        "check_hydrostatic_p": ("3000 Pa", "3 kPa", "2000 Pa"),
        "check_instrument_reading": ("2.40 cm", "2.40 cm", "2.4 cm"),
        "check_ohm_correspondence": ("2 A", "2 A", "0.5 A"),
        "check_optics_ray_lens": ("倒立放大实像", "倒立放大实像", "倒立缩小实像"),
        "check_power_formula": ("18 W", "18 W", "9 W"),
        "check_series_parallel_r": ("4 Ω", "4 Ω", "12 Ω"),
        "check_si_dimensions": ("15 m/s", "54 km/h", "10 m/s"),
        "check_simple_machine_work_eff": ("80%", "80.0%", "60%"),
        "check_solid_liquid_pressure": ("4000 Pa", "4 kPa", "40 Pa"),
        "check_symbolic_formula": ("c = lambda * f", "c = \\lambda f", "c = f / \\lambda"),
        "check_thermal_calorimetry": ("84 kJ", "84000 J", "42 kJ"),
        "check_gravity_force": ("60 N", "60 N", "6 N"),
    }
    assert set(samples) == set(J_PHYS_22_CHECKERS)
    for chk, (exp, ok_ans, bad_ans) in samples.items():
        q_txt = "用刻度尺测量并估读长度" if chk == "check_instrument_reading" else ""
        r_ok = dispatch_stem_answer(exp, ok_ans, question=q_txt, subject_id="j_phys", verifier_plugin="physics", checker=chk)
        assert r_ok is not None and r_ok.passed is True, f"{chk} failed valid case: {r_ok}"

        r_bad = dispatch_stem_answer(exp, bad_ans, question=q_txt, subject_id="j_phys", verifier_plugin="physics", checker=chk)
        assert r_bad is not None and r_bad.passed is False, f"{chk} accepted invalid case"
        assert not r_bad.misconception_code.startswith("hp_"), f"{chk} leaked {r_bad.misconception_code}"


def test_jphys_units_mmhg_rpm_rkwh_temp_point_unit_family_and_suffix() -> None:
    # 760 mmHg == 1.013e5 Pa (within 5e-4 atm tolerance)
    r_atm = dispatch_stem_answer(
        "1.013e5 Pa", "760 mmHg", subject_id="j_phys", verifier_plugin="physics", checker="check_solid_liquid_pressure"
    )
    assert r_atm is not None and r_atm.passed is True

    # r/min and r/(kW*h)
    r_rpm = dispatch_stem_answer(
        "3000 r/min", "50 r/s", subject_id="j_phys", verifier_plugin="physics", checker="check_si_dimensions"
    )
    assert r_rpm is not None and r_rpm.passed is True
    r_rkwh = dispatch_stem_answer(
        "3600 r/(kW*h)", "1 r/kJ", subject_id="j_phys", verifier_plugin="physics", checker="check_si_dimensions"
    )
    assert r_rkwh is not None and r_rkwh.passed is True

    # temp_point affine conversion: 0°C == 273.15 K, 0°C != 0 K
    assert dispatch_stem_answer(
        "0 °C", "273.15 K", subject_id="j_phys", verifier_plugin="physics", checker="check_thermal_calorimetry", quantity_kind="temp_point"
    ).passed is True
    assert dispatch_stem_answer(
        "0 °C", "0 K", subject_id="j_phys", verifier_plugin="physics", checker="check_thermal_calorimetry", quantity_kind="temp_point"
    ).passed is False

    # Dimensionless unit_family isolation: 50 dB != 50°
    assert dispatch_stem_answer(
        "50 dB", "50 °", subject_id="j_phys", verifier_plugin="physics", checker="check_acoustics_wave"
    ).passed is False

    # enforce_target_unit + unit_suffix
    r_suf = dispatch_stem_answer(
        "15 m/s", "54 km/h", subject_id="j_phys", verifier_plugin="physics", checker="check_si_dimensions", unit_suffix="m/s", enforce_target_unit=True
    )
    assert r_suf is not None and r_suf.passed is False
    r_suf_ok = dispatch_stem_answer(
        "15 m/s", "15", subject_id="j_phys", verifier_plugin="physics", checker="check_si_dimensions", unit_suffix="m/s", enforce_target_unit=True
    )
    assert r_suf_ok is not None and r_suf_ok.passed is True


def test_jphys_symbolic_preprocessing_and_steps() -> None:
    # Delta_U / Delta_I must NOT cancel to U / I
    r_delta = dispatch_stem_answer(
        "Delta_U / Delta_I", "U / I", subject_id="j_phys", verifier_plugin="physics", checker="check_symbolic_formula"
    )
    assert r_delta is not None and r_delta.passed is False

    # Chinese subscript & F(L1+L2) -> F*(L1+L2)
    r_cn = dispatch_stem_answer(
        "R_总 = R_1 + R_2", "R_总 = R_2 + R_1", subject_id="j_phys", verifier_plugin="physics", checker="check_symbolic_formula"
    )
    assert r_cn is not None and r_cn.passed is True
    r_mul = dispatch_stem_answer(
        "F*(L_1 + L_2)", "F(L_1 + L_2)", subject_id="j_phys", verifier_plugin="physics", checker="check_symbolic_formula"
    )
    assert r_mul is not None and r_mul.passed is True

    # +C integration constant is NOT accepted in junior physics symbolic formulas
    r_no_c = dispatch_stem_answer(
        "U*I*t", "U*I*t + C", subject_id="j_phys", verifier_plugin="physics", checker="check_symbolic_formula"
    )
    assert r_no_c is not None and r_no_c.passed is False

    # Steps check under j_phys catches junior traps and never emits hp_*
    step_res = dispatch_stem_steps(
        ["V_排 = V_物 = 500 cm^3"],
        question="木块漂浮在水面上求浮力",
        expected_answer="2 N",
        subject_id="j_phys",
        verifier_plugin="physics",
        checker="check_buoyancy_float_sink",
    )
    assert step_res is not None
    assert step_res.get("all_valid") is False
    assert step_res.get("misconception_code") == "jp_buoyancy_v_disp_mix"
    assert not str(step_res.get("misconception_code", "")).startswith("hp_")


# ---------------------------------------------------------------------------
# j_chem: all 9 check_jchem_*, rubric.*, HS blocking, 0 hc_* leaks
# ---------------------------------------------------------------------------


def test_jchem_all_9_checkers_and_no_hc_leak() -> None:
    # 1. check_jchem_formula_valence
    assert dispatch_stem_answer("Fe2(SO4)3", "Fe_2(SO_4)_3", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_formula_valence").passed is True
    r_val = dispatch_stem_answer("+7", "7+", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_formula_valence")
    assert r_val is not None and r_val.passed is False
    assert r_val.misconception_code.startswith("jc_")

    # 2. check_jchem_equation (arrows + conditions + medium)
    assert dispatch_stem_answer(
        "CaCO3 + 2HCl = CaCl2 + H2O + CO2↑",
        "CaCO3 + 2HCl == CaCl2 + H2O + CO2↑",
        subject_id="j_chem",
        verifier_plugin="chemistry",
        checker="check_jchem_equation",
    ).passed is True
    r_eq = dispatch_stem_answer(
        "2KMnO4 =[△] K2MnO4 + MnO2 + O2↑",
        "KMnO4 = K2MnO4 + MnO2 + O2↑",
        subject_id="j_chem",
        verifier_plugin="chemistry",
        checker="check_jchem_equation",
    )
    assert r_eq is not None and r_eq.passed is False
    assert not r_eq.misconception_code.startswith("hc_")

    # 3. check_jchem_solubility (20% == 20.0%, rejects omitted % -> 0.2 or 25%)
    assert dispatch_stem_answer("20%", "20.0%", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_solubility").passed is True
    assert dispatch_stem_answer("20%", "25%", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_solubility").passed is False

    # 4. check_jchem_double_disp (equation + insoluble reactant precondition via mode)
    assert dispatch_stem_answer(
        "BaCl2 + Na2SO4 = BaSO4↓ + 2NaCl",
        "BaCl2 + Na2SO4 == BaSO4↓ + 2NaCl",
        subject_id="j_chem",
        verifier_plugin="chemistry",
        checker="check_jchem_double_disp",
    ).passed is True
    r_dd = dispatch_stem_answer(
        "不能反应",
        "能反应",
        subject_id="j_chem",
        verifier_plugin="chemistry",
        checker="check_jchem_double_disp",
        problem_context={"mode": "can_react", "reactants": ["CaCO3", "NaOH"]},
    )
    assert r_dd is not None and r_dd.passed is False and not r_dd.misconception_code.startswith("hc_")

    # 5. check_jchem_metal_disp (Fe -> Fe2+, activity)
    assert dispatch_stem_answer(
        "Fe + CuSO4 = FeSO4 + Cu", "Fe + CuSO4 = FeSO4 + Cu", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_metal_disp"
    ).passed is True
    r_md = dispatch_stem_answer(
        "Fe + 2HCl = FeCl2 + H2↑", "2Fe + 6HCl = 2FeCl3 + 3H2↑", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_metal_disp"
    )
    assert r_md is not None and r_md.passed is False and not r_md.misconception_code.startswith("hc_")

    # 6. check_jchem_formula_mass
    assert dispatch_stem_answer("1:8", "1:8", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_formula_mass").passed is True
    assert dispatch_stem_answer("1:8", "2:1", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_formula_mass").passed is False

    # 7. check_jchem_gas_apparatus
    assert dispatch_stem_answer(
        "向上排空气法", "向上排空气法", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_gas_apparatus"
    ).passed is True
    assert dispatch_stem_answer(
        "向上排空气法", "排水法", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_gas_apparatus"
    ).passed is False

    # 8. check_jchem_impurity
    assert dispatch_stem_answer(
        "Ca(OH)2",
        "Ca(OH)2",
        subject_id="j_chem",
        verifier_plugin="chemistry",
        checker="check_jchem_impurity",
        problem_context={"host": "NaOH", "impurity": "Na2CO3"},
    ).passed is True
    assert dispatch_stem_answer(
        "Ca(OH)2",
        "BaCl2",
        subject_id="j_chem",
        verifier_plugin="chemistry",
        checker="check_jchem_impurity",
        problem_context={"host": "NaOH", "impurity": "Na2CO3"},
    ).passed is False
    # Crude salt 5-rule order: BaCl2 must precede Na2CO3, filter must precede HCl
    assert dispatch_stem_answer(
        "pure",
        json.dumps({"step_sequence": ["NaOH", "BaCl2", "Na2CO3", "filter", "HCl", "evaporate"]}),
        subject_id="j_chem",
        verifier_plugin="chemistry",
        checker="check_jchem_impurity",
    ).passed is True
    assert dispatch_stem_answer(
        "pure",
        json.dumps({"step_sequence": ["NaOH", "Na2CO3", "BaCl2", "filter", "HCl"]}),
        subject_id="j_chem",
        verifier_plugin="chemistry",
        checker="check_jchem_impurity",
    ).passed is False

    # 9. check_jchem_numeric_ratio
    assert dispatch_stem_answer("3:8:11", "3:8:11", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_numeric_ratio").passed is True
    assert dispatch_stem_answer("44 g", "44 g", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_numeric_ratio").passed is True
    assert dispatch_stem_answer("44 g", "22 g", subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_numeric_ratio").passed is False
    # Bug 4 regression: allow_ratio_percent_equiv=True works directly and via problem_context, while default False rejects
    assert chemistry.check_jchem_numeric_ratio("50%", "0.5").passed is False
    assert chemistry.check_jchem_numeric_ratio("50%", "0.5", allow_ratio_percent_equiv=True).passed is True
    assert dispatch_stem_answer(
        "50%",
        "0.5",
        subject_id="j_chem",
        verifier_plugin="chemistry",
        checker="check_jchem_numeric_ratio",
        problem_context={"allow_ratio_percent_equiv": True},
    ).passed is True

    for chk in J_CHEM_9_CHECKERS:
        res = dispatch_stem_answer("1:2", "99:1", subject_id="j_chem", verifier_plugin="chemistry", checker=chk)
        assert res is not None and res.passed is False
        assert not res.misconception_code.startswith("hc_"), f"{chk} leaked {res.misconception_code}"


def test_jchem_rubric_handlers_and_hs_blocking() -> None:
    # rubric.concept_3pt and rubric.exp_design_3pt NEVER fall back to jc_valence_sum_nonzero
    r_c = dispatch_stem_answer(
        "是否有新物质生成；铁生锈生成氧化铁属于化学变化",
        "生成了新物质氧化铁，因此是化学变化",
        subject_id="j_chem",
        checker="rubric.concept_3pt",
    )
    assert r_c is not None and r_c.passed is True
    assert r_c.misconception_code != "jc_valence_sum_nonzero"

    r_c_bad = dispatch_stem_answer(
        "密闭容器验证质量守恒；不漏气",
        "敞口容器漏气",
        subject_id="j_chem",
        checker="rubric.exp_design_3pt",
    )
    assert r_c_bad is not None and r_c_bad.passed is False
    assert r_c_bad.misconception_code != "jc_valence_sum_nonzero"

    s_rub = dispatch_stem_steps(
        ["检查装置气密性", "密闭容器防止二氧化碳逸出"],
        expected_answer="密闭容器防止气体逸出",
        subject_id="j_chem",
        checker="rubric.exp_design_3pt",
    )
    assert s_rub is not None and s_rub.get("all_valid") is True

    # HS-only checkers and HS concepts blocked under j_chem
    for hs_chk in ("check_stp_224_trap", "check_equilibrium_k", "check_ksp_precipitation"):
        r_blk = dispatch_stem_answer("1 mol", "1 mol", subject_id="j_chem", verifier_plugin="chemistry", checker=hs_chk)
        assert r_blk is not None and r_blk.passed is False
        assert not r_blk.misconception_code.startswith("hc_")

    for hs_ans in ("2 mol", "22.4 L", "K_a = 1e-5", "K_sp = 1e-10"):
        r_hs = dispatch_stem_answer("20 g", hs_ans, subject_id="j_chem", verifier_plugin="chemistry", checker="check_jchem_numeric_ratio")
        assert r_hs is not None and r_hs.passed is False
        assert not r_hs.misconception_code.startswith("hc_")


# ---------------------------------------------------------------------------
# KC Templates & Diagnostic Templates parity & zero-leak checks
# ---------------------------------------------------------------------------


def test_kc_templates_cover_all_134_anchors_and_flagships_and_fixes() -> None:
    # Verify _jm_m2_k7 excludes m=1 across multiple seeds
    for s in range(30):
        spec = KC_TEMPLATE_REGISTRY["j_math.m2.k7"](random.Random(s))
        assert "m = 1" not in spec.stem_zh and "m=1" not in spec.stem_zh

    # Verify _jp_m8_k5 tests Faraday induction, not EM wave wavelength
    spec_em = KC_TEMPLATE_REGISTRY["j_phys.m8.k5"](random.Random(7))
    assert "电磁波" not in spec_em.stem_zh and "电磁感应" in (spec_em.explanation_zh + spec_em.correct_zh)

    # Verify generic quality invariant preserved
    assert get_template_quality("any.kc", "math_school.check_sign_flip") == "generic"
    assert get_template_quality("any.kc", "chemistry.check_atom_balance") == "generic"

    reg = loader.get_atlas_registry()
    total_anchors = 0
    total_v2_registered = 0
    for sid, expected_v2_count in (("j_math", 47), ("j_phys", 45), ("j_chem", 42)):
        anchors: set[str] = set()
        for kc in reg.iter_all_kcs():
            if kc.subject_id == sid and getattr(kc, "is_placement_anchor", False):
                anchors.add(kc.atlas_kc_id)
        total_anchors += len(anchors)

        targets: set[str] = set(anchors)
        for kcid in KC_TEMPLATE_REGISTRY:
            if kcid.startswith(sid + ".") and ".m" not in kcid:
                targets.add(kcid)
        assert len(targets) == expected_v2_count
        total_v2_registered += len(targets)

        seen_fns: set[object] = set()
        seen_stems: set[str] = set()
        for kcid in sorted(targets):
            fn = KC_TEMPLATE_REGISTRY.get(kcid)
            assert fn is not None, f"Missing {kcid} in KC_TEMPLATE_REGISTRY"
            assert fn not in seen_fns, f"Shared callable on {kcid}"
            seen_fns.add(fn)
            item = render_diagnostic_item(f"diag.{kcid}", seed=7)
            assert item.template_quality == "dedicated"
            norm_stem = re.sub(r"^【[^】]+】", "", item.prompt_zh).strip()
            assert norm_stem not in seen_stems, f"Duplicate normalized stem for {kcid}"
            seen_stems.add(norm_stem)
            assert len(set(item.options.values())) == 4
            for mcode in item.distractor_misconceptions.values():
                assert mcode in MISCONCEPTION_TAXONOMY
                if sid == "j_chem":
                    assert not mcode.startswith("hc_")
            if sid == "j_chem":
                blob = " ".join([item.prompt_zh, item.prompt_en, item.explanation_zh or ""] + list(item.options.values()))
                for hs in ("22.4", "K_a", "K_sp", "hc_", "摩尔", "mol"):
                    pat = rf"\b{re.escape(hs)}\b" if hs.isascii() else re.escape(hs)
                    assert not re.search(pat, blob, re.IGNORECASE if hs == "mol" else 0), f"HS leak {hs} in {kcid}"
    assert total_anchors == 94
    assert total_v2_registered == 134

    # Verify fallback _SUBJECT_GENERATORS have 0 hm_/hp_/hc_ leaks
    for gen_fn, bad_pref in [(_gen_j_math, "hm_"), (_gen_j_phys, "hp_"), (_gen_j_chem, "hc_")]:
        for chk in sorted(_SPECIALIZED_DIAG_CHECKERS) + ["fallback_generic"]:
            d = gen_fn(random.Random(7), chk, "测试KC", "")
            for _, mcode in d["distractors"]:
                assert not mcode.startswith(bad_pref), f"{gen_fn.__name__}({chk}) leaked {mcode}"
                assert mcode in MISCONCEPTION_TAXONOMY, f"{gen_fn.__name__}({chk}) unknown code {mcode}"
