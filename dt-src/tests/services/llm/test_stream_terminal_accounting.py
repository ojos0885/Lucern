"""Provider terminal frames survive the real labeled-step consumer's early close."""

import asyncio
import json
import sqlite3
from types import SimpleNamespace as NS

import pytest

from deeptutor.runtime.agentic import labeled_step
from deeptutor.runtime.agentic.usage import UsageTracker
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.llm import metrics, usage_ledger
from deeptutor.services.llm.attribution import call_attribution_scope

TOKENS = {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}


def chunk(content=None, *, reason=None, usage=None, index=0):
    return NS(
        model="reported-revision",
        choices=[NS(index=index, finish_reason=reason, delta=NS(content=content, tool_calls=None))],
        usage=usage,
    )


class ProviderStream:
    def __init__(self, chunks, *, error=None):
        self.chunks = list(chunks)
        self.error = error
        self.waiting = asyncio.Event()
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.chunks:
            return self.chunks.pop(0)
        if self.error:
            raise self.error
        self.waiting.set()
        # Model a gateway that keeps SSE open after its terminal/usage frames.
        await asyncio.Future()

    async def close(self):
        self.closed = True


@pytest.fixture
def measured(monkeypatch, tmp_path):
    ledger = tmp_path / "usage.sqlite3"
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: ledger)
    monkeypatch.setattr(labeled_step, "_USAGE_TRAILER_GRACE_TIMEOUT_S", 0.01)
    monkeypatch.setattr(labeled_step, "_FINAL_LABEL_IDLE_TIMEOUT_S", 0.01)
    collector = metrics.TurnUsage(session_id="session-1", turn_id="turn-1", source="deep_question")
    token = metrics.current_usage.set(collector)
    try:
        with call_attribution_scope(
            operation_id="turn-1",
            source_reference={"material_id": "material-1", "locator": 130, "revision": 1},
        ):
            yield collector, ledger
    finally:
        metrics.current_usage.reset(token)


def client_for(provider_stream):
    async def create(**kwargs):
        return provider_stream

    client = NS(chat=NS(completions=NS(create=create)))
    return metrics.instrument_client(client, provider="fake-provider")


async def run_step(provider_stream):
    return await labeled_step.run_labeled_step(
        client=client_for(provider_stream),
        model="requested-alias",
        messages=[{"role": "user", "content": "PRIVATE SYNTHETIC QUESTION"}],
        completion_kwargs={},
        tool_schemas=None,
        allowed_labels=("FINISH", "THINK", "TOOL"),
        final_labels=frozenset({"FINISH"}),
        tool_label="TOOL",
        stream=StreamBus(),
        source="deep_question",
        stage="generating",
        iter_meta={},
        usage=UsageTracker(model="requested-alias"),
    )


@pytest.mark.asyncio
async def test_silent_agentic_stream_times_out_and_closes(monkeypatch, measured):
    monkeypatch.setattr(labeled_step, "_MODEL_PROGRESS_IDLE_TIMEOUT_S", 0.01)

    class SilentStream(ProviderStream):
        async def __anext__(self):
            watchdog.reschedule(asyncio.get_running_loop().time() + 0.5)
            return await super().__anext__()

    provider = SilentStream([])
    # Bound cold ACL setup and ledger admission separately. The outer watchdog
    # must fail the test if it fires instead of the model's idle deadline.
    async with asyncio.timeout(5) as watchdog:
        with pytest.raises(asyncio.TimeoutError):
            await run_step(provider)
    assert provider.waiting.is_set()
    assert provider.closed
    collector, _ = measured
    assert len(collector.calls) == 1
    assert collector.calls[0]["status"] == "interrupted"


@pytest.mark.asyncio
async def test_empty_agentic_frames_do_not_extend_deadline(monkeypatch, measured):
    # Exercise the 40 ms first-output deadline, not the time to initialize
    # and commit the real usage ledger before a stream has even been opened.
    monkeypatch.setattr(labeled_step, "_MODEL_PROGRESS_IDLE_TIMEOUT_S", 0.04)

    class HeartbeatStream(ProviderStream):
        frames = 0

        async def __anext__(self):
            if self.frames:
                await asyncio.sleep(0.005)
            else:
                watchdog.reschedule(asyncio.get_running_loop().time() + 0.5)
            self.frames += 1
            return chunk()

    provider = HeartbeatStream([])
    # An outer watchdog expiry must fail the test, never satisfy raises().
    async with asyncio.timeout(5) as watchdog:
        with pytest.raises(asyncio.TimeoutError):
            await run_step(provider)
    assert provider.frames > 0
    assert provider.closed
    collector, _ = measured
    assert [call["status"] for call in collector.calls] == ["interrupted"]


