"""submit_user_reply must only enqueue when execution.awaiting_user_reply is active."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from deeptutor.services.session.turns.lifecycle import TurnLifecycle


class _Harness(TurnLifecycle):
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._executions: dict[str, SimpleNamespace] = {}
        self._reply_queues: dict[str, asyncio.Queue[dict | None]] = {}


@pytest.mark.asyncio
async def test_submit_user_reply_rejects_when_not_awaiting_and_delivers_at_most_once() -> None:
    harness = _Harness()
    q: asyncio.Queue[dict | None] = asyncio.Queue()
    exec_obj = SimpleNamespace(turn_id="t1", awaiting_user_reply=False)
    harness._executions["t1"] = exec_obj
    harness._reply_queues["t1"] = q

    # Queue exists (created at turn start), but turn is NOT waiting on ask_user yet.
    assert await harness.submit_user_reply("t1", text="premature") is False
    assert q.empty()

    # Turn enters ask_user wait state -> first reply accepted, flag atomically cleared.
    exec_obj.awaiting_user_reply = True
    assert await harness.submit_user_reply("t1", text="real reply") is True
    assert exec_obj.awaiting_user_reply is False
    assert q.qsize() == 1

    # Duplicate/racing second reply before waiter finishes waking must be rejected.
    assert await harness.submit_user_reply("t1", text="duplicate") is False
    assert q.qsize() == 1
    assert q.get_nowait() == {"text": "real reply", "answers": None}

    # Missing execution or missing queue returns False.
    assert await harness.submit_user_reply("missing", text="x") is False


@pytest.mark.asyncio
async def test_wait_for_input_is_emitted_after_awaiting_flag_is_set() -> None:
    """Clients reacting immediately to WAIT_FOR_INPUT must not race awaiting_user_reply."""
    from deeptutor.agents.loop.pipeline import AgenticLoopPipeline
    from deeptutor.core.context import TurnRuntimeContext, UnifiedContext
    from deeptutor.core.stream import StreamEventType
    from deeptutor.runtime.agentic.tool_dispatch import DispatchOutcome
    from deeptutor.runtime.stream_bus import StreamBus

    harness = _Harness()
    q: asyncio.Queue[dict | None] = asyncio.Queue()
    exec_obj = SimpleNamespace(turn_id="t-race", awaiting_user_reply=False)
    harness._executions["t-race"] = exec_obj
    harness._reply_queues["t-race"] = q

    accepted_on_event: list[bool] = []

    class _Stream(StreamBus):
        async def emit(self, event) -> None:
            await super().emit(event)
            if event.type == StreamEventType.WAIT_FOR_INPUT:
                accepted_on_event.append(
                    await harness.submit_user_reply("t-race", text="fast reply")
                )

    async def _waiter(on_ready=None) -> dict | None:
        exec_obj.awaiting_user_reply = True
        try:
            if on_ready is not None:
                await on_ready()
            return await q.get()
        finally:
            exec_obj.awaiting_user_reply = False

    _waiter._supports_on_ready = True  # type: ignore[attr-defined]

    pipeline = AgenticLoopPipeline.__new__(AgenticLoopPipeline)
    pipeline.event_source = "chat"
    pipeline.event_stage = "chat"
    pipeline._prompts = {}
    pipeline._notify_pause_hooks = lambda *args, **kwargs: asyncio.sleep(0)  # type: ignore[method-assign]

    async def _no_export(**kwargs):
        return None

    pipeline._resolve_workspace_export = _no_export  # type: ignore[method-assign]

    ctx = UnifiedContext(
        user_message="hi",
        runtime=TurnRuntimeContext(wait_for_user_reply=_waiter),
    )
    stream = _Stream()
    dispatch = DispatchOutcome(
        tool_messages=[{"role": "tool", "tool_call_id": "call_1", "content": ""}],
        pause=True,
        pause_tool_call_id="call_1",
        pause_payload={"ask_user": {"questions": [{"question": "Q?"}]}},
    )

    resumed = await pipeline._await_user_reply_and_resolve(
        context=ctx,
        stream=stream,
        dispatch=dispatch,
    )

    assert resumed is True
    assert accepted_on_event == [True]
    assert exec_obj.awaiting_user_reply is False
    assert "fast reply" in dispatch.tool_messages[0]["content"]
