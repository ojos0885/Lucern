"""Physics notation preserves grouping when applying units and powers."""

import pytest

from deeptutor.services.practice.stem_verifiers.physics import verify_physics_answer


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("3.14159 m", "π m"),
        ("0.75 m", r"\dfrac {3} {4}\,\mathrm{m}"),
        ("1/2 N", r"\sqrt {\frac {1}{4}} \mathrm{N}"),
        ("sqrt(3)/2 m", r"\frac{\sqrt{3}}{2}\,m"),
        (r"1/\sqrt{2} m", r"\frac{\sqrt{2}}{2} m"),
        (r"\frac{1}{\sqrt{2}} A", "sqrt(2)/2 A"),
        (r"-\frac{1}{\sqrt{2}} N", r"\frac{-\sqrt{2}}{2} N"),
        ("2*pi m", "2π m"),
        ("pi/2 m", r"\frac{\pi}{2}\,\mathrm{m}"),
        (r"\frac{3}{2} m/s", r"1.5\,\mathrm{m}\,\mathrm{s}^{-1}"),
        ("3.14159 m/s", r"\pi\,\mathrm{m/s}"),
        ("2*pi m", "2π米"),
        ("5 m/s", "5 米/秒"),
    ],
)
def test_numeric_tex_and_unicode_preserve_units(expected, answer):
    assert verify_physics_answer(expected, answer).passed


@pytest.mark.parametrize(
    ("expected", "wrong"),
    [
        ("2*pi m", "2 m"),
        ("pi/2 m", "pi/2 s"),
        ("-sqrt(2)/2 A", "sqrt(2)/2 A"),
        ("1 m", r"\frac{1}{} m"),
        ("1 m", r"\frac{1}{0} m"),
        ("1 m", r"\sqrt{1 m"),
        ("1 m", r"\sqrtt{1} m"),
        ("1 m/s", "1 m*s"),
        ("1 m/s", "1 m/s^2"),
        ("1 m/s", r"1\,\mathrm{s/m}"),
    ],
)
def test_a_wrong_sign_factor_unit_or_underflow_is_not_a_match(expected, wrong):
    assert not verify_physics_answer(expected, wrong).passed


@pytest.mark.parametrize(
    ("reference", "given", "valid"),
    [
        ("9/4", r"\frac{3}{2}^2", True),
        ("3/4", r"\frac{3}{2}^2", False),
        ("4/3", r"1/\frac{3}{4}", True),
        ("1/12", r"1/\frac{3}{4}", False),
        ("(a/b)^2", r"\frac{a}{b}^2", True),
        ("a/b^2", r"\frac{a}{b}^2", False),
        ("(m+M)*g/2", r"\dfrac{m+M}{2}g", True),
        ("-a/b", r"\tfrac{-a}{b}", True),
        ("p*i*r", r"\pi r", False),
        ("2*pi*r", "2πr", True),
    ],
)
def test_a_fraction_is_one_factor_in_a_physics_formula(reference, given, valid):
    assert verify_physics_answer(reference, given, checker="check_symbolic_formula").passed is valid
