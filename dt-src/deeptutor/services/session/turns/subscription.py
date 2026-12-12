"""Durable turn replay shared by application sockets and standalone runtimes."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
import time

from deeptutor.services.llm.turn_errors import (
    failure_fields,
    failure_text,
    localized_terminal,
    terminal_failure_metadata,
)

from .._turn_runtime_shared import _LiveSubscriber

_LOCAL_POLL_SECONDS = 5.0
_TERMINAL = {"completed", "cancelled", "failed"}


class CoordinatedEvents:
    source = "turn_application"
    closed = False

    def __init__(self, coordinator, turn_id):
        self.coordinator = coordinator
        self.turn_id = turn_id

    async def read(self, after):
        return await self.coordinator.read_events(self.turn_id, after)

    async def owned(self):
        return await self.coordinator.get_lease(self.turn_id) is not None

    async def wait(self, after):
        wait = getattr(self.coordinator, "wait_for_events", None)
        if wait is None:
            await asyncio.sleep(0.1)
        else:
            await wait(self.turn_id, after, timeout=0.5)


class _LocalEvents:
    source = "turn_runtime"

    def __init__(self, execution, subscriber):
        self.execution = execution
        self.queue = subscriber.queue
        self.pending = list(execution.events) if execution is not None else []
        self.closed = False
        self.timed_out = False

    def accept(self, event):
        if event is None:
            self.closed = True
        else:
            self.pending.append(event)

    async def read(self, after):
        while not self.queue.empty():
            self.accept(self.queue.get_nowait())
        events, self.pending = self.pending, []
        return [event for event in events if event["seq"] > after]

    async def owned(self):
        return self.execution is not None and not self.closed and not self.timed_out

    async def wait(self, after):
        try:
            event = await asyncio.wait_for(self.queue.get(), _LOCAL_POLL_SECONDS)
        except TimeoutError:
            # Recheck durable recovery even if a dead producer left its queue open.
            self.timed_out = True
        else:
            self.timed_out = False
            self.accept(event)


@asynccontextmanager
async def local_events(runtime, turn_id):
    subscriber = _LiveSubscriber(queue=asyncio.Queue())
    async with runtime._lock:
        execution = runtime._executions.get(turn_id)
        if execution is not None:
            execution.subscribers.append(subscriber)
        source = _LocalEvents(execution, subscriber)
    try:
        yield source
    finally:
        if execution is not None:
            async with runtime._lock:
                if subscriber in execution.subscribers:
                    execution.subscribers.remove(subscriber)


async def stored_reply_language(store, turn) -> str:
    """Prefer the original choice. Legacy stores may have only session preferences."""
    session_id, turn_id = turn.get("session_id"), turn["id"]
    if turn.get("language"):
        return str(turn["language"])
    read = getattr(store, "get_turn_reply_language", None)
    if callable(read):
        with suppress(Exception):
            language = await read(turn_id)
            if language:
                return str(language)
    snapshot = turn.get("request_snapshot")
    read = getattr(store, "get_turn_request_snapshot", None)
    if not snapshot and session_id and callable(read):
        with suppress(Exception):
            snapshot = await read(session_id, turn_id)
    if isinstance(snapshot, dict) and snapshot.get("language"):
        return str(snapshot["language"])
    if session_id:
        with suppress(Exception):
            session = await store.get_session(session_id)
            preferences = (session or {}).get("preferences") or {}
            return str(
                preferences.get("reply_language_override") or preferences.get("language") or "en"
            )
    return "en"


async def stored_failure_text(store, turn, *, code="", status="failed"):
    return failure_text(
        await stored_reply_language(store, turn), {"status": status, "error_code": code}
    )


def _terminal_events(turn, seq, source, saw_error, language="en"):
    status = turn["status"]
    metadata = {"status": status, "synthesized": True}
    if source == "turn_application" or status == "failed":
        metadata.update(
            failure_fields(
                {
                    **turn,
                    "error_code": turn.get("failure_code") or "",
                    "retryable": bool(turn.get("retryable")),
                }
            )
        )
    error = failure_text(language, metadata) if status != "completed" else ""
    if turn.get("error") and error and source == "turn_runtime":
        metadata["error"] = error
    envelope = {
        "stage": "",
        "source": source,
        "session_id": turn.get("session_id", ""),
        "turn_id": turn["id"],
        "timestamp": time.time(),
    }
    if status == "failed" and not saw_error:
        seq += 1
        yield dict(
            envelope,
            type="error",
            content=error,
            seq=seq,
            metadata={**metadata, "turn_terminal": True},
        )
    yield dict(envelope, type="done", content="", seq=seq + 1, metadata=metadata)


async def stream_turn(store, turn_id, after_seq, source):
    """Replay committed rows, follow the owner's stream, then reconcile its final tail."""
    cursor = max(0, int(after_seq))
    turn = await store.get_turn(turn_id)
    if turn is None:
        return
    read_durable = store.get_turn_events if source.source == "turn_runtime" else store.get_events
    events = await read_durable(turn_id, cursor)
    done_at = None
    saw_error = False
    language = (getattr(getattr(source, "execution", None), "payload", None) or {}).get("language")
    while True:
        for event in events:
            seq = int(event.get("seq") or 0)
            if seq <= cursor:
                continue
            cursor = seq
            metadata = event.get("metadata") or {}
            kind = event.get("type")
            if kind == "session" and "_reply_language" in metadata:
                metadata = dict(metadata)
                saved = metadata.pop("_reply_language")
                if isinstance(saved, str) and saved:
                    language = saved
                event = {**event, "metadata": metadata}
            failure = terminal_failure_metadata(
                kind, metadata, status=turn.get("status"), code=turn.get("failure_code")
            )
            if failure is not None:
                saw_error |= kind == "error"
                language = language or await stored_reply_language(store, turn)
                content, metadata = localized_terminal(kind, language, failure)
                event = {**event, "content": content, "metadata": metadata}
            if kind == "done":
                done_at = time.monotonic()
            yield event
            if event.get("type") == "done" and metadata.get("status", "completed") != "completed":
                return

        events = await source.read(cursor)
        if events:
            continue
        owned = await source.owned()
        if not owned:
            events = await read_durable(turn_id, cursor)
            if events:
                continue
        if done_at is not None:
            # Titles and usage can follow a successful DONE until the owner exits.
            if not owned or time.monotonic() - done_at >= 30.0:
                return
        else:
            turn = await store.get_turn(turn_id)
            if turn is None:
                return
            if turn.get("status") in _TERMINAL and not owned:
                # Status may commit between reading the journal and observing the row.
                events = await read_durable(turn_id, cursor)
                if events:
                    continue
                if turn["status"] != "completed":
                    language = language or await stored_reply_language(store, turn)
                for event in _terminal_events(turn, cursor, source.source, saw_error, language):
                    yield event
                return
        if source.closed:
            return
        await source.wait(cursor)
