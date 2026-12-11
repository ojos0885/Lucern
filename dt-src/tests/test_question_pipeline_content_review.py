"""Independent review gates cards, with synthetic provider and isolated ledger."""

import asyncio
from copy import deepcopy
import json
import sqlite3
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from deeptutor.agents.question.pipeline import QuestionPipeline, QuizTemplate
from deeptutor.core.context import Attachment, UnifiedContext
from deeptutor.runtime.agentic import LabeledStepResult
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.llm import metrics, usage_ledger
from deeptutor.services.llm.attribution import call_attribution_scope, current_call_attribution
from deeptutor.services.llm.config import LLMConfig
from deeptutor.services.llm.reasoning_params import RETRY_REASONING_EFFORT

GOOD = {
    "question_type": "concept",
    "question": "For differentiable u, v, w, is (uvw)' = u'vw + uv'w + uvw'?",
    "correct_answer": "true",
    "explanation": "Apply the two-factor product rule to (uv)w, then to uv: two applications yield three terms.",
}
CONTRADICTORY = {
    **GOOD,
    "explanation": "Use the product rule twice. Three applications produce three terms. Differentiating two factors in the same step gives second-order increments that vanish after division by h.",
}
FALSE_PREMISE = {
    "question_type": "written",
    "question": r"Prove that x*x*(1/x) is constant for x != 0.",
    "correct_answer": r"The derivative is $1+1-1=0$.",
    "explanation": "The expression is constant.",
}
CORRECTED_PREMISE = {
    "question_type": "written",
    "question": r"Differentiate x*x*(1/x) for x != 0.",
    "correct_answer": r"The derivative is $1+1-1=1$.",
    "explanation": "The expression is x on the stated domain; its derivative is 1.",
}
REFERENCE = {"material_id": "material-1", "locator": 130, "revision": 1}


def verdict(*failed, options=False, source=False):
    checks = {
        "premise": "PASS",
        "answer": "PASS",
        "explanation": "PASS",
        "options": "PASS" if options else "NOT_APPLICABLE",
        "source": "PASS" if source else "NOT_APPLICABLE",
    }
    checks.update({key: "FAIL" for key in failed})
    return {
        "verdict": "FAIL" if failed else "PASS",
        "checks": checks,
        "issues": [
            {"dimension": key, "reason": "Independently verified inconsistency."} for key in failed
        ],
    }


def step(value, **kwargs):
    return LabeledStepResult(label="FINISH", text=json.dumps(value), **kwargs)


@pytest.fixture
def pipeline(monkeypatch):
    monkeypatch.setattr(
        "deeptutor.agents.question.pipeline.get_llm_config",
        lambda: LLMConfig(model="test-model", api_key="synthetic-key"),
    )
    instance = QuestionPipeline(language="en")
    monkeypatch.setattr(instance, "_tool_list_text", lambda context: "")
    monkeypatch.setattr(instance, "_use_native_tools", lambda context: False)
    return instance


def script(monkeypatch, pipeline, responses):
    requests = []
    pending = list(responses)

    async def respond(**kwargs):
        requests.append({**kwargs, "attribution": current_call_attribution()})
        value = pending.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value

    monkeypatch.setattr(pipeline, "_run_labeled_step", respond)
    return requests


async def run_pipeline(monkeypatch, pipeline, original, *, images=None):
    monkeypatch.setattr(
        "deeptutor.agents.question.pipeline.run_agentic_loop",
        AsyncMock(return_value=NS(final_text=json.dumps(original))),
    )
    template = QuizTemplate("q1", "product rule", original["question_type"], "medium")
    return await pipeline._run_inner(
        context=UnifiedContext(user_message="Quiz me"),
        user_message="Quiz me",
        num_questions=1,
        difficulty="medium",
        allowed_types=[],
        per_type_counts={},
        conversation_context="GENERATOR SCRATCHPAD MUST NOT ENTER REVIEW",
        attachments=[],
        image_attachments=images or [],
        quiz_history=[],
        templates_override=[template],
        stream=StreamBus(),
        client=object(),
    )


