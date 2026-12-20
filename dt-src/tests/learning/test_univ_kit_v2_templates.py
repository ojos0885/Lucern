"""M3 + v1.0-B4b + v1.1-G2 audit & functional tests for all 28 University STEM Kit v2 templates
(12 u_calc + 8 u_linalg + 8 u_prob = 28 University templates, 82 total).
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from deeptutor.agents.visualize.utils import validate_and_audit_visualization
from deeptutor.learning.atlas.html_templates import (
    KIT_V2_TEMPLATE_IDS,
    TEMPLATE_BUILDERS,
    render_visualizer_template,
    resolve_visualizer_id,
)
from deeptutor.visualizers.builtin import bundled_visualizers, core_visualizers
from deeptutor.visualizers.registry import get_visualizer_registry

U_CALC_6_REGISTERS: dict[str, str] = {
    "ucalc_eps_delta_v1": "blueprint",
    "ucalc_taylor_approx_v1": "instrument",
    "ucalc_riemann_rev_3d_v1": "blueprint",
    "ucalc_double_int_polar_v1": "blueprint",
    "ucalc_grad_contour_v1": "instrument",
    "ucalc_green_gauss_hole_v1": "blueprint",
}

U_LINALG_5_REGISTERS: dict[str, str] = {
    "linalg_transform_det_v1": "blueprint",
    "linalg_gauss_rref_stepper_v1": "instrument",
    "linalg_four_subspaces_v1": "blueprint",
    "linalg_eigen_power_iter_v1": "instrument",
    "linalg_quad_conic_axes_v1": "paper",
}

U_PROB_5_REGISTERS: dict[str, str] = {
    "prob_bayes_rect_v1": "paper",
    "prob_dist_family_explorer_v1": "instrument",
    "prob_2d_slice_marginal_v1": "blueprint",
    "prob_clt_sampling_sim_v1": "instrument",
    "prob_ci_ht_duality_power_v1": "instrument",
}

UNIV_16_REGISTERS: dict[str, str] = {
    **U_CALC_6_REGISTERS,
    **U_LINALG_5_REGISTERS,
    **U_PROB_5_REGISTERS,
}

EXTRA_9_UNIV_REGISTERS: dict[str, str] = {
    "ucalc_deriv_tangent_mvt_v1": "blueprint",
    "ucalc_antideriv_ftc_area_v1": "blueprint",
    "ucalc_ode_slope_field_v1": "instrument",
    "ucalc_space_surface_quadric_v1": "blueprint",
    "ucalc_multivar_tangent_extrema_v1": "instrument",
    "ucalc_series_convergence_radius_v1": "instrument",
    "linalg_det_cofactor_volume_v1": "blueprint",
    "linalg_block_matrix_inverse_v1": "paper",
    "linalg_gram_schmidt_proj_v1": "blueprint",
}

U_PROB_G2_3_REGISTERS: dict[str, str] = {
    "prob_expectation_variance_balance_v1": "instrument",
    "prob_mle_mom_estimator_v1": "instrument",
    "prob_anova_regression_ols_v1": "instrument",
}

UNIV_25_REGISTERS: dict[str, str] = {
    **UNIV_16_REGISTERS,
    **EXTRA_9_UNIV_REGISTERS,
}

UNIV_28_REGISTERS: dict[str, str] = {
    **UNIV_25_REGISTERS,
    **U_PROB_G2_3_REGISTERS,
}

UNIV_CUSTOM_PARAM_CASES: dict[str, list[dict[str, object]]] = {
    "ucalc_eps_delta_v1": [
        {"fn_mode": "linear", "eps": 0.50, "delta": 0.40},
        {"fn_mode": "jump", "eps": 0.25, "delta": 0.15},
    ],
    "ucalc_taylor_approx_v1": [
        {"fn": "exp", "order": 5, "x0": 1.2, "zoom_cancel": True},
        {"fn": "ln1p", "order": 4, "x0": 0.6, "zoom_cancel": False},
    ],
    "ucalc_riemann_rev_3d_v1": [
        {"mode": "washer", "n": 16, "rule": "left", "axis_c": -0.5},
        {"mode": "shell", "n": 24, "rule": "right", "axis_c": 1.5},
    ],
    "ucalc_double_int_polar_v1": [
        {"region": "parabola", "scan": "x_type", "pos": 0.4},
        {"region": "annulus", "scan": "y_type", "pos": 0.75},
    ],
    "ucalc_grad_contour_v1": [
        {"surface": "saddle", "x0": -0.8, "y0": 0.9, "alpha": 120, "unnormalized": True},
        {"surface": "tangent_circle", "x0": 0.7, "y0": 0.7, "alpha": 45, "unnormalized": False},
    ],
    "ucalc_green_gauss_hole_v1": [
        {"scene": "gap_close", "eps": 0.25, "show_cuts": False},
        {"scene": "gauss_cap", "eps": 0.60, "show_cuts": True},
    ],
    "linalg_transform_det_v1": [
        {"mode": "ab_ba", "a": 1.0, "b": 0.5, "c": -0.5, "d": 1.0},
        {"mode": "svd", "a": 2.0, "b": 1.0, "c": 0.0, "d": -1.5},
    ],
    "linalg_gauss_rref_stepper_v1": [
        {"mode": "solve_ab", "step": 5},
        {"mode": "inv_ae", "step": 3},
    ],
    "linalg_four_subspaces_v1": [
        {"view": "strang", "m": 4, "n": 3, "r": 2},
        {"view": "span_3d", "m": 3, "n": 4, "r": 3},
    ],
    "linalg_eigen_power_iter_v1": [
        {"preset": "shear_defective", "angle": 0, "k_iter": 4},
        {"preset": "complex_rot", "angle": 90, "k_iter": 6},
    ],
    "linalg_quad_conic_axes_v1": [
        {"a11": 1.0, "a12": 2.0, "a22": -1.0, "tx_mode": "ortho"},
        {"a11": -2.0, "a12": 0.5, "a22": -1.5, "tx_mode": "congruence"},
    ],
    "prob_bayes_rect_v1": [
        {"preset": "machine_defect", "prior": 5.0, "tpr": 95.0, "fpr": 3.0},
        {"preset": "spam_filter", "prior": 20.0, "tpr": 92.0, "fpr": 2.0},
    ],
    "prob_dist_family_explorer_v1": [
        {"dist": "binom", "p1": 12.0, "p2": 0.4, "tail": "two", "alpha": 0.05},
        {"dist": "t", "p1": 5.0, "p2": 1.0, "tail": "left", "alpha": 0.10},
    ],
    "prob_2d_slice_marginal_v1": [
        {"mode": "trapezoid", "axis": "fy", "pos": 0.8},
        {"mode": "conv_sum", "axis": "fx", "pos": 1.35},
    ],
    "prob_clt_sampling_sim_v1": [
        {"pop": "uniform", "n": 30, "seed": 19, "show_theory": True},
        {"pop": "bernoulli", "n": 15, "seed": 42, "show_theory": False},
    ],
    "prob_ci_ht_duality_power_v1": [
        {"tab": "ci", "conf": 99, "n": 40, "alpha": 0.01, "delta": 1.2, "seed": 5},
        {"tab": "ht", "conf": 90, "n": 64, "alpha": 0.10, "delta": 0.6, "seed": 23},
    ],
    "ucalc_deriv_tangent_mvt_v1": [
        {"mode": "rolle", "a": -1.2, "b": 1.6},
        {"mode": "cauchy", "x0": 0.8, "h": 0.5},
    ],
    "ucalc_antideriv_ftc_area_v1": [
        {"mode": "family", "x": 1.2, "c": 0.8},
        {"mode": "subst", "x": 2.1, "dx": 0.40},
    ],
    "ucalc_ode_slope_field_v1": [
        {"mode": "separable", "y0": 0.8, "k": 1.4},
        {"mode": "damped", "y0": -0.6, "zeta": 0.6},
    ],
    "ucalc_space_surface_quadric_v1": [
        {"surface": "ellipsoid", "alpha": 45, "z0": 0.3},
        {"surface": "hyper2", "beta": 35, "z0": -0.8},
    ],
    "ucalc_multivar_tangent_extrema_v1": [
        {"mode": "extrema", "x0": -0.7, "y0": 0.9},
        {"mode": "tangent", "x0": 1.1, "y0": -0.5, "r": 1.5},
    ],
    "ucalc_series_convergence_radius_v1": [
        {"mode": "p_series", "n": 14, "p": 0.8},
        {"mode": "alternating", "n": 16, "x": -0.9},
    ],
    "linalg_det_cofactor_volume_v1": [
        {"mode": "volume", "k": -1.4, "c": 1.5},
        {"mode": "cofactor", "row": 2, "c": 1.8},
    ],
    "linalg_block_matrix_inverse_v1": [
        {"mode": "mul", "step": 3},
        {"mode": "adj", "step": 4},
    ],
    "linalg_gram_schmidt_proj_v1": [
        {"mode": "gs", "theta": 75, "step": 2},
        {"mode": "lstsq", "theta": 40, "by": 1.6},
    ],
    "prob_expectation_variance_balance_v1": [
        {"mode": "chebyshev", "preset": "skew_right", "mu": 1.2, "sigma": 1.4, "k_sigma": 2.5, "skew": 0.6},
        {"mode": "covariance", "preset": "quadratic_uncorr", "rho": -0.75, "sigma": 1.8},
    ],
    "prob_mle_mom_estimator_v1": [
        {"mode": "mom_vs_mle", "dist": "uniform", "theta_true": 3.2, "theta_try": 2.4, "n_sample": 35, "bias": "unbiased"},
        {"mode": "consistency", "dist": "exponential", "theta_true": 1.8, "n_sample": 60, "bias": "biased"},
    ],
    "prob_anova_regression_ols_v1": [
        {"mode": "r2_decomp", "preset": "noisy", "slope": 1.4, "intercept": -0.6, "noise": 0.9},
        {"mode": "anova_1way", "preset": "anova_equal_means", "group_gap": 2.1, "outlier_y": 1.5, "alpha_pct": 1},
    ],
}

FORBIDDEN_LATEX_TOKENS: tuple[str, ...] = (
    r"\text{",
    r"\frac",
    r"\sin",
    r"\cos",
    r"\theta",
    r"\mu",
    r"\cdot",
    r"\times",
    r"\to",
    r"\omega",
    r"\varphi",
    r"\sigma",
    r"\Delta",
    r"\Phi",
)

RECOGNIZED_SVG_TEXT_CLASSES = frozenset(
    {
        "t",
        "th",
        "ts",
        "ve-n",
        "ve-el",
        "ve-tag",
        "ve-bnd-t",
        "ve-axis-t",
        "ve-x",
        "ve-co",
        "ve-dim",
        "ve-vals",
        "ve-stack",
        "ve-waffle",
        "ve-bars",
        "sub",
        "ve-kind",
        "c-gray",
        "c-blue",
        "c-teal",
        "c-coral",
        "c-pink",
        "c-purple",
        "c-green",
        "c-amber",
        "c-red",
    }
)


def _visual_cols(text: str) -> int:
    cols = 0
    for ch in text.strip():
        if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef":
            cols += 2
        else:
            cols += 1
    return cols


_JS_REGEX_PREV_KEYWORDS = frozenset(
    {
        "return",
        "throw",
        "case",
        "delete",
        "void",
        "typeof",
        "in",
        "instanceof",
        "new",
        "else",
        "do",
        "yield",
        "await",
    }
)


def _extract_script_blocks(tid: str, html: str) -> list[str]:
    scripts = re.findall(r"<script\b[^>]*>([\s\S]*?)</script>", html, re.IGNORECASE)
    assert scripts, f"{tid} rendered HTML missing <script> block"
    for idx, body in enumerate(scripts):
        assert body.strip(), f"{tid} <script> block #{idx} is empty"
    return scripts


def _find_js_balance_error(js: str) -> str | None:
    """Pure-Python JS lexical & delimiter balance checker (strings, templates, comments, regexes, (), [], {})."""
    n = len(js)
    i = 0
    stack: list[tuple[str, int]] = []
    pairs = {"(": ")", "[": "]", "{": "}", "${": "}"}
    closers = {")", "]", "}"}
    can_start_regex = True

    def _scan_template_body(start: int) -> tuple[int, bool, str | None]:
        j = start
        while j < n:
            ch = js[j]
            if ch == "\\":
                if j + 1 >= n:
                    return j + 1, False, f"Dangling escape in template literal at offset {j}"
                j += 2
                continue
            if ch == "`":
                return j + 1, False, None
            if ch == "$" and j + 1 < n and js[j + 1] == "{":
                return j + 2, True, None
            j += 1
        return n, False, f"Unterminated template literal starting near offset {start - 1}"

    while i < n:
        ch = js[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "/" and i + 1 < n and js[i + 1] == "/":
            nl = js.find("\n", i + 2)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "/" and i + 1 < n and js[i + 1] == "*":
            end = js.find("*/", i + 2)
            if end == -1:
                return f"Unterminated block comment starting at offset {i}"
            i = end + 2
            continue
        if ch in ("'", '"'):
            quote = ch
            start = i
            i += 1
            closed = False
            while i < n:
                c = js[i]
                if c == "\\":
                    if i + 1 >= n:
                        return f"Dangling escape in string literal starting at offset {start}"
                    i += 2
                    continue
                if c in "\r\n":
                    return f"Unescaped newline in string literal starting at offset {start}"
                if c == quote:
                    closed = True
                    i += 1
                    break
                i += 1
            if not closed:
                return f"Unterminated string literal {quote} starting at offset {start}"
            can_start_regex = False
            continue
        if ch == "`":
            start = i
            i, entered_expr, err = _scan_template_body(i + 1)
            if err:
                return err
            if entered_expr:
                stack.append(("${", start))
                can_start_regex = True
            else:
                can_start_regex = False
            continue
        if ch == "/" and can_start_regex:
            start = i
            i += 1
            in_class = False
            closed = False
            while i < n:
                c = js[i]
                if c == "\\":
                    if i + 1 >= n:
                        return f"Dangling escape in regex literal starting at offset {start}"
                    i += 2
                    continue
                if c in "\r\n":
                    return f"Unterminated regex literal starting at offset {start}"
                if c == "[":
                    in_class = True
                elif c == "]" and in_class:
                    in_class = False
                elif c == "/" and not in_class:
                    closed = True
                    i += 1
                    while i < n and js[i].isalpha():
                        i += 1
                    break
                i += 1
            if not closed:
                return f"Unterminated regex literal starting at offset {start}"
            can_start_regex = False
            continue
        if ch in ("(", "[", "{"):
            stack.append((ch, i))
            can_start_regex = True
            i += 1
            continue
        if ch in closers:
            if not stack:
                return f"Unmatched closing {ch!r} at offset {i}"
            opener, open_idx = stack.pop()
            if pairs[opener] != ch:
                return f"Mismatched delimiter: {opener!r} at {open_idx} closed by {ch!r} at {i}"
            if opener == "${":
                i, entered_expr, err = _scan_template_body(i + 1)
                if err:
                    return err
                if entered_expr:
                    stack.append(("${", i - 2))
                    can_start_regex = True
                else:
                    can_start_regex = False
            else:
                can_start_regex = opener == "{"
                i += 1
            continue
        if ch.isalpha() or ch in ("_", "$"):
            start = i
            i += 1
            while i < n and (js[i].isalnum() or js[i] in ("_", "$")):
                i += 1
            can_start_regex = js[start:i] in _JS_REGEX_PREV_KEYWORDS
            continue
        if ch.isdigit() or (ch == "." and i + 1 < n and js[i + 1].isdigit()):
            i += 1
            while i < n and (js[i].isalnum() or js[i] in (".", "_")):
                i += 1
            can_start_regex = False
            continue
        if ch in ("+", "-") and i + 1 < n and js[i + 1] == ch:
            i += 2
            can_start_regex = False
            continue
        can_start_regex = ch in ",;:=!&|?+-*/%^~<>"
        i += 1

    if stack:
        opener, open_idx = stack[-1]
        return f"Unclosed delimiter {opener!r} at offset {open_idx} (remaining={len(stack)})"
    return None


def _assert_js_delimiters_and_strings_balanced(tid: str, js: str) -> None:
    err = _find_js_balance_error(js)
    assert err is None, f"{tid} JS delimiter/string balance error: {err}"


def _assert_dom_ids_valid_and_referenced(tid: str, html: str, scripts: list[str]) -> None:
    html_no_script = re.sub(r"<script\b[^>]*>[\s\S]*?</script>", "", html, flags=re.IGNORECASE)
    id_matches = re.findall(r'\bid\s*=\s*(?:"([^"]+)"|\'([^\']+)\')', html_no_script)
    id_list = [double_q or single_q for double_q, single_q in id_matches]
    seen_ids: set[str] = set()
    dups: list[str] = []
    for dom_id in id_list:
        if dom_id in seen_ids:
            dups.append(dom_id)
        seen_ids.add(dom_id)
    assert not dups, f"{tid} duplicate HTML id attributes: {dups}"

    missing: list[str] = []
    for script in scripts:
        for ref_id in re.findall(r"document\.getElementById\(\s*['\"]([^'\"]+)['\"]\s*\)", script):
            if ref_id not in seen_ids:
                missing.append(ref_id)
    assert not missing, f"{tid} script references missing DOM id(s): {missing}"


def _assert_kit_v2_compliant(tid: str, expected_register: str, html: str) -> None:
    assert f'<html lang="zh-CN" data-register="{expected_register}" data-lucern-kit="v2">' in html
    assert '<figure id="fig-1" class="ve-steps" data-start="1">' in html
    assert '<figcaption><span class="fig-n"></span>' in html
    assert '<ol class="ve-cap">' in html
    assert 'data-go="reset"' in html
    assert "<canvas" not in html.lower()

    assert "<label" in html or 'role="radiogroup"' in html
    for tag_match in re.finditer(r"<input\b([^>]*)>", html):
        attrs = tag_match.group(1)
        assert "aria-label=" in attrs, f"{tid} control missing aria-label: {tag_match.group(0)}"
        id_m = re.search(r'\bid\s*=\s*["\']([^"\']+)["\']', attrs)
        assert id_m and re.search(rf'\bfor\s*=\s*["\']{re.escape(id_m.group(1))}["\']', html), (
            f"{tid} <input> missing paired <label for=...>: {tag_match.group(0)}"
        )
    if "lk-seg" in html:
        assert 'role="radiogroup"' in html and "aria-label=" in html and "aria-pressed=" in html, (
            f"{tid} .lk-seg missing radiogroup/aria-label/aria-pressed"
        )

    assert "$" not in html, f"Raw '$' found in {tid}"
    for tok in FORBIDDEN_LATEX_TOKENS:
        assert tok not in html, f"Forbidden LaTeX {tok!r} found in {tid}"
    for bad in ("http://", "https://", "cdn.", "eval(", "new Function", "100vh", "#FFDD00", "#ffdd00"):
        assert bad not in html, f"Forbidden token {bad!r} found in {tid}"

    audit = validate_and_audit_visualization("html", html, attempt=1)
    assert audit.ok is True, f"{tid} audit failed: {audit.hard_errors}"
    assert audit.hard_errors == [], f"{tid} hard_errors: {audit.hard_errors}"
    assert audit.soft_warnings == [], f"{tid} soft_warnings: {audit.soft_warnings}"

    for attrs, body in re.findall(r"<text\b([^>]*)>([\s\S]*?)</text>", html):
        cls_m = re.search(r'class\s*=\s*["\']([^"\']+)["\']', attrs)
        assert cls_m, f"{tid} SVG <text> missing class attribute: <text{attrs}>"
        classes = set(cls_m.group(1).split())
        assert classes & RECOGNIZED_SVG_TEXT_CLASSES, f"{tid} SVG <text> unrecognized class: {classes}"
        assert not re.search(r'fill\s*=\s*["\'](?:#000(?:000)?|black)["\']', attrs, re.IGNORECASE), (
            f"{tid} SVG <text> hardcodes black fill: {attrs}"
        )
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", body)).strip()
        if plain:
            cols = _visual_cols(plain)
            assert cols <= 34, f"{tid} SVG <text> {plain!r} exceeds 34 visual cols ({cols})"

    scripts = _extract_script_blocks(tid, html)
    for script in scripts:
        _assert_js_delimiters_and_strings_balanced(tid, script)
    _assert_dom_ids_valid_and_referenced(tid, html, scripts)


def _assert_all_range_inputs_clamped(tid: str, html: str) -> None:
    for tag_match in re.finditer(r"<input\b([^>]*)>", html):
        attrs = tag_match.group(1)
        if not re.search(r'type\s*=\s*["\']range["\']', attrs, re.IGNORECASE):
            continue
        min_m = re.search(r'min\s*=\s*["\']([^"\']+)["\']', attrs)
        max_m = re.search(r'max\s*=\s*["\']([^"\']+)["\']', attrs)
        val_m = re.search(r'value\s*=\s*["\']([^"\']+)["\']', attrs)
        assert min_m and max_m and val_m, f"{tid} range input missing min/max/value: {tag_match.group(0)}"
        lo = float(min_m.group(1))
        hi = float(max_m.group(1))
        val = float(val_m.group(1))
        assert lo <= val <= hi, f"{tid} range value {val} outside [{lo}, {hi}]: {tag_match.group(0)}"


def test_univ_kit_v2_registry_79_and_10_visualizer_plugins_lock() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 106
    assert set(KIT_V2_TEMPLATE_IDS) == set(TEMPLATE_BUILDERS.keys())
    for tid in UNIV_28_REGISTERS:
        assert tid in KIT_V2_TEMPLATE_IDS, f"Missing Univ Kit v2 template: {tid}"

    all_plugins = core_visualizers() + bundled_visualizers()
    assert len(all_plugins) == 10
    assert len(get_visualizer_registry().catalog()) == 10
    assert resolve_visualizer_id("html_kit_v2") == "html"


@pytest.mark.parametrize(("tid", "reg"), list(UNIV_28_REGISTERS.items()))
def test_univ_25_templates_default_params_audit_clean(tid: str, reg: str) -> None:
    html = render_visualizer_template(tid, params={})
    _assert_kit_v2_compliant(tid, reg, html)
    _assert_all_range_inputs_clamped(tid, html)
    assert not re.search(r"(?<![a-zA-Z_])(?:nan|inf)(?![a-zA-Z_])", html, re.IGNORECASE)


@pytest.mark.parametrize(("tid", "reg"), list(UNIV_28_REGISTERS.items()))
def test_univ_25_templates_custom_params_audit_clean(tid: str, reg: str) -> None:
    cases = UNIV_CUSTOM_PARAM_CASES[tid]
    assert len(cases) >= 2
    for params in cases:
        html = render_visualizer_template(tid, params=params)
        _assert_kit_v2_compliant(tid, reg, html)
        _assert_all_range_inputs_clamped(tid, html)
        assert not re.search(r"(?<![a-zA-Z_])(?:nan|inf)(?![a-zA-Z_])", html, re.IGNORECASE)


@pytest.mark.parametrize(("tid", "reg"), list(UNIV_28_REGISTERS.items()))
def test_univ_25_templates_malformed_and_out_of_range_params_safe(tid: str, reg: str) -> None:
    bad_payloads: list[dict[str, object]] = [
        {
            "eps": float("nan"),
            "delta": float("inf"),
            "order": True,
            "x0": float("-inf"),
            "y0": "bad",
            "n": False,
            "axis_c": "bad",
            "pos": float("nan"),
            "alpha": None,
            "a": float("inf"),
            "b": True,
            "c": "bad",
            "d": float("-inf"),
            "step": "bad",
            "m": True,
            "r": float("nan"),
            "angle": "bad",
            "k_iter": False,
            "a11": float("nan"),
            "a12": float("inf"),
            "a22": "bad",
            "prior": "bad",
            "tpr": float("nan"),
            "fpr": float("inf"),
            "p1": True,
            "p2": float("-inf"),
            "seed": "bad",
            "conf": True,
            "mode": "unknown_mode",
            "fn_mode": "bad",
            "fn": "bad",
            "dist": "bad",
            "zoom_cancel": "bad",
            "surface": "bad",
            "zeta": "bad",
            "row": True,
            "by": float("nan"),
            "h": float("inf"),
            "dx": "bad",
            "r_val": "bad",
            "z0": None,
            "k": float("nan"),
            "p": False,
            "x": True,
            "theta": "bad",
        },
        {
            "eps": -9.0,
            "delta": -9.0,
            "order": -5,
            "x0": -999.0,
            "y0": -999.0,
            "n": -10,
            "axis_c": -99.0,
            "pos": -5.0,
            "alpha": -100.0,
            "a": -99.0,
            "b": -99.0,
            "c": -99.0,
            "d": -99.0,
            "step": -5,
            "m": -1,
            "r": -1,
            "angle": -999,
            "k_iter": -5,
            "a11": -99.0,
            "a12": -99.0,
            "a22": -99.0,
            "prior": -10.0,
            "tpr": -10.0,
            "fpr": -10.0,
            "p1": -999.0,
            "p2": -999.0,
            "seed": -5,
            "conf": 10,
        },
        {
            "eps": 99.0,
            "delta": 99.0,
            "order": 999,
            "x0": 999.0,
            "y0": 999.0,
            "n": 9999,
            "axis_c": 999.0,
            "pos": 99.0,
            "alpha": 999.0,
            "a": 999.0,
            "b": 999.0,
            "c": 999.0,
            "d": 999.0,
            "step": 999,
            "m": 99,
            "r": 99,
            "angle": 9999,
            "k_iter": 999,
            "a11": 999.0,
            "a12": 999.0,
            "a22": 999.0,
            "prior": 999.0,
            "tpr": 999.0,
            "fpr": 999.0,
            "p1": 999.0,
            "p2": 999.0,
            "seed": 999,
            "conf": 999,
        },
    ]
    for payload in bad_payloads:
        html = render_visualizer_template(tid, params=payload)
        _assert_kit_v2_compliant(tid, reg, html)
        _assert_all_range_inputs_clamped(tid, html)
        assert not re.search(r"(?<![a-zA-Z_])(?:nan|inf)(?![a-zA-Z_])", html, re.IGNORECASE)


def test_subjects_univ_visualizer_bindings_all_resolve() -> None:
    atlas_dir = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "subjects"
    expected_bound = {"u_calc": 396, "u_linalg": 353, "u_prob": 289}
    bound_templates: set[str] = set()
    total_shards = 0

    for subj, exp_cnt in expected_bound.items():
        units_dir = atlas_dir / subj / "units"
        assert units_dir.is_dir(), f"Missing units dir: {units_dir}"
        subj_bound = 0
        for unit_file in sorted(units_dir.glob("u*.json")):
            total_shards += 1
            assert unit_file.stat().st_size < 60 * 1024, (unit_file, unit_file.stat().st_size)
            data = json.loads(unit_file.read_text(encoding="utf-8"))
            for sub_kc in data.get("sub_kcs", []):
                vb = sub_kc.get("visualizer_binding") or {}
                engine = str(vb.get("engine") or "")
                tid = vb.get("template_id")
                if engine == "html_kit_v2":
                    assert tid in UNIV_28_REGISTERS, f"{sub_kc.get('sub_kc_id')} unexpected tid={tid!r}"
                    assert tid in KIT_V2_TEMPLATE_IDS
                    assert resolve_visualizer_id(engine) == "html"
                    bound_templates.add(str(tid))
                    subj_bound += 1
                elif engine == "lucern_geom_v1":
                    assert tid is None
                    assert resolve_visualizer_id(engine) == "html"
                    assert vb.get("scene_id")
                else:
                    assert engine == "interactive_math"
                    assert tid is None
        assert subj_bound == exp_cnt, (subj, subj_bound, exp_cnt)

    assert total_shards == 33
    assert bound_templates == set(UNIV_28_REGISTERS)


def test_js_balance_guard_catches_syntax_regressions() -> None:
    assert _find_js_balance_error('var x = "abc"; var y = 10 / 2 / 5;') is None
    assert _find_js_balance_error('var r = /a[\\]/]b\\/c/gi; var d = r.test("x") ? 1 : 2;') is None
    assert _find_js_balance_error("var s = `hello ${a + `{b}`}`;") is None
    assert _find_js_balance_error('var x = "unterminated') is not None
    assert _find_js_balance_error("var x = [1, 2);") is not None
    assert _find_js_balance_error("function f() { return (1 + 2; }") is not None
    assert _find_js_balance_error("/* comment") is not None
    assert _find_js_balance_error("var s = `hello ${unclosed`;") is not None

    with pytest.raises(AssertionError, match="missing DOM id"):
        _assert_dom_ids_valid_and_referenced(
            "synthetic",
            '<div id="ok"></div>',
            ["var el = document.getElementById('missing-el');"],
        )
    with pytest.raises(AssertionError, match="duplicate HTML id"):
        _assert_dom_ids_valid_and_referenced(
            "synthetic",
            '<div id="dup"></div><span id="dup"></span>',
            ["var el = document.getElementById('dup');"],
        )


def test_all_kit_v2_templates_script_js_syntax_and_balance(tmp_path: Path) -> None:
    node_bin = shutil.which("node")
    vm_payload: list[dict[str, object]] = []
    seen_unique_scripts: set[str] = set()
    render_count = 0

    for tid in KIT_V2_TEMPLATE_IDS:
        param_cases: list[dict[str, object]] = [{}] + list(UNIV_CUSTOM_PARAM_CASES.get(tid, []))
        for case_idx, params in enumerate(param_cases):
            render_count += 1
            html = render_visualizer_template(tid, params=params)
            scripts = _extract_script_blocks(tid, html)
            _assert_dom_ids_valid_and_referenced(tid, html, scripts)
            for script_idx, script in enumerate(scripts):
                _assert_js_delimiters_and_strings_balanced(tid, script)
                if node_bin is not None:
                    vm_payload.append(
                        {
                            "tid": tid,
                            "case_idx": case_idx,
                            "script_idx": script_idx,
                            "code": script,
                        }
                    )
                    if script not in seen_unique_scripts:
                        seen_unique_scripts.add(script)
                        js_file = tmp_path / f"{tid}_c{case_idx}_s{script_idx}.js"
                        js_file.write_text(script, encoding="utf-8")
                        proc = subprocess.run(
                            [node_bin, "--check", str(js_file)],
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            check=False,
                        )
                        assert proc.returncode == 0, (
                            f"{tid} (params={params}, script #{script_idx}) failed `node --check`: "
                            f"{proc.stderr.strip() or proc.stdout.strip()}"
                        )

    assert len(KIT_V2_TEMPLATE_IDS) == 106
    assert sum(map(len, UNIV_CUSTOM_PARAM_CASES.values())) == 56
    assert render_count == 106 + 56
    if node_bin is not None:
        vm_runner = (
            "const fs = require('fs'); const vm = require('vm'); "
            "const items = JSON.parse(fs.readFileSync(0, 'utf8')); "
            "for (const item of items) { "
            "try { new vm.Script(item.code); } "
            "catch (err) { console.error(item.tid + '#c' + item.case_idx + 's' + item.script_idx + ': ' + err.message); process.exit(1); } "
            "}"
        )
        vm_proc = subprocess.run(
            [node_bin, "-e", vm_runner],
            input=json.dumps(vm_payload),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert vm_proc.returncode == 0, f"node vm.Script failed: {vm_proc.stderr.strip() or vm_proc.stdout.strip()}"
