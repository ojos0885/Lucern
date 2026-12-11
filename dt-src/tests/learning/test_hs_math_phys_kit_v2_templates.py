"""M2 audit & functional tests for all 15 High School Math & Physics Kit v2 templates
(6 new h_math + 2 enhanced h_phys + 7 new h_phys = 15 HS templates, 37 total).
"""

from __future__ import annotations

import re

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

HS_MATH_NEW_6_REGISTERS: dict[str, str] = {
    "hmath_trig_wave_v1": "blueprint",
    "hmath_exp_log_inv_v1": "paper",
    "hmath_conic_ecc_v1": "blueprint",
    "hmath_space_vec_3d_v1": "blueprint",
    "hmath_deriv_param_v1": "instrument",
    "hmath_normal_hist_v1": "instrument",
}

HS_PHYS_ALL_9_REGISTERS: dict[str, str] = {
    "phys_fbd_incline_v1": "blueprint",
    "phys_circuit_ohm_v1": "blueprint",
    "phys_conveyor_plank_v1": "instrument",
    "phys_projectile_circle_v1": "blueprint",
    "phys_collision_mom_energy_v1": "instrument",
    "phys_mag_boundary_circle_v1": "blueprint",
    "phys_em_rod_coupled_v1": "instrument",
    "phys_wave_optics_shift_v1": "paper",
    "phys_electrostatic_cap_v1": "blueprint",
}

HS_15_TEMPLATE_REGISTERS: dict[str, str] = {
    **HS_MATH_NEW_6_REGISTERS,
    **HS_PHYS_ALL_9_REGISTERS,
}

