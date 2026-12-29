"""Disconnects at every transport boundary must release the topic and identity."""

import asyncio
from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocketDisconnect
from uvicorn.protocols.utils import ClientDisconnected


@pytest.fixture
def stream(monkeypatch):
    from deeptutor.api.routers import auth, mastery_path
    from deeptutor.learning import event_hub
    from deeptutor.multi_user import context

    principal = object()
    hub = event_hub.MasteryTopicEventHub()
    released = []

    async def authenticate(_socket):
        return principal

    class Store:
        event_scope = "workspace"

        def exists(self, _path):
            return True

        def load(self, _path):
            return SimpleNamespace(version=3)

        def list_events(self, _path, *, after_revision):
            return []

    class Socket:
        subscribed = False

        async def accept(self):
            pass

        async def receive_json(self):
            if self.subscribed:
                # No incoming disconnect event will wake the listener.
                await asyncio.Event().wait()
            self.subscribed = True
            return {"type": "subscribe", "path_id": "topic_1", "after_revision": 9}

        async def send_json(self, payload):
            assert payload["type"] == "subscribed"
            assert payload["revision"] == 3
            hub.publish("topic_1", 4, scope=Store.event_scope)

    monkeypatch.setattr(auth, "ws_require_auth", authenticate)
    monkeypatch.setattr(context, "reset_current_user", released.append)
    monkeypatch.setattr(event_hub, "mastery_topic_event_hub", hub)
    monkeypatch.setattr(mastery_path, "LearningStore", Store)

    async def run(socket):
        try:
            await asyncio.wait_for(mastery_path.mastery_topic_websocket(socket), timeout=3)
        finally:
            assert not hub._subscriptions
            assert released == [principal]

    return Socket(), run


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary", ["accept", "receive_json", "send_json", "forward"])
@pytest.mark.parametrize("exception", [WebSocketDisconnect, ClientDisconnected])
async def test_close_at_any_boundary_does_not_require_another_incoming_message(
    stream, boundary, exception
):
    socket, run = stream
    first_send = socket.send_json
    disconnected = False

    async def disconnect(payload=None):
        nonlocal disconnected
        if boundary == "forward" and payload["type"] == "subscribed":
            await first_send(payload)
            return
        disconnected = True
        raise exception()

    setattr(socket, "send_json" if boundary == "forward" else boundary, disconnect)
    await run(socket)
    assert disconnected


@pytest.mark.asyncio
async def test_already_closed_socket_on_error_reply(stream):
    socket, run = stream

    async def invalid():
        return {"type": "invalid"}

    async def closed(payload):
        assert payload["type"] == "error"
        raise RuntimeError('Cannot call "send" once a close message has been sent.')

    socket.receive_json = invalid
    socket.send_json = closed
    await run(socket)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError, OSError])
async def test_sender_storage_failures_survive_disconnect_cleanup(stream, monkeypatch, error):
    from deeptutor.api.routers import mastery_path

    socket, run = stream
    replayed = False

    def events(self, _path, *, after_revision):
        nonlocal replayed
        if replayed:
            raise error("event read failed")
        replayed = True
        return []

    monkeypatch.setattr(mastery_path.LearningStore, "list_events", events)
    with pytest.raises(error, match="event read failed"):
        await run(socket)
