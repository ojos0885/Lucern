"""Deterministic offline parameterized diagnostic items & worked-example ladders.

Zero LLM calls, < 5ms per item, seeded reproducibility for `(template_id, seed)`.
Every choice item guarantees all 3 distractors map to valid STEM misconception
codes in `MISCONCEPTION_TAXONOMY`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction
import hashlib
import random
import re
from typing import Any, Literal

from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY

from .choice_sanitizer import (
    detect_option_spoiler_leak,
    normalize_spaced_inline_math,
    sanitize_student_choice_text,
)
from .kc_templates import KC_TEMPLATE_REGISTRY


@dataclass(frozen=True, slots=True)
class DiagnosticItem:
    template_id: str
    atlas_kc_id: str
    question_type: Literal["choice", "short"]
    prompt_zh: str
    prompt_en: str
    options: dict[str, str] = field(default_factory=dict)
    correct_answer: str = ""
    distractor_misconceptions: dict[str, str] = field(default_factory=dict)
    verifier_plugin: str = "math_school"
    checker: str = "check_sign_flip"
    guess: float = 0.20
    slip: float = 0.10
    template_quality: Literal["dedicated", "generic"] = "generic"
    explanation_zh: str = ""
    explanation_en: str = ""
    steps_zh: tuple[str, ...] = ()

    @property
    def misconception_by_option(self) -> dict[str, str]:
        return self.distractor_misconceptions


_SPECIALIZED_DIAG_CHECKERS: frozenset[str] = frozenset({
    # j_math
    "check_frac_addition",
    "check_ineq_flip",
    "check_sqrt_square_abs",
    "check_quad_degenerate",
    "check_similarity_scale",
    "check_angle_dms_calc",
    "check_inv_prop_area",
    "check_radical_simplest",
    "check_solid_net_view",
    "check_geom_proof_chain",
    "check_triangle_cong",
    "check_factor_complete",
    "check_denom_nonzero",
    "check_quad_vertex",
    "check_quad_interval",
    "check_circle_angle",
    "check_right_trig",
    "check_pythagoras",
    "check_vieta_delta",
    "check_linear_solve",
    "check_linear_system",
    "check_ineq_system",
    "check_line_params",
    "check_coord_stat",
    "check_like_terms",
    "check_word_equation",
    "check_interval_notation",
    # j_phys
    "check_series_parallel_r",
    "check_avg_velocity",
    "check_instrument_reading",
    "check_acoustics_wave",
    "check_buoyancy_float_sink",
    "check_circuit_fault_tree",
    "check_dynamic_circuit_rheostat",
    "check_electromagnetism_rules",
    "check_force_friction_balance",
    "check_heater_joule_power",
    "check_optics_ray_lens",
    "check_simple_machine_work_eff",
    "check_solid_liquid_pressure",
    "check_thermal_calorimetry",
    "check_archimedes_vdisp",
    "check_hydrostatic_p",
    "check_power_formula",
    "check_ohm_law",
    "check_energy_conserv",
    # h_math
    "check_log_domain",
    "check_geom_q1_case",
    "check_abs_branches",
    # h_phys
    "check_brake_stop_time",
    "check_incline_decomp",
    "check_closed_circuit_r",
    # h_chem (22 specialized; keep check_atom_balance, check_charge_balance, check_ph_mixing OUT)
    "check_crystal_unit_cell",
    "check_electrochem_poles",
    "check_electron_config",
    "check_equilibrium_k",
    "check_experiment_process_logic",
    "check_ice_table_kp",
    "check_ionic_splitting",
    "check_ksp_precipitation",
    "check_lechatelier_shift",
    "check_limiting_reagent",
    "check_molarity_solution",
    "check_organic_stoich_isomer",
    "check_organic_valence",
    "check_periodic_property",
    "check_reaction_rate",
    "check_redox_electrons",
    "check_stp_224_trap",
    "check_substance_classification",
    "check_thermochem_hess",
    "check_three_conservations",
    "check_titration_quantitative",
    "check_vsepr_hybrid",
    # h_bio (21 canonical + 1 alias; keep check_selfing_vs_random, check_two_trait_prob, check_division_counts, check_concept_rubric OUT)
    "check_action_potential",
    "check_base_pairing",
    "check_calvin_and_light_shift",
    "check_double_digest_electrophoresis",
    "check_epistasis_and_linkage",
    "check_free_dntp_and_isotope",
    "check_free_dntp_count",
    "check_galvanometer_deflection",
    "check_hardy_weinberg",
    "check_lethal_renorm",
    "check_logistic_k_half",
    "check_mark_recapture",
    "check_microbe_dilution_count",
    "check_net_gross_photo",
    "check_pcr_cycles_and_primer",
    "check_pedigree_cond_prob",
    "check_pedigree_mode",
    "check_peptide_stoich",
    "check_resp_liquid_drop",
    "check_respiration_ratio",
    "check_semiconserv_rep",
    "check_trophic_energy_bounds",
    # j_chem
    "check_jchem_formula_valence",
    "check_jchem_equation",
    "check_jchem_metal_disp",
    "check_jchem_double_disp",
    "check_jchem_solubility",
    "check_jchem_formula_mass",
    "check_jchem_gas_apparatus",
    "check_jchem_impurity",
    "check_jchem_numeric_ratio",
    # u_calc
    "check_trig_deriv",
    "check_antideriv_const",
    # u_linalg
    "check_det_scalar_pow",
    "check_rank_nullity",
    # u_prob
    "check_var_linear_scale",
    "check_normal_z_score",
})


def _normalize_checker_name(checker: str) -> tuple[str, str]:
    """Normalize ``<plugin>.<checker>`` or bare ``<checker>`` into ``(plugin, bare_checker)``."""
    clean = str(checker or "").strip()
    if not clean:
        return ("", "")
    try:
        from deeptutor.services.practice import stem_verifiers as _sv

        fn = getattr(_sv, "normalize_checker_name", None)
        if callable(fn):
            res = fn(clean)
            if isinstance(res, tuple) and len(res) == 2:
                return (str(res[0] or "").strip(), str(res[1] or "").strip())
            if isinstance(res, str):
                clean = res.strip()
    except Exception:  # noqa: BLE001
        pass
    if "." in clean:
        prefix, bare = clean.split(".", 1)
        return (prefix.strip(), bare.strip())
    return ("", clean)


def get_template_quality(atlas_kc_id: str, checker: str = "") -> Literal["dedicated", "generic"]:
    """Return ``"dedicated"`` only for KC-specific templates or unique single-KC checkers."""
    kid = str(atlas_kc_id or "").strip()
    if kid in KC_TEMPLATE_REGISTRY:
        return "dedicated"
    _, bare_checker = _normalize_checker_name(checker)
    if bare_checker in _SPECIALIZED_DIAG_CHECKERS:
        return "dedicated"
    return "generic"


def _seeded_rng(template_id: str, seed: int | str) -> random.Random:
    digest = hashlib.sha256(f"{template_id}::{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


_UNIVERSAL_FALLBACK_CODES: tuple[str, ...] = (
    "formula_misapplied",
    "sign_inversion",
    "domain_boundary_omitted",
    "converse_confusion",
)


def _same_subject_fallback_pool(
    subject_id: str,
    preferred_codes: Sequence[str] = (),
) -> list[str]:
    """Return ordered valid STEM misconception codes for ``subject_id`` (same-subject first, then universal)."""
    pool: list[str] = []
    seen: set[str] = set()

    def _add(code: str) -> None:
        if code and code not in seen and code in MISCONCEPTION_TAXONOMY:
            meta = MISCONCEPTION_TAXONOMY[code]
            if meta.get("track") == "stem":
                seen.add(code)
                pool.append(code)

    for code in preferred_codes:
        meta = MISCONCEPTION_TAXONOMY.get(code)
        if meta and meta.get("track") == "stem" and (
            not subject_id or meta.get("subject_id") in (subject_id, "universal")
        ):
            _add(code)

    if subject_id:
        for code, meta in MISCONCEPTION_TAXONOMY.items():
            if meta.get("track") == "stem" and meta.get("subject_id") == subject_id:
                _add(code)

    for code in _UNIVERSAL_FALLBACK_CODES:
        _add(code)
    return pool


def _shuffle_mcq(
    rng: random.Random,
    correct_text: str,
    distractors: list[tuple[str, str]],
    *,
    subject_id: str = "",
    preferred_codes: Sequence[str] = (),
) -> tuple[dict[str, str], str, dict[str, str]]:
    """Shuffle 1 correct option + 3 (text, misconception_code) distractors into A/B/C/D with unique codes."""
    fallback_pool = _same_subject_fallback_pool(subject_id, preferred_codes)
    items: list[tuple[str, str, bool]] = [(correct_text, "", True)]
    seen_text = {correct_text}
    used_codes: set[str] = set()

    def _pick_distinct_code(candidate: str) -> str:
        if candidate in MISCONCEPTION_TAXONOMY and candidate not in used_codes:
            used_codes.add(candidate)
            return candidate
        for fb in fallback_pool:
            if fb not in used_codes:
                used_codes.add(fb)
                return fb
        return "formula_misapplied"

    for d_text, d_code in distractors:
        txt = str(d_text or "").strip()
        if not txt or txt in seen_text:
            raise AssertionError(f"Duplicate/empty diagnostic option for {subject_id}: {txt!r}")
        seen_text.add(txt)
        code = _pick_distinct_code(d_code)
        items.append((txt, code, False))
    if len(items) != 4:
        raise AssertionError(
            f"Expected 4 distinct diagnostic options for {subject_id}, got {len(items)}"
        )
    rng.shuffle(items)
    letters = ("A", "B", "C", "D")
    options: dict[str, str] = {}
    misc_map: dict[str, str] = {}
    corr_letter = "A"
    for letter, (txt, code, is_corr) in zip(letters, items, strict=True):
        options[letter] = txt
        if is_corr:
            corr_letter = letter
        else:
            misc_map[letter] = code
    return options, corr_letter, misc_map


def _gen_j_math(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    if checker == "check_frac_addition":
        b = rng.choice([2, 3, 4, 5])
        d = rng.choice([3, 5, 7])
        if b == d:
            d += 1
        a, c = rng.randint(1, b - 1), rng.randint(1, d - 1)
        exact = Fraction(a, b) + Fraction(c, d)
        corr_str = f"{exact.numerator}/{exact.denominator}" if exact.denominator != 1 else str(exact.numerator)
        wrong_add = f"{a + c}/{b + d}"
        wrong_keep = f"{a + c}/{b * d}"
        sub_frac = abs(Fraction(a, b) - Fraction(c, d))
        wrong_sub = f"{sub_frac.numerator}/{sub_frac.denominator}" if sub_frac.denominator != 1 else str(sub_frac.numerator)
        used_vals = {corr_str}
        fallbacks = [
            f"{a * d + c * b}/{b + d}",
            f"{a + c + 1}/{b * d}",
            f"{a + c}/{b}",
            f"{a + c + 1}/{b + d}",
        ]
        dist_pairs: list[tuple[str, str]] = []
        for cand, code in (
            (wrong_add, "jm_fraction_add_denom"),
            (wrong_keep, "formula_misapplied"),
            (wrong_sub, "sign_inversion"),
        ):
            chosen = cand
            if chosen in used_vals:
                for fb in fallbacks:
                    if fb not in used_vals:
                        chosen = fb
                        break
            used_vals.add(chosen)
            dist_pairs.append((chosen, code))
        return {
            "qtype": "choice",
            "zh": f"计算分式/分数之和 $\\frac{{{a}}}{{{b}}} + \\frac{{{c}}}{{{d}}}$ 的值为：",
            "en": f"Compute $\\frac{{{a}}}{{{b}}} + \\frac{{{c}}}{{{d}}}$:",
            "correct": corr_str,
            "distractors": dist_pairs,
        }
    if checker == "check_ineq_flip":
        k = rng.choice([2, 3, 4, 5])
        m = rng.randint(2, 8)
        rhs = k * m
        return {
            "qtype": "choice",
            "zh": f"解不等式 $-{k}x > {rhs}$，正确的解集是：",
            "en": f"Solve the inequality $-{k}x > {rhs}$:",
            "correct": f"x < -{m}",
            "distractors": [
                (f"x > -{m}", "jm_ineq_neg_no_flip"),
                (f"x < {m}", "sign_inversion"),
                (f"x > {m}", "jm_transposition_no_flip"),
            ],
        }
    if checker == "check_sqrt_square_abs":
        val = rng.choice([-3, -4, -5, -7])
        return {
            "qtype": "choice",
            "zh": f"当 $x = {val}$ 时，算术平方根 $\\sqrt{{x^2}}$ 的值是：",
            "en": f"When $x = {val}$, evaluate $\\sqrt{{x^2}}$:",
            "correct": str(abs(val)),
            "distractors": [
                (str(val), "jm_sqrt_drop_abs"),
                (f"±{abs(val)}", "formula_misapplied"),
                (str(val * val), "coefficient_dropped"),
            ],
        }
    if checker == "check_quad_degenerate":
        b = rng.choice([2, 3, 4])
        return {
            "qtype": "choice",
            "zh": f"关于 $x$ 的方程 $ax^2 + {b}x - 1 = 0$ 有实数解，当 $a = 0$ 时它退化为：",
            "en": f"For $ax^2 + {b}x - 1 = 0$, when $a = 0$ it reduces to:",
            "correct": f"一次方程，唯一解 x = 1/{b}",
            "distractors": [
                ("无解，因为二次项系数不能为0", "jm_quad_leading_zero"),
                ("仍是二次方程，有两个实根", "jm_vieta_sign_error"),
                (f"一次方程，唯一解 x = -1/{b}", "sign_inversion"),
            ],
        }
    if checker == "check_similarity_scale":
        k = rng.choice([2, 3, 4, 5])
        return {
            "qtype": "choice",
            "zh": f"两个相似三角形的相似比为 $1:{k}$，则它们的面积之比为：",
            "en": f"Two similar triangles have ratio $1:{k}$. What is the ratio of their areas?",
            "correct": f"1:{k * k}",
            "distractors": [
                (f"1:{k}", "jm_similarity_ratio_sq"),
                (f"{k * k}:1", "formula_misapplied"),
                (f"1:{k ** 3}", "coefficient_dropped"),
            ],
        }
    if checker == "check_angle_dms_calc":
        deg, mins = rng.choice([(35, 24), (42, 36), (51, 18)])
        comp_deg = 89 - deg
        comp_min = 60 - mins
        return {
            "qtype": "choice",
            "zh": f"已知 $\\alpha = {deg}^\\circ{mins}'$（度分秒采用 60 进制），则 $\\alpha$ 的余角为：",
            "en": f"Given $\\alpha = {deg}^\\circ{mins}'$ (base 60), find its complement:",
            "correct": f"{comp_deg}°{comp_min}'",
            "distractors": [
                (f"{99 - deg}°{100 - mins}'", "jm_angle_ray_in_out_omit"),
                (f"{179 - deg}°{comp_min}'", "jm_comp_supp_swap"),
                (f"{comp_deg + 1}°{comp_min}'", "formula_misapplied"),
            ],
        }
    if checker == "check_inv_prop_area":
        area = rng.choice([3, 4, 5])
        return {
            "qtype": "choice",
            "zh": f"点 $P$ 在第二象限反比例函数 $y=\\frac{{k}}{{x}}$ 上，$PA\\perp x$ 轴于 $A$ 且 $S_{{\\triangle POA}}={area}$，则 $k$ 为：",
            "en": f"Point $P$ is in Quadrant II on $y=k/x$ with $PA \\perp x$-axis and area $(\\triangle POA)={area}$. Find $k$:",
            "correct": f"-{area * 2}",
            "distractors": [
                (f"{area * 2}", "jm_inv_prop_k_area_sign"),
                (f"-{area}", "coefficient_dropped"),
                (f"{area}", "sign_inversion"),
            ],
        }
    if checker == "check_radical_simplest":
        n, k = rng.choice([(12, 2), (18, 3), (20, 2)])
        inner = n // (k * k)
        return {
            "qtype": "choice",
            "zh": f"将二次根式 $\\sqrt{{{n}}}$ 化为最简二次根式，结果正确的是：",
            "en": f"Simplify $\\sqrt{{{n}}}$ to simplest radical form:",
            "correct": f"{k}√{inner}",
            "distractors": [
                (f"√{n}", "jm_radical_not_simplest"),
                (f"{inner}√{k}", "formula_misapplied"),
                (f"±{k}√{inner}", "jm_sqrt_vs_arith_sqrt_sign"),
            ],
        }
    if checker == "check_solid_net_view":
        return {
            "qtype": "choice",
            "zh": "在“1-4-1”型正方体展开图中，判断相对面的口诀是：",
            "en": "In a 1-4-1 cube net, how do you locate opposite faces?",
            "correct": "同行或同列隔一个面即相间不相邻，且“Z”字两端为对面",
            "distractors": [
                ("公共边相邻的两个正方形互为对面", "jm_coord_sym_stat_err"),
                ("三视图中只要知道俯视图就能唯一确定小正方体总个数", "jm_geom_angle_cong_err"),
                ("展开图中所有外角顶点必定落在同一条边上", "formula_misapplied"),
            ],
        }
    if checker in {"check_geom_proof_chain", "check_triangle_cong"}:
        return {
            "qtype": "choice",
            "zh": "下列各组条件中，**不能**作为一般三角形全等判定定理的是：",
            "en": "Which condition does NOT guarantee congruence of two general triangles?",
            "correct": "SSA（两边和其中一边的对角对应相等）",
            "distractors": [
                ("SAS（两边和它们的夹角对应相等）", "jm_geom_angle_cong_err"),
                ("ASA（两角和它们的夹边对应相等）", "jm_cong_vertex_order_swap"),
                ("SSS（三边对应相等）", "jm_parallel_prop_vs_judge"),
            ],
        }
    if checker in {"check_freshman_dream", "check_factor_complete", "check_illegal_cancel"}:
        b = rng.choice([2, 3, 5])
        return {
            "qtype": "choice",
            "zh": f"运用完全平方公式展开 $(x + {b})^2$，正确的结果是：",
            "en": f"Expand $(x + {b})^2$:",
            "correct": f"x² + {2 * b}x + {b * b}",
            "distractors": [
                (f"x² + {b * b}", "formula_misapplied"),
                (f"x² + {b}x + {b * b}", "coefficient_dropped"),
                (f"x² - {2 * b}x + {b * b}", "sign_inversion"),
            ],
        }
    if checker in {"check_quad_vertex", "check_quad_interval", "check_vieta_delta", "check_line_params"}:
        h = rng.choice([2, 3, 4])
        k = rng.choice([1, 5])
        return {
            "qtype": "choice",
            "zh": f"抛物线 $y = (x - {h})^2 + {k}$ 的顶点坐标是：",
            "en": f"Find the vertex of $y = (x - {h})^2 + {k}$:",
            "correct": f"({h}, {k})",
            "distractors": [
                (f"(-{h}, {k})", "jm_quad_vertex_shift_opp"),
                (f"({h}, -{k})", "sign_inversion"),
                (f"({k}, {h})", "jm_coord_axis_dist_swap"),
            ],
        }
    if checker in {"check_pythagoras", "check_right_trig", "check_circle_angle"}:
        a, b, c = rng.choice([(3, 4, 5), (6, 8, 10), (5, 12, 13)])
        return {
            "qtype": "choice",
            "zh": f"直角三角形两条直角边分别为 ${a}$ 和 ${b}$，则斜边长为：",
            "en": f"Find the hypotenuse of a right triangle with legs {a} and {b}:",
            "correct": str(c),
            "distractors": [
                (str(a + b), "jm_pythagoras_hyp_swap"),
                (str(b - a), "formula_misapplied"),
                (str(c * c), "coefficient_dropped"),
            ],
        }
    if checker in {"check_abs_branches", "check_coord_stat", "check_denom_nonzero", "check_linear_solve", "check_linear_system", "check_ineq_system"}:
        c = rng.choice([3, 4, 5])
        return {
            "qtype": "choice",
            "zh": f"方程 $|x| = {c}$ 的全部实数解为：",
            "en": f"Solve $|x| = {c}$:",
            "correct": f"x = {c} 或 x = -{c}",
            "distractors": [
                (f"仅 x = {c}", "jm_abs_neg_sign_drop"),
                (f"仅 x = -{c}", "sign_inversion"),
                ("无解", "jm_ineq_endpt_open_closed"),
            ],
        }
    a = rng.randint(2, 6)
    b = rng.randint(3, 9)
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】化简 $-({a}x - {b})$ 的正确结果是：",
        "en": f"Simplify $-({a}x - {b})$:",
        "correct": f"-{a}x + {b}",
        "distractors": [
            (f"-{a}x - {b}", primary_misc or "jm_paren_minus_partial"),
            (f"{a}x + {b}", "sign_inversion"),
            (f"{a}x - {b}", "formula_misapplied"),
        ],
    }


def _gen_j_phys(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    if checker == "check_series_parallel_r":
        r1 = rng.choice([3, 6, 4, 12])
        r2 = rng.choice([6, 12, 4])
        req = Fraction(r1 * r2, r1 + r2)
        ans = f"{req.numerator}/{req.denominator} Ω" if req.denominator != 1 else f"{req.numerator} Ω"
        return {
            "qtype": "choice",
            "zh": f"将 $R_1 = {r1}\\,\\Omega$ 与 $R_2 = {r2}\\,\\Omega$ 两个电阻**并联**，总电阻为：",
            "en": f"Two resistors $R_1={r1}\\,\\Omega$ and $R_2={r2}\\,\\Omega$ in parallel have equivalent resistance:",
            "correct": ans,
            "distractors": [
                (f"{r1 + r2} Ω", "jp_parallel_r_sum_trap"),
                (f"{req.denominator}/{req.numerator} Ω" if req.numerator != 1 else f"1/{req.numerator} Ω", "jp_series_parallel_id_err"),
                (f"{abs(r1 - r2) or 1} Ω", "jp_ohm_local_mismatch"),
            ],
        }
    if checker == "check_si_dimensions":
        v_ms = rng.choice([5, 10, 15, 20, 25])
        v_kmh = round(v_ms * 3.6)
        return {
            "qtype": "choice",
            "zh": f"一辆汽车速度为 ${v_kmh}\\text{{ km/h}}$，换算为国际单位制 $\\text{{m/s}}$ 等于：",
            "en": f"Convert ${v_kmh}\\text{{ km/h}}$ to $\\text{{m/s}}$:",
            "correct": f"{v_ms} m/s",
            "distractors": [
                (f"{v_kmh} m/s", "jp_speed_unit_unconverted"),
                (f"{round(v_kmh * 3.6, 1)} m/s", "jp_si_area_vol_unit_err"),
                (f"{round(v_ms / 10, 2)} m/s", "jp_density_mass_unit_mix"),
            ],
        }
    if checker == "check_avg_velocity":
        v1, v2 = rng.choice([(4, 12), (3, 6), (2, 6), (6, 12)])
        avg = Fraction(2 * v1 * v2, v1 + v2)
        ans = f"{avg.numerator}/{avg.denominator} m/s" if avg.denominator != 1 else f"{avg.numerator} m/s"
        return {
            "qtype": "choice",
            "zh": f"物体前半程速度为 ${v1}\\text{{ m/s}}$，后半程速度为 ${v2}\\text{{ m/s}}$，全程平均速度为：",
            "en": f"First half distance at {v1} m/s, second half at {v2} m/s. Average speed:",
            "correct": ans,
            "distractors": [
                (f"{(v1 + v2) / 2:g} m/s", "jp_avg_speed_arith_mean"),
                (f"{v1 + v2} m/s", "formula_misapplied"),
                (f"{v1 * v2} m/s", "jp_speed_unit_unconverted"),
            ],
        }
    if checker == "check_instrument_reading":
        return {
            "qtype": "choice",
            "zh": "使用实验室双量程电压表或刻度尺进行规范读数时，下列做法正确的是：",
            "en": "Which instrument reading practice is correct for a dual-range voltmeter or ruler?",
            "correct": "刻度尺读数需视线垂直并估读到分度值下一位；电表先核对所接量程再乘对应分度值",
            "distractors": [
                ("电压表接 0–3 V 量程时可直接按 0–15 V 表盘读取", "jp_meter_range_5x_read_err"),
                ("温度计读零下温度时应从下方刻度往上数格", "jp_thermo_below_zero_read"),
                ("天平游码读数时看游码右侧边缘所对刻度", "jp_balance_scale_mass_err"),
            ],
        }
    if checker in {"check_buoyancy_float_sink", "check_archimedes_vdisp"}:
        g_air = rng.choice([5, 6, 8])
        f_show = g_air - 2
        return {
            "qtype": "choice",
            "zh": f"重为 ${g_air}\\text{{ N}}$ 的金属块全部浸没在水中时，弹簧测力计示数为 ${f_show}\\text{{ N}}$，此时所受浮力为：",
            "en": f"A ${g_air}\\text{{ N}}$ block submerged in water reads ${f_show}\\text{{ N}}$ on a spring scale. Find buoyant force:",
            "correct": "2 N",
            "distractors": [
                (f"{f_show} N", "jp_buoyancy_weighing_swap"),
                (f"{g_air + f_show} N", "formula_misapplied"),
                ("0 N", "jp_buoyancy_sink_bottom_zero"),
            ],
        }
    if checker in {"check_solid_liquid_pressure", "check_hydrostatic_p"}:
        h = rng.choice([0.2, 0.4, 0.5])
        p_val = int(round(1000 * 10 * h))
        return {
            "qtype": "choice",
            "zh": f"清水深度为 ${h}\\text{{ m}}$ 处的液体压强（取 $\\rho=10^3\\text{{ kg/m}}^3, g=10\\text{{ N/kg}}$）为：",
            "en": f"Find water pressure at depth ${h}\\text{{ m}}$ ($\\rho=1000\\text{{ kg/m}}^3, g=10\\text{{ N/kg}}$):",
            "correct": f"{p_val} Pa",
            "distractors": [
                (f"{p_val // 10} Pa", "jp_si_area_vol_unit_err"),
                (f"{p_val * 10} Pa", "jp_density_mass_unit_mix"),
                (f"{int(h * 100)} Pa", "jp_liquid_depth_from_bottom"),
            ],
        }
    if checker in {"check_optics_ray_lens", "check_acoustics_wave"}:
        f = rng.choice([10, 12])
        return {
            "qtype": "choice",
            "zh": f"焦距为 $f = {f}\\text{{ cm}}$ 的凸透镜，把物体放在 $u = {int(1.5 * f)}\\text{{ cm}}$ 处时所成像的性质是：",
            "en": f"A convex lens ($f={f}\\text{{ cm}}$) with object at $u={int(1.5 * f)}\\text{{ cm}}$ forms what image?",
            "correct": "倒立、放大的实像",
            "distractors": [
                ("倒立、缩小的实像", "jp_convex_lens_focal_err"),
                ("正立、放大的虚像", "jp_lens_converge_diverge_err"),
                ("等大、倒立的实像", "jp_plane_mirror_size_err"),
            ],
            "explanation_zh": f"因 $f = {f}\\text{{ cm}}$ 且 $f < u = {int(1.5 * f)}\\text{{ cm}} < 2f$，由凸透镜成像规律知成倒立、放大的实像（投影仪原理）。",
            "explanation_en": f"Since $f < u = {int(1.5 * f)}\\text{{ cm}} < 2f$, the convex lens forms an inverted, magnified real image (projector principle).",
        }
    if checker in {"check_force_friction_balance", "check_simple_machine_work_eff", "check_energy_conserv"}:
        push = rng.choice([25, 35, 45])
        return {
            "qtype": "choice",
            "zh": f"用 ${push}\\text{{ N}}$ 水平推力推水平地面木箱但未推动，木箱受到的静摩擦力大小为：",
            "en": f"A ${push}\\text{{ N}}$ horizontal push does not move a crate. Find the static friction force:",
            "correct": f"{push} N",
            "distractors": [
                (f"大于 {push} N", "jp_static_fric_vs_push"),
                ("0 N", "jp_force_sustain_motion"),
                (f"小于 {push} N", "jp_friction_dir_motion"),
            ],
        }
    if checker in {"check_thermal_calorimetry", "check_heater_joule_power", "check_power_formula"}:
        dt = rng.choice([20, 30, 50])
        q_kj = int(4.2 * 1 * dt)
        return {
            "qtype": "choice",
            "zh": f"将 $1\\text{{ kg}}$ 水温度**升高了** ${dt}^\\circ\\text{{C}}$（$c_\\text{{水}}=4.2\\times 10^3\\text{{ J/(kg}}\\cdot^\\circ\\text{{C)}}$），水吸收的热量为：",
            "en": f"Heat absorbed by $1\\text{{ kg}}$ water when its temperature rises by ${dt}^\\circ\\text{{C}}$:",
            "correct": f"{q_kj} kJ",
            "distractors": [
                (f"{q_kj // 10} kJ", "jp_specific_heat_dt_err"),
                (f"{dt * 42} kJ", "jp_heat_contain_temp_mix"),
                (f"{q_kj * 2} kJ", "jp_si_area_vol_unit_err"),
            ],
        }
    if checker in {"check_dynamic_circuit_rheostat", "check_circuit_fault_tree", "check_electromagnetism_rules", "check_ohm_law"}:
        return {
            "qtype": "choice",
            "zh": "家庭电路三孔插座的规范接线左、右、上三孔依次对应：",
            "en": "Standard wiring for a household 3-pin socket (left, right, top):",
            "correct": "左零、右火、上接地",
            "distractors": [
                ("左火、右零、上接地", "jp_house_circuit_safe_err"),
                ("上零、左火、右接地", "jp_series_parallel_id_err"),
                ("左零、右地、上接火", "jp_short_open_state_mix"),
            ],
        }
    i_val = rng.choice([2, 3])
    r_val = rng.choice([4, 5, 6])
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】串联电路电流 $I={i_val}\\text{{ A}}$，定值电阻 $R={r_val}\\,\\Omega$，其电功率为：",
        "en": f"Series current $I={i_val}\\text{{ A}}$ through $R={r_val}\\,\\Omega$. Power dissipated:",
        "correct": f"{i_val * i_val * r_val} W",
        "distractors": [
            (f"{i_val * r_val} W", primary_misc or "jp_power_series_parallel"),
            (f"{i_val * i_val * r_val * 2} W", "jp_ohm_local_mismatch"),
            (f"{round(r_val / i_val, 2)} W", "jp_series_parallel_id_err"),
        ],
    }


def _gen_h_math(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    if checker == "check_log_domain":
        a = rng.choice([1, 2, 3])
        return {
            "qtype": "choice",
            "zh": f"函数 $f(x) = \\ln(x - {a})$ 的定义域是：",
            "en": f"Domain of $f(x) = \\ln(x - {a})$:",
            "correct": f"({a}, +∞)",
            "distractors": [
                (f"[{a}, +∞)", "hm_log_arg_domain_drop"),
                ("(-∞, +∞)", "domain_boundary_omitted"),
                (f"(-∞, {a})", "hm_ineq_endpt_eq_err"),
            ],
        }
    if checker == "check_geom_q1_case":
        a1 = rng.choice([2, 3, 5])
        n = rng.choice([4, 5, 6])
        return {
            "qtype": "choice",
            "zh": f"等比数列首项 $a_1={a1}$，若公比 $q=1$，则前 ${n}$ 项和 $S_{{{n}}}$ 为：",
            "en": f"Geometric sequence with $a_1={a1}$ and ratio $q=1$. Sum $S_{{{n}}}$:",
            "correct": str(a1 * n),
            "distractors": [
                ("0/0 无意义", "hm_geom_sum_q1_omitted"),
                (str(a1), "hm_seq_n1_not_checked"),
                (str(a1 * (n - 1)), "coefficient_dropped"),
            ],
        }
    if checker == "check_abs_branches":
        c = rng.choice([2, 3, 4, 5])
        k = rng.choice([1, 2])
        return {
            "qtype": "choice",
            "zh": f"方程 $|x - {k}| = {c}$ 的全部实数解为：",
            "en": f"All real solutions of $|x - {k}| = {c}$:",
            "correct": f"x = {k + c} 或 x = {k - c}",
            "distractors": [
                (f"x = {k + c}", "hm_abs_neg_branch_drop"),
                (f"x = {k - c}", "sign_inversion"),
                (f"x = {c} 或 x = -{c}", "formula_misapplied"),
            ],
        }
    c = rng.choice([2, 3, 4])
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】已知 $f(x) = \\sqrt{{x - {c}}}$，则其定义域必须满足：",
        "en": f"For $f(x) = \\sqrt{{x - {c}}}$, the domain constraint is:",
        "correct": f"x ≥ {c}",
        "distractors": [
            (f"x > {c}", primary_misc or "hm_log_arg_domain_drop"),
            ("x ∈ R", "domain_boundary_omitted"),
            (
                f"x ≤ {c}",
                "hm_ineq_endpt_eq_err"
                if primary_misc != "hm_ineq_endpt_eq_err"
                else "hm_even_root_abs_drop",
            ),
        ],
    }


def _gen_h_phys(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    if checker == "check_brake_stop_time":
        v0 = rng.choice([10, 12, 16, 20])
        a = rng.choice([2, 4, 5])
        t_stop = v0 // a
        t_query = t_stop + rng.choice([2, 3])
        dist = (v0 * v0) // (2 * a)
        wrong_overshoot = v0 * t_query - (a * t_query * t_query) // 2
        return {
            "qtype": "choice",
            "zh": f"汽车以 $v_0={v0}\\text{{ m/s}}$ 匀减速刹车，加速度大小 $a={a}\\text{{ m/s}}^2$，经过 $t={t_query}\\text{{ s}}$ 内的位移为：",
            "en": f"Car brakes from $v_0={v0}\\text{{ m/s}}$ at deceleration $a={a}\\text{{ m/s}}^2$. Distance after $t={t_query}\\text{{ s}}$:",
            "correct": f"{dist} m",
            "distractors": [
                (f"{wrong_overshoot} m", "hp_brake_stop_overshoot"),
                (f"{v0 * t_query} m", "formula_misapplied"),
                (f"{dist * 2} m", "coefficient_dropped"),
            ],
        }
    if checker == "check_incline_decomp":
        m = rng.choice([2, 4, 5])
        return {
            "qtype": "choice",
            "zh": f"质量为 ${m}\\text{{ kg}}$ 的物体置于倾角为 $\\theta$ 的光滑斜面上，重力沿斜面向下的分力大小为：",
            "en": f"Mass ${m}\\text{{ kg}}$ on a smooth incline $\\theta$. Gravity component along incline:",
            "correct": f"{m}g sinθ",
            "distractors": [
                (f"{m}g cosθ", "hp_incline_sin_cos_swap"),
                (f"{m}g tanθ", "formula_misapplied"),
                (f"{m}g", "hp_fbd_missing_force"),
            ],
        }
    if checker == "check_closed_circuit_r":
        e_val = rng.choice([6, 9, 12])
        r_ext = rng.choice([3, 4, 5])
        r_int = rng.choice([1, 2])
        cur = Fraction(e_val, r_ext + r_int)
        wrong_no_r = Fraction(e_val, r_ext)
        wrong_no_ext = Fraction(e_val, r_int)

        def _fmt_amp(val: Fraction) -> str:
            return f"{val.numerator}/{val.denominator} A" if val.denominator != 1 else f"{val.numerator} A"

        return {
            "qtype": "choice",
            "zh": f"电源电动势 $E={e_val}\\text{{ V}}$、内阻 $r={r_int}\\,\\Omega$，接外电阻 $R={r_ext}\\,\\Omega$，闭合电路总电流 $I$ 为：",
            "en": f"Battery $E={e_val}\\text{{ V}}, r={r_int}\\,\\Omega$ connected to $R={r_ext}\\,\\Omega$. Current $I$:",
            "correct": _fmt_amp(cur),
            "distractors": [
                (_fmt_amp(wrong_no_r), "hp_internal_res_omitted"),
                (_fmt_amp(wrong_no_ext), "hp_circuit_series_parallel_eq_err"),
                (f"{e_val * (r_ext + r_int)} A", "formula_misapplied"),
            ],
        }
    if checker == "check_instrument_reading":
        main_mm = rng.choice([21, 24, 28, 32])
        aligned = rng.choice([3, 6, 8])
        val_mm = main_mm + aligned * 0.1
        val_cm = val_mm / 10.0
        return {
            "qtype": "choice",
            "zh": f"用 10 分度游标卡尺（精确度 $0.1\\text{{ mm}}$）测某工件长度，主尺读数为 ${main_mm}\\text{{ mm}}$，游标尺第 ${aligned}$ 条刻线与主尺对齐，则测量结果为：",
            "en": f"A 10-division vernier caliper ($0.1\\text{{ mm}}$ resolution) reads ${main_mm}\\text{{ mm}}$ on the main scale with division ${aligned}$ aligned. Length:",
            "correct": f"{val_cm:.2f} cm",
            "distractors": [
                (f"{val_cm:.2f}0 cm", "hp_vernier_est_read_err"),
                (f"{val_mm:.1f} cm", "hp_si_base_unit_mix"),
                (f"{(main_mm + aligned * 0.02) / 10.0:.3f} cm", "hp_micrometer_half_mm_miss"),
            ],
        }
    if checker == "check_optics_ray_lens":
        use_sqrt2 = rng.choice([True, False])
        n_tex, c_deg, w1, w2 = (
            ("\\sqrt{2}", "45°", "30°", "60°")
            if use_sqrt2
            else ("2", "30°", "60°", "45°")
        )
        return {
            "qtype": "choice",
            "zh": f"光从折射率 $n = {n_tex}$ 的玻璃介质射向空气界面，发生全反射的临界角 $C$ 为：",
            "en": f"Light travels from glass ($n={n_tex}$) into air. Critical angle $C$ for total internal reflection:",
            "correct": c_deg,
            "distractors": [
                (w1, "hp_tir_dense_to_rare_invert"),
                (w2, "hp_refract_angle_interface_mix"),
                ("90°", "hp_wave_multi_sol_dir_err"),
            ],
        }
    n_turns = rng.choice([10, 20, 50])
    dphi_dt = rng.choice([2, 3, 4])
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】${n_turns}$ 匝线圈磁通量变化率为 ${dphi_dt}\\text{{ Wb/s}}$，感应电动势 $E$ 为：",
        "en": f"{n_turns}-turn coil with $\\Delta\\Phi/\\Delta t = {dphi_dt}\\text{{ Wb/s}}$. Induced EMF:",
        "correct": f"{n_turns * dphi_dt} V",
        "distractors": [
            (f"{dphi_dt} V", primary_misc or "hp_faraday_turns_n_drop"),
            (f"{n_turns + dphi_dt} V", "formula_misapplied"),
            ("0 V", "hp_lorentz_work_nonzero"),
        ],
    }


def _gen_j_chem(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    if checker == "check_jchem_formula_valence":
        oxide_case = rng.choice([
            ("Al₂O₃", "Al", "+3", "+2", "+1", "+6"),
            ("Fe₂O₃", "Fe", "+3", "+2", "+4", "+6"),
            ("MnO₂", "Mn", "+4", "+2", "+3", "+7"),
        ])
        formula, elem, corr_v, d1, d2, d3 = oxide_case
        return {
            "qtype": "choice",
            "zh": f"已知氧元素在化合物中通常显 $-2$ 价，则 {formula} 中 {elem} 元素的化合价为：",
            "en": f"Given oxygen has oxidation state $-2$, what is the valence of {elem} in {formula}?",
            "correct": corr_v,
            "distractors": [
                (d1, primary_misc or "jc_valence_sum_nonzero"),
                (d2, "jc_valence_vs_ion_notation"),
                (d3, "formula_misapplied"),
            ],
        }
    if checker == "check_jchem_equation":
        eq_choice = rng.choice([
            ("2H2 + O2 = 2H2O", "H2 + O2 = H2O", "2H2 + 2O2 = 2H2O", "4H2 + 2O2 = 4H2O"),
            ("4P + 5O2 = 2P2O5", "2P + 5O2 = P2O5", "P + O2 = P2O5", "8P + 10O2 = 4P2O5"),
            ("2KMnO4 = K2MnO4 + MnO2 + O2↑", "KMnO4 = K2MnO4 + MnO2 + O2↑", "2KMnO4 = K2MnO4 + 2MnO2 + O2↑", "4KMnO4 = 2K2MnO4 + 2MnO2 + 2O2↑"),
        ])
        return {
            "qtype": "choice",
            "zh": "下列初中化学方程式书写正确且配平为最简整数比的是：",
            "en": "Which chemical equation is properly written and balanced with coprime integer coefficients?",
            "correct": eq_choice[0],
            "distractors": [
                (eq_choice[1], primary_misc or "jc_eq_atom_unbalanced"),
                (eq_choice[2], "jc_eq_missing_cond_arrow"),
                (eq_choice[3], "coefficient_dropped"),
            ],
        }
    if checker == "check_jchem_solubility":
        solute = rng.choice([10, 15, 20])
        water = solute * 4  # total = 5 * solute -> 20%
        return {
            "qtype": "choice",
            "zh": f"将 ${solute}\\text{{ g}}$ 氯化钠完全溶解在 ${water}\\text{{ g}}$ 水中，所得溶液中溶质的质量分数为：",
            "en": f"Dissolving ${solute}\\text{{ g}}$ NaCl in ${water}\\text{{ g}}$ water gives mass fraction:",
            "correct": "20%",
            "distractors": [
                ("25%", primary_misc or "jc_solubility_per_100g_solution"),
                ("15%", "jc_dilute_solvent_not_solution"),
                ("10%", "coefficient_dropped"),
            ],
        }
    if checker == "check_jchem_numeric_ratio":
        m_caco3 = rng.choice([50, 100])
        m_co2 = m_caco3 * 44 // 100
        return {
            "qtype": "choice",
            "zh": f"高温煅烧 ${m_caco3}\\text{{ g}}$ 纯净碳酸钙（$\\text{{CaCO}}_3=100,\\ \\text{{CO}}_2=44$），完全分解生成二氧化碳的质量为：",
            "en": f"Roasting ${m_caco3}\\text{{ g}}$ pure CaCO3 ($M_r=100$) produces how many grams of CO2 ($M_r=44$)?",
            "correct": f"{m_co2} g",
            "distractors": [
                (f"{m_caco3 * 56 // 100} g", primary_misc or "jc_eq_stoich_ratio_coef_miss"),
                (f"{m_co2 * 2} g", "jc_eq_atom_unbalanced"),
                (f"{m_caco3} g", "jc_formula_mr_add_mul_err"),
            ],
        }
    if checker == "check_jchem_metal_disp":
        return {
            "qtype": "choice",
            "zh": "将洁净的铁丝浸入硫酸铜溶液中，反应后观察到的正确现象及产物是：",
            "en": "When an iron wire is placed into CuSO4 solution, the observed reaction produces:",
            "correct": "铁丝表面析出红色固体，溶液由蓝色变为浅绿色（生成 FeSO4 和 Cu）",
            "distractors": [
                ("铁丝表面析出红色固体，溶液变为黄色（生成 Fe2(SO4)3）", primary_misc or "jc_metal_fe_fe3_in_acid"),
                ("无明显现象，因为铁的活动性弱于铜", "jc_metal_activity_cu_acid"),
                ("产生大量无色气泡，溶液颜色不变", "formula_misapplied"),
            ],
        }
    if checker == "check_jchem_double_disp":
        return {
            "qtype": "choice",
            "zh": "下列各组物质在溶液中能发生复分解反应且生成白色沉淀的是：",
            "en": "Which aqueous pair reacts via double displacement to give a white precipitate?",
            "correct": "BaCl2 与 Na2SO4 溶液",
            "distractors": [
                ("CaCO3 与 NaOH 溶液", primary_misc or "jc_double_disp_no_driving"),
                ("NaCl 与 KNO3 溶液", "jc_double_disp_no_driving"),
                ("CuSO4 与 NaOH 溶液", "jc_salt_precipitate_color_err"),
            ],
            "explanation_zh": "BaCl2 与 Na2SO4 溶液反应生成白色 BaSO4↓ 沉淀；CaCO3 难溶于水不与 NaOH 反应；NaCl 与 KNO3 无沉淀/气体/水生成；CuSO4 与 NaOH 生成蓝色絮状 Cu(OH)2↓ 沉淀而非白色沉淀。",
            "explanation_en": "BaCl2 + Na2SO4 gives white BaSO4↓; CuSO4 + NaOH gives blue Cu(OH)2↓.",
        }
    if checker == "check_jchem_formula_mass":
        return {
            "qtype": "choice",
            "zh": "计算水中（H₂O，相对原子质量 H-1, O-16）氢、氧元素的质量比为：",
            "en": "Find the mass ratio of H to O in H2O (H=1, O=16):",
            "correct": "1:8",
            "distractors": [
                ("2:1", primary_misc or "jc_formula_elem_mass_vs_count"),
                ("1:16", "jc_eq_stoich_ratio_coef_miss"),
                ("8:1", "formula_misapplied"),
            ],
        }
    if checker == "check_jchem_gas_apparatus":
        return {
            "qtype": "choice",
            "zh": "实验室制取并干燥二氧化碳（CO₂）气体时，下列收集与干燥方法完全正确的是：",
            "en": "Choose the valid collection and drying setup for laboratory CO2:",
            "correct": "用向上排空气法收集，可用浓硫酸干燥",
            "distractors": [
                ("用向下排空气法或排水法收集 CO₂", primary_misc or "jc_co2_collect_water_err"),
                ("可用固体 NaOH 或生石灰干燥 CO₂", "jc_gas_dry_alkali_acid_mix"),
                ("用燃着木条伸入集气瓶底验满", "jc_obs_conclusion_as_phenom"),
            ],
            "explanation_zh": "CO₂ 密度比空气大且能溶于水，须用向上排空气法收集；CO₂ 为酸性气体不可用 NaOH 固体或生石灰干燥，可用浓硫酸干燥；验满须将燃着木条置于集气瓶口。",
            "explanation_en": "CO2 is denser than air and acidic: collect by upward displacement of air and dry with conc. H2SO4 (never NaOH).",
        }
    if checker == "check_jchem_impurity":
        return {
            "qtype": "choice",
            "zh": "要除去 NaOH 溶液中混有的少量 Na₂CO₃ 杂质，应选用的最佳试剂是：",
            "en": "Select the best reagent to remove trace Na2CO3 from NaOH solution:",
            "correct": "适量澄清石灰水 Ca(OH)₂ 溶液并过滤",
            "distractors": [
                ("适量 BaCl₂ 溶液并过滤", primary_misc or "jc_impurity_intro_new_ion"),
                ("过量稀盐酸", "jc_alkali_deterioration_test"),
                ("加入酚酞溶液直接检验", "jc_indicator_acid_alkali_swap"),
            ],
            "explanation_zh": "Na₂CO₃ + Ca(OH)₂ = CaCO₃↓ + 2NaOH，过滤除 CaCO₃ 沉淀且不引入新杂质；BaCl₂ 会引入 Cl⁻ 杂质，稀盐酸会同时消耗主体 NaOH。",
            "explanation_en": "Ca(OH)2 precipitates CO3^2- as CaCO3 without introducing foreign ions; BaCl2 leaves Cl- and HCl consumes NaOH.",
        }
    sol_g = rng.choice([150, 200])
    pct = rng.choice([10, 20])
    solute_g = (sol_g * pct) // 100
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】配制 ${sol_g}\\text{{ g}}$ 质量分数为 ${pct}\\%$ 的蔗糖溶液，需要称取蔗糖的质量为：",
        "en": f"To prepare ${sol_g}\\text{{ g}}$ of ${pct}\\%$ sucrose solution, the mass of solute needed is:",
        "correct": f"{solute_g} g",
        "distractors": [
            (f"{sol_g - solute_g} g", primary_misc or "jc_solubility_per_100g_solution"),
            (f"{solute_g * 2} g", "coefficient_dropped"),
            (f"{pct} g", "formula_misapplied"),
        ],
    }


def _gen_h_chem(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    if checker == "check_stp_224_trap":
        sub = rng.choice(["H₂O（水）", "CCl₄", "SO₃", "乙醇"])
        return {
            "qtype": "choice",
            "zh": f"标准状况（$0^\\circ\\text{{C}}, 101\\text{{ kPa}}$）下，$22.4\\text{{ L}}$ 的 {sub} 含有的分子数：",
            "en": f"At STP, $22.4\\text{{ L}}$ of {sub} contains:",
            "correct": "远大于 1 mol",
            "distractors": [
                ("恰好等于 1 mol", "hc_stp_224_non_gas"),
                ("恰好等于 0.5 mol", "hc_limiting_reagent_miss"),
                ("恰好等于 2 mol", "hc_atom_not_balanced"),
            ],
            "explanation_zh": f"标准状况下 {sub} 为液体或固体而非气体，不能直接套用气体摩尔体积 $22.4\\text{{ L/mol}}$；其密度远大于气体，$22.4\\text{{ L}}$ 的物质的量远大于 $1\\text{{ mol}}$。",
            "explanation_en": f"At STP {sub} is not a gas, so $22.4\\text{{ L/mol}}$ does not apply and $22.4\\text{{ L}}$ contains far more than 1 mol.",
        }
    if checker == "check_atom_balance":
        eq_choice = rng.choice([
            ("2H2 + O2 = 2H2O", "H2 + O2 = H2O", "4H2 + 2O2 = 4H2O", "2H2 + 2O2 = 2H2O"),
            ("N2 + 3H2 = 2NH3", "N2 + H2 = NH3", "2N2 + 6H2 = 4NH3", "N2 + 2H2 = 2NH3"),
            ("2Fe + 3Cl2 = 2FeCl3", "Fe + Cl2 = FeCl3", "4Fe + 6Cl2 = 4FeCl3", "2Fe + 2Cl2 = 2FeCl2"),
        ])
        return {
            "qtype": "choice",
            "zh": "下列化学方程式配平规范且为最简整数比的是：",
            "en": "Which chemical equation is properly balanced with coprime integer coefficients?",
            "correct": eq_choice[0],
            "distractors": [
                (eq_choice[1], "hc_atom_not_balanced"),
                (eq_choice[2], "hc_charge_not_balanced"),
                (eq_choice[3], "hc_redox_e_not_balanced"),
            ],
        }
    if checker == "check_charge_balance":
        case = rng.choice([
            (
                "向 $\\text{FeCl}_2$ 溶液中滴加 $\\text{Cl}_2$ 反应的离子方程式配平正确的是：",
                "Which ionic equation for $\\text{Fe}^{2+}$ oxidized by $\\text{Cl}_2$ is balanced in both atoms and charge?",
                "2Fe²⁺ + Cl₂ = 2Fe³⁺ + 2Cl⁻",
                "Fe²⁺ + Cl₂ = Fe³⁺ + 2Cl⁻",
                "2Fe²⁺ + Cl₂ = 2Fe³⁺ + Cl⁻",
                "Fe²⁺ + 2Cl₂ = Fe³⁺ + 4Cl⁻",
            ),
            (
                "铜片与稀硝酸反应离子方程式原子与电荷均守恒的是：",
                "Which ionic equation for Cu reacting with dilute $\\text{HNO}_3$ is balanced?",
                "3Cu + 8H⁺ + 2NO₃⁻ = 3Cu²⁺ + 2NO↑ + 4H₂O",
                "Cu + 4H⁺ + 2NO₃⁻ = Cu²⁺ + 2NO↑ + 2H₂O",
                "3Cu + 8H⁺ + NO₃⁻ = 3Cu²⁺ + NO↑ + 4H₂O",
                "Cu + 4H⁺ + NO₃⁻ = Cu²⁺ + NO↑ + 2H₂O",
            ),
        ])
        return {
            "qtype": "choice",
            "zh": case[0],
            "en": case[1],
            "correct": case[2],
            "distractors": [
                (case[3], "hc_charge_not_balanced"),
                (case[4], "hc_atom_not_balanced"),
                (case[5], "hc_redox_e_not_balanced"),
            ],
        }
    if checker == "check_ionic_splitting":
        return {
            "qtype": "choice",
            "zh": "下列反应对应的离子方程式书写规范且拆写完全正确的是：",
            "en": "Which ionic equation correctly applies strong/weak electrolyte splitting rules?",
            "correct": "CaCO₃ + 2H⁺ = Ca²⁺ + CO₂↑ + H₂O",
            "distractors": [
                ("Ca²⁺ + CO₃²⁻ + 2H⁺ = Ca²⁺ + CO₂↑ + H₂O", "hc_weak_electrolyte_split"),
                ("CH₃COOH 与 NaOH 溶液中和：H⁺ + OH⁻ = H₂O", "hc_electrolyte_self_ion"),
                ("NaHCO₃ + 少量 Ca(OH)₂: HCO₃⁻ + OH⁻ + Ca²⁺ = CaCO₃↓ + H₂O", "hc_acid_salt_ratio_err"),
            ],
            "explanation_zh": "CaCO₃ 为难溶物不可拆，与强酸反应生成 Ca²⁺、CO₂↑ 与 H₂O；CH₃COOH 为弱酸不可拆写为 H⁺。",
            "explanation_en": "Insoluble CaCO3 and weak acid CH3COOH must stay in molecular formula form in ionic equations.",
        }
    if checker == "check_redox_electrons":
        return {
            "qtype": "choice",
            "zh": "对于反应 $\\text{Cl}_2 + 2\\text{NaOH} = \\text{NaCl} + \\text{NaClO} + \\text{H}_2\\text{O}$，转移电子总数与氯气角色是：",
            "en": "In $\\text{Cl}_2 + 2\\text{NaOH} = \\text{NaCl} + \\text{NaClO} + \\text{H}_2\\text{O}$, electrons transferred per $\\text{Cl}_2$ and its role:",
            "correct": "转移 1 mol e⁻，Cl₂ 既是氧化剂又是还原剂",
            "distractors": [
                ("转移 2 mol e⁻，Cl₂ 仅作氧化剂", "hc_disprop_e_count_err"),
                ("转移 2 mol e⁻，NaOH 作还原剂", "hc_oxidant_reductant_swap"),
                ("转移 0 mol e⁻，属于复分解反应", "hc_ox_state_assign_err"),
            ],
        }
    if checker == "check_limiting_reagent":
        n_zn = rng.choice([1, 2])
        n_hcl = n_zn
        h2_mol = Fraction(n_hcl, 2)
        return {
            "qtype": "choice",
            "zh": f"将 ${n_zn}\\text{{ mol Zn}}$ 投入含 ${n_hcl}\\text{{ mol HCl}}$ 的稀盐酸中充分反应，生成 $\\text{{H}}_2$ 的物质的量为：",
            "en": f"Reacting ${n_zn}\\text{{ mol Zn}}$ with ${n_hcl}\\text{{ mol HCl}}$ yields how many moles of $\\text{{H}}_2$?",
            "correct": f"{h2_mol} mol",
            "distractors": [
                (f"{n_zn} mol", "hc_limiting_reagent_miss"),
                (f"{n_hcl * 2} mol", "hc_atom_not_balanced"),
                (f"{n_zn + n_hcl + 1} mol", "hc_na2o2_fe_al_stoich"),
            ],
            "explanation_zh": f"反应 $\\text{{Zn}} + 2\\text{{HCl}} = \\text{{ZnCl}}_2 + \\text{{H}}_2\\uparrow$ 中 ${n_zn}\\text{{ mol Zn}}$ 需要 ${2*n_zn}\\text{{ mol HCl}}$，而实际仅有 ${n_hcl}\\text{{ mol HCl}}$，故 $\\text{{HCl}}$ 限量，生成 ${h2_mol}\\text{{ mol H}}_2$。",
            "explanation_en": f"In $\\text{{Zn}} + 2\\text{{HCl}} \\to \\text{{ZnCl}}_2 + \\text{{H}}_2$, HCl is limiting, yielding {h2_mol} mol H2.",
        }
    if checker == "check_molarity_solution":
        c1, v1, v2 = rng.choice([(2.0, 25, 250), (1.0, 50, 250), (4.0, 25, 500)])
        c2 = (c1 * v1) / v2
        return {
            "qtype": "choice",
            "zh": f"取 ${v1}\\text{{ mL}}$ 浓度为 ${c1:.1f}\\text{{ mol/L}}$ 的 $\\text{{NaCl}}$ 溶液，定容至 ${v2}\\text{{ mL}}$ 容量瓶中，所得溶液浓度为：",
            "en": f"Diluting ${v1}\\text{{ mL}}$ of ${c1:.1f}\\text{{ mol/L}}$ NaCl to ${v2}\\text{{ mL}}$ gives molarity:",
            "correct": f"{c2:.2f} mol/L",
            "distractors": [
                (f"{c1 * v2 / v1:.2f} mol/L", "hc_conc_dilute_vol_mix"),
                (f"{c2 * 10:.2f} mol/L", "hc_volumetric_flask_err"),
                (f"{c2 / 2:.2f} mol/L", "hc_molar_mass_na_unit"),
            ],
        }
    if checker == "check_thermochem_hess":
        dh1, dh2 = rng.choice([(-110, -283), (-200, -150), (-120, -240)])
        dh_tot = dh1 + dh2
        return {
            "qtype": "choice",
            "zh": f"已知 $\\Delta H_1 = {dh1}\\text{{ kJ/mol}}$，$\\Delta H_2 = {dh2}\\text{{ kJ/mol}}$，由盖斯定律求目标反应（两式直接相加）的 $\\Delta H$：",
            "en": f"Given $\\Delta H_1 = {dh1}\\text{{ kJ/mol}}$ and $\\Delta H_2 = {dh2}\\text{{ kJ/mol}}$, find $\\Delta H = \\Delta H_1 + \\Delta H_2$:",
            "correct": f"{dh_tot} kJ/mol",
            "distractors": [
                (f"{-dh_tot} kJ/mol", "hc_hess_law_rev_sign"),
                (f"{dh1 - dh2} kJ/mol", "hc_bond_energy_sign_swap"),
                (f"{dh_tot * 2} kJ/mol", "hc_thermochem_state_coef"),
            ],
        }
    if checker == "check_reaction_rate":
        dt = rng.choice([2, 4, 5])
        dc = rng.choice([0.4, 0.8])
        v_a = dc / dt
        v_b = 2 * v_a
        return {
            "qtype": "choice",
            "zh": f"反应 $\\text{{A}}(g)+2\\text{{B}}(g)\\rightleftharpoons 2\\text{{C}}(g)$ 中，经 ${dt}\\text{{ min}}$ 测得 $\\Delta c(\\text{{A}})={dc:.1f}\\text{{ mol/L}}$，则平均速率 $v(\\text{{B}})$ 为：",
            "en": f"In $\\text{{A}} + 2\\text{{B}} \\rightleftharpoons 2\\text{{C}}$, $\\Delta c(\\text{{A}})={dc:.1f}\\text{{ mol/L}}$ over ${dt}\\text{{ min}}$. Find $v(\\text{{B}})$:",
            "correct": f"{v_b:.2f} mol/(L·min)",
            "distractors": [
                (f"{v_a:.2f} mol/(L·min)", "hc_rate_stoich_var_err"),
                (f"{v_a / 2:.2f} mol/(L·min)", "hc_activation_rds_err"),
                (f"{v_b * 2:.2f} mol/(L·min)", "hc_rate_inert_gas_err"),
            ],
        }
    if checker == "check_lechatelier_shift":
        return {
            "qtype": "choice",
            "zh": "可逆反应 $\\text{N}_2(g)+3\\text{H}_2(g)\\rightleftharpoons 2\\text{NH}_3(g)\\;(\\Delta H<0)$ 达平衡后，下列操作能使平衡正向移动的是：",
            "en": "For $\\text{N}_2(g)+3\\text{H}_2(g)\\rightleftharpoons 2\\text{NH}_3(g)\\;(\\Delta H<0)$ at equilibrium, which shifts it forward?",
            "correct": "恒温缩小容器体积增大压强",
            "distractors": [
                ("恒温恒容充入惰性气体 He", "hc_rate_inert_gas_err"),
                ("加入高效铁触媒催化剂", "hc_catalyst_shift_yield_err"),
                ("升高体系反应温度", "hc_lechatelier_temp_dir"),
            ],
        }
    if checker == "check_equilibrium_k":
        return {
            "qtype": "choice",
            "zh": "对于反应 $\\text{C}(s)+\\text{H}_2\\text{O}(g)\\rightleftharpoons\\text{CO}(g)+\\text{H}_2(g)$，化学平衡常数 $K$ 表达式书写正确的是：",
            "en": "For $\\text{C}(s)+\\text{H}_2\\text{O}(g)\\rightleftharpoons\\text{CO}(g)+\\text{H}_2(g)$, which $K$ expression is valid?",
            "correct": "c(CO)·c(H₂) / c(H₂O)",
            "distractors": [
                ("c(CO)·c(H₂) / [c(C)·c(H₂O)]", "hc_eq_solid_in_k_expr"),
                ("c(H₂O) / [c(CO)·c(H₂)]", "hc_kh_ka_relation_err"),
                ("c(CO) + c(H₂) - c(H₂O)", "hc_weak_elec_dilute_ka"),
            ],
        }
    if checker == "check_ice_table_kp":
        p_tot = rng.choice([2, 4, 6])
        return {
            "qtype": "choice",
            "zh": f"某平衡体系中反应物与产物物质的量分别为 $1\\text{{ mol}}, 1\\text{{ mol}}, 2\\text{{ mol}}$，平衡总压为 ${p_tot}\\text{{ MPa}}$，则产物分压为：",
            "en": f"At equilibrium with $1, 1, 2\\text{{ mol}}$ gases and total pressure ${p_tot}\\text{{ MPa}}$, product partial pressure is:",
            "correct": f"{p_tot / 2:.1f} MPa",
            "distractors": [
                (f"{p_tot:.1f} MPa", "hc_kp_mole_frac_err"),
                (f"{p_tot / 4:.1f} MPa", "hc_competing_selectivity_err"),
                (f"{p_tot * 2:.1f} MPa", "hc_eq_solid_in_k_expr"),
            ],
        }
    if checker == "check_three_conservations":
        return {
            "qtype": "choice",
            "zh": "常温下 $0.1\\text{ mol/L}$ 的 $\\text{Na}_2\\text{CO}_3$ 溶液中，电荷守恒等式书写正确的是：",
            "en": "Which charge-balance equation holds for $0.1\\text{ mol/L}$ aqueous $\\text{Na}_2\\text{CO}_3$?",
            "correct": "c(Na⁺) + c(H⁺) = 2c(CO₃²⁻) + c(HCO₃⁻) + c(OH⁻)",
            "distractors": [
                ("c(Na⁺) + c(H⁺) = c(CO₃²⁻) + c(HCO₃⁻) + c(OH⁻)", "hc_hydrolysis_ion_order"),
                ("c(Na⁺) = 2[c(CO₃²⁻) + c(HCO₃⁻)]", "hc_material_proton_bal_err"),
                ("c(OH⁻) = c(H⁺) + c(HCO₃⁻) + c(H₂CO₃)", "hc_delta_ph_pka_read_err"),
            ],
        }
    if checker == "check_ksp_precipitation":
        return {
            "qtype": "choice",
            "zh": "常温下 $K_{sp}(\\text{AgCl})=1.6\\times 10^{-10}$，$K_{sp}(\\text{Ag}_2\\text{CrO}_4)=4.0\\times 10^{-12}$，纯水中二者摩尔溶解度关系：",
            "en": "Given $K_{sp}(\\text{AgCl})=1.6\\times 10^{-10}$ and $K_{sp}(\\text{Ag}_2\\text{CrO}_4)=4.0\\times 10^{-12}$, compare molar solubilities $s$:",
            "correct": "s(Ag₂CrO₄) = 1.0×10⁻⁴ > s(AgCl) ≈ 1.26×10⁻⁵",
            "distractors": [
                ("因 Ksp(Ag₂CrO₄) 更小，故 s(Ag₂CrO₄) < s(AgCl)", "hc_ksp_precip_conv_err"),
                ("s(Ag₂CrO₄) = s(AgCl)", "hc_ksp_step_precip_err"),
                ("加入更多 AgCl 固体可增大其 Ksp", "hc_eq_solid_in_k_expr"),
            ],
        }
    if checker == "check_electrochem_poles":
        return {
            "qtype": "choice",
            "zh": "用 $\\text{Zn}|\\text{ZnSO}_4\\,\\|\\,\\text{CuSO}_4|\\text{Cu}$ 组装饱和 $\\text{KCl}$ 盐桥原电池，外电路与盐桥迁移方向正确的是：",
            "en": "In a $\\text{Zn}|\\text{ZnSO}_4\\,\\|\\,\\text{CuSO}_4|\\text{Cu}$ galvanic cell with KCl salt bridge, ion and electron flows are:",
            "correct": "外电路 e⁻ 由 Zn→Cu；盐桥 K⁺→正极 CuSO₄、Cl⁻→负极 ZnSO₄",
            "distractors": [
                ("电子通过盐桥由 Cu 流向 Zn", "hc_electron_in_solution_err"),
                ("盐桥 K⁺→负极 ZnSO₄，Cl⁻→正极 CuSO₄", "hc_salt_bridge_dir_err"),
                ("Cu 作负极失电子被氧化", "hc_electrochem_pole_swap"),
            ],
        }
    if checker == "check_electron_config":
        elem = rng.choice([
            ("Cr（24号）", "24 (Cr)", "[Ar]3d⁵4s¹", "[Ar]3d⁴4s²", "[Ar]3d⁶4s⁰", "[Ar]3d³4s²"),
            ("Cu（29号）", "29 (Cu)", "[Ar]3d¹⁰4s¹", "[Ar]3d⁹4s²", "[Ar]3d¹⁰4s²", "[Ar]3d⁸4s²"),
        ])
        return {
            "qtype": "choice",
            "zh": f"基态原子 {elem[0]} 的价层或简化核外电子排布式正确的是：",
            "en": f"Ground-state electron configuration of Z={elem[1]}:",
            "correct": elem[2],
            "distractors": [
                (elem[3], "hc_cr_cu_hund_exception"),
                (elem[4], "hc_unpaired_e_count_err"),
                (elem[5], "hc_ion_lose_4s_first_err"),
            ],
        }
    if checker == "check_periodic_property":
        return {
            "qtype": "choice",
            "zh": "下列同周期元素第一电离能 $I_1$ 大小关系及等电子微粒半径排序均正确的是：",
            "en": "Which ordering of first ionization energy $I_1$ and isoelectronic ionic radius is correct?",
            "correct": "I₁(N) > I₁(O) 且 r(O²⁻) > r(F⁻) > r(Na⁺)",
            "distractors": [
                ("I₁(O) > I₁(N) 且 r(Na⁺) > r(F⁻) > r(O²⁻)", "hc_ie1_anomaly_miss"),
                ("I₁(N) > I₁(O) 且 r(Na⁺) > r(F⁻) > r(O²⁻)", "hc_periodic_radius_trend"),
                ("I₁(B) > I₁(Be) 且 r(O²⁻) > r(F⁻)", "hc_electroneg_polarity_err"),
            ],
        }
    if checker == "check_vsepr_hybrid":
        mol = rng.choice([
            ("NH₃", "sp³ 杂化，VSEPR 为四面体，真实空间构型为三角锥形", "sp³ 杂化，真实构型为正四面体形", "sp² 杂化，真实构型为平面三角形", "sp 杂化，真实构型为直线形"),
            ("H₂O", "sp³ 杂化，VSEPR 为四面体，真实空间构型为 V 形", "sp³ 杂化，真实构型为直线形", "sp 杂化，真实构型为直线形", "sp² 杂化，真实构型为正三角形"),
        ])
        return {
            "qtype": "choice",
            "zh": f"分子 ${mol[0]}$ 的中心原子杂化类型、VSEPR 模型与真实空间构型判定正确的是：",
            "en": f"For ${mol[0]}$, which hybridization, VSEPR geometry, and real molecular shape are correct?",
            "correct": mol[1],
            "distractors": [
                (mol[2], "hc_vsepr_model_vs_shape"),
                (mol[3], "hc_vsepr_lp_omit_err"),
                (mol[4], "hc_hybrid_bond_angle_err"),
            ],
        }
    if checker == "check_crystal_unit_cell":
        return {
            "qtype": "choice",
            "zh": "在面心立方晶胞（如干冰或 $\\text{Cu}$ 晶胞）中，位于 $8$ 个顶点与 $6$ 个面心的微粒均摊后总共含有的微粒数为：",
            "en": "In an FCC unit cell (8 corners + 6 face centers), the net number of particles per cell is:",
            "correct": "8×(1/8) + 6×(1/2) = 4",
            "distractors": [
                ("8 + 6 = 14", "hc_unit_cell_share_err"),
                ("8×(1/4) + 6×(1/2) = 5", "hc_cell_density_unit_pm"),
                ("8×(1/8) + 6×(1/4) = 2.5", "hc_frac_coord_proj_err"),
            ],
        }
    if checker == "check_organic_valence":
        return {
            "qtype": "choice",
            "zh": "下列关于有机化合物结构与碳成键规律的说法正确的是：",
            "en": "Which statement about organic carbon tetravalence and geometry is correct?",
            "correct": "每个碳原子必须形成 4 个共价键，CH₂Cl₂ 只有 1 种四面体结构",
            "distractors": [
                ("CH₂Cl₂ 有邻位和间位 2 种同分异构体", "hc_ch4_planar_isomer_err"),
                ("乙炔分子中碳原子可形成 5 个共价键", "hc_organic_valence_over"),
                ("乙烯与溴水发生的是取代反应而非加成反应", "hc_add_vs_sub_mech_err"),
            ],
        }
    if checker == "check_organic_stoich_isomer":
        return {
            "qtype": "choice",
            "zh": "$1\\text{ mol}$ 苯酚乙酸酯（$\\text{CH}_3\\text{COOC}_6\\text{H}_5$）在足量 $\\text{NaOH}$ 水溶液中完全水解，共消耗 $\\text{NaOH}$：",
            "en": "Complete alkaline hydrolysis of $1\\text{ mol}$ phenyl acetate consumes how many moles of NaOH?",
            "correct": "2 mol",
            "distractors": [
                ("1 mol", "hc_func_group_hydrolysis"),
                ("3 mol", "hc_organic_isomer_count"),
                ("0 mol", "hc_amide_hydrolysis_medium"),
            ],
            "explanation_zh": "苯酚乙酸酯水解生成乙酸（消耗 $1\\text{ mol NaOH}$）和苯酚（酚羟基显酸性再消耗 $1\\text{ mol NaOH}$），共消耗 $2\\text{ mol NaOH}$。",
            "explanation_en": "Phenyl acetate hydrolyzes to acetic acid and phenol, each consuming 1 mol NaOH (2 mol total).",
        }
    if checker == "check_titration_quantitative":
        return {
            "qtype": "choice",
            "zh": "用标准 $\\text{NaOH}$ 滴定未知浓度盐酸：滴定前平视、滴定终点俯视碱式滴定管读数，测得 $c(\\text{HCl})$：",
            "en": "Titrating HCl with standard NaOH: reading the burette from above (looking down) at the endpoint makes measured $c(\\text{HCl})$:",
            "correct": "偏低",
            "distractors": [
                ("偏高", "hc_titration_vol_dir_err"),
                ("无影响", "hc_titration_indicator_err"),
                ("无法确定，取决于指示剂种类", "hc_volumetric_flask_err"),
            ],
            "explanation_zh": "滴定管零刻度在上方，终点俯视读数使末读数偏小，从而所测标准液体积 $V_{\\text{标}}$ 偏小，导致所测 $c(\\text{HCl})$ 偏低。",
            "explanation_en": "Burette scale increases downward; looking down at the endpoint underreads $V_{\\text{NaOH}}$, giving a lower measured $c(\\text{HCl})$.",
        }
    if checker == "check_experiment_process_logic":
        return {
            "qtype": "choice",
            "zh": "实验室制取并收集纯净干燥的 $\\text{Cl}_2$（含 $\\text{HCl}$ 与水蒸气），洗气与干燥顺序及导管连接正确的是：",
            "en": "To purify and dry $\\text{Cl}_2$ (containing HCl and water vapor), which sequence and tubing order is correct?",
            "correct": "先长进短出通过饱和食盐水除 HCl，再长进短出通过浓硫酸干燥",
            "distractors": [
                ("先通过浓硫酸干燥，再通过饱和食盐水除 HCl", "hc_exp_gas_purify_order"),
                ("洗气瓶均采用短进长出连接方式", "hc_airtight_check_err"),
                ("改用碱石灰固体干燥氯气并除 HCl", "hc_ion_test_order_interfere"),
            ],
            "explanation_zh": "先除 HCl 后干燥（避免水汽带出），且洗气瓶导管均遵循“长进短出”原则。",
            "explanation_en": "Remove HCl with saturated brine first, then dry with conc. H2SO4, using long-in/short-out tubing.",
        }
    if checker == "check_substance_classification":
        return {
            "qtype": "choice",
            "zh": "下列关于纯净物/混合物与分散系本质的说法正确的是：",
            "en": "Which classification of pure substances, mixtures, and colloids is correct?",
            "correct": "CuSO₄·5H₂O 属于纯净物；区分溶液与胶体本质依据是分散质粒子直径处于 1–100 nm 之间",
            "distractors": [
                ("O₂ 与 O₃ 混合气体只含氧元素，故属于纯净物", "hc_pure_mixture_allotrope_err"),
                ("丁达尔效应是区分溶液与胶体的唯一本质原因", "hc_colloid_essence_err"),
                ("所有金属氧化物都是碱性氧化物，所有非金属氧化物都是酸性氧化物", "hc_oxide_class_cross_err"),
            ],
            "explanation_zh": "结晶水合物 CuSO₄·5H₂O 有固定组成属于纯净物；分散系本质区别在于分散质微粒直径（胶体为 1–100 nm）。",
            "explanation_en": "CuSO4·5H2O is a pure compound; colloids are defined by dispersed particle diameter (1–100 nm).",
        }
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】在常温下将强酸 $\\text{{pH}}=2$ 与等体积强碱 $\\text{{pH}}=12$ 混合，混合液 $\\text{{pH}}$ 为：",
        "en": "Equal volumes of strong acid pH=2 and strong base pH=12 are mixed at 25°C. Final pH:",
        "correct": "7",
        "distractors": [
            ("6", primary_misc or "hc_ph_mix_no_neutralize"),
            ("10", "formula_misapplied"),
            ("2", "hc_charge_not_balanced"),
        ],
    }


def _gen_h_bio(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    if checker == "check_selfing_vs_random":
        ask_random = rng.choice([True, False])
        if ask_random:
            return {
                "qtype": "choice",
                "zh": "某植物种群中 $AA$ 占 $1/3$、$Aa$ 占 $2/3$，让该群体自由交配（随机传粉），子代中 $aa$ 占：",
                "en": "Population has $1/3\\,AA$ and $2/3\\,Aa$. Under random mating, $aa$ offspring fraction is:",
                "correct": "1/9",
                "distractors": [
                    ("1/6", "hb_selfing_vs_random"),
                    ("1/4", "hb_lethal_not_renorm"),
                    ("2/9", "hb_hw_carrier_denom"),
                ],
            }
        return {
            "qtype": "choice",
            "zh": "某植物群体中 $AA$ 占 $1/3$、$Aa$ 占 $2/3$，让全部植株自交，子代中 $aa$ 占：",
            "en": "Population has $1/3\\,AA$ and $2/3\\,Aa$. Under selfing, $aa$ offspring fraction is:",
            "correct": "1/6",
            "distractors": [
                ("1/9", "hb_selfing_vs_random"),
                ("1/3", "hb_lethal_not_renorm"),
                ("1/4", "hb_two_trait_cond_prob"),
            ],
        }
    if checker == "check_lethal_renorm":
        return {
            "qtype": "choice",
            "zh": "已知显性纯合 $AA$ 胚胎致死，亲本 $Aa \\times Aa$ 杂交所得存活子代中杂合子 $Aa$ 占比为：",
            "en": "Given $AA$ is embryonic lethal, in $Aa \\times Aa$ surviving offspring the fraction of $Aa$ is:",
            "correct": "2/3",
            "distractors": [
                ("1/2", "hb_lethal_not_renorm"),
                ("1/3", "hb_selfing_vs_random"),
                ("3/4", "hb_hw_carrier_denom"),
            ],
        }
    if checker == "check_hardy_weinberg":
        q_den = rng.choice([5, 10, 20])
        ans = Fraction(2, q_den + 1)
        wrong_2pq = Fraction(2 * (q_den - 1), q_den * q_den)
        return {
            "qtype": "choice",
            "zh": f"人群中某常染色体隐性遗传病致病基因频率 $q = 1/{q_den}$，在表型正常人群中携带者 $Aa$ 的概率约为：",
            "en": f"Recessive allele frequency $q=1/{q_den}$. Carrier probability among phenotypically normal individuals:",
            "correct": f"{ans.numerator}/{ans.denominator}",
            "distractors": [
                (f"{wrong_2pq.numerator}/{wrong_2pq.denominator}", "hb_hw_carrier_denom"),
                (f"1/{q_den}", "hb_two_trait_cond_prob"),
                (f"1/{q_den + 1}", "hb_selfing_vs_random"),
            ],
        }
    if checker == "check_semiconserv_rep":
        n = rng.choice([2, 3, 4])
        denom = 2 ** n
        ratio = Fraction(2, denom)
        return {
            "qtype": "choice",
            "zh": f"一个被 $^{{15}}\\text{{N}}$ 充分标记的 DNA 分子在 $^{{14}}\\text{{N}}$ 培养基中连续半保留复制 ${n}$ 次，含 $^{{15}}\\text{{N}}$ 链的 DNA 分子占总分子数的：",
            "en": f"One $^{{15}}\\text{{N}}$-labeled DNA replicates {n} times in $^{{14}}\\text{{N}}$ medium. Fraction of labeled DNA molecules:",
            "correct": f"{ratio.numerator}/{ratio.denominator}",
            "distractors": [
                (f"1/{denom}", "hb_semiconserv_ratio"),
                (f"1/{denom * 2}", "hb_dna_base_pair_swap"),
                (f"{denom - 1}/{denom}", "hb_free_dntp_formula"),
            ],
        }
    if checker in ("check_free_dntp_and_isotope", "check_free_dntp_count"):
        n = rng.choice([2, 3, 4])
        m = rng.choice([60, 100, 120])
        free_cnt = (2 ** n - 1) * m
        return {
            "qtype": "choice",
            "zh": f"某双链 DNA 分子含胞嘧啶 ${m}$ 个，在培养基中连续复制 ${n}$ 次，共需要消耗游离的胞嘧啶脱氧核苷酸数为：",
            "en": f"A dsDNA has {m} C bases and replicates {n} times. Total free dCMP consumed:",
            "correct": str(free_cnt),
            "distractors": [
                (str((2 ** n) * m), "hb_free_dntp_formula"),
                (str((2 ** (n - 1)) * m), "hb_semiconserv_ratio"),
                (str((2 ** n + 1) * m), "hb_dna_double_helix_ratio_err"),
            ],
        }
    if checker in ("check_base_pairing", "check_antiparallel_dir"):
        return {
            "qtype": "choice",
            "zh": "已知 DNA 模板链序列为 $3'\\text{-TAC GGA-}5'$，其转录生成的 mRNA 序列（标明方向）为：",
            "en": "Template DNA strand is $3'\\text{-TAC GGA-}5'$. Transcribed mRNA sequence with polarity:",
            "correct": "5'-AUG CCU-3'",
            "distractors": [
                ("5'-ATG CCT-3'", "hb_dna_base_pair_swap"),
                ("3'-AUG CCU-5'", "hb_strand_dir_unreversed"),
                ("5'-UCC GUA-3'", "hb_semiconserv_ratio"),
            ],
        }
    if checker == "check_pedigree_mode":
        return {
            "qtype": "choice",
            "zh": "遗传系谱图中出现「双亲表现正常，却生出患病女儿」，该单基因遗传病的遗传方式必定是：",
            "en": "In a pedigree, unaffected parents have an affected daughter. The inheritance mode must be:",
            "correct": "常染色体隐性遗传",
            "distractors": [
                ("伴 X 染色体隐性遗传", "hb_sex_linked_pedigree"),
                ("伴 X 染色体显性遗传", "hb_lethal_not_renorm"),
                ("常染色体显性遗传", "hb_two_trait_cond_prob"),
            ],
        }
    if checker == "check_pedigree_cond_prob":
        return {
            "qtype": "choice",
            "zh": "某常染色体隐性遗传病系谱中，表现正常的双亲曾生下一名患病孩子，则他们再生一名表型正常的女儿为携带者的概率是：",
            "en": "For an autosomal recessive trait, unaffected parents had an affected child. Probability a phenotypically normal daughter is a carrier:",
            "correct": "2/3",
            "distractors": [
                ("1/2", "hb_pedigree_cond_joint_swap"),
                ("1/3", "hb_lethal_not_renorm"),
                ("1/4", "hb_sex_linked_pedigree"),
            ],
        }
    if checker == "check_two_trait_prob":
        return {
            "qtype": "choice",
            "zh": "已知白化病（常隐，设 $Aa\\times Aa$）与红绿色盲（伴 X 隐，设 $X^BY\\times X^BX^b$）独立遗传，这对夫妇生出只患一种病孩子的概率：",
            "en": "Parents $Aa X^B Y \\times Aa X^B X^b$. Probability of an offspring affected by exactly ONE disorder:",
            "correct": "3/8",
            "distractors": [
                ("3/16", "hb_two_trait_cond_prob"),
                ("1/2", "hb_pedigree_cond_joint_swap"),
                ("7/16", "hb_sex_linked_pedigree"),
            ],
        }
    if checker == "check_epistasis_and_linkage":
        variant = rng.choice([
            ("9:7", "1:3", "1:1:1:1", "9:7", "1:2:1"),
            ("9:6:1", "1:2:1", "1:3", "1:1:1:1", "2:1:1"),
            ("12:3:1", "2:1:1", "1:3", "1:2:1", "3:1"),
        ])
        return {
            "qtype": "choice",
            "zh": f"某植物两对独立遗传基因 $AaBb$ 自交 $F_2$ 出现 ${variant[0]}$ 的分离比，则对 $AaBb$ 进行测交（$\\times aabb$）子代表型分离比为：",
            "en": f"Selfing $AaBb$ gives $F_2$ ratio ${variant[0]}$. Testcross ($\\times aabb$) ratio is:",
            "correct": variant[1],
            "distractors": [
                (variant[2], "hb_epistasis_9331_testcross_err"),
                (variant[3], "hb_linkage_crossover_indep_err"),
                (variant[4], "hb_selfing_vs_random"),
            ],
        }
    if checker == "check_peptide_stoich":
        n_aa = rng.choice([100, 120, 150])
        chains = rng.choice([2, 3])
        bonds = n_aa - chains
        return {
            "qtype": "choice",
            "zh": f"某蛋白质由 ${n_aa}$ 个氨基酸脱水缩合形成 ${chains}$ 条直链多肽，其中肽键数与脱去水分子数分别是：",
            "en": f"A protein of {n_aa} amino acids forms {chains} linear peptide chains. Peptide bonds and water lost:",
            "correct": f"均为 {bonds}",
            "distractors": [
                (f"均为 {n_aa}", "hb_peptide_bond_water_err"),
                (f"均为 {n_aa - 1}", "hb_amino_r_group_atom_omit"),
                (f"均为 {bonds - 1}", "hb_transcription_codon_mix"),
            ],
        }
    if checker == "check_division_counts":
        two_n = rng.choice([4, 6, 8])
        return {
            "qtype": "choice",
            "zh": f"某二倍体生物体细胞 $2n={two_n}$，其减数第一次分裂后期细胞中的染色体数、染色单体数与核 DNA 数依次为：",
            "en": f"For diploid $2n={two_n}$ at meiosis I anaphase, counts of chromosomes, chromatids, nuclear DNA:",
            "correct": f"{two_n}, {two_n * 2}, {two_n * 2}",
            "distractors": [
                (f"{two_n // 2}, {two_n}, {two_n}", "hb_mitosis_meiosis_count"),
                (f"{two_n * 2}, 0, {two_n * 2}", "hb_dna_per_chrom_ratio_curve"),
                (f"{two_n}, 0, {two_n * 2}", "hb_synapsis_crossover_err"),
            ],
        }
    if checker == "check_respiration_ratio":
        return {
            "qtype": "choice",
            "zh": "酵母菌同时进行有氧呼吸和酒精无氧呼吸，若测得消耗 $\\text{O}_2$ 与放出 $\\text{CO}_2$ 物质的量之比为 $3:4$，则有氧与无氧消耗葡萄糖之比为：",
            "en": "Yeast consumes $\\text{O}_2$ and releases $\\text{CO}_2$ in $3:4$ molar ratio. Aerobic to anaerobic glucose ratio:",
            "correct": "1:1",
            "distractors": [
                ("3:1", "hb_resp_co2_o2_ratio"),
                ("3:4", "hb_aerobic_resp_stage_loc"),
                ("1:2", "hb_anaerobic_atp_stage_err"),
            ],
        }
    if checker == "check_resp_liquid_drop":
        return {
            "qtype": "choice",
            "zh": "测萌发种子呼吸时，甲瓶放 $\\text{NaOH}$ 溶液（液滴左移 $6\\text{ mm}$），乙瓶放清水（液滴右移 $2\\text{ mm}$），则呼吸释放 $\\text{CO}_2$ 与消耗 $\\text{O}_2$ 体积比为：",
            "en": "Respirometer: NaOH flask moves left $6\\text{ mm}$, water flask moves right $2\\text{ mm}$. Ratio $\\text{CO}_2:\\text{O}_2$:",
            "correct": "4:3",
            "distractors": [
                ("2:3", "hb_resp_drop_liquid_dir_err"),
                ("1:3", "hb_resp_co2_o2_ratio"),
                ("3:4", "hb_sugar_lipid_energy_mix"),
            ],
            "explanation_zh": "甲瓶 $\\text{NaOH}$ 吸收 $\\text{CO}_2$，液滴左移 $6\\text{ mm}$ 表示消耗 $\\text{O}_2 = 6$；乙瓶右移 $2\\text{ mm}$ 表示释放 $\\text{CO}_2$ 比消耗 $\\text{O}_2$ 多 $2$，即 $\\text{CO}_2 = 8$，故体积比 $8:6 = 4:3$。",
            "explanation_en": "NaOH absorbs CO2 so O2 consumed = 6 mm; water flask moves right by 2 mm so CO2 - O2 = 2, giving CO2 = 8 and CO2:O2 = 4:3.",
        }
    if checker == "check_calvin_and_light_shift":
        return {
            "qtype": "choice",
            "zh": "植物正在稳定光合时若突然停止光照（$\\text{CO}_2$ 供应不变），短时间内叶绿体中 $\\text{C}_3$ 与 $\\text{C}_5$ 含量的瞬时变化是：",
            "en": "When light is suddenly turned off while $\\text{CO}_2$ stays constant, instantaneous change in chloroplast $\\text{C}_3$ and $\\text{C}_5$:",
            "correct": "C₃ 上升，C₅ 下降",
            "distractors": [
                ("C₃ 下降，C₅ 上升", "hb_photo_c3_c5_shift_err"),
                ("C₃ 与 C₅ 同时下降", "hb_light_comp_sat_shift"),
                ("C₃ 与 C₅ 均保持不变", "hb_net_vs_gross_photo"),
            ],
        }
    if checker == "check_action_potential":
        return {
            "qtype": "choice",
            "zh": "神经纤维静息电位维持与受刺激产生动作电位去极化时，$\\text{K}^+/\\text{Na}^+$ 跨膜运输方式及方向分别是：",
            "en": "Ion transport modes and directions during resting potential and action potential depolarization:",
            "correct": "静息 K⁺ 协助扩散外流；去极化 Na⁺ 协助扩散内流",
            "distractors": [
                ("去极化 Na⁺ 消耗 ATP 主动运输内流", "hb_action_potential_ion"),
                ("静息 Na⁺ 外流；去极化 K⁺ 内流", "hb_synapse_one_way_err"),
                ("静息 K⁺ 主动运输内流；去极化 Na⁺ 外流", "hb_galvanometer_deflect_count"),
            ],
        }
    if checker == "check_galvanometer_deflection":
        return {
            "qtype": "choice",
            "zh": "膜外连接双电极电流表跨过一个突触（左侧突触前神经元，右侧突触后神经元），若电刺激突触后神经纤维，电流表指针偏转：",
            "en": "An extracellular galvanometer spans a synapse (left=presynaptic, right=postsynaptic). Stimulating the postsynaptic axon causes:",
            "correct": "偏转 1 次",
            "distractors": [
                ("偏转 2 次方向相反", "hb_synapse_one_way_err"),
                ("偏转 0 次", "hb_galvanometer_deflect_count"),
                ("偏转 2 次方向相同", "hb_action_potential_ion"),
            ],
            "explanation_zh": "兴奋在突触处只能由突触前膜单向传向突触后膜，不能逆向传导，故刺激突触后神经纤维仅使右侧电极处膜电位变化，指针偏转 1 次。",
            "explanation_en": "Synaptic transmission is unidirectional, so postsynaptic stimulation excites only the right electrode, giving 1 deflection.",
        }
    if checker == "check_mark_recapture":
        m_cap, n_recap, m_marked = rng.choice([(50, 40, 10), (60, 50, 15), (80, 30, 12)])
        n_est = Fraction(m_cap * n_recap, m_marked)
        return {
            "qtype": "choice",
            "zh": f"用标记重捕法调查田鼠种群数量：初捕标记 ${m_cap}$ 只放回，重捕 ${n_recap}$ 只中带标记 ${m_marked}$ 只。若标记物部分脱落，则估算值比真实值：",
            "en": f"Mark-recapture: $M={m_cap}, n={n_recap}, m={m_marked}$ (est. {n_est}). If tags fall off, the estimate is:",
            "correct": "偏大",
            "distractors": [
                ("偏小", "hb_mark_recapture_bias"),
                ("无偏差", "hb_quadrat_sampling_edge_err"),
                ("无法确定，需重测初捕总数 M", "hb_s_curve_k_half_rate"),
            ],
            "explanation_zh": f"由公式 $N = \\frac{{M \\cdot n}}{{m}}$，标记物脱落使重捕带标记数 $m$ 偏小，分母变小导致估算值（本组数据为 ${n_est}$）比真实值偏大。",
            "explanation_en": f"By $N = M \\cdot n / m$, tag loss lowers $m$, inflating the estimate (here {n_est}).",
        }
    if checker == "check_logistic_k_half":
        k_val = rng.choice([800, 1000, 1200])
        return {
            "qtype": "choice",
            "zh": f"某湖泊鱼类呈 S 型增长且环境容纳量 $K = {k_val}$，为实现可持续最大捕捞收益，捕捞后应使种群数量维持在：",
            "en": f"A fish population follows logistic growth with $K={k_val}$. For maximum sustainable yield, harvest down to:",
            "correct": str(k_val // 2),
            "distractors": [
                (str(k_val), "hb_s_curve_k_half_rate"),
                (str(k_val // 4), "hb_pop_lambda_vs_growth_rate"),
                ("接近 0", "hb_mark_recapture_bias"),
            ],
            "explanation_zh": f"S 型增长曲线在 $N = K/2 = {k_val // 2}$ 时种群增长速率最大，捕捞后维持在此处可获最大可持续产量。",
            "explanation_en": f"Logistic growth rate peaks at $N = K/2 = {k_val // 2}$.",
        }
    if checker == "check_trophic_energy_bounds":
        e_top = rng.choice([1, 2, 5])
        return {
            "qtype": "choice",
            "zh": f"某食物链含三个营养级（植物→兔→鹰），若鹰的同化量要增加 ${e_top}\\text{{ kJ}}$，至少需要消耗植物的同化量为：",
            "en": f"In a 3-trophic-level chain (plant -> rabbit -> hawk), to gain ${e_top}\\text{{ kJ}}$ in hawk, minimum plant assimilation needed:",
            "correct": f"{e_top * 25} kJ",
            "distractors": [
                (f"{e_top * 100} kJ", "hb_energy_flow_10_20_pct"),
                (f"{e_top * 5} kJ", "hb_assimilation_vs_ingestion_err"),
                (f"{e_top * 50} kJ", "hb_eco_stability_resist_resil"),
            ],
            "explanation_zh": f"求“至少”消耗植物需按最高传递效率 $20\\%$ 计算，共经历 2 个传递环节：${e_top} \\div 0.2 \\div 0.2 = {e_top * 25}\\text{{ kJ}}$。",
            "explanation_en": f"Minimum producer demand uses the maximum 20% transfer efficiency over 2 steps: ${e_top} / 0.2^2 = {e_top * 25}$ kJ.",
        }
    if checker == "check_microbe_dilution_count":
        c_avg = rng.choice([120, 150, 180])
        return {
            "qtype": "choice",
            "zh": f"稀释涂布平板法计数：稀释倍数为 $10^4$，取 $0.1\\text{{ mL}}$ 菌液涂布，平均长出 ${c_avg}$ 个菌落，则原菌液活菌浓度（个/mL）为：",
            "en": f"Dilution $10^4$, plated $0.1\\text{{ mL}}$, average {c_avg} colonies. Viable cells/mL:",
            "correct": f"{c_avg / 0.1 * 1e4:.1e}",
            "distractors": [
                (f"{c_avg * 1e4:.1e}", "hb_microbe_culture_dilution_err"),
                (f"{c_avg * 0.1 * 1e4:.1e}", "hb_selective_vs_diff_medium_err"),
                (f"{c_avg / 0.1 * 1e5:.1e}", "hb_ferment_aerobic_anaerobic_err"),
            ],
            "explanation_zh": f"活菌浓度 $= \\frac{{C}}{{V}} \\times M = \\frac{{{c_avg}}}{{0.1}} \\times 10^4 = {c_avg / 0.1 * 1e4:.1e}$ 个/mL，切勿漏除以涂布体积 $0.1\\text{{ mL}}$。",
            "explanation_en": f"Concentration $= (C / V) \\times M = ({c_avg} / 0.1) \\times 10^4 = {c_avg / 0.1 * 1e4:.1e}$ CFU/mL.",
        }
    if checker == "check_pcr_cycles_and_primer":
        n = rng.choice([3, 4, 5])
        tot = 2 ** n
        tgt = tot - 2 * n
        primers = 2 ** (n + 1) - 2
        return {
            "qtype": "choice",
            "zh": f"以 $1$ 个长基因组 DNA 为模板进行 PCR 扩增至第 ${n}$ 轮结束时，等长目的基因片段数与累计消耗引物总条数分别为：",
            "en": f"Starting from 1 long genomic DNA, after {n} PCR cycles, exact-length target dsDNA copies and cumulative primers:",
            "correct": f"等长片段 {tgt} 条，累计引物 {primers} 条",
            "distractors": [
                (f"等长片段 {tot} 条，累计引物 {tot} 条", "hb_pcr_cycle_count_electro_err"),
                (f"等长片段 {tgt} 条，累计引物 {tot - 2} 条", "hb_free_dntp_formula"),
                (f"等长片段 {tot - 2} 条，累计引物 {primers} 条", "hb_pcr_primer_dir_err"),
            ],
        }
    if checker == "check_double_digest_electrophoresis":
        return {
            "qtype": "choice",
            "zh": "基因工程构建重组质粒时，若目的基因插入并破坏了 $\\text{Tet}^r$（四环素抗性）而保留 $\\text{Amp}^r$（氨苄青霉素抗性），则含重组质粒的菌落表现为：",
            "en": "If target gene insertion disrupts $\\text{Tet}^r$ while keeping $\\text{Amp}^r$ intact, colonies with recombinant plasmid are:",
            "correct": "抗 Amp 且对 Tet 敏感，仅在含 Amp 平板生长",
            "distractors": [
                ("抗 Amp 且抗 Tet，在两种平板均生长", "hb_antibiotic_screen_invert"),
                ("对 Amp 敏感且抗 Tet", "hb_restrict_enzyme_rev_cut"),
                ("两平板均不生长", "hb_animal_cell_mab_screen_err"),
            ],
            "explanation_zh": "因 $\\text{Amp}^r$ 完整而 $\\text{Tet}^r$ 被破坏，含重组质粒的菌落能在含 Amp 的平板上生长，在含 Tet 的平板上不能生长。",
            "explanation_en": "Intact Amp^r allows growth on Amp plates, while disrupted Tet^r prevents growth on Tet plates.",
        }
    if checker == "check_net_gross_photo":
        r_val = rng.choice([2, 3, 4])
        net_val = rng.choice([v for v in (6, 8, 10) if v != 2 * r_val])
        return {
            "qtype": "choice",
            "zh": f"某植物光下测得净光合速率为 ${net_val}$，黑暗测得呼吸速率为 ${r_val}$，则总光合速率为：",
            "en": f"Net photosynthesis is {net_val} and dark respiration is {r_val}. Gross photosynthesis:",
            "correct": str(net_val + r_val),
            "distractors": [
                (str(net_val - r_val), "hb_net_vs_gross_photo"),
                (str(net_val), "formula_misapplied"),
                (str(r_val), "hb_resp_co2_o2_ratio"),
            ],
        }
    if checker == "check_concept_rubric":
        return {
            "qtype": "choice",
            "zh": f"【{kc_name}】关于生物学实验对照与因果逻辑表述，最严谨的是：",
            "en": f"[{kc_name}] Which statement about experimental control and biological causality is rigorous?",
            "correct": "遵循单一变量原则，无关变量保持相同且适宜，并按「条件→中间机制→宏观效应」作答",
            "distractors": [
                ("可同时改变两个自变量以加快实验筛选进度", "hb_control_var_multi_change"),
                ("无需设置空白对照，仅凭相关曲线即可断言唯一因果", "hb_exp_conclusion_overreach"),
                ("只写出初始条件与最终现象即可，中间生理机制可省略", primary_misc or "hb_concept_wording_causal_gap"),
            ],
        }
    r_val = rng.choice([2, 3, 4])
    net_val = rng.choice([v for v in (6, 8, 10) if v != 2 * r_val])
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】某植物光下测得净光合速率为 ${net_val}$，黑暗测得呼吸速率为 ${r_val}$，则总光合速率为：",
        "en": f"Net photosynthesis is {net_val} and dark respiration is {r_val}. Gross photosynthesis:",
        "correct": str(net_val + r_val),
        "distractors": [
            (str(net_val - r_val), primary_misc or "hb_net_vs_gross_photo"),
            (str(net_val), "formula_misapplied"),
            (str(r_val), "hb_resp_co2_o2_ratio"),
        ],
    }


def _gen_u_calc(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    kc_name = kc_name.replace("**", "")
    k = rng.choice([2, 3, 4, 5])
    if checker == "check_trig_deriv":
        return {
            "qtype": "choice",
            "zh": f"求复合函数 $f(x) = \\cos({k}x)$ 的导数 $f'(x)$：",
            "en": f"Differentiate $f(x) = \\cos({k}x)$:",
            "correct": f"-{k}sin({k}x)",
            "distractors": [
                (f"{k}sin({k}x)", "sign_inversion"),
                (f"-sin({k}x)", "chain_rule_missing_inner"),
                (f"-{k}cos({k}x)", "trig_function_swap"),
            ],
        }
    if checker == "check_antideriv_const":
        p = rng.choice([2, 3, 4])
        return {
            "qtype": "choice",
            "zh": f"不定积分 $\\int x^{{{p}}}\\,dx$ 的规范结果是：",
            "en": f"Evaluate $\\int x^{{{p}}}\\,dx$:",
            "correct": f"x^{p + 1}/{p + 1} + C",
            "distractors": [
                (f"x^{p + 1}/{p + 1}", "uc_indef_const_c_missing"),
                (f"{p}x^{p - 1} + C", "formula_misapplied"),
                (f"x^{p + 1} + C", "coefficient_dropped"),
            ],
        }
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】求复合函数 $f(x) = \\sin({k}x)$ 的导数 $f'(x)$：",
        "en": f"Differentiate $f(x) = \\sin({k}x)$:",
        "correct": f"{k}cos({k}x)",
        "distractors": [
            (f"cos({k}x)", primary_misc or "chain_rule_missing_inner"),
            (f"-{k}cos({k}x)", "sign_inversion"),
            (f"{k}sin({k}x)", "trig_function_swap"),
        ],
    }


def _gen_u_linalg(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    kc_name = kc_name.replace("**", "")
    if checker == "check_det_scalar_pow":
        n = rng.choice([2, 3, 4])
        k = rng.choice([2, 3])
        d = rng.choice([2, 3, 5])
        ans = (k ** n) * d
        cands = [k * d, (k ** (n - 1)) * d, d + k, ans + k, -ans, ans * k]
        d_vals: list[int] = []
        for v in cands:
            if v != ans and v not in d_vals:
                d_vals.append(v)
            if len(d_vals) == 3:
                break
        return {
            "qtype": "choice",
            "zh": f"设 $A$ 为 ${n}$ 阶方阵且 $\\det(A)={d}$，则 $\\det({k}A)$ 的值为：",
            "en": f"Let $A$ be ${n}\\times {n}$ with $\\det(A)={d}$. Compute $\\det({k}A)$:",
            "correct": str(ans),
            "distractors": [
                (str(d_vals[0]), "ul_det_scalar_power_drop"),
                (str(d_vals[1]), "ul_matmul_dim_mismatch"),
                (str(d_vals[2]), "formula_misapplied"),
            ],
        }
    if checker == "check_rank_nullity":
        n = rng.choice([5, 7])
        r = rng.choice([2, 3])
        return {
            "qtype": "choice",
            "zh": f"已知 $A$ 为 $3\\times {n}$ 矩阵且秩 $r(A)={r}$，则齐次线性方程组 $Ax=0$ 基础解系所含向量个数为：",
            "en": f"For a $3\\times {n}$ matrix $A$ with $\\mathrm{{rank}}(A)={r}$, dimension of solution space of $Ax=0$:",
            "correct": str(n - r),
            "distractors": [
                (str(r), "ul_rank_nullity_miss"),
                (str(3 - r), "ul_matmul_dim_mismatch"),
                (str(n), "formula_misapplied"),
            ],
        }
    c = rng.choice([4, 6, 8])
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】二次型 $f(x_1,x_2) = x_1^2 + {c}x_1 x_2 + 2x_2^2$ 对应的对称矩阵非对角元 $a_{{12}}$ 为：",
        "en": f"In the symmetric matrix for $x_1^2 + {c}x_1 x_2 + 2x_2^2$, off-diagonal $a_{{12}}$ is:",
        "correct": str(c // 2),
        "distractors": [
            (str(c), primary_misc or "ul_quad_form_offdiag_half"),
            (str(-c // 2), "sign_inversion"),
            ("0", "ul_matmul_commute_assume"),
        ],
    }


def _gen_u_prob(rng: random.Random, checker: str, kc_name: str, primary_misc: str) -> dict[str, Any]:
    kc_name = kc_name.replace("**", "")
    if checker == "check_var_linear_scale":
        a = rng.choice([2, 3, 4])
        b = rng.choice([5, 7])
        v = rng.choice([2, 3])
        return {
            "qtype": "choice",
            "zh": f"已知随机变量 $\\mathrm{{Var}}(X)={v}$，则 $\\mathrm{{Var}}({a}X+{b})$ 的值为：",
            "en": f"Given $\\mathrm{{Var}}(X)={v}$, compute $\\mathrm{{Var}}({a}X+{b})$:",
            "correct": str((a * a) * v),
            "distractors": [
                (str(a * v), "up_var_scale_no_square"),
                (str(a * v + b), "up_prob_out_of_bounds"),
                (str((a * a) * v + b), "formula_misapplied"),
            ],
        }
    if checker == "check_normal_z_score":
        mu = rng.choice([10, 20])
        sd = rng.choice([2, 3, 4])
        var = sd * sd
        x = mu + 2 * sd
        wrong_var_div = Fraction(x - mu, var)
        wrong_var_str = (
            str(wrong_var_div.numerator)
            if wrong_var_div.denominator == 1
            else f"{wrong_var_div.numerator}/{wrong_var_div.denominator}"
        )
        return {
            "qtype": "choice",
            "zh": f"设 $X\\sim N({mu}, {var})$（第二参数为方差 $\\sigma^2$），将 $X={x}$ 标准化为 $Z = \\frac{{X-\\mu}}{{\\sigma}}$ 等于：",
            "en": f"Let $X\\sim N({mu}, {var})$. Standardize $X={x}$ to $Z = (X-\\mu)/\\sigma$:",
            "correct": "2",
            "distractors": [
                (wrong_var_str, "up_normal_std_var_sd"),
                (str(x - mu), "coefficient_dropped"),
                ("-2", "sign_inversion"),
            ],
        }
    return {
        "qtype": "choice",
        "zh": f"【{kc_name}】样本容量 $n=10$，构造无偏样本方差 $S^2$ 时离差平方和应除以：",
        "en": "For sample size $n=10$, unbiased sample variance $S^2$ divides sum of squares by:",
        "correct": "9",
        "distractors": [
            ("10", primary_misc or "up_sample_var_n_vs_n1"),
            ("11", "formula_misapplied"),
            ("3", "coefficient_dropped"),
        ],
    }


_SUBJECT_GENERATORS = {
    "j_math": _gen_j_math,
    "j_phys": _gen_j_phys,
    "j_chem": _gen_j_chem,
    "h_math": _gen_h_math,
    "h_phys": _gen_h_phys,
    "h_chem": _gen_h_chem,
    "h_bio": _gen_h_bio,
    "u_calc": _gen_u_calc,
    "u_linalg": _gen_u_linalg,
    "u_prob": _gen_u_prob,
}

_CUSTOM_SUBJECT_GENERATORS: dict[str, Any] = {}


def register_subject_generator(subject_id: str, generator_fn: Any, *, override: bool = False) -> None:
    """Register a diagnostic generator hook for a custom curriculum pack subject."""
    sid = str(subject_id or "").strip()
    if not sid:
        raise ValueError("subject_id must be non-empty")
    if not callable(generator_fn):
        raise TypeError("generator_fn must be callable")
    if sid in _CUSTOM_SUBJECT_GENERATORS and not override:
        raise ValueError(f"Custom generator already registered for {sid!r}")
    _CUSTOM_SUBJECT_GENERATORS[sid] = generator_fn


_BANK_DOUBLE_SUB_SUPER_RE = re.compile(r"(?<!_)__(?!_)|\^\^")
_BANK_BROKEN_TEX_RE = re.compile(r"(?:\\_text\b|\$_text\b)")
_BANK_RAW_VAR_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_BANK_NUMERIC_RE = re.compile(r"^\$?\s*([+-]?\d+(?:\.\d+)?)\s*(.*?)\s*\$?$")
_BANK_LATEX_UNIT_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    (r"\\Omega", "Ω"),
    (r"\Omega", "Ω"),
    (r"\\cdot", "·"),
    (r"\cdot", "·"),
    ("ohm", "Ω"),
)
_BANK_KNOWN_LATEX_BRACED_TOKENS: frozenset[str] = frozenset({
    "text", "mathrm", "mathbf", "mathit", "mathbb", "mathcal", "operatorname",
    "cdot", "times", "div", "pm", "mp", "le", "ge", "ne", "approx", "infty",
    "alpha", "beta", "gamma", "delta", "theta", "lambda", "mu", "pi", "rho",
    "sigma", "tau", "phi", "omega", "Delta", "Omega", "Sigma", "Pi",
    "sin", "cos", "tan", "cot", "sec", "csc", "ln", "log", "exp", "lim",
    "max", "min", "deg", "circ", "perp", "parallel", "angle", "triangle",
})


def _is_truthy_choice_flag(val: Any) -> bool:
    return val is True or str(val or "").strip().lower() == "true"


def _has_unexpanded_bank_placeholder(text: str) -> bool:
    """Fast fail-closed guard catching bare `{var}` placeholders while allowing valid LaTeX."""
    if not text:
        return False
    if "\t" in text or _BANK_DOUBLE_SUB_SUPER_RE.search(text) or _BANK_BROKEN_TEX_RE.search(text):
        return True
    if "{{" in text:
        return True
    if "{" not in text:
        return False
    for m in _BANK_RAW_VAR_RE.finditer(text):
        token = m.group(1)
        start = m.start()
        # Single-letter math variables (`\frac1{x}`, `a_{n}`, `\{x\}`) are valid LaTeX.
        if len(token) == 1:
            continue
        if token in _BANK_KNOWN_LATEX_BRACED_TOKENS:
            continue
        # Brace directly preceded by a LaTeX command (`\text{...}`, `\mathrm{...}`, `\frac{...}{...}`, `_{...}`, `^{...}`)
        prefix = text[max(0, start - 24) : start]
        if re.search(r"(?:\\[A-Za-z]+\*?|\}|_|\^)\s*$", prefix):
            continue
        return True
    return False


def _normalize_bank_unit_display(text: str) -> str:
    """Normalize raw un-$'d LaTeX unit fragments (e.g. `45 \\Omega` -> `45 Ω`) consistently."""
    cleaned = str(text or "").strip()
    if not cleaned or "$" in cleaned:
        return cleaned
    out = cleaned
    for old, new in _BANK_LATEX_UNIT_REPLACEMENTS:
        if old in out:
            out = out.replace(old, new)
    return re.sub(r"\s+", " ", out).strip()


