"""Isolated AST-whitelisted SymPy verification sandbox for Formula Anatomy Cards.

Hard invariants:
- ZERO top-level ``import sympy`` (SymPy is imported ONLY inside the isolated
  ``sys.executable -I`` child process).
- ZERO ``eval`` / ``exec`` / ``sympify`` on untrusted input: every candidate
  expression is validated against a strict Python AST whitelist BEFORE SymPy
  node construction, both on the host and inside the child process.
- Bounded concurrency (``BoundedSemaphore(4)``) and hard subprocess timeout
  (``<= 4.0s``) so complex symbolic inputs can never wedge the API worker.
"""

from __future__ import annotations

import ast
import json
import keyword
import logging
import math
import re
import subprocess
import sys
import threading
import time
from typing import Any, Literal

from .schemas import (
    FormulaDerivationStep,
    FormulaSympyVerification,
    SympyCheckDetail,
)
from .tokenizer import normalize_formula_latex

logger = logging.getLogger(__name__)

MAX_EXPR_LENGTH = 360
SUBPROCESS_TIMEOUT_SECONDS = 4.0
_WORKERS = threading.BoundedSemaphore(4)

_ALLOWED_CALLS: frozenset[str] = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "asin",
        "acos",
        "atan",
        "sinh",
        "cosh",
        "tanh",
        "sqrt",
        "abs",
        "Abs",
        "log",
        "ln",
        "exp",
        "Rational",
        "diff",
        "integrate",
    }
)

_FORBIDDEN_NAMES: frozenset[str] = frozenset(
    set(keyword.kwlist)
    | {
        "import",
        "__import__",
        "eval",
        "exec",
        "open",
        "os",
        "sys",
        "builtins",
        "__builtins__",
        "globals",
        "locals",
        "compile",
        "input",
        "breakpoint",
        "getattr",
        "setattr",
        "delattr",
        "type",
        "object",
        "True",
        "False",
        "None",
    }
)

_GREEK_TO_ASCII: dict[str, str] = {
    r"\alpha": "alpha",
    r"\beta": "beta",
    r"\gamma": "gamma",
    r"\delta": "delta",
    r"\epsilon": "epsilon",
    r"\varepsilon": "varepsilon",
    r"\zeta": "zeta",
    r"\eta": "eta",
    r"\theta": "theta",
    r"\vartheta": "theta",
    r"\iota": "iota",
    r"\kappa": "kappa",
    r"\lambda": "lam",
    r"\mu": "mu",
    r"\nu": "nu",
    r"\xi": "xi",
    r"\pi": "pi",
    r"\rho": "rho",
    r"\sigma": "sigma",
    r"\tau": "tau",
    r"\upsilon": "upsilon",
    r"\phi": "phi",
    r"\varphi": "phi",
    r"\chi": "chi",
    r"\psi": "psi",
    r"\omega": "omega",
    r"\Gamma": "Gamma",
    r"\Delta": "Delta",
    r"\Theta": "Theta",
    r"\Lambda": "Lam",
    r"\Sigma": "Sigma",
    r"\Phi": "Phi",
    r"\Psi": "Psi",
    r"\Omega": "Omega",
    r"\infty": "oo",
}

# SI base dimensional vectors: (M, L, T, I, Theta)
_SI_DIM_VECTORS: dict[str, tuple[int, int, int, int, int]] = {
    "F": (1, 1, -2, 0, 0),
    "m": (1, 0, 0, 0, 0),
    "a": (0, 1, -2, 0, 0),
    "v": (0, 1, -1, 0, 0),
    "c": (0, 1, -1, 0, 0),
    "E": (1, 2, -2, 0, 0),
    "K": (1, 2, -2, 0, 0),
    "W": (1, 2, -2, 0, 0),
    "p": (1, 1, -1, 0, 0),
    "t": (0, 0, 1, 0, 0),
    "tau": (0, 0, 1, 0, 0),
    "omega": (0, 0, -1, 0, 0),
    "f": (0, 0, -1, 0, 0),
    "V": (1, 2, -3, -1, 0),
    "I": (0, 0, 0, 1, 0),
    "R": (1, 2, -3, -2, 0),
    "C": (-1, -2, 4, 2, 0),
    "L": (1, 2, -2, -2, 0),
    "q": (0, 0, 1, 1, 0),
    "g": (0, 1, -2, 0, 0),
    "h": (0, 1, 0, 0, 0),
    "x": (0, 1, 0, 0, 0),
    "r": (0, 1, 0, 0, 0),
}

_DIM_NAMES = ("M", "L", "T", "I", "Θ")
_DIM_MISMATCH: tuple[int, int, int, int, int] = (999, 999, 999, 999, 999)


def _format_dim_vector(vec: tuple[int, int, int, int, int]) -> str:
    parts = []
    for name, exp in zip(_DIM_NAMES, vec):
        if exp == 0:
            continue
        parts.append(name if exp == 1 else f"{name}^{exp}")
    return " · ".join(parts) if parts else "1 (dimensionless)"


def _infer_ast_dim(node: ast.AST) -> tuple[int, int, int, int, int] | None:
    if isinstance(node, ast.Expression):
        return _infer_ast_dim(node.body)
    if isinstance(node, ast.Constant):
        return (0, 0, 0, 0, 0) if isinstance(node.value, (int, float)) else None
    if isinstance(node, ast.Name):
        if node.id in ("pi", "E_const", "I_unit"):
            return (0, 0, 0, 0, 0)
        return _SI_DIM_VECTORS.get(node.id)
    if isinstance(node, ast.UnaryOp):
        return _infer_ast_dim(node.operand)
    if isinstance(node, ast.BinOp):
        left = _infer_ast_dim(node.left)
        right = _infer_ast_dim(node.right)
        if left == _DIM_MISMATCH or right == _DIM_MISMATCH:
            return _DIM_MISMATCH
        if left is None or right is None:
            return None
        if isinstance(node.op, (ast.Add, ast.Sub)):
            return left if left == right else _DIM_MISMATCH
        if isinstance(node.op, ast.Mult):
            return tuple(a + b for a, b in zip(left, right))  # type: ignore[return-value]
        if isinstance(node.op, ast.Div):
            return tuple(a - b for a, b in zip(left, right))  # type: ignore[return-value]
        if isinstance(node.op, ast.Pow):
            if right != (0, 0, 0, 0, 0):
                return _DIM_MISMATCH
            if isinstance(node.right, ast.Constant) and isinstance(node.right.value, int):
                n = int(node.right.value)
                return tuple(a * n for a in left)  # type: ignore[return-value]
            return None
    return None


