"""W3 tests: Gemini reasoning token attribution, cold-start implicit cache, and prefix stability."""

from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace as NS

import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.core.context import UnifiedContext
from deeptutor.services.llm import metrics
from deeptutor.services.llm.request_cache import compare_requests, fingerprint_request
from deeptutor.services.llm.usage_frame import (
    supports_implicit_prompt_cache,
    usage_breakdown,
)


def test_gemini_thoughts_and_cached_content_keys() -> None:
    assert usage_breakdown(
        {
            "prompt_tokens": 1200,
            "completion_tokens": 300,
            "total_tokens": 2100,
            "thoughts_token_count": 600,
            "cached_content_token_count": 400,
        }
    ) == {
        "prompt_tokens": 1200,
        "completion_tokens": 300,
        "total_tokens": 2100,
        "cache_read_input_tokens": 400,
        "reasoning_tokens": 600,
    }

    native_gemini = {
        "promptTokenCount": 25079,
        "candidatesTokenCount": 490,
        "thoughtsTokenCount": 1443,
        "totalTokenCount": 27012,
        "cachedContentTokenCount": 20000,
    }
    assert usage_breakdown(native_gemini) == {
        "prompt_tokens": 25079,
        "completion_tokens": 490,
        "total_tokens": 27012,
        "cache_read_input_tokens": 20000,
        "reasoning_tokens": 1443,
    }

    attrs_gemini = NS(
        prompt_tokens=1000,
        completion_tokens=200,
        total_tokens=1500,
        thoughtsTokenCount=300,
        cachedContentTokenCount=500,
    )
    assert usage_breakdown(attrs_gemini) == {
        "prompt_tokens": 1000,
        "completion_tokens": 200,
        "total_tokens": 1500,
        "cache_read_input_tokens": 500,
        "reasoning_tokens": 300,
    }


