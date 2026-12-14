"""Unit and contract tests for M10 ThinkBudgetPolicy, Watchdog, B1/B2/B3/B12, and R1 rollback."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest

from deeptutor.agents.loop.agent_loop import AgentLoop
from deeptutor.agents.loop.loop_host import AgentLoopHost
from deeptutor.agents.loop.loop_state import (
    AgentLoopState,
    LLMCallResult,
    tool_call_truncated_after_reasoning,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.agentic.client import _ProviderOpenAIAdapter, _ProviderOpenAIStream
from deeptutor.runtime.agentic.usage import UsageTracker
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services.llm.local_concurrency import build_ollama_native_chat_payload
from deeptutor.services.llm.model_tier import ThinkBudgetPolicy
from deeptutor.services.llm.query_think_policy import (
    classify_query_think_class,
    lowest_non_thinking_effort,
    resolve_auto_reasoning_effort,
)
from deeptutor.services.llm.provider_core.base import LLMResponse, ToolCallRequest


def test_b1_provider_openai_adapter_and_stream_preserve_truncated_finish_reason() -> None:
    tc = ToolCallRequest(id="call_1", name="submit_visualization", arguments={"visualizer": "svg"})

    class _FakeProvider:
        def __init__(self, resp: LLMResponse) -> None:
            self._resp = resp

        async def chat(self, **_kwargs: Any) -> LLMResponse:
            return self._resp

        async def chat_stream(self, **_kwargs: Any) -> LLMResponse:
            return self._resp

    # 1. Non-streaming adapter: length + non-empty tool_calls MUST keep "length"
    resp_len = LLMResponse(content="", tool_calls=[tc], finish_reason="length", usage={"total_tokens": 100})
    adapter = _ProviderOpenAIAdapter(_FakeProvider(resp_len))
    out_len = asyncio.run(adapter.chat.completions.create(model="qwen3:8b", messages=[], stream=False))
    assert out_len.choices[0].finish_reason == "length"

    # Non-truncated tool call still maps to "tool_calls"
    resp_ok = LLMResponse(content="", tool_calls=[tc], finish_reason="stop", usage={"total_tokens": 50})
    adapter_ok = _ProviderOpenAIAdapter(_FakeProvider(resp_ok))
    out_ok = asyncio.run(adapter_ok.chat.completions.create(model="qwen3:8b", messages=[], stream=False))
    assert out_ok.choices[0].finish_reason == "tool_calls"

    # 2. Streaming _ProviderOpenAIStream: length + non-empty tool_calls MUST emit finish_reason="length"
    async def _collect_stream(resp: LLMResponse) -> list[Any]:
        stream = _ProviderOpenAIStream(
            provider=_FakeProvider(resp),
            messages=[],
            tools=None,
            model="deepseek-r1:14b",
            max_tokens=1024,
            temperature=0.0,
            reasoning_effort=None,
            tool_choice=None,
            extra_kwargs={},
        )
        chunks = []
        async for ch in stream:
            chunks.append(ch)
        return chunks

    chunks_len = asyncio.run(_collect_stream(resp_len))
    finish_reasons = [
        ch.choices[0].finish_reason
        for ch in chunks_len
        if getattr(ch, "choices", None) and getattr(ch.choices[0], "finish_reason", None)
    ]
    assert finish_reasons == ["length"]


def test_b12_usage_tracker_reasoning_tokens_and_ratio() -> None:
    tracker = UsageTracker(model="deepseek-reasoner")
    usage_obj = SimpleNamespace(
        prompt_tokens=120,
        completion_tokens=400,
        total_tokens=520,
        completion_tokens_details=SimpleNamespace(reasoning_tokens=300),
    )
    tracker.add_from_response(SimpleNamespace(usage=usage_obj))
    summary = tracker.summary()
    assert summary is not None
    assert summary["reasoning_tokens"] == 300
    assert summary["completion_tokens"] == 400
    assert summary["reasoning_ratio"] == pytest.approx(0.75)

    # Char breakdown fallback when provider omits reasoning_tokens
    tracker_char = UsageTracker()
    tracker_char.add_from_response({"prompt_tokens": 50, "completion_tokens": 100, "total_tokens": 150})
    tracker_char.record_char_breakdown(reasoning_chars=800, content_chars=100, tool_call_chars=100)
    s2 = tracker_char.summary()
    assert s2 is not None
    assert s2["reasoning_tokens"] == 0
    assert s2["reasoning_ratio"] == pytest.approx(0.8)


class _SpyCloseStream:
    """Async stream yielding chunks and recording explicit close() / aclose()."""

    def __init__(self, chunks: list[Any]) -> None:
        self._chunks = list(chunks)
        self._idx = 0
        self.closed = False

    def __aiter__(self) -> "_SpyCloseStream":
        return self

    async def __anext__(self) -> Any:
        if self._idx >= len(self._chunks):
            raise StopAsyncIteration
        ch = self._chunks[self._idx]
        self._idx += 1
        return ch

    async def close(self) -> None:
        self.closed = True


def _make_delta_chunk(*, content: str | None = None, reasoning: str | None = None, finish_reason: str | None = None) -> Any:
    delta = SimpleNamespace(content=content, reasoning_content=reasoning, tool_calls=None)
    choice = SimpleNamespace(delta=delta, finish_reason=finish_reason, provider_specific_fields=None)
    return SimpleNamespace(choices=[choice], usage=None)


class _MinimalPipeline:
    def __init__(self, *, binding: str = "ollama", model: str = "deepseek-r1:14b", max_tokens: int = 8192) -> None:
        self.binding = binding
        self.model = model
        self.base_url = "http://127.0.0.1:11434/v1"
        self.llm_config = SimpleNamespace(binding=binding, model=model, base_url=self.base_url, wire_api="chat", metadata={})
        self.reasoning_effort = "high"
        self.event_source = "chat"
        self.event_stage = "answering"
        self.usage = UsageTracker(model=model)
        self.loop_max_tokens = max_tokens
        self.initial_tool_choice = None
        self.reasoning_budget_recovery = SimpleNamespace(strategy="retry_once", max_tokens=max_tokens)

    @staticmethod
    def _t(key: str, default: str = "", **_kw: Any) -> str:
        return default or key

    @staticmethod
    def _completion_kwargs(*, max_tokens: int, **_kw: Any) -> dict[str, Any]:
        return {"max_tokens": max_tokens, "temperature": 0.0}

    @staticmethod
    async def _guard_context_window(*_args: Any, **_kwargs: Any) -> None:
        return None

    @staticmethod
    def _capability_buffers_visible_output(_ctx: Any) -> bool:
        return True

    @staticmethod
    def _capability_settlement_recovery(_ctx: Any) -> None:
        return None

    @staticmethod
    async def _emit_protocol_fallback_final_response(_stream: Any, _text: str) -> None:
        return None


def test_b2_orphan_think_holdback_and_patch10_streaming_watchdog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B2 + Patch #10: orphan </think> held back; CJK/non-CJK formula triggers warning + abort_for_budget + stream.close()."""
    pipeline = _MinimalPipeline(binding="ollama", model="deepseek-r1:7b", max_tokens=8192)
    ctx = UnifiedContext(session_id="wd_1", user_message="Derive the theorem")
    bus = StreamBus()

    # 8192 max_tokens, heavy_tool (tool_schemas present, defer_visible_output=True):
    # soft_threshold = int(8192 * 0.55) = 4505
    # hard_threshold = min(int(8192 * 0.72), 8192 - 2048) = 5898
    # Orphan CJK reasoning (no opening <think> tag!) held back in InlineThinkFilter._buffer:
    # 7,200 CJK chars -> int(7200 / 1.5) = 4800 >= 4505 (triggers warning)
    # + 2,100 more CJK chars -> int(9300 / 1.5) = 6200 >= 5898 (triggers abort_for_budget + stream.close)
    # + trailing "</think>Final" which must NOT be reached because stream closes on abort!
    chunks = [
        _make_delta_chunk(content="推" * 7200),
        _make_delta_chunk(content="导" * 2100),
        _make_delta_chunk(content="</think>ShouldNotEmit"),
    ]
    spy_stream = _SpyCloseStream(chunks)

    class _FakeClient:
        def __init__(self) -> None:
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self._create)
            )

        async def _create(self, **_kwargs: Any) -> _SpyCloseStream:
            return spy_stream

    loop = AgentLoop(
        pipeline=pipeline,  # type: ignore[arg-type]
        context=ctx,
        stream=bus,
        client=_FakeClient(),
        enabled_tools=[],
        tool_schemas=[{"type": "function", "function": {"name": "submit_visualization", "parameters": {"type": "object", "properties": {}}}}],
    )

    res = asyncio.run(
        loop._call_llm(
            messages=[{"role": "user", "content": "Plot it"}],
            label="Exploring",
            call_kind="agent_loop_round",
            trace_role="explore",
            max_tokens=8192,
            tool_schemas=loop.tool_schemas,
            defer_visible_output=True,
        )
    )
    assert res.aborted_for_budget is True
    assert res.finish_reason == "length"
    assert spy_stream.closed is True
    warn_events = [
        e for e in bus._history
        if isinstance(getattr(e, "metadata", None), dict)
        and e.metadata.get("trace_kind") == "reasoning_budget_warning"
    ]
    assert len(warn_events) == 1
    assert warn_events[0].metadata["est_think_tokens"] >= 4505


