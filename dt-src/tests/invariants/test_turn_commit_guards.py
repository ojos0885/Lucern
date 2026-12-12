import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest


@pytest.mark.asyncio
async def test_turn_engine_closes_owned_iterator_on_early_exit(monkeypatch):
    from deeptutor.runtime import orchestrator
    from deeptutor.runtime.turn_engine import TurnEngine

    closed = asyncio.Event()

    async def handle(context):
        try:
            yield "one"
            await asyncio.Future()
        finally:
            closed.set()

    monkeypatch.setattr(orchestrator, "ChatOrchestrator", lambda: NS(handle=handle))
    stream = TurnEngine().execute(NS())
    assert await anext(stream) == "one"
    await stream.aclose()
    assert closed.is_set()


@pytest.mark.asyncio
async def test_cancel_wait_distinguishes_timeout_and_inactive():
    from deeptutor.app.service import TurnApplicationService

    store = NS(get_turn=AsyncMock(return_value={"status": "running"}))
    service = NS(cancel_turn=AsyncMock(return_value=True), _resolve=lambda: (store, None),
                 coordinator=NS(get_lease=AsyncMock(return_value=object())),
                 _ACTIVE_TURN_STATUSES={"running"}, _CANCEL_WAIT_INTERVAL_SECONDS=0.01)
    wait = TurnApplicationService.cancel_turn_and_wait.__wrapped__
    assert await wait(service, "turn", timeout_seconds=0) is None
    service.cancel_turn.return_value = False
    store.get_turn.return_value = None
    assert await wait(service, "turn", timeout_seconds=0) is False


@pytest.mark.asyncio
async def test_racing_turn_assistants_share_one_row_and_fixed_parent(tmp_path):
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    a, b = (SQLiteSessionStore(tmp_path / "shared.db") for _ in range(2))
    await a.create_session(session_id="s")
    turn = await a.begin_turn("s", owner_id="worker", fencing_token=7)
    user = await a.add_message("s", "user", "prompt")
    await b.add_message("s", "user", "other branch", parent_message_id=None)
    args = dict(session_id="s", owner_id="worker", fencing_token=7, parent_message_id=user)
    with pytest.raises(RuntimeError, match="Stale"):
        await a.commit_turn_assistant(turn["id"], content="stale", **{**args, "fencing_token": 6})
    ids = await asyncio.gather(
        a.commit_turn_assistant(turn["id"], content="final", **args),
        b.commit_turn_assistant(turn["id"], content="partial", **args),
    )
    assert ids[0] == ids[1] == (await a.get_turn(turn["id"]))["assistant_message_id"]
    replies = [msg for msg in await a.get_messages("s") if msg["role"] == "assistant"]
    assert len(replies) == 1 and replies[0]["parent_message_id"] == user


@pytest.mark.parametrize(("accepted", "code"), [(None, "coordination_unavailable"), (False, "turn_not_active")])
def test_cancel_ack_reuses_distinct_codes(monkeypatch, accepted, code):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers import auth, unified_ws

    monkeypatch.setattr(auth, "ws_require_auth", AsyncMock(return_value=None))
    app = FastAPI()
    turns = NS(cancel_turn_and_wait=AsyncMock(return_value=accepted))
    app.state.application_container = NS(turns=turns)
    app.include_router(unified_ws.router)
    with TestClient(app) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "cancel_turn", "turn_id": "t", "command_id": "c", "protocol_version": "2.0"})
        ack = ws.receive_json()
        assert ack["accepted"] is False and ack["error_code"] == code
