"""Reject mismatched delimiters before normalizing mathematical punctuation."""

import pytest

from deeptutor.reading import sheet_sympy_check as checker


@pytest.mark.parametrize("malformed", ["(1]", "[1)", "{1)", r"\sqrt{1)", "((1}]", "[1}", "(（1])"])
def test_mixed_brackets_cannot_be_normalized_to_a_valid_scalar(malformed):
    assert checker.normalize_latex_to_python_math(malformed) == ""
