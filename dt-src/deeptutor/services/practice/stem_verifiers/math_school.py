"""K-12 Math deterministic verification plugin (Track 0C, j_math + h_math).

Implements:
- Uses `normalize_colloquial_math(..., math_scripts=True)` and `math_verifier` v2
  (textbook notation and equation comparison) with the bounded calculus AST evaluator.
- Stack-balanced interval & union (`\\cup`) parser, ordered tuple vs braced set `{...}`,
  variable-binding solution systems (`x=3, y=2` != `x=2, y=3`), and nested `|...|` abs parsing.
- Factor-completeness & freshman-dream structural checks.
- Guards all 8 `jm_*` heuristics with `subject_id != "h_math"` and matching checker.
- Covers all 62 `math_school.*` checkers in MISCONCEPTION_TAXONOMY plus `h_math` §5.4.1 aliases.
- Enhanced `verify_math_school_steps` with expanded assignment symbols and step-level checks.
"""

from __future__ import annotations

import ast
from fractions import Fraction
import json
import math
import re
import time
from typing import Any, Literal

from deeptutor.services.practice.math_verifier import (
    _EQ_TERM_CAP,
    _FUNC_SET,
    _MUL_TERM_CAP,
    _SYM_WHITELIST_RE,
    _ast_exceeds_build_caps,
    _est_terms,
    _split_math_lhs,
    latex_to_python_v2,
)

from .colloquial_normalizer import normalize_colloquial_math
from .protocol import StemVerifyResult, make_misconception_result
from .univ_stem import (
    _INVALID_SCALAR,
    _bounded_math_text,
    _bounded_step_batch,
    _calc_ast_to_sympy,
    _Domain,
    _domain_substitutions,
    _event_field,
    _load_numeric_json,
    _preprocess_prob_expr,
    _prob_rounded_literal,
    _safe_text_match,
    _simplify_checked,
    _sym_equal,
    _within_calc_ast_budget,
)

__all__ = [
    "MATH_SCHOOL_CHECKER_NAMES",
    "verify_math_school_answer",
    "verify_math_school_steps",
]


def _sv_ok(msg: str, exp: str = "", act: str = "") -> StemVerifyResult:
    return StemVerifyResult(
        passed=True,
        tier="stem_math_school",
        zero_spoiler_hint="",
        details={"message": msg, "expected": exp, "actual": act},
    )


def _sv_fail(
    code: str,
    *,
    details: str = "",
    expected_answer: str = "",
    zh: bool = True,
) -> StemVerifyResult:
    d: dict[str, Any] = {"misconception_code": code}
    if details:
        d["message"] = details
    return make_misconception_result(
        passed=False,
        tier="stem_math_school",
        misconception_code=code,
        expected_answer=expected_answer,
        zh=zh,
        details=d,
    )


MATH_SCHOOL_CHECKER_NAMES: tuple[str, ...] = (
    "check_abs_branches",
    "check_am_gm_equality",
    "check_angle_dms_calc",
    "check_aux_angle",
    "check_binomial_term",
    "check_circle_angle",
    "check_complex_arith_mod_conj",
    "check_complex_value",
    "check_composite_domain",
    "check_conic_geom_props",
    "check_conic_params",
    "check_conic_vieta",
    "check_conic_vieta_step",
    "check_coord_stat",
    "check_counting_binom_coeff",
    "check_counting_perm",
    "check_denom_nonzero",
    "check_deriv_tangent_param",
    "check_domain_guard",
    "check_empty_set_case",
    "check_exp_monotone",
    "check_exponent_laws",
    "check_extremum_sign",
    "check_factor_complete",
    "check_frac_addition",
    "check_frac_ops",
    "check_freshman_dream",
    "check_func_transform",
    "check_geom_proof_chain",
    "check_geom_q1_case",
    "check_illegal_cancel",
    "check_implication_dir",
    "check_ineq_flip",
    "check_ineq_system",
    "check_interval_union_mono",
    "check_inv_prop_area",
    "check_like_terms",
    "check_line_params",
    "check_linear_solve",
    "check_linear_system",
    "check_log_domain",
    "check_log_ops",
    "check_monotone_intervals",
    "check_neg_order",
    "check_parity_domain",
    "check_parity_symmetry_period",
    "check_phase_shift",
    "check_piecewise_eval",
    "check_prob_dist_stats_reg",
    "check_pythagoras",
    "check_quad_degenerate",
    "check_quad_interval",
    "check_quad_vertex",
    "check_quantifier_neg",
    "check_radical_simplest",
    "check_right_trig",
    "check_seq_general_sum",
    "check_seq_n1_check",
    "check_seq_sum_method",
    "check_sequence_index",
    "check_set_uniqueness",
    "check_sign_flip",
    "check_similarity_scale",
    "check_solid_angle_dist",
    "check_solid_geom",
    "check_solid_net_view",
    "check_space_normal_vec",
    "check_sqrt_square_abs",
    "check_tangent_line",
    "check_triangle_cong",
    "check_triangle_solve",
    "check_trig_identities",
    "check_trig_identity_simplify",
    "check_trig_induction",
    "check_trig_quadrant",
    "check_vec_coord",
    "check_vec_dot_sign",
    "check_vertical_line",
    "check_vieta_delta",
    "check_zero_theorem",
)

# Route legacy h_math v1 names INTO the 12 canonical h_math symbolic engines
# (preserving j_math's `check_like_terms` and exact `check_vec_coord` unless normal/collinear context).
_CHECKER_ALIASES: dict[str, str] = {
    "check_complex_value": "check_complex_arith_mod_conj",
    "check_monotone_intervals": "check_interval_union_mono",
    "check_empty_set_case": "check_interval_union_mono",
    "check_parity_domain": "check_parity_symmetry_period",
    "check_func_transform": "check_parity_symmetry_period",
    "check_trig_identities": "check_trig_identity_simplify",
    "check_trig_quadrant": "check_trig_identity_simplify",
    "check_trig_induction": "check_trig_identity_simplify",
    "check_phase_shift": "check_trig_identity_simplify",
    "check_aux_angle": "check_trig_identity_simplify",
    "check_vec_dot_sign": "check_space_normal_vec",
    "check_vec_coord": "check_space_normal_vec",
    "check_solid_geom": "check_solid_angle_dist",
    "check_conic_params": "check_conic_geom_props",
    "check_conic_vieta": "check_conic_vieta_step",
    "check_seq_sum_method": "check_seq_general_sum",
    "check_seq_n1_check": "check_seq_general_sum",
    "check_geom_q1_case": "check_seq_general_sum",
    "check_sequence_index": "check_seq_general_sum",
    "check_tangent_line": "check_deriv_tangent_param",
    "check_extremum_sign": "check_deriv_tangent_param",
    "check_binomial_term": "check_counting_binom_coeff",
    "check_counting_perm": "check_counting_binom_coeff",
    "check_coord_stat": "check_prob_dist_stats_reg",
}

_CHECKER_TO_PRIMARY_CODE: dict[str, str] = {
    "check_abs_branches": "hm_abs_neg_branch_drop",
    "check_am_gm_equality": "hm_am_gm_eq_unverified",
    "check_angle_dms_calc": "jm_geom_angle_cong_err",
    "check_aux_angle": "hm_trig_aux_angle_err",
    "check_binomial_term": "hm_binom_coeff_vs_term",
    "check_circle_angle": "jm_circle_tangent_angle",
    "check_complex_arith_mod_conj": "hm_complex_div_conj_sign",
    "check_complex_value": "hm_complex_div_conj_sign",
    "check_composite_domain": "hm_composite_inner_dom",
    "check_conic_geom_props": "hm_conic_focus_ecc_err",
    "check_conic_params": "hm_conic_focus_ecc_err",
    "check_conic_vieta": "hm_conic_vieta_delta_miss",
    "check_conic_vieta_step": "hm_conic_vieta_delta_miss",
    "check_coord_stat": "jm_coord_sym_stat_err",
    "check_counting_binom_coeff": "hm_binom_coeff_vs_term",
    "check_counting_perm": "hm_comb_perm_order_err",
    "check_denom_nonzero": "jm_rational_eq_extraneous",
    "check_deriv_tangent_param": "hm_tangent_point_vs_pass",
    "check_domain_guard": "domain_boundary_omitted",
    "check_empty_set_case": "hm_empty_set_omitted",
    "check_exp_monotone": "hm_exp_base_mono_swap",
    "check_exponent_laws": "jm_pow_add_vs_mul",
    "check_extremum_sign": "hm_deriv_sign_not_checked",
    "check_factor_complete": "jm_factor_incomplete",
    "check_frac_addition": "jm_fraction_add_denom",
    "check_frac_ops": "jm_frac_div_no_flip",
    "check_freshman_dream": "jm_freshman_dream_sq",
    "check_func_transform": "hm_func_shift_reflect_err",
    "check_geom_proof_chain": "jm_geom_angle_cong_err",
    "check_geom_q1_case": "hm_geom_sum_q1_omitted",
    "check_illegal_cancel": "jm_cancel_summand",
    "check_implication_dir": "converse_confusion",
    "check_ineq_flip": "jm_ineq_neg_no_flip",
    "check_ineq_system": "jm_ineq_set_union_swap",
    "check_interval_union_mono": "hm_monotone_interval_union",
    "check_inv_prop_area": "jm_coord_sym_stat_err",
    "check_like_terms": "jm_combine_unlike_terms",
    "check_line_params": "jm_linear_slope_int_swap",
    "check_linear_solve": "jm_transposition_no_flip",
    "check_linear_system": "jm_linear_sys_elim_err",
    "check_log_domain": "hm_log_arg_domain_drop",
    "check_log_ops": "hm_log_change_base_err",
    "check_monotone_intervals": "hm_monotone_interval_union",
    "check_neg_order": "jm_neg_num_order",
    "check_parity_domain": "hm_parity_domain_sym_miss",
    "check_parity_symmetry_period": "hm_parity_domain_sym_miss",
    "check_phase_shift": "hm_trig_phase_shift_dir",
    "check_piecewise_eval": "hm_piecewise_branch_err",
    "check_prob_dist_stats_reg": "hm_rv_pmf_sum_not_one",
    "check_pythagoras": "jm_pythagoras_hyp_swap",
    "check_quad_degenerate": "jm_quad_leading_zero",
    "check_quad_interval": "jm_quad_interval_vertex",
    "check_quad_vertex": "jm_quad_vertex_shift_opp",
    "check_quantifier_neg": "hm_quantifier_neg_err",
    "check_radical_simplest": "jm_sqrt_drop_abs",
    "check_right_trig": "jm_trig_ratio_sides_swap",
    "check_seq_general_sum": "hm_seq_n1_not_checked",
    "check_seq_n1_check": "hm_seq_n1_not_checked",
    "check_seq_sum_method": "hm_seq_telescoping_rem",
    "check_sequence_index": "hm_arith_geom_index_err",
    "check_set_uniqueness": "hm_set_unique_violated",
    "check_sign_flip": "jm_paren_minus_partial",
    "check_similarity_scale": "jm_similarity_ratio_sq",
    "check_solid_angle_dist": "hm_line_plane_sin_cos_swap",
    "check_solid_geom": "hm_solid_geom_perp_miss",
    "check_solid_net_view": "jm_geom_angle_cong_err",
    "check_space_normal_vec": "hm_normal_vec_zero_or_sign",
    "check_sqrt_square_abs": "jm_sqrt_drop_abs",
    "check_tangent_line": "hm_tangent_point_vs_pass",
    "check_triangle_cong": "jm_geom_angle_cong_err",
    "check_triangle_solve": "hm_law_sine_ambiguous",
    "check_trig_identities": "hm_trig_double_angle_err",
    "check_trig_identity_simplify": "hm_trig_double_angle_err",
    "check_trig_induction": "hm_trig_induction_sign",
    "check_trig_quadrant": "hm_trig_quadrant_sign",
    "check_vec_coord": "hm_vec_collinear_coord_err",
    "check_vec_dot_sign": "hm_vector_angle_origin",
    "check_vertical_line": "hm_line_slope_undef",
    "check_vieta_delta": "jm_vieta_sign_error",
    "check_zero_theorem": "hm_zero_thm_endpt_miss",
}


def _strip_outer_latex(s: str) -> str:
    t = str(s or "").strip().strip("$").strip()
    t = t.replace(r"\left", "").replace(r"\right", "")
    t = t.replace(r"\infty", "oo").replace("∞", "oo")
    t = (
        t.replace(r"\varnothing", "EMPTYSET")
        .replace(r"\emptyset", "EMPTYSET")
        .replace("∅", "EMPTYSET")
    )
    return " ".join(t.split())


def _convert_nested_abs(s: str) -> str:
    """Convert nested `|...|` into `abs(...)` safely from innermost outward."""
    t = (
        s.replace(r"\lvert", "|")
        .replace(r"\rvert", "|")
        .replace(r"\left|", "|")
        .replace(r"\right|", "|")
    )
    t = re.sub(r"\bAbs\s*\(", "abs(", t)
    # Keep the function and its absolute-value argument as separate tokens.
    t = re.sub(r"(?:\\ln|(?<![A-Za-z_\\])ln)\s*(?=\|)", r"\\ln ", t)
    if "|" not in t:
        return t
    out: list[str] = []
    stack: list[int] = []
    for i, ch in enumerate(t):
        if ch != "|":
            out.append(ch)
            continue
        prev = t[i - 1] if i > 0 else ""
        is_open = (not stack) or (prev in "|(,[{+-*/^=<>\u2264\u2265 ")
        if is_open and (i == 0 or prev in "|(,[{+-*/^=<>\u2264\u2265 "):
            stack.append(len(out))
            out.append("abs(")
        elif stack:
            stack.pop()
            out.append(")")
        else:
            stack.append(len(out))
            out.append("abs(")
    if stack:
        return t
    return "".join(out)


def _school_python(raw: str) -> str:
    """Apply the existing textbook grammar only to bounded scalar input."""
    if not _bounded_math_text(raw, 1024, scalar=True):
        return ""
    raw = re.sub(r"√\s*(?=\()", "sqrt", raw)
    raw = re.sub(r"√\s*(\d+(?:\.\d*)?|[A-Za-z])", r"sqrt(\1)", raw)
    return latex_to_python_v2(raw)


def _school_build_caps(tree: ast.Expression, *, allow_complex_i: bool) -> bool:
    """Apply the existing unit-base exception only to integral powers of ±i."""
    if not allow_complex_i:
        return _ast_exceeds_build_caps(tree)
    # The generic preflight treats i as an unknown variable. Check only the
    # four-cycle residue there. The interpreter must see original source spans
    # and signed integers, including those in larger expressions.
    original = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Pow):
            continue
        base, power = node.left, node.right
        if isinstance(base, ast.UnaryOp) and isinstance(base.op, (ast.UAdd, ast.USub)):
            base = base.operand
        if not isinstance(base, ast.Name) or base.id != "i":
            continue
        sign = 1
        if isinstance(power, ast.UnaryOp) and isinstance(power.op, (ast.UAdd, ast.USub)):
            sign = -1 if isinstance(power.op, ast.USub) else 1
            power = power.operand
        if (
            isinstance(power, ast.Constant)
            and type(power.value) is int
            and 100 < power.value <= 10**6
        ):
            original.append((node, node.right))
            node.right = ast.Constant(value=(sign * power.value) % 4)
    try:
        return _ast_exceeds_build_caps(tree)
    finally:
        for node, exponent in original:
            node.right = exponent


def _school_tree(
    source: str, *, deadline: float | None = None, allow_complex_i: bool = False
) -> ast.Expression:
    if deadline is None:
        deadline = time.monotonic() + 0.25
    if (
        not source.isascii()
        or "\\" in source
        or not _bounded_math_text(source, 2048, scalar=True)
        or time.monotonic() >= deadline
    ):
        raise ValueError("Unsupported school notation")
    tree = ast.parse(source, mode="eval")
    if not _within_calc_ast_budget(tree) or _school_build_caps(
        tree, allow_complex_i=allow_complex_i
    ):
        raise ValueError("Expression too complex")
    # Keep the original K-12 whitelist when using the checked real interpreter.
    for node in ast.walk(tree):
        if time.monotonic() >= deadline:
            raise ValueError("School parse deadline exceeded")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.keywords:
                raise ValueError("Unsupported school function")
            name = node.func.id
            unary = len(node.args) == 1 and (name in _FUNC_SET or name in set("fghpqFGH"))
            binary = len(node.args) == 2 and name in {
                "binomial",
                "comb",
                "log",
                "max",
                "min",
                "gcd",
            }
            if not (unary or binary):
                raise ValueError("Unsupported school call")
        if (
            isinstance(node, ast.Name)
            and node.id not in {"e", "pi", "oo", "binomial", "comb", "max", "min", "gcd"}
            and node.id not in _FUNC_SET
            and not _SYM_WHITELIST_RE.fullmatch(node.id)
        ):
            raise ValueError("Invalid school symbol")
    return tree


def _parse_safe_sympy(
    raw: str,
    *,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
    conditions: _Domain | None = None,
) -> Any:
    """Retain school notation, school-only functions and context-sensitive e and i."""
    if not _bounded_math_text(str(raw or ""), 1024, scalar=True):
        return None
    try:
        import sympy as sp

        deadline = time.monotonic() + 0.25
        s = _strip_outer_latex(raw)
        if not s or s == "EMPTYSET":
            return None
        s = _convert_nested_abs(s)
        if bare_e_symbol:
            s = re.sub(r"(?<![A-Za-z_\\])e\s*\^", "(e)^", s)
        source = _school_python(s)
        tree = _school_tree(source, deadline=deadline, allow_complex_i=allow_complex_i)
        sym_cache: dict[str, Any] = {}
        if bare_e_symbol:
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id == "e":
                    node.id = "e_ecc9"
            sym_cache["e_ecc9"] = sp.Symbol("e", real=True)
        value = _calc_ast_to_sympy(
            tree,
            sym_cache,
            sp,
            source=source,
            deadline=deadline,
            i_as_imaginary=allow_complex_i,
            conditions=conditions,
        )
        if time.monotonic() >= deadline or _est_terms(value) > 64:
            return None
        return value
    except Exception:
        return None


def _parse_school_pair(
    expected: str,
    answer: str,
    *,
    question: str,
    context: dict[str, Any] | None,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
) -> tuple[Any, Any, bool]:
    """Record restrictions before cancellation, using the school grammar on both sides."""
    expected_domain: _Domain = set()
    answer_domain: _Domain = set()
    left = _parse_safe_sympy(
        expected,
        allow_complex_i=allow_complex_i,
        bare_e_symbol=bare_e_symbol,
        conditions=expected_domain,
    )
    right = _parse_safe_sympy(
        answer,
        allow_complex_i=allow_complex_i,
        bare_e_symbol=bare_e_symbol,
        conditions=answer_domain,
    )
    if left is None or right is None:
        # Structured answers and prose are handled by their own checkers.
        return left, right, False
    substitutions = _domain_substitutions(
        left, right, expected_domain, answer_domain, question, context
    )
    if substitutions is None:
        return left, right, False
    if substitutions:
        try:
            left = left.xreplace(substitutions)
            right = right.xreplace(substitutions)
        except Exception:
            return left, right, False
    return left, right, True


def _school_subtree(node: ast.AST, source: str, sp: Any) -> Any:
    deadline = time.monotonic() + 0.25
    result = _calc_ast_to_sympy(ast.Expression(node), {}, sp, source=source, deadline=deadline)
    if time.monotonic() >= deadline or _est_terms(result) > 64:
        raise ValueError("School expression too expensive")
    return result


def _school_rounding_matches(
    expected: Any,
    answer: Any,
    expected_text: str,
    answer_text: str,
    *,
    absolute_limit: float | None = None,
) -> bool:
    """Only a standalone decimal may be rounded. Exact coefficients and counts stay exact."""
    if expected.is_Integer or not all(
        v.is_number and v.is_finite and v.is_real for v in (expected, answer)
    ):
        return False
    displayed_answer = _prob_rounded_literal(answer_text)
    if not displayed_answer and not _prob_rounded_literal(expected_text):
        return False
    try:
        import sympy as sp

        if expected.is_Rational and answer.is_Rational:
            a, b = expected, answer
        else:
            a, b = (v.evalf(40) for v in (expected, answer))
        if not a or not b or bool(a > 0) != bool(b > 0):
            return False
        gap = abs(a - b)
        scale = abs(a if displayed_answer else b)
        return bool(
            gap * 1000 <= scale
            and (absolute_limit is None or gap <= sp.Rational(str(absolute_limit)))
        )
    except (ArithmeticError, ValueError, TypeError):
        return False


def _sympy_equiv(e1: Any, e2: Any) -> bool:
    try:
        if e1 is None or e2 is None:
            return False
        if (e1 == 0 or bool(getattr(e1, "is_zero", False))) and (
            getattr(e2, "free_symbols", set()) - getattr(e1, "free_symbols", set())
        ):
            return False
        return _sym_equal(e1, e2)
    except Exception:
        return False


def _extract_raw_var_symbols(
    raw: str,
    *,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
) -> set[str] | None:
    """Extract AST variable symbols before SymPy folds `0 * <sym>` into `0`."""
    s = _strip_outer_latex(raw)
    if not s or s == "EMPTYSET":
        return None
    s = _convert_nested_abs(s)
    if bare_e_symbol:
        s = re.sub(r"(?<![A-Za-z_\\])e\s*\^", "(e)^", s)
    py_s = _school_python(s)
    if not py_s:
        return None
    try:
        tree = _school_tree(py_s)
    except Exception:
        return None
    call_funcs = {
        node.func
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    consts = {"pi", "oo", "E"}
    if not bare_e_symbol:
        consts.add("e")
    if allow_complex_i:
        consts.update({"i", "I"})
    return {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and node not in call_funcs and node.id not in consts
    }


def _extract_question_vars(question: str) -> set[str]:
    """Extract standalone single-letter / subscripted math variable identifiers from question text."""
    if not question:
        return set()
    # Strip \text{...}/\mathrm{...} unit wrappers and LaTeX command names
    q = re.sub(r"\\(?:text|mathrm|mathbf|operatorname)\{[^{}]*\}", " ", question)
    q = re.sub(r"\\[A-Za-z]+", " ", q)
    # Strip scientific notation exponents (e.g. 1e-5) and spaced unit tokens after numbers (e.g. "5 m", "10 m/s")
    q = re.sub(r"(?<=\d)[eE][+-]?\d+", " ", q)
    q = re.sub(r"(?<=\d)\s+[A-Za-z]+(?:\s*/\s*[A-Za-z]+(?:\^\d+)?)?(?![A-Za-z0-9_])", " ", q)
    found: set[str] = set()
    for m in re.finditer(r"(?<![A-Za-z_])([A-Za-z])_\{([A-Za-z0-9]+)\}", q):
        found.add(f"{m.group(1)}_{m.group(2)}")
        found.add(f"{m.group(1)}{m.group(2)}")
    for m in re.finditer(r"(?<![A-Za-z_])([A-Za-z])_([A-Za-z0-9]+)(?![A-Za-z0-9_])", q):
        found.add(f"{m.group(1)}_{m.group(2)}")
        found.add(f"{m.group(1)}{m.group(2)}")
    for m in re.finditer(r"(?<![A-Za-z_])([A-Za-z])(?![A-Za-z0-9_])", q):
        found.add(m.group(1))
    return found


def _has_zero_factor_on_extra_vars(
    a_raw: str,
    extra_vars: set[str],
    *,
    bare_e_symbol: bool = False,
) -> bool:
    """Return True if ``a_raw`` multiplies or divides literal zero by any variable in ``extra_vars`` (e.g. '0x', '0*a', '0/a')."""
    s = _strip_outer_latex(a_raw)
    if not s or s == "EMPTYSET":
        return False
    s = _convert_nested_abs(s)
    if bare_e_symbol:
        s = re.sub(r"(?<![A-Za-z_\\])e\s*\^", "(e)^", s)
    py_s = _school_python(s)
    if not py_s:
        return False
    try:
        tree = _school_tree(py_s)
    except Exception:
        return False

    call_funcs = {
        node.func
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    def _subtree_vars(node: ast.AST) -> set[str]:
        return {
            sub.id for sub in ast.walk(node) if isinstance(sub, ast.Name) and sub not in call_funcs
        }

    def _is_const_zero(node: ast.AST) -> bool:
        svars = _subtree_vars(node)
        if svars - {"pi", "E"}:
            return False
        try:
            import sympy as sp

            sym_val = _school_subtree(node, py_s, sp)
            return bool(sym_val is not None and (sym_val == 0 or _simplify_checked(sym_val) == 0))
        except Exception:
            return False

    for node in ast.walk(tree.body):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            if (_is_const_zero(node.left) and (_subtree_vars(node.right) & extra_vars)) or (
                _is_const_zero(node.right) and (_subtree_vars(node.left) & extra_vars)
            ):
                return True
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Pow)):
            if _is_const_zero(node.left) and (_subtree_vars(node.right) & extra_vars):
                return True
    return False


def _zero_equiv_blocked(
    e_raw: str,
    a_raw: str,
    sym_e: Any,
    sym_a: Any,
    *,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
    question: str = "",
) -> bool:
    """Return True if expected is 0 and actual introduces trailing unit/variable symbols (e.g. '0 cm', '0x')."""
    try:
        if sym_e is None or sym_a is None:
            return False
        e_is_zero = (
            sym_e == 0 or bool(getattr(sym_e, "is_zero", False)) or _simplify_checked(sym_e) == 0
        )
        a_is_zero = (
            sym_a == 0 or bool(getattr(sym_a, "is_zero", False)) or _simplify_checked(sym_a) == 0
        )
        if not (e_is_zero and a_is_zero):
            return False
        if getattr(sym_a, "free_symbols", set()) - getattr(sym_e, "free_symbols", set()):
            return True
        vars_e = _extract_raw_var_symbols(
            e_raw,
            allow_complex_i=allow_complex_i,
            bare_e_symbol=bare_e_symbol,
        )
        vars_a = _extract_raw_var_symbols(
            a_raw,
            allow_complex_i=allow_complex_i,
            bare_e_symbol=bare_e_symbol,
        )
        if vars_e is not None and vars_a is not None:
            extra_vars = vars_a - vars_e
            if extra_vars:
                q_vars = _extract_question_vars(question)
                if any(v not in q_vars for v in extra_vars):
                    return True
                if _has_zero_factor_on_extra_vars(a_raw, extra_vars, bare_e_symbol=bare_e_symbol):
                    return True
        return False
    except Exception:
        return False


_BRANCH_SEPS: tuple[str, ...] = (
    "或者",
    "以及",
    "或",
    "和",
    "与",
    "及",
    "且",
    "、",
    ",",
    "，",
    ";",
    "；",
    "or",
    "and",
    "&",
)
_BINDING_SEPS: tuple[str, ...] = (
    r"\\",
    "以及",
    "且",
    "和",
    "与",
    "及",
    "、",
    ",",
    "，",
    ";",
    "；",
    "and",
    "&",
)
_INTERVAL_SEPS: tuple[str, ...] = (
    r"\cup",
    "∪",
    "或者",
    "以及",
    "或",
    "和",
    "与",
    "及",
    "、",
    ",",
    "，",
    ";",
    "；",
    "or",
    "and",
    "&",
)
_SET_SEPS: tuple[str, ...] = ("、", "和", "与", ",", "，", ";", "；")


