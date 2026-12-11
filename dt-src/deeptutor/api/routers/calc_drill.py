"""Pure SymPy Kaoyan Calculation 300-Level Engine API routes (`/api/question-notebook/practice/calc-drill`)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Path as FastAPIPath, Query
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.api.contracts.responses import calc_drill as cd_responses
from deeptutor.services.practice.calc_drill import (
    create_session_payload,
    get_curriculum_payload,
    get_weakness_radar_payload,
    grade_attempt,
    normalize_track,
    resolve_dispatch_kc_ids,
)

router = APIRouter()


class CalcSessionRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    track: str | None = None
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    count: int = Field(default=1, ge=1, le=5)


class CalcGradeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    seed: int = Field(ge=0, le=2_147_483_647)
    answer: str = Field(max_length=2000)
    elapsed_sec: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    track: str | None = None
    workspace_id: str | None = None
    first_input_ms: int | None = Field(default=None, ge=0)
    step0_passed: bool | None = None


class CalcDispatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    path_id: str = Field(min_length=1, max_length=128)
    levels: list[str] = Field(default_factory=list)
    duration_minutes: int = Field(default=10, ge=3, le=60)
    focus_slip_codes: list[str] = Field(default_factory=list)


def _normalize_track_or_422(track: str | None) -> str:
    try:
        return normalize_track(track)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/curriculum",
    response_model=cd_responses.CalcCurriculumResponse,
    operation_id="get_calc_drill_curriculum",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_calc_drill_curriculum_endpoint(
    track: str = Query(default="M1"),
) -> dict[str, Any]:
    """Return the 300-level calculation curriculum filtered by Kaoyan track (`M1`/`M2`/`M3`)."""
    norm_track = _normalize_track_or_422(track)
    return await asyncio.to_thread(get_curriculum_payload, track=norm_track)


@router.post(
    "/levels/{level_no}/session",
    response_model=cd_responses.CalcSessionResponse,
    operation_id="create_calc_drill_session",
    openapi_extra={"x-contract-surface": "browser"},
)
async def create_calc_drill_session_endpoint(
    level_no: int = FastAPIPath(..., ge=1, le=300),
    body: CalcSessionRequest | None = None,
) -> dict[str, Any]:
    """Generate deterministic SymPy calculation drill session items without leaking expected answers."""
    req = body or CalcSessionRequest()
    norm_track = _normalize_track_or_422(req.track) if req.track is not None else None
    try:
        return await asyncio.to_thread(
            create_session_payload,
            level_no=level_no,
            track=norm_track,
            seed=req.seed,
            count=req.count,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/levels/{level_no}/grade",
    response_model=cd_responses.CalcGradeResponse,
    operation_id="grade_calc_drill_attempt",
    openapi_extra={"x-contract-surface": "browser"},
)
async def grade_calc_drill_attempt_endpoint(
    body: CalcGradeRequest,
    level_no: int = FastAPIPath(..., ge=1, le=300),
) -> dict[str, Any]:
    """Grade a student calculation submission, record account progress, and emit zero-spoiler diagnostics."""
    norm_track = _normalize_track_or_422(body.track) if body.track is not None else None
    try:
        return await asyncio.to_thread(
            grade_attempt,
            level_no=level_no,
            seed=body.seed,
            answer=body.answer,
            elapsed_sec=body.elapsed_sec,
            track=norm_track,
            workspace_id=body.workspace_id,
            first_input_ms=body.first_input_ms,
            step0_passed=body.step0_passed,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/weakness-radar",
    response_model=cd_responses.CalcWeaknessRadarResponse,
    operation_id="get_calc_drill_weakness_radar",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_calc_drill_weakness_radar_endpoint(
    track: str = Query(default="M1"),
) -> dict[str, Any]:
    """Return 7-domain calculation accuracy, mastery ratio, top misconception slips, and recommendations."""
    norm_track = _normalize_track_or_422(track)
    return await asyncio.to_thread(get_weakness_radar_payload, track=norm_track)


@router.post(
    "/dispatch",
    response_model=cd_responses.CalcDispatchResponse,
    operation_id="dispatch_calc_drill_warmup",
    openapi_extra={"x-contract-surface": "browser"},
)
async def dispatch_calc_drill_warmup_endpoint(
    body: CalcDispatchRequest,
) -> dict[str, Any]:
    """Inject targeted calculation warmup items into today's Session Director plan for `path_id`."""
    raw_pid = body.path_id
    clean_pid = raw_pid.strip()
    if (
        not clean_pid
        or ".." in raw_pid
        or "/" in raw_pid
        or "\\" in raw_pid
        or ":" in raw_pid
    ):
        raise HTTPException(status_code=400, detail="Invalid path_id")

    def _run_dispatch() -> dict[str, Any]:
        from deeptutor.multi_user.learning_access import assert_learning_path_access

        try:
            assert_learning_path_access(clean_pid)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        resolved_kc_ids = resolve_dispatch_kc_ids(body.levels)
        try:
            from deeptutor.learning.session_director import inject_calc_warmup
        except ImportError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc

        try:
            plan = inject_calc_warmup(
                clean_pid,
                levels=resolved_kc_ids,
                duration_minutes=body.duration_minutes,
                focus_slip_codes=body.focus_slip_codes,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ImportError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc

        items = plan.get("items") or []
        launch_href = str(items[0]["launch_href"]) if items else ""
        return {
            "dispatched": True,
            "path_id": clean_pid,
            "director_session_id": str(plan["director_session_id"]),
            "injected_count": max(1, len(resolved_kc_ids)),
            "launch_href": launch_href,
        }

    return await asyncio.to_thread(_run_dispatch)
