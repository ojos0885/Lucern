"""Lucern v1.1 Batch G6 regression gate for the 12 new Kit v2 templates (82 -> 94)."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

import pytest

from deeptutor.agents.visualize.utils import validate_and_audit_visualization
from deeptutor.learning.atlas.html_templates import (
    EXTRA_15_TEMPLATE_IDS,
    FIRST_64_TEMPLATE_IDS,
    G6_12_TEMPLATE_IDS,
    KIT_V2_TEMPLATE_IDS,
    TEMPLATE_BUILDERS,
    U_PROB_G2_TEMPLATE_IDS,
    render_visualizer_template,
)
from deeptutor.learning.atlas.kit_v2.param_schemas import (
    PARAM_SCHEMAS,
    validate_params_strict,
)
from deeptutor.learning.atlas.kit_v2.registry import WAVE_B_6_TEMPLATE_IDS
from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
    _exec_single_template,
    _parse_html_for_node,
    _run_node_templates,
)

_DT_SRC = Path(__file__).resolve().parents[2]
_KIT_V2_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "kit_v2"
_G6_SUBJECT_FILES: tuple[str, ...] = (
    "h_chem_g6.py",
    "h_phys_g6.py",
    "j_phys_g6.py",
    "j_chem_g6.py",
    "h_bio_g6.py",
)

EXPECTED_G6_12_IDS: tuple[str, ...] = (
    "chem_organic_retrosyn_mech_v1",
    "chem_ionic_coexist_mole_v1",
    "phys_connected_pulley_sys_v1",
    "phys_kinematics_chase_vt_v1",
    "phys_thermo_pv_ideal_gas_v1",
    "phys_modern_photoelectric_v1",
    "phys_wheatstone_halfdeflect_v1",
    "phys_j_vernier_density_v1",
    "phys_j_sound_oscilloscope_v1",
    "jchem_water_electrolysis_lab_v1",
    "bio_membrane_transport_enzyme_v1",
    "bio_population_ecosystem_flow_v1",
)


def _visual_cols(text: str) -> int:
    cols = 0
    for ch in text.strip():
        if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef":
            cols += 2
        else:
            cols += 1
    return cols


def test_g6_94_catalog_order_line_caps_and_headless_ast() -> None:
    assert G6_12_TEMPLATE_IDS == EXPECTED_G6_12_IDS
    assert len(G6_12_TEMPLATE_IDS) == 12
    assert len(WAVE_B_6_TEMPLATE_IDS) == 6
    assert len(KIT_V2_TEMPLATE_IDS) == 106
    assert len(set(KIT_V2_TEMPLATE_IDS)) == 106
    assert len(TEMPLATE_BUILDERS) == 106
    assert list(TEMPLATE_BUILDERS.keys()) == list(KIT_V2_TEMPLATE_IDS)
    assert KIT_V2_TEMPLATE_IDS[:64] == FIRST_64_TEMPLATE_IDS
    assert KIT_V2_TEMPLATE_IDS[64:79] == EXTRA_15_TEMPLATE_IDS
    assert KIT_V2_TEMPLATE_IDS[79:82] == U_PROB_G2_TEMPLATE_IDS
    assert KIT_V2_TEMPLATE_IDS[82:94] == G6_12_TEMPLATE_IDS
    assert KIT_V2_TEMPLATE_IDS[94:100] == WAVE_B_6_TEMPLATE_IDS
    assert len(PARAM_SCHEMAS) == 106
    assert set(PARAM_SCHEMAS.keys()) == set(KIT_V2_TEMPLATE_IDS)

    forbidden_prefixes = (
        "deeptutor.api",
        "fastapi",
        "starlette",
        "electron",
        "deeptutor.agents",
        "deeptutor.config",
        "jsonschema",
        "sympy",
        "numpy",
        "torch",
        "three",
    )
    for fname in _G6_SUBJECT_FILES:
        fpath = _KIT_V2_DIR / "subjects" / fname
        assert fpath.is_file(), f"Missing G6 module: {fpath}"
        lines = fpath.read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 1000, f"{fname} has {len(lines)} lines (> 1000)"
        tree = ast.parse("\n".join(lines), filename=str(fpath))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes), (
                        f"{fname} illegally imports {alias.name!r}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_prefixes), (
                    f"{fname} illegally imports from {node.module!r}"
                )

    # True lazy import check in fresh subprocess
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_DT_SRC)
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import json, sys; import deeptutor.learning.atlas; "
            "print(json.dumps(sorted(m for m in sys.modules if 'kit_v2.subjects.' in m)))",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert json.loads(proc.stdout) == []


@pytest.mark.parametrize("tid", list(EXPECTED_G6_12_IDS))
def test_g6_12_templates_schema_parity_audit_and_hygiene(tid: str) -> None:
    schema = PARAM_SCHEMAS[tid]
    assert len(schema) >= 2
    defaults = {k: spec.default for k, spec in schema.items()}
    assert validate_params_strict(tid, defaults) == []

    html_none = render_visualizer_template(tid)
    html_empty = render_visualizer_template(tid, {})
    html_schema = render_visualizer_template(tid, defaults)
    assert html_none == html_empty == html_schema

    assert '<html lang="zh-CN" data-register="' in html_none
    assert 'data-lucern-kit="v2"' in html_none
    assert f'data-kit-id="{tid}"' in html_none
    assert '<figure id="fig-1" class="ve-steps" data-start="1">' in html_none
    assert 'data-go="reset"' in html_none
    assert '<details class="ve-notes">' in html_none
    assert '<details class="ve-notes" open' not in html_none

    # Zero forbidden tokens
    assert "$" not in html_none
    # The shared shell uses two JS regex start anchors. All other carets
    # remain errors, including exponents leaking into rendered labels.
    checked = html_none.replace(r"/^(\d*)/", "").replace(r"/^[A-Za-z]\d/", "")
    assert "^" not in checked
    assert not re.search(r"\b(?:NaN|Infinity)\b", html_none)
    assert not re.search(r"https?://", html_none, re.IGNORECASE)
    for bad in ("eval(", "new Function", "feTurbulence", "<select", "#FFDD00", "#ffdd00", "100vh"):
        assert bad not in html_none, f"{tid} contains forbidden {bad!r}"
    assert not re.search(r"[\U0001F300-\U0001FAFF]", html_none)

    audit = validate_and_audit_visualization("html", html_none, attempt=1)
    assert audit.ok is True, f"{tid} audit failed: {audit.hard_errors}"
    assert audit.soft_warnings == [], f"{tid} soft warnings: {audit.soft_warnings}"

    for attrs, body in re.findall(r"<text\b([^>]*)>([\s\S]*?)</text>", html_none):
        assert "class=" in attrs, f"{tid} SVG <text> missing class: {attrs}"
        assert not re.search(r'fill\s*=\s*["\'](?:#000(?:000)?|black)["\']', attrs, re.IGNORECASE)
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", body)).strip()
        if plain:
            assert _visual_cols(plain) <= 34, f"{tid} SVG text > 34 cols: {plain!r}"


def test_g6_12_templates_node_v8_execution_and_2plus_param_dom_sensitivity() -> None:
    if shutil.which("node") is None:
        pytest.skip("node executable not available for V8 checks")

    # 1. Exercise all controls across all 12 new templates
    cases: list[dict[str, Any]] = []
    for tid in EXPECTED_G6_12_IDS:
        html = render_visualizer_template(tid)
        dom, tpl_scripts, _ = _parse_html_for_node(html)
        cases.append({"id": tid, "dom": dom, "scripts": tpl_scripts, "exerciseAll": True})

    results = _run_node_templates(cases)
    bad_tok = re.compile(r"\b(?:NaN|Infinity|undefined)\b")
    for res in results:
        tid = res["id"]
        assert res["ok"], f"{tid} V8 failure: {res.get('error')}"
        for st in res["states"]:
            for kpi in st["kpis"]:
                assert not bad_tok.search(kpi["text"]), f"{tid} KPI NaN/undef: {kpi}"
                assert "^" not in kpi["text"]
            for txt in st["texts"]:
                assert not bad_tok.search(txt["text"]), f"{tid} text NaN/undef: {txt}"
                assert "^" not in txt["text"]
            for g in st["allSvgGeom"]:
                if g["hidden"] or g["clipped"]:
                    continue
                for ak, av in g["attrs"].items():
                    if ak in ("x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "width", "height", "d", "points"):
                        assert "NaN" not in av and "Infinity" not in av

    # 2. Verify >= 2 distinct non-decorative parameters per template individually mutate DOM/SVG
    sens_cases: list[dict[str, Any]] = []
    expected_pairs: dict[str, list[str]] = {}
    for tid in EXPECTED_G6_12_IDS:
        schema = PARAM_SCHEMAS[tid]
        base_html = render_visualizer_template(tid, {})
        b_dom, b_scripts, _ = _parse_html_for_node(base_html)
        sens_cases.append({"id": f"{tid}::base", "dom": b_dom, "scripts": b_scripts, "exerciseAll": False})
        tags: list[str] = []
        for pname, spec in schema.items():
            if spec.kind == "enum" and len(spec.choices) >= 2:
                alt_val = next(c for c in spec.choices if c != spec.default)
            elif spec.kind == "bool":
                alt_val = not bool(spec.default)
            elif spec.kind == "int":
                lo, hi = int(spec.min_val), int(spec.max_val)  # type: ignore[arg-type]
                alt_val = hi if abs(hi - int(spec.default)) >= abs(int(spec.default) - lo) else lo
            elif spec.kind == "float":
                lo, hi = float(spec.min_val), float(spec.max_val)  # type: ignore[arg-type]
                alt_val = round(hi if abs(hi - float(spec.default)) >= abs(float(spec.default) - lo) else lo, 2)
            else:
                continue
            alt_html = render_visualizer_template(tid, {pname: alt_val})
            a_dom, a_scripts, _ = _parse_html_for_node(alt_html)
            tag = f"{tid}::{pname}"
            tags.append(tag)
            sens_cases.append({"id": tag, "dom": a_dom, "scripts": a_scripts, "exerciseAll": False})
        expected_pairs[tid] = tags

    sens_res = {r["id"]: r for r in _run_node_templates(sens_cases)}
    for tid, tags in expected_pairs.items():
        st_base = sens_res[f"{tid}::base"]["states"][0]
        mutating_params = 0
        for tag in tags:
            st_alt = sens_res[tag]["states"][0]
            if (st_base["allSvgGeom"], st_base["texts"], st_base["kpis"]) != (
                st_alt["allSvgGeom"],
                st_alt["texts"],
                st_alt["kpis"],
            ):
                mutating_params += 1
        assert mutating_params >= 2, f"{tid} only has {mutating_params} effective params (< 2)"


def test_g6_12_templates_scientific_invariants_in_node_v8() -> None:
    if shutil.which("node") is None:
        pytest.skip("node executable not available for scientific invariant checks")

    # 1. Atwood pulley: m1=3, m2=5 -> a=2.50 m/s^2, T=37.5 N
    r1 = _exec_single_template("phys_connected_pulley_sys_v1", {"mode": "atwood", "m1": 3.0, "m2": 5.0})
    assert "2.50" in r1["states"][0]["kpis"][0]["text"]
    assert "37.5" in r1["states"][0]["kpis"][1]["text"]

    # 2. Chase v-t: chase_const v0=12, a=2, d0=24 -> t_eq=6.00 s, dx=36.0 m
    r2 = _exec_single_template("phys_kinematics_chase_vt_v1", {"mode": "chase_const", "v0": 12.0, "a": 2.0, "d0": 24.0})
    assert "6.00" in r2["states"][0]["kpis"][0]["text"]
    assert "36.0" in r2["states"][0]["kpis"][1]["text"]

    # 3. Thermo p-V: isotherm -> dU=0, isochore -> W=0, adiabatic -> Q=0
    r3_iso = _exec_single_template("phys_thermo_pv_ideal_gas_v1", {"process": "isotherm", "t_k": 300, "v_ratio": 2.0})
    assert "ΔU = 0 J" in r3_iso["states"][0]["kpis"][0]["text"]
    r3_adi = _exec_single_template("phys_thermo_pv_ideal_gas_v1", {"process": "adiabatic", "t_k": 300, "v_ratio": 2.0})
    assert "Q = 0 J" in r3_adi["states"][0]["kpis"][2]["text"]

    # 4. Photoelectric & Bohr: Pt cutoff at freq=7.5 -> Ek=0.00; Bohr n=4 -> 6 lines
    r4_pe = _exec_single_template("phys_modern_photoelectric_v1", {"mode": "photoelectric", "metal": "Pt", "freq": 7.5})
    assert "0.00 eV" in r4_pe["states"][0]["kpis"][1]["text"]
    r4_bohr = _exec_single_template("phys_modern_photoelectric_v1", {"mode": "bohr", "n_upper": 4})
    assert "6 种" in r4_bohr["states"][0]["kpis"][2]["text"]

    # 5. Wheatstone & half-deflect: wheatstone balance at r_var == r_x
    r5 = _exec_single_template("phys_wheatstone_halfdeflect_v1", {"mode": "wheatstone", "r_var": 120.0, "r_x": 120.0})
    assert "精准平衡" in r5["states"][0]["kpis"][1]["text"]

    # 6. Organic retrosyn: elim_add temp=170 -> CH2=CH2
    r6 = _exec_single_template("chem_organic_retrosyn_mech_v1", {"mode": "elim_add", "temp": 170})
    assert "CH₂=CH₂" in r6["states"][0]["kpis"][2]["text"]

    # 7. Ionic coexist & N_A/22.4: STP n=2.0 -> 44.8 L
    r7 = _exec_single_template("chem_ionic_coexist_mole_v1", {"mode": "na_stp", "n_mol": 2.0, "temp_cond": "stp"})
    assert "44.8 L" in r7["states"][0]["kpis"][2]["text"]

    # 8. Junior density: m=54, v1=30, v2=50 -> rho=2.70 g/cm^3, 下沉
    r8 = _exec_single_template("phys_j_vernier_density_v1", {"mode": "density_cyl", "mass_g": 54.0, "v1_ml": 30, "v2_ml": 50})
    assert "2.70" in r8["states"][0]["kpis"][1]["text"]
    assert "下沉" in r8["states"][0]["kpis"][2]["text"]

    # 9. Sound echo: dist_m=340 -> t=2.00 s
    r9 = _exec_single_template("phys_j_sound_oscilloscope_v1", {"mode": "echo_sonar", "dist_m": 340})
    assert "2.00 s" in r9["states"][0]["kpis"][2]["text"]

    # 10. Water electrolysis: charge_q=3 -> 2:1, H2 12 mL | O2 6 mL
    r10 = _exec_single_template("jchem_water_electrolysis_lab_v1", {"mode": "electrolysis", "charge_q": 3})
    assert "2 : 1" in r10["states"][0]["kpis"][0]["text"]
    assert "12 mL | O₂ 6 mL" in r10["states"][0]["kpis"][1]["text"]

    # 11. Bio membrane transport: atp_on=False -> active transport rate = 0.00
    r11 = _exec_single_template("bio_membrane_transport_enzyme_v1", {"mode": "transport", "atp_on": False})
    assert "/ 0.00" in r11["states"][0]["kpis"][0]["text"]

    # 12. Bio population: K=600, r=0.6 -> K/2=300, peak dN/dt=90.0; eff=15 -> 20.3 kJ
    r12 = _exec_single_template("bio_population_ecosystem_flow_v1", {"mode": "growth_js", "k_cap": 600, "r_rate": 0.6, "eff_pct": 15})
    assert "K/2 = 300" in r12["states"][0]["kpis"][0]["text"]
    assert "90.0" in r12["states"][0]["kpis"][1]["text"]
    assert "20.3 kJ" in r12["states"][0]["kpis"][2]["text"]
