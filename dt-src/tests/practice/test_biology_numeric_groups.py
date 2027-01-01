"""Numeric tuples, intervals and ratios preserve order, endpoints and dimensions."""

import pytest

from deeptutor.services.practice.stem_verifiers import biology as grader


def _ok(expected, answer):
    result = grader.verify_biology_answer(expected, answer, checker="check_mark_recapture")
    return result is not None and result.passed


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("[1,2]", "[1.0, 2.00]"),
        ("[1,2]", "1~2"),
        ("[1,2]", "1–2"),
        ("[-2, -1]", "-2~-1"),
        ("[-2, -1]", "-2--1"),
        ("(0,1]", "（0， 100%］"),
        ("[0,1)", r"[0,\frac{2}{2})"),
        ("[1,2]", "［1，2］"),
        ("0.5,2,3", "1/2、2、3"),
        ("1,3", "1.0；3.00"),
        ("1,2", "1 mm,2 mm"),
        ("1 cm,2 mm", "10 mm;0.2 cm"),
        ("[1 cm,2 cm]", "[10 mm,20 mm]"),
        ("(1 h,2 h]", "(60 min,120 min]"),
        ("10%,25%", "0.1,0.25"),
        ("1:2", "2：4"),
        ("1:2", "1 cm:20 mm"),
        ("1:2", "50%:1"),
        ("1:2", "0.5:1.0"),
    ],
)
def test_complete_numeric_groups(expected, answer):
    assert _ok(expected, answer)


@pytest.mark.parametrize(
    ("expected", "answer"),
    [
        ("[1,2]", "[1,,2]"),
        ("[1,2]", "[,1,2]"),
        ("[1,2]", "[1,2,]"),
        ("1,2", "1，、2"),
        ("1,2", "1,,2"),
        ("1,2", "1,2,"),
        ("1,2", "1,2,3"),
        ("1,2", "1,-2"),
        ("1,2", "2,1"),
        ("[1,2]", "[1,2)"),
        ("[1,2]", "(1,2]"),
        ("[1,2]", "(1,2)"),
        ("[1,2]", "-1~-2"),
        ("[1,2]", "1~~2"),
        ("[1,2]", "1-2-"),
        ("[1,2]", "1--2"),
        ("1 cm,2 cm", "1 mm,2 mm"),
        ("1 cm,2 cm", "1 cm,2 min"),
        ("[1 cm,2 cm]", "[1 h,2 h]"),
        ("(1 h,2 h]", "(1 min,2 min]"),
        ("1:2", "1::2"),
        ("1:2", "1:2:"),
        ("1:2", ":1:2"),
        ("1:2", "1:2:0"),
        ("1:2", "1:2.01"),
        ("1:2", "-1:-2"),
        ("1:2", "1 cm:2 min"),
        ("1:2", "1 cm:2 mm"),
        ("1:2", "1:0"),
    ],
)
def test_malformed_or_wrong_numeric_groups(expected, answer):
    assert not _ok(expected, answer)
