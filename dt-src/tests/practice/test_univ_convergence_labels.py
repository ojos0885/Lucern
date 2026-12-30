"""Normalize complete limit and series conclusions without dropping a negation or a sign."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as u


@pytest.mark.parametrize(
    ("reference", "accepted", "wrong"),
    [
        ("发散", "不收敛", "收敛"),
        ("发散", "does not converge", "converges"),
        ("发散", r"\text{diverges}", "absolutely convergent"),
        ("发散", r"$\text{发散}$", r"$\text{收敛}$"),
        ("不收敛", "divergent", "条件收敛"),
        ("收敛", "converges.", "不收敛"),
        ("收敛", r"\mathrm{convergent}", r"\mathrm{divergent}"),
        ("收敛", "收敛。", "不一定收敛"),
        ("绝对收敛", "absolutely convergent", "conditionally convergent"),
        ("绝对收敛", r"\text{绝对收敛}", "收敛"),
        ("绝对收敛", "converges absolutely", "非绝对收敛"),
        ("条件收敛", "converges conditionally", "不绝对收敛"),
        ("条件收敛", r"\text{conditionally convergent}", r"\text{absolutely convergent}"),
        ("条件收敛", "条件收敛。", "发散"),
        ("DNE", "does not exist", "infinity"),
        ("DNE", r"\mathrm{DNE}", "-oo"),
        ("DNE", "不存在极限", "存在极限"),
        ("极限不存在", r"\text{不存在}", r"\text{收敛}"),
        ("+oo", "正无穷大", "负无穷大"),
        ("+oo", "positive infinity", "negative infinity"),
        ("+oo", "＋∞", "±∞"),
        ("-oo", "−∞", "+∞"),
        ("-oo", r"−\infty", r"\infty"),
        ("-oo", "负无穷大", "正无穷大"),
        ("-oo", "negative infinity", "infinity"),
    ],
)
@pytest.mark.parametrize("checker", ["check_limit_exact", "check_series_conv"])
def test_typed_conclusions_keep_direction_and_strength(reference, accepted, wrong, checker):
    assert u.verify_univ_calc_answer(reference, accepted, checker=checker).passed
    assert not u.verify_univ_calc_answer(reference, wrong, checker=checker).passed


@pytest.mark.parametrize(
    "bad",
    [
        "发散或收敛",
        "不发散也不收敛",
        "先发散，后收敛",
        "不是发散",
        "不一定发散",
        "DNE=1",
        r"\text{收敛} 发散",
        r"\text{发散}{收敛}",
        r"\dne{发散}",
        "发$散",
        "D$NE",
        "0/0",
        "发散+0*9**9**9",
        "发散 # 收敛",
        r"\text{发散}+\frac10",
        "发散！收敛",
    ],
)
def test_partial_or_contradictory_labels_cannot_be_accepted(bad):
    assert u._classify_special_calc_value(bad) is None
    assert not u.verify_univ_calc_answer("发散", bad, checker="check_series_divergence").passed


@pytest.mark.parametrize(
    "label", ["不收敛", r"\text{发散}", r"\mathrm{DNE}", "diverges.", "does not converge"]
)
def test_integral_requires_a_proven_singularity_for_each_alias(label):
    assert u.verify_univ_calc_answer(
        r"\int_0^2 1/(x-1)^2 dx", label, checker="check_interior_singularity"
    ).passed
    assert not u.verify_univ_calc_answer(
        r"\int_0^1 x^2 dx", label, checker="check_interior_singularity"
    ).passed
