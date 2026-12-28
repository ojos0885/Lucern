from __future__ import annotations

import asyncio
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from deeptutor.services.session.turn_runtime import _sanitize_session_title


def test_sanitize_session_title_removes_reasoning_block() -> None:
    raw = "<think>\nNeed a concise title.\n</think>\n标题：AgenticRAG 定义"

    assert _sanitize_session_title(raw) == "AgenticRAG 定义"


def test_sanitize_session_title_falls_back_when_only_reasoning_remains() -> None:
    raw = "<think>\nStill deciding on the title."

    assert _sanitize_session_title(raw) == ""


def test_provider_errors_do_not_become_session_titles() -> None:
    """``llm_stream`` surfaces a provider failure as streamed content.

    A bad key therefore yields a short, well-formed string that the sanitizer
    happily trims and stores as the conversation's name, where it stays forever
    and follows the session into every list that shows it. Routing these to the
    existing "no title" fallback is what makes that impossible.
    """
    from deeptutor.services.session.turn_runtime import _looks_like_error_payload

    assert _looks_like_error_payload(
        "Error: {'message': 'Authentication Fails, Your api key: *** is invalid'}"
    )
    assert _looks_like_error_payload('{"error": {"code": 401}}')
    assert _looks_like_error_payload("错误：调用失败")
    assert _looks_like_error_payload("Traceback (most recent call last):")


def test_real_titles_survive_the_error_guard() -> None:
    """A false positive silently replaces a good title with a truncated question."""
    from deeptutor.services.session.turn_runtime import _looks_like_error_payload

    for title in (
        "操作系统概述",
        "Deadlock detection basics",
        "Error handling in Rust",
        "错误处理的三种模式",
        "",
    ):
        assert not _looks_like_error_payload(title), title


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [None, RuntimeError, asyncio.CancelledError])
async def test_title_usage_retains_owning_turn_without_mutating_answer_usage(
    monkeypatch, tmp_path, failure
) -> None:
    from deeptutor.services import llm
    from deeptutor.services.llm import metrics, usage_ledger
    from deeptutor.services.llm.attribution import current_call_attribution
    from deeptutor.services.session.turns.title_service import SessionTitleService

    ledger = tmp_path / "usage.sqlite3"
    monkeypatch.setattr(usage_ledger, "ledger_path", lambda: ledger)
    parent = metrics.TurnUsage(session_id="real-session", turn_id="real-turn", source="chat")
    parent.calls.append({"call_id": "existing-answer"})
    observed = []

    async def stream(**kwargs):
        collector = metrics.current_usage.get()
        observed.append(collector)
        assert collector is not parent
        assert current_call_attribution()["task_kind"] == "session_title"
        meter = metrics.CallMeasurement(model="fixture-model")
        if failure:
            meter.finish(status="interrupted" if failure is asyncio.CancelledError else "failed")
            raise failure("fixture")
        meter.finish(
            SimpleNamespace(
                usage={"prompt_tokens": 4, "completion_tokens": 2}, model="fixture-model"
            )
        )
        yield "概率密度归一化"

    monkeypatch.setattr(llm, "stream", stream)
    service = SessionTitleService()
    service.store = SimpleNamespace(
        get_session=AsyncMock(return_value={"title": "New conversation"}),
        get_messages=AsyncMock(
            return_value=[
                {"role": "user", "content": "求常数"},
                {"role": "assistant", "content": "归一化"},
            ]
        ),
        update_session_title=AsyncMock(),
    )
    service._publish_live_event = AsyncMock()
    token = metrics.current_usage.set(parent)
    try:
        call = service._maybe_generate_session_title(
            execution=SimpleNamespace(turn_id="real-turn"),
            session_id="real-session",
            ui_language="zh",
        )
        if failure is asyncio.CancelledError:
            with pytest.raises(asyncio.CancelledError):
                await call
        else:
            await call
        assert metrics.current_usage.get() is parent
        assert parent.calls == [{"call_id": "existing-answer"}]
        assert len(observed) == 1
        with sqlite3.connect(ledger) as conn:
            rows = conn.execute(
                "SELECT session_id,turn_id,source,usage_json FROM llm_calls"
            ).fetchall()
        assert len(rows) == 1
        session, turn, source, raw = rows[0]
        assert (session, turn, source) == ("real-session", "real-turn", "session_title")
        record = json.loads(raw)
        assert record["operation_id"] == "real-turn"
        assert record["task_kind"] == "session_title"
        assert record["prompt_version"] == "session-title-v1"
    finally:
        metrics.current_usage.reset(token)


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["rename", "delete", "soft_delete", "duplicate", "cancel"])
async def test_inflight_automatic_title_respects_the_live_session(tmp_path, monkeypatch, action):
    from deeptutor.services import llm
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turns.title_service import SessionTitleService

    store = SQLiteSessionStore(tmp_path / "sessions.db")
    other_writer = SQLiteSessionStore(store.db_path)
    session_id = (await store.create_session())["id"]
    await store.add_message(session_id, "user", "How do I read this formula?")
    await store.add_message(session_id, "assistant", "Read the denominator first.")
    service = SessionTitleService()
    service.store = store
    service._publish_live_event = AsyncMock()
    started, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def provider(**kwargs):
        calls.append(kwargs["max_tokens"])
        started.set()
        await release.wait()
        yield "Reading a formula"

    monkeypatch.setattr(llm, "stream", provider)

    def title(turn):
        return service._maybe_generate_session_title(
            execution=SimpleNamespace(turn_id=turn),
            session_id=session_id,
            ui_language="en",
        )

    first = asyncio.create_task(title("first"))
    try:
        await asyncio.wait_for(started.wait(), 3)
        if action == "rename":
            assert await other_writer.update_session_title(session_id, "My own title")
        elif action == "delete":
            assert await other_writer.delete_session(session_id)
        elif action == "soft_delete":
            assert await other_writer.soft_delete_session(session_id)
        elif action == "duplicate":
            second = asyncio.create_task(title("second"))
            await asyncio.wait_for(second, 2)
        elif action == "cancel":
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
        release.set()
        if action != "cancel":
            await asyncio.wait_for(first, 3)
        if action == "cancel":
            await title("retry")
        if action == "rename":
            assert (await store.get_session(session_id))["title"] == "My own title"
        if action == "soft_delete":
            assert (await store.get_session(session_id))["title"] == "New conversation"
            await title("already-in-recycle-bin")
        if action == "delete":
            assert await store.get_session(session_id) is None
        if action in ("rename", "delete", "soft_delete"):
            service._publish_live_event.assert_not_awaited()
        else:
            assert (await store.get_session(session_id))["title"] == "Reading a formula"
            service._publish_live_event.assert_awaited_once()
        assert len(calls) == (2 if action == "cancel" else 1)
    finally:
        release.set()
        await asyncio.gather(first, return_exceptions=True)


