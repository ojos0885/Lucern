"""A definite integral must include the whole expected expression."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("problem", "answer"),
    [
        (r"\int_{0}^{\frac{\pi}{2}} \cos x \,\mathrm{d}x", "1"),
        (r"\int_{\frac{1}{2}}^1 2x dx", "3/4"),
        (r"\int_0^{\sqrt{2}} 2x dx", "2"),
        (r"$\int_{0}^{1} x^2\, dx$", "1/3"),
        (r"\int_0^1 dx", "1"),
    ],
)
def test_bound_groups_and_differentials(problem, answer):
    assert verify_univ_calc_answer(problem, answer).passed


@pytest.mark.parametrize(
    "problem",
    [
        r"\int_0^{1 2x dx",
        r"\int_0^1 2x dx = 5",
        r"2 \int_0^1 2x dx",
        r"\int_0^1 2x dx + 2",
        r"\int_0^1 2x dx - 2",
        r"\int_0^1 2x dx+ \int_1^2 2x dx",
        r"\int_0^1 2x dx （不对）",
        r"\int_0^1 2x dx * 0",
        r"\int_0^1 2x dy",
    ],
)
def test_formula_is_consumed_in_full(problem):
    assert not verify_univ_calc_answer(problem, "1").passed