def _split_top_level(
    s: str, seps: tuple[str, ...], *, mix_brackets: bool = False, keep_empty: bool = False
) -> list[str]:
    """Split string on any top-level separator token outside (), [], {}.

    Pure ASCII alphabetic separators (such as ``"or"`` and ``"and"``) require
    non-alphabetic boundaries and match case-insensitively so words like
    ``floor`` or ``expand`` are never split.
    """
    out: list[str] = []
    depth_paren = depth_brack = depth_brace = 0
    mixed_depth = 0
    buf: list[str] = []
    i = 0
    n = len(s)
    sorted_seps = sorted(seps, key=len, reverse=True)
    while i < n:
        ch = s[i]
        if mix_brackets:
            if ch in "([{":
                mixed_depth += 1
            elif ch in ")]}" and mixed_depth > 0:
                mixed_depth -= 1
            at_top = mixed_depth == 0
        else:
            if ch == "(":
                depth_paren += 1
            elif ch == ")" and depth_paren > 0:
                depth_paren -= 1
            elif ch == "[":
                depth_brack += 1
            elif ch == "]" and depth_brack > 0:
                depth_brack -= 1
            elif ch == "{":
                depth_brace += 1
            elif ch == "}" and depth_brace > 0:
                depth_brace -= 1
            at_top = depth_paren == 0 and depth_brack == 0 and depth_brace == 0

        if at_top:
            matched_sep = None
            for sep in sorted_seps:
                sep_len = len(sep)
                if sep.isascii() and sep.isalpha():
                    if s[i : i + sep_len].lower() == sep.lower():
                        prev_alpha = i > 0 and s[i - 1].isalpha()
                        next_alpha = (i + sep_len) < n and s[i + sep_len].isalpha()
                        if not prev_alpha and not next_alpha:
                            matched_sep = sep
                            break
                elif s.startswith(sep, i):
                    matched_sep = sep
                    break
            if matched_sep is not None:
                part = "".join(buf).strip()
                if part or keep_empty:
                    out.append(part)
                buf = []
                i += len(matched_sep)
                continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail or keep_empty:
        out.append(tail)
    return out


def _interval_subject(raw: str) -> tuple[str, str]:
    s = _strip_outer_latex(raw)
    match = re.fullmatch(r"([a-zA-Z](?:_\d+)?)\s*(?:∈|\\in(?=EMPTYSET$|[^a-zA-Z]))\s*(.+)", s)
    return (match[1], match[2]) if match else ("", s)


def _parse_interval_union(
    raw: str,
    *,
    allow_complex_i: bool = False,
    conditions: _Domain | None = None,
) -> list[tuple[bool, Any, Any, bool]] | None:
    """Keep the written intervals separate for monotonicity and endpoint grading."""
    try:
        import sympy as sp
    except ImportError:
        return None
    s = _strip_outer_latex(raw)
    if s in ("EMPTYSET", "空集"):
        return []
    if len(s) > 4096:
        return None
    parts = _split_top_level(s, _INTERVAL_SEPS, mix_brackets=True, keep_empty=True)
    if not parts or len(parts) > 32:
        return None
    deadline = time.monotonic() + 0.25
    intervals: list[tuple[bool, Any, Any, bool]] = []
    required: _Domain = set()

    def endpoint(text: str) -> Any:
        if text in {"-oo", "-inf"}:
            return -sp.oo
        if text in {"oo", "+oo", "inf", "+inf"}:
            return sp.oo
        return _parse_safe_sympy(text, allow_complex_i=allow_complex_i, conditions=required)

    for p in parts:
        if time.monotonic() >= deadline or len(p) < 5 or p[0] not in "([" or p[-1] not in ")]":
            return None
        fields = _split_top_level(p[1:-1], (",", "，", ";", "；"), keep_empty=True)
        if len(fields) != 2 or not all(fields):
            return None
        lo, hi = map(endpoint, fields)
        if lo is None or hi is None or lo == sp.oo or hi == -sp.oo:
            return None
        lo_closed, hi_closed = p[0] == "[", p[-1] == "]"
        if (lo != -sp.oo and lo.is_real is False) or (hi != sp.oo and hi.is_real is False):
            return None
        if lo != -sp.oo and hi != sp.oo:
            # Union would silently discard a reversed or half-open empty interval.
            width = hi - lo
            if width.is_negative is True or (
                width.is_zero is True and not (lo_closed and hi_closed)
            ):
                return None
        intervals.append((lo_closed, lo, hi, hi_closed))

    if time.monotonic() >= deadline or len(required) > 64:
        return None
    if conditions is not None:
        conditions.update(required)
    elif required and all(not (lo.free_symbols | hi.free_symbols) for _, lo, hi, _ in intervals):
        if _domain_substitutions(sp.S.Zero, sp.S.Zero, set(), required, "", None) is None:
            return None
    return intervals


def _intervals_equiv(
    i1: list[tuple[bool, Any, Any, bool]], i2: list[tuple[bool, Any, Any, bool]]
) -> bool:
    if len(i1) != len(i2):
        return False
    used: set[int] = set()
    for lc1, lo1, hi1, hc1 in i1:
        matched = False
        for idx, (lc2, lo2, hi2, hc2) in enumerate(i2):
            if idx in used:
                continue
            if (
                lc1 == lc2
                and hc1 == hc2
                and (lo1 == lo2 or _sympy_equiv(lo1, lo2))
                and (hi1 == hi2 or _sympy_equiv(hi1, hi2))
            ):
                used.add(idx)
                matched = True
                break
        if not matched:
            return False
    return True


def _interval_zero_blocked(
    exp_norm: str,
    ans_norm: str,
    iv_e: list[tuple[bool, Any, Any, bool]],
    iv_a: list[tuple[bool, Any, Any, bool]],
    *,
    allow_complex_i: bool = False,
    question: str = "",
) -> bool:
    """Reject interval endpoints like `(0 cm, 1)` when expected endpoint is `0`."""
    has_zero_e = any(lo == 0 or hi == 0 for _, lo, hi, _ in iv_e)
    has_zero_a = any(lo == 0 or hi == 0 for _, lo, hi, _ in iv_a)
    if not (has_zero_e and has_zero_a):
        return False

    def _ep_raw_pairs(raw: str) -> list[str]:
        s = _strip_outer_latex(raw)
        out: list[str] = []
        for part in _split_top_level(s, _INTERVAL_SEPS, mix_brackets=True):
            part = part.strip()
            if len(part) >= 2 and part[0] in "([" and part[-1] in ")]":
                for ep in _split_top_level(part[1:-1], (",", "，", ";", "；")):
                    out.append(ep.strip())
        return out

    e_eps = _ep_raw_pairs(exp_norm)
    a_eps = _ep_raw_pairs(ans_norm)
    q_vars = _extract_question_vars(question)
    e_var_set: set[str] = set()
    for ep_s in e_eps:
        if ep_s in ("-oo", "-inf", "-∞", "oo", "+oo", "inf", "+inf", "∞"):
            continue
        vs = _extract_raw_var_symbols(ep_s, allow_complex_i=allow_complex_i)
        if vs:
            e_var_set.update(vs)
    for ep_s in a_eps:
        if ep_s in ("-oo", "-inf", "-∞", "oo", "+oo", "inf", "+inf", "∞"):
            continue
        vs = _extract_raw_var_symbols(ep_s, allow_complex_i=allow_complex_i)
        if not vs:
            continue
        extra = vs - e_var_set
        if extra:
            if any(v not in q_vars for v in extra):
                return True
            if _has_zero_factor_on_extra_vars(ep_s, extra):
                return True
    return False


def _parse_var_bindings_raw(
    raw: str,
    *,
    allow_complex: bool = False,
    bare_e_sym: bool = False,
    conditions: _Domain | None = None,
) -> dict[str, tuple[str, Any]] | None:
    """Parse system solution preserving variable bindings & raw strings: `x=3, y=2` -> {'x': ('3', 3), 'y': ('2', 2)}."""
    s = _strip_outer_latex(raw)
    s = re.sub(r"\\begin\{cases\}(.*?)\\end\{cases\}", r"\1", s)
    parts = _split_top_level(s, _BINDING_SEPS, keep_empty=True)
    if not 2 <= len(parts) <= 64 or not all(parts):
        return None
    bindings: dict[str, tuple[str, Any]] = {}
    for part in parts:
        m = re.fullmatch(r"([A-Za-z](?:_(?:\{\d+\}|\d+)|\d+)?)\s*=\s*(.+)", part.strip())
        if not m:
            return None
        var = m.group(1).replace("{", "").replace("}", "")
        if var in bindings:
            return None
        val_raw = m.group(2).strip()
        val = _parse_safe_sympy(
            val_raw, allow_complex_i=allow_complex, bare_e_symbol=bare_e_sym, conditions=conditions
        )
        if val is None:
            return None
        bindings[var] = (val_raw, val)
    if len(bindings) < 2:
        return None
    base_vars = {k.split("_")[0].rstrip("0123456789") for k in bindings}
    if len(base_vars) < 2:
        return None
    return bindings


def _parse_var_bindings(raw: str) -> dict[str, Any] | None:
    """Parse system solution preserving variable bindings: `x=3, y=2` -> {'x': 3, 'y': 2}."""
    parsed = _parse_var_bindings_raw(raw)
    if parsed is None:
        return None
    return {k: val for k, (_, val) in parsed.items()}


def _parse_braced_set_raw(
    raw: str,
    *,
    allow_complex: bool = False,
    bare_e_sym: bool = False,
    conditions: _Domain | None = None,
) -> list[tuple[str, Any]] | None:
    """Parse unordered braced set `{1, 2, -1}` or `\\{1, 2\\}`, preserving raw item text."""
    s = _strip_outer_latex(raw)
    m = re.fullmatch(r"\\?\{(.*?)\\?\}", s)
    if not m:
        return None
    inner = m.group(1).strip()
    if not inner:
        return []
    if "|" in inner or ":" in inner:
        return None
    items = _split_top_level(inner, _SET_SEPS, keep_empty=True)
    if len(items) > 64 or not all(items):
        return None
    vals: list[tuple[str, Any]] = []
    for it in items:
        it_s = it.strip()
        v = _parse_safe_sympy(
            it_s, allow_complex_i=allow_complex, bare_e_symbol=bare_e_sym, conditions=conditions
        )
        if v is None:
            return None
        vals.append((it_s, v))
    return vals


def _parse_braced_set(raw: str) -> list[Any] | None:
    """Parse unordered braced set `{1, 2, -1}` or `\\{1, 2\\}`."""
    parsed = _parse_braced_set_raw(raw)
    if parsed is None:
        return None
    return [val for _, val in parsed]


def _sets_equiv(s1: list[Any], s2: list[Any]) -> bool:
    if len(s1) != len(s2) or len(s1) > 64:
        return False
    deadline = time.monotonic() + 0.25
    used: set[int] = set()
    for v1 in s1:
        found = False
        for j, v2 in enumerate(s2):
            if time.monotonic() >= deadline:
                return False
            if j not in used and _sympy_equiv(v1, v2):
                used.add(j)
                found = True
                break
        if not found:
            return False
    return True


def _raw_sets_equiv(
    s1: list[tuple[str, Any]],
    s2: list[tuple[str, Any]],
    *,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
    question: str = "",
) -> bool:
    if len(s1) != len(s2) or len(s1) > 64:
        return False
    deadline = time.monotonic() + 0.25
    used: set[int] = set()
    for r1, v1 in s1:
        found = False
        for j, (r2, v2) in enumerate(s2):
            if time.monotonic() >= deadline:
                return False
            if (
                j not in used
                and not _zero_equiv_blocked(
                    r1,
                    r2,
                    v1,
                    v2,
                    allow_complex_i=allow_complex_i,
                    bare_e_symbol=bare_e_symbol,
                    question=question,
                )
                and _sympy_equiv(v1, v2)
            ):
                used.add(j)
                found = True
                break
        if not found:
            return False
    return True


def _expand_pm_scalar_branches(s: str) -> list[str] | None:
    """Expand top-level `±` / `\\pm` expressions (e.g. `±3`, `x = \\pm 3`, `1 ± sqrt(2)`) into two branches."""
    core = s.strip()
    m_lhs = re.fullmatch(r"[A-Za-z](?:_(?:\{\d+\}|\d+)|\d+)?\s*=\s*(.+)", core)
    if m_lhs:
        core = m_lhs.group(1).strip()
    if not ("±" in core or r"\pm" in core):
        return None
    parts = _split_top_level(core, (r"\pm", "±"))
    stripped_core = core.lstrip()
    if stripped_core.startswith("±") or stripped_core.startswith(r"\pm"):
        rhs = (
            stripped_core[1:].strip()
            if stripped_core.startswith("±")
            else stripped_core[3:].strip()
        )
        if rhs and "±" not in rhs and r"\pm" not in rhs:
            return [rhs, f"-({rhs})"]
        return None
    if len(parts) == 2 and all(parts):
        a_part, b_part = parts[0].strip(), parts[1].strip()
        if (
            "±" not in a_part
            and r"\pm" not in a_part
            and "±" not in b_part
            and r"\pm" not in b_part
        ):
            return [f"({a_part}) + ({b_part})", f"({a_part}) - ({b_part})"]
    return None


def _split_solution_branches(raw: str, *, targets: set[str] | None = None) -> list[str] | None:
    """Split roots without conflating different variables or repeated indices."""
    s = _strip_outer_latex(raw)
    parts = _split_top_level(s, _BRANCH_SEPS, keep_empty=True)
    if not parts or not all(parts) or len(parts) > 64:
        return None
    if _parse_var_bindings(raw) is not None or _parse_interval_union(raw) is not None:
        return None
    names: set[str] = set()
    indices: set[int] = set()
    cleaned: list[str] = []
    for item in parts:
        m = re.fullmatch(r"([A-Za-z])(?:_(?:\{(\d+)\}|(\d+))|(\d+))?\s*=\s*(.+)", item)
        if m:
            names.add(m[1])
            index = m[2] or m[3] or m[4]
            if len(names) > 1:
                return None
            if index is not None:
                if len(index) > 9 or int(index) in indices:
                    return None
                indices.add(int(index))
            item = m[5].strip()
        cleaned.extend(_expand_pm_scalar_branches(item) or [item])
        if len(cleaned) > 64:
            return None
    if len(cleaned) < 2:
        return None
    if targets is not None:
        targets.update(names)
    return cleaned


_INEQ_OP_RE = re.compile(r"(!=|<=|>=|<|>)")
_InequalityAtom = tuple[Any, str, Any, Any]


def _parse_inequality_atoms(
    raw: str,
    *,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
    conditions: _Domain | None = None,
    deadline: float | None = None,
) -> list[_InequalityAtom] | None:
    """Parse single, chained, or conjunctive inequalities into residual, operator and oriented operands."""
    s = _strip_outer_latex(raw)
    if not s or not _INEQ_OP_RE.search(s):
        return None
    if len(_INEQ_OP_RE.findall(s)) > 64:
        return None
    if deadline is None:
        deadline = time.monotonic() + 0.25
    clauses = _split_top_level(
        s, ("且", "和", "与", ",", "，", ";", "；", "and", "&"), keep_empty=True
    )
    if not clauses:
        return None
    atoms: list[_InequalityAtom] = []
    for clause in clauses:
        toks = _INEQ_OP_RE.split(clause.strip())
        if len(toks) < 3 or len(toks) % 2 == 0:
            return None
        exprs: list[Any] = []
        for idx in range(0, len(toks), 2):
            if time.monotonic() >= deadline:
                return None
            e = _parse_safe_sympy(
                toks[idx].strip(),
                allow_complex_i=allow_complex_i,
                bare_e_symbol=bare_e_symbol,
                conditions=conditions,
            )
            if e is None:
                return None
            exprs.append(e)
        ops = [toks[idx] for idx in range(1, len(toks), 2)]
        for i_op, op in enumerate(ops):
            lhs_e, rhs_e = exprs[i_op], exprs[i_op + 1]
            if op in {"<", "<="}:
                lhs_e, rhs_e = rhs_e, lhs_e
                op = ">" if op == "<" else ">="
            atoms.append((lhs_e - rhs_e, op, lhs_e, rhs_e))
    return atoms if atoms else None


def _inequality_atoms_equiv(
    a1: _InequalityAtom,
    a2: _InequalityAtom,
) -> bool:
    d1, s1, hi1, lo1 = a1
    d2, s2, hi2, lo2 = a2
    if s1 != s2:
        return False
    if not d1.free_symbols and not d2.free_symbols:
        return (_sympy_equiv(hi1, hi2) and _sympy_equiv(lo1, lo2)) or (
            s1 == "!=" and _sympy_equiv(hi1, lo2) and _sympy_equiv(lo1, hi2)
        )
    if d1.free_symbols != d2.free_symbols:
        return False
    try:
        if _est_terms(d1) * _est_terms(d2) > _MUL_TERM_CAP:
            return False
        # Removing a positive rational content cannot reverse an inequality.
        # Keep the sign in the primitive part and avoid a cold simplify call.
        if d1 == d2:
            return True
        c1, p1 = d1.as_content_primitive()
        c2, p2 = d2.as_content_primitive()
        if (p1 == p2 or (s1 == "!=" and p1 == -p2)) and c1.is_positive and c2.is_positive:
            return True
        # Distinct primitive affine forms over Q cannot be positive
        # multiples. Reject these before trying the next disjunction.
        if all(
            (monomial == 1 or monomial.is_Symbol) and coeff.is_Rational
            for poly in (p1, p2)
            for monomial, coeff in poly.as_coefficients_dict().items()
        ):
            return False
        sd1 = _simplify_checked(d1)
        sd2 = _simplify_checked(d2)
        if sd1 == 0 or sd2 == 0:
            return False
        ratio = _simplify_checked(sd2 / sd1)
        return bool(
            ratio.is_number
            and ratio.is_finite is True
            and (ratio.is_positive is True or (s1 == "!=" and ratio.is_negative is True))
        )
    except Exception:
        return False


_InequalityBranch = tuple[list[_InequalityAtom], _Domain]


def _same_inequality_branch(
    expected: _InequalityBranch,
    submitted: _InequalityBranch,
    question: str,
    context: dict[str, Any] | None,
    deadline: float,
) -> bool:
    ae, exp_domain = expected
    aa, ans_domain = submitted
    if len(ae) != len(aa):
        return False
    if exp_domain or ans_domain:
        # The chain has a shared domain. Both deleting and introducing a
        # denominator can change its solution set before residual comparison.
        try:
            import sympy as sp

            e = sp.Tuple(*(item[0] for item in ae))
            a = sp.Tuple(*(item[0] for item in aa))
            substitutions = _domain_substitutions(e, a, exp_domain, ans_domain, question, context)
            if (
                substitutions is None
                or _domain_substitutions(a, e, ans_domain, exp_domain, question, context) is None
            ):
                return False
            if substitutions:

                def apply(atoms):
                    return [
                        (
                            d.xreplace(substitutions),
                            operator,
                            hi.xreplace(substitutions),
                            lo.xreplace(substitutions),
                        )
                        for d, operator, hi, lo in atoms
                    ]

                ae, aa = apply(ae), apply(aa)
        except Exception:
            return False
    used: set[int] = set()
    for item_e in ae:
        for j, item_a in enumerate(aa):
            if time.monotonic() >= deadline:
                return False
            if j not in used and _inequality_atoms_equiv(item_e, item_a):
                used.add(j)
                break
        else:
            return False
    return time.monotonic() < deadline


def _inequalities_equiv(
    exp_norm: str,
    ans_norm: str,
    *,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
    question: str = "",
    context: dict[str, Any] | None = None,
) -> bool | None:
    deadline = time.monotonic() + 0.25
    seps = ("或", "or", "∨", r"\lor", r"\vee")
    left = _split_top_level(exp_norm, seps, keep_empty=True)
    right = _split_top_level(ans_norm, seps, keep_empty=True)
    if not 1 <= len(left) == len(right) <= 32 or any(
        len(_INEQ_OP_RE.findall(raw)) > 64 for raw in (exp_norm, ans_norm)
    ):
        return False

    def parse(parts: list[str]) -> list[_InequalityBranch] | None:
        out = []
        for part in parts:
            if not part.strip() or time.monotonic() >= deadline:
                return None
            domain: _Domain = set()
            atoms = _parse_inequality_atoms(
                part,
                allow_complex_i=allow_complex_i,
                bare_e_symbol=bare_e_symbol,
                conditions=domain,
                deadline=deadline,
            )
            if not atoms:
                return None
            out.append((atoms, domain))
        return out

    expected, submitted = parse(left), parse(right)
    if time.monotonic() >= deadline:
        return False
    if expected is None or submitted is None:
        return False if len(left) > 1 else None
    # Within a branch, all conditions share a domain. Across a disjunction
    # each branch retains only its own exclusions.
    for branch in expected:
        for i, other in enumerate(submitted):
            if time.monotonic() >= deadline:
                return False
            if _same_inequality_branch(branch, other, question, context, deadline):
                submitted.pop(i)
                break
        else:
            return False
    return not submitted and time.monotonic() < deadline


def _count_nontrivial_factors(
    expr_str: str, *, allow_complex_i: bool = False
) -> tuple[Any, int] | None:
    try:
        import sympy as sp
    except Exception:
        return None
    e = _parse_safe_sympy(expr_str, allow_complex_i=allow_complex_i)
    if e is None:
        return None
    if isinstance(e, sp.Mul):
        cnt = 0
        for arg in e.args:
            if isinstance(arg, sp.Pow):
                cnt += int(arg.exp) if arg.exp.is_Integer and arg.exp > 0 else 1
            elif not arg.is_number or abs(arg) != 1:
                cnt += 1
        return e, cnt
    if isinstance(e, sp.Pow) and e.exp.is_Integer and e.exp > 0:
        return e, int(e.exp)
    return e, 1


def _analyze_ast_factors(expr_str: str) -> tuple[bool, int, int] | None:
    """Inspect raw AST before SymPy auto-distributes integer constants over Add."""
    try:
        import sympy as sp
    except Exception:
        return None
    py_s = _school_python(_convert_nested_abs(_strip_outer_latex(expr_str)))
    if not py_s:
        return None
    try:
        tree = _school_tree(py_s)
    except Exception:
        return None

    top = tree.body
    while isinstance(top, ast.UnaryOp) and isinstance(top.op, (ast.UAdd, ast.USub)):
        top = top.operand
    is_top_sum = isinstance(top, ast.BinOp) and isinstance(top.op, (ast.Add, ast.Sub))

    def _split_mult(node: ast.AST) -> list[tuple[ast.AST, int]]:
        while isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            node = node.operand
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            return _split_mult(node.left) + _split_mult(node.right)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            try:
                den_sym = _school_subtree(node.right, py_s, sp)
            except Exception:
                den_sym = None
            if den_sym is not None and den_sym.is_number and den_sym != 0:
                return _split_mult(node.left) + [
                    (ast.BinOp(left=ast.Constant(value=1), op=ast.Div(), right=node.right), 1)
                ]
        if (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, ast.Pow)
            and isinstance(node.right, ast.Constant)
            and isinstance(node.right.value, int)
            and node.right.value > 0
        ):
            exp_val = int(node.right.value)
            return [(sub_n, mult * exp_val) for sub_n, mult in _split_mult(node.left)]
        return [(node, 1)]

    has_const_factor = False
    poly_count = 0
    reducible_count = 0
    for sub_node, mult in _split_mult(top):
        try:
            sub_sym = _school_subtree(sub_node, py_s, sp)
        except Exception:
            sub_sym = None
        if sub_sym is None:
            poly_count += mult
            continue
        if sub_sym.is_number:
            try:
                if abs(sub_sym) != 1:
                    has_const_factor = True
            except Exception:
                has_const_factor = True
            continue
        poly_count += mult
        try:
            coeff, flist = sp.factor_list(sp.nsimplify(sub_sym))
            total_mult = sum(m for _, m in flist)
            is_red = (
                total_mult > 1
                or (coeff.is_Integer and abs(int(coeff)) > 1)
                or (coeff.is_Rational and not coeff.is_Integer)
            )
            if is_red:
                reducible_count += 1
        except Exception:
            pass

    total_factors = (1 if has_const_factor else 0) + poly_count
    return is_top_sum, total_factors, reducible_count


def _is_factor_incomplete(exp_raw_str: str, ans_raw_str: str) -> bool:
    """Return True if expected is factored further than student's algebraically equivalent answer."""
    try:
        import sympy as sp
    except Exception:
        return False
    fe = _count_nontrivial_factors(exp_raw_str)
    fa = _count_nontrivial_factors(ans_raw_str)
    if fe is None or fa is None or not _sympy_equiv(fe[0], fa[0]):
        return False

    ast_e = _analyze_ast_factors(exp_raw_str)
    ast_a = _analyze_ast_factors(ans_raw_str)
    if ast_e is not None and ast_a is not None:
        exp_top_sum, exp_total, exp_red = ast_e
        ans_top_sum, ans_total, ans_red = ast_a
        if ans_top_sum and not exp_top_sum:
            return True
        if ans_red > exp_red:
            return True
        if ans_total < exp_total:
            return True

    if fa[1] < fe[1]:
        return True

    # Check recursive factorability: e.g., x*(x^2-4*x+4) vs x*(x-2)^2 or unpulled integer GCF 2*(x+1) vs (2*x+2)
    def _factor_complexity(expr_s: str) -> tuple[int, int]:
        e = _parse_safe_sympy(expr_s)
        if e is None:
            return (0, 0)
        reducible = 0
        max_comp = 0
        args = e.args if isinstance(e, sp.Mul) else (e,)
        for arg in args:
            base = arg.base if isinstance(arg, sp.Pow) else arg
            if base.is_number:
                continue
            try:
                coeff, flist = sp.factor_list(base)
                total_mult = sum(m for _, m in flist)
                if total_mult > 1 or (abs(int(coeff)) > 1 if coeff.is_Integer else False):
                    reducible += 1
                max_comp = max(max_comp, total_mult)
            except Exception:
                pass
        return (reducible, max_comp)

    ca_red, _ = _factor_complexity(ans_raw_str)
    ce_red, _ = _factor_complexity(exp_raw_str)
    if ca_red > ce_red:
        return True
    return False


_J_MATH_CHECKER_TO_CODE: dict[str, str] = {
    "check_abs_branches": "jm_abs_neg_sign_drop",
    "check_angle_dms_calc": "jm_geom_angle_cong_err",
    "check_circle_angle": "jm_circle_tangent_angle",
    "check_coord_stat": "jm_coord_sym_stat_err",
    "check_denom_nonzero": "jm_rational_eq_extraneous",
    "check_domain_guard": "jm_frac_zero_cond_miss",
    "check_empty_set_case": "jm_ineq_set_union_swap",
    "check_exponent_laws": "jm_pow_add_vs_mul",
    "check_factor_complete": "jm_factor_incomplete",
    "check_frac_addition": "jm_fraction_add_denom",
    "check_frac_ops": "jm_frac_div_no_flip",
    "check_freshman_dream": "jm_freshman_dream_sq",
    "check_geom_proof_chain": "jm_geom_angle_cong_err",
    "check_illegal_cancel": "jm_cancel_summand",
    "check_implication_dir": "jm_geom_angle_cong_err",
    "check_ineq_flip": "jm_ineq_neg_no_flip",
    "check_ineq_system": "jm_ineq_set_union_swap",
    "check_inv_prop_area": "jm_coord_sym_stat_err",
    "check_like_terms": "jm_combine_unlike_terms",
    "check_line_params": "jm_linear_slope_int_swap",
    "check_linear_solve": "jm_transposition_no_flip",
    "check_linear_system": "jm_linear_sys_elim_err",
    "check_neg_order": "jm_neg_num_order",
    "check_pythagoras": "jm_pythagoras_hyp_swap",
    "check_quad_degenerate": "jm_quad_leading_zero",
    "check_quad_interval": "jm_quad_interval_vertex",
    "check_quad_vertex": "jm_quad_vertex_shift_opp",
    "check_radical_simplest": "jm_sqrt_drop_abs",
    "check_right_trig": "jm_trig_ratio_sides_swap",
    "check_sign_flip": "jm_paren_minus_partial",
    "check_similarity_scale": "jm_similarity_ratio_sq",
    "check_solid_net_view": "jm_geom_angle_cong_err",
    "check_sqrt_square_abs": "jm_sqrt_drop_abs",
    "check_triangle_cong": "jm_geom_angle_cong_err",
    "check_vieta_delta": "jm_vieta_sign_error",
}