@pytest.mark.asyncio
async def test_correct_candidate_is_reviewed_once_before_card_without_repair(monkeypatch, pipeline):
    requests = script(monkeypatch, pipeline, [step(verdict())])
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    await run_pipeline(monkeypatch, pipeline, GOOD)
    assert len(requests) == 1 and emit.await_count == 1
    assert requests[0]["attribution"]["task_kind"] == "quiz_content_review"
    assert "GENERATOR SCRATCHPAD" not in json.dumps(requests[0]["messages"])
    submitted = json.loads(requests[0]["messages"][1]["content"])
    assert submitted["candidate"]["correct_answer"] == "true"
    assert submitted["candidate"]["explanation"] == GOOD["explanation"]
    audit = emit.call_args.kwargs["qa_pair"].metadata["content_review"]
    assert audit["reviewer_kind"] == "model_separate_request" and not audit["human_reviewed"]
    assert not audit["repair_used"]
    assert audit["reviews"][0]["source_scope"] == "no_verified_material"


@pytest.mark.asyncio
async def test_real_explanation_contradiction_repaired_then_independently_rechecked(
    monkeypatch, pipeline
):
    requests = script(
        monkeypatch, pipeline, [step(verdict("explanation")), step(GOOD), step(verdict())]
    )
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    await run_pipeline(monkeypatch, pipeline, CONTRADICTORY)
    assert len(requests) == 3 and emit.await_count == 1
    assert [call["attribution"]["task_kind"] for call in requests] == [
        "quiz_content_review",
        "quiz_content_repair",
        "quiz_content_review",
    ]
    first = json.loads(requests[0]["messages"][1]["content"])["candidate"]
    last = json.loads(requests[2]["messages"][1]["content"])["candidate"]
    assert first["explanation"] == CONTRADICTORY["explanation"]
    assert last["explanation"] == GOOD["explanation"]
    pair = emit.call_args.kwargs["qa_pair"]
    assert pair.explanation == GOOD["explanation"]
    reviews = pair.metadata["content_review"]["reviews"]
    assert [item["verdict"] for item in reviews] == ["FAIL", "PASS"]
    assert reviews[0]["question_sha256"] != reviews[1]["question_sha256"]


@pytest.mark.asyncio
async def test_real_false_numeric_premise_is_repaired_before_independent_review(
    monkeypatch, pipeline
):
    requests = script(monkeypatch, pipeline, [step(CORRECTED_PREMISE), step(verdict())])
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    await run_pipeline(monkeypatch, pipeline, FALSE_PREMISE)
    assert len(requests) == 2
    submitted = json.loads(requests[1]["messages"][1]["content"])["candidate"]
    assert submitted["question"] == CORRECTED_PREMISE["question"]
    assert emit.call_args.kwargs["qa_pair"].correct_answer == CORRECTED_PREMISE["correct_answer"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "initial, responses",
    [
        (
            CONTRADICTORY,
            [step(verdict("explanation")), step(CONTRADICTORY), step(verdict("explanation"))],
        ),
        (FALSE_PREMISE, [step(CORRECTED_PREMISE), step(verdict("explanation"))]),
        (GOOD, [step(verdict("answer")), step({})]),
    ],
)
async def test_failed_repair_or_exhausted_shared_budget_never_emits_card(
    monkeypatch, pipeline, initial, responses
):
    requests = script(monkeypatch, pipeline, responses)
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    with pytest.raises(ValueError, match="independent content review"):
        await run_pipeline(monkeypatch, pipeline, initial)
    assert len(requests) == len(responses)
    emit.assert_not_awaited()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda x: x.update(verdict=True),
        lambda x: x.update(operation_id="forged"),
        lambda x: x.update(issues=[]),
        lambda x: x["checks"].pop("premise"),
        lambda x: x["checks"].update(other="PASS"),
        lambda x: x["checks"].update(answer="NOT_APPLICABLE"),
        lambda x: x["checks"].update(source="PASS"),
        lambda x: x["issues"][0].update(dimension=[]),
        lambda x: x["issues"][0].update(reason=" "),
        lambda x: x["issues"][0].update(reason="x" * 1601),
        lambda x: x["issues"][0].update(code="execute_me"),
    ],
)
def test_malicious_or_inconsistent_review_contract_is_rejected(mutate):
    value = verdict("explanation")
    mutate(value)
    with pytest.raises(ValueError):
        QuestionPipeline._parse_content_review(
            json.dumps(value), has_options=False, has_source=False
        )


