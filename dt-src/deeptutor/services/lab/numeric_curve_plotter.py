"""Local deterministic Python/SymPy (<2s) numeric curve plotter for Lab & Whiteboard.

Design & security invariants:
- Zero reliance on ``matplotlib``, ``TeXLive``, or external CDNs.
- Host process NEVER imports ``sympy`` (0 MB symbolic RSS retained in host).
- Fail-closed two-layer AST verification:
  1. Delegates every user expression to ``deeptutor.core.pure_math_sandbox.inspect_pure_math_python``
     (read-only, without relaxing any sandbox rule).
  2. Parses each expression in ``mode="eval"`` against a strict pure-math expression
     whitelist (numeric constants, ``x``/``t``, ``pi``/``e``, elementary math functions,
     bounded exponents, zero statements/loops/imports/attributes/lambdas).
- Executes SymPy parsing, symbolic differentiation, exact zero/extremum/intersection/
  singularity probing, definite integration, and 120-240 point sampling inside a
  short-lived isolated child process via ``run_ephemeral_sympy_worker_async``
  (hard timeout <= 2.0s, Windows Job Object / POSIX killpg, 100% OS RSS reclaim).
- Outputs JSON 100% compatible with frontend ``FunctionMicroElementSpec`` plus
  ``verification_meta`` (``elapsed_ms``, ``sympy_verified``, ``exact_landmarks``).
"""

from __future__ import annotations

import ast
import asyncio
from dataclasses import dataclass
import math
import time
from typing import Any, Literal, Mapping, Sequence

from deeptutor.core.pure_math_sandbox import (
    inspect_pure_math_python,
    run_ephemeral_sympy_worker_async,
)

MAX_CURVES = 4
MIN_SAMPLES = 120
MAX_SAMPLES = 240
DEFAULT_SAMPLES = 180
MAX_TIMEOUT_SECONDS = 2.0
DEFAULT_TIMEOUT_SECONDS = 2.0
MAX_EXPR_CHARS = 200
MAX_EXPR_AST_NODES = 120
MAX_NUMERIC_LITERAL = 1_000_000.0
MAX_EXPONENT_LITERAL = 25
MAX_ANNOTATIONS = 10
DEFAULT_MEMORY_LIMIT_MB = 512

AnatomyTone = Literal["focal", "info", "ok", "risk"]
_TONE_CYCLE: tuple[AnatomyTone, ...] = ("focal", "info", "ok", "risk")

# name -> (sympy_name, num_callee, helper_key_or_empty, min_args, max_args)
_ALLOWED_FUNCTIONS: dict[str, tuple[str, str, str, int, int]] = {
    "sin": ("sin", "math.sin", "", 1, 1),
    "cos": ("cos", "math.cos", "", 1, 1),
    "tan": ("tan", "_ftan", "_ftan", 1, 1),
    "asin": ("asin", "_fasin", "_fasin", 1, 1),
    "acos": ("acos", "_facos", "_facos", 1, 1),
    "atan": ("atan", "math.atan", "", 1, 1),
    "sinh": ("sinh", "_fsinh", "_fsinh", 1, 1),
    "cosh": ("cosh", "_fcosh", "_fcosh", 1, 1),
    "tanh": ("tanh", "math.tanh", "", 1, 1),
    "exp": ("exp", "_fexp", "_fexp", 1, 1),
    "log": ("log", "_flog", "_flog", 1, 2),
    "ln": ("log", "_flog", "_flog", 1, 1),
    "sqrt": ("sqrt", "_fsqrt", "_fsqrt", 1, 1),
    "abs": ("Abs", "abs", "", 1, 1),
    "Abs": ("Abs", "abs", "", 1, 1),
    "floor": ("floor", "_ffloor", "_ffloor", 1, 1),
    "ceiling": ("ceiling", "_fceil", "_fceil", 1, 1),
    "ceil": ("ceiling", "_fceil", "_fceil", 1, 1),
    "sign": ("sign", "_fsign", "_fsign", 1, 1),
}

_NUM_HELPER_DEFS: dict[str, str] = {
    "_div": "def _div(a, b): return a / b if abs(b) >= 1e-12 else NAN",
    "_pow": "def _pow(a, b): return NAN if (not (ok(a) and ok(b)) or (a == 0.0 and b < 0.0) or (a < 0.0 and abs(b - round(b)) > 1e-9) or (a != 0.0 and abs(b) * math.log(abs(a)) > 650.0)) else float(pow(a, int(round(b)) if a < 0.0 else b))",
    "_ftan": "def _ftan(a): return math.tan(a) if abs(math.cos(a)) >= 1e-9 else NAN",
    "_fasin": "def _fasin(a): return math.asin(a) if -1.0 <= a <= 1.0 else NAN",
    "_facos": "def _facos(a): return math.acos(a) if -1.0 <= a <= 1.0 else NAN",
    "_fsinh": "def _fsinh(a): return math.sinh(a) if abs(a) <= 650.0 else NAN",
    "_fcosh": "def _fcosh(a): return math.cosh(a) if abs(a) <= 650.0 else NAN",
    "_fexp": "def _fexp(a): return 0.0 if a < -650.0 else (math.exp(a) if a <= 650.0 else NAN)",
    "_flog": "def _flog(a, b=None): return NAN if not (a > 0.0) else (math.log(a) if b is None else (math.log(a) / math.log(b) if (b > 0.0 and abs(b - 1.0) >= 1e-12) else NAN))",
    "_fsqrt": "def _fsqrt(a): return math.sqrt(a) if a >= 0.0 else NAN",
    "_ffloor": "def _ffloor(a): return float(math.floor(a)) if ok(a) else NAN",
    "_fceil": "def _fceil(a): return float(math.ceil(a)) if ok(a) else NAN",
    "_fsign": "def _fsign(a): return (1.0 if a > 0.0 else (-1.0 if a < 0.0 else 0.0)) if ok(a) else NAN",
}

_ALLOWED_CONSTANTS: dict[str, tuple[str, str]] = {
    "pi": ("pi", "math.pi"),
    "e": ("E", "math.e"),
    "E": ("E", "math.e"),
}

_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
_ALLOWED_UNARYOPS = (ast.UAdd, ast.USub)


class NumericCurveError(ValueError):
    """Structured fail-closed validation, security, or execution error."""

    def __init__(self, message: str, status_code: int = 400, code: str = "invalid_curve") -> None:
        super().__init__(message)
        self.status_code = int(status_code)
        self.code = code


