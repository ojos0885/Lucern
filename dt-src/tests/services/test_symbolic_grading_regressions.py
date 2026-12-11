import ast

import pytest

from deeptutor.services.practice.math_verifier import _ast_to_sympy, check_symbolic_equivalence


def test_symbolic_grade_distinguishes_absolute_value_from_identity():
    pytest.importorskip("sympy")
    assert check_symbolic_equivalence(r"\sqrt{x^2}", "x")[0] is False


def test_symbolic_grade_preserves_the_unknown_in_an_equation():
    assert check_symbolic_equivalence("y=x^2", "z=x^2")[0] is False


def test_symbolic_grade_retains_equivalent_quantity_and_reordered_expression():
    pytest.importorskip("sympy")
    assert check_symbolic_equivalence("z=2*x", "z=x+x")[0] is True
    assert check_symbolic_equivalence("1/2", "z=0.5")[0] is True


def test_symbolic_parser_enforces_its_numeric_exponent_limit():
    sympy = pytest.importorskip("sympy")
    with pytest.raises(ValueError, match="Exponent"):
        _ast_to_sympy(ast.parse("x**101", mode="eval"), sympy, {})


@pytest.mark.parametrize(
    ("subject_id", "checker", "expected", "student_answer"),
    [
        ("j_math", "check_neg_order", "3,-9", "3和-9"),
        ("j_math", "check_neg_order", "3,-9", "3与-9"),
        ("j_math", "check_neg_order", "3,-9", "3、-9"),
        ("j_math", "check_neg_order", "3,-9", "3或者-9"),
        ("j_math", "check_neg_order", "3,-9", "3以及-9"),
        ("j_math", "check_neg_order", "3,-9", "3 and -9"),
        ("j_math", "check_neg_order", "3,-9", "-9和3"),
        ("j_math", "check_neg_order", "3,-9", r"3\text{和}-9"),
        ("j_math", "check_abs_branches", "3,-3", "±3"),
        ("j_math", "check_abs_branches", r"\pm 3", "3和-3"),
        ("j_math", "check_abs_branches", r"\pm 3", "3或-3"),
        ("h_math", "check_vieta_delta", r"1+\sqrt{2}, 1-\sqrt{2}", r"1\pm\sqrt{2}"),
        ("j_math", "check_linear_system", "x=3, y=2", "x=3和y=2"),
        ("j_math", "check_linear_system", "x=3, y=2", "x=3、y=2"),
        ("h_math", "check_set_uniqueness", "{1, 2, -1}", "{1、2、-1}"),
        ("j_math", "check_neg_order", "3 > -9", "-9 < 3"),
        ("j_math", "check_ineq_flip", "x > -2", "-2 < x"),
        ("j_math", "check_ineq_flip", r"x \ge 2", "x>=2"),
        ("j_math", "check_ineq_flip", r"x \ge 2", "2<=x"),
        ("j_math", "check_ineq_flip", r"x \le -1", "x≤-1"),
        ("j_math", "check_ineq_system", "-1 < x < 3", "3 > x > -1"),
        ("j_math", "check_ineq_system", "-1 < x < 3", "x > -1 且 x < 3"),
        ("j_math", "check_ineq_flip", "x > 2", "x大于2"),
        ("j_math", "check_ineq_flip", "x >= 2", "x大于等于2"),
        ("j_math", "check_vieta_delta", "x_1=1, x_2=-2", "x_{1}=1和x_{2}=-2"),
        ("j_math", "check_vieta_delta", "x_1=1, x_2=-2", "1和-2"),
        ("h_math", "check_monotone_intervals", "(-oo, 1), (2, +oo)", "(-oo, 1)、(2, +oo)"),
        ("h_phys", "", "2 s, 4 s", "2 s和4 s"),
        ("u_calc", "", "1, -1", "1和-1"),
        ("u_prob", "", "0.2, 0.8", "0.2、0.8"),
    ],
)
def test_stem_natural_connectors_pm_and_inequality_equivalence(
    subject_id: str,
    checker: str,
    expected: str,
    student_answer: str,
) -> None:
    pytest.importorskip("sympy")
    from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

    res = dispatch_stem_answer(
        expected,
        student_answer,
        subject_id=subject_id,
        checker=checker,
        language="zh",
    )
    assert res is not None and res.passed is True, (
        f"Expected PASS for {subject_id}/{checker}: expected={expected!r}, student={student_answer!r}, got={res}"
    )


@pytest.mark.parametrize(
    ("subject_id", "checker", "expected", "wrong_answer"),
    [
        ("j_math", "check_neg_order", "3,-9", "3"),
        ("j_math", "check_neg_order", "3,-9", "3 - 9"),
        ("j_math", "check_neg_order", "3 > -9", "5 > 1"),
        ("j_math", "check_ineq_flip", "x > -2", "x < -2"),
        ("j_math", "check_ineq_flip", "x >= 2", "x > 2"),
        ("j_math", "check_linear_system", "x=3, y=2", "x=2和y=3"),
        ("h_math", "check_monotone_intervals", "(-oo, 1), (2, +oo)", "(-oo, 1) ∪ (2, +oo)"),
        ("j_math", "check_abs_branches", r"\pm 3", "3"),
    ],
)
def test_stem_natural_connectors_and_inequalities_reject_wrong_answers(
    subject_id: str,
    checker: str,
    expected: str,
    wrong_answer: str,
) -> None:
    pytest.importorskip("sympy")
    from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

    res = dispatch_stem_answer(
        expected,
        wrong_answer,
        subject_id=subject_id,
        checker=checker,
        language="zh",
    )
    assert res is not None and res.passed is False, (
        f"Expected FAIL for {subject_id}/{checker}: expected={expected!r}, wrong={wrong_answer!r}, got={res}"
    )
