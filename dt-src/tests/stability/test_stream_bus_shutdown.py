"""Cross-loop stream fan-out must survive desktop clients disappearing mid-delivery."""

import asyncio

import pytest

from deeptutor.runtime.stream_bus import StreamBus


@pytest.mark.parametrize("closing", ["before_emit", "during_post", "at_shutdown"])
def test_retired_subscriber_does_not_block_other_clients_or_retain_its_loop(monkeypatch, closing):
    bus = StreamBus(assign_seq=True)
    old_loop = asyncio.new_event_loop()
    current = asyncio.new_event_loop()
    stale = bus.subscribe()
    live = bus.subscribe()
    try:
        old_loop.run_until_complete(bus.progress("replay"))
        assert old_loop.run_until_complete(anext(stale)).seq == 1
        assert current.run_until_complete(anext(live)).seq == 1
        if closing == "before_emit":
            old_loop.close()
        elif closing == "during_post":
            post = old_loop.call_soon_threadsafe

            def close_before_post(*args, **kwargs):
                old_loop.close()
                return post(*args, **kwargs)

            monkeypatch.setattr(old_loop, "call_soon_threadsafe", close_before_post)

        current.run_until_complete(bus.progress("final"))
        if closing == "at_shutdown":
            old_loop.close()
        else:
            assert [loop for _, loop in bus._subscribers] == [current]
        bus.mark_closed()
        assert not bus._subscribers
        assert current.run_until_complete(anext(live)).seq == 2
        with pytest.raises(StopAsyncIteration):
            current.run_until_complete(asyncio.wait_for(anext(live), timeout=1))
        assert bus.latest_seq == 2
    finally:
        current.run_until_complete(stale.aclose())
        current.run_until_complete(live.aclose())
        current.close()
        old_loop.close()


def test_post_failure_on_a_live_loop_is_not_mistaken_for_disconnect(monkeypatch):
    bus = StreamBus()
    producer = asyncio.new_event_loop()
    consumer = asyncio.new_event_loop()
    stream = bus.subscribe()

    def reject_post(*args, **kwargs):
        raise RuntimeError("unexpected scheduling error")

    try:
        consumer.run_until_complete(bus.progress("initial"))
        consumer.run_until_complete(anext(stream))
        monkeypatch.setattr(consumer, "call_soon_threadsafe", reject_post)
        with pytest.raises(RuntimeError, match="unexpected scheduling"):
            producer.run_until_complete(bus.progress("next"))
        assert len(bus._subscribers) == 1
    finally:
        consumer.run_until_complete(stream.aclose())
        producer.close()
        consumer.close()


def test_paused_client_receives_the_queued_tail_before_the_close_marker():
    bus = StreamBus(assign_seq=True)
    producer = asyncio.new_event_loop()
    paused = asyncio.new_event_loop()
    stream = bus.subscribe()
    try:
        producer.run_until_complete(bus.progress("replay"))
        assert paused.run_until_complete(anext(stream)).seq == 1
        producer.run_until_complete(bus.progress("last"))
        bus.mark_closed()

        async def drain():
            return [item.seq async for item in stream]

        assert paused.run_until_complete(asyncio.wait_for(drain(), timeout=1)) == [2]
    finally:
        paused.run_until_complete(stream.aclose())
        paused.close()
        producer.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("timing", ["waiting", "closed", "answered"])
async def test_shutdown_releases_interactive_input_without_accepting_a_late_reply(timing):
    bus = StreamBus()
    if timing == "closed":
        await bus.close()
    waiting = [asyncio.create_task(bus.wait_for_input("question")) for _ in range(2)]
    try:
        await asyncio.sleep(0)
        if timing != "closed":
            assert len(bus._input_listeners) == 2
        if timing == "answered":
            bus.submit_input("accepted")
        await asyncio.to_thread(bus.mark_closed)
        bus.submit_input("late")
        expected = "accepted" if timing == "answered" else ""
        assert await asyncio.wait_for(asyncio.gather(*waiting), timeout=1) == [expected, expected]
        assert not bus._input_listeners
    finally:
        for task in waiting:
            task.cancel()
        await asyncio.gather(*waiting, return_exceptions=True)


