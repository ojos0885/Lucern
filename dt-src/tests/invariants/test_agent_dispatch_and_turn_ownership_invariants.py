"""Dispatch, checkpoint and admission invariants across the real runtime boundaries."""

from __future__ import annotations

import asyncio
import json
import threading
from types import SimpleNamespace as NS

import pytest

from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.agents.loop.dsml_tool_calls import DSMLStreamFilter, extract_dsml_tool_calls
from deeptutor.core.context import TurnRuntimeContext, UnifiedContext
from deeptutor.runtime.agentic.client import _ProviderOpenAIAdapter
from deeptutor.services.llm import LLMProviderTransportError
from deeptutor.services.llm.provider_core.azure_openai_provider import AzureOpenAIProvider
from deeptutor.services.llm.provider_core.base import LLMResponse, ToolCallRequest
from deeptutor.services.session.turns.inbox import TurnInbox
from tests.agents.chat.test_agent_loop import (
    _answer_text,
    _isolated_runtime,  # noqa: F401
    _llm_chunk,
    _LocalDocumentRegistry,
    _Registry,
    _run,
    _ScriptedChatClient,
)
from tests.app.test_turn_application_service import submission_service  # noqa: F401

pytestmark = pytest.mark.asyncio

QWEN = '<tool_call>{"name":"web_search","arguments":{"query":"alpha"}}</tool_call>'
LLAMA = '<function=web_search>{"query":"beta"}</function>'
INVOKE = '<invoke name="web_search"><parameter name="query">gamma</parameter></invoke>'
DSML = (
    '<｜DSML｜tool_calls><｜DSML｜invoke name="web_search">'
    '<｜DSML｜parameter name="query">delta</｜DSML｜parameter>'
    '</｜DSML｜invoke></｜DSML｜tool_calls>'
)


def _pipeline(monkeypatch, client, registry, tool="web_search"):
    pipeline = AgenticChatPipeline(language="en")
    pipeline.registry = registry
    monkeypatch.setattr(pipeline, "_compose_enabled_tools", lambda _: [tool])
    monkeypatch.setattr(pipeline, "_build_openai_client", lambda: client)
    return pipeline


def _context(**kwargs):
    return UnifiedContext(
        session_id="s1", user_message="Use only textbook T-17.", enabled_tools=["web_search"],
        **kwargs,
    )


def _assert_pairs(messages):
    pending = []
    for message in messages:
        if pending:
            assert message["role"] == "tool"
            assert message["tool_call_id"] == pending.pop(0)
        else:
            assert message["role"] != "tool"
            pending = [call["id"] for call in message.get("tool_calls", [])]
    assert not pending


def _queries(registry):
    return [entry["kwargs"]["query"] for entry in registry.executed]


@pytest.mark.parametrize("action", [QWEN, LLAMA, INVOKE, DSML])
async def test_examples_remain_literal_at_every_character_boundary(monkeypatch, action):
    example = (
        f"Example\n```xml\n{action}\n```\n~~~\n{action}\n~~~\n"
        f"`{action}` and ``{action}``\n  > {action}\n<blockquote>\n{action}\n</blockquote>\n"
        f"“{action}”\n“\n{action}\n”\n```xml\n<think>{action}</think>\n```\nEnd."
    )
    raw = f"<think>\n{action}\n</think>{example}"
    scanner = DSMLStreamFilter()
    assert "".join(scanner.feed(c) for c in raw) + scanner.flush() == raw
    assert not scanner.calls
    assert extract_dsml_tool_calls(raw) == ([], raw)
    registry = _Registry()
    client = _ScriptedChatClient([[_llm_chunk(content=c) for c in raw]])
    events = await _run(_pipeline(monkeypatch, client, registry), _context())
    assert _answer_text(events) == example
    assert registry.executed == []
    assert client.call_count == 1


@pytest.mark.parametrize("native", [False, True])
async def test_adjacent_actions_commit_once_with_native_precedence(monkeypatch, native):
    raw = f"`{INVOKE}`\n{QWEN}{LLAMA}"
    calls, literal = extract_dsml_tool_calls(raw)
    assert [json.loads(c["arguments"])["query"] for c in calls] == ["alpha", "beta"]
    assert literal == f"`{INVOKE}`"
    chunks = [_llm_chunk(content=c) for c in raw]
    if native:
        chunks.append(_llm_chunk(tool_calls=[
            {"id": "native", "name": "web_search", "arguments": '{"query":"native"}'}
        ]))
    registry = _Registry()
    client = _ScriptedChatClient([chunks, [_llm_chunk(content="Done.")]])
    await _run(_pipeline(monkeypatch, client, registry), _context())
    assert _queries(registry) == (["native"] if native else ["alpha", "beta"])
    _assert_pairs(client.calls[1]["messages"])
    disabled = DSMLStreamFilter(enabled=False)
    assert disabled.feed(raw) + disabled.flush() == raw
    assert disabled.calls == []