def _check_si_dimensional_consistency(
    lhs_py: str,
    rhs_py: str,
    *,
    locale: Literal["zh", "en"],
) -> SympyCheckDetail | None:
    """Check SI dimensional balance when both sides contain known physical/signal quantities."""
    try:
        lt = ast.parse(lhs_py, mode="eval")
        rt = ast.parse(rhs_py, mode="eval")
    except SyntaxError:
        return None
    lhs_names = {n.id for n in ast.walk(lt) if isinstance(n, ast.Name)}
    rhs_names = {n.id for n in ast.walk(rt) if isinstance(n, ast.Name)}
    all_names = lhs_names | rhs_names
    # Dummy variables and powers in calculus expressions do not carry SI
    # units by name. Unit inference does not model the differential either.
    if {"integrate", "diff"} & all_names:
        return None

    # Special case: transfer function H(j*omega) = ... => RHS must be dimensionally consistent & dimensionless
    if lhs_py == "H_resp":
        dim_r = _infer_ast_dim(rt)
        if dim_r == _DIM_MISMATCH:
            return SympyCheckDetail(
                kind="dimensional",
                passed=False,
                label="量纲一致性检验" if locale == "zh" else "Dimensional Consistency",
                detail=(
                    "量纲不匹配：传递函数右端存在不同量纲的项直接相加减（请检查是否遗漏时间常数或电容/电感项）。"
                    if locale == "zh"
                    else "Dimensional mismatch: transfer function RHS adds/subtracts terms with incompatible SI dimensions."
                ),
            )
        if dim_r == (0, 0, 0, 0, 0):
            if {"omega", "R", "C"}.issubset(rhs_names):
                detail = (
                    "ω·R·C 量纲为 T⁻¹·Ω·F = 1（无量纲），传递函数量纲完全一致。"
                    if locale == "zh"
                    else "ω·R·C has dimension T⁻¹·Ω·F = 1 (dimensionless); transfer function is dimensionally consistent."
                )
            elif {"omega", "L", "R"}.issubset(rhs_names):
                detail = (
                    "ω·L/R 量纲为 T⁻¹·H/Ω = 1（无量纲），传递函数量纲完全一致。"
                    if locale == "zh"
                    else "ω·L/R has dimension T⁻¹·H/Ω = 1 (dimensionless); transfer function is dimensionally consistent."
                )
            elif {"omega", "tau"}.issubset(rhs_names):
                detail = (
                    "ω·τ 量纲为 T⁻¹·T = 1（无量纲），传递函数量纲完全一致。"
                    if locale == "zh"
                    else "ω·τ has dimension T⁻¹·T = 1 (dimensionless); transfer function is dimensionally consistent."
                )
            else:
                detail = (
                    "传递函数右端各项均为无量纲，SI 量纲完全一致。"
                    if locale == "zh"
                    else "All terms on the transfer function RHS are dimensionless; SI dimensions are consistent."
                )
            return SympyCheckDetail(
                kind="dimensional",
                passed=True,
                label="量纲一致性检验" if locale == "zh" else "Dimensional Consistency",
                detail=detail,
            )
        return None

    # Require unambiguous physics/circuit variable pairings so pure geometry formulas
    # like C = 2πr (circumference) or V = (4/3)πr³ (volume) are NEVER misread as Farads/Volts.
    circuit_vars = {"V", "I", "R", "C", "L", "q", "omega", "tau"}
    mechanics_vars = {"F", "m", "a", "v", "c", "E", "K", "W", "p", "g", "t"}
    mechanics_anchors = {"F", "m", "E", "c", "K", "W", "p"}
    has_circuit_context = len(all_names & circuit_vars) >= 2
    has_mechanics_context = len(all_names & mechanics_vars) >= 2 and bool(
        all_names & mechanics_anchors
    )
    if not (has_circuit_context or has_mechanics_context):
        return None
    # Reject generic math variables like 'a' unless paired with m/F/v/t
    if "a" in all_names and not (all_names & {"F", "m", "v", "t"}):
        return None

    dim_l = _infer_ast_dim(lt)
    dim_r = _infer_ast_dim(rt)
    if dim_l == _DIM_MISMATCH or dim_r == _DIM_MISMATCH:
        return SympyCheckDetail(
            kind="dimensional",
            passed=False,
            label="量纲一致性检验" if locale == "zh" else "Dimensional Consistency",
            detail=(
                "量纲不匹配：公式同侧存在不同 SI 量纲的项直接相加减（或有量纲指数）。"
                if locale == "zh"
                else "Dimensional mismatch: terms with incompatible SI dimensions are added/subtracted (or raised to a dimensional exponent)."
            ),
        )
    if dim_l is None or dim_r is None:
        return None
    if dim_l == (0, 0, 0, 0, 0) and dim_r == (0, 0, 0, 0, 0):
        return None
    matched = dim_l == dim_r
    fmt_l = _format_dim_vector(dim_l)
    fmt_r = _format_dim_vector(dim_r)
    if locale == "zh":
        detail = (
            f"左右两端 SI 量纲一致：[{fmt_l}] = [{fmt_r}]。"
            if matched
            else f"量纲不匹配：左端 [{fmt_l}] ≠ 右端 [{fmt_r}]。"
        )
        label = "量纲一致性检验"
    else:
        detail = (
            f"SI dimensions match on both sides: [{fmt_l}] = [{fmt_r}]."
            if matched
            else f"Dimensional mismatch: LHS [{fmt_l}] ≠ RHS [{fmt_r}]."
        )
        label = "Dimensional Consistency"
    return SympyCheckDetail(kind="dimensional", passed=matched, label=label, detail=detail)


def _contains_pow(node: ast.AST) -> bool:
    return any(isinstance(ch, ast.Pow) for ch in ast.walk(node))


def _eval_simple_bound(node: ast.AST) -> float | None:
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    ):
        v = float(node.value)
        return v if math.isfinite(v) else None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        inner = _eval_simple_bound(node.operand)
        if inner is None:
            return None
        return inner if isinstance(node.op, ast.UAdd) else -inner
    if isinstance(node, ast.BinOp):
        left = _eval_simple_bound(node.left)
        right = _eval_simple_bound(node.right)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Div) and right != 0:
            return left / right
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
    return None


def _bounded_notation(raw: str, limit: int) -> bool:
    if not raw or len(raw) > limit:
        return False
    closing = {"(": ")", "[": "]", "{": "}"}
    stack = []
    for token in raw:
        if token in closing:
            stack.append(closing[token])
            if len(stack) > 24:
                return False
        elif token in ")]}" and (not stack or stack.pop() != token):
            return False
    return not stack


def _safe_numeric_syntax(raw: str, tree: ast.Expression) -> bool:
    """Check discarded source tokens and bound AST depth before recursion."""
    if not raw.isascii() or "#" in raw or "\\" in raw:
        return False
    stack = [(tree, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > 24:
            return False
        if isinstance(node, ast.Constant):
            literal = ast.get_source_segment(raw, node) or ""
            matched = re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE]([+-]?\d+))?", literal)
            if not matched or (matched[1] and abs(int(matched[1])) > 300):
                return False
            if type(node.value) not in (int, float) or abs(node.value) > 1e12:
                return False
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    return True


def _is_variable(node: ast.AST) -> bool:
    return isinstance(node, ast.Name) and node.id not in {"pi", "oo", "E_const", "I_unit"}


def _infinite_bound(node: ast.AST) -> bool:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        node = node.operand
    return isinstance(node, ast.Name) and node.id == "oo"


def validate_formula_ast(expr: str) -> tuple[bool, str]:
    """Strictly validate *expr* against a pure-math Python AST whitelist."""
    raw = str(expr or "").strip()
    if not raw:
        return False, "empty_expr"
    if not _bounded_notation(raw, MAX_EXPR_LENGTH):
        return False, "expr_too_long"
    try:
        tree = ast.parse(raw, mode="eval")
    except (SyntaxError, RecursionError, ValueError, OverflowError):
        return False, "syntax_error"
    if not _safe_numeric_syntax(raw, tree):
        return False, "invalid_source"

    node_count = 0

    def _visit(node: ast.AST, pow_depth: int = 0) -> tuple[bool, str]:
        nonlocal node_count
        node_count += 1
        if node_count > 160:
            return False, "ast_too_complex"
        if isinstance(node, ast.Expression):
            return _visit(node.body, pow_depth)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                return False, "forbidden_constant"
            v = float(node.value)
            if not math.isfinite(v) or abs(v) > 1e12:
                return False, "constant_out_of_range"
            return True, "ok"
        if isinstance(node, ast.Name):
            ident = node.id
            if (
                not ident
                or ident.startswith("_")
                or "__" in ident
                or ident == "oo"
                or ident in _FORBIDDEN_NAMES
                or not ident.replace("_", "").isalnum()
            ):
                return False, "forbidden_name"
            return True, "ok"
        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, (ast.UAdd, ast.USub)):
                return False, "forbidden_unary_op"
            return _visit(node.operand, pow_depth)
        if isinstance(node, ast.BinOp):
            if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
                return False, "forbidden_bin_op"
            if isinstance(node.op, ast.Div) and _eval_simple_bound(node.right) == 0:
                return False, "zero_divisor"
            if isinstance(node.op, ast.Pow):
                if pow_depth >= 3 or _contains_pow(node.right):
                    return False, "nested_pow_tower"
                rb = _eval_simple_bound(node.right)
                if rb is None:
                    # Retain powers with symbolic parameters (n-1, -n, etc.).
                    if not any(isinstance(part, ast.Name) for part in ast.walk(node.right)) or any(
                        isinstance(part, ast.Call) for part in ast.walk(node.right)
                    ):
                        return False, "unsafe_exponent_form"
                else:
                    if abs(rb) > 50 or (pow_depth and abs(rb) > 10):
                        return False, "exponent_too_large"
                    if rb <= 0 and _eval_simple_bound(node.left) == 0:
                        return False, "undefined_zero_power"
                pow_depth += 1
            ok_l, lr = _visit(node.left, pow_depth)
            if not ok_l:
                return False, lr
            return _visit(node.right, pow_depth)
        if isinstance(node, ast.Call):
            if node.keywords:
                return False, "forbidden_call_keywords"
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_CALLS:
                return False, "forbidden_call_target"
            fn = node.func.id
            if fn == "diff":
                if len(node.args) not in (2, 3) or not _is_variable(node.args[1]):
                    return False, "invalid_derivative"
                if len(node.args) == 3:
                    order = node.args[2]
                    if (
                        not isinstance(order, ast.Constant)
                        or type(order.value) is not int
                        or not 1 <= order.value <= 8
                    ):
                        return False, "invalid_derivative_order"
            elif fn == "integrate":
                if len(node.args) != 2 or not isinstance(node.args[1], ast.Tuple):
                    return False, "invalid_integral_bounds"
                bounds = node.args[1].elts
                if len(bounds) != 3 or not _is_variable(bounds[0]):
                    return False, "invalid_integral_bounds"
                # Tuples and infinities only describe limits, never arithmetic operands.
                for part in [
                    node.args[0],
                    bounds[0],
                    *(v for v in bounds[1:] if not _infinite_bound(v)),
                ]:
                    ok, reason = _visit(part, pow_depth)
                    if not ok:
                        return False, reason
                return True, "ok"
            elif not 1 <= len(node.args) <= (2 if fn in {"log", "ln", "Rational"} else 1):
                return False, "invalid_arg_count"
            arg = _eval_simple_bound(node.args[0])
            if arg is not None:
                if (fn in {"log", "ln"} and arg <= 0) or (fn == "sqrt" and arg < 0):
                    return False, "invalid_real_domain"
                if fn in {"exp", "sinh", "cosh", "tanh"} and abs(arg) > 300:
                    return False, "exponent_too_large"
            if fn in {"log", "ln", "Rational"} and len(node.args) == 2:
                other = _eval_simple_bound(node.args[1])
                if other == 0 or (
                    fn in {"log", "ln"} and other is not None and (other < 0 or other == 1)
                ):
                    return False, "invalid_denominator_or_base"
            for arg in node.args:
                ok_a, ar = _visit(arg, pow_depth)
                if not ok_a:
                    return False, ar
            return True, "ok"
        return False, f"forbidden_ast_node:{type(node).__name__}"

    return _visit(tree, 0)


