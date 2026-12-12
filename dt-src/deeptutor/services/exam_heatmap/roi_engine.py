"""Dual-source exam heatmap blending, dual-enum honest mastery, MECE 4-quadrant & ROI engine."""

from __future__ import annotations

import math
from pathlib import Path
import sqlite3
import time
from typing import Any

from deeptutor.services.storage.store_registry import read_database

from .exam_weight_analyzer import compute_exam_guardrails
from .kaoyan_pack_loader import (
    get_official_kc_scores_and_evidence,
    get_official_pack_meta,
    load_kaoyan_exam_pack,
)
from .models import (
    DEFAULT_ALPHA_OFFICIAL,
    W_HIGH,
    ExamSourceMode,
    ExamTrack,
    QuadrantId,
    heat_level_from_weight,
)
from .store import ExamHeatmapStore, resolve_scope_keys

_EPISTEMIC_TIER_CAPS: dict[str, float | None] = {
    "mastered_fresh": None,
    "mastered_decaying": None,
    "verified_mastered": None,
    "provisional_mastered": 0.78,
    "placement_provisional": 0.65,
    "learning": 0.55,
    "practiced_assisted": 0.55,
    "self_claimed": 0.45,
    "misconception_active": 0.35,
    "unseen": 0.0,
}


def compute_honest_mastery(tier: str | None, p_known: float) -> float:
    """Dual-enum honest mastery M_honest(k) covering epistemic_tier & MasteryTier."""
    clean_p = max(0.0, min(1.0, float(p_known or 0.0)))
    norm_tier = str(tier or "unseen").strip().lower()
    if norm_tier not in _EPISTEMIC_TIER_CAPS:
        return 0.0 if clean_p <= 0.0 else min(clean_p, 0.55)
    cap = _EPISTEMIC_TIER_CAPS[norm_tier]
    if cap is None:
        return clean_p
    if cap <= 0.0:
        return 0.0
    return min(clean_p, cap)


def classify_mece_quadrant(
    *,
    exam_weight: float,
    honest_mastery: float,
    fsrs_retrievability: float,
    is_overconfident_cbm: bool = False,
    w_high: float = W_HIGH,
) -> QuadrantId:
    """Strict MECE 4-quadrant classifier covering the full (W, M, R, CBM) space."""
    w = float(exam_weight)
    m = float(honest_mastery)
    r = float(fsrs_retrievability)

    if w >= w_high:
        if m < 0.75:
            return "Q1_goldmine"
        if r < 0.80 or is_overconfident_cbm:
            return "Q2_guard"
        return "Q4_ballast"

    # W < W_high
    if m < 0.75:
        return "Q3_defer"
    return "Q4_ballast"


def compute_roi_score(
    *,
    exam_weight: float,
    honest_mastery: float,
    fsrs_retrievability: float,
    is_overconfident_cbm: bool = False,
) -> float:
    w = max(0.0, min(1.0, float(exam_weight)))
    m = max(0.0, min(1.0, float(honest_mastery)))
    r = max(0.0, min(1.0, float(fsrs_retrievability)))
    cbm_bonus = 0.25 if is_overconfident_cbm else 0.0
    roi = w * (1.0 - m) * (1.0 + 0.60 * (1.0 - r) + cbm_bonus)
    return round(max(0.0, roi), 4)


def _percentile_95_positive(values: list[float]) -> float:
    pos = sorted(v for v in values if v > 0.0)
    if not pos:
        return 0.0
    if len(pos) == 1:
        return pos[0]
    idx = 0.95 * (len(pos) - 1)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return pos[lo]
    frac = idx - lo
    return pos[lo] * (1.0 - frac) + pos[hi] * frac


