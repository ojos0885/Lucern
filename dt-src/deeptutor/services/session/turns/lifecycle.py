"""Generated behavior slice of the unified turn runtime."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
import hashlib
import inspect
import json
import logging
import time
from typing import TYPE_CHECKING, Any

from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.services.session.protocol import SessionStoreProtocol
from deeptutor.services.session.scope import store_scope

from .._turn_runtime_shared import (
    _TurnExecution,
)
from .inbox import TurnInbox

if TYPE_CHECKING:
    from deeptutor.runtime.coordination import RuntimeCoordinator
    from deeptutor.services.app_update import UpdateJob

logger = logging.getLogger(__name__)


def _cancel_runner(task: asyncio.Task[Any]) -> None:
    # Cancelling a freshly created task inline skips its entire try/finally,
    # including the durable terminal write and lease release. The stop intent
    # is already set. Let the runner reach its first cancellation point.
    coro = task.get_coro()
    if inspect.iscoroutine(coro) and inspect.getcoroutinestate(coro) == inspect.CORO_CREATED:
        asyncio.get_running_loop().call_soon(task.cancel)
    else:
        task.cancel()


class TurnLifecycle:
    def __init__(
        self,
        store: SessionStoreProtocol | None = None,
        *,
        coordinator: RuntimeCoordinator | None = None,
        owner_id: str = "",
        turn_engine: Any | None = None,
    ) -> None:
        from deeptutor.services.session import get_session_store

        self.store = store or get_session_store()
        self.coordinator = coordinator
        self.owner_id = owner_id
        if turn_engine is None:
            from deeptutor.runtime.turn_engine import get_turn_engine

            turn_engine = get_turn_engine()
        self.turn_engine = turn_engine
        scope_digest = hashlib.sha256(
            store_scope(self.store).cache_key.encode("utf-8")
        ).hexdigest()[:16]
        self._coordination_scope = scope_digest
        self._lock = asyncio.Lock()
        self._executions: dict[str, _TurnExecution] = {}
        self._accepting_turns = True
        # Per-turn reply queues used by tools that pause the agentic
        # loop (e.g. ``ask_user``). Queue is created in ``_run_turn``
        # before the orchestrator is invoked and cleaned up in the
        # ``finally`` block, so callers of ``submit_user_reply`` see
        # ``False`` for any turn that is no longer awaiting input.
        # Each entry is a dict of shape:
        #   {"text": str, "answers": list[{"questionId": str, "text": str}] | None}
        # ``text`` is always present (flat fallback for legacy callers);
        # ``answers`` carries the structured per-question replies when the
        # frontend sends the v2 ``ask_user`` shape.
        self._inboxes: dict[str, TurnInbox] = {}
        self._reply_queues: dict[str, asyncio.Queue[dict[str, Any] | None]] = {}

    async def close(self, *, drain_timeout_seconds: float = 0.0) -> None:
        """Stop accepting work and deterministically release runtime resources."""
        async with self._lock:
            self._accepting_turns = False
            executions = list(self._executions.values())
            reply_queues = list(self._reply_queues.values())
            self._reply_queues.clear()
            self._inboxes.clear()

        tasks: list[asyncio.Task[Any]] = []
        for execution in executions:
            if execution.task is not None and not execution.task.done():
                execution.shutdown_requested = True
                tasks.append(execution.task)
        for queue in reply_queues:
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(None)
        if tasks:
            if drain_timeout_seconds > 0:
                _done, pending = await asyncio.wait(tasks, timeout=float(drain_timeout_seconds))
            else:
                pending = set(tasks)
            for task in pending:
                _cancel_runner(task)
            await asyncio.gather(*tasks, return_exceptions=True)
        async with self._lock:
            # Let the owner publish its shutdown ERROR and DONE before EOF.
            # A task cancelled before it ran has no finally block to wake readers.
            for execution in executions:
                for subscriber in execution.subscribers:
                    with contextlib.suppress(asyncio.QueueFull):
                        subscriber.queue.put_nowait(None)
                execution.subscribers.clear()
            self._executions.clear()

        close_store = getattr(self.store, "close", None)
        if callable(close_store):
            result = close_store()
            if inspect.isawaitable(result):
                await result

    async def has_live_execution(self, turn_id: str) -> bool:
        """Public check for whether this process still owns the turn's runner.

        Lets transport callers (e.g. the unified WS router) avoid reaching into
        ``_lock`` / ``_executions`` directly.
        """
        return await self._has_live_execution(turn_id)

    async def has_live_executions(self) -> bool:
        """Return whether any turn is still owned by this process.

        Managed application updates use this coarse process-level signal before
        stopping the server. Placeholders without a task still count as live:
        they represent turns paused between setup and execution or awaiting a
        resume path, and interrupting either would lose learner-visible work.
        """
        async with self._lock:
            return any(
                execution.task is None or not execution.task.done()
                for execution in self._executions.values()
            )

    async def reserve_managed_update(
        self,
        reserve: Callable[[], UpdateJob],
    ) -> UpdateJob | None:
        """Atomically reserve an update only while this process is idle.

        The same lock publishes new turn ownership. Once ``reserve`` creates
        the durable update marker, later turns are rejected until the launcher
        replaces this process. A failed handoff removes that marker, allowing
        the next turn request to thaw the runtime automatically.
        """
        async with self._lock:
            if any(
                execution.task is None or not execution.task.done()
                for execution in self._executions.values()
            ):
                return None
            job = reserve()
            self._accepting_turns = False
            return job

    @staticmethod
    def _managed_update_is_active() -> bool:
        from deeptutor.services.app_update import UpdateJobStore, update_store_root

        store = UpdateJobStore(update_store_root())
        try:
            job = store.load()
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return False
        return store.active_path.exists() and job.status in {
            "pending",
            "handoff",
            "running",
            "restarting",
        }

    def _turns_blocked_for_update_locked(self) -> bool:
        if self._accepting_turns:
            return False
        if not self._managed_update_is_active():
            self._accepting_turns = True
            return False
        return True

    async def _ensure_accepting_turns(self) -> None:
        async with self._lock:
            if self._turns_blocked_for_update_locked():
                raise RuntimeError(
                    "DeepTutor is preparing an update; try again after it reconnects"
                )

    async def _has_live_execution(self, turn_id: str) -> bool:
        """Whether this process still owns the turn's in-memory runner."""
        async with self._lock:
            execution = self._executions.get(turn_id)
            if execution is None:
                return False
            # Some tests and pause/resubscribe paths create an execution
            # placeholder without a task. Treat its presence as live so we do
            # not falsely fail a turn that is still owned by this process.
            return execution.task is None or not execution.task.done()

    async def _transition_execution(
        self,
        execution: _TurnExecution,
        status: str,
        error: str = "",
        *,
        failure_code: str = "",
        retryable: bool = False,
    ) -> bool:
        # A turn parked on ``ask_user`` sits at ``waiting_input``, and the
        # waiter's ``finally`` fires its restore to ``running`` through
        # ``asyncio.shield`` — fire-and-forget, so on a cancellation it races
        # this write and loses about as often as it wins. A terminal write
        # that accepts only ``running`` therefore no-ops on exactly the turns
        # a learner stopped mid-question: no terminal row, no ``done`` event,
        # and a durable ``waiting_input`` row that ``_begin_turn_sync`` counts
        # as active — every later message in that session is refused with
        # "Session already has an active turn" (#1297, #1359). Both are live
        # states owned by this execution, so both are valid predecessors of
        # its terminal state; the fencing token is what proves ownership, and
        # it is unchanged.
        fencing_token = execution.lease.fencing_token if execution.lease is not None else None
        for expected in ("running", "waiting_input"):
            if await self.store.transition_turn(
                execution.turn_id,
                status,
                expected_status=expected,
                fencing_token=fencing_token,
                error=error,
                failure_code=failure_code,
                retryable=retryable,
            ):
                return True
        return False

    async def _coordinate_execution(self, execution: _TurnExecution) -> None:
        """Renew ownership and consume commands addressed to this worker."""
        if self.coordinator is None or execution.lease is None:
            return
        lease = execution.lease
        renew_interval = max(
            0.25,
            min(10.0, float(getattr(self.coordinator, "lease_ttl_seconds", 30.0)) / 3),
        )
        renew_at = time.monotonic() + renew_interval
        command_cursor = "0-0"
        try:
            while execution.task is None or not execution.task.done():
                commands = await self.coordinator.read_commands(
                    execution.turn_id, after_id=command_cursor
                )
                for command_cursor, command in commands:
                    if command.kind == "cancel":
                        execution.cancel_requested = True
                        if execution.task is not None:
                            _cancel_runner(execution.task)
                        return
                    if command.kind == "submit_user_reply":
                        delivered = await self.submit_user_reply(
                            execution.turn_id,
                            text=command.payload.get("text"),
                            answers=command.payload.get("answers"),
                        )
                        if not delivered:
                            turn = await self.store.get_turn(execution.turn_id)
                            persisted_status = str((turn or {}).get("status") or "")
                            logger.warning(
                                "submit_user_reply command %s for turn %s was "
                                "accepted (lease owner=%s) but not delivered: no "
                                "waiter is registered (persisted status=%s)",
                                command.command_id,
                                execution.turn_id,
                                lease.owner_id,
                                persisted_status or "unknown",
                            )
                            if persisted_status == "waiting_input":
                                # The owner lease is alive, but the execution
                                # that owned the ask_user waiter is not. A
                                # queued command can never reach a queue that
                                # no longer exists, so the false-positive ACK
                                # must be followed by a terminal stream; the
                                # cancellation path persists error+done and
                                # frees the session for the next turn.
                                if execution.task is not None and not execution.task.done():
                                    execution.task.cancel()
                                return
                    elif command.kind == "user_input":
                        self.deliver_user_input(
                            execution.turn_id,
                            command.command_id,
                            str(command.payload.get("content") or ""),
                            withdraw=str(command.payload.get("withdraw") or "") or None,
                        )
                if time.monotonic() >= renew_at:
                    renewed = await self.coordinator.renew_turn(lease)
                    if renewed is None:
                        execution.lease_lost = True
                        if execution.task is not None:
                            execution.task.cancel()
                        return
                    lease = renewed
                    execution.lease = renewed
                    renew_at = time.monotonic() + renew_interval
                wait = getattr(self.coordinator, "wait_for_commands", None)
                if wait is None:
                    await asyncio.sleep(0.1)
                else:
                    await wait(
                        execution.turn_id,
                        command_cursor,
                        timeout=max(0, renew_at - time.monotonic()),
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            # Continuing without a provable lease risks split-brain. Stop the
            # Python coroutine; the leader recovery service writes the durable
            # retryable failure after Redis becomes available again.
            execution.lease_lost = True
            if execution.task is not None:
                execution.task.cancel()

    async def cancel_turn(self, turn_id: str) -> bool:
        async with self._lock:
            execution = self._executions.get(turn_id)
        if execution is None or execution.task is None or execution.task.done():
            if self.coordinator is not None:
                return False
            turn = await self.store.get_turn(turn_id)
            if turn is None or turn.get("status") != "running":
                return False
            from .subscription import stored_failure_text

            error = await stored_failure_text(self.store, turn, status="cancelled")
            await self.store.update_turn_status(turn_id, "cancelled", error)
            return True
        execution.cancel_requested = True
        _cancel_runner(execution.task)
        # Wait for the task to finish so its finally block (including save)
        # completes before the caller proceeds.
        try:
            await execution.task
        except asyncio.CancelledError:
            pass
        return True

    def deliver_user_input(
        self,
        turn_id: str,
        command_id: str,
        content: str,
        *,
        withdraw: str | None = None,
    ) -> bool:
        """Put a message sent mid-turn in the turn's inbox, or take one back.

        ``False`` when the turn has no inbox (it already ended); the client
        still holds the message and sends it as the next turn.
        """
        inbox = self._inboxes.get(turn_id)
        if inbox is None:
            return False
        if withdraw:
            inbox.withdraw(withdraw)
        else:
            inbox.put(command_id, content)
        return True

    async def submit_user_reply(
        self,
        turn_id: str,
        text: str | None = None,
        *,
        answers: list[dict[str, Any]] | None = None,
    ) -> bool:
        """Deliver a user reply to a turn that's paused on ``ask_user``.

        Returns ``True`` if the turn was waiting and the reply was
        accepted; ``False`` if no waiter is registered (turn finished,
        was cancelled, or the model never asked).

        Accepts either ``text`` (single free-form reply, legacy single-
        question shape) or ``answers`` (list of ``{questionId, text}``
        pairs, v2 multi-question shape). Both may be passed; the
        consumer prefers structured ``answers`` when present and falls
        back to ``text`` for the legacy case. The payload is enqueued —
        the pipeline's ``await waiter()`` call unblocks on the next
        event-loop tick and substitutes the reply into the matching
        ``role=tool`` message.
        """
        async with self._lock:
            queue = self._reply_queues.get(turn_id)
            execution = self._executions.get(turn_id)
            if queue is None or execution is None or not execution.awaiting_user_reply:
                return False
            execution.awaiting_user_reply = False
            payload: dict[str, Any] = {"text": text or "", "answers": answers}
            queue.put_nowait(payload)
            return True

    async def _publish_mastery_path_change(
        self,
        execution: _TurnExecution,
        *,
        capability_name: str,
        started_on: str,
        ended_on: str,
        mastery_mode: bool = False,
    ) -> None:
        """Announce a path the turn moved onto, so the client stops lying."""
        if (
            not (capability_name == "mastery_path" or mastery_mode)
            or not ended_on
            or ended_on == started_on
        ):
            return
        await self._publish_live_event(
            execution,
            StreamEvent(
                type=StreamEventType.SESSION_META,
                source="turn_runtime",
                metadata={"mastery_path_id": ended_on},
            ),
        )

    async def _publish_mastery_mode_change(
        self,
        execution: _TurnExecution,
        *,
        started_in: str,
        ended_in: str,
    ) -> None:
        """Announce a mode the tutor switched into, so the client stops lying.

        The three mode buttons above the transcript are the learner's only sign
        of which tools the tutor may reach for. A switch the tutor made itself
        already reached the conversation's stored preference, but an open
        client would keep the old one highlighted until a reload — so the tutor
        would say "I have switched to outline mode" over a header still reading
        "Study", which is the product contradicting itself out loud.
        """
        if not ended_in or ended_in == started_in:
            return
        await self._publish_live_event(
            execution,
            StreamEvent(
                type=StreamEventType.SESSION_META,
                source="turn_runtime",
                metadata={"mastery_session_mode": ended_in},
            ),
        )

    async def _publish_live_event(
        self,
        execution: _TurnExecution,
        event: StreamEvent,
    ) -> dict[str, Any]:
        if event.type == StreamEventType.DONE:
            from deeptutor.services.llm.metrics import current_usage

            collector = current_usage.get()
            if collector is not None and collector.turn_id == execution.turn_id:
                if summary := collector.summary():
                    event.metadata = {**event.metadata, "usage_summary": summary}
            if not event.metadata.get("status"):
                event.metadata = {**event.metadata, "status": "completed"}
        event.session_id = execution.session_id
        event.turn_id = execution.turn_id
        payload = event.to_dict()
        if self.coordinator is not None and execution.lease is not None:
            payload = await self.coordinator.publish_event(execution.turn_id, payload)
        async with self._lock:
            current = self._executions.get(execution.turn_id, execution)
            seq = int(payload.get("seq") or 0)
            if seq <= 0:
                seq = current.next_seq
                current.next_seq += 1
                if current is not execution:
                    execution.next_seq = max(execution.next_seq, current.next_seq)
            else:
                current.next_seq = max(current.next_seq, seq + 1)
                execution.next_seq = max(execution.next_seq, seq + 1)
            payload["seq"] = seq
            current.events.append(payload)
            if current is not execution:
                execution.events.append(payload)
            subscribers = list(current.subscribers)
        if event.type == StreamEventType.DONE or (len(execution.events) >= 25):
            # Never expose DONE to a process-local subscriber before the
            # complete event prefix is durable. Redis subscribers already
            # read the same canonical payload from the shared journal.
            await self._flush_buffered_events(execution)
        elif execution.flush_task is None or execution.flush_task.done():
            execution.flush_task = asyncio.create_task(self._flush_live_prefix(execution))
        for subscriber in subscribers:
            with contextlib.suppress(asyncio.QueueFull):
                subscriber.queue.put_nowait(payload)
        return payload

    async def _flush_live_prefix(self, execution: _TurnExecution) -> None:
        """Bound the crash-loss window even when the next model/tool is quiet."""
        delay = 0.25
        while True:
            await asyncio.sleep(delay)
            if execution.lease_lost:
                return
            try:
                await self._flush_buffered_events(execution)
            except Exception:
                # Keep the pending prefix and retry transient storage errors.
                # Terminal flushes still propagate failure to the turn owner.
                logger.exception("Live event persistence failed for turn %s", execution.turn_id)
                delay = min(delay * 2, 5.0)
                continue
            if not execution.events:
                return
            delay = 0.25

    async def _flush_buffered_events(self, execution: _TurnExecution) -> None:
        """Persist the pending prefix, serialized with periodic and terminal writes."""
        async with execution.flush_lock:
            await self._flush_buffered_events_once(execution)

    async def _flush_buffered_events_once(self, execution: _TurnExecution) -> None:
        """One serialized persistence attempt for :meth:`_flush_buffered_events`."""
        async with self._lock:
            pending = list(execution.events)
        if not pending:
            execution.events_persisted = True
            execution.events_flushed = True
            return

        written = 0
        removed = 0
        try:
            append_batch = getattr(self.store, "append_events", None)
            if callable(append_batch):
                rows = await append_batch(
                    execution.turn_id,
                    pending,
                    fencing_token=execution.lease.fencing_token if execution.lease else None,
                )
                written = len(rows)
                removed = written
                if written != len(pending):
                    raise RuntimeError("Session store returned an incomplete event batch")
            else:
                for payload in pending:
                    await self.store.append_turn_event(execution.turn_id, payload)
                    written += 1
                    removed += 1
        except ValueError as exc:
            if "Turn not found:" not in str(exc):
                raise
            logger.warning("Dropping pending events for deleted turn %s", execution.turn_id)
            removed = len(pending)
        finally:
            # This task owns flush_lock. Publishers can only append to the tail.
            # Remove the acknowledged prefix before the next await, including
            # on cancellation or a partial failure on a non-batching store.
            del execution.events[:removed]
            execution.persisted_count += written
            execution.events_persisted = not execution.events
        execution.events_flushed = True
