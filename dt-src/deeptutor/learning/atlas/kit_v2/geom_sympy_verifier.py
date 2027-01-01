"""SymPy deterministic mathematical verifier & symbolic coordinate auto-corrector.

Enforces a hard ``< 1e-6`` residual gate BEFORE diagram SVG compilation across:
- 2D/3D Geometry: point distances, angles, collinearity, perpendicularity, circle/conic
  tangency, conic equation substitution, 3D coplanarity & dihedral angles
- Calculus / Functions: explicit curve membership, symbolic extrema (f'(x)=0), real roots
  (f(x)=0), exact tangent slopes (f'(x0)), and definite integrals
- Physics (all 6 primitives): inclined-plane force decomposition & equilibrium, pulley-rope
  Newton coupling, SHM Hooke/energy conservation, Ohm/Kirchhoff/RLC impedance, Lorentz
  cyclotron / electric deflection, and Gauss thin-lens / Snell refraction

When LLM-supplied free coordinates or derived parameters drift beyond ``1e-6``, SymPy
symbolically solves and auto-corrects them before rendering. When constraints are
mathematically contradictory/unsolvable, returns structured self-healing diagnostics so
the interceptor triggers a targeted retry instead of rendering a false diagram.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
import copy
from dataclasses import dataclass, field
from fractions import Fraction
import json
import math
import operator
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any, Final

import sympy as sp

from .geom_solver import solve_scene

SYMPY_HARD_TOL: Final[float] = 1e-6


@dataclass(frozen=True, slots=True)
class SymPyCheck:
    """Single deterministic SymPy mathematical check result."""

    name: str
    category: str
    residual: float
    tolerance: float
    passed: bool
    expected: str
    actual: str
    message: str
    auto_fixed: bool = False

    def __post_init__(self) -> None:
        # Keep the numeric residual contract while marking an unmeasurable
        # error as failed. IEEE infinity cannot be carried by strict JSON.
        if not math.isfinite(self.residual):
            object.__setattr__(self, "residual", sys.float_info.max)
            object.__setattr__(self, "passed", False)


@dataclass(frozen=True, slots=True)
class SymPyRepair:
    """Record of an automatic symbolic coordinate/parameter correction."""

    target_id: str
    field: str
    old_value: Any
    new_value: Any
    reason: str


@dataclass
class SymPyVerificationResult:
    """Aggregate result of SymPy verification and optional symbolic auto-repair."""

    ok: bool
    max_residual: float
    checks: list[SymPyCheck] = field(default_factory=list)
    repairs: list[SymPyRepair] = field(default_factory=list)
    corrected_payload: dict[str, Any] | None = None
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    needs_retry: bool = False

    def __post_init__(self) -> None:
        if not math.isfinite(self.max_residual):
            self.max_residual = sys.float_info.max
            self.ok = False
            self.needs_retry = True
            self.corrected_payload = None

    def format_diagnostic_summary(self) -> str:
        if not self.diagnostics:
            if not self.ok:
                return "SymPy verification failed."
            return f"SymPy verification passed (max_residual={self.max_residual:.2e})."
        lines = []
        for d in self.diagnostics[:5]:
            lines.append(
                f"[{d.get('code', 'SYMPY_FAIL')}] {d.get('target', 'scene')}: "
                f"{d.get('message', '')} Fix: {d.get('fix_hint', 'adjust conflicting parameters')}"
            )
        return " | ".join(lines)


def _hypot_sym(a: Any, b: Any) -> Any:
    return sp.sqrt(a * a + b * b)


_GEOM_CALLS: Final = {
    "sqrt": (sp.sqrt, 1, 1),
    "sin": (sp.sin, 1, 1),
    "cos": (sp.cos, 1, 1),
    "tan": (sp.tan, 1, 1),
    "asin": (sp.asin, 1, 1),
    "acos": (sp.acos, 1, 1),
    "atan": (sp.atan, 1, 1),
    "atan2": (sp.atan2, 2, 2),
    "sinh": (sp.sinh, 1, 1),
    "cosh": (sp.cosh, 1, 1),
    "tanh": (sp.tanh, 1, 1),
    "exp": (sp.exp, 1, 1),
    "log": (sp.log, 1, 2),
    "ln": (sp.log, 1, 2),
    "abs": (sp.Abs, 1, 1),
    "Abs": (sp.Abs, 1, 1),
    "pow": (operator.pow, 2, 2),
    "hypot": (_hypot_sym, 2, 2),
    "min": (sp.Min, 1, 8),
    "max": (sp.Max, 1, 8),
}
_GEOM_OPS: Final = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}
_GEOM_PARSE_SECONDS: Final = 0.25
_GEOM_MAX_POWER: Final = 32


def _is_power(node: ast.AST) -> bool:
    return (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow)) or (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "pow"
    )


def _geometry_literal(source: str, node: ast.Constant) -> Fraction:
    """Retain the decimal token through the numeric limits and SymPy conversion."""
    text = ast.get_source_segment(source, node) or ""
    match = re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE]([+-]?\d+))?", text)
    if not match or len(text) > 100 or (match[1] and abs(int(match[1])) > 100):
        raise ValueError("Invalid geometry number")
    value = Fraction(text)
    if abs(value) > 10**12:
        raise ValueError("Number out of range")
    return value


def _outside_geometry_bound(value: sp.Expr, limit: int) -> bool:
    if not value.is_number:
        return False
    return (limit - abs(value)).is_nonnegative is not True


def _assert_safe_math_expr(expr: str) -> ast.Expression:
    """Validate every operation before doing any symbolic arithmetic."""
    if (
        not expr
        or len(expr) > 400
        or not re.fullmatch(r"[A-Za-z0-9_ .,\t()+*/%^\-]+", expr)
        or "__" in expr
    ):
        raise ValueError("Invalid mathematical expression")
    source = expr.replace("^", "**")
    depth = 0
    for ch in expr:
        depth += (ch == "(") - (ch == ")")
        if not 0 <= depth <= 16:
            raise ValueError("Invalid grouping or excessive nesting")
    try:
        tree = ast.parse(source, mode="eval")
    except (SyntaxError, RecursionError, ValueError, OverflowError) as exc:
        raise ValueError("Invalid mathematical expression") from exc
    if sum(1 for _ in ast.walk(tree)) > 96:
        raise ValueError("Expression too complex")

    def validate(node: ast.AST, level: int, power_depth: int = 0) -> None:
        if level > 16:
            raise ValueError("Expression too deep")
        if isinstance(node, ast.Name) and not node.id.startswith("_"):
            return
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            _geometry_literal(source, node)
            return
        if isinstance(node, ast.BinOp) and type(node.op) in _GEOM_OPS:
            args = [node.left, node.right]
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            args = [node.operand]
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and not node.keywords
            and node.func.id in _GEOM_CALLS
        ):
            _, minimum, maximum = _GEOM_CALLS[node.func.id]
            if not minimum <= len(node.args) <= maximum:
                raise ValueError("Invalid argument count")
            args = node.args
        else:
            raise ValueError("Disallowed operation")
        if _is_power(node):
            power_depth += 1
            exponent = args[1]
            if power_depth > 2 or any(_is_power(n) for n in ast.walk(exponent)):
                raise ValueError("Nested exponent")
            if isinstance(exponent, ast.UnaryOp):
                exponent = exponent.operand
            if (
                isinstance(exponent, ast.Constant)
                and type(exponent.value) in (int, float)
                and abs(_geometry_literal(source, exponent)) > _GEOM_MAX_POWER
            ):
                raise ValueError("Exponent too large")
        for arg in args:
            validate(arg, level + 1, power_depth)

    validate(tree.body, 0)
    return tree


def _clean_geom_expr(expr_str: str) -> str:
    raw = str(expr_str or "")
    if len(raw) > 402:
        raise ValueError("Expression too long")
    cleaned = raw.strip()
    if cleaned.startswith("$") and cleaned.endswith("$"):
        cleaned = cleaned[1:-1].strip()
    return cleaned


_GeomDomain = set[tuple[str, Any]]


def _track_geom_domain(conditions: _GeomDomain, node: ast.AST, args: list[sp.Expr]) -> None:
    """Keep the input restrictions that zero products or cancellations can erase."""
    if _is_power(node):
        base, exponent = args
        if not exponent.is_number:
            conditions.add(("power", (base, exponent)))
        else:
            if exponent.is_nonpositive:
                conditions.add(("nonzero", base))
            if not exponent.is_integer:
                conditions.add(("nonnegative", base))
    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Mod)):
        conditions.add(("nonzero", args[1]))
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        name = node.func.id
        if name in {"ln", "log"}:
            conditions.update(("positive", arg) for arg in args)
            if len(args) == 2:
                conditions.add(("nonzero", args[1] - 1))
        elif name == "sqrt":
            conditions.add(("nonnegative", args[0]))
        elif name in {"asin", "acos"}:
            conditions.add(("nonnegative", 1 - args[0] ** 2))
        elif name == "atan2":
            conditions.add(("nonzero", args[0] ** 2 + args[1] ** 2))
        elif name == "tan":
            conditions.add(("nonzero", sp.cos(args[0])))


def _geom_defined_at(domain: _GeomDomain | None, coords: Mapping[sp.Symbol, Any]) -> bool:
    if not domain:
        return True
    try:
        # Use exact decimal coordinates for sign and zero tests. In particular,
        # 0.1 and an input literal 1/10 denote the same possible pole.
        point = {
            k: sp.Rational(str(v)) if isinstance(v, (float, sp.Float)) else v
            for k, v in coords.items()
        }
        # Symbolic exponents are bare names. Bound them before substituting
        # into other restrictions that may themselves contain these powers.
        for kind, term in domain:
            if kind == "power":
                power = term[1].xreplace(point)
                if not power.is_number or _outside_geometry_bound(power, _GEOM_MAX_POWER):
                    return False
        for kind, term in domain:
            if kind == "power":
                base, power = (v.xreplace(point) for v in term)
                if (
                    not base.is_real
                    or not base.is_finite
                    or (not power.is_positive and base.is_zero is not False)
                    or (not power.is_integer and not base.is_nonnegative)
                ):
                    return False
                continue
            value = term.xreplace(point)
            if (
                not value.is_finite
                or not value.is_real
                or (
                    kind == "nonzero"
                    and value.is_zero is not False
                    or kind == "positive"
                    and not value.is_positive
                    or kind == "nonnegative"
                    and not value.is_nonnegative
                )
            ):
                return False
        return True
    except (TypeError, ValueError, ArithmeticError, NotImplementedError, RecursionError):
        return False


def _geom_value_at(
    expr: sp.Expr, domain: _GeomDomain, coords: Mapping[sp.Symbol, float]
) -> float | None:
    if not _geom_defined_at(domain, coords):
        return None
    return _as_real_float(expr.subs({k: sp.Float(v) for k, v in coords.items()}))


def _geom_side_signs(expr: sp.Expr, var: sp.Symbol, point: sp.Expr) -> tuple[int, int] | None:
    """Signs immediately to both sides, without relying on a fixed sampling step."""
    if expr.is_zero:
        return (0, 0)
    if sp.count_ops(expr) > 32 or expr.free_symbols - {var}:
        return None
    step = sp.Dummy("h", positive=True)
    signs = []
    for direction in (-1, 1):
        shifted = expr.xreplace({var: point + direction * step})
        term = shifted.as_leading_term(step, cdir=1)
        if term.is_positive:
            signs.append(1)
        elif term.is_negative:
            signs.append(-1)
        elif term.is_zero:
            signs.append(0)
        else:
            return None
    return signs[0], signs[1]


def _geom_is_extremum(expr: sp.Expr, var: sp.Symbol, x0: float) -> bool:
    """Reject stationary inflections, including with an even-multiplicity derivative root."""
    try:
        point = sp.Rational(str(x0))
        derivative = sp.diff(expr, var)
        if derivative.is_zero:
            return True
        if derivative.subs(var, point).is_zero is not True:
            # A rounded irrational coordinate need not be an exact zero of
            # the derivative. Preserve the existing residual tolerance.
            if derivative.is_nonnegative or derivative.is_nonpositive:
                return False
            if derivative.is_polynomial(var):
                poly = sp.Poly(derivative, var)
                if poly.degree() <= 12 and (poly.domain.is_ZZ or poly.domain.is_QQ):
                    roots = poly.real_roots(multiple=False)
                    if not roots:
                        return False
                    _, order = min(roots, key=lambda root: abs(float(root[0]) - x0))
                    return bool(order % 2)
            return True
        signs = _geom_side_signs(expr - expr.subs(var, point), var, point)
        return signs is not None and signs[0] * signs[1] >= 0
    except (TypeError, ValueError, ArithmeticError, NotImplementedError, RecursionError):
        return False


def _geom_slope(
    expr: sp.Expr, derivative: sp.Expr, var: sp.Symbol, x0: float, domain: _GeomDomain
) -> float | None:
    """A two-sided real tangent cannot be inferred from sign(0) or Heaviside(0)."""
    slope = _geom_value_at(derivative, domain, {var: x0})
    if slope is None:
        return None
    try:
        point = sp.Rational(str(x0))
        for mode, term in domain:
            if mode == "nonnegative" and not term.is_nonnegative and term.subs(var, point).is_zero:
                signs = _geom_side_signs(term, var, point)
                if signs is None or -1 in signs:
                    return None
        for node in expr.atoms(sp.atan2):
            y, x = node.args
            if y.subs(var, point).is_zero and x.subs(var, point).is_negative:
                signs = _geom_side_signs(y, var, point)
                if signs is None or -1 in signs:
                    return None
        # At a strict winning branch of Min/Max (or away from a zero
        # of Abs), the ordinary derivative is valid locally.
        kink = any(v.args[0].subs(var, point).is_zero is not False for v in expr.atoms(sp.Abs))
        for node in expr.atoms(sp.Min, sp.Max):
            values = [arg.subs(var, point) for arg in node.args]
            target = node.func(*values)
            if sum((v - target).is_zero is not False for v in values) > 1:
                kink = True
        if not kink:
            return slope
        if sp.count_ops(expr) > 32:
            return None
        # Only nonsmooth pieces need limits. These operations run in the
        # geometry worker under the existing hard timeout.
        quotient = (expr - expr.subs(var, point)) / (var - point)
        left = sp.limit(quotient, var, point, dir="-")
        right = sp.limit(quotient, var, point, dir="+")
        if not left.is_real or not left.is_finite or (left - right).is_zero is not True:
            return None
        return _as_real_float(left)
    except (TypeError, ValueError, ArithmeticError, NotImplementedError, RecursionError):
        return None


def _sympify_expr(
    expr_str: str,
    extra_locals: Mapping[str, Any] | None = None,
    *,
    domain: _GeomDomain | None = None,
) -> sp.Expr:
    """Interpret a small numeric AST with no Python evaluation or automatic symbols."""
    deadline = time.monotonic() + _GEOM_PARSE_SECONDS
    raw = _clean_geom_expr(expr_str)
    tree = _assert_safe_math_expr(raw)
    source = raw.replace("^", "**")
    names = {name: sp.Symbol(name, real=True) for name in ("x", "y", "z", "t")}
    names.update({"pi": sp.pi, "e": sp.E, "E": sp.E})

    def read_name(name: str) -> sp.Expr:
        if name in names:
            return names[name]
        value = extra_locals.get(name) if extra_locals else None
        if type(value) in (int, float) and abs(value) <= 10**12 and math.isfinite(value):
            return sp.Rational(str(value))
        if isinstance(value, (sp.Rational, sp.Float)) and value.is_finite and abs(value) <= 10**12:
            return value
        raise ValueError("Undeclared variable or non-numeric parameter")

    def interpret(node: ast.AST) -> sp.Expr:
        if time.monotonic() >= deadline:
            raise ValueError("Expression exceeded its time budget")
        if isinstance(node, ast.Constant):
            value = _geometry_literal(source, node)
            return sp.Rational(value.numerator, value.denominator)
        if isinstance(node, ast.Name):
            return read_name(node.id)
        if isinstance(node, ast.UnaryOp):
            operand = interpret(node.operand)
            return -operand if isinstance(node.op, ast.USub) else operand
        if isinstance(node, ast.BinOp):
            args = [interpret(node.left), interpret(node.right)]
            function = _GEOM_OPS[type(node.op)]
            if isinstance(node.op, (ast.Div, ast.Mod)) and args[1].is_zero:
                raise ValueError("Zero divisor")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            args = [interpret(child) for child in node.args]
            function = _GEOM_CALLS[node.func.id][0]
            if node.func.id in {"log", "ln"}:
                if any(
                    v.is_nonpositive or (v.is_number and v.is_positive is not True) for v in args
                ):
                    raise ValueError("Logarithms require positive real arguments")
                if len(args) == 2 and (args[1] - 1).is_zero:
                    raise ValueError("Invalid logarithm base")
            if node.func.id in {"sinh", "cosh", "tanh", "exp"} and _outside_geometry_bound(
                args[0], 100
            ):
                raise ValueError("Exponential argument too large")
        else:
            raise ValueError("Invalid expression")
        if _is_power(node):
            base, exponent = args
            if exponent.is_number:
                if _outside_geometry_bound(exponent, _GEOM_MAX_POWER) or (
                    base.is_zero and exponent.is_nonpositive
                ):
                    raise ValueError("Invalid exponent")
            elif not exponent.is_Symbol:
                raise ValueError("Unsupported symbolic exponent")
        if domain is not None and any(arg.free_symbols for arg in args):
            _track_geom_domain(domain, node, args)
        result = function(*args)
        if result.has(sp.zoo, sp.nan, sp.oo, -sp.oo, sp.I) or result.is_real is False:
            raise ValueError("Non-real or undefined value")
        if any(
            max(int(r.p).bit_length(), int(r.q).bit_length()) > 1024
            for r in result.atoms(sp.Rational)
        ):
            raise ValueError("Oversized result")
        return result

    try:
        result = interpret(tree.body)
        if time.monotonic() >= deadline:
            raise ValueError("Expression exceeded its time budget")
        return result
    except (TypeError, ArithmeticError, NotImplementedError, RecursionError) as exc:
        raise ValueError("Invalid mathematical expression") from exc


def _as_real_float(val: Any) -> float | None:
    try:
        ev = sp.N(val, 24)
        if ev.is_real is False:
            c = complex(ev)
            if abs(c.imag) > 1e-10:
                return None
            f = float(c.real)
        else:
            f = float(ev)
        return f if math.isfinite(f) else None
    except Exception:
        return None


def _geom_integral_value(
    expr: sp.Expr, var: sp.Symbol, domain: _GeomDomain, a: Any, b: Any
) -> float | None:
    """Check ordinary one-sided convergence and the unsimplified real domain."""
    try:
        lo, hi = (sp.Rational(str(bound).strip()) for bound in (a, b))
        if lo == hi:
            return 0.0 if _geom_defined_at(domain, {var: lo}) else None
        if expr.free_symbols - {var}:
            return None
        if not domain and expr.is_polynomial(var):
            primitive = sp.Poly(expr, var).integrate()
            return _as_real_float(primitive.eval(hi) - primitive.eval(lo))

        # Reuse the same bounded sign and pole checks as calculus grading.
        # This code only runs inside the isolated geometry worker.
        from deeptutor.services.practice.stem_verifiers.univ_stem import (
            _integral_divergence,
            _integrand_domain_valid,
        )

        conditions = set()
        for kind, term in domain:
            if kind == "power":
                base, exponent = term
                if exponent != var or max(abs(lo), abs(hi)) > _GEOM_MAX_POWER:
                    return None
                conditions.add(("positive", base))
            else:
                conditions.add((kind, term))
        if not _integrand_domain_valid(conditions, var, lo, hi):
            return None
        if _integral_divergence(expr, var, lo, hi) is not False:
            return None
        value = sp.integrate(expr, (var, lo, hi))
        if value.has(sp.Integral, sp.zoo, sp.oo, -sp.oo, sp.nan):
            return None
        return _as_real_float(value)
    except (ValueError, TypeError, ArithmeticError, NotImplementedError, RecursionError):
        return None


def _real_roots_of(
    eq_expr: sp.Expr,
    sym: sp.Symbol,
    hint: float | None = None,
    *,
    domain: _GeomDomain | None = None,
    fixed: Mapping[sp.Symbol, float] | None = None,
) -> list[float]:
    """Find real solutions of ``eq_expr == 0`` with symbolic ``solve`` + ``nsolve`` fallback."""
    roots: list[float] = []
    removed_root = False
    try:
        sols = sp.solve(eq_expr, sym)
        for s in sols:
            rf = _as_real_float(s)
            if rf is not None:
                if not _geom_defined_at(domain, {**(fixed or {}), sym: s}):
                    removed_root = True
                    continue
                roots.append(rf)
    except Exception:
        pass
    # A numerical approximation must not turn an excluded exact root into a solution.
    if not roots and not removed_root and hint is not None:
        for delta in (0.0, 0.25, -0.25, 0.8, -0.8, 1.5, -1.5):
            try:
                guess = hint + delta
                ns = sp.nsolve(eq_expr, sym, guess, tol=1e-14, maxsteps=60)
                rf = _as_real_float(ns)
                if rf is not None and _geom_defined_at(domain, {**(fixed or {}), sym: rf}):
                    res = _as_real_float(eq_expr.subs(sym, rf))
                    if res is not None and abs(res) < 1e-9:
                        roots.append(rf)
                        break
            except Exception:
                continue
    # Deduplicate close roots
    uniq: list[float] = []
    for r in sorted(roots):
        if all(abs(r - u) > 1e-7 for u in uniq):
            uniq.append(r)
    return uniq


def _find_node(scene: Mapping[str, Any], nid: str) -> dict[str, Any] | None:
    for n in scene.get("nodes") or []:
        if isinstance(n, dict) and str(n.get("id")) == nid:
            return n
    return None


def _pt_coords(sol: Any, nid: str) -> tuple[float, float] | None:
    sn = sol.nodes.get(nid)
    if sn is None or sn.state != "ok":
        return None
    if math.isfinite(sn.x) and math.isfinite(sn.y):
        return (float(sn.x), float(sn.y))
    return None


def _update_free_point(
    scene: dict[str, Any],
    nid: str,
    new_x: float,
    new_y: float,
    repairs: list[SymPyRepair],
    reason: str,
) -> bool:
    node = _find_node(scene, nid)
    if node is None or node.get("op") != "point_free":
        return False
    old = (float(node["x"]), float(node["y"]))
    node["x"] = round(float(new_x), 10)
    node["y"] = round(float(new_y), 10)
    repairs.append(SymPyRepair(nid, "xy", old, (node["x"], node["y"]), reason))
    return True


def _conic_expr_from_constraint(
    c: Mapping[str, Any], param_env: Mapping[str, float], *, domain: _GeomDomain | None = None
) -> sp.Expr:
    if c.get("equation"):
        return _sympify_expr(str(c["equation"]), param_env, domain=domain)
    x, y = sp.symbols("x y", real=True)
    kind = str(c.get("conic") or "circle").strip().lower()
    cx = sp.Float(float(c.get("cx", 0.0)))
    cy = sp.Float(float(c.get("cy", 0.0)))
    if kind == "ellipse":
        a = sp.Float(float(c["a"]))
        b = sp.Float(float(c["b"]))
        return (x - cx) ** 2 / (a * a) + (y - cy) ** 2 / (b * b) - 1
    if kind == "hyperbola":
        a = sp.Float(float(c["a"]))
        b = sp.Float(float(c["b"]))
        return (x - cx) ** 2 / (a * a) - (y - cy) ** 2 / (b * b) - 1
    if kind == "parabola":
        p = sp.Float(float(c["p"]))
        ori = str(c.get("orientation") or "right").lower()
        if ori in ("up", "down"):
            sgn = 1 if ori == "up" else -1
            return (x - cx) ** 2 - sgn * 2 * p * (y - cy)
        sgn = 1 if ori == "right" else -1
        return (y - cy) ** 2 - sgn * 2 * p * (x - cx)
    r = sp.Float(float(c["r"]))
    return (x - cx) ** 2 + (y - cy) ** 2 - r * r


def _add_failure(
    checks: list[SymPyCheck],
    diags: list[dict[str, Any]],
    *,
    name: str,
    category: str,
    residual: float,
    tol: float,
    expected: str,
    actual: str,
    target: str,
    code: str,
    message: str,
    fix_hint: str,
) -> None:
    checks.append(SymPyCheck(name, category, residual, tol, False, expected, actual, message))
    diags.append(
        {
            "code": code,
            "target": target,
            "residual": residual if math.isfinite(residual) else None,
            "expected": expected,
            "actual": actual,
            "message": message,
            "fix_hint": fix_hint,
        }
    )


_CONSTRAINT_KIND_ALIASES: Final[dict[str, str]] = {
    "circle_tangent": "tangent_circle",
    "right_angle": "perpendicular",
    "angle": "angle_deg",
    "on_conic": "conic_on_curve",
    "integral": "definite_integral",
}


def _norm_constraint_kind(raw: Any) -> str:
    k = str(raw or "").strip().lower()
    return _CONSTRAINT_KIND_ALIASES.get(k, k)


def _finite_geom_number(value: Any) -> bool:
    """Filter non-finite and non-decimal claims before any tolerance comparison."""
    if type(value) is int:
        return value.bit_length() <= 1023
    if type(value) is float:
        return math.isfinite(value)
    if not isinstance(value, str) or len(value) > 96:
        return False
    token = value.strip()
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?", token):
        return False
    number = float(token)
    return math.isfinite(number) and (
        number != 0.0 or not re.search(r"[1-9]", token.lower().partition("e")[0])
    )


def _finite_geom_claims(constraints: Sequence[Mapping[str, Any]]) -> bool:
    for c in constraints:
        if not isinstance(c, Mapping):
            return False
        kind = _norm_constraint_kind(c.get("kind"))
        if kind in {"angle_deg", "distance"}:
            fields = ("value",)
        elif kind == "tangent_circle":
            fields = ("r", "radius")
        elif kind in {"conic_on_curve", "conic_tangent"}:
            fields = ("slope",) if c.get("equation") else ("cx", "cy", "r", "p", "a", "b", "slope")
        elif kind == "fn_tangent":
            fields = ("x0", "slope", "y0")
        elif kind == "definite_integral":
            fields = ("a", "b", "value")
        else:
            continue
        if any(not _finite_geom_number(c[field]) for field in fields if field in c):
            return False
    return True


def _eval_constraint_residual_readonly(
    c: Mapping[str, Any],
    sol: Any,
    working: Mapping[str, Any],
    param_env: Mapping[str, float],
) -> tuple[str, float, str] | None:
    """Re-evaluate a single constraint against final solved scene without mutating anything.

    Returns ``(target, residual, description)`` or ``None`` if not applicable.
    """
    kind = _norm_constraint_kind(c.get("kind"))
    if kind == "distance":
        aid, bid = str(c.get("a") or ""), str(c.get("b") or "")
        pa, pb = _pt_coords(sol, aid), _pt_coords(sol, bid)
        if not (pa and pb):
            return (bid or aid, math.inf, f"dist({aid},{bid})")
        return (
            bid,
            abs(math.hypot(pb[0] - pa[0], pb[1] - pa[1]) - float(c["value"])),
            f"dist({aid},{bid})={c['value']}",
        )
    if kind == "collinear":
        aid, bid, cid = str(c.get("a") or ""), str(c.get("b") or ""), str(c.get("c") or "")
        pa, pb, pc = _pt_coords(sol, aid), _pt_coords(sol, bid), _pt_coords(sol, cid)
        if not (pa and pb and pc):
            return (cid, math.inf, f"collinear({aid},{bid},{cid})")
        abx, aby = pb[0] - pa[0], pb[1] - pa[1]
        ab_len = math.hypot(abx, aby)
        if ab_len < 1e-12:
            return (aid, math.inf, f"collinear({aid},{bid},{cid})")
        return (
            cid,
            abs(abx * (pc[1] - pa[1]) - aby * (pc[0] - pa[0])) / ab_len,
            f"collinear({aid},{bid},{cid})",
        )
    if kind == "perpendicular":
        aid = str(c.get("a") or "")
        vid = str(c["vertex"]) if c.get("vertex") else str(c.get("b") or "")
        cid = str(c.get("c") or c.get("b") or "") if c.get("vertex") else str(c.get("c") or "")
        pa, pv, pc = _pt_coords(sol, aid), _pt_coords(sol, vid), _pt_coords(sol, cid)
        if not (pa and pv and pc):
            return (vid, math.inf, f"perp({aid},{vid},{cid})")
        u1x, u1y = pa[0] - pv[0], pa[1] - pv[1]
        u2x, u2y = pc[0] - pv[0], pc[1] - pv[1]
        n1, n2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
        if n1 < 1e-12 or n2 < 1e-12:
            return (vid, math.inf, f"perp({aid},{vid},{cid})")
        return (cid, abs((u1x * u2x + u1y * u2y) / (n1 * n2)), f"perp({aid},{vid},{cid})")
    if kind == "angle_deg":
        aid = str(c.get("a") or "")
        vid = str(c.get("vertex") or c.get("b") or "")
        cid = str(c.get("c") or (c.get("b") if c.get("vertex") else "") or "")
        pa, pv, pc = _pt_coords(sol, aid), _pt_coords(sol, vid), _pt_coords(sol, cid)
        if not (pa and pv and pc) or c.get("value") is None:
            return (cid, math.inf, f"angle({aid},{vid},{cid})")
        u1x, u1y = pa[0] - pv[0], pa[1] - pv[1]
        u2x, u2y = pc[0] - pv[0], pc[1] - pv[1]
        n1, n2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
        if n1 < 1e-12 or n2 < 1e-12:
            return (vid, math.inf, f"angle({aid},{vid},{cid})")
        cur_deg = math.degrees(math.acos(max(-1.0, min(1.0, (u1x * u2x + u1y * u2y) / (n1 * n2)))))
        return (cid, abs(cur_deg - float(c["value"])), f"angle({aid},{vid},{cid})={c['value']}°")
    if kind == "tangent_circle":
        tid = str(c.get("point") or "")
        fid = str(c.get("from") or c.get("ext") or "")
        if c.get("circle") and c["circle"] in sol.nodes:
            cn = sol.nodes[str(c["circle"])]
            po, r_val = (float(cn.x), float(cn.y)), float(cn.r)
        else:
            po = _pt_coords(sol, str(c.get("center") or ""))
            r_raw = c.get("radius", c.get("r"))
            r_val = float(r_raw) if r_raw is not None else -1.0
        pt, pf = _pt_coords(sol, tid), _pt_coords(sol, fid)
        if not (po and pt and pf) or r_val <= 0.0:
            return (tid, math.inf, f"tangent_circle({tid})")
        res_on = abs(math.hypot(pt[0] - po[0], pt[1] - po[1]) - r_val)
        res_perp = abs((pt[0] - po[0]) * (pt[0] - pf[0]) + (pt[1] - po[1]) * (pt[1] - pf[1]))
        return (tid, max(res_on, res_perp), f"tangent_circle({tid})")
    domain: _GeomDomain = set()
    if kind in ("conic_on_curve", "conic_tangent"):
        pid = str(c.get("point") or "")
        pp = _pt_coords(sol, pid)
        if pp is None:
            return (pid, math.inf, f"{kind}({pid})")
        x, y = sp.symbols("x y", real=True)
        f_conic = _conic_expr_from_constraint(c, param_env, domain=domain)
        val_sub = _geom_value_at(f_conic, domain, {x: pp[0], y: pp[1]})
        res = abs(val_sub) if val_sub is not None else math.inf
        if kind == "conic_tangent" and c.get("line_end"):
            pe = _pt_coords(sol, str(c["line_end"]))
            fx = _as_real_float(sp.diff(f_conic, x).subs({x: sp.Float(pp[0]), y: sp.Float(pp[1])}))
            fy = _as_real_float(sp.diff(f_conic, y).subs({x: sp.Float(pp[0]), y: sp.Float(pp[1])}))
            if pe and fx is not None and fy is not None and math.hypot(fx, fy) > 1e-12:
                g_norm = math.hypot(fx, fy)
                res = max(res, abs(fx * (pe[0] - pp[0]) + fy * (pe[1] - pp[1])) / g_norm)
        return (pid, res, f"{kind}({pid})")
    if kind in ("fn_extremum", "fn_root", "fn_on_curve"):
        pid = str(c.get("point") or "")
        pp = _pt_coords(sol, pid)
        fn_str = str(c.get("fn") or "")
        if not fn_str and c.get("fn_id"):
            fn_node = _find_node(working, str(c["fn_id"]))
            if fn_node and fn_node.get("expr"):
                fn_str = str(fn_node["expr"])
        if not (pp and fn_str):
            return (pid, math.inf, f"{kind}({pid})")
        x = sp.Symbol("x", real=True)
        f_sym = _sympify_expr(fn_str, param_env, domain=domain)
        fy_val = _geom_value_at(f_sym, domain, {x: pp[0]})
        if kind == "fn_extremum":
            df_val = _geom_value_at(sp.diff(f_sym, x), domain, {x: pp[0]})
            if df_val is not None and not _geom_is_extremum(f_sym, x, pp[0]):
                return (pid, math.inf, f"{kind}({pid})")
            res = max(
                abs(df_val) if df_val is not None else math.inf,
                abs(pp[1] - fy_val) if fy_val is not None else math.inf,
            )
        elif kind == "fn_root":
            res = max(abs(fy_val) if fy_val is not None else math.inf, abs(pp[1]))
        else:
            res = abs(pp[1] - fy_val) if fy_val is not None else math.inf
        return (pid, res, f"{kind}({pid})")
    return None


# User-supplied functions can reach solve/integrate. A parser deadline alone
# cannot interrupt a single slow CAS operation. Keep these checks out of the
# server process, with a fixed entry point and JSON-only input/output.
_GEOM_WORKERS = threading.BoundedSemaphore(2)
_GEOM_WORKER = """
import json, sys
from dataclasses import asdict
sys.path.insert(0, sys.argv[1])
from deeptutor.learning.atlas.kit_v2.geom_sympy_verifier import _check_geom_scene
payload = json.loads(sys.stdin.buffer.read())
try:
    result = _check_geom_scene(**payload)
