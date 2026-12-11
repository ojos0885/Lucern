"""M8-Review API routes: hierarchical subject tree, diagnosis, detour, attempt history & private scratchpad images."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import practice as practice_responses
from deeptutor.learning.models import ConfidenceTier
from deeptutor.services.practice.attempt_artifacts import resolve_artifact_image_path
from deeptutor.services.practice.review_workbench import (
    get_question_attempt_archive,
    get_subject_diagnosis,
    get_subject_diagnosis_multi,
    get_subjects_overview,
    get_subjects_overview_multi,
    launch_prereq_detour,
    launch_prereq_detour_multi,
    list_attempt_history,
    list_attempt_history_multi,
    load_pre_review_pitfall_card,
)
from deeptutor.services.practice.taxonomy import (
    PracticeScopeFilter,
    schedule_background_taxonomy_backfill,
    should_schedule_taxonomy_backfill,
)
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.workspace.context import current_workspace_id

from .shared import _entry, _validate_timezone

router = APIRouter()

_SCRATCHPAD_SANDBOX_CSP = "default-src 'none'; sandbox; style-src 'none'; script-src 'none'"


# ---- Overview Models -------------------------------------------------------


class ModuleOverviewNode(BaseModel):
    module_id: str
    name: str
    order: int = 0
    total_kcs: int = 0
    covered_kcs: int = 0
    total_cards: int = 0
    due_count: int = 0
    overdue_count: int = 0
    avg_mastery_pct: int | None = None
    covered_avg_mastery_pct: int | None = None
    avg_retrievability_pct: int | None = None


class SubjectOverviewNode(BaseModel):
    subject_id: str
    grade_band: Literal["junior_high", "high_school", "university", "custom"]
    track: Literal["stem", "course", "material", "category"]
    name: str
    activated: bool
    linked_path_id: str = ""
    content_workspace_id: str = ""
    total_kcs: int = 0
    covered_kcs: int = 0
    total_cards: int = 0
    due_count: int = 0
    overdue_count: int = 0
    unresolved_mistakes: int = 0
    leech_count: int = 0
    avg_mastery_pct: int | None = None
    covered_avg_mastery_pct: int | None = None
    avg_retrievability_pct: int | None = None
    modules: list[ModuleOverviewNode] = Field(default_factory=list)


class SubjectsOverviewResponse(BaseModel):
    timezone: str
    total_cards: int
    total_due: int
    total_overdue: int
    uncategorized_count: int
    backfill_pending: bool = False
    unavailable_workspaces: list[str] = Field(default_factory=list)
    stem_groups: dict[str, list[SubjectOverviewNode]]
    custom_subjects: list[SubjectOverviewNode]


# ---- Diagnosis & Prereq Detour Models --------------------------------------


class DiagnosisKcItem(BaseModel):
    kc_id: str
    name: str
    module_id: str
    bkt_p_known: float
    retrievability: float | None = None
    epistemic_tier: str = "unseen"
    confidence: float | None = None
    confidence_tier: ConfidenceTier | None = None
    card_count: int = 0
    due_count: int = 0
    unresolved_mistakes: int = 0
    verified_attempts: int = 0
    roi_score: float = 0.0
    fire_implicit_credited: bool = False
    fire_last_credited_at: float | None = None
    fire_consecutive_implicit: int = 0


class ModuleMasteryRow(BaseModel):
    module_id: str
    name: str
    order: int = 0
    total_kcs: int = 0
    covered_kcs: int = 0
    avg_mastery_pct: int | None = None
    covered_avg_mastery_pct: int | None = None
    due_count: int = 0
    unresolved_mistakes: int = 0
    evidence_counts: dict[str, int] = Field(default_factory=dict)
    kcs: list[DiagnosisKcItem] = Field(default_factory=list)


class MisconceptionSampleEntry(BaseModel):
    entry_id: int
    content_workspace_id: str = ""


class MisconceptionRankItem(BaseModel):
    code: str
    tag: str
    bridge: str = ""
    hit_count: int
    last_hit_at: float
    prerequisite_atlas_id: str = ""
    sample_entry_ids: list[int] = Field(default_factory=list)
    sample_entries: list[MisconceptionSampleEntry] = Field(default_factory=list)


class PrereqRootCauseChain(BaseModel):
    weak_kc_id: str
    weak_kc_name: str
    weak_module_id: str = ""
    prereq_kc_id: str
    prereq_kc_name: str
    prereq_subject_id: str
    prereq_subject_name: str
    hop_depth: Literal[1, 2]
    prereq_mastery_pct: int | None = None
    trigger_misconception_code: str = ""
    recommended_detour_path_id: str = ""


class OverconfidentKcItem(BaseModel):
    kc_id: str
    kc_name: str
    module_id: str = ""
    trap_count: int = 0
    cbm_samples: int = 0
    overconfident_rate: float = 0.0
    last_trap_at: float = 0.0
    sample_entry_id: int | None = None
    content_workspace_id: str = ""


class DiagnosisDailyTrendPoint(BaseModel):
    date: str
    attempts: int = 0
    graded: int = 0
    correct: int = 0
    accuracy_pct: float | None = None


class SubjectDiagnosisResponse(BaseModel):
    subject_id: str
    subject_name: str
    grade_band: str
    days: Literal[7, 30]
    kpis: dict[str, Any]
    daily_trend: list[DiagnosisDailyTrendPoint] = Field(default_factory=list)
    modules: list[ModuleMasteryRow] = Field(default_factory=list)
    top_misconceptions: list[MisconceptionRankItem] = Field(default_factory=list)
    prereq_root_causes: list[PrereqRootCauseChain] = Field(default_factory=list)
    overconfident_top5: list[OverconfidentKcItem] = Field(default_factory=list)
    unavailable_workspaces: list[str] = Field(default_factory=list)


class LaunchPrereqDetourRequest(BaseModel):
    prereq_kc_id: str = Field(min_length=1, max_length=128)
    prereq_subject_id: str = Field(default="", max_length=128)
    weak_kc_id: str = Field(default="", max_length=128)
    trigger_misconception_code: str = Field(default="", max_length=64)
    path_id: str = Field(default="", max_length=128)
    parent_kp_id: str = Field(default="", max_length=128)
    enforce_backward_only: bool | None = None


class LaunchPrereqDetourResponse(BaseModel):
    launched: bool
    status: str
    detour_id: str = ""
    path_id: str = ""
    href: str
    target_atlas_kc_id: str = ""
    target_name_zh: str = ""


# ---- Attempt History & Archive Models --------------------------------------


class PracticeHistoryAttemptItem(BaseModel):
    attempt_key: str
    entry_id: int | None = None
    request_id: str = ""
    session_run_id: str = ""
    occurred_at: float
    grade_band: str = ""
    subject_id: str = ""
    subject_name: str = ""
    module_id: str = ""
    module_name: str = ""
    kc_id: str = ""
    kc_label: str = ""
    question_preview: str = ""
    user_answer_preview: str = ""
    verdict_badge: str
    rating: str = ""
    is_correct: bool | None = None
    hint_level_used: int = 0
    answer_revealed: bool = False
    is_cram: bool = False
    has_open_appeal: bool = False
    misconception_code: str = ""
    misconception_tag: str = ""
    response_time_ms: int | None = None
    source: str = "practice"
    has_handwriting: bool = False
    has_step_audit: bool = False
    artifact_id: str = ""
    undone: bool = False
    content_workspace_id: str = ""
    content_workspace_name: str = ""


class PracticeHistorySessionRunHeader(BaseModel):
    session_run_id: str
    started_at: float
    ended_at: float
    attempt_count: int = 0
    correct_count: int = 0
    wrong_count: int = 0
    is_cram: bool = False
    total_time_ms: int = 0
    subject_ids: list[str] = Field(default_factory=list)
    mistake_entry_ids: list[int] = Field(default_factory=list)
    content_workspace_id: str = ""


class PracticeHistoryPageResponse(BaseModel):
    group_by: Literal["timeline", "session_run"] = "timeline"
    items: list[PracticeHistoryAttemptItem] = Field(default_factory=list)
    session_runs: list[PracticeHistorySessionRunHeader] = Field(default_factory=list)
    next_cursor: str | None = None
    has_more: bool = False
    unavailable_workspaces: list[str] = Field(default_factory=list)


class QuestionAttemptArchiveResponse(BaseModel):
    entry: dict[str, Any]
    review_state: dict[str, Any] | None = None
    attempts: list[dict[str, Any]] = Field(default_factory=list)
    transfer_challenges: list[dict[str, Any]] = Field(default_factory=list)


# ---- Endpoints -------------------------------------------------------------


@router.get(
    "/subjects/overview",
    response_model=SubjectsOverviewResponse,
    operation_id="get_practice_subjects_overview",
)
async def get_subjects_overview_endpoint(
    timezone: str = Query(default="UTC", max_length=64),
    all_workspaces: bool = Query(default=False),
):
    _validate_timezone(timezone)
    if all_workspaces:
        return await get_subjects_overview_multi(timezone=timezone)
    db_path = Path(get_sqlite_session_store().db_path)
    if db_path.exists() and should_schedule_taxonomy_backfill(db_path):
        await schedule_background_taxonomy_backfill(db_path)
    return await asyncio.to_thread(
        get_subjects_overview, db_path, timezone=timezone, run_backfill=False
    )


@router.get(
    "/subjects/{subject_id}/diagnosis",
    response_model=SubjectDiagnosisResponse,
    operation_id="get_practice_subject_diagnosis",
)
async def get_subject_diagnosis_endpoint(
    subject_id: str,
    module_id: str = Query(default="", max_length=128),
    days: int = Query(default=30),
    language: str = Query(default="zh", max_length=16),
    timezone: str = Query(default="UTC", max_length=64),
    all_workspaces: bool = Query(default=False),
):
    if days not in {7, 30}:
        raise HTTPException(422, "days must be 7 or 30")
    _validate_timezone(timezone)
    if all_workspaces:
        return await get_subject_diagnosis_multi(
            subject_id=subject_id,
            module_id=module_id,
            days=days,
            language=language,
            timezone=timezone,
        )
    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        get_subject_diagnosis,
        db_path,
        subject_id=subject_id,
        module_id=module_id,
        days=days,
        language=language,
        timezone=timezone,
        content_workspace_id=current_workspace_id(),
    )


@router.post(
    "/subjects/{subject_id}/launch-prereq-detour",
    response_model=LaunchPrereqDetourResponse,
    operation_id="launch_practice_subject_prereq_detour",
)
async def launch_prereq_detour_endpoint(
    subject_id: str,
    payload: LaunchPrereqDetourRequest,
    all_workspaces: bool = Query(default=False),
):
    try:
        if all_workspaces:
            return await launch_prereq_detour_multi(
                subject_id=subject_id,
                prereq_kc_id=payload.prereq_kc_id,
                prereq_subject_id=payload.prereq_subject_id,
                weak_kc_id=payload.weak_kc_id,
                trigger_misconception_code=payload.trigger_misconception_code,
                path_id=payload.path_id,
                parent_kp_id=payload.parent_kp_id,
                enforce_backward_only=payload.enforce_backward_only,
            )
        return await asyncio.to_thread(
            launch_prereq_detour,
            subject_id=subject_id,
            prereq_kc_id=payload.prereq_kc_id,
            prereq_subject_id=payload.prereq_subject_id,
            weak_kc_id=payload.weak_kc_id,
            trigger_misconception_code=payload.trigger_misconception_code,
            path_id=payload.path_id,
            parent_kp_id=payload.parent_kp_id,
            enforce_backward_only=payload.enforce_backward_only,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get(
    "/history",
    response_model=PracticeHistoryPageResponse,
    operation_id="get_practice_attempt_history",
)
async def get_practice_history_endpoint(
    grade_band: str = Query(default="", max_length=32),
    subject_id: str = Query(default="", max_length=128),
    module_id: str = Query(default="", max_length=128),
    kc_id: str = Query(default="", max_length=128),
    course_id: str = Query(default="", max_length=128),
    material_id: str = Query(default="", max_length=256),
    verdict: str = Query(default="all", max_length=32),
    source: str = Query(default="all", max_length=32),
    date_from: float | None = Query(default=None),
    date_to: float | None = Query(default=None),
    has_handwriting: bool | None = Query(default=None),
    search: str = Query(default="", max_length=200),
    session_run_id: str = Query(default="", max_length=80),
    include_undone: bool = Query(default=False),
    group_by: str = Query(default="timeline", pattern="^(timeline|session_run)$"),
    cursor: str | None = Query(default=None, max_length=512),
    limit: int = Query(default=30, ge=1, le=100),
    all_workspaces: bool = Query(default=False),
    language: str = Query(default="zh", max_length=16),
):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    allowed = assigned_reading_material_ids()
    if material_id.strip() and allowed is not None and material_id.strip() not in allowed:
        raise HTTPException(
            403, "This reading material is not assigned to this learning account."
        )
    scope = PracticeScopeFilter(
        grade_band=grade_band,
        subject_id=subject_id,
        module_id=module_id,
        kc_id=kc_id,
        course_id=course_id,
        material_id=material_id,
    )
    if all_workspaces and not course_id:
        return await list_attempt_history_multi(
            scope=scope,
            verdict=verdict,
            source=source,
            date_from=date_from,
            date_to=date_to,
            has_handwriting=has_handwriting,
            search=search,
            session_run_id=session_run_id,
            include_undone=include_undone,
            group_by=group_by,
            cursor=cursor,
            limit=limit,
            language=language,
        )
    db_path = Path(get_sqlite_session_store().db_path)
    return await asyncio.to_thread(
        list_attempt_history,
        db_path,
        scope=scope,
        verdict=verdict,
        source=source,
        date_from=date_from,
        date_to=date_to,
        has_handwriting=has_handwriting,
        search=search,
        session_run_id=session_run_id,
        include_undone=include_undone,
        group_by=group_by,
        cursor=cursor,
        limit=limit,
        language=language,
        allowed_material_ids=allowed,
    )


@router.get(
    "/questions/{entry_id}/attempts",
    response_model=QuestionAttemptArchiveResponse,
    operation_id="get_practice_question_attempts",
)
async def get_question_attempts_endpoint(
    entry_id: int,
    language: str = Query(default="zh", max_length=16),
):
    await _entry(entry_id)
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            get_question_attempt_archive,
            db_path,
            entry_id=entry_id,
            language=language,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get(
    "/artifacts/{artifact_id}/image/{image_id}",
    operation_id="get_practice_artifact_image",
)
async def get_artifact_image_endpoint(artifact_id: str, image_id: str):
    """Serve private handwritten scratchpad images after strict full-ACL `_entry(entry_id)` verification."""
    db_path = Path(get_sqlite_session_store().db_path)
    try:
        entry_id, disk_path, mime_type = await asyncio.to_thread(
            resolve_artifact_image_path,
            db_path,
            artifact_id=artifact_id,
            image_id=image_id,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc

    await _entry(entry_id)
    if not disk_path.is_file():
        raise HTTPException(404, "Scratchpad image not found")

    return FileResponse(
        path=str(disk_path),
        media_type=mime_type,
        headers={
            "Content-Security-Policy": _SCRATCHPAD_SANDBOX_CSP,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=3600",
        },
    )


def _default_staged_cards_payload() -> dict[str, Any]:
    return {
        "items": [],
        "auto_enqueued_items": [],
        "auto_enqueued_count": 0,
        "pending_count": 0,
        "accepted_count": 0,
        "discarded_count": 0,
        "acceptance_rate_pct": None,
    }


def _default_today_queue_payload() -> dict[str, Any]:
    return {
        "total_due": 0,
        "daily_budget": 20,
        "estimated_minutes": 0,
        "breakdown": {"practice": 0, "mastery": 0, "sprint": 0},
        "items": [],
        "kc_mastery_summary": [],
        "new_available": 0,
        "unseen_bank_total": 0,
    }


def _default_reminder_prefs_payload(timezone: str) -> dict[str, Any]:
    return {
        "enabled": False,
        "reminder_time": "20:00",
        "asked_once": False,
        "timezone": timezone or "Asia/Shanghai",
        "calendar_event_id": "",
        "updated_at": 0.0,
    }


@router.get(
    "/workbench-bootstrap",
    response_model=practice_responses.ReviewWorkbenchBootstrapResponse,
    operation_id="get_practice_workbench_bootstrap",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_workbench_bootstrap_endpoint(
    timezone: str = Query(default="UTC", max_length=64),
    all_workspaces: bool = Query(default=False),
    workspace_id: str = Query(default="", max_length=128),
    grade_band: str = Query(default="", max_length=32),
    subject_id: str = Query(default="", max_length=128),
    module_id: str = Query(default="", max_length=128),
    kc_id: str = Query(default="", max_length=128),
    misconception_code: str = Query(default="", max_length=64),
    course_id: str = Query(default="", max_length=128),
    staged_limit: int = Query(default=12, ge=1, le=200),
    staged_status: str = Query(default="pending", max_length=20),
    include_today: bool = Query(default=True),
):
    """F2 1-RTT bootstrap aggregating subjects_overview, practice_summary, staged_cards, today_queue & reminder_prefs."""
    import logging

    from contextlib import nullcontext

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.closed_loop_engine import list_staged_cards
    from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables
    from deeptutor.services.practice.learner_model import get_unified_today_queue
    from deeptutor.services.practice.reminders import get_reminder_prefs
    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.workspace.context import workspace_context
    from deeptutor.services.workspace.models import WorkspaceError

    from .core_routes import summary as core_summary

    _logger = logging.getLogger(__name__)

    _validate_timezone(timezone)
    clean_ws = workspace_id.strip()
    effective_all_workspaces = bool(all_workspaces) or clean_ws == "*"

    scope_filter = PracticeScopeFilter(
        grade_band=grade_band,
        subject_id=subject_id,
        module_id=module_id,
        kc_id=kc_id,
        misconception_code=misconception_code,
    )
    eff_scope = None if scope_filter.is_empty() else scope_filter

    ctx_cm = (
        workspace_context(clean_ws)
        if (not effective_all_workspaces and clean_ws and clean_ws != current_workspace_id())
        else nullcontext()
    )

    try:
        with ctx_cm:
            store = get_sqlite_session_store()
            db_path = Path(store.db_path)
            allowed_ids = assigned_reading_material_ids()
            degraded_widgets: list[str] = []

            async def _load_overview() -> dict[str, Any]:
                if effective_all_workspaces:
                    return await get_subjects_overview_multi(timezone=timezone)
                if db_path.exists() and should_schedule_taxonomy_backfill(db_path):
                    await schedule_background_taxonomy_backfill(db_path)
                return await asyncio.to_thread(
                    get_subjects_overview,
                    db_path,
                    timezone=timezone,
                    run_backfill=False,
                )

            async def _load_summary() -> dict[str, Any]:
                return await core_summary(
                    timezone=timezone,
                    course_id=course_id,
                    all_workspaces=effective_all_workspaces and not course_id,
                    grade_band=grade_band,
                    subject_id=subject_id,
                    module_id=module_id,
                    kc_id=kc_id,
                    misconception_code=misconception_code,
                )

            async def _load_staged() -> dict[str, Any]:
                try:
                    return await asyncio.to_thread(
                        list_staged_cards,
                        db_path,
                        status=staged_status,
                        limit=min(100, int(staged_limit)),
                        allowed_material_ids=allowed_ids,
                    )
                except (HTTPException, PermissionError):
                    raise
                except Exception:  # noqa: BLE001
                    _logger.warning("workbench-bootstrap staged_cards degraded", exc_info=True)
                    degraded_widgets.append("staged_cards")
                    return _default_staged_cards_payload()

            async def _load_today_queue() -> dict[str, Any]:
                try:
                    return await asyncio.to_thread(
                        get_unified_today_queue,
                        db_path,
                        timezone=timezone,
                        allowed_material_ids=allowed_ids,
                        scope_filter=eff_scope,
                    )
                except (HTTPException, PermissionError):
                    raise
                except Exception:  # noqa: BLE001
                    _logger.warning("workbench-bootstrap today_queue degraded", exc_info=True)
                    degraded_widgets.append("today_queue")
                    return _default_today_queue_payload()

            async def _load_reminder_prefs() -> dict[str, Any]:
                try:
                    return await asyncio.to_thread(get_reminder_prefs, db_path)
                except (HTTPException, PermissionError):
                    raise
                except Exception:  # noqa: BLE001
                    _logger.warning("workbench-bootstrap reminder_prefs degraded", exc_info=True)
                    degraded_widgets.append("reminder_prefs")
                    return _default_reminder_prefs_payload(timezone)

            async def _load_pre_review_pitfall() -> dict[str, Any] | None:
                try:
                    return await asyncio.to_thread(
                        load_pre_review_pitfall_card,
                        db_path,
                        workspace_id=clean_ws or None,
                        all_workspaces=effective_all_workspaces,
                        allowed_material_ids=allowed_ids,
                    )
                except (HTTPException, PermissionError):
                    raise
                except Exception:  # noqa: BLE001
                    _logger.warning("workbench-bootstrap pre_review_pitfall degraded", exc_info=True)
                    degraded_widgets.append("pre_review_pitfall")
                    return None

            if include_today:
                def _ensure_bootstrap_tables() -> None:
                    if not db_path.exists():
                        return
                    with open_sqlite(db_path, timeout=6) as conn:
                        ensure_closed_loop_tables(conn)

                await asyncio.to_thread(_ensure_bootstrap_tables)
                (
                    subjects_overview,
                    practice_summary,
                    staged_cards,
                    today_queue,
                    reminder_prefs,
                    pre_review_pitfall,
                ) = await asyncio.gather(
                    _load_overview(),
                    _load_summary(),
                    _load_staged(),
                    _load_today_queue(),
                    _load_reminder_prefs(),
                    _load_pre_review_pitfall(),
                )
            else:
                subjects_overview, practice_summary = await asyncio.gather(
                    _load_overview(),
                    _load_summary(),
                )
                staged_cards = None
                today_queue = None
                reminder_prefs = None
                pre_review_pitfall = None

            return {
                "subjects_overview": subjects_overview,
                "practice_summary": practice_summary,
                "staged_cards": staged_cards,
                "today_queue": today_queue,
                "reminder_prefs": reminder_prefs,
                "pre_review_pitfall": pre_review_pitfall,
                "degraded_widgets": degraded_widgets,
            }
    except WorkspaceError as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
