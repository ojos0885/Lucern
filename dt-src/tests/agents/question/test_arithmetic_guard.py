from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from deeptutor.agents.question.arithmetic_guard import numeric_identity_issues
from deeptutor.agents.question.pipeline import QuestionPipeline, QuizPlan, QuizTemplate
from deeptutor.core.context import UnifiedContext
from deeptutor.services.llm.config import LLMConfig


@pytest.mark.parametrize(
    "equation", ["1+1-1=0", "2*(3+1)=7", r"\frac{1}{2}+\frac{1}{2}=2", "1−1=1", "2^3=6"]
)
def test_false_numeric_identity_is_reported(equation):
    assert numeric_identity_issues({"correct_answer": f"The result is ${equation}$."})


@pytest.mark.parametrize(
    "text",
    [
        "$1+1-1=1$",
        "$0.1+0.2=0.3$",
        r"$\frac{1}{2}+\frac{1}{2}=1$",
        "Incorrect: $1+1-1=0$",
        "错误：$1+1-1=0$",
        "$f'(x)=2x$",
        "$__import__('os').system('anything')=0$",
        "$2^999999999=0$",
        "$1/0=0$",
    ],
)
def test_valid_or_unsupported_or_explicitly_false_example_is_not_asserted_wrong(text):
    assert numeric_identity_issues({"correct_answer": text}) == []


def test_wrong_distractor_is_not_treated_as_an_asserted_reference_identity():
    assert numeric_identity_issues({"options": {"A": "$1+1-1=0$"}, "correct_answer": "B"}) == []


def test_literal_decimal_precision_is_preserved():
    assert (
        numeric_identity_issues(
            {"correct_answer": "$0.1234567890123456789*10=1.234567890123456789$"}
        )
        == []
    )
    assert numeric_identity_issues(
        {"correct_answer": "$0.12345678901234567890=0.12345678901234567891$"}
    )


@pytest.mark.parametrize(
    "text",
    ["This yields a contradiction: $1=0$", "$1=0$ is false", "由此得到矛盾：$1=0$", "$1=0$，矛盾"],
)
def test_explicit_contradictions_are_allowed(text):
    assert numeric_identity_issues({"correct_answer": text}) == []


async def run_question(monkeypatch, *, original, repaired):
    monkeypatch.setattr(
        "deeptutor.agents.question.pipeline.get_llm_config",
        lambda: LLMConfig(model="test-model", api_key="test-key"),
    )
    pipeline = QuestionPipeline(language="en")
    monkeypatch.setattr(pipeline, "_tool_list_text", lambda context: "")
    monkeypatch.setattr(pipeline, "_use_native_tools", lambda context: False)
    monkeypatch.setattr(
        "deeptutor.agents.question.pipeline.run_agentic_loop",
        AsyncMock(return_value=SimpleNamespace(final_text=json.dumps(original))),
    )
    repair = AsyncMock(return_value=repaired)
    monkeypatch.setattr(pipeline, "_repair_quiz_payload", repair)
    # These tests isolate the deterministic guard. Independent review has its
    # own transport/failure tests in test_question_pipeline_content_review.py.
    monkeypatch.setattr(
        pipeline, "_review_quiz_payload", AsyncMock(return_value={"verdict": "PASS"})
    )
    template = QuizTemplate(
        question_id="q", topic="product rule", question_type="written", difficulty="medium"
    )
    return (
        pipeline,
        repair,
        dict(
            template=template,
            question_number=1,
            total_questions=1,
            exploration_trace="Product and reciprocal rules.",
            plan=QuizPlan(analysis="", templates=[template]),
            previous_pairs=[],
            image_attachments=[],
            context=UnifiedContext(user_message="Quiz me"),
            stream=SimpleNamespace(progress=AsyncMock()),
            client=object(),
        ),
    )


BAD = {
    "question": r"Show that the derivative of $x\cdot x\cdot(1/x)$ is zero.",
    "question_type": "written",
    "correct_answer": "The three terms sum to $1+1-1=0$.",
    "explanation": "The expression is constant.",
}
GOOD = {
    "question": r"For $x\ne0$, differentiate $x\cdot x\cdot(1/x)$.",
    "question_type": "written",
    "correct_answer": "The three terms sum to $1+1-1=1$.",
    "explanation": "The original expression simplifies to x on its domain, so its derivative is 1.",
}


@pytest.mark.asyncio
async def test_real_quiz_step_rejects_known_wrong_answer_after_one_failed_repair(monkeypatch):
    pipeline, repair, kwargs = await run_question(monkeypatch, original=BAD, repaired=BAD)
    with pytest.raises(ValueError, match="arithmetic consistency"):
        await pipeline._quiz_one(**kwargs)
    assert repair.await_count == 1
    assert any("1+1-1=0" in issue for issue in repair.call_args.kwargs["issues"])


@pytest.mark.asyncio
async def test_real_quiz_step_returns_only_repaired_question_answer_and_explanation(monkeypatch):
    pipeline, repair, kwargs = await run_question(monkeypatch, original=BAD, repaired=GOOD)
    pair = await pipeline._quiz_one(**kwargs)
    assert repair.await_count == 1
    assert pair.question == GOOD["question"] and pair.correct_answer == GOOD["correct_answer"]
    assert pair.explanation == GOOD["explanation"] and not pair.metadata.get("issues")


@pytest.mark.asyncio
async def test_consistent_question_does_not_add_an_arithmetic_repair_call(monkeypatch):
    pipeline, repair, kwargs = await run_question(monkeypatch, original=GOOD, repaired=None)
    pair = await pipeline._quiz_one(**kwargs)
    repair.assert_not_awaited()
    assert pair.correct_answer == GOOD["correct_answer"]
