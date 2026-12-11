"""Calendar-day practice metrics & North Star learning-efficacy telemetry."""

from datetime import datetime, time as dt_time, timedelta
import json
import math
import sqlite3
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .experiments import assign_kc_arm, list_experiment_configs, normalize_kc_key
from .scheduler import DAY, compute_retrievability, day_bounds

MIN_AB_DELAYED_PER_ARM = 30


def compute_beta_posterior_prob_treatment_better(
    hits_t: int,
    n_t: int,
    hits_c: int,
    n_c: int,
    *,
    grid_points: int = 400,
) -> float:
    """Exact deterministic Beta-Binomial posterior `P(theta_t > theta_c)` under uniform Beta(1,1) priors."""
    a_t = 1.0 + max(0, int(hits_t))
    b_t = 1.0 + max(0, int(n_t) - int(hits_t))
    a_c = 1.0 + max(0, int(hits_c))
    b_c = 1.0 + max(0, int(n_c) - int(hits_c))

    log_beta_t = math.lgamma(a_t) + math.lgamma(b_t) - math.lgamma(a_t + b_t)
    log_beta_c = math.lgamma(a_c) + math.lgamma(b_c) - math.lgamma(a_c + b_c)

    step = 1.0 / grid_points
    cdf_c = 0.0
    prob_t_gt_c = 0.0
    for i in range(grid_points):
        x = (i + 0.5) * step
        pdf_c = math.exp((a_c - 1.0) * math.log(x) + (b_c - 1.0) * math.log(1.0 - x) - log_beta_c)
        pdf_t = math.exp((a_t - 1.0) * math.log(x) + (b_t - 1.0) * math.log(1.0 - x) - log_beta_t)
        # Midpoint rule: P(theta_c < x) = cdf_c + 0.5 * pdf_c * step
        prob_t_gt_c += pdf_t * (cdf_c + 0.5 * pdf_c * step) * step
        cdf_c += pdf_c * step

    return min(0.9999, max(0.0001, prob_t_gt_c))


