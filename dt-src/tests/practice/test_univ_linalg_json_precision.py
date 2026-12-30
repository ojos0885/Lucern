"""Structured matrix responses cannot round, underflow or overwrite a cell before grading."""

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import verify_linalg_answer as grade


@pytest.mark.parametrize(
    ("left", "right", "accepted"),
    [
        ("1", "1.00000000000000001", False),
        ("-1", "-1.00000000000000001", False),
        ("1.00000000000000001", "1", False),
        ("0.3", "0.30000000000000004", False),
        ("0.3", '"3/10"', True),
        ("0.3", '"0.1+0.2"', True),
        ("1.00000000000000001", '"1+1e-17"', True),
        ("1e-60", '"10^(-60)"', True),
        ("0", "1e-1000000", False),
        ("0", "-1e-1000000", False),
        ("0", "-0.0000", True),
        ("0", "0e-1000000", False),
        ("0", "0e1000000", False),
        ("123456789123456789", "123456789123456789.0", True),
        ("123456789123456789.0", "123456789123456784.0", False),
        ("1", "true", False),
        ("1", "NaN", False),
        ("1", "Infinity", False),
    ],
)
def test_json_matrix_number_tokens_are_exact(left, right, accepted):
    reference = '{"kind":"matrix","matrix":[[' + left + "]]}"
    for label in ("matrix", "value"):
        answer = '{"' + label + '":[[' + right + "]]}"
        assert grade(reference, answer, checker="check_matmul_dims").passed is accepted


@pytest.mark.parametrize(
    "answer",
    [
        '{"matrix":[[0]],"matrix":[[1]]}',
        '{"matrix":[[1]],"matrix":[[1]]}',
        '{"matrix":[[1]],"extra":NaN}',
        '{"matrix":[[1]],"extra":-Infinity}',
        '{"matrix":[[1]],"extra":Infinity}',
        '{"matrix":[[1]],"extra":{"n":1,"n":2}}',
    ],
)
def test_invalid_json_is_not_silently_coerced(answer):
    reference = '{"kind":"matrix","matrix":[[1]]}'
    result = grade(reference, answer)
    assert result is None or not result.passed


def test_nested_column_vector_cells_have_the_same_numeric_policy():
    # A one-dimensional basis vector must not collapse to a zero column.
    ref = '{"kind":"basis","vectors":[[1]]}'
    assert grade(ref, '{"vectors":[[1e-60]]}').passed
    assert not grade(ref, '{"vectors":[[1e-1000000]]}').passed
