"""0-Token Exam / Deadline FSRS-6 Triage Engine (R82-B1 · RT-3 Remediated).

Design invariants (Jarrett Ye FSRS workload/retention curve):
1. Pure local computation — **0 LLM tokens**, works 100% offline.
2. Predicts each active card's exact FSRS-6 retrievability on ``exam_date``:
   ``R(t_exam, S) = (1 + F * elapsed_to_exam / S)^(-w20)``.
3. **Workload Circuit Breaker**: NEVER recommends or auto-sets global
   ``desired_retention > 0.90`` (which causes exponential review explosion).
   Recommended DR is strictly clamped inside ``[0.80, 0.90]``.
4. When overloaded (``required_daily_minutes > daily_minutes``), offers a
   1-click **Stop-Bleeding Plan**: sets ``new_cards_per_day = 0``, keeps DR
   in the safe ``0.85–0.90`` zone, and builds an isolated **Filtered Cram
   Deck** (``cram_only = True``) targeting the highest-risk cards
   (``R(t_exam) < 0.78``) without corrupting underlying FSRS stability.
"""

from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timezone
import math
from pathlib import Path
import sqlite3
import time
from typing import Any

from deeptutor.services.practice.scheduler import (
    DAY,
    DEFAULT_DESIRED_RETENTION,
    _resolve_stability,
    compute_retrievability,
    load_study_target,
    save_study_target,
)
from deeptutor.services.practice.storage import initialize_practice

MIN_SAFE_DR = 0.80
MAX_SAFE_DR = 0.90
PEAK_SHAVE_DR = 0.85
RISK_CRITICAL_THRESHOLD = 0.65
RISK_AT_RISK_THRESHOLD = 0.78
SECONDS_PER_CARD_ESTIMATE = 25.0


def _parse_exam_date(exam_date: str, *, now_ts: float | None = None) -> tuple[date, int, float]:
    raw = (exam_date or "").strip()
    if not raw:
        raise ValueError("exam_date (YYYY-MM-DD) is required.")
    try:
        target = date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise ValueError("Invalid exam_date; expected YYYY-MM-DD.") from exc
    now_dt = datetime.fromtimestamp(now_ts if now_ts is not None else time.time(), tz=timezone.utc)
    today = now_dt.date()
    delta_days = (target - today).days
    if delta_days < 0:
        raise ValueError("exam_date cannot be in the past; pick today or a future date.")
    days_left = max(1, delta_days)
    exam_ts = datetime(target.year, target.month, target.day, 23, 59, 59, tzinfo=timezone.utc).timestamp()
    return target, days_left, exam_ts


def _clamp_safe_dr(value: float) -> float:
    return round(min(MAX_SAFE_DR, max(MIN_SAFE_DR, float(value))), 2)


