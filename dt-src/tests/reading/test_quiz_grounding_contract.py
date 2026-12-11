"""Conservative source quotes and a shared, attributable two-call repair budget."""

from __future__ import annotations

import asyncio
import json
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import reading_extensions
from deeptutor.reading import ReadingStore, quiz
from deeptutor.reading._grounding import evidence_key
from deeptutor.reading.extensions import ReadingContext, ReadingExtensionRegistry
from deeptutor.services.llm import metrics, usage_ledger
from deeptutor.services.llm.attribution import current_call_attribution
from deeptutor.services.llm.provider_core.base import LLMResponse
from deeptutor.services.path_service import PathService

TEXT = "The product rule is used to differentiate the given functions."
QUOTE = "The product rule is used to differentiate"


def context(text=TEXT, locale="en"):
    return ReadingContext(
        material_id="synthetic-material", locator=1, locale=locale, visible_text=text
    )


def payload(evidence=QUOTE):
    return {
        "questions": [
            {
                "prompt": "Which rule does the supplied passage explicitly describe?",
                "choices": ["Product rule", "Chain rule", "Quotient rule", "Sum rule"],
                "correct_choice_index": 0,
                "evidence": evidence,
            }
            for _ in range(3)
        ]
    }


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  Value\n\t-12  ", "Value -12"),
        ("Value\n1234\n5678", "Value 1234 5678"),
        ("X and x", "X and x"),
        ("source-grounded", "source-grounded"),
        ("DeepTu-\n4\ntor", "DeepTu- 4 tor"),
        ("α − β", "α − β"),
        ("中文\n 原文", "中文 原文"),
        (" \t\n ", ""),
    ],
)
def test_quote_normalization_preserves_meaning_bearing_characters(raw, expected):
    assert evidence_key(raw) == expected


@pytest.mark.parametrize(
    "source, evidence",
    [
        ("The required value is -12 in this example.", "The required value is 12 in this example."),
        ("The result is -12345678.", "12345678"),
        ("The result is − 12345678.", "12345678"),
        ("-sin(x) + 1", "sin(x) + 1"),
        ("The result is 0.12345678.", "12345678"),
        ("prefix_identifier_name", "identifier_name"),
        ("identifier_name_suffix", "identifier_name"),
        ("The source-grounded approach is required.", "grounded approach"),
        ("A source-grounded method is required.", "A source"),
        ("The value is X squared.", "The value is x squared."),
        ("The derivative uses the product rule.", "1234\n5678"),
    ],
)
def test_truncated_or_changed_quotes_are_rejected(source, evidence):
    with pytest.raises(ValueError, match="evidence must come"):
        quiz._quiz(payload(evidence), context(source))


@pytest.mark.parametrize(
    "source, evidence",
    [
        (TEXT, QUOTE),
        ("The\nproduct\trule is used to differentiate the functions.", QUOTE),
        ("The result is -12345678.", "The result is -12345678."),
        ("-sin(x) + 1", "-sin(x) + 1"),
        ("先用乘积法则计算这两个函数的导数，然后核对。", "乘积法则计算这两个函数的导数"),
        ("这是一条完整的中文原文句子。", "这是一条完整的中文原文句子。"),
        ("The source-grounded approach is required.", "source-grounded approach"),
        ("value=-12345678; the independent positive value is 12345678.", "12345678"),
    ],
)
def test_verbatim_phrases_chinese_and_complete_formulas_are_accepted(source, evidence):
    assert len(quiz._quiz(payload(evidence), context(source)).questions) == 3


def test_empty_normalized_evidence_is_never_contained(monkeypatch):
    original = quiz.evidence_key
    monkeypatch.setattr(
        quiz, "evidence_key", lambda value: "" if value == QUOTE else original(value)
    )
    with pytest.raises(ValueError, match="evidence must come"):
        quiz._quiz(payload(), context())


@pytest.mark.asyncio
@pytest.mark.parametrize("locale", ["en", "zh"])
@pytest.mark.parametrize("first_kind", ["invalid_json", "invalid_shape", "ungrounded"])
async def test_all_validation_failures_share_one_fixed_repair_request(
    monkeypatch, locale, first_kind
):
    bad = {
        "invalid_json": "not valid JSON",
        "invalid_shape": json.dumps({"questions": [{"prompt": "broken"}]}),
        "ungrounded": json.dumps(payload("SYNTHETIC_REJECTED_QUOTE_NOT_TO_BE_ECHOED")),
    }[first_kind]
    calls = []

    async def complete(**kwargs):
        calls.append(kwargs)
        return bad if len(calls) == 1 else json.dumps(payload())

    monkeypatch.setattr(quiz, "complete", complete)
    result = await quiz.ReadingQuizExtension().run_action("start", context(locale=locale))
    assert len(result.payload["questions"]) == 3
    assert len(calls) == 2
    assert all(row["max_retries"] == 0 for row in calls)
    first = json.loads(calls[0]["prompt"])
    repaired = json.loads(calls[1]["prompt"])
    instruction = repaired.pop("repair_instruction")
    assert ("逐字" if locale == "zh" else "verbatim") in instruction
    assert first == repaired
    assert "SYNTHETIC_REJECTED_QUOTE_NOT_TO_BE_ECHOED" not in calls[1]["prompt"]
    assert calls[0]["system_prompt"] == calls[1]["system_prompt"]


