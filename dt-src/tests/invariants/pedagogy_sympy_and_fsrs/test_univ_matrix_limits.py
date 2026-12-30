"""Keep shape, expression complexity and a shared time budget across matrix products."""

from types import SimpleNamespace

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _tex(rows):
    return (
        r"\begin{bmatrix}" + r"\\".join("&".join(map(str, row)) for row in rows) + r"\end{bmatrix}"
    )


@pytest.mark.parametrize(
    ("n", "m", "ok"),
    [(2, 3, True), (16, 16, True), (32, 8, True), (32, 9, False), (17, 16, False), (32, 32, False)],
)
def test_intermediate_matrix_shape_is_bounded(n, m, ok):
    col = _tex([[1]] * n)
    row = _tex([[2] * m])
    assert (u.parse_matrix_literal(col + row) is not None) is ok
    assert (u.parse_matrix_literal(col + row + _tex([[1]] * m)) is not None) is ok


@pytest.mark.parametrize(
    ("body", "valid"),
    [
        (r"{cc}1&2\\3&4", True),
        (r"{| c | r |}1&2\\3&4", True),
        (r"{ccc}1&2\\3&4", False),
        (r"{c}1&2\\3&4", False),
        (r"{||}1&2\\3&4", False),
    ],
)
def test_latex_array_column_count_must_match_body(body, valid):
    expression = r"\begin{array}" + body + r"\end{array}"
    assert (u.parse_matrix_literal(expression) is not None) is valid


def test_scalar_cell_deadlines_do_not_restart_the_matrix_budget(monkeypatch):
    clock = iter(range(2000))
    monkeypatch.setattr(u, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    monkeypatch.setattr(u, "_parse_checked_scalar", lambda raw: sp.S.One)
    for matrix in ("[[1,2],[3,4]]", _tex([[1, 2], [3, 4]]), _tex([[1]]) * 5):
        assert u.parse_matrix_literal(matrix) is None


def test_product_size_is_checked_before_symbolic_expansion():
    symbolic = _tex(
        [["a", "b", "c", "d"], ["b", "c", "d", "e"], ["c", "d", "e", "f"], ["d", "e", "f", "g"]]
    )
    assert u.parse_matrix_literal(symbolic * 2) is not None
    assert u.parse_matrix_literal(symbolic * 6) is None
    numeric = _tex([[1, 2], [3, 4]])
    assert u.parse_matrix_literal(numeric * 6) == sp.Matrix([[1, 2], [3, 4]]) ** 6


@pytest.mark.parametrize(
    "denominator", ["sin(1)^2+cos(1)^2-1", "asin(1/3)+acos(1/3)-pi/2", "ln(2)+ln(3)-ln(6)"]
)
def test_zero_matrix_never_masks_an_undefined_divisor(denominator):
    zero = _tex([[0, 0], [0, 0]])
    assert u.parse_matrix_literal(zero + "/(" + denominator + ")") is None
    assert u.parse_matrix_literal(r"\frac{" + zero + "}{" + denominator + "}") is None
    assert u.parse_matrix_literal(zero + "/2") == sp.zeros(2)
