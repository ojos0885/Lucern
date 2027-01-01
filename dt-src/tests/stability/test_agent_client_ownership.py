"""Transport lifetime on routed, offline model requests."""

import asyncio
from types import SimpleNamespace

import pytest


def _routed_client(monkeypatch, create, events, *, reject_wrapper=False):
    from deeptutor.runtime.agentic import client
    from deeptutor.services.llm import factory, metrics
    from deeptutor.services.model_router import runtime

    primary = client.LLMClientConfig(
        "openai", "primary", None, None, profile_id="test", model_id="model"
    )
    alternate = client.LLMClientConfig("openai", "alternate", None, None, context_window=4096)

    def build(config, **kwargs):
        events.append(("open", config.model))

        async def close():
            events.append(("close", config.model))

        return SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create)), close=close
        )

    def instrument(transport, **kwargs):
        if reject_wrapper and kwargs["model"] == "alternate":
            raise OSError("meter unavailable")
        return transport

    async def route(config, invoke, **kwargs):
        assert config is primary
        return await invoke(alternate)

    coordinator = SimpleNamespace(build_candidate_chain=lambda selected: [selected])
    monkeypatch.setattr(runtime, "run_routed", route)
    monkeypatch.setattr(factory, "get_failover_coordinator", lambda: coordinator)
    monkeypatch.setattr(metrics, "instrument_client", instrument)
    monkeypatch.setattr(client, "_build_openai_client", build)
    return client.build_openai_client(primary)


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["context", "instrument", "dispatch", "cancel", "done"])
async def test_routed_preflight_cannot_orphan_a_transport(monkeypatch, phase):
    from deeptutor.services.session import context_builder

    events = []

    async def create(**kwargs):
        events.append(("send", kwargs["model"]))
        if phase == "dispatch":
            raise OSError("offline")
        if phase == "cancel":
            raise asyncio.CancelledError
        return "ok"

    main = _routed_client(monkeypatch, create, events, reject_wrapper=phase == "instrument")
    monkeypatch.setattr(
        context_builder,
        "_count_model_context_tokens",
        lambda _: 10**8 if phase == "context" else 1,
    )
    message = {"role": "user", "content": "fixture"}
    request = main.chat.completions.create(model="primary", messages=[message])
    if phase == "done":
        assert await request == "ok"
    else:
        expected = {
            "context": context_builder.RequestContextExceeded,
            "instrument": OSError,
            "dispatch": OSError,
            "cancel": asyncio.CancelledError,
        }
        with pytest.raises(expected[phase]):
            await request
    assert events.count(("open", "primary")) == 1
    assert ("close", "primary") not in events
    assert events.count(("send", "alternate")) == int(phase not in {"context", "instrument"})
    assert events.count(("open", "alternate")) == events.count(("close", "alternate"))
    assert message == {"role": "user", "content": "fixture"}
    await main.close()
    assert events[-1] == ("close", "primary")


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["routed", "primed", "cancelled"])
async def test_rejected_stream_iterator_releases_response_and_alternate(monkeypatch, phase):
    from deeptutor.runtime.agentic import client

    events = []

    class Response:
        def __aiter__(self):
            events.append(("start", "iterator"))
            if phase == "cancelled":
                raise asyncio.CancelledError
            raise ConnectionResetError("provider closed before the first frame")

        async def aclose(self):
            events.append(("close", "response"))

    async def create(**kwargs):
        return Response()

    async def close_alternate():
        events.append(("close", "alternate"))

    expected = asyncio.CancelledError if phase == "cancelled" else ConnectionResetError
    if phase == "routed":
        primary = _routed_client(monkeypatch, create, events)
        try:
            with pytest.raises(expected):
                await primary.chat.completions.create(model="primary", messages=[], stream=True)
            assert ("close", "primary") not in events
        finally:
            await primary.close()
    else:
        with pytest.raises(expected):
            await client._prime_failover_stream(Response(), on_close=close_alternate)
    assert [e for e in events if e[1] != "primary"][-3:] == [
        ("start", "iterator"),
        ("close", "response"),
        ("close", "alternate"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("read_first", [False, True])
async def test_only_a_failover_chain_reads_ahead(monkeypatch, read_first):
    from deeptutor.runtime.agentic import client

    events = []
    frame = SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="ok"))])

    class Response:
        def __aiter__(self):
            return self

        async def __anext__(self):
            events.append(("read", "response"))
            return frame

        async def aclose(self):
            events.append(("close", "response"))

    async def create(**kwargs):
        return Response()

    async def close_alternate():
        events.append(("close", "alternate"))

    if read_first:
        stream = await client._prime_failover_stream(Response(), on_close=close_alternate)
    else:
        primary = _routed_client(monkeypatch, create, events)
        stream = await primary.chat.completions.create(model="primary", messages=[], stream=True)
    assert events.count(("read", "response")) == int(read_first)
    assert await anext(stream) is frame
    assert events.count(("read", "response")) == 1
    await stream.aclose()
    assert events[-2:] == [("close", "response"), ("close", "alternate")]
    if not read_first:
        await primary.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["lazy", "primed", "in-flight"])
