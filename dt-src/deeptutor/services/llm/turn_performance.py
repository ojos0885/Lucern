"""Measurements for one admitted turn. The private ledger never stores message text."""

from __future__ import annotations

import asyncio
from contextlib import closing
import json
import logging
import sqlite3
import time
from typing import Literal

from pydantic import BaseModel

from deeptutor.multi_user.context import get_current_user
from deeptutor.services.workspace.context import current_workspace_id
from . import usage_ledger
from .attribution import safe_identifier

logger = logging.getLogger(__name__)


class TurnBudget(BaseModel):
    status: Literal["configured", "unset", "restricted", "unrecorded", "unavailable"]
    policy_version: int | None = None
    captured_at: float | None = None
    currency: str | None = None
    amount: str | None = None
    threshold_percent: int | None = None
    timezone: str | None = None


class PerformanceCall(BaseModel):
    call_id: str
    operation_id: str | None = None
    task_kind: str | None = None
    model: str | None = None
    provider: str | None = None
    status: str
    usage_state: Literal["reported", "estimated", "unconfirmed", "pending"]
    started_at: float
    finished_at: float | None = None
    total_tokens: int | None = None
    cache_read_input_tokens: int | None = None
    reasoning_tokens: int | None = None
    stream_open_seconds: float | None = None
    first_model_delta_seconds: float | None = None
    open_to_first_delta_seconds: float | None = None
    generation_seconds: float | None = None
    duration_seconds: float | None = None


class TurnPerformance(BaseModel):
    session_id: str
    turn_id: str
    task_kind: str
    status: str
    wall_seconds: float | None
    first_answer_event_seconds: float | None
    ledger_status: Literal["available", "unrecorded", "unavailable"]
    reported_tokens: int | None
    estimated_tokens: int | None
    pending_calls: int | None
    budget: TurnBudget
    calls: list[PerformanceCall]


