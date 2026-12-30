"""UglyNumberFilter: rejects ugly/blowup SymPy expressions and coordinates bounded retries."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import math
import re
from typing import Any

from deeptutor.services.practice.math_verifier import _est_terms

from .base import CalcLevelSpec, CalcProblem


def _defined_numeric_parts(expr: Any, sp: Any) -> bool:
    """Inspect literal subexpressions without assigning a domain to any variable."""
    # Check inner nodes first. Asking SymPy about the assumptions of an
    # outer power can itself fail if it contains an unevaluated log(0).
    for part in sp.postorder_traversal(expr):
        if part.func == sp.log:
            if part.args[0].is_nonpositive:
                return False
            if len(part.args) == 2 and (part.args[1].is_nonpositive or part.args[1] == 1):
                return False
        if not isinstance(part, (sp.Pow, sp.Function)) or part.free_symbols:
            continue
        if isinstance(part, sp.Pow) and part.base.is_zero and part.exp.is_nonpositive:
            return False
        if part.func in (sp.tan, sp.sec) and sp.cos(part.args[0]).is_zero:
            return False
        if part.func in (sp.cot, sp.csc) and sp.sin(part.args[0]).is_zero:
            return False
        if part.is_finite is False or part.is_real is False:
            return False
    return True


_ZERO = r"(?:0+(?:\.0*)?|\.0+)"
_NON_FINITE = re.compile(r"(?<![A-Za-z])(?:nan|zoo|oo|inf)(?![A-Za-z])", re.IGNORECASE)
_NON_POSITIVE_LOG = re.compile(rf"\\(?:ln|log)[({{](?:\+?{_ZERO}|-(?:\d+(?:\.\d*)?|\.\d+))[)}}]")


def _clean_latex_groups(text: str) -> bool:
    """Match TeX groups, including nested fractions. Escaped braces are literal."""
    stack: list[int] = []
    groups: dict[int, int] = {}
    for token in re.finditer(r"\\.|[{}]", text):
        if token[0] == "{":
            stack.append(token.start())
        elif token[0] == "}":
            if not stack:
                return False
            start = stack.pop()
            body = text[start + 1 : token.start()]
            if not body:
                return False
            groups[token.end()] = start
            if re.fullmatch(rf"[+-]?{_ZERO}", body):
                # Look behind the whole numerator, not just its final brace.
                numerator = groups.get(start, start - 1)
                if re.search(r"\\[td]?frac$", text[:numerator]):
                    return False
    return not stack


_UNIT_COEFFICIENT = re.compile(
    r"((?:^|[+(={,\-]|\\\\|\\begin\{cases\})\s*)1(?=[xyzktnuvwXY]|e\^|\(|\\(?:sin|cos|tan)\b)"
)


def _tidy_generated_prompt(latex: str) -> str:
    """Omit unit multipliers only in generated arithmetic terms.

    Preserve indices, decimal digits, exponents and all integral/sum bounds.
    The only redundant first powers here are those of parenthesized factors.
    """
    return _UNIT_COEFFICIENT.sub(r"\1", latex).replace(")^{1}", ")")


@dataclass(frozen=True, slots=True)
class UglyNumberFilter:
    """Reject ugly coefficients, deep nested radicals, complex/infinite sentinels, and term blowups."""

    max_numerator_abs: int = 999
    max_denominator: int = 999
    max_radical_depth: int = 2
    max_term_count: int = 12
    max_latex_len: int = 160

    def _radical_depth(self, expr: Any, sp: Any) -> int:
        if not getattr(expr, "args", ()):
            return 0
        add_depth = 0
        if isinstance(expr, sp.Pow):
            exp = expr.exp
            is_rad = False
            if isinstance(exp, sp.Rational) and not exp.is_integer:
                is_rad = True
            elif isinstance(exp, sp.Float) and not exp.is_integer:
                is_rad = True
            if is_rad:
                add_depth = 1
        child_max = max((self._radical_depth(arg, sp) for arg in expr.args), default=0)
        return add_depth + child_max

    def _check_scalar_expr(self, expr: Any, sp: Any) -> bool:
        if not isinstance(expr, sp.Expr):
            return False
        if expr.has(sp.oo, -sp.oo, sp.zoo, sp.nan, sp.I):
            return False

        for r in expr.atoms(sp.Rational):
            if abs(int(r.p)) > self.max_numerator_abs or int(r.q) > self.max_denominator:
                return False

        for n in expr.atoms(sp.Integer):
            if abs(int(n)) > self.max_numerator_abs:
                return False

        for f in expr.atoms(sp.Float):
            try:
                fv = float(f)
            except (TypeError, ValueError, OverflowError):
                return False
            if not math.isfinite(fv) or abs(fv) > float(self.max_numerator_abs):
                return False

        if self._radical_depth(expr, sp) > self.max_radical_depth:
            return False

        if _est_terms(expr, self.max_term_count + 1) > self.max_term_count:
            return False

        try:
            return _defined_numeric_parts(expr, sp)
        except (ArithmeticError, TypeError, ValueError, RecursionError):
            return False

    def is_clean_expr(self, expr: Any) -> bool:
        """Return True iff a SymPy expression / Matrix / sequence passes all numerical & structural bounds."""
        import sympy as sp

        if expr is None or isinstance(expr, bool):
            return False
        if isinstance(expr, (int, float)):
            if isinstance(expr, float) and not math.isfinite(expr):
                return False
            return abs(expr) <= self.max_numerator_abs
        if isinstance(expr, sp.MatrixBase):
            entries = list(expr)
            if not entries:
                return False
            return all(self._check_scalar_expr(entry, sp) for entry in entries)
        if isinstance(expr, (list, tuple)):
            if not expr:
                return False
            return all(self.is_clean_expr(item) for item in expr)
        if isinstance(expr, sp.Basic):
            return self._check_scalar_expr(expr, sp)
        return False

    def is_clean_latex(self, latex_str: str) -> bool:
        s = str(latex_str or "").strip()
        if not s or len(s) > self.max_latex_len or _NON_FINITE.search(s):
            return False
        text = re.sub(r"\s+|\\(?:left|right)\b", "", s)
        return (
            s == _tidy_generated_prompt(s)
            and _clean_latex_groups(text)
            and not _NON_POSITIVE_LOG.search(text)
            and not re.search(r"\\sqrt\{-(?:[1-9]\d*|0\.\d*[1-9]\d*)\}", text)
        )

    def is_clean_problem(
        self,
        *,
        expressions: tuple[Any, ...] = (),
        prompt_latex: str = "",
        expected_latex: str = "",
    ) -> bool:
        if prompt_latex and not self.is_clean_latex(prompt_latex):
            return False
        if expected_latex and (
            not self.is_clean_latex(expected_latex)
            or r"\infty" in expected_latex
            or "∞" in expected_latex
        ):
            return False
        for expr in expressions:
            if not self.is_clean_expr(expr):
                return False
        return True


DEFAULT_UGLY_FILTER = UglyNumberFilter()


def generate_with_filter(
    builder: Callable[[int], tuple[CalcProblem, tuple[Any, ...]]],
    level: CalcLevelSpec,
    seed: int,
    *,
    ugly_filter: UglyNumberFilter | None = None,
    max_retries: int = 8,
) -> CalcProblem:
    """Try the requested sequence, then the level's usual filtered canonical sequence."""
    flt = ugly_filter or DEFAULT_UGLY_FILTER
    seen: set[int] = set()
    # A raw canonical draw can itself be rejected (e.g. level 92 yields 2916).
    # Always apply the caller's filter, including on the fallback path.
    for base, count in ((abs(int(seed)), max_retries), (level.canonical_seed, 8)):
        for attempt in range(count):
            candidate = (base + attempt * 1009) % 2_147_483_647
            if candidate in seen:
                continue
            seen.add(candidate)
            problem, exprs = builder(candidate)
            problem.prompt_latex = _tidy_generated_prompt(problem.prompt_latex)
            if flt.is_clean_problem(
                expressions=exprs,
                prompt_latex=problem.prompt_latex,
                expected_latex=problem.expected_latex,
            ):
                problem.seed = int(seed)
                return problem
    raise ValueError(f"No clean problem for {level.code} after {len(seen)} candidates")
