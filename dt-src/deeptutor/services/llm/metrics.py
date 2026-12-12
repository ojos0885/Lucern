"""Task-local turn accounting at the LLM transport boundaries.

No prompts, credentials or responses are retained. Parallel child tasks share
one collector; different turns/users get different ContextVar bindings.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
import logging
from threading import Lock
import time
from typing import Any
import uuid

from .attribution import (
    call_attribution_scope,
    current_call_attribution,
    reported_model,
    safe_identifier,
    sanitize_source_reference,
)
from .usage_estimation import estimate_prompt_tokens
from .usage_frame import supports_implicit_prompt_cache, usage_breakdown


class TurnUsage:
    def __init__(self, *, session_id: str = "", turn_id: str = "", source: str = "") -> None:
        self.session_id = session_id
        self.turn_id = turn_id or uuid.uuid4().hex
        self.source = source
        self.calls: list[dict[str, Any]] = []

    def summary(self) -> dict[str, Any] | None:
        return summarize_calls(self.calls)


def summarize_calls(calls: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not calls:
        return None
    totals = {
        key: sum(c.get(key, 0) or 0 for c in calls)
        for key in (
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "cache_read_input_tokens",
            "cache_creation_input_tokens",
            "reasoning_tokens",
            "duration_seconds",
        )
    }
    cache_calls = [c for c in calls if c.get("cache_read_input_tokens") is not None]
    cache_input = sum(c["prompt_tokens"] for c in cache_calls)
    timed = [c for c in calls if c.get("ttft_seconds") is not None]
    generated = [c for c in calls if c.get("generation_seconds") and not c["estimated"]]
    generation_seconds = sum(c["generation_seconds"] for c in generated)
    return {
        **totals,
        "total_calls": len(calls),
        "cache_reported_calls": len(cache_calls),
        "cache_input_tokens": cache_input,
        "cache_hit_rate": (
            totals["cache_read_input_tokens"] / cache_input if cache_input else None
        ),
        "ttft_seconds": (sum(c["ttft_seconds"] for c in timed) / len(timed) if timed else None),
        "ttft_calls": len(timed),
        "generation_seconds": generation_seconds,
        "timed_completion_tokens": sum(c["completion_tokens"] for c in generated),
        "tokens_per_second": (
            sum(c["completion_tokens"] for c in generated) / generation_seconds
            if generation_seconds
            else None
        ),
        "estimated_calls": sum(c["estimated"] for c in calls),
        "call_details": list(calls),
    }


current_usage: ContextVar[TurnUsage | None] = ContextVar("llm_turn_usage", default=None)
# Prevent native adapter and factory instrumentation from counting the same call twice.
measurement_active: ContextVar[bool] = ContextVar("llm_measurement_active", default=False)
_provider_meter: ContextVar[CallMeasurement | None] = ContextVar("provider_meter", default=None)


def note_stream_open() -> None:
    meter = _provider_meter.get()
    if meter is not None:
        meter.stream_opened()


def begin_keyed_dispatch() -> Any:
    """Start an admitted keyed request at its physical send, not public lookup."""
    meter = _provider_meter.get()
    if meter is None or not meter.enabled:
        return None
    if meter.record_started:
        meter.finish(status="failed")
        meter.call_id = uuid.uuid4().hex
    meter.finished = False
    meter.record_started = False
    meter.started_at, meter.started = time.time(), time.perf_counter()
    meter.opened = meter.first = meter.last = None
    meter.usage = meter.reported_model = None
    meter.upstream_rate_limit = None
    meter.output_chars = 0
    from .billing_prices import begin_billing

    meter.billing = begin_billing(meter.attribution.get("billing_identity"), meter.model, meter.started_at)
    meter._start_record()
    return meter


current_operation: ContextVar[OperationUsage | None] = ContextVar(
    "llm_operation_usage", default=None
)


class OperationUsage:
    """A receipt collector for a business operation; not a fabricated conversation turn."""

    def __init__(
        self,
        *,
        task_kind: str,
        operation_id: str | None = None,
        session_id: str | None = None,
        prompt_version: str | None = None,
        source_reference: Any = None,
    ):
        self.operation_id = safe_identifier(operation_id) or uuid.uuid4().hex
        self.task_kind = safe_identifier(task_kind)
        actual_turn = current_usage.get()
        self.session_id = (actual_turn.session_id if actual_turn else None) or safe_identifier(
            session_id
        )
        self.prompt_version = safe_identifier(prompt_version)
        self.source_reference = sanitize_source_reference(source_reference)
        self.status = "running"
        self.calls: list[dict[str, Any]] = []
        self._pending: set[str] = set()
        self._workers: set[Any] = set()
        self._lock = Lock()

    def track_worker(self, future: Any) -> None:
        """Track non-cancellable work that may start another call after HTTP timeout."""
        with self._lock:
            self._workers.add(future)

        def done(completed: Any) -> None:
            with self._lock:
                self._workers.discard(completed)

        future.add_done_callback(done)

    def _begin_call(self, call_id: str) -> None:
        with self._lock:
            self._pending.add(call_id)

    def _finish_call(self, record: dict[str, Any]) -> None:
        with self._lock:
            self.calls.append(record)
            self._pending.discard(record["call_id"])

    def receipt(self) -> dict[str, Any]:
        with self._lock:
            calls = deepcopy(self.calls)
            pending_calls = len(self._pending)
            pending_workers = sum(not future.done() for future in self._workers)

        def unanimous(field: str) -> str | None:
            values = {call.get(field) for call in calls}
            return next(iter(values)) if len(values) == 1 and None not in values else None

        return {
            "schema_version": 1,
            "operation_id": self.operation_id,
            "session_id": self.session_id,
            "task_kind": self.task_kind,
            "prompt_version": self.prompt_version,
            "source_reference": deepcopy(self.source_reference),
            "status": self.status,
            "call_details": calls,
            "total_calls": len(calls),
            "pending_calls": pending_calls,
            "complete": self.status != "running" and pending_calls == 0 and pending_workers == 0,
            "requested_model": unanimous("requested_model"),
            "reported_model": unanimous("reported_model"),
            "usage": summarize_calls(calls),
        }


@contextmanager
def operation_usage_scope(
    *,
    task_kind: str,
    operation_id: str | None = None,
    session_id: str | None = None,
    prompt_version: str | None = None,
    source_reference: Any = None,
):
    """Collect provider attempts, restore nested context, and propagate every exception.

    Catch failures outside this block to obtain its finalized receipt. Cancellation
    sets ``cancelled`` and re-raises; individual interrupted calls keep their
    existing ``interrupted`` status. No ``TurnUsage`` binding is created.
    """
    operation = OperationUsage(
        task_kind=task_kind,
        operation_id=operation_id,
        session_id=session_id,
        prompt_version=prompt_version,
        source_reference=source_reference,
    )
    token = current_operation.set(operation)
    try:
        with call_attribution_scope(
            operation_id=operation.operation_id,
            task_kind=operation.task_kind,
            prompt_version=operation.prompt_version,
            source_reference=operation.source_reference,
        ):
            try:
                yield operation
            except (asyncio.CancelledError, GeneratorExit):
                operation.status = "cancelled"
                raise
            except BaseException:
                operation.status = "failed"
                raise
            else:
                operation.status = "completed"
    finally:
        current_operation.reset(token)


class CallMeasurement:
    def __init__(
        self,
        *,
        model: str = "",
        provider: str = "",
        messages: Any = None,
        transport: Any = None,
        defer_dispatch: bool = False,
        max_tokens: int | None = None,
    ):
        self.enabled = not measurement_active.get()
        self.collector = current_usage.get() if self.enabled else None
        self.operation = current_operation.get() if self.enabled else None
        self.attribution = current_call_attribution()
        if transport is not None:
            self.attribution['billing_identity'] = transport
        configured_request = self.attribution.get("requested_model")
        if configured_request and configured_request != safe_identifier(model):
            # A raw client may override the scoped model without resolving a
            # different catalog entry. Keep the actual request, not stale IDs.
            self.attribution.update(
                profile_id=None,
                model_id=None,
                service_name=None,
                selection_origin="explicit_override",
                fallback_reason=None,
                billing_identity=transport,
            )
        if "task_kind" not in self.attribution and self.collector is not None:
            if capability := safe_identifier(self.collector.source):
                self.attribution["task_kind"] = capability
        self.call_id = uuid.uuid4().hex
        self.started_at = time.time()
        from .study_cost_context import capture_context
        self.study_context = capture_context() if self.enabled else None
        from .billing_prices import begin_billing
        self.billing = (
            begin_billing(self.attribution.get("billing_identity"), model, self.started_at)
            if self.enabled and not defer_dispatch
            else None
        )
        self.ledger = None
        self.session_id = (
            self.collector.session_id
            if self.collector
            else (self.operation.session_id or "")
            if self.operation
            else ""
        )
        self.turn_id = self.collector.turn_id if self.collector else ""
        self.source = self.collector.source if self.collector else ""
        if self.enabled:
            from .usage_ledger import UsageLedgerUnavailableError, ledger_path

            try:
                self.ledger = ledger_path()
            except Exception as exc:
                logging.getLogger(__name__).exception("Unable to resolve usage ledger")
                raise UsageLedgerUnavailableError(
                    "Unable to record the model call locally; no provider request was started. "
                    "Retry when local storage is available."
                ) from exc
        self.model, self.provider = model, provider
        self.routed_model = model
        self.reported_model: str | None = None
        self.started = time.perf_counter()
        self.opened: float | None = None
        self.first: float | None = None
        self.last: float | None = None
        self.output_chars = 0
        # Estimate only when the API does not report usage; never persist message text.
        self.estimated_prompt_tokens = estimate_prompt_tokens(messages) if self.enabled else 0
        self.max_tokens = max_tokens if type(max_tokens) is int and max_tokens > 0 else None
        self.usage: Any = None
        self.finished = False
        self._finish_lock = Lock()
        self.record_started = False
        self.upstream_rate_limit: dict[str, Any] | None = None
        # Anonymous requests check the live price and capabilities locally. The
        # transport starts the durable record immediately before its first send.
        if not defer_dispatch:
            self._start_record()

    def _start_record(self) -> None:
        if self.enabled:
            from deeptutor.services.model_router.budget import BudgetExceeded
            from deeptutor.services.settings.billing_policy import read_policy

            from .usage_ledger import UsageLedgerUnavailableError, record_call_started
            try:
                budget = read_policy().get("budget")
                record_call_started(
                    self.ledger,
                    {
                        "call_id": self.call_id,
                        "_budget": (budget, self.estimated_prompt_tokens, self.max_tokens),
                        **self.attribution,
                        "model": self.routed_model,
                        "provider": self.provider,
                        "requested_model": safe_identifier(self.routed_model),
                        "billing": self.billing,
                        "study_context": self.study_context,
                    },
                    started_at=self.started_at,
                    session_id=self.session_id,
                    turn_id=self.turn_id,
                    source=self.source,
                )
            except BudgetExceeded:
                raise
            except Exception as exc:
                logging.getLogger(__name__).exception("Unable to persist LLM call start")
                raise UsageLedgerUnavailableError(
                    "Unable to record the model call locally; no provider request was started. "
                    "Retry when local storage is available."
                ) from exc
        if self.operation is not None:
            self.operation._begin_call(self.call_id)
        self.record_started = True

    def stream_opened(self) -> None:
        if self.opened is None:
            self.opened = time.perf_counter()

    def delta(self, value: Any) -> None:
        if not value:
            return
        now = time.perf_counter()
        if self.first is None:
            self.first = now
        self.last = now
        self.output_chars += len(str(value))

    def _implicit_cache_supported(self) -> bool:
        identity = self.billing.get("identity") if isinstance(self.billing, dict) else None
        channel = identity.get("channel") if isinstance(identity, dict) else None
        return supports_implicit_prompt_cache(
            provider=self.provider,
            model=self.reported_model or self.routed_model,
            channel=channel,
        )

    def chunk(self, chunk: Any) -> None:
        self.reported_model = reported_model(chunk) or self.reported_model
        if usage := usage_breakdown(
            getattr(chunk, "usage", None),
            implicit_cache_supported=self._implicit_cache_supported(),
        ):
            self.usage = usage
        for choice in getattr(chunk, "choices", []) or []:
            if getattr(choice, "finish_reason", None) in {"error", "failed"}:
                continue
            delta = getattr(choice, "delta", None)
            if delta is not None:
                self.delta(getattr(delta, "content", None))
                self.delta(
                    getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None)
                )
                for tool in getattr(delta, "tool_calls", []) or []:
                    self.delta(getattr(getattr(tool, "function", None), "arguments", None))

    def finish(self, response: Any = None, *, status: str = "completed") -> None:
        with self._finish_lock:
            self._finish_locked(response, status=status)

    def _finish_locked(self, response: Any = None, *, status: str = "completed") -> None:
        if self.finished or not self.enabled or not self.record_started:
            return
        self.finished = True
        if response is not None:
            self.usage = getattr(response, "usage", None) or self.usage
            self.reported_model = reported_model(response) or self.reported_model
        counts = usage_breakdown(
            self.usage,
            implicit_cache_supported=self._implicit_cache_supported(),
        )
        estimated = not bool(counts)
        if estimated:
            response_text = (getattr(response, "content", "") or "") if status == "completed" else ""
            if not response_text and status == "completed":
                for choice in getattr(response, "choices", []) or []:
                    message = getattr(choice, "message", None)
                    response_text += str(getattr(message, "content", "") or "")
                    response_text += str(getattr(message, "reasoning_content", "") or "")
            output = self.output_chars or len(response_text)
            counts = {
                "prompt_tokens": self.estimated_prompt_tokens,
                "completion_tokens": int(output / 3.5),
            }
            counts["total_tokens"] = sum(counts.values())
        duration = time.perf_counter() - self.started
        # Use last model delta, excluding usage-only trailers and UI rendering.
        generation = self.last - self.first if self.first is not None and self.last else 0
        record = {
            "call_id": self.call_id,
            **self.attribution,
            **counts,
            "model": self.routed_model,
            "requested_model": safe_identifier(self.routed_model),
            "reported_model": self.reported_model,
            "provider": self.provider,
            "status": status,
            "estimated": estimated,
            "duration_seconds": duration,
            "finished_at": time.time(),
            "study_context": self.study_context,
            "stream_open_seconds": self.opened - self.started if self.opened is not None else None,
            "ttft_seconds": self.first - self.started if self.first is not None else None,
            "generation_seconds": generation if generation > 0 else None,
            "tokens_per_second": (
                counts["completion_tokens"] / generation
                if generation > 0 and not estimated
                else None
            ),
            "cache_hit_rate": (
                counts["cache_read_input_tokens"] / counts["prompt_tokens"]
                if "cache_read_input_tokens" in counts and counts["prompt_tokens"]
                else None
            ),
        }
        from .billing_prices import settle_billing
        if self.upstream_rate_limit is not None:
            record["upstream_rate_limit"] = self.upstream_rate_limit
        record['billing'] = settle_billing(self.billing, counts, estimated)
        if self.collector is not None:
            self.collector.calls.append(record)
        if self.operation is not None:
            self.operation._finish_call(record)
        if self.ledger is not None:
            from .usage_ledger import record_call

            try:
                record_call(
                    self.ledger,
                    record,
                    started_at=self.started_at,
                    session_id=self.session_id,
                    turn_id=self.turn_id,
                    source=self.source,
                )
            except Exception:
                logging.getLogger(__name__).exception("Unable to persist LLM usage")


async def _begin_measurement(**kwargs: Any) -> CallMeasurement:
    # to_thread copies attribution and owner ContextVars. The start transaction
    # (including hard-budget admission) must commit before provider dispatch.
    task = asyncio.create_task(asyncio.to_thread(CallMeasurement, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # A cancelled waiter cannot stop a SQLite worker that already owns the write.
        # Finalize that attempt without ever dispatching it.
        def settle_late_start(done):
            if not done.cancelled() and done.exception() is None:
                asyncio.create_task(asyncio.to_thread(done.result().finish, status="interrupted"))

        task.add_done_callback(settle_late_start)
        raise


async def measure_provider_call(call: Any, *, provider: str = "", defer_dispatch: bool = False, **kwargs: Any) -> Any:
    """Measure each provider attempt, before callbacks are buffered by the factory."""
    from deeptutor.core.untrusted_content import tool_wire_messages

    if not measurement_active.get() and "messages" in kwargs:
        kwargs["messages"] = tool_wire_messages(kwargs["messages"])
    meter = await _begin_measurement(
        model=kwargs.get("model") or "",
        provider=provider,
        messages=kwargs.get("messages"),
        defer_dispatch=defer_dispatch,
        max_tokens=kwargs.get("max_completion_tokens") or kwargs.get("max_output_tokens") or kwargs.get("max_tokens"),
    )
    for key in ("on_content_delta", "on_reasoning_delta", "on_tool_args_delta"):
        callback = kwargs.get(key)
        if callback is not None:

            def wrap(original: Any) -> Any:
                async def measured(*args: Any, **kw: Any) -> Any:
                    meter.delta(args[-1] if args else None)
                    return await original(*args, **kw)

                return measured

            kwargs[key] = wrap(callback)
    provider_token = _provider_meter.set(meter if meter.enabled else _provider_meter.get())
    token = measurement_active.set(True)
    try:
        response = await call(**kwargs)
        reason = str(response.finish_reason or "").strip().lower()
        if reason in {"error", "failed"}:
            status = "failed"
        elif reason in {"interrupted", "aborted", "cancelled", "canceled"} or (
            not reason and (meter.opened is not None or meter.first is not None)
        ):
            status = "interrupted"
        else:
            status = "completed"
        await asyncio.to_thread(meter.finish, response, status=status)
        return response
    except (asyncio.CancelledError, GeneratorExit):
        await asyncio.to_thread(meter.finish, status="interrupted")
        raise
    except BaseException:
        await asyncio.to_thread(meter.finish, status="failed")
        raise
    finally:
        measurement_active.reset(token)
        _provider_meter.reset(provider_token)


class MeasuredStream:
    def __init__(self, stream: Any, meter: CallMeasurement, *, expected_choices: int = 1):
        self.stream, self.meter = stream, meter
        meter.stream_opened()
        self.iterator: Any = None
        self.closed = False
        self.expected_choices = (
            expected_choices if type(expected_choices) is int and expected_choices > 0 else 1
        )
        self.terminal_choices: dict[int, str] = {}

    def _terminal_status(self) -> str | None:
        """Provider completion is distinct from successfully parsing its output."""
        reasons = self.terminal_choices.values()
        if "error" in reasons or "failed" in reasons:
            return "failed"
        if any(reason in {"cancelled", "canceled", "interrupted", "aborted"} for reason in reasons):
            return "interrupted"
        if len(self.terminal_choices) == self.expected_choices:
            # E.g. length/content_filter still end the provider attempt. The
            # business consumer must independently reject truncated/refused text.
            return "completed"
        return None

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stream, name)

    def __aiter__(self) -> Any:
        return self

    async def __anext__(self) -> Any:
        token = measurement_active.set(True)
        try:
            if self.iterator is None:
                self.iterator = self.stream.__aiter__()
            chunk = await self.iterator.__anext__()
            self.meter.chunk(chunk)
            if getattr(chunk, "error", None):
                self.terminal_choices[0] = "error"
            for position, choice in enumerate(getattr(chunk, "choices", []) or []):
                index = getattr(choice, "index", position)
                reason = getattr(choice, "finish_reason", None)
                if (
                    type(index) is int
                    and 0 <= index < self.expected_choices
                    and isinstance(reason, str)
                    and reason.strip()
                ):
                    if self.terminal_choices.get(index) not in {"error", "failed", "interrupted", "cancelled", "aborted", "canceled"}:
                        self.terminal_choices[index] = reason.strip().lower()
            return chunk
        except StopAsyncIteration:
            await asyncio.to_thread(self.meter.finish, status=self._terminal_status() or "interrupted")
            raise
        except (asyncio.CancelledError, GeneratorExit):
            # A consumer may time out while awaiting an optional usage trailer
            # after the provider already sent its authoritative terminal frame.
            await self.close()
            raise
        except BaseException as exc:
            self.terminal_choices[0] = "failed"
            try:
                await asyncio.to_thread(self.meter.finish, status="failed")
            except asyncio.CancelledError:
                self.meter.finish(status="failed")
            raise exc
        finally:
            measurement_active.reset(token)

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        from deeptutor.core.stream_cleanup import close_stream

        try:
            if self.iterator is not self.stream:
                await close_stream(self.iterator)
            await close_stream(self.stream)
        finally:
            await asyncio.to_thread(self.meter.finish, status=self._terminal_status() or "interrupted")

    async def aclose(self) -> None:
        await self.close()

    async def __aenter__(self) -> Any:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.close()


def instrument_client(client: Any, *, model: str = "", provider: str = "", config: Any = None, defer_dispatch: bool = False) -> Any:
    create = client.chat.completions.create

    async def measured_create(**kwargs: Any) -> Any:
        from deeptutor.core.untrusted_content import tool_wire_messages

        if not measurement_active.get() and "messages" in kwargs:
            kwargs["messages"] = tool_wire_messages(kwargs["messages"])
        from .billing_identity import transport_identity
        transport = transport_identity(config, current_call_attribution()) if config is not None else None
        # A per-request header can replace the configured authentication.
        if kwargs.get('extra_headers'):
            transport = {'transport_revision':'0'*64,'channel':'unknown'}
        meter = await _begin_measurement(
            model=kwargs.get("model") or model,
            provider=provider,
            messages=kwargs.get("messages"),
            transport=transport,
            defer_dispatch=defer_dispatch,
            max_tokens=kwargs.get("max_completion_tokens") or kwargs.get("max_output_tokens") or kwargs.get("max_tokens"),
        )
        provider_token = _provider_meter.set(meter if meter.enabled else _provider_meter.get())
        token = measurement_active.set(True)
        try:
            result = await create(**kwargs)
            if kwargs.get("stream"):
                return MeasuredStream(result, meter, expected_choices=kwargs.get("n", 1))
            await asyncio.to_thread(meter.finish, result)
            return result
        except (asyncio.CancelledError, GeneratorExit):
            await asyncio.to_thread(meter.finish, status="interrupted")
            raise
        except BaseException:
            await asyncio.to_thread(meter.finish, status="failed")
            raise
        finally:
            measurement_active.reset(token)
            _provider_meter.reset(provider_token)

    client.chat.completions.create = measured_create
    return client