@pytest.mark.asyncio
async def test_shutdown_wakes_a_waiter_without_a_timeout_or_further_input():
    bus = StreamBus()
    waiting = asyncio.create_task(bus.wait_for_input("question"))
    await asyncio.sleep(0)
    assert bus._input_listeners
    await bus.close()
    try:
        assert not bus._input_listeners
        assert await asyncio.wait_for(waiting, timeout=1) == ""
    finally:
        waiting.cancel()
        await asyncio.gather(waiting, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("notification", ["answer", "close"])
async def test_timed_input_does_not_swallow_a_simultaneous_disconnect(notification):
    bus = StreamBus()
    reader = asyncio.create_task(bus.wait_for_input("question", timeout=30))
    try:
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert bus._input_listeners
        if notification == "answer":
            bus.submit_input("yes")
        else:
            bus.mark_closed()
        # Let the thread-safe post reach the queue, but cancel before the
        # waiting capability can act on that answer or shutdown signal.
        await asyncio.sleep(0)
        assert reader.cancel()
        with pytest.raises(asyncio.CancelledError):
            await reader
        assert not bus._input_listeners
    finally:
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)
        await bus.close()


def test_local_delivery_cannot_overtake_a_pending_foreign_frame():
    bus = StreamBus(assign_seq=True)
    producer = asyncio.new_event_loop()
    client = asyncio.new_event_loop()
    stream = bus.subscribe()

    async def drain():
        return [item.seq async for item in stream]

    try:
        producer.run_until_complete(bus.progress("initial"))
        assert client.run_until_complete(anext(stream)).seq == 1
        # The client's next callback is queued before a worker posts frame 2.
        # It emits frame 3 as soon as this event loop resumes.
        local = client.create_task(bus.progress("local"))
        producer.run_until_complete(bus.progress("worker"))
        client.run_until_complete(local)
        bus.mark_closed()
        assert client.run_until_complete(asyncio.wait_for(drain(), 1)) == [2, 3]
        assert not bus._subscribers
    finally:
        client.run_until_complete(stream.aclose())
        client.close()
        producer.close()


def test_paused_subscriber_does_not_pin_each_worker_context_until_resume():
    from contextvars import ContextVar
    import gc
    import weakref

    class Request:
        pass

    context = ContextVar("current_request")
    refs = []
    bus = StreamBus(assign_seq=True, max_history=2)
    worker = asyncio.new_event_loop()
    client = asyncio.new_event_loop()
    stream = bus.subscribe()

    async def publish():
        for _ in range(128):
            request = Request()
            refs.append(weakref.ref(request))
            token = context.set(request)
            try:
                await bus.progress("update")
            finally:
                context.reset(token)

    async def drain():
        return [item.seq async for item in stream]

    try:
        worker.run_until_complete(bus.progress("initial"))
        assert client.run_until_complete(anext(stream)).seq == 1
        worker.run_until_complete(publish())
        gc.collect()
        assert not any(ref() is not None for ref in refs)
        bus.mark_closed()
        assert client.run_until_complete(asyncio.wait_for(drain(), 1)) == list(range(2, 130))
        gc.collect()
        assert not any(ref() is not None for ref in refs)
    finally:
        client.run_until_complete(stream.aclose())
        client.close()
        worker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["eof", "input", "timer"])
async def test_deferred_stream_callbacks_leave_request_context_with_the_sender(monkeypatch, kind):
    from contextvars import ContextVar
    import weakref

    from deeptutor.runtime import stream_bus

    class Request:
        pass

    monkeypatch.setattr(stream_bus, "monotonic", lambda: 100.0)
    bus = StreamBus()
    context = ContextVar("request")
    stream = bus.subscribe()
    reader = None
    if kind == "eof":
        await bus.progress("initial")
        await anext(stream)
    elif kind == "input":
        reader = asyncio.create_task(bus.wait_for_input("question"))
        await asyncio.sleep(0)
        assert bus._input_listeners
    else:
        await bus.content("first")

    try:
        request = Request()
        ref = weakref.ref(request)
        token = context.set(request)
        try:
            if kind == "input":
                bus.submit_input("answer")
            elif kind == "timer":
                await bus.content("second")
                assert bus._timer is not None
            else:
                bus.mark_closed()
        finally:
            context.reset(token)
        del request
        # The receiving loop may now be suspended for an arbitrary duration.
        assert ref() is None
        bus.mark_closed()
        async with asyncio.timeout(1):
            if reader is not None:
                assert await reader == "answer"
            elif kind == "timer":
                assert [event.content async for event in stream] == ["first", "second"]
            else:
                assert await anext(stream, None) is None
    finally:
        bus.mark_closed()
        if reader is not None:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
        await stream.aclose()
