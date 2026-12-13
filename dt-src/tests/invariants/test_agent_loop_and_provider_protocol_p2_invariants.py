"""P2-A — observable dispatch, budget and provider boundaries (no live model)."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.dsml_tool_calls import DSMLStreamFilter, extract_dsml_tool_calls
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.agentic.tool_dispatch import dispatch_tool_calls
from deeptutor.runtime.stream_bus import StreamBus
from tests.agents.chat.test_agent_loop import (
    _answer_text,
    _isolated_runtime,  # noqa: F401
    _llm_chunk,
    _Registry,
    _run,
    _ScriptedChatClient,
)


def _pipeline(monkeypatch, client, registry):
    pipeline = AgenticChatPipeline(language="en")
    pipeline.registry = registry
    monkeypatch.setattr(pipeline, "_compose_enabled_tools", lambda _: ["web_search"])
    monkeypatch.setattr(pipeline, "_build_openai_client", lambda: client)
    return pipeline


def _qwen(args):
    return "<tool_call>" + json.dumps({"name": "web_search", "arguments": args}) + "</tool_call>"


def test_a02_all_splits_match_source_spans_and_do_not_promote_nested_markup():
    note = 'a\\"</tool_call>b<function=phantom>{}</function>'
    parts = [
        '<function=first>{"note":"</function>"}</function>',
        _qwen(json.dumps({"nested": [{"note": note}]})),
        '<invoke name="last"></invoke>',
    ]
    raw = "Before.\n" + "".join(parts) + "\nAfter."
    calls, clean = extract_dsml_tool_calls(raw)
    assert clean == "Before.\n\nAfter."
    assert [c["name"] for c in calls] == ["first", "web_search", "last"]
    assert [c["id"] for c in calls] == ["llama_fn_0", "qwen_tc_1", "dsml_2"]
    assert json.loads(calls[1]["arguments"]) == {"nested": [{"note": note}]}
    for split in range(len(raw) + 1):
        lexer = DSMLStreamFilter()
        assert lexer.feed(raw[:split]) + lexer.feed(raw[split:]) + lexer.flush() == clean
        assert [raw[a:b] for a, b in lexer.spans] == parts
        assert lexer.calls == calls


@pytest.mark.parametrize("bad", ['{"a":', "", "[]", None, 0, False, []])
@pytest.mark.asyncio
async def test_a02_invalid_arguments_cannot_execute_defaults_or_shadow_empty_object(bad):
    assert extract_dsml_tool_calls(_qwen(bad))[0] == []
    assert extract_dsml_tool_calls(_qwen({}))[0][0]["arguments"] == "{}"
    registry = _Registry()
    bound = []
    bus = StreamBus()
    outcome = await dispatch_tool_calls(
        tool_calls=[
            {"id": "bad", "name": "optional", "arguments": bad},
            {"id": "ok", "name": "optional", "arguments": "{}"},
        ],
        context=UnifiedContext(),
        source="chat",
        stage="responding",
        iteration_index=0,
        stream=bus,
        registry=registry,
        kwarg_augmenter=lambda _, args, ctx: bound.append(args) or args,
    )
    await bus.close()
    assert bound == [{}]
    assert len(registry.executed) == 1
    assert [m["tool_call_id"] for m in outcome.tool_messages] == ["bad", "ok"]
    assert "complete JSON object" in outcome.tool_messages[0]["content"]
    assert outcome.tool_metadata_by_id["bad"]["error"] == "invalid_tool_arguments"


@pytest.mark.asyncio
async def test_a02_invalid_text_call_can_be_corrected_without_leaking_markup(monkeypatch):
    raw = _qwen('{"query":')
    client = _ScriptedChatClient(
        [
            [_llm_chunk(content=c) for c in raw],
            [_llm_chunk(content=_qwen({"query": "fixed"}))],
            [_llm_chunk(content="Done.")],
        ]
    )
    registry = _Registry()
    events = await _run(
        _pipeline(monkeypatch, client, registry), UnifiedContext(user_message="Find")
    )
    assert "complete JSON object" in str(client.calls[1]["messages"])
    assert [entry["kwargs"]["query"] for entry in registry.executed] == ["fixed"]
    assert _answer_text(events) == "Done."


def _tool(call_id, name="read_material", **args):
    return {"id": call_id, "name": name, "arguments": json.dumps(args)}


@pytest.mark.asyncio
async def test_a04_first_page_timeout_allows_page_twelve_without_reprobing(monkeypatch, tmp_path):
    from deeptutor.reading import ReadingStore, scanned_page_bridge
    from tests.reading.test_scanned_pdf_adaptive_bridge import _make_scanned_pdf

    material = ReadingStore().ingest(_make_scanned_pdf(tmp_path / "book.pdf", pages=12))
    seen = []

    async def probe(path, page, **kwargs):
        seen.append((page, kwargs.get("allow_vlm", True)))
        if page == 1:
            return "", "temporary_failure"
        return "Page twelve contains the Pythagorean theorem and its proof.", "rapidocr"

    monkeypatch.setattr(scanned_page_bridge, "_recognize_single_page", probe)
    client = _ScriptedChatClient(
        [
            [_llm_chunk(tool_calls=[_tool("s", "search_material", query="pythagoras")])],
            [
                _llm_chunk(
                    tool_calls=[
                        _tool("again", locators="1"),
                        _tool("fresh", locators="12"),
                        _tool("dup", locators="12-12"),
                        _tool("other", "material_outline"),
                    ]
                )
            ],
            [_llm_chunk(content="Found the proof.")],
        ]
    )
    pipeline = AgenticChatPipeline(language="en")
    monkeypatch.setattr(pipeline, "_build_openai_client", lambda: client)
    monkeypatch.setattr(
        pipeline,
        "_compose_enabled_tools",
        lambda _: ["search_material", "read_material", "material_outline"],
    )
    context = UnifiedContext(
        user_message="Find the proof",
        language="en",
        active_capability="immersive_reading",
        metadata={"reading_material_id": material.material_id},
    )
    await _run(pipeline, context)
    assert seen == [(1, False), (12, True)]
    assert client.call_count == 3
    receipts = [m for m in client.calls[2]["messages"] if m["role"] == "tool"]
    assert [r["tool_call_id"] for r in receipts] == ["s", "again", "fresh", "dup", "other"]
    assert "Pythagorean" in receipts[2]["content"]
    assert all("not repeated" in receipts[i]["content"] for i in (1, 3))


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["short", "unavailable", "miss", "revision", "switch", "inbox"])
async def test_a04_repeated_lookups_are_decided_individually_in_mixed_batches(monkeypatch, mode):
    from deeptutor.agents.loop.agent_loop import AgentLoop
    from deeptutor.core.tool_protocol import ToolResult

    ctx = UnifiedContext(user_message="Check the material.", language="en")
    binding = {"material_id": "m", "material_revision": 1}
    ctx.extension("reading")["tool_binding"] = binding
    inbox = []
    ctx.runtime.drain_user_inputs = lambda: [inbox.pop()] if inbox else []
    if mode == "short":
        ctx.extension("reading")["short_lookup"] = "m"

    class Tools(_Registry):
        def get(self, name):
            from deeptutor.capabilities.reading.tools import ReadMaterialTool

            return ReadMaterialTool() if name == "read_material" else None

        async def execute(self, name, **kwargs):
            self.executed.append(name)
            if mode == "inbox" and name == "search_material":
                inbox.append({"command_id": "new", "content": "Also read page 12."})
            return ToolResult(
                content="Receipt",
                metadata={
                    "material_id": "m",
                    "material_revision": 1,
                    "hits": [],
                    "no_further_page_reads": mode not in {"short", "miss"},
                },
            )

    tools = Tools()
    client = _ScriptedChatClient(
        [
            [_llm_chunk(tool_calls=[_tool("s", "search_material", query="abc")])],
            [
                _llm_chunk(
                    tool_calls=[
                        _tool("p", locators="12"),
                        _tool("x", "list_notebook"),
                    ]
                )
            ],
            [_llm_chunk(content="Answer.")],
        ]
    )
    pipeline = _pipeline(monkeypatch, client, tools)
    loop = AgentLoop(
        pipeline=pipeline,
        context=ctx,
        stream=StreamBus(),
        client=client,
        enabled_tools=["search_material", "read_material", "list_notebook"],
        tool_schemas=tools.build_openai_schemas([]),
    )
    original = loop._call_llm

    async def call(**kwargs):
        result = await original(**kwargs)
        if client.call_count == 2:
            if mode == "revision":
                binding["material_revision"] += 1
            elif mode == "switch":
                binding["material_id"] = "other"
        return result

    monkeypatch.setattr(loop, "_call_llm", call)
    await loop.run()
    assert ("read_material" in tools.executed) == (mode not in {"short", "unavailable"})
    assert "list_notebook" in tools.executed
    receipts = [m for m in client.calls[2]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in receipts] == ["s", "p", "x"]


def _loop(monkeypatch, scripts):
    from deeptutor.agents.loop.agent_loop import AgentLoop

    client = _ScriptedChatClient(scripts)
    pipeline = _pipeline(monkeypatch, client, _Registry())
    return AgentLoop(
        pipeline=pipeline,
        context=UnifiedContext(user_message="Question", language="en"),
        stream=StreamBus(),
        client=client,
        enabled_tools=[],
        tool_schemas=None,
    )


async def _request(loop, messages, *, tools=None, max_tokens=1024):
    return await loop._call_llm(
        messages=messages,
        label="Answer",
        call_kind="agent_loop_round",
        trace_role="response",
        max_tokens=max_tokens,
        tool_schemas=tools,
    )


@pytest.mark.asyncio
async def test_a08_exact_output_reservation_projected_pixels_tools_and_local_rejection(monkeypatch):
    from deeptutor.services.session.context_builder import RequestContextExceeded

    loop = _loop(monkeypatch, [[_llm_chunk(content="ok")], [_llm_chunk(content="ok")]])
    pipeline = loop.pipeline
    tools = _Registry().build_openai_schemas([])
    messages = [
        {"role": "system", "content": "Use only selected textbook T17, pages 4 to 8."},
        {"role": "user", "content": "Explain the proof."},
    ]
    image = {"type": "image_url", "image_url": {"url": "https://example.invalid/page"}}
    final = [*messages, {"role": "user", "content": [image]}]
    monkeypatch.setattr(pipeline, "project_model_request", lambda _: final, raising=False)
    cost = pipeline._estimate_messages_tokens(final) + pipeline._tool_schema_tokens(tools)
    assert cost > 4096
    pipeline.llm_config.context_window = cost + 1024
    await _request(loop, messages, tools=tools)
    pipeline.llm_config.context_window -= 1
    await _request(loop, messages, tools=tools)
    assert [r["max_tokens"] for r in loop.client.calls] == [1024, 1023]
    assert loop.client.calls[0]["messages"] == final
    pipeline.llm_config.metadata = {"effective_num_ctx": cost - 1}
    with pytest.raises(RequestContextExceeded, match="context window"):
        await _request(loop, messages, tools=tools)
    assert loop.client.call_count == 2
    assert "only selected textbook" in messages[0]["content"]


@pytest.mark.asyncio
async def test_a08_compacts_before_admission_and_closes_missing_receipts(monkeypatch):
    from copy import deepcopy

    from deeptutor.services.rag.pipelines.native.source_context import (
        format_source_context,
        remember_rag_passages,
    )
    from deeptutor.services.session.context_builder import RequestContextExceeded
    from tests.services.rag.test_source_context import complete_page_row

    monkeypatch.setattr("deeptutor.services.session.context_builder.count_tokens", len)
    loop = _loop(monkeypatch, [[_llm_chunk(content="ok")]])
    proof = "A verified excerpt from this page. " * 120
    row = complete_page_row(9, proof)
    calls = [
        {"type": "function", "id": cid, "function": {"name": "rag", "arguments": "{}"}}
        for cid in ("a", "b", "missing")
    ]
    receipts = [
        {
            "role": "tool",
            "name": "rag",
            "tool_call_id": cid,
            "content": format_source_context(proof, row, position=i),
        }
        for i, cid in enumerate(("a", "b"), 1)
    ]
    meta = {"provider": "llamaindex", "sources": [row]}
    remember_rag_passages(loop._rag_tool_references, receipts, {"a": meta, "b": meta})
    messages = [
        {"role": "system", "content": "Only T-17."},
        {"role": "user", "content": "Read p. 9"},
        {"role": "assistant", "content": "", "tool_calls": calls},
        *receipts,
        {"role": "user", "content": "Now answer."},
    ]
    original = deepcopy(messages)
    loop.pipeline.llm_config.context_window = 8000
    assert loop.pipeline._estimate_messages_tokens(messages) > 8000
    await _request(loop, messages)
    sent = loop.client.calls[0]["messages"]
    assert proof in sent[3]["content"] and "Identical passage" in sent[4]["content"]
    assert sent[5]["tool_call_id"] == "missing" and "interrupted" in sent[5]["content"]
    assert messages == original
    calls[0]["function"]["arguments"] = json.dumps({"q": "x" * 9000})
    with pytest.raises(RequestContextExceeded):
        await _request(loop, messages)
    assert loop.client.call_count == 1


@pytest.mark.parametrize(
    ("content", "finish", "completed"),
    [("cut here", "length", False), ("", "stop", False), ("Done.", "stop", True)],
)
@pytest.mark.asyncio
async def test_a09_forced_finish_preserves_prefix_once_and_never_extends_budget(
    monkeypatch,
    content,
    finish,
    completed,
):
    from tests.agents.chat.test_agent_loop import _result

    client = _ScriptedChatClient(
        [
            [_llm_chunk(content="Visible prefix. ", finish_reason="length")],
            [_llm_chunk(content="", finish_reason="stop")],
            [_llm_chunk(content="", finish_reason="stop")],
            [_llm_chunk(content=content, finish_reason=finish)],
        ]
    )
    pipeline = _pipeline(monkeypatch, client, _Registry())
    events = await _run(pipeline, UnifiedContext(user_message="Answer"))
    result = _result(events).metadata
    assert client.call_count == result["rounds"] == 4
    assert not client.calls[-1].get("tools")
    assert result["completed"] is completed
    assert result["response"] == _answer_text(events) == "Visible prefix. " + content


@pytest.mark.asyncio
async def test_a09_empty_fallback_and_pure_reasoning_are_incomplete(monkeypatch):
    from deeptutor.agents.loop.loop_state import AgentLoopState
    from deeptutor.services.llm import LLMReasoningBudgetExhausted

    loop = _loop(
        monkeypatch,
        [
            [_llm_chunk(content="", finish_reason="stop")],
            [_llm_chunk(reasoning_content="still thinking", finish_reason="length")],
        ],
    )
    state = AgentLoopState()
    outcome = await loop._forced_finish([], state)
    assert not outcome.completed and outcome.final_text
    with pytest.raises(LLMReasoningBudgetExhausted):
        await loop._forced_finish([], state)
    assert state.rounds == loop.client.call_count == 2


def _function_item(call, arguments, name="read"):
    return {
        "type": "function_call",
        "id": "item" + call,
        "call_id": call,
        "name": name,
        "arguments": arguments,
    }


async def _responses(consumer, events, collected):
    from deeptutor.services.llm.provider_core.openai_responses.parsing import (
        consume_sdk_stream,
        consume_sse,
    )
    from tests.services.llm.test_openai_responses_parsing import _SSEFixture

    def on_event(kind, payload):
        collected.append(payload)

    async def stream():
        for event in events:
            event = dict(event)
            if "item" in event:
                event["item"] = NS(**event["item"])
            yield NS(**event)

    if consumer == "sdk":
        return await consume_sdk_stream(stream(), on_provider_event=on_event)
    return await consume_sse(_SSEFixture(events), on_provider_event=on_event)


@pytest.mark.asyncio
@pytest.mark.parametrize("consumer", ["sdk", "sse"])
@pytest.mark.parametrize("with_done", [True, False])
async def test_b03_interleaved_calls_complete_prefix_or_equivalent_json(consumer, with_done):
    events = [
        {"type": "response.output_item.added", "item": _function_item(cid, "")}
        for cid in ("a", "b")
    ]
    events.extend(
        [
            {
                "type": "response.function_call_arguments.delta",
                "item_id": "itema",
                "delta": '{"p":',
            },
            {
                "type": "response.function_call_arguments.delta",
                "call_id": "b",
                "delta": '{"x":2,"y":3}',
            },
        ]
    )
    if with_done:
        events.append(
            {
                "type": "response.function_call_arguments.done",
                "call_id": "a",
                "arguments": '{"p":1}',
            }
        )
    events.extend(
        [
            {"type": "response.output_item.done", "item": _function_item("b", '{"y":3, "x": 2}')},
            {"type": "response.output_item.done", "item": _function_item("a", '{"p":1}  ')},
            {"type": "response.completed", "response": {"status": "completed"}},
        ]
    )
    _, calls, reason, *_ = await _responses(consumer, events, [])
    assert reason == "stop" and all(c.arguments_complete for c in calls)
    assert {c.id: c.arguments for c in calls} == {"a|itema": {"p": 1}, "b|itemb": {"x": 2, "y": 3}}


@pytest.mark.asyncio
@pytest.mark.parametrize("consumer", ["sdk", "sse"])
@pytest.mark.parametrize("conflict", ["arguments", "item", "bool", "id", "name", "terminal"])
async def test_b03_conflicts_abort_without_dispatching_the_older_value(consumer, conflict):
    from deeptutor.services.llm.exceptions import LLMOperationPaused

    item = _function_item("a", '{"p":1}')
    events = [
        {"type": "response.output_item.added", "item": _function_item("a", "")},
        {"type": "response.function_call_arguments.delta", "item_id": "itema", "delta": '{"p":1}'},
    ]
    if conflict == "arguments":
        events.append(
            {
                "type": "response.function_call_arguments.done",
                "item_id": "itema",
                "arguments": '{"p":2}',
            }
        )
    elif conflict == "item":
        item["arguments"] = '{"p":2}'
    elif conflict == "bool":
        item["arguments"] = '{"p":true}'
    elif conflict == "id":
        item["call_id"] = "other"
    elif conflict == "name":
        item["name"] = "other"
    events.extend(
        [
            {"type": "response.output_item.done", "item": item},
            {
                "type": "response.completed",
                "response": {
                    "status": "completed",
                    "output": [_function_item("a", '{"p":2}')],
                },
            },
        ]
    )
    collected = []
    with pytest.raises(LLMOperationPaused, match="conflict") as error:
        await _responses(consumer, events, collected)
    assert error.value.partial_response and not error.value.retryable
    if conflict != "terminal":
        assert not collected


_REVIEW_TOOLS = [
    {"type": "function", "function": {"name": "web_search", "description": "", "parameters": {}}}
]


@pytest.mark.asyncio
@pytest.mark.parametrize("effort", ["none", "high"])
@pytest.mark.parametrize(
    "base,native", [(None, True), ("https://api.anthropic.com.evil.test", False)]
)
async def test_b05_no_review_tools_on_wire_even_with_thinking(base, native, effort):
    from deeptutor.runtime.agentic.client import _ProviderOpenAIAdapter
    from deeptutor.services.llm.provider_core.anthropic_provider import AnthropicProvider

    captured = []

    async def create(**kwargs):
        captured.append(kwargs)
        return NS(content=[NS(type="text", text="checked")], usage=None, stop_reason="end_turn")

    provider = object.__new__(AnthropicProvider)
    provider._client = NS(messages=NS(create=create))
    provider._binding, provider.api_base = "anthropic", base
    provider._supports_prompt_caching, provider._respect_output_limit = True, True
    provider.extra_headers = {}
    client = _ProviderOpenAIAdapter(provider)
    for choice in ("none", {"type": "none"}, "required", "auto"):
        await client.chat.completions.create(
            messages=[{"role": "user", "content": "review"}],
            tools=_REVIEW_TOOLS,
            model="claude-3-7-sonnet",
            tool_choice=choice,
            reasoning_effort=effort,
            max_tokens=4096,
            extra_body={"tools": _REVIEW_TOOLS, "tool_choice": "auto"}
            if choice in ("none", {"type": "none"})
            else None,
        )
    for body in captured[:2]:
        assert not ({"tools", "tool_choice"} & body.get("extra_body", {}).keys())
        assert ("thinking" in body) == (effort == "high")
        assert body["max_tokens"] == 4096
        if native:
            assert body["tool_choice"] == {"type": "none"}
        else:
            assert not ({"tools", "tool_choice"} & body.keys())
    assert captured[2]["tool_choice"] == {"type": "any" if effort == "none" else "auto"}
    assert captured[3]["tools"] and captured[3]["tool_choice"] == {"type": "auto"}


@pytest.mark.asyncio
async def test_b05_noncompliant_review_never_executes_or_publishes(monkeypatch):
    from deeptutor.agents.loop.loop_state import LLMCallResult
    from deeptutor.services.llm import LLMProviderTransportError

    loop = _loop(monkeypatch, [[_llm_chunk(tool_calls=[_tool("bad", "web_search", query="x")])]])
    loop._request_tools = _REVIEW_TOOLS
    loop._answer_review = True
    with pytest.raises(LLMProviderTransportError):
        await loop._review_answer([], LLMCallResult(text="draft"), [])
    assert len(loop.client.calls) == 1
    assert loop.client.calls[0]["tool_choice"] == "none"
    assert loop.pipeline.registry.executed == []


def _rejection(status, body, wait=None, **flags):
    error = RuntimeError(body)
    error.body = body
    error.response = NS(
        status_code=str(status),
        text=body,
        headers={"Retry-After": wait, "Authorization": "must-not-be-copied"},
    )
    for key, value in flags.items():
        setattr(error, key, value)
    return error


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter", ["openai", "azure"])
@pytest.mark.parametrize(
    "status,wait,delays,category",
    [
        (400, None, [], "LLMAPIError"),
        (401, None, [], "LLMAuthenticationError"),
        (403, None, [], "LLMAuthenticationError"),
        (429, "3.5", [3.5], "LLMRateLimitError"),
        (503, "2", [2.0], "LLMAPIError"),
        (503, "601", [], "LLMAPIError"),
        (None, None, [1.0], "LLMTimeoutError"),
    ],
)
async def test_b06_adapter_through_factory_retry_evidence(
    monkeypatch, adapter, status, wait, delays, category
):
    from deeptutor.services.llm import factory
    from deeptutor.services.llm.exceptions import LLMError
    from deeptutor.services.llm.provider_core import base
    from deeptutor.services.llm.provider_core.azure_openai_provider import AzureOpenAIProvider
    from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider
    from tests.services.llm.test_factory_provider_exec import _make_cfg
    from tests.services.llm.test_provider_retry_classification import _FailingProvider

    wrap = (AzureOpenAIProvider if adapter == "azure" else OpenAICompatProvider)._handle_error
    error = (
        _rejection(status, "connection timeout; quota 429; HTTP 503", wait)
        if status
        else TimeoutError("slow")
    )
    provider = _FailingProvider(error)
    calls, sleeps = [], []

    async def fail(**kwargs):
        calls.append(kwargs)
        result = wrap(error)
        assert "must-not-be-copied" not in str(result.provider_specific_fields)
        return result

    async def sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(base.asyncio, "sleep", sleep)
    monkeypatch.setattr(provider, "chat", fail)
    monkeypatch.setattr(factory, "build_isolated_provider", lambda _: provider)
    with pytest.raises(LLMError) as caught:
        await factory.complete_with_config(
            _make_cfg(),
            "hello",
            max_retries=1,
            retry_delay=1,
            allow_image_fallback=True,
            image_data="QUJD" if status == 400 else None,
        )
    exc = caught.value
    assert type(exc).__name__ == category
    assert exc.status_code == (status or 408)
    assert exc.retryable is (status in (None, 429, 503))
    if wait is not None:
        assert exc.retry_after == float(wait)
    assert sleeps == delays and len(calls) == 1 + len(delays)


@pytest.mark.parametrize(
    "wait", ["-1", "NaN", "1e20", "1\r\nX-Header: value", "604801", "9" * 4096]
)
def test_b06_only_bounded_retry_evidence_crosses_wrapper(wait):
    from deeptutor.services.llm.error_mapping import map_response_error
    from deeptutor.services.llm.provider_core.azure_openai_provider import AzureOpenAIProvider

    result = AzureOpenAIProvider._handle_error(_rejection(429, "oops", wait))
    assert result.provider_specific_fields == {"status_code": 429, "retryable": True}
    assert map_response_error(result).retry_after is None


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["opened", "partial", "visible", "explicit"])
async def test_b06_no_replay_across_stream_factory_and_router(monkeypatch, stage):
    from deeptutor.services.llm import factory
    from deeptutor.services.llm.exceptions import LLMError
    from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider
    from deeptutor.services.llm.request_compat import is_transient_transport_error
    from deeptutor.services.model_router.runtime import _transient
    from tests.services.llm.test_factory_provider_exec import _make_cfg
    from tests.services.llm.test_provider_retry_classification import _FailingProvider

    error = _rejection(
        503,
        "connection timeout",
        "3",
        stream_opened=stage == "opened",
        partial_response=stage == "partial",
        retryable=stage != "explicit",
    )
    provider = _FailingProvider(error)
    calls, observed = [], []

    async def fail(**kwargs):
        calls.append(kwargs)
        if stage == "visible":
            await kwargs["on_content_delta"]("partial")
        return OpenAICompatProvider._handle_error(error)

    monkeypatch.setattr(provider, "chat_stream", fail)
    monkeypatch.setattr(factory, "get_runtime_provider", lambda _: provider)
    monkeypatch.setattr(factory, "get_llm_config", _make_cfg)
    with pytest.raises(LLMError) as caught:
        async for text in factory.stream("test", max_retries=2, retry_delay=0):
            observed.append(text)
    assert len(calls) == 1
    assert "".join(observed) == ("partial" if stage == "visible" else "")
    exc = caught.value
    assert exc.status_code == 503 and exc.retry_after == 3
    assert exc.retryable is False and not _transient(exc) and not is_transient_transport_error(exc)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,body,unsupported",
    [
        (400, "invalid image format", False),
        (400, "unsupported image format; response_format json_object", False),
        (401, "invalid key for json_schema", False),
        (403, "response_format is not supported", False),
        (429, "unsupported parameter: response_format", False),
        (503, "json_object is not supported", False),
        (400, "context_length_exceeded; response_format is not supported", False),
        (400, "invalid schema for response_format: required must specify each property", False),
        (400, "unsupported keyword in response_format.json_schema.schema.properties", False),
        (400, "json_schema only mentioned in request; unsupported parameter: temperature", False),
        (400, "json_object must provide a valid schema", False),
        (400, "'json_object' is not supported by this model", True),
        (400, "unsupported parameter: response_format", True),
        (422, "'response_format.type' must be 'json_schema' or 'text'", True),
    ],
)
async def test_b07_only_confirmed_rejections_downgrade_and_cache(
    monkeypatch, status, body, unsupported
):
    from deeptutor.services.llm import structured_output as structured
    from deeptutor.services.llm.provider_core import openai_compat_provider as compat
    from deeptutor.services.llm.request_compat import is_response_format_unsupported

    exc = _rejection(status, body)
    assert is_response_format_unsupported(exc) is unsupported
    calls, disabled = [], []

    async def generate(**kwargs):
        calls.append(kwargs["mode"])
        if len(calls) == 1:
            raise exc
        return '{"answer": 2}'

    def record(*args, **kwargs):
        disabled.append((args, kwargs))

    monkeypatch.setattr(structured, "disable_response_format_at_runtime", record)
    monkeypatch.setattr(compat, "disable_response_format_at_runtime", record)
    result = await structured.generate_structured_json(
        "question",
        model="gpt-4o-mini",
        binding="openai",
        base_url="https://p2.invalid/v1",
        llm_call=generate,
        metadata={"skip_circuit_breaker": True},
    )
    assert calls == (["json_object", "prompt_only"] if unsupported else ["json_object"])
    assert result.ok is unsupported
    provider = object.__new__(compat.OpenAICompatProvider)
    provider._effective_base = "https://p2.invalid/v1"
    request = {"model": "gpt-4o-mini", "response_format": {"type": "json_object"}}
    assert provider._note_format_rejection(exc, request) is unsupported
    expected = (
        ("openai", "gpt-4o-mini"),
        {"mode": "json_object", "base_url": "https://p2.invalid/v1"},
    )
    assert disabled == ([expected, expected] if unsupported else [])


def test_b07_mode_specific_ollama_grammar_and_stream_guards():
    from deeptutor.services.llm.request_compat import is_response_format_unsupported as rejected

    assert rejected(_rejection(400, "invalid format schema"), mode="json_schema", ollama=True)
    assert rejected(_rejection(400, "json format unsupported"), mode="json_object", ollama=True)
    assert not rejected(_rejection(400, "invalid format schema"))
    assert not rejected(_rejection(400, "invalid image format"), ollama=True)
    assert not rejected(_rejection(400, "json_object is not supported"), mode="json_schema")
    assert rejected(_rejection(400, "grammar is not supported"), mode="llama_cpp_gbnf")
    assert not rejected(_rejection(400, "invalid grammar syntax"), mode="llama_cpp_gbnf")
    assert not rejected(_rejection(400, "unsupported response_format", stream_opened=True))


@pytest.mark.parametrize(
    "wrapper", ["{}", "<think>ignored {{bad}}</think>\n" + chr(96) * 3 + "json\n{}\n" + chr(96) * 3]
)
def test_b11_strict_json_never_runs_repair(monkeypatch, wrapper):
    from deeptutor.agents.vision_solver import vision_solver_agent as vision

    def no_repairs(*args):
        pytest.fail("valid JSON entered the repair scanner")

    monkeypatch.setattr(vision, "_clean_json_object", no_repairs)
    original = {
        "commands": [{"command": 'Text("https://example.invalid/x/*unit*/")'}],
        "notes": ['\\" // } ,] /*unit*/', "<think>literal</think>", "a/*unit*/b"],
    }
    text = wrapper.format(json.dumps(original))
    assert vision.VisionSolverAgent._extract_json(text) == original


def test_b11_repairs_only_real_comments_and_trailing_commas():
    from deeptutor.agents.vision_solver.vision_solver_agent import VisionSolverAgent

    literal = 'A = "escaped \\" // "++"https://example.invalid/{x},]/*unit*/"'
    fence = chr(96) * 3
    response = (
        '<thinking>do not use {"commands":[]}</thinking>\n'
        + fence
        + 'json\n{"wrong":true}\n'
        + fence
        + "\nCorrection\n"
        + fence
        + 'json\n{\n// remove the next comment }\n"commands": [/* ] */{"command": '
        + json.dumps(literal)
        + ', /* trailing */ },], "note": "<think>/*keep*/</think>",// },\n}\n'
        + fence
    )
    assert VisionSolverAgent._extract_json(response) == {
        "commands": [{"command": literal}],
        "note": "<think>/*keep*/</think>",
    }


@pytest.mark.parametrize("raw", ['{"k":1/*...*/2}', '{"k":1 /*}', '{"k":"unfinished // }', "[]"])
def test_b11_repair_cannot_create_tokens_or_invent_an_object(raw):
    from deeptutor.agents.vision_solver.vision_solver_agent import VisionSolverAgent

    with pytest.raises(json.JSONDecodeError):
        VisionSolverAgent._extract_json(raw)


@pytest.mark.asyncio
async def test_a08_dropping_first_image_reprojects_and_keeps_trimming(monkeypatch):
    from copy import deepcopy

    from deeptutor.services.llm.image_replay import deduplicate_user_images

    loop = _loop(monkeypatch, [[_llm_chunk(content="ok")]])
    pipeline = loop.pipeline
    image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}}
    messages = [
        {"role": "system", "content": "Use only the checked edition."},
        {"role": "user", "content": [image]},
        {"role": "assistant", "content": "first"},
        {"role": "user", "content": "another old question " * 200},
        {"role": "assistant", "content": "second"},
        {"role": "user", "content": [image, {"type": "text", "text": "this page"}]},
    ]
    original = deepcopy(messages)
    pipeline._model_turn_start = 5
    expected = deduplicate_user_images([messages[0], messages[-1]])
    pipeline.llm_config.context_window = pipeline._estimate_messages_tokens(expected) + 256
    await _request(loop, messages)
    assert loop.client.calls[0]["messages"] == expected
    assert loop.client.calls[0]["max_tokens"] == 256
    assert messages == original


def test_a04_only_covers_pages_and_empty_queries_of_this_evidence():
    from deeptutor.agents.loop.loop_host import _ReadingLookup

    evidence = _ReadingLookup("M", 3, pages={1, 2}, misses={"old"}, unit_count=20)
    calls = [
        _tool("a", locators="1-2"),
        _tool("b", locators="2,12"),
        _tool("c", locators=12),
        _tool("d", locators="unknown"),
        _tool("e", "search_material", query=" OLD "),
        _tool("f", "search_material", query="new"),
        _tool("g", "list_notebook"),
    ]
    assert evidence.duplicates(calls) == {0, 2, 4}
    assert evidence.pages == {1, 2}
    evidence.complete = True
    assert evidence.duplicates(calls) == set(range(6))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,body,retry",
    [
        (400, "invalid image format for json_object", False),
        (400, "invalid schema for response_format", False),
        (401, "unsupported parameter: response_format", False),
        (400, "json_object is not supported", True),
    ],
)
async def test_b07_compat_create_retries_only_the_rejected_mode(monkeypatch, status, body, retry):
    from deeptutor.services.llm.provider_core import openai_compat_provider as compat

    calls, disabled = [], []

    async def create(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise _rejection(status, body)
        return '{"answer":1}'

    monkeypatch.setattr(
        compat, "AsyncOpenAI", lambda **_: NS(chat=NS(completions=NS(create=create)))
    )
    monkeypatch.setattr(compat, "openai_sdk_client_kwargs", lambda **_: {})
    monkeypatch.setattr(
        compat,
        "disable_response_format_at_runtime",
        lambda *args, **kw: disabled.append(kw["mode"]),
    )
    provider = compat.OpenAICompatProvider(
        api_base="https://p2.invalid/v1",
        default_model="local",
        wire_api="chat_completions",
    )
    response = await provider.chat(
        messages=[{"role": "user", "content": "hi"}],
        response_format={"type": "json_object"},
    )
    assert len(calls) == 1 + int(retry)
    assert [k.get("response_format") for k in calls] == [{"type": "json_object"}] + (
        [None] if retry else []
    )
    assert disabled == (["json_object"] if retry else [])
    assert response.finish_reason == ("stop" if retry else "error")
    if not retry:
        assert response.provider_specific_fields["status_code"] == status


def test_b06_unread_streaming_body_does_not_erase_refusal():
    from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider
    from deeptutor.services.llm.request_compat import is_response_format_unsupported

    class NotRead:
        status_code = 403
        headers = {}

        @property
        def text(self):
            raise RuntimeError("response is not buffered")

    exc = RuntimeError("timeout for json_schema")
    exc.response = NotRead()
    assert not is_response_format_unsupported(exc)
    assert OpenAICompatProvider._handle_error(exc).provider_specific_fields == {
        "status_code": 403,
        "retryable": False,
    }
