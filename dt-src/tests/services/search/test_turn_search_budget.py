"""One turn, multiple model rounds and providers, no live requests."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from deeptutor.core.context import UnifiedContext
from deeptutor.core.tool_protocol import ToolResult
from deeptutor.runtime.agentic.tool_dispatch import dispatch_tool_calls
from deeptutor.runtime.stream_bus import StreamBus
from deeptutor.services import search
from deeptutor.services.config.provider_runtime import ResolvedSearchConfig
from deeptutor.services.search.turn import _search_key, execute_turn_search
from deeptutor.services.search.types import WebSearchResponse
from deeptutor.tools.builtin import WebSearchTool


class Registry:
    def get(self, name):
        assert name == "web_search"
        return WebSearchTool()

    async def execute(self, name, **kwargs):
        return await self.get(name).execute(**kwargs)


async def dispatch(ctx, queries, iteration):
    return await dispatch_tool_calls(
        tool_calls=[{"name": "web_search", "id": f"call-{iteration}-{idx}",
                     "arguments": json.dumps({"query": q})} for idx, q in enumerate(queries)],
        context=ctx, registry=Registry(), stream=StreamBus(),
        source="chat", stage="exploring", iteration_index=iteration,
    )


@pytest.mark.asyncio
async def test_concurrent_variants_across_rounds_and_provider_fallback(monkeypatch):
    ctx = UnifiedContext(language="en")
    seen = []
    cfg = ResolvedSearchConfig(provider="duckduckgo", requested_provider="duckduckgo", max_results=5)
    monkeypatch.setattr(search, "_get_web_search_config", lambda: {"enabled": True})
    monkeypatch.setattr(search, "_get_source_filter_settings", lambda: {})
    monkeypatch.setattr(search, "resolve_search_runtime_config", lambda: cfg)
    monkeypatch.setattr(search, "search_fallback_candidates", lambda _: ["fallback"])
    monkeypatch.setattr(search, "_credentials_for", lambda *a: ("", ""))
    monkeypatch.setattr(search, "filter_web_search_response", lambda response, **kw: response)

    def provider(name, query, options):
        seen.append((name, query))
        if name == "duckduckgo":
            raise TimeoutError("mock")
        return WebSearchResponse(query=query, answer="verified",
                                 provider=name, citations=[], search_results=[]), True

    monkeypatch.setattr(search, "_run_provider", provider)
    first = await dispatch(ctx, [
        "Linear Maps", "Linear Maps", " linear  maps？", "linear maps?",
        "second query", "third query", "fourth query",
    ], 1)
    assert [m["tool_call_id"] for m in first.tool_messages] == [f"call-1-{i}" for i in range(7)]
    assert all("verified" in m["content"] for m in first.tool_messages[:6])
    assert "budget exhausted" in first.tool_messages[-1]["content"]
    # A provider answer with no evidence is deliberately not cached across rounds.
    assert not ctx.extension("web_search")["results"]
    assert ctx.extension("web_search")["counts"] == {
        "requested": 7, "deduplicated": 3, "executed": 3, "provider_attempts": 6,
    }
    assert len(seen) == 6

    # External evidence taints the next round. Even an approved follow-up
    # must share this turn's budget and replace only its own pending message.
    from tests.agents.chat.test_kb_seed_context import _make_pipeline, _ScriptedChatClient

    followup = await dispatch(ctx, ["fresh query"], 2)
    assert followup.pause and len(seen) == 6
    question = followup.pause_payload["ask_user"]["questions"][0]
    ctx.runtime.wait_for_user_reply = AsyncMock(return_value={
        "answers": [{"questionId": question["id"], "text": "Approve once"}],
    })
    pipeline = _make_pipeline(monkeypatch, Registry(), _ScriptedChatClient([]))
    assert await pipeline._await_user_reply_and_resolve(
        context=ctx, stream=StreamBus(), dispatch=followup,
    )
    assert len(followup.tool_messages) == 1 and followup.tool_messages[0]["tool_call_id"] == "call-2-0"
    assert "budget exhausted" in followup.tool_messages[0]["content"]
    assert ctx.extension("web_search")["counts"]["requested"] == 8 and len(seen) == 6


@pytest.mark.asyncio
async def test_successful_search_reused_with_copies_and_scope_isolation():
    ctx = UnifiedContext(config_overrides={"web_search_turn_budget": 1})
    execute = AsyncMock(return_value=ToolResult(content="answer", sources=[{"url": "doc"}]))
    result = await execute_turn_search(ctx, {"query": "flow rate?"}, execute)
    result.sources[0]["url"] = "changed"
    cached = await execute_turn_search(ctx, {"query": "flow   rate？"}, execute)
    assert cached.sources == [{"url": "doc"}] and cached.metadata["search_reused"]
    blocked = await execute_turn_search(ctx, {"query": "new query"}, execute)
    assert blocked.metadata["search_budget_exhausted"] and execute.await_count == 1
    ctx.active_capability = "deep_research"
    assert (await execute_turn_search(ctx, {"query": "new query"}, execute)).success
    assert (await execute_turn_search(UnifiedContext(), {"query": "flow rate"}, execute)).success
    assert execute.await_count == 3


@pytest.mark.asyncio
async def test_failure_retries_do_not_consume_another_distinct_slot():
    ctx = UnifiedContext(config_overrides={"web_search_turn_budget": 1})
    execute = AsyncMock(side_effect=[RuntimeError("transient"), ToolResult(content="ok")])
    with pytest.raises(RuntimeError):
        await execute_turn_search(ctx, {"query": "weather"}, execute)
    assert not ctx.extension("web_search")["pending"]
    assert (await execute_turn_search(ctx, {"query": "weather"}, execute)).success
    assert execute.await_count == 2


@pytest.mark.asyncio
async def test_waiting_duplicate_can_be_cancelled_independently():
    ctx = UnifiedContext()
    started = asyncio.Event()
    release = asyncio.Event()

    async def once():
        started.set()
        await release.wait()
        return ToolResult(content="done")

    first = asyncio.create_task(execute_turn_search(ctx, {"query": "term"}, once))
    await started.wait()
    duplicate = asyncio.create_task(execute_turn_search(ctx, {"query": "term?"}, once))
    await asyncio.sleep(0)
    duplicate.cancel()
    with pytest.raises(asyncio.CancelledError):
        await duplicate
    release.set()
    assert (await first).content == "done" and not ctx.extension("web_search")["pending"]


@pytest.mark.parametrize(("left", "right"), [
    ({"query": '"A  B"'}, {"query": '"A B"'}),
    ({"query": "not positive"}, {"query": "positive"}),
    ({"query": "2024"}, {"query": "2025"}),
    ({"language": "zh"}, {"language": "en"}),
    ({"time_range": "day"}, {"time_range": "month"}),
    ({"include_domains": ["a.test"]}, {"include_domains": ["b.test"]}),
    ({"region": "east"}, {"region": "west"}),
])
def test_search_constraints_remain_distinct(left, right):
    base = {"query": "term"}
    assert _search_key({**base, **left}, "zh") != _search_key({**base, **right}, "zh")


def test_search_keys_preserve_numbers_and_ignore_domain_order():
    first = {"query": "Weather  2025?", "include_domains": ["b.test", "a.test"]}
    second = {"query": "weather 2025", "include_domains": ["A.test", "b.test"]}
    assert _search_key(first, "en") == _search_key(second, "en")


@pytest.mark.asyncio
async def test_invalid_query_uses_no_budget_or_provider():
    ctx = UnifiedContext(language="zh", config_overrides={"web_search_turn_budget": 0})
    tool = WebSearchTool()
    blank = await execute_turn_search(ctx, {"query": " "}, lambda: tool.execute(query=" "))
    assert not blank.success
    blocked = await execute_turn_search(ctx, {"query": "有效问题"}, lambda: tool.execute(query="有效问题"))
    assert "预算" in blocked.content
    assert ctx.extension("web_search")["counts"]["executed"] == 0
