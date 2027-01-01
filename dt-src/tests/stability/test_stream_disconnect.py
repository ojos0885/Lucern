"""ASGI transport failures must synchronously release each router's streaming resources."""

import ast
import asyncio
from contextvars import ContextVar
from importlib import import_module
from pathlib import Path

from anyio import BrokenResourceError, CancelScope, ClosedResourceError, EndOfStream
import pytest
from starlette.background import BackgroundTask
from starlette.requests import ClientDisconnect
from starlette.websockets import WebSocketDisconnect
from uvicorn.protocols.utils import ClientDisconnected


def _stream_routers():
    root = Path(__file__).resolve().parents[2] / "deeptutor/api/routers"
    for path in sorted(root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if "StreamingResponse" not in source:
            continue
        tree = ast.parse(source)
        if any(
            isinstance(node, ast.Call)
            and ast.unparse(node.func).split(".")[-1] == "StreamingResponse"
            for node in ast.walk(tree)
        ):
            yield ".".join(path.relative_to(root).with_suffix("").parts)


@pytest.mark.asyncio
@pytest.mark.parametrize("version", ["2.3", "2.4"])
async def test_service_event_stream_has_just_one_asgi_receiver(monkeypatch, version):
    from starlette.requests import Request

    from deeptutor.api.routers.settings_domains import diagnostics

    scope = _scope(version)
    listening = asyncio.Event()
    reads, sent = [], []

    async def receive():
        reads.append(asyncio.current_task())
        if len(reads) > 1:
            raise RuntimeError("concurrent ASGI receive")
        listening.set()
        await _idle()

    async def send(message):
        if message["type"] == "http.response.start":
            await listening.wait()
        elif message.get("body"):
            sent.append(message["body"])

    class Runner:
        def get(self, run_id):
            return self

        def snapshot(self, sent):
            return [{"type": "completed"}]

    monkeypatch.setattr(diagnostics.common, "_require_settings_admin", lambda: None)
    monkeypatch.setattr(diagnostics, "get_config_test_runner", Runner)
    response = await diagnostics.stream_service_test_events("stt", "id", Request(scope, receive))
    await asyncio.wait_for(response(scope, receive, send), 2)
    assert len(reads) == 1 and reads[0].done()
    assert sent == [b'data: {"type": "completed"}\n\n']


def test_stream_producers_leave_the_asgi_receive_channel_to_the_listener():
    root = Path(__file__).resolve().parents[2] / "deeptutor/api/routers"
    duplicates = []
    for router in _stream_routers():
        source = root.joinpath(*router.split(".")).with_suffix(".py").read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if (
                isinstance(node, ast.AsyncFunctionDef)
                and any(
                    isinstance(call, ast.Call) and ast.unparse(call.func) == "StreamingResponse"
                    for call in ast.walk(node)
                )
                and any(
                    isinstance(call, ast.Call)
                    and ast.unparse(call.func) == "request.is_disconnected"
                    for call in ast.walk(node)
                )
            ):
                duplicates.append(f"{router}.{node.name}")
    assert duplicates == []


@pytest.mark.asyncio
async def test_polling_is_scoped_to_one_stream_and_direct_iteration_still_detects_loss():
    from starlette.requests import Request

    from deeptutor.api.routers._streaming import StreamingResponse, stream_disconnected

    scope = _scope("2.4")
    observed = asyncio.Event()
    results = []

    async def disconnect():
        return {"type": "http.disconnect"}

    async def disconnected():
        try:
            while not await stream_disconnected(Request(scope, disconnect)):
                await asyncio.sleep(0)
            yield b""
        finally:
            observed.set()

    async def connected():
        await observed.wait()
        results.append(await stream_disconnected(Request(scope, _idle)))
        yield b"still connected"

    await asyncio.wait_for(
        asyncio.gather(
            StreamingResponse(connected())(dict(scope), _idle, _accept),
            StreamingResponse(disconnected())(scope, disconnect, _accept),
        ),
        2,
    )
    assert results == [False]
    assert await stream_disconnected(Request(scope, disconnect))


def _scope(version):
    return {"type": "http", "asgi": {"spec_version": version}}


async def _idle():
    await asyncio.Event().wait()


async def _accept(message):
    pass


@pytest.mark.asyncio
@pytest.mark.parametrize("router", list(_stream_routers()))
@pytest.mark.parametrize("version", ["2.3", "2.4"])
async def test_failed_send_finalizes_stream_in_its_original_context(router, version, monkeypatch):
    module = import_module(f"deeptutor.api.routers.{router}")
    context = ContextVar("subscriber")
    events = []

    async def body():
        token = context.set("reader")
        try:
            yield "data: one\n\n"
            pytest.fail("producer resumed after a lost peer")
        finally:
            await asyncio.sleep(0)
            context.reset(token)
            events.append("unsubscribed")

    async def send(message):
        if message["type"] == "http.response.body":
            raise ClientDisconnected()

    async def release():
        events.append("released")

    # Keep the response alive. A GC finalizer may run later and in the wrong Context.
    if router == "family_proxy":
        # This router is also mounted during lazy startup. Exercise its local
        # cleanup import through the actual streaming branch.
        monkeypatch.setattr(
            module, "prepare_family_proxy_stream", lambda *_: ("local", "", [], 1, 0, 1)
        )
        monkeypatch.setattr(module, "stream_prepared_family_proxy_sse", lambda *_, **__: body())
        response = await module.create_family_proxy_chat_completion(
            module.FamilyProxyChatCompletionRequest(
                model="local", messages=[{"role": "user", "content": "test"}], stream=True
            ),
            module.Response(),
            device=object(),
        )
        assert response.media_type == "text/event-stream"
        assert response.headers["Cache-Control"] == "no-store"
        response.background = BackgroundTask(release)
    else:
        response = module.StreamingResponse(body(), background=BackgroundTask(release))
    await asyncio.wait_for(response(_scope(version), _idle, send), 1)
    assert events == ["unsubscribed", "released"]


@pytest.mark.asyncio
@pytest.mark.parametrize("version", ["2.3", "2.4"])
@pytest.mark.parametrize(
    "failure",
    [
        None,
        ClientDisconnect(),
        TimeoutError("receive"),
        BrokenResourceError(),
        ClosedResourceError(),
        EndOfStream(),
    ],
)
async def test_idle_producer_stops_on_disconnect_even_without_a_heartbeat(version, failure):
    from deeptutor.api.routers.memory import StreamingResponse

    started = asyncio.Event()
    stopped = asyncio.Event()

    async def body():
        try:
            started.set()
            await _idle()
            yield "late"
        finally:
            await asyncio.sleep(0)
            stopped.set()

    async def receive():
        await started.wait()
        if failure:
            raise failure
        return {"type": "http.disconnect"}

    response = StreamingResponse(body())
    await asyncio.wait_for(response(_scope(version), receive, _accept), 1)
    assert stopped.is_set()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        BrokenPipeError(),
        TimeoutError(),
        ClientDisconnect(),
        WebSocketDisconnect(),
        BrokenResourceError(),
        ClosedResourceError(),
        EndOfStream(),
    ],
)
async def test_header_failure_always_runs_resource_cleanup(failure):
    from deeptutor.api.routers.video_learning import StreamingResponse

    events = []

    async def body():
        pytest.fail("body started after a header failure")
        yield b""

    async def release():
        await asyncio.sleep(0)
        events.append("closed")

    async def send(message):
        assert message["type"] == "http.response.start"
        raise failure

    response = StreamingResponse(body(), background=BackgroundTask(release))
    await asyncio.wait_for(response(_scope("2.4"), _idle, send), 1)
    assert events == ["closed"]


