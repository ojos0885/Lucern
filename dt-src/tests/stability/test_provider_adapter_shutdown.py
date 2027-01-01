"""Native model bridge shutdown and stalled-consumer tests."""

import asyncio
from types import SimpleNamespace
import weakref

import pytest


def _stream(chat):
    from deeptutor.runtime.agentic.client import _ProviderOpenAIStream

    return _ProviderOpenAIStream(
        provider=SimpleNamespace(chat_stream=chat),
        model="offline",
        messages=[],
        tools=None,
        max_tokens=None,
        temperature=None,
        reasoning_effort=None,
        tool_choice=None,
        extra_kwargs={},
    )


def _done():
    return SimpleNamespace(
        content="",
        reasoning_content="",
        tool_calls=[],
        thinking_blocks=[],
        finish_reason="stop",
        usage={"total_tokens": 1},
        provider_specific_fields={},
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["unused", "starting", "buffered", "complete"])
async def test_closed_provider_is_terminal_and_wakes_readers(phase):
    emitted = asyncio.Event()
    calls = []

    async def chat(*, on_content_delta, **kwargs):
        calls.append("start")
        try:
            await on_content_delta("buffered")
            emitted.set()
            if phase == "buffered":
                await asyncio.Future()
            return _done()
        finally:
            calls.append("stop")

    stream = _stream(chat)
    pending = None
    if phase == "starting":
        # The consumer has installed its queue, but the producer hasn't run yet.
        pending = asyncio.create_task(anext(stream))
        await asyncio.sleep(0)
    elif phase in {"buffered", "complete"}:
        stream.__aiter__()
        async with asyncio.timeout(2):
            await emitted.wait()
    try:
        async with asyncio.timeout(2):
            await stream.close()
            await stream.close()
            if pending is not None:
                with pytest.raises(StopAsyncIteration):
                    await pending
            for _ in range(2):
                with pytest.raises(StopAsyncIteration):
                    await anext(aiter(stream))
        assert calls == ([] if phase in {"unused", "starting"} else ["start", "stop"])
    finally:
        if pending is not None:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        await stream.close()


@pytest.mark.asyncio
async def test_close_frees_unread_payloads_even_when_the_caller_retains_the_stream():
    class Payload(str):
        pass

    held = []
    ready = asyncio.Event()

    async def chat(*, on_content_delta, **kwargs):
        for _ in range(8):
            data = Payload("x" * 1024)
            held.append(weakref.ref(data))
            await on_content_delta(data)
        ready.set()
        return _done()

    stream = _stream(chat)
    stream.__aiter__()
    async with asyncio.timeout(2):
        await ready.wait()
        assert all(ref() is not None for ref in held)
        await stream.close()
        await asyncio.sleep(0)
    assert len(held) == 8
    assert all(ref() is None for ref in held)


@pytest.mark.asyncio
async def test_exhausted_provider_never_restarts_or_waits_for_another_end_marker():
    calls = []

    async def chat(**kwargs):
        calls.append(1)
        return _done()

    stream = _stream(chat)
    try:
        async with asyncio.timeout(2):
            frames = [item async for item in stream]
            assert [frame.choices[0].finish_reason for frame in frames] == ["stop"]
            with pytest.raises(StopAsyncIteration):
                await anext(stream)
            assert calls == [1]
    finally:
        await stream.close()