def test_tool_call_truncated_after_reasoning_and_protocol_safe_r1_rollback() -> None:
    # 1. Detection helper
    r_bad_json = LLMCallResult(
        text="",
        tool_calls=[{"id": "c1", "name": "submit_visualization", "arguments": '{"visualizer": "svg"'}],
        finish_reason="length",
        reasoning_chars=100,
    )
    assert tool_call_truncated_after_reasoning(r_bad_json, 4096) is True

    r_high_ratio = LLMCallResult(
        text="",
        tool_calls=[{"id": "c2", "name": "submit_visualization", "arguments": {"visualizer": "svg"}}],
        finish_reason="length",
        usage={"completion_tokens": 1000, "reasoning_tokens": 600},
    )
    assert tool_call_truncated_after_reasoning(r_high_ratio, 4096) is True

    r_normal = LLMCallResult(
        text="",
        tool_calls=[{"id": "c3", "name": "submit_visualization", "arguments": {"visualizer": "svg"}}],
        finish_reason="stop",
        usage={"completion_tokens": 200, "reasoning_tokens": 50},
    )
    assert tool_call_truncated_after_reasoning(r_normal, 4096) is False

    # 2. Protocol-safe R1 rollback in AgentLoopHost.continue_truncated()
    pipeline = _MinimalPipeline(binding="deepseek", model="deepseek-reasoner", max_tokens=2048)
    pipeline.reasoning_budget_recovery = SimpleNamespace(
        strategy="increase_output_budget",
        max_tokens=6144,
    )
    ctx = UnifiedContext(session_id="r1_1", user_message="Visualize", language="en")
    bus = StreamBus()

    class _FakeLoop:
        def __init__(self) -> None:
            self.pipeline = pipeline
            self.context = ctx
            self.stream = bus
            self.source = "visualize"
            self.stage = "generating"
            self.tool_schemas: list[dict[str, Any]] = []
            self._answer_review = False
            self._transient_model_messages: list[dict[str, Any]] = []

        async def _discard_deferred_output(self, _r: Any) -> None:
            return None

        async def _release_deferred_output(self, _r: Any) -> None:
            return None

        def _append_loop_instruction(self, msgs: list[dict[str, Any]], text: str) -> None:
            msgs.append({"role": "user", "content": text})

    messages: list[dict[str, Any]] = [{"role": "user", "content": "Draw chart"}]
    state = AgentLoopState(rounds=1)
    host = AgentLoopHost(_FakeLoop(), messages, state, checkpoint_boundary=1)  # type: ignore[arg-type]
    host.round_max_tokens = 2048
    host.result = LLMCallResult(
        text="",
        reasoning_content="long deliberation...",
        tool_calls=[{"id": "c_trunc", "name": "submit_visualization", "arguments": '{"payload": "half'}],
        finish_reason="length",
        reasoning_chars=1500,
    )

    asyncio.run(host.continue_truncated())

    # Exact increase_output_budget max_tokens preserved
    assert host.next_round_max_tokens == 6144
    # Effort downgraded from "high" -> "low" (or lowest non-thinking)
    assert host.next_round_reasoning_effort in {"low", "none", "minimal"}
    assert host._r1_pending_local_slot is True

    # Protocol-safe: NO truncated assistant(tool_calls) and NO fake role=tool in messages!
    assert not any(m.get("role") == "assistant" and m.get("tool_calls") for m in messages)
    assert not any(m.get("role") == "tool" for m in messages)
    # Transient role=user checkpoint <= 400 chars
    checkpoints = [m for m in messages[1:] if m.get("role") == "user"]
    assert len(checkpoints) == 1
    assert len(checkpoints[0]["content"]) <= 400