@pytest.mark.asyncio
async def test_shutdown_cancels_blocked_send_and_awaits_both_cleanup_steps():
    from deeptutor.api.routers.memory import StreamingResponse

    sending = asyncio.Event()
    events = []

    async def body():
        try:
            yield b"first"
        finally:
            await asyncio.sleep(0)
            events.append("unsubscribed")

    async def send(message):
        if message["type"] == "http.response.body":
            sending.set()
            await _idle()

    async def receive():
        try:
            await _idle()
        finally:
            events.append("listener stopped")

    async def release():
        await asyncio.sleep(0)
        events.append("closed")

    response = StreamingResponse(body(), background=BackgroundTask(release))
    task = asyncio.create_task(response(_scope("2.3"), receive, send))
    await asyncio.wait_for(sending.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 1)
    assert sorted(events[:2]) == ["listener stopped", "unsubscribed"]
    assert events[2:] == ["closed"]


@pytest.mark.asyncio
async def test_disconnect_during_generator_cleanup_does_not_interrupt_it():
    from deeptutor.api.routers.memory import StreamingResponse

    closing = asyncio.Event()
    events = []

    async def body():
        try:
            yield b"chunk"
        finally:
            closing.set()
            for _ in range(5):
                await asyncio.sleep(0)
            events.append("closed")

    async def send(message):
        if message["type"] == "http.response.body":
            raise BrokenPipeError()

    async def receive():
        await closing.wait()
        return {"type": "http.disconnect"}

    await asyncio.wait_for(StreamingResponse(body())(_scope("2.4"), receive, send), 1)
    assert events == ["closed"]