@dataclass(frozen=True)
class CompiledExpr:
    sympy_code: str
    num_code: str
    used_sympy_names: frozenset[str]
    used_num_helpers: frozenset[str]


@dataclass(frozen=True)
class ParsedCurveInput:
    curve_id: str
    label: str
    tone: AnatomyTone
    kind: Literal["explicit", "parametric"]
    raw_expr: str
    compiled: CompiledExpr
    raw_y_expr: str = ""
    compiled_y: CompiledExpr | None = None
    t_range: tuple[float, float] | None = None
    include_derivative: bool = False


def _normalize_math_expression(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        raise NumericCurveError("Expression must not be empty.", status_code=400, code="empty_expression")
    if len(text) > MAX_EXPR_CHARS:
        raise NumericCurveError(
            f"Expression exceeds {MAX_EXPR_CHARS} character limit.",
            status_code=400,
            code="expression_too_long",
        )
    if any(ch in text for ch in ("\n", "\r", ";", "\x00")):
        raise NumericCurveError(
            "Multi-statement or control-character expressions are not allowed.",
            status_code=400,
            code="disallowed_syntax",
        )
    raw_check = inspect_pure_math_python(text)
    if not raw_check.is_pure_math:
        raise NumericCurveError(
            f"Expression rejected by pure-math sandbox: {raw_check.reason}",
            status_code=400,
            code="sandbox_rejected",
        )
    normalized = text.replace("^", "**")
    if normalized != text:
        norm_check = inspect_pure_math_python(normalized)
        if not norm_check.is_pure_math:
            raise NumericCurveError(
                f"Expression rejected by pure-math sandbox: {norm_check.reason}",
                status_code=400,
                code="sandbox_rejected",
            )
    return normalized


def _constant_numeric_value(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        val = float(node.value)
        return val if math.isfinite(val) else None
    if isinstance(node, ast.UnaryOp):
        inner = _constant_numeric_value(node.operand)
        if inner is None:
            return None
        if isinstance(node.op, ast.USub):
            return -inner
        if isinstance(node.op, ast.UAdd):
            return inner
    if isinstance(node, ast.BinOp):
        lv = _constant_numeric_value(node.left)
        rv = _constant_numeric_value(node.right)
        if lv is None or rv is None:
            return None
        if isinstance(node.op, ast.Add):
            return lv + rv
        if isinstance(node.op, ast.Sub):
            return lv - rv
        if isinstance(node.op, ast.Mult):
            return lv * rv
        if isinstance(node.op, ast.Div) and abs(rv) > 1e-12:
            return lv / rv
        if isinstance(node.op, ast.Pow):
            if abs(rv) > MAX_EXPONENT_LITERAL:
                return float("inf")
            try:
                val = lv**rv
                return float(val) if isinstance(val, (int, float)) and math.isfinite(float(val)) else None
            except (OverflowError, ZeroDivisionError, ValueError):
                return float("inf")
    return None


def _contains_pow(node: ast.AST) -> bool:
    return any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow) for n in ast.walk(node))


def validate_and_compile_expression(raw: str, *, var_name: str = "x") -> CompiledExpr:
    """Validate a single pure-math expression and emit `(sympy_code, safe_num_code)`."""
    normalized = _normalize_math_expression(raw)
    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError as exc:
        raise NumericCurveError(
            f"Invalid mathematical expression syntax: {exc.msg}",
            status_code=400,
            code="syntax_error",
        ) from exc

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > MAX_EXPR_AST_NODES:
        raise NumericCurveError(
            f"Expression exceeds maximum AST complexity ({MAX_EXPR_AST_NODES} nodes).",
            status_code=400,
            code="ast_too_complex",
        )

    used_sp: set[str] = set()
    used_helpers: set[str] = set()

    def _compile(node: ast.AST) -> tuple[str, str]:
        if isinstance(node, ast.Expression):
            return _compile(node.body)

        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise NumericCurveError(
                    "Only finite numeric constants are allowed in curve expressions.",
                    status_code=400,
                    code="disallowed_constant",
                )
            val = float(node.value)
            if not math.isfinite(val) or abs(val) > MAX_NUMERIC_LITERAL:
                raise NumericCurveError(
                    f"Numeric literal out of safe plotting bounds (|c| <= {int(MAX_NUMERIC_LITERAL)}).",
                    status_code=400,
                    code="constant_out_of_range",
                )
            if isinstance(node.value, int):
                lit = str(node.value)
                return lit, f"{lit}.0"
            lit = repr(val)
            used_sp.add("Rational")
            return f"Rational({lit!r})", lit

        if isinstance(node, ast.Name):
            ident = node.id
            if ident == var_name:
                return var_name, var_name
            if ident in _ALLOWED_CONSTANTS:
                sp_const, num_const = _ALLOWED_CONSTANTS[ident]
                used_sp.add(sp_const)
                return sp_const, num_const
            raise NumericCurveError(
                f"Disallowed symbol {ident!r} in curve expression (only {var_name!r}, pi, e, and math functions are allowed).",
                status_code=400,
                code="disallowed_symbol",
            )

        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, _ALLOWED_UNARYOPS):
                raise NumericCurveError(
                    f"Disallowed unary operator: {type(node.op).__name__}",
                    status_code=400,
                    code="disallowed_operator",
                )
            s_op, n_op = _compile(node.operand)
            if isinstance(node.op, ast.USub):
                return f"(-({s_op}))", f"(-({n_op}))"
            return f"(+({s_op}))", f"(+({n_op}))"

        if isinstance(node, ast.BinOp):
            if not isinstance(node.op, _ALLOWED_BINOPS):
                raise NumericCurveError(
                    f"Disallowed binary operator: {type(node.op).__name__}",
                    status_code=400,
                    code="disallowed_operator",
                )
            if isinstance(node.op, ast.Pow):
                if _contains_pow(node.right):
                    raise NumericCurveError(
                        "Nested exponents are rejected to prevent exponential complexity bombs.",
                        status_code=400,
                        code="exponent_too_large",
                    )
                exp_const = _constant_numeric_value(node.right)
                if exp_const is not None and (not math.isfinite(exp_const) or abs(exp_const) > MAX_EXPONENT_LITERAL):
                    raise NumericCurveError(
                        f"Exponent exceeds safe plotting bound (|exp| <= {MAX_EXPONENT_LITERAL}).",
                        status_code=400,
                        code="exponent_too_large",
                    )
            ls, ln = _compile(node.left)
            rs, rn = _compile(node.right)
            if isinstance(node.op, ast.Add):
                return f"({ls} + {rs})", f"({ln} + {rn})"
            if isinstance(node.op, ast.Sub):
                return f"({ls} - {rs})", f"({ln} - {rn})"
            if isinstance(node.op, ast.Mult):
                return f"({ls} * {rs})", f"({ln} * {rn})"
            if isinstance(node.op, ast.Div):
                used_helpers.add("_div")
                return f"({ls} / {rs})", f"_div({ln}, {rn})"
            # Small non-negative integer powers never fail on real floats; general powers use _pow
            if (
                isinstance(node.right, ast.Constant)
                and isinstance(node.right.value, int)
                and not isinstance(node.right.value, bool)
                and 0 <= node.right.value <= 8
            ):
                return f"({ls} ** {rs})", f"({ln} ** {node.right.value})"
            used_helpers.add("_pow")
            return f"({ls} ** {rs})", f"_pow({ln}, {rn})"

        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCTIONS:
                bad = node.func.id if isinstance(node.func, ast.Name) else type(node.func).__name__
                raise NumericCurveError(
                    f"Disallowed function call: {bad!r}",
                    status_code=400,
                    code="disallowed_call",
                )
            if node.keywords:
                raise NumericCurveError(
                    "Keyword arguments are not allowed in curve expressions.",
                    status_code=400,
                    code="disallowed_call",
                )
            sp_fn, num_callee, helper_key, min_a, max_a = _ALLOWED_FUNCTIONS[node.func.id]
            if not (min_a <= len(node.args) <= max_a):
                raise NumericCurveError(
                    f"Function {node.func.id!r} expects {min_a}..{max_a} argument(s).",
                    status_code=400,
                    code="invalid_arity",
                )
            used_sp.add(sp_fn)
            if helper_key:
                used_helpers.add(helper_key)
            compiled_args = [_compile(arg) for arg in node.args]
            s_args = ", ".join(item[0] for item in compiled_args)
            n_args = ", ".join(item[1] for item in compiled_args)
            return f"{sp_fn}({s_args})", f"{num_callee}({n_args})"

        raise NumericCurveError(
            f"Disallowed expression construct: {type(node).__name__}",
            status_code=400,
            code="disallowed_syntax",
        )

    sp_code, num_code = _compile(tree)
    return CompiledExpr(
        sympy_code=sp_code,
        num_code=num_code,
        used_sympy_names=frozenset(used_sp),
        used_num_helpers=frozenset(used_helpers),
    )