def test_b3_ollama_native_chat_payload_think_mapping() -> None:
    base_req = {
        "model": "qwen3:8b",
        "messages": [{"role": "user", "content": "hi"}],
        "max_tokens": 512,
    }
    p1 = build_ollama_native_chat_payload({**base_req, "extra_body": {"enable_thinking": False}})
    assert p1["think"] is False

    p2 = build_ollama_native_chat_payload({**base_req, "extra_body": {"enable_thinking": True}})
    assert p2["think"] is True

    p3 = build_ollama_native_chat_payload({**base_req, "extra_body": {"thinking": {"type": "disabled"}}})
    assert p3["think"] is False

    p4 = build_ollama_native_chat_payload({**base_req, "extra_body": {"thinking": {"type": "enabled"}}})
    assert p4["think"] is True

    p5 = build_ollama_native_chat_payload({**base_req, "think": False})
    assert p5["think"] is False


def test_patch20_think_budget_policy_and_query_think_policy_facade() -> None:
    # Facade parity with ThinkBudgetPolicy
    q = "请推导并证明拉格朗日中值定理"
    assert classify_query_think_class(q) == ThinkBudgetPolicy.classify_query_think_class(q) == "derivation_proof"
    assert (
        lowest_non_thinking_effort("dashscope", "qwen3-235b-a22b")
        == ThinkBudgetPolicy.lowest_non_thinking_effort("dashscope", "qwen3-235b-a22b")
    )
    assert (
        resolve_auto_reasoning_effort("第12页公式是什么？", binding="dashscope", model="qwen3-235b-a22b")
        == ThinkBudgetPolicy.resolve_auto_reasoning_effort("第12页公式是什么？", binding="dashscope", model="qwen3-235b-a22b")
    )

    # ThinkBudgetPolicy.resolve_turn_budget contract across structured_json & heavy_tool
    dec_json = ThinkBudgetPolicy.resolve_turn_budget(
        "Extract schema",
        "ollama",
        "qwen3:8b",
        task_mode="structured_json",
        requested_max_tokens=1024,
    )
    assert dec_json.strict_payload_reserve is True
    assert dec_json.payload_reserve == 768

    dec_viz = ThinkBudgetPolicy.resolve_turn_budget(
        "Draw flowchart",
        "ollama",
        "deepseek-r1:7b",
        task_mode="heavy_tool",
        requested_max_tokens=1024,
        visualizer_mode=True,
    )
    assert dec_viz.max_tokens >= 4096
    assert dec_viz.payload_reserve == 3072
    assert dec_viz.soft_ratio == 0.55 and dec_viz.hard_ratio == 0.72


