"""Audit #5, batch 2A. A correct verdict requires evidence for the whole answer."""

from fractions import Fraction
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from deeptutor.learning import semantic_assessment as semantic
from deeptutor.learning.grading import grade_answer, has_negation
from deeptutor.reading import socratic_drill as drill
from deeptutor.reading.socratic_drill_models import SocraticDrillItemServer, SocraticDrillSessionServer
from deeptutor.services.practice import answers, grading, quick_check_grader as quick
from deeptutor.services.practice import step_scaffold_runtime as scaffold
from deeptutor.services.practice.math_verifier import check_symbolic_equivalence
from deeptutor.services.practice.stem_verifiers import chemistry
from deeptutor.services.practice.stem_verifiers.physics import verify_physics_answer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "key,answer,subject,correct",
    [
        ("光合作用", "光合", "", False),
        ("光合作用", "并非光合作用", "h_bio", False),
        ("光合作用", "光合作用", "h_bio", True),
        ("电压增大", "电压不会增大", "h_phys", False),
        ("电压增大", "电压没有增大", "", False),
        ("电压增大", "电压未增大", "", False),
        ("电压增大", "电压增大这一判断是错误的", "", False),
        ("电压增大", "电压增大后又减小", "", False),
        ("电压增大", "电压增大", "h_phys", True),
        ("photosynthesis", "Photosynthesis", "", True),
        ("photosynthesis", "not photosynthesis", "", False),
        ("voltage increases", "voltage never increases", "", False),
        ("CO", "Co", "h_chem", False),
        ("CO", "Co", "", False),
        ("CO", "CO", "h_chem", True),
        ("H₂O", "H2O", "", True),
        ("H2O", "H₂O", "j_chem", True),
        ("H2O", "H_{2}O", "", True),
        ("mW", "MW", "", False),
        ("5 mW", "5 MW", "h_phys", False),
        ("5 m/s", "5", "h_phys", False),
        ("x", "X", "h_math", False),
        ("x", "X", "", False),
        ("1/2", "５０％", "h_math", True),
        ("x+0", "x", "", True),
        ("x+x", "x", "", False),
        ("x^2", "x", "", False),
        ("x=2", "y=2", "h_math", False),
        ("2x=4", "4", "", False),
        ("12", "1 2", "", False),
        ("光合作用", "完全无关", "", False),
        ("光合作用", "", "", False),
        ("", "猜测", "", False),
    ],
)
async def test_short_answers_agree_across_entry_points(monkeypatch, key, answer, subject, correct):
    monkeypatch.setattr(quick.offline_tutor_store, "get_tutor_tree", lambda _: None)
    kp = f"{subject}.k1" if subject else ""
    groups = [["电压"], ["增大"]] if key == "电压增大" else []
    pure = quick.grade_short_answer_pure(
        answer, expected_answer=key, kp_id=kp, must_include_any=groups
    )
    spec = quick.WhiteboardQuickCheckSpec(
        check_id="i", kc_id=kp, question_zh="请作答", expected_answer_canonical=key,
        anchor_frame_id="f", anchor_block_id="b", must_include_any=groups,
    )
    board = await quick.grade_quick_check(
        path_id="", kp_id=kp, check_id="i", frame_id="f", learner_answer=answer,
        quick_check_spec=spec, learning_store=object(), guidance_policy="guided_flexible",
    )
    assert (pure["verdict"] == "correct") is correct
    assert (board.verdict == "correct") is correct
    assert not board.mutates_verified_mastered and not board.mutates_fsrs
    assert grade_answer(answer, key, subject_id=subject) is correct
    question = SimpleNamespace(
        visual_context=None, subject_id=subject, knowledge_point_id=kp, question_type="short",
        expected_answer=key, accepted_answers=[], prompt="", explanation="",
    )
    verdict = semantic.exact_verdict(question, answer)
    assert (verdict is not None and verdict.receipt()["is_correct"] is True) is correct


@pytest.mark.parametrize(
    "answer", ["并非增大", "不是增大", "不会增大", "不成正比", "未增大", "无变化",
               "没有增大", "does not increase", "never increases"],
)
def test_negation_is_not_a_keyword_hit(answer):
    assert has_negation(answer)


def test_non_negating_compounds_do_not_flip_the_claim():
    assert not has_negation("不仅增大而且持续增大")
    assert not has_negation("不但电压增大，电流也增大")
    assert not has_negation("not only increasing")


