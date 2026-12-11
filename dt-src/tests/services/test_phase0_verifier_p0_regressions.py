"""Phase 0 Track 0C P0 regression tests covering anti-DoS, 10-subject verifiers, grading, and seams."""

from __future__ import annotations

from fractions import Fraction
import json
import subprocess
import sys
import time

import pytest

from deeptutor.learning.grading import grade_answer
from deeptutor.services.practice.answers import check_answer, check_answer_detailed
from deeptutor.services.practice.card_quality import audit_card_candidate
from deeptutor.services.practice.grading import (
    evaluate_deterministic_quiz_grade,
    extract_quiz_choice_set,
    grade_deterministic,
    match_draft_to_options,
)
from deeptutor.services.practice.math_verifier import check_symbolic_equivalence
from deeptutor.services.practice.modality import (
    classify_assessment_modality,
    classify_entry_modality,
)
from deeptutor.services.practice.stem_verifiers import (
    dispatch_stem_answer,
    dispatch_stem_steps,
    normalize_colloquial_math,
    solve_offline_reference,
)
from deeptutor.services.practice.stem_verifiers.biology import solve_punnett_fractions
from deeptutor.services.practice.stem_verifiers.math_school import verify_math_school_steps
from deeptutor.services.practice.stem_verifiers.physics import parse_quantity_with_unit_meta
from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_steps
from deeptutor.services.practice.step_verifier import (
    _mask_numeric_unit_tokens,
    diagnose_ink_lasso_handwriting,
    verify_derivation_steps,
)


def test_anti_dos_symbolic_caps_and_domain_preservation() -> None:
    t0 = time.perf_counter()
    res_blowup, _ = check_symbolic_equivalence("(x+y+z+a+b)^{15}", "0")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert res_blowup is None
    assert elapsed_ms < 500.0

    res_mul, _ = check_symbolic_equivalence("((x+1)^{100})*((y+1)^{100})", "0")
    assert res_mul is None

    # Periodic unit power (-1)^{2025} = -1 and i^{2025} = i via complex arithmetic checker
    res_neg1, _ = check_symbolic_equivalence("(-1)^{2025}", "-1")
    assert res_neg1 is True
    assert dispatch_stem_answer(
        "i", "i^{2025}", subject_id="h_math", checker="check_complex_arith_mod_conj"
    ).passed is True

    # Underflow / tiny exponent must never collapse to 0
    assert check_symbolic_equivalence("1e-400", "0")[0] is not True
    assert check_symbolic_equivalence("1e-1001", "0")[0] is not True

    # Domain collapse guards on equations (removable hole vs constant, ln domain)
    assert check_symbolic_equivalence("y = (x-1)/(x-1)", "y = 1", strip_lhs=False)[0] is False
    assert check_symbolic_equivalence("y = exp(ln(x))", "y = x", strip_lhs=False)[0] is False


def test_colloquial_normalizer_math_scripts_flag() -> None:
    # Default math_scripts=False does not rewrite x² or ½ via _preprocess_math_scripts,
    # and physics parses 1.6×10⁻¹⁹ C without corruption
    raw_false, _ = normalize_colloquial_math("x² + ½", math_scripts=False)
    assert "x^2" not in raw_false and "1/2" not in raw_false
    assert dispatch_stem_answer("1.6e-19 C", "1.6×10⁻¹⁹ C", subject_id="h_phys").passed is True

    # math_scripts=True converts Unicode scripts & vulgar fractions for math plugins
    norm_pow, changed_pow = normalize_colloquial_math("x² + ½", math_scripts=True)
    assert changed_pow is True
    assert ("x^{2}" in norm_pow or "x^2" in norm_pow) and "1/2" in norm_pow


def test_physics_7d_si_case_sensitivity_affine_temp_and_unit_family() -> None:
    # Case-sensitive SI prefixes: mW vs MW, pA vs Pa, m vs M
    assert dispatch_stem_answer("1 MW", "1000000 W", subject_id="h_phys").passed is True
    assert dispatch_stem_answer("1 MW", "1 mW", subject_id="h_phys").passed is False
    assert dispatch_stem_answer("1 Pa", "1 pA", subject_id="h_phys").passed is False
    assert dispatch_stem_answer("1 m", "1 M", subject_id="h_phys").passed is False

    # Affine temperature point (0 °C == 273.15 K, != 0 K) vs temperature difference (1 °C == 1 K)
    assert dispatch_stem_answer(
        "273.15 K", "0 °C", subject_id="j_phys", quantity_kind="temp_point"
    ).passed is True
    assert dispatch_stem_answer(
        "0 K", "0 °C", subject_id="j_phys", quantity_kind="temp_point"
    ).passed is False
    assert dispatch_stem_answer(
        "10 K", "10 °C", subject_id="j_phys", quantity_kind="temp_diff"
    ).passed is True

    # Dimensionless unit_family isolation
    assert dispatch_stem_answer("50 dB", "50°", subject_id="j_phys").passed is False
    assert dispatch_stem_answer("50%", "50°", subject_id="j_phys").passed is False

    # enforce_target_unit + unit_suffix
    assert dispatch_stem_answer(
        "10 m/s", "36 km/h", subject_id="j_phys", enforce_target_unit=True
    ).passed is False
    assert dispatch_stem_answer(
        "10 m/s", "10", subject_id="j_phys", unit_suffix="m/s"
    ).passed is True


def test_chemistry_boundary_a_case_safety_and_physics_non_hijack() -> None:
    # Case-sensitive chemical species & formulas
    assert grade_deterministic("CO", "Co", subject_id="j_chem").correct is False
    assert grade_deterministic("CO", "OC").correct is False
    assert grade_deterministic("NO", "ON").correct is False
    assert grade_deterministic("Cu", "uC").correct is False
    assert grade_deterministic("NO", "N").correct is False
    assert grade_deterministic("NO", "F", subject_id="j_chem").correct is False
    assert grade_deterministic("NaOH", "naoh").correct is False
    assert grade_deterministic("H2O", "H²O", subject_id="j_chem").correct is False
    assert grade_deterministic("SO₄²⁻", "SO4^2-", subject_id="h_chem").correct is True
    assert grade_deterministic("SO₄²⁻", "SO⁴₂⁻", subject_id="h_chem").correct is False

    # Must not accept RHS alone for chemical equations
    assert grade_deterministic("2H2 + O2 = 2H2O", "2H2O", subject_id="j_chem").correct is False
    assert grade_deterministic("2H2 + O2 = 2H2O", "2H2O", subject_id="h_chem").correct is False

    # Single-reactant decomposition equation must not trigger assignment_mismatch
    assert grade_deterministic(
        "CaCO3 = CaO + CO2", r"CaCO_3 = CaO + CO_2", subject_id="j_chem"
    ).correct is True

    # Chemistry numeric ratio & tolerance checks (with and without explicit units)
    assert (
        grade_deterministic(
            "8.8",
            "8.80",
            subject_id="j_chem",
            checker="chemistry.check_jchem_numeric_ratio",
        ).correct
        is True
    )
    assert (
        grade_deterministic(
            "3:4",
            "6:8",
            subject_id="j_chem",
            checker="chemistry.check_jchem_numeric_ratio",
        ).correct
        is True
    )
    assert grade_deterministic("8.8 g", "8.8", subject_id="j_chem").correct is False

    # Numeric early-exit must not bypass domain misconception diagnosis
    sol_res = grade_deterministic(
        "50%",
        "100%",
        question="某温度下溶解度 S = 100 g，求饱和溶液的溶质质量分数",
        subject_id="j_chem",
        checker="chemistry.check_jchem_solubility",
    )
    assert sol_res.correct is False
    assert sol_res.details["misconception_code"] == "jc_solubility_per_100g_solution"

    # allow_sympy=False must still run deterministic chemistry verification
    assert grade_deterministic(
        "2H2 + O2 = 2H2O", r"2H_2 + O_2 = 2H_2O", allow_sympy=False, subject_id="j_chem"
    ).correct is True

    # Physics equations must NOT be hijacked by chemistry
    for lhs, rhs in [
        ("P == V", "P == V"),
        ("I_1 + I_2 = I_3", "I_1 + I_2 = I_3"),
        ("P_1V_1 = P_2V_2", "P_1V_1 = P_2V_2"),
        ("W = Pt", "W = Pt"),
    ]:
        res = evaluate_deterministic_quiz_grade(
            question_type="fill_in_blank",
            options=None,
            correct_answer=lhs,
            user_answer=rhs,
            subject_id="h_phys",
        )
        assert res is not None and res["verdict"] == "correct"

    # Quiz choice key-first and case-sensitive value matching
    elem_opts = {"A": "B", "B": "C", "C": "N", "D": "O"}
    assert extract_quiz_choice_set("B", elem_opts) == {"B"}
    co_opts = {"A": "CO", "B": "Co"}
    assert extract_quiz_choice_set("Co", co_opts) == {"B"}
    assert match_draft_to_options("N", {"A": "NO", "B": "N2O", "C": "NO2", "D": "N2"}, {"A"})["verdict"] != "correct"

    # solve_offline_reference raw chem equation balancing
    ref = solve_offline_reference(r"配平 Fe + O2 \xlongequal{点燃} Fe3O4")
    assert ref["verified"] is True and ref["domain"] == "chemistry"
    assert "3Fe" in ref["final_answer"] and "2O2" in ref["final_answer"]


