"""Use the concrete matrix actually defined by the student on later steps."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m

IDENTITY = "[[1,0],[0,1]]"
INVERTIBLE = "[[1,2],[0,1]]"
SINGULAR = "[[1,2],[2,4]]"
ZERO = "[[0,0],[0,0]]"


def _steps(*lines):
    result = m.verify_univ_steps(list(lines), subject_id="u_linalg")
    return bool(result and result["all_valid"])


@pytest.mark.parametrize("name", ["A", "B", "M", "Q", "X"])
@pytest.mark.parametrize(
    "rule", ["I={s} {s}^(-1)", "E={s}^(-1) {s}", "I={s}^* {s}/det({s})", "{s}={s}^(-1) {s}^2"]
)
def test_concrete_inverse_uses_bound_matrix(name, rule):
    line = rule.format(s=name)
    assert _steps(name + "=" + INVERTIBLE, line)
    assert not _steps(name + "=" + SINGULAR, line)
    assert not _steps(name + "=" + ZERO, line)


@pytest.mark.parametrize("name", ["A", "B", "M", "Q", "X"])
def test_order_comes_from_the_selected_operand(name):
    assert _steps("C=[[1,0,0],[0,1,0],[0,0,1]]", name + "=" + IDENTITY, name + "^2=I")
    assert not _steps(name + "=" + INVERTIBLE, name + "^2=I")
    assert _steps(name + "=" + ZERO, name + "=O")
    assert not _steps(name + "=" + IDENTITY, name + "=O")


@pytest.mark.parametrize(
    ("name", "good", "bad"),
    [
        ("A", INVERTIBLE, SINGULAR),
        ("Q", IDENTITY, INVERTIBLE),
        ("B", ZERO, IDENTITY),
        ("E", IDENTITY, SINGULAR),
        ("I", IDENTITY, ZERO),
        ("O", ZERO, INVERTIBLE),
    ],
)
def test_bound_names_cannot_be_silently_redefined(name, good, bad):
    assert _steps(name + "=" + good, name + "=" + good)
    result = m.verify_univ_steps([name + "=" + good, name + "=" + bad], subject_id="u_linalg")
    assert result and not result["all_valid"]
    assert result["earliest_error_step"] == 2
    if name in "IEO":
        assert not _steps(name + "=" + bad)


def test_undefined_parameter_does_not_prove_a_matrix_invertible():
    assert _steps("B=[[x,1],[1,0]]", "I=B*B^(-1)")
    assert not _steps("B=[[x,0],[0,1]]", "I=B*B^(-1)")
    assert not _steps("A=" + INVERTIBLE, "I=B*B^(-1)")


@pytest.mark.parametrize("name", ["A", "B", "Q"])
def test_scalar_parameters_do_not_become_fixed_when_matrix_is_concrete(name):
    start = name + "=" + INVERTIBLE
    assert _steps(start, f"k*{name}={name}*k")
    assert not _steps(start, f"k*{name}=2*{name}")
    assert not _steps(start, f"m*{name}=3*{name}")
    assert _steps(start, f"n*{name}=2*{name}")
    assert not _steps(start, f"n*{name}=3*{name}")


@pytest.mark.parametrize("name", ["I", "E"])
def test_an_explicit_identity_retains_its_order(name):
    start = name + "=" + IDENTITY
    assert _steps(start, "B=" + INVERTIBLE, f"{name} B=B")
    larger = "[[1,0,0],[0,1,0],[0,0,1]]"
    assert not _steps(start, "B=" + larger, f"{name} B=B")
    assert not _steps(start, "B=" + larger, f"B {name}=B")
    assert not _steps(name + "=[[1,0,0],[0,1,0]]")