def test_watchdog_16k_ascii_orphan_holdback_and_loop_host_usage_none() -> None:
    """Challenges 2 & 3: 16k ASCII orphan-</think> aborts cleanly; AgentLoopHost handles usage=None."""
    # Challenge 2: max_tokens=16000 pure-ASCII orphan-</think> stream
    pipeline = _MinimalPipeline(binding="ollama", model="deepseek-r1:7b", max_tokens=16000)
    ctx = UnifiedContext(session_id="wd_16k", user_message="Derive it")
    bus = StreamBus()
    chunks = [_make_delta_chunk(content="a" * 1000) for _ in range(45)]
    spy_stream = _SpyCloseStream(chunks)

    class _FakeClient:
        def __init__(self) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        async def _create(self, **_kwargs: Any) -> _SpyCloseStream:
            return spy_stream

    loop = AgentLoop(
        pipeline=pipeline,  # type: ignore[arg-type]
        context=ctx,
        stream=bus,
        client=_FakeClient(),
        enabled_tools=[],
        tool_schemas=[{"type": "function", "function": {"name": "submit_visualization", "parameters": {"type": "object", "properties": {}}}}],
    )
    res = asyncio.run(
        loop._call_llm(
            messages=[{"role": "user", "content": "Plot"}],
            label="Exploring",
            call_kind="agent_loop_round",
            trace_role="explore",
            max_tokens=16000,
            tool_schemas=loop.tool_schemas,
            defer_visible_output=True,
        )
    )
    assert res.aborted_for_budget is True
    assert res.finish_reason == "length"
    assert res.visible_text == ""
    assert spy_stream.closed is True

    # Challenge 3: AgentLoopHost.continue_truncated() & raise_reasoning_budget() when pipeline.usage is None
    pipeline_no_usage = _MinimalPipeline(binding="deepseek", model="deepseek-reasoner", max_tokens=2048)
    pipeline_no_usage.usage = None  # type: ignore[assignment]
    pipeline_no_usage.reasoning_budget_recovery = SimpleNamespace(strategy="retry_once", max_tokens=4096)

    class _FakeLoopNoUsage:
        def __init__(self) -> None:
            self.pipeline = pipeline_no_usage
            self.context = UnifiedContext(session_id="r1_none", user_message="Viz", language="en")
            self.stream = StreamBus()
            self.source = "visualize"
            self.stage = "generating"
            self.tool_schemas: list[dict[str, Any]] = []
            self._answer_review = False
            self._transient_model_messages: list[dict[str, Any]] = []

        async def _discard_deferred_output(self, _r: Any) -> None:
            return None

        async def _release_deferred_output(self, _r: Any) -> None:
            return None

        def _append_loop_instruction(self, msgs: list[dict[str, Any]], text: str) -> None:
            msgs.append({"role": "user", "content": text})

    host = AgentLoopHost(
        _FakeLoopNoUsage(),  # type: ignore[arg-type]
        [{"role": "user", "content": "Go"}],
        AgentLoopState(rounds=1),
        checkpoint_boundary=1,
    )
    host.round_max_tokens = 2048
    host.result = LLMCallResult(
        text="",
        reasoning_content="thinking...",
        tool_calls=[{"id": "c1", "name": "submit_visualization", "arguments": '{"a":'}],
        finish_reason="length",
        reasoning_chars=1200,
    )
    asyncio.run(host.continue_truncated())
    assert host._r1_pending_local_slot is True

    from deeptutor.services.llm import LLMReasoningBudgetExhausted

    with pytest.raises(LLMReasoningBudgetExhausted) as exc_info:
        asyncio.run(host.raise_reasoning_budget())
    assert exc_info.value.diagnostics["usage"] == {}


