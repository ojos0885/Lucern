"""WP-C2 Cross-Platform Deterministic Python Code Grading Tests (Windows/macOS Pyodide Harness)."""

from __future__ import annotations

import pytest

from deeptutor.services.practice.code_sandbox import (
    build_pyodide_grading_harness,
    parse_pyodide_grading_output,
)
from deeptutor.services.practice.grading import grade_deterministic


def _exec_harness_locally(harness_code: str) -> str:
    import json
    import subprocess
    import sys

    from deeptutor.services.practice.code_sandbox import compare_case_results

    plan = json.loads(harness_code)
    outputs = []
    for role in ("reference", "student"):
        payload = json.dumps(plan[role])
        script = (
            plan["runner"] + "\nprint(json.dumps(run_cases(json.loads(" + repr(payload) + "))))"
        )
        run = subprocess.run(
            [sys.executable, "-I", "-S", "-c", script],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        outputs.append(json.loads(run.stdout))
    return json.dumps(compare_case_results(plan, *outputs))


def test_pyodide_harness_grades_correct_and_buggy_solutions_deterministically() -> None:
    expected = (
        "def two_sum_sorted(nums, target):\n"
        "    lo, hi = 0, len(nums) - 1\n"
        "    while lo < hi:\n"
        "        s = nums[lo] + nums[hi]\n"
        "        if s == target: return [lo, hi]\n"
        "        if s < target: lo += 1\n"
        "        else: hi -= 1\n"
        "    return []\n"
        "assert two_sum_sorted([1, 2, 4, 7], 6) == [1, 2]\n"
        "assert two_sum_sorted([], 5) == []\n"
    )
    good_student = (
        "def two_sum_sorted(nums, target):\n"
        "    seen = {}\n"
        "    for i, x in enumerate(nums):\n"
        "        if target - x in seen:\n"
        "            return [seen[target - x], i]\n"
        "        seen[x] = i\n"
        "    return []\n"
    )
    buggy_student = (
        "def two_sum_sorted(nums, target):\n"
        "    return [0, 1]\n"
    )

    good_harness = build_pyodide_grading_harness(expected, good_student, question="Implement function")
    assert good_harness is not None
    assert good_harness["engine"] == "pyodide_opaque_iframe"
    good_out = _exec_harness_locally(good_harness["harness_code"])
    good_res = parse_pyodide_grading_output(good_out, language="en")
    assert good_res is not None
    assert good_res.correct is True
    assert good_res.tier == "code_unit_test"
    assert good_res.details["tests_run"] >= 2

    buggy_harness = build_pyodide_grading_harness(expected, buggy_student, question="Implement function")
    assert buggy_harness is not None
    buggy_out = _exec_harness_locally(buggy_harness["harness_code"])
    buggy_res = parse_pyodide_grading_output(buggy_out, language="en")
    assert buggy_res is not None
    assert buggy_res.correct is False
    assert buggy_res.details["counterexample"] is not None


def test_pyodide_harness_blocks_unsafe_imports_and_integrates_with_grade_deterministic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = "def f(x):\n    return x * 2\nassert f(3) == 6\n"
    evil = "import os\ndef f(x):\n    return x * 2\n"
    assert build_pyodide_grading_harness(expected, evil) is None

    # Simulate Windows/macOS where OS bwrap is unavailable
    monkeypatch.setattr("deeptutor.services.practice.code_sandbox._sandbox_argv", lambda _p: None)
    res = grade_deterministic(expected, "def f(x):\n    return x + x\n", question="Implement function")
    assert res.correct is None
    assert res.feedback == "client_pyodide_required"
    assert "pyodide_harness" in res.details
    assert res.details["pyodide_harness"]["engine"] == "pyodide_opaque_iframe"