def _pick_jmath_code(preferred: str, fallback: str) -> str:
    try:
        from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY

        if preferred in MISCONCEPTION_TAXONOMY:
            return preferred
    except Exception:
        pass
    return fallback


def _default_error_code(bare_checker: str, subject_id: str) -> str:
    if subject_id == "j_math":
        return _J_MATH_CHECKER_TO_CODE.get(bare_checker, "jm_transposition_no_flip")
    if bare_checker in _CHECKER_TO_PRIMARY_CODE:
        return _CHECKER_TO_PRIMARY_CODE[bare_checker]
    return "hm_deriv_sign_not_checked"


def _make_math_fail(
    code: str, details: str, *, subject_id: str, bare_checker: str, zh: bool
) -> StemVerifyResult:
    if subject_id == "j_math" and not code.startswith("jm_"):
        code = _J_MATH_CHECKER_TO_CODE.get(bare_checker, "jm_transposition_no_flip")
    elif subject_id == "h_math" and code.startswith("jm_"):
        code = _CHECKER_TO_PRIMARY_CODE.get(bare_checker, "hm_deriv_sign_not_checked")
        if code.startswith("jm_"):
            code = "formula_misapplied"
    return _sv_fail(code, details=details, zh=zh)


def _norm_kv_key(k: str) -> str:
    s = _strip_outer_latex(k).replace(" ", "")
    s = s.replace("\\Delta", "Delta").replace("Δ", "Delta")
    s = s.replace("·", "*").replace("\\cdot", "*")
    s = re.sub(r"_(\d+)", r"\1", s)
    return s


def _parse_kv_value(
    raw_val: str,
    *,
    allow_complex: bool = False,
    bare_e_sym: bool = False,
    conditions: _Domain | None = None,
) -> tuple[str, Any, Any] | None:
    s = _strip_outer_latex(raw_val).strip()
    if not s:
        return None
    if "@" in s:
        v_part, p_part = s.split("@", 1)
        ve = _parse_safe_sympy(
            v_part, allow_complex_i=allow_complex, bare_e_symbol=bare_e_sym, conditions=conditions
        )
        pe = _parse_safe_sympy(
            p_part, allow_complex_i=allow_complex, bare_e_symbol=bare_e_sym, conditions=conditions
        )
        if ve is None or pe is None:
            return None
        return ("at", (ve, pe), (v_part.strip(), p_part.strip()))
    cm = re.fullmatch(r"\(([^()]+)\)", s)
    if cm:
        parts = _split_top_level(cm.group(1), (",", "，"), keep_empty=True)
        if len(parts) > 64 or not all(parts):
            return None
        if len(parts) >= 2:
            vals = [
                _parse_safe_sympy(
                    p,
                    allow_complex_i=allow_complex,
                    bare_e_symbol=bare_e_sym,
                    conditions=conditions,
                )
                for p in parts
            ]
            if all(v is not None for v in vals):
                return ("tuple", vals, [p.strip() for p in parts])
    sv = _parse_safe_sympy(
        s, allow_complex_i=allow_complex, bare_e_symbol=bare_e_sym, conditions=conditions
    )
    if sv is not None:
        return ("sym", sv, s)
    return None


def _kv_values_equiv(
    v1: tuple[Any, ...],
    v2: tuple[Any, ...],
    *,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
    question: str = "",
) -> bool:
    if v1[0] != v2[0]:
        return False
    r1 = v1[2] if len(v1) > 2 else None
    r2 = v2[2] if len(v2) > 2 else None
    if v1[0] == "at":
        if (
            r1 is not None
            and r2 is not None
            and (
                _zero_equiv_blocked(
                    r1[0],
                    r2[0],
                    v1[1][0],
                    v2[1][0],
                    allow_complex_i=allow_complex_i,
                    bare_e_symbol=bare_e_symbol,
                    question=question,
                )
                or _zero_equiv_blocked(
                    r1[1],
                    r2[1],
                    v1[1][1],
                    v2[1][1],
                    allow_complex_i=allow_complex_i,
                    bare_e_symbol=bare_e_symbol,
                    question=question,
                )
            )
        ):
            return False
        return _sympy_equiv(v1[1][0], v2[1][0]) and _sympy_equiv(v1[1][1], v2[1][1])
    if v1[0] == "tuple":
        if len(v1[1]) != len(v2[1]):
            return False
        if (
            r1 is not None
            and r2 is not None
            and any(
                _zero_equiv_blocked(
                    ra,
                    rb,
                    a,
                    b,
                    allow_complex_i=allow_complex_i,
                    bare_e_symbol=bare_e_symbol,
                    question=question,
                )
                for ra, rb, a, b in zip(r1, r2, v1[1], v2[1])
            )
        ):
            return False
        return all(_sympy_equiv(a, b) for a, b in zip(v1[1], v2[1]))
    if (
        r1 is not None
        and r2 is not None
        and _zero_equiv_blocked(
            r1,
            r2,
            v1[1],
            v2[1],
            allow_complex_i=allow_complex_i,
            bare_e_symbol=bare_e_symbol,
            question=question,
        )
    ):
        return False
    return _sympy_equiv(v1[1], v2[1])


def _parse_general_kv_bindings(
    raw: str,
    *,
    allow_complex: bool = False,
    bare_e_sym: bool = False,
    conditions: _Domain | None = None,
) -> dict[str, tuple[Any, ...]] | None:
    """Parse strict multi-key bindings (e.g. Delta=17, x1+x2=5, x1*x2=2 or min=0@3, max=8@5),
    leaving unordered single-variable root tuples (`x_1=1, x_2=2`) to `_split_solution_branches`."""
    s = _strip_outer_latex(raw)
    s = re.sub(r"\\begin\{cases\}(.*?)\\end\{cases\}", r"\1", s)
    parts = _split_top_level(s, _BINDING_SEPS, keep_empty=True)
    if not 2 <= len(parts) <= 64 or not all(parts):
        return None
    kv_list: list[tuple[str, tuple[Any, ...]]] = []
    raw_keys: list[str] = []
    for part in parts:
        if "=" not in part:
            return None
        k_part, v_part = part.split("=", 1)
        k_norm = _norm_kv_key(k_part)
        if not k_norm or not re.fullmatch(r"[A-Za-z0-9_+*/^-]+", k_norm):
            return None
        val_parsed = _parse_kv_value(
            v_part, allow_complex=allow_complex, bare_e_sym=bare_e_sym, conditions=conditions
        )
        if val_parsed is None:
            return None
        raw_keys.append(k_norm)
        kv_list.append((k_norm, val_parsed))
    # If every key is an indexed root like x1, x2 (single base letter + digits), treat as unordered root set
    if (
        all(re.fullmatch(r"[A-Za-z]\d+", k) for k in raw_keys)
        and len({k[0] for k in raw_keys}) == 1
    ):
        return None
    if len({k for k, _ in kv_list}) != len(kv_list):
        return None
    return dict(kv_list)