def capture_turn_budget(session_id: str, turn_id: str) -> None:
    """Keep admission-time values in the private account ledger, outside replay events."""
    from deeptutor.services.settings.billing_policy import read_policy
    from deeptutor.services.settings.provider_funds_store import FundsUnavailable
    from deeptutor.utils.secret_files import ensure_private_directory, ensure_private_file

    if not get_current_user().is_admin:
        return
    try:
        captured_at = time.time()
        try:
            policy = read_policy()
            value = policy["budget"]
            snapshot = TurnBudget(
                status="configured" if value else "unset",
                captured_at=captured_at,
                policy_version=policy["version"],
                **(value or {}),
            )
        except (FundsUnavailable, ValueError, OSError):
            snapshot = TurnBudget(status="unavailable", captured_at=captured_at)
        path = usage_ledger.ledger_path()
        ensure_private_directory(path.parent)
        with closing(sqlite3.connect(path, timeout=0.25)) as conn, conn:
            ensure_private_file(path)
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""CREATE TABLE IF NOT EXISTS llm_turn_budgets (
                workspace_id TEXT NOT NULL, session_id TEXT NOT NULL,
                turn_id TEXT NOT NULL, snapshot_json TEXT NOT NULL,
                PRIMARY KEY (workspace_id, session_id, turn_id))""")
            conn.execute(
                "INSERT OR IGNORE INTO llm_turn_budgets VALUES (?, ?, ?, ?)",
                (current_workspace_id(), session_id, turn_id, snapshot.model_dump_json()),
            )
    except (sqlite3.Error, OSError, ValueError, RuntimeError):
        # Optional telemetry cannot prevent a learner from starting their task.
        logger.warning("Could not capture the budget at turn admission", exc_info=True)


def _call(row, pending=False):
    call_id, started, raw = row
    data = json.loads(raw)
    status = "pending" if pending else str(data.get("status") or "unknown")
    if pending:
        state = "pending"
    elif data.get("estimated") is False:
        state = "reported"
    elif status in {"failed", "interrupted", "cancelled"} or data.get("estimated") is not True:
        state = "unconfirmed"
    else:
        state = "estimated"
    opened, first = data.get("stream_open_seconds"), data.get("ttft_seconds")
    return PerformanceCall(
        call_id=call_id,
        started_at=started,
        status=status,
        usage_state=state,
        operation_id=safe_identifier(data.get("operation_id")),
        task_kind=safe_identifier(data.get("task_kind")),
        model=safe_identifier(data.get("reported_model")) or safe_identifier(data.get("model")),
        provider=safe_identifier(data.get("provider")),
        finished_at=data.get("finished_at"),
        total_tokens=data.get("total_tokens") if state in {"reported", "estimated"} else None,
        cache_read_input_tokens=data.get("cache_read_input_tokens")
        if state == "reported"
        else None,
        reasoning_tokens=data.get("reasoning_tokens") if state == "reported" else None,
        stream_open_seconds=opened,
        first_model_delta_seconds=first,
        open_to_first_delta_seconds=first - opened
        if first is not None and opened is not None and first >= opened
        else None,
        generation_seconds=data.get("generation_seconds"),
        duration_seconds=data.get("duration_seconds"),
    )


def _ledger_for_turn(session_id, turn_id):
    path = usage_ledger.ledger_path()
    scope = current_workspace_id()
    admin = get_current_user().is_admin
    budget = TurnBudget(status="unrecorded" if admin else "restricted")
    calls = []
    if not path.is_file():
        return calls, budget
    with closing(
        sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=1)
    ) as conn:
        # The start marker can become a finished row between two separate reads.
        conn.execute("BEGIN")
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if admin and "llm_turn_budgets" in tables:
            row = conn.execute(
                "SELECT snapshot_json FROM llm_turn_budgets WHERE workspace_id=? AND session_id=? AND turn_id=?",
                (scope, session_id, turn_id),
            ).fetchone()
            if row:
                budget = TurnBudget.model_validate_json(row[0])
        if "llm_calls" in tables:
            calls.extend(
                _call(row)
                for row in conn.execute(
                    "SELECT call_id, started_at, usage_json FROM llm_calls WHERE turn_id=? AND session_id=?",
                    (turn_id, session_id),
                )
            )
        if "llm_call_starts" in tables:
            sql = """SELECT s.call_id, s.started_at, s.metadata_json FROM llm_call_starts s
                     WHERE s.turn_id=? AND s.session_id=?"""
            if "llm_calls" in tables:
                sql += " AND NOT EXISTS (SELECT 1 FROM llm_calls c WHERE c.call_id=s.call_id)"
            calls.extend(
                _call(row, pending=True) for row in conn.execute(sql, (turn_id, session_id))
            )
    calls.sort(key=lambda c: (c.started_at, c.call_id))
    return calls, budget


def video_performance_kind(metadata):
    source = metadata.get("video_study_source") if isinstance(metadata, dict) else None
    config = source.get("config") if isinstance(source, dict) else None
    task = config.get("video_study_task") if isinstance(config, dict) else None
    return f"video_{task}" if task in ("points", "article") else None


async def _markers(store, turn_id):
    from deeptutor.core.stream import StreamEvent, StreamEventType
    from deeptutor.services.session._turn_runtime_shared import _should_capture_assistant_content

    # SQLite can find these two markers without loading the full conversation.
    fast = getattr(store, "get_turn_performance_markers", None)
    if callable(fast):
        return await fast(turn_id)
    kind, first = None, None
    for event in await store.get_turn_events(turn_id):
        meta = event.get("metadata") or {}
        if event["type"] == "session" and event.get("source") == "turn_runtime":
            kind = video_performance_kind(meta)
        elif kind and event["type"] in {"tool_call", "tool_result"}:
            first = None
        elif (
            first is None and event["type"] == "content" and str(event.get("content") or "").strip()
        ):
            if _should_capture_assistant_content(
                StreamEvent(type=StreamEventType.CONTENT, metadata=meta)
            ):
                first = event.get("timestamp")
    return kind, first


async def performance_for_turn(store, turn):
    kind, first = await _markers(store, turn["id"])
    try:
        calls, budget = await asyncio.to_thread(_ledger_for_turn, turn["session_id"], turn["id"])
        # A legacy turn can predate durable recording entirely. Its missing
        # rows are not evidence of zero spend. A new admission receipt identifies
        # a monitored turn even when it was cancelled before the first call.
        status = "available" if calls or budget.captured_at is not None else "unrecorded"
    except (sqlite3.Error, OSError, ValueError):
        calls, status = [], "unavailable"
        budget = TurnBudget(status="unavailable" if get_current_user().is_admin else "restricted")
    available = status == "available"
    start = turn["created_at"]
    finish = turn.get("finished_at")
    return TurnPerformance(
        session_id=turn["session_id"],
        turn_id=turn["id"],
        task_kind=kind or turn.get("capability") or "unknown",
        status=turn["status"],
        wall_seconds=finish - start if finish is not None and finish >= start else None,
        first_answer_event_seconds=first - start if first is not None and first >= start else None,
        ledger_status=status,
        reported_tokens=sum(c.total_tokens or 0 for c in calls if c.usage_state == "reported")
        if available
        else None,
        estimated_tokens=sum(c.total_tokens or 0 for c in calls if c.usage_state == "estimated")
        if available
        else None,
        pending_calls=sum(c.usage_state in {"pending", "unconfirmed"} for c in calls)
        if available
        else None,
        budget=budget,
        calls=calls,
    )
