"""Tests enforcing zero raw '$' or '\\text{' across all Kit v2 HTML templates + j_chem diagnostics."""

from __future__ import annotations

import re

import pathlib

from deeptutor.agents.visualize import utils as viz_utils
from deeptutor.learning.atlas.diagnostic_templates import (
    get_template_quality,
    render_diagnostic_item,
)
from deeptutor.learning.atlas.html_templates import (
    KIT_V2_TEMPLATE_IDS,
    TEMPLATE_BUILDERS,
    render_visualizer_template,
)
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY


_PARAM_VARIANTS: dict[str, list[dict[str, object]]] = {
    "math_geom_svg_v1": [{}, {"angle": 32}, {"angle": 60}],
    "phys_fbd_incline_v1": [{}, {"theta": 20, "mu": 0.15}, {"theta": 45, "mu": 0.45}],
    "phys_circuit_ohm_v1": [{}, {"emf": 9.0, "r_int": 0.5, "r1": 4.0, "r2": 8.0}],
    "chem_equilibrium_v1": [{}, {"k": 2.5, "q": 5.0, "delta_h": 45.0}],
    "chem_redox_stepper_v1": [{}, {"equation": "Zn + 2HCl = ZnCl2 + H2"}],
    "bio_punnett_pedigree_v1": [{}, {"mode": "lethal", "p1": "Aa", "p2": "Aa"}],
    "bio_photo_resp_v1": [{}, {"light": 85, "resp": 3}],
    "bio_action_potential_v1": [{}, {"stim": 30}, {"stim": 75}],
    "prob_expectation_variance_balance_v1": [{}, {"mode": "chebyshev", "preset": "skew_right"}],
    "prob_mle_mom_estimator_v1": [{}, {"mode": "mom_vs_mle", "dist": "uniform"}],
    "prob_anova_regression_ols_v1": [{}, {"mode": "anova_1way", "preset": "anova_equal_means"}],
}


def test_all_html_templates_zero_raw_dollar_and_zero_latex_text() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 100
    assert set(KIT_V2_TEMPLATE_IDS) == set(TEMPLATE_BUILDERS)
    for tid in KIT_V2_TEMPLATE_IDS:
        for params in _PARAM_VARIANTS.get(tid, [{}]):
            html = render_visualizer_template(tid, params=params)
            assert "$" not in html, f"Raw '$' found in {tid} (params={params})"
            assert "\\text{" not in html, f"Raw '\\text{{' found in {tid} (params={params})"
            for latex_cmd in ("\\frac", "\\sin", "\\cos", "\\theta", "\\mu", "\\cdot", "\\times", "\\to"):
                assert latex_cmd not in html, f"Raw LaTeX {latex_cmd!r} found in {tid}"

            assert '<html lang="zh-CN" data-register="' in html
            assert '<figure id="fig-1" class="ve-steps" data-start="1">' in html

            audit = viz_utils.validate_and_audit_visualization("html", html, attempt=1)
            assert audit.ok, f"{tid} failed audit: {audit.hard_errors}"
            assert audit.soft_warnings == [], f"{tid} produced soft_warnings: {audit.soft_warnings}"

            for m in re.finditer(r"<text\b([^>]*)>([\s\S]*?)</text>", html):
                content = re.sub(r"<[^>]+>", "", m.group(2)).strip()
                cols = sum(2 if "\u4e00" <= ch <= "\u9fff" else 1 for ch in content)
                assert cols <= 44, f"{tid} SVG text exceeds 44 cols ({cols}): {content!r}"


def test_kit_v2_subject_sources_zero_raw_dollar_or_latex() -> None:
    kit_v2_root = pathlib.Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "kit_v2"
    subject_files = [
        p for p in (kit_v2_root / "subjects").glob("*.py") if "__pycache__" not in p.parts
    ]
    assert len(subject_files) >= 14
    forbidden_latex = ("\\text{", "\\frac", "\\sin", "\\cos", "\\theta", "\\mu", "\\cdot", "\\times", "\\to")
    for py_file in subject_files:
        src = py_file.read_text(encoding="utf-8")
        assert "$" not in src, f"Raw '$' in {py_file.name}"
        for tok in forbidden_latex:
            assert tok not in src, f"Raw LaTeX {tok!r} in {py_file.name}"


def test_diagnostic_templates_normalize_checker_prefix_and_j_chem_generator() -> None:
    assert get_template_quality("any.kc", "math_school.check_frac_addition") == "dedicated"
    assert get_template_quality("any.kc", "chemistry.check_jchem_equation") == "dedicated"
    assert get_template_quality("any.kc", "physics.check_incline_decomp") == "dedicated"
    assert get_template_quality("any.kc", "math_school.check_sign_flip") == "generic"
    assert get_template_quality("any.kc", "chemistry.check_atom_balance") == "generic"

    for checker in (
        "chemistry.check_jchem_formula_valence",
        "chemistry.check_jchem_equation",
        "chemistry.check_jchem_solubility",
        "chemistry.check_jchem_metal_disp",
        "chemistry.check_jchem_gas_apparatus",
    ):
        item = render_diagnostic_item(
            "diag.j_chem.u01.t01.s1",
            seed=7,
            kc_meta={
                "subject_id": "j_chem",
                "name_zh": "初中化学质量守恒与配平",
                "verifier_binding": {"plugin": "chemistry", "checker": checker},
                "misconception_codes": [],
            },
        )
        assert set(item.options.keys()) == {"A", "B", "C", "D"}
        assert len({v.strip() for v in item.options.values()}) == 4
        assert "mol" not in item.prompt_zh and "22.4" not in item.prompt_zh
        for mc in item.distractor_misconceptions.values():
            assert mc in MISCONCEPTION_TAXONOMY
            assert MISCONCEPTION_TAXONOMY[mc]["track"] == "stem"
