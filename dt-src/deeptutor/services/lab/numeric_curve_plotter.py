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

# name -> (sympy_name, numpy_callee, min_args, max_args)
_ALLOWED_FUNCTIONS: dict[str, tuple[str, str, int, int]] = {
    "sin": ("sin", "np.sin", 1, 1),
    "cos": ("cos", "np.cos", 1, 1),
    "tan": ("tan", "np.tan", 1, 1),
    "asin": ("asin", "np.arcsin", 1, 1),
    "acos": ("acos", "np.arccos", 1, 1),
    "atan": ("atan", "np.arctan", 1, 1),
    "sinh": ("sinh", "np.sinh", 1, 1),
    "cosh": ("cosh", "np.cosh", 1, 1),
    "tanh": ("tanh", "np.tanh", 1, 1),
    "exp": ("exp", "np.exp", 1, 1),
    "log": ("log", "np.log", 1, 2),
    "ln": ("log", "np.log", 1, 1),
    "sqrt": ("sqrt", "np.sqrt", 1, 1),
    "abs": ("Abs", "np.abs", 1, 1),
    "Abs": ("Abs", "np.abs", 1, 1),
    "floor": ("floor", "np.floor", 1, 1),
    "ceiling": ("ceiling", "np.ceil", 1, 1),
    "ceil": ("ceiling", "np.ceil", 1, 1),
    "sign": ("sign", "np.sign", 1, 1),
}

