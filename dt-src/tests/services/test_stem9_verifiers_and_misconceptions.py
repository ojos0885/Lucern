"""Unit tests for 10-subject 0-token STEM verifiers, 470 misconceptions, tutor_guard, and rubric_and_staging."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from deeptutor.learning.atlas import get_atlas_registry
from deeptutor.services.practice.closed_loop_engine import rubric_and_staging
from deeptutor.services.practice.grading import (
    evaluate_deterministic_quiz_grade,
    grade_deterministic,
)
from deeptutor.services.practice.math_verifier import (
    build_stem_accuracy_guardrail,
    check_symbolic_equivalence,
    latex_to_python_expr,
)
from deeptutor.services.practice.misconceptions import (
    _STEM_ONLY_MISCONCEPTION_CODES,
    MISCONCEPTION_TAXONOMY,
    UNIVERSAL_MISCONCEPTION_CODES,
    get_stem_misconception_codes,
    infer_distractor_misconception,
)
from deeptutor.services.practice.stem_verifiers import (
    CHECKER_TO_PLUGIN,
    check_domain_equivalence,
    dispatch_stem_answer,
    dispatch_stem_steps,
    normalize_checker_name,
    normalize_colloquial_math,
    solve_offline_reference,
)
from deeptutor.services.practice.stem_verifiers.biology import (
    solve_hardy_weinberg_carrier,
    solve_punnett_fractions,
    solve_selfing_vs_random,
    transcribe_dna_to_mrna,
    translate_mrna,
)
from deeptutor.services.practice.stem_verifiers.chemistry import (
    balance_chemical_equation,
    parse_chemical_equation,
    parse_species,
    verify_chemical_equation,
)
from deeptutor.services.practice.step_verifier import verify_derivation_steps
from deeptutor.services.practice.tutor_guard import (
    _offline_sympy_reference_solution,
    detect_runtime_answer_leakage,
)


def test_100_stem_misconception_taxonomy_and_atlas_mapping() -> None:
    from collections import Counter
    import re

    stem_codes = get_stem_misconception_codes()
    assert len(stem_codes) >= 400
    assert len(MISCONCEPTION_TAXONOMY) >= 470
    assert len(_STEM_ONLY_MISCONCEPTION_CODES) == len(stem_codes)
    assert set(stem_codes) == _STEM_ONLY_MISCONCEPTION_CODES
    assert len(UNIVERSAL_MISCONCEPTION_CODES) >= 30

    reg = get_atlas_registry()
    subject_counts: Counter[str] = Counter()
    unique_checkers: set[str] = set()
    v2_id_re = re.compile(r"^[a-z_]+\.u\d{2}\.t\d{2}\.s\d+$")
    for code in stem_codes:
        assert len(code) <= 40
        assert code.isascii()
        meta = MISCONCEPTION_TAXONOMY[code]
        assert meta["track"] == "stem"
        prereq_id = meta.get("prerequisite_atlas_id")
        if code in UNIVERSAL_MISCONCEPTION_CODES or meta.get("universal"):
            if prereq_id:
                if reg.get_kc_or_none(prereq_id) is not None:
                    assert reg.get_kc(prereq_id).subject_id == meta["subject_id"]
                else:
                    assert v2_id_re.fullmatch(prereq_id) and prereq_id.startswith(f"{meta['subject_id']}.")
        else:
            assert prereq_id, f"Non-universal code {code} missing prerequisite_atlas_id"
            if reg.get_kc_or_none(prereq_id) is not None:
                assert reg.get_kc(prereq_id).subject_id == meta["subject_id"]
            else:
                assert v2_id_re.fullmatch(prereq_id) and prereq_id.startswith(f"{meta['subject_id']}.")
        assert meta["tag_zh"] and meta["tag_en"]
        assert meta["reason_zh"] and meta["reason_en"]
        assert meta["bridge_zh"] and meta["bridge_en"]
        assert meta["checker"]
        prefix, bare = normalize_checker_name(meta["checker"])
        assert bare in CHECKER_TO_PLUGIN, f"Checker {meta['checker']} missing from CHECKER_TO_PLUGIN"
        if prefix:
            assert prefix in {"chemistry", "physics", "math_school", "biology", "univ_stem", "u_linalg", "u_prob", "u_calc"}
        unique_checkers.add(bare)
        if meta["subject_id"] != "universal":
            subject_counts[meta["subject_id"]] += 1

    assert len(subject_counts) == 10
    assert "j_chem" in subject_counts
    assert len(unique_checkers) >= 276
    for subj_id, cnt in subject_counts.items():
        assert cnt >= 20, f"Subject {subj_id} has only {cnt} STEM misconception codes"

    # Non-STEM isolation invariant
    non_stem = infer_distractor_misconception(
        question="逻辑判断：下列哪项如果为真，最能削弱上述论证？",
        correct_text="存在反向样本",
        wrong_text="样本量更大",
        language="zh",
    )
    assert non_stem["code"] not in _STEM_ONLY_MISCONCEPTION_CODES


def test_colloquial_normalizer_patterns() -> None:
    assert normalize_colloquial_math("三分之二") == ("2/3", True)
    assert normalize_colloquial_math("负二分之一") == ("-1/2", True)
    assert normalize_colloquial_math("x的平方") == ("x^2", True)
    assert normalize_colloquial_math("根号下x减1") == ("sqrt(x-1)", True)
    assert normalize_colloquial_math("绝对值x-2") == ("abs(x-2)", True)
    assert normalize_colloquial_math("3撇到5撇") == ("3'->5'", True)


def test_school_math_and_physics_verifiers() -> None:
    # School math: sets/intervals/factoring/extraneous roots
    assert grade_deterministic("(1, +∞)", "(1, +∞)", subject_id="h_math").correct is True
    bad_iv = grade_deterministic("(1, +∞)", "[1, +∞)", question="求 ln(x-1) 定义域", subject_id="h_math")
    assert bad_iv.correct is False
    assert bad_iv.details["misconception_code"] == "hm_log_arg_domain_drop"

    r_eq = dispatch_stem_steps(
        ["1/(x-2) = 1", "x = 2"],
        question="解分式方程 1/(x-2) = 1",
        subject_id="j_math",
    )
    assert r_eq is not None and r_eq["misconception_code"] == "jm_rational_eq_extraneous"

    # Physics: 7D SI conversions + parallel resistor trap + brake stop time
    assert grade_deterministic("10 m/s", "36 km/h", subject_id="j_phys").correct is True
    assert grade_deterministic("1000 kg/m^3", "1 g/cm^3", subject_id="j_phys").correct is True
    assert grade_deterministic("3600000 J", "1 kWh", subject_id="j_phys").correct is True

    bad_v = grade_deterministic("10 m/s", "36 m/s", subject_id="j_phys")
    assert bad_v.correct is False
    assert bad_v.details["misconception_code"] == "jp_speed_unit_unconverted"

    bad_r = dispatch_stem_answer("2 Ω", "9 Ω", question="6Ω与3Ω电阻并联，求总电阻", subject_id="j_phys", checker="check_series_parallel_r")
    assert bad_r is not None and bad_r.passed is False
    assert bad_r.misconception_code == "jp_parallel_r_sum_trap"

    brake = dispatch_stem_steps(
        ["t = 6 s", "x = 20*6 - 0.5*4*36"],
        question="刹车初速度 v_0 = 20 m/s，加速度 a = -4 m/s^2，求 6s 内位移",
        subject_id="h_phys",
    )
    assert brake is not None and brake["misconception_code"] == "hp_brake_stop_overshoot"


def test_chemistry_nullspace_balancer_and_traps() -> None:
    parsed = parse_chemical_equation("Fe2(SO4)3 + NaOH = Fe(OH)3 + Na2SO4")
    assert parsed is not None
    coeffs = balance_chemical_equation(parsed[0], parsed[1])
    assert coeffs == [1, 6, 2, 3]

    # Non-coprime scaling rejected
    non_min = dispatch_stem_answer("2H2 + O2 = 2H2O", "4H2 + 2O2 = 4H2O", subject_id="h_chem")
    assert non_min is not None and non_min.passed is False
    assert non_min.misconception_code == "hc_atom_not_balanced"

    # Valid balanced equation accepted
    ok_eq = grade_deterministic("2H2 + O2 = 2H2O", "2 H2 + O2 -> 2 H2O", subject_id="h_chem")
    assert ok_eq.correct is True

    # Charge imbalance
    bad_chg = dispatch_stem_answer(
        "2Fe3+ + Cu = 2Fe2+ + Cu2+",
        "Fe3+ + Cu = Fe2+ + Cu2+",
        subject_id="h_chem",
    )
    assert bad_chg is not None and bad_chg.passed is False
    assert bad_chg.misconception_code in ("hc_atom_not_balanced", "hc_charge_not_balanced")

    # 22.4 L/mol non-gas trap
    stp_trap = dispatch_stem_answer(
        "远大于 1 mol",
        "1 mol",
        question="标准状况下 22.4 L H2O 的物质的量是多少？",
        subject_id="h_chem",
        checker="check_stp_224_trap",
    )
    assert stp_trap is not None and stp_trap.passed is False
    assert stp_trap.misconception_code == "hc_stp_224_non_gas"


def test_biology_pure_fraction_punnett_and_central_dogma() -> None:
    dist = solve_punnett_fractions("Aa", "Aa", lethal_genotypes={"AA"})
    assert dist == {"Aa": Fraction(2, 3), "aa": Fraction(1, 3)}

    self_d, rand_d = solve_selfing_vs_random({"AA": Fraction(1, 3), "Aa": Fraction(2, 3)})
    assert self_d["aa"] == Fraction(1, 6)
    assert rand_d["aa"] == Fraction(1, 9)

    assert solve_hardy_weinberg_carrier(Fraction(1, 10)) == Fraction(2, 11)
    assert transcribe_dna_to_mrna("TACGGA") == "AUGCCU"
    assert translate_mrna("AUGCCUUAA") == ["Met", "Pro"]

    # Antiparallel & T/U detection
    tu_err = dispatch_stem_answer("5'-AUGCCU-3'", "5'-ATGCCT-3'", subject_id="h_bio")
    assert tu_err is not None and tu_err.passed is False and tu_err.misconception_code == "hb_dna_base_pair_swap"

    dir_err = dispatch_stem_answer("5'-AUGCCU-3'", "3'-AUGCCU-5'", subject_id="h_bio")
    assert dir_err is not None and dir_err.passed is False and dir_err.misconception_code == "hb_strand_dir_unreversed"

    assert grade_deterministic("2/3", "4/6", subject_id="h_bio").correct is True


def test_university_stem_arbitrary_matrix_and_noncommutativity() -> None:
    # 3x4 rectangular matrix equivalence
    m_exp = "[[1, 2, 3, 4], [0, 1, 2, 3], [0, 0, 1, 2]]"
    m_latex = r"\begin{bmatrix} 1 & 2 & 3 & 4 \\ 0 & 1 & 2 & 3 \\ 0 & 0 & 1 & 2 \end{bmatrix}"
    assert grade_deterministic(m_exp, m_latex, subject_id="u_linalg").correct is True

    # Non-commutativity `(AB)^-1 = B^-1 A^-1` vs `A^-1 B^-1`
    assert dispatch_stem_answer("(AB)^{-1}", "B^{-1}A^{-1}", subject_id="u_linalg").passed is True
    bad_inv = dispatch_stem_answer("B^{-1}A^{-1}", "A^{-1}B^{-1}", subject_id="u_linalg")
    assert bad_inv is not None and bad_inv.passed is False
    assert bad_inv.misconception_code == "ul_inv_trans_order_keep"

    # Improper integral interior singularity step check
    imp_res = dispatch_stem_steps(
        ["F(x) = -1/x", "I = (-1/1) - (-1/(-1)) = -2"],
        question=r"计算反常积分 \int_{-1}^{1} 1/x^2 dx",
        subject_id="u_calc",
    )
    assert imp_res is not None and imp_res["misconception_code"] == "uc_improper_sing_missed"

    # Prob Var(3X+5) = 9 Var(X) vs 3 Var(X)
    prob_res = dispatch_stem_steps(
        ["Var(3X + 5) = 3 * Var(X)"],
        question="已知 Var(X)=2，求 Var(3X+5)",
        subject_id="u_prob",
    )
    assert prob_res is not None and prob_res["misconception_code"] == "up_var_scale_no_square"


def test_tutor_guard_rhs_case_safety_and_domain_equivalence() -> None:
    # Plain English sentence MUST NOT trigger false-positive Layer 1 spoiler!
    clean_prose = detect_runtime_answer_leakage(
        "The answer is clear if you check the boundary first. What do you get?",
        expected_answer="",
        language="en",
    )
    assert clean_prose["leaked"] is False

    # Chemical formula / genotype / ratio MUST trigger Layer 1 spoiler!
    chem_leak = detect_runtime_answer_leakage(
        "配平后化学方程式为 2H2 + O2 = 2H2O。",
        expected_answer="2H2 + O2 = 2H2O",
        language="zh",
    )
    assert chem_leak["leaked"] is True

    bio_leak = detect_runtime_answer_leakage(
        "因此互补链为 5'-AUGCCU-3'。",
        expected_answer="5'-AUGCCU-3'",
        language="zh",
    )
    assert bio_leak["leaked"] is True

    # Domain equivalence in Layer 2 & offline reference
    assert check_domain_equivalence("10 m/s", "36 km/h") is True
    ref_chem = _offline_sympy_reference_solution("配平 H2 + O2 = H2O", language="zh")
    assert ref_chem["verified"] is True and "2H2" in ref_chem["final_answer"]
    ref_bio = solve_offline_reference("DNA 模板链 3'-TACGGA-5' 转录 mRNA", language="zh")
    assert ref_bio["verified"] is True and ref_bio["final_answer"] == "5'-AUGCCU-3'"

    # Guardrail cues include phys/chem/bio
    assert build_stem_accuracy_guardrail("用化学方程式配平法分析氧化还原", "zh") != ""
    assert build_stem_accuracy_guardrail("求杂交子代基因型比例", "zh") != ""

    # Quiz grading domain dispatch
    q_grade = evaluate_deterministic_quiz_grade(
        question_type="fill_in_blank",
        options=None,
        correct_answer="10 m/s",
        user_answer="36 km/h",
        subject_id="j_phys",
    )
    assert q_grade is not None and q_grade["verdict"] == "correct"


@pytest.mark.asyncio
async def test_rubric_and_staging_blocks_vlm_lenient_hallucination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify VLM `transcribed_steps` MUST pass deterministic `verify_derivation_steps(..., allow_llm=False)`."""
    from deeptutor.services.practice.card_inbox import stage_card_to_inbox
    from deeptutor.services.practice.storage import PracticeStore
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "rubric_det.db"
    session_store = SQLiteSessionStore(db_path=db_path)
    PracticeStore(db_path)
    staged = stage_card_to_inbox(
        db_path,
        question="计算 \\int \\cos(3x) dx",
        correct_answer="sin(3x)/3 + C",
        explanation="令 u=3x，则 du=3dx",
    )
    dec = await session_store.decide_staged_card(staged["draft_id"], "accept")
    entry_id = int(dec["committed_entry_id"])

    async def _lenient_vlm(*_args, **_kwargs):
        return {
            "transcribed_steps": [
                "u = 3x",
                "du = 1 dx",
            ],
            "rubric_items": [
                {"criterion": "代换设定与微分计算", "points": 10.0, "earned": 10.0, "hit": True, "comment": "完美"}
            ],
            "earliest_error_step": None,
            "error_category": "complete",
            "feedback_summary": "全部正确！",
        }

    monkeypatch.setattr(rubric_and_staging, "_call_llm_json", _lenient_vlm)
    res = await rubric_and_staging.grade_subjective_submission(
        db_path,
        entry={
            "id": entry_id,
            "question": "计算 \\int \\cos(3x) dx",
            "correct_answer": "sin(3x)/3 + C",
            "explanation": "令 u=3x，则 du=3dx",
        },
        user_answer="",
        image_base64="data:image/png;base64,iVBORw0KGgo=",
        language="zh",
    )
    assert res["passed"] is False
    assert res["earliest_error_step"] == 2
    assert res["step_verdicts"][0]["status"] == "valid"
    assert res["step_verdicts"][1]["status"] == "error"
    assert "sin(3x)/3" not in res["step_verdicts"][1]["hint"]
    assert "sin(3x)/3" not in res["feedback_summary"]

    # Also verify step_verifier directly supports subject_id dispatch
    sv = await verify_derivation_steps(
        "1. 1/(x-2) = 1\n2. x = 2",
        question="解方程 1/(x-2) = 1",
        subject_id="j_math",
        allow_llm=False,
    )
    assert sv["all_valid"] is False
    assert sv["detected_misconception"]["code"] == "jm_rational_eq_extraneous"
    assert res["score_ratio"] < 0.85
    assert res["score_earned"] < res["score_max"]