def _load_cognition_kc_states(
    cognition_db_path: Path | None,
    *,
    user_id: str,
    workspace_id: str,
    now_ts: float,
) -> dict[str, dict[str, Any]]:
    """Read-only lookup of `learner_kc_state` via `store_registry.read_database(path)`."""
    if cognition_db_path is None or not cognition_db_path.is_file():
        return {}
    out: dict[str, dict[str, Any]] = {}
    try:
        from deeptutor.learning.scheduler import (
            fsrs_decay_for_weights,
            fsrs_power_forgetting_curve,
        )

        from deeptutor.services.practice.fsrs_optimizer_local import get_active_fsrs_weights

        decay = fsrs_decay_for_weights(get_active_fsrs_weights(cognition_db_path))
        with read_database(cognition_db_path) as conn:
            conn.row_factory = sqlite3.Row
            tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='learner_kc_state'"
            ).fetchone()
            if tbl is None:
                return {}
            rows = conn.execute(
                """
                SELECT s.kc_id, s.bkt_p_known, s.epistemic_tier, s.fsrs_stability_days,
                       s.last_verified_at, s.closed_book_pending,
                       COALESCE(NULLIF(k.canonical_slug, ''), s.kc_id) AS resolved_kc_id
                FROM learner_kc_state s
                JOIN cognitive_kcs k ON s.kc_id = k.kc_id
                WHERE s.user_id = ? AND s.workspace_id = ?
                  AND k.status = 'active' AND k.deleted_at IS NULL
                """,
                (user_id, workspace_id),
            ).fetchall()
            for r in rows:
                kid = str(r["resolved_kc_id"] or r["kc_id"])
                raw_kid = str(r["kc_id"])
                stab = float(r["fsrs_stability_days"] or 0.0)
                if int(r["closed_book_pending"] or 0) == 1:
                    stab = min(1.0, stab)
                last_v = r["last_verified_at"]
                if stab > 0.0 and last_v is not None:
                    elapsed = max(0.0, (now_ts - float(last_v)) / 86400.0)
                    r_fsrs = float(fsrs_power_forgetting_curve(elapsed, stab, decay=decay))
                else:
                    r_fsrs = 1.0
                entry = {
                    "p_known": float(r["bkt_p_known"] or 0.0),
                    "tier": str(r["epistemic_tier"] or "unseen"),
                    "r_fsrs": max(0.0, min(1.0, r_fsrs)),
                }
                out[kid] = entry
                if raw_kid and raw_kid != kid and raw_kid not in out:
                    out[raw_kid] = entry
    except (FileNotFoundError, sqlite3.Error):
        return {}
    return out


def _load_path_mastery_states(
    path_id: str | None,
    *,
    now_ts: float,
) -> tuple[list[str], dict[str, str], dict[str, str], dict[str, str], dict[str, dict[str, Any]]]:
    """Return `(kp_ids, kp_unit_map, kp_name_map, unit_name_map, kc_mastery_dict)` from `LearningStore`."""
    if not path_id:
        return [], {}, {}, {}, {}
    try:
        from deeptutor.learning.scheduler import (
            DEFAULT_FSRS_WEIGHTS,
            fsrs_decay_for_weights,
            fsrs_power_forgetting_curve,
        )
        from deeptutor.learning.storage import LearningStore

        store = LearningStore()
        progress = store.load(path_id)
        if progress is None:
            return [], {}, {}, {}, {}
        decay = fsrs_decay_for_weights(DEFAULT_FSRS_WEIGHTS)
        kp_ids: list[str] = []
        kp_unit_map: dict[str, str] = {}
        kp_name_map: dict[str, str] = {}
        unit_name_map: dict[str, str] = {}
        states: dict[str, dict[str, Any]] = {}
        for mod in progress.modules:
            unit_name_map[mod.id] = str(mod.name or mod.id)
            for kp in mod.knowledge_points:
                kid = kp.atlas_kc_id or kp.id
                kp_ids.append(kid)
                kp_unit_map[kid] = mod.id
                kp_name_map[kid] = str(kp.name or kid)
                p_known = float(progress.mastery_levels.get(kp.id, progress.mastery_levels.get(kid, 0.0)) or 0.0)
                tier_val = "unseen"
                if hasattr(progress, "mastery_tiers") and isinstance(progress.mastery_tiers, dict):
                    tier_val = str(progress.mastery_tiers.get(kp.id) or progress.mastery_tiers.get(kid) or "unseen")
                elif p_known > 0.0:
                    tier_val = "provisional_mastered" if p_known >= 0.7 else "practiced_assisted"
                rep = progress.repetition_states.get(kp.id) or progress.repetition_states.get(kid)
                r_fsrs = 1.0
                if rep is not None and getattr(rep, "stability", 0.0) > 0:
                    last_r = getattr(rep, "last_review", None)
                    elapsed = max(0.0, (now_ts - float(last_r)) / 86400.0) if last_r else 0.0
                    r_fsrs = float(fsrs_power_forgetting_curve(elapsed, float(rep.stability), decay=decay))
                states[kid] = {
                    "p_known": p_known,
                    "tier": tier_val,
                    "r_fsrs": max(0.0, min(1.0, r_fsrs)),
                }
        return kp_ids, kp_unit_map, kp_name_map, unit_name_map, states
    except Exception:
        return [], {}, {}, {}, {}