def test_math_school_sets_brackets_var_binding_freshman_and_steps() -> None:
    # Unordered braced sets
    assert dispatch_stem_answer(r"\{1, 2\}", r"\{2, 1\}", subject_id="h_math").passed is True
    # Mixed interval unions
    assert dispatch_stem_answer(
        r"(-\infty, -1) \cup [2, +\infty)", r"(-\infty, -1) \cup [2, +\infty)", subject_id="h_math"
    ).passed is True
    assert dispatch_stem_answer(
        r"(-\infty, -1) \cup [2, +\infty)", r"(-\infty, -1] \cup [2, +\infty)", subject_id="h_math"
    ).passed is False

    # Variable binding preserved (x=3, y=2 != x=2, y=3)
    bad_sys = dispatch_stem_answer("x=2, y=3", "x=3, y=2", subject_id="j_math")
    assert bad_sys is not None and bad_sys.passed is False

    # check_freshman_dream catches (a+b)^2 = a^2 + b^2
    fd = dispatch_stem_answer(
        "(a+b)^2", "a^2 + b^2", subject_id="j_math", checker="check_freshman_dream"
    )
    assert fd is not None and fd.passed is False
    assert fd.misconception_code == "jm_freshman_dream_sq"

    # check_factor_complete rejects unfactored repeat
    fc = dispatch_stem_answer(
        "(x-2)^2", "x^2 - 4*x + 4", subject_id="j_math", checker="check_factor_complete"
    )
    assert fc is not None and fc.passed is False

    # jm_* heuristics do not leak to h_math
    hm_fd = dispatch_stem_answer(
        "(a+b)^2", "a^2 + b^2", subject_id="h_math", checker="check_freshman_dream"
    )
    assert hm_fd is not None and hm_fd.passed is False
    assert not hm_fd.misconception_code.startswith("jm_")


def test_univ_stem_noncomm_matrix_u_prob_mpmath_and_u_calc_steps() -> None:
    # Noncommutative matrix AST
    assert dispatch_stem_answer("(AB)^{-1}", "B^{-1}A^{-1}", subject_id="u_linalg").passed is True
    bad_mat = dispatch_stem_answer("B^{-1}A^{-1}", "A^{-1}B^{-1}", subject_id="u_linalg")
    assert bad_mat is not None and bad_mat.passed is False
    assert bad_mat.misconception_code == "ul_inv_trans_order_keep"

    # u_prob hypothesis polarity ("不拒绝H0" vs "拒绝H0")
    hyp_ok = dispatch_stem_answer(
        "不拒绝H0", "fail to reject H0", subject_id="u_prob", checker="check_hypothesis_decision"
    )
    assert hyp_ok is not None and hyp_ok.passed is True
    hyp_bad = dispatch_stem_answer(
        "不拒绝H0", "拒绝H0", subject_id="u_prob", checker="check_hypothesis_decision"
    )
    assert hyp_bad is not None and hyp_bad.passed is False

    # u_prob mpmath quantile check
    z_ok = dispatch_stem_answer(
        "1.96", "1.95996", subject_id="u_prob", checker="check_normal_z_score"
    )
    assert z_ok is not None and z_ok.passed is True

    # u_calc +C must not be hijacked by u_prob (P0-R1)
    calc_c = dispatch_stem_answer(
        "x**2 + C", "x**2", subject_id="u_calc", verifier_plugin="univ_stem", checker="check_antideriv_const"
    )
    assert calc_c is not None and calc_c.passed is False
    assert calc_c.tier == "stem_univ_calc"
    assert calc_c.misconception_code == "uc_indef_const_c_missing"

    # u_calc u-du scaling step check
    du_res = dispatch_stem_steps(
        ["u = 3*x", "du = 1 dx"],
        question=r"计算 \int \cos(3x) dx",
        subject_id="u_calc",
    )
    assert du_res is not None and du_res["misconception_code"] == "coefficient_dropped"


def test_biology_locus_lethal_antiparallel_and_labeled_ratios() -> None:
    # Locus-level lethal: "aB" does not kill "AaBb" (only kills genotypes with a + B? Wait: lethal "aB" is invalid for AaBb unless exact locus)
    dist = solve_punnett_fractions("Aa", "Aa", lethal_genotypes={"AA"})
    assert dist == {"Aa": Fraction(2, 3), "aa": Fraction(1, 3)}
    dist_ab = solve_punnett_fractions("AaBb", "AaBb", lethal_genotypes={"aB"})
    assert "AaBb" in dist_ab

    # Antiparallel DNA/RNA equivalence
    assert dispatch_stem_answer("5'-AUGCCU-3'", "3'-UCCGUA-5'", subject_id="h_bio").passed is True

    # Labeled unordered ratios
    assert dispatch_stem_answer(
        "2/3 Aa : 1/3 aa", "1/3 aa : 2/3 Aa", subject_id="h_bio", checker="check_lethal_renorm"
    ).passed is True


def test_answers_check_answer_detailed_and_matched_key() -> None:
    co_entry = {
        "question": "下列表示一氧化碳还是钴？选钴元素：",
        "question_type": "single_choice",
        "options": {"A": "CO", "B": "Co"},
        "correct_answer": "B",
        "subject_id": "j_chem",
    }
    det_ok = check_answer_detailed(co_entry, "Co")
    assert det_ok is not None
    assert det_ok.correct is True
    assert det_ok.details["matched_key"] == "B"
    assert check_answer(co_entry, "Co") is True

    det_wrong = check_answer_detailed(co_entry, "CO")
    assert det_wrong is not None
    assert det_wrong.correct is False
    assert det_wrong.details["matched_key"] == "A"

    # Key-first priority over option values
    elem_entry = {
        "question": "选出碳元素符号：",
        "question_type": "single_choice",
        "options": {"A": "B", "B": "C", "C": "N", "D": "O"},
        "correct_answer": "B",
        "subject_id": "j_chem",
    }
    det_elem = check_answer_detailed(elem_entry, "B")
    assert det_elem is not None and det_elem.correct is True
    assert det_elem.details["matched_key"] == "B"

    # Objective equation/symbolic/short kinds
    eq_entry = {
        "question": "写出碳酸钙高温分解的化学方程式：",
        "question_type": "equation",
        "options": {},
        "correct_answer": "CaCO3 = CaO + CO2",
        "subject_id": "j_chem",
    }
    det_eq = check_answer_detailed(eq_entry, r"CaCO_3 = CaO + CO_2")
    assert det_eq is not None and det_eq.correct is True

    # Non-true_false NO vs N must not match as boolean
    no_entry = {
        "question": "写出氮气与氧气反应生成的一氧化氮化学式：",
        "question_type": "fill_blank",
        "options": {},
        "correct_answer": "NO",
        "subject_id": "j_chem",
    }
    assert check_answer(no_entry, "N") is False


def test_card_quality_and_modality_kwargs_and_chemistry_guards() -> None:
    # card_quality accepts subject_id & knowledge_point_id, exempts {CO, Co}
    chem_card = audit_card_candidate(
        question="下列化学符号表示钴元素的是哪一项？",
        correct_answer="B",
        options={"A": "CO", "B": "Co", "C": "NO", "D": "N2"},
        subject_id="j_chem",
        knowledge_point_id="j_chem.u03.t07.s2",
    )
    assert chem_card["passed"] is True
    assert "duplicate_options" not in chem_card["issues"]

    # Non-chem duplicate words alongside CO/Co still trigger duplicate_options
    mixed_card = audit_card_candidate(
        question="Choose the correct option:",
        correct_answer="A",
        options={"A": "CO", "B": "Co", "C": "Apple", "D": "apple"},
    )
    assert "duplicate_options" in mixed_card["issues"]

    # modality accepts subject_id & knowledge_point_id, prevents CaCl2 genotype hijack & chem downgrade
    prof_chem = classify_assessment_modality(
        question="写出碳酸钙的化学式：",
        correct_answer="CaCO3",
        subject_id="j_chem",
        knowledge_point_id="j_chem.u04.t07.s2",
    )
    assert prof_chem.modality == "stem_symbolic"
    assert prof_chem.domain == "chemistry"
    assert prof_chem.allow_sympy is False

    prof_cacl2 = classify_assessment_modality(
        question="写出氯化钙的化学式：",
        correct_answer="CaCl2",
        subject_id="j_chem",
    )
    assert prof_cacl2.domain == "chemistry"

    prof_entry = classify_entry_modality(
        {
            "question": "求函数 f(x) = x^2 的导数",
            "correct_answer": "2x",
            "subject_id": "h_math",
            "knowledge_point_id": "h_math.u13.t02.s1",
        }
    )
    assert prof_entry.domain != "math_stem"
    assert prof_entry.modality == "stem_symbolic"


@pytest.mark.asyncio
async def test_step_verifier_and_ink_lasso_tiers_and_p0_fixes() -> None:
    # 1. u_linalg noncommutative step error caught before Section 2b/2c
    linalg_res = await verify_derivation_steps(
        "(AB)^{-1} = A^{-1}B^{-1}",
        question="化简可逆矩阵乘积的逆 (AB)^{-1}",
        subject_id="u_linalg",
        allow_llm=False,
    )
    assert linalg_res["all_valid"] is False
    assert linalg_res["earliest_error_step"] == 1
    assert linalg_res["verification_tier"].startswith("stem_")

    # 2. Chemistry unit expected_answer ("8.8 g") catches wrong stoichiometry step (x = 11 != 8.8)
    chem_res = await verify_derivation_steps(
        "100 / 25 = 44 / x\n100 * x = 1100\nx = 11",
        expected_answer="8.8 g",
        question="称取 25 g 石灰石（CaCO3 质量分数 80%）与足量稀盐酸反应，求生成 CO2 质量",
        subject_id="j_chem",
        allow_llm=False,
    )
    assert chem_res["all_valid"] is False
    assert chem_res["earliest_error_step"] == 1

    # 3. HC-P0-2: earliest error step between scalar prefix and chem step
    hc_res = await verify_derivation_steps(
        "n = 1 + 1 = 3\n2H2 + O2 = 2H2O",
        subject_id="h_chem",
        allow_llm=False,
    )
    assert hc_res["all_valid"] is False
    assert hc_res["earliest_error_step"] == 1

    # 4. diagnose_ink_lasso_handwriting preserves verification_tier ("stem_*" or "deterministic_sympy", never "partial_valid")
    ink_res = diagnose_ink_lasso_handwriting(
        "1. 1/(x-2) = 1\n2. x = 2",
        question="解方程 1/(x-2) = 1",
        subject_id="j_math",
    )
    tier = ink_res["step_audit"]["verification_tier"]
    assert tier != "partial_valid"
    assert tier == "deterministic_sympy" or tier.startswith("stem_")
    assert ink_res["earliest_error_step"] == 2
    assert ink_res["earliest_error_index"] == 1


