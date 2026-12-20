"""Daily session preparation and personal FSRS schedule management."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from deeptutor.services.session import get_sqlite_session_store

from .core_routes import queue
from .shared import PracticeQuestion, _validate_timezone

router = APIRouter()


class DailySessionPrepareRequest(BaseModel):
    timezone: str = "UTC"
    limit: int | None = Field(default=None, ge=1, le=100)
    language: str = Field(default="zh", max_length=16)
    all_workspaces: bool = False
    allow_manual_review_override: bool = False
    mode: Literal["daily", "targeted"] = "daily"
    grade_band: str = Field(default="", max_length=32)

    @field_validator("mode", mode="before")
    @classmethod
    def _normalize_mode_alias(cls, value: Any) -> Any:
        if isinstance(value, str) and value.strip().lower() == "interleaved":
            return "daily"
        return value

    subject_id: str = Field(default="", max_length=128)
    module_id: str = Field(default="", max_length=128)
    kc_id: str = Field(default="", max_length=128)
    misconception_code: str = Field(default="", max_length=64)
    course_id: str = Field(default="", max_length=128)
    material_id: str = Field(default="", max_length=256)


class Phase2LessonInfo(BaseModel):
    path_id: str
    path_name: str
    module_name: str = ""
    kp_id: str
    kp_name: str
    href: str


class DailySessionCounts(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    practice: int = 0
    mastery: int = 0
    sprint: int = 0
    new_bank: int = 0


class DailySessionPrepareResponse(BaseModel):
    entry_ids: list[int] = Field(default_factory=list)
    questions: list[PracticeQuestion] = Field(default_factory=list)
    counts: DailySessionCounts = Field(default_factory=DailySessionCounts)
    total_due: int = 0
    suppressed_due_count: int = 0
    daily_budget: int = 20
    overview_only_no_debt: bool = False
    active_goal_tier: str | None = None
    vacation_active: bool = False
    vacation_start_date: str | None = None
    vacation_until: str | None = None
    vacation_days: int | None = None
    vacation_daily_cap: int = 0
    vacation_note: str = ""
    vacation_suppressed_due_count: int = 0
    needs_post_vacation_ramp: bool = False
    safe_dr_clamped: bool = False
    phase2_new_lesson: Phase2LessonInfo | None = None


@router.post("/daily-session/prepare", response_model=DailySessionPrepareResponse)
async def prepare_daily_session_endpoint(payload: DailySessionPrepareRequest):
    """Round 66 P0.3: Prepare inline Phase-1 interleaved due queue (Practice + Mastery + Sprint)
    and Phase-2 New Learning lesson target."""
    from deeptutor.services.practice.daily_session import prepare_daily_learning_session
    from deeptutor.services.practice.taxonomy import PracticeScopeFilter

    _validate_timezone(payload.timezone)
    scope_filter = PracticeScopeFilter(
        grade_band=payload.grade_band,
        subject_id=payload.subject_id,
        module_id=payload.module_id,
        kc_id=payload.kc_id,
        misconception_code=payload.misconception_code,
        course_id=payload.course_id,
        material_id=payload.material_id,
    )
    eff_scope = None if scope_filter.is_empty() else scope_filter
    store = get_sqlite_session_store()
    prepared = await prepare_daily_learning_session(
        store,
        timezone=payload.timezone,
        limit=payload.limit,
        language=payload.language,
        allow_manual_review_override=payload.allow_manual_review_override,
        mode=payload.mode,
        scope_filter=eff_scope,
    )
    if payload.all_workspaces and not (
        prepared.get("overview_only_no_debt") and not payload.allow_manual_review_override
    ):
        extra_rows = await queue(
            timezone=payload.timezone,
            limit=prepared["daily_budget"],
            all_workspaces=True,
            allow_manual_review_override=payload.allow_manual_review_override,
        )
        seen_keys = {
            (str(q.get("content_workspace_id") or ""), int(q["entry"]["id"]))
            for q in prepared["questions"]
        }
        for row in extra_rows:
            k = (str(row.get("content_workspace_id") or ""), int(row["entry"]["id"]))
            if k not in seen_keys and len(prepared["questions"]) < prepared["daily_budget"]:
                seen_keys.add(k)
                prepared["questions"].append(row)
                prepared["entry_ids"].append(int(row["entry"]["id"]))
        prepared["total_due"] = max(int(prepared["total_due"]), len(prepared["questions"]))
    return prepared


class PersonalizedFsrsProfileResponse(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    active: bool = False
    valid_reviews: int = 0
    min_reviews_required: int = 400
    default_holdout_log_loss: float | None = None
    personalized_holdout_log_loss: float | None = None
    fitted_at: float | None = None
    weights: list[float] = Field(default_factory=list)
    easy_days: dict[str, Any] | None = None
    hard_misuse_drift: dict[str, Any] | None = None


class EasyDaysUpdateRequest(BaseModel):
    weekday_weights: list[float] | dict[str, float] | None = None
    specific_dates: list[str] | None = None
    apply_now: bool = False
    dry_run: bool = True
    timezone: str = Field(default="UTC", max_length=64)
    horizon_days: int = Field(default=35, ge=7, le=90)


class ScheduleBreakRequest(BaseModel):
    break_days: int = Field(ge=1, le=60)
    spread_days: int = Field(default=7, ge=1, le=60)
    break_start_date: str | None = Field(default=None, max_length=32)
    direction: Literal["advance", "postpone"] = "advance"
    timezone: str = Field(default="UTC", max_length=64)
    dry_run: bool = True


class DisperseSiblingsRequest(BaseModel):
    group_strategy: Literal["auto", "knowledge_point"] = "auto"
    timezone: str = Field(default="UTC", max_length=64)
    dry_run: bool = True


class HardMisuseRemedyRequest(BaseModel):
    start_ts: float = Field(gt=0)
    end_ts: float = Field(gt=0)
    note: str = Field(default="", max_length=240)
    dry_run: bool = True


class HardMisuseUndoRequest(BaseModel):
    batch_id: str | None = Field(default=None, max_length=80)
    force: bool = False


class FsrsOperationResponse(BaseModel):
    model_config = ConfigDict(extra="allow", json_schema_serialization_defaults_required=True)

    ok: bool = True
    dry_run: bool = False
    easy_days: dict[str, Any] | None = None
    apply_result: dict[str, Any] | None = None
    migrated_count: int | None = None
    rescheduled_count: int | None = None
    groups_processed: int | None = None
    cards_evaluated: int | None = None
    moved_count: int | None = None
    batch_id: str | None = None
    affected_event_count: int | None = None
    affected_cognition_count: int | None = None
    affected_card_count: int | None = None
    restored_event_count: int | None = None
    restored_cognition_count: int | None = None
    skipped_conflict_count: int | None = None
    already_undone: bool | None = None
    reversible: bool | None = None
    reason: str | None = None


def _enforce_remedy_batch_acl(
    db_path: Path,
    batch_id: str | None,
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> None:
    if allowed_material_ids is None or not db_path.exists():
        return
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    with open_sqlite(db_path, timeout=5.0, row_factory=sqlite3.Row) as conn:
        has_batches = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_fsrs_remedy_batches'"
        ).fetchone()
        if not has_batches:
            return
        if batch_id is not None:
            row = conn.execute(
                "SELECT batch_id FROM practice_fsrs_remedy_batches WHERE batch_id = ?",
                (str(batch_id),),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT batch_id FROM practice_fsrs_remedy_batches WHERE undone_at IS NULL "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return
        resolved_id = str(row["batch_id"])
        has_nb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_nb:
            raise PermissionError(
                "Scoped learners cannot undo remedy batches without material ACL."
            )
        items = conn.execute(
            "SELECT DISTINCT entry_id FROM practice_fsrs_remedy_items WHERE batch_id = ? AND entry_id IS NOT NULL",
            (resolved_id,),
        ).fetchall()
        for item in items:
            eid = int(item["entry_id"])
            nb_row = conn.execute(
                "SELECT material_id FROM notebook_entries WHERE id = ?",
                (eid,),
            ).fetchone()
            mat_id = str(nb_row["material_id"] or "").strip() if nb_row is not None else ""
            if not mat_id or mat_id not in allowed_material_ids:
                raise PermissionError(
                    f"Remedy batch {resolved_id} contains entries outside allowed scope."
                )


def _latest_undoable_remedy_batch_id(
    db_path: Path,
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> str | None:
    if not db_path.exists():
        return None
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    with open_sqlite(db_path, timeout=5.0, row_factory=sqlite3.Row) as conn:
        has_batches = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_fsrs_remedy_batches'"
        ).fetchone()
        if not has_batches:
            return None
        rows = conn.execute(
            "SELECT batch_id FROM practice_fsrs_remedy_batches WHERE undone_at IS NULL "
            "ORDER BY created_at DESC, rowid DESC LIMIT 20"
        ).fetchall()
        if not rows:
            return None
        if allowed_material_ids is None:
            for row in rows:
                batch_id = str(row["batch_id"] or "").strip()
                if batch_id:
                    return batch_id
            return None
        has_nb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_nb:
            return None
        for row in rows:
            batch_id = str(row["batch_id"] or "").strip()
            if not batch_id:
                continue
            items = conn.execute(
                "SELECT DISTINCT entry_id FROM practice_fsrs_remedy_items WHERE batch_id = ? AND entry_id IS NOT NULL",
                (batch_id,),
            ).fetchall()
            in_scope = True
            for item in items:
                nb_row = conn.execute(
                    "SELECT material_id FROM notebook_entries WHERE id = ?",
                    (int(item["entry_id"]),),
                ).fetchone()
                mat_id = str(nb_row["material_id"] or "").strip() if nb_row is not None else ""
                if not mat_id or mat_id not in allowed_material_ids:
                    in_scope = False
                    break
            if in_scope:
                return batch_id
        return None


def _enrich_fsrs_profile(
    profile: dict[str, Any],
    db_path: Path,
    allowed: set[str] | frozenset[str] | None,
) -> dict[str, Any]:
    from deeptutor.services.practice.fsrs_optimizer_local import detect_hard_misuse_drift
    from deeptutor.services.practice.scheduler import get_easy_days_config

    enriched = dict(profile)
    try:
        enriched["easy_days"] = get_easy_days_config()
    except Exception:  # noqa: BLE001
        enriched["easy_days"] = None
    try:
        drift = detect_hard_misuse_drift(db_path, allowed_material_ids=allowed)
        if isinstance(drift, dict):
            drift = dict(drift)
            drift["latest_undoable_batch_id"] = _latest_undoable_remedy_batch_id(db_path, allowed)
        enriched["hard_misuse_drift"] = drift
    except Exception:  # noqa: BLE001
        enriched["hard_misuse_drift"] = None
    return enriched


@router.get("/fsrs-profile", response_model=PersonalizedFsrsProfileResponse)
async def get_fsrs_profile_endpoint():
    """Round 66 P1.1: Inspect local personalized FSRS optimizer state, Easy Days & Hard-misuse drift."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import get_personalized_fsrs_profile

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _load() -> dict[str, Any]:
        return _enrich_fsrs_profile(
            get_personalized_fsrs_profile(db_path, allowed_material_ids=allowed),
            db_path,
            allowed,
        )

    return await asyncio.to_thread(_load)


