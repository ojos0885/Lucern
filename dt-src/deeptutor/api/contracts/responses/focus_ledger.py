"""Response contracts for the silent focus ledger API."""

from __future__ import annotations

from pydantic import Field

from . import ResponsePayload


class FocusHeartbeatResponse(ResponsePayload):
    segment_id: str
    accepted_sec: float
    total_segment_sec: float
    truncated_reason: str | None = None


class FocusFlushResponse(ResponsePayload):
    closed_count: int
    total_closed_sec: float


class FocusSubjectSummaryItem(ResponsePayload):
    subject_id: str
    label_zh: str
    minutes: float
    share_pct: float


class FocusDaily7dItem(ResponsePayload):
    date: str
    weekday_index: int
    minutes: float


class FocusSurfaceSummaryItem(ResponsePayload):
    surface_kind: str
    minutes: float


class FocusWeeklySummaryResponse(ResponsePayload):
    week_start: str
    week_end: str
    timezone: str
    total_minutes: float
    prev_week_minutes: float
    delta_pct: float | None = None
    active_days: int
    subjects: list[FocusSubjectSummaryItem] = Field(default_factory=list)
    daily_7d: list[FocusDaily7dItem] = Field(default_factory=list)
    surfaces: list[FocusSurfaceSummaryItem] = Field(default_factory=list)


class FocusWrappedSnapshotResponse(ResponsePayload):
    schema_version: int = 1
    days: int
    timezone: str
    total_focus_minutes: float
    active_days: int
    top_subjects: list[FocusSubjectSummaryItem] = Field(default_factory=list)
    calc_drill_levels_passed: int
    calc_drill_attempts: int
    roi_goldmine_resolved: int
    truncated_suspend_count: int
    generated_at: float
