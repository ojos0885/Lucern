"""Keep each outcome paired with its own exact probability."""

import pytest

from deeptutor.services.practice.stem_verifiers import math_school as m


def _grade(reference, answer):
    result = m.verify_math_school_answer(
        reference,
        answer,
        subject_id="h_math",
        question="写出随机变量的分布列 PMF",
        checker="check_prob_dist_stats_reg",
    )
    return bool(result and result.passed)


@pytest.mark.parametrize(
    "ref,good,bad",
    [
        ('{"probs":[0.25,0.75]}', '{"pmf":["1/4","75%"]}', '{"pmf":["75%","1/4"]}'),
        (
            '{"probs":[0.5,0.5]}',
            '{"pmf":[0.5,"1/2"]}',
            '{"pmf":[0.50000000000000001,0.49999999999999999]}',
        ),
        (
            '{"values":[0,1],"probs":[0.25,0.75]}',
            '{"x":[1,0],"pmf":["75%","1/4"]}',
            '{"values":[1,0],"probs":[0.25,0.75]}',
        ),
        (
            '{"values":[0,1],"probs":[0.5,0.5]}',
            '{"values":[1,0],"pmf":[0.5,"1/2"]}',
            '{"values":[0,2],"pmf":[0.5,0.5]}',
        ),
        (
            '{"values":[1,2],"probs":[0.25,0.75]}',
            '{"values":[1.0,2.0],"probs":[0.25,0.75]}',
            '{"probs":[0.25,0.75]}',
        ),
        ('{"pmf":["1/2","1/2"]}', '{"pmf":[0.5,0.5]}', '{"pmf":[1,0],"pmf":[0.5,0.5]}'),
        ('{"pmf":[0.2,0.8]}', '{"probs":["20%","80%"]}', '{"pmf":[0.2,0.8],"probs":[0.2,0.8]}'),
        ("1/4,3/4", "25%；75%", "1/4,,3/4"),
        ("0.25,0.75", r"\frac{1}{4}；\frac{3}{4}", "0.25,0.75,"),
        ("1/3，2/3", "1/3;2/3", ",1/3,2/3"),
        ("0，1", "0%,100%", "0*(1/0),1"),
        ("0.1;0.2;0.7", "1/10，1/5，7/10", "0.1;0.7;0.2"),
    ],
)
def test_distribution_table_shape_values_and_probabilities(ref, good, bad):
    assert _grade(ref, good)
    assert not _grade(ref, bad)


@pytest.mark.parametrize(
    "invalid",
    [
        '{"pmf":[]}',
        '{"pmf":[-0.01,1.01]}',
        '{"probs":[1.00001,-0.00001]}',
        '{"pmf":[0.50001,0.5]}',
        '{"pmf":[1,"x"]}',
        '{"pmf":[0.5,NaN]}',
        '{"probs":["1/0",1]}',
        '{"probs":["sin(x)", "1-sin(x)"]}',
        '{"pmf":[true,0]}',
        '{"pmf":[null,1]}',
        '{"values":[1,1],"pmf":[0.5,0.5]}',
        '{"values":[1],"pmf":[0.5,0.5]}',
        '{"values":[0,"1/0"],"pmf":[0.5,0.5]}',
        '{"pmf":[0.1,0.3],"probs":[0.2,0.8]}',
        "-0.01,1.01",
        "0.5,0.50001",
        "x,1-x",
        "0.5,,0.5",
        "0.5,0.5,",
    ],
)
def test_invalid_tables_cannot_pass_by_copying_the_same_contents(invalid):
    assert not _grade(invalid, invalid)


def test_distribution_table_budget_before_parsing_each_entry(monkeypatch):
    ref = '{"probs":[1,0]}'
    assert _grade(ref, ref)

    def forbidden(*args, **kwargs):
        pytest.fail("The table exceeded its cell budget")

    original = m._parse_safe_sympy

    def guarded(raw, *args, **kwargs):
        if str(raw).strip() in {"0", "1"}:
            forbidden()
        return original(raw, *args, **kwargs)

    monkeypatch.setattr(m, "_parse_safe_sympy", guarded)
    oversized = '{"pmf":[1' + ",0" * 64 + "]}"
    assert not _grade(oversized, oversized)


@pytest.mark.parametrize(
    "ref,answer",
    [
        ("1/2", r"\frac{1}{2}"),
        (r"\frac{3}{4}", "0.75"),
        ("1/4", "0.25"),
        ("1/2", "sqrt(1/4)"),
    ],
)
def test_a_single_probability_from_a_table_is_not_the_whole_table(ref, answer):
    result = m.verify_math_school_answer(
        ref,
        answer,
        subject_id="h_math",
        question="根据分布列 PMF 求其中一项的概率",
        checker="check_prob_dist_stats_reg",
    )
    assert result is not None and result.passed


@pytest.mark.parametrize(
    "valid",
    [
        '{"probs":[0,1]}',
        '{"probs":["sqrt(2)/2","1-1/sqrt(2)"]}',
        '{"values":["1/2","1/3"],"probs":["1/4","3/4"]}',
        "0.5，0.25，0.25",
        r"\frac{1}{3}；\frac{2}{3}",
        "25%,75%",
        "[1/3,2/3]",
    ],
)
def test_finite_distributions_are_still_accepted(valid):
    assert _grade(valid, valid)


@pytest.mark.parametrize(
    "invalid",
    [
        '{"probs":[0,0],"pmf":[0,1]}',
        '{"probs":[1,0],"note":1}',
        '{"values":[1,"1.0"],"probs":[0.25,0.75]}',
        '{"probs":[1,0],"values":"01"}',
        '{"probs":[0,1],"values":[0,1],"x":[0,1]}',
        '{"probs":["0*sqrt(x)",1]}',
        '{"probs":[1e999,0]}',
        "1e-40,1",
        "-1e-40,1",
        "100.00000000000000001%,0%",
    ],
)
def test_duplicate_mismatched_and_out_of_range_cells_are_never_silently_lost(invalid):
    assert not _grade(invalid, invalid)
