"""Disconnects at every transport boundary must release the topic and identity."""

import ast
import asyncio
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
import pytest
from starlette.requests import ClientDisconnect
from starlette.websockets import WebSocketDisconnect
from uvicorn.protocols.utils import ClientDisconnected


def test_collected_sockets_release_registry_entries_and_event_loops(monkeypatch):
    import gc
    import weakref

    from deeptutor.api.routers import auth

    registry = {}
    monkeypatch.setattr(auth, "_ACTIVE_USER_WEBSOCKETS", registry)

    class Peer:
        pass

    async def register():
        peers = [Peer() for _ in range(32)]
        for index, peer in enumerate(peers):
            auth._register_active_websocket(f"user-{index}", peer)
        assert len(registry) == len(peers)
        return weakref.ref(asyncio.get_running_loop()), [weakref.ref(peer) for peer in peers]

    loop, sockets = asyncio.run(register())
    gc.collect()
    assert not any(ref() for ref in sockets)
    assert not registry
    assert loop() is None


@pytest.mark.asyncio
async def test_expired_registration_never_detaches_a_live_device_or_another_user(monkeypatch):
    import gc

    from deeptutor.api.routers import auth

    registry = {}
    monkeypatch.setattr(auth, "_ACTIVE_USER_WEBSOCKETS", registry)

    class Peer:
        def __init__(self):
            self.closed = []

        async def close(self, code, reason):
            self.closed.append(code)

    old, stay, other = Peer(), Peer(), Peer()
    auth._register_active_websocket("owner", old, device_credential_id="expired")
    auth._register_active_websocket("owner", stay, device_credential_id="active")
    auth._register_active_websocket("other", other)
    del old
    gc.collect()
    assert len(registry["owner"]) == 1
    assert await auth.revoke_user_websockets("owner", device_credential_id="expired") == 0
    assert not stay.closed and not other.closed
    assert await auth.revoke_user_websockets("owner", device_credential_id="active") == 1
    assert stay.closed == [4401]
    assert not other.closed
    assert await auth.revoke_user_websockets("other") == 1
    assert not registry


def _websocket_endpoints():
    root = Path(__file__).resolve().parents[2] / "deeptutor/api/routers"
    endpoints = []
    for path in sorted(root.rglob("*.py")):
        module = ".".join(path.relative_to(root).with_suffix("").parts)
        for node in ast.parse(path.read_bytes()).body:
            if isinstance(node, ast.AsyncFunctionDef) and any(
                isinstance(dec, ast.Call) and getattr(dec.func, "attr", "") == "websocket"
                for dec in node.decorator_list
            ):
                endpoints.append((module, node.name))
    assert len(endpoints) >= 6
    return endpoints


@pytest.mark.asyncio
@pytest.mark.parametrize(("module", "name"), _websocket_endpoints())
@pytest.mark.parametrize(
    "failure",
    [
        WebSocketDisconnect,
        ClientDisconnected,
        ClientDisconnect,
        asyncio.CancelledError,
        BrokenResourceError,
        ClosedResourceError,
        EndOfStream,
    ],
)
async def test_authenticated_handshake_releases_identity_on_disconnect_or_shutdown(
    monkeypatch, caplog, module, name, failure
):
    from deeptutor.api.routers import auth
    from deeptutor.multi_user import context

    owner = import_module(f"deeptutor.api.routers.{module}")
    endpoint = getattr(owner, name)
    principal = object()
    released = []
    events = []

    async def authenticate(_ws):
        events.append("authenticated")
        return principal

    class Socket:
        async def accept(self):
            events.append("accept")
            raise failure()

        async def send_json(self, _message):
            events.append("unexpected send")

        async def close(self):
            pass

    monkeypatch.setattr(auth, "ws_require_auth", authenticate)
    monkeypatch.setattr(context, "reset_current_user", released.append)
    if hasattr(owner, "reset_current_user"):
        monkeypatch.setattr(owner, "reset_current_user", released.append)
    args = ("kb",) if name == "websocket_progress" else ()
    if failure is asyncio.CancelledError:
        with pytest.raises(asyncio.CancelledError):
            await endpoint(Socket(), *args)
    else:
        await endpoint(Socket(), *args)
    assert events == ["authenticated", "accept"]
    assert released == [principal]
    assert not [record for record in caplog.records if record.exc_info]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [WebSocketDisconnect, ClientDisconnected, ClientDisconnect])
async def test_rejected_handshake_can_lose_the_connection_before_close(monkeypatch, failure):
    from deeptutor.api import local_origin_guard
    from deeptutor.api.routers import auth

    monkeypatch.setattr(
        local_origin_guard, "validate_websocket_handshake", lambda _: (False, "blocked")
    )
    attempts = []

    class Socket:
        async def close(self, code, **kwargs):
            attempts.append(code)
            raise failure()

    assert await auth.ws_require_auth(Socket()) is auth.ws_auth_failed
    assert attempts == [4003]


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
@pytest.mark.parametrize(
    "exception",
    [
        WebSocketDisconnect,
        ClientDisconnected,
        BrokenResourceError,
        ClosedResourceError,
        EndOfStream,
    ],
)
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
