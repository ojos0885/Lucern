"""Practice core workflow routes: summary, today, queue, analytics, hints, check, review & undo."""

from __future__ import annotations

import asyncio
import csv
import io
import sqlite3
import time
from typing import Any, Literal
import zipfile

from defusedxml.ElementTree import ParseError
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import practice as practice_responses
from deeptutor.services.practice.answers import check_answer, check_answer_detailed
from deeptutor.services.practice.hints import (
    PROMPT_VERSION,
    HintGenerationError,
    generate_hint,
)
from deeptutor.services.practice.importing import MAX_APKG_BYTES, MAX_BYTES, preview
from deeptutor.services.practice.scheduler import (
    ConfidenceLevel,
    Rating,
    day_bounds,
    enrich_state_with_fsrs,
    load_study_target,
    save_study_target,
)
from deeptutor.services.practice.storage import PracticeStore, ReviewConflict
from deeptutor.services.session import get_sqlite_session_store

from ..question_notebook import NotebookEntryItem, _course_session_ids
from .shared import (
    AnswerRequest,
    AppealItem,
    AppealRequest,
    DeferRequest,
    DraftItem,
    DraftReadResponse,
    DraftSaveRequest,
    ExperimentUpdatePayload,
    FluencyOverrideRequest,
    PauseRequest,
    PracticeAnalytics,
    PracticeCalibration,
    PracticeQuestion,
    PracticeSummary,
    ReferenceRequest,
    ReviewRequest,
    StagedCardBatchDecisionPayload,
    StagedCardDecisionPayload,
    TodayGroup,
    TodaySummary,
    UndoRequest,
    _course_study_due,
    _entry,
    _mastery_due,
    _practice_scope,
    _validate_timezone,
)

router = APIRouter()