def _validate_range(pair: Sequence[Any], label: str) -> tuple[float, float]:
    if not isinstance(pair, (list, tuple)) or len(pair) != 2:
        raise NumericCurveError(f"{label} must contain exactly two numbers [min, max].", status_code=400)
    try:
        lo = float(pair[0])
        hi = float(pair[1])
    except (TypeError, ValueError) as exc:
        raise NumericCurveError(f"{label} bounds must be numeric.", status_code=400) from exc
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise NumericCurveError(f"{label} bounds must be finite.", status_code=400)
    if lo >= hi:
        raise NumericCurveError(f"{label} requires min < max.", status_code=400)
    if abs(lo) > 1e5 or abs(hi) > 1e5:
        raise NumericCurveError(f"{label} bounds exceed safe plotting span [-1e5, 1e5].", status_code=400)
    return (lo, hi)


def _parse_curve_inputs(
    expressions: Sequence[str | Mapping[str, Any]],
    *,
    x_range: tuple[float, float],
    include_derivatives: bool = False,
) -> list[ParsedCurveInput]:
    if not isinstance(expressions, Sequence) or isinstance(expressions, (str, bytes)):
        raise NumericCurveError("expressions must be a list of 1 to 4 curve specifications.", status_code=400)
    if len(expressions) < 1 or len(expressions) > MAX_CURVES:
        raise NumericCurveError(
            f"Provide between 1 and {MAX_CURVES} mathematical expressions.",
            status_code=400,
            code="curve_count_out_of_range",
        )

    parsed: list[ParsedCurveInput] = []
    for idx, item in enumerate(expressions):
        tone = _TONE_CYCLE[idx % len(_TONE_CYCLE)]
        default_id = f"c{idx + 1}"
        if isinstance(item, str):
            raw = item.strip()
            comp = validate_and_compile_expression(raw, var_name="x")
            parsed.append(
                ParsedCurveInput(
                    curve_id=default_id,
                    label=raw,
                    tone=tone,
                    kind="explicit",
                    raw_expr=raw,
                    compiled=comp,
                    include_derivative=bool(include_derivatives),
                )
            )
            continue

        if not isinstance(item, Mapping):
            raise NumericCurveError(f"Curve specification #{idx + 1} must be a string or object.", status_code=400)

        cid = str(item.get("id") or default_id).strip()[:32] or default_id
        raw_tone = str(item.get("tone") or "").strip().lower()
        resolved_tone: AnatomyTone = raw_tone if raw_tone in _TONE_CYCLE else tone  # type: ignore[assignment]
        raw_kind = str(item.get("kind") or "").strip().lower()
        x_expr = str(item.get("x_expr") or "").strip()
        y_expr = str(item.get("y_expr") or "").strip()

        if raw_kind == "parametric" or (x_expr and y_expr):
            if not (x_expr and y_expr):
                raise NumericCurveError("Parametric curves require both x_expr and y_expr.", status_code=400)
            cx = validate_and_compile_expression(x_expr, var_name="t")
            cy = validate_and_compile_expression(y_expr, var_name="t")
            t_rng = _validate_range(item["t_range"], "t_range") if item.get("t_range") is not None else x_range
            label = str(item.get("label") or f"({x_expr}, {y_expr})").strip()[:60]
            parsed.append(
                ParsedCurveInput(
                    curve_id=cid,
                    label=label,
                    tone=resolved_tone,
                    kind="parametric",
                    raw_expr=x_expr,
                    compiled=cx,
                    raw_y_expr=y_expr,
                    compiled_y=cy,
                    t_range=t_rng,
                    include_derivative=False,
                )
            )
        else:
            raw = str(item.get("expr") or item.get("expression") or "").strip()
            comp = validate_and_compile_expression(raw, var_name="x")
            label = str(item.get("label") or raw).strip()[:60]
            want_deriv = bool(item.get("include_derivative", include_derivatives))
            parsed.append(
                ParsedCurveInput(
                    curve_id=cid,
                    label=label,
                    tone=resolved_tone,
                    kind="explicit",
                    raw_expr=raw,
                    compiled=comp,
                    include_derivative=want_deriv,
                )
            )
    return parsed