def test_regression_polyatomic_ions_genotypes_log_domain_and_bio_checker() -> None:
    # 1. Chemistry uncareted polyatomic ions preserve trailing subscripts
    assert parse_species("MnO4-") == (1, "MnO4^1-", {"Mn": 1, "O": 4}, -1)
    assert parse_species("NO3-") == (1, "NO3^1-", {"N": 1, "O": 3}, -1)
    assert parse_species("NH4+") == (1, "NH4^1+", {"N": 1, "H": 4}, 1)
    assert parse_species("ClO4-") == (1, "ClO4^1-", {"Cl": 1, "O": 4}, -1)
    assert parse_species("SO42-") == (1, "SO4^2-", {"S": 1, "O": 4}, -2)
    assert parse_species("Cr2O72-") == (1, "Cr2O7^2-", {"Cr": 2, "O": 7}, -2)
    nh4_eq = verify_chemical_equation("NH4+ + OH- = NH3 + H2O", "NH4+ + OH- = NH3 + H2O")
    assert nh4_eq is not None and nh4_eq.passed is True
    redox_eq = verify_chemical_equation(
        "MnO4- + 5Fe2+ + 8H+ = Mn2+ + 5Fe3+ + 4H2O",
        "MnO4- + 5Fe2+ + 8H+ = Mn2+ + 5Fe3+ + 4H2O",
    )
    assert redox_eq is not None and redox_eq.passed is True

    # 2. TutorGuard detects Aa/aa/AA genotypes while ignoring English articles "a" / "an"
    assert (
        detect_runtime_answer_leakage(
            "根据遗传规律，该亲本基因型为 Aa。",
            expected_answer="Aa",
            language="zh",
        )["leaked"]
        is True
    )
    assert (
        detect_runtime_answer_leakage(
            "根据遗传规律，该亲本基因型为 aa。",
            expected_answer="aa",
            language="zh",
        )["leaked"]
        is True
    )
    assert (
        detect_runtime_answer_leakage(
            "The answer is a quadratic expression.",
            expected_answer="",
            language="en",
        )["leaked"]
        is False
    )
    assert (
        detect_runtime_answer_leakage(
            "The answer is an approximation.",
            expected_answer="",
            language="en",
        )["leaked"]
        is False
    )

    # 3. Math school log-equation step check catches extraneous root x = -3
    log_res = dispatch_stem_steps(
        ["ln(x-2) + ln(x+1) = ln(4)", "(x-2)(x+1) = 4", "x = -3"],
        expected_answer="x = 3",
        question="解对数方程 ln(x-2)+ln(x+1)=ln(4)",
        subject_id="h_math",
    )
    assert log_res is not None
    assert log_res["earliest_error_step"] == 3
    assert log_res["misconception_code"] == "hm_log_arg_domain_drop"

    # 4. Biology check_lethal_renorm takes precedence over "自交" keyword
    bio_lethal = dispatch_stem_answer(
        "2/3",
        "3/4",
        question="Aa 自交，AA 纯合致死，求子代 Aa 的比例",
        subject_id="h_bio",
        checker="check_lethal_renorm",
    )
    assert bio_lethal is not None and bio_lethal.passed is False
    assert bio_lethal.misconception_code == "hb_lethal_not_renorm"


