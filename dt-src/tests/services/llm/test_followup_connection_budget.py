"""Connection failures and interrupted streams must not replay for minutes."""
import asyncio
from types import SimpleNamespace as N
from unittest.mock import AsyncMock

import pytest

from deeptutor.services.llm.provider_core.base import LLMProvider, LLMResponse
from deeptutor.services.llm.provider_core import openai_compat_provider as compat


class FailingProvider(LLMProvider):
    def __init__(self, error="Request timed out", output=None):
        super().__init__()
        self.calls = 0
        self.error = error
        self.output = output

    def get_default_model(self):
        return "test"

    async def chat(self, messages, **kwargs):
        self.calls += 1
        if self.output:
            await kwargs[self.output]("partial")
        return LLMResponse(content=self.error, finish_reason="error")

    async def chat_stream(self, messages, **kwargs):
        return await self.chat(messages, **kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", ["Request timed out", "Connection error", "stream stalled"])
async def test_transport_failure_caps_legacy_nine_attempt_schedule(monkeypatch, error):
    sleep = AsyncMock()
    monkeypatch.setattr("deeptutor.services.llm.provider_core.base.asyncio.sleep", sleep)
    provider = FailingProvider(error)
    response = await provider.chat_with_retry(messages=[], retry_delays=(5, 10, 20, 40, 80, 120, 120, 120))
    assert response.finish_reason == "error"
    assert provider.calls == 2
    sleep.assert_awaited_once_with(2.0)


@pytest.mark.asyncio
@pytest.mark.parametrize("callback", ["on_content_delta", "on_reasoning_delta", "on_tool_args_delta"])
async def test_visible_partial_stream_is_not_automatically_replayed(callback):
    provider = FailingProvider(output=callback)
    seen = AsyncMock()
    result = await provider.chat_stream_with_retry(messages=[], retry_delays=(.001, .002), **{callback: seen})
    assert result.finish_reason == "error"
    assert provider.calls == 1
    seen.assert_awaited_once_with("partial")


@pytest.mark.asyncio
async def test_server_rate_limits_keep_their_separate_policy(monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr("deeptutor.services.llm.provider_core.base.asyncio.sleep", sleep)
    provider = FailingProvider("HTTP 429: rate limit")
    await provider.chat_with_retry(messages=[], retry_delays=(3, 7))
    assert provider.calls == 3
    assert [call.args[0] for call in sleep.await_args_list] == [3, 7]


def make_provider(wire="chat_completions"):
    return compat.OpenAICompatProvider(api_key="test", api_base="https://api.example.com/v1",
        default_model="test", wire_api=wire, configure_env=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("wire", ["chat_completions", "responses"])
async def test_stream_open_timeout_covers_waiting_for_response_headers(monkeypatch, wire):
    monkeypatch.setattr(compat, "STREAM_OPEN_TIMEOUT_S", .01)
    cancelled = asyncio.Event()
    async def hanging_create(**kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
    provider = make_provider(wire)
    create = AsyncMock(side_effect=hanging_create)
    provider._client = N(chat=N(completions=N(create=create)), responses=N(create=create))
    if wire == "responses":
        from deeptutor.services.llm.exceptions import LLMOperationPaused

        with pytest.raises(LLMOperationPaused, match="unknown"):
            await asyncio.wait_for(provider.chat_stream(messages=[]), .5)
    else:
        result = await asyncio.wait_for(provider.chat_stream(messages=[]), .5)
        assert result.finish_reason == "error"
        assert "before the response stream opened" in result.content
    assert cancelled.is_set()
    assert create.await_count == 1


@pytest.mark.asyncio
async def test_partial_stream_is_closed_on_cancel():
    entered = asyncio.Event()
    class Stream:
        close = AsyncMock()
        def __aiter__(self): return self
        async def __anext__(self):
            entered.set()
            await asyncio.Event().wait()
    stream = Stream()
    provider = make_provider()
    provider._client = N(chat=N(completions=N(create=AsyncMock(return_value=stream))))
    task = asyncio.create_task(provider.chat_stream(messages=[]))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    stream.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_reasoning_can_continue_beyond_stream_open_budget(monkeypatch):
    monkeypatch.setattr(compat, "STREAM_OPEN_TIMEOUT_S", .5)
    monkeypatch.setattr(compat, "STREAM_IDLE_TIMEOUT_S", .7)
    async def events():
        for text in ["first", "second", "third"]:
            await asyncio.sleep(.2)
            yield N(model="test", choices=[N(delta=N(content=None, reasoning_content=text, tool_calls=None), finish_reason=None)], usage=None)
        yield N(model="test", choices=[N(delta=N(content="answer", tool_calls=None), finish_reason="stop")], usage=None)
    provider = make_provider()
    provider._client = N(chat=N(completions=N(create=AsyncMock(return_value=events()))))
    seen = AsyncMock()
    result = await provider.chat_stream(messages=[], on_reasoning_delta=seen)
    assert result.finish_reason == "stop", result.content
    assert seen.await_count == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("wire", ["chat_completions", "responses"])
async def test_empty_heartbeat_frames_do_not_extend_silent_wait(monkeypatch, wire):
    monkeypatch.setattr(compat, "STREAM_OPEN_TIMEOUT_S", .025)
    monkeypatch.setattr(compat, "STREAM_IDLE_TIMEOUT_S", .2)
    closed = asyncio.Event()
    async def events():
        try:
            while True:
                await asyncio.sleep(.005)
                if wire == "responses":
                    yield N(type="response.in_progress", response=None)
                else:
                    yield N(model="test", choices=[N(delta=N(content=None, tool_calls=None), finish_reason=None)], usage=None)
        finally:
            closed.set()
    provider = make_provider(wire)
    create = AsyncMock(return_value=events())
    provider._client = N(chat=N(completions=N(create=create)), responses=N(create=create))
    result = await asyncio.wait_for(provider.chat_stream(messages=[]), .15)
    assert result.finish_reason == "error"
    assert closed.is_set()


@pytest.mark.asyncio
async def test_headers_and_first_output_share_one_deadline(monkeypatch):
    monkeypatch.setattr(compat, "STREAM_OPEN_TIMEOUT_S", .035)
    monkeypatch.setattr(compat, "STREAM_IDLE_TIMEOUT_S", .2)
    async def events():
        await asyncio.sleep(.03)
        yield N(model="test", choices=[N(delta=N(content="too late", tool_calls=None), finish_reason="stop")], usage=None)
    async def create(**kwargs):
        await asyncio.sleep(.02)
        return events()
    provider = make_provider()
    provider._client = N(chat=N(completions=N(create=create)))
    result = await asyncio.wait_for(provider.chat_stream(messages=[]), .15)
    assert result.finish_reason == "error"


def test_stream_open_timeout_defaults_and_high_reasoning_scaling():
    from deeptutor.services.llm.stream_progress import (
        DEFAULT_STREAM_IDLE_TIMEOUT_S,
        DEFAULT_STREAM_OPEN_TIMEOUT_S,
        HIGH_REASONING_STREAM_OPEN_TIMEOUT_S,
        extract_reasoning_effort,
        resolve_stream_timeouts,
    )

    assert compat.STREAM_OPEN_TIMEOUT_S == DEFAULT_STREAM_OPEN_TIMEOUT_S
    assert compat.STREAM_OPEN_TIMEOUT_S >= 120.0
    assert compat.STREAM_IDLE_TIMEOUT_S == DEFAULT_STREAM_IDLE_TIMEOUT_S

    open_med, idle_med = resolve_stream_timeouts(120.0, 120.0, reasoning_effort="medium")
    assert (open_med, idle_med) == (120.0, 120.0)

    open_hi, idle_hi = resolve_stream_timeouts(120.0, 120.0, reasoning_effort="xhigh")
    assert open_hi >= HIGH_REASONING_STREAM_OPEN_TIMEOUT_S
    assert idle_hi >= HIGH_REASONING_STREAM_OPEN_TIMEOUT_S

    # Tight test monkeypatches (<10s) are preserved untouched.
    assert resolve_stream_timeouts(0.01, 0.2, reasoning_effort="xhigh") == (0.01, 0.2)

    assert extract_reasoning_effort({"reasoning_effort": "xhigh"}) == "xhigh"
    assert extract_reasoning_effort({"reasoning": {"effort": "high"}}) == "high"
    assert (
        extract_reasoning_effort(
            {"extra_body": {"google": {"thinking_config": {"thinking_level": "HIGH"}}}}
        )
        == "high"
    )