def test_keyword_rubric_without_reference_needs_consistent_polarity(monkeypatch):
    monkeypatch.setattr(quick.offline_tutor_store, "get_tutor_tree", lambda _: None)
    groups = [["电压"], ["增大"]]
    for answer, correct in (("不但电压增大，电流也增大", True), ("电压不会增大", False)):
        grade = quick.grade_short_answer_pure(answer, must_include_any=groups)
        assert (grade["verdict"] == "correct") is correct
    assert quick.grade_short_answer_pure("电压增大")["verdict"] == "uncertain"


@pytest.mark.parametrize("answer", ["光合。", "光 合", "并非光合作用", "光合作用是错的"])
def test_keyword_group_cannot_rescue_a_fragment_or_denial(monkeypatch, answer):
    monkeypatch.setattr(quick.offline_tutor_store, "get_tutor_tree", lambda _: None)
    result = quick.grade_short_answer_pure(
        answer, expected_answer="光合作用", accepted_variants=["photosynthesis"],
        must_include_any=[["光合"]],
    )
    assert result["verdict"] != "correct"


@pytest.mark.asyncio
async def test_semantic_model_cannot_reward_a_fragment_or_reverse_polarity(monkeypatch):
    items = [
        {"question_id": "a", "expected_answer": "光合作用", "answer": "光合"},
        {"question_id": "b", "expected_answer": "电压增大", "answer": "电压不会增大"},
    ]
    rows = [dict(question_id=i, result="correct", confidence=1, feedback="ok") for i in "ab"]
    monkeypatch.setattr(semantic, "_request", AsyncMock(return_value={"verdicts": rows}))
    result = await semantic._judge_answers(None, items)
    assert all(v.receipt()["needs_clarification"] for v in result.values())
    rows[1]["question_id"] = "c"
    with pytest.raises(semantic.AssessmentUnavailable):
        await semantic._judge_answers(None, items)
    for count in (0, 5):
        with pytest.raises(semantic.AssessmentUnavailable):
            await semantic._judge_answers(None, items[:1] * count)
    for confidence, final in ((0.79, False), (0.8, True)):
        verdict = semantic.Verdict(result="correct", confidence=confidence, feedback="ok")
        assert verdict.receipt()["final"] is final


def test_choice_keys_are_sets_and_case_sensitive_values_stay_distinct():
    entry = {"question_type": "multi_choice", "correct_answer": "AB",
             "options": {"A": "CO", "B": "Co", "C": "Cu"}}
    assert answers.check_answer(entry, "BA") is True
    assert answers.check_answer(entry, "A") is False
    entry.update(question_type="choice", correct_answer="A")
    assert answers.check_answer(entry, "CO") is True
    assert answers.check_answer(entry, "Co") is False
    assert answers.check_answer(entry, "co") is False


def _step(key, answer, kind):
    return scaffold._grade_step_answer(
        expected_answer=key, user_answer=answer, answer_type=kind,
        options=[], distractor_misconceptions={}, step_checker="", kc_default_checker="",
        kc_default_plugin="", subject_id="", prompt_zh="", language="zh",
    ).is_correct


@pytest.mark.parametrize(
    "key,answer,correct",
    [
        ("1/2", "0.5", True), ("0.50", r"\frac{1}{2}", True), ("1/2", "５０％", True),
        ("-5", "−5", True), ("-5", "－ ５", True),
        ("1234", "1 234", True), ("12", "1 2", False), ("12345", "1 23 45", False),
        ("1.2", "1 . 2", False), ("1/2", "1 / 2", True), ("1/2", "1 / 0", False),
        ("1/3", "0.333", False), ("0", "1e-400", False),
        ("1", "1/0", False), ("1", "1e1001", False),
    ],
)
def test_exact_number_contract_even_in_scaffold_fallback(monkeypatch, key, answer, correct):
    if correct:
        assert answers._parse_numeric_equivalent(answer) == Fraction(key)
    assert (grading.grade_deterministic(key, answer).correct is True) is correct
    entry = {"question_type": "numeric", "correct_answer": key}
    assert (answers.check_answer(entry, answer) is True) is correct
    assert (check_symbolic_equivalence(answer, key)[0] is True) is correct
    monkeypatch.setattr(scaffold, "dispatch_stem_answer", lambda *args, **kwargs: None)
    assert _step(key, answer, "numeric") is correct


