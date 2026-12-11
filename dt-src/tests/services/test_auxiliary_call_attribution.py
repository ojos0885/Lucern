"""Real operation/ledger integration for automatic suggestions and requested hints."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import json
from types import SimpleNamespace as NS

import pytest

from deeptutor.services import chat_hints, mastery_hints, reading_hints
from deeptutor.services.llm import metrics, usage_ledger
from deeptutor.services.llm.attribution import (
    call_attribution_scope,
    current_call_attribution,
    sanitize_source_reference,
)
from deeptutor.services.practice import hints as practice


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    from deeptutor.services import llm
    from deeptutor.services.model_selection import tasks
    from deeptutor.services.settings import interface_settings
    from deeptutor.services.workspace import context

    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: tmp_path / "usage.sqlite3")
    monkeypatch.setattr(context, "current_workspace_id", lambda: "workspace-real")
    monkeypatch.setattr(llm, "get_llm_config", lambda: NS(model="configured-active"))
    monkeypatch.setattr(tasks, "get_model_catalog_service", lambda: NS(load=lambda: {
        "services": {"task": {"mode": "inherit"}},
    }))
    monkeypatch.setattr(interface_settings, "get_response_language", lambda **_: "zh")
    for module in (reading_hints, chat_hints, mastery_hints):
        module._cache.clear()
        module._inflight.clear()
    assert metrics.current_usage.get() is None and metrics.current_operation.get() is None


def records():
    return usage_ledger.usage_records(0, 9999999999)


def measured_provider(monkeypatch, outputs, *, error=None):
    """Replace only network/completion; use the real measurement and SQLite ledger."""
    from deeptutor.services import llm
    operations, arguments = [], []

    async def complete(*args, **kwargs):
        operations.append(metrics.current_operation.get())
        arguments.append(kwargs)
        with call_attribution_scope(
            profile_id="actual-profile", model_id="actual-model", service_name="llm",
            requested_model="configured-active", selection_origin="active_default",
        ):
            async def provider(**_):
                await asyncio.sleep(0)
                if error:
                    raise error("private exception text")
                return NS(content=next(outputs), model="provider-revision", finish_reason="stop",
                          usage={"prompt_tokens": 7, "completion_tokens": 3})

            response = await metrics.measure_provider_call(provider, provider="test-provider", model="configured-active")
        return response.content

    monkeypatch.setattr(llm, "complete", complete)
    return operations, arguments


def reading_material():
    return reading_hints._Material(
        material_id="real-material", title="概率统计", render_mode="pdf", locator=1,
        unit_text="归一化积分为1。", selection="", transcript=[], transcript_length=2,
    )


async def collect_reading(*_):
    return reading_material()


def assert_call(record, kind, session, version):
    call = record["summaries"][0]["call_details"][0]
    assert record["session_id"] == session and record["turn_id"] == ""
    assert record["activity_id"] == call["operation_id"] and call["operation_id"]
    assert call["task_kind"] == kind and call["prompt_version"] == version
    assert call["requested_model"] == "configured-active"
    assert call["reported_model"] == "provider-revision"
    assert call["profile_id"] == "actual-profile" and call["model_id"] == "actual-model"
    assert call["source_reference"]["workspace_id"] == "workspace-real"
    assert call["total_tokens"] == 10
    return call


@pytest.mark.asyncio
async def test_reading_cache_has_one_billed_operation_and_separates_sessions(monkeypatch):
    monkeypatch.setattr(reading_hints, "_collect", collect_reading)
    operations, _ = measured_provider(monkeypatch, iter(["我该怎样确定积分区域？", "我该如何选择积分次序？"]))
    a, b = await asyncio.gather(
        reading_hints.get_ask_hint("reading-collection", "session-a", 1),
        reading_hints.get_ask_hint("reading-collection", "session-a", 1),
    )
    cached = await reading_hints.get_ask_hint("reading-collection", "session-a", 1)
    other = await reading_hints.get_ask_hint("reading-collection", "session-b", 1)
    assert a == b == cached and a["hint"] != other["hint"]
    rows = records()
    assert len(rows) == len(operations) == 2
    assert rows[0]["operation_id"] != rows[1]["operation_id"]
    for row, sid in zip(rows, ["session-a", "session-b"], strict=True):
        call = assert_call(row, "reading_ask_hint", sid, reading_hints.PROMPT_VERSION)
        assert call["source_reference"] == {"workspace_id": "workspace-real", "material_id": "real-material", "locator": 1}
    assert all(op.receipt()["complete"] and op.receipt()["total_calls"] == 1 for op in operations)
    assert metrics.current_operation.get() is None and current_call_attribution() == {}


@pytest.mark.asyncio
async def test_selected_reading_questions_bypass_cache_but_never_store_selection(monkeypatch):
    async def collect(*_):
        return replace(reading_material(), selection="PRIVATE SELECTED MATERIAL")
    monkeypatch.setattr(reading_hints, "_collect", collect)
    measured_provider(monkeypatch, iter(["我该怎样确定积分区域？"] * 2))
    await reading_hints.get_ask_hint("reading-collection", "session-a", 1, "PRIVATE SELECTED MATERIAL")
    await reading_hints.get_ask_hint("reading-collection", "session-a", 1, "PRIVATE SELECTED MATERIAL")
    assert len(records()) == 2 and not reading_hints._cache
    assert "PRIVATE" not in json.dumps(records())


@pytest.mark.asyncio
async def test_chat_hint_cache_retains_real_session_and_no_synthetic_turn(monkeypatch):
    monkeypatch.setattr("deeptutor.services.settings.starter_settings.ask_hint_enabled", lambda: True)

    async def collect(*_):
        return chat_hints._Material(transcript=[("user", "怎么积分？"), ("assistant", "先确定区域。")], transcript_length=2)
    monkeypatch.setattr(chat_hints, "_collect", collect)
    measured_provider(monkeypatch, iter(["再给我一个换序的例子"]))
    first = await chat_hints.get_ask_hint("chat-session")
    assert first == await chat_hints.get_ask_hint("chat-session") and first["hint"]
    assert len(records()) == 1
    assert_call(records()[0], "chat_ask_hint", "chat-session", chat_hints.PROMPT_VERSION)


@pytest.mark.asyncio
async def test_mastery_hint_has_path_and_actual_session(monkeypatch):
    async def collect(*_):
        return mastery_hints._Material(path_name="概率", goal="积分", module_name="密度", waypoint="归一化",
            waypoint_type="concept", status="learning", transcript=[], anchor="kp-real:2")
    monkeypatch.setattr(mastery_hints, "_collect", collect)
    measured_provider(monkeypatch, iter(["我该怎样确定积分区域？"]))
    first = await mastery_hints.get_ask_hint("path-real", "mastery-session")
    assert first == await mastery_hints.get_ask_hint("path-real", "mastery-session") and first["hint"]
    call = assert_call(records()[0], "mastery_ask_hint", "mastery-session", mastery_hints.PROMPT_VERSION)
    assert call["source_reference"]["mastery_path_id"] == "path-real"
    assert call["source_reference"]["knowledge_point_id"] == "kp-real"


@pytest.mark.asyncio
async def test_practice_leak_retry_is_one_operation_with_distinct_billed_attempts(monkeypatch):
    operations, arguments = measured_provider(monkeypatch, iter(["答案是A。", "先用总概率为一来确定常数。 "]))
    entry = {"id": 23, "session_id": "question-session", "question": "如何确定概率密度的常数？", "correct_answer": "A"}
    content, model = await practice.generate_hint(entry, 1)
    assert content == "先用总概率为一来确定常数。" and model == "configured-active"
    rows = records()
    assert len(rows) == 2 and operations[0] is operations[1]
    assert rows[0]["operation_id"] == rows[1]["operation_id"]
    assert operations[0].receipt()["usage"]["total_tokens"] == 20
    for row in rows:
        call = assert_call(row, "practice_hint", "question-session", practice.PROMPT_VERSION)
        assert call["source_reference"] == {"workspace_id": "workspace-real", "entry_id": 23, "hint_level": 1}
    # Current practice policy disables transport retries; the explicit leak
    # repair remains a second distinct, billed attempt in the same operation.
    assert all(arg["max_retries"] == 0 for arg in arguments)
    assert all(row["summaries"][0]["call_details"][0]["selection_origin"] == "active_default" for row in rows)


@pytest.mark.asyncio
@pytest.mark.parametrize("error,status,call_status", [
    (RuntimeError, "failed", "failed"),
    (asyncio.TimeoutError, "failed", "failed"),
    (asyncio.CancelledError, "cancelled", "interrupted"),
])
@pytest.mark.parametrize("kind", ["practice", "reading", "chat", "mastery"])
async def test_failure_records_attempt_and_restores_outer_scope(monkeypatch, error, status, call_status, kind):
    operations, _ = measured_provider(monkeypatch, iter([]), error=error)
    monkeypatch.setattr(reading_hints, "_collect", collect_reading)
    with call_attribution_scope(operation_id="outer-operation", task_kind="outer-kind"):
        if kind == "practice":
            action = practice.generate_hint({"id": 23, "question": "归一化", "session_id": "s"}, 1)
        elif kind == "reading":
            action = reading_hints._generate(reading_material(), "s")
        elif kind == "chat":
            action = chat_hints._generate(
                "s",
                chat_hints._Material(
                    transcript=[("user", "归一化"), ("assistant", "将总概率归一化为 1")],
                    transcript_length=2,
                ),
                "zh",
            )
        else:
            async def collect(*_):
                return mastery_hints._Material("概率", "积分", "密度", "归一化", "concept", "learning", [], "kp:1")
            monkeypatch.setattr(mastery_hints, "_collect", collect)
            action = mastery_hints._generate("path", "s", "kp:1")
        if error is asyncio.CancelledError:
            with pytest.raises(asyncio.CancelledError):
                await action
        elif kind == "practice":
            with pytest.raises(practice.HintGenerationError):
                await action
        else:
            assert not (await action).hint
        assert current_call_attribution() == {"operation_id": "outer-operation", "task_kind": "outer-kind"}
    assert metrics.current_operation.get() is None and metrics.current_usage.get() is None
    assert len(records()) == 1 and operations[0].receipt()["status"] == status
    assert records()[0]["summaries"][0]["call_details"][0]["status"] == call_status
    assert "private exception text" not in json.dumps(records())


@pytest.mark.parametrize("invalid", [True, False, 0, -1, 2**63, "23", 1.2, None])
def test_hint_reference_is_bounded_and_never_free_text(invalid):
    assert sanitize_source_reference({"entry_id": invalid, "hint_level": invalid,
        "workspace_id": "https://private.example", "mastery_path_id": "PRIVATE TITLE",
        "knowledge_point_id": "sk-secret", "selection": "PRIVATE TEXT", "api_key": "sk-secret"}) is None


def test_valid_hint_references_are_preserved():
    value = {"entry_id": 23, "hint_level": 2, "workspace_id": "ws-1", "mastery_path_id": "path-1", "knowledge_point_id": "kp-1"}
    assert sanitize_source_reference(value) == value
