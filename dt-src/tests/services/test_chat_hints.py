"""Focused tests for the home chat's dynamic composer line."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio

from deeptutor.services import chat_hints
from deeptutor.services.settings import starter_settings


@pytest_asyncio.fixture
async def saved_chat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from deeptutor.services import session
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store = SQLiteSessionStore(db_path=tmp_path / "chat.db")
    sid = (await store.create_session(title="Hint regression"))["session_id"]
    await store.add_message(sid, "user", "Explain conditional probability")
    await store.add_message(sid, "assistant", "P(B|A) = P(AB) / P(A), P(A) > 0.")
    monkeypatch.setattr(session, "get_session_store", lambda: store)
    monkeypatch.setattr(chat_hints, "_response_language", lambda: "en")
    calls = []

    async def generate(material, language):
        calls.append((material, language))
        return "Can you give an example?" if language == "en" else "能给我一个例子吗？"

    monkeypatch.setattr(chat_hints, "_call_llm", generate)
    return store, sid, calls


@pytest.mark.asyncio
async def test_completed_hint_survives_store_reopen_and_memory_expiry(saved_chat, monkeypatch):
    from deeptutor.services import session
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store, sid, calls = saved_chat
    before = await store.get_session(sid)
    first = await chat_hints.get_ask_hint(sid)
    monkeypatch.setattr(chat_hints._hint_cache, "now", lambda: first["generated_at"] + 3600)
    assert await chat_hints.get_ask_hint(sid) == first
    chat_hints._cache.clear()
    reopened = SQLiteSessionStore(db_path=store.db_path)
    monkeypatch.setattr(session, "get_session_store", lambda: reopened)
    second = await chat_hints.get_ask_hint(sid)
    assert first == second
    assert len(calls) == 1
    assert (await reopened.get_session(sid))["updated_at"] == before["updated_at"]


@pytest.mark.asyncio
async def test_language_change_does_not_reuse_previous_language(saved_chat, monkeypatch):
    _, sid, calls = saved_chat
    assert (await chat_hints.get_ask_hint(sid))["hint"] == "Can you give an example?"
    monkeypatch.setattr(chat_hints, "_response_language", lambda: "zh")
    assert (await chat_hints.get_ask_hint(sid))["hint"] == "能给我一个例子吗？"
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_same_message_count_with_changed_answer_invalidates_hint(saved_chat):
    store, sid, calls = saved_chat
    await chat_hints.get_ask_hint(sid)
    messages = await store.get_messages(sid)
    with store._connect() as db:
        db.execute("UPDATE messages SET content=? WHERE id=?", ("A revised explanation", messages[-1]["id"]))
    await chat_hints.get_ask_hint(sid)
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_unanswered_user_turn_does_not_generate_hint(saved_chat):
    store, sid, calls = saved_chat
    await store.add_message(sid, "user", "One more question")
    assert (await chat_hints.get_ask_hint(sid))["hint"] == ""
    assert calls == []


@pytest.mark.asyncio
async def test_concurrent_requests_share_one_generation_and_save(saved_chat, monkeypatch):
    store, sid, _ = saved_chat
    started, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def generate(*_args):
        nonlocal calls
        calls += 1
        started.set()
        await release.wait()
        return "Can you give an example?"

    monkeypatch.setattr(chat_hints, "_call_llm", generate)
    first = asyncio.create_task(chat_hints.get_ask_hint(sid))
    await started.wait()
    second = asyncio.create_task(chat_hints.get_ask_hint(sid))
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    release.set()
    result = await second
    chat_hints._cache.clear()
    assert await chat_hints.get_ask_hint(sid) == result
    assert calls == 1


@pytest.mark.asyncio
async def test_deleted_conversation_cannot_reappear_after_generation(saved_chat, monkeypatch):
    store, sid, _ = saved_chat
    started, release = asyncio.Event(), asyncio.Event()

    async def generate(*_args):
        started.set()
        await release.wait()
        return "Can you give an example?"

    monkeypatch.setattr(chat_hints, "_call_llm", generate)
    pending = asyncio.create_task(chat_hints.get_ask_hint(sid))
    await started.wait()
    await store.delete_session(sid)
    release.set()
    assert (await pending)["hint"] == ""
    assert await store.get_session(sid) is None


@pytest.mark.asyncio
async def test_same_id_and_transcript_in_another_store_does_not_share_cache(saved_chat, monkeypatch):
    from deeptutor.services import session
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store, sid, calls = saved_chat
    await chat_hints.get_ask_hint(sid)
    original = await chat_hints._collect(sid)
    other = SQLiteSessionStore(db_path=store.db_path.with_name("other-owner.db"))
    await other.create_session(session_id=sid)
    for message in await store.get_messages(sid):
        await other.add_message(sid, message["role"], message["content"])
    monkeypatch.setattr(session, "get_session_store", lambda: other)
    copied = await chat_hints._collect(sid)
    assert chat_hints._fingerprint(original, "en") == chat_hints._fingerprint(copied, "en")
    assert original.scope != copied.scope
    await chat_hints.get_ask_hint(sid)
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_corrupt_saved_hint_is_ignored_and_unrelated_preferences_survive(saved_chat):
    store, sid, calls = saved_chat
    await chat_hints.get_ask_hint(sid)
    prefs = (await store.get_session(sid))["preferences"]
    prefs[chat_hints._SAVED_HINT_KEY]["generated_at"] = "invalid"
    await store.update_session_preferences(sid, {**prefs, "custom_setting": {"enabled": False}})
    chat_hints._cache.clear()
    await chat_hints.get_ask_hint(sid)
    assert len(calls) == 2
    assert (await store.get_session(sid))["preferences"]["custom_setting"] == {"enabled": False}


@pytest.fixture(autouse=True)
def clear_hint_state() -> None:
    chat_hints._cache.clear()
    chat_hints._inflight.clear()


@pytest.fixture(autouse=True)
def hint_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    # Keep the tests off whatever starters.json the machine running them has.
    monkeypatch.setattr(starter_settings, "ask_hint_enabled", lambda: True)


def _material() -> chat_hints._Material:
    return chat_hints._Material(
        transcript=[
            ("user", "How do retries work here?"),
            ("assistant", "It retries up to three times with backoff."),
        ],
        transcript_length=2,
    )


def test_sanitize_allows_non_question_lines() -> None:
    # Unlike the mastery/reading hints, this one must NOT require a question
    # mark — a plausible next turn is often a request, not a question.
    assert chat_hints._sanitize("Make the tone more casual", "en") == "Make the tone more casual"


def test_sanitize_rejects_meta_and_assistant_voice() -> None:
    assert chat_hints._sanitize("You could ask about the retry limit", "en") == ""
    assert chat_hints._sanitize("Sure, here's a more casual version.", "en") == ""
    assert chat_hints._sanitize("好的，这是更随意一点的版本。", "zh") == ""
    assert chat_hints._sanitize("你可以问问重试上限", "zh") == ""


def test_sanitize_rejects_echo_of_last_user_message() -> None:
    assert (
        chat_hints._sanitize("How do retries work here?", "en", "How do retries work here?") == ""
    )
    assert chat_hints._sanitize(
        "What happens after the third retry fails?",
        "en",
        "How do retries work here?",
    )


@pytest.mark.asyncio
async def test_empty_transcript_never_calls_the_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    async def call_llm(_material: chat_hints._Material, _language: str) -> str:
        nonlocal calls
        calls += 1
        return "should not be reached"

    monkeypatch.setattr(chat_hints, "_call_llm", call_llm)

    async def collect(_session_id: str) -> chat_hints._Material:
        return chat_hints._Material(transcript=[], transcript_length=0)

    monkeypatch.setattr(chat_hints, "_collect", collect)

    result = await chat_hints.get_ask_hint("session-1")

    assert result["hint"] == ""
    assert calls == 0


@pytest.mark.asyncio
async def test_cache_hit_does_not_invoke_llm_again(monkeypatch: pytest.MonkeyPatch) -> None:
    material = _material()
    calls = 0

    async def collect(_session_id: str) -> chat_hints._Material:
        return material

    async def call_llm(_material: chat_hints._Material, _language: str) -> str:
        nonlocal calls
        calls += 1
        return "What happens after the third retry fails?"

    monkeypatch.setattr(chat_hints, "_collect", collect)
    monkeypatch.setattr(chat_hints, "_call_llm", call_llm)
    monkeypatch.setattr(chat_hints, "_response_language", lambda: "en")

    first = await chat_hints.get_ask_hint("session-1")
    second = await chat_hints.get_ask_hint("session-1")

    assert first == second
    assert first["hint"] == "What happens after the third retry fails?"
    assert calls == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [asyncio.TimeoutError(), RuntimeError("model unavailable")],
    ids=["timeout", "failure"],
)
async def test_llm_failure_returns_empty_hint(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    async def collect(_session_id: str) -> chat_hints._Material:
        return _material()

    async def fail_llm(_material: chat_hints._Material, _language: str) -> str:
        raise error

    monkeypatch.setattr(chat_hints, "_collect", collect)
    monkeypatch.setattr(chat_hints, "_call_llm", fail_llm)
    monkeypatch.setattr(chat_hints, "_response_language", lambda: "en")

    result = await chat_hints.get_ask_hint("session-1")

    assert result["hint"] == ""


@pytest.mark.asyncio
async def test_turning_the_hint_off_skips_the_llm_and_the_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Off means nothing is offered — not even a line cached while it was on."""
    collected = 0
    calls = 0

    async def collect(_session_id: str) -> chat_hints._Material:
        nonlocal collected
        collected += 1
        return _material()

    async def call_llm(_material: chat_hints._Material, _language: str) -> str:
        nonlocal calls
        calls += 1
        return "What happens after the third retry fails?"

    monkeypatch.setattr(chat_hints, "_collect", collect)
    monkeypatch.setattr(chat_hints, "_call_llm", call_llm)
    monkeypatch.setattr(chat_hints, "_response_language", lambda: "en")

    cached = await chat_hints.get_ask_hint("session-1")
    assert cached["hint"]

    monkeypatch.setattr(starter_settings, "ask_hint_enabled", lambda: False)
    result = await chat_hints.get_ask_hint("session-1")

    assert result["hint"] == ""
    assert collected == 1
    assert calls == 1
