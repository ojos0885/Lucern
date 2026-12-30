"""Only exact multiples of π/2 give quadrantal values in numeric physics answers."""

import pytest

from deeptutor.services.practice.stem_verifiers.physics import (
    parse_quantity_with_unit,
    verify_physics_answer,
)


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("0", "sin(pi)"),
        ("0", "cos(pi/2)"),
        ("0 C", "sin(2*pi) C"),
        ("0 J", "cos(-3*pi/2) J"),
        ("0 m/s^2", "tan(pi) m/s^2"),
        ("0 N", "cos((1/2)*pi) N"),
        ("1 A", "sin(pi/2) A"),
        ("-1 J", "sin(3*pi/2) J"),
        ("0 m", "sin(pi/2+pi/2) m"),
        ("0 m", r"cos(\frac{3\pi}{2}) m"),
        ("0 V", "sin(π) V"),
        ("0 m", "sin(-pi/3*3) m"),
    ],
)
def test_exact_quadrantal_direction_components(expected, answer):
    assert verify_physics_answer(expected, answer).passed


@pytest.mark.parametrize(
    "tiny",
    [
        "sin(1e-20)",
        "cos(1.5707963267948966)",
        "sin(3.141592653589793)",
        "sin(pi+1e-8)",
        "sin(pi*0.999999999)",
        "tan(pi*1.0000001)",
    ],
)
def test_near_zero_is_not_exactly_zero(tiny):
    assert not verify_physics_answer("0 C", tiny + " C").passed


@pytest.mark.parametrize(
    "undefined",
    [
        "tan(pi/2)",
        "tan(3*pi/2)",
        "1/sin(pi)",
        "1/cos(pi/2)",
        "1/tan(pi)",
        "0/sin(pi)",
        "1/(1/sin(pi))",
        "(sin(pi))^0",
    ],
)
def test_undefined_at_a_quadrantal_angle_cannot_be_a_finite_quantity(undefined):
    assert parse_quantity_with_unit(undefined + " m") is None
    assert not verify_physics_answer("0 m", undefined + " m").passed
