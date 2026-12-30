"""Disconnects must release progress subscriptions, even during a broadcaster send."""

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from starlette.requests import ClientDisconnect
from starlette.websockets import WebSocketDisconnect


class Peer:
    query_params = {}

    def __init__(self):
        self.frames = []
        self.closes = 0
        self.disconnect = asyncio.Event()

    async def accept(self):
        pass

    async def receive_text(self):
        await self.disconnect.wait()
        raise WebSocketDisconnect()

    async def send_json(self, payload):
        self.frames.append(payload)

    async def close(self):
        self.closes += 1


@pytest.fixture
def progress(monkeypatch, tmp_path):
    from deeptutor.api.routers import auth
    from deeptutor.api.routers.knowledge import indexing_and_sources as kb
    from deeptutor.api.utils.progress_broadcaster import ProgressBroadcaster

    broadcaster = ProgressBroadcaster()
    broadcaster._connections = {}
    broadcaster._lock = asyncio.Lock()
    token = object()
    resets = []
    snapshot = {"stage": "completed", "timestamp": datetime.now().isoformat()}

    async def authenticate(ws):
        return token

    def tracker(*args):
        return SimpleNamespace(get_progress=lambda: snapshot)

    monkeypatch.setattr(ProgressBroadcaster, "_instance", broadcaster)
    monkeypatch.setattr(auth, "ws_require_auth", authenticate)
    monkeypatch.setattr(kb, "reset_current_user", resets.append)
    monkeypatch.setattr(kb, "_current_kb_base_dir", lambda: tmp_path)
    monkeypatch.setattr(kb, "ProgressTracker", tracker)
    monkeypatch.setattr(
        kb, "KnowledgeBaseManager", lambda **kw: SimpleNamespace(get_info=lambda name: {})
    )
    yield kb.websocket_progress, broadcaster, snapshot
    assert resets == [token]
    assert broadcaster.get_connection_count("kb") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [ClientDisconnect(), WebSocketDisconnect(), TimeoutError()])
async def test_disconnect_during_snapshot_replay_does_not_retry_with_error_frame(progress, error):
    endpoint, _, _ = progress
    peer = Peer()

    async def fail(payload):
        peer.frames.append(payload)
        raise error

    peer.send_json = fail
    await endpoint(peer, "kb")
    assert [frame["type"] for frame in peer.frames] == ["progress"]
    assert peer.closes == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("cancellations", [1, 3])
async def test_shutdown_during_unsubscribe_waits_for_lock_and_resets_identity(
    progress, monkeypatch, cancellations
):
    endpoint, broadcaster, _ = progress
    peer = Peer()
    detaching = asyncio.Event()
    allow = asyncio.Event()
    disconnect = broadcaster.disconnect

    async def blocked(name, subscriber):
        detaching.set()
        await allow.wait()
        await disconnect(name, subscriber)

    monkeypatch.setattr(broadcaster, "disconnect", blocked)
    task = asyncio.create_task(endpoint(peer, "kb"))
    await asyncio.wait_for(detaching.wait(), 1)
    for _ in range(cancellations):
        task.cancel()
        await asyncio.sleep(0)
    allow.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 1)
    assert peer.closes == 1


@pytest.mark.asyncio
async def test_peer_loss_releases_broadcaster_lock_during_a_stalled_send(progress):
    endpoint, broadcaster, snapshot = progress
    snapshot["stage"] = "indexing"
    peer = Peer()
    ready = asyncio.Event()
    write_stopped = asyncio.Event()

    async def send(payload):
        if payload["data"].get("blocked"):
            peer.disconnect.set()
            try:
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                write_stopped.set()
        else:
            ready.set()

    peer.send_json = send
    task = asyncio.create_task(endpoint(peer, "kb"))
    await asyncio.wait_for(ready.wait(), 1)
    reader = Peer()
    await broadcaster.connect("kb", reader)
    sending = asyncio.create_task(broadcaster.broadcast("kb", {"blocked": True}))
    try:
        await asyncio.wait_for(asyncio.gather(task, sending), 2)
        assert write_stopped.is_set()
        assert not broadcaster._lock.locked()
        assert peer.closes == 1
        await asyncio.wait_for(broadcaster.broadcast("kb", {"next": True}), 1)
        assert [frame["data"] for frame in reader.frames] == [{"blocked": True}, {"next": True}]
    finally:
        sending.cancel()
        task.cancel()
        await asyncio.gather(sending, task, return_exceptions=True)
        await broadcaster.disconnect("kb", reader)


@pytest.mark.asyncio
async def test_disconnect_notification_during_teardown_still_resets_the_owner(
    progress, monkeypatch
):
    endpoint, broadcaster, _ = progress
    peer = Peer()
    disconnect = broadcaster.disconnect

    async def notify(name, subscriber):
        await disconnect(name, subscriber)
        raise ClientDisconnect()

    monkeypatch.setattr(broadcaster, "disconnect", notify)
    await endpoint(peer, "kb")
    assert peer.closes == 1


@pytest.mark.asyncio
async def test_shutdown_as_a_progress_frame_arrives_does_not_start_another_receive(progress):
    endpoint, _, snapshot = progress
    snapshot["stage"] = "indexing"
    peer = Peer()
    waiting = asyncio.Event()
    frame = asyncio.Event()
    reads = 0

    async def receive():
        nonlocal reads
        reads += 1
        if reads > 1:
            raise WebSocketDisconnect()
        waiting.set()
        await frame.wait()
        return "ping"

    peer.receive_text = receive
    task = asyncio.create_task(endpoint(peer, "kb"))
    try:
        async with asyncio.timeout(2):
            await waiting.wait()
        frame.set()
        assert task.cancel()
        _, pending = await asyncio.wait({task}, timeout=1)
        assert not pending
        assert reads == 1
        assert task.cancelled()
        assert peer.closes == 1
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
