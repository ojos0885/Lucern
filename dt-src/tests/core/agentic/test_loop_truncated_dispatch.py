"""Refuse truncated tool batches in run_agentic_loop and ContextExplorer (#2757)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from deeptutor.capabilities.explore_context import explorer as explorer_mod
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.agentic.labeled_step import LabeledStepResult
from deeptutor.runtime.agentic.loop import LabelProtocol, run_agentic_loop
from deeptutor.runtime.agentic.tool_dispatch import (
    TRUNCATED_TOOL_CALL_NOTICE,
    DispatchOutcome,
    refuse_truncated_tool_calls,
)
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.llm.exceptions import LLMProviderTransportError


@pytest.mark.asyncio
async def test_refuse_truncated_tool_calls_records_every_call_without_repairing() -> None:
    stream = StreamBus()
    calls = [
        {"id": "tc_1", "name": "read_source", "arguments": '{"source_id": "doc-1"'},
        {"id": "tc_2", "name": "read_source", "arguments": '{"source_id": "doc-2"}'},
    ]
    tool_messages = await refuse_truncated_tool_calls(
        tool_calls=calls,
        stream=stream,
        source="test",
        stage="work",
    )
    assert [m["tool_call_id"] for m in tool_messages] == ["tc_1", "tc_2"]
    assert all(m["role"] == "tool" for m in tool_messages)
    assert all(m["content"] == TRUNCATED_TOOL_CALL_NOTICE for m in tool_messages)


@pytest.mark.asyncio
@pytest.mark.parametrize("finish_reason", ["length", "max_tokens", "max_output_tokens"])
async def test_run_agentic_loop_refuses_truncated_tool_batch_and_retries(
    monkeypatch, finish_reason: str
) -> None:
    steps = iter(
        [
            LabeledStepResult(
                label="TOOL",
                text="",
                tool_calls=[
                    {
                        "id": "call_cut",
                        "name": "read_source",
                        "arguments": '{"source_id": "s1',
                    }
                ],
                finish_reason=finish_reason,
            ),
            LabeledStepResult(
                label="FINAL",
                text="Done safely.",
                tool_calls=[],
                finish_reason="stop",
            ),
        ]
    )

    async def fake_run_labeled_step(**kwargs):
        return next(steps)

    monkeypatch.setattr("deeptutor.runtime.agentic.loop.run_labeled_step", fake_run_labeled_step)

    dispatched: list[list[dict]] = []

    class _Host:
        async def guard_context_window(self, messages: list[dict]) -> None:
            return None

        def build_iteration_trace_meta(self, iteration: int) -> tuple[dict, dict]:
            return ({"iteration": iteration}, {"iteration": iteration})

        async def dispatch_tools(self, *, iteration: int, tool_calls: list[dict]) -> DispatchOutcome:
            dispatched.append(tool_calls)
            return DispatchOutcome()

        async def emit_final(self, text: str, final_meta: dict) -> None:
            return None

        async def emit_terminator(self, payload: dict | None) -> None:
            return None

        def retry_notice_text(self, violation: str) -> str:
            return violation

        def repair_prompt(self, violation: str) -> str:
            return violation

        async def resolve_pause(self, outcome: DispatchOutcome) -> bool:
            return False

    messages = [{"role": "user", "content": "Help me."}]
    result = await run_agentic_loop(
        initial_messages=messages,
        protocol=LabelProtocol(
            allowed=("TOOL", "FINAL"),
            terminal=frozenset({"FINAL"}),
            intermediate=frozenset(),
            final=frozenset({"FINAL"}),
            tool_label="TOOL",
        ),
        client=object(),
        model="gpt-test",
        completion_kwargs={},
        binding="openai",
        tool_schemas=[{"type": "function", "function": {"name": "read_source"}}],
        stream=StreamBus(),
        source="test",
        stage="work",
        max_iterations=3,
        host=_Host(),
    )

    assert dispatched == []
    assert result.completed is True
    assert result.final_text == "Done safely."
    tool_msgs = [m for m in messages if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert tool_msgs[0]["tool_call_id"] == "call_cut"
    assert tool_msgs[0]["content"] == TRUNCATED_TOOL_CALL_NOTICE


@pytest.mark.asyncio
async def test_explorer_refuses_truncated_tool_batch_and_never_dispatches(monkeypatch) -> None:
    dispatched: list[list[dict]] = []

    async def fake_dispatch(**kwargs):
        dispatched.append(kwargs["tool_calls"])
        return DispatchOutcome()

    monkeypatch.setattr(explorer_mod, "dispatch_tool_calls", fake_dispatch)

    rounds = iter(
        [
            explorer_mod._CallResult(
                text="",
                tool_calls=[{"id": "tc1", "name": "read_source", "arguments": '{"source_id": "x'}],
                finish_reason="length",
            ),
            explorer_mod._CallResult(
                text="Final briefing.",
                tool_calls=[],
                finish_reason="stop",
            ),
        ]
    )

    explorer = object.__new__(explorer_mod.ContextExplorer)
    explorer.language = "en"
    explorer._prompts = {
        "loop": {"system": "System", "user_template": "{question} {mode} {manifest}"}
    }
    explorer.model = "gpt-test"
    explorer.binding = "openai"
    explorer.registry = SimpleNamespace(build_openai_schemas=lambda _names: [])
    explorer._client_config = object()
    monkeypatch.setattr(explorer_mod, "build_openai_client", lambda _cfg: object())
    monkeypatch.setattr(explorer, "_read_source_schemas", lambda _idx: [{"type": "function"}])

    async def fake_call_llm(*_args, **_kwargs):
        return next(rounds)

    monkeypatch.setattr(explorer, "_call_llm", fake_call_llm)

    ctx = UnifiedContext(user_message="Check source", language="en", session_id="s1")
    out = await explorer._run_loop(ctx, StreamBus(), {"doc1": "hello"}, usage=None)

    assert dispatched == []
    assert out == "Final briefing."


@pytest.mark.asyncio
async def test_explorer_stream_idle_timeout_raises_transport_error(monkeypatch) -> None:
    monkeypatch.setattr(explorer_mod, "get_stream_idle_timeout_seconds", lambda: 0.02)

    async def stalled_stream():
        await asyncio.sleep(1.0)
        yield SimpleNamespace(choices=[])

    with pytest.raises(LLMProviderTransportError, match="timed out"):
        async for _ in explorer_mod._bounded_stream_chunks(stalled_stream()):
            pass
