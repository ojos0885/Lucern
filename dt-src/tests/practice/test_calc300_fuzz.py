"""Reproducible end-to-end sweeps over every Calc300 level.

Set LUCERN_CALC300_FUZZ_SEEDS to the number of draws per level for longer runs.
The default always includes the curriculum seed and two independent draws.
For a failure, select its level with -k and repeat at least draw + 1 seeds.
"""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
import gc
import os
import random
import re

import pytest
import sympy as sp

from deeptutor.services.practice.calc_drill import (
    DEFAULT_UGLY_FILTER,
    generate_problem,
    load_curriculum,
)
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_verifiers.univ_stem import (
    _holds_on_interval,
    _parse_calc_sympy,
    _real_domain_conditions,
    parse_matrix_literal,
    parse_vector_or_multiset_literal,
)
from tests.practice._sympy_timing import collect_pending_cycles

_LEVELS = tuple(load_curriculum())
_DRAWS = max(3, int(os.getenv("LUCERN_CALC300_FUZZ_SEEDS", "3")))
_X, _Y, _Z, _T, _C = sp.symbols("x y z t C", real=True)


class _RecordingFilter:
    """Capture the exact SymPy operands of the selected seed, including retries."""

    def __init__(self):
        self.attempts = 0
        self.accepted = False
        self.expressions = ()

    def is_clean_problem(self, *, expressions, prompt_latex, expected_latex):
        self.attempts += 1
        self.expressions = expressions
        self.accepted = DEFAULT_UGLY_FILTER.is_clean_problem(
            expressions=expressions, prompt_latex=prompt_latex, expected_latex=expected_latex
        )
        return self.accepted


def _scalar(latex, *, conditions=None):
    value = _parse_calc_sympy(latex, conditions=conditions)
    assert value is not None, latex
    assert not value.has(sp.I, sp.oo, -sp.oo, sp.zoo, sp.nan), latex
    if not value.free_symbols:
        assert value.is_finite and value.is_real, latex
    return value


def _scalar_at(latex, point):
    if not point:
        return _scalar(latex)
    point = {v: sp.Integer(n) if isinstance(n, int) else n for v, n in point.items()}
    guards = set()
    expr = _scalar(latex, conditions=guards)
    assert not _real_domain_conditions(guards, point), (latex, point)
    value = expr.subs(point)
    assert value.is_real and value.is_finite, (latex, point)
    return expr


def _kernel(latex, interval):
    """Check the original real domain before pairing odd terms or cancelling factors."""
    guards = set()
    expr = _scalar(latex, conditions=guards)
    for mode, arg in _real_domain_conditions(guards, {}):
        # Variable-limit templates have no restrictions on the integration variable.
        assert interval is not None, (latex, mode, arg)
        if mode == "nonzero" and interval == sp.Interval(0, sp.pi / 2):
            # On the first quadrant these powers are nonnegative and the
            # two bases cannot vanish at the same point, even at a bound.
            if any(arg == sp.sin(_X) ** k + sp.cos(_X) ** k for k in range(2, 8)):
                continue
        assert _holds_on_interval(mode, arg, {"x": interval}, sp), (latex, mode, arg, interval)
    return expr


def _same(a, b):
    if a != b:
        difference = a - b
        if difference.has(sp.tan(_X / 2)):
            difference = sp.cancel(difference.rewrite(sp.tan))
        assert sp.simplify(difference) == 0, (a, b)


def _matrix_case(problem, expressions):
    matrix, result = expressions
    assert _printed_matrix(problem.prompt_latex) == matrix
    actual = parse_matrix_literal(problem.expected_answer)
    assert actual == result
    if problem.generator_id == "la_block_adj_inv":
        assert matrix * result == sp.eye(matrix.rows)
    else:
        assert problem.generator_id == "la_param_linear_sys"
        assert matrix[:, :-1].det() != 0
        assert matrix[:, :-1] * result == matrix[:, -1]
    wrong = actual.copy()
    wrong[0, 0] += 1
    return str(wrong.tolist())


def _spectrum_case(problem, expressions):
    actual = parse_vector_or_multiset_literal(problem.expected_answer)
    assert actual is not None
    assert _printed_matrix(problem.prompt_latex) == expressions[0]
    assert expressions[0].is_symmetric()
    assert Counter(actual) == Counter(expressions[0].eigenvals())
    wrong = list(actual)
    wrong[0] += 1
    return str(wrong)


