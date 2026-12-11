"""Local lightweight beta funnel telemetry & redacted health export (R75 Phase 2).

Privacy-by-construction guarantees:
- Stored strictly locally in SQLite (zero background network uploads).
- Accepts ONLY allowlisted funnel milestone event names and allowlisted safe enum/numeric
  metadata fields. Free-form text, chat prompts, document contents, filenames, URLs,
  API keys, and arbitrary keys are unconditionally stripped before persistence.
- Export is explicitly user-triggered and previewable in plaintext JSON before saving.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sqlite3
import sys
import time
from typing import Any, Sequence

from deeptutor.services.path_service import get_path_service
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

SCHEMA_VERSION = "lucern.beta_health.v2"
SUPPORTED_SCHEMA_VERSIONS: frozenset[str] = frozenset(
    {"tarn.beta_health.v1", "lucern.beta_health.v2"}
)

ALLOWED_BETA_EVENTS: frozenset[str] = frozenset(
    {
        "app_first_launch",
        "onboarding_launchpad_viewed",
        "sample_walkthrough_completed",
        "first_pdf_drop_started",
        "model_connect_opened",
        "onboarding_mode_selected",
        "key_verified",
        "ollama_local_verified",
        "sample_pack_installed",
        "curated_pack_installed",
        "first_material_imported",
        "first_grounded_qa_completed",
        "grounded_qa_turn",
        "socratic_session_completed",
        "formula_self_healed",
        "first_card_created",
        "first_review_completed",
        "day_active_heartbeat",
        "pocket_sync_completed",
        "webdav_sync_attempted",
        "lecture_blackboard_captured",
        "pdf_parse_fallback",
        "one_bite_overflow",
        "beta_health_exported",
    }
)

_SAFE_ENUM_VALUES: dict[str, frozenset[str]] = {
    "mode": frozenset({"sample", "byok", "local_ollama"}),
    "provider": frozenset(
        {
            "siliconflow",
            "zhipu",
            "dashscope",
            "deepseek",
            "openrouter",
            "openai",
            "gemini",
            "ollama",
            "groq",
            "modelscope",
            "siliconflow-global",
            "volcengine",
            "moonshot",
            "anthropic",
            "lm_studio",
            "custom",
            "none",
        }
    ),
    "pack_id": frozenset(
        {
            "stem_math",
            "humanities_reading",
            "exam_cert",
            "calculus_core",
            "linear_algebra_eigen",
            "probability_traps",
            "cs408_os_net",
            "humanities_critical_arg",
            "remote",
        }
    ),
    "sync_direction": frozenset({"push", "pull", "test", "pair"}),
    "surface": frozenset({"chat", "reading", "practice", "mastery", "partners", "settings", "pocket"}),
    "study_style": frozenset({"pure", "partner"}),
    "ui_language": frozenset({"en", "zh"}),
    "cognitive_band": frozenset({"foundational", "undergrad_exam", "research_pro"}),
    "entry_surface": frozenset(
        {"chat", "immersive_reading", "mastery_path", "deep_question", "deep_solve", "video_lesson", "other"}
    ),
    "explore_path": frozenset(
        {"none", "bucket0_skip", "bucket1_direct", "bucket2_local_extract", "bucket2_local_top3", "bucket3_explorer", "bucket3_timeout"}
    ),
    "answer_review_mode": frozenset(
        {"tier0_audit", "tier1_async_patch", "tier2_strict_blocking"}
    ),
    "retrieval_path": frozenset(
        {
            "none",
            "reading_one_hop",
            "fts5_early_stop",
            "fts5_vector_concurrent",
            "fts5_vector_timeout",
            "tree_fast",
            "llamaindex",
            "rag_cache_hit",
            "mastery_lesson",
        }
    ),
    "review_tier": frozenset(
        {"none", "tier0_clean", "tier0_violation", "tier1_async_patch", "tier1_fallback", "tier2_strict_blocking"}
    ),
    "query_class": frozenset(
        {"fact_lookup", "concept_explain", "derivation_proof", "cross_chapter_macro"}
    ),
    "request_cache_first_change": frozenset({"none", "append", "prefix_changed", "unknown"}),
}

_SAFE_BOOL_KEYS: frozenset[str] = frozenset({"labs_enabled", "all_in_one_bound"})
_SAFE_INT_LIMITS: dict[str, int] = {
    "cards_reviewed": 10_000,
    "due_count": 10_000,
    "turn_llm_calls": 20,
    "estimated_cost_cny_cents": 100_000,
    "ttft_ms": 120_000,
    "effective_body_chars": 100_000,
    "prep_ms": 120_000,
    "explore_ms": 120_000,
    "retrieval_ms": 120_000,
    "raw_first_token_ms": 120_000,
    "visible_ttft_ms": 120_000,
    "first_llm_ttft_ms": 120_000,
    "tool_rounds_ms": 600_000,
    "review_ms": 120_000,
    "answer_review_ms": 120_000,
    "model_stream_ms": 600_000,
    "read_source_calls": 100,
    "total_ms": 600_000,
    "llm_calls_count": 50,
    "tool_calls_count": 100,
    "prompt_tokens": 2_000_000,
    "cache_hit_tokens": 2_000_000,
    "reasoning_tokens": 500_000,
}
_SAFE_INT_KEYS: frozenset[str] = frozenset(_SAFE_INT_LIMITS.keys())

ALLOWED_STATUS_CODES: frozenset[str] = frozenset(
    {"ok", "auth_error", "unavailable", "rate_limited", "network_error", "sample", "byok"}
)

_RETENTION_CHECKPOINTS: tuple[tuple[str, int], ...] = (
    ("D0", 0),
    ("D1", 1),
    ("D3", 3),
    ("D7", 7),
    ("D14", 14),
)


def default_telemetry_db_path() -> Path:
    settings_dir = get_path_service().get_settings_dir()
    settings_dir.mkdir(parents=True, exist_ok=True)
    return settings_dir.parent / "usage.sqlite3"


@contextmanager
def _connect(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    target = db_path or default_telemetry_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    def initialize() -> None:
        with closing(sqlite3.connect(target, timeout=15)) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS beta_funnel_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_name TEXT NOT NULL,
                    occurred_at REAL NOT NULL,
                    elapsed_ms INTEGER,
                    status_code TEXT,
                    meta_json TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_beta_funnel_occurred ON beta_funnel_events(occurred_at)"
            )

    SQLiteStoreRegistry.initialize(
        target,
        "beta_funnel",
        1,
        initialize,
        legacy=(target.parent / "settings/beta_funnel_telemetry.sqlite3")
        if db_path is None
        else None,
        tables=("beta_funnel_events",),
    )
    conn = sqlite3.connect(target, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def sanitize_event_meta(raw_meta: dict[str, Any] | None) -> dict[str, Any]:
    """Keep strictly allowlisted enum/bool/int fields; strip everything else."""
    if not isinstance(raw_meta, dict):
        return {}
    clean: dict[str, Any] = {}
    for key, value in raw_meta.items():
        if key in _SAFE_ENUM_VALUES and isinstance(value, str):
            norm = value.strip().lower()
            if norm in _SAFE_ENUM_VALUES[key]:
                clean[key] = norm
        elif key in _SAFE_BOOL_KEYS and isinstance(value, bool):
            clean[key] = value
        elif key in _SAFE_INT_LIMITS and isinstance(value, int) and not isinstance(value, bool):
            clean[key] = max(0, min(_SAFE_INT_LIMITS[key], value))
    return clean


def record_beta_event(
    event_name: str,
    *,
    elapsed_ms: int | None = None,
    status_code: str | None = None,
    meta: dict[str, Any] | None = None,
    occurred_at: float | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist one strictly sanitized local beta funnel milestone event."""
    name = (event_name or "").strip()
    if name not in ALLOWED_BETA_EVENTS:
        raise ValueError(f"Unsupported beta telemetry event: {event_name!r}")

    ts = float(occurred_at) if occurred_at is not None else time.time()
    clean_elapsed = (
        max(0, min(3_600_000, int(elapsed_ms)))
        if elapsed_ms is not None and not isinstance(elapsed_ms, bool)
        else None
    )
    clean_status = (
        status_code.strip().lower()
        if isinstance(status_code, str) and status_code.strip().lower() in ALLOWED_STATUS_CODES
        else None
    )
    clean_meta = sanitize_event_meta(meta)

    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO beta_funnel_events (event_name, occurred_at, elapsed_ms, status_code, meta_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, ts, clean_elapsed, clean_status, json.dumps(clean_meta, sort_keys=True)),
        )
        conn.commit()
        row_id = int(cur.lastrowid or 0)

    return {
        "id": row_id,
        "event_name": name,
        "occurred_at": ts,
        "elapsed_ms": clean_elapsed,
        "status_code": clean_status,
        "meta": clean_meta,
    }