@pytest.mark.parametrize(
    "raw",
    [
        "null",
        "[]",
        "{}",
        "NaN",
        "{" * 24001,
        '{"verdict":"FAIL","verdict":"PASS","checks":{},"issues":[]}',
        '```json\n{"verdict":"PASS"}\n```',
    ],
)
def test_review_json_is_strict_bounded_and_rejects_duplicates(raw):
    with pytest.raises(ValueError):
        QuestionPipeline._parse_content_review(raw, has_options=False, has_source=False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        RuntimeError("synthetic unavailable"),
        LabeledStepResult(label="FINISH", text='{"verdict":"PASS"}'),
        step(verdict(), finish_reason="length"),
        step(verdict(), finish_reason="content_filter"),
        step(verdict(), stream_idle_timeout=True),
        step(verdict(), tool_calls=[{"name": "side_effect"}]),
    ],
)
async def test_bad_structure_provider_failure_or_truncation_never_publishes(
    monkeypatch, pipeline, response
):
    requests = script(monkeypatch, pipeline, [response])
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    with pytest.raises((ValueError, RuntimeError)):
        await run_pipeline(monkeypatch, pipeline, GOOD)
    assert len(requests) == 1
    emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_reasoning_only_review_retries_once_with_lower_effort(monkeypatch, pipeline):
    empty = LabeledStepResult(label="UNKNOWN", text="", reasoning_only=True)
    requests = script(monkeypatch, pipeline, [empty, step(verdict())])
    await run_pipeline(monkeypatch, pipeline, GOOD)
    assert len(requests) == 2 and requests[1]["reasoning_effort"] == RETRY_REASONING_EFFORT


@pytest.mark.asyncio
async def test_second_reasoning_only_review_stops_without_repair(monkeypatch, pipeline):
    empty = LabeledStepResult(label="UNKNOWN", text="", reasoning_only=True)
    requests = script(monkeypatch, pipeline, [empty, empty])
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    with pytest.raises(ValueError, match="Incomplete"):
        await run_pipeline(monkeypatch, pipeline, GOOD)
    assert len(requests) == 2
    emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancelled_review_restores_outer_attribution_and_does_not_publish(
    monkeypatch, pipeline
):
    script(monkeypatch, pipeline, [asyncio.CancelledError()])
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    with call_attribution_scope(operation_id="actual-turn", task_kind="deep_question"):
        before = current_call_attribution()
        with pytest.raises(asyncio.CancelledError):
            await run_pipeline(monkeypatch, pipeline, GOOD)
        assert current_call_attribution() == before
    emit.assert_not_awaited()


def install_source(monkeypatch, *, revision=1, text="Original product rule page."):
    store = NS(
        manifest=lambda material_id: NS(revision=revision, unit_count=200),
        read_units=lambda material_id, locators, max_chars: (
            [(locators[0], text[:max_chars])],
            len(text) > max_chars,
        ),
    )
    check = AsyncMock()  # replaced by a sync recorder below
    checked = []
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assert_learning_material", checked.append
    )
    monkeypatch.setattr("deeptutor.reading.ReadingStore", lambda: store)
    return store, checked


@pytest.mark.asyncio
async def test_verified_source_is_read_from_store_not_client_exploration(monkeypatch, pipeline):
    _, checked = install_source(monkeypatch)
    requests = script(monkeypatch, pipeline, [step(verdict(source=True))])
    with call_attribution_scope(operation_id="actual-turn", source_reference=REFERENCE):
        await run_pipeline(monkeypatch, pipeline, GOOD)
    assert checked == ["material-1", "material-1"]
    source = json.loads(requests[0]["messages"][1]["content"])["source"]
    assert source["text"] == "Original product rule page."
    assert source["source_reference"] == REFERENCE and not source["truncated"]


