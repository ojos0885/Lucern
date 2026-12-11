"""Stage 1.1 Track 1B comprehensive audit tests for Kit v2 HTML templates
(17 junior + 20 HS/univ = 37 total), strict SVG text width <= 34 cols,
zero raw LaTeX/CDN, and zero soft_warnings under validate_and_audit_visualization.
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

EXPECTED_17_JUNIOR_IDS: tuple[str, ...] = (
    # 7 j_math
    "math_geom_svg_v1",
    "math_numline_abs_v1",
    "math_func_linear_quad_inv_v1",
    "math_angle_parallel_v1",
    "math_cong_transform_v1",
    "math_circle_tangent_v1",
    "math_stat_prob_tree_v1",
    # 5 j_phys
    "phys_measure_thermal_lab_v1",
    "phys_optics_wave_bench_v1",
    "phys_mech_fbd_lever_v1",
    "phys_hydro_buoyancy_v1",
    "phys_junior_circuit_em_v1",
    # 5 j_chem
    "jchem_micro_balance_v1",
    "jchem_solubility_curve_v1",
    "jchem_gas_apparatus_v1",
    "jchem_acid_base_salt_wheel_v1",
    "jchem_metal_activity_rack_v1",
)

RAW_LATEX_MARKERS: tuple[str, ...] = (
    r"\frac",
    r"\sin",
    r"\cos",
    r"\theta",
    r"\mu",
    r"\cdot",
    r"\times",
    r"\to",
    r"\text{",
)


def _visual_cols(text: str) -> int:
    cols = 0
    for ch in text:
        if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef":
            cols += 2
        else:
            cols += 1
    return cols


def _strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s)


def test_kit_v2_registry_counts_and_no_11th_plugin() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 100
    assert set(KIT_V2_TEMPLATE_IDS) == set(TEMPLATE_BUILDERS)
    for jid in EXPECTED_17_JUNIOR_IDS:
        assert jid in KIT_V2_TEMPLATE_IDS, f"Missing junior Kit v2 template: {jid}"

    # html_kit_v2 routes cleanly to existing "html" plugin (never adding #11)
    assert resolve_visualizer_id("html_kit_v2") == "html"
    assert resolve_visualizer_id("svg") == "svg"


@pytest.mark.parametrize("template_id", list(KIT_V2_TEMPLATE_IDS))
def test_all_24_kit_v2_templates_strict_audit_and_svg_cols(template_id: str) -> None:
    html = render_visualizer_template(template_id)
    assert isinstance(html, str) and len(html) > 200

    # Structural Kit v2 markers
    assert '<html lang="zh-CN"' in html
    assert 'data-register="' in html
    assert 'data-lucern-kit="v2"' in html
    assert '<figure id="fig-1" class="ve-steps" data-start="1">' in html

    # Zero raw $, raw LaTeX, external URLs, or unsafe constructs
    assert "$" not in html, f"Raw '$' found in {template_id}"
    for marker in RAW_LATEX_MARKERS:
        assert marker not in html, f"Raw LaTeX marker {marker!r} found in {template_id}"
    for bad in ("http://", "https://", "cdn.", "eval(", "new Function", "100vh"):
        assert bad not in html, f"Forbidden token {bad!r} found in {template_id}"

    # Official visualizer audit must pass with ZERO soft warnings
    audit = validate_and_audit_visualization("html", html, attempt=1)
    assert audit.ok is True, f"Audit failed for {template_id}: {audit}"
    assert audit.soft_warnings == [], f"Soft warnings in {template_id}: {audit.soft_warnings}"

    # Every SVG <text> tag must be <= 34 visual cols and must not hardcode pure black fill
    for attrs, body in re.findall(r"<text\b([^>]*)>(.*?)</text>", html, re.DOTALL):
        plain = re.sub(r"\s+", " ", _strip_tags(body)).strip()
        if plain:
            cols = _visual_cols(plain)
            assert cols <= 34, f"{template_id} SVG <text> {plain!r} exceeds 34 visual cols ({cols})"
        assert not re.search(r'fill\s*=\s*["\'](?:#000(?:000)?|black)["\']', attrs, re.IGNORECASE), (
            f"{template_id} hardcodes black fill on <text>: {attrs}"
        )


def test_junior_17_templates_accept_custom_parameters_cleanly() -> None:
    custom_cases: dict[str, dict[str, object]] = {
        "math_geom_svg_v1": {"title": "自定义直角三角形勾股验证", "caption": "a=5, b=12, c=13"},
        "math_numline_abs_v1": {"a": -3, "b": 4, "expr": "|x - 1| = 3"},
        "math_func_linear_quad_inv_v1": {"mode": "inverse", "k": -6, "title": "反比例函数 y=-6/x"},
        "math_angle_parallel_v1": {"angle1": 62, "title": "平行线同旁内角互补 62° 与 118°"},
        "math_cong_transform_v1": {"criterion": "ASA", "title": "ASA 全等与对称变换"},
        "math_circle_tangent_v1": {"radius": 5, "distance": 3, "title": "垂径定理与切线判定"},
        "math_stat_prob_tree_v1": {"mode": "tree", "title": "不放回两步摸球树状图"},
        "phys_measure_thermal_lab_v1": {"instrument": "thermometer", "reading": "-14 °C"},
        "phys_optics_wave_bench_v1": {"u_cm": 15, "f_cm": 10, "title": "凸透镜 f < u < 2f 成像"},
        "phys_mech_fbd_lever_v1": {"f1": 30, "l1": 4, "l2": 2, "title": "杠杆 F1l1=F2l2 平衡"},
        "phys_hydro_buoyancy_v1": {"g_n": 10, "f_show": 6, "title": "称重法测浮力 4 N"},
        "phys_junior_circuit_em_v1": {"r1": 6, "r2": 3, "title": "并联等效电阻 2 Ω"},
        "jchem_micro_balance_v1": {"equation": "2H2 + O2 = 2H2O", "title": "反应前后原子数守恒"},
        "jchem_solubility_curve_v1": {"s1": 100, "s2": 40, "title": "降温析晶定量计算"},
        "jchem_gas_apparatus_v1": {"gas": "CO2", "method": "向上排空气法"},
        "jchem_acid_base_salt_wheel_v1": {"pair": "BaCl2 + Na2SO4", "precip": "BaSO4 白色沉淀"},
        "jchem_metal_activity_rack_v1": {"metal": "Zn", "salts": "Cu(NO3)2, AgNO3"},
    }
    for tid, params in custom_cases.items():
        html = render_visualizer_template(tid, params=params)
        audit = validate_and_audit_visualization("html", html, attempt=1)
        assert audit.ok is True, f"Custom render audit failed for {tid}: {audit}"
        assert audit.soft_warnings == [], f"Custom render soft warnings for {tid}: {audit.soft_warnings}"
        assert "$" not in html
