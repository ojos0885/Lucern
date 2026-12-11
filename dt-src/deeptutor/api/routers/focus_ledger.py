"""Silent focus ledger API routes (/api/focus-ledger)."""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses.focus_ledger import (
    FocusFlushResponse,
    FocusHeartbeatResponse,
    FocusWeeklySummaryResponse,
    FocusWrappedSnapshotResponse,
)
from deeptutor.services.focus_ledger.exports import get_wrapped_snapshot
from deeptutor.services.focus_ledger.service import (
    flush_focus_segments,
    get_weekly_summary,
    record_heartbeat,
)

router = APIRouter()


class FocusHeartbeatRequest(BaseModel):
    client_event_id: str = Field(min_length=1, max_length=128)
    surface_kind: Literal["whiteboard", "step_scaffold", "reading", "review_card", "calc_drill"]
    subject_id: str | None = Field(default=None, max_length=128)
    path_id: str | None = Field(default=None, max_length=128)
    kc_id: str | None = Field(default=None, max_length=128)
    workspace_id: str | None = Field(default=None, max_length=128)
    delta_sec: float = Field(allow_inf_nan=False)
    active_source: Literal["interaction", "whiteboard_audio"] = "interaction"
    observed_at: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    timezone: str = Field(default="UTC", max_length=64)


class FocusFlushRequest(BaseModel):
    segment_id: str | None = Field(default=None, max_length=128)
    reason: Literal["blur", "unload", "route_change", "idle", "suspend"] = "unload"
    observed_at: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)


@router.post(
    "/heartbeat",
    response_model=FocusHeartbeatResponse,
    operation_id="record_focus_heartbeat",
    openapi_extra={"x-contract-surface": "browser"},
)
async def post_focus_heartbeat(payload: FocusHeartbeatRequest):
    try:
        return await asyncio.to_thread(
            record_heartbeat,
            client_event_id=payload.client_event_id,
            surface_kind=payload.surface_kind,
            delta_sec=payload.delta_sec,
            subject_id=payload.subject_id,
            path_id=payload.path_id,
            kc_id=payload.kc_id,
            workspace_id=payload.workspace_id,
            active_source=payload.active_source,
            observed_at=payload.observed_at,
            timezone=payload.timezone,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/flush",
    response_model=FocusFlushResponse,
    operation_id="flush_focus_segments",
    openapi_extra={"x-contract-surface": "browser"},
)
async def post_focus_flush(payload: FocusFlushRequest):
    try:
        return await asyncio.to_thread(
            flush_focus_segments,
            segment_id=payload.segment_id,
            reason=payload.reason,
            observed_at=payload.observed_at,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get(
    "/weekly-summary",
    response_model=FocusWeeklySummaryResponse,
    operation_id="get_focus_weekly_summary",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_focus_weekly_summary_route(
    week_start: str = Query(default="", max_length=32),
    timezone: str = Query(default="UTC", max_length=64),
):
    try:
        return await asyncio.to_thread(
            get_weekly_summary,
            week_start=week_start,
            timezone=timezone,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get(
    "/wrapped-snapshot",
    response_model=FocusWrappedSnapshotResponse,
    operation_id="get_focus_wrapped_snapshot",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_focus_wrapped_snapshot_route(
    days: int = Query(default=30, ge=1, le=365),
    timezone: str = Query(default="UTC", max_length=64),
):
    try:
        return await asyncio.to_thread(
            get_wrapped_snapshot,
            days=days,
            timezone=timezone,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