class _Frames:
    """Provide only the model response. The adapter and the full dispatch path run normally."""

    def __init__(self, first):
        self.first = first
        self.rounds = 0

    async def chat_stream(self, **kwargs):
        self.rounds += 1
        if self.rounds == 1:
            return self.first
        assert self.rounds == 2
        return LLMResponse(content="Done.")


@pytest.mark.parametrize(
    "reason",
    ["stop", "tool_calls", "content_filter", "refusal", "length", "context_length_exceeded",
     "max_context_tokens", "vendor_unknown", "bad_arguments"],
)
async def test_terminal_and_argument_integrity_gate_the_whole_batch(monkeypatch, reason):
    malformed = reason == "bad_arguments"
    terminal = "stop" if malformed else reason
    frames = _Frames(LLMResponse(
        content=None, finish_reason=terminal,
        tool_calls=[
            ToolCallRequest("id-a", "web_search", {"query": "a"}),
            ToolCallRequest("id-b", "web_search", {"query": "b"}, arguments_complete=not malformed),
        ],
    ))
    registry, context = _Registry(), _context()
    pipeline = _pipeline(monkeypatch, _ProviderOpenAIAdapter(frames), registry)
    events = await _run(pipeline, context)
    successful = reason in {"stop", "tool_calls"}
    assert _queries(registry) == (["a", "b"] if successful else [])
    terminal_row = next(e.metadata for e in events if "raw_finish_reason" in (e.metadata or {}))
    assert terminal_row["raw_finish_reason"] == terminal
    # Incomplete arguments must not upgrade an otherwise normal stop into
    # an executable tool batch. Both sibling receipts are checked below.
    assert terminal_row["finish_reason"] == ("tool_calls" if successful else terminal)
    messages = context.runtime.model_turn["messages"]
    _assert_pairs(messages)
    receipts = [m for m in messages if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in receipts] == ["id-a", "id-b"]
    if not successful:
        assert all("not executed" in m["content"] for m in receipts)
    if reason in {"content_filter", "refusal", "vendor_unknown"}:
        assert frames.rounds == 1


async def test_default_search_budget_still_closes_the_fourth_call(monkeypatch):
    registry, context = _Registry(), _context()
    calls = [ToolCallRequest(str(n), "web_search", {"query": f"q{n}"}) for n in range(4)]
    client = _ProviderOpenAIAdapter(_Frames(LLMResponse(None, calls, "tool_calls")))
    await _run(_pipeline(monkeypatch, client, registry), context)
    assert _queries(registry) == ["q0", "q1", "q2"]
    messages = context.runtime.model_turn["messages"]
    _assert_pairs(messages)
    assert [m["tool_call_id"] for m in messages if m["role"] == "tool"] == ["0", "1", "2", "3"]


