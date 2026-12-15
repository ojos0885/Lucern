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