def test_inline_think_filter_disable_orphan_holdback_and_agent_loop_streaming_ttft() -> None:
    """Task 1 regression: native-channel cloud/local reasoning models stream visible tokens immediately."""
    from deeptutor.runtime.agentic.think_stream import InlineThinkFilter

    # 1. InlineThinkFilter.disable_orphan_holdback releases buffered content immediately,
    # while respecting partial-tag holdback and preserving orphan </think> recovery when not disabled.
    flt = InlineThinkFilter(orphan_close_holdback=24_000)
    assert flt.feed("First chunk ") == []
    assert flt.feed("with trailing <thi") == []
    released = flt.disable_orphan_holdback()
    assert released == [("content", "First chunk with trailing ")]
    # Subsequent chunks stream immediately without waiting for EOF.
    assert flt.feed("nk>secret</think>Visible") == [
        ("thinking", "secret"),
        ("content", "Visible"),
    ]
    assert flt.flush() == []

    # When already inside an explicit <think> block with a buffered partial tag,
    # disable_orphan_holdback must NOT leak thinking as content.
    flt_in = InlineThinkFilter(orphan_close_holdback=24_000)
    assert flt_in.feed("<think>private</thi") == [("thinking", "private")]
    assert flt_in.disable_orphan_holdback() == []
    assert flt_in.feed("nk>Answer") == [("content", "Answer")]

    # When disable_orphan_holdback is NOT called (local Ollama prefill), orphan </think> still recovers.
    flt_local = InlineThinkFilter(orphan_close_holdback=24_000)
    assert flt_local.feed("hidden chain of thought") == []
    assert flt_local.feed("</think>Real answer") == [
        ("thinking", "hidden chain of thought"),
        ("content", "Real answer"),
    ]

    # 2. AgentLoop streams visible chunks immediately (not dumped in 1 EOF chunk) for:
    # (a) cloud deepseek-ai/DeepSeek-V4.1-Flash with tools
    # (b) local ollama deepseek-r1:14b when native delta.reasoning_content arrives first
    for binding, model, base_url in (
        ("siliconflow", "deepseek-ai/DeepSeek-V4.1-Flash", "https://api.siliconflow.cn/v1"),
        ("gemini", "gemini-4-neon", "https://generativelanguage.googleapis.com/v1beta"),
        ("ollama", "deepseek-r1:14b", "http://127.0.0.1:11434/v1"),
    ):
        pipeline = _MinimalPipeline(binding=binding, model=model, max_tokens=8192)
        pipeline.base_url = base_url
        pipeline.llm_config = SimpleNamespace(
            binding=binding, model=model, base_url=base_url, wire_api="chat", metadata={}
        )
        ctx = UnifiedContext(session_id=f"stream_{binding}", user_message="Explain Euler's formula")
        bus = StreamBus()
        content_chars_seen_at_chunk: list[int] = []

        class _ProgressiveStream:
            def __init__(self) -> None:
                self._items = [
                    _make_delta_chunk(reasoning="Plan: state Euler's identity cleanly."),
                    _make_delta_chunk(content="Chunk one. "),
                    _make_delta_chunk(content="Chunk two. "),
                    _make_delta_chunk(content="Chunk three.", finish_reason="stop"),
                ]
                self._idx = 0

            def __aiter__(self) -> "_ProgressiveStream":
                return self

            async def __anext__(self) -> Any:
                # Observe how many visible content chars were ALREADY emitted before yielding next chunk.
                bus.flush()
                content_chars_seen_at_chunk.append(
                    sum(
                        len(getattr(ev, "content", "") or "")
                        for ev in bus._history
                        if getattr(ev, "type", "") == "content"
                    )
                )
                if self._idx >= len(self._items):
                    raise StopAsyncIteration
                item = self._items[self._idx]
                self._idx += 1
                return item

            async def close(self) -> None:
                return None

        class _Client:
            def __init__(self) -> None:
                self.chat = SimpleNamespace(
                    completions=SimpleNamespace(create=self._create)
                )

            async def _create(self, **_kwargs: Any) -> _ProgressiveStream:
                return _ProgressiveStream()

        loop = AgentLoop(
            pipeline=pipeline,  # type: ignore[arg-type]
            context=ctx,
            stream=bus,
            client=_Client(),
            enabled_tools=[],
            tool_schemas=[
                {
                    "type": "function",
                    "function": {
                        "name": "rag",
                        "parameters": {"type": "object", "properties": {}},
                    },
                }
            ],
        )
        res = asyncio.run(
            loop._call_llm(
                messages=[{"role": "user", "content": "Explain Euler's formula"}],
                label="Answering",
                call_kind="agent_loop_round",
                trace_role="answer",
                max_tokens=8192,
                tool_schemas=loop.tool_schemas,
                defer_visible_output=False,
            )
        )
        assert res.visible_text == "Chunk one. Chunk two. Chunk three."
        # Before chunk index 2 ("Chunk two. ") was even pulled from the stream,
        # "Chunk one. " MUST already have been emitted to the live stream bus!
        assert content_chars_seen_at_chunk[2] >= len("Chunk one. "), (
            f"Streaming blackout detected for {binding}/{model}: {content_chars_seen_at_chunk}"
        )
        assert content_chars_seen_at_chunk[3] >= len("Chunk one. Chunk two. "), (
            f"Streaming chunks stalled for {binding}/{model}: {content_chars_seen_at_chunk}"
        )