async def test_two_folds_reproject_inbox_commands_after_current_state(monkeypatch):
    inbox = TurnInbox()
    inbox.put("initial", "Use integer roots.")
    supplement = "Consider x > 0 only."

    class Checkpoints(_LocalDocumentRegistry):
        async def execute(self, name, **kwargs):
            result = await super().execute(name, **kwargs)
            step = len(self.executed)
            if step == 1:
                inbox.put("sign", supplement)
            else:
                result.metadata["_context_checkpoint"] = {
                    "summary": f"step {step}", "state": f"remaining plan {step}",
                }
            return result

    def drain():
        inputs = inbox.drain()
        # A redelivery from the transport must not overwrite the user's first command.
        return inputs + [dict(inputs[0], content="duplicate")] if inputs else []

    client = _ScriptedChatClient([
        *[[_llm_chunk(tool_calls=[
            {"id": str(n), "name": "doc_search", "arguments": json.dumps({"query": str(n)})}
        ])] for n in range(3)],
        [_llm_chunk(content="Done.")],
    ])
    context = _context(runtime=TurnRuntimeContext(drain_user_inputs=drain))
    registry = Checkpoints()
    events = await _run(_pipeline(monkeypatch, client, registry, "doc_search"), context)
    assert _queries(registry) == ["0", "1", "2"]
    first = client.calls[0]["messages"]
    assert first[0]["role"] == "system"
    assert supplement not in str(first)
    for index, call in enumerate(client.calls[1:], 1):
        messages = call["messages"]
        _assert_pairs(messages)
        assert messages[0] == first[0]
        assert str(messages).count("Use only textbook T-17.") == 1
        assert str(messages).count(supplement) == str(messages).count("Use integer roots.") == 1
        assert "duplicate" not in messages[-1]["content"]
        assert messages[-1]["role"] == "user" and supplement in messages[-1]["content"]
        if index > 1:
            assert messages[-2] == {"role": "system", "content": f"remaining plan {index}"}
            assert "Use integer roots." in messages[-1]["content"]
            assert str(messages).count("[Context checkpoint]") == index - 1
            assert not any(m.get("tool_calls") for m in messages)
        else:
            assert messages[-2]["role"] == "tool"
    assert [
        item["command_id"] for e in events for item in (e.metadata or {}).get("user_inputs", [])
    ] == ["initial", "sign"]
    _assert_pairs(context.runtime.model_turn["messages"])


@pytest.mark.parametrize(
    "mode",
    ["eof", "exception", "completed", "recover", "wrong_id", "changed_owner", "prefix", "tool"],
)
async def test_azure_dispatch_requires_matching_response_completion(monkeypatch, mode):
    from deeptutor.runtime.stream_bus import StreamBus

    stored = mode not in {"eof", "exception", "completed"}
    item = dict(
        id="fc_1", type="function_call", name="web_search", call_id="call_1",
        arguments='{"query":"one"}',
    )

    class Responses:
        creates = 0

        def __init__(self):
            self.lookups = []

        async def create(self, **body):
            self.creates += 1
            assert body["store"] is stored
            return self.events()

        async def events(self):
            yield NS(type="response.created", response=NS(id="r1", status="in_progress"))
            yield NS(type="response.output_text.delta", delta="Seen.")
            yield NS(type="response.output_item.done", item=NS(**item))
            if mode == "exception":
                raise ConnectionError("SDK stream ended")
            if mode == "completed":
                yield NS(type="response.completed", response=NS(id="r1", status="completed"))

        async def retrieve(self, response_id):
            self.lookups.append(response_id)
            if mode == "changed_owner":
                provider._client.api_key = "another-owner"
            return {
                "id": "r2" if mode == "wrong_id" else "r1",
                "status": "completed",
                "output": [
                    {"type": "message", "content": [{
                        "type": "output_text",
                        "text": "Different." if mode == "prefix" else "Seen. More.",
                    }]},
                    dict(item, id="fc_2") if mode == "tool" else item,
                ],
            }

    sdk = Responses()
    provider = object.__new__(AzureOpenAIProvider)
    provider._client = NS(responses=sdk, api_key="owner")
    provider.default_model = "deployment"
    seen = []

    async def emit(text):
        seen.append(text)

    response = await provider.chat_stream(
        [{"role": "user", "content": "Question"}],
        tools=_Registry().build_openai_schemas(["web_search"]),
        on_content_delta=emit, **({"store": True} if stored else {}),
    )
    assert sdk.creates == 1
    assert sdk.lookups == (["r1"] if stored else [])
    assert response.content == "".join(seen) == ("Seen. More." if mode == "recover" else "Seen.")
    registry, context = _Registry(), _context()
    frames = _Frames(response)
    pipeline = _pipeline(monkeypatch, _ProviderOpenAIAdapter(frames), registry)
    if mode in {"completed", "recover"}:
        assert response.finish_reason == "stop"
        assert [c.id for c in response.tool_calls] == ["call_1|fc_1"]
        await _run(pipeline, context)
        assert _queries(registry) == ["one"]
        _assert_pairs(context.runtime.model_turn["messages"])
    else:
        assert response.finish_reason == "interrupted" and response.tool_calls == []
        bus = StreamBus()
        try:
            with pytest.raises(LLMProviderTransportError) as error:
                await pipeline.run(context, bus)
            assert error.value.partial_response
        finally:
            await bus.close()
        assert frames.rounds == 1
        assert registry.executed == []