def _format_numeric_with_unit(val: float, decimals: int, unit: str) -> str:
    if decimals <= 0:
        num_str = str(int(round(val)))
    else:
        num_str = f"{val:.{decimals}f}"
        if "." in num_str and decimals <= 2 and num_str.endswith("0"):
            # Preserve exact precision only when source explicitly carried trailing zeros (>=3dp).
            num_str = num_str.rstrip("0").rstrip(".")
    return f"{num_str} {unit}".strip() if unit else num_str


def _derive_clean_numeric_distractor(
    correct_text: str,
    existing_texts: Sequence[str],
    *,
    unit_hint: str = "",
) -> str | None:
    """Derive 1 plausible same-unit numeric distractor when a bank item only supplies 2."""
    m_corr = _BANK_NUMERIC_RE.match(correct_text.strip())
    if not m_corr:
        return None
    raw_num, corr_unit = m_corr.group(1), m_corr.group(2).strip()
    unit = corr_unit or unit_hint
    try:
        corr_val = float(raw_num)
    except ValueError:
        return None

    decimals = len(raw_num.split(".", 1)[1]) if "." in raw_num else 0
    existing_vals: list[float] = []
    existing_norm = {correct_text.strip().casefold()}
    for txt in existing_texts:
        existing_norm.add(txt.strip().casefold())
        m_ex = _BANK_NUMERIC_RE.match(txt.strip())
        if m_ex:
            try:
                existing_vals.append(float(m_ex.group(1)))
            except ValueError:
                pass

    deltas = [abs(corr_val - ev) for ev in existing_vals if abs(corr_val - ev) > 1e-9]
    base_step = min(deltas) if deltas else (max(1.0, abs(corr_val) * 0.5) if corr_val != 0 else 1.0)
    allow_negative = corr_val < 0 or any(ev < 0 for ev in existing_vals)

    candidates: list[float] = []
    if abs(corr_val) > 1e-9:
        candidates.extend([
            corr_val * 2.0,
            corr_val * 0.5 if decimals > 0 or (abs(corr_val) % 2 == 0) else corr_val * 3.0,
            corr_val + base_step,
            corr_val - base_step,
            corr_val + 2.0 * base_step,
            corr_val * 1.5 if decimals > 0 or (abs(corr_val) % 2 == 0) else corr_val + 1.0,
            corr_val * 4.0,
            corr_val + (10.0 ** (-decimals) if decimals > 0 else 1.0),
        ])
    else:
        candidates.extend([1.0, 2.0, -1.0, 0.5])

    for cand in candidates:
        if not allow_negative and cand <= 0:
            continue
        if decimals == 0 and abs(cand - round(cand)) > 1e-6:
            continue
        if any(abs(cand - ev) < (10.0 ** (-(decimals + 1))) for ev in [corr_val, *existing_vals]):
            continue
        cand_str = _format_numeric_with_unit(cand, decimals, unit)
        if cand_str.casefold() not in existing_norm:
            return cand_str
    return None


