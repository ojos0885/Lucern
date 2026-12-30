"""A group of basis vectors uses the same total cell budget as a matrix literal."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _columns(rows, count):
    return [[int(i == j) for i in range(rows)] for j in range(count)]


@pytest.mark.parametrize(("rows", "count"), [(17, 17), (32, 9), (29, 9), (23, 12), (32, 32)])
def test_fail_before_stacking_an_oversized_group(rows, count, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("the cell budget must be checked before hstack")

    monkeypatch.setattr(sp.Matrix, "hstack", fail)
    assert u._basis_columns(_columns(rows, count), sp) is None


@pytest.mark.parametrize(("rows", "count"), [(16, 16), (32, 8), (28, 9), (32, 1)])
def test_columns_on_the_cell_boundary(rows, count):
    parsed = u._basis_columns(_columns(rows, count), sp)
    assert parsed is not None and len(parsed) == count
    assert sp.Matrix.hstack(*parsed) == sp.eye(rows)[:, :count]