@pytest.mark.parametrize("phase", ["begin", "budget", "event", "before_task"])
@pytest.mark.parametrize("cancel", [True, False])
async def test_unowned_start_is_fenced_released_and_reconnectable(
    submission_service, monkeypatch, phase, cancel,
):
    from deeptutor.services.llm.turn_performance import capture_turn_budget

    service, store, coordinator, registry, calls = submission_service
    runtime = registry.get(store)
    sid = (await store.create_session())["id"]
    payload = {"content": "Hello", "session_id": sid, "client_submission_id": "start-once"}
    reached, resume = asyncio.Event(), asyncio.Event()
    published = False

    async def barrier():
        reached.set()
        await resume.wait()
        raise RuntimeError("fault before handoff")

    begin, publish = store.begin_turn, runtime._publish_live_event
    to_thread, acquire = asyncio.to_thread, runtime._lock.acquire

    async def after_begin(*args, **kwargs):
        row = await begin(*args, **kwargs)
        if phase == "begin":
            await barrier()
        return row

    async def at_budget(fn, *args, **kwargs):
        if phase == "budget" and fn is capture_turn_budget:
            await barrier()
        return await to_thread(fn, *args, **kwargs)

    async def first_event(*args, **kwargs):
        nonlocal published
        result = await publish(*args, **kwargs)
        published = True
        if phase == "event":
            await barrier()
        return result

    async def task_lock():
        if phase == "before_task" and published and asyncio.current_task() is admission:
            await barrier()
        return await acquire()

    try:
        with monkeypatch.context() as faults:
            faults.setattr(store, "begin_turn", after_begin)
            faults.setattr(asyncio, "to_thread", at_budget)
            faults.setattr(runtime, "_publish_live_event", first_event)
            faults.setattr(runtime._lock, "acquire", task_lock)
            admission = asyncio.create_task(service.start_turn(payload))
            await asyncio.wait_for(reached.wait(), 10)
            active = await store.get_active_turn(sid)
            turn_id = active["id"]
            lease = await coordinator.get_lease(turn_id)
            assert lease and active["fencing_token"] == lease.fencing_token
            if phase != "begin":
                assert runtime._executions[turn_id].task is None
            if cancel:
                admission.cancel()
            else:
                resume.set()
            with pytest.raises(asyncio.CancelledError if cancel else RuntimeError) as raised:
                await asyncio.wait_for(admission, 10)
            if not cancel:
                assert str(raised.value) == "fault before handoff"

        assert calls["count"] == 0
        assert (await store.get_turn(turn_id))["status"] == ("cancelled" if cancel else "failed")
        assert await store.get_active_turn(sid) is None
        assert runtime._executions == {}
        assert await coordinator.get_lease(turn_id) is None
        assert await coordinator.get_session_lease(lease.session_id) is None
        session, retry = await service.start_turn(payload)
        assert session["id"] == sid and retry["id"] != turn_id
        events = [event async for event in service.subscribe_turn(retry["id"])]
        assert any(e["type"] == "done" and e["metadata"]["status"] == "completed" for e in events)
        assert (await service.start_turn(payload))[1]["id"] == retry["id"]
        assert calls["count"] == 1
        assert [m["role"] for m in await store.get_messages(sid)] == ["user", "assistant"]
        _, following = await service.start_turn({"content": "Next", "session_id": sid})
        [event async for event in service.subscribe_turn(following["id"])]
        assert (await store.get_turn(following["id"]))["status"] == "completed"
        assert calls["count"] == 2
    finally:
        await registry.close()
        await coordinator.close()


async def test_cancel_during_sqlite_write_cannot_race_a_late_commit(submission_service, monkeypatch):
    service, store, coordinator, registry, _ = submission_service
    loop = asyncio.get_running_loop()
    entered, proceed = asyncio.Event(), threading.Event()
    write = store._begin_turn_sync

    def delayed_write(*args, **kwargs):
        loop.call_soon_threadsafe(entered.set)
        assert proceed.wait(10)
        return write(*args, **kwargs)

    monkeypatch.setattr(store, "_begin_turn_sync", delayed_write)
    try:
        task = asyncio.create_task(service.start_turn(
            {"content": "Question", "client_submission_id": "late-commit"}
        ))
        await asyncio.wait_for(entered.wait(), 10)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        proceed.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 10)
        turn = await store.submission_turn("late-commit")
        assert turn["status"] == "cancelled"
        assert await coordinator.get_lease(turn["id"]) is None
        assert await store.get_active_turn(turn["session_id"]) is None
    finally:
        proceed.set()
        await registry.close()
        await coordinator.close()


