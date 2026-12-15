"""Tests for MCQ semantic fallback, statement-choice assess, and quiz payload normalization."""

from __future__ import annotations

import pytest

from deeptutor.agents.question.pipeline import QuestionPipeline, QuestionType, QuizTemplate
from deeptutor.capabilities.mastery.tools import MasteryQuizTool, _choice_statement
from deeptutor.learning import semantic_assessment as semantic
from deeptutor.learning.models import (
    InteractionStatus,
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    MasteryInteraction,
    PendingOption,
    PendingQuestion,
)
from deeptutor.learning.pending import can_semantically_judge_choice
from deeptutor.learning.service import LearningService, MasteryInteractionError
from deeptutor.learning.storage import LearningStore


def _choice_question(expected: str = "A") -> PendingQuestion:
    return PendingQuestion(
        question_id="q-choice-1",
        knowledge_point_id="kp1",
        prompt="Which statement describes Newton's second law?",
        question_type="choice",
        expected_answer=expected,
        options=[
            PendingOption(label="A", body="Net force equals mass times acceleration"),
            PendingOption(label="B", body="Total energy is always zero"),
        ],
    )


def test_choice_semantic_fallback_allows_paraphrase_and_unresolved_key() -> None:
    q = _choice_question("A")
    # Exact label and exact body stay deterministic.
    exact = semantic.exact_verdict(q, "A")
    assert exact is not None and exact.result == "correct"
    wrong = semantic.exact_verdict(q, "B")
    assert wrong is not None and wrong.result == "incorrect"

    # Declarative paraphrase misses deterministic matching and falls through (None)
    # so the AI semantic judge can evaluate it instead of returning ungraded.
    assert can_semantically_judge_choice("F = ma, acceleration scales with net force", q.choice_map)
    assert semantic.exact_verdict(q, "F = ma, acceleration scales with net force") is None

    # Clarifying questions, empty text, ambiguous multi-option labels, and invalid bare letters
    # remain ungraded rather than calling the semantic judge.
    for blocked in ("", "   ", "A or B", "先告诉我牛顿第二定律是什么？", "E"):
        v = semantic.exact_verdict(q, blocked)
        assert v is not None and v.result == "ungraded", blocked

    # A choice item whose stored key names no option (#3204) also falls through
    # to the AI semantic judge instead of falsely marking a picked option wrong.
    q_bad_key = _choice_question("Richtig, weil F=ma gilt")
    assert semantic.exact_verdict(q_bad_key, "A") is None


@pytest.mark.asyncio
async def test_grade_interaction_semantic_judges_choice_paraphrase_and_group(
    tmp_path, monkeypatch
) -> None:
    store = LearningStore(root=tmp_path / "learning")
    service = LearningService(store=store)
    service.replace_modules_for_path(
        "path1",
        [
            LearningModule(
                id="m1",
                name="Mechanics",
                order=0,
                objective="Apply laws of motion",
                knowledge_points=[
                    KnowledgePoint(
                        id="kp1", module_id="m1", name="Newton 2", type=KnowledgeType.MEMORY
                    ),
                    KnowledgePoint(
                        id="kp2", module_id="m1", name="Work", type=KnowledgeType.MEMORY
                    ),
                ],
            )
        ],
    )
    q = _choice_question("A")
    service.register_question("path1", q)

    judged_items: list[dict] = []

    async def fake_judge(_config, items):
        judged_items.extend(items)
        return {
            item["question_id"]: semantic.Verdict(
                result="correct", confidence=0.95, feedback="Matches option A."
            )
            for item in items
        }

    monkeypatch.setattr(semantic, "judge_answers", fake_judge)

    _progress, interaction, _ = await service.grade_interaction_semantic(
        "path1",
        answer="Force is the product of mass and acceleration",
        question_id=q.question_id,
    )
    assert len(judged_items) == 1
    assert interaction.result["is_correct"] is True
    assert interaction.result["result"] == "correct"

    # Group choice question: ambiguous "A or B" still raises, while declarative
    # paraphrase passes validation and reaches the semantic judge.
    group_q = PendingQuestion(
        question_id="g1",
        knowledge_point_id="kp1",
        prompt="Two quick checks",
        question_type="group",
        expected_answer="",
        questions=[
            PendingQuestion(
                question_id="gq1",
                knowledge_point_id="kp1",
                prompt="Q1",
                question_type="choice",
                expected_answer="A",
                options=[
                    PendingOption(label="A", body="Mass times acceleration"),
                    PendingOption(label="B", body="Velocity squared"),
                ],
            ),
            PendingQuestion(
                question_id="gq2",
                knowledge_point_id="kp2",
                prompt="Q2",
                question_type="short",
                expected_answer="Joule",
            ),
        ],
    )
    service.register_question("path1", group_q)

    with pytest.raises(MasteryInteractionError):
        await service.grade_interaction_semantic(
            "path1",
            answer="",
            question_id="g1",
            answers={"gq1": "A or B", "gq2": "Joule"},
        )

    judged_items.clear()
    _progress, grp_interaction, _ = await service.grade_interaction_semantic(
        "path1",
        answer="",
        question_id="g1",
        answers={"gq1": "Net force equals mass multiplied by acceleration", "gq2": "Joule"},
    )
    assert len(judged_items) == 1
    assert judged_items[0]["question_id"] == "gq1"
    assert grp_interaction.result["is_correct"] is True


