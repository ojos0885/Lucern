"""Permanent CI Gate Tests for STEM Atlas Invariants (INV-1 ~ INV-7),
Template Interpolation LaTeX Protection, Audit Status Quarantine Degradation,
L8 Source Slice Hygiene, L11 kit_v2 Formula Exactness, and L1 Visualizer Bindings.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import re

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

        assert (
            fmt("中点速度 $v_{x/2}$ 与中间时刻速度 $v_{t/2}$", params, params)
            == "中点速度 $v_{x/2}$ 与中间时刻速度 $v_{t/2}$"
        )
        assert (
            fmt("递推关系 $a_{n+1} - a_n = 2^{n-1}$", params, params)
            == "递推关系 $a_{n+1} - a_n = 2^{n-1}$"
        )
        assert (
            fmt("高阶导数 $f^{(k)}(x)$ 与幂次 $x^{m+n}$", params, params)
            == "高阶导数 $f^{(k)}(x)$ 与幂次 $x^{m+n}$"
        )
        assert (
            fmt("势能差 $E_{p1} - E_{p2}$ 且分速度 $v_{x}$", params, params)
            == "势能差 $E_{p1} - E_{p2}$ 且分速度 $v_{x}$"
        )
        assert (
            fmt(
                "温度 $T = {t}\\text{ K}$，长度 ${x}\\text{ m}$，酸常数 $\\text{p}K_a$",
                {"t": 300, "x": 5, "K": 2, "m": 9, "p": 7},
                {"t": 300, "x": 5, "K": 2, "m": 9, "p": 7},
            )
            == "温度 $T = 300\\text{ K}$，长度 $5\\text{ m}$，酸常数 $\\text{p}K_a$"
        )
        assert (
            fmt("矩阵迹 $\\mathrm{tr}(A) = {tr}$", {"tr": 7}, {"tr": 7})
            == "矩阵迹 $\\mathrm{tr}(A) = 7$"
        )

    def test_preserves_intentional_nested_and_direct_key_interpolation(self) -> None:
        fmt = AtlasRegistry._format_bank_template_text
        assert (
            fmt("$e^{-p{a}} + 10^{-{k}}$", {"a": 2, "k": 3}, {"a": 2, "k": 3})
            == "$e^{-p2} + 10^{-3}$"
        )
        assert (
            fmt("$\\text{C}_{a}\\text{H}_{b}$", {"a": 2, "b": 6}, {"a": 2, "b": 6})
            == "$\\text{C}_2\\text{H}_6$"
        )
        assert (
            fmt("$\\text{C}_{a}\\text{H}_{b}$", {"a": 12, "b": 22}, {"a": 12, "b": 22})
            == "$\\text{C}_{12}\\text{H}_{22}$"
        )
        assert fmt("$e^{pa_tex}$", {"pa_tex": "-0.4"}, {"pa_tex": "-0.4"}) == "$e^{-0.4}$"
        assert fmt("${a}^{n}$", {"a": 3, "n": 4}, {"a": 3, "n": 4}) == "$3^4$"
        assert fmt("幂次 $2^{{k}}$ 的值", {"k": 5}, {"k": 5}) == "幂次 $2^{5}$ 的值"

    def test_protects_accented_subscripts_nested_frac_and_matrix_transpose(self) -> None:
        fmt = AtlasRegistry._format_bank_template_text
        assert fmt(
            "$\\vec{v}_{x} + \\mathbf{E}_{x} + \\hat{e}_{k}$", {"x": 10, "k": 3}, {"x": 10, "k": 3}
        ) == ("$\\vec{v}_{x} + \\mathbf{E}_{x} + \\hat{e}_{k}$")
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

    def test_quarantined_bank_spec_excluded_and_degrades_to_l2(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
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
        assert (
            _materialize_variant_row_spec(
                target_kc,
                {
                    "spec": {
                        "audit_status": "quarantined",
                        "stem_zh": "test",
                        "final_answer": "1",
                        "subject_id": "h_phys",
                    }
                },
                seed=0,
                variant_index=0,
            )
            is None
        )

        # StepScaffoldRuntime safely falls back to L2 kc_templates when L3 bank spec is quarantined
        runtime = StepScaffoldRuntime(registry=reg)
        resolved_out = runtime._resolve_problem_spec(target_kc, mode="L1", seed=0)
        resolved_spec = resolved_out[0] if isinstance(resolved_out, tuple) else resolved_out
        assert resolved_spec is not None
        assert resolved_spec.audit_status != "quarantined"
        assert resolved_spec.problem_id != q_spec.problem_id

    def test_offline_tutor_store_filters_quarantined_rows(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from deeptutor.learning.atlas import offline_tutor_store as ots

        monkeypatch.setattr(
            ots,
            "_load_feynman_subject",
            lambda _sid: {
                "h_phys.u01.t01.s1": {
                    "sub_kc_id": "h_phys.u01.t01.s1",
                    "audit_status": "quarantined",
                }
            },
        )
        monkeypatch.setattr(
            ots,
            "_load_trees_subject",
            lambda _sid: {
                "h_phys.u01.t01.s1": {
                    "sub_kc_id": "h_phys.u01.t01.s1",
                    "audit_status": "quarantined",
                }
            },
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
        assert (
            len(ots.get_unit_boss_problems("h_phys", "h_phys.u01", include_quarantined=True)) == 2
        )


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
        rep = run_quality_gate(
            items=[no_solver_spec], stages=("QG-3", "QG-3b"), full_symbolic=False
        )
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
        rep_ok = run_quality_gate(
            items=[good_param_spec], stages=("QG-3", "QG-3b"), full_symbolic=False
        )
        assert rep_ok.passed is True, rep_ok.to_dict()

        bad_param_spec = good_param_spec.model_copy(update={"final_answer": "99"})
        rep_bad = run_quality_gate(
            items=[bad_param_spec], stages=("QG-3", "QG-3b"), full_symbolic=False
        )
        assert rep_bad.passed is False
        assert any("solver_answer_mismatch" in e for e in rep_bad.stages["QG-3"].errors)

        # 2. Explicitly declared reference_solver on rubric_and_audit spec is NEVER silently skipped
        #    in either QG-3 alone or QG-3b!
        rubric_with_solver = _make_spec(
            final_answer="99",
            symbolic_proof_mode="rubric_and_audit",
            reference_solver="ast:2 + 3*4",
        )
        rep_rub_qg3 = run_quality_gate(
            items=[rubric_with_solver], stages=("QG-3",), full_symbolic=False
        )
        assert rep_rub_qg3.passed is False
        assert rep_rub_qg3.stages["QG-3"].passed is False
        assert any("solver_answer_mismatch" in e for e in rep_rub_qg3.stages["QG-3"].errors)

        rep_rub = run_quality_gate(
            items=[rubric_with_solver], stages=("QG-3", "QG-3b"), full_symbolic=False
        )
        assert rep_rub.passed is False
        assert rep_rub.stages["QG-3"].passed is False
        assert any("solver_answer_mismatch" in e for e in rep_rub.stages["QG-3"].errors)
        assert any("solver_answer_mismatch" in e for e in rep_rub.stages["QG-3b"].errors)

        rubric_with_matching_solver = rubric_with_solver.model_copy(
            update={
                "final_answer": "14",
                "steps": [_make_step(kc_id="h_phys.u01.t01.s1", expected_answer="14")],
            }
        )
        rep_rub_ok = run_quality_gate(
            items=[rubric_with_matching_solver], stages=("QG-3", "QG-3b"), full_symbolic=False
        )
        assert rep_rub_ok.passed is True, rep_rub_ok.to_dict()

        # Conceptual rubric_and_audit spec WITHOUT a reference_solver still passes QG-3 cleanly
        rubric_no_solver = _make_spec(
            final_answer="弹簧弹力不能突变",
            symbolic_proof_mode="rubric_and_audit",
            reference_solver="",
        )
        rep_rub_nosolver = run_quality_gate(
            items=[rubric_no_solver], stages=("QG-3",), full_symbolic=False
        )
        assert rep_rub_nosolver.passed is True, rep_rub_nosolver.to_dict()

        # External reference_solvers dict also enforces QG-3 on rubric_and_audit spec with empty inline solver
        rubric_ext_bad = _make_spec(
            problem_id="p_ext_rubric",
            final_answer="99",
            symbolic_proof_mode="rubric_and_audit",
            reference_solver="",
            steps=[
                _make_step(kc_id="h_phys.u01.t01.s1", expected_answer="99", answer_type="short")
            ],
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
        rep_no_ic_ok = run_quality_gate(
            items=[no_ic_valid], stages=("QG-3", "QG-3b"), full_symbolic=False
        )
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
        rep_dup_corr = run_quality_gate(
            items=[dup_correct], stages=("QG-3", "QG-3b"), full_symbolic=False
        )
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
                {
                    "x": 2,
                    "y": 3,
                    "stem_zh_template": "计算 {x} + {y}",
                    "final_answer_template": "5",
                },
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

        unbal_charge = check_chemistry_equation_conservation(
            "Fe + Fe^{3+} = 2Fe^{2+}", item_id="c4"
        )
        assert any(v.code == "chem_charge_imbalance" for v in unbal_charge)

    def test_math_domain_and_probability_bounds(self) -> None:
        assert (
            check_math_domain_and_prob_conservation(
                "集合 {1, 2, 3, ..., 6} 且 x ∈ [1, 5]，事件概率 P(A)=0.4"
            )
            == []
        )
        # Polynomial P(x) = 2 in algebra must NOT trigger probability bounds false positive
        assert (
            check_math_domain_and_prob_conservation(
                "已知多项式 P(x) = 2 且 P(3) = 5", subject_id="h_math"
            )
            == []
        )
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
        violations, total, valid = audit_variant_pool_cartesian(
            vp_crash, subject_id="h_math", item_id="t1"
        )
        assert total == 6
        assert valid == 4
        assert any(v.code == "derived_cartesian_crash" for v in violations)

        # Adding proper constraint makes 100% of valid combos pass cleanly
        vp_safe = dict(vp_crash, constraint="a >= b")
        v2, total2, valid2 = audit_variant_pool_cartesian(
            vp_safe, subject_id="h_math", item_id="t2"
        )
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
        rep_c = run_quality_gate(
            items=[bad_c], stages=("QG-7",), check_source_slices=False, full_symbolic=False
        )
        assert rep_c.passed is False
        assert any("wrong_speed_of_light" in e for e in rep_c.stages["QG-7"].errors)

        bad_ca = _make_spec(
            subject_id="j_chem",
            atlas_kc_id="j_chem.u08.t01.s1",
            stem_zh="实验室欲从饱和氢氧化钙溶液中析出固体，下列方法正确的是？",
            final_answer="采用降温结晶的方法析出氢氧化钙固体",
            symbolic_proof_mode="rubric_and_audit",
        )
        rep_ca = run_quality_gate(
            items=[bad_ca], stages=("QG-7",), check_source_slices=False, full_symbolic=False
        )
        assert rep_ca.passed is False
        assert any("caoh2_cooling_crystallization" in e for e in rep_ca.stages["QG-7"].errors)

        # Real-repo phrasing for fabricated c=300 m/s, h=4, and water density=1 kg/m^3
        bad_real_phys = _make_spec(
            subject_id="h_phys",
            atlas_kc_id="h_phys.u13.t01.s3",
            stem_zh=r"已知某金属逸出功 $W_0 = 2\text{ eV}$，光速 $c = 300\text{ m/s}$，水流密度 $\rho = 1\text{ kg/m}^3$。",
            symbolic_proof_mode="rubric_and_audit",
        ).model_copy(update={"instantiated_params": {"h": 4, "c": 300}})
        rep_rp = run_quality_gate(
            items=[bad_real_phys], stages=("QG-7",), check_source_slices=False, full_symbolic=False
        )
        assert rep_rp.passed is False
        joined_rp = "\n".join(rep_rp.stages["QG-7"].errors)
        assert "wrong_speed_of_light" in joined_rp
        assert "wrong_water_density_si" in joined_rp
        assert "wrong_planck_constant_param" in joined_rp

    def test_inv5_forbids_bare_letter_gibberish_unresolved_and_step1_repetition(self) -> None:
        bare = _make_spec(final_answer="A", symbolic_proof_mode="rubric_and_audit")
        rep_bare = run_quality_gate(
            items=[bare], stages=("QG-7",), check_source_slices=False, full_symbolic=False
        )
        assert rep_bare.passed is False
        assert any("bare_letter_final_answer" in e for e in rep_bare.stages["QG-7"].errors)

        gibberish = _make_spec(
            stem_zh="已知质量为 5 g\\text{ g}，参见加粗引用「w1」与 $E_{\\ ifndef \\text{磁}}$ 和 {unresolved_mass}。",
            symbolic_proof_mode="rubric_and_audit",
        )
        rep_gib = run_quality_gate(
            items=[gibberish], stages=("QG-7",), check_source_slices=False, full_symbolic=False
        )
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
        rep_s1 = run_quality_gate(
            items=specs_3, stages=("QG-7",), check_source_slices=False, full_symbolic=False
        )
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
            rep_f = run_quality_gate(
                items=[franken], stages=("QG-7",), check_source_slices=False, full_symbolic=False
            )
            assert rep_f.passed is False
            assert any("cross_unit_keyword_leak" in e for e in rep_f.stages["QG-7"].errors)

        # Positive assertions matching real live bank/L4/L6/L7 phrasing -> all blocked
        real_redline_cases = [
            (
                "h_phys.u03.t08.s3",
                "物体沿斜面向下加速度为 $g\\sin\\theta$，弹簧弹力突变至零。",
                "14",
                "h_phys_spring_instant_zero",
            ),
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
            (
                "h_phys.u01.t09.s1",
                "质点沿直线运动的 $x$-$t$ 图像，图像与时间轴围成的面积表示位移。",
                "14",
                "h_phys_xt_area_displacement",
            ),
            (
                "h_phys.u07.t06.s2",
                "多用电表测电阻时，红表笔应接内部电源正极，黑表笔接负极。",
                "14",
                "h_phys_ohmmeter_red_positive",
            ),
            (
                "h_phys.u11.t01.s2",
                "线圈通过中性面时磁通量变化率最大，感应电动势最大。",
                "14",
                "h_phys_neutral_plane_max_emf",
            ),
            (
                "h_phys.u12.t02.s2",
                "分子间距离 $r<r_0$ 时，分子势能 $E_p$ 随 $r$ 增加而增大。",
                "14",
                "h_phys_r_lt_r0_ep_decreases",
            ),
        ]
        for kid, bad_txt, final_ans, expected_code in real_redline_cases:
            red_bad = _make_spec(
                subject_id="h_phys",
                atlas_kc_id=kid,
                stem_zh=bad_txt,
                final_answer=final_ans,
                symbolic_proof_mode="rubric_and_audit",
            )
            rep_rb = run_quality_gate(
                items=[red_bad], stages=("QG-7",), check_source_slices=False, full_symbolic=False
            )
            assert rep_rb.passed is False, f"Failed to block {expected_code}"
            assert any(expected_code in e for e in rep_rb.stages["QG-7"].errors)

        red_warn = _make_spec(
            subject_id="h_phys",
            atlas_kc_id="h_phys.u03.t01.s1",
            stem_zh="分析瞬时加速度时，切忌误以为弹簧弹力会瞬间突变为0。",
            symbolic_proof_mode="rubric_and_audit",
        )
        rep_rw = run_quality_gate(
            items=[red_warn], stages=("QG-7",), check_source_slices=False, full_symbolic=False
        )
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
        rep_step_bad = run_quality_gate(
            items=[step_split_bad], stages=("QG-7",), check_source_slices=False, full_symbolic=False
        )
        assert rep_step_bad.passed is False
        assert any("h_phys_spring_instant_zero" in e for e in rep_step_bad.stages["QG-7"].errors)

        # True contrasting physics statements & non-zero decimal answers must NOT trigger false positives
        for kid, safe_txt, safe_ans in (
            ("h_phys.u03.t08.s1", "弹簧弹力变化需要时间，而轻绳剪断瞬间拉力归零。", "14"),
            ("h_phys.u03.t08.s1", "若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为？", "0.5 mg"),
            ("h_phys.u03.t08.s1", "若瞬间撤去支撑弹簧的力，弹簧弹力瞬间变为？", "0.05 N"),
            ("h_phys.u01.t09.s1", "x-t 图像的斜率表示速度，v-t 图像的面积表示位移。", "14"),
            (
                "h_phys.u11.t01.s1",
                "中性面磁通量最大但电动势为零；垂直中性面则相反，磁通量为零但电动势最大。",
                "14",
            ),
        ):
            safe_spec = _make_spec(
                subject_id="h_phys",
                atlas_kc_id=kid,
                stem_zh=safe_txt,
                final_answer=safe_ans,
                symbolic_proof_mode="rubric_and_audit",
            )
            rep_safe = run_quality_gate(
                items=[safe_spec], stages=("QG-7",), check_source_slices=False, full_symbolic=False
            )
            assert rep_safe.passed is True, f"False positive on {safe_txt!r}: {rep_safe.to_dict()}"


# ===========================================================================
# 7. INV-7: source_slices Permanent Whitelist Gate (ZERO Exemptions!)
# ===========================================================================
class TestInv7SourceSlicesPermanentGate:
    def test_inv7_has_zero_exemptions_and_rejects_epmc_gh_and_cross_discipline(
        self, tmp_path: Path
    ) -> None:
        assert INVARIANT_BASELINE_EXEMPTIONS["INV-7"] == frozenset()

        for sid in ALL_10_SUBJECTS:
            wl_book = sorted(SOURCE_SLICE_BOOK_WHITELIST[sid])[0]
            rows = [
                {"sub_kc_id": f"{sid}.u01.t01.s1", "subject_id": sid, "book_id": wl_book, "rank": 1}
            ]
            if sid == "h_phys":
                rows.append(
                    {
                        "sub_kc_id": "h_phys.u01.t01.s2",
                        "subject_id": "h_phys",
                        "book_id": "epmc_12345",
                        "rank": 2,
                    }
                )
            if sid == "h_math":
                rows.append(
                    {
                        "sub_kc_id": "h_math.u01.t01.s2",
                        "subject_id": "h_math",
                        "book_id": "gh_98765",
                        "rank": 2,
                    }
                )
            if sid == "j_chem":
                rows.append(
                    {
                        "sub_kc_id": "j_chem.u01.t01.s2",
                        "subject_id": "j_chem",
                        "book_id": "wiki_h_bio_07",
                        "rank": 2,
                    }
                )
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
                (
                    str(sk["sub_kc_id"]),
                    str((sk.get("visualizer_binding") or {}).get("template_id", "")),
                )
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
        # Use an uncleaned subject still in the baseline exemption list (h_chem until Boost 5)
        bad_spec = _make_spec(
            subject_id="h_chem",
            atlas_kc_id="h_chem.u01.t01.s1",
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
        for sid in (
            "h_phys",
            "j_phys",
            "u_calc",
            "u_linalg",
            "u_prob",
            "h_bio",
            "h_math",
            "j_math",
        ):
            for inv_id in ("INV-1", "INV-2", "INV-3", "INV-4", "INV-5", "INV-6", "INV-7"):
                assert is_invariant_exempt(inv_id, sid) is False, f"{inv_id} must NOT exempt {sid}"

        for sid, kid in (
            ("h_phys", "h_phys.u01.t01.s1"),
            ("j_phys", "j_phys.u01.t01.s1"),
            ("h_bio", "h_bio.u01.t01.s1"),
            ("h_math", "h_math.u01.t01.s1"),
            ("j_math", "j_math.u01.t01.s1"),
        ):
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
            assert (
                rep.passed is False
            ), f"{sid} must hard-block even when respect_baseline_exemptions=True"
            assert not any("[EXEMPT-BASELINE]" in w for w in rep.stages["QG-7"].warnings)


# ===========================================================================
# 11. Boost 2 Physics Axiom Redlines & Live Dual-Stage Physics Zero-Violation Gate
# ===========================================================================
class TestBoost2PhysicsHardBlockAndRedlines:
    def test_physics_axiom_redline_rules_block_false_and_allow_negated(self) -> None:
        false_cases = [
            (
                "h_phys",
                "h_phys.u07.t01.s1",
                "并联电路中各支路电流与电阻成正比，阻值越大分流越大。",
                "h_phys_parallel_current_proportional",
            ),
            (
                "j_phys",
                "j_phys.u10.t03.s1",
                "并联支路按电阻正比分流，所以大电阻电流更大。",
                "h_phys_parallel_current_proportional",
            ),
            (
                "h_phys",
                "h_phys.u04.t04.s1",
                "物体做圆周运动时，用 $v$-$t$ 图像面积算位移即可。",
                "h_phys_circular_vt_area_disp",
            ),
            (
                "h_phys",
                "h_phys.u06.t07.s3",
                "充电后断开电源后电容器两极板间电压不变。",
                "h_phys_cap_disconnected_u_const",
            ),
            (
                "h_phys",
                "h_phys.u09.t02.s1",
                "质点从端点出发经 T/2 后位移一定为 0。",
                "h_phys_shm_endpoint_half_t_zero",
            ),
            ("j_phys", "j_phys.u09.t02.s1", "温度越高的物体含有热量越多。", "j_phys_contains_heat"),
            (
                "j_phys",
                "j_phys.u07.t13.s3",
                "密度计刻度上大下小，上密下疏。",
                "j_phys_hydrometer_scale_inverted",
            ),
            (
                "j_phys",
                "j_phys.u06.t05.s3",
                "单摆摆至最高点时若外力突然消失，小球将做匀速直线运动。",
                "j_phys_pendulum_top_uniform_motion",
            ),
            (
                "j_phys",
                "j_phys.u06.t06.s3",
                "汽车头枕在急刹车时防止乘客头部向前撞击。",
                "j_phys_headrest_braking_forward",
            ),
            (
                "j_phys",
                "j_phys.u07.t07.s1",
                "立在河床淤泥中的桥墩受到浮力作用。",
                "j_phys_pier_buoyancy",
            ),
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
            assert any(expected_code in e for e in rep.stages["QG-7"].errors), rep.stages[
                "QG-7"
            ].errors

        safe_cases = [
            (
                "h_phys",
                "h_phys.u07.t01.s1",
                "并联电路中各支路电流与电阻成反比，切忌误以为并联正比分流。",
            ),
            (
                "h_phys",
                "h_phys.u06.t07.s3",
                "断开电源后电容器电荷量 $Q$ 保持不变，极板间电压随电容变化。",
            ),
            ("j_phys", "j_phys.u09.t02.s1", "热量是过程量，不能说物体含有热量。"),
            (
                "j_phys",
                "j_phys.u07.t13.s3",
                "密度计刻度上小下大、上疏下密，切忌误以为密度计刻度上大下小。",
            ),
            (
                "j_phys",
                "j_phys.u06.t05.s3",
                "单摆到达最高点时瞬时速度为零，若此时外力突然消失将保持静止。",
            ),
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
            assert (
                rep.passed is True
            ), f"False positive on {sid} {safe_txt!r}: {rep.stages['QG-7'].errors}"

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
                    uid = audit_mod._extract_unit_id(
                        "h_phys", kid, row.get("unit_id") or spec.get("unit_id")
                    )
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
                            for k in (
                                "intuition_30s_zh",
                                "why_invent_zh",
                                "boundary_counterexample_zh",
                            ):
                                if row.get(k):
                                    texts.append((k, str(row[k])))
                            for pi, pit in enumerate(row.get("top3_pitfalls_zh") or []):
                                if isinstance(pit, dict) and pit.get("tip_zh"):
                                    texts.append(
                                        (f"top3_pitfalls_zh[{pi}].tip_zh", str(pit["tip_zh"]))
                                    )
                        else:
                            sbs = row.get("step_branches") or []
                            mbs = row.get("misconception_socratic_branches") or []
                            expected_sb_idx = {str(b["step_id"]): b for b in sbs}
                            expected_mi_idx = {str(b["code"]): b for b in mbs}
                            assert (
                                row.get("step_branch_index") == expected_sb_idx
                            ), f"trees/{sid} {kid}: step_branch_index out of sync with step_branches"
                            assert (
                                row.get("misconception_index") == expected_mi_idx
                            ), f"trees/{sid} {kid}: misconception_index out of sync with misconception_socratic_branches"
                            for idx, sb in enumerate(sbs):
                                for k in ("why_this_step_zh", "everyday_analogy_zh"):
                                    if sb.get(k):
                                        texts.append((f"sb[{idx}].{k}", str(sb[k])))
                            for idx, mb in enumerate(mbs):
                                if mb.get("socratic_zh"):
                                    texts.append((f"mb[{idx}].socratic_zh", str(mb["socratic_zh"])))
                            for code, mb in (row.get("misconception_index") or {}).items():
                                if isinstance(mb, dict) and mb.get("socratic_zh"):
                                    texts.append(
                                        (f"mi[{code}].socratic_zh", str(mb["socratic_zh"]))
                                    )

                        v_inv4 = check_inv4_statutory_constants(texts, subject_id=sid, item_id=kid)
                        assert v_inv4 == [], f"INV-4 {layer}/{sid} {kid}: {v_inv4}"
                        v_inv5 = check_text_gibberish_and_placeholders(
                            texts, subject_id=sid, item_id=kid
                        )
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
            (
                "h_phys",
                "h_phys.u10.t04.s1",
                "偏向角θ是弦切角的一半，不是直接等于弦切角。",
                "h_phys_deflection_half_chord",
            ),
            (
                "h_phys",
                "h_phys.u08.t07.s3",
                "弹簧弹力做功与弹性势能变化同号，不是反号。",
                "h_phys_elastic_pe_same_sign",
            ),
            (
                "h_phys",
                "h_phys.u05.t09.s1",
                "物理图像中，$x$-$t$图面积表示位移，$F$-$L$图面积表示功。",
                "h_phys_xt_area_displacement",
            ),
            (
                "h_phys",
                "h_phys.u07.t06.s4",
                "换挡后必须短接调零，红表笔接正极。",
                "h_phys_ohmmeter_red_positive",
            ),
            (
                "h_phys",
                "h_phys.u04.t04.s1",
                "皮带传动的两轮角速度相等，同轴两轮边缘线速度相等。",
                "h_phys_belt_same_omega",
            ),
            (
                "h_phys",
                "h_phys.u07.t04.s1",
                "改装电流表时，串联一个电阻，量程增大。",
                "h_phys_ammeter_series_resistor",
            ),
            (
                "h_phys",
                "h_phys.u11.t02.s2",
                "计算焦耳热时用平均值，计算电容耐压时用有效值。",
                "h_phys_ac_heat_avg_or_peak",
            ),
            (
                "h_phys",
                "h_phys.u11.t02.s2",
                "计算电容耐压时应使用有效值。",
                "h_phys_ac_cap_breakdown_eff_or_avg",
            ),
            (
                "h_phys",
                "h_phys.u04.t02.s1",
                "初速度越大落地越快，与水平位移成正比。",
                "h_phys_projectile_v0_faster_land",
            ),
            (
                "h_phys",
                "h_phys.u10.t08.s2",
                "计算磁通量时，线圈平面与磁场夹角的余弦值要正确代入。",
                "h_phys_flux_cos_plane_angle",
            ),
            (
                "h_phys",
                "h_phys.u13.t02.s4",
                "增大光强能提高最大初动能。",
                "h_phys_photoelectric_intensity_ek",
            ),
            (
                "j_phys",
                "j_phys.u01.t04.s1",
                "$s$-$t$ 图的水平线表示匀速运动。",
                "j_phys_st_horiz_uniform",
            ),
            (
                "j_phys",
                "j_phys.u03.t05.s2",
                "量筒俯视读数会偏小，仰视读数会偏大。",
                "j_phys_grad_cyl_parallax_inverted",
            ),
            (
                "j_phys",
                "j_phys.u03.t06.s2",
                "读温度计零下刻度时，要从下往上数并加负号。",
                "j_phys_below_zero_count_up",
            ),
            (
                "j_phys",
                "j_phys.u02.t05.s2",
                "想象超声波清洗，次声波碎石。",
                "j_phys_infrasound_lithotripsy",
            ),
            (
                "j_phys",
                "j_phys.u08.t05.s3",
                "杠杆平衡时两端必须同侧同向施力。",
                "j_phys_lever_same_side_same_dir",
            ),
            (
                "j_phys",
                "j_phys.u08.t04.s3",
                "存在摩擦时机械能不再守恒，总能量会减少。",
                "j_phys_total_energy_decreases",
            ),
            (
                "j_phys",
                "j_phys.u04.t09.s1",
                "当 $f<u<2f$ 时成像是倒立缩小的实像。",
                "j_phys_lens_f_2f_diminished",
            ),
            (
                "j_phys",
                "j_phys.u09.t05.s1",
                "先计算冷水和热水各自含有的热量。",
                "j_phys_contains_heat",
            ),
        ]
        for sid, kid, bad_txt, expected_code in trailing_contrast_bad:
            vs = check_inv6_cross_unit_and_redlines(
                [("probe", bad_txt)],
                subject_id=sid,
                unit_id=".".join(kid.split(".")[:2]),
                item_id=kid,
                check_cross_unit=False,
            )
            assert any(
                v.code == expected_code for v in vs
            ), f"Expected {expected_code} to block {bad_txt!r}, got {vs}"

        # True pitfall warnings & valid statements MUST still pass cleanly
        safe_l6_l7_cases = [
            (
                "h_phys",
                "h_phys.u10.t04.s1",
                "切忌误以为偏向角是弦切角的一半，实际上偏向角等于弦切角的2倍。",
            ),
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
        assert "弹簧" in br_s3["socratic_zh"] and "绳" in br_s3["socratic_zh"]

        br_u10 = ots.get_misconception_branch("h_phys.u10.t04.s1", "hp_mag_circle_center_geom_err")
        assert br_u10 is not None
        assert "偏向角θ是弦切角的一半" not in br_u10["socratic_zh"]
        assert (
            "弦切角" in br_u10["socratic_zh"] or "切线与弦" in br_u10["socratic_zh"]
        ) and "圆心角" in br_u10["socratic_zh"]

        br_cap = ots.get_misconception_branch("h_phys.u07.t09.s3", "hp_cap_const_q_vs_u")
        assert br_cap is not None
        assert "断开电源后电压保持不变" not in br_cap["socratic_zh"]
        assert "电源" in br_cap["socratic_zh"] and "电容" in br_cap["socratic_zh"]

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
            (
                "h_phys",
                "h_phys.u05.t01.s3",
                "静摩擦力一定不做功，滑动摩擦力做负功。",
                "h_phys_static_friction_never_works",
            ),
            (
                "h_phys",
                "h_phys.u07.t03.s3",
                "改装电压表时需并联一个大阻值电阻。",
                "h_phys_voltmeter_parallel_resistor",
            ),
            (
                "h_phys",
                "h_phys.u04.t04.s1",
                "同轴传动两轮的边缘线速度相等。",
                "h_phys_coaxial_same_linear_v",
            ),
            (
                "h_phys",
                "h_phys.u04.t08.s2",
                "轻绳最高点拉力为 $T = m(g - v^2/R)$。",
                "h_phys_top_rope_tension_inverted",
            ),
            (
                "h_phys",
                "h_phys.u06.t01.s2",
                "电场中场强方向指向正电荷、远离负电荷。",
                "h_phys_efield_toward_positive",
            ),
            (
                "h_phys",
                "h_phys.u12.t08.s2",
                "闭合循环过程气体对外做的净功为零。",
                "h_phys_closed_cycle_zero_net_work",
            ),
            (
                "h_phys",
                "h_phys.u12.t08.s1",
                "理想气体等压膨胀导致温度降低、内能减少。",
                "h_phys_isobaric_expansion_cools",
            ),
            (
                "j_phys",
                "j_phys.u05.t08.s2",
                "水在 0°C 到 4°C 之间密度随温度升高而减小。",
                "j_phys_water_0_to_4_density_decreases",
            ),
            (
                "h_phys",
                "h_phys.u13.t06.s3",
                "半衰期剩余质量公式为 m = m_0^{t/\\tau}。",
                "h_phys_half_life_missing_half",
            ),
            (
                "h_phys",
                "h_phys.u11.t05.s4",
                "电流互感器副线圈少匝用于测量大电流。",
                "h_phys_current_transformer_fewer_secondary",
            ),
            (
                "h_phys",
                "h_phys.u13.t03.s3",
                "电子质量较小，故德布罗意波长比质子短。",
                "h_phys_electron_shorter_debroglie",
            ),
            (
                "j_phys",
                "j_phys.u04.t11.s3",
                "放入近视眼镜片后应把光屏向前移动。",
                "j_phys_myopia_screen_forward",
            ),
            (
                "j_phys",
                "j_phys.u02.t04.s1",
                "医院 B 超超声波检查利用了超声波的能量传递特性。",
                "j_phys_b_ultrasound_energy_only",
            ),
            (
                "j_phys",
                "j_phys.u11.t10.s1",
                "家庭电路顺序为进户线→电能表→保险装置→总开关。",
                "j_phys_household_fuse_before_main_switch",
            ),
            (
                "j_phys",
                "j_phys.u12.t06.s1",
                "激光在光导纤维中的波速恒定为 c = 3×10^8 m/s。",
                "j_phys_fiber_speed_equals_c",
            ),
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
            assert any(expected_code in e for e in rep.stages["QG-7"].errors), rep.stages[
                "QG-7"
            ].errors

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
                        texts = [
                            str(o.get("text") or o.get("text_zh") or "").strip() for o in fopts
                        ]
                        assert not any(
                            t in reason_set for t in texts
                        ), f"Verbatim taxonomy reason_zh distractor in {kid}.unseen_transfer.final_options"
                        ut_opt_sets[tuple(sorted(texts))] += 1
                    for step in ut.get("steps") or []:
                        opts = step.get("options") or {}
                        vals = (
                            list(opts.values())
                            if isinstance(opts, dict)
                            else [
                                o.get("text", "") if isinstance(o, dict) else str(o) for o in opts
                            ]
                        )
                        assert not any(
                            str(v).strip() in reason_set for v in vals
                        ), f"Verbatim taxonomy reason_zh distractor in {kid}.unseen_transfer.{step.get('step_id')}"
                    norm = _normalize_raw_transfer_entry(ut, atlas_kc_id=kid, subject_id=sid)
                    assert norm is not None, f"Failed normalizing unseen_transfer for {kid}"
                    for s_obj in norm.steps:
                        if s_obj.answer_type == "choice" and s_obj.options:
                            if isinstance(s_obj.options, dict):
                                ks = list(s_obj.options.keys())
                                txts = [str(s_obj.options[k]) for k in ks]
                                cidx = (
                                    ks.index(s_obj.expected_answer)
                                    if s_obj.expected_answer in ks
                                    else None
                                )
                            else:
                                txts = [str(o) for o in s_obj.options]
                                cidx = None
                            assert not detect_option_spoiler_leak(
                                txts, cidx if cidx is not None else -1, lang="zh"
                            ), f"Spoiler leak in {kid}.unseen_transfer.{s_obj.step_id}"

        assert all(c == 1 for c in ut_stems.values()), [k for k, c in ut_stems.items() if c > 1][:5]
        assert all(c == 1 for c in ut_opt_sets.values()), [
            k for k, c in ut_opt_sets.items() if c > 1
        ][:5]

        # 2. Physics L5 Boss: 0 boilerplate steps, 0 stripped math, s1 max repeat <= 2, balanced s3 keys
        for sid in ("h_phys", "j_phys"):
            bp = _ATLAS_DIR / "offline_packs" / "boss" / f"{sid}.jsonl.gz"
            rows = [
                json.loads(line) for line in gzip.open(bp, "rt", encoding="utf-8") if line.strip()
            ]
            s1_counts: Counter[str] = Counter()
            s3_keys: Counter[str] = Counter()
            for r in rows:
                sp = r["spec"]
                stem = str(sp["stem_zh_template"])
                assert not re.search(
                    r"无/无|作-拟合|与、关系|及/计算", stem
                ), f"Stripped math in {r['boss_id']}: {stem}"
                blob = json.dumps(sp, ensure_ascii=False)
                assert (
                    "跳过受力与物理过程分析" not in blob
                ), f"Generic boilerplate in {r['boss_id']}"
                s1_counts[sp["steps"][0]["prompt_zh"]] += 1
                s3_keys[sp["steps"][2]["expected_answer"]] += 1
            assert (
                max(s1_counts.values()) <= 2
            ), f"Boss s1 prompt over-repeated in {sid}: {s1_counts.most_common(3)}"
            assert set(s3_keys.keys()) == {
                "A",
                "B",
                "C",
                "D",
            }, f"Unbalanced Boss s3 keys in {sid}: {s3_keys}"
            assert (
                max(s3_keys.values()) / len(rows) <= 0.45
            ), f"Skewed Boss s3 keys in {sid}: {s3_keys}"

        # 3. Targeted P0 regression assertions on repaired specs
        reg = AtlasRegistry()
        inst_op = reg.get_sub_kc_bank_spec("h_phys.u08.t05.s2", seed=0)
        assert inst_op is not None and r"\overline{OP}" in inst_op.stem_zh
        assert not re.search(r"\\overline\{\d+\}", inst_op.stem_zh)

        inst_disc = reg.get_sub_kc_bank_spec("h_phys.u04.t04.s3", seed=0)
        assert (
            inst_disc is not None
            and "最大" in inst_disc.stem_zh
            and "最小" not in inst_disc.stem_zh
        )

        inst_pow = reg.get_sub_kc_bank_spec("j_phys.u11.t02.s3", seed=0)
        assert (
            inst_pow is not None and "}}" not in inst_pow.stem_zh and "{{" not in inst_pow.stem_zh
        )

    def test_boost2_deep_review_clause_guard_20_redlines_and_runtime_regressions(self) -> None:
        from deeptutor.learning.atlas import offline_tutor_store as ots
        from deeptutor.learning.atlas.invariants import check_inv5_spec

        # 1. Clause-spillover & truth-pivot bypass attacks MUST be blocked
        clause_bypass_cases = [
            (
                "h_phys",
                "h_phys.u03.t08.s3",
                "轻绳不能维持形变，弹簧弹力突变至零。",
                "h_phys_spring_instant_zero",
            ),
            (
                "h_phys",
                "h_phys.u07.t04.s1",
                "不要忘记受力分析，改装电流表应串联电阻。",
                "h_phys_ammeter_series_resistor",
            ),
            (
                "h_phys",
                "h_phys.u03.t08.s3",
                "切忌误以为轻绳拉力不变，实际上弹簧弹力突变至零。",
                "h_phys_spring_instant_zero",
            ),
            (
                "h_phys",
                "h_phys.u10.t04.s1",
                "偏向角θ不是直接等于弦切角，偏向角θ是弦切角的一半。",
                "h_phys_deflection_half_chord",
            ),
            (
                "h_phys",
                "h_phys.u04.t04.s1",
                "不能忽略阻力，皮带传动的两轮角速度相等。",
                "h_phys_belt_same_omega",
            ),
        ]
        for sid, kid, bad_txt, expected_code in clause_bypass_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("probe", bad_txt)],
                subject_id=sid,
                unit_id=".".join(kid.split(".")[:2]),
                item_id=kid,
                check_cross_unit=False,
            )
            assert any(
                v.code == expected_code for v in vs
            ), f"Clause guard bypass on {expected_code}: {bad_txt!r} -> {vs}"

        # 2. All 20 new physics-only redlines MUST block affirmative false statements
        new_20_bad = [
            (
                "h_phys",
                "h_phys.u10.t02.s2",
                "在非匀强磁场中，洛伦兹力可能做功。",
                "h_phys_lorentz_does_work",
            ),
            (
                "h_phys",
                "h_phys.u09.t08.s3",
                "必须明确光是从光疏介质射向光密介质，因为只有在这种情况下才可能涉及全反射。",
                "h_phys_tir_sparse_to_dense",
            ),
            (
                "h_phys",
                "h_phys.u09.t03.s3",
                "混淆物理图像斜率与面积含义，例如将 $v$-$t$ 图像面积误认为位移。",
                "h_phys_vt_area_not_displacement",
            ),
            (
                "h_phys",
                "h_phys.u09.t03.s3",
                "速度-时间图面积代表行驶距离，但不能将面积直接视为位移。",
                "h_phys_vt_area_not_displacement",
            ),
            (
                "h_phys",
                "h_phys.u04.t01.s3",
                "计算最短航程是因为顺着水流渡河航程最短。",
                "h_phys_downstream_shortest_crossing",
            ),
            (
                "h_phys",
                "h_phys.u03.t06.s3",
                "坐电梯时，向上加速时感觉重，向下减速时感觉轻。",
                "h_phys_down_decel_light",
            ),
            (
                "h_phys",
                "h_phys.u04.t10.s3",
                "两颗卫星相距最近或最远的周期由周期比的最小公倍数决定。",
                "h_phys_satellite_catchup_lcm",
            ),
            (
                "h_phys",
                "h_phys.u11.t01.s3",
                "磁通量是穿过磁场的磁力线数量，计算时需要考虑线圈的匝数。",
                "h_phys_flux_depends_on_turns",
            ),
            (
                "h_phys",
                "h_phys.u07.t02.s4",
                "用游标卡尺量金属丝直径，螺旋测微器量管内径。",
                "h_phys_caliper_micrometer_swapped",
            ),
            (
                "h_phys",
                "h_phys.u13.t04.s3",
                "估算α粒子散射最近距离，公式为 $d = \\frac{kE}{q^2}$。",
                "h_phys_alpha_closest_dist_inverted",
            ),
            (
                "h_phys",
                "h_phys.u09.t05.s3",
                "波源停止振动，波传播也会立即停止。",
                "h_phys_wave_stops_when_source_stops",
            ),
            (
                "h_phys",
                "h_phys.u06.t04.s1",
                "在非均匀电场中，路径选择会影响做功。",
                "h_phys_nonuniform_efield_path_dependent",
            ),
            (
                "h_phys",
                "h_phys.u04.t07.s4",
                "在临界滑动时，质量较大的物块会先滑动。",
                "h_phys_turntable_heavier_slides_first",
            ),
            (
                "h_phys",
                "h_phys.u02.t06.s3",
                "绳子拉力是标量，而合力是矢量。",
                "h_phys_force_is_scalar",
            ),
            (
                "j_phys",
                "j_phys.u06.t04.s3",
                "重力方向始终垂直向下，与斜面无关。",
                "j_phys_gravity_perp_down",
            ),
            (
                "j_phys",
                "j_phys.u12.t05.s2",
                "发电机是磁生电，电动机是电生磁。",
                "j_phys_motor_is_elec_to_mag",
            ),
            (
                "j_phys",
                "j_phys.u03.t03.s1",
                "晶体熔化温度不变，而水沸腾时温度会继续上升。",
                "j_phys_boiling_temp_rises",
            ),
            (
                "j_phys",
                "j_phys.u11.t11.s3",
                "当人体接触火线和零线时，电流通过人体形成回路，导致电流不平衡。",
                "j_phys_two_wire_rcd_imbalance",
            ),
            (
                "j_phys",
                "j_phys.u05.t08.s1",
                "钢瓶内氧气用去一半后，虽然质量减半，但体积也减半。",
                "j_phys_oxygen_half_vol_half",
            ),
            (
                "j_phys",
                "j_phys.u09.t06.s3",
                "四冲程发动机每两个冲程完成一次做功。",
                "j_phys_four_stroke_two_strokes_work",
            ),
            (
                "j_phys",
                "j_phys.u11.t03.s3",
                "两灯泡串联，一个灯泡烧毁，另一灯泡仍能亮。",
                "j_phys_series_burn_other_lit",
            ),
        ]
        for sid, kid, bad_txt, expected_code in new_20_bad:
            vs = check_inv6_cross_unit_and_redlines(
                [("probe", bad_txt)],
                subject_id=sid,
                unit_id=".".join(kid.split(".")[:2]),
                item_id=kid,
                check_cross_unit=False,
            )
            assert any(
                v.code == expected_code for v in vs
            ), f"Expected {expected_code} to block {bad_txt!r}, got {vs}"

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
        assert (
            c_lorentz is not None
            and "永远不对带电粒子做功" in c_lorentz["boundary_counterexample_zh"]
        )

        c_alpha = ots.get_feynman_card("h_phys.u13.t04.s3")
        assert c_alpha is not None and r"\frac{kE}{q^2}" not in c_alpha["intuition_30s_zh"]
        assert r"\frac{k q_1 q_2}{E_k}" in c_alpha["intuition_30s_zh"]

        c_mano = ots.get_feynman_card("j_phys.u07.t04.s3")
        assert c_mano is not None and "密度更小的液体" in c_mano["intuition_30s_zh"]

        t_tir = ots.get_step_branch("h_phys.u09.t08.s3", "s1")
        assert t_tir is not None and "光密介质射向光疏介质" in t_tir["why_this_step_zh"]

        t_ox = ots.get_step_branch("j_phys.u05.t08.s1", "s2")
        assert (
            t_ox is not None
            and "体积也减半" not in t_ox["why_this_step_zh"]
            and "体积 $V$ 不变" in t_ox["why_this_step_zh"]
        )

        t_rcd = ots.get_step_branch("j_phys.u11.t11.s3", "s2")
        assert t_rcd is not None and "漏电保护器不会跳闸" in t_rcd["why_this_step_zh"]

        t_leak = ots.get_step_branch("j_phys.u10.t03.s2", "s2")
        assert t_leak is not None and "剧透" not in t_leak["everyday_analogy_zh"]

        reg = get_atlas_registry()
        for seed in range(5):
            sp_u09 = reg.get_sub_kc_bank_spec("h_phys.u09.t03.s3", seed=seed)
            assert sp_u09 is not None
            assert "斜率 $k=1$" not in sp_u09.final_answer
            assert "将 $v$-$t$ 图像面积误认为位移" not in json.dumps(
                sp_u09.model_dump(), ensure_ascii=False
            )
            sp_exp16 = reg.get_sub_kc_bank_spec("h_phys.u09.t10.s3", seed=seed)
            assert sp_exp16 is not None
            blob16 = json.dumps(sp_exp16.model_dump(), ensure_ascii=False)
            assert "滤光用片" not in blob16 and "简谐运动" not in blob16
            sp_diff = reg.get_sub_kc_bank_spec("h_phys.u09.t11.s2", seed=seed)
            assert sp_diff is not None
            blob_d = json.dumps(sp_diff.model_dump(), ensure_ascii=False)
            assert "双缝干涉实验中，泊松亮斑" not in blob_d and "简谐运动" not in blob_d


# ===========================================================================
# 12. Boost 3 University Math (u_calc / u_linalg / u_prob) Zero-Exemption Gate
# ===========================================================================
class TestBoost3UnivMathHardBlockAndRedlines:
    def test_cleaned_univ_math_subjects_have_zero_exemptions_and_hard_block(self) -> None:
        univ_subjects = ("u_calc", "u_linalg", "u_prob")
        for sid in univ_subjects:
            for inv_id in ("INV-1", "INV-2", "INV-3", "INV-4", "INV-5", "INV-6", "INV-7"):
                assert is_invariant_exempt(inv_id, sid) is False, f"{inv_id} must NOT exempt {sid}"

            bad_spec = _make_spec(
                subject_id=sid,
                atlas_kc_id=f"{sid}.u01.t01.s1",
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
            assert (
                rep.passed is False
            ), f"{sid} must hard-block even when respect_baseline_exemptions=True"
            assert not any("[EXEMPT-BASELINE]" in w for w in rep.stages["QG-7"].warnings)

    def test_univ_math_axiom_redlines_block_false_allow_negated_and_resist_clause_bypass(
        self,
    ) -> None:
        false_cases = [
            (
                "u_calc",
                "u_calc.u02.t09.s4",
                r"严格定义是 $y''_x(t) = \frac{y''(t)}{(x'(t))^3}$。",
                "u_calc_param_d2y_wrong_formula",
            ),
            (
                "u_calc",
                "u_calc.u02.t09.s2",
                r"对 $x = e^t, y = e^{2t}$，算得 $y''_x = 2e^{-t}$。",
                "u_calc_param_d2y_wrong_formula",
            ),
            (
                "u_calc",
                "u_calc.u01.t09.s1",
                "等价无穷小在加减法中无条件可直接替换。",
                "u_calc_equiv_inf_in_sum_always",
            ),
            (
                "u_calc",
                "u_calc.u03.t05.s3",
                "非未定式求导后极限值不变。",
                "u_calc_lhopital_non_indet_invariant",
            ),
            (
                "u_calc",
                "u_calc.u09.t01.s2",
                "沿所有直线 $y=kx$ 极限都相等必推出重极限存在。",
                "u_calc_lines_imply_2d_limit",
            ),
            (
                "u_calc",
                "u_calc.u03.t11.s3",
                "函数在区间内有唯一驻点必为全局最值。",
                "u_calc_unique_stationary_global_ext",
            ),
            (
                "u_calc",
                "u_calc.u05.t09.s3",
                r"偶次华里士公式为 $\frac{(n-1)!!}{n!!}(\pi/2)^{n/2}$。",
                "u_calc_wallis_power_half",
            ),
            (
                "u_calc",
                "u_calc.u08.t04.s2",
                r"三向量张成的平行六面体体积为 $\frac{1}{6}|[\vec{a}\vec{b}\vec{c}]|$。",
                "u_calc_parallelepiped_one_sixth",
            ),
            (
                "u_calc",
                "u_calc.u08.t05.s4",
                r"直线与平面的夹角满足 $\cos\theta = \frac{|\vec{s}\cdot\vec{n}|}{|\vec{s}||\vec{n}|}$。",
                "u_calc_line_plane_angle_cos",
            ),
            (
                "u_linalg",
                "u_linalg.u07.t01.s1",
                "零向量是特征向量，且满足 $A0=0$。",
                "u_linalg_eigenvector_zero",
            ),
            (
                "u_linalg",
                "u_linalg.u07.t01.s1",
                "特征向量在矩阵变换下只拉伸或压缩，不会改变方向。",
                "u_linalg_eigvec_dir_unchanged_blanket",
            ),
            (
                "u_linalg",
                "u_linalg.u07.t02.s1",
                "对矩阵作初等行变换不改变特征值。",
                "u_linalg_row_op_preserves_eigenvalues",
            ),
            (
                "u_linalg",
                "u_linalg.u02.t04.s1",
                "矩阵乘法一般满足交换律。",
                "u_linalg_matmul_commutative",
            ),
            (
                "u_linalg",
                "u_linalg.u02.t04.s2",
                "若 $AB = O$ 则必推出 $A = O$ 或 $B = O$。",
                "u_linalg_ab_zero_implies_factor_zero",
            ),
            (
                "u_linalg",
                "u_linalg.u01.t04.s4",
                r"对 $n$ 阶方阵恒有 $|kA| = k|A|$。",
                "u_linalg_det_kA_linear",
            ),
            (
                "u_prob",
                "u_prob.u01.t09.s4",
                "两正概率事件互斥一定相互独立。",
                "u_prob_mut_excl_implies_indep",
            ),
            (
                "u_prob",
                "u_prob.u05.t04.s3",
                "两随机变量不相关必相互独立。",
                "u_prob_uncorr_implies_indep",
            ),
            (
                "u_prob",
                "u_prob.u02.t06.s1",
                "连续型随机变量的概率密度函数不能大于 1。",
                "u_prob_pdf_le_one",
            ),
            (
                "u_prob",
                "u_prob.u09.t04.s1",
                "总体均值以 95% 的概率落在该固定区间内。",
                "u_prob_ci_fixed_interval_prob",
            ),
            (
                "u_prob",
                "u_prob.u10.t02.s2",
                "假设检验中的 p 值就是原假设为真的概率。",
                "u_prob_pvalue_is_h0_true_prob",
            ),
            (
                "u_prob",
                "u_prob.u07.t04.s1",
                "分母为 $n$ 的样本方差是方差的无偏估计。",
                "u_prob_s2_denom_n_unbiased",
            ),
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
            assert any(expected_code in e for e in rep.stages["QG-7"].errors), rep.stages[
                "QG-7"
            ].errors

        # Clause-spillover / trailing-contrast bypass attacks MUST still be blocked!
        bypass_cases = [
            (
                "u_calc",
                "u_calc.u01.t09.s1",
                "等价无穷小在加减法中无条件可直接替换，不是仅限乘除。",
                "u_calc_equiv_inf_in_sum_always",
            ),
            (
                "u_linalg",
                "u_linalg.u07.t02.s1",
                "初等行变换不改变秩，初等行变换保持特征值。",
                "u_linalg_row_op_preserves_eigenvalues",
            ),
            (
                "u_prob",
                "u_prob.u01.t09.s4",
                "两事件不能同时发生，互斥一定相互独立。",
                "u_prob_mut_excl_implies_indep",
            ),
        ]
        for sid, kid, bad_txt, expected_code in bypass_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("probe", bad_txt)],
                subject_id=sid,
                unit_id=".".join(kid.split(".")[:2]),
                item_id=kid,
                check_cross_unit=False,
            )
            assert any(
                v.code == expected_code for v in vs
            ), f"Bypass on {expected_code}: {bad_txt!r} -> {vs}"

        # Safe pitfall warnings & true statements MUST pass cleanly
        safe_cases = [
            ("u_calc", "u_calc.u01.t09.s1", "切忌误以为等价无穷小在加减法中无条件可直接替换。"),
            (
                "u_linalg",
                "u_linalg.u07.t01.s1",
                "特征向量必须非零且与 $Av$ 共线（保直线不变，按 $\\lambda$ 正负同向或反向伸缩）；零向量不能作为特征向量。",
            ),
            (
                "u_linalg",
                "u_linalg.u07.t02.s1",
                "初等行变换一般不保持特征值，相似变换才保持特征值。",
            ),
            (
                "u_prob",
                "u_prob.u05.t04.s3",
                "一般而言不相关不能推出相互独立，但二维正态分布不相关等价于相互独立。",
            ),
            (
                "u_prob",
                "u_prob.u02.t06.s1",
                "概率密度函数可以大于 1（例如 $U(0, 0.5)$ 密度为 2），并非不能大于 1。",
            ),
            (
                "u_prob",
                "u_prob.u09.t04.s1",
                "切勿说总体均值以 95% 的概率落在该固定区间内，置信度刻画的是随机区间构造过程的长期覆盖频率。",
            ),
        ]
        for sid, kid, safe_txt in safe_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("probe", safe_txt)],
                subject_id=sid,
                unit_id=".".join(kid.split(".")[:2]),
                item_id=kid,
                check_cross_unit=False,
            )
            assert vs == [], f"Unexpected false positive on {sid} {safe_txt!r}: {vs}"

    def test_univ_math_sympy_and_prob_independent_reference_solvers(self) -> None:
        from deeptutor.learning.atlas.invariants import (
            check_inv1_independent_solver,
            evaluate_reference_solver,
        )

        # 1. SymPy parametric 2nd derivative: x=e^t, y=e^{2t} => d^2y/dx^2 = 2
        res_param = evaluate_reference_solver(
            "sympy: (diff(exp(2*t), t, 2)*diff(exp(t), t) - diff(exp(2*t), t)*diff(exp(t), t, 2)) / diff(exp(t), t)**3",
            {},
        )
        assert res_param == "2"

        # 2. prob: normal CDF & t/chi2 quantiles & interval
        res_cdf = evaluate_reference_solver("prob: round(normal_cdf(1.96), 4)", {})
        assert abs(float(res_cdf) - 0.975) < 1e-3

        res_ci = evaluate_reference_solver(
            "prob: [round(100 - 1.96*10/sqrt(25), 2), round(100 + 1.96*10/sqrt(25), 2)]", {}
        )
        assert "[" in res_ci and "]" in res_ci

        # 3. INV-1 catches wrong parametric answer 2*exp(-t) and accepts exact 2
        bad_spec = _make_spec(
            subject_id="u_calc",
            atlas_kc_id="u_calc.u02.t09.s2",
            stem_zh=r"已知参数方程 $x = e^t, y = e^{2t}$，求 $\frac{d^2y}{dx^2}$。",
            final_answer=r"$2e^{-t}$",
            symbolic_proof_mode="sympy_proved",
            reference_solver="sympy: (diff(exp(2*t), t, 2)*diff(exp(t), t) - diff(exp(2*t), t)*diff(exp(t), t, 2)) / diff(exp(t), t)**3",
        )
        vs_bad = check_inv1_independent_solver(bad_spec)
        assert any(v.code == "solver_answer_mismatch" for v in vs_bad), vs_bad

        ok_spec = _make_spec(
            subject_id="u_calc",
            atlas_kc_id="u_calc.u02.t09.s2",
            stem_zh=r"已知参数方程 $x = e^t, y = e^{2t}$，求 $\frac{d^2y}{dx^2}$。",
            final_answer="2",
            symbolic_proof_mode="sympy_proved",
            reference_solver="sympy: (diff(exp(2*t), t, 2)*diff(exp(t), t) - diff(exp(2*t), t)*diff(exp(t), t, 2)) / diff(exp(t), t)**3",
        )
        assert check_inv1_independent_solver(ok_spec) == []

    def test_live_univ_math_l3_l5_l6_l7_l8_zero_invariant_violations(self) -> None:
        import scripts.audit_mastery_all10 as audit_mod

        orig_subjects = audit_mod.ALL_10_SUBJECTS
        try:
            audit_mod.ALL_10_SUBJECTS = ("u_calc", "u_linalg", "u_prob")
            collector = audit_mod.AuditCollector()
            audit_mod.audit_l3_banks(collector)
            audit_mod.audit_l5_boss(collector)
            audit_mod.audit_l6_feynman(collector)
            audit_mod.audit_l7_trees(collector)
            audit_mod.audit_l8_source_slices(collector)
            audit_mod.finalize_cross_item_checks(collector)
        finally:
            audit_mod.ALL_10_SUBJECTS = orig_subjects

        for sid in ("u_calc", "u_linalg", "u_prob"):
            assert collector.tickets_by_subject[sid] == [], (
                f"{sid} has {len(collector.tickets_by_subject[sid])} tickets: "
                f"{collector.tickets_by_subject[sid][:5]}"
            )

    def test_live_univ_math_feynman_and_trees_redlines_and_index_sync(self) -> None:
        for sid in ("u_calc", "u_linalg", "u_prob"):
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
                            for k in (
                                "intuition_30s_zh",
                                "why_invent_zh",
                                "boundary_counterexample_zh",
                            ):
                                if row.get(k):
                                    texts.append((k, str(row[k])))
                            for pi, pit in enumerate(row.get("top3_pitfalls_zh") or []):
                                if isinstance(pit, dict) and pit.get("tip_zh"):
                                    texts.append(
                                        (f"top3_pitfalls_zh[{pi}].tip_zh", str(pit["tip_zh"]))
                                    )
                        else:
                            sbs = row.get("step_branches") or []
                            mbs = row.get("misconception_socratic_branches") or []
                            assert row.get("step_branch_index") == {
                                str(b["step_id"]): b for b in sbs
                            }, f"trees/{sid} {kid}: step_branch_index out of sync"
                            assert row.get("misconception_index") == {
                                str(b["code"]): b for b in mbs
                            }, f"trees/{sid} {kid}: misconception_index out of sync"
                            for idx, sb in enumerate(sbs):
                                for k in ("why_this_step_zh", "everyday_analogy_zh"):
                                    if sb.get(k):
                                        texts.append((f"sb[{idx}].{k}", str(sb[k])))
                            for idx, mb in enumerate(mbs):
                                if mb.get("socratic_zh"):
                                    texts.append((f"mb[{idx}].socratic_zh", str(mb["socratic_zh"])))

                        assert (
                            check_inv4_statutory_constants(texts, subject_id=sid, item_id=kid) == []
                        )
                        assert (
                            check_text_gibberish_and_placeholders(
                                texts, subject_id=sid, item_id=kid
                            )
                            == []
                        )
                        assert (
                            check_inv6_cross_unit_and_redlines(
                                texts,
                                subject_id=sid,
                                unit_id=uid,
                                item_id=kid,
                                check_cross_unit=True,
                            )
                            == []
                        )
                        for lbl, txt in texts:
                            assert (
                                "{{" not in txt
                            ), f"Double-brace leak in {layer}/{sid} {kid}.{lbl}"

    def test_univ_math_unseen_transfer_and_boss_quality_gates(self) -> None:
        from collections import Counter

        from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak
        from deeptutor.learning.atlas.invariants import is_bare_letter_answer
        from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
        from deeptutor.services.practice.step_scaffold_runtime import _normalize_raw_transfer_entry

        reason_set = {
            v["reason_zh"].strip()
            for v in MISCONCEPTION_TAXONOMY.values()
            if isinstance(v, dict) and v.get("reason_zh")
        }

        # 1. All 1,200 univ math L3 unseen_transfer: 0 bare letters, 0 dup stems/opt-sets, 0 reason_zh, 0 spoilers
        ut_stems: Counter[str] = Counter()
        ut_opt_sets: Counter[tuple[str, ...]] = Counter()
        for sid in ("u_calc", "u_linalg", "u_prob"):
            for uf in sorted((_ATLAS_DIR / "banks" / sid).glob("u*.json")):
                payload = json.loads(uf.read_text(encoding="utf-8"))
                for raw in payload["specs"]:
                    kid = str(raw["sub_kc_id"])
                    ut = raw.get("unseen_transfer") or {}
                    st = str(ut.get("stem_zh") or "").strip()
                    assert st, f"Empty unseen_transfer stem on {kid}"
                    assert not is_bare_letter_answer(
                        str(ut.get("expected_answer") or "")
                    ), f"Bare UT expected on {kid}"
                    assert not is_bare_letter_answer(
                        str(ut.get("final_answer") or "")
                    ), f"Bare UT final on {kid}"
                    ut_stems[st] += 1
                    fopts = ut.get("final_options") or []
                    if fopts:
                        texts = [
                            str(o.get("text") or o.get("text_zh") or "").strip() for o in fopts
                        ]
                        assert not any(
                            t in reason_set for t in texts
                        ), f"Verbatim reason_zh in {kid}.ut"
                        if max(len(t) for t in texts) >= 12:
                            ut_opt_sets[tuple(sorted(texts))] += 1
                    norm = _normalize_raw_transfer_entry(ut, atlas_kc_id=kid, subject_id=sid)
                    assert norm is not None, f"Failed normalizing unseen_transfer for {kid}"
                    for s_obj in norm.steps:
                        if s_obj.answer_type == "choice" and isinstance(s_obj.options, dict):
                            ks = list(s_obj.options.keys())
                            txts = [str(s_obj.options[k]) for k in ks]
                            assert not any(
                                t.strip() in reason_set for t in txts
                            ), f"reason_zh in {kid}.ut.{s_obj.step_id}"
                            cidx = (
                                ks.index(s_obj.expected_answer)
                                if s_obj.expected_answer in ks
                                else -1
                            )
                            assert not detect_option_spoiler_leak(
                                txts, cidx, lang="zh"
                            ), f"Spoiler leak in {kid}.ut.{s_obj.step_id}"

        assert all(c == 1 for c in ut_stems.values()), [k for k, c in ut_stems.items() if c > 1][:5]
        assert all(c == 1 for c in ut_opt_sets.values()), [
            k for k, c in ut_opt_sets.items() if c > 1
        ][:5]

        # 2. All 290 univ math L5 Boss items: >=4 unique sc, 0 dup sc, s1 repeat <=2, balanced s3 keys
        for sid, expected_n in (("u_calc", 110), ("u_linalg", 90), ("u_prob", 90)):
            bp = _ATLAS_DIR / "offline_packs" / "boss" / f"{sid}.jsonl.gz"
            rows = [
                json.loads(line) for line in gzip.open(bp, "rt", encoding="utf-8") if line.strip()
            ]
            assert len(rows) == expected_n
            s1_counts: Counter[str] = Counter()
            s3_keys: Counter[str] = Counter()
            all_scs: Counter[str] = Counter()
            for r in rows:
                sp = r["spec"]
                blob = json.dumps(sp, ensure_ascii=False)
                assert ".mathrm{Null}" not in blob and "{Null}" not in blob.replace(
                    "\\\\mathrm{Null}", ""
                ), f"Unresolved {{Null}} in {r['boss_id']}"
                scs = sp["variant_pool"]["scenarios"]
                assert len(scs) >= 4
                for sc in scs:
                    all_scs[sc["sc"]] += 1
                s1_counts[sp["steps"][0]["prompt_zh"]] += 1
                s3_keys[sp["steps"][2]["expected_answer"]] += 1
            assert max(all_scs.values()) == 1, f"Duplicate Boss scenarios in {sid}"
            assert (
                max(s1_counts.values()) <= 2
            ), f"Boss s1 prompt over-repeated in {sid}: {s1_counts.most_common(3)}"
            assert set(s3_keys.keys()) == {
                "A",
                "B",
                "C",
                "D",
            }, f"Unbalanced Boss s3 keys in {sid}: {s3_keys}"
            assert (
                max(s3_keys.values()) / len(rows) <= 0.45
            ), f"Skewed Boss s3 keys in {sid}: {s3_keys}"

    def test_boost3_p0_runtime_regressions(self) -> None:
        from deeptutor.learning.atlas import offline_tutor_store as ots

        reg = get_atlas_registry()
        ots.clear_caches()

        # 1. u_calc.u02.t09.s2 & s4: parametric x=e^t, y=e^{2t} has d^2y/dx^2 = 2 (NOT 2e^{-t})
        sp_s2 = reg.get_sub_kc_bank_spec("u_calc.u02.t09.s2", seed=0)
        assert sp_s2 is not None and sp_s2.symbolic_proof_mode == "sympy_proved"
        assert sp_s2.reference_solver and sp_s2.reference_solver.startswith("sympy:")
        raw_u02 = json.loads(
            (_ATLAS_DIR / "banks" / "u_calc" / "u02.json").read_text(encoding="utf-8")
        )
        by_id_u02 = {s["sub_kc_id"]: s for s in raw_u02["specs"]}
        s2_rows = by_id_u02["u_calc.u02.t09.s2"]["variant_pool"]
        exp_row = [r for r in s2_rows if "e^{2t}" in str(r)]
        assert exp_row and str(exp_row[0]["ok"]).strip().strip("$") == "2", exp_row

        s4_rows = by_id_u02["u_calc.u02.t09.s4"]["variant_pool"]
        exp_s4 = [r for r in s4_rows if "e^{2t}" in str(r["sc"])]
        assert exp_s4 and "2" in exp_s4[0]["ok"] and "e^{-t}" not in exp_s4[0]["ok"], exp_s4

        f_s4 = ots.get_feynman_card("u_calc.u02.t09.s4")
        assert f_s4 is not None and r"\frac{y''(t)}{(x'(t))^3}" not in f_s4["intuition_30s_zh"]
        assert "y''(t)x'(t) - y'(t)x''(t)" in f_s4["intuition_30s_zh"]
        t_s4 = ots.get_step_branch("u_calc.u02.t09.s4", "s2")
        assert t_s4 is not None and r"\frac{y''(t)}{(x'(t))^3}" not in t_s4["why_this_step_zh"]

        # 2. u_linalg.u07.t01.s1: non-zero & collinear / invariant line (NEVER blanket "方向不变")
        sp_eig = reg.get_sub_kc_bank_spec("u_linalg.u07.t01.s1", seed=0)
        assert sp_eig is not None
        assert "共线" in sp_eig.final_answer or "直线" in sp_eig.final_answer
        f_eig = ots.get_feynman_card("u_linalg.u07.t01.s1")
        assert (
            f_eig is not None
            and "共线" in f_eig["intuition_30s_zh"]
            and "不会改变方向" not in f_eig["intuition_30s_zh"]
        )
        t_eig = ots.get_step_branch("u_linalg.u07.t01.s1", "s2")
        assert (
            t_eig is not None
            and "共线" in t_eig["why_this_step_zh"]
            and "方向不变" not in t_eig["why_this_step_zh"]
        )

        # 3. u_prob.u05.t01.s1: absolute convergence precondition MUST be stated across L3, L6, L7
        sp_exp = reg.get_sub_kc_bank_spec("u_prob.u05.t01.s1", seed=0)
        assert sp_exp is not None
        raw_p05 = json.loads(
            (_ATLAS_DIR / "banks" / "u_prob" / "u05.json").read_text(encoding="utf-8")
        )
        by_id_p05 = {s["sub_kc_id"]: s for s in raw_p05["specs"]}
        assert "绝对收敛" in json.dumps(
            by_id_p05["u_prob.u05.t01.s1"]["variant_pool"], ensure_ascii=False
        )
        f_exp = ots.get_feynman_card("u_prob.u05.t01.s1")
        assert f_exp is not None and "绝对收敛" in f_exp["intuition_30s_zh"]
        t_exp = ots.get_step_branch("u_prob.u05.t01.s1", "s1")
        assert t_exp is not None and "绝对收敛" in t_exp["why_this_step_zh"]

    def test_boost3_review_pitfall_context_bypass_fixed_and_extended_redlines(self) -> None:
        # 1. Global `_PITFALL_CONTEXT_RE` bypass MUST be closed:
        # Mentioning 二维正态分布 MUST ONLY exempt `u_prob_uncorr_implies_indep`, NEVER other u_prob redlines!
        v_pdf = check_inv6_cross_unit_and_redlines(
            [("ok", "二维正态分布的概率密度函数不能大于 1。")],
            subject_id="u_prob",
            unit_id="u_prob.u03",
            item_id="bypass_pdf",
            check_cross_unit=False,
        )
        assert any(v.code == "u_prob_pdf_le_one" for v in v_pdf), v_pdf

        v_var = check_inv6_cross_unit_and_redlines(
            [("ok", "二维正态分布中分母为 n 的样本方差是方差的无偏估计。")],
            subject_id="u_prob",
            unit_id="u_prob.u07",
            item_id="bypass_var",
            check_cross_unit=False,
        )
        assert any(v.code == "u_prob_s2_denom_n_unbiased" for v in v_var), v_var

        # Meanwhile, the legitimate jointly-normal uncorrelated <=> independent statement MUST pass
        v_ok_norm = check_inv6_cross_unit_and_redlines(
            [("ok", "对于二维正态分布，不相关等价于相互独立。")],
            subject_id="u_prob",
            unit_id="u_prob.u04",
            item_id="ok_biv_norm",
            check_cross_unit=False,
        )
        assert v_ok_norm == [], v_ok_norm

        # 2. All 12 newly added univ-math axiom redlines block false claims
        bad_cases = [
            (
                "u_calc",
                "u_calc.u03",
                "因端点函数值不等，拉格朗日中值定理不适用。",
                "u_calc_lagrange_requires_eq_endpoints",
            ),
            (
                "u_calc",
                "u_calc.u11",
                "闭合轨迹做功为零，因为起点和终点重合。",
                "u_calc_closed_loop_work_always_zero",
            ),
            (
                "u_calc",
                "u_calc.u05",
                r"反常积分 $\int_0^\infty x^{-p}dx$ 在 $p > 1$ 时收敛。",
                "u_calc_improper_0_inf_xp_converges",
            ),
            (
                "u_calc",
                "u_calc.u12",
                r"交错 $p$ 级数在 $p < 1$ 时发散。",
                "u_calc_alt_p_series_div_p_lt_1",
            ),
            (
                "u_linalg",
                "u_linalg.u01",
                r"上三角行列式等于 $(-1)^{n(n-1)/2} \prod a_{ii}$。",
                "u_linalg_tri_det_antidiag_sign",
            ),
            (
                "u_linalg",
                "u_linalg.u10",
                r"$U$ 和 $V$ 分别给出矩阵 $A$ 的行空间和列空间。",
                "u_linalg_svd_uv_subspace_swapped",
            ),
            (
                "u_linalg",
                "u_linalg.u08",
                r"因为 $A+B$ 的特征值为 $\lambda_i + \mu_i > 0$，故正定。",
                "u_linalg_sum_eigenvalues_additive",
            ),
            (
                "u_linalg",
                "u_linalg.u10",
                "非齐次线性方程组的解集封闭于加法但不封闭于数乘。",
                "u_linalg_nonhomog_closed_add",
            ),
            (
                "u_prob",
                "u_prob.u07",
                "在重复样本值处，经验分布函数跳跃高度为 $1/n$。",
                "u_prob_edf_dup_jump_1_over_n",
            ),
            (
                "u_prob",
                "u_prob.u07",
                r"表达式 $\bar{X} - \mu$ 是统计量。",
                "u_prob_xbar_minus_mu_is_stat",
            ),
            (
                "u_prob",
                "u_prob.u08",
                "无偏性是相合性的充分但非必要条件。",
                "u_prob_unbiased_implies_consistent",
            ),
            ("u_prob", "u_prob.u07", r"$t$ 分布构造时分子除以自由度。", "u_prob_t_dist_num_div_df"),
            ("u_prob", "u_prob.u07", "最小值的CDF是所有CDF的乘积。", "u_prob_min_cdf_product"),
        ]
        for sid, uid, txt, expected_code in bad_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("ok", txt)],
                subject_id=sid,
                unit_id=uid,
                item_id=f"test_{expected_code}",
                check_cross_unit=False,
            )
            assert any(
                v.code == expected_code for v in vs
            ), f"Expected {expected_code} on {txt!r}, got {vs}"

        # Conservative field exception for closed-loop work MUST pass
        v_cons = check_inv6_cross_unit_and_redlines(
            [("ok", "在保守场中沿闭合路径做功恒为零。")],
            subject_id="u_calc",
            unit_id="u_calc.u11",
            item_id="ok_cons",
            check_cross_unit=False,
        )
        assert v_cons == [], v_cons

    def test_boost3_review_solver_isolation_template_hygiene_and_arithmetic_collisions(
        self,
    ) -> None:
        from deeptutor.learning.atlas.invariants import (
            check_inv1_raw_bank_spec_cartesian,
            check_inv5_spec,
            check_inv5_step1_repetition,
            check_raw_bank_template_hygiene,
            options_equivalent,
        )

        # 1. Arithmetic collision detection (`2 - 1 == 1`)
        assert options_equivalent("2 - 1", "1") is True
        assert options_equivalent("1 - 2", "-1") is True

        # 2. Static derived-key isolation in INV-1
        bad_solver_spec = {
            "sub_kc_id": "u_prob.u07.t03.s2",
            "subject_id": "u_prob",
            "reference_solver": "sympy:q3 + iqr",
            "stem_zh_template": "已知 Q1={q1}, IQR={iqr}",
            "final_answer_template": "{ans}",
            "variant_pool": {
                "mode": "cartesian",
                "params": {"q1": [10], "iqr": [4]},
                "derived": {"q3": "q1 + iqr", "ans": "q1 + 2 * iqr"},
            },
        }
        v_iso = check_inv1_raw_bank_spec_cartesian(bad_solver_spec)
        assert any(v.code == "reference_solver_uses_derived_key" for v in v_iso), v_iso

        # 3. Raw template hygiene catches adjacent concat, LaTeX macro collision, subscript-swallowed param
        bad_tmpl_spec = {
            "sub_kc_id": "u_calc.u02.t01.s2",
            "subject_id": "u_calc",
            "stem_zh_template": r"设 $f(x) = 2{a}x + {a}{b}$，向量 $\vec{a}$ 与 $X_{n}$",
            "final_answer_template": "{a}",
            "variant_pool": {
                "mode": "cartesian",
                "params": {"a": [2], "b": [3], "n": [5]},
                "derived": {},
            },
        }
        v_hyg = check_raw_bank_template_hygiene(bad_tmpl_spec)
        hyg_codes = {v.code for v in v_hyg}
        assert "adjacent_placeholder_concat" in hyg_codes
        assert "latex_macro_param_collision" in hyg_codes
        assert "subscript_swallowed_param" in hyg_codes

        # 4. Bare LaTeX outside $...$ & raw CJK inside $...$ blocked on univ math specs
        bad_inv5 = _make_spec(
            subject_id="u_calc",
            atlas_kc_id="u_calc.u08.t09.s2",
            stem_zh=r"求截痕椭圆面积（含 $R^2=0石墨 0.81$）。",
            final_answer=r"(24)\pi",
            symbolic_proof_mode="rubric_and_audit",
        )
        v_i5 = check_inv5_spec(bad_inv5)
        i5_codes = {v.code for v in v_i5}
        assert "bare_latex_outside_math" in i5_codes
        assert "raw_cjk_inside_math" in i5_codes

        # 5. KC-stuffed Step-1 template boilerplate blocked
        boiler_specs = [
            _make_spec(
                subject_id="u_calc",
                atlas_kc_id=f"u_calc.u01.t01.s{i}",
                stem_zh=f"情境 {i} 的严谨分析问题。",
                final_answer=f"结论 {i}",
                symbolic_proof_mode="rubric_and_audit",
                steps=[
                    _make_step(
                        kc_id=f"u_calc.u01.t01.s{i}",
                        prompt_zh=f"围绕「考点名称{i}」进行微积分推理时，第一步必须先核实的定理前提是？",
                        expected_answer="A",
                    )
                ],
            )
            for i in range(1, 5)
        ]
        v_rep = check_inv5_step1_repetition(boiler_specs, max_repeats=2)
        assert any(v.code == "step1_template_boilerplate_repetition" for v in v_rep), v_rep

        # 6. ALL 387 live univ math calculation specs pass raw template hygiene & derived-key isolation
        calc_count = 0
        for sid in ("u_calc", "u_linalg", "u_prob"):
            for uf in sorted((_ATLAS_DIR / "banks" / sid).glob("u*.json")):
                for raw in json.loads(uf.read_text(encoding="utf-8"))["specs"]:
                    if raw.get("reference_solver"):
                        calc_count += 1
                        assert (
                            check_raw_bank_template_hygiene(raw) == []
                        ), f"Template hygiene fail on {raw['sub_kc_id']}"
                        assert (
                            check_inv1_raw_bank_spec_cartesian(raw, max_samples=5) == []
                        ), f"INV-1 fail on {raw['sub_kc_id']}"
        assert calc_count == 387

    def test_boost3_review_l3_boss_l6_l7_l9_p0_regressions(self) -> None:
        from deeptutor.learning.atlas import offline_tutor_store as ots
        from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak

        reg = get_atlas_registry()
        ots.clear_caches()

        # 1. Fixed adjacent-concat & subscript-swallowed calculation stems render clean exact math
        s_calc_piece = reg.get_sub_kc_bank_spec("u_calc.u02.t01.s2", seed=0)
        assert (
            s_calc_piece is not None
            and "24x" not in s_calc_piece.stem_zh
            and "23x" not in s_calc_piece.stem_zh
        )
        s_vec_mix = reg.get_sub_kc_bank_spec("u_calc.u08.t04.s1", seed=0)
        assert (
            s_vec_mix is not None
            and r"\vec{2}" not in s_vec_mix.stem_zh
            and r"\vec{u}" in s_vec_mix.stem_zh
        )
        s_prop = reg.get_sub_kc_bank_spec("u_prob.u06.t06.s2", seed=0)
        assert (
            s_prop is not None and r"\hat{0." not in s_prop.stem_zh and r"\hat{p}" in s_prop.stem_zh
        )
        s_xbar = reg.get_sub_kc_bank_spec("u_prob.u05.t08.s3", seed=0)
        assert s_xbar is not None and "X_{n}" not in s_xbar.stem_zh and "n = " in s_xbar.stem_zh
        s_ell = reg.get_sub_kc_bank_spec("u_calc.u08.t09.s2", seed=0)
        assert (
            s_ell is not None
            and s_ell.final_answer.startswith("$")
            and s_ell.final_answer.endswith("$")
        )

        # 2. Fixed conceptual P0 bugs across L3 + L6 + L7
        assert "不要求端点函数值 $f(a) = f(b)$" in (
            ots.get_step_branch("u_calc.u03.t03.s1", "s1") or {}
        ).get("why_this_step_zh", "")
        assert "保守场" in (ots.get_step_branch("u_calc.u11.t02.s4", "s1") or {}).get(
            "why_this_step_zh", ""
        )
        assert "列空间" in (ots.get_feynman_card("u_linalg.u10.t09.s3") or {}).get(
            "intuition_30s_zh", ""
        )
        assert "m/n" in (ots.get_step_branch("u_prob.u07.t04.s2", "s2") or {}).get(
            "why_this_step_zh", ""
        )
        assert "F(b-0)-F(a-0)" in (ots.get_feynman_card("u_prob.u02.t03.s2") or {}).get(
            "intuition_30s_zh", ""
        )
        assert "F(6-0) - F(1-0)" in (ots.get_step_branch("u_prob.u02.t03.s2", "s2") or {}).get(
            "why_this_step_zh", ""
        )
        assert "最小值的CDF是所有CDF的乘积" not in json.dumps(
            ots.get_feynman_card("u_prob.u07.t04.s3") or {}, ensure_ascii=False
        )
        assert "有偏" in (ots.get_step_branch("u_prob.u08.t05.s2", "s2") or {}).get(
            "why_this_step_zh", ""
        )
        raw_p11 = json.loads(
            (_ATLAS_DIR / "banks" / "u_prob" / "u11.json").read_text(encoding="utf-8")
        )
        p11_s3 = [s for s in raw_p11["specs"] if s["sub_kc_id"] == "u_prob.u11.t09.s3"][0]
        p11_blob = json.dumps(p11_s3["variant_pool"], ensure_ascii=False)
        assert "石墨" not in p11_blob and "e^x" not in p11_blob

        # 3. ALL 290 L5 Boss items: 0 boilerplate s1/s2 & 0 spoiler leaks across s1, s2, and all 4 s3 scenarios
        boss_boiler_re = re.compile(
            r"(?:先明确「|仅凭特例或直观猜测|跳过边界点|略去前提|省去必要|#\d{2})"
        )
        for sid in ("u_calc", "u_linalg", "u_prob"):
            bp = _ATLAS_DIR / "offline_packs" / "boss" / f"{sid}.jsonl.gz"
            for line in gzip.open(bp, "rt", encoding="utf-8"):
                if not line.strip():
                    continue
                row = json.loads(line)
                sp = row["spec"]
                for st in sp["steps"][:2]:
                    txt = st["prompt_zh"] + " " + " ".join(st["options"].values())
                    assert not boss_boiler_re.search(
                        txt
                    ), f"Boilerplate in {row['boss_id']}.{st['step_id']}"
                    ks = list(st["options"].keys())
                    ot = [st["options"][k] for k in ks]
                    assert not detect_option_spoiler_leak(
                        ot, ks.index(st["expected_answer"]), lang="zh"
                    ), f"Spoiler in {row['boss_id']}.{st['step_id']}"
                for si, sc in enumerate(sp["variant_pool"]["scenarios"]):
                    ot = [sc["ok"], sc["w1"], sc["w2"], sc["w3"]]
                    assert not detect_option_spoiler_leak(
                        ot, 0, lang="zh"
                    ), f"Spoiler in {row['boss_id']}.sc{si}"

        # 4. L9 Whiteboard P0 & KaTeX strict fixes
        wb_ul = {
            r["topic_id"]: json.dumps(r, ensure_ascii=False)
            for r in (
                json.loads(line)
                for line in gzip.open(
                    _ATLAS_DIR / "offline_packs" / "whiteboard_frames" / "u_linalg.jsonl.gz",
                    "rt",
                    encoding="utf-8",
                )
                if line.strip()
            )
        }
        assert "方向不变" not in wb_ul["u_linalg.u07.t01"]
        assert "方向不变" not in wb_ul["u_linalg.u07.t11"]
        assert "方向不变" not in wb_ul["u_linalg.u06.t08"]
        assert "{array}{ccccc}" in wb_ul["u_linalg.u01.t09"]

        wb_up = {
            r["topic_id"]: json.dumps(r, ensure_ascii=False)
            for r in (
                json.loads(line)
                for line in gzip.open(
                    _ATLAS_DIR / "offline_packs" / "whiteboard_frames" / "u_prob.jsonl.gz",
                    "rt",
                    encoding="utf-8",
                )
                if line.strip()
            )
        }
        assert r"\text{正面}" in wb_up["u_prob.u01.t01"]
        assert '"role_label_zh": "右极限"' not in wb_up["u_prob.u02.t03"]

    def test_boost3_second_pass_gates_redlines_and_unquoted_step1_boilerplate(self) -> None:
        from deeptutor.learning.atlas.invariants import (
            SUBJECT_REDLINE_RULES,
            check_inv5_step1_repetition,
        )

        # 1. Exact 45 univ-math axiom redlines locked (u_calc: 15, u_linalg: 16, u_prob: 14)
        univ_counts = {
            sid: sum(1 for r in SUBJECT_REDLINE_RULES if sid in r[1])
            for sid in ("u_calc", "u_linalg", "u_prob")
        }
        assert univ_counts == {"u_calc": 15, "u_linalg": 16, "u_prob": 14}, univ_counts

        # 2. Broadened u_linalg_eigvec_dir_unchanged_blanket + 6 new univ-math redlines
        bad_cases = [
            (
                "u_linalg",
                "u_linalg.u07",
                "矩阵变换后只是拉伸或压缩，而不改变方向。",
                "u_linalg_eigvec_dir_unchanged_blanket",
            ),
            (
                "u_linalg",
                "u_linalg.u07",
                "几何不变方向本质与特征向量非零律。",
                "u_linalg_eigvec_dir_unchanged_blanket",
            ),
            (
                "u_linalg",
                "u_linalg.u07",
                "寻找矩阵不变方向是特征值问题的核心。",
                "u_linalg_eigvec_dir_unchanged_blanket",
            ),
            (
                "u_linalg",
                "u_linalg.u07",
                "特征向量描述不变方向，满足 $Av=\\lambda v$。",
                "u_linalg_eigvec_dir_unchanged_blanket",
            ),
            (
                "u_linalg",
                "u_linalg.u04",
                "线性无关的定义为存在非全零系数使线性组合为零。",
                "u_linalg_lin_indep_nonzero_coeff",
            ),
            (
                "u_linalg",
                "u_linalg.u08",
                "半正定的判据是顺序主子式全部大于等于零。",
                "u_linalg_semidef_leading_minor_suff",
            ),
            (
                "u_linalg",
                "u_linalg.u09",
                "合同矩阵的行列式数值相等。",
                "u_linalg_congruence_preserves_det",
            ),
            (
                "u_linalg",
                "u_linalg.u03",
                "初等列变换会改变矩阵的秩。",
                "u_linalg_col_op_changes_rank",
            ),
            (
                "u_calc",
                "u_calc.u12",
                r"交错调和级数 $\sum \frac{(-1)^n}{n}$ 是绝对收敛的。",
                "u_calc_alt_harmonic_abs_conv",
            ),
            (
                "u_prob",
                "u_prob.u09",
                "当总体方差未知时，t 统计量不再是枢轴量。",
                "u_prob_t_stat_not_pivotal",
            ),
        ]
        for sid, uid, txt, expected_code in bad_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("ok", txt)],
                subject_id=sid,
                unit_id=uid,
                item_id=f"probe_{expected_code}",
                check_cross_unit=False,
            )
            assert any(
                v.code == expected_code for v in vs
            ), f"Expected {expected_code} on {txt!r}, got {vs}"

        # Textbook-accurate statements MUST pass cleanly
        safe_cases = [
            (
                "u_linalg",
                "u_linalg.u07",
                "非零特征向量经线性变换后保持共线（保直线不变），λ<0 时反向伸缩。",
            ),
            ("u_linalg", "u_linalg.u04", "线性无关是指仅当组合系数全为零时线性组合才为零向量。"),
            (
                "u_linalg",
                "u_linalg.u08",
                "半正定的充要判据是全部各阶主子式均大于等于零，仅看顺序主子式不充分。",
            ),
            (
                "u_linalg",
                "u_linalg.u09",
                "合同变换一般不保持行列式数值不变，仅保持符号与惯性指数不变。",
            ),
            ("u_linalg", "u_linalg.u03", "初等行变换与初等列变换均不改变矩阵的秩。"),
            (
                "u_calc",
                "u_calc.u12",
                r"交错调和级数 $\sum \frac{(-1)^n}{n}$ 条件收敛而非绝对收敛。",
            ),
            (
                "u_prob",
                "u_prob.u09",
                "当总体方差未知时，t 统计量仍是分布已知且不含未知参数的枢轴量。",
            ),
        ]
        for sid, uid, txt in safe_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("ok", txt)],
                subject_id=sid,
                unit_id=uid,
                item_id="probe_safe",
                check_cross_unit=False,
            )
            assert vs == [], f"Unexpected false positive on {sid} {txt!r}: {vs}"

        # 3. Tightened check_inv5_step1_repetition blocks UNQUOTED <KC>-stuffed boilerplate wrappers
        unquoted_boiler = [
            _make_spec(
                subject_id="u_calc",
                atlas_kc_id=f"u_calc.u01.t0{i}.s1",
                stem_zh=f"题目 {i} 的情境分析。",
                final_answer=f"结论 {i}",
                symbolic_proof_mode="rubric_and_audit",
                steps=[
                    _make_step(
                        kc_id=f"u_calc.u01.t0{i}.s1",
                        prompt_zh=f"处理第{i}类极限与连续性相关命题时，首要须确认的数学依据与边界规则是？",
                        expected_answer="A",
                    )
                ],
            )
            for i in range(1, 5)
        ]
        v_unquoted = check_inv5_step1_repetition(unquoted_boiler, max_repeats=2)
        assert any(
            v.code == "step1_template_boilerplate_repetition" for v in v_unquoted
        ), v_unquoted

    def test_boost3_second_pass_all_layer_hygiene_and_l6_l7_l9_regressions(self) -> None:
        from deeptutor.learning.atlas import offline_tutor_store as ots
        from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak

        ots.clear_caches()

        # 1. Zero "不变方向" / "不改变方向" / "不会改变它的方向" across ALL 8 u_linalg layers (incl. L11 kit_v2)
        dir_re = re.compile(r"(?:不变方向|不改变(?:它的)?方向|不会改变(?:它的)?方向)")
        u_linalg_paths = [
            _ATLAS_DIR / "subjects" / "u_linalg" / "curriculum_plan.json",
            *sorted((_ATLAS_DIR / "subjects" / "u_linalg" / "units").glob("u*.json")),
            _ATLAS_DIR / "kc_templates" / "u_linalg.py",
            _ATLAS_DIR / "kit_v2" / "subjects" / "u_linalg.py",
            *sorted((_ATLAS_DIR / "banks" / "u_linalg").glob("u*.json")),
        ]
        for p in u_linalg_paths:
            txt = p.read_text(encoding="utf-8")
            assert not dir_re.search(txt), f"Stale 不变方向/不改变方向 in {p.name}"
        for layer in ("boss", "feynman", "trees", "whiteboard_frames"):
            gz = _ATLAS_DIR / "offline_packs" / layer / "u_linalg.jsonl.gz"
            txt = gzip.open(gz, "rt", encoding="utf-8").read()
            assert not dir_re.search(txt), f"Stale 不变方向/不改变方向 in {layer}/u_linalg.jsonl.gz"

        # 2. Zero identical-ok text list specs, zero L3 spoiler leaks, zero leaked u_calc fallback codes
        leaked_mc_rules = (
            ("uc_alt_series_abs_cond", {"u12"}),
            ("uc_antideriv_abs_ln_miss", {"u04", "u05", "u06", "u07"}),
            ("uc_arc_len_ds_missing_one", {"u06", "u11"}),
        )
        for sid in ("u_calc", "u_linalg", "u_prob"):
            for uf in sorted((_ATLAS_DIR / "banks" / sid).glob("u*.json")):
                unit_tag = uf.stem
                payload = json.loads(uf.read_text(encoding="utf-8"))
                for raw in payload["specs"]:
                    kid = raw["sub_kc_id"]
                    vp = raw.get("variant_pool")
                    if (
                        isinstance(vp, list)
                        and len(vp) >= 2
                        and all(isinstance(v, dict) and "ok" in v for v in vp)
                    ):
                        if not raw.get("reference_solver"):
                            oks = {str(v["ok"]).strip() for v in vp}
                            assert len(oks) > 1, f"Identical ok across all list variants in {kid}"
                    items = (
                        vp
                        if isinstance(vp, list)
                        else (
                            vp.get("scenarios")
                            if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list)
                            else []
                        )
                    )
                    for i, v in enumerate(items):
                        if isinstance(v, dict) and all(k in v for k in ("ok", "w1", "w2", "w3")):
                            leaks = detect_option_spoiler_leak(
                                [str(v["ok"]), str(v["w1"]), str(v["w2"]), str(v["w3"])],
                                0,
                                lang="zh",
                            )
                            assert leaks == [], f"L3 spoiler leak in {kid}.vp[{i}]: {leaks}"
                    for st in raw.get("steps") or []:
                        opts = st.get("options")
                        if isinstance(opts, dict) and len(opts) >= 2:
                            ks = list(opts.keys())
                            txts = [str(opts[k]) for k in ks]
                            exp = st.get("expected_answer")
                            cidx = ks.index(exp) if exp in ks else -1
                            leaks = detect_option_spoiler_leak(txts, cidx, lang="zh")
                            assert (
                                leaks == []
                            ), f"L3 step spoiler leak in {kid}.{st.get('step_id')}: {leaks}"
                    if sid == "u_calc":
                        blob = json.dumps(raw, ensure_ascii=False)
                        for mc_code, allowed_units in leaked_mc_rules:
                            if unit_tag not in allowed_units:
                                assert (
                                    mc_code not in blob
                                ), f"Leaked fallback misconception {mc_code} in {kid}"

        # 3. Zero Boss stem/prompt/scenario spoiler leaks or garbled distractors across all 290 items
        boss_spoiler_re = re.compile(r"(?:严防|警示|防错|铁律|验证比值恒)")
        boss_garble_re = re.compile(
            r"(?:算作或|顺序无需交换|推出广至|绝不不必|别无需|不必除以模长即错|分子分分母)"
        )
        for sid in ("u_calc", "u_linalg", "u_prob"):
            bp = _ATLAS_DIR / "offline_packs" / "boss" / f"{sid}.jsonl.gz"
            for line in gzip.open(bp, "rt", encoding="utf-8"):
                if not line.strip():
                    continue
                row = json.loads(line)
                sp = row["spec"]
                student_texts = [sp.get("stem_zh_template", "")]
                for st in sp.get("steps") or []:
                    student_texts.append(str(st.get("prompt_zh") or ""))
                    if isinstance(st.get("options"), dict):
                        student_texts.extend(str(v) for v in st["options"].values())
                for sc in sp["variant_pool"]["scenarios"]:
                    student_texts.extend(
                        [str(sc["sc"]), str(sc["ok"]), str(sc["w1"]), str(sc["w2"]), str(sc["w3"])]
                    )
                joined = "\n".join(student_texts)
                assert not boss_spoiler_re.search(joined), f"Boss spoiler leak in {row['boss_id']}"
                assert not boss_garble_re.search(joined), f"Boss garbled option in {row['boss_id']}"

        # 4. Runtime spot-checks for second-pass L6 Feynman, L7 Trees, and L9 Whiteboard math repairs
        f_lin = ots.get_feynman_card("u_linalg.u04.t12.s3")
        assert f_lin is not None and "只有全零解" in f_lin["intuition_30s_zh"]
        t_lin = ots.get_step_branch("u_linalg.u04.t12.s3", "s1")
        assert t_lin is not None and "只有全零解" in t_lin["why_this_step_zh"]
        t_diag = ots.get_step_branch("u_linalg.u07.t06.s2", "s2")
        assert t_diag is not None and "可逆过渡矩阵" in t_diag["why_this_step_zh"]

        wb_uc = {
            r["topic_id"]: json.dumps(r, ensure_ascii=False)
            for r in (
                json.loads(line)
                for line in gzip.open(
                    _ATLAS_DIR / "offline_packs" / "whiteboard_frames" / "u_calc.jsonl.gz",
                    "rt",
                    encoding="utf-8",
                )
                if line.strip()
            )
        }
        assert "条件收敛" in wb_uc["u_calc.u12.t06"]
        assert "z^2" in wb_uc["u_calc.u08.t09"]

        wb_ul = {
            r["topic_id"]: json.dumps(r, ensure_ascii=False)
            for r in (
                json.loads(line)
                for line in gzip.open(
                    _ATLAS_DIR / "offline_packs" / "whiteboard_frames" / "u_linalg.jsonl.gz",
                    "rt",
                    encoding="utf-8",
                )
                if line.strip()
            )
        }
        assert "全部主子式" in wb_ul["u_linalg.u08.t10"]
        assert r"等价 \iff 相似 \iff 合同" not in wb_ul["u_linalg.u09.t03"]

        wb_up = {
            r["topic_id"]: json.dumps(r, ensure_ascii=False)
            for r in (
                json.loads(line)
                for line in gzip.open(
                    _ATLAS_DIR / "offline_packs" / "whiteboard_frames" / "u_prob.jsonl.gz",
                    "rt",
                    encoding="utf-8",
                )
                if line.strip()
            )
        }
        assert "不再是枢轴量" not in wb_up["u_prob.u09.t04"]
        assert "二维正态" in wb_up["u_prob.u04.t08"]

    def test_boost3_third_pass_deep_audit_l11_l9_l6_l7_l3_boss_and_45_redlines(self) -> None:
        from deeptutor.learning.atlas import offline_tutor_store as ots
        from deeptutor.learning.atlas.invariants import (
            check_inv5_spec,
            options_equivalent,
        )

        ots.clear_caches()

        # 1. Broadened 6 + newly added 6 univ-math redlines MUST block false claims
        bad_cases = [
            (
                "u_calc",
                "u_calc.u01",
                r"函数 $1/x$ 在 $x=0$ 处属于跳跃间断。",
                "u_calc_1_over_x_jump_disc",
            ),
            (
                "u_calc",
                "u01",
                r"当 $\lim \frac{\beta}{\alpha} = 0$ 时，说明 $\alpha$ 是 $\beta$ 的高阶无穷小。",
                "u_calc_infinitesimal_order_reversed",
            ),
            (
                "u_calc",
                "u_calc.u08",
                r"平行六面体体积 $\frac{1}{6}|[\vec{a}\vec{b}\vec{c}]|$。",
                "u_calc_parallelepiped_one_sixth",
            ),
            (
                "u_calc",
                "u_calc.u10",
                r"反常积分 $\int_0^\infty x^{-p}dx$ 的收敛条件为 $p > 1$。",
                "u_calc_improper_0_inf_xp_converges",
            ),
            (
                "u_linalg",
                "u_linalg.u07",
                "特征向量不变方向搜寻与 Av = λv（方向不变只做伸缩）。",
                "u_linalg_eigvec_dir_unchanged_blanket",
            ),
            (
                "u_linalg",
                "u_linalg.u04",
                "线性无关是指存在非零系数使组合为零。",
                "u_linalg_lin_indep_nonzero_coeff",
            ),
            ("u_linalg", "u_linalg.u01", "三阶行列式共有 8 项展开。", "u_linalg_3x3_det_8_terms"),
            (
                "u_linalg",
                "u_linalg.u10",
                "奇异值就是特征值的平方根。",
                "u_linalg_svd_sqrt_eig_of_A",
            ),
            (
                "u_prob",
                "u_prob.u07",
                "三个相同的观测值处经验分布函数跳跃高度为 $1/n$。",
                "u_prob_edf_dup_jump_1_over_n",
            ),
            (
                "u_prob",
                "u_prob.u02",
                "分段概率密度出现跳跃导致分布函数不连续。",
                "u_prob_pdf_jump_cdf_discontinuous",
            ),
            (
                "u_prob",
                "u_prob.u05",
                "当两随机变量完全相关时不能拆分期望。",
                "u_prob_linearity_exp_needs_indep",
            ),
            (
                "u_prob",
                "u_prob.u05",
                "期望的线性可加性要求两随机变量相互独立。",
                "u_prob_linearity_exp_needs_indep",
            ),
        ]
        for sid, uid, txt, expected_code in bad_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("ok", txt)],
                subject_id=sid,
                unit_id=uid,
                item_id=f"p3_{expected_code}",
                check_cross_unit=False,
            )
            assert any(
                v.code == expected_code for v in vs
            ), f"Expected {expected_code} on {txt!r}, got {vs}"

        # Safe textbook/interrogative statements MUST pass cleanly
        safe_cases = [
            (
                "u_calc",
                "u_calc.u12",
                r"交错调和级数 $\sum \frac{(-1)^n}{n}$ 是绝对收敛还是条件收敛？",
            ),
            ("u_calc", "u_calc.u01", r"$1/x$ 在 $x=0$ 处为第二类无穷间断点，并非跳跃间断。"),
            ("u_linalg", "u_linalg.u01", "三阶行列式共有 6 项展开（3! = 6）。"),
            (
                "u_linalg",
                "u_linalg.u10",
                r"奇异值是 $A^TA$ 特征值的算术平方根，而非 $A$ 本身特征值的平方根。",
            ),
            (
                "u_prob",
                "u_prob.u02",
                "连续型随机变量即使分段概率密度存在跳跃，其积分分布函数 $F(x)$ 仍处处连续。",
            ),
            (
                "u_prob",
                "u_prob.u05",
                "无论变量是否独立或完全相关，期望线性性 $E(aX+bY)=aE(X)+bE(Y)$ 恒成立。",
            ),
        ]
        for sid, uid, txt in safe_cases:
            vs = check_inv6_cross_unit_and_redlines(
                [("ok", txt)],
                subject_id=sid,
                unit_id=uid,
                item_id="p3_safe",
                check_cross_unit=False,
            )
            assert vs == [], f"Unexpected false positive on {sid} {txt!r}: {vs}"

        # 2. INV-5 blind_regex_garble_artifact blocks blind-regex option corruption
        for garble_txt in (
            r"拉格朗日余项无需除以以 $(n+1)!$",
            "把合同变换和相似变换等价合并，可认为特征值相同",
            "主体表达式结构正确，但在计算中丢掉常系数",
            r"样本方差统计量自由度为 $,n$",
        ):
            bad_spec = _make_spec(
                subject_id="u_calc",
                atlas_kc_id="u_calc.u01.t01.s1",
                stem_zh="判断下列微积分推论是否成立。",
                final_answer="正确结论",
                final_options=[
                    {"key": "A", "text": "正确结论", "is_correct": "true"},
                    {"key": "B", "text": garble_txt, "misconception_code": "uc_equiv_inf_in_sum"},
                ],
                symbolic_proof_mode="rubric_and_audit",
            )
            assert any(
                v.code == "blind_regex_garble_artifact" for v in check_inv5_spec(bad_spec)
            ), garble_txt

        # 3. L11 kit_v2/subjects/u_linalg.py has 0 "方向不变" / "不变方向"
        kit_ul = (_ATLAS_DIR / "kit_v2" / "subjects" / "u_linalg.py").read_text(encoding="utf-8")
        assert "不变方向" not in kit_ul and "方向不变" not in kit_ul

        # 4. ALL 358 L9 Whiteboard topics: strict 1..N frame_index + 0 INV-6/INV-5 violations across all fields
        wb_total = 0
        for sid in ("u_calc", "u_linalg", "u_prob"):
            wb_path = _ATLAS_DIR / "offline_packs" / "whiteboard_frames" / f"{sid}.jsonl.gz"
            for line in gzip.open(wb_path, "rt", encoding="utf-8"):
                if not line.strip():
                    continue
                wb_total += 1
                row = json.loads(line)
                tid = str(row["topic_id"])
                uid = ".".join(tid.split(".")[:2])
                frames = row.get("frames") or []
                assert [f.get("frame_index") for f in frames] == list(
                    range(1, len(frames) + 1)
                ), f"Corrupted frame_index in {tid}: {[f.get('frame_index') for f in frames]}"
                texts: list[tuple[str, str]] = []
                fac = row.get("formula_anatomy_card") or {}
                if fac.get("intuition_one_liner_zh"):
                    texts.append(("fac.intuition", str(fac["intuition_one_liner_zh"])))
                tt = fac.get("top_trap") or {}
                if tt.get("counterexample_zh"):
                    texts.append(("fac.ce", str(tt["counterexample_zh"])))
                for idx, fr in enumerate(frames):
                    for k in ("board_markdown_zh", "spoken_narration_zh"):
                        if fr.get(k):
                            texts.append((f"fr[{idx}].{k}", str(fr[k])))
                assert (
                    check_inv6_cross_unit_and_redlines(
                        texts, subject_id=sid, unit_id=uid, item_id=tid, check_cross_unit=False
                    )
                    == []
                ), f"L9 INV-6 violation in {tid}"
                assert (
                    check_text_gibberish_and_placeholders(texts, subject_id=sid, item_id=tid) == []
                ), f"L9 INV-5 violation in {tid}"
        assert wb_total == 358

        # 5. L6/L7 spot-checks for third-pass P0 math repairs
        f_indep = ots.get_feynman_card("u_linalg.u04.t12.s2")
        assert f_indep is not None and "线性无关是指存在非零系数" not in json.dumps(
            f_indep, ensure_ascii=False
        )
        t_eig_mb = ots.get_misconception_branch("u_linalg.u07.t04.s3", "ul_lin_indep_comb_err")
        assert t_eig_mb is not None and "线性无关指的是存在非零系数" not in t_eig_mb["socratic_zh"]
        t_det = ots.get_step_branch("u_linalg.u01.t01.s3", "s2")
        assert t_det is not None and "8项" not in json.dumps(t_det, ensure_ascii=False)
        f_exp_lin = ots.get_feynman_card("u_prob.u05.t03.s2")
        assert f_exp_lin is not None and "不能拆分期望" not in json.dumps(
            f_exp_lin, ensure_ascii=False
        )

        # 6. ALL L3 + UT + L5 Boss: 0 blind_regex_garble_artifact, 0 UT final_options desync, 0 collisions,
        #    plus spot-checks on fixed true-statement-as-distractor bugs
        for sid in ("u_calc", "u_linalg", "u_prob"):
            for uf in sorted((_ATLAS_DIR / "banks" / sid).glob("u*.json")):
                payload = json.loads(uf.read_text(encoding="utf-8"))
                for raw in payload["specs"]:
                    kid = raw["sub_kc_id"]
                    blob = json.dumps(raw, ensure_ascii=False)
                    vs_g = check_text_gibberish_and_placeholders(
                        [("raw", blob)], subject_id=sid, item_id=kid
                    )
                    assert not any(
                        v.code == "blind_regex_garble_artifact" for v in vs_g
                    ), f"Garble leak in L3 {kid}: {vs_g}"
                    ut = raw.get("unseen_transfer") or {}
                    fopts = [
                        str(o.get("text") or "")
                        for o in (ut.get("final_options") or [])
                        if isinstance(o, dict)
                    ]
                    ut_steps = ut.get("steps") or []
                    if fopts and ut_steps and isinstance(ut_steps[-1].get("options"), dict):
                        last_vals = list(ut_steps[-1]["options"].values())
                        assert set(fopts) == set(last_vals), f"UT final_options desync in {kid}"
                        assert (
                            str(ut.get("expected_answer") or "") in fopts
                        ), f"UT exp missing in fopts {kid}"
                        for i in range(len(fopts)):
                            for j in range(i + 1, len(fopts)):
                                assert not options_equivalent(
                                    fopts[i], fopts[j]
                                ), f"UT collision in {kid}"
            bp = _ATLAS_DIR / "offline_packs" / "boss" / f"{sid}.jsonl.gz"
            for line in gzip.open(bp, "rt", encoding="utf-8"):
                if not line.strip():
                    continue
                row = json.loads(line)
                bid = row["boss_id"]
                vs_g = check_text_gibberish_and_placeholders(
                    [("boss", line)], subject_id=sid, item_id=bid
                )
                assert not any(
                    v.code == "blind_regex_garble_artifact" for v in vs_g
                ), f"Garble leak in BOSS {bid}: {vs_g}"

        # Spot-checks for fatal true-statement-as-distractor & cross-unit UT repairs
        p_u11 = {
            s["sub_kc_id"]: s
            for s in json.loads(
                (_ATLAS_DIR / "banks" / "u_prob" / "u11.json").read_text(encoding="utf-8")
            )["specs"]
        }
        assert "通过增加样本量可以同时降低第一类错误与第二类错误的概率" not in json.dumps(
            p_u11["u_prob.u11.t02.s1"], ensure_ascii=False
        )
        p_u07 = {
            s["sub_kc_id"]: s
            for s in json.loads(
                (_ATLAS_DIR / "banks" / "u_prob" / "u07.json").read_text(encoding="utf-8")
            )["specs"]
        }
        assert (
            r"样本均值 $\bar{X}$ 与样本方差 $S^2$ 是统计量，但 $\bar{X}-\mu$ 不是统计量"
            not in json.dumps(p_u07["u_prob.u07.t10.s4"], ensure_ascii=False)
        )
        ul_u07 = {
            s["sub_kc_id"]: s
            for s in json.loads(
                (_ATLAS_DIR / "banks" / "u_linalg" / "u07.json").read_text(encoding="utf-8")
            )["specs"]
        }
        assert r"错误地记为 $P\Lambda P^{-1}=A$" not in json.dumps(
            ul_u07["u_linalg.u07.t13.s2"], ensure_ascii=False
        )
        uc_u02 = {
            s["sub_kc_id"]: s
            for s in json.loads(
                (_ATLAS_DIR / "banks" / "u_calc" / "u02.json").read_text(encoding="utf-8")
            )["specs"]
        }
        assert "得到 $V'(t) = 4\\pi r(t)^2 r'(t)$，未乘以" not in json.dumps(
            uc_u02["u_calc.u02.t11.s1"], ensure_ascii=False
        )
        assert (
            "未乘以内层导数 $g'(x)$，即 $y' = e^{x\\ln (x+1)}\\cdot (\\ln (x+1) + \\frac{x}{x+1})$"
            not in json.dumps(uc_u02["u_calc.u02.t08.s2"], ensure_ascii=False)
        )
        boss_uc = {
            r["boss_id"]: r
            for r in (
                json.loads(ln)
                for ln in gzip.open(
                    _ATLAS_DIR / "offline_packs" / "boss" / "u_calc.jsonl.gz",
                    "rt",
                    encoding="utf-8",
                )
                if ln.strip()
            )
        }
        assert boss_uc["u_calc.u08.boss06"]["spec"]["unseen_transfer"]["sub_kc_id"].startswith(
            "u_calc.u08."
        )