def _extract_bank_explanation_and_steps(
    chosen: dict[str, Any],
    fmt_fn: Any,
    params: dict[str, Any],
) -> tuple[str, str, tuple[str, ...]]:
    expl_zh = fmt_fn(chosen.get("explanation_zh") or params.get("reason") or "")
    expl_en = fmt_fn(chosen.get("explanation_en") or "")
    steps_zh: list[str] = []
    raw_steps = chosen.get("steps")
    if isinstance(raw_steps, list):
        for st in raw_steps:
            if not isinstance(st, dict):
                continue
            action = fmt_fn(st.get("action_zh") or "")
            why = fmt_fn(st.get("why_zh") or "")
            line = why or action
            if line and line not in steps_zh:
                steps_zh.append(line)
        if not expl_zh and steps_zh:
            expl_zh = steps_zh[-1]
    if not expl_zh:
        rubric = chosen.get("concept_rubric")
        if isinstance(rubric, list):
            pts = [
                fmt_fn(r.get("point_zh") or "")
                for r in rubric
                if isinstance(r, dict) and str(r.get("point_zh") or "").strip()
            ]
            if pts:
                expl_zh = "；".join(pts[:2])
    return expl_zh, expl_en, tuple(steps_zh[:4])


def _generate_from_declarative_bank(
    kc_id: str,
    subject_id: str,
    seed: int | str,
    kc_meta: dict[str, Any] | None = None,
    unit_bank: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Render a deterministic, spoiler-free diagnostic spec from a calibrated L3 unit bank."""
    from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry

    bank = unit_bank
    if bank is None:
        unit_id = str((kc_meta or {}).get("unit_id") or "").strip()
        if not unit_id and "." in kc_id:
            parts = [p for p in kc_id.split(".") if p]
            if len(parts) >= 2:
                unit_id = parts[1]
        if unit_id:
            try:
                bank = get_atlas_registry().load_unit_bank(subject_id, unit_id)
            except Exception:
                bank = None
    if not isinstance(bank, dict) or not bank:
        return None

    lookup_id = str((kc_meta or {}).get("atlas_kc_id") or kc_id).strip()
    entry = bank.get(lookup_id) or bank.get(kc_id)
    if entry is None:
        return None

    if isinstance(entry, dict) and str(entry.get("audit_status") or "").strip().lower() == "quarantined":
        return None

    if isinstance(entry, list):
        candidates = [
            x
            for x in entry
            if isinstance(x, dict) and str(x.get("audit_status") or "").strip().lower() != "quarantined"
        ]
    elif isinstance(entry, dict) and isinstance(entry.get("variants"), list):
        candidates = [
            x
            for x in entry["variants"]
            if isinstance(x, dict) and str(x.get("audit_status") or "").strip().lower() != "quarantined"
        ]
    elif isinstance(entry, dict) and isinstance(entry.get("specs"), list):
        candidates = [
            x
            for x in entry["specs"]
            if isinstance(x, dict) and str(x.get("audit_status") or "").strip().lower() != "quarantined"
        ]
    elif isinstance(entry, dict):
        candidates = [entry]
    else:
        candidates = []

    if not candidates:
        return None

    preferred_codes = list((kc_meta or {}).get("misconception_codes") or [])
    fallback_pool = _same_subject_fallback_pool(subject_id, preferred_codes)

    def _try_render_candidate(base_chosen: dict[str, Any], attempt_seed: int | str) -> dict[str, Any] | None:
        chosen = dict(base_chosen)
        ps = chosen.get("problem_spec")
        if isinstance(ps, dict):
            merged = dict(ps)
            for k in ("stem_zh", "stem_en", "final_answer", "final_options", "eedi_choices", "steps"):
                if k not in merged and k in chosen:
                    merged[k] = chosen[k]
            chosen = merged

        params: dict[str, Any] = {}
        raw_env: dict[str, Any] = {}
        variant_pool = chosen.get("variant_pool")
        if variant_pool is not None:
            params, raw_env = AtlasRegistry._instantiate_variant_pool(
                lookup_id, variant_pool, seed=attempt_seed
            )

        def _fmt(val: Any) -> str:
            s = str(val or "")
            if params or raw_env:
                s = AtlasRegistry._format_bank_template_text(s, params, raw_env)
            # The diagnostic stem and answer labels render inline math, not
            # Markdown emphasis. Preserve powers in formulas and solver syntax.
            if "**" in s:
                s = re.sub(
                    r"\$[^$\n]*\$|\*\*([^*\n]+?)\*\*",
                    lambda m: m[1] if m[1] is not None else m[0],
                    s,
                )
            return s.strip()

        stem_zh = _fmt(
            params.get("stem_zh_template")
            or chosen.get("stem_zh")
            or chosen.get("stem_zh_template")
            or chosen.get("prompt_zh")
            or ""
        )
        stem_en = _fmt(
            chosen.get("stem_en")
            or chosen.get("stem_en_template")
            or chosen.get("prompt_en")
            or ""
        )
        if not stem_zh and stem_en:
            stem_zh = stem_en
        if not stem_zh:
            return None
        if not stem_en:
            stem_en = stem_zh

        final_ans = _fmt(
            params.get("final_answer_template")
            or chosen.get("final_answer")
            or chosen.get("final_answer_template")
            or chosen.get("correct")
            or ""
        )

        def _extract_choice_list(raw_list: Any) -> tuple[str, list[tuple[str, str]]] | None:
            if not isinstance(raw_list, list) or len(raw_list) < 4:
                return None
            corr = ""
            dists: list[tuple[str, str]] = []
            for opt in raw_list:
                if not isinstance(opt, dict):
                    continue
                txt = _fmt(opt.get("text") or opt.get("text_zh") or opt.get("label") or "")
                if not txt:
                    continue
                if _is_truthy_choice_flag(opt.get("is_correct")):
                    if not corr:
                        corr = txt
                else:
                    code = str(opt.get("misconception_code") or "").strip()
                    dists.append((txt, code))
            if not corr:
                corr = final_ans
            if not corr:
                return None
            seen = {corr}
            dedup: list[tuple[str, str]] = []
            for t, c in dists:
                if t and t not in seen:
                    seen.add(t)
                    dedup.append((t, c))
                if len(dedup) == 3:
                    break
            if len(dedup) == 3:
                return corr, dedup
            return None

        def _extract_from_last_step(
            raw_steps: Any,
            ans_fallback: str,
        ) -> tuple[str, list[tuple[str, str]]] | None:
            if not isinstance(raw_steps, list) or not raw_steps:
                return None
            st = raw_steps[-1]
            if not isinstance(st, dict):
                return None
            st_opts = st.get("options")
            st_dm = st.get("distractor_misconceptions")
            exp_raw = _fmt(st.get("expected_answer") or "")
            unit_raw = _fmt(st.get("unit_suffix") or "")

            # Case A: last step is a 4-option choice dict keyed by letter
            if isinstance(st_opts, dict) and len(st_opts) >= 4 and exp_raw in st_opts:
                c_txt = _fmt(st_opts[exp_raw])
                if c_txt:
                    dm_d = st_dm if isinstance(st_dm, dict) else {}
                    seen = {c_txt}
                    dedup: list[tuple[str, str]] = []
                    for k, v in st_opts.items():
                        if k == exp_raw:
                            continue
                        vt = _fmt(v)
                        if vt and vt not in seen:
                            seen.add(vt)
                            dedup.append((vt, str(dm_d.get(k) or dm_d.get(vt) or "").strip()))
                        if len(dedup) == 3:
                            break
                    if len(dedup) == 3:
                        return c_txt, dedup

            # Case B: last step distractor_misconceptions holds direct numeric/text values
            if isinstance(st_dm, dict) and st_dm and not all(
                str(k).strip() in {"A", "B", "C", "D"} for k in st_dm
            ):
                ans_norm = _normalize_bank_unit_display(ans_fallback)
                unit_norm = _normalize_bank_unit_display(unit_raw)
                # Infer clean unit from ans_norm when unit_suffix is absent (e.g. `60 m` with exp `60`)
                if not unit_norm and ans_norm:
                    m_ans = _BANK_NUMERIC_RE.match(ans_norm)
                    if m_ans and m_ans.group(2).strip():
                        unit_norm = m_ans.group(2).strip()

                def _with_unit(v_raw: Any) -> str:
                    v_txt = _normalize_bank_unit_display(_fmt(v_raw))
                    if not v_txt:
                        return ""
                    if unit_norm and "$" not in v_txt and not v_txt.endswith(unit_norm):
                        m_v = _BANK_NUMERIC_RE.match(v_txt)
                        if m_v and not m_v.group(2).strip():
                            return f"{m_v.group(1)} {unit_norm}"
                    return v_txt

                exp_u = _with_unit(st.get("expected_answer") or "")
                c_txt = (
                    ans_norm
                    if (
                        ans_norm
                        and (
                            not exp_u
                            or ans_norm == exp_u
                            or (unit_norm and unit_norm in ans_norm and exp_raw and exp_raw in ans_norm)
                        )
                    )
                    else exp_u
                )
                if not c_txt:
                    return None
                seen = {c_txt}
                dedup = []
                for k, mc in st_dm.items():
                    kt = _with_unit(k)
                    if kt and kt not in seen:
                        seen.add(kt)
                        dedup.append((kt, str(mc or "").strip()))
                    if len(dedup) == 3:
                        break
                if len(dedup) == 2:
                    extra = _derive_clean_numeric_distractor(
                        c_txt, [d[0] for d in dedup], unit_hint=unit_norm
                    )
                    if extra and extra not in seen:
                        seen.add(extra)
                        fb_code = fallback_pool[2 % len(fallback_pool)] if fallback_pool else "formula_misapplied"
                        dedup.append((extra, fb_code))
                if len(dedup) == 3:
                    return c_txt, dedup
            return None

        extracted = (
            _extract_choice_list(chosen.get("final_options"))
            or _extract_choice_list(chosen.get("eedi_choices"))
            or _extract_from_last_step(chosen.get("steps"), final_ans)
        )
        effective_stem_zh = stem_zh
        effective_stem_en = stem_en

        if extracted is None:
            ut = chosen.get("unseen_transfer")
            if isinstance(ut, dict):
                ut_stem_zh = _fmt(ut.get("stem_zh") or ut.get("stem_zh_template") or "")
                ut_stem_en = _fmt(ut.get("stem_en") or ut.get("stem_en_template") or "")
                ut_ans = _fmt(ut.get("final_answer") or ut.get("final_answer_template") or final_ans)
                ut_ext = (
                    _extract_choice_list(ut.get("final_options"))
                    or _extract_choice_list(ut.get("eedi_choices"))
                    or _extract_from_last_step(ut.get("steps"), ut_ans)
                )
                if ut_ext is not None:
                    extracted = ut_ext
                    if ut_stem_zh:
                        effective_stem_zh = ut_stem_zh
                        effective_stem_en = ut_stem_en or ut_stem_zh

        if extracted is None:
            return None

        correct_text, distractors = extracted
        clean_correct = sanitize_student_choice_text(correct_text, lang="zh")
        clean_dists = [(sanitize_student_choice_text(t, lang="zh"), c) for t, c in distractors]
        choices = [clean_correct, *(t for t, _ in clean_dists)]
        if len(set(choices)) != 4 or any(not c for c in choices):
            return None
        if detect_option_spoiler_leak(choices, 0, lang="zh"):
            return None

        expl_zh, expl_en, steps_zh = _extract_bank_explanation_and_steps(chosen, _fmt, params)
        stem_zh_norm = normalize_spaced_inline_math(effective_stem_zh)
        stem_en_norm = normalize_spaced_inline_math(effective_stem_en)
        expl_zh_norm = normalize_spaced_inline_math(expl_zh)
        expl_en_norm = normalize_spaced_inline_math(expl_en)
        steps_zh_norm = tuple(normalize_spaced_inline_math(s) for s in steps_zh)

        for field_text in (stem_zh_norm, stem_en_norm, expl_zh_norm, expl_en_norm, *choices, *steps_zh_norm):
            if _has_unexpanded_bank_placeholder(field_text):
                return None

        spec_tq = str(chosen.get("template_quality") or "").strip().lower()
        return {
            "qtype": "choice",
            "zh": stem_zh_norm,
            "en": stem_en_norm,
            "correct": clean_correct,
            "distractors": clean_dists,
            "explanation_zh": expl_zh_norm,
            "explanation_en": expl_en_norm,
            "steps_zh": steps_zh_norm,
            "from_verified_bank": spec_tq in {"dedicated", "dedicated_verified", ""},
        }

    digest = hashlib.sha256(f"decl:{lookup_id}:{seed}".encode("utf-8")).digest()
    chosen_base = candidates[int.from_bytes(digest[:8], "big") % len(candidates)]
    for sub_seed in (seed, f"{seed}:r1", f"{seed}:r2", f"{seed}:r3"):
        rendered = _try_render_candidate(chosen_base, sub_seed)
        if rendered is not None:
            return rendered
    return None


def render_diagnostic_item(
    template_id: str,
    seed: int | str = 0,
    *,
    kc_meta: dict[str, Any] | None = None,
    unit_bank: dict[str, Any] | None = None,
) -> DiagnosticItem:
    """Render a deterministic parameterized diagnostic item in < 5ms (0 LLM)."""
    tid = str(template_id or "").strip()
    atlas_kc_id = tid[5:] if tid.startswith("diag.") else tid
    resolved_kc_id = atlas_kc_id
    kc_unit_id = ""
    kc_declared_tq = ""
    if kc_meta is None:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        reg = get_atlas_registry()
        kc = reg.get_kc_or_none(atlas_kc_id)
        if kc is None:
            v2_ids = reg.resolve_v2_kc_ids(atlas_kc_id)
            if v2_ids:
                kc = reg.get_kc(v2_ids[0])
            else:
                kc = reg.get_kc(atlas_kc_id)
        resolved_kc_id = kc.atlas_kc_id
        subj_id = kc.subject_id
        kc_name = kc.name_zh
        kc_unit_id = kc.unit_id or kc.module_id
        kc_declared_tq = str(kc.template_quality or "")
        plugin = str(kc.verifier_binding.get("plugin") or "math_school")
        checker = str(kc.verifier_binding.get("checker") or "check_sign_flip")
        miscs = list(kc.misconception_codes)
        effective_kc_meta: dict[str, Any] = {
            "atlas_kc_id": resolved_kc_id,
            "subject_id": subj_id,
            "name_zh": kc_name,
            "unit_id": kc_unit_id,
            "verifier_binding": kc.verifier_binding,
            "misconception_codes": miscs,
            "template_quality": kc_declared_tq,
        }
    else:
        resolved_kc_id = str(kc_meta.get("atlas_kc_id") or atlas_kc_id)
        subj_id = str(kc_meta.get("subject_id") or atlas_kc_id.split(".")[0])
        kc_name = str(kc_meta.get("name_zh") or atlas_kc_id)
        kc_unit_id = str(kc_meta.get("unit_id") or "")
        kc_declared_tq = str(kc_meta.get("template_quality") or "")
        vb = kc_meta.get("verifier_binding") or {}
        plugin = str(vb.get("plugin") or "math_school")
        checker = str(vb.get("checker") or "check_sign_flip")
        miscs = list(kc_meta.get("misconception_codes") or [])
        effective_kc_meta = dict(kc_meta)
        effective_kc_meta.setdefault("atlas_kc_id", resolved_kc_id)

    rng = _seeded_rng(tid, seed)
    spec_fn = KC_TEMPLATE_REGISTRY.get(atlas_kc_id)
    if spec_fn is not None:
        spec = spec_fn(rng)
        clean_correct = sanitize_student_choice_text(spec.correct_zh, lang="zh")
        clean_distractors = [
            (sanitize_student_choice_text(d_zh, lang="zh"), mcode)
            for d_zh, _d_en, mcode in spec.distractors
        ]
        options, corr_letter, misc_map = _shuffle_mcq(
            rng,
            clean_correct,
            clean_distractors,
            subject_id=subj_id,
            preferred_codes=miscs,
        )
        return DiagnosticItem(
            template_id=tid,
            atlas_kc_id=atlas_kc_id,
            question_type="choice",
            prompt_zh=normalize_spaced_inline_math(spec.stem_zh),
            prompt_en=normalize_spaced_inline_math(spec.stem_en),
            options=options,
            correct_answer=corr_letter,
            distractor_misconceptions=misc_map,
            verifier_plugin=plugin,
            checker=checker,
            guess=0.20,
            slip=0.10,
            template_quality="dedicated",
            explanation_zh=normalize_spaced_inline_math(spec.explanation_zh),
            explanation_en=normalize_spaced_inline_math(spec.explanation_en),
            steps_zh=tuple(normalize_spaced_inline_math(s) for s in spec.steps_zh),
        )

    custom_gen = _CUSTOM_SUBJECT_GENERATORS.get(subj_id)
    primary_misc = miscs[0] if miscs else ""
    _, bare_checker = _normalize_checker_name(checker)
    synthetic_checker_override = (
        kc_meta is not None
        and unit_bank is None
        and not kc_meta.get("unit_id")
        and not kc_meta.get("atlas_kc_id")
    )
    used_verified_bank = False
    if custom_gen is not None:
        spec_dict = custom_gen(rng, bare_checker, kc_name, primary_misc)
    elif synthetic_checker_override and subj_id in _SUBJECT_GENERATORS:
        spec_dict = _SUBJECT_GENERATORS[subj_id](rng, bare_checker, kc_name, primary_misc)
    else:
        spec_dict = _generate_from_declarative_bank(
            resolved_kc_id,
            subj_id,
            seed,
            kc_meta=effective_kc_meta,
            unit_bank=unit_bank,
        )
        if spec_dict is not None:
            used_verified_bank = bool(spec_dict.get("from_verified_bank"))
        else:
            subj_gen = _SUBJECT_GENERATORS.get(subj_id) or _gen_j_math
            spec_dict = subj_gen(rng, bare_checker, kc_name, primary_misc)

    clean_correct = sanitize_student_choice_text(spec_dict["correct"], lang="zh")
    clean_distractors = [
        (sanitize_student_choice_text(d_txt, lang="zh"), d_code)
        for d_txt, d_code in spec_dict["distractors"]
    ]
    options, corr_letter, misc_map = _shuffle_mcq(
        rng,
        clean_correct,
        clean_distractors,
        subject_id=subj_id,
        preferred_codes=miscs,
    )
    if kc_declared_tq == "generic":
        template_quality: Literal["dedicated", "generic"] = "generic"
    elif used_verified_bank:
        template_quality = "dedicated"
    else:
        template_quality = get_template_quality(atlas_kc_id, checker)
    return DiagnosticItem(
        template_id=tid,
        atlas_kc_id=atlas_kc_id,
        question_type="choice",
        prompt_zh=normalize_spaced_inline_math(spec_dict["zh"]),
        prompt_en=normalize_spaced_inline_math(spec_dict["en"]),
        options=options,
        correct_answer=corr_letter,
        distractor_misconceptions=misc_map,
        verifier_plugin=plugin,
        checker=checker,
        guess=0.20,
        slip=0.10,
        template_quality=template_quality,
        explanation_zh=normalize_spaced_inline_math(str(spec_dict.get("explanation_zh") or "")),
        explanation_en=normalize_spaced_inline_math(str(spec_dict.get("explanation_en") or "")),
        steps_zh=tuple(
            normalize_spaced_inline_math(str(s)) for s in (spec_dict.get("steps_zh") or ())
        ),
    )


_PLUGIN_DISPLAY_ZH: dict[str, str] = {
    "univ_stem": "高等数理推导",
    "math_school": "中学数学推理",
    "physics": "物理量纲与规律",
    "chemistry": "化学守恒与计量",
    "biology": "遗传与生理规律",
    "sympy_equiv": "符号等价推导",
}


def render_worked_example_ladder(
    ladder_template_id: str,
    seed: int | str = 0,
) -> dict[str, Any]:
    """Generate deterministic L0/L1/L2 worked-example ladder for a KC."""
    tid = str(ladder_template_id or "").strip()
    if tid.startswith("ldr."):
        atlas_kc_id = tid[4:]
    elif tid.startswith("diag."):
        atlas_kc_id = tid[5:]
    else:
        atlas_kc_id = tid
    diag_item = render_diagnostic_item(f"diag.{atlas_kc_id}", seed=seed)
    l2_item = render_diagnostic_item(f"diag.{atlas_kc_id}", seed=f"{seed}:l2")

    corr_text = diag_item.options.get(diag_item.correct_answer, diag_item.correct_answer)
    l2_corr_text = l2_item.options.get(l2_item.correct_answer, l2_item.correct_answer)

    misc_code = next(iter(diag_item.distractor_misconceptions.values()), "formula_misapplied")
    bridge_zh = MISCONCEPTION_TAXONOMY.get(misc_code, {}).get("bridge_zh", "逐行核对前提与等价变换。")
    discipline_label = _PLUGIN_DISPLAY_ZH.get(diag_item.verifier_plugin, "数理逻辑推导")

    if len(diag_item.steps_zh) == 3:
        l0_steps = list(diag_item.steps_zh)
    else:
        step2_body = (
            "；".join(diag_item.steps_zh)
            if diag_item.steps_zh
            else (
                diag_item.explanation_zh
                if diag_item.explanation_zh
                else f"按「{discipline_label}」规范列出核心关系式并逐行代值求解，严禁跳步。"
            )
        )
        l0_steps = [
            f"第1步（审题定前提）：读清题目条件，{bridge_zh}",
            f"第2步（核心推导）：{step2_body}",
            f"第3步（验证收尾）：核对边界/符号/单位后得出结果「{corr_text}」。",
        ]

    return {
        "ladder_template_id": tid,
        "atlas_kc_id": atlas_kc_id,
        "verifier_plugin": diag_item.verifier_plugin,
        "checker": diag_item.checker,
        "worked_example_steps": l0_steps,
        "completion": {
            "prompt_zh": diag_item.prompt_zh,
            "missing_step_hint_zh": bridge_zh,
            "expected_answer": corr_text,
        },
        "independent": {
            "prompt_zh": l2_item.prompt_zh,
            "prompt_en": l2_item.prompt_en,
            "options": dict(l2_item.options),
            "correct_letter": l2_item.correct_answer,
            "expected_answer": l2_corr_text,
        },
    }


__all__ = [
    "DiagnosticItem",
    "get_template_quality",
    "register_subject_generator",
    "render_diagnostic_item",
    "render_worked_example_ladder",
]