@pytest.mark.parametrize("answer", ["1 2", "1/0", "1e1001"])
def test_invalid_literals_are_not_numbers(answer):
    assert answers._parse_numeric_equivalent(answer) is None


@pytest.mark.parametrize(
    "key,answer,correct",
    [
        ("x", "x+0", True), ("x", "x+x", False), ("x", "x^2", False),
        ("x^2-1", "(x-1)(x+1)", True), ("2", r"\sqrt{2+\sqrt{4}}", True),
        ("2x=4", "x=2", True), ("x=2", "y=2", False),
    ],
)
def test_whole_expressions_precede_fragment_detection(key, answer, correct):
    pytest.importorskip("sympy")
    assert grading.grade_deterministic(key, answer).correct is correct
    assert check_symbolic_equivalence(answer, key, strip_lhs=False)[0] is correct
    assert _step(key, answer, "equation" if "=" in key else "symbolic") is correct


def test_no_symbolic_engine_never_guesses_from_a_fragment(monkeypatch):
    monkeypatch.setitem(sys.modules, "sympy", None)
    monkeypatch.setattr(grading, "math_verify_equivalent", lambda *args: None)
    for answer in ("x+0", "x+x", "x^2"):
        assert grading.grade_deterministic("x", answer).correct is None
    assert grading.grade_deterministic("x^2-1", "(x-1)(x+1)").correct is None
    assert grading.grade_deterministic("2", r"\sqrt{2+\sqrt{4}}").correct is True
    assert grading.grade_deterministic("1/2", "５０％").correct is True
    assert grading.grade_deterministic("x=2", "y=2").correct is not True


@pytest.mark.parametrize(
    "answer,passed",
    [(r"$k \neq 0$", True), ("0 ≠ 2k", True), ("k=0", False), ("x!=0", False), ("k!=1", False)],
)
def test_school_non_equality_compares_the_complete_excluded_relation(answer, passed):
    from deeptutor.services.practice.stem_verifiers.math_school import verify_math_school_answer

    result = verify_math_school_answer(
        r"$k \neq 0$", answer, subject_id="j_math", checker="check_ineq_flip",
    )
    assert result.passed is passed


def test_excluded_value_does_not_discard_the_other_bound():
    from deeptutor.services.practice.stem_verifiers.math_school import verify_math_school_answer

    key = "a <= 3 & a != 1"
    assert verify_math_school_answer(key, key, subject_id="j_math").passed is True
    prose = r"该方程为一元二次方程，因为 $a \neq 0$。"
    assert verify_math_school_answer(prose, prose, subject_id="j_math").passed is True
    for wrong in ("a != 1", "a <= 3", "a <= 4 & a != 1"):
        assert verify_math_school_answer(key, wrong, subject_id="j_math").passed is False


def test_sentence_punctuation_is_ignored_at_the_text_folding_layer():
    assert grading.grade_deterministic("5", "5。").correct is True


def test_relations_are_not_values_without_an_assignment_contract():
    for key, answer in (("2x=4", "4"), ("4", "2x=4"), ("x=2", "2"), ("x=2", "y=2")):
        assert grading.grade_deterministic(key, answer).correct is not True
        assert _step(key, answer, "equation") is False
        quiz = grading.evaluate_deterministic_quiz_grade(
            question_type="equation", options=None, correct_answer=key, user_answer=answer,
        )
        assert quiz is None or quiz["verdict"] != "correct"
        assert answers.check_answer({"question_type": "equation", "correct_answer": key}, answer) is not True
    for kind in ("numeric", "assignment", "evaluation"):
        assert grading.grade_deterministic("x=2", "2", answer_type=kind).correct is True
        assert grading.grade_deterministic("x=2", "y=2", answer_type=kind).correct is not True
    assert grading.grade_deterministic("dy/dx=2x", "2x").correct is True
    assert _step("x=2", "2", "numeric") is True
    assert grading.grade_deterministic("x=1, x=2", "2, 1").correct is True
    assert grading.grade_deterministic("x=1, y=2", "2, 1").correct is not True
    assert grading.grade_deterministic("x=1, x=2", "y=1, y=2").correct is not True


