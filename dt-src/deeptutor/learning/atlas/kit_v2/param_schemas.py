"""Pure-stdlib parameter schemas, strict validation, and safe clamping for all 94 Kit v2 templates.

Zero external dependencies (only stdlib ``collections.abc``, ``dataclasses``, ``math``, ``re``,
``typing``). Designed for both build-time Atlas validation (``validate_params_strict``) and
runtime parameter merging + proportional clamping (``clamp_and_validate_params``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
import re
from typing import Any, Literal

_FORBIDDEN_STR_RE = re.compile(
    r"https?://|feturbulence|eval\s*\(|new\s+function|\b(?:nan|inf|infinity)\b",
    re.IGNORECASE,
)
_FORBIDDEN_STR_CHARS: tuple[str, ...] = ("$", "^", "<", ">")
_MISSING = object()
META_OVERRIDE_KEYS: frozenset[str] = frozenset({"title_zh", "subtitle_zh"})
_MAX_META_STR_LEN = 128


def _is_valid_str_param(val: str) -> bool:
    stripped = val.strip()
    if not stripped:
        return False
    if any(ch in stripped for ch in _FORBIDDEN_STR_CHARS):
        return False
    if _FORBIDDEN_STR_RE.search(stripped):
        return False
    return True


@dataclass(frozen=True, slots=True)
class ParamSpec:
    """Declarative parameter specification for a Kit v2 interactive lab template."""

    name: str
    kind: Literal["float", "int", "enum", "bool", "str"]
    default: float | int | str | bool
    min_val: float | int | None = None
    max_val: float | int | None = None
    choices: tuple[str, ...] | tuple[int, ...] = ()
    unit_hint: str = ""
    decorative: bool = False
    aliases: tuple[str, ...] = ()


def _p(
    name: str,
    kind: Literal["float", "int", "enum", "bool", "str"],
    default: float | int | str | bool,
    min_val: float | int | None = None,
    max_val: float | int | None = None,
    *,
    choices: tuple[str, ...] | tuple[int, ...] = (),
    unit_hint: str = "",
    decorative: bool = False,
    aliases: tuple[str, ...] = (),
) -> ParamSpec:
    return ParamSpec(
        name=name,
        kind=kind,
        default=default,
        min_val=min_val,
        max_val=max_val,
        choices=choices,
        unit_hint=unit_hint,
        decorative=decorative,
        aliases=aliases,
    )


def _schema(*specs: ParamSpec) -> dict[str, ParamSpec]:
    return {spec.name: spec for spec in specs}


DECORATIVE_KEYS: dict[str, frozenset[str]] = {}


_CASE_LESSONS = tuple(
    f"u{unit:02}.t{topic:02}.s{step}"
    for unit in range(1, 5)
    for topic in range(1, 4)
    for step in range(1, 4)
)


def _case_schema() -> dict[str, ParamSpec]:
    return _schema(
        _p("lesson", "enum", _CASE_LESSONS[0], choices=_CASE_LESSONS),
        _p("row", "int", 1, 1, 4),
    )


PARAM_SCHEMAS: dict[str, dict[str, ParamSpec]] = {
    # ------------------------------------------------------------------
    # 7 Junior Math (j_math)
    # ------------------------------------------------------------------
    "math_geom_svg_v1": _schema(
        _p(
            "mode", "enum", "projection", choices=("pythagoras", "similarity", "projection", "trig")
        ),
        _p("angle", "int", 45, 25, 65, unit_hint="deg"),
        _p("k", "float", 1.5, 0.5, 2.0),
    ),
    "math_numline_abs_v1": _schema(
        _p("x", "float", 1.0, -8.0, 8.0),
        _p("a", "int", -2, -6, 6),
        _p("b", "int", 3, -6, 6),
        _p("mode", "enum", "abs", choices=("abs", "ineq")),
    ),
    "math_func_linear_quad_inv_v1": _schema(
        _p("fn_type", "enum", "quad", choices=("coord", "linear", "quad", "inv")),
        _p("k", "float", 2.0, -4.0, 4.0),
        _p("b", "float", 1.0, -6.0, 6.0),
    ),
    "math_angle_parallel_v1": _schema(
        _p("angle", "int", 60, 20, 160, unit_hint="deg"),
        _p("mode", "enum", "fz_u", choices=("fz_u", "bend", "bisector")),
    ),
    "math_cong_transform_v1": _schema(
        _p("mode", "enum", "ssa_counter", choices=("ssa_counter", "general_path", "rotation")),
        _p("rot", "int", 60, 0, 90, unit_hint="deg"),
    ),
    "math_circle_tangent_v1": _schema(
        _p("radius", "int", 8, 4, 10),
        _p("d", "float", 6.0, 2.0, 14.0, aliases=("distance",)),
    ),
    "math_stat_prob_tree_v1": _schema(
        _p("with_replacement", "bool", False),
        _p("n", "int", 4, 3, 6),
    ),
    # ------------------------------------------------------------------
    # 5 Junior Physics (j_phys, first 64)
    # ------------------------------------------------------------------
    "phys_measure_thermal_lab_v1": _schema(
        _p(
            "mode",
            "enum",
            "melting_boiling",
            choices=("thermometer", "melting_boiling", "specific_heat"),
        ),
        _p("temp_c", "int", -4, -20, 110, unit_hint="C"),
    ),
    "phys_optics_wave_bench_v1": _schema(
        _p("u", "int", 25, 5, 40, unit_hint="cm"),
        _p("f", "int", 10, 5, 15, unit_hint="cm"),
        _p("cover_half", "bool", False),
    ),
    "phys_mech_fbd_lever_v1": _schema(
        _p("n", "int", 3, 2, 5),
        _p("push", "int", 10, 0, 30, unit_hint="N"),
    ),
    "phys_hydro_buoyancy_v1": _schema(
        _p("rho_obj", "float", 0.8, 0.5, 2.0, unit_hint="g/cm^3"),
        _p("depth_cm", "int", 20, 5, 30, unit_hint="cm"),
    ),
    "phys_junior_circuit_em_v1": _schema(
        _p("r_rh", "int", 10, 0, 20, unit_hint="ohm"),
        _p("fault", "enum", "normal", choices=("normal", "open_r0", "short_r0")),
    ),
    # ------------------------------------------------------------------
    # 5 Junior Chemistry (j_chem, first 64)
    # ------------------------------------------------------------------
    "jchem_micro_balance_v1": _schema(
        _p("reaction_id", "enum", "h2_o2", choices=("h2_o2", "ch4_o2", "kmno4")),
        _p("c1", "int", 2, 1, 6),
        _p("c2", "int", 1, 1, 6),
        _p("c3", "int", 2, 1, 6),
    ),
    "jchem_solubility_curve_v1": _schema(
        _p("solute", "enum", "KNO3", choices=("KNO3", "NaCl", "Ca(OH)2")),
        _p("temp_c", "int", 40, 0, 80, unit_hint="C"),
        _p("solute_g", "float", 50.0, 5.0, 120.0, unit_hint="g"),
    ),
    "jchem_gas_apparatus_v1": _schema(
        _p("target_gas", "enum", "CO2", choices=("O2", "CO2", "H2", "NH3")),
        _p("ub_in", "enum", "long_in", choices=("long_in", "short_in", "water_short_in")),
    ),
    "jchem_acid_base_salt_wheel_v1": _schema(
        _p(
            "pair",
            "enum",
            "CuSO4+NaOH",
            choices=("CuSO4+NaOH", "FeCl3+NaOH", "BaCl2+H2SO4", "KNO3+NaCl"),
        ),
        _p("drop_vol_ml", "int", 10, 0, 30, unit_hint="mL"),
    ),
    "jchem_metal_activity_rack_v1": _schema(
        _p("added_metal", "enum", "Zn", choices=("Zn", "Fe")),
        _p("added_mass_step", "int", 3, 1, 5),
    ),
    # ------------------------------------------------------------------
    # 7 High School STEM (existing flagship)
    # ------------------------------------------------------------------
    "phys_fbd_incline_v1": _schema(
        _p("theta", "int", 30, 10, 60, unit_hint="deg"),
        _p("mu", "float", 0.20, 0.0, 0.60),
        _p("alpha", "int", 0, -20, 60, unit_hint="deg"),
        _p("mode", "enum", "incline", choices=("incline", "triangle")),
    ),
    "phys_circuit_ohm_v1": _schema(
        _p("study", "enum", "dc", choices=("dc", "ac", "gauge")),
        _p("ac_load", "enum", "sine", choices=("sine", "half", "open")),
        _p("gauge_kind", "enum", "20", choices=("10", "20", "50", "screw")),
        _p("emf", "float", 12.0, 1.0, 50.0, unit_hint="V"),
        _p("r_int", "float", 1.0, 0.1, 10.0, unit_hint="ohm"),
        _p("r1", "float", 6.0, 1.0, 12.0, unit_hint="ohm"),
        _p("r2", "float", 3.0, 1.0, 12.0, unit_hint="ohm"),
        _p("meter_mode", "enum", "ideal", choices=("ideal", "outer", "inner", "er_out", "er_in")),
    ),
    "chem_equilibrium_v1": _schema(
        _p("k", "float", 4.0, 0.1, 1000.0),
        _p("q", "float", 1.0, 0.1, 10.0),
        _p("delta_h", "float", -92.0, -5000.0, 5000.0, unit_hint="kJ/mol"),
        _p("inert", "enum", "none", choices=("none", "const_V", "const_P")),
    ),
    "chem_redox_stepper_v1": _schema(
        _p("equation", "str", "2FeCl3 + Cu = 2FeCl2 + CuCl2"),
        _p("bridge", "enum", "double", choices=("double", "single", "disprop")),
        _p("medium", "enum", "neutral", choices=("neutral", "acid", "base")),
    ),
    "bio_punnett_pedigree_v1": _schema(
        _p("mode", "enum", "monohybrid", choices=("mono", "lethal", "xlinked", "monohybrid")),
        _p("p1", "str", "Aa"),
        _p("p2", "str", "Aa"),
        _p("mate", "enum", "self", choices=("self", "random")),
        _p("epi", "enum", "none", choices=("none", "9331", "97", "1231", "151")),
    ),
    "bio_photo_resp_v1": _schema(
        _p("light", "int", 60, 0, 100),
        _p("resp", "int", 4, 0, 50),
        _p(
            "perturb",
            "enum",
            "normal",
            choices=("normal", "mg_def", "co2_up", "light_off", "co2_off"),
        ),
    ),
    "bio_action_potential_v1": _schema(
        _p("stim", "int", 55, 10, 90, unit_hint="mV"),
        _p("na_ext", "int", 140, 60, 200, unit_hint="mM"),
        _p("k_ext", "int", 4, 2, 12, unit_hint="mM"),
        _p("galv_pos", "enum", "axon_mid", choices=("axon_mid", "axon_off", "syn_pre", "syn_post")),
    ),
    # ------------------------------------------------------------------
    # 6 High School Math (h_math)
    # ------------------------------------------------------------------
    "hmath_trig_wave_v1": _schema(
        _p("A", "float", 2.0, 0.5, 3.0),
        _p("omega", "float", 2.0, 0.5, 4.0),
        _p("phi", "float", 1.05, -3.14, 3.14, unit_hint="rad"),
        _p("path", "enum", "shift_first", choices=("shift_first", "scale_first")),
    ),
    "hmath_exp_log_inv_v1": _schema(
        _p("a", "float", 2.0, 0.2, 4.0),
        _p("show_diag", "bool", True),
        _p("show_pow", "bool", False),
        _p("x_max", "int", 6, 4, 20),
    ),
    "hmath_conic_ecc_v1": _schema(
        _p("e", "float", 0.7, 0.2, 2.2),
        _p("k", "float", 0.8, -2.0, 2.0),
        _p("m", "float", 0.4, -2.0, 2.0),
    ),
    "hmath_space_vec_3d_v1": _schema(
        _p("yaw", "int", 35, -180, 180, unit_hint="deg"),
        _p("pitch", "int", 25, -80, 80, unit_hint="deg"),
        _p("line_ang", "int", 30, 10, 80, unit_hint="deg"),
        _p("flip_n", "bool", False),
    ),
    "hmath_deriv_param_v1": _schema(
        _p("a", "float", 0.5, -1.0, 3.0),
        _p("x0", "float", 1.5, 0.3, 3.0),
        _p("mode", "enum", "param", choices=("param", "tangent", "cubic")),
    ),
    "hmath_normal_hist_v1": _schema(
        _p("mode", "enum", "hist", choices=("hist", "normal")),
        _p("mu", "float", 0.0, -2.0, 2.0),
        _p("sigma", "float", 1.0, 0.5, 2.0),
        _p("p_pct", "int", 50, 20, 90, unit_hint="%"),
        _p("k_sigma", "int", 1, 1, 3),
    ),
    # ------------------------------------------------------------------
    # 7 High School Physics (h_phys)
    # ------------------------------------------------------------------
    "phys_conveyor_plank_v1": _schema(
        _p("v0", "float", 0.0, 0.0, 10.0, unit_hint="m/s"),
        _p("vb", "float", 6.0, 2.0, 10.0, unit_hint="m/s"),
        _p("mu", "float", 0.2, 0.1, 0.5),
        _p("L", "float", 10.0, 2.0, 15.0, unit_hint="m"),
    ),
    "phys_projectile_circle_v1": _schema(
        _p("mode", "enum", "proj", choices=("proj", "rope", "rod", "orbit")),
        _p("v0", "float", 8.0, 2.0, 16.0, unit_hint="m/s"),
        _p("h_or_r", "float", 2.0, 1.0, 5.0, unit_hint="m"),
    ),
    "phys_collision_mom_energy_v1": _schema(
        _p("m1", "float", 4.0, 1.0, 8.0, unit_hint="kg"),
        _p("m2", "float", 2.0, 1.0, 8.0, unit_hint="kg"),
        _p("v1", "float", 6.0, 1.0, 8.0, unit_hint="m/s"),
        _p("v2", "float", 0.0, -6.0, 4.0, unit_hint="m/s"),
        _p("e", "float", 1.0, 0.0, 1.0),
    ),
    "phys_mag_boundary_circle_v1": _schema(
        _p("bound", "enum", "single", choices=("single", "parallel", "circle")),
        _p("mode", "enum", "scale", choices=("scale", "rotate")),
        _p("v_scale", "int", 70, 30, 120),
        _p("alpha", "int", 45, 15, 75, unit_hint="deg"),
    ),
    "phys_em_rod_coupled_v1": _schema(
        _p("mode", "enum", "pull", choices=("pull", "coast", "cap", "double")),
        _p("B", "float", 1.0, 0.5, 2.0, unit_hint="T"),
        _p("R", "float", 2.0, 1.0, 10.0, unit_hint="ohm"),
        _p("F", "float", 4.0, 2.0, 12.0, unit_hint="N"),
    ),
    "phys_wave_optics_shift_v1": _schema(
        _p("tab", "enum", "wave", choices=("wave", "optics", "thermo")),
        _p("dir", "enum", "right", choices=("right", "left")),
        _p("dt", "float", 0.25, 0.0, 1.5, unit_hint="s"),
        _p("inc_deg", "int", 40, 15, 75, unit_hint="deg"),
        _p("n_idx", "float", 1.5, 1.2, 2.0),
    ),
    "phys_electrostatic_cap_v1": _schema(
        _p("mode", "enum", "cap", choices=("cap", "field")),
        _p("conn", "enum", "Q_const", choices=("Q_const", "U_const")),
        _p("d_mm", "int", 4, 2, 10, unit_hint="mm"),
        _p("eps_r", "int", 1, 1, 5),
        _p("q_sign", "int", -1, -10, 10),
    ),
    # ------------------------------------------------------------------
    # 7 High School Chemistry (h_chem)
    # ------------------------------------------------------------------
    "chem_aqueous_delta_ph_v1": _schema(
        _p("acid", "enum", "H2CO3", choices=("CH3COOH", "H2C2O4", "H2CO3")),
        _p("ph", "float", 7.0, 0.0, 14.0),
    ),
    "chem_electrochem_membrane_v1": _schema(
        _p(
            "mode",
            "enum",
            "salt_bridge",
            choices=("salt_bridge", "fuel_cell", "chlor_alkali", "bipolar"),
        ),
        _p("medium", "enum", "base", choices=("acid", "base")),
    ),
    "chem_vsepr_crystal_cell_v1": _schema(
        _p("tab", "enum", "vsepr", choices=("vsepr", "crystal")),
        _p("mol", "enum", "NH3", choices=("CH4", "NH3", "H2O", "BF3", "SO2", "CO2")),
        _p("cell", "enum", "NaCl", choices=("NaCl", "CsCl", "CaF2", "diamond", "dry_ice", "hex")),
    ),
    "chem_gas_apparatus_chain_v1": _schema(
        _p("gas", "enum", "Cl2", choices=("Cl2", "NH3", "SO2", "NO", "C2H4", "CO2")),
        _p("order", "enum", "purify_first", choices=("purify_first", "dry_first")),
        _p("tube", "enum", "long_in", choices=("long_in", "short_in")),
        _p("dryer", "enum", "H2SO4", choices=("H2SO4", "CaCl2", "soda_lime")),
        _p("tail", "enum", "funnel", choices=("funnel", "direct")),
    ),
    "chem_industrial_flow_ksp_v1": _schema(
        _p("ph", "float", 3.6, 1.0, 9.0),
        _p("oxidize_fe2", "bool", True),
    ),
    "chem_periodic_amphoteric_v1": _schema(
        _p("tab", "enum", "radius_i1", choices=("radius_i1", "amphoteric_al")),
        _p("species", "enum", "Na+", choices=("O2-", "F-", "Na+", "Mg2+", "Al3+")),
        _p("naoh", "float", 2.0, 0.0, 5.0),
    ),
    "chem_organic_func_isomer_v1": _schema(
        _p("mode", "enum", "func_stoich", choices=("func_stoich", "isomer_nmr", "retrosynth")),
        _p(
            "preset",
            "enum",
            "phenol_ester",
            choices=("phenol_ester", "lipid", "aspirin", "cinnamaldehyde"),
        ),
    ),
    # ------------------------------------------------------------------
    # 4 High School Biology (h_bio)
    # ------------------------------------------------------------------
    "bio_cell_division_sync_v1": _schema(
        _p("div_type", "enum", "meiosis", choices=("meiosis", "mitosis")),
        _p("stage", "int", 4, 0, 8),
    ),
    "bio_dna_pcr_sim_v1": _schema(
        _p("mode", "enum", "pcr", choices=("dna_rep", "pcr")),
        _p("cycles", "int", 3, 1, 5),
        _p("base_m", "int", 100, 50, 300),
    ),
    "bio_homeostasis_loop_v1": _schema(
        _p("tab", "enum", "thyroid", choices=("thyroid", "glucose", "water_salt")),
        _p(
            "perturb",
            "enum",
            "normal",
            choices=("normal", "no_pituitary", "no_iodine", "excess_th", "high_sugar", "dehydrate"),
        ),
    ),
    "bio_plasmid_digest_gel_v1": _schema(
        _p(
            "enzymes",
            "enum",
            "EcoRI+BamHI",
            choices=("EcoRI+BamHI", "EcoRI+HindIII", "BamHI+SmaI", "EcoRI_single"),
        ),
    ),
    # ------------------------------------------------------------------
    # 6 University Calculus (u_calc, first 64)
    # ------------------------------------------------------------------
    "ucalc_eps_delta_v1": _schema(
        _p("fn_mode", "enum", "removable", choices=("linear", "removable", "jump")),
        _p("eps", "float", 0.35, 0.05, 1.00),
        _p("delta", "float", 0.25, 0.02, 0.80),
    ),
    "ucalc_taylor_approx_v1": _schema(
        _p("fn", "enum", "sin", choices=("sin", "cos", "exp", "ln1p")),
        _p("order", "int", 3, 1, 7),
        _p("x0", "float", 0.80, -2.20, 2.20),
        _p("zoom_cancel", "bool", False),
    ),
    "ucalc_riemann_rev_3d_v1": _schema(
        _p("mode", "enum", "riemann", choices=("riemann", "washer", "shell")),
        _p("n", "int", 8, 4, 64),
        _p("rule", "enum", "mid", choices=("left", "mid", "right")),
        _p("axis_c", "float", 0.0, -1.0, 2.0),
    ),
    "ucalc_double_int_polar_v1": _schema(
        _p(
            "region",
            "enum",
            "ecc_circle",
            choices=("triangle", "parabola", "ecc_circle", "annulus"),
        ),
        _p("scan", "enum", "polar", choices=("x_type", "y_type", "polar")),
        _p("pos", "float", 0.5, 0.0, 1.0),
    ),
    "ucalc_grad_contour_v1": _schema(
        _p("surface", "enum", "paraboloid", choices=("paraboloid", "saddle", "tangent_circle")),
        _p("x0", "float", 0.8, -1.5, 1.5),
        _p("y0", "float", 0.6, -1.5, 1.5),
        _p("alpha", "int", 35, 0, 360, unit_hint="deg"),
        _p("unnormalized", "bool", False),
    ),
    "ucalc_green_gauss_hole_v1": _schema(
        _p(
            "scene",
            "enum",
            "origin_hole",
            choices=("simply_conn", "gap_close", "origin_hole", "gauss_cap"),
        ),
        _p("eps", "float", 0.35, 0.15, 0.80),
        _p("show_cuts", "bool", True),
    ),
    # ------------------------------------------------------------------
    # 5 University Linear Algebra (u_linalg, first 64)
    # ------------------------------------------------------------------
    "linalg_transform_det_v1": _schema(
        _p("mode", "enum", "2d_det", choices=("2d_det", "3d_cube", "ab_ba", "svd")),
        _p("a", "float", 1.5, -2.5, 2.5),
        _p("b", "float", 0.5, -2.5, 2.5),
        _p("c", "float", 0.0, -2.5, 2.5),
        _p("d", "float", 1.2, -2.5, 2.5),
    ),
    "linalg_gauss_rref_stepper_v1": _schema(
        _p("mode", "enum", "solve_ab", choices=("solve_ab", "inv_ae")),
        _p("step", "int", 2, 0, 5),
    ),
    "linalg_four_subspaces_v1": _schema(
        _p("view", "enum", "strang", choices=("strang", "span_3d")),
        _p("m", "int", 3, 2, 4),
        _p("n", "int", 3, 2, 4),
        _p("r", "int", 2, 1, 4),
    ),
    "linalg_eigen_power_iter_v1": _schema(
        _p(
            "preset",
            "enum",
            "sym_ortho",
            choices=("sym_ortho", "oblique", "shear_defective", "complex_rot"),
        ),
        _p("angle", "int", 45, 0, 360, unit_hint="deg"),
        _p("k_iter", "int", 1, 1, 8),
    ),
    "linalg_quad_conic_axes_v1": _schema(
        _p("a11", "float", 2.0, -3.0, 3.0),
        _p("a12", "float", 1.0, -2.5, 2.5),
        _p("a22", "float", 2.0, -3.0, 3.0),
        _p("tx_mode", "enum", "ortho", choices=("ortho", "congruence")),
    ),
    # ------------------------------------------------------------------
    # 5 University Probability & Statistics (u_prob, first 64)
    # ------------------------------------------------------------------
    "prob_bayes_rect_v1": _schema(
        _p(
            "preset",
            "enum",
            "rare_disease",
            choices=("rare_disease", "machine_defect", "spam_filter"),
        ),
        _p("prior", "float", 1.0, 0.1, 50.0, unit_hint="%"),
        _p("tpr", "float", 99.0, 50.0, 99.9, unit_hint="%"),
        _p("fpr", "float", 5.0, 0.1, 30.0, unit_hint="%"),
    ),
    "prob_dist_family_explorer_v1": _schema(
        _p("dist", "enum", "norm", choices=("binom", "pois", "exp", "norm", "chi2", "t", "f")),
        _p("p1", "float", 0.0, -3.0, 20.0),
        _p("p2", "float", 1.0, 0.1, 20.0),
        _p("tail", "enum", "right", choices=("left", "two", "right")),
        _p("alpha", "float", 0.05, 0.01, 0.25),
    ),
    "prob_2d_slice_marginal_v1": _schema(
        _p("mode", "enum", "triangle", choices=("triangle", "trapezoid", "rect_indep", "conv_sum")),
        _p("axis", "enum", "fx", choices=("fx", "fy")),
        _p("pos", "float", 0.50, 0.05, 1.95),
    ),
    "prob_clt_sampling_sim_v1": _schema(
        _p("pop", "enum", "exp_skew", choices=("exp_skew", "uniform", "bimodal", "bernoulli")),
        _p("n", "int", 10, 1, 50),
        _p("seed", "int", 7, 1, 99),
        _p("show_theory", "bool", True),
    ),
    "prob_ci_ht_duality_power_v1": _schema(
        _p("tab", "enum", "ci", choices=("ci", "ht")),
        _p("conf", "int", 95, 90, 99, choices=(90, 95, 99), unit_hint="%"),
        _p("n", "int", 25, 10, 100),
        _p("alpha", "float", 0.05, 0.01, 0.20),
        _p("delta", "float", 0.8, 0.2, 2.0),
        _p("seed", "int", 11, 1, 99),
    ),
    # ------------------------------------------------------------------
    # 15 Extra Templates (6 u_calc + 3 u_linalg + 3 j_phys + 3 j_chem)
    # ------------------------------------------------------------------
    "ucalc_deriv_tangent_mvt_v1": _schema(
        _p("mode", "enum", "lagrange", choices=("deriv", "rolle", "lagrange", "cauchy")),
        _p("a", "float", -1.0, -1.6, 0.2),
        _p("b", "float", 1.8, 0.5, 2.4),
        _p("x0", "float", 0.5, -1.2, 2.0),
        _p("h", "float", 0.9, 0.15, 1.8),
    ),
    "ucalc_antideriv_ftc_area_v1": _schema(
        _p("mode", "enum", "ftc", choices=("family", "ftc", "subst")),
        _p("x", "float", 1.6, 0.2, 2.8),
        _p("c", "float", 0.0, -1.0, 1.4),
        _p("dx", "float", 0.25, 0.10, 0.55),
    ),
    "ucalc_ode_slope_field_v1": _schema(
        _p("mode", "enum", "logistic", choices=("separable", "linear", "logistic", "damped")),
        _p("y0", "float", 0.5, -1.5, 2.5),
        _p("k", "float", 1.0, 0.4, 2.0),
        _p("zeta", "float", 0.35, 0.1, 1.2),
    ),
    "ucalc_space_surface_quadric_v1": _schema(
        _p("surface", "enum", "saddle", choices=("ellipsoid", "hyper1", "hyper2", "saddle")),
        _p("alpha", "int", 35, 10, 80, unit_hint="deg"),
        _p("beta", "int", 28, 10, 60, unit_hint="deg"),
        _p("z0", "float", 0.4, -1.2, 1.2),
    ),
    "ucalc_multivar_tangent_extrema_v1": _schema(
        _p("mode", "enum", "lagrange", choices=("tangent", "extrema", "lagrange")),
        _p("x0", "float", 0.9, -1.6, 1.6),
        _p("y0", "float", 0.7, -1.6, 1.6),
        _p("r", "float", 1.2, 0.6, 1.8),
    ),
    "ucalc_series_convergence_radius_v1": _schema(
        _p("mode", "enum", "power", choices=("p_series", "alternating", "power")),
        _p("n", "int", 10, 2, 24),
        _p("p", "float", 1.2, 0.5, 2.5),
        _p("x", "float", 0.7, -1.3, 1.3),
    ),
    "linalg_det_cofactor_volume_v1": _schema(
        _p("mode", "enum", "shear", choices=("volume", "shear", "cofactor")),
        _p("k", "float", 1.2, -2.0, 2.0),
        _p("c", "float", 1.0, 0.2, 2.0),
        _p("row", "int", 1, 1, 3),
    ),
    "linalg_block_matrix_inverse_v1": _schema(
        _p("mode", "enum", "anti_inv", choices=("mul", "diag_inv", "anti_inv", "adj")),
        _p("step", "int", 2, 1, 4),
    ),
    "linalg_gram_schmidt_proj_v1": _schema(
        _p("mode", "enum", "gs", choices=("gs", "lstsq")),
        _p("theta", "int", 52, 20, 150, unit_hint="deg"),
        _p("step", "int", 3, 1, 3),
        _p("by", "float", 1.2, -1.2, 2.0),
    ),
    "phys_j_motion_st_vt_graph_v1": _schema(
        _p("mode", "enum", "accel", choices=("uniform", "accel", "chase")),
        _p("t", "float", 3.6, 0.5, 6.0, unit_hint="s"),
        _p("v0", "float", 2.0, 1.0, 6.0, unit_hint="m/s"),
        _p("dv", "float", 1.5, -1.5, 3.0, unit_hint="m/s"),
    ),
    "phys_j_energy_work_pulley_v1": _schema(
        _p("mode", "enum", "pulley", choices=("pulley", "incline", "pendulum")),
        _p("n", "int", 3, 2, 4),
        _p("g_obj", "int", 60, 20, 120, unit_hint="N"),
        _p("g_pul", "int", 15, 5, 30, unit_hint="N"),
        _p("h", "float", 2.5, 0.5, 4.5, unit_hint="m"),
    ),
    "phys_j_em_motor_generator_v1": _schema(
        _p("mode", "enum", "motor", choices=("motor", "generator", "joule")),
        _p("theta", "int", 45, 0, 360, unit_hint="deg"),
        _p("rev", "int", 0, 0, 1),
        _p("r_ohm", "int", 6, 2, 12, unit_hint="ohm"),
    ),
    "jchem_atom_ion_valence_v1": _schema(
        _p("mode", "enum", "atom", choices=("atom", "ion", "cross")),
        _p("z", "int", 11, 1, 20),
        _p("pair", "int", 1, 1, 4),
    ),
    "jchem_combustion_carbon_cycle_v1": _schema(
        _p("mode", "enum", "fire", choices=("fire", "carbon", "o2")),
        _p("temp", "int", 80, 20, 300, unit_hint="C"),
        _p("o2", "int", 21, 0, 25, unit_hint="%"),
        _p("fuel", "int", 1, 0, 1),
    ),
    "jchem_separation_inference_flow_v1": _schema(
        _p("mode", "enum", "purify", choices=("filter", "purify", "infer")),
        _p("step", "int", 2, 1, 4),
        _p("reagent", "int", 1, 1, 3),
    ),
    # ------------------------------------------------------------------
    # 3 Batch G2 u_prob Labs (u_prob_g2)
    # ------------------------------------------------------------------
    "prob_expectation_variance_balance_v1": _schema(
        _p(
            "mode",
            "enum",
            "discrete_balance",
            choices=("discrete_balance", "variance_inertia", "chebyshev", "covariance", "moments"),
        ),
        _p(
            "preset",
            "enum",
            "symmetric",
            choices=(
                "symmetric",
                "skew_right",
                "cauchy_diverge",
                "quadratic_uncorr",
                "portfolio_hedge",
            ),
        ),
        _p("mu", "float", 0.0, -3.0, 3.0),
        _p("sigma", "float", 1.0, 0.4, 2.5),
        _p("k_sigma", "float", 2.0, 1.0, 3.5),
        _p("rho", "float", 0.60, -0.95, 0.95),
        _p("skew", "float", 0.0, -1.0, 1.0),
    ),
    "prob_mle_mom_estimator_v1": _schema(
        _p(
            "mode",
            "enum",
            "mle_curve",
            choices=("mle_curve", "mom_vs_mle", "criteria_target", "consistency"),
        ),
        _p(
            "dist",
            "enum",
            "normal",
            choices=("bernoulli", "poisson", "normal", "exponential", "uniform"),
        ),
        _p("theta_true", "float", 2.0, 0.2, 5.0),
        _p("theta_try", "float", 1.5, 0.2, 5.0),
        _p("n_sample", "int", 20, 5, 100),
        _p("bias", "enum", "unbiased", choices=("unbiased", "biased")),
    ),
    "prob_anova_regression_ols_v1": _schema(
        _p(
            "mode",
            "enum",
            "ols_residuals",
            choices=("ols_residuals", "r2_decomp", "leverage", "anova_1way"),
        ),
        _p(
            "preset",
            "enum",
            "linear_clean",
            choices=(
                "linear_clean",
                "noisy",
                "nonlinear_trap",
                "outlier_leverage",
                "anova_equal_means",
            ),
        ),
        _p("slope", "float", 0.8, -2.0, 2.0),
        _p("intercept", "float", 0.5, -2.0, 2.0),
        _p("noise", "float", 0.5, 0.1, 2.0),
        _p("group_gap", "float", 1.2, 0.0, 3.0),
        _p("outlier_y", "float", 0.0, -3.0, 3.0),
        _p("alpha_pct", "int", 5, 1, 10, unit_hint="%"),
    ),
    # ------------------------------------------------------------------
    # 12 Batch G6 Split & Biology Templates (82 -> 94)
    # ------------------------------------------------------------------
    "chem_organic_retrosyn_mech_v1": _schema(
        _p("mode", "enum", "sn2_sn1", choices=("sn2_sn1", "elim_add", "ester_retro")),
        _p("step", "int", 1, 1, 4),
        _p("temp", "int", 60, 20, 180, unit_hint="C"),
    ),
    "chem_ionic_coexist_mole_v1": _schema(
        _p("mode", "enum", "coexist", choices=("coexist", "na_stp")),
        _p("ph_env", "enum", "acid", choices=("acid", "neutral", "alkali", "fe3_oxid")),
        _p("n_mol", "float", 1.0, 0.5, 4.0, unit_hint="mol"),
        _p("temp_cond", "enum", "stp", choices=("stp", "non_stp", "liquid")),
    ),
    "phys_connected_pulley_sys_v1": _schema(
        _p("mode", "enum", "atwood", choices=("atwood", "incline_pulley", "stacked")),
        _p("m1", "float", 3.0, 1.0, 10.0, unit_hint="kg"),
        _p("m2", "float", 5.0, 1.0, 10.0, unit_hint="kg"),
        _p("mu", "float", 0.20, 0.0, 0.60),
        _p("theta", "int", 30, 15, 60, unit_hint="deg"),
    ),
    "phys_kinematics_chase_vt_v1": _schema(
        _p("mode", "enum", "chase_const", choices=("chase_const", "chase_accel", "brake_trap")),
        _p("v0", "float", 12.0, 4.0, 20.0, unit_hint="m/s"),
        _p("a", "float", 2.0, 1.0, 6.0, unit_hint="m/s2"),
        _p("d0", "float", 24.0, 10.0, 60.0, unit_hint="m"),
    ),
    "phys_thermo_pv_ideal_gas_v1": _schema(
        _p(
            "process",
            "enum",
            "isotherm",
            choices=("isotherm", "isobar", "isochore", "adiabatic", "carnot"),
        ),
        _p("t_k", "int", 300, 200, 600, unit_hint="K"),
        _p("v_ratio", "float", 2.0, 0.5, 3.0),
    ),
    "phys_modern_photoelectric_v1": _schema(
        _p("mode", "enum", "photoelectric", choices=("photoelectric", "bohr", "decay")),
        _p("freq", "float", 7.5, 3.0, 12.0),
        _p("metal", "enum", "Na", choices=("Cs", "Na", "Zn", "Pt")),
        _p("n_upper", "int", 4, 2, 6),
    ),
    "phys_wheatstone_halfdeflect_v1": _schema(
        _p(
            "mode",
            "enum",
            "half_deflect",
            choices=(
                "half_deflect",
                "wheatstone",
                "ohmmeter",
                "range_v",
                "range_a",
                "va_outer",
                "va_inner",
                "va_divider",
                "emf_ideal",
                "emf_source",
                "emf_load",
            ),
        ),
        _p("r_var", "float", 100.0, 10.0, 200.0, unit_hint="ohm"),
        _p("r_x", "float", 100.0, 10.0, 200.0, unit_hint="ohm"),
        _p("e_volt", "float", 3.0, 1.5, 6.0, unit_hint="V"),
    ),
    "phys_j_vernier_density_v1": _schema(
        _p("mode", "enum", "density_cyl", choices=("density_cyl", "balance_rider", "ruler_est")),
        _p("mass_g", "float", 54.0, 10.0, 120.0, unit_hint="g"),
        _p("v1_ml", "int", 30, 20, 50, unit_hint="mL"),
        _p("v2_ml", "int", 50, 30, 95, unit_hint="mL"),
    ),
    "phys_j_sound_oscilloscope_v1": _schema(
        _p(
            "mode",
            "enum",
            "wave_3factors",
            choices=("wave_3factors", "timbre_harmonic", "echo_sonar"),
        ),
        _p("amp", "float", 1.5, 0.5, 3.0),
        _p("freq", "int", 400, 100, 1000, unit_hint="Hz"),
        _p("timbre", "enum", "tuning_fork", choices=("tuning_fork", "flute", "violin")),
        _p("dist_m", "int", 340, 17, 680, unit_hint="m"),
    ),
    "jchem_water_electrolysis_lab_v1": _schema(
        _p("mode", "enum", "electrolysis", choices=("electrolysis", "purify", "hard_soft")),
        _p("charge_q", "int", 3, 1, 6),
        _p("stage", "int", 2, 1, 4),
    ),
    "bio_membrane_transport_enzyme_v1": _schema(
        _p("mode", "enum", "transport", choices=("transport", "enzyme_curve", "inhibition")),
        _p("conc", "int", 50, 10, 100),
        _p("temp_c", "int", 37, 0, 80, unit_hint="C"),
        _p("ph", "float", 7.0, 1.0, 11.0),
        _p("atp_on", "bool", True),
    ),
    "bio_population_ecosystem_flow_v1": _schema(
        _p(
            "mode",
            "enum",
            "growth_js",
            choices=("growth_js", "predator_prey", "energy_pyramid", "carbon_cycle"),
        ),
        _p("r_rate", "float", 0.6, 0.2, 1.0),
        _p("k_cap", "int", 600, 200, 1000),
        _p("eff_pct", "int", 15, 10, 20, unit_hint="%"),
    ),
    # ------------------------------------------------------------------
    # 6 Wave B Split & Dedicated Templates (94 -> 100)
    # ------------------------------------------------------------------
    "math_solid_net_view_v1": _schema(
        _p("mode", "enum", "cube_net", choices=("cube_net", "three_view")),
        _p("pattern", "enum", "141", choices=("141", "231", "222", "33")),
        _p("view", "enum", "all", choices=("all", "front", "left", "top")),
    ),
    "phys_j_thermal_engine_v1": _schema(
        _p("mode", "enum", "4stroke", choices=("4stroke", "efficiency")),
        _p("stroke", "int", 3, 1, 4),
        _p("eff_pct", "int", 35, 15, 55, unit_hint="%"),
    ),
    "hmath_line_circle_v1": _schema(
        _p("mode", "enum", "line_circle", choices=("slope_angle", "line_circle", "circle_circle")),
        _p("alpha", "int", 60, 0, 175, unit_hint="deg"),
        _p("d", "float", 1.8, 0.0, 5.0),
        _p("r", "float", 2.5, 1.0, 4.0),
    ),
    "hmath_seq_induction_v1": _schema(
        _p("mode", "enum", "telescope", choices=("arith_geom", "telescope", "induction")),
        _p("n", "int", 6, 2, 10),
        _p("q", "float", 2.0, -2.0, 3.0),
    ),
    "chem_salt_purify_lab_v1": _schema(
        _p("mode", "enum", "brine_purify", choices=("brine_purify", "sulfate_test", "cation_sep")),
        _p("step", "int", 2, 1, 4),
        _p("reagent", "enum", "NaOH", choices=("BaCl2", "NaOH", "Na2CO3", "HCl")),
    ),
    "chem_conc_acid_lab_v1": _schema(
        _p(
            "acid",
            "enum",
            "conc_H2SO4",
            choices=("conc_H2SO4", "conc_HNO3", "dilute_HNO3", "dilute_H2SO4"),
        ),
        _p("metal", "enum", "Cu", choices=("Cu", "Fe", "C")),
        _p("heated", "bool", True),
    ),
    "bio_junior_evidence_v1": _case_schema(),
    "discrete_cases_v1": _case_schema(),
    "bio_cell_evidence_v1": _schema(
        _p(
            "lesson",
            "enum",
            "u01.t01.s1",
            choices=tuple(
                f"u01.t{topic:02}.s{step}"
                for topic in range(1, 8)
                for step in range(1, 5 if topic in {5, 6} else 4)
            ),
        ),
    ),
    "phys_j_power_energy_v1": _schema(
        _p("task", "enum", "meter", choices=("meter", "heat", "kettle", "load")),
        _p("stage", "enum", "single", choices=("series", "single", "parallel")),
        _p("power_w", "int", 1500, 100, 3000, unit_hint="W"),
        _p("minutes", "int", 20, 1, 60, unit_hint="min"),
        _p("efficiency", "int", 80, 50, 100, unit_hint="%"),
    ),
    "phys_j_lamp_pair_v1": _schema(
        _p("wiring", "enum", "series", choices=("series", "parallel", "single")),
        _p("model", "enum", "fixed", choices=("fixed", "warm")),
        _p("lamp_b", "enum", "six", choices=("six", "four")),
        _p("decivolts", "int", 60, 0, 120, unit_hint="0.1 V"),
    ),
    "phys_j_coil_field_v1": _schema(
        _p("source", "enum", "coil", choices=("magnet", "coil", "relay")),
        _p("probe", "enum", "above", choices=("above", "left", "right")),
        _p("sense", "enum", "ccw", choices=("ccw", "cw")),
        _p("core", "enum", "air", choices=("air", "iron")),
        _p("current_ma", "int", 200, 0, 500, unit_hint="mA"),
        _p("turns", "int", 100, 50, 300),
    ),
}


def _build_alias_lookup(schema: Mapping[str, ParamSpec]) -> dict[str, ParamSpec]:
    lookup: dict[str, ParamSpec] = {}
    for spec in schema.values():
        lookup[spec.name] = spec
        for alias in spec.aliases:
            lookup[alias] = spec
    return lookup


def _normalize_layer(
    layer: Mapping[str, Any] | None,
    schema: Mapping[str, ParamSpec],
    alias_lookup: Mapping[str, ParamSpec],
) -> dict[str, Any]:
    if not isinstance(layer, Mapping):
        return {}
    out: dict[str, Any] = {}
    for name, spec in schema.items():
        if name in layer:
            out[name] = layer[name]
            continue
        for alias in spec.aliases:
            if alias in layer:
                out[name] = layer[alias]
                break
    return out


def validate_params_strict(template_id: str, params: Mapping[str, Any] | None) -> list[str]:
    """Strictly validate ``params`` against ``PARAM_SCHEMAS[template_id]``.

    Returns a list of error strings (empty list ``[]`` means valid). Rejects unknown templates,
    unknown keys (except declared aliases), mismatched types (including ``bool`` for ``int``/``float``),
    non-finite floats (``NaN``/``Inf``), out-of-range numerics, invalid enum choices, and
    cross-field violations.
    """
    tid = str(template_id or "").strip()
    schema = PARAM_SCHEMAS.get(tid)
    if schema is None:
        return [f"Unknown template_id: {template_id!r}"]
    if params is None:
        return []
    if not isinstance(params, Mapping):
        return [f"{tid}: params must be a mapping, got {type(params).__name__}"]

    alias_lookup = _build_alias_lookup(schema)
    errors: list[str] = []
    seen_by_canonical: dict[str, list[str]] = {}

    for raw_key, val in params.items():
        if not isinstance(raw_key, str):
            errors.append(f"{tid}: unknown parameter key {raw_key!r}")
            continue
        if raw_key in META_OVERRIDE_KEYS:
            if not isinstance(val, str):
                errors.append(f"{tid}.{raw_key}: expected str, got {type(val).__name__}")
            else:
                stripped = val.strip()
                if not stripped or not _is_valid_str_param(stripped):
                    errors.append(f"{tid}.{raw_key}: invalid or empty metadata string {val!r}")
                elif len(stripped) > _MAX_META_STR_LEN:
                    errors.append(
                        f"{tid}.{raw_key}: metadata length {len(stripped)} > {_MAX_META_STR_LEN}"
                    )
            continue
        if raw_key not in alias_lookup:
            errors.append(f"{tid}: unknown parameter key {raw_key!r}")
            continue
        spec = alias_lookup[raw_key]
        seen_by_canonical.setdefault(spec.name, []).append(raw_key)
        if spec.kind == "bool":
            if not isinstance(val, bool):
                errors.append(f"{tid}.{raw_key}: expected bool, got {type(val).__name__}")
        elif spec.kind == "int":
            if isinstance(val, bool) or not isinstance(val, int):
                errors.append(f"{tid}.{raw_key}: expected int, got {type(val).__name__}")
            else:
                if spec.choices and val not in spec.choices:
                    errors.append(f"{tid}.{raw_key}: {val!r} not in allowed choices {spec.choices}")
                if spec.min_val is not None and val < spec.min_val:
                    errors.append(f"{tid}.{raw_key}: {val} < min {spec.min_val}")
                if spec.max_val is not None and val > spec.max_val:
                    errors.append(f"{tid}.{raw_key}: {val} > max {spec.max_val}")
        elif spec.kind == "float":
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                errors.append(f"{tid}.{raw_key}: expected float, got {type(val).__name__}")
            else:
                fval = float(val)
                if not math.isfinite(fval):
                    errors.append(f"{tid}.{raw_key}: non-finite value {val!r}")
                else:
                    if spec.min_val is not None and fval < float(spec.min_val):
                        errors.append(f"{tid}.{raw_key}: {fval} < min {spec.min_val}")
                    if spec.max_val is not None and fval > float(spec.max_val):
                        errors.append(f"{tid}.{raw_key}: {fval} > max {spec.max_val}")
        elif spec.kind == "enum":
            if not isinstance(val, str) or val not in spec.choices:
                errors.append(f"{tid}.{raw_key}: {val!r} not in allowed choices {spec.choices}")
        elif spec.kind == "str":
            if not isinstance(val, str):
                errors.append(f"{tid}.{raw_key}: expected str, got {type(val).__name__}")
            else:
                stripped = val.strip()
                if not _is_valid_str_param(stripped):
                    errors.append(f"{tid}.{raw_key}: invalid or unsafe string value {val!r}")
                elif len(stripped) > 64:
                    errors.append(f"{tid}.{raw_key}: string length {len(stripped)} > 64")

    for canonical_name, keys_used in seen_by_canonical.items():
        if len(keys_used) > 1:
            errors.append(
                f"{tid}: conflicting keys for parameter {canonical_name!r}: {keys_used!r}"
            )

    # Cross-field constraints (evaluated on resolved canonical keys with schema defaults)
    resolved: dict[str, Any] = {name: spec.default for name, spec in schema.items()}
    norm = _normalize_layer(params, schema, alias_lookup)
    for k, v in norm.items():
        resolved[k] = v

    if tid == "linalg_four_subspaces_v1":
        m_v, n_v, r_v = resolved["m"], resolved["n"], resolved["r"]
        if (
            not isinstance(m_v, bool)
            and isinstance(m_v, int)
            and not isinstance(n_v, bool)
            and isinstance(n_v, int)
            and not isinstance(r_v, bool)
            and isinstance(r_v, int)
        ):
            max_rank = min(4, m_v, n_v)
            if r_v > max_rank:
                errors.append(f"{tid}: rank r={r_v} exceeds min(4, m={m_v}, n={n_v})={max_rank}")
    elif tid == "ucalc_deriv_tangent_mvt_v1":
        a_v, b_v = resolved["a"], resolved["b"]
        if (
            not isinstance(a_v, bool)
            and isinstance(a_v, (int, float))
            and not isinstance(b_v, bool)
            and isinstance(b_v, (int, float))
            and math.isfinite(float(a_v))
            and math.isfinite(float(b_v))
            and float(a_v) >= float(b_v)
        ):
            errors.append(f"{tid}: requires a < b, got a={a_v}, b={b_v}")

    return errors


def clamp_and_validate_params(
    template_id: str,
    params: Mapping[str, Any] | None = None,
    *,
    kc_params: Mapping[str, Any] | None = None,
    problem_overrides: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Merge, normalize aliases per-layer, validate, and safely clamp parameters.

    Precedence order: ``template_defaults < kc_params < params < problem_overrides``.
    Never raises on ``None`` or malformed payloads (falls back to schema defaults).
    Returns ``(clean_params, was_scaled)`` where ``was_scaled`` is ``True`` if any finite
    numeric input exceeded schema/cross-field bounds and was clamped.
    """
    tid = str(template_id or "").strip()
    schema = PARAM_SCHEMAS.get(tid)
    if schema is None:
        return (dict(params) if isinstance(params, Mapping) else {}, False)

    alias_lookup = _build_alias_lookup(schema)
    merged: dict[str, Any] = {}
    merged.update(_normalize_layer(kc_params, schema, alias_lookup))
    merged.update(_normalize_layer(params, schema, alias_lookup))
    merged.update(_normalize_layer(problem_overrides, schema, alias_lookup))

    clean: dict[str, Any] = {}
    was_scaled = False

    for name, spec in schema.items():
        raw = merged.get(name, _MISSING)
        if raw is _MISSING or raw is None:
            clean[name] = spec.default
            continue

        if spec.kind == "bool":
            if isinstance(raw, bool):
                clean[name] = raw
            elif isinstance(raw, str):
                s = raw.strip().lower()
                if s in ("1", "true", "yes", "on"):
                    clean[name] = True
                elif s in ("0", "false", "no", "off"):
                    clean[name] = False
                else:
                    clean[name] = spec.default
            else:
                clean[name] = spec.default
        elif spec.kind == "int":
            if isinstance(raw, bool):
                clean[name] = spec.default
                continue
            try:
                fval = float(raw)
            except (TypeError, ValueError):
                clean[name] = spec.default
                continue
            if not math.isfinite(fval):
                clean[name] = spec.default
                continue
            ival = int(round(fval))
            if spec.min_val is not None and ival < int(spec.min_val):
                ival = int(spec.min_val)
                was_scaled = True
            if spec.max_val is not None and ival > int(spec.max_val):
                ival = int(spec.max_val)
                was_scaled = True
            if spec.choices and ival not in spec.choices:
                ival = int(spec.default)
            clean[name] = ival
        elif spec.kind == "float":
            if isinstance(raw, bool):
                clean[name] = spec.default
                continue
            try:
                fval = float(raw)
            except (TypeError, ValueError):
                clean[name] = spec.default
                continue
            if not math.isfinite(fval):
                clean[name] = spec.default
                continue
            if spec.min_val is not None and fval < float(spec.min_val):
                fval = float(spec.min_val)
                was_scaled = True
            if spec.max_val is not None and fval > float(spec.max_val):
                fval = float(spec.max_val)
                was_scaled = True
            clean[name] = fval
        elif spec.kind == "enum":
            if isinstance(raw, str):
                s = raw.strip()
                clean[name] = s if s in spec.choices else spec.default
            else:
                clean[name] = spec.default
        elif spec.kind == "str":
            if not isinstance(raw, str):
                clean[name] = spec.default
            else:
                s = raw.strip()
                if not _is_valid_str_param(s):
                    clean[name] = spec.default
                else:
                    clean[name] = s[:64]

    if tid == "linalg_four_subspaces_v1":
        max_rank = min(4, int(clean["m"]), int(clean["n"]))
        if int(clean["r"]) > max_rank:
            clean["r"] = max_rank
            was_scaled = True
    elif tid == "ucalc_deriv_tangent_mvt_v1":
        if float(clean["a"]) >= float(clean["b"]):
            clean["a"] = float(schema["a"].default)
            clean["b"] = float(schema["b"].default)
            was_scaled = True

    for layer in (kc_params, params, problem_overrides):
        if not isinstance(layer, Mapping):
            continue
        for mkey in META_OVERRIDE_KEYS:
            mval = layer.get(mkey)
            if isinstance(mval, str):
                s = mval.strip()
                if s and _is_valid_str_param(s):
                    clean[mkey] = s[:_MAX_META_STR_LEN]

    return clean, was_scaled


__all__ = [
    "DECORATIVE_KEYS",
    "META_OVERRIDE_KEYS",
    "PARAM_SCHEMAS",
    "ParamSpec",
    "clamp_and_validate_params",
    "validate_params_strict",
]
