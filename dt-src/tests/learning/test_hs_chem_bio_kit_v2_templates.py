"""M4A audit & functional tests for all 16 High School Chemistry & Biology Kit v2 templates
(2 upgraded + 7 net-new h_chem + 3 upgraded + 4 net-new h_bio = 16 HS Chem/Bio templates, 48 total).
"""

from __future__ import annotations

import json
from pathlib import Path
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

HS_CHEM_9_REGISTERS: dict[str, str] = {
    "chem_redox_stepper_v1": "paper",
    "chem_equilibrium_v1": "instrument",
    "chem_aqueous_delta_ph_v1": "instrument",
    "chem_electrochem_membrane_v1": "blueprint",
    "chem_vsepr_crystal_cell_v1": "blueprint",
    "chem_gas_apparatus_chain_v1": "paper",
    "chem_industrial_flow_ksp_v1": "instrument",
    "chem_periodic_amphoteric_v1": "instrument",
    "chem_organic_func_isomer_v1": "blueprint",
}

HS_BIO_7_REGISTERS: dict[str, str] = {
    "bio_photo_resp_v1": "instrument",
    "bio_punnett_pedigree_v1": "paper",
    "bio_action_potential_v1": "instrument",
    "bio_cell_division_sync_v1": "instrument",
    "bio_dna_pcr_sim_v1": "blueprint",
    "bio_homeostasis_loop_v1": "paper",
    "bio_plasmid_digest_gel_v1": "instrument",
}

HS_CHEM_BIO_16_REGISTERS: dict[str, str] = {
    **HS_CHEM_9_REGISTERS,
    **HS_BIO_7_REGISTERS,
}

