"""P2-A invariants for structured retries and turn-scoped language."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace as NS

import pytest

from deeptutor.services.llm.reasoning_params import RETRY_REASONING_EFFORT
from deeptutor.services.llm.structured_retry import (
    json_payload_is_usable,
    json_with_reasoning_retry,
    payload_with_reasoning_retry,
)


def _runner(*results):
    attempts = []

    async def run(effort):
        result = results[len(attempts)]
        attempts.append(effort)
        if isinstance(result, BaseException):
            raise result
        return json.dumps(result)

    return run, attempts


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [False, 0, [], 0.0])
@pytest.mark.parametrize("typed", [False, True])
async def test_c11_legitimate_false_values_cost_one_request(value, typed):
    run, attempts = _runner({"answer": value})
    result = await json_with_reasoning_retry(
        run,
        expected_key="answer",
        expected_type=type(value) if typed else None,
    )
    assert result["answer"] == value and type(result["answer"]) is type(value)
    assert json_payload_is_usable(result, "answer")
    assert attempts == [None]


@pytest.mark.asyncio
async def test_c11_strict_missing_twice_and_legacy_loose_result():
    for strict in (False, True):
        run, attempts = _runner({"notes": "first"}, {"other": "second"})
        got = await json_with_reasoning_retry(run, expected_key="answer", strict=strict)
        assert got == ({} if strict else {"notes": "first"})
        assert attempts == [None, RETRY_REASONING_EFFORT]
    run, attempts = _runner({"notes": 1}, {"answer": "wrong"})
    assert await json_with_reasoning_retry(run, expected_key="answer", expected_type=list) == {}
    assert attempts == [None, RETRY_REASONING_EFFORT]
    run, attempts = _runner({"answer": False}, {"answer": 0})
    result = await json_with_reasoning_retry(run, expected_key="answer", expected_type=int)
    assert type(result["answer"]) is int and attempts == [None, RETRY_REASONING_EFFORT]
    run, _ = _runner({"wrong": True}, {"still_wrong": True})
    assert (
        await payload_with_reasoning_retry(
            run,
            is_usable=lambda data: isinstance(data, list),
            strict=True,
        )
        is None
    )


@pytest.mark.asyncio
async def test_c11_queued_cancellation_between_attempts_prevents_another_request():
    calls = []

    async def run(effort):
        calls.append(effort)
        asyncio.get_running_loop().call_soon(asyncio.current_task().cancel)
        return '{"notes": "no answer"}'

    with pytest.raises(asyncio.CancelledError):
        await asyncio.create_task(
            json_with_reasoning_retry(run, expected_key="answer", strict=True)
        )
    assert calls == [None]


@pytest.mark.asyncio
async def test_c11_partial_unknown_delivery_and_second_attempt_failures_propagate():
    from deeptutor.services.llm.exceptions import LLMOperationPaused, LLMProviderTransportError

    for failure in (
        LLMOperationPaused("unknown"),
        LLMProviderTransportError("broken", partial_response=True),
    ):
        run, calls = _runner(failure)
        with pytest.raises(type(failure)) as caught:
            await json_with_reasoning_retry(run, expected_key="answer", strict=True)
        assert caught.value is failure and calls == [None]
    for failure in (TimeoutError(), asyncio.CancelledError()):
        run, calls = _runner({"wrong": True}, failure)
        with pytest.raises(type(failure)) as caught:
            await json_with_reasoning_retry(run, expected_key="answer", strict=True)
        assert caught.value is failure and calls == [None, RETRY_REASONING_EFFORT]


@pytest.mark.asyncio
@pytest.mark.parametrize("action,key", [("guide", "steps"), ("explain", "terms")])
async def test_c11_reading_consumers_reject_wrong_type_and_missing_key(monkeypatch, action, key):
    from deeptutor.reading import study_guidance, vocabulary
    from tests.reading.test_study_guidance import _context

    if action == "guide":
        module, extension = study_guidance, study_guidance.StudyGuidanceExtension()
    else:
        module, extension = vocabulary, vocabulary.VocabularyExtension()
    calls = []

    async def complete(**kwargs):
        calls.append(kwargs)
        return json.dumps({key: "wrong type"} if len(calls) == 1 else {"notes": "missing"})

    monkeypatch.setattr(module, "complete", complete)
    with pytest.raises(ValueError, match="invalid JSON"):
        await extension.run_action(action, _context())
    assert [call["reasoning_effort"] for call in calls] == [None, RETRY_REASONING_EFFORT]
    assert all(call["max_retries"] == 0 for call in calls)
    assert calls[0]["prompt"] == calls[1]["prompt"]


@pytest.mark.asyncio
async def test_c11_cannot_escape_the_callers_operation_or_budget():
    from deeptutor.services.llm.metrics import current_operation, operation_usage_scope
    from deeptutor.services.model_router.budget import BudgetExceeded

    calls = []

    async def run(effort):
        calls.append((current_operation.get(), asyncio.current_task(), effort))
        if effort:
            raise BudgetExceeded("monthly_budget_exceeded")
        return '{"unrelated": 1}'

    original = current_operation.get()
    with (
        pytest.raises(BudgetExceeded),
        operation_usage_scope(task_kind="reading_quiz") as operation,
    ):
        await json_with_reasoning_retry(run, expected_key="items", expected_type=list)
    assert calls == [
        (operation, asyncio.current_task(), effort) for effort in (None, RETRY_REASONING_EFFORT)
    ]
    assert operation.status == "failed" and current_operation.get() is original


# D1. None of the simulated upstream text is a public failure message.
_PRIVATE = "UPSTREAM_BODY_DO_NOT_ECHO API key=sk-secret"


async def _orchestrate(capability, language):
    from deeptutor.core.context import UnifiedContext
    from deeptutor.runtime.orchestrator import ChatOrchestrator

    context = UnifiedContext(
        session_id="chat",
        user_message="题目",
        language=language,
        metadata={"reply_language_fixed": True, "reply_language": language},
    )
    events = [
        event.to_dict() async for event in ChatOrchestrator({"chat": capability}).handle(context)
    ]
    assert _PRIVATE not in json.dumps(events)
    assert [event["type"] for event in events[-2:]] == ["error", "done"]
    assert events[-2]["metadata"]["turn_terminal"]
    assert events[-1]["metadata"]["status"] == "failed"
    return events


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "zh"])
@pytest.mark.parametrize("strategy", ["single", "free_failover"])
async def test_d1_cooldown_is_for_this_route_and_language(monkeypatch, language, strategy):
    from deeptutor.core.response_languages import current_reply_language
    from deeptutor.multi_user import context, model_access
    from deeptutor.services.llm.exceptions import LLMCircuitBreakerError
    from deeptutor.services.model_router import runtime
    from deeptutor.services.model_router.policy import ModelRouter

    router = ModelRouter(clock=lambda: 10.0)
    for provider, wait in (("a", 15), ("b", 6.1), ("excluded", 1)):
        router.transient_failure("learner", provider, retry_after=wait)
    monkeypatch.setattr(runtime, "_router", router)
    monkeypatch.setattr(runtime, "_level", lambda: 0)
    monkeypatch.setattr(runtime, "get_policy", lambda: dict(strategy=strategy, models=[], tasks={}))
    monkeypatch.setattr(runtime, "apply_model_capability_policy", lambda config, **kw: config)
    monkeypatch.setattr(context, "current_account_id", lambda: "learner")
    monkeypatch.setattr(model_access, "apply_allowed_llm_selection", lambda choice: choice)
    monkeypatch.setattr(
        model_access,
        "allowed_llm_options",
        lambda: {
            "options": [
                dict(
                    profile_id=provider, model_id="small", provider="openai", supports_vision=False
                )
                for provider in ("a", "b")
            ]
        },
    )
    primary = NS(profile_id="a", model_id="small", binding="openai")
    delay = 15 if strategy == "single" else 6.1
    display_seconds = 15 if strategy == "single" else 7

    async def run(_context, _bus):
        assert current_reply_language() == language
        try:
            await runtime.run_routed(primary, lambda *_: pytest.fail("cooldown dispatched"))
        except LLMCircuitBreakerError as exc:
            assert ("冷却" if language == "zh" else "cooling down") in str(exc)
            raise

    events = await _orchestrate(NS(run=run), language)
    message = events[-2]["content"]
    assert (
        f"{display_seconds} 秒" if language == "zh" else f"{display_seconds} seconds"
    ) in message
    assert ("cooling down" in message) is (language == "en")
    for event in events[-2:]:
        assert event["metadata"]["error_code"] == "provider_cooldown"
        assert event["metadata"]["retry_after_seconds"] == pytest.approx(delay)
        assert event["metadata"]["retryable"] is True
    assert current_reply_language() == "en"


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("container", [True, False])
async def test_d1_connection_error_local_help_survives_orchestrator(
    monkeypatch,
    language,
    container,
    caplog,
):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.agents.loop import agent_loop
    from deeptutor.services.llm import utils
    from tests.agents.chat.test_agent_loop import _Registry

    calls = []

    async def fail(**_kwargs):
        calls.append(1)
        raise ConnectionError(_PRIVATE)

    monkeypatch.setattr(utils, "running_in_container", lambda: container)
    monkeypatch.setattr(agent_loop, "_PROVIDER_RETRY_DELAYS", (0,))
    pipeline = AgenticChatPipeline(language=language)
    pipeline.registry = _Registry()
    pipeline.base_url = "http://user:pass@localhost:11434/private?token=secrettoken"
    client = NS(chat=NS(completions=NS(create=fail)))
    monkeypatch.setattr(pipeline, "_build_openai_client", lambda: client)
    monkeypatch.setattr(pipeline, "_compose_enabled_tools", lambda _: [])
    events = await _orchestrate(pipeline, language)
    message = events[-2]["content"]
    assert len(calls) == 2
    assert "localhost:11434" in message
    assert ("host.docker.internal" if container else "ollama serve") in message
    assert ("无法连接模型服务" if language == "zh" else "Unable to reach") in message
    advice = ("容器", "container") if container else ("启动本地模型服务", "local model server")
    assert advice[language == "en"] in message
    for leak in ("secrettoken", "user:pass", "/private", _PRIVATE):
        assert leak not in json.dumps(events) + caplog.text
    assert "Please retry" not in message or language == "en"
    assert utils.unreachable_endpoint_hint("http://localhost:invalid/v1", language) == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "zh"])
@pytest.mark.parametrize("case", ["partial", "throttle", "context", "unexpected"])
async def test_d1_direct_orchestrator_emits_safe_fields_only(language, case, caplog):
    from deeptutor.services.llm.exceptions import LLMProviderTransportError

    async def run(_context, bus):
        if case == "partial":
            await bus.content("prefix", source="chat")
            raise LLMProviderTransportError(_PRIVATE, partial_response=True)
        exc = RuntimeError(_PRIVATE)
        if case == "throttle":
            exc.response = NS(status_code=429, headers={"Retry-After": "3.1", "Cookie": _PRIVATE})
            exc.retryable = True
        if case == "context":
            exc.error_code = "context_length_exceeded"
            exc.retryable = False
        if case == "unexpected":
            exc.error_code = _PRIVATE
            exc.retry_after_seconds = float("inf")
        raise exc

    events = await _orchestrate(NS(run=run), language)
    assert _PRIVATE not in caplog.text
    message = events[-2]["content"]
    expected = {
        "partial": ("中断", "interrupted"),
        "throttle": ("4 秒", "4 seconds"),
        "context": ("上下文窗口", "context window"),
        "unexpected": ("未能完成", "could not be completed"),
    }
    assert expected[case][language == "en"] in message
    assert message.isascii() == (language == "en")
    if case == "partial":
        assert [e["content"] for e in events if e["type"] == "content"] == ["prefix"]
    for event in events[-2:]:
        meta = event["metadata"]
        if case == "partial":
            assert meta["partial_response"] is True
            assert meta["error_code"] == "provider_transport"
        if case == "throttle":
            assert meta["retry_after_seconds"] == 3.1 and meta["http_status"] == 429
        if case == "unexpected":
            assert "retry_after_seconds" not in meta and "error_code" not in meta
        if case == "context":
            assert meta["retryable"] is False and meta["error_code"] == "context_length_exceeded"


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("scenario", ["legacy", "worker", "synthesized"])
async def test_d1_worker_loss_and_dirty_legacy_replay_never_reuse_raw_text(
    tmp_path,
    language,
    scenario,
):
    from deeptutor.runtime.coordination import MemoryCoordinator
    from deeptutor.runtime.coordination.recovery import TurnRecoveryService
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager
    from deeptutor.services.session.turns.subscription import CoordinatedEvents, stream_turn

    store = SQLiteSessionStore(tmp_path / "recovery.db")
    coordinator = MemoryCoordinator()
    session = await store.ensure_session(None)
    turn = await store.begin_turn(session["id"], capability="chat")
    tid = turn["id"]
    preferences = {"language": "zh" if language == "en" else "en"}
    await store.update_session_preferences(session["id"], preferences)
    await store.append_events(
        tid,
        [
            {
                "type": "session",
                "source": "turn_runtime",
                "metadata": {"_reply_language": language},
            },
            {"type": "content", "content": "prefix"},
        ],
    )
    if scenario == "worker":
        assert await TurnRecoveryService(coordinator, store).recover_once() == 1
        code = "worker_lost"
    else:
        code = "provider_transport" if scenario == "legacy" else "server_shutdown"
        assert await store.transition_turn(
            tid, "failed", error=_PRIVATE, failure_code=code, retryable=True
        )
        if scenario == "legacy":
            meta = dict(
                status="failed",
                error_code=code,
                error=_PRIVATE,
                retryable=True,
                body=_PRIVATE,
                retry_after_seconds=9.25,
                partial_response=True,
            )
            await store.append_events(
                tid,
                [
                    {
                        "type": "error",
                        "content": _PRIVATE,
                        "metadata": {**meta, "turn_terminal": True},
                    },
                    {"type": "done", "content": _PRIVATE, "metadata": meta},
                ],
            )

    runtime = TurnRuntimeManager(store)
    for coordinated in (False, True):
        for cursor in (0, 2):
            source = CoordinatedEvents(MemoryCoordinator(), tid)
            stream = (
                stream_turn(store, tid, cursor, source)
                if coordinated
                else runtime.subscribe_turn(tid, cursor)
            )
            events = [e async for e in stream]
            assert _PRIVATE not in json.dumps(events)
            assert "_reply_language" not in json.dumps(events)
            assert [e["content"] for e in events if e["type"] == "content"] == (
                [] if cursor else ["prefix"]
            )
            assert [e["type"] for e in events[-2:]] == ["error", "done"]
            assert [e["seq"] for e in events[-2:]] == [3, 4]
            error, done = events[-2:]
            assert error["metadata"]["error_code"] == done["metadata"]["error_code"] == code
            assert error["metadata"]["turn_terminal"] is True
            assert done["content"] == ""
            message = error["content"]
            assert message.isascii() == (language == "en")
            if scenario == "worker":
                assert ("服务已断开" if language == "zh" else "worker") in message
                assert message == (await store.get_turn(tid))["error"]
            if scenario == "synthesized":
                assert ("关闭" if language == "zh" else "shutdown") in message
                assert done["metadata"]["synthesized"] is True
            if scenario == "legacy":
                assert ("10 秒" if language == "zh" else "10 seconds") in message
                for e in events[-2:]:
                    assert e["metadata"]["retry_after_seconds"] == 9.25
                    assert e["metadata"]["partial_response"] is True
                    assert e["metadata"]["error"] == message
    (orphan,) = await store.list_orphaned_failed_turns(session["id"])
    assert orphan["error"] == message
    if scenario == "legacy":
        mid = await store.add_message(session["id"], "assistant", "prefix")
        assert await store.link_turn_message(tid, mid)
        detail = await store.get_session_with_messages(session["id"])
        page = await store.get_message_trace(session["id"], mid, after_seq=2)
        for view in (detail["messages"][-1], page):
            assert _PRIVATE not in json.dumps(view)
            assert [e["content"] for e in view["events"][-2:]] == [message, ""]
            assert view["events"][-1]["metadata"]["partial_response"] is True
    await runtime.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "zh"])
async def test_d1_old_snapshot_and_preference_fallback_without_an_admission_event(
    tmp_path, language
):
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager

    store = SQLiteSessionStore(tmp_path / "old.db")
    runtime = TurnRuntimeManager(store)
    session = await store.ensure_session(None)
    other = "en" if language == "zh" else "zh"
    for with_user_snapshot in (True, False):
        turn = await store.begin_turn(session["id"], capability="chat")
        tid = turn["id"]
        if with_user_snapshot:
            await store.add_message(
                session_id=session["id"],
                role="user",
                content="question",
                metadata={"turn_id": tid, "request_snapshot": {"language": language}},
            )
        await store.update_session_preferences(
            session["id"],
            {
                "language": other,
                "reply_language_override": other if with_user_snapshot else language,
            },
        )
        assert await store.transition_turn(tid, "failed", error=_PRIVATE)
        events = [e async for e in runtime.subscribe_turn(tid)]
        assert [e["type"] for e in events] == ["error", "done"]
        assert _PRIVATE not in json.dumps(events)
        assert events[0]["content"].isascii() == (language == "en")
        # Older journal entries with only a status on the turn row, or
        # previews embedded directly in assistant messages, bypass streaming.
        await store.append_events(
            tid,
            [
                {"type": "error", "content": _PRIVATE},
                {"type": "done", "content": _PRIVATE},
            ],
        )
        mid = await store.add_message(session["id"], "assistant", "prefix")
        assert await store.link_turn_message(tid, mid)
        trace = await store.get_message_trace(session["id"], mid, limit=1)
        assert trace["complete"] is False and trace["next_seq"] == 1
        assert trace["events"][0]["content"].isascii() == (language == "en")
        assert _PRIVATE not in json.dumps(trace)
        if not with_user_snapshot:
            await store.add_message(
                session["id"],
                "assistant",
                "old answer",
                events=[
                    {"type": "error", "content": _PRIVATE, "metadata": {"turn_terminal": True}},
                    {"type": "done", "metadata": {"status": "failed", "error": _PRIVATE}},
                ],
            )
            detail = await store.get_session_with_messages(session["id"])
            assert _PRIVATE not in json.dumps(detail)
            old_tail = detail["messages"][-1]["events"]
            assert old_tail[0]["content"] == old_tail[1]["metadata"]["error"]
            assert old_tail[0]["content"].isascii() == (language == "en")
    await runtime.close()


def _offline_runtime(monkeypatch, tmp_path, execute):
    """Keep real admission, teaching, ownership, SQLite and subscription paths."""
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager
    from tests.services.session.test_capability_routing import _configure_runtime, _noop_async

    _configure_runtime(monkeypatch, {"global_enabled": False}, tmp_path)
    runtime = TurnRuntimeManager(
        SQLiteSessionStore(tmp_path / "runtime.db"), turn_engine=NS(execute=execute)
    )
    monkeypatch.setattr(runtime, "_maybe_generate_session_title", _noop_async)
    return runtime


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize(
    "ending", ["shutdown", "cancel", "direct", "terminal", "truncated", "done_only"]
)
async def test_d1_real_executor_stream_reopen_and_persisted_prefix(
    tmp_path,
    monkeypatch,
    language,
    ending,
    caplog,
):
    from deeptutor.core.stream import StreamEvent, StreamEventType
    from deeptutor.services.llm.exceptions import LLMProviderTransportError
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager

    parked = asyncio.Event()
    resume = asyncio.Event()

    async def execute(context):
        yield StreamEvent(type=StreamEventType.CONTENT, content="visible")
        parked.set()
        await resume.wait()
        if ending == "direct":
            raise LLMProviderTransportError(_PRIVATE, partial_response=True)
        if ending == "truncated":
            yield StreamEvent(
                type=StreamEventType.RESULT,
                metadata={"engine": "agent_loop", "response": "visible", "completed": False},
            )
        code = "capability_incomplete" if ending == "truncated" else "provider_transport"
        meta = {"status": "failed", "error_code": code, "retryable": True, "partial_response": True}
        if ending == "done_only":
            yield StreamEvent(
                type=StreamEventType.DONE,
                content=_PRIVATE,
                metadata={
                    **meta,
                    "error": _PRIVATE,
                    "response_body": _PRIVATE,
                },
            )
            return
        yield StreamEvent(
            type=StreamEventType.ERROR, content=_PRIVATE, metadata={"turn_terminal": True, **meta}
        )
        yield StreamEvent(type=StreamEventType.DONE, metadata={**meta, "error": _PRIVATE})

    runtime = _offline_runtime(monkeypatch, tmp_path, execute)
    account = "en" if language == "zh" else "zh"
    session, turn = await runtime.start_turn(
        {
            "content": "Hello",
            "language": account,
            "reply_language_override": language,
        }
    )
    tid = turn["id"]
    execution = runtime._executions[tid]

    async def collect():
        return [e async for e in runtime.subscribe_turn(tid)]

    live = asyncio.create_task(collect())
    await asyncio.wait_for(parked.wait(), timeout=15)
    assert execution.subscribers
    if ending == "shutdown":
        await runtime.close()
    else:
        if ending == "cancel":
            assert await runtime.cancel_turn(tid)
        else:
            resume.set()
            await execution.task
        await runtime.close()

    events = await asyncio.wait_for(live, timeout=5)
    reopened = SQLiteSessionStore(tmp_path / "runtime.db")
    playback = TurnRuntimeManager(reopened)
    row = await reopened.get_turn(tid)
    await reopened.update_session_preferences(session["id"], {"reply_language_override": account})
    replayed = [e async for e in playback.subscribe_turn(tid, after_seq=1)]
    raw = await reopened.get_turn_events(tid)
    assert _PRIVATE not in caplog.text + json.dumps([row, raw, events, replayed])
    assert raw == events
    assert replayed == [event for event in raw if event["seq"] > 1]
    expected = {
        "shutdown": ("server_shutdown", "服务正在关闭", "Server shutdown"),
        "cancel": ("", "已取消", "cancelled"),
        "direct": ("provider_transport", "中断", "interrupted"),
        "terminal": ("provider_transport", "中断", "interrupted"),
        "done_only": ("provider_transport", "中断", "interrupted"),
        "truncated": ("capability_incomplete", "未完成", "did not complete"),
    }[ending]
    assert row["failure_code"] == expected[0]
    assert row["status"] == ("cancelled" if ending == "cancel" else "failed")
    message = (await reopened.get_last_message(session["id"], role="assistant"))["content"]
    assert message == "visible"
    for stream in (events, replayed, raw):
        assert [e["content"] for e in stream if e["type"] == "content"] == ["visible"]
        done = stream[-1]
        assert done["type"] == "done" and done["content"] == ""
        assert done["metadata"]["error_code"] == expected[0]
        assert expected[1 if language == "zh" else 2] in row["error"]
        assert done["metadata"]["status"] == row["status"]
        assert done["metadata"]["partial_response"] is True
        if ending == "done_only":
            assert done["metadata"]["error"] == row["error"]
            assert not any(e["type"] == "error" for e in stream)
        else:
            error = stream[-2]
            assert error["type"] == "error"
            assert error["metadata"]["error_code"] == expected[0]
            assert error["content"] == row["error"]
    await playback.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("shutdown", [False, True])
async def test_d1_stop_immediately_after_admission_keeps_a_localized_terminal(
    tmp_path,
    monkeypatch,
    shutdown,
):
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    calls = []

    async def execute(_context):
        calls.append(1)
        yield None

    runtime = _offline_runtime(monkeypatch, tmp_path, execute)
    _, turn = await runtime.start_turn(
        {"content": "Start", "language": "en", "reply_language_override": "zh"}
    )
    # No scheduling yield between admission and stop. The user row may not exist yet.
    tid = turn["id"]
    if not shutdown:
        assert await runtime.cancel_turn(tid)
    await runtime.close()
    store = SQLiteSessionStore(tmp_path / "runtime.db")
    row = await store.get_turn(tid)
    assert row["status"] == ("failed" if shutdown else "cancelled")
    assert row["failure_code"] == ("server_shutdown" if shutdown else "")
    assert ("关闭" if shutdown else "已取消") in row["error"]
    assert not calls
    events = await store.get_turn_events(tid)
    assert [e["type"] for e in events][-2:] == ["error", "done"]
    assert events[-2]["content"] == row["error"]


# D2. Teach, retry and finish in the language admitted for the turn.
@pytest.mark.parametrize(
    "account,text,fixed,expected",
    [
        ("en", "请解释这道中文题目", None, "en"),
        ("zh", "Explain this English passage.", None, "zh"),
        ("auto", "解释题目", None, "zh"),
        ("en", "Please reply in Chinese. Example", None, "zh"),
        ("zh", "请用英文回答。说明这个公式。", None, "en"),
        ("zh", "请用英文回答", "zh", "zh"),
        ("en", "Please answer in Chinese", "en", "en"),
        ("zh", "“请用英文回答”是这里引用的一句原话。", None, "zh"),
        ("en", "The sample reads:\n~~~\nPlease answer in Chinese.\n~~~\n", None, "en"),
        ("zh", "> Please answer in English.\n这是什么意思？", None, "zh"),
        ("zh", "Please use English.", None, "en"),
        ("zh", "这道题请用英语来讲解。", None, "en"),
        ("en", "Use Chinese remainder theorem to solve this.", None, "en"),
        ("zh", "Can you explain this in English?", None, "en"),
        ("en", "用英文。中文回答", None, "zh"),
        ("en", "请使用 中文回答", None, "zh"),
        ("zh", "请用英文回答。请改用中文解释。", None, "zh"),
    ],
)
def test_d2_pasted_source_never_overrides_a_fixed_choice(account, text, fixed, expected):
    from deeptutor.core.response_languages import resolve_reply_language

    assert resolve_reply_language(account, text, fixed=fixed) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fixed,account,question",
    [("en", "zh", "求解方程 x + 1 = 2"), ("zh", "en", "Solve the equation x + 1 = 2.")],
)
async def test_d2_pedagogy_short_steps_reference_and_fallback_prompt_agree(
    monkeypatch,
    tmp_path,
    fixed,
    account,
    question,
):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.core import response_languages
    from deeptutor.core.stream import StreamEvent, StreamEventType
    from deeptutor.services.cognition import explanation_router, pedagogy_policy
    from deeptutor.services.practice import tutor_guard
    from deeptutor.services.practice.closed_loop_engine import pedagogy
    from deeptutor.services.prompt.language import language_directive

    languages = []
    admissions = []
    captured = []
    stages = []
    original = response_languages.resolve_reply_language
    decide = pedagogy.decide_feynman_one_bite_stage

    def resolve(*args, **kw):
        admissions.append((args, kw))
        return original(*args, **kw)

    def one_step(**kw):
        return decide(**kw).model_copy(
            update={
                "stage": "one_bite_step",
                "one_bite_step_index": 1,
                "one_bite_has_more": True,
            }
        )

    def record(module, name):
        target = getattr(module, name)

        def collect(*args, **kw):
            languages.append((name, kw["language"]))
            return target(*args, **kw)

        monkeypatch.setattr(module, name, collect)

    async def solve(*args, **kw):
        languages.append(("reference", kw["language"]))
        return {"final_answer": "1"}

    async def execute(context):
        await asyncio.sleep(0)
        # A rerouted client can start with the opposite default.
        fallback = AgenticChatPipeline(language=account)
        prompt = fallback._build_system_prompt([], context)
        captured.append((context, fallback, prompt, response_languages.current_reply_language()))
        stages.append(context.metadata["turn_pedagogy_snapshot"])
        yield StreamEvent(
            type=StreamEventType.ERROR,
            content=_PRIVATE,
            metadata={
                "turn_terminal": True,
                "status": "failed",
                "error_code": "provider_transport",
                "retryable": True,
            },
        )
        yield StreamEvent(type=StreamEventType.DONE, metadata={"status": "failed"})

    runtime = _offline_runtime(monkeypatch, tmp_path, execute)
    monkeypatch.setattr(response_languages, "resolve_reply_language", resolve)
    monkeypatch.setattr(pedagogy, "decide_feynman_one_bite_stage", one_step)
    monkeypatch.setattr(tutor_guard, "solve_reference_solution", solve)
    record(pedagogy_policy, "compile_interaction_policy")
    record(explanation_router, "route_explanation_move")
    record(tutor_guard, "StreamingSpoilerGate")
    session, turn = await runtime.start_turn(
        {
            "content": question,
            "guidance_policy": "strict_lock",
            "language": account,
            "reply_language_override": fixed,
        }
    )
    task = runtime._executions[turn["id"]].task
    events = [e async for e in runtime.subscribe_turn(turn["id"])]
    await task
    assert len(admissions) == 1
    assert len(captured) == 1
    context, pipeline, prompt, scoped = captured[0]
    assert context.language == pipeline.language == scoped == fixed
    assert context.metadata["reply_language"] == fixed
    assert context.metadata["reply_language_fixed"] is True
    assert prompt.endswith(language_directive(fixed).strip())
    assert ("你是 Lucern" if fixed == "zh" else "You are Lucern") in prompt
    assert ("一次一小块" if fixed == "zh" else "One-Bite Step 1") in stages[0]
    assert {name for name, _ in languages} == {
        "reference",
        "compile_interaction_policy",
        "route_explanation_move",
        "StreamingSpoilerGate",
    }
    assert all(language == fixed for _, language in languages)
    assert ("无法连接" if fixed == "zh" else "Unable to reach") in events[-2]["content"]
    assert (await runtime.store.get_session(session["id"]))["preferences"]["language"] == account
    assert response_languages.current_reply_language() == "en"
    await runtime.close()


@pytest.mark.asyncio
async def test_d2_clear_temporary_switch_regenerate_and_resend_keep_separate_choices(
    monkeypatch,
    tmp_path,
):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.core.response_languages import current_reply_language
    from deeptutor.core.stream import StreamEvent, StreamEventType
    from deeptutor.services.prompt.language import language_directive

    seen = []

    async def execute(context):
        prompt = AgenticChatPipeline(language="zh")._build_system_prompt([], context)
        seen.append(
            (
                context.language,
                context.metadata["reply_language_fixed"],
                current_reply_language(),
                prompt,
            )
        )
        yield StreamEvent(type=StreamEventType.CONTENT, content="OK")
        yield StreamEvent(type=StreamEventType.DONE, metadata={"status": "completed"})

    runtime = _offline_runtime(monkeypatch, tmp_path, execute)
    session = await runtime.store.ensure_session(None)
    sid = session["id"]

    async def check(start, language, fixed):
        _, turn = await start
        task = runtime._executions[turn["id"]].task
        events = [event async for event in runtime.subscribe_turn(turn["id"])]
        await task
        assert events[-1]["metadata"]["status"] == "completed"
        assert seen[-1][:3] == (language, fixed, language)
        assert seen[-1][3].endswith(
            language_directive(language, allow_user_override=not fixed).strip()
        )
        assert await runtime.store.get_turn_reply_language(turn["id"]) == language
        return turn["id"]

    def send(content, **fields):
        return runtime.start_turn(
            {"session_id": sid, "content": content, "language": "zh", **fields}
        )

    await check(send("汉字", reply_language_override="en"), "en", True)
    tid = await check(send("题干中引用了一个汉字。"), "en", True)
    snapshot = await runtime.store.get_turn_request_snapshot(sid, tid)
    assert snapshot["language"] == snapshot["replyLanguageOverride"] == "en"
    await check(runtime.regenerate_last_turn(sid), "en", True)
    await check(runtime.regenerate_last_turn(sid, {"reply_language_override": None}), "zh", False)
    await check(runtime.regenerate_last_turn(sid, {"replay_snapshot": True}), "en", True)
    await check(
        runtime.regenerate_last_turn(
            sid,
            {"replay_snapshot": True, "reply_language_override": None},
        ),
        "zh",
        False,
    )
    prefs = (await runtime.store.get_session(sid))["preferences"]
    assert prefs["reply_language_override"] is None and prefs["language"] == "zh"
    await check(send("请用英文回答。"), "en", False)
    await check(runtime.regenerate_last_turn(sid), "en", False)
    await check(send("Another question"), "zh", False)
    await check(send("请用中文回答。", reply_language_override="en"), "en", True)
    await check(send("Plain text", reply_language_override=None), "zh", False)
    assert len(seen) == 11
    await runtime.close()


@pytest.mark.asyncio
async def test_d2_real_route_failover_keeps_concurrent_reply_scopes_isolated(monkeypatch):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.core.context import UnifiedContext
    from deeptutor.core.response_languages import current_reply_language
    from deeptutor.multi_user import model_access
    from deeptutor.runtime.orchestrator import ChatOrchestrator
    from deeptutor.services.llm.exceptions import LLMProviderTransportError
    from deeptutor.services.model_router import runtime
    from deeptutor.services.model_router.policy import ModelRouter
    from deeptutor.services.prompt.language import language_directive

    configs = {
        name: NS(profile_id=name, model_id="small", binding="openai", model="model-" + name)
        for name in ("first", "backup")
    }
    monkeypatch.setattr(runtime, "_router", ModelRouter())
    monkeypatch.setattr(runtime, "_level", lambda: 0)
    monkeypatch.setattr(
        runtime, "get_policy", lambda: dict(strategy="free_failover", models=[], tasks={})
    )
    monkeypatch.setattr(runtime, "apply_model_capability_policy", lambda config, **kw: config)
    monkeypatch.setattr(model_access, "apply_allowed_llm_selection", lambda choice: choice)
    monkeypatch.setattr(
        model_access,
        "allowed_llm_options",
        lambda: {
            "options": [
                dict(profile_id=name, model_id="small", provider="openai", supports_vision=False)
                for name in configs
            ]
        },
    )
    monkeypatch.setattr(
        "deeptutor.services.model_selection.runtime.resolve_llm_config_for_selection",
        lambda choice: configs[choice["profile_id"]],
    )
    monkeypatch.setattr(
        "deeptutor.services.onboarding.trial_quota.invoke_with_trial_quota",
        lambda cfg, invoke, _: invoke(cfg),
    )
    calls = {"en": [], "zh": []}
    switches = {"en": [], "zh": []}
    both_entered = asyncio.Event()

    async def run(context, bus):
        language = context.language

        async def invoke(config):
            other = "zh" if language == "en" else "en"
            pipeline = AgenticChatPipeline(language=other)
            prompt = pipeline._build_system_prompt([], context)
            calls[language].append((config.profile_id, current_reply_language(), prompt))
            if config.profile_id == "first":
                if calls[other]:
                    both_entered.set()
                await asyncio.wait_for(both_entered.wait(), timeout=3)
                raise LLMProviderTransportError(_PRIVATE)
            return current_reply_language()

        answer = await runtime.run_routed(
            configs["first"], invoke, on_channel_switched=switches[language].append
        )
        await bus.content(answer, source="chat")

    async def collect(language):
        context = UnifiedContext(
            session_id=f"concurrent-{language}",
            user_message="题目",
            language=language,
            metadata={"reply_language_fixed": True, "reply_language": language},
        )
        events = [
            e.to_dict() async for e in ChatOrchestrator({"chat": NS(run=run)}).handle(context)
        ]
        assert [e["content"] for e in events if e["type"] == "content"] == [language]
        assert events[-1]["metadata"]["status"] == "completed"
        assert _PRIVATE not in json.dumps(events)

    await asyncio.gather(collect("en"), collect("zh"))
    for language, attempts in calls.items():
        assert [profile for profile, _, _ in attempts] == ["first", "backup"]
        assert all(scoped == language for _, scoped, _ in attempts)
        assert attempts[0][2] == attempts[1][2]
        assert attempts[0][2].endswith(language_directive(language).strip())
        assert [event["to_provider"] for event in switches[language]] == ["backup"]
    assert current_reply_language() == "en"
