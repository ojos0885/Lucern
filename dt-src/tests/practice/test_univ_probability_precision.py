"""Reserve relative rounding for a displayed decimal, including decimal percentages."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_prob_answer


@pytest.mark.parametrize(
    "checker", ["check_prob_bounds", "check_var_linear_scale", "check_mle", "check_cond_vs_joint"]
)
@pytest.mark.parametrize(
    ("reference", "valid", "wrong"),
    [
        ("1/3", "0.3333", "3333/10000"),
        ("1/3", "33.33%", "(3333/10000)"),
        ("1/3", "+(0.3333)", r"\frac{3333}{10000}"),
        ("1/3", r"$33.33\%$", "1/3+1e-10"),
        ("1/2", "2/4", "5001/10000"),
        ("1/2", "50%", "1/2+1/1000000"),
        ("1/2", "0.5001", "1/2+0.0001"),
        ("1/2", "(0.5001)", "0.5001/1"),
        ("1/2", "5.001e-1", "(1/2)*(10001/10000)"),
        ("1/2", r"\frac{-1}{-2}", "0.5+1/1000000"),
        ("1/1000000000", "1e-9", "1/999999999"),
        (r"1/\sqrt{2}", r"0.7071", r"\sqrt{2}/2+1/10000"),
        ("pi/4", "0.7854", "355/452"),
        ("1/e", "0.3679", "1/e+1/100000000"),
        ("0.3333", "1/3", "-1/3"),
        ("33.33%", "1/3", "0.3"),
    ],
)
def test_probabilities_distinguish_rounding_from_an_exact_change(checker, reference, valid, wrong):
    def grade(answer):
        return verify_prob_answer(reference, answer, checker=checker).passed

    assert grade(valid)
    assert not grade(wrong)


@pytest.mark.parametrize(
    ("reference", "valid", "wrong"),
    [
        ("[1/3,1/2]", "[0.3333,0.5]", "[3333/10000,1/2]"),
        ("[1/3,1/2]", "[33.33%,50%]", "[1/3,1/2+1e-10]"),
        ("[0.3333,1/2]", "[1/3,1/2]", "[0.3333,5001/10000]"),
        ("[1/3,1/2]", "[33.33%,50%]", "[0.3333,5001/10000]"),
        ("1/3,1/2", "0.3333,0.5001", "0.3333,5001/10000"),
        ("E(X)=1/3 和 E(Y)=1/2", "E(X)=0.3333 和 E(Y)=0.5", "E(X)=0.3333 和 E(Y)=1/2+1e-10"),
        ("P(A)=1/3 和 P(B)=1/2", "P(A)=0.3333,P(B)=50%", "P(A)=33.33%,P(B)=5001/10000"),
        ("P(A)=1/3", "P(A)=0.3333", "P(A)=3333/10000"),
    ],
)
def test_each_field_has_its_own_rounding_policy(reference, valid, wrong):
    assert verify_prob_answer(reference, valid, checker="check_prob_bounds").passed
    assert not verify_prob_answer(reference, wrong, checker="check_prob_bounds").passed
