"""Permanent CI gate for the 82-template Kit v2 catalog, extra-15 quality, and subject bindings."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from deeptutor.agents.visualize.utils import validate_and_audit_visualization
from deeptutor.learning.atlas.html_templates import (
    G6_12_TEMPLATE_IDS,
    KIT_V2_TEMPLATE_IDS,
    TEMPLATE_BUILDERS,
    U_PROB_G2_TEMPLATE_IDS,
    render_visualizer_template,
)
from deeptutor.learning.atlas.html_templates_extra15 import EXTRA_15_TEMPLATE_IDS
from deeptutor.learning.atlas.kit_v2.registry import WAVE_B_6_TEMPLATE_IDS

EXPECTED_FIRST_64_IDS: tuple[str, ...] = (
    "math_geom_svg_v1",
    "math_numline_abs_v1",
    "math_func_linear_quad_inv_v1",
    "math_angle_parallel_v1",
    "math_cong_transform_v1",
    "math_circle_tangent_v1",
    "math_stat_prob_tree_v1",
    "phys_measure_thermal_lab_v1",
    "phys_optics_wave_bench_v1",
    "phys_mech_fbd_lever_v1",
    "phys_hydro_buoyancy_v1",
    "phys_junior_circuit_em_v1",
    "jchem_micro_balance_v1",
    "jchem_solubility_curve_v1",
    "jchem_gas_apparatus_v1",
    "jchem_acid_base_salt_wheel_v1",
    "jchem_metal_activity_rack_v1",
    "phys_fbd_incline_v1",
    "phys_circuit_ohm_v1",
    "chem_equilibrium_v1",
    "chem_redox_stepper_v1",
    "bio_punnett_pedigree_v1",
    "bio_photo_resp_v1",
    "bio_action_potential_v1",
    "hmath_trig_wave_v1",
    "hmath_exp_log_inv_v1",
    "hmath_conic_ecc_v1",
    "hmath_space_vec_3d_v1",
    "hmath_deriv_param_v1",
    "hmath_normal_hist_v1",
    "phys_conveyor_plank_v1",
    "phys_projectile_circle_v1",
    "phys_collision_mom_energy_v1",
    "phys_mag_boundary_circle_v1",
    "phys_em_rod_coupled_v1",
    "phys_wave_optics_shift_v1",
    "phys_electrostatic_cap_v1",
    "chem_aqueous_delta_ph_v1",
    "chem_electrochem_membrane_v1",
    "chem_vsepr_crystal_cell_v1",
    "chem_gas_apparatus_chain_v1",
    "chem_industrial_flow_ksp_v1",
    "chem_periodic_amphoteric_v1",
    "chem_organic_func_isomer_v1",
    "bio_cell_division_sync_v1",
    "bio_dna_pcr_sim_v1",
    "bio_homeostasis_loop_v1",
    "bio_plasmid_digest_gel_v1",
    "ucalc_eps_delta_v1",
    "ucalc_taylor_approx_v1",
    "ucalc_riemann_rev_3d_v1",
    "ucalc_double_int_polar_v1",
    "ucalc_grad_contour_v1",
    "ucalc_green_gauss_hole_v1",
    "linalg_transform_det_v1",
    "linalg_gauss_rref_stepper_v1",
    "linalg_four_subspaces_v1",
    "linalg_eigen_power_iter_v1",
    "linalg_quad_conic_axes_v1",
    "prob_bayes_rect_v1",
    "prob_dist_family_explorer_v1",
    "prob_2d_slice_marginal_v1",
    "prob_clt_sampling_sim_v1",
    "prob_ci_ht_duality_power_v1",
)

EXPECTED_EXTRA_15_IDS: tuple[str, ...] = (
    "ucalc_deriv_tangent_mvt_v1",
    "ucalc_antideriv_ftc_area_v1",
    "ucalc_ode_slope_field_v1",
    "ucalc_space_surface_quadric_v1",
    "ucalc_multivar_tangent_extrema_v1",
    "ucalc_series_convergence_radius_v1",
    "linalg_det_cofactor_volume_v1",
    "linalg_block_matrix_inverse_v1",
    "linalg_gram_schmidt_proj_v1",
    "phys_j_motion_st_vt_graph_v1",
    "phys_j_energy_work_pulley_v1",
    "phys_j_em_motor_generator_v1",
    "jchem_atom_ion_valence_v1",
    "jchem_combustion_carbon_cycle_v1",
    "jchem_separation_inference_flow_v1",
)

EXPECTED_U_PROB_3_IDS: tuple[str, ...] = (
    "prob_expectation_variance_balance_v1",
    "prob_mle_mom_estimator_v1",
    "prob_anova_regression_ols_v1",
)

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


def _visual_cols(text: str) -> int:
    cols = 0
    for ch in text.strip():
        if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef":
            cols += 2
        else:
            cols += 1
    return cols


def test_kit_v2_79_catalog_order_and_builders() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 106
    assert len(TEMPLATE_BUILDERS) == 106
    assert set(KIT_V2_TEMPLATE_IDS) == set(TEMPLATE_BUILDERS.keys())
    assert KIT_V2_TEMPLATE_IDS[:64] == EXPECTED_FIRST_64_IDS
    assert EXTRA_15_TEMPLATE_IDS == EXPECTED_EXTRA_15_IDS
    assert KIT_V2_TEMPLATE_IDS[64:79] == EXPECTED_EXTRA_15_IDS
    assert U_PROB_G2_TEMPLATE_IDS == EXPECTED_U_PROB_3_IDS
    assert KIT_V2_TEMPLATE_IDS[79:82] == EXPECTED_U_PROB_3_IDS
    assert len(G6_12_TEMPLATE_IDS) == 12
    assert KIT_V2_TEMPLATE_IDS[82:94] == G6_12_TEMPLATE_IDS
    assert len(WAVE_B_6_TEMPLATE_IDS) == 6
    assert KIT_V2_TEMPLATE_IDS[94:100] == WAVE_B_6_TEMPLATE_IDS


@pytest.mark.parametrize("tid", list(EXPECTED_EXTRA_15_IDS))
def test_extra_15_templates_quality_and_controls(tid: str) -> None:
    html = render_visualizer_template(tid, params={})
    assert "<select" not in html, f"{tid} contains forbidden <select>"
    assert "<defs" in html, f"{tid} missing <defs>"
    assert 'data-go="reset"' in html, f"{tid} missing reset button"
    assert "$" not in html, f"{tid} contains raw '$'"
    for tok in FORBIDDEN_LATEX_TOKENS:
        assert tok not in html, f"{tid} contains LaTeX {tok!r}"
    for bad in ("http://", "https://", "cdn.", "eval(", "new Function", "100vh", "#FFDD00", "#ffdd00"):
        assert bad not in html, f"{tid} contains forbidden {bad!r}"

    audit = validate_and_audit_visualization("html", html, attempt=1)
    assert audit.ok is True, f"{tid} audit failed: {audit.hard_errors}"
    assert audit.hard_errors == []
    assert audit.soft_warnings == [], f"{tid} soft_warnings: {audit.soft_warnings}"

    for m in re.finditer(r"<input\b([^>]*)>", html):
        attrs = m.group(1)
        assert "aria-label=" in attrs
        if re.search(r'type\s*=\s*["\']range["\']', attrs, re.IGNORECASE):
            assert "lk-slider" in attrs, f"{tid} unstyled range slider: {m.group(0)}"
        id_m = re.search(r'\bid\s*=\s*["\']([^"\']+)["\']', attrs)
        assert id_m and f'for="{id_m.group(1)}"' in html

    if "lk-seg" in html:
        assert 'role="radiogroup"' in html and "aria-pressed=" in html

    for attrs, body in re.findall(r"<text\b([^>]*)>([\s\S]*?)</text>", html):
        assert not re.search(r'fill\s*=\s*["\'](?:#000(?:000)?|black)["\']', attrs, re.IGNORECASE)
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", body)).strip()
        if plain:
            assert _visual_cols(plain) <= 34, f"{tid} SVG text too wide: {plain!r}"

    no_script = re.sub(r"<script\b[^>]*>[\s\S]*?</script>", "", html, flags=re.IGNORECASE)
    ids = [a or b for a, b in re.findall(r'\bid\s*=\s*(?:"([^"]+)"|\'([^\']+)\')', no_script)]
    assert len(ids) == len(set(ids)), f"{tid} duplicate DOM IDs"
    id_set = set(ids)

    scripts = re.findall(r"<script\b[^>]*>([\s\S]*?)</script>", html, flags=re.IGNORECASE)
    assert scripts
    for script in scripts:
        for ref in re.findall(r"document\.getElementById\(\s*['\"]([^'\"]+)['\"]\s*\)", script):
            assert ref in id_set, f"{tid} missing DOM id {ref!r}"

    node_bin = shutil.which("node")
    if node_bin is not None:
        proc = subprocess.run(
            [
                node_bin,
                "-e",
                "const fs=require('fs'),vm=require('vm');"
                "for(const c of JSON.parse(fs.readFileSync(0,'utf8'))){new vm.Script(c);}",
            ],
            input=json.dumps(scripts),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"{tid} vm.Script failed: {proc.stderr}"


def test_extra_15_bound_zero_orphans_overload_ceilings_and_shard_sizes() -> None:
    subjects_root = (
        Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "subjects"
    )
    subject_dirs = sorted(p for p in subjects_root.iterdir() if p.is_dir())
    index = json.loads((subjects_root.parent / "stem_atlas_index.json").read_text(encoding="utf-8"))
    core = set(index["subjects"])
    assert len(core) == 10
    assert {p.name for p in subject_dirs} == core | {"j_bio", "u_discrete"}

    tpl_counts: Counter[str] = Counter()
    subj_bound_counts: Counter[str] = Counter()

    for subj_dir in subject_dirs:
        sid = subj_dir.name
        unit_files = sorted((subj_dir / "units").glob("u*.json"))
        assert unit_files, f"Missing unit shards in {sid}"
        for uf in unit_files:
            assert uf.stat().st_size < 60 * 1024, (uf, uf.stat().st_size)
            data = json.loads(uf.read_text(encoding="utf-8"))
            for kc in data.get("sub_kcs", []):
                vb = kc.get("visualizer_binding") or {}
                if vb.get("engine") == "html_kit_v2":
                    tid = str(vb.get("template_id") or "")
                    assert tid in TEMPLATE_BUILDERS, (kc.get("sub_kc_id"), tid)
                    tpl_counts[tid] += 1
                    subj_bound_counts[sid] += 1

    # 15/15 extra templates bound by real KCs (0 orphans)
    for tid in EXPECTED_EXTRA_15_IDS:
        assert tpl_counts[tid] > 0, f"Orphan extra-15 template: {tid}"

    # Overload reduction ceilings
    assert tpl_counts["linalg_four_subspaces_v1"] <= 75, tpl_counts["linalg_four_subspaces_v1"]
    assert tpl_counts["phys_measure_thermal_lab_v1"] <= 45, tpl_counts["phys_measure_thermal_lab_v1"]
    assert tpl_counts["phys_junior_circuit_em_v1"] <= 55, tpl_counts["phys_junior_circuit_em_v1"]

    # Binding progress across migrated subjects (u_prob preserves >=289 html_kit_v2 + 86 lucern_geom_v1 = 375)
    assert subj_bound_counts["u_calc"] >= 390, subj_bound_counts["u_calc"]
    assert subj_bound_counts["u_linalg"] >= 350, subj_bound_counts["u_linalg"]
    assert subj_bound_counts["u_prob"] >= 289, subj_bound_counts["u_prob"]
    assert subj_bound_counts["j_phys"] == 380, subj_bound_counts["j_phys"]
    assert subj_bound_counts["j_bio"] == subj_bound_counts["u_discrete"] == 36
    assert subj_bound_counts["j_chem"] == 272, subj_bound_counts["j_chem"]
