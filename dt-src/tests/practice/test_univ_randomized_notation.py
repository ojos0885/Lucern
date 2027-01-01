"""Reproducible writing variants for the three university mathematics graders.

Increase LUCERN_STEM_FUZZ_SEEDS to sample more coefficients, shapes and endpoints.
Every accepted rewrite has a nearby negative control based on the same operands.
"""

from __future__ import annotations

import os
import random

import pytest

from deeptutor.services.practice.stem_verifiers.univ_stem import (
    verify_linalg_answer,
    verify_prob_answer,
    verify_univ_calc_answer,
)

_SEEDS = [
    random.Random(3173389 * i + 9127291).randrange(2**31)
    for i in range(max(4, int(os.getenv("LUCERN_STEM_FUZZ_SEEDS", "4"))))
]


def _check(grade, reference, valid, wrong, **options):
    for given, accepted in ((valid, True), (wrong, False)):
        result = grade(reference, given, **options)
        assert result is not None and result.passed is accepted, (
            reference,
            given,
            accepted,
            options,
        )


@pytest.mark.parametrize("seed", _SEEDS)
def test_fraction_radical_and_angle_rewrites(seed):
    rng = random.Random(seed)
    n = rng.randrange(2, 24)
    d = 2 ** rng.randrange(1, 7)
    k = rng.choice((2, 3, 5, 6, 7, 10, 11, 13))
    _check(
        verify_univ_calc_answer,
        rf"-\frac{{{n}}}{{{d}}}",
        rf"\frac{{-{3 * n}}}{{{3 * d}}}",
        rf"\frac{{{3 * n}}}{{{3 * d}}}",
    )
    _check(verify_univ_calc_answer, f"{n}/{d}", str(n / d), str((n + 1) / d))
    _check(
        verify_univ_calc_answer,
        rf"\frac{{{n}}}{{\sqrt{{{k}}}}}",
        rf"\frac{{{n}\sqrt{{{k}}}}}{{{k}}}",
        rf"\frac{{{n}\sqrt{{{k}}}}}{{{k + 1}}}",
    )
    _check(
        verify_univ_calc_answer,
        str(n),
        rf"{n}\sin^2({k}x)+{n}\cos^2({k}x)",
        rf"{n}\sin^2({k}x)+\cos^2({k}x)",
    )


@pytest.mark.parametrize("seed", _SEEDS)
def test_antiderivative_rewrites(seed):
    rng = random.Random(seed)
    a, b = rng.sample(range(2, 18), 2)
    c = rng.choice(("+C", "+ C", " + C", " +C"))
    _check(
        verify_univ_calc_answer,
        f"{a}*x^{b}+C",
        f"C+{a}x^{b}+{b}",
        f"{a}x^{b}+{b}",
        checker="check_antideriv_const",
    )
    _check(
        verify_univ_calc_answer,
        rf"{a}\ln|x|+C",
        rf"{a}\ln(x){c}",
        rf"\ln(x){c}",
        question="x>0",
        checker="check_antideriv_const",
    )
    _check(
        verify_univ_calc_answer,
        rf"{a}\ln|x|+C",
        rf"{a}\ln|x|{c}",
        rf"{a}\ln(x){c}",
        checker="check_antideriv_const",
    )


@pytest.mark.parametrize("seed", _SEEDS)
def test_matrix_shape_and_one_cell_mutations(seed):
    rng = random.Random(seed)
    rows, cols = rng.choice(((2, 2), (2, 3), (3, 2), (3, 3), (4, 2)))
    cells = rng.sample([n for n in range(-18, 19) if n], rows * cols)
    matrix = [cells[i : i + cols] for i in range(0, len(cells), cols)]
    body = [rf"\frac{{{n * 3}}}{{3}}" for n in cells]
    env = rng.choice(("pmatrix", "bmatrix", "matrix"))

    def latex(width):
        lines = [" & ".join(body[i : i + width]) for i in range(0, len(body), width)]
        return rf"\begin{{{env}}}" + r"\\".join(lines) + rf"\end{{{env}}}"

    reference = str(matrix)
    valid = latex(cols)
    _check(verify_linalg_answer, reference, valid, latex(len(body)), checker="check_matmul_dims")
    idx = rng.randrange(len(cells))
    body[idx] = str(-cells[idx])
    _check(verify_linalg_answer, reference, valid, latex(cols), checker="check_matmul_dims")


@pytest.mark.parametrize("seed", _SEEDS)
def test_vector_order_and_interval_orientation(seed):
    rng = random.Random(seed)
    a, b, c = rng.sample(range(-15, 16), 3)
    _check(
        verify_univ_calc_answer,
        f"({a},{b},{c})",
        f"（{a}；{b}；{c}）",
        f"（{b}；{a}；{c}）",
        checker="check_vector_geom",
    )
    _check(
        verify_univ_calc_answer,
        f"({a},{b},{c})",
        rf"\langle {a},{b},{c}\rangle",
        f"({a},{b})",
        checker="check_vector_geom",
    )
    left, right = sorted((a, b))
    _check(
        verify_univ_calc_answer,
        f"[{left},{right})",
        rf"{right}>x\geq {left}",
        rf"{right}\geq x\geq {left}",
        checker="check_func_domain",
    )
    _check(
        verify_univ_calc_answer,
        f"({left},{right}]",
        f"（{left}，{right}］",
        f"［{left}，{right}］",
        checker="check_func_domain",
    )


