"""Permanent CI Gate Tests for STEM Atlas Invariants (INV-1 ~ INV-7),
Template Interpolation LaTeX Protection, Audit Status Quarantine Degradation,
L8 Source Slice Hygiene, L11 kit_v2 Formula Exactness, and L1 Visualizer Bindings.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest
import sympy as sp

from deeptutor.learning.atlas.html_templates import render_visualizer_template
from deeptutor.learning.atlas.invariants import (
    ALL_10_SUBJECTS,
    INVARIANT_BASELINE_EXEMPTIONS,
    SOURCE_SLICE_BOOK_WHITELIST,
    UNIT_CROSS_KEYWORD_BLACKLIST,
    audit_derived_ast,
    audit_variant_pool_cartesian,
    check_biology_conservation,
    check_chemistry_equation_conservation,
    check_inv1_independent_solver,
    check_inv1_raw_bank_spec_cartesian,
    check_inv2_conservation,
    check_inv4_statutory_constants,
    check_inv6_cross_unit_and_redlines,
    check_inv7_source_slices,
    check_math_domain_and_prob_conservation,
    check_physics_dimension_consistency,
    check_text_gibberish_and_placeholders,
    is_invariant_exempt,
)
from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.learning.models import (
    ProblemStepSpec,
    StepHintLevel,
    StepScaffoldProblemSpec,
    normalize_audit_status,
)
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _materialize_variant_row_spec,
)

_ATLAS_DIR = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"


def _make_step(
    *,
    step_id: str = "s1",
    step_index: int = 1,
    kc_id: str = "h_phys.u01.t01.s1",
    prompt_zh: str = "根据匀变速直线运动速度公式 $v = v_0 + at$ 代入数值计算末速度。",
    expected_answer: str = "14",
    answer_type: str = "numeric",
    checker: str = "check_numeric",
    unit_suffix: str | None = None,
) -> ProblemStepSpec:
    return ProblemStepSpec(
        step_id=step_id,
        step_index=step_index,
        kc_id=kc_id,
        prompt_zh=prompt_zh,
        action_zh="代入公式求值",
        why_zh="匀变速直线运动速度随时间线性变化",
        expected_answer=expected_answer,
        answer_type=answer_type,  # type: ignore[arg-type]
        checker=checker,
        unit_suffix=unit_suffix,
        hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="使用速度公式 $v = v_0 + at$")],
    )


def _make_spec(
    *,
    problem_id: str = "test.inv.p1",
    subject_id: str = "h_phys",
    atlas_kc_id: str = "h_phys.u01.t01.s1",
    stem_zh: str = "一物体以初速度 $v_0 = 2\\text{ m/s}$ 做匀加速直线运动，加速度 $a = 3\\text{ m/s}^2$，求 $t = 4\\text{ s}$ 时的速度。",
    final_answer: str = "14",
    final_options: list[dict[str, str]] | None = None,
    steps: list[ProblemStepSpec] | None = None,
    symbolic_proof_mode: str = "sympy_proved",
    audit_status: str = "pending_review",
    reference_solver: str = "",
) -> StepScaffoldProblemSpec:
    if steps is None:
        steps = [_make_step(kc_id=atlas_kc_id, expected_answer=final_answer)]
    return StepScaffoldProblemSpec(
        problem_id=problem_id,
        subject_id=subject_id,
        atlas_kc_id=atlas_kc_id,
        stem_zh=stem_zh,
        final_answer=final_answer,
        final_options=final_options or [],
        steps=steps,
        symbolic_proof_mode=symbolic_proof_mode,  # type: ignore[arg-type]
        audit_status=audit_status,  # type: ignore[arg-type]
        reference_solver=reference_solver,
    )


# ===========================================================================
# 1. loader.py LaTeX Subscript / Superscript & \text/\mathrm Protection
# ===========================================================================
class TestLoaderLatexInterpolationProtection:
    def test_protects_latex_script_expressions_from_ast_eval(self) -> None:
        params = {"x": 10, "n": 4, "k": 2, "m": 3, "p": 5, "p1": 11, "t": 6}
        fmt = AtlasRegistry._format_bank_template_text

        assert fmt("中点速度 $v_{x/2}$ 与中间时刻速度 $v_{t/2}$", params, params) == "中点速度 $v_{x/2}$ 与中间时刻速度 $v_{t/2}$"
        assert fmt("递推关系 $a_{n+1} - a_n = 2^{n-1}$", params, params) == "递推关系 $a_{n+1} - a_n = 2^{n-1}$"
        assert fmt("高阶导数 $f^{(k)}(x)$ 与幂次 $x^{m+n}$", params, params) == "高阶导数 $f^{(k)}(x)$ 与幂次 $x^{m+n}$"
        assert fmt("势能差 $E_{p1} - E_{p2}$ 且分速度 $v_{x}$", params, params) == "势能差 $E_{p1} - E_{p2}$ 且分速度 $v_{x}$"
        assert fmt("温度 $T = {t}\\text{ K}$，长度 ${x}\\text{ m}$，酸常数 $\\text{p}K_a$", {"t": 300, "x": 5, "K": 2, "m": 9, "p": 7}, {"t": 300, "x": 5, "K": 2, "m": 9, "p": 7}) == "温度 $T = 300\\text{ K}$，长度 $5\\text{ m}$，酸常数 $\\text{p}K_a$"
        assert fmt("矩阵迹 $\\mathrm{tr}(A) = {tr}$", {"tr": 7}, {"tr": 7}) == "矩阵迹 $\\mathrm{tr}(A) = 7$"

    def test_preserves_intentional_nested_and_direct_key_interpolation(self) -> None:
        fmt = AtlasRegistry._format_bank_template_text
        assert fmt("$e^{-p{a}} + 10^{-{k}}$", {"a": 2, "k": 3}, {"a": 2, "k": 3}) == "$e^{-p2} + 10^{-3}$"
        assert fmt("$\\text{C}_{a}\\text{H}_{b}$", {"a": 2, "b": 6}, {"a": 2, "b": 6}) == "$\\text{C}_2\\text{H}_6$"
        assert fmt("$\\text{C}_{a}\\text{H}_{b}$", {"a": 12, "b": 22}, {"a": 12, "b": 22}) == "$\\text{C}_{12}\\text{H}_{22}$"
        assert fmt("$e^{pa_tex}$", {"pa_tex": "-0.4"}, {"pa_tex": "-0.4"}) == "$e^{-0.4}$"
        assert fmt("${a}^{n}$", {"a": 3, "n": 4}, {"a": 3, "n": 4}) == "$3^4$"
        assert fmt("幂次 $2^{{k}}$ 的值", {"k": 5}, {"k": 5}) == "幂次 $2^{5}$ 的值"

    def test_protects_accented_subscripts_nested_frac_and_matrix_transpose(self) -> None:
        fmt = AtlasRegistry._format_bank_template_text
        assert fmt("$\\vec{v}_{x} + \\mathbf{E}_{x} + \\hat{e}_{k}$", {"x": 10, "k": 3}, {"x": 10, "k": 3}) == (
            "$\\vec{v}_{x} + \\mathbf{E}_{x} + \\hat{e}_{k}$"
        )
        assert fmt("$\\frac{{a}}{b}$", {"a": 3, "b": 4}, {"a": 3, "b": 4}) == "$\\frac{3}{b}$"
        assert fmt("$\\frac{{a}}{{b}}$", {"a": 3, "b": 4}, {"a": 3, "b": 4}) == "$\\frac{3}{4}$"
        assert fmt("$A^{T} + (AB)^{T} + M^{H}$", {"T": 20, "H": 5}, {"T": 20, "H": 5}) == (
            "$A^{T} + (AB)^{T} + M^{H}$"
        )
        assert fmt("$v_{x_{1}}$", {"x": 10}, {"x": 10}) == "$v_{x_{1}}$"

    def test_real_banks_do_not_corrupt_latex_scripts_or_units(self) -> None:
        reg = get_atlas_registry()
        s_phys = reg.get_sub_kc_bank_spec("h_phys.u01.t06.s2", seed=0)
        assert s_phys is not None
        combined_phys = s_phys.stem_zh + " " + " ".join(s.prompt_zh for s in s_phys.steps)
        assert "v_{x/2}" in combined_phys or "v_{t/2}" in combined_phys

        s_chem = reg.get_sub_kc_bank_spec("h_chem.u06.t06.s2", seed=0)
        assert s_chem is not None
        assert "\\text{ K}" in s_chem.stem_zh or "\\text{K}" in s_chem.stem_zh


# ===========================================================================
# 2. audit_status Quarantine & Runtime Fallback to L2 kc_templates
# ===========================================================================
class TestAuditStatusQuarantine:
    def test_normalize_audit_status(self) -> None:
        assert normalize_audit_status("verified") == "verified"
        assert normalize_audit_status("quarantined") == "quarantined"
        assert normalize_audit_status("pending_review") == "pending_review"
        assert normalize_audit_status("VERIFIED") == "verified"
        assert normalize_audit_status("unknown_value") == "pending_review"
        assert normalize_audit_status(None) == "pending_review"

    def test_quarantined_bank_spec_excluded_and_degrades_to_l2(self, monkeypatch: pytest.MonkeyPatch) -> None:
        reg = get_atlas_registry()
        target_kc = "h_phys.u01.t01.s1"
        orig_load = reg.load_unit_bank

        def _quarantined_load(subject_id: str, unit_id: str) -> dict:
            data = orig_load(subject_id, unit_id)
            if subject_id == "h_phys" and unit_id in {"u01", "h_phys.u01"} and target_kc in data:
                cloned = dict(data)
                entry = dict(cloned[target_kc])
                entry["audit_status"] = "quarantined"
                cloned[target_kc] = entry
                return cloned
            return data

        monkeypatch.setattr(reg, "load_unit_bank", _quarantined_load)
        # Default lookup excludes quarantined spec (returns None -> caller falls back to L2)
        assert reg.get_sub_kc_bank_spec(target_kc, seed=0) is None
        # Explicit include_quarantined=True exposes the quarantined spec for auditing
        q_spec = reg.get_sub_kc_bank_spec(target_kc, seed=0, include_quarantined=True)
        assert q_spec is not None
        assert q_spec.audit_status == "quarantined"

        # Runtime variant materializer also refuses quarantined rows
        assert _materialize_variant_row_spec(
            target_kc,
            {"spec": {"audit_status": "quarantined", "stem_zh": "test", "final_answer": "1", "subject_id": "h_phys"}},
            seed=0,
            variant_index=0,
        ) is None

        # StepScaffoldRuntime safely falls back to L2 kc_templates when L3 bank spec is quarantined
        runtime = StepScaffoldRuntime(registry=reg)
        resolved_out = runtime._resolve_problem_spec(target_kc, mode="L1", seed=0)
        resolved_spec = resolved_out[0] if isinstance(resolved_out, tuple) else resolved_out
        assert resolved_spec is not None
        assert resolved_spec.audit_status != "quarantined"
        assert resolved_spec.problem_id != q_spec.problem_id

    def test_offline_tutor_store_filters_quarantined_rows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from deeptutor.learning.atlas import offline_tutor_store as ots

        monkeypatch.setattr(
            ots,
            "_load_feynman_subject",
            lambda _sid: {"h_phys.u01.t01.s1": {"sub_kc_id": "h_phys.u01.t01.s1", "audit_status": "quarantined"}},
        )
        monkeypatch.setattr(
            ots,
            "_load_trees_subject",
            lambda _sid: {"h_phys.u01.t01.s1": {"sub_kc_id": "h_phys.u01.t01.s1", "audit_status": "quarantined"}},
        )
        monkeypatch.setattr(
            ots,
            "_load_boss_subject",
            lambda _sid: {
                "h_phys.u01": [
                    {"boss_id": "b1", "spec": {"audit_status": "quarantined"}},
                    {"boss_id": "b2", "spec": {"audit_status": "verified"}},
                ]
            },
        )
        assert ots.get_feynman_card("h_phys.u01.t01.s1") is None
        assert ots.get_feynman_card("h_phys.u01.t01.s1", include_quarantined=True) is not None
        assert ots.get_tutor_tree("h_phys.u01.t01.s1") is None
        assert ots.get_tutor_tree("h_phys.u01.t01.s1", include_quarantined=True) is not None
        assert [r["boss_id"] for r in ots.get_unit_boss_problems("h_phys", "h_phys.u01")] == ["b2"]
        assert len(ots.get_unit_boss_problems("h_phys", "h_phys.u01", include_quarantined=True)) == 2


# ===========================================================================
# 3. INV-1: Independent Reference Solver (Closes QG-3 Reflexive Loophole)
# ===========================================================================
class TestInv1IndependentSolver:
    def test_valid_reference_solver_passes(self) -> None:
        spec = _make_spec(
            final_answer="14",
            final_options=[
                {"text": "14", "is_correct": "true"},
                {"text": "12", "is_correct": "false", "misconception_code": "formula_misapplied"},
                {"text": "10", "is_correct": "false", "misconception_code": "sign_inversion"},
            ],
            audit_status="verified",
            reference_solver="sympy:2 + 3*4",
        )
        rep = run_quality_gate(items=[spec], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep.passed is True, rep.to_dict()

    def test_wrong_answer_blocked_by_reference_solver_no_reflexive_pass(self) -> None:
        # Even though dispatch("99", "99") would pass reflexively, reference_solver computes 14 -> MUST FAIL!
        bad_spec = _make_spec(
            final_answer="99",
            audit_status="verified",
            reference_solver="sympy:2 + 3*4",
        )
        rep = run_quality_gate(items=[bad_spec], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep.passed is False
        assert rep.stages["QG-3"].passed is False
        assert rep.stages["QG-3b"].passed is False
        assert any("solver_answer_mismatch" in e for e in rep.stages["QG-3b"].errors)

    def test_verified_spec_without_reference_solver_is_rejected(self) -> None:
        no_solver_spec = _make_spec(final_answer="14", audit_status="verified", reference_solver="")
        v = check_inv1_independent_solver(no_solver_spec, require_independent_solver=True)
        assert any(x.code == "missing_reference_solver" for x in v)
        rep = run_quality_gate(items=[no_solver_spec], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep.passed is False

    def test_pairwise_distractor_collision_rejected_in_qg3(self) -> None:
        colliding = _make_spec(
            final_answer="14",
            final_options=[
                {"text": "14", "is_correct": "true"},
                {"text": "1/2", "is_correct": "false", "misconception_code": "formula_misapplied"},
                {"text": "0.5", "is_correct": "false", "misconception_code": "sign_inversion"},
            ],
            reference_solver="ast:14",
        )
        rep = run_quality_gate(items=[colliding], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep.passed is False
        assert any("collision" in e.lower() for e in rep.stages["QG-3"].errors)

    def test_parameterized_reference_solver_and_raw_cartesian_cross_check(self) -> None:
        # 1. Materialized spec carrying instantiated_params evaluates parameterized reference_solver
        good_param_spec = _make_spec(
            final_answer="14",
            audit_status="verified",
            reference_solver="sympy:v0 + a*t",
        ).model_copy(update={"instantiated_params": {"v0": 2, "a": 3, "t": 4}})
        rep_ok = run_quality_gate(items=[good_param_spec], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep_ok.passed is True, rep_ok.to_dict()

        bad_param_spec = good_param_spec.model_copy(update={"final_answer": "99"})
        rep_bad = run_quality_gate(items=[bad_param_spec], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep_bad.passed is False
        assert any("solver_answer_mismatch" in e for e in rep_bad.stages["QG-3"].errors)

        # 2. Explicitly declared reference_solver on rubric_and_audit spec is NEVER silently skipped
        #    in either QG-3 alone or QG-3b!
        rubric_with_solver = _make_spec(
            final_answer="99",
            symbolic_proof_mode="rubric_and_audit",
            reference_solver="ast:2 + 3*4",
        )
        rep_rub_qg3 = run_quality_gate(items=[rubric_with_solver], stages=("QG-3",), full_symbolic=False)
        assert rep_rub_qg3.passed is False
        assert rep_rub_qg3.stages["QG-3"].passed is False
        assert any("solver_answer_mismatch" in e for e in rep_rub_qg3.stages["QG-3"].errors)

        rep_rub = run_quality_gate(items=[rubric_with_solver], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep_rub.passed is False
        assert rep_rub.stages["QG-3"].passed is False
        assert any("solver_answer_mismatch" in e for e in rep_rub.stages["QG-3"].errors)
        assert any("solver_answer_mismatch" in e for e in rep_rub.stages["QG-3b"].errors)

        rubric_with_matching_solver = rubric_with_solver.model_copy(
            update={"final_answer": "14", "steps": [_make_step(kc_id="h_phys.u01.t01.s1", expected_answer="14")]}
        )
        rep_rub_ok = run_quality_gate(items=[rubric_with_matching_solver], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep_rub_ok.passed is True, rep_rub_ok.to_dict()

        # Conceptual rubric_and_audit spec WITHOUT a reference_solver still passes QG-3 cleanly
        rubric_no_solver = _make_spec(
            final_answer="弹簧弹力不能突变",
            symbolic_proof_mode="rubric_and_audit",
            reference_solver="",
        )
        rep_rub_nosolver = run_quality_gate(items=[rubric_no_solver], stages=("QG-3",), full_symbolic=False)
        assert rep_rub_nosolver.passed is True, rep_rub_nosolver.to_dict()

        # External reference_solvers dict also enforces QG-3 on rubric_and_audit spec with empty inline solver
        rubric_ext_bad = _make_spec(
            problem_id="p_ext_rubric",
            final_answer="99",
            symbolic_proof_mode="rubric_and_audit",
            reference_solver="",
            steps=[_make_step(kc_id="h_phys.u01.t01.s1", expected_answer="99", answer_type="short")],
        )
        rep_ext_bad = run_quality_gate(
            items=[rubric_ext_bad],
            stages=("QG-3",),
            reference_solvers={"p_ext_rubric": "ast:14"},
            full_symbolic=False,
        )
        assert rep_ext_bad.passed is False
        assert any("solver_answer_mismatch" in e for e in rep_ext_bad.stages["QG-3"].errors)

        rubric_ext_ok = rubric_ext_bad.model_copy(update={"final_answer": "14"})
        rep_ext_ok = run_quality_gate(
            items=[rubric_ext_ok],
            stages=("QG-3",),
            reference_solvers={"p_ext_rubric": "ast:14"},
            full_symbolic=False,
        )
        assert rep_ext_ok.passed is True, rep_ext_ok.to_dict()

        # Valid final_options omitting is_correct (relying on no-misconception match) passes,
        # while a duplicate copy of the correct answer is still caught as a collision!
        no_ic_valid = _make_spec(
            final_answer="14",
            final_options=[
                {"text": "14"},
                {"text": "10", "misconception_code": "sign_inversion"},
            ],
            audit_status="verified",
            reference_solver="ast:2 + 3*4",
        )
        assert check_inv1_independent_solver(no_ic_valid) == []
        rep_no_ic_ok = run_quality_gate(items=[no_ic_valid], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep_no_ic_ok.passed is True, rep_no_ic_ok.to_dict()

        dup_correct = no_ic_valid.model_copy(
            update={
                "final_options": [
                    {"text": "14"},
                    {"text": "14"},
                    {"text": "10", "misconception_code": "sign_inversion"},
                ]
            }
        )
        rep_dup_corr = run_quality_gate(items=[dup_correct], stages=("QG-3", "QG-3b"), full_symbolic=False)
        assert rep_dup_corr.passed is False
        assert rep_dup_corr.stages["QG-3"].passed is False
        assert rep_dup_corr.stages["QG-3b"].passed is False

        # 3. Raw bank spec Cartesian cross-check via QG-3b catches wrong derived formula,
        #    pairwise distractor collision, and respects per-variant templates
        raw_bad = {
            "sub_kc_id": "h_phys.u01.t01.s1",
            "subject_id": "h_phys",
            "stem_zh_template": "已知初速度 {v0} m/s，加速度 {a} m/s^2，时间 {t} s，求末速度。",
            "final_answer_template": "{v_wrong}",
            "reference_solver": "ast:v0 + a*t",
            "variant_pool": {
                "mode": "cartesian",
                "params": {"v0": [2, 4], "a": [3], "t": [4, 5]},
                "derived": {"v_wrong": "v0 + a*t + 1"},
            },
        }
        rep_raw = run_quality_gate(
            items=[],
            raw_bank_specs=[raw_bad],
            stages=("QG-3b",),
            full_symbolic=False,
        )
        assert rep_raw.passed is False
        assert any("solver_answer_mismatch" in e for e in rep_raw.stages["QG-3b"].errors)

        raw_dup_w = {
            "sub_kc_id": "h_phys.u01.t01.s1",
            "subject_id": "h_phys",
            "stem_zh_template": "计算 {x} + {y}",
            "final_answer_template": "{ans}",
            "reference_solver": "ast:x + y",
            "variant_pool": {
                "params": {"x": [2], "y": [3]},
                "derived": {"ans": "x + y", "w1": "x * y", "w2": "6"},
            },
        }
        v_dup_w = check_inv1_raw_bank_spec_cartesian(raw_dup_w)
        assert any(v.code == "distractor_pairwise_collision" for v in v_dup_w)

        raw_list_tmpl = {
            "sub_kc_id": "h_phys.u01.t01.s1",
            "subject_id": "h_phys",
            "reference_solver": "ast:x + y",
            "variant_pool": [
                {"x": 2, "y": 3, "stem_zh_template": "计算 {x} + {y}", "final_answer_template": "5"},
            ],
        }
        assert check_inv1_raw_bank_spec_cartesian(raw_list_tmpl) == []


# ===========================================================================
# 4. INV-2: Discipline Hard Conservation Hooks
# ===========================================================================
class TestInv2DisciplineConservation:
    def test_physics_7d_si_dimension_check(self) -> None:
        assert check_physics_dimension_consistency("10 N", expected_unit="N", item_id="p1") == []
        bad = check_physics_dimension_consistency("10 m/s", expected_unit="N", item_id="p1")
        assert len(bad) == 1 and bad[0].code == "physics_si_dim_mismatch"

        bad_spec = _make_spec(
            final_answer="10 m/s",
            steps=[
                _make_step(
                    kc_id="h_phys.u01.t01.s1",
                    prompt_zh="求合力大小。",
                    expected_answer="10 m/s",
                    answer_type="numeric",
                    unit_suffix="N",
                )
            ],
        )
        rep = run_quality_gate(items=[bad_spec], stages=("QG-3b",), full_symbolic=False)
        assert rep.passed is False
        assert any("physics_si_dim_mismatch" in e for e in rep.stages["QG-3b"].errors)

        # Also catches final_answer dimension mismatch (even with LaTeX spacing) via step quantity_kind
        bad_final_dim = _make_spec(
            final_answer=r"$10\ \text{A}$",
            steps=[
                _make_step(
                    kc_id="h_phys.u07.t09.s3",
                    prompt_zh="求电容器两端电压。",
                    expected_answer="10",
                    answer_type="numeric",
                    unit_suffix=None,
                ).model_copy(update={"quantity_kind": "voltage"})
            ],
        )
        rep_fd = run_quality_gate(items=[bad_final_dim], stages=("QG-3b",), full_symbolic=False)
        assert rep_fd.passed is False
        assert any("physics_si_dim_mismatch" in e for e in rep_fd.stages["QG-3b"].errors)

        # Multi-step physics problem: an earlier intermediate step's unit ("s") MUST NOT bleed into final_answer ("m")
        valid_multi_step = _make_spec(
            final_answer="16 m",
            steps=[
                _make_step(
                    step_id="s1",
                    step_index=1,
                    kc_id="h_phys.u01.t01.s1",
                    prompt_zh="先求加速时间。",
                    expected_answer="4 s",
                    answer_type="numeric",
                    unit_suffix="s",
                ),
                _make_step(
                    step_id="s2",
                    step_index=2,
                    kc_id="h_phys.u01.t01.s1",
                    prompt_zh="再求位移大小。",
                    expected_answer="16 m",
                    answer_type="numeric",
                    unit_suffix=None,
                ),
            ],
        )
        assert check_inv2_conservation(valid_multi_step) == []

    def test_chemistry_atom_and_charge_conservation(self) -> None:
        assert check_chemistry_equation_conservation("2H2 + O2 = 2H2O", item_id="c1") == []
        assert check_chemistry_equation_conservation("Fe + 2Fe^{3+} = 3Fe^{2+}", item_id="c2") == []

        unbal_atom = check_chemistry_equation_conservation("H2 + O2 = H2O", item_id="c3")
        assert any(v.code == "chem_atom_imbalance" for v in unbal_atom)

        unbal_charge = check_chemistry_equation_conservation("Fe + Fe^{3+} = 2Fe^{2+}", item_id="c4")
        assert any(v.code == "chem_charge_imbalance" for v in unbal_charge)

    def test_math_domain_and_probability_bounds(self) -> None:
        assert check_math_domain_and_prob_conservation("集合 {1, 2, 3, ..., 6} 且 x ∈ [1, 5]，事件概率 P(A)=0.4") == []
        # Polynomial P(x) = 2 in algebra must NOT trigger probability bounds false positive
        assert check_math_domain_and_prob_conservation("已知多项式 P(x) = 2 且 P(3) = 5", subject_id="h_math") == []
        assert any(
            v.code == "math_reversed_ellipsis_set"
            for v in check_math_domain_and_prob_conservation(r"集合 $A = \{1, 2, 3, \ldots, 2\}$")
        )
        assert any(
            v.code == "math_reversed_interval"
            for v in check_math_domain_and_prob_conservation("实数 x ∈ [5, 2]")
        )
        assert any(
            v.code == "prob_out_of_bounds"
            for v in check_math_domain_and_prob_conservation("事件概率 P(A) = 1.35")
        )

    def test_biology_chargaff_conservation(self) -> None:
        assert check_biology_conservation("某双链DNA分子中 A=30%, T=30%, G=20%, C=20%") == []
        bad = check_biology_conservation("某双链DNA分子中 A=35%, T=20%, G=25%, C=20%")
        assert any(v.code == "bio_chargaff_at_mismatch" for v in bad)
        over50 = check_biology_conservation("某双链DNA分子中 A=60%")
        assert any(v.code == "bio_chargaff_exceeds_50pct" for v in over50)
        has_u = check_biology_conservation("某双链DNA分子中 U=20%, A=30%")
        assert any(v.code == "bio_dna_contains_uracil" for v in has_u)


# ===========================================================================
# 5. INV-3: `derived` AST Safety & Full Cartesian Product Zero-Crash
# ===========================================================================
class TestInv3DerivedAndCartesian:
    def test_derived_forbids_non_gcd_floordiv_and_latex_backslash(self) -> None:
        # Allowed: gcd reduction (direct call or gcd-assigned variable)
        assert audit_derived_ast({"g": "gcd(a, b)", "num": "a // g", "den": "b // gcd(a, b)"}) == []

        # Forbidden: non-gcd floor division (plain Python, JS ternary, and template brace expressions)
        bad_div = audit_derived_ast({"half": "a // 2"})
        assert any(v.code == "derived_non_gcd_floordiv" for v in bad_div)

        bad_js_div = audit_derived_ast({"r": "a > 0 ? a // 2 : 0"})
        assert any(v.code == "derived_non_gcd_floordiv" for v in bad_js_div)

        bad_tmpl_div = audit_derived_ast({"r": "{R1 + R2 // R3}"})
        assert any(v.code == "derived_non_gcd_floordiv" for v in bad_tmpl_div)

        # Valid JS ternary without floor division passes; malformed JS ternary is rejected
        assert audit_derived_ast({"r": "a > 0 ? a / 2 : 0"}) == []
        bad_js_syn = audit_derived_ast({"r": "a > 0 ? bad syntax : : 0"})
        assert any(v.code == "derived_syntax_error" for v in bad_js_syn)

        # Forbidden: LaTeX backslash in derived
        bad_bs = audit_derived_ast({"expr": r"\frac{1}{2}"})
        assert any(v.code == "derived_latex_backslash" for v in bad_bs)

    def test_full_cartesian_catches_domain_crash_missed_by_seed_sampling(self) -> None:
        vp_crash = {
            "mode": "cartesian",
            "params": {"a": [4, 5, 1], "b": [2, 3]},
            "derived": {"r": "sqrt(a - b)"},  # crashes when a=1, b=2 or b=3!
        }
        violations, total, valid = audit_variant_pool_cartesian(vp_crash, subject_id="h_math", item_id="t1")
        assert total == 6
        assert valid == 4
        assert any(v.code == "derived_cartesian_crash" for v in violations)

        # Adding proper constraint makes 100% of valid combos pass cleanly
        vp_safe = dict(vp_crash, constraint="a >= b")
        v2, total2, valid2 = audit_variant_pool_cartesian(vp_safe, subject_id="h_math", item_id="t2")
        assert v2 == []
        assert total2 == 6 and valid2 == 4


# ===========================================================================
# 6. INV-4, INV-5, INV-6: Constants, Format, Gibberish, Step-1, Cross-Unit, Redlines
# ===========================================================================
class TestInv4Inv5Inv6:
    def test_inv4_statutory_constants_and_caoh2_redline(self) -> None:
        bad_c = _make_spec(
            subject_id="h_phys",
            stem_zh="已知真空中光速 c = 3×10^5 m/s，求光传播 1 秒的距离。",
        )
        rep_c = run_quality_gate(items=[bad_c], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
        assert rep_c.passed is False
        assert any("wrong_speed_of_light" in e for e in rep_c.stages["QG-7"].errors)

        bad_ca = _make_spec(
            subject_id="j_chem",
            atlas_kc_id="j_chem.u08.t01.s1",
            stem_zh="实验室欲从饱和氢氧化钙溶液中析出固体，下列方法正确的是？",
            final_answer="采用降温结晶的方法析出氢氧化钙固体",
            symbolic_proof_mode="rubric_and_audit",
        )
        rep_ca = run_quality_gate(items=[bad_ca], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
        assert rep_ca.passed is False
        assert any("caoh2_cooling_crystallization" in e for e in rep_ca.stages["QG-7"].errors)

        # Real-repo phrasing for fabricated c=300 m/s, h=4, and water density=1 kg/m^3
        bad_real_phys = _make_spec(
            subject_id="h_phys",
            atlas_kc_id="h_phys.u13.t01.s3",
            stem_zh=r"已知某金属逸出功 $W_0 = 2\text{ eV}$，光速 $c = 300\text{ m/s}$，水流密度 $\rho = 1\text{ kg/m}^3$。",
            symbolic_proof_mode="rubric_and_audit",
        ).model_copy(update={"instantiated_params": {"h": 4, "c": 300}})
        rep_rp = run_quality_gate(items=[bad_real_phys], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
        assert rep_rp.passed is False
        joined_rp = "\n".join(rep_rp.stages["QG-7"].errors)
        assert "wrong_speed_of_light" in joined_rp
        assert "wrong_water_density_si" in joined_rp
        assert "wrong_planck_constant_param" in joined_rp

    def test_inv5_forbids_bare_letter_gibberish_unresolved_and_step1_repetition(self) -> None:
        bare = _make_spec(final_answer="A", symbolic_proof_mode="rubric_and_audit")
        rep_bare = run_quality_gate(items=[bare], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
        assert rep_bare.passed is False
        assert any("bare_letter_final_answer" in e for e in rep_bare.stages["QG-7"].errors)

        gibberish = _make_spec(
            stem_zh="已知质量为 5 g\\text{ g}，参见加粗引用「w1」与 $E_{\\ ifndef \\text{磁}}$ 和 {unresolved_mass}。",
            symbolic_proof_mode="rubric_and_audit",
        )
        rep_gib = run_quality_gate(items=[gibberish], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
        assert rep_gib.passed is False
        joined = "\n".join(rep_gib.stages["QG-7"].errors)
        assert "bold_ref_leak" in joined
        assert "duplicate_unit" in joined
        assert "latex_ifndef_leak" in joined
        assert "unresolved_placeholder" in joined

        # Step 1 repetition > 2 across distinct KCs must fail
        boiler = "请先写出本题用到的核心物理公式并标明各物理量含义。"
        specs_3 = [
            _make_spec(
                problem_id=f"p{i}",
                atlas_kc_id=f"h_phys.u01.t0{i}.s1",
                steps=[
                    _make_step(
                        kc_id=f"h_phys.u01.t0{i}.s1",
                        prompt_zh=boiler,
                        expected_answer="14",
                        answer_type="numeric",
                    )
                ],
            )
            for i in (1, 2, 3)
        ]
        rep_s1 = run_quality_gate(items=specs_3, stages=("QG-7",), check_source_slices=False, full_symbolic=False)
        assert rep_s1.passed is False
        assert any("step1_boilerplate_repetition" in e for e in rep_s1.stages["QG-7"].errors)

    def test_inv6_cross_unit_blacklist_and_redlines_cover_all_121_units(self) -> None:
        # All 121 units in the repository MUST be registered in UNIT_CROSS_KEYWORD_BLACKLIST
        subjects_dir = _ATLAS_DIR / "subjects"
        unit_ids: list[str] = []
        for sid in ALL_10_SUBJECTS:
            for uf in sorted((subjects_dir / sid / "units").glob("u*.json")):
                unit_ids.append(f"{sid}.{uf.stem}")
        assert len(unit_ids) == 121
        missing = [u for u in unit_ids if u not in UNIT_CROSS_KEYWORD_BLACKLIST]
        assert missing == [], f"Units missing from INV-6 cross-unit blacklist: {missing}"
        empty_bl = [u for u in unit_ids if not UNIT_CROSS_KEYWORD_BLACKLIST.get(u)]
        assert empty_bl == [], f"Units with empty INV-6 cross-unit blacklist: {empty_bl}"

        # Kinematics u01 with Lorentz force or electromagnetic induction -> blocked
        for bad_kw_stem in (
            "一质点在匀强磁场中受洛伦兹力做匀变速直线运动，求位移。",
            "一根线圈在电磁感应实验中磁通量变化导致感应电动势，求加速度。",
        ):
            franken = _make_spec(
                subject_id="h_phys",
                atlas_kc_id="h_phys.u01.t01.s1",
                stem_zh=bad_kw_stem,
                symbolic_proof_mode="rubric_and_audit",
            )
            rep_f = run_quality_gate(items=[franken], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
            assert rep_f.passed is False
            assert any("cross_unit_keyword_leak" in e for e in rep_f.stages["QG-7"].errors)

        # Positive assertions matching real live bank/L4/L6/L7 phrasing -> all blocked
        real_redline_cases = [
            ("h_phys.u03.t08.s3", "物体沿斜面向下加速度为 $g\\sin\\theta$，弹簧弹力突变至零。", "14", "h_phys_spring_instant_zero"),
            (
                "h_phys.u03.t08.s1",
                "一端固定的弹簧连接一小球，小球静止于光滑水平面上。若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为？",
                "0",
                "h_phys_spring_instant_zero",
            ),
            (
                "h_phys.u03.t08.s1",
                "若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为?",
                "$0$",
                "h_phys_spring_instant_zero",
            ),
            (
                "h_phys.u03.t08.s1",
                "若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为？",
                r"$0\text{ N}$",
                "h_phys_spring_instant_zero",
            ),
            (
                "h_phys.u03.t08.s1",
                "若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为？",
                r"$\mathrm{0}$",
                "h_phys_spring_instant_zero",
            ),
            (
                "h_phys.u03.t08.s1",
                "若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为？",
                r"\text{0 N}",
                "h_phys_spring_instant_zero",
            ),
            ("h_phys.u01.t09.s1", "质点沿直线运动的 $x$-$t$ 图像，图像与时间轴围成的面积表示位移。", "14", "h_phys_xt_area_displacement"),
            ("h_phys.u07.t06.s2", "多用电表测电阻时，红表笔应接内部电源正极，黑表笔接负极。", "14", "h_phys_ohmmeter_red_positive"),
            ("h_phys.u11.t01.s2", "线圈通过中性面时磁通量变化率最大，感应电动势最大。", "14", "h_phys_neutral_plane_max_emf"),
            ("h_phys.u12.t02.s2", "分子间距离 $r<r_0$ 时，分子势能 $E_p$ 随 $r$ 增加而增大。", "14", "h_phys_r_lt_r0_ep_decreases"),
        ]
        for kid, bad_txt, final_ans, expected_code in real_redline_cases:
            red_bad = _make_spec(
                subject_id="h_phys",
                atlas_kc_id=kid,
                stem_zh=bad_txt,
                final_answer=final_ans,
                symbolic_proof_mode="rubric_and_audit",
            )
            rep_rb = run_quality_gate(items=[red_bad], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
            assert rep_rb.passed is False, f"Failed to block {expected_code}"
            assert any(expected_code in e for e in rep_rb.stages["QG-7"].errors)

        red_warn = _make_spec(
            subject_id="h_phys",
            atlas_kc_id="h_phys.u03.t01.s1",
            stem_zh="分析瞬时加速度时，切忌误以为弹簧弹力会瞬间突变为0。",
            symbolic_proof_mode="rubric_and_audit",
        )
        rep_rw = run_quality_gate(items=[red_warn], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
        assert rep_rw.passed is True, rep_rw.to_dict()

        # Redline split across a step prompt_zh and expected_answer must also be caught by QG-7
        step_split_bad = _make_spec(
            subject_id="h_phys",
            atlas_kc_id="h_phys.u03.t08.s1",
            stem_zh="轻弹簧一端固定在墙上，另一端连接小球静止于光滑水平面。",
            final_answer="不变",
            symbolic_proof_mode="rubric_and_audit",
            steps=[
                _make_step(
                    kc_id="h_phys.u03.t08.s1",
                    prompt_zh="若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为？",
                    expected_answer="0",
                    answer_type="short",
                )
            ],
        )
        rep_step_bad = run_quality_gate(items=[step_split_bad], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
        assert rep_step_bad.passed is False
        assert any("h_phys_spring_instant_zero" in e for e in rep_step_bad.stages["QG-7"].errors)

        # True contrasting physics statements & non-zero decimal answers must NOT trigger false positives
        for kid, safe_txt, safe_ans in (
            ("h_phys.u03.t08.s1", "弹簧弹力变化需要时间，而轻绳剪断瞬间拉力归零。", "14"),
            ("h_phys.u03.t08.s1", "若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为？", "0.5 mg"),
            ("h_phys.u03.t08.s1", "若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为？", "0.05 N"),
            ("h_phys.u01.t09.s1", "x-t 图像的斜率表示速度，v-t 图像的面积表示位移。", "14"),
            ("h_phys.u11.t01.s1", "中性面磁通量最大但电动势为零；垂直中性面则相反，磁通量为零但电动势最大。", "14"),
        ):
            safe_spec = _make_spec(
                subject_id="h_phys",
                atlas_kc_id=kid,
                stem_zh=safe_txt,
                final_answer=safe_ans,
                symbolic_proof_mode="rubric_and_audit",
            )
            rep_safe = run_quality_gate(items=[safe_spec], stages=("QG-7",), check_source_slices=False, full_symbolic=False)
            assert rep_safe.passed is True, f"False positive on {safe_txt!r}: {rep_safe.to_dict()}"


# ===========================================================================
# 7. INV-7: source_slices Permanent Whitelist Gate (ZERO Exemptions!)
# ===========================================================================
class TestInv7SourceSlicesPermanentGate:
    def test_inv7_has_zero_exemptions_and_rejects_epmc_gh_and_cross_discipline(self, tmp_path: Path) -> None:
        assert INVARIANT_BASELINE_EXEMPTIONS["INV-7"] == frozenset()

        for sid in ALL_10_SUBJECTS:
            wl_book = sorted(SOURCE_SLICE_BOOK_WHITELIST[sid])[0]
            rows = [{"sub_kc_id": f"{sid}.u01.t01.s1", "subject_id": sid, "book_id": wl_book, "rank": 1}]
            if sid == "h_phys":
                rows.append({"sub_kc_id": "h_phys.u01.t01.s2", "subject_id": "h_phys", "book_id": "epmc_12345", "rank": 2})
            if sid == "h_math":
                rows.append({"sub_kc_id": "h_math.u01.t01.s2", "subject_id": "h_math", "book_id": "gh_98765", "rank": 2})
            if sid == "j_chem":
                rows.append({"sub_kc_id": "j_chem.u01.t01.s2", "subject_id": "j_chem", "book_id": "wiki_h_bio_07", "rank": 2})
            with gzip.open(tmp_path / f"{sid}.jsonl.gz", "wt", encoding="utf-8") as fh:
                for r in rows:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")

        violations = check_inv7_source_slices(source_slices_dir=tmp_path)
        codes = {v.code for v in violations}
        assert "forbidden_external_book_id" in codes
        assert "non_whitelisted_book_id" in codes
        assert len(violations) == 3

        # Even with respect_baseline_exemptions=True, INV-7 MUST hard-block!
        rep = run_quality_gate(
            items=[],
            stages=("QG-7",),
            check_source_slices=True,
            source_slices_dir=tmp_path,
            respect_baseline_exemptions=True,
            full_symbolic=False,
        )
        assert rep.passed is False
        assert rep.stages["QG-7"].passed is False

    def test_live_all_10_source_slices_have_zero_epmc_gh_and_100pct_whitelist(self) -> None:
        violations = check_inv7_source_slices()
        assert violations == [], f"Live source_slices contamination detected: {violations[:10]}"

    def test_audit_script_dynamically_counts_epmc_and_gh_rows(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import scripts.audit_mastery_all10 as audit_mod

        sdir = tmp_path / "source_slices"
        sdir.mkdir(parents=True)
        for sid in ALL_10_SUBJECTS:
            wl_book = sorted(SOURCE_SLICE_BOOK_WHITELIST[sid])[0]
            rows = [{"sub_kc_id": f"{sid}.u01.t01.s1", "book_id": wl_book}]
            if sid == "h_phys":
                rows.append({"sub_kc_id": "h_phys.u01.t01.s2", "book_id": "epmc_999"})
                rows.append({"sub_kc_id": "h_phys.u01.t01.s3", "book_id": "gh_888"})
            with gzip.open(sdir / f"{sid}.jsonl.gz", "wt", encoding="utf-8") as fh:
                for r in rows:
                    fh.write(json.dumps(r) + "\n")

        monkeypatch.setattr(audit_mod, "_OFFLINE_PACKS_DIR", tmp_path)
        collector = audit_mod.AuditCollector()
        audit_mod.audit_l8_source_slices(collector)
        assert collector.l8_epmc_count == 1
        assert collector.l8_gh_count == 1


# ===========================================================================
# 8. L11 kit_v2 Formula Fixes & SymPy Proof of Half-Deflection Exactness
# ===========================================================================
class TestKitV2FormulaFixes:
    def test_half_deflection_kirchhoff_sympy_proof_and_html_formula(self) -> None:
        # Symbolic proof from exact KVL/KCL circuit equations:
        # Step 1 (S2 open): Ig = E / (R1 + Rg)
        # Step 2 (S2 closed, R2 in parallel with Rg):
        #   R_par = R2 * Rg / (R2 + Rg)
        #   I_total = E / (R1 + R_par)
        #   I_galv = I_total * (R2 / (R2 + Rg))
        # Exact half-deflection condition I_galv == Ig / 2:
        E, R1, Rg, R2 = sp.symbols("E R1 Rg R2", positive=True)
        Ig = E / (R1 + Rg)
        R_par = R2 * Rg / (R2 + Rg)
        I_galv = (E / (R1 + R_par)) * (R2 / (R2 + Rg))
        sols = sp.solve(sp.Eq(I_galv, Ig / 2), R2)
        assert len(sols) == 1
        exact_r2 = sp.simplify(sols[0])
        assert sp.simplify(exact_r2 - (R1 * Rg) / (R1 + Rg)) == 0
        # Confirm that the erroneous (R1*Rg)/(R1+2*Rg) does NOT achieve half deflection!
        wrong_r2 = (R1 * Rg) / (R1 + 2 * Rg)
        assert sp.simplify(I_galv.subs(R2, wrong_r2) / Ig - sp.Rational(1, 2)) != 0

        # Confirm rendered kit_v2 HTML implements the exact Kirchhoff solution
        html = render_visualizer_template("phys_wheatstone_halfdeflect_v1")
        assert "(r1*rx)/(r1+rx)" in html
        assert "0.5*rx" not in html
        assert "((r1+rx)*rv)/(r1*(rv+rx)+rv*rx)" in html

    def test_thermo_pv_pep_sign_convention_and_other_kit_v2_fixes(self) -> None:
        thermo_html = render_visualizer_template("phys_thermo_pv_ideal_gas_v1")
        assert "ΔU = W内 + Q" in thermo_html
        assert "人教版" in thermo_html

        rod_html = render_visualizer_template("phys_em_rod_coupled_v1")
        assert "(10*B/R)" not in rod_html
        assert "10/Math.max(0.1,B)" in rod_html

        trig_html = render_visualizer_template("hmath_trig_wave_v1")
        assert "真实右移" in trig_html
        assert "真实左移" in trig_html

        gas_html = render_visualizer_template("jchem_gas_apparatus_v1")
        assert "var(--muted)" not in gas_html


# ===========================================================================
# 9. L1 Visualizer Binding Live Repository Verification
# ===========================================================================
class TestL1VisualizerBindingsFixed:
    def test_h_phys_j_chem_j_math_misbindings_eliminated(self) -> None:
        subjects_dir = _ATLAS_DIR / "subjects"

        def _bindings(rel: str) -> list[tuple[str, str]]:
            data = json.loads((subjects_dir / rel).read_text(encoding="utf-8"))
            return [
                (str(sk["sub_kc_id"]), str((sk.get("visualizer_binding") or {}).get("template_id", "")))
                for sk in data.get("sub_kcs", [])
            ]

        u01 = _bindings("h_phys/units/u01.json")
        assert len(u01) == 33
        assert all(tid == "phys_kinematics_chase_vt_v1" for _, tid in u01)
        assert all(tid != "phys_conveyor_plank_v1" for _, tid in u01)

        u05 = _bindings("h_phys/units/u05.json")
        assert all(tid != "phys_kinematics_chase_vt_v1" for _, tid in u05)

        u11 = _bindings("h_phys/units/u11.json")
        assert all(tid != "phys_wheatstone_halfdeflect_v1" for _, tid in u11)

        u13 = _bindings("h_phys/units/u13.json")
        assert all(tid != "phys_collision_mom_energy_v1" for _, tid in u13)

        jc_u02 = _bindings("j_chem/units/u02.json")
        assert all(tid != "jchem_water_electrolysis_lab_v1" for _, tid in jc_u02)

        jm_u02 = dict(_bindings("j_math/units/u02.json"))
        assert jm_u02["j_math.u02.t01.s1"] == "math_solid_net_view_v1"


# ===========================================================================
# 10. Baseline Exemption Registry Behavior & Boost 2 Physics Zero-Exemption Gate
# ===========================================================================
class TestBaselineExemptionBehavior:
    def test_exempt_subject_warns_when_respected_and_blocks_when_strict(self) -> None:
        # Use an uncleaned subject still in the baseline exemption list (h_bio until Boost 5)
        bad_spec = _make_spec(
            subject_id="h_bio",
            atlas_kc_id="h_bio.u01.t01.s1",
            final_answer="A",
            symbolic_proof_mode="rubric_and_audit",
        )

        # Strict mode (respect_baseline_exemptions=False): hard-blocks!
        strict_rep = run_quality_gate(
            items=[bad_spec],
            stages=("QG-7",),
            check_source_slices=False,
            respect_baseline_exemptions=False,
            full_symbolic=False,
        )
        assert strict_rep.passed is False

        # Baseline-exemption mode: uncleaned subject emits warning instead of blocking
        exempt_rep = run_quality_gate(
            items=[bad_spec],
            stages=("QG-7",),
            check_source_slices=False,
            respect_baseline_exemptions=True,
            full_symbolic=False,
        )
        assert exempt_rep.passed is True
        assert any("[EXEMPT-BASELINE]" in w for w in exempt_rep.stages["QG-7"].warnings)

    def test_cleaned_physics_subjects_have_zero_exemptions_and_hard_block(self) -> None:
        for inv_id in ("INV-1", "INV-2", "INV-3", "INV-4", "INV-5", "INV-6", "INV-7"):
            assert is_invariant_exempt(inv_id, "h_phys") is False, f"{inv_id} must NOT exempt h_phys"
            assert is_invariant_exempt(inv_id, "j_phys") is False, f"{inv_id} must NOT exempt j_phys"

        for sid, kid in (("h_phys", "h_phys.u01.t01.s1"), ("j_phys", "j_phys.u01.t01.s1")):
            bad_spec = _make_spec(
                subject_id=sid,
                atlas_kc_id=kid,
                final_answer="A",
                symbolic_proof_mode="rubric_and_audit",
            )
            rep = run_quality_gate(
                items=[bad_spec],
                stages=("QG-7",),
                check_source_slices=False,
                respect_baseline_exemptions=True,
                full_symbolic=False,
            )
            assert rep.passed is False, f"{sid} must hard-block even when respect_baseline_exemptions=True"
            assert not any("[EXEMPT-BASELINE]" in w for w in rep.stages["QG-7"].warnings)


# ===========================================================================
# 11. Boost 2 Physics Axiom Redlines & Live Dual-Stage Physics Zero-Violation Gate
# ===========================================================================
class TestBoost2PhysicsHardBlockAndRedlines:
    def test_physics_axiom_redline_rules_block_false_and_allow_negated(self) -> None:
        false_cases = [
            ("h_phys", "h_phys.u07.t01.s1", "并联电路中各支路电流与电阻成正比，阻值越大分流越大。", "h_phys_parallel_current_proportional"),
            ("j_phys", "j_phys.u10.t03.s1", "并联支路按电阻正比分流，所以大电阻电流更大。", "h_phys_parallel_current_proportional"),
            ("h_phys", "h_phys.u04.t04.s1", "物体做圆周运动时，用 $v$-$t$ 图像面积算位移即可。", "h_phys_circular_vt_area_disp"),
            ("h_phys", "h_phys.u06.t07.s3", "充电后断开电源后电容器两极板间电压不变。", "h_phys_cap_disconnected_u_const"),
            ("h_phys", "h_phys.u09.t02.s1", "质点从端点出发经 T/2 后位移一定为 0。", "h_phys_shm_endpoint_half_t_zero"),
            ("j_phys", "j_phys.u09.t02.s1", "温度越高的物体含有热量越多。", "j_phys_contains_heat"),
            ("j_phys", "j_phys.u07.t13.s3", "密度计刻度上大下小，上密下疏。", "j_phys_hydrometer_scale_inverted"),
            ("j_phys", "j_phys.u06.t05.s3", "单摆摆至最高点时若外力突然消失，小球将做匀速直线运动。", "j_phys_pendulum_top_uniform_motion"),
            ("j_phys", "j_phys.u06.t06.s3", "汽车头枕在急刹车时防止乘客头部向前撞击。", "j_phys_headrest_braking_forward"),
            ("j_phys", "j_phys.u07.t07.s1", "立在河床淤泥中的桥墩受到浮力作用。", "j_phys_pier_buoyancy"),
        ]
        for sid, kid, bad_txt, expected_code in false_cases:
            spec = _make_spec(
                subject_id=sid,
                atlas_kc_id=kid,
                stem_zh=bad_txt,
                final_answer="14",
                symbolic_proof_mode="rubric_and_audit",
            )
            rep = run_quality_gate(
                items=[spec],
                stages=("QG-7",),
                check_source_slices=False,
                respect_baseline_exemptions=True,
                full_symbolic=False,
            )
            assert rep.passed is False, f"Expected {expected_code} to hard-block {sid}: {bad_txt!r}"
            assert any(expected_code in e for e in rep.stages["QG-7"].errors), rep.stages["QG-7"].errors

        safe_cases = [
            ("h_phys", "h_phys.u07.t01.s1", "并联电路中各支路电流与电阻成反比，切忌误以为并联正比分流。"),
            ("h_phys", "h_phys.u06.t07.s3", "断开电源后电容器电荷量 $Q$ 保持不变，极板间电压随电容变化。"),
            ("j_phys", "j_phys.u09.t02.s1", "热量是过程量，不能说物体含有热量。"),
            ("j_phys", "j_phys.u07.t13.s3", "密度计刻度上小下大、上疏下密，切忌误以为密度计刻度上大下小。"),
            ("j_phys", "j_phys.u06.t05.s3", "单摆到达最高点时瞬时速度为零，若此时外力突然消失将保持静止。"),
            ("j_phys", "j_phys.u07.t07.s1", "桥墩底部埋入河床不受水向上的压力，因此不是受到浮力。"),
        ]
        for sid, kid, safe_txt in safe_cases:
            spec = _make_spec(
                subject_id=sid,
                atlas_kc_id=kid,
                stem_zh=safe_txt,
                final_answer="14",
                symbolic_proof_mode="rubric_and_audit",
            )
            rep = run_quality_gate(
                items=[spec],
                stages=("QG-7",),
                check_source_slices=False,
                respect_baseline_exemptions=True,
                full_symbolic=False,
            )
            assert rep.passed is True, f"False positive on {sid} {safe_txt!r}: {rep.stages['QG-7'].errors}"

    def test_live_physics_l3_l4_l5_l6_l7_zero_invariant_violations(self) -> None:
        import scripts.audit_mastery_all10 as audit_mod

        orig_subjects = audit_mod.ALL_10_SUBJECTS
        try:
            audit_mod.ALL_10_SUBJECTS = ("h_phys", "j_phys")
            collector = audit_mod.AuditCollector()
            audit_mod.audit_l3_banks(collector)
            # L4 variants (h_phys_part01.jsonl.gz)
            vpath = _ATLAS_DIR / "offline_packs" / "variants" / "h_phys_part01.jsonl.gz"
            with gzip.open(vpath, "rt", encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, start=1):
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    spec = row.get("spec") if isinstance(row.get("spec"), dict) else row
                    kid = str(row.get("sub_kc_id") or spec.get("sub_kc_id") or f"line:{lineno}")
                    uid = audit_mod._extract_unit_id("h_phys", kid, row.get("unit_id") or spec.get("unit_id"))
                    audit_mod._audit_problem_spec(
                        collector,
                        subject_id="h_phys",
                        layer="L4_variants",
                        unit_id=uid,
                        item_id=f"{kid}#{lineno}",
                        spec=spec,
                    )
            audit_mod.audit_l5_boss(collector)
            audit_mod.audit_l6_feynman(collector)
            audit_mod.audit_l7_trees(collector)
            audit_mod.audit_l8_source_slices(collector)
            audit_mod.finalize_cross_item_checks(collector)
        finally:
            audit_mod.ALL_10_SUBJECTS = orig_subjects

        assert collector.tickets_by_subject["h_phys"] == [], (
            f"h_phys has {len(collector.tickets_by_subject['h_phys'])} tickets: "
            f"{collector.tickets_by_subject['h_phys'][:5]}"
        )
        assert collector.tickets_by_subject["j_phys"] == [], (
            f"j_phys has {len(collector.tickets_by_subject['j_phys'])} tickets: "
            f"{collector.tickets_by_subject['j_phys'][:5]}"
        )

    def test_live_physics_feynman_and_trees_redline_spotcheck(self) -> None:
        # Full INV-4 / INV-5 / INV-6 verification on ALL physics L6 feynman fields (including
        # top3_pitfalls_zh[].tip_zh) and ALL L7 trees fields (including step_branches,
        # misconception_socratic_branches[].socratic_zh, and misconception_index), plus 100%
        # synchronization of L7 step_branch_index & misconception_index.
        for sid in ("h_phys", "j_phys"):
            for layer in ("feynman", "trees"):
                pack = _ATLAS_DIR / "offline_packs" / layer / f"{sid}.jsonl.gz"
                with gzip.open(pack, "rt", encoding="utf-8") as fh:
                    for line in fh:
                        if not line.strip():
                            continue
                        row = json.loads(line)
                        kid = str(row.get("sub_kc_id") or "")
                        parts = kid.split(".")
                        uid = f"{parts[0]}.{parts[1]}" if len(parts) >= 2 else ""
                        texts: list[tuple[str, str]] = []
                        if layer == "feynman":
                            for k in ("intuition_30s_zh", "why_invent_zh", "boundary_counterexample_zh"):
                                if row.get(k):
                                    texts.append((k, str(row[k])))
                            for pi, pit in enumerate(row.get("top3_pitfalls_zh") or []):
                                if isinstance(pit, dict) and pit.get("tip_zh"):
                                    texts.append((f"top3_pitfalls_zh[{pi}].tip_zh", str(pit["tip_zh"])))
                        else:
                            sbs = row.get("step_branches") or []
                            mbs = row.get("misconception_socratic_branches") or []
                            expected_sb_idx = {str(b["step_id"]): b for b in sbs}
                            expected_mi_idx = {str(b["code"]): b for b in mbs}
                            assert row.get("step_branch_index") == expected_sb_idx, (
                                f"trees/{sid} {kid}: step_branch_index out of sync with step_branches"
                            )
                            assert row.get("misconception_index") == expected_mi_idx, (
                                f"trees/{sid} {kid}: misconception_index out of sync with misconception_socratic_branches"
                            )
                            for idx, sb in enumerate(sbs):
                                for k in ("why_this_step_zh", "everyday_analogy_zh"):
                                    if sb.get(k):
                                        texts.append((f"sb[{idx}].{k}", str(sb[k])))
                            for idx, mb in enumerate(mbs):
                                if mb.get("socratic_zh"):
                                    texts.append((f"mb[{idx}].socratic_zh", str(mb["socratic_zh"])))
                            for code, mb in (row.get("misconception_index") or {}).items():
                                if isinstance(mb, dict) and mb.get("socratic_zh"):
                                    texts.append((f"mi[{code}].socratic_zh", str(mb["socratic_zh"])))

                        v_inv4 = check_inv4_statutory_constants(texts, subject_id=sid, item_id=kid)
                        assert v_inv4 == [], f"INV-4 {layer}/{sid} {kid}: {v_inv4}"
                        v_inv5 = check_text_gibberish_and_placeholders(texts, subject_id=sid, item_id=kid)
                        assert v_inv5 == [], f"INV-5 {layer}/{sid} {kid}: {v_inv5}"
                        v_inv6 = check_inv6_cross_unit_and_redlines(
                            texts,
                            subject_id=sid,
                            unit_id=uid,
                            item_id=kid,
                            check_cross_unit=True,
                        )
                        assert v_inv6 == [], f"INV-6 {layer}/{sid} {kid}: {v_inv6}"

    def test_boost2_l6_l7_p0_runtime_regression_and_extended_redlines(self) -> None:
        from deeptutor.learning.atlas import offline_tutor_store as ots

        # 1. Trailing-contrast negation (`，不是...`) MUST NOT pardon an affirmative P0 false claim!
        trailing_contrast_bad = [
            ("h_phys", "h_phys.u10.t04.s1", "偏向角θ是弦切角的一半，不是直接等于弦切角。", "h_phys_deflection_half_chord"),
            ("h_phys", "h_phys.u08.t07.s3", "弹簧弹力做功与弹性势能变化同号，不是反号。", "h_phys_elastic_pe_same_sign"),
            ("h_phys", "h_phys.u05.t09.s1", "物理图像中，$x$-$t$图面积表示位移，$F$-$L$图面积表示功。", "h_phys_xt_area_displacement"),
            ("h_phys", "h_phys.u07.t06.s4", "换挡后必须短接调零，红表笔接正极。", "h_phys_ohmmeter_red_positive"),
            ("h_phys", "h_phys.u04.t04.s1", "皮带传动的两轮角速度相等，同轴两轮边缘线速度相等。", "h_phys_belt_same_omega"),
            ("h_phys", "h_phys.u07.t04.s1", "改装电流表时，串联一个电阻，量程增大。", "h_phys_ammeter_series_resistor"),
            ("h_phys", "h_phys.u11.t02.s2", "计算焦耳热时用平均值，计算电容耐压时用有效值。", "h_phys_ac_heat_avg_or_peak"),
            ("h_phys", "h_phys.u11.t02.s2", "计算电容耐压时应使用有效值。", "h_phys_ac_cap_breakdown_eff_or_avg"),
            ("h_phys", "h_phys.u04.t02.s1", "初速度越大落地越快，与水平位移成正比。", "h_phys_projectile_v0_faster_land"),
            ("h_phys", "h_phys.u10.t08.s2", "计算磁通量时，线圈平面与磁场夹角的余弦值要正确代入。", "h_phys_flux_cos_plane_angle"),
            ("h_phys", "h_phys.u13.t02.s4", "增大光强能提高最大初动能。", "h_phys_photoelectric_intensity_ek"),
            ("j_phys", "j_phys.u01.t04.s1", "$s$-$t$ 图的水平线表示匀速运动。", "j_phys_st_horiz_uniform"),
            ("j_phys", "j_phys.u03.t05.s2", "量筒俯视读数会偏小，仰视读数会偏大。", "j_phys_grad_cyl_parallax_inverted"),
            ("j_phys", "j_phys.u03.t06.s2", "读温度计零下刻度时，要从下往上数并加负号。", "j_phys_below_zero_count_up"),
            ("j_phys", "j_phys.u02.t05.s2", "想象超声波清洗，次声波碎石。", "j_phys_infrasound_lithotripsy"),
            ("j_phys", "j_phys.u08.t05.s3", "杠杆平衡时两端必须同侧同向施力。", "j_phys_lever_same_side_same_dir"),
            ("j_phys", "j_phys.u08.t04.s3", "存在摩擦时机械能不再守恒，总能量会减少。", "j_phys_total_energy_decreases"),
            ("j_phys", "j_phys.u04.t09.s1", "当 $f<u<2f$ 时成像是倒立缩小的实像。", "j_phys_lens_f_2f_diminished"),
            ("j_phys", "j_phys.u09.t05.s1", "先计算冷水和热水各自含有的热量。", "j_phys_contains_heat"),
        ]
        for sid, kid, bad_txt, expected_code in trailing_contrast_bad:
            vs = check_inv6_cross_unit_and_redlines(
                [("probe", bad_txt)],
                subject_id=sid,
                unit_id=".".join(kid.split(".")[:2]),
                item_id=kid,
                check_cross_unit=False,
            )
            assert any(v.code == expected_code for v in vs), (
                f"Expected {expected_code} to block {bad_txt!r}, got {vs}"
            )

        # True pitfall warnings & valid statements MUST still pass cleanly
        safe_l6_l7_cases = [
            ("h_phys", "h_phys.u10.t04.s1", "切忌误以为偏向角是弦切角的一半，实际上偏向角等于弦切角的2倍。"),
            ("h_phys", "h_phys.u11.t02.s1", "你认为中性面处感应电动势最大，但这是错的。"),
            ("h_phys", "h_phys.u07.t11.s1", "改装电流表应并联分流电阻、改装电压表应串联分压电阻。"),
            ("j_phys", "j_phys.u09.t02.s1", "某同学说：“100°C 的沸水含有很多热量。”"),
        ]
        for sid, kid, safe_txt in safe_l6_l7_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("probe", safe_txt)],
                subject_id=sid,
                unit_id=".".join(kid.split(".")[:2]),
                item_id=kid,
                check_cross_unit=False,
            )
            assert vs == [], f"Unexpected false positive on {safe_txt!r}: {vs}"

        # 2. Live offline_tutor_store runtime lookup verifies repaired L6 cards & L7 misconception_index
        ots.clear_caches()
        card_s2 = ots.get_feynman_card("h_phys.u03.t08.s2")
        assert card_s2 is not None
        assert "弹簧弹力会立即消失" not in card_s2["top3_pitfalls_zh"][0]["tip_zh"]
        assert "保持不变" in card_s2["top3_pitfalls_zh"][0]["tip_zh"]

        br_s3 = ots.get_misconception_branch("h_phys.u03.t08.s3", "hp_spring_vs_rope_cut")
        assert br_s3 is not None
        assert "实际上弹簧弹力会突变至零" not in br_s3["socratic_zh"]
        assert "绝不能突变至零" in br_s3["socratic_zh"]

        br_u10 = ots.get_misconception_branch("h_phys.u10.t04.s1", "hp_mag_circle_center_geom_err")
        assert br_u10 is not None
        assert "偏向角θ是弦切角的一半" not in br_u10["socratic_zh"]
        assert "2 倍" in br_u10["socratic_zh"]

        br_cap = ots.get_misconception_branch("h_phys.u07.t09.s3", "hp_cap_const_q_vs_u")
        assert br_cap is not None
        assert "误以为断开电源后电压不变；实际上断开电源后极板电荷量 $Q$ 不变" in br_cap["socratic_zh"]

        br_u10_rod = ots.get_misconception_branch("h_phys.u10.t13.s2", "hp_inelastic_loss_err")
        assert br_u10_rod is not None
        assert "完全非弹性碰撞" not in br_u10_rod["socratic_zh"]

        card_vm = ots.get_feynman_card("h_phys.u07.t03.s3")
        assert card_vm is not None
        assert "串联分压大电阻" in card_vm["top3_pitfalls_zh"][0]["tip_zh"]

        reg = get_atlas_registry()
        spec_u07 = reg.get_sub_kc_bank_spec("h_phys.u07.t04.s1", seed=2)
        assert spec_u07 is not None
        assert "改装电流表时，串联一个电阻" not in spec_u07.stem_zh
        assert all("改装电流表时，串联" not in st.why_zh for st in spec_u07.steps)

    def test_boost2_review_extended_physics_redlines_and_inv5_corruptions(self) -> None:
        # Positive triggers for all 15 new physics axiom redlines
        extended_bad = [
            ("h_phys", "h_phys.u05.t01.s3", "静摩擦力一定不做功，滑动摩擦力做负功。", "h_phys_static_friction_never_works"),
            ("h_phys", "h_phys.u07.t03.s3", "改装电压表时需并联一个大阻值电阻。", "h_phys_voltmeter_parallel_resistor"),
            ("h_phys", "h_phys.u04.t04.s1", "同轴传动两轮的边缘线速度相等。", "h_phys_coaxial_same_linear_v"),
            ("h_phys", "h_phys.u04.t08.s2", "轻绳最高点拉力为 $T = m(g - v^2/R)$。", "h_phys_top_rope_tension_inverted"),
            ("h_phys", "h_phys.u06.t01.s2", "电场中场强方向指向正电荷、远离负电荷。", "h_phys_efield_toward_positive"),
            ("h_phys", "h_phys.u12.t08.s2", "闭合循环过程气体对外做的净功为零。", "h_phys_closed_cycle_zero_net_work"),
            ("h_phys", "h_phys.u12.t08.s1", "理想气体等压膨胀导致温度降低、内能减少。", "h_phys_isobaric_expansion_cools"),
            ("j_phys", "j_phys.u05.t08.s2", "水在 0°C 到 4°C 之间密度随温度升高而减小。", "j_phys_water_0_to_4_density_decreases"),
            ("h_phys", "h_phys.u13.t06.s3", "半衰期剩余质量公式为 m = m_0^{t/\\tau}。", "h_phys_half_life_missing_half"),
            ("h_phys", "h_phys.u11.t05.s4", "电流互感器副线圈少匝用于测量大电流。", "h_phys_current_transformer_fewer_secondary"),
            ("h_phys", "h_phys.u13.t03.s3", "电子质量较小，故德布罗意波长比质子短。", "h_phys_electron_shorter_debroglie"),
            ("j_phys", "j_phys.u04.t11.s3", "放入近视眼镜片后应把光屏向前移动。", "j_phys_myopia_screen_forward"),
            ("j_phys", "j_phys.u02.t04.s1", "医院 B 超超声波检查利用了超声波的能量传递特性。", "j_phys_b_ultrasound_energy_only"),
            ("j_phys", "j_phys.u11.t10.s1", "家庭电路顺序为进户线→电能表→保险装置→总开关。", "j_phys_household_fuse_before_main_switch"),
            ("j_phys", "j_phys.u12.t06.s1", "激光在光导纤维中的波速恒定为 c = 3×10^8 m/s。", "j_phys_fiber_speed_equals_c"),
        ]
        for sid, kid, bad_txt, expected_code in extended_bad:
            spec = _make_spec(
                subject_id=sid,
                atlas_kc_id=kid,
                stem_zh=bad_txt,
                final_answer="14",
                symbolic_proof_mode="rubric_and_audit",
            )
            rep = run_quality_gate(
                items=[spec],
                stages=("QG-7",),
                check_source_slices=False,
                respect_baseline_exemptions=True,
                full_symbolic=False,
            )
            assert rep.passed is False, f"Expected {expected_code} to hard-block {sid}: {bad_txt!r}"
            assert any(expected_code in e for e in rep.stages["QG-7"].errors), rep.stages["QG-7"].errors

        # Positive triggers for INV-5 corruption detectors (overline numeric leak, control-char, single-char slice)
        from deeptutor.learning.atlas.invariants import check_inv5_spec

        inv5_bad = [
            (r"测得 $\overline{40} = 40\text{ cm}$。", "latex_overline_numeric_leak"),
            ("逃逸功 $W_0 = h u_0$ 与 $\rho S$。", "control_char_latex_corruption"),
            ("若在「玻」中，「罩」属于哪种减弱噪声的途径？", "single_char_quote_slice_corruption"),
        ]
        for bad_txt, expected_code in inv5_bad:
            spec = _make_spec(
                subject_id="h_phys",
                atlas_kc_id="h_phys.u08.t05.s2",
                stem_zh=bad_txt,
                final_answer="14",
                symbolic_proof_mode="rubric_and_audit",
            )
            vs = check_inv5_spec(spec)
            assert any(v.code == expected_code for v in vs), (expected_code, vs)

    def test_physics_unseen_transfer_and_boss_quality_gates(self) -> None:
        from collections import Counter
        import re

        from deeptutor.learning.atlas import AtlasRegistry
        from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak
        from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
        from deeptutor.services.practice.step_scaffold_runtime import _normalize_raw_transfer_entry

        reason_set = {
            v["reason_zh"].strip()
            for v in MISCONCEPTION_TAXONOMY.values()
            if isinstance(v, dict) and v.get("reason_zh")
        }

        # 1. Physics L3 unseen_transfer: 0 duplicate stems/option-sets, 0 verbatim reason_zh distractors, 0 spoilers
        ut_stems: Counter[str] = Counter()
        ut_opt_sets: Counter[tuple[str, ...]] = Counter()
        for sid in ("h_phys", "j_phys"):
            for uf in sorted((_ATLAS_DIR / "banks" / sid).glob("u*.json")):
                payload = json.loads(uf.read_text(encoding="utf-8"))
                for raw in payload["specs"]:
                    kid = str(raw["sub_kc_id"])
                    ut = raw.get("unseen_transfer") or {}
                    st = str(ut.get("stem_zh") or "").strip()
                    assert st, f"Empty unseen_transfer stem on {kid}"
                    ut_stems[st] += 1
                    fopts = ut.get("final_options") or []
                    if fopts:
                        texts = [str(o.get("text") or o.get("text_zh") or "").strip() for o in fopts]
                        assert not any(t in reason_set for t in texts), (
                            f"Verbatim taxonomy reason_zh distractor in {kid}.unseen_transfer.final_options"
                        )
                        ut_opt_sets[tuple(sorted(texts))] += 1
                    for step in ut.get("steps") or []:
                        opts = step.get("options") or {}
                        vals = (
                            list(opts.values())
                            if isinstance(opts, dict)
                            else [o.get("text", "") if isinstance(o, dict) else str(o) for o in opts]
                        )
                        assert not any(str(v).strip() in reason_set for v in vals), (
                            f"Verbatim taxonomy reason_zh distractor in {kid}.unseen_transfer.{step.get('step_id')}"
                        )
                    norm = _normalize_raw_transfer_entry(ut, atlas_kc_id=kid, subject_id=sid)
                    assert norm is not None, f"Failed normalizing unseen_transfer for {kid}"
                    for s_obj in norm.steps:
                        if s_obj.answer_type == "choice" and s_obj.options:
                            if isinstance(s_obj.options, dict):
                                ks = list(s_obj.options.keys())
                                txts = [str(s_obj.options[k]) for k in ks]
                                cidx = ks.index(s_obj.expected_answer) if s_obj.expected_answer in ks else None
                            else:
                                txts = [str(o) for o in s_obj.options]
                                cidx = None
                            assert not detect_option_spoiler_leak(
                                txts, cidx if cidx is not None else -1, lang="zh"
                            ), f"Spoiler leak in {kid}.unseen_transfer.{s_obj.step_id}"

        assert all(c == 1 for c in ut_stems.values()), [k for k, c in ut_stems.items() if c > 1][:5]
        assert all(c == 1 for c in ut_opt_sets.values()), [k for k, c in ut_opt_sets.items() if c > 1][:5]

        # 2. Physics L5 Boss: 0 boilerplate steps, 0 stripped math, s1 max repeat <= 2, balanced s3 keys
        for sid in ("h_phys", "j_phys"):
            bp = _ATLAS_DIR / "offline_packs" / "boss" / f"{sid}.jsonl.gz"
            rows = [json.loads(line) for line in gzip.open(bp, "rt", encoding="utf-8") if line.strip()]
            s1_counts: Counter[str] = Counter()
            s3_keys: Counter[str] = Counter()
            for r in rows:
                sp = r["spec"]
                stem = str(sp["stem_zh_template"])
                assert not re.search(r"无/无|作-拟合|与、关系|及/计算", stem), f"Stripped math in {r['boss_id']}: {stem}"
                blob = json.dumps(sp, ensure_ascii=False)
                assert "跳过受力与物理过程分析" not in blob, f"Generic boilerplate in {r['boss_id']}"
                s1_counts[sp["steps"][0]["prompt_zh"]] += 1
                s3_keys[sp["steps"][2]["expected_answer"]] += 1
            assert max(s1_counts.values()) <= 2, f"Boss s1 prompt over-repeated in {sid}: {s1_counts.most_common(3)}"
            assert set(s3_keys.keys()) == {"A", "B", "C", "D"}, f"Unbalanced Boss s3 keys in {sid}: {s3_keys}"
            assert max(s3_keys.values()) / len(rows) <= 0.45, f"Skewed Boss s3 keys in {sid}: {s3_keys}"

        # 3. Targeted P0 regression assertions on repaired specs
        reg = AtlasRegistry()
        inst_op = reg.get_sub_kc_bank_spec("h_phys.u08.t05.s2", seed=0)
        assert inst_op is not None and r"\overline{OP}" in inst_op.stem_zh
        assert not re.search(r"\\overline\{\d+\}", inst_op.stem_zh)

        inst_disc = reg.get_sub_kc_bank_spec("h_phys.u04.t04.s3", seed=0)
        assert inst_disc is not None and "最大" in inst_disc.stem_zh and "最小" not in inst_disc.stem_zh

        inst_pow = reg.get_sub_kc_bank_spec("j_phys.u11.t02.s3", seed=0)
        assert inst_pow is not None and "}}" not in inst_pow.stem_zh and "{{" not in inst_pow.stem_zh

    def test_boost2_deep_review_clause_guard_20_redlines_and_runtime_regressions(self) -> None:
        from deeptutor.learning.atlas import offline_tutor_store as ots
        from deeptutor.learning.atlas.invariants import check_inv5_spec

        # 1. Clause-spillover & truth-pivot bypass attacks MUST be blocked
        clause_bypass_cases = [
            ("h_phys", "h_phys.u03.t08.s3", "轻绳不能维持形变，弹簧弹力突变至零。", "h_phys_spring_instant_zero"),
            ("h_phys", "h_phys.u07.t04.s1", "不要忘记受力分析，改装电流表应串联电阻。", "h_phys_ammeter_series_resistor"),
            ("h_phys", "h_phys.u03.t08.s3", "切忌误以为轻绳拉力不变，实际上弹簧弹力突变至零。", "h_phys_spring_instant_zero"),
            ("h_phys", "h_phys.u10.t04.s1", "偏向角θ不是直接等于弦切角，偏向角θ是弦切角的一半。", "h_phys_deflection_half_chord"),
            ("h_phys", "h_phys.u04.t04.s1", "不能忽略阻力，皮带传动的两轮角速度相等。", "h_phys_belt_same_omega"),
        ]
        for sid, kid, bad_txt, expected_code in clause_bypass_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("probe", bad_txt)],
                subject_id=sid,
                unit_id=".".join(kid.split(".")[:2]),
                item_id=kid,
                check_cross_unit=False,
            )
            assert any(v.code == expected_code for v in vs), (
                f"Clause guard bypass on {expected_code}: {bad_txt!r} -> {vs}"
            )

        # 2. All 20 new physics-only redlines MUST block affirmative false statements
        new_20_bad = [
            ("h_phys", "h_phys.u10.t02.s2", "在非匀强磁场中，洛伦兹力可能做功。", "h_phys_lorentz_does_work"),
            ("h_phys", "h_phys.u09.t08.s3", "必须明确光是从光疏介质射向光密介质，因为只有在这种情况下才可能涉及全反射。", "h_phys_tir_sparse_to_dense"),
            ("h_phys", "h_phys.u09.t03.s3", "混淆物理图像斜率与面积含义，例如将 $v$-$t$ 图像面积误认为位移。", "h_phys_vt_area_not_displacement"),
            ("h_phys", "h_phys.u09.t03.s3", "速度-时间图面积代表行驶距离，但不能将面积直接视为位移。", "h_phys_vt_area_not_displacement"),
            ("h_phys", "h_phys.u04.t01.s3", "计算最短航程是因为顺着水流渡河航程最短。", "h_phys_downstream_shortest_crossing"),
            ("h_phys", "h_phys.u03.t06.s3", "坐电梯时，向上加速时感觉重，向下减速时感觉轻。", "h_phys_down_decel_light"),
            ("h_phys", "h_phys.u04.t10.s3", "两颗卫星相距最近或最远的周期由周期比的最小公倍数决定。", "h_phys_satellite_catchup_lcm"),
            ("h_phys", "h_phys.u11.t01.s3", "磁通量是穿过磁场的磁力线数量，计算时需要考虑线圈的匝数。", "h_phys_flux_depends_on_turns"),
            ("h_phys", "h_phys.u07.t02.s4", "用游标卡尺量金属丝直径，螺旋测微器量管内径。", "h_phys_caliper_micrometer_swapped"),
            ("h_phys", "h_phys.u13.t04.s3", "估算α粒子散射最近距离，公式为 $d = \\frac{kE}{q^2}$。", "h_phys_alpha_closest_dist_inverted"),
            ("h_phys", "h_phys.u09.t05.s3", "波源停止振动，波传播也会立即停止。", "h_phys_wave_stops_when_source_stops"),
            ("h_phys", "h_phys.u06.t04.s1", "在非均匀电场中，路径选择会影响做功。", "h_phys_nonuniform_efield_path_dependent"),
            ("h_phys", "h_phys.u04.t07.s4", "在临界滑动时，质量较大的物块会先滑动。", "h_phys_turntable_heavier_slides_first"),
            ("h_phys", "h_phys.u02.t06.s3", "绳子拉力是标量，而合力是矢量。", "h_phys_force_is_scalar"),
            ("j_phys", "j_phys.u06.t04.s3", "重力方向始终垂直向下，与斜面无关。", "j_phys_gravity_perp_down"),
            ("j_phys", "j_phys.u12.t05.s2", "发电机是磁生电，电动机是电生磁。", "j_phys_motor_is_elec_to_mag"),
            ("j_phys", "j_phys.u03.t03.s1", "晶体熔化温度不变，而水沸腾时温度会继续上升。", "j_phys_boiling_temp_rises"),
            ("j_phys", "j_phys.u11.t11.s3", "当人体接触火线和零线时，电流通过人体形成回路，导致电流不平衡。", "j_phys_two_wire_rcd_imbalance"),
            ("j_phys", "j_phys.u05.t08.s1", "钢瓶内氧气用去一半后，虽然质量减半，但体积也减半。", "j_phys_oxygen_half_vol_half"),
            ("j_phys", "j_phys.u09.t06.s3", "四冲程发动机每两个冲程完成一次做功。", "j_phys_four_stroke_two_strokes_work"),
            ("j_phys", "j_phys.u11.t03.s3", "两灯泡串联，一个灯泡烧毁，另一灯泡仍能亮。", "j_phys_series_burn_other_lit"),
        ]
        for sid, kid, bad_txt, expected_code in new_20_bad:
            vs = check_inv6_cross_unit_and_redlines(
                [("probe", bad_txt)],
                subject_id=sid,
                unit_id=".".join(kid.split(".")[:2]),
                item_id=kid,
                check_cross_unit=False,
            )
            assert any(v.code == expected_code for v in vs), (
                f"Expected {expected_code} to block {bad_txt!r}, got {vs}"
            )

        # 3. Prompt instruction leak caught by INV-5
        leak_spec = _make_spec(
            subject_id="j_phys",
            atlas_kc_id="j_phys.u10.t03.s2",
            stem_zh="电流表读数时要注意分度值，不要直接剧透具体数值。",
            symbolic_proof_mode="rubric_and_audit",
        )
        assert any(v.code == "prompt_instruction_leak" for v in check_inv5_spec(leak_spec))

        # 4. Live runtime verification of deep-review P0 repairs (L3 + L6 + L7)
        ots.clear_caches()
        c_lorentz = ots.get_feynman_card("h_phys.u10.t02.s2")
        assert c_lorentz is not None and "永远不对带电粒子做功" in c_lorentz["boundary_counterexample_zh"]

        c_alpha = ots.get_feynman_card("h_phys.u13.t04.s3")
        assert c_alpha is not None and r"\frac{kE}{q^2}" not in c_alpha["intuition_30s_zh"]
        assert r"\frac{k q_1 q_2}{E_k}" in c_alpha["intuition_30s_zh"]

        c_mano = ots.get_feynman_card("j_phys.u07.t04.s3")
        assert c_mano is not None and "密度更小的液体" in c_mano["intuition_30s_zh"]

        t_tir = ots.get_step_branch("h_phys.u09.t08.s3", "s1")
        assert t_tir is not None and "光密介质射向光疏介质" in t_tir["why_this_step_zh"]

        t_ox = ots.get_step_branch("j_phys.u05.t08.s1", "s2")
        assert t_ox is not None and "体积也减半" not in t_ox["why_this_step_zh"] and "体积 $V$ 不变" in t_ox["why_this_step_zh"]

        t_rcd = ots.get_step_branch("j_phys.u11.t11.s3", "s2")
        assert t_rcd is not None and "漏电保护器不会跳闸" in t_rcd["why_this_step_zh"]

        t_leak = ots.get_step_branch("j_phys.u10.t03.s2", "s2")
        assert t_leak is not None and "剧透" not in t_leak["everyday_analogy_zh"]

        reg = get_atlas_registry()
        for seed in range(5):
            sp_u09 = reg.get_sub_kc_bank_spec("h_phys.u09.t03.s3", seed=seed)
            assert sp_u09 is not None
            assert "斜率 $k=1$" not in sp_u09.final_answer
            assert "将 $v$-$t$ 图像面积误认为位移" not in json.dumps(sp_u09.model_dump(), ensure_ascii=False)
            sp_exp16 = reg.get_sub_kc_bank_spec("h_phys.u09.t10.s3", seed=seed)
            assert sp_exp16 is not None
            blob16 = json.dumps(sp_exp16.model_dump(), ensure_ascii=False)
            assert "滤光用片" not in blob16 and "简谐运动" not in blob16
            sp_diff = reg.get_sub_kc_bank_spec("h_phys.u09.t11.s2", seed=seed)
            assert sp_diff is not None
            blob_d = json.dumps(sp_diff.model_dump(), ensure_ascii=False)
            assert "双缝干涉实验中，泊松亮斑" not in blob_d and "简谐运动" not in blob_d