def test_scientific_notation_and_quiz_fallback_guard_regressions() -> None:
    from deeptutor.services.practice.stem_verifiers.math_school import verify_math_school_answer
    from deeptutor.services.practice.stem_verifiers.univ_stem import (
        verify_prob_answer,
        verify_univ_calc_answer,
    )

    # 1. Valid scientific notation must not be split into Euler's `e` implicit multiplication
    assert latex_to_python_expr("1e-5") != "1*e-5"
    assert latex_to_python_expr("1e+3") == "1e+3"
    assert latex_to_python_expr(".5e-2") == ".5e-2"
    assert latex_to_python_expr("2e") == "2*e"
    assert latex_to_python_expr("ae-5") == "a*e-5"

    assert verify_math_school_answer("0.00001", "1e-5").passed is True
    assert verify_univ_calc_answer("0.00001", "1e-5").passed is True
    assert verify_prob_answer("0.00001", "1e-5").passed is True
    assert check_symbolic_equivalence("1e-5", "0.00001")[0] is True
    assert check_symbolic_equivalence(".5e-2", "0.005")[0] is True
    assert check_symbolic_equivalence("1e+3", "1000")[0] is True
    assert grade_deterministic("0.00001", "1e-5").correct is True
    assert grade_deterministic("x + 0.00001", "x + 1e-5").correct is True
    assert grade_deterministic("1e-5, 1", "0.00001, 1").correct is True

    # 2. Euler `e - 5` must NEVER false-pass against scientific `1e-5`
    assert verify_math_school_answer("e - 5", "1e-5").passed is False
    assert check_symbolic_equivalence("e - 5", "1e-5")[0] is False
    assert grade_deterministic("e - 5", "1e-5").correct is False

    # 3. Tiny / huge exponents must never underflow in IEEE float64 to 0.0 against "0"
    assert check_symbolic_equivalence("1e-400", "0")[0] is not True
    assert check_symbolic_equivalence("1e-1001", "0")[0] is not True
    assert check_symbolic_equivalence("1e-6", "0")[0] is False
    assert verify_math_school_answer("0", "1e-400") is None
    assert verify_univ_calc_answer("0", "1e-400") is None
    assert grade_deterministic("0", "1e-400").correct is False
    assert grade_deterministic("x + 0", "x + 1e-400").correct is not True
    assert grade_deterministic("0", "1e-1001").correct is not True

    # 4. Step 5 fallback guard in evaluate_deterministic_quiz_grade
    assert (
        evaluate_deterministic_quiz_grade(
            question_type="numeric",
            options=None,
            correct_answer="12",
            user_answer="1,2",
        )
        is None
    )
    multi_root = evaluate_deterministic_quiz_grade(
        question_type="fill_in_blank",
        options=None,
        correct_answer="x=1, x=2",
        user_answer="2, 1",
    )
    assert multi_root is not None and multi_root["verdict"] == "correct"
    interval_grade = evaluate_deterministic_quiz_grade(
        question_type="fill_in_blank",
        options=None,
        correct_answer="(1, 2)",
        user_answer="(1, 2)",
        subject_id="h_math",
    )
    assert interval_grade is not None and interval_grade["verdict"] == "correct"
    # Fallback still catches wrong interval with explicit STEM subject_id
    interval_bad = evaluate_deterministic_quiz_grade(
        question_type="fill_in_blank",
        options=None,
        correct_answer="(1, 2)",
        user_answer="[1, 2)",
        subject_id="h_math",
    )
    assert interval_bad is not None and interval_bad["verdict"] == "incorrect"