@lru_cache(maxsize=4096)
def _verify_limit(prompt, kind, answer):
    """Recompute from the printed problem. Do not reuse the generator parameters."""
    if kind == "lim_monotone_recurrence":
        start, relation, _ = prompt.split(r",\;")
        iterate = _scalar(relation.split(" = ")[1].replace("x_n", "x"))
        x1 = sp.Integer(start.split(" = ")[1])
        first = iterate.subs(_X, x1)
        assert x1.is_positive and first.is_positive and answer.is_positive
        # The Newton mean can overshoot once before converging from above.
        second = iterate.subs(_X, first)
        assert min(first, answer) <= second <= max(first, answer)
        _same(iterate.subs(_X, answer), answer)
        assert abs(iterate.diff(_X).subs(_X, answer)) < 1
        return
    spec = re.fullmatch(r"\\lim_\{([xn]) \\to ([^}]+)\} (.+)", prompt)
    assert spec
    _, point, body = spec.groups()
    n, k = sp.symbols("n k", real=True)
    if kind == "lim_riemann_sum":
        factor, term = body.split(r"\sum_{k=1}^{n}")
        kernel = n * (_scalar(factor) if factor.strip() else 1) * _scalar(term).subs(k, n * _X)
        kernel = sp.cancel(kernel)
        assert kernel.free_symbols <= {_X}
        _same(sp.integrate(kernel, (_X, 0, 1)), answer)
    elif kind == "lim_squeeze":
        if r"\lfloor" in body:
            assert point == "0^+"
            for error in ("0", "1"):
                bound = _scalar(body.replace(r"\lfloor", "(").replace(r"\rfloor", f"-{error})"))
                _same(sp.limit(bound, _X, 0, dir="+"), answer)
        elif r"\sum" in body:
            term = _scalar(body.split(r"\sum_{k=1}^{n}")[1])
            for end in (1, n):
                _same(sp.limit(n * term.subs(k, end), n, sp.oo), answer)
        elif r"\sin" in body:
            term = _scalar(body)
            for bound in (-1, 1):
                _same(
                    sp.limit(term.replace(sp.sin, lambda arg: sp.Integer(bound)), n, sp.oo), answer
                )
        else:
            bases = [int(b) for b in re.findall(r"(\d+)\^n", body)]
            assert len(bases) == 3 and min(bases) > 0
            _same(sp.Integer(max(bases)), answer)
    else:
        at = sp.oo if r"\infty" in point else _scalar(point)
        if kind == "lim_one_inf_power":
            # The base and exponent are separate trusted fields of this family.
            lhs, rhs = body.removeprefix(r"\left(").split(r"\right)^{")
            base, exponent = _scalar(lhs), _scalar(rhs.removesuffix("}"))
            assert sp.limit(base, _X, at) == 1
            _same(sp.exp(sp.limit((base - 1) * exponent, _X, at)), answer)
        else:
            _same(sp.limit(_scalar(body), _X, at, dir="-" if at == sp.oo else "+-"), answer)


