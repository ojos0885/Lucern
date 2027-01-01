"""Keep multi-step input bounded before scanning, normalizing or parsing individual steps."""

from time import monotonic

import pytest

from deeptutor.services.practice.stem_verifiers import (
    biology,
    chemistry,
    math_school,
    physics,
    univ_stem,
)

_GRADERS = [
    (biology.verify_biology_steps, "h_bio"),
    (univ_stem.verify_univ_steps, "u_calc"),
    (physics.verify_physics_steps, "h_phys"),
    (math_school.verify_math_school_steps, "h_math"),
    (chemistry.verify_chemistry_steps, "h_chem"),
]


@pytest.mark.parametrize(("grade", "subject"), _GRADERS)
@pytest.mark.parametrize(
    "steps",
    [
        None,
        42,
        "1=1",
        {"x": "1=1"},
        ["1=1", {"answer": "1"}],
        ["1=1"] * 65,
        ["1=1"] * 3000,
        [" " * 4500 + "1=1"],
        ["1" * 9000],
        ["(" * 50 + "1=1" + ")" * 50],
        ["1\0=1"],
        ["1=" * 300 + "1"],
        [" " * 3000 + "1=1"] * 16,
    ],
    ids=[
        "null",
        "number",
        "text",
        "object",
        "nested",
        "65",
        "many",
        "padded",
        "long",
        "nested_group",
        "nul",
        "chain",
        "total",
    ],
)
def test_malformed_or_over_budget_batch_is_declined(grade, subject, steps):
    start = monotonic()
    assert grade(steps, subject_id=subject) is None
    assert monotonic() - start < 1


@pytest.mark.parametrize(
    ("grade", "options", "steps"),
    [
        (
            physics.verify_physics_steps,
            {"subject_id": "h_phys", "expected_answer": "10 m/s"},
            ["36 km/h"],
        ),
        (
            univ_stem.verify_univ_steps,
            {"subject_id": "u_calc", "checker": "check_ode_char_roots"},
            ["r^2-2*r+1=0", "y=C_1*e^x+C_2*x*e^x"],
        ),
        (
            chemistry.verify_chemistry_steps,
            {"subject_id": "h_chem"},
            ["n = 2.8 / 28 = 0.1 mol", "V = 0.1 * 22.4 = 2.24 L"],
        ),
        (
            math_school.verify_math_school_steps,
            {"subject_id": "h_math", "expected_answer": "x=5"},
            ["x=5"],
        ),
    ],
)
def test_ordinary_step_grading_still_works_after_rejection(grade, options, steps):
    assert grade(["1=1"] * 65, **options) is None
    result = grade(steps, **options)
    assert result is not None and result["all_valid"] is True


def test_step_budget_boundaries_and_structural_bonds():
    check = univ_stem._bounded_step_batch
    assert check(["2+3=5"] * 64)
    assert check(["1=" * 256 + "1"])
    assert check(["x" * 4096] * 8)
    assert check(["HC#CH"], chemical=True)
    assert not check(["1#ignored"], chemical=True)
    assert not check(["HC#CH"])
    assert not check(["2+3=5"] * 65)
    assert not check(["1=" * 257 + "1"])
    assert not check(["x" * 4096] * 8 + ["x"])
    assert not check(["x" * 4097])


def test_text_steps_are_bounded_before_even_the_first_normalization(monkeypatch):
    seen = []
    original = biology._normalize_bio_ions

    def record(value, *args, **kwargs):
        seen.append(value)
        return original(value, *args, **kwargs)

    monkeypatch.setattr(biology, "_normalize_bio_ions", record)
    for steps in (["2+3=5"] * 65, ["x" * 4097], ["x" * 4096] * 9, ["x=" * 257 + "1"]):
        assert biology.verify_biology_steps(steps) is None
        assert not seen
    biology.verify_biology_steps(["2+3=5"])
    assert "2+3=5" in seen
