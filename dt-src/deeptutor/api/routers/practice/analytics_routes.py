"""Scoped practice analytics and FSRS dashboard endpoints."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from deeptutor.api.contracts.responses import practice as practice_responses
from deeptutor.services.practice.scheduler import load_study_target
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session import get_sqlite_session_store

from ..question_notebook import _course_session_ids
from .shared import PracticeAnalytics, PracticeCalibration, _validate_timezone

router = APIRouter()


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
            (
                "daily",
                "date",
                ("questions", "mistakes", "reviews", "graded", "correct", "revealed"),
            ),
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
        tot_hyper = sum(
            int((row.get("calibration") or {}).get("hypercorrection_traps") or 0) for row in rows
        )
        tot_lucky = sum(
            int((row.get("calibration") or {}).get("lucky_guesses_intercepted") or 0)
            for row in rows
        )
        if tot_samples > 0:
            weighted_brier = (
                sum(
                    float((row.get("calibration") or {}).get("brier_score") or 0.0)
                    * int((row.get("calibration") or {}).get("samples") or 0)
                    for row in rows
                    if (row.get("calibration") or {}).get("brier_score") is not None
                )
                / tot_samples
            )
            weighted_overconf = (
                sum(
                    float((row.get("calibration") or {}).get("overconfidence_rate") or 0.0)
                    * int((row.get("calibration") or {}).get("samples") or 0)
                    for row in rows
                )
                / tot_samples
            )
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
            dr_samples = sum(
                int(
                    ((r.get("north_star") or {}).get("delayed_retention") or {}).get("samples") or 0
                )
                for r in rows
            )
            dr_hits = sum(
                int(((r.get("north_star") or {}).get("delayed_retention") or {}).get("hits") or 0)
                for r in rows
            )
            b_map: dict[str, dict] = {}
            for r in rows:
                for b in ((r.get("north_star") or {}).get("delayed_retention") or {}).get(
                    "buckets"
                ) or []:
                    slot = b_map.setdefault(
                        b["key"],
                        {
                            "key": b["key"],
                            "label": b["label"],
                            "samples": 0,
                            "hits": 0,
                            "rate_pct": None,
                        },
                    )
                    slot["samples"] += int(b.get("samples") or 0)
                    slot["hits"] += int(b.get("hits") or 0)
            for slot in b_map.values():
                if slot["samples"] > 0:
                    slot["rate_pct"] = round((slot["hits"] / slot["samples"]) * 100.0, 1)
            tm_samples = sum(
                int(((r.get("north_star") or {}).get("transfer_mastery") or {}).get("samples") or 0)
                for r in rows
            )
            tm_passed = sum(
                int(((r.get("north_star") or {}).get("transfer_mastery") or {}).get("passed") or 0)
                for r in rows
            )
            sc_samples = sum(
                int(
                    ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get("samples")
                    or 0
                )
                for r in rows
            )
            sc_ll = (
                round(
                    sum(
                        float(
                            ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get(
                                "log_loss"
                            )
                            or 0.0
                        )
                        * int(
                            ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get(
                                "samples"
                            )
                            or 0
                        )
                        for r in rows
                        if ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get(
                            "log_loss"
                        )
                        is not None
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
                        float(
                            ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get(
                                "expected_calibration_error"
                            )
                            or 0.0
                        )
                        * int(
                            ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get(
                                "samples"
                            )
                            or 0
                        )
                        for r in rows
                        if ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get(
                            "expected_calibration_error"
                        )
                        is not None
                    )
                    / sc_samples,
                    4,
                )
                if sc_samples > 0
                else None
            )
            bin_acc: dict[str, dict] = {}
            for r in rows:
                for b in ((r.get("north_star") or {}).get("scheduler_calibration") or {}).get(
                    "bins"
                ) or []:
                    n_b = int(b.get("samples") or 0)
                    slot = bin_acc.setdefault(
                        b["label"], {"label": b["label"], "samples": 0, "pred_w": 0.0, "act_w": 0.0}
                    )
                    slot["samples"] += n_b
                    if n_b > 0 and b.get("predicted_avg_pct") is not None:
                        slot["pred_w"] += float(b["predicted_avg_pct"]) * n_b
                        slot["act_w"] += float(b.get("actual_avg_pct") or 0.0) * n_b
            merged_bins = [
                {
                    "label": s["label"],
                    "samples": s["samples"],
                    "predicted_avg_pct": round(s["pred_w"] / s["samples"], 1)
                    if s["samples"] > 0
                    else None,
                    "actual_avg_pct": round(s["act_w"] / s["samples"], 1)
                    if s["samples"] > 0
                    else None,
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
                                compute_beta_posterior_prob_treatment_better(t_dh, t_ds, c_dh, c_ds)
                                * 100.0,
                                1,
                            )
                            if suff_ab
                            else None
                        ),
                    }
                )
            first_exps = merged_exps
            tg_pt = sum(
                int(
                    ((r.get("north_star") or {}).get("tutor_guard") or {}).get("problem_turns") or 0
                )
                for r in rows
            )
            tg_lk = sum(
                int(((r.get("north_star") or {}).get("tutor_guard") or {}).get("leaked_turns") or 0)
                for r in rows
            )
            tg_tf = sum(
                int(
                    ((r.get("north_star") or {}).get("tutor_guard") or {}).get("try_first_turns")
                    or 0
                )
                for r in rows
            )
            tg_mm = sum(
                int(
                    ((r.get("north_star") or {}).get("tutor_guard") or {}).get(
                        "consistency_mismatches"
                    )
                    or 0
                )
                for r in rows
            )
            result["north_star"] = {
                "delayed_retention": {
                    "samples": dr_samples,
                    "hits": dr_hits,
                    "rate_pct": round((dr_hits / dr_samples) * 100.0, 1)
                    if dr_samples >= 5
                    else None,
                    "sufficient_samples": dr_samples >= 5,
                    "buckets": list(b_map.values()),
                },
                "transfer_mastery": {
                    "samples": tm_samples,
                    "passed": tm_passed,
                    "rate_pct": round((tm_passed / tm_samples) * 100.0, 1)
                    if tm_samples >= 3
                    else None,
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
                    "first_turn_leakage_rate_pct": round((tg_lk / tg_pt) * 100.0, 1)
                    if tg_pt >= 1
                    else None,
                    "try_first_turns": tg_tf,
                    "student_try_first_rate_pct": round((tg_tf / tg_pt) * 100.0, 1)
                    if tg_pt >= 1
                    else None,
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
                {"hour": h, "samples": 0, "hits": 0, "accuracy_pct": None} for h in range(24)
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
