"""Pure-stdlib 1:1 isomorphic scalar AST parser & evaluator for ``lucern.geom.v1``.

Mirrors ``dt-src/web/lib/math-lab-eval.ts`` / ``math-expr-core.ts``:
- Zero ``eval`` / ``Function`` / third-party dependencies.
- Strict token whitelist: ``num``, ``id``, ``+ - * / ^``, ``( ) ,``, implicit ``*``.
- Exact anti-DoS budgets: ``len <= 256``, ``tokens <= 160``, ``depth <= 24``,
  ``nodes <= 128``, ``|exp| <= 128``.
- Blocked prototype/global identifiers and ``__*`` prefix.
- Built-in constants (``pi``, ``e``, ``tau``) and all 29 safe math functions
  (with ``log(x) = log10(x)``, ``log(x, base)``, ``ln(x) = math.log(x)``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import math
import re
from typing import Final

MAX_EXPR_LENGTH: Final[int] = 256
MAX_TOKENS: Final[int] = 160
MAX_DEPTH: Final[int] = 24
MAX_AST_NODES: Final[int] = 128
MAX_ABS_EXP: Final[int] = 128

MATH_EXPR_LIMITS: Final[dict[str, int]] = {
    "MAX_EXPR_LENGTH": MAX_EXPR_LENGTH,
    "MAX_TOKENS": MAX_TOKENS,
    "MAX_DEPTH": MAX_DEPTH,
    "MAX_AST_NODES": MAX_AST_NODES,
    "MAX_ABS_EXP": MAX_ABS_EXP,
}

_FACTORIAL_TABLE: Final[tuple[float, ...]] = (
    1.0,
    1.0,
    2.0,
    6.0,
    24.0,
    120.0,
    720.0,
    5040.0,
    40320.0,
    362880.0,
    3628800.0,
    39916800.0,
    479001600.0,
    6227020800.0,
    87178291200.0,
    1307674368000.0,
    20922789888000.0,
    355687428096000.0,
    6402373705728000.0,
    121645100408832000.0,
    2432902008176640000.0,
)

BUILTIN_CONSTANTS: Final[dict[str, float]] = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.pi * 2.0,
}

BLOCKED_IDENTIFIERS: Final[frozenset[str]] = frozenset(
    {
        "constructor",
        "prototype",
        "__proto__",
        "toString",
        "valueOf",
        "hasOwnProperty",
        "isPrototypeOf",
        "propertyIsEnumerable",
        "toLocaleString",
        "eval",
        "Function",
        "window",
        "globalThis",
        "document",
        "self",
        "global",
        "process",
    }
)

_SCI_EXP_LOOKAHEAD_RE = re.compile(r"^(?:[0-9]|[+-][0-9])")


def _is_blocked_identifier(name: str) -> bool:
    return name.startswith("__") or name in BLOCKED_IDENTIFIERS


def _finite_or_nan(val: float) -> float:
    if isinstance(val, complex) or isinstance(val, bool):
        return math.nan
    try:
        f = float(val)
    except (TypeError, ValueError, OverflowError):
        return math.nan
    return f if math.isfinite(f) else math.nan


def _safe_pow(base: float, exp: float) -> float:
    if not (math.isfinite(base) and math.isfinite(exp)):
        return math.nan
    if abs(exp) > MAX_ABS_EXP:
        return math.nan
    try:
        res = math.pow(base, exp)
    except (ValueError, OverflowError, ZeroDivisionError):
        return math.nan
    return _finite_or_nan(res)


def _safe_cbrt(x: float) -> float:
    if not math.isfinite(x):
        return math.nan
    if hasattr(math, "cbrt"):
        return _finite_or_nan(math.cbrt(x))
    if x == 0.0:
        return 0.0
    return _finite_or_nan(math.copysign(abs(x) ** (1.0 / 3.0), x))


def _safe_round(x: float) -> float:
    if not math.isfinite(x):
        return math.nan
    # JS Math.round rounds half toward +infinity: Math.floor(x + 0.5)
    return _finite_or_nan(float(math.floor(x + 0.5)))


def _safe_sign(x: float) -> float:
    if not math.isfinite(x):
        return math.nan
    if x > 0.0:
        return 1.0
    if x < 0.0:
        return -1.0
    return 0.0


def _safe_fact(n: float) -> float:
    if not math.isfinite(n) or n < 0.0 or n != math.floor(n):
        return math.nan
    idx = int(n)
    if idx >= len(_FACTORIAL_TABLE):
        return math.nan
    return _FACTORIAL_TABLE[idx]


def _safe_log(args: list[float]) -> float:
    if len(args) == 1:
        x = args[0]
        if not math.isfinite(x) or x <= 0.0:
            return math.nan
        try:
            return _finite_or_nan(math.log10(x))
        except (ValueError, OverflowError):
            return math.nan
    x, base = args[0], args[1]
    if not (math.isfinite(x) and math.isfinite(base)) or x <= 0.0 or base <= 0.0:
        return math.nan
    try:
        denom = math.log(base)
        if denom == 0.0 or not math.isfinite(denom):
            return math.nan
        return _finite_or_nan(math.log(x) / denom)
    except (ValueError, OverflowError, ZeroDivisionError):
        return math.nan


def _safe_clamp(args: list[float]) -> float:
    v, lo, hi = args[0], args[1], args[2]
    if not (math.isfinite(v) and math.isfinite(lo) and math.isfinite(hi)):
        return math.nan
    low = min(lo, hi)
    high = max(lo, hi)
    return min(high, max(low, v))


def _safe_mod(args: list[float]) -> float:
    a, b = args[0], args[1]
    if not (math.isfinite(a) and math.isfinite(b)) or b == 0.0:
        return math.nan
    try:
        return _finite_or_nan(math.fmod(math.fmod(a, b) + b, b))
    except (ValueError, ZeroDivisionError):
        return math.nan


def _safe_min(args: list[float]) -> float:
    for a in args:
        if not math.isfinite(a):
            return math.nan
    return min(args)


def _safe_max(args: list[float]) -> float:
    for a in args:
        if not math.isfinite(a):
            return math.nan
    return max(args)


def _safe_hypot(args: list[float]) -> float:
    for a in args:
        if not math.isfinite(a):
            return math.nan
    try:
        return _finite_or_nan(math.hypot(*args))
    except (ValueError, OverflowError):
        return math.nan


def _wrap1(fn: Callable[[float], float]) -> Callable[[list[float]], float]:
    def _caller(args: list[float]) -> float:
        x = args[0]
        if not math.isfinite(x):
            return math.nan
        try:
            return _finite_or_nan(fn(x))
        except (ValueError, OverflowError, ZeroDivisionError):
            return math.nan

    return _caller


def _wrap2(fn: Callable[[float, float], float]) -> Callable[[list[float]], float]:
    def _caller(args: list[float]) -> float:
        a, b = args[0], args[1]
        if not (math.isfinite(a) and math.isfinite(b)):
            return math.nan
        try:
            return _finite_or_nan(fn(a, b))
        except (ValueError, OverflowError, ZeroDivisionError):
            return math.nan

    return _caller


@dataclass(frozen=True, slots=True)
class _MathFnSpec:
    min_args: int
    max_args: int
    call: Callable[[list[float]], float]


SAFE_MATH_FUNCTIONS: Final[dict[str, _MathFnSpec]] = {
    "sin": _MathFnSpec(1, 1, _wrap1(math.sin)),
    "cos": _MathFnSpec(1, 1, _wrap1(math.cos)),
    "tan": _MathFnSpec(1, 1, _wrap1(math.tan)),
    "asin": _MathFnSpec(1, 1, _wrap1(math.asin)),
    "acos": _MathFnSpec(1, 1, _wrap1(math.acos)),
    "atan": _MathFnSpec(1, 1, _wrap1(math.atan)),
    "atan2": _MathFnSpec(2, 2, _wrap2(math.atan2)),
    "sinh": _MathFnSpec(1, 1, _wrap1(math.sinh)),
    "cosh": _MathFnSpec(1, 1, _wrap1(math.cosh)),
    "tanh": _MathFnSpec(1, 1, _wrap1(math.tanh)),
    "exp": _MathFnSpec(1, 1, _wrap1(math.exp)),
    "log": _MathFnSpec(1, 2, _safe_log),
    "log10": _MathFnSpec(1, 1, _wrap1(math.log10)),
    "log2": _MathFnSpec(1, 1, _wrap1(math.log2)),
    "ln": _MathFnSpec(1, 1, _wrap1(math.log)),
    "sqrt": _MathFnSpec(1, 1, _wrap1(math.sqrt)),
    "cbrt": _MathFnSpec(1, 1, _wrap1(_safe_cbrt)),
    "abs": _MathFnSpec(1, 1, _wrap1(abs)),
    "floor": _MathFnSpec(1, 1, _wrap1(lambda x: float(math.floor(x)))),
    "ceil": _MathFnSpec(1, 1, _wrap1(lambda x: float(math.ceil(x)))),
    "round": _MathFnSpec(1, 1, _wrap1(_safe_round)),
    "sign": _MathFnSpec(1, 1, _wrap1(_safe_sign)),
    "fact": _MathFnSpec(1, 1, _wrap1(_safe_fact)),
    "min": _MathFnSpec(2, 8, _safe_min),
    "max": _MathFnSpec(2, 8, _safe_max),
    "clamp": _MathFnSpec(3, 3, _safe_clamp),
    "mod": _MathFnSpec(2, 2, _safe_mod),
    "pow": _MathFnSpec(2, 2, _wrap2(_safe_pow)),
    "hypot": _MathFnSpec(2, 4, _safe_hypot),
}

assert len(SAFE_MATH_FUNCTIONS) == 29


class GeomExprError(ValueError):
    """Structured parse/validation error for scalar geometry expressions."""

    def __init__(self, code: str, message: str, column: int = 0, length: int = 1) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.column = column
        self.length = max(1, length)


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str  # "num" | "id" | "op" | "lparen" | "rparen" | "comma"
    col: int
    length: int
    value: float = 0.0
    text: str = ""


def _tokenize_math(raw: str) -> tuple[_Token, ...]:
    s = str(raw).strip()
    if not s:
        raise GeomExprError("empty", "Empty expression", 0, 1)
    if len(s) > MAX_EXPR_LENGTH:
        raise GeomExprError(
            "too_long",
            f"Expression exceeds {MAX_EXPR_LENGTH} characters",
            MAX_EXPR_LENGTH,
            len(s) - MAX_EXPR_LENGTH,
        )

    out: list[_Token] = []
    i = 0
    n = len(s)

    while i < n:
        ch = s[i]
        if ch.isspace():
            i += 1
            continue

        if len(out) >= MAX_TOKENS:
            raise GeomExprError("too_many_tokens", f"Expression exceeds {MAX_TOKENS} tokens", i, 1)

        # Number literal with strict scientific-notation lookahead [eE][+-]?[0-9]
        if ch.isdigit() or ch == ".":
            j = i
            dot_count = 0
            while j < n and (s[j].isdigit() or s[j] == "."):
                if s[j] == ".":
                    dot_count += 1
                j += 1
            if j < n and s[j] in ("e", "E"):
                tail = s[j + 1 : j + 3]
                if _SCI_EXP_LOOKAHEAD_RE.match(tail):
                    j += 1
                    if j < n and s[j] in ("+", "-"):
                        j += 1
                    while j < n and s[j].isdigit():
                        j += 1
            raw_num = s[i:j]
            if dot_count > 1 or raw_num == ".":
                raise GeomExprError("invalid_number", f"Invalid number literal {raw_num!r}", i, len(raw_num))
            try:
                num = float(raw_num)
            except ValueError as exc:
                raise GeomExprError(
                    "invalid_number", f"Invalid number literal {raw_num!r}", i, len(raw_num)
                ) from exc
            if not math.isfinite(num):
                raise GeomExprError("invalid_number", f"Non-finite number literal {raw_num!r}", i, len(raw_num))
            out.append(_Token("num", i, len(raw_num), value=num, text=raw_num))
            i = j
            continue

        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (s[j].isalnum() or s[j] == "_"):
                j += 1
            name = s[i:j]
            if _is_blocked_identifier(name):
                raise GeomExprError(
                    "blocked_identifier", f"Disallowed identifier {name!r}", i, len(name)
                )
            out.append(_Token("id", i, len(name), text=name))
            i = j
            continue

        if ch in ("+", "-", "*", "/", "^"):
            out.append(_Token("op", i, 1, text=ch))
            i += 1
            continue
        if ch == "(":
            out.append(_Token("lparen", i, 1, text=ch))
            i += 1
            continue
        if ch == ")":
            out.append(_Token("rparen", i, 1, text=ch))
            i += 1
            continue
        if ch == ",":
            out.append(_Token("comma", i, 1, text=ch))
            i += 1
            continue

        raise GeomExprError("unexpected_char", f"Unexpected character {ch!r}", i, 1)

    expanded: list[_Token] = []
    for idx, curr in enumerate(out):
        expanded.append(curr)
        if idx + 1 >= len(out):
            continue
        nxt = out[idx + 1]
        curr_ends_atom = (
            curr.kind == "num"
            or curr.kind == "rparen"
            or (curr.kind == "id" and curr.text not in SAFE_MATH_FUNCTIONS)
        )
        next_starts_atom = nxt.kind in ("num", "id", "lparen")
        if curr_ends_atom and next_starts_atom:
            if len(expanded) >= MAX_TOKENS:
                raise GeomExprError(
                    "too_many_tokens", f"Expression exceeds {MAX_TOKENS} tokens", nxt.col, nxt.length
                )
            expanded.append(_Token("op", nxt.col, 1, text="*"))

    return tuple(expanded)


@dataclass(frozen=True, slots=True)
class CompiledGeomExpr:
    """Compiled safe scalar geometry expression callable ``fn(env) -> float``."""

    fn: Callable[[Mapping[str, float | int]], float]
    free_vars: tuple[str, ...]
    normalized_expr: str
    uses_ambiguous_log: bool = False

    def __call__(self, env: Mapping[str, float | int] | None = None) -> float:
        return self.fn(env or {})


@dataclass(frozen=True, slots=True)
class CompileGeomExprResult:
    """Structured compilation result mirroring ``CompileMathExprDetailedResult``."""

    ok: bool
    compiled: CompiledGeomExpr | None = None
    error_code: str | None = None
    error_message: str | None = None
    column: int = 0
    length: int = 1


def compile_safe_geom_expr_detailed(raw_expr: str | int | float) -> CompileGeomExprResult:
    """Compile ``raw_expr`` into a zero-eval callable without raising."""
    if isinstance(raw_expr, bool):
        return CompileGeomExprResult(
            ok=False, error_code="unexpected_token", error_message="Boolean is not a scalar expression"
        )
    if isinstance(raw_expr, (int, float)):
        const_val = _finite_or_nan(float(raw_expr))
        compiled = CompiledGeomExpr(
            fn=lambda _env, c=const_val: c,
            free_vars=(),
            normalized_expr=str(const_val),
            uses_ambiguous_log=False,
        )
        return CompileGeomExprResult(ok=True, compiled=compiled)
    if not isinstance(raw_expr, str):
        return CompileGeomExprResult(
            ok=False,
            error_code="unexpected_token",
            error_message=f"Expected str or number, got {type(raw_expr).__name__}",
        )

    normalized_expr = raw_expr.strip()
    try:
        tokens = _tokenize_math(normalized_expr)
    except GeomExprError as exc:
        return CompileGeomExprResult(
            ok=False,
            error_code=exc.code,
            error_message=exc.message,
            column=exc.column,
            length=exc.length,
        )

    pos = 0
    depth = 0
    node_count = 0
    uses_ambiguous_log = False
    free_vars_ordered: list[str] = []
    free_vars_seen: set[str] = set()

    def count_node(tok: _Token | None = None) -> None:
        nonlocal node_count
        node_count += 1
        if node_count > MAX_AST_NODES:
            raise GeomExprError(
                "too_complex",
                f"Expression exceeds {MAX_AST_NODES} operations",
                tok.col if tok else 0,
                tok.length if tok else 1,
            )

    def enter_depth(tok: _Token | None = None) -> None:
        nonlocal depth
        depth += 1
        if depth > MAX_DEPTH:
            raise GeomExprError(
                "too_deep",
                f"Expression nesting exceeds maximum depth of {MAX_DEPTH}",
                tok.col if tok else 0,
                tok.length if tok else 1,
            )

    def exit_depth() -> None:
        nonlocal depth
        depth -= 1

    def peek() -> _Token | None:
        return tokens[pos] if pos < len(tokens) else None

    def consume() -> _Token:
        nonlocal pos
        if pos >= len(tokens):
            raise GeomExprError(
                "unexpected_eof", "Unexpected end of expression", len(normalized_expr), 1
            )
        t = tokens[pos]
        pos += 1
        return t

    EvalFn = Callable[[Mapping[str, float | int]], float]

    def parse_add_sub() -> EvalFn:
        left = parse_mul_div()
        while True:
            t = peek()
            if t is not None and t.kind == "op" and t.text in ("+", "-"):
                consume()
                count_node(t)
                right = parse_mul_div()
                prev_left = left
                if t.text == "+":
                    left = lambda env, l=prev_left, r=right: _finite_or_nan(l(env) + r(env))
                else:
                    left = lambda env, l=prev_left, r=right: _finite_or_nan(l(env) - r(env))
            else:
                break
        return left

    def parse_mul_div() -> EvalFn:
        left = parse_unary()
        while True:
            t = peek()
            if t is not None and t.kind == "op" and t.text in ("*", "/"):
                consume()
                count_node(t)
                right = parse_unary()
                prev_left = left
                if t.text == "*":
                    left = lambda env, l=prev_left, r=right: _finite_or_nan(l(env) * r(env))
                else:
                    def _div(env: Mapping[str, float | int], l: EvalFn = prev_left, r: EvalFn = right) -> float:
                        num = l(env)
                        denom = r(env)
                        if denom == 0.0 or not (math.isfinite(num) and math.isfinite(denom)):
                            return math.nan
                        return _finite_or_nan(num / denom)

                    left = _div
            else:
                break
        return left

    def parse_unary() -> EvalFn:
        t = peek()
        if t is not None and t.kind == "op" and t.text in ("+", "-"):
            consume()
            count_node(t)
            enter_depth(t)
            try:
                inner = parse_unary()
                if t.text == "-":
                    return lambda env, f=inner: _finite_or_nan(-f(env))
                return inner
            finally:
                exit_depth()
        return parse_pow()

    def parse_pow() -> EvalFn:
        base = parse_primary()
        t = peek()
        if t is not None and t.kind == "op" and t.text == "^":
            consume()
            count_node(t)
            enter_depth(t)
            try:
                exp_fn = parse_unary()
                return lambda env, b=base, e=exp_fn: _safe_pow(b(env), e(env))
            finally:
                exit_depth()
        return base

    def parse_primary() -> EvalFn:
        nonlocal uses_ambiguous_log
        t = consume()
        count_node(t)

        if t.kind == "num":
            val = t.value
            return lambda _env, v=val: v

        if t.kind == "lparen":
            enter_depth(t)
            try:
                inner = parse_add_sub()
                close = peek()
                if close is None or close.kind != "rparen":
                    raise GeomExprError(
                        "missing_rparen",
                        "Expected closing ')'",
                        close.col if close else len(normalized_expr),
                        close.length if close else 1,
                    )
                consume()
                return inner
            finally:
                exit_depth()

        if t.kind == "id":
            spec = SAFE_MATH_FUNCTIONS.get(t.text)
            if spec is not None:
                open_tok = peek()
                if open_tok is None or open_tok.kind != "lparen":
                    raise GeomExprError(
                        "missing_lparen",
                        f"Function '{t.text}' must be followed by '('",
                        t.col,
                        t.length,
                    )
                consume()
                enter_depth(open_tok)
                arg_fns: list[EvalFn] = []
                try:
                    nxt = peek()
                    if nxt is not None and nxt.kind != "rparen":
                        arg_fns.append(parse_add_sub())
                        while (c := peek()) is not None and c.kind == "comma":
                            consume()
                            arg_fns.append(parse_add_sub())
                    close = peek()
                    if close is None or close.kind != "rparen":
                        raise GeomExprError(
                            "missing_rparen",
                            f"Unclosed argument list for '{t.text}'",
                            close.col if close else len(normalized_expr),
                            close.length if close else 1,
                        )
                    consume()
                finally:
                    exit_depth()

                if len(arg_fns) < spec.min_args or len(arg_fns) > spec.max_args:
                    expected = (
                        str(spec.min_args)
                        if spec.min_args == spec.max_args
                        else f"{spec.min_args}..{spec.max_args}"
                    )
                    raise GeomExprError(
                        "wrong_arity",
                        f"Function '{t.text}' expects {expected} argument(s), got {len(arg_fns)}",
                        t.col,
                        t.length,
                    )
                if t.text == "log" and len(arg_fns) == 1:
                    uses_ambiguous_log = True
                if len(arg_fns) == 1:
                    arg0 = arg_fns[0]
                    return lambda env, s=spec, a0=arg0: s.call([a0(env)])
                frozen_args = tuple(arg_fns)
                return lambda env, s=spec, afs=frozen_args: s.call([af(env) for af in afs])

            if t.text in BUILTIN_CONSTANTS:
                cval = BUILTIN_CONSTANTS[t.text]
                return lambda _env, c=cval: c

            ident = t.text
            if ident not in free_vars_seen:
                free_vars_seen.add(ident)
                free_vars_ordered.append(ident)

            def _lookup(env: Mapping[str, float | int], key: str = ident) -> float:
                if key not in env:
                    return math.nan
                raw_v = env[key]
                if isinstance(raw_v, bool) or not isinstance(raw_v, (int, float)):
                    return math.nan
                fv = float(raw_v)
                return fv if math.isfinite(fv) else math.nan

            return _lookup

        raise GeomExprError("unexpected_token", "Unexpected token in expression", t.col, t.length)

    try:
        ast_fn = parse_add_sub()
        if pos < len(tokens):
            trailing = tokens[pos]
            raise GeomExprError(
                "trailing_tokens",
                "Trailing unexpected tokens in math expression",
                trailing.col,
                trailing.length,
            )
    except GeomExprError as exc:
        return CompileGeomExprResult(
            ok=False,
            error_code=exc.code,
            error_message=exc.message,
            column=exc.column,
            length=exc.length,
        )

    compiled = CompiledGeomExpr(
        fn=ast_fn,
        free_vars=tuple(free_vars_ordered),
        normalized_expr=normalized_expr,
        uses_ambiguous_log=uses_ambiguous_log,
    )
    return CompileGeomExprResult(ok=True, compiled=compiled)


def compile_safe_geom_expr(raw_expr: str | int | float) -> CompiledGeomExpr:
    """Compile ``raw_expr`` into a ``CompiledGeomExpr`` or raise ``GeomExprError``."""
    res = compile_safe_geom_expr_detailed(raw_expr)
    if not res.ok or res.compiled is None:
        raise GeomExprError(
            res.error_code or "unexpected_token",
            res.error_message or "Invalid math expression",
            res.column,
            res.length,
        )
    return res.compiled


def eval_geom_expr(
    raw_expr: str | int | float,
    env: Mapping[str, float | int] | None = None,
) -> float:
    """Compile and evaluate ``raw_expr`` against scalar ``env``, returning ``float`` (or ``NaN``)."""
    compiled = compile_safe_geom_expr(raw_expr)
    return compiled(env or {})


def validate_expr_ast(expr: str) -> list[str]:
    """Validate ``expr`` against the safe scalar AST whitelist. Returns ``[]`` if valid."""
    if not isinstance(expr, str):
        return [f"Expression must be a string, got {type(expr).__name__}"]
    res = compile_safe_geom_expr_detailed(expr)
    if res.ok:
        return []
    return [f"{res.error_code or 'invalid_expr'}: {res.error_message or 'Invalid expression'}"]


def extract_expr_identifiers(expr: str) -> list[str]:
    """Return free variable identifiers referenced in ``expr`` (in order of appearance)."""
    res = compile_safe_geom_expr_detailed(expr)
    if not res.ok or res.compiled is None:
        return []
    return list(res.compiled.free_vars)


__all__ = [
    "BLOCKED_IDENTIFIERS",
    "BUILTIN_CONSTANTS",
    "CompileGeomExprResult",
    "CompiledGeomExpr",
    "GeomExprError",
    "MATH_EXPR_LIMITS",
    "MAX_ABS_EXP",
    "MAX_AST_NODES",
    "MAX_DEPTH",
    "MAX_EXPR_LENGTH",
    "MAX_TOKENS",
    "SAFE_MATH_FUNCTIONS",
    "compile_safe_geom_expr",
    "compile_safe_geom_expr_detailed",
    "eval_geom_expr",
    "extract_expr_identifiers",
    "validate_expr_ast",
]
