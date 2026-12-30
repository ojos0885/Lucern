"""
Stream Bus
==========

Async event channel that tools / capabilities emit into and consumers
(CLI renderer, WebSocket pusher, JSON writer) read from.

Usage::

    bus = StreamBus()

    # Producer side (inside a capability)
    await bus.emit(StreamEvent(type=StreamEventType.CONTENT, content="Hello"))

    # Consumer side
    async for event in bus.subscribe():
        print(event.content)
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from contextvars import Context
from dataclasses import replace
import json
from threading import Lock
from time import monotonic
from typing import Any, AsyncIterator

from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.core.trace import merge_trace_metadata


class _SubscriberQueue(asyncio.Queue[StreamEvent | None]):
    """Stage cross-loop deliveries in publication order until the owner runs."""

    def __init__(self, lock: Lock) -> None:
        super().__init__()
        self.lock = lock
        self.pending: list[StreamEvent] = []

    def deliver(
        self,
        event: StreamEvent,
        loop: asyncio.AbstractEventLoop,
        current_loop: asyncio.AbstractEventLoop | None,
    ) -> None:
        # The bus holds lock. A local emit must queue behind any earlier
        # foreign emit, even if this loop has not run its wakeup yet.
        if not self.pending:
            if loop is current_loop:
                self.put_nowait(event)
                return
            # The callback only moves data. Do not capture the worker's
            # request context or schedule one callback per buffered frame.
            loop.call_soon_threadsafe(self._drain, context=Context())
        self.pending.append(event)

    def _drain(self) -> None:
        with self.lock:
            batch, self.pending = self.pending, []
        for event in batch:
            self.put_nowait(event)


class StreamBus:
    """Fan-out async event bus for a single chat turn."""

    def __init__(
        self,
        *,
        max_history: int | None = None,
        assign_seq: bool = False,
    ) -> None:
        # Keep the owning loop with each queue. Production normally uses one
        # uvicorn loop, but desktop/TestClient hosts can serve sockets on
        # different loops; writing an asyncio.Queue from another loop does not
        # reliably wake its waiter.
        self._subscribers: list[tuple[_SubscriberQueue, asyncio.AbstractEventLoop]] = []
        self._closed = False
        self._history: list[StreamEvent] = []
        self._input_listeners: list[tuple[asyncio.Queue[str], asyncio.AbstractEventLoop]] = []
        self._input_lock = Lock()
        # ``None`` keeps the full history (turn-scoped buses live and die with
        # one turn). Long-lived buses pass a bound so replay stays useful
        # without growing without limit.
        self._max_history = max_history
        self._assign_seq = assign_seq
        self._next_seq = 1
        self._delivery_lock = Lock()
        self._last_delta: StreamEvent | None = None
        self._last_delivery = 0.0
        self._pending_delta: StreamEvent | None = None
        self._pending_bytes = 0
        self._timer: asyncio.TimerHandle | None = None

    @property
    def latest_seq(self) -> int:
        """Largest sequence issued by this bus, or zero before its first event."""
        return self._next_seq - 1 if self._assign_seq else 0

    @property
    def result_completion(self) -> bool | None:
        """Read the final result's explicit completion claim, without mutable events.

        A normal return from a capability is not proof that its requested work
        completed. Older capabilities omit the field and retain their existing
        lifecycle. Nested/tool results are not capability RESULT events.
        """
        for event in reversed(self._history):
            if event.type == StreamEventType.RESULT:
                completed = event.metadata.get("completed")
                return completed if isinstance(completed, bool) else None
        return None

    def public_content_snapshot(
        self, *, source: str, stage: str
    ) -> tuple[tuple[int, float, str], ...]:
        """Read already published answer text, without exposing mutable events.

        Reasoning, sources and tool results are not assistant explanations.
        Flush buffered bytes at this checkpoint so a comparison of snapshots
        sees every delta the capability has already emitted.
        """
        self.flush()
        return tuple(
            (event.seq, event.timestamp, event.content)
            for event in self._history
            if event.type == StreamEventType.CONTENT
            and event.source == source
            and event.stage == stage
            and event.content
        )

    def _deliver(self, event: StreamEvent) -> None:
        if self._assign_seq:
            event.seq = self._next_seq
            self._next_seq += 1
        self._history.append(event)
        if self._max_history is not None and len(self._history) > self._max_history:
            del self._history[: len(self._history) - self._max_history]
        self._last_delivery = monotonic()
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        for subscriber in list(self._subscribers):
            q, loop = subscriber
            if not loop.is_closed():
                try:
                    q.deliver(event, loop, current_loop)
                    continue
                except RuntimeError:
                    if not loop.is_closed():
                        raise
            # A retiring WS loop cannot run its generator's finally block.
            # Drop its queue without interrupting delivery to other clients.
            q.pending.clear()
            self._subscribers.remove(subscriber)

    def _flush_pending(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._pending_delta is not None:
            self._deliver(self._pending_delta)
            self._pending_delta = None
            self._pending_bytes = 0

    def flush(self) -> None:
        with self._delivery_lock:
            self._flush_pending()

    async def emit(self, event: StreamEvent) -> None:
        """Forward the first delta immediately and merge only adjacent matching deltas."""
        with self._delivery_lock:
            if self._closed:
                return
            delta = (
                event.type in (StreamEventType.CONTENT, StreamEventType.THINKING) and not event.seq
            )
            last = self._last_delta
            same = (
                delta
                and last is not None
                and event.type == last.type
                and event.source == last.source
                and event.stage == last.stage
                and event.turn_id == last.turn_id
                and event.session_id == last.session_id
                and event.metadata == last.metadata
            )
            self._last_delta = event if delta else None
            elapsed = monotonic() - self._last_delivery
            size = len(event.content.encode("utf-8")) if delta else 0
            if not same or size >= 8192 or elapsed >= 0.016:
                self._flush_pending()
                self._deliver(event)
                return
            if self._pending_bytes + size > 8192:
                self._flush_pending()
            if self._pending_delta is None:
                self._pending_delta = replace(event, metadata=dict(event.metadata))
            else:
                self._pending_delta.content += event.content
            self._pending_bytes += size
            if self._timer is None:
                self._timer = asyncio.get_running_loop().call_later(
                    max(0, 0.016 - (monotonic() - self._last_delivery)),
                    self.flush,
                    context=Context(),
                )

    async def subscribe(self, *, after_seq: int = 0) -> AsyncIterator[StreamEvent]:
        """Yield events until the bus is closed."""
        q = _SubscriberQueue(self._delivery_lock)
        subscriber = (q, asyncio.get_running_loop())
        # Pair snapshot and registration across producer/consumer event loops.
        with self._delivery_lock:
            closed = self._closed
            replay = tuple(self._history)
            if not closed:
                self._subscribers.append(subscriber)
        try:
            for event in replay:
                if self._assign_seq and event.seq <= after_seq:
                    continue
                yield event
            if closed:
                return
            while True:
                event = await q.get()
                if event is None:
                    break
                yield event
        finally:
            with self._delivery_lock:
                q.pending.clear()
                if subscriber in self._subscribers:
                    self._subscribers.remove(subscriber)

    def mark_closed(self) -> None:
        """Synchronous ``close()``.

        Safe because subscriber queues are unbounded, so handing them the
        sentinel never blocks. Lets synchronous call sites (engine teardown,
        CLI paths) shut a bus down without an event loop.
        """
        with self._delivery_lock:
            self._flush_pending()
            if self._closed:
                return
            self._closed = True
            subscribers = tuple(self._subscribers)
            self._subscribers.clear()
        # A parked capability may be waiting indefinitely for a client
        # that can no longer reply. Keep already submitted answers intact.
        self.submit_input("")
        for q, loop in subscribers:
            try:
                # A paused loop can already have final events queued by
                # call_soon_threadsafe. Post EOF behind them even while paused.
                if not loop.is_closed():
                    loop.call_soon_threadsafe(q.put_nowait, None, context=Context())
            except RuntimeError:
                continue

    async def close(self) -> None:
        """Signal all subscribers that the stream is finished."""
        self.mark_closed()

    # ---- convenience helpers for producers ----

    @asynccontextmanager
    async def stage(
        self,
        name: str,
        source: str = "",
        metadata: dict[str, Any] | None = None,
    ):
        """Context manager that emits STAGE_START / STAGE_END around a block."""
        await self.emit(
            StreamEvent(
                type=StreamEventType.STAGE_START,
                source=source,
                stage=name,
                metadata=metadata or {},
            )
        )
        try:
            yield
        finally:
            await self.emit(
                StreamEvent(
                    type=StreamEventType.STAGE_END,
                    source=source,
                    stage=name,
                    metadata=metadata or {},
                )
            )

    async def content(
        self,
        text: str,
        source: str = "",
        stage: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.emit(
            StreamEvent(
                type=StreamEventType.CONTENT,
                source=source,
                stage=stage,
                content=text,
                metadata=metadata or {},
            )
        )

    async def thinking(
        self,
        text: str,
        source: str = "",
        stage: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.emit(
            StreamEvent(
                type=StreamEventType.THINKING,
                source=source,
                stage=stage,
                content=text,
                metadata=metadata or {},
            )
        )

    async def observation(
        self,
        text: str,
        source: str = "",
        stage: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.emit(
            StreamEvent(
                type=StreamEventType.OBSERVATION,
                source=source,
                stage=stage,
                content=text,
                metadata=metadata or {},
            )
        )

    async def tool_call(
        self,
        tool_name: str,
        args: dict[str, Any],
        source: str = "",
        stage: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.emit(
            StreamEvent(
                type=StreamEventType.TOOL_CALL,
                source=source,
                stage=stage,
                content=tool_name,
                metadata=merge_trace_metadata({"args": args}, metadata),
            )
        )

    async def tool_result(
        self,
        tool_name: str,
        result: str,
        source: str = "",
        stage: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.emit(
            StreamEvent(
                type=StreamEventType.TOOL_RESULT,
                source=source,
                stage=stage,
                content=result,
                metadata=merge_trace_metadata({"tool": tool_name}, metadata),
            )
        )

    async def progress(
        self,
        message: str,
        current: int = 0,
        total: int = 0,
        source: str = "",
        stage: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.emit(
            StreamEvent(
                type=StreamEventType.PROGRESS,
                source=source,
                stage=stage,
                content=message,
                metadata=merge_trace_metadata(
                    {"current": current, "total": total},
                    metadata,
                ),
            )
        )

    async def sources(
        self,
        sources: list[dict[str, Any]],
        source: str = "",
        stage: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.emit(
            StreamEvent(
                type=StreamEventType.SOURCES,
                source=source,
                stage=stage,
                metadata=merge_trace_metadata({"sources": sources}, metadata),
            )
        )

    async def result(
        self,
        data: dict[str, Any],
        source: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.emit(
            StreamEvent(
                type=StreamEventType.RESULT,
                source=source,
                metadata=merge_trace_metadata(data, metadata),
            )
        )

    async def error(
        self,
        message: str,
        source: str = "",
        stage: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.emit(
            StreamEvent(
                type=StreamEventType.ERROR,
                source=source,
                stage=stage,
                content=message,
                metadata=metadata or {},
            )
        )

    async def wait_for_input(
        self,
        prompt: str,
        source: str = "",
        stage: str = "",
        timeout: float | None = None,
    ) -> str:
        """Pause capability execution and wait for user input from the frontend.

        Returns the user's input, or an empty string if the bus closes or
        *timeout* seconds elapse with no input.
        Pass ``timeout=None`` (the default) to wait indefinitely for interactive
        clients; pass a finite value for headless/CLI entry points.
        """
        input_queue: asyncio.Queue[str] = asyncio.Queue()
        listener = (input_queue, asyncio.get_running_loop())
        with self._input_lock:
            if self._closed:
                return ""
            self._input_listeners.append(listener)
        try:
            await self.emit(
                StreamEvent(
                    type=StreamEventType.WAIT_FOR_INPUT,
                    source=source,
                    stage=stage,
                    content=prompt,
                )
            )
            async with asyncio.timeout(timeout):
                return await input_queue.get()
        except asyncio.TimeoutError:
            return ""
        finally:
            with self._input_lock:
                if listener in self._input_listeners:
                    self._input_listeners.remove(listener)

    def submit_input(self, content: str) -> None:
        """Receive user input from the frontend/WS and deliver to waiters."""
        with self._input_lock:
            if self._closed:
                content = ""
            listeners = self._input_listeners[:]
            self._input_listeners.clear()
        for q, loop in listeners:
            try:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(q.put_nowait, content, context=Context())
            except RuntimeError:
                continue

    # ---- consumer adapters ----

    @staticmethod
    def event_to_json(event: StreamEvent) -> str:
        """Serialize an event to a single-line JSON string (NDJSON)."""
        return json.dumps(event.to_dict(), ensure_ascii=False)


# ---- per-turn bus registry for user_input routing ----

_bus_registry: dict[str, StreamBus] = {}


def register_bus(turn_id: str, bus: StreamBus) -> None:
    """Register a bus so ``user_input`` WS messages can find it."""
    _bus_registry[turn_id] = bus


def unregister_bus(turn_id: str) -> None:
    """Remove a bus from the registry."""
    _bus_registry.pop(turn_id, None)


def get_bus(turn_id: str) -> StreamBus | None:
    """Look up the active bus for *turn_id*."""
    return _bus_registry.get(turn_id)