@router.get("/summary", response_model=PracticeSummary)
async def summary(
    timezone: str = "UTC",
    course_id: str = "",
    all_workspaces: bool = False,
    grade_band: str = Query(default="", max_length=32),
    subject_id: str = Query(default="", max_length=128),
    module_id: str = Query(default="", max_length=128),
    kc_id: str = Query(default="", max_length=128),
    misconception_code: str = Query(default="", max_length=64),
):
    from deeptutor.services.practice.taxonomy import PracticeScopeFilter

    scope_filter = PracticeScopeFilter(
        grade_band=grade_band,
        subject_id=subject_id,
        module_id=module_id,
        kc_id=kc_id,
        misconception_code=misconception_code,
    )
    eff_scope = None if scope_filter.is_empty() else scope_filter
    if all_workspaces and not course_id:
        from deeptutor.services.workspace.navigation import read_workspace_indexes

        _, end = _validate_timezone(timezone)

        async def read():
            return [
                await summary(
                    timezone,
                    course_id,
                    False,
                    grade_band,
                    subject_id,
                    module_id,
                    kc_id,
                    misconception_code,
                )
            ]

        rows, unavailable = await read_workspace_indexes(read)
        total_due_all = sum(row["due"] for row in rows)
        r_weight_all = sum(
            row["due"] + int(row.get("vacation_suppressed_due_count") or 0) for row in rows
        )
        if r_weight_all > 0:
            avg_r_all = round(
                sum(
                    float(row.get("avg_retrievability", 1.0))
                    * (row["due"] + int(row.get("vacation_suppressed_due_count") or 0))
                    for row in rows
                )
                / r_weight_all,
                3,
            )
            proj_r_all = round(
                sum(
                    float(row.get("projected_retrievability", 1.0))
                    * (row["due"] + int(row.get("vacation_suppressed_due_count") or 0))
                    for row in rows
                )
                / r_weight_all,
                3,
            )
        else:
            avg_r_all = 1.0
            proj_r_all = 1.0
        target_meta = await asyncio.to_thread(
            load_study_target,
            timezone,
            subject_id=subject_id or None,
        )
        active_exam_mids = set(target_meta.get("active_exam_material_ids") or [])
        overview_only_no_debt = bool(target_meta.get("overview_only_no_debt", False)) and not bool(
            active_exam_mids
        )
        budget = int(target_meta["daily_budget"])
        new_per_day = int(target_meta.get("new_cards_per_day", 15))
        extra_new = int(target_meta.get("extra_new_today", 0))
        days_to_exam = target_meta["days_to_exam"]
        unseen_all = sum(int(row.get("unseen_bank_total", 0)) for row in rows)
        new_done_all = sum(int(row.get("new_completed_today", 0)) for row in rows)
        vac_active = bool(target_meta.get("vacation_active", False))
        vac_daily_cap = int(target_meta.get("vacation_daily_cap") or 0)
        vac_suppressed_rows = sum(int(row.get("vacation_suppressed_due_count") or 0) for row in rows)
        if overview_only_no_debt:
            new_avail_all = 0
            throttled_all = False
            suppressed_all = sum(int(row.get("suppressed_due_count", 0)) for row in rows) or total_due_all
            reported_due_all = 0
            reported_overdue_all = 0
            vac_suppressed_all = 0
        elif vac_active:
            suppressed_all = sum(int(row.get("suppressed_due_count", 0)) for row in rows)
            raw_total_due = total_due_all + vac_suppressed_rows
            if vac_daily_cap == 0:
                reported_due_all = 0
                reported_overdue_all = 0
                new_avail_all = 0
                throttled_all = False
                vac_suppressed_all = raw_total_due
            else:
                reported_due_all = min(raw_total_due, vac_daily_cap)
                reported_overdue_all = min(sum(row["overdue"] for row in rows), reported_due_all)
                new_avail_all = 0
                throttled_all = False
                vac_suppressed_all = max(0, raw_total_due - reported_due_all)
        else:
            auto_new_cap = max(0, min(new_per_day, budget - total_due_all))
            new_avail_all = min(unseen_all, max(0, auto_new_cap + extra_new - new_done_all))
            throttled_all = bool(
                unseen_all > 0
                and new_per_day > new_done_all
                and total_due_all >= budget
                and extra_new == 0
            )
            suppressed_all = sum(int(row.get("suppressed_due_count", 0)) for row in rows)
            reported_due_all = total_due_all
            reported_overdue_all = sum(row["overdue"] for row in rows)
            vac_suppressed_all = 0
        if days_to_exam is not None and days_to_exam >= 1 and reported_due_all > 0:
            cov_pct = round(min(100.0, ((days_to_exam * budget) / reported_due_all) * 100.0), 1)
        else:
            cov_pct = 100.0
        return {
            "total": sum(row["total"] for row in rows),
            "mistakes": sum(row["mistakes"] for row in rows),
            "due": reported_due_all,
            "overdue": reported_overdue_all,
            "reviewed_today": sum(row["reviewed_today"] for row in rows),
            "suppressed_due_count": suppressed_all,
            "unseen_bank_total": unseen_all,
            "new_cards_per_day": new_per_day,
            "new_completed_today": new_done_all,
            "extra_new_today": extra_new,
            "new_available": new_avail_all,
            "new_throttled_by_reviews": throttled_all,
            "next_due_at": min(
                (row["next_due_at"] for row in rows if row["next_due_at"]), default=None
            ),
            "day_end": end,
            "timezone": timezone,
            "avg_retrievability": avg_r_all,
            "projected_retrievability": proj_r_all,
            "exam_date": target_meta["exam_date"],
            "exam_source": target_meta["exam_source"],
            "days_to_exam": days_to_exam,
            "daily_budget": budget,
            "desired_retention": target_meta["desired_retention"],
            "pre_exam_coverage_pct": cov_pct,
            "overview_only_no_debt": overview_only_no_debt,
            "active_goal_tier": target_meta.get("active_goal_tier"),
            "safe_dr_clamped": bool(target_meta.get("safe_dr_clamped", False)),
            "vacation_active": vac_active,
            "vacation_start_date": target_meta.get("vacation_start_date"),
            "vacation_until": target_meta.get("vacation_until"),
            "vacation_days": target_meta.get("vacation_days"),
            "vacation_daily_cap": vac_daily_cap,
            "vacation_note": str(target_meta.get("vacation_note") or ""),
            "vacation_suppressed_due_count": vac_suppressed_all,
            "needs_post_vacation_ramp": bool(target_meta.get("needs_post_vacation_ramp", False)),
            "fire_saved_reviews_7d": sum(int(row.get("fire_saved_reviews_7d") or 0) for row in rows),
            "unavailable_workspaces": unavailable,
        }

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    store = get_sqlite_session_store()
    sessions = await _course_session_ids(store, course_id)
    allowed_ids = assigned_reading_material_ids()
    try:
        ov = await asyncio.to_thread(
            PracticeStore(store.db_path).overview,
            timezone,
            sessions,
            allowed_material_ids=allowed_ids,
            scope_filter=eff_scope,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    target_meta = await asyncio.to_thread(
        load_study_target,
        timezone,
        subject_id=subject_id or None,
    )
    vac_active = bool(target_meta.get("vacation_active", False))
    vac_daily_cap = int(target_meta.get("vacation_daily_cap") or 0)
    vac_suppressed = 0
    if vac_active and not bool(ov.get("overview_only_no_debt", False)):
        raw_due = int(ov.get("due") or 0)
        raw_overdue = int(ov.get("overdue") or 0)
        if vac_daily_cap == 0:
            vac_suppressed = raw_due
            ov["due"] = 0
            ov["overdue"] = 0
            ov["new_available"] = 0
            ov["new_throttled_by_reviews"] = False
        else:
            capped_due = min(raw_due, vac_daily_cap)
            vac_suppressed = max(0, raw_due - capped_due)
            ov["due"] = capped_due
            ov["overdue"] = min(raw_overdue, capped_due)
            ov["new_available"] = 0
            ov["new_throttled_by_reviews"] = False
    ov["safe_dr_clamped"] = bool(target_meta.get("safe_dr_clamped", False))
    ov["vacation_active"] = vac_active
    ov["vacation_start_date"] = target_meta.get("vacation_start_date")
    ov["vacation_until"] = target_meta.get("vacation_until")
    ov["vacation_days"] = target_meta.get("vacation_days")
    ov["vacation_daily_cap"] = vac_daily_cap
    ov["vacation_note"] = str(target_meta.get("vacation_note") or "")
    ov["vacation_suppressed_due_count"] = vac_suppressed
    ov["needs_post_vacation_ramp"] = bool(target_meta.get("needs_post_vacation_ramp", False))
    try:
        from deeptutor.learning.pacing import _count_fire_saved_reviews_7d

        ov["fire_saved_reviews_7d"] = await asyncio.to_thread(
            _count_fire_saved_reviews_7d,
            store.db_path,
        )
    except Exception:
        ov["fire_saved_reviews_7d"] = 0
    if subject_id:
        ov["desired_retention"] = target_meta["desired_retention"]
        ov["exam_date"] = target_meta["exam_date"]
        ov["exam_source"] = target_meta["exam_source"]
        ov["days_to_exam"] = target_meta["days_to_exam"]
    return ov


MINUTES_PER_QUESTION = 2.5
"""Rough marking cost; the card labels it as an estimate in the UI."""

_PAUSE_FILE = "practice_paused.json"


def _pause_path():
    from deeptutor.services.path_service import get_path_service

    return get_path_service().get_settings_dir() / _PAUSE_FILE


def _read_pauses() -> dict[str, str]:
    import json

    path = _pause_path()
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except Exception:
        return {}


def _write_pause(group: str, day: str) -> None:
    import json

    path = _pause_path()
    data = _read_pauses()
    data[group] = day
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _mistake_reason(overdue: int, due: int) -> str:
    if not due:
        return "今天没有到期错题"
    if overdue:
        return f"{overdue} 道已逾期（上次答错后间隔 1 天），建议今天补"
    return "今天到期（上次答错后间隔 1 天）"


@router.get("/today", response_model=TodaySummary)
async def today(timezone: str = "UTC", course_id: str = ""):
    """What is due today, split by group, with a reason and a rough estimate.

    A thin, read-only projection over the practice summary: the queue itself
    (``/queue``, ``/check``, ``/review``) is untouched.
    """
    summary_row = await summary(timezone, course_id)
    day = time.strftime("%Y-%m-%d", time.localtime(time.time()))
    if bool(summary_row.get("overview_only_no_debt", False)):
        return TodaySummary(
            date=day,
            timezone=summary_row["timezone"],
            groups=[],
            next_due_at=summary_row["next_due_at"],
            total_due=0,
            estimate_minutes=0,
            minutes_per_question=MINUTES_PER_QUESTION,
            overview_only_no_debt=True,
            suppressed_due_count=int(summary_row.get("suppressed_due_count") or 0),
        )
    store = get_sqlite_session_store()
    pauses = _read_pauses()
    groups: list[TodayGroup] = []
    if summary_row["due"]:
        paused = pauses.get("mistakes") == day
        groups.append(
            TodayGroup(
                key="mistakes",
                due=0 if paused else summary_row["due"],
                overdue=0 if paused else summary_row["overdue"],
                reason="已暂停到明天" if paused else _mistake_reason(summary_row["overdue"], summary_row["due"]),
                estimate_minutes=0 if paused else int(summary_row["due"] * MINUTES_PER_QUESTION),
                paused=paused,
            )
        )
    now = time.time()
    mastery_due, mastery_overdue, mastery_next = _mastery_due(now)
    groups.append(
        TodayGroup(
            key="mastery",
            due=mastery_due,
            overdue=mastery_overdue,
            reason=(
                f"{mastery_due} 个知识点到期（按上次复习后的间隔排的）"
                if mastery_due
                else "今天没有到期的知识点"
            ),
            estimate_minutes=int(mastery_due * MINUTES_PER_QUESTION),
            paused=False,
        )
    )
    cs_due, cs_overdue, cs_est_min, cs_next = await asyncio.to_thread(
        _course_study_due, now, course_id
    )
    cs_paused = pauses.get("course_study") == day
    if cs_due > 0 or cs_paused:
        if cs_paused:
            cs_reason = "已暂停到明天"
        elif cs_overdue:
            cs_reason = f"{cs_overdue} 道课程真题已逾期，建议今天优先复练"
        else:
            cs_reason = f"{cs_due} 道课程真题今天到期（按课程复练计划排期）"
        groups.append(
            TodayGroup(
                key="course_study",
                due=0 if cs_paused else cs_due,
                overdue=0 if cs_paused else cs_overdue,
                reason=cs_reason,
                estimate_minutes=0 if cs_paused else cs_est_min,
                paused=cs_paused,
            )
        )
    total_due = sum(group.due for group in groups)
    non_cs_due = sum(group.due for group in groups if group.key != "course_study")
    cs_minutes = sum(group.estimate_minutes for group in groups if group.key == "course_study")
    next_due = summary_row["next_due_at"]
    if cs_next is not None and (next_due is None or cs_next < next_due):
        next_due = cs_next
    return TodaySummary(
        date=day,
        timezone=summary_row["timezone"],
        groups=groups,
        next_due_at=next_due,
        total_due=total_due,
        estimate_minutes=int(non_cs_due * MINUTES_PER_QUESTION) + cs_minutes,
        minutes_per_question=MINUTES_PER_QUESTION,
    )


@router.post(
    "/defer", response_model=practice_responses.DeferResponse, response_model_exclude_unset=True
)
async def defer(request: DeferRequest):
    """暂缓到明天：shift the due rows of a group forward without touching others."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    if request.group == "course_study":
        day = time.strftime("%Y-%m-%d", time.localtime(time.time()))
        _write_pause("course_study", day)
        return {"moved": 0, "days": request.days, "group": request.group}

    store = get_sqlite_session_store()
    moved = await asyncio.to_thread(
        PracticeStore(store.db_path).defer_due,
        request.days,
        allowed_material_ids=assigned_reading_material_ids(),
    )
    return {"moved": moved, "days": request.days, "group": request.group}


@router.post(
    "/pause", response_model=practice_responses.PauseResponse, response_model_exclude_unset=True
)
async def pause(request: PauseRequest):
    """暂停今天：same schedule shift, plus a marker so the card can say so."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    day = time.strftime("%Y-%m-%d", time.localtime(time.time()))
    if request.group == "course_study":
        _write_pause(request.group, day)
        return {"paused": request.group, "day": day, "moved": 0}

    store = get_sqlite_session_store()
    moved = await asyncio.to_thread(
        PracticeStore(store.db_path).defer_due,
        1,
        allowed_material_ids=assigned_reading_material_ids(),
    )
    _write_pause(request.group, day)
    return {"paused": request.group, "day": day, "moved": moved}


@router.get("/queue", response_model=list[PracticeQuestion])
async def queue(
    timezone: str = "UTC",
    course_id: str = "",
    category_id: int | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    all_workspaces: bool = False,
    allow_manual_review_override: bool = Query(default=False),
    grade_band: str = Query(default="", max_length=32),
    subject_id: str = Query(default="", max_length=128),
    module_id: str = Query(default="", max_length=128),
    kc_id: str = Query(default="", max_length=128),
    misconception_code: str = Query(default="", max_length=64),
):
    from deeptutor.services.practice.taxonomy import PracticeScopeFilter

    limit = int(limit.default if not isinstance(limit, int) and hasattr(limit, "default") else limit)
    allow_manual_review_override = bool(
        allow_manual_review_override.default
        if not isinstance(allow_manual_review_override, bool)
        and hasattr(allow_manual_review_override, "default")
        else allow_manual_review_override
    )
    scope_filter = PracticeScopeFilter(
        grade_band=grade_band,
        subject_id=subject_id,
        module_id=module_id,
        kc_id=kc_id,
        misconception_code=misconception_code,
    )
    eff_scope = None if scope_filter.is_empty() else scope_filter
    if all_workspaces and not course_id:
        from deeptutor.services.workspace.navigation import read_workspace_indexes

        _validate_timezone(timezone)

        async def read():
            return await queue(
                timezone,
                course_id,
                category_id,
                limit,
                False,
                allow_manual_review_override,
                grade_band,
                subject_id,
                module_id,
                kc_id,
                misconception_code,
            )

        rows, _ = await read_workspace_indexes(read)
        rows.sort(
            key=lambda row: (
                row["state"].get("due_at") or row["entry"].get("created_at", 0),
                row["content_workspace_id"],
                row["entry"]["id"],
            )
        )
        return rows[:limit]

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    store = get_sqlite_session_store()
    practice = PracticeStore(store.db_path)
    allowed_ids = assigned_reading_material_ids()
    sessions = await _course_session_ids(store, course_id)
    try:
        ids = await asyncio.to_thread(
            practice.queue,
            timezone,
            sessions,
            category_id,
            limit,
            None,
            allow_manual_review_override=allow_manual_review_override,
            allowed_material_ids=allowed_ids,
            scope_filter=eff_scope,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    from deeptutor.services.practice.modality import classify_entry_modality
    from deeptutor.services.workspace.context import current_workspace_id

    questions = []
    if not ids:
        return questions
    entries_by_id, states_by_id = await asyncio.gather(
        store.get_notebook_entries_batch(ids),
        asyncio.to_thread(practice.states_batch, ids),
    )
    now = time.time()
    from deeptutor.services.practice.fsrs_optimizer_local import get_active_fsrs_weights

    weights = await asyncio.to_thread(get_active_fsrs_weights, practice.db_path)
    prev_topic = ""
    ws_id = current_workspace_id()
    from ..question_notebook import _entry_material_id

    for entry_id in ids:
        entry = entries_by_id.get(entry_id)
        if not entry:
            continue
        entry_mid = _entry_material_id(entry)
        if allowed_ids is not None and entry_mid and entry_mid not in allowed_ids:
            continue
        raw_state = states_by_id.get(entry_id) or practice.state(entry_id)
        cur_topic = (
            str(entry.get("knowledge_point_id") or "").strip()
            or str(entry.get("section_title") or "").strip()
        ).casefold()
        interleaved = bool(prev_topic and cur_topic and cur_topic != prev_topic)
        questions.append(
            {
                "entry": entry,
                "state": enrich_state_with_fsrs(raw_state, now, interleaved=interleaved, weights=weights),
                "assessment_modality": classify_entry_modality(entry).modality,
                "content_workspace_id": ws_id,
            }
        )
        if cur_topic:
            prev_topic = cur_topic
    return questions


@router.get("/analytics", response_model=PracticeAnalytics)
async def practice_analytics(
    timezone: str = "UTC",
    days: int = 30,
    course_id: str = "",
    all_workspaces: bool = False,
    grade_band: str = Query(default="", max_length=32),
    subject_id: str = Query(default="", max_length=128),
    module_id: str = Query(default="", max_length=128),
    kc_id: str = Query(default="", max_length=128),
    misconception_code: str = Query(default="", max_length=64),
):
    from deeptutor.services.practice.taxonomy import PracticeScopeFilter

    scope_filter = PracticeScopeFilter(
        grade_band=grade_band,
        subject_id=subject_id,
        module_id=module_id,
        kc_id=kc_id,
        misconception_code=misconception_code,
    )
    eff_scope = None if scope_filter.is_empty() else scope_filter
    _validate_timezone(timezone)
    if days not in {7, 30, 90}:
        raise HTTPException(422, "Days must be 7, 30, or 90")
    if all_workspaces and not course_id:
        from deeptutor.services.workspace.navigation import read_workspace_indexes

        async def read():
            return [
                await practice_analytics(
                    timezone,
                    days,
                    course_id,
                    False,
                    grade_band,
                    subject_id,
                    module_id,
                    kc_id,
                    misconception_code,
                )
            ]

        rows, _ = await read_workspace_indexes(read)
        if not rows:
            return await practice_analytics(timezone, days, course_id)
        result = dict(rows[0])
        buckets = (
            ("daily", "date", ("questions", "mistakes", "reviews", "graded", "correct", "revealed")),
            ("sources", "source", ("questions", "mistakes", "reviews")),
        )
        for bucket, identity, metrics in buckets:
            combined = {}
            for row in rows:
                for item in row[bucket]:
                    target = combined.setdefault(
                        item[identity],
                        {identity: item[identity], **{metric: 0 for metric in metrics}},
                    )
                    for metric in metrics:
                        target[metric] += item.get(metric, 0)
            result[bucket] = list(combined.values())
        result["totals"] = {
            metric: sum(row["totals"].get(metric, 0) for row in rows)
            for metric in ("questions", "mistakes", "reviews", "graded", "correct", "revealed")
        }
        tot_samples = sum(int((row.get("calibration") or {}).get("samples") or 0) for row in rows)
        tot_hyper = sum(int((row.get("calibration") or {}).get("hypercorrection_traps") or 0) for row in rows)
        tot_lucky = sum(int((row.get("calibration") or {}).get("lucky_guesses_intercepted") or 0) for row in rows)
        if tot_samples > 0:
            weighted_brier = sum(
                float((row.get("calibration") or {}).get("brier_score") or 0.0)
                * int((row.get("calibration") or {}).get("samples") or 0)
                for row in rows
                if (row.get("calibration") or {}).get("brier_score") is not None
            ) / tot_samples
            weighted_overconf = sum(
                float((row.get("calibration") or {}).get("overconfidence_rate") or 0.0)
                * int((row.get("calibration") or {}).get("samples") or 0)
                for row in rows
            ) / tot_samples
            result["calibration"] = {
                "samples": tot_samples,
                "brier_score": round(weighted_brier, 4),
                "calibration_accuracy_pct": round(max(0.0, (1.0 - weighted_brier) * 100.0), 1),
                "hypercorrection_traps": tot_hyper,
                "lucky_guesses_intercepted": tot_lucky,
                "overconfidence_rate": round(weighted_overconf, 3),
            }
        else:
            result["calibration"] = PracticeCalibration().model_dump()
        # Merge Round 65 P0.2 North Star telemetry across workspaces
        if len(rows) == 1 and isinstance(rows[0].get("north_star"), dict):
            result["north_star"] = rows[0]["north_star"]
        else:
            dr_samples = sum(int(((r.get("north_star") or {}).get("delayed_retention") or {}).get("samples") or 0) for r in rows)
            dr_hits = sum(int(((r.get("north_star") or {}).get("delayed_retention") or {}).get("hits") or 0) for r in rows)
            b_map: dict[str, dict] = {}
            for r in rows:
                for b in ((r.get("north_star") or {}).get("delayed_retention") or {}).get("buckets") or []:
                    slot = b_map.setdefault(b["key"], {"key": b["key"], "label": b["label"], "samples": 0, "hits": 0, "rate_pct": None})
                    slot["samples"] += int(b.get("samples") or 0)
                    slot["hits"] += int(b.get("hits") or 0)
            for slot in b_map.values():
                if slot["samples"] > 0:
                    slot["rate_pct"] = round((slot["hits"] / slot["samples"]) * 100.0, 1)
            tm_samples = sum(int(((r.get("north_star") or {}).get("transfer_mastery") or {}).get("samples") or 0) for r in rows)
            tm_passed = sum(int(((r.get("north_star") or {}).get("transfer_mastery") or {}).get("passed") or 0) for r in rows)
            sc_samples = sum(int(((r.get("north_star") or {}).get("scheduler_calibration") or {}).get("samples") or 0) for r in rows)
            sc_ll = (
                round(
                    sum(
                        float(((r.get("north_star") or {}).get("scheduler_calibration") or {}).get("log_loss") or 0.0)
                        * int(((r.get("north_star") or {}).get("scheduler_calibration") or {}).get("samples") or 0)
                        for r in rows
                        if ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get("log_loss") is not None
                    )
                    / sc_samples,
                    4,
                )
                if sc_samples > 0
                else None
            )
            sc_ece = (
                round(
                    sum(
                        float(((r.get("north_star") or {}).get("scheduler_calibration") or {}).get("expected_calibration_error") or 0.0)
                        * int(((r.get("north_star") or {}).get("scheduler_calibration") or {}).get("samples") or 0)
                        for r in rows
                        if ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get("expected_calibration_error") is not None
                    )
                    / sc_samples,
                    4,
                )
                if sc_samples > 0
                else None
            )
            bin_acc: dict[str, dict] = {}
            for r in rows:
                for b in ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get("bins") or []:
                    n_b = int(b.get("samples") or 0)
                    slot = bin_acc.setdefault(b["label"], {"label": b["label"], "samples": 0, "pred_w": 0.0, "act_w": 0.0})
                    slot["samples"] += n_b
                    if n_b > 0 and b.get("predicted_avg_pct") is not None:
                        slot["pred_w"] += float(b["predicted_avg_pct"]) * n_b
                        slot["act_w"] += float(b.get("actual_avg_pct") or 0.0) * n_b
            merged_bins = [
                {
                    "label": s["label"],
                    "samples": s["samples"],
                    "predicted_avg_pct": round(s["pred_w"] / s["samples"], 1) if s["samples"] > 0 else None,
                    "actual_avg_pct": round(s["act_w"] / s["samples"], 1) if s["samples"] > 0 else None,
                }
                for s in bin_acc.values()
            ]
            from deeptutor.services.practice.analytics import (
                MIN_AB_DELAYED_PER_ARM,
                compute_beta_posterior_prob_treatment_better,
            )

            base_exps = ((rows[0].get("north_star") or {}).get("experiments")) or []
            merged_exps: list[dict[str, Any]] = []
            for base_e in base_exps:
                eid_k = base_e["experiment_id"]
                t_ds = sum(
                    int((((e.get("treatment") or {}).get("delayed_samples")) or 0))
                    for r in rows
                    for e in (((r.get("north_star") or {}).get("experiments")) or [])
                    if e.get("experiment_id") == eid_k
                )
                t_dh = sum(
                    int((((e.get("treatment") or {}).get("delayed_hits")) or 0))
                    for r in rows
                    for e in (((r.get("north_star") or {}).get("experiments")) or [])
                    if e.get("experiment_id") == eid_k
                )
                c_ds = sum(
                    int((((e.get("control") or {}).get("delayed_samples")) or 0))
                    for r in rows
                    for e in (((r.get("north_star") or {}).get("experiments")) or [])
                    if e.get("experiment_id") == eid_k
                )
                c_dh = sum(
                    int((((e.get("control") or {}).get("delayed_hits")) or 0))
                    for r in rows
                    for e in (((r.get("north_star") or {}).get("experiments")) or [])
                    if e.get("experiment_id") == eid_k
                )
                suff_ab = t_ds >= MIN_AB_DELAYED_PER_ARM and c_ds >= MIN_AB_DELAYED_PER_ARM
                merged_exps.append(
                    {
                        **base_e,
                        "treatment": {
                            **(base_e.get("treatment") or {}),
                            "delayed_samples": t_ds,
                            "delayed_hits": t_dh,
                            "delayed_rate_pct": None,
                        },
                        "control": {
                            **(base_e.get("control") or {}),
                            "delayed_samples": c_ds,
                            "delayed_hits": c_dh,
                            "delayed_rate_pct": None,
                        },
                        "sufficient_samples": suff_ab,
                        "min_samples_per_arm": MIN_AB_DELAYED_PER_ARM,
                        "posterior_prob_treatment_better_pct": (
                            round(
                                compute_beta_posterior_prob_treatment_better(t_dh, t_ds, c_dh, c_ds) * 100.0,
                                1,
                            )
                            if suff_ab
                            else None
                        ),
                    }
                )
            first_exps = merged_exps
            tg_pt = sum(int(((r.get("north_star") or {}).get("tutor_guard") or {}).get("problem_turns") or 0) for r in rows)
            tg_lk = sum(int(((r.get("north_star") or {}).get("tutor_guard") or {}).get("leaked_turns") or 0) for r in rows)
            tg_tf = sum(int(((r.get("north_star") or {}).get("tutor_guard") or {}).get("try_first_turns") or 0) for r in rows)
            tg_mm = sum(int(((r.get("north_star") or {}).get("tutor_guard") or {}).get("consistency_mismatches") or 0) for r in rows)
            result["north_star"] = {
                "delayed_retention": {
                    "samples": dr_samples,
                    "hits": dr_hits,
                    "rate_pct": round((dr_hits / dr_samples) * 100.0, 1) if dr_samples >= 5 else None,
                    "sufficient_samples": dr_samples >= 5,
                    "buckets": list(b_map.values()),
                },
                "transfer_mastery": {
                    "samples": tm_samples,
                    "passed": tm_passed,
                    "rate_pct": round((tm_passed / tm_samples) * 100.0, 1) if tm_samples >= 3 else None,
                    "sufficient_samples": tm_samples >= 3,
                },
                "scheduler_calibration": {
                    "samples": sc_samples,
                    "log_loss": sc_ll,
                    "expected_calibration_error": sc_ece,
                    "sufficient_samples": sc_samples >= 5,
                    "bins": merged_bins,
                },
                "tutor_guard": {
                    "problem_turns": tg_pt,
                    "leaked_turns": tg_lk,
                    "first_turn_leakage_rate_pct": round((tg_lk / tg_pt) * 100.0, 1) if tg_pt >= 1 else None,
                    "try_first_turns": tg_tf,
                    "student_try_first_rate_pct": round((tg_tf / tg_pt) * 100.0, 1) if tg_pt >= 1 else None,
                    "consistency_mismatches": tg_mm,
                },
                "experiments": first_exps,
                "top_roi_weaknesses": sorted(
                    [
                        w
                        for r in rows
                        for w in (((r.get("north_star") or {}).get("top_roi_weaknesses")) or [])
                    ],
                    key=lambda item: float(item.get("roi_score") or 0.0),
                    reverse=True,
                )[:3],
            }
        return result

    store = get_sqlite_session_store()
    try:
        from pathlib import Path

        from deeptutor.multi_user.learning_access import assigned_reading_material_ids
        from deeptutor.services.practice.chapter_checkpoint import compute_top_roi_weaknesses

        allowed_ids = assigned_reading_material_ids()

        def _load_single_analytics() -> dict[str, Any]:
            base = PracticeStore(store.db_path).analytics(
                timezone,
                days,
                session_ids,
                allowed_material_ids=allowed_ids,
                scope_filter=eff_scope,
            )
            ns = base.setdefault("north_star", {})
            ns["top_roi_weaknesses"] = compute_top_roi_weaknesses(
                Path(store.db_path),
                limit=3,
                allowed_material_ids=allowed_ids,
            )
            return base

        session_ids = await _course_session_ids(store, course_id)
        return await asyncio.to_thread(_load_single_analytics)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get(
    "/analytics/fsrs-bento",
    response_model=practice_responses.PracticeFsrsBentoResponse,
    operation_id="get_practice_fsrs_bento_analytics",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_practice_fsrs_bento_analytics(
    timezone: str = "UTC",
    all_workspaces: bool = False,
    subject_id: str = Query(default="", max_length=128),
):
    from contextlib import closing
    from pathlib import Path

    from deeptutor.services.practice.analytics import (
        _bento_intensity_level,
        _bento_peak_hour,
        _bento_streak_days,
        compute_fsrs_bento_analytics,
    )
    from deeptutor.services.practice.taxonomy import PracticeScopeFilter
    from deeptutor.services.storage.sqlite_conn import connect_sqlite

    _validate_timezone(timezone)
    scope_filter = PracticeScopeFilter(subject_id=subject_id)
    eff_scope = None if scope_filter.is_empty() else scope_filter

    if all_workspaces:
        from deeptutor.services.workspace.navigation import read_workspace_indexes

        async def read():
            return [
                await get_practice_fsrs_bento_analytics(
                    timezone=timezone,
                    all_workspaces=False,
                    subject_id=subject_id,
                )
            ]

        rows, _ = await read_workspace_indexes(read)
        if rows:
            target_meta = await asyncio.to_thread(
                load_study_target,
                timezone,
                subject_id=subject_id or None,
            )
            target_retention_pct = round(
                min(90.0, max(80.0, float(target_meta["desired_retention"]) * 100.0)),
                1,
            )
            base = rows[0]

            forecast_map = {
                str(item["date"]): {
                    "date": str(item["date"]),
                    "mature_count": 0,
                    "consolidating_count": 0,
                    "total_count": 0,
                }
                for item in (base.get("forecast_30d") or [])
            }
            for row in rows:
                for item in row.get("forecast_30d") or []:
                    d = str(item["date"])
                    slot = forecast_map.setdefault(
                        d,
                        {"date": d, "mature_count": 0, "consolidating_count": 0, "total_count": 0},
                    )
                    slot["mature_count"] += int(item.get("mature_count") or 0)
                    slot["consolidating_count"] += int(item.get("consolidating_count") or 0)
                    slot["total_count"] += int(item.get("total_count") or 0)
            merged_forecast = sorted(forecast_map.values(), key=lambda x: x["date"])

            tier_order = ("new", "learning", "young", "mature", "mastered")
            bucket_counts = {tier: 0 for tier in tier_order}
            for row in rows:
                for item in row.get("maturity_buckets") or []:
                    tier = str(item.get("tier") or "")
                    if tier in bucket_counts:
                        bucket_counts[tier] += int(item.get("count") or 0)
            total_active_cards = sum(bucket_counts.values())
            merged_buckets = [
                {
                    "tier": tier,
                    "count": bucket_counts[tier],
                    "share_pct": (
                        round((bucket_counts[tier] / total_active_cards) * 100.0, 1)
                        if total_active_cards > 0
                        else 0.0
                    ),
                }
                for tier in tier_order
            ]

            retention_map = {
                str(item["week_start"]): {
                    "week_start": str(item["week_start"]),
                    "samples": 0,
                    "hits": 0,
                    "retention_pct": None,
                }
                for item in (base.get("retention_12w") or [])
            }
            for row in rows:
                for item in row.get("retention_12w") or []:
                    ws = str(item["week_start"])
                    slot = retention_map.setdefault(
                        ws,
                        {"week_start": ws, "samples": 0, "hits": 0, "retention_pct": None},
                    )
                    slot["samples"] += int(item.get("samples") or 0)
                    slot["hits"] += int(item.get("hits") or 0)
            merged_retention = sorted(retention_map.values(), key=lambda x: x["week_start"])
            for slot in merged_retention:
                slot["retention_pct"] = (
                    round((slot["hits"] / slot["samples"]) * 100.0, 1)
                    if slot["samples"] >= 3
                    else None
                )

            merged_hourly = [
                {"hour": h, "samples": 0, "hits": 0, "accuracy_pct": None}
                for h in range(24)
            ]
            for row in rows:
                for item in row.get("hourly_accuracy_24h") or []:
                    h = int(item.get("hour") or 0)
                    if 0 <= h < 24:
                        merged_hourly[h]["samples"] += int(item.get("samples") or 0)
                        merged_hourly[h]["hits"] += int(item.get("hits") or 0)
            for slot in merged_hourly:
                slot["accuracy_pct"] = (
                    round((slot["hits"] / slot["samples"]) * 100.0, 1)
                    if slot["samples"] >= 1
                    else None
                )
            peak_hour = _bento_peak_hour(merged_hourly)

            heatmap_map = {
                str(item["date"]): {
                    "date": str(item["date"]),
                    "review_count": 0,
                    "correct_count": 0,
                    "intensity_level": 0,
                }
                for item in (base.get("heatmap_180d") or [])
            }
            for row in rows:
                for item in row.get("heatmap_180d") or []:
                    d = str(item["date"])
                    slot = heatmap_map.setdefault(
                        d,
                        {"date": d, "review_count": 0, "correct_count": 0, "intensity_level": 0},
                    )
                    slot["review_count"] += int(item.get("review_count") or 0)
                    slot["correct_count"] += int(item.get("correct_count") or 0)
            merged_heatmap = sorted(heatmap_map.values(), key=lambda x: x["date"])
            for slot in merged_heatmap:
                slot["intensity_level"] = _bento_intensity_level(slot["review_count"])
            active_days_180d = sum(1 for slot in merged_heatmap if slot["review_count"] > 0)
            current_streak_days = _bento_streak_days(merged_heatmap)

            rhythm_map = {
                str(item["date"]): {
                    "date": str(item["date"]),
                    "weekday_index": int(item.get("weekday_index") or 0),
                    "review_count": 0,
                    "estimated_minutes": 0.0,
                }
                for item in (base.get("weekly_rhythm_7d") or [])
            }
            for row in rows:
                for item in row.get("weekly_rhythm_7d") or []:
                    d = str(item["date"])
                    slot = rhythm_map.setdefault(
                        d,
                        {
                            "date": d,
                            "weekday_index": int(item.get("weekday_index") or 0),
                            "review_count": 0,
                            "estimated_minutes": 0.0,
                        },
                    )
                    slot["review_count"] += int(item.get("review_count") or 0)
                    slot["estimated_minutes"] += float(item.get("estimated_minutes") or 0.0)
            merged_rhythm = sorted(rhythm_map.values(), key=lambda x: x["date"])
            for slot in merged_rhythm:
                slot["estimated_minutes"] = round(slot["estimated_minutes"], 1)

            return {
                "timezone": str(base.get("timezone") or timezone),
                "updated_at": max(float(r.get("updated_at") or 0.0) for r in rows),
                "target_retention_pct": target_retention_pct,
                "total_active_cards": total_active_cards,
                "forecast_30d": merged_forecast,
                "maturity_buckets": merged_buckets,
                "retention_12w": merged_retention,
                "hourly_accuracy_24h": merged_hourly,
                "peak_hour": peak_hour,
                "heatmap_180d": merged_heatmap,
                "weekly_rhythm_7d": merged_rhythm,
                "active_days_180d": active_days_180d,
                "current_streak_days": current_streak_days,
            }

    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    store = get_sqlite_session_store()
    allowed_ids = assigned_reading_material_ids()
    target_meta = await asyncio.to_thread(
        load_study_target,
        timezone,
        subject_id=subject_id or None,
    )
    now = time.time()

    def _compute_single() -> dict[str, Any]:
        db_file = Path(store.db_path)
        if db_file.is_file():
            with PracticeStore(db_file).connect() as conn:
                scope, params = PracticeStore._scope(
                    None,
                    allowed_ids,
                    conn=conn,
                    scope_filter=eff_scope,
                )
                return compute_fsrs_bento_analytics(
                    conn,
                    timezone=timezone,
                    now=now,
                    scope=scope,
                    params=params,
                    target_retention=target_meta["desired_retention"],
                )
        with closing(connect_sqlite(":memory:", row_factory=sqlite3.Row)) as mem_conn:
            scope, params = PracticeStore._scope(
                None,
                allowed_ids,
                conn=mem_conn,
                scope_filter=eff_scope,
            )
            return compute_fsrs_bento_analytics(
                mem_conn,
                timezone=timezone,
                now=now,
                scope=scope,
                params=params,
                target_retention=target_meta["desired_retention"],
            )

    try:
        return await asyncio.to_thread(_compute_single)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get(
    "/experiments",
    response_model=practice_responses.ListLocalExperimentsResponse,
    response_model_exclude_unset=True,
)
async def list_local_experiments():
    from deeptutor.services.practice.experiments import list_experiment_configs

    return {"experiments": await asyncio.to_thread(list_experiment_configs)}


@router.put(
    "/experiments/{experiment_id}",
    response_model=practice_responses.UpdateLocalExperimentResponse,
    response_model_exclude_unset=True,
)
async def update_local_experiment(experiment_id: str, payload: ExperimentUpdatePayload):
    from deeptutor.services.practice.experiments import update_experiment_config

    try:
        updated = await asyncio.to_thread(
            update_experiment_config,
            experiment_id,
            enabled=payload.enabled,
            override=payload.override,
        )
        return updated
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get(
    "/staged-cards",
    response_model=practice_responses.GetStagedCardsResponse,
    response_model_exclude_unset=True,
)
async def get_staged_cards(
    status: str = Query(default="pending", max_length=20),
    limit: int = Query(default=20, ge=1, le=100),
):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.closed_loop_engine import list_staged_cards

    store = get_sqlite_session_store()
    allowed_ids = assigned_reading_material_ids()
    return await asyncio.to_thread(
        list_staged_cards,
        store.db_path,
        status=status,
        limit=limit,
        allowed_material_ids=allowed_ids,
    )


def _assert_staged_card_access(db_path: Any, draft_id: str) -> None:
    from contextlib import closing

    from deeptutor.multi_user.learning_access import (
        assert_learning_material,
        assigned_reading_material_ids,
        notebook_entry_material_sql,
    )

    if assigned_reading_material_ids() is None or not db_path.exists():
        return
    mids_to_check: list[str] = []
    with closing(sqlite3.connect(db_path, timeout=5)) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_staged_cards'"
        ).fetchone()
        if not has_tbl:
            return
        cols = {
            str(r[1]) for r in conn.execute("PRAGMA table_info(practice_staged_cards)").fetchall()
        }
        has_committed = "committed_entry_id" in cols
        row = conn.execute(
            "SELECT COALESCE(material_id, ''), committed_entry_id FROM practice_staged_cards WHERE draft_id = ?"
            if has_committed
            else "SELECT COALESCE(material_id, ''), NULL FROM practice_staged_cards WHERE draft_id = ?",
            (draft_id,),
        ).fetchone()
        if row:
            draft_mid = str(row[0] or "").strip()
            if draft_mid:
                mids_to_check.append(draft_mid)
            committed_eid = row[1]
            if committed_eid is not None:
                has_nb = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                ).fetchone()
                if not has_nb:
                    raise HTTPException(403, "The draft's linked question is unavailable.")
                nb_row = conn.execute(
                    # The effective material expression uses a fixed table alias. The entry ID is bound.
                    f"SELECT {notebook_entry_material_sql()} FROM notebook_entries n WHERE n.id = ?",  # nosec B608
                    (int(committed_eid),),
                ).fetchone()
                if nb_row is None:
                    raise HTTPException(403, "The draft's linked question is unavailable.")
                if str(nb_row[0] or "").strip():
                    mids_to_check.append(str(nb_row[0]).strip())
    for mid in mids_to_check:
        try:
            assert_learning_material(mid)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc


@router.post(
    "/staged-cards/{draft_id}/decide",
    response_model=practice_responses.DecideOneStagedCardResponse,
    response_model_exclude_unset=True,
)
async def decide_one_staged_card(draft_id: str, payload: StagedCardDecisionPayload):
    from deeptutor.services.practice.closed_loop_engine import decide_staged_card

    store = get_sqlite_session_store()
    await asyncio.to_thread(_assert_staged_card_access, store.db_path, draft_id)
    try:
        return await decide_staged_card(
            store,
            draft_id,
            payload.action,
            edited_question=payload.edited_question,
            edited_answer=payload.edited_answer,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/staged-cards/batch-decide",
    response_model=practice_responses.DecideManyStagedCardsResponse,
    response_model_exclude_unset=True,
)
async def decide_many_staged_cards(payload: StagedCardBatchDecisionPayload):
    from deeptutor.services.practice.closed_loop_engine import batch_decide_staged_cards

    store = get_sqlite_session_store()
    for did in payload.draft_ids[:50]:
        await asyncio.to_thread(_assert_staged_card_access, store.db_path, did)
    try:
        return await batch_decide_staged_cards(store, payload.draft_ids, payload.action)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc


@router.get(
    "/today-queue",
    response_model=practice_responses.GetUnifiedTodayLearningQueueResponse,
    response_model_exclude_unset=True,
)
async def get_unified_today_learning_queue(
    timezone: str = Query(default="UTC", max_length=64),
    grade_band: str = Query(default="", max_length=32),
    subject_id: str = Query(default="", max_length=128),
    module_id: str = Query(default="", max_length=128),
    kc_id: str = Query(default="", max_length=128),
    misconception_code: str = Query(default="", max_length=64),
):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.learner_model import get_unified_today_queue
    from deeptutor.services.practice.taxonomy import PracticeScopeFilter

    timezone = str(timezone.default if not isinstance(timezone, str) and hasattr(timezone, "default") else timezone)
    scope_filter = PracticeScopeFilter(
        grade_band=grade_band,
        subject_id=subject_id,
        module_id=module_id,
        kc_id=kc_id,
        misconception_code=misconception_code,
    )
    eff_scope = None if scope_filter.is_empty() else scope_filter
    _validate_timezone(timezone)
    store = get_sqlite_session_store()
    return await asyncio.to_thread(
        get_unified_today_queue,
        store.db_path,
        timezone=timezone,
        allowed_material_ids=assigned_reading_material_ids(),
        scope_filter=eff_scope,
    )


@router.get("/kc-mastery")
async def get_canonical_kc_mastery():
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.learner_model import compute_kc_mastery_states

    store = get_sqlite_session_store()
    states = await asyncio.to_thread(
        compute_kc_mastery_states,
        store.db_path,
        allowed_material_ids=assigned_reading_material_ids(),
    )
    return {"items": sorted(states.values(), key=lambda r: (r["p_mastery"], -r["due_count"]))}


@router.get("/questions/{entry_id}", response_model=PracticeQuestion)
async def practice_question(entry_id: int):
    from deeptutor.services.practice.modality import classify_entry_modality

    entry = await _entry(entry_id)
    now = time.time()
    pstore = PracticeStore(get_sqlite_session_store().db_path)
    state, conf_ctx = await asyncio.gather(
        asyncio.to_thread(pstore.state, entry_id),
        asyncio.to_thread(pstore.confirmation_context, entry_id, entry, now),
    )
    from deeptutor.services.practice.fsrs_optimizer_local import get_active_fsrs_weights

    weights = await asyncio.to_thread(get_active_fsrs_weights, pstore.db_path)
    enriched = enrich_state_with_fsrs(state, now, weights=weights)
    enriched.update(conf_ctx)
    profile = classify_entry_modality(entry)
    return {
        "entry": entry,
        "state": enriched,
        "assessment_modality": profile.modality,
    }


class HintResponse(BaseModel):
    level: int
    content: str
    cached: bool
    created_at: float
    model: str
    prompt_version: str
    hint_level_used: int


class RevealRequest(BaseModel):
    confirm: bool = False


class ReferenceAnswerResponse(BaseModel):
    correct_answer: str
    explanation: str


class EvidenceResponse(BaseModel):
    entry_id: int
    state: Literal["independent", "pending", "hinted", "revealed", "unmastered", "unattempted", "self_marked"]
    explanation_question: bool
    question_type: str
    attempts: int
    hint_level_used: int
    answer_revealed: bool
    correct: bool | None
    rating: str | None
    reviewed_at: float | None
    self_marked_mastered: bool
    marked_at: float | None


class MasteryMarkRequest(BaseModel):
    mastered: bool


class EvidenceSummary(BaseModel):
    total: int
    counts: dict[str, int]
    rates: dict[str, float]
    denominator: int


class HintStateResponse(BaseModel):
    hints: dict[str, str] = Field(default_factory=dict)
    hint_level_used: int
    hint_used_at: float | None
    answer_revealed: bool
    answer_revealed_at: float | None
    requests: int


async def _load_hint(entry_id: int, level: int, *, revealed: bool) -> HintResponse:
    """Serve one hint level — cached or generated — and record the request.

    Only the requested level is ever built or returned: level 1 cannot see level
    2's text, and level 3 is not reachable through this helper except from the
    reveal endpoint.
    """
    entry = await _entry(entry_id)
    store = PracticeStore(get_sqlite_session_store().db_path)
    cached = await asyncio.to_thread(store.hint, entry_id, level, prompt_version=PROMPT_VERSION)
    was_cached = cached is not None
    if cached is None:
        try:
            content, model = await generate_hint(entry, level)
        except HintGenerationError as exc:
            raise HTTPException(
                502,
                detail={"code": exc.code, "message": str(exc), "retryable": exc.retryable},
            ) from exc
        cached = await asyncio.to_thread(
            store.save_hint, entry_id, level, content, model, PROMPT_VERSION
        )
    state = await asyncio.to_thread(store.record_hint, entry_id, level, revealed=revealed)
    return HintResponse(
        level=level,
        content=cached["content"],
        cached=was_cached,
        created_at=cached["created_at"],
        model=cached["model"],
        prompt_version=cached["prompt_version"],
        hint_level_used=int(state["hint_level_used"]),
    )


@router.get("/questions/{entry_id}/hint", response_model=HintResponse)
async def practice_hint(entry_id: int, level: int = Query(default=1, ge=1, le=3)):
    if level == 3:
        # The third level is a different decision, not a third click: it has its
        # own endpoint so a stray query parameter cannot dump the solution.
        raise HTTPException(
            400,
            detail={
                "code": "reveal_required",
                "message": "完整解答需要调用 reveal 并二次确认。",
                "retryable": False,
            },
        )
    return await _load_hint(entry_id, level, revealed=False)


@router.post("/questions/{entry_id}/reveal", response_model=HintResponse)
async def reveal_solution(entry_id: int, payload: RevealRequest | None = None):
    if payload is None or not payload.confirm:
        raise HTTPException(
            400,
            detail={
                "code": "confirm_required",
                "message": "看完整解答前需要确认。",
                "retryable": False,
            },
        )
    return await _load_hint(entry_id, 3, revealed=True)


@router.post("/questions/{entry_id}/reference", response_model=ReferenceAnswerResponse)
async def reference_answer(entry_id: int, payload: ReferenceRequest | None = None):
    """The stored answer, distinguishing pre-attempt peek vs post-attempt card flip (R72 D2).

    - Default (`phase="pre_attempt_peek"`, including bodyless calls): marks `answer_revealed=1`
      so pre-submission peeking cannot claim independent mastery or pollute FSRS optimization.
    - `phase="post_attempt_flip"`: used when flipping an already-attempted/self-graded card to
      compare against the reference — never poisons `answer_revealed`.
    """
    entry = await _entry(entry_id)
    phase = payload.phase if payload is not None else "pre_attempt_peek"
    if phase != "post_attempt_flip":
        store = PracticeStore(get_sqlite_session_store().db_path)
        await asyncio.to_thread(store.record_hint, entry_id, 3, revealed=True)
    return ReferenceAnswerResponse(
        correct_answer=str(entry.get("correct_answer") or ""),
        explanation=str(entry.get("explanation") or ""),
    )


@router.get("/questions/{entry_id}/hint-state", response_model=HintStateResponse)
async def practice_hint_state(entry_id: int):
    """Resume only assistance already used in this attempt, without model calls."""
    entry = await _entry(entry_id)
    store = PracticeStore(get_sqlite_session_store().db_path)
    usage = await asyncio.to_thread(store.hint_snapshot, entry_id)
    if usage["answer_revealed"] and "3" not in usage["hints"]:
        # The reference endpoint can reveal a stored answer without generating
        # a full solution. Restore that exact reference, never fabricate one.
        usage["hints"]["3"] = "\n\n".join(
            str(entry.get(key) or "") for key in ("correct_answer", "explanation")
        ).strip()
    return HintStateResponse(**usage)


@router.get("/questions/{entry_id}/evidence", response_model=EvidenceResponse)
async def practice_evidence(entry_id: int):
    """The four-state evidence for one question (derived, never guessed)."""
    await _entry(entry_id)
    store = PracticeStore(get_sqlite_session_store().db_path)
    return EvidenceResponse(**await asyncio.to_thread(store.evidence, entry_id))


@router.post("/questions/{entry_id}/mastery-mark", response_model=EvidenceResponse)
async def practice_mastery_mark(entry_id: int, payload: MasteryMarkRequest):
    """A learner's own badge. It sits beside the derivation, never over it."""
    await _entry(entry_id)
    store = PracticeStore(get_sqlite_session_store().db_path)
    return EvidenceResponse(
        **await asyncio.to_thread(store.mark_mastery, entry_id, payload.mastered)
    )


class EvidenceGroup(BaseModel):
    key: str
    label: str
    total: int
    counts: dict[str, int]
    rates: dict[str, float]
    denominator: int


class EvidenceGroupedSummary(BaseModel):
    group_by: str
    total: int
    counts: dict[str, int]
    rates: dict[str, float]
    denominator: int
    groups: list[EvidenceGroup]


class EvidenceBatchResponse(BaseModel):
    items: list[EvidenceResponse]
    truncated: bool = False


@router.get("/evidence/summary", response_model=EvidenceSummary)
async def practice_evidence_summary():
    """The accepted T7 shape. Do not add fields here; grouped lives below."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    store = PracticeStore(get_sqlite_session_store().db_path)
    return EvidenceSummary(
        **await asyncio.to_thread(
            store.evidence_summary,
            allowed_material_ids=assigned_reading_material_ids(),
        )
    )


@router.get("/evidence/summary/grouped", response_model=EvidenceGroupedSummary)
async def practice_evidence_summary_grouped(
    group_by: str = Query(default="chapter", pattern="^(chapter|topic)$")
):
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    store = PracticeStore(get_sqlite_session_store().db_path)
    summary = await asyncio.to_thread(
        store.evidence_grouped,
        None,
        group_by,
        allowed_material_ids=assigned_reading_material_ids(),
    )
    return EvidenceGroupedSummary(**summary)


@router.get("/evidence/batch", response_model=EvidenceBatchResponse)
async def practice_evidence_batch(entry_ids: str = Query(default="")):
    """Evidence for the rows a list is about to render (comma-separated ids).

    At most 200 per call; extra ids are reported as ``truncated`` so a caller
    knows to page rather than silently believing it covered the list.
    """
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    values: list[int] = []
    for chunk in entry_ids.split(","):
        chunk = chunk.strip()
        if chunk.isdigit():
            values.append(int(chunk))
    store = PracticeStore(get_sqlite_session_store().db_path)
    result = await asyncio.to_thread(
        store.evidence_batch,
        values,
        allowed_material_ids=assigned_reading_material_ids(),
    )
    return EvidenceBatchResponse(
        items=[EvidenceResponse(**item) for item in result["items"]],
        truncated=bool(result["truncated"]),
    )


@router.get("/drafts/{scope}", response_model=DraftReadResponse)
async def read_draft(
    scope: str,
    key: str = Query(default="", max_length=200),
    limit: int = Query(default=200, ge=1, le=500),
):
    """Read one draft (``?key=``) or the most recent drafts of a scope.

    Reading never creates a row: an empty answer here means "no draft", which
    the UI must present as a neutral state rather than as an empty answer.
    """
    if scope not in ("practice", "quiz"):
        raise HTTPException(404, f"Unknown draft scope: {scope}")
    store = PracticeStore(get_sqlite_session_store().db_path)
    if key:
        item = await asyncio.to_thread(store.draft, scope, key)
        return DraftReadResponse(item=DraftItem(**item) if item else None)
    items = await asyncio.to_thread(store.list_drafts, scope, limit)
    return DraftReadResponse(items=[DraftItem(**item) for item in items])


@router.put("/drafts", response_model=DraftItem)
async def save_draft(payload: DraftSaveRequest):
    from deeptutor.services.practice.drafts import DraftConflict, DraftTooLarge

    store = PracticeStore(get_sqlite_session_store().db_path)
    try:
        item = await asyncio.to_thread(
            store.save_draft, payload.scope, payload.key, payload.payload, payload.status,
            payload.expected_updated_at,
        )
    except DraftConflict as exc:
        raise HTTPException(409, {"code": "draft_conflict", "message": str(exc)}) from exc
    except DraftTooLarge as exc:
        raise HTTPException(413, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return DraftItem(**item)


@router.delete(
    "/drafts/{scope}",
    response_model=practice_responses.DeleteDraftResponse,
    response_model_exclude_unset=True,
)
async def delete_draft(scope: str, key: str = Query(min_length=1, max_length=200)):
    """Drop a draft once the answer it held has been recorded for real."""
    if scope not in ("practice", "quiz"):
        raise HTTPException(404, f"Unknown draft scope: {scope}")
    store = PracticeStore(get_sqlite_session_store().db_path)
    deleted = await asyncio.to_thread(store.delete_draft, scope, key)
    return {"deleted": deleted}


@router.post(
    "/questions/{entry_id}/undo",
    response_model=practice_responses.UndoReviewResponse,
    response_model_exclude_unset=True,
)
async def undo_review(entry_id: int, payload: UndoRequest):
    """Undo the latest recorded attempt and restore the review state it replaced."""
    await _entry(entry_id)
    from deeptutor.services.practice.storage import ReviewConflict

    owner_id, workspace_id = _practice_scope()
    store = PracticeStore(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(
            store.undo,
            entry_id,
            payload.request_id,
            owner_id=owner_id,
            workspace_id=workspace_id,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/questions/{entry_id}/appeal", status_code=201, response_model=AppealItem)
async def create_appeal(entry_id: int, payload: AppealRequest):
    """「我认为判错了」 — keep the disputed answer and verdict, change nothing."""
    await _entry(entry_id)
    store = PracticeStore(get_sqlite_session_store().db_path)
    try:
        appeal = await asyncio.to_thread(
            store.appeal,
            entry_id,
            payload.reason,
            payload.note,
            payload.request_id,
            payload.answer,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return AppealItem(**appeal)


@router.get("/questions/{entry_id}/appeals", response_model=list[AppealItem])
async def list_appeals(entry_id: int):
    await _entry(entry_id)
    store = PracticeStore(get_sqlite_session_store().db_path)
    rows = await asyncio.to_thread(store.list_appeals, entry_id)
    return [AppealItem(**row) for row in rows]


class SuspendCardPayload(BaseModel):
    suspended: bool = True


@router.get(
    "/quality-audit",
    response_model=practice_responses.PracticeQualityAuditResponse,
    response_model_exclude_unset=True,
)
async def practice_quality_audit(
    limit: int = Query(default=15, ge=1, le=50),
    include_suspended: bool = Query(default=True),
):
    """Round 65 P1.2: Surface flagged bad cards (high lapses, open appeals, structural defects)."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.practice.card_quality import list_flagged_bad_cards

    return await asyncio.to_thread(
        list_flagged_bad_cards,
        get_sqlite_session_store().db_path,
        limit=limit,
        include_suspended=include_suspended,
        allowed_material_ids=assigned_reading_material_ids(),
    )


@router.post(
    "/questions/{entry_id}/suspend",
    response_model=practice_responses.PracticeSuspendCardResponse,
    response_model_exclude_unset=True,
)
async def practice_suspend_card(entry_id: int, payload: SuspendCardPayload):
    """Round 65 P1.2: 1-click suspend or restore a card from the active FSRS queue."""
    from deeptutor.services.practice.card_quality import set_card_suspended

    await _entry(entry_id)
    try:
        return await asyncio.to_thread(
            set_card_suspended,
            get_sqlite_session_store().db_path,
            entry_id,
            suspended=payload.suspended,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post(
    "/questions/{entry_id}/check",
    response_model=practice_responses.CheckResponse,
    response_model_exclude_unset=True,
)
async def check(entry_id: int, payload: AnswerRequest):
    from deeptutor.services.practice.modality import (
        classify_entry_modality,
        split_inline_choice_options,
    )

    entry = await _entry(entry_id)
    ans_clean = (payload.answer or "").strip()
    lang = payload.language or "zh"
    profile = classify_entry_modality(entry)
    subj_id = str(entry.get("subject_id") or "").strip()
    kp_id = str(entry.get("knowledge_point_id") or "").strip()
    verifier_plugin = str(entry.get("verifier_plugin") or "").strip()
    checker = str(entry.get("checker") or entry.get("verifier_checker") or "").strip()
    out: dict[str, Any] = {}
    det_ans = None

    if payload.pyodide_stdout is not None:
        from deeptutor.services.practice.code_sandbox import parse_pyodide_grading_output

        parsed = parse_pyodide_grading_output(payload.pyodide_stdout, language=lang)
        if parsed is not None:
            verdict = parsed.correct
            out["grading_tier"] = parsed.tier
            out["grading_feedback"] = parsed.feedback
        else:
            det_ans = check_answer_detailed(
                entry,
                payload.answer,
                allow_sympy=profile.allow_sympy,
                language=lang,
            )
            verdict = None if det_ans is None else det_ans.correct
    else:
        det_ans = check_answer_detailed(
            entry,
            payload.answer,
            allow_sympy=profile.allow_sympy,
            language=lang,
        )
        verdict = None if det_ans is None else det_ans.correct
        if det_ans is not None and det_ans.correct is not None and det_ans.tier != "option_match":
            out["grading_tier"] = det_ans.tier
            if det_ans.feedback:
                out["grading_feedback"] = det_ans.feedback
        elif (
            det_ans is not None
            and det_ans.feedback == "client_pyodide_required"
            and isinstance(det_ans.details, dict)
        ):
            raw_harness = det_ans.details.get("pyodide_harness")
            harness = (
                raw_harness.get("harness_code")
                if isinstance(raw_harness, dict)
                else raw_harness
            )
            if isinstance(harness, str) and harness.strip():
                out["client_pyodide_required"] = True
                out["pyodide_harness"] = harness
        elif verdict is None and ans_clean:
            from deeptutor.services.practice.grading import grade_deterministic

            det = await asyncio.to_thread(
                grade_deterministic,
                str(entry.get("correct_answer") or ""),
                ans_clean,
                question=str(entry.get("question") or ""),
                language=lang,
                allow_sympy=profile.allow_sympy,
                subject_id=subj_id,
                verifier_plugin=verifier_plugin,
                checker=checker,
            )
            det_ans = det
            if det.correct is not None:
                verdict = det.correct
                out["grading_tier"] = det.tier
                out["grading_feedback"] = det.feedback
            elif det.feedback == "client_pyodide_required" and isinstance(det.details, dict):
                raw_harness = det.details.get("pyodide_harness")
                harness = (
                    raw_harness.get("harness_code")
                    if isinstance(raw_harness, dict)
                    else raw_harness
                )
                if isinstance(harness, str) and harness.strip():
                    out["client_pyodide_required"] = True
                    out["pyodide_harness"] = harness

    out["correct"] = verdict
    cats = entry.get("categories") if isinstance(entry.get("categories"), list) else []
    cat_names = [
        str(c.get("name") if isinstance(c, dict) else c)
        for c in cats
        if c
    ]
    out["assessment_modality"] = profile.modality
    # Round 72 Batch 1 (D2): Once the learner submits an answer (or flips a self-graded open card
    # where `verdict is None`), return the stored answer & explanation inline WITHOUT marking
    # `answer_revealed=1` in `practice_hint_state`.
    if verdict is None or ans_clean:
        out["correct_answer"] = str(entry.get("correct_answer") or "")
        out["explanation"] = str(entry.get("explanation") or "")

    # Round 72 Batch 1/3 (D3): Attach zero-latency deterministic misconception bridge &
    # upstream prerequisite root-cause on objective misses (zero LLM cost).
    if verdict is False:
        db_path = get_sqlite_session_store().db_path
        lang = payload.language or "zh"
        raw_opts = entry.get("options") if isinstance(entry.get("options"), dict) else None
        _, options = split_inline_choice_options(str(entry.get("question") or ""), raw_opts)
        corr_key = str(entry.get("correct_answer") or "").strip().upper()
        matched_key = (
            str((det_ans.details or {}).get("matched_key") or "").strip().upper()
            if det_ans is not None and isinstance(det_ans.details, dict)
            else ""
        )
        wrong_key = matched_key or ans_clean.upper()
        if options and wrong_key in options:
            try:
                from deeptutor.services.practice.misconceptions import (
                    lookup_distractor_misconception,
                )

                misc = await asyncio.to_thread(
                    lookup_distractor_misconception,
                    db_path,
                    "entry",
                    entry_id,
                    wrong_key,
                    question=str(entry.get("question") or ""),
                    correct_text=str(options.get(corr_key) or entry.get("correct_answer") or ""),
                    wrong_text=str(options.get(wrong_key) or ans_clean),
                    language=lang,
                    explanation=str(entry.get("explanation") or ""),
                    options=options,
                    question_type=str(entry.get("question_type") or ""),
                    material_title=str(entry.get("material_title") or ""),
                    section_title=str(entry.get("section_title") or ""),
                    categories=cat_names,
                    subject_id=subj_id,
                    knowledge_point_id=kp_id,
                )
                if misc:
                    out["misconception"] = misc
            except Exception:  # noqa: BLE001
                pass
        if (
            "misconception" not in out
            and det_ans is not None
            and isinstance(det_ans.details, dict)
            and det_ans.details.get("misconception_code")
        ):
            try:
                from deeptutor.services.practice.misconceptions import (
                    get_misconception_meta,
                    humanize_misconception_tag,
                )

                det_mc_code = str(det_ans.details["misconception_code"]).strip()
                if det_mc_code:
                    mc_meta = get_misconception_meta(det_mc_code) or {}
                    zh = lang.lower().startswith("zh")
                    out["misconception"] = {
                        "code": det_mc_code,
                        "tag": humanize_misconception_tag(det_mc_code, language=lang),
                        "reason": str(
                            (mc_meta.get("reason_zh") if zh else mc_meta.get("reason_en"))
                            or det_ans.feedback
                            or ""
                        ),
                        "bridge": str(
                            (mc_meta.get("bridge_zh") if zh else mc_meta.get("bridge_en"))
                            or ""
                        ),
                        "source": "stem_verifier",
                    }
            except Exception:  # noqa: BLE001
                pass
        try:
            from deeptutor.services.practice.closed_loop_engine import (
                find_prerequisite_root_cause,
            )

            prereq = await asyncio.to_thread(
                find_prerequisite_root_cause,
                db_path,
                entry=entry,
                language=lang,
            )
            if prereq:
                out["prerequisite_root_cause"] = prereq
        except Exception:  # noqa: BLE001
            pass
    return out


@router.post(
    "/questions/{entry_id}/recall-draft",
    response_model=practice_responses.PracticeGradeRecallDraftResponse,
    response_model_exclude_unset=True,
)
async def practice_grade_recall_draft(entry_id: int, payload: AnswerRequest):
    """Round 66 P0.1: Deterministically check a pre-choice recall draft (never invokes an LLM)."""
    await _entry(entry_id)
    pstore = PracticeStore(get_sqlite_session_store().db_path)
    try:
        return await asyncio.to_thread(pstore.grade_recall_draft, entry_id, payload.answer)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post(
    "/questions/{entry_id}/review",
    response_model=practice_responses.ReviewResponse,
    response_model_exclude_unset=True,
)
async def review(entry_id: int, payload: ReviewRequest):
    from deeptutor.services.practice.background_scheduler import notify_practice_mutated

    entry = await _entry(entry_id)
    owner_id, workspace_id = _practice_scope()
    db_path = get_sqlite_session_store().db_path
    eff_mc_code = (payload.misconception_code or "").strip()[:64]
    if not eff_mc_code and not payload.grade_token and not payload.self_report and (payload.answer or "").strip():
        try:
            det_ans = check_answer_detailed(
                entry,
                payload.answer,
                language=payload.language or "zh",
            )
            if det_ans is not None and det_ans.correct is False:
                from deeptutor.services.practice.misconceptions import (
                    lookup_distractor_misconception,
                )
                from deeptutor.services.practice.modality import split_inline_choice_options

                raw_opts = entry.get("options") if isinstance(entry.get("options"), dict) else None
                _, options = split_inline_choice_options(str(entry.get("question") or ""), raw_opts)
                matched_key = (
                    str((det_ans.details or {}).get("matched_key") or "").strip().upper()
                    if isinstance(det_ans.details, dict)
                    else ""
                )
                wrong_key = matched_key or (payload.answer or "").strip().upper()
                subj_id = str(entry.get("subject_id") or "").strip()
                kp_id = str(entry.get("knowledge_point_id") or "").strip()
                if options and wrong_key in options:
                    corr_key = str(entry.get("correct_answer") or "").strip().upper()
                    misc = await asyncio.to_thread(
                        lookup_distractor_misconception,
                        db_path,
                        "entry",
                        entry_id,
                        wrong_key,
                        question=str(entry.get("question") or ""),
                        correct_text=str(options.get(corr_key) or entry.get("correct_answer") or ""),
                        wrong_text=str(options.get(wrong_key) or payload.answer),
                        language=payload.language or "zh",
                        explanation=str(entry.get("explanation") or ""),
                        options=options,
                        question_type=str(entry.get("question_type") or ""),
                        material_title=str(entry.get("material_title") or ""),
                        section_title=str(entry.get("section_title") or ""),
                        subject_id=subj_id,
                        knowledge_point_id=kp_id,
                    )
                    if isinstance(misc, dict) and misc.get("code"):
                        eff_mc_code = str(misc["code"]).strip()[:64]
                if (
                    not eff_mc_code
                    and isinstance(det_ans.details, dict)
                    and det_ans.details.get("misconception_code")
                ):
                    eff_mc_code = str(det_ans.details["misconception_code"]).strip()[:64]
        except Exception:  # noqa: BLE001
            pass
    try:
        result = await asyncio.to_thread(
            PracticeStore(db_path).review,
            entry_id,
            payload.request_id,
            payload.version,
            payload.rating,
            payload.answer,
            self_report=payload.self_report,
            grade_token=payload.grade_token,
            confidence=payload.confidence,
            timezone=payload.timezone,
            owner_id=owner_id,
            workspace_id=workspace_id,
            partner_id=payload.partner_id,
            language=payload.language,
            response_time_ms=payload.response_time_ms,
            manual_rating=payload.manual_rating,
            session_run_id=payload.session_run_id,
            cram_only=payload.cram_only,
            misconception_code=eff_mc_code,
        )
        if not payload.cram_only:
            notify_practice_mutated(db_path)

        return result
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post(
    "/questions/{entry_id}/fluency-override",
    response_model=practice_responses.PracticeOverrideFluencyResponse,
    response_model_exclude_unset=True,
)
async def practice_override_fluency(entry_id: int, payload: FluencyOverrideRequest):
    """Round 69 P1 (Q6): 1-click restore of normal `good` FSRS interval after slow-response modulation."""
    await _entry(entry_id)
    try:
        return await asyncio.to_thread(
            PracticeStore(get_sqlite_session_store().db_path).override_fluency_modulation,
            entry_id,
            payload.request_id,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
