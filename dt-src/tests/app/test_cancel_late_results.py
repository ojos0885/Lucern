import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from deeptutor.app.service import TurnApplicationService
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.runtime.coordination import MemoryCoordinator
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager


class ContextBuilder:
    def __init__(self, *args, **kwargs):
        pass

    async def build(self, **kwargs):
        return SimpleNamespace(conversation_history=[], conversation_summary="",
                               context_text="", token_count=0, budget=0)


@pytest.mark.asyncio
@pytest.mark.parametrize("coordinated", [False, True])
@pytest.mark.parametrize("late_result", [False, True])
async def test_stop_remains_terminal_when_provider_swallows_cancellation(
    monkeypatch, tmp_path, coordinated, late_result
):
    entered = asyncio.Event()

    class Engine:
        async def execute(self, context):
            yield StreamEvent(type=StreamEventType.CONTENT, source="chat", content="saved partial")
            entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                # Some transports clean up without re-raising cancellation.
                if late_result:
                    yield StreamEvent(type=StreamEventType.CONTENT, source="chat", content="LATE RESULT")
                    yield StreamEvent(type=StreamEventType.DONE, source="chat", metadata={"status": "completed"})

    monkeypatch.setattr("deeptutor.services.llm.config.get_llm_config", lambda: SimpleNamespace())
    monkeypatch.setattr("deeptutor.services.session.context_builder.ContextBuilder", ContextBuilder)
    store = SQLiteSessionStore(tmp_path / "cancel.sqlite3")
    coordinator = MemoryCoordinator(lease_ttl_seconds=5) if coordinated else None
    runtime = TurnRuntimeManager(store, coordinator=coordinator, owner_id="test-owner", turn_engine=Engine())
    title = AsyncMock()
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", title)
    app = TurnApplicationService(SimpleNamespace(get=lambda: store),
        SimpleNamespace(get=lambda _store: runtime), coordinator) if coordinator else runtime
    try:
        session, turn = await app.start_turn({"content": "probability question", "capability": "chat",
            "tools": [], "knowledge_bases": [], "attachments": [], "language": "en", "config": {}})
        await asyncio.wait_for(entered.wait(), 3)
        assert await app.cancel_turn(turn["id"])
        events = []
        async def collect():
            async for event in app.subscribe_turn(turn["id"]):
                events.append(event)
        await asyncio.wait_for(collect(), 3)
        persisted = await store.get_turn(turn["id"])
        assert persisted["status"] == "cancelled"
        assert events[-1]["type"] == "done" and events[-1]["metadata"]["status"] == "cancelled"
        assert not any("LATE RESULT" in str(event) for event in events)
        messages = await store.get_messages(session["id"])
        answers = [m for m in messages if m["role"] == "assistant"]
        assert len(answers) == 1 and answers[0]["content"] == "saved partial"
        title.assert_not_called()
    finally:
        await runtime.close()