@pytest.mark.asyncio
async def test_parent_cancel_scope_does_not_skip_async_cleanup():
    from deeptutor.api.routers.memory import StreamingResponse

    events = []

    async def body():
        try:
            yield b"chunk"
        finally:
            await asyncio.sleep(0)
            events.append("unsubscribed")

    async def send(message):
        if message["type"] == "http.response.body":
            scope.cancel()
            await _idle()

    async def release():
        await asyncio.sleep(0)
        events.append("closed")

    with CancelScope() as scope:
        await StreamingResponse(body(), background=BackgroundTask(release))(
            _scope("2.4"), _idle, send
        )
    assert scope.cancelled_caught
    assert events == ["unsubscribed", "closed"]


@pytest.mark.asyncio
async def test_storage_failure_in_producer_is_not_a_disconnect():
    from deeptutor.api.routers.memory import StreamingResponse

    async def body():
        yield b"first"
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        await StreamingResponse(body())(_scope("2.4"), _idle, _accept)


@pytest.mark.asyncio
async def test_zip_bytes_headers_and_end_of_stream_are_unchanged():
    from deeptutor.api.routers.settings_domains.diagnostics import StreamingResponse

    messages = []

    async def send(message):
        messages.append(message)

    response = StreamingResponse(iter([b"archive"]), status_code=206, media_type="application/zip")
    await asyncio.wait_for(response(_scope("2.4"), _idle, send), 1)
    assert messages == [
        {
            "type": "http.response.start",
            "status": 206,
            "headers": [(b"content-type", b"application/zip")],
        },
        {"type": "http.response.body", "body": b"archive", "more_body": True},
        {"type": "http.response.body", "body": b"", "more_body": False},
    ]


@pytest.mark.asyncio
async def test_task_log_disconnect_drops_only_the_failed_subscription(monkeypatch):
    from deeptutor.api.routers.knowledge import files
    from deeptutor.api.utils.task_log_stream import KnowledgeTaskStreamManager

    manager = KnowledgeTaskStreamManager()
    monkeypatch.setattr(files, "get_task_stream_manager", lambda: manager)
    manager.emit("kb", "progress", {"percent": 1})
    queue, _, loop = manager.subscribe("kb")
    response = await files.stream_task_logs("kb")

    async def send(message):
        if message["type"] == "http.response.body":
            assert len(manager._subscribers["kb"]) == 2
            raise TimeoutError("slow subscriber")

    try:
        await asyncio.wait_for(response(_scope("2.4"), _idle, send), 1)
        assert manager._subscribers["kb"] == [(queue, loop)]
        manager.emit("kb", "progress", {"percent": 2})
        assert (await asyncio.wait_for(queue.get(), 1))["payload"] == {"percent": 2}
    finally:
        manager.unsubscribe("kb", queue, loop)


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["iterator", "background"])
@pytest.mark.parametrize("failure", [ClientDisconnect, WebSocketDisconnect, OSError])
async def test_disconnect_reported_during_finalization_preserves_real_cleanup_errors(
    stage, failure
):
    from deeptutor.api.routers._streaming import StreamingResponse

    events = []

    async def finalize(name):
        await asyncio.sleep(0)
        events.append(name)
        if name == stage:
            raise failure()

    async def producer():
        try:
            yield b"first"
        finally:
            await finalize("iterator")

    async def send(message):
        if message["type"] == "http.response.body":
            raise ClientDisconnect()

    response = StreamingResponse(producer(), background=BackgroundTask(finalize, "background"))
    call = response(_scope("2.4"), _idle, send)
    if failure is OSError:
        with pytest.raises(OSError):
            await asyncio.wait_for(call, timeout=2)
    else:
        await asyncio.wait_for(call, timeout=2)
    assert events == ["iterator", "background"]


@pytest.mark.asyncio
async def test_late_client_disconnect_does_not_mask_an_earlier_storage_failure():
    from deeptutor.api.routers._streaming import StreamingResponse

    async def producer():
        yield b"first"
        raise OSError("disk full")

    async def release():
        raise ClientDisconnect()

    response = StreamingResponse(producer(), background=BackgroundTask(release))
    with pytest.raises(OSError, match="disk full"):
        await response(_scope("2.3"), _idle, _accept)


@pytest.mark.asyncio
async def test_cancel_during_background_disconnect_still_reaches_the_server():
    from deeptutor.api.routers._streaming import StreamingResponse

    running, finish, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def body():
        yield b"last"

    async def cleanup():
        running.set()
        await finish.wait()
        stopped.set()
        raise ClientDisconnect()

    response = StreamingResponse(body(), background=BackgroundTask(cleanup))
    task = asyncio.create_task(response(_scope("2.4"), _idle, _accept))
    try:
        await asyncio.wait_for(running.wait(), 2)
        task.cancel()
        await asyncio.sleep(0)
        finish.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)
        assert stopped.is_set()
    finally:
        finish.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("version", ["2.3", "2.4"])
