"""All embedded matrix blanks must have renderable, gradable offline guidance."""

import json
from pathlib import Path

from deeptutor.learning.atlas import get_atlas_registry, offline_tutor_store
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _grade_step_answer,
)
from tests.learning.matrix_steps import check_matrix


def test_matrix_blanks_have_a_branch_and_reject_each_distinct_wrong_cell():
    bank = Path(__file__).resolve().parents[2] / "deeptutor/learning/atlas/banks"
    registry = get_atlas_registry()
    runtime = StepScaffoldRuntime(registry=registry)
    seen = set()
    for file in sorted(bank.glob("*/u*.json")):
        raw = file.read_text(encoding="utf-8")
        if "s_matrix_blank" not in raw:
            continue
        for item in json.loads(raw)["specs"]:
            if not any(step["step_id"] == "s_matrix_blank" for step in item["steps"]):
                continue
            kid = item["sub_kc_id"]
            branch = offline_tutor_store.get_step_branch(kid, "s_matrix_blank")
            assert branch and branch["why_this_step_zh"] and branch["everyday_analogy_zh"], kid
            spec, _ = runtime._resolve_problem_spec(kid, mode="L0", seed=0)
            step = next(s for s in spec.steps if s.step_id == "s_matrix_blank")
            assert [h.kind for h in step.hints] == ["text_hint", "sub_scaffold", "worked_step"]
            sub = step.hints[1]
            assert sub.sub_expected in sub.sub_options and len(set(sub.sub_options)) >= 2
            wrong = check_matrix(step)
            binding = registry.get_kc(kid).verifier_binding or {}
            for candidate in [step.expected_answer, *wrong]:
                grade = _grade_step_answer(
                    expected_answer=step.expected_answer,
                    user_answer=candidate,
                    answer_type=step.answer_type,
                    options=step.options,
                    distractor_misconceptions=step.distractor_misconceptions,
                    step_checker=step.checker or "",
                    kc_default_checker=binding.get("checker", ""),
                    kc_default_plugin=binding.get("plugin", ""),
                    subject_id=spec.subject_id,
                    prompt_zh=step.prompt_zh,
                    language="zh",
                )
                assert grade.is_correct == (candidate == step.expected_answer), (kid, candidate)
            seen.add(kid)
    assert len(seen) >= 12 and len({kid.split(".")[0] for kid in seen}) == 10