@pytest.mark.parametrize("point", ["runner", "monitor"])
async def test_task_creation_has_exactly_one_finalizer(submission_service, monkeypatch, point):
    service, store, coordinator, registry, calls = submission_service
    runtime = registry.get(store)
    target = runtime._run_turn if point == "runner" else runtime._coordinate_execution
    create, release = asyncio.create_task, coordinator.release_turn
    released = []

    def reject_task(coro, **kwargs):
        if getattr(coro, "cr_code", None) == target.__code__:
            raise RuntimeError("task factory refused coroutine")
        return create(coro, **kwargs)

    async def count_release(lease):
        released.append(lease.turn_id)
        return await release(lease)

    monkeypatch.setattr(asyncio, "create_task", reject_task)
    monkeypatch.setattr(coordinator, "release_turn", count_release)
    try:
        with pytest.raises(RuntimeError, match="task factory refused"):
            await service.start_turn({"content": "Hello", "client_submission_id": "factory"})
        row = await store.submission_turn("factory")
        turn_id = row["id"]
        if point == "monitor":
            # The runner was already scheduled. Let the real executor commit and close.
            [e async for e in service.subscribe_turn(turn_id)]
            assert (await store.get_turn(turn_id))["status"] == "completed"
            assert calls["count"] == 1
        else:
            assert row["status"] == "failed" and not calls["count"]
        assert released == [turn_id]
        assert not runtime._executions
        assert await coordinator.get_lease(turn_id) is None
    finally:
        await registry.close()
        await coordinator.close()


async def test_failed_start_cannot_terminate_a_newer_fence(submission_service, monkeypatch):
    import sqlite3

    service, store, coordinator, registry, _ = submission_service
    runtime = registry.get(store)

    async def supersede(execution, event):
        with sqlite3.connect(store.db_path) as db:
            db.execute(
                "UPDATE turns SET owner_id='successor', fencing_token=fencing_token+1 WHERE id=?",
                (execution.turn_id,),
            )
        db.close()
        raise RuntimeError("ownership moved")

    monkeypatch.setattr(runtime, "_publish_live_event", supersede)
    try:
        with pytest.raises(RuntimeError, match="ownership moved"):
            await service.start_turn({"content": "Hello", "client_submission_id": "superseded"})
        row = await store.submission_turn("superseded")
        assert row["owner_id"] == "successor" and row["status"] == "running"
        assert not runtime._executions
        assert await coordinator.get_lease(row["id"]) is None
        assert await store.transition_turn(
            row["id"], "cancelled", expected_status="running", fencing_token=row["fencing_token"]
        )
    finally:
        await registry.close()
        await coordinator.close()


@pytest.mark.parametrize("source", ["responses", "anthropic", "chat", "syntax", "unfinished"])
async def test_provider_terminals_and_unfinished_siblings_reach_history(monkeypatch, source):
    from deeptutor.services.llm.provider_core.anthropic_provider import AnthropicProvider
    from deeptutor.services.llm.provider_core.openai_compat_provider import OpenAICompatProvider
    from deeptutor.services.llm.provider_core.openai_responses import (
        consume_sdk_stream,
        parse_response_output,
    )

    item = dict(
        type="function_call", id="fc1", call_id="call1", name="web_search",
        arguments='{"query":"alpha"}',
    )
    ids = ["call1|fc1"]
    if source == "anthropic":
        response = AnthropicProvider._parse_response(NS(
            stop_reason="refusal", usage=None,
            content=[NS(type="tool_use", id="call1", name="web_search", input={"query": "alpha"})],
        ))
        raw, normalized, ids = "refusal", "content_filter", ["call1"]
    elif source == "chat":
        response = OpenAICompatProvider._parse_chunks([
            _llm_chunk(tool_calls=[{"id": "call1", "name": "web_search", "arguments": item["arguments"]}]),
            _llm_chunk(finish_reason="filtered_by_vendor"),
            _llm_chunk(finish_reason="stop"),
        ])
        raw = normalized = "filtered_by_vendor"
        ids = ["call1"]
    elif source == "responses":
        response = parse_response_output({
            "status": "incomplete", "incomplete_details": {"reason": "content_filter"},
            "output": [item],
        })
        raw = normalized = "content_filter"
    else:
        async def events():
            yield NS(type="response.output_item.done", item=NS(**item))
            second = dict(item, id="fc2", call_id="call2", arguments='{"query":"beta"')
            yield NS(type="response.output_item.added", item=NS(**second))
            if source == "syntax":
                yield NS(type="response.output_item.done", item=NS(**second))
            yield NS(type="response.completed", response=NS(status="completed"))

        fields = {}
        text, batch, finish, _, _ = await consume_sdk_stream(events(), terminal_fields=fields)
        assert not batch[1].arguments_complete
        response = LLMResponse(text, batch, finish, provider_specific_fields=fields)
        assert finish == "stop"
        raw, normalized = "completed", "stop"
        ids.append("call2|fc2")
    registry, context = _Registry(), _context()
    client = _ProviderOpenAIAdapter(_Frames(response))
    events = await _run(_pipeline(monkeypatch, client, registry), context)
    assert registry.executed == []
    row = next(e.metadata for e in events if "raw_finish_reason" in (e.metadata or {}))
    assert (row["raw_finish_reason"], row["finish_reason"]) == (raw, normalized)
    messages = context.runtime.model_turn["messages"]
    _assert_pairs(messages)
    receipts = [m for m in messages if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in receipts] == ids
    assert all("not executed" in m["content"] for m in receipts)


