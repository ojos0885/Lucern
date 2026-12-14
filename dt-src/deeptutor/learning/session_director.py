"""Single-Authority Session Director with 3-stage countdown morphing & 4-act rhythm (Headless Core).

Persists daily plans and item run telemetry inside ``mastery.sqlite3`` (``LearningStore().db_path``)
under ``SQLiteStoreRegistry`` feature ``"session_director"`` version ``1`` (zero new SQLite files).

Honest Mastery & Anti-Dopamine guarantees:
- ``final_insulation`` (``<= 7`` days to exam) hard-locks ``new_kc_quota = 0`` and ``cram_only = True``,
  with zero ``3s Speed Bonus`` or punitive countdowns.
- ``synthesis_boss`` (``8..21`` days) clamps ``desired_retention`` in ``[0.80, 0.90]`` (default ``0.85``)
  and filters boss problems via D-08 (``all(track in kc.kaoyan_tracks for kid in fused_sub_kc_ids)``).
- ``launch_href`` always emits ``/learning/mastery/{path_id}/sessions?kc=...&stage=...&director=...&item=...``
  (never ``/sessions/new`` or ``/sessions/study``).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import sqlite3
import time
from typing import Any, Literal, Sequence
from urllib.parse import quote
import uuid

from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry
from deeptutor.learning.duration_calibrator import (
    calibrate_minutes,
    compute_duration_calibration,
)
from deeptutor.learning.models import LearnerProfile, LearningProgress
from deeptutor.learning.pacing import (
    AntiBurnoutRescheduler,
    collect_due_cards_from_progress,
    derive_kst_frontier_from_progress,
)
from deeptutor.learning.policy import is_kp_folded
from deeptutor.learning.storage import LearningStore
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

StagePhase = Literal["foundation_advance", "synthesis_boss", "final_insulation"]
DirectorStrategy = Literal["probe_first", "teach_first"]
DirectorStatus = Literal["planned", "active", "compressed", "wrapped_early", "completed"]
DirectorItemKind = Literal[
    "m0_warmup",
    "new_kc",
    "interleave_review",
    "boss_fusion",
    "final_cram",
]
DirectorItemStage = Literal["learn", "practice", "review"]
DirectorQuadrant = Literal["Q1_goldmine", "Q2_guard", "Q3_defer", "Q4_ballast", "core_new"]
DirectorItemOutcome = Literal["pending", "in_progress", "completed", "skipped", "deferred"]

SESSION_DIRECTOR_SCHEMA_VERSION = 1

SESSION_DIRECTOR_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS director_daily_sessions (
    director_session_id   TEXT PRIMARY KEY,
    user_id               TEXT NOT NULL DEFAULT 'local',
    workspace_id          TEXT NOT NULL DEFAULT 'default',
    path_id               TEXT NOT NULL,
    subject_id            TEXT NOT NULL,
    iso_date              TEXT NOT NULL,
    stage_phase           TEXT NOT NULL
                          CHECK (stage_phase IN ('foundation_advance', 'synthesis_boss', 'final_insulation')),
    strategy              TEXT NOT NULL
                          CHECK (strategy IN ('probe_first', 'teach_first')),
    status                TEXT NOT NULL
                          CHECK (status IN ('planned', 'active', 'compressed', 'wrapped_early', 'completed')),
    budget_minutes        INTEGER NOT NULL,
    calibrated_multiplier REAL NOT NULL,
    new_kc_quota          INTEGER NOT NULL,
    cram_only             INTEGER NOT NULL CHECK (cram_only IN (0, 1)),
    plan_json             TEXT NOT NULL,
    created_at            REAL NOT NULL,
    updated_at            REAL NOT NULL,
    started_at            REAL,
    completed_at          REAL,
    UNIQUE (user_id, workspace_id, path_id, iso_date)
);

CREATE TABLE IF NOT EXISTS director_item_runs (
    run_id                TEXT PRIMARY KEY,
    director_session_id   TEXT NOT NULL,
    item_id               TEXT NOT NULL,
    user_id               TEXT NOT NULL DEFAULT 'local',
    workspace_id          TEXT NOT NULL DEFAULT 'default',
    path_id               TEXT NOT NULL,
    subject_id            TEXT NOT NULL,
    kc_id                 TEXT NOT NULL,
    item_kind             TEXT NOT NULL
                          CHECK (item_kind IN ('m0_warmup', 'new_kc', 'interleave_review', 'boss_fusion', 'final_cram')),
    stage                 TEXT NOT NULL
                          CHECK (stage IN ('learn', 'practice', 'review')),
    quadrant              TEXT
                          CHECK (quadrant IS NULL OR quadrant IN ('Q1_goldmine', 'Q2_guard', 'Q3_defer', 'Q4_ballast', 'core_new')),
    roi_score             REAL NOT NULL,
    est_minutes           INTEGER NOT NULL,
    calibrated_minutes    INTEGER NOT NULL,
    actual_active_sec     REAL NOT NULL DEFAULT 0.0,
    outcome               TEXT NOT NULL
                          CHECK (outcome IN ('pending', 'in_progress', 'completed', 'skipped', 'deferred')),
    created_at            REAL NOT NULL,
    updated_at            REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_director_runs_calib
    ON director_item_runs (user_id, workspace_id, subject_id, item_kind, outcome, created_at);
"""