def test_learning_grading_negation_masking_and_chem_safety() -> None:
    # Positive chemistry/legal statements containing non-negating compounds MUST pass
    assert grade_answer("生成无色气体", "气体", question_type="open", subject_id="j_chem") is True
    assert grade_answer("分别加入稀盐酸", "加入稀盐酸", question_type="open", subject_id="j_chem") is True
    assert grade_answer("将不溶于水的碳酸钙过滤分离", "过滤分离", question_type="open", subject_id="j_chem") is True
    assert grade_answer("向不饱和溶液中加入溶质", "加入溶质", question_type="open", subject_id="j_chem") is True
    assert grade_answer("依法没收违法所得", "违法所得", question_type="open") is True

    # Clause-level predicate negation MUST fail
    assert grade_answer("澄清石灰水不会马上出现明显变浑浊", "变浑浊", question_type="open", subject_id="j_chem") is False
    assert grade_answer("不能使无色酚酞变红", "无色酚酞变红", question_type="open", subject_id="j_chem") is False
    assert grade_answer("得到不饱和溶液", "饱和溶液", question_type="open", subject_id="j_chem") is False

    # Case sensitivity & CJK fuzzy-match block
    assert grade_answer("naoh", "NaOH", question_type="short", subject_id="j_chem") is False
    assert grade_answer("Co", "CO", question_type="short", subject_id="j_chem") is False
    assert grade_answer("氯化亚铁溶液", "氯化铁溶液", question_type="short", subject_id="j_chem") is False


def test_iter2_bug1_anti_dos_mul_and_exp_caps_fast_abort() -> None:
    # Bug #1 + Reviewer Minor #2: multiplicative & high-degree expansions abort cleanly (<0.5s)
    dos_cases = [
        "((a+b+c)^{15})*((d+e+f)^{7})",
        "((x+1)^{4})*((y+1)^{4})*((z+1)^{4})*((a+1)^{4})*((b+1)^{4})",
        "(a+b+c)^{30}",
        "((x+1)**50)*((y+1)**50)",
    ]
    # Warm-up SymPy once before timing individual DoS probes
    check_symbolic_equivalence("(x+1)^4", "x^4+4x^3+6x^2+4x+1")
    for expr in dos_cases:
        t0 = time.perf_counter()
        res, reason = check_symbolic_equivalence(expr, "0")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert (res, reason) == (None, "")
        assert elapsed_ms < 500.0

    # Legitimate polynomial expansion still passes
    assert check_symbolic_equivalence("(x+1)^4", "x^4+4x^3+6x^2+4x+1")[0] is True


def test_iter2_bug2_colloquial_normalizer_preserves_scripts_when_disabled() -> None:
    # Bug #2: math_scripts=False MUST NOT flatten Unicode superscripts/subscripts via NFKC
    expected_preserved = [
        ("1.6×10⁻¹⁹ C", "10-19"),
        ("9.8 m/s²", "s2"),
        ("10⁻⁵", "10-5"),
        ("SO₄²⁻", "SO42-"),
        ("Fe²⁺", "Fe2+"),
    ]
    for raw, forbidden_flat in expected_preserved:
        norm, _ = normalize_colloquial_math(raw, math_scripts=False)
        assert forbidden_flat not in norm
        for ch in raw:
            if ch in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻₀₁₂₃₄₅₆₇₈₉":
                assert ch in norm


def test_iter2_bug3_learning_grading_masks_non_negating_phrases() -> None:
    # Bug #3: Mask "不是为了" and "not only" (case-insensitive) while preserving true negations
    assert grade_answer("这不是为了记住光合作用", "光合作用", "open") is True
    assert grade_answer("学习不是为了考试光合作用", "光合作用", "open") is True
    assert grade_answer("It is not only essential for photosynthesis", "photosynthesis", "open") is True
    assert grade_answer("Not only is it essential for photosynthesis", "photosynthesis", "open") is True

    # True negations still rejected
    assert grade_answer("It cannot only support photosynthesis", "photosynthesis", "open") is False
    assert grade_answer("这不是光合作用", "光合作用", "open") is False
    assert grade_answer("溶液中无沉淀产生", "沉淀", "open", subject_id="j_chem") is False
    assert grade_answer("It is not photosynthesis", "photosynthesis", "open") is False
    assert grade_answer("得到不饱和溶液", "饱和溶液", "open", subject_id="j_chem") is False


@pytest.mark.asyncio
async def test_iter2_bug4_step_verifier_chem_units_and_chained_assignments() -> None:
    # Bug #4 Case 4A: unit-bearing chemistry derivation passes with valid tier
    res_4a = diagnose_ink_lasso_handwriting(
        "n = 0.2 mol\nm = 0.2 * 44 = 8.8 g",
        expected_answer="8.8 g",
        question="计算 0.2 mol CO2 的质量",
        subject_id="j_chem",
    )
    assert res_4a["all_valid"] is True
    assert res_4a["earliest_error_step"] is None
    assert res_4a["verification_tier"] != "partial_valid"
    assert res_4a["verification_tier"] == "deterministic_sympy" or res_4a["verification_tier"].startswith("stem_")

    # Bug #4 Case 4B: chained assignment + evaluation passes
    res_4b = diagnose_ink_lasso_handwriting(
        "n = 0.2\nm = 0.2 * 44\nm = 8.8",
        expected_answer="8.8 g",
        question="计算 0.2 mol CO2 的质量",
        subject_id="j_chem",
    )
    assert res_4b["all_valid"] is True
    assert res_4b["earliest_error_step"] is None
    assert res_4b["verification_tier"] != "partial_valid"
    assert res_4b["verification_tier"] == "deterministic_sympy" or res_4b["verification_tier"].startswith("stem_")

    # Async verify_derivation_steps agrees on valid derivations
    async_4a = await verify_derivation_steps(
        "n = 0.2 mol\nm = 0.2 * 44 = 8.8 g",
        expected_answer="8.8 g",
        question="计算 0.2 mol CO2 的质量",
        subject_id="j_chem",
        allow_llm=False,
    )
    assert async_4a["all_valid"] is True

    # Genuinely wrong unit-bearing / scalar chemistry steps still fail
    bad_neg = diagnose_ink_lasso_handwriting(
        "n = 0.2 mol\nm = 0.2 * 44 = -8.8 g",
        expected_answer="8.8 g",
        question="计算 0.2 mol CO2 的质量",
        subject_id="j_chem",
    )
    assert bad_neg["all_valid"] is False
    assert bad_neg["earliest_error_step"] == 2

    bad_val = diagnose_ink_lasso_handwriting(
        "x = 11",
        expected_answer="8.8 g",
        question="计算 0.2 mol CO2 的质量",
        subject_id="j_chem",
    )
    assert bad_val["all_valid"] is False
    assert bad_val["earliest_error_step"] == 1


def test_iter2_bug5_derivative_lhs_and_rearranged_equations() -> None:
    # Bug #5: canonical derivative LHS & asymmetric equation rearrangement
    assert check_symbolic_equivalence(r"dy/dx = 2x", r"\frac{dy}{dx} = 2x")[0] is True
    assert check_symbolic_equivalence("y - x = 1", "y = x + 1")[0] is True
    assert check_symbolic_equivalence(r"y - 1 = \sqrt{x-1}", r"y = \sqrt{x-1} + 1")[0] is True

    # Variable mismatches still fail
    assert check_symbolic_equivalence(r"dy/dt = 2x", r"\frac{dy}{dx} = 2x")[0] is False
    assert check_symbolic_equivalence("x = 1", "y = 1")[0] is False


def test_iter2_bug6_univ_stem_implicit_one_du_dx() -> None:
    # Bug #6: du = dx catches dropped coefficient when u = 2x, passes when u = x + 1
    bad_du = verify_univ_steps(
        ["u = 2x", "du = dx"],
        question=r"\int \cos(2x) dx",
        subject_id="u_calc",
        checker="check_du_scaling",
    )
    assert bad_du["all_valid"] is False
    assert bad_du["misconception_code"] == "coefficient_dropped"

    ok_du = verify_univ_steps(
        ["u = x + 1", "du = dx"],
        question=r"\int \cos(x+1) dx",
        subject_id="u_calc",
        checker="check_du_scaling",
    )
    assert ok_du["all_valid"] is True


def test_iter2_bug7_math_school_nested_parens_domain_and_denom() -> None:
    # Bug #7: nested parentheses in log domain & rational denominator checks
    log_bad = verify_math_school_steps(
        [r"\ln((x-1)^2) = 0", "x = 1"],
        subject_id="h_math",
        checker="check_log_domain",
    )
    assert log_bad["all_valid"] is False
    assert log_bad["misconception_code"] == "hm_log_arg_domain_drop"

    rat_bad = verify_math_school_steps(
        ["1/((x-1)(x+1)) = 0", "x = 1"],
        subject_id="h_math",
        checker="check_denom_nonzero",
    )
    assert rat_bad["all_valid"] is False
    assert rat_bad["misconception_code"] == "jm_rational_eq_extraneous"


def test_iter2_bug8_physics_chinese_assignment_labels() -> None:
    # Bug #8: Chinese assignment LHS stripped before unit alias substitution
    samples = [
        ("速度 = 5 m/s", 5.0, "m/s"),
        ("温度 = 20 °C", 20.0, "°C"),
        ("密度 = 1 g/cm³", 1000.0, "g/cm^3"),
        ("牛顿第二定律 F = 10 N", 10.0, "N"),
    ]
    for raw, expected_si, expected_unit in samples:
        meta = parse_quantity_with_unit_meta(raw)
        assert meta is not None, f"Failed to parse {raw!r}"
        assert meta["has_unit"] is True
        assert meta["unit"] == expected_unit
        assert abs(float(meta["si_value"]) - expected_si) < 1e-6

    assert dispatch_stem_answer(
        "温度 = 20 °C", "293.15 K", subject_id="j_phys", quantity_kind="temp_point"
    ).passed is True