@pytest.mark.asyncio
@pytest.mark.parametrize("revision,text", [(2, "Original page"), (1, "")])
async def test_bound_source_revision_mismatch_or_empty_text_stops_before_review(
    monkeypatch, pipeline, revision, text
):
    install_source(monkeypatch, revision=revision, text=text)
    requests = script(monkeypatch, pipeline, [])
    with call_attribution_scope(source_reference=REFERENCE):
        with pytest.raises(ValueError):
            await run_pipeline(monkeypatch, pipeline, GOOD)
    assert requests == []


@pytest.mark.asyncio
async def test_source_permission_denial_does_not_inherit_or_guess(monkeypatch, pipeline):
    def deny(_):
        raise PermissionError("not authorized")

    monkeypatch.setattr("deeptutor.multi_user.learning_access.assert_learning_material", deny)
    requests = script(monkeypatch, pipeline, [])
    with call_attribution_scope(source_reference=REFERENCE):
        with pytest.raises(PermissionError):
            await run_pipeline(monkeypatch, pipeline, GOOD)
    assert requests == []


@pytest.mark.asyncio
async def test_source_change_during_review_cannot_publish(monkeypatch, pipeline):
    store, _ = install_source(monkeypatch)

    async def change(**kwargs):
        store.manifest = lambda _: NS(revision=2, unit_count=200)
        return step(verdict(source=True))

    monkeypatch.setattr(pipeline, "_run_labeled_step", change)
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    with call_attribution_scope(source_reference=REFERENCE):
        with pytest.raises(ValueError, match="changed"):
            await run_pipeline(monkeypatch, pipeline, GOOD)
    emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_all_choice_options_enter_review_and_multiple_correct_options_block(
    monkeypatch, pipeline
):
    choice = {
        **GOOD,
        "question_type": "choice",
        "correct_answer": "A",
        "options": {"A": "2*x", "B": "x+x", "C": "x", "D": "0"},
    }
    requests = script(
        monkeypatch,
        pipeline,
        [
            step(verdict("options", options=True)),
            step(choice),
            step(verdict("options", options=True)),
        ],
    )
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    with pytest.raises(ValueError):
        await run_pipeline(monkeypatch, pipeline, choice)
    assert (
        json.loads(requests[0]["messages"][1]["content"])["candidate"]["options"]
        == choice["options"]
    )
    emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_unreadable_image_cannot_be_silently_dropped(monkeypatch, pipeline):
    requests = script(monkeypatch, pipeline, [])
    with pytest.raises(ValueError, match="all supplied images"):
        await run_pipeline(monkeypatch, pipeline, GOOD, images=[Attachment(type="image")])
    assert requests == []


@pytest.mark.asyncio
async def test_review_retains_images_and_declares_its_scope(monkeypatch, pipeline):
    requests = script(monkeypatch, pipeline, [step(verdict(source=True))])
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    await run_pipeline(
        monkeypatch,
        pipeline,
        GOOD,
        images=[Attachment(type="image", base64="c3ludGhldGlj", mime_type="image/png")],
    )
    assert any(part.get("type") == "image_url" for part in requests[0]["messages"][1]["content"])
    audit = emit.call_args.kwargs["qa_pair"].metadata["content_review"]["reviews"][0]
    assert audit["source_scope"] == "provided_images" and audit["source_reference"] is None


class FakeStream:
    def __init__(self, text):
        self.pending = [
            NS(
                model="provider-version",
                usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
                choices=[
                    NS(index=0, finish_reason="stop", delta=NS(content=text, tool_calls=None))
                ],
            )
        ]

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.pending:
            raise StopAsyncIteration
        return self.pending.pop(0)

    async def close(self):
        pass


