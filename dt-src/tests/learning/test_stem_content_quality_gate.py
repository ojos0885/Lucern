"""Tests for v2 validator invariants (5% ceiling, EN fields, monotonicity, 0 non-C->C) and staged QG-1..6."""

from __future__ import annotations

from fractions import Fraction
import json
import math
from pathlib import Path
import time

import pytest

from deeptutor.learning.atlas.diagnostic_templates import (
    DiagnosticItem,
    render_diagnostic_item,
)
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.atlas.quality_gate import (
    FAST_MODE_TIME_BUDGET_S,
    run_quality_gate,
)
from deeptutor.learning.atlas.validator import (
    MAX_MISCONCEPTION_REUSE,
    UNIVERSAL_MISCONCEPTION_CODES,
    get_universal_misconception_codes,
    misconception_reuse_ceiling,
    normalize_hs_term,
    validate_atlas,
    validate_misconception_metadata,
    validate_v2_atlas,
)
from deeptutor.learning.models import ProblemStepSpec, StepHintLevel, StepScaffoldProblemSpec
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY


def _write_v2_bundle(
    v2_dir: Path,
    *,
    subject_id: str,
    discipline_family: str,
    grade_band: str,
    units: list[dict],
    sub_kcs: list[dict],
) -> None:
    sdir = v2_dir / subject_id
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "curriculum_plan.json").write_text(
        json.dumps(
            {
                "schema_version": "curriculum_plan_v1",
                "subject_id": subject_id,
                "discipline_family": discipline_family,
                "grade_band": grade_band,
                "units": units,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (sdir / "sub_kcs.json").write_text(
        json.dumps(sub_kcs, ensure_ascii=False),
        encoding="utf-8",
    )


def _make_scaffold_problem(
    seed: int = 0,
    *,
    bad_distractor: str | None = None,
    step_kc_id: str = "j_math.m1.k3",
    leak_text: str | None = None,
) -> StepScaffoldProblemSpec:
    a = 2 + (seed % 5)
    b = 3 + ((seed // 5) % 4)
    expected_final = f"{a * b} + {a}*x"
    distractor_wrong = bad_distractor if bad_distractor is not None else f"{a * b} - {a}*x"
    stem = f"展开表达式 ${a}({b} + x)$。"
    if leak_text:
        stem = f"{stem} {leak_text}"
    return StepScaffoldProblemSpec(
        problem_id=f"prob.j_math.expand.{seed}",
        atlas_kc_id="j_math.m1.k3",
        subject_id="j_math",
        template_quality="dedicated_verified",
        stem_zh=stem,
        stem_en=f"Expand ${a}({b} + x)$.",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id=step_kc_id,
                prompt_zh=f"应用乘法分配律计算 ${a} \\times {b}$ 的常数项：",
                prompt_en=f"Compute constant term ${a} \\times {b}$:",
                action_zh="乘法分配律展开",
                why_zh="括号外系数要乘到每一项",
                answer_type="numeric",
                expected_answer=str(a * b),
                checker="check_sign_flip",
                distractor_misconceptions={str(a + b): "formula_misapplied"},
                hints=[
                    StepHintLevel(
                        level=1,
                        kind="text_hint",
                        prompt_zh="先把括号外系数与括号内第一项相乘。",
                    )
                ],
            )
        ],
        final_answer=expected_final,
        final_options=[
            {"label": "A", "text": expected_final, "is_correct": "true"},
            {
                "label": "B",
                "text": distractor_wrong,
                "is_correct": "false",
                "misconception_code": "sign_inversion",
            },
            {
                "label": "C",
                "text": f"{a * b} + x",
                "is_correct": "false",
                "misconception_code": "coefficient_dropped",
            },
        ],
        symbolic_proof_mode="sympy_proved",
    )


def test_universal_codes_hydration_and_english_three_field_and_null_prereq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    core_four = {
        "sign_inversion",
        "domain_boundary_omitted",
        "converse_confusion",
        "formula_misapplied",
    }
    assert core_four.issubset(UNIVERSAL_MISCONCEPTION_CODES)

    # Dynamic hydration when a taxonomy item is marked universal=True
    monkeypatch.setitem(
        MISCONCEPTION_TAXONOMY,
        "jp_test_universal_temp",
        {
            "track": "stem",
            "subject_id": "j_phys",
            "prerequisite_atlas_id": None,
            "universal": True,
            "tag_zh": "控制变量遗漏",
            "tag_en": "Control Variable Omitted",
            "reason_zh": "实验设计未保持其余变量不变。",
            "reason_en": "Did not hold other variables constant.",
            "bridge_zh": "每次只改变一个自变量。",
            "bridge_en": "Vary only one independent variable at a time.",
        },
    )
    hydrated = get_universal_misconception_codes()
    assert "jp_test_universal_temp" in hydrated
    validate_misconception_metadata("jp_test_universal_temp", universal_codes=hydrated)

    # Non-universal code with prerequisite_atlas_id=None must fail
    monkeypatch.setitem(
        MISCONCEPTION_TAXONOMY,
        "jm_non_univ_missing_prereq",
        {
            "track": "stem",
            "subject_id": "j_math",
            "prerequisite_atlas_id": None,
            "tag_zh": "测试非通用",
            "tag_en": "Test Non-Universal",
            "reason_zh": "测试理由",
            "reason_en": "Test reason",
            "bridge_zh": "测试桥接",
            "bridge_en": "Test bridge",
        },
    )
    with pytest.raises(ValueError, match="prerequisite_atlas_id"):
        validate_misconception_metadata("jm_non_univ_missing_prereq", universal_codes=hydrated)

    # Missing English field must fail
    monkeypatch.setitem(
        MISCONCEPTION_TAXONOMY,
        "jm_missing_en",
        {
            "track": "stem",
            "subject_id": "j_math",
            "prerequisite_atlas_id": "j_math.m1.k1",
            "tag_zh": "缺英文",
            "tag_en": "",
            "reason_zh": "缺英文理由",
            "reason_en": "Reason",
            "bridge_zh": "缺英文桥",
            "bridge_en": "Bridge",
        },
    )
    with pytest.raises(ValueError, match="tag_en"):
        validate_misconception_metadata("jm_missing_en", universal_codes=hydrated)


def test_dynamic_5pct_misconception_ceiling_and_v2_validator(tmp_path: Path) -> None:
    assert misconception_reuse_ceiling(513, is_v2=False) == MAX_MISCONCEPTION_REUSE == 9
    assert misconception_reuse_ceiling(272, is_v2=True) == math.ceil(0.05 * 272) == 14
    assert misconception_reuse_ceiling(400, is_v2=True) == 20

    # Create 25 sub-KCs in j_math -> ceiling = ceil(0.05 * 25) = 2
    v2_dir = tmp_path / "v2_5pct"
    sub_kcs = []
    for i in range(1, 26):
        sub_kcs.append({
            "sub_kc_id": f"j_math.u01.t01.s{i}",
            "subject_id": "j_math",
            "unit_id": "j_math.u01",
            "topic_id": "j_math.u01.t01",
            "name_zh": f"知识点 {i}",
            "kp_type": "concept",
            "tier": "A",
            # Reuse universal code "sign_inversion" 25 times (allowed!),
            # and reuse non-universal "jm_fraction_add_denom" 3 times (> ceiling 2 -> rejected!)
            "misconception_codes": [
                "sign_inversion",
                "jm_fraction_add_denom" if i <= 3 else "jm_cancel_summand" if i <= 5 else "jm_ineq_neg_no_flip"
                if i <= 7 else "jm_rational_eq_extraneous" if i <= 9 else "jm_quad_leading_zero"
                if i <= 11 else "jm_sqrt_drop_abs" if i <= 13 else "jm_coord_sym_stat_err"
                if i <= 15 else "jm_geom_angle_cong_err" if i <= 17 else "jm_circle_tangent_angle"
                if i <= 19 else "jm_similarity_ratio_sq" if i <= 21 else "jm_pythagoras_hyp_swap"
                if i <= 23 else "jm_trig_ratio_sides_swap",
            ],
        })
    _write_v2_bundle(
        v2_dir,
        subject_id="j_math",
        discipline_family="math",
        grade_band="junior_high",
        units=[{"unit_id": "j_math.u01", "order": 1, "name_zh": "基础"}],
        sub_kcs=sub_kcs,
    )
    with pytest.raises(ValueError, match="5% ceiling = 2"):
        validate_atlas(v2_root=v2_dir)

    # Reduce jm_fraction_add_denom from 3 to 2 -> passes!
    sub_kcs[2]["misconception_codes"][1] = "jm_trig_ratio_sides_swap"
    # Note: 24,25 used jm_trig_ratio_sides_swap too (2+1=3), so use a fresh code for index 2:
    sub_kcs[2]["misconception_codes"][1] = "coefficient_dropped"
    _write_v2_bundle(
        v2_dir,
        subject_id="j_math",
        discipline_family="math",
        grade_band="junior_high",
        units=[{"unit_id": "j_math.u01", "order": 1, "name_zh": "基础"}],
        sub_kcs=sub_kcs,
    )
    summary = validate_v2_atlas(v2_dir, check_bridges=False)
    assert summary["kcs"] == 25
    assert summary["per_subject_ceilings"]["j_math"] == 2


def test_hs_term_global_semester_monotonicity_and_zero_non_c_to_c_deadlock(tmp_path: Path) -> None:
    # Check h_phys 6-book -> 5 hs_term mapping
    assert [normalize_hs_term("h_phys", semester_order=s) for s in range(1, 7)] == [1, 2, 3, 4, 4, 5]

    # 1. non-C -> C folding deadlock must be rejected
    v2_deadlock = tmp_path / "v2_deadlock"
    _write_v2_bundle(
        v2_deadlock,
        subject_id="h_math",
        discipline_family="math",
        grade_band="high_school",
        units=[{"unit_id": "h_math.u01", "order": 1, "hs_term": 1, "name_zh": "集合"}],
        sub_kcs=[
            {
                "sub_kc_id": "h_math.u01.t01.s1",
                "subject_id": "h_math",
                "unit_id": "h_math.u01",
                "topic_id": "h_math.u01.t01",
                "name_zh": "C级选学技巧",
                "kp_type": "design",
                "tier": "C",
                "hs_term": 1,
                "misconception_codes": ["sign_inversion", "formula_misapplied"],
            },
            {
                "sub_kc_id": "h_math.u01.t02.s1",
                "subject_id": "h_math",
                "unit_id": "h_math.u01",
                "topic_id": "h_math.u01.t02",
                "name_zh": "A级核心主干",
                "kp_type": "concept",
                "tier": "A",
                "hs_term": 1,
                "prerequisite_ids": ["h_math.u01.t01.s1"],
                "misconception_codes": ["sign_inversion", "domain_boundary_omitted"],
            },
        ],
    )
    with pytest.raises(ValueError, match="Tier-folding deadlock"):
        validate_v2_atlas(v2_deadlock, check_bridges=False)

    # 2. hs_term inversion (hs_term=3 -> hs_term=1) must be rejected
    v2_hs_inv = tmp_path / "v2_hs_inv"
    _write_v2_bundle(
        v2_hs_inv,
        subject_id="h_math",
        discipline_family="math",
        grade_band="high_school",
        units=[{"unit_id": "h_math.u01", "order": 1, "hs_term": 1, "name_zh": "集合"}],
        sub_kcs=[
            {
                "sub_kc_id": "h_math.u01.t01.s1",
                "subject_id": "h_math",
                "unit_id": "h_math.u01",
                "topic_id": "h_math.u01.t01",
                "name_zh": "高二知识点",
                "kp_type": "concept",
                "tier": "A",
                "hs_term": 3,
                "misconception_codes": ["sign_inversion", "formula_misapplied"],
            },
            {
                "sub_kc_id": "h_math.u01.t02.s1",
                "subject_id": "h_math",
                "unit_id": "h_math.u01",
                "topic_id": "h_math.u01.t02",
                "name_zh": "高一知识点",
                "kp_type": "concept",
                "tier": "A",
                "hs_term": 1,
                "prerequisite_ids": ["h_math.u01.t01.s1"],
                "misconception_codes": ["sign_inversion", "domain_boundary_omitted"],
            },
        ],
    )
    with pytest.raises(ValueError, match="hs_term inversion"):
        validate_v2_atlas(v2_hs_inv, check_bridges=False)

    # 3. University global_semester_order bounds (u_calc must be in {1,2}, u_prob == 3)
    v2_univ_bad = tmp_path / "v2_univ_bad"
    _write_v2_bundle(
        v2_univ_bad,
        subject_id="u_calc",
        discipline_family="math",
        grade_band="university",
        units=[{"unit_id": "u_calc.u01", "order": 1, "global_semester_order": 3, "name_zh": "极限"}],
        sub_kcs=[
            {
                "sub_kc_id": "u_calc.u01.t01.s1",
                "subject_id": "u_calc",
                "unit_id": "u_calc.u01",
                "topic_id": "u_calc.u01.t01",
                "name_zh": "极限定义",
                "kp_type": "concept",
                "tier": "A",
                "global_semester_order": 3,
                "misconception_codes": ["sign_inversion", "domain_boundary_omitted"],
            }
        ],
    )
    with pytest.raises(ValueError, match="global_semester_order=3"):
        validate_v2_atlas(v2_univ_bad, check_bridges=False)


def test_quality_gate_fast_mode_negative_distractor_and_full_symbolic_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Fast mode (3 seeds, < 25s) on StepScaffoldProblemSpec factory
    monkeypatch.delenv("LUCERN_QG_FULL_SYMBOLIC", raising=False)
    t0 = time.perf_counter()
    report = run_quality_gate(items=[lambda s: _make_scaffold_problem(s)])
    elapsed_s = time.perf_counter() - t0
    assert report.passed is True, report.to_dict()
    assert report.mode == "fast"
    assert report.seed_count == 3
    assert elapsed_s < FAST_MODE_TIME_BUDGET_S

    # 2. Negative distractor rejection: equivalent expression "a*(b + x)" falsely passes solver -> QG-3 MUST FAIL!
    def _colliding_factory(seed: int) -> StepScaffoldProblemSpec:
        a = 2 + (seed % 5)
        b = 3 + ((seed // 5) % 4)
        return _make_scaffold_problem(seed, bad_distractor=f"{a}*({b} + x)")

    bad_report = run_quality_gate(items=[_colliding_factory], full_symbolic=False)
    assert bad_report.passed is False
    assert bad_report.stages["QG-3"].passed is False
    assert any("negative distractor collision" in err.lower() for err in bad_report.stages["QG-3"].errors)

    # 3. QG-1 rejects future/unrelated step.kc_id; QG-4 rejects leaked internal token
    future_kc_report = run_quality_gate(
        items=[_make_scaffold_problem(0, step_kc_id="u_calc.m6.k5")],
        full_symbolic=False,
    )
    assert future_kc_report.passed is False
    assert future_kc_report.stages["QG-1"].passed is False

    leak_report = run_quality_gate(
        items=[_make_scaffold_problem(0, leak_text="(use check_frac_addition via univ_stem)")],
        full_symbolic=False,
    )
    assert leak_report.passed is False
    assert leak_report.stages["QG-4"].passed is False

    # 4. Full symbolic mode via LUCERN_QG_FULL_SYMBOLIC=1 (25 seeds)
    monkeypatch.setenv("LUCERN_QG_FULL_SYMBOLIC", "1")
    full_report = run_quality_gate(items=[lambda s: _make_scaffold_problem(s)])
    assert full_report.passed is True, full_report.to_dict()
    assert full_report.mode == "full_symbolic"
    assert 20 <= full_report.seed_count <= 50


def test_qg3_rejects_equivalent_distractors_on_diagnostic_item() -> None:
    frac_collision = DiagnosticItem(
        template_id="diag.test.frac_equiv",
        atlas_kc_id="j_math.m1.k3",
        question_type="choice",
        prompt_zh="计算结果：",
        prompt_en="Compute:",
        options={"A": "1/2", "B": "2/4", "C": "1/3", "D": "1/4"},
        correct_answer="A",
        distractor_misconceptions={
            "B": "jm_fraction_add_denom",
            "C": "sign_inversion",
            "D": "formula_misapplied",
        },
        verifier_plugin="math_school",
        checker="check_frac_addition",
    )
    bad_frac_report = run_quality_gate(items=[frac_collision], stages=("QG-3",), full_symbolic=False)
    assert bad_frac_report.passed is False
    assert bad_frac_report.stages["QG-3"].passed is False
    assert bad_frac_report.stages["QG-3"].checked == 1
    assert any("2/4" in err and "1/2" in err for err in bad_frac_report.stages["QG-3"].errors)

    alg_collision = DiagnosticItem(
        template_id="diag.test.alg_equiv",
        atlas_kc_id="j_math.m1.k3",
        question_type="choice",
        prompt_zh="化简 $x + x$：",
        prompt_en="Simplify $x + x$:",
        options={"A": "2*x", "B": "x+x", "C": "x^2", "D": "2"},
        correct_answer="A",
        distractor_misconceptions={
            "B": "coefficient_dropped",
            "C": "formula_misapplied",
            "D": "sign_inversion",
        },
        verifier_plugin="math_school",
        checker="check_sign_flip",
    )
    bad_alg_report = run_quality_gate(items=[alg_collision], stages=("QG-3",), full_symbolic=False)
    assert bad_alg_report.passed is False
    assert bad_alg_report.stages["QG-3"].passed is False
    assert any("x+x" in err and "2*x" in err for err in bad_alg_report.stages["QG-3"].errors)

    valid_item = DiagnosticItem(
        template_id="diag.test.frac_valid",
        atlas_kc_id="j_math.m1.k3",
        question_type="choice",
        prompt_zh="计算结果：",
        prompt_en="Compute:",
        options={"A": "1/2", "B": "1/3", "C": "1/4", "D": "3/4"},
        correct_answer="A",
        distractor_misconceptions={
            "B": "jm_fraction_add_denom",
            "C": "sign_inversion",
            "D": "formula_misapplied",
        },
        verifier_plugin="math_school",
        checker="check_frac_addition",
    )
    ok_report = run_quality_gate(items=[valid_item], stages=("QG-3",), full_symbolic=False)
    assert ok_report.passed is True, ok_report.to_dict()


def test_run_quality_gate_dynamic_sampling_on_pure_v2_registry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LUCERN_QG_FULL_SYMBOLIC", raising=False)
    v2_dir = tmp_path / "pure_v2_qg"
    _write_v2_bundle(
        v2_dir,
        subject_id="j_math",
        discipline_family="math",
        grade_band="junior_high",
        units=[
            {
                "unit_id": "j_math.u01",
                "module_id": "j_math.m1",
                "order": 1,
                "name_zh": "分数运算",
                "topics": [
                    {
                        "topic_id": "j_math.u01.t01",
                        "unit_id": "j_math.u01",
                        "title_zh": "分数加减",
                        "sub_kc_ids": ["j_math.u01.t01.s1"],
                    }
                ],
            }
        ],
        sub_kcs=[
            {
                "sub_kc_id": "j_math.u01.t01.s1",
                "subject_id": "j_math",
                "unit_id": "j_math.u01",
                "topic_id": "j_math.u01.t01",
                "name_zh": "异分母分数加法",
                "kp_type": "procedure",
                "tier": "A",
                "is_placement_anchor": True,
                "verifier_binding": {"plugin": "math_school", "checker": "check_frac_addition"},
                "misconception_codes": ["jm_fraction_add_denom", "sign_inversion"],
            }
        ],
    )
    _write_v2_bundle(
        v2_dir,
        subject_id="j_chem",
        discipline_family="chemistry",
        grade_band="junior_high",
        units=[
            {
                "unit_id": "j_chem.u05",
                "module_id": "j_chem.m5",
                "order": 5,
                "name_zh": "化学方程式",
                "topics": [
                    {
                        "topic_id": "j_chem.u05.t07",
                        "unit_id": "j_chem.u05",
                        "title_zh": "方程式配平",
                        "sub_kc_ids": ["j_chem.u05.t07.s2"],
                    }
                ],
            }
        ],
        sub_kcs=[
            {
                "sub_kc_id": "j_chem.u05.t07.s2",
                "subject_id": "j_chem",
                "unit_id": "j_chem.u05",
                "topic_id": "j_chem.u05.t07",
                "name_zh": "化学方程式配平",
                "kp_type": "procedure",
                "tier": "A",
                "is_placement_anchor": True,
                "prerequisite_ids": ["j_math.u01.t01.s1"],
                "verifier_binding": {"plugin": "chemistry", "checker": "check_jchem_equation"},
                "misconception_codes": ["hc_atom_not_balanced", "hc_molar_mass_na_unit"],
            }
        ],
    )

    v2_reg = AtlasRegistry(v2_root=v2_dir)
    assert v2_reg.is_v2() is True

    report = run_quality_gate(
        registry=v2_reg,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6"),
    )
    assert report.passed is True, report.to_dict()
    assert report.mode == "fast"
    # 2 subjects (j_math + j_chem) * 3 seeds = 6 checked items (> 0, non-vacuous)
    assert report.stages["QG-1"].checked >= 6
    assert report.stages["QG-2"].checked >= 6
    assert report.stages["QG-3"].checked >= 6
    assert report.stages["QG-4"].checked >= 6
    assert report.stages["QG-6"].passed is True

    # Also verify a j_chem-only pure v2 registry is dynamically sampled and passes
    v2_jchem_only = tmp_path / "pure_v2_jchem_only"
    _write_v2_bundle(
        v2_jchem_only,
        subject_id="j_chem",
        discipline_family="chemistry",
        grade_band="junior_high",
        units=[{"unit_id": "j_chem.u01", "module_id": "j_chem.m1", "order": 1, "name_zh": "物质变化"}],
        sub_kcs=[
            {
                "sub_kc_id": "j_chem.u01.t01.s1",
                "subject_id": "j_chem",
                "unit_id": "j_chem.u01",
                "topic_id": "j_chem.u01.t01",
                "name_zh": "质量分数计算",
                "kp_type": "procedure",
                "tier": "A",
                "verifier_binding": {"plugin": "chemistry", "checker": "check_jchem_solubility"},
                "misconception_codes": ["hc_molar_mass_na_unit", "hc_conc_dilute_vol_mix"],
            }
        ],
    )
    jchem_reg = AtlasRegistry(v2_root=v2_jchem_only)
    jchem_report = run_quality_gate(
        registry=jchem_reg,
        stages=("QG-1", "QG-2", "QG-3", "QG-4", "QG-5", "QG-6"),
    )
    assert jchem_report.passed is True, jchem_report.to_dict()
    assert jchem_report.stages["QG-1"].checked == 3
    assert jchem_report.stages["QG-3"].checked == 3


def test_h_bio_semiconserv_rep_distinct_numerical_options() -> None:
    kc_meta = {
        "subject_id": "h_bio",
        "name_zh": "DNA半保留复制",
        "verifier_binding": {"plugin": "biology", "checker": "check_semiconserv_rep"},
        "misconception_codes": ["hb_semiconserv_ratio", "hb_free_dntp_formula"],
    }
    rendered_items: list[DiagnosticItem] = []
    for seed in range(30):
        item = render_diagnostic_item("diag.h_bio.u01.t01.s1", seed=seed, kc_meta=kc_meta)
        opts = [v.strip() for v in item.options.values()]
        assert len(set(opts)) == 4, f"Duplicate option string on seed={seed}: {item.options}"
        fractions = {Fraction(v) for v in opts}
        assert len(fractions) == 4, (
            f"Mathematically duplicate fraction options on seed={seed}: {item.options}"
        )
        if seed < 6:
            rendered_items.append(item)

    report = run_quality_gate(
        items=rendered_items,
        stages=("QG-1", "QG-2", "QG-3", "QG-4"),
        full_symbolic=False,
    )
    assert report.passed is True, report.to_dict()
