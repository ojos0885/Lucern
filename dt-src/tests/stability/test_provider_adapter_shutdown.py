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


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["drain", "disconnect", "late-result", "late-error"])
async def test_slow_reader_applies_backpressure_without_blocking_shutdown(mode):
    first = asyncio.Event()
    sent = []
    stopped = asyncio.Event()

    async def chat(*, on_content_delta, on_reasoning_delta, on_tool_args_delta, **kwargs):
        try:
            for i in range(300):
                value = str(i)
                if i % 3 == 0:
                    await on_content_delta(value)
                elif i % 3 == 1:
                    await on_reasoning_delta(value)
                else:
                    await on_tool_args_delta("fixture", "offline", value)
                sent.append(value)
                first.set()
        except asyncio.CancelledError:
            if mode == "late-error":
                raise ConnectionResetError("late error during disconnect") from None
            if mode != "late-result":
                raise
            await on_content_delta("late")
        finally:
            stopped.set()
        return _done()

    stream = _stream(chat)
    try:
        async with asyncio.timeout(3):
            stream.__aiter__()
            await first.wait()
            await asyncio.sleep(0)
            assert 0 < len(sent) <= 64
            if mode == "drain":
                frames = [frame async for frame in stream]
                assert frames[-1].choices[0].finish_reason == "stop"
                assert frames[-1].usage == {"total_tokens": 1}
                received = []
                for frame in frames[:-1]:
                    choice = frame.choices[0]
                    received.append(
                        choice.delta.content
                        or getattr(choice.delta, "reasoning_content", None)
                        or choice.provider_specific_fields["tool_args_preview"]["arguments"]
                    )
                assert received == sent == [str(i) for i in range(300)]
            await stream.close()
            assert stopped.is_set()
            with pytest.raises(StopAsyncIteration):
                await anext(stream)
    finally:
        async with asyncio.timeout(2):
            await stream.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["done", "error", "shutdown"])
async def test_full_provider_queue_preserves_the_last_frame_and_allows_shutdown(end):
    ready = asyncio.Event()

    async def chat(*, on_content_delta, **kwargs):
        for i in range(63):
            await on_content_delta(str(i))
        ready.set()
        if end == "error":
            raise ConnectionResetError("fixture")
        if end == "shutdown":
            await on_content_delta("63")
            await asyncio.Future()
        return _done()

    stream = _stream(chat)
    stream.__aiter__()
    try:
        async with asyncio.timeout(2):
            await ready.wait()
            if end == "shutdown":
                stream._task.cancel()
            # Shutdown must not require a reader to make room for an EOF marker.
            await asyncio.wait({stream._task}, timeout=1)
            assert stream._task.done()
            assert stream._queue.full()
            for i in range(63):
                assert (await anext(stream)).choices[0].delta.content == str(i)
            if end == "error":
                with pytest.raises(ConnectionResetError, match="fixture"):
                    await anext(stream)
            elif end == "shutdown":
                assert (await anext(stream)).choices[0].delta.content == "63"
            else:
                assert (await anext(stream)).usage == {"total_tokens": 1}
            with pytest.raises(StopAsyncIteration):
                await anext(stream)
    finally:
        async with asyncio.timeout(2):
            await stream.close()