def _resolve_scope_keys(
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> tuple[str, str]:
    try:
        from deeptutor.services.cognition.identity import scope_keys

        uid, ws = scope_keys(user_id, workspace_id)
        return str(uid or "local"), str(ws or "default")
    except Exception:
        return str(user_id or "local"), str(workspace_id or "default")


def ensure_session_director_schema(db_path: Path | str) -> Path:
    """Register and initialize the ``session_director`` v1 schema inside ``mastery.sqlite3``."""
    resolved = Path(db_path)

    def _init_schema() -> None:
        resolved.parent.mkdir(parents=True, exist_ok=True)
        with open_sqlite(resolved) as conn:
            conn.executescript(SESSION_DIRECTOR_SCHEMA_SQL)

    SQLiteStoreRegistry.initialize(
        resolved,
        "session_director",
        SESSION_DIRECTOR_SCHEMA_VERSION,
        _init_schema,
    )
    return resolved


def build_director_launch_href(
    path_id: str,
    *,
    kc_id: str,
    stage: DirectorItemStage,
    director_session_id: str,
    item_id: str,
    boss_id: str | None = None,
    step0: bool = False,
) -> str:
    """Build the canonical D-18 session URL (never ``/sessions/new`` or ``/sessions/study``)."""
    safe_pid = quote(str(path_id or "").strip(), safe="")
    safe_kc = quote(str(kc_id or "").strip(), safe="")
    safe_dir = quote(str(director_session_id or "").strip(), safe="")
    safe_item = quote(str(item_id or "").strip(), safe="")
    href = (
        f"/learning/mastery/{safe_pid}/sessions"
        f"?kc={safe_kc}&stage={stage}&director={safe_dir}&item={safe_item}"
    )
    if boss_id:
        href += f"&boss={quote(str(boss_id).strip(), safe='')}"
    if step0:
        href += "&step0=1"
    return href


def _clamp_safe_dr(raw_dr: float | None, *, default: float = 0.85) -> float:
    val = float(default if raw_dr is None else raw_dr)
    return round(min(0.90, max(0.80, val)), 3)


def resolve_stage_morph(
    days_to_exam: int | None,
    *,
    base_desired_retention: float | None = None,
    budget_minutes: int = 40,
) -> dict[str, Any]:
    """Compute 3-stage countdown morphing policy (`foundation_advance`, `synthesis_boss`, `final_insulation`)."""
    if days_to_exam is not None and days_to_exam <= 7:
        return {
            "stage_phase": "final_insulation",
            "cram_only": True,
            "new_kc_quota": 0,
            "desired_retention": _clamp_safe_dr(base_desired_retention, default=0.85),
            "speed_bonus_enabled": False,
        }
    if days_to_exam is not None and 8 <= days_to_exam <= 21:
        return {
            "stage_phase": "synthesis_boss",
            "cram_only": False,
            "new_kc_quota": 1 if budget_minutes >= 25 else 0,
            "desired_retention": _clamp_safe_dr(base_desired_retention, default=0.85),
            "speed_bonus_enabled": False,
        }
    quota = 3 if budget_minutes >= 60 else (2 if budget_minutes >= 30 else 1)
    dr_val = (
        round(min(0.90, max(0.75, float(base_desired_retention))), 3)
        if base_desired_retention is not None
        else 0.85
    )
    return {
        "stage_phase": "foundation_advance",
        "cram_only": False,
        "new_kc_quota": quota,
        "desired_retention": dr_val,
        "speed_bonus_enabled": False,
    }


def select_synthesis_boss_problems(
    subject_id: str,
    *,
    unit_ids: Sequence[str] | None = None,
    kaoyan_track: str | None = None,
    registry: AtlasRegistry | None = None,
    limit: int = 2,
) -> list[dict[str, Any]]:
    """Select multi-KC synthesis boss problems enforcing D-08 track filtering.

    Primary filter when ``kaoyan_track`` is ``M1``/``M2``/``M3``:
    ``all(track in atlas.get_kc(kid).kaoyan_tracks for kid in row["fused_sub_kc_ids"])``.
    Ensures ``u_linalg``/``u_prob`` rows with ``kaoyan_track=None`` still match their valid
    tracks while ``"M2"`` excludes ``u_prob`` (whose KCs lack ``"M2"``).
    """
    clean_sid = str(subject_id or "").strip()
    if not clean_sid:
        return []

    reg = registry or get_atlas_registry()
    raw_track = str(kaoyan_track or "").strip().upper()
    norm_track = raw_track if raw_track in {"M1", "M2", "M3"} else None

    candidate_units: list[str] = [str(u).strip() for u in (unit_ids or ()) if str(u).strip()]
    if not candidate_units:
        v2_plan = reg.get_v2_plan(clean_sid)
        if v2_plan is not None:
            candidate_units = [u.unit_id for u in v2_plan.units]
        else:
            subj = reg.get_subject_or_none(clean_sid)
            if subj is not None:
                candidate_units = [m.module_id for m in subj.modules]

    matched: list[tuple[int, dict[str, Any]]] = []
    for uid in candidate_units:
        rows = offline_tutor_store.get_unit_boss_problems(clean_sid, uid)
        for row in rows:
            if not isinstance(row, dict):
                continue
            fused = [str(k).strip() for k in (row.get("fused_sub_kc_ids") or ()) if str(k).strip()]
            if not fused:
                continue
            if norm_track is not None:
                all_match = True
                for kid in fused:
                    kc_spec = reg.get_kc_or_none(kid)
                    if kc_spec is None or norm_track not in (kc_spec.kaoyan_tracks or ()):
                        all_match = False
                        break
                if not all_match:
                    continue
                row_track = str(row.get("kaoyan_track") or "").strip().upper() or None
                pref_rank = 0 if row_track in (None, norm_track) else 1
            else:
                pref_rank = 0
            matched.append((pref_rank, row))

    matched.sort(key=lambda pair: (pair[0], str(pair[1].get("boss_id") or "")))
    return [row for _, row in matched[: max(0, int(limit))]]


def _resolve_subject_id(progress: LearningProgress) -> str:
    sid = str(progress.atlas_subject_id or "").strip()
    if sid and sid != "general":
        return sid
    for mod in progress.modules:
        if mod.id == "M0" or mod.id.endswith(".m0") or mod.order == 0:
            continue
        for kp in mod.knowledge_points:
            cand = str(getattr(kp, "subject_id", "") or "").strip()
            if cand:
                return cand
    return sid or "general"


def _resolve_days_to_exam(
    progress: LearningProgress,
    *,
    ref_today: date,
) -> int | None:
    profile = progress.learner_profile
    raw_date = str(getattr(profile, "target_exam_date", None) or "").strip() if profile else ""
    if not raw_date:
        try:
            from deeptutor.services.practice.scheduler import load_study_target

            subj_id = _resolve_subject_id(progress)
            st = load_study_target(subject_id=subj_id if subj_id != "general" else None)
            raw_date = str(st.get("exam_date") or "").strip()
        except Exception:
            raw_date = ""
    if not raw_date:
        return None
    try:
        exam_d = date.fromisoformat(raw_date[:10])
        return max(0, (exam_d - ref_today).days)
    except ValueError:
        return None


def _kc_display_titles(
    progress: LearningProgress,
    reg: AtlasRegistry,
) -> dict[str, tuple[str, str, int]]:
    titles: dict[str, tuple[str, str, int]] = {}
    for mod in progress.modules:
        for kp in mod.knowledge_points:
            kid = kp.atlas_kc_id or kp.id
            est_m = max(5, int(getattr(kp, "est_minutes", 8) or 8))
            name_zh = str(kp.name or kid).strip()
            titles[kid] = (name_zh, name_zh, est_m)
    subj_id = _resolve_subject_id(progress)
    if subj_id and subj_id != "general":
        try:
            for kc in reg.iter_subject_kcs(subj_id):
                est_m = max(5, int(kc.est_minutes or 8))
                name_zh = str(kc.name_zh or kc.atlas_kc_id).strip()
                titles[kc.atlas_kc_id] = (name_zh, name_zh, est_m)
        except Exception:
            pass
    return titles


def _make_item_payload(
    *,
    path_id: str,
    director_session_id: str,
    order_index: int,
    kc_id: str,
    title_zh: str,
    title_en: str,
    item_kind: DirectorItemKind,
    stage: DirectorItemStage,
    quadrant: DirectorQuadrant,
    roi_score: float,
    est_minutes: int,
    calibrated_multiplier: float,
    boss_id: str | None = None,
    step0: bool = False,
    item_id: str | None = None,
) -> dict[str, Any]:
    iid = item_id or f"dir_item_{order_index}_{uuid.uuid4().hex[:8]}"
    clean_est = max(1, int(est_minutes))
    cal_min = calibrate_minutes(clean_est, calibrated_multiplier)
    return {
        "item_id": iid,
        "order_index": order_index,
        "kc_id": kc_id,
        "boss_id": boss_id,
        "title_zh": title_zh or kc_id,
        "title_en": title_en or title_zh or kc_id,
        "item_kind": item_kind,
        "stage": stage,
        "quadrant": quadrant,
        "roi_score": round(float(roi_score), 4),
        "est_minutes": clean_est,
        "calibrated_minutes": cal_min,
        "outcome": "pending",
        "actual_active_sec": 0.0,
        "launch_href": build_director_launch_href(
            path_id,
            kc_id=kc_id,
            stage=stage,
            director_session_id=director_session_id,
            item_id=iid,
            boss_id=boss_id,
            step0=step0,
        ),
    }


def _persist_director_session(
    db_path: Path,
    *,
    uid: str,
    ws: str,
    plan: dict[str, Any],
    ts: float,
) -> None:
    ensure_session_director_schema(db_path)
    dsid = str(plan["director_session_id"])
    pid = str(plan["path_id"])
    sid = str(plan["subject_id"])
    plan_str = json.dumps(plan, ensure_ascii=False)

    with open_sqlite(db_path, timeout=15.0) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            existing = conn.execute(
                "SELECT created_at, started_at, completed_at FROM director_daily_sessions WHERE director_session_id = ?",
                (dsid,),
            ).fetchone()
            created_at = float(existing[0]) if existing else ts
            started_at = existing[1] if existing else plan.get("started_at")
            completed_at = existing[2] if existing else plan.get("completed_at")
            if plan.get("started_at") is not None:
                started_at = plan["started_at"]
            if plan.get("completed_at") is not None:
                completed_at = plan["completed_at"]

            conn.execute(
                """
                INSERT INTO director_daily_sessions (
                    director_session_id, user_id, workspace_id, path_id, subject_id,
                    iso_date, stage_phase, strategy, status, budget_minutes,
                    calibrated_multiplier, new_kc_quota, cram_only, plan_json,
                    created_at, updated_at, started_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, workspace_id, path_id, iso_date) DO UPDATE SET
                    director_session_id = excluded.director_session_id,
                    subject_id = excluded.subject_id,
                    stage_phase = excluded.stage_phase,
                    strategy = excluded.strategy,
                    status = excluded.status,
                    budget_minutes = excluded.budget_minutes,
                    calibrated_multiplier = excluded.calibrated_multiplier,
                    new_kc_quota = excluded.new_kc_quota,
                    cram_only = excluded.cram_only,
                    plan_json = excluded.plan_json,
                    updated_at = excluded.updated_at,
                    started_at = COALESCE(excluded.started_at, director_daily_sessions.started_at),
                    completed_at = COALESCE(excluded.completed_at, director_daily_sessions.completed_at)
                """,
                (
                    dsid,
                    uid,
                    ws,
                    pid,
                    sid,
                    str(plan["iso_date"]),
                    str(plan["stage_phase"]),
                    str(plan["strategy"]),
                    str(plan["status"]),
                    int(plan["budget_minutes"]),
                    float(plan["calibrated_multiplier"]),
                    int(plan["new_kc_quota"]),
                    1 if plan["cram_only"] else 0,
                    plan_str,
                    created_at,
                    ts,
                    started_at,
                    completed_at,
                ),
            )
            conn.execute(
                "DELETE FROM director_item_runs WHERE director_session_id = ?",
                (dsid,),
            )
            for item in plan.get("items") or ():
                run_id = f"run_{dsid}_{item['item_id']}"
                conn.execute(
                    """
                    INSERT INTO director_item_runs (
                        run_id, director_session_id, item_id, user_id, workspace_id,
                        path_id, subject_id, kc_id, item_kind, stage, quadrant,
                        roi_score, est_minutes, calibrated_minutes, actual_active_sec,
                        outcome, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        dsid,
                        str(item["item_id"]),
                        uid,
                        ws,
                        pid,
                        sid,
                        str(item["kc_id"]),
                        str(item["item_kind"]),
                        str(item["stage"]),
                        item.get("quadrant"),
                        float(item.get("roi_score") or 0.0),
                        int(item.get("est_minutes") or 5),
                        int(item.get("calibrated_minutes") or 5),
                        float(item.get("actual_active_sec") or 0.0),
                        str(item.get("outcome") or "pending"),
                        created_at,
                        ts,
                    ),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def _load_director_session_row(
    db_path: Path,
    director_session_id: str,
    *,
    uid: str,
    ws: str,
) -> dict[str, Any]:
    ensure_session_director_schema(db_path)
    with open_sqlite(db_path, timeout=10.0, row_factory=sqlite3.Row) as conn:
        row = conn.execute(
            """
            SELECT plan_json FROM director_daily_sessions
            WHERE director_session_id = ? AND user_id = ? AND workspace_id = ?
            """,
            (str(director_session_id), uid, ws),
        ).fetchone()
    if row is None:
        raise KeyError(f"Director session not found: {director_session_id!r}")
    return json.loads(row["plan_json"])


def _strip_internal_plan_fields(plan: dict[str, Any]) -> dict[str, Any]:
    """Return a clean copy matching ``DirectorDailyPlanPayload`` (strict extra='forbid')."""
    items_out = []
    for item in plan.get("items") or ():
        items_out.append(
            {
                "item_id": item["item_id"],
                "order_index": int(item["order_index"]),
                "kc_id": item["kc_id"],
                "boss_id": item.get("boss_id"),
                "title_zh": item["title_zh"],
                "title_en": item.get("title_en") or item["title_zh"],
                "item_kind": item["item_kind"],
                "stage": item["stage"],
                "quadrant": item["quadrant"],
                "roi_score": float(item.get("roi_score") or 0.0),
                "est_minutes": int(item["est_minutes"]),
                "calibrated_minutes": int(item["calibrated_minutes"]),
                "outcome": item["outcome"],
                "launch_href": item["launch_href"],
            }
        )
    return {
        "director_session_id": plan["director_session_id"],
        "path_id": plan["path_id"],
        "subject_id": plan["subject_id"],
        "iso_date": plan["iso_date"],
        "stage_phase": plan["stage_phase"],
        "days_to_exam": plan.get("days_to_exam"),
        "cram_only": bool(plan["cram_only"]),
        "new_kc_quota": int(plan["new_kc_quota"]),
        "desired_retention": float(plan["desired_retention"]),
        "strategy": plan["strategy"],
        "kaoyan_track": plan.get("kaoyan_track"),
        "budget_minutes": int(plan["budget_minutes"]),
        "calibrated_multiplier": float(plan["calibrated_multiplier"]),
        "calibration_sample_count": int(plan["calibration_sample_count"]),
        "status": plan["status"],
        "compressed_from_minutes": plan.get("compressed_from_minutes"),
        "compress_notice_zh": str(plan.get("compress_notice_zh") or ""),
        "compress_notice_en": str(plan.get("compress_notice_en") or ""),
        "items": items_out,
    }


def _build_recap_30s(plan: dict[str, Any]) -> dict[str, Any]:
    items = plan.get("items") or []
    completed = [it for it in items if it.get("outcome") == "completed"]
    skipped = [it for it in items if it.get("outcome") == "skipped"]
    deferred = [it for it in items if it.get("outcome") == "deferred"]
    total_sec = sum(float(it.get("actual_active_sec") or 0.0) for it in items)
    total_min = round(total_sec / 60.0, 2)
    mastered_kcs = [str(it["kc_id"]) for it in completed]
    deferred_kcs = [str(it["kc_id"]) for it in deferred]
    c_cnt = len(completed)
    s_cnt = len(skipped)
    d_cnt = len(deferred)
    path_id = str(plan["path_id"])
    return {
        "completed_count": c_cnt,
        "skipped_count": s_cnt,
        "deferred_count": d_cnt,
        "total_active_minutes": total_min,
        "mastered_kcs": mastered_kcs,
        "deferred_kcs": deferred_kcs,
        "summary_zh": (
            f"本次已完成 {c_cnt} 项学习任务（跳过 {s_cnt} 项，顺延 {d_cnt} 项），"
            f"累计专注 {total_min:.1f} 分钟。未完成项已温和顺延，保持节奏即可。"
        ),
        "summary_en": (
            f"Completed {c_cnt} item(s) ({s_cnt} skipped, {d_cnt} deferred) "
            f"in {total_min:.1f} active minutes. Remaining items are gently deferred."
        ),
        "next_step_href": f"/learning/mastery/{quote(path_id, safe='')}?view=schedule",
    }


def _resolve_active_path(
    store: LearningStore,
    *,
    path_id: str | None = None,
    subject_id: str | None = None,
) -> LearningProgress | None:
    if path_id:
        return store.load(path_id)
    recent = store.list_recent_active_progress(limit=20)
    if not recent:
        return None
    clean_subj = str(subject_id or "").strip()
    if clean_subj:
        for prog in recent:
            if _resolve_subject_id(prog) == clean_subj:
                return prog
    return recent[0]


def get_or_create_today_plan(
    path_id: str | None = None,
    *,
    subject_id: str | None = None,
    budget_minutes: int | None = None,
    language: str = "zh",
    learning_store: LearningStore | None = None,
    registry: AtlasRegistry | None = None,
    practice_db_path: Path | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
    today: date | None = None,
    now: float | None = None,
    force_refresh: bool = False,
) -> dict[str, Any] | None:
    """Get or deterministically synthesize today's 4-act Session Director plan."""
    _ = language
    store = learning_store or LearningStore()
    reg = registry or get_atlas_registry()
    uid, ws = _resolve_scope_keys(user_id, workspace_id)
    ref_now = float(now) if now is not None else time.time()
    ref_today = today or datetime.fromtimestamp(ref_now, tz=timezone.utc).date()
    iso_date = ref_today.isoformat()

    progress = _resolve_active_path(store, path_id=path_id, subject_id=subject_id)
    if progress is None:
        if path_id:
            raise FileNotFoundError(f"Mastery path not found: {path_id!r}")
        return None

    resolved_pid = progress.book_id
    resolved_subj = _resolve_subject_id(progress)
    ensure_session_director_schema(store.db_path)

    def _is_cross_subject_kc(kid: str) -> bool:
        clean = str(kid or "").strip()
        if not clean or not resolved_subj or resolved_subj == "general":
            return False
        if "." in clean and not clean.startswith(f"{resolved_subj}."):
            return True
        kc_obj = reg.get_kc_or_none(clean)
        if kc_obj is not None and kc_obj.subject_id and kc_obj.subject_id != resolved_subj:
            return True
        return False

    active_detour_kcs: set[str] = set()
    for frame in getattr(progress, "detour_stack", None) or ():
        for attr in ("target_atlas_kc_id", "target_kc_id", "prereq_kc_id", "kc_id"):
            val = str(getattr(frame, attr, "") or "").strip()
            if val:
                active_detour_kcs.add(val)

    # Check existing persisted plan for today
    if not force_refresh:
        with open_sqlite(store.db_path, timeout=10.0, row_factory=sqlite3.Row) as conn:
            existing_row = conn.execute(
                """
                SELECT plan_json FROM director_daily_sessions
                WHERE user_id = ? AND workspace_id = ? AND path_id = ? AND iso_date = ?
                """,
                (uid, ws, resolved_pid, iso_date),
            ).fetchone()
        if existing_row is not None:
            existing_plan = json.loads(existing_row["plan_json"])
            has_stale_cross_subj_m0 = (
                existing_plan.get("status") == "planned"
                and any(
                    isinstance(it, dict)
                    and it.get("item_kind") == "m0_warmup"
                    and _is_cross_subject_kc(str(it.get("kc_id") or ""))
                    and str(it.get("kc_id") or "").strip() not in active_detour_kcs
                    for it in (existing_plan.get("items") or ())
                )
            )
            if (
                not has_stale_cross_subj_m0
                and (
                    budget_minutes is None
                    or int(budget_minutes) == int(existing_plan.get("budget_minutes") or 0)
                    or existing_plan.get("status") != "planned"
                )
            ):
                return _strip_internal_plan_fields(existing_plan)

    profile = progress.learner_profile or LearnerProfile()
    eff_budget = int(
        budget_minutes
        if budget_minutes is not None
        else max(15, int(profile.weekly_minutes_budget) // max(1, int(profile.study_days_per_week)))
    )
    eff_budget = max(10, min(240, eff_budget))

    cal_mult, cal_n = compute_duration_calibration(
        store.db_path,
        user_id=uid,
        workspace_id=ws,
        subject_id=resolved_subj,
        now=ref_now,
    )

    days_to_exam = _resolve_days_to_exam(progress, ref_today=ref_today)
    morph = resolve_stage_morph(
        days_to_exam,
        base_desired_retention=progress.desired_retention,
        budget_minutes=eff_budget,
    )
    stage_phase: StagePhase = morph["stage_phase"]
    cram_only: bool = bool(morph["cram_only"])
    new_kc_quota: int = int(morph["new_kc_quota"])
    desired_retention: float = float(morph["desired_retention"])
    strategy: DirectorStrategy = (
        "teach_first" if profile.teaching_strategy == "teach_first" else "probe_first"
    )
    kaoyan_track = profile.kaoyan_track

    # Optional exam heatmap overlay for ROI ordering
    kc_heat: dict[str, dict[str, Any]] = {}
    if resolved_subj and resolved_subj != "general":
        try:
            from deeptutor.services.exam_heatmap.roi_engine import compute_exam_overlay

            track_arg = kaoyan_track if kaoyan_track in {"M1", "M2", "M3"} else "M1"
            set_id = profile.active_exam_set_ids[0] if profile.active_exam_set_ids else None
            overlay = compute_exam_overlay(
                scope_kind="atlas_subject",
                scope_id=resolved_subj,
                path_id=resolved_pid,
                track=track_arg,  # type: ignore[arg-type]
                set_id=set_id,
                mode="blended" if set_id else "official_only",
                user_id=uid,
                workspace_id=ws,
                now=ref_now,
            )
            kc_heat = overlay.get("kc_heat") or {}
        except Exception:
            kc_heat = {}

    kst_state = derive_kst_frontier_from_progress(progress, registry=reg)
    due_cards = collect_due_cards_from_progress(
        progress, now=ref_now, practice_db_path=practice_db_path
    )
    titles = _kc_display_titles(progress, reg)

    def _title_and_min(kid: str, default_min: int = 8) -> tuple[str, str, int]:
        if kid in titles:
            return titles[kid]
        kc_obj = reg.get_kc_or_none(kid)
        if kc_obj is not None:
            return (
                str(kc_obj.name_zh or kid),
                str(kc_obj.name_zh or kid),
                max(5, int(kc_obj.est_minutes or default_min)),
            )
        return (kid, kid, default_min)

    def _roi_and_quadrant(kid: str, *, default_quad: DirectorQuadrant = "core_new", default_roi: float = 0.5) -> tuple[DirectorQuadrant, float]:
        h = kc_heat.get(kid)
        if isinstance(h, dict):
            q = str(h.get("quadrant") or default_quad)
            if q not in {"Q1_goldmine", "Q2_guard", "Q3_defer", "Q4_ballast", "core_new"}:
                q = default_quad
            return q, float(h.get("roi") or default_roi)  # type: ignore[return-value]
        return default_quad, default_roi

    dsid = f"dir_{uuid.uuid4().hex[:12]}"
    items: list[dict[str, Any]] = []
    used_minutes = 0
    seen_kcs: set[str] = set()

    def _add_item(
        *,
        kc_id: str,
        item_kind: DirectorItemKind,
        stage: DirectorItemStage,
        quadrant: DirectorQuadrant,
        roi_score: float,
        est_minutes: int,
        title_zh: str | None = None,
        title_en: str | None = None,
        boss_id: str | None = None,
        step0: bool = False,
    ) -> None:
        nonlocal used_minutes
        tz, te, default_m = _title_and_min(kc_id, default_min=est_minutes)
        payload = _make_item_payload(
            path_id=resolved_pid,
            director_session_id=dsid,
            order_index=len(items),
            kc_id=kc_id,
            title_zh=title_zh or tz,
            title_en=title_en or te,
            item_kind=item_kind,
            stage=stage,
            quadrant=quadrant,
            roi_score=roi_score,
            est_minutes=est_minutes or default_m,
            calibrated_multiplier=cal_mult,
            boss_id=boss_id,
            step0=step0,
        )
        items.append(payload)
        used_minutes += payload["est_minutes"]
        seen_kcs.add(kc_id)

    # Act 1: M0 Warmup — keep strictly same-subject unless the learner has an
    # explicit active cross-subject detour frame on `progress.detour_stack`.
    # Cross-subject prerequisites live in the on-demand M0 Micro-Patch drawer
    # instead of hijacking Act 1 (e.g., h_math leaking into u_calc today's plan).
    ordered_m0_gaps = [
        gap
        for gap in kst_state.m0_foundation_gaps
        if (not _is_cross_subject_kc(gap)) or (gap in active_detour_kcs)
    ]
    if ordered_m0_gaps and resolved_subj != "general":
        try:
            from deeptutor.learning.stem_placement import get_m0_legal_anchor_kc_ids

            curated_anchors = get_m0_legal_anchor_kc_ids(resolved_subj, registry=reg)
            if curated_anchors:
                rank_map = {aid: idx for idx, aid in enumerate(curated_anchors)}
                ordered_m0_gaps.sort(key=lambda kid: (0 if kid in rank_map else 1, rank_map.get(kid, 9999)))
        except Exception:
            pass
    for gap_kc in ordered_m0_gaps[:1]:
        if is_kp_folded(progress, gap_kc):
            continue
        q, roi = _roi_and_quadrant(gap_kc, default_quad="Q1_goldmine", default_roi=0.75)
        _add_item(
            kc_id=gap_kc,
            item_kind="m0_warmup",
            stage="practice",
            quadrant=q,
            roi_score=max(0.6, roi),
            est_minutes=6,
            step0=True,
        )

    # Act 2: Stage-dependent Core / Boss / Final Cram
    if stage_phase == "final_insulation":
        # Hard-locked: new_kc_quota == 0 & cram_only == True -> zero new_kc items
        cram_candidates: list[str] = []
        for dc in due_cards:
            if dc.kc_id not in seen_kcs and dc.kc_id not in cram_candidates:
                cram_candidates.append(dc.kc_id)
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                kid = kp.atlas_kc_id or kp.id
                if kid not in seen_kcs and kid not in cram_candidates and not is_kp_folded(progress, kid):
                    cram_candidates.append(kid)
        if not cram_candidates and resolved_subj != "general":
            for kc in reg.iter_subject_kcs(resolved_subj)[:6]:
                if kc.atlas_kc_id not in seen_kcs:
                    cram_candidates.append(kc.atlas_kc_id)

        def _cram_sort_key(kid: str) -> tuple[float, str]:
            _, roi = _roi_and_quadrant(kid, default_quad="Q1_goldmine", default_roi=0.6)
            return (-roi, kid)

        cram_candidates.sort(key=_cram_sort_key)
        for kid in cram_candidates[:4]:
            if items and used_minutes >= eff_budget:
                break
            q, roi = _roi_and_quadrant(kid, default_quad="Q1_goldmine", default_roi=0.8)
            _add_item(
                kc_id=kid,
                item_kind="final_cram",
                stage="review",
                quadrant=q,
                roi_score=max(0.7, roi),
                est_minutes=8,
            )
    elif stage_phase == "synthesis_boss":
        boss_rows = select_synthesis_boss_problems(
            resolved_subj,
            kaoyan_track=kaoyan_track,
            registry=reg,
            limit=2,
        )
        for brow in boss_rows:
            if items and used_minutes >= eff_budget:
                break
            fused = [str(k).strip() for k in (brow.get("fused_sub_kc_ids") or ()) if str(k).strip()]
            primary_kc = fused[0] if fused else ""
            if not primary_kc:
                continue
            boss_id = str(brow.get("boss_id") or "")
            spec = brow.get("spec") if isinstance(brow.get("spec"), dict) else {}
            boss_title = str(
                brow.get("title_zh")
                or (spec.get("title_zh") if isinstance(spec, dict) else "")
                or f"综合串联挑战 · {boss_id}"
            ).strip()
            q, roi = _roi_and_quadrant(primary_kc, default_quad="Q1_goldmine", default_roi=0.92)
            _add_item(
                kc_id=primary_kc,
                item_kind="boss_fusion",
                stage="practice",
                quadrant=q,
                roi_score=max(0.85, roi),
                est_minutes=12,
                title_zh=boss_title,
                title_en=boss_title,
                boss_id=boss_id or None,
                step0=True,
            )

    # Foundation / Synthesis remaining new_kc quota (strictly skipped when cram_only=True)
    if not cram_only and new_kc_quota > 0:
        new_candidates: list[str] = []
        for kid in kst_state.outer_fringe:
            if kid not in kst_state.known_set and kid not in seen_kcs and not is_kp_folded(progress, kid):
                new_candidates.append(kid)
        for mod in progress.modules:
            if mod.id == "M0" or mod.id.endswith(".m0") or mod.order == 0:
                continue
            for kp in mod.knowledge_points:
                kid = kp.atlas_kc_id or kp.id
                if (
                    kid not in kst_state.known_set
                    and kid not in seen_kcs
                    and kid not in new_candidates
                    and not is_kp_folded(progress, kid)
                ):
                    new_candidates.append(kid)
        if not new_candidates and resolved_subj != "general":
            for kc in reg.iter_subject_kcs(resolved_subj):
                if kc.atlas_kc_id not in kst_state.known_set and kc.atlas_kc_id not in seen_kcs:
                    if kaoyan_track in {"M1", "M2", "M3"} and kc.kaoyan_tracks and kaoyan_track not in kc.kaoyan_tracks:
                        continue
                    new_candidates.append(kc.atlas_kc_id)
                    if len(new_candidates) >= 6:
                        break

        def _new_sort_key(kid: str) -> tuple[int, float]:
            q, roi = _roi_and_quadrant(kid, default_quad="core_new", default_roi=0.55)
            q_rank = {"Q1_goldmine": 0, "Q2_guard": 1, "core_new": 2, "Q4_ballast": 3, "Q3_defer": 4}.get(q, 2)
            return (q_rank, -roi)

        new_candidates.sort(key=_new_sort_key)
        added_new = 0
        for kid in new_candidates:
            if added_new >= new_kc_quota:
                break
            if items and used_minutes >= eff_budget:
                break
            q, roi = _roi_and_quadrant(kid, default_quad="core_new", default_roi=0.65)
            new_stage: DirectorItemStage = "learn" if strategy == "teach_first" else "practice"
            _add_item(
                kc_id=kid,
                item_kind="new_kc",
                stage=new_stage,
                quadrant=q,
                roi_score=max(0.5, roi),
                est_minutes=10,
            )
            added_new += 1

    # Act 3: Interleaved Review
    for dc in due_cards:
        if dc.kc_id in seen_kcs:
            continue
        if items and used_minutes >= eff_budget:
            break
        q, roi = _roi_and_quadrant(dc.kc_id, default_quad="Q2_guard", default_roi=0.72)
        _add_item(
            kc_id=dc.kc_id,
            item_kind="interleave_review",
            stage="review",
            quadrant=q,
            roi_score=max(0.6, roi),
            est_minutes=6,
        )

    # Fallback: guarantee at least 1 actionable item if path has KCs
    if not items:
        fallback_kc = ""
        for mod in progress.modules:
            if mod.knowledge_points:
                kp0 = mod.knowledge_points[0]
                fallback_kc = kp0.atlas_kc_id or kp0.id
                break
        if not fallback_kc and resolved_subj != "general":
            subj_kcs = reg.iter_subject_kcs(resolved_subj)
            if subj_kcs:
                fallback_kc = subj_kcs[0].atlas_kc_id
        if fallback_kc:
            _add_item(
                kc_id=fallback_kc,
                item_kind="final_cram" if cram_only else "new_kc",
                stage="review" if cram_only else ("learn" if strategy == "teach_first" else "practice"),
                quadrant="Q1_goldmine" if cram_only else "core_new",
                roi_score=0.7,
                est_minutes=8,
            )

    plan_record: dict[str, Any] = {
        "director_session_id": dsid,
        "path_id": resolved_pid,
        "subject_id": resolved_subj,
        "iso_date": iso_date,
        "stage_phase": stage_phase,
        "days_to_exam": days_to_exam,
        "cram_only": cram_only,
        "new_kc_quota": new_kc_quota,
        "desired_retention": desired_retention,
        "strategy": strategy,
        "kaoyan_track": kaoyan_track,
        "budget_minutes": eff_budget,
        "calibrated_multiplier": cal_mult,
        "calibration_sample_count": cal_n,
        "status": "planned",
        "compressed_from_minutes": None,
        "compress_notice_zh": "",
        "compress_notice_en": "",
        "started_at": None,
        "completed_at": None,
        "items": items,
    }
    _persist_director_session(
        store.db_path,
        uid=uid,
        ws=ws,
        plan=plan_record,
        ts=ref_now,
    )
    return _strip_internal_plan_fields(plan_record)


def start_director_session(
    director_session_id: str,
    *,
    item_id: str | None = None,
    learning_store: LearningStore | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Transition a director session to ``active`` and mark the target item ``in_progress``."""
    store = learning_store or LearningStore()
    uid, ws = _resolve_scope_keys(user_id, workspace_id)
    ts = float(now) if now is not None else time.time()

    plan = _load_director_session_row(store.db_path, director_session_id, uid=uid, ws=ws)
    if plan["status"] != "completed":
        plan["status"] = "active"
    if plan.get("started_at") is None:
        plan["started_at"] = ts

    items = plan.get("items") or []
    target_idx: int | None = None
    if item_id:
        for idx, it in enumerate(items):
            if it["item_id"] == item_id:
                target_idx = idx
                break
    if target_idx is None:
        for idx, it in enumerate(items):
            if it["outcome"] in {"pending", "in_progress"}:
                target_idx = idx
                break
    if target_idx is not None:
        if items[target_idx]["outcome"] == "pending":
            items[target_idx]["outcome"] = "in_progress"

    _persist_director_session(store.db_path, uid=uid, ws=ws, plan=plan, ts=ts)
    return _strip_internal_plan_fields(plan)


def advance_director_item(
    director_session_id: str,
    *,
    item_id: str,
    outcome: Literal["completed", "skipped", "deferred"],
    actual_active_sec: float = 0.0,
    learning_store: LearningStore | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Record an item's outcome + actual active seconds and emit deterministic 0-LLM ``SessionRecap30s`` on finish."""
    if outcome not in {"completed", "skipped", "deferred"}:
        raise ValueError(f"Invalid advance outcome: {outcome!r}")
    store = learning_store or LearningStore()
    uid, ws = _resolve_scope_keys(user_id, workspace_id)
    ts = float(now) if now is not None else time.time()

    plan = _load_director_session_row(store.db_path, director_session_id, uid=uid, ws=ws)
    items = plan.get("items") or []
    found = False
    for it in items:
        if it["item_id"] == item_id:
            it["outcome"] = outcome
            it["actual_active_sec"] = max(0.0, float(actual_active_sec or 0.0))
            found = True
            break
    if not found:
        raise KeyError(f"Director item not found: {item_id!r}")

    next_item: dict[str, Any] | None = None
    for it in items:
        if it["outcome"] in {"pending", "in_progress"}:
            next_item = it
            break

    session_completed = next_item is None
    if session_completed:
        plan["status"] = "completed"
        plan["completed_at"] = ts
        recap_30s: dict[str, Any] | None = _build_recap_30s(plan)
    else:
        if plan["status"] == "planned":
            plan["status"] = "active"
            if plan.get("started_at") is None:
                plan["started_at"] = ts
        recap_30s = None

    _persist_director_session(store.db_path, uid=uid, ws=ws, plan=plan, ts=ts)
    clean_plan = _strip_internal_plan_fields(plan)
    clean_next = (
        next((it for it in clean_plan["items"] if it["item_id"] == next_item["item_id"]), None)
        if next_item is not None
        else None
    )
    return {
        "plan": clean_plan,
        "next_item": clean_next,
        "session_completed": session_completed,
        "recap_30s": recap_30s,
    }


def compress_director_session(
    director_session_id: str,
    *,
    target_minutes: int = 10,
    language: str = "zh",
    learning_store: LearningStore | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
    today: date | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """O(N log N) compression by ``roi_score / max(1, est_minutes)``, marking rest ``deferred`` over 2–4 days."""
    _ = language
    t0 = time.perf_counter()
    store = learning_store or LearningStore()
    uid, ws = _resolve_scope_keys(user_id, workspace_id)
    ts = float(now) if now is not None else time.time()
    ref_today = today or datetime.fromtimestamp(ts, tz=timezone.utc).date()

    plan = _load_director_session_row(store.db_path, director_session_id, uid=uid, ws=ws)
    prev_budget = int(plan.get("budget_minutes") or 30)
    clean_target = max(5, min(60, int(target_minutes or 10)))

    items = plan.get("items") or []
    unfinished = [it for it in items if it.get("outcome") in {"pending", "in_progress"}]

    # O(N log N) greedy knapsack by ROI density = roi_score / max(1, est_minutes)
    ranked = sorted(
        unfinished,
        key=lambda it: (
            -(float(it.get("roi_score") or 0.0) / max(1.0, float(it.get("est_minutes") or 1))),
            int(it.get("order_index") or 0),
        ),
    )

    kept_ids: list[str] = []
    deferred_ids: list[str] = []
    deferred_kcs: list[str] = []
    acc_min = 0
    for it in ranked:
        cost = max(1, int(it.get("calibrated_minutes") or it.get("est_minutes") or 5))
        if not kept_ids or (acc_min + cost <= clean_target):
            kept_ids.append(str(it["item_id"]))
            acc_min += cost
        else:
            deferred_ids.append(str(it["item_id"]))
            deferred_kcs.append(str(it["kc_id"]))

    deferred_set = set(deferred_ids)
    for it in items:
        if str(it["item_id"]) in deferred_set:
            it["outcome"] = "deferred"

    spread_days = min(4, max(2, math.ceil(max(1, len(deferred_ids)) / 2)))
    deferral = AntiBurnoutRescheduler.plan_gentle_deferral(
        deferred_kcs,
        spread_days=spread_days,
        today=ref_today,
    )
    rescheduled_spread_days = int(deferral["spread_days"])
    notice_zh = (
        f"已压缩至 {clean_target} 分钟高产出冲刺包（保留 {len(kept_ids)} 项核心），"
        f"其余 {len(deferred_ids)} 项已温和顺延至未来 {rescheduled_spread_days} 个学习日。"
    )
    notice_en = (
        f"Compressed to a {clean_target}-minute high-ROI sprint ({len(kept_ids)} core item(s)); "
        f"{len(deferred_ids)} item(s) gently deferred across {rescheduled_spread_days} study days."
    )

    if plan.get("compressed_from_minutes") is None:
        plan["compressed_from_minutes"] = prev_budget
    plan["budget_minutes"] = clean_target
    plan["status"] = "compressed"
    plan["compress_notice_zh"] = notice_zh
    plan["compress_notice_en"] = notice_en

    _persist_director_session(store.db_path, uid=uid, ws=ws, plan=plan, ts=ts)
    compute_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    return {
        "plan": _strip_internal_plan_fields(plan),
        "kept_item_ids": kept_ids,
        "deferred_item_ids": deferred_ids,
        "rescheduled_spread_days": rescheduled_spread_days,
        "compute_ms": compute_ms,
        "notice_zh": notice_zh,
        "notice_en": notice_en,
    }


def wrap_director_session_early(
    director_session_id: str,
    *,
    actual_active_sec: float = 0.0,
    language: str = "zh",
    learning_store: LearningStore | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Wrap today's director session early, defer remaining items, and emit 0-LLM ``SessionRecap30s``."""
    _ = language
    store = learning_store or LearningStore()
    uid, ws = _resolve_scope_keys(user_id, workspace_id)
    ts = float(now) if now is not None else time.time()

    plan = _load_director_session_row(store.db_path, director_session_id, uid=uid, ws=ws)
    items = plan.get("items") or []
    extra_sec = max(0.0, float(actual_active_sec or 0.0))
    allocated_extra = False
    for it in items:
        if it.get("outcome") == "in_progress" and extra_sec > 0.0 and not allocated_extra:
            it["actual_active_sec"] = float(it.get("actual_active_sec") or 0.0) + extra_sec
            allocated_extra = True
        if it.get("outcome") in {"pending", "in_progress"}:
            it["outcome"] = "deferred"

    plan["status"] = "wrapped_early"
    plan["completed_at"] = ts
    _persist_director_session(store.db_path, uid=uid, ws=ws, plan=plan, ts=ts)
    return {
        "plan": _strip_internal_plan_fields(plan),
        "recap_30s": _build_recap_30s(plan),
    }


def inject_calc_warmup(
    path_id: str,
    levels: Sequence[str] = (),
    duration_minutes: int = 10,
    focus_slip_codes: Sequence[str] = (),
    *,
    learning_store: LearningStore | None = None,
    registry: AtlasRegistry | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
    today: date | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Public facade injecting targeted calculation/M0 warmup items into today's Director plan."""
    store = learning_store or LearningStore()
    reg = registry or get_atlas_registry()
    uid, ws = _resolve_scope_keys(user_id, workspace_id)
    ref_now = float(now) if now is not None else time.time()
    ref_today = today or datetime.fromtimestamp(ref_now, tz=timezone.utc).date()
    iso_date = ref_today.isoformat()

    plan = get_or_create_today_plan(
        path_id,
        learning_store=store,
        registry=reg,
        user_id=uid,
        workspace_id=ws,
        today=ref_today,
        now=ref_now,
    )
    if plan is None:
        raise FileNotFoundError(f"Mastery path not found: {path_id!r}")

    with open_sqlite(store.db_path, timeout=10.0, row_factory=sqlite3.Row) as conn:
        row = conn.execute(
            """
            SELECT plan_json FROM director_daily_sessions
            WHERE user_id = ? AND workspace_id = ? AND path_id = ? AND iso_date = ?
            """,
            (uid, ws, path_id, iso_date),
        ).fetchone()
    if row is not None:
        plan = json.loads(row["plan_json"])

    dsid = str(plan["director_session_id"])
    cal_mult = float(plan.get("calibrated_multiplier") or 1.0)
    clean_levels = [str(lv).strip() for lv in (levels or ()) if str(lv).strip()]
    clean_slips = [str(sc).strip() for sc in (focus_slip_codes or ()) if str(sc).strip()]
    progress = store.load(path_id)
    subj_id = _resolve_subject_id(progress) if progress is not None else str(plan.get("subject_id") or "u_calc")

    target_kcs: list[str] = []
    for lv in clean_levels:
        if reg.get_kc_or_none(lv) is not None and lv not in target_kcs:
            target_kcs.append(lv)
    if not target_kcs and progress is not None:
        for mod in progress.modules:
            if mod.knowledge_points:
                kid = mod.knowledge_points[0].atlas_kc_id or mod.knowledge_points[0].id
                if kid not in target_kcs:
                    target_kcs.append(kid)
                    break
    if not target_kcs:
        target_kcs.append(f"{subj_id}.m0.warmup")

    per_min = max(3, int(duration_minutes or 10) // max(1, len(target_kcs)))
    slip_suffix = f"（易错焦点：{', '.join(clean_slips[:2])}）" if clean_slips else ""
    warmup_items: list[dict[str, Any]] = []
    for idx, kid in enumerate(target_kcs):
        kc_spec = reg.get_kc_or_none(kid)
        base_title = str(kc_spec.name_zh) if kc_spec is not None and kc_spec.name_zh else f"计算热身 · {kid}"
        warmup_items.append(
            _make_item_payload(
                path_id=path_id,
                director_session_id=dsid,
                order_index=idx,
                kc_id=kid,
                title_zh=f"计算热身：{base_title}{slip_suffix}",
                title_en=f"Calc Warmup: {base_title}",
                item_kind="m0_warmup",
                stage="practice",
                quadrant="Q1_goldmine",
                roi_score=0.9,
                est_minutes=per_min,
                calibrated_multiplier=cal_mult,
                step0=True,
            )
        )

    existing_items = list(plan.get("items") or ())
    merged = warmup_items + existing_items
    for idx, it in enumerate(merged):
        it["order_index"] = idx
    plan["items"] = merged
    _persist_director_session(store.db_path, uid=uid, ws=ws, plan=plan, ts=ref_now)
    return _strip_internal_plan_fields(plan)


__all__ = [
    "SESSION_DIRECTOR_SCHEMA_SQL",
    "SESSION_DIRECTOR_SCHEMA_VERSION",
    "advance_director_item",
    "build_director_launch_href",
    "compress_director_session",
    "ensure_session_director_schema",
    "get_or_create_today_plan",
    "inject_calc_warmup",
    "resolve_stage_morph",
    "select_synthesis_boss_problems",
    "start_director_session",
    "wrap_director_session_early",
]
