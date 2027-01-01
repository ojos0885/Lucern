"""Exercise the real labeled-step consumer without a network or model."""

import asyncio
from contextvars import ContextVar
from types import SimpleNamespace

import pytest

from deeptutor.runtime.agentic.labeled_step import run_labeled_step
from deeptutor.runtime.stream_bus import StreamBus


async def _step(create):
    return await run_labeled_step(
        client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))),
        model="offline",
        messages=[],
        completion_kwargs={},
        tool_schemas=None,
        allowed_labels=("FINISH",),
        final_labels=frozenset({"FINISH"}),
        tool_label=None,
        stream=StreamBus(),
        source="chat",
        stage="generating",
        iter_meta={},
    )


def _terminal():
    choice = SimpleNamespace(finish_reason="stop", delta=None)
    return SimpleNamespace(choices=[choice], usage=None)


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["open", "frame"])
async def test_disconnect_coincides_with_ready_provider(phase):
    waiting = asyncio.Event()
    ready = asyncio.Event()
    opened = []
    released = []

    class Provider:
        def __aiter__(self):
            return self

        async def __anext__(self):
            if phase == "frame":
                waiting.set()
                await ready.wait()
            return _terminal()

        async def close(self):
            released.append(self)

    async def create(**kwargs):
        if phase == "open":
            waiting.set()
            await ready.wait()
        response = Provider()
        opened.append(response)
        return response

    task = asyncio.create_task(_step(create))
    try:
        async with asyncio.timeout(3):
            await waiting.wait()
            ready.set()
            assert task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert released == opened
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_deadlines_keep_provider_request_context_in_the_consuming_task():
    request = ContextVar("request", default=None)
    seen = []

    class Provider:
        def __aiter__(self):
            return self

        async def __anext__(self):
            seen.append(request.get())
            return _terminal()

        async def close(self):
            request.reset(self.token)
            seen.append("reset")

    async def create(**kwargs):
        response = Provider()
        response.token = request.set("owned")
        return response

    await _step(create)
    assert request.get() is None
    assert seen == ["owned", "reset"]


@pytest.mark.asyncio
@pytest.mark.parametrize("stop", ["disconnect", "deadline"])
async def test_buffered_frames_do_not_starve_disconnect_or_deadline(stop, monkeypatch):
    from deeptutor.runtime.agentic.labeled_step import StreamProgressBudget

    events = []

    class Provider:
        def __aiter__(self):
            return self

        async def __anext__(self):
            if not events:
                events.append("heartbeat")
                if stop == "disconnect":
                    asyncio.get_running_loop().call_soon(task.cancel)
                return SimpleNamespace(choices=[])
            events.append("unexpected frame")
            return _terminal()

        async def close(self):
            events.append("closed")

    async def create(**kwargs):
        return Provider()

    if stop == "deadline":
        monkeypatch.setattr(StreamProgressBudget, "remaining", lambda _: 0 if events else 30)
    task = asyncio.create_task(_step(create))
    with pytest.raises(asyncio.CancelledError if stop == "disconnect" else TimeoutError):
        await task
    assert events == ["heartbeat", "closed"]