@pytest.mark.parametrize("seed", _SEEDS)
def test_units_and_constants(seed):
    rng = random.Random(seed)
    n = rng.randrange(2, 89)
    ctx = {"unit_suffix": "cm^2"}
    _check(
        verify_univ_calc_answer,
        f"{n}*pi",
        rf"{n}\pi\,\mathrm{{cm}}^2",
        rf"{n}\,\mathrm{{cm}}^2",
        problem_context=ctx,
    )
    _check(verify_univ_calc_answer, f"{n}*pi", f"{n}π", f"{n}π cm", problem_context=ctx)
    _check(
        verify_univ_calc_answer,
        f"{n}*e",
        rf"{n}\mathrm{{e}}\,\mathrm{{m}}",
        f"{n} m",
        problem_context={"unit": "m"},
    )


@pytest.mark.parametrize("seed", _SEEDS)
def test_percentages_and_distributions(seed):
    rng = random.Random(seed)
    p = rng.randrange(1, 99)
    n = rng.randrange(2, 40)
    _check(verify_prob_answer, f"{p}/100", f"{p}%", f"{p + 1}%", checker="check_prob_bounds")
    _check(verify_prob_answer, f"B({n},{p}/100)", f"Binomial({n},{p}%)", f"Binomial({n + 1},{p}%)")
    _check(verify_prob_answer, f"N(0,{n * n})", f"N(0,{n}^2)", f"N(0,{n})")


@pytest.mark.parametrize("seed", _SEEDS)
def test_transformed_jordan_blocks_and_congruence(seed):
    """Generate exact examples using invertible integer changes of basis."""
    import json

    import sympy as sp

    rng = random.Random(seed)
    n = rng.randrange(2, 5)

    def transform():
        matrix = sp.eye(n)
        for _ in range(n + 1):
            i, j = rng.sample(range(n), 2)
            matrix[i, :] = matrix[i, :] + rng.choice((-2, -1, 1, 2)) * matrix[j, :]
        assert matrix.det() == 1
        return matrix

    def rows(matrix):
        return [[str(cell) for cell in row] for row in matrix.tolist()]

    def pair(a, b):
        return json.dumps({"A": rows(a), "B": rows(b)})

    p, q = transform(), transform()
    roots = rng.sample(range(1, 9), n - 1)
    roots.append(roots[0])
    diag = sp.diag(*roots)
    jordan = diag.copy()
    jordan[0, n - 1] = rng.choice((-2, -1, 1, 2))
    diagonalizable = p * diag * p.inv()
    defective = q * jordan * q.inv()
    options = {"target_eigenvalues": roots, "require_non_diagonalizable": True}
    _check(
        verify_linalg_answer,
        "构造矩阵",
        json.dumps(rows(defective)),
        json.dumps(rows(diagonalizable)),
        checker="check_diagonalizable",
        problem_context=options,
    )
    same_rank = json.dumps(
        {"kind": "counterexample_pair", "A": [[1, 0], [0, 1]], "B": [[1, 0], [0, 2]]}
    )
    _check(
        verify_linalg_answer,
        same_rank,
        pair(diagonalizable, defective),
        pair(diagonalizable, q * diag * q.inv()),
        checker="check_three_relations_invariants",
    )
    tiny = sp.Rational(1, 10 ** rng.choice((14, 25, 40)))
    signs = sp.eye(n)
    signs[0, 0] = tiny
    positive = p.T * signs * p
    signs[0, 0] = -tiny
    mixed = p.T * signs * p
    target = json.dumps({"kind": "counterexample_pair", "predicate": "congruent_not_similar"})
    _check(
        verify_linalg_answer,
        target,
        pair(positive, positive * 2),
        pair(positive, mixed),
        checker="check_three_relations_invariants",
        problem_context={"n": n},
    )


@pytest.mark.parametrize("seed", _SEEDS)
def test_symbolic_matrix_rewrites_preserve_independent_factors(seed):
    rng = random.Random(seed)
    left, right = rng.sample("ABCDMNPQXY", 2)
    a, b = rng.sample("abckmpxyz", 2)
    k = rng.randint(2, 9)
    n = rng.randint(2, 4)
    options = {
        "checker": "check_noncommutativity",
        "question": f"已知 {left} 和 {right} 为 {n} 阶方阵",
    }
    _check(
        verify_linalg_answer,
        f"({k}*{left}+{a}*{right})^T",
        f"{a}*{right}^T+{k}*{left}^T",
        f"{b}*{right}^T+{k}*{left}^T",
        **options,
    )
    _check(
        verify_linalg_answer, f"adj({left})*{left}", f"det({left})*I", f"det({right})*I", **options
    )
    _check(
        verify_linalg_answer,
        f"{left}^(-1)",
        f"adj({left})/det({left})",
        f"adj({left})/det({right})",
        **options,
    )
    _check(
        verify_linalg_answer,
        f"tr({left}+{k}*I)",
        f"tr({left})+{n * k}",
        f"tr({left})+{k}",
        **options,
    )