def _load_active_cards_for_triage(
    db_path: Path,
    *,
    material_id: str = "",
    subject_id: str = "",
    module_id: str = "",
    grade_band: str = "",
    kc_id: str = "",
    allowed_material_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    if not db_path.exists():
        return []
    with closing(sqlite3.connect(db_path, timeout=6)) as conn:
        conn.row_factory = sqlite3.Row
        has_nb = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
        )
        if not has_nb:
            return []
        initialize_practice(conn)
        from deeptutor.services.practice.learner_model import exclude_paper_fsrs_entry_sql
        from deeptutor.services.practice.taxonomy import (
            PracticeScopeFilter,
            build_taxonomy_scope_sql,
        )

        where_parts = [
            "(n.session_id IS NULL OR s.deleted_at IS NULL)",
            "COALESCE(r.suspended, 0) = 0",
            exclude_paper_fsrs_entry_sql(conn, alias="n"),
        ]
        params: list[Any] = []
        if material_id.strip():
            where_parts.append("n.material_id = ?")
            params.append(material_id.strip())
        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

        acl_cond, acl_p = notebook_entry_acl_sql(allowed_material_ids, alias="n", leading_and=False)
        if acl_cond:
            where_parts.append(acl_cond)
            params.extend(acl_p)
        scope_obj = PracticeScopeFilter(
            grade_band=grade_band,
            subject_id=subject_id,
            module_id=module_id,
            kc_id=kc_id,
        )
        scope_sql, scope_params = build_taxonomy_scope_sql(
            conn, scope_obj, alias="n", leading_and=False
        )
        if scope_sql:
            where_parts.append(scope_sql)
            params.extend(scope_params)

        nb_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        tax_select = (
            "COALESCE(n.grade_band, '') AS grade_band, "
            "COALESCE(n.subject_id, '') AS subject_id, "
            "COALESCE(n.module_id, '') AS module_id,"
            if {"grade_band", "subject_id", "module_id"}.issubset(nb_cols)
            else "'' AS grade_band, '' AS subject_id, '' AS module_id,"
        )
        sql = f"""
            SELECT
                n.id AS entry_id,
                n.question,
                n.correct_answer,
                n.material_id,
                n.material_title,
                n.knowledge_point_id,
                {tax_select}
                n.created_at,
                r.review_count,
                r.last_review_at,
                r.interval_days,
                r.stability,
                r.difficulty,
                r.lapses,
                r.is_mistake
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            LEFT JOIN practice_review_state r ON r.entry_id = n.id
            WHERE {' AND '.join(where_parts)}
            ORDER BY COALESCE(r.due_at, n.created_at) ASC
            LIMIT 2000
        """  # nosec B608 - fixed scope SQL; values bound
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def _predict_card_exam_retrievability(row: dict[str, Any], exam_ts: float, now_ts: float) -> float:
    review_count = int(row.get("review_count") or 0)
    last_review_at = row.get("last_review_at")
    if review_count <= 0 or last_review_at is None:
        # Unreviewed cards / fresh mistakes have low exam-day certainty unless practiced
        return 0.35 if int(row.get("is_mistake") or 0) else 0.45
    elapsed_days = max(0.0, (float(exam_ts) - float(last_review_at)) / DAY)
    stability = _resolve_stability(row)
    return compute_retrievability(elapsed_days, stability)