async def test_incomplete_text_sibling_and_inline_prose_are_never_actions(monkeypatch):
    example = f"Literal example: {QWEN} is the syntax."
    assert extract_dsml_tool_calls(example) == ([], example)
    raw = f"{QWEN}<function=web_search>" + '{"query":"cut'
    assert extract_dsml_tool_calls(raw) == ([], raw)
    registry, context = _Registry(), _context()
    client = _ScriptedChatClient([
        [_llm_chunk(content=c) for c in raw],
        [_llm_chunk(content="Done.")],
    ])
    await _run(_pipeline(monkeypatch, client, registry), context)
    assert registry.executed == []
    _assert_pairs(context.runtime.model_turn["messages"])


@pytest.mark.parametrize("fragment", ["<tool_call>", QWEN])
async def test_buffered_protocol_output_prevents_replay(monkeypatch, fragment):
    from httpx import ReadError

    from deeptutor.runtime.stream_bus import StreamBus

    attempts = []

    async def interrupted():
        yield _llm_chunk(content=fragment)
        raise ReadError("connection closed")

    async def create(**kwargs):
        attempts.append(kwargs)
        return interrupted()

    registry, bus = _Registry(), StreamBus()
    client = NS(chat=NS(completions=NS(create=create)))
    try:
        with pytest.raises(LLMProviderTransportError) as raised:
            await _pipeline(monkeypatch, client, registry).run(_context(), bus)
        assert raised.value.partial_response and len(attempts) == 1
        assert not registry.executed
    finally:
        await bus.close()


@pytest.mark.parametrize("choice", ["ask_user", "none"])
async def test_explicit_tool_choice_does_not_reinterpret_examples(monkeypatch, choice):
    literal = f"`{QWEN}`" if choice == "ask_user" else QWEN
    client = _ScriptedChatClient([[_llm_chunk(content=c) for c in literal]])
    registry = _Registry()
    pipeline = _pipeline(monkeypatch, client, registry)
    pipeline.initial_tool_choice = choice
    events = await _run(pipeline, _context())
    assert _answer_text(events) == literal
    assert not registry.executed


async def test_cancelling_again_during_rollback_waits_for_release(submission_service, monkeypatch):
    service, store, coordinator, registry, _ = submission_service
    runtime = registry.get(store)
    starting, rolling_back, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
    transition = store.transition_turn

    async def pause_start(*args):
        starting.set()
        await asyncio.Event().wait()

    async def pause_transition(*args, **kwargs):
        rolling_back.set()
        await finish.wait()
        return await transition(*args, **kwargs)

    monkeypatch.setattr(runtime, "_publish_live_event", pause_start)
    monkeypatch.setattr(store, "transition_turn", pause_transition)
    try:
        admission = asyncio.create_task(service.start_turn(
            {"content": "Hello", "client_submission_id": "cancel-twice"}
        ))
        await asyncio.wait_for(starting.wait(), 10)
        admission.cancel()
        await asyncio.wait_for(rolling_back.wait(), 10)
        admission.cancel()
        await asyncio.sleep(0)
        assert not admission.done()
        finish.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(admission, 10)
        row = await store.submission_turn("cancel-twice")
        assert row["status"] == "cancelled" and not runtime._executions
        assert await coordinator.get_lease(row["id"]) is None
    finally:
        finish.set()
        await registry.close()
        await coordinator.close()