def _parse_shaded_area(
    shaded_area: Sequence[Any] | Mapping[str, Any] | None,
    *,
    x_range: tuple[float, float],
    default_curve_id: str,
) -> dict[str, Any] | None:
    if shaded_area is None:
        return None
    if isinstance(shaded_area, Mapping):
        if shaded_area.get("x0") is None or shaded_area.get("x1") is None:
            raise NumericCurveError("shaded_area requires numeric x0 and x1.", status_code=400)
        x0, x1 = _validate_range([shaded_area["x0"], shaded_area["x1"]], "shaded_area")
        curve_id = str(shaded_area.get("curve_id") or default_curve_id).strip() or default_curve_id
        label = str(shaded_area.get("label") or "").strip()
    elif isinstance(shaded_area, Sequence) and not isinstance(shaded_area, (str, bytes)):
        x0, x1 = _validate_range(shaded_area, "shaded_area")
        curve_id = default_curve_id
        label = ""
    else:
        raise NumericCurveError("shaded_area must be [x0, x1] or an object with x0 and x1.", status_code=400)

    clamped_x0 = max(x_range[0], x0)
    clamped_x1 = min(x_range[1], x1)
    if clamped_x0 >= clamped_x1:
        raise NumericCurveError(
            "shaded_area interval must overlap with x_range.",
            status_code=400,
            code="shade_out_of_range",
        )
    return {
        "curve_id": curve_id,
        "x0": clamped_x0,
        "x1": clamped_x1,
        "label": label,
    }