@lru_cache(maxsize=2048)
def _verify_derivative(prompt, kind, answer):
    if kind in {"deriv_implicit", "mv_chain_partial"}:
        if prompt.startswith("z = "):
            _verify_partial(prompt, answer)
            return
        left, right = prompt.split(r",\;", 1)[0].split(" = ", 1)
        coords = re.search(r"_\{\(([-\d,]+)\)\}$", prompt)
        assert coords
        values = [int(v) for v in coords[1].split(",")]
        variables = (_X, _Y, _Z)[: len(values)]
        point = dict(zip(variables, values, strict=True))
        equation = _scalar_at(left, point) - _scalar_at(right, point)
        _same(equation.subs(point), 0)
        for log in equation.atoms(sp.log):
            assert log.args[0].subs(point) > 0
        jacobian = equation.diff(variables[-1]).subs(point)
        assert jacobian != 0
        _same(answer, -equation.diff(_X).subs(point) / jacobian)
    elif kind == "deriv_parametric_2nd":
        x_str, y_str, derivative = prompt.split(r",\;")
        t = _scalar(derivative.split("t=", 1)[1][:-1]) if "t=" in derivative else None
        point = {_T: t} if t is not None else None
        x, y = (_scalar_at(v.split(" = ")[1], point) for v in (x_str, y_str))
        dx = x.diff(_T)
        second = (dx * y.diff(_T, 2) - y.diff(_T) * x.diff(_T, 2)) / dx**3
        if t is not None:
            assert dx.subs(_T, t) != 0
            second = second.subs(_T, t)
        _same(second, answer)
    elif kind == "deriv_log_power":
        formula, derivative = prompt.split(r",\;")
        t = int(re.search(r"\((\d+)\)", derivative)[1])
        f = _scalar_at(formula.split(" = ")[1], {_X: t})
        _same(f.diff(_X).subs(_X, t), answer)
    elif kind == "deriv_leibniz_nth":
        formula, target = prompt.split(r",\;")
        order, at = re.fullmatch(r" f\^\{\((\d+)\)\}\(([0x])\)", target).groups()
        point = {_X: 0} if at == "0" else None
        derivative = _scalar_at(formula.split(" = ")[1], point).diff(_X, int(order))
        _same(derivative.subs(_X, _scalar(at)), answer)
    elif kind == "deriv_piecewise_def":
        if prompt.startswith("f'"):
            # In a first difference quotient f can be replaced by its tangent.
            k, body = prompt.split(" = ", 1)[1].split(r",\; \lim_{h \to 0} ")
            _same(_scalar(body.replace("f(", f"({k})*(")), answer)
        elif r"\begin{cases}" in prompt:
            right, left = prompt.split(r"\begin{cases}")[1].split(r"\\")
            f = _scalar(right.split(",")[0].replace("k", "t")).subs(_T, answer)
            g = _scalar(left.split(",")[0])
            for order in (0, 1):
                _same(f.diff(_X, order).subs(_X, 0), g.diff(_X, order).subs(_X, 0))
        else:
            body, target = prompt.split(r",\;")
            point = int(re.search(r"\((\d+)\)$", target)[1])
            f = _scalar_at(body.split(" = ")[1], {_X: point})
            _same(sp.limit((f - f.subs(_X, point)) / (_X - point), _X, point, dir="+"), answer)


@lru_cache(maxsize=2048)
def _verify_primitive(prompt, expression, integrand):
    _same(_scalar(prompt.removeprefix(r"\int ").removesuffix(r" \, dx")), integrand)

    # On each open component of the real domain, log|u| = log(u²)/2.
    def _square_argument(logarithm):
        arg = logarithm.args[0]
        # SymPy can split |a/b| into |a| |1/b|.  Square each real
        # factor separately to avoid differentiating Abs at excluded poles.
        factors = []
        for factor in sp.Mul.make_args(arg):
            if factor.func == sp.Abs:
                factor = factor.args[0]
            assert not factor.has(sp.Abs)
            factors.append(factor**2)
        return sp.log(sp.prod(factors)) / 2

    squared = expression.replace(
        lambda e: e.func == sp.log and e.args[0].has(sp.Abs),
        _square_argument,
    )
    _same(squared.diff(_X), integrand)


def _scalar_case(problem, expressions):
    raw = problem.expected_answer.rsplit("=", 1)[-1].strip()
    actual = _scalar(raw)
    assert DEFAULT_UGLY_FILTER.is_clean_expr(actual)
    kind = problem.generator_id
    if problem.domain_id == "D3":
        integrand, core = expressions
        assert actual.diff(_C) == 1
        _same(actual.subs(_C, 0), core)
        _verify_primitive(problem.prompt_latex, actual, integrand)
        assert not _verify_problem_answer(problem, sp.latex(core))[0]
        assert _verify_problem_answer(problem, sp.latex(core) + "+C")[0]
        return raw + "+x"
    if kind == "la_structured_det":
        assert _printed_matrix(problem.prompt_latex) == expressions[0]
        _same(expressions[0].det(), actual)
        _same(expressions[1], actual)
    else:
        _same(expressions[0], actual)
    prompt = problem.prompt_latex
    if problem.domain_id == "D1":
        _verify_limit(prompt, kind, actual)
    elif problem.domain_id == "D2":
        _verify_derivative(prompt, kind, actual)
    elif problem.domain_id == "D4":
        _verify_integral(prompt, kind, actual)
    elif problem.domain_id == "D5":
        particular = _verify_multivariable(prompt, kind, actual)
        if particular is not None:
            return particular
    elif problem.domain_id == "D6":
        if kind != "la_structured_det":
            _verify_parameter(prompt, kind, actual)
    else:
        assert problem.domain_id == "D7"
        _verify_probability(prompt, kind, actual)
    if actual.free_symbols:
        return raw + "+1"
    if actual.is_zero is False:
        assert not _verify_problem_answer(problem, f"-({raw})")[0]
    return "1" if actual == 0 else "0"