def _try_parse_json_obj(raw: str) -> dict[str, Any] | None:
    s = str(raw or "").strip()
    if not (s.startswith("{") and s.endswith("}")):
        return None
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _verify_geom_proof_chain(
    exp_raw: str,
    ans_raw: str,
    *,
    bare_checker: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    """Verify geometric proof chain, vertex correspondence bijection, theorem legality (reject SSA/ASS)."""
    e_obj = _try_parse_json_obj(exp_raw)
    a_obj = _try_parse_json_obj(ans_raw)

    illegal_re = re.compile(r"\b(?:SSA|ASS)\b", re.IGNORECASE)
    if illegal_re.search(ans_raw):
        return _make_math_fail(
            "jm_geom_angle_cong_err",
            "不能用 SSA（边边角）判定两个三角形全等。"
            if zh
            else "SSA is invalid for triangle congruence.",
            subject_id=subject_id,
            bare_checker=bare_checker,
            zh=zh,
        )

    def _check_vertex_map(t1_e: str, t2_e: str, t1_a: str, t2_a: str) -> bool:
        s1e = re.sub(r"[^A-Za-z0-9']", "", t1_e or "").upper()
        s2e = re.sub(r"[^A-Za-z0-9']", "", t2_e or "").upper()
        s1a = re.sub(r"[^A-Za-z0-9']", "", t1_a or "").upper()
        s2a = re.sub(r"[^A-Za-z0-9']", "", t2_a or "").upper()
        if not s1e or len(s1e) != len(s2e) or len(s1a) != len(s2a) or len(s1e) != len(s1a):
            return False
        map_e = dict(zip(s1e, s2e))
        map_a = dict(zip(s1a, s2a))
        if map_e == map_a:
            return True
        rev_e = dict(zip(s2e, s1e))
        return rev_e == map_a

    if e_obj is not None or a_obj is not None:
        if e_obj is None or a_obj is None:
            return _make_math_fail(
                "jm_geom_angle_cong_err",
                "几何证明结构化作答格式不匹配。" if zh else "Geometry proof payload mismatch.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
        th_a = (
            str(a_obj.get("theorem") or a_obj.get("criterion") or a_obj.get("reason") or "")
            .strip()
            .upper()
        )
        if th_a in ("SSA", "ASS"):
            return _make_math_fail(
                "jm_geom_angle_cong_err",
                "不能用 SSA（边边角）判定全等。"
                if zh
                else "SSA is not a valid congruence criterion.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
        th_e = (
            str(e_obj.get("theorem") or e_obj.get("criterion") or e_obj.get("reason") or "")
            .strip()
            .upper()
        )
        allowed_th = {
            str(x).strip().upper() for x in (e_obj.get("allowed_theorems") or []) if str(x).strip()
        }
        if th_e:
            allowed_th.add(th_e)
        if allowed_th and th_a and th_a not in allowed_th:
            return _make_math_fail(
                "jm_geom_angle_cong_err",
                f"判定定理不正确（使用 {th_a}，应为 {'/'.join(sorted(allowed_th))}）。"
                if zh
                else "Incorrect congruence/similarity theorem.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
        # Vertex correspondence
        e_tri1 = e_obj.get("tri1") or (
            e_obj.get("congruence")[0]
            if isinstance(e_obj.get("congruence"), list) and len(e_obj.get("congruence")) == 2
            else ""
        )
        e_tri2 = e_obj.get("tri2") or (
            e_obj.get("congruence")[1]
            if isinstance(e_obj.get("congruence"), list) and len(e_obj.get("congruence")) == 2
            else ""
        )
        a_tri1 = a_obj.get("tri1") or (
            a_obj.get("congruence")[0]
            if isinstance(a_obj.get("congruence"), list) and len(a_obj.get("congruence")) == 2
            else ""
        )
        a_tri2 = a_obj.get("tri2") or (
            a_obj.get("congruence")[1]
            if isinstance(a_obj.get("congruence"), list) and len(a_obj.get("congruence")) == 2
            else ""
        )
        if e_tri1 and e_tri2:
            if not (
                a_tri1
                and a_tri2
                and _check_vertex_map(str(e_tri1), str(e_tri2), str(a_tri1), str(a_tri2))
            ):
                return _make_math_fail(
                    "jm_geom_angle_cong_err",
                    "对应顶点顺序不匹配（全等/相似顶点必须一一对应）。"
                    if zh
                    else "Triangle vertex correspondence mismatch.",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
        # Auxiliary line
        e_aux = str(e_obj.get("aux_line") or "").strip().upper()
        if e_aux:
            a_aux = str(a_obj.get("aux_line") or "").strip().upper()
            e_seg = re.sub(r"[^A-Z0-9]", "", e_aux)
            a_seg = re.sub(r"[^A-Z0-9]", "", a_aux)
            if not a_seg or (a_seg != e_seg and a_seg != e_seg[::-1]):
                return _make_math_fail(
                    "jm_geom_angle_cong_err",
                    "辅助线构造不一致。" if zh else "Auxiliary line mismatch.",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
        # Proof steps chain
        e_steps = e_obj.get("steps")
        a_steps = a_obj.get("steps")
        if isinstance(e_steps, list) and e_steps:
            if not isinstance(a_steps, list) or not a_steps:
                return _make_math_fail(
                    "jm_geom_angle_cong_err",
                    "缺少完整几何证明步骤链。" if zh else "Missing geometry proof steps.",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
            blob_a = " ".join(str(x) for x in a_steps).upper()
            if illegal_re.search(blob_a):
                return _make_math_fail(
                    "jm_geom_angle_cong_err",
                    "证明步骤中使用了无效定理 SSA。" if zh else "Illegal SSA step in proof chain.",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
            _rel_re = re.compile(r"[=≌≅∽~∥⊥<>≠]|平分|垂直|中点|直角|公共")
            _thm_only_re = re.compile(r"^(?:SSS|SAS|ASA|AAS|HL|AA)(?:全等|相似)?$", re.IGNORECASE)
            has_core_e = any(
                _rel_re.search(str(s)) or not _thm_only_re.match(re.sub(r"\s+", "", str(s)))
                for s in e_steps
            )
            core_e_steps = (
                [
                    s
                    for s in e_steps
                    if _rel_re.search(str(s)) or not _thm_only_re.match(re.sub(r"\s+", "", str(s)))
                ]
                if has_core_e
                else list(e_steps)
            )
            core_a_steps = (
                [
                    s
                    for s in a_steps
                    if _rel_re.search(str(s)) or not _thm_only_re.match(re.sub(r"\s+", "", str(s)))
                ]
                if has_core_e
                else list(a_steps)
            )
            distinct_a_steps = {
                re.sub(r"\s+", "", str(s)).upper() for s in core_a_steps if str(s).strip()
            }
            if len(core_a_steps) < len(core_e_steps) or len(distinct_a_steps) < len(core_e_steps):
                return _make_math_fail(
                    "jm_geom_angle_cong_err",
                    "几何证明步骤跳步或不完整。" if zh else "Incomplete geometry proof chain.",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
        return _sv_ok("几何对应顶点、判定定理及证明链均合法一致。", exp_raw, ans_raw)

    # Plain-text congruence / similarity format e.g. "△ABC ≌ △DEF (SAS)"
    tri_re = re.compile(
        r"(?:△|\\triangle|三角形)\s*([A-Za-z]{3})\s*(?:≌|≅|\\cong|∽|~|\\sim)\s*(?:△|\\triangle|三角形)?\s*([A-Za-z]{3})"
    )
    me = tri_re.search(exp_raw)
    ma = tri_re.search(ans_raw)
    if me and ma:
        if not _check_vertex_map(me.group(1), me.group(2), ma.group(1), ma.group(2)):
            return _make_math_fail(
                "jm_geom_angle_cong_err",
                "三角形对应顶点顺序不一致。" if zh else "Triangle vertex correspondence mismatch.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
        th_re = re.compile(r"\b(SSS|SAS|ASA|AAS|HL|AA)\b", re.IGNORECASE)
        the = {m.upper() for m in th_re.findall(exp_raw)}
        tha = {m.upper() for m in th_re.findall(ans_raw)}
        if the and tha and the != tha:
            return _make_math_fail(
                "jm_geom_angle_cong_err",
                "三角形判定依据不一致。" if zh else "Triangle theorem mismatch.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
        return _sv_ok("几何对应顶点与判定依据一致。", exp_raw, ans_raw)
    return None


def _fold_cube_net_opposites(net: list[list[Any]]) -> set[frozenset[str]] | None:
    """Fold a 2D 6-cell cube net grid via 3D orientation propagation to find 3 opposite-face pairs."""
    cells: dict[tuple[int, int], str] = {}
    for r, row in enumerate(net):
        if not isinstance(row, list):
            return None
        for c, val in enumerate(row):
            if val is not None and str(val).strip() not in ("", "0", ".", "_"):
                cells[(r, c)] = str(val).strip()
    if len(cells) != 6:
        return None

    def _cross(a: tuple[int, int, int], b: tuple[int, int, int]) -> tuple[int, int, int]:
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    start = next(iter(cells))
    normals: dict[tuple[int, int], tuple[int, int, int]] = {start: (0, 0, 1)}
    # Local basis (n, right_vec, down_vec)
    frames: dict[
        tuple[int, int], tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]
    ] = {start: ((0, 0, 1), (1, 0, 0), (0, -1, 0))}
    queue = [start]
    while queue:
        r, c = queue.pop(0)
        n, rvec, dvec = frames[(r, c)]
        # Move right (0, +1): new normal = rvec, new rvec = -n, new dvec = dvec
        # Move left (0, -1): new normal = -rvec, new rvec = n, new dvec = dvec
        # Move down (+1, 0): new normal = dvec, new rvec = rvec, new dvec = -n
        # Move up (-1, 0): new normal = -dvec, new rvec = rvec, new dvec = n
        neighbors = [
            ((r, c + 1), (rvec, (-n[0], -n[1], -n[2]), dvec)),
            ((r, c - 1), ((-rvec[0], -rvec[1], -rvec[2]), n, dvec)),
            ((r + 1, c), (dvec, rvec, (-n[0], -n[1], -n[2]))),
            ((r - 1, c), ((-dvec[0], -dvec[1], -dvec[2]), rvec, n)),
        ]
        for pos, fr in neighbors:
            if pos in cells and pos not in normals:
                normals[pos] = fr[0]
                frames[pos] = fr
                queue.append(pos)
    if len(normals) != 6 or len(set(normals.values())) != 6:
        return None
    by_norm = {norm: cells[pos] for pos, norm in normals.items()}
    pairs: set[frozenset[str]] = set()
    for norm, lbl in by_norm.items():
        opp = by_norm.get((-norm[0], -norm[1], -norm[2]))
        if opp is None:
            return None
        pairs.add(frozenset({lbl, opp}))
    return pairs


def _height_matrix_projections(
    mat: list[list[int]],
) -> tuple[list[int], list[int], list[list[int]]] | None:
    if not mat or not isinstance(mat, list) or not all(isinstance(r, list) and r for r in mat):
        return None
    cols = len(mat[0])
    if any(len(r) != cols for r in mat):
        return None
    front = [max(int(mat[r][c]) for r in range(len(mat))) for c in range(cols)]
    left = [max(int(mat[r][c]) for c in range(cols)) for r in range(len(mat))]
    top = [[1 if int(mat[r][c]) > 0 else 0 for c in range(cols)] for r in range(len(mat))]
    return (front, left, top)


def _verify_solid_net_view(
    exp_raw: str,
    ans_raw: str,
    *,
    bare_checker: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult:
    """Verify 3D cube net opposite faces & three-view height-matrix projections."""
    e_obj = _try_parse_json_obj(exp_raw)
    a_obj = _try_parse_json_obj(ans_raw)
    if e_obj is not None and a_obj is not None:
        # 1) Opposite faces mode
        def _extract_pairs(obj: dict[str, Any]) -> set[frozenset[str]] | None:
            if isinstance(obj.get("net"), list):
                return _fold_cube_net_opposites(obj["net"])
            raw_p = obj.get("opposite_faces") or obj.get("pairs") or obj.get("opposites")
            if isinstance(raw_p, list):
                return {
                    frozenset({str(p[0]).strip(), str(p[1]).strip()})
                    for p in raw_p
                    if isinstance(p, (list, tuple)) and len(p) == 2
                }
            if isinstance(raw_p, dict):
                return {frozenset({str(k).strip(), str(v).strip()}) for k, v in raw_p.items()}
            return None

        ep = _extract_pairs(e_obj)
        ap = _extract_pairs(a_obj)
        if ep is not None or ap is not None:
            if ep is not None and ap is not None and ep == ap:
                return _sv_ok("立体展开图相对面判定完全正确。", exp_raw, ans_raw)
            return _make_math_fail(
                "jm_geom_angle_cong_err",
                "展开图相对面配对不正确。" if zh else "Cube net opposite faces mismatch.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )

        # 2) Height-matrix / three views mode
        def _extract_views(obj: dict[str, Any]) -> tuple[Any, Any, Any] | None:
            if isinstance(obj.get("height_matrix"), list):
                return _height_matrix_projections(obj["height_matrix"])
            if any(k in obj for k in ("front", "left", "top")):
                return (obj.get("front"), obj.get("left"), obj.get("top"))
            return None

        ev = _extract_views(e_obj)
        av = _extract_views(a_obj)
        if ev is not None and av is not None:
            if ev == av:
                return _sv_ok("立体图形三视图与高度矩阵投影完全匹配。", exp_raw, ans_raw)
            return _make_math_fail(
                "jm_geom_angle_cong_err",
                "三视图投影与参考立体模型不一致。"
                if zh
                else "3D solid three-view projections mismatch.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )

    # Fallback: clean text comparison (e.g. "A-F, B-D, C-E")
    ce = re.sub(r"[\s$]+", "", exp_raw)
    ca = re.sub(r"[\s$]+", "", ans_raw)
    if ce and ce == ca:
        return _sv_ok("展开图与视图作答一致。", exp_raw, ans_raw)
    return _make_math_fail(
        "jm_geom_angle_cong_err",
        f"展开图或三视图作答不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
        subject_id=subject_id,
        bare_checker=bare_checker,
        zh=zh,
    )


def _parse_dms_arcsec(raw: str) -> tuple[Fraction, bool] | None:
    """Parse degree-minute-second string to exact Fraction arcseconds + flag if DMS markers present."""
    s = _strip_outer_latex(raw)
    s = s.replace("^{\\circ}", "°").replace("^\\circ", "°").replace("\\circ", "°")
    s = s.replace("′", "'").replace("″", '"').replace("''", '"')
    s = s.replace("度", "°").replace("分", "'").replace("秒", '"')
    s = re.sub(r"\s+", "", s)
    if not s:
        return None
    sign = 1
    if s[0] in "+-":
        if s[0] == "-":
            sign = -1
        s = s[1:]
    if any(ch in s for ch in ("°", "'", '"')):
        dm = re.fullmatch(r"(?:(\d+(?:\.\d+)?)°)?(?:(\d+(?:\.\d+)?)\')?(?:(\d+(?:\.\d+)?)\")?", s)
        if not dm or not any(dm.groups()):
            return None
        deg = Fraction(dm.group(1) or 0)
        mins = Fraction(dm.group(2) or 0)
        secs = Fraction(dm.group(3) or 0)
        return (sign * (deg * 3600 + mins * 60 + secs), ("'" in s or '"' in s))
    return None


def _verify_angle_dms_calc(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    *,
    bare_checker: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    # Support multi-ray solutions like "20°, 80°" or "20°和80°"
    if any(sep in exp_norm for sep in _BRANCH_SEPS):
        eparts = _split_top_level(exp_norm, _BRANCH_SEPS)
        aparts = _split_top_level(ans_norm, _BRANCH_SEPS)
        if len(eparts) >= 2:
            if len(aparts) < len(eparts):
                return _make_math_fail(
                    "jm_geom_angle_cong_err",
                    "射线可能在已知角内部或外部，漏掉了第二种情况。"
                    if zh
                    else "Missing interior/exterior ray angle branch.",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
            pe = [_parse_dms_arcsec(x) for x in eparts]
            pa = [_parse_dms_arcsec(x) for x in aparts]
            if all(x is not None for x in pe) and all(x is not None for x in pa):
                se = {x[0] for x in pe if x is not None}
                sa = {x[0] for x in pa if x is not None}
                if se == sa:
                    return _sv_ok("度分秒多分支角计算全部正确。", exp_raw, ans_raw)
                return _make_math_fail(
                    "jm_geom_angle_cong_err",
                    "角度分支结果不匹配。",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )

    pe = _parse_dms_arcsec(exp_raw)
    pa = _parse_dms_arcsec(ans_raw)
    if pe is None or pa is None:
        return None
    e_sec, _ = pe
    a_sec, _ = pa
    if e_sec == a_sec:
        return _sv_ok("度分秒六十进制精确等价。", exp_raw, ans_raw)
    # Detect 1° = 100' base-100 error (e.g., 30°50' instead of 30°30', or +40'*60s = +2400s / complement 40' borrow error)
    diff = abs(e_sec - a_sec)
    if diff % 60 == 0 and (diff // 60) % 40 == 0 and diff != 0:
        return _make_math_fail(
            "jm_geom_angle_cong_err",
            "角度度分秒换算错误（1°=60′，误按十/百进制 1°=100′ 计算）。"
            if zh
            else "Base-60 DMS conversion error (treated 1°=100').",
            subject_id=subject_id,
            bare_checker=bare_checker,
            zh=zh,
        )
    # Detect complementary vs supplementary swap (|e - a| == 90° = 324000 arcsec)
    if abs(e_sec - a_sec) == 90 * 3600:
        return _make_math_fail(
            "jm_geom_angle_cong_err",
            "余角（90°-α）与补角（180°-α）混淆。"
            if zh
            else "Complementary and supplementary angles swapped.",
            subject_id=subject_id,
            bare_checker=bare_checker,
            zh=zh,
        )
    return _make_math_fail(
        "jm_geom_angle_cong_err",
        f"角度计算结果不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
        subject_id=subject_id,
        bare_checker=bare_checker,
        zh=zh,
    )


def _verify_radical_simplest(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    *,
    bare_checker: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    """Verify exact equivalence AND simplest-radical form (no denom sqrt, no frac in sqrt, no square factor >1, combined like radicals)."""
    sym_e = _parse_safe_sympy(exp_norm)
    sym_a = _parse_safe_sympy(ans_norm)
    if sym_e is None or sym_a is None:
        return None
    if not _sympy_equiv(sym_e, sym_a):
        return _make_math_fail(
            "jm_sqrt_drop_abs",
            f"二次根式化简值不等价（期望 {exp_raw}，实际 {ans_raw}）。",
            subject_id=subject_id,
            bare_checker=bare_checker,
            zh=zh,
        )
    py_a = _school_python(_convert_nested_abs(_strip_outer_latex(ans_norm)))
    if not py_a:
        return None
    try:
        tree = _school_tree(py_a)
        import sympy as sp
    except Exception:
        return None

    def invalid(zh_msg: str, en_msg: str) -> StemVerifyResult:
        return _make_math_fail(
            "jm_sqrt_drop_abs",
            zh_msg if zh else en_msg,
            subject_id=subject_id,
            bare_checker=bare_checker,
            zh=zh,
        )

    def too_complex() -> StemVerifyResult:
        return invalid(
            "被开方数过大或过于复杂，无法核验最简形式。",
            "Radicand too large or complex to certify simplest form.",
        )

    # Resolve each exponent once using the bounded, exact evaluator. A textual
    # denominator of 2 can mean 1/2, 2/2 or a negative reciprocal power.
    roots: dict[ast.AST, ast.AST] = {}
    reciprocals = []
    for sub in ast.walk(tree.body):
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == "sqrt":
            roots[sub] = sub.args[0]
        elif isinstance(sub, ast.BinOp):
            if isinstance(sub.op, ast.Div):
                reciprocals.append(sub.right)
            elif isinstance(sub.op, ast.Pow):
                try:
                    exponent = _school_subtree(sub.right, py_a, sp)
                except Exception:
                    return too_complex()
                if exponent.is_Rational and exponent.q == 2:
                    if exponent.p != 1:
                        return invalid(
                            "请将分数指数化为最简二次根式。",
                            "Simplify the fractional exponent and rationalize any denominator.",
                        )
                    roots[sub] = sub.left
                if exponent.is_negative:
                    reciprocals.append(sub.left)

    if any(sub in roots for denominator in reciprocals for sub in ast.walk(denominator)):
        return invalid(
            "未将分母有理化，分母中仍含有根号。", "Denominator still contains a square root."
        )

    def _iter_sqrt_args(node: ast.AST) -> list[ast.AST]:
        return [roots[sub] for sub in ast.walk(node) if sub in roots]

    # 2 & 3. Check each sqrt(...) / **(1/2) call: no fraction inside sqrt, no perfect square factor > 1
    radicands: dict[ast.AST, Any] = {}
    for arg in _iter_sqrt_args(tree.body):
        # Fraction inside sqrt (e.g., sqrt(1/2))
        if any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div) for n in ast.walk(arg)):
            return _make_math_fail(
                "jm_sqrt_drop_abs",
                "被开方数中不能含有分母（未化为最简二次根式）。"
                if zh
                else "Fraction inside square root is not simplified.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
        # Numeric and symbolic square factor check (e.g., sqrt(12), sqrt(8*x^2), sqrt(x^3), sqrt(4*x+4))
        rad_sym = None
        try:
            rad_sym = _school_subtree(arg, py_a, sp)
        except Exception:
            rad_sym = None
        if (
            rad_sym is None
            or sp.count_ops(rad_sym) > 32
            or len(rad_sym.free_symbols) > 4
            or any(
                max(int(value.p).bit_length(), int(value.q).bit_length()) > 40
                for value in rad_sym.atoms(sp.Rational)
            )
        ):
            return too_complex()
        if rad_sym in (sp.S.Zero, sp.S.One):
            return invalid(
                "根号下的 0 或 1 可直接开方。", "Evaluate the square root of zero or one."
            )
        try:
            coeff, flist = sp.factor_list(sp.together(rad_sym))
            if coeff.is_Rational and not coeff.is_Integer:
                return _make_math_fail(
                    "jm_sqrt_drop_abs",
                    "被开方数中不能含有分母或分数系数（未化为最简二次根式）。"
                    if zh
                    else "Rational coefficient inside square root is not simplified.",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
            if coeff.is_Integer and int(coeff).bit_length() > 40:
                return too_complex()
            if coeff.is_Integer and abs(int(coeff)) > 1:
                if any(exp >= 2 for exp in sp.factorint(abs(int(coeff))).values()):
                    return _make_math_fail(
                        "jm_sqrt_drop_abs",
                        f"被开方数 {rad_sym} 仍含有可开尽方的因数，未化为最简二次根式。"
                        if zh
                        else "Radicand still contains a perfect square factor.",
                        subject_id=subject_id,
                        bare_checker=bare_checker,
                        zh=zh,
                    )
            if any(exp >= 2 for _, exp in flist):
                return _make_math_fail(
                    "jm_sqrt_drop_abs",
                    f"被开方数 {rad_sym} 仍含有可开尽方的字母因式，未化为最简二次根式。"
                    if zh
                    else "Radicand still contains a symbolic square factor.",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
        except Exception:
            pass
        radicands[arg] = rad_sym

    def numeric_root_factor(term: ast.AST) -> bool:
        if term in roots:
            return bool(radicands[roots[term]].is_number)
        if isinstance(term, ast.UnaryOp):
            return numeric_root_factor(term.operand)
        return (
            isinstance(term, ast.BinOp)
            and isinstance(term.op, ast.Mult)
            and (numeric_root_factor(term.left) or numeric_root_factor(term.right))
        )

    for item in ast.walk(tree.body):
        if (
            isinstance(item, ast.BinOp)
            and isinstance(item.op, ast.Mult)
            and numeric_root_factor(item.left)
            and numeric_root_factor(item.right)
        ):
            return invalid(
                "数值根式的乘积仍可化简。", "Combine numerical square roots in a product."
            )

    # 4. Check no uncombined like radicals at top-level Add/Sub (e.g., 2*sqrt(2) + 3*sqrt(2))
    def _collect_add_radicands(node: ast.AST) -> list[str]:
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            return _collect_add_radicands(node.left) + _collect_add_radicands(node.right)
        rads = [str(radicands[a]) for a in _iter_sqrt_args(node)]
        return [",".join(sorted(rads))] if rads else []

    term_rads = _collect_add_radicands(tree.body)
    if len(term_rads) != len(set(term_rads)):
        return _make_math_fail(
            "jm_combine_unlike_terms",
            "同类二次根式未合并。" if zh else "Like radicals are not combined.",
            subject_id=subject_id,
            bare_checker=bare_checker,
            zh=zh,
        )
    return _sv_ok("最简二次根式化简完全正确。", exp_raw, ans_raw)


def _verify_inv_prop_area(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    *,
    bare_checker: str,
    subject_id: str,
    zh: bool,
    allow_complex: bool = False,
    q_str: str = "",
) -> StemVerifyResult | None:
    """Verify inverse proportion y=k/x ordering chains, |k| area/sign, and intersections."""

    def _parse_chain(s: str) -> list[tuple[str, str]] | None:
        t = _strip_outer_latex(s).replace(r"\lt", "<").replace(r"\gt", ">").replace(" ", "")
        if "<" not in t and ">" not in t:
            return None
        tokens = re.split(r"([<>])", t)
        if len(tokens) < 3 or any(not tok for tok in tokens):
            return None
        # Normalize every relation into sorted pairs (smaller, larger)
        edges: list[tuple[str, str]] = []
        for i in range(0, len(tokens) - 2, 2):
            lhs = _norm_kv_key(tokens[i])
            op = tokens[i + 1]
            rhs = _norm_kv_key(tokens[i + 2])
            if op == "<":
                edges.append((lhs, rhs))
            elif op == ">":
                edges.append((rhs, lhs))
            else:
                return None
        return edges

    ce = _parse_chain(exp_norm)
    ca = _parse_chain(ans_norm)
    if ce is not None and ca is not None:
        # Build canonical transitive partial order if strict chain
        def _chain_order(edges: list[tuple[str, str]]) -> tuple[str, ...] | None:
            # Check contiguous chain
            nodes = {u for u, _ in edges} | {v for _, v in edges}
            nxt = {u: v for u, v in edges}
            heads = nodes - {v for _, v in edges}
            if len(heads) == 1:
                cur = next(iter(heads))
                order = [cur]
                while cur in nxt and len(order) <= len(nodes):
                    cur = nxt[cur]
                    order.append(cur)
                if len(order) == len(nodes):
                    return tuple(order)
            return tuple(sorted(edges))  # type: ignore[arg-type]

        if _chain_order(ce) == _chain_order(ca):
            return _sv_ok("反比例函数值大小比较排序正确。", exp_raw, ans_raw)
        return _make_math_fail(
            "jm_coord_sym_stat_err",
            "反比例函数单调性跨象限比较错误。" if zh else "Inverse proportion ordering mismatch.",
            subject_id=subject_id,
            bare_checker=bare_checker,
            zh=zh,
        )

    # Check k sign / factor-of-2 area trap if scalar/equation k=...
    e_sub = re.sub(r"^[A-Za-z]\s*=\s*", "", exp_norm)
    a_sub = re.sub(r"^[A-Za-z]\s*=\s*", "", ans_norm)
    se = _parse_safe_sympy(e_sub, allow_complex_i=allow_complex)
    sa = _parse_safe_sympy(a_sub, allow_complex_i=allow_complex)
    if se is not None and sa is not None:
        if _zero_equiv_blocked(e_sub, a_sub, se, sa, allow_complex_i=allow_complex, question=q_str):
            return _make_math_fail(
                _default_error_code(bare_checker, subject_id),
                f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
    if se is not None and sa is not None and se.is_number and sa.is_number:
        if _sympy_equiv(se, sa):
            return _sv_ok("反比例系数或面积计算正确。", exp_raw, ans_raw)
        if _sympy_equiv(se, -sa):
            return _make_math_fail(
                "jm_coord_sym_stat_err",
                "由面积求比例系数 k 时忽略了图像所在象限（k 的正负号出错）。"
                if zh
                else "Wrong sign for k from area in Q2/Q4.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
        if _sympy_equiv(2 * se, sa) or _sympy_equiv(se, 2 * sa):
            return _make_math_fail(
                "jm_coord_sym_stat_err",
                "三角形面积 S=|k|/2 与矩形面积 S=|k| 混淆（相差 2 倍）。"
                if zh
                else "Triangle |k|/2 vs rectangle |k| factor-of-2 error.",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
    return None


def _verify_similarity_scale(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    *,
    bare_checker: str,
    subject_id: str,
    zh: bool,
    allow_complex: bool = False,
    q_str: str = "",
) -> StemVerifyResult | None:
    """Verify similarity ratio (a:b, fractions a/b, irrational 1:sqrt(2)==sqrt(2):2, multi-ratios a:b:c)."""

    def _parse_ratio_terms_raw(s: str) -> list[tuple[str, Any]] | None:
        t = _strip_outer_latex(s).replace("：", ":")
        if ":" in t:
            parts = _split_top_level(t, (":",))
            if len(parts) < 2:
                return None
            vals = [(p.strip(), _parse_safe_sympy(p, allow_complex_i=allow_complex)) for p in parts]
            return vals if all(v is not None for _, v in vals) else None
        # Also allow fraction like 1/4 for 2-term ratio
        v = _parse_safe_sympy(t, allow_complex_i=allow_complex)
        if v is not None:
            return [(t, v), ("1", 1)]
        return None

    if ":" in exp_norm or "：" in exp_norm or ":" in ans_norm or "：" in ans_norm:
        re_raw = _parse_ratio_terms_raw(exp_norm)
        ra_raw = _parse_ratio_terms_raw(ans_norm)
        if re_raw is not None and ra_raw is not None and len(re_raw) == len(ra_raw):
            if any(
                _zero_equiv_blocked(
                    re_s, ra_s, xe, xa, allow_complex_i=allow_complex, question=q_str
                )
                for (re_s, xe), (ra_s, xa) in zip(re_raw, ra_raw)
            ):
                return _make_math_fail(
                    _default_error_code(bare_checker, subject_id),
                    f"比例项包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                    if zh
                    else f"Unexpected unit or symbol in ratio (expected {exp_raw}, got {ans_raw}).",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
            re_terms = [x for _, x in re_raw]
            ra_terms = [x for _, x in ra_raw]
            try:
                re_ratios = [_simplify_checked(x / re_terms[-1]) for x in re_terms]
                ra_ratios = [_simplify_checked(x / ra_terms[-1]) for x in ra_terms]
                if all(_sympy_equiv(x, y) for x, y in zip(re_ratios, ra_ratios)):
                    return _sv_ok("相似比/比例关系精确等价。", exp_raw, ans_raw)
                # Detect squared ratio trap (area ratio k^2 vs similarity ratio k)
                if len(re_ratios) == 2 and (
                    _sympy_equiv(re_ratios[0] ** 2, ra_ratios[0])
                    or _sympy_equiv(re_ratios[0], ra_ratios[0] ** 2)
                ):
                    return _make_math_fail(
                        "jm_similarity_ratio_sq",
                        "相似三角形周长比/高比等于相似比 k，面积比等于相似比的平方 k²。"
                        if zh
                        else "Similarity ratio k confused with area ratio k^2.",
                        subject_id=subject_id,
                        bare_checker=bare_checker,
                        zh=zh,
                    )
                return _make_math_fail(
                    "jm_similarity_ratio_sq",
                    f"相似比例不一致（期望 {exp_raw}，实际 {ans_raw}）。",
                    subject_id=subject_id,
                    bare_checker=bare_checker,
                    zh=zh,
                )
            except Exception:
                pass
    return None


def _check_anti_parrot_canonical(
    bare_checker: str,
    exp_norm: str,
    ans_norm: str,
    *,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    """Reject algebraically-equivalent answers that merely parrot unsimplified input AST."""
    if bare_checker not in (
        "check_sign_flip",
        "check_sqrt_square_abs",
        "check_freshman_dream",
        "check_illegal_cancel",
        "check_frac_addition",
        "check_quad_vertex",
    ):
        return None
    py_e = _school_python(_convert_nested_abs(_strip_outer_latex(exp_norm)))
    py_a = _school_python(_convert_nested_abs(_strip_outer_latex(ans_norm)))
    if not py_e or not py_a:
        return None
    try:
        te = _school_tree(py_e).body
        ta = _school_tree(py_a).body
    except Exception:
        return None

    if bare_checker == "check_sign_flip":

        def _has_neg_paren(node: ast.AST) -> bool:
            for s in ast.walk(node):
                if (
                    isinstance(s, ast.UnaryOp)
                    and isinstance(s.op, ast.USub)
                    and isinstance(s.operand, ast.BinOp)
                    and isinstance(s.operand.op, (ast.Add, ast.Sub))
                ):
                    return True
                if (
                    isinstance(s, ast.BinOp)
                    and isinstance(s.op, ast.Sub)
                    and isinstance(s.right, ast.BinOp)
                    and isinstance(s.right.op, (ast.Add, ast.Sub))
                ):
                    return True
            return False

        if not _has_neg_paren(te) and _has_neg_paren(ta):
            return _make_math_fail(
                "jm_paren_minus_partial",
                "去括号化简未完成，直接照搬了原括号式。",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )

    elif bare_checker == "check_sqrt_square_abs":

        def _has_sqrt_sq(node: ast.AST) -> bool:
            for s in ast.walk(node):
                if (
                    isinstance(s, ast.Call)
                    and isinstance(s.func, ast.Name)
                    and s.func.id == "sqrt"
                    and s.args
                ):
                    arg = s.args[0]
                    if (
                        isinstance(arg, ast.BinOp)
                        and isinstance(arg.op, ast.Pow)
                        and isinstance(arg.right, ast.Constant)
                        and arg.right.value == 2
                    ):
                        return True
            return False

        if not _has_sqrt_sq(te) and _has_sqrt_sq(ta):
            return _make_math_fail(
                "jm_sqrt_drop_abs",
                "未将 √(a²) 化简为 |a| 或去绝对值结果。",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )

    elif bare_checker == "check_freshman_dream":

        def _has_sq_sum(node: ast.AST) -> bool:
            for s in ast.walk(node):
                if (
                    isinstance(s, ast.BinOp)
                    and isinstance(s.op, ast.Pow)
                    and isinstance(s.right, ast.Constant)
                    and s.right.value == 2
                ):
                    if isinstance(s.left, ast.BinOp) and isinstance(s.left.op, (ast.Add, ast.Sub)):
                        return True
            return False

        if not _has_sq_sum(te) and _has_sq_sum(ta):
            return _make_math_fail(
                "jm_freshman_dream_sq",
                "完全平方公式未展开。",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )

    elif bare_checker == "check_frac_addition":

        def _count_divs(node: ast.AST) -> int:
            return sum(
                1 for s in ast.walk(node) if isinstance(s, ast.BinOp) and isinstance(s.op, ast.Div)
            )

        if (
            _count_divs(te) <= 1
            and _count_divs(ta) >= 2
            and isinstance(ta, ast.BinOp)
            and isinstance(ta.op, (ast.Add, ast.Sub))
        ):
            return _make_math_fail(
                "jm_fraction_add_denom",
                "异分母分式尚未通分合并。",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )

    elif bare_checker == "check_illegal_cancel":

        def _has_reducible_div(node: ast.AST) -> bool:
            import sympy as sp

            for s in ast.walk(node):
                if isinstance(s, ast.BinOp) and isinstance(s.op, ast.Div):
                    try:
                        ns = _parse_safe_sympy(ast.unparse(s.left))
                        ds = _parse_safe_sympy(ast.unparse(s.right))
                        if ns is not None and ds is not None and ds != 0:
                            g = sp.gcd(ns, ds)
                            if g != 1 and g != -1 and not g.is_number:
                                return True
                            if (
                                ns.is_Add
                                and ds.is_number
                                or (
                                    isinstance(s.left, ast.BinOp)
                                    and isinstance(s.left.op, (ast.Add, ast.Sub))
                                )
                            ):
                                if str(ast.unparse(s.right)) in str(ast.unparse(s.left)):
                                    return True
                    except Exception:
                        pass
            return False

        if not _has_reducible_div(te) and _has_reducible_div(ta):
            return _make_math_fail(
                "jm_cancel_summand",
                "分式约分化简未完成。",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )

    elif bare_checker == "check_quad_vertex":

        def _has_shifted_sq(node: ast.AST) -> bool:
            for s in ast.walk(node):
                if (
                    isinstance(s, ast.BinOp)
                    and isinstance(s.op, ast.Pow)
                    and isinstance(s.right, ast.Constant)
                    and s.right.value == 2
                ):
                    if isinstance(s.left, ast.BinOp) and isinstance(s.left.op, (ast.Add, ast.Sub)):
                        return True
            return False

        if _has_shifted_sq(te) and not _has_shifted_sq(ta):
            return _make_math_fail(
                "jm_quad_vertex_shift_opp",
                "未按要求配成二次函数顶点式 y=a(x-h)²+k。",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )
        if not _has_shifted_sq(te) and _has_shifted_sq(ta):
            return _make_math_fail(
                "jm_quad_vertex_shift_opp",
                "未将顶点式展开为一般式。",
                subject_id=subject_id,
                bare_checker=bare_checker,
                zh=zh,
            )

    return None


# ---------------------------------------------------------------------------
# 12 High-School Math (`h_math`) Canonical Symbolic Engines
# ---------------------------------------------------------------------------


def _normalize_complex_expr_text(s: str) -> str:
    t = _strip_outer_latex(s)
    t = re.sub(r"\\(?:mathrm|mathbf|text)\{i\}", "i", t)
    t = re.sub(r"^([A-Za-z](?:_?\d+)?)\s*=\s*(.+)$", r"\2", t)
    return t.strip()


def _verify_complex_arith_mod_conj(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
) -> StemVerifyResult | None:
    try:
        import sympy as sp
    except Exception:
        return None

    if any(op in ans_raw for op in ("<", ">", "≤", "≥", "\\le", "\\ge")) and (
        "i" in ans_raw or "虚数" in q_str or "复数" in q_str
    ):
        return _make_math_fail(
            "hm_complex_order_compare",
            "两个非实数的复数不能比较大小。"
            if zh
            else "Non-real complex numbers cannot be ordered.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    e_txt = _normalize_complex_expr_text(exp_norm)
    a_txt = _normalize_complex_expr_text(ans_norm)
    e = _parse_safe_sympy(e_txt, allow_complex_i=True)
    a = _parse_safe_sympy(a_txt, allow_complex_i=True)
    if e is None or a is None:
        return None

    if _zero_equiv_blocked(e_txt, a_txt, e, a, allow_complex_i=True, question=q_str):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
            if zh
            else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    try:
        diff = sp.expand(e - a, complex=True)
        if (
            (sp.re(diff) == 0 and sp.im(diff) == 0)
            or _simplify_checked(diff) == 0
            or _sym_equal(e, a)
        ):
            return _sv_ok("复数代数与模共轭运算精确等价。", exp_raw, ans_raw)
    except Exception:
        pass

    # Misconception 1: imaginary part written with i (e.g. "2i" instead of "2")
    if "虚部" in q_str:
        try:
            if a.has(sp.I) and (_sympy_equiv(sp.im(a), e) or _sympy_equiv(a, e * sp.I)):
                return _make_math_fail(
                    "hm_complex_imag_part_with_i",
                    "复数 z=a+bi 的虚部是实数 b，不应带上虚数单位 i。"
                    if zh
                    else "Imaginary part of a+bi is real b without i.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
        except Exception:
            pass

    # Misconception 2: pure imaginary re=0 without im!=0
    if "纯虚数" in q_str:
        return _make_math_fail(
            "hm_complex_pure_imag_re0",
            "a+bi 为纯虚数必须同时满足实部 a=0 且虚部 b≠0。"
            if zh
            else "Pure imaginary requires both Re(z)=0 and Im(z)!=0.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # Misconception 3: modulus |z| vs z^2
    if ("模" in q_str or "|" in q_str) and not a.is_real and e.is_real:
        return _make_math_fail(
            "hm_complex_mod_vs_square",
            "复数的模平方 |z|^2 = a^2 + b^2 为非负实数，不能混淆为 z^2。"
            if zh
            else "Modulus squared |z|^2 = a^2+b^2 is real, unlike z^2.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # Misconception 4: complex division conjugate denominator sign c^2 - d^2 vs c^2 + d^2 or conjugate error
    if "/" in q_str or r"\frac" in q_str or "/" in exp_raw or r"\frac" in exp_raw:
        try:
            # Check explicit conjugate error or c^2 - d^2 denominator scaling
            if sp.expand(a - sp.conjugate(e), complex=True) == 0 or _sympy_equiv(
                a, sp.conjugate(e)
            ):
                return _make_math_fail(
                    "hm_complex_div_conj_sign",
                    "复数除法分子分母同乘共轭复数时，分母应为 c^2+d^2 且注意共轭符号。"
                    if zh
                    else "Check conjugate sign and c^2+d^2 denominator in complex division.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            # Extract denominator (c + d*i) from question/expected if possible
            for m_den in re.finditer(
                r"(?:/|\\frac\{[^{}]+\}\{)\s*\(?\s*([^()/{}]+?)\s*\)?(?:\}|(?=[\s,。.;；?？$]|$))",
                q_str,
            ):
                den_sym = _parse_safe_sympy(
                    _normalize_complex_expr_text(m_den.group(1)), allow_complex_i=True
                )
                if den_sym is not None and den_sym.has(sp.I):
                    c_part = sp.re(den_sym)
                    d_part = sp.im(den_sym)
                    den_pos = _simplify_checked(c_part**2 + d_part**2)
                    den_neg = _simplify_checked(c_part**2 - d_part**2)
                    if den_neg != 0 and _sympy_equiv(a * den_neg, e * den_pos):
                        return _make_math_fail(
                            "hm_complex_div_conj_sign",
                            "复数除法分母实数化时 i^2=-1，分母应为 c^2+d^2 而非 c^2-d^2。"
                            if zh
                            else "Denominator (c+di)(c-di) equals c^2+d^2, not c^2-d^2.",
                            subject_id=subject_id,
                            bare_checker=raw_bare_checker,
                            zh=zh,
                        )
        except Exception:
            pass

    # Misconception 5: i^n 4-cycle phase error
    if (
        "i^" in q_str
        or "i^" in ans_raw
        or any(_sympy_equiv(a, mul * e) for mul in (-1, sp.I, -sp.I))
    ):
        if "i^" in q_str or "i^" in ans_raw or "i**" in ans_norm:
            return _make_math_fail(
                "hm_complex_i_power_cycle",
                "i^n 按指数模 4 呈周期 (1, i, -1, -i) 循环，请核对余数与正负号。"
                if zh
                else "Powers of i cycle mod 4: (1, i, -1, -i).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    if any(k in q_str for k in ("三角形式", "辐角", "cos", "sin")):
        return _make_math_fail(
            "hm_complex_trig_arg_quad",
            "复数三角形式要求模 r>0、实余虚正、同角且中间为加号。"
            if zh
            else "Complex trig form requires r>0 and r(cos θ + i sin θ).",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    return _make_math_fail(
        _default_error_code(raw_bare_checker, subject_id),
        f"复数运算结果不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
        subject_id=subject_id,
        bare_checker=raw_bare_checker,
        zh=zh,
    )


def _parse_context_points(raw_val: Any) -> list[Any]:
    if raw_val is None:
        return []
    if isinstance(raw_val, (list, tuple, set)):
        items = list(raw_val)
    else:
        items = [raw_val]
    pts: list[Any] = []
    for item in items:
        s = ("" if item is None else str(item)).strip()
        if not s:
            continue
        p = _parse_safe_sympy(s)
        if p is not None:
            pts.append(p)
    return pts


def _point_in_list(pt: Any, pt_list: list[Any]) -> bool:
    for ref in pt_list:
        if pt == ref or _sympy_equiv(pt, ref):
            return True
    return False


def _verify_interval_union_mono(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    problem_context: dict[str, Any] | None = None,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    try:
        import sympy as sp
    except Exception:
        return None

    label_e, exp_norm = _interval_subject(exp_norm)
    label_a, ans_norm = _interval_subject(ans_norm)
    if label_a and label_e and label_a != label_e:
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "区间变量不一致。" if zh else "The interval variables differ.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    ne_empty = _strip_outer_latex(exp_norm) in ("EMPTYSET", "空集")
    na_empty = _strip_outer_latex(ans_norm) in ("EMPTYSET", "空集")
    if ne_empty or na_empty:
        if ne_empty and na_empty:
            return _sv_ok("空集表示正确。", exp_raw, ans_raw)
        return _make_math_fail(
            "hm_empty_set_omitted"
            if subject_id != "j_math"
            else _default_error_code(raw_bare_checker, subject_id),
            "集合包含或空集情况遗漏或误判。" if zh else "Empty set case omitted or misjudged.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    exp_domain: _Domain = set()
    ans_domain: _Domain = set()
    iv_e = _parse_interval_union(exp_norm, allow_complex_i=allow_complex, conditions=exp_domain)
    iv_a = _parse_interval_union(ans_norm, allow_complex_i=allow_complex, conditions=ans_domain)
    if iv_e is None:
        return None
    if iv_a is None and not (label_a or ans_norm.startswith(("(", "[", "∪", r"\cup"))):
        return None
    if iv_a is None or (
        ans_domain - exp_domain
        and _domain_substitutions(
            sp.S.Zero, sp.S.Zero, exp_domain, ans_domain, q_str, problem_context
        )
        is None
    ):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "请核对区间变量、端点及并集各部分。"
            if zh
            else "Check the interval variable, endpoints and union components.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    if _interval_zero_blocked(
        exp_norm, ans_norm, iv_e, iv_a, allow_complex_i=allow_complex, question=q_str
    ):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            f"区间端点包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
            if zh
            else f"Unexpected unit or symbol in interval endpoint (expected {exp_raw}, got {ans_raw}).",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # Rule 1: Monotone interval union symbol `\cup` rejection
    is_monotone_ctx = raw_bare_checker == "check_monotone_intervals" or any(
        k in q_str for k in ("单调", "增区间", "减区间", "递增区间", "递减区间")
    )
    if (
        subject_id != "j_math"
        and is_monotone_ctx
        and len(iv_e) >= 2
        and re.search(r"\\cup|∪", ans_raw)
    ):
        return _make_math_fail(
            "hm_monotone_interval_union",
            "不连续的单调区间不能用并集符号 ∪ 连接，请用逗号或“和”分开书写。"
            if zh
            else "Do not join disconnected monotone intervals with union symbol ∪.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    ctx = problem_context if isinstance(problem_context, dict) else {}
    must_open_pts = _parse_context_points(ctx.get("must_be_open_at"))
    opt_closed_pts = _parse_context_points(ctx.get("optional_closed_at"))

    # Infinite endpoint cannot be closed
    for lc_a, lo_a, hi_a, hc_a in iv_a:
        if (lo_a == -sp.oo and lc_a) or (hi_a == sp.oo and hc_a):
            return _make_math_fail(
                "domain_boundary_omitted",
                "无穷大端点不能使用闭括号。" if zh else "Infinity endpoints must be open.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    is_log_ctx = raw_bare_checker == "check_log_domain" or any(
        k in q_str.lower() for k in ("log", "ln", "lg", "对数")
    )

    if len(iv_e) == len(iv_a):
        used: set[int] = set()
        endpoint_matched = True
        boundary_violation: str | None = None
        for lc_e, lo_e, hi_e, hc_e in iv_e:
            found_idx = -1
            for j, (lc_a, lo_a, hi_a, hc_a) in enumerate(iv_a):
                if j in used:
                    continue
                if (lo_e == lo_a or _sympy_equiv(lo_e, lo_a)) and (
                    hi_e == hi_a or _sympy_equiv(hi_e, hi_a)
                ):
                    found_idx = j
                    break
            if found_idx < 0:
                endpoint_matched = False
                break
            used.add(found_idx)
            lc_a, lo_a, hi_a, hc_a = iv_a[found_idx]
            for pt, c_e, c_a in ((lo_e, lc_e, lc_a), (hi_e, hc_e, hc_a)):
                if pt in (sp.oo, -sp.oo):
                    continue
                if _point_in_list(pt, must_open_pts):
                    if c_a:
                        boundary_violation = (
                            "hm_log_arg_domain_drop" if is_log_ctx else "domain_boundary_omitted"
                        )
                        break
                elif _point_in_list(pt, opt_closed_pts):
                    continue
                elif c_a != c_e:
                    if is_log_ctx:
                        boundary_violation = "hm_log_arg_domain_drop"
                    elif raw_bare_checker == "check_domain_guard":
                        boundary_violation = "domain_boundary_omitted"
                    elif (
                        "单调" in q_str and "参数" in q_str
                    ) or raw_bare_checker == "check_deriv_tangent_param":
                        boundary_violation = "hm_mono_param_eq_boundary_drop"
                    elif subject_id == "h_math":
                        boundary_violation = "hm_ineq_endpt_eq_err"
                    else:
                        boundary_violation = _default_error_code(raw_bare_checker, subject_id)
                    break
            if boundary_violation:
                break

        if endpoint_matched:
            if boundary_violation is None:
                return _sv_ok("区间及开闭端点满足要求。", exp_raw, ans_raw)
            return _make_math_fail(
                boundary_violation,
                "区间端点开闭等号判定有误（违反定义域或边界约束）。"
                if zh
                else "Interval endpoint openness/closedness mismatch.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    # Non-monotone set union check (e.g. merged contiguous intervals when must_open_pts not violated)
    if not is_monotone_ctx:
        try:
            u_e = sp.Union(*(sp.Interval(lo, hi, not lc, not hc) for lc, lo, hi, hc in iv_e))
            u_a = sp.Union(*(sp.Interval(lo, hi, not lc, not hc) for lc, lo, hi, hc in iv_a))
            if u_e == u_a:
                return _sv_ok("区间并集集合等价。", exp_raw, ans_raw)
        except Exception:
            pass

    if is_log_ctx:
        return _make_math_fail(
            "hm_log_arg_domain_drop",
            "区间端点遗漏对数真数大于零的定义域约束。"
            if zh
            else "Omitted log argument positivity constraint.",
            subject_id=subject_id or "h_math",
            bare_checker=raw_bare_checker or "check_log_domain",
            zh=zh,
        )
    if raw_bare_checker == "check_domain_guard":
        return _make_math_fail(
            "domain_boundary_omitted",
            "定义域边界条件遗漏。",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    if subject_id == "h_math":
        return _make_math_fail(
            "hm_ineq_endpt_eq_err",
            "不等式或区间端点范围不匹配。",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    return _make_math_fail(
        _default_error_code(raw_bare_checker, subject_id),
        "区间解集不一致。",
        subject_id=subject_id,
        bare_checker=raw_bare_checker,
        zh=zh,
    )


def _verify_parity_symmetry_period(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    parity_map = {
        "奇函数": "odd",
        "奇": "odd",
        "odd": "odd",
        "偶函数": "even",
        "偶": "even",
        "even": "even",
        "非奇非偶": "neither",
        "非奇非偶函数": "neither",
        "neither": "neither",
        "既奇又偶": "both",
        "既奇又偶函数": "both",
        "both": "both",
    }
    ce = re.sub(r"[\s，。；,.]+", "", exp_raw).lower()
    ca = re.sub(r"[\s，。；,.]+", "", ans_raw).lower()
    if ce in parity_map or ca in parity_map:
        if parity_map.get(ce) and parity_map.get(ce) == parity_map.get(ca):
            return _sv_ok("函数奇偶性判定正确。", exp_raw, ans_raw)
        return _make_math_fail(
            "hm_parity_domain_sym_miss",
            "函数奇偶性判定错误（请先核验定义域关于原点对称）。"
            if zh
            else "Function parity mismatch; verify symmetric domain first.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # Symmetry axis vs period swap detection (e.g. x=2 vs T=4 or (2, 0))
    if ("对称" in q_str or "周期" in q_str) and ("=" in exp_norm or "=" in ans_norm):
        e_axis = re.fullmatch(r"x\s*=\s*(.+)", _strip_outer_latex(exp_norm))
        a_period = re.fullmatch(r"T\s*=\s*(.+)", _strip_outer_latex(ans_norm))
        e_period = re.fullmatch(r"T\s*=\s*(.+)", _strip_outer_latex(exp_norm))
        a_axis = re.fullmatch(r"x\s*=\s*(.+)", _strip_outer_latex(ans_norm))
        if (e_axis and a_period) or (e_period and a_axis):
            return _make_math_fail(
                "hm_sym_period_formula_swap",
                "混淆了函数自对称与周期性条件（括号内 x 同号相减为周期，异号相加为对称）。"
                if zh
                else "Swapped function symmetry and periodicity conditions.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    e_rhs = re.sub(r"^(?:y|f\(x\)|g\(x\)|T)\s*=\s*", "", _strip_outer_latex(exp_norm))
    a_rhs = re.sub(r"^(?:y|f\(x\)|g\(x\)|T)\s*=\s*", "", _strip_outer_latex(ans_norm))
    se = _parse_safe_sympy(e_rhs, allow_complex_i=allow_complex)
    sa = _parse_safe_sympy(a_rhs, allow_complex_i=allow_complex)
    if se is not None and sa is not None:
        if _zero_equiv_blocked(e_rhs, a_rhs, se, sa, allow_complex_i=allow_complex, question=q_str):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if _sympy_equiv(se, sa):
            return _sv_ok("函数对称/周期或变换解析式等价。", exp_raw, ans_raw)
        try:
            x_syms = [s for s in (se.free_symbols | sa.free_symbols) if s.name == "x"]
            if x_syms:
                xv = x_syms[0]
                if _sympy_equiv(se, -sa) or _sympy_equiv(sa, se.subs(xv, -xv)):
                    code = (
                        "hm_func_shift_reflect_err"
                        if raw_bare_checker == "check_func_transform"
                        or any(k in q_str for k in ("平移", "翻折", "对称变换"))
                        else "hm_parity_domain_sym_miss"
                    )
                    return _make_math_fail(
                        code,
                        "函数变换方向或奇偶对称符号有误。",
                        subject_id=subject_id,
                        bare_checker=raw_bare_checker,
                        zh=zh,
                    )
        except Exception:
            pass
    return None


def _verify_trig_identity_simplify(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    problem_context: dict[str, Any] | None = None,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    try:
        import sympy as sp
    except Exception:
        return None

    # Radian vs degree mix (must precede None check because SymPy fails to parse "°")
    has_deg_e = "°" in exp_raw or r"\circ" in exp_raw
    has_deg_a = "°" in ans_raw or r"\circ" in ans_raw
    if has_deg_a != has_deg_e:
        return _make_math_fail(
            "hm_radian_deg_mix_formula",
            "弧度制与角度制不能混用。" if zh else "Do not mix radians and degrees.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    e_str = re.sub(r"^(?:y|f\(x\))\s*=\s*", "", _strip_outer_latex(exp_norm))
    a_str = re.sub(r"^(?:y|f\(x\))\s*=\s*", "", _strip_outer_latex(ans_norm))
    e = _parse_safe_sympy(e_str, allow_complex_i=allow_complex)
    a = _parse_safe_sympy(a_str, allow_complex_i=allow_complex)
    if e is None or a is None:
        return None

    if _zero_equiv_blocked(e_str, a_str, e, a, allow_complex_i=allow_complex, question=q_str):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
            if zh
            else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    try:
        if sp.trigsimp(e - a) == 0 or _sympy_equiv(e, a):
            return _sv_ok("三角恒等式或波形解析式精确等价。", exp_raw, ans_raw)
        # 5 irrational sample points fast-path for complex trig identities
        free = sorted(e.free_symbols | a.free_symbols, key=lambda s: s.name)
        if 1 <= len(free) <= 2:
            sample_vals = (0.3712, 0.7134, 1.1923, 1.8471, 2.5139)
            diffs = []
            for idx_s, sv in enumerate(sample_vals):
                subs_map = {free[0]: sv}
                if len(free) == 2:
                    subs_map[free[1]] = sample_vals[(idx_s + 2) % len(sample_vals)]
                val_d = complex(sp.N(e.subs(subs_map) - a.subs(subs_map)))
                diffs.append(abs(val_d))
            if all(d < 1e-9 for d in diffs):
                return _sv_ok("三角恒等式采样与符号等价一致。", exp_raw, ans_raw)
    except Exception:
        pass

    # Phase shift detector (missing omega factoring or inverted shift direction)
    ctx = problem_context if isinstance(problem_context, dict) else {}
    omega_val = None
    if ctx.get("omega") is not None:
        omega_val = _parse_safe_sympy(str(ctx["omega"]))
    else:
        m_w = re.search(
            r"(?:sin|cos|tan)\s*\(\s*(\d+(?:/\d+)?)\s*\*?\s*x", _strip_outer_latex(q_str)
        )
        if m_w:
            omega_val = _parse_safe_sympy(m_w.group(1))
    if omega_val is not None and omega_val != 1 and omega_val != 0:
        if _sympy_equiv(a, e * omega_val) or _sympy_equiv(a * omega_val, e) or _sympy_equiv(a, -e):
            return _make_math_fail(
                "hm_trig_phase_shift_dir",
                "三角图像平移变换未提取 x 系数 ω，或左右平移方向搞反。"
                if zh
                else "Factor ω out of sin(ωx+φ) before computing horizontal shift.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    # Sign flip
    try:
        if sp.trigsimp(e + a) == 0:
            is_ind = raw_bare_checker == "check_trig_induction" or any(
                k in q_str for k in ("诱导", "奇变偶不变", "pi/2", r"\pi/2")
            )
            code = "hm_trig_induction_sign" if is_ind else "hm_trig_quadrant_sign"
            return _make_math_fail(
                code,
                "三角函数值符号正负号判断错误（请核对象限符号）。"
                if zh
                else "Trig sign error; check quadrant rule.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
    except Exception:
        pass

    # Factor-of-2 double-angle error
    try:
        if sp.trigsimp(e - 2 * a) == 0 or sp.trigsimp(2 * e - a) == 0:
            return _make_math_fail(
                "hm_trig_double_angle_err",
                "二倍角或降幂公式漏乘或漏除 2 倍系数。"
                if zh
                else "Double-angle or power-reduction factor of 2 error.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
    except Exception:
        pass

    return _make_math_fail(
        _default_error_code(raw_bare_checker, subject_id),
        f"三角恒等变换结果不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
        subject_id=subject_id,
        bare_checker=raw_bare_checker,
        zh=zh,
    )


def _vector_target(raw: str) -> tuple[str, str]:
    s = _strip_outer_latex(raw)
    match = re.fullmatch(r"(?:\\vec\{([a-zA-Z]+)\}|([a-zA-Z]+))\s*=\s*(.+)", s)
    return (match[1] or match[2], match[3].strip()) if match else ("", s)


def _parse_vector_tuple_raw(
    raw_norm: str,
    *,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
    extended: bool = False,
    conditions: _Domain | None = None,
) -> list[tuple[str, Any]] | None:
    _, s = _vector_target(raw_norm)
    if not s:
        return None
    if s[0] + s[-1] == "()" or (extended and s[0] + s[-1] == "[]"):
        s = s[1:-1]
    elif not extended:
        return None
    parts = _split_top_level(s, (",", "，", ";", "；", "、"), keep_empty=True)
    if len(parts) not in (2, 3) or not all(parts):
        return None
    values = []
    for part in parts:
        value = _parse_safe_sympy(
            part,
            allow_complex_i=allow_complex_i,
            bare_e_symbol=bare_e_symbol,
            conditions=conditions,
        )
        if value is None:
            return None
        values.append((part, value))
    return values


def _parse_vector_tuple(raw_norm: str) -> list[Any] | None:
    parsed = _parse_vector_tuple_raw(raw_norm)
    if parsed is None:
        return None
    return [v for _, v in parsed]


def _verify_space_normal_vec(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    allow_complex: bool = False,
    problem_context: dict[str, Any] | None = None,
) -> StemVerifyResult | None:
    try:
        import sympy as sp
    except Exception:
        return None

    exp_domain: _Domain = set()
    ans_domain: _Domain = set()
    ve_raw = _parse_vector_tuple_raw(
        exp_norm, allow_complex_i=allow_complex, extended=True, conditions=exp_domain
    )
    va_raw = _parse_vector_tuple_raw(
        ans_norm, allow_complex_i=allow_complex, extended=True, conditions=ans_domain
    )
    ve = [v for _, v in ve_raw] if ve_raw is not None else None
    va = [v for _, v in va_raw] if va_raw is not None else None
    is_collinear_mode = (raw_bare_checker == "check_space_normal_vec") or (
        raw_bare_checker != "check_vec_coord"
        and any(k in q_str for k in ("法向量", "方向向量", "共线"))
    )

    if ve_raw is not None and va_raw is not None and ve is not None and va is not None:
        if len(ve) != len(va):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                "向量维数不匹配。" if zh else "Vector dimension mismatch.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        label_e, _ = _vector_target(exp_norm)
        label_a, _ = _vector_target(ans_norm)
        if label_e and label_a and label_e != label_a:
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                "向量名称不一致。" if zh else "The vector labels differ.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if is_collinear_mode:
            # A normal may be scaled by any provably nonzero factor. A free
            # parameter can collapse the submitted direction at some inputs.
            if sum(_est_terms(v) ** 2 for v in ve + va) > _MUL_TERM_CAP:
                return None
            norm_e = sum(v * sp.conjugate(v) for v in ve)
            norm_a = sum(v * sp.conjugate(v) for v in va)
            if norm_e.is_zero is True or norm_a.is_zero is True:
                return _make_math_fail(
                    "hm_normal_vec_zero_or_sign",
                    "法向量或方向向量不能为零向量。"
                    if zh
                    else "A normal or direction vector must be nonzero.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            exp_domain.add(("nonzero", norm_e))
            ans_domain.add(("nonzero", norm_a))
        if exp_domain or ans_domain:
            changes = _domain_substitutions(
                sp.Tuple(*ve), sp.Tuple(*va), exp_domain, ans_domain, q_str, problem_context
            )
            if changes is None:
                return _make_math_fail(
                    _default_error_code(raw_bare_checker, subject_id),
                    "请核对分量的定义域及向量是否可能变成零向量。"
                    if zh
                    else "Check the domain and possible zero directions.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            if changes:
                ve = [v.xreplace(changes) for v in ve]
                va = [v.xreplace(changes) for v in va]
        if any(
            _zero_equiv_blocked(re_p, ra_p, xe, xa, allow_complex_i=allow_complex, question=q_str)
            for (re_p, xe), (ra_p, xa) in zip(ve_raw, va_raw)
        ):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"向量分量包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in vector component (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

        if is_collinear_mode:
            if len(ve) == 3:
                cross = sp.Matrix(ve).cross(sp.Matrix(va))
                if all(_simplify_checked(c) == 0 for c in cross):
                    return _sv_ok("空间法向量/方向向量非零共线等价。", exp_raw, ans_raw)
            else:
                if _simplify_checked(ve[0] * va[1] - ve[1] * va[0]) == 0:
                    return _sv_ok("平面共线/法向量非零共线等价。", exp_raw, ans_raw)

            dot_val = _simplify_checked(sum(x * y for x, y in zip(ve, va)))
            if dot_val == 0:
                return _make_math_fail(
                    "hm_vec_collinear_coord_err",
                    "向量共线与垂直坐标公式混淆（垂直内积为零，共线对应成比例）。"
                    if zh
                    else "Vector collinearity vs perpendicularity formula swapped.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            return _make_math_fail(
                "hm_normal_vec_zero_or_sign"
                if len(ve) == 3 or "法向量" in q_str
                else "hm_vec_collinear_coord_err",
                "法向量或共线向量分量比例或符号错误。"
                if zh
                else "Normal/collinear vector component ratio or sign error.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

        # Exact coordinate mode (`check_vec_coord` without collinear/normal context)
        if all(_sympy_equiv(x, y) for x, y in zip(ve, va)):
            return _sv_ok("有序坐标/向量分量精确匹配。", exp_raw, ans_raw)
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "有序坐标/向量分量不匹配。" if zh else "Ordered vector/coordinate components mismatch.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # Projection vector vs scalar projection
    if ve is not None and va is None and "投影向量" in q_str:
        sa = _parse_safe_sympy(ans_norm, allow_complex_i=allow_complex)
        if sa is not None:
            return _make_math_fail(
                "hm_vec_proj_scalar_vs_vec",
                "投影向量是向量（需乘目标方向单位向量），不能只答实数标量。"
                if zh
                else "Projection vector must be a vector, not a scalar.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    if ve is not None and va is None:
        # Keep an empty or malformed coordinate out of the generic list path.
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "请逐项填写完整的向量坐标。" if zh else "Provide every coordinate of the vector.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # Scalar dot product / angle sign check
    se = _parse_safe_sympy(exp_norm, allow_complex_i=allow_complex)
    sa = _parse_safe_sympy(ans_norm, allow_complex_i=allow_complex)
    if se is not None and sa is not None:
        if _zero_equiv_blocked(
            exp_norm, ans_norm, se, sa, allow_complex_i=allow_complex, question=q_str
        ):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if _sympy_equiv(se, sa):
            return _sv_ok("向量数量积或标量计算等价。", exp_raw, ans_raw)
        if _sympy_equiv(se, -sa):
            return _make_math_fail(
                "hm_vector_angle_origin",
                "向量夹角须平移至共起点再求内积，符号相反。"
                if zh
                else "Vector dot product sign inverted (check tail-to-tail angle).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
    return None


def _verify_solid_angle_dist(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    problem_context: dict[str, Any] | None = None,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    # Allow 3D tuple check if legacy check_solid_geom passes a coordinate
    ve_raw = _parse_vector_tuple_raw(exp_norm, allow_complex_i=allow_complex)
    va_raw = _parse_vector_tuple_raw(ans_norm, allow_complex_i=allow_complex)
    if ve_raw is not None and va_raw is not None:
        if (
            len(ve_raw) == len(va_raw)
            and not any(
                _zero_equiv_blocked(
                    re_p, ra_p, xe, xa, allow_complex_i=allow_complex, question=q_str
                )
                for (re_p, xe), (ra_p, xa) in zip(ve_raw, va_raw)
            )
            and all(_sympy_equiv(xe, xa) for (_, xe), (_, xa) in zip(ve_raw, va_raw))
        ):
            return _sv_ok("空间坐标分量匹配。", exp_raw, ans_raw)
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "空间坐标分量不匹配。" if zh else "3D coordinate components mismatch.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    e_s = re.sub(r"^(?:sin\\?theta|cos\\?theta|d|h|V|S|R)\s*=\s*", "", _strip_outer_latex(exp_norm))
    a_s = re.sub(r"^(?:sin\\?theta|cos\\?theta|d|h|V|S|R)\s*=\s*", "", _strip_outer_latex(ans_norm))
    e = _parse_safe_sympy(e_s, allow_complex_i=allow_complex)
    a = _parse_safe_sympy(a_s, allow_complex_i=allow_complex)
    if e is None or a is None:
        return None

    if _zero_equiv_blocked(e_s, a_s, e, a, allow_complex_i=allow_complex, question=q_str):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
            if zh
            else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    if _sympy_equiv(e, a):
        return _sv_ok("空间角度或距离数值等价。", exp_raw, ans_raw)

    # Line-plane angle sin <-> cos swap
    if "线面角" in q_str or "直线与平面" in q_str:
        try:
            if (
                e.is_number
                and a.is_number
                and e.is_real
                and a.is_real
                and e > 0
                and a > 0
                and _simplify_checked(e**2 + a**2 - 1) == 0
            ):
                return _make_math_fail(
                    "hm_line_plane_sin_cos_swap",
                    "线面角正弦 sinθ = |cos<d, n>|，切勿误用 cosθ。"
                    if zh
                    else "Line-plane angle uses sin(theta) = |cos<d, n>|.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
        except Exception:
            pass

    # Dihedral angle sign flip
    if "二面角" in q_str and _sympy_equiv(e, -a):
        return _make_math_fail(
            "hm_dihedral_acute_obtuse_blind",
            "二面角余弦需结合图形判别锐角或钝角，符号相反。"
            if zh
            else "Dihedral angle sign inverted; check acute vs obtuse.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # Point-plane distance missing |n| normalization
    ctx = problem_context if isinstance(problem_context, dict) else {}
    if ctx.get("normal_norm") is not None:
        nn = _parse_safe_sympy(str(ctx["normal_norm"]))
        if nn is not None and _sympy_equiv(a, e * nn):
            return _make_math_fail(
                "hm_point_plane_dist_norm_drop",
                "点到平面距离公式忘记除以法向量模长 |n|。"
                if zh
                else "Point-to-plane distance omitted |n| normalization.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
    if (
        any(k in q_str for k in ("点到平面", "点面距", "面距"))
        and e.is_number
        and a.is_number
        and e.is_real
        and a.is_real
        and e > 0
        and a > e
    ):
        try:
            ratio_sq = _simplify_checked((a / e) ** 2)
            if ratio_sq.is_Integer and int(ratio_sq) >= 2:
                return _make_math_fail(
                    "hm_point_plane_dist_norm_drop",
                    "点到平面距离公式忘记除以法向量模长 |n|。"
                    if zh
                    else "Point-to-plane distance omitted |n| normalization.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
        except Exception:
            pass

    return _make_math_fail(
        _default_error_code(raw_bare_checker, subject_id),
        f"立体几何角度或距离结果不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
        subject_id=subject_id,
        bare_checker=raw_bare_checker,
        zh=zh,
    )


def _expand_pm_equations(raw: str) -> list[str] | None:
    s = _strip_outer_latex(raw)
    if r"\pm" not in s and "±" not in s:
        return None
    s_plus = s.replace(r"\pm", "+").replace("±", "+")
    s_minus = s.replace(r"\pm", "-").replace("±", "-")
    return [s_plus, s_minus]


def _proportional_eq_equiv(
    eq1: str,
    eq2: str,
    *,
    allow_complex_i: bool = False,
    bare_e_symbol: bool = False,
    question: str = "",
    context: dict[str, Any] | None = None,
) -> bool:
    """Compare residuals without reparsing them or losing excluded points."""
    if eq1.count("=") != 1 or eq2.count("=") != 1:
        return False
    exp_domain: _Domain = set()
    ans_domain: _Domain = set()
    sides = []
    for expected, answer in zip(eq1.split("="), eq2.split("="), strict=True):
        left = _parse_safe_sympy(
            expected.strip(),
            allow_complex_i=allow_complex_i,
            bare_e_symbol=bare_e_symbol,
            conditions=exp_domain,
        )
        right = _parse_safe_sympy(
            answer.strip(),
            allow_complex_i=allow_complex_i,
            bare_e_symbol=bare_e_symbol,
            conditions=ans_domain,
        )
        if (
            left is None
            or right is None
            or _zero_equiv_blocked(
                expected,
                answer,
                left,
                right,
                allow_complex_i=allow_complex_i,
                bare_e_symbol=bare_e_symbol,
                question=question,
            )
        ):
            return False
        sides.append((left, right))
    try:
        import sympy as sp

        (lhs_e, lhs_a), (rhs_e, rhs_a) = sides
        e, a = lhs_e - rhs_e, lhs_a - rhs_a
        if _est_terms(e, _EQ_TERM_CAP) + _est_terms(a, _EQ_TERM_CAP) > _EQ_TERM_CAP:
            return False
        substitutions = _domain_substitutions(e, a, exp_domain, ans_domain, question, context)
        if substitutions is None:
            return False

        # Clearing a coordinate denominator can also *add* roots. Parameters
        # in the given equation (e.g. the axes of an ellipse) stay fixed.
        variables = set(e.free_symbols)
        for _, arg in exp_domain:
            variables.update(arg.free_symbols)
        coordinates = {v for v in variables if v.name in {"x", "y", "z"}} or variables
        original = {(op, arg) for op, arg in exp_domain if coordinates & arg.free_symbols}
        if (
            original - ans_domain
            and _domain_substitutions(a, e, ans_domain, original, question, context) is None
        ):
            return False

        d1 = _simplify_checked(e.xreplace(substitutions))
        d2 = _simplify_checked(a.xreplace(substitutions))
        if d1 == 0 or d2 == 0:
            return bool(d1 == d2 == 0)
        if not d1.free_symbols or not d2.free_symbols <= d1.free_symbols:
            return False
        if _est_terms(d1) * _est_terms(d2) > _MUL_TERM_CAP:
            return False
        ratio = _simplify_checked(d2 / d1)
        if ratio.has(sp.oo, -sp.oo, sp.zoo, sp.nan):
            return False
        if ratio.is_number:
            return ratio.is_finite is True and ratio.is_zero is False

        # A parameter multiplier must be provably nonzero. A symbolic
        # comparison with zero does not prove that it never vanishes.
        if {v.name for v in coordinates} & {v.name for v in ratio.free_symbols}:
            return False
        required = {("nonzero", part) for part in ratio.as_numer_denom()}
        return _domain_substitutions(e, a, exp_domain, required, question, context) is not None
    except Exception:
        return False


def _verify_conic_geom_props(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    # Asymptote ± branch equations (e.g. y = ±(3/4)x)
    pm_e = _expand_pm_equations(exp_norm)
    pm_a = _expand_pm_equations(ans_norm)
    if pm_e is not None or pm_a is not None:
        lines_e = (
            pm_e
            if pm_e is not None
            else _split_top_level(_strip_outer_latex(exp_norm), _BRANCH_SEPS)
        )
        lines_a = (
            pm_a
            if pm_a is not None
            else _split_top_level(_strip_outer_latex(ans_norm), _BRANCH_SEPS)
        )
        if len(lines_e) == len(lines_a) == 2 and all("=" in ln for ln in lines_e + lines_a):
            if (
                _proportional_eq_equiv(
                    lines_e[0],
                    lines_a[0],
                    allow_complex_i=allow_complex,
                    bare_e_symbol=True,
                    question=q_str,
                )
                and _proportional_eq_equiv(
                    lines_e[1],
                    lines_a[1],
                    allow_complex_i=allow_complex,
                    bare_e_symbol=True,
                    question=q_str,
                )
            ) or (
                _proportional_eq_equiv(
                    lines_e[0],
                    lines_a[1],
                    allow_complex_i=allow_complex,
                    bare_e_symbol=True,
                    question=q_str,
                )
                and _proportional_eq_equiv(
                    lines_e[1],
                    lines_a[0],
                    allow_complex_i=allow_complex,
                    bare_e_symbol=True,
                    question=q_str,
                )
            ):
                return _sv_ok("双曲线渐近线方程等价。", exp_raw, ans_raw)
            if "渐近线" in q_str:
                return _make_math_fail(
                    "hm_hyperb_asymp_axis_swap",
                    "双曲线渐近线斜率 b/a 与 a/b 写反（令标准方程右端 1→0 即可验证）。"
                    if zh
                    else "Hyperbola asymptote slope b/a vs a/b swapped.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )

    # Single-letter scalar parameter assignment (e=... / a=...) BEFORE general equation check
    _e_strip = _strip_outer_latex(exp_norm)
    _a_strip = _strip_outer_latex(ans_norm)
    _m_e = re.fullmatch(r"([ea])\s*=\s*(.+)", _e_strip)
    _m_a = re.fullmatch(r"([ea])\s*=\s*(.+)", _a_strip)
    if _m_e and _m_a and _m_e.group(1) != _m_a.group(1):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "圆锥曲线几何参数符号不匹配。" if zh else "Conic parameter symbol mismatch.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    if (
        (_m_e and _m_a and _m_e.group(1) == _m_a.group(1))
        or (_m_e and "=" not in _a_strip)
        or (_m_a and "=" not in _e_strip)
    ):
        _e_rhs = _m_e.group(2).strip() if _m_e else _e_strip
        _a_rhs = _m_a.group(2).strip() if _m_a else _a_strip
        if "=" not in _e_rhs and "=" not in _a_rhs:
            se_p = _parse_safe_sympy(_e_rhs, allow_complex_i=allow_complex, bare_e_symbol=True)
            sa_p = _parse_safe_sympy(_a_rhs, allow_complex_i=allow_complex, bare_e_symbol=True)
            if se_p is not None and sa_p is not None:
                if _zero_equiv_blocked(
                    _e_rhs,
                    _a_rhs,
                    se_p,
                    sa_p,
                    allow_complex_i=allow_complex,
                    bare_e_symbol=True,
                    question=q_str,
                ):
                    return _make_math_fail(
                        _default_error_code(raw_bare_checker, subject_id),
                        f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                        if zh
                        else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                        subject_id=subject_id,
                        bare_checker=raw_bare_checker,
                        zh=zh,
                    )
                if _sympy_equiv(se_p, sa_p):
                    return _sv_ok("圆锥曲线离心率或几何参数等价。", exp_raw, ans_raw)
                if (
                    "渐近线" in q_str
                    and se_p.is_real
                    and sa_p.is_real
                    and _simplify_checked(se_p * sa_p - 1) == 0
                ):
                    return _make_math_fail(
                        "hm_hyperb_asymp_axis_swap",
                        "双曲线渐近线斜率倒置。",
                        subject_id=subject_id,
                        bare_checker=raw_bare_checker,
                        zh=zh,
                    )
                if (
                    ("椭圆" in q_str or "双曲线" in q_str or "离心率" in q_str)
                    and se_p.is_number
                    and sa_p.is_number
                    and se_p.is_real
                    and sa_p.is_real
                ):
                    if ("椭圆" in q_str and se_p < 1 and sa_p >= 1) or (
                        "双曲线" in q_str and se_p > 1 and sa_p <= 1
                    ):
                        return _make_math_fail(
                            "hm_conic_focus_ecc_err",
                            "椭圆 (a^2=b^2+c^2, e<1) 与双曲线 (c^2=a^2+b^2, e>1) 的焦点与离心率关系写反。"
                            if zh
                            else "Ellipse vs hyperbola a,b,c / eccentricity relation confused.",
                            subject_id=subject_id,
                            bare_checker=raw_bare_checker,
                            zh=zh,
                        )
                return _make_math_fail(
                    _default_error_code(raw_bare_checker, subject_id),
                    "圆锥曲线离心率或几何参数不匹配。"
                    if zh
                    else "Conic eccentricity or geometric parameter mismatch.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )

    if "=" in exp_norm and "=" in ans_norm:
        if _proportional_eq_equiv(
            exp_norm, ans_norm, allow_complex_i=allow_complex, bare_e_symbol=True, question=q_str
        ):
            return _sv_ok("圆锥曲线标准或几何方程等价。", exp_raw, ans_raw)

    # Parabola focus p/2 vs p or 2p
    if "抛物线" in q_str or "准线" in q_str:
        ve_raw = _parse_vector_tuple_raw(
            exp_norm, allow_complex_i=allow_complex, bare_e_symbol=True
        )
        va_raw = _parse_vector_tuple_raw(
            ans_norm, allow_complex_i=allow_complex, bare_e_symbol=True
        )
        if ve_raw is not None and va_raw is not None and len(ve_raw) == len(va_raw) == 2:
            ve = [v for _, v in ve_raw]
            va = [v for _, v in va_raw]
            if not any(
                _zero_equiv_blocked(
                    re_p,
                    ra_p,
                    xe,
                    xa,
                    allow_complex_i=allow_complex,
                    bare_e_symbol=True,
                    question=q_str,
                )
                for (re_p, xe), (ra_p, xa) in zip(ve_raw, va_raw)
            ) and all(_sympy_equiv(x, y) for x, y in zip(ve, va)):
                return _sv_ok("抛物线焦点坐标正确。", exp_raw, ans_raw)
            if any(
                ve[i] != 0
                and (
                    _sympy_equiv(va[i], 2 * ve[i])
                    or _sympy_equiv(va[i], 4 * ve[i])
                    or _sympy_equiv(va[i], ve[(i + 1) % 2])
                )
                for i in (0, 1)
            ):
                return _make_math_fail(
                    "hm_parabola_2p_half_p_err",
                    "抛物线 y^2=2px 焦点坐标为 (p/2, 0)，切勿误把 2p 或 p 当作焦点坐标。"
                    if zh
                    else "Parabola y^2=2px focus is (p/2, 0), not (p, 0) or (2p, 0).",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )

    # Ellipse vs Hyperbola eccentricity / focus swap
    _ce_rhs = re.sub(r"^[ea]\s*=\s*", "", _strip_outer_latex(exp_norm))
    _ca_rhs = re.sub(r"^[ea]\s*=\s*", "", _strip_outer_latex(ans_norm))
    se = _parse_safe_sympy(_ce_rhs, allow_complex_i=allow_complex, bare_e_symbol=True)
    sa = _parse_safe_sympy(_ca_rhs, allow_complex_i=allow_complex, bare_e_symbol=True)
    if se is not None and sa is not None:
        if _zero_equiv_blocked(
            _ce_rhs,
            _ca_rhs,
            se,
            sa,
            allow_complex_i=allow_complex,
            bare_e_symbol=True,
            question=q_str,
        ):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if _sympy_equiv(se, sa):
            return _sv_ok("圆锥曲线离心率或几何参数等价。", exp_raw, ans_raw)
        if "渐近线" in q_str and se.is_real and sa.is_real and _simplify_checked(se * sa - 1) == 0:
            return _make_math_fail(
                "hm_hyperb_asymp_axis_swap",
                "双曲线渐近线斜率倒置。",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if (
            ("椭圆" in q_str or "双曲线" in q_str or "离心率" in q_str)
            and se.is_number
            and sa.is_number
            and se.is_real
            and sa.is_real
        ):
            if ("椭圆" in q_str and se < 1 and sa >= 1) or (
                "双曲线" in q_str and se > 1 and sa <= 1
            ):
                return _make_math_fail(
                    "hm_conic_focus_ecc_err",
                    "椭圆 (a^2=b^2+c^2, e<1) 与双曲线 (c^2=a^2+b^2, e>1) 的焦点与离心率关系写反。"
                    if zh
                    else "Ellipse vs hyperbola a,b,c / eccentricity relation confused.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
    return None


def _verify_conic_vieta_step(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    problem_context: dict[str, Any] | None = None,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    try:
        import sympy as sp
    except Exception:
        return None

    # 1. Multi-kv bindings (Delta=..., x1+x2=..., x1*x2=...)
    kv_e = _parse_general_kv_bindings(exp_norm, allow_complex=allow_complex, bare_e_sym=True)
    kv_a = _parse_general_kv_bindings(ans_norm, allow_complex=allow_complex, bare_e_sym=True)
    if kv_e is not None or kv_a is not None:
        if (
            kv_e is not None
            and kv_a is not None
            and set(kv_e) == set(kv_a)
            and all(
                _kv_values_equiv(
                    kv_e[k],
                    kv_a[k],
                    allow_complex_i=allow_complex,
                    bare_e_symbol=True,
                    question=q_str,
                )
                for k in kv_e
            )
        ):
            return _sv_ok("圆锥曲线联立韦达多槽位绑定精确匹配。", exp_raw, ans_raw)
        if kv_e is not None and kv_a is not None:
            for sum_key in ("x1+x2", "y1+y2"):
                if (
                    sum_key in kv_e
                    and sum_key in kv_a
                    and kv_e[sum_key][0] == "sym"
                    and kv_a[sum_key][0] == "sym"
                ):
                    if _sympy_equiv(kv_e[sum_key][1], -kv_a[sum_key][1]):
                        return _make_math_fail(
                            "hm_vieta_asym_substitute_err",
                            "韦达定理两根之和 x1+x2 = -B/A 遗漏负号。"
                            if zh
                            else "Vieta sum x1+x2 = -B/A missed negative sign.",
                            subject_id=subject_id,
                            bare_checker=raw_bare_checker,
                            zh=zh,
                        )
        return _make_math_fail(
            "hm_conic_vieta_delta_miss",
            "联立韦达定理表达式或判别式 Δ>0 域不匹配。"
            if zh
            else "Conic Vieta elimination or discriminant mismatch.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # 2. Interval check for Delta > 0 domain
    if _parse_interval_union(exp_norm) is not None and _parse_interval_union(ans_norm) is not None:
        return _verify_interval_union_mono(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )

    # 3. Single-letter scalar parameter assignment (e=... / a=...) BEFORE elimination equation check
    _e_strip = _strip_outer_latex(exp_norm)
    _a_strip = _strip_outer_latex(ans_norm)
    _m_e = re.fullmatch(r"([ea])\s*=\s*(.+)", _e_strip)
    _m_a = re.fullmatch(r"([ea])\s*=\s*(.+)", _a_strip)
    if _m_e and _m_a and _m_e.group(1) != _m_a.group(1):
        return _make_math_fail(
            "hm_conic_vieta_delta_miss",
            "圆锥曲线参数符号不匹配。" if zh else "Conic parameter symbol mismatch.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    _scalar_param_cmp = (
        (_m_e and _m_a and _m_e.group(1) == _m_a.group(1))
        or (_m_e and "=" not in _a_strip)
        or (_m_a and "=" not in _e_strip)
    )

    # 4. Quadratic elimination equation check
    if not _scalar_param_cmp and "=" in exp_norm and "=" in ans_norm:
        if _proportional_eq_equiv(
            exp_norm, ans_norm, allow_complex_i=allow_complex, bare_e_symbol=True, question=q_str
        ):
            return _sv_ok("联立消元方程代数等价。", exp_raw, ans_raw)
        return _make_math_fail(
            "hm_conic_vieta_delta_miss",
            "直线与圆锥曲线联立消元二次方程系数有误。"
            if zh
            else "Elimination quadratic equation coefficients mismatch.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # 5. Chord length missing sqrt(1+k^2) check (also strip leading e=/a= on eccentricity/parameter)
    _ve_rhs = _m_e.group(2).strip() if _m_e else _e_strip
    _va_rhs = _m_a.group(2).strip() if _m_a else _a_strip
    se = _parse_safe_sympy(_ve_rhs, allow_complex_i=allow_complex, bare_e_symbol=True)
    sa = _parse_safe_sympy(_va_rhs, allow_complex_i=allow_complex, bare_e_symbol=True)
    if se is not None and sa is not None:
        if _zero_equiv_blocked(
            _ve_rhs,
            _va_rhs,
            se,
            sa,
            allow_complex_i=allow_complex,
            bare_e_symbol=True,
            question=q_str,
        ):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if _sympy_equiv(se, sa):
            return _sv_ok("弦长或目标代数表达式等价。", exp_raw, ans_raw)
        ctx = problem_context if isinstance(problem_context, dict) else {}
        k_val = ctx.get("slope_k") if ctx.get("slope_k") is not None else ctx.get("k")
        if k_val is not None:
            kv = _parse_safe_sympy(str(k_val))
            if kv is not None and sa != 0 and _sympy_equiv(se, sa * sp.sqrt(1 + kv**2)):
                return _make_math_fail(
                    "hm_chord_len_sqrt_1k2_miss",
                    "弦长公式遗漏了 √(1+k^2)（或 √(1+m^2)）因子。"
                    if zh
                    else "Chord length missed sqrt(1+k^2) factor.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
        if ("弦长" in q_str or "AB" in q_str) and sa != 0:
            try:
                rat_sq = _simplify_checked((se / sa) ** 2)
                if rat_sq.is_Rational and rat_sq > 1:
                    return _make_math_fail(
                        "hm_chord_len_sqrt_1k2_miss",
                        "弦长公式遗漏了 √(1+k^2)（或 √(1+m^2)）因子。"
                        if zh
                        else "Chord length missed sqrt(1+k^2) factor.",
                        subject_id=subject_id,
                        bare_checker=raw_bare_checker,
                        zh=zh,
                    )
            except Exception:
                pass
        if _scalar_param_cmp:
            return _make_math_fail(
                "hm_conic_vieta_delta_miss",
                "圆锥曲线离心率或参数计算结果不匹配。"
                if zh
                else "Conic eccentricity or parameter mismatch.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    return None


def _normalize_seq_subscripts(s: str) -> str:
    t = _strip_outer_latex(s)
    t = re.sub(
        r"([A-Za-z])_\{([A-Za-z])\s*\+\s*(\d+)\}",
        lambda m: f"{m.group(1)}_{m.group(2)}p{m.group(3)}",
        t,
    )
    t = re.sub(
        r"([A-Za-z])_\{([A-Za-z])\s*-\s*(\d+)\}",
        lambda m: f"{m.group(1)}_{m.group(2)}m{m.group(3)}",
        t,
    )
    return t


def _unwrap_tex_text_wrappers(s: str) -> str:
    """Unwrap \\text{...}, \\mathrm{...}, \\mbox{...} keeping inner content with boundary spaces."""
    out: list[str] = []
    n = len(s)
    i = 0
    pat = re.compile(r"\\(?:text|mathrm|mbox)\s*(?=\{)")
    while i < n:
        m = pat.match(s, i)
        if m:
            bal = _scan_balanced_delim(s, m.end(), "{", "}")
            if bal is not None:
                out.append(" ")
                out.append(_unwrap_tex_text_wrappers(bal[0]))
                out.append(" ")
                i = bal[1]
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


def _parse_seq_piecewise_raw(
    raw_str: str,
    *,
    allow_complex: bool = False,
) -> tuple[tuple[str, Any], tuple[str, Any]] | None:
    """Parse 2-branch sequence formula returning `((v1_raw, v1_expr), (v2_raw, v2_expr))`."""
    s = _normalize_seq_subscripts(raw_str)
    s = re.sub(r"^(?:a_n|S_n|a_\{n\}|S_\{n\})\s*=\s*", "", s).strip()
    m_cases = re.search(r"\\begin\{cases\}(.*?)\\end\{cases\}", s, flags=re.DOTALL)
    if m_cases:
        body = m_cases.group(1)
        parts = _split_top_level(body, (r"\\", ";", "；"))
    else:
        body = s
        parts = _split_top_level(body, (r"\\", ";", "；", "或者", "或", "和", "与", "且"))
        if len(parts) != 2:
            parts = _split_top_level(body, (",", "，"))
    if len(parts) != 2:
        return None
    v1_raw = ""
    v2_raw = ""
    v1_expr = None
    v2_expr = None
    _n1_cond = r"(?<![A-Za-z0-9_])n\s*=\s*1(?![A-Za-z0-9_])"
    _n2_cond = r"(?<![A-Za-z0-9_])n\s*(?:(?:>=|\\ge(?:qslant)?|≥)\s*2|>\s*1)(?![A-Za-z0-9_])"
    for p in parts:
        clean_p = re.sub(r"^(?:a_n|S_n|a_\{n\}|S_\{n\})\s*=\s*", "", p.strip())
        clean_p = _unwrap_tex_text_wrappers(clean_p)
        clean_p = re.sub(r"(?<![A-Za-z0-9_])(?:for|if|when)(?![A-Za-z0-9_])", " ", clean_p)
        is_n2 = bool(re.search(_n2_cond, clean_p))
        is_n1 = bool(re.search(_n1_cond, clean_p)) and not is_n2
        if is_n1:
            expr_part = re.sub(rf"\([^()]*{_n1_cond}[^()]*\)", "", clean_p)
            expr_part = re.sub(rf"(?:当\s*)?{_n1_cond}\s*(?:时)?", "", expr_part)
            expr_part = expr_part.strip(" &,，:;；")
            expr_part = re.sub(
                r"^(?:a_1|a_n|S_1|S_n|a_\{1\}|S_\{1\})\s*=\s*", "", expr_part
            ).strip()
            v1_raw = expr_part
            v1_expr = _parse_safe_sympy(expr_part, allow_complex_i=allow_complex)
        elif is_n2:
            expr_part = re.sub(rf"\([^()]*{_n2_cond}[^()]*\)", "", clean_p)
            expr_part = re.sub(
                r"[,，]?\s*(?<![A-Za-z0-9_])n\s*(?:\\in|∈)\s*[^,;&()]+", "", expr_part
            )
            expr_part = re.sub(rf"(?:当\s*)?{_n2_cond}\s*(?:时)?", "", expr_part)
            expr_part = expr_part.strip(" &,，:;；")
            expr_part = re.sub(r"^(?:a_n|S_n|a_\{n\}|S_\{n\})\s*=\s*", "", expr_part).strip()
            v2_raw = expr_part
            v2_expr = _parse_safe_sympy(expr_part, allow_complex_i=allow_complex)
        else:
            m_a1 = re.fullmatch(r"(?:a_1|S_1|a_\{1\}|S_\{1\})\s*=\s*(.+)", clean_p)
            if m_a1:
                v1_raw = m_a1.group(1).strip()
                v1_expr = _parse_safe_sympy(v1_raw, allow_complex_i=allow_complex)
    if v1_expr is not None and v2_expr is not None:
        return ((v1_raw, v1_expr), (v2_raw, v2_expr))
    return None


def _parse_seq_piecewise(raw_str: str) -> tuple[Any, Any] | None:
    """Parse 2-branch sequence formula `(val_n1, expr_n_ge_2)` if piecewise around n=1 vs n>=2."""
    parsed = _parse_seq_piecewise_raw(raw_str)
    if parsed is None:
        return None
    return (parsed[0][1], parsed[1][1])


def _verify_seq_general_sum(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    try:
        import sympy as sp
    except Exception:
        return None

    # Geometric sum q=1 omission guard
    if ("等比" in q_str or raw_bare_checker == "check_geom_q1_case") and (
        "q=1" in exp_raw.replace(" ", "") or "q = 1" in exp_raw
    ):
        if "q=1" not in ans_raw.replace(" ", "") and "q" in ans_raw:
            return _make_math_fail(
                "hm_geom_sum_q1_omitted",
                "含参等比数列求和漏讨论公比 q=1 的情况（q=1 时 S_n = n*a_1）。"
                if zh
                else "Geometric sum omitted q=1 branch.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    n_sym = sp.Symbol("n", real=True)
    pw_e = _parse_seq_piecewise_raw(exp_norm, allow_complex=allow_complex)
    pw_a = _parse_seq_piecewise_raw(ans_norm, allow_complex=allow_complex)

    if pw_e is not None and pw_a is not None:
        (v1_e_raw, v1_e), (e2_e_raw, e2_e) = pw_e
        (v1_a_raw, v1_a), (e2_a_raw, e2_a) = pw_a
        if _zero_equiv_blocked(
            v1_e_raw,
            v1_a_raw,
            v1_e,
            v1_a,
            allow_complex_i=allow_complex,
            question=q_str,
        ) or _zero_equiv_blocked(
            e2_e_raw,
            e2_a_raw,
            e2_e,
            e2_a,
            allow_complex_i=allow_complex,
            question=q_str,
        ):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"分段数列通项包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in piecewise sequence formula (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if _sympy_equiv(v1_e, v1_a) and _sympy_equiv(e2_e, e2_a):
            return _sv_ok("分段数列通项（n=1 与 n>=2）精确匹配。", exp_raw, ans_raw)
        if not _sympy_equiv(v1_e, v1_a):
            return _make_math_fail(
                "hm_seq_n1_not_checked",
                "分段通项 n=1 首项取值有误。" if zh else "Sequence n=1 piecewise value mismatch.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "数列 n>=2 通项公式不匹配。" if zh else "Sequence formula for n>=2 mismatch.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    e_clean = re.sub(r"^(?:a_n|S_n|a_np1|S_np1)\s*=\s*", "", _normalize_seq_subscripts(exp_norm))
    a_clean = re.sub(r"^(?:a_n|S_n|a_np1|S_np1)\s*=\s*", "", _normalize_seq_subscripts(ans_norm))

    # Recurrence relation / sequence equation check (e.g. a_{n+1} - a_n = 2 vs a_{n+1} = a_n + 2)
    e_sub_eq = _normalize_seq_subscripts(exp_norm)
    a_sub_eq = _normalize_seq_subscripts(ans_norm)
    if e_sub_eq.count("=") == 1 and a_sub_eq.count("=") == 1 and pw_e is None and pw_a is None:
        if _proportional_eq_equiv(
            e_sub_eq, a_sub_eq, allow_complex_i=allow_complex, question=q_str
        ):
            return _sv_ok("数列递推方程代数等价。", exp_raw, ans_raw)

    if pw_e is not None and pw_a is None:
        (v1_e_raw, v1_e), (e2_e_raw, e2_e) = pw_e
        sa = _parse_safe_sympy(a_clean, allow_complex_i=allow_complex)
        if sa is not None:
            if _zero_equiv_blocked(
                v1_e_raw,
                a_clean,
                v1_e,
                sa,
                allow_complex_i=allow_complex,
                question=q_str,
            ) or _zero_equiv_blocked(
                e2_e_raw,
                a_clean,
                e2_e,
                sa,
                allow_complex_i=allow_complex,
                question=q_str,
            ):
                return _make_math_fail(
                    _default_error_code(raw_bare_checker, subject_id),
                    f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                    if zh
                    else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            sa_n = sa.subs({s: n_sym for s in sa.free_symbols if s.name == "n"})
            e2_n = e2_e.subs({s: n_sym for s in e2_e.free_symbols if s.name == "n"})
            ge2_ok = all(
                _sympy_equiv(e2_n.subs(n_sym, k), sa_n.subs(n_sym, k)) for k in (2, 3, 4, 5)
            )
            n1_ok = _sympy_equiv(v1_e, sa_n.subs(n_sym, 1))
            if ge2_ok and n1_ok:
                return _sv_ok("数列通项（含 n=1 合并）精确等价。", exp_raw, ans_raw)
            if ge2_ok and not n1_ok:
                return _make_math_fail(
                    "hm_seq_n1_not_checked",
                    "由 S_n - S_{n-1} 求出的表达式在 n=1 时不成立，漏验 n=1 分段。"
                    if zh
                    else "Formula matches n>=2 but fails at n=1; piecewise split required.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )

    if pw_e is None and pw_a is not None:
        (v1_a_raw, v1_a), (e2_a_raw, e2_a) = pw_a
        se = _parse_safe_sympy(e_clean, allow_complex_i=allow_complex)
        if se is not None:
            se_n = se.subs({s: n_sym for s in se.free_symbols if s.name == "n"})
            se_n1 = se_n.subs(n_sym, 1) if se_n.has(n_sym) else se
            e_n1_raw = str(se_n1) if se_n.has(n_sym) else e_clean
            if _zero_equiv_blocked(
                e_n1_raw,
                v1_a_raw,
                se_n1,
                v1_a,
                allow_complex_i=allow_complex,
                question=q_str,
            ) or _zero_equiv_blocked(
                e_clean,
                e2_a_raw,
                se,
                e2_a,
                allow_complex_i=allow_complex,
                question=q_str,
            ):
                return _make_math_fail(
                    _default_error_code(raw_bare_checker, subject_id),
                    f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                    if zh
                    else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            e2_n = e2_a.subs({s: n_sym for s in e2_a.free_symbols if s.name == "n"})
            ge2_ok = all(
                _sympy_equiv(se_n.subs(n_sym, k), e2_n.subs(n_sym, k)) for k in (2, 3, 4, 5)
            )
            n1_ok = _sympy_equiv(se_n.subs(n_sym, 1), v1_a)
            if ge2_ok and n1_ok:
                return _sv_ok("数列通项（分段与合并等价）精确等价。", exp_raw, ans_raw)
            if ge2_ok and not n1_ok:
                return _make_math_fail(
                    "hm_seq_n1_not_checked",
                    "分段通项 n=1 首项取值与通项公式不匹配。"
                    if zh
                    else "Piecewise n=1 value fails to match expected formula.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )

    se = _parse_safe_sympy(e_clean, allow_complex_i=allow_complex)
    sa = _parse_safe_sympy(a_clean, allow_complex_i=allow_complex)
    if se is not None and sa is not None:
        if _zero_equiv_blocked(
            e_clean, a_clean, se, sa, allow_complex_i=allow_complex, question=q_str
        ):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if _sympy_equiv(se, sa):
            return _sv_ok("数列通项或求和公式精确等价。", exp_raw, ans_raw)
        se_n = se.subs({s: n_sym for s in se.free_symbols if s.name == "n"})
        sa_n = sa.subs({s: n_sym for s in sa.free_symbols if s.name == "n"})
        if se_n.has(n_sym) or sa_n.has(n_sym):
            ge2_ok = all(
                _sympy_equiv(se_n.subs(n_sym, k), sa_n.subs(n_sym, k)) for k in (2, 3, 4, 5)
            )
            n1_ok = _sympy_equiv(se_n.subs(n_sym, 1), sa_n.subs(n_sym, 1))
            if ge2_ok and not n1_ok:
                return _make_math_fail(
                    "hm_seq_n1_not_checked",
                    "表达式在 n>=2 时成立但 n=1 不匹配，请检验 a_1 = S_1。"
                    if zh
                    else "Matches for n>=2 but fails at n=1 (check a_1 = S_1).",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
        if _sympy_equiv(se, -sa):
            return _make_math_fail(
                "hm_seq_telescoping_rem",
                "数列求和大/小项或末项正负号错误。",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
    return None


def _verify_deriv_tangent_param(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    problem_context: dict[str, Any] | None = None,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    try:
        import sympy as sp
    except Exception:
        return None

    # 1. Interval parameter monotonicity check
    if _parse_interval_union(exp_norm) is not None and _parse_interval_union(ans_norm) is not None:
        return _verify_interval_union_mono(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )

    # 2. Multi-tangent line set check ("过点 P" yielding >=2 tangents)
    if "=" in exp_norm:
        e_parts = _split_top_level(_strip_outer_latex(exp_norm), _BRANCH_SEPS)
        a_parts = _split_top_level(_strip_outer_latex(ans_norm), _BRANCH_SEPS)
        if (
            all("=" in p for p in e_parts)
            and (len(e_parts) >= 2 or len(a_parts) >= 2)
            and all("=" in p for p in a_parts)
        ):
            matched_e: set[int] = set()
            all_a_matched = True
            for ap in a_parts:
                found = False
                for i, ep in enumerate(e_parts):
                    if i not in matched_e and _proportional_eq_equiv(
                        ep, ap, allow_complex_i=allow_complex, question=q_str
                    ):
                        matched_e.add(i)
                        found = True
                        break
                if not found:
                    all_a_matched = False
                    break
            if all_a_matched and len(matched_e) == len(e_parts):
                return _sv_ok("切线方程组全集匹配。", exp_raw, ans_raw)
            if len(e_parts) >= 2 and len(matched_e) >= 1 and len(matched_e) < len(e_parts):
                return _make_math_fail(
                    "hm_tangent_point_vs_pass",
                    "“过点 P”求切线需另设切点，漏掉了第二条切线（如竖直切线或另一切点切线）。"
                    if zh
                    else "Missing second tangent line for 'passing through P'.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                "切线方程与参考答案不一致。" if zh else "Tangent line equation mismatch.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    # 3. Symbolic derivative vs optional problem_context["func_expr"]
    e_s = re.sub(r"^(?:y'|f'\(x\)|g'\(x\))\s*=\s*", "", _strip_outer_latex(exp_norm))
    a_s = re.sub(r"^(?:y'|f'\(x\)|g'\(x\))\s*=\s*", "", _strip_outer_latex(ans_norm))
    se = _parse_safe_sympy(e_s, allow_complex_i=allow_complex)
    sa = _parse_safe_sympy(a_s, allow_complex_i=allow_complex)
    ctx = problem_context if isinstance(problem_context, dict) else {}
    if sa is not None and ctx.get("func_expr"):
        f_sym = _parse_safe_sympy(str(ctx["func_expr"]))
        if f_sym is not None:
            x_syms = [s for s in f_sym.free_symbols if s.name == "x"]
            if x_syms and _simplify_checked(sp.diff(f_sym, x_syms[0]) - sa) == 0:
                return _sv_ok("导数符号求导精确等价。", exp_raw, ans_raw)

    if se is not None and sa is not None:
        if _zero_equiv_blocked(e_s, a_s, se, sa, allow_complex_i=allow_complex, question=q_str):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if _sympy_equiv(se, sa):
            return _sv_ok("导数或切线斜率结果等价。", exp_raw, ans_raw)
        if "导数" in q_str and ("f'(" in q_str or "lim" in q_str.lower()):
            return _make_math_fail(
                "hm_deriv_def_h_coef_err",
                "导数定义极限分子分母增量系数比 (a-b)/c 计算有误。"
                if zh
                else "Derivative definition limit increment ratio error.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if "极值" in q_str:
            return _make_math_fail(
                "hm_deriv_sign_not_checked",
                "极值点必须验证驻点左右两侧导数变号。"
                if zh
                else "Stationary point must change derivative sign to be an extremum.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
    return None


def _preparse_comb_perm(s: str) -> str:
    t = _strip_outer_latex(s)
    t = re.sub(r"\\binom\{([^{}]+)\}\{([^{}]+)\}", r"binomial(\1,\2)", t)
    t = re.sub(r"C_\{([^{}]+)\}\^\{([^{}]+)\}", r"binomial(\1,\2)", t)
    t = re.sub(r"C_(\d+)\^(\d+)", r"binomial(\1,\2)", t)
    t = re.sub(r"C\s*\(\s*([^,()]+)\s*,\s*([^,()]+)\s*\)", r"binomial(\1,\2)", t)

    def permutation(match: re.Match[str]) -> str:
        raw_n, raw_k = match.groups()
        if not raw_n.strip().isdecimal() or not raw_k.strip().isdecimal():
            raise ValueError("Only integer permutation arguments are supported")
        n, k = int(raw_n), int(raw_k)
        if not 0 <= k <= n <= 1000 or k > 170:
            raise ValueError("Permutation outside the arithmetic budget")
        result = math.perm(n, k)
        if result.bit_length() > 1024:
            raise ValueError("Permutation result too large")
        return f"({result})"

    t = re.sub(r"A_\{([^{}]+)\}\^\{([^{}]+)\}", permutation, t)
    t = re.sub(r"A_(\d+)\^(\d+)", permutation, t)
    t = re.sub(r"A\s*\(\s*([^,()]+)\s*,\s*([^,()]+)\s*\)", permutation, t)
    return t


def _eval_counting_sympy(s: str, *, allow_complex_i: bool = False) -> Any:
    if not _bounded_math_text(s, 1024, scalar=True):
        return None
    try:
        source = _preparse_comb_perm(s)
        factorial = re.fullmatch(r"factorial\(\s*(\d+)\s*\)", source)
        if factorial:
            import sympy as sp

            n = int(factorial[1])
            return sp.Integer(math.factorial(n)) if n <= 170 else None
        if "factorial" in source:
            return None
        # In particular, binomial arguments pass the same checks as a
        # binomial embedded in a larger expression before SymPy sees them.
        return _parse_safe_sympy(source, allow_complex_i=allow_complex_i)
    except (ArithmeticError, ValueError, TypeError):
        return None


def _verify_counting_binom_coeff(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    problem_context: dict[str, Any] | None = None,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    import math

    e = _eval_counting_sympy(exp_norm, allow_complex_i=allow_complex)
    a = _eval_counting_sympy(ans_norm, allow_complex_i=allow_complex)
    if e is None or a is None:
        return None

    if _zero_equiv_blocked(exp_norm, ans_norm, e, a, allow_complex_i=allow_complex, question=q_str):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
            if zh
            else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    if _sympy_equiv(e, a):
        return _sv_ok("排列组合或二项式系数精确匹配。", exp_raw, ans_raw)

    ctx = problem_context if isinstance(problem_context, dict) else {}
    n_v = ctx.get("n")
    r_v = ctx.get("r")
    if e.is_Integer and a.is_Integer:
        ei, ai = int(e), int(a)
        is_explicit_nr = (
            isinstance(n_v, int)
            and isinstance(r_v, int)
            and 0 <= r_v <= n_v
            and (
                (ei == math.comb(n_v, r_v) and ai == math.perm(n_v, r_v))
                or (ei == math.perm(n_v, r_v) and ai == math.comb(n_v, r_v))
            )
        )
        is_factorial_swap = (
            ei > 0
            and ai > 0
            and (
                (ai % ei == 0 and ai // ei in {2, 6, 24, 120, 720})
                or (ei % ai == 0 and ei // ai in {2, 6, 24, 120, 720})
            )
            and (
                raw_bare_checker == "check_counting_perm"
                or any(k in q_str for k in ("组合", "排列", "分组", "选"))
            )
        )
        if is_explicit_nr or is_factorial_swap:
            return _make_math_fail(
                "hm_comb_perm_order_err",
                "排列 A(n,r)（有序）与组合 C(n,r)（无序）混淆或平均分组漏除 k!。"
                if zh
                else "Swapped ordered permutation and unordered combination.",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    if any(k in q_str for k in ("二项", "展开式", "系数")):
        return _make_math_fail(
            "hm_binom_coeff_vs_term",
            "请区分二项式系数 C(n,r) 与该项的完整系数（含底数幂与负号）。"
            if zh
            else "Distinguish binomial coeff C(n,r) from full term coefficient.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    if any(k in q_str for k in ("隔板", "非负整数解", "空盒")):
        return _make_math_fail(
            "hm_stars_bars_zero_bound",
            "隔板法允许空盒时须先借球转化为每盒至少 1 个（C(n+k-1, k-1)）。"
            if zh
            else "Stars-and-bars with empty bins requires adding k virtual items.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    return _make_math_fail(
        _default_error_code(raw_bare_checker, subject_id),
        f"计数或二项式计算结果不匹配（期望 {exp_raw}，实际 {ans_raw}）。",
        subject_id=subject_id,
        bare_checker=raw_bare_checker,
        zh=zh,
    )


_PMF_SEPARATORS = (",", "，", ";", "；", "、", "和")


def _school_pmf_fields(text: str) -> bool:
    raw = _strip_outer_latex(text)
    return raw.startswith("[") or len(_split_top_level(raw, _PMF_SEPARATORS, keep_empty=True)) > 1


def _school_pmf_row(raw: str, normalized: str, deadline: float) -> tuple[bool, dict[Any, Any]]:
    """Return probabilities indexed by explicit outcomes or by column position."""
    import sympy as sp

    support = None
    if raw.startswith("{"):
        data = _load_numeric_json(raw)
        if not isinstance(data, dict):
            raise ValueError("Expected a distribution object")
        prob_keys = data.keys() & {"pmf", "probs", "probabilities"}
        label_keys = data.keys() & {"values", "x", "xs", "support", "outcomes"}
        if len(prob_keys) != 1 or len(label_keys) > 1 or data.keys() - (prob_keys | label_keys):
            raise ValueError("Ambiguous probability columns")
        cells = data[prob_keys.pop()]
        if label_keys:
            support = data[label_keys.pop()]
            if not isinstance(support, list):
                raise ValueError("Invalid distribution support")
    else:
        text = _strip_outer_latex(normalized)
        if text.startswith("[") and text.endswith("]"):
            text = text[1:-1]
        cells = _split_top_level(text, _PMF_SEPARATORS, keep_empty=True)
    if (
        not isinstance(cells, list)
        or not 1 <= len(cells) <= 64
        or (support is not None and len(cells) != len(support))
    ):
        raise ValueError("Invalid distribution shape")

    def scalar(cell: Any, *, probability: bool) -> Any:
        if time.monotonic() >= deadline or type(cell) not in (str, int):
            raise ValueError("Invalid distribution cell")
        text = str(cell).strip()
        if probability:
            text = _preprocess_prob_expr(text)
        restrictions: _Domain = set()
        value = _parse_safe_sympy(text, conditions=restrictions)
        if (
            value is None
            or restrictions
            or not value.is_number
            or not value.is_finite
            or not value.is_real
            or sp.count_ops(value) > 32
        ):
            raise ValueError("Expected a finite numeric distribution entry")
        if value.is_zero and _zero_equiv_blocked("0", text, sp.S.Zero, value):
            raise ValueError("Extraneous symbol in distribution entry")
        if probability and (not value.is_nonnegative or not (1 - value).is_nonnegative):
            raise ValueError("Probability outside [0,1]")
        return value

    row = {}
    cost = 0
    for i, cell in enumerate(cells):
        outcome = i if support is None else scalar(support[i], probability=False)
        if outcome in row:
            raise ValueError("Repeated outcome")
        value = scalar(cell, probability=True)
        cost += _est_terms(value)
        if cost > _MUL_TERM_CAP:
            raise ValueError("Distribution arithmetic too large")
        row[outcome] = value
    if time.monotonic() >= deadline or not _sympy_equiv(sum(row.values()), sp.S.One):
        raise ValueError("Distribution not normalized")
    return support is not None, row


def _school_pmf_matches(exp_raw: str, ans_raw: str, exp_norm: str, ans_norm: str) -> bool:
    deadline = time.monotonic() + 0.25
    try:
        labeled, expected = _school_pmf_row(exp_raw, exp_norm, deadline)
        submitted_labeled, submitted = _school_pmf_row(ans_raw, ans_norm, deadline)
        return (
            labeled == submitted_labeled
            and expected.keys() == submitted.keys()
            and all(
                time.monotonic() < deadline and _sympy_equiv(value, submitted[outcome])
                for outcome, value in expected.items()
            )
            and time.monotonic() < deadline
        )
    except (ValueError, TypeError, ArithmeticError, LookupError, RecursionError):
        return False


def _school_stat_field(raw: str, normalized: str) -> tuple[str, str, str]:
    """Separate a named quantity from its value without discarding the event."""
    event = _event_field(raw)
    if event is not None:
        return "P", event[0], event[1]
    text = _strip_outer_latex(normalized)
    match = re.fullmatch(r"(P|Pr|E|D|Var|r|chi2)\s*(?:\(([^()]{1,128})\))?\s*=\s*(.+)", text)
    if not match:
        return "", "", text
    kind = {"Pr": "P", "Var": "D"}.get(match[1], match[1])
    return kind, re.sub(r"\s+", "", match[2] or ""), match[3]


def _school_stat_targets_match(
    expected: tuple[str, str, str],
    answer: tuple[str, str, str],
    question: str,
    context: dict[str, Any] | None,
) -> bool:
    e_kind, e_arg, e_value = expected
    a_kind, a_arg, a_value = answer
    if not e_kind or not a_kind:
        return not (e_kind and "=" in a_value or a_kind and "=" in e_value)
    if e_kind != a_kind:
        return False
    if e_arg == a_arg:
        return True
    if not e_arg or not a_arg:
        return False
    if e_kind == "P":
        if any(ch in e_arg + a_arg for ch in "|∩∪"):
            return False
        return _inequalities_equiv(e_arg, a_arg, question=question, context=context) is True
    if e_kind in ("D", "E"):
        left, right, domain_ok = _parse_school_pair(
            e_arg, a_arg, question=question, context=context
        )
        return domain_ok and _sympy_equiv(left, right)
    return False


def _verify_prob_dist_stats_reg(
    exp_raw: str,
    ans_raw: str,
    exp_norm: str,
    ans_norm: str,
    q_str: str,
    *,
    raw_bare_checker: str,
    subject_id: str,
    zh: bool,
    problem_context: dict[str, Any] | None = None,
    allow_complex: bool = False,
) -> StemVerifyResult | None:
    if raw_bare_checker == "check_coord_stat" and subject_id == "j_math":
        return None

    field_e = _school_stat_field(exp_raw, exp_norm)
    field_a = _school_stat_field(ans_raw, ans_norm)
    kind = field_e[0] or field_a[0]
    if not _school_stat_targets_match(field_e, field_a, q_str, problem_context):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "请核对所求事件、随机变量和统计量。"
            if zh
            else "Check the event, random variable and statistic.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # 1. Regression equation check
    if (
        not kind
        and "=" in exp_norm
        and "=" in ans_norm
        and not any(op in exp_norm + ans_norm for op in ("<", ">"))
    ):
        if _proportional_eq_equiv(
            exp_norm, ans_norm, allow_complex_i=allow_complex, question=q_str
        ):
            return _sv_ok("线性回归方程精确等价。", exp_raw, ans_raw)
        if "回归" in q_str:
            return _make_math_fail(
                "hm_reg_r_chi2_interpret_err",
                "回归方程必过样本中心点 (x̄, ȳ)，请核对斜率与截距。"
                if zh
                else "Regression line must pass through (x_bar, y_bar).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    # 2. A distribution table cannot fall through to unordered root matching.
    if re.search(r'"(?:probs|pmf|probabilities)"\s*:', exp_raw + " " + ans_raw) or (
        any(k in q_str for k in ("分布列", "PMF"))
        and (_school_pmf_fields(exp_norm) or _school_pmf_fields(ans_norm))
    ):
        if _school_pmf_matches(exp_raw, ans_raw, exp_norm, ans_norm):
            return _sv_ok("各取值对应的概率相同且总和为 1。", exp_raw, ans_raw)
        return _make_math_fail(
            "hm_rv_pmf_sum_not_one",
            "请核对各取值对应的概率，确保每项都在 0 到 1 之间且总和为 1。"
            if zh
            else "Check the outcomes, individual probabilities and total.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    # 3. Compare the values only once the requested quantities agree.
    _pe_rhs, _pa_rhs = field_e[2], field_a[2]
    probability = kind == "P" or (
        not kind
        and "概率" in q_str
        and not any(k in q_str for k in ("密度", "方差", "期望", "均值", "个数", "次数"))
    )
    correlation = kind == "r" or (
        not kind and ("相关系数" in q_str or re.search(r"\br\s*=", q_str))
    )
    se, sa, defined = _parse_school_pair(
        _preprocess_prob_expr(_pe_rhs) if probability else _pe_rhs,
        _preprocess_prob_expr(_pa_rhs) if probability else _pa_rhs,
        question=q_str,
        context=problem_context,
        allow_complex_i=allow_complex,
    )
    if not defined and (kind or se is not None and sa is not None):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "请检查统计量的表达式和定义域。" if zh else "Check the expression and its domain.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    if se is not None and sa is not None:
        for value in (se, sa):
            if not value.is_number:
                continue
            if correlation and not (1 - abs(value)).is_nonnegative:
                return _make_math_fail(
                    "hm_corr_r_causality_or_range_err",
                    "样本相关系数 r 必须满足 -1 ≤ r ≤ 1。"
                    if zh
                    else "Correlation coefficient r must lie in [-1, 1].",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            if probability and (not value.is_nonnegative or not (1 - value).is_nonnegative):
                return _make_math_fail(
                    _default_error_code(raw_bare_checker, subject_id),
                    "概率必须在 0 和 1 之间。" if zh else "A probability must be in [0, 1].",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            if kind in {"D", "chi2"} and not value.is_nonnegative:
                return _make_math_fail(
                    _default_error_code(raw_bare_checker, subject_id),
                    "方差和卡方统计量不能为负。"
                    if zh
                    else "Variance and chi-square statistics cannot be negative.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
        if _zero_equiv_blocked(
            _pe_rhs, _pa_rhs, se, sa, allow_complex_i=allow_complex, question=q_str
        ):
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
                if zh
                else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if _sympy_equiv(se, sa):
            return _sv_ok("概率与统计结果精确匹配。", exp_raw, ans_raw)
        try:
            ef = float(se.evalf())
            af = float(sa.evalf())
            tol = 1e-3 if any(k in q_str for k in ("卡方", "chi", "χ", "独立性检验")) else 1e-4
            if _school_rounding_matches(se, sa, _pe_rhs, _pa_rhs, absolute_limit=tol):
                return _sv_ok("概率或统计近似值在精度容差内匹配。", exp_raw, ans_raw)

            # Variance linear transformation D(aX+b) = a^2 * D(X) trap: student answered a*D(X) or a*D(X)+b
            ctx = problem_context if isinstance(problem_context, dict) else {}
            lin_a = ctx.get("a")
            lin_b = ctx.get("b", 0)
            if lin_a is None:
                m_var = re.search(
                    r"(?:D|Var|s\^2_?)\s*\(\s*([+-]?\d+(?:\.\d+)?(?:/\d+)?)\s*\*?\s*[XYZxyz](?:\s*([+-]\s*\d+(?:\.\d+)?(?:/\d+)?))?\s*\)",
                    q_str,
                )
                if m_var:
                    lin_a = m_var.group(1)
                    lin_b = m_var.group(2).replace(" ", "") if m_var.group(2) else 0
            if lin_a is not None:
                ka = float(_parse_safe_sympy(str(lin_a)).evalf())
                kb = float(_parse_safe_sympy(str(lin_b)).evalf()) if lin_b else 0.0
                if abs(ka) not in (0.0, 1.0):
                    dx = ef / (ka * ka)
                    if (
                        abs(af - ka * dx) < 1e-5
                        or abs(af - abs(ka) * dx) < 1e-5
                        or abs(af - (ka * dx + kb)) < 1e-5
                        or abs(af - (ef + kb)) < 1e-5
                    ):
                        return _make_math_fail(
                            "hm_rv_var_linear_no_sq",
                            "随机变量/样本线性变换方差 D(aX+b) = a^2 D(X)，切勿漏平方 a 或加常数 b。"
                            if zh
                            else "Linear variance scaling is D(aX+b) = a^2 D(X), not a*D(X)+b.",
                            subject_id=subject_id,
                            bare_checker=raw_bare_checker,
                            zh=zh,
                        )

            # Normal distribution half/double or sigma^2 confusion
            if "正态" in q_str or "N(" in q_str:
                if abs(af - 2.0 * ef) < 1e-3 or abs(2.0 * af - ef) < 1e-3:
                    return _make_math_fail(
                        "hm_normal_sigma_sq_confuse",
                        "N(μ, σ^2) 第二参数是方差 σ^2，且单侧概率需利用对称性除以 2。"
                        if zh
                        else "Check sigma=sqrt(sigma^2) and symmetry factor /2 in Normal distribution.",
                        subject_id=subject_id,
                        bare_checker=raw_bare_checker,
                        zh=zh,
                    )

            # Histogram height vs area (ratio equals bin width)
            if (
                "直方图" in q_str
                and ef != 0
                and abs(af / ef - round(af / ef)) < 1e-4
                and abs(af / ef) >= 2
            ):
                return _make_math_fail(
                    "hm_hist_height_as_freq",
                    "频率分布直方图纵轴是“频率/组距”，面积（高度×组距）才是频率。"
                    if zh
                    else "Histogram frequency equals area (height * bin_width), not height.",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
        except Exception:
            pass
    return None


def _school_option_label(raw: str) -> bool:
    """Recognize a displayed choice as a label, never as a parsed scalar."""
    if raw.count("$") % 2 or _INVALID_SCALAR.search(raw) or re.search(r"\d{101}|[+\-]{17}", raw):
        return False
    # An identical finite number on a choice card needs no symbolic work.
    token = raw[1:-1].strip() if raw.startswith("$") and raw.endswith("$") else raw
    if len(token) <= 96:
        number = re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+|[0-9]+/([0-9]+))", token)
        if number:
            return number[1] is None or int(number[1]) != 0
    if not re.search(r"[\u4e00-\u9fff]", raw) and not (
        raw.startswith("$")
        and raw.endswith("$")
        and (re.search(r"[,，]|\\circ", raw) or len(re.findall(r"[<>=]", raw)) > 1)
    ):
        return False
    # Only presentation commands in the textbook notation. Nothing in an
    # option label is executed, and matching uses the full original text.
    notation = {
        "infty",
        "pi",
        "sqrt",
        "frac",
        "pm",
        "cup",
        "circ",
        "ln",
        "sin",
        "cos",
        "tan",
        "bar",
        "lvert",
        "rvert",
        "mathbb",
        "cdot",
        "ne",
        "le",
        "theta",
        "ge",
        "setminus",
        "in",
    }
    if any(cmd not in notation for cmd in re.findall(r"\\([A-Za-z]+)", raw)):
        return False
    if any(
        name not in _FUNC_SET for name in re.findall(r"(?<![\\A-Za-z])([A-Za-z]{2,})\s*\(", raw)
    ):
        return False
    parts = raw.split("$")
    if len(parts) > 65:
        return False
    deadline = time.monotonic() + 0.25
    for slot in parts[1::2]:
        if not slot.strip() or time.monotonic() >= deadline:
            return False
        if re.fullmatch(r"[\d.eE()+*/^\s-]+", slot) and _parse_safe_sympy(slot) is None:
            return False
    return time.monotonic() < deadline


def verify_math_school_answer(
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
    """Verify K-12 math answer across all math_school.* checkers + §5.4.1 aliases."""
    zh = (language or "zh").startswith("zh")
    raw_bare_checker = checker.split(".")[-1] if "." in checker else checker
    bare_checker = _CHECKER_ALIASES.get(raw_bare_checker, raw_bare_checker)

    exp_raw = str(expected or "").strip()
    ans_raw = str(answer or "").strip()
    if len(exp_raw) <= 4096 and len(ans_raw) <= 4096:
        brackets = str.maketrans("（）［］", "()[]")
        exp_raw, ans_raw = exp_raw.translate(brackets), ans_raw.translate(brackets)
    if not _bounded_math_text(exp_raw, 4096) or not _bounded_math_text(ans_raw, 4096):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "表达式过长或括号不完整。" if zh else "Answer too long or unbalanced.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    if not ans_raw:
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "作答为空。",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    if distractor_misconceptions:
        for d_key, d_code in distractor_misconceptions.items():
            if ans_raw == d_key or _strip_outer_latex(ans_raw) == _strip_outer_latex(d_key):
                return _sv_fail(
                    d_code, details=f"命中干扰项误区 ({d_key})。", expected_answer=exp_raw, zh=zh
                )

    if (
        exp_raw == ans_raw
        and checker in {"choice.exact_with_misconception", "exact_with_misconception"}
        and _school_option_label(exp_raw)
    ):
        return _sv_ok("所选选项与参考选项完全一致。", exp_raw, ans_raw)

    # JSON payload & geometry/solid bypass BEFORE colloquial math normalization (protects {...} from math_scripts stripping)
    is_json_payload = (exp_raw.startswith("{") and exp_raw.endswith("}")) or (
        ans_raw.startswith("{") and ans_raw.endswith("}")
    )
    if bare_checker == "check_solid_net_view" or (
        is_json_payload
        and any(
            k in exp_raw
            for k in ('"net"', '"opposite_faces"', '"height_matrix"', '"front"', '"top"', '"left"')
        )
    ):
        return _verify_solid_net_view(
            exp_raw, ans_raw, bare_checker=raw_bare_checker, subject_id=subject_id, zh=zh
        )
    if bare_checker in ("check_geom_proof_chain", "check_triangle_cong") or (
        is_json_payload
        and any(
            k in exp_raw for k in ('"tri1"', '"congruence"', '"theorem"', '"aux_line"', '"steps"')
        )
    ):
        geom_res = _verify_geom_proof_chain(
            exp_raw, ans_raw, bare_checker=raw_bare_checker, subject_id=subject_id, zh=zh
        )
        if geom_res is not None:
            return geom_res

    exp_norm, _ = normalize_colloquial_math(exp_raw, math_scripts=True)
    ans_norm, _ = normalize_colloquial_math(ans_raw, math_scripts=True)

    q_str = question or ""
    allow_complex = (subject_id == "h_math") and (
        bare_checker == "check_complex_arith_mod_conj"
        or any(k in q_str for k in ("复数", "虚数", "共轭", "纯虚数", "虚部", "实部", "辐角"))
        or any(k in (q_str + " " + exp_raw) for k in ("\\mathrm{i}", "\\mathbf{i}", "\\text{i}"))
        or bool(
            re.search(
                r"(?<![A-Za-z0-9_\\])(?:\d+(?:\.\d+)?\*?)?i(?![A-Za-z0-9_])",
                exp_raw,
            )
            or re.search(
                r"(?<![A-Za-z0-9_\\])(?:\d+(?:\.\d+)?\*?)?i(?![A-Za-z0-9_])",
                q_str,
            )
        )
    )
    has_euler_exp = bool(
        re.search(
            r"\\exp(?![A-Za-z])|\bexp\s*\(|(?<![A-Za-z_\\])e\s*\^\s*[\{\(]?\s*[+-]?\s*(?:\d+\s*\*?\s*)?[A-Za-z]",
            exp_raw + " " + ans_raw,
        )
    )
    bare_e_sym = (not has_euler_exp) and (
        bare_checker in ("check_conic_geom_props", "check_conic_vieta_step")
        or "离心率" in q_str
        or (not bare_checker and any(k in q_str for k in ("椭圆", "双曲线")))
    )

    sym_e, sym_a, domain_ok = _parse_school_pair(
        exp_norm,
        ans_norm,
        question=q_str,
        context=problem_context,
        allow_complex_i=allow_complex,
        bare_e_symbol=bare_e_sym,
    )
    if sym_e is not None and sym_a is not None and not domain_ok:
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "请检查作答是否在原式的整个定义域上有意义。"
            if zh
            else "Check that the answer is defined throughout the original domain.",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )
    if _zero_equiv_blocked(
        exp_norm,
        ans_norm,
        sym_e,
        sym_a,
        allow_complex_i=allow_complex,
        bare_e_symbol=bare_e_sym,
        question=q_str,
    ):
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            f"作答包含多余的单位或符号（期望 {exp_raw}，实际 {ans_raw}）。"
            if zh
            else f"Unexpected unit or symbol in answer (expected {exp_raw}, got {ans_raw}).",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    if bare_checker == "check_angle_dms_calc" or any(ch in exp_raw for ch in ("°", "′", "″")):
        dms_res = _verify_angle_dms_calc(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
        )
        if dms_res is not None:
            return dms_res

    if bare_checker == "check_inv_prop_area":
        inv_res = _verify_inv_prop_area(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            allow_complex=allow_complex,
            q_str=q_str,
        )
        if inv_res is not None:
            return inv_res

    if bare_checker == "check_radical_simplest":
        rad_res = _verify_radical_simplest(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
        )
        if rad_res is not None:
            return rad_res

    if bare_checker == "check_similarity_scale":
        sim_res = _verify_similarity_scale(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            allow_complex=allow_complex,
            q_str=q_str,
        )
        if sim_res is not None:
            return sim_res

    # Dispatch 12 canonical h_math symbolic engines (and routed legacy v1 aliases)
    if bare_checker == "check_complex_arith_mod_conj":
        c_res = _verify_complex_arith_mod_conj(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
        )
        if c_res is not None:
            return c_res
    elif bare_checker in ("check_interval_union_mono", "check_log_domain", "check_domain_guard"):
        iv_res = _verify_interval_union_mono(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )
        if iv_res is not None:
            return iv_res
    elif bare_checker == "check_parity_symmetry_period":
        p_res = _verify_parity_symmetry_period(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            allow_complex=allow_complex,
        )
        if p_res is not None:
            return p_res
    elif bare_checker == "check_trig_identity_simplify":
        t_res = _verify_trig_identity_simplify(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )
        if t_res is not None:
            return t_res
    elif bare_checker == "check_space_normal_vec":
        v_res = _verify_space_normal_vec(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )
        if v_res is not None:
            return v_res
    elif bare_checker == "check_solid_angle_dist":
        sa_res = _verify_solid_angle_dist(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )
        if sa_res is not None:
            return sa_res
    elif bare_checker == "check_conic_geom_props":
        cg_res = _verify_conic_geom_props(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            allow_complex=allow_complex,
        )
        if cg_res is not None:
            return cg_res
    elif bare_checker == "check_conic_vieta_step":
        cv_res = _verify_conic_vieta_step(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )
        if cv_res is not None:
            return cv_res
    elif bare_checker == "check_seq_general_sum":
        sq_res = _verify_seq_general_sum(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            allow_complex=allow_complex,
        )
        if sq_res is not None:
            return sq_res
    elif (
        bare_checker == "check_deriv_tangent_param" and "@" not in exp_norm and "@" not in ans_norm
    ):
        dt_res = _verify_deriv_tangent_param(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )
        if dt_res is not None:
            return dt_res
    elif bare_checker == "check_counting_binom_coeff":
        cb_res = _verify_counting_binom_coeff(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )
        if cb_res is not None:
            return cb_res
    elif bare_checker == "check_prob_dist_stats_reg":
        pr_res = _verify_prob_dist_stats_reg(
            exp_raw,
            ans_raw,
            exp_norm,
            ans_norm,
            q_str,
            raw_bare_checker=raw_bare_checker,
            subject_id=subject_id,
            zh=zh,
            problem_context=problem_context,
            allow_complex=allow_complex,
        )
        if pr_res is not None:
            return pr_res

    ne_empty = _strip_outer_latex(exp_norm) in ("EMPTYSET", "空集")
    na_empty = _strip_outer_latex(ans_norm) in ("EMPTYSET", "空集")
    if ne_empty or na_empty:
        if ne_empty and na_empty:
            return _sv_ok("空集表示正确。", exp_raw, ans_raw)
        return _make_math_fail(
            "hm_empty_set_omitted"
            if raw_bare_checker == "check_empty_set_case" or subject_id == "h_math"
            else _default_error_code(raw_bare_checker, subject_id),
            "集合包含或空集情况遗漏或误判。",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    def solution_pair(parser, reference, submitted):
        # Each grammar attempt owns its conditions. Never carry partial
        # restrictions from an unsuccessful parse to a different notation.
        expected_domain: _Domain = set()
        student_domain: _Domain = set()
        left = parser(
            reference,
            allow_complex=allow_complex,
            bare_e_sym=bare_e_sym,
            conditions=expected_domain,
        )
        right = parser(
            submitted, allow_complex=allow_complex, bare_e_sym=bare_e_sym, conditions=student_domain
        )
        if left is None or right is None:
            return left, right, False
        if student_domain - expected_domain:
            import sympy as sp

            if (
                _domain_substitutions(
                    sp.S.Zero, sp.S.Zero, expected_domain, student_domain, q_str, problem_context
                )
                is None
            ):
                return left, right, False
        return left, right, True

    def parse_values(fields, *, allow_complex, bare_e_sym, conditions):
        return [
            _parse_safe_sympy(
                part, allow_complex_i=allow_complex, bare_e_symbol=bare_e_sym, conditions=conditions
            )
            for part in fields
        ]

    vb_e, vb_a, fields_ok = solution_pair(_parse_var_bindings_raw, exp_norm, ans_norm)
    if vb_e is not None and vb_a is not None:
        if (
            fields_ok
            and set(vb_e) == set(vb_a)
            and not any(
                _zero_equiv_blocked(
                    vb_e[k][0],
                    vb_a[k][0],
                    vb_e[k][1],
                    vb_a[k][1],
                    allow_complex_i=allow_complex,
                    bare_e_symbol=bare_e_sym,
                    question=q_str,
                )
                for k in vb_e
            )
            and all(_sympy_equiv(vb_e[k][1], vb_a[k][1]) for k in vb_e)
        ):
            return _sv_ok("方程组变量解集精确匹配。", exp_raw, ans_raw)
        return _make_math_fail(
            "jm_linear_sys_elim_err"
            if subject_id != "h_math"
            else _default_error_code(raw_bare_checker, subject_id),
            "方程组各变量对应值不一致。",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    kv_e, kv_a, fields_ok = solution_pair(_parse_general_kv_bindings, exp_norm, ans_norm)
    if kv_e is not None or kv_a is not None:
        if (
            fields_ok
            and kv_e is not None
            and kv_a is not None
            and set(kv_e) == set(kv_a)
            and all(
                _kv_values_equiv(
                    kv_e[k],
                    kv_a[k],
                    allow_complex_i=allow_complex,
                    bare_e_symbol=bare_e_sym,
                    question=q_str,
                )
                for k in kv_e
            )
        ):
            return _sv_ok("多槽位键值对绑定精确匹配。", exp_raw, ans_raw)
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "多槽位参数或极值绑定不一致。",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    bs_e, bs_a, fields_ok = solution_pair(_parse_braced_set_raw, exp_norm, ans_norm)
    if bs_e is not None and bs_a is not None:
        if fields_ok and _raw_sets_equiv(
            bs_e,
            bs_a,
            allow_complex_i=allow_complex,
            bare_e_symbol=bare_e_sym,
            question=q_str,
        ):
            return _sv_ok("集合元素等价（无序匹配）。", exp_raw, ans_raw)
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "集合元素不匹配。",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    iv_e = _parse_interval_union(exp_norm, allow_complex_i=allow_complex)
    iv_a = _parse_interval_union(ans_norm, allow_complex_i=allow_complex)
    if iv_e is not None and iv_a is not None:
        is_monotone_ctx = raw_bare_checker == "check_monotone_intervals" or any(
            k in q_str for k in ("单调", "增区间", "减区间", "递增区间", "递减区间")
        )
        if (
            subject_id != "j_math"
            and is_monotone_ctx
            and len(iv_e) >= 2
            and re.search(r"\\cup|∪", ans_raw)
        ):
            return _make_math_fail(
                "hm_monotone_interval_union",
                "不连续的单调区间不能用并集符号 ∪ 连接，请用逗号或“和”分开书写。",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )
        if not _interval_zero_blocked(
            exp_norm, ans_norm, iv_e, iv_a, allow_complex_i=allow_complex, question=q_str
        ) and _intervals_equiv(iv_e, iv_a):
            return _sv_ok("区间及开闭端点完全等价。", exp_raw, ans_raw)
        if raw_bare_checker == "check_log_domain" or any(
            k in q_str.lower() for k in ("log", "ln", "对数")
        ):
            return _make_math_fail(
                "hm_log_arg_domain_drop",
                "区间端点遗漏对数真数大于零的定义域约束。",
                subject_id=subject_id or "h_math",
                bare_checker=raw_bare_checker or "check_log_domain",
                zh=zh,
            )
        return _make_math_fail(
            "domain_boundary_omitted"
            if raw_bare_checker == "check_domain_guard"
            else _default_error_code(raw_bare_checker, subject_id),
            "区间端点、开闭括号或并集分支不一致。",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    coord_re = re.compile(r"^\(([^()]+)\)$")
    cm_e = coord_re.fullmatch(_strip_outer_latex(exp_norm))
    cm_a = coord_re.fullmatch(_strip_outer_latex(ans_norm))
    if cm_e and cm_a:
        ce_parts = _split_top_level(cm_e.group(1), (",", "，"), keep_empty=True)
        ca_parts = _split_top_level(cm_a.group(1), (",", "，"), keep_empty=True)
        if (
            2 <= len(ce_parts) <= 64
            and len(ce_parts) == len(ca_parts)
            and all(ce_parts)
            and all(ca_parts)
        ):
            ve, va, fields_ok = solution_pair(parse_values, ce_parts, ca_parts)
            if all(x is not None for x in ve) and all(x is not None for x in va):
                if (
                    fields_ok
                    and not any(
                        _zero_equiv_blocked(
                            ce_p,
                            ca_p,
                            xe,
                            xa,
                            allow_complex_i=allow_complex,
                            bare_e_symbol=bare_e_sym,
                            question=q_str,
                        )
                        for ce_p, ca_p, xe, xa in zip(ce_parts, ca_parts, ve, va, strict=True)
                    )
                    and all(_sympy_equiv(x, y) for x, y in zip(ve, va, strict=True))
                ):
                    return _sv_ok("有序坐标/向量分量匹配。", exp_raw, ans_raw)
                return _make_math_fail(
                    _default_error_code(raw_bare_checker, subject_id),
                    "有序坐标/向量分量不匹配。",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )

    target_e: set[str] = set()
    target_a: set[str] = set()
    br_e = _split_solution_branches(exp_norm, targets=target_e)
    br_a = _split_solution_branches(ans_norm, targets=target_a)
    if br_e is not None and br_a is not None:
        ve, va, fields_ok = solution_pair(parse_values, br_e, br_a)
        if all(x is not None for x in ve) and all(x is not None for x in va):
            if (
                fields_ok
                and not (target_e and target_a and target_e != target_a)
                and _raw_sets_equiv(
                    list(zip(br_e, ve, strict=True)),
                    list(zip(br_a, va, strict=True)),
                    allow_complex_i=allow_complex,
                    bare_e_symbol=bare_e_sym,
                    question=q_str,
                )
            ):
                return _sv_ok("多根解集等价。", exp_raw, ans_raw)
            if raw_bare_checker == "check_denom_nonzero" and len(va) > len(ve):
                return _make_math_fail(
                    "jm_rational_eq_extraneous",
                    "未检验分母不为零，保留了增根。",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                "多分支解不匹配。",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    if "!=" in exp_norm or "!=" in ans_norm:
        if exp_raw == ans_raw and exp_raw.count("$") == 2:
            # Validate the inline exclusion even for a verbatim explanatory sentence.
            before, condition, after = exp_raw.split("$")
            prose = before + after
            if prose.strip() and _safe_text_match(prose, prose):
                exp_norm, _ = normalize_colloquial_math(condition, math_scripts=True)
                ans_norm = exp_norm
        # A lone exclusion compares complementary equations. Mixed systems
        # must also preserve every bound and the branch to which it belongs.
        if all(_INEQ_OP_RE.findall(side) == ["!="] for side in (exp_norm, ans_norm)):
            matches = _proportional_eq_equiv(
                exp_norm.replace("!=", "="),
                ans_norm.replace("!=", "="),
                allow_complex_i=allow_complex,
                bare_e_symbol=bare_e_sym,
                question=q_str,
                context=problem_context,
            )
        else:
            matches = _inequalities_equiv(
                exp_norm,
                ans_norm,
                allow_complex_i=allow_complex,
                bare_e_symbol=bare_e_sym,
                question=q_str,
                context=problem_context,
            )
        if matches:
            return _sv_ok("不等关系的排除条件一致。", exp_raw, ans_raw)
        return _make_math_fail(
            _default_error_code(raw_bare_checker, subject_id),
            "请核对不等关系两侧的表达式和排除条件。",
            subject_id=subject_id,
            bare_checker=raw_bare_checker,
            zh=zh,
        )

    if _INEQ_OP_RE.search(exp_norm) and _INEQ_OP_RE.search(ans_norm):
        ineq_ok = _inequalities_equiv(
            exp_norm,
            ans_norm,
            allow_complex_i=allow_complex,
            question=q_str,
            context=problem_context,
            bare_e_symbol=bare_e_sym,
        )
        if ineq_ok is True:
            return _sv_ok("不等式等价（含方向与边界一致）。", exp_raw, ans_raw)
        if ineq_ok is False:
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"不等式方向、边界或解集与参考答案不一致（期望 {exp_raw}，实际 {ans_raw}）。",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    if (
        "=" in exp_norm
        and "=" in ans_norm
        and not any(op in exp_norm + ans_norm for op in ("<", ">", "\\le", "\\ge", "≤", "≥"))
    ):
        if exp_norm.count("=") == 1 and ans_norm.count("=") == 1:
            elhs, erhs = (p.strip() for p in exp_norm.split("=", 1))
            alhs, arhs = (p.strip() for p in ans_norm.split("=", 1))
            if re.sub(r"\s+", "", elhs) == re.sub(r"\s+", "", alhs):
                ap_rhs = _check_anti_parrot_canonical(
                    raw_bare_checker, erhs, arhs, subject_id=subject_id, zh=zh
                )
                if ap_rhs is not None:
                    return ap_rhs
            eq_ok = _proportional_eq_equiv(
                exp_norm,
                ans_norm,
                allow_complex_i=allow_complex,
                bare_e_symbol=bare_e_sym,
                question=q_str,
                context=problem_context,
            )
            if eq_ok:
                return _sv_ok("方程或函数解析式代数等价。", exp_raw, ans_raw)
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                f"方程或函数解析式与参考答案不一致（期望 {exp_raw}，实际 {ans_raw}）。",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

    if raw_bare_checker == "check_factor_complete":
        fe = _count_nontrivial_factors(exp_norm, allow_complex_i=allow_complex)
        fa = _count_nontrivial_factors(ans_norm, allow_complex_i=allow_complex)
        if (
            fe is not None
            and fa is not None
            and not _zero_equiv_blocked(
                exp_norm,
                ans_norm,
                fe[0],
                fa[0],
                allow_complex_i=allow_complex,
                bare_e_symbol=bare_e_sym,
                question=q_str,
            )
            and _sympy_equiv(fe[0], fa[0])
        ):
            if not getattr(fe[0], "is_number", False) and _is_factor_incomplete(exp_norm, ans_norm):
                return _make_math_fail(
                    "jm_factor_incomplete",
                    "因式分解不彻底（需分解为与参考答案等价的最简乘积形式）。",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            return _sv_ok("因式分解彻底且代数等价。", exp_raw, ans_raw)

    if domain_ok:
        if _sympy_equiv(sym_e, sym_a):
            ap_res = _check_anti_parrot_canonical(
                raw_bare_checker, exp_norm, ans_norm, subject_id=subject_id, zh=zh
            )
            if ap_res is not None:
                return ap_res
            return _sv_ok("数学表达式精确等价。", exp_raw, ans_raw)

        if strictness_profile == "junior" and _school_rounding_matches(
            sym_e, sym_a, exp_norm, ans_norm
        ):
            return _sv_ok("数学数值在初中舍入容差内匹配。", exp_raw, ans_raw)

        if _sympy_equiv(sym_e, -sym_a):
            if raw_bare_checker in (
                "check_sign_flip",
                "check_abs_branches",
                "check_vec_dot_sign",
                "check_trig_quadrant",
            ):
                return _make_math_fail(
                    _default_error_code(raw_bare_checker, subject_id),
                    "结果符号相反（正负号错误）。",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            if subject_id != "h_math" and raw_bare_checker in ("", "check_sign_flip"):
                return _make_math_fail(
                    "jm_paren_minus_partial",
                    "结果与标准答案互为相反数（去括号或移项漏变号）。",
                    subject_id=subject_id,
                    bare_checker=raw_bare_checker,
                    zh=zh,
                )
            return _make_math_fail(
                _default_error_code(raw_bare_checker, subject_id),
                "结果符号相反。",
                subject_id=subject_id,
                bare_checker=raw_bare_checker,
                zh=zh,
            )

        if raw_bare_checker in ("check_freshman_dream", ""):
            try:
                import sympy as sp

                diff = sp.expand(sym_e - sym_a)
                if isinstance(diff, sp.Mul) and len(diff.free_symbols) >= 2 and diff.has(2, -2):
                    if subject_id != "h_math":
                        return _make_math_fail(
                            "jm_freshman_dream_sq",
                            "完全平方公式漏掉交叉项 2ab。",
                            subject_id=subject_id,
                            bare_checker=raw_bare_checker,
                            zh=zh,
                        )
                    return _make_math_fail(
                        "formula_misapplied",
                        "完全平方展开或根式公式误用。",
                        subject_id=subject_id,
                        bare_checker=raw_bare_checker,
                        zh=zh,
                    )
            except Exception:
                pass

    if not bare_e_sym and not allow_complex:
        # A single assignment label may be omitted. Parse its right side
        # with the same bounded grammar instead of retrying invalid math.
        lhs_e, rhs_e = _split_math_lhs(exp_norm)
        lhs_a, rhs_a = _split_math_lhs(ans_norm)
        if not (lhs_e and lhs_a and lhs_e != lhs_a):
            from deeptutor.services.practice.answers import normalize_digit_groups

            rhs_e, rhs_a = normalize_digit_groups(rhs_e), normalize_digit_groups(rhs_a)
            if rhs_e != exp_norm or rhs_a != ans_norm:
                label_e, label_a, label_ok = _parse_school_pair(
                    rhs_e, rhs_a, question=q_str, context=problem_context
                )
                if (
                    label_ok
                    and _sympy_equiv(label_e, label_a)
                    and not _zero_equiv_blocked(
                        rhs_e,
                        rhs_a,
                        label_e,
                        label_a,
                        question=q_str,
                    )
                ):
                    return _sv_ok("数学表达式符号等价。", exp_raw, ans_raw)

    if _safe_text_match(exp_norm, ans_norm):
        return _sv_ok("数学作答表述一致。", exp_raw, ans_raw)

    # Guard IEEE-754 float underflow / overflow (e.g. 1e-400) or non-matching scalar-vs-list inputs when no checker requested
    if not raw_bare_checker and (
        re.search(r"\b\d+(?:\.\d+)?[eE][+-]?\d{3,}\b", exp_raw + " " + ans_raw)
        or ((sym_e is None or sym_a is None) and not ("=" in exp_norm and "=" in ans_norm))
    ):
        return None

    return _make_math_fail(
        _default_error_code(raw_bare_checker, subject_id),
        f"数学作答与参考答案不一致（期望 {exp_raw}，实际 {ans_raw}）。",
        subject_id=subject_id,
        bare_checker=raw_bare_checker,
        zh=zh,
    )


def _scan_balanced_delim(
    text: str, pos: int, open_ch: str, close_ch: str
) -> tuple[str, int] | None:
    if pos < 0 or pos >= len(text) or text[pos] != open_ch:
        return None
    depth = 0
    for i in range(pos, len(text)):
        ch = text[i]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[pos + 1 : i], i + 1
    return None


def _extract_rational_denominators(src_blob: str) -> list[str]:
    """Extract rational denominators with balanced braces/parentheses support."""
    s = re.sub(r"\\(?:left|right)\b", "", src_blob or "")
    dens: list[str] = []
    n = len(s)
    frac_re = re.compile(r"\\(?:d|t)?frac\s*")
    i = 0
    while i < n:
        fm = frac_re.match(s, i)
        if fm:
            j = fm.end()
            if j < n and s[j] == "{":
                num_bal = _scan_balanced_delim(s, j, "{", "}")
                if num_bal is not None:
                    k = num_bal[1]
                    while k < n and s[k].isspace():
                        k += 1
                    if k < n and s[k] == "{":
                        den_bal = _scan_balanced_delim(s, k, "{", "}")
                        if den_bal is not None:
                            if den_bal[0].strip():
                                dens.append(den_bal[0].strip())
                            i = fm.end()
                            continue
        if s[i] == "/":
            j = i + 1
            while j < n and s[j].isspace():
                j += 1
            if j < n and s[j] == "(":
                bal = _scan_balanced_delim(s, j, "(", ")")
                if bal is not None and bal[0].strip():
                    dens.append(bal[0].strip())
                    i = j + 1
                    continue
            elif j < n and s[j] == "{":
                bal = _scan_balanced_delim(s, j, "{", "}")
                if bal is not None and bal[0].strip():
                    dens.append(bal[0].strip())
                    i = j + 1
                    continue
            else:
                am = re.match(r"[A-Za-z0-9_]+", s[j:])
                if am:
                    dens.append(am.group(0))
                    i = j + am.end()
                    continue
        i += 1
    return dens


def _extract_log_arguments(src_blob: str) -> list[str]:
    """Extract log/ln/lg arguments with balanced parentheses/braces support."""
    s = re.sub(r"\\(?:left|right)\b", "", src_blob or "")
    args: list[str] = []
    log_re = re.compile(r"(?<![A-Za-z_])\\?(?:ln|log|lg)(?:_\{[^{}]+\}|_\d+|_[A-Za-z0-9])?\s*")
    n = len(s)
    pos = 0
    while pos < n:
        m = log_re.search(s, pos)
        if not m:
            break
        j = m.end()
        if j < n and s[j] in "({":
            close_ch = ")" if s[j] == "(" else "}"
            bal = _scan_balanced_delim(s, j, s[j], close_ch)
            if bal is not None and bal[0].strip():
                args.append(bal[0].strip())
            pos = j + 1
        else:
            pos = m.end()
    return args


def verify_math_school_steps(
    steps: list[str],
    *,
    expected_answer: str = "",
    question: str = "",
    subject_id: str = "",
    checker: str = "",
    language: str = "zh",
    strictness_profile: Literal["junior", "senior", "university"] | None = None,
) -> dict[str, Any] | None:
    """Check multi-step school math derivations for algebraic/calculus/domain errors."""
    zh = (language or "zh").startswith("zh")
    errors: list[dict[str, Any]] = []
    q = question or ""
    bare_checker = checker.split(".")[-1] if "." in checker else checker
    if not _bounded_step_batch(steps):
        return None
    non_empty_indices = [i for i, s in enumerate(steps) if str(s or "").strip()]
    last_non_empty_idx = non_empty_indices[-1] if non_empty_indices else -1
    verified_indices: set[int] = set()

    for idx, step in enumerate(steps):
        raw_st = str(step or "").strip()
        if not raw_st:
            continue
        norm_st, _ = normalize_colloquial_math(raw_st, math_scripts=True)

        if re.search(
            r"\([^)]+[+-][^)]+\)\s*\^\{?2\}?\s*=\s*[A-Za-z0-9]+\^\{?2\}?\s*[+-]\s*[A-Za-z0-9]+\^\{?2\}?(?!\s*[+-]\s*2)",
            norm_st,
        ):
            errors.append(
                {
                    "step_index": idx,
                    "error_type": "jm_freshman_dream_sq"
                    if subject_id != "h_math"
                    else "formula_misapplied",
                    "detail": "误将 (a±b)² 写成 a²±b²，漏掉了 2ab 项。",
                }
            )
            continue

        if ("不等式" in q or "<" in norm_st or ">" in norm_st) and idx > 0:
            prev_st, _ = normalize_colloquial_math(str(steps[idx - 1] or ""), math_scripts=True)
            m_prev = re.search(r"-\s*(\d+)\s*([A-Za-z])\s*([<>])\s*([+-]?\d+)", prev_st)
            m_curr = re.search(r"^\s*([A-Za-z])\s*([<>])\s*([+-]?\d+(?:/\d+)?)", norm_st)
            if (
                m_prev
                and m_curr
                and m_prev.group(2) == m_curr.group(1)
                and m_prev.group(3) == m_curr.group(2)
            ):
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "jm_ineq_neg_no_flip",
                        "detail": "不等式两边同时除以负数时未改变不等号方向。",
                    }
                )
                continue

        if ("S_n" in norm_st or "Sn" in norm_st) and ("S_{n-1}" in raw_st or "S_(n-1)" in norm_st):
            full_text = "\n".join(str(s) for s in steps)
            if "n=1" not in full_text and "n = 1" not in full_text and "a_1" not in full_text:
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "hm_seq_n1_not_checked",
                        "detail": "由 S_n - S_{n-1} 求通项公式时，未单独检验 n=1 时是否满足。",
                    }
                )
                continue

        if "等比数列" in q and (
            "1-q" in norm_st.replace(" ", "") or "q-1" in norm_st.replace(" ", "")
        ):
            full_text = "\n".join(str(s) for s in steps)
            if (
                "q=1" not in full_text
                and "q = 1" not in full_text
                and "q≠1" not in full_text
                and "q!=1" not in full_text
            ):
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": "hm_geom_sum_q1_omitted",
                        "detail": "使用等比数列求和公式时需先讨论公比 q=1 与 q≠1 的情况。",
                    }
                )
                continue

        # Rational equation denominator zero check (extraneous root) & Log argument > 0 domain check
        m_var_assign = re.fullmatch(r"^\s*([A-Za-z])(?:_?\d+)?\s*=\s*(.+)$", norm_st)
        if m_var_assign:
            var_name = m_var_assign.group(1)
            val_sym = _parse_safe_sympy(m_var_assign.group(2))
            if val_sym is not None:
                import sympy as sp

                var_sym = sp.Symbol(var_name)
                src_blob = f"{q}\n" + "\n".join(str(s) for s in steps[:idx])
                # 1. Check denominators in rational equations (\frac{num}{den} or /(expr))
                den_candidates = _extract_rational_denominators(src_blob)
                extr_hit = False
                for den_raw in den_candidates:
                    if var_name not in den_raw:
                        continue
                    den_e = _parse_safe_sympy(den_raw)
                    if den_e is not None:
                        try:
                            match_syms = [s for s in den_e.free_symbols if s.name == var_name]
                            if not match_syms:
                                continue
                            if _simplify_checked(den_e.subs(match_syms[0], val_sym)) == 0:
                                errors.append(
                                    {
                                        "step_index": idx,
                                        "error_type": "jm_rational_eq_extraneous",
                                        "detail": f"代入 {var_name}={val_sym} 使分母 ({den_raw}) 为 0，属于增根未舍去。",
                                    }
                                )
                                extr_hit = True
                                break
                        except Exception:
                            pass
                if extr_hit:
                    continue

                # 2. Check log/ln argument <= 0 domain violation
                log_args = _extract_log_arguments(src_blob)
                log_hit = False
                for arg_raw in log_args:
                    if var_name not in arg_raw:
                        continue
                    arg_e = _parse_safe_sympy(arg_raw)
                    if arg_e is not None:
                        try:
                            match_syms = [s for s in arg_e.free_symbols if s.name == var_name]
                            if not match_syms:
                                continue
                            sub_val = arg_e.subs(match_syms[0], val_sym)
                            if (
                                sub_val.is_number
                                and sub_val.is_real
                                and float(sub_val.evalf()) <= 0
                            ):
                                errors.append(
                                    {
                                        "step_index": idx,
                                        "error_type": "hm_log_arg_domain_drop",
                                        "detail": f"代入 {var_name}={val_sym} 使对数真数 ({arg_raw}) ≤ 0，未检验对数定义域。",
                                    }
                                )
                                log_hit = True
                                break
                        except Exception:
                            pass
                if log_hit:
                    continue

        m_eq = re.fullmatch(
            r"^\s*(?:[xyzabckmntpq]|y'|f'\(x\)|a_n|S_n|x_1|x_2|\\Delta|Delta)\s*=\s*(.+)$",
            norm_st,
        )
        if m_eq and idx == last_non_empty_idx and expected_answer:
            fin = verify_math_school_answer(
                expected_answer,
                norm_st,
                question=question,
                checker=bare_checker,
                subject_id=subject_id,
                language=language,
            )
            if fin is not None and fin.passed is False and fin.misconception_code:
                errors.append(
                    {
                        "step_index": idx,
                        "error_type": fin.misconception_code,
                        "detail": str((fin.details or {}).get("message") or fin.zero_spoiler_hint),
                    }
                )
            elif fin is not None and fin.passed is True:
                verified_indices.add(idx)

    if not errors:
        verified_all = bool(non_empty_indices) and len(verified_indices) == len(non_empty_indices)
        if not verified_all:
            return None

    earliest = errors[0]["step_index"] if errors else None
    return {
        "all_valid": earliest is None,
        "verified_all": earliest is None,
        "earliest_error_step": (earliest + 1) if earliest is not None else None,
        "earliest_error_index": earliest,
        "earliest_error_text": str(steps[earliest]) if earliest is not None else "",
        "errors": errors,
        "misconception_code": errors[0]["error_type"] if errors else "",
        "verification_tier": "stem_math_school",
        "details": errors[0]["detail"]
        if errors
        else ("数学推导步骤校验通过。" if zh else "School math steps verified."),
    }
