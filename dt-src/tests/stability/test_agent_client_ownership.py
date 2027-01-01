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