@pytest.mark.asyncio
async def test_agentic_headers_timeout_cancels_create(monkeypatch):
    monkeypatch.setattr(labeled_step, "_STREAM_OPEN_TIMEOUT_S", 0.01)
    cancelled = asyncio.Event()

    async def hanging_create(**kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    client = NS(chat=NS(completions=NS(create=hanging_create)))
    with pytest.raises(asyncio.TimeoutError, match="Model connection timed out"):
        await labeled_step.run_labeled_step(
            client=client,
            model="test",
            messages=[],
            completion_kwargs={},
            tool_schemas=None,
            allowed_labels=("FINISH",),
            final_labels=frozenset({"FINISH"}),
            tool_label=None,
            stream=StreamBus(),
            source="chat",
            stage="responding",
            iter_meta={},
        )
    assert cancelled.is_set()


def assert_record(measured, status, *, estimated=False):
    collector, ledger = measured
    assert len(collector.calls) == 1
    call = collector.calls[0]
    assert call["status"] == status
    assert call["estimated"] is estimated
    assert call["requested_model"] == "requested-alias"
    assert call["reported_model"] == "reported-revision"
    assert call["operation_id"] == "turn-1"
    assert call["task_kind"] == "deep_question"
    assert call["source_reference"] == {"material_id": "material-1", "locator": 130, "revision": 1}
    if not estimated:
        assert {k: call[k] for k in TOKENS} == TOKENS
    with sqlite3.connect(ledger) as db:
        rows = db.execute("SELECT turn_id, usage_json FROM llm_calls").fetchall()
    assert len(rows) == 1 and rows[0][0] == "turn-1"
    assert json.loads(rows[0][1]) == call
    assert "PRIVATE SYNTHETIC" not in rows[0][1]
    return call


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reason", "status"),
    [
        ("stop", "completed"),
        ("tool_calls", "completed"),
        ("length", "completed"),
        ("content_filter", "completed"),
        ("error", "failed"),
    ],
)
async def test_real_labeled_step_closes_after_provider_terminal(measured, reason, status):
    stream = ProviderStream([chunk('``FINISH``\n{"questions": []}', reason=reason, usage=TOKENS)])
    result = await run_step(stream)
    assert result.finish_reason == reason
    assert stream.closed
    assert_record(measured, status)


@pytest.mark.asyncio
async def test_real_labeled_step_consumes_usage_trailer_before_terminal_close(measured):
    stream = ProviderStream(
        [
            chunk('``FINISH``\n{"questions": []}', reason="stop"),
            NS(model="reported-revision", choices=[], usage=TOKENS),
        ]
    )
    await run_step(stream)
    assert stream.closed
    assert_record(measured, "completed")


@pytest.mark.asyncio
async def test_terminal_then_usage_wait_timeout_keeps_provider_completion(measured):
    stream = ProviderStream([chunk('``FINISH``\n{"questions": []}', reason="stop")])
    result = await run_step(stream)
    assert result.finish_reason == "stop" and not result.stream_idle_timeout
    assert stream.closed and stream.waiting.is_set()
    assert_record(measured, "completed", estimated=True)


@pytest.mark.asyncio
async def test_complete_json_and_usage_without_terminal_remain_interrupted(measured):
    stream = ProviderStream([chunk('``FINISH``\n{"questions": []}', usage=TOKENS)])
    result = await run_step(stream)
    assert result.text == '{"questions": []}'
    assert result.finish_reason is None and result.stream_idle_timeout
    assert stream.closed
    assert_record(measured, "interrupted")


@pytest.mark.asyncio
async def test_actual_cancellation_before_terminal_remains_interrupted(measured):
    stream = ProviderStream([chunk("``THINK``\npartial", usage=TOKENS)])
    task = asyncio.create_task(run_step(stream))
    await asyncio.wait_for(stream.waiting.wait(), timeout=2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert stream.closed
    assert_record(measured, "interrupted")


@pytest.mark.asyncio
async def test_transport_failure_is_not_hidden_by_partial_json(measured):
    stream = ProviderStream(
        [chunk('``FINISH``\n{"questions": []}', usage=TOKENS)], error=OSError("fake transport")
    )
    with pytest.raises(OSError, match="fake transport"):
        await run_step(stream)
    assert stream.closed
    assert_record(measured, "failed")


@pytest.mark.asyncio
@pytest.mark.parametrize("both_terminal", [False, True])
async def test_multi_choice_close_requires_every_requested_choice_terminal(measured, both_terminal):
    frames = [chunk("first", reason="stop", usage=TOKENS, index=0)]
    if both_terminal:
        frames.append(chunk("second", reason="stop", usage=TOKENS, index=1))
    stream = await client_for(ProviderStream(frames)).chat.completions.create(
        model="requested-alias",
        stream=True,
        n=2,
    )
    for _ in frames:
        await anext(stream)
    await stream.close()
    await stream.close()
    assert_record(measured, "completed" if both_terminal else "interrupted")


@pytest.mark.asyncio
@pytest.mark.parametrize(("reason", "status"), [("stop", "completed"), ("error", "failed")])
async def test_exhaustion_keeps_the_provider_terminal_outcome(measured, reason, status):
    async def frames():
        yield chunk("answer", reason=reason, usage=TOKENS)

    stream = await client_for(frames()).chat.completions.create(
        model="requested-alias", stream=True
    )
    async for _ in stream:
        pass
    await stream.close()
    assert_record(measured, status)


@pytest.mark.asyncio
@pytest.mark.parametrize(("reason", "status"), [(None, "interrupted"), ("error", "failed")])
async def test_partial_tool_eof_and_error_do_not_complete(measured, reason, status):
    from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider

    partial = chunk("visible", usage=TOKENS)
    partial.choices[0].delta.tool_calls = [
        NS(index=0, id="id", function=NS(name="ask_user", arguments="{"))
    ]
    frames = [partial, chunk(reason=reason)]

    async def source():
        for frame in frames:
            yield frame

    stream = await client_for(source()).chat.completions.create(
        model="requested-alias", stream=True
    )
    result = OpenAICompatProvider._parse_chunks([item async for item in stream])
    assert result.content == "visible" and not result.tool_calls
    assert result.finish_reason == (reason or "interrupted")
    assert_record(measured, status)