def _read_braced(text: str, pos: int) -> tuple[str, int] | None:
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if pos >= n:
        return None
    if text[pos] == "{":
        depth = 0
        start = pos + 1
        i = pos
        while i < n:
            ch = text[i]
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start:i], i + 1
            i += 1
        return None
    # Single backslash command like \pi or \infty
    if text[pos] == "\\":
        m = re.match(r"\\[A-Za-z]+", text[pos:])
        if m:
            return m.group(0), pos + len(m.group(0))
    return text[pos], pos + 1


def _split_top_level_equals(latex: str) -> list[str]:
    """Split on top-level `=` (never splitting inside `{...}`, `\\sum_{i=1}`, or `<=`/`>=`)."""
    parts: list[str] = []
    depth_brace = 0
    depth_paren = 0
    start = 0
    i = 0
    n = len(latex)
    while i < n:
        ch = latex[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth_brace += 1
        elif ch == "}" and depth_brace > 0:
            depth_brace -= 1
        elif ch == "(":
            depth_paren += 1
        elif ch == ")" and depth_paren > 0:
            depth_paren -= 1
        elif ch == "=" and depth_brace == 0 and depth_paren == 0:
            prev_ch = latex[i - 1] if i > 0 else ""
            next_ch = latex[i + 1] if i + 1 < n else ""
            if prev_ch not in ("<", ">", "!", ":") and next_ch != "=":
                parts.append(latex[start:i].strip())
                start = i + 1
        i += 1
    parts.append(latex[start:].strip())
    return [p for p in parts if p]


def _try_expand_definite_integral(expr: str) -> str:
    """Convert `\\int_a^b body dx` (supporting `\\limits`, nested braces, no space after bounds, `^b_a`) to `integrate(...)`."""
    s = expr.strip()
    m_head = re.match(r"^\\int(?:\s*\\limits)?\s*", s)
    if not m_head:
        return expr
    pos = m_head.end()
    lo: str | None = None
    hi: str | None = None
    for _ in range(2):
        while pos < len(s) and s[pos].isspace():
            pos += 1
        if pos >= len(s) or s[pos] not in ("_", "^"):
            break
        marker = s[pos]
        arg = _read_braced(s, pos + 1)
        if arg is None:
            return expr
        bound_val, pos = arg
        if marker == "_" and lo is None:
            lo = bound_val.strip()
        elif marker == "^" and hi is None:
            hi = bound_val.strip()
        else:
            return expr
    if lo is None or hi is None:
        return expr
    rest = s[pos:].strip()
    m_diff = re.search(
        r"(?:\\[,;:!]\s*|\s+)(?:\\mathrm\{d\}|d)\s*([A-Za-z])\s*$",
        rest,
    )
    if not m_diff:
        # Also allow tight differential directly after variable/paren, e.g. `x^2dx`
        m_diff = re.search(r"(?<![A-Za-z\\])d([A-Za-z])\s*$", rest)
    if not m_diff:
        return expr
    body = rest[: m_diff.start()].strip()
    var = m_diff.group(1)
    if not body:
        return expr
    # Only convert when integrand has no abstract user function call like f(x) or x(t)
    # (allow known elementary calls like \sin(x), \cos(x), \exp(x), \ln(x), \sqrt{x}).
    abstract_fn = re.search(r"(?<![A-Za-z\\])([A-Za-z])'?\s*\(", body)
    if abstract_fn:
        return expr
    return f"integrate(({body}), ({var}, ({lo}), ({hi})))"


def _read_balanced_delim(
    text: str, pos: int, open_ch: str, close_ch: str
) -> tuple[str, int] | None:
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if pos >= n or text[pos] != open_ch:
        return None
    depth = 0
    start = pos + 1
    i = pos
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:i], i + 1
        i += 1
    return None


def _expand_derivative_operators(s: str) -> str:
    """Expand `\\frac{d}{dx}(...)`, `\\frac{d^n}{dx^n}(...)`, `[...]`, or leading `\\frac{d}{dx} expr` into `diff((expr), x[, n])`."""
    out = s
    deriv_re = re.compile(
        r"\\(?:d|t)?frac\s*\{\s*d(?:\s*\^\s*(?:\{\s*(\d+)\s*\}|(\d+)))?\s*\}\s*\{\s*d\s*([A-Za-z])(?:\s*\^\s*(?:\{\s*(\d+)\s*\}|(\d+)))?\s*\}"
    )
    for _ in range(8):
        m = deriv_re.search(out)
        if not m:
            break
        order_num = m.group(1) or m.group(2)
        order_den = m.group(4) or m.group(5)
        if order_num and order_den and order_num != order_den:
            break
        if (order_num and not order_den) or (order_den and not order_num):
            break
        order = int(order_num) if order_num else 1
        if not (1 <= order <= 6):
            break
        var = m.group(3)
        pos = m.end()
        while pos < len(out) and out[pos].isspace():
            pos += 1
        body: str | None = None
        end_p = pos
        if pos < len(out) and out[pos] == "(":
            res = _read_balanced_delim(out, pos, "(", ")")
            if res is not None:
                body, end_p = res
        elif pos < len(out) and out[pos] == "[":
            res = _read_balanced_delim(out, pos, "[", "]")
            if res is not None:
                body, end_p = res
        elif pos < len(out) and out[pos] == "{":
            res = _read_braced(out, pos)
            if res is not None:
                body, end_p = res
        elif m.start() == 0 and pos < len(out):
            body = out[pos:].strip()
            end_p = len(out)
        if not body or not body.strip():
            break
        call = f"diff(({body}), {var})" if order == 1 else f"diff(({body}), {var}, {order})"
        out = out[: m.start()] + f" {call} " + out[end_p:]
    return out


def _expand_latex_frac_sqrt_calculus(s: str) -> str:
    out = s

    # Expand \frac{d}{dx}(...) / \frac{d}{dx}[...] / leading \frac{d}{dx} ... -> diff(..., x)
    out = _expand_derivative_operators(out)

    # Expand simple definite integral \int_{a}^{b} body \, dx -> integrate(body, (x, a, b))
    out = _try_expand_definite_integral(out)

    # Expand \frac{a}{b} iteratively
    for _ in range(14):
        m = re.search(r"\\(?:d|t)?frac(?![A-Za-z])", out)
        if not m:
            break
        a1 = _read_braced(out, m.end())
        if a1 is None:
            break
        num, p1 = a1
        a2 = _read_braced(out, p1)
        if a2 is None:
            break
        den, p2 = a2
        out = out[: m.start()] + f" (({num})/({den})) " + out[p2:]

    # Expand \sqrt{body} (with leading/trailing spaces so `\sigma\sqrt{2\pi}` never glues into `\sigmasqrt`)
    for _ in range(12):
        m = re.search(r"\\sqrt(?![A-Za-z])", out)
        if not m:
            break
        pos = m.end()
        while pos < len(out) and out[pos].isspace():
            pos += 1
        if pos < len(out) and out[pos] == "[":
            close = out.find("]", pos + 1)
            if close != -1:
                root_n = out[pos + 1 : close].strip()
                arg = _read_braced(out, close + 1)
                if arg is not None and root_n:
                    body, end_p = arg
                    out = out[: m.start()] + f" (({body})**(1/({root_n}))) " + out[end_p:]
                    continue
        arg = _read_braced(out, pos)
        if arg is None:
            break
        body, end_p = arg
        out = out[: m.start()] + f" sqrt({body}) " + out[end_p:]

    return out


_KNOWN_FUNCS_ALT = "|".join(sorted(_ALLOWED_CALLS, key=len, reverse=True))