def _split_area(body, lo, hi):
    interval = sp.Interval(lo, hi)
    if body.startswith(r"\max"):
        b, a = (_kernel(term, interval) for term in body[5:-1].split(","))
    else:
        scale, expr, tail = body.split("|")
        assert not tail
        b = (_kernel(scale, interval) if scale else 1) * _kernel(expr, interval)
        a = -b
        if r"\sin" in expr:
            periods = hi / sp.pi
            assert periods.is_positive and periods.is_Integer and lo == 0
            return periods * sp.integrate(b, (_X, 0, sp.pi))
    (point,) = sp.solve(b - a, _X)
    assert lo < point < hi and (b - a).subs(_X, hi) > 0
    return sp.integrate(a, (_X, lo, point)) + sp.integrate(b, (_X, point, hi))


@lru_cache(maxsize=2048)
def _verify_integral(prompt, kind, answer):
    match = re.search(r"\\int_\{(.*?)\}\^\{(.*?)\} (.*?)\s*(?:\\,\s*)?d([xt])", prompt)
    assert match
    lo, hi, body, var = match.groups()
    lo = _scalar(lo)
    hi = sp.oo if hi == r"+\infty" else _scalar(hi)
    if kind == "def_abs_piecewise":
        value = _split_area(body, lo, hi)
    elif kind == "def_var_limit_deriv":
        assert var == "t"
        primitive = sp.integrate(_kernel(body, None), (_T, lo, hi))
        if prompt.startswith(r"\lim"):
            denominator = _scalar(prompt[match.end() + 2 : -1])
            value = sp.limit(primitive / denominator, _X, 0, dir="+-")
        else:
            spec = re.search(r"F('+)\((-?\d+)\)$", prompt)
            assert spec
            value = primitive.diff(_X, len(spec[1])).subs(_X, int(spec[2]))
    else:
        assert var == "x" and lo < hi
        # Endpoint singularities are only intentional in the improper family.
        # The exact integral below must still be finite.
        interval = sp.Interval(lo, hi, left_open=kind == "improper_converge_eval")
        expr = _kernel(body, interval)
        if kind == "def_symmetry_periodic":
            assert hi == -lo
            # Cancel the odd part before integrating the remaining even kernel.
            expr = sp.cancel(expr + expr.subs(_X, -_X))
            lo = sp.S.Zero
        elif kind == "def_king_wallis" and r"\frac" in body:
            expr = sp.cancel((expr + expr.subs(_X, hi - _X)) / 2)
        value = sp.integrate(expr, (_X, lo, hi))
    assert value.is_real and value.is_finite
    _same(value, answer)


def _verify_partial(prompt, answer):
    parts = prompt.split(r",\; ")
    if parts[0].startswith("z = f("):
        a, b = map(_scalar, parts[0][6:-1].split(","))
        p, q = map(int, re.findall(r"f'_[12]=(-?\d+)", prompt))
        x, y = map(int, re.search(r"\(x,y\)=\((-?\d+),(-?\d+)\)", prompt).groups())
        value = (p * a.diff(_X) + q * b.diff(_X)).subs({_X: x, _Y: y})
    else:
        x, y = map(int, re.search(r"_\{\((-?\d+),(-?\d+)\)\}", prompt).groups())
        f = _scalar(parts[0][4:])
        for part in parts[1:-1]:
            variable, expr = map(_scalar, part.split(" = "))
            f = f.subs(variable, expr)
        value = f.diff(_X, _Y).subs({_X: x, _Y: y})
    _same(value, answer)


