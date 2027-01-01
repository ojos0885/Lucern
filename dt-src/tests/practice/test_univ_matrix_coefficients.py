"""Matrix coefficients may be rational or reciprocal without allowing matrix division."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    ("reference", "valid", "invalid"),
    [
        ("A/a", "a^{-1}A", "a*A"),
        ("A/a", "a^(-1)*A", "a^(-2)*A"),
        ("A/a^2", "a^{-2}*A", "-a^{-2}*A"),
        ("A/(a*b)", "(a*b)^{-1} A", "(a+b)^{-1} A"),
        ("A/(2*a)", r"\dfrac{1}{2a}A", r"\dfrac{2}{a}A"),
        ("(a*A)^(-1)", "a^{-1} A^{-1}", "a A^{-1}"),
        ("-A/2", r"\tfrac{-1}{2}A", r"\tfrac{1}{2}A"),
        ("-A/2", r"-\frac {1} {2} A", r"-\frac {1} {0} A"),
        ("-A/2", r"\dfrac{A}{-2}", r"\dfrac{2}{-A}"),
        ("(A+B)/3", r"\tfrac{A+B}{3}", r"\tfrac{A+B}{3I}"),
        ("(A+B)/3", r"\frac{1}{3}(A+B)", r"\frac{1}{3}A+B"),
        ("A/6", r"\frac{\frac{A}{2}}{3}", r"\frac{\frac{A}{2}}{3B}"),
        ("A/2", "2^{-1}A", "0^{-1}A"),
        ("A/2", "0.5A", "(1-1)^{-1}A"),
    ],
)
def test_equivalent_scalar_division(reference, valid, invalid):
    assert _grade(reference, valid)
    assert not _grade(reference, invalid)
