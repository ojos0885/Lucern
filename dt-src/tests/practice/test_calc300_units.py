"""A unit is optional only when the exercise supplies the target unit."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_univ_calc_answer


@pytest.mark.parametrize(
    ("expected", "question", "context", "accepted", "rejected"),
    [
        (r"2\pi", "结果单位：cm", {}, r"2π\,\mathrm{cm}", "2 cm"),
        (r"2\pi", "结果单位：cm", {}, "2pi", "2π mm"),
        (r"\pi/2", "", {"unit": "rad"}, "π/2 rad", "π/2 °"),
        ("2e", "", {"expected_unit": "m"}, r"2\mathrm{e}\,\mathrm{m}", "2 m"),
        (r"e^2", "", {"unit_suffix": "s"}, "exp(2)s", "exp(-2) s"),
        (r"\sqrt{2}/2", "单位为米", {}, r"\frac1{\sqrt{2}} 米", "1.41421356 m"),
        ("1/2", "单位：cm²", {}, r"0.5\,\mathrm{cm}^{2}", "0.5 cm"),
        ("1/2", "单位：cm²", {}, "0.5 平方厘米", "0.5 cm³"),
        (r"3\pi\,\mathrm{cm}^2", "", {}, "3π", "3π m²"),
        ("2 cm", "", {}, "2", "2 s"),
        ("1", "", {"unit": "m/s"}, "1 m/s", "1 m"),
        ("1", "", {"unit": "m/s^2"}, r"1\,\text{m/s²}", "1 m/s"),
        ("π", "", {}, "3.14159265", "1"),
        ("e", "", {}, "2.718281828", "1"),
        ("3m", "", {}, "m*3", "3"),
        ("2 m", "已知 m 为参数，对 2 m x 求导", {}, "2*m", "2"),
        ("2 m^2", "已知 m 为参数", {}, "m^2*2", "2"),
        (r"2\,\mathrm{m}", "", {}, "2", "2 g"),
        ("2", "半径为 2 cm，求一个无量纲比值", {}, "2", "2 cm"),
        ("m/s", "", {}, "m*s^(-1)", "1"),
        ("2π", "", {}, "2*pi", "2π km"),
    ],
)
def test_numeric_constants_and_explicit_units(expected, question, context, accepted, rejected):
    def passed(answer):
        return verify_univ_calc_answer(
            expected,
            answer,
            checker="check_limit_exact",
            question=question,
            problem_context=context,
        ).passed

    assert passed(accepted)
    assert not passed(rejected)


@pytest.mark.parametrize(
    ("context", "bare"),
    [
        ({"expected_unit": "cm", "enforce_target_unit": True}, False),
        ({"unit_suffix": "cm", "enforce_target_unit": True}, True),
    ],
)
def test_explicit_unit_requirement_and_prefilled_suffix(context, bare):
    def check(answer):
        return verify_univ_calc_answer(
            "pi", answer, checker="check_limit_exact", problem_context=context
        ).passed

    assert check("π cm")
    assert check("π") is bare
    assert not check("π m")
    assert not check("π cm²")
    assert not check("π cm cm")
    assert not check("π+1 cm")
