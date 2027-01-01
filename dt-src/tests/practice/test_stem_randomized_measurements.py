"""Reproducible writing variants for school science and numeric measurement graders.

Increase LUCERN_STEM_FUZZ_SEEDS to sample more coefficients, shapes and endpoints.
Every accepted rewrite has a nearby negative control based on the same operands.
"""

from __future__ import annotations

import os
import random

import pytest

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
def test_physical_measurement_and_symbolic_rewrites(seed):
    from deeptutor.services.practice.stem_verifiers.physics import verify_physics_answer as grade

    rng = random.Random(seed)
    n, k = rng.sample(range(1, 51), 2)
    _check(grade, f"{5 * n} m/s", f"{18 * n} km/h", f"{5 * n} km/h", subject_id="h_phys")
    _check(grade, f"-{n}e-9 C", f"-{n} nC", f"{n} nC", subject_id="h_phys")
    _check(grade, f"{n} kJ", rf"{1000 * n}\,\mathrm{{J}}", f"{1000 * n} N", subject_id="h_phys")
    _check(
        grade,
        f"-{n}*x/{k}",
        rf"\frac{{-{n}x}}{{{k}}}",
        rf"\frac{{{n}x}}{{{k}}}",
        subject_id="h_phys",
        checker="check_symbolic_formula",
    )


@pytest.mark.parametrize("seed", _SEEDS)
def test_chemical_quantity_rewrites(seed):
    from deeptutor.services.practice.stem_verifiers.chemistry import (
        verify_chemistry_answer as grade,
    )

    rng = random.Random(seed)
    n = rng.randrange(1, 60)
    _check(
        grade,
        f"{n} mol/L",
        f"{1000 * n} mmol/L",
        f"{n} mmol/L",
        subject_id="h_chem",
        checker="check_molarity_solution",
    )
    _check(
        grade,
        f"-{n} kJ/mol",
        f"-{1000 * n} J/mol",
        f"{1000 * n} J/mol",
        subject_id="h_chem",
        checker="check_thermochem_hess",
    )
    _check(
        grade,
        f"{60 * n} mol/(L·min)",
        f"{n} mol/(L·s)",
        f"{n} s",
        subject_id="h_chem",
        checker="check_reaction_rate",
    )
    _check(
        grade,
        f"{n}%",
        f"{n / 100:.2f}",
        f"{n / 100:.2f} kg",
        subject_id="h_chem",
        checker="check_titration_quantitative",
    )


@pytest.mark.parametrize("seed", _SEEDS)
def test_school_decimal_radical_and_sign_rewrites(seed):
    from deeptutor.services.practice.stem_verifiers.math_school import (
        verify_math_school_answer as grade,
    )

    rng = random.Random(seed)
    n = rng.randrange(2, 39)
    d = 2 ** rng.randrange(1, 6)
    p = rng.choice((2, 3, 5, 7, 11, 13))
    _check(
        grade, f"-{n}/{d}", str(-n / d), str(n / d), subject_id="j_math", checker="check_sign_flip"
    )
    _check(
        grade,
        f"{n}/sqrt({p})",
        rf"\frac{{{n}\sqrt{{{p}}}}}{{{p}}}",
        rf"\frac{{{n}\sqrt{{{p}}}}}{{{p + 1}}}",
        subject_id="j_math",
        checker="check_sign_flip",
    )
    _check(
        grade,
        f"sqrt({n * n * p})",
        f"{n}*sqrt({p})",
        f"sqrt({n * n * p})",
        subject_id="j_math",
        checker="check_radical_simplest",
    )