async def test_closed_routed_stream_drops_prefetch_and_never_reads_again(mode):
    import weakref

    from deeptutor.runtime.agentic.client import _prime_failover_stream

    reading = asyncio.Event()
    closed = asyncio.Event()
    seen = []

    class Frame:
        choices = [SimpleNamespace(delta=SimpleNamespace(content="buffered"))]

    class Response:
        def __aiter__(self):
            return self

        async def __anext__(self):
            reading.set()
            if mode == "in-flight":
                await closed.wait()
            frame = Frame()
            seen.append(weakref.ref(frame))
            return frame

        async def aclose(self):
            closed.set()

    async with asyncio.timeout(2):
        stream = await _prime_failover_stream(Response(), read_first=mode == "primed")
        pending = None
        if mode == "in-flight":
            pending = asyncio.create_task(anext(stream))
            await reading.wait()
        try:
            await stream.aclose()
            assert closed.is_set()
            if pending is not None:
                with pytest.raises(StopAsyncIteration):
                    await pending
            if mode == "primed":
                assert seen[0]() is None
            with pytest.raises(StopAsyncIteration):
                await anext(aiter(stream))
            assert len(seen) == int(mode != "lazy")
        finally:
            closed.set()
            if pending is not None:
                await asyncio.gather(pending, return_exceptions=True)
            await stream.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["complete", "error", "cancel"])