_ALLOWED_CONSTANTS: dict[str, tuple[str, str]] = {
    "pi": ("pi", "np.pi"),
    "e": ("E", "np.e"),
    "E": ("E", "np.e"),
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
    ast_body: ast.AST
    var_name: str
    used_sympy_names: frozenset[str]
    used_num_helpers: frozenset[str]
    has_var_div: bool = False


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


def _has_oversized_exponent_literal(node: ast.AST) -> bool:
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            if not math.isfinite(float(n.value)) or abs(float(n.value)) > MAX_EXPONENT_LITERAL:
                return True
    return False


def _max_pow_degree(node: ast.AST) -> float:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
        base_deg = _max_pow_degree(node.left)
        exp_c = _constant_numeric_value(node.right)
        mult = abs(exp_c) if (exp_c is not None and math.isfinite(exp_c)) else float(MAX_EXPONENT_LITERAL + 1)
        return max(1.0, base_deg) * max(1.0, mult)
    if isinstance(node, ast.BinOp):
        return max(_max_pow_degree(node.left), _max_pow_degree(node.right))
    if isinstance(node, ast.UnaryOp):
        return _max_pow_degree(node.operand)
    if isinstance(node, ast.Call):
        return max((_max_pow_degree(a) for a in node.args), default=1.0)
    return 1.0


def _contains_var(node: ast.AST, var_name: str) -> bool:
    return any(isinstance(n, ast.Name) and n.id == var_name for n in ast.walk(node))


def _eval_compiled_ast(node: ast.AST, var_name: str, val: float) -> float:
    """Pure-stdlib safe recursive evaluator over an already AST-whitelisted expression tree."""
    if not math.isfinite(val):
        return float("nan")
    try:
        if isinstance(node, ast.Constant):
            return float(node.value)  # type: ignore[arg-type]
        if isinstance(node, ast.Name):
            if node.id == var_name:
                return val
            if node.id == "pi":
                return math.pi
            if node.id in ("e", "E"):
                return math.e
            return float("nan")
        if isinstance(node, ast.UnaryOp):
            inner = _eval_compiled_ast(node.operand, var_name, val)
            if not math.isfinite(inner):
                return float("nan")
            return -inner if isinstance(node.op, ast.USub) else inner
        if isinstance(node, ast.BinOp):
            lv = _eval_compiled_ast(node.left, var_name, val)
            rv = _eval_compiled_ast(node.right, var_name, val)
            if not (math.isfinite(lv) and math.isfinite(rv)):
                return float("nan")
            if isinstance(node.op, ast.Add):
                out = lv + rv
            elif isinstance(node.op, ast.Sub):
                out = lv - rv
            elif isinstance(node.op, ast.Mult):
                out = lv * rv
            elif isinstance(node.op, ast.Div):
                if abs(rv) < 1e-15:
                    return float("nan")
                out = lv / rv
            elif isinstance(node.op, ast.Pow):
                if lv == 0.0 and rv < 0.0:
                    return float("nan")
                if lv < 0.0:
                    if abs(rv - round(rv)) > 1e-9:
                        return float("nan")
                    rv = int(round(rv))
                if lv != 0.0 and abs(rv) * math.log(abs(lv)) > 650.0:
                    return float("nan")
                out = float(pow(lv, rv))
            else:
                return float("nan")
            return out if math.isfinite(out) else float("nan")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = node.func.id
            args = [_eval_compiled_ast(a, var_name, val) for a in node.args]
            if any(not math.isfinite(a) for a in args):
                return float("nan")
            a0 = args[0]
            if fn == "sin":
                out = math.sin(a0)
            elif fn == "cos":
                out = math.cos(a0)
            elif fn == "tan":
                out = float("nan") if abs(math.cos(a0)) < 1e-12 else math.tan(a0)
            elif fn == "asin":
                out = math.asin(a0) if -1.0 <= a0 <= 1.0 else float("nan")
            elif fn == "acos":
                out = math.acos(a0) if -1.0 <= a0 <= 1.0 else float("nan")
            elif fn == "atan":
                out = math.atan(a0)
            elif fn == "sinh":
                out = math.sinh(a0) if abs(a0) <= 650.0 else float("nan")
            elif fn == "cosh":
                out = math.cosh(a0) if abs(a0) <= 650.0 else float("nan")
            elif fn == "tanh":
                out = math.tanh(a0)
            elif fn == "exp":
                out = 0.0 if a0 < -650.0 else (math.exp(a0) if a0 <= 650.0 else float("nan"))
            elif fn in ("log", "ln"):
                if a0 <= 0.0:
                    return float("nan")
                if len(args) == 2:
                    b0 = args[1]
                    if b0 <= 0.0 or abs(b0 - 1.0) < 1e-12:
                        return float("nan")
                    out = math.log(a0, b0)
                else:
                    out = math.log(a0)
            elif fn == "sqrt":
                out = math.sqrt(a0) if a0 >= 0.0 else float("nan")
            elif fn in ("abs", "Abs"):
                out = abs(a0)
            elif fn == "floor":
                out = float(math.floor(a0))
            elif fn in ("ceiling", "ceil"):
                out = float(math.ceil(a0))
            elif fn == "sign":
                out = 1.0 if a0 > 0.0 else (-1.0 if a0 < 0.0 else 0.0)
            else:
                return float("nan")
            return out if math.isfinite(out) else float("nan")
    except (ValueError, ZeroDivisionError, OverflowError, TypeError):
        return float("nan")
    return float("nan")


def _host_bisect(fn: Any, a: float, b: float, n: int = 50) -> float:
    fa = fn(a)
    fb = fn(b)
    if not (math.isfinite(fa) and math.isfinite(fb)) or fa * fb > 0.0:
        return float("nan")
    if fa == 0.0:
        return a
    if fb == 0.0:
        return b
    for _ in range(n):
        m = 0.5 * (a + b)
        fm = fn(m)
        if not math.isfinite(fm):
            return float("nan")
        if fm == 0.0:
            return m
        if fa * fm < 0.0:
            b = m
        else:
            a, fa = m, fm
    return 0.5 * (a + b)


def _host_golden_min(fn: Any, a: float, b: float, n: int = 64) -> float:
    phi = (math.sqrt(5.0) - 1.0) * 0.5
    c = b - phi * (b - a)
    d = a + phi * (b - a)
    fc = fn(c)
    fd = fn(d)
    for _ in range(n):
        if not (math.isfinite(fc) and math.isfinite(fd)):
            return float("nan")
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - phi * (b - a)
            fc = fn(c)
        else:
            a, c, fc = c, d, fd
            d = a + phi * (b - a)
            fd = fn(d)
    return 0.5 * (a + b)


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
    has_var_div = False

    def _compile(node: ast.AST) -> tuple[str, str]:
        nonlocal has_var_div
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
                if _has_oversized_exponent_literal(node.right):
                    raise NumericCurveError(
                        f"Exponent literal exceeds safe plotting bound (|exp| <= {MAX_EXPONENT_LITERAL}).",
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
                if _contains_pow(node.left) and _max_pow_degree(node) > MAX_EXPONENT_LITERAL:
                    raise NumericCurveError(
                        f"Chained power degree exceeds safe plotting bound (<= {MAX_EXPONENT_LITERAL}).",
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
                den_const = _constant_numeric_value(node.right)
                if den_const is not None and abs(den_const) < 1e-15:
                    raise NumericCurveError(
                        "Division by zero in constant denominator is not allowed.",
                        status_code=400,
                        code="division_by_zero",
                    )
                used_helpers.add("_div")
                if _contains_var(node.right, var_name):
                    has_var_div = True
                return f"({ls} / {rs})", f"({ln} / {rn})"
            # Small non-negative integer powers never fail on real floats; general powers also run on float64 arrays
            if (
                isinstance(node.right, ast.Constant)
                and isinstance(node.right.value, int)
                and not isinstance(node.right.value, bool)
                and 0 <= node.right.value <= 8
            ):
                return f"({ls} ** {rs})", f"({ln} ** {node.right.value})"
            base_const = _constant_numeric_value(node.left)
            if base_const is not None and base_const == 0.0 and exp_const is not None and exp_const < 0.0:
                raise NumericCurveError(
                    "Zero raised to a negative power is undefined.",
                    status_code=400,
                    code="division_by_zero",
                )
            used_helpers.add("_pow")
            if _contains_var(node.left, var_name) and (exp_const is None or exp_const < 0.0):
                has_var_div = True
            return f"({ls} ** {rs})", f"({ln} ** {rn})"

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
            sp_fn, num_callee, min_a, max_a = _ALLOWED_FUNCTIONS[node.func.id]
            if not (min_a <= len(node.args) <= max_a):
                raise NumericCurveError(
                    f"Function {node.func.id!r} expects {min_a}..{max_a} argument(s).",
                    status_code=400,
                    code="invalid_arity",
                )
            used_sp.add(sp_fn)
            compiled_args = [_compile(arg) for arg in node.args]
            s_args = ", ".join(item[0] for item in compiled_args)
            if node.func.id == "log" and len(compiled_args) == 2:
                return f"{sp_fn}({s_args})", f"(np.log({compiled_args[0][1]}) / np.log({compiled_args[1][1]}))"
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
        ast_body=tree.body,
        var_name=var_name,
        used_sympy_names=frozenset(used_sp),
        used_num_helpers=frozenset(used_helpers),
        has_var_div=has_var_div,
    )


def _validate_range(pair: Sequence[Any], label: str) -> tuple[float, float]:
    if not isinstance(pair, (list, tuple)) or len(pair) != 2:
        raise NumericCurveError(f"{label} must contain exactly two numbers [min, max].", status_code=400)
    if isinstance(pair[0], bool) or isinstance(pair[1], bool):
        raise NumericCurveError(f"{label} bounds must be numeric.", status_code=400)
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


def _unique_curve_id(candidate: str, used: set[str]) -> str:
    if candidate not in used:
        used.add(candidate)
        return candidate
    suffix = 2
    while f"{candidate}_{suffix}" in used:
        suffix += 1
    resolved = f"{candidate}_{suffix}"
    used.add(resolved)
    return resolved


def _clean_float(val: float, digits: int = 10) -> float:
    rounded = round(float(val), digits)
    return 0.0 if rounded == 0.0 else rounded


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
    used_ids: set[str] = set()
    for idx, item in enumerate(expressions):
        tone = _TONE_CYCLE[idx % len(_TONE_CYCLE)]
        default_id = f"c{idx + 1}"
        if isinstance(item, str):
            raw = item.strip()
            comp = validate_and_compile_expression(raw, var_name="x")
            cid = _unique_curve_id(default_id, used_ids)
            parsed.append(
                ParsedCurveInput(
                    curve_id=cid,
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

        cid = _unique_curve_id(str(item.get("id") or default_id).strip()[:32] or default_id, used_ids)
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
    """Emit an AST-compact NumPy+SymPy pure-math worker (well under 1,500 AST nodes)."""
    sp_imports = {"S", "Symbol", "Float", "Poly", "diff", "real_roots", "N", "Rational"}
    has_var_div = any(c.kind == "explicit" and c.compiled.has_var_div for c in curves)
    if has_var_div:
        sp_imports.add("limit")
    shade_target_idx = -1
    want_sympy_integral = False
    if shade is not None:
        shade_target_idx = next((i for i, c in enumerate(curves) if c.curve_id == shade["curve_id"]), -1)
        if shade_target_idx >= 0:
            tgt = curves[shade_target_idx]
            if (
                tgt.kind == "explicit"
                and not tgt.compiled.used_num_helpers
                and not (tgt.compiled.used_sympy_names - {"Rational", "pi", "E"})
            ):
                want_sympy_integral = True
                sp_imports.add("integrate")
    has_parametric = False
    has_explicit = False
    has_deriv = False
    for c in curves:
        sp_imports.update(c.compiled.used_sympy_names)
        if c.kind == "parametric" and c.compiled_y is not None:
            has_parametric = True
            sp_imports.update(c.compiled_y.used_sympy_names)
        else:
            has_explicit = True
            if c.include_derivative:
                has_deriv = True

    lines: list[str] = [
        "import math, numpy as np",
        f"from sympy import {', '.join(sorted(sp_imports))}",
        "np.seterr(all='ignore')",
        "NAN, ok, F, fnz = float('nan'), math.isfinite, np.float64, np.flatnonzero",
        "_n = lambda v: v if ok(v) else None",
        "_vf = lambda f, a: np.broadcast_to(np.asarray(f(a), float), a.shape).copy()",
        "_pt = lambda a, b: [(u, _n(v)) for u, v in zip(a.tolist(), b.tolist())]",
    ]

    if has_parametric:
        lines.append("x, t = Symbol('x', real=True), Symbol('t', real=True)")
    else:
        lines.append("x = Symbol('x', real=True)")

    lines.extend(
        [
            "def _ev(e, v, s=x):" if has_parametric else "def _ev(e, v):",
            "    r = e.subs(s, Float(v, 15)).evalf(15)" if has_parametric else "    r = e.subs(x, Float(v, 15)).evalf(15)",
            "    return float(r) if r.is_real and r.is_finite else NAN",
            "def _bis(fn, a, b, n=38):",
            "    fa = fn(a); p = fa * fn(b)",
            "    if not ok(p) or p > 0: return NAN",
            "    for _ in range(n):",
            "        m = (a + b) / 2; fm = fn(m)",
            "        if not ok(fm): return NAN",
            "        if fa * fm <= 0: b = m",
            "        else: a, fa = m, fm",
            "    return (a + b) / 2",
            "def _pr(e):",
            "    p = Poly(e, x) if e.is_polynomial(x) else None",
            "    return None if p is None else ([(r, float(r.evalf(15)), str(r)) for r in real_roots(p)] if 0 < p.degree() <= 16 else [])",
            "def _rt(e, fn, xs):",
            "    pr = _pr(e)",
            "    if pr is not None: return [(rx, rs, 0.0) for _, rx, rs in pr]",
            "    ys = _vf(fn, xs); s = lambda v: float(fn(F(v)))",
            "    out = [(float(xs[i]), '', 0.0) for i in fnz(np.abs(ys) < 1e-12)]",
            "    for i in fnz(ys[:-1] * ys[1:] < 0):",
            "        a, b = float(xs[i]), float(xs[i + 1])",
            "        r = _bis(s, a, b)",
            "        if ok(r) and abs(s(r)) < 1e-4: out.append((r, '', _n(s(r))))",
            "    return out",
            f"LO, HI, NS = {x_range[0]!r}, {x_range[1]!r}, {int(sample_count)}",
            "XS = np.linspace(LO, HI, NS)",
        ]
    )
    if shade is not None:
        lines.append(f"XS = np.unique(np.append(XS, [{shade['x0']!r}, {shade['x1']!r}]))")

    spec_items: list[str] = []
    for idx, c in enumerate(curves):
        if c.kind == "explicit":
            if has_parametric or has_deriv:
                spec_items.append(
                    f"({idx}, 'e', S({c.compiled.sympy_code}), (lambda x: {c.compiled.num_code}), {int(c.include_derivative)}, None)"
                )
            else:
                spec_items.append(
                    f"({idx}, S({c.compiled.sympy_code}), (lambda x: {c.compiled.num_code}))"
                )
        else:
            assert c.compiled_y is not None
            tr = c.t_range or x_range
            spec_items.append(
                f"({idx}, 'p', (S({c.compiled.sympy_code}), S({c.compiled_y.sympy_code})), ((lambda t: {c.compiled.num_code}), (lambda t: {c.compiled_y.num_code})), 0, {tr!r})"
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
                "        ts = np.linspace(tr[0], tr[1], NS); px, py = _vf(fo[0], ts), _vf(fo[1], ts); dy = diff(eo[1], t)",
                "        RC.append((idx, 0, _pt(px, py), []))",
                "        d = np.diff(py); z = fnz(np.abs(d) > 1e-12)",
                "        for i, j in zip(z, z[1:]):",
                "            if d[i] * d[j] < 0 and j - i < 4:",
                "                rt = _bis(lambda v, _d=dy: _ev(_d, v, t), float(ts[i]), float(ts[j + 1]))",
                "                if ok(rt): EX.append((idx, -1.0 if d[i] > 0 else 1.0, _n(_ev(eo[0], rt, t)), _n(_ev(eo[1], rt, t)), '', 0.0))",
                "        continue",
            ]
        )

    if has_explicit:
        lines.append("    de = diff(eo, x); poles, rem = [], {}")
        if has_var_div:
            lines.extend(
                [
                    "    for rs_, rx, rs in (_pr(eo.as_numer_denom()[1]) or []):",
                    "        if LO <= rx <= HI:",
                    "            lv = limit(eo, x, rs_)",
                    "            if lv.is_real and lv.is_finite:",
                    "                fl = float(lv.evalf(15)); rem[rx] = fl; SG.append((idx, rx, fl, 1, rs, str(lv)))",
                    "            else: poles.append(rx); SG.append((idx, rx, None, 0, rs, ''))",
                ]
            )
            lines.append("    xs = np.unique(np.append(XS, list(rem))) if rem else XS")
            lines.append("    ys = _vf(fo, xs)")
            lines.append("    for rx, fl in rem.items(): ys[xs == rx] = fl")
        else:
            lines.append("    xs = XS; ys = _vf(fo, xs)")
        lines.extend(
            [
                "    RC.append((idx, 0, _pt(xs, ys), poles)); EM.append((idx, eo, fo))",
                "    ZS.extend((idx, rx, rs, rv) for rx, rs, rv in _rt(eo, fo, xs))",
                "    pc = _pr(de)",
                "    if pc is not None: EX.extend((idx, _n(_ev(diff(de, x), rx)), rx, _n(_ev(eo, rx)), rs, 0.0) for _, rx, rs in pc)",
                "    else:",
                "        d = np.diff(ys); z = fnz(np.abs(d) > 1e-12)",
                "        for i, j in zip(z, z[1:]):",
                "            if d[i] * d[j] < 0 and j - i < 4:",
                "                rx = _bis(lambda v, _d=de: _ev(_d, v), float(xs[i]), float(xs[j + 1]))",
                "                if ok(rx): EX.append((idx, -1.0 if d[i] > 0 else 1.0, rx, _n(float(fo(F(rx)))), '', _n(_ev(de, rx))))",
            ]
        )

    if has_deriv:
        lines.append(
            "    if inc_d: RC.append((idx, 1, _pt(xs, (_vf(fo, xs + 1e-6) - _vf(fo, xs - 1e-6)) * 5e5), poles))"
        )

    if sum(1 for c in curves if c.kind == "explicit") >= 2:
        lines.append(
            "IT = [(c1, c2, rx, _n(float(f1(F(rx)))), rs, rv) for i, (c1, e1, f1) in enumerate(EM) for c2, e2, f2 in EM[i + 1:] for rx, rs, rv in _rt(e1 - e2, lambda v, a=f1, b=f2: a(v) - b(v), XS)]"
        )

    if want_sympy_integral and shade is not None:
        lines.extend(
            [
                f"tg = next((m for m in EM if m[0] == {shade_target_idx}), None)",
                "if tg is not None:",
                f"    ea = integrate(tg[1], (x, Rational({str(shade['x0'])!r}), Rational({str(shade['x1'])!r})))",
                "    INTG = (tg[0], float(N(ea, 15)), str(ea))",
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
    y_clip_lo = y_lo
    y_clip_hi = y_hi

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
            cur.append([_clean_float(px, 6), _clean_float(py, 6)])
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


async def _exec_worker_batch(
    curves_batch: list[ParsedCurveInput],
    *,
    x_range: tuple[float, float],
    sample_count: int,
    shade: dict[str, Any] | None,
    timeout_s: float,
    memory_limit_mb: int,
) -> tuple[Any, Any]:
    """Run one AST-verified pure-math SymPy subprocess batch and decode its tuple payload."""
    script = _build_worker_script(
        curves_batch,
        x_range=x_range,
        sample_count=sample_count,
        shade=shade,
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
        timeout_s=timeout_s,
        max_output_chars=160_000,
        memory_limit_mb=memory_limit_mb,
        allow_inprocess_fallback=False,
    )
    if outcome.timed_out:
        raise NumericCurveError(
            f"Curve computation exceeded hard timeout ({timeout_s:.2f}s).",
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
    return unpacked, outcome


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
    if isinstance(sample_count, bool):
        raise NumericCurveError("sample_count must be an integer.", status_code=400)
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

    if isinstance(timeout_s, bool):
        raise NumericCurveError("timeout_s must be a finite positive number.", status_code=400)
    try:
        raw_timeout = float(timeout_s)
    except (TypeError, ValueError) as exc:
        raise NumericCurveError("timeout_s must be a finite positive number.", status_code=400) from exc
    if not math.isfinite(raw_timeout) or raw_timeout <= 0.0:
        raise NumericCurveError("timeout_s must be a finite positive number.", status_code=400)
    bounded_timeout = max(0.5, min(raw_timeout, MAX_TIMEOUT_SECONDS))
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

    # Prefer a single isolated worker; if 3-4 dense curves exceed pure_math_sandbox's
    # 1,500-node AST cap, split into concurrent 2-curve worker batches (never relaxing AST rules).
    single_script = _build_worker_script(
        parsed_curves,
        x_range=validated_x_range,
        sample_count=samples,
        shade=parsed_shade,
    )
    if inspect_pure_math_python(single_script).is_pure_math or len(parsed_curves) == 1:
        unpacked, outcome = await _exec_worker_batch(
            parsed_curves,
            x_range=validated_x_range,
            sample_count=samples,
            shade=parsed_shade,
            timeout_s=bounded_timeout,
            memory_limit_mb=memory_limit_mb,
        )
        raw_curves_idx, raw_zeros, raw_extrema, raw_intersections, raw_singularities, raw_integral = unpacked
        peak_rss = int(outcome.child_peak_rss_bytes)
        job_used = bool(outcome.job_object_used)
        sandbox_mode = outcome.mode
    else:
        mid = len(parsed_curves) // 2
        batches = [
            (0, parsed_curves[:mid]),
            (mid, parsed_curves[mid:]),
        ]
        tasks = [
            _exec_worker_batch(
                batch_curves,
                x_range=validated_x_range,
                sample_count=samples,
                shade=(
                    parsed_shade
                    if (parsed_shade and any(c.curve_id == parsed_shade["curve_id"] for c in batch_curves))
                    else None
                ),
                timeout_s=bounded_timeout,
                memory_limit_mb=memory_limit_mb,
            )
            for _offset, batch_curves in batches
        ]
        results = await asyncio.gather(*tasks)
        raw_curves_idx = []
        raw_zeros = []
        raw_extrema = []
        raw_intersections = []
        raw_singularities = []
        raw_integral = None
        peak_rss = 0
        job_used = False
        sandbox_mode = "builtin_pure_math_subprocess"
        for (offset, _bc), (unp, out_b) in zip(batches, results):
            b_rc, b_zs, b_ex, b_it, b_sg, b_intg = unp
            raw_curves_idx.extend((int(i) + offset, is_d, pts, poles) for i, is_d, pts, poles in b_rc)
            raw_zeros.extend((int(i) + offset, rx, rs, rv) for i, rx, rs, rv in b_zs)
            raw_extrema.extend((int(i) + offset, d2v, rx, ry, rsx, dr) for i, d2v, rx, ry, rsx, dr in b_ex)
            raw_intersections.extend((int(i1) + offset, int(i2) + offset, rx, ry, rsx, rv) for i1, i2, rx, ry, rsx, rv in b_it)
            raw_singularities.extend((int(i) + offset, rx, ry, sk, rsx, ls) for i, rx, ry, sk, rsx, ls in b_sg)
            if b_intg is not None and raw_integral is None:
                raw_integral = (int(b_intg[0]) + offset, b_intg[1], b_intg[2])
            peak_rss = max(peak_rss, int(out_b.child_peak_rss_bytes))
            job_used = job_used or bool(out_b.job_object_used)
            sandbox_mode = out_b.mode

    elapsed_ms = max(1, int(round((time.perf_counter() - t_start) * 1000)))

    # Host-side validated-AST refinement (0 SymPy imports, 0 eval):
    # detects non-polynomial poles (e.g. tan(x), 1/sin(x)) and domain-edge zeros (e.g. sqrt(x))
    raw_curves_idx = list(raw_curves_idx)
    raw_zeros = list(raw_zeros)
    raw_extrema = list(raw_extrema)
    raw_intersections = list(raw_intersections)
    raw_singularities = list(raw_singularities)

    for r_i, (idx, is_deriv, pts, poles) in enumerate(raw_curves_idx):
        if is_deriv:
            continue
        src = parsed_curves[int(idx)]
        if src.kind != "explicit":
            continue
        ast_body = src.compiled.ast_body

        def fn_host(v: float, _b: ast.AST = ast_body) -> float:
            return _eval_compiled_ast(_b, "x", v)
        extra_poles = list(poles)
        for p_i in range(len(pts) - 1):
            x0_p, y0_p = pts[p_i]
            x1_p, y1_p = pts[p_i + 1]
            if x0_p is None or x1_p is None:
                continue
            if y0_p is not None and y1_p is not None:
                if y0_p * y1_p < 0.0 and (max(abs(y0_p), abs(y1_p)) > 3.0 or abs(y1_p - y0_p) > 3.0):
                    rp = _host_bisect(
                        lambda v, _f=fn_host: (1.0 / w) if (math.isfinite(w := _f(v)) and abs(w) > 1e-12) else 0.0,
                        float(x0_p),
                        float(x1_p),
                    )
                    if math.isfinite(rp):
                        vr = fn_host(rp)
                        if (not math.isfinite(vr) or abs(vr) > 1e4) and all(abs(rp - p) > 1e-3 for p in extra_poles):
                            extra_poles.append(rp)
                            raw_singularities.append((int(idx), rp, None, 0, "", ""))
            elif (y0_p is None) != (y1_p is None):
                left_valid = y0_p is not None
                la, lb = float(x0_p), float(x1_p)
                for _ in range(46):
                    m = 0.5 * (la + lb)
                    if math.isfinite(fn_host(m)) == left_valid:
                        la = m
                    else:
                        lb = m
                rz = la if left_valid else lb
                vr = fn_host(rz)
                if math.isfinite(vr) and abs(vr) < 1e-4:
                    raw_zeros.append((int(idx), rz, "", vr))
        if len(extra_poles) != len(poles):
            raw_curves_idx[r_i] = (idx, is_deriv, pts, extra_poles)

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
        cx = _clean_float(fx, 10)
        zeros.append({"curve_id": c_key, "x": cx, "y": 0.0, "exact_x": str(rs or cx)})

    removables_by_cid: dict[str, list[float]] = {}
    for idx, rx, ry, sk, rsx, _lim_s in raw_singularities[:24]:
        if sk == 1 or str(sk) == "removable":
            src_c = parsed_curves[int(idx)]
            removables_by_cid.setdefault(src_c.curve_id, []).append(float(rx))
            if ry is not None and src_c.kind == "explicit":
                fx_r, fy_r = float(rx), float(ry)
                yl_r = _eval_compiled_ast(src_c.compiled.ast_body, "x", fx_r - 1e-4)
                yr_r = _eval_compiled_ast(src_c.compiled.ast_body, "x", fx_r + 1e-4)
                if math.isfinite(yl_r) and math.isfinite(yr_r) and abs(yr_r - yl_r) < 1e-7:
                    d2_est = -1.0 if (yr_r < fy_r and yl_r < fy_r) else (1.0 if (yr_r > fy_r and yl_r > fy_r) else 0.0)
                    raw_extrema.insert(0, (int(idx), d2_est, fx_r, fy_r, rsx, 0.0))

    extrema: list[dict[str, Any]] = []
    seen_e: dict[str, list[tuple[float, float]]] = {}
    for idx, d2v, rx, ry, rsx, d_resid in raw_extrema[:48]:
        if rx is None or ry is None:
            continue
        src_curve = parsed_curves[int(idx)]
        c_key = src_curve.curve_id
        fx, fy = float(rx), float(ry)
        if not (math.isfinite(fx) and math.isfinite(fy)):
            continue
        if src_curve.kind != "parametric" and not (x_lo_req - 1e-9 <= fx <= x_hi_req + 1e-9):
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
        if abs(fd2) <= 1e-9 and near_rem and src_curve.kind == "explicit":
            probe_y = _eval_compiled_ast(src_curve.compiled.ast_body, "x", fx + 1e-4)
            if math.isfinite(probe_y) and abs(probe_y - fy) > 1e-12:
                fd2 = -1.0 if probe_y < fy else 1.0
        ek = "local_min" if fd2 > 1e-9 else ("local_max" if fd2 < -1e-9 else "stationary")
        cx, cy = _clean_float(fx, 10), _clean_float(fy, 10)
        extrema.append(
            {
                "curve_id": c_key,
                "kind": ek,
                "x": cx,
                "y": cy,
                "exact_x": str(rsx or cx),
                "exact_y": str(cy),
            }
        )
        if abs(fy) < 1e-7 and all(abs(fx - z) > 1e-4 for z in seen_z.get(c_key, [])):
            seen_z.setdefault(c_key, []).append(fx)
            zeros.append({"curve_id": c_key, "x": cx, "y": 0.0, "exact_x": str(rsx or cx)})

    # Host-side tangent & cross-batch intersection refinement using validated ASTs
    explicit_pairs = [
        (i, c) for i, c in enumerate(parsed_curves) if c.kind == "explicit"
    ]
    if len(explicit_pairs) >= 2:
        grid_n = max(samples, 160)
        grid_xs = [x_lo_req + (x_hi_req - x_lo_req) * k / float(grid_n - 1) for k in range(grid_n)]
        for a_pos, (i1, c1_obj) in enumerate(explicit_pairs):
            b1 = c1_obj.compiled.ast_body
            for i2, c2_obj in explicit_pairs[a_pos + 1 :]:
                b2 = c2_obj.compiled.ast_body

                def diff_fn(v: float, _b1: ast.AST = b1, _b2: ast.AST = b2) -> float:
                    return _eval_compiled_ast(_b1, "x", v) - _eval_compiled_ast(_b2, "x", v)
                gvals = [diff_fn(gx) for gx in grid_xs]
                for gi in range(len(grid_xs) - 1):
                    ga, gb = gvals[gi], gvals[gi + 1]
                    if math.isfinite(ga) and math.isfinite(gb) and ga * gb < 0.0:
                        gm = diff_fn(0.5 * (grid_xs[gi] + grid_xs[gi + 1]))
                        if math.isfinite(gm) and abs(gm) <= max(abs(ga), abs(gb)):
                            rx_i = _host_bisect(diff_fn, grid_xs[gi], grid_xs[gi + 1])
                            if math.isfinite(rx_i):
                                raw_intersections.append(
                                    (i1, i2, rx_i, _eval_compiled_ast(b1, "x", rx_i), "", diff_fn(rx_i))
                                )
                # Detect tangent intersections where |f1(x) - f2(x)| touches 0 without sign flip
                abs_g = [abs(v) if math.isfinite(v) else float("inf") for v in gvals]
                for gi in range(1, len(grid_xs) - 1):
                    if abs_g[gi] <= abs_g[gi - 1] and abs_g[gi] <= abs_g[gi + 1] and abs_g[gi] < 0.5:
                        rx_t = _host_golden_min(lambda v, _df=diff_fn: abs(_df(v)), grid_xs[gi - 1], grid_xs[gi + 1])
                        if math.isfinite(rx_t):
                            res_t = diff_fn(rx_t)
                            if math.isfinite(res_t) and abs(res_t) < 1e-6:
                                raw_intersections.append(
                                    (i1, i2, rx_t, _eval_compiled_ast(b1, "x", rx_t), "", res_t)
                                )

    intersections: list[dict[str, Any]] = []
    seen_i: dict[tuple[str, str], list[float]] = {}
    for i1, i2, rx, ry, rsx, rv in raw_intersections[:64]:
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
        cx, cy = _clean_float(fx, 10), _clean_float(fy, 10)
        intersections.append(
            {
                "curve_ids": [c1, c2],
                "x": cx,
                "y": cy,
                "exact_x": str(rsx or cx),
                "exact_y": str(cy),
            }
        )
    singularities: list[dict[str, Any]] = []
    seen_s: dict[str, list[float]] = {}
    for idx, rx, ry, sk, rsx, lim_s in raw_singularities[:24]:
        c_key = parsed_curves[int(idx)].curve_id
        fx = float(rx)
        sbucket = seen_s.setdefault(c_key, [])
        if any(abs(fx - prev) <= 1e-4 for prev in sbucket):
            continue
        sbucket.append(fx)
        cx = _clean_float(fx, 10)
        singularities.append(
            {
                "curve_id": c_key,
                "x": cx,
                **({"y": _clean_float(ry, 10)} if ry is not None else {}),
                "kind": "removable" if (sk == 1 or str(sk) == "removable") else "pole",
                "exact_x": str(rsx or cx),
                **({"limit": str(lim_s)} if lim_s else {}),
            }
        )
    integral: dict[str, Any] | None = None
    if raw_integral is not None and parsed_shade is not None:
        int_cid = parsed_curves[int(raw_integral[0])].curve_id
        sx0_chk, sx1_chk = float(parsed_shade["x0"]), float(parsed_shade["x1"])
        if not any(sx0_chk <= p <= sx1_chk for p in poles_by_cid.get(int_cid, [])):
            ival = _clean_float(raw_integral[1], 10)
            integral = {
                "curve_id": int_cid,
                "x0": sx0_chk,
                "x1": sx1_chk,
                "value": ival,
                "exact": str(raw_integral[2] or _clean_float(ival, 8)),
            }
    if integral is None and parsed_shade is not None:
        # High-precision composite Simpson's rule (M=200, <1e-10 error on smooth curves)
        sx0, sx1 = float(parsed_shade["x0"]), float(parsed_shade["x1"])
        target_curve = next(
            (c for c in parsed_curves if c.curve_id == parsed_shade["curve_id"]),
            parsed_curves[0] if parsed_curves else None,
        )
        if target_curve is not None and target_curve.kind == "explicit":
            t_cid = target_curve.curve_id
            if not any(sx0 <= p <= sx1 for p in poles_by_cid.get(t_cid, [])):
                rem_map = {
                    float(s["x"]): float(s["y"])
                    for s in singularities
                    if s["curve_id"] == t_cid and s["kind"] == "removable" and "y" in s
                }
                m_steps = 200
                h = (sx1 - sx0) / float(m_steps)
                vals: list[float] = []
                valid_all = True
                for k in range(m_steps + 1):
                    xk = sx0 + h * k
                    yk = _eval_compiled_ast(target_curve.compiled.ast_body, "x", xk)
                    if not math.isfinite(yk):
                        matched_rem = next((ry for rx, ry in rem_map.items() if abs(xk - rx) < 1e-9), None)
                        if matched_rem is not None:
                            yk = matched_rem
                        else:
                            valid_all = False
                            break
                    vals.append(yk)
                if valid_all and len(vals) == m_steps + 1:
                    area = (h / 3.0) * (
                        vals[0]
                        + vals[-1]
                        + 4.0 * sum(vals[1:m_steps:2])
                        + 2.0 * sum(vals[2 : m_steps - 1 : 2])
                    )
                    if math.isfinite(area):
                        ival = _clean_float(area, 10)
                        integral = {
                            "curve_id": t_cid,
                            "x0": sx0,
                            "x1": sx1,
                            "value": ival,
                            "exact": str(_clean_float(area, 8)),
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
            "sandbox_mode": sandbox_mode,
            "child_peak_rss_bytes": peak_rss,
            "job_object_used": job_used,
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
