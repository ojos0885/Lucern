"""Standalone FastAPI router for Study Flow & Trust UX (Lucern v1.4.0 Boost #7C).

Exports bare ``router = APIRouter()`` for integration wiring by the main coordinator
(e.g., mounted under ``/api/study-flow`` in ``deeptutor/api/module_routes.py`` or ``main.py``).

Endpoints:
- ``POST /backlog-recovery/evaluate``: Gentle comeback trigger evaluation (0-Token).
- ``POST /backlog-recovery/plan``: Soft-restart FSRS-6 recovery plan preserving S & D.
- ``POST /backlog-recovery/pause-new-cards``: Pre-exam stop-bleeding new-card pause toggle.
- ``POST /backlog-recovery/nudge-interval``: Transparent single-card interval micro-adjustment.
- ``POST /socratic/micro-turn``: 3-stage Micro-Turn Socratic state machine & output guard.
- ``POST /token-savings/estimate``: Deterministic non-anxious TokenSavingsSummary builder.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from deeptutor.services.cognition.micro_turn_socratic import (
    DEFAULT_BASELINE_VERBOSE_TOKENS,
    DEFAULT_MAX_NUDGE_TURNS,
    MicroTurnStage,
    MicroTurnStepResult,
    TokenSavingsMode,
    TokenSavingsSummary,
    compute_token_savings_summary,
    run_micro_turn_step,
)
from deeptutor.services.practice.backlog_recovery import (
    DEFAULT_DAILY_CAP,
    DEFAULT_SPREAD_DAYS,
    MAX_SAFE_INTERVAL_DAYS,
    MIN_SAFE_INTERVAL_DAYS,
    apply_pause_new_cards_preference,
    build_gentle_recovery_plan,
    build_pause_new_cards_config,
    evaluate_backlog_trigger,
    nudge_card_interval,
)

router = APIRouter()


class BacklogEvaluateRequest(BaseModel):
    days_since_last_review: int | None = Field(default=None, ge=0, le=3650)
    overdue_count: int = Field(default=0, ge=0, le=100000)
    daily_cap: int = Field(default=DEFAULT_DAILY_CAP, ge=1, le=60)
    spread_days: int = Field(default=DEFAULT_SPREAD_DAYS, ge=1, le=30)


class BacklogRecoveryPlanRequest(BaseModel):
    cards: list[dict[str, Any]] = Field(default_factory=list, max_length=5000)
    daily_cap: int = Field(default=DEFAULT_DAILY_CAP, ge=1, le=60)
    spread_days: int = Field(default=DEFAULT_SPREAD_DAYS, ge=1, le=30)
    days_since_last_review: int | None = Field(default=None, ge=0, le=3650)
    timezone_name: str = Field(default="UTC", max_length=64)
    now: float | None = Field(default=None, gt=0)


class PauseNewCardsRequest(BaseModel):
    paused: bool = True
    previous_new_cards_per_day: int = Field(default=15, ge=1, le=100)
    desired_retention: float = Field(default=0.90, ge=0.75, le=0.97)
    persist: bool = False
    timezone_name: str = Field(default="UTC", max_length=64)


class NudgeCardIntervalRequest(BaseModel):
    card: dict[str, Any] = Field(default_factory=dict)
    target_interval_days: float
    min_days: float = Field(default=MIN_SAFE_INTERVAL_DAYS, ge=1.0, le=365.0)
    max_days: float = Field(default=MAX_SAFE_INTERVAL_DAYS, ge=1.0, le=365.0)
    now: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _validate_bounds(self) -> NudgeCardIntervalRequest:
        if self.min_days > self.max_days:
            raise ValueError("min_days cannot exceed max_days.")
        return self


class MicroTurnSocraticRequest(BaseModel):
    current_stage: MicroTurnStage | None = None
    turn_index: int = Field(default=1, ge=1, le=50)
    topic: str = Field(default="", max_length=200)
    student_response: str = Field(default="", max_length=2000)
    reference_answer: str = Field(default="", max_length=1000)
    key_step_hint: str = Field(default="", max_length=400)
    key_step_keywords: list[str] = Field(default_factory=list, max_length=20)
    student_requested_help: bool = False
    candidate_reply: str | None = Field(default=None, max_length=4000)
    max_nudge_turns: int = Field(default=DEFAULT_MAX_NUDGE_TURNS, ge=1, le=10)
    language: str = Field(default="zh", max_length=16)
    local_zero_token: bool = True
    total_prompt_tokens: int = Field(default=0, ge=0)
    cached_prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    local_engine_name: str = Field(default="SymPy", max_length=48)


class TokenSavingsEstimateRequest(BaseModel):
    mode: TokenSavingsMode | None = None
    total_prompt_tokens: int = Field(default=0, ge=0)
    cached_prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    baseline_tokens: int = Field(default=DEFAULT_BASELINE_VERBOSE_TOKENS, ge=0)
    local_engine_name: str = Field(default="SymPy", max_length=48)


@router.post("/backlog-recovery/evaluate")
async def evaluate_backlog_recovery_endpoint(payload: BacklogEvaluateRequest) -> dict[str, Any]:
    """Evaluate gentle comeback trigger without scary red-badge pressure (0-Token)."""
    result = evaluate_backlog_trigger(
        days_since_last_review=payload.days_since_last_review,
        overdue_count=payload.overdue_count,
        daily_cap=payload.daily_cap,
        spread_days=payload.spread_days,
    )
    savings = compute_token_savings_summary(
        mode="local_zero_token",
        local_engine_name="FSRS-6",
    )
    return {**result, "token_savings": savings.model_dump()}


@router.post("/backlog-recovery/plan")
async def build_backlog_recovery_plan_endpoint(payload: BacklogRecoveryPlanRequest) -> dict[str, Any]:
    """Generate a soft-restart FSRS-6 backlog recovery plan preserving S and D 100%."""
    try:
        plan = await asyncio.to_thread(
            build_gentle_recovery_plan,
            payload.cards,
            payload.daily_cap,
            payload.spread_days,
            days_since_last_review=payload.days_since_last_review,
            now=payload.now,
            timezone_name=payload.timezone_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    savings = compute_token_savings_summary(
        mode="local_zero_token",
        local_engine_name="FSRS-6",
    )
    return {**plan, "token_savings": savings.model_dump()}


@router.post("/backlog-recovery/pause-new-cards")
async def pause_new_cards_endpoint(payload: PauseNewCardsRequest) -> dict[str, Any]:
    """Toggle pre-exam stop-bleeding new-card pause mode."""
    try:
        if payload.persist:
            config = await asyncio.to_thread(
                apply_pause_new_cards_preference,
                payload.paused,
                restore_new_cards_per_day=payload.previous_new_cards_per_day,
                timezone_name=payload.timezone_name,
            )
        else:
            config = build_pause_new_cards_config(
                payload.paused,
                previous_new_cards_per_day=payload.previous_new_cards_per_day,
                desired_retention=payload.desired_retention,
            )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    savings = compute_token_savings_summary(
        mode="local_zero_token",
        local_engine_name="FSRS-6",
    )
    return {**config, "token_savings": savings.model_dump()}


@router.post("/backlog-recovery/nudge-interval")
async def nudge_card_interval_endpoint(payload: NudgeCardIntervalRequest) -> dict[str, Any]:
    """Transparently adjust a single card's next-review interval with safety clamping."""
    try:
        result = nudge_card_interval(
            payload.card,
            payload.target_interval_days,
            now=payload.now,
            min_days=payload.min_days,
            max_days=payload.max_days,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    savings = compute_token_savings_summary(
        mode="local_zero_token",
        local_engine_name="FSRS-6",
    )
    return {**result, "token_savings": savings.model_dump()}


@router.post("/socratic/micro-turn", response_model=MicroTurnStepResult)
async def socratic_micro_turn_endpoint(payload: MicroTurnSocraticRequest) -> MicroTurnStepResult:
    """Advance the 3-stage Micro-Turn Socratic engine and return guarded reply + token savings."""
    return run_micro_turn_step(
        current_stage=payload.current_stage,
        turn_index=payload.turn_index,
        topic=payload.topic,
        student_response=payload.student_response,
        reference_answer=payload.reference_answer,
        key_step_hint=payload.key_step_hint,
        key_step_keywords=payload.key_step_keywords,
        student_requested_help=payload.student_requested_help,
        candidate_reply=payload.candidate_reply,
        max_nudge_turns=payload.max_nudge_turns,
        language=payload.language,
        local_zero_token=payload.local_zero_token,
        total_prompt_tokens=payload.total_prompt_tokens,
        cached_prompt_tokens=payload.cached_prompt_tokens,
        completion_tokens=payload.completion_tokens,
        local_engine_name=payload.local_engine_name,
    )


@router.post("/token-savings/estimate", response_model=TokenSavingsSummary)
async def estimate_token_savings_endpoint(payload: TokenSavingsEstimateRequest) -> TokenSavingsSummary:
    """Calculate deterministic, calm TokenSavingsSummary metadata."""
    return compute_token_savings_summary(
        mode=payload.mode,
        total_prompt_tokens=payload.total_prompt_tokens,
        cached_prompt_tokens=payload.cached_prompt_tokens,
        completion_tokens=payload.completion_tokens,
        baseline_tokens=payload.baseline_tokens,
        local_engine_name=payload.local_engine_name,
    )