@pytest.mark.asyncio
async def test_valid_quiz_is_not_repaired(monkeypatch):
    calls = []

    async def complete(**kwargs):
        calls.append(kwargs)
        return json.dumps(payload())

    monkeypatch.setattr(quiz, "complete", complete)
    assert (await quiz.ReadingQuizExtension().run_action("start", context())).type == "quiz"
    assert len(calls) == 1
    assert "repair_instruction" not in json.loads(calls[0]["prompt"])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "second",
    [
        "not JSON",
        '{"questions":[{}]}',
        json.dumps(payload("Unrelated content which does not occur in the source.")),
    ],
)
async def test_mixed_failure_kinds_never_expand_to_four_calls(monkeypatch, second):
    calls = []

    async def complete(**kwargs):
        calls.append(kwargs)
        assert len(calls) <= 2, "JSON and grounding must share one repair budget"
        return (
            json.dumps(payload("Unrelated content which does not occur in the source."))
            if len(calls) == 1
            else second
        )

    monkeypatch.setattr(quiz, "complete", complete)
    with pytest.raises(ValueError):
        await quiz.ReadingQuizExtension().run_action("start", context())
    assert len(calls) == 2


@pytest.mark.parametrize("repair_succeeds", [True, False])
def test_http_repair_keeps_operation_source_version_and_all_calls(
    monkeypatch, tmp_path, repair_succeeds
):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    source = tmp_path / "source.txt"
    source.write_text(TEXT, encoding="utf-8")
    material = ReadingStore().ingest(source)
    ledger = tmp_path / "synthetic-usage.sqlite3"
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: ledger)
    registry = ReadingExtensionRegistry([quiz.ReadingQuizExtension()])
    monkeypatch.setattr(reading_extensions, "get_reading_extension_registry", lambda: registry)
    calls = []

    async def complete(**kwargs):
        calls.append(kwargs)
        result = (
            payload()
            if len(calls) == 2 and repair_succeeds
            else payload("A rejected invented phrase outside this source.")
        )
        response = LLMResponse(
            content=json.dumps(result),
            usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
            reported_model="synthetic-reported-model",
        )
        metrics.CallMeasurement(model="synthetic-request-model", provider="offline").finish(
            response
        )
        return response.content

    monkeypatch.setattr(quiz, "complete", complete)
    app = FastAPI()
    app.include_router(reading_extensions.router, prefix="/api/reading")
    try:
        with TestClient(app) as client:
            response = client.post(
                f"/api/reading/materials/{material.material_id}/extensions/quiz/actions/start",
                json={"locator": 1, "locale": "en"},
            )
        assert response.status_code == (200 if repair_succeeds else 503), response.text
        body = response.json()
        receipt = body["usage_receipt"] if repair_succeeds else body["detail"]["usage_receipt"]
        assert receipt["status"] == ("completed" if repair_succeeds else "failed")
        assert receipt["total_calls"] == 2 and receipt["complete"] is True
        assert receipt["prompt_version"] == "quiz:1.0.2"
        assert receipt["session_id"] is None
        assert receipt["source_reference"] == {
            "material_id": material.material_id,
            "locator": 1,
            "revision": material.revision,
        }
        assert all(
            row["operation_id"] == receipt["operation_id"]
            and row["task_kind"] == "reading_quiz"
            and row["prompt_version"] == "quiz:1.0.2"
            and row["source_reference"] == receipt["source_reference"]
            and row["status"] == "completed"
            for row in receipt["call_details"]
        )
        assert len({row["call_id"] for row in receipt["call_details"]}) == 2
        assert receipt["usage"]["total_tokens"] == 60
        with sqlite3.connect(ledger) as db:
            stored = [json.loads(row[0]) for row in db.execute("SELECT usage_json FROM llm_calls")]
        assert {row["call_id"] for row in stored} == {
            row["call_id"] for row in receipt["call_details"]
        }
        if not repair_succeeds:
            assert "payload" not in body and "questions" not in body
    finally:
        PathService.reset_instance()


@pytest.mark.asyncio
@pytest.mark.parametrize("cancelled", [False, True])
async def test_provider_error_or_cancel_is_not_retried_and_scope_is_cleaned(
    monkeypatch, tmp_path, cancelled
):
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: tmp_path / "usage.sqlite3")
    calls = []

    async def complete(**_kwargs):
        calls.append(1)
        metrics.CallMeasurement(model="synthetic", provider="offline").finish(
            status="interrupted" if cancelled else "failed"
        )
        if cancelled:
            raise asyncio.CancelledError()
        raise RuntimeError("synthetic provider error")

    monkeypatch.setattr(quiz, "complete", complete)
    prior = current_call_attribution()
    error = asyncio.CancelledError if cancelled else RuntimeError
    with pytest.raises(error):
        with metrics.operation_usage_scope(
            task_kind="reading_quiz", prompt_version="quiz:1.0.1"
        ) as operation:
            await quiz.ReadingQuizExtension().run_action("start", context())
    assert len(calls) == 1
    assert operation.receipt()["status"] == ("cancelled" if cancelled else "failed")
    assert current_call_attribution() == prior
    assert metrics.current_operation.get() is None
