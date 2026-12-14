"""Strict response & request DTOs for Session Director, Exam ROI injection & 2-miss intervention."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from .mastery import StepSubmitResponse, StrictMasteryPayload


class DirectorItemPayload(StrictMasteryPayload):
    item_id: str
    order_index: int = Field(ge=0)
    kc_id: str
    boss_id: str | None = None
    title_zh: str
    title_en: str = ""
    item_kind: Literal[
        "m0_warmup",
        "new_kc",
        "interleave_review",
        "boss_fusion",
        "final_cram",
    ]
    stage: Literal["learn", "practice", "review"]
    quadrant: Literal["Q1_goldmine", "Q2_guard", "Q3_defer", "Q4_ballast", "core_new"]
    roi_score: float = Field(ge=0.0)
    est_minutes: int = Field(ge=1)
    calibrated_minutes: int = Field(ge=1)
    outcome: Literal["pending", "in_progress", "completed", "skipped", "deferred"]
    launch_href: str


class DirectorDailyPlanPayload(StrictMasteryPayload):
    director_session_id: str
    path_id: str
    subject_id: str
    iso_date: str
    stage_phase: Literal["foundation_advance", "synthesis_boss", "final_insulation"]
    days_to_exam: int | None = None
    cram_only: bool
    new_kc_quota: int = Field(ge=0)
    desired_retention: float = Field(ge=0.7, le=0.99)
    strategy: Literal["probe_first", "teach_first"]
    kaoyan_track: str | None = None
    budget_minutes: int = Field(ge=5, le=240)
    calibrated_multiplier: float = Field(ge=0.4, le=2.5)
    calibration_sample_count: int = Field(ge=0)
    status: Literal["planned", "active", "compressed", "wrapped_early", "completed"]
    compressed_from_minutes: int | None = None
    compress_notice_zh: str = ""
    compress_notice_en: str = ""
    items: list[DirectorItemPayload] = Field(default_factory=list)


class DirectorTodayResponse(StrictMasteryPayload):
    has_plan: bool
    path_id: str = ""
    plan: DirectorDailyPlanPayload | None = None


class DirectorStartRequest(StrictMasteryPayload):
    item_id: str | None = Field(default=None, max_length=128)


class DirectorAdvanceRequest(StrictMasteryPayload):
    item_id: str = Field(min_length=1, max_length=128)
    outcome: Literal["completed", "skipped", "deferred"]
    actual_active_sec: float = Field(default=0.0, ge=0.0, le=14400.0)


class SessionRecap30sPayload(StrictMasteryPayload):
    completed_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    deferred_count: int = Field(ge=0)
    total_active_minutes: float = Field(ge=0.0)
    mastered_kcs: list[str] = Field(default_factory=list)
    deferred_kcs: list[str] = Field(default_factory=list)
    summary_zh: str
    summary_en: str
    next_step_href: str


class DirectorAdvanceResponse(StrictMasteryPayload):
    plan: DirectorDailyPlanPayload
    next_item: DirectorItemPayload | None = None
    session_completed: bool
    recap_30s: SessionRecap30sPayload | None = None


class DirectorCompressRequest(StrictMasteryPayload):
    target_minutes: int = Field(default=10, ge=5, le=60)
    language: Literal["zh", "en"] = "zh"


class DirectorCompressResponse(StrictMasteryPayload):
    plan: DirectorDailyPlanPayload
    kept_item_ids: list[str] = Field(default_factory=list)
    deferred_item_ids: list[str] = Field(default_factory=list)
    rescheduled_spread_days: int = Field(ge=2, le=4)
    compute_ms: float = Field(ge=0.0)
    notice_zh: str
    notice_en: str


class DirectorWrapEarlyRequest(StrictMasteryPayload):
    actual_active_sec: float = Field(default=0.0, ge=0.0, le=14400.0)
    language: Literal["zh", "en"] = "zh"


class DirectorWrapEarlyResponse(StrictMasteryPayload):
    plan: DirectorDailyPlanPayload
    recap_30s: SessionRecap30sPayload


class ExamRoiInjectRequest(StrictMasteryPayload):
    active_exam_set_ids: list[str] | None = None
    target_exam_date: str | None = None


class InterventionOptionPayload(StrictMasteryPayload):
    id: Literal["worked_demo", "detour_1hop"]
    enabled: bool
    requires_pin: bool = False
    kc_id: str | None = None
    m0_pack_id: str | None = None


class InterventionDualChoicePrompt(StrictMasteryPayload):
    consecutive_misses: int = Field(ge=2)
    kc_id: str
    worked_demo_locked: bool
    requires_pin: bool
    mutates_verified_mastered: Literal[False] = False
    detour_available: bool
    detour_kc_id: str | None = None
    detour_m0_pack_id: str | None = None
    options: list[InterventionOptionPayload] = Field(default_factory=list)


class StepSubmitWithInterventionResponse(StepSubmitResponse):
    intervention_prompt: InterventionDualChoicePrompt | None = None
    exam_variants: dict[str, Any] | None = None


__all__ = [
    "DirectorAdvanceRequest",
    "DirectorAdvanceResponse",
    "DirectorCompressRequest",
    "DirectorCompressResponse",
    "DirectorDailyPlanPayload",
    "DirectorItemPayload",
    "DirectorStartRequest",
    "DirectorTodayResponse",
    "DirectorWrapEarlyRequest",
    "DirectorWrapEarlyResponse",
    "ExamRoiInjectRequest",
    "InterventionDualChoicePrompt",
    "InterventionOptionPayload",
    "SessionRecap30sPayload",
    "StepSubmitWithInterventionResponse",
]