def test_iter3_eq_and_div_anti_dos_under_200ms() -> None:
    # Warm up SymPy once before timing individual DoS probes
    check_symbolic_equivalence("(x+1)^4", "x^4+4x^3+6x^2+4x+1")

    eq_dos_cases = [
        ("((a+b+c+d)^{6})*((e+f)^{2}) = 1", "((a+b+c+d)^{6})*((e+f)^{2}) = 2"),
        ("((a+b+c)^{4})*((d+e+f)^{4}) = 1", "((a+b+c)^{4})*((d+e+f)^{4}) = 2"),
        ("((x+1)^{15})*((y+1)^{15}) = 1", "((x+1)^{15})*((y+1)^{15}) = 2"),
        ("1/((a+b+c)^{12}) = 1", "1/((a+b+c)^{12}) = 2"),
        ("((x+y+z+1)^{5}) + ((a+b+c+1)^{5}) = 1", "((x+y+z+1)^{5}) + ((a+b+c+1)^{5}) = 2"),
        ("((a+b+c)^{12}) = 1", "((a+b+c)^{12}) = 2"),
    ]
    for a, b in eq_dos_cases:
        t0 = time.perf_counter()
        res, reason = check_symbolic_equivalence(a, b)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert (res, reason) == (None, "")
        assert elapsed_ms < 200.0

    expr_dos_cases = [
        "((a+b+c)**4)*((d+e+f)**4)",
        "((a+b+c+d)**6)*((e+f)**2)",
        "1/((a+b+c)^{12})",
    ]
    for a in expr_dos_cases:
        t0 = time.perf_counter()
        res, reason = check_symbolic_equivalence(a, "0")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert (res, reason) == (None, "")
        assert elapsed_ms < 200.0

    # Legitimate expressions and equations still pass
    assert check_symbolic_equivalence("(a+b)^6", "a^6+6a^5b+15a^4b^2+20a^3b^3+15a^2b^4+6ab^5+b^6")[0] is True
    assert check_symbolic_equivalence("(x+y)^3", "x^3+3x^2y+3xy^2+y^3")[0] is True
    assert check_symbolic_equivalence("(-1)^{1000000}", "1")[0] is True
    assert check_symbolic_equivalence("1/x = 0", "x/x^2 = 0")[0] is True
    assert check_symbolic_equivalence("(x-1)/(x-1)=1", "1=1")[0] is False


def test_iter3_multivar_c_not_integral_constant() -> None:
    # Lowercase c inside multivariable expressions MUST NOT swallow +1 offset
    assert check_symbolic_equivalence("1/((a+b+c)^{14})", "1/((a+b+c)^{14}) + 1") == (False, "symbolic_mismatch")
    assert check_symbolic_equivalence("a + b + c", "a + b + c + 1") == (False, "symbolic_mismatch")

    # Genuine indefinite integral +C checks preserved
    assert check_symbolic_equivalence("x^2", "x^2 + C") == (False, "constant_offset")
    assert check_symbolic_equivalence("sin(x)^2 + C", "-cos(x)^2 + C")[0] is True
    assert check_symbolic_equivalence("x^2 + c", "x^2 + C")[0] is True


@pytest.mark.asyncio
async def test_iter3_step_verifier_unit_bypasses_and_physics_multi_unit() -> None:
    # 2a: Trailing non-math prose must NOT bypass final unit check (8.8 kg != 8.8 g)
    res_2a = diagnose_ink_lasso_handwriting(
        "n = 0.2 mol\nm = 0.2 * 44 = 8.8 kg\n答：结果如上",
        expected_answer="8.8 g",
        question="计算质量",
        subject_id="j_chem",
    )
    assert res_2a["all_valid"] is False
    assert res_2a["earliest_error_step"] == 2

    # 2b: 2-step same-variable assignment chain catches conflicting units (8.8 g vs 8.8 kg)
    res_2b = diagnose_ink_lasso_handwriting(
        "m = 8.8 g\nm = 8.8 kg",
        expected_answer="8.8 g",
        question="计算质量",
        subject_id="j_chem",
    )
    assert res_2b["all_valid"] is False
    assert res_2b["earliest_error_step"] == 2

    # 2c: Common SI units supported with subject_id="" and compound inline unit arithmetic
    res_2c_no_subj = diagnose_ink_lasso_handwriting(
        "v = 10 m/s\nt = 5 s\ns = 10 * 5 = 50 m",
        expected_answer="50 m",
        question="求路程",
        subject_id="",
    )
    assert res_2c_no_subj["all_valid"] is True

    res_2c_mul = diagnose_ink_lasso_handwriting(
        "v = 10 m/s\nt = 5 s\ns = 10 m/s * 5 s = 50 m",
        expected_answer="50 m",
        question="求路程",
        subject_id="j_phys",
    )
    assert res_2c_mul["all_valid"] is True

    res_2c_mul_bad = await verify_derivation_steps(
        "v = 10 m/s\nt = 5 s\ns = 10 m/s * 5 s = 50 km",
        expected_answer="50 m",
        question="求路程",
        subject_id="j_phys",
        allow_llm=False,
    )
    assert res_2c_mul_bad["all_valid"] is False
    assert res_2c_mul_bad["earliest_error_step"] == 3

    # Pure algebra with variable 'm' (no unit context) remains unaffected
    alg_res = diagnose_ink_lasso_handwriting(
        "5 m + 3 = 13\n5 m = 10\nm = 2",
        expected_answer="m = 2",
        question="解方程 5m + 3 = 13",
        subject_id="",
    )
    assert alg_res["all_valid"] is True


def test_iter4_sum_of_rationals_anti_dos_and_identical_eq() -> None:
    check_symbolic_equivalence("(x+1)^4", "x^4+4x^3+6x^2+4x+1")

    dos_cases = [
        ("1/(a+b+c)**2 + 1/(d+e+f)**2 + 1/(g+h)**2 = 1", "1/(a+b+c)**2 + 1/(d+e+f)**2 + 1/(g+h)**2 = 2"),
        ("1/(a+b+c)**3 + 1/(d+e+f)**2 = 1", "1/(a+b+c)**3 + 1/(d+e+f)**2 = 2"),
        ("(a+b+c)^{4} = 1", "(a+b+c)^{4} = 2"),
        ("1/((a+b+c)^{4}) = 1", "1/((a+b+c)^{4}) = 2"),
        ("(a+b+c)**2 * (d+e)**2 = 1", "(a+b+c)**2 * (d+e)**2 = 2"),
    ]
    for a, b in dos_cases:
        t0 = time.perf_counter()
        res, reason = check_symbolic_equivalence(a, b)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert (res, reason) == (None, "")
        assert elapsed_ms < 200.0

    # Identical high-term equation short-circuits cleanly while domain mismatch stays False
    assert check_symbolic_equivalence("(x+y+z)^5 = 0", "(x+y+z)^5 = 0") == (True, "exact_symbolic")
    assert check_symbolic_equivalence("(x-1)/(x-1)=1", "1=1")[0] is False
    assert check_symbolic_equivalence("y - x = 1", "y = x + 1")[0] is True
    assert check_symbolic_equivalence(r"y - 1 = \sqrt{x-1}", r"y = \sqrt{x-1} + 1")[0] is True
    assert check_symbolic_equivalence("1/x = 0", "x/x^2 = 0")[0] is True


def test_iter4_multivar_lower_c_with_upper_C() -> None:
    assert check_symbolic_equivalence("a+b+c+C", "a+b+2*c+C") == (False, "symbolic_mismatch")
    assert check_symbolic_equivalence("a+b+c+C", "a+b+C") == (False, "symbolic_mismatch")
    assert check_symbolic_equivalence("c+x", "c+x+C") == (False, "constant_offset")
    assert check_symbolic_equivalence("x^2 + c", "x^2 + C") == (True, "exact_symbolic")
    assert check_symbolic_equivalence("sin(x)^2 + C", "-cos(x)^2 + C") == (True, "exact_symbolic")
    assert check_symbolic_equivalence("x^2", "x^2 + C") == (False, "constant_offset")


def test_iter4_algebra_g_t_L_not_units() -> None:
    for subj in ("j_math", ""):
        res_g = diagnose_ink_lasso_handwriting(
            "g = 2\ny = 5g - 2g = 6",
            expected_answer="6",
            question="simplify",
            subject_id=subj,
        )
        assert res_g["all_valid"] is True

        res_t = diagnose_ink_lasso_handwriting(
            "t = 2\ny = 5t - 2t = 6",
            expected_answer="6",
            question="simplify",
            subject_id=subj,
        )
        assert res_t["all_valid"] is True

        res_L = diagnose_ink_lasso_handwriting(
            "L = 3\nW = 5L = 15",
            expected_answer="15",
            question="simplify",
            subject_id=subj,
        )
        assert res_L["all_valid"] is True

    # Unit-bearing chemistry & physics under subject_id="" still pass
    chem_ok = diagnose_ink_lasso_handwriting(
        "n = 0.2 mol\nm = 0.2 * 44 = 8.8 g",
        expected_answer="8.8 g",
        question="calc mass",
        subject_id="",
    )
    assert chem_ok["all_valid"] is True

    phys_ok = diagnose_ink_lasso_handwriting(
        "v = 10 m/s\nt = 5 s\ns = 10 * 5 = 50 m",
        expected_answer="50 m",
        question="calc distance",
        subject_id="",
    )
    assert phys_ok["all_valid"] is True


