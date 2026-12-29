"""Run the student-facing diagnostic and worked steps, including parameter variations."""

from __future__ import annotations

import math
import re

from deeptutor.learning.atlas import get_atlas_registry, render_diagnostic_item


def test_one_diagnostic_asks_one_question():
    for seed in range(10):
        particle = render_diagnostic_item("diag.h_phys.u01.t01.s1", seed=seed)
        properties = render_diagnostic_item("diag.u_calc.u01.t01.s1", seed=seed)
        assert particle.template_quality == properties.template_quality == "dedicated"
        assert "质点" in particle.prompt_zh
        assert "先判断反函数" not in properties.prompt_zh
        assert len(set(properties.options.values())) == 4


def test_rank_options_explain_the_dimension_instead_of_guessing_a_number():
    for seed in range(3):
        item = render_diagnostic_item("diag.u_linalg.u03.t10.s3", seed=seed)
        choices = list(item.options.values())
        assert item.template_quality == "dedicated"
        assert len(set(choices)) == 4 and all("秩" in option for option in choices)
        assert sum("核相同" in option for option in choices) == 1
        lesson = get_atlas_registry().get_sub_kc_bank_spec("u_linalg.u03.t10.s3", seed=seed)
        assert lesson is not None and str(lesson.final_answer) == "2"


def test_photoelectric_worked_steps_show_powers_of_ten_and_keep_si_grading():
    reg = get_atlas_registry()
    seen = set()
    for seed in range(32):
        lesson = reg.get_sub_kc_bank_spec("h_phys.u13.t01.s3", seed=seed)
        assert lesson is not None
        params = lesson.instantiated_params
        frequency = float(params["nu_coeff"]) * 1e14
        seen.add(frequency)
        for step, value, exponent in zip(
            lesson.steps, (6.63e-34 * frequency, 3e8 / frequency), (-19, -7), strict=True
        ):
            assert math.isclose(float(step.expected_answer), value, rel_tol=1e-8)
            tail = step.action_zh.split("=")[-1].strip()
            factor = re.match(r"(\d+(?:\.\d+)?)\s*\\times\s*10\^\{(-?\d+)\}", tail)
            assert factor and int(factor[2]) == exponent, tail
            assert math.isclose(float(factor[1]) * 10**exponent, value, rel_tol=1e-8)
            assert not re.search(r"\d[eE][+-]\d", step.action_zh)
            assert not re.search(r"\d[eE][+-]\d", step.hints[-1].prompt_zh)
    assert len(seen) >= 4


def test_first_step_follows_the_selected_function_property():
    reg = get_atlas_registry()
    checks = {
        "对称区间": ("绝对值", "$2,0$"),
        "[a, c]": ("距离", "$1,0,1$"),
        "周期函数": ("横坐标", "从正侧趋近于 $0$"),
        "外层": ("输出", "$g(x_1)>g(x_2)$"),
    }
    seen = set()
    for seed in range(32):
        spec = reg.get_sub_kc_bank_spec("u_calc.u01.t01.s1", seed=seed)
        assert spec is not None
        (topic,) = [name for name in checks if name in spec.stem_zh]
        seen.add(topic)
        cue, result = checks[topic]
        first, last = spec.steps
        assert cue in first.action_zh and topic in last.prompt_zh
        assert first.options[first.expected_answer] == result
        assert first.hints[1].sub_expected in first.hints[1].sub_options
        assert "{first_" not in spec.model_dump_json(exclude={"instantiated_params"})
    assert seen == set(checks)


def test_scaffold_shuffle_keeps_the_answer_and_defers_the_reason_until_the_worked_step():
    from deeptutor.services.practice.step_scaffold_runtime import _prepare_problem_spec

    original = get_atlas_registry().get_sub_kc_bank_spec("u_linalg.u01.t01.s2", seed=2)
    assert original is not None
    seen = set()
    for seed in range(12):
        shown, _ = _prepare_problem_spec(original, seed=seed)
        question, worked = shown.steps[1].hints[1:]
        assert question.sub_expected == "原值乘 $-1$"
        assert question.sub_options.count(question.sub_expected) == 1
        seen.add(question.sub_options.index(question.sub_expected))
        assert all("对换" not in answer for answer in question.sub_options)
        assert "对换" in worked.prompt_zh
    assert seen == {0, 1}


def test_conveyor_shows_the_unit_of_the_target_without_changing_the_numeric_result():
    reg = get_atlas_registry()
    seen = set()
    for seed in range(40):
        lesson = reg.get_sub_kc_bank_spec("h_phys.u03.t09.s3", seed=seed)
        assert lesson is not None
        case = lesson.instantiated_params["sc"]
        unit = "s" if "时间" in case else "m"
        seen.add((unit, str(lesson.final_answer)))
        step = lesson.steps[1]
        assert all(text.endswith(" " + unit) for text in step.options.values())
        assert step.options[step.expected_answer] == f"{lesson.final_answer} {unit}"
        assert step.options[step.expected_answer] in step.action_zh
        assert step.unit_suffix == unit
        assert not step.hints[-1].prompt_zh.endswith(f"因此，{lesson.final_answer}。")
    assert seen == {("s", "1"), ("s", "2"), ("s", "3"), ("m", "4"), ("m", "9")}