@pytest.mark.asyncio
async def test_real_labeled_step_review_record_links_actual_provider_call_and_ledger(
    monkeypatch, pipeline, tmp_path
):
    ledger = tmp_path / "usage.sqlite3"
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: ledger)
    install_source(monkeypatch)

    async def create(**kwargs):
        return FakeStream("``FINISH``\n" + json.dumps(verdict(source=True)))

    client = metrics.instrument_client(NS(chat=NS(completions=NS(create=create))), provider="fake")
    collector = metrics.TurnUsage(
        session_id="session-1", turn_id="actual-turn", source="deep_question"
    )
    token = metrics.current_usage.set(collector)
    try:
        with call_attribution_scope(
            operation_id="actual-turn",
            task_kind="deep_question",
            source_reference=REFERENCE,
            prompt_version="bundle-sha256:test",
        ):
            before = current_call_attribution()
            record = await pipeline._review_quiz_payload(
                template=QuizTemplate("q1", "product rule", "concept", "medium"),
                payload=GOOD,
                image_attachments=[],
                stream=StreamBus(),
                client=client,
                review_number=1,
            )
            assert current_call_attribution() == before
    finally:
        metrics.current_usage.reset(token)
    assert len(collector.calls) == 1
    call = collector.calls[0]
    assert record["provider_call_ids"] == [call["call_id"]]
    assert call["status"] == "completed" and call["reported_model"] == "provider-version"
    assert call["requested_model"] == "test-model" and call["total_tokens"] == 15
    for key in ("operation_id", "task_kind", "prompt_version", "source_reference"):
        assert record[key] == call[key]
    assert record["operation_id"] == "actual-turn" and record["task_kind"] == "quiz_content_review"
    with sqlite3.connect(ledger) as db:
        rows = db.execute("SELECT turn_id, usage_json FROM llm_calls").fetchall()
    assert len(rows) == 1 and rows[0][0] == "actual-turn"
    assert json.loads(rows[0][1]) == call
    assert "Original product" not in rows[0][1]


@pytest.mark.parametrize("language", ["en", "zh"])
def test_review_prompt_requires_separate_solution_and_all_dimensions(pipeline, language):
    other = QuestionPipeline(language=language)
    prompt = other._t("content_review.system")
    assert all(name in prompt for name in ("premise", "answer", "explanation", "options", "source"))
    assert "NOT_APPLICABLE" in prompt and "FINISH" in prompt
    assert (
        ("not an answer oracle" in prompt) if language == "en" else ("不能当作标准答案" in prompt)
    )


@pytest.mark.asyncio
async def test_shared_review_repair_reasoning_retry_budget_is_finite(monkeypatch, pipeline):
    empty = LabeledStepResult(label="UNKNOWN", text="", reasoning_only=True)
    requests = script(
        monkeypatch,
        pipeline,
        [empty, step(verdict("explanation")), empty, step(GOOD), empty, step(verdict())],
    )
    await run_pipeline(monkeypatch, pipeline, CONTRADICTORY)
    assert len(requests) == 6
    assert all(requests[index]["reasoning_effort"] == RETRY_REASONING_EFFORT for index in (1, 3, 5))


@pytest.mark.asyncio
async def test_text_fallback_is_blocked_before_a_second_provider_attempt(
    monkeypatch, pipeline, tmp_path
):
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: tmp_path / "usage.sqlite3")
    monkeypatch.setattr(
        "deeptutor.runtime.agentic.labeled_step.should_degrade_to_text", lambda *_: True
    )
    attempted = []

    async def create(**kwargs):
        attempted.append(kwargs)
        raise RuntimeError("model does not support image input")

    client = metrics.instrument_client(NS(chat=NS(completions=NS(create=create))), provider="fake")
    collector = metrics.TurnUsage(
        session_id="session-1", turn_id="actual-turn", source="deep_question"
    )
    token = metrics.current_usage.set(collector)
    try:
        with call_attribution_scope(operation_id="actual-turn", task_kind="deep_question"):
            before = current_call_attribution()
            with pytest.raises(ValueError, match="text-only"):
                await pipeline._review_quiz_payload(
                    template=QuizTemplate("q1", "product rule", "concept", "medium"),
                    payload=GOOD,
                    image_attachments=[
                        Attachment(type="image", base64="c3ludGhldGlj", mime_type="image/png")
                    ],
                    stream=StreamBus(),
                    client=client,
                    review_number=1,
                )
            assert current_call_attribution() == before
    finally:
        metrics.current_usage.reset(token)
    assert len(attempted) == len(collector.calls) == 1
    assert collector.calls[0]["status"] == "failed"
    assert collector.calls[0]["task_kind"] == "quiz_content_review"