def _utc_day(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def _utc_hour(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:00Z")


def build_beta_health_export(
    *,
    db_path: Path | None = None,
    ui_language: str = "zh",
    app_version: str = "unknown",
    active_provider: str = "none",
    now_ts: float | None = None,
) -> dict[str, Any]:
    """Build a redacted, user-auditable Beta Health JSON snapshot."""
    now = float(now_ts) if now_ts is not None else time.time()
    safe_lang = "zh" if str(ui_language or "zh").lower().startswith("zh") else "en"
    norm_provider = str(active_provider or "none").strip().lower()
    if norm_provider not in _SAFE_ENUM_VALUES["provider"]:
        norm_provider = "custom" if norm_provider else "none"

    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT event_name, occurred_at, elapsed_ms, status_code, meta_json
            FROM beta_funnel_events
            ORDER BY occurred_at ASC, id ASC
            """
        ).fetchall()

    event_counts: dict[str, int] = {}
    first_seen_at: dict[str, float] = {}
    active_days: set[str] = set()
    recent_events: list[dict[str, Any]] = []

    first_ts: float | None = float(rows[0]["occurred_at"]) if rows else None

    turn_llm_calls_samples: list[int] = []
    ttft_ms_samples: list[int] = []
    cost_cny_cents_total = 0
    cost_samples = 0

    for row in rows:
        name = str(row["event_name"])
        ts = float(row["occurred_at"])
        event_counts[name] = event_counts.get(name, 0) + 1
        if name not in first_seen_at:
            first_seen_at[name] = ts
        active_days.add(_utc_day(ts))
        try:
            row_meta = sanitize_event_meta(json.loads(str(row["meta_json"] or "{}")))
        except (ValueError, TypeError):
            row_meta = {}
        if "turn_llm_calls" in row_meta:
            turn_llm_calls_samples.append(int(row_meta["turn_llm_calls"]))
        if "ttft_ms" in row_meta:
            ttft_ms_samples.append(int(row_meta["ttft_ms"]))
        if "estimated_cost_cny_cents" in row_meta:
            cost_cny_cents_total += int(row_meta["estimated_cost_cny_cents"])
            cost_samples += 1

    for row in rows[-100:]:
        ts = float(row["occurred_at"])
        day_offset = max(0, int((ts - first_ts) // 86400)) if first_ts is not None else 0
        try:
            meta = sanitize_event_meta(json.loads(str(row["meta_json"] or "{}")))
        except (ValueError, TypeError):
            meta = {}
        recent_events.append(
            {
                "event_name": str(row["event_name"]),
                "utc_hour": _utc_hour(ts),
                "day_offset": day_offset,
                "elapsed_ms": row["elapsed_ms"],
                "status_code": row["status_code"],
                "meta": meta,
            }
        )

    launch_anchor = first_seen_at.get("app_first_launch", first_ts)
    install_age_days = (
        max(0, int((now - launch_anchor) // 86400)) if launch_anchor is not None else 0
    )

    day_offsets_hit: set[int] = set()
    if launch_anchor is not None:
        for row in rows:
            offset = max(0, int((float(row["occurred_at"]) - launch_anchor) // 86400))
            day_offsets_hit.add(offset)

    buckets_hit = [
        label for label, min_day in _RETENTION_CHECKPOINTS if any(d >= min_day for d in day_offsets_hit)
    ]

    def _seconds_from_launch(event_key: str) -> int | None:
        if launch_anchor is None or event_key not in first_seen_at:
            return None
        return max(0, int(round(first_seen_at[event_key] - launch_anchor)))

    def _median_int(values: list[int]) -> int | None:
        if not values:
            return None
        ordered = sorted(values)
        mid = len(ordered) // 2
        if len(ordered) % 2 == 1:
            return int(ordered[mid])
        return int(round((ordered[mid - 1] + ordered[mid]) / 2.0))

    grounded_turns = event_counts.get("grounded_qa_turn", 0)
    # M11: Enforce strict 24-hour (86,400s) Day-0 window for true D0 activation whenever launch_anchor exists.
    def _hit_within_d0(event_name: str) -> bool:
        ts = first_seen_at.get(event_name)
        if ts is None:
            return False
        if launch_anchor is None:
            return True
        return (ts - launch_anchor) <= 86400.0

    d0_activated = bool(
        (_hit_within_d0("first_material_imported") or _hit_within_d0("sample_pack_installed"))
        and (
            _hit_within_d0("first_grounded_qa_completed")
            or _hit_within_d0("first_review_completed")
            or (grounded_turns >= 3 and _hit_within_d0("grounded_qa_turn"))
        )
    )
    avg_turn_llm_calls = (
        round(sum(turn_llm_calls_samples) / len(turn_llm_calls_samples), 2)
        if turn_llm_calls_samples
        else None
    )
    p50_ttft_ms = _median_int(ttft_ms_samples)
    # Extrapolate observed daily BYOK spend to a 30-day study month ONLY when
    # real cost samples exist; otherwise stay None (Zero Synthetic Lies).
    if cost_samples > 0:
        span_days = max(1, min(30, max(install_age_days + 1, len(active_days))))
        estimated_monthly_cost_cny: float | None = round(
            (cost_cny_cents_total / 100.0) * (30.0 / span_days), 2
        )
    else:
        estimated_monthly_cost_cny = None

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": _utc_hour(now),
        "privacy_attestation": {
            "contains_chat_content": False,
            "contains_document_content": False,
            "contains_filenames": False,
            "contains_api_keys": False,
            "network_auto_upload": False,
        },
        "environment": {
            "os": platform.system().lower(),
            "python_minor": f"{sys.version_info.major}.{sys.version_info.minor}",
            "app_version": str(app_version or "unknown")[:32],
            "ui_language": safe_lang,
            "active_provider": norm_provider,
            "install_age_days": install_age_days,
            "first_active_date_utc": _utc_day(launch_anchor) if launch_anchor is not None else None,
        },
        "funnel_milestones": {
            "launched": launch_anchor is not None,
            "onboarding_selected": "onboarding_mode_selected" in first_seen_at,
            "key_verified": "key_verified" in first_seen_at,
            "ollama_local_verified": "ollama_local_verified" in first_seen_at,
            "sample_pack_installed": "sample_pack_installed" in first_seen_at,
            "first_material_imported": "first_material_imported" in first_seen_at,
            "first_grounded_qa_completed": "first_grounded_qa_completed" in first_seen_at,
            "grounded_qa_turns": grounded_turns,
            "d0_activated": d0_activated,
            "first_card_created": "first_card_created" in first_seen_at,
            "first_review_completed": "first_review_completed" in first_seen_at,
            "pocket_synced": "pocket_sync_completed" in first_seen_at,
            "seconds_to_key_verified": _seconds_from_launch("key_verified"),
            "seconds_to_sample_pack": _seconds_from_launch("sample_pack_installed"),
            "seconds_to_first_review": _seconds_from_launch("first_review_completed"),
        },
        "m4_quality_metrics": {
            "avg_turn_llm_calls": avg_turn_llm_calls,
            "p50_ttft_ms": p50_ttft_ms,
            "estimated_monthly_cost_cny": estimated_monthly_cost_cny,
            "formula_self_healed_pages": event_counts.get("formula_self_healed", 0),
            "socratic_sessions_completed": event_counts.get("socratic_session_completed", 0),
        },
        "retention_summary": {
            "total_events": len(rows),
            "active_days_count": len(active_days),
            "day_buckets_hit": buckets_hit,
            "retained_d7": any(d >= 7 for d in day_offsets_hit),
            "retained_d14": any(d >= 14 for d in day_offsets_hit),
        },
        "event_counts": event_counts,
        "recent_events": recent_events,
    }


def evaluate_beta_cohort_gates(
    exports: Sequence[dict[str, Any]],
    *,
    nps_score: float | None = None,
    min_cohort_size: int = 50,
    target_d0_activation: float = 0.65,
    target_d7_retention: float = 0.25,
    target_d14_retention: float = 0.18,
    max_avg_monthly_cost_cny: float = 15.0,
    target_nps: float = 40.0,
) -> dict[str, Any]:
    """Objective M4 WP-16 / RL-6 release-gate evaluator for 14-day human beta exports.

    WP-17 (Voice Feynman / Bidirectional Sync Bridges / Native iPadOS) stays
    strictly locked (``wp17_unlocked=False``) until a real human cohort of at
    least ``min_cohort_size`` valid health exports clears every single gate.
    """
    raw_valid: list[dict[str, Any]] = [
        item
        for item in exports
        if isinstance(item, dict)
        and str(item.get("schema_version") or "") in SUPPORTED_SCHEMA_VERSIONS
        and isinstance(item.get("funnel_milestones"), dict)
        and isinstance(item.get("retention_summary"), dict)
    ]
    # M11: Deduplicate repeated exports from the same anonymous participant_id / install_id, keeping the latest snapshot.
    deduped_by_pid: dict[str, dict[str, Any]] = {}
    anonymous_unkeyed: list[dict[str, Any]] = []
    for item in raw_valid:
        pid = str(
            item.get("participant_id")
            or (item.get("environment") or {}).get("install_id")
            or ""
        ).strip()
        if not pid:
            anonymous_unkeyed.append(item)
            continue
        prev = deduped_by_pid.get(pid)
        if prev is None or str(item.get("generated_at_utc") or "") >= str(prev.get("generated_at_utc") or ""):
            deduped_by_pid[pid] = item
    valid_exports: list[dict[str, Any]] = [*deduped_by_pid.values(), *anonymous_unkeyed]
    cohort_size = len(valid_exports)

    activated_count = 0
    eligible_d7 = 0
    retained_d7 = 0
    eligible_d14 = 0
    retained_d14 = 0
    monthly_costs: list[float] = []
    ttft_values: list[int] = []
    llm_call_values: list[float] = []

    for exp in valid_exports:
        milestones = exp.get("funnel_milestones") or {}
        retention = exp.get("retention_summary") or {}
        env = exp.get("environment") or {}
        quality = exp.get("m4_quality_metrics") or {}
        install_age = int(env.get("install_age_days") or 0)

        is_activated = bool(milestones.get("d0_activated")) or (
            bool(milestones.get("first_material_imported") or milestones.get("sample_pack_installed"))
            and bool(milestones.get("first_review_completed") or milestones.get("first_grounded_qa_completed"))
        )
        if is_activated:
            activated_count += 1

        r7 = bool(retention.get("retained_d7"))
        if install_age >= 7 or r7:
            eligible_d7 += 1
            if r7:
                retained_d7 += 1

        r14 = bool(retention.get("retained_d14"))
        if install_age >= 14 or r14:
            eligible_d14 += 1
            if r14:
                retained_d14 += 1

        cost = quality.get("estimated_monthly_cost_cny")
        if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0:
            monthly_costs.append(float(cost))
        ttft = quality.get("p50_ttft_ms")
        if isinstance(ttft, int) and not isinstance(ttft, bool) and ttft >= 0:
            ttft_values.append(ttft)
        calls = quality.get("avg_turn_llm_calls")
        if isinstance(calls, (int, float)) and not isinstance(calls, bool) and calls >= 0:
            llm_call_values.append(float(calls))

    d0_rate = round(activated_count / cohort_size, 4) if cohort_size else None
    d7_rate = round(retained_d7 / eligible_d7, 4) if eligible_d7 else None
    d14_rate = round(retained_d14 / eligible_d14, 4) if eligible_d14 else None
    avg_monthly_cost = round(sum(monthly_costs) / len(monthly_costs), 2) if monthly_costs else None
    avg_turn_calls = round(sum(llm_call_values) / len(llm_call_values), 2) if llm_call_values else None
    median_ttft = (
        sorted(ttft_values)[len(ttft_values) // 2] if ttft_values else None
    )

    gates: dict[str, dict[str, Any]] = {
        "cohort_size": {
            "actual": cohort_size,
            "threshold": min_cohort_size,
            "passed": cohort_size >= min_cohort_size,
            "status": "pass" if cohort_size >= min_cohort_size else "insufficient_cohort",
        },
        "d0_activation_rate": {
            "actual": d0_rate,
            "threshold": target_d0_activation,
            "passed": d0_rate is not None and d0_rate >= target_d0_activation,
            "status": (
                "pending_data"
                if d0_rate is None
                else ("pass" if d0_rate >= target_d0_activation else "fail")
            ),
        },
        "d7_retention_rate": {
            "actual": d7_rate,
            "eligible": eligible_d7,
            "threshold": target_d7_retention,
            "passed": eligible_d7 > 0 and d7_rate is not None and d7_rate >= target_d7_retention,
            "status": (
                "pending_d7_window"
                if eligible_d7 == 0
                else ("pass" if (d7_rate or 0.0) >= target_d7_retention else "fail")
            ),
        },
        "d14_retention_rate": {
            "actual": d14_rate,
            "eligible": eligible_d14,
            "threshold": target_d14_retention,
            "passed": eligible_d14 > 0 and d14_rate is not None and d14_rate >= target_d14_retention,
            "status": (
                "pending_d14_window"
                if eligible_d14 == 0
                else ("pass" if (d14_rate or 0.0) >= target_d14_retention else "fail")
            ),
        },
        "avg_monthly_cost_cny": {
            "actual": avg_monthly_cost,
            "samples": len(monthly_costs),
            "threshold": max_avg_monthly_cost_cny,
            "passed": avg_monthly_cost is not None and avg_monthly_cost <= max_avg_monthly_cost_cny,
            "status": (
                "pending_cost_data"
                if avg_monthly_cost is None
                else ("pass" if avg_monthly_cost <= max_avg_monthly_cost_cny else "fail")
            ),
        },
        "nps_score": {
            "actual": round(float(nps_score), 1) if nps_score is not None else None,
            "threshold": target_nps,
            "passed": nps_score is not None and float(nps_score) >= target_nps,
            "status": (
                "pending_nps_survey"
                if nps_score is None
                else ("pass" if float(nps_score) >= target_nps else "fail")
            ),
        },
    }

    all_passed = all(g["passed"] for g in gates.values())
    if cohort_size < min_cohort_size:
        overall_status = "insufficient_cohort"
    elif all_passed:
        overall_status = "go_wp17_unlocked"
    else:
        overall_status = "no_go_gate_failed"

    return {
        "schema_version": SCHEMA_VERSION,
        "status": overall_status,
        "wp17_unlocked": all_passed,
        "cohort_size": cohort_size,
        "eligible_d7_count": eligible_d7,
        "eligible_d14_count": eligible_d14,
        "observability": {
            "avg_turn_llm_calls": avg_turn_calls,
            "cohort_median_ttft_ms": median_ttft,
        },
        "gates": gates,
    }


def clear_beta_telemetry(*, db_path: Path | None = None) -> int:
    """Erase all locally stored beta funnel events and return rows deleted."""
    with _connect(db_path) as conn:
        cur = conn.execute("DELETE FROM beta_funnel_events")
        conn.commit()
        return int(cur.rowcount or 0)