def test_unseen_polarizer_uses_intensity_not_the_amplitude_ratio():
    import gzip
    import json
    from pathlib import Path

    unit = Path(__file__).resolve().parents[2] / "deeptutor/learning/atlas/banks/h_phys/u09.json"
    rows = json.loads(unit.read_text(encoding="utf-8"))["specs"]
    kid = "h_phys.u09.t11.s3"
    cases = [next(r for r in rows if r["sub_kc_id"] == kid)["unseen_transfer"]]
    variants = unit.parents[2] / "offline_packs" / "variants"
    for path in sorted(variants.glob("h_phys*.jsonl.gz")):
        with gzip.open(path, "rt", encoding="utf8") as stream:
            cases.extend(
                record["spec"]["unseen_transfer"]
                for record in map(json.loads, stream)
                if record["sub_kc_id"] == kid
            )
    tested = set()
    for case in cases:
        stem = case["stem_zh"]
        incident = int(re.search(r"(\d+)\s*个单位", stem)[1])
        angles = [int(a) for a in re.findall(r"(\d+)°", stem)]
        if "完全消光" in stem:
            angles[0] += 90
        projection = math.prod(math.cos(math.radians(angle)) for angle in angles)
        power = incident * projection**2
        tested.add((incident, tuple(angles), round(power, 9)))
        assert math.isclose(power, float(case["final_answer"]))
        if 0 < abs(projection) < 1:
            assert not math.isclose(float(case["final_answer"]), incident * abs(projection))
        step = case["steps"][-1]
        assert step["options"][step["expected_answer"]] == case["final_answer"]
        assert len(set(step["options"].values())) == len(case["final_options"]) == 4
        for option in case["final_options"]:
            assert step["options"][option["key"]] == option["text"]
            assert (option.get("is_correct") == "true") == (option["text"] == case["final_answer"])
    assert tested == {(8, (180,), 8), (8, (45,), 4), (8, (60, 45), 1)}


def _displayed_result(kid, seed, replacement=None):
    from deeptutor.services.practice.step_scaffold_runtime import (
        StepScaffoldRuntime,
        _prepare_problem_spec,
    )

    reg = get_atlas_registry()
    original = reg.get_sub_kc_bank_spec(kid, seed=seed)
    assert original is not None
    if replacement is not None:
        original = original.model_copy(update={"final_answer": replacement})
    raw = original.model_dump_json()
    shown, _ = _prepare_problem_spec(original, seed=seed)
    runtime = StepScaffoldRuntime(registry=reg)
    runtime.start_session(
        session_id="worked", path_id="scaffold", atlas_kc_id=kid, seed=seed, problem_spec=original
    )
    reply = runtime.reveal_worked_example(session_id="worked")
    assert original.model_dump_json() == raw
    assert not reply["mutates_verified_mastered"] and not reply["mutates_fsrs"]
    return shown, reply["worked_example_steps"], reply["final_answer_markdown"]


def test_displayed_result_keeps_the_shuffled_letter_and_prints_the_full_answer_once():
    letters = set()
    for kid in ("u_calc.u01.t01.s1", "h_phys.u09.t05.s1"):
        for seed in range(6):
            shown, steps, result = _displayed_result(kid, seed)
            last = shown.steps[-1]
            assert last.options[last.expected_answer] == shown.final_answer
            letters.add(last.expected_answer)
            assert result == f"{last.expected_answer}. {shown.final_answer}"
            assert shown.final_answer not in steps[-1]["derivation_markdown"]
            assert steps[-1]["pitfall_note_zh"]
            first = shown.steps[0]
            if kid.startswith("h_phys."):
                answer = first.options[first.expected_answer]
                assert steps[0]["derivation_markdown"].count(answer) == 1
                assert f"{first.expected_answer}. {answer}" in steps[0]["derivation_markdown"]
    assert len(letters) > 1


def test_displayed_result_preserves_the_rank_argument_and_each_distinct_conclusion():
    _, steps, result = _displayed_result("u_linalg.u03.t10.s3", 0)
    assert "r(AA^T)" in steps[-1]["derivation_markdown"]
    assert "参考结果" not in steps[-1]["derivation_markdown"]
    assert "实向量" in steps[-1]["pitfall_note_zh"]
    assert result.strip("$") == "2"
    extra = "秩为 2，还要说明实数条件。"
    _, steps, result = _displayed_result("u_linalg.u03.t10.s3", 0, extra)
    assert "参考结果：$2$" in steps[-1]["derivation_markdown"] and result == extra


def test_displayed_result_never_typesets_numeric_exponents_as_e_minus_a_number():
    for seed in (0, 1, 3, 9):
        shown, steps, result = _displayed_result("h_phys.u13.t01.s3", seed)
        assert r"\times 10^{-19}" in steps[0]["derivation_markdown"].split("参考结果：")[-1]
        assert "参考结果" not in steps[-1]["derivation_markdown"]
        assert r"\times 10^{-7}" in result and result.endswith(" m")
        assert not re.search(r"\d[eE][+-]?\d", str(steps) + result)
        assert math.isclose(
            float(result.split("\\")[0].strip("$ ")) * 1e-7,
            float(shown.steps[-1].expected_answer),
        )
    other = "另算 $2e-3$，不要改写式中的常数。"
    _, steps, result = _displayed_result("h_phys.u13.t01.s3", 0, other)
    assert result == other and r"\times 10^{-7}" in steps[-1]["derivation_markdown"]


def test_shuffled_conveyor_conclusions_include_the_unit_and_keep_numeric_grading():
    for seed in (0, 1, 4, 5, 26):
        shown, steps, result = _displayed_result("h_phys.u03.t09.s3", seed)
        last = shown.steps[-1]
        assert shown.final_answer.isdigit()
        assert result == f"{last.expected_answer}. {shown.final_answer} {last.unit_suffix}"
        assert "参考结果" not in steps[-1]["derivation_markdown"]