@pytest.mark.parametrize("reason", ["disconnect", "timeout"])
async def test_buffered_lecture_closes_provider_when_peer_lost_at_poll(version, reason):
    from types import SimpleNamespace

    from starlette.requests import Request

    from deeptutor.api.routers.custom_lecture import stream_custom_lecture_endpoint

    ready = asyncio.Event()
    steps = []
    scope = _scope(version)

    async def frames():
        owner = asyncio.current_task()
        try:
            ready.set()
            yield {"event": "frame_ready", "data": {}}
        finally:
            steps.append("closing")
            for _ in range(8):
                await asyncio.sleep(0)
            assert asyncio.current_task() is owner
            steps.append("closed")

    async def receive():
        await ready.wait()
        if reason == "timeout":
            raise TimeoutError("peer timeout")
        return {"type": "http.disconnect"}

    async def send(message):
        if message.get("body"):
            steps.append("sent")

    source = frames()
    response = await stream_custom_lecture_endpoint(
        SimpleNamespace(language="en"),
        Request(scope, receive),
        SimpleNamespace(stream=lambda _: source),
    )
    try:
        await asyncio.wait_for(response(scope, receive, send), 2)
        assert steps == ["closing", "closed"]
    finally:
        await source.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("late", ["producer", "sender"])
@pytest.mark.parametrize("stop", ["disconnect", "shutdown"])
async def test_cancelled_stream_does_not_resume_after_a_buffered_result(late, stop):
    from deeptutor.api.routers._streaming import StreamingResponse

    waiting = asyncio.Event()
    leave = asyncio.Event()
    unblock = asyncio.Event()
    closed = []
    sent = []

    async def race():
        waiting.set()
        try:
            await _idle()
        except asyncio.CancelledError:
            # Match a wait implementation that delivers an already queued item
            # instead of raising when completion races with cancellation.
            return

    async def body():
        try:
            if late == "producer":
                await race()
            yield b"data"
            await unblock.wait()
        finally:
            await asyncio.sleep(0)
            closed.append(True)

    async def send(message):
        if message.get("body"):
            sent.append(message["body"])
            if late == "sender":
                await race()

    async def receive():
        await leave.wait()
        return {"type": "http.disconnect"}

    owner = asyncio.create_task(StreamingResponse(body())(_scope("2.4"), receive, send))
    try:
        await asyncio.wait_for(waiting.wait(), 2)
        if stop == "shutdown":
            owner.cancel()
        else:
            leave.set()
        done, _ = await asyncio.wait([owner], timeout=1)
        assert done
        if stop == "shutdown":
            assert owner.cancelled()
        else:
            owner.result()
        assert sent == ([] if late == "producer" else [b"data"])
        assert closed == [True]
    finally:
        unblock.set()
        await asyncio.wait_for(asyncio.gather(owner, return_exceptions=True), 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("spec", ["2.3", "2.4"])
@pytest.mark.parametrize(
    ("stop", "at"),
    [
        ("disconnect", 1),
        ("shutdown", 1),
        ("disconnect", 1024),
        ("shutdown", 1024),
        ("complete", None),
    ],
)
async def test_buffered_stream_cannot_starve_the_disconnect_listener(spec, stop, at):
    from deeptutor.api.routers._streaming import StreamingResponse

    left = asyncio.Event()
    frames = []
    cleanup = []

    async def body():
        try:
            for _ in range(4096):
                # Cached log events can be immediately available in a burst.
                yield b"data"
        finally:
            await asyncio.sleep(0)
            cleanup.append("body")

    async def release():
        cleanup.append("background")

    async def send(message):
        if not message.get("body"):
            return
        frames.append(message["body"])
        if len(frames) == at:
            if stop == "disconnect":
                left.set()
            elif stop == "shutdown":
                asyncio.get_running_loop().call_soon(owner.cancel)
        # A local ASGI send need not suspend until the socket buffers fill.

    async def receive():
        await left.wait()
        return {"type": "http.disconnect"}

    response = StreamingResponse(body(), background=BackgroundTask(release))
    owner = asyncio.create_task(response(_scope(spec), receive, send))
    if stop == "shutdown":
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(owner, 2)
    else:
        await asyncio.wait_for(owner, 2)
    assert cleanup == ["body", "background"]
    if stop == "complete":
        assert frames == [b"data"] * 4096
    else:
        assert at <= len(frames) <= (64 if at == 1 else at + 256)
