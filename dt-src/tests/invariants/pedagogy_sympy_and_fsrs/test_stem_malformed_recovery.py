"""Deterministic malformed input probes. Each rejection is followed by a valid answer."""

from __future__ import annotations

import os
import random
import time

import pytest

from deeptutor.services.practice.stem_verifiers import chemistry, math_school, physics
from deeptutor.services.practice.stem_verifiers import univ_stem as u


def _invalid(seed):
    rng = random.Random(seed)
    a = rng.randrange(2, 40)
    x = str(rng.randrange(2, 45))
    b = a + rng.randrange(1, 60)
    fragments = [
        f"{b}/({a}-{a})",
        f"1/(1/({x}-{x}))",
        rf"\frac{{{b}}}{{{a}-{a}}}",
        "(" + x + "+" + str(b) + "]",
        "(1+#" + x + ")",
        rf"\sqrt{{-{b}}}",
        "1+" * rng.randint(251, 1024) + x,
        "(" * rng.randint(26, 90) + x + ")" * rng.randint(26, 90),
        f"9**9**{a}",
        f"ln(-{b})",
        f"sqrt(-{a})",
        f"0^(-{a})",
        "1e-" + str(rng.randint(5000, 999999)),
        rf"\frac{{{x}}}{{}}",
        rf"\qwerty{{{a}}}",
        "不是答案;" + x + "未知",
        "0/" + str(a) + "\0" + x,
        f"1/{a} # {b}",
        r"\left(\sqrt{" * rng.randrange(20, 40) + x,
        r"\frac{" * rng.randrange(25, 50) + x,
        "v.__fake__(" + x + ")",
        f"(__test__({x}))",
        "." * rng.randrange(3, 200) + x,
        "}$" + x + "$(",
        "「" + x + "}}",
        "3*\ud800*" + x,
        f"unknown_tag!({x})",
        "中文＋非法@" + x,
        f"sin({x},1,1)",
        f"log({a},1)",
        f"1/ln({b}-{b - 1})",
        f"(({a}-{a})^0)",
        f"({b}/{a})/(0^2)",
        f"sqrt(({a})-({b}))",
    ]
    idx = seed % len(fragments)
    value = fragments[idx]
    return idx, a, value


def _cases(seed):
    idx, a, raw = _invalid(seed)
    result = str(a)
    poisoned = result + "+0*(" + raw + ")"
    return (
        idx,
        raw,
        poisoned,
        a,
        [
            ("calc", u.verify_univ_calc_answer, result, poisoned, "check_limit_exact"),
            (
                "vector",
                u.verify_univ_calc_answer,
                f"({result},1)",
                f"({poisoned},1)",
                "check_vector_geom",
            ),
            (
                "matrix",
                u.verify_linalg_answer,
                f"[[{result},0],[1,0]]",
                f"[[{poisoned},0],[1,0]]",
                "check_matmul_dims",
            ),
            (
                "prob",
                u.verify_prob_answer,
                result + "/100",
                "(" + poisoned + ")/100",
                "check_prob_bounds",
            ),
            ("phys", physics.verify_physics_answer, result, poisoned, "check_symbolic_formula"),
            ("school", math_school.verify_math_school_answer, result, poisoned, "check_sign_flip"),
            ("chem", chemistry.verify_chemistry_answer, result, poisoned, "check_equilibrium_k"),
        ],
    )


@pytest.mark.parametrize("seed", range(max(34, int(os.getenv("LUCERN_STEM_INVALID_SEEDS", "34")))))
def test_invalid_component_is_rejected_without_poisoning_following_answers(seed):
    idx, raw, bad, n, rows = _cases(seed)
    for name, grade, expected, answer, checker in rows:
        start = time.monotonic()
        result = grade(expected, answer, checker=checker)
        assert result is None or not result.passed, (seed, idx, name, ascii(raw[:72]))
        assert time.monotonic() - start < 4, (seed, idx, name)
        corrected = answer.replace(bad, f"({2 * n}/2)")
        result = grade(expected, corrected, checker=checker)
        assert result is not None and result.passed, (seed, idx, name, corrected)