@pytest.mark.parametrize(
    "profile,unit,inside,outside",
    [
        ("junior", "m/s", "100.19", "100.21"), ("senior", "m/s", "100.09", "100.11"),
        ("senior", "Pa", "100.04", "100.06"), ("university", "m/s", "100.009", "100.011"),
    ],
)
def test_physics_tolerance_profiles(profile, unit, inside, outside):
    for value, passed in ((inside, True), (outside, False)):
        result = verify_physics_answer(
            f"100 {unit}", f"{value} {unit}", subject_id="h_phys", strictness_profile=profile,
        )
        assert result.passed is passed


def test_physics_zero_and_required_unit():
    verify = verify_physics_answer
    assert verify("0 m/s", "0.0000000009 m/s", subject_id="h_phys").passed is True
    assert verify("0 m/s", "0.0000000011 m/s", subject_id="h_phys").passed is False
    assert verify("5 m/s", "5", subject_id="h_phys", enforce_target_unit=True).passed is False
    assert verify("5 m/s", "5", subject_id="h_phys", enforce_target_unit=True, unit_suffix="m/s").passed is True
    assert verify("5 mW", "5 MW", subject_id="h_phys").passed is False


def test_reading_requires_the_condition_as_well_as_the_relation():
    item = SocraticDrillItemServer(
        item_id="a", index=0, question="欧姆定律在什么条件下成立？", locator=1,
        expected_key_points=["电阻一定", "电流与电压成正比"], evidence_quote="电阻一定",
    )
    assert drill._covers_key_points(item, "电阻一定时，电流与电压成正比。")
    assert not drill._covers_key_points(item, "电流与电压成正比。")
    assert not drill._covers_key_points(item, "电阻一定时，电流与电压不成正比。")
    assert not drill._covers_key_points(item, "电阻一定时，电流与电压成反比。")


@pytest.mark.asyncio
@pytest.mark.parametrize("backend", ["offline", "timeout", "empty"])
@pytest.mark.parametrize(
    "first,second,expected",
    [
        ("甲" * 27, "甲" * 28, "unclear"),
        ("甲" * 28, "甲" * 27, "unclear"),
        ("电流与电压不成正比", "电流与电压成反比", "unclear"),
        ("电流与电压", "电流与电压", "unclear"),
        ("电阻一定，电流与电压有什么关系？", "电流与电压的关系", "unclear"),
        ("成正比", None, "solid"),
        ("电流与电压成正比", None, "solid"),
        ("不成正比", "电流与电压成正比", "slip"),
        ("跳过", None, "unclear"),
        ("电流与电压", "skip", "unclear"),
    ],
)
async def test_reading_needs_a_claim_not_length_or_overlap(
    monkeypatch, tmp_path, backend, first, second, expected,
):
    service = drill.SocraticDrillService(db_path=tmp_path / "drill.db")
    item = SocraticDrillItemServer(
        item_id="i", index=0, question="电阻一定，电流与电压有什么关系？", locator=1,
        expected_key_points=["电流与电压成正比"], evidence_quote="电阻一定",
    )
    session = SocraticDrillSessionServer(
        drill_id="d", material_id="m", material_revision=1,
        track="paper" if backend == "timeout" else "textbook", page_from=1, page_to=1,
        created_at=1, updated_at=1, items=[item],
    )
    service._save_session(session)
    monkeypatch.setattr(drill, "_resolve_drill_tier", lambda: ("mid", False, False))
    llm = AsyncMock(return_value={} if backend == "empty" else None)
    if backend == "timeout":
        llm.side_effect = TimeoutError
    monkeypatch.setattr(service, "_call_llm_json", llm)
    route = Mock(side_effect=AssertionError("unconfirmed misconception routed"))
    monkeypatch.setattr(service, "_route_textbook_misconception", route)
    monkeypatch.setattr(service, "_route_paper_misconception", route)
    offline = service._grade_answer_offline(session, item, first)
    assert offline["verdict"] == ("unclear" if second else expected)
    reply = await service.submit_answer("d", item_id="i", answer_text=first)
    if second:
        assert reply.verdict == "unclear" and reply.needs_followup
        assert reply.routed_destination == "none"
        reply = await service.submit_answer("d", item_id="i", answer_text=second)
    assert reply.verdict == expected and not reply.needs_followup
    assert reply.routed_destination == "none" and not reply.routed_ref_id
    saved = service._load_session("d").items[0]
    assert saved.resolved and saved.final_verdict == expected
    assert not saved.blindspot_summary and not saved.routed_ref_id
    if (second or first) in {"跳过", "skip"}:
        assert saved.attempts[-1]["skipped"] == "true"
        assert llm.await_count == len(saved.attempts) - 1
    route.assert_not_called()