def test_iter4_physics_kmh_si_var_and_unit_bypasses() -> None:
    # 3a: km/h variable substitution evaluates in SI units
    kmh_ok = diagnose_ink_lasso_handwriting(
        "v = 36 km/h\nt = 10 s\ns = v * t = 100 m",
        expected_answer="100 m",
        question="test",
        subject_id="j_phys",
    )
    assert kmh_ok["all_valid"] is True

    kmh_bad = diagnose_ink_lasso_handwriting(
        "v = 36 km/h\nt = 10 s\ns = v * t = 360 m",
        expected_answer="100 m",
        question="test",
        subject_id="j_phys",
    )
    assert kmh_bad["all_valid"] is False
    assert kmh_bad["earliest_error_step"] == 3

    # 3b: unlabelled Step 2 must not bypass Step 1 wrong unit
    bypass_unlabelled = diagnose_ink_lasso_handwriting(
        "m = 8.8 kg\n8.8 g",
        expected_answer="8.8 g",
        question="test",
        subject_id="j_chem",
    )
    assert bypass_unlabelled["all_valid"] is False

    # 3c: trailing unrelated assignment must not bypass expected_answer LHS unit check
    bypass_other_var = diagnose_ink_lasso_handwriting(
        "m = 8.8 kg\nk = 1",
        expected_answer="m = 8.8 g",
        question="test",
        subject_id="j_chem",
    )
    assert bypass_other_var["all_valid"] is False


def test_iter5_physics_var_unit_collision_scalar_mul_and_bypasses() -> None:
    # Bug 1: physics/chem derivations where variable symbols collide with SI units
    for steps, exp, q in [
        ("s = 10 m\nv = 2 m/s\nt = s / v = 5 s", "5 s", "find time"),
        ("s = 10 m\nv = 2 m/s\nt = s / v = 5 s", "t = 5 s", "find time"),
        ("g = 10 m/s^2\nm = 500 g", "500 g", "find mass"),
        ("W = 100 J\nt = 2 s\nP = W / t = 50 W", "50 W", "find power"),
        ("m = 2 kg\nd = 10 m", "10 m", "find distance"),
    ]:
        for subj in ("j_phys", ""):
            res = diagnose_ink_lasso_handwriting(steps, expected_answer=exp, question=q, subject_id=subj)
            assert res["all_valid"] is True, (steps, subj, res)

    # Wrong value/unit in collision cases still fails
    bad_s_t = diagnose_ink_lasso_handwriting(
        "s = 10 m\nv = 2 m/s\nt = s / v = 50 s",
        expected_answer="5 s",
        question="find time",
        subject_id="j_phys",
    )
    assert bad_s_t["all_valid"] is False
    assert bad_s_t["earliest_error_step"] == 3

    # Full 19-letter algebra matrix (unspaced & spaced) remains valid under j_math and ""
    for subj in ("j_math", ""):
        for ch in ("g", "t", "L", "l", "m", "s", "N", "J", "W", "V", "A", "K", "C", "T", "F", "H", "S", "h", "d"):
            alg_unspaced = diagnose_ink_lasso_handwriting(
                f"{ch} = 2\ny = 5{ch} - 2{ch} = 6",
                expected_answer="6",
                question="simplify",
                subject_id=subj,
            )
            alg_spaced = diagnose_ink_lasso_handwriting(
                f"{ch} = 2\ny = 5 {ch} - 2 {ch} = 6",
                expected_answer="6",
                question="simplify",
                subject_id=subj,
            )
            assert alg_unspaced["all_valid"] is True, (subj, ch, alg_unspaced)
            assert alg_spaced["all_valid"] is True, (subj, ch, alg_spaced)

    # reviewer_t0c_4 Minor 1: dimensionless scalar variable * non-SI dimensional variable
    for subj in ("j_phys", ""):
        scalar_mul_ok = diagnose_ink_lasso_handwriting(
            "m = 2000 g\nk = 3\nF = k * m = 6 kg",
            expected_answer="6 kg",
            question="find force",
            subject_id=subj,
        )
        assert scalar_mul_ok["all_valid"] is True, (subj, scalar_mul_ok)

    scalar_mul_bad = diagnose_ink_lasso_handwriting(
        "m = 2000 g\nk = 3\nF = k * m = 6000 kg",
        expected_answer="6 kg",
        question="find force",
        subject_id="j_phys",
    )
    assert scalar_mul_bad["all_valid"] is False
    assert scalar_mul_bad["earliest_error_step"] == 3

    # Bug 2a & 2b: multi-step wrong-unit bypasses fail, legitimate multi-mass passes
    bypass_2a = diagnose_ink_lasso_handwriting(
        "m = 8.8 kg\n4.4 * 2",
        expected_answer="8.8 g",
        question="mass",
        subject_id="j_chem",
    )
    assert bypass_2a["all_valid"] is False

    bypass_2b = diagnose_ink_lasso_handwriting(
        "m = 8.8 kg\nm1 = 1 kg\n8.8 g",
        expected_answer="8.8 g",
        question="mass",
        subject_id="j_chem",
    )
    assert bypass_2b["all_valid"] is False

    legit_multi = diagnose_ink_lasso_handwriting(
        "m1 = 1 kg\nm = 8.8 g\n8.8 g",
        expected_answer="8.8 g",
        question="mass",
        subject_id="j_chem",
    )
    assert legit_multi["all_valid"] is True

    legit_diff = diagnose_ink_lasso_handwriting(
        "m1 = 10 g\nm2 = 2 g\nm1 - m2 = 8 g",
        expected_answer="8 g",
        question="mass",
        subject_id="j_chem",
    )
    assert legit_diff["all_valid"] is True

    legit_unitless = diagnose_ink_lasso_handwriting(
        "n = 0.2\nm = 0.2 * 44\nm = 8.8",
        expected_answer="8.8 g",
        question="mass",
        subject_id="j_chem",
    )
    assert legit_unitless["all_valid"] is True


