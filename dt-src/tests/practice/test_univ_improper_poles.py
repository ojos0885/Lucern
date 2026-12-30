"""Ordinary integrals never silently become principal values across poles."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("problem", "wrong"),
    [
        (r"\int_{-1}^{1} \frac{1}{x^2} dx", "-2"),
        (r"\int_1^{-1} 1/x^2 dx", "2"),
        (r"\int_0^2 1/(x-1)^2 dx", "-2"),
        (r"\int_{-1}^1 x^{-3} dx", "0"),
        (r"\int_0^2 1/(x-1)^3 dx", "0"),
        (r"\int_{-1}^1 dx/x", "0"),
        (r"\int_{-1}^1 1/x dx", "0"),
        (r"\int_{-1}^1 1/|x| dx", "0"),
        (r"\int_{0}^1 1/x dx", "收敛"),
        (r"\int_1^3 1/(x-1) dx", "1"),
        (r"\int_{-2}^2 1/(x^2-1) dx", "-log(3)"),
        (r"\int_0^{\pi} \tan(x) dx", "0"),
        (r"\int_0^{\pi} 1/\cos^2(x) dx", "0"),
        (r"\int_{-1}^1 \sqrt{x} dx", "0"),
        (r"\int_0^1 \log(-x) dx", "-1"),
    ],
)
def test_no_undefined_integrals(problem, wrong):
    result = verify_univ_calc_answer(problem, wrong, checker="check_interior_singularity")
    assert result is not None and not result.passed


@pytest.mark.parametrize(
    ("problem", "answer"),
    [
        (r"\int_1^2 1/x^2 dx", "1/2"),
        (r"\int_2^1 1/x^2 dx", "-1/2"),
        (r"\int_{-2}^{-1} 1/x dx", "-ln(2)"),
        (r"\int_0^1 1/(x+1)^2 dx", "1/2"),
        (r"\int_{-1}^1 1/(x^2+1) dx", r"\pi/2"),
        (r"\int_0^1 1/\sqrt{x} dx", "2"),
        (r"\int_0^1 1/\sqrt{1-x} dx", "2"),
        (r"\int_0^1 \ln(x) dx", "-1"),
        (r"\int_{-1}^{1} |x| dx", "1"),
        (r"\int_0^2 \frac{x^2-1}{x-1} dx", "4"),
        (r"\int_0^{+\infty} e^{-x} dx", "1"),
        (r"\int_1^{+\infty} 1/x^2 dx", "1"),
        (r"\int_0^{\pi} \sin x dx", "2"),
        (r"\int_0^1 \sec^2(x) dx", "tan(1)"),
        (r"\int_{0}^{1} \frac{1}{1+x^2} \, dx", r"\pi/4"),
    ],
)
def test_integrable_singularities_and_regular_intervals(problem, answer):
    assert verify_univ_calc_answer(problem, answer, checker="check_interior_singularity").passed


@pytest.mark.parametrize(
    ("expected", "answer", "ok"),
    [
        ("发散", "收敛", False),
        ("收敛", "发散", False),
        ("converges", "DNE", False),
        ("diverges", "convergent", False),
        ("DNE", "0", False),
        ("0", "DNE", False),
        ("DNE", r"+\infty", False),
        ("收敛", "1", False),
        ("1", "收敛", False),
        ("发散", "diverges", True),
        ("收敛", "convergent", True),
        (r"-\infty", "+∞", False),
        (r"+\infty", "-∞", False),
        ("∞", "正无穷", True),
        (r"-\infty", "负无穷", True),
    ],
)
def test_special_conclusions_and_signs(expected, answer, ok):
    assert verify_univ_calc_answer(expected, answer, checker="check_limit_exact").passed is ok


@pytest.mark.parametrize(
    "problem",
    [
        r"\int_{-1}^{1} 1/x^2 dx",
        r"\int_1^{-1} 1/x dx",
        r"\int_1^3 (x-2)^{-3} dx",
        r"\int_{-2}^2 1/(x^2-1) dx",
        r"\int_0^1 1/x dx",
        r"\int_0^1 1/(1-x) dx",
        r"\int_{-\infty}^{+\infty} 1/x^2 dx",
        r"\int_0^{\pi} 1/(2*x-1)^2 dx",
    ],
)
def test_rational_pole_requires_divergence_not_a_principal_value(problem):
    result = verify_univ_calc_answer(problem, "发散", checker="check_interior_singularity")
    assert result.passed
    for wrong in ("收敛", "0", "-2"):
        assert not verify_univ_calc_answer(
            problem, wrong, checker="check_interior_singularity"
        ).passed


@pytest.mark.parametrize(
    "problem",
    [
        r"\int_0^2 \frac{x^2-1}{x-1} dx",
        r"\int_0^{1} \ln(x) dx",
        r"\int_0^1 1/\sqrt{x} dx",
        r"\int_{-1}^1 |x| dx",
        r"\int_1^2 1/x^2 dx",
        r"\int_{1}^{2} \frac{1}{x^2+1} dx",
    ],
)
def test_removable_or_integrable_singularities_do_not_prove_divergence(problem):
    assert not verify_univ_calc_answer(problem, "发散", checker="check_interior_singularity").passed


@pytest.mark.parametrize(
    ("problem", "expected"),
    [
        (r"\int_1^{+\infty} 1/x dx", "发散"),
        (r"\int_{-\infty}^{+\infty} x/(x^2+1) dx", "diverges"),
        (r"\int_0^{+\infty} 1/(x+1) dx", "发散"),
        (r"\int_0^{+\infty} 2x dx", "发散"),
        (r"\int_{-\infty}^0 1 dx", "发散"),
        (r"\int_1^{+\infty} x/(x^2+1)^2 dx", "1/4"),
        (r"\int_{-\infty}^{+\infty} 1/(x^2+1) dx", r"\pi"),
        (r"\int_1^{+\infty} 1/x^3 dx", "1/2"),
        (r"\int_1^{+\infty} 0 dx", "0"),
    ],
)
def test_rational_tails_at_infinity(problem, expected):
    assert verify_univ_calc_answer(problem, expected, checker="check_improper_integral").passed
    wrong = "0" if expected in ("发散", "diverges") else "发散"
    assert not verify_univ_calc_answer(problem, wrong, checker="check_improper_integral").passed