@pytest.mark.parametrize("read_first", [True, False])
async def test_routed_read_ends_the_response_before_releasing_its_client(end, read_first):
    from deeptutor.runtime.agentic.client import _prime_failover_stream

    events = []
    recorded = []
    waiting = asyncio.Event()
    frame = SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="ready"))])

    class Reader:
        async def __anext__(self):
            if not events:
                events.append("read")
                return frame
            if end == "cancel":
                waiting.set()
                await asyncio.Future()
            if end == "error":
                raise ConnectionResetError("after visible output")
            raise StopAsyncIteration

        async def aclose(self):
            events.append("reader")

    class Response:
        def __aiter__(self):
            return Reader()

        async def aclose(self):
            events.append("response")

    async def release():
        events.append("alternate")

    stream = await _prime_failover_stream(
        Response(), read_first=read_first, on_close=release, on_midstream_error=recorded.append
    )
    try:
        async with asyncio.timeout(2):
            assert await anext(stream) is frame
            if end == "cancel":
                pending = asyncio.create_task(anext(stream))
                try:
                    await waiting.wait()
                finally:
                    pending.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await pending
            elif end == "error":
                with pytest.raises(ConnectionResetError) as error:
                    await anext(stream)
                assert recorded == [error.value]
                assert error.value.partial_response and not error.value.retryable
            else:
                with pytest.raises(StopAsyncIteration):
                    await anext(stream)
            assert events == ["read", "reader", "response", "alternate"]
            with pytest.raises(StopAsyncIteration):
                await anext(stream)
    finally:
        await stream.aclose()
    assert events == ["read", "reader", "response", "alternate"]
    assert len(recorded) == int(end == "error")


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["priming", "open", "concurrent"])
async def test_interrupted_routed_teardown_still_closes_in_ownership_order(phase):
    from deeptutor.runtime.agentic.client import _prime_failover_stream

    releasing = asyncio.Event()
    resume = asyncio.Event()
    events = []

    class Reader:
        async def __anext__(self):
            raise ConnectionResetError("lost before output")

        async def aclose(self):
            releasing.set()
            try:
                await resume.wait()
            finally:
                events.append("reader")

    class Response:
        def __aiter__(self):
            return Reader()

        async def aclose(self):
            await asyncio.sleep(0)
            events.append("response")

    async def release():
        events.append("alternate")

    async with asyncio.timeout(3):
        if phase == "priming":
            work = _prime_failover_stream(Response(), on_close=release)
        else:
            stream = await _prime_failover_stream(Response(), read_first=False, on_close=release)
            work = stream.close()
        owner = asyncio.create_task(work)
        other = None
        try:
            await releasing.wait()
            if phase == "concurrent":
                other = asyncio.create_task(stream.aclose())
                await asyncio.sleep(0)
                assert events == []
                resume.set()
                await asyncio.gather(owner, other)
            else:
                owner.cancel("shutdown")
                with pytest.raises(asyncio.CancelledError):
                    await owner
        finally:
            resume.set()
            await asyncio.gather(owner, *([other] if other else []), return_exceptions=True)
    assert events == ["reader", "response", "alternate"]


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["open", "reading", "priming"])
async def test_cancel_scope_allows_each_owned_routed_resource_to_finish(phase):
    from anyio import CancelScope

    from deeptutor.runtime.agentic.client import _prime_failover_stream

    entered = asyncio.Event()
    events = []
    scope = CancelScope()

    async def finish(resource):
        # A level-triggered cancellation reaches every unprotected checkpoint.
        await asyncio.sleep(0)
        assert asyncio.current_task() is owner
        events.append(resource)

    class Reader:
        async def __anext__(self):
            entered.set()
            await asyncio.Future()

        async def aclose(self):
            await finish("reader")

    class Response:
        def __aiter__(self):
            return Reader()

        async def aclose(self):
            await finish("response")

    async def consume():
        with scope:
            stream = await _prime_failover_stream(
                Response(), read_first=phase == "priming", on_close=lambda: finish("alternate")
            )
            if phase == "reading":
                await anext(stream)
            else:
                try:
                    entered.set()
                    await asyncio.Future()
                finally:
                    await stream.close()
        assert scope.cancelled_caught

    owner = asyncio.create_task(consume())
    try:
        async with asyncio.timeout(3):
            await entered.wait()
            scope.cancel()
            await owner
    finally:
        if not owner.done():
            owner.cancel()
            await asyncio.gather(owner, return_exceptions=True)
    assert events == ["reader", "response", "alternate"]


@pytest.mark.asyncio
async def test_closing_primed_generator_unwinds_its_own_cancel_scope():
    from anyio import CancelScope

    from deeptutor.runtime.agentic.client import _prime_failover_stream

    events = []

    async def chunks():
        with CancelScope():
            try:
                yield SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="first"))]
                )
            finally:
                events.append("reader")

    async def request():
        # Keep the scope stack inside a dedicated consumer even if this regresses.
        with CancelScope():
            stream = await _prime_failover_stream(chunks())
            await stream.aclose()
            events.append("done")

    await asyncio.create_task(request())
    assert events == ["reader", "done"]