def latex_side_to_python(segment: str) -> str:
    """Translate a single LaTeX expression side into AST-safe Python math."""
    if not _bounded_notation(str(segment or ""), MAX_EXPR_LENGTH * 4):
        return ""
    s = normalize_formula_latex(segment)
    if not s:
        return ""

    # Map probability expressions P(A|B), P(B|A), P(A), P(B) to clean space-separated symbols
    s = re.sub(
        r"(?<![A-Za-z\\])P\s*\(\s*([A-Za-z0-9]+)\s*\|\s*([A-Za-z0-9]+)\s*\)",
        r" P_\1_given_\2 ",
        s,
    )
    s = re.sub(
        r"(?<![A-Za-z\\])P\s*\(\s*([A-Za-z0-9]+)\s*\)",
        r" P_\1 ",
        s,
    )
    # Map common transfer function / PDF function-definition LHS names
    if re.fullmatch(r"H\s*\(\s*(?:j\\omega|\\omega|s)\s*\)", s):
        return "H_resp"
    if re.fullmatch(r"[A-Za-z]\s*\(\s*[A-Za-z\\]+\s*\)", s):
        return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")

    # Unwrap styling commands like \mathbf{A} -> A, \vec{F} -> F
    for _ in range(3):
        s = re.sub(
            r"\\(?:mathbf|vec|boldsymbol|mathrm|mathit|hat|bar|tilde)\{([A-Za-z0-9_]+)\}", r"\1", s
        )

    # Strip spacing & sizing commands
    s = re.sub(
        r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr|Biggl|Biggr|big|Big|bigg|Bigg|"
        r"displaystyle|textstyle|scriptstyle|limits|quad|qquad|[,;:! ])",
        " ",
        s,
    )
    s = s.replace(r"\cdot", "*").replace(r"\times", "*").replace(r"\div", "/")
    s = s.replace("×", "*").replace("·", "*").replace("÷", "/").replace("−", "-").replace("－", "-")

    # Handle \sin^2 x, \cos^2(x) -> (sin(x))**2 (always pad spaces so `\pi\sin(x)` never glues into `\pisin`)
    for fn in ("sin", "cos", "tan", "sinh", "cosh", "tanh"):
        s = re.sub(
            rf"\\{fn}\s*\^\s*(\{{[^{{}}]+\}}|\d+)\s*(\([^()]+\)|\\[A-Za-z]+|[A-Za-z])",
            lambda m, f=fn: f" ({f}({m.group(2)}))**({m.group(1).strip('{}')}) ",
            s,
        )
        s = re.sub(
            rf"\\{fn}(?![A-Za-z])\s+(?!\()(\\[A-Za-z]+|[A-Za-z])(?![A-Za-z0-9_])",
            lambda m, f=fn: f" {f}({m.group(1)}) ",
            s,
        )
        s = re.sub(rf"\\{fn}(?![A-Za-z])", f" {fn} ", s)

    for fn in ("asin", "acos", "atan", "exp", "ln", "log"):
        s = re.sub(rf"\\{fn}(?![A-Za-z])", f" {fn} ", s)

    s = _expand_latex_frac_sqrt_calculus(s)

    # Map Greek letters & \infty
    for cmd, ascii_name in _GREEK_TO_ASCII.items():
        s = re.sub(re.escape(cmd) + r"(?![A-Za-z])", f" {ascii_name} ", s)

    # Re-attach subscripts separated by Greek/token padding (e.g. `\varepsilon_0` -> `varepsilon_0`)
    s = re.sub(r"\b([A-Za-z]+)\s+(_(?:\{[A-Za-z0-9]+\}|[A-Za-z0-9]+))", r"\1\2", s)

    # Convert e^{...} or unbraced e^-x / e^x -> exp(...) (including after coefficients like `2e^x` or `2e^0`)
    for _ in range(8):
        m = re.search(r"(?<![A-Za-z_])e\s*\^\s*", s)
        if not m:
            break
        pos = m.end()
        if pos < len(s) and s[pos] in ("+", "-") and pos + 1 < len(s) and s[pos + 1] != "{":
            sign = s[pos]
            arg = _read_braced(s, pos + 1)
            if arg is None:
                break
            body_inner, end_p = arg
            body = f"{sign}{body_inner}"
        else:
            arg = _read_braced(s, pos)
            if arg is None:
                break
            body, end_p = arg
        prefix = "*" if (m.start() > 0 and s[m.start() - 1].isdigit()) else ""
        s = s[: m.start()] + f"{prefix}exp({body})" + s[end_p:]

    # Flatten subscripts like x_{0} -> x_0
    s = re.sub(r"_\{([A-Za-z0-9]+)\}", r"_\1", s)
    s = s.replace("{", "(").replace("}", ")").replace("^", "**")

    # Separate adjacent single-letter physics/algebra products like `mc`, `ma`, `RC`, `IR`, `jomega`
    # carefully while preserving multi-letter known identifiers (Greek names, functions, P_A, etc.)
    known_multi = (
        set(_ALLOWED_CALLS) | set(_GREEK_TO_ASCII.values()) | {"E_const", "I_unit", "H_resp", "oo"}
    )

    def _split_implicit_token(m: re.Match[str]) -> str:
        tok = m.group(0)
        if (
            tok in known_multi
            or "_" in tok
            or len(tok) == 1
            or s[m.end() :].lstrip().startswith("(")
        ):
            return tok
        # Special signal/complex patterns: `jomega`, `ix`, `ipi`, `2jomega`
        if tok.startswith(("i", "j")):
            rest = tok[1:]
            if rest in known_multi or len(rest) == 1:
                return f"I_unit*{rest}"
        # Short physics/math products like `ma`, `mc`, `mv`, `IR`, `RC`, `PV`, `nRT`, `Av`, `xy`, `ab`
        if 2 <= len(tok) <= 4 and tok.isalpha():
            return "*".join(list(tok))
        return tok

    s = re.sub(r"\b[A-Za-z][A-Za-z0-9_]*\b", _split_implicit_token, s)

    # Implicit multiplication: `2x` -> `2*x`, `)(` -> `)*(`, `x(` -> `x*(` (excluding known calls), `a b` -> `a*b`
    # Consume the whole exponent of a scientific literal before inserting a product.
    s = re.sub(
        r"(?<![A-Za-z0-9_.])((?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)(?![eE][+-]?\d)\s*([A-Za-z(])",
        r"\1*\2",
        s,
    )
    s = re.sub(r"\)\s*([A-Za-z0-9(])", r")*\1", s)
    s = re.sub(r"\b([A-Za-z])\s*\(", r"\1*(", s)
    # Space-separated adjacent identifiers or closing paren/number: `m a` -> `m*a`, `j omega R C` -> `j*omega*R*C`
    for _ in range(3):
        s = re.sub(
            rf"\b(?!{_KNOWN_FUNCS_ALT}\b)([A-Za-z][A-Za-z0-9_]*)\s+(?=[A-Za-z])",
            r"\1*",
            s,
        )

    # Map standalone `i` or `j` next to complex exponent/signal context (e.g. `j*omega`, `i*pi`, `i*x`, `i*sin`)
    s = re.sub(r"\b[ij]\s*\*\s*(pi|omega|theta|x|t|sin|cos)\b", r"I_unit*\1", s)
    s = re.sub(r"(?<=[\+\-\(\*])\s*\b[ij]\b(?=\s*[\*\+\-\)])", " I_unit", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


_SANDBOX_SCRIPT = r"""
import ast, json, keyword, math, re, sys
import sympy

ALLOWED_CALLS = {
    "sin": sympy.sin,
    "cos": sympy.cos,
    "tan": sympy.tan,
    "asin": sympy.asin,
    "acos": sympy.acos,
    "atan": sympy.atan,
    "sinh": sympy.sinh,
    "cosh": sympy.cosh,
    "tanh": sympy.tanh,
    "sqrt": sympy.sqrt,
    "abs": sympy.Abs,
    "Abs": sympy.Abs,
    "log": sympy.log,
    "ln": sympy.log,
    "exp": sympy.exp,
    "Rational": sympy.Rational,
    "diff": sympy.diff,
    "integrate": sympy.integrate,
}

FORBIDDEN_NAMES = set(keyword.kwlist) | {
    "import", "__import__", "eval", "exec", "open", "os", "sys",
    "builtins", "__builtins__", "globals", "locals", "compile",
    "input", "breakpoint", "getattr", "setattr", "delattr",
    "type", "object", "True", "False", "None",
}

def contains_pow(node):
    return any(isinstance(ch, ast.Pow) for ch in ast.walk(node))

class IntegralNeedsConditions(Exception):
    # No assumptions about parameters or endpoint convergence were given.
    pass

def checked_integral(body, bounds):
    var, lo, hi = bounds
    if lo == 0 and hi != 0:
        _, dependent = body.as_independent(var, as_Add=False)
        if (dependent.is_Pow and dependent.base == var
                and dependent.exp.free_symbols and var not in dependent.exp.free_symbols):
            raise IntegralNeedsConditions("power_at_zero")
    value = sympy.integrate(body, bounds)
    if value.has(sympy.Piecewise, sympy.Integral, sympy.Limit, sympy.ConditionSet):
        raise IntegralNeedsConditions("conditional_integral")
    return value

def parse_tree(raw):
    if not raw.isascii() or "#" in raw or "\\" in raw or len(raw) > 360:
        raise ValueError("invalid_source")
    tree = ast.parse(raw, mode="eval")
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            token = ast.get_source_segment(raw, node) or ""
            match = re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE]([+-]?\d+))?", token)
            if not match or (match[1] and abs(int(match[1])) > 300):
                raise ValueError("invalid_number")
            node.literal = token
    return tree

class UndefinedValue(ValueError):
    pass

def ast_to_sympy(node, pow_depth=0):
    result = interpret(node, pow_depth)
    if result.has(sympy.zoo, sympy.oo, -sympy.oo, sympy.nan):
        raise UndefinedValue("undefined_value")
    if result.is_real is False and not any(isinstance(a, ast.Name) and a.id == "I_unit" for a in ast.walk(node)):
        raise UndefinedValue("non_real_value")
    if result.is_Rational and max(int(result.p).bit_length(), int(result.q).bit_length()) > 4096:
        raise ValueError("result_too_large")
    return result

def interpret(node, pow_depth=0):
    if isinstance(node, ast.Expression):
        return ast_to_sympy(node.body, pow_depth)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("forbidden_constant")
        v = float(node.value)
        if not math.isfinite(v) or abs(v) > 1e12:
            raise ValueError("constant_out_of_range")
        if isinstance(node.value, int):
            return sympy.Integer(node.value)
        return sympy.Rational(node.literal)
    if isinstance(node, ast.Name):
        ident = node.id
        if not ident or ident.startswith("_") or "__" in ident or ident in FORBIDDEN_NAMES:
            raise ValueError("forbidden_name")
        if ident == "pi":
            return sympy.pi
        if ident == "oo":
            raise UndefinedValue("nonfinite_operand")
        if ident == "I_unit":
            return sympy.I
        if ident == "E_const":
            return sympy.E
        return sympy.Symbol(ident, real=True)
    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.UAdd):
            return ast_to_sympy(node.operand, pow_depth)
        if isinstance(node.op, ast.USub):
            return -ast_to_sympy(node.operand, pow_depth)
        raise ValueError("forbidden_unary")
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Add):
            return ast_to_sympy(node.left, pow_depth) + ast_to_sympy(node.right, pow_depth)
        if isinstance(node.op, ast.Sub):
            return ast_to_sympy(node.left, pow_depth) - ast_to_sympy(node.right, pow_depth)
        if isinstance(node.op, ast.Mult):
            return ast_to_sympy(node.left, pow_depth) * ast_to_sympy(node.right, pow_depth)
        if isinstance(node.op, ast.Div):
            return ast_to_sympy(node.left, pow_depth) / ast_to_sympy(node.right, pow_depth)
        if isinstance(node.op, ast.Pow):
            if pow_depth >= 3 or contains_pow(node.right):
                raise ValueError("nested_pow_tower")
            base = ast_to_sympy(node.left, pow_depth + 1)
            exp = ast_to_sympy(node.right, pow_depth + 1)
            if exp.is_number:
                if float(abs(exp)) > (10 if pow_depth else 50):
                    raise ValueError("exponent_too_large")
                if base.is_zero and exp.is_nonpositive:
                    raise UndefinedValue("undefined_zero_power")
            return base ** exp
        raise ValueError("forbidden_binop")
    if isinstance(node, ast.Call):
        if node.keywords or not isinstance(node.func, ast.Name) or node.func.id not in ALLOWED_CALLS:
            raise ValueError("forbidden_call")
        fn = node.func.id
        if fn == "integrate":
            if len(node.args) != 2 or not isinstance(node.args[1],ast.Tuple) or len(node.args[1].elts) != 3:
                raise ValueError("invalid_integral")
            variable, low, high = node.args[1].elts
            var = ast_to_sympy(variable, pow_depth)
            if not isinstance(var, sympy.Symbol):
                raise ValueError("invalid_integral_variable")
            def bound(node):
                if isinstance(node,ast.Name) and node.id == "oo":
                    return sympy.oo
                if isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Name) and node.operand.id == "oo":
                    if isinstance(node.op, ast.USub):
                        return -sympy.oo
                    if isinstance(node.op, ast.UAdd):
                        return sympy.oo
                return ast_to_sympy(node, pow_depth)
            return checked_integral(ast_to_sympy(node.args[0], pow_depth), (var, bound(low), bound(high)))
        args = [ast_to_sympy(a, pow_depth) for a in node.args]
        if fn == "diff":
            if len(args) not in (2,3) or not isinstance(args[1], sympy.Symbol):
                raise ValueError("invalid_derivative")
            if len(args)==3 and (not isinstance(args[2],sympy.Integer) or not 1 <= args[2] <= 8):
                raise ValueError("invalid_order")
        elif not 1 <= len(args) <= (2 if fn in {"log","ln","Rational"} else 1):
            raise ValueError("invalid_arg_count")
        if fn in {"log", "ln"} and len(args)==2 and (args[1] == 1 or args[1].is_positive is False):
            raise UndefinedValue("invalid_log_base")
        if fn in {"exp", "sinh", "cosh", "tanh"} and args[0].is_number and float(abs(args[0])) > 300:
            raise ValueError("exponent_too_large")
        return ALLOWED_CALLS[fn](*args)
    raise ValueError("forbidden_node")

def pick_probe_value(name, idx):
    low = name.lower()
    if low == "p_b":
        return sympy.Rational(1, 2)
    if low == "p_a":
        return sympy.Rational(1, 5)
    if low.startswith("p_"):
        return sympy.Rational(4, 5)
    if low in ("sigma", "m", "r", "c"):
        return sympy.Integer(2 + (idx % 3))
    if low == "mu":
        return sympy.Integer(0)
    if low in ("x", "t", "omega", "theta", "a", "v", "lam"):
        return sympy.Integer(2 + (idx % 3))
    return sympy.Integer(2 + (idx % 4))

def format_val(val):
    try:
        c = complex(sympy.N(val, 6))
        if abs(c.imag) < 1e-7:
            return f"{c.real:.4g}"
        sign = "+" if c.imag >= 0 else "-"
        return f"{c.real:.4g} {sign} {abs(c.imag):.4g}j (|·|={abs(c):.4g})"
    except Exception:
        return str(val)[:60]

def pretty_symbol_latex(sym):
    name = str(sym)
    if name == "lam":
        return r"\lambda"
    if name == "Lam":
        return r"\Lambda"
    if name == "varepsilon":
        return r"\varepsilon"
    if name == "H_resp":
        return r"H(j\omega)"
    if name == "f_x":
        return r"f(x)"
    if name.startswith("P_") and "_given_" in name:
        body = name[2:]
        a, b = body.split("_given_", 1)
        return f"P({a}|{b})"
    if name.startswith("P_") and len(name) >= 3:
        return f"P({name[2:]})"
    return None

def pretty_symbol_text(sym):
    name = str(sym)
    greek_map = {
        "lam": "λ",
        "Lam": "Λ",
        "omega": "ω",
        "Omega": "Ω",
        "sigma": "σ",
        "Sigma": "Σ",
        "mu": "μ",
        "theta": "θ",
        "Theta": "Θ",
        "rho": "ρ",
        "tau": "τ",
        "alpha": "α",
        "beta": "β",
        "gamma": "γ",
        "Gamma": "Γ",
        "delta": "δ",
        "Delta": "Δ",
        "phi": "φ",
        "Phi": "Φ",
        "psi": "ψ",
        "Psi": "Ψ",
        "pi": "π",
        "varepsilon": "ε",
        "epsilon": "ε",
    }
    if name in greek_map:
        return greek_map[name]
    if name.startswith("varepsilon_"):
        return "ε_" + name[len("varepsilon_"):]
    if name == "H_resp":
        return "H(jω)"
    if name == "f_x":
        return "f(x)"
    if name.startswith("P_") and "_given_" in name:
        body = name[2:]
        a, b = body.split("_given_", 1)
        return f"P({a}|{b})"
    if name.startswith("P_") and len(name) >= 3:
        return f"P({name[2:]})"
    return name

def build_symbol_names_map(*exprs):
    sym_names = {}
    for ex in exprs:
        for s in getattr(ex, "free_symbols", ()):
            tex = pretty_symbol_latex(s)
            if tex:
                sym_names[s] = tex
    return sym_names

payload = json.loads(sys.stdin.read() or "{}")
mode = payload.get("mode", "expr")
lhs_str = payload.get("lhs", "")
rhs_str = payload.get("rhs", "")

out = {
    "ok": False,
    "kind": mode,
    "identity_verified": False,
    "identity_contradicted": False,
    "is_definition": False,
    "parsed_symbols": [],
    "simplified_latex": "",
    "probe_summary_zh": "",
    "probe_summary_en": "",
    "probe_passed": False,
    "derivative_latex": "",
    "expanded_latex": "",
    "error": "",
}

try:
    if mode == "equation":
        l_sym = ast_to_sympy(parse_tree(lhs_str))
        r_sym = ast_to_sympy(parse_tree(rhs_str))
        sym_names = build_symbol_names_map(l_sym, r_sym)
        syms = sorted({pretty_symbol_text(s) for s in (l_sym.free_symbols | r_sym.free_symbols)})
        out["parsed_symbols"] = syms
        diff_expr = sympy.simplify(sympy.trigsimp(l_sym - r_sym))
        out["simplified_latex"] = sympy.latex(sympy.simplify(r_sym), symbol_names=sym_names)
        has_calculus_op = any(op in lhs_str or op in rhs_str for op in ("diff(", "integrate("))
        all_syms = l_sym.free_symbols | r_sym.free_symbols
        is_lhs_def = (
            isinstance(l_sym, sympy.Symbol)
            and l_sym not in r_sym.free_symbols
            and "diff(" not in lhs_str
            and "integrate(" not in lhs_str
        )
        if diff_expr == 0 or diff_expr.is_zero is True:
            out["identity_verified"] = True
            out["ok"] = True
        elif (
            (not diff_expr.free_symbols and diff_expr.is_zero is False)
            or (diff_expr.is_positive is True)
            or (diff_expr.is_negative is True)
        ):
            # Proven impossible over R (e.g. x^2 = -1, x^2+y^2 = -1, sin^2+cos^2 = 2)
            out["identity_contradicted"] = True
            out["ok"] = True
        elif is_lhs_def:
            out["is_definition"] = True
            out["ok"] = True
        elif not l_sym.free_symbols and not r_sym.free_symbols:
            # Pure numerical equality that failed
            out["identity_contradicted"] = True
            out["ok"] = True
        else:
            # A finite counterexample disproves an identity. Matching a few
            # points does not prove one, nor does evaluating only the RHS.
            if all_syms and (has_calculus_op or l_sym.free_symbols == r_sym.free_symbols or len(all_syms) == 1):
                ordered_syms = sorted(all_syms, key=str)
                probe_bases = (
                    sympy.Rational(7, 11),
                    sympy.Rational(17, 13),
                    sympy.Rational(29, 19),
                )
                contradicted_any = False
                for p_idx, base_val in enumerate(probe_bases):
                    subs = {
                        s: base_val + sympy.Rational(i + 1, 5 + p_idx)
                        for i, s in enumerate(ordered_syms)
                    }
                    try:
                        lv = complex(sympy.N(l_sym.subs(subs), 10))
                        rv = complex(sympy.N(r_sym.subs(subs), 10))
                        if math.isfinite(lv.real) and math.isfinite(lv.imag) and math.isfinite(rv.real) and math.isfinite(rv.imag):
                            if abs(lv - rv) > 1e-5:
                                contradicted_any = True
                                break
                    except Exception:
                        continue
                if contradicted_any:
                    out["identity_contradicted"] = True
            out["ok"] = True

        # A definition evaluates its RHS. An equality needs a comparison
        # with exactly the same substitutions on both sides.
        target = r_sym if r_sym.free_symbols else l_sym
        free_list = sorted(target.free_symbols, key=str)
        if free_list:
            subs = {s: pick_probe_value(str(s), i) for i, s in enumerate(free_list[:6])}
            if out["is_definition"]:
                assigns = ", ".join(f"{pretty_symbol_text(s)}={v}" for s, v in subs.items())
                val_fmt = format_val(target.subs(subs))
                lhs_label = pretty_symbol_text(l_sym)
                out["probe_passed"] = True
                out["probe_summary_zh"] = f"代入 {assigns} ⇒ {lhs_label} ≈ {val_fmt}"
                out["probe_summary_en"] = f"At {assigns} ⇒ {lhs_label} ≈ {val_fmt}"
            elif len(all_syms) <= 6:
                sample = {s: pick_probe_value(str(s), i) for i, s in enumerate(sorted(all_syms, key=str))}
                left, right = l_sym.subs(sample), r_sym.subs(sample)
                if left.is_finite is True and right.is_finite is True:
                    same = sympy.simplify(left - right).is_zero
                    if same is not None and not (same and out["identity_contradicted"]):
                        assigns = ", ".join(f"{pretty_symbol_text(s)}={v}" for s, v in sample.items())
                        lv_fmt, rv_fmt = format_val(left), format_val(right)
                        out["probe_passed"] = bool(same)
                        out["probe_summary_zh"] = f"代入 {assigns} ⇒ 左端 ≈ {lv_fmt}，右端 ≈ {rv_fmt}"
                        out["probe_summary_en"] = f"At {assigns} ⇒ LHS ≈ {lv_fmt}, RHS ≈ {rv_fmt}"
                        if not same:
                            out["identity_contradicted"] = True
            # Compute a deterministic first derivative wrt first variable if simple
            try:
                first_var = free_list[0]
                d_expr = sympy.simplify(sympy.diff(target, first_var))
                d_tex = sympy.latex(d_expr, symbol_names=sym_names)
                fv_tex = sympy.latex(first_var, symbol_names=sym_names)
                tgt_tex = sympy.latex(target, symbol_names=sym_names)
                if len(d_tex) <= 140:
                    out["derivative_latex"] = f"\\frac{{\\partial}}{{\\partial {fv_tex}}}\\left({tgt_tex}\\right) = {d_tex}"
            except Exception:
                pass
        else:
            out["probe_passed"] = not out["identity_contradicted"]
            lv_fmt = format_val(l_sym)
            rv_fmt = format_val(r_sym)
            out["probe_summary_zh"] = f"左端数值 = {lv_fmt}，右端数值 = {rv_fmt}"
            out["probe_summary_en"] = f"LHS = {lv_fmt}, RHS = {rv_fmt}"
    else:
        expr_sym = ast_to_sympy(parse_tree(lhs_str))
        sym_names = build_symbol_names_map(expr_sym)
        syms = sorted({pretty_symbol_text(s) for s in expr_sym.free_symbols})
        out["parsed_symbols"] = syms
        simp = sympy.simplify(expr_sym)
        out["simplified_latex"] = sympy.latex(simp, symbol_names=sym_names)
        out["ok"] = True
        free_list = sorted(expr_sym.free_symbols, key=str)
        if free_list:
            subs = {s: pick_probe_value(str(s), i) for i, s in enumerate(free_list[:6])}
            val_fmt = format_val(expr_sym.subs(subs))
            assigns = ", ".join(f"{pretty_symbol_text(s)}={v}" for s, v in subs.items())
            out["probe_passed"] = True
            out["probe_summary_zh"] = f"代入 {assigns} ⇒ 表达式值 ≈ {val_fmt}"
            out["probe_summary_en"] = f"At {assigns} ⇒ value ≈ {val_fmt}"
        else:
            val_fmt = format_val(simp)
            out["probe_passed"] = True
            out["probe_summary_zh"] = f"确定性数值结果 ≈ {val_fmt}"
            out["probe_summary_en"] = f"Deterministic value ≈ {val_fmt}"
except UndefinedValue:
    out["ok"] = True
    out["undefined"] = True
except IntegralNeedsConditions as exc:
    out["ok"] = True
    out["requires_conditions"] = str(exc)
except Exception as exc:
    out["error"] = f"{type(exc).__name__}: {exc}"[:160]

sys.stdout.write(json.dumps(out, ensure_ascii=True))
"""


def _run_isolated_sympy(payload: dict[str, Any]) -> dict[str, Any] | None:
    if not _WORKERS.acquire(timeout=1.5):
        return None
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "-c", _SANDBOX_SCRIPT],
            input=json.dumps(payload, ensure_ascii=False),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=SUBPROCESS_TIMEOUT_SECONDS,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, dict):
                return parsed
    except subprocess.TimeoutExpired:
        logger.warning(
            "Formula anatomy SymPy sandbox timed out after %.1fs", SUBPROCESS_TIMEOUT_SECONDS
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Formula anatomy SymPy sandbox failed: %s", exc)
    finally:
        _WORKERS.release()
    return None


def _unsupported_relation(sides: list[str], *, is_zh: bool) -> str:
    """Do not verify a shorter or different expression after implicit-product conversion."""
    if len(sides) > 2:
        return (
            "连等式需要逐个核对相邻的等号。请分别选中每一对等式验算。"
            if is_zh
            else "Check each adjacent pair in the chain separately."
        )

    for index, side in enumerate(sides):
        plain = re.sub(r"\\(?:left|right|[bB]igg?[lr]?|[,;:! ])", " ", side)
        # A definition such as f(x) = x^2 has a supported *label* on the left.
        # An unknown call inside an expression has no such representation.
        if (
            index == 0
            and len(sides) == 2
            and (
                re.fullmatch(r"[fghFGH]\([A-Za-z\\]+\)", side)
                or re.fullmatch(r"H\((?:j\\omega|\\omega|s)\)", side)
            )
        ):
            continue
        if re.search(r"(?<![A-Za-z_\\])[fghFGH]\s*\(", plain):
            return (
                "括号表示函数的输入。需要知道函数的定义才能代入求值。"
                if is_zh
                else "The parentheses mark function inputs. Evaluation needs the function definitions."
            )
    return ""


def verify_formula_with_sympy(
    raw_latex: str,
    *,
    locale: Literal["zh", "en"] = "zh",
) -> tuple[FormulaSympyVerification, list[FormulaDerivationStep]]:
    """Run deterministic SymPy parsing, identity, numerical probe, and dimensional checks.

    Returns ``(verification, offline_derivation_steps)``. Never raises.
    """
    t0 = time.perf_counter()
    is_zh = locale == "zh"
    if not _bounded_notation(str(raw_latex or ""), MAX_EXPR_LENGTH * 8):
        return FormulaSympyVerification(
            sympy_verified=False,
            status="unparseable",
            summary="请检查括号或缩短公式。"
            if is_zh
            else "Check the grouping or shorten the formula.",
            elapsed_ms=round((time.perf_counter() - t0) * 1000, 2),
        ), []
    normalized = normalize_formula_latex(raw_latex)

    if not normalized:
        return (
            FormulaSympyVerification(
                sympy_verified=False,
                status="unparseable",
                summary="空公式，无法执行 SymPy 验算。"
                if is_zh
                else "Empty formula; cannot run SymPy verification.",
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            ),
            [],
        )

    sides = _split_top_level_equals(normalized)
    note = _unsupported_relation(sides, is_zh=is_zh)
    if note:
        label = "保留原式" if is_zh else "Original expression"
        verification = FormulaSympyVerification(
            sympy_verified=False,
            status="partial",
            summary=note,
            simplified_form=normalized,
            checks=[SympyCheckDetail(kind="parse", passed=False, label=label, detail=note)],
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
        step = FormulaDerivationStep(
            step_index=1,
            title=label,
            latex=normalized,
            explanation=note,
            is_key_transform=False,
            hint=(
                ("逐个等号核对。" if is_zh else "Check one equality at a time.")
                if len(sides) > 2
                else ("从最内层的括号读起。" if is_zh else "Start with the innermost parentheses.")
            ),
        )
        return verification, [step]

    checks: list[SympyCheckDetail] = []
    sandbox_payload: dict[str, Any] | None = None
    partial_side: Literal["lhs", "rhs"] | None = None
    lhs_py = ""
    rhs_py = ""

    if len(sides) >= 2:
        lhs_py = latex_side_to_python(sides[0])
        rhs_py = latex_side_to_python(sides[1])
        ok_l, _ = validate_formula_ast(lhs_py)
        ok_r, _ = validate_formula_ast(rhs_py)
        if ok_l and ok_r:
            sandbox_payload = {"mode": "equation", "lhs": lhs_py, "rhs": rhs_py}
            dim_check = _check_si_dimensional_consistency(lhs_py, rhs_py, locale=locale)
            if dim_check is not None:
                checks.append(dim_check)
        elif ok_r:
            # E.g. LHS has abstract operator (\nabla \cdot E, \det(...)) while RHS is algebraic.
            # NEVER report full sympy_verified=True from a single side alone!
            partial_side = "rhs"
            sandbox_payload = {"mode": "expr", "lhs": rhs_py}
        elif ok_l:
            partial_side = "lhs"
            sandbox_payload = {"mode": "expr", "lhs": lhs_py}
    else:
        lhs_py = latex_side_to_python(sides[0])
        ok_l, _ = validate_formula_ast(lhs_py)
        if ok_l:
            sandbox_payload = {"mode": "expr", "lhs": lhs_py}

    if sandbox_payload is None:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        checks.append(
            SympyCheckDetail(
                kind="parse",
                passed=True,
                label="高阶算子结构识别" if is_zh else "Symbolic Operator Structure",
                detail=(
                    "包含抽象算子/广义积分或矩阵记号，已保留精确 LaTeX 符号解剖，跳过初等代数展开。"
                    if is_zh
                    else "Contains abstract operators, improper integrals, or matrix notation; symbol anatomy preserved while skipping elementary expansion."
                ),
            )
        )
        verification = FormulaSympyVerification(
            sympy_verified=False,
            status="partial",
            summary=(
                "已识别公式符号结构；含抽象算子或广义积分，适合结合物理/几何直觉理解。"
                if is_zh
                else "Symbolic structure parsed; contains abstract operators beyond elementary algebraic identity checks."
            ),
            parsed_symbols=[],
            simplified_form=normalized,
            checks=checks,
            elapsed_ms=elapsed,
        )
        return verification, _build_offline_derivation_steps(
            normalized, verification, None, locale=locale
        )

    res = _run_isolated_sympy(sandbox_payload)
    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    if res is None or not res.get("ok"):
        err_msg = (
            "请稍后重试，或选取更短的式子单独验算。"
            if is_zh
            else "Try again shortly or select a shorter expression to check."
        )
        checks.append(
            SympyCheckDetail(
                kind="parse",
                passed=False,
                label="本地验算未完成" if is_zh else "Local check incomplete",
                detail=err_msg,
            )
        )
        verification = FormulaSympyVerification(
            sympy_verified=False,
            status="degraded",
            summary=err_msg,
            parsed_symbols=[],
            simplified_form=normalized,
            checks=checks,
            elapsed_ms=elapsed,
        )
        return verification, _build_offline_derivation_steps(
            normalized, verification, None, locale=locale
        )

    if res.get("undefined"):
        summary = (
            "式中出现未定义的值。请检查分母、对数真数及函数的定义域。"
            if is_zh
            else "The expression is undefined. Check denominators, logarithms and function domains."
        )
        checks.append(
            SympyCheckDetail(
                kind="parse",
                passed=False,
                label="定义域" if is_zh else "Domain",
                detail=summary,
            )
        )
        return FormulaSympyVerification(
            sympy_verified=False,
            status="flagged",
            summary=summary,
            checks=checks,
            elapsed_ms=elapsed,
        ), []

    if reason := res.get("requires_conditions"):
        if reason == "power_at_zero":
            summary = (
                "先检查下限 0。上限为正、系数非零时，实数幂次必须大于 −1，积分才收敛。"
                "再对结果求导，检查能否还原被积函数。"
                if is_zh
                else "Check the lower endpoint first. For a positive upper limit and a nonzero "
                "coefficient, the real exponent must be greater than −1 for convergence at zero. "
                "Differentiate the proposed result to recover the integrand."
            )
            hint = (
                "把下限暂时换成正数，再让它趋近于 0。"
                if is_zh
                else "Replace the lower limit with a positive number and let it approach zero."
            )
        else:
            summary = (
                "这个积分还需要核对参数范围或端点条件，暂时不能判断等式是否成立。"
                if is_zh
                else "Check the parameter range and endpoint conditions before deciding the equality."
            )
            hint = (
                "先检查积分是否收敛，再单独讨论使分母为零的参数。"
                if is_zh
                else "Check convergence, then consider parameter values that make a denominator zero."
            )
        label = "先核对积分条件" if is_zh else "Check the integral conditions"
        verification = FormulaSympyVerification(
            sympy_verified=False,
            status="partial",
            summary=summary,
            simplified_form=normalized,
            checks=[SympyCheckDetail(kind="parse", passed=True, label=label, detail=summary)],
            elapsed_ms=elapsed,
        )
        step = FormulaDerivationStep(
            step_index=1,
            title=label,
            latex=normalized,
            explanation=summary,
            hint=hint,
            is_key_transform=False,
        )
        return verification, [step]

    parsed_symbols = [str(s) for s in (res.get("parsed_symbols") or [])][:16]
    simplified_form = str(res.get("simplified_latex") or normalized)[:300]

    # Build structured checks
    if partial_side is not None:
        side_label_zh = "右端" if partial_side == "rhs" else "左端"
        side_label_en = "RHS" if partial_side == "rhs" else "LHS"
        checks.insert(
            0,
            SympyCheckDetail(
                kind="parse",
                passed=True,
                label="单侧符号解析（含抽象算子）"
                if is_zh
                else "Partial-Side Parse (Abstract Operator)",
                detail=(
                    f"已解析{side_label_zh}代数结构，另一侧含抽象算子/矩阵或广义积分，未做全等式自动验真。"
                    if is_zh
                    else f"Parsed {side_label_en} algebraically; opposite side contains abstract operators/matrices or improper integrals (full equation not asserted)."
                ),
            ),
        )
    elif res.get("identity_verified"):
        checks.insert(
            0,
            SympyCheckDetail(
                kind="identity",
                passed=True,
                label="符号恒等式验真" if is_zh else "Symbolic Identity Verified",
                detail=(
                    "SymPy 化简 LHS − RHS = 0，等式在符号层面严格恒成立。"
                    if is_zh
                    else "SymPy simplified LHS − RHS = 0; equation holds identically."
                ),
            ),
        )
    elif res.get("identity_contradicted"):
        checks.insert(
            0,
            SympyCheckDetail(
                kind="identity",
                passed=False,
                label="两边并非恒等" if is_zh else "Not an identity",
                detail=(
                    "如果这是待解方程，只有使两边相等的值才是解。若要证明恒等式，请核对符号和系数。"
                    if is_zh
                    else "SymPy symbolic and multi-point numerical checks show LHS and RHS are not identically equal (conditional equation or sign/coefficient error)."
                ),
            ),
        )
    elif res.get("is_definition"):
        checks.insert(
            0,
            SympyCheckDetail(
                kind="parse",
                passed=True,
                label="定义式 / 物理定律解析" if is_zh else "Definition / Law Parsed",
                detail=(
                    f"SymPy 成功解析 {len(parsed_symbols)} 个符号变量，结构良构。"
                    if is_zh
                    else f"SymPy parsed {len(parsed_symbols)} symbolic variables with well-formed structure."
                ),
            ),
        )
    else:
        checks.insert(
            0,
            SympyCheckDetail(
                kind="simplify",
                passed=True,
                label="符号化简解析" if is_zh else "Symbolic Parse & Simplify",
                detail=(
                    f"SymPy 识别符号：{', '.join(parsed_symbols) if parsed_symbols else '常数表达式'}。"
                    if is_zh
                    else f"SymPy parsed symbols: {', '.join(parsed_symbols) if parsed_symbols else 'constant expression'}."
                ),
            ),
        )

    probe_text = str(res.get("probe_summary_zh" if is_zh else "probe_summary_en") or "")
    if probe_text and partial_side is None:
        checks.append(
            SympyCheckDetail(
                kind="numerical_probe",
                passed=bool(res.get("probe_passed", False)),
                label="数值特例验算" if is_zh else "Numerical Spot-Check",
                detail=probe_text[:300],
            )
        )

    dim_failed = any(c.kind == "dimensional" and not c.passed for c in checks)
    if partial_side is not None:
        status: Literal["verified", "partial", "flagged", "unparseable", "degraded"] = "partial"
        sympy_verified = False
        summary = (
            "含抽象算子/矩阵或广义积分，SymPy 完成可解析侧结构检验，未对抽象侧强行判定恒等。"
            if is_zh
            else "Contains abstract operators, matrices, or improper integrals; SymPy checked the algebraic side without over-claiming full-equation verification."
        )
    elif res.get("identity_contradicted") or dim_failed:
        status = "flagged"
        sympy_verified = False
        summary = (
            "SymPy 检测到等式非恒等或量纲存在异常，请重点核对推导、条件解与系数。"
            if is_zh
            else "SymPy flagged a non-identity or dimensional mismatch; inspect coefficients, solution conditions, and units."
        )
    elif (
        res.get("identity_verified")
        or res.get("is_definition")
        or (len(sides) == 1 and res.get("probe_passed"))
    ):
        status = "verified"
        sympy_verified = True
        if res.get("identity_verified"):
            summary = (
                "两边相减后化简为 0，等式在原式有定义的范围内成立。"
                if is_zh
                else "The difference simplifies to zero where the original expressions are defined."
            )
        else:
            summary = (
                f"SymPy 解析与数值特例验算通过（{probe_text}）。"
                if is_zh and probe_text
                else (
                    f"SymPy symbolic parse & numerical check passed ({probe_text})."
                    if probe_text
                    else "SymPy symbolic verification passed."
                )
            )
    else:
        status = "partial"
        sympy_verified = False
        summary = (
            "已解析原式。仅凭代入特例还不能确定等式是否恒成立。"
            if is_zh
            else "Parsed the expression. A few examples cannot establish an identity."
        )

    verification = FormulaSympyVerification(
        sympy_verified=sympy_verified,
        status=status,
        summary=summary[:390],
        parsed_symbols=parsed_symbols,
        simplified_form=normalized if partial_side is not None else simplified_form,
        checks=checks,
        elapsed_ms=elapsed,
    )
    steps = _build_offline_derivation_steps(
        normalized,
        verification,
        None if partial_side is not None else res,
        locale=locale,
        partial_side=partial_side is not None,
    )
    return verification, steps


def _build_offline_derivation_steps(
    normalized_latex: str,
    verification: FormulaSympyVerification,
    sympy_raw: dict[str, Any] | None,
    *,
    locale: Literal["zh", "en"],
    partial_side: bool = False,
) -> list[FormulaDerivationStep]:
    """Build deterministic SymPy-grounded derivation steps for offline/no-key mode."""
    is_zh = locale == "zh"
    sides = _split_top_level_equals(normalized_latex)
    steps: list[FormulaDerivationStep] = []

    steps.append(
        FormulaDerivationStep(
            step_index=1,
            title="写出原始公式与结构锚点" if is_zh else "State Original Formula & Anchors",
            latex=normalized_latex,
            explanation=(
                "先锁定左右两端的约束关系与核心算子/变量角色，明确哪些量是输入、哪些是输出。"
                if is_zh
                else "Identify the structural relation between sides, separating operators, parameters, and variables."
            ),
            is_key_transform=False,
            hint="观察等号两侧或主导算子的结构。"
            if is_zh
            else "Inspect the dominant operator and both sides.",
        )
    )

    if (
        not partial_side
        and len(sides) >= 2
        and verification.simplified_form
        and "=" not in verification.simplified_form
        and re.sub(r"\s+", "", verification.simplified_form) != re.sub(r"\s+", "", sides[1])
        and verification.simplified_form != normalized_latex
    ):
        steps.append(
            FormulaDerivationStep(
                step_index=2,
                title="SymPy 符号化简 / 等价变形" if is_zh else "SymPy Symbolic Simplification",
                latex=f"{sides[0]} = {verification.simplified_form}",
                explanation=(
                    "利用 SymPy 对表达式执行等价化简，验证代数结构是否存在可约去项或隐藏恒等关系。"
                    if is_zh
                    else "Simplify the expression symbolically in SymPy to inspect equivalent canonical form."
                ),
                is_key_transform=True,
                hint="尝试将右端展开或通分化简。"
                if is_zh
                else "Try simplifying or expanding the right-hand side.",
            )
        )
    elif len(sides) >= 2:
        steps.append(
            FormulaDerivationStep(
                step_index=2,
                title="移项构造残差恒等检验" if is_zh else "Rearrange into Residual Check",
                latex=f"\\left({sides[0]}\\right) - \\left({sides[1]}\\right) = 0",
                explanation=(
                    "把公式写成残差形式：若为恒等式则化简恒等于 0；若为定律/定义则标定了变量间的守恒或约束面。"
                    if is_zh
                    else "Rewrite in residual form: identities vanish identically to 0, while physical laws define a constraint manifold."
                ),
                is_key_transform=True,
                hint="将右端整体移到等号左侧。"
                if is_zh
                else "Move the right-hand side to the left.",
            )
        )

    deriv_tex = str((sympy_raw or {}).get("derivative_latex") or "").strip()
    if deriv_tex:
        steps.append(
            FormulaDerivationStep(
                step_index=len(steps) + 1,
                title="灵敏度 / 偏导结构检验"
                if is_zh
                else "Sensitivity / Partial Derivative Check",
                latex=deriv_tex,
                explanation=(
                    "通过 SymPy 对主变量求偏导，直观观察该输入微增时输出如何随比例或非线性加速变化。"
                    if is_zh
                    else "Differentiate wrt the primary variable in SymPy to inspect how changes propagate to the output."
                ),
                is_key_transform=True,
                hint="对核心自变量求一阶偏导数。"
                if is_zh
                else "Take the first partial derivative wrt the primary variable.",
            )
        )

    probe_check = next((c for c in verification.checks if c.kind == "numerical_probe"), None)
    if probe_check is not None:
        steps.append(
            FormulaDerivationStep(
                step_index=len(steps) + 1,
                title="代入数值特例验真" if is_zh else "Numerical Spot-Check Verification",
                latex=normalized_latex,
                explanation=probe_check.detail,
                is_key_transform=False,
                hint="选取非退化小整数代入检验量级与符号。"
                if is_zh
                else "Plug in clean non-degenerate test values to verify sign and magnitude.",
            )
        )

    return steps


__all__ = [
    "latex_side_to_python",
    "validate_formula_ast",
    "verify_formula_with_sympy",
]