def test_total_tokens_remainder_attributed_to_reasoning_tokens() -> None:
    # Gemini OpenAI-compat responses often omit reasoning details while total > prompt + completion.
    result = usage_breakdown(
        {
            "prompt_tokens": 25079,
            "completion_tokens": 490,
            "total_tokens": 27012,
        }
    )
    assert result == {
        "prompt_tokens": 25079,
        "completion_tokens": 490,
        "total_tokens": 27012,
        "reasoning_tokens": 1443,
    }

    # Equal or smaller totals must not fabricate negative/zero reasoning_tokens.
    no_gap = usage_breakdown({"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})
    assert "reasoning_tokens" not in no_gap
    smaller = usage_breakdown({"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 110})
    assert "reasoning_tokens" not in smaller


def test_supports_implicit_prompt_cache_matrix() -> None:
    assert supports_implicit_prompt_cache(channel="gemini", model="gemini-2.5-flash") is True
    assert supports_implicit_prompt_cache(provider="gemini", model="gemini-2.5-pro") is True
    assert supports_implicit_prompt_cache(model="gemini-3-flash-preview") is True
    assert supports_implicit_prompt_cache(provider="gemini", model="models/gemini-4-hydrogen") is True
    assert supports_implicit_prompt_cache(model="gemini-4-pro") is True
    assert supports_implicit_prompt_cache(model="gemini-5-flash") is True
    assert supports_implicit_prompt_cache(model="google/gemini-2.5-pro") is True
    assert supports_implicit_prompt_cache(channel="gemini", model="") is True

    assert supports_implicit_prompt_cache(channel="gemini", model="gemini-1.5-pro") is False
    assert supports_implicit_prompt_cache(channel="gemini", model="gemini-2.0-flash") is False
    assert supports_implicit_prompt_cache(channel="gemini", model="gemini-embedding-001") is False
    assert (
        supports_implicit_prompt_cache(channel="gemini", model="gemini-2.5-flash-preview-tts")
        is False
    )
    assert supports_implicit_prompt_cache(channel="gemini", model="models/gemini-4-tts") is False
    assert supports_implicit_prompt_cache(provider="openai", model="gpt-4o") is False
    assert supports_implicit_prompt_cache(provider="deepseek", model="deepseek-chat") is False
    assert supports_implicit_prompt_cache() is False


def test_implicit_cache_cold_start_distinguished_from_unsupported() -> None:
    payload = {"prompt_tokens": 25079, "completion_tokens": 490, "total_tokens": 27012}

    unsupported = usage_breakdown(payload, implicit_cache_supported=False)
    assert "cache_read_input_tokens" not in unsupported

    cold_start = usage_breakdown(payload, implicit_cache_supported=True)
    assert cold_start["cache_read_input_tokens"] == 0
    assert cold_start["reasoning_tokens"] == 1443


@pytest.mark.asyncio
async def test_call_measurement_wires_gemini_reasoning_and_cold_start_cache() -> None:
    gemini_collector = metrics.TurnUsage()
    token = metrics.current_usage.set(gemini_collector)
    try:
        async def chunks():
            yield NS(
                model="gemini-2.5-flash",
                choices=[NS(index=0, finish_reason="stop", delta=NS(content="ok"))],
                usage={"prompt_tokens": 25079, "completion_tokens": 490, "total_tokens": 27012},
            )

        async def create(**_kwargs):
            return chunks()

        client = NS(chat=NS(completions=NS(create=create)))
        metrics.instrument_client(client, model="gemini-2.5-flash", provider="gemini")
        stream = await client.chat.completions.create(stream=True)
        async for _ in stream:
            pass
    finally:
        metrics.current_usage.reset(token)

    summary = gemini_collector.summary()
    assert summary is not None
    assert summary["reasoning_tokens"] == 1443
    assert summary["cache_reported_calls"] == 1
    assert summary["cache_read_input_tokens"] == 0
    assert summary["cache_hit_rate"] == 0.0

    # Non-Gemini provider without cached_tokens stays unreported (cache_hit_rate is None).
    other_collector = metrics.TurnUsage()
    token = metrics.current_usage.set(other_collector)
    try:
        metrics.CallMeasurement(model="gpt-4o", provider="openai").finish(
            NS(usage={"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100})
        )
    finally:
        metrics.current_usage.reset(token)

    other_summary = other_collector.summary()
    assert other_summary is not None
    assert other_summary["cache_reported_calls"] == 0
    assert other_summary["cache_hit_rate"] is None


def test_multiturn_chat_prompt_prefix_places_static_head_before_runtime_and_rag(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    pipeline = AgenticChatPipeline(language="en")
    core_tools = sorted(["ask_user", "load_tools", "read_source"])
    tools = [
        {"type": "function", "function": {"name": name, "parameters": {"type": "object"}}}
        for name in core_tools
    ]

    ctx1 = UnifiedContext(session_id="chat-prefix-1", user_message="Explain derivatives.")
    stable1 = pipeline._build_system_prompt(core_tools, ctx1)
    snap1 = deepcopy(pipeline._runtime_snapshots)
    user1 = pipeline._prompt_assembler.user_message(context=ctx1, kb_seed="RAG chunk A")

    ctx2 = UnifiedContext(session_id="chat-prefix-1", user_message="Give an example.")
    stable2 = pipeline._build_system_prompt(core_tools, ctx2)
    snap2 = deepcopy(pipeline._runtime_snapshots)
    user2 = pipeline._prompt_assembler.user_message(context=ctx2, kb_seed="RAG chunk B")

    assert stable1 == stable2
    assert snap1["runtime_context"] == snap2["runtime_context"]
    assert "RAG chunk" not in stable1
    assert user1.endswith("RAG chunk A") and user2.endswith("RAG chunk B")

    # Simulate Turn 1 and Turn 2 messages as assembled by AgenticLoopPipeline.
    req1 = {
        "messages": [
            {"role": "system", "content": stable1},
            {"role": "user", "content": snap1["runtime_context"]},
            {"role": "user", "content": user1},
        ],
        "tools": tools,
    }
    req2 = {
        "messages": [
            {"role": "system", "content": stable2},
            {"role": "user", "content": snap1["runtime_context"]},
            {"role": "user", "content": user1},
            {"role": "assistant", "content": "A derivative measures instantaneous rate of change."},
            {"role": "user", "content": user2},
        ],
        "tools": tools,
    }
    fp1 = fingerprint_request(req1["messages"], req1["tools"], {"provider": "gemini", "model": "gemini-2.5-flash"})
    fp2 = fingerprint_request(req2["messages"], req2["tools"], {"provider": "gemini", "model": "gemini-2.5-flash"})
    report = compare_requests(fp1, fp2)
    assert report["first_change"] == "append"
    assert report["shared_prefix_messages"] == 3


def test_gemini4_cold_start_and_nested_cache_and_context_window() -> None:
    from deeptutor.services.llm.context_window import known_context_window

    # 1. Context window for Gemini 4.x must not fall back to 64k.
    assert known_context_window("models/gemini-4-hydrogen") == 1_048_576
    assert known_context_window("gemini-2.5-computer-use-preview-10-2025") == 131_072
    assert known_context_window("gemini-4-embedding-001") is None

    # 2. Nested camelCase & extra_content.google.usageMetadata cache fields parse cleanly.
    nested_extra = usage_breakdown(
        {
            "prompt_tokens": 14123,
            "completion_tokens": 1096,
            "total_tokens": 16662,
            "extra_content": {"google": {"usageMetadata": {"cachedContentTokenCount": 11000}}},
        },
        implicit_cache_supported=True,
    )
    assert nested_extra["cache_read_input_tokens"] == 11000
    assert nested_extra["reasoning_tokens"] == 1443

    # 3. Turn 1 cold start on models/gemini-4-hydrogen reports 0% cold start instead of None/unsupported.
    collector = metrics.TurnUsage()
    token = metrics.current_usage.set(collector)
    try:
        metrics.CallMeasurement(model="models/gemini-4-hydrogen", provider="gemini").finish(
            NS(usage={"prompt_tokens": 14123, "completion_tokens": 1096, "total_tokens": 16662})
        )
    finally:
        metrics.current_usage.reset(token)

    summary = collector.summary()
    assert summary is not None
    assert summary["cache_reported_calls"] == 1
    assert summary["cache_read_input_tokens"] == 0
    assert summary["cache_hit_rate"] == 0.0
    assert summary["reasoning_tokens"] == 1443