def analytics(
    conn: sqlite3.Connection, timezone: str, days: int, now: float, scope: str, params: list
) -> dict:
    if days not in {7, 30, 90}:
        raise ValueError("Choose 7, 30 or 90 days")
    day_bounds(timezone, now)
    zone = ZoneInfo(timezone)
    today = datetime.fromtimestamp(now, zone).date()
    first = today - timedelta(days=days - 1)
    start = datetime.combine(first, datetime.min.time(), zone).timestamp()
    daily = {
        (first + timedelta(days=i)).isoformat(): {
            "questions": 0,
            "mistakes": 0,
            "reviews": 0,
            # H2: attempt-level accuracy, kept in the same day buckets as the
            # three activity counts so the card can switch 7/30/90 without a
            # second request.
            "graded": 0,
            "correct": 0,
            "revealed": 0,
        }
        for i in range(days)
    }
    sources: dict[str, dict] = {}
    conn.create_function(
        "practice_day", 1, lambda ts: datetime.fromtimestamp(ts, zone).date().isoformat()
    )
    # Membership is historical; resolving a mistake does not erase its first-wrong date.
    queries = {
        "questions": ("", "n.created_at", ""),
        "mistakes": (
            "JOIN practice_review_state r ON r.entry_id=n.id",
            "r.first_wrong_at",
            "AND r.is_mistake=1",
        ),
        "reviews": (
            "JOIN practice_review_events e ON e.entry_id=n.id",
            "e.reviewed_at",
            "AND e.undone_at IS NULL AND COALESCE(e.is_cram, 0) = 0",
        ),
    }
    for metric, (join, timestamp, extra) in queries.items():
        rows = conn.execute(
            f"""SELECT practice_day({timestamp}) AS day,
                COALESCE(NULLIF(n.source, ''), 'deep_question') AS source, COUNT(*) AS count
                FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id {join}
                WHERE {scope} {extra} AND {timestamp}>=? AND {timestamp}<=?
                GROUP BY day, source""",  # nosec B608 - identifiers and scope are internal literals
            [*params, start, now],
        )
        for row in rows:
            daily[row["day"]][metric] += row["count"]
            source = sources.setdefault(
                row["source"],
                {"source": row["source"], "questions": 0, "mistakes": 0, "reviews": 0},
            )
            source[metric] += row["count"]

    # H2 accuracy: one attempt = one review event. The judge's verdict lives in
    # ``outcome_json.correct`` (NULL for self-reported explanation answers), and
    # two kinds of attempt are deliberately not in the ratio:
    #   * answer_revealed=1 — the learner had already been shown the answer, so
    #     "right" would not mean they could solve it;
    #   * undone_at IS NOT NULL — T15 retracted the judgment, so it is not
    #     history the learner still stands behind.
    # They are still counted (``revealed``) so the card can say what it left
    # out instead of silently shrinking the denominator.
    graded_rows = conn.execute(
        f"""SELECT practice_day(e.reviewed_at) AS day,
            SUM(CASE WHEN json_extract(e.outcome_json, '$.correct') = 1 THEN 1 ELSE 0 END) AS correct,
            COUNT(*) AS graded
            FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
            JOIN practice_review_events e ON e.entry_id=n.id
            WHERE {scope} AND e.answer_revealed=0 AND e.undone_at IS NULL
              AND COALESCE(e.is_cram, 0) = 0
              AND json_extract(e.outcome_json, '$.correct') IS NOT NULL
              AND e.reviewed_at>=? AND e.reviewed_at<=?
            GROUP BY day""",  # nosec B608 - scope is internal literals, values bound
        [*params, start, now],
    )
    for row in graded_rows:
        if row["day"] in daily:
            daily[row["day"]]["graded"] += int(row["graded"] or 0)
            daily[row["day"]]["correct"] += int(row["correct"] or 0)
    revealed_rows = conn.execute(
        f"""SELECT practice_day(e.reviewed_at) AS day, COUNT(*) AS revealed
            FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
            JOIN practice_review_events e ON e.entry_id=n.id
            WHERE {scope} AND e.answer_revealed=1 AND e.undone_at IS NULL
              AND COALESCE(e.is_cram, 0) = 0
              AND e.reviewed_at>=? AND e.reviewed_at<=?
            GROUP BY day""",  # nosec B608 - scope is internal literals, values bound
        [*params, start, now],
    )
    for row in revealed_rows:
        if row["day"] in daily:
            daily[row["day"]]["revealed"] += int(row["revealed"] or 0)

    # Round 64 P1.1: Certainty-Based Marking (CBM) Metacognitive Calibration (Brier score)
    calib_rows = conn.execute(
        f"""SELECT
                json_extract(e.outcome_json, '$.confidence_prob') AS conf_prob,
                json_extract(e.outcome_json, '$.correct') AS correct_val,
                json_extract(e.outcome_json, '$.cbm_quadrant') AS quadrant
            FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
            JOIN practice_review_events e ON e.entry_id=n.id
            WHERE {scope} AND e.answer_revealed=0 AND e.undone_at IS NULL
              AND COALESCE(e.is_cram, 0) = 0
              AND json_extract(e.outcome_json, '$.confidence_prob') IS NOT NULL
              AND json_extract(e.outcome_json, '$.correct') IS NOT NULL
              AND e.reviewed_at>=? AND e.reviewed_at<=?""",  # nosec B608 - scope is internal literals, values bound
        [*params, start, now],
    ).fetchall()
    calib_samples = 0
    brier_sum = 0.0
    hypercorrection_traps = 0
    lucky_guesses_intercepted = 0
    overconfident_count = 0
    for crow in calib_rows:
        try:
            prob = float(crow["conf_prob"])
            actual = 1.0 if int(crow["correct_val"]) == 1 else 0.0
        except (TypeError, ValueError):
            continue
        calib_samples += 1
        brier_sum += (prob - actual) ** 2
        quad = str(crow["quadrant"] or "")
        if quad == "hypercorrection_trap":
            hypercorrection_traps += 1
            overconfident_count += 1
        elif quad == "lucky_guess":
            lucky_guesses_intercepted += 1
        elif actual == 0.0 and prob >= 0.70:
            overconfident_count += 1

    brier_score = round(brier_sum / calib_samples, 4) if calib_samples else None
    calibration_accuracy_pct = (
        round(max(0.0, (1.0 - (brier_sum / calib_samples)) * 100.0), 1) if calib_samples else None
    )
    overconfidence_rate = (
        round(overconfident_count / calib_samples, 3) if calib_samples else 0.0
    )

    # Round 65 P0.2: Three North Star Learning-Efficacy Metrics + Local Per-KC A/B Comparison
    # Strictly machine-graded (`correct in (True, False)`), unhinted (`hint_level_used=0`),
    # unrevealed (`answer_revealed=0`), non-self-report attempts!
    ns_events = conn.execute(
        f"""SELECT e.entry_id, e.reviewed_at, e.outcome_json, e.prev_state_json,
                   e.hint_level_used, e.answer_revealed,
                   n.knowledge_point_id, n.section_title
            FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
            JOIN practice_review_events e ON e.entry_id=n.id
            WHERE {scope} AND e.undone_at IS NULL AND COALESCE(e.is_cram, 0) = 0
            ORDER BY e.entry_id ASC, e.reviewed_at ASC, e.rowid ASC""",  # nosec B608
        params,
    ).fetchall()

    delay_buckets: list[dict] = [
        {"key": "1_3d", "label": "1–3d", "samples": 0, "hits": 0, "rate_pct": None},
        {"key": "4_14d", "label": "4–14d", "samples": 0, "hits": 0, "rate_pct": None},
        {"key": "gt_14d", "label": ">14d", "samples": 0, "hits": 0, "rate_pct": None},
    ]
    calib_bins: list[dict] = [
        {"label": "<50%", "lo": 0.0, "hi": 0.50, "samples": 0, "pred_sum": 0.0, "actual_sum": 0.0},
        {"label": "50–70%", "lo": 0.50, "hi": 0.70, "samples": 0, "pred_sum": 0.0, "actual_sum": 0.0},
        {"label": "70–85%", "lo": 0.70, "hi": 0.85, "samples": 0, "pred_sum": 0.0, "actual_sum": 0.0},
        {"label": "85–100%", "lo": 0.85, "hi": 1.01, "samples": 0, "pred_sum": 0.0, "actual_sum": 0.0},
    ]

    delayed_total = 0
    delayed_hits = 0
    sched_samples = 0
    log_loss_sum = 0.0

    exp_configs = list_experiment_configs()
    exp_stats: dict[str, dict] = {
        cfg["experiment_id"]: {
            "treatment": {"kcs": set(), "delayed_samples": 0, "delayed_hits": 0, "transfer_samples": 0, "transfer_passed": 0},
            "control": {"kcs": set(), "delayed_samples": 0, "delayed_hits": 0, "transfer_samples": 0, "transfer_passed": 0},
        }
        for cfg in exp_configs
    }

    last_reviewed_by_entry: dict[int, float] = {}
    for er in ns_events:
        eid = int(er["entry_id"])
        ts = float(er["reviewed_at"] or 0.0)
        prev_ts = last_reviewed_by_entry.get(eid)
        last_reviewed_by_entry[eid] = ts
        if ts < start or ts > now:
            continue
        try:
            out = json.loads(er["outcome_json"] or "{}")
        except (TypeError, ValueError):
            out = {}
        is_sr = (
            bool(out.get("self_report"))
            or bool(out.get("cram_only"))
            or out.get("trust_tier") == "L1_flashcard"
            or out.get("grading_tier") == "self_report"
        )
        corr = out.get("correct")
        hinted = int(er["hint_level_used"] or 0) > 0
        rev = bool(er["answer_revealed"])
        if is_sr or hinted or rev or corr not in (True, False):
            continue

        elapsed_days: float | None = None
        if prev_ts is not None and ts > prev_ts:
            elapsed_days = (ts - prev_ts) / DAY
        else:
            # Also honor prior state's last_review_at when seeded/migrated before first event row
            try:
                prev_st = json.loads(er["prev_state_json"] or "{}")
            except (TypeError, ValueError):
                prev_st = {}
            prev_last = prev_st.get("last_review_at")
            if prev_last is not None and ts > float(prev_last):
                elapsed_days = (ts - float(prev_last)) / DAY

        if elapsed_days is None or elapsed_days < 1.0:
            continue

        hit = 1 if corr is True else 0
        delayed_total += 1
        delayed_hits += hit
        if elapsed_days < 4.0:
            delay_buckets[0]["samples"] += 1
            delay_buckets[0]["hits"] += hit
        elif elapsed_days <= 14.0:
            delay_buckets[1]["samples"] += 1
            delay_buckets[1]["hits"] += hit
        else:
            delay_buckets[2]["samples"] += 1
            delay_buckets[2]["hits"] += hit

        # Scheduler predicted recall probability (from logged prediction or prev_state FSRS stability)
        pred_r = out.get("predicted_retrievability")
        if pred_r is None:
            try:
                prev_st = json.loads(er["prev_state_json"] or "{}")
                prev_ivl = max(0.5, float(prev_st.get("interval_days") or 1.0))
                pred_r = compute_retrievability(elapsed_days, prev_ivl)
            except (TypeError, ValueError):
                pred_r = None
        if pred_r is not None:
            try:
                p = min(1.0 - 1e-4, max(1e-4, float(pred_r)))
                sched_samples += 1
                log_loss_sum += -(hit * math.log(p) + (1 - hit) * math.log(1.0 - p))
                for b in calib_bins:
                    if b["lo"] <= p < b["hi"]:
                        b["samples"] += 1
                        b["pred_sum"] += p
                        b["actual_sum"] += float(hit)
                        break
            except (TypeError, ValueError):
                pass

        # Local per-KC A/B tracking
        kc_raw = (
            str(er["knowledge_point_id"] or "").strip()
            or str(er["section_title"] or "").strip()
        )
        kc_norm = normalize_kc_key(kc_raw)
        if kc_norm:
            recorded_arms = out.get("ab_assignments") if isinstance(out.get("ab_assignments"), dict) else {}
            for cfg in exp_configs:
                exp_id = cfg["experiment_id"]
                arm = recorded_arms.get(exp_id)
                if arm not in ("treatment", "control"):
                    # Older observations still count toward overall learning
                    # metrics. Their original experimental group is unknown.
                    continue
                slot = exp_stats[exp_id][arm]
                slot["kcs"].add(kc_norm)
                slot["delayed_samples"] += 1
                slot["delayed_hits"] += hit

    for db in delay_buckets:
        if db["samples"] > 0:
            db["rate_pct"] = round((db["hits"] / db["samples"]) * 100.0, 1)

    # Metric 2: Unseen Isomorphic Transfer Pass Rate (first verified attempt per entry_id)
    transfer_samples = 0
    transfer_passed = 0
    has_tc = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_transfer_challenges'"
    ).fetchone()
    if has_tc:
        tc_rows = conn.execute(
            f"""SELECT tc.entry_id, tc.passed, tc.created_at,
                       n.knowledge_point_id, n.section_title
                FROM practice_transfer_challenges tc
                JOIN notebook_entries n ON n.id = tc.entry_id
                LEFT JOIN sessions s ON s.id = n.session_id
                WHERE {scope} AND tc.verified = 1
                ORDER BY tc.entry_id ASC, tc.created_at ASC, tc.rowid ASC""",  # nosec B608
            params,
        ).fetchall()
        seen_tc_entries: set[int] = set()
        for tcr in tc_rows:
            eid = int(tcr["entry_id"])
            if eid in seen_tc_entries:
                continue
            seen_tc_entries.add(eid)
            ts_tc = float(tcr["created_at"] or 0.0)
            if ts_tc < start or ts_tc > now:
                continue
            passed_flag = 1 if int(tcr["passed"] or 0) == 1 else 0
            transfer_samples += 1
            transfer_passed += passed_flag
            kc_raw = (
                str(tcr["knowledge_point_id"] or "").strip()
                or str(tcr["section_title"] or "").strip()
            )
            kc_norm = normalize_kc_key(kc_raw)
            if kc_norm:
                for cfg in exp_configs:
                    exp_id = cfg["experiment_id"]
                    arm = assign_kc_arm(exp_id, kc_norm)
                    slot = exp_stats[exp_id][arm]
                    slot["kcs"].add(kc_norm)
                    slot["transfer_samples"] += 1
                    slot["transfer_passed"] += passed_flag

    # Metric 3: Scheduler Calibration Log-Loss & ECE
    log_loss = round(log_loss_sum / sched_samples, 4) if sched_samples > 0 else None
    ece_sum = 0.0
    formatted_bins: list[dict] = []
    for b in calib_bins:
        n_b = b["samples"]
        if n_b > 0:
            pred_avg = b["pred_sum"] / n_b
            act_avg = b["actual_sum"] / n_b
            ece_sum += (n_b / sched_samples) * abs(pred_avg - act_avg)
            formatted_bins.append(
                {
                    "label": b["label"],
                    "samples": n_b,
                    "predicted_avg_pct": round(pred_avg * 100.0, 1),
                    "actual_avg_pct": round(act_avg * 100.0, 1),
                }
            )
        else:
            formatted_bins.append(
                {
                    "label": b["label"],
                    "samples": 0,
                    "predicted_avg_pct": None,
                    "actual_avg_pct": None,
                }
            )
    ece = round(ece_sum, 4) if sched_samples > 0 else None

    # Round 66 P0.2: Runtime Tutor Guard Telemetry (First-Turn Leakage Rate & Student Try-First Rate)
    problem_turns = 0
    leaked_turns = 0
    try_first_turns = 0
    consistency_mismatches = 0
    has_tg = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_turn_reference_solutions'"
    ).fetchone()
    if has_tg:
        tg_rows = conn.execute(
            """
            SELECT pedagogy_mode, is_first_turn, student_tried_first, leaked, tutor_consistency
            FROM practice_turn_reference_solutions
            WHERE created_at >= ? AND created_at <= ?
            """,
            (start, now),
        ).fetchall()
        for tgr in tg_rows:
            if str(tgr["tutor_consistency"] or "") == "mismatch":
                consistency_mismatches += 1
            if int(tgr["is_first_turn"] or 0) == 1 and str(tgr["pedagogy_mode"] or "") in (
                "try_first",
                "coach",
            ):
                problem_turns += 1
                if int(tgr["leaked"] or 0) == 1:
                    leaked_turns += 1
                if int(tgr["student_tried_first"] or 0) == 1:
                    try_first_turns += 1

    experiments_summary: list[dict] = []
    for cfg in exp_configs:
        exp_id = cfg["experiment_id"]
        st = exp_stats[exp_id]

        def _arm_summary(slot: dict) -> dict:
            ds = slot["delayed_samples"]
            ts_n = slot["transfer_samples"]
            # Q14: Never expose raw percentage rates/diffs on small samples; keep counts + hits for Bayesian posterior
            return {
                "kcs": len(slot["kcs"]),
                "delayed_samples": ds,
                "delayed_hits": slot["delayed_hits"],
                "delayed_rate_pct": None,
                "transfer_samples": ts_n,
                "transfer_rate_pct": None,
            }

        t_sum = _arm_summary(st["treatment"])
        c_sum = _arm_summary(st["control"])
        sufficient_ab = (
            t_sum["delayed_samples"] >= MIN_AB_DELAYED_PER_ARM
            and c_sum["delayed_samples"] >= MIN_AB_DELAYED_PER_ARM
        )
        post_prob_pct = (
            round(
                compute_beta_posterior_prob_treatment_better(
                    st["treatment"]["delayed_hits"],
                    st["treatment"]["delayed_samples"],
                    st["control"]["delayed_hits"],
                    st["control"]["delayed_samples"],
                )
                * 100.0,
                1,
            )
            if sufficient_ab
            else None
        )
        experiments_summary.append(
            {
                "experiment_id": exp_id,
                "title_zh": cfg["title_zh"],
                "title_en": cfg["title_en"],
                "treatment_label_zh": cfg["treatment_label_zh"],
                "treatment_label_en": cfg["treatment_label_en"],
                "control_label_zh": cfg["control_label_zh"],
                "control_label_en": cfg["control_label_en"],
                "enabled": cfg["enabled"],
                "override": cfg["override"],
                "treatment": t_sum,
                "control": c_sum,
                "sufficient_samples": sufficient_ab,
                "min_samples_per_arm": MIN_AB_DELAYED_PER_ARM,
                "posterior_prob_treatment_better_pct": post_prob_pct,
            }
        )

    return {
        "timezone": timezone,
        "days": days,
        "start_date": first.isoformat(),
        "end_date": today.isoformat(),
        "updated_at": now,
        "daily": [{"date": date, **counts} for date, counts in daily.items()],
        "sources": sorted(sources.values(), key=lambda row: row["source"]),
        "totals": {
            key: sum(row[key] for row in daily.values())
            for key in (*queries, "graded", "correct", "revealed")
        },
        "calibration": {
            "samples": calib_samples,
            "brier_score": brier_score,
            "calibration_accuracy_pct": calibration_accuracy_pct,
            "hypercorrection_traps": hypercorrection_traps,
            "lucky_guesses_intercepted": lucky_guesses_intercepted,
            "overconfidence_rate": overconfidence_rate,
        },
        "north_star": {
            "delayed_retention": {
                "samples": delayed_total,
                "hits": delayed_hits,
                "rate_pct": round((delayed_hits / delayed_total) * 100.0, 1) if delayed_total >= 5 else None,
                "sufficient_samples": delayed_total >= 5,
                "buckets": delay_buckets,
            },
            "transfer_mastery": {
                "samples": transfer_samples,
                "passed": transfer_passed,
                "rate_pct": round((transfer_passed / transfer_samples) * 100.0, 1) if transfer_samples >= 3 else None,
                "sufficient_samples": transfer_samples >= 3,
            },
            "scheduler_calibration": {
                "samples": sched_samples,
                "log_loss": log_loss,
                "expected_calibration_error": ece,
                "sufficient_samples": sched_samples >= 5,
                "bins": formatted_bins,
            },
            "tutor_guard": {
                "problem_turns": problem_turns,
                "leaked_turns": leaked_turns,
                "first_turn_leakage_rate_pct": (
                    round((leaked_turns / problem_turns) * 100.0, 1) if problem_turns >= 1 else None
                ),
                "try_first_turns": try_first_turns,
                "student_try_first_rate_pct": (
                    round((try_first_turns / problem_turns) * 100.0, 1) if problem_turns >= 1 else None
                ),
                "consistency_mismatches": consistency_mismatches,
            },
            "experiments": experiments_summary,
        },
    }