def analyze_exam_triage(
    db_path: Path,
    *,
    exam_date: str,
    daily_minutes: int = 30,
    target_retention: float = DEFAULT_DESIRED_RETENTION,
    material_id: str = "",
    subject_id: str = "",
    module_id: str = "",
    grade_band: str = "",
    kc_id: str = "",
    language: str = "zh",
    now_ts: float | None = None,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Run a 0-Token FSRS-6 exam-readiness simulation and produce safe triage actions."""
    zh = (language or "zh").lower().startswith("zh")
    now = float(now_ts if now_ts is not None else time.time())
    target_date, days_left, exam_ts = _parse_exam_date(exam_date, now_ts=now)
    budget_minutes = max(5, min(360, int(daily_minutes or 30)))
    safe_dr = _clamp_safe_dr(target_retention)

    cards = _load_active_cards_for_triage(
        db_path,
        material_id=material_id,
        subject_id=subject_id,
        module_id=module_id,
        grade_band=grade_band,
        kc_id=kc_id,
        allowed_material_ids=allowed_material_ids,
    )
    evaluated: list[dict[str, Any]] = []
    critical_n = 0
    at_risk_n = 0
    safe_n = 0
    r_sum = 0.0

    for row in cards:
        r_exam = _predict_card_exam_retrievability(row, exam_ts, now)
        r_sum += r_exam
        if r_exam < RISK_CRITICAL_THRESHOLD:
            bucket = "critical"
            critical_n += 1
        elif r_exam < RISK_AT_RISK_THRESHOLD:
            bucket = "at_risk"
            at_risk_n += 1
        else:
            bucket = "safe"
            safe_n += 1
        evaluated.append(
            {
                "entry_id": int(row["entry_id"]),
                "question": str(row.get("question") or "")[:160],
                "material_id": str(row.get("material_id") or ""),
                "material_title": str(row.get("material_title") or ""),
                "knowledge_point_id": str(row.get("knowledge_point_id") or ""),
                "grade_band": str(row.get("grade_band") or ""),
                "subject_id": str(row.get("subject_id") or ""),
                "module_id": str(row.get("module_id") or ""),
                "predicted_exam_retrievability": round(r_exam, 4),
                "risk_bucket": bucket,
                "lapses": int(row.get("lapses") or 0),
                "review_count": int(row.get("review_count") or 0),
            }
        )

    evaluated.sort(key=lambda x: (x["predicted_exam_retrievability"], -x["lapses"]))
    total_cards = len(evaluated)
    high_risk_cards = [c for c in evaluated if c["risk_bucket"] in {"critical", "at_risk"}]
    avg_readiness = round((r_sum / total_cards) * 100.0, 1) if total_cards > 0 else 100.0

    # Estimate required daily minutes to cover all high-risk cards at least ~1.4 passes before exam
    cards_per_min = 60.0 / SECONDS_PER_CARD_ESTIMATE
    total_capacity_cards = int(budget_minutes * days_left * cards_per_min)
    required_touches = int(math.ceil(len(high_risk_cards) * 1.4))
    required_daily_minutes = (
        round((required_touches / max(1, days_left)) / cards_per_min, 1)
        if high_risk_cards
        else 0.0
    )
    overload_ratio = round(required_daily_minutes / budget_minutes, 2) if budget_minutes > 0 else 0.0
    overloaded = overload_ratio > 1.0

    # Workload circuit breaker: NEVER recommend DR > 0.90; shave to 0.85 when overloaded
    recommended_dr = PEAK_SHAVE_DR if overloaded else safe_dr
    recommended_new_per_day = 0 if (overloaded or days_left <= 14) else 10
    focus_cap = min(len(high_risk_cards), max(10, total_capacity_cards))

    actions: list[dict[str, str]] = []
    if overloaded:
        actions.append(
            {
                "id": "pause_new_cards",
                "label": "立刻将每日新卡清零止血" if zh else "Set daily new cards to 0 immediately",
                "detail": (
                    f"距考试仅 {days_left} 天，预计高危复习需 {required_daily_minutes} 分钟/天，超过你的 {budget_minutes} 分钟预算。"
                    if zh
                    else f"{days_left} days left; high-risk load needs ~{required_daily_minutes} min/day vs your {budget_minutes} min budget."
                ),
            }
        )
        actions.append(
            {
                "id": "shave_retention",
                "label": f"保持目标记忆率在安全甜区 {int(recommended_dr * 100)}%（绝不盲目拉超 90%）"
                if zh
                else f"Hold desired retention at safe {int(recommended_dr * 100)}% peak-shave (never > 90%)",
                "detail": (
                    "依据 FSRS 工作量曲线，考前拉高目标保留率超 90% 会引发复习量指数爆炸；稳住 85% 反而覆盖更多必考点。"
                    if zh
                    else "Per the FSRS workload curve, pushing DR > 90% causes exponential overload; 85% covers more exam points."
                ),
            }
        )
    elif days_left <= 14 and high_risk_cards:
        actions.append(
            {
                "id": "pause_new_cards",
                "label": "考前两周建议停止收新卡，专注巩固高危卡"
                if zh
                else "Pause new cards within 14 days of exam and consolidate at-risk items",
                "detail": (
                    f"当前共有 {len(high_risk_cards)} 张考前可能遗忘的卡片，按每天 {budget_minutes} 分钟可从容覆盖。"
                    if zh
                    else f"{len(high_risk_cards)} cards are predicted below 78% retention on exam day; fits comfortably in {budget_minutes} min/day."
                ),
            }
        )
    actions.append(
        {
            "id": "launch_cram_deck",
            "label": (
                f"启动独立「考前急救卡组」（Top {focus_cap} 高危卡 · 不污染底层 FSRS 参数）"
                if zh
                else f"Launch isolated Exam Cram Deck (Top {focus_cap} at-risk cards · FSRS-safe)"
            ),
            "detail": (
                "仅捞取考试当天预测保留率 < 78% 的高危卡，刷完直接提分且可一键导出 1 页 A4 速查单。"
                if zh
                else "Filters strictly to cards with R(exam_date) < 78% without perturbing long-term FSRS stability."
            ),
        }
    )

    current_target = load_study_target(
        material_id=material_id or None,
        subject_id=subject_id or None,
    )
    return {
        "exam_date": target_date.isoformat(),
        "subject_id": subject_id,
        "module_id": module_id,
        "days_left": days_left,
        "daily_minutes": budget_minutes,
        "total_active_cards": total_cards,
        "avg_exam_readiness_pct": avg_readiness,
        "counts": {
            "critical": critical_n,
            "at_risk": at_risk_n,
            "safe": safe_n,
            "high_risk_total": len(high_risk_cards),
        },
        "workload": {
            "required_daily_minutes": required_daily_minutes,
            "overload_ratio": overload_ratio,
            "overloaded": overloaded,
            "recommended_desired_retention": recommended_dr,
            "recommended_new_cards_per_day": recommended_new_per_day,
            "focus_cram_limit": focus_cap,
        },
        "current_study_target": current_target,
        "actions": actions,
        "top_risk_cards": high_risk_cards[:40],
        "zero_token": True,
    }


def apply_exam_bleeding_stop(
    db_path: Path,
    *,
    exam_date: str,
    daily_minutes: int = 30,
    subject_id: str = "",
    material_id: str = "",
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """1-click stop-bleeding: save exam_date, pause new_cards_per_day=0, keep safe DR <= 0.90."""
    analysis = analyze_exam_triage(
        db_path,
        exam_date=exam_date,
        daily_minutes=daily_minutes,
        material_id=material_id,
        subject_id=subject_id,
        allowed_material_ids=allowed_material_ids,
    )
    current = load_study_target(
        material_id=material_id or None,
        subject_id=subject_id or None,
    )
    daily_budget = max(15, min(150, int((daily_minutes * 60.0) / SECONDS_PER_CARD_ESTIMATE)))
    saved = save_study_target(
        exam_date=analysis["exam_date"],
        daily_budget=daily_budget,
        new_cards_per_day=0,
        desired_retention=analysis["workload"]["recommended_desired_retention"],
        triage_dr_lock=True,
        material_id=material_id or None,
        subject_id=subject_id or None,
    )
    return {
        "applied": True,
        "subject_id": subject_id,
        "material_id": material_id,
        "previous_target": current,
        "updated_target": saved,
        "recommended_desired_retention": analysis["workload"]["recommended_desired_retention"],
    }


def build_exam_cram_queue(
    db_path: Path,
    *,
    exam_date: str,
    limit: int = 30,
    threshold: float = RISK_AT_RISK_THRESHOLD,
    material_id: str = "",
    subject_id: str = "",
    module_id: str = "",
    grade_band: str = "",
    kc_id: str = "",
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Return an isolated filtered cram queue of high-risk cards (cram_only=True)."""
    now = time.time()
    target_date, days_left, exam_ts = _parse_exam_date(exam_date, now_ts=now)
    cards = _load_active_cards_for_triage(
        db_path,
        material_id=material_id,
        subject_id=subject_id,
        module_id=module_id,
        grade_band=grade_band,
        kc_id=kc_id,
        allowed_material_ids=allowed_material_ids,
    )
    capped_threshold = max(0.30, min(0.95, float(threshold)))
    scored: list[dict[str, Any]] = []
    for row in cards:
        r_exam = _predict_card_exam_retrievability(row, exam_ts, now)
        if r_exam < capped_threshold:
            scored.append(
                {
                    "entry_id": int(row["entry_id"]),
                    "question": str(row.get("question") or ""),
                    "correct_answer": str(row.get("correct_answer") or ""),
                    "material_id": str(row.get("material_id") or ""),
                    "material_title": str(row.get("material_title") or ""),
                    "knowledge_point_id": str(row.get("knowledge_point_id") or ""),
                    "predicted_exam_retrievability": round(r_exam, 4),
                    "lapses": int(row.get("lapses") or 0),
                }
            )
    scored.sort(key=lambda x: (x["predicted_exam_retrievability"], -x["lapses"]))
    cap = max(1, min(100, int(limit)))
    selected = scored[:cap]
    return {
        "exam_date": target_date.isoformat(),
        "days_left": days_left,
        "cram_only": True,
        "mutates_fsrs": False,
        "threshold": capped_threshold,
        "total_high_risk": len(scored),
        "entry_ids": [item["entry_id"] for item in selected],
        "items": selected,
    }