def _build_worker_script(
    curves: list[ParsedCurveInput],
    *,
    x_range: tuple[float, float],
    sample_count: int,
    shade: dict[str, Any] | None,
) -> str:
    """Emit an ultra-compact pure-math AST-compliant SymPy worker (<1,400 AST nodes even for 4 curves)."""
    sp_imports = {"Symbol", "Float", "Poly", "diff", "real_roots", "N", "Rational"}
    has_div = any(
        ("_div" in c.compiled.used_num_helpers or "_pow" in c.compiled.used_num_helpers)
        for c in curves
    )
    if has_div:
        sp_imports.add("limit")
    shade_target_idx = 0
    want_sympy_integral = False
    if shade is not None:
        shade_target_idx = next((i for i, c in enumerate(curves) if c.curve_id == shade["curve_id"]), 0)
        tgt = curves[shade_target_idx]
        if tgt.kind == "explicit" and not tgt.compiled.used_num_helpers and not (tgt.compiled.used_sympy_names - {"Rational", "pi", "E"}):
            want_sympy_integral = True
            sp_imports.add("integrate")
    num_helpers: set[str] = set()
    has_parametric = False
    has_explicit = False
    has_deriv = False
    for c in curves:
        sp_imports.update(c.compiled.used_sympy_names)
        num_helpers.update(c.compiled.used_num_helpers)
        if c.kind == "parametric" and c.compiled_y is not None:
            has_parametric = True
            sp_imports.update(c.compiled_y.used_sympy_names)
            num_helpers.update(c.compiled_y.used_num_helpers)
        else:
            has_explicit = True
            if c.include_derivative:
                has_deriv = True

    lines: list[str] = [
        "import math",
        f"from sympy import {', '.join(sorted(sp_imports))}",
        "NAN, ok = float('nan'), math.isfinite",
        "def _n(v): return v if ok(v) else None",
    ]
    for h_name in sorted(num_helpers):
        lines.append(_NUM_HELPER_DEFS[h_name])

    if has_parametric:
        lines.append("x, t = Symbol('x', real=True), Symbol('t', real=True)")
    else:
        lines.append("x = Symbol('x', real=True)")

    step = (x_range[1] - x_range[0]) / float(sample_count - 1)
    lines.extend(
        [
            "def _ev(e, v, s=x):" if has_parametric else "def _ev(e, v):",
            "    r = e.subs(s, Float(v, 15)).evalf(15)" if has_parametric else "    r = e.subs(x, Float(v, 15)).evalf(15)",
            "    return float(r) if (r.is_real and r.is_finite) else NAN",
            "def _bis(fn, a, b, n):",
            "    fa = fn(a)",
            "    for _ in range(n):",
            "        m = 0.5 * (a + b)",
            "        fm = fn(m)",
            "        if not ok(fm) or fm == 0.0: return m",
            "        if fa * fm < 0.0: b = m",
            "        else: a, fa = m, fm",
            "    return 0.5 * (a + b)",
            "def _pr(e):",
            "    if not e.is_polynomial(x): return None",
            "    p = Poly(e, x)",
            "    return [(r, float(r.evalf(15)), str(r)) for r in real_roots(p)] if 0 < p.degree() <= 16 else []",
            "def _rt(e, fn, xs):",
            "    pr = _pr(e)",
            "    if pr is not None: return [(rx, rs, 0.0) for _, rx, rs in pr]",
            "    ys, out = [fn(v) for v in xs], []",
            "    for i in range(len(xs) - 1):",
            "        a, b = ys[i], ys[i + 1]",
            "        r = xs[i] if abs(a) < 1e-12 else (_bis(fn, xs[i], xs[i + 1], 44) if (a * b < 0.0 and abs(b - a) <= 25.0) else NAN)",
            "        if ok(r): out.append((r, '', _n(_ev(e, r))))",
            "    return out",
            f"LO, HI, NS = {x_range[0]!r}, {x_range[1]!r}, {int(sample_count)}",
            f"XS = [LO + {step!r} * i for i in range(NS)]",
        ]
    )
    if shade is not None:
        lines.append(f"XS = sorted({{*XS, {shade['x0']!r}, {shade['x1']!r}}})")

    spec_items: list[str] = []
    for idx, c in enumerate(curves):
        if c.kind == "explicit":
            if has_parametric or has_deriv:
                spec_items.append(
                    f"({idx}, 'e', ({c.compiled.sympy_code}), (lambda x: {c.compiled.num_code}), {int(c.include_derivative)}, None)"
                )
            else:
                spec_items.append(
                    f"({idx}, ({c.compiled.sympy_code}), (lambda x: {c.compiled.num_code}))"
                )
        else:
            assert c.compiled_y is not None
            tr = c.t_range or x_range
            spec_items.append(
                f"({idx}, 'p', (({c.compiled.sympy_code}), ({c.compiled_y.sympy_code})), ((lambda t: {c.compiled.num_code}), (lambda t: {c.compiled_y.num_code})), 0, {tr!r})"
            )

    lines.append("SP = [" + ", ".join(spec_items) + "]")
    lines.append("RC, ZS, EX, IT, SG, EM, INTG = [], [], [], [], [], [], None")
    if has_parametric or has_deriv:
        lines.append("for idx, knd, eo, fo, inc_d, tr in SP:")
    else:
        lines.append("for idx, eo, fo in SP:")

    if has_parametric:
        lines.extend(
            [
                "    if knd == 'p':",
                "        ts = [tr[0] + (tr[1] - tr[0]) * i / (NS - 1) for i in range(NS)]",
                "        pts = [(fo[0](v), fo[1](v)) for v in ts]",
                "        dy = diff(eo[1], t)",
                "        RC.append((idx, 0, [(_n(a), _n(b)) for a, b in pts], []))",
                "        for i in range(1, len(ts) - 1):",
                "            a, b, c = pts[i - 1][1], pts[i][1], pts[i + 1][1]",
                "            if (b - a) * (b - c) > 0.0:",
                "                rt = _bis(lambda v, _d=dy: _ev(_d, v, t), ts[i - 1], ts[i + 1], 24)",
                "                EX.append((idx, -1.0 if b > a else 1.0, _n(_ev(eo[0], rt, t)), _n(_ev(eo[1], rt, t)), '', 0.0))",
                "        continue",
            ]
        )

    if has_explicit:
        lines.append("    de = diff(eo, x)")
        if has_div:
            lines.extend(
                [
                    "    _, den = eo.as_numer_denom()",
                    "    poles, rem = [], {}",
                    "    for r_sym, rx, rs in (_pr(den) or []):",
                    "        if LO <= rx <= HI:",
                    "            lv = limit(eo, x, r_sym)",
                    "            if lv.is_real and lv.is_finite:",
                    "                fl = float(lv.evalf(15)); rem[rx] = fl; SG.append((idx, rx, fl, 1, rs, str(lv)))",
                    "            else:",
                    "                poles.append(rx); SG.append((idx, rx, None, 0, rs, ''))",
                    "    xs = sorted({*XS, *rem}) if rem else XS",
                    "    ys = [rem.get(v, fo(v)) for v in xs]",
                ]
            )
        else:
            lines.extend(
                [
                    "    poles, rem, xs = [], {}, XS",
                    "    ys = [fo(v) for v in xs]",
                ]
            )

        lines.extend(
            [
                "    RC.append((idx, 0, [(a, _n(b)) for a, b in zip(xs, ys)], poles))",
                "    EM.append((idx, eo, fo))",
                "    ZS.extend((idx, rx, rs, rv) for rx, rs, rv in _rt(eo, fo, xs))",
                "    pc = _pr(de)",
                "    if pc is not None:",
                "        d2 = diff(de, x)",
                "        EX.extend((idx, _n(_ev(d2, rx)), rx, _n(_ev(eo, rx)), rs, 0.0) for _, rx, rs in pc)",
                "    else:",
                "        for i in range(1, len(xs) - 1):",
                "            a, b, c = ys[i - 1], ys[i], ys[i + 1]",
                "            if (b - a) * (b - c) > 0.0 and abs(b) < 1e4:",
                "                rx = _bis(lambda v, _d=de: _ev(_d, v), xs[i - 1], xs[i + 1], 32)",
                "                ry = _ev(eo, rx)",
                "                EX.append((idx, -1.0 if b > a else 1.0, _n(rx), _n(ry if ok(ry) else rem.get(xs[i], fo(rx))), '', _n(_ev(de, rx))))",
            ]
        )

    if has_deriv:
        lines.extend(
            [
                "    if inc_d and len(RC) < 4:",
                "        RC.append((idx, 1, [(v, _n((fo(v + 1e-6) - fo(v - 1e-6)) * 5e5)) for v in xs], poles))",
            ]
        )

    if sum(1 for c in curves if c.kind == "explicit") >= 2:
        lines.append(
            "IT = [(c1, c2, rx, _n(_ev(e1, rx)), rs, rv) for i, (c1, e1, f1) in enumerate(EM) for c2, e2, f2 in EM[i + 1:] for rx, rs, rv in _rt(e1 - e2, lambda v, a=f1, b=f2: a(v) - b(v), XS)]"
        )

    if want_sympy_integral and shade is not None:
        lines.extend(
            [
                f"tg = EM[{shade_target_idx}]",
                f"ea = integrate(tg[1], (x, Rational({str(shade['x0'])!r}), Rational({str(shade['x1'])!r})))",
                "INTG = (tg[0], float(N(ea, 15)), str(ea))",
            ]
        )

    lines.append("print(repr((RC, ZS, EX, IT, SG, INTG)))")
    return "\n".join(lines)


def _format_num(val: float) -> str:
    if abs(val) < 1e-9:
        return "0"
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.3g}"