def compute_exam_overlay(
    *,
    scope_kind: str = "atlas_subject",
    scope_id: str = "u_calc",
    path_id: str | None = None,
    track: ExamTrack = "M1",
    set_id: str | None = None,
    mode: ExamSourceMode = "blended",
    alpha_official: float = DEFAULT_ALPHA_OFFICIAL,
    store: ExamHeatmapStore | None = None,
    cognition_db_path: Path | None = None,
    overconfident_kc_ids: set[str] | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Compute dual-source exam heatmap, honest M, MECE 4-quadrant, and ROI overlay."""
    now_ts = time.time() if now is None else float(now)
    uid, ws = resolve_scope_keys(user_id, workspace_id)

    clean_mode: ExamSourceMode = mode if mode in {"official_only", "user_set_only", "blended"} else "blended"
    clean_track: ExamTrack = track if track in {"M1", "M2", "M3"} else "M1"

    if clean_mode == "official_only":
        eff_off, eff_usr = 1.0, 0.0
    elif clean_mode == "user_set_only":
        eff_off, eff_usr = 0.0, 1.0
    else:
        eff_off = max(0.0, min(1.0, float(alpha_official)))
        eff_usr = round(1.0 - eff_off, 6)

    # Resolve target KCs and unit mapping
    target_kc_ids: list[str] = []
    kc_unit_map: dict[str, str] = {}
    kc_name_map: dict[str, str] = {}
    unit_name_map: dict[str, str] = {}
    path_kp_ids, path_unit_map, path_name_map, path_unit_name_map, path_states = _load_path_mastery_states(
        path_id, now_ts=now_ts
    )
    kc_name_map.update(path_name_map)

    from deeptutor.learning.atlas.loader import get_atlas_registry

    reg = get_atlas_registry()
    filtered_by_track = False
    if scope_kind == "custom_path":
        target_kc_ids = list(dict.fromkeys(path_kp_ids))
        kc_unit_map = dict(path_unit_map)
        unit_name_map.update(path_unit_name_map)
        subject_filter: str | None = None
    else:
        subj_kcs = reg.iter_subject_kcs(scope_id)
        for kc in subj_kcs:
            if clean_track and kc.kaoyan_tracks and clean_track not in kc.kaoyan_tracks:
                filtered_by_track = True
                continue
            target_kc_ids.append(kc.atlas_kc_id)
            kc_unit_map[kc.atlas_kc_id] = getattr(kc, "unit_id", "") or kc.module_id
            kc_name_map[kc.atlas_kc_id] = str(kc.name_zh or kc.atlas_kc_id)
        subj = reg.get_subject_or_none(scope_id)
        if subj is not None:
            for mod in subj.modules:
                unit_name_map[mod.module_id] = str(mod.name_zh or mod.module_id)
        v2_plan = reg.get_v2_plan(scope_id)
        if v2_plan is not None:
            for unit in v2_plan.units:
                if unit.unit_id not in unit_name_map:
                    unit_name_map[unit.unit_id] = str(unit.name_zh or unit.unit_id)
        subject_filter = scope_id

    # Official 5-year 15/15 cleanroom pack
    official_pack_meta: dict[str, Any] | None = None
    off_scores: dict[str, float] = {}
    off_evidence: dict[str, list[dict[str, Any]]] = {}
    if eff_off > 0.0:
        pack = load_kaoyan_exam_pack()
        official_pack_meta = get_official_pack_meta(clean_track, pack=pack)
        off_scores, off_evidence = get_official_kc_scores_and_evidence(
            clean_track,
            subject_id=subject_filter,
            kc_ids_filter=set(target_kc_ids) if target_kc_ids else None,
            pack=pack,
        )

        # A rollup without corresponding scored questions is not recommendation evidence.
        off_scores = {
            kid: score for kid, score in off_scores.items()
            if math.isfinite(score) and score > 0 and any(
                math.isfinite(ev["points"]) and ev["points"] > 0 for ev in off_evidence.get(kid, ())
            )
        }

    # User-uploaded Exam Paper Set
    user_set_meta: dict[str, Any] | None = None
    usr_scores: dict[str, float] = {}
    usr_evidence: dict[str, list[dict[str, Any]]] = {}
    user_paper_count = 0
    user_distinct_years: set[int] = set()
    user_ocr_question_count = 0
    user_ocr_needed_pages = 0
    user_ocr_covered_pages: set[tuple[str, int]] = set()
    user_kaoyan_track: str | None = None
    if set_id and eff_usr > 0.0:
        st = store or ExamHeatmapStore()
        s_summary = st.get_set_summary(set_id, scoped=True, user_id=uid, workspace_id=ws)
        if s_summary is not None:
            user_paper_count = int(s_summary.get("member_count") or 0)
            user_kaoyan_track = s_summary.get("kaoyan_track")
            for mem in st.get_set_members(set_id):
                if mem.get("exam_year"):
                    user_distinct_years.add(int(mem["exam_year"]))
            ocr_page_set = st.get_ocr_page_set(set_id)
            user_ocr_needed_pages = len(ocr_page_set)
            user_set_meta = {
                "set_id": s_summary["set_id"],
                "name": s_summary["name"],
                "inferred_default_points_notice": st.count_inferred_default_evidence(set_id),
                "unmapped_inbox_count": s_summary["unmapped_inbox_count"],
            }
            for ev in st.list_heatmap_evidence(set_id):
                kid = str(ev.get("mapped_kc_id") or "").strip()
                if ev.get("exam_year"):
                    user_distinct_years.add(int(ev["exam_year"]))
                if not kid:
                    continue
                if target_kc_ids and kid not in kc_unit_map:
                    continue
                pts = float(ev.get("points") or 0.0)
                if not math.isfinite(pts) or pts <= 0:
                    continue
                ev_pages = {int(ev["page_1based"]), *(int(p) for p in (ev.get("continuation_pages") or []))}
                matched_ocr = {(str(ev["source_doc_id"]), p) for p in ev_pages if (str(ev["source_doc_id"]), p) in ocr_page_set}
                ocr_flag = bool(matched_ocr)
                if ocr_flag:
                    user_ocr_question_count += 1
                    user_ocr_covered_pages.update(matched_ocr)
                usr_scores[kid] = usr_scores.get(kid, 0.0) + pts
                usr_evidence.setdefault(kid, []).append(
                    {
                        "evidence_id": ev["evidence_id"],
                        "source_doc_id": ev["source_doc_id"],
                        "filename": ev["filename"],
                        "exam_year": ev["exam_year"],
                        "question_no": ev["question_no"],
                        "question_type": ev["question_type"],
                        "page_1based": ev["page_1based"],
                        "points": pts,
                        "points_source": ev["points_source"],
                        "mapping_confidence": ev["mapping_confidence"],
                        "confidence_tier": ev["confidence_tier"],
                        "verified_by_user": ev["verified_by_user"],
                        "ocr_review_required": ocr_flag,
                        "pdf_anchor": ev["pdf_anchor"],
                    }
                )

    if not target_kc_ids and not filtered_by_track and scope_kind != "custom_path":
        target_kc_ids = sorted(set(off_scores.keys()) | set(usr_scores.keys()))
        for kid in target_kc_ids:
            parts = kid.split(".")
            kc_unit_map[kid] = ".".join(parts[:2]) if len(parts) >= 2 else kid

    # Cognition DB states
    if cognition_db_path is None:
        try:
            from deeptutor.services.session import get_sqlite_session_store

            cognition_db_path = Path(get_sqlite_session_store().db_path)
        except Exception:
            cognition_db_path = None
    cog_states = _load_cognition_kc_states(
        cognition_db_path,
        user_id=uid,
        workspace_id=ws,
        now_ts=now_ts,
    )
    overconf_set = {str(k) for k in (overconfident_kc_ids or set())}

    # Raw blended scores and P95 normalization
    w_raw_map: dict[str, float] = {}
    for kid in target_kc_ids:
        w_off = float(off_scores.get(kid, 0.0))
        w_usr = float(usr_scores.get(kid, 0.0))
        w_raw_map[kid] = eff_off * w_off + eff_usr * w_usr

    p95 = _percentile_95_positive(list(w_raw_map.values()))

    quad_counts: dict[QuadrantId, int] = {
        "Q1_goldmine": 0,
        "Q2_guard": 0,
        "Q3_defer": 0,
        "Q4_ballast": 0,
    }
    kc_heat: dict[str, dict[str, Any]] = {}
    unit_agg: dict[str, dict[str, Any]] = {}

    weighted_m_num = 0.0
    weighted_m_den = 0.0

    for kid in target_kc_ids:
        w_raw = w_raw_map[kid]
        if p95 <= 0.0:
            w_exam = 0.0
            heat_lvl = 0
        else:
            w_exam = round(min(1.0, max(0.0, w_raw / p95)), 4)
            heat_lvl = heat_level_from_weight(w_exam)

        # Combine cognition state & path state
        c_state = cog_states.get(kid)
        p_state = path_states.get(kid)
        if c_state is not None and p_state is not None:
            m_c = compute_honest_mastery(c_state["tier"], c_state["p_known"])
            m_p = compute_honest_mastery(p_state["tier"], p_state["p_known"])
            if m_c >= m_p:
                m_honest = m_c
                source_tier = c_state["tier"]
                r_fsrs = c_state["r_fsrs"]
            else:
                m_honest = m_p
                source_tier = p_state["tier"]
                r_fsrs = p_state["r_fsrs"]
        elif c_state is not None:
            m_honest = compute_honest_mastery(c_state["tier"], c_state["p_known"])
            source_tier = c_state["tier"]
            r_fsrs = c_state["r_fsrs"]
        elif p_state is not None:
            m_honest = compute_honest_mastery(p_state["tier"], p_state["p_known"])
            source_tier = p_state["tier"]
            r_fsrs = p_state["r_fsrs"]
        else:
            m_honest = 0.0
            source_tier = "unseen"
            r_fsrs = 1.0

        is_cbm = kid in overconf_set
        quadrant = classify_mece_quadrant(
            exam_weight=w_exam,
            honest_mastery=m_honest,
            fsrs_retrievability=r_fsrs,
            is_overconfident_cbm=is_cbm,
        )
        quad_counts[quadrant] += 1

        roi = compute_roi_score(
            exam_weight=w_exam,
            honest_mastery=m_honest,
            fsrs_retrievability=r_fsrs,
            is_overconfident_cbm=is_cbm,
        )
        weighted_m_num += w_exam * m_honest
        weighted_m_den += w_exam

        resolved_name = kc_name_map.get(kid)
        if not resolved_name:
            spec = reg.get_kc_or_none(kid)
            resolved_name = str(spec.name_zh) if spec is not None and spec.name_zh else kid
        uid_unit = kc_unit_map.get(kid) or (".".join(kid.split(".")[:2]) if "." in kid else kid)
        kc_heat[kid] = {
            "kc_id": kid,
            "kc_name": resolved_name,
            "unit_id": uid_unit,
            "exam_weight": w_exam,
            "heat_level": heat_lvl,
            "honest_mastery": round(m_honest, 4),
            "honest_mastery_source_tier": source_tier,
            "fsrs_retrievability": round(r_fsrs, 4),
            "is_overconfident_cbm": is_cbm,
            "roi": roi,
            "quadrant": quadrant,
            "official_evidence": off_evidence.get(kid, []),
            "user_evidence": usr_evidence.get(kid, []),
        }

        ua = unit_agg.setdefault(
            uid_unit,
            {
                "max_w": 0.0,
                "sum_w": 0.0,
                "count": 0,
                "total_score_5yr": 0.0,
                "q1_count": 0,
            },
        )
        ua["max_w"] = max(ua["max_w"], w_exam)
        ua["sum_w"] += w_exam
        ua["count"] += 1
        ua["total_score_5yr"] += float(off_scores.get(kid, 0.0))
        if quadrant == "Q1_goldmine":
            ua["q1_count"] += 1

    unit_heat: dict[str, dict[str, Any]] = {}
    for uid_unit, ua in unit_agg.items():
        # Unit weight reflects peak exam weight + breadth
        u_w = round(min(1.0, 0.7 * ua["max_w"] + 0.3 * (ua["sum_w"] / max(1, ua["count"]))), 4)
        if p95 <= 0.0 or ua["max_w"] <= 0.0:
            u_w = 0.0
        unit_heat[uid_unit] = {
            "unit_name_zh": unit_name_map.get(uid_unit, uid_unit),
            "exam_weight": u_w,
            "heat_level": heat_level_from_weight(u_w),
            "total_score_5yr": round(ua["total_score_5yr"], 2),
            "q1_count": int(ua["q1_count"]),
        }

    weighted_readiness = round(weighted_m_num / weighted_m_den, 4) if weighted_m_den > 0 else 0.0

    if clean_mode == "official_only":
        eff_paper_count = int((official_pack_meta or {}).get("paper_count") or 0)
        eff_years_raw = (official_pack_meta or {}).get("year_window") or []
        if len(eff_years_raw) == 2 and eff_years_raw[0] <= eff_years_raw[1]:
            eff_years = list(range(int(eff_years_raw[0]), int(eff_years_raw[1]) + 1))
        else:
            eff_years = [int(y) for y in eff_years_raw]
    elif set_id and user_set_meta is not None:
        eff_paper_count = user_paper_count
        eff_years = sorted(user_distinct_years)
    else:
        eff_paper_count = int((official_pack_meta or {}).get("paper_count") or 0)
        eff_years_raw = (official_pack_meta or {}).get("year_window") or []
        if len(eff_years_raw) == 2 and eff_years_raw[0] <= eff_years_raw[1]:
            eff_years = list(range(int(eff_years_raw[0]), int(eff_years_raw[1]) + 1))
        else:
            eff_years = [int(y) for y in eff_years_raw]

    effective_track = (
        user_kaoyan_track
        if (clean_mode == "user_set_only" and scope_kind == "custom_path")
        else (user_kaoyan_track or clean_track)
    )
    unparsed_ocr_pages = max(0, user_ocr_needed_pages - len(user_ocr_covered_pages))
    guardrails = compute_exam_guardrails(
        paper_count=eff_paper_count,
        distinct_years=eff_years,
        ocr_question_count=user_ocr_question_count + unparsed_ocr_pages,
        ocr_needed_pages=user_ocr_needed_pages,
        kaoyan_track=effective_track,
    )

    return {
        "scope_kind": scope_kind,
        "scope_id": scope_id,
        "track": clean_track,
        "mode": clean_mode,
        "weights": {"alpha_official": round(eff_off, 4), "alpha_user": round(eff_usr, 4)},
        "official_pack_meta": official_pack_meta,
        "user_set_meta": user_set_meta,
        "guardrails": guardrails,
        "quadrant_summary": {
            "Q1_goldmine": quad_counts["Q1_goldmine"],
            "Q2_guard": quad_counts["Q2_guard"],
            "Q3_defer": quad_counts["Q3_defer"],
            "Q4_ballast": quad_counts["Q4_ballast"],
            "weighted_readiness": weighted_readiness,
        },
        "unit_heat": unit_heat,
        "kc_heat": kc_heat,
    }
