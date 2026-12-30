"""The socket owns replay subscriptions, never the underlying durable turn."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from starlette.requests import ClientDisconnect
from starlette.websockets import WebSocketDisconnect
from uvicorn.protocols.utils import ClientDisconnected


@pytest.mark.asyncio
@pytest.mark.parametrize("sender", ["turn", "session"])
@pytest.mark.parametrize(
    "error",
    [
        WebSocketDisconnect(),
        ClientDisconnected(),
        ClientDisconnect(),
        TimeoutError("send timed out"),
        RuntimeError('Cannot call "send" once a close message has been sent.'),
    ],
)
async def test_failed_forward_wakes_idle_reader_and_closes_all_replays(
    monkeypatch, caplog, sender, error
):
    from deeptutor.api.routers import auth, unified_ws
    from deeptutor.multi_user import context

    identity = object()
    events = []
    live = set()
    reading = asyncio.Event()
    both_subscribed = asyncio.Event()
    peer_released = asyncio.Event()

    async def authenticate(_ws):
        return identity

    async def subscribe(key, after_seq):
        assert after_seq == 4
        owner = asyncio.current_task()
        live.add(key)
        if len(live) == 2:
            both_subscribed.set()
        try:
            await both_subscribed.wait()
            await reading.wait()
            if key == sender:
                yield {"type": "replay"}
                events.append("replay continued after disconnect")
            await asyncio.Event().wait()
        finally:
            # The failed writer may already be closing while the idle
            # subscription is still holding a shared resource.
            if key == sender:
                await peer_released.wait()
            else:
                peer_released.set()
            await asyncio.sleep(0)
            assert asyncio.current_task() is owner
            live.remove(key)
            events.append(key)

    class Socket:
        turns = SimpleNamespace(subscribe_turn=subscribe, subscribe_session=subscribe)
        app = SimpleNamespace(
            state=SimpleNamespace(application_container=SimpleNamespace(turns=turns))
        )
        commands = ["turn", "session"]

        async def accept(self):
            pass

        async def receive_text(self):
            if self.commands:
                kind = self.commands.pop(0)
                return json.dumps(
                    {
                        "type": f"subscribe_{kind}",
                        "protocol_version": "2.0",
                        f"{kind}_id": kind,
                        "after_seq": 4,
                    }
                )
            reading.set()
            try:
                await asyncio.Event().wait()
            finally:
                events.append("reader")

        async def send_text(self, text):
            assert json.loads(text)["type"] == "replay"
            raise error

    monkeypatch.setattr(auth, "ws_require_auth", authenticate)
    monkeypatch.setattr(context, "reset_current_user", events.append)
    await asyncio.wait_for(unified_ws.unified_websocket(Socket()), timeout=1)
    assert events[-1] is identity
    assert sorted(events[:-1]) == ["reader", "session", "turn"]
    assert not live
    assert not [record for record in caplog.records if record.exc_info]


@pytest.mark.asyncio
@pytest.mark.parametrize("shutdown", [False, True, "repeated"])
async def test_blocked_replay_send_closes_its_iterator_before_identity_reset(
    monkeypatch, caplog, shutdown
):
    from deeptutor.api.routers import auth, unified_ws
    from deeptutor.multi_user import context

    sending = asyncio.Event()
    closing, release = asyncio.Event(), asyncio.Event()
    events = []
    identity = object()

    async def authenticate(_ws):
        return identity

    async def replay():
        try:
            yield {"type": "replay"}
        finally:
            if shutdown == "repeated":
                closing.set()
                await release.wait()
            await asyncio.sleep(0)
            events.append("closed")

    # Retain a strong reference so GC cannot mask missing explicit closure.
    stream = replay()

    class Socket:
        turns = SimpleNamespace(subscribe_turn=lambda *args, **kwargs: stream)
        app = SimpleNamespace(
            state=SimpleNamespace(application_container=SimpleNamespace(turns=turns))
        )
        first = True

        async def accept(self):
            pass

        async def receive_text(self):
            if self.first:
                self.first = False
                return '{"type":"subscribe_turn","turn_id":"id","protocol_version":"2.0"}'
            await sending.wait()
            if shutdown:
                await asyncio.Event().wait()
            raise ClientDisconnected()

        async def send_text(self, _text):
            sending.set()
            await asyncio.Event().wait()

    monkeypatch.setattr(auth, "ws_require_auth", authenticate)
    monkeypatch.setattr(context, "reset_current_user", events.append)
    task = asyncio.create_task(unified_ws.unified_websocket(Socket()))
    try:
        await asyncio.wait_for(sending.wait(), 1)
        if shutdown:
            task.cancel()
            if shutdown == "repeated":
                await asyncio.wait_for(closing.wait(), 1)
                task.cancel()
                await asyncio.sleep(0)
                release.set()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 1)
        else:
            await asyncio.wait_for(task, 1)
        assert events == ["closed", identity]
        assert not [record for record in caplog.records if record.exc_info]
    finally:
        release.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await stream.aclose()