HS_CHEM_BIO_CUSTOM_PARAM_CASES: dict[str, list[dict[str, object]]] = {
    "chem_redox_stepper_v1": [
        {"equation": "Zn + 2HCl = ZnCl2 + H2", "bridge": "single", "medium": "acid"},
        {"equation": "Cl2 + 2OH- = Cl- + ClO- + H2O", "bridge": "disprop", "medium": "base"},
    ],
    "chem_equilibrium_v1": [
        {"k": 2.5, "q": 5.0, "delta_h": 45.0, "inert": "const_V"},
        {"k": 8.0, "q": 1.2, "delta_h": -92.0, "inert": "const_P"},
    ],
    "chem_aqueous_delta_ph_v1": [
        {"acid": "CH3COOH", "ph": 4.75},
        {"acid": "H2C2O4", "ph": 2.7},
    ],
    "chem_electrochem_membrane_v1": [
        {"mode": "fuel_cell", "medium": "acid"},
        {"mode": "bipolar", "medium": "base"},
    ],
    "chem_vsepr_crystal_cell_v1": [
        {"tab": "vsepr", "mol": "H2O"},
        {"tab": "crystal", "cell": "diamond"},
    ],
    "chem_gas_apparatus_chain_v1": [
        {"gas": "NH3", "order": "dry_first", "dryer": "H2SO4", "tube": "short_in", "tail": "direct"},
        {"gas": "CO2", "order": "purify_first", "dryer": "CaCl2", "tube": "long_in", "tail": "funnel"},
    ],
    "chem_industrial_flow_ksp_v1": [
        {"ph": 4.0, "oxidize_fe2": True},
        {"ph": 5.5, "oxidize_fe2": False},
    ],
    "chem_periodic_amphoteric_v1": [
        {"tab": "radius_i1", "species": "O2-", "naoh": 1.5},
        {"tab": "amphoteric_al", "species": "Al3+", "naoh": 3.5},
    ],
    "chem_organic_func_isomer_v1": [
        {"mode": "isomer_nmr", "preset": "aspirin"},
        {"mode": "retrosynth", "preset": "cinnamaldehyde"},
    ],
    "bio_photo_resp_v1": [
        {"light": 85, "resp": 3, "perturb": "co2_up"},
        {"light": 40, "resp": 5, "perturb": "light_off"},
    ],
    "bio_punnett_pedigree_v1": [
        {"mode": "lethal", "p1": "Aa", "p2": "Aa", "mate": "random", "epi": "97"},
        {"mode": "xlinked", "p1": "XBXb", "p2": "XBY", "mate": "self", "epi": "1231"},
    ],
    "bio_action_potential_v1": [
        {"stim": 30, "na_ext": 100, "k_ext": 8, "galv_pos": "syn_post"},
        {"stim": 75, "na_ext": 180, "k_ext": 3, "galv_pos": "axon_off"},
    ],
    "bio_cell_division_sync_v1": [
        {"div_type": "meiosis", "stage": 7},
        {"div_type": "mitosis", "stage": 4},
    ],
    "bio_dna_pcr_sim_v1": [
        {"mode": "dna_rep", "cycles": 4, "base_m": 150},
        {"mode": "pcr", "cycles": 5, "base_m": 200},
    ],
    "bio_homeostasis_loop_v1": [
        {"tab": "thyroid", "perturb": "no_iodine"},
        {"tab": "water_salt", "perturb": "dehydrate"},
    ],
    "bio_plasmid_digest_gel_v1": [
        {"enzymes": "EcoRI+HindIII"},
        {"enzymes": "EcoRI_single"},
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
    assert '<figcaption><span class="fig-n"></span>' in html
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

    # Zero raw $, zero LaTeX macros, zero external URLs, zero unsafe tokens or #FFDD00
    assert "$" not in html, f"Raw '$' found in {tid}"
    for tok in FORBIDDEN_LATEX_TOKENS:
        assert tok not in html, f"Forbidden LaTeX {tok!r} found in {tid}"
    for bad in ("http://", "https://", "cdn.", "eval(", "new Function", "100vh", "#FFDD00", "#ffdd00"):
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


def test_hs_chem_bio_kit_v2_registry_48_and_10_visualizer_plugins_lock() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 100
    assert set(KIT_V2_TEMPLATE_IDS) == set(TEMPLATE_BUILDERS.keys())
    for tid in HS_CHEM_BIO_16_REGISTERS:
        assert tid in KIT_V2_TEMPLATE_IDS, f"Missing HS Chem/Bio Kit v2 template: {tid}"

    # Visualizer plugin count strictly remains 10 (never register an 11th)
    all_plugins = core_visualizers() + bundled_visualizers()
    assert len(all_plugins) == 10
    assert len(get_visualizer_registry().catalog()) == 10
    assert resolve_visualizer_id("html_kit_v2") == "html"


@pytest.mark.parametrize(("tid", "reg"), list(HS_CHEM_BIO_16_REGISTERS.items()))
def test_hs_chem_bio_16_templates_default_params_audit_clean(tid: str, reg: str) -> None:
    html = render_visualizer_template(tid, params={})
    _assert_kit_v2_compliant(tid, reg, html)


@pytest.mark.parametrize(("tid", "reg"), list(HS_CHEM_BIO_16_REGISTERS.items()))
def test_hs_chem_bio_16_templates_custom_params_audit_clean(tid: str, reg: str) -> None:
    cases = HS_CHEM_BIO_CUSTOM_PARAM_CASES[tid]
    assert len(cases) >= 2
    for params in cases:
        html = render_visualizer_template(tid, params=params)
        _assert_kit_v2_compliant(tid, reg, html)


def test_upgraded_5_chem_bio_templates_preserve_legacy_controls_and_add_v2_features() -> None:
    # 1. chem_equilibrium_v1
    eq_html = render_visualizer_template("chem_equilibrium_v1", params={"k": 2.5, "q": 5.0, "delta_h": 45.0})
    for legacy_id in ("eq-q", "eq-qv", "eq-k-show", "eq-dir", "eq-heat", "eq-reset"):
        assert f'id="{legacy_id}"' in eq_html
    assert 'id="eq-inert"' in eq_html
    assert 'value="const_V"' in eq_html
    assert 'value="const_P"' in eq_html

    # 2. chem_redox_stepper_v1
    rx_html = render_visualizer_template("chem_redox_stepper_v1", params={"equation": "Zn + 2HCl = ZnCl2 + H2"})
    for legacy_id in ("rx-check", "rx-reset", "rx-status"):
        assert f'id="{legacy_id}"' in rx_html
    assert 'id="rx-bridge"' in rx_html
    assert 'id="rx-medium"' in rx_html

    # 3. bio_punnett_pedigree_v1
    pun_html = render_visualizer_template("bio_punnett_pedigree_v1", params={"mode": "lethal", "p1": "Aa", "p2": "Aa"})
    for legacy_id in ("pun-mode", "pun-ratio", "cell-00", "cell-01", "cell-10", "cell-11", "pun-reset"):
        assert f'id="{legacy_id}"' in pun_html
    assert 'id="pun-mate"' in pun_html
    assert 'id="pun-epi"' in pun_html

    # 4. bio_photo_resp_v1
    pr_html = render_visualizer_template("bio_photo_resp_v1", params={"light": 85, "resp": 3})
    for legacy_id in ("pr-light", "pr-lv", "pr-gross", "pr-net", "pr-reset"):
        assert f'id="{legacy_id}"' in pr_html
    assert 'id="pr-perturb"' in pr_html
    assert "P_总" not in pr_html

    # 5. bio_action_potential_v1
    ap_html = render_visualizer_template("bio_action_potential_v1", params={"stim": 30})
    for legacy_id in ("ap-stim", "ap-sv", "ap-out", "ap-reset"):
        assert f'id="{legacy_id}"' in ap_html
    assert 'id="ap-na"' in ap_html
    assert 'id="ap-k"' in ap_html
    assert 'id="ap-galv"' in ap_html


def test_subjects_h_chem_bio_visualizer_bindings_all_resolve() -> None:
    atlas_dir = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "subjects"
    checked = 0
    for subj in ("h_chem", "h_bio"):
        units_dir = atlas_dir / subj / "units"
        assert units_dir.is_dir(), f"Missing units dir: {units_dir}"
        for unit_file in sorted(units_dir.glob("u*.json")):
            data = json.loads(unit_file.read_text(encoding="utf-8"))
            for sub_kc in data.get("sub_kcs", []):
                vb = sub_kc.get("visualizer_binding") or {}
                tid = vb.get("template_id")
                if tid:
                    checked += 1
                    assert tid in KIT_V2_TEMPLATE_IDS, (
                        f"{sub_kc.get('sub_kc_id')} references unknown template_id={tid!r}"
                    )
                    assert resolve_visualizer_id(str(vb.get("engine") or "html_kit_v2")) == "html"
    assert checked >= 600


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


@pytest.mark.parametrize(("tid", "reg"), list(HS_CHEM_BIO_16_REGISTERS.items()))
def test_hs_chem_bio_16_templates_malformed_and_out_of_range_params_safe(tid: str, reg: str) -> None:
    bad_payloads: list[dict[str, object]] = [
        {
            "k": float("nan"),
            "q": float("nan"),
            "delta_h": float("inf"),
            "ph": "bad",
            "naoh": "bad",
            "light": "bad",
            "resp": "bad",
            "stim": "bad",
            "na_ext": None,
            "k_ext": True,
            "stage": "bad",
            "cycles": "bad",
            "base_m": float("-inf"),
            "mode": "unknown_mode",
            "div_type": "invalid",
        },
        {
            "k": -5.0,
            "q": -1.0,
            "delta_h": -99999.0,
            "ph": -3.0,
            "naoh": -10.0,
            "light": -20,
            "resp": -5,
            "stim": -10,
            "na_ext": 0,
            "k_ext": 0,
            "stage": -5,
            "cycles": 0,
            "base_m": 1,
        },
        {
            "k": 50000.0,
            "q": 100.0,
            "delta_h": 99999.0,
            "ph": 25.0,
            "naoh": 99.0,
            "light": 500,
            "resp": 999,
            "stim": 200,
            "na_ext": 999,
            "k_ext": 999,
            "stage": 99,
            "cycles": 99,
            "base_m": 9999,
        },
    ]
    for payload in bad_payloads:
        html = render_visualizer_template(tid, params=payload)
        _assert_kit_v2_compliant(tid, reg, html)
        _assert_all_range_inputs_clamped(tid, html)
        assert not re.search(r"(?<![a-zA-Z_])(?:nan|inf)(?![a-zA-Z_])", html, re.IGNORECASE)


def test_bio_cell_division_sync_mitosis_anaphase_js_guard() -> None:
    html = render_visualizer_template("bio_cell_division_sync_v1", params={"div_type": "mitosis", "stage": 7})
    assert "tv==='meiosis'?(idx===4||idx===7):(idx===4||idx===5)" in html
    assert "idx===4||idx===7?'105'" not in html