HS_CUSTOM_PARAM_CASES: dict[str, list[dict[str, object]]] = {
    "hmath_trig_wave_v1": [
        {"A": 2.5, "omega": 3.0, "phi": -1.57, "path": "scale_first"},
        {"A": 1.0, "omega": 0.5, "phi": 2.0, "path": "shift_first"},
    ],
    "hmath_exp_log_inv_v1": [
        {"a": 0.5, "show_diag": True, "show_pow": True, "x_max": 12},
        {"a": 3.0, "show_diag": False, "show_pow": True, "x_max": 18},
    ],
    "hmath_conic_ecc_v1": [
        {"e": 1.0, "k": -1.2, "m": 0.8},
        {"e": 1.8, "k": 1.5, "m": -0.6},
    ],
    "hmath_space_vec_3d_v1": [
        {"yaw": 55, "pitch": 40, "line_ang": 60, "flip_n": True},
        {"yaw": 20, "pitch": 15, "line_ang": 45, "flip_n": False},
    ],
    "hmath_deriv_param_v1": [
        {"a": 2.0, "x0": 0.8, "mode": "tangent"},
        {"a": -0.5, "x0": 2.0, "mode": "cubic"},
    ],
    "hmath_normal_hist_v1": [
        {"mode": "normal", "mu": 1.0, "sigma": 1.5, "k_sigma": 2},
        {"mode": "hist", "p_pct": 80},
    ],
    "phys_fbd_incline_v1": [
        {"theta": 37, "mu": 0.25, "alpha": 15, "mode": "triangle"},
        {"theta": 53, "mu": 0.50, "alpha": -10, "mode": "incline"},
    ],
    "phys_circuit_ohm_v1": [
        {"emf": 9.0, "r_int": 1.5, "r1": 4.0, "r2": 8.0, "meter_mode": "inner"},
        {"emf": 6.0, "r_int": 0.8, "r1": 3.0, "r2": 6.0, "meter_mode": "er_out"},
        {"emf": 12.0, "r_int": 1.0, "r1": 6.0, "r2": 3.0, "meter_mode": "er_in"},
    ],
    "phys_conveyor_plank_v1": [
        {"v0": 8.0, "vb": 2.0, "mu": 0.4, "L": 6.0},
        {"v0": 0.0, "vb": 8.0, "mu": 0.15, "L": 12.0},
    ],
    "phys_projectile_circle_v1": [
        {"mode": "rope", "v0": 4.0, "h_or_r": 2.0},
        {"mode": "rod", "v0": 3.0, "h_or_r": 2.5},
        {"mode": "orbit", "v0": 10.0, "h_or_r": 3.0},
    ],
    "phys_collision_mom_energy_v1": [
        {"m1": 2.0, "m2": 6.0, "v1": 5.0, "v2": -3.0, "e": 0.0},
        {"m1": 5.0, "m2": 3.0, "v1": 4.0, "v2": 1.0, "e": 0.5},
    ],
    "phys_mag_boundary_circle_v1": [
        {"bound": "parallel", "mode": "rotate", "v_scale": 90, "alpha": 30},
        {"bound": "circle", "mode": "scale", "v_scale": 85, "alpha": 60},
    ],
    "phys_em_rod_coupled_v1": [
        {"mode": "coast", "B": 1.5, "R": 4.0, "F": 6.0},
        {"mode": "cap", "B": 2.0, "R": 2.0, "F": 8.0},
        {"mode": "double", "B": 1.0, "R": 3.0, "F": 4.0},
    ],
    "phys_wave_optics_shift_v1": [
        {"tab": "optics", "dir": "left", "dt": 0.5, "inc_deg": 55, "n_idx": 1.6},
        {"tab": "thermo", "dir": "right", "dt": 0.25, "inc_deg": 30, "n_idx": 1.33},
    ],
    "phys_electrostatic_cap_v1": [
        {"mode": "cap", "conn": "U_const", "d_mm": 8, "eps_r": 3, "q_sign": 1},
        {"mode": "field", "conn": "Q_const", "d_mm": 4, "eps_r": 1, "q_sign": -1},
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


def _assert_kit_v2_compliant(tid: str, expected_register: str, html: str) -> None:
    assert f'<html lang="zh-CN" data-register="{expected_register}" data-lucern-kit="v2">' in html
    assert '<figure id="fig-1" class="ve-steps" data-start="1">' in html
    assert re.search(r'<figcaption\b[^>]*><span class="fig-n"></span>', html)
    assert '<ol class="ve-cap">' in html
    assert 'data-go="reset"' in html

    # Every <input> and <select> must carry aria-label and be paired with <label; .lk-seg uses role="radiogroup"
    assert "<label" in html or 'role="radiogroup"' in html
    for tag_match in re.finditer(r"<(?:input|select)\b([^>]*)>", html):
        assert "aria-label=" in tag_match.group(1), f"{tid} control missing aria-label: {tag_match.group(0)}"
        id_m = re.search(r'\bid\s*=\s*["\']([^"\']+)["\']', tag_match.group(1))
        if id_m:
            assert f'for="{id_m.group(1)}"' in html, f"{tid} input missing matching <label for={id_m.group(1)!r}>"
    for seg_match in re.finditer(r'<div\b[^>]*class="[^"]*\blk-seg\b[^"]*"[^>]*>', html):
        assert 'role="radiogroup"' in seg_match.group(0), f"{tid} .lk-seg missing role='radiogroup'"
        assert "aria-label=" in seg_match.group(0), f"{tid} .lk-seg missing aria-label"
        assert 'aria-pressed="' in html, f"{tid} .lk-seg missing aria-pressed buttons"

    # Zero raw $, zero LaTeX macros, zero external URLs, zero unsafe tokens
    assert "$" not in html, f"Raw '$' found in {tid}"
    for tok in FORBIDDEN_LATEX_TOKENS:
        assert tok not in html, f"Forbidden LaTeX {tok!r} found in {tid}"
    for bad in ("http://", "https://", "cdn.", "eval(", "new Function", "100vh"):
        assert bad not in html, f"Forbidden token {bad!r} found in {tid}"

    # Full audit pass at attempt=1 with ZERO hard errors and ZERO soft warnings
    audit = validate_and_audit_visualization("html", html, attempt=1)
    assert audit.ok is True, f"{tid} audit failed: {audit.hard_errors}"
    assert audit.hard_errors == [], f"{tid} hard_errors: {audit.hard_errors}"
    assert audit.soft_warnings == [], f"{tid} soft_warnings: {audit.soft_warnings}"

    # Every SVG <text> must carry a recognized class, never black fill, and <= 34 visual cols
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


def test_hs_kit_v2_registry_37_and_10_visualizer_plugins_lock() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 100
    assert set(KIT_V2_TEMPLATE_IDS) == set(TEMPLATE_BUILDERS.keys())
    for tid in HS_15_TEMPLATE_REGISTERS:
        assert tid in KIT_V2_TEMPLATE_IDS, f"Missing HS Kit v2 template: {tid}"

    # Visualizer plugin count strictly remains 10 (never register an 11th)
    all_plugins = core_visualizers() + bundled_visualizers()
    assert len(all_plugins) == 10
    assert len(get_visualizer_registry().catalog()) == 10
    assert resolve_visualizer_id("html_kit_v2") == "html"


@pytest.mark.parametrize(("tid", "reg"), list(HS_15_TEMPLATE_REGISTERS.items()))
def test_hs_15_templates_default_params_audit_clean(tid: str, reg: str) -> None:
    html = render_visualizer_template(tid, params={})
    _assert_kit_v2_compliant(tid, reg, html)


@pytest.mark.parametrize(("tid", "reg"), list(HS_15_TEMPLATE_REGISTERS.items()))
def test_hs_15_templates_custom_params_audit_clean(tid: str, reg: str) -> None:
    cases = HS_CUSTOM_PARAM_CASES[tid]
    assert len(cases) >= 2
    for params in cases:
        html = render_visualizer_template(tid, params=params)
        _assert_kit_v2_compliant(tid, reg, html)


def test_enhanced_existing_hphys_templates_preserve_controls_and_add_hs_features() -> None:
    # phys_fbd_incline_v1 preserves legacy controls + adds dynamic equilibrium closed force triangle
    fbd_html = render_visualizer_template("phys_fbd_incline_v1")
    for legacy_id in ("inc-theta", "inc-mu", "inc-reset", "inc-para", "inc-norm", "inc-state"):
        assert f'id="{legacy_id}"' in fbd_html
    assert "动态平衡三力封闭三角形" in fbd_html
    assert 'id="inc-tri-btn"' in fbd_html

    # phys_circuit_ohm_v1 preserves legacy controls + adds meter bias / E,r switch
    cir_html = render_visualizer_template("phys_circuit_ohm_v1")
    for legacy_id in ("cir-r1", "cir-r2", "cir-mode", "cir-reset", "cir-req", "cir-i", "cir-u"):
        assert f'id="{legacy_id}"' in cir_html
    assert 'id="cir-meter"' in cir_html
    for mode_val in ("ideal", "outer", "inner", "er_out", "er_in"):
        assert f'value="{mode_val}"' in cir_html
