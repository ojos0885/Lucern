"""Exercise the irreducible quadratic family before a filter retry can hide it."""

import pytest
import sympy as sp

from deeptutor.services.practice.calc_drill import DEFAULT_UGLY_FILTER, generate_problem
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer
from deeptutor.services.practice.stem_verifiers.univ_stem import _parse_calc_sympy


class _Attempts:
    def __init__(self):
        self.candidates = []

    def is_clean_problem(self, **kwargs):
        self.candidates.append(kwargs["expressions"])
        return DEFAULT_UGLY_FILTER.is_clean_problem(**kwargs)


@pytest.mark.parametrize(
    ("level", "seed", "a", "b", "pole", "radius"),
    [
        (130, 0, 3, -4, -1, 4),
        (131, 1, -3, 1, -4, 4),
        (131, 2, -3, -3, 1, 3),
        (134, 3, -2, 2, 5, 1),
        (134, 4, 1, -3, 2, 2),
        (133, 5, 2, -4, 3, 1),
        (136, 7, -2, 3, -5, 1),
        (131, 26, -1, 3, 5, 1),
        # The leading coefficient A + 2B can vanish.
        (134, 37, -4, 2, 3, 1),
        (136, 41, 2, -1, -3, 3),
    ],
)
def test_linear_and_irreducible_quadratic_fit_on_the_first_draw(level, seed, a, b, pole, radius):
    attempts = _Attempts()
    item = generate_problem(level, seed, ugly_filter=attempts)
    assert len(attempts.candidates) == 1, (level, seed, item.expected_latex)
    integrand, primitive = attempts.candidates[0]
    x = sp.Symbol("x", real=True)
    quadratic = x**2 + radius**2
    assert primitive == a * sp.log(sp.Abs(x - pole)) + b * sp.log(quadratic)
    numerator, denominator = sp.fraction(integrand)
    assert denominator == (x - pole) * quadratic
    assert numerator == sp.expand(numerator)
    assert sp.cancel(integrand - a / (x - pole) - 2 * b * x / quadratic) == 0
    printed = _parse_calc_sympy(item.prompt_latex.removeprefix(r"\int ").removesuffix(r" \, dx"))
    assert printed is not None and sp.cancel(printed - integrand) == 0
    assert DEFAULT_UGLY_FILTER.is_clean_expr(integrand)
    assert _verify_problem_answer(item, item.expected_latex)[0]
    linear = f"{a}*ln(abs(x-({pole})))"
    term = f"({b})*ln(x^2+{radius**2})"
    assert _verify_problem_answer(item, f"{term}+{linear} + C")[0]
    for wrong in (
        f"{linear}+{term}",
        f"{linear}-{term}+C",
        f"{linear}+C",
        f"{linear}+{term}+0/(x^2)+C",
    ):
        assert not _verify_problem_answer(item, wrong)[0]


def test_filter_still_rejects_uncombined_product():
    x = sp.Symbol("x", real=True)
    bloated = (3 * x**2 - 8 * x * (x + 1) + 48) / ((x + 1) * (x**2 + 16))
    assert not DEFAULT_UGLY_FILTER.is_clean_expr(bloated)
