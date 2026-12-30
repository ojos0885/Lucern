"""Exercise typed equivalents and local corruptions through the Calc300 checker.

Raise LUCERN_CALC300_FORMAT_SEEDS for more independent draws at every level.
Eight draws include all the hidden arithmetic errors for each generator.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
import gc
import os
import random
import re

import pytest
import sympy as sp

from deeptutor.services.practice.calc_drill import (
    DEFAULT_UGLY_FILTER,
    generate_problem,
    load_curriculum,
)
from deeptutor.services.practice.calc_drill.registry import _verify_problem_answer
from deeptutor.services.practice.stem_verifiers.univ_stem import (
    _parse_calc_sympy,
    parse_matrix_literal,
    parse_vector_or_multiset_literal,
)

_LEVELS = tuple(load_curriculum())
_INVALID = ("1/0", "ln(0)", "0^0", "1/(x-x)", "9**9**9", "unknown(1)", r"\frac{1}{0}", "1/sin(pi)")
_REPEATS = max(1, int(os.environ.get("LUCERN_CALC300_FORMAT_SEEDS", "1")))


def _typed_answers(problem, index):
    raw = problem.expected_answer
    hidden_error = "+0*(" + _INVALID[index % len(_INVALID)] + ")"
    if problem.input_kind == "matrix":
        m = parse_matrix_literal(raw)
        rows = [[sp.sstr(v) for v in row] for row in m.tolist()]

        def render(values):
            return "［" + "；".join("，".join(r) for r in values) + "］"

        correct = render(rows)
        wrong = render(rows + [rows[-1]])
        rows[0][0] += hidden_error
        return correct, render(rows), wrong

    if problem.input_kind == "tuple":
        values = [sp.sstr(v) for v in reversed(list(parse_vector_or_multiset_literal(raw)))]

        def render(values):
            return "（" + "，".join(values) + "）"

        return (
            render(values),
            render([values[0] + hidden_error, *values[1:]]),
            render(values + [values[0]]),
        )

    lhs, sep, rhs = raw.rpartition("=")
    value = _parse_calc_sympy(rhs)
    assert value is not None
    text = sp.sstr(value).replace("**", "^")
    if problem.domain_id == "D3":
        core = sp.sstr(value.subs(sp.Symbol("C", real=True), 0)).replace("**", "^")
        body = "(" + core + ")"
        valid = [body + " + C", "C + " + body + " + 3", body + "+C"][index % 3]
        return valid, valid + hidden_error, body + "+C-C"

    if value.is_Rational:
        n, d = int(value.p), int(value.q)
        with localcontext() as ctx:
            ctx.prec = 40
            decimal = Decimal(n) / Decimal(d)
        if sp.Rational(str(decimal)) == value and d != 1 and index % 2 == 0:
            text = str(decimal)
        else:
            text = f"({-3 * n})/({-3 * d})"

    if problem.domain_id == "D5":
        text = re.sub(r"\bC_?([12])\b", lambda m: "C_" + ("2" if m[1] == "1" else "1"), text)
    valid = lhs + sep + "(" + text + ")"
    wrong = valid + "+1"
    if problem.generator_id.startswith("ode_"):
        wrong = re.sub(r"\bC(?:_?[12])?\b", "0", valid, count=1)
        assert wrong != valid
    return valid, valid + hidden_error, wrong


@pytest.mark.parametrize("level", _LEVELS, ids=lambda s: f"{s.level_no:03d}-{s.generator_id}")
def test_equivalent_typed_answer_and_local_corruption(level):
    for i in range(_REPEATS):
        threshold = gc.get_threshold()[2]
        if threshold and gc.get_count()[2] >= threshold:
            gc.collect(2)
        seed = random.Random(59471953 * (i + 1) + level.level_no * 98227).randrange(2**31)
        problem = generate_problem(level.level_no, seed)
        correct, poisoned, wrong = _typed_answers(problem, i + level.level_no)
        for answer, valid in ((correct, True), (poisoned, False), (wrong, False)):
            result = _verify_problem_answer(problem, answer)
            assert result[0] is valid, (
                level.level_no,
                seed,
                problem.expected_answer,
                answer,
                result,
            )

        for raw in problem.distractor_misconceptions:
            assert DEFAULT_UGLY_FILTER.is_clean_latex(raw)
            value = _parse_calc_sympy(raw)
            assert value is not None and DEFAULT_UGLY_FILTER.is_clean_expr(value)
            rewrite = f"3*({sp.sstr(value)})/3"
            assert not _verify_problem_answer(problem, rewrite)[0], (
                level.level_no,
                seed,
                raw,
                rewrite,
            )


def teardown_module():
    gc.collect()