@pytest.mark.asyncio
async def test_stream_options_compatibility_retry_keeps_both_call_ids(
    monkeypatch, pipeline, tmp_path
):
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: tmp_path / "usage.sqlite3")
    attempted = []

    async def create(**kwargs):
        attempted.append(kwargs)
        if "stream_options" in kwargs:
            raise RuntimeError("stream_options is not supported")
        return FakeStream("``FINISH``\n" + json.dumps(verdict()))

    client = metrics.instrument_client(NS(chat=NS(completions=NS(create=create))), provider="fake")
    collector = metrics.TurnUsage(
        session_id="session-1", turn_id="actual-turn", source="deep_question"
    )
    token = metrics.current_usage.set(collector)
    try:
        with call_attribution_scope(operation_id="actual-turn", task_kind="deep_question"):
            record = await pipeline._review_quiz_payload(
                template=QuizTemplate("q1", "product rule", "concept", "medium"),
                payload=GOOD,
                image_attachments=[],
                stream=StreamBus(),
                client=client,
                review_number=1,
            )
    finally:
        metrics.current_usage.reset(token)
    assert len(attempted) == len(collector.calls) == 2
    assert [call["status"] for call in collector.calls] == ["failed", "completed"]
    assert record["provider_call_ids"] == [call["call_id"] for call in collector.calls]


@pytest.mark.asyncio
async def test_review_cancel_records_interrupted_provider_call(monkeypatch, pipeline, tmp_path):
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: tmp_path / "usage.sqlite3")

    async def create(**kwargs):
        raise asyncio.CancelledError()

    client = metrics.instrument_client(NS(chat=NS(completions=NS(create=create))), provider="fake")
    collector = metrics.TurnUsage(
        session_id="session-1", turn_id="actual-turn", source="deep_question"
    )
    token = metrics.current_usage.set(collector)
    try:
        with call_attribution_scope(operation_id="actual-turn", task_kind="deep_question"):
            before = current_call_attribution()
            with pytest.raises(asyncio.CancelledError):
                await pipeline._review_quiz_payload(
                    template=QuizTemplate("q1", "product rule", "concept", "medium"),
                    payload=GOOD,
                    image_attachments=[],
                    stream=StreamBus(),
                    client=client,
                    review_number=1,
                )
            assert current_call_attribution() == before
    finally:
        metrics.current_usage.reset(token)
    assert len(collector.calls) == 1 and collector.calls[0]["status"] == "interrupted"
    assert collector.calls[0]["operation_id"] == "actual-turn"
    assert collector.calls[0]["task_kind"] == "quiz_content_review"


@pytest.mark.asyncio
async def test_source_budget_truncation_is_explicit_in_request_and_audit(monkeypatch, pipeline):
    install_source(monkeypatch, text="x" * 24001)
    requests = script(monkeypatch, pipeline, [step(verdict(source=True))])
    emit = AsyncMock()
    monkeypatch.setattr(pipeline, "_emit_quiz_question", emit)
    with call_attribution_scope(source_reference=REFERENCE):
        await run_pipeline(monkeypatch, pipeline, GOOD)
    source = json.loads(requests[0]["messages"][1]["content"])["source"]
    assert source["truncated"] is True and len(source["text"]) == 24000
    assert (
        emit.call_args.kwargs["qa_pair"].metadata["content_review"]["reviews"][0][
            "source_truncated"
        ]
        is True
    )


@pytest.mark.asyncio
async def test_emitted_card_contains_server_review_record(monkeypatch, pipeline):
    script(monkeypatch, pipeline, [step(verdict())])
    captured = []
    original = pipeline._emit_quiz_question

    async def capture(**kwargs):
        await original(**kwargs)
        captured.extend(kwargs["stream"]._history)

    monkeypatch.setattr(pipeline, "_emit_quiz_question", capture)
    await run_pipeline(monkeypatch, pipeline, GOOD)
    card = next(
        event for event in captured if event.metadata.get("call_kind") == "quiz_question_emitted"
    )
    assert card.metadata["content_review"]["reviews"][0]["verdict"] == "PASS"
    assert card.metadata["content_review"]["human_reviewed"] is False
    assert card.metadata["content_review"]["status"] == "PASS"
    assert card.metadata["content_review"]["reviews"][-1]["question_sha256"] == (
        pipeline._content_review_question_sha256(card.metadata["qa_pair"])
    )