def _verify_double_integral(prompt, answer):
    if prompt.startswith(r"\int_"):
        match = re.fullmatch(r"\\int_\{0\}\^\{(\d+)\} dy \\int_\{y\}\^\{\1\} (.+)\\,dx", prompt)
        assert match
        # Swap order on the triangle 0 <= y <= x <= a.
        value = sp.integrate(_X * _scalar(match[2]), (_X, 0, int(match[1])))
    else:
        left, _, domain = prompt.partition(r",\; D: ")
        body = left.split("} ", 1)[1].split(r"\,dx")[0]
        expr = _scalar(body)
        if r"0\le x\le" in domain:
            upper, gradient = re.search(r"x\\le (\d+),\\; 0\\le y\\le (\d*)x", domain).groups()
            value = sp.integrate(expr, (_Y, 0, int(gradient or 1) * _X), (_X, 0, int(upper)))
        else:
            radius = sp.Symbol("r", positive=True)
            kernel = sp.trigsimp(expr.subs({_X: radius * sp.cos(_T), _Y: radius * sp.sin(_T)}))
            assert not kernel.has(_T)
            if domain:
                lo, hi = map(int, re.search(r"(\d+)\\le x\^2\+y\^2\\le (\d+)", domain).groups())
                angle = sp.pi / 2
            else:
                lo, hi, angle = 0, int(re.search(r"\\le (\d+)\}", left)[1]), 2 * sp.pi
            assert 0 <= lo < hi
            value = angle * sp.integrate(radius * kernel, (radius, sp.sqrt(lo), sp.sqrt(hi)))
    _same(value, answer)


@lru_cache(maxsize=2048)
def _verify_multivariable(prompt, kind, answer):
    if kind == "mv_chain_partial":
        _verify_derivative(prompt, kind, answer)
    elif kind == "mv_double_int_swap_polar":
        _verify_double_integral(prompt, answer)
    else:
        # Substitute the displayed family into the printed ODE, independently of its checker metadata.
        left, right = prompt.split(r"\;", 1)[0].split(" = ")
        operator = _scalar(left.replace("y''", "z").replace("y'", "t")) - _scalar(right)
        residual = operator.subs({_Z: answer.diff(_X, 2), _T: answer.diff(_X), _Y: answer})
        _same(residual, sp.S.Zero)
        params = sorted(answer.free_symbols - {_X}, key=str)
        expected = 2 if kind == "ode_second_const_coeff" else 1
        assert len(params) == expected and all(p.name.startswith("C") for p in params)
        # Freeze just one constant to make a particular, but no longer general, solution.
        return sp.latex(answer.subs(params[0], 10))


def _printed_matrix(prompt):
    match = re.search(r"\\begin\{[bv]matrix\}.*?\\end\{[bv]matrix\}", prompt)
    assert match
    matrix = parse_matrix_literal(match[0].replace("vmatrix", "bmatrix"))
    assert matrix is not None
    return matrix


@lru_cache(maxsize=2048)
def _verify_parameter(prompt, kind, answer):
    if kind == "la_block_adj_inv":
        det, scale = map(int, re.search(r"\|A\| = (-?\d+),\\; \|(-?\d+)A", prompt).groups())
        m = sp.diag(det, 1, 1)
        _same(answer, (scale * m.adjugate()).det())
    elif prompt.startswith(r"\lambda"):
        roots, polynomial = prompt.split(r",\; \left|")
        values = map(int, roots.split("=(")[1][:-1].split(","))
        f = _scalar(polynomial.removesuffix(r"\right|").replace("A", "x").replace("E", "*1"))
        _same(answer, sp.prod(f.subs(_X, i) for i in values))
    else:
        m = _printed_matrix(prompt)
        (p,) = m.free_symbols
        if m.cols == 4:
            assert m[:, :-1].rank() == 2
            assert m.subs(p, answer).rank() == 2
            assert m.subs(p, answer + 1).rank() == 3
        else:
            det = m.det()
            assert det.subs(p, answer) == 0 and det.diff(p).is_zero is False
            if p == _T:
                assert m.is_symmetric() and m[0, 0] > 0 and m[:2, :2].det() > 0
                assert det.subs(p, answer - 1) < 0 < det.subs(p, answer + 1)