def test_choice_statement_resolves_only_matching_card_and_quiz_tool_mentions_math() -> None:
    definition = MasteryQuizTool().get_definition()
    params = {p.name: p.description for p in definition.parameters}
    assert "$...$" in params["question"]
    assert "$...$" in params["options"]
    assert "$...$" in params["explanation"]

    q = _choice_question("A")
    interaction = MasteryInteraction(
        interaction_id="q-choice-1",
        path_id="p",
        question=q,
        status=InteractionStatus.ANSWERED,
        user_answer="A",
        session_id="sess-1",
    )

    class _FakeStore:
        def get_interaction(self, _path_id: str, qid: str):
            return interaction if qid == "q-choice-1" else None

    store = _FakeStore()
    assert (
        _choice_statement(store, "p", "kp1", "A", question_id="q-choice-1", session_id="sess-1")
        == "Net force equals mass times acceleration"
    )
    # Strict bindings refuse missing id, wrong session, wrong kp, wrong choice, or unanswered.
    assert _choice_statement(store, "p", "kp1", "A", question_id="", session_id="sess-1") == ""
    assert _choice_statement(store, "p", "kp1", "A", question_id="q-choice-1", session_id="sess-2") == ""
    assert _choice_statement(store, "p", "kp2", "A", question_id="q-choice-1", session_id="sess-1") == ""
    assert _choice_statement(store, "p", "kp1", "B", question_id="q-choice-1", session_id="sess-1") == ""


def test_question_pipeline_normalizes_labelled_and_unique_choice_keys() -> None:
    tpl = QuizTemplate(
        question_id="q1",
        question_type=QuestionType.CHOICE.value,
        difficulty="medium",
        topic="Physics",
    )
    base = {
        "question": "Pick one",
        "options": {"A": "Velocity", "B": "Acceleration", "C": "Mass", "D": "Force"},
        "explanation": "Because F=ma.",
    }
    assert QuestionPipeline._normalize_quiz_payload(tpl, {**base, "correct_answer": "(B)"})[
        "correct_answer"
    ] == "B"
    assert QuestionPipeline._normalize_quiz_payload(
        tpl, {**base, "correct_answer": "C. Mass"}
    )["correct_answer"] == "C"
    assert QuestionPipeline._normalize_quiz_payload(
        tpl, {**base, "correct_answer": "acceleration"}
    )["correct_answer"] == "B"
    # Conflicting label + body is NOT coerced silently.
    assert (
        QuestionPipeline._normalize_quiz_payload(tpl, {**base, "correct_answer": "A. Force"})[
            "correct_answer"
        ]
        == "A. Force"
    )
