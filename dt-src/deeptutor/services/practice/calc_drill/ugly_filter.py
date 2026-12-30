"""UglyNumberFilter: rejects ugly/blowup SymPy expressions and coordinates bounded retries."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import math
from typing import Any

from deeptutor.services.practice.math_verifier import _est_terms

from .base import CalcLevelSpec, CalcProblem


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
        if expr is None:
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

        return True

    def is_clean_expr(self, expr: Any) -> bool:
        """Return True iff a SymPy expression / Matrix / sequence passes all numerical & structural bounds."""
        import sympy as sp

        if expr is None:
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
        return 0 < len(s) <= self.max_latex_len

    def is_clean_problem(
        self,
        *,
        expressions: tuple[Any, ...] = (),
        prompt_latex: str = "",
        expected_latex: str = "",
    ) -> bool:
        if prompt_latex and not self.is_clean_latex(prompt_latex):
            return False
        if expected_latex and not self.is_clean_latex(expected_latex):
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
            if flt.is_clean_problem(
                expressions=exprs,
                prompt_latex=problem.prompt_latex,
                expected_latex=problem.expected_latex,
            ):
                problem.seed = int(seed)
                return problem
    raise ValueError(f"No clean problem for {level.code} after {len(seen)} candidates")
