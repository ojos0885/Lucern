"""Concrete step matrices must pass a cost check before expensive SymPy methods."""

import pytest
import sympy as sp

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _evaluate(source, **matrices):
    tree = m._parse_noncomm_matrix_expr(source)
    assert tree is not None
    return m._eval_noncomm_ast(tree, matrices, sp)


@pytest.mark.parametrize(
    ("source", "operation"),
    [
        ("det(A)", "det"),
        ("A^*", "adjugate"),
        ("A^{-1}", "inv"),
        ("A^{-2}", "inv"),
        ("A^{0-1}", "inv"),
        ("0*A^*", "adjugate"),
        ("0*det(A)", "det"),
        ("A^9", "__pow__"),
    ],
)
def test_costly_elimination_is_rejected_before_dispatch(monkeypatch, source, operation):
    # This is not a timing test. Never let SymPy actually perform this elimination.
    matrix = sp.Matrix(5, 5, [sp.sqrt(p) for p in sp.primerange(2, 100)])
    assert not m._matrix_elimination_ok(matrix)

    def must_not_run(*args, **kwargs):
        pytest.fail("oversized operation reached SymPy")

    monkeypatch.setattr(type(matrix), operation, must_not_run)
    with pytest.raises(ValueError):
        _evaluate(source, A=matrix)


@pytest.mark.parametrize("source", ["A*B", "A B", "0*(A B)"])
def test_repeated_product_is_bounded_before_sympy(monkeypatch, source):
    x, y = sp.symbols("x y")
    left = sp.ones(2, 2) * (x + y) ** 9
    right = sp.ones(2, 2) * (x - y) ** 9
    assert not m._matrix_product_ok(left, right)

    def must_not_run(*args, **kwargs):
        pytest.fail("over-budget product reached SymPy")

    monkeypatch.setattr(type(left), "__mul__", must_not_run)
    with pytest.raises(ValueError):
        _evaluate(source, A=left, B=right)


@pytest.mark.parametrize("source", ["det(A)", "A^*", "A^(-1)", "A^(-2)", "A^{0-1}", "A^2", "A B"])
def test_small_concrete_matrix_operations_remain_exact(source):
    a = sp.Matrix([[sp.sqrt(2), 1], [0, 1]])
    b = sp.Matrix([[1, 1], [2, 0]])
    expected = {
        "det(A)": sp.sqrt(2),
        "A^*": sp.Matrix([[1, -1], [0, sp.sqrt(2)]]),
        "A^(-1)": a.inv(),
        "A^(-2)": a.inv() ** 2,
        "A^{0-1}": a.inv(),
        "A^2": a * a,
        "A B": a * b,
    }
    assert _evaluate(source, A=a, B=b) == expected[source]


def test_large_rational_identity_still_supports_safe_powers():
    eye = sp.eye(6)
    assert _evaluate("A^8", A=eye) == eye
    assert _evaluate("det(A)", A=eye) == 1
    assert _evaluate("A^{-1}", A=eye) == eye


@pytest.mark.parametrize("source,method", [("A^*", "adjugate"), ("A^30", "__pow__")])
def test_costly_rational_operations_do_not_start(monkeypatch, source, method):
    # Even rational cofactor expansion needs n**2 determinants. A power
    # with large denominators could also exceed the intermediate bit budget.
    a = sp.eye(8) if method == "adjugate" else sp.eye(3) * sp.Rational(1, 2**80)

    def must_not_run(*args, **kwargs):
        pytest.fail("rational cost guard ran too late")

    monkeypatch.setattr(type(a), method, must_not_run)
    with pytest.raises(ValueError):
        _evaluate(source, A=a)


def _radical_sum(primes):
    return "(" + "+".join(f"sqrt({p})" for p in primes) + ")"


@pytest.mark.parametrize("style", ["product", "prefix", "postfix", "division", "fraction"])
@pytest.mark.parametrize("terms", [3, 9])
def test_literal_scaling_and_products_include_parameter_free_radicals(style, terms):
    primes = list(sp.primerange(2, 70))
    a = _radical_sum(primes[:terms])
    b = _radical_sum(primes[9 : 9 + terms])

    def single(x):
        return r"\begin{bmatrix}" + x + r"\end{bmatrix}"

    left, right = single(a), single(b)
    raw = {
        "product": left + right,
        "prefix": a + right,
        "postfix": left + "*" + b,
        "division": left + "/" + b,
        "fraction": r"\frac{" + left + "}{" + b + "}",
    }[style]
    actual = m.parse_matrix_literal(raw)
    if terms == 9:
        assert actual is None
    else:
        x, y = (
            sum(sp.sqrt(int(p)) for p in chunk) for chunk in (primes[:terms], primes[9 : 9 + terms])
        )
        assert actual == sp.Matrix([[x / y if style in {"division", "fraction"} else x * y]])


@pytest.mark.parametrize(
    "raw",
    [
        r"(x+y)^12\begin{bmatrix}(a+b)^5\end{bmatrix}",
        r"\begin{bmatrix}(a+b)^5\end{bmatrix}*(x+y)^12",
        r"\begin{bmatrix}(a+b)^5\end{bmatrix}/(x+y)^12",
    ],
)
def test_scalar_multipliers_share_the_matrix_product_budget(raw):
    assert m.parse_matrix_literal(raw) is None
    assert m.parse_matrix_literal(raw.replace("^12", "^2")) is not None


@pytest.mark.parametrize("source", ["A*a", "a*A", "A/a", "A*B"])
def test_parameter_free_cost_also_applies_to_concrete_step_matrices(source):
    primes = list(sp.primerange(2, 70))
    for size in (3, 9):
        left, right = (
            sum(sp.sqrt(int(p)) for p in chunk) for chunk in (primes[:size], primes[9 : 9 + size])
        )
        if size == 3:
            assert _evaluate(
                source, A=sp.Matrix([[left]]), B=sp.Matrix([[right]]), a=right
            ) == sp.Matrix([[left / right if source == "A/a" else left * right]])
        else:
            with pytest.raises(ValueError):
                _evaluate(source, A=sp.Matrix([[left]]), B=sp.Matrix([[right]]), a=right)
