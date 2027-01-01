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