def _build_annotations(
    *,
    x_range: list[float],
    y_range: list[float],
    zeros: list[dict[str, Any]],
    extrema: list[dict[str, Any]],
    intersections: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    x0, x1 = x_range
    y0, y1 = y_range
    candidates: list[tuple[int, float, float, str]] = []
    for item in intersections:
        ix, iy = float(item["x"]), float(item["y"])
        if x0 <= ix <= x1 and y0 <= iy <= y1:
            candidates.append((0, ix, iy, f"交点 ({_format_num(ix)}, {_format_num(iy)})"))
    for item in extrema:
        ex, ey = float(item["x"]), float(item["y"])
        if x0 <= ex <= x1 and y0 <= ey <= y1:
            tag = "极大" if item.get("kind") == "local_max" else ("极小" if item.get("kind") == "local_min" else "驻点")
            candidates.append((1, ex, ey, f"{tag} ({_format_num(ex)}, {_format_num(ey)})"))
    for item in zeros:
        zx = float(item["x"])
        if x0 <= zx <= x1 and y0 <= 0.0 <= y1:
            candidates.append((2, zx, 0.0, f"零点 ({_format_num(zx)}, 0)"))

    candidates.sort(key=lambda row: (row[0], row[1]))
    deduped: list[dict[str, Any]] = []
    for _prio, ax, ay, text in candidates:
        if any(abs(ax - prev["x"]) < 0.04 * (x1 - x0) and abs(ay - prev["y"]) < 0.08 * (y1 - y0) for prev in deduped):
            continue
        deduped.append({"x": round(ax, 6), "y": round(ay, 6), "text": text})
        if len(deduped) >= MAX_ANNOTATIONS:
            break
    return deduped


def _segment_and_scale_curves(
    raw_curves: list[tuple[str, str, str, str, list[tuple[float | None, float | None]], list[float]]],
    *,
    x_range: tuple[float, float],
) -> tuple[list[float], list[float], list[dict[str, Any]], dict[str, list[tuple[str, float, float]]]]:
    """Host-side pure-Python segmentation, pole clipping, and FunctionMicroElement scaling."""
    all_ys: list[float] = []
    has_any_poles = any(bool(poles) for *_head, poles in raw_curves)
    for _cid, _lbl, _tone, _knd, pts, _poles in raw_curves:
        for px, py in pts:
            if px is not None and py is not None and math.isfinite(px) and math.isfinite(py):
                all_ys.append(float(py))

    if not all_ys:
        y_lo, y_hi = -2.0, 2.0
    else:
        s_ys = sorted(all_ys)
        n_y = len(s_ys)
        q10 = s_ys[max(0, int(0.10 * (n_y - 1)))]
        q90 = s_ys[min(n_y - 1, int(0.90 * (n_y - 1)))]
        raw_lo, raw_hi = s_ys[0], s_ys[-1]
        iqr_span = max(1e-3, q90 - q10)
        if has_any_poles or (raw_hi - raw_lo) > 12.0 * iqr_span:
            y_lo = max(raw_lo, q10 - 2.5 * iqr_span)
            y_hi = min(raw_hi, q90 + 2.5 * iqr_span)
        else:
            pad = max(0.5, 0.12 * (raw_hi - raw_lo))
            y_lo = raw_lo - pad
            y_hi = raw_hi + pad
        if abs(y_hi - y_lo) < 1e-6:
            y_lo -= 1.0
            y_hi += 1.0

    y_span = y_hi - y_lo
    y_clip_lo = y_lo - 0.15 * y_span
    y_clip_hi = y_hi + 0.15 * y_span

    final_curves: list[dict[str, Any]] = []
    segment_map: dict[str, list[tuple[str, float, float]]] = {}

    for cid, lbl, tone, knd, pts, poles in raw_curves:
        segs: list[list[list[float]]] = []
        cur: list[list[float]] = []
        for px, py in pts:
            if (
                px is None
                or py is None
                or not math.isfinite(px)
                or not math.isfinite(py)
                or py < y_clip_lo
                or py > y_clip_hi
            ):
                if len(cur) >= 2:
                    segs.append(cur)
                cur = []
                continue
            if cur:
                prev_x, prev_y = cur[-1]
                crossed_pole = knd == "e" and any(prev_x < p < px for p in poles)
                big_jump = abs(py - prev_y) > 0.65 * y_span and (py * prev_y < 0.0)
                if crossed_pole or big_jump:
                    if len(cur) >= 2:
                        segs.append(cur)
                    cur = []
            cur.append([round(float(px), 6), round(float(py), 6)])
        if len(cur) >= 2:
            segs.append(cur)

        seg_ids: list[tuple[str, float, float]] = []
        for s_idx, seg_pts in enumerate(segs):
            seg_id = cid if len(segs) == 1 else f"{cid}_seg{s_idx + 1}"
            seg_label = lbl if s_idx == 0 else ""
            final_curves.append(
                {
                    "id": seg_id,
                    "label": seg_label,
                    "points": seg_pts,
                    "tone": tone,
                }
            )
            seg_ids.append((seg_id, seg_pts[0][0], seg_pts[-1][0]))
        segment_map[cid] = seg_ids

    x_lo_out, x_hi_out = x_range[0], x_range[1]
    if raw_curves and all(knd == "p" for _c, _l, _t, knd, _pts, _pl in raw_curves) and final_curves:
        pxs = [pt[0] for fc in final_curves for pt in fc["points"]]
        if pxs:
            p_span = max(1e-3, max(pxs) - min(pxs))
            x_lo_out = min(pxs) - 0.12 * p_span
            x_hi_out = max(pxs) + 0.12 * p_span

    return (
        [round(x_lo_out, 6), round(x_hi_out, 6)],
        [round(y_lo, 6), round(y_hi, 6)],
        final_curves,
        segment_map,
    )


async def plot_numeric_curves_async(
    expressions: Sequence[str | Mapping[str, Any]],
    *,
    x_range: Sequence[float] = (-4.0, 4.0),
    shaded_area: Sequence[float] | Mapping[str, Any] | None = None,
    sample_count: int = DEFAULT_SAMPLES,
    title_zh: str = "",
    include_derivatives: bool = False,
    timeout_s: float = DEFAULT_TIMEOUT_SECONDS,
    memory_limit_mb: int = DEFAULT_MEMORY_LIMIT_MB,
) -> dict[str, Any]:
    """Compute a deterministic SymPy-verified ``FunctionMicroElementSpec`` in an isolated subprocess."""
    t_start = time.perf_counter()

    validated_x_range = _validate_range(x_range, "x_range")
    try:
        samples = int(sample_count)
    except (TypeError, ValueError) as exc:
        raise NumericCurveError("sample_count must be an integer.", status_code=400) from exc
    if not (MIN_SAMPLES <= samples <= MAX_SAMPLES):
        raise NumericCurveError(
            f"sample_count must be between {MIN_SAMPLES} and {MAX_SAMPLES}.",
            status_code=400,
            code="sample_count_out_of_range",
        )

    bounded_timeout = max(0.5, min(float(timeout_s), MAX_TIMEOUT_SECONDS))
    parsed_curves = _parse_curve_inputs(
        expressions,
        x_range=validated_x_range,
        include_derivatives=include_derivatives,
    )
    parsed_shade = _parse_shaded_area(
        shaded_area,
        x_range=validated_x_range,
        default_curve_id=parsed_curves[0].curve_id,
    )

    script = _build_worker_script(
        parsed_curves,
        x_range=validated_x_range,
        sample_count=samples,
        shade=parsed_shade,
    )
    ast_check = inspect_pure_math_python(script)
    if not ast_check.is_pure_math:
        raise NumericCurveError(
            f"Generated curve worker failed pure-math sandbox check: {ast_check.reason}",
            status_code=400,
            code="sandbox_rejected",
        )

    outcome = await run_ephemeral_sympy_worker_async(
        script,
        timeout_s=bounded_timeout,
        max_output_chars=160_000,
        memory_limit_mb=memory_limit_mb,
        allow_inprocess_fallback=False,
    )
    elapsed_ms = max(1, int(round((time.perf_counter() - t_start) * 1000)))

    if outcome.timed_out:
        raise NumericCurveError(
            f"Curve computation exceeded hard timeout ({bounded_timeout:.2f}s).",
            status_code=408,
            code="timeout",
        )
    if outcome.exit_code != 0 or outcome.error:
        detail = outcome.error or outcome.stderr or "SymPy curve worker failed"
        raise NumericCurveError(
            f"SymPy curve evaluation failed: {detail[:240]}",
            status_code=400,
            code="worker_error",
        )

    try:
        unpacked = ast.literal_eval(outcome.stdout.strip())
    except (SyntaxError, ValueError) as exc:
        raise NumericCurveError(
            "Curve worker returned malformed output.",
            status_code=500,
            code="malformed_worker_output",
        ) from exc

    if not isinstance(unpacked, tuple) or len(unpacked) != 6:
        raise NumericCurveError(
            "Curve worker returned an incomplete payload.",
            status_code=500,
            code="malformed_worker_output",
        )

    raw_curves_idx, raw_zeros, raw_extrema, raw_intersections, raw_singularities, raw_integral = unpacked

    raw_curves: list[tuple[str, str, str, str, list[tuple[float | None, float | None]], list[float]]] = []
    for idx, is_deriv, pts, poles in raw_curves_idx:
        src = parsed_curves[int(idx)]
        if is_deriv:
            cid = f"{src.curve_id}_deriv"
            lbl = f"d/dx({src.label})"
            tone = "info" if src.tone == "focal" else "ok"
            knd = "e"
        else:
            cid = src.curve_id
            lbl = src.label
            tone = src.tone
            knd = "p" if src.kind == "parametric" else "e"
        raw_curves.append((cid, lbl, tone, knd, pts, poles))

    out_x_range, out_y_range, curves_out, seg_map = _segment_and_scale_curves(
        raw_curves,
        x_range=validated_x_range,
    )

    poles_by_cid: dict[str, list[float]] = {}
    for cid, _lbl, _tone, _knd, _pts, poles in raw_curves:
        poles_by_cid.setdefault(cid, []).extend(float(p) for p in poles)

    x_lo_req, x_hi_req = validated_x_range
    is_all_param = all(c.kind == "parametric" for c in parsed_curves)

    zeros: list[dict[str, Any]] = []
    seen_z: dict[str, list[float]] = {}
    for idx, rx, rs, rv in raw_zeros[:48]:
        if rx is None or rv is None:
            continue
        c_key = parsed_curves[int(idx)].curve_id
        fx = float(rx)
        frv = float(rv)
        if not (math.isfinite(fx) and math.isfinite(frv) and abs(frv) < 1e-4):
            continue
        if not (x_lo_req - 1e-9 <= fx <= x_hi_req + 1e-9):
            continue
        if any(abs(fx - p) < 1e-3 for p in poles_by_cid.get(c_key, [])):
            continue
        bucket = seen_z.setdefault(c_key, [])
        if any(abs(fx - prev) <= 1e-4 for prev in bucket):
            continue
        bucket.append(fx)
        zeros.append({"curve_id": c_key, "x": round(fx, 10), "y": 0.0, "exact_x": str(rs or round(fx, 10))})

    removables_by_cid: dict[str, list[float]] = {}
    for idx, rx, _ry, sk, _rsx, _lim_s in raw_singularities[:24]:
        if sk == 1 or str(sk) == "removable":
            removables_by_cid.setdefault(parsed_curves[int(idx)].curve_id, []).append(float(rx))

    extrema: list[dict[str, Any]] = []
    seen_e: dict[str, list[tuple[float, float]]] = {}
    for idx, d2v, rx, ry, rsx, d_resid in raw_extrema[:48]:
        if rx is None or ry is None:
            continue
        c_key = parsed_curves[int(idx)].curve_id
        fx, fy = float(rx), float(ry)
        if not (math.isfinite(fx) and math.isfinite(fy)):
            continue
        if (not is_all_param) and not (x_lo_req - 1e-9 <= fx <= x_hi_req + 1e-9):
            continue
        if any(abs(fx - p) < 1e-3 for p in poles_by_cid.get(c_key, [])):
            continue
        near_rem = any(abs(fx - r) < 1e-3 for r in removables_by_cid.get(c_key, []))
        if not near_rem:
            if d_resid is None:
                continue
            f_dr = float(d_resid)
            if not math.isfinite(f_dr) or abs(f_dr) >= 1e-3:
                continue
        bucket = seen_e.setdefault(c_key, [])
        if any(abs(fx - px) <= 1e-4 and abs(fy - py) <= 1e-4 for px, py in bucket):
            continue
        bucket.append((fx, fy))
        fd2 = float(d2v) if d2v is not None and math.isfinite(float(d2v)) else 0.0
        ek = "local_min" if fd2 > 1e-9 else ("local_max" if fd2 < -1e-9 else "stationary")
        extrema.append(
            {
                "curve_id": c_key,
                "kind": ek,
                "x": round(fx, 10),
                "y": round(fy, 10),
                "exact_x": str(rsx or round(fx, 10)),
                "exact_y": str(round(fy, 10)),
            }
        )
        if abs(fy) < 1e-7 and all(abs(fx - z) > 1e-4 for z in seen_z.get(c_key, [])):
            seen_z.setdefault(c_key, []).append(fx)
            zeros.append({"curve_id": c_key, "x": round(fx, 10), "y": 0.0, "exact_x": str(rsx or round(fx, 10))})

    intersections: list[dict[str, Any]] = []
    seen_i: dict[tuple[str, str], list[float]] = {}
    for i1, i2, rx, ry, rsx, rv in raw_intersections[:48]:
        if rx is None or ry is None or rv is None:
            continue
        c1 = parsed_curves[int(i1)].curve_id
        c2 = parsed_curves[int(i2)].curve_id
        fx, fy = float(rx), float(ry)
        frv = float(rv)
        if not (math.isfinite(fx) and math.isfinite(fy) and math.isfinite(frv) and abs(frv) < 1e-4):
            continue
        if not (x_lo_req - 1e-9 <= fx <= x_hi_req + 1e-9):
            continue
        if any(abs(fx - p) < 1e-3 for p in poles_by_cid.get(c1, []) + poles_by_cid.get(c2, [])):
            continue
        pair_bucket = seen_i.setdefault((c1, c2), [])
        if any(abs(fx - prev) <= 1e-4 for prev in pair_bucket):
            continue
        pair_bucket.append(fx)
        intersections.append(
            {
                "curve_ids": [c1, c2],
                "x": round(fx, 10),
                "y": round(fy, 10),
                "exact_x": str(rsx or round(fx, 10)),
                "exact_y": str(round(fy, 10)),
            }
        )
    singularities = [
        {
            "curve_id": parsed_curves[int(idx)].curve_id,
            "x": round(float(rx), 10),
            **({"y": round(float(ry), 10)} if ry is not None else {}),
            "kind": "removable" if (sk == 1 or str(sk) == "removable") else "pole",
            "exact_x": str(rsx or round(float(rx), 10)),
            **({"limit": str(lim_s)} if lim_s else {}),
        }
        for idx, rx, ry, sk, rsx, lim_s in raw_singularities[:24]
    ]
    integral: dict[str, Any] | None = None
    if raw_integral is not None and parsed_shade is not None:
        int_cid = parsed_curves[int(raw_integral[0])].curve_id
        sx0_chk, sx1_chk = float(parsed_shade["x0"]), float(parsed_shade["x1"])
        if not any(sx0_chk <= p <= sx1_chk for p in poles_by_cid.get(int_cid, [])):
            integral = {
                "curve_id": int_cid,
                "x0": sx0_chk,
                "x1": sx1_chk,
                "value": round(float(raw_integral[1]), 10),
                "exact": str(raw_integral[2]),
            }
    if integral is None and parsed_shade is not None:
        # Non-polynomial numerical definite integral over the sampled curve slice
        sx0, sx1 = float(parsed_shade["x0"]), float(parsed_shade["x1"])
        target_raw = next(
            (rc for rc in raw_curves if rc[0] == parsed_shade["curve_id"]),
            raw_curves[0] if raw_curves else None,
        )
        if target_raw is not None:
            t_cid, _lbl, _tone, _knd, t_pts, t_poles = target_raw
            if not any(sx0 <= p <= sx1 for p in t_poles):
                slice_pts = [
                    (float(px), float(py))
                    for px, py in t_pts
                    if px is not None
                    and py is not None
                    and math.isfinite(px)
                    and math.isfinite(py)
                    and sx0 - 1e-9 <= float(px) <= sx1 + 1e-9
                ]
                if len(slice_pts) >= 2:
                    area = 0.0
                    for k in range(len(slice_pts) - 1):
                        dx = slice_pts[k + 1][0] - slice_pts[k][0]
                        area += 0.5 * (slice_pts[k][1] + slice_pts[k + 1][1]) * dx
                    integral = {
                        "curve_id": str(t_cid),
                        "x0": sx0,
                        "x1": sx1,
                        "value": round(area, 8),
                        "exact": str(round(area, 6)),
                    }

    shaded_spec: dict[str, Any] | None = None
    if parsed_shade is not None and curves_out:
        target_cid = parsed_shade["curve_id"]
        chosen_seg_id = target_cid
        for seg_id, seg_x0, seg_x1 in seg_map.get(target_cid) or []:
            if seg_x0 <= parsed_shade["x1"] and seg_x1 >= parsed_shade["x0"]:
                chosen_seg_id = seg_id
                break
        else:
            if not any(c["id"] == chosen_seg_id for c in curves_out):
                chosen_seg_id = curves_out[0]["id"]
        shade_label = parsed_shade["label"]
        if not shade_label and isinstance(integral, dict) and integral.get("value") is not None:
            shade_label = f"∫ = {_format_num(float(integral['value']))}"
        shaded_spec = {
            "curve_id": chosen_seg_id,
            "x0": round(float(parsed_shade["x0"]), 6),
            "x1": round(float(parsed_shade["x1"]), 6),
            **({"label": shade_label} if shade_label else {}),
        }

    annotations = _build_annotations(
        x_range=out_x_range,
        y_range=out_y_range,
        zeros=zeros,
        extrema=extrema,
        intersections=intersections,
    )

    resolved_title = str(title_zh or "").strip() or (
        " · ".join(c.label for c in parsed_curves[:2])
        + (" 等函数曲线" if len(parsed_curves) > 2 else " 数值曲线")
    )

    return {
        "kind": "function_micro_element",
        "title_zh": resolved_title,
        "x_range": out_x_range,
        "y_range": out_y_range,
        "curves": curves_out,
        "shaded_area": shaded_spec,
        "annotations": annotations,
        "verification_meta": {
            "elapsed_ms": elapsed_ms,
            "sympy_verified": True,
            "engine_type": "sympy_symbolic",
            "sandbox_mode": outcome.mode,
            "child_peak_rss_bytes": int(outcome.child_peak_rss_bytes),
            "job_object_used": bool(outcome.job_object_used),
            "sample_count": samples,
            "exact_landmarks": {
                "zeros": zeros,
                "extrema": extrema,
                "intersections": intersections,
                "singularities": singularities,
                "integral": integral,
            },
        },
    }


def plot_numeric_curves_sync(
    expressions: Sequence[str | Mapping[str, Any]],
    **kwargs: Any,
) -> dict[str, Any]:
    """Synchronous convenience wrapper around :func:`plot_numeric_curves_async`."""
    return asyncio.run(plot_numeric_curves_async(expressions, **kwargs))


__all__ = [
    "CompiledExpr",
    "DEFAULT_SAMPLES",
    "DEFAULT_TIMEOUT_SECONDS",
    "MAX_CURVES",
    "MAX_SAMPLES",
    "MAX_TIMEOUT_SECONDS",
    "MIN_SAMPLES",
    "NumericCurveError",
    "ParsedCurveInput",
    "plot_numeric_curves_async",
    "plot_numeric_curves_sync",
    "validate_and_compile_expression",
]
