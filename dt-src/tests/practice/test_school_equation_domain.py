"""Single equations and exclusions share the checked interpreter and original domains."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer, subject="h_math", question=""):
    result = m.verify_math_school_answer(
        reference, answer, subject_id=subject, question=question, checker="check_sign_flip"
    )
    return result is not None and result.passed


@pytest.mark.parametrize("subject", ["h_math", "j_math"])
@pytest.mark.parametrize(
    ("reference", "valid", "invalid"),
    [
        ("x=1", "2x=2", "x=1+0/(x-1)"),
        ("x=1", "1=x", "x+ln(x-2)-ln(x-2)=1"),
        ("y=x+1", "2*y=2*x+2", "y=(x^2-1)/(x-1)"),
        ("y=x+1", "y-x=1", "y=x+1+0/z"),
        ("2*x-y=3", "3+y=2*x", "2*x-y=3+0/(x+1)"),
        ("y=1/(x-1)", "2*y=2/(x-1)", "y=1/(x-1)+0/(x+1)"),
        ("y=x", "-x=-y", "y=sqrt(x)^2"),
        ("x^2+y^2=4", "(x^2+y^2)/4=1", "x^2+y^2=4+0*sqrt(x)"),
        ("y=1", "y=sin(x)^2+cos(x)^2", "y=sin(x)/sin(x)"),
        ("x!=0", "2*x!=0", "x+0/(x-1)!=0"),
        ("x!=1", "2*x!=2", "x=1"),
        ("x=1", "2*x-2=0", "0=0"),
        ("y=x", "2*y-2*x=0", "y=x+1e-40"),
        ("x=1", "x-1=0", "x=1=1"),
        ("x=1", "x-1=0", "x=1+0*unknown(1)"),
        ("x=1", "x-1=0", "x=1+1/0"),
        ("(x^2-1)/(x-1)=2", "2*(x+1/(x-1)*(x-1))=4", "x+1=2"),
        ("(x^2-1)/(x-1)!=3", "2*(x^2-1)/(x-1)!=6", "x+1!=3"),
        ("y=x", "y-x=0", "(x-1)*(y-x)=0"),
        ("y=x", "x-y=0", "(y-x)^2=1"),
        ("y=x", "-x=-y", "z*y=z*x"),
    ],
)
def test_equation_scale_and_real_domain(reference, valid, invalid, subject):
    assert _grade(reference, valid, subject)
    assert not _grade(reference, invalid, subject)


@pytest.mark.parametrize(
    ("reference", "answer"),
    [
        ("a*x=a", "x=1"),
        ("a*(x-y)=0", "y=x"),
        ("x+y=2*a", "a*x+a*y=2*a^2"),
    ],
)
def test_parameter_factor_must_be_nonzero(reference, answer):
    assert _grade(reference, answer, question="已知 a>0")
    assert not _grade(reference, answer)


def test_coordinate_scale_allowed_when_the_original_denominators_require_it():
    assert _grade("x^2/a^2+y^2/b^2=1", "b^2*x^2+a^2*y^2=a^2*b^2")


def test_no_second_parse_in_the_unrestricted_equation_comparator(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("An equation must be parsed once with the school arithmetic guards")

    monkeypatch.setattr(m, "_eq_equiv_parsed", forbidden, raising=False)
    assert _grade("y=3*x+2", "2*y=6*x+4")
    assert _grade("x!=2", "3*x!=6")
    assert not _grade("y=3*x+2", "y=3*x+2+0/x")


@pytest.mark.parametrize("answer", ["2*x=2", "x+0/(x-2)=1"])
def test_explicit_domain_can_prove_a_cancelled_restriction(answer):
    def ok(domain):
        verdict = m.verify_math_school_answer(
            "x=1",
            answer,
            subject_id="h_math",
            checker="check_sign_flip",
            problem_context={"domain": {"x": domain}},
        )
        return verdict is not None and verdict.passed

    assert ok("(-1,2)")
    assert ok("[-1,2]") is (answer == "2*x=2")


@pytest.mark.parametrize(
    ("sentence", "changed"),
    [
        (r"二次方程要求 $a \neq 0$。", r"二次方程要求 $a \neq 1$。"),
        (r"分母不为零，所以 $x\ne -2$。", r"分母不为零，所以 $x\ne 2$。"),
        (r"分母不为零，所以 $x+1 != 0$。", r"分母为零，所以 $x+1 != 0$。"),
        (r"We require $a\neq 0$.", r"We require $a=0$."),
        (r"条件 $t ≠ 1/3$ 成立。", r"条件 $t ≠ 1/2$ 成立。"),
    ],
)
def test_complete_exclusion_explanation_remains_required(sentence, changed):
    assert _grade(sentence, sentence)
    assert not _grade(sentence, changed)
    assert not _grade(sentence, sentence.split("$")[1])


@pytest.mark.parametrize(
    "rule", ["a!=1/0", "x!=sqrt(-1)", "x!=unknown(1)", r"t\ne \frac{1}{0}", "x!="]
)
def test_undefined_exclusion_is_not_rescued_by_prose(rule):
    raw = f"必须满足 ${rule}$。"
    assert not _grade(raw, raw)
