"""Only well-formed probability laws with the same arguments and variables match."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_prob_answer


@pytest.mark.parametrize(
    ("reference", "answer"),
    [
        ("X~N(0,4)", r"X\sim N(0, 2^2)"),
        ("X~N(0,4)", "N(0,4)"),
        ("N(0,4)", "X 服从 N(0，4)"),
        ("N(0,1)", "N（0；1）"),
        ("B(10,1/2)", "Binomial(10,50%)"),
        ("B(10,0)", "Bin(10,0)"),
        ("P(2)", "Poisson(2)"),
        (r"\chi^2(5)", "χ²(5)"),
        ("F(3,4)", "F(3,8/2)"),
        ("t(6)", "t(2*3)"),
        ("X~Exp(1)", r"X\sim Exp(1)"),
        ("N(mu,sigma^2)", r"N(\mu,\sigma^2)"),
        ("exp(-2)", "e^(-2)"),
    ],
)
def test_distribution_aliases_parameters_and_plain_exponential(reference, answer):
    assert verify_prob_answer(reference, answer).passed


@pytest.mark.parametrize(
    ("reference", "wrong"),
    [
        ("X~N(0,4)", "Y~N(0,4)"),
        ("N(0,4)", "N(0,2)"),
        ("N(0,1)", "N(0,,1)"),
        ("N(0,1)", "N(,0,1)"),
        ("N(0,1)", "N(0,1,)"),
        ("N(0,1)", "N(0,x/x)"),
        ("B(5,1/2)", "Binomial(5,1/2+0/x)"),
        ("N(0,4)", "N(0,4,4)"),
        ("P(1)", "Exp(1)"),
        ("F(3,4)", "F(4,3)"),
        ("X~B(4,1)", "X~B(4,1.001)"),
        ("X~B(4,1)", "X~B(4,1-0/0)"),
        ("X~B(5,0.5)", "X~B(5,1/2,)"),
        ("t(5)", "t(5,)"),
        ("X~N(0,1)", "X~N(0,abs(-1)/0)"),
    ],
)
def test_distribution_labels_and_parameters_cannot_be_lost(reference, wrong):
    assert not verify_prob_answer(reference, wrong).passed


@pytest.mark.parametrize(
    "bad",
    [
        "X~N(0,0)",
        "X~N(0,-1)",
        "X~N(1)",
        "X~N(0,1,1)",
        "X~B(5,1.2)",
        "X~B(5,-0.1)",
        "X~B(1.5,0.5)",
        "X~B(-1,0.5)",
        "X~Exp(0)",
        "X~Exp(-1)",
        "X~t(-1)",
        "X~F(2,0)",
        "X~Poisson(-2)",
        "X~N(0,oo)",
    ],
)
def test_invalid_numeric_distribution_parameters_are_not_literal_matches(bad):
    assert not verify_prob_answer(bad, bad).passed


@pytest.mark.parametrize(
    ("ref", "actual"),
    [
        ("X~N(0,1)", r"X\sim\mathcal{N}(0,1)"),
        ("X~N(0,1)", r"X∼N（0；1）"),
        ("X~N(0,1)", r"X～N（0，1）"),
        ("X~N(0,1)", r"X \sim \mathrm{N}(0,1)"),
        ("X_1~N(0,1)", r"X_{1} \sim \mathcal{N}(0,1)"),
        ("B(10,1/5)", r"\operatorname{Binomial}(10,20\%)"),
        ("Poisson(2)", r"X \sim \operatorname{Poisson}(2)"),
        (r"\chi^2(6)", r"X \sim \chi^{2}(6)"),
    ],
)
def test_distribution_latex_labels_and_family_wrappers(ref, actual):
    assert verify_prob_answer(ref, actual).passed


@pytest.mark.parametrize(
    ("ref", "wrong"),
    [
        ("X_1~N(0,1)", r"X_{2}\sim\mathcal{N}(0,1)"),
        ("N(0,1)", r"\mathcal{N}(0,0)"),
        ("N(0,1)", r"\mathcal{N}(0,1)+1"),
        ("N(0,1)", r"\mathcal{N}(0,1)XYZ"),
        ("N(0,1)", r"\mathcal{foo}(0,1)"),
        ("N(0,1)", r"\mathrm{N}(1,0)"),
        ("N(0,1)", r"X\sim\operatorname{N}(0,1+0/x)"),
        ("N(0,1)", r"X\sim\unknown{N}(0,1)"),
        ("N(0,1)", r"Y\sim\mathcal{N}(0,1,2)"),
    ],
)
def test_distribution_wrappers_cannot_swap_labels_or_hide_arguments(ref, wrong):
    assert not verify_prob_answer(ref, wrong).passed
