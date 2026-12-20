"""Extra 15 Kit v2 interactive science labs lazy facade (indices 64..78)."""

from __future__ import annotations

from collections.abc import Callable
import importlib
from typing import Any

from .kit_v2.registry import EXTRA_15_TEMPLATE_IDS

_EXTRA_15_SPECS: tuple[tuple[str, str, str], ...] = (
    ("ucalc_deriv_tangent_mvt_v1", "u_calc_b", "_build_ucalc_deriv_tangent_mvt"),
    ("ucalc_antideriv_ftc_area_v1", "u_calc_b", "_build_ucalc_antideriv_ftc_area"),
    ("ucalc_ode_slope_field_v1", "u_calc_b", "_build_ucalc_ode_slope_field"),
    ("ucalc_space_surface_quadric_v1", "u_calc_fields", "_build_ucalc_space_surface_quadric"),
    ("ucalc_multivar_tangent_extrema_v1", "u_calc_fields", "_build_ucalc_multivar_tangent_extrema"),
    ("ucalc_series_convergence_radius_v1", "u_calc_b", "_build_ucalc_series_convergence_radius"),
    ("linalg_det_cofactor_volume_v1", "u_linalg", "_build_linalg_det_cofactor_volume"),
    ("linalg_block_matrix_inverse_v1", "u_linalg", "_build_linalg_block_matrix_inverse"),
    ("linalg_gram_schmidt_proj_v1", "u_linalg", "_build_linalg_gram_schmidt_proj"),
    ("phys_j_motion_st_vt_graph_v1", "j_phys", "_build_phys_j_motion_st_vt_graph"),
    ("phys_j_energy_work_pulley_v1", "j_phys", "_build_phys_j_energy_work_pulley"),
    ("phys_j_em_motor_generator_v1", "j_phys", "_build_phys_j_em_motor_generator"),
    ("jchem_atom_ion_valence_v1", "j_chem", "_build_jchem_atom_ion_valence"),
    ("jchem_combustion_carbon_cycle_v1", "j_chem", "_build_jchem_combustion_carbon_cycle"),
    ("jchem_separation_inference_flow_v1", "j_chem", "_build_jchem_separation_inference_flow"),
)


def _lazy_extra_builder(
    mod_name: str,
    fn_name: str,
    doc_fn: Callable[..., str],
) -> Callable[[dict[str, Any]], str]:
    def _builder(params: dict[str, Any]) -> str:
        mod = importlib.import_module(f"deeptutor.learning.atlas.kit_v2.subjects.{mod_name}")
        fn = getattr(mod, fn_name)
        return fn(params, doc_fn=doc_fn)

    return _builder


def build_extra_15_builders(
    doc_fn: Callable[..., str],
) -> dict[str, Callable[[dict[str, Any]], str]]:
    """Return lazy builders for all 15 extra Kit v2 templates bound to `doc_fn`."""
    return {
        tid: _lazy_extra_builder(mod_name, fn_name, doc_fn)
        for tid, mod_name, fn_name in _EXTRA_15_SPECS
    }


__all__ = [
    "EXTRA_15_TEMPLATE_IDS",
    "build_extra_15_builders",
]