def _verify_joint(prompt, answer):
    if r"\mathrm{Cov}" in prompt:
        dx, dy = map(int, re.findall(r"D\([XY]\)=(\d+)", prompt))
        components = prompt.split(r"\mathrm{Cov}(")[1][:-1]
        first, second = map(_scalar, components.replace("X", "x").replace("Y", "y").split(r",\,"))
        _same(answer, first.diff(_X) * second.diff(_X) * dx + first.diff(_Y) * second.diff(_Y) * dy)
        return
    expr, support = prompt.removeprefix("f(x,y) = ").split(r"\;", 1)
    density = _scalar(re.sub("^c", "t", expr))
    if _T in density.free_symbols:
        assert answer > 0
        density = density.subs(_T, answer)
    # All generated supports lie in the first quadrant.
    assert all(v >= 0 for v in sp.Poly(density, _X, _Y).coeffs())
    if r"\le" in support:
        a, b = map(int, re.findall(r"\\le (\d+)", support))
        mass = sp.integrate(density, (_X, 0, a), (_Y, 0, b))
    else:
        a = int(re.search(r"y < (\d+)", support)[1])
        mass = sp.integrate(density, (_X, 0, _Y), (_Y, 0, a))
        if "f_X" in support:
            _same(sp.integrate(density, (_Y, _X, a)), answer)
            _same(sp.integrate(answer, (_X, 0, a)), 1)
    assert mass == 1


@lru_cache(maxsize=2048)
def _verify_probability(prompt, kind, answer):
    if kind == "prob_2d_marginal_indep":
        _verify_joint(prompt, answer)
        return
    assert answer > 0
    if kind == "prob_mle_mom_est":
        if "MLE" in prompt:
            n, total = map(int, re.findall(r"=\s*(-?\d+)", prompt.replace("i=1", "i=k")))
            assert n > 0
            if r"\ln X" in prompt:
                assert total < 0
                score = n * sp.log(_T) + (_T - 1) * total
            else:
                assert total > 0
                score = n * sp.log(_T) - total * _T
            assert score.diff(_T).subs(_T, answer) == 0
            assert score.diff(_T, 2).subs(_T, answer) < 0
        else:
            mean = _scalar(prompt.split(r"\bar{X} = ")[1].split(",")[0])
            moment = answer / 2 if "U(0" in prompt else answer / (answer + 1)
            _same(mean, moment)
        return
    if kind == "prob_common_moments":
        first = prompt.split(r",\;")[0]
        if r"B\!" in first:
            n, p = first.split(r"\left(")[1].split(r"\right)")[0].split(r",\,")
            n, p = int(n), _scalar(p)
            assert 0 < p < 1
            value = sum(i * i * sp.binomial(n, i) * p**i * (1 - p) ** (n - i) for i in range(n + 1))
        elif "N(" in first:
            _, variance, scale, _ = map(int, re.findall(r"-?\d+", prompt))
            value = scale**2 * variance
        else:
            rate = _scalar(first.split("(", 1)[1][:-1])
            assert rate > 0
            mgf = sp.exp(rate * (sp.exp(_T) - 1)) if "P(" in first else rate / (rate - _T)
            value = mgf.diff(_T, 2).subs(_T, 0)
        _same(answer, value)
        return
    assert kind == "prob_sampling_chi_t_f"
    if "F(" in prompt:
        v1, v2 = map(int, re.findall(r"N\(0,(\d+)\)", prompt))
        m, n = map(int, re.search(r"F\((\d+),(\d+)\)", prompt).groups())
        assert answer * m * v1 == n * v2
    elif prompt.startswith("Y"):
        df = int(re.search(r"\\chi\^2\((\d+)\)", prompt)[1])
        scale = _scalar(prompt.split("D(")[1][:-1].replace("Y", "x")).diff(_X)
        _same(answer, 2 * df * scale**2)
    else:
        variance = int(re.search(r"N\(-?\d+, (\d+)\)", prompt)[1])
        df = int(re.search(r"\\chi\^2\((\d+)\)", prompt)[1])
        _same(answer * variance, df if "S^2" in prompt else 1)


