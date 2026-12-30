"""Drop the peer, cancel the ASGI parent and let pending cleanup finish exactly once."""

import asyncio
from types import SimpleNamespace

import pytest
from starlette.background import BackgroundTask


async def _block():
    await asyncio.Event().wait()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["sse", "background", "socket", "progress"])
async def test_repeated_shutdown_drains_work_before_propagating_cancel(case):
    from deeptutor.api.routers import _streaming, _websocket, question

    running = asyncio.Event()
    closing = asyncio.Event()
    finish = asyncio.Event()
    events = []

    async def cleanup():
        closing.set()
        await finish.wait()
        events.append("closed")

    async def work():
        try:
            running.set()
            await _block()
        finally:
            await cleanup()

    async def stream():
        if case == "sse":
            await work()
        yield b"end"

    async def send(message):
        pass

    async def release():
        if case == "background":
            running.set()
            await cleanup()
        events.append("released")

    if case in ("sse", "background"):
        response = _streaming.StreamingResponse(stream(), background=BackgroundTask(release))
        job = response({"type": "http", "asgi": {"spec_version": "2.4"}}, _block, send)
    elif case == "socket":
        job = _websocket.run_until_disconnect(SimpleNamespace(receive=_block), work())
    else:
        job = question._generate_with_progress(object(), asyncio.Queue(), work())

    task = asyncio.create_task(job)
    try:
        await asyncio.wait_for(running.wait(), 2)
        task.cancel()
        await asyncio.wait_for(closing.wait(), 2)
        for _ in range(2):
            task.cancel()
            await asyncio.sleep(0)
        finish.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)
        assert events == (["closed", "released"] if case in ("sse", "background") else ["closed"])
    finally:
        finish.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_server_cancelling_both_stream_tasks_does_not_recancel_the_iterator():
    from deeptutor.api.routers._streaming import StreamingResponse

    started = asyncio.get_running_loop().create_future()
    closed = asyncio.Event()

    async def body():
        try:
            started.set_result(asyncio.current_task())
            await _block()
            yield b"late"
        finally:
            for _ in range(4):
                await asyncio.sleep(0)
            closed.set()

    async def send(message):
        pass

    request = asyncio.create_task(StreamingResponse(body())({"type": "http"}, _block, send))
    writer = await asyncio.wait_for(started, 2)
    writer.cancel()
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(request, 2)
    assert closed.is_set()