@router.post("/fsrs-profile/refit", response_model=PersonalizedFsrsProfileResponse)
async def refit_fsrs_profile_endpoint():
    """Round 66 P1.1: Run local FSRS weight fit (switches only if chronological holdout Log-Loss improves)."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import fit_personalized_fsrs_weights

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        return _enrich_fsrs_profile(
            fit_personalized_fsrs_weights(db_path, force=True, allowed_material_ids=allowed),
            db_path,
            allowed,
        )

    return await asyncio.to_thread(_run)


@router.post("/fsrs-profile/reset", response_model=PersonalizedFsrsProfileResponse)
async def reset_fsrs_profile_endpoint():
    """Round 66 P1.1 (Q12): 1-click restore to default FSRS parameters."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import reset_personalized_fsrs_weights

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        return _enrich_fsrs_profile(
            reset_personalized_fsrs_weights(db_path, allowed_material_ids=allowed),
            db_path,
            allowed,
        )

    return await asyncio.to_thread(_run)


@router.post(
    "/fsrs-profile/easy-days",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def update_fsrs_easy_days_endpoint(payload: EasyDaysUpdateRequest):
    """Save Easy Days weekday load factors and optionally preview/apply schedule smoothing."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.scheduler import (
        apply_easy_days_in_db,
        preview_easy_days_config,
        save_easy_days_config,
    )

    _validate_timezone(payload.timezone)
    tz = str(payload.timezone or "UTC").strip() or "UTC"
    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        cfg = (
            preview_easy_days_config(
                payload.weekday_weights,
                specific_dates=payload.specific_dates,
            )
            if payload.dry_run
            else save_easy_days_config(
                payload.weekday_weights,
                specific_dates=payload.specific_dates,
            )
        )
        out: dict[str, Any] = {
            "ok": True,
            "dry_run": bool(payload.dry_run),
            "easy_days": cfg,
        }
        if payload.apply_now:
            out["apply_result"] = apply_easy_days_in_db(
                db_path,
                easy_days_weights=cfg["weekday_weights"],
                easy_specific_dates=cfg["specific_dates"],
                timezone=tz,
                horizon_days=payload.horizon_days,
                dry_run=payload.dry_run,
                allowed_material_ids=allowed,
            )
        return out

    try:
        return await asyncio.to_thread(_run)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/fsrs-profile/schedule-break",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def schedule_fsrs_break_endpoint(payload: ScheduleBreakRequest):
    """Preview or apply Schedule Break front-loading / post-break smoothing without mutating stability."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.scheduler import schedule_break_in_db

    _validate_timezone(payload.timezone)
    tz = str(payload.timezone or "UTC").strip() or "UTC"
    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()
    try:
        res = await asyncio.to_thread(
            schedule_break_in_db,
            db_path,
            break_days=payload.break_days,
            spread_days=payload.spread_days,
            break_start_date=payload.break_start_date,
            direction=payload.direction,
            timezone=tz,
            dry_run=payload.dry_run,
            allowed_material_ids=allowed,
        )
        return {"ok": True, **res}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/fsrs-profile/disperse-siblings",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def disperse_fsrs_siblings_endpoint(payload: DisperseSiblingsRequest):
    """Preview or execute bounded sibling dispersion across review cards."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.scheduler import disperse_siblings_in_db

    _validate_timezone(payload.timezone)
    tz = str(payload.timezone or "UTC").strip() or "UTC"
    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()
    try:
        res = await asyncio.to_thread(
            disperse_siblings_in_db,
            db_path,
            group_strategy=payload.group_strategy,
            timezone=tz,
            dry_run=payload.dry_run,
            allowed_material_ids=allowed,
        )
        return {"ok": bool(res.get("ok", True)), **res}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/fsrs-profile/hard-remedy",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def remedy_fsrs_hard_misuse_endpoint(payload: HardMisuseRemedyRequest):
    """Preview or reversibly relabel historical Hard -> Again misuse reviews inside a date range."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import remedy_hard_misuse_range

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()
    try:
        res = await asyncio.to_thread(
            remedy_hard_misuse_range,
            db_path,
            start_ts=payload.start_ts,
            end_ts=payload.end_ts,
            note=payload.note,
            dry_run=payload.dry_run,
            allowed_material_ids=allowed,
        )
        return {"ok": bool(res.get("ok", True)), **res}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/fsrs-profile/hard-remedy/undo",
    response_model=FsrsOperationResponse,
    openapi_extra={"x-contract-surface": "browser"},
)
async def undo_fsrs_hard_misuse_endpoint(payload: HardMisuseUndoRequest):
    """Losslessly undo a previously applied Hard-misuse remedy snapshot."""
    from pathlib import Path

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.fsrs_optimizer_local import undo_hard_misuse_remedy

    db_path = Path(get_sqlite_session_store().db_path)
    allowed = assigned_reading_material_ids()

    def _run() -> dict[str, Any]:
        _enforce_remedy_batch_acl(db_path, payload.batch_id, allowed)
        res = undo_hard_misuse_remedy(
            db_path,
            batch_id=payload.batch_id,
            force=payload.force,
        )
        return {"ok": bool(res.get("ok", False)), "dry_run": False, **res}

    try:
        return await asyncio.to_thread(_run)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