def _verify_draw(level, seed, *, require_first=False):
    # Full heap collection can take longer than the parser's wall-clock
    # deadline after thousands of SymPy trees. Reclaim outstanding cycles
    # between draws. No timeouts are disabled or failed parses retried.
    collect_pending_cycles()
    observed = _RecordingFilter()
    problem = generate_problem(level.level_no, seed, ugly_filter=observed)
    if require_first:
        assert observed.attempts == 1, (level.level_no, seed, observed.attempts)
    assert observed.accepted and observed.expressions
    assert problem.level_no == level.level_no
    assert problem.domain_id == level.domain_id
    assert problem.atlas_kc_id == level.atlas_kc_id
    assert problem.seed == seed
    assert problem.generator_id == level.generator_id
    assert problem.checker and problem.expected_answer.strip()
    assert problem.subject_id == {"D6": "u_linalg", "D7": "u_prob"}.get(level.domain_id, "u_calc")
    assert problem.primary_misconception_code in MISCONCEPTION_TAXONOMY
    assert problem.prompt_latex.strip() and problem.expected_latex.strip()
    for latex in (problem.prompt_latex, problem.expected_latex):
        assert DEFAULT_UGLY_FILTER.is_clean_latex(latex)
        assert not any(bad in latex for bad in ("{}", "zoo", "nan", "{0}{0}")), latex
    if problem.input_kind == "matrix":
        wrong = _matrix_case(problem, observed.expressions)
    elif problem.input_kind == "tuple":
        wrong = _spectrum_case(problem, observed.expressions)
    else:
        wrong = _scalar_case(problem, observed.expressions)
    for correct in dict.fromkeys([problem.expected_answer, problem.expected_latex]):
        assert _verify_problem_answer(problem, correct)[0], (problem.prompt_latex, correct)
    assert not _verify_problem_answer(problem, wrong)[0], (
        problem.prompt_latex,
        problem.expected_answer,
        wrong,
    )
    for distractor, code in problem.distractor_misconceptions.items():
        assert code in MISCONCEPTION_TAXONOMY
        assert sp.simplify(_scalar(distractor) - _scalar(problem.expected_answer)).is_zero is False
        assert _verify_problem_answer(problem, distractor) == (False, code)


def teardown_module():
    """Release cached expressions and their reference cycles after a large sweep."""
    for check in (
        _verify_limit,
        _verify_derivative,
        _verify_primitive,
        _verify_integral,
        _verify_multivariable,
        _verify_parameter,
        _verify_probability,
    ):
        check.cache_clear()
    gc.collect()


def test_all_calc300_levels_present():
    assert [spec.level_no for spec in _LEVELS] == list(range(1, 301))
    assert len({spec.generator_id for spec in _LEVELS}) == 36


@pytest.mark.parametrize(
    "level", _LEVELS, ids=lambda spec: f"{spec.level_no:03d}-{spec.generator_id}"
)
def test_calc300_seed(level):
    for draw in range(_DRAWS):
        seed = (
            level.canonical_seed
            if draw == 0
            else random.Random(4560091 * draw + 127 * level.level_no).randrange(2147483647)
        )
        try:
            _verify_draw(level, seed)
        except Exception as exc:
            raise AssertionError(f"level={level.level_no}, seed={seed}, draw={draw}") from exc


@pytest.mark.parametrize("level_no", (1, 92, 145, 188, 214, 249, 300))
@pytest.mark.parametrize("seed", (0, 1, -1, -(2**31), 2**31 - 1, 2**63 - 1))
def test_calc300_seed_boundaries(level_no, seed):
    _verify_draw(_LEVELS[level_no - 1], seed)


# These seeds exercise the generator's corrections before the number filter.
# A retry must not hide a failed correction by silently changing the variant.
@pytest.mark.parametrize(
    ("level_no", "seed"),
    [
        pytest.param(6, 74596731, id="6-radical-linear-terms-cancel"),
        pytest.param(17, 558827982, id="17-coincident-exponential-coefficients"),
        pytest.param(33, 1956995047, id="33-equal-power-factors"),
        pytest.param(35, 1280195689, id="35-zero-power-limit-exponent"),
        pytest.param(57, 28572191, id="57-radical-fixed-point-start"),
        pytest.param(57, 989776900, id="57-fractional-affine-offset"),
        pytest.param(59, 790249316, id="59-newton-fixed-point-start"),
        pytest.param(68, 5, id="68-quadratic-zero-fy"),
        pytest.param(66, 1620107906, id="66-exponential-zero-fy"),
        pytest.param(67, 709590790, id="67-sine-zero-fy"),
        pytest.param(71, 1957657809, id="71-logarithmic-zero-fy"),
        pytest.param(199, 3384, id="199-implicit-surface-zero-fz"),
        pytest.param(245, 807670880, id="245-all-zero-solution"),
        pytest.param(245, 864704174, id="245-singular-linear-system"),
        pytest.param(245, 38243823, id="245-dependent-leading-columns"),
    ],
)
def test_calc300_seed_guards(level_no, seed):
    _verify_draw(_LEVELS[level_no - 1], seed, require_first=True)