def test_iter6_dimensionless_si_ratio_bypasses_and_exp_lhs_unit() -> None:
    # Bug 1: dimensionless ratio of non-SI vs SI variables evaluates in SI units
    for steps, exp, subj, expected_ok in [
        ("m1 = 500 g\nm2 = 1 kg\nk = m1 / m2 = 0.5", "0.5", "j_chem", True),
        ("m1 = 500 g\nm2 = 1 kg\nk = m1 / m2 = 500", "500", "j_chem", False),
        ("s1 = 100 cm\ns2 = 2 m\nk = s1 / s2 = 0.5", "0.5", "j_phys", True),
        ("v1 = 36 km/h\nv2 = 10 m/s\nk = v1 / v2 = 1", "1", "j_phys", True),
        ("m1 = 500 g\nm2 = 1 kg\nk = m1 / m2\nm3 = k * 4 kg = 2 kg", "2 kg", "j_phys", True),
    ]:
        res = diagnose_ink_lasso_handwriting(steps, expected_answer=exp, question="ratio", subject_id=subj)
        assert res["all_valid"] is expected_ok, (steps, exp, subj, res)

    # Bug 2: remaining multi-step wrong-unit bypasses fail while legitimate cases pass
    for bad_steps in [
        "m = 8.8 kg\n4.4 * 2\n8.8 g",
        "m = 8.8 kg\nm1 = 1 kg\n4.4 * 2",
        "m = 8.8 kg\nm1 = 1 kg\n8.8",
        "m = 8.8 kg\n4.4 g * 2",
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer="8.8 g", question="mass", subject_id="j_chem"
        )
        assert res["all_valid"] is False, (bad_steps, res)

    for ok_steps, ok_exp in [
        ("m1 = 1 kg\nm = 8.8 g\n4.4 * 2", "8.8 g"),
        ("m1 = 1 kg\nm = 8.8 g\n8.8 g", "8.8 g"),
        ("m1 = 10 g\nm2 = 2 g\nm1 - m2 = 8 g", "8 g"),
        ("m1 = 10 g\nm2 = 2 g\n10 g - 2 g", "8 g"),
        ("m1 = 10 g\nm2 = 2 g\n10 - 2", "8 g"),
        ("n = 0.2\nm = 0.2 * 44\nm = 8.8", "8.8 g"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            ok_steps, expected_answer=ok_exp, question="mass", subject_id="j_chem"
        )
        assert res["all_valid"] is True, (ok_steps, ok_exp, res)

    # Bug 3: subject_id="" accepts exp_lhs == unit_str in unit context while preserving pure algebra
    ohm_res = diagnose_ink_lasso_handwriting(
        "I = 2 A\nR = 5 ohm\nV = I * R = 10 V",
        expected_answer="V = 10 V",
        question="volt",
        subject_id="",
    )
    assert ohm_res["all_valid"] is True, ohm_res

    alg_v = diagnose_ink_lasso_handwriting(
        "V = 5\nW = 2 * V = 10",
        expected_answer="10",
        question="algebra",
        subject_id="",
    )
    assert alg_v["all_valid"] is True, alg_v

    alg_g = diagnose_ink_lasso_handwriting(
        "g = 2\ny = 5g - 2g = 6",
        expected_answer="6",
        question="algebra",
        subject_id="",
    )
    assert alg_g["all_valid"] is True, alg_g


def test_iter7_multivar_unit_arithmetic_bypasses_and_single_letter_unit_ctx() -> None:
    # Bug 1: multi-variable wrong-unit arithmetic & inline-equality bypasses fail
    for bad_steps, exp, subj in [
        ("m = 8.8 kg\nm1 = 1 kg\n4.4 g * 2", "8.8 g", "j_chem"),
        ("v = 36 km/h\nv1 = 10 m/s\n18 m/s * 2", "36 m/s", "j_phys"),
        ("m = 8.8 kg\nm1 = 1 kg\n4.4 * 2 = 8.8 g", "8.8 g", "j_chem"),
        ("s = 100 cm\ns1 = 2 m\n50 * 2 = 100 m", "100 m", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="unit check", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    # Legitimate multi-variable derivations remain valid
    for ok_steps, exp, subj in [
        ("m1 = 10 g\nm2 = 2 g\n5 g + 3 g", "8 g", "j_chem"),
        ("m1 = 10 g\nm2 = 2 g\n10 g - 2 g", "8 g", "j_chem"),
        ("m1 = 10 g\nm2 = 2 g\n10 - 2", "8 g", "j_chem"),
        ("m1 = 1 kg\nm = 8.8 g\n4.4 * 2", "8.8 g", "j_chem"),
        ("m1 = 1 kg\nm = 8.8 g\n8.8 g", "8.8 g", "j_chem"),
        ("m1 = 500 g\nm2 = 1 kg\nk = m1 / m2\nm3 = k * 4 kg = 2 kg", "2 kg", "j_phys"),
        ("m1 = 1000 g\nm2 = 2000 g\nm1 + m2 = 3 kg", "3 kg", "j_chem"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            ok_steps, expected_answer=exp, question="unit check", subject_id=subj
        )
        assert res["all_valid"] is True, (ok_steps, exp, subj, res)

    # Bug 2: single-letter-only SI unit context under subject_id=""
    for steps, exp in [
        ("I = 2 A\nP = 10 W\nV = P / I = 5 V", "V = 5 V"),
        ("V = 10 V\nP = 20 W\nA = P / V = 2 A", "A = 2 A"),
        ("F = 10 N\nd = 2 m\nJ = F * d = 20 J", "J = 20 J"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            steps, expected_answer=exp, question="physics", subject_id=""
        )
        assert res["all_valid"] is True, (steps, exp, res)

    # Spaced algebra with defined LHS variable under subject_id="" remains valid
    alg_spaced_g = diagnose_ink_lasso_handwriting(
        "g = 2\ny = 5 g - 2 g = 6",
        expected_answer="6",
        question="algebra",
        subject_id="",
    )
    assert alg_spaced_g["all_valid"] is True, alg_spaced_g


def test_iter8_unit_converting_sums_unit_masking_and_lhs_unit_ctx() -> None:
    # Bug 1: valid multi-variable unit-converting sums pass
    for ok_steps, exp, subj in [
        ("m1 = 500 g\nm2 = 500 g\n500 g + 500 g", "1 kg", "j_phys"),
        ("m1 = 100 g\nm2 = 900 g\n100 g + 900 g", "1 kg", "j_chem"),
        ("s1 = 50 cm\ns2 = 150 cm\n50 cm + 150 cm", "2 m", "j_phys"),
        ("v1 = 18 km/h\nv2 = 18 km/h\n18 km/h + 18 km/h", "10 m/s", "j_phys"),
        ("m1 = 1 kg\nm2 = 2 kg\n5 g + 3 g", "8 g", "j_chem"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            ok_steps, expected_answer=exp, question="unit conversion", subject_id=subj
        )
        assert res["all_valid"] is True, (ok_steps, exp, subj, res)

    # Low 3a: mixed-scale multi-variable wrong-unit literal reuse still fails
    for bad_steps, exp, subj in [
        ("m = 4.4 kg\nm1 = 1 g\n4.4 g * 2", "8.8 g", "j_chem"),
        ("m = 4.4 kg\nm1 = 1 g\n4.4 * 2 = 8.8 g", "8.8 g", "j_chem"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="unit conversion", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    # Bug 2: unit tokens (m/g/s) preceded by numbers do not mask 1-var/2-var collisions
    for bad_steps, exp, subj in [
        ("m = 8.8 km\nm1 = 1 km\n4.4 m * 2", "8.8 m", "j_phys"),
        ("m = 8.8 km\n4.4 m * 2", "8.8 m", "j_phys"),
        ("g = 8.8 kg\ng1 = 1 kg\n4.4 g * 2", "8.8 g", "j_chem"),
        ("g = 8.8 kg\n4.4 g * 2", "8.8 g", "j_chem"),
        ("s = 8.8 min\ns1 = 1 min\n4.4 s * 2", "8.8 s", "j_phys"),
        ("m = 8.8 km\nm1 = 1 km\n4.4 * 2 = 8.8 m", "8.8 m", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="unit masking", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    # Legitimate variable references named m still pass
    legit_m = diagnose_ink_lasso_handwriting(
        "m = 1000 g\nm1 = 2000 g\nm + m1 = 3 kg",
        expected_answer="3 kg",
        question="mass sum",
        subject_id="j_chem",
    )
    assert legit_m["all_valid"] is True, legit_m

    # Low 3b: subject_id="" when every single-letter unit also appears on an assignment LHS
    power_res = diagnose_ink_lasso_handwriting(
        "A = 2 A\nV = 5 V\nW = A * V = 10 W",
        expected_answer="W = 10 W",
        question="power",
        subject_id="",
    )
    assert power_res["all_valid"] is True, power_res


def test_iter9_1var_unit_conversions_scalar_factors_and_sci_masking() -> None:
    # Finding 1: valid 1-variable unit-converting arithmetic & inline equality derivations pass
    for ok_steps, exp, subj in [
        ("m1 = 500 g\n500 g * 2", "1 kg", "j_phys"),
        ("m1 = 500 g\n500 g + 500 g", "1 kg", "j_phys"),
        ("s1 = 50 cm\n50 cm + 150 cm", "2 m", "j_phys"),
        ("v1 = 18 km/h\n18 km/h * 2", "10 m/s", "j_phys"),
        ("m1 = 500 g\n500 g * 2 = 1 kg", "1 kg", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            ok_steps, expected_answer=exp, question="1-var unit conversion", subject_id=subj
        )
        assert res["all_valid"] is True, (ok_steps, exp, subj, res)

    # Finding 1 negative checks: raw-number, unitless, and conflicting-unit reuse still fail
    for bad_steps, exp, subj in [
        ("m = 8.8 km\n4.4 m * 2", "8.8 m", "j_phys"),
        ("g = 8.8 kg\n4.4 g * 2", "8.8 g", "j_chem"),
        ("m = 4.4 kg\n4.4 * 2", "8.8 g", "j_phys"),
        ("m = 4.4 kg\n4.4 * 2", "8.8 g", "j_chem"),
        ("m = 4.4 kg\n4.4 * 2 = 8.8 g", "8.8 g", "j_chem"),
        ("m = 4.4 kg\n4.4 g * 2", "8.8 g", "j_chem"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="1-var collision", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    # Finding 2: dimensionless scalar factor alongside unit-bearing operand passes even if another var shares magnitude
    for ok_steps, exp, subj in [
        ("m1 = 500 g\nm2 = 2 g\n500 g * 2", "1 kg", "j_phys"),
        ("m1 = 100 g\nm2 = 10 g\n100 g * 10", "1 kg", "j_chem"),
        ("s1 = 50 cm\ns2 = 4 cm\n50 cm * 4", "2 m", "j_phys"),
        ("v1 = 18 km/h\nv2 = 2 km/h\n18 km/h * 2", "10 m/s", "j_phys"),
        ("m1 = 500 g\nm2 = 2 g\n500 g * 2 = 1 kg", "1 kg", "j_phys"),
        ("m1 = 500 g\nm2 = 2 g\n2 * 500 g = 1 kg", "1 kg", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            ok_steps, expected_answer=exp, question="scalar factor", subject_id=subj
        )
        assert res["all_valid"] is True, (ok_steps, exp, subj, res)

    # Finding 2 negative checks: unitless arithmetic & explicit conflicting-unit literals still fail
    for bad_steps, exp, subj in [
        ("m = 4.4 kg\nm1 = 1 g\n4.4 g * 2", "8.8 g", "j_chem"),
        ("m = 4.4 kg\nm1 = 1 g\n4.4 * 2 = 8.8 g", "8.8 g", "j_chem"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="mismatched literal", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    # Finding 3: _mask_numeric_unit_tokens handles scientific notation & compound exponent+divisor chains
    assert _mask_numeric_unit_tokens("4.4e0 m * 2") == "4.4e0 * 2"
    assert _mask_numeric_unit_tokens("1e3 m * 2") == "1e3 * 2"
    assert _mask_numeric_unit_tokens("4.4 m^2/s * 2") == "4.4 * 2"
    assert _mask_numeric_unit_tokens("4.4 m²/s * 2") == "4.4 * 2"
    assert _mask_numeric_unit_tokens(".5e-2 m/s^2 * 2") == ".5e-2 * 2"
    assert _mask_numeric_unit_tokens("4. kW·h + 1") == "4. + 1"
    assert _mask_numeric_unit_tokens("m + m1 = 3 kg") == "m + m1 = 3"
    assert _mask_numeric_unit_tokens("x = 2e3\ny = x * 2") == "x = 2e3\ny = x * 2"

    for bad_steps, exp, subj in [
        ("m = 8.8 km\n4.4e0 m * 2", "8.8 m", "j_phys"),
        ("m = 4.4 km\nm1 = 1 km\n4.4e0 m * 2", "8.8 m", "j_phys"),
        ("m = 1000 km\n1e3 m * 2", "2000 m", "j_phys"),
        ("m = 1000 km\nm1 = 1 km\n1e3 m * 2", "2000 m", "j_phys"),
        ("s = 8.8 cm^2/s\n4.4 m^2/s * 2", "8.8 m^2/s", "j_phys"),
        ("s = 4.4 cm^2/s\ns1 = 1 cm^2/s\n4.4 m^2/s * 2", "8.8 m^2/s", "j_phys"),
        ("s = 8.8 m^2/min\n4.4 m^2/s * 2", "8.8 m^2/s", "j_phys"),
        ("s = 4.4 m^2/min\ns1 = 1 m^2/min\n4.4 m^2/s * 2", "8.8 m^2/s", "j_phys"),
        ("s = 8.8 cm²/s\n4.4 m²/s * 2", "8.8 m²/s", "j_phys"),
        ("s = 4.4 cm²/s\ns1 = 1 cm²/s\n4.4 m²/s * 2", "8.8 m²/s", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="sci/compound masking", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    # Genuine variable references & pure algebraic scientific notation remain valid
    assert diagnose_ink_lasso_handwriting(
        "m = 1000 g\nm1 = 2000 g\nm + m1 = 3 kg",
        expected_answer="3 kg",
        question="mass sum",
        subject_id="j_chem",
    )["all_valid"] is True
    assert diagnose_ink_lasso_handwriting(
        "A = 2 A\nV = 5 V\nW = A * V = 10 W",
        expected_answer="W = 10 W",
        question="power",
        subject_id="",
    )["all_valid"] is True
    assert diagnose_ink_lasso_handwriting(
        "x = 2e3\nz = x * 2",
        expected_answer="4000",
        question="sci algebra",
        subject_id="",
    )["all_valid"] is True


def test_iter10_var_unit_eq_unitless_trailing_arith_and_masking() -> None:
    # Bug 1: known-variable unit-converting equations bypass Section 1 unit-stripping
    for ok_steps, exp, subj in [
        ("m1 = 500 g\nm1 * 2 = 1 kg", "1 kg", "j_phys"),
        ("m1 = 500 g\nm1 * 2 = 1000 g", "1000 g", "j_phys"),
        ("m = 500 g\n2 * m = 1 kg", "1 kg", "j_phys"),
        ("v = 10 m/s\nv * 2 = 72 km/h", "72 km/h", "j_phys"),
        ("m1 = 500 g\nm1 * 2 = 1 kg", "1 kg", ""),
        ("m = 2 m\n0 = m", "0", ""),
        ("m = 2 m\n0 = m", "0", "j_math"),
        ("2 * x = 10 m\nx = 5 m", "5 m", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            ok_steps, expected_answer=exp, question="unit var eq", subject_id=subj
        )
        assert res["all_valid"] is True, (ok_steps, exp, subj, res)

    for bad_steps, exp, subj in [
        ("m1 = 500 g\nm1 * 2 = 2 kg", "1 kg", "j_phys"),
        ("m1 = 500 g\nm1 * 2 = 1000", "1000 g", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="bad unit var eq", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    # Bug 2: unitless-vs-unit equality rejected in Section 2b
    for bad_steps, exp, subj in [
        ("4.4 * 2 = 8.8 g", "8.8 g", "j_chem"),
        ("m = 2.2 kg\n4.4 * 2 = 8.8 g", "8.8 g", "j_chem"),
        ("m1 = 2.2 kg\nm2 = 1 kg\n4.4 * 2 = 8.8 g", "8.8 g", "j_chem"),
        ("m = 2.2 kg\nm1 = 4.4 * 2 = 8.8 g", "8.8 g", "j_chem"),
        ("0.5 = 50%", "50%", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="unitless vs unit", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    # Bug 3: per-step collision checks in 2b/2c not bypassed by trailing unlabelled steps
    for bad_steps, exp, subj in [
        ("m = 4.4 kg\n4.4 g * 2 = 8.8 g\n8.8 g", "8.8 g", "j_chem"),
        ("m = 4.4 kg\n4.4 * 2 = 8.8 g\n8.8 g", "8.8 g", "j_chem"),
        ("m1 = 500 g\nm2 = 2 g\n500 * 2 = 1000 g\n1 kg", "1 kg", "j_phys"),
        ("8.8 g\nm = 4.4 kg\n4.4 g * 2\n8.8 g", "8.8 g", "j_chem"),
        ("8.8 g\nm = 4.4 kg\n4.4 * 2\n8.8 g", "8.8 g", "j_chem"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="trailing collision", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    for ok_steps, exp, subj in [
        ("m1 = 500 g\n500 g * 2\n1000 g", "1 kg", "j_phys"),
        ("m1 = 500 g\n500 g * 2 = 1000 g\n1 kg", "1 kg", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            ok_steps, expected_answer=exp, question="valid multi-step conversion", subject_id=subj
        )
        assert res["all_valid"] is True, (ok_steps, exp, subj, res)

    # Bug 4: no-space binary `/` and `-` recognized as arithmetic without misclassifying unit ratios
    for ok_steps, exp, subj in [
        ("m1 = 500 g\n2000 g/2", "1 kg", "j_phys"),
        ("m1 = 500 g\n1500 g-500 g", "1 kg", "j_phys"),
        ("m1 = 500 g\n1000 g/2-100 g", "400 g", "j_phys"),
        ("v = 36 km/h\n10 m/s", "10 m/s", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            ok_steps, expected_answer=exp, question="no-space arith", subject_id=subj
        )
        assert res["all_valid"] is True, (ok_steps, exp, subj, res)

    assert diagnose_ink_lasso_handwriting(
        "m = 8.8 km\n4.4 m/s", expected_answer="8.8 m", question="unit ratio", subject_id="j_phys"
    )["all_valid"] is False

    # Bug 5: Unicode negative/multi-char superscripts & zero-space compound unit masking
    assert _mask_numeric_unit_tokens("4.4 m·s⁻² * 2") == "4.4 * 2"
    assert _mask_numeric_unit_tokens("4.4 m/s⁻¹ * 2") == "4.4 * 2"
    assert _mask_numeric_unit_tokens("4.4m^2/s * 2") == "4.4 * 2"
    assert _mask_numeric_unit_tokens("4.4kg * 2") == "4.4 * 2"
    assert _mask_numeric_unit_tokens("4.4x * 2") == "4.4x * 2"
    assert _mask_numeric_unit_tokens("5g - 2g") == "5g - 2g"

    assert diagnose_ink_lasso_handwriting(
        "s = 4.4 cm^2/s\ns1 = 1 m^2/s\n4.4m^2/s * 2",
        expected_answer="8.8 m^2/s",
        question="compound unit no-space",
        subject_id="j_phys",
    )["all_valid"] is False
    assert diagnose_ink_lasso_handwriting(
        "s = 4.4 cm·s⁻²\ns1 = 1 m·s⁻²\n4.4 m·s⁻² * 2",
        expected_answer="8.8 m/s^2",
        question="unicode neg superscript",
        subject_id="j_phys",
    )["all_valid"] is False


@pytest.mark.asyncio
async def test_iter11_no_rubber_stamp_unparsed_steps_and_unitless_to_unit() -> None:
    from deeptutor.services.practice.stem_verifiers.biology import verify_biology_steps
    from deeptutor.services.practice.stem_verifiers.chemistry import verify_chemistry_steps
    from deeptutor.services.practice.stem_verifiers.physics import verify_physics_steps

    # 1. Chained equality with unparseable trailing link MUST NOT be rubber-stamped valid
    chained = "1. (x + 1)^2 = x^2 + 2x + 1 = some unparseable gibberish ???"
    for sid in ("", "j_math", "h_math"):
        ink = diagnose_ink_lasso_handwriting(
            chained,
            expected_answer="x^2 + 2x + 1",
            question="展开 (x+1)^2",
            subject_id=sid,
        )
        assert ink["all_valid"] is False, (sid, ink)
        assert dispatch_stem_steps([chained], expected_answer="x^2 + 2x + 1", subject_id=sid) is None

    # 2. Pure gibberish & mixed valid+gibberish MUST return all_valid=False across all 7 STEM plugins + "" / "j_math"
    gibberish = "some unparseable gibberish ???"
    for sid in ("", "j_math", "h_math", "j_phys", "j_chem", "h_bio", "u_calc", "u_prob", "u_linalg"):
        ink = diagnose_ink_lasso_handwriting(
            gibberish,
            expected_answer="x",
            question="check",
            subject_id=sid,
        )
        assert ink["all_valid"] is False, (sid, ink)
        assert ink["step_audit"]["verification_tier"] == "heuristic", (sid, ink)
        assert ink["step_audit"]["steps"][0]["status"] == "unverified", (sid, ink)

        vds = await verify_derivation_steps(
            gibberish,
            expected_answer="x",
            question="check",
            subject_id=sid,
            allow_llm=False,
        )
        assert vds["all_valid"] is False, (sid, vds)
        assert dispatch_stem_steps([gibberish], expected_answer="x", subject_id=sid) is None

    # Direct verify_*_steps negative non-rubber-stamp checks (including partial valid + gibberish)
    assert verify_math_school_steps([gibberish], expected_answer="x", subject_id="h_math") is None
    assert verify_physics_steps([gibberish], expected_answer="x", subject_id="j_phys") is None
    assert verify_chemistry_steps([gibberish], expected_answer="x", subject_id="j_chem") is None
    assert verify_chemistry_steps(["2H2 + O2 = 2H2O", gibberish], subject_id="j_chem") is None
    assert verify_biology_steps([gibberish], expected_answer="x", subject_id="h_bio") is None
    assert verify_univ_steps([gibberish], expected_answer="x", subject_id="u_calc") is None
    assert verify_univ_steps(["u = x + 1", "du = dx", gibberish], subject_id="u_calc") is None
    assert verify_univ_steps([gibberish], expected_answer="x", subject_id="u_prob") is None
    assert verify_univ_steps([gibberish], expected_answer="x", subject_id="u_linalg") is None
    assert verify_univ_steps([f"(AB)^{{-1}} = {gibberish}"], subject_id="u_linalg") is None

    # 3. Genuine positive verifications & trap detections preserved
    ok_du = verify_univ_steps(
        ["u = x + 1", "du = dx"],
        question=r"\int \cos(x+1) dx",
        subject_id="u_calc",
        checker="check_du_scaling",
    )
    assert ok_du is not None and ok_du["all_valid"] is True

    bad_du = verify_univ_steps(
        ["u = 2x", "du = dx"],
        question=r"\int \cos(2x) dx",
        subject_id="u_calc",
        checker="check_du_scaling",
    )
    assert bad_du is not None and bad_du["all_valid"] is False
    assert bad_du["misconception_code"] == "coefficient_dropped"

    log_bad = verify_math_school_steps(
        [r"\ln((x-1)^2) = 0", "x = 1"],
        subject_id="h_math",
        checker="check_log_domain",
    )
    assert log_bad is not None and log_bad["all_valid"] is False
    assert log_bad["misconception_code"] == "hm_log_arg_domain_drop"

    chem_sub = dispatch_stem_answer("CO", "Co", subject_id="j_chem")
    assert chem_sub is not None and chem_sub.passed is False
    assert chem_sub.misconception_code == "jc_formula_subscript_mix"

    phys_sum = diagnose_ink_lasso_handwriting(
        "500 g + 500 g", expected_answer="1 kg", question="sum mass", subject_id="j_phys"
    )
    assert phys_sum["all_valid"] is True and phys_sum["verification_tier"] == "stem_physics"
    chem_sum = diagnose_ink_lasso_handwriting(
        "100 g + 900 g", expected_answer="1 kg", question="sum mass", subject_id="j_chem"
    )
    assert chem_sum["all_valid"] is True and chem_sum["verification_tier"] == "stem_chemistry"

    # 4. Section 2c unlabelled unitless-to-unit transition rejected
    for bad_steps, exp, subj in [
        ("4.4 * 2\n8.8 g", "8.8 g", "j_chem"),
        ("m = 2.2 kg\n4.4 * 2\n8.8 g", "8.8 g", "j_chem"),
        ("n = 0.2 mol\n4.4 * 2\n8.8 g", "8.8 g", "j_chem"),
        ("4.4 * 2\n8.8 g", "8.8 g", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            bad_steps, expected_answer=exp, question="unitless to unit", subject_id=subj
        )
        assert res["all_valid"] is False, (bad_steps, exp, subj, res)

    for ok_steps, exp, subj in [
        ("n = 0.2 mol\nm = 0.2 * 44 = 8.8 g", "8.8 g", "j_chem"),
        ("m1 = 500 g\n500 g * 2\n1000 g", "1 kg", "j_phys"),
    ]:
        res = diagnose_ink_lasso_handwriting(
            ok_steps, expected_answer=exp, question="labelled or unit-preserving", subject_id=subj
        )
        assert res["all_valid"] is True, (ok_steps, exp, subj, res)


def test_iter12_cold_start_anti_dos_no_sympy_import() -> None:
    """Cold Python subprocess must reject symbolic blowup in < 500ms without importing sympy."""
    probe = (
        "import json, sys, time; "
        "from deeptutor.services.practice.math_verifier import check_symbolic_equivalence; "
        "t0 = time.perf_counter(); "
        "r1 = check_symbolic_equivalence('(x+y+z+a+b)^{15}', '0'); "
        "ms1 = (time.perf_counter() - t0) * 1000.0; "
        "t1 = time.perf_counter(); "
        "r2 = check_symbolic_equivalence('((a+b+c)^{15})*((d+e+f)^{7})', '0'); "
        "ms2 = (time.perf_counter() - t1) * 1000.0; "
        "print(json.dumps({'r1': r1, 'ms1': ms1, 'r2': r2, 'ms2': ms2, 'sympy': 'sympy' in sys.modules}))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["r1"] == [None, ""]
    assert payload["r2"] == [None, ""]
    assert payload["sympy"] is False
    assert payload["ms1"] < 500.0
    assert payload["ms2"] < 500.0


@pytest.mark.asyncio
async def test_iter12_univ_stem_latex_det_chinese_assignment_and_chained_scalar() -> None:
    from deeptutor.services.practice.stem_verifiers.univ_stem import _tokenize_noncomm_matrix

    assert _tokenize_noncomm_matrix(r"\det(A)") == [
        ("FUNC", "det"),
        ("LPAREN", "("),
        ("MAT", "A"),
        ("RPAREN", ")"),
    ]
    assert _tokenize_noncomm_matrix(r"\tr(A)") == [
        ("FUNC", "tr"),
        ("LPAREN", "("),
        ("MAT", "A"),
        ("RPAREN", ")"),
    ]
    assert _tokenize_noncomm_matrix(r"\adj(A)") == [
        ("FUNC", "adj"),
        ("LPAREN", "("),
        ("MAT", "A"),
        ("RPAREN", ")"),
    ]
    assert _tokenize_noncomm_matrix(r"\inv(A)") == [
        ("FUNC", "inv"),
        ("LPAREN", "("),
        ("MAT", "A"),
        ("RPAREN", ")"),
    ]

    det_res = await verify_derivation_steps(
        "A = \\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}\n\\det(A) = -2",
        expected_answer="-2",
        subject_id="u_linalg",
        allow_llm=False,
    )
    assert det_res["all_valid"] is True
    assert det_res["earliest_error_step"] is None
    assert det_res["verification_tier"] == "stem_univ_linalg"

    chained_res = await verify_derivation_steps(
        "1. 设 A = \\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}\n2. \\det(A) = 1\\times 4 - 2\\times 3 = -2",
        expected_answer="-2",
        subject_id="u_linalg",
        allow_llm=False,
    )
    assert chained_res["all_valid"] is True
    assert chained_res["earliest_error_step"] is None
    assert chained_res["verification_tier"] == "stem_univ_linalg"

    # Direct verify_univ_steps with unstripped numbering and Chinese assignment verbs
    direct_ok = verify_univ_steps(
        [
            "1. 设 A = \\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}",
            "2. \\det(A) = 1\\times 4 - 2\\times 3 = -2",
        ],
        subject_id="u_linalg",
    )
    assert direct_ok is not None and direct_ok["all_valid"] is True

    direct_bad_final = verify_univ_steps(
        [
            "1. 令 A = \\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}",
            "2. \\det(A) = 1\\times 4 - 2\\times 3 = 2",
        ],
        subject_id="u_linalg",
    )
    assert direct_bad_final is not None
    assert direct_bad_final["all_valid"] is False
    assert direct_bad_final["earliest_error_step"] == 2
    assert direct_bad_final["verification_tier"] == "stem_univ_linalg"

    direct_bad_first = await verify_derivation_steps(
        "1. 设 A = \\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}\n2. \\det(A) = 1\\times 4 + 2\\times 3 = 10",
        expected_answer="-2",
        subject_id="u_linalg",
        allow_llm=False,
    )
    assert direct_bad_first["all_valid"] is False
    assert direct_bad_first["earliest_error_step"] == 2
    assert direct_bad_first["verification_tier"] == "stem_univ_linalg"


@pytest.mark.asyncio
async def test_iter13_univ_stem_operatorname_trace_and_verify_derivation_steps() -> None:
    from deeptutor.services.practice.stem_verifiers.univ_stem import _tokenize_noncomm_matrix

    assert _tokenize_noncomm_matrix(r"\operatorname{tr}(B)") == [
        ("FUNC", "tr"),
        ("LPAREN", "("),
        ("MAT", "B"),
        ("RPAREN", ")"),
    ]
    assert _tokenize_noncomm_matrix(r"\operatorname{det}(A)") == [
        ("FUNC", "det"),
        ("LPAREN", "("),
        ("MAT", "A"),
        ("RPAREN", ")"),
    ]
    assert _tokenize_noncomm_matrix(r"\operatorname{adj}(A)") == [
        ("FUNC", "adj"),
        ("LPAREN", "("),
        ("MAT", "A"),
        ("RPAREN", ")"),
    ]
    assert _tokenize_noncomm_matrix(r"\operatorname{inv}(A)") == [
        ("FUNC", "inv"),
        ("LPAREN", "("),
        ("MAT", "A"),
        ("RPAREN", ")"),
    ]
    assert _tokenize_noncomm_matrix(r"\mathrm{tr}(B)") == [
        ("FUNC", "tr"),
        ("LPAREN", "("),
        ("MAT", "B"),
        ("RPAREN", ")"),
    ]

    # End-to-end verify_derivation_steps runs expand_macros() which expands \tr -> \operatorname{tr}
    tr_ok = await verify_derivation_steps(
        "令 B = \\begin{pmatrix} 2 & 0 \\\\ 0 & 3 \\end{pmatrix}\n\\tr(B) = 5",
        expected_answer="5",
        subject_id="u_linalg",
        allow_llm=False,
    )
    assert tr_ok["all_valid"] is True
    assert tr_ok["earliest_error_step"] is None
    assert tr_ok["verification_tier"] == "stem_univ_linalg"

    tr_bad = await verify_derivation_steps(
        "令 B = \\begin{pmatrix} 2 & 0 \\\\ 0 & 3 \\end{pmatrix}\n\\tr(B) = 99",
        expected_answer="5",
        subject_id="u_linalg",
        allow_llm=False,
    )
    assert tr_bad["all_valid"] is False
    assert tr_bad["earliest_error_step"] == 2
    assert tr_bad["verification_tier"] == "stem_univ_linalg"

    op_det_bad = await verify_derivation_steps(
        "设 A = \\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}\n\\operatorname{det}(A) = 2",
        expected_answer="-2",
        subject_id="u_linalg",
        allow_llm=False,
    )
    assert op_det_bad["all_valid"] is False
    assert op_det_bad["earliest_error_step"] == 2
    assert op_det_bad["verification_tier"] == "stem_univ_linalg"
    assert op_det_bad["misconception_code"] == "ul_det_perm_inv_sign"


def test_iter13_taxonomy_explicit_subject_not_overridden_by_title(tmp_path) -> None:
    import sqlite3

    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.practice.taxonomy import resolve_entry_taxonomy_in_conn
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "tax_explicit.sqlite3"
    SQLiteSessionStore(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        initialize_practice(conn)
        gb, subj, mod, src, _ = resolve_entry_taxonomy_in_conn(
            conn,
            {
                "subject_id": "j_chem",
                "knowledge_point_id": "j_chem.elem.symbols",
                "material_title": "初中数学综合练习",
            },
        )
        assert (gb, subj, src) == ("junior_high", "j_chem", "explicit_subject")
        assert mod == ""
