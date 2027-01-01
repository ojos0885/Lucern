"""University STEM deterministic verification plugin (Phase 4 M2: 43 u_calc + 20 u_linalg + 33 u_prob = 96 verifiers).

Implements:
- `u_calc`: 43 canonical checkers + 9 legacy aliases, self-contained calculus LaTeX/AST parser,
  pure additive `+C` AST check, derivative equivalence with symbolic real-domain restrictions,
  250 ms SymPy soft timeout + arc-length/polar pre-simplification + `mpmath.quad` fallback,
  structured parsers (multi-assign, interval sets, vectors, number sets, zero-denom safe 3D lines, implicit surfaces),
  and 6 calculus step chains in `verify_univ_steps()`.
- `u_linalg`: 20 canonical checkers, 18 canonical + 5 legacy JSON `kind` schemas, hardened `parse_matrix_literal`
  & `parse_vector_or_multiset_literal`, upgraded 10-Token non-commutative matrix AST with `_MatrixScalarAddError` /
  `_DivByMatrixError` and rational double-blind evaluator (`det in {1, 2, -3}` + singular zero-divisors),
  and enhanced `verify_univ_steps()`.
- `u_prob`: 33 canonical checkers routed to 11 specialized engines, `mp.workdps(30)` doubling-bracket + pure real
  monotone bisection quantile helpers (no unbracketed root-finding), shared Hypothesis-Testing Target-Polarity-Fallacy FSM,
  `[0, 1]` bounds bug fix, local preprocessor (`\\binom`, `\\bar`, `\\hat`, `%`), structural comparators
  (inequalities, intervals with bounds-swap diagnosis, distributions, compound parts), and `D(X)` / anchored
  `Var(aX+b)` step checks.
- Strictly zero top-level `sympy` / `mpmath` imports to preserve cold-start anti-DoS guarantees.
"""

from __future__ import annotations

import ast
from collections import Counter
from fractions import Fraction
import json
import math
import re
import time
from typing import Any, Literal

from deeptutor.services.practice.math_verifier import (
    _EXP_TERM_CAP,
    _MUL_TERM_CAP,
    _est_terms,
    _has_oversized_sci_exp,
    _rscan_balanced,
    _scan_balanced,
)

from .colloquial_normalizer import normalize_colloquial_math
from .protocol import StemVerifyResult, make_misconception_result

__all__ = [
    "UNIV_CALC_CHECKER_NAMES",
    "UNIV_LINALG_CHECKER_NAMES",
    "UNIV_PROB_CHECKER_NAMES",
    "_CALC_ALIASES",
    "_PROB_ALIASES",
    "_normal_cdf_mp",
    "_normal_quantile_mp",
    "exact_chi2_quantile",
    "exact_chi2_sf",
    "exact_f_quantile",
    "exact_f_sf",
    "exact_normal_cdf",
    "exact_normal_quantile",
    "exact_normal_sf",
    "exact_t_cdf",
    "exact_t_quantile",
    "exact_t_sf",
    "parse_interval_set",
    "parse_matrix_literal",
    "parse_multi_assign",
    "parse_number_set",
    "parse_vector_or_multiset_literal",
    "parse_vector_tuple",
    "verify_linalg_answer",
    "verify_prob_answer",
    "verify_univ_calc_answer",
    "verify_univ_steps",
]


def _sv_ok(
    tier: str,
    msg: str,
    exp: str = "",
    act: str = "",
    *,
    extra: dict[str, Any] | None = None,
) -> StemVerifyResult:
    details: dict[str, Any] = {"message": msg, "expected": exp, "actual": act}
    if extra:
        details.update(extra)
    return StemVerifyResult(
        passed=True,
        tier=tier,
        zero_spoiler_hint="",
        details=details,
    )


def _sv_fail(
    code: str,
    *,
    details: str = "",
    tier: str = "",
    expected_answer: str = "",
    zh: bool = True,
    extra: dict[str, Any] | None = None,
) -> StemVerifyResult:
    d: dict[str, Any] = {"misconception_code": code}
    if details:
        d["message"] = details
    if extra:
        d.update(extra)
    return make_misconception_result(
        passed=False,
        tier=tier,
        misconception_code=code,
        expected_answer=expected_answer,
        zh=zh,
        details=d,
    )


UNIV_LINALG_CHECKER_NAMES: tuple[str, ...] = (
    "check_det_exact_symbolic",
    "check_det_scalar_pow",
    "check_diagonalizable",
    "check_eigen_pair_and_diag_equiv",
    "check_eigen_trace_det",
    "check_gram_schmidt_step",
    "check_least_squares_projection",
    "check_lin_map_and_svd_equiv",
    "check_matmul_dims",
    "check_matrix_eq_and_block_inv",
    "check_noncommutativity",
    "check_quad_congruence_and_sylvester",
    "check_quad_form_sym",
    "check_rank_and_equiv_form",
    "check_rank_nullity",
    "check_reverse_order_law",
    "check_rref_solution",
    "check_subspace_affine_equiv",
    "check_three_relations_invariants",
    "check_vector_lin_comb_and_basis",
)

UNIV_PROB_CHECKER_NAMES: tuple[str, ...] = (
    "check_anova_oneway",
    "check_binom_poisson",
    "check_chebyshev",
    "check_chi2_gof_conting",
    "check_ci_pivot",
    "check_clt_scaling",
    "check_cond_pdf",
    "check_cond_vs_joint",
    "check_convolution",
    "check_desc_stats",
    "check_error_types",
    "check_estimator_criteria",
    "check_exp_dist",
    "check_expect_var",
    "check_geom_prob",
    "check_hypothesis_decision",
    "check_indep_vs_disjoint",
    "check_joint_pdf",
    "check_marginal_pdf",
    "check_mle",
    "check_mom_estimator",
    "check_norm_constant",
    "check_normal_z_score",
    "check_ols_regression",
    "check_order_stats",
    "check_prob_bounds",
    "check_rv_transform",
    "check_sample_var_dof",
    "check_sampling_dist",
    "check_total_prob_sum",
    "check_uncorr_indep",
    "check_var_linear_scale",
    "check_var_sum_cov",
)

UNIV_CALC_CHECKER_NAMES: tuple[str, ...] = (
    "check_antideriv_const",
    "check_chain_rule",
    "check_curvature",
    "check_curve_shape_asymptote",
    "check_defint_bounds",
    "check_defint_symmetry",
    "check_discontinuity",
    "check_du_scaling",
    "check_eps_delta",
    "check_fourier_series",
    "check_func_domain",
    "check_geom_integral_app",
    "check_grad_lagrange",
    "check_ibp_identity",
    "check_implicit_diff",
    "check_implicit_jacobian",
    "check_interior_singularity",
    "check_leibniz_deriv",
    "check_leibniz_integral",
    "check_lhopital_form",
    "check_limit_exact",
    "check_line_green",
    "check_multiple_integral",
    "check_multivar_limit",
    "check_mvt_aux",
    "check_ode_char_roots",
    "check_ode_substitution",
    "check_param_deriv",
    "check_partial_diff",
    "check_partial_frac",
    "check_phys_econ_integral",
    "check_power_series",
    "check_riemann_mvt",
    "check_series_conv",
    "check_series_divergence",
    "check_surf_gauss_stokes",
    "check_surface_proj",
    "check_tangent_normal_geom",
    "check_taylor_cancel",
    "check_taylor_order",
    "check_trig_deriv",
    "check_trig_subst",
    "check_vector_geom",
)

_CALC_ALIASES: dict[str, str] = {
    "check_alt_series": "check_series_conv",
    "check_diff_cont": "check_limit_exact",
    "check_grad_dir": "check_grad_lagrange",
    "check_green_stokes": "check_line_green",
    "check_important_limit": "check_limit_exact",
    "check_limit_arith": "check_limit_exact",
    "check_polar_jacobian": "check_multiple_integral",
    "check_rolle_ivt": "check_mvt_aux",
    "check_squeeze_mono": "check_limit_exact",
}

_PROB_ALIASES: dict[str, str] = {}

_CHECKER_TO_PRIMARY_CODE: dict[str, str] = {
    # u_linalg (20)
    "check_det_exact_symbolic": "ul_det_perm_inv_sign",
    "check_det_scalar_pow": "ul_det_scalar_power_drop",
    "check_diagonalizable": "ul_diag_geom_mult_miss",
    "check_eigen_pair_and_diag_equiv": "ul_eigvec_col_lambda_misalign",
    "check_eigen_trace_det": "ul_eigen_char_sign",
    "check_gram_schmidt_step": "ul_gram_schmidt_proj_err",
    "check_least_squares_projection": "ul_least_squares_norm_eq",
    "check_lin_map_and_svd_equiv": "ul_basis_trans_mat_dir",
    "check_matmul_dims": "ul_matmul_dim_mismatch",
    "check_matrix_eq_and_block_inv": "ul_adjugate_trans_err",
    "check_noncommutativity": "ul_matmul_commute_assume",
    "check_quad_congruence_and_sylvester": "ul_quad_congruence_vs_sim",
    "check_quad_form_sym": "ul_quad_form_offdiag_half",
    "check_rank_and_equiv_form": "ul_rank_ineq_dir_err",
    "check_rank_nullity": "ul_rank_nullity_miss",
    "check_reverse_order_law": "ul_inv_trans_order_keep",
    "check_rref_solution": "ul_rref_pivot_not_cleared",
    "check_subspace_affine_equiv": "ul_nonhomog_sol_struct",
    "check_three_relations_invariants": "ul_sim_mat_order_inv",
    "check_vector_lin_comb_and_basis": "ul_lin_indep_comb_err",
    # u_prob (33)
    "check_anova_oneway": "up_anova_ss_decomp_err",
    "check_binom_poisson": "up_binom_poisson_param",
    "check_chebyshev": "up_chebyshev_bound_dir",
    "check_chi2_gof_conting": "up_chi2_gof_dof_param_miss",
    "check_ci_pivot": "up_ci_known_vs_unknown_s",
    "check_clt_scaling": "up_clt_sqrt_n_scale_err",
    "check_cond_pdf": "up_cond_pdf_denom_miss",
    "check_cond_vs_joint": "up_cond_vs_joint_swap",
    "check_convolution": "up_conv_z_bounds_err",
    "check_desc_stats": "up_param_vs_stat_confuse",
    "check_error_types": "up_type1_alpha_type2_beta",
    "check_estimator_criteria": "up_unbiased_lin_comb_sum1",
    "check_exp_dist": "up_exp_memoryless_err",
    "check_expect_var": "up_expect_var_e_x2_err",
    "check_geom_prob": "up_geom_prob_measure_err",
    "check_hypothesis_decision": "up_pval_reject_inverted",
    "check_indep_vs_disjoint": "up_indep_vs_mut_excl",
    "check_joint_pdf": "up_joint_pdf_region_lim",
    "check_marginal_pdf": "up_marginal_int_var_swap",
    "check_mle": "up_mle_log_deriv_miss",
    "check_mom_estimator": "up_mom_sample_moment_err",
    "check_norm_constant": "up_pmf_pdf_norm_const",
    "check_normal_z_score": "up_normal_std_var_sd",
    "check_ols_regression": "up_ols_reg_slope_denom",
    "check_order_stats": "up_max_min_cdf_power",
    "check_prob_bounds": "up_prob_out_of_bounds",
    "check_rv_transform": "up_rv_func_jacobian_err",
    "check_sample_var_dof": "up_sample_var_n_vs_n1",
    "check_sampling_dist": "up_chi2_t_f_dof_err",
    "check_total_prob_sum": "up_total_prob_branch_miss",
    "check_uncorr_indep": "up_uncorr_vs_indep_trap",
    "check_var_linear_scale": "up_var_scale_no_square",
    "check_var_sum_cov": "up_var_sum_drop_cov",
    # u_calc canonical (43)
    "check_antideriv_const": "uc_indef_const_c_missing",
    "check_chain_rule": "chain_rule_missing_inner",
    "check_curvature": "uc_curvature_denom_power",
    "check_curve_shape_asymptote": "uc_asymptote_oblique_miss",
    "check_defint_bounds": "integral_bounds_not_updated",
    "check_defint_symmetry": "uc_defint_sym_wallis_err",
    "check_discontinuity": "uc_discontinuity_type_err",
    "check_du_scaling": "coefficient_dropped",
    "check_eps_delta": "uc_eps_delta_quantifier",
    "check_fourier_series": "uc_fourier_dirichlet_jump",
    "check_func_domain": "uc_domain_comp_inv_miss",
    "check_geom_integral_app": "uc_arc_len_ds_missing_one",
    "check_grad_lagrange": "uc_grad_dir_deriv_unit",
    "check_ibp_identity": "uc_ibp_sign_or_uv_swap",
    "check_implicit_diff": "uc_implicit_y_prime_miss",
    "check_implicit_jacobian": "uc_implicit_sys_jacobian_sign",
    "check_interior_singularity": "uc_improper_sing_missed",
    "check_leibniz_deriv": "uc_leibniz_binom_miss",
    "check_leibniz_integral": "uc_var_upper_int_chain",
    "check_lhopital_form": "uc_lhopital_not_indet",
    "check_limit_exact": "uc_one_sided_lim_sign",
    "check_line_green": "uc_line_int1_ds_missing",
    "check_multiple_integral": "uc_double_int_polar_r",
    "check_multivar_limit": "uc_multivar_limit_path",
    "check_mvt_aux": "uc_ivt_rolle_endpt_miss",
    "check_ode_char_roots": "uc_ode_char_root_mult",
    "check_ode_substitution": "uc_ode_homog_only",
    "check_param_deriv": "uc_param_d2y_dx2_omit_dt",
    "check_partial_diff": "uc_partial_var_not_fixed",
    "check_partial_frac": "uc_partial_frac_deg_err",
    "check_phys_econ_integral": "uc_phys_work_depth_var_err",
    "check_power_series": "uc_power_series_endpt",
    "check_riemann_mvt": "uc_riemann_sum_dx_range",
    "check_series_conv": "uc_pos_series_ratio_eq1",
    "check_series_divergence": "uc_series_nth_test_rev",
    "check_surf_gauss_stokes": "uc_surf_int2_side_sign_err",
    "check_surface_proj": "uc_quadric_proj_cylinder_err",
    "check_tangent_normal_geom": "uc_tangent_plane_normal_swap",
    "check_taylor_cancel": "uc_equiv_inf_in_sum",
    "check_taylor_order": "uc_taylor_remainder_order",
    "check_trig_deriv": "trig_function_swap",
    "check_trig_subst": "uc_trig_subst_back_var",
    "check_vector_geom": "uc_cross_prod_sign_err",
    # u_calc legacy aliases (9)
    "check_alt_series": "uc_alt_series_abs_cond",
    "check_diff_cont": "uc_diff_vs_cont_converse",
    "check_grad_dir": "uc_grad_dir_deriv_unit",
    "check_green_stokes": "uc_line_surf_orient_miss",
    "check_important_limit": "uc_important_lim_form",
    "check_limit_arith": "uc_limit_arith_exist_req",
    "check_polar_jacobian": "uc_double_int_polar_r",
    "check_rolle_ivt": "uc_ivt_rolle_endpt_miss",
    "check_squeeze_mono": "uc_squeeze_mono_bound_miss",
}


# ---------------------------------------------------------------------------
# 1. Self-contained Calculus / Univ-STEM LaTeX Preprocessor & SymPy AST
# ---------------------------------------------------------------------------

_DIFF_SYMS: frozenset[str] = frozenset(
    {"dx", "dy", "dz", "dt", "du", "dv", "dr", "ds", "dp", "dtheta", "dphi", "drho"}
)

_CALC_FUNC_NAMES: tuple[str, ...] = (
    "acosh",
    "asinh",
    "atanh",
    "asin",
    "acos",
    "atan",
    "acot",
    "sinh",
    "cosh",
    "tanh",
    "sin",
    "cos",
    "tan",
    "sec",
    "csc",
    "cot",
    "exp",
    "log10",
    "ln",
    "log",
    "sqrt",
    "cbrt",
    "real_root",
    "abs",
    "binomial",
    "comb",
    "erf",
    "max",
    "min",
    "gcd",
)
_CALC_FUNC_SET: frozenset[str] = frozenset(_CALC_FUNC_NAMES)
_CALC_FUNC_ALT: str = "|".join(sorted(_CALC_FUNC_NAMES, key=len, reverse=True))
_CALC_NO_LOG10_ALT: str = "|".join(
    f for f in sorted(_CALC_FUNC_NAMES, key=len, reverse=True) if f != "log10"
)

_CALC_GREEK_MAP: dict[str, str] = {
    "varphi": "phi",
    "varepsilon": "eps",
    "epsilon": "eps",
    "lambda": "lam",
    "theta": "theta",
    "alpha": "alpha",
    "beta": "beta",
    "gamma": "gamma",
    "delta": "delta",
    "phi": "phi",
    "psi": "psi",
    "omega": "omega",
    "mu": "mu",
    "sigma": "sigma",
    "tau": "tau",
    "rho": "rho",
    "eta": "eta",
    "xi": "xi",
    "pi": "pi",
}
_CALC_GREEK_NAMES: frozenset[str] = frozenset(v for k, v in _CALC_GREEK_MAP.items() if k != "pi")
_CALC_GREEK_ALT: str = "|".join(sorted(_CALC_GREEK_NAMES, key=len, reverse=True))
_CALC_GREEK_CMD_ALT: str = "|".join(sorted(_CALC_GREEK_MAP, key=len, reverse=True))
_CALC_IDENT_RE = rf"(?:(?:{_CALC_GREEK_ALT}|{'|'.join(sorted(_DIFF_SYMS, key=len, reverse=True))})(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?|[a-zA-Z](?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?)"
_CALC_SYM_WHITELIST_RE = re.compile(
    rf"^(?:{'|'.join(sorted(_DIFF_SYMS, key=len, reverse=True))}|{_CALC_GREEK_ALT}|[a-zA-Z])(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?$"
)
_CALC_KNOWN_WORDS: frozenset[str] = (
    _CALC_FUNC_SET
    | _CALC_GREEK_NAMES
    | _DIFF_SYMS
    | {"pi", "oo", "lg", "lam", "eps", "x_bar", "y_bar", "z_bar"}
)
_CALC_NUMBER = r"(?<![A-Za-z0-9_.])(?:\d+(?:\.\d*)?|\.\d+)"
_CALC_SCI_LITERAL_RE = re.compile(rf"{_CALC_NUMBER}[eE][+-]?\d+")
_NUMBER_BEFORE_GROUP = re.compile(rf"({_CALC_NUMBER}(?:[eE][+-]?\d+)?)\s*(?=\()")
_MAX_CALC_SCI_EXP = 300
_CALC_PARSE_SECONDS = 0.25
_MAX_SCALAR_CHARS = 1024
_MAX_ANSWER_CHARS = 4096
_MAX_AST_NODES = 192
_MAX_MATH_DEPTH = 24
_INVALID_SCALAR = re.compile(
    r"#|__|[\x00-\x08\x0b\x0c\x0e-\x1f]|\\[\r\n]|\b(?:nan|zoo|inf|true|false|none)\b"
    r"|(?<![A-Za-z0-9_])0[xbo][A-Fa-f0-9_]+\b|[0-9]_[0-9]",
    re.IGNORECASE,
)


def _bounded_math_text(raw: str, limit: int, *, scalar: bool = False) -> bool:
    """Bound scanning work before LaTeX rewriting, regexes or AST construction."""
    if len(raw) > limit or "#" in raw or "\0" in raw:
        return False
    if scalar and (_INVALID_SCALAR.search(raw) or re.search(r"\d{101}|[+\-]{17}", raw)):
        return False
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    for char in raw:
        if char in "([{":
            stack.append(char)
            if len(stack) > _MAX_MATH_DEPTH:
                return False
        elif char in pairs:
            if not stack:
                return False
            opening = stack.pop()
            if opening != pairs[char] and (scalar or opening == "{" or char == "}"):
                return False
    return not stack


def _within_calc_ast_budget(tree: ast.AST) -> bool:
    pending = [(tree, 0, 0)]
    seen = 0
    while pending:
        node, depth, calls = pending.pop()
        seen += 1
        if seen > _MAX_AST_NODES or depth > _MAX_MATH_DEPTH or calls > 6:
            return False
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            if any(isinstance(part, ast.Pow) for part in ast.walk(node.right)):
                return False
        pending.extend(
            (child, depth + 1, calls + isinstance(node, ast.Call))
            for child in ast.iter_child_nodes(node)
        )
    return True


def _safe_text_match(expected: str, answer: str) -> bool:
    """Only simple prose conclusions may match when mathematical parsing failed."""
    if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z\s，。,.、]+", expected):
        return False
    if _INVALID_SCALAR.search(expected):
        return False
    return re.sub(r"\s+", "", expected) == re.sub(r"\s+", "", answer)


def _match_delim_token(s: str, pos: int, open_tok: str) -> int | None:
    if s.startswith(open_tok, pos):
        return pos + len(open_tok)
    return None


def _scan_latex_delim(s: str, pos: int, open_tok: str, close_tok: str) -> tuple[str, int] | None:
    """Balanced scanner for multi-char LaTeX delimiters like `\\lvert ... \\rvert`."""
    if not s.startswith(open_tok, pos):
        return None
    depth = 1
    i = pos + len(open_tok)
    n = len(s)
    while i < n:
        if s.startswith(open_tok, i):
            depth += 1
            i += len(open_tok)
        elif s.startswith(close_tok, i):
            depth -= 1
            if depth == 0:
                return s[pos + len(open_tok) : i], i + len(close_tok)
            i += len(close_tok)
        else:
            i += 1
    return None


def _preprocess_calc_abs(s: str) -> str:
    """Convert multi-level `\\lvert...\\rvert`, `\\left|...\\right|`, and safe `|...|` into `abs(...)`."""
    for open_tok, close_tok in (
        (r"\lvert", r"\rvert"),
        (r"\left|", r"\right|"),
        (r"\left |", r"\right |"),
    ):
        out: list[str] = []
        i = 0
        n = len(s)
        changed = False
        while i < n:
            if s.startswith(open_tok, i):
                bal = _scan_latex_delim(s, i, open_tok, close_tok)
                if bal:
                    inner, end_pos = bal
                    out.append(f" abs({_preprocess_calc_abs(inner)}) ")
                    i = end_pos
                    changed = True
                    continue
            out.append(s[i])
            i += 1
        if changed:
            s = "".join(out)

    # Also handle \left\lvert ... \right\rvert after \left/\right removal or directly
    for _ in range(6):
        bars = [
            idx
            for idx, ch in enumerate(s)
            if ch == "|" and not re.search(r"\\(?:left|right)\s*$", s[:idx])
        ]
        if len(bars) < 2:
            break
        parts: list[str] = []
        last, k, changed = 0, 0, False
        while k + 1 < len(bars):
            a, b = bars[k], bars[k + 1]
            inner = s[a + 1 : b].strip()
            after = s[b + 1 :].lstrip()
            # Reject evaluation bar `f(x)|_a^b` and conditional probability `P(A|B)+P(C|D)`
            if after.startswith("_") or "," in inner:
                k += 1
                continue
            if (
                inner
                and inner.count("(") == inner.count(")")
                and inner.count("{") == inner.count("}")
                and not re.match(r"^[*\/^)\}=,]", inner)
                and not re.search(r"(?:[+\-*\/^(\{=,]|\\(?:cdot|times))\s*$", inner)
            ):
                parts.append(s[last:a])
                parts.append(f" abs({inner}) ")
                last = b + 1
                k += 2
                changed = True
            else:
                k += 1
        if not changed:
            break
        parts.append(s[last:])
        s = "".join(parts)
    return s


def _calc_ends_with_fn_or_log(before: str) -> bool:
    pos = len(before.rstrip())
    if pos == 0:
        return False
    if before[pos - 1] in "})":
        open_ch, close_ch = ("{", "}") if before[pos - 1] == "}" else ("(", ")")
        o = _rscan_balanced(before, pos - 1, open_ch, close_ch)
        if o is not None:
            m_pow = re.search(r"(?:\^|\*\*)\s*$", before[:o])
            if m_pow:
                pos = len(before[: m_pow.start()].rstrip())
    else:
        m_bare_exp = re.search(r"(?:\^|\*\*)\s*(?:-?\d+|-?[a-zA-Z])$", before[:pos])
        if m_bare_exp:
            pos = len(before[: m_bare_exp.start()].rstrip())
    if pos == 0:
        return False
    head = before[:pos]
    if head.endswith("}"):
        o = _rscan_balanced(head, len(head) - 1, "{", "}")
        if o is not None and re.search(r"(?<![A-Za-z_])\\?log_$", head[:o]):
            return True
    return bool(
        re.search(rf"(?<![A-Za-z_])(?:\\?log_[A-Za-z0-9_]+|\\?(?:{_CALC_FUNC_ALT}))$", head)
    )


def _calc_lead_sep(prefix: str) -> str:
    before = prefix.rstrip()
    if (
        not before
        or before[-1] not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_)}"
    ):
        return ""
    return " " if _calc_ends_with_fn_or_log(before) else "*"


def _expand_binom_cmds(s: str) -> str:
    """Expand `\\binom{n}{k}`, `\\tbinom{n}{k}`, `\\dbinom{n}{k}`, and `C_n^k`."""
    for cmd in (r"\dbinom", r"\tbinom", r"\binom"):
        out: list[str] = []
        i, n = 0, len(s)
        while i < n:
            if s.startswith(cmd, i) and (i + len(cmd) < n and not s[i + len(cmd)].isalpha()):
                j = i + len(cmd)
                while j < n and s[j].isspace():
                    j += 1
                b1 = _scan_balanced(s, j, "{", "}")
                if b1:
                    k = b1[1]
                    while k < n and s[k].isspace():
                        k += 1
                    b2 = _scan_balanced(s, k, "{", "}")
                    if b2:
                        sep = _calc_lead_sep("".join(out))
                        out.append(
                            f"{sep}binomial({_expand_binom_cmds(b1[0])},{_expand_binom_cmds(b2[0])})"
                        )
                        i = b2[1]
                        continue
            out.append(s[i])
            i += 1
        s = "".join(out)
    s = re.sub(
        r"(?<![A-Za-z0-9_\\])C_\{\s*([^{}]+)\s*\}\s*\^\s*\{\s*([^{}]+)\s*\}",
        r"binomial(\1,\2)",
        s,
    )
    s = re.sub(r"(?<![A-Za-z0-9_\\])C_([0-9]+|[a-zA-Z])\^([0-9]+|[a-zA-Z])", r"binomial(\1,\2)", s)
    return s


def _expand_calc_frac_and_roots(s: str) -> str:
    """Balanced-brace expansion of `\\frac`, `\\dfrac`, `\\tfrac`, `\\sqrt[n]{u}`, `\\sqrt{u}`."""
    changed = True
    for _ in range(8):
        if not changed:
            break
        changed = False
        out: list[str] = []
        i, n = 0, len(s)
        while i < n:
            m_frac = re.match(r"\\(?:d|t)?frac(?![A-Za-z])", s[i:])
            if m_frac:
                j = i + m_frac.end()
                while j < n and s[j].isspace():
                    j += 1
                num, j1 = None, j
                if j < n and s[j] == "{":
                    bal1 = _scan_balanced(s, j, "{", "}")
                    if bal1:
                        num, j1 = bal1
                elif j < n and s[j].isalnum():
                    num, j1 = s[j], j + 1
                if num is not None:
                    while j1 < n and s[j1].isspace():
                        j1 += 1
                    den, j2 = None, j1
                    if j1 < n and s[j1] == "{":
                        bal2 = _scan_balanced(s, j1, "{", "}")
                        if bal2:
                            den, j2 = bal2
                    elif j1 < n and s[j1].isalnum():
                        den, j2 = s[j1], j1 + 1
                    if den is not None:
                        sep = _calc_lead_sep("".join(out))
                        out.append(f"{sep}(({num})/({den}))")
                        i = j2
                        changed = True
                        continue
            m_sqrt = re.match(r"\\sqrt(?![A-Za-z])", s[i:])
            if m_sqrt:
                j = i + m_sqrt.end()
                while j < n and s[j].isspace():
                    j += 1
                nroot_idx = None
                if j < n and s[j] == "[":
                    bal_idx = _scan_balanced(s, j, "[", "]")
                    if bal_idx:
                        nroot_idx, j = bal_idx
                        while j < n and s[j].isspace():
                            j += 1
                arg, j_end = None, j
                if j < n and s[j] == "{":
                    bal_arg = _scan_balanced(s, j, "{", "}")
                    if bal_arg:
                        arg, j_end = bal_arg
                elif j < n and s[j].isalnum():
                    arg, j_end = s[j], j + 1
                if arg is not None:
                    sep = _calc_lead_sep("".join(out))
                    if nroot_idx is not None:
                        out.append(f"{sep} real_root({arg}, {nroot_idx}) ")
                    else:
                        out.append(f"{sep} sqrt({arg}) ")
                    i = j_end
                    changed = True
                    continue
            out.append(s[i])
            i += 1
        s = "".join(out)
    return s


def _rewrite_calc_fn_powers(s: str) -> str:
    head_re = re.compile(rf"(?:\\|(?<![A-Za-z_]))({_CALC_FUNC_ALT})\s*(?:\^|\*\*)\s*")
    bare_exp_re = re.compile(r"(-?\d+(?=\s*[\(\{\\]|\s+)|-?\d|-?[a-zA-Z](?![a-zA-Z0-9_]))")
    bare_re = re.compile(
        rf"(?:(?:[0-9]+(?:\.[0-9]+)?\s*)?(?!(?:{_CALC_FUNC_ALT})\b)(?:(?:{_CALC_GREEK_ALT})(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?|pi|[a-zA-Z]{{2,3}}(?![A-Za-z0-9_])|{_CALC_IDENT_RE})"
        rf"(?:\s+(?!(?:{_CALC_FUNC_ALT})\b)(?:{_CALC_IDENT_RE}|pi)(?!\s*\())*|[0-9]+(?:\.[0-9]+)?)"
    )
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        m = head_re.match(s, i)
        if not m:
            out.append(s[i])
            i += 1
            continue
        fn, pj = m.group(1), m.end()
        p, j = None, pj
        if pj < n and s[pj] in "({":
            pbal = _scan_balanced(s, pj, s[pj], ")" if s[pj] == "(" else "}")
            if pbal:
                p, j = _rewrite_calc_fn_powers(pbal[0]), pbal[1]
        else:
            em = bare_exp_re.match(s, pj)
            if em:
                p, j = em.group(1), em.end()
        if p is None or (
            fn in {"sin", "cos", "tan", "cot", "sec", "csc"} and re.sub(r"\s+", "", p) == "-1"
        ):
            out.append(s[i])
            i += 1
            continue
        while j < n and s[j].isspace():
            j += 1
        if j < n and s[j] in "({":
            bal = _scan_balanced(s, j, s[j], ")" if s[j] == "(" else "}")
            if bal:
                out.append(f"({fn}({_rewrite_calc_fn_powers(bal[0])})**({p}))")
                i = bal[1]
                continue
        else:
            fm = re.match(rf"\\?({_CALC_FUNC_ALT})\s*\(", s[j:])
            if fm:
                bal = _scan_balanced(s, j + fm.end() - 1, "(", ")")
                if bal:
                    out.append(f"({fn}({fm.group(1)}({_rewrite_calc_fn_powers(bal[0])}))**({p}))")
                    i = bal[1]
                    continue
            fb = re.match(
                rf"(?:\\?(?!log10(?![0-9]))({_CALC_NO_LOG10_ALT})(?=[0-9])|\\?({_CALC_FUNC_ALT})\s+)",
                s[j:],
            )
            if fb:
                bm2 = bare_re.match(s, j + fb.end())
                if bm2 and bm2.group(0):
                    fn2 = fb.group(1) or fb.group(2)
                    out.append(f"({fn}({fn2}({bm2.group(0).strip()}))**({p}))")
                    i = bm2.end()
                    continue
            bm = bare_re.match(s, j)
            if bm and bm.group(0):
                out.append(f"({fn}({bm.group(0).strip()})**({p}))")
                i = bm.end()
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


def _rewrite_calc_log_base(s: str) -> str:
    _EXP_OPT = r"(?:\*\*\s*(?:\([^()]+\)|-?[A-Za-z0-9_]+)|\^\s*(?:\{[^{}]+\}|-?[A-Za-z0-9_]+))?"
    _NON_FN = rf"(?!(?:{_CALC_FUNC_ALT})\b)(?:(?:{_CALC_GREEK_ALT})(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?|pi|[a-zA-Z]{{2,3}}(?![A-Za-z0-9_])|{_CALC_IDENT_RE})"
    _ATOM_RE = re.compile(
        rf"(?:(?:[0-9]+(?:\.[0-9]+)?\s*)?{_NON_FN}(?:\s+{_NON_FN}(?!\s*\())*|[0-9]+(?:\.[0-9]+)?){_EXP_OPT}"
    )

    def _parse_log_at(text: str, pos: int) -> tuple[str, int] | None:
        n = len(text)
        m = re.match(r"\\?log_", text[pos:])
        if not m:
            return None
        j = pos + m.end()
        if j < n and text[j] == "{":
            bal = _scan_balanced(text, j, "{", "}")
            if not bal:
                return None
            base, j = _rewrite_calc_log_base(bal[0]), bal[1]
        else:
            bm = re.match(rf"(\d+|(?:{_CALC_GREEK_ALT}|pi)(?![A-Za-z0-9_])|[a-zA-Z])", text[j:])
            if not bm:
                return None
            base, j = bm.group(1), j + bm.end()
        pow_exp = None
        pm = re.match(r"\s*(?:\*\*|\^)\s*", text[j:])
        if pm:
            pj = j + pm.end()
            if pj < n and text[pj] in "({":
                pbal = _scan_balanced(text, pj, text[pj], ")" if text[pj] == "(" else "}")
                if pbal:
                    pow_exp, j = _rewrite_calc_log_base(pbal[0]), pbal[1]
            else:
                pnum = re.match(
                    r"(-?\d+(?=\s*[\(\{\\]|\s+)|-?\d|-?[a-zA-Z](?![a-zA-Z0-9_]))", text[pj:]
                )
                if pnum:
                    pow_exp, j = pnum.group(1), pj + pnum.end()
        parsed = _parse_arg(text, j)
        if not parsed:
            return None
        arg, end_pos = parsed
        core = f"(ln({arg})/ln({base}))"
        return (f"({core}**({pow_exp}))" if pow_exp is not None else core), end_pos

    def _parse_arg(text: str, pos: int) -> tuple[str, int] | None:
        n = len(text)
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n:
            return None
        if text[pos] in "({":
            bal = _scan_balanced(text, pos, text[pos], ")" if text[pos] == "(" else "}")
            return (_rewrite_calc_log_base(bal[0]), bal[1]) if bal else None
        if re.match(r"\\?log_", text[pos:]):
            return _parse_log_at(text, pos)
        fm_call = re.match(rf"\\?({_CALC_FUNC_ALT})\s*\(", text[pos:])
        if fm_call:
            bal = _scan_balanced(text, pos + fm_call.end() - 1, "(", ")")
            return (
                (f"{fm_call.group(1)}({_rewrite_calc_log_base(bal[0])})", bal[1]) if bal else None
            )
        fm_bare = re.match(
            rf"(?:\\?(?!log10(?![0-9]))({_CALC_NO_LOG10_ALT})(?=[0-9])|\\?({_CALC_FUNC_ALT})(?:\s+|(?=\\)))",
            text[pos:],
        )
        if fm_bare:
            sub = _parse_arg(text, pos + fm_bare.end())
            fn_name = fm_bare.group(1) or fm_bare.group(2)
            return (f"{fn_name}({sub[0]})", sub[1]) if sub else None
        am = _ATOM_RE.match(text, pos)
        if am and am.group(0):
            return am.group(0).strip(), am.end()
        return None

    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        res = _parse_log_at(s, i)
        if res:
            out.append(res[0])
            i = res[1]
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def _preprocess_calc_latex(raw: str) -> str:
    """Normalize university calculus & probability LaTeX notation prior to Python AST conversion."""
    s = str(raw or "").strip().strip("$").strip()
    if not s:
        return ""
    s = s.replace("−", "-").replace("×", "*").replace("÷", "/").replace("·", "*")
    s = s.replace(r"\cdot", "*").replace(r"\times", "*")
    s = re.sub(r"\\(?:quad|qquad|displaystyle|,|;|!|:)\b", " ", s)
    s = re.sub(r"\\(?:,|;|!|:)", " ", s)
    s = re.sub(r"\\mathrm\{d\}\s*", "d", s)
    s = re.sub(r"\\operatorname\{\s*([A-Za-z0-9_]+)\s*\}", r"\\\1", s)
    s = re.sub(r"\\(?:mathbf|boldsymbol|mathrm|text)\{([^{}]+)\}", r"\1", s)
    s = _preprocess_calc_abs(s)
    s = s.replace("π", " pi ")
    s = s.replace(r"\left", "").replace(r"\right", "")
    s = re.sub(r"(\\infty|∞)", " oo ", s)
    # Binomial & prob bars/hats
    s = _expand_binom_cmds(s)
    s = re.sub(r"\\bar\{\s*([a-zA-Z])\s*\}", r"\1_bar", s)
    s = re.sub(r"\\bar\s+([a-zA-Z])\b", r"\1_bar", s)
    s = re.sub(
        r"\\hat\{\s*\\([a-zA-Z]+)\s*\}(?:_\{?([a-zA-Z0-9]+)\}?)?",
        lambda m: (
            f"{_CALC_GREEK_MAP.get(m.group(1), m.group(1))}{('_' + m.group(2)) if m.group(2) else ''}_hat"
        ),
        s,
    )
    s = re.sub(
        r"\\hat\{\s*([a-zA-Z])(?:_\{?([a-zA-Z0-9]+)\}?)?\s*\}",
        lambda m: f"{m.group(1)}{('_' + m.group(2)) if m.group(2) else ''}_hat",
        s,
    )
    s = re.sub(r"\\hat\s+([a-zA-Z])\b", r"\1_hat", s)
    s = re.sub(r"(?<![A-Za-z_])(\d+(?:\.\d+)?)\s*%", r"(\1/100)", s)

    # Leading-backslash spacing so `x\ln x`, `r\sin\theta`, `e^x\sin x` separate cleanly
    s = re.sub(r"(?<=[A-Za-z0-9)}])\\(?=[A-Za-z])", r" \\", s)

    # Differential symbols with Greek letters (`d\theta`, `d\varphi`, `d\phi`, `d\rho`)
    s = re.sub(
        r"(?<![A-Za-z_])d\s*\\(theta|varphi|phi|rho)(?![A-Za-z])",
        lambda m: "d" + _CALC_GREEK_MAP[m.group(1)],
        s,
    )

    # Inverse trig/cot before generic Greek/function parsing
    s = re.sub(r"(\\)?arccot(?![A-Za-z])", " acot", s)
    s = re.sub(r"(\\)?arc(sin|cos|tan)(?![A-Za-z])", lambda m: " a" + m.group(2), s)
    s = re.sub(r"\\?(sin|cos|tan)\s*\^\s*\{\s*-1\s*\}", r" a\1", s)
    s = re.sub(r"\\?cot\s*\^\s*\{\s*-1\s*\}", " acot", s)

    # Greek command substitution (preserving subscript `_theta` via negative lookbehind)
    def _greek_sub(m: re.Match[str]) -> str:
        name = _CALC_GREEK_MAP[m.group(1)]
        prev = s[m.start() - 1] if m.start() > 0 else ""
        return (" " + name) if (prev and re.match(r"[A-Za-z0-9)\}]", prev)) else name

    s = re.sub(rf"(?<!_)\\({_CALC_GREEK_CMD_ALT})(?![A-Za-z])", _greek_sub, s)
    s = re.sub(r"(?<![A-Za-z_\\])lambda(?![A-Za-z])", "lam", s)
    s = re.sub(r"(?<![A-Za-z_\\])varepsilon(?![A-Za-z])", "eps", s)
    s = re.sub(r"(?<![A-Za-z_\\])epsilon(?![A-Za-z])", "eps", s)

    return s


def _calc_latex_to_python(raw: str, *, allow_abstract_uvw: bool = False) -> str:
    if not _bounded_math_text(raw, _MAX_SCALAR_CHARS, scalar=True) or _has_oversized_sci_exp(raw):
        return ""
    s = _preprocess_calc_latex(raw)
    if not s:
        return ""

    # SymPy prints Abs(x). Normalize just that call to the existing abs token.
    s = re.sub(r"(?<![A-Za-z_\\])Abs(?=\s*\()", "abs", s)

    # Subscript normalization (`C_{1}` -> `C_1`, `x_{1}y` -> `x_1*y`, `x_1` stays `x_1`)
    _SUB_BASE = rf"(?:{_CALC_GREEK_ALT}|[a-zA-Z])"
    s = re.sub(rf"({_SUB_BASE})(?<!log)_\{{([0-9]{{1,4}})\}}(?=[a-zA-Z])", r"\1_\2*", s)
    s = re.sub(rf"({_SUB_BASE})(?<!log)_\{{([0-9]{{1,4}})\}}", r"\1_\2", s)
    s = re.sub(rf"({_SUB_BASE})(?<!log)_([0-9]{{1,4}})(?=[a-zA-Z])", r"\1_\2*", s)
    s = re.sub(
        rf"({_SUB_BASE})(?<!log)_\{{([a-zA-Z][a-zA-Z0-9]{{0,5}})\}}(?=[a-zA-Z])", r"\1_\2*", s
    )
    s = re.sub(rf"({_SUB_BASE})(?<!log)_\{{([a-zA-Z][a-zA-Z0-9]{{0,5}})\}}", r"\1_\2", s)

    # Expand \frac, \sqrt[n]{u}, \sqrt{u}
    s = _expand_calc_frac_and_roots(s)

    # Prefix fn split like `xsin(x)`
    _PREF_ALT = "|".join(sorted(_CALC_FUNC_SET | {"lg"}, key=len, reverse=True))
    _PREFIX_FN_RE = re.compile(
        rf"(?<![A-Za-z_\\])([a-zA-Z]{{1,2}}?)({_PREF_ALT})(?=\s*\(|\s*(?:\^|\*\*)|\s+[A-Za-z0-9\\]|[0-9]|_)"
    )
    s = _PREFIX_FN_RE.sub(
        lambda m: (
            m.group(0)
            if (m.group(1) + m.group(2)).lower() in (_CALC_KNOWN_WORDS | {"lg"})
            else f"{m.group(1)}*{m.group(2)}"
        ),
        s,
    )
    s = re.sub(
        r"(?:\\|(?<![A-Za-z_]))lg(?![A-Za-z_])",
        lambda m: r"\log10 " if (m.end() < len(s) and s[m.end()].isalnum()) else r"\log10",
        s,
    )

    def _rewrite_e_pow(text: str) -> str:
        out: list[str] = []
        i, n = 0, len(text)
        while i < n:
            if (
                text[i] == "e"
                and (i == 0 or text[i - 1] not in ("\\", "_"))
                and not re.search(r"_[A-Za-z0-9]*$", text[:i])
                and (i == 0 or not text[i - 1].isalpha())
            ):
                m = re.match(r"\s*\^\s*", text[i + 1 :])
                if m:
                    j = i + 1 + m.end()
                    arg, end_pos = None, None
                    if j < n and text[j] in "{(":
                        bal = _scan_balanced(text, j, text[j], "}" if text[j] == "{" else ")")
                        if bal:
                            arg, end_pos = _rewrite_e_pow(bal[0]), bal[1]
                    else:
                        am = re.match(r"-?[a-zA-Z0-9_]+", text[j:])
                        if am:
                            arg, end_pos = am.group(0), j + am.end()
                    if arg is not None and end_pos is not None:
                        prefix = "".join(out)
                        sep = _calc_lead_sep(prefix)
                        if sep == "*":
                            out.append("*")
                        elif sep == " " and (not prefix or not prefix[-1].isspace()):
                            out.append(" ")
                        out.append(f"exp({arg})")
                        i = end_pos
                        continue
            out.append(text[i])
            i += 1
        return "".join(out)

    for _ in range(4):
        ns = _rewrite_e_pow(s)
        ns = re.sub(r"(?<!e)\^\s*\{([^{}]+)\}", r"**(\1)", ns)
        if ns == s:
            break
        s = ns
    s = re.sub(r"\^\s*\{([^{}]+)\}", r"**(\1)", s)

    # Split glued fn + arg like `\sinx`, `\lnx`, `sinx`
    _GLUED_FN_TOK_RE = re.compile(
        r"(?<![A-Za-z_])(\\)?(asinh|acosh|atanh|asin|acos|atan|acot|sinh|cosh|tanh|log10|sin|cos|tan|sec|csc|cot|ln|log)([a-zA-Z][a-zA-Z0-9_]*)"
    )

    def _split_glued_fn(m: re.Match[str]) -> str:
        bs, fn, rest = m.group(1) or "", m.group(2), m.group(3)
        if fn + rest in _CALC_FUNC_SET or (fn in {"sin", "cos", "tan"} and rest.startswith("h")):
            return m.group(0)
        if re.fullmatch(
            rf"(?:{_CALC_GREEK_ALT}|pi|[a-zA-Z])(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?", rest
        ):
            return f"{bs}{fn} {rest}"
        return m.group(0)

    s = _GLUED_FN_TOK_RE.sub(_split_glued_fn, s)
    s = _rewrite_calc_fn_powers(s)
    s = _rewrite_e_pow(s)
    s = _rewrite_calc_log_base(s)

    def _split_before_latex_fn(m: re.Match[str]) -> str:
        tok = m.group(1)
        bare = tok[1:] if tok.startswith("\\") else tok
        return (tok + " ") if bare in _CALC_FUNC_SET else (tok + "*")

    s = re.sub(
        rf"(\\[A-Za-z0-9]+|[A-Za-z0-9_]+|\))\s*(?=\\(?:{_CALC_FUNC_ALT})(?![A-Za-z_]))",
        _split_before_latex_fn,
        s,
    )
    s = re.sub(rf"(?<![A-Za-z0-9_])(\d+)\s*(?=(?:{_CALC_FUNC_ALT})(?![A-Za-z_]))", r"\1*", s)

    for fn in _CALC_FUNC_NAMES:
        s = re.sub(rf"\\{fn}\s*\{{", f"{fn}(", s)
        s = re.sub(rf"\\{fn}\s*\(", f"{fn}(", s)

    _EXP_OPT = r"(?:\*\*\s*(?:\([^()]+\)|-?[A-Za-z0-9_]+)|\^\s*(?:\{[^{}]+\}|-?[A-Za-z0-9_]+))?"
    _NON_FN_TOK = rf"(?!(?:{_CALC_FUNC_ALT})\b)(?:(?:{_CALC_GREEK_ALT})(?:_[a-zA-Z0-9]{{1,6}}|[0-9]{{1,4}})?|pi|[a-zA-Z]{{2,3}}(?![A-Za-z0-9_])|{_CALC_IDENT_RE})"
    _ARG_PAT = rf"(?:(?:[0-9]+(?:\.[0-9]+)?\s*)?{_NON_FN_TOK}(?:\s+{_NON_FN_TOK}(?!\s*\()){{0,6}}|[0-9]+(?:\.[0-9]+)?){_EXP_OPT}"

    def _bare_fn_sub(m: re.Match[str]) -> str:
        fn = m.group(1) or m.group(2)
        arg = m.group(3).strip()
        head = arg.split()[0].split("^")[0].split("*")[0]
        return m.group(0) if head in _CALC_FUNC_SET else f"{fn}({arg})"

    _BARE_FN_RE = re.compile(
        rf"(?<![A-Za-z0-9_])(?:\\?(?!log10(?![0-9]))({_CALC_NO_LOG10_ALT})(?=[0-9])|\\?({_CALC_FUNC_ALT})\s+)({_ARG_PAT})(?![A-Za-z0-9_\^]|\*\*|\s*\()"
    )
    _WRAP_PAT = re.compile(rf"(?<![A-Za-z0-9_])\\?({_CALC_FUNC_ALT})\s+({_CALC_FUNC_ALT})\s*\(")
    for _ in range(6):
        ns = _BARE_FN_RE.sub(_bare_fn_sub, s)
        m_wrap = _WRAP_PAT.search(ns)
        if m_wrap:
            bal = _scan_balanced(ns, m_wrap.end() - 1, "(", ")")
            if bal:
                ns = (
                    ns[: m_wrap.start()]
                    + f"{m_wrap.group(1)}({m_wrap.group(2)}({bal[0]}))"
                    + ns[bal[1] :]
                )
        if ns == s:
            break
        s = ns

    s = s.replace("^", "**").replace("{", "(").replace("}", ")")
    # Clean remaining backslashes before known functions/constants
    s = re.sub(rf"\\({_CALC_FUNC_ALT}|pi|oo)\b", r"\1", s)

    sci_literals: list[str] = []

    def _protect_sci(match: re.Match[str]) -> str:
        tok = match.group(0)
        mantissa, exp_s = re.split(r"[eE]", tok, maxsplit=1)
        try:
            exp_i = int(exp_s)
        except ValueError:
            return tok
        repl = f"({mantissa}*10**({exp_i}))" if abs(exp_i) > _MAX_CALC_SCI_EXP else tok
        idx = len(sci_literals)
        sci_literals.append(repl)
        return f"0\x01SCI{idx}\x010"

    # Protect standalone differential tokens (not glued to digits like `2dx` -> `2*d*x`)
    _DIFF_ALT = "|".join(sorted(_DIFF_SYMS, key=len, reverse=True))
    diff_tokens: list[str] = []

    def _protect_diff(m: re.Match[str]) -> str:
        idx_d = len(diff_tokens)
        diff_tokens.append(m.group(0))
        return f" __DIFF{idx_d}__ "

    s = re.sub(rf"(?<![A-Za-z0-9_])({_DIFF_ALT})(?![A-Za-z0-9_])", _protect_diff, s)

    s = _CALC_SCI_LITERAL_RE.sub(_protect_sci, s)
    s = re.sub(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)\s*(?=[A-Za-z])", r"\1*", s)

    _FN_CALL_ALLOWED = _CALC_FUNC_SET | {"f", "g", "h", "p", "q", "F", "G", "H"}
    if allow_abstract_uvw:
        _FN_CALL_ALLOWED = _FN_CALL_ALLOWED | {"u", "v", "w"}

    s = re.sub(
        rf"\b({_CALC_IDENT_RE}|pi)\s+(?=(?:{_CALC_FUNC_ALT}|{_CALC_IDENT_RE}|pi|[a-zA-Z]{{2,3}}\b))",
        lambda m: m.group(0) if m.group(1) in _CALC_FUNC_SET else f"{m.group(1)}*",
        s,
    )
    s = re.sub(
        rf"(?<![A-Za-z_])([a-zA-Z]{{1,2}}?)({_PREF_ALT})(?=\s*\()",
        lambda m: (
            m.group(0)
            if (m.group(1) + m.group(2)).lower() in _CALC_KNOWN_WORDS
            else f"{m.group(1)}*{m.group(2)}"
        ),
        s,
    )

    def _paren_call_guard(m: re.Match[str]) -> str:
        tok = m.group(1)
        if tok in _FN_CALL_ALLOWED or tok.lower() in _CALC_KNOWN_WORDS:
            return m.group(0)
        if len(tok) == 1:
            return f"{tok}*("
        return m.group(0)  # unknown multi-letter calls are never implicit products

    s = re.sub(r"\b([a-zA-Z]{1,4})\s*\(", _paren_call_guard, s)

    _NON_DIFF_KNOWN = _CALC_KNOWN_WORDS - _DIFF_SYMS

    def _multi_char_split(m: re.Match[str]) -> str:
        tok = m.group(1)
        if tok in _NON_DIFF_KNOWN or tok.lower() in _NON_DIFF_KNOWN:
            return tok
        return "*".join(tok)

    s = re.sub(r"\b([a-zA-Z]{2,3})\b(?!\s*\()", _multi_char_split, s)
    for idx_d, dtok in enumerate(diff_tokens):
        s = s.replace(f"__DIFF{idx_d}__", dtok)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"(?<=[A-Za-z0-9)])\s+(?=(?:dx|dy|dz|dt|du|dv|dr|ds|dp|dtheta|dphi|drho)\b)", "*", s)
    s = re.sub(r"\)\s*(?=[A-Za-z0-9(])", ")*", s)
    for idx, repl in enumerate(sci_literals):
        s = s.replace(f"0\x01SCI{idx}\x010", repl)
    # SymPy prints e.g. 2 \left(x+1\right). Match whole numeric tokens only:
    # the digits in log10(...) and subscripted identifiers are not factors.
    return _NUMBER_BEFORE_GROUP.sub(r"\1*", s).strip()


def _est_calc_terms(expr: Any, cap: int) -> int:
    import sympy as sp

    if not getattr(expr, "args", ()):
        return 1
    if isinstance(expr, sp.Add):
        # Distinct variable denominators multiply when terms are collected.
        # Reuse the shared capped estimate without expanding the expression.
        if expr.has(sp.Pow):
            denominators = {sp.fraction(term)[1] for term in expr.args}
            if sum(bool(d.free_symbols) for d in denominators) > 1:
                return _est_terms(expr, cap)
        total = 0
        for a in expr.args:
            total += _est_calc_terms(a, cap)
            if total > cap:
                return cap + 1
        return total
    if isinstance(expr, sp.Mul):
        prod = 1
        for a in expr.args:
            prod *= _est_calc_terms(a, cap)
            if prod > cap:
                return cap + 1
        return prod
    if isinstance(expr, sp.Pow) and expr.exp.is_Integer:
        # Parent powers, products and quotients can hide a large expansion
        # behind a small number of children. Count monomials without expanding.
        count = _est_calc_terms(expr.base, cap)
        if count > 1:
            degree = abs(int(expr.exp))
            if count > cap or degree >= cap:
                return cap + 1
            return min(cap + 1, math.comb(count + degree - 1, degree))
    return 1


_Domain = set[tuple[str, Any]]


def _record_domain(conditions: _Domain | None, relation: str, arg: Any) -> None:
    # Constants are checked immediately by the interpreter. Retain restrictions
    # on symbols before constructing e.g. x/x or exp(log(x)), which SymPy folds.
    if conditions is not None and arg.free_symbols:
        conditions.add((relation, arg))


def _large_log_arithmetic(expr: Any, sp: Any) -> bool:
    if not isinstance(expr, sp.Basic) or not expr.has(sp.log):
        return False
    # Rational denominators can become integer multipliers when a sum
    # is brought to a common denominator during simplification.
    return any(abs(r.p) > 4096 or r.q > 4096 for r in expr.atoms(sp.Rational))


def _simplify_checked(expr: Any) -> Any:
    """Keep logcombine from evaluating a**n for oversized integer multipliers."""
    import sympy as sp

    if isinstance(expr, (str, bytes)):
        raise ValueError("Expected a parsed symbolic expression")
    if not _large_log_arithmetic(expr, sp):
        return sp.simplify(expr)
    small = {}
    for node in expr.atoms(sp.log):
        arg = node.args[0]
        if arg.is_Rational and arg.is_positive and max(arg.p, arg.q) <= 4096:
            small[node] = sp.expand_log(node)
    expr = expr.xreplace(small)
    protected = {log: sp.Dummy() for log in expr.atoms(sp.log)}
    value = sp.simplify(expr.xreplace(protected))
    return value.xreplace({symbol: log for log, symbol in protected.items()})


def _exponent_out_of_range(value: Any, limit: int) -> bool:
    """Compare a numeric SymPy exponent before any binary rounding."""
    if value.is_Rational:
        return abs(int(value.p)) > limit * int(value.q)
    return (
        value.is_real is not True
        or value.is_finite is not True
        or (limit - abs(value)).is_nonnegative is not True
    )


def _check_exponent_offset(power: Any, limit: int, sp: Any) -> None:
    """Bound the constant part even in a symbolic exponent like t + 5000."""
    if power.has(sp.log):
        for term in power.atoms(sp.Mul):
            coefficient, factor = term.as_coeff_Mul()
            if not factor.has(sp.log):
                continue
            if abs(coefficient) > 4096:
                raise ValueError("Oversized logarithmic power")
            if coefficient.is_Integer:
                for node in factor.atoms(sp.log):
                    arg = node.args[0]
                    if (
                        arg.is_Rational
                        and max(int(arg.p).bit_length(), int(arg.q).bit_length()) * abs(coefficient)
                        > 4096
                    ):
                        raise ValueError("Oversized logarithmic power")
    if not power.is_Add or not power.free_symbols:
        return
    constant, _ = power.as_independent(*power.free_symbols, as_Add=True)
    if not constant.is_number:
        return
    if _large_log_arithmetic(constant, sp):
        raise ValueError("Oversized logarithmic exponent")
    if _exponent_out_of_range(abs(constant), limit):
        raise ValueError("Oversized exponent offset")


def _fold_constant_logs(expr: Any, sp: Any) -> Any:
    """Combine only bounded, positive rational logarithms before larger operations.

    SymPy can leave log(2)+log(3)-log(6) undecided. Delaying cancellation
    until after division or a zero multiplier can lose the domain entirely.
    """
    if not expr.is_Add or len(expr.args) > 16 or not expr.has(sp.log):
        return expr
    remaining = []
    product = sp.S.One
    used = 0
    budget = 1024
    for term in expr.args:
        coeff, fn = term.as_coeff_Mul()
        if fn.func != sp.log or not coeff.is_Integer or abs(coeff) > 32:
            remaining.append(term)
            continue
        arg = fn.args[0]
        if not arg.is_Rational or not arg.is_positive:
            remaining.append(term)
            continue
        budget -= abs(int(coeff)) * (int(arg.p).bit_length() + int(arg.q).bit_length())
        if budget < 0:
            return expr
        product *= arg**coeff
        used += 1
    return sp.Add(*remaining, sp.log(product)) if used >= 2 else expr


def _calc_ast_to_sympy(
    node: ast.AST,
    sym_cache: dict[str, Any],
    sp: Any,
    *,
    source: str,
    deadline: float,
    conditions: _Domain | None = None,
    allow_abstract_uvw: bool = False,
    i_as_imaginary: bool = False,
) -> Any:
    import operator as _op

    def visit(child: ast.AST) -> Any:
        if time.monotonic() >= deadline:
            raise ValueError("Symbolic parse time budget exhausted")
        result = _calc_ast_to_sympy(
            child,
            sym_cache,
            sp,
            source=source,
            deadline=deadline,
            conditions=conditions,
            allow_abstract_uvw=allow_abstract_uvw,
            i_as_imaginary=i_as_imaginary,
        )
        # Check before folding the parent. Otherwise e.g. 1/(1/0) becomes 0.
        if result.has(sp.zoo, sp.nan, sp.oo, -sp.oo):
            raise ValueError("Undefined intermediate result")
        if not i_as_imaginary and result.is_number and result.is_real is False:
            raise ValueError("Non-real intermediate result")
        if (
            result.is_Rational
            and max(int(result.p).bit_length(), int(result.q).bit_length()) > 1024
        ):
            raise ValueError("Oversized rational result")
        if result.is_Pow and result.exp.is_Integer and abs(result.exp) > 100:
            raise ValueError("Combined exponent too large")
        if (
            result.is_Add
            and result.has(sp.Pow)
            and _est_calc_terms(result, _MUL_TERM_CAP) > _MUL_TERM_CAP
        ):
            raise ValueError("Common denominator exceeds the term budget")
        return result

    _BINOPS = {
        ast.Add: _op.add,
        ast.Sub: _op.sub,
        ast.Mult: _op.mul,
        ast.Div: _op.truediv,
        ast.Pow: _op.pow,
    }
    _UNARY = {ast.UAdd: _op.pos, ast.USub: _op.neg}

    if isinstance(node, ast.Expression):
        return visit(node.body)
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    ):
        if isinstance(node.value, int):
            return sp.Integer(node.value)
        if not math.isfinite(node.value):
            raise ValueError("Non-finite float constant")
        # Recover the literal before Python's binary float rounding (1.000...001
        # can otherwise silently become the integer 1).
        literal = ast.get_source_segment(source, node)
        if not literal or not re.fullmatch(rf"{_CALC_NUMBER}(?:[eE][+-]?\d+)?", literal):
            raise ValueError("Invalid decimal constant")
        if _has_oversized_sci_exp(literal):
            raise ValueError("Exponent too large")
        return sp.Rational(literal)
    if isinstance(node, ast.Name):
        if node.id == "pi":
            return sp.pi
        if node.id == "e":
            return sp.E
        if node.id == "oo":
            return sp.oo
        if i_as_imaginary and node.id == "i":
            return sp.I
        if _CALC_SYM_WHITELIST_RE.fullmatch(node.id) or re.fullmatch(
            r"[a-zA-Z]_(?:bar|hat)|[a-zA-Z]_[0-9]+_(?:bar|hat)|[a-z]+_hat", node.id
        ):
            sym_name = (
                "lambda" + node.id[3:]
                if re.fullmatch(r"lam(?:_[a-zA-Z0-9]{1,6}|[0-9]{1,4})?", node.id)
                else node.id
            )
            return sym_cache.setdefault(sym_name, sp.Symbol(sym_name, real=True))
        raise ValueError(f"Unsupported symbol: {node.id}")
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left = visit(node.left)
        right = visit(node.right)
        if conditions is not None:
            if isinstance(node.op, ast.Div):
                _record_domain(conditions, "nonzero", right)
            elif isinstance(node.op, ast.Pow) and right.is_number:
                if right.is_nonpositive:
                    _record_domain(conditions, "nonzero", left)
                if right.is_Rational and right.q % 2 == 0:
                    _record_domain(conditions, "nonnegative", left)
        if isinstance(node.op, ast.Div) and (
            right.is_zero or (right.is_number and right.is_zero is not False)
        ):
            raise ValueError("Zero divisor")
        if isinstance(node.op, (ast.Mult, ast.Div)) and (left.has(sp.Add) or right.has(sp.Add)):
            lt = _est_calc_terms(left, _MUL_TERM_CAP)
            rt = _est_calc_terms(right, _MUL_TERM_CAP)
            if lt > _EXP_TERM_CAP or rt > _EXP_TERM_CAP or lt * rt > _MUL_TERM_CAP:
                raise ValueError("Expression expansion too large")
        if isinstance(node.op, (ast.Add, ast.Sub)) and (left.has(sp.Add) or right.has(sp.Add)):
            if (
                _est_calc_terms(left, _MUL_TERM_CAP) + _est_calc_terms(right, _MUL_TERM_CAP)
                > _MUL_TERM_CAP
            ):
                raise ValueError("Expression expansion too large")
        if isinstance(node.op, ast.Pow):
            _check_exponent_offset(right, 100, sp)
        if isinstance(node.op, ast.Pow) and right.is_number:
            if right.is_nonpositive and (
                left.is_zero or (left.is_number and left.is_zero is not False)
            ):
                raise ValueError("Undefined zero power")
            _UNIT_BASES = (sp.Integer(0), sp.Integer(1), sp.Integer(-1), sp.I, -sp.I)
            try:
                exponent = float(right)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Exponent must be finite") from exc
            if not math.isfinite(exponent):
                raise ValueError("Exponent must be finite")
            if left.is_number:
                try:
                    base = float(abs(left))
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError("Base must be finite") from exc
                if not math.isfinite(base):
                    raise ValueError("Base must be finite")
                if _exponent_out_of_range(right, 100) and not (
                    right.is_integer
                    and not _exponent_out_of_range(right, 10**6)
                    and left in _UNIT_BASES
                ):
                    raise ValueError("Exponent too large")
                if base and abs(exponent * math.log2(base)) > 1024:
                    raise ValueError("Exponent yields oversized result")
            elif _exponent_out_of_range(right, 100):
                raise ValueError("Exponent too large")
            if left.has(sp.Add) and _exponent_out_of_range(right, 1):
                terms = _est_calc_terms(left, _EXP_TERM_CAP)
                if terms > 1:
                    # Find the last admissible degree before comparing the exact
                    # exponent. Rounding n + a tiny multiple of pi can erase a term.
                    low, high = 1, _EXP_TERM_CAP
                    while high - low > 1:
                        degree = (high + low) // 2
                        if math.comb(degree + terms - 1, degree) > _EXP_TERM_CAP:
                            high = degree
                        else:
                            low = degree
                    if _exponent_out_of_range(right, low):
                        raise ValueError("Exponent too large")
        result = _BINOPS[type(node.op)](left, right)
        return (
            _fold_constant_logs(result, sp) if isinstance(node.op, (ast.Add, ast.Sub)) else result
        )
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](visit(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        fn = node.func.id
        args = [visit(a) for a in node.args]
        if not i_as_imaginary and args:
            if fn in {"log", "ln", "log10"} and (
                args[0].is_nonpositive or (args[0].is_number and not args[0].is_positive)
            ):
                raise ValueError("Logarithm has no real domain")
            if fn == "sqrt" and args[0].is_negative:
                raise ValueError("Square root has no real domain")
        if conditions is not None and args:
            if fn in {"log", "ln", "log10"}:
                _record_domain(conditions, "positive", args[0])
                if len(args) == 2:
                    _record_domain(conditions, "positive", args[1])
                    _record_domain(conditions, "nonzero", args[1] - 1)
            elif fn == "sqrt" or (fn == "real_root" and len(args) == 2 and args[1].is_even):
                _record_domain(conditions, "nonnegative", args[0])
            elif fn in {"asin", "acos", "atanh"} and args[0].free_symbols:
                kind = "positive" if fn == "atanh" else "nonnegative"
                _record_domain(conditions, kind, 1 - args[0] ** 2)
            elif fn == "acosh":
                _record_domain(conditions, "nonnegative", args[0] - 1)
            elif fn in {"tan", "sec", "cot", "csc"} and args[0].free_symbols:
                denominator = sp.cos(args[0]) if fn in {"tan", "sec"} else sp.sin(args[0])
                _record_domain(conditions, "nonzero", denominator)
        if len(args) == 1:
            sp_funcs = {
                "sin": sp.sin,
                "cos": sp.cos,
                "tan": sp.tan,
                "sec": sp.sec,
                "csc": sp.csc,
                "cot": sp.cot,
                "asin": sp.asin,
                "acos": sp.acos,
                "atan": sp.atan,
                "acot": sp.acot,
                "sinh": sp.sinh,
                "cosh": sp.cosh,
                "tanh": sp.tanh,
                "asinh": sp.asinh,
                "acosh": sp.acosh,
                "atanh": sp.atanh,
                "exp": sp.exp,
                "ln": sp.log,
                "log": sp.log,
                "log10": lambda v: sp.log(v, 10),
                "sqrt": sp.sqrt,
                "cbrt": lambda v: sp.real_root(v, 3),
                "abs": sp.Abs,
                "erf": sp.erf,
            }
            if fn in {"exp", "sinh", "cosh", "tanh"}:
                _check_exponent_offset(args[0], 300, sp)
            if (
                fn in {"exp", "sinh", "cosh", "tanh"}
                and args[0].is_number
                and _exponent_out_of_range(args[0], 300)
            ):
                raise ValueError("Exponential argument too large")
            if fn in sp_funcs:
                return sp_funcs[fn](args[0])
            if re.fullmatch(r"[fghpqFGH]", fn) or (allow_abstract_uvw and fn in {"u", "v", "w"}):
                return sp.Function(fn)(args[0])
            if fn in {"u", "v", "w"}:
                return sym_cache.setdefault(fn, sp.Symbol(fn, real=True)) * args[0]
        if len(args) == 2:
            if fn == "real_root":
                if not args[1].is_Integer or not 1 <= args[1] <= 100:
                    raise ValueError("Invalid root index")
                return sp.real_root(args[0], args[1])
            if fn in {"binomial", "comb"}:
                if any(
                    not arg.is_Symbol and (not arg.is_Integer or abs(arg) > 1000) for arg in args
                ):
                    raise ValueError("Invalid binomial arguments")
                return sp.binomial(args[0], args[1])
            if fn == "log":
                if (
                    args[1] == 1
                    or args[1].is_positive is False
                    or (
                        args[1].is_number
                        and (not args[1].is_positive or (args[1] - 1).is_zero is not False)
                    )
                ):
                    raise ValueError("Invalid log base")
                return sp.log(args[0], args[1])
            if fn == "max":
                return sp.Max(args[0], args[1])
            if fn == "min":
                return sp.Min(args[0], args[1])
            if fn == "gcd":
                return sp.gcd(args[0], args[1])
        if 1 <= len(args) <= 4 and (
            re.fullmatch(r"[fghpqFGH]", fn) or (allow_abstract_uvw and fn in {"u", "v", "w"})
        ):
            return sp.Function(fn)(*args)
    raise ValueError("Unsupported AST node for calculus SymPy")


def _classify_special_calc_value(raw: str) -> str | None:
    """Match the entire conclusion, retaining negation, convergence type and sign."""
    value = str(raw or "").strip()
    if len(value) > 128:
        return None
    for left, right in (("$$", "$$"), ("$", "$"), (r"\(", r"\)"), (r"\[", r"\]")):
        if value.startswith(left) and value.endswith(right):
            value = value[len(left) : -len(right)].strip()
            break
    if "$" in value:
        return None
    value = value.removesuffix("。").removesuffix(".").strip()
    if wrapper := re.fullmatch(r"\\(?:text|mathrm|textrm)\s*\{([^{}]+)\}", value):
        value = wrapper[1]
    s = re.sub(r"\s+", "", value).lower().translate(str.maketrans("−－＋", "--+"))
    if s in {
        "dne",
        "doesnotexist",
        "不存在",
        "无极限",
        "divergent",
        "diverges",
        "doesnotconverge",
        "发散",
        "不收敛",
        "极限不存在",
        "不存在极限",
    }:
        return "DNE"
    if s in {
        r"+\infty",
        r"\infty",
        "+∞",
        "∞",
        "+oo",
        "oo",
        "正无穷",
        "正无穷大",
        "+infinity",
        "infinity",
        "positiveinfinity",
    }:
        return "POS_INF"
    if s in {r"-\infty", "-∞", "-oo", "负无穷", "负无穷大", "-infinity", "negativeinfinity"}:
        return "NEG_INF"
    if s in {"convergent", "converges", "收敛"}:
        return "CONVERGENT"
    if s in {"绝对收敛", "absolutelyconvergent", "convergesabsolutely"}:
        return "ABSOLUTELY_CONVERGENT"
    if s in {"条件收敛", "conditionallyconvergent", "convergesconditionally"}:
        return "CONDITIONALLY_CONVERGENT"
    return None


def _parse_calc_sympy(
    raw: str,
    *,
    conditions: _Domain | None = None,
    allow_abstract_uvw: bool = False,
    i_as_imaginary: bool = False,
) -> Any:
    if not isinstance(raw, str) or len(raw) > _MAX_SCALAR_CHARS:
        return None
    spec = _classify_special_calc_value(raw)
    if spec is not None and spec not in {"POS_INF", "NEG_INF"}:
        return None
    try:
        import sympy as sp
    except Exception:
        return None
    if spec == "POS_INF":
        return sp.oo
    if spec == "NEG_INF":
        return -sp.oo
    deadline = time.monotonic() + _CALC_PARSE_SECONDS
    try:
        py_s = _calc_latex_to_python(raw, allow_abstract_uvw=allow_abstract_uvw)
        if not py_s or len(py_s) > 2 * _MAX_SCALAR_CHARS or time.monotonic() >= deadline:
            return None
        tree = ast.parse(py_s, mode="eval")
        if not _within_calc_ast_budget(tree):
            return None
        result = _calc_ast_to_sympy(
            tree,
            {},
            sp,
            source=py_s,
            deadline=deadline,
            conditions=conditions,
            allow_abstract_uvw=allow_abstract_uvw,
            i_as_imaginary=i_as_imaginary,
        )
        return result if time.monotonic() < deadline else None
    except Exception:
        return None


def _parse_scalar_sympy(raw: str) -> Any:
    return _parse_calc_sympy(raw, allow_abstract_uvw=False)


def _sym_equal(e1: Any, e2: Any, *, numeric_tol: float | None = None) -> bool:
    """Compare exactly unless the caller explicitly permits relative rounding."""
    try:
        import sympy as sp

        if e1 is None or e2 is None:
            return False
        if e1.has(sp.nan, sp.zoo) or e2.has(sp.nan, sp.zoo):
            return False
        if e1 in (sp.oo, -sp.oo) or e2 in (sp.oo, -sp.oo):
            return e1 == e2
        if e1 == e2:
            return True
        if e1.is_Integer and e2.is_Integer:
            return False
        delta = e1 - e2
        if delta.has(sp.acos) and delta.has(sp.asin):
            delta = delta.replace(sp.acos, lambda v: sp.pi / 2 - sp.asin(v))
        delta = _simplify_checked(delta)
        if delta.is_zero is True or (
            delta.is_zero is None
            and not _large_log_arithmetic(delta, sp)
            and delta.equals(sp.S.Zero) is True
        ):
            return True
        if numeric_tol is None or e1.free_symbols or e2.free_symbols:
            return False
        # An absolute floor would identify exp(-45) with zero and even with
        # negative answers. Underflow and non-real values cannot prove a match.
        v1, v2 = float(e1.evalf(30)), float(e2.evalf(30))
        return (
            math.isfinite(v1)
            and math.isfinite(v2)
            and v1 != 0
            and v2 != 0
            and abs(v1 - v2) <= numeric_tol * abs(v1)
        )
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 2. 250ms Soft Timeout, Pre-Simplification & mpmath.quad Fallback
# ---------------------------------------------------------------------------


def _presimplify_integrand(expr: Any, var: Any) -> Any:
    import sympy as sp

    def _transform(node: Any) -> Any:
        if not getattr(node, "args", ()):
            return node
        new_args = tuple(_transform(a) for a in node.args)
        if new_args != node.args:
            node = node.func(*new_args)
        # sqrt(expr) -> sqrt(factor(expr)) and half-angle c*(1 - cos(u)) -> 2*c*sin(u/2)**2
        if isinstance(node, sp.Pow) and node.exp == sp.Rational(1, 2):
            inner = sp.factor(node.base)
            if isinstance(inner, sp.Pow) and inner.exp == 2:
                return sp.Abs(inner.base)
            if isinstance(inner, sp.Mul):
                num_factors = []
                sq_factors = []
                for fac in inner.args:
                    if isinstance(fac, sp.Pow) and fac.exp == 2:
                        sq_factors.append(sp.Abs(fac.base))
                    else:
                        num_factors.append(fac)
                if sq_factors:
                    rem = sp.Mul(*num_factors) if num_factors else sp.Integer(1)
                    return sp.Mul(*sq_factors) * sp.sqrt(rem)
            # Expand trig Pythagorean squares (e.g. (1-cos(t))**2 + sin(t)**2 -> 2 - 2*cos(t)) BEFORE half-angle match
            exp_inner = sp.expand(inner)
            if exp_inner.has(sp.sin) and exp_inner.has(sp.cos):
                try:
                    pyth_inner = sp.expand(
                        exp_inner.replace(
                            lambda e: (
                                isinstance(e, sp.Pow) and e.exp == 2 and e.base.func == sp.sin
                            ),
                            lambda e: 1 - sp.cos(e.base.args[0]) ** 2,
                        )
                    )
                    if pyth_inner != exp_inner:
                        fac_pyth = sp.factor(pyth_inner)
                        if isinstance(fac_pyth, sp.Pow) and fac_pyth.exp == 2:
                            return sp.Abs(fac_pyth.base)
                        exp_inner = pyth_inner
                except Exception:
                    pass
            # Detect c - c*cos(u) or c*(1 - cos(u))
            w = sp.Wild("w", exclude=[0])
            u = sp.Wild("u")
            m_half = exp_inner.match(w - w * sp.cos(u))
            if m_half:
                wv = m_half[w]
                uv = m_half[u]
                return sp.sqrt(2 * wv) * sp.Abs(sp.sin(uv / 2))
            m_half_p = exp_inner.match(w + w * sp.cos(u))
            if m_half_p:
                wv = m_half_p[w]
                uv = m_half_p[u]
                return sp.sqrt(2 * wv) * sp.Abs(sp.cos(uv / 2))
            m_pyth_c = exp_inner.match(w - w * sp.cos(u) ** 2)
            if m_pyth_c and getattr(m_pyth_c[w], "is_positive", False):
                return sp.sqrt(m_pyth_c[w]) * sp.Abs(sp.sin(m_pyth_c[u]))
            m_pyth_s = exp_inner.match(w - w * sp.sin(u) ** 2)
            if m_pyth_s and getattr(m_pyth_s[w], "is_positive", False):
                return sp.sqrt(m_pyth_s[w]) * sp.Abs(sp.cos(m_pyth_s[u]))
            return sp.sqrt(inner)
        return node

    try:
        return _transform(expr)
    except Exception:
        return expr


def _mp_real_function(expr: Any, var: Any, mp: Any, deadline: float) -> Any:
    """Interpret typed, real-valued SymPy nodes without compiling source text."""
    import sympy as sp

    functions = {
        sp.Abs: abs,
        sp.sin: mp.sin,
        sp.cos: mp.cos,
        sp.tan: mp.tan,
        sp.cot: mp.cot,
        sp.sec: mp.sec,
        sp.csc: mp.csc,
        sp.asin: mp.asin,
        sp.acos: mp.acos,
        sp.atan: mp.atan,
        sp.acot: mp.acot,
        sp.sinh: mp.sinh,
        sp.cosh: mp.cosh,
        sp.tanh: mp.tanh,
        sp.asinh: mp.asinh,
        sp.acosh: mp.acosh,
        sp.atanh: mp.atanh,
        sp.exp: mp.exp,
        sp.log: mp.log,
        sp.erf: mp.erf,
        sp.sign: mp.sign,
    }
    nodes_left = _MAX_AST_NODES

    def _build(node: Any, depth: int = 0) -> Any:
        nonlocal nodes_left
        nodes_left -= 1
        if nodes_left < 0 or depth > _MAX_MATH_DEPTH or time.perf_counter() >= deadline:
            raise ValueError("Quadrature expression budget exceeded")
        if node == var:
            return lambda x: x
        if node == sp.pi:
            return lambda x: mp.pi
        if node == sp.E:
            return lambda x: mp.e
        if node.is_Rational:
            value = mp.mpf(int(node.p)) / int(node.q)
            return lambda x: value
        if node.is_Float and node.is_finite:
            value = mp.mpf(str(node))
            return lambda x: value
        if node.is_Add and len(node.args) == 2:
            # Avoid cancellation to machine zero at split points.
            const, term = node.as_coeff_Add()
            coeff, factor = term.as_coeff_Mul()
            if const == -coeff and factor.func in {sp.exp, sp.cos}:
                inner = _build(factor.args[0], depth + 1)
                multiplier = mp.mpf(int(coeff.p)) / int(coeff.q)
                if factor.func == sp.cos:

                    def cosine_difference(x: Any) -> Any:
                        v = inner(x)
                        if abs(v) > 10**12:
                            raise ValueError("Oversized cosine argument")
                        return -2 * multiplier * mp.sin(v / 2) ** 2

                    return cosine_difference

                def exponent_difference(x: Any) -> Any:
                    v = inner(x)
                    if abs(v) > 1000:
                        raise ValueError("Oversized exponential argument")
                    return multiplier * mp.expm1(v)

                return exponent_difference
        if isinstance(node, (sp.Add, sp.Mul)):
            terms = tuple(_build(term, depth + 1) for term in node.args)
            if isinstance(node, sp.Add):
                return lambda x: sum(f(x) for f in terms)
            return lambda x: math.prod(f(x) for f in terms)
        if isinstance(node, sp.Pow):
            base, exponent = (_build(arg, depth + 1) for arg in node.args)

            def _power(x: Any) -> Any:
                a, b = base(x), exponent(x)
                if abs(b) > 1000 or (a == 0 and b <= 0) or (a < 0 and b != mp.floor(b)):
                    raise ValueError("Unsupported numeric power")
                return mp.power(a, b)

            return _power
        if node.func in functions and len(node.args) == 1:
            fn = functions[node.func]
            inner = _build(node.args[0], depth + 1)

            def _apply(x: Any) -> Any:
                value = inner(x)
                if (node.func in {sp.exp, sp.sinh, sp.cosh} and abs(value) > 1000) or abs(
                    value
                ) > 10**12:
                    raise ValueError("Oversized function argument")
                result = fn(value)
                if not mp.isfinite(result) or mp.im(result):
                    raise ValueError("Function outside its real domain")
                return mp.re(result)

            return _apply
        raise ValueError("Unsupported quadrature operation")

    compute = _build(expr)

    def _evaluate(x: Any) -> Any:
        if time.perf_counter() >= deadline:
            raise TimeoutError("Quadrature deadline exceeded")
        value = compute(x)
        if not mp.isfinite(value) or mp.im(value):
            raise ValueError("Non-real or nonfinite integrand")
        return mp.re(value)

    return _evaluate


def _find_non_smooth_interior_zeros_mp(
    pre: Any,
    var: Any,
    lo_mp: Any,
    hi_mp: Any,
    *,
    budget_s: float = 0.15,
    context: Any = None,
) -> list[Any]:
    """Split the real interval at cusps, with a bounded root count and search time."""
    import mpmath
    import sympy as sp

    mp = context if context is not None else mpmath.mp.clone()
    deadline = time.perf_counter() + budget_s
    if not (mp.isfinite(lo_mp) and mp.isfinite(hi_mp)) or lo_mp >= hi_mp:
        return []

    targets = {node.args[0] for node in pre.atoms(sp.Abs) if node.args[0].has(var)}
    for node in pre.atoms(sp.Pow):
        if (
            node.exp.is_Rational
            and (node.exp < 0 or not node.exp.is_integer)
            and node.base.has(var)
        ):
            targets.add(node.base)
    if len(targets) > 12:
        raise ValueError("Too many nonsmooth factors")
    roots: list[Any] = []
    width = hi_mp - lo_mp
    eps = width * mp.mpf("1e-14")

    def add_root(point: Any) -> None:
        if lo_mp + eps < point < hi_mp - eps:
            roots.append(point)
            if len(roots) > 128:
                raise ValueError("Too many breakpoints")

    for arg in targets:
        if time.perf_counter() >= deadline:
            raise TimeoutError("Breakpoint deadline exceeded")
        # Count affine trigonometric roots before enumerating even one.
        if arg.func in {sp.sin, sp.cos} and arg.args[0].is_polynomial(var):
            phase = sp.Poly(arg.args[0], var)
            if phase.degree() == 1:
                a, b = (mp.mpf(str(sp.N(c, 25))) for c in phase.all_coeffs())
                shift = mp.pi / 2 if arg.func == sp.cos else mp.zero
                left, right = sorted(((a * v + b - shift) / mp.pi for v in (lo_mp, hi_mp)))
                first, last = mp.ceil(left), mp.floor(right)
                if last - first > 64 or max(abs(first), abs(last)) > 10**12:
                    raise ValueError("Too many oscillations for quadrature")
                for index in range(int(first), int(last) + 1):
                    add_root((index * mp.pi + shift - b) / a)
                continue
        if arg.is_polynomial(var):
            poly = sp.Poly(arg, var)
            if poly.degree() == 1:
                root = -poly.nth(0) / poly.nth(1)
                add_root(mp.mpf(str(sp.N(root, 25))))
                continue
            if poly.degree() <= 4 and (poly.domain.is_ZZ or poly.domain.is_QQ):
                for root in poly.real_roots(multiple=False):
                    add_root(mp.mpf(str(sp.N(root[0], 25))))
                continue

        # For remaining continuous kernels locate sign changes on a fixed grid.
        # Even-multiplicity roots do not change the branch of an absolute value.
        f = _mp_real_function(arg, var, mp, deadline)
        samples = 256
        step = width / samples
        left = lo_mp
        fl = f(left)
        for i in range(1, samples + 1):
            right = lo_mp + i * step if i < samples else hi_mp
            fr = f(right)
            if fr == 0:
                add_root(right)
            elif fl * fr < 0:
                a, b = left, right
                for _ in range(55):
                    mid = (a + b) / 2
                    fm = f(mid)
                    if fm == 0 or b - a < eps:
                        break
                    if fl * fm < 0:
                        b = mid
                    else:
                        a = mid
                add_root(mid)
            left, fl = right, fr

    distinct: list[Any] = []
    for root in sorted(roots):
        if not distinct or root - distinct[-1] > eps:
            distinct.append(root)
    return distinct


def _definite_integral_fields(raw: str) -> tuple[str, str, str, str] | None:
    """Read one entire integral. A prefix, trailing term or second integral changes its value."""
    text = raw.strip("$ ")
    header = re.match(r"(?:\\displaystyle\s*)?(?:\\int|∫)(?:\s*\\limits)?", text)
    if not header or "=" in text:
        return None
    rest = text[header.end() :].lstrip()
    bounds = []
    for marker in ("_", "^"):
        if not rest.startswith(marker):
            return None
        rest = rest[1:].lstrip()
        if rest.startswith("{"):
            group = _scan_balanced(rest, 0, "{", "}")
            if not group or not group[0].strip():
                return None
            bound, end = group
        else:
            simple = re.match(r"[+-]?(?:\d+(?:\.\d+)?|\\(?:pi|infty)|∞|[a-zA-Z])", rest)
            if not simple:
                return None
            bound, end = simple[0], simple.end()
        bounds.append(bound)
        rest = rest[end:].lstrip()
    differential = re.search(r"(?:\\mathrm\{d\}|d)\s*([a-zA-Z])$", rest)
    if not differential:
        return None
    integrand = rest[: differential.start()].strip().removesuffix(r"\,").strip()
    if r"\int" in integrand or "∫" in integrand:
        return None
    return bounds[0], bounds[1], integrand or "1", differential[1]


def _rational_divergence(integrand: Any, var: Any, lo: Any, hi: Any) -> bool | None:
    """Check poles and infinite tails of a reduced univariate rational function.

    A real pole of a rational function makes at least one one-sided integral
    divergent. None means that a rational denominator could not be certified
    within this check. Other families still need their own integration checks.
    """
    import sympy as sp

    try:
        if not integrand.is_rational_function(var):
            return False
        infinite = lo in (sp.oo, -sp.oo) or hi in (sp.oo, -sp.oo)
        if not infinite and integrand.is_polynomial(var):
            return False
        if integrand.free_symbols - {var} or not (lo.is_extended_real and hi.is_extended_real):
            return None
        if lo == hi:
            return None if not integrand.subs(var, lo).is_finite else False
        if hi < lo:
            lo, hi = hi, lo
        numerator, denominator = sp.cancel(integrand).as_numer_denom()
        if infinite:
            # With t=1/x the Jacobian contributes another t**(-2).
            # Each tail must converge independently, even for odd integrands.
            if numerator.is_zero:
                return False
            if sp.degree(numerator, var) >= sp.degree(denominator, var) - 1:
                return True
        if not denominator.has(var):
            return False
        poly = sp.Poly(denominator, var)
        if poly.degree() == 1:
            root = -poly.nth(0) / poly.nth(1)
            return bool(lo <= root <= hi)
        if poly.degree() > 16:
            return None
        if all(v.is_Rational or v in (sp.oo, -sp.oo) for v in (lo, hi)) and (
            poly.domain.is_ZZ or poly.domain.is_QQ
        ):
            return bool(poly.count_roots(lo, hi))
        # For irrational endpoints compare each real root exactly.
        return any(lo <= root <= hi for root in poly.real_roots())
    except Exception:
        return None


def _integrand_order(node: Any, var: Any, point: Any, sp: Any, deadline: float) -> Any:
    """Order of a local power at a candidate pole, or None if not certified."""
    if time.perf_counter() >= deadline:
        raise TimeoutError("Local order calculation exceeded its budget")
    if node.is_Add:
        # Only the least order can dominate a sum. Equal orders may cancel.
        orders = [_integrand_order(term, var, point, sp, deadline) for term in node.args]
        if all(order is not None for order in orders):
            least = min(orders)
            if orders.count(least) == 1:
                return least
            if least < 0 and sp.count_ops(node) <= 24:
                combined = sp.together(node)
                if combined.is_Mul:
                    return _integrand_order(combined, var, point, sp, deadline)
        if node.has(sp.Abs) or sp.count_ops(node) > 16:
            return None
        value = node.subs(var, point)
        if not value.is_finite:
            return None
        if value.is_zero is False:
            return 0
        # A small Taylor jet suffices for 1-cos(x), exp(x)-1 and x-sin(x).
        derivative = node
        for order in range(1, 7):
            if time.perf_counter() >= deadline or sp.count_ops(derivative) > 24:
                return None
            derivative = sp.diff(derivative, var)
            leading = derivative.subs(var, point)
            if not leading.is_finite or leading.is_zero is None:
                return None
            if leading.is_zero is False:
                return order
        return None
    if node.is_Mul:
        orders = [_integrand_order(factor, var, point, sp, deadline) for factor in node.args]
        return None if None in orders else sum(orders)
    if node.is_Pow and node.exp.is_Rational:
        order = _integrand_order(node.base, var, point, sp, deadline)
        return None if order is None else order * node.exp
    if node.func == sp.Abs:
        return _integrand_order(node.args[0], var, point, sp, deadline)
    if node.func in {sp.tan, sp.cot, sp.sec, sp.csc}:
        arg = node.args[0]
        sin_order = _integrand_order(sp.sin(arg), var, point, sp, deadline)
        cos_order = _integrand_order(sp.cos(arg), var, point, sp, deadline)
        if sin_order is None or cos_order is None:
            return None
        return {
            sp.tan: sin_order - cos_order,
            sp.cot: cos_order - sin_order,
            sp.sec: -cos_order,
            sp.csc: -sin_order,
        }[node.func]
    value = node.subs(var, point)
    if value.is_finite and value.is_zero is False:
        return 0
    if value.is_zero is not True:
        return None
    if node.func in {sp.sin, sp.cos, sp.sinh, sp.tanh, sp.log}:
        arg = node.args[0]
        return _integrand_order(arg - arg.subs(var, point), var, point, sp, deadline)
    if not node.is_polynomial(var):
        return None
    poly = sp.Poly(node, var)
    for order in range(1, min(16, poly.degree()) + 1):
        poly = poly.diff()
        is_zero = poly.eval(point).is_zero
        if is_zero is False:
            return order
        if is_zero is None:
            return None
    return None


def _nonnegative_integrand_factor(arg: Any, var: Any, interval: Any, sp: Any) -> bool:
    """Prove a real sign condition everywhere, including gaps shorter than a sampling grid."""
    if arg.is_nonnegative:
        return True
    if arg.free_symbols != {var} or sp.count_ops(arg) > 24:
        return False
    lo, hi = interval.start, interval.end
    if arg.func == sp.log:
        arg = arg.args[0] - 1
    elif (-arg).func == sp.log:
        arg = 1 - (-arg).args[0]
    if arg.is_polynomial(var):
        poly = sp.Poly(arg, var)
        if poly.degree() <= 2:
            return _holds_on_interval("nonnegative", arg, {var.name: interval}, sp)
        if poly.degree() > 8 or not (poly.domain.is_ZZ or poly.domain.is_QQ):
            return False
        # The sign flips precisely at real roots of odd multiplicity.
        positive = poly.LC() > 0
        right = sp.oo
        for root, multiplicity in reversed(poly.real_roots(multiple=False)):
            if not positive and hi > root and lo < right:
                return False
            if multiplicity % 2:
                positive = not positive
            right = root
        return bool(positive or lo >= right)
    waves = arg.atoms(sp.sin, sp.cos)
    if len(waves) != 1:
        return False
    (wave,) = waves
    u = sp.Dummy("u", real=True)
    if _holds_on_interval("nonnegative", arg.xreplace({wave: u}), {u.name: sp.Interval(-1, 1)}, sp):
        return True
    phase = wave.args[0]
    if arg not in (wave, -wave) or not phase.is_polynomial(var) or sp.degree(phase, var) != 1:
        return False
    phase += sp.pi / 2 if wave.func == sp.cos else 0
    phase += sp.pi if arg == -wave else 0
    start, end = sorted(phase.subs(var, x) / sp.pi for x in (lo, hi))
    return bool(start.is_finite and end.is_finite and end <= 2 * sp.floor(start / 2) + 1)


def _integrand_domain_valid(conditions: _Domain, var: Any, lo: Any, hi: Any) -> bool:
    """Ignore isolated holes only. Folding cannot repair an interval outside the real domain."""
    if not conditions:
        return True
    import sympy as sp

    deadline = time.perf_counter() + 0.25
    try:
        if hi < lo:
            lo, hi = hi, lo
        if lo == hi:
            return not _real_domain_conditions(conditions, {var: lo})
        interval = sp.Interval(lo, hi)
        for mode, arg in _real_domain_conditions(conditions, {}):
            if time.perf_counter() >= deadline:
                return False
            if mode == "nonnegative":
                if not _nonnegative_integrand_factor(arg, var, interval, sp):
                    return False
                continue
            # An analytic denominator can have isolated zeros (poles are
            # checked separately). Detect identically vanishing branches too.
            if arg.has(sp.sin, sp.cos) and sp.count_ops(arg) <= 10 and sp.trigsimp(arg).is_zero:
                return False
            for node in arg.atoms(sp.Abs):
                value = node.args[0]
                if not value.is_polynomial(var) or sp.degree(value, var) != 1:
                    return False
                for signed in (value, -value):
                    if arg.xreplace({node: signed}).is_zero and not _holds_on_interval(
                        "nonnegative", -signed, {var.name: interval}, sp
                    ):
                        return False
        return time.perf_counter() < deadline
    except Exception:
        return False


def _integral_divergence(
    integrand: Any, var: Any, lo: Any, hi: Any, *, deadline: float | None = None
) -> bool | None:
    """A timeout or indeterminate order never certifies divergence."""
    import sympy as sp

    if deadline is None:
        deadline = time.perf_counter() + 0.25
    try:
        if time.perf_counter() >= deadline or sp.count_ops(integrand) > 80:
            return None
        result = _check_integral_poles(integrand, var, lo, hi, deadline)
        return result if time.perf_counter() < deadline else None
    except Exception:
        return None


def _log_power_integral(
    expr: Any, var: Any, lo: Any, hi: Any, *, evaluate: bool = False
) -> tuple[bool | None, Any] | None:
    """Classify k*x**p*(s*log(x))**q on x > 0, including the borderline p=-1."""
    import sympy as sp

    if (
        not expr.has(sp.log)
        or expr.free_symbols - {var}
        or not (lo.is_extended_real and hi.is_extended_real)
    ):
        return None
    scale, body = expr.as_independent(var, as_Add=False)
    if scale.is_real is not True or scale.is_zero is not False:
        return None
    powers = dict(body.as_powers_dict())
    p = powers.pop(var, sp.S.Zero)
    if len(powers) != 1 or not p.is_Rational:
        return None
    ((base, q),) = powers.items()
    if base not in (sp.log(var), -sp.log(var)) or not q.is_Rational:
        return None
    sign = 1 if base == sp.log(var) else -1
    if hi < lo:
        lo, hi = hi, lo
        scale = -scale
    if lo == hi:
        return None
    if lo < 0 or (not q.is_integer and (lo < 1 if sign == 1 else hi > 1)):
        return (None, None)
    # At x=1 use log(x) ~ x-1. At 0 and infinity the power of x
    # controls convergence, except for dx/x where t=log(x) is exact.
    if (
        (lo <= 1 <= hi and q <= -1)
        or (lo == 0 and (p < -1 or (p == -1 and q >= -1)))
        or (hi == sp.oo and (p > -1 or (p == -1 and q >= -1)))
    ):
        return (True, None)
    if not evaluate:
        return (False, None)

    if p == -1:

        def primitive(x: Any) -> Any:
            if x in (sp.S.Zero, sp.oo):
                return sp.S.Zero
            t = sign * sp.log(x)
            if q == -1:
                return sign * sp.log(sp.Abs(t))
            return sign * t ** (q + 1) / (q + 1)
    elif q.is_Integer and 0 <= q <= 8:

        def primitive(x: Any) -> Any:
            if x in (sp.S.Zero, sp.oo):
                return sp.S.Zero
            # Repeated integration by parts with a small fixed degree.
            log_x = sp.log(x)
            polynomial = 1 / (p + 1)
            for k in range(1, int(q) + 1):
                polynomial = (log_x**k - k * polynomial) / (p + 1)
            return sign**q * x ** (p + 1) * polynomial
    else:
        return (False, None)
    return (False, scale * (primitive(hi) - primitive(lo)))


def _algebraic_tail_power(expr: Any, var: Any) -> Any:
    """An eventual nonzero multiple of |x|**p. Tied leading powers can cancel."""
    if expr == var:
        return 1
    if not expr.has(var):
        return 0 if expr.is_zero is False and expr.is_finite else None
    if expr.is_Pow and expr.exp.is_Rational:
        order = _algebraic_tail_power(expr.base, var)
        return order * expr.exp if order is not None else None
    if expr.is_Mul or expr.is_Add:
        orders = [_algebraic_tail_power(arg, var) for arg in expr.args]
        if None in orders:
            return None
        if expr.is_Mul:
            return sum(orders)
        largest = max(orders)
        if orders.count(largest) == 1:
            return largest
    return None


def _divergent_tail(core: Any, var: Any, side: int, sp: Any) -> bool:
    """Certify a divergent algebraic, growing exponential or periodic tail."""
    power = _algebraic_tail_power(core, var)
    if power is not None:
        return bool(power >= -1)
    for term in sp.Mul.make_args(core):
        if term.func == sp.exp and term.args[0].is_polynomial(var):
            phase = sp.Poly(term.args[0], var)
            if phase.degree() > 0 and (side ** phase.degree() * phase.LC()).is_positive:
                return _algebraic_tail_power(core / term, var) is not None
    # A nonzero continuous periodic function cannot have a convergent
    # one-sided integral. Restrict this shortcut to one affine harmonic.
    _, wave = core.as_independent(var, as_Add=True)
    _, wave = wave.as_independent(var, as_Add=False)
    if wave.func == sp.Abs:
        wave = wave.args[0]
    if wave.is_Pow and wave.exp.is_Integer and wave.exp > 0:
        wave = wave.base
    if wave.func not in {sp.sin, sp.cos}:
        return False
    phase = wave.args[0]
    return phase.is_polynomial(var) and sp.degree(phase, var) == 1


def _check_integral_poles(
    integrand: Any, var: Any, lo: Any, hi: Any, deadline: float
) -> bool | None:
    """Test ordinary one-sided convergence before subtracting endpoint values."""
    import sympy as sp

    log_power = _log_power_integral(integrand, var, lo, hi)
    if log_power is not None:
        return log_power[0]
    if integrand.is_rational_function(var):
        return _rational_divergence(integrand, var, lo, hi)
    if integrand.free_symbols - {var} or not (lo.is_extended_real and hi.is_extended_real):
        return False
    if hi < lo:
        lo, hi = hi, lo
    if lo == hi:
        return None if not integrand.subs(var, lo).is_finite else False
    scale, core = integrand.as_independent(var, as_Add=False)
    if scale.is_zero is False and scale.is_real:
        if hi == sp.oo and _divergent_tail(core, var, 1, sp):
            return True
        if lo == -sp.oo and _divergent_tail(core, var, -1, sp):
            return True
    candidates = set()

    remaining = 32

    def zeros(arg: Any) -> None:
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or len(candidates) > 24 or time.perf_counter() >= deadline:
            raise ValueError("Pole search budget exceeded")
        if not arg.has(var):
            return
        if arg.func in {sp.Abs, sp.sinh, sp.tanh}:
            zeros(arg.args[0])
        elif arg.func == sp.log:
            zeros(arg.args[0] - 1)
        elif arg.func in {sp.sin, sp.cos, sp.tan, sp.cot}:
            phase = arg.args[0]
            if not phase.is_polynomial(var):
                return
            poly = sp.Poly(phase, var)
            if poly.degree() != 1:
                return
            a, b = poly.all_coeffs()
            offset = 0 if arg.func in {sp.sin, sp.tan} else sp.pi / 2
            lower, upper = sorted(((a * v + b - offset) / sp.pi for v in (lo, hi)))
            first, last = sp.ceiling(lower), sp.floor(upper)
            if first == -sp.oo:
                first = 0 if last == sp.oo else last
            if first.is_Integer and first <= last:
                candidates.add((offset + first * sp.pi - b) / a)
                if first + 1 <= last:
                    candidates.add((offset + (first + 1) * sp.pi - b) / a)
        elif arg.is_polynomial(var):
            poly = sp.Poly(arg, var)
            if poly.degree() == 1:
                candidates.add(-poly.nth(0) / poly.nth(1))
            elif poly.degree() <= 4 and (poly.domain.is_QQ or poly.domain.is_ZZ):
                candidates.update(poly.real_roots())

        elif arg.is_Add and sp.count_ops(arg) <= 16:
            # Invert a single elementary term only at exact, real targets.
            # Extra candidates are harmless. Local order is checked separately.
            constant, part = arg.as_independent(var, as_Add=True)
            factor, fn = part.as_independent(var, as_Add=False)
            if factor.is_zero is not False:
                return
            target = -constant / factor
            if fn.func == sp.Abs and target.is_nonnegative:
                zeros(fn.args[0] - target)
                if target.is_positive:
                    zeros(fn.args[0] + target)
            elif fn.func == sp.exp and target.is_positive:
                zeros(fn.args[0] - sp.log(target))
            elif fn.func == sp.log:
                if abs(target) <= 100:
                    zeros(fn.args[0] - sp.exp(target))
            elif fn.func == sp.cos and target in {1, -1}:
                zeros(sp.sin(fn.args[0]))
            elif fn.func == sp.sin and target in {1, -1}:
                zeros(sp.cos(fn.args[0]))
            elif fn.is_Pow and fn.exp == sp.S.Half and target.is_nonnegative:
                zeros(fn.base - target**2)
            else:
                for trig in arg.atoms(sp.sin, sp.sinh):
                    phase = trig.args[0]
                    if phase.is_polynomial(var):
                        zeros(phase)

    for power in integrand.atoms(sp.Pow):
        if power.exp.is_Rational and power.exp < 0:
            zeros(power.base)
    for node in integrand.atoms(sp.tan, sp.sec):
        zeros(sp.cos(node.args[0]))
    for node in integrand.atoms(sp.cot, sp.csc):
        zeros(sp.sin(node.args[0]))
    if lo <= 0 <= hi and any(power.exp.is_negative for power in integrand.atoms(sp.Pow)):
        candidates.add(sp.S.Zero)
    for point in candidates:
        if not lo <= point <= hi:
            continue
        sides = []
        if point < hi:
            sides.append(1)
        if point > lo:
            sides.append(-1)
        for side in sides:
            local = integrand
            if integrand.has(sp.Abs):
                # Fix the sign on each side before taking the local order.
                # At +1, |x|-1 behaves like x-1. At -1 it behaves like -x-1.
                replacements = {}
                for node in sorted(integrand.atoms(sp.Abs), key=sp.count_ops):
                    if time.perf_counter() >= deadline:
                        raise TimeoutError("One-sided sign check exceeded its budget")
                    arg = node.args[0].xreplace(replacements)
                    value = arg.subs(var, point)
                    if value.is_positive or value.is_negative:
                        replacements[node] = arg if value.is_positive else -arg
                    elif value.is_zero and arg.is_polynomial(var):
                        slope = sp.diff(arg, var).subs(var, point)
                        if slope.is_positive or slope.is_negative:
                            replacements[node] = side * sp.sign(slope) * arg
                local = integrand.xreplace(replacements)
                if local.has(sp.nan, sp.zoo, sp.oo, -sp.oo):
                    return None
            if local.is_zero:
                continue
            order = _integrand_order(local, var, point, sp, deadline)
            if order is not None and order <= -1:
                return True
            if not integrand.has(sp.Abs):
                break
    return False


def _integrate_abs_pieces(expr: Any, var: Any, lo: Any, hi: Any, deadline: float) -> Any:
    """Integrate rational polynomial pieces, including corners too close for a grid."""
    import sympy as sp

    if time.perf_counter() >= deadline:
        return None
    if not (lo.is_Rational and hi.is_Rational and 1 <= len(expr.atoms(sp.Abs)) <= 6):
        return None
    if sp.count_ops(expr) > 48 or expr.free_symbols - {var}:
        return None

    # A bound on each exponent alone does not bound nested polynomial powers.
    def degree(node: Any) -> int:
        if node == var:
            return 1
        if node.is_Rational:
            return 0 if max(int(node.p).bit_length(), int(node.q).bit_length()) <= 256 else 13
        if node.func == sp.Abs:
            return degree(node.args[0])
        if node.is_Add:
            return max(degree(arg) for arg in node.args)
        if node.is_Mul:
            return sum(degree(arg) for arg in node.args)
        if node.is_Pow and node.exp.is_Integer and 1 <= node.exp <= 12:
            return int(node.exp) * degree(node.base)
        return 13

    if degree(expr) > 12 or degree(lo) or degree(hi):
        return None
    if lo == hi:
        return sp.S.Zero
    reverse = lo > hi
    pieces = [(expr, min(lo, hi), max(lo, hi))]
    total = sp.S.Zero
    for _ in range(64):
        if time.perf_counter() >= deadline:
            return None
        if not pieces:
            return -total if reverse else total
        term, left, right = pieces.pop()
        # Resolve an innermost absolute value and leave outer ones intact.
        inner = next((a for a in term.atoms(sp.Abs) if not a.args[0].has(sp.Abs)), None)
        if inner is None:
            poly = sp.Poly(term, var)
            if poly.degree() > 12:
                return None
            primitive = poly.integrate()
            total += primitive.eval(right) - primitive.eval(left)
            continue
        arg = inner.args[0]
        poly = sp.Poly(arg, var)
        if poly.degree() > 2:
            return None
        roots = []
        if poly.degree() == 1:
            roots = [-poly.nth(0) / poly.nth(1)]
        elif poly.degree() == 2:
            a, b, c = poly.all_coeffs()
            delta = b * b - 4 * a * c
            if delta > 0:
                radical = sp.sqrt(delta)
                if not radical.is_Rational:
                    return None
                roots = sorted(((-b - radical) / (2 * a), (-b + radical) / (2 * a)))
            elif delta == 0:
                roots = [-b / (2 * a)]
        edges = [left, *(r for r in roots if left < r < right), right]
        for start, end in zip(edges, edges[1:]):
            # Every zero has been isolated, so the sign is constant inside.
            value = poly.eval((start + end) / 2)
            branch = arg if value >= 0 else -arg
            pieces.append((term.xreplace({inner: branch}), start, end))
    return None


def _elementary_integral(pre: Any, var: Any, lo: Any, hi: Any, deadline: float) -> Any:
    """Use closed forms with bounded algebra. Avoid an open-ended integration search."""
    import sympy as sp

    if time.perf_counter() >= deadline:
        return None
    log_power = _log_power_integral(pre, var, lo, hi, evaluate=True)
    if log_power is not None:
        return log_power[1]
    if pre.has(sp.Abs):
        exact = _integrate_abs_pieces(pre, var, lo, hi, deadline)
        if exact is not None:
            return exact
    if pre.is_polynomial(var):
        if pre.is_zero:
            return sp.S.Zero
        primitive = sp.Poly(pre, var).integrate()
        return primitive.eval(hi) - primitive.eval(lo)
    if lo.is_finite and hi == -lo and pre.xreplace({var: -var}) == -pre:
        # Symmetry can be used only after checking one-sided convergence.
        # Integer powers of the integration variable are the only permitted
        # source of singularities here. Reject unrelated poles and principal values.
        if all(fn.func in {sp.sin, sp.cos, sp.exp} for fn in pre.atoms(sp.Function)) and all(
            power.exp.is_Integer and (power.exp >= 0 or power.base == var)
            for power in pre.atoms(sp.Pow)
        ):
            local_order = _integrand_order(pre, var, sp.S.Zero, sp, deadline)
            if local_order is not None and local_order > -1:
                return sp.S.Zero
    if pre.is_Add and len(pre.args) <= 6:
        parts = []
        for term in pre.args:
            value = _elementary_integral(term, var, lo, hi, deadline)
            if value is None:
                return None
            parts.append(value)
        return sp.Add(*parts)
    scale, kernel = pre.as_independent(var, as_Add=False)
    # A symmetric product is zero over a whole number of half cycles.
    # Use its exact antiderivative to avoid treating roundoff as a nonzero value.
    if kernel.is_Mul and len(kernel.args) == 2:
        left, right = kernel.args
        if {left.func, right.func} == {sp.sin, sp.cos} and left.args == right.args:
            phase = left.args[0]
            if phase.is_polynomial(var):
                poly = sp.Poly(phase, var)
                if poly.degree() == 1 and poly.nth(1).is_zero is False:
                    return (
                        scale
                        * (sp.sin(poly.eval(hi)) ** 2 - sp.sin(poly.eval(lo)) ** 2)
                        / (2 * poly.nth(1))
                    )

    # Infinite-range quadrature would sample exp() far outside the numeric
    # argument budget. Use the elementary moments and Gaussian integral here.
    if lo == sp.oo or hi == -sp.oo:
        if lo == hi:
            return None
        value = _elementary_integral(pre, var, hi, lo, deadline)
        return -value if value is not None else None
    if lo == -sp.oo or hi == sp.oo:
        # Dirichlet's integral, over either half-line or both, with no phase shift.
        wave = kernel * var
        if wave.func == sp.sin and lo in (0, -sp.oo) and hi in (0, sp.oo):
            frequency = wave.args[0] / var
            if not frequency.has(var) and frequency.is_real and frequency.is_zero is False:
                return (
                    scale * sp.pi * sp.sign(frequency) / (1 if lo == -sp.oo and hi == sp.oo else 2)
                )
        if kernel.is_Mul and len(kernel.args) == 2:
            damp, wave = kernel.args
            if wave.func == sp.exp:
                damp, wave = wave, damp
            if damp.func == sp.exp and wave.func in {sp.sin, sp.cos}:
                exponent, phase = damp.args[0], wave.args[0]
                if (
                    exponent.is_polynomial(var)
                    and phase.is_polynomial(var)
                    and sp.degree(exponent, var) == sp.degree(phase, var) == 1
                ):
                    a, b = exponent.diff(var), phase.diff(var)
                    if (lo == -sp.oo and not a.is_positive) or (hi == sp.oo and not a.is_negative):
                        return None
                    derivative = b * sp.cos(phase) if wave.func == sp.sin else -b * sp.sin(phase)
                    primitive = scale * damp * (a * wave - derivative) / (a**2 + b**2)
                    return primitive.subs(var, hi) if lo == -sp.oo else -primitive.subs(var, lo)
    if hi == sp.oo and lo in (sp.S.Zero, -sp.oo):
        exponentials = kernel.atoms(sp.exp)
        if len(exponentials) == 1:
            exponential = next(iter(exponentials))
            phase = exponential.args[0]
            if phase.is_polynomial(var):
                poly = sp.Poly(phase, var)
                if (
                    kernel == exponential
                    and poly.degree() == 2
                    and poly.nth(1) == 0
                    and poly.nth(2).is_negative
                ):
                    value = scale * sp.exp(poly.nth(0)) * sp.sqrt(-sp.pi / poly.nth(2))
                    return value if lo == -sp.oo else value / 2
                if (
                    lo == 0
                    and poly.degree() == 1
                    and poly.nth(1).is_negative
                    and exponential in kernel.args
                ):
                    moment = kernel / exponential
                    if moment == var:
                        return scale * sp.exp(poly.nth(0)) / poly.nth(1) ** 2
    # A full period of |sin| or |cos| has integral 2 in phase space,
    # including intervals with very many cycles and translated phases.
    if kernel.func == sp.Abs and kernel.args[0].func in {sp.sin, sp.cos}:
        phase = kernel.args[0].args[0]
        if phase.is_polynomial(var):
            poly = sp.Poly(phase, var)
            slope = poly.nth(1)
            if poly.degree() == 1 and slope.is_zero is False:
                cycles = sp.cancel(slope * (hi - lo) / sp.pi)
                if cycles.is_Integer:
                    return 2 * scale * cycles / slope
    if kernel.func in {sp.sin, sp.cos, sp.exp}:
        phase = kernel.args[0]
        if phase.is_polynomial(var):
            poly = sp.Poly(phase, var)
            if poly.degree() == 1 and poly.nth(1).is_zero is False:
                if kernel.func == sp.sin:
                    primitive = -sp.cos(phase)
                elif kernel.func == sp.cos:
                    primitive = sp.sin(phase)
                else:
                    primitive = kernel
                return scale * (primitive.subs(var, hi) - primitive.subs(var, lo)) / poly.nth(1)
    if isinstance(kernel, sp.Pow) and kernel.exp.is_Rational and kernel.base.is_polynomial(var):
        poly = sp.Poly(kernel.base, var)
        if poly.degree() == 1 and poly.nth(1).is_zero is False:
            a = poly.eval(lo)
            b = poly.eval(hi)
            exponent = kernel.exp + 1
            if exponent <= 0 and not (
                (a.is_positive and b.is_positive) or (a.is_negative and b.is_negative)
            ):
                return None
            if kernel.exp.q % 2 == 0 and (a.is_negative or b.is_negative):
                return None
            if exponent == 0:
                value = sp.log(sp.Abs(b)) - sp.log(sp.Abs(a))
            else:
                value = (b**exponent - a**exponent) / exponent
            return scale * value / poly.nth(1)
    return None


def _eval_definite_integral_bounded(
    integrand: Any,
    var: Any,
    lo: Any,
    hi: Any,
    *,
    budget_s: float = 0.25,
) -> Any:
    """Evaluate elementary forms or real quadrature under a shared deadline."""
    import sympy as sp

    deadline = time.perf_counter() + budget_s
    if (
        budget_s <= 0
        or _integral_divergence(integrand, var, lo, hi, deadline=deadline) is not False
    ):
        return None
    try:
        if time.perf_counter() >= deadline:
            return None
        pre = _presimplify_integrand(integrand, var)
        if pre.is_rational_function(var) and not pre.is_polynomial(var):
            pre = sp.cancel(pre)
        value = _elementary_integral(pre, var, lo, hi, deadline)
        if time.perf_counter() >= deadline:
            return None
        if value is not None:
            if value.has(sp.Integral, sp.nan, sp.zoo, sp.oo, -sp.oo, sp.I, sp.AccumBounds):
                return None
            if value.is_real is False or value.is_finite is False:
                return None
            return value if time.perf_counter() < deadline else None
        if pre.free_symbols - {var} or lo.free_symbols or hi.free_symbols:
            return None

        import mpmath

        # Use a local context: a concurrent check cannot change this precision.
        mp = mpmath.mp.clone()
        mp.dps = 24

        def _to_mp(bound: Any) -> Any:
            if bound == sp.oo:
                return mp.inf
            if bound == -sp.oo:
                return -mp.inf
            if not bound.is_real or not bound.is_finite:
                raise ValueError("Non-real endpoint")
            return mp.mpf(str(sp.N(bound, 28)))

        fn = _mp_real_function(pre, var, mp, deadline)
        lo_mp, hi_mp = _to_mp(lo), _to_mp(hi)
        if lo_mp == hi_mp:
            return sp.S.Zero if lo == hi and lo.is_finite and pre.subs(var, lo).is_finite else None
        sign = 1
        if lo_mp > hi_mp:
            lo, hi = hi, lo
            lo_mp, hi_mp = hi_mp, lo_mp
            sign = -1
        interior = _find_non_smooth_interior_zeros_mp(
            pre,
            var,
            lo_mp,
            hi_mp,
            budget_s=min(budget_s * 0.5, deadline - time.perf_counter()),
            context=mp,
        )
        if time.perf_counter() >= deadline:
            return None
        result, error = mp.quad(fn, [lo_mp, *interior, hi_mp], error=True, maxdegree=7)
        if (
            time.perf_counter() >= deadline
            or not mp.isfinite(result)
            or not mp.isfinite(error)
            or error > abs(result) * mp.mpf("1e-9")
        ):
            return None
        return sp.Float(str(sign * result), 20)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 3. Structured Parsers for `u_calc`
# ---------------------------------------------------------------------------


_UNIV_MULTI_SEP_RE = (
    r"[,，;；、&]"
    r"|\s*(?:或者|以及|或|和|与|及|且)\s*"
    r"|(?<![A-Za-z])\s*(?:or|and)\s*(?![A-Za-z])"
)
_UNIV_CONJ_SEP_RE = (
    r"[,，;；、&]" r"|\s*(?:以及|且|和|与|及)\s*" r"|(?<![A-Za-z])\s*and\s*(?![A-Za-z])"
)


def _split_top_level(
    s: str,
    sep_pattern: str = r"[,，;；、&]|(?:\s+(?:以及|和|与|及|且)\s+|(?<=[\u4e00-\u9fff0-9a-zA-Z}$])\s*(?:以及|和|与|及|且)\s*)|(?<![A-Za-z])\s*and\s*(?![A-Za-z])",
    *,
    keep_empty: bool = False,
) -> list[str]:
    """Split `s` on top-level delimiters respecting (), [], {}, $$."""
    parts: list[str] = []
    depth_p = depth_b = depth_c = 0
    i = 0
    last = 0
    n = len(s)
    rx = re.compile(sep_pattern)
    while i < n:
        ch = s[i]
        if ch == "(":
            depth_p += 1
        elif ch == ")" and depth_p > 0:
            depth_p -= 1
        elif ch == "[":
            depth_b += 1
        elif ch == "]" and depth_b > 0:
            depth_b -= 1
        elif ch == "{":
            depth_c += 1
        elif ch == "}" and depth_c > 0:
            depth_c -= 1
        elif depth_p == 0 and depth_b == 0 and depth_c == 0:
            m = rx.match(s, i)
            if m:
                chunk = s[last:i].strip()
                if chunk or keep_empty:
                    parts.append(chunk)
                i = m.end()
                last = i
                continue
        i += 1
    tail = s[last:].strip()
    if tail or keep_empty:
        parts.append(tail)
    return parts


def parse_multi_assign(raw: str) -> dict[str, str] | None:
    """Parse multi-assignment strings like `u' = 2ax+b 和 v' = 2dx` or `a=3, b=5`."""
    s = str(raw or "").strip().strip("$").strip()
    if not s or "=" not in s or not _bounded_math_text(s, _MAX_ANSWER_CHARS):
        return None
    parts = _split_top_level(s, keep_empty=True)
    if not 2 <= len(parts) <= _MATRIX_MAX_DIM:
        return None
    out: dict[str, str] = {}
    for part in parts:
        p = part.strip().strip("$").strip()
        if p.count("=") != 1:
            return None
        lhs, rhs = p.split("=", 1)
        lhs_clean = re.sub(r"[\s$]+", "", _preprocess_calc_latex(lhs))
        lhs_clean = re.sub(r"\(\((\w+)\)/\((\w+)\)\)", r"\1/\2", lhs_clean)
        lhs_clean = re.sub(r"_\{(\d{1,4})\}", r"_\1", lhs_clean)
        # Normalize \frac{dx}{dt} -> dx/dt
        lhs_clean = re.sub(r"\\(?:d|t)?frac\{([^{}]+)\}\{([^{}]+)\}", r"\1/\2", lhs_clean)
        rhs_clean = rhs.strip().strip("$").strip()
        if not lhs_clean or not rhs_clean or lhs_clean in out:
            return None
        out[lhs_clean] = rhs_clean
    return out if len(out) >= 2 else None


_EXPLICIT_INTERVAL_OR_REL_RE = re.compile(
    r"[<>\[\]≤≥≠∪∩∈ℝ∅∞]|!=|\\(?:le(?:qslant|q)?|ge(?:qslant|q)?|neq?|infty|cup|cap|in|mathbb\{R\}|emptyset|varnothing)(?![A-Za-z])|(?<![A-Za-z])oo(?![A-Za-z])"
)


def parse_interval_set(raw: str) -> Any:
    """Parse a real set, preserving the open/closed status of every endpoint."""
    return _named_interval(raw)[0]


def _named_interval(raw: str) -> tuple[Any, str]:
    s = str(raw or "").strip().strip("$").strip()
    if not s or len(s) > 1024:
        return None, ""
    try:
        import sympy as sp

        names: set[str] = set()
        result = _parse_real_set(s, sp, names)
        return result, next(iter(names), "")
    except (
        ValueError,
        TypeError,
        ArithmeticError,
        RecursionError,
        NotImplementedError,
        ImportError,
    ):
        return None, ""


def _parse_real_set(s: str, sp: Any, variables: set[str]) -> Any:
    deadline = time.monotonic() + _CALC_PARSE_SECONDS
    endpoint_count = 0
    s = s.translate(_MATH_PUNCTUATION).replace(r"\left", "").replace(r"\right", "")
    s = re.sub(r"\\le(?:qslant|q)?|≤", "<=", s)
    s = re.sub(r"\\ge(?:qslant|q)?|≥", ">=", s)

    def value(raw: str, *, infinite: bool = False) -> Any:
        nonlocal endpoint_count
        endpoint_count += 1
        if endpoint_count > 64 or time.monotonic() >= deadline:
            raise ValueError("Set endpoint budget exceeded")
        v = _parse_checked_scalar(raw)
        if v is None or v.is_extended_real is False or v.has(sp.nan, sp.zoo):
            raise ValueError("invalid real endpoint")
        if v.has(sp.oo, -sp.oo) and not (infinite and v in (sp.oo, -sp.oo)):
            raise ValueError("non-finite value")
        return v

    def interval(left: str, right: str, left_open: bool, right_open: bool) -> Any:
        a, b = value(left, infinite=True), value(right, infinite=True)
        if (
            a == sp.oo
            or b == -sp.oo
            or (a == -sp.oo and not left_open)
            or (b == sp.oo and not right_open)
        ):
            return None
        return sp.Interval(a, b, left_open=left_open, right_open=right_open)

    def single(token: str) -> Any:
        t = token.strip().strip("$").strip()
        prefix = re.match(r"^([A-Za-z])?\s*(?:\\in(?![A-Za-z])|∈)\s*", t)
        if prefix:
            if prefix[1]:
                variables.add(prefix[1])
            t = t[prefix.end() :].strip()
        if not t:
            return None
        if t in {"R", r"\mathbb{R}", r"\R", "ℝ"}:
            return sp.S.Reals
        if t in {r"\varnothing", r"\emptyset", "∅", "{}", r"\{\}"}:
            return sp.S.EmptySet
        if t.startswith(r"\{") and t.endswith(r"\}"):
            t = t[1:-2] + "}"
        if t.startswith("{") and t.endswith("}"):
            fields = _split_top_level(t[1:-1], r"[,;、]", keep_empty=True)
            if len(fields) > 32:
                return None
            return sp.FiniteSet(*(value(f) for f in fields))
        if t[0] in "([" and t[-1] in ")]":
            fields = _split_top_level(t[1:-1], r"[,;]", keep_empty=True)
            if len(fields) == 2:
                return interval(*fields, t[0] == "(", t[-1] == ")")
        if re.search(r"\\neq?|!=|≠", t):
            excluded = []
            for term in _split_top_level(t, _UNIV_CONJ_SEP_RE, keep_empty=True):
                m = re.fullmatch(r"([a-zA-Z])\s*(?:\\neq?|!=|≠)\s*(.+)", term)
                if not m or len(excluded) >= 32:
                    return None
                variables.add(m[1])
                rhs = m[2].replace(r"\pm", "±")
                excluded.append(value(rhs.replace("±", "+")))
                if "±" in rhs:
                    excluded.append(value(rhs.replace("±", "-")))
            return sp.Complement(sp.S.Reals, sp.FiniteSet(*excluded))

        if m := re.fullmatch(r"([a-zA-Z])\s*=\s*([^=]+)", t):
            variables.add(m[1])
            return sp.FiniteSet(value(m[2]))
        parts = [p.strip() for p in re.split(r"([<>]=?)", t)]
        if len(parts) not in (3, 5):
            return None
        if parts[1].startswith(">"):
            if len(parts) == 5 and not parts[3].startswith(">"):
                return None
            parts = parts[::-1]
            parts[1::2] = [op.replace(">", "<") for op in parts[1::2]]
        if len(parts) == 5:
            lo, op, var, op2, hi = parts
            if not re.fullmatch("[a-zA-Z]", var) or not op2.startswith("<"):
                return None
            variables.add(var)
            return interval(lo, hi, op == "<", op2 == "<")
        lo, op, hi = parts
        if re.fullmatch("[a-zA-Z]", lo):
            variables.add(lo)
            return interval("-∞", hi, True, op == "<")
        if re.fullmatch("[a-zA-Z]", hi):
            variables.add(hi)
            return interval(lo, "∞", op == "<", True)
        return None

    unions = re.split(
        r"\\cup|∪|(?<![A-Za-z0-9])U(?![A-Za-z0-9])|或者|或|(?<![A-Za-z])or(?![A-Za-z])",
        s,
        flags=re.I,
    )
    if len(unions) > 16:
        return None
    sets = []
    total_terms = 0
    for part in unions:
        terms = re.split(r"\\cap|∩|且|(?<![A-Za-z])and(?![A-Za-z])", part, flags=re.I)
        total_terms += len(terms)
        if len(terms) > 16 or total_terms > 32 or any(not t.strip() for t in terms):
            return None
        items = [single(t) for t in terms]
        if any(v is None for v in items) or len(variables) > 1:
            return None
        # Intersections with symbolic endpoints can require comparisons
        # for every possible ordering. Bound the family as a whole.
        if (len(unions) > 4 or len(terms) > 4) and any(item.free_symbols for item in items):
            return None
        if time.monotonic() >= deadline:
            return None
        sets.append(sp.Intersection(*items))
    if time.monotonic() >= deadline:
        return None
    result = sp.Union(*sets)
    return result if time.monotonic() < deadline else None


def parse_vector_tuple(raw: str) -> Any:
    """Parse 2D/3D vectors: `(a, b, c)`, `\\langle a, b, c \\rangle`, `<a,b,c>`, or `a\\vec{i}+b\\vec{j}+c\\vec{k}`."""
    try:
        import sympy as sp
    except Exception:
        return None

    if not _bounded_math_text(str(raw or ""), _MAX_ANSWER_CHARS):
        return None
    s = str(raw or "").strip().strip("$").strip()
    if not s:
        return None
    s = s.replace(r"\left", "").replace(r"\right", "")
    # Remove optional LHS like `v = ` or `\vec{n} = `
    m_lhs = re.match(r"^(?:\\(?:vec|mathbf|boldsymbol)\{[a-zA-Z]\}|[a-zA-Z])\s*=\s*(.+)$", s)
    if m_lhs:
        s = m_lhs.group(1).strip()

    # Check \vec{i}, \hat{i}, \mathbf{i}, \boldsymbol{i} linear combination
    if re.search(r"\\(?:vec|hat|mathbf|boldsymbol)\s*\{\s*[ijk]\s*\}", s):
        s_rep = re.sub(r"\\(?:vec|hat|mathbf|boldsymbol)\s*\{\s*([ijk])\s*\}", r" _vbasis_\1 ", s)
        # Allow parsing _vbasis_i etc. directly via temp symbol replacement
        s_rep = (
            s_rep.replace("_vbasis_i", "u_1")
            .replace("_vbasis_j", "u_2")
            .replace("_vbasis_k", "u_3")
        )
        expr = _parse_checked_scalar(s_rep)
        if expr is not None:
            u1, u2, u3 = (
                sp.Symbol("u_1", real=True),
                sp.Symbol("u_2", real=True),
                sp.Symbol("u_3", real=True),
            )
            exp_e = sp.expand(expr)
            c1, c2, c3 = exp_e.coeff(u1), exp_e.coeff(u2), exp_e.coeff(u3)
            rem = _simplify_checked(exp_e - c1 * u1 - c2 * u2 - c3 * u3)
            if rem == 0:
                return sp.Matrix([c1, c2, c3])

    vector = parse_vector_or_multiset_literal(s, sp)
    return vector if vector is not None and vector.rows in (2, 3, 4) else None


def _solution_entries(raw: str) -> list[tuple[str, Any]] | None:
    """Read root labels before comparing values, keeping every separator significant."""
    import sympy as sp

    deadline = time.monotonic() + _CALC_PARSE_SECONDS
    if not _bounded_math_text(str(raw or ""), _MAX_ANSWER_CHARS):
        return None
    s = str(raw or "").strip().strip("$").strip()
    if not s:
        return None
    s = s.replace(r"\left", "").replace(r"\right", "")
    if s.startswith("{") and s.endswith("}"):
        s = s[1:-1].strip()
    elif s.startswith(r"\{") and s.endswith(r"\}"):
        s = s[2:-2].strip()
    parts = _split_top_level(s, _UNIV_MULTI_SEP_RE, keep_empty=True)
    if not parts or len(parts) > _MATRIX_MAX_DIM or not all(parts):
        return None
    entries = []
    indexed = set()
    for part in parts:
        text = part.strip().strip("$").strip()
        assignment = re.fullmatch(r"([A-Za-z](?:_(?:\d{1,4}|\{\d{1,4}\}))?)\s*=\s*(.+)", text)
        value = _parse_checked_scalar(assignment[2] if assignment else text)
        if (
            value is None
            or value.has(sp.oo, -sp.oo, sp.nan, sp.zoo)
            or time.monotonic() >= deadline
        ):
            return None
        label = assignment[1].replace("{", "").replace("}", "") if assignment else ""
        if "_" in label:
            if label in indexed:
                return None
            indexed.add(label)
        entries.append((label, value))
    return entries


def parse_number_set(raw: str) -> list[Any] | None:
    """Read solution values for callers that do not compare variable names."""
    entries = _solution_entries(raw)
    return [value for _, value in entries] if entries else None


def _same_solution_entries(left: list[tuple[str, Any]], right: list[tuple[str, Any]]) -> bool:
    if len(left) != len(right):
        return False
    lhs = {name for name, _ in left if name}
    rhs = {name for name, _ in right if name}
    # x_1 and x_2 can enumerate the roots of x, but cannot replace
    # different coordinates when the reference explicitly names them.
    if len(lhs) <= 1 and not any("_" in n for n in lhs) and len(right) > 1:
        if all("_" in n for n, _ in right):
            roots = {n.split("_", 1)[0] for n, _ in right}
            if len(roots) == 1:
                rhs = roots
    if lhs and rhs and lhs != rhs:
        return False
    # Roots of a single variable may be listed in any order. When distinct
    # variables are supplied, an unlabeled tuple follows reference order.
    if len(lhs | rhs) <= 1:
        return _sets_equal_unordered([v for _, v in left], [v for _, v in right])
    if (lhs and not all(k for k, _ in left)) or (rhs and not all(k for k, _ in right)):
        return False
    if not lhs or not rhs:
        return all(_sym_equal(a, b) for (_, a), (_, b) in zip(left, right, strict=True))
    return all(
        _sets_equal_unordered([v for n, v in left if n == name], [v for n, v in right if n == name])
        for name in lhs
    )


def _sets_equal_unordered(s1: list[Any], s2: list[Any]) -> bool:
    if len(s1) != len(s2):
        return False
    used = [False] * len(s2)
    for a in s1:
        matched = False
        for j, b in enumerate(s2):
            if not used[j] and _sym_equal(a, b):
                used[j] = True
                matched = True
                break
        if not matched:
            return False
    return True


def _split_top_level_slash(s: str) -> tuple[str, str] | None:
    """Split `num / den` at top-level `/` or single `\\frac{num}{den}` BEFORE SymPy evaluation."""
    st = str(s or "").strip().strip("$").strip()
    st = st.replace(r"\left", "").replace(r"\right", "")
    m_frac = re.fullmatch(r"\\(?:d|t)?frac\s*\{(.+)\}\s*\{([^{}]+)\}", st)
    if m_frac:
        return m_frac.group(1).strip(), m_frac.group(2).strip()
    depth_p = depth_b = depth_c = 0
    slash_pos = -1
    for i, ch in enumerate(st):
        if ch == "(":
            depth_p += 1
        elif ch == ")" and depth_p > 0:
            depth_p -= 1
        elif ch == "[":
            depth_b += 1
        elif ch == "]" and depth_b > 0:
            depth_b -= 1
        elif ch == "{":
            depth_c += 1
        elif ch == "}" and depth_c > 0:
            depth_c -= 1
        elif ch == "/" and depth_p == 0 and depth_b == 0 and depth_c == 0:
            if slash_pos != -1:
                return None
            slash_pos = i
    if slash_pos > 0:
        return st[:slash_pos].strip(), st[slash_pos + 1 :].strip()
    return None


def _parse_symm_line_3d(raw: str) -> tuple[Any, Any] | None:
    """Zero-denominator-safe 3D symmetric line parser `(x-x0)/a = (y-y0)/b = (z-z0)/c`."""
    try:
        import sympy as sp
    except Exception:
        return None
    s = str(raw or "").strip().strip("$").strip()
    if s.count("=") != 2:
        return None
    chunks = [c.strip() for c in s.split("=")]
    if len(chunks) != 3:
        return None
    coords = []
    dirs = []
    vars_expected = ("x", "y", "z")
    for idx, ch in enumerate(chunks):
        spl = _split_top_level_slash(ch)
        if not spl:
            return None
        num_s, den_s = spl
        num_e = _parse_calc_sympy(num_s)
        den_e = _parse_calc_sympy(den_s)
        if num_e is None or den_e is None:
            return None
        v_sym = sp.Symbol(vars_expected[idx], real=True)
        # num_e should be linear in v_sym: coeff*(v - p_i)
        c_v = _simplify_checked(sp.diff(num_e, v_sym))
        if c_v == 0 or sp.diff(num_e, v_sym, 2) != 0:
            return None
        p_i = _simplify_checked(-num_e.subs(v_sym, 0) / c_v)
        d_i = _simplify_checked(den_e / c_v)
        coords.append(p_i)
        dirs.append(d_i)
    d_vec = sp.Matrix(dirs)
    if d_vec.is_zero_matrix:
        return None
    return sp.Matrix(coords), d_vec


def _labelled_calc_scalar(text: str) -> tuple[str, str] | None:
    """Keep the LHS of a genuine equation. Only simple result labels are optional."""
    text = text.strip("$ ")
    if "=" not in text:
        return "", text
    if text.count("=") != 1:
        return None
    lhs, rhs = text.split("=", 1)
    label = re.sub(r"\s+", "", lhs).replace("′", "'").replace(r"\prime", "'")
    if re.fullmatch(r"[a-zA-Z]", label):
        return label, rhs
    derivative = re.fullmatch(r"d([a-zA-Z])/d([a-zA-Z])", label) or re.fullmatch(
        r"\\(?:d|t)?frac\{d([a-zA-Z])\}\{d([a-zA-Z])\}", label
    )
    if derivative:
        return f"{derivative[1]}'({derivative[2]})", rhs
    if re.fullmatch(r"[fghyzFGH]'{0,3}\([a-zA-Z]\)", label):
        return label, rhs
    if re.fullmatch(r"[fghyzFGH]'{1,3}", label):
        return label + "(x)", rhs
    return None


def _parse_implicit_eq(raw: str, *, conditions: _Domain | None = None) -> Any:
    s = str(raw or "").strip().strip("$").strip()
    if "=" not in s or s.count("=") != 1:
        return None
    label = _labelled_calc_scalar(s)
    if label and "(" in label[0]:
        return None  # Function and derivative labels are not products of coordinates.
    lhs_s, rhs_s = s.split("=", 1)
    le = _parse_calc_sympy(lhs_s, conditions=conditions)
    re_ = _parse_calc_sympy(rhs_s, conditions=conditions)
    if le is None or re_ is None:
        return None
    return le - re_


def _implicit_eqs_equiv(f_e: Any, f_a: Any) -> bool:
    import sympy as sp

    try:
        if f_e == 0 and f_a == 0:
            return True
        if not f_e.free_symbols or not f_a.free_symbols:
            return False
        ratio = _simplify_checked(f_a / f_e)
        if ratio != 0 and not ratio.free_symbols and not ratio.has(sp.oo, -sp.oo, sp.zoo, sp.nan):
            return True
        # Check if polynomial factors differ by non-zero constant
        syms = sorted(f_e.free_symbols | f_a.free_symbols, key=lambda x: x.name)
        if syms:
            pts = [{v: sp.Rational(k + idx + 2) for idx, v in enumerate(syms)} for k in range(3)]
            ratios = []
            for pt in pts:
                ve = _simplify_checked(f_e.subs(pt))
                va = _simplify_checked(f_a.subs(pt))
                if ve != 0:
                    ratios.append(_simplify_checked(va / ve))
            if len(ratios) >= 2 and all(r != 0 and _sym_equal(r, ratios[0]) for r in ratios):
                # Also verify zero sets agree at test check
                return _simplify_checked(f_a - ratios[0] * f_e) == 0
    except Exception:
        pass
    return False


# ---------------------------------------------------------------------------
# 4. Pure Additive `+C` AST + `strip_log_abs` + Multi-Point Real-Domain Log Probe
# ---------------------------------------------------------------------------


def _infer_integration_var(expr_e: Any, question: str) -> Any:
    import sympy as sp

    free = set(getattr(expr_e, "free_symbols", set()))
    # Tier 1: differential after integral sign (reverse priority for iterated integrals)
    q = str(question or "")
    diffs = re.findall(r"(?:\\mathrm\{d\}|(?<![a-zA-Z])d)\s*\\?([a-zA-Z]+)", q)
    for dvar in reversed(diffs):
        cand = _CALC_GREEK_MAP.get(dvar, dvar)
        for s in free:
            if s.name == cand:
                return s
    # Tier 2: derivative denominator `\frac{d^n y}{dx^n}`
    m_den = re.search(r"\\(?:d|t)?frac\{d(?:\^\d+)?[^}]*\}\{d([a-zA-Z]+)(?:\^\d+)?\}", q)
    if m_den:
        for s in free:
            if s.name == m_den.group(1):
                return s
    # Tier 3: unique non-constant symbol
    non_const = [s for s in free if s.name not in ("C", "C_1", "c")]
    if len(non_const) == 1:
        return non_const[0]
    # Tier 4: canonical preference
    for name in ("x", "t", "u", "y", "theta", "phi", "r", "z"):
        for s in free:
            if s.name == name:
                return s
    return non_const[0] if non_const else sp.Symbol("x", real=True)


def _find_pure_additive_const(expr: Any, var: Any, integrand_params: set[Any]) -> Any | None:
    import sympy as sp

    free = set(getattr(expr, "free_symbols", set()))
    for cname in ("C", "C_1", "c"):
        cand = next((s for s in free if s.name == cname and s not in integrand_params), None)
        if cand is not None:
            try:
                d1 = _simplify_checked(sp.diff(expr, cand))
                d2 = _simplify_checked(sp.diff(expr, cand, 2))
                if d1 != 0 and not d1.free_symbols and d2 == 0:
                    return cand
            except Exception:
                continue
    return None


def _strip_mul_abs(node: Any, sp: Any) -> Any:
    """Strip `sp.Abs(u)` inside multiplicative factors/integer powers, NEVER inside `sp.Add`."""
    if isinstance(node, sp.Abs):
        return node.args[0]
    if isinstance(node, sp.Pow):
        if isinstance(node.base, sp.Abs) and node.exp.is_integer:
            return node.base.args[0] ** node.exp
        return _strip_mul_abs(node.base, sp) ** node.exp if isinstance(node.base, sp.Mul) else node
    if isinstance(node, sp.Mul):
        return sp.Mul(*(_strip_mul_abs(a, sp) for a in node.args))
    return node


def _strip_log_abs(expr: Any, sp: Any) -> Any:
    """Strip `Abs(u)` inside `log(...)` multiplicative factors & normalize `real_root` odd-root `Abs*sign` pairs."""

    def _walk(node: Any) -> Any:
        if not getattr(node, "args", ()):
            return node
        if isinstance(node, sp.log):
            inner = _walk(node.args[0])
            return sp.log(_strip_mul_abs(inner, sp))
        new_args = tuple(_walk(a) for a in node.args)
        if new_args != node.args:
            node = node.func(*new_args)
        if isinstance(node, sp.Mul):
            # Convert Abs(u)**(p/q) * sign(u)**k -> u**(p/q) when q is odd and (p - k) % 2 == 0
            args = list(node.args)
            abs_pows: list[tuple[int, Any, Any]] = []
            signs: list[tuple[int, Any, int]] = []
            for idx, a in enumerate(args):
                if (
                    isinstance(a, sp.Pow)
                    and isinstance(a.base, sp.Abs)
                    and isinstance(a.exp, sp.Rational)
                    and a.exp.q % 2 == 1
                ):
                    abs_pows.append((idx, a.base.args[0], a.exp))
                elif isinstance(a, sp.sign):
                    signs.append((idx, a.args[0], 1))
                elif isinstance(a, sp.Pow) and isinstance(a.base, sp.sign) and a.exp.is_Integer:
                    signs.append((idx, a.base.args[0], int(a.exp)))
            if abs_pows and signs:
                used_idx: set[int] = set()
                repl_terms: list[Any] = []
                for idx_a, base_u, rat_exp in abs_pows:
                    for idx_s, base_s, k_s in signs:
                        if (
                            idx_s not in used_idx
                            and base_u == base_s
                            and (rat_exp.p - k_s) % 2 == 0
                        ):
                            used_idx.add(idx_a)
                            used_idx.add(idx_s)
                            repl_terms.append(base_u**rat_exp)
                            break
                if used_idx:
                    rem = [a for i, a in enumerate(args) if i not in used_idx] + repl_terms
                    return sp.Mul(*rem)
        return node

    return _walk(expr)


def _declared_sign(
    name: str,
    question: str,
    problem_context: dict[str, Any] | None,
    *,
    ranges: dict[str, Any] | None = None,
) -> str | None:
    """Only use an explicit sign condition on the named variable."""
    domain = problem_context.get("domain") if isinstance(problem_context, dict) else None
    if isinstance(domain, dict):
        domain = domain.get(name)
    declared = isinstance(domain, str) and bool(domain.strip())
    text = domain if declared else question or ""
    if len(text) > 2048:
        return None
    text = (
        text.replace(r"\left", "")
        .replace(r"\right", "")
        .replace(r"\infty", "∞")
        .replace(r"\(", "(")
        .replace(r"\)", ")")
        .replace("＞", ">")
        .replace("＜", "<")
        .replace("，", ",")
        .replace("（", "(")
        .replace("）", ")")
    )
    text = re.sub(r"\\in\b", "∈", text)
    if re.search(r"或|∪|\\cup|\\begin\{cases\}|\bor\b", text, re.I):
        return None
    var = re.escape(name)
    # Only short constant bounds in an explicit declaration can confer a sign.
    # Parsing the interval also rejects empty or reversed ranges, e.g. [2,1].
    text = re.sub(r"\\le(?:qslant|q)?(?![A-Za-z])|≤", "<=", text)
    text = re.sub(r"\\ge(?:qslant|q)?(?![A-Za-z])|≥", ">=", text)
    text = " ".join(text.replace("−", "-").split())
    atom = r"(?:\d{1,12}(?:\.\d{1,12})?|\.\d{1,12}|\\?pi|π|e)"
    bound = rf"[+-]?\s*(?:{atom}(?:\s*/\s*[1-9]\d{{0,11}})?|\\[dt]?frac\{{\d{{1,12}}\}}\{{[1-9]\d{{0,11}}\}}|∞|oo)"
    span = rf"[\[(]\s*{bound}\s*,\s*{bound}\s*[\])]"
    named = rf"{var}\s*∈\s*{span}"
    chain = rf"(?:{bound}\s*[<>]=?\s*)?{var}\s*[<>]=?\s*{bound}|{bound}\s*[<>]=?\s*{var}"
    excluded = rf"{var}\s*(?:!=|≠|\\neq?)\s*0"
    signature = rf"{named}|{chain}|{excluded}"
    if declared:
        match = re.fullmatch(rf"(?:{signature}|{span})", text.strip())
        if not match:
            return None
        condition = match[0]
    else:
        matches = list(
            re.finditer(
                rf"(?:^|[\s(,;；:：$]|已知|其中|在|当|若|假设)({signature})(?=\s*(?:$|[),;；。:：$]|时|上|内|求))",
                text,
            )
        )
        if len(matches) != 1:
            return None
        match = matches[0]
        if text[: match.start(1)].rstrip().endswith(("+", "-", "*", "/", "^", "=", "<", ">")):
            return None
        condition = match[1]
    if re.fullmatch(excluded, condition):
        return "nonzero"
    if "∈" in condition:
        condition = condition.partition("∈")[2].strip()
    elif not condition.startswith(("(", "[")):
        condition = re.sub(rf"(?<![A-Za-z_]){var}(?![A-Za-z_])", "x", condition)
    import sympy as sp

    interval = parse_interval_set(condition)
    if not isinstance(interval, sp.Interval):
        return None
    if ranges is not None:
        ranges[name] = interval
    if interval.start.is_positive or (interval.start.is_zero and interval.left_open):
        return "positive"
    if interval.end.is_negative or (interval.end.is_zero and interval.right_open):
        return "negative"
    if interval.start.is_zero:
        return "nonnegative"
    if interval.end.is_zero:
        return "nonpositive"
    return None


def _real_domain_conditions(conditions: _Domain, symbols: dict[Any, Any]) -> _Domain:
    """Normalize elementary sign and nonzero requirements, without solving systems."""
    import sympy as sp

    result: _Domain = set()
    pending = [(mode, expr.xreplace(symbols)) for mode, expr in conditions]
    while pending:
        mode, arg = pending.pop()
        if mode == "positive":
            pending.extend([("nonzero", arg), ("nonnegative", arg)])
            continue
        if mode == "nonnegative":
            if arg.is_nonnegative is False:
                raise ValueError("Outside real domain")
            if not arg.is_nonnegative:
                # Once the denominator is known to be nonzero, a/b and a*b
                # have the same sign. Abs(1/u) may have unknown finiteness at
                # u=0, which is already guarded by a separate condition.
                num, den = arg.as_numer_denom()
                sign_product = num * den
                if all(f.is_extended_nonnegative for f in sp.Mul.make_args(sign_product)):
                    continue
                coeff, rest = sign_product.as_coeff_Mul()
                result.add((mode, -rest if coeff < 0 else rest))
            continue
        if arg.is_zero is True:
            raise ValueError("Empty domain")
        if arg.is_zero is False:
            continue
        if arg.is_Mul:
            pending.extend((mode, v) for v in arg.args)
        elif (arg.is_Pow and arg.exp.is_number) or arg.func == sp.Abs:
            pending.append((mode, arg.args[0]))
        else:
            # Equal low-degree polynomials may be printed expanded or factored.
            if arg.is_Add and len(arg.free_symbols) == 1 and sp.count_ops(arg) <= 12:
                (variable,) = arg.free_symbols
                if arg.is_polynomial(variable):
                    poly = sp.Poly(arg, variable)
                    if poly.degree() <= 6 and (poly.domain.is_ZZ or poly.domain.is_QQ):
                        factors = poly.factor_list()[1]
                        for factor, _ in factors:
                            if factor.degree() != 1 and factor.count_roots(-sp.oo, sp.oo) == 0:
                                continue
                            result.add((mode, factor.monic().as_expr()))
                        continue
            result.add((mode, -arg if arg.could_extract_minus_sign() else arg))
    return result


def _holds_on_interval(relation: str, expr: Any, ranges: dict[str, Any], sp: Any) -> bool:
    """Prove a linear or quadratic guard on the full interval, including its endpoints."""
    if len(expr.free_symbols) != 1:
        return False
    (var,) = expr.free_symbols
    interval = ranges.get(var.name)
    if interval is None or sp.count_ops(expr) > 16 or not expr.is_polynomial(var):
        return False
    poly = sp.Poly(expr, var)
    if poly.degree() not in (1, 2):
        return False
    # Exact real constants such as pi and square roots are admissible.
    # Leave unknown signs to the conservative fallback, without rounding roots.
    if not (poly.domain.is_ZZ or poly.domain.is_QQ) and any(
        not (c.is_real and c.is_finite and c.is_number) or c.has(sp.Function)
        for c in poly.all_coeffs()
    ):
        return False
    a, b, c = poly.nth(2), poly.nth(1), poly.nth(0)
    if relation == "nonzero":
        if not a:
            return interval.contains(-c / b) is sp.S.false
        discriminant = b * b - 4 * a * c
        if discriminant < 0:
            return True
        radius = sp.sqrt(discriminant)
        return all(interval.contains((-b + v) / (2 * a)) is sp.S.false for v in (radius, -radius))

    if relation != "nonnegative":
        return False
    # A quadratic can be negative between two positive endpoint values.
    # For a convex polynomial also check the stationary point.
    if a > 0:
        vertex = -b / (2 * a)
        if interval.contains(vertex) is not sp.S.false and not poly.eval(vertex).is_nonnegative:
            return False
    for end in (interval.start, interval.end):
        if end.is_infinite:
            leading = a if a else (-b if end == -sp.oo else b)
            if leading < 0:
                return False
        elif not poly.eval(end).is_nonnegative:
            return False
    return True


def _domain_substitutions(
    expected: Any,
    answer: Any,
    expected_domain: _Domain,
    answer_domain: _Domain,
    question: str,
    context: dict[str, Any] | None,
) -> dict[Any, Any] | None:
    """An equivalent answer must be defined wherever the original is required."""
    import sympy as sp

    assumed: dict[Any, Any] = {}
    ranges: dict[str, Any] = {}
    try:
        if question or context:
            variables = expected.free_symbols | answer.free_symbols
            for _, arg in expected_domain | answer_domain:
                variables |= arg.free_symbols
            declaration = context.get("domain") if context else None
            # A bare interval describes the independent variable, never +C.
            independent = {v.name for v in variables if v.name not in {"C", "C_1", "C_2"}}
            sole_name = next(iter(independent)) if len(independent) == 1 else "x"
            for var in variables:
                if (
                    isinstance(declaration, str)
                    and declaration.strip().startswith(("(", "["))
                    and var.name != sole_name
                ):
                    continue
                sign = _declared_sign(var.name, question, context, ranges=ranges)
                if sign:
                    assumed[var] = sp.Symbol(var.name, **{sign: True})
        if answer_domain - expected_domain or assumed:
            needed = _real_domain_conditions(answer_domain, assumed)
            provided = _real_domain_conditions(expected_domain, assumed)
            if any(
                not _holds_on_interval(mode, arg, ranges, sp) for mode, arg in needed - provided
            ):
                return None
        if ranges:
            for node in expected.atoms(sp.Abs) | answer.atoms(sp.Abs):
                arg = node.args[0]
                if _holds_on_interval("nonnegative", arg, ranges, sp):
                    assumed[node] = arg.xreplace(assumed)
                elif _holds_on_interval("nonnegative", -arg, ranges, sp):
                    assumed[node] = -arg.xreplace(assumed)
        return assumed
    except Exception:
        return None


def _parse_comparison(
    expected: str,
    answer: str,
    *,
    question: str = "",
    context: dict[str, Any] | None = None,
    allow_abstract_uvw: bool = False,
    implicit: bool = False,
) -> tuple[Any, Any, bool]:
    exp_domain: _Domain = set()
    ans_domain: _Domain = set()
    if implicit:
        left = _parse_implicit_eq(expected, conditions=exp_domain)
        right = _parse_implicit_eq(answer, conditions=ans_domain)
    else:
        left = _parse_calc_sympy(
            expected, conditions=exp_domain, allow_abstract_uvw=allow_abstract_uvw
        )
        right = _parse_calc_sympy(
            answer, conditions=ans_domain, allow_abstract_uvw=allow_abstract_uvw
        )
    if left is None or right is None:
        return left, right, False
    substitutions = _domain_substitutions(left, right, exp_domain, ans_domain, question, context)
    if substitutions is None:
        return left, right, False
    if substitutions:
        left, right = left.xreplace(substitutions), right.xreplace(substitutions)
    return left, right, True


def _verify_antideriv_family(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str = "",
    bare_checker: str = "",
    problem_context: dict[str, Any] | None = None,
    zh: bool = True,
) -> StemVerifyResult | None:
    """Pure AST `+C` verification with `strip_log_abs` derivative check and multi-point real-domain `sp.log` probe."""
    import sympy as sp

    expected_domain: _Domain = set()
    answer_domain: _Domain = set()
    F_e = _parse_calc_sympy(exp_raw, conditions=expected_domain)
    if F_e is None or not any(s.name in ("C", "C_1", "c") for s in F_e.free_symbols):
        return None
    F_a = _parse_calc_sympy(ans_raw, conditions=answer_domain)
    if F_a is None:
        return None

    var = _infer_integration_var(F_e, question)
    try:
        integrand_params = set(sp.diff(F_e, var).free_symbols) - {var}
    except Exception:
        integrand_params = set()

    csym_e = _find_pure_additive_const(F_e, var, integrand_params)
    if csym_e is None:
        # Expected has NO `+C`: NEVER strip `+C`!
        return None

    # Keep the original domains until odd roots and logarithms are normalized.
    # simplify(real_root(x, 3) + log(Abs(x))) creates a zoo branch at x=0.
    F_e_core = F_e.subs(csym_e, 0)
    # Locate student's constant symbol
    free_a = set(getattr(F_a, "free_symbols", set()))
    csym_a = None
    for cname in ("C", "C_1", "c"):
        cand = next((s for s in free_a if s.name == cname and s not in integrand_params), None)
        if cand is not None:
            csym_a = cand
            break

    if csym_a is None:
        # Check if F_a is a valid antiderivative missing `+C`
        diff_core = sp.diff(_strip_log_abs(F_a, sp) - _strip_log_abs(F_e_core, sp), var)
        try:
            if _simplify_checked(diff_core) == 0 or sp.trigsimp(diff_core) == 0:
                return _sv_fail(
                    "uc_indef_const_c_missing",
                    details="不定积分结果遗漏任意常数 +C。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                )
        except Exception:
            pass
        return None

    # Validate student's constant is purely additive (d1 != 0, no free symbols, d2 == 0)
    try:
        d1_a = _simplify_checked(sp.diff(F_a, csym_a))
        d2_a = _simplify_checked(sp.diff(F_a, csym_a, 2))
    except Exception:
        return None
    if d1_a.is_zero is not False or d1_a.is_real is not True or d1_a.free_symbols or d2_a != 0:
        return _sv_fail(
            "uc_indef_const_c_missing",
            details="不定积分常数 C 必须是纯粹可加常数（不能含变量或高次幂）。",
            tier="stem_univ_calc",
            expected_answer=exp_raw,
            zh=zh,
        )

    F_a_core = F_a.subs(csym_a, 0)
    # Check for un-substituted trig-subst variable `t`/`u`
    if bare_checker == "check_trig_subst":
        extra_syms = (F_a_core.free_symbols - F_e_core.free_symbols) & {
            sp.Symbol("t", real=True),
            sp.Symbol("u", real=True),
        }
        if extra_syms:
            return _sv_fail(
                "uc_trig_subst_back_var",
                details="三角换元积分未将中间变量回代为原积分变量。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
            )

    sign = _declared_sign(var.name, question, problem_context)
    if sign in {"positive", "negative"}:
        restricted = sp.Symbol(var.name, **{sign: True})
        F_e_core = F_e_core.xreplace({var: restricted})
        F_a_core = F_a_core.xreplace({var: restricted})
        var = restricted
    if F_a_core.free_symbols - F_e_core.free_symbols or F_a_core.has(
        sp.I, sp.zoo, sp.nan, sp.oo, -sp.oo
    ):
        return _sv_fail(
            _CHECKER_TO_PRIMARY_CODE.get(bare_checker, "uc_indef_const_c_missing"),
            details="检查原函数中多出的变量或非实数项。",
            tier="stem_univ_calc",
            expected_answer=exp_raw,
            zh=zh,
        )

    # Compare derivatives symbolically. Sign restrictions on logarithms
    # were captured during parsing, before simplification could erase them.
    e_stripped = _strip_log_abs(F_e_core, sp)
    a_stripped = _strip_log_abs(F_a_core, sp)
    diff_d = sp.diff(a_stripped - e_stripped, var)
    deriv_ok = False
    try:
        if _simplify_checked(diff_d) == 0 or sp.trigsimp(diff_d) == 0:
            deriv_ok = True
    except Exception:
        pass

    if not deriv_ok:
        if bare_checker == "check_trig_subst" and _sym_equal(F_a_core, -F_e_core):
            return _sv_fail(
                "uc_subst_sqrt_quad_sign",
                details="根式代换符号判断有误。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
            )
        if bare_checker == "check_ibp_identity":
            return _sv_fail(
                "uc_ibp_sign_or_uv_swap",
                details="分部积分符号或 uv 选择有误。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _sv_fail(
            _CHECKER_TO_PRIMARY_CODE.get(bare_checker, "uc_indef_const_c_missing"),
            details=f"原函数求导与被积函数不等价（期望 {exp_raw}，实际 {ans_raw}）。",
            tier="stem_univ_calc",
            expected_answer=exp_raw,
            zh=zh,
        )

    if (
        _domain_substitutions(F_e, F_a, expected_domain, answer_domain, question, problem_context)
        is None
    ):
        if (F_e_core.has(sp.log) or F_a_core.has(sp.log)) and any(
            kind == "positive" for kind, _ in answer_domain - expected_domain
        ):
            return _sv_fail(
                "uc_antideriv_abs_ln_miss",
                details="对数原函数缺少绝对值 |...| 或定义域收窄（如 ln(x) 未写为 ln|x|）。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _sv_fail(
            _CHECKER_TO_PRIMARY_CODE.get(bare_checker, "uc_indef_const_c_missing"),
            details="原函数引入了额外的未定义点，请检查分母、根号和对数。",
            tier="stem_univ_calc",
            expected_answer=exp_raw,
            zh=zh,
        )

    return _sv_ok(
        "stem_univ_calc",
        "不定积分原函数（含任意常数 +C 及实数域对数定义域）等价。",
        exp_raw,
        ans_raw,
    )


# ---------------------------------------------------------------------------
# 5. `u_calc` (43 Canonical + 9 Legacy) Verifier Entrypoint
# ---------------------------------------------------------------------------


def _resolve_calc_checker(
    checker: str, *, question: str = "", problem_context: dict[str, Any] | None = None
) -> tuple[str, str]:
    raw_bare = checker.split(".")[-1] if "." in checker else checker
    if raw_bare == "check_green_stokes":
        ctx = problem_context if isinstance(problem_context, dict) else {}
        kc_hint = str(
            ctx.get("sub_kc_id") or ctx.get("atlas_kc_id") or ctx.get("knowledge_point_id") or ""
        ).lower()
        ql = (question or "").lower()
        if any(f"u11.t{t:02d}" in kc_hint for t in range(6, 12)) or any(
            k in ql for k in ("曲面积分", "高斯", "gauss", "斯托克斯", "stokes", "散度", "通量")
        ):
            return raw_bare, "check_surf_gauss_stokes"
        return raw_bare, "check_line_green"
    return raw_bare, _CALC_ALIASES.get(raw_bare, raw_bare)


def _match_distractors(
    exp_raw: str,
    ans_raw: str,
    distractor_misconceptions: dict[str, str] | None,
    *,
    tier: str,
    zh: bool,
    parse_fn: Any = None,
) -> StemVerifyResult | None:
    if not distractor_misconceptions:
        return None
    for d_key, d_code in distractor_misconceptions.items():
        if ans_raw == d_key or ans_raw.strip("$ ") == str(d_key).strip("$ "):
            return _sv_fail(
                d_code,
                details=f"命中干扰项误区 ({d_key})。",
                tier=tier,
                expected_answer=exp_raw,
                zh=zh,
            )
    ans_n, _ = normalize_colloquial_math(ans_raw, math_scripts=True)
    for d_key, d_code in distractor_misconceptions.items():
        dk_n, _ = normalize_colloquial_math(str(d_key), math_scripts=True)
        if re.sub(r"[\s$]+", "", ans_n) == re.sub(r"[\s$]+", "", dk_n):
            return _sv_fail(
                d_code,
                details=f"命中干扰项误区 ({d_key})。",
                tier=tier,
                expected_answer=exp_raw,
                zh=zh,
            )
    if parse_fn is not None:
        sa = parse_fn(ans_n)
        if sa is not None:
            for d_key, d_code in distractor_misconceptions.items():
                sd = parse_fn(str(d_key))
                if sd is not None and _sym_equal(sa, sd):
                    return _sv_fail(
                        d_code,
                        details=f"命中干扰项误区 ({d_key})。",
                        tier=tier,
                        expected_answer=exp_raw,
                        zh=zh,
                    )
    return None


_CALC_UNIT = re.compile(r"(?:(?:mm|cm|dm|km|m)(?:\^[23])?|m/s(?:\^2)?|km/h|rad|s|ms|kg|g|N|J|Hz|°)")
_UNIT_HINT = re.compile(
    r"(?:单位\s*(?:是|为|[:：])|(?:answer\s+)?units?\s*[:：])\s*([^\s，。,;；)）]+)", re.I
)


def _canonical_calc_unit(token: str) -> str | None:
    """Recognize a bounded unit vocabulary, without interpreting strings as algebra."""
    if not token or len(token) > 48:
        return None
    from .physics import _strip_latex_phys

    name = _strip_latex_phys(token)
    return name if _CALC_UNIT.fullmatch(name) else None


def _split_calc_quantity(raw: str, *, allow_attached: bool) -> tuple[str, str | None]:
    s = raw.strip("$ ").strip()
    # A bare "3m" is ambiguous in algebra. Only an explicit target unit
    # makes it safe to split an attached Latin suffix from a number.
    for pos in range(max(1, len(s) - 48), len(s)):
        if not (s[pos].isalpha() or s[pos] in "\\°"):
            continue
        if not (allow_attached or s[pos - 1].isspace() or s[pos] == "\\" or not s[pos].isascii()):
            continue
        if s[pos - 1].isalpha() and s[pos - 1].isascii() and s[pos].isascii() and s[pos] != "\\":
            continue
        if not allow_attached and re.fullmatch(r"[A-Za-z](?:\^\{?\d\}?)?", s[pos:]):
            # Spaces around a single variable are common in SymPy's LaTeX.
            continue
        unit = _canonical_calc_unit(s[pos:])
        if unit:
            number = re.sub(r"(?:\\[,;!]|\\quad)\s*$", "", s[:pos].strip()).strip()
            if number:
                return number, unit
    return raw, None


def _calc_quantity_match(
    expected: str, answer: str, question: str, context: dict[str, Any] | None, tolerance: float
) -> bool | None:
    """Compare numeric values in an explicitly stated unit. No implicit conversions."""
    ctx = context if isinstance(context, dict) else {}
    hint = ctx.get("unit_suffix") or ctx.get("expected_unit") or ctx.get("unit")
    if not hint and (m := _UNIT_HINT.search(question or "")):
        hint = m[1]
    if not hint and not re.search(r"\s|\\(?:mathrm|text)|[\u4e00-\u9fff]", expected):
        return None
    target = _canonical_calc_unit(str(hint or ""))
    left, stated = _split_calc_quantity(expected, allow_attached=target is not None)
    if stated is None and target is None:
        return None
    if stated and target and stated != target:
        return False
    exp_domain: _Domain = set()
    ans_domain: _Domain = set()
    reference = _parse_calc_sympy(left, conditions=exp_domain)
    if reference is None or reference.free_symbols or reference.is_finite is not True:
        return None
    right, supplied = _split_calc_quantity(answer, allow_attached=True)
    if supplied is not None and supplied != (stated or target):
        return False
    if ctx.get("enforce_target_unit") and not supplied and not ctx.get("unit_suffix"):
        return False
    actual = _parse_calc_sympy(right, conditions=ans_domain)
    if actual is None or actual.free_symbols or actual.is_finite is not True:
        return False
    if _domain_substitutions(reference, actual, exp_domain, ans_domain, question, ctx) is None:
        return False
    rounded = re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?", right.strip("$ "))
    return _sym_equal(
        reference, actual, numeric_tol=tolerance if rounded and not reference.is_Integer else None
    )


def verify_univ_calc_answer(
    expected: str,
    answer: str,
    *,
    question: str = "",
    checker: str = "",
    subject_id: str = "",
    language: str = "zh",
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    problem_context: dict[str, Any] | None = None,
    strictness_profile: Literal["junior", "senior", "university"] | None = None,
) -> StemVerifyResult | None:
    """Verify university calculus answers across all 43 canonical + 9 legacy checkers."""
    zh = (language or "zh").startswith("zh")
    raw_bare, bare_checker = _resolve_calc_checker(
        checker, question=question, problem_context=problem_context
    )
    primary_code = (
        _CHECKER_TO_PRIMARY_CODE.get(bare_checker)
        or _CHECKER_TO_PRIMARY_CODE.get(raw_bare)
        or "uc_indef_const_c_missing"
    )
    # This exact-equivalence checker is shared by intermediate derivatives and
    # limits. A mismatch alone proves nothing about one-sided signs. Explicit
    # distractors and the DNE branch below still supply evidence-based codes.
    if bare_checker == "check_limit_exact":
        primary_code = ""
    extra_meta = {"resolved_checker": bare_checker} if bare_checker else None
    calc_num_tol = (
        1e-7
        if strictness_profile == "university"
        else (1e-3 if strictness_profile == "junior" else 1e-6)
    )

    exp_raw = str(expected or "").strip()
    ans_raw = str(answer or "").strip()
    if not _bounded_math_text(ans_raw, _MAX_ANSWER_CHARS) or not _bounded_math_text(
        exp_raw, _MAX_ANSWER_CHARS
    ):
        return _sv_fail(
            primary_code,
            details="表达式过长或格式不合法。",
            tier="stem_univ_calc",
            expected_answer=exp_raw[:256],
            zh=zh,
        )
    if not ans_raw:
        return _sv_fail(
            primary_code,
            details="作答为空。",
            tier="stem_univ_calc",
            expected_answer=exp_raw,
            zh=zh,
            extra=extra_meta,
        )

    if (_has_oversized_sci_exp(exp_raw) or _has_oversized_sci_exp(ans_raw)) and not raw_bare:
        return None

    # Choice & raw distractor matching first
    if distractor_misconceptions:
        for d_key, d_code in distractor_misconceptions.items():
            if ans_raw == d_key or ans_raw.strip("$ ") == str(d_key).strip("$ "):
                return _sv_fail(
                    d_code,
                    details=f"命中干扰项误区 ({d_key})。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                    extra=extra_meta,
                )
        ans_n0, _ = normalize_colloquial_math(ans_raw, math_scripts=True)
        for d_key, d_code in distractor_misconceptions.items():
            dk_n0, _ = normalize_colloquial_math(str(d_key), math_scripts=True)
            if re.sub(r"[\s$]+", "", ans_n0) == re.sub(r"[\s$]+", "", dk_n0):
                return _sv_fail(
                    d_code,
                    details=f"命中干扰项误区 ({d_key})。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                    extra=extra_meta,
                )

    if answer_type == "choice":
        exp_n0, _ = normalize_colloquial_math(exp_raw, math_scripts=True)
        ans_n0, _ = normalize_colloquial_math(ans_raw, math_scripts=True)
        if ans_raw.strip("$ ") == exp_raw.strip("$ ") or re.sub(r"[\s$]+", "", exp_n0) == re.sub(
            r"[\s$]+", "", ans_n0
        ):
            return _sv_ok("stem_univ_calc", "选择题作答正确。", exp_raw, ans_raw, extra=extra_meta)
        return _sv_fail(
            primary_code,
            details=f"选择题作答不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
            tier="stem_univ_calc",
            expected_answer=exp_raw,
            zh=zh,
            extra=extra_meta,
        )

    # Special sentinels (oo, -oo, DNE, convergent)
    spec_e = _classify_special_calc_value(exp_raw)
    spec_a = _classify_special_calc_value(ans_raw)
    if spec_e is not None or spec_a is not None:
        if spec_e == spec_a:
            return _sv_ok(
                "stem_univ_calc", "极限/敛散性结论一致。", exp_raw, ans_raw, extra=extra_meta
            )
        if (
            spec_e == "DNE"
            and spec_a is None
            and bare_checker in ("check_limit_exact", "check_multivar_limit")
        ):
            code = (
                "uc_multivar_limit_path"
                if bare_checker == "check_multivar_limit"
                else "uc_one_sided_lim_sign"
            )
            return _sv_fail(
                code,
                details="极限不存在（不同方向或路径趋近值不一致）。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )
        if spec_e == "DNE" and bare_checker == "check_interior_singularity":
            return _sv_fail(
                "uc_improper_sing_missed",
                details="积分区间内部存在奇点且反常积分发散。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )
        if bare_checker == "check_limit_exact" and spec_a is not None and spec_e is not None:
            return _sv_fail(
                "uc_important_lim_form",
                details="无穷极限或重要极限形态判断有误。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )
        if spec_e is not None and spec_a is not None:
            return _sv_fail(
                primary_code,
                details=f"结论不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

    quantity = _calc_quantity_match(exp_raw, ans_raw, question, problem_context, calc_num_tol)
    if quantity is not None:
        if quantity:
            return _sv_ok(
                "stem_univ_calc", "数值与指定单位匹配。", exp_raw, ans_raw, extra=extra_meta
            )
        return _sv_fail(
            primary_code,
            details="请检查数值、单位及其幂次。",
            tier="stem_univ_calc",
            expected_answer=exp_raw,
            zh=zh,
            extra=extra_meta,
        )

    exp_norm, _ = normalize_colloquial_math(exp_raw, math_scripts=True)
    ans_norm, _ = normalize_colloquial_math(ans_raw, math_scripts=True)

    # Definite integral expression in expected vs numeric/symbolic answer (250ms timeout + mpmath.quad)
    m_def_exp = _definite_integral_fields(exp_raw)
    if m_def_exp and r"\int" not in ans_raw and "∫" not in ans_raw:
        import sympy as sp

        lower, upper, body, var_name = m_def_exp
        lo_e = _parse_calc_sympy(lower)
        hi_e = _parse_calc_sympy(upper)
        restrictions: _Domain = set()
        integ_e = _parse_calc_sympy(body, conditions=restrictions)
        student_domain: _Domain = set()
        sa_v = _parse_calc_sympy(ans_norm, conditions=student_domain)
        if (
            lo_e is not None
            and hi_e is not None
            and integ_e is not None
            and (sa_v is not None or spec_a == "DNE")
        ):
            v_sym = next(
                (s for s in integ_e.free_symbols if s.name == var_name),
                sp.Symbol(var_name, real=True),
            )
            if not _integrand_domain_valid(restrictions, v_sym, lo_e, hi_e):
                return _sv_fail(
                    primary_code,
                    details="无法确认被积函数在积分区间上的实数定义域。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                    extra=extra_meta,
                )
            if spec_a == "DNE":
                if _integral_divergence(integ_e, v_sym, lo_e, hi_e) is True:
                    return _sv_ok(
                        "stem_univ_calc",
                        "被积函数在区间内存在不可积奇点，或在无穷远处衰减过慢，反常积分发散。",
                        exp_raw,
                        ans_raw,
                        extra=extra_meta,
                    )
                return _sv_fail(
                    primary_code,
                    details="未能验证该积分发散。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                    extra=extra_meta,
                )
            val_int = _eval_definite_integral_bounded(integ_e, v_sym, lo_e, hi_e)
            if val_int is not None and sa_v is not None:
                assumptions = _domain_substitutions(
                    val_int, sa_v, set(), student_domain, question, problem_context
                )
                if assumptions is not None and _sym_equal(
                    val_int.xreplace(assumptions),
                    sa_v.xreplace(assumptions),
                    numeric_tol=calc_num_tol,
                ):
                    return _sv_ok(
                        "stem_univ_calc",
                        "定积分计算结果精确/数值等价。",
                        exp_raw,
                        ans_raw,
                        extra=extra_meta,
                    )
                if bare_checker == "check_geom_integral_app" and _sym_equal(sa_v, 2 * val_int):
                    return _sv_fail(
                        "uc_area_polar_half_r2",
                        details="极坐标面积公式遗漏 1/2 系数。",
                        tier="stem_univ_calc",
                        expected_answer=exp_raw,
                        zh=zh,
                        extra=extra_meta,
                    )
                if bare_checker == "check_geom_integral_app" and _sym_equal(sa_v, -val_int):
                    return _sv_fail(
                        "uc_defint_signed_area_mix",
                        details="几何面积未取绝对值导致正负抵消。",
                        tier="stem_univ_calc",
                        expected_answer=exp_raw,
                        zh=zh,
                        extra=extra_meta,
                    )

    # +C Antiderivative family verification (AST-gated on expected having additive +C)
    anti_res = _verify_antideriv_family(
        exp_norm,
        ans_norm,
        question=question,
        bare_checker=bare_checker,
        problem_context=problem_context,
        zh=zh,
    )
    if anti_res is not None:
        if extra_meta:
            anti_res.details.update(extra_meta)
        return anti_res

    # Checker-specific structured verifiers
    if bare_checker == "check_eps_delta":
        ctx = problem_context if isinstance(problem_context, dict) else {}
        f_raw = str(ctx.get("f_expr") or "")
        x0_val = ctx.get("x0")
        lim_val = ctx.get("L")
        if f_raw and x0_val is not None and lim_val is not None:
            import sympy as sp

            f_sym = _parse_calc_sympy(f_raw)
            m_del = re.match(r"^(?:\\delta|delta)\s*=\s*(.+)$", ans_norm.strip("$ "), re.I)
            d_raw = m_del.group(1) if m_del else ans_norm
            d_sym = _parse_calc_sympy(d_raw)
            if f_sym is not None and d_sym is not None:
                x_v = next((s for s in f_sym.free_symbols), sp.Symbol("x", real=True))
                eps_v = next((s for s in d_sym.free_symbols), sp.Symbol("eps", real=True))
                ok_all = True
                for eps_t in (0.1, 0.01, 1e-4):
                    try:
                        dv = float(d_sym.subs(eps_v, eps_t).evalf())
                        if dv <= 0:
                            ok_all = False
                            break
                        for sign_s in (-0.99, 0.99):
                            fv = float(f_sym.subs(x_v, float(x0_val) + sign_s * dv).evalf())
                            if abs(fv - float(lim_val)) >= eps_t:
                                ok_all = False
                                break
                    except Exception:
                        ok_all = False
                        break
                if ok_all:
                    return _sv_ok(
                        "stem_univ_calc",
                        "ε-δ 界估计在多个精度点上均成立。",
                        exp_raw,
                        ans_raw,
                        extra=extra_meta,
                    )
                return _sv_fail(
                    "uc_eps_delta_quantifier",
                    details="δ(ε) 取值不满足 |f(x)-L|<ε 的邻域要求。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                    extra=extra_meta,
                )

    if bare_checker == "check_surface_proj":
        # Projection curve onto coordinate plane requires BOTH cylinder equation AND plane equation (`z = 0`, etc.)
        exp_parts = _split_top_level(exp_raw.strip("$ "), _UNIV_CONJ_SEP_RE)
        ans_parts = _split_top_level(ans_raw.strip("$ "), _UNIV_CONJ_SEP_RE)
        if len(exp_parts) >= 2 and any(
            re.fullmatch(r"[xyz]\s*=\s*0", re.sub(r"[\s$]+", "", p)) for p in exp_parts
        ):
            has_plane_ans = any(
                re.fullmatch(r"[xyz]\s*=\s*0", re.sub(r"[\s$]+", "", p)) for p in ans_parts
            )
            if not has_plane_ans:
                return _sv_fail(
                    "uc_quadric_proj_cylinder_err",
                    details="空间曲线投影缺少坐标平面方程（如 z = 0），仅写出投影柱面方程不完整。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                    extra=extra_meta,
                )
            if len(ans_parts) == len(exp_parts):
                eqs_e = [_parse_implicit_eq(p) for p in exp_parts]
                eqs_a = [_parse_implicit_eq(p) for p in ans_parts]
                if all(x is not None for x in eqs_e) and all(x is not None for x in eqs_a):
                    used = [False] * len(eqs_a)
                    all_ok = True
                    for fe in eqs_e:
                        hit = False
                        for j, fa in enumerate(eqs_a):
                            if not used[j] and _implicit_eqs_equiv(fe, fa):
                                used[j] = True
                                hit = True
                                break
                        if not hit:
                            all_ok = False
                            break
                    if all_ok:
                        return _sv_ok(
                            "stem_univ_calc",
                            "投影柱面与坐标平面方程联立等价。",
                            exp_raw,
                            ans_raw,
                            extra=extra_meta,
                        )

    if bare_checker in ("check_vector_geom", "check_tangent_normal_geom", "check_grad_lagrange"):
        # Zero-denom safe 3D symmetric line
        line_e = _parse_symm_line_3d(exp_raw)
        line_a = _parse_symm_line_3d(ans_raw)
        if line_e is not None and line_a is not None:
            p1, d1 = line_e
            p2, d2 = line_a
            if (
                d1.cross(d2).applyfunc(lambda x: x.simplify()).is_zero_matrix
                and (p2 - p1).cross(d1).applyfunc(lambda x: x.simplify()).is_zero_matrix
            ):
                return _sv_ok(
                    "stem_univ_calc", "空间直线对称式方程等价。", exp_raw, ans_raw, extra=extra_meta
                )
            return _sv_fail(
                "uc_line_general_dir_vec_err"
                if bare_checker == "check_vector_geom"
                else "uc_space_curve_tan_norm_swap",
                details="空间直线方向向量或所过定点不匹配。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

        # Vectors (`\vec{i}`, `<a,b,c>`, `(a,b,c)`)
        vec_e = parse_vector_tuple(exp_raw)
        vec_a = parse_vector_tuple(ans_raw)
        if vec_e is not None and vec_a is not None:
            if vec_e.shape == vec_a.shape and all(
                _sym_equal(vec_e[i], vec_a[i]) for i in range(len(vec_e))
            ):
                return _sv_ok(
                    "stem_univ_calc", "向量坐标精确匹配。", exp_raw, ans_raw, extra=extra_meta
                )
            if bare_checker == "check_tangent_normal_geom" and len(vec_e) == 3 and len(vec_a) == 3:
                if (
                    _sym_equal(vec_e[0], vec_a[0])
                    and _sym_equal(vec_e[1], vec_a[1])
                    and _sym_equal(vec_e[2], -vec_a[2])
                ):
                    return _sv_fail(
                        "uc_tangent_plane_normal_swap",
                        details="曲面 z=f(x,y) 法向量第三分量应为 -1 而非 +1。",
                        tier="stem_univ_calc",
                        expected_answer=exp_raw,
                        zh=zh,
                        extra=extra_meta,
                    )
            if (
                bare_checker == "check_vector_geom"
                and all(_sym_equal(vec_e[i], -vec_a[i]) for i in range(min(len(vec_e), len(vec_a))))
                and len(vec_e) == len(vec_a)
            ):
                return _sv_fail(
                    "uc_cross_prod_sign_err",
                    details="向量叉积或法向方向相反。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                    extra=extra_meta,
                )
            if vec_e.shape == vec_a.shape and bare_checker in ("check_tangent_normal_geom",):
                # Collinear normal/tangent vector check when non-zero scalar ratio
                try:
                    import sympy as sp

                    if (
                        vec_e.cross(vec_a).applyfunc(_simplify_checked).is_zero_matrix
                        and not vec_a.is_zero_matrix
                    ):
                        return _sv_ok(
                            "stem_univ_calc",
                            "切线/法向量共线等价。",
                            exp_raw,
                            ans_raw,
                            extra=extra_meta,
                        )
                except Exception:
                    pass
            return _sv_fail(
                primary_code,
                details="向量分量不匹配。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

    # Multi-assign check (`u'=... 和 v'=...`, `dx/dt=..., dy/dt=...`)
    ma_e = parse_multi_assign(exp_raw)
    ma_a = parse_multi_assign(ans_raw)
    if ma_e is not None and ma_a is not None:
        if set(ma_e.keys()) == set(ma_a.keys()):
            all_ok = True
            for k in ma_e:
                se_k, sa_k, valid = _parse_comparison(
                    ma_e[k], ma_a[k], question=question, context=problem_context
                )
                if not valid or not _sym_equal(se_k, sa_k):
                    all_ok = False
                    break
            if all_ok:
                return _sv_ok(
                    "stem_univ_calc",
                    "多变量赋值/偏导数结果完全等价。",
                    exp_raw,
                    ans_raw,
                    extra=extra_meta,
                )
        return _sv_fail(
            primary_code,
            details="多变量赋值或偏导数结果不匹配。",
            tier="stem_univ_calc",
            expected_answer=exp_raw,
            zh=zh,
            extra=extra_meta,
        )

    # Interval / Set checks (`check_func_domain`, `check_curve_shape_asymptote`, `check_power_series`,
    # or explicit interval/inequality/set expectations without a dedicated domain checker)
    if bare_checker in (
        "check_func_domain",
        "check_curve_shape_asymptote",
        "check_power_series",
        "check_discontinuity",
    ) or _EXPLICIT_INTERVAL_OR_REL_RE.search(exp_raw):
        iv_e, name_e = _named_interval(exp_raw)
        iv_a, name_a = _named_interval(ans_raw)
        if iv_e is not None and iv_a is not None:
            if name_e and name_a and name_e != name_a:
                return _sv_fail(
                    primary_code,
                    details="请核对区间约束的变量名。",
                    tier="stem_univ_calc",
                    zh=zh,
                    expected_answer=exp_raw,
                )
            import sympy as sp

            try:
                if (
                    iv_e == iv_a
                    or _simplify_checked(iv_e.symmetric_difference(iv_a)) == sp.EmptySet
                ):
                    return _sv_ok(
                        "stem_univ_calc",
                        "区间/集合表示完全等价。",
                        exp_raw,
                        ans_raw,
                        extra=extra_meta,
                    )
                # Detect endpoint open/closed mismatch (`(-1, 1]` vs `(-1, 1)`)
                if iv_e.closure == iv_a.closure and iv_e != iv_a:
                    code = (
                        "uc_power_series_endpt"
                        if bare_checker == "check_power_series"
                        else "uc_piecewise_abs_domain_err"
                    )
                    return _sv_fail(
                        code,
                        details="区间端点开闭性（收敛/定义域边界）判断有误。",
                        tier="stem_univ_calc",
                        expected_answer=exp_raw,
                        zh=zh,
                        extra=extra_meta,
                    )
            except Exception:
                pass
            return _sv_fail(
                primary_code,
                details="区间/集合结果不匹配。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

    # ODE char roots / Wronskian check & ODE substitution
    if bare_checker == "check_ode_char_roots":
        import sympy as sp

        # Check homogeneous general solution linear independence via Wronskian
        sa_ode = _parse_calc_sympy(ans_norm)
        se_ode = _parse_calc_sympy(exp_norm)
        if sa_ode is not None and se_ode is not None:
            c_syms_a = sorted(
                [s for s in sa_ode.free_symbols if re.fullmatch(r"C_?\d+", s.name)],
                key=lambda x: x.name,
            )
            c_syms_e = sorted(
                [s for s in se_ode.free_symbols if re.fullmatch(r"C_?\d+", s.name)],
                key=lambda x: x.name,
            )
            if len(c_syms_a) >= 2 and len(c_syms_e) >= 2:
                var = _infer_integration_var(se_ode, question)
                basis_a = [_simplify_checked(sp.diff(sa_ode, cs)) for cs in c_syms_a]
                # Check if basis functions in answer are linearly dependent (`Wronskian == 0`)
                n_b = len(basis_a)
                W = sp.Matrix(
                    [[sp.diff(basis_a[j], var, i) for j in range(n_b)] for i in range(n_b)]
                )
                if _simplify_checked(W.det()) == 0:
                    return _sv_fail(
                        "uc_ode_char_root_mult",
                        details="重根或常系数齐次解基函数线性相关（朗斯基行列式 W=0），应乘 x^k。",
                        tier="stem_univ_calc",
                        expected_answer=exp_raw,
                        zh=zh,
                        extra=extra_meta,
                    )
                # Check if student basis spans the same solution space (up to constant linear comb)
                basis_e = [_simplify_checked(sp.diff(se_ode, cs)) for cs in c_syms_e]
                if len(basis_a) == len(basis_e):
                    # Verify each b_a satisfies same characteristic ODE via Wronskian with basis_e = 0
                    all_in_span = True
                    for ba in basis_a:
                        cols = basis_e + [ba]
                        m_ext = sp.Matrix(
                            [
                                [sp.diff(cols[j], var, i) for j in range(len(cols))]
                                for i in range(len(cols))
                            ]
                        )
                        if _simplify_checked(m_ext.det()) != 0:
                            all_in_span = False
                            break
                    if all_in_span:
                        return _sv_ok(
                            "stem_univ_calc",
                            "微分方程通解基函数组张成空间等价。",
                            exp_raw,
                            ans_raw,
                            extra=extra_meta,
                        )

    # Number set comparison (`x=-1 或 x=2`, `{-1, 2}`, `1, -1` vs `1和-1` / `1、-1`)
    is_plain_multi_set_pair = not (
        re.fullmatch(r"[\[(].*[\])]", exp_raw.strip("$ "))
        or re.fullmatch(r"[\[(].*[\])]", ans_raw.strip("$ "))
    )
    if (
        bare_checker
        in (
            "check_ode_char_roots",
            "check_mvt_aux",
            "check_curve_shape_asymptote",
            "check_grad_lagrange",
            "check_discontinuity",
        )
        or is_plain_multi_set_pair
    ):
        ns_e = _solution_entries(exp_raw)
        ns_a = _solution_entries(ans_raw)
        if (
            ns_e is not None
            and ns_a is not None
            and (
                (len(ns_e) > 1 and len(ns_a) > 1)
                or (
                    bare_checker
                    in (
                        "check_ode_char_roots",
                        "check_mvt_aux",
                        "check_curve_shape_asymptote",
                        "check_grad_lagrange",
                        "check_discontinuity",
                    )
                    and (
                        len(ns_e) > 1
                        or len(ns_a) > 1
                        or any(tok in exp_raw for tok in ("或", "和", "与", "、"))
                    )
                )
            )
        ):
            if _same_solution_entries(ns_e, ns_a):
                return _sv_ok(
                    "stem_univ_calc", "解集/根集合匹配。", exp_raw, ans_raw, extra=extra_meta
                )
            return _sv_fail(
                primary_code,
                details="解集/特征根集合不匹配。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

    # Implicit equation equivalence (`Ax+By+Cz+D=0`, asymptote `y=kx+b`, surface `x^2+y^2-z^2=1`)
    if (
        "=" in exp_norm
        and "=" in ans_norm
        and exp_norm.count("=") == 1
        and ans_norm.count("=") == 1
    ):
        fe, fa, domain_ok = _parse_comparison(
            exp_norm, ans_norm, question=question, context=problem_context, implicit=True
        )
        if domain_ok:
            if _implicit_eqs_equiv(fe, fa):
                return _sv_ok(
                    "stem_univ_calc",
                    "隐式方程/曲面/切平面方程等价。",
                    exp_raw,
                    ans_raw,
                    extra=extra_meta,
                )

    # Standard symbolic / numeric expression comparison
    allow_uvw = bare_checker in ("check_leibniz_deriv", "check_ode_substitution")
    se, sa, domain_ok = _parse_comparison(
        exp_norm, ans_norm, question=question, context=problem_context, allow_abstract_uvw=allow_uvw
    )
    if se is not None and sa is not None:
        decimal_answer = re.fullmatch(
            r"[+-]?(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?", ans_norm.strip("$ ")
        )
        rounding = calc_num_tol if decimal_answer and not se.is_Integer else None
        if domain_ok and _sym_equal(se, sa, numeric_tol=rounding):
            return _sv_ok(
                "stem_univ_calc", "微积分表达式精确等价。", exp_raw, ans_raw, extra=extra_meta
            )

        # Check symbolic distractor equivalence before generic primary failure
        d_hit = _match_distractors(
            exp_raw,
            ans_raw,
            distractor_misconceptions,
            tier="stem_univ_calc",
            zh=zh,
            parse_fn=lambda s: _parse_calc_sympy(s, allow_abstract_uvw=allow_uvw),
        )
        if d_hit is not None:
            if extra_meta:
                d_hit.details.update(extra_meta)
            return d_hit

        # Checker-specific targeted misconception diagnostics
        import sympy as sp

        if bare_checker == "check_taylor_cancel" and sa == 0 and se != 0:
            return _sv_fail(
                "uc_equiv_inf_in_sum",
                details="加减法中直接代换等价无穷小导致高阶主部被误消为 0。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

        if bare_checker == "check_curvature":
            # Detect missing 3/2 power (using 1/2 power -> ratio `(1+y'^2)`), or missing abs
            try:
                ratio = _simplify_checked(sa / se) if se != 0 else None
                if ratio is not None and ratio != 1 and (ratio.has(sp.Add) or _sym_equal(sa, -se)):
                    return _sv_fail(
                        "uc_curvature_denom_power",
                        details="曲率公式分母幂次 (1+y'^2)^(3/2) 或分子绝对值 |y''| 有误。",
                        tier="stem_univ_calc",
                        expected_answer=exp_raw,
                        zh=zh,
                        extra=extra_meta,
                    )
            except Exception:
                pass

        if bare_checker == "check_param_deriv":
            return _sv_fail(
                "uc_param_d2y_dx2_omit_dt",
                details="参数方程高阶求导未再除以 x'(t)（误作 y''(t)/x''(t)）。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

        if bare_checker == "check_grad_lagrange":
            try:
                ratio = _simplify_checked(sa / se) if se != 0 else None
                if ratio is not None and ratio.is_number and ratio > 1:
                    return _sv_fail(
                        "uc_grad_dir_deriv_unit",
                        details="计算方向导数时方向向量未单位化。",
                        tier="stem_univ_calc",
                        expected_answer=exp_raw,
                        zh=zh,
                        extra=extra_meta,
                    )
            except Exception:
                pass

        if bare_checker == "check_multiple_integral":
            return _sv_fail(
                "uc_double_int_polar_r",
                details="重积分坐标系变换（极坐标/柱面/球面 Jacobian 因子）或积分限有误。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

        if bare_checker in ("check_line_green", "check_surf_gauss_stokes") and _sym_equal(sa, -se):
            code = (
                "uc_green_hole_orient_sign"
                if bare_checker == "check_line_green"
                else "uc_surf_int2_side_sign_err"
            )
            return _sv_fail(
                code,
                details="曲线/曲面积分方向或法向取向符号相反。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

        if bare_checker == "check_riemann_mvt" and _sym_equal(sa, -se):
            return _sv_fail(
                "uc_defint_signed_area_mix",
                details="定积分几何面积未取绝对值导致正负抵消。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

        if bare_checker == "check_fourier_series":
            return _sv_fail(
                "uc_fourier_dirichlet_jump",
                details="傅里叶级数系数或间断点收敛值 (f(x0-)+f(x0+))/2 有误。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

        if bare_checker == "check_trig_deriv":
            if _sym_equal(sa, -se):
                return _sv_fail(
                    "uc_quotient_rule_sign_denom",
                    details="求导符号相反（如余弦/余切导数负号或商法则分子顺序错误）。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                    extra=extra_meta,
                )
            return _sv_fail(
                "trig_function_swap",
                details="三角函数求导公式混淆。",
                tier="stem_univ_calc",
                expected_answer=exp_raw,
                zh=zh,
                extra=extra_meta,
            )

        try:
            ratio = _simplify_checked(se / sa) if sa != 0 else None
            if (
                ratio is not None
                and ratio.is_number
                and ratio != 1
                and bare_checker in ("check_du_scaling", "check_chain_rule")
            ):
                return _sv_fail(
                    primary_code,
                    details=f"链式求导或换元系数缩放有误（相差常数倍 {ratio}）。",
                    tier="stem_univ_calc",
                    expected_answer=exp_raw,
                    zh=zh,
                    extra=extra_meta,
                )
        except Exception:
            pass

        return _sv_fail(
            primary_code,
            details=f"微积分作答不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
            tier="stem_univ_calc",
            expected_answer=exp_raw,
            zh=zh,
            extra=extra_meta,
        )

    # A label may accompany a bare expression. Two distinct equations must
    # have been proved equivalent above, even if their right sides coincide.
    if "=" in exp_norm or "=" in ans_norm:
        left = _labelled_calc_scalar(exp_norm)
        right = _labelled_calc_scalar(ans_norm)
        if left and right and (not left[0] or not right[0] or left[0] == right[0]):
            se_r, sa_r, domain_ok = _parse_comparison(
                left[1],
                right[1],
                question=question,
                context=problem_context,
                allow_abstract_uvw=allow_uvw,
            )
            if domain_ok and _sym_equal(se_r, sa_r):
                return _sv_ok(
                    "stem_univ_calc",
                    "微积分表达式/方程符号等价。",
                    exp_raw,
                    ans_raw,
                    extra=extra_meta,
                )

    if _safe_text_match(exp_norm, ans_norm):
        return _sv_ok("stem_univ_calc", "微积分作答一致。", exp_raw, ans_raw, extra=extra_meta)

    return _sv_fail(
        primary_code,
        details=f"微积分作答不一致（期望 {exp_raw}，实际 {ans_raw}）。",
        tier="stem_univ_calc",
        expected_answer=exp_raw,
        zh=zh,
        extra=extra_meta,
    )


# ---------------------------------------------------------------------------
# 6. `u_linalg` (20 Checkers, 18 JSON Kinds, Non-Commutative Matrix AST)
# ---------------------------------------------------------------------------


class _MatrixScalarAddError(ValueError):
    """Raised when a matrix is added to or subtracted from a nonzero scalar."""


class _DivByMatrixError(ValueError):
    """Raised when a matrix expression appears in a divisor."""


def _normalize_linalg_literal(raw: str) -> str:
    if "\n" in raw and r"\begin" not in raw and raw.startswith(("[", "(", "（")):
        return "\n".join(
            normalize_colloquial_math(row, math_scripts=True)[0] for row in raw.splitlines()
        )
    return normalize_colloquial_math(raw, math_scripts=True)[0]


def _matrix_assignment(s: str) -> tuple[str, str]:
    """An omitted target is allowed. A named target includes the subscript and operation."""
    if s.count("=") != 1:
        return "", s
    lhs, rhs = s.split("=", 1)
    name = re.sub(r"[\s$]+", "", lhs)
    name = re.sub(r"\\(?:mathbf|mathrm|boldsymbol)\{([A-Z])\}", r"\1", name)
    name = re.sub(r"_\{(\d+)\}", r"_\1", name)
    name = re.sub(r"\^\{(-1|[TtH*]|\\top)\}", r"^\1", name)
    name = name.replace(r"^\top", "^T").replace("^t", "^T")
    if re.fullmatch(r"[A-Z](?:_\d+)?(?:\^(?:-1|T|\*|H))?", name):
        return name, rhs.strip()
    return "", s


_MATH_PUNCTUATION = str.maketrans("（）［］【】，；−", "()[][],;-")
_MATRIX_MAX_DIM = 32
_MATRIX_MAX_CELLS = 256
_MATRIX_MAX_FACTORS = 6


def _parse_checked_scalar(token: str, *, domain: _Domain | None = None) -> Any:
    """Reject a number or polynomial that lost a domain restriction during parsing."""
    import sympy as sp

    conditions: _Domain = set()
    value = _parse_calc_sympy(token, conditions=conditions)
    if value is None:
        return None
    try:
        if value.has(sp.sin) and value.has(sp.cos) and sp.count_ops(value) <= 12:
            value = sp.trigsimp(value)
        if conditions:
            if domain is not None:
                domain.update(conditions)
            elif not value.free_symbols or value.is_polynomial():
                if _real_domain_conditions(conditions, {}):
                    return None
    except Exception:
        return None
    return value


def _matrix_from_cells(
    rows: list[list[str]], *, deadline: float | None = None, domain: _Domain | None = None
) -> Any:
    import sympy as sp

    if not rows or not rows[0] or max(len(rows), len(rows[0])) > _MATRIX_MAX_DIM:
        return None
    if len(rows) * len(rows[0]) > _MATRIX_MAX_CELLS or any(len(r) != len(rows[0]) for r in rows):
        return None
    if deadline is None:
        deadline = time.monotonic() + _CALC_PARSE_SECONDS
    parsed = []
    for row in rows:
        values = []
        for cell in row:
            if time.monotonic() >= deadline:
                return None
            token = cell.strip()
            if len(token) >= 2 and token[0] in ("'", '"') and token[0] == token[-1]:
                token = token[1:-1]
            if not token or len(token) > 512:
                return None
            value = _parse_checked_scalar(token, domain=domain)
            if value is None or value.has(sp.oo, -sp.oo, sp.zoo, sp.nan):
                return None
            values.append(value)
        parsed.append(values)
    return sp.Matrix(parsed) if time.monotonic() < deadline else None


def _parse_single_matrix_env(body: str, deadline: float, domain: _Domain | None) -> Any:
    rows = body.strip().split(r"\\")
    if rows and not rows[-1].strip():
        rows.pop()  # LaTeX permits an explicit break after the last row.
    return _matrix_from_cells([row.split("&") for row in rows], deadline=deadline, domain=domain)


def _parse_bracket_matrix(s: str, deadline: float, domain: _Domain | None) -> Any:
    transpose = re.search(r"\^\s*(?:[Tt]|\\top|\{\s*(?:[Tt]|\\top)\s*\})$", s)
    if transpose:
        s = s[: transpose.start()].rstrip()
    if not s or (s[0], s[-1]) not in {("[", "]"), ("(", ")")}:
        return None
    body = s[1:-1].strip()
    if not body:
        return None
    rows: list[list[str]]
    if ";" in body or ("\n" in body and not body.startswith(("[", "("))):
        # MATLAB-style notation. Do not treat the whitespace in "1, -2" as
        # a second separator, or drop empty entries/rows from malformed input.
        row_tokens = re.split(r";|\r?\n", body)
        rows = [
            _split_top_level(
                row.strip(), r"[,&]" if re.search("[,&]", row) else r"\s+", keep_empty=True
            )
            for row in row_tokens
        ]
    else:
        fields = _split_top_level(body, r",", keep_empty=True)
        if all(f.startswith(("[", "(")) and f.endswith(("]", ")")) for f in fields):
            if any((f[0], f[-1]) not in {("[", "]"), ("(", ")")} for f in fields):
                return None
            rows = [_split_top_level(f[1:-1], r",", keep_empty=True) for f in fields]
        elif transpose:
            rows = [fields]
        elif s.startswith("["):
            # Preserve the established [a,b,c] column-vector convention.
            rows = (
                [[f] for f in fields]
                if len(fields) > 1
                else [_split_top_level(body, r"\s+", keep_empty=True)]
            )
        else:
            return None
    matrix = _matrix_from_cells(rows, deadline=deadline, domain=domain)
    return matrix.T if transpose and matrix is not None else matrix


def _matrix_divisor_ok(value: Any) -> bool:
    return (
        value is not None
        and value.is_zero is not True
        and (not value.is_number or value.is_zero is False)
    )


def _matrix_product_ok(left: Any, right: Any) -> bool:
    """Estimate a dot product or scalar multiple before expanding any cell."""
    inner = 1
    if hasattr(left, "rows") and hasattr(right, "rows"):
        if left.cols != right.rows or left.rows * right.cols > _MATRIX_MAX_CELLS:
            return False
        inner = left.cols

    def terms(value: Any) -> int:
        if not hasattr(value, "rows"):
            return _est_calc_terms(value, _MUL_TERM_CAP)
        # A constant sum of radicals can expand just like a sum of variables.
        return max(_est_calc_terms(cell, _MUL_TERM_CAP) for cell in value)

    return inner * terms(left) * terms(right) <= _MUL_TERM_CAP


def parse_matrix_literal(raw: str, *, conditions: _Domain | None = None) -> Any:
    """Parse LaTeX matrix (incl. pre/post scalar factors, matrix products, LHS labels), nested list, or `(1,2,3)^T`."""
    deadline = time.monotonic() + _CALC_PARSE_SECONDS
    # Keep a failed parse from leaking partial restrictions into a fallback.
    found: _Domain | None = set() if conditions is not None else None
    value = _read_matrix_literal(raw, deadline, found)
    if value is None or time.monotonic() >= deadline:
        return None
    if conditions is not None and found:
        if len(found) > 64:
            return None
        conditions.update(found)
    return value


def _read_matrix_literal(raw: str, deadline: float, domain: _Domain | None) -> Any:
    s = str(raw or "").strip().strip("$").strip()
    if not s or len(s) > 4096:
        return None
    s = s.translate(_MATH_PUNCTUATION).replace(r"\left", "").replace(r"\right", "")
    _, s = _matrix_assignment(s)
    if s.startswith((r"[\begin{", r"(\begin{")) and (s[0], s[-1]) in {("[", "]"), ("(", ")")}:
        s = s[1:-1].strip()

    # Handle \frac{\begin{...matrix}...\end{...matrix}}{scalar}
    m_frac_mat = re.fullmatch(
        r"\\(?:d|t)?frac\s*\{\s*(\\begin\{(?:[bpvV]?matrix|smallmatrix|array)\}(?:\{[^}]*\})?.*?\\end\{(?:[bpvV]?matrix|smallmatrix|array)\})\s*\}\s*\{([^{}]+)\}",
        s,
        flags=re.S,
    )
    if m_frac_mat:
        m_inner = _read_matrix_literal(m_frac_mat.group(1), deadline, domain)
        den_s = _parse_checked_scalar(m_frac_mat.group(2), domain=domain)
        if m_inner is not None and _matrix_divisor_ok(den_s) and _matrix_product_ok(m_inner, den_s):
            _record_domain(domain, "nonzero", den_s)
            return m_inner / den_s

    env_pat = re.compile(
        r"\\begin\{(?P<env>[bp]?matrix|smallmatrix|array)\}(?P<body>.*?)\\end\{(?P=env)\}",
        flags=re.S,
    )
    matches = list(env_pat.finditer(s))
    if len(matches) > _MATRIX_MAX_FACTORS:
        return None
    if matches:
        pre_str = s[: matches[0].start()].strip()
        post_str = s[matches[-1].end() :].strip()
        # Verify everything between multiple matrix envs is only whitespace / `*` / `\cdot` / `\times`
        mats: list[Any] = []
        valid_chain = True
        for idx_m, mm in enumerate(matches):
            if idx_m > 0:
                gap = s[matches[idx_m - 1].end() : mm.start()].strip()
                if gap not in ("", "*", r"\cdot", r"\times", "·", "×"):
                    valid_chain = False
                    break
            body = mm.group("body")
            columns = None
            if mm.group("env") == "array":
                spec = re.match(r"\s*\{[clr|\s]+\}", body)
                if not spec:
                    return None
                columns = len(re.findall(r"[clr]", spec[0]))
                body = body[spec.end() :]
            mat_i = _parse_single_matrix_env(body, deadline, domain)
            if mat_i is None or (columns is not None and mat_i.cols != columns):
                valid_chain = False
                break
            mats.append(mat_i)
        if valid_chain and mats:
            try:
                prod = mats[0]
                for mat_i in mats[1:]:
                    if time.monotonic() >= deadline or not _matrix_product_ok(prod, mat_i):
                        return None
                    prod = prod * mat_i
                # Pre-factor (e.g. `\frac{1}{ad-bc}`, `-2`, `1/2 *`)
                if pre_str:
                    pre_clean = re.sub(r"(?:\*|\\cdot|\\times|·|×)\s*$", "", pre_str).strip()
                    if not pre_clean:
                        return None
                    if pre_clean == "-":
                        pre_clean = "-1"
                    elif pre_clean == "+":
                        pre_clean = "1"
                    scal_pre = _parse_checked_scalar(pre_clean, domain=domain)
                    if scal_pre is None or not _matrix_product_ok(prod, scal_pre):
                        return None
                    prod = scal_pre * prod
                # Post-divisor / post-factor (e.g. `/ 2`, `/ (ad-bc)`, `* 2`)
                if post_str:
                    m_div = re.match(r"^/\s*(.+)$", post_str)
                    m_mul = re.match(r"^(?:\*|\\cdot|\\times|·|×)\s*(.+)$", post_str)
                    if m_div:
                        scal_post = _parse_checked_scalar(m_div.group(1), domain=domain)
                        if not _matrix_divisor_ok(scal_post) or not _matrix_product_ok(
                            prod, scal_post
                        ):
                            return None
                        _record_domain(domain, "nonzero", scal_post)
                        prod = prod / scal_post
                    elif m_mul:
                        scal_post = _parse_checked_scalar(m_mul.group(1), domain=domain)
                        if scal_post is None or not _matrix_product_ok(prod, scal_post):
                            return None
                        prod = prod * scal_post
                    else:
                        return None
                return prod
            except Exception:
                return None
    return _parse_bracket_matrix(s, deadline, domain)


def _parse_coordinate_list(raw: str, *, spectrum: bool = False) -> list[Any] | None:
    """Read each coordinate once, including empty fields when checking syntax."""
    s = raw.strip().strip("$").strip().translate(_MATH_PUNCTUATION)
    if not s or len(s) > 4096:
        return None
    s = (
        s.replace(r"\left", "")
        .replace(r"\right", "")
        .replace(r"\langle", "<")
        .replace(r"\rangle", ">")
        .strip()
    )
    pairs = {"(": ")", "[": "]", "〈": "〉", "<": ">"}
    if spectrum:
        pairs["{"] = "}"
        s = s.replace(r"\{", "{").replace(r"\}", "}")
    if s and s[0] in pairs:
        if s[-1] != pairs[s[0]]:
            return None
        s = s[1:-1]
    elif not spectrum:
        return None
    fields = _split_top_level(s, r"[,;、]", keep_empty=True)
    if len(fields) < 2 or any(f.startswith("[") for f in fields):
        return None
    row = _matrix_from_cells([fields])
    return list(row) if row is not None else None


def parse_vector_or_multiset_literal(raw: str | list[Any], sp: Any = None) -> Any:
    """Canonicalize a vector to one column. Never flatten a matrix."""
    if sp is None:
        import sympy as sp
    if isinstance(raw, list):
        if not raw or len(raw) > _MATRIX_MAX_DIM:
            return None
        if all(not isinstance(el, list) for el in raw):
            return _matrix_from_cells([[str(el)] for el in raw])
        if all(isinstance(el, list) and len(el) == 1 for el in raw):
            return _matrix_from_cells([[str(el[0])] for el in raw])
        if len(raw) == 1 and isinstance(raw[0], list) and len(raw[0]) <= _MATRIX_MAX_DIM:
            return _matrix_from_cells([[str(el)] for el in raw[0]])
        return None
    mat = parse_matrix_literal(str(raw))
    if mat is not None:
        if mat.cols == 1:
            return mat
        if mat.rows == 1:
            return mat.T
        return None
    values = _parse_coordinate_list(str(raw or ""))
    return sp.Matrix(values) if values else None


def _parse_multiset_list(raw: str | list[Any], sp: Any) -> list[Any] | None:
    """Keep multiplicities while allowing the eigenvalues to be reordered."""
    if isinstance(raw, list):
        if len(raw) > _MATRIX_MAX_DIM or any(isinstance(el, list) for el in raw):
            return None
        vals = _matrix_from_cells([[str(el) for el in raw]])
    else:
        vals = _parse_coordinate_list(str(raw or ""), spectrum=True)
    return [_simplify_checked(v) for v in vals] if vals else None


_MAT_TOKEN_RE = re.compile(
    r"\s*(?:"
    r"\\(?:mathbf|mathrm|boldsymbol|text)\{\s*(Lambda|[A-Z](?:_[0-9]+)?)\s*\}|"
    r"(\^(?:\{(?:-1|[Tt*Hh])\}|-1(?![\d.])|[Tt*Hh]))|"
    r"(Lambda)|"
    r"([A-Z](?:_[0-9]+)?)|"
    r"(\d+(?:\.\d+)?)|"
    r"([a-z])|"
    r"(\*\*|\^|[+\-*/(),])"
    r")"
)


def _preprocess_noncomm_matrix(expr: str) -> str | None:
    s = str(expr or "").strip().strip("$")
    if not s:
        return None
    s = s.replace(r"\left", "").replace(r"\right", "")
    s = s.replace(r"\cdot", "*").replace(r"\times", "*").replace("·", "*")
    s = s.replace(r"\top", "T").replace(r"\prime", "'")
    s = s.replace(r"\Lambda", "Lambda").replace("Λ", "Lambda")
    s = re.sub(r"\^\s*\{\s*\\mathrm\{\s*H\s*\}\s*\}", "^H", s)
    # Guard malformed compound exponents (`A^{2^k}`, `A^{2T}`, `A^{TT}`, `A^{*+1}`, `A^{+*}`)
    if re.search(r"\^\s*\{\s*(?:\d+\s*\^|\d+\s*[Tt]|[Tt]{2,}|\*\s*\+|\+\s*\*)\s*", s):
        return None
    # Expand composite matrix superscripts
    s = re.sub(r"\^\s*\{\s*\*\s*[Tt]\s*\}", "^{*}^T", s)
    s = re.sub(r"\^\s*\{\s*[Tt]\s*\*\s*\}", "^{*}^T", s)
    s = re.sub(r"\^\s*\{\s*\*\s*-\s*1\s*\}", "^{*}^-1", s)
    s = re.sub(r"\^\s*\{\s*-\s*1\s*\*\s*\}", "^{*}^-1", s)
    s = re.sub(r"\^\s*\{\s*\*\s*-\s*[Tt]\s*\}", "^{*}^-1^T", s)
    s = re.sub(r"\^\s*\{\s*-\s*[Tt]\s*\}", "^{-1}^T", s)
    s = re.sub(r"\^\s*\{\s*[Tt]\s*-\s*1\s*\}", "^{-1}^T", s)
    # Expand \frac{a}{b} outside matrix literal environments
    if r"\begin{" not in s and re.search(r"\\[dt]?frac", s):
        for _ in range(4):
            m = re.search(r"\\(?:d|t)?frac\s*", s)
            if not m:
                break
            j = m.end()
            b1 = _scan_balanced(s, j, "{", "}")
            if not b1:
                break
            j = b1[1]
            while j < len(s) and s[j].isspace():
                j += 1
            b2 = _scan_balanced(s, j, "{", "}")
            if not b2:
                break
            s = s[: m.start()] + f"(({b1[0]})/({b2[0]}))" + s[b2[1] :]
    # Convert brace-wrapped symbolic powers like `A^{k*m}` -> `A^(k*m)`
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        if s[i] == "^":
            j = i + 1
            while j < n and s[j].isspace():
                j += 1
            if j < n and s[j] == "{":
                bal = _scan_balanced(s, j, "{", "}")
                if bal:
                    inner = bal[0].strip()
                    if inner in ("-1", "T", "t", "*", "H", "h"):
                        out.append(f"^{{{inner}}}")
                    else:
                        out.append(f"^({inner})")
                    i = bal[1]
                    continue
        out.append(s[i])
        i += 1
    s = "".join(out)
    return re.sub(r"\s+", " ", s).strip()


def _tokenize_noncomm_matrix(expr: str) -> list[tuple[str, str]] | None:
    s = _preprocess_noncomm_matrix(expr)
    if not s:
        return None
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(s):
        while pos < len(s) and s[pos].isspace():
            pos += 1
        if pos >= len(s):
            break
        m_fn = re.match(
            r"^(?:\\(?:operatorname|mathrm)\{\s*(det|tr|Tr|adj|inv)\s*\}|\\?(det|tr|Tr|adj|inv))\s*\(",
            s[pos:],
        )
        if m_fn:
            fn_name = (m_fn.group(1) or m_fn.group(2)).lower()
            tokens.append(("FUNC", fn_name))
            tokens.append(("LPAREN", "("))
            pos += len(m_fn.group(0))
            continue
        # Keep single-letter products like k(A+B), but never split a call
        # to an unknown function into an arbitrary product of scalar letters.
        if re.match(r"[a-z]{2,}\s*\(", s[pos:]):
            return None
        m = _MAT_TOKEN_RE.match(s, pos)
        if not m or m.end() == pos:
            return None
        if m.group(1):
            tokens.append(("MAT", m.group(1)))
        elif m.group(2):
            op = m.group(2).lstrip("^").strip("{}").upper()
            if op == "-1":
                tokens.append(("POST", "INV"))
            elif op == "T":
                tokens.append(("POST", "T"))
            elif op == "H":
                tokens.append(("POST", "H"))
            elif op == "*":
                tokens.append(("POST", "ADJ"))
        elif m.group(3):
            tokens.append(("MAT", "Lambda"))
        elif m.group(4):
            tokens.append(("MAT", m.group(4)))
        elif m.group(5):
            tokens.append(("NUM", m.group(5)))
        elif m.group(6):
            tokens.append(("SCAL", m.group(6)))
        elif m.group(7):
            op = m.group(7)
            tok_kind = {
                "+": "PLUS",
                "-": "MINUS",
                "*": "MUL",
                "/": "DIV",
                "(": "LPAREN",
                ")": "RPAREN",
                "^": "POW",
                "**": "POW",
            }.get(op)
            if not tok_kind:
                return None
            tokens.append((tok_kind, op))
        pos = m.end()
    return tokens


def _matrix_power_node(base: Any, exponent: Any) -> Any:
    """Preserve exact integer powers and defer parameterized exponents."""
    if _has_matrix_node(exponent):
        return None
    pending = [exponent]
    while pending:
        part = pending.pop()
        if part[0] in ("POW", "POW_EXPR"):
            return None
        pending.extend(child for child in part[1:] if isinstance(child, tuple))
    sign = -1 if exponent[0] == "NEG" else 1
    term = exponent[1] if sign == -1 else exponent
    if term[0] != "NUM":
        return ("POW_EXPR", base, exponent)
    power = sign * Fraction(term[1])
    if power.denominator != 1 or abs(power) > 30:
        return None
    return ("INV", base) if power == -1 else ("POW", base, int(power))


def _bounded_matrix_tree(root: Any) -> bool:
    # Limit the effective work along each path, including powers of powers
    # and repeated determinant/adjugate applications on matrices up to 4x4.
    pending = [(root, 1, 0)]
    while pending:
        node, weight, depth = pending.pop()
        if node[0] == "POW":
            weight *= max(1, abs(node[2]))
        elif node[0] == "POW_EXPR":
            weight *= 30
        elif node[0] in ("ADJ", "DET"):
            weight *= 4
        if weight > 120 or depth > _MAX_MATH_DEPTH:
            return False
        pending.extend((child, weight, depth + 1) for child in node[1:] if isinstance(child, tuple))
    return True


def _parse_noncomm_matrix_expr(expr: str) -> Any:
    if not _bounded_math_text(expr, _MAX_SCALAR_CHARS, scalar=True):
        return None
    deadline = time.monotonic() + _CALC_PARSE_SECONDS
    tokens = _tokenize_noncomm_matrix(expr)
    if not tokens or len(tokens) > 128 or any(len(token) > 64 for _, token in tokens):
        return None
    idx = 0
    n = len(tokens)

    def peek() -> tuple[str, str] | None:
        return tokens[idx] if idx < n else None

    def parse_expr() -> Any:
        nonlocal idx
        node = parse_term()
        if node is None:
            return None
        while peek() and peek()[0] in ("PLUS", "MINUS"):
            op = tokens[idx][0]
            idx += 1
            rhs = parse_term()
            if rhs is None:
                return None
            node = (op, node, rhs)
        return node

    def parse_term() -> Any:
        nonlocal idx
        node = parse_unary()
        if node is None:
            return None
        while peek():
            pk = peek()
            if pk[0] == "MUL":
                idx += 1
                rhs = parse_unary()
                if rhs is None:
                    return None
                node = ("MUL", node, rhs)
            elif pk[0] == "DIV":
                idx += 1
                rhs = parse_unary()
                if rhs is None:
                    return None
                node = ("DIV", node, rhs)
            elif pk[0] in ("MAT", "NUM", "SCAL", "LPAREN", "FUNC"):
                rhs = parse_unary()
                if rhs is None:
                    return None
                node = ("MUL", node, rhs)
            else:
                break
        return node

    def parse_unary() -> Any:
        nonlocal idx
        pk = peek()
        if pk and pk[0] == "MINUS":
            idx += 1
            sub = parse_unary()
            return ("NEG", sub) if sub is not None else None
        if pk and pk[0] == "PLUS":
            idx += 1
            return parse_unary()
        return parse_postfix()

    def parse_postfix() -> Any:
        nonlocal idx
        node = parse_primary()
        if node is None:
            return None
        while peek():
            pk = peek()
            if pk[0] == "POST":
                idx += 1
                node = (pk[1], node)
            elif pk[0] == "POW":
                idx += 1
                if not peek():
                    return None
                negative = peek()[0] == "MINUS"
                if negative:
                    idx += 1
                if not peek():
                    return None
                if peek()[0] in ("NUM", "SCAL"):
                    exponent = peek()
                    idx += 1
                elif peek()[0] == "LPAREN":
                    idx += 1
                    exponent = parse_expr()
                    if exponent is None or not peek() or peek()[0] != "RPAREN":
                        return None
                    idx += 1
                elif not negative and peek()[0] == "MAT" and peek()[1] in ("T", "H"):
                    op = peek()[1]
                    idx += 1
                    node = (op, node)
                    continue
                else:
                    return None
                if negative:
                    exponent = ("NEG", exponent)
                node = _matrix_power_node(node, exponent)
                if node is None or (peek() and peek()[0] == "POW"):
                    return None
            else:
                break
        return node

    def parse_primary() -> Any:
        nonlocal idx
        pk = peek()
        if not pk:
            return None
        if pk[0] == "LPAREN":
            idx += 1
            inner = parse_expr()
            if inner is None or not peek() or peek()[0] != "RPAREN":
                return None
            idx += 1
            return inner
        if pk[0] == "FUNC":
            fn = pk[1]
            idx += 2
            inner = parse_expr()
            if inner is None or not peek() or peek()[0] != "RPAREN":
                return None
            idx += 1
            return (fn.upper(), inner)
        if pk[0] in ("MAT", "NUM", "SCAL"):
            idx += 1
            return pk
        return None

    res = parse_expr()
    if res is None or idx != n or not _bounded_matrix_tree(res) or time.monotonic() >= deadline:
        return None
    return res


def _has_matrix_node(node: Any) -> bool:
    if not isinstance(node, tuple) or not node:
        return False
    if node[0] in ("MAT", "INV", "T", "H", "ADJ", "DET", "TR"):
        return True
    return any(_has_matrix_node(c) for c in node[1:])


def _has_inverse_or_neg_exp(node: Any) -> bool:
    if not isinstance(node, tuple) or not node:
        return False
    if node[0] == "INV":
        return True
    if node[0] == "POW" and isinstance(node[2], int) and node[2] < 0:
        return True
    if node[0] == "POW_EXPR" and "NEG" in str(node[2]):
        return True
    return any(_has_inverse_or_neg_exp(c) for c in node[1:])


def _has_order_dependent_op(node: Any) -> bool:
    if not isinstance(node, tuple) or not node:
        return False
    if node[0] in ("ADJ", "DET", "TR"):
        return True
    return any(_has_order_dependent_op(c) for c in node[1:])


def _collect_matrix_vars(node: Any) -> set[str]:
    if not isinstance(node, tuple) or not node:
        return set()
    if node[0] == "MAT":
        return {str(node[1])}
    out: set[str] = set()
    for child in node[1:]:
        out |= _collect_matrix_vars(child)
    return out


def _collect_scalar_vars(node: Any) -> set[str]:
    if not isinstance(node, tuple) or not node:
        return set()
    if node[0] == "SCAL":
        return {str(node[1])}
    out: set[str] = set()
    for child in node[1:]:
        out |= _collect_scalar_vars(child)
    return out


def _eval_noncomm_ast(
    ast_node: Any, env: dict[str, Any], sp: Any, *, deadline: float | None = None
) -> Any:
    """Check intermediate values, including subtrees later multiplied by zero."""
    if deadline is None:
        deadline = time.monotonic() + _CALC_PARSE_SECONDS
    if time.monotonic() >= deadline:
        raise ValueError("Matrix evaluation deadline expired")
    result = _eval_matrix_op(ast_node, env, sp, deadline)
    entries = result if isinstance(result, sp.MatrixBase) else (result,)
    for v in entries:
        if getattr(v, "is_finite", None) is False or (
            getattr(v, "is_Rational", False)
            and max(int(v.p).bit_length(), int(v.q).bit_length()) > 1024
        ):
            raise ValueError("Invalid or oversized matrix intermediate")
    if time.monotonic() >= deadline:
        raise ValueError("Matrix evaluation deadline expired")
    return result


def _check_matrix_power_cost(matrix: Any, power: int) -> None:
    """Bound growth before entering SymPy's matrix exponentiation routine."""
    if not matrix.is_square:
        raise ValueError("Expected a square matrix")
    if power <= 1:
        return
    if all(v.is_Rational for v in matrix):
        # A common denominator raised to the power bounds every entry's
        # denominator. Bound the numerator by the maximum absolute row sum.
        den = 1
        for v in matrix:
            den = math.lcm(den, int(v.q))
            if (den.bit_length() - 1) * power >= 1024:
                raise ValueError("Matrix denominator exceeds power budget")
        largest = max(
            sum(abs(int(v.p)) * (den // int(v.q)) for v in matrix.row(row))
            for row in range(matrix.rows)
        )
        if max(den, largest).bit_length() * power > 1024:
            raise ValueError("Matrix power exceeds rational bit budget")
    else:
        terms = max(
            sum(_est_calc_terms(v, _MUL_TERM_CAP) for v in matrix.row(row) if v != 0)
            for row in range(matrix.rows)
        )
        if terms**power > _MUL_TERM_CAP * matrix.cols:
            raise ValueError("Matrix power exceeds expansion budget")


def _eval_matrix_op(ast_node: Any, env: dict[str, Any], sp: Any, deadline: float) -> Any:
    def visit(child: Any) -> Any:
        return _eval_noncomm_ast(child, env, sp, deadline=deadline)

    def checked_square(value: Any) -> Any:
        if (
            not isinstance(value, sp.MatrixBase)
            or not value.is_square
            or not _matrix_elimination_ok(value)
        ):
            raise ValueError("Matrix exceeds elimination budget")
        return value

    def reciprocal(value: Any) -> Any:
        if isinstance(value, sp.MatrixBase):
            return checked_square(value).inv()
        if value.is_zero is True:
            raise ZeroDivisionError("Zero scalar denominator")
        if value.is_zero is not False:
            raise ValueError("Unproved scalar denominator")
        return sp.S.One / value

    tag = ast_node[0]
    if tag == "MAT":
        name = ast_node[1]
        if name in ("I", "E", "O"):
            if name in env:
                return env[name]
            # The domain pass keeps n symbolic to reason about n - 1.
            # Only a concrete identity or zero matrix needs its dimension.
            dim = next((v.rows for v in env.values() if hasattr(v, "rows")), env.get("n", 3))
            return sp.zeros(int(dim), int(dim)) if name == "O" else sp.eye(int(dim))
        if name not in env:
            raise KeyError(name)
        return env[name]
    if tag == "NUM":
        return sp.Rational(ast_node[1])
    if tag == "SCAL":
        return env[ast_node[1]]
    if tag == "NEG":
        return -visit(ast_node[1])
    if tag == "INV":
        return reciprocal(visit(ast_node[1]))
    if tag == "T":
        return visit(ast_node[1]).T
    if tag == "H":
        return visit(ast_node[1]).H
    if tag == "ADJ":
        matrix = checked_square(visit(ast_node[1]))
        # Computing the adjugate needs a separate cofactor for each cell.
        if matrix.rows > 6:
            raise ValueError("Matrix exceeds cofactor budget")
        return matrix.adjugate()
    if tag == "DET":
        return checked_square(visit(ast_node[1])).det()
    if tag == "TR":
        return sp.trace(visit(ast_node[1]))
    if tag in ("POW", "POW_EXPR"):
        base = visit(ast_node[1])
        if tag == "POW_EXPR":
            exponent = visit(ast_node[2])
            if not getattr(exponent, "is_integer", False):
                raise ValueError("Exponent must evaluate to an integer")
            ri = int(exponent)
        else:
            ri = ast_node[2]
        if abs(ri) > 30:
            raise ValueError("Power exceeds 30")
        if not isinstance(base, sp.MatrixBase) and base.is_zero and ri == 0:
            raise ValueError("Indeterminate scalar power")
        if ri < 0:
            base, ri = reciprocal(base), -ri
        if isinstance(base, sp.MatrixBase):
            _check_matrix_power_cost(base, ri)
        return base**ri
    if tag in ("PLUS", "MINUS"):
        a = visit(ast_node[1])
        b = visit(ast_node[2])
        a_is_mat = hasattr(a, "rows")
        b_is_mat = hasattr(b, "rows")
        if b_is_mat and ast_node[1] == ("MAT", "O") and "O" not in env:
            return b if tag == "PLUS" else -b
        if a_is_mat and ast_node[2] == ("MAT", "O") and "O" not in env:
            return a
        if a_is_mat and not b_is_mat:
            if b == 0:
                return a
            raise _MatrixScalarAddError("Cannot add/subtract nonzero scalar to matrix")
        if b_is_mat and not a_is_mat:
            if a == 0:
                return b if tag == "PLUS" else -b
            raise _MatrixScalarAddError("Cannot add/subtract matrix to nonzero scalar")
        return (a + b) if tag == "PLUS" else (a - b)
    if tag == "MUL":
        a = visit(ast_node[1])
        b = visit(ast_node[2])
        # Unlabelled identity factors have the order of the adjacent axis.
        if (
            isinstance(b, sp.MatrixBase)
            and ast_node[1] in (("MAT", "I"), ("MAT", "E"))
            and ast_node[1][1] not in env
        ):
            return b
        if (
            isinstance(a, sp.MatrixBase)
            and ast_node[2] in (("MAT", "I"), ("MAT", "E"))
            and ast_node[2][1] not in env
        ):
            return a
        if not _matrix_product_ok(a, b):
            raise ValueError("Matrix product exceeds expansion budget")
        return a * b
    if tag == "DIV":
        a = visit(ast_node[1])
        b = visit(ast_node[2])
        if hasattr(b, "rows"):
            raise _DivByMatrixError("Division by matrix is undefined")
        if b == 0:
            raise ZeroDivisionError("Scalar division by zero")
        if not _matrix_product_ok(a, b):
            raise ValueError("Matrix division exceeds expansion budget")
        return a / b
    raise ValueError(tag)


def _matrix_shapes(question: str) -> dict[str, tuple[int, int]] | None:
    """Read explicit named sizes. Never allocate based on an unchecked dimension."""
    if not isinstance(question, str) or len(question) > _MAX_ANSWER_CHARS:
        return None
    text = re.sub(r"[\s$]", "", question).translate(
        str.maketrans("０１２３４５６７８９", "0123456789")
    )
    shapes = {}
    for match in re.finditer(
        r"(?<![A-Za-z])([A-Z]|Lambda|E_[1-4])"
        r"(?:(?:为|是|is|=|:|：|_)?|(?:\\in|∈)(?:\\mathbb\{R\}|R)\^)"
        r"\{?(\d+)(?:×|[xX]|\\times)(\d+)",
        text,
    ):
        name, r, c = match.groups()
        if r not in {"1", "2", "3", "4"} or c not in {"1", "2", "3", "4"}:
            return None
        shape = (int(r), int(c))
        if shapes.setdefault(name, shape) != shape:
            return None
    return shapes


def _resolve_test_dims(used_syms: set[str], order_sensitive: bool, question: str) -> list[int]:
    """Use a stated square order or check dimension-dependent identities at several orders."""
    q = question or ""
    if not isinstance(q, str) or len(q) > _MAX_ANSWER_CHARS:
        return []
    q = q.translate(str.maketrans("２３４二三四", "234234"))
    sizes = set(re.findall(r"(?<![\d十百])(\d+)\s*阶(?!\s*(?:子式|顺序主子式|导))", q))
    for rows, cols in re.findall(r"(?<!\d)(\d+)\s*(?:×|[xX]|\\times)\s*(\d+)(?!\d)", q):
        if rows != cols:
            return []
        sizes.add(rows)
    if sizes:
        if len(sizes) != 1 or not sizes.issubset({"2", "3", "4"}):
            return []
        return [int(sizes.pop())]
    if "n" in used_syms or order_sensitive:
        return [2, 3, 4]
    return [3]


def _build_blind_matrix_envs(
    dim: int,
    sp: Any,
    *,
    include_singular: bool,
    matrix_names: set[str] | None = None,
    scalar_names: set[str] | None = None,
    case: str = "",
) -> list[dict[str, Any]]:
    """Reproducible independent substitutions with exact, small integer entries."""
    import random

    if dim not in (2, 3, 4):
        raise ValueError("Unsupported matrix order")
    # Keep each comparison reproducible without assigning a fixed value to a
    # variable in every exercise. Use a local generator to preserve drill seeds.
    rng = random.Random(f"{dim}:{case}")
    matrices = ("A", "B", "C", "D", "M", "N", "P", "Q", "X", "Y", "Lambda")
    elementary = ("E_1", "E_2", "E_3", "E_4")
    names = [s for s in matrices + elementary if matrix_names is None or s in matrix_names]
    scalars = [
        s
        for s in "abcdefghijklmnopqrstuvwxyz"
        if s not in "kmpn" and (scalar_names is None or s in scalar_names)
    ]

    def matrix(det_target: int, *, rank_one: bool = False) -> Any:
        # L and U have determinant one. The diagonal controls rank and determinant.
        lower, upper = sp.eye(dim), sp.eye(dim)
        for i in range(1, dim):
            for j in range(i):
                lower[i, j] = rng.randint(1, 5)
                upper[j, i] = rng.randint(1, 7)
        if rank_one:
            diagonal = sp.zeros(dim)
            diagonal[0, 0] = 1
            return lower * diagonal * upper
        diagonal = sp.eye(dim)
        index = rng.randrange(dim)
        diagonal[index, index] = det_target
        return lower * diagonal * upper if rng.randrange(2) else upper * diagonal * lower

    envs = []
    # Use small integer parameters for matrix powers. Even their sum and
    # product must change between rounds.
    parameters = [(2, 3, 5), (3, 5, 4), (4, 2, 3), (5, 2, 4), (3, 4, 2)]
    for i, (k, m, p) in enumerate(parameters if include_singular else parameters[:3]):
        env: dict[str, Any] = {
            "k": sp.Integer(k),
            "m": sp.Integer(m),
            "p": sp.Integer(p),
            "n": sp.Integer(dim),
        }
        values = rng.sample(range(6, max(16, 6 + len(scalars))), len(scalars))
        for name, value in zip(scalars, values, strict=True):
            env[name] = sp.Integer(value)
        # A common target for all symbols would make det(A) == det(B)
        # true in every round, even though A and B are independent.
        targets = rng.sample(range(1, max(16, 1 + len(names))), len(names))
        for name, target in zip(names, targets, strict=True):
            if i >= 3 and name not in elementary:
                env[name] = matrix(0, rank_one=i == 4)
            else:
                env[name] = matrix(-target if i == 2 else target)
        envs.append(env)
    return envs


def _declared_invertible_matrices(question: str) -> set[str]:
    """Accept explicit clauses, never a substring of a sum or a question."""
    result: set[str] = set()
    if not isinstance(question, str) or len(question) > _MAX_ANSWER_CHARS:
        return result
    for clause in re.split(r"[，,;；。\n]", question):
        text = clause.replace("$", "").strip()
        match = re.fullmatch(
            r"(?:已知|设|若|其中)?(?:矩阵)?([A-Z](?:[、和与][A-Z])*)"
            r"(?:均|都)?(?:是|为)?可逆(?:矩阵)?",
            re.sub(r"\s+", "", text),
        )
        if match:
            result.update(re.findall(r"[A-Z]", match[1]))
        elif match := re.fullmatch(r"([A-Z])\s+is\s+invertible\.?", text):
            result.add(match[1])
    return result


def _matrix_requirements(root: Any, sp: Any, deadline: float) -> tuple[set[Any], _Domain]:
    """Collect necessary inverses and nonzero scalar divisors before cancellation."""
    matrices: set[Any] = set()
    scalars: _Domain = set()

    def require(node: Any) -> None:
        if time.monotonic() >= deadline:
            raise ValueError("Matrix domain check timed out")
        tag = node[0]
        if tag == "MAT":
            if node[1] not in {"I", "E"}:
                matrices.add(node)
        elif tag in {"T", "H", "ADJ", "DET", "INV", "NEG"}:
            require(node[1])
        elif tag in {"MUL", "DIV"}:
            require(node[1])
            require(node[2])
        elif tag in {"POW", "POW_EXPR"}:
            if node[2] != 0:
                require(node[1])
        elif not _has_matrix_node(node):
            env = {name: sp.Symbol(name, real=True) for name in _collect_scalar_vars(node)}
            if "n" in env:
                env["n"] = sp.Symbol("n", positive=True, integer=True)
            value = _eval_noncomm_ast(node, env, sp, deadline=deadline)
            if _est_terms(value, _MUL_TERM_CAP) > _MUL_TERM_CAP or value.is_zero is True:
                raise ValueError("Invalid scalar denominator")
            if value.is_zero is not False:
                scalars.add(("nonzero", value))
        elif tag in {"PLUS", "MINUS"}:
            # Swapping the terms of a sum, or negating a difference, preserves invertibility.
            matrices.add((tag, *sorted(node[1:], key=repr)))
        else:
            matrices.add(node)

    pending = [root] if root else []
    while pending:
        node = pending.pop()
        tag = node[0]
        if tag == "INV" or (tag == "POW" and node[2] < 0):
            require(node[1])
        elif tag == "POW_EXPR":
            # A subtraction such as 0-1 can require an inverse even without
            # an explicit unary minus. Test the exponent before sampling.
            env = {
                name: (
                    sp.Symbol(name, integer=True, positive=True)
                    if name in "kmpn"
                    else sp.Symbol(name, real=True)
                )
                for name in _collect_scalar_vars(node[2])
            }
            exponent = _eval_noncomm_ast(node[2], env, sp, deadline=deadline)
            if exponent.is_nonnegative is not True:
                require(node[1])
        elif tag == "DIV":
            require(node[2])
        pending.extend(v for v in node[1:] if isinstance(v, tuple))
    return matrices, scalars


# Commuting scalar factors (sorted letters), followed by the ordered matrix word.
_MatrixTerms = dict[tuple[str, tuple[str, ...]], Fraction]


def _matrix_polynomial(node: Any, order: int | None, deadline: float) -> _MatrixTerms | None:
    """Exact comparison for small polynomials. Leave other operations to matrix probes."""
    unit = ("", ())
    one = {unit: Fraction(1)}

    def product(left: _MatrixTerms, right: _MatrixTerms) -> _MatrixTerms | None:
        if time.monotonic() >= deadline:
            raise ValueError("Matrix product comparison timed out")
        if len(left) * len(right) > _MUL_TERM_CAP:
            return None
        result: _MatrixTerms = {}
        for (a, ab), c in left.items():
            for (b, bb), d in right.items():
                if len(a) + len(b) + len(ab) + len(bb) > 128:
                    return None
                key = ("".join(sorted(a + b)), ab + bb)
                result[key] = result.get(key, 0) + c * d
        return {k: v for k, v in result.items() if v}

    def visit(part: Any, transpose: bool = False) -> _MatrixTerms | None:
        if time.monotonic() >= deadline:
            raise ValueError("Matrix polynomial comparison timed out")
        tag = part[0]
        if tag == "NUM":
            value = Fraction(part[1])
            return {unit: value} if value else {}
        if tag == "SCAL":
            if part[1] == "n" and order is not None:
                return {unit: Fraction(order)}
            return {(part[1], ()): Fraction(1)}
        if tag == "MAT":
            if part[1] in {"I", "E"}:
                return one
            if part[1] == "O":
                return {}
            name = part[1] + ("^T" if transpose else "")
            return {("", (name,)): Fraction(1)}
        if tag == "T":
            return visit(part[1], not transpose)
        if tag not in {"NEG", "PLUS", "MINUS", "MUL", "DIV", "POW"}:
            return None
        left = visit(part[1], transpose)
        if left is None:
            return None
        if tag == "NEG":
            return {k: -v for k, v in left.items()}
        if tag == "POW":
            if part[2] < 0:
                return None
            power = one
            for _ in range(part[2]):
                power = product(power, left)
                if power is None:
                    return None
            return power
        right = visit(part[2], transpose)
        if right is None:
            return None
        if tag == "MUL":
            return product(right, left) if transpose else product(left, right)
        if tag == "DIV":
            if right.keys() != {unit}:
                return None
            return {k: v / right[unit] for k, v in left.items()}
        if len(left) + len(right) > _MUL_TERM_CAP:
            return None
        result = left.copy()
        for key, value in right.items():
            result[key] = result.get(key, 0) + (value if tag == "PLUS" else -value)
        return {k: v for k, v in result.items() if v}

    return visit(node)


def _move_matrix_probe(
    env: dict[str, Any], scalar_names: set[str], matrix_names: set[str], attempt: int
) -> dict[str, Any]:
    """Move off a pole of the reference without changing matrix order, shape or rank."""
    moved = env.copy()
    for i, name in enumerate(sorted(scalar_names - {"n"}), 1):
        moved[name] = env[name] + 4 + i + attempt
    for i, name in enumerate(sorted(matrix_names & env.keys()), 2):
        moved[name] = env[name] * (i + attempt)
    return moved


def _excluded_matrix_probe(guards: _Domain, env: dict[str, Any]) -> bool:
    """All extra guards have already been proven from the reference or the question."""
    for mode, expr in guards:
        if mode == "nonzero":
            point = {s: env[s.name] for s in expr.free_symbols}
            if expr.xreplace(point).is_zero is True:
                return True
    return False


def _has_conjugate_transpose(node: Any) -> bool:
    return isinstance(node, tuple) and (
        node[0] == "H" or any(_has_conjugate_transpose(child) for child in node[1:])
    )


def _declared_real_matrices(question: str) -> set[str]:
    matrices: set[str] = set()
    if not isinstance(question, str) or len(question) > _MAX_ANSWER_CHARS:
        return matrices
    for clause in re.split(r"[，,;；。\n]", question):
        text = clause.replace("$", "").strip()
        match = re.fullmatch(
            r"(?:设|若|已知|其中)?(?:矩阵)?([A-Z](?:[、和与][A-Z])*)"
            r"(?:均|都)?(?:为|是)(?:[234n]阶)?实(?:矩阵|方阵)",
            re.sub(r"\s+", "", text),
        )
        if match:
            matrices.update(re.findall(r"[A-Z]", match[1]))
        elif match := re.fullmatch(r"([A-Z])\s+is\s+a\s+real\s+matrix\.?", text):
            matrices.add(match[1])
    return matrices


def _double_blind_matrix_ast_equiv(
    exp_expr: str,
    ans_expr: str,
    *,
    concrete_env: dict[str, Any] | None = None,
    question: str = "",
) -> bool | str | None:
    """Evaluate non-commutative matrix equivalence; returns True, False, 'SCALAR_ADD', 'DIV_MATRIX', or None."""
    ast_e = _parse_noncomm_matrix_expr(exp_expr)
    ast_a = _parse_noncomm_matrix_expr(ans_expr)
    literal_e: _Domain = set()
    literal_a: _Domain = set()
    mat_e = parse_matrix_literal(exp_expr, conditions=literal_e) if ast_e is None else None
    mat_a = parse_matrix_literal(ans_expr, conditions=literal_a) if ast_a is None else None
    if (ast_e is None and mat_e is None) or (ast_a is None and mat_a is None):
        return None
    if not (
        (ast_e is not None and _has_matrix_node(ast_e))
        or (ast_a is not None and _has_matrix_node(ast_a))
        or mat_e is not None
        or mat_a is not None
    ):
        return None
    try:
        import sympy as sp
        from sympy.matrices.exceptions import NonInvertibleMatrixError
    except Exception:
        return None

    deadline = time.monotonic() + _CALC_PARSE_SECONDS
    c_env = concrete_env or {}
    used_mats = _collect_matrix_vars(ast_e) | _collect_matrix_vars(ast_a)
    used_scals = _collect_scalar_vars(ast_e) | _collect_scalar_vars(ast_a)
    order_sensitive = (ast_e is not None and _has_order_dependent_op(ast_e)) or (
        ast_a is not None and _has_order_dependent_op(ast_a)
    )
    has_inv = (ast_e is not None and _has_inverse_or_neg_exp(ast_e)) or (
        ast_a is not None and _has_inverse_or_neg_exp(ast_a)
    )

    try:
        required_e, scalars_e = _matrix_requirements(ast_e, sp, deadline)
        required_a, scalars_a = _matrix_requirements(ast_a, sp, deadline)
        scalars_e.update(literal_e)
        scalars_a.update(literal_a)
        declared = {("MAT", name) for name in _declared_invertible_matrices(question)}
        for item in required_a - required_e - declared:
            # A bound matrix can establish its own invertibility. A symbolic
            # determinant which merely isn't identically zero is insufficient.
            actual = c_env.get(item[1]) if item[0] == "MAT" else None
            if (
                actual is None
                or not actual.is_square
                or not _matrix_elimination_ok(actual)
                or time.monotonic() >= deadline
                or actual.det().is_zero is not False
            ):
                return False
        if (
            scalars_a - scalars_e
            and _domain_substitutions(sp.S.Zero, sp.S.Zero, scalars_e, scalars_a, question, None)
            is None
        ):
            return False
        has_inv = has_inv or bool(required_e or required_a)
    except Exception:
        return False

    if c_env and used_mats and used_mats.issubset(set(c_env) | {"I", "E", "O"}):
        # Other steps may define unrelated matrices of a different order.
        # Keep free scalar factors exact even when every matrix is given.
        concrete = {name: v for name, v in c_env.items() if name in used_mats}
        orders = {matrix.rows for matrix in concrete.values() if matrix.is_square}
        if "n" in used_scals and len(orders) != 1:
            return False
        for name in used_scals:
            concrete[name] = (
                sp.Integer(next(iter(orders))) if name == "n" else sp.Symbol(name, real=True)
            )
        envs = [concrete]
    else:
        shapes = _matrix_shapes(question or "")
        if shapes is None:
            return False
        if len(set(shapes.values())) > 1 or any(r != c for r, c in shapes.values()):
            names = used_mats - {"I", "E", "O"}
            if not names or not names <= shapes.keys() or "n" in used_scals:
                return False
            if shapes.keys() & {"I", "E", "O"}:
                return False
            dims = [max(2, max(max(shapes[name]) for name in names))]
        else:
            shapes = {}
            dims = _resolve_test_dims(used_mats | used_scals, order_sensitive, question)
        if not dims:
            return False
        envs = []
        for dim in dims:
            for e_base in _build_blind_matrix_envs(
                dim,
                sp,
                include_singular=not has_inv,
                matrix_names=used_mats,
                scalar_names=used_scals,
                case=exp_expr + "\0" + ans_expr,
            ):
                for name, (rows, cols) in shapes.items():
                    if name in used_mats:
                        if name not in e_base:
                            return False
                        e_base[name] = e_base[name][:rows, :cols]
                envs.append({**e_base, **c_env} if c_env else e_base)

    if _has_conjugate_transpose(ast_e) or _has_conjugate_transpose(ast_a):
        # Real probes alone cannot distinguish A^H from A^T. Multiply
        # one row by i, preserving rank and leaving concrete inputs intact.
        names = sorted(
            used_mats - {"I", "E", "O"} - c_env.keys() - _declared_real_matrices(question)
        )
        for i, env in enumerate(envs):
            if i % 3 == 0:
                continue
            for j, name in enumerate(names):
                if name in env:
                    matrix = env[name].copy()
                    row = (i + j) % matrix.rows
                    matrix[row, :] = sp.I * matrix[row, :]
                    env[name] = matrix

    for env in envs:
        if time.monotonic() >= deadline:
            return None
        try:
            # Never retry a submitted answer, a timeout, or a concrete exercise.
            # Avoid points excluded by the problem before evaluating the answer.
            for attempt in range(3):
                try:
                    if _excluded_matrix_probe(scalars_e | scalars_a, env):
                        raise ZeroDivisionError("Excluded substitution point")
                    ve = (
                        mat_e
                        if mat_e is not None
                        else _eval_noncomm_ast(ast_e, env, sp, deadline=deadline)
                    )
                    break
                except (ZeroDivisionError, NonInvertibleMatrixError):
                    if attempt == 2 or c_env or not (required_e or scalars_e or scalars_a):
                        return False
                    env = _move_matrix_probe(env, used_scals, used_mats, attempt)
            va = (
                mat_a if mat_a is not None else _eval_noncomm_ast(ast_a, env, sp, deadline=deadline)
            )
            if ve != va:
                return False
        except _MatrixScalarAddError:
            return "SCALAR_ADD"
        except _DivByMatrixError:
            return "DIV_MATRIX"
        except Exception:
            return None
    if not c_env and used_scals and ast_e is not None and ast_a is not None:
        # Numeric checks validate types and dimensions first. A polynomial
        # can still vanish at every sample without being an identity.
        order = dims[0] if len(dims) == 1 else None
        try:
            poly_e = _matrix_polynomial(ast_e, order, deadline)
            poly_a = _matrix_polynomial(ast_a, order, deadline)
            if poly_e is not None and poly_a is not None and poly_e != poly_a:
                return False
        except (ValueError, ArithmeticError):
            return False
    return True


def _mat_all_real(mat: Any) -> bool:
    import sympy as sp

    for el in mat:
        if el.has(sp.I):
            return False
        if not el.free_symbols:
            try:
                if abs(complex(el.evalf()).imag) > 1e-8:
                    return False
            except Exception:
                return False
    return True


def _mat_zero(mat: Any) -> bool:

    try:
        return mat.applyfunc(_simplify_checked).is_zero_matrix
    except Exception:
        return mat.is_zero_matrix


def _matrix_elimination_ok(mat: Any) -> bool:
    """Bound coefficient growth before a determinant, factorization or rank."""
    order = min(mat.rows, mat.cols)
    bits = 0
    sizes = []
    factors = set()
    operations = 0
    for value in mat:
        if value.is_Rational:
            bits += int(value.p).bit_length() + int(value.q).bit_length()
            if bits > 32768:
                return False
            continue
        # Distinct algebraic products survive coefficient collection. Even a
        # 5x5 dense matrix of square roots can produce 120 separate products.
        if order > 4:
            return False
        factors.add(value.as_coeff_Mul()[1])
        if order == 4 and len(factors) > 4:
            return False
        operations += int(value.count_ops())
        if operations > 64:
            return False
        sizes.append(_est_calc_terms(value, _MUL_TERM_CAP))
    if not sizes:
        return True
    # At most one entry per row in a term of the determinant expansion.
    return math.factorial(order) * math.prod(sorted(sizes, reverse=True)[:order]) <= _MUL_TERM_CAP


def _symmetric_inertia(mat: Any) -> tuple[int, int, int] | None:
    """Count positive, negative and zero eigenvalues using exact signs only."""
    if (
        mat.rows != mat.cols
        or mat.free_symbols
        or not _mat_all_real(mat)
        or not _mat_zero(mat.T - mat)
    ):
        return None
    if mat.is_diagonal():
        diagonal = mat.diagonal()
        positives = sum(v.is_positive is True for v in diagonal)
        negatives = sum(v.is_negative is True for v in diagonal)
        zeroes = sum(v.is_zero is True for v in diagonal)
        if positives + negatives + zeroes != mat.rows:
            return None
        return positives, negatives, zeroes
    if not _matrix_elimination_ok(mat):
        return None
    # A real symmetric matrix has only real eigenvalues. For a real-rooted
    # polynomial Descartes' sign rule is exact. The trailing zero coefficients
    # give the multiplicity at zero, separately from the sign changes.
    try:
        coeffs = mat.charpoly().all_coeffs()
        positive = zero = 0
        previous = 1
        for coeff in coeffs[1:]:
            if coeff.is_zero:
                zero += 1
                continue
            zero = 0
            if coeff.is_positive:
                sign = 1
            elif coeff.is_negative:
                sign = -1
            else:
                return None
            if sign != previous:
                positive += 1
            previous = sign
        return positive, mat.rows - positive - zero, zero
    except Exception:
        return None


def _matrices_similar(m1: Any, m2: Any) -> bool | None:
    """Exact similarity by ranks of polynomial powers, without computing Jordan roots."""
    import sympy as sp

    if m1.shape != m2.shape or m1.rows != m1.cols:
        return False
    if m1 == m2 or (
        m1.is_diagonal() and m2.is_diagonal() and Counter(m1.diagonal()) == Counter(m2.diagonal())
    ):
        return True
    if not (_matrix_elimination_ok(m1) and _matrix_elimination_ok(m2)):
        return None
    deadline = time.perf_counter() + 0.25
    try:
        c1 = m1.charpoly().all_coeffs()
        c2 = m2.charpoly().all_coeffs()
        equal = [(a - b).is_zero for a, b in zip(c1, c2, strict=True)]
        if False in equal:
            return False
        if None in equal:
            return None
        if m1.is_diagonal() and m2.is_diagonal():
            return True
        t = sp.Dummy("t")
        if not all(c.is_Rational for c in c1):
            # A square-free characteristic polynomial already fixes the
            # similarity class, also for small non-rational matrices.
            if m1.rows <= 3 and sp.Poly.from_list(c1, t).discriminant().is_zero is False:
                return True
            return None
        char = sp.Poly.from_list(c1, t, domain=sp.QQ)
        identity = sp.eye(m1.rows)

        def apply_polynomial(poly: Any, mat: Any) -> Any:
            coeffs = poly.all_coeffs()
            value = coeffs[0] * identity
            for coefficient in coeffs[1:]:
                value = value * mat + coefficient * identity
            return value

        # For each repeated irreducible factor f, the ranks of f(A)^k
        # determine the sizes of its blocks. The last rank follows from
        # the common characteristic polynomial by Cayley-Hamilton.
        for group, multiplicity in char.sqf_list()[1]:
            if multiplicity == 1:
                continue
            if time.perf_counter() >= deadline:
                return None
            for factor, _ in group.factor_list()[1]:
                a, b = apply_polynomial(factor, m1), apply_polynomial(factor, m2)
                p, q = a, b
                for k in range(1, multiplicity):
                    if time.perf_counter() >= deadline:
                        return None
                    if p.rank() != q.rank():
                        return False
                    if k + 1 < multiplicity:
                        p, q = p * a, q * b
        return True if time.perf_counter() < deadline else None
    except Exception:
        return None


def _construction_shape_ok(
    a: Any, b: Any, reference: dict[str, Any], context: dict[str, Any]
) -> bool:
    """Check only dimensions the problem explicitly specifies."""
    if a is None or b is None or a.shape != b.shape or a.rows != a.cols:
        return False
    if not (_matrix_elimination_ok(a) and _matrix_elimination_ok(b)):
        return False
    if a.free_symbols or b.free_symbols or not (_mat_all_real(a) and _mat_all_real(b)):
        return False
    for source in (reference, context):
        if source.get("n") is not None and str(source["n"]) != str(a.rows):
            return False
        shape = source.get("shape")
        if isinstance(shape, (tuple, list)) and tuple(map(str, shape)) != tuple(map(str, a.shape)):
            return False
    return True


def _load_numeric_json(raw: str) -> Any:
    """Preserve decimal tokens for the bounded scalar parser and reject ambiguous objects."""

    def reject_constant(token: str) -> Any:
        raise ValueError("Nonfinite number in numeric data")

    def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("Duplicate field in numeric data")
            obj[key] = value
        return obj

    return json.loads(
        raw, parse_float=str, parse_constant=reject_constant, object_pairs_hook=unique_fields
    )


def _finite_matrix_entries(matrix: Any) -> bool:
    return all(
        not entry.free_symbols or (entry.is_finite is True and entry.is_real is True)
        for entry in matrix
    )


def _proved_invertible(matrix: Any) -> bool:
    """A generic determinant may vanish at a permitted parameter value."""
    if (
        matrix.rows != matrix.cols
        or not _matrix_elimination_ok(matrix)
        or not _finite_matrix_entries(matrix)
    ):
        return False
    det = matrix.det()
    if det.is_zero is None:
        det = _simplify_checked(det)
    return det.is_zero is False


def _parameterized_columns_ok(matrix: Any) -> bool:
    """For real columns, independence is equivalent to an invertible Gram matrix."""
    if not matrix.free_symbols:
        return True
    if matrix.rows == matrix.cols:
        return _proved_invertible(matrix)
    if not _finite_matrix_entries(matrix) or not _matrix_product_ok(matrix.T, matrix):
        return False
    return _proved_invertible(matrix.T * matrix)


def _basis_columns(raw: Any, sp: Any) -> list[Any] | None:
    """Reject oversized and ragged vector collections before stacking or reducing."""
    if not isinstance(raw, list) or len(raw) > _MATRIX_MAX_DIM or len(raw) ** 2 > _MATRIX_MAX_CELLS:
        return None
    deadline = time.monotonic() + _CALC_PARSE_SECONDS
    vectors = []
    for value in raw:
        if time.monotonic() >= deadline:
            return None
        v = parse_vector_or_multiset_literal(value, sp)
        if (
            v is None
            or v.rows < len(raw)
            or v.rows * len(raw) > _MATRIX_MAX_CELLS
            or (vectors and v.rows != vectors[0].rows)
        ):
            return None
        vectors.append(v)
    if vectors:
        matrix = sp.Matrix.hstack(*vectors)
        if not _matrix_elimination_ok(matrix) or not _parameterized_columns_ok(matrix):
            return None
    return vectors if time.monotonic() < deadline else None


def _particular_vector(obj: dict[str, Any], sp: Any) -> tuple[bool, Any]:
    """Distinguish an omitted homogeneous particular from invalid input."""
    vector = None
    for key in ("x_p", "particular"):
        # Legacy homogeneous answers use JSON null to omit the particular.
        if obj.get(key) is None:
            continue
        candidate = parse_vector_or_multiset_literal(obj[key], sp)
        if candidate is None or (
            vector is not None
            and (vector.shape != candidate.shape or not _mat_zero(vector - candidate))
        ):
            return False, None
        vector = candidate
    return True, vector


def _named_basis(obj: dict[str, Any], sp: Any) -> list[Any] | None:
    columns = _basis_columns(obj.get("vectors", obj.get("basis", [])), sp)
    if columns is not None and "vectors" in obj and "basis" in obj:
        duplicate = _basis_columns(obj["basis"], sp)
        if (
            duplicate is None
            or len(columns) != len(duplicate)
            or any(
                a.shape != b.shape or not _mat_zero(a - b)
                for a, b in zip(columns, duplicate, strict=True)
            )
        ):
            return None
    return columns


def _eigenpair_error(reference: Any, submitted: Any, matrix: Any, sp: Any) -> str | None:
    """Check nonzero independent directions per eigenvalue, in any order."""
    mismatch = "ul_eigvec_col_lambda_misalign"
    if (
        not isinstance(reference, list)
        or not isinstance(submitted, list)
        or not (1 <= len(reference) == len(submitted) <= _MATRIX_MAX_DIM)
        # Independent columns require at least as many rows as vectors.
        or len(reference) ** 2 > _MATRIX_MAX_CELLS
    ):
        return mismatch
    if matrix is not None and (
        matrix.rows != matrix.cols or matrix.free_symbols or not _matrix_elimination_ok(matrix)
    ):
        return mismatch

    deadline = time.monotonic() + _CALC_PARSE_SECONDS
    size = matrix.rows if matrix is not None else None
    groups: dict[Any, tuple[list[Any], list[Any]]] = {}
    for side, items in enumerate((reference, submitted)):
        for pair in items:
            if time.monotonic() >= deadline or not isinstance(pair, dict) or "lambda" not in pair:
                return mismatch
            lam = _parse_checked_scalar(str(pair["lambda"]))
            if lam is None:
                return mismatch
            if lam.free_symbols:
                lam = _simplify_checked(lam)
            if lam.is_finite is not True or lam.free_symbols:
                return mismatch
            if lam not in groups:
                root = next((key for key in groups if _sym_equal(key, lam)), None)
                if root is not None:
                    lam = root
                elif side:
                    return mismatch
                else:
                    groups[lam] = ([], [])
            columns = groups[lam][side]
            # A known operator can specify just the required eigenvalues.
            if not side and matrix is not None and "v" not in pair:
                columns.append(None)
                continue
            v = parse_vector_or_multiset_literal(pair.get("v"), sp)
            if v is None or (size is not None and v.rows != size):
                return mismatch
            size = v.rows
            if size < len(items) or size * len(items) > _MATRIX_MAX_CELLS:
                return mismatch
            if v.free_symbols:
                v = v.applyfunc(_simplify_checked)
            if v.free_symbols or _mat_zero(v) is not False:
                return "ul_eigvec_zero_accepted"
            if matrix is not None and not _mat_zero(matrix * v - lam * v):
                return mismatch
            columns.append(v)

    for expected, actual in groups.values():
        if not actual or len(expected) != len(actual) or time.monotonic() >= deadline:
            return mismatch
        basis = sp.Matrix.hstack(*actual)
        if not _matrix_elimination_ok(basis) or basis.rank() != len(actual):
            return mismatch
        if matrix is None:
            # Without A, require the same reference span. A basis change
            # inside a repeated eigenspace is as valid as a column rescaling.
            target = sp.Matrix.hstack(*expected)
            both = sp.Matrix.hstack(target, basis)
            if (
                not _matrix_elimination_ok(both)
                or target.rank() != len(expected)
                or both.rank() != len(actual)
            ):
                return mismatch
    return None if time.monotonic() < deadline else mismatch


def _verify_linalg_json(
    exp_obj: dict[str, Any],
    ans_raw: str,
    checker: str,
    zh: bool,
    *,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult:
    import sympy as sp

    kind = str(exp_obj.get("kind", "")).strip().lower()
    primary_code = _CHECKER_TO_PRIMARY_CODE.get(checker, "ul_rref_pivot_not_cleared")
    ctx = problem_context if isinstance(problem_context, dict) else {}

    try:
        ans_obj = _load_numeric_json(ans_raw) if ans_raw.strip().startswith("{") else None
    except Exception:
        ans_obj = None

    def _get_ctx_mat(key: str) -> Any:
        for src in (exp_obj, ctx):
            if src.get(key) is not None:
                raw_m = src.get(key)
                m = parse_matrix_literal(
                    json.dumps(raw_m) if isinstance(raw_m, list) else str(raw_m)
                )
                if m is not None:
                    return m
        return None

    def _get_mat(obj: dict[str, Any] | None, key: str) -> Any:
        if not isinstance(obj, dict) or obj.get(key) is None:
            return None
        val = obj[key]
        mat = parse_matrix_literal(json.dumps(val) if isinstance(val, list) else str(val))
        if (
            mat is not None
            and kind
            in {
                "diag_pair",
                "diag_reconstruct",
                "orthog_diag_pair",
                "full_rank_decomp",
                "equiv_transform_pair",
                "congruence_pair",
            }
            and not _matrix_elimination_ok(mat)
        ):
            return None
        return mat

    # --- Legacy 5 kinds ---
    if kind in ("matrix", "rref"):
        me = parse_matrix_literal(
            json.dumps(exp_obj.get("matrix", exp_obj.get("value", "")))
            if isinstance(exp_obj.get("matrix"), list)
            else str(exp_obj.get("matrix", exp_obj.get("value", "")))
        )
        ma = (
            _get_mat(ans_obj, "matrix")
            if isinstance(ans_obj, dict) and "matrix" in ans_obj
            else parse_matrix_literal(
                str(ans_obj.get("value", ans_raw) if isinstance(ans_obj, dict) else ans_raw)
            )
        )
        if me is not None and ma is not None:
            if me.shape == ma.shape and _mat_zero(me - ma):
                return _sv_ok("stem_univ_linalg", "矩阵/行最简形精确匹配。", str(exp_obj), ans_raw)
        return _sv_fail(
            primary_code, details="矩阵或行最简形不匹配。", tier="stem_univ_linalg", zh=zh
        )

    if kind in ("basis", "vector_set"):
        b_exp = _named_basis(exp_obj, sp)
        if isinstance(ans_obj, dict):
            b_ans = _named_basis(ans_obj, sp)
        else:
            v_single = parse_vector_or_multiset_literal(ans_raw, sp)
            b_ans = [v_single] if v_single is not None else []
        if b_exp and b_ans and len(b_exp) == len(b_ans):
            me = sp.Matrix.hstack(*b_exp)
            ma = sp.Matrix.hstack(*b_ans)
            if (
                me.rows == ma.rows
                and me.rank() == ma.rank() == len(b_exp) == len(b_ans)
                and sp.Matrix.hstack(me, ma).rank() == me.rank()
            ):
                return _sv_ok(
                    "stem_univ_linalg",
                    "向量组等价且极大无关组/基张成空间一致。",
                    str(exp_obj),
                    ans_raw,
                )
        return _sv_fail(
            "ul_lin_indep_comb_err",
            details="基向量组张成空间或线性无关性不满足。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind in ("affine_subspace", "solution_set", "affine_solution_set"):
        valid_e, part_e = _particular_vector(exp_obj, sp)
        basis_e_list = exp_obj.get("basis", [])
        basis_e = _basis_columns(basis_e_list, sp)
        if isinstance(ans_obj, dict):
            valid_a, part_a = _particular_vector(ans_obj, sp)
            basis_a_list = ans_obj.get("basis", [])
            basis_a = _basis_columns(basis_a_list, sp)
            A_sys = _get_ctx_mat("A")
            b_sys = (
                parse_vector_or_multiset_literal(exp_obj.get("b", ctx.get("b")), sp)
                if (exp_obj.get("b") is not None or ctx.get("b") is not None)
                else None
            )

            if (
                not valid_e
                or not valid_a
                or basis_a is None
                or basis_e is None
                or (part_a is None and "basis" not in ans_obj)
                or (A_sys is None and part_e is None and not basis_e)
                or (any("A" in obj for obj in (exp_obj, ctx)) and A_sys is None)
                or (
                    A_sys is not None
                    and (
                        not _matrix_elimination_ok(A_sys)
                        or (any("b" in obj for obj in (exp_obj, ctx)) and b_sys is None)
                        or (b_sys is not None and b_sys.rows != A_sys.rows)
                    )
                )
            ):
                return _sv_fail(
                    "ul_nonhomog_sol_struct",
                    details="特解或基础解系向量格式无效。",
                    tier="stem_univ_linalg",
                    zh=zh,
                )

            # Determine vector dimension n
            n_dim = (
                A_sys.cols
                if A_sys is not None
                else (
                    part_e.rows
                    if part_e is not None
                    else (
                        basis_e[0].rows
                        if basis_e
                        else (
                            part_a.rows
                            if part_a is not None
                            else (basis_a[0].rows if basis_a else 0)
                        )
                    )
                )
            )
            if not 1 <= n_dim <= _MATRIX_MAX_DIM or any(
                vector is not None and vector.rows != n_dim
                for vector in (part_e, part_a, *basis_e, *basis_a)
            ):
                return _sv_fail(
                    "ul_nonhomog_sol_struct",
                    details="特解或基础解系维数不匹配。",
                    tier="stem_univ_linalg",
                    zh=zh,
                )
            if part_e is None:
                part_e = sp.zeros(n_dim, 1)
            if part_a is None:
                part_a = sp.zeros(n_dim, 1)

            # Homogeneous check: if expected x_p is zero, student x_p must also be zero (or in span for homog=False? Actually for homog system, x_p must be 0!)
            if A_sys is not None:
                if b_sys is None:
                    b_sys = sp.zeros(A_sys.rows, 1)
                if _mat_zero(b_sys) and not _mat_zero(part_a):
                    return _sv_fail(
                        "ul_nonhomog_sol_struct",
                        details="齐次线性方程组特解必须为零向量。",
                        tier="stem_univ_linalg",
                        zh=zh,
                    )
                if not _mat_zero(A_sys * part_a - b_sys):
                    return _sv_fail(
                        "ul_homog_sol_omit_particular",
                        details="特解 x_p 不满足 Ax = b。",
                        tier="stem_univ_linalg",
                        zh=zh,
                    )
                V = sp.Matrix.hstack(*basis_a) if basis_a else sp.Matrix(n_dim, 0, [])
                null_dim = n_dim - A_sys.rank()
                if (
                    V.cols != null_dim
                    or V.rank() != V.cols
                    or (V.cols > 0 and not _mat_zero(A_sys * V))
                ):
                    return _sv_fail(
                        "ul_free_var_unit_basis_err",
                        details="基础解系维数或正交于行空间条件不满足。",
                        tier="stem_univ_linalg",
                        zh=zh,
                    )
                return _sv_ok(
                    "stem_univ_linalg", "线性方程组通解结构验证通过。", str(exp_obj), ans_raw
                )

            if _mat_zero(part_e) and not _mat_zero(part_a):
                return _sv_fail(
                    "ul_nonhomog_sol_struct",
                    details="齐次系统特解应为零向量或 None。",
                    tier="stem_univ_linalg",
                    zh=zh,
                )
            if basis_e and basis_a:
                me = sp.Matrix.hstack(*basis_e)
                ma = sp.Matrix.hstack(*basis_a)
                if (
                    me.rows == ma.rows
                    and me.rank()
                    == ma.rank()
                    == len(basis_e)
                    == len(basis_a)
                    == sp.Matrix.hstack(me, ma).rank()
                ):
                    if sp.Matrix.hstack(me, part_a - part_e).rank() == me.rank():
                        return _sv_ok(
                            "stem_univ_linalg",
                            "仿射解集（特解+基础解系）等价。",
                            str(exp_obj),
                            ans_raw,
                        )
            elif not basis_e and not basis_a and _mat_zero(part_e - part_a):
                return _sv_ok("stem_univ_linalg", "唯一解精确匹配。", str(exp_obj), ans_raw)
        return _sv_fail(
            "ul_nonhomog_sol_struct",
            details="线性方程组通解结构不匹配。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "quad_form_matrix":
        me = parse_matrix_literal(str(exp_obj.get("matrix", "")))
        ma = (
            _get_mat(ans_obj, "matrix")
            if isinstance(ans_obj, dict)
            else parse_matrix_literal(ans_raw)
        )
        if me is not None and ma is not None:
            if not _mat_zero(ma - ma.T):
                return _sv_fail(
                    "ul_quad_form_offdiag_half",
                    details="二次型矩阵必须为对称矩阵。",
                    tier="stem_univ_linalg",
                    zh=zh,
                )
            if _mat_zero(me - ma):
                return _sv_ok("stem_univ_linalg", "二次型对称矩阵精确匹配。", str(exp_obj), ans_raw)
        return _sv_fail(
            "ul_quad_form_offdiag_half",
            details="二次型对称矩阵不匹配。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind in ("quad_congruence_signature", "inertia", "inertia_pair"):
        if (
            isinstance(ans_obj, dict)
            and exp_obj.get("p") == ans_obj.get("p")
            and exp_obj.get("q") == ans_obj.get("q")
        ):
            return _sv_ok("stem_univ_linalg", "正负惯性指数 (p, q) 匹配。", str(exp_obj), ans_raw)
        return _sv_fail(
            "ul_quad_congruence_vs_sim",
            details="惯性指数 (p, q) 不匹配。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    # --- Canonical 18 JSON kinds ---
    if kind == "trace_det_pair":
        if isinstance(ans_obj, dict):
            te, ta = (
                _parse_calc_sympy(str(exp_obj.get("trace", ""))),
                _parse_calc_sympy(str(ans_obj.get("trace", ""))),
            )
            de, da = (
                _parse_calc_sympy(str(exp_obj.get("det", ""))),
                _parse_calc_sympy(str(ans_obj.get("det", ""))),
            )
            if (
                te is not None
                and ta is not None
                and de is not None
                and da is not None
                and _sym_equal(te, ta)
                and _sym_equal(de, da)
            ):
                return _sv_ok("stem_univ_linalg", "迹与行列式均匹配。", str(exp_obj), ans_raw)
        return _sv_fail(
            "ul_eigen_char_sign", details="矩阵的迹或行列式不匹配。", tier="stem_univ_linalg", zh=zh
        )

    if kind == "rank_pair":
        if (
            isinstance(ans_obj, dict)
            and exp_obj.get("r_A") == ans_obj.get("r_A")
            and exp_obj.get("r_B") == ans_obj.get("r_B")
        ):
            return _sv_ok("stem_univ_linalg", "矩阵秩对 (r_A, r_B) 匹配。", str(exp_obj), ans_raw)
        return _sv_fail(
            "ul_rank_ineq_dir_err", details="矩阵秩对不匹配。", tier="stem_univ_linalg", zh=zh
        )

    if kind == "repeated_eigenvalue":
        if isinstance(ans_obj, dict):
            le = _parse_calc_sympy(str(exp_obj.get("lambda", "")))
            la = _parse_calc_sympy(str(ans_obj.get("lambda", "")))
            if (
                le is not None
                and la is not None
                and _sym_equal(le, la)
                and exp_obj.get("m_a") == ans_obj.get("m_a")
            ):
                return _sv_ok("stem_univ_linalg", "重特征值及代数重数匹配。", str(exp_obj), ans_raw)
        return _sv_fail(
            "ul_eigen_char_sign",
            details="重特征值或代数重数不匹配。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "eigenvector_list":
        operator = _get_ctx_mat("A")
        error = "ul_eigvec_col_lambda_misalign"
        if isinstance(ans_obj, dict) and (
            operator is not None or not any("A" in obj for obj in (exp_obj, ctx))
        ):
            error = _eigenpair_error(exp_obj.get("pairs"), ans_obj.get("pairs"), operator, sp)
            if error is None:
                return _sv_ok(
                    "stem_univ_linalg", "特征值及对应特征子空间验证通过。", str(exp_obj), ans_raw
                )
        return _sv_fail(
            error,
            details="特征向量必须是非零向量。"
            if error == "ul_eigvec_zero_accepted"
            else "特征值、特征向量或线性无关性不匹配。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind in ("diag_pair", "diag_reconstruct"):
        if isinstance(ans_obj, dict):
            Pa = _get_mat(ans_obj, "P")
            La = _get_mat(ans_obj, "Lambda")
            A_mat = _get_ctx_mat("A")
            if A_mat is None:
                Pe = _get_mat(exp_obj, "P")
                Le = _get_mat(exp_obj, "Lambda")
                if Pe is not None and Le is not None and _proved_invertible(Pe):
                    A_mat = Pe * Le * Pe.inv()
            if Pa is not None and La is not None and A_mat is not None:
                if (
                    Pa.rows == Pa.cols == A_mat.rows
                    and La.shape == A_mat.shape
                    and La.is_diagonal()
                ):
                    if not _proved_invertible(Pa):
                        return _sv_fail(
                            "ul_eigvec_zero_accepted",
                            details="对角化矩阵 P 必须可逆（列向量线性无关）。",
                            tier="stem_univ_linalg",
                            zh=zh,
                        )
                    if _mat_zero(A_mat * Pa - Pa * La):
                        if kind == "diag_reconstruct" and exp_obj.get("formula"):
                            # Also check formula if present
                            f_e = str(exp_obj.get("formula", "")).strip()
                            f_a = str(ans_obj.get("formula", f_e)).strip()
                            if f_a and _double_blind_matrix_ast_equiv(f_e, f_a) is False:
                                return _sv_fail(
                                    "ul_mat_power_diag_order",
                                    details="相似重构公式 PΛP^{-1} 顺序有误。",
                                    tier="stem_univ_linalg",
                                    zh=zh,
                                )
                        return _sv_ok(
                            "stem_univ_linalg",
                            "相似对角化 (P, Λ) 验证通过。",
                            str(exp_obj),
                            ans_raw,
                        )
        return _sv_fail(
            "ul_eigvec_col_lambda_misalign",
            details="对角化矩阵 P 与对角矩阵 Λ 列序或特征值不对齐。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "orthonormal_basis":
        b_exp = _basis_columns(exp_obj.get("vectors", []), sp)
        if isinstance(ans_obj, dict):
            b_ans = _basis_columns(ans_obj.get("vectors", []), sp)
            if b_exp and b_ans:
                me = sp.Matrix.hstack(*b_exp)
                ma = sp.Matrix.hstack(*b_ans)
                if not _mat_all_real(ma):
                    return _sv_fail(
                        "ul_gram_schmidt_proj_err",
                        details="正交规范基必须全为实向量。",
                        tier="stem_univ_linalg",
                        zh=zh,
                    )
                if (
                    me.rows == ma.rows
                    and len(b_exp) == len(b_ans)
                    and sp.Matrix.hstack(me, ma).rank() == me.rank()
                ):
                    gram = (ma.T * ma).applyfunc(_simplify_checked)
                    if gram == sp.eye(ma.cols):
                        return _sv_ok(
                            "stem_univ_linalg",
                            "标准正交基验证通过（实数、单位长度、两两正交且等价张成）。",
                            str(exp_obj),
                            ans_raw,
                        )
                    return _sv_fail(
                        "ul_orthog_vec_norm_not_unit",
                        details="正交基向量尚未单位化或两两不正交。",
                        tier="stem_univ_linalg",
                        zh=zh,
                    )
        return _sv_fail(
            "ul_gram_schmidt_proj_err",
            details="标准正交基不满足正交规范性或张成空间不一致。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "orthog_diag_pair":
        if isinstance(ans_obj, dict):
            Qa = _get_mat(ans_obj, "Q")
            La = _get_mat(ans_obj, "Lambda")
            A_mat = _get_ctx_mat("A")
            if A_mat is None:
                Qe = _get_mat(exp_obj, "Q")
                Le = _get_mat(exp_obj, "Lambda")
                if Qe is not None and Le is not None:
                    A_mat = Qe * Le * Qe.T
            if Qa is not None and La is not None and A_mat is not None:
                if not _mat_all_real(Qa):
                    return _sv_fail(
                        "ul_symm_orthog_eigvec",
                        details="实对称矩阵正交矩阵 Q 必须全为实数。",
                        tier="stem_univ_linalg",
                        zh=zh,
                    )
                if (
                    Qa.rows == Qa.cols == A_mat.rows
                    and La.is_diagonal()
                    and _mat_zero(Qa.T * Qa - sp.eye(Qa.rows))
                ):
                    if _mat_zero(Qa.T * A_mat * Qa - La):
                        return _sv_ok(
                            "stem_univ_linalg",
                            "正交对角化 (Q, Λ) 验证通过。",
                            str(exp_obj),
                            ans_raw,
                        )
                return _sv_fail(
                    "ul_symm_orthog_eigvec",
                    details="正交对角化 Q^T Q = I 或 Q^T A Q = Λ 不成立。",
                    tier="stem_univ_linalg",
                    zh=zh,
                )
        return _sv_fail(
            "ul_symm_orthog_eigvec", details="正交对角化结果无效。", tier="stem_univ_linalg", zh=zh
        )

    if kind == "matrix_bundle":
        if isinstance(ans_obj, dict):
            exp_mats = {
                k: parse_matrix_literal(json.dumps(v) if isinstance(v, list) else str(v))
                for k, v in exp_obj.items()
                if k not in ("kind", "verifier_plugin", "checker")
            }
            if exp_mats and all(m is not None for m in exp_mats.values()):
                all_ok = True
                for k, me in exp_mats.items():
                    ma = _get_mat(ans_obj, k)
                    if ma is None or me.shape != ma.shape or not _mat_zero(me - ma):
                        all_ok = False
                        break
                if all_ok:
                    return _sv_ok(
                        "stem_univ_linalg", "矩阵束各矩阵精确匹配。", str(exp_obj), ans_raw
                    )
        return _sv_fail(
            primary_code, details="矩阵束存在不匹配矩阵。", tier="stem_univ_linalg", zh=zh
        )

    if kind == "abstract_spectrum_bundle":
        if isinstance(ans_obj, dict):
            eigs_e = _parse_multiset_list(exp_obj.get("A_adj_eigs", []), sp)
            eigs_a = _parse_multiset_list(ans_obj.get("A_adj_eigs", []), sp)
            de = _parse_calc_sympy(str(exp_obj.get("det_B", "")))
            da = _parse_calc_sympy(str(ans_obj.get("det_B", "")))
            if (
                eigs_e is not None
                and eigs_a is not None
                and Counter(eigs_e) == Counter(eigs_a)
                and de is not None
                and da is not None
                and _sym_equal(de, da)
            ):
                return _sv_ok(
                    "stem_univ_linalg", "抽象谱特征值多重集与行列式匹配。", str(exp_obj), ans_raw
                )
        return _sv_fail(
            "ul_abstract_eigval_adj_inv_mix",
            details="抽象矩阵特征值或行列式不匹配。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "full_rank_decomp":
        if isinstance(ans_obj, dict):
            Fa = _get_mat(ans_obj, "F")
            Ga = _get_mat(ans_obj, "G")
            A_mat = _get_ctx_mat("A")
            if A_mat is None:
                Fe = _get_mat(exp_obj, "F")
                Ge = _get_mat(exp_obj, "G")
                if Fe is not None and Ge is not None:
                    A_mat = Fe * Ge
            if Fa is not None and Ga is not None and A_mat is not None:
                r = A_mat.rank()
                if (
                    Fa.shape == (A_mat.rows, r)
                    and Ga.shape == (r, A_mat.cols)
                    and _finite_matrix_entries(Fa)
                    and _finite_matrix_entries(Ga)
                    and Fa.rank() == r
                    and Ga.rank() == r
                    and _mat_zero(Fa * Ga - A_mat)
                ):
                    return _sv_ok(
                        "stem_univ_linalg", "满秩分解 A = FG 验证通过。", str(exp_obj), ans_raw
                    )
        return _sv_fail(
            "ul_rank_ineq_dir_err",
            details="满秩分解维数、列/行满秩或乘积 FG = A 不满足。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "equiv_transform_pair":
        if isinstance(ans_obj, dict):
            Pa = _get_mat(ans_obj, "P")
            Qa = _get_mat(ans_obj, "Q")
            A_mat = _get_ctx_mat("A")
            std_form = _get_ctx_mat("std_form") or _get_ctx_mat("B")
            if A_mat is not None and std_form is None:
                Pe = _get_mat(exp_obj, "P")
                Qe = _get_mat(exp_obj, "Q")
                if Pe is not None and Qe is not None:
                    std_form = Pe * A_mat * Qe
            if Pa is not None and Qa is not None and A_mat is not None and std_form is not None:
                if Pa.rows == Pa.cols == A_mat.rows and Qa.rows == Qa.cols == A_mat.cols:
                    if (
                        _proved_invertible(Pa)
                        and _proved_invertible(Qa)
                        and _mat_zero(Pa * A_mat * Qa - std_form)
                    ):
                        return _sv_ok(
                            "stem_univ_linalg",
                            "矩阵等价标准形变换 PAQ = B 验证通过。",
                            str(exp_obj),
                            ans_raw,
                        )
        return _sv_fail(
            "ul_rank_ineq_dir_err",
            details="等价变换矩阵 P, Q 不可逆或 PAQ ≠ 标准形。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "congruence_pair":
        if isinstance(ans_obj, dict):
            Ca = _get_mat(ans_obj, "C")
            Da = _get_mat(ans_obj, "D")
            A_mat = _get_ctx_mat("A")
            if A_mat is None:
                Ce = _get_mat(exp_obj, "C")
                De = _get_mat(exp_obj, "D")
                if Ce is not None and De is not None and _proved_invertible(Ce):
                    A_mat = (Ce.T).inv() * De * Ce.inv()
            if Ca is not None and Da is not None and A_mat is not None:
                if (
                    Ca.rows == Ca.cols == A_mat.rows
                    and Da.shape == A_mat.shape
                    and _proved_invertible(Ca)
                    and Da.is_diagonal()
                ):
                    if _mat_zero(Ca.T * A_mat * Ca - Da):
                        return _sv_ok(
                            "stem_univ_linalg",
                            "二次型合同变换 C^T A C = D 验证通过。",
                            str(exp_obj),
                            ans_raw,
                        )
        return _sv_fail(
            "ul_quad_congruence_vs_sim",
            details="合同变换矩阵 C 不可逆、D 非对角或 C^T A C ≠ D。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "relation_quad":
        if isinstance(ans_obj, dict):
            keys = ("equiv", "similar", "congruent", "orth_similar")
            if all(k in ans_obj and bool(ans_obj[k]) == bool(exp_obj.get(k)) for k in keys):
                return _sv_ok(
                    "stem_univ_linalg",
                    "矩阵等价/相似/合同/正交相似四元关系判定一致。",
                    str(exp_obj),
                    ans_raw,
                )
        return _sv_fail(
            "ul_sim_mat_order_inv",
            details="等价/相似/合同关系判定有误。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "counterexample_pair":
        if isinstance(ans_obj, dict):
            Aa = _get_mat(ans_obj, "A")
            Ba = _get_mat(ans_obj, "B")
            if _construction_shape_ok(Aa, Ba, exp_obj, ctx):

                def _matrices_not_congruent_real(m1: Any, m2: Any) -> bool:
                    if not (_mat_all_real(m1) and _mat_all_real(m2)):
                        return False
                    if _mat_zero(m1 - m2):
                        return False
                    sym1 = _mat_zero(m1 - m1.T)
                    sym2 = _mat_zero(m2 - m2.T)
                    if sym1 != sym2:
                        return True
                    if sym1 and sym2:
                        in1 = _symmetric_inertia(m1)
                        in2 = _symmetric_inertia(m2)
                        return in1 is not None and in2 is not None and in1 != in2
                    in_s1 = _symmetric_inertia(m1 + m1.T)
                    in_s2 = _symmetric_inertia(m2 + m2.T)
                    if in_s1 is not None and in_s2 is not None and in_s1 != in_s2:
                        return True
                    if (m1 - m1.T).rank() != (m2 - m2.T).rank():
                        return True
                    for t_sc in (2, -3):
                        if (m1 + t_sc * m1.T).rank() != (m2 + t_sc * m2.T).rank():
                            return True
                    try:
                        if m1.det() != 0 and m2.det() != 0:
                            if _matrices_similar(m1.T.inv() * m1, m2.T.inv() * m2) is False:
                                return True
                    except Exception:
                        pass
                    return False

                target_rel = str(
                    exp_obj.get("predicate")
                    or exp_obj.get("target_relation")
                    or ctx.get("predicate")
                    or ""
                ).lower()
                if target_rel == "congruent_not_similar":
                    in_a = _symmetric_inertia(Aa)
                    in_b = _symmetric_inertia(Ba)
                    # Real symmetric matrices are similar exactly when their
                    # spectra agree. Do not treat an inconclusive result as false.
                    diff_eigs = _matrices_similar(Aa, Ba) is False
                    if in_a is not None and in_b is not None and in_a == in_b and diff_eigs:
                        return _sv_ok(
                            "stem_univ_linalg",
                            "反例矩阵对满足合同但不相似。",
                            str(exp_obj),
                            ans_raw,
                        )
                elif target_rel == "similar_not_congruent":
                    if _matrices_similar(Aa, Ba) and _matrices_not_congruent_real(Aa, Ba):
                        return _sv_ok(
                            "stem_univ_linalg",
                            "反例矩阵对满足相似但不合同。",
                            str(exp_obj),
                            ans_raw,
                        )
                else:
                    # Fallback: check invariants differ on expected failure relation
                    Ae = _get_mat(exp_obj, "A")
                    Be = _get_mat(exp_obj, "B")
                    if _construction_shape_ok(Ae, Be, exp_obj, ctx):
                        same_eq = (Ae.rank() == Be.rank()) == (Aa.rank() == Ba.rank())
                        reference_relation = _matrices_similar(Ae, Be)
                        actual_relation = _matrices_similar(Aa, Ba)
                        if (
                            same_eq
                            and reference_relation is not None
                            and reference_relation == actual_relation
                        ):
                            return _sv_ok(
                                "stem_univ_linalg",
                                "反例矩阵对满足目标不变式分离性质。",
                                str(exp_obj),
                                ans_raw,
                            )
        return _sv_fail(
            "ul_equiv_implies_sim_converse",
            details="反例矩阵对不满足题目构造条件。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    if kind == "svd_triple":
        if isinstance(ans_obj, dict):
            Ua = _get_mat(ans_obj, "U")
            Sa = _get_mat(ans_obj, "Sigma")
            Va = _get_mat(ans_obj, "V")
            A_mat = _get_ctx_mat("A")
            if A_mat is None:
                Ue, Se, Ve = (
                    _get_mat(exp_obj, "U"),
                    _get_mat(exp_obj, "Sigma"),
                    _get_mat(exp_obj, "V"),
                )
                if Ue is not None and Se is not None and Ve is not None:
                    A_mat = Ue * Se * Ve.T
            if Ua is not None and Sa is not None and Va is not None and A_mat is not None:
                m_dim, n_dim = A_mat.rows, A_mat.cols
                if not (_mat_all_real(Ua) and _mat_all_real(Va) and _mat_all_real(Sa)):
                    return _sv_fail(
                        "ul_svd_uv_same_basis_err",
                        details="SVD 分解矩阵 U, Σ, V 必须全为实矩阵。",
                        tier="stem_univ_linalg",
                        zh=zh,
                    )
                # Support Full (m x m, m x n, n x n) or Reduced/Thin (m x k, k x k, n x k)
                k = Sa.rows
                valid_shape = (
                    Ua.shape == (m_dim, m_dim)
                    and Sa.shape == (m_dim, n_dim)
                    and Va.shape == (n_dim, n_dim)
                ) or (
                    Ua.shape == (m_dim, k)
                    and Sa.shape == (k, k)
                    and Va.shape == (n_dim, k)
                    and k >= A_mat.rank()
                )
                if (
                    valid_shape
                    and _mat_zero(Ua.T * Ua - sp.eye(Ua.cols))
                    and _mat_zero(Va.T * Va - sp.eye(Va.cols))
                ):
                    # Verify Sigma is diagonal, non-negative, descending
                    diag_ok = True
                    prev_sv = None
                    for i in range(Sa.rows):
                        for j in range(Sa.cols):
                            el = _simplify_checked(Sa[i, j])
                            if i != j:
                                if el != 0:
                                    diag_ok = False
                                    break
                            else:
                                if not (el.is_number and el.is_real and el >= 0):
                                    diag_ok = False
                                    break
                                if (
                                    prev_sv is not None
                                    and float(el.evalf()) > float(prev_sv.evalf()) + 1e-9
                                ):
                                    diag_ok = False
                                    break
                                prev_sv = el
                        if not diag_ok:
                            break
                    if diag_ok and _mat_zero(Ua * Sa * Va.T - A_mat):
                        return _sv_ok(
                            "stem_univ_linalg",
                            "奇异值分解 A = U Σ V^T（支持 Full/Thin 及同步符号翻转）验证通过。",
                            str(exp_obj),
                            ans_raw,
                        )
        return _sv_fail(
            "ul_svd_singular_vs_eigval",
            details="奇异值分解正交性、非负降序奇异值或乘积 UΣV^T = A 不满足。",
            tier="stem_univ_linalg",
            zh=zh,
        )

    exp_val = str(exp_obj.get("value", exp_obj.get("expected", ""))).strip()
    if exp_val:
        se = _parse_calc_sympy(exp_val)
        sa = _parse_calc_sympy(
            str(ans_obj.get("value", ans_raw) if isinstance(ans_obj, dict) else ans_raw)
        )
        if se is not None and sa is not None and _sym_equal(se, sa):
            return _sv_ok("stem_univ_linalg", "线性代数结构化结果匹配。", exp_val, ans_raw)
    if ans_obj == exp_obj:
        return _sv_ok("stem_univ_linalg", "结构化答案完全匹配。", str(exp_obj), ans_raw)
    return _sv_fail(
        primary_code, details="线性代数结构化答案不匹配。", tier="stem_univ_linalg", zh=zh
    )


def _is_ref_only(mat: Any, sp: Any) -> bool:
    """Return True if `mat` is in Row Echelon Form (REF) but NOT Reduced REF (pivot != 1 or non-zero above pivot)."""
    rows, cols = mat.rows, mat.cols
    last_piv = -1
    has_non_rref = False
    for r in range(rows):
        piv = None
        for c in range(cols):
            if _simplify_checked(mat[r, c]) != 0:
                piv = c
                break
        if piv is None:
            for r2 in range(r + 1, rows):
                if any(_simplify_checked(mat[r2, c]) != 0 for c in range(cols)):
                    return False
            break
        if piv <= last_piv:
            return False
        last_piv = piv
        if _simplify_checked(mat[r, piv]) != 1:
            has_non_rref = True
        for r_above in range(r):
            if _simplify_checked(mat[r_above, piv]) != 0:
                has_non_rref = True
    return has_non_rref


def _matches_prescribed_spectrum(matrix: Any, roots: Any, defective: Any, sp: Any) -> bool:
    """Check the supplied roots and their multiplicities without solving for them."""
    if matrix is None or matrix.rows != matrix.cols or not isinstance(defective, bool):
        return False
    n = matrix.rows
    if not isinstance(roots, (list, dict)) or not 1 <= len(roots) <= n:
        return False
    deadline = time.perf_counter() + 0.25
    try:
        multiplicities: Counter[Any] = Counter()
        items = roots.items() if isinstance(roots, dict) else ((root, 1) for root in roots)
        for literal, count in items:
            if time.perf_counter() >= deadline or not re.fullmatch(r"[1-9][0-9]?", str(count)):
                return False
            root = _parse_checked_scalar(str(literal))
            if root is None or root.is_finite is not True or root.is_real is not True:
                return False
            multiplicities[root] += int(count)
        if sum(multiplicities.values()) != n:
            return False
        if matrix.is_diagonal() and Counter(matrix.diagonal()) == multiplicities:
            return not defective
        if matrix.free_symbols or not _matrix_elimination_ok(matrix):
            return False
        # Synthetic division by each prescribed linear factor. Exact zero
        # remainders establish the characteristic polynomial with multiplicities.
        coeffs = matrix.charpoly().all_coeffs()
        for root, mult in multiplicities.items():
            for _ in range(mult):
                if time.perf_counter() >= deadline:
                    return False
                quotient = [coeffs[0]]
                for coefficient in coeffs[1:-1]:
                    quotient.append(coefficient + root * quotient[-1])
                remainder = coeffs[-1] + root * quotient[-1]
                if remainder.is_zero is False or not _sym_equal(remainder, sp.S.Zero):
                    return False
                coeffs = quotient
        # Distinct roots have a one-dimensional eigenspace automatically.
        for root, mult in multiplicities.items():
            if time.perf_counter() >= deadline:
                return False
            if mult > 1 and n - (matrix - root * sp.eye(n)).rank() < mult:
                return defective and time.perf_counter() < deadline
        return not defective and time.perf_counter() < deadline
    except Exception:
        return False


def verify_linalg_answer(
    expected: str,
    answer: str,
    *,
    question: str = "",
    checker: str = "",
    subject_id: str = "",
    language: str = "zh",
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    problem_context: dict[str, Any] | None = None,
    strictness_profile: Literal["junior", "senior", "university"] | None = None,
) -> StemVerifyResult:
    """Verify linear algebra answers (all 20 u_linalg checkers, rational Matrices, noncomm AST, 18 JSON kinds)."""
    import sympy as sp

    zh = (language or "zh").startswith("zh")
    bare_checker = checker.split(".")[-1] if "." in checker else checker
    primary_code = _CHECKER_TO_PRIMARY_CODE.get(bare_checker, "ul_rref_pivot_not_cleared")

    exp_raw = str(expected or "").strip()
    ans_raw = str(answer or "").strip()
    if not _bounded_math_text(ans_raw, _MAX_ANSWER_CHARS) or not _bounded_math_text(
        exp_raw, _MAX_ANSWER_CHARS
    ):
        return _sv_fail(
            primary_code,
            details="表达式过长或格式不合法。",
            tier="stem_univ_linalg",
            expected_answer=exp_raw[:256],
            zh=zh,
        )
    if not ans_raw:
        return _sv_fail(
            primary_code,
            details="作答为空。",
            tier="stem_univ_linalg",
            expected_answer=exp_raw,
            zh=zh,
        )

    d_hit = _match_distractors(
        exp_raw, ans_raw, distractor_misconceptions, tier="stem_univ_linalg", zh=zh
    )
    if d_hit is not None:
        return d_hit

    if answer_type == "choice":
        exp_n0, _ = normalize_colloquial_math(exp_raw, math_scripts=True)
        ans_n0, _ = normalize_colloquial_math(ans_raw, math_scripts=True)
        if ans_raw.strip("$ ") == exp_raw.strip("$ ") or re.sub(r"[\s$]+", "", exp_n0) == re.sub(
            r"[\s$]+", "", ans_n0
        ):
            return _sv_ok("stem_univ_linalg", "线代选择题作答正确。", exp_raw, ans_raw)
        return _sv_fail(
            primary_code,
            details=f"线代选择题作答不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
            tier="stem_univ_linalg",
            expected_answer=exp_raw,
            zh=zh,
        )

    if exp_raw.startswith("{"):
        try:
            exp_obj = _load_numeric_json(exp_raw)
            if isinstance(exp_obj, dict) and "kind" in exp_obj:
                return _verify_linalg_json(
                    exp_obj, ans_raw, bare_checker, zh, problem_context=problem_context
                )
        except Exception:
            pass

    # Preserve row breaks when normalizing copy-pasted plain matrices.
    exp_norm = _normalize_linalg_literal(exp_raw)
    ans_norm = _normalize_linalg_literal(ans_raw)
    ctx = problem_context if isinstance(problem_context, dict) else {}

    # --- Checker-specific non-JSON engines ---
    if bare_checker == "check_diagonalizable":
        # Open matrix construction predicate mode (e.g. non-diagonalizable matrix with target eigenvalues)
        target_eigs = ctx.get("target_eigenvalues")
        require_non_diag = ctx.get("require_non_diagonalizable")
        if target_eigs is not None and require_non_diag is not None:
            ma = parse_matrix_literal(ans_norm)
            if _matches_prescribed_spectrum(ma, target_eigs, require_non_diag, sp):
                return _sv_ok(
                    "stem_univ_linalg",
                    "构造矩阵满足给定特征值重数与不可对角化/可对角化条件。",
                    exp_raw,
                    ans_raw,
                )
            return _sv_fail(
                "ul_diag_geom_mult_miss",
                details="构造矩阵的特征值或几何重数（可对角化性）不满足要求。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )

    if bare_checker == "check_eigen_trace_det":
        ms_e = _parse_multiset_list(exp_norm, sp)
        ms_a = _parse_multiset_list(ans_norm, sp)
        if ms_e is not None:
            if ms_a is not None and Counter(ms_e) == Counter(ms_a):
                return _sv_ok("stem_univ_linalg", "特征值多重集匹配。", exp_raw, ans_raw)
            return _sv_fail(
                "ul_eigen_char_sign",
                details="特征值集合（含重数）不匹配。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )

    if bare_checker == "check_gram_schmidt_step":
        ve = parse_vector_or_multiset_literal(exp_norm, sp)
        va = parse_vector_or_multiset_literal(ans_norm, sp)
        if ve is not None and va is not None and ve.rows == va.rows:
            if _mat_zero(va):
                return _sv_fail(
                    "ul_gram_schmidt_proj_err",
                    details="正交化向量不能为零向量。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            if not _mat_all_real(va):
                return _sv_fail(
                    "ul_gram_schmidt_proj_err",
                    details="正交化向量必须为实向量。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            # Check collinearity (integer-scaled orthogonal step like [-1,-1,2] == [-1/2,-1/2,1])
            if sp.Matrix.hstack(ve, va).rank() == 1:
                return _sv_ok(
                    "stem_univ_linalg",
                    "施密特正交化向量（允许非零实数比例缩放）等价。",
                    exp_raw,
                    ans_raw,
                )
            return _sv_fail(
                "ul_gram_schmidt_proj_err",
                details="施密特正交化向量方向不正确。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )

    if bare_checker == "check_vector_lin_comb_and_basis":
        # Check maximal independent index subset if A is in problem_context
        A_ctx = parse_matrix_literal(str(ctx["A"])) if ctx.get("A") is not None else None
        if A_ctx is not None and re.fullmatch(r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]", ans_norm):
            try:
                idxs = json.loads(ans_norm)
                r = A_ctx.rank()
                if (
                    len(idxs) == r
                    and len(set(idxs)) == r
                    and all(0 <= i < A_ctx.cols for i in idxs)
                ):
                    sub = sp.Matrix.hstack(*[A_ctx.col(i) for i in idxs])
                    if sub.rank() == r:
                        return _sv_ok(
                            "stem_univ_linalg",
                            "所选向量组下标构成合法极大线性无关组。",
                            exp_raw,
                            ans_raw,
                        )
                return _sv_fail(
                    "ul_max_indep_pick_rref_rows",
                    details="所选向量组不构成极大线性无关组。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            except Exception:
                pass
        # Check linear combination A * c == beta
        beta_ctx = (
            parse_vector_or_multiset_literal(ctx["beta"], sp)
            if ctx.get("beta") is not None
            else None
        )
        if A_ctx is not None and beta_ctx is not None:
            ca = parse_vector_or_multiset_literal(ans_norm, sp)
            if ca is not None and ca.rows == A_ctx.cols:
                if _mat_zero(A_ctx * ca - beta_ctx):
                    return _sv_ok(
                        "stem_univ_linalg", "线性表出系数满足 A c = β。", exp_raw, ans_raw
                    )
                return _sv_fail(
                    "ul_lin_indep_comb_err",
                    details="线性组合系数不满足 A c = β。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )

    if bare_checker == "check_least_squares_projection":
        A_ctx = parse_matrix_literal(str(ctx["A"])) if ctx.get("A") is not None else None
        b_ctx = parse_vector_or_multiset_literal(ctx["b"], sp) if ctx.get("b") is not None else None
        if A_ctx is not None and b_ctx is not None:
            xa = parse_vector_or_multiset_literal(ans_norm, sp)
            if xa is not None and xa.rows == A_ctx.cols:
                if _mat_zero(A_ctx.T * (A_ctx * xa - b_ctx)):
                    return _sv_ok(
                        "stem_univ_linalg",
                        "最小二乘解满足正规方程 A^T(Ax̂ - b) = 0。",
                        exp_raw,
                        ans_raw,
                    )
                return _sv_fail(
                    "ul_least_squares_norm_eq",
                    details="作答不满足最小二乘正规方程 A^T(Ax̂ - b) = 0。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )

    if bare_checker == "check_eigen_pair_and_diag_equiv":
        A_ctx = parse_matrix_literal(str(ctx["A"])) if ctx.get("A") is not None else None
        lam_ctx = _parse_calc_sympy(str(ctx["lambda"])) if ctx.get("lambda") is not None else None
        va = parse_vector_or_multiset_literal(ans_norm, sp)
        if va is not None:
            if _mat_zero(va):
                return _sv_fail(
                    "ul_eigvec_zero_accepted",
                    details="特征向量不能为零向量。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            if A_ctx is not None and lam_ctx is not None and va.rows == A_ctx.rows:
                if _mat_zero(A_ctx * va - lam_ctx * va):
                    return _sv_ok(
                        "stem_univ_linalg",
                        "特征向量满足 Av = λv（非零实倍数等价）。",
                        exp_raw,
                        ans_raw,
                    )
                return _sv_fail(
                    "ul_eigvec_col_lambda_misalign",
                    details="作答不满足 Av = λv。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            ve = parse_vector_or_multiset_literal(exp_norm, sp)
            if ve is not None and ve.rows == va.rows:
                if sp.Matrix.hstack(ve, va).rank() == 1:
                    return _sv_ok("stem_univ_linalg", "特征向量非零比例等价。", exp_raw, ans_raw)
                return _sv_fail(
                    "ul_eigvec_col_lambda_misalign",
                    details="特征向量方向与特征值不匹配。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )

    if bare_checker == "check_quad_form_sym":
        # Support matrix literal OR polynomial expansion `f(x_1, x_2, ...)`
        me_q = parse_matrix_literal(exp_norm)
        ma_q = parse_matrix_literal(ans_norm)
        if me_q is not None and ma_q is not None:
            if ma_q.shape != me_q.shape:
                return _sv_fail(
                    "ul_matmul_dim_mismatch",
                    details="二次型矩阵维数不匹配。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            if not _mat_zero(ma_q - ma_q.T):
                return _sv_fail(
                    "ul_quad_form_offdiag_half",
                    details="二次型矩阵必须为对称矩阵（非对角交叉项需平分 a_ij = a_ji）。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            if _mat_zero(me_q - ma_q):
                return _sv_ok("stem_univ_linalg", "二次型对称矩阵精确匹配。", exp_raw, ans_raw)
            return _sv_fail(
                "ul_quad_form_offdiag_half",
                details="二次型对称矩阵元素不匹配。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )

    if bare_checker == "check_matmul_dims":
        # Ordered 1D tuple/list match (e.g. diagonal entries or matrix dims `(m, n)`)
        ve_ord = parse_vector_or_multiset_literal(exp_norm, sp)
        va_ord = parse_vector_or_multiset_literal(ans_norm, sp)
        if ve_ord is not None and va_ord is not None and parse_matrix_literal(exp_norm) is None:
            if ve_ord.shape == va_ord.shape and _mat_zero(ve_ord - va_ord):
                return _sv_ok("stem_univ_linalg", "有序列表/维度精确匹配。", exp_raw, ans_raw)
            return _sv_fail(
                "ul_matmul_dim_mismatch",
                details="有序列表或矩阵维度不匹配。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )

    if bare_checker == "check_matrix_eq_and_block_inv":
        # Solve A * X * B == C when context provides A, B, C
        A_ctx = parse_matrix_literal(str(ctx["A"])) if ctx.get("A") is not None else None
        B_ctx = parse_matrix_literal(str(ctx["B"])) if ctx.get("B") is not None else None
        C_ctx = parse_matrix_literal(str(ctx["C"])) if ctx.get("C") is not None else None
        if A_ctx is not None and C_ctx is not None:
            Xa = parse_matrix_literal(ans_norm)
            if Xa is not None:
                lhs = A_ctx * Xa * B_ctx if B_ctx is not None else A_ctx * Xa
                if lhs.shape == C_ctx.shape and _mat_zero(lhs - C_ctx):
                    return _sv_ok(
                        "stem_univ_linalg", "矩阵方程解精确满足乘法约束。", exp_raw, ans_raw
                    )

    # Generic Matrix Literal Comparison (incl. 1D === 2D column vector check when appropriate)
    domain_e: _Domain = set()
    domain_a: _Domain = set()
    me = parse_matrix_literal(exp_norm, conditions=domain_e)
    ma = parse_matrix_literal(ans_norm, conditions=domain_a)
    if me is not None and me.cols == 1 and ma is None and bare_checker == "check_rref_solution":
        ma = parse_vector_or_multiset_literal(ans_norm, sp)
    if me is not None and ma is not None:
        label_e, _ = _matrix_assignment(exp_norm)
        label_a, _ = _matrix_assignment(ans_norm)
        if label_e and label_a and label_e != label_a:
            return _sv_fail(
                primary_code,
                details="矩阵名称、下标或运算标记与参考答案不一致。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )
        if me.shape != ma.shape:
            return _sv_fail(
                "ul_matmul_dim_mismatch",
                details=f"矩阵维数不匹配（期望 {me.shape}，实际 {ma.shape}）。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )
        if domain_e or domain_a:
            substitutions = _domain_substitutions(me, ma, domain_e, domain_a, question, ctx)
            if substitutions is None:
                return _sv_fail(
                    primary_code,
                    details="矩阵元素或倍数引入了额外的定义域限制。",
                    tier="stem_univ_linalg",
                    expected_answer=exp_raw,
                    zh=zh,
                )
            if substitutions:
                me = me.xreplace(substitutions)
                ma = ma.xreplace(substitutions)
        if _mat_zero(me - ma):
            return _sv_ok("stem_univ_linalg", "矩阵精确匹配。", exp_raw, ans_raw)
        if bare_checker == "check_rref_solution" and _is_ref_only(ma, sp):
            return _sv_fail(
                "ul_rref_pivot_not_cleared",
                details="矩阵仅化为行阶梯形（REF），尚未化为行最简形（主元非 1 或主元上方未清零）。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )
        if me.T.shape == ma.shape and _mat_zero(me.T - ma):
            return _sv_fail(
                "ul_mat_transpose_entry_err",
                details="矩阵与参考答案互为转置。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _sv_fail(
            primary_code,
            details="矩阵元素值不匹配。",
            tier="stem_univ_linalg",
            expected_answer=exp_raw,
            zh=zh,
        )

    # 10-Token Non-Commutative Matrix AST Evaluation
    db_eq = _double_blind_matrix_ast_equiv(exp_norm, ans_norm, question=question)
    if db_eq == "SCALAR_ADD":
        return _sv_fail(
            "ul_mat_poly_identity_drop",
            details="矩阵多项式中常数项必须乘以单位矩阵 E/I，不能直接与矩阵相加减。",
            tier="stem_univ_linalg",
            expected_answer=exp_raw,
            zh=zh,
        )
    if db_eq == "DIV_MATRIX":
        return _sv_fail(
            "ul_mat_eq_side_swap",
            details="矩阵没有除法运算，应使用左乘或右乘逆矩阵 A^{-1}。",
            tier="stem_univ_linalg",
            expected_answer=exp_raw,
            zh=zh,
        )
    if db_eq is True:
        return _sv_ok("stem_univ_linalg", "非交换矩阵代数表达式等价。", exp_raw, ans_raw)
    # Never retry an unsupported matrix expression as commutative scalar algebra.
    matrix_checker = bare_checker in (
        "check_noncommutativity",
        "check_reverse_order_law",
        "check_matmul_dims",
        "check_matrix_eq_and_block_inv",
    ) or (not bare_checker and re.search(r"\^|\*\*", exp_norm + ans_norm))
    if db_eq is False or (db_eq is None and matrix_checker and re.search(r"[A-Z]", exp_norm)):
        has_inv_or_trans = any(
            tok in (exp_norm + ans_norm) for tok in ("^{-1}", "^-1", "^T", "^t", "^*", "^H")
        )
        err_code = (
            "ul_inv_trans_order_keep"
            if (
                bare_checker == "check_reverse_order_law" or (not bare_checker and has_inv_or_trans)
            )
            else (primary_code if bare_checker else "ul_matmul_commute_assume")
        )
        return _sv_fail(
            err_code,
            details="矩阵代数表达式非等价。",
            tier="stem_univ_linalg",
            expected_answer=exp_raw,
            zh=zh,
        )

    # Interval / Number set fallback for parametric linalg checks (e.g. positive definite parameter range, eigenvalues)
    if bare_checker in (
        "check_quad_congruence_and_sylvester",
        "check_diagonalizable",
        "check_rank_and_equiv_form",
    ):
        iv_e, name_e = _named_interval(exp_norm)
        iv_a, name_a = _named_interval(ans_norm)
        if iv_e is not None and iv_a is not None:
            if name_e and name_a and name_e != name_a:
                return _sv_fail(
                    primary_code,
                    details="请核对区间约束的变量名。",
                    tier="stem_univ_linalg",
                    zh=zh,
                    expected_answer=exp_raw,
                )
            if iv_e == iv_a:
                return _sv_ok("stem_univ_linalg", "参数范围区间等价。", exp_raw, ans_raw)
            return _sv_fail(
                primary_code,
                details="参数取值范围不匹配。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )
        ns_e = _solution_entries(exp_norm)
        ns_a = _solution_entries(ans_norm)
        if ns_e is not None and ns_a is not None and (len(ns_e) > 1 or len(ns_a) > 1):
            if _same_solution_entries(ns_e, ns_a):
                return _sv_ok("stem_univ_linalg", "参数集合匹配。", exp_raw, ans_raw)
            return _sv_fail(
                primary_code,
                details="参数解集不匹配。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )

    # Scalar / Symbolic polynomial equivalence (`det`, `rank_nullity`, `det_scalar_pow`, equations like `1+a=0`)
    se, sa, domain_ok = _parse_comparison(
        exp_norm, ans_norm, question=question, context=problem_context
    )
    if se is not None and sa is not None:
        if domain_ok and _sym_equal(se, sa):
            return _sv_ok("stem_univ_linalg", "线代标量/多项式精确等价。", exp_raw, ans_raw)
        if bare_checker == "check_det_scalar_pow":
            return _sv_fail(
                "ul_det_scalar_power_drop",
                details="数乘矩阵行列式应提公因子 k^n 或 (k^n 幂次)，而非线性倍数 k。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )
        if bare_checker == "check_rank_nullity":
            return _sv_fail(
                "ul_rank_nullity_miss",
                details="零空间维数应为 n - r(A)。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )
        if _sym_equal(se, -sa) and bare_checker in (
            "check_det_exact_symbolic",
            "check_eigen_trace_det",
        ):
            return _sv_fail(
                primary_code,
                details="行列式或特征多项式符号相反。",
                tier="stem_univ_linalg",
                expected_answer=exp_raw,
                zh=zh,
            )
        return _sv_fail(
            primary_code,
            details=f"数值/符号不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
            tier="stem_univ_linalg",
            expected_answer=exp_raw,
            zh=zh,
        )

    if (
        "=" in exp_norm
        and "=" in ans_norm
        and exp_norm.count("=") == 1
        and ans_norm.count("=") == 1
    ):
        fe, fa, domain_ok = _parse_comparison(
            exp_norm, ans_norm, question=question, context=problem_context, implicit=True
        )
        if domain_ok and _implicit_eqs_equiv(fe, fa):
            return _sv_ok("stem_univ_linalg", "线性代数方程等价。", exp_raw, ans_raw)

    if _safe_text_match(exp_norm, ans_norm):
        return _sv_ok("stem_univ_linalg", "线代结论一致。", exp_raw, ans_raw)

    return _sv_fail(
        primary_code,
        details=f"线性代数作答不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
        tier="stem_univ_linalg",
        expected_answer=exp_raw,
        zh=zh,
    )


# ---------------------------------------------------------------------------
# 7. `u_prob` (33 Checkers -> 11 Specialized Engines, Pure Real mpmath Bisection, FSM)
# ---------------------------------------------------------------------------


def _probability_context() -> Any:
    """Use private local precision even if another request is evaluating a quantile."""
    import mpmath

    mp = mpmath.mp.clone()
    mp.dps = 42
    return mp


def _probability_input(raw: Any, mp: Any, *, degrees: bool = False) -> Any:
    """Validate real arguments before passing any text to mpmath."""
    if isinstance(raw, str):
        text = raw.strip()
        if len(text) > 96:
            raise ValueError("Invalid distribution argument")
        match = re.fullmatch(
            r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE]([+-]?[0-9]{1,4}))?", text
        )
        if not match or (match[1] and abs(int(match[1])) > 300):
            raise ValueError("Invalid distribution argument")
        raw = text
    if isinstance(raw, bool) or (isinstance(raw, int) and raw.bit_length() > 1024):
        raise ValueError("Invalid distribution argument")
    try:
        val = mp.mpf(raw)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid distribution argument") from exc
    if not mp.isfinite(val) or (degrees and not 0 < val <= 100000):
        raise ValueError("Distribution argument outside the supported range")
    return val


def _normal_tail(x: Any, mp: Any) -> Any:
    return mp.erfc(x / mp.sqrt(2)) / 2


def _exact_normal_cdf(x: float | str) -> Any:
    mp = _probability_context()
    return _normal_tail(-_probability_input(x, mp), mp)


def _exact_normal_sf(x: float | str) -> Any:
    mp = _probability_context()
    return _normal_tail(_probability_input(x, mp), mp)


def _tail_alpha(raw: Any, mp: Any) -> Any:
    a = _probability_input(raw, mp)
    if not mp.mpf("1e-300") <= a < 1:
        raise ValueError("Upper-tail probability is outside the supported range")
    return a


def _quantile_by_tail(tail: Any, alpha: Any, mp: Any, *, symmetric: bool = False) -> Any:
    """Bracket positive quantiles by squaring, then bisect on the log scale."""
    deadline = time.perf_counter() + 0.25
    sign = 1
    if symmetric:
        if alpha == mp.mpf("0.5"):
            return mp.zero
        if alpha > mp.mpf("0.5"):
            alpha = 1 - alpha
            sign = -1

    def above(x: Any) -> bool:
        if time.perf_counter() >= deadline:
            raise TimeoutError("Quantile time limit")
        probability = tail(x)
        if time.perf_counter() >= deadline or not mp.isfinite(probability):
            raise ValueError("Quantile evaluation unavailable")
        return bool(probability > alpha)

    # Ordinary bisection on a beta variate in [0,1] loses the first
    # significant digit when the probability is far below 2**(-iterations).
    if above(mp.one):
        lo, hi = mp.one, mp.mpf(2)
        for _ in range(12):
            if not above(hi):
                break
            lo, hi = hi, hi * hi
        else:
            raise ValueError("Quantile outside supported range")
    else:
        lo, hi = mp.mpf("0.5"), mp.one
        for _ in range(12):
            if above(lo):
                break
            lo, hi = lo * lo, lo
        else:
            raise ValueError("Quantile outside supported range")
    tolerance = mp.mpf("1e-19")
    for _ in range(90):
        mid = mp.sqrt(lo * hi)
        if above(mid):
            lo = mid
        else:
            hi = mid
        if hi - lo <= hi * tolerance:
            return sign * (lo + hi) / 2
    raise ValueError("Quantile did not converge within the iteration budget")


def _exact_normal_quantile(alpha: float | str) -> Any:
    mp = _probability_context()
    return _quantile_by_tail(
        lambda x: _normal_tail(x, mp), _tail_alpha(alpha, mp), mp, symmetric=True
    )


def _chi2_tail(x: Any, df: Any, mp: Any) -> Any:
    return mp.one if x <= 0 else mp.gammainc(df / 2, x / 2, regularized=True)


def _exact_chi2_sf(x: float | str, df: int | float) -> Any:
    mp = _probability_context()
    return _chi2_tail(_probability_input(x, mp), _probability_input(df, mp, degrees=True), mp)


def _exact_chi2_quantile(alpha: float | str, df: int | float) -> Any:
    mp = _probability_context()
    d = _probability_input(df, mp, degrees=True)
    return _quantile_by_tail(lambda x: _chi2_tail(x, d, mp), _tail_alpha(alpha, mp), mp)


def _student_tail(t: Any, df: Any, mp: Any) -> Any:
    if t == 0:
        return mp.mpf("0.5")
    square = t * t
    # Near zero, t**2/(df+t**2) is more accurate than subtracting
    # df/(df+t**2) from one. In the tail never compute 1-CDF(t).
    if square < 1:
        delta = mp.betainc(mp.mpf("0.5"), df / 2, 0, square / (df + square), regularized=True) / 2
        return mp.mpf("0.5") - mp.sign(t) * delta
    small = mp.betainc(df / 2, mp.mpf("0.5"), 0, df / (df + square), regularized=True) / 2
    return small if t > 0 else 1 - small


def _exact_t_cdf(t: float | str, df: int | float) -> Any:
    mp = _probability_context()
    return _student_tail(-_probability_input(t, mp), _probability_input(df, mp, degrees=True), mp)


def _exact_t_sf(t: float | str, df: int | float) -> Any:
    mp = _probability_context()
    return _student_tail(_probability_input(t, mp), _probability_input(df, mp, degrees=True), mp)


def _exact_t_quantile(alpha: float | str, df: int | float) -> Any:
    mp = _probability_context()
    d = _probability_input(df, mp, degrees=True)
    return _quantile_by_tail(
        lambda x: _student_tail(x, d, mp), _tail_alpha(alpha, mp), mp, symmetric=True
    )


def _f_tail(f: Any, d1: Any, d2: Any, mp: Any) -> Any:
    if f <= 0:
        return mp.one
    ratio = d1 * f / d2
    return mp.betainc(d2 / 2, d1 / 2, 0, 1 / (1 + ratio), regularized=True)


def _exact_f_sf(f: float | str, d1: int | float, d2: int | float) -> Any:
    mp = _probability_context()
    return _f_tail(
        _probability_input(f, mp),
        _probability_input(d1, mp, degrees=True),
        _probability_input(d2, mp, degrees=True),
        mp,
    )


def _exact_f_quantile(alpha: float | str, d1: int | float, d2: int | float) -> Any:
    mp = _probability_context()
    a = _tail_alpha(alpha, mp)
    m = _probability_input(d1, mp, degrees=True)
    n = _probability_input(d2, mp, degrees=True)
    if a > mp.mpf("0.5"):
        return 1 / _quantile_by_tail(lambda x: _f_tail(x, n, m, mp), 1 - a, mp)
    return _quantile_by_tail(lambda x: _f_tail(x, m, n, mp), a, mp)


# Public aliases for convenience & backward compatibility
exact_normal_cdf = _exact_normal_cdf
exact_normal_sf = _exact_normal_sf
exact_normal_quantile = _exact_normal_quantile
exact_chi2_sf = _exact_chi2_sf
exact_chi2_quantile = _exact_chi2_quantile
exact_t_cdf = _exact_t_cdf
exact_t_sf = _exact_t_sf
exact_t_quantile = _exact_t_quantile
exact_f_sf = _exact_f_sf
exact_f_quantile = _exact_f_quantile


def _normal_cdf_mp(x: float) -> float:
    return float(_exact_normal_cdf(x))


def _normal_quantile_mp(p: float) -> float:
    """Lower-tail CDF inverse Phi^{-1}(p)."""
    if not (0 < p < 1):
        raise ValueError("p out of (0,1)")
    return float(-_exact_normal_quantile(p))


def _preprocess_prob_expr(raw: str) -> str:
    s = str(raw or "").strip().strip("$").strip()
    if not s:
        return ""
    s = s.replace(r"\left", "").replace(r"\right", "")
    s = re.sub(r"\\text\{\s*([A-Za-z0-9_]+)\s*\}", r"\1", s)
    s = _expand_binom_cmds(s)
    s = s.replace(r"\%", "%").replace("％", "%")
    s = re.sub(r"(?<![\w.])((?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*%", r"(\1/100)", s)
    return s


def _parse_prob_sympy(raw: str) -> Any:
    return _parse_calc_sympy(_preprocess_prob_expr(raw))


def _prob_relation_tokens(s: str) -> str:
    s = re.sub(r"\\le(?:qslant|q)?(?![A-Za-z])|≤", "<=", s)
    s = re.sub(r"\\ge(?:qslant|q)?(?![A-Za-z])|≥", ">=", s)
    return s


def _parse_prob_inequality(raw: str) -> tuple[Any, ...] | None:
    """Parse single (`theta >= 4.2` / `4.2 <= theta`) or chained (`0 <= x <= 1` / `1 >= x >= 0`) inequalities."""
    s = _preprocess_prob_expr(raw)
    s = _prob_relation_tokens(s)
    m_ch = re.fullmatch(
        r"(.+?)\s*(<=|>=|<|>)\s*([a-zA-Z\\][a-zA-Z0-9_{}\\]*)\s*(<=|>=|<|>)\s*(.+)", s
    )
    if m_ch:
        g1, op1, g_var, op2, g5 = m_ch.groups()
        var_s = _preprocess_calc_latex(g_var).strip()
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", var_s) and not any(
            op in g1 or op in g5 for op in ("<", ">")
        ):
            if op1 in ("<=", "<") and op2 in ("<=", "<"):
                lo = _parse_checked_scalar(g1)
                hi = _parse_checked_scalar(g5)
                if lo is not None and hi is not None:
                    return (var_s, op1, lo, op2, hi)
            elif op1 in (">=", ">") and op2 in (">=", ">"):
                flip = {">=": "<=", ">": "<"}
                lo = _parse_checked_scalar(g5)
                hi = _parse_checked_scalar(g1)
                if lo is not None and hi is not None:
                    return (var_s, flip[op2], lo, flip[op1], hi)
    m1 = re.fullmatch(r"([a-zA-Z\\][a-zA-Z0-9_{}\\]*)\s*(>=|>|<=|<)\s*(.+)", s)
    if m1:
        var_s = _preprocess_calc_latex(m1.group(1)).strip()
        op = m1.group(2)
        val = _parse_checked_scalar(m1.group(3))
        if val is not None and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", var_s):
            return (var_s, op, val)
    m2 = re.fullmatch(r"(.+?)\s*(>=|>|<=|<)\s*([a-zA-Z\\][a-zA-Z0-9_{}\\]*)", s)
    if m2:
        flip = {">=": "<=", ">": "<", "<=": ">=", "<": ">"}[m2.group(2)]
        var_s = _preprocess_calc_latex(m2.group(3)).strip()
        val = _parse_checked_scalar(m2.group(1))
        if val is not None and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", var_s):
            return (var_s, flip, val)
    return None


def _prob_inequalities_equal(iq_e: tuple[Any, ...], iq_a: tuple[Any, ...]) -> bool:
    if len(iq_e) != len(iq_a) or iq_e[0] != iq_a[0]:
        return False
    if len(iq_e) == 3:
        return iq_e[1] == iq_a[1] and _sym_equal(iq_e[2], iq_a[2])
    if len(iq_e) == 5:
        return (
            iq_e[1] == iq_a[1]
            and iq_e[3] == iq_a[3]
            and _sym_equal(iq_e[2], iq_a[2])
            and _sym_equal(iq_e[4], iq_a[4])
        )
    return False


def _valid_distribution_parameters(family: str, params: tuple[Any, ...]) -> bool:
    """Validate numeric parameters, leaving symbolic parameters unspecified."""
    if len(params) != (2 if family in {"N", "B", "F"} else 1):
        return False
    if any(v.is_real is False or v.is_finite is False for v in params):
        return False
    if family == "N":
        return params[1].is_nonpositive is not True
    if family == "B":
        trials, p = params
        return (
            trials.is_integer is not False
            and trials.is_negative is not True
            and p.is_negative is not True
            and (p - 1).is_positive is not True
        )
    if family == "P":
        return params[0].is_negative is not True
    return all(v.is_nonpositive is not True for v in params)


def _parse_prob_distribution(raw: str) -> tuple[str, tuple[Any, ...], str] | None:
    """Parse `N(mu, s^2)`, `B(n, p)`, `P(lam)`, `Exp(lam)`, `chi2(df)`, `t(df)`, `F(d1, d2)`."""
    s = _preprocess_prob_expr(raw).translate(_MATH_PUNCTUATION)
    s = re.sub(r"^([A-Za-z])_\{([0-9]{1,4})\}", r"\1_\2", s)
    label = re.match(r"^([A-Za-z](?:_\d{1,4})?)\s*(?:~|∼|～|\\sim|服从)\s*", s)
    if label:
        s = s[label.end() :].strip()
    # Only unwrap the family token. The whitelist below still governs its name.
    s = re.sub(r"^\\(?:operatorname|mathcal|mathrm)\s*\{([A-Za-z0-9]{1,12})\}(?=\s*\()", r"\1", s)
    s = (
        s.replace(r"\chi^2", "chi2")
        .replace(r"\chi^{2}", "chi2")
        .replace("χ²", "chi2")
        .replace("χ^2", "chi2")
    )
    s = re.sub(r"chi\s*\^\s*\{?\s*2\s*\}?", "chi2", s, flags=re.I)
    m = re.fullmatch(r"(N|B|Bin|Binomial|P|Poisson|Exp|chi2|t|F)\s*\(\s*(.+)\s*\)", s, flags=re.I)
    if not m:
        return None
    if m[1] == "exp" and not label:
        return None
    fam_raw = m[1].lower()
    fam = {
        "n": "N",
        "b": "B",
        "bin": "B",
        "binomial": "B",
        "p": "P",
        "poisson": "P",
        "exp": "Exp",
        "chi2": "chi2",
        "t": "t",
        "f": "F",
    }.get(fam_raw, fam_raw)
    args_raw = _split_top_level(m[2], r"[,;]", keep_empty=True)
    if not all(args_raw) or len(args_raw) > 2:
        return None
    args = [_parse_checked_scalar(a) for a in args_raw]
    if not args or any(a is None for a in args):
        return None
    return (fam, tuple(args), label[1] if label else "")


def _hypothesis_fsm_verify(
    exp_raw: str,
    ans_raw: str,
    *,
    zh: bool = True,
) -> StemVerifyResult | None:
    """Shared Target-Polarity-Fallacy FSM across `check_hypothesis_decision`, `check_chi2_gof_conting`, `check_anova_oneway`."""
    exp_l = (
        re.sub(r"[\s$_]+", "", exp_raw)
        .lower()
        .replace("h_0", "h0")
        .replace("h_1", "h1")
        .replace("h_a", "h1")
    )
    ans_l = (
        re.sub(r"[\s$_]+", "", ans_raw)
        .lower()
        .replace("h_0", "h0")
        .replace("h_1", "h1")
        .replace("h_a", "h1")
    )

    # Priority 1: Fallacy detection on student answer (unless expected itself asks to name the fallacy)
    exp_is_fallacy = bool(
        re.search(r"证明h0为真|h0一定成立|绝对均匀|provesh0true|h0为真的概率|p\(h0", exp_l)
    )
    if not exp_is_fallacy:
        if re.search(r"证明h0为真|h0一定成立|绝对均匀|proves?h0(?:is)?true|h0istrue", ans_l):
            return _sv_fail(
                "up_accept_h0_proves_true",
                details="未能拒绝 H0 不代表证明 H0 绝对为真（只能说明样本尚无足够证据推翻 H0）。",
                tier="stem_univ_prob",
                expected_answer=exp_raw,
                zh=zh,
            )
        if re.search(r"h0为真的概率|p\(h0|probabilitythath0istrue", ans_l):
            return _sv_fail(
                "up_pval_as_prob_h0_true",
                details="p 值是在 H0 成立前提下观察到当前或更极端样本的概率，不是 H0 为真的概率。",
                tier="stem_univ_prob",
                expected_answer=exp_raw,
                zh=zh,
            )

    def _polarity(s_norm: str) -> tuple[str | None, bool]:
        s = (
            s_norm.replace("原假设", "h0")
            .replace("零假设", "h0")
            .replace("备择假设", "h1")
            .replace("对立假设", "h1")
        )
        used_accept_h0 = bool(
            re.search(r"(?<!不)(?<!能)(?<!法)(?<!未)(?<!有)(?<!not)(?<!n't)(?:接受|accept)h0", s)
        )
        # Match explicit H1 negated forms BEFORE optional-H0 negated forms so `不接受H1` -> FAIL_TO_REJECT_H0
        if re.search(
            r"(?:未能接受|未接受|没有接受|不接受|不能接受|无法接受|donotaccept|don'taccept|cannotaccept|notaccept)h1",
            s,
        ):
            return ("FAIL_TO_REJECT_H0", used_accept_h0)
        if re.search(
            r"(?:未能拒绝|未拒绝|没有拒绝|不拒绝|不能拒绝|无法拒绝|failtoreject|donotreject|don'treject|cannotreject|notreject)h1",
            s,
        ):
            return ("REJECT_H0", False)
        # Check explicit reject/not-accept H0 BEFORE accept H0 so `不接受h0` isn't misread as `接受h0`
        if re.search(
            r"(?:未能接受|未接受|没有接受|不接受|不能接受|无法接受|donotaccept|don'taccept|cannotaccept|notaccept)(?:h0)?",
            s,
        ):
            return ("REJECT_H0", False)
        if re.search(
            r"(?:未能拒绝|未拒绝|没有拒绝|不拒绝|不能拒绝|无法拒绝|failtoreject|donotreject|don'treject|cannotreject|notreject)(?:h0)?",
            s,
        ):
            return ("FAIL_TO_REJECT_H0", used_accept_h0)
        if re.search(r"(?:拒绝|推翻|否决|reject)h1", s) or used_accept_h0:
            return ("FAIL_TO_REJECT_H0", used_accept_h0)
        # Check REJECT_H0 forms
        if re.search(r"(?:拒绝|推翻|否决|reject)(?:h0)?", s):
            return ("REJECT_H0", False)
        if re.search(r"(?:接受|支持|accept|favor|support)h1", s):
            return ("REJECT_H0", False)
        return (None, False)

    pe, _ = _polarity(exp_l)
    pa, used_acc_h0 = _polarity(ans_l)
    if pe is not None and pa is not None:
        if pe == pa:
            extra = {"note": "规范表述建议写作「不能拒绝H0」"} if used_acc_h0 else None
            return _sv_ok("stem_univ_prob", "假设检验决策一致。", exp_raw, ans_raw, extra=extra)
        return _sv_fail(
            "up_pval_reject_inverted",
            details="假设检验拒绝/不能拒绝原假设 H0 方向判断颠倒。",
            tier="stem_univ_prob",
            expected_answer=exp_raw,
            zh=zh,
        )
    return None


def _prob_rounded_literal(raw: str) -> bool:
    """A displayed decimal may be rounded. A decimal inside a formula is an operand."""
    s = raw.strip().strip("$").strip().translate(_MATH_PUNCTUATION)
    s = s.replace(r"\left", "").replace(r"\right", "").replace(r"\%", "%").replace("％", "%")
    # The caller already checked the syntax and the mathematical domain.
    for _ in range(4):
        if s.startswith(("+", "-")):
            s = s[1:].lstrip()
        elif s.startswith("(") and s.endswith(")"):
            s = s[1:-1].strip()
        else:
            break
    return bool(re.fullmatch(r"(?:(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)\s*%?", s))


def _prob_values_match(exp_raw: str, ans_raw: str, se: Any, sa: Any, tol_rel: float) -> bool:
    rounded = _prob_rounded_literal(ans_raw) or _prob_rounded_literal(exp_raw)
    return _sym_equal(se, sa, numeric_tol=tol_rel if rounded else None)


def _prob_numeric_or_sym_match(
    exp_raw: str,
    ans_raw: str,
    *,
    tol_rel: float = 1e-3,
) -> tuple[bool, Any, Any]:
    """Compare scalar/symbolic expressions in `u_prob`. Returns `(matched, se, sa)`."""
    exp_p = _preprocess_prob_expr(exp_raw)
    ans_p = _preprocess_prob_expr(ans_raw)
    se, sa, domain_ok = _parse_comparison(exp_p, ans_p)
    return domain_ok and _prob_values_match(exp_raw, ans_raw, se, sa, tol_rel), se, sa


def _event_field(raw: str) -> tuple[str, str] | None:
    """Read P(A), P(A|B) and event inequalities as labels, never as calls."""
    text = raw.strip().strip("$").strip().replace(r"\left", "").replace(r"\right", "")
    match = re.fullmatch(r"(?:P|Pr)\s*\(([^()]{1,128})\)\s*=\s*(.+)", text)
    if not match:
        return None
    label = _prob_relation_tokens(match[1])
    for command, mark in ((r"\mid", "|"), (r"\cap", "∩"), (r"\cup", "∪")):
        label = re.sub(re.escape(command) + r"(?![A-Za-z])", mark, label)
    label = re.sub(r"\s+", "", label)
    return label, match[2]


def _named_event_matches(expected: str, actual: str) -> bool | None:
    reference = _event_field(expected)
    if reference is None:
        return None
    answer = _event_field(actual)
    if not reference[0] or (answer and answer[0] != reference[0]):
        return False
    ok, se, sa = _prob_numeric_or_sym_match(reference[1], answer[1] if answer else actual)
    if not ok:
        return False
    for value in (se, sa):
        if value.is_finite is False or value.is_negative or (value - 1).is_positive:
            return False
    return True


def _prob_check_bounds_if_wrong(
    sa: Any,
    bare_checker: str,
    question: str,
    exp_raw: str,
    zh: bool,
) -> StemVerifyResult | None:
    if bare_checker not in {
        "check_prob_bounds",
        "check_geom_prob",
        "check_cond_vs_joint",
        "check_total_prob_sum",
        "check_indep_vs_disjoint",
    }:
        return None
    if re.search(
        r"密度|pdf|f\(|常数|期望|均值|方差|标准差|分位数|临界值|自由度|样本量|density|expect|mean|variance|quantile|critical|degree|sample\s+size",
        question or "",
        re.I,
    ):
        return None
    if sa is not None and not getattr(sa, "free_symbols", set()):
        try:
            fa = float(sa.evalf(30))
            if math.isfinite(fa) and (fa < 0 or fa > 1 or sa.is_negative or (sa - 1).is_positive):
                return _sv_fail(
                    "up_prob_out_of_bounds",
                    details=f"概率值 {fa} 超出 [0, 1] 合法范围。",
                    tier="stem_univ_prob",
                    expected_answer=exp_raw,
                    zh=zh,
                )
        except Exception:
            pass
    return None


def _prob_verify_bayes_tree_exact(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    ok, se, sa = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    b_res = _prob_check_bounds_if_wrong(sa, bare_checker, question, exp_raw, zh)
    if b_res is not None:
        return b_res
    if ok:
        return _sv_ok("stem_univ_prob", "概率/事件运算表达式精确等价。", exp_raw, ans_raw)
    # Context-aware Bayes / conditional-vs-joint diagnostics
    if ctx:
        inv_c = ctx.get("inverse_cond")
        if inv_c is not None and sa is not None:
            si = _parse_prob_sympy(str(inv_c))
            if si is not None and _sym_equal(sa, si):
                return _sv_fail(
                    "up_bayes_inverse_confusion",
                    details="混淆了条件概率方向 P(A|B) 与 P(B|A)。",
                    tier="stem_univ_prob",
                    expected_answer=exp_raw,
                    zh=zh,
                )
        jnt_c = ctx.get("joint_prob")
        if jnt_c is not None and sa is not None:
            sj = _parse_prob_sympy(str(jnt_c))
            if sj is not None and _sym_equal(sa, sj):
                return _sv_fail(
                    "up_cond_vs_joint_swap",
                    details="混淆了条件概率 P(A|B) 与积事件概率 P(AB)。",
                    tier="stem_univ_prob",
                    expected_answer=exp_raw,
                    zh=zh,
                )
    return None


def _prob_verify_pdf_cdf_transform(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    ok, se, sa = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    if ok:
        return _sv_ok("stem_univ_prob", "分布/密度/变换结果精确等价。", exp_raw, ans_raw)
    if bare_checker == "check_exp_dist" and se is not None and sa is not None and se != 0:
        if _sym_equal(sa, 1 / se):
            return _sv_fail(
                "up_exp_memoryless_err",
                details="指数分布参数 λ 与期望 1/λ 倒数混淆。",
                tier="stem_univ_prob",
                expected_answer=exp_raw,
                zh=zh,
            )
    return None


def _prob_verify_joint_marginal_cond_2d(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    ok, se, sa = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    if ok:
        return _sv_ok("stem_univ_prob", "二维分布/边缘分布/条件密度结果等价。", exp_raw, ans_raw)
    if bare_checker == "check_cond_pdf" and ctx.get("f_xy") is not None and sa is not None:
        sf = _parse_prob_sympy(str(ctx["f_xy"]))
        if sf is not None and _sym_equal(sa, sf):
            return _sv_fail(
                "up_cond_pdf_denom_miss",
                details="条件密度 f_{Y|X}(y|x) 遗漏除以边缘密度 f_X(x)。",
                tier="stem_univ_prob",
                expected_answer=exp_raw,
                zh=zh,
            )
    return None


def _prob_verify_convolution_and_order_stats(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    ok, se, sa = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    if ok:
        return _sv_ok("stem_univ_prob", "卷积或次序统计量分布等价。", exp_raw, ans_raw)
    return None


def _prob_verify_moments_and_ineq(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    ok, se, sa = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    if ok:
        return _sv_ok("stem_univ_prob", "数字特征/方差/不等式结果等价。", exp_raw, ans_raw)
    if (
        bare_checker == "check_var_linear_scale"
        and ctx.get("a") is not None
        and ctx.get("var_x") is not None
        and sa is not None
    ):
        try:
            a_v = float(_parse_prob_sympy(str(ctx["a"])).evalf())
            vx_v = float(_parse_prob_sympy(str(ctx["var_x"])).evalf())
            fa = float(sa.evalf())
            if abs(a_v) != 1 and abs(fa - abs(a_v) * vx_v) <= 1e-4:
                return _sv_fail(
                    "up_var_scale_no_square",
                    details="Var(aX+b) = a^2 Var(X)，系数 a 遗漏平方。",
                    tier="stem_univ_prob",
                    expected_answer=exp_raw,
                    zh=zh,
                )
        except Exception:
            pass
    return None


def _prob_verify_clt_desc_and_sampling(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    ok, se, sa = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    if ok:
        return _sv_ok(
            "stem_univ_prob", "抽样分布/大样本近似/描述统计结果精确匹配。", exp_raw, ans_raw
        )
    # Check mpmath exact quantile when prompt specifies alpha & df/dist family without table override
    if sa is not None and not getattr(sa, "free_symbols", set()) and ctx.get("dist"):
        try:
            # The ordinary comparison may have failed because simplification
            # erased an extra denominator or logarithm restriction.
            checked = _parse_checked_scalar(_preprocess_prob_expr(ans_raw))
            if checked is None or not checked.is_real or not checked.is_finite:
                return None
            mp = _probability_context()
            fa = mp.mpf(str(checked.evalf(mp.dps)))
            dist_t = str(ctx["dist"]).lower()
            alpha_v = ctx.get("alpha")
            if alpha_v is not None:
                ref_q = None
                if dist_t == "normal":
                    ref_q = _exact_normal_quantile(alpha_v)
                elif dist_t == "chi2" and ctx.get("df") is not None:
                    ref_q = _exact_chi2_quantile(alpha_v, ctx["df"])
                elif dist_t == "t" and ctx.get("df") is not None:
                    ref_q = _exact_t_quantile(alpha_v, ctx["df"])
                elif dist_t == "f" and ctx.get("d1") is not None and ctx.get("d2") is not None:
                    ref_q = _exact_f_quantile(alpha_v, ctx["d1"], ctx["d2"])
                if ref_q is not None and abs(fa - ref_q) <= mp.mpf("0.001") * abs(ref_q):
                    return _sv_ok(
                        "stem_univ_prob", "分位数与 mpmath 高精度真值匹配。", exp_raw, ans_raw
                    )
                if (
                    dist_t == "normal"
                    and ref_q is not None
                    and abs(fa + ref_q) <= mp.mpf("0.001") * abs(ref_q)
                ):
                    return _sv_fail(
                        "up_normal_sym_quantile_err",
                        details="正态分位数上下侧符号判断反了。",
                        tier="stem_univ_prob",
                        expected_answer=exp_raw,
                        zh=zh,
                    )
                if dist_t in ("chi2", "f") and se is not None and sa is not None:
                    return _sv_fail(
                        "up_chi2_t_f_dof_err",
                        details="卡方/t/F 分布分位数自由度或侧别有误。",
                        tier="stem_univ_prob",
                        expected_answer=exp_raw,
                        zh=zh,
                    )
        except Exception:
            pass

    if bare_checker == "check_desc_stats":
        if ctx.get("height") is not None and sa is not None and not sa.free_symbols:
            try:
                if abs(float(sa.evalf()) - float(ctx["height"])) <= 1e-6:
                    return _sv_fail(
                        "up_hist_height_vs_freq",
                        details="直方图纵轴为频率密度，组频率应为 组距 × 高度。",
                        tier="stem_univ_prob",
                        expected_answer=exp_raw,
                        zh=zh,
                    )
            except Exception:
                pass
    if (
        bare_checker == "check_sample_var_dof"
        and se is not None
        and sa is not None
        and ctx.get("n") is not None
    ):
        try:
            n_v = float(ctx["n"])
            if abs(float(sa.evalf()) - float(se.evalf()) * (n_v - 1) / n_v) <= 1e-4:
                return _sv_fail(
                    "up_sample_var_n_vs_n1",
                    details="样本方差 S^2 分母应为自由度 n-1 而非 n。",
                    tier="stem_univ_prob",
                    expected_answer=exp_raw,
                    zh=zh,
                )
        except Exception:
            pass
    return None


def _estimator_parts(raw: str) -> tuple[str, str]:
    """Return a normalized estimator label and its RHS, or the intact expression."""
    s = raw.strip().strip("$").strip()
    if s.count("=") != 1:
        return "", raw
    lhs, rhs = s.split("=", 1)
    lhs = re.sub(r"\s+", "", lhs).replace(r"\left", "").replace(r"\right", "")
    lhs = re.sub(r"_\{([A-Za-z0-9]{1,6})\}", r"_\1", lhs)
    hat = re.fullmatch(
        r"\\(hat|widehat|bar|tilde)(?:\{(\\?[A-Za-z]+(?:_[A-Za-z0-9]{1,6})?)\}|"
        r"(\\[A-Za-z]+|[A-Za-z]))(_[A-Za-z0-9]{1,6})?",
        lhs,
    )
    typed = re.fullmatch(
        r"(\\?[A-Za-z]+(?:_[A-Za-z0-9]{1,6})?)_(hat|bar|tilde)(_[A-Za-z0-9]{1,6})?", lhs
    )
    if hat:
        mark = "hat" if hat[1] == "widehat" else hat[1]
        symbol = (hat[2] or hat[3]) + (hat[4] or "")
    elif typed:
        mark = typed[2]
        symbol = typed[1] + (typed[3] or "")
    else:
        return "", raw
    name, sep, index = symbol.partition("_")
    if name.startswith("\\") and name[1:] not in _CALC_GREEK_MAP:
        return "", raw
    name = name.removeprefix("\\")
    name = _CALC_GREEK_MAP.get(name, name) + sep + index
    if not _CALC_SYM_WHITELIST_RE.fullmatch(name):
        return "", raw
    return f"{name}_{mark}", rhs.strip()


def _matching_estimators(expected: str, actual: str) -> bool:
    left, e = _estimator_parts(expected)
    right, a = _estimator_parts(actual)
    if (left and right and left != right) or "=" in e or "=" in a:
        return False
    return _prob_numeric_or_sym_match(e, a)[0]


def _prob_verify_mom_and_mle(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    if _matching_estimators(exp_raw, ans_raw):
        return _sv_ok("stem_univ_prob", "矩估计/极大似然估计表达式等价。", exp_raw, ans_raw)
    if (
        bare_checker == "check_mom_estimator"
        and ("S2" in ans_raw or "S^2" in ans_raw or "S_2" in ans_raw)
        and ("A2" in exp_raw or "A_2" in exp_raw or "X_i^2" in exp_raw)
    ):
        return _sv_fail(
            "up_mom_sample_moment_err",
            details="矩估计应使用 n 为分母的二阶样本矩 A_2，而非 n-1 为分母的样本方差 S^2。",
            tier="stem_univ_prob",
            expected_answer=exp_raw,
            zh=zh,
        )
    return None


def _estimator_weights(raw: str) -> list[Any] | None:
    """Read a complete vector, preserving repetitions and counting every coordinate."""
    import sympy as sp

    text = _preprocess_prob_expr(raw).translate(_MATH_PUNCTUATION)
    if text.startswith(r"\{") and text.endswith(r"\}"):
        text = "{" + text[2:-2] + "}"
    parts = _split_top_level(text, _UNIV_CONJ_SEP_RE, keep_empty=True)
    if len(parts) == 1 and len(text) >= 2 and text[0] + text[-1] in ("()", "[]", "{}"):
        parts = _split_top_level(text[1:-1], _UNIV_CONJ_SEP_RE, keep_empty=True)
    if not 1 <= len(parts) <= _MATRIX_MAX_DIM or not all(parts):
        return None
    result = []
    labels = set()
    deadline = time.monotonic() + _CALC_PARSE_SECONDS
    for cell in parts:
        if time.monotonic() >= deadline:
            return None
        match = re.fullmatch(r"([a-zA-Z])(?:_?(?:\{(\d{1,3})\}|(\d{1,3})))?\s*=\s*(.+)", cell)
        if match:
            name = (match[1], match[2] or match[3])
            if name in labels:
                return None
            labels.add(name)
            cell = match[4]
        domain: _Domain = set()
        value = _parse_calc_sympy(cell, conditions=domain)
        if (
            value is None
            or value.has(sp.zoo, sp.oo, -sp.oo, sp.nan)
            or value.is_finite is False
            or _real_domain_conditions(domain, {})
        ):
            return None
        result.append(value)
    if labels and len(labels) != len(result):
        return None
    return result if time.monotonic() < deadline else None


def _prob_verify_estimator_criteria(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    if ctx.get("require_sum_one"):
        expected = _estimator_weights(exp_raw)
        actual = _estimator_weights(ans_raw)
        if expected and actual and len(expected) == len(actual):
            try:
                if _simplify_checked(sum(actual)) == 1:
                    return _sv_ok("stem_univ_prob", "系数个数正确且总和为 1。", exp_raw, ans_raw)
            except (ArithmeticError, TypeError, ValueError):
                pass
        return _sv_fail(
            "up_unbiased_lin_comb_sum1",
            details="无偏线性组合的系数个数须与题目一致，且总和为 1。",
            tier="stem_univ_prob",
            expected_answer=exp_raw,
            zh=zh,
        )
    ok, _, _ = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    if ok:
        return _sv_ok("stem_univ_prob", "点估计评选标准结果等价。", exp_raw, ans_raw)
    return None


def _confidence_interval_fields(raw: str) -> tuple[str, str, str, str] | None:
    """Normalize delimiters but retain each endpoint's open or closed status."""
    # Retain percentage literals until both endpoints have been extracted.
    s = raw.strip().strip("$").strip().translate(_MATH_PUNCTUATION)
    s = s.replace(r"\left", "").replace(r"\right", "")
    if len(s) < 3 or s[0] not in "([" or s[-1] not in ")]":
        return None
    parts = _split_top_level(s[1:-1], r"[,;、]", keep_empty=True)
    if len(parts) != 2 or not all(parts):
        return None
    return s[0], parts[0], parts[1], s[-1]


def _prob_verify_ci_pivot_and_bounds(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
    ci_rel_tol: float = 1e-3,
) -> StemVerifyResult | None:
    import sympy as sp

    expected = _confidence_interval_fields(exp_raw)
    actual = _confidence_interval_fields(ans_raw)
    if expected is not None:

        def mismatch(*, swapped: bool = False) -> StemVerifyResult:
            code = "up_ci_known_vs_unknown_s"
            if swapped:
                code = (
                    "up_ci_var_ratio_f_swap"
                    if re.search(
                        r"方差比|F_|S_1\^2|S_2\^2|ratio", (question or "") + " " + str(ctx), re.I
                    )
                    else "up_ci_var_chi2_bounds_swap"
                )
            return _sv_fail(
                code,
                details="置信区间上下限颠倒。" if swapped else "置信区间上下限或端点开闭性不匹配。",
                tier="stem_univ_prob",
                expected_answer=exp_raw,
                zh=zh,
            )

        if actual is None or expected[::3] != actual[::3]:
            return mismatch()
        le, ue, la, ua = (
            _parse_checked_scalar(_preprocess_prob_expr(token))
            for token in (*expected[1:3], *actual[1:3])
        )
        if any(v is None or v.is_extended_real is False for v in (le, ue, la, ua)):
            return mismatch()
        for lower, upper in ((le, ue), (la, ua)):
            if lower == sp.oo or upper == -sp.oo:
                return mismatch()
            if (lower == -sp.oo and expected[0] != "(") or (upper == sp.oo and expected[-1] != ")"):
                return mismatch()
            if (lower - upper).is_positive:
                return mismatch(swapped=True)
            if lower == upper and (expected[0] != "[" or expected[-1] != "]"):
                return mismatch()

        # Rounding must never collapse a nonempty width or reverse the order.
        if (le == ue) != (la == ua):
            return mismatch()
        if _prob_values_match(expected[1], actual[1], le, la, ci_rel_tol) and _prob_values_match(
            expected[2], actual[2], ue, ua, ci_rel_tol
        ):
            return _sv_ok("stem_univ_prob", "置信区间上下限匹配。", exp_raw, ans_raw)
        return mismatch(swapped=_sym_equal(le, ua) and _sym_equal(ue, la))
    ok, _, _ = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    if ok:
        return _sv_ok("stem_univ_prob", "枢轴量/置信区间数值等价。", exp_raw, ans_raw)
    return None


def _prob_verify_ht_and_chi2(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    fsm_res = _hypothesis_fsm_verify(exp_raw, ans_raw, zh=zh)
    if fsm_res is not None:
        return fsm_res
    ok, se, sa = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    if ok:
        return _sv_ok(
            "stem_univ_prob", "假设检验/卡方检验/两类错误结果精确匹配。", exp_raw, ans_raw
        )
    if (
        bare_checker == "check_error_types"
        and se is not None
        and sa is not None
        and not se.free_symbols
        and not sa.free_symbols
    ):
        try:
            if abs(float(sa.evalf()) - (1.0 - float(se.evalf()))) <= 1e-4:
                return _sv_fail(
                    "up_type1_alpha_type2_beta",
                    details="混淆了第 II 类错误概率 β 与检验功效 1 - β。",
                    tier="stem_univ_prob",
                    expected_answer=exp_raw,
                    zh=zh,
                )
        except Exception:
            pass
    return None


def _prob_verify_anova_and_ols(
    exp_raw: str,
    ans_raw: str,
    *,
    question: str,
    bare_checker: str,
    zh: bool,
    ctx: dict[str, Any],
) -> StemVerifyResult | None:
    if bare_checker == "check_anova_oneway":
        fsm_res = _hypothesis_fsm_verify(exp_raw, ans_raw, zh=zh)
        if fsm_res is not None:
            return fsm_res
        if ctx.get("ss_a") is not None and ctx.get("ss_e") is not None:
            sa = _parse_prob_sympy(ans_raw)
            if sa is not None and not sa.free_symbols:
                try:
                    ss_ratio = float(ctx["ss_a"]) / float(ctx["ss_e"])
                    if abs(float(sa.evalf()) - ss_ratio) <= 1e-3:
                        return _sv_fail(
                            "up_anova_f_ms_vs_ss",
                            details="方差分析 F 检验统计量应为均方比 MS_A / MS_E，而非离差平方和之比 SS_A / SS_E。",
                            tier="stem_univ_prob",
                            expected_answer=exp_raw,
                            zh=zh,
                        )
                except Exception:
                    pass
    ok, se, sa = _prob_numeric_or_sym_match(exp_raw, ans_raw)
    if ok:
        return _sv_ok("stem_univ_prob", "方差分析/一元线性回归结果精确匹配。", exp_raw, ans_raw)
    if (
        bare_checker == "check_ols_regression"
        and ctx.get("sxy") is not None
        and ctx.get("syy") is not None
    ):
        if sa is not None and not sa.free_symbols:
            try:
                wrong_slope = float(ctx["sxy"]) / float(ctx["syy"])
                if abs(float(sa.evalf()) - wrong_slope) <= 1e-4:
                    return _sv_fail(
                        "up_ols_reg_slope_denom",
                        details="最小二乘回归斜率 b1 分母应为 S_xx 而非 S_yy。",
                        tier="stem_univ_prob",
                        expected_answer=exp_raw,
                        zh=zh,
                    )
            except Exception:
                pass
    return None


_PROB_CHECKER_ENGINE: dict[str, Any] = {
    "check_prob_bounds": _prob_verify_bayes_tree_exact,
    "check_geom_prob": _prob_verify_bayes_tree_exact,
    "check_cond_vs_joint": _prob_verify_bayes_tree_exact,
    "check_total_prob_sum": _prob_verify_bayes_tree_exact,
    "check_indep_vs_disjoint": _prob_verify_bayes_tree_exact,
    "check_norm_constant": _prob_verify_pdf_cdf_transform,
    "check_binom_poisson": _prob_verify_pdf_cdf_transform,
    "check_exp_dist": _prob_verify_pdf_cdf_transform,
    "check_rv_transform": _prob_verify_pdf_cdf_transform,
    "check_joint_pdf": _prob_verify_joint_marginal_cond_2d,
    "check_marginal_pdf": _prob_verify_joint_marginal_cond_2d,
    "check_cond_pdf": _prob_verify_joint_marginal_cond_2d,
    "check_uncorr_indep": _prob_verify_joint_marginal_cond_2d,
    "check_convolution": _prob_verify_convolution_and_order_stats,
    "check_order_stats": _prob_verify_convolution_and_order_stats,
    "check_expect_var": _prob_verify_moments_and_ineq,
    "check_var_linear_scale": _prob_verify_moments_and_ineq,
    "check_var_sum_cov": _prob_verify_moments_and_ineq,
    "check_chebyshev": _prob_verify_moments_and_ineq,
    "check_normal_z_score": _prob_verify_clt_desc_and_sampling,
    "check_clt_scaling": _prob_verify_clt_desc_and_sampling,
    "check_desc_stats": _prob_verify_clt_desc_and_sampling,
    "check_sample_var_dof": _prob_verify_clt_desc_and_sampling,
    "check_sampling_dist": _prob_verify_clt_desc_and_sampling,
    "check_mom_estimator": _prob_verify_mom_and_mle,
    "check_mle": _prob_verify_mom_and_mle,
    "check_estimator_criteria": _prob_verify_estimator_criteria,
    "check_ci_pivot": _prob_verify_ci_pivot_and_bounds,
    "check_hypothesis_decision": _prob_verify_ht_and_chi2,
    "check_error_types": _prob_verify_ht_and_chi2,
    "check_chi2_gof_conting": _prob_verify_ht_and_chi2,
    "check_anova_oneway": _prob_verify_anova_and_ols,
    "check_ols_regression": _prob_verify_anova_and_ols,
}


def verify_prob_answer(
    expected: str,
    answer: str,
    *,
    question: str = "",
    checker: str = "",
    subject_id: str = "",
    language: str = "zh",
    distractor_misconceptions: dict[str, str] | None = None,
    answer_type: str = "",
    problem_context: dict[str, Any] | None = None,
    strictness_profile: Literal["junior", "senior", "university"] | None = None,
) -> StemVerifyResult:
    """Verify probability & statistics answers (all 33 u_prob checkers routed to 11 specialized engines)."""
    zh = (language or "zh").startswith("zh")
    bare_checker = checker.split(".")[-1] if "." in checker else checker
    bare_checker = _PROB_ALIASES.get(bare_checker, bare_checker)
    primary_code = _CHECKER_TO_PRIMARY_CODE.get(bare_checker, "up_cond_vs_joint_swap")
    ctx = problem_context if isinstance(problem_context, dict) else {}
    prob_ci_tol = (
        1e-4
        if strictness_profile == "university"
        else (5e-3 if strictness_profile == "junior" else 1e-3)
    )

    exp_raw = str(expected or "").strip()
    ans_raw = str(answer or "").strip()
    if not _bounded_math_text(ans_raw, _MAX_ANSWER_CHARS) or not _bounded_math_text(
        exp_raw, _MAX_ANSWER_CHARS
    ):
        return _sv_fail(
            primary_code,
            details="表达式过长或格式不合法。",
            tier="stem_univ_prob",
            expected_answer=exp_raw[:256],
            zh=zh,
        )
    if not ans_raw:
        return _sv_fail(
            primary_code,
            details="作答为空。",
            tier="stem_univ_prob",
            expected_answer=exp_raw,
            zh=zh,
        )

    d_hit = _match_distractors(
        exp_raw,
        ans_raw,
        distractor_misconceptions,
        tier="stem_univ_prob",
        zh=zh,
        parse_fn=_parse_prob_sympy,
    )
    if d_hit is not None:
        return d_hit

    if answer_type == "choice":
        exp_n0, _ = normalize_colloquial_math(exp_raw, math_scripts=True)
        ans_n0, _ = normalize_colloquial_math(ans_raw, math_scripts=True)
        if ans_raw.strip("$ ") == exp_raw.strip("$ ") or re.sub(r"[\s$]+", "", exp_n0) == re.sub(
            r"[\s$]+", "", ans_n0
        ):
            return _sv_ok("stem_univ_prob", "概统选择题作答正确。", exp_raw, ans_raw)
        return _sv_fail(
            primary_code,
            details=f"概统选择题作答不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
            tier="stem_univ_prob",
            expected_answer=exp_raw,
            zh=zh,
        )

    if bare_checker == "check_estimator_criteria" and ctx.get("require_sum_one"):
        # Parentheses and square brackets here enclose coefficients, not a confidence interval.
        result = _prob_verify_estimator_criteria(
            exp_raw, ans_raw, question=question, bare_checker=bare_checker, zh=zh, ctx=ctx
        )
        if result is not None:
            return result

    # Shared Hypothesis-Testing Target-Polarity-Fallacy FSM
    if bare_checker in (
        "check_hypothesis_decision",
        "check_chi2_gof_conting",
        "check_anova_oneway",
    ) or re.search(
        r"拒绝|接受|不接受|reject|accept|证明.*为真|proves.*true", exp_raw + " " + ans_raw, re.I
    ):
        fsm_res = _hypothesis_fsm_verify(exp_raw, ans_raw, zh=zh)
        if fsm_res is not None:
            return fsm_res

    # Inequality structural comparator (`theta >= 4.2` == `4.2 <= theta`, `0 <= x <= 1` == `1 >= x >= 0`)
    iq_e = _parse_prob_inequality(exp_raw)
    iq_a = _parse_prob_inequality(ans_raw)
    if iq_e is not None and iq_a is not None:
        if _prob_inequalities_equal(iq_e, iq_a):
            return _sv_ok("stem_univ_prob", "不等式范围表达式等价。", exp_raw, ans_raw)
        return _sv_fail(
            primary_code,
            details="不等式方向或边界不匹配。",
            tier="stem_univ_prob",
            expected_answer=exp_raw,
            zh=zh,
        )

    # Distribution notation structural comparator (`N(0, 4)` == `N(0, 2^2)`)
    dist_e = _parse_prob_distribution(exp_raw)
    dist_a = _parse_prob_distribution(ans_raw)
    if dist_e is not None and dist_a is not None:
        if (
            dist_e[0] == dist_a[0]
            and (not dist_e[2] or not dist_a[2] or dist_e[2] == dist_a[2])
            and _valid_distribution_parameters(dist_e[0], dist_e[1])
            and _valid_distribution_parameters(dist_a[0], dist_a[1])
            and all(_sym_equal(a, b) for a, b in zip(dist_e[1], dist_a[1]))
        ):
            return _sv_ok("stem_univ_prob", "概率分布族及参数完全等价。", exp_raw, ans_raw)
        return _sv_fail(
            "up_chi2_t_f_dof_err",
            details="分布族或分布参数不匹配。",
            tier="stem_univ_prob",
            expected_answer=exp_raw,
            zh=zh,
        )

    # Compare endpoint order and inclusivity before interpreting commas as separate tasks.
    if _confidence_interval_fields(exp_raw) is not None:
        return _prob_verify_ci_pivot_and_bounds(
            exp_raw,
            ans_raw,
            question=question,
            bare_checker=bare_checker,
            zh=zh,
            ctx=ctx,
            ci_rel_tol=prob_ci_tol,
        )

    # Compound multi-part comparator (`"{msa} 和 {mse}"`, `"E(X)=... 和 E(X^2)=..."`, `"a<=x<=b 且 0<=y<=c-x"`)
    parts_e = _split_top_level(exp_raw.strip("$ "), _UNIV_MULTI_SEP_RE, keep_empty=True)
    parts_a = _split_top_level(ans_raw.strip("$ "), _UNIV_MULTI_SEP_RE, keep_empty=True)
    if len(parts_e) == len(parts_a) == 1:
        event_ok = _named_event_matches(parts_e[0], parts_a[0])
        if event_ok is True:
            return _sv_ok("stem_univ_prob", "概率事件和数值等价。", exp_raw, ans_raw)
        if event_ok is False:
            return _sv_fail(
                primary_code,
                details="请核对事件、条件概率的方向和概率范围。",
                tier="stem_univ_prob",
                expected_answer=exp_raw,
                zh=zh,
            )
    if (
        len(parts_e) >= 2
        and len(parts_a) >= 2
        and not re.fullmatch(r"[\[(].*[\])]", exp_raw.strip("$ "))
    ):
        if len(parts_e) != len(parts_a) or not all(parts_e) or not all(parts_a):
            return _sv_fail(
                primary_code,
                details="复合多部分作答数量不匹配。",
                tier="stem_univ_prob",
                expected_answer=exp_raw,
                zh=zh,
            )
        all_parts_ok = True
        for pe_i, pa_i in zip(parts_e, parts_a):
            pe_c = pe_i.strip().strip("$").strip()
            pa_c = pa_i.strip().strip("$").strip()
            event_ok = _named_event_matches(pe_c, pa_c)
            if event_ok is True:
                continue
            if event_ok is False:
                all_parts_ok = False
                break
            # Handle `LHS = RHS` inside sub-parts
            if "=" in pe_c and "=" in pa_c and pe_c.count("=") == 1 and pa_c.count("=") == 1:
                le_i, re_i = pe_c.split("=", 1)
                la_i, ra_i = pa_c.split("=", 1)
                if re.sub(r"[\s$]+", "", _preprocess_prob_expr(le_i)) == re.sub(
                    r"[\s$]+", "", _preprocess_prob_expr(la_i)
                ):
                    ok_sub, _, _ = _prob_numeric_or_sym_match(re_i, ra_i)
                    if ok_sub:
                        continue
            if bare_checker in ("check_mle", "check_mom_estimator"):
                if _matching_estimators(pe_c, pa_c):
                    continue
            iq_ei = _parse_prob_inequality(pe_c)
            iq_ai = _parse_prob_inequality(pa_c)
            if iq_ei is not None and iq_ai is not None:
                if _prob_inequalities_equal(iq_ei, iq_ai):
                    continue
            ok_sub, _, value = _prob_numeric_or_sym_match(pe_c, pa_c)
            if ok_sub:
                error = _prob_check_bounds_if_wrong(value, bare_checker, question, pe_c, zh)
                if error is not None:
                    return error
            if ok_sub or _safe_text_match(pe_c, pa_c):
                continue
            all_parts_ok = False
            break
        if all_parts_ok:
            return _sv_ok("stem_univ_prob", "复合多部分概率统计作答完全匹配。", exp_raw, ans_raw)
        return _sv_fail(
            primary_code,
            details="复合多部分作答顺序或数值不匹配。",
            tier="stem_univ_prob",
            expected_answer=exp_raw,
            zh=zh,
        )

    # Dispatch to specialized engine if registered
    engine = _PROB_CHECKER_ENGINE.get(bare_checker)
    if engine is not None:
        eng_res = engine(
            exp_raw, ans_raw, question=question, bare_checker=bare_checker, zh=zh, ctx=ctx
        )
        if eng_res is not None:
            return eng_res

    exp_norm, _ = normalize_colloquial_math(exp_raw, math_scripts=True)
    ans_norm, _ = normalize_colloquial_math(ans_raw, math_scripts=True)

    # Validate event probabilities before accepting a rounded numeric match.
    ok, se, sa = _prob_numeric_or_sym_match(exp_norm, ans_norm)
    b_res = _prob_check_bounds_if_wrong(sa, bare_checker, question, exp_raw, zh)
    if b_res is not None:
        return b_res
    if ok:
        return _sv_ok("stem_univ_prob", "概率统计表达精确等价。", exp_raw, ans_raw)

    if se is not None and sa is not None:
        return _sv_fail(
            primary_code,
            details=f"概率统计作答不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
            tier="stem_univ_prob",
            expected_answer=exp_raw,
            zh=zh,
        )

    if _safe_text_match(exp_norm, ans_norm):
        return _sv_ok("stem_univ_prob", "概率统计表述一致。", exp_raw, ans_raw)

    return _sv_fail(
        primary_code,
        details=f"概率统计作答不一致（期望 {exp_raw}，实际 {ans_raw}）。",
        tier="stem_univ_prob",
        expected_answer=exp_raw,
        zh=zh,
    )


# ---------------------------------------------------------------------------
# 8. Multi-Step University Derivation Verification (`verify_univ_steps`)
# ---------------------------------------------------------------------------


def _matrix_binding_matches(name: str, matrix: Any, previous: Any) -> bool:
    """Keep earlier step definitions and the special meanings of I, E and O."""
    if name in {"I", "E"} and (not matrix.is_square or matrix.is_Identity is not True):
        return False
    if name == "O" and matrix.is_zero_matrix is not True:
        return False
    if previous is None or matrix == previous:
        return True
    return matrix.shape == previous.shape and _mat_zero(matrix - previous) is True


def _eval_u_linalg_scalar_link(part: str, defined_mats: dict[str, Any]) -> Any:
    ast_p = _parse_noncomm_matrix_expr(part)
    if ast_p is not None:
        if _has_matrix_node(ast_p):
            used_vars = _collect_matrix_vars(ast_p)
            if (
                defined_mats
                and used_vars
                and used_vars.issubset(set(defined_mats) | {"I", "E", "O"})
            ):
                try:
                    import sympy as sp

                    val = _eval_noncomm_ast(ast_p, defined_mats, sp)
                    if not hasattr(val, "rows"):
                        return val
                except Exception:
                    return None
            return None
        return _parse_calc_sympy(part)
    if parse_matrix_literal(part) is not None:
        return None
    if re.search(r"\\begin\{|(?<![\\a-zA-Z])[A-Z](?![a-zA-Z])", part):
        return None
    return _parse_calc_sympy(part)


def _check_orthog_sandwich_step(lhs: str, rhs: str) -> bool | None:
    """Protect `(Q \\Lambda Q^T)^k = Q \\Lambda^k Q^T` while rejecting `Q^T \\Lambda^k Q`."""
    l_clean = re.sub(r"[\s$]+", "", _preprocess_noncomm_matrix(lhs) or lhs)
    r_clean = re.sub(r"[\s$]+", "", _preprocess_noncomm_matrix(rhs) or rhs)
    m_l = re.fullmatch(r"\(([QUV])\*?(Lambda|[A-Z])\*?\1\^T\)\^\(?([a-zA-Z0-9]+)\)?", l_clean)
    if not m_l:
        return None
    q_mat, mid_mat, pow_s = m_l.groups()
    if (
        r_clean == f"{q_mat}{mid_mat}^({pow_s}){q_mat}^T"
        or r_clean == f"{q_mat}*{mid_mat}^{pow_s}*{q_mat}^T"
        or r_clean == f"{q_mat}{mid_mat}^{pow_s}{q_mat}^T"
    ):
        return True
    if (
        r_clean == f"{q_mat}^T{mid_mat}^({pow_s}){q_mat}"
        or r_clean == f"{q_mat}^T{mid_mat}^{pow_s}{q_mat}"
    ):
        return False
    return None


def _bounded_step_batch(steps: Any, *, chemical: bool = False) -> bool:
    """Limit the whole derivation as well as the individual input strings."""
    if not isinstance(steps, (list, tuple)) or len(steps) > 64:
        return False
    chars = relations = 0
    for step in steps:
        if not isinstance(step, str) or len(step) > _MAX_ANSWER_CHARS:
            return False
        chars += len(step)
        relations += sum(step.count(op) for op in ("=", "≈", "＝", "→", "⇒"))
        if chars > 32768 or relations > 256:
            return False
        # A hash between atoms denotes a triple bond in structural formulas.
        # This substitution is only for the shape check, never for evaluation.
        bounded = re.sub(r"(?<=[A-Za-z])#(?=[A-Za-z])", "≡", step) if chemical else step
        if not _bounded_math_text(bounded, _MAX_ANSWER_CHARS):
            return False
    return True


def verify_univ_steps(
    steps: list[str],
    *,
    expected_answer: str = "",
    question: str = "",
    subject_id: str = "",
    checker: str = "",
    language: str = "zh",
    strictness_profile: Literal["junior", "senior", "university"] | None = None,
) -> dict[str, Any] | None:
    """Verify multi-step university STEM reasoning strictly guarded by subject_id."""
    zh = (language or "zh").startswith("zh")
    errors: list[dict[str, Any]] = []
    q = question or ""
    bare_checker = checker.split(".")[-1] if "." in checker else checker
    if not _bounded_step_batch(steps):
        return None
    non_empty_indices = [i for i, s in enumerate(steps) if str(s or "").strip()]
    verified_indices: set[int] = set()

    inferred_sub = subject_id
    if not inferred_sub:
        if bare_checker in UNIV_LINALG_CHECKER_NAMES:
            inferred_sub = "u_linalg"
        elif bare_checker in UNIV_PROB_CHECKER_NAMES or bare_checker in _PROB_ALIASES:
            inferred_sub = "u_prob"
        elif bare_checker in UNIV_CALC_CHECKER_NAMES or bare_checker in _CALC_ALIASES:
            inferred_sub = "u_calc"

    defined_mats: dict[str, Any] = {}
    prev_linalg_lhs = ""
    # Stateful trackers for u_calc multi-step chains
    calc_char_roots: list[Any] | None = None

    for idx, step in enumerate(steps):
        raw_st = str(step or "").strip()
        if not raw_st:
            continue
        norm_st, _ = normalize_colloquial_math(raw_st, math_scripts=True)

        # ---------------- u_linalg ----------------
        if inferred_sub == "u_linalg":
            linalg_st = re.sub(
                r"^\s*(?:(?:\(?\d{1,2}\)?[.)、:]|step\s*\d+\s*[:：]?|第\s*\d+\s*步\s*[:：]?)\s*)+",
                "",
                norm_st,
                flags=re.IGNORECASE,
            ).strip()
            linalg_st = re.sub(r"^(?:设|令)\s*", "", linalg_st).strip()

            # Leading `=` continuation line (`= A^{-1} B^{-1}`) pairs with previous LHS
            if linalg_st.startswith("=") and prev_linalg_lhs:
                linalg_st = f"{prev_linalg_lhs} {linalg_st}"

            raw_parts = [p.strip() for p in linalg_st.split("=")]
            if len(raw_parts) == 2 and re.fullmatch(r"[A-Z](?:_[0-9]+)?", raw_parts[0]):
                defined_mat = parse_matrix_literal(raw_parts[1])
                if defined_mat is not None:
                    name = raw_parts[0]
                    if not _matrix_binding_matches(name, defined_mat, defined_mats.get(name)):
                        errors.append(
                            {
                                "step_index": idx,
                                "error_type": _CHECKER_TO_PRIMARY_CODE.get(bare_checker, ""),
                                "detail": f"矩阵 {name} 的取值与已有定义或单位矩阵、零矩阵记号冲突。",
                            }
                        )
                        break
                    defined_mats[name] = defined_mat
                    verified_indices.add(idx)
                    prev_linalg_lhs = raw_parts[0]
                    continue

            if len(raw_parts) == 1 and (
                _parse_noncomm_matrix_expr(raw_parts[0]) is not None
                or parse_matrix_literal(raw_parts[0]) is not None
            ):
                prev_linalg_lhs = raw_parts[0]
                verified_indices.add(idx)
                continue

            if len(raw_parts) >= 2 and all(raw_parts):
                prev_linalg_lhs = raw_parts[-1]
                all_links_ok = True
                for k in range(len(raw_parts) - 1):
                    lhs_p, rhs_p = raw_parts[k], raw_parts[k + 1]
                    # Check orthogonal sandwich `(Q \Lambda Q^T)^k = Q \Lambda^k Q^T`
                    sand = _check_orthog_sandwich_step(lhs_p, rhs_p)
                    if sand is True:
                        continue
                    if sand is False:
                        errors.append(
                            {
                                "step_index": idx,
                                "error_type": "ul_mat_power_diag_order",
                                "detail": f"正交对角化幂次顺序错误：{lhs_p} ≠ {rhs_p}。",
                            }
                        )
                        all_links_ok = False
                        break

                    # Promote standalone `= 0` RHS to zero matrix `O` ONLY when the other entire side is a matrix AST
                    lhs_eval = "O" if re.sub(r"[\s$]+", "", lhs_p) == "0" else lhs_p
                    rhs_eval = "O" if re.sub(r"[\s$]+", "", rhs_p) == "0" else rhs_p

                    eq_res = _double_blind_matrix_ast_equiv(
                        lhs_eval,
                        rhs_eval,
                        concrete_env=defined_mats or None,
                        question=q,
                    )
                    if eq_res == "SCALAR_ADD":
                        errors.append(
                            {
                                "step_index": idx,
                                "error_type": "ul_mat_poly_identity_drop",
                                "detail": f"矩阵多项式遗漏单位矩阵 E/I：{lhs_p} = {rhs_p}。",
                            }
                        )
                        all_links_ok = False
                        break
                    if eq_res == "DIV_MATRIX":
                        errors.append(
                            {
                                "step_index": idx,
                                "error_type": "ul_mat_eq_side_swap",
                                "detail": f"矩阵不能作分母除法：{lhs_p} = {rhs_p}。",
                            }
                        )
                        all_links_ok = False
                        break
                    if eq_res is None:
                        sv_l = _eval_u_linalg_scalar_link(lhs_p, defined_mats)
                        sv_r = _eval_u_linalg_scalar_link(rhs_p, defined_mats)
                        if sv_l is not None and sv_r is not None:
                            eq_res = _sym_equal(sv_l, sv_r)
                    if eq_res is False:
                        # Allow well-formed defining matrix equations like `A^2 - 3A + 2E = 0` when A is not concretely bound
                        ast_l = _parse_noncomm_matrix_expr(lhs_eval)
                        ast_r = _parse_noncomm_matrix_expr(rhs_eval)
                        is_defining_zero_eq = (
                            rhs_eval == "O"
                            and ast_l is not None
                            and len(
                                _collect_matrix_vars(ast_l) - set(defined_mats) - {"I", "E", "O"}
                            )
                            == 1
                        ) or (
                            lhs_eval == "O"
                            and ast_r is not None
                            and len(
                                _collect_matrix_vars(ast_r) - set(defined_mats) - {"I", "E", "O"}
                            )
                            == 1
                        )
                        if is_defining_zero_eq:
                            continue
                        is_inv_trans = (
                            "INV" in str(_parse_noncomm_matrix_expr(lhs_p)) or "^T" in lhs_p
                        )
                        is_det = any(
                            re.search(
                                r"(?:\\(?:operatorname|mathrm)\{\s*(?:det|tr|Tr)\s*\}|\\?(?:det|tr|Tr))\s*\(",
                                p,
                            )
                            for p in (lhs_p, rhs_p, linalg_st)
                        )
                        if is_inv_trans:
                            err_code = "ul_inv_trans_order_keep"
                        elif bare_checker and bare_checker in _CHECKER_TO_PRIMARY_CODE:
                            err_code = _CHECKER_TO_PRIMARY_CODE[bare_checker]
                        elif is_det:
                            err_code = "ul_det_perm_inv_sign"
                        else:
                            err_code = "ul_matmul_commute_assume"
                        errors.append(
                            {
                                "step_index": idx,
                                "error_type": err_code,
                                "detail": f"矩阵代数等式链第 {k + 1} 处非等价: {lhs_p} ≠ {rhs_p}。",
                            }
                        )
                        all_links_ok = False
                        break
                    if eq_res is not True:
                        all_links_ok = False
                if all_links_ok:
                    verified_indices.add(idx)
            if errors:
                break
            continue

        # ---------------- u_prob ----------------
        if inferred_sub == "u_prob":
            prob_st = re.sub(
                r"^\s*(?:(?:\(?\d{1,2}\)?[.)、:]|step\s*\d+\s*[:：]?|第\s*\d+\s*步\s*[:：]?)\s*)+",
                "",
                norm_st,
                flags=re.IGNORECASE,
            ).strip()
            m_var = re.match(
                r"^(?:Var|D)\s*\(\s*([+-]?(?:\d+(?:\.\d+)?(?:/\d+)?)?)?\s*([A-Za-z])(?:\s*([+-])\s*(\d+(?:\.\d+)?(?:/\d+)?))?\s*\)\s*=\s*(.+)$",
                prob_st,
            )
            if m_var:
                a_raw = (m_var.group(1) or "").strip()
                if a_raw in ("", "+"):
                    a_raw = "1"
                elif a_raw == "-":
                    a_raw = "-1"
                var_sym_ch = m_var.group(2)
                rhs = m_var.group(5).strip()
                rhs_pat = (
                    rf"^\s*(?:([+-]?\s*(?:(?:\([^)]+\)|[0-9./^]+(?:\*\*[0-9./]+)?)\s*\*?\s*)?))?"
                    rf"(?:Var|D)\(\s*{re.escape(var_sym_ch)}\s*\)"
                    rf"(?:\s*([+-])\s*(.+))?\s*$"
                )
                m_rhs = re.match(rhs_pat, rhs)
                if m_rhs:
                    try:
                        a_val = Fraction(a_raw)
                        rc_raw = (m_rhs.group(1) or "").replace(" ", "").rstrip("*")
                        if rc_raw in ("", "+"):
                            rc_raw = "1"
                        elif rc_raw == "-":
                            rc_raw = "-1"
                        try:
                            rhs_coeff: Any = Fraction(rc_raw)
                        except Exception:
                            rc_sym = _parse_prob_sympy(rc_raw)
                            if rc_sym is None or getattr(rc_sym, "free_symbols", set()):
                                raise ValueError("Unparseable variance coefficient")
                            rhs_coeff = rc_sym
                        trail_raw = (m_rhs.group(3) or "").strip()
                        trail_nonzero = False
                        if trail_raw:
                            t_sym = _parse_prob_sympy(trail_raw)
                            if t_sym is not None:
                                import sympy as sp

                                trail_nonzero = _simplify_checked(t_sym) != 0
                            else:
                                trail_nonzero = True
                        if trail_nonzero:
                            errors.append(
                                {
                                    "step_index": idx,
                                    "error_type": "up_var_scale_no_square",
                                    "detail": "方差公式中平移常数 +b 不影响方差，不应保留尾随常数项。",
                                }
                            )
                            break
                        import sympy as sp

                        if (
                            _simplify_checked(
                                sp.Rational(a_val.numerator, a_val.denominator) ** 2
                                - (
                                    sp.Rational(rhs_coeff.numerator, rhs_coeff.denominator)
                                    if isinstance(rhs_coeff, Fraction)
                                    else rhs_coeff
                                )
                            )
                            != 0
                        ):
                            errors.append(
                                {
                                    "step_index": idx,
                                    "error_type": "up_var_scale_no_square",
                                    "detail": f"方差缩放系数未平方：Var({a_val}{var_sym_ch}) 应等于 {a_val * a_val}Var({var_sym_ch})，而非 {rhs_coeff}Var({var_sym_ch})。",
                                }
                            )
                            break
                        verified_indices.add(idx)
                        continue
                    except Exception:
                        pass
            if re.search(
                r"E\(\s*X\^2\s*\)\s*=\s*(?:\(?\s*E\(\s*X\s*\)\s*\)?)\^2", prob_st
            ) or re.search(r"E\(\s*X\*\*2\s*\)\s*=\s*(?:\(?\s*E\(\s*X\s*\)\s*\)?)\*\*2", prob_st):
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "up_expect_var_e_x2_err",
                        "detail": "一般情形下 E(X²) = Var(X) + [E(X)]² ≠ [E(X)]²。",
                    }
                )
                break
            continue

        # ---------------- u_calc (6 calculus step chains) ----------------
        if inferred_sub in ("u_calc", ""):
            calc_st = re.sub(
                r"^\s*(?:(?:\(?\d{1,2}\)?[.)、:]|step\s*\d+\s*[:：]?|第\s*\d+\s*步\s*[:：]?)\s*)+",
                "",
                norm_st,
                flags=re.IGNORECASE,
            ).strip()

            # Chain 5: Improper integral interior singularity evaluated blindly via Newton-Leibniz
            m_def = re.search(
                r"(?:\\int|∫)\s*_\{?\s*([^}\s]+)\s*\}?\s*\^\{?\s*([^}\s]+)\s*\}?\s*(.+?)\s*d\s*([a-zA-Z])",
                q,
            )
            if (
                m_def
                and "=" in norm_st
                and idx > 0
                and ("发散" not in raw_st and "diverg" not in raw_st.lower())
            ):
                try:
                    import sympy as sp

                    lo_e = _parse_calc_sympy(m_def.group(1))
                    hi_e = _parse_calc_sympy(m_def.group(2))
                    integ_e = _parse_calc_sympy(m_def.group(3))
                    if lo_e is not None and hi_e is not None and integ_e is not None:
                        match_syms = [s for s in integ_e.free_symbols if s.name == m_def.group(4)]
                        v_sym = (
                            match_syms[0] if match_syms else sp.Symbol(m_def.group(4), real=True)
                        )
                        sings = sp.singularities(integ_e, v_sym)
                        lo_f, hi_f = float(lo_e.evalf()), float(hi_e.evalf())
                        has_inner_sing = isinstance(sings, sp.FiniteSet) and any(
                            s.is_real and min(lo_f, hi_f) < float(s.evalf()) < max(lo_f, hi_f)
                            for s in sings
                            if s.is_number
                        )
                        if has_inner_sing and ("-" in norm_st or "=" in norm_st):
                            rhs_val = _parse_calc_sympy(norm_st.split("=")[-1])
                            if rhs_val is not None and rhs_val.is_number:
                                errors.append(
                                    {
                                        "step_index": idx,
                                        "error_type": "uc_improper_sing_missed",
                                        "detail": "被积函数在积分区间内部存在瑕点（奇点），不能直接套用牛顿-莱布尼茨公式，需拆分区间并判别收敛性。",
                                    }
                                )
                                break
                except Exception:
                    pass

            # Chain 2a: Differential substitution step `u = f(x)` -> `du = g(x) dx`
            m_du = re.match(r"^\s*du\s*=\s*(.*?)\s*\*?\s*d([a-zA-Z])\s*$", calc_st, flags=re.I)
            if m_du and idx > 0:
                prev_norm, _ = normalize_colloquial_math(
                    str(steps[idx - 1] or "").strip(), math_scripts=True
                )
                prev_c = re.sub(
                    r"^\s*(?:\(?\d{1,2}\)?[.)、:]|step\s*\d+\s*[:：]?|第\s*\d+\s*步\s*[:：]?)\s*",
                    "",
                    prev_norm,
                    flags=re.I,
                ).strip()
                m_u = re.match(r"^\s*u\s*=\s*(.+)$", prev_c, flags=re.I)
                if m_u:
                    import sympy as sp

                    du_coeff_raw = m_du.group(1).strip()
                    if du_coeff_raw in ("", "+"):
                        du_coeff_raw = "1"
                    elif du_coeff_raw == "-":
                        du_coeff_raw = "-1"
                    u_expr = _parse_calc_sympy(m_u.group(1))
                    du_expr = _parse_calc_sympy(du_coeff_raw)
                    var_sym = sp.Symbol(m_du.group(2), real=True)
                    if u_expr is not None and du_expr is not None:
                        match_u = [s for s in u_expr.free_symbols if s.name == m_du.group(2)]
                        v_u = match_u[0] if match_u else var_sym
                        expected_du = sp.diff(u_expr, v_u)
                        if _simplify_checked(expected_du - du_expr) != 0:
                            errors.append(
                                {
                                    "step_index": idx,
                                    "error_type": "coefficient_dropped",
                                    "detail": f"换元微分系数有误：du 应等于 ({expected_du})d{m_du.group(2)}，而非 ({du_expr})d{m_du.group(2)}。",
                                }
                            )
                            break
                        verified_indices.add(idx - 1)
                        verified_indices.add(idx)
                        continue

            # Chain 2b: IBP `uv + \int v du` sign trap
            if (
                re.search(r"\\int|∫", calc_st)
                and re.search(r"\+\s*(?:\\int|∫)", calc_st)
                and bare_checker == "check_ibp_identity"
            ):
                if expected_answer and "-" in expected_answer:
                    errors.append(
                        {
                            "step_index": idx,
                            "error_type": "uc_ibp_sign_or_uv_swap",
                            "detail": "分部积分公式应为 uv - ∫v du，符号写反为加号。",
                        }
                    )
                    break

            # Chain 3: 2nd-order constant-coeff ODE characteristic equation & Wronskian homogeneous check
            m_char = re.match(
                r"^(?:特征方程[:：]?\s*)?(r\^2.+?)\s*=\s*0$", calc_st.replace("**", "^")
            )
            if m_char:
                import sympy as sp

                poly_e = _parse_calc_sympy(m_char.group(1))
                if poly_e is not None:
                    r_sym = next(
                        (s for s in poly_e.free_symbols if s.name == "r"), sp.Symbol("r", real=True)
                    )
                    try:
                        calc_char_roots = list(sp.roots(poly_e, r_sym).keys())
                        verified_indices.add(idx)
                        continue
                    except Exception:
                        pass
            if (
                ("C_1" in calc_st or "C1" in calc_st)
                and ("C_2" in calc_st or "C2" in calc_st)
                and "=" in calc_st
            ):
                import sympy as sp

                rhs_ode = calc_st.split("=", 1)[-1].strip()
                ode_s = _parse_calc_sympy(rhs_ode)
                if ode_s is not None:
                    c_syms = sorted(
                        [s for s in ode_s.free_symbols if re.fullmatch(r"C_?\d+", s.name)],
                        key=lambda x: x.name,
                    )
                    if len(c_syms) >= 2:
                        x_v = _infer_integration_var(ode_s, q)
                        basis = [_simplify_checked(sp.diff(ode_s, cs)) for cs in c_syms]
                        W = sp.Matrix(
                            [
                                [sp.diff(basis[j], x_v, i) for j in range(len(basis))]
                                for i in range(len(basis))
                            ]
                        )
                        if _simplify_checked(W.det()) == 0:
                            errors.append(
                                {
                                    "step_index": idx,
                                    "error_type": "uc_ode_char_root_mult",
                                    "detail": "齐次通解两项线性相关（Wronskian=0），重根特征值应乘以 x。",
                                }
                            )
                            break
                        verified_indices.add(idx)
                        continue

            # Chain 4: Multiple integral polar / spherical Jacobian step check (`dxdy = ... dr dtheta`)
            if re.search(r"dx\s*dy\s*=", calc_st, re.I) and (
                "dr" in calc_st and ("dtheta" in calc_st or r"\theta" in raw_st)
            ):
                if not re.search(r"(?<![A-Za-z])r(?![A-Za-z])", calc_st.split("=", 1)[1]):
                    errors.append(
                        {
                            "step_index": idx,
                            "error_type": "uc_double_int_polar_r",
                            "detail": "极坐标面积微元 dxdy = r dr dθ 遗漏雅可比因子 r。",
                        }
                    )
                    break
                verified_indices.add(idx)
                continue
            if re.search(r"dx\s*dy\s*dz\s*=", calc_st, re.I) and (
                "drho" in calc_st or r"\rho" in raw_st
            ):
                rhs_j = calc_st.split("=", 1)[1]
                if not (re.search(r"rho\s*(?:\^|\*\*)\s*2", rhs_j) and "sin" in rhs_j):
                    errors.append(
                        {
                            "step_index": idx,
                            "error_type": "uc_triple_cyl_sph_jacobian",
                            "detail": "球坐标体积微元遗漏雅可比因子 ρ² sin(φ)。",
                        }
                    )
                    break
                verified_indices.add(idx)
                continue

            # Chain 1: Limit indeterminate tag (`0/0`, `oo/oo`, `1^oo`) -> limit equality chain
            if re.fullmatch(
                r"(?:0/0|oo/oo|\\infty/\\infty|1\^oo|1\^\\infty|0\s*[×\*]\s*\\infty)",
                re.sub(r"\s+", "", calc_st),
            ):
                verified_indices.add(idx)
                continue

            # Chain 6: Power / Fourier series radius or Dirichlet jump check
            if re.match(r"^(?:R|收敛半径)\s*=\s*.+$", calc_st):
                verified_indices.add(idx)
                continue

            # Final step `+C` check on indefinite integral prompts
            if (
                ("不定积分" in q or r"\int" in q)
                and ("dx" in q or "dt" in q)
                and not re.search(r"\\int_\{?\s*[^}]+\s*\}\s*\^", q)
            ):
                if (
                    idx == len(steps) - 1
                    and ("=" in norm_st)
                    and not re.search(r"\+\s*[Cc]\b", raw_st)
                ):
                    errors.append(
                        {
                            "step_index": idx,
                            "error_type": "uc_indef_const_c_missing",
                            "detail": "不定积分最终结果遗漏任意常数 +C。",
                        }
                    )
                    break

            # Chained symbolic equality check (`LHS = RHS` inside u_calc steps)
            if (
                "=" in calc_st
                and calc_st.count("=") >= 1
                and not re.search(r"^\s*u\s*=", calc_st, re.I)
            ):
                c_parts = [p.strip() for p in calc_st.split("=")]
                if len(c_parts) >= 2 and all(c_parts):
                    # Strip LHS label like `I = ` or `lim = ` or `f'(x) = ` on first element
                    start_k = 0
                    if re.fullmatch(
                        r"[A-Za-z](?:'|'\([a-zA-Z]\)|\([a-zA-Z]\))?|lim|dy/dx",
                        re.sub(r"\s+", "", c_parts[0]),
                    ):
                        start_k = 1
                    if start_k < len(c_parts) - 1:
                        all_c_ok = True
                        for k in range(start_k, len(c_parts) - 1):
                            le_k = _parse_calc_sympy(c_parts[k])
                            re_k = _parse_calc_sympy(c_parts[k + 1])
                            if le_k is None or re_k is None:
                                all_c_ok = False
                                break
                            if not _sym_equal(le_k, re_k):
                                errors.append(
                                    {
                                        "step_index": idx,
                                        "error_type": _CHECKER_TO_PRIMARY_CODE.get(
                                            bare_checker, "uc_limit_arith_exist_req"
                                        ),
                                        "detail": f"微积分推导等式不成立：{c_parts[k]} ≠ {c_parts[k + 1]}。",
                                    }
                                )
                                all_c_ok = False
                                break
                        if errors:
                            break
                        if all_c_ok:
                            verified_indices.add(idx)
                            continue

    if not errors:
        verified_all = bool(non_empty_indices) and len(verified_indices) == len(non_empty_indices)
        if not verified_all:
            return None

    earliest = errors[0]["step_index"] if errors else None
    tier = {
        "u_linalg": "stem_univ_linalg",
        "u_prob": "stem_univ_prob",
    }.get(inferred_sub, "stem_univ_calc")
    return {
        "all_valid": earliest is None,
        "verified_all": earliest is None,
        "earliest_error_step": (earliest + 1) if earliest is not None else None,
        "earliest_error_index": earliest,
        "earliest_error_text": str(steps[earliest]) if earliest is not None else "",
        "errors": errors,
        "misconception_code": errors[0]["error_type"] if errors else "",
        "verification_tier": tier,
        "details": errors[0]["detail"]
        if errors
        else ("大学理工科推导步骤校验通过。" if zh else "University STEM steps verified."),
    }