def test_generated_title_does_not_slice_inside_math_or_damage_currency():
    from deeptutor.services.session.turns.title_service import _heuristic_session_title

    formula = r"$\lim_{x \to 0} \frac{\int_0^x (e^{t^2}-1)\sin t\,dt}{x^4}$"
    prompt = f"求极限 {formula}。请陪我拆题，先别直接给答案。"
    actual = _heuristic_session_title(prompt)
    assert actual == f"求极限 {formula}"
    assert len(actual) <= 80
    for left, right in (("$", "$"), ("$$", "$$"), (r"\(", r"\)"), (r"\[", r"\]")):
        for intro in ("求极限 ", "", "说明 " * 12):
            long_formula = left + r"\int_0^x" + "t+" * 48 + r"1\,dt" + right
            title = _heuristic_session_title(intro + long_formula)
            if not intro:
                assert title == "∫…"
            assert title and len(title) <= 80
            assert left not in title and "\\int" not in title
            assert left not in _sanitize_session_title(intro + long_formula)
    assert _heuristic_session_title("$" + "a+b+" * 30 + "c$").startswith("a+b+")
    assert _heuristic_session_title("Price $25 per slot") == "Price $25 per slot"
    assert _heuristic_session_title("标题" * 40) == "标题" * 25 + "..."
    assert _heuristic_session_title("A" * 46 + " $x$ 比较") == "A" * 46 + " $x$" + "..."