def _bento_intensity_level(review_count: int) -> int:
    if review_count <= 0:
        return 0
    if review_count <= 4:
        return 1
    if review_count <= 11:
        return 2
    if review_count <= 24:
        return 3
    return 4


def _bento_streak_days(heatmap_180d: list[dict[str, Any]]) -> int:
    if not heatmap_180d:
        return 0
    idx = len(heatmap_180d) - 1
    if int(heatmap_180d[idx].get("review_count") or 0) <= 0:
        idx -= 1
    streak = 0
    while idx >= 0 and int(heatmap_180d[idx].get("review_count") or 0) > 0:
        streak += 1
        idx -= 1
    return streak


def _bento_peak_hour(hourly_accuracy_24h: list[dict[str, Any]]) -> int | None:
    candidates = [
        item
        for item in hourly_accuracy_24h
        if int(item.get("samples") or 0) >= 1 and item.get("accuracy_pct") is not None
    ]
    if not candidates:
        return None
    best = max(
        candidates,
        key=lambda item: (
            float(item["accuracy_pct"]),
            int(item["samples"]),
            -int(item["hour"]),
        ),
    )
    return int(best["hour"])


def compute_fsrs_bento_analytics(
    conn: sqlite3.Connection,
    *,
    timezone: str,
    now: float,
    scope: str,
    params: list[Any] | tuple[Any, ...],
    target_retention: float,
) -> dict[str, Any]:
    """Compute deterministic 2x2 Memory Bento + 180-day heatmap analytics from chat_history.db."""
    try:
        zone = ZoneInfo(str(timezone or "UTC").strip() or "UTC")
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown timezone: {timezone}") from exc

    target_retention_pct = round(min(90.0, max(80.0, float(target_retention) * 100.0)), 1)
    today = datetime.fromtimestamp(float(now), zone).date()

    forecast_30d: list[dict[str, Any]] = [
        {
            "date": (today + timedelta(days=i)).isoformat(),
            "mature_count": 0,
            "consolidating_count": 0,
            "total_count": 0,
        }
        for i in range(30)
    ]
    maturity_tiers = ("new", "learning", "young", "mature", "mastered")
    tier_counts: dict[str, int] = {tier: 0 for tier in maturity_tiers}

    current_week_monday = today - timedelta(days=today.weekday())
    retention_12w: list[dict[str, Any]] = [
        {
            "week_start": (current_week_monday - timedelta(days=7 * (11 - i))).isoformat(),
            "samples": 0,
            "hits": 0,
            "retention_pct": None,
        }
        for i in range(12)
    ]
    retention_map = {item["week_start"]: item for item in retention_12w}

    hourly_accuracy_24h: list[dict[str, Any]] = [
        {"hour": h, "samples": 0, "hits": 0, "accuracy_pct": None} for h in range(24)
    ]

    heatmap_first = today - timedelta(days=179)
    heatmap_180d: list[dict[str, Any]] = [
        {
            "date": (heatmap_first + timedelta(days=i)).isoformat(),
            "review_count": 0,
            "correct_count": 0,
            "intensity_level": 0,
        }
        for i in range(180)
    ]
    heatmap_map = {item["date"]: item for item in heatmap_180d}

    rhythm_first = today - timedelta(days=6)
    weekly_rhythm_7d: list[dict[str, Any]] = [
        {
            "date": (rhythm_first + timedelta(days=i)).isoformat(),
            "weekday_index": (rhythm_first + timedelta(days=i)).weekday(),
            "review_count": 0,
            "estimated_minutes": 0.0,
        }
        for i in range(7)
    ]
    rhythm_map = {item["date"]: item for item in weekly_rhythm_7d}
    rhythm_raw_minutes: dict[str, float] = {item["date"]: 0.0 for item in weekly_rhythm_7d}

    present_tables = {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('practice_review_state', 'practice_review_events')"
        ).fetchall()
    }
    if len(present_tables) < 2:
        return {
            "timezone": zone.key,
            "updated_at": float(now),
            "target_retention_pct": target_retention_pct,
            "total_active_cards": 0,
            "forecast_30d": forecast_30d,
            "maturity_buckets": [
                {"tier": tier, "count": 0, "share_pct": 0.0} for tier in maturity_tiers
            ],
            "retention_12w": retention_12w,
            "hourly_accuracy_24h": hourly_accuracy_24h,
            "peak_hour": None,
            "heatmap_180d": heatmap_180d,
            "weekly_rhythm_7d": weekly_rhythm_7d,
            "active_days_180d": 0,
            "current_streak_days": 0,
        }

    state_cols = {
        str(r[1]) for r in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()
    }
    event_cols = {
        str(r[1]) for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
    }

    suspended_filter = "AND COALESCE(r.suspended, 0) = 0" if "suspended" in state_cols else ""
    card_rows = conn.execute(
        f"""
        SELECT r.due_at,
               COALESCE(r.interval_days, 0.0) AS interval_days,
               COALESCE(r.review_count, 0) AS review_count
        FROM practice_review_state r
        JOIN notebook_entries n ON n.id = r.entry_id
        LEFT JOIN sessions s ON s.id = n.session_id
        WHERE {scope} {suspended_filter}
        """,  # nosec B608 - scope is internal SQL predicate with bound params
        list(params),
    ).fetchall()

    total_active_cards = len(card_rows)
    for row in card_rows:
        due_at = row[0]
        interval_days = float(row[1] or 0.0)
        review_count = int(row[2] or 0)

        if review_count <= 0:
            tier_counts["new"] += 1
        elif interval_days < 3.0:
            tier_counts["learning"] += 1
        elif interval_days < 21.0:
            tier_counts["young"] += 1
        elif interval_days < 90.0:
            tier_counts["mature"] += 1
        else:
            tier_counts["mastered"] += 1

        if due_at is not None:
            due_day = datetime.fromtimestamp(float(due_at), zone).date()
            day_offset = 0 if due_day <= today else (due_day - today).days
            if 0 <= day_offset < 30:
                slot = forecast_30d[day_offset]
                if interval_days >= 21.0:
                    slot["mature_count"] += 1
                else:
                    slot["consolidating_count"] += 1
                slot["total_count"] += 1

    maturity_buckets = [
        {
            "tier": tier,
            "count": tier_counts[tier],
            "share_pct": (
                round((tier_counts[tier] / total_active_cards) * 100.0, 1)
                if total_active_cards > 0
                else 0.0
            ),
        }
        for tier in maturity_tiers
    ]

    start_180 = datetime.combine(heatmap_first, dt_time.min, zone).timestamp()
    undone_filter = "AND e.undone_at IS NULL" if "undone_at" in event_cols else ""
    cram_filter = "AND COALESCE(e.is_cram, 0) = 0" if "is_cram" in event_cols else ""
    rev_select = (
        "COALESCE(e.answer_revealed, 0)" if "answer_revealed" in event_cols else "0"
    )
    rt_select = "e.response_time_ms" if "response_time_ms" in event_cols else "NULL"

    event_rows = conn.execute(
        f"""
        SELECT e.reviewed_at,
               {rev_select} AS answer_revealed,
               {rt_select} AS response_time_ms,
               json_extract(e.outcome_json, '$.correct') AS correct_val
        FROM practice_review_events e
        JOIN notebook_entries n ON n.id = e.entry_id
        LEFT JOIN sessions s ON s.id = n.session_id
        WHERE {scope}
          {undone_filter}
          {cram_filter}
          AND e.reviewed_at >= ?
          AND e.reviewed_at <= ?
        """,  # nosec B608 - scope is internal SQL predicate with bound params
        [*params, start_180, float(now)],
    ).fetchall()

    for er in event_rows:
        reviewed_at = float(er[0] or 0.0)
        answer_revealed = int(er[1] or 0)
        rt_ms = er[2]
        correct_raw = er[3]

        dt = datetime.fromtimestamp(reviewed_at, zone)
        local_d = dt.date()
        d_iso = local_d.isoformat()

        correct_bool: bool | None
        if not isinstance(correct_raw, float) and correct_raw in (1, True):
            correct_bool = True
        elif not isinstance(correct_raw, float) and correct_raw in (0, False):
            correct_bool = False
        else:
            correct_bool = None

        if d_iso in heatmap_map:
            heatmap_map[d_iso]["review_count"] += 1
            if correct_bool is True:
                heatmap_map[d_iso]["correct_count"] += 1

        if d_iso in rhythm_map:
            rhythm_map[d_iso]["review_count"] += 1
            if rt_ms is not None and float(rt_ms) > 0.0:
                rhythm_raw_minutes[d_iso] += float(rt_ms) / 60000.0
            else:
                rhythm_raw_minutes[d_iso] += 1.2

        if answer_revealed == 0 and correct_bool is not None:
            hit = 1 if correct_bool else 0
            week_mon = (local_d - timedelta(days=local_d.weekday())).isoformat()
            if week_mon in retention_map:
                retention_map[week_mon]["samples"] += 1
                retention_map[week_mon]["hits"] += hit

            hour_slot = hourly_accuracy_24h[dt.hour]
            hour_slot["samples"] += 1
            hour_slot["hits"] += hit

    for item in heatmap_180d:
        item["intensity_level"] = _bento_intensity_level(int(item["review_count"]))

    for item in weekly_rhythm_7d:
        item["estimated_minutes"] = round(rhythm_raw_minutes[item["date"]], 1)

    for item in retention_12w:
        samples = int(item["samples"])
        hits = int(item["hits"])
        item["retention_pct"] = round((hits / samples) * 100.0, 1) if samples >= 3 else None

    for item in hourly_accuracy_24h:
        samples = int(item["samples"])
        hits = int(item["hits"])
        item["accuracy_pct"] = round((hits / samples) * 100.0, 1) if samples >= 1 else None

    peak_hour = _bento_peak_hour(hourly_accuracy_24h)
    active_days_180d = sum(1 for item in heatmap_180d if int(item["review_count"]) > 0)
    current_streak_days = _bento_streak_days(heatmap_180d)

    return {
        "timezone": zone.key,
        "updated_at": float(now),
        "target_retention_pct": target_retention_pct,
        "total_active_cards": total_active_cards,
        "forecast_30d": forecast_30d,
        "maturity_buckets": maturity_buckets,
        "retention_12w": retention_12w,
        "hourly_accuracy_24h": hourly_accuracy_24h,
        "peak_hour": peak_hour,
        "heatmap_180d": heatmap_180d,
        "weekly_rhythm_7d": weekly_rhythm_7d,
        "active_days_180d": active_days_180d,
        "current_streak_days": current_streak_days,
    }