@pytest.mark.parametrize(
    "raw,reference,atoms,charge,passed",
    [
        ("NH4+", "NH₄⁺", {"N": 1, "H": 4}, 1, True),
        ("NH₄⁺", "NH4+", {"N": 1, "H": 4}, 1, True),
        ("NH₄+", "NH4+", {"N": 1, "H": 4}, 1, True),
        ("NO₃-", "NO3-", {"N": 1, "O": 3}, -1, True),
        ("NO₃⁻", "NO3-", {"N": 1, "O": 3}, -1, True),
        ("SO₄²⁻", "SO4^2-", {"S": 1, "O": 4}, -2, True),
        ("SO₄²-", "SO4^2-", {"S": 1, "O": 4}, -2, True),
        ("SO₄2-", "SO4^2-", {"S": 1, "O": 4}, -2, True),
        ("Fe³⁺", "Fe3+", {"Fe": 1}, 3, True),
        ("Fe₃+", "Fe³⁺", {"Fe": 3}, 1, False),
        ("CO", "CO", {"C": 1, "O": 1}, 0, True),
        ("Co", "CO", {"Co": 1}, 0, False),
        ("H₂O", "H2O", {"H": 2, "O": 1}, 0, True),
        ("H2O", "H₂O", {"H": 2, "O": 1}, 0, True),
        ("H_{2}O", "H2O", {"H": 2, "O": 1}, 0, True),
    ],
)
def test_subscripts_and_charges_survive_normalization(raw, reference, atoms, charge, passed):
    coeff, _, vector, net = chemistry.parse_species(raw)
    assert (coeff, vector, net) == (1, atoms, charge)
    result = chemistry.verify_formula_valence(raw, reference, mode="ion" if charge else "compound")
    assert result.passed is passed
    if raw == "Fe₃+":
        assert result.misconception_code == "jc_ion_charge_sign_pos"
    assert chemistry.verify_chemistry_answer(reference, raw, subject_id="h_chem").passed is passed


@pytest.mark.parametrize(
    "equation,reference,reactants,totals",
    [
        ("NH₄+ + NO₃- -> NH₄NO₃", "NH4+ + NO3- -> NH4NO3", [1, -1], {"N": 2, "H": 4, "O": 3}),
        ("NH₄++OH-→NH₃+H₂O", "NH4+ + OH- -> NH3 + H2O", [1, -1], {"N": 1, "H": 5, "O": 1}),
        ("2H₂+O₂→2H₂O", "2H2 + O2 -> 2H2O", [0, 0], {"H": 4, "O": 2}),
    ],
)
def test_equation_plus_signs_preserve_both_balances(equation, reference, reactants, totals):
    lhs, rhs = chemistry.parse_chemical_equation(equation)
    assert [term[3] for term in lhs] == reactants
    for side in (lhs, rhs):
        assert chemistry._sum_atoms_and_charge(side) == (totals, 0)
    assert chemistry.verify_chemical_equation(equation, reference).passed is True


def test_calc_drill_withholds_the_key_until_a_correct_attempt(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers import calc_drill
    from deeptutor.services.practice.calc_drill import registry

    problem = registry.generate_problem(1, 438)
    store = registry.CalcDrillStore(tmp_path / "calc.db")
    monkeypatch.setattr(registry, "CalcDrillStore", lambda: store)
    app = FastAPI()
    app.include_router(calc_drill.router)
    with TestClient(app) as client:
        for attempt, answer in enumerate(("0", "1", problem.expected_answer)):
            response = client.post(
                "/levels/1/grade", json={"seed": 438, "answer": answer, "reveal": True},
            )
            assert response.status_code == 200
            data = response.json()
            assert data["passed"] is (attempt == 2)
            assert not data["mutates_learner_kc_state"]
            if data["passed"]:
                assert data["expected_latex"] == problem.expected_latex != ""
            else:
                assert data["expected_latex"] == ""
                hints = data["feedback_zh"] + data["zero_spoiler_hint_zh"]
                for spoiler in (problem.expected_latex, problem.expected_answer, "0.8", "4/5", "80%"):
                    assert spoiler not in hints
