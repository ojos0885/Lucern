"""Lazy Kit v2 template registry and runtime parameter merge dispatcher."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
import html as html_lib
import importlib
import json
from typing import Any

from .shell import resolve_visualizer_id

FIRST_64_TEMPLATE_IDS: tuple[str, ...] = (
    # 7 Junior Math
    "math_geom_svg_v1",
    "math_numline_abs_v1",
    "math_func_linear_quad_inv_v1",
    "math_angle_parallel_v1",
    "math_cong_transform_v1",
    "math_circle_tangent_v1",
    "math_stat_prob_tree_v1",
    # 5 Junior Physics
    "phys_measure_thermal_lab_v1",
    "phys_optics_wave_bench_v1",
    "phys_mech_fbd_lever_v1",
    "phys_hydro_buoyancy_v1",
    "phys_junior_circuit_em_v1",
    # 5 Junior Chemistry
    "jchem_micro_balance_v1",
    "jchem_solubility_curve_v1",
    "jchem_gas_apparatus_v1",
    "jchem_acid_base_salt_wheel_v1",
    "jchem_metal_activity_rack_v1",
    # 7 High School STEM (existing)
    "phys_fbd_incline_v1",
    "phys_circuit_ohm_v1",
    "chem_equilibrium_v1",
    "chem_redox_stepper_v1",
    "bio_punnett_pedigree_v1",
    "bio_photo_resp_v1",
    "bio_action_potential_v1",
    # 6 High School Math
    "hmath_trig_wave_v1",
    "hmath_exp_log_inv_v1",
    "hmath_conic_ecc_v1",
    "hmath_space_vec_3d_v1",
    "hmath_deriv_param_v1",
    "hmath_normal_hist_v1",
    # 7 High School Physics
    "phys_conveyor_plank_v1",
    "phys_projectile_circle_v1",
    "phys_collision_mom_energy_v1",
    "phys_mag_boundary_circle_v1",
    "phys_em_rod_coupled_v1",
    "phys_wave_optics_shift_v1",
    "phys_electrostatic_cap_v1",
    # 7 High School Chemistry
    "chem_aqueous_delta_ph_v1",
    "chem_electrochem_membrane_v1",
    "chem_vsepr_crystal_cell_v1",
    "chem_gas_apparatus_chain_v1",
    "chem_industrial_flow_ksp_v1",
    "chem_periodic_amphoteric_v1",
    "chem_organic_func_isomer_v1",
    # 4 High School Biology
    "bio_cell_division_sync_v1",
    "bio_dna_pcr_sim_v1",
    "bio_homeostasis_loop_v1",
    "bio_plasmid_digest_gel_v1",
    # 6 University Calculus
    "ucalc_eps_delta_v1",
    "ucalc_taylor_approx_v1",
    "ucalc_riemann_rev_3d_v1",
    "ucalc_double_int_polar_v1",
    "ucalc_grad_contour_v1",
    "ucalc_green_gauss_hole_v1",
    # 5 University Linear Algebra
    "linalg_transform_det_v1",
    "linalg_gauss_rref_stepper_v1",
    "linalg_four_subspaces_v1",
    "linalg_eigen_power_iter_v1",
    "linalg_quad_conic_axes_v1",
    # 5 University Probability & Statistics
    "prob_bayes_rect_v1",
    "prob_dist_family_explorer_v1",
    "prob_2d_slice_marginal_v1",
    "prob_clt_sampling_sim_v1",
    "prob_ci_ht_duality_power_v1",
)

EXTRA_15_TEMPLATE_IDS: tuple[str, ...] = (
    # 6 University Calculus
    "ucalc_deriv_tangent_mvt_v1",
    "ucalc_antideriv_ftc_area_v1",
    "ucalc_ode_slope_field_v1",
    "ucalc_space_surface_quadric_v1",
    "ucalc_multivar_tangent_extrema_v1",
    "ucalc_series_convergence_radius_v1",
    # 3 University Linear Algebra
    "linalg_det_cofactor_volume_v1",
    "linalg_block_matrix_inverse_v1",
    "linalg_gram_schmidt_proj_v1",
    # 3 Junior Physics
    "phys_j_motion_st_vt_graph_v1",
    "phys_j_energy_work_pulley_v1",
    "phys_j_em_motor_generator_v1",
    # 3 Junior Chemistry
    "jchem_atom_ion_valence_v1",
    "jchem_combustion_carbon_cycle_v1",
    "jchem_separation_inference_flow_v1",
)

U_PROB_G2_TEMPLATE_IDS: tuple[str, ...] = (
    "prob_expectation_variance_balance_v1",
    "prob_mle_mom_estimator_v1",
    "prob_anova_regression_ols_v1",
)

G6_12_TEMPLATE_IDS: tuple[str, ...] = (
    # 2 High School Chemistry (G6)
    "chem_organic_retrosyn_mech_v1",
    "chem_ionic_coexist_mole_v1",
    # 5 High School Physics (G6)
    "phys_connected_pulley_sys_v1",
    "phys_kinematics_chase_vt_v1",
    "phys_thermo_pv_ideal_gas_v1",
    "phys_modern_photoelectric_v1",
    "phys_wheatstone_halfdeflect_v1",
    # 2 Junior Physics (G6)
    "phys_j_vernier_density_v1",
    "phys_j_sound_oscilloscope_v1",
    # 1 Junior Chemistry (G6)
    "jchem_water_electrolysis_lab_v1",
    # 2 High School Biology (G6)
    "bio_membrane_transport_enzyme_v1",
    "bio_population_ecosystem_flow_v1",
)

WAVE_B_6_TEMPLATE_IDS: tuple[str, ...] = (
    "math_solid_net_view_v1",
    "phys_j_thermal_engine_v1",
    "hmath_line_circle_v1",
    "hmath_seq_induction_v1",
    "chem_salt_purify_lab_v1",
    "chem_conc_acid_lab_v1",
)

_CASE_SUBJECTS = {
    "bio_junior_evidence_v1": "j_bio",
    "discrete_cases_v1": "u_discrete",
    "bio_cell_evidence_v1": "h_bio",
}
EXTENSION_TEMPLATE_IDS: tuple[str, ...] = (
    "bio_junior_evidence_v1",
    "discrete_cases_v1",
    "phys_j_power_energy_v1",
    "phys_j_lamp_pair_v1",
    "phys_j_coil_field_v1",
    "bio_cell_evidence_v1",
)

KIT_V2_TEMPLATE_IDS: tuple[str, ...] = (
    *FIRST_64_TEMPLATE_IDS,
    *EXTRA_15_TEMPLATE_IDS,
    *U_PROB_G2_TEMPLATE_IDS,
    *G6_12_TEMPLATE_IDS,
    *WAVE_B_6_TEMPLATE_IDS,
    *EXTENSION_TEMPLATE_IDS,
)

_TEMPLATE_SPECS: dict[str, tuple[str, str]] = {
    # 7 Junior Math
    "math_geom_svg_v1": ("j_math", "_build_math_geom_svg"),
    "math_numline_abs_v1": ("j_math", "_build_math_numline_abs"),
    "math_func_linear_quad_inv_v1": ("j_math", "_build_math_func_linear_quad_inv"),
    "math_angle_parallel_v1": ("j_math", "_build_math_angle_parallel"),
    "math_cong_transform_v1": ("j_math", "_build_math_cong_transform"),
    "math_circle_tangent_v1": ("j_math", "_build_math_circle_tangent"),
    "math_stat_prob_tree_v1": ("j_math", "_build_math_stat_prob_tree"),
    # 5 Junior Physics
    "phys_measure_thermal_lab_v1": ("j_phys", "_build_phys_measure_thermal_lab"),
    "phys_optics_wave_bench_v1": ("j_phys", "_build_phys_optics_wave_bench"),
    "phys_mech_fbd_lever_v1": ("j_phys", "_build_phys_mech_fbd_lever"),
    "phys_hydro_buoyancy_v1": ("j_phys", "_build_phys_hydro_buoyancy"),
    "phys_junior_circuit_em_v1": ("j_phys", "_build_phys_junior_circuit_em"),
    # 5 Junior Chemistry
    "jchem_micro_balance_v1": ("j_chem", "_build_jchem_micro_balance"),
    "jchem_solubility_curve_v1": ("j_chem", "_build_jchem_solubility_curve"),
    "jchem_gas_apparatus_v1": ("j_chem", "_build_jchem_gas_apparatus"),
    "jchem_acid_base_salt_wheel_v1": ("j_chem", "_build_jchem_acid_base_salt_wheel"),
    "jchem_metal_activity_rack_v1": ("j_chem", "_build_jchem_metal_activity_rack"),
    # 7 High School STEM (existing)
    "phys_fbd_incline_v1": ("h_phys_a", "_build_phys_fbd_incline"),
    "phys_circuit_ohm_v1": ("h_phys_a", "_build_phys_circuit_ohm"),
    "chem_equilibrium_v1": ("h_chem_a", "_build_chem_equilibrium"),
    "chem_redox_stepper_v1": ("h_chem_a", "_build_chem_redox_stepper"),
    "bio_punnett_pedigree_v1": ("h_bio", "_build_bio_punnett_pedigree"),
    "bio_photo_resp_v1": ("h_bio", "_build_bio_photo_resp"),
    "bio_action_potential_v1": ("h_bio", "_build_bio_action_potential"),
    # 6 High School Math
    "hmath_trig_wave_v1": ("h_math", "_build_hmath_trig_wave"),
    "hmath_exp_log_inv_v1": ("h_math", "_build_hmath_exp_log_inv"),
    "hmath_conic_ecc_v1": ("h_math", "_build_hmath_conic_ecc"),
    "hmath_space_vec_3d_v1": ("h_math", "_build_hmath_space_vec_3d"),
    "hmath_deriv_param_v1": ("h_math", "_build_hmath_deriv_param"),
    "hmath_normal_hist_v1": ("h_math", "_build_hmath_normal_hist"),
    # 7 High School Physics
    "phys_conveyor_plank_v1": ("h_phys_a", "_build_phys_conveyor_plank"),
    "phys_projectile_circle_v1": ("h_phys_a", "_build_phys_projectile_circle"),
    "phys_collision_mom_energy_v1": ("h_phys_a", "_build_phys_collision_mom_energy"),
    "phys_mag_boundary_circle_v1": ("h_phys_b", "_build_phys_mag_boundary_circle"),
    "phys_em_rod_coupled_v1": ("h_phys_b", "_build_phys_em_rod_coupled"),
    "phys_wave_optics_shift_v1": ("h_phys_b", "_build_phys_wave_optics_shift"),
    "phys_electrostatic_cap_v1": ("h_phys_b", "_build_phys_electrostatic_cap"),
    # 7 High School Chemistry
    "chem_aqueous_delta_ph_v1": ("h_chem_a", "_build_chem_aqueous_delta_ph"),
    "chem_electrochem_membrane_v1": ("h_chem_a", "_build_chem_electrochem_membrane"),
    "chem_vsepr_crystal_cell_v1": ("h_chem_a", "_build_chem_vsepr_crystal_cell"),
    "chem_gas_apparatus_chain_v1": ("h_chem_b", "_build_chem_gas_apparatus_chain"),
    "chem_industrial_flow_ksp_v1": ("h_chem_b", "_build_chem_industrial_flow_ksp"),
    "chem_periodic_amphoteric_v1": ("h_chem_b", "_build_chem_periodic_amphoteric"),
    "chem_organic_func_isomer_v1": ("h_chem_b", "_build_chem_organic_func_isomer"),
    # 4 High School Biology
    "bio_cell_division_sync_v1": ("h_bio", "_build_bio_cell_division_sync"),
    "bio_dna_pcr_sim_v1": ("h_bio", "_build_bio_dna_pcr_sim"),
    "bio_homeostasis_loop_v1": ("h_bio", "_build_bio_homeostasis_loop"),
    "bio_plasmid_digest_gel_v1": ("h_bio", "_build_bio_plasmid_digest_gel"),
    # 6 University Calculus
    "ucalc_eps_delta_v1": ("u_calc_a", "_build_ucalc_eps_delta"),
    "ucalc_taylor_approx_v1": ("u_calc_a", "_build_ucalc_taylor_approx"),
    "ucalc_riemann_rev_3d_v1": ("u_calc_a", "_build_ucalc_riemann_rev_3d"),
    "ucalc_double_int_polar_v1": ("u_calc_a", "_build_ucalc_double_int_polar"),
    "ucalc_grad_contour_v1": ("u_calc_fields", "_build_ucalc_grad_contour"),
    "ucalc_green_gauss_hole_v1": ("u_calc_fields", "_build_ucalc_green_gauss_hole"),
    # 5 University Linear Algebra
    "linalg_transform_det_v1": ("u_linalg", "_build_linalg_transform_det"),
    "linalg_gauss_rref_stepper_v1": ("u_linalg", "_build_linalg_gauss_rref_stepper"),
    "linalg_four_subspaces_v1": ("u_linalg", "_build_linalg_four_subspaces"),
    "linalg_eigen_power_iter_v1": ("u_linalg", "_build_linalg_eigen_power_iter"),
    "linalg_quad_conic_axes_v1": ("u_linalg", "_build_linalg_quad_conic_axes"),
    # 5 University Probability & Statistics
    "prob_bayes_rect_v1": ("u_prob", "_build_prob_bayes_rect"),
    "prob_dist_family_explorer_v1": ("u_prob", "_build_prob_dist_family_explorer"),
    "prob_2d_slice_marginal_v1": ("u_prob", "_build_prob_2d_slice_marginal"),
    "prob_clt_sampling_sim_v1": ("u_prob_inference", "_build_prob_clt_sampling_sim"),
    "prob_ci_ht_duality_power_v1": ("u_prob_inference", "_build_prob_ci_ht_duality_power"),
    # Extra 15: 6 University Calculus
    "ucalc_deriv_tangent_mvt_v1": ("u_calc_b", "_build_ucalc_deriv_tangent_mvt"),
    "ucalc_antideriv_ftc_area_v1": ("u_calc_b", "_build_ucalc_antideriv_ftc_area"),
    "ucalc_ode_slope_field_v1": ("u_calc_b", "_build_ucalc_ode_slope_field"),
    "ucalc_space_surface_quadric_v1": ("u_calc_fields", "_build_ucalc_space_surface_quadric"),
    "ucalc_multivar_tangent_extrema_v1": ("u_calc_fields", "_build_ucalc_multivar_tangent_extrema"),
    "ucalc_series_convergence_radius_v1": ("u_calc_b", "_build_ucalc_series_convergence_radius"),
    # Extra 15: 3 University Linear Algebra
    "linalg_det_cofactor_volume_v1": ("u_linalg", "_build_linalg_det_cofactor_volume"),
    "linalg_block_matrix_inverse_v1": ("u_linalg", "_build_linalg_block_matrix_inverse"),
    "linalg_gram_schmidt_proj_v1": ("u_linalg", "_build_linalg_gram_schmidt_proj"),
    # Extra 15: 3 Junior Physics
    "phys_j_motion_st_vt_graph_v1": ("j_phys", "_build_phys_j_motion_st_vt_graph"),
    "phys_j_energy_work_pulley_v1": ("j_phys", "_build_phys_j_energy_work_pulley"),
    "phys_j_em_motor_generator_v1": ("j_phys", "_build_phys_j_em_motor_generator"),
    # Extra 15: 3 Junior Chemistry
    "jchem_atom_ion_valence_v1": ("j_chem", "_build_jchem_atom_ion_valence"),
    "jchem_combustion_carbon_cycle_v1": ("j_chem", "_build_jchem_combustion_carbon_cycle"),
    "jchem_separation_inference_flow_v1": ("j_chem", "_build_jchem_separation_inference_flow"),
    # Batch G2: 3 University Probability & Statistics
    "prob_expectation_variance_balance_v1": ("u_prob_g2", "build_u_prob_g2_builders"),
    "prob_mle_mom_estimator_v1": ("u_prob_g2", "build_u_prob_g2_builders"),
    "prob_anova_regression_ols_v1": ("u_prob_g2", "build_u_prob_g2_builders"),
    # Batch G6: 12 Split & Biology Templates (82 -> 94)
    "chem_organic_retrosyn_mech_v1": ("h_chem_g6", "build_h_chem_g6_builders"),
    "chem_ionic_coexist_mole_v1": ("h_chem_g6", "build_h_chem_g6_builders"),
    "phys_connected_pulley_sys_v1": ("h_phys_g6", "build_h_phys_g6_builders"),
    "phys_kinematics_chase_vt_v1": ("h_phys_g6", "build_h_phys_g6_builders"),
    "phys_thermo_pv_ideal_gas_v1": ("h_phys_g6", "build_h_phys_g6_builders"),
    "phys_modern_photoelectric_v1": ("h_phys_g6", "build_h_phys_g6_builders"),
    "phys_wheatstone_halfdeflect_v1": ("h_phys_g6", "build_h_phys_g6_builders"),
    "phys_j_vernier_density_v1": ("j_phys_g6", "build_j_phys_g6_builders"),
    "phys_j_sound_oscilloscope_v1": ("j_phys_g6", "build_j_phys_g6_builders"),
    "jchem_water_electrolysis_lab_v1": ("j_chem_g6", "build_j_chem_g6_builders"),
    "bio_membrane_transport_enzyme_v1": ("h_bio_g6", "build_h_bio_g6_builders"),
    "bio_population_ecosystem_flow_v1": ("h_bio_g6", "build_h_bio_g6_builders"),
    # Wave B: 6 Split & Dedicated Templates (94 -> 100)
    "math_solid_net_view_v1": ("j_math", "_build_math_solid_net_view"),
    "phys_j_thermal_engine_v1": ("j_phys", "_build_phys_j_thermal_engine"),
    "hmath_line_circle_v1": ("h_math", "_build_hmath_line_circle"),
    "hmath_seq_induction_v1": ("h_math", "_build_hmath_seq_induction"),
    "chem_salt_purify_lab_v1": ("h_chem_g6", "build_h_chem_g6_builders"),
    "chem_conc_acid_lab_v1": ("h_chem_g6", "build_h_chem_g6_builders"),
    "bio_junior_evidence_v1": ("lesson_board", "build_biology_cases"),
    "discrete_cases_v1": ("lesson_board", "build_discrete_cases"),
    "phys_j_power_energy_v1": ("j_electricity", "build_power_energy"),
    "phys_j_lamp_pair_v1": ("j_electricity", "build_lamp_pair"),
    "phys_j_coil_field_v1": ("j_electricity", "build_coil_field"),
    "bio_cell_evidence_v1": ("cell_evidence", "build_cell_evidence"),
}

_SUBJECT_PKG = "deeptutor.learning.atlas.kit_v2.subjects"


class _LazyTemplateBuilders(Mapping[str, Callable[[dict[str, Any]], str]]):
    """Mapping that lazily imports subject modules only when a template is accessed."""

    def __init__(self) -> None:
        self._cache: dict[str, Callable[[dict[str, Any]], str]] = {}

    def __getitem__(self, key: str) -> Callable[[dict[str, Any]], str]:
        if key in self._cache:
            return self._cache[key]
        spec = _TEMPLATE_SPECS.get(key)
        if spec is None:
            raise KeyError(key)
        mod_name, fn_name = spec
        mod = importlib.import_module(f"{_SUBJECT_PKG}.{mod_name}")
        if fn_name == "build_u_prob_g2_builders":
            from .shell import _doc

            builders = mod.build_u_prob_g2_builders(_doc)
            self._cache.update(builders)
            return self._cache[key]
        if fn_name.startswith("build_") and fn_name.endswith("_g6_builders"):
            builders = getattr(mod, fn_name)()
            self._cache.update(builders)
            return self._cache[key]
        builder = getattr(mod, fn_name)
        self._cache[key] = builder
        return builder

    def __iter__(self) -> Iterator[str]:
        return iter(_TEMPLATE_SPECS)

    def __len__(self) -> int:
        return len(_TEMPLATE_SPECS)

    def __contains__(self, key: object) -> bool:
        return key in _TEMPLATE_SPECS


TEMPLATE_BUILDERS = _LazyTemplateBuilders()


def render_visualizer_template(
    template_id: str,
    params: dict[str, Any] | None = None,
    *,
    kc_id: str | None = None,
    lang: str = "zh",
) -> str:
    """Render an offline deterministic Kit v2 HTML visualization template."""
    tid = str(template_id or "").strip()
    builder = TEMPLATE_BUILDERS.get(tid)
    if builder is None:
        raise KeyError(f"Unknown STEM visualizer template_id: {tid!r}")

    lang_norm = "en" if str(lang or "").strip().lower().startswith("en") else "zh"

    kc_params: Mapping[str, Any] | None = None
    if kc_id and tid in _CASE_SUBJECTS:
        # The concept ID selects the comparison without reading other packs.
        subject, _, lesson = kc_id.partition(".")
        if subject == _CASE_SUBJECTS[tid]:
            kc_params = {"lesson": lesson}
    elif kc_id:
        kc = None
        try:
            from ..loader import get_atlas_registry

            reg = get_atlas_registry()
            kc = reg.get_kc_or_none(kc_id)
            if kc is None:
                kc = reg.get_kc_or_alias(kc_id)
        except Exception:  # noqa: BLE001
            kc = None
        if kc is not None and isinstance(kc.visualizer_binding, Mapping):
            dp = kc.visualizer_binding.get("default_params")
            if isinstance(dp, Mapping):
                kc_params = dp

    raw_params: dict[str, Any] = dict(params or {})
    if "params_json" in raw_params and isinstance(raw_params["params_json"], str):
        try:
            parsed_json = json.loads(raw_params["params_json"])
            if isinstance(parsed_json, dict):
                raw_params.update(parsed_json)
        except Exception:  # noqa: BLE001
            pass

    merged: dict[str, Any]
    try:
        from .param_schemas import PARAM_SCHEMAS, clamp_and_validate_params
    except ImportError:
        merged = dict(kc_params or {})
        merged.update(raw_params)
    else:
        if tid in PARAM_SCHEMAS:
            merged, _ = clamp_and_validate_params(tid, raw_params, kc_params=kc_params)
        else:
            merged = dict(kc_params or {})
            merged.update(raw_params)

    # These examples have authored pairs. Select the entire example in
    # one language so the visible table and the interactive captions agree.
    if tid in EXTENSION_TEMPLATE_IDS:
        merged["_language"] = lang_norm
    html = builder(merged)
    meta_title = merged.get("title_zh") if isinstance(merged.get("title_zh"), str) else None
    meta_sub = merged.get("subtitle_zh") if isinstance(merged.get("subtitle_zh"), str) else None
    if meta_title or meta_sub:
        from .shell import apply_kit_metadata_overrides

        html = apply_kit_metadata_overrides(html, title_zh=meta_title, subtitle_zh=meta_sub)
    if lang_norm == "en" and tid not in EXTENSION_TEMPLATE_IDS:
        html = html.replace('<html lang="zh-CN"', '<html lang="en"', 1)
        try:
            from .i18n_en import localize_kit_html

            html = localize_kit_html(html, tid)
        except ImportError:
            pass
    return html.replace(
        'data-kit-id="kit-v2"', f'data-kit-id="{html_lib.escape(tid, quote=True)}"', 1
    )


def has_geom_scene(scene_id: str) -> bool:
    """Lazily check whether ``scene_id`` exists in the ``lucern.geom.v1`` scene store."""
    sid = str(scene_id or "").strip()
    if not sid:
        return False
    try:
        from .scene_store import get_geom_scene

        return get_geom_scene(sid) is not None
    except (ImportError, KeyError, FileNotFoundError, OSError):
        return False


def render_geom_scene_by_id(
    scene_id: str,
    overrides: Mapping[str, Any] | None = None,
    *,
    kc_id: str | None = None,
    lang: str = "zh",
) -> str:
    """Lazily load ``scene_id`` from ``scene_store`` and render via ``geom_html_host``."""
    sid = str(scene_id or "").strip()
    if not sid:
        raise KeyError("Empty lucern.geom.v1 scene_id")
    from .geom_html_host import render_geom_scene_html
    from .scene_store import get_geom_scene

    scene = get_geom_scene(sid)
    if scene is None:
        raise KeyError(f"Unknown lucern.geom.v1 scene_id: {sid!r}")
    return render_geom_scene_html(scene, overrides=overrides, kc_id=kc_id, lang=lang)


__all__ = [
    "EXTRA_15_TEMPLATE_IDS",
    "FIRST_64_TEMPLATE_IDS",
    "G6_12_TEMPLATE_IDS",
    "KIT_V2_TEMPLATE_IDS",
    "TEMPLATE_BUILDERS",
    "U_PROB_G2_TEMPLATE_IDS",
    "WAVE_B_6_TEMPLATE_IDS",
    "EXTENSION_TEMPLATE_IDS",
    "has_geom_scene",
    "render_geom_scene_by_id",
    "render_visualizer_template",
    "resolve_visualizer_id",
]