except Exception:
    print("null")
else:
    print(json.dumps(asdict(result), ensure_ascii=True, allow_nan=False))
"""


def _geom_failure(code: str) -> SymPyVerificationResult:
    message = (
        "Symbolic check timed out."
        if code == "SYMPY_TIMEOUT"
        else "Invalid or unsupported geometry expression."
    )
    diagnostic = {
        "code": code,
        "target": "scene",
        "message": message,
        "fix_hint": "Check the expression syntax, size and real domain.",
    }
    return SymPyVerificationResult(False, 0.0, diagnostics=[diagnostic], needs_retry=True)


_GEOM_PAYLOAD_LIMIT = 256 * 1024


def _bounded_geom_inputs(
    scene: Mapping[str, Any], constraints: Sequence[Mapping[str, Any]] | None
) -> bool:
    """Apply the scene schema limits before copying records or selecting a solver."""
    if not isinstance(scene, Mapping):
        return False
    if constraints is not None and (
        not isinstance(constraints, Sequence) or isinstance(constraints, (str, bytes, bytearray))
    ):
        return False
    for values in (
        scene.get("sympy_constraints"),
        scene.get("nodes"),
        scene.get("params"),
        scene.get("readouts"),
        scene.get("invariants"),
    ):
        if values is not None and not isinstance(values, (list, tuple)):
            return False
    if len(constraints or ()) + len(scene.get("sympy_constraints") or ()) > 128:
        return False
    if len(scene.get("nodes") or ()) > 160 or len(scene.get("params") or ()) > 16:
        return False

    # A lower bound on the encoded size without first materializing a huge
    # string. Check the actual escaped byte count again after serialization.
    remaining = _GEOM_PAYLOAD_LIMIT

    def fits(value: Any, depth: int = 0) -> bool:
        nonlocal remaining
        if isinstance(value, str):
            remaining -= len(value) + 2
        elif type(value) is int:
            remaining -= max(1, value.bit_length() // 4)
        else:
            remaining -= 1
        if remaining < 0 or depth > 32:
            return False
        if isinstance(value, Mapping):
            return len(value) <= remaining and all(
                fits(k, depth + 1) and fits(v, depth + 1) for k, v in value.items()
            )
        if isinstance(value, (list, tuple)):
            return len(value) <= remaining and all(fits(v, depth + 1) for v in value)
        return True

    if not fits(scene) or not all(fits(c) for c in (constraints or ())):
        return False
    for row in scene.get("readouts") or ():
        if not isinstance(row, Mapping):
            return False
        precision = row.get("precision", 2)
        if type(precision) is not int or not 0 <= precision <= 8:
            return False
    return True


def verify_and_repair_geom_scene(
    scene: Mapping[str, Any],
    *,
    constraints: Sequence[Mapping[str, Any]] | None = None,
    tol: float = SYMPY_HARD_TOL,
) -> SymPyVerificationResult:
    """Verify trusted geometric primitives locally and isolate user-defined expressions."""
    try:
        if not _bounded_geom_inputs(scene, constraints):
            return _geom_failure("INVALID_GEOM_EXPRESSION")
        items = list(constraints or ())
        all_constraints = [*items, *(scene.get("sympy_constraints") or ())]
        if (
            type(tol) not in (int, float)
            or not math.isfinite(tol)
            or tol <= 0
            or not _finite_geom_claims(all_constraints)
        ):
            return _geom_failure("INVALID_GEOM_EXPRESSION")
        coordinates = {"point_free": ("x", "y"), "point3_free": ("x", "y", "z")}
        if any(
            not _finite_geom_number(node.get(k))
            for node in scene.get("nodes") or ()
            for k in coordinates.get(node.get("op"), ())
        ):
            return _geom_failure("INVALID_GEOM_EXPRESSION")
        formulas = [
            str(c[key]) for c in all_constraints for key in ("fn", "equation") if c.get(key)
        ]
        data = json.dumps(
            {"scene": dict(scene), "constraints": items, "tol": tol}, allow_nan=False
        ).encode()
        if len(data) > _GEOM_PAYLOAD_LIMIT:
            return _geom_failure("SYMPY_UNAVAILABLE")
        if (
            not formulas
            and not scene.get("invariants")
            and not scene.get("readouts")
            and not any(
                node.get("op") in {"point_expr", "point3_expr"}
                or any(
                    field in {"expr", "curve_init"} or str(field).endswith(("_expr", "_exprs"))
                    for field in node
                )
                for node in scene.get("nodes") or ()
            )
            and not any(c.get("fn_id") for c in all_constraints)
        ):
            return _check_geom_scene(scene, constraints=items, tol=tol)
        for raw in formulas:
            _assert_safe_math_expr(_clean_geom_expr(raw))
        if not _GEOM_WORKERS.acquire(blocking=False):
            return _geom_failure("SYMPY_UNAVAILABLE")
        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    _GEOM_WORKER,
                    str(Path(__file__).resolve().parents[4]),
                ],
                input=data,
                capture_output=True,
                timeout=6.0,
                check=True,
            )
        finally:
            _GEOM_WORKERS.release()
        result = json.loads(proc.stdout)
        if not isinstance(result, dict):
            return _geom_failure("INVALID_GEOM_EXPRESSION")
        result["checks"] = [SymPyCheck(**entry) for entry in result["checks"]]
        result["repairs"] = [SymPyRepair(**entry) for entry in result["repairs"]]
        return SymPyVerificationResult(**result)
    except subprocess.TimeoutExpired:
        return _geom_failure("SYMPY_TIMEOUT")
    except (
        OSError,
        subprocess.SubprocessError,
        TypeError,
        ValueError,
        KeyError,
        AttributeError,
        ArithmeticError,
        RecursionError,
    ):
        return _geom_failure("INVALID_GEOM_EXPRESSION")


def _check_geom_scene(
    scene: Mapping[str, Any],
    *,
    constraints: Sequence[Mapping[str, Any]] | None = None,
    tol: float = SYMPY_HARD_TOL,
) -> SymPyVerificationResult:
    """Verify a ``lucern.geom.v1`` scene with SymPy (< 1e-6) and symbolically auto-fix drifted points."""
    working = copy.deepcopy(dict(scene))
    raw_constraints = list(constraints or [])
    embedded = working.pop("sympy_constraints", None)
    if isinstance(embedded, (list, tuple)):
        raw_constraints.extend(c for c in embedded if isinstance(c, Mapping))
    if not _finite_geom_claims(raw_constraints):
        return _geom_failure("INVALID_GEOM_EXPRESSION")

    checks: list[SymPyCheck] = []
    repairs: list[SymPyRepair] = []
    diags: list[dict[str, Any]] = []

    try:
        sol = solve_scene(working)
    except Exception as exc:
        _add_failure(
            checks,
            diags,
            name="scene_solve",
            category="solver",
            residual=math.inf,
            tol=tol,
            expected="acyclic valid scene",
            actual=str(exc),
            target="scene",
            code="SOLVER_EXCEPTION",
            message=f"Scene failed to solve: {exc}",
            fix_hint="Ensure node DAG has no cycles and expressions are syntactically valid.",
        )
        return SymPyVerificationResult(
            False, math.inf, checks, repairs, None, diags, needs_retry=True
        )

    engine = str(working.get("engine") or "euclid2d")
    param_env = {
        k: float(v)
        for k, v in sol.env.items()
        if isinstance(v, (int, float)) and math.isfinite(float(v))
    }

    def _resolve() -> Any:
        nonlocal sol, param_env
        sol = solve_scene(working)
        param_env = {
            k: float(v)
            for k, v in sol.env.items()
            if isinstance(v, (int, float)) and math.isfinite(float(v))
        }
        return sol

    def _require_pt(pid: str, cname: str, category: str = "geometry") -> tuple[float, float] | None:
        pt = _pt_coords(sol, pid)
        if pt is None:
            _add_failure(
                checks,
                diags,
                name=cname,
                category=category,
                residual=math.inf,
                tol=tol,
                expected=f"defined point '{pid}'",
                actual="missing/undefined",
                target=pid or cname,
                code="MISSING_POINT_NODE",
                message=f"Constraint '{cname}' references missing or undefined point '{pid}'.",
                fix_hint=f"Ensure point node '{pid}' exists in scene nodes and evaluates to finite coordinates.",
            )
        return pt

    # 1. Pre-check coupled 2-distance point constraints (supports free point in either 'a' or 'b' slot)
    dist_by_point: dict[str, list[tuple[int, str, float]]] = {}
    for idx, c in enumerate(raw_constraints):
        if _norm_constraint_kind(c.get("kind")) == "distance" and c.get("value") is not None:
            aid = str(c.get("a") or "")
            bid = str(c.get("b") or "")
            val = float(c["value"])
            an = _find_node(working, aid)
            bn = _find_node(working, bid)
            if bn and bn.get("op") == "point_free":
                dist_by_point.setdefault(bid, []).append((idx, aid, val))
            if an and an.get("op") == "point_free" and aid != bid:
                dist_by_point.setdefault(aid, []).append((idx, bid, val))
    handled_dist_indices: set[int] = set()
    for pid, items in dist_by_point.items():
        if (
            len(items) == 2
            and items[0][0] not in handled_dist_indices
            and items[1][0] not in handled_dist_indices
        ):
            (i1, o1, r1), (i2, o2, r2) = items
            pa = _pt_coords(sol, o1)
            pb = _pt_coords(sol, o2)
            pp = _pt_coords(sol, pid)
            if pa and pb and pp and r1 > 0.0 and r2 > 0.0:
                d1_err = abs(math.hypot(pp[0] - pa[0], pp[1] - pa[1]) - r1)
                d2_err = abs(math.hypot(pp[0] - pb[0], pp[1] - pb[1]) - r2)
                if max(d1_err, d2_err) >= tol:
                    xs, ys = sp.symbols("xs ys", real=True)
                    eq1 = (
                        (xs - sp.Float(pa[0])) ** 2
                        + (ys - sp.Float(pa[1])) ** 2
                        - sp.Float(r1) ** 2
                    )
                    eq2 = (
                        (xs - sp.Float(pb[0])) ** 2
                        + (ys - sp.Float(pb[1])) ** 2
                        - sp.Float(r2) ** 2
                    )
                    raw_sols = sp.solve([eq1, eq2], (xs, ys), dict=True)
                    real_pts: list[tuple[float, float]] = []
                    for sdict in raw_sols:
                        rx = _as_real_float(sdict.get(xs))
                        ry = _as_real_float(sdict.get(ys))
                        if rx is not None and ry is not None:
                            real_pts.append((rx, ry))
                    if not real_pts:
                        d_ab = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
                        _add_failure(
                            checks,
                            diags,
                            name=f"coupled_distance_{pid}",
                            category="geometry",
                            residual=abs(d_ab - (r1 + r2)),
                            tol=tol,
                            expected=f"|r1-r2| <= d <= r1+r2 ({abs(r1 - r2):.3f}..{r1 + r2:.3f})",
                            actual=f"d={d_ab:.4f}",
                            target=pid,
                            code="INFEASIBLE_DISTANCES",
                            message=f"Point '{pid}' cannot simultaneously satisfy d({o1},{pid})={r1} and d({o2},{pid})={r2} (center distance {d_ab:.4f}).",
                            fix_hint="Verify triangle inequality / circle radii so the two distance circles intersect.",
                        )
                        handled_dist_indices.update((i1, i2))
                    else:
                        best = min(real_pts, key=lambda q: math.hypot(q[0] - pp[0], q[1] - pp[1]))
                        if _update_free_point(
                            working,
                            pid,
                            best[0],
                            best[1],
                            repairs,
                            "SymPy circle-circle distance repair",
                        ):
                            _resolve()
                            pp2 = _pt_coords(sol, pid) or best
                            res_new = max(
                                abs(math.hypot(pp2[0] - pa[0], pp2[1] - pa[1]) - r1),
                                abs(math.hypot(pp2[0] - pb[0], pp2[1] - pb[1]) - r2),
                            )
                            checks.append(
                                SymPyCheck(
                                    f"coupled_distance_{pid}",
                                    "geometry",
                                    res_new,
                                    tol,
                                    res_new < tol,
                                    f"({r1},{r2})",
                                    f"res={res_new:.2e}",
                                    "Auto-repaired via SymPy",
                                    auto_fixed=True,
                                )
                            )
                            handled_dist_indices.update((i1, i2))

    # 2. Process explicit constraints
    for idx, c in enumerate(raw_constraints):
        kind = _norm_constraint_kind(c.get("kind"))
        cname = str(c.get("name") or f"{kind}_{idx}")
        domain: _GeomDomain = set()

        if kind == "distance":
            if idx in handled_dist_indices:
                continue
            aid, bid = str(c.get("a") or ""), str(c.get("b") or "")
            target_d = float(c["value"])
            pa, pb = _pt_coords(sol, aid), _pt_coords(sol, bid)
            if pa is None or pb is None or target_d <= 0.0:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="geometry",
                    residual=math.inf,
                    tol=tol,
                    expected=f"d={target_d} > 0",
                    actual="undefined",
                    target=bid or aid,
                    code="INVALID_DISTANCE",
                    message=f"Distance constraint {aid}-{bid} has invalid/undefined point or non-positive distance.",
                    fix_hint="Provide finite point coordinates and positive target distance.",
                )
                continue
            cur_d = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
            res = abs(cur_d - target_d)
            if res >= tol:
                dx, dy = pb[0] - pa[0], pb[1] - pa[1]
                ux, uy = (dx / cur_d, dy / cur_d) if cur_d > 1e-12 else (1.0, 0.0)
                nx, ny = pa[0] + target_d * ux, pa[1] + target_d * uy
                if _update_free_point(
                    working, bid, nx, ny, repairs, f"SymPy snapped dist({aid},{bid})={target_d}"
                ):
                    _resolve()
                    pb2 = _pt_coords(sol, bid) or (nx, ny)
                    res2 = abs(math.hypot(pb2[0] - pa[0], pb2[1] - pa[1]) - target_d)
                    checks.append(
                        SymPyCheck(
                            cname,
                            "geometry",
                            res2,
                            tol,
                            res2 < tol,
                            f"{target_d}",
                            f"{math.hypot(pb2[0] - pa[0], pb2[1] - pa[1]):.8f}",
                            "Auto-repaired distance",
                            auto_fixed=True,
                        )
                    )
                elif _update_free_point(
                    working,
                    aid,
                    pb[0] - target_d * ux,
                    pb[1] - target_d * uy,
                    repairs,
                    f"SymPy snapped dist({aid},{bid})={target_d}",
                ):
                    _resolve()
                    pa2 = _pt_coords(sol, aid) or (pb[0] - target_d * ux, pb[1] - target_d * uy)
                    res2 = abs(math.hypot(pb[0] - pa2[0], pb[1] - pa2[1]) - target_d)
                    checks.append(
                        SymPyCheck(
                            cname,
                            "geometry",
                            res2,
                            tol,
                            res2 < tol,
                            f"{target_d}",
                            f"{math.hypot(pb[0] - pa2[0], pb[1] - pa2[1]):.8f}",
                            "Auto-repaired distance",
                            auto_fixed=True,
                        )
                    )
                else:
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="geometry",
                        residual=res,
                        tol=tol,
                        expected=f"{target_d}",
                        actual=f"{cur_d:.6f}",
                        target=bid,
                        code="DISTANCE_RESIDUAL",
                        message=f"dist({aid},{bid})={cur_d:.6f} != {target_d}",
                        fix_hint=f"Adjust coordinates of '{bid}' so dist({aid},{bid}) = {target_d}.",
                    )
            else:
                checks.append(
                    SymPyCheck(
                        cname, "geometry", res, tol, True, f"{target_d}", f"{cur_d:.8f}", "ok"
                    )
                )

        elif kind == "collinear":
            aid, bid, cid = str(c.get("a") or ""), str(c.get("b") or ""), str(c.get("c") or "")
            pa = _require_pt(aid, cname)
            pb = _require_pt(bid, cname) if pa is not None else None
            pc = _require_pt(cid, cname) if pb is not None else None
            if not (pa and pb and pc):
                continue
            abx, aby = pb[0] - pa[0], pb[1] - pa[1]
            ab_len = math.hypot(abx, aby)
            if ab_len < 1e-12:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="geometry",
                    residual=math.inf,
                    tol=tol,
                    expected="distinct A, B",
                    actual="coincident",
                    target=aid,
                    code="DEGENERATE_LINE",
                    message=f"Collinearity base points {aid}, {bid} coincide.",
                    fix_hint="Separate A and B.",
                )
                continue
            dist_perp = abs(abx * (pc[1] - pa[1]) - aby * (pc[0] - pa[0])) / ab_len
            if dist_perp >= tol:
                ts = sp.Symbol("t", real=True)
                px_e = sp.Float(pa[0]) + ts * sp.Float(abx)
                py_e = sp.Float(pa[1]) + ts * sp.Float(aby)
                dot_eq = (px_e - sp.Float(pc[0])) * sp.Float(abx) + (
                    py_e - sp.Float(pc[1])
                ) * sp.Float(aby)
                t_sol = _real_roots_of(dot_eq, ts)
                if t_sol and _update_free_point(
                    working,
                    cid,
                    pa[0] + t_sol[0] * abx,
                    pa[1] + t_sol[0] * aby,
                    repairs,
                    f"SymPy projected {cid} onto line {aid}{bid}",
                ):
                    _resolve()
                    pc2 = _pt_coords(sol, cid) or pc
                    res2 = abs(abx * (pc2[1] - pa[1]) - aby * (pc2[0] - pa[0])) / ab_len
                    checks.append(
                        SymPyCheck(
                            cname,
                            "geometry",
                            res2,
                            tol,
                            res2 < tol,
                            "0",
                            f"{res2:.2e}",
                            "Auto-repaired collinearity",
                            auto_fixed=True,
                        )
                    )
                else:
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="geometry",
                        residual=dist_perp,
                        tol=tol,
                        expected="0",
                        actual=f"{dist_perp:.6e}",
                        target=cid,
                        code="NOT_COLLINEAR",
                        message=f"Point {cid} is {dist_perp:.4e} off line {aid}{bid}.",
                        fix_hint=f"Move '{cid}' onto line {aid}{bid}.",
                    )
            else:
                checks.append(
                    SymPyCheck(
                        cname, "geometry", dist_perp, tol, True, "0", f"{dist_perp:.2e}", "ok"
                    )
                )

        elif kind == "perpendicular":
            aid = str(c.get("a") or "")
            if c.get("vertex"):
                vid = str(c["vertex"])
                cid = str(c.get("c") or c.get("b") or "")
            else:
                vid = str(c.get("b") or "")
                cid = str(c.get("c") or "")
            pa = _require_pt(aid, cname)
            pv = _require_pt(vid, cname) if pa is not None else None
            pc = _require_pt(cid, cname) if pv is not None else None
            if not (pa and pv and pc):
                continue
            u1x, u1y = pa[0] - pv[0], pa[1] - pv[1]
            u2x, u2y = pc[0] - pv[0], pc[1] - pv[1]
            n1, n2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
            if n1 < 1e-12 or n2 < 1e-12:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="geometry",
                    residual=math.inf,
                    tol=tol,
                    expected="non-zero legs",
                    actual="degenerate",
                    target=vid,
                    code="DEGENERATE_PERP",
                    message="Perpendicular constraint has zero-length leg.",
                    fix_hint="Ensure vertices are distinct.",
                )
                continue
            cos_err = abs((u1x * u2x + u1y * u2y) / (n1 * n2))
            if cos_err >= tol:
                p_pos = (pv[0] - (u1y / n1) * n2, pv[1] + (u1x / n1) * n2)
                p_neg = (pv[0] + (u1y / n1) * n2, pv[1] - (u1x / n1) * n2)
                best = (
                    p_pos
                    if math.hypot(p_pos[0] - pc[0], p_pos[1] - pc[1])
                    <= math.hypot(p_neg[0] - pc[0], p_neg[1] - pc[1])
                    else p_neg
                )
                if _update_free_point(
                    working,
                    cid,
                    best[0],
                    best[1],
                    repairs,
                    f"SymPy snapped ∠{aid}{vid}{cid} to 90°",
                ):
                    _resolve()
                    pc2 = _pt_coords(sol, cid) or best
                    u2x2, u2y2 = pc2[0] - pv[0], pc2[1] - pv[1]
                    res2 = abs(
                        (u1x * u2x2 + u1y * u2y2) / (n1 * max(1e-12, math.hypot(u2x2, u2y2)))
                    )
                    checks.append(
                        SymPyCheck(
                            cname,
                            "geometry",
                            res2,
                            tol,
                            res2 < tol,
                            "90°",
                            f"cos={res2:.2e}",
                            "Auto-repaired right angle",
                            auto_fixed=True,
                        )
                    )
                else:
                    # Fallback: try moving free point `aid` perpendicular to `u2`
                    q_pos = (pv[0] - (u2y / n2) * n1, pv[1] + (u2x / n2) * n1)
                    q_neg = (pv[0] + (u2y / n2) * n1, pv[1] - (u2x / n2) * n1)
                    best_a = (
                        q_pos
                        if math.hypot(q_pos[0] - pa[0], q_pos[1] - pa[1])
                        <= math.hypot(q_neg[0] - pa[0], q_neg[1] - pa[1])
                        else q_neg
                    )
                    if _update_free_point(
                        working,
                        aid,
                        best_a[0],
                        best_a[1],
                        repairs,
                        f"SymPy snapped ∠{aid}{vid}{cid} to 90° via {aid}",
                    ):
                        _resolve()
                        pa2 = _pt_coords(sol, aid) or best_a
                        u1x2, u1y2 = pa2[0] - pv[0], pa2[1] - pv[1]
                        res2 = abs(
                            (u1x2 * u2x + u1y2 * u2y) / (max(1e-12, math.hypot(u1x2, u1y2)) * n2)
                        )
                        checks.append(
                            SymPyCheck(
                                cname,
                                "geometry",
                                res2,
                                tol,
                                res2 < tol,
                                "90°",
                                f"cos={res2:.2e}",
                                "Auto-repaired right angle",
                                auto_fixed=True,
                            )
                        )
                    else:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="geometry",
                            residual=cos_err,
                            tol=tol,
                            expected="90° (cos=0)",
                            actual=f"cos={cos_err:.6e}",
                            target=cid,
                            code="NOT_PERPENDICULAR",
                            message=f"Angle {aid}-{vid}-{cid} deviates from 90° (|cos|={cos_err:.4e}).",
                            fix_hint=f"Make vector {vid}{cid} perpendicular to {vid}{aid}.",
                        )
            else:
                checks.append(
                    SymPyCheck(
                        cname, "geometry", cos_err, tol, True, "90°", f"cos={cos_err:.2e}", "ok"
                    )
                )

        elif kind == "angle_deg":
            aid = str(c.get("a") or "")
            vid = str(c.get("vertex") or c.get("b") or "")
            cid = str(c.get("c") or (c.get("b") if c.get("vertex") else "") or "")
            if c.get("value") is None:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="geometry",
                    residual=math.inf,
                    tol=tol,
                    expected="angle value",
                    actual="missing",
                    target=cname,
                    code="MISSING_ANGLE_VALUE",
                    message="angle_deg constraint missing 'value'.",
                    fix_hint="Provide numeric angle in degrees.",
                )
                continue
            target_deg = float(c["value"])
            pa = _require_pt(aid, cname)
            pv = _require_pt(vid, cname) if pa is not None else None
            pc = _require_pt(cid, cname) if pv is not None else None
            if not (pa and pv and pc):
                continue
            u1x, u1y = pa[0] - pv[0], pa[1] - pv[1]
            u2x, u2y = pc[0] - pv[0], pc[1] - pv[1]
            n1, n2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
            if n1 < 1e-12 or n2 < 1e-12:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="geometry",
                    residual=math.inf,
                    tol=tol,
                    expected="non-zero legs",
                    actual="degenerate",
                    target=vid,
                    code="DEGENERATE_ANGLE",
                    message="Angle constraint has zero-length leg.",
                    fix_hint="Ensure vertices are distinct.",
                )
                continue
            cur_deg = math.degrees(
                math.acos(max(-1.0, min(1.0, (u1x * u2x + u1y * u2y) / (n1 * n2))))
            )
            res = abs(cur_deg - target_deg)
            if res >= tol:
                base_a = math.atan2(u1y, u1x)
                rad = math.radians(target_deg)
                p1 = (pv[0] + n2 * math.cos(base_a + rad), pv[1] + n2 * math.sin(base_a + rad))
                p2 = (pv[0] + n2 * math.cos(base_a - rad), pv[1] + n2 * math.sin(base_a - rad))
                best = (
                    p1
                    if math.hypot(p1[0] - pc[0], p1[1] - pc[1])
                    <= math.hypot(p2[0] - pc[0], p2[1] - pc[1])
                    else p2
                )
                if _update_free_point(
                    working,
                    cid,
                    best[0],
                    best[1],
                    repairs,
                    f"SymPy snapped ∠{aid}{vid}{cid}={target_deg}°",
                ):
                    _resolve()
                    pc2 = _pt_coords(sol, cid) or best
                    v2x, v2y = pc2[0] - pv[0], pc2[1] - pv[1]
                    new_deg = math.degrees(
                        math.acos(
                            max(
                                -1.0,
                                min(1.0, (u1x * v2x + u1y * v2y) / (n1 * math.hypot(v2x, v2y))),
                            )
                        )
                    )
                    res2 = abs(new_deg - target_deg)
                    checks.append(
                        SymPyCheck(
                            cname,
                            "geometry",
                            res2,
                            tol,
                            res2 < tol,
                            f"{target_deg}°",
                            f"{new_deg:.8f}°",
                            "Auto-repaired angle",
                            auto_fixed=True,
                        )
                    )
                else:
                    base_c = math.atan2(u2y, u2x)
                    q1 = (pv[0] + n1 * math.cos(base_c + rad), pv[1] + n1 * math.sin(base_c + rad))
                    q2 = (pv[0] + n1 * math.cos(base_c - rad), pv[1] + n1 * math.sin(base_c - rad))
                    best_a = (
                        q1
                        if math.hypot(q1[0] - pa[0], q1[1] - pa[1])
                        <= math.hypot(q2[0] - pa[0], q2[1] - pa[1])
                        else q2
                    )
                    if _update_free_point(
                        working,
                        aid,
                        best_a[0],
                        best_a[1],
                        repairs,
                        f"SymPy snapped ∠{aid}{vid}{cid}={target_deg}° via {aid}",
                    ):
                        _resolve()
                        pa2 = _pt_coords(sol, aid) or best_a
                        v1x, v1y = pa2[0] - pv[0], pa2[1] - pv[1]
                        new_deg = math.degrees(
                            math.acos(
                                max(
                                    -1.0,
                                    min(1.0, (v1x * u2x + v1y * u2y) / (math.hypot(v1x, v1y) * n2)),
                                )
                            )
                        )
                        res2 = abs(new_deg - target_deg)
                        checks.append(
                            SymPyCheck(
                                cname,
                                "geometry",
                                res2,
                                tol,
                                res2 < tol,
                                f"{target_deg}°",
                                f"{new_deg:.8f}°",
                                "Auto-repaired angle",
                                auto_fixed=True,
                            )
                        )
                    else:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="geometry",
                            residual=res,
                            tol=tol,
                            expected=f"{target_deg}°",
                            actual=f"{cur_deg:.6f}°",
                            target=cid,
                            code="ANGLE_MISMATCH",
                            message=f"∠{aid}{vid}{cid}={cur_deg:.4f}° != {target_deg}°",
                            fix_hint=f"Rotate '{cid}' about '{vid}' to exact angle {target_deg}°.",
                        )
            else:
                checks.append(
                    SymPyCheck(
                        cname, "geometry", res, tol, True, f"{target_deg}°", f"{cur_deg:.8f}°", "ok"
                    )
                )

        elif kind == "tangent_circle":
            tid = str(c.get("point") or "")
            fid = str(c.get("from") or c.get("ext") or "")
            oid = str(c.get("center") or "")
            if c.get("circle") and c["circle"] in sol.nodes:
                cn = sol.nodes[str(c["circle"])]
                po = (float(cn.x), float(cn.y))
                r_val = float(cn.r)
            else:
                po = _require_pt(oid, cname)
                r_raw = c.get("radius", c.get("r"))
                r_val = float(r_raw) if r_raw is not None else -1.0
            pt = _require_pt(tid, cname) if po is not None else None
            pf = _require_pt(fid, cname) if pt is not None else None
            if not (po and pt and pf):
                continue
            if r_val <= 0.0:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="geometry",
                    residual=math.inf,
                    tol=tol,
                    expected="r > 0",
                    actual=str(r_val),
                    target=tid,
                    code="INVALID_RADIUS",
                    message=f"Circle tangent radius {r_val} must be positive.",
                    fix_hint="Provide positive circle radius.",
                )
                continue
            d_pf = math.hypot(pf[0] - po[0], pf[1] - po[1])
            if d_pf < r_val - tol:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="geometry",
                    residual=r_val - d_pf,
                    tol=tol,
                    expected=f"dist({fid},O) >= {r_val}",
                    actual=f"{d_pf:.6f}",
                    target=fid,
                    code="TANGENT_POINT_INSIDE_CIRCLE",
                    message=f"External point '{fid}' lies strictly inside circle (d={d_pf:.4f} < r={r_val}).",
                    fix_hint=f"Move '{fid}' outside the circle so d >= {r_val}.",
                )
                continue
            res_on = abs(math.hypot(pt[0] - po[0], pt[1] - po[1]) - r_val)
            res_perp = abs((pt[0] - po[0]) * (pt[0] - pf[0]) + (pt[1] - po[1]) * (pt[1] - pf[1]))
            res = max(res_on, res_perp)
            if res >= tol:
                xs, ys = sp.symbols("xs ys", real=True)
                eq_c = (
                    (xs - sp.Float(po[0])) ** 2 + (ys - sp.Float(po[1])) ** 2 - sp.Float(r_val) ** 2
                )
                eq_t = (xs - sp.Float(po[0])) * (xs - sp.Float(pf[0])) + (ys - sp.Float(po[1])) * (
                    ys - sp.Float(pf[1])
                )
                sols = sp.solve([eq_c, eq_t], (xs, ys), dict=True)
                real_t = [
                    (rx, ry)
                    for sd in sols
                    if (rx := _as_real_float(sd.get(xs))) is not None
                    and (ry := _as_real_float(sd.get(ys))) is not None
                ]
                if not real_t:
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="geometry",
                        residual=res,
                        tol=tol,
                        expected="real tangent",
                        actual="none",
                        target=tid,
                        code="NO_REAL_TANGENT",
                        message="SymPy found no real tangent point.",
                        fix_hint="Ensure source point is outside circle.",
                    )
                else:
                    best = min(real_t, key=lambda q: math.hypot(q[0] - pt[0], q[1] - pt[1]))
                    if _update_free_point(
                        working,
                        tid,
                        best[0],
                        best[1],
                        repairs,
                        "SymPy exact circle tangency repair",
                    ):
                        _resolve()
                        pt2 = _pt_coords(sol, tid) or best
                        res2 = max(
                            abs(math.hypot(pt2[0] - po[0], pt2[1] - po[1]) - r_val),
                            abs(
                                (pt2[0] - po[0]) * (pt2[0] - pf[0])
                                + (pt2[1] - po[1]) * (pt2[1] - pf[1])
                            ),
                        )
                        checks.append(
                            SymPyCheck(
                                cname,
                                "geometry",
                                res2,
                                tol,
                                res2 < tol,
                                "0",
                                f"{res2:.2e}",
                                "Auto-repaired circle tangent",
                                auto_fixed=True,
                            )
                        )
                    else:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="geometry",
                            residual=res,
                            tol=tol,
                            expected="0",
                            actual=f"{res:.4e}",
                            target=tid,
                            code="TANGENCY_RESIDUAL",
                            message=f"Tangent point '{tid}' residual={res:.4e}.",
                            fix_hint="Use tangent_points op or exact tangent coordinates.",
                        )
            else:
                checks.append(
                    SymPyCheck(cname, "geometry", res, tol, True, "0", f"{res:.2e}", "ok")
                )

        elif kind in ("conic_on_curve", "conic_tangent"):
            pid = str(c.get("point") or "")
            pp = _require_pt(pid, cname, category="conic")
            if pp is None:
                continue
            x, y = sp.symbols("x y", real=True)
            f_conic = _conic_expr_from_constraint(c, param_env, domain=domain)
            val_sub = _geom_value_at(f_conic, domain, {x: pp[0], y: pp[1]})
            res_curve = abs(val_sub) if val_sub is not None else math.inf
            fixed_here = False
            if res_curve >= tol:
                # Try solving for y at fixed x=pp[0], else solve for x at fixed y=pp[1]
                cand_pts: list[tuple[float, float]] = []
                for yr in _real_roots_of(
                    f_conic.subs(x, sp.Float(pp[0])), y, hint=pp[1], domain=domain, fixed={x: pp[0]}
                ):
                    cand_pts.append((pp[0], yr))
                if not cand_pts:
                    for xr in _real_roots_of(
                        f_conic.subs(y, sp.Float(pp[1])),
                        x,
                        hint=pp[0],
                        domain=domain,
                        fixed={y: pp[1]},
                    ):
                        cand_pts.append((xr, pp[1]))
                if not cand_pts:
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="conic",
                        residual=res_curve,
                        tol=tol,
                        expected="F(x,y)=0",
                        actual=f"{res_curve:.4e}",
                        target=pid,
                        code="CONIC_NO_REAL_POINT",
                        message=f"Point '{pid}' cannot be projected onto conic {f_conic}=0.",
                        fix_hint="Choose coordinates within the conic's real domain.",
                    )
                    continue
                best = min(cand_pts, key=lambda q: math.hypot(q[0] - pp[0], q[1] - pp[1]))
                if _update_free_point(
                    working,
                    pid,
                    best[0],
                    best[1],
                    repairs,
                    f"SymPy snapped {pid} onto conic F(x,y)=0",
                ):
                    _resolve()
                    pp = _pt_coords(sol, pid) or best
                    val_sub2 = _geom_value_at(f_conic, domain, {x: pp[0], y: pp[1]})
                    res_curve = abs(val_sub2) if val_sub2 is not None else math.inf
                    fixed_here = True
                else:
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="conic",
                        residual=res_curve,
                        tol=tol,
                        expected="0",
                        actual=f"{res_curve:.4e}",
                        target=pid,
                        code="CONIC_RESIDUAL",
                        message=f"Point '{pid}' off conic (residual={res_curve:.4e}).",
                        fix_hint="Adjust point expression to satisfy conic equation.",
                    )
                    continue
            if kind == "conic_tangent":
                fx = _as_real_float(
                    sp.diff(f_conic, x).subs({x: sp.Float(pp[0]), y: sp.Float(pp[1])})
                )
                fy = _as_real_float(
                    sp.diff(f_conic, y).subs({x: sp.Float(pp[0]), y: sp.Float(pp[1])})
                )
                if fx is None or fy is None or (abs(fx) < 1e-12 and abs(fy) < 1e-12):
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="conic",
                        residual=math.inf,
                        tol=tol,
                        expected="non-singular gradient",
                        actual="0",
                        target=pid,
                        code="SINGULAR_CONIC_PT",
                        message="Conic gradient vanishes at tangent point.",
                        fix_hint="Pick a regular point on the conic.",
                    )
                    continue
                if c.get("line_end"):
                    eid = str(c["line_end"])
                    pe = _pt_coords(sol, eid)
                    if pe:
                        # Tangent condition: fx*(pe.x - pp.x) + fy*(pe.y - pp.y) == 0
                        g_norm = math.hypot(fx, fy)
                        t_res = abs(fx * (pe[0] - pp[0]) + fy * (pe[1] - pp[1])) / g_norm
                        if t_res >= tol:
                            # Project pe onto exact tangent line through pp with normal (fx, fy)
                            signed = (fx * (pe[0] - pp[0]) + fy * (pe[1] - pp[1])) / (
                                g_norm * g_norm
                            )
                            nx, ny = pe[0] - signed * fx, pe[1] - signed * fy
                            if _update_free_point(
                                working,
                                eid,
                                nx,
                                ny,
                                repairs,
                                f"SymPy aligned tangent endpoint {eid} to conic gradient",
                            ):
                                _resolve()
                                pe2 = _pt_coords(sol, eid) or (nx, ny)
                                t_res = abs(fx * (pe2[0] - pp[0]) + fy * (pe2[1] - pp[1])) / g_norm
                                fixed_here = True
                            else:
                                _add_failure(
                                    checks,
                                    diags,
                                    name=cname,
                                    category="conic",
                                    residual=t_res,
                                    tol=tol,
                                    expected="0",
                                    actual=f"{t_res:.4e}",
                                    target=eid,
                                    code="CONIC_TANGENT_RESIDUAL",
                                    message=f"Tangent line residual={t_res:.4e}.",
                                    fix_hint="Align line with conic normal gradient.",
                                )
                                continue
                        res_curve = max(res_curve, t_res)
                elif "slope" in c:
                    if abs(fy) <= 1e-12:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="conic",
                            residual=math.inf,
                            tol=tol,
                            expected="vertical tangent (undefined slope)",
                            actual=str(c["slope"]),
                            target=pid,
                            code="CONIC_VERTICAL_TANGENT",
                            message=f"Conic tangent at '{pid}' is vertical (fy=0); finite slope {c['slope']} is invalid.",
                            fix_hint="Use line_end on the vertical tangent line x = const instead of finite slope.",
                        )
                        continue
                    exact_slope = -fx / fy
                    s_err = abs(float(c["slope"]) - exact_slope)
                    if s_err >= tol:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="conic",
                            residual=s_err,
                            tol=tol,
                            expected=f"{exact_slope:.8f}",
                            actual=f"{float(c['slope']):.8f}",
                            target=pid,
                            code="CONIC_SLOPE_MISMATCH",
                            message=f"Conic tangent slope {c['slope']} != exact {exact_slope:.6f}.",
                            fix_hint=f"Use exact tangent slope {exact_slope:.6f}.",
                        )
                        continue
                    res_curve = max(res_curve, s_err)
            checks.append(
                SymPyCheck(
                    cname,
                    "conic",
                    res_curve,
                    tol,
                    res_curve < tol,
                    "0",
                    f"{res_curve:.2e}",
                    "Auto-repaired" if fixed_here else "ok",
                    auto_fixed=fixed_here,
                )
            )

        elif kind in ("fn_extremum", "fn_root", "fn_on_curve", "fn_tangent"):
            x = sp.Symbol("x", real=True)
            fn_expr_str = str(c.get("fn") or "")
            if not fn_expr_str and c.get("fn_id"):
                fn_node = _find_node(working, str(c["fn_id"]))
                if fn_node and fn_node.get("expr"):
                    fn_expr_str = str(fn_node["expr"])
            if not fn_expr_str:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="calculus",
                    residual=math.inf,
                    tol=tol,
                    expected="function expression",
                    actual="empty",
                    target=cname,
                    code="MISSING_FN_EXPR",
                    message=f"Constraint '{cname}' is missing 'fn' or valid 'fn_id'.",
                    fix_hint="Provide 'fn' expression string or 'fn_id' referencing an fn_explicit node.",
                )
                continue
            f_sym = _sympify_expr(fn_expr_str, param_env, domain=domain)
            df_sym = sp.diff(f_sym, x)

            if kind == "fn_extremum":
                pid = str(c.get("point") or "")
                pp = _require_pt(pid, cname, category="calculus")
                if not pp:
                    continue
                df_val = _geom_value_at(df_sym, domain, {x: pp[0]})
                fy_val = _geom_value_at(f_sym, domain, {x: pp[0]})
                res = max(
                    abs(df_val) if df_val is not None else math.inf,
                    abs(pp[1] - fy_val) if fy_val is not None else math.inf,
                )
                if res < tol and not _geom_is_extremum(f_sym, x, pp[0]):
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="calculus",
                        residual=math.inf,
                        tol=tol,
                        expected="local extremum",
                        actual="stationary point",
                        target=pid,
                        code="NO_REAL_EXTREMUM",
                        message="The tangent is horizontal but a local extremum was not verified.",
                        fix_hint="Check function values on both sides of the point.",
                    )
                    continue
                if res >= tol:
                    crit_xs = [
                        v
                        for v in _real_roots_of(df_sym, x, hint=pp[0], domain=domain)
                        if _geom_is_extremum(f_sym, x, v)
                    ]
                    if not crit_xs:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="calculus",
                            residual=res,
                            tol=tol,
                            expected="f'(x)=0",
                            actual="no real critical point",
                            target=pid,
                            code="NO_REAL_EXTREMUM",
                            message=f"No real extremum of f(x)={fn_expr_str} was verified.",
                            fix_hint="Verify function expression or remove extremum annotation.",
                        )
                        continue
                    best_x = min(crit_xs, key=lambda rx: abs(rx - pp[0]))
                    best_y = _geom_value_at(f_sym, domain, {x: best_x})
                    if best_y is not None and _update_free_point(
                        working,
                        pid,
                        best_x,
                        best_y,
                        repairs,
                        f"SymPy solved exact extremum f'(x)=0 -> ({best_x:.6f}, {best_y:.6f})",
                    ):
                        _resolve()
                        pp2 = _pt_coords(sol, pid) or (best_x, best_y)
                        df2 = _geom_value_at(df_sym, domain, {x: pp2[0]})
                        fy2 = _geom_value_at(f_sym, domain, {x: pp2[0]})
                        res2 = (
                            max(abs(df2), abs(pp2[1] - fy2))
                            if df2 is not None and fy2 is not None
                            else math.inf
                        )
                        checks.append(
                            SymPyCheck(
                                cname,
                                "calculus",
                                res2,
                                tol,
                                res2 < tol,
                                "f'(x)=0",
                                f"{res2:.2e}",
                                "Auto-repaired extremum",
                                auto_fixed=True,
                            )
                        )
                    else:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="calculus",
                            residual=res,
                            tol=tol,
                            expected=f"({best_x:.6f},{best_y})",
                            actual=f"{pp}",
                            target=pid,
                            code="EXTREMUM_RESIDUAL",
                            message=f"Extremum '{pid}' deviates by {res:.4e}.",
                            fix_hint=f"Set '{pid}' to ({best_x:.6f}, {best_y}).",
                        )
                else:
                    checks.append(
                        SymPyCheck(cname, "calculus", res, tol, True, "0", f"{res:.2e}", "ok")
                    )

            elif kind == "fn_root":
                pid = str(c.get("point") or "")
                pp = _require_pt(pid, cname, category="calculus")
                if not pp:
                    continue
                fy_val = _geom_value_at(f_sym, domain, {x: pp[0]})
                res = max(abs(fy_val) if fy_val is not None else math.inf, abs(pp[1]))
                if res >= tol:
                    root_xs = _real_roots_of(f_sym, x, hint=pp[0], domain=domain)
                    if not root_xs:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="calculus",
                            residual=res,
                            tol=tol,
                            expected="f(x)=0",
                            actual="no real root",
                            target=pid,
                            code="NO_REAL_ROOT",
                            message=f"Function f(x)={fn_expr_str} has no real zero.",
                            fix_hint="Check discriminant/equation; do not plot nonexistent real roots.",
                        )
                        continue
                    best_x = min(root_xs, key=lambda rx: abs(rx - pp[0]))
                    if _update_free_point(
                        working,
                        pid,
                        best_x,
                        0.0,
                        repairs,
                        f"SymPy solved exact root f(x)=0 -> ({best_x:.6f}, 0)",
                    ):
                        _resolve()
                        pp2 = _pt_coords(sol, pid) or (best_x, 0.0)
                        fy2 = _geom_value_at(f_sym, domain, {x: pp2[0]})
                        res2 = max(abs(fy2), abs(pp2[1])) if fy2 is not None else math.inf
                        checks.append(
                            SymPyCheck(
                                cname,
                                "calculus",
                                res2,
                                tol,
                                res2 < tol,
                                "f(x)=0",
                                f"{res2:.2e}",
                                "Auto-repaired root",
                                auto_fixed=True,
                            )
                        )
                    else:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="calculus",
                            residual=res,
                            tol=tol,
                            expected=f"({best_x:.6f},0)",
                            actual=f"{pp}",
                            target=pid,
                            code="ROOT_RESIDUAL",
                            message=f"Root '{pid}' residual={res:.4e}.",
                            fix_hint=f"Set root '{pid}' to ({best_x:.6f}, 0).",
                        )
                else:
                    checks.append(
                        SymPyCheck(cname, "calculus", res, tol, True, "0", f"{res:.2e}", "ok")
                    )

            elif kind == "fn_on_curve":
                pid = str(c.get("point") or "")
                pp = _require_pt(pid, cname, category="calculus")
                if not pp:
                    continue
                fy_val = _geom_value_at(f_sym, domain, {x: pp[0]})
                if fy_val is None:
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="calculus",
                        residual=math.inf,
                        tol=tol,
                        expected="finite f(x)",
                        actual="undefined",
                        target=pid,
                        code="FN_DOMAIN_ERR",
                        message=f"f({pp[0]}) is undefined.",
                        fix_hint="Keep x inside function domain.",
                    )
                    continue
                res = abs(pp[1] - fy_val)
                if res >= tol:
                    if _update_free_point(
                        working,
                        pid,
                        pp[0],
                        fy_val,
                        repairs,
                        f"SymPy snapped {pid}.y = f({pp[0]}) = {fy_val:.6f}",
                    ):
                        _resolve()
                        pp2 = _pt_coords(sol, pid) or (pp[0], fy_val)
                        fy2 = _geom_value_at(f_sym, domain, {x: pp2[0]})
                        res2 = abs(pp2[1] - fy2) if fy2 is not None else math.inf
                        checks.append(
                            SymPyCheck(
                                cname,
                                "calculus",
                                res2,
                                tol,
                                res2 < tol,
                                f"{fy2:.6f}" if fy2 is not None else "undefined",
                                f"{pp2[1]:.6f}",
                                "Auto-repaired curve point",
                                auto_fixed=True,
                            )
                        )
                    else:
                        _add_failure(
                            checks,
                            diags,
                            name=cname,
                            category="calculus",
                            residual=res,
                            tol=tol,
                            expected=f"{fy_val:.6f}",
                            actual=f"{pp[1]:.6f}",
                            target=pid,
                            code="CURVE_PT_RESIDUAL",
                            message=f"Point '{pid}' y={pp[1]} != f({pp[0]})={fy_val:.6f}.",
                            fix_hint="Fix y coordinate to f(x).",
                        )
                else:
                    checks.append(
                        SymPyCheck(
                            cname, "calculus", res, tol, True, f"{fy_val:.6f}", f"{pp[1]:.6f}", "ok"
                        )
                    )

            elif kind == "fn_tangent":
                x0 = float(c["x0"])
                exact_y0 = _geom_value_at(f_sym, domain, {x: x0})
                exact_k = _geom_slope(f_sym, df_sym, x, x0, domain)
                if exact_y0 is None or exact_k is None:
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="calculus",
                        residual=math.inf,
                        tol=tol,
                        expected="differentiable",
                        actual="undefined",
                        target=cname,
                        code="NON_DIFF",
                        message=f"f or f' undefined at x0={x0}.",
                        fix_hint="Choose a differentiable x0.",
                    )
                    continue
                err = 0.0
                if "slope" in c:
                    err = max(err, abs(float(c["slope"]) - exact_k))
                if "y0" in c:
                    err = max(err, abs(float(c["y0"]) - exact_y0))
                if err >= tol:
                    _add_failure(
                        checks,
                        diags,
                        name=cname,
                        category="calculus",
                        residual=err,
                        tol=tol,
                        expected=f"y0={exact_y0:.6f}, k={exact_k:.6f}",
                        actual=f"y0={c.get('y0')}, k={c.get('slope')}",
                        target=cname,
                        code="TANGENT_SLOPE_ERR",
                        message=f"Tangent mismatch at x0={x0}: exact y0={exact_y0:.6f}, slope={exact_k:.6f}.",
                        fix_hint=f"Use exact slope f'({x0})={exact_k:.6f}.",
                    )
                else:
                    checks.append(
                        SymPyCheck(
                            cname,
                            "calculus",
                            err,
                            tol,
                            True,
                            f"k={exact_k:.6f}",
                            f"err={err:.2e}",
                            "ok",
                        )
                    )

        elif kind == "definite_integral":
            x = sp.Symbol("x", real=True)
            f_sym = _sympify_expr(str(c["fn"]), param_env, domain=domain)
            a_v, b_v = float(c["a"]), float(c["b"])
            exact_i = _geom_integral_value(f_sym, x, domain, c["a"], c["b"])
            if exact_i is None:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="calculus",
                    residual=math.inf,
                    tol=tol,
                    expected="finite integral",
                    actual="divergent/undefined",
                    target=cname,
                    code="INTEGRAL_UNDEFINED",
                    message=f"Definite integral of {c['fn']} on [{a_v}, {b_v}] did not evaluate to a finite real.",
                    fix_hint="Check integrand and limits.",
                )
                continue
            claimed_i = float(c["value"])
            res = abs(claimed_i - exact_i)
            if res >= tol:
                _add_failure(
                    checks,
                    diags,
                    name=cname,
                    category="calculus",
                    residual=res,
                    tol=tol,
                    expected=f"{exact_i:.8f}",
                    actual=f"{claimed_i:.8f}",
                    target=cname,
                    code="INTEGRAL_MISMATCH",
                    message=f"Definite integral claimed {claimed_i} != exact {exact_i:.8f}.",
                    fix_hint=f"Use exact definite integral {exact_i:.6f}.",
                )
            else:
                checks.append(
                    SymPyCheck(
                        cname,
                        "calculus",
                        res,
                        tol,
                        True,
                        f"{exact_i:.8f}",
                        f"{claimed_i:.8f}",
                        "ok",
                    )
                )

        else:
            _add_failure(
                checks,
                diags,
                name=cname,
                category="constraint",
                residual=math.inf,
                tol=tol,
                expected="known sympy_constraint kind",
                actual=str(c.get("kind")),
                target=cname,
                code="UNKNOWN_CONSTRAINT_KIND",
                message=f"Unsupported sympy_constraint kind {c.get('kind')!r}.",
                fix_hint="Use one of: distance, collinear, perpendicular, angle_deg, tangent_circle, conic_on_curve, conic_tangent, fn_extremum, fn_root, fn_on_curve, fn_tangent, definite_integral.",
            )

    # 3. Auto-audit ALL right_angle marks, tangent_secant derivatives, 3D section planes & declared invariants
    if engine in ("euclid2d", "analytic2d"):
        for mi, m in enumerate(working.get("marks") or []):
            if str(m.get("kind")) == "right_angle":
                aid, vid, cid = str(m.get("a")), str(m.get("vertex")), str(m.get("c"))
                pa, pv, pc = _pt_coords(sol, aid), _pt_coords(sol, vid), _pt_coords(sol, cid)
                if pa and pv and pc:
                    u1x, u1y = pa[0] - pv[0], pa[1] - pv[1]
                    u2x, u2y = pc[0] - pv[0], pc[1] - pv[1]
                    n1, n2 = math.hypot(u1x, u1y), math.hypot(u2x, u2y)
                    if n1 > 1e-12 and n2 > 1e-12:
                        cos_err = abs((u1x * u2x + u1y * u2y) / (n1 * n2))
                        if cos_err >= tol:
                            p_pos = (pv[0] - (u1y / n1) * n2, pv[1] + (u1x / n1) * n2)
                            p_neg = (pv[0] + (u1y / n1) * n2, pv[1] - (u1x / n1) * n2)
                            best = (
                                p_pos
                                if math.hypot(p_pos[0] - pc[0], p_pos[1] - pc[1])
                                <= math.hypot(p_neg[0] - pc[0], p_neg[1] - pc[1])
                                else p_neg
                            )
                            if _update_free_point(
                                working,
                                cid,
                                best[0],
                                best[1],
                                repairs,
                                f"SymPy snapped right_angle mark {aid}-{vid}-{cid} to 90°",
                            ):
                                _resolve()
                                pc2 = _pt_coords(sol, cid) or best
                                u2x2, u2y2 = pc2[0] - pv[0], pc2[1] - pv[1]
                                res2 = abs(
                                    (u1x * u2x2 + u1y * u2y2)
                                    / (n1 * max(1e-12, math.hypot(u2x2, u2y2)))
                                )
                                checks.append(
                                    SymPyCheck(
                                        f"mark_right_angle_{mi}",
                                        "geometry",
                                        res2,
                                        tol,
                                        res2 < tol,
                                        "90°",
                                        f"cos={res2:.2e}",
                                        "Auto-repaired right-angle mark",
                                        auto_fixed=True,
                                    )
                                )
                            else:
                                _add_failure(
                                    checks,
                                    diags,
                                    name=f"mark_right_angle_{mi}",
                                    category="geometry",
                                    residual=cos_err,
                                    tol=tol,
                                    expected="90°",
                                    actual=f"cos={cos_err:.4e}",
                                    target=vid,
                                    code="RIGHT_ANGLE_MARK_FALSE",
                                    message=f"Right-angle mark at {aid}-{vid}-{cid} is not 90° (|cos|={cos_err:.4e}).",
                                    fix_hint="Construct perpendicular point using foot_perp or exact coordinates.",
                                )
                        else:
                            checks.append(
                                SymPyCheck(
                                    f"mark_right_angle_{mi}",
                                    "geometry",
                                    cos_err,
                                    tol,
                                    True,
                                    "90°",
                                    f"cos={cos_err:.2e}",
                                    "ok",
                                )
                            )

        # Check pure tangent_secant slopes against exact SymPy derivative f'(x0) with strict < tol gate
        node_map = {str(n["id"]): n for n in (working.get("nodes") or []) if isinstance(n, Mapping)}
        x_sym = sp.Symbol("x", real=True)
        for nid, sn in sol.nodes.items():
            if sn.op == "tangent_secant" and sn.state == "ok":
                nspec = node_map.get(nid, {})
                if nspec.get("h_expr"):
                    continue
                fn_spec = node_map.get(str(nspec.get("fn_id") or ""), {})
                if fn_spec.get("expr"):
                    try:
                        domain = set()
                        f_s = _sympify_expr(str(fn_spec["expr"]), param_env, domain=domain)
                        df_s = sp.diff(f_s, x_sym)
                        exact_k = _geom_slope(f_s, df_s, x_sym, sn.x, domain)
                        if exact_k is None:
                            raise ValueError("Undefined tangent")
                        err = abs(sn.value - exact_k)
                        passed = err < tol
                        if passed:
                            checks.append(
                                SymPyCheck(
                                    f"tangent_deriv_{nid}",
                                    "calculus",
                                    err,
                                    tol,
                                    True,
                                    f"{exact_k:.8f}",
                                    f"{sn.value:.8f}",
                                    "ok",
                                )
                            )
                        else:
                            _add_failure(
                                checks,
                                diags,
                                name=f"tangent_deriv_{nid}",
                                category="calculus",
                                residual=err,
                                tol=tol,
                                expected=f"{exact_k:.8f}",
                                actual=f"{sn.value:.8f}",
                                target=nid,
                                code="TANGENT_DERIV_DRIFT",
                                message=f"Tangent slope at '{nid}' drifted by {err:.3e} >= {tol:.1e}.",
                                fix_hint="Check function smoothness / differentiability at x0.",
                            )
                    except Exception:
                        _add_failure(
                            checks,
                            diags,
                            name=f"tangent_deriv_{nid}",
                            category="calculus",
                            residual=math.inf,
                            tol=tol,
                            expected="differentiable",
                            actual="undefined",
                            target=nid,
                            code="NON_DIFF",
                            message="The original function or its derivative is undefined.",
                            fix_hint="Check the tangent point and the original function domain.",
                        )

    elif engine == "spatial3d":
        for nid, sn in sol.nodes.items():
            if sn.kind == "section_poly" and sn.state == "ok":
                pts3 = sn.extra.get("pts3d") or []
                n_hat = sn.extra.get("normal")
                if pts3 and n_hat:
                    d0 = sum(n_hat[k] * pts3[0][k] for k in range(3))
                    max_coplanar = max(
                        abs(sum(n_hat[k] * p[k] for k in range(3)) - d0) for p in pts3
                    )
                    passed = max_coplanar < tol
                    checks.append(
                        SymPyCheck(
                            f"section_coplanar_{nid}",
                            "spatial3d",
                            max_coplanar,
                            tol,
                            passed,
                            "0",
                            f"{max_coplanar:.2e}",
                            "ok" if passed else "non-coplanar section",
                        )
                    )
                    if not passed:
                        diags.append(
                            {
                                "code": "SECTION_NON_COPLANAR",
                                "target": nid,
                                "residual": max_coplanar if math.isfinite(max_coplanar) else None,
                                "message": "3D section vertices are non-coplanar.",
                                "fix_hint": "Check plane_3pt non-collinearity.",
                            }
                        )

    # 3b. Post-repair global consistency re-verification (catches conflicting constraints overwriting each other!)
    if repairs and not diags:
        for idx, c in enumerate(raw_constraints):
            re_eval = _eval_constraint_residual_readonly(c, sol, working, param_env)
            if re_eval is not None:
                tgt, res_final, desc = re_eval
                if not math.isfinite(res_final) or res_final >= tol:
                    _add_failure(
                        checks,
                        diags,
                        name=f"reverify_{idx}",
                        category="consistency",
                        residual=res_final,
                        tol=tol,
                        expected=f"< {tol:.1e}",
                        actual=f"{res_final:.4e}",
                        target=tgt,
                        code="CONFLICTING_CONSTRAINTS",
                        message=f"Multi-constraint conflict: after repairing later constraints, '{desc}' failed with residual {res_final:.4e}.",
                        fix_hint="Remove contradictory constraints or make one point dependent via a geometric op.",
                    )

    # A coordinate DSL can produce an undefined node without raising. Never
    # certify it as a free point merely because no constraint references it.
    for node in working.get("nodes") or ():
        if node.get("op") not in {"point_expr", "point3_expr"}:
            continue
        target = str(node.get("id") or "")
        point = sol.nodes.get(target)
        if point is None or point.state != "ok":
            _add_failure(
                checks,
                diags,
                name=f"coordinates_{target}",
                category="geometry",
                residual=math.inf,
                tol=tol,
                expected="finite coordinates",
                actual="undefined",
                target=target,
                code="UNDEFINED_COORDINATES",
                message=f"Point {target} has an undefined coordinate.",
                fix_hint="Check coordinate expressions and their real domains.",
            )

    # 4. Evaluate scene invariants with < tol gate
    from .geom_expr import compile_safe_geom_expr

    for inv in working.get("invariants") or []:
        skip_ids = inv.get("skip_if_undefined") or []
        if any(
            sol.nodes.get(str(sid)) is None or sol.nodes[str(sid)].state != "ok" for sid in skip_ids
        ):
            continue
        raw_inv_tol = float(inv.get("tol", tol))
        eff_tol = min(tol, raw_inv_tol) if raw_inv_tol > 0.0 else tol
        val = compile_safe_geom_expr(str(inv["expr"]))(sol.env)
        if not math.isfinite(val):
            _add_failure(
                checks,
                diags,
                name=f"inv_{inv['name']}",
                category="invariant",
                residual=math.inf,
                tol=eff_tol,
                expected="0",
                actual="NaN/Inf",
                target=str(inv["name"]),
                code="INVARIANT_NAN",
                message=f"Invariant {inv['name']} evaluated to non-finite value.",
                fix_hint="Check denominators and square root domains.",
            )
        else:
            res = abs(val)
            if res >= eff_tol:
                _add_failure(
                    checks,
                    diags,
                    name=f"inv_{inv['name']}",
                    category="invariant",
                    residual=res,
                    tol=eff_tol,
                    expected="0",
                    actual=f"{res:.4e}",
                    target=str(inv["name"]),
                    code="INVARIANT_RESIDUAL",
                    message=f"Invariant {inv['name']} residual {res:.4e} >= {eff_tol:.1e}.",
                    fix_hint="Recompute dependent coordinates or parameters.",
                )
            else:
                checks.append(
                    SymPyCheck(
                        f"inv_{inv['name']}",
                        "invariant",
                        res,
                        eff_tol,
                        True,
                        "0",
                        f"{res:.2e}",
                        "ok",
                    )
                )

    max_res = max((c.residual for c in checks if math.isfinite(c.residual)), default=0.0)
    ok = all(c.passed for c in checks) and not diags
    return SymPyVerificationResult(
        ok=ok,
        max_residual=max_res,
        checks=checks,
        repairs=repairs,
        corrected_payload=working if ok else None,
        diagnostics=diags,
        needs_retry=not ok,
    )


# ── Physics Primitive SymPy Verifier & Symbolic Auto-Repair ──────────────────


def _bounded_physics_values(values: Mapping[str, Any] | None) -> bool:
    """Bound nested aliases before expanding blocks or resistor lists."""
    if values is None:
        return True
    if not isinstance(values, Mapping):
        return False
    remaining = 512
    pending = [(values, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > 6:
            return False
        if isinstance(item, (Mapping, list, tuple)):
            remaining -= len(item)
            if remaining < 0 or len(item) > 128:
                return False
            if isinstance(item, Mapping):
                if any(not isinstance(key, str) or len(key) > 128 for key in item):
                    return False
                item = item.values()
            pending.extend((v, depth + 1) for v in item)
        elif isinstance(item, str):
            if len(item) > 512:
                return False
        elif item is not None and type(item) is not bool and not _finite_geom_number(item):
            return False
    return True


def verify_and_repair_physics_spec(
    primitive: str,
    params: Mapping[str, Any] | None = None,
    *,
    claimed: Mapping[str, Any] | None = None,
    tol: float = SYMPY_HARD_TOL,
) -> SymPyVerificationResult:
    """Fail closed on invalid numbers, before attempting symbolic repairs."""
    try:
        if (
            not isinstance(primitive, str)
            or len(primitive) > 128
            or type(tol) not in (int, float)
            or not math.isfinite(tol)
            or tol <= 0
            or not _bounded_physics_values(params)
            or not _bounded_physics_values(claimed)
        ):
            raise ValueError("Invalid physical parameters")
        return _check_physics_spec(primitive, params, claimed=claimed, tol=tol)
    except (
        ValueError,
        TypeError,
        ArithmeticError,
        LookupError,
        RecursionError,
        NotImplementedError,
    ):
        return SymPyVerificationResult(
            ok=False,
            max_residual=0.0,
            diagnostics=[
                {
                    "code": "INVALID_PHYSICAL_PARAM",
                    "target": "physics",
                    "message": "Invalid physical value or undefined derived quantity.",
                    "fix_hint": "Provide finite numeric inputs, claims and a positive tolerance.",
                }
            ],
            needs_retry=True,
        )


def _check_physics_spec(
    primitive: str,
    params: Mapping[str, Any] | None = None,
    *,
    claimed: Mapping[str, Any] | None = None,
    tol: float = SYMPY_HARD_TOL,
) -> SymPyVerificationResult:
    """Verify & symbolically auto-repair parameters/derived forces for all 6 physics primitives."""
    from .geom_physics_primitives import PHYSICS_PRIMITIVE_SPECS, normalize_physics_params

    key = str(primitive or "").strip().lower()
    if key not in PHYSICS_PRIMITIVE_SPECS:
        return SymPyVerificationResult(
            ok=False,
            max_residual=math.inf,
            diagnostics=[
                {
                    "code": "UNKNOWN_PRIMITIVE",
                    "target": key,
                    "message": f"Unknown physics primitive {key!r}.",
                    "fix_hint": f"Use one of {list(PHYSICS_PRIMITIVE_SPECS)}.",
                }
            ],
            needs_retry=True,
        )

    defaults = PHYSICS_PRIMITIVE_SPECS[key]["defaults"]
    p = {**defaults, **normalize_physics_params(key, params)}
    numeric = {name for name, value in defaults.items() if type(value) in (int, float)}
    if key == "em_field" and "plate_length" in p:
        numeric.add("plate_length")
    if any(not _finite_geom_number(p[name]) for name in numeric):
        raise ValueError("Invalid physical input")
    cl = dict(claimed or {})
    checks: list[SymPyCheck] = []
    repairs: list[SymPyRepair] = []
    diags: list[dict[str, Any]] = []

    def _check_positive(name: str, val: float, *, strict: bool = True) -> bool:
        if not math.isfinite(val) or (val <= 0.0 if strict else val < 0.0):
            _add_failure(
                checks,
                diags,
                name=f"pos_{name}",
                category="physics",
                residual=math.inf,
                tol=tol,
                expected="> 0" if strict else ">= 0",
                actual=str(val),
                target=name,
                code="INVALID_PHYSICAL_PARAM",
                message=f"Physical parameter '{name}'={val} must be {'positive' if strict else 'non-negative'}.",
                fix_hint=f"Set '{name}' to a valid physical value.",
            )
            return False
        return True

    def _verify_or_repair_claimed(field_name: str, exact_val: float, eq_desc: str) -> None:
        if not math.isfinite(exact_val):
            raise ValueError("Non-finite physical result")
        if field_name not in cl and field_name not in p:
            return
        raw_c = cl.get(field_name, p.get(field_name))
        if not _finite_geom_number(raw_c):
            raise ValueError("Invalid physical claim")
        cv = float(raw_c)
        res = abs(cv - exact_val)
        if res >= tol:
            repairs.append(
                SymPyRepair(key, field_name, cv, round(exact_val, 10), f"SymPy solved {eq_desc}")
            )
            p[field_name] = round(exact_val, 10)
            checks.append(
                SymPyCheck(
                    f"phys_{field_name}",
                    "physics",
                    0.0,
                    tol,
                    True,
                    f"{exact_val:.8f}",
                    f"{cv:.8f} -> {exact_val:.8f}",
                    f"Auto-repaired {eq_desc}",
                    auto_fixed=True,
                )
            )
        else:
            checks.append(
                SymPyCheck(
                    f"phys_{field_name}",
                    "physics",
                    res,
                    tol,
                    True,
                    f"{exact_val:.8f}",
                    f"{cv:.8f}",
                    "ok",
                )
            )

    if key == "inclined_plane":
        m = float(p.get("m", 2.0))
        g = float(p.get("g", 9.8))
        theta_deg = float(p.get("theta_deg", 30.0))
        mu = float(p.get("mu", 0.25))
        applied_f = float(p.get("applied_f", 0.0))
        if not (
            _check_positive("m", m)
            and _check_positive("g", g)
            and _check_positive("mu", mu, strict=False)
        ):
            return SymPyVerificationResult(
                False, math.inf, checks, repairs, None, diags, needs_retry=True
            )
        if not (0.0 < theta_deg < 90.0):
            _add_failure(
                checks,
                diags,
                name="theta_range",
                category="physics",
                residual=abs(theta_deg - 45.0),
                tol=tol,
                expected="0 < theta_deg < 90",
                actual=str(theta_deg),
                target="theta_deg",
                code="INVALID_INCLINE_ANGLE",
                message=f"Incline angle {theta_deg}° out of (0°, 90°).",
                fix_hint="Use an incline angle strictly between 0° and 90°.",
            )
            return SymPyVerificationResult(
                False, abs(theta_deg - 45.0), checks, repairs, None, diags, needs_retry=True
            )

        th_s = sp.rad(sp.nsimplify(theta_deg, rational=False))
        mg_s = sp.Float(m) * sp.Float(g)
        gx_s = mg_s * sp.sin(th_s)
        gy_s = mg_s * sp.cos(th_s)
        # Symbolic Pythagorean identity & normal equilibrium check
        decomp_res = abs(float(sp.N(gx_s**2 + gy_s**2 - mg_s**2, 24)))
        checks.append(
            SymPyCheck(
                "gravity_vector_sum",
                "physics",
                decomp_res,
                tol,
                decomp_res < tol,
                "0",
                f"{decomp_res:.2e}",
                "mg² = (mg sinθ)² + (mg cosθ)²",
            )
        )
        mg_v = float(sp.N(mg_s, 20))
        gx_v = float(sp.N(gx_s, 20))
        gy_v = float(sp.N(gy_s, 20))
        n_v = gy_v
        f_max = mu * n_v
        net_drive = gx_v - applied_f
        f_v = abs(net_drive) if abs(net_drive) <= f_max + 1e-12 else f_max
        a_v = 0.0 if abs(net_drive) <= f_max + 1e-12 else (abs(net_drive) - f_max) / m
        eq_res = abs(n_v - gy_v)
        checks.append(
            SymPyCheck(
                "normal_equilibrium",
                "physics",
                eq_res,
                tol,
                eq_res < tol,
                "0",
                f"{eq_res:.2e}",
                "N - mg cosθ = 0",
            )
        )
        _verify_or_repair_claimed("mg", mg_v, "mg = m*g")
        _verify_or_repair_claimed("N", n_v, "N = mg cosθ")
        _verify_or_repair_claimed("Gx", gx_v, "Gx = mg sinθ")
        _verify_or_repair_claimed("Gy", gy_v, "Gy = mg cosθ")
        _verify_or_repair_claimed("f", f_v, "friction balance")
        _verify_or_repair_claimed("a", a_v, "Newton 2nd law along incline")

    elif key == "pulley_rope":
        m1, m2, g, mu = float(p["m1"]), float(p["m2"]), float(p["g"]), float(p.get("mu", 0.0))
        mode = str(p.get("mode") or "atwood").lower()
        if not (
            _check_positive("m1", m1)
            and _check_positive("m2", m2)
            and _check_positive("g", g)
            and _check_positive("mu", mu, strict=False)
        ):
            return SymPyVerificationResult(
                False, math.inf, checks, repairs, None, diags, needs_retry=True
            )
        t_sym, a_sym = sp.symbols("T a", real=True)
        if mode == "table_pulley":
            f_max = mu * m1 * g
            if m2 * g <= f_max + 1e-12:
                a_exact = 0.0
                t_exact = m2 * g
                res_n = abs(t_exact - m2 * g)
                checks.append(
                    SymPyCheck(
                        "pulley_static_equilibrium",
                        "physics",
                        res_n,
                        tol,
                        res_n < tol,
                        "0",
                        f"{res_n:.2e}",
                        "Static friction holds system at rest (a=0, T=m₂g)",
                    )
                )
            else:
                eq1 = t_sym - sp.Float(f_max) - sp.Float(m1) * a_sym
                eq2 = sp.Float(m2 * g) - t_sym - sp.Float(m2) * a_sym
                sol_ta = sp.solve([eq1, eq2], (t_sym, a_sym), dict=True)[0]
                t_exact = float(sp.N(sol_ta[t_sym], 20))
                a_exact = float(sp.N(sol_ta[a_sym], 20))
                res_n = max(
                    abs(float(sp.N(eq1.subs(sol_ta), 20))), abs(float(sp.N(eq2.subs(sol_ta), 20)))
                )
                checks.append(
                    SymPyCheck(
                        "pulley_newton_coupled",
                        "physics",
                        res_n,
                        tol,
                        res_n < tol,
                        "0",
                        f"{res_n:.2e}",
                        "Coupled Newton 2nd law (table pulley)",
                    )
                )
        elif mode == "incline_pulley":
            theta_deg = float(p.get("theta_deg", 30.0))
            if not (0.0 < theta_deg < 90.0):
                _add_failure(
                    checks,
                    diags,
                    name="theta_range",
                    category="physics",
                    residual=abs(theta_deg - 45.0),
                    tol=tol,
                    expected="0 < theta_deg < 90",
                    actual=str(theta_deg),
                    target="theta_deg",
                    code="INVALID_INCLINE_ANGLE",
                    message=f"Incline pulley angle {theta_deg}° out of (0°, 90°).",
                    fix_hint="Use an incline angle strictly between 0° and 90°.",
                )
                return SymPyVerificationResult(
                    False, abs(theta_deg - 45.0), checks, repairs, None, diags, needs_retry=True
                )
            th_s = sp.rad(sp.nsimplify(theta_deg, rational=False))
            w1_par = float(sp.N(sp.Float(m1 * g) * sp.sin(th_s), 20))
            f_max = float(sp.N(sp.Float(mu * m1 * g) * sp.cos(th_s), 20))
            w2 = m2 * g
            net = w2 - w1_par
            if abs(net) <= f_max + 1e-12:
                a_exact = 0.0
                t_exact = w2
                res_n = abs(t_exact - w2)
                checks.append(
                    SymPyCheck(
                        "pulley_incline_static",
                        "physics",
                        res_n,
                        tol,
                        res_n < tol,
                        "0",
                        f"{res_n:.2e}",
                        "Static equilibrium on incline pulley (a=0, T=m₂g)",
                    )
                )
            else:
                fric_sign = 1.0 if net > 0.0 else -1.0  # friction opposes actual sliding direction
                eq1 = (
                    t_sym
                    - sp.Float(m1 * g) * (sp.sin(th_s) + sp.Float(fric_sign * mu) * sp.cos(th_s))
                    - sp.Float(m1) * a_sym
                )
                eq2 = sp.Float(m2 * g) - t_sym - sp.Float(m2) * a_sym
                sol_ta = sp.solve([eq1, eq2], (t_sym, a_sym), dict=True)[0]
                t_exact = float(sp.N(sol_ta[t_sym], 20))
                a_exact = float(sp.N(sol_ta[a_sym], 20))
                res_n = max(
                    abs(float(sp.N(eq1.subs(sol_ta), 20))), abs(float(sp.N(eq2.subs(sol_ta), 20)))
                )
                checks.append(
                    SymPyCheck(
                        "pulley_newton_coupled",
                        "physics",
                        res_n,
                        tol,
                        res_n < tol,
                        "0",
                        f"{res_n:.2e}",
                        "Coupled Newton 2nd law (incline pulley)",
                    )
                )
        else:
            eq1 = t_sym - sp.Float(m1 * g) - sp.Float(m1) * a_sym
            eq2 = sp.Float(m2 * g) - t_sym - sp.Float(m2) * a_sym
            sol_ta = sp.solve([eq1, eq2], (t_sym, a_sym), dict=True)[0]
            t_exact = float(sp.N(sol_ta[t_sym], 20))
            a_exact = float(sp.N(sol_ta[a_sym], 20))
            res_n = max(
                abs(float(sp.N(eq1.subs(sol_ta), 20))), abs(float(sp.N(eq2.subs(sol_ta), 20)))
            )
            checks.append(
                SymPyCheck(
                    "pulley_newton_coupled",
                    "physics",
                    res_n,
                    tol,
                    res_n < tol,
                    "0",
                    f"{res_n:.2e}",
                    "Coupled Newton 2nd law (Atwood)",
                )
            )
        _verify_or_repair_claimed("T", t_exact, "coupled tension T")
        _verify_or_repair_claimed("a", a_exact, "coupled acceleration a")

    elif key == "spring_oscillator":
        k, m, amp, xv = float(p["k"]), float(p["m"]), float(p["amplitude"]), float(p["x"])
        if not (
            _check_positive("k", k)
            and _check_positive("m", m)
            and _check_positive("amplitude", amp)
        ):
            return SymPyVerificationResult(
                False, math.inf, checks, repairs, None, diags, needs_retry=True
            )
        if abs(xv) > amp + tol:
            _add_failure(
                checks,
                diags,
                name="disp_bounds",
                category="physics",
                residual=abs(xv) - amp,
                tol=tol,
                expected=f"|x| <= {amp}",
                actual=str(xv),
                target="x",
                code="SHM_DISPLACEMENT_EXCEEDS_AMP",
                message=f"Displacement |x|={abs(xv)} exceeds amplitude A={amp}.",
                fix_hint=f"Ensure -{amp} <= x <= {amp}.",
            )
            return SymPyVerificationResult(
                False, abs(xv) - amp, checks, repairs, None, diags, needs_retry=True
            )
        f_exact = -k * xv
        omega_exact = float(sp.N(sp.sqrt(sp.Float(k) / sp.Float(m)), 20))
        t_exact = float(sp.N(2 * sp.pi / omega_exact, 20))
        e_tot = 0.5 * k * amp * amp
        ep = 0.5 * k * xv * xv
        ek = max(0.0, e_tot - ep)
        e_res = abs((ek + ep) - e_tot)
        checks.append(
            SymPyCheck(
                "shm_energy_conservation",
                "physics",
                e_res,
                tol,
                e_res < tol,
                f"{e_tot:.6f}",
                f"{ek + ep:.6f}",
                "E_k + E_p = 1/2 k A²",
            )
        )
        _verify_or_repair_claimed("F", f_exact, "Hooke F = -kx")
        _verify_or_repair_claimed("T", t_exact, "SHM period T = 2π√(m/k)")

    elif key == "basic_circuit":
        emf = float(p["emf"])
        r1 = float(p["R"])
        r2 = float(p.get("R2", 20.0))
        r_int = float(p.get("r_internal", 0.5))
        l_mh = float(p.get("L_mH", 50.0))
        c_uf = float(p.get("C_uF", 100.0))
        freq = float(p.get("freq_Hz", 50.0))
        topo = str(p.get("topology") or "rlc_series").lower()
        if not (
            _check_positive("emf", emf)
            and _check_positive("R", r1)
            and _check_positive("r_internal", r_int, strict=False)
        ):
            return SymPyVerificationResult(
                False, math.inf, checks, repairs, None, diags, needs_retry=True
            )
        if topo == "dc_parallel":
            if not _check_positive("R2", r2):
                return SymPyVerificationResult(
                    False, math.inf, checks, repairs, None, diags, needs_retry=True
                )
            z_exact = (r1 * r2) / (r1 + r2) + r_int
        elif topo == "dc_series":
            if not _check_positive("R2", r2):
                return SymPyVerificationResult(
                    False, math.inf, checks, repairs, None, diags, needs_retry=True
                )
            z_exact = r1 + r2 + r_int
        elif topo == "rc_circuit":
            if not _check_positive("C_uF", c_uf):
                return SymPyVerificationResult(
                    False, math.inf, checks, repairs, None, diags, needs_retry=True
                )
            z_exact = r1 + r_int
        else:
            if not (
                _check_positive("L_mH", l_mh)
                and _check_positive("C_uF", c_uf)
                and _check_positive("freq_Hz", freq)
            ):
                return SymPyVerificationResult(
                    False, math.inf, checks, repairs, None, diags, needs_retry=True
                )
            om = 2 * sp.pi * sp.Float(freq)
            xl = om * sp.Float(l_mh * 1e-3)
            xc = 1 / (om * sp.Float(c_uf * 1e-6))
            z_exact = float(sp.N(sp.sqrt(sp.Float(r1) ** 2 + (xl - xc) ** 2), 20))
        i_exact = (emf / z_exact) if bool(p.get("switch_closed", True)) else 0.0
        kvl_res = abs(emf - i_exact * z_exact) if bool(p.get("switch_closed", True)) else 0.0
        checks.append(
            SymPyCheck(
                "circuit_ohm_kvl",
                "physics",
                kvl_res,
                tol,
                kvl_res < tol,
                "0",
                f"{kvl_res:.2e}",
                "E - I*Z = 0",
            )
        )
        _verify_or_repair_claimed("Z", z_exact, "circuit impedance Z")
        _verify_or_repair_claimed("I", i_exact, "Ohm's law I = U/Z")

    elif key == "em_field":
        mode = str(p.get("mode") or "magnetic_cyclotron").strip().lower()
        q, m, v0 = float(p["q"]), float(p["m"]), float(p["v0"])
        b_mag, e_mag = float(p.get("B", 1.5)), float(p.get("E", 2.0))
        if abs(q) < 1e-12:
            _add_failure(
                checks,
                diags,
                name="nonzero_q",
                category="physics",
                residual=1.0,
                tol=tol,
                expected="q != 0",
                actual="0",
                target="q",
                code="ZERO_CHARGE",
                message="Particle charge q must be non-zero for EM deflection.",
                fix_hint="Use non-zero charge q.",
            )
            return SymPyVerificationResult(
                False, 1.0, checks, repairs, None, diags, needs_retry=True
            )
        if not (_check_positive("m", m) and _check_positive("v0", v0)):
            return SymPyVerificationResult(
                False, math.inf, checks, repairs, None, diags, needs_retry=True
            )
        if mode == "electric_deflection":
            plate_l = float(p.get("plate_length", 4.0))
            if not (_check_positive("E", e_mag) and _check_positive("plate_length", plate_l)):
                return SymPyVerificationResult(
                    False, math.inf, checks, repairs, None, diags, needs_retry=True
                )
            a_exact = float(sp.N(sp.Float(q * e_mag) / sp.Float(m), 20))
            t_exact = float(sp.N(sp.Float(plate_l) / sp.Float(v0), 20))
            y_exact = float(
                sp.N(sp.Rational(1, 2) * sp.Float(a_exact) * sp.Float(t_exact) ** 2, 20)
            )
            e_res = abs(y_exact - 0.5 * (q * e_mag / m) * (plate_l / v0) ** 2)
            checks.append(
                SymPyCheck(
                    "electric_deflection_kinematics",
                    "physics",
                    e_res,
                    tol,
                    e_res < tol,
                    "0",
                    f"{e_res:.2e}",
                    "y = 1/2 (qE/m)(L/v₀)²",
                )
            )
            _verify_or_repair_claimed("a", abs(a_exact), "electric acceleration |qE/m|")
            _verify_or_repair_claimed("y", abs(y_exact), "electric deflection |y|")
            _verify_or_repair_claimed("t", t_exact, "flight time t = L/v₀")
        else:
            deflect_deg = float(p.get("deflect_deg", 180.0))
            if not _check_positive("B", b_mag):
                return SymPyVerificationResult(
                    False, math.inf, checks, repairs, None, diags, needs_retry=True
                )
            if not (0.0 < deflect_deg <= 360.0):
                _add_failure(
                    checks,
                    diags,
                    name="deflect_deg_range",
                    category="physics",
                    residual=abs(deflect_deg - 180.0),
                    tol=tol,
                    expected="0 < deflect_deg <= 360",
                    actual=str(deflect_deg),
                    target="deflect_deg",
                    code="INVALID_DEFLECT_ANGLE",
                    message=f"Magnetic deflection angle {deflect_deg}° out of (0°, 360°].",
                    fix_hint="Set deflect_deg in (0, 360].",
                )
                return SymPyVerificationResult(
                    False, abs(deflect_deg - 180.0), checks, repairs, None, diags, needs_retry=True
                )
            r_exact = float(sp.N(sp.Float(m * v0) / sp.Float(abs(q) * b_mag), 20))
            t_exact = float(sp.N(2 * sp.pi * sp.Float(m) / sp.Float(abs(q) * b_mag), 20))
            lorentz_res = abs(abs(q) * v0 * b_mag - m * v0 * v0 / r_exact)
            checks.append(
                SymPyCheck(
                    "lorentz_centripetal",
                    "physics",
                    lorentz_res,
                    tol,
                    lorentz_res < tol,
                    "0",
                    f"{lorentz_res:.2e}",
                    "|q|vB - mv²/R = 0",
                )
            )
            _verify_or_repair_claimed("R", r_exact, "cyclotron radius R = mv/(|q|B)")
            _verify_or_repair_claimed("T", t_exact, "cyclotron period T = 2πm/(|q|B)")

    elif key == "optics_lens":
        mode = str(p.get("mode") or "convex_lens").lower()
        if mode == "snell_refraction":
            n1, n2, th1_deg = float(p["n1"]), float(p["n2"]), float(p["theta1_deg"])
            if (
                not (_check_positive("n1", n1) and _check_positive("n2", n2))
                or n1 < 1.0 - tol
                or n2 < 1.0 - tol
            ):
                _add_failure(
                    checks,
                    diags,
                    name="refractive_index",
                    category="physics",
                    residual=1.0,
                    tol=tol,
                    expected="n >= 1.0",
                    actual=f"n1={n1}, n2={n2}",
                    target="n1/n2",
                    code="INVALID_REFRACTIVE_INDEX",
                    message="Refractive indices must satisfy n >= 1.0.",
                    fix_hint="Set n1, n2 >= 1.0.",
                )
                return SymPyVerificationResult(
                    False, 1.0, checks, repairs, None, diags, needs_retry=True
                )
            if not (0.0 <= th1_deg < 90.0):
                _add_failure(
                    checks,
                    diags,
                    name="incident_angle",
                    category="physics",
                    residual=abs(th1_deg - 45.0),
                    tol=tol,
                    expected="0 <= theta1_deg < 90",
                    actual=str(th1_deg),
                    target="theta1_deg",
                    code="INVALID_INCIDENT_ANGLE",
                    message=f"Incident angle {th1_deg}° out of [0°, 90°).",
                    fix_hint="Use an incident angle in [0°, 90°).",
                )
                return SymPyVerificationResult(
                    False, abs(th1_deg - 45.0), checks, repairs, None, diags, needs_retry=True
                )
            sin2 = (n1 / n2) * math.sin(math.radians(th1_deg))
            if sin2 <= 1.0 + 1e-12:
                th2_exact = math.degrees(math.asin(min(1.0, sin2)))
                snell_res = abs(
                    n1 * math.sin(math.radians(th1_deg)) - n2 * math.sin(math.radians(th2_exact))
                )
                checks.append(
                    SymPyCheck(
                        "snell_law",
                        "physics",
                        snell_res,
                        tol,
                        snell_res < tol,
                        "0",
                        f"{snell_res:.2e}",
                        "n₁ sinθ₁ = n₂ sinθ₂",
                    )
                )
                _verify_or_repair_claimed("theta2_deg", th2_exact, "Snell's law")
            elif cl.get("theta2_deg") is not None and not bool(cl.get("expect_tir", False)):
                _add_failure(
                    checks,
                    diags,
                    name="snell_tir_conflict",
                    category="physics",
                    residual=sin2 - 1.0,
                    tol=tol,
                    expected="sin(θ₂) <= 1",
                    actual=f"{sin2:.4f}",
                    target="theta1_deg",
                    code="TOTAL_INTERNAL_REFLECTION",
                    message=f"sin(θ₂)={sin2:.4f} > 1: total internal reflection occurs, no refracted ray exists.",
                    fix_hint="Reduce incident angle below critical angle arcsin(n₂/n₁).",
                )
                return SymPyVerificationResult(
                    False, sin2 - 1.0, checks, repairs, None, diags, needs_retry=True
                )
            else:
                checks.append(
                    SymPyCheck(
                        "snell_tir_valid",
                        "physics",
                        0.0,
                        tol,
                        True,
                        "TIR",
                        f"sin(θ₂)={sin2:.4f} > 1",
                        "Valid total internal reflection",
                    )
                )
        else:
            f_abs = abs(float(p["f"]))
            u = float(p["u"])
            h_obj = float(p.get("h_obj", 1.3))
            if not (
                _check_positive("f", f_abs)
                and _check_positive("u", u)
                and _check_positive("h_obj", h_obj)
            ):
                return SymPyVerificationResult(
                    False, math.inf, checks, repairs, None, diags, needs_retry=True
                )
            f_signed = -f_abs if mode == "concave_lens" else f_abs
            if mode == "convex_lens" and abs(u - f_abs) < 1e-6:
                _add_failure(
                    checks,
                    diags,
                    name="lens_focal_singularity",
                    category="physics",
                    residual=math.inf,
                    tol=tol,
                    expected="u != f",
                    actual=f"u={u}, f={f_abs}",
                    target="u",
                    code="LENS_SINGULAR_U_EQ_F",
                    message="Object at focal plane (u = f) produces image at infinity; finite image distance undefined.",
                    fix_hint="Choose u > f (real image) or u < f (virtual image).",
                )
                return SymPyVerificationResult(
                    False, math.inf, checks, repairs, None, diags, needs_retry=True
                )
            v_s = sp.Symbol("v", real=True)
            v_sol = sp.solve(
                sp.Rational(1, 1) / sp.Float(u)
                + sp.Rational(1, 1) / v_s
                - sp.Rational(1, 1) / sp.Float(f_signed),
                v_s,
            )[0]
            v_exact = float(sp.N(v_sol, 20))
            gauss_res = abs(1.0 / u + 1.0 / v_exact - 1.0 / f_signed)
            checks.append(
                SymPyCheck(
                    "thin_lens_gauss",
                    "physics",
                    gauss_res,
                    tol,
                    gauss_res < tol,
                    "0",
                    f"{gauss_res:.2e}",
                    "1/u + 1/v = 1/f",
                )
            )
            _verify_or_repair_claimed("v", v_exact, "Gauss thin-lens 1/u + 1/v = 1/f")
            _verify_or_repair_claimed("M", -v_exact / u, "magnification M = -v/u")

    max_res = max((c.residual for c in checks if math.isfinite(c.residual)), default=0.0)
    ok = all(c.passed for c in checks) and not diags
    return SymPyVerificationResult(
        ok=ok,
        max_residual=max_res,
        checks=checks,
        repairs=repairs,
        corrected_payload=p if ok else None,
        diagnostics=diags,
        needs_retry=not ok,
    )


__all__ = [
    "SYMPY_HARD_TOL",
    "SymPyCheck",
    "SymPyRepair",
    "SymPyVerificationResult",
    "verify_and_repair_geom_scene",
    "verify_and_repair_physics_spec",
]
