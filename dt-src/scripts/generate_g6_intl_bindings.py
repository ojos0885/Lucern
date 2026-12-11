#!/usr/bin/env python3
"""Deterministic generator and verifier for ``kit_v2/intl_bindings.json`` (Batch G6 T2).

Covers all 280 unique KCs across the 4 international open-core courses:
- ``intl_ap_calc_bc`` (80)
- ``intl_ap_phys_c`` (80)
- ``intl_mit_linalg`` (60)
- ``intl_mit_prob`` (60)

Wave A independence: uses ONLY ``KIT_V2_TEMPLATE_IDS[:82]`` and existing ``scenes_v1/``
scenes so T2 has zero dependency on T1 or T3.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DT_SRC = _REPO_ROOT / "dt-src"
if str(_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_DT_SRC))

from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.param_schemas import validate_params_strict
from deeptutor.learning.atlas.kit_v2.registry import KIT_V2_TEMPLATE_IDS, render_visualizer_template
from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene

_OUT_PATH = _DT_SRC / "deeptutor" / "learning" / "atlas" / "kit_v2" / "intl_bindings.json"
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _kit(tid: str, **params: Any) -> dict[str, Any]:
    return {"engine": "html_kit_v2", "template_id": tid, "default_params": params}


def _geom(sid: str, **overrides: Any) -> dict[str, Any]:
    return {"engine": "lucern_geom_v1", "scene_id": sid, "param_overrides": overrides}


# Explicit semantic bindings for all 280 international KCs (100% coverage across 4 courses).
INTL_KC_BINDINGS: dict[str, dict[str, Any]] = {
    # ── intl_ap_calc_bc (80 KCs) ───────────────────────────────────────────
    "intl_ap_calc_bc.u01.k01": _kit("ucalc_eps_delta_v1", fn_mode="removable", eps=0.35, delta=0.25),
    "intl_ap_calc_bc.u01.k02": _kit("ucalc_eps_delta_v1", fn_mode="jump", eps=0.40, delta=0.20),
    "intl_ap_calc_bc.u01.k03": _kit("ucalc_eps_delta_v1", fn_mode="linear", eps=0.25, delta=0.20),
    "intl_ap_calc_bc.u01.k04": _kit("ucalc_eps_delta_v1", fn_mode="removable", eps=0.20, delta=0.15),
    "intl_ap_calc_bc.u01.k05": _geom("h_math.u03.t09.zero_bisection", a=1.0, b=2.0),
    "intl_ap_calc_bc.u01.k06": _geom("h_math.u02.t03.piecewise_junction", k=1.0),
    "intl_ap_calc_bc.u01.k07": _kit("ucalc_eps_delta_v1", fn_mode="removable", eps=0.30, delta=0.30),
    "intl_ap_calc_bc.u01.k08": _kit("hmath_exp_log_inv_v1", a=2.7, show_diag=True, show_pow=False, x_max=8),
    "intl_ap_calc_bc.u02.k01": _geom("h_math.u13.t01.secant_to_tangent", x0=1.5, h=0.8),
    "intl_ap_calc_bc.u02.k02": _kit("ucalc_deriv_tangent_mvt_v1", mode="deriv", a=-1.0, b=1.8, x0=0.6, h=0.7),
    "intl_ap_calc_bc.u02.k03": _kit("ucalc_deriv_tangent_mvt_v1", mode="deriv", a=-1.2, b=1.6, x0=0.8, h=0.5),
    "intl_ap_calc_bc.u02.k04": _kit("hmath_deriv_param_v1", mode="tangent", a=0.5, x0=1.4),
    "intl_ap_calc_bc.u02.k05": _kit("hmath_exp_log_inv_v1", a=2.0, show_diag=True, show_pow=True, x_max=8),
    "intl_ap_calc_bc.u02.k06": _kit("hmath_exp_log_inv_v1", a=2.5, show_diag=True, show_pow=False, x_max=10),
    "intl_ap_calc_bc.u02.k07": _kit("hmath_trig_wave_v1", A=1.5, omega=2.0, phi=0.78, path="shift_first"),
    "intl_ap_calc_bc.u02.k08": _kit("ucalc_deriv_tangent_mvt_v1", mode="deriv", a=-1.0, b=1.8, x0=0.9, h=0.4),
    "intl_ap_calc_bc.u03.k01": _kit("hmath_deriv_param_v1", mode="param", a=0.8, x0=1.2),
    "intl_ap_calc_bc.u03.k02": _kit("ucalc_deriv_tangent_mvt_v1", mode="deriv", a=-0.8, b=1.6, x0=0.4, h=0.35),
    "intl_ap_calc_bc.u03.k03": _kit("ucalc_deriv_tangent_mvt_v1", mode="cauchy", a=-1.0, b=1.8, x0=0.5, h=0.9),
    "intl_ap_calc_bc.u03.k04": _kit("ucalc_deriv_tangent_mvt_v1", mode="lagrange", a=-1.0, b=1.8, x0=0.5, h=0.9),
    "intl_ap_calc_bc.u03.k05": _kit("hmath_deriv_param_v1", mode="cubic", a=0.6, x0=1.5),
    "intl_ap_calc_bc.u03.k06": _kit("hmath_deriv_param_v1", mode="cubic", a=1.2, x0=1.1),
    "intl_ap_calc_bc.u03.k07": _geom("h_math.u13.t06.closed_int_extrema", x0=1.2),
    "intl_ap_calc_bc.u03.k08": _kit("hmath_deriv_param_v1", mode="param", a=1.5, x0=1.8),
    "intl_ap_calc_bc.u04.k01": _kit("ucalc_riemann_rev_3d_v1", mode="riemann", n=12, rule="mid", axis_c=0.0),
    "intl_ap_calc_bc.u04.k02": _kit("ucalc_antideriv_ftc_area_v1", mode="ftc", x=1.6, c=0.0, dx=0.25),
    "intl_ap_calc_bc.u04.k03": _kit("ucalc_antideriv_ftc_area_v1", mode="family", x=1.8, c=0.4, dx=0.25),
    "intl_ap_calc_bc.u04.k04": _kit("ucalc_antideriv_ftc_area_v1", mode="subst", x=1.5, c=0.0, dx=0.25),
    "intl_ap_calc_bc.u04.k05": _kit("ucalc_antideriv_ftc_area_v1", mode="ftc", x=2.0, c=0.2, dx=0.20),
    "intl_ap_calc_bc.u04.k06": _kit("ucalc_antideriv_ftc_area_v1", mode="subst", x=2.2, c=-0.4, dx=0.30),
    "intl_ap_calc_bc.u04.k07": _kit("ucalc_double_int_polar_v1", region="parabola", scan="x_type", pos=0.6),
    "intl_ap_calc_bc.u04.k08": _kit("ucalc_double_int_polar_v1", region="triangle", scan="y_type", pos=0.5),
    "intl_ap_calc_bc.u05.k01": _kit("ucalc_ode_slope_field_v1", mode="separable", y0=0.8, k=1.0, zeta=0.35),
    "intl_ap_calc_bc.u05.k02": _kit("ucalc_ode_slope_field_v1", mode="linear", y0=0.5, k=1.2, zeta=0.35),
    "intl_ap_calc_bc.u05.k03": _kit("ucalc_ode_slope_field_v1", mode="separable", y0=1.2, k=0.8, zeta=0.35),
    "intl_ap_calc_bc.u05.k04": _kit("ucalc_ode_slope_field_v1", mode="linear", y0=1.5, k=1.0, zeta=0.40),
    "intl_ap_calc_bc.u05.k05": _kit("ucalc_ode_slope_field_v1", mode="logistic", y0=0.4, k=1.2, zeta=0.35),
    "intl_ap_calc_bc.u05.k06": _kit("ucalc_ode_slope_field_v1", mode="logistic", y0=0.5, k=1.6, zeta=0.35),
    "intl_ap_calc_bc.u05.k07": _kit("ucalc_ode_slope_field_v1", mode="damped", y0=1.0, k=1.0, zeta=0.30),
    "intl_ap_calc_bc.u05.k08": _kit("ucalc_ode_slope_field_v1", mode="separable", y0=-0.5, k=1.0, zeta=0.35),
    "intl_ap_calc_bc.u06.k01": _kit("ucalc_antideriv_ftc_area_v1", mode="ftc", x=2.1, c=0.0, dx=0.20),
    "intl_ap_calc_bc.u06.k02": _kit("ucalc_antideriv_ftc_area_v1", mode="family", x=1.4, c=-0.5, dx=0.30),
    "intl_ap_calc_bc.u06.k03": _kit("ucalc_double_int_polar_v1", region="parabola", scan="x_type", pos=0.5),
    "intl_ap_calc_bc.u06.k04": _kit("ucalc_riemann_rev_3d_v1", mode="washer", n=12, rule="mid", axis_c=0.0),
    "intl_ap_calc_bc.u06.k05": _geom("u_calc.u06.disk_washer_rev", R_out=2.4),
    "intl_ap_calc_bc.u06.k06": _geom("u_calc.u06.arc_length_surface_rev", R=1.8, p_h=1.4),
    "intl_ap_calc_bc.u06.k07": _kit("ucalc_antideriv_ftc_area_v1", mode="ftc", x=2.4, c=0.5, dx=0.25),
    "intl_ap_calc_bc.u06.k08": _geom("u_calc.u06.work_pumping_cone", z_w=2.0),
    "intl_ap_calc_bc.u07.k01": _kit("ucalc_grad_contour_v1", surface="paraboloid", x0=0.8, y0=0.6, alpha=35, unnormalized=False),
    "intl_ap_calc_bc.u07.k02": _geom("u_calc.u06.arc_length_surface_rev", R=2.0, p_h=1.2),
    "intl_ap_calc_bc.u07.k03": _kit("ucalc_grad_contour_v1", surface="tangent_circle", x0=0.6, y0=0.8, alpha=45, unnormalized=False),
    "intl_ap_calc_bc.u07.k04": _kit("ucalc_grad_contour_v1", surface="saddle", x0=0.9, y0=0.5, alpha=60, unnormalized=False),
    "intl_ap_calc_bc.u07.k05": _kit("ucalc_double_int_polar_v1", region="ecc_circle", scan="polar", pos=0.5),
    "intl_ap_calc_bc.u07.k06": _geom("u_calc.u06.polar_sector_3d"),
    "intl_ap_calc_bc.u07.k07": _kit("ucalc_double_int_polar_v1", region="annulus", scan="polar", pos=0.6),
    "intl_ap_calc_bc.u07.k08": _kit("ucalc_double_int_polar_v1", region="ecc_circle", scan="polar", pos=0.35),
    "intl_ap_calc_bc.u08.k01": _kit("ucalc_series_convergence_radius_v1", mode="p_series", n=12, p=0.8, x=0.5),
    "intl_ap_calc_bc.u08.k02": _kit("ucalc_series_convergence_radius_v1", mode="power", n=10, p=1.0, x=0.6),
    "intl_ap_calc_bc.u08.k03": _kit("ucalc_series_convergence_radius_v1", mode="p_series", n=14, p=1.5, x=0.5),
    "intl_ap_calc_bc.u08.k04": _kit("ucalc_series_convergence_radius_v1", mode="p_series", n=10, p=1.2, x=0.7),
    "intl_ap_calc_bc.u08.k05": _kit("ucalc_series_convergence_radius_v1", mode="p_series", n=12, p=2.0, x=0.6),
    "intl_ap_calc_bc.u08.k06": _kit("ucalc_series_convergence_radius_v1", mode="alternating", n=10, p=1.0, x=0.7),
    "intl_ap_calc_bc.u08.k07": _kit("ucalc_series_convergence_radius_v1", mode="alternating", n=14, p=1.4, x=-0.7),
    "intl_ap_calc_bc.u08.k08": _kit("ucalc_series_convergence_radius_v1", mode="power", n=12, p=1.2, x=0.8),
    "intl_ap_calc_bc.u09.k01": _kit("ucalc_taylor_approx_v1", fn="sin", order=3, x0=0.8, zoom_cancel=False),
    "intl_ap_calc_bc.u09.k02": _kit("ucalc_taylor_approx_v1", fn="cos", order=4, x0=1.0, zoom_cancel=False),
    "intl_ap_calc_bc.u09.k03": _kit("ucalc_series_convergence_radius_v1", mode="power", n=10, p=1.2, x=0.9),
    "intl_ap_calc_bc.u09.k04": _kit("ucalc_taylor_approx_v1", fn="exp", order=4, x0=0.8, zoom_cancel=False),
    "intl_ap_calc_bc.u09.k05": _kit("ucalc_taylor_approx_v1", fn="sin", order=5, x0=1.2, zoom_cancel=False),
    "intl_ap_calc_bc.u09.k06": _kit("ucalc_taylor_approx_v1", fn="ln1p", order=4, x0=0.6, zoom_cancel=False),
    "intl_ap_calc_bc.u09.k07": _kit("ucalc_taylor_approx_v1", fn="cos", order=6, x0=0.5, zoom_cancel=False),
    "intl_ap_calc_bc.u09.k08": _kit("ucalc_taylor_approx_v1", fn="sin", order=5, x0=0.4, zoom_cancel=True),
    "intl_ap_calc_bc.u10.k01": _kit("ucalc_antideriv_ftc_area_v1", mode="ftc", x=1.9, c=0.2, dx=0.20),
    "intl_ap_calc_bc.u10.k02": _geom("u_calc.u06.polar_sector_3d"),
    "intl_ap_calc_bc.u10.k03": _kit("ucalc_taylor_approx_v1", fn="exp", order=5, x0=1.0, zoom_cancel=False),
    "intl_ap_calc_bc.u10.k04": _kit("ucalc_double_int_polar_v1", region="parabola", scan="polar", pos=0.7),
    "intl_ap_calc_bc.u10.k05": _kit("ucalc_riemann_rev_3d_v1", mode="riemann", n=16, rule="mid", axis_c=0.0),
    "intl_ap_calc_bc.u10.k06": _kit("ucalc_taylor_approx_v1", fn="cos", order=5, x0=0.7, zoom_cancel=True),
    "intl_ap_calc_bc.u10.k07": _kit("hmath_deriv_param_v1", mode="tangent", a=1.0, x0=1.6),
    "intl_ap_calc_bc.u10.k08": _kit("ucalc_antideriv_ftc_area_v1", mode="subst", x=1.7, c=0.3, dx=0.20),

    # ── intl_ap_phys_c (80 KCs) ────────────────────────────────────────────
    "intl_ap_phys_c.u01.k01": _kit("phys_j_motion_st_vt_graph_v1", mode="accel", t=3.6, v0=2.0, dv=1.5),
    "intl_ap_phys_c.u01.k02": _kit("phys_j_motion_st_vt_graph_v1", mode="accel", t=4.2, v0=3.0, dv=2.0),
    "intl_ap_phys_c.u01.k03": _kit("phys_projectile_circle_v1", mode="proj", v0=10.0, h_or_r=3.0),
    "intl_ap_phys_c.u01.k04": _kit("phys_j_motion_st_vt_graph_v1", mode="chase", t=4.0, v0=2.5, dv=1.2),
    "intl_ap_phys_c.u01.k05": _kit("phys_j_motion_st_vt_graph_v1", mode="uniform", t=3.5, v0=4.0, dv=0.0),
    "intl_ap_phys_c.u01.k06": _kit("ucalc_ode_slope_field_v1", mode="linear", y0=0.2, k=1.4, zeta=0.35),
    "intl_ap_phys_c.u01.k07": _kit("phys_j_motion_st_vt_graph_v1", mode="accel", t=3.0, v0=1.5, dv=2.4),
    "intl_ap_phys_c.u01.k08": _kit("phys_projectile_circle_v1", mode="rope", v0=8.0, h_or_r=2.0),
    "intl_ap_phys_c.u02.k01": _kit("phys_fbd_incline_v1", theta=30, mu=0.20, alpha=0, mode="incline"),
    "intl_ap_phys_c.u02.k02": _kit("phys_j_energy_work_pulley_v1", mode="pulley", n=3, g_obj=60, g_pul=15, h=2.5),
    "intl_ap_phys_c.u02.k03": _kit("phys_fbd_incline_v1", theta=35, mu=0.35, alpha=10, mode="incline"),
    "intl_ap_phys_c.u02.k04": _kit("phys_projectile_circle_v1", mode="rod", v0=9.0, h_or_r=2.5),
    "intl_ap_phys_c.u02.k05": _kit("phys_projectile_circle_v1", mode="rope", v0=10.0, h_or_r=2.0),
    "intl_ap_phys_c.u02.k06": _kit("phys_projectile_circle_v1", mode="rope", v0=7.5, h_or_r=2.2),
    "intl_ap_phys_c.u02.k07": _kit("phys_fbd_incline_v1", theta=25, mu=0.15, alpha=15, mode="triangle"),
    "intl_ap_phys_c.u02.k08": _kit("phys_conveyor_plank_v1", v0=1.0, vb=6.0, mu=0.25, L=10.0),
    "intl_ap_phys_c.u03.k01": _kit("phys_j_energy_work_pulley_v1", mode="incline", n=2, g_obj=80, g_pul=10, h=3.0),
    "intl_ap_phys_c.u03.k02": _kit("phys_conveyor_plank_v1", v0=0.0, vb=8.0, mu=0.30, L=12.0),
    "intl_ap_phys_c.u03.k03": _kit("phys_j_energy_work_pulley_v1", mode="pendulum", n=2, g_obj=60, g_pul=10, h=2.0),
    "intl_ap_phys_c.u03.k04": _kit("phys_j_energy_work_pulley_v1", mode="pendulum", n=3, g_obj=70, g_pul=10, h=3.0),
    "intl_ap_phys_c.u03.k05": _kit("phys_j_energy_work_pulley_v1", mode="pulley", n=2, g_obj=90, g_pul=15, h=3.5),
    "intl_ap_phys_c.u03.k06": _kit("phys_projectile_circle_v1", mode="orbit", v0=11.0, h_or_r=3.0),
    "intl_ap_phys_c.u03.k07": _kit("phys_projectile_circle_v1", mode="rope", v0=12.0, h_or_r=2.4),
    "intl_ap_phys_c.u03.k08": _kit("phys_j_energy_work_pulley_v1", mode="incline", n=3, g_obj=50, g_pul=10, h=2.5),
    "intl_ap_phys_c.u04.k01": _kit("phys_collision_mom_energy_v1", m1=4.0, m2=2.0, v1=5.0, v2=0.0, e=1.0),
    "intl_ap_phys_c.u04.k02": _kit("phys_collision_mom_energy_v1", m1=3.0, m2=3.0, v1=6.0, v2=-2.0, e=0.8),
    "intl_ap_phys_c.u04.k03": _kit("phys_collision_mom_energy_v1", m1=5.0, m2=2.0, v1=6.0, v2=0.0, e=1.0),
    "intl_ap_phys_c.u04.k04": _kit("phys_collision_mom_energy_v1", m1=4.0, m2=4.0, v1=5.0, v2=-3.0, e=1.0),
    "intl_ap_phys_c.u04.k05": _kit("phys_collision_mom_energy_v1", m1=2.0, m2=6.0, v1=8.0, v2=0.0, e=0.0),
    "intl_ap_phys_c.u04.k06": _kit("phys_collision_mom_energy_v1", m1=3.0, m2=6.0, v1=4.0, v2=-2.0, e=0.5),
    "intl_ap_phys_c.u04.k07": _kit("phys_collision_mom_energy_v1", m1=6.0, m2=1.0, v1=3.0, v2=-5.0, e=0.2),
    "intl_ap_phys_c.u04.k08": _kit("phys_collision_mom_energy_v1", m1=4.0, m2=2.0, v1=6.0, v2=-2.0, e=0.6),
    "intl_ap_phys_c.u05.k01": _kit("phys_fbd_incline_v1", theta=30, mu=0.10, alpha=0, mode="triangle"),
    "intl_ap_phys_c.u05.k02": _kit("phys_fbd_incline_v1", theta=40, mu=0.15, alpha=0, mode="triangle"),
    "intl_ap_phys_c.u05.k03": _kit("phys_fbd_incline_v1", theta=32, mu=0.20, alpha=15, mode="incline"),
    "intl_ap_phys_c.u05.k04": _kit("phys_fbd_incline_v1", theta=28, mu=0.30, alpha=0, mode="incline"),
    "intl_ap_phys_c.u05.k05": _kit("phys_j_energy_work_pulley_v1", mode="pulley", n=2, g_obj=80, g_pul=20, h=2.5),
    "intl_ap_phys_c.u05.k06": _kit("phys_j_energy_work_pulley_v1", mode="pendulum", n=2, g_obj=60, g_pul=15, h=3.2),
    "intl_ap_phys_c.u05.k07": _kit("phys_j_energy_work_pulley_v1", mode="incline", n=3, g_obj=75, g_pul=15, h=2.8),
    "intl_ap_phys_c.u05.k08": _kit("phys_fbd_incline_v1", theta=20, mu=0.05, alpha=0, mode="triangle"),
    "intl_ap_phys_c.u06.k01": _kit("ucalc_ode_slope_field_v1", mode="damped", y0=1.5, k=1.2, zeta=0.15),
    "intl_ap_phys_c.u06.k02": _kit("hmath_trig_wave_v1", A=2.0, omega=2.0, phi=0.0, path="shift_first"),
    "intl_ap_phys_c.u06.k03": _kit("hmath_trig_wave_v1", A=2.5, omega=1.5, phi=1.57, path="scale_first"),
    "intl_ap_phys_c.u06.k04": _kit("hmath_trig_wave_v1", A=1.5, omega=2.5, phi=0.52, path="shift_first"),
    "intl_ap_phys_c.u06.k05": _kit("hmath_trig_wave_v1", A=2.0, omega=1.0, phi=0.0, path="shift_first"),
    "intl_ap_phys_c.u06.k06": _kit("phys_projectile_circle_v1", mode="orbit", v0=10.0, h_or_r=2.5),
    "intl_ap_phys_c.u06.k07": _kit("phys_projectile_circle_v1", mode="orbit", v0=12.0, h_or_r=3.5),
    "intl_ap_phys_c.u06.k08": _kit("phys_projectile_circle_v1", mode="orbit", v0=14.0, h_or_r=4.0),
    "intl_ap_phys_c.u07.k01": _kit("phys_electrostatic_cap_v1", mode="field", conn="Q_const", d_mm=4, eps_r=1, q_sign=2),
    "intl_ap_phys_c.u07.k02": _kit("phys_electrostatic_cap_v1", mode="field", conn="Q_const", d_mm=5, eps_r=1, q_sign=4),
    "intl_ap_phys_c.u07.k03": _kit("phys_electrostatic_cap_v1", mode="field", conn="U_const", d_mm=6, eps_r=2, q_sign=3),
    "intl_ap_phys_c.u07.k04": _kit("phys_electrostatic_cap_v1", mode="field", conn="Q_const", d_mm=3, eps_r=2, q_sign=-3),
    "intl_ap_phys_c.u07.k05": _kit("phys_electrostatic_cap_v1", mode="cap", conn="Q_const", d_mm=4, eps_r=3, q_sign=1),
    "intl_ap_phys_c.u07.k06": _kit("phys_electrostatic_cap_v1", mode="field", conn="U_const", d_mm=5, eps_r=1, q_sign=-2),
    "intl_ap_phys_c.u07.k07": _kit("phys_electrostatic_cap_v1", mode="field", conn="U_const", d_mm=4, eps_r=1, q_sign=5),
    "intl_ap_phys_c.u07.k08": _kit("phys_electrostatic_cap_v1", mode="field", conn="Q_const", d_mm=6, eps_r=1, q_sign=-4),
    "intl_ap_phys_c.u08.k01": _kit("phys_electrostatic_cap_v1", mode="cap", conn="U_const", d_mm=4, eps_r=2, q_sign=1),
    "intl_ap_phys_c.u08.k02": _kit("phys_electrostatic_cap_v1", mode="cap", conn="U_const", d_mm=6, eps_r=1, q_sign=2),
    "intl_ap_phys_c.u08.k03": _kit("phys_electrostatic_cap_v1", mode="cap", conn="Q_const", d_mm=5, eps_r=4, q_sign=1),
    "intl_ap_phys_c.u08.k04": _kit("phys_electrostatic_cap_v1", mode="cap", conn="U_const", d_mm=3, eps_r=3, q_sign=-1),
    "intl_ap_phys_c.u08.k05": _kit("phys_circuit_ohm_v1", emf=12.0, r_int=1.0, r1=6.0, r2=3.0, meter_mode="ideal"),
    "intl_ap_phys_c.u08.k06": _kit("ucalc_ode_slope_field_v1", mode="linear", y0=0.0, k=1.5, zeta=0.35),
    "intl_ap_phys_c.u08.k07": _kit("ucalc_ode_slope_field_v1", mode="separable", y0=2.0, k=1.2, zeta=0.35),
    "intl_ap_phys_c.u08.k08": _kit("phys_circuit_ohm_v1", emf=18.0, r_int=1.5, r1=8.0, r2=4.0, meter_mode="outer"),
    "intl_ap_phys_c.u09.k01": _geom("h_phys.u10.lorentz_helix", B=1.2, v0=2.25, th=55.0),
    "intl_ap_phys_c.u09.k02": _geom("h_phys.u10.cyclotron_spiral", R_m=2.6),
    "intl_ap_phys_c.u09.k03": _geom("h_phys.u10.ampere_force_rail", I_cur=2.0),
    "intl_ap_phys_c.u09.k04": _kit("phys_mag_boundary_circle_v1", bound="single", mode="scale", v_scale=70, alpha=45),
    "intl_ap_phys_c.u09.k05": _kit("phys_mag_boundary_circle_v1", bound="parallel", mode="scale", v_scale=80, alpha=30),
    "intl_ap_phys_c.u09.k06": _kit("phys_mag_boundary_circle_v1", bound="parallel", mode="rotate", v_scale=60, alpha=60),
    "intl_ap_phys_c.u09.k07": _kit("phys_mag_boundary_circle_v1", bound="circle", mode="scale", v_scale=75, alpha=45),
    "intl_ap_phys_c.u09.k08": _geom("h_phys.u10.hall_effect_3d"),
    "intl_ap_phys_c.u10.k01": _geom("h_phys.u10.em_flux_coil_3d", th=30.0),
    "intl_ap_phys_c.u10.k02": _geom("h_phys.u10.faraday_rod_cut", th=60.0),
    "intl_ap_phys_c.u10.k03": _kit("phys_em_rod_coupled_v1", mode="pull", B=1.2, R=2.0, F=4.0),
    "intl_ap_phys_c.u10.k04": _kit("phys_em_rod_coupled_v1", mode="coast", B=1.0, R=3.0, F=4.0),
    "intl_ap_phys_c.u10.k05": _kit("ucalc_ode_slope_field_v1", mode="linear", y0=0.5, k=1.8, zeta=0.35),
    "intl_ap_phys_c.u10.k06": _kit("phys_em_rod_coupled_v1", mode="cap", B=1.5, R=2.5, F=5.0),
    "intl_ap_phys_c.u10.k07": _geom("h_phys.u10.coupled_double_rod", x1=1.0, x2=3.5),
    "intl_ap_phys_c.u10.k08": _kit("phys_em_rod_coupled_v1", mode="double", B=1.0, R=2.0, F=6.0),

    # ── intl_mit_linalg (60 KCs) ───────────────────────────────────────────
    "intl_mit_linalg.u01.k01": _geom("u_linalg.u04.span_linear_comb", c1=1.0, c2=0.8),
    "intl_mit_linalg.u01.k02": _geom("u_linalg.u06.ul_cauchy_schwarz_eq_cond", th=30.0),
    "intl_mit_linalg.u01.k03": _kit("linalg_gauss_rref_stepper_v1", mode="solve_ab", step=2),
    "intl_mit_linalg.u01.k04": _kit("linalg_gauss_rref_stepper_v1", mode="solve_ab", step=1),
    "intl_mit_linalg.u01.k05": _kit("linalg_transform_det_v1", mode="ab_ba", a=1.5, b=0.5, c=0.0, d=1.2),
    "intl_mit_linalg.u01.k06": _kit("linalg_gauss_rref_stepper_v1", mode="inv_ae", step=3),
    "intl_mit_linalg.u01.k07": _kit("linalg_gauss_rref_stepper_v1", mode="solve_ab", step=3),
    "intl_mit_linalg.u01.k08": _kit("linalg_transform_det_v1", mode="2d_det", a=1.2, b=0.6, c=0.6, d=1.4),
    "intl_mit_linalg.u02.k01": _kit("linalg_four_subspaces_v1", view="span_3d", m=3, n=3, r=2),
    "intl_mit_linalg.u02.k02": _geom("u_linalg.u05.nullspace_line_plane"),
    "intl_mit_linalg.u02.k03": _geom("u_linalg.u05.affine_solution_shift", k=0.8),
    "intl_mit_linalg.u02.k04": _geom("u_linalg.u04.linear_dep_coplanar", hz=1.5),
    "intl_mit_linalg.u02.k05": _geom("u_linalg.u04.basis_transition_r3", ang=35.0),
    "intl_mit_linalg.u02.k06": _kit("linalg_four_subspaces_v1", view="strang", m=3, n=4, r=2),
    "intl_mit_linalg.u02.k07": _kit("linalg_four_subspaces_v1", view="strang", m=3, n=3, r=1),
    "intl_mit_linalg.u02.k08": _kit("linalg_four_subspaces_v1", view="strang", m=4, n=3, r=2),
    "intl_mit_linalg.u03.k01": _geom("u_linalg.u06.inner_prod_ortho", deg=90.0),
    "intl_mit_linalg.u03.k02": _kit("linalg_gram_schmidt_proj_v1", mode="gs", theta=45, step=2, by=1.2),
    "intl_mit_linalg.u03.k03": _kit("linalg_gram_schmidt_proj_v1", mode="lstsq", theta=55, step=3, by=1.4),
    "intl_mit_linalg.u03.k04": _geom("u_linalg.u06.least_squares_proj", px=1.8, py=1.4),
    "intl_mit_linalg.u03.k05": _kit("linalg_gram_schmidt_proj_v1", mode="lstsq", theta=60, step=3, by=1.0),
    "intl_mit_linalg.u03.k06": _kit("linalg_gram_schmidt_proj_v1", mode="gs", theta=90, step=3, by=1.0),
    "intl_mit_linalg.u03.k07": _geom("u_linalg.u06.gram_schmidt_qr_3d"),
    "intl_mit_linalg.u03.k08": _kit("linalg_gram_schmidt_proj_v1", mode="lstsq", theta=40, step=2, by=1.5),
    "intl_mit_linalg.u04.k01": _kit("linalg_det_cofactor_volume_v1", mode="volume", k=1.2, c=1.0, row=1),
    "intl_mit_linalg.u04.k02": _kit("linalg_det_cofactor_volume_v1", mode="shear", k=1.0, c=1.2, row=1),
    "intl_mit_linalg.u04.k03": _kit("linalg_det_cofactor_volume_v1", mode="cofactor", k=1.2, c=1.0, row=2),
    "intl_mit_linalg.u04.k04": _kit("linalg_block_matrix_inverse_v1", mode="adj", step=3),
    "intl_mit_linalg.u04.k05": _kit("linalg_transform_det_v1", mode="3d_cube", a=1.5, b=0.4, c=0.2, d=1.3),
    "intl_mit_linalg.u04.k06": _kit("linalg_block_matrix_inverse_v1", mode="diag_inv", step=2),
    "intl_mit_linalg.u04.k07": _kit("linalg_det_cofactor_volume_v1", mode="volume", k=0.8, c=1.5, row=3),
    "intl_mit_linalg.u05.k01": _geom("u_linalg.u07.eigen_invariant_dir", a=30.0),
    "intl_mit_linalg.u05.k02": _kit("linalg_eigen_power_iter_v1", preset="sym_ortho", angle=45, k_iter=2),
    "intl_mit_linalg.u05.k03": _geom("u_linalg.u07.sim_diag_3d_axes"),
    "intl_mit_linalg.u05.k04": _kit("linalg_eigen_power_iter_v1", preset="shear_defective", angle=30, k_iter=4),
    "intl_mit_linalg.u05.k05": _geom("u_linalg.u07.matrix_power_markov", k=1.0),
    "intl_mit_linalg.u05.k06": _kit("linalg_eigen_power_iter_v1", preset="complex_rot", angle=60, k_iter=3),
    "intl_mit_linalg.u05.k07": _kit("linalg_eigen_power_iter_v1", preset="oblique", angle=40, k_iter=3),
    "intl_mit_linalg.u05.k08": _kit("linalg_eigen_power_iter_v1", preset="sym_ortho", angle=35, k_iter=5),
    "intl_mit_linalg.u06.k01": _geom("u_linalg.u07.sym_spectral_ortho"),
    "intl_mit_linalg.u06.k02": _geom("u_linalg.u08.pos_def_paraboloid", k=0.5),
    "intl_mit_linalg.u06.k03": _geom("u_linalg.u08.quad_form_surface", a1=1.5, b1=0.5, c1=1.5),
    "intl_mit_linalg.u06.k04": _geom("u_linalg.u08.inertia_congruence", d1=1.0, d2=-1.0),
    "intl_mit_linalg.u06.k05": _kit("linalg_quad_conic_axes_v1", a11=2.0, a12=0.8, a22=2.0, tx_mode="congruence"),
    "intl_mit_linalg.u06.k06": _geom("u_linalg.u08.rayleigh_quotient_3d"),
    "intl_mit_linalg.u06.k07": _kit("linalg_quad_conic_axes_v1", a11=2.5, a12=1.0, a22=1.5, tx_mode="ortho"),
    "intl_mit_linalg.u07.k01": _geom("u_linalg.u10.svd_ellipsoid_pca", s1=2.8, s2=1.8),
    "intl_mit_linalg.u07.k02": _kit("linalg_transform_det_v1", mode="svd", a=1.8, b=0.6, c=0.2, d=1.1),
    "intl_mit_linalg.u07.k03": _kit("linalg_transform_det_v1", mode="svd", a=2.0, b=0.2, c=0.1, d=0.4),
    "intl_mit_linalg.u07.k04": _kit("linalg_quad_conic_axes_v1", a11=2.8, a12=0.2, a22=0.4, tx_mode="ortho"),
    "intl_mit_linalg.u07.k05": _geom("u_linalg.u10.svd_ellipsoid_pca", s1=2.6, s2=1.2),
    "intl_mit_linalg.u07.k06": _kit("linalg_quad_conic_axes_v1", a11=2.0, a12=0.5, a22=1.5, tx_mode="ortho"),
    "intl_mit_linalg.u07.k07": _kit("linalg_four_subspaces_v1", view="strang", m=3, n=3, r=2),
    "intl_mit_linalg.u08.k01": _geom("u_linalg.u10.linear_map_rot_proj", th=45.0),
    "intl_mit_linalg.u08.k02": _kit("linalg_block_matrix_inverse_v1", mode="mul", step=2),
    "intl_mit_linalg.u08.k03": _kit("linalg_transform_det_v1", mode="2d_det", a=1.0, b=1.0, c=0.0, d=1.0),
    "intl_mit_linalg.u08.k04": _geom("u_linalg.u04.basis_transition_r3", ang=50.0),
    "intl_mit_linalg.u08.k05": _kit("linalg_block_matrix_inverse_v1", mode="anti_inv", step=3),
    "intl_mit_linalg.u08.k06": _kit("linalg_block_matrix_inverse_v1", mode="mul", step=4),
    "intl_mit_linalg.u08.k07": _kit("linalg_eigen_power_iter_v1", preset="oblique", angle=25, k_iter=6),

    # ── intl_mit_prob (60 KCs) ─────────────────────────────────────────────
    "intl_mit_prob.u01.k01": _kit("math_stat_prob_tree_v1", with_replacement=True, n=4),
    "intl_mit_prob.u01.k02": _kit("math_stat_prob_tree_v1", with_replacement=True, n=3),
    "intl_mit_prob.u01.k03": _kit("math_stat_prob_tree_v1", with_replacement=False, n=5),
    "intl_mit_prob.u01.k04": _kit("math_stat_prob_tree_v1", with_replacement=True, n=5),
    "intl_mit_prob.u01.k05": _kit("math_stat_prob_tree_v1", with_replacement=False, n=6),
    "intl_mit_prob.u01.k06": _kit("math_stat_prob_tree_v1", with_replacement=False, n=4),
    "intl_mit_prob.u01.k07": _kit("prob_2d_slice_marginal_v1", mode="triangle", axis="fx", pos=0.6),
    "intl_mit_prob.u01.k08": _kit("math_stat_prob_tree_v1", with_replacement=True, n=6),
    "intl_mit_prob.u02.k01": _kit("math_stat_prob_tree_v1", with_replacement=False, n=3),
    "intl_mit_prob.u02.k02": _kit("prob_bayes_rect_v1", preset="machine_defect", prior=5.0, tpr=95.0, fpr=4.0),
    "intl_mit_prob.u02.k03": _kit("prob_bayes_rect_v1", preset="rare_disease", prior=1.0, tpr=99.0, fpr=5.0),
    "intl_mit_prob.u02.k04": _kit("prob_bayes_rect_v1", preset="spam_filter", prior=20.0, tpr=90.0, fpr=10.0),
    "intl_mit_prob.u02.k05": _kit("prob_bayes_rect_v1", preset="spam_filter", prior=15.0, tpr=92.0, fpr=8.0),
    "intl_mit_prob.u02.k06": _kit("prob_bayes_rect_v1", preset="rare_disease", prior=33.3, tpr=99.0, fpr=1.0),
    "intl_mit_prob.u02.k07": _kit("prob_bayes_rect_v1", preset="machine_defect", prior=10.0, tpr=96.0, fpr=3.0),
    "intl_mit_prob.u02.k08": _kit("prob_bayes_rect_v1", preset="spam_filter", prior=25.0, tpr=85.0, fpr=15.0),
    "intl_mit_prob.u03.k01": _kit("prob_dist_family_explorer_v1", dist="binom", p1=10.0, p2=0.5, tail="right", alpha=0.05),
    "intl_mit_prob.u03.k02": _kit("prob_dist_family_explorer_v1", dist="binom", p1=12.0, p2=0.4, tail="two", alpha=0.05),
    "intl_mit_prob.u03.k03": _kit("prob_dist_family_explorer_v1", dist="exp", p1=1.0, p2=1.0, tail="right", alpha=0.10),
    "intl_mit_prob.u03.k04": _kit("prob_dist_family_explorer_v1", dist="binom", p1=8.0, p2=0.3, tail="right", alpha=0.05),
    "intl_mit_prob.u03.k05": _kit("prob_dist_family_explorer_v1", dist="pois", p1=4.0, p2=1.0, tail="right", alpha=0.05),
    "intl_mit_prob.u03.k06": _kit("prob_expectation_variance_balance_v1", mode="discrete_balance", preset="symmetric", mu=0.0, sigma=1.0, k_sigma=2.0, rho=0.5, skew=0.0),
    "intl_mit_prob.u03.k07": _kit("prob_expectation_variance_balance_v1", mode="variance_inertia", preset="symmetric", mu=0.0, sigma=1.4, k_sigma=2.0, rho=0.5, skew=0.0),
    "intl_mit_prob.u03.k08": _kit("prob_expectation_variance_balance_v1", mode="discrete_balance", preset="skew_right", mu=0.5, sigma=1.2, k_sigma=2.0, rho=0.4, skew=0.6),
    "intl_mit_prob.u04.k01": _kit("prob_dist_family_explorer_v1", dist="norm", p1=0.0, p2=1.0, tail="left", alpha=0.05),
    "intl_mit_prob.u04.k02": _kit("prob_dist_family_explorer_v1", dist="chi2", p1=4.0, p2=1.0, tail="right", alpha=0.05),
    "intl_mit_prob.u04.k03": _kit("prob_dist_family_explorer_v1", dist="exp", p1=1.5, p2=1.0, tail="right", alpha=0.05),
    "intl_mit_prob.u04.k04": _kit("prob_dist_family_explorer_v1", dist="norm", p1=0.0, p2=1.0, tail="two", alpha=0.05),
    "intl_mit_prob.u04.k05": _kit("prob_2d_slice_marginal_v1", mode="trapezoid", axis="fx", pos=0.8),
    "intl_mit_prob.u04.k06": _kit("prob_dist_family_explorer_v1", dist="chi2", p1=6.0, p2=1.0, tail="right", alpha=0.05),
    "intl_mit_prob.u04.k07": _kit("prob_dist_family_explorer_v1", dist="t", p1=5.0, p2=1.0, tail="two", alpha=0.05),
    "intl_mit_prob.u04.k08": _kit("prob_dist_family_explorer_v1", dist="exp", p1=2.0, p2=1.0, tail="right", alpha=0.05),
    "intl_mit_prob.u05.k01": _kit("prob_2d_slice_marginal_v1", mode="rect_indep", axis="fx", pos=0.7),
    "intl_mit_prob.u05.k02": _kit("prob_2d_slice_marginal_v1", mode="triangle", axis="fy", pos=0.65),
    "intl_mit_prob.u05.k03": _kit("prob_2d_slice_marginal_v1", mode="conv_sum", axis="fx", pos=0.9),
    "intl_mit_prob.u05.k04": _kit("prob_expectation_variance_balance_v1", mode="covariance", preset="quadratic_uncorr", mu=0.0, sigma=1.0, k_sigma=2.0, rho=0.0, skew=0.0),
    "intl_mit_prob.u05.k05": _kit("prob_expectation_variance_balance_v1", mode="covariance", preset="portfolio_hedge", mu=0.0, sigma=1.2, k_sigma=2.0, rho=-0.7, skew=0.0),
    "intl_mit_prob.u05.k06": _kit("prob_expectation_variance_balance_v1", mode="moments", preset="symmetric", mu=0.0, sigma=1.0, k_sigma=2.0, rho=0.6, skew=0.2),
    "intl_mit_prob.u05.k07": _kit("prob_expectation_variance_balance_v1", mode="variance_inertia", preset="portfolio_hedge", mu=0.0, sigma=1.5, k_sigma=2.0, rho=0.5, skew=0.0),
    "intl_mit_prob.u05.k08": _kit("prob_2d_slice_marginal_v1", mode="trapezoid", axis="fy", pos=0.75),
    "intl_mit_prob.u06.k01": _kit("prob_expectation_variance_balance_v1", mode="moments", preset="skew_right", mu=0.0, sigma=1.0, k_sigma=2.0, rho=0.5, skew=0.7),
    "intl_mit_prob.u06.k02": _kit("prob_expectation_variance_balance_v1", mode="chebyshev", preset="skew_right", mu=1.0, sigma=1.0, k_sigma=2.0, rho=0.5, skew=0.5),
    "intl_mit_prob.u06.k03": _kit("prob_expectation_variance_balance_v1", mode="chebyshev", preset="symmetric", mu=0.0, sigma=1.0, k_sigma=2.5, rho=0.5, skew=0.0),
    "intl_mit_prob.u06.k04": _kit("prob_clt_sampling_sim_v1", pop="uniform", n=25, seed=7, show_theory=True),
    "intl_mit_prob.u06.k05": _kit("prob_clt_sampling_sim_v1", pop="exp_skew", n=30, seed=11, show_theory=True),
    "intl_mit_prob.u06.k06": _kit("prob_clt_sampling_sim_v1", pop="bernoulli", n=20, seed=15, show_theory=True),
    "intl_mit_prob.u06.k07": _kit("prob_clt_sampling_sim_v1", pop="bimodal", n=15, seed=9, show_theory=True),
    "intl_mit_prob.u07.k01": _kit("prob_mle_mom_estimator_v1", mode="mle_curve", dist="bernoulli", theta_true=0.6, theta_try=0.5, n_sample=25, bias="unbiased"),
    "intl_mit_prob.u07.k02": _kit("prob_mle_mom_estimator_v1", mode="criteria_target", dist="normal", theta_true=2.0, theta_try=1.6, n_sample=20, bias="unbiased"),
    "intl_mit_prob.u07.k03": _kit("prob_mle_mom_estimator_v1", mode="criteria_target", dist="normal", theta_true=2.0, theta_try=2.0, n_sample=15, bias="biased"),
    "intl_mit_prob.u07.k04": _kit("prob_ci_ht_duality_power_v1", tab="ci", conf=95, n=25, alpha=0.05, delta=0.8, seed=11),
    "intl_mit_prob.u07.k05": _kit("prob_ci_ht_duality_power_v1", tab="ht", conf=95, n=30, alpha=0.05, delta=0.8, seed=17),
    "intl_mit_prob.u07.k06": _kit("prob_ci_ht_duality_power_v1", tab="ht", conf=99, n=40, alpha=0.01, delta=1.0, seed=23),
    "intl_mit_prob.u07.k07": _kit("prob_ci_ht_duality_power_v1", tab="ht", conf=95, n=35, alpha=0.05, delta=0.6, seed=19),
    "intl_mit_prob.u08.k01": _kit("prob_mle_mom_estimator_v1", mode="mom_vs_mle", dist="bernoulli", theta_true=0.7, theta_try=0.6, n_sample=20, bias="unbiased"),
    "intl_mit_prob.u08.k02": _kit("prob_mle_mom_estimator_v1", mode="consistency", dist="normal", theta_true=2.5, theta_try=2.0, n_sample=30, bias="unbiased"),
    "intl_mit_prob.u08.k03": _kit("prob_mle_mom_estimator_v1", mode="mle_curve", dist="poisson", theta_true=3.0, theta_try=2.4, n_sample=25, bias="unbiased"),
    "intl_mit_prob.u08.k04": _geom("u_linalg.u07.matrix_power_markov", k=2.0),
    "intl_mit_prob.u08.k05": _kit("linalg_eigen_power_iter_v1", preset="oblique", angle=20, k_iter=5),
    "intl_mit_prob.u08.k06": _kit("prob_anova_regression_ols_v1", mode="ols_residuals", preset="linear_clean", slope=0.9, intercept=0.4, noise=0.4, group_gap=1.2, outlier_y=0.0, alpha_pct=5),
}


def build_payload() -> dict[str, Any]:
    all_kcs: list[dict[str, Any]] = []
    per_course: dict[str, dict[str, int]] = {}
    for course in store.list_international_courses():
        cid = str(course["course_id"])
        kcs = store.get_international_kcs(cid)
        all_kcs.extend(kcs)
        covered = sum(1 for k in kcs if k["kc_id"] in INTL_KC_BINDINGS)
        per_course[cid] = {"total": len(kcs), "bound": covered}

    ordered_bindings = {k["kc_id"]: INTL_KC_BINDINGS[k["kc_id"]] for k in all_kcs if k["kc_id"] in INTL_KC_BINDINGS}
    return {
        "schema_version": "1.0",
        "wave": "v1.1-g6",
        "summary": {
            "total_kcs": len(all_kcs),
            "bound_kcs": len(ordered_bindings),
            "courses": per_course,
        },
        "bindings": ordered_bindings,
    }


def verify_payload(payload: dict[str, Any], *, check_english_render: bool = True) -> list[str]:
    errors: list[str] = []
    bindings = payload.get("bindings")
    if not isinstance(bindings, dict):
        return ["bindings must be a dict"]

    first_82 = set(KIT_V2_TEMPLATE_IDS[:82])
    expected_ids: set[str] = set()
    for course in store.list_international_courses():
        cid = str(course["course_id"])
        kcs = store.get_international_kcs(cid)
        if not kcs:
            errors.append(f"{cid}: no KCs found")
            continue
        bound_c = sum(1 for k in kcs if k["kc_id"] in bindings)
        if bound_c / len(kcs) < 0.95:
            errors.append(f"{cid}: coverage {bound_c}/{len(kcs)} < 95%")
        expected_ids.update(k["kc_id"] for k in kcs)

    if len(expected_ids) != 280:
        errors.append(f"Expected 280 total international KCs, got {len(expected_ids)}")
    bound_total = sum(1 for kid in expected_ids if kid in bindings)
    if bound_total < 266:
        errors.append(f"Overall coverage {bound_total}/{len(expected_ids)} < 266 (95%)")
    extra_keys = set(bindings) - expected_ids
    if extra_keys:
        errors.append(f"Unknown KC ids in bindings: {sorted(extra_keys)[:5]}")

    localize_geom_fn = None
    if check_english_render:
        from deeptutor.learning.atlas.kit_v2.i18n_en import localize_geom_scene, localize_kit_html
        localize_geom_fn = localize_geom_scene
    else:
        localize_kit_html = None

    rendered_kit_cache: dict[tuple[str, str], str] = {}
    rendered_geom_cache: dict[tuple[str, str], str] = {}

    for kc_id, vb in sorted(bindings.items()):
        eng = vb.get("engine")
        if eng == "html_kit_v2":
            tid = str(vb.get("template_id") or "")
            dp = vb.get("default_params")
            if tid not in first_82:
                errors.append(f"{kc_id}: template_id {tid!r} not in KIT_V2_TEMPLATE_IDS[:82]")
                continue
            if not isinstance(dp, dict) or not dp:
                errors.append(f"{kc_id}: default_params must be non-empty dict")
                continue
            param_errs = validate_params_strict(tid, dp)
            if param_errs:
                errors.append(f"{kc_id}: invalid default_params for {tid}: {param_errs}")
                continue
            if check_english_render and localize_kit_html is not None:
                cache_key = (tid, json.dumps(dp, sort_keys=True))
                if cache_key not in rendered_kit_cache:
                    raw_html = render_visualizer_template(tid, dp, kc_id=kc_id, lang="zh")
                    loc_html = localize_kit_html(raw_html, tid)
                    if len(loc_html.encode("utf-8")) >= 65_536:
                        errors.append(f"{kc_id}: localized HTML >= 65536 B")
                    if "$" in loc_html:
                        errors.append(f"{kc_id}: bare '$' in localized HTML for {tid}")
                    visible_non_script = re.sub(r"<script\b[^>]*>[\s\S]*?</script>", "", loc_html, flags=re.IGNORECASE)
                    visible_non_script = re.sub(r"<style\b[^>]*>[\s\S]*?</style>", "", visible_non_script, flags=re.IGNORECASE)
                    visible_text = re.sub(r"<[^>]+>", " ", visible_non_script)
                    cjk_hits = _CJK_RE.findall(visible_text)
                    if cjk_hits:
                        errors.append(f"{kc_id} ({tid}): residual CJK in visible text: {cjk_hits[:5]}")
                    rendered_kit_cache[cache_key] = loc_html
        elif eng == "lucern_geom_v1":
            sid = str(vb.get("scene_id") or "")
            ov = vb.get("param_overrides")
            sc = get_geom_scene(sid)
            if sc is None:
                errors.append(f"{kc_id}: unknown scene_id {sid!r}")
                continue
            if ov is not None and not isinstance(ov, dict):
                errors.append(f"{kc_id}: param_overrides must be dict or None")
                continue
            if check_english_render and localize_geom_fn is not None:
                cache_key = (sid, json.dumps(ov or {}, sort_keys=True))
                if cache_key not in rendered_geom_cache:
                    loc_sc = localize_geom_fn(sc)
                    sc_errs = validate_geom_scene(loc_sc)
                    if sc_errs:
                        errors.append(f"{kc_id} ({sid}): localized scene invalid: {sc_errs[:3]}")
                        continue
                    geom_html = render_geom_scene_html(loc_sc, overrides=ov, kc_id=kc_id, lang="en")
                    if len(geom_html.encode("utf-8")) >= 65_536:
                        errors.append(f"{kc_id} ({sid}): geom HTML >= 65536 B")
                    if "$" in geom_html:
                        errors.append(f"{kc_id} ({sid}): bare '$' in geom HTML")
                    rendered_geom_cache[cache_key] = geom_html
        else:
            errors.append(f"{kc_id}: invalid engine {eng!r}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or verify intl_bindings.json")
    parser.add_argument("--verify-only", action="store_true", help="Verify existing intl_bindings.json without writing")
    parser.add_argument("--skip-i18n-check", action="store_true", help="Skip i18n_en render validation (bootstrap only)")
    args = parser.parse_args()

    payload = build_payload()
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    if args.verify_only:
        if not _OUT_PATH.is_file():
            print(f"ERROR: {_OUT_PATH} does not exist", file=sys.stderr)
            return 1
        existing_raw = _OUT_PATH.read_text(encoding="utf-8")
        if existing_raw != serialized:
            print("ERROR: intl_bindings.json differs from deterministic generator output", file=sys.stderr)
            return 1
        errs = verify_payload(payload, check_english_render=not args.skip_i18n_check)
        if errs:
            print("ERROR: verification failed:\n  " + "\n  ".join(errs[:20]), file=sys.stderr)
            return 1
        print(
            f"OK: intl_bindings.json verified ({payload['summary']['bound_kcs']}/{payload['summary']['total_kcs']} KCs = 100.0%)"
        )
        return 0

    errs = verify_payload(payload, check_english_render=not args.skip_i18n_check)
    if errs:
        print("ERROR: generated payload failed validation:\n  " + "\n  ".join(errs[:20]), file=sys.stderr)
        return 1
    _OUT_PATH.write_text(serialized, encoding="utf-8")
    print(f"Wrote {_OUT_PATH} ({payload['summary']['bound_kcs']}/{payload['summary']['total_kcs']} KCs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
