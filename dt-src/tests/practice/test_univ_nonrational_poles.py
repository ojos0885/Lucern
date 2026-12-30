"""One-sided convergence at poles of nonrational integrands."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("problem", "finite"),
    [
        (r"\int_0^{\pi} 1/\cos^2(x) dx", "0"),
        (r"\int_0^2 1/\cos^2(x) dx", "tan(2)"),
        (r"\int_2^0 \sec^2 x dx", "-tan(2)"),
        (r"\int_{-1}^1 1/\sin^2 x dx", "-2*cot(1)"),
        (r"\int_{-1}^1 \cot(x) dx", "0"),
        (r"\int_0^{\pi} \tan x dx", "0"),
        (r"\int_{-\pi}^{\pi} 1/\sin x dx", "0"),
        (r"\int_0^1 1/\sin^2(2x-1) dx", "-cot(1)"),
        (r"\int_0^1 1/\sqrt{x^2} dx", "1"),
        (r"\int_{-1}^1 1/|x| dx", "0"),
        (r"\int_0^2 1/|x-1| dx", "0"),
        (r"\int_0^1 1/x^{3/2} dx", "-2"),
        (r"\int_1^{+\infty} 1/\sqrt{x} dx", "-2"),
        (r"\int_0^1 1/(x\ln x) dx", "0"),
        (r"\int_{-1}^1 \exp(x)/x^2 dx", "0"),
        (r"\int_{-1}^1 1/\sinh(x) dx", "0"),
    ],
)
def test_local_poles_are_not_replaced_by_equal_endpoint_values(problem, finite):
    assert verify_univ_calc_answer(problem, "发散", checker="check_improper_integral").passed
    for wrong in (finite, "收敛"):
        assert not verify_univ_calc_answer(problem, wrong, checker="check_improper_integral").passed


@pytest.mark.parametrize(
    ("problem", "value"),
    [
        (r"\int_0^1 1/\cos^2 x dx", "tan(1)"),
        (r"\int_2^3 \sec^2 x dx", "tan(3)-tan(2)"),
        (r"\int_0^1 \cos(x)/\cos(x) dx", "1"),
        (r"\int_{-1}^1 \sin(x)/x dx", "1.892166140734366"),
        (r"\int_0^1 1/\sqrt{x} dx", "2"),
        (r"\int_{-1}^1 1/\sqrt{|x|} dx", "4"),
        (r"\int_0^2 1/\sqrt{|x-1|} dx", "4"),
        (r"\int_0^1 \ln x dx", "-1"),
        (r"\int_1^{+\infty} 1/x^{3/2} dx", "2"),
        (r"\int_0^1 1/\sqrt{1-x^2} dx", r"\pi/2"),
        (r"\int_0^{\pi} \sin x dx", "2"),
    ],
)
def test_removable_holes_and_integrable_endpoints_still_work(problem, value):
    assert not verify_univ_calc_answer(problem, "发散", checker="check_improper_integral").passed
    assert verify_univ_calc_answer(problem, value, checker="check_improper_integral").passed
