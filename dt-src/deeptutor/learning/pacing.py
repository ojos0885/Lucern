"""3-tier curriculum pacing & anti-burnout scheduler (Stage 1.1 Track 1A).

Implements Blueprint §5.1–5.2:
- Macro :class:`WeeklyPacingPlanner` across 4 study goals (``sync_class``,
  ``self_study``, ``remediate_gaps``, ``exam_sprint``) supporting both v2
  :class:`CurriculumPlanV2` and synthesized v1 ``SubjectSpec``/``AtlasKcSpec`` plans.
- :class:`AntiBurnoutRescheduler` triggered on ``days_inactive >= 3``,
  ``unit_time_ratio >= 1.5``, or overdue pool > ``C_due``; smoothly clamps
  ``w_new``, boosts ``w_inter``, folds unmastered Tier-C items strictly at
  **Sub-KC granularity** (syncing ``active_unfolded_tiers`` / ``folded_kc_ids``
  and ``rebuild_unfolded_review_queue`` with zero ``non-C -> C`` deadlock),
  and emits warm jargon-free bilingual notices.
- Meso :class:`DailyBudgetAllocator` for 3 grade bands (``junior_high``,
  ``high_school``, ``university``) computing FSRS-6 forgetting risk via
  :func:`deeptutor.services.practice.scheduler.compute_card_retrievability`,
  +0.25 delayed-7d unlock boost for ``provisional_mastered``, overdue cap
  ``C_due``, and cross-module interleaving (>=3 KCs, ``kc[i]!=kc[i-1]``,
  >=2 modules/units parsing both ``uNN`` and ``mNN`` IDs).

Layering contract (``.importlinter`` ``no-api-backimports``):
This module MUST NOT import ``deeptutor.api``.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import inspect
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal, Mapping, Sequence
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field

from deeptutor.learning.atlas.loader import AtlasKcSpec, AtlasRegistry, get_atlas_registry
from deeptutor.learning.models import (
    UNIV_MATH_SUBJECTS,
    AtlasTopicV2,
    AtlasUnitV2,
    CurriculumPlanV2,
    DailyPlanSlot,
    DailyTaskItem,
    DisciplineFamily,
    FivePhaseMilestone,
    KaoyanTrack,
    KnowledgeTier,
    LearnerProfile,
    LearningProgress,
    MasteryTier,
    PacingGanttStage,
    PacingKpiSummary,
    WeeklyPacingPlan,
    WeeklyTelemetry,
)
from deeptutor.learning.policy import (
    is_kp_folded,
    is_mastered,
    rebuild_unfolded_review_queue,
)
from deeptutor.learning.stem_placement import compute_outer_fringe
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.scheduler import compute_card_retrievability
from deeptutor.services.storage.sqlite_conn import open_sqlite

StudyGoal = Literal["sync_class", "self_study", "remediate_gaps", "exam_sprint"]
GradeBand = Literal["junior_high", "high_school", "university"]

# Blueprint §5.1 4-mode weights: (w_new, w_inter, w_delay, m0_cap)
STUDY_GOAL_WEIGHTS: dict[StudyGoal, tuple[float, float, float, float]] = {
    "sync_class": (0.55, 0.25, 0.20, 0.25),
    "self_study": (0.60, 0.25, 0.15, 0.20),
    "remediate_gaps": (0.45, 0.40, 0.15, 0.40),
    "exam_sprint": (0.35, 0.45, 0.20, 0.20),
}

# 328h Normalized Kaoyan 7-stage curriculum weights (sum == 1.000 exactly)
KAOYAN_7_STAGE_WEIGHTS: dict[str, float] = {
    "m0_prep": 0.060,
    "round1_foundation": 0.375,
    "round2_reinforce": 0.335,
    "high_freq_sprint": 0.120,
    "past_papers": 0.060,
    "full_mock": 0.038,
    "final_polish": 0.012,
}
KAOYAN_TOTAL_HOURS = 328.0


def compute_kaoyan_7_stage_hours(total_hours: float = KAOYAN_TOTAL_HOURS) -> dict[str, float]:
    """Allocate ``total_hours`` across the 7 Kaoyan stages using ``KAOYAN_7_STAGE_WEIGHTS``."""
    base = max(1.0, float(total_hours or KAOYAN_TOTAL_HOURS))
    return {stage: round(base * weight, 2) for stage, weight in KAOYAN_7_STAGE_WEIGHTS.items()}


@dataclass(frozen=True)
class GradeBandSpec:
    grade_band: GradeBand
    t_bar: float
    session_minutes_range: tuple[int, int]
    target_retention: float
    l0_l1_l2_ratio: tuple[float, float, float]


# Blueprint §5.2 3 grade-band load curves
GRADE_BAND_CONFIG: dict[GradeBand, GradeBandSpec] = {
    "junior_high": GradeBandSpec(
        grade_band="junior_high",
        t_bar=1.8,
        session_minutes_range=(15, 20),
        target_retention=0.90,
        l0_l1_l2_ratio=(0.35, 0.40, 0.25),
    ),
    "high_school": GradeBandSpec(
        grade_band="high_school",
        t_bar=2.5,
        session_minutes_range=(25, 30),
        target_retention=0.90,
        l0_l1_l2_ratio=(0.20, 0.40, 0.40),
    ),
    "university": GradeBandSpec(
        grade_band="university",
        t_bar=3.5,
        session_minutes_range=(30, 40),
        target_retention=0.88,
        l0_l1_l2_ratio=(0.20, 0.35, 0.45),
    ),
}

_DAY_SECONDS = 86400.0

_KAOYAN_TRACK_LABELS: dict[str, tuple[str, str]] = {
    "M1": ("考研数一", "Grad Math I"),
    "M2": ("考研数二", "Grad Math II"),
    "M3": ("考研数三", "Grad Math III"),
}
_KAOYAN_UPROB_M2_NOTICE_ZH = (
    "考研数学二不考概率论与数理统计，建议切回高等数学或线性代数专注提分"
)
_KAOYAN_UPROB_M2_NOTICE_EN = (
    "Grad Math II does not cover Probability & Statistics; "
    "consider switching to Calculus or Linear Algebra to focus your prep."
)


def _resolve_kaoyan_track_pruning(
    curriculum_plan: CurriculumPlanV2,
    learner_profile: LearnerProfile,
    *,
    registry: AtlasRegistry | None = None,
) -> tuple[KaoyanTrack | None, int | None, int | None, str, str, list[str]]:
    """Compute Kaoyan track pruning metadata at Sub-KC granularity."""
    subject_id = str(getattr(curriculum_plan, "subject_id", "") or "").strip()
    if subject_id not in UNIV_MATH_SUBJECTS:
        return None, None, None, "", "", []

    raw_track = getattr(learner_profile, "kaoyan_track", None)
    clean_track = str(raw_track or "").strip()
    if not clean_track or clean_track.lower() == "all":
        norm_track: KaoyanTrack = "all"
    elif clean_track.upper() in {"M1", "M2", "M3"}:
        norm_track = clean_track.upper()  # type: ignore[assignment]
    else:
        norm_track = "all"

    reg = registry
    if reg is None:
        try:
            reg = get_atlas_registry()
        except Exception:
            reg = None

    ordered_kc_ids: list[str] = []
    seen_ids: set[str] = set()
    topic_tracks_by_kc: dict[str, list[str]] = {}
    for unit in curriculum_plan.units:
        for topic in unit.topics:
            t_tracks = list(getattr(topic, "kaoyan_tracks", ()) or ())
            for kid in topic.sub_kc_ids:
                if kid not in topic_tracks_by_kc:
                    topic_tracks_by_kc[kid] = t_tracks
                if kid not in seen_ids:
                    seen_ids.add(kid)
                    ordered_kc_ids.append(kid)
        for tier_key in ("A", "B", "C"):
            for kid in unit.kc_tiers.get(tier_key, ()):  # type: ignore[arg-type]
                if kid not in seen_ids:
                    seen_ids.add(kid)
                    ordered_kc_ids.append(kid)

    total_kcs = len(ordered_kc_ids)
    if norm_track == "all":
        return "all", total_kcs, 0, "", "", []

    pruned_ids: list[str] = []
    for kid in ordered_kc_ids:
        kc_tracks: list[str] | None = None
        if reg is not None:
            kc_spec = reg.get_kc_or_none(kid)
            if kc_spec is not None:
                kc_tracks = list(getattr(kc_spec, "kaoyan_tracks", ()) or ())
        if kc_tracks is None:
            kc_tracks = topic_tracks_by_kc.get(kid, [])
        if norm_track not in set(kc_tracks):
            pruned_ids.append(kid)

    pruned_count = len(pruned_ids)
    active_count = max(0, total_kcs - pruned_count)

    if subject_id == "u_prob" and norm_track == "M2":
        notice_zh = _KAOYAN_UPROB_M2_NOTICE_ZH
        notice_en = _KAOYAN_UPROB_M2_NOTICE_EN
    else:
        track_zh, track_en = _KAOYAN_TRACK_LABELS[norm_track]
        notice_zh = f"已按{track_zh}聚焦 {active_count} 个考纲核心技能，自动收起 {pruned_count} 个超纲点"
        notice_en = (
            f"Focused on {active_count} core skills for {track_en}; "
            f"{pruned_count} out-of-track skills tucked aside."
        )

    return norm_track, active_count, pruned_count, notice_zh, notice_en, pruned_ids


class KstFrontierState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    known_set: set[str] = Field(default_factory=set)
    outer_fringe: list[str] = Field(default_factory=list)
    m0_foundation_gaps: list[str] = Field(default_factory=list)


class DueReviewCard(BaseModel):
    model_config = ConfigDict(extra="ignore")

    card_id: str = ""
    kc_id: str
    module_id: str = ""
    unit_id: str = ""
    mastery_tier: MasteryTier = "unseen"
    review_count: int = 0
    last_review_at: float | None = None
    effective_anchor_at: float | None = None
    stability: float | None = None
    interval_days: float | None = None
    elapsed_days: float | None = None
    est_minutes: float | None = None
    difficulty: float | None = None
    due_at: float | None = None
    lapse_count: int = 0
    is_near_due: bool = False


# Active Domino Compression constants (aligned with Math Academy FIRe circuit breaker)
DOMINO_MIN_COVERED_PREREQS = 2
DOMINO_BONUS_PER_WEIGHTED_PREREQ = 0.14
DOMINO_MAX_BONUS = 0.45
DOMINO_HIGH_DIFFICULTY_NORM_THRESHOLD = 0.65
DOMINO_HIGH_RISK_THRESHOLD = 0.55
DOMINO_NEAR_DUE_WINDOW_DAYS = 2.0
DOMINO_MAX_NEAR_DUE_WINDOW_DAYS = 7.0


def _domino_near_due_window_days(stability_days: float | None) -> float:
    """Proportional near-due lookahead window (2..7d, up to 35% of stability)."""
    stab = max(0.0, float(stability_days or 0.0))
    return max(
        DOMINO_NEAR_DUE_WINDOW_DAYS,
        min(DOMINO_MAX_NEAR_DUE_WINDOW_DAYS, 0.35 * stab),
    )


def build_prerequisite_map(
    curriculum_plan: CurriculumPlanV2 | None = None,
    *,
    registry: AtlasRegistry | None = None,
    progress: LearningProgress | None = None,
    prerequisite_map: Mapping[str, Sequence[str]] | None = None,
    extra_kc_ids: Sequence[str] = (),
) -> dict[str, list[str]]:
    """Collect a deduplicated, cycle-safe ``kc_id -> [prereq_kc_id, ...]`` map."""
    merged: dict[str, list[str]] = {}

    def _add(kc_id: str, prereqs: Sequence[str]) -> None:
        clean_kc = str(kc_id or "").strip()
        if not clean_kc:
            return
        bucket = merged.setdefault(clean_kc, [])
        for raw_p in prereqs:
            clean_p = str(raw_p or "").strip()
            if clean_p and clean_p != clean_kc and clean_p not in bucket:
                bucket.append(clean_p)

    if prerequisite_map is not None:
        for k, vals in prerequisite_map.items():
            _add(str(k), vals)

    if progress is not None:
        id_to_canonical: dict[str, str] = {}
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                canonical = kp.atlas_kc_id or kp.id
                id_to_canonical[kp.id] = canonical
                if kp.atlas_kc_id:
                    id_to_canonical[kp.atlas_kc_id] = canonical
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                canonical = kp.atlas_kc_id or kp.id
                resolved_prereqs = [
                    id_to_canonical.get(pid, pid)
                    for pid in (*(kp.prerequisite_ids or ()), *(kp.atlas_prerequisite_ids or ()))
                ]
                _add(canonical, resolved_prereqs)

    if registry is not None:
        probe_ids: set[str] = set(str(k).strip() for k in extra_kc_ids if str(k).strip())
        if curriculum_plan is not None:
            for u in curriculum_plan.units:
                for tier_k in ("A", "B", "C"):
                    probe_ids.update(u.kc_tiers.get(tier_k, ()))  # type: ignore[arg-type]
                for t in u.topics:
                    probe_ids.update(t.sub_kc_ids)
        for kid in sorted(probe_ids):
            try:
                spec = registry.get_kc_or_none(kid)
            except Exception:  # noqa: BLE001
                spec = None
            if spec is not None and getattr(spec, "prerequisite_ids", None):
                _add(kid, spec.prerequisite_ids)

    return {k: v for k, v in merged.items() if v}


def _two_hop_prereqs_with_hops(
    kc_id: str,
    prerequisite_map: Mapping[str, Sequence[str]],
) -> dict[str, int]:
    """Return ``{prereq_kc_id: min_hop}`` within 2 prerequisite hops, strictly cycle-safe."""
    out: dict[str, int] = {}
    for p1 in prerequisite_map.get(kc_id, ()):
        if not p1 or p1 == kc_id:
            continue
        out[p1] = min(out.get(p1, 99), 1)
        for p2 in prerequisite_map.get(p1, ()):
            if not p2 or p2 == kc_id or p2 == p1:
                continue
            out[p2] = min(out.get(p2, 99), 2)
    return out


def _normalize_card_difficulty(raw_d: float | None) -> float:
    if raw_d is None:
        return 0.3
    val = float(raw_d)
    if val > 1.0:
        return max(0.0, min(1.0, (min(10.0, val) - 1.0) / 9.0))
    return max(0.0, min(1.0, val))


def _discipline_for_subject(subject_id: str) -> DisciplineFamily:
    sid = str(subject_id or "").strip().lower()
    if "chem" in sid:
        return "chemistry"
    if "phys" in sid:
        return "physics"
    if "bio" in sid:
        return "biology"
    return "math"


def _normalize_grade_band(raw: str | None) -> GradeBand:
    clean = str(raw or "").strip().lower()
    if clean in GRADE_BAND_CONFIG:
        return clean  # type: ignore[return-value]
    if "univ" in clean or "college" in clean:
        return "university"
    if "high" in clean:
        return "high_school"
    return "junior_high"


def curriculum_plan_for_subject(
    subject_id: str,
    *,
    registry: AtlasRegistry | None = None,
) -> CurriculumPlanV2:
    """Return a v2 :class:`CurriculumPlanV2` or synthesize one from v1 ``SubjectSpec``/``AtlasKcSpec``."""
    reg = registry or get_atlas_registry()
    v2_plan = reg.get_v2_plan(subject_id)
    if v2_plan is not None:
        return v2_plan

    subj = reg.get_subject_or_none(subject_id)
    kcs = reg.iter_subject_kcs(subject_id) if subj is not None else []
    disc = _discipline_for_subject(subject_id)
    grade_band = _normalize_grade_band(subj.grade_band if subj else "junior_high")

    grouped: dict[str, list[AtlasKcSpec]] = {}
    for kc in kcs:
        uid = kc.unit_id or kc.module_id or f"{subject_id}.u01"
        grouped.setdefault(uid, []).append(kc)

    units: list[AtlasUnitV2] = []
    if subj is not None and subj.modules:
        for order_idx, mod in enumerate(subj.modules, start=1):
            mod_kcs = grouped.get(mod.module_id, [])
            kc_tiers: dict[KnowledgeTier, list[str]] = {"A": [], "B": [], "C": []}
            total_min = 0
            sub_ids: list[str] = []
            for kc in mod_kcs:
                t_key: KnowledgeTier = kc.tier if kc.tier in {"A", "B", "C"} else "A"
                kc_tiers[t_key].append(kc.atlas_kc_id)
                total_min += max(1, int(kc.est_minutes or 6))
                sub_ids.append(kc.atlas_kc_id)
            units.append(
                AtlasUnitV2(
                    unit_id=mod.module_id,
                    module_id=mod.module_id,
                    order=mod.order or order_idx,
                    name_zh=mod.name_zh,
                    core_literacy_goals_zh=[mod.objective_zh] if mod.objective_zh else [mod.name_zh],
                    kc_tiers=kc_tiers,
                    recommended_hours=round(total_min / 60.0, 2),
                    topics=[
                        AtlasTopicV2(
                            topic_id=f"{mod.module_id}.t01",
                            unit_id=mod.module_id,
                            title_zh=mod.name_zh,
                            est_minutes=total_min,
                            sub_kc_ids=sub_ids,
                        )
                    ],
                )
            )
    else:
        for order_idx, (uid, mod_kcs) in enumerate(grouped.items(), start=1):
            kc_tiers = {"A": [], "B": [], "C": []}
            total_min = 0
            sub_ids = []
            for kc in mod_kcs:
                t_key = kc.tier if kc.tier in {"A", "B", "C"} else "A"
                kc_tiers[t_key].append(kc.atlas_kc_id)
                total_min += max(1, int(kc.est_minutes or 6))
                sub_ids.append(kc.atlas_kc_id)
            units.append(
                AtlasUnitV2(
                    unit_id=uid,
                    module_id=uid,
                    order=order_idx,
                    name_zh=uid,
                    kc_tiers=kc_tiers,
                    recommended_hours=round(total_min / 60.0, 2),
                    topics=[
                        AtlasTopicV2(
                            topic_id=f"{uid}.t01",
                            unit_id=uid,
                            title_zh=uid,
                            est_minutes=total_min,
                            sub_kc_ids=sub_ids,
                        )
                    ],
                )
            )

    return CurriculumPlanV2(
        schema_version="synthesized_v1_plan",
        subject_id=subject_id,
        discipline_family=disc,
        grade_band=grade_band,
        units=units,
    )


def validate_zero_tier_c_deadlock(
    curriculum_plan: CurriculumPlanV2,
    *,
    registry: AtlasRegistry | None = None,
) -> list[str]:
    """Verify no Tier-A/B Sub-KC has a hard prerequisite pointing to a Tier-C Sub-KC.

    Returns the validated list of Tier-C Sub-KC IDs; raises ``ValueError`` if a
    structural ``non-C -> C`` dependency deadlock exists.
    """
    tier_by_kc: dict[str, str] = {}
    tier_c_ids: list[str] = []
    for unit in curriculum_plan.units:
        for tier_key in ("A", "B", "C"):
            for kid in unit.kc_tiers.get(tier_key, ()):  # type: ignore[arg-type]
                tier_by_kc[kid] = tier_key
                if tier_key == "C" and kid not in tier_c_ids:
                    tier_c_ids.append(kid)

    reg = registry
    if reg is None:
        try:
            reg = get_atlas_registry()
        except Exception:
            reg = None

    if reg is not None:
        for kid, t_val in list(tier_by_kc.items()):
            kc = reg.get_kc_or_none(kid)
            if kc is None:
                continue
            if t_val in {"A", "B"}:
                for prereq_id in kc.prerequisite_ids:
                    prereq_tier = tier_by_kc.get(prereq_id)
                    if prereq_tier is None:
                        p_kc = reg.get_kc_or_none(prereq_id)
                        prereq_tier = str(p_kc.tier) if p_kc is not None else ""
                    if prereq_tier == "C":
                        raise ValueError(
                            f"Tier-C folding deadlock detected: {t_val}-tier KC {kid!r} "
                            f"hard-depends on C-tier KC {prereq_id!r}."
                        )
    return tier_c_ids


def _extract_kc_and_module(card: DueReviewCard | Mapping[str, Any]) -> tuple[str, str]:
    if isinstance(card, DueReviewCard):
        raw_kc = card.kc_id.strip()
        raw_mod = (card.module_id or card.unit_id).strip()
    else:
        raw_kc = str(card.get("kc_id") or card.get("knowledge_point_id") or "").strip()
        raw_mod = str(card.get("module_id") or card.get("unit_id") or "").strip()

    if not raw_mod and "." in raw_kc:
        parts = [p for p in raw_kc.split(".") if p]
        if len(parts) >= 2 and (parts[1].lower().startswith("m") or parts[1].lower().startswith("u")):
            raw_mod = f"{parts[0]}.{parts[1]}"
        else:
            raw_mod = parts[0]
    if not raw_mod:
        raw_mod = raw_kc
    return raw_kc.casefold(), raw_mod.casefold()


def _card_to_scheduler_state(card: DueReviewCard | Mapping[str, Any], *, now: float) -> tuple[dict[str, Any], float, str]:
    if isinstance(card, DueReviewCard):
        review_count = card.review_count
        last_review_at = card.last_review_at
        effective_anchor_at = card.effective_anchor_at
        stability = card.stability
        interval_days = card.interval_days
        explicit_elapsed = card.elapsed_days
        tier = card.mastery_tier
    else:
        review_count = int(card.get("review_count") or 0)
        last_review_at = card.get("last_review_at")
        effective_anchor_at = card.get("effective_anchor_at")
        stability = card.get("stability")
        interval_days = card.get("interval_days")
        explicit_elapsed = card.get("elapsed_days")
        tier = str(card.get("mastery_tier") or "unseen")  # type: ignore[assignment]

    if explicit_elapsed is not None and last_review_at is None and effective_anchor_at is None:
        anchor = float(now) - max(0.0, float(explicit_elapsed)) * _DAY_SECONDS
        effective_anchor_at = anchor
        if review_count <= 0:
            review_count = 1
    else:
        anchor = None
        if last_review_at is not None and effective_anchor_at is not None:
            anchor = max(float(last_review_at), float(effective_anchor_at))
        elif effective_anchor_at is not None:
            anchor = float(effective_anchor_at)
        elif last_review_at is not None:
            anchor = float(last_review_at)

    elapsed_days = (
        max(0.0, float(explicit_elapsed))
        if explicit_elapsed is not None
        else (max(0.0, (float(now) - float(anchor)) / _DAY_SECONDS) if anchor is not None else 0.0)
    )
    state: dict[str, Any] = {
        "review_count": review_count,
        "last_review_at": last_review_at,
        "effective_anchor_at": effective_anchor_at,
        "stability": stability,
        "interval_days": interval_days,
    }
    return state, elapsed_days, str(tier)


class DailyBudgetAllocator:
    """Meso-level 3-grade-band daily budget allocator, FSRS-6 risk scorer & interleaver."""

    @staticmethod
    def grade_band_spec(grade_band: str | None) -> GradeBandSpec:
        return GRADE_BAND_CONFIG[_normalize_grade_band(grade_band)]

    @staticmethod
    def split_daily_buckets(
        daily_budget: int,
        w_new: float,
        w_inter: float,
    ) -> tuple[int, int, int]:
        total = max(0, int(daily_budget))
        b_new = int(total * float(w_new))
        b_inter = int(total * float(w_inter))
        b_delay = max(0, total - b_new - b_inter)
        return b_new, b_inter, b_delay

    @classmethod
    def compute_overdue_cap(
        cls,
        daily_budget: int,
        w_inter: float,
        w_delay: float,
        *,
        grade_band: str = "junior_high",
        w_new: float | None = None,
    ) -> int:
        spec = cls.grade_band_spec(grade_band)
        if w_new is not None:
            _, b_inter, b_delay = cls.split_daily_buckets(daily_budget, w_new, w_inter)
        else:
            b_inter = int(daily_budget * float(w_inter))
            b_delay = int(daily_budget * float(w_delay))
        return max(3, math.floor((b_inter + b_delay) / spec.t_bar))

    @staticmethod
    def compute_forgetting_risk(
        card: DueReviewCard | Mapping[str, Any],
        *,
        now: float,
        weights: Sequence[float] | None = None,
    ) -> float:
        state, elapsed_days, mastery_tier = _card_to_scheduler_state(card, now=now)
        retrievability = compute_card_retrievability(state, float(now), weights=weights)
        risk = max(0.0, 1.0 - float(retrievability))
        if mastery_tier == "provisional_mastered" and elapsed_days >= 7.0:
            risk += 0.25
        return round(risk, 6)

    @staticmethod
    def interleave_due_cards(
        cards: list[DueReviewCard],
        *,
        max_items: int,
        min_kcs: int = 3,
        min_modules: int = 2,
    ) -> list[DueReviewCard]:
        """Cross-module & cross-KC interleaving supporting both ``uNN`` and ``mNN`` IDs."""
        if max_items <= 0 or not cards:
            return []
        if len(cards) == 1 or max_items == 1:
            return list(cards[:max_items])

        buckets: dict[tuple[str, str], deque[DueReviewCard]] = {}
        first_pos: dict[tuple[str, str], int] = {}
        kc_remaining: dict[str, int] = {}
        distinct_kcs: set[str] = set()
        distinct_mods: set[str] = set()
        for idx, card in enumerate(cards):
            kc, mod = _extract_kc_and_module(card)
            key = (mod, kc)
            if key not in buckets:
                buckets[key] = deque()
                first_pos[key] = idx
            buckets[key].append(card)
            kc_remaining[kc] = kc_remaining.get(kc, 0) + 1
            distinct_kcs.add(kc)
            distinct_mods.add(mod)

        interleaved: list[DueReviewCard] = []
        kc_picked: dict[str, int] = {}
        mod_picked: dict[str, int] = {}
        used_kcs: set[str] = set()
        used_mods: set[str] = set()
        prev_kc: str | None = None
        prev_mod: str | None = None
        total_target = min(max_items, len(cards))
        need_mod_div = len(distinct_mods) >= min_modules and total_target >= min_modules
        need_kc_div = len(distinct_kcs) >= min_kcs and total_target >= min_kcs

        def _future_health(cand_kc: str, rem_after: int, total_rem_after: int) -> tuple[int, int]:
            if rem_after <= 0:
                return (1, 0)
            max_cand = rem_after // 2
            max_other = (rem_after + 1) // 2
            total_cap = 0
            excess_adj = 0
            all_must_fit = total_rem_after <= rem_after
            for k_name, cnt in kc_remaining.items():
                eff_cnt = cnt - 1 if k_name == cand_kc else cnt
                if eff_cnt <= 0:
                    continue
                cap = max_cand if k_name == cand_kc else max_other
                total_cap += min(eff_cnt, cap)
                if all_must_fit:
                    other_cnt = total_rem_after - eff_cnt
                    allowed_non_adj = other_cnt if k_name == cand_kc else (other_cnt + 1)
                    if eff_cnt > allowed_non_adj:
                        excess_adj += eff_cnt - allowed_non_adj
            if total_cap >= rem_after:
                return (1, 0)
            return (0, -(excess_adj if all_must_fit else max(0, rem_after - total_cap)))

        while len(interleaved) < total_target:
            candidates = [k for k, q in buckets.items() if q]
            if not candidates:
                break
            rem_after = total_target - len(interleaved) - 1
            total_rem_after = sum(kc_remaining.values()) - 1

            def _score(key: tuple[str, str]) -> tuple[int, int, int, int, int, int, int, int, int, int]:
                mod, kc = key
                diff_kc = 1 if kc != prev_kc else 0
                no_trap, neg_adj = _future_health(kc, rem_after, total_rem_after)
                diff_mod = 1 if mod != prev_mod else 0
                new_mod = 1 if (need_mod_div and len(used_mods) < min_modules and mod not in used_mods) else 0
                new_kc = 1 if (need_kc_div and len(used_kcs) < min_kcs and kc not in used_kcs) else 0
                return (
                    diff_kc,
                    no_trap,
                    neg_adj,
                    diff_mod,
                    new_mod,
                    new_kc,
                    -kc_picked.get(kc, 0),
                    -mod_picked.get(mod, 0),
                    len(buckets[key]),
                    -first_pos[key],
                )

            best_key = max(candidates, key=_score)
            best_mod, best_kc = best_key
            interleaved.append(buckets[best_key].popleft())
            kc_remaining[best_kc] = max(0, kc_remaining.get(best_kc, 0) - 1)
            kc_picked[best_kc] = kc_picked.get(best_kc, 0) + 1
            mod_picked[best_mod] = mod_picked.get(best_mod, 0) + 1
            used_kcs.add(best_kc)
            used_mods.add(best_mod)
            prev_kc = best_kc
            prev_mod = best_mod

        return interleaved

    @classmethod
    def compute_domino_compression(
        cls,
        due_cards: Sequence[DueReviewCard],
        *,
        prerequisite_map: Mapping[str, Sequence[str]] | None,
        now: float,
        max_items: int,
        near_due_cards: Sequence[DueReviewCard] = (),
        weights: Sequence[float] | None = None,
    ) -> dict[str, Any]:
        """Select higher-order composite review nodes that knock out >=2 due/near-due prerequisites.

        Uses marginal-gain greedy set-cover scoring so shared prerequisites are never double-counted,
        excludes high-difficulty / high-forgetting-risk / 7d delayed-unlock prerequisites (forcing
        explicit review consistent with Math Academy FIRe ``speed < 1``), and only suppresses
        prerequisites whose covering composite node is actually chosen for today's queue.
        """
        if not prerequisite_map or max_items <= 0 or not due_cards:
            return {
                "selected_domino_cards": [],
                "suppressed_kc_ids": set(),
                "covered_kc_ids": set(),
                "protected_high_risk_prereqs": [],
                "boosted_nodes": {},
                "redundant_reviews_saved": 0,
                "reason_zh": "",
                "reason_en": "",
            }

        risk_by_card_id: dict[int, float] = {}
        eligible_coverable_kcs: set[str] = set()
        protected_high_risk_kcs: set[str] = set()
        due_kc_set: set[str] = set()

        def _classify_coverability(card: DueReviewCard, *, is_due: bool) -> None:
            risk = cls.compute_forgetting_risk(card, now=now, weights=weights)
            risk_by_card_id[id(card)] = risk
            _, elapsed_days, tier = _card_to_scheduler_state(card, now=now)
            d_norm = _normalize_card_difficulty(card.difficulty)
            is_delayed_unlock = tier == "provisional_mastered" and elapsed_days >= 7.0
            is_assisted_only = tier == "practiced_assisted"
            is_high_risk_or_hard = (
                d_norm >= DOMINO_HIGH_DIFFICULTY_NORM_THRESHOLD
                or risk >= DOMINO_HIGH_RISK_THRESHOLD
                or (int(card.lapse_count or 0) >= 3 and d_norm >= 0.55)
                or is_delayed_unlock
                or is_assisted_only
            )
            if is_due:
                due_kc_set.add(card.kc_id)
            if is_high_risk_or_hard:
                protected_high_risk_kcs.add(card.kc_id)
                eligible_coverable_kcs.discard(card.kc_id)
            elif card.kc_id not in protected_high_risk_kcs:
                eligible_coverable_kcs.add(card.kc_id)

        for c in due_cards:
            _classify_coverability(c, is_due=True)
        for c in near_due_cards:
            _classify_coverability(c, is_due=False)

        if len(eligible_coverable_kcs) < DOMINO_MIN_COVERED_PREREQS:
            return {
                "selected_domino_cards": [],
                "suppressed_kc_ids": set(),
                "covered_kc_ids": set(),
                "protected_high_risk_prereqs": sorted(protected_high_risk_kcs),
                "boosted_nodes": {},
                "redundant_reviews_saved": 0,
                "reason_zh": "",
                "reason_en": "",
            }

        # Precompute 2-hop prerequisite coverage map for all candidate cards (due + near-due).
        candidates: list[tuple[DueReviewCard, bool, dict[str, int]]] = []
        seen_cand_kcs: set[str] = set()
        for c in due_cards:
            if c.kc_id in seen_cand_kcs:
                continue
            if c.mastery_tier == "practiced_assisted":
                continue
            prereqs = _two_hop_prereqs_with_hops(c.kc_id, prerequisite_map)
            if len(prereqs) >= DOMINO_MIN_COVERED_PREREQS:
                candidates.append((c, True, prereqs))
                seen_cand_kcs.add(c.kc_id)
        for c in near_due_cards:
            if c.kc_id in seen_cand_kcs:
                continue
            if c.mastery_tier == "practiced_assisted":
                continue
            # Anti-grinding guard: never pull forward a composite node reviewed < 24h ago.
            _, elapsed_c, _ = _card_to_scheduler_state(c, now=now)
            if c.last_review_at is not None and elapsed_c < 1.0:
                continue
            # Only promote near-due cards within their proportional lookahead window (or explicitly flagged).
            if c.due_at is not None and not c.is_near_due:
                win_days = _domino_near_due_window_days(c.stability or c.interval_days)
                if float(c.due_at) > float(now) + win_days * _DAY_SECONDS:
                    continue
            prereqs = _two_hop_prereqs_with_hops(c.kc_id, prerequisite_map)
            if len(prereqs) >= DOMINO_MIN_COVERED_PREREQS:
                candidates.append((c, False, prereqs))
                seen_cand_kcs.add(c.kc_id)

        if not candidates:
            return {
                "selected_domino_cards": [],
                "suppressed_kc_ids": set(),
                "covered_kc_ids": set(),
                "protected_high_risk_prereqs": sorted(protected_high_risk_kcs),
                "boosted_nodes": {},
                "redundant_reviews_saved": 0,
                "reason_zh": "",
                "reason_en": "",
            }

        selected_domino_cards: list[DueReviewCard] = []
        selected_ids: set[int] = set()
        selected_kcs: set[str] = set()
        covered_kcs: set[str] = set()
        boosted_nodes: dict[str, dict[str, Any]] = {}

        while len(selected_domino_cards) < max_items:
            best_choice: tuple[float, int, float, DueReviewCard, list[tuple[str, int]], float, float] | None = None
            for card, is_due_card, prereq_hops in candidates:
                if id(card) in selected_ids or card.kc_id in covered_kcs:
                    continue
                uncovered_hits = [
                    (p_kc, hop)
                    for p_kc, hop in prereq_hops.items()
                    if p_kc in eligible_coverable_kcs and p_kc not in covered_kcs and p_kc not in selected_kcs
                ]
                # Near-due composite nodes earn early promotion when they cover at least 1
                # already-due prerequisite AND >=2 total due/near-due prerequisites (eliminating
                # staggered day-by-day prerequisite drilling).
                if not is_due_card:
                    due_hits = [p_kc for p_kc, _ in uncovered_hits if p_kc in due_kc_set]
                    if len(due_hits) < 1:
                        continue
                if len(uncovered_hits) < DOMINO_MIN_COVERED_PREREQS:
                    continue
                eff_cov = sum(1.0 if hop == 1 else 0.5 for _, hop in uncovered_hits)
                bonus = round(min(DOMINO_MAX_BONUS, DOMINO_BONUS_PER_WEIGHTED_PREREQ * eff_cov), 4)
                base_r = risk_by_card_id.get(id(card), 0.0)
                total_score = round(base_r + bonus, 6)
                key = (total_score, len(uncovered_hits), base_r)
                if best_choice is None or key > (best_choice[0], best_choice[1], best_choice[2]):
                    best_choice = (total_score, len(uncovered_hits), base_r, card, uncovered_hits, bonus, eff_cov)

            if best_choice is None:
                break

            total_score, _, base_r, best_card, uncovered_hits, bonus, eff_cov = best_choice
            # Never displace emergency non-domino cards whose risk strictly exceeds this composite score,
            # excluding prerequisites that selecting best_card itself immediately covers.
            candidate_covered = {p_kc for p_kc, _ in uncovered_hits}
            uncovered_due_emergencies = sum(
                1
                for c in due_cards
                if id(c) not in selected_ids
                and c.kc_id != best_card.kc_id
                and c.kc_id not in covered_kcs
                and c.kc_id not in candidate_covered
                and risk_by_card_id.get(id(c), 0.0) > total_score + 1e-9
            )
            if len(selected_domino_cards) + uncovered_due_emergencies >= max_items:
                break

            selected_domino_cards.append(best_card)
            selected_ids.add(id(best_card))
            selected_kcs.add(best_card.kc_id)
            hop1 = sorted(p for p, h in uncovered_hits if h == 1)
            hop2 = sorted(p for p, h in uncovered_hits if h == 2)
            all_cov = sorted(p for p, _ in uncovered_hits)
            covered_kcs.update(all_cov)
            boosted_nodes[best_card.kc_id] = {
                "base_risk": round(base_r, 4),
                "domino_bonus": bonus,
                "total_score": round(total_score, 4),
                "effective_coverage": round(eff_cov, 2),
                "covered_prereqs": all_cov,
                "hop1_prereqs": hop1,
                "hop2_prereqs": hop2,
                "promoted_from_near_due": best_card.kc_id not in due_kc_set,
                "reason_zh": f"复习该综合节点可顺带巩固 {len(all_cov)} 项关联前置基础",
                "reason_en": f"Reviewing this composite skill reinforces {len(all_cov)} due prerequisites.",
            }

        suppressed_due_kcs = {kc for kc in covered_kcs if kc in due_kc_set}
        saved_count = len(suppressed_due_kcs)
        if selected_domino_cards and saved_count > 0:
            reason_zh = (
                f"优先安排 {len(selected_domino_cards)} 项高阶综合复习，"
                f"顺带巩固 {saved_count} 项到期前置基础并减少重复刷题"
            )
            reason_en = (
                f"Prioritizing {len(selected_domino_cards)} composite review(s) that reinforce "
                f"{saved_count} due prerequisites to reduce redundant practice."
            )
        else:
            reason_zh = ""
            reason_en = ""

        return {
            "selected_domino_cards": selected_domino_cards,
            "suppressed_kc_ids": suppressed_due_kcs,
            "covered_kc_ids": set(covered_kcs),
            "protected_high_risk_prereqs": sorted(protected_high_risk_kcs),
            "boosted_nodes": boosted_nodes,
            "redundant_reviews_saved": saved_count,
            "reason_zh": reason_zh,
            "reason_en": reason_en,
        }

    @classmethod
    def allocate_day(
        cls,
        *,
        day_index: int,
        daily_budget: int,
        w_new: float,
        w_inter: float,
        m0_cap: float,
        grade_band: str,
        due_pool: list[DueReviewCard],
        m0_queue: deque[str],
        new_queue: deque[tuple[str, float]],
        unit_exit_lookup: Mapping[str, str] | None = None,
        now: float,
        weights: Sequence[float] | None = None,
        prerequisite_map: Mapping[str, Sequence[str]] | None = None,
        near_due_pool: list[DueReviewCard] | None = None,
        domino_report: dict[str, Any] | None = None,
    ) -> DailyPlanSlot:
        spec = cls.grade_band_spec(grade_band)
        b_new, b_inter, b_delay = cls.split_daily_buckets(daily_budget, w_new, w_inter)
        c_due = cls.compute_overdue_cap(
            daily_budget, w_inter, 1.0 - w_new - w_inter, grade_band=grade_band, w_new=w_new
        )

        # Rank remaining due cards by FSRS-6 forgetting risk + 7d delayed-unlock boost
        scored: list[tuple[float, int, DueReviewCard]] = []
        for idx, card in enumerate(due_pool):
            risk = cls.compute_forgetting_risk(card, now=now, weights=weights)
            scored.append((risk, -idx, card))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        ranked_due = [item[2] for item in scored]

        due_budget_remaining = c_due
        delayed_max = min(due_budget_remaining, max(0, math.floor(b_delay / spec.t_bar)))
        delayed_cards: list[DueReviewCard] = []
        remaining_after_delay: list[DueReviewCard] = []

        for card in ranked_due:
            _, elapsed_days, tier = _card_to_scheduler_state(card, now=now)
            if (
                len(delayed_cards) < delayed_max
                and tier == "provisional_mastered"
                and elapsed_days >= 7.0
            ):
                delayed_cards.append(card)
            else:
                remaining_after_delay.append(card)

        due_budget_remaining = max(0, due_budget_remaining - len(delayed_cards))
        unused_delay_min = max(0.0, float(b_delay) - len(delayed_cards) * spec.t_bar)
        effective_inter_min = float(b_inter) + unused_delay_min
        inter_max = min(
            due_budget_remaining,
            max(0, math.floor(effective_inter_min / spec.t_bar)),
        )

        domino_info = cls.compute_domino_compression(
            remaining_after_delay,
            prerequisite_map=prerequisite_map,
            now=now,
            max_items=inter_max,
            near_due_cards=near_due_pool or (),
            weights=weights,
        )
        chosen_domino: list[DueReviewCard] = domino_info["selected_domino_cards"]
        suppressed_kcs: set[str] = domino_info["suppressed_kc_ids"]

        if chosen_domino:
            chosen_domino_ids = {id(c) for c in chosen_domino}
            unsuppressed_rest = [
                c
                for c in remaining_after_delay
                if id(c) not in chosen_domino_ids and c.kc_id not in suppressed_kcs
            ]
            fill_max = max(0, inter_max - len(chosen_domino))
            fill_cards = (
                cls.interleave_due_cards(
                    unsuppressed_rest,
                    max_items=fill_max,
                    min_kcs=3,
                    min_modules=2,
                )
                if fill_max > 0
                else []
            )
            inter_cards = cls.interleave_due_cards(
                [*chosen_domino, *fill_cards],
                max_items=inter_max,
                min_kcs=3,
                min_modules=2,
            )
        else:
            inter_cards = cls.interleave_due_cards(
                remaining_after_delay,
                max_items=inter_max,
                min_kcs=3,
                min_modules=2,
            )

        if domino_report is not None:
            domino_report.clear()
            domino_report.update(
                {
                    "boosted_nodes": domino_info["boosted_nodes"],
                    "suppressed_kc_ids": sorted(suppressed_kcs),
                    "protected_high_risk_prereqs": domino_info["protected_high_risk_prereqs"],
                    "redundant_reviews_saved": domino_info["redundant_reviews_saved"],
                    "reason_zh": domino_info["reason_zh"],
                    "reason_en": domino_info["reason_en"],
                }
            )

        consumed_ids = {id(c) for c in delayed_cards} | {id(c) for c in inter_cards}
        if suppressed_kcs:
            consumed_ids |= {
                id(c) for c in remaining_after_delay if c.kc_id in suppressed_kcs
            }
        due_pool[:] = [c for c in ranked_due if id(c) not in consumed_ids]
        if near_due_pool is not None and chosen_domino:
            chosen_near_ids = {id(c) for c in chosen_domino}
            covered_all_kcs: set[str] = set(domino_info.get("covered_kc_ids") or ())
            near_due_pool[:] = [
                c
                for c in near_due_pool
                if id(c) not in chosen_near_ids and c.kc_id not in covered_all_kcs
            ]

        # New / M0 patch buckets
        m0_min = min(b_new, int(daily_budget * float(m0_cap))) if m0_queue else 0
        m0_kcs: list[str] = []
        m0_used = 0.0
        while m0_queue and (m0_used + spec.t_bar <= m0_min or (m0_min > 0 and not m0_kcs)):
            m0_kcs.append(m0_queue.popleft())
            m0_used += spec.t_bar

        new_rem_min = max(0.0, float(b_new - m0_min))
        new_kcs: list[str] = []
        new_used = 0.0
        while new_queue:
            kid, est_min = new_queue[0]
            step_min = max(1.0, float(est_min or spec.t_bar))
            if new_kcs and new_used + step_min > new_rem_min:
                break
            if not new_kcs and new_rem_min < 1.0:
                break
            new_queue.popleft()
            new_kcs.append(kid)
            new_used += step_min

        checkpoint_id: str | None = None
        if unit_exit_lookup and new_kcs:
            for kid in reversed(new_kcs):
                if kid in unit_exit_lookup:
                    checkpoint_id = unit_exit_lookup[kid]
                    break

        return DailyPlanSlot(
            day_index=day_index,
            budget_minutes=daily_budget,
            buckets={"new_min": b_new, "interleave_min": b_inter, "delayed_min": b_delay},
            m0_patch_kcs=m0_kcs,
            new_lesson_kcs=new_kcs,
            interleave_review_kcs=[c.kc_id for c in inter_cards],
            delayed_recall_kcs=[c.kc_id for c in delayed_cards],
            unit_checkpoint_id=checkpoint_id,
        )


class AntiBurnoutRescheduler:
    """Automatic anti-burnout throttling & Sub-KC Tier-C elastic folding."""

    NOTICE_ZH = (
        "已为你自动顺延次要拔高内容，并将待复习题目平滑分散到未来 3–5 天，先稳住最容易忘的核心点。"
    )
    NOTICE_EN = (
        "We gently deferred optional enrichment topics and spread your review items across "
        "the next 3–5 days so you can lock in core essentials without overload."
    )

    @staticmethod
    def should_trigger(
        telemetry: WeeklyTelemetry,
        *,
        due_count: int,
        c_due: int,
    ) -> bool:
        return (
            int(telemetry.days_inactive) >= 3
            or float(telemetry.unit_time_ratio) >= 1.5
            or int(due_count) > int(c_due)
            or int(telemetry.overdue_count) > int(c_due)
        )

    @staticmethod
    def collect_unmastered_tier_c_sub_kcs(
        curriculum_plan: CurriculumPlanV2,
        known_set: set[str],
        *,
        registry: AtlasRegistry | None = None,
        excluded_kc_ids: set[str] | frozenset[str] = frozenset(),
    ) -> list[str]:
        tier_c_ids = validate_zero_tier_c_deadlock(curriculum_plan, registry=registry)
        return [
            kid
            for kid in tier_c_ids
            if kid not in known_set and kid not in excluded_kc_ids
        ]

    @classmethod
    def reschedule(
        cls,
        *,
        study_goal: StudyGoal,
        w_new: float,
        w_inter: float,
        w_delay: float,
        curriculum_plan: CurriculumPlanV2,
        known_set: set[str],
        telemetry: WeeklyTelemetry,
        due_count: int,
        c_due: int,
        weekly_minutes_budget: int,
        weeks_to_exam: float | None = None,
        registry: AtlasRegistry | None = None,
        excluded_kc_ids: set[str] | frozenset[str] = frozenset(),
    ) -> tuple[float, float, float, list[str], bool, str, str]:
        burnout_triggered = cls.should_trigger(telemetry, due_count=due_count, c_due=c_due)

        remaining_a_b_hours = 0.0
        for unit in curriculum_plan.units:
            a_b_kcs = list(unit.kc_tiers.get("A", ())) + list(unit.kc_tiers.get("B", ()))
            if not a_b_kcs:
                continue
            active_a_b = [kid for kid in a_b_kcs if kid not in excluded_kc_ids]
            if not active_a_b:
                continue
            unmastered = sum(1 for kid in active_a_b if kid not in known_set)
            ratio = unmastered / max(1, len(a_b_kcs))
            remaining_a_b_hours += float(unit.recommended_hours or 0.0) * ratio

        days_to_exam = (float(weeks_to_exam) * 7.0) if weeks_to_exam is not None else None
        behind_over_20pct = bool(
            c_due > 0 and int(telemetry.overdue_count or 0) > int(round(c_due * 1.2))
        )
        compress_c_tier = (
            (study_goal == "exam_sprint")
            or (days_to_exam is not None and days_to_exam < 90.0)
            or behind_over_20pct
            or (
                weeks_to_exam is not None
                and weeks_to_exam > 0
                and remaining_a_b_hours > float(weeks_to_exam) * (weekly_minutes_budget / 60.0)
            )
        )

        deferred_c_kcs: list[str] = []
        if burnout_triggered or compress_c_tier:
            deferred_c_kcs = cls.collect_unmastered_tier_c_sub_kcs(
                curriculum_plan,
                known_set,
                registry=registry,
                excluded_kc_ids=excluded_kc_ids,
            )

        if burnout_triggered:
            w_new = min(w_new, 0.25 if study_goal == "exam_sprint" else 0.40)
            w_inter = min(0.50, w_inter + 0.10)
            w_delay = round(max(0.05, 1.0 - w_new - w_inter), 4)
            return (
                w_new,
                w_inter,
                w_delay,
                deferred_c_kcs,
                True,
                cls.NOTICE_ZH,
                cls.NOTICE_EN,
            )

        return w_new, w_inter, w_delay, deferred_c_kcs, False, "", ""

    @staticmethod
    def sync_folded_state_to_progress(
        progress: LearningProgress,
        deferred_c_kcs: Sequence[str],
        *,
        collapse_tier_c: bool = False,
    ) -> LearningProgress:
        """Persist Sub-KC Tier-C folding into ``LearningProgress`` and prune review queue."""
        existing = list(progress.folded_kc_ids)
        for kid in deferred_c_kcs:
            if kid and kid not in existing:
                existing.append(kid)
        progress.folded_kc_ids = existing

        if collapse_tier_c:
            kept_tiers = [t for t in progress.active_unfolded_tiers if t != "C"]
            progress.active_unfolded_tiers = kept_tiers or ["A"]  # never empty
        rebuild_unfolded_review_queue(progress)
        return progress

    @classmethod
    def plan_gentle_deferral(
        cls,
        deferred_kc_ids: Sequence[str],
        *,
        spread_days: int = 3,
        today: date | None = None,
    ) -> dict[str, Any]:
        """Spread deferred items gently over 2–4 study days without mutating FSRS."""
        clamped_days = max(2, min(4, int(spread_days or 3)))
        ref_day = today or date.today()
        schedule: dict[str, list[str]] = {
            (ref_day + timedelta(days=offset)).isoformat(): []
            for offset in range(1, clamped_days + 1)
        }
        day_keys = list(schedule.keys())
        for idx, kid in enumerate(deferred_kc_ids):
            clean = str(kid or "").strip()
            if clean:
                schedule[day_keys[idx % clamped_days]].append(clean)
        return {
            "spread_days": clamped_days,
            "schedule": schedule,
            "notice_zh": f"已将未完成项温和顺延至未来 {clamped_days} 个学习日，绝不加重今日负担。",
            "notice_en": f"Remaining items gently deferred across the next {clamped_days} study days without overload.",
        }


def _prioritize_m0_gaps(
    m0_gaps: Sequence[str],
    curriculum_plan: CurriculumPlanV2,
    school_unit_id: str | None,
) -> deque[str]:
    if not m0_gaps:
        return deque()
    ordered: list[str] = []
    if school_unit_id:
        for unit in curriculum_plan.units:
            if unit.unit_id == school_unit_id or unit.unit_id.endswith(f".{school_unit_id}"):
                prereq_set = set(unit.prereq_units)
                for gap in m0_gaps:
                    if any(gap.startswith(f"{p}.") for p in prereq_set) and gap not in ordered:
                        ordered.append(gap)
    for gap in m0_gaps:
        if gap not in ordered:
            ordered.append(gap)
    return deque(ordered)


def _select_new_kcs(
    *,
    curriculum_plan: CurriculumPlanV2,
    goal: StudyGoal,
    school_unit_id: str | None,
    outer_fringe: Sequence[str],
    exclude_kcs: set[str],
    grade_band: str,
) -> tuple[deque[tuple[str, float]], dict[str, str]]:
    t_bar = DailyBudgetAllocator.grade_band_spec(grade_band).t_bar
    fringe_set = set(outer_fringe)
    units = list(curriculum_plan.units)
    units.sort(key=lambda u: u.order)

    if goal == "sync_class" and school_unit_id:
        anchored: list[AtlasUnitV2] = []
        rest: list[AtlasUnitV2] = []
        found_anchor = False
        for u in units:
            if u.unit_id == school_unit_id or u.unit_id.endswith(f".{school_unit_id}"):
                found_anchor = True
            if found_anchor:
                anchored.append(u)
            else:
                rest.append(u)
        units = anchored + rest

    est_by_kc: dict[str, float] = {}
    for u in units:
        for t in u.topics:
            per_sub = (float(t.est_minutes) / max(1, len(t.sub_kc_ids))) if t.est_minutes else t_bar
            for sid in t.sub_kc_ids:
                est_by_kc[sid] = per_sub

    candidates: list[tuple[int, int, str, float]] = []
    unit_last_kc: dict[str, str] = {}
    seen: set[str] = set()

    for unit in units:
        unit_ordered_kcs: list[str] = []
        for tier_key in ("A", "B", "C"):
            for kid in unit.kc_tiers.get(tier_key, ()):  # type: ignore[arg-type]
                if kid in exclude_kcs or kid in seen:
                    continue
                seen.add(kid)
                unit_ordered_kcs.append(kid)
                in_fringe = 0 if (not fringe_set or kid in fringe_set) else 1
                tier_rank = {"A": 0, "B": 1, "C": 2}[tier_key]
                candidates.append((in_fringe, tier_rank, kid, est_by_kc.get(kid, t_bar)))
        if unit_ordered_kcs:
            unit_last_kc[unit_ordered_kcs[-1]] = unit.unit_id

    if goal != "sync_class":
        candidates.sort(key=lambda item: (item[0], item[1]))

    queue = deque((kid, est) for _, _, kid, est in candidates)
    return queue, unit_last_kc


class WeeklyPacingPlanner:
    """Macro weekly pacing planner integrating goals, anti-burnout & FSRS-6 daily budgets."""

    def build_weekly_plan(
        self,
        curriculum_plan: CurriculumPlanV2,
        learner_profile: LearnerProfile,
        kst_state: KstFrontierState,
        fsrs_due_pool: Sequence[DueReviewCard | Mapping[str, Any]],
        weekly_telemetry: WeeklyTelemetry,
        today: date | None = None,
        *,
        now: float | None = None,
        weights: Sequence[float] | None = None,
        registry: AtlasRegistry | None = None,
        weeks_to_exam: float | None = None,
        active_unfolded_tiers: Sequence[KnowledgeTier] | None = None,
        folded_kc_ids: Sequence[str] | None = None,
        practice_db_path: Path | None = None,
        prerequisite_map: Mapping[str, Sequence[str]] | None = None,
        near_due_pool: Sequence[DueReviewCard | Mapping[str, Any]] | None = None,
    ) -> WeeklyPacingPlan:
        ref_today = today or date.today()
        ref_now = float(now) if now is not None else (
            datetime.combine(ref_today, datetime.min.time(), tzinfo=timezone.utc).timestamp() + 43200.0
        )

        goal: StudyGoal = learner_profile.study_goal
        w_new, w_inter, w_delay, m0_cap = STUDY_GOAL_WEIGHTS[goal]
        daily_budget = max(
            15,
            int(learner_profile.weekly_minutes_budget) // max(1, int(learner_profile.study_days_per_week)),
        )
        grade_band = curriculum_plan.grade_band or "junior_high"
        c_due = DailyBudgetAllocator.compute_overdue_cap(
            daily_budget,
            w_inter,
            w_delay,
            grade_band=grade_band,
            w_new=w_new,
        )

        unfolded_tiers_set: set[str] | None = None
        if active_unfolded_tiers is not None:
            unfolded_tiers_set = {
                str(t).strip().upper()
                for t in active_unfolded_tiers
                if str(t).strip()
            } or {"A"}

        explicitly_folded_set: set[str] = {
            str(kid).strip() for kid in (folded_kc_ids or ()) if str(kid).strip()
        }
        tier_excluded_set: set[str] = set()
        tier_c_plan_set: set[str] = set()
        for unit in curriculum_plan.units:
            for tier_key in ("A", "B", "C"):
                unit_kids = list(unit.kc_tiers.get(tier_key, ()))  # type: ignore[arg-type]
                if tier_key == "C":
                    tier_c_plan_set.update(unit_kids)
                if unfolded_tiers_set is not None and tier_key not in unfolded_tiers_set:
                    tier_excluded_set.update(unit_kids)

        (
            kaoyan_track,
            kaoyan_active_count,
            kaoyan_pruned_count,
            kaoyan_notice_zh,
            kaoyan_notice_en,
            kaoyan_pruned_kc_ids,
        ) = _resolve_kaoyan_track_pruning(
            curriculum_plan,
            learner_profile,
            registry=registry,
        )
        kaoyan_pruned_set = set(kaoyan_pruned_kc_ids)
        all_folded_exclusion = explicitly_folded_set | tier_excluded_set | kaoyan_pruned_set

        due_cards: list[DueReviewCard] = []
        for raw_card in fsrs_due_pool:
            card = (
                raw_card
                if isinstance(raw_card, DueReviewCard)
                else DueReviewCard.model_validate(raw_card)
            )
            if card.kc_id not in all_folded_exclusion:
                due_cards.append(card)

        if weeks_to_exam is None and learner_profile.target_exam_date:
            try:
                exam_d = date.fromisoformat(str(learner_profile.target_exam_date)[:10])
                weeks_to_exam = max(0.5, (exam_d - ref_today).days / 7.0)
            except ValueError:
                weeks_to_exam = None

        (
            w_new,
            w_inter,
            w_delay,
            deferred_c_kcs,
            burnout_triggered,
            notice_zh,
            notice_en,
        ) = AntiBurnoutRescheduler.reschedule(
            study_goal=goal,
            w_new=w_new,
            w_inter=w_inter,
            w_delay=w_delay,
            curriculum_plan=curriculum_plan,
            known_set=set(kst_state.known_set),
            telemetry=weekly_telemetry,
            due_count=len(due_cards),
            c_due=c_due,
            weekly_minutes_budget=learner_profile.weekly_minutes_budget,
            weeks_to_exam=weeks_to_exam,
            registry=registry,
            excluded_kc_ids=kaoyan_pruned_set,
        )

        # Merge folded Tier-C KCs (from active_unfolded_tiers or folded_kc_ids)
        # regardless of study_goal or burnout_triggered.
        deferred_c_seen = set(deferred_c_kcs)
        if unfolded_tiers_set is not None and "C" not in unfolded_tiers_set:
            folded_tier_c = AntiBurnoutRescheduler.collect_unmastered_tier_c_sub_kcs(
                curriculum_plan,
                set(kst_state.known_set),
                registry=registry,
                excluded_kc_ids=kaoyan_pruned_set,
            )
            for kid in folded_tier_c:
                if kid not in deferred_c_seen:
                    deferred_c_kcs.append(kid)
                    deferred_c_seen.add(kid)
        for kid in sorted(explicitly_folded_set):
            if kid in kst_state.known_set or kid in deferred_c_seen or kid in kaoyan_pruned_set:
                continue
            is_c = kid in tier_c_plan_set
            if not is_c and registry is not None:
                kc_spec = registry.get_kc_or_none(kid)
                is_c = kc_spec is not None and kc_spec.tier == "C"
            if is_c:
                deferred_c_kcs.append(kid)
                deferred_c_seen.add(kid)

        if kaoyan_track not in (None, "all") and kaoyan_active_count == 0:
            filtered_m0_gaps: list[str] = []
        else:
            filtered_m0_gaps = [
                g for g in kst_state.m0_foundation_gaps if g not in all_folded_exclusion
            ]
        m0_queue = _prioritize_m0_gaps(
            filtered_m0_gaps,
            curriculum_plan,
            learner_profile.current_school_unit_id,
        )
        new_queue, unit_exit_lookup = _select_new_kcs(
            curriculum_plan=curriculum_plan,
            goal=goal,
            school_unit_id=learner_profile.current_school_unit_id,
            outer_fringe=[f for f in kst_state.outer_fringe if f not in all_folded_exclusion],
            exclude_kcs=set(kst_state.known_set) | set(deferred_c_kcs) | all_folded_exclusion,
            grade_band=grade_band,
        )

        overdue_backlog = list(due_cards)
        initial_due_count = len(overdue_backlog)
        near_due_backlog: list[DueReviewCard] = []
        for raw_nd in near_due_pool or ():
            nd_card = (
                raw_nd
                if isinstance(raw_nd, DueReviewCard)
                else DueReviewCard.model_validate(raw_nd)
            )
            if nd_card.kc_id not in all_folded_exclusion:
                near_due_backlog.append(nd_card)
        resolved_prereq_map = build_prerequisite_map(
            curriculum_plan,
            registry=registry,
            prerequisite_map=prerequisite_map,
            extra_kc_ids=[c.kc_id for c in overdue_backlog] + [c.kc_id for c in near_due_backlog],
        )
        days: list[DailyPlanSlot] = []
        day1_due_scheduled = 0

        _WEEKDAY_SLOTS: tuple[Literal["mon", "tue", "wed", "thu", "fri", "weekend"], ...] = (
            "mon",
            "tue",
            "wed",
            "thu",
            "fri",
            "weekend",
            "weekend",
        )
        kc_name_lookup: dict[str, tuple[str, int, str]] = {}
        unit_title_by_id: dict[str, str] = {}
        kc_unit_title: dict[str, str] = {}
        for u in curriculum_plan.units:
            u_title = str(u.name_zh or "").strip()
            if u_title and not _is_raw_internal_kc_id(u_title):
                unit_title_by_id[u.unit_id] = u_title
                if u.module_id:
                    unit_title_by_id[u.module_id] = u_title
                for tier_key in ("A", "B", "C"):
                    for kid in u.kc_tiers.get(tier_key, ()):  # type: ignore[arg-type]
                        kc_unit_title.setdefault(kid, u_title)
            for t in u.topics:
                per_m = max(5, int(round((t.est_minutes or 12) / max(1, len(t.sub_kc_ids)))))
                for kid in t.sub_kc_ids:
                    if t.title_zh and not _is_raw_internal_kc_id(t.title_zh):
                        kc_name_lookup[kid] = (t.title_zh, per_m, t.tier)
        if registry is not None:
            for u in curriculum_plan.units:
                for tier_key in ("A", "B", "C"):
                    for kid in u.kc_tiers.get(tier_key, ()):  # type: ignore[arg-type]
                        kc_spec = registry.get_kc_or_none(kid)
                        if (
                            kc_spec is not None
                            and kc_spec.name_zh
                            and not _is_raw_internal_kc_id(kc_spec.name_zh)
                        ):
                            kc_name_lookup[kid] = (
                                kc_spec.name_zh,
                                max(5, int(kc_spec.est_minutes or 8)),
                                kc_spec.tier,
                            )

        due_module_by_kc: dict[str, str] = {}
        for dc in (*due_cards, *near_due_backlog):
            if dc.module_id:
                due_module_by_kc.setdefault(dc.kc_id, dc.module_id)

        all_candidate_kids = (
            {dc.kc_id for dc in due_cards}
            | {dc.kc_id for dc in near_due_backlog}
            | set(m0_queue)
            | {kid for kid, _ in new_queue}
        )
        missing_kids = [
            kid
            for kid in sorted(all_candidate_kids)
            if kid not in kc_name_lookup
            or not kc_name_lookup[kid][0]
            or _is_raw_internal_kc_id(kc_name_lookup[kid][0])
        ]
        if missing_kids and registry is not None:
            still_missing: list[str] = []
            subj_dirs = getattr(registry, "_subject_dirs", {})
            loaded_subjs = getattr(registry, "_subjects", {})
            v1_map = getattr(registry, "_v1_to_v2", {})
            all_loaded = bool(getattr(registry, "_all_subjects_loaded", False))
            for kid in missing_kids:
                kc_spec = None
                subj_prefix = kid.split(".", 1)[0] if "." in kid else ""
                if (
                    (subj_prefix and (subj_prefix in subj_dirs or subj_prefix in loaded_subjs))
                    or kid in v1_map
                    or all_loaded
                ):
                    try:
                        kc_spec = registry.get_kc_or_none(kid)
                    except Exception:
                        kc_spec = None
                if (
                    kc_spec is not None
                    and kc_spec.name_zh
                    and not _is_raw_internal_kc_id(kc_spec.name_zh)
                ):
                    kc_name_lookup[kid] = (
                        kc_spec.name_zh,
                        max(5, int(kc_spec.est_minutes or 8)),
                        kc_spec.tier,
                    )
                else:
                    still_missing.append(kid)
            missing_kids = still_missing

        if missing_kids and practice_db_path is not None:
            db_names = _batch_lookup_kc_names(practice_db_path, missing_kids)
            for kid, disp_name in db_names.items():
                prev_est = kc_name_lookup[kid][1] if kid in kc_name_lookup else 10
                prev_tier = kc_name_lookup[kid][2] if kid in kc_name_lookup else "A"
                kc_name_lookup[kid] = (disp_name, prev_est, prev_tier)

        risk_by_kc: dict[str, int] = {}
        for dc in near_due_backlog:
            risk = DailyBudgetAllocator.compute_forgetting_risk(dc, now=ref_now, weights=weights)
            ret = max(10, min(99, int(round((1.0 - min(0.95, risk)) * 100))))
            risk_by_kc[dc.kc_id] = ret
        for dc in due_cards:
            risk = DailyBudgetAllocator.compute_forgetting_risk(dc, now=ref_now, weights=weights)
            ret = max(10, min(99, int(round((1.0 - min(0.95, risk)) * 100))))
            risk_by_kc[dc.kc_id] = ret

        for day_idx in range(1, int(learner_profile.study_days_per_week) + 1):
            day_domino_report: dict[str, Any] = {}
            slot = DailyBudgetAllocator.allocate_day(
                day_index=day_idx,
                daily_budget=daily_budget,
                w_new=w_new,
                w_inter=w_inter,
                m0_cap=m0_cap,
                grade_band=grade_band,
                due_pool=overdue_backlog,
                m0_queue=m0_queue,
                new_queue=new_queue,
                unit_exit_lookup=unit_exit_lookup,
                now=ref_now,
                weights=weights,
                prerequisite_map=resolved_prereq_map,
                near_due_pool=near_due_backlog,
                domino_report=day_domino_report,
            )
            slot_date = ref_today + timedelta(days=day_idx - 1)
            iso_d = slot_date.isoformat()
            slot.iso_date = iso_d
            slot.weekday_slot = _WEEKDAY_SLOTS[slot_date.weekday()]
            slot.is_today = (day_idx == 1)

            n_m0 = len(slot.m0_patch_kcs)
            n_rev = len(slot.delayed_recall_kcs) + len(slot.interleave_review_kcs)
            n_new = len(slot.new_lesson_kcs)
            domino_saved = int(day_domino_report.get("redundant_reviews_saved") or 0)
            if burnout_triggered and day_idx == 1:
                slot.why_scheduled_zh = f"检测到近期负载偏高，已缩减新课、优先安排 {n_rev} 项抗遗忘巩固与 {n_m0 + n_new} 项核心任务"
                slot.why_scheduled_en = f"Load eased automatically: prioritizing {n_rev} retention checks and {n_m0 + n_new} core tasks."
            elif domino_saved > 0 and day_domino_report.get("reason_zh"):
                slot.why_scheduled_zh = str(day_domino_report["reason_zh"])
                slot.why_scheduled_en = str(day_domino_report["reason_en"])
            elif n_m0 > 0:
                slot.why_scheduled_zh = f"先修补 {n_m0} 处前置基础卡点，再推进 {n_new} 项主线新课与 {n_rev} 项巩固"
                slot.why_scheduled_en = f"Patching {n_m0} prerequisite gaps first, then {n_new} new lessons and {n_rev} reviews."
            elif n_rev > 0:
                slot.why_scheduled_zh = f"优先安排 {n_rev} 项临近遗忘节点巩固，并穿插 {n_new} 项主线新课"
                slot.why_scheduled_en = f"Scheduling {n_rev} due retention items interleaved with {n_new} new lessons."
            else:
                slot.why_scheduled_zh = f"按每周节奏稳步推进 {n_new} 项核心新课，聚焦单日预算不超时"
                slot.why_scheduled_en = f"Steady daily pace with {n_new} core lessons within your time budget."

            slot_tasks: list[DailyTaskItem] = []
            task_groups: tuple[
                tuple[
                    Literal["m0_patch", "delayed_recall", "interleave_review", "new_lesson"],
                    list[str],
                    str,
                    Literal["high_yield_weak", "high_yield_decaying", "core_new", "low_yield_defer"],
                    Literal["learn_whiteboard", "zen_practice", "review_notes"],
                ],
                ...,
            ] = (
                ("m0_patch", slot.m0_patch_kcs, "卡点修复", "high_yield_weak", "zen_practice"),
                ("delayed_recall", slot.delayed_recall_kcs, "延迟巩固", "high_yield_decaying", "zen_practice"),
                ("interleave_review", slot.interleave_review_kcs, "交错巩固", "high_yield_decaying", "zen_practice"),
                ("new_lesson", slot.new_lesson_kcs, "核心新学", "core_new", "learn_whiteboard"),
            )
            for b_name, k_list, tag_zh, quad, rec_act in task_groups:
                for kid in k_list:
                    title_zh, est_m, k_tier = kc_name_lookup.get(kid, ("", 10, "A"))
                    if not title_zh or _is_raw_internal_kc_id(title_zh):
                        mod_id = due_module_by_kc.get(kid, "")
                        unit_fallback = (
                            kc_unit_title.get(kid)
                            or (unit_title_by_id.get(mod_id) if mod_id else "")
                            or (
                                unit_title_by_id.get(".".join(kid.split(".")[:2]))
                                if "." in kid
                                else ""
                            )
                            or (
                                unit_title_by_id.get(kid.split(".")[1])
                                if len(kid.split(".")) >= 2
                                else ""
                            )
                        )
                        title_zh = unit_fallback or _FALLBACK_TASK_TITLE_ZH
                    eff_quad = "low_yield_defer" if (b_name == "new_lesson" and k_tier == "C") else quad
                    slot_tasks.append(
                        DailyTaskItem(
                            task_id=f"{iso_d}:{b_name}:{kid}",
                            kp_id=kid,
                            title_zh=title_zh,
                            bucket=b_name,
                            tag_zh=tag_zh,
                            est_minutes=est_m,
                            quadrant=eff_quad,
                            retention_pct=risk_by_kc.get(kid),
                            recommended_action=rec_act,
                            action_href="",
                            completed=False,
                        )
                    )
            slot.tasks = slot_tasks
            if day_idx == 1:
                day1_due_scheduled = initial_due_count - len(overdue_backlog)
            days.append(slot)

        deferred_from_today = max(0, initial_due_count - day1_due_scheduled)
        effective_c_due = DailyBudgetAllocator.compute_overdue_cap(
            daily_budget,
            w_inter,
            w_delay,
            grade_band=grade_band,
            w_new=w_new,
        )
        overdue_cap_applied = (
            initial_due_count > effective_c_due
            or len(overdue_backlog) > 0
            or deferred_from_today > 0
        )

        # Compute overall progress, Gantt stages, and 5-phase milestones (<1ms)
        total_active_kcs = 0
        known_active_kcs = 0
        gantt_stages: list[PacingGanttStage] = []
        deferred_c_set = set(deferred_c_kcs)
        exam_days: int | None = None
        if learner_profile.target_exam_date:
            try:
                exam_d = date.fromisoformat(str(learner_profile.target_exam_date)[:10])
                exam_days = max(0, (exam_d - ref_today).days)
            except ValueError:
                exam_days = None

        horizon_days = max(14, exam_days or 28)
        units_list = sorted(curriculum_plan.units, key=lambda u: u.order)
        n_units = max(1, len(units_list))
        days_per_unit = max(1, horizon_days // n_units)
        found_active_unit = False
        for u_idx, unit in enumerate(units_list):
            u_kcs = [
                kid
                for tier_k in ("A", "B", "C")
                for kid in unit.kc_tiers.get(tier_k, ())  # type: ignore[arg-type]
                if kid not in kaoyan_pruned_set
            ]
            if not u_kcs:
                u_kcs = [kid for t in unit.topics for kid in t.sub_kc_ids if kid not in kaoyan_pruned_set]
            u_total = len(u_kcs)
            u_known = sum(1 for kid in u_kcs if kid in kst_state.known_set)
            total_active_kcs += u_total
            known_active_kcs += u_known
            u_pct = int(round((u_known / max(1, u_total)) * 100)) if u_total else 0
            if len(gantt_stages) < 8:
                u_start = ref_today + timedelta(days=u_idx * days_per_unit)
                u_end = u_start + timedelta(days=days_per_unit - 1)
                if u_pct >= 100 and u_total > 0:
                    st: Literal["completed", "active", "upcoming", "compressed"] = "completed"
                elif u_kcs and all((kid in kst_state.known_set or kid in deferred_c_set) for kid in u_kcs):
                    st = "compressed"
                elif not found_active_unit:
                    st = "active"
                    found_active_unit = True
                else:
                    st = "upcoming"
                gantt_stages.append(
                    PacingGanttStage(
                        stage_id=f"stage:{unit.unit_id}",
                        unit_id=unit.unit_id,
                        label_zh=unit.name_zh,
                        start_date=u_start.isoformat(),
                        end_date=u_end.isoformat(),
                        progress_pct=u_pct,
                        status=st,
                    )
                )

        plan_progress_pct = int(round((known_active_kcs / max(1, total_active_kcs)) * 100)) if total_active_kcs else 0
        today_tasks = days[0].tasks if days else []
        kpi_summary = PacingKpiSummary(
            plan_progress_pct=plan_progress_pct,
            exam_countdown_days=exam_days,
            weekly_days=int(learner_profile.study_days_per_week),
            weekly_minutes=int(learner_profile.weekly_minutes_budget),
            today_done_count=0,
            today_total_count=len(today_tasks),
            today_remaining_minutes=sum(t.est_minutes for t in today_tasks),
            fire_saved_reviews_7d=0,
        )

        phase_labels = ("摸底定位", "核心筑基", "专题突破", "考前急救", "整卷复盘")
        current_phase_idx = (
            4 if goal == "exam_sprint"
            else (5 if plan_progress_pct >= 85 else (3 if plan_progress_pct >= 50 else (2 if plan_progress_pct >= 10 else 1)))
        )
        five_phases: list[FivePhaseMilestone] = []
        for idx, lbl in enumerate(phase_labels, start=1):
            p_status: Literal["done", "current", "pending"] = (
                "done" if idx < current_phase_idx else ("current" if idx == current_phase_idx else "pending")
            )
            t_date = (ref_today + timedelta(days=(idx - 1) * max(1, horizon_days // 5))).isoformat()
            five_phases.append(
                FivePhaseMilestone(
                    phase_index=idx,  # type: ignore[arg-type]
                    label_zh=lbl,
                    status=p_status,
                    target_date=t_date,
                )
            )

        return WeeklyPacingPlan(
            subject_id=curriculum_plan.subject_id,
            week_start=ref_today.isoformat(),
            today_iso=ref_today.isoformat(),
            study_goal=goal,
            weekly_minutes_budget=learner_profile.weekly_minutes_budget,
            daily_budget_minutes=daily_budget,
            overdue_cap_applied=overdue_cap_applied,
            deferred_overdue_count=deferred_from_today if overdue_cap_applied else 0,
            deferred_c_tier_kcs=deferred_c_kcs,
            burnout_rescheduled=burnout_triggered,
            burnout_notice_zh=notice_zh,
            burnout_notice_en=notice_en,
            kaoyan_track=kaoyan_track,
            kaoyan_track_active_count=kaoyan_active_count,
            kaoyan_track_pruned_count=kaoyan_pruned_count,
            kaoyan_track_notice_zh=kaoyan_notice_zh,
            kaoyan_track_notice_en=kaoyan_notice_en,
            kaoyan_pruned_kc_ids=kaoyan_pruned_kc_ids,
            kpi_summary=kpi_summary,
            gantt_stages=gantt_stages,
            five_phase_milestones=five_phases,
            days=days,
        )


# ── Progress Adapters & Stage 1.2 Router Service Functions ──────────────────


def derive_kst_frontier_from_progress(
    progress: LearningProgress,
    *,
    registry: AtlasRegistry | None = None,
) -> KstFrontierState:
    known: set[str] = set()
    m0_gaps: list[str] = []
    # Resolve target subject robustly even on legacy paths missing atlas_subject_id.
    target_subj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    if not target_subj:
        for mod in progress.modules:
            if mod.id == "M0" or mod.id.endswith(".m0") or mod.order == 0:
                continue
            for kp in mod.knowledge_points:
                ks = str(getattr(kp, "subject_id", "") or "").strip()
                if ks and ks != "general":
                    target_subj = ks
                    break
                kid_probe = str(kp.atlas_kc_id or kp.id or "").strip()
                if "." in kid_probe:
                    target_subj = kid_probe.split(".", 1)[0]
                    break
            if target_subj:
                break

    # Cross-subject M0 prerequisites (e.g. h_math KPs auto-seeded into u_calc.m0 or
    # h_chem.m0) must ONLY surface as active foundation gaps when THIS specific KP has
    # explicit detour or diagnostic attempt evidence — never merely because it sat
    # untouched in M0, had synthetic zero-base placement advisory scores, or because
    # the learner practiced an unrelated target-subject KP.
    explicit_m0_evidence_ids: set[str] = set()
    for frame in getattr(progress, "detour_stack", None) or ():
        for attr in ("target_atlas_kc_id", "target_kc_id", "prereq_kc_id", "kc_id"):
            val = str(getattr(frame, attr, "") or "").strip()
            if val:
                explicit_m0_evidence_ids.add(val)
    for attempt in getattr(progress, "quiz_attempts", None) or ():
        aid = str(getattr(attempt, "knowledge_point_id", "") or getattr(attempt, "kc_id", "") or "").strip()
        if aid:
            explicit_m0_evidence_ids.add(aid)
    for ev in getattr(progress, "learning_evidence", None) or ():
        eid = str(getattr(ev, "knowledge_point_id", "") or getattr(ev, "kc_id", "") or "").strip()
        if eid:
            explicit_m0_evidence_ids.add(eid)

    for mod in progress.modules:
        is_m0 = mod.id == "M0" or mod.id.endswith(".m0") or mod.order == 0
        for kp in mod.knowledge_points:
            kid = kp.atlas_kc_id or kp.id
            if is_mastered(progress, kp) or kid in progress.placement_test_outs:
                known.add(kid)
                known.add(kp.id)
            elif is_m0 and not is_kp_folded(progress, kp.id, kp_tier=getattr(kp, "tier", None)):
                kp_subj = str(getattr(kp, "subject_id", "") or "").strip()
                is_cross_subject = bool(
                    target_subj
                    and target_subj != "general"
                    and (
                        (kp_subj and kp_subj != target_subj)
                        or ("." in kid and not kid.startswith(f"{target_subj}."))
                    )
                )
                if (
                    is_cross_subject
                    and kid not in explicit_m0_evidence_ids
                    and kp.id not in explicit_m0_evidence_ids
                ):
                    continue
                m0_gaps.append(kid)

    known.update(progress.placement_test_outs.keys())
    fringe = list(progress.outer_fringe_ids)
    if not fringe:
        try:
            reg = registry or get_atlas_registry()
            subj_id = progress.atlas_subject_id or ""
            if subj_id and reg.get_subject_or_none(subj_id) is not None:
                kcs = reg.iter_subject_kcs(subj_id)
                all_ids = [kc.atlas_kc_id for kc in kcs]
                prereqs = {kc.atlas_kc_id: list(kc.prerequisite_ids) for kc in kcs}
                folded = {
                    kid
                    for kid in all_ids
                    if is_kp_folded(progress, kid)
                }
                fringe = compute_outer_fringe(
                    all_ids,
                    prereqs,
                    known,
                    folded_kc_ids=folded,
                )
        except Exception:
            fringe = []

    return KstFrontierState(
        known_set=known,
        outer_fringe=fringe,
        m0_foundation_gaps=m0_gaps,
    )


def _is_raw_internal_kc_id(val: str) -> bool:
    s = str(val or "").strip()
    if not s:
        return False
    return bool(_RAW_KC_ID_RE.fullmatch(s) or _RAW_DOTTED_KC_ID_RE.fullmatch(s))


_RAW_KC_ID_RE = re.compile(r"^kc_[a-z0-9]{8,}$", re.IGNORECASE)
_RAW_DOTTED_KC_ID_RE = re.compile(
    r"^[a-z]+_[a-z]+\.(?:u|m)\d+(?:\.[a-z0-9]+)+$", re.IGNORECASE
)
_FALLBACK_TASK_TITLE_ZH = "核心巩固节点"


def _batch_lookup_kc_names(
    practice_db_path: Path | None,
    kc_ids: Sequence[str],
) -> dict[str, str]:
    """Batch-query `cognitive_kcs.display_name` and `kc_registry.label` for missing KC IDs."""
    if practice_db_path is None:
        return {}
    db_file = Path(practice_db_path)
    if not db_file.is_file():
        return {}
    clean_ids = [str(kid or "").strip() for kid in kc_ids if str(kid or "").strip()]
    if not clean_ids:
        return {}

    resolved: dict[str, str] = {}
    try:
        with open_sqlite(db_file, timeout=3.0, row_factory=sqlite3.Row) as conn:
            tables = {
                str(r[0])
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('cognitive_kcs', 'kc_registry')"
                ).fetchall()
            }
            if "cognitive_kcs" in tables:
                ck_cols = {
                    str(r[1])
                    for r in conn.execute("PRAGMA table_info(cognitive_kcs)").fetchall()
                }
                if "kc_id" in ck_cols and "display_name" in ck_cols:
                    for i in range(0, len(clean_ids), 200):
                        chunk = clean_ids[i : i + 200]
                        placeholders = ",".join("?" for _ in chunk)
                        rows = conn.execute(
                            f"SELECT kc_id, display_name FROM cognitive_kcs WHERE kc_id IN ({placeholders})",  # nosec B608
                            tuple(chunk),
                        ).fetchall()
                        for r in rows:
                            kid = str(r["kc_id"] or "").strip()
                            name = str(r["display_name"] or "").strip()
                            if kid and name and not _is_raw_internal_kc_id(name):
                                resolved.setdefault(kid, name)
            if "kc_registry" in tables:
                remaining = [kid for kid in clean_ids if kid not in resolved]
                if remaining:
                    kr_cols = {
                        str(r[1])
                        for r in conn.execute("PRAGMA table_info(kc_registry)").fetchall()
                    }
                    if "kc_id" in kr_cols and "label" in kr_cols:
                        for i in range(0, len(remaining), 200):
                            chunk = remaining[i : i + 200]
                            placeholders = ",".join("?" for _ in chunk)
                            rows = conn.execute(
                                f"SELECT kc_id, label FROM kc_registry WHERE kc_id IN ({placeholders})",  # nosec B608
                                tuple(chunk),
                            ).fetchall()
                            for r in rows:
                                kid = str(r["kc_id"] or "").strip()
                                name = str(r["label"] or "").strip()
                                if kid and name and not _is_raw_internal_kc_id(name):
                                    resolved.setdefault(kid, name)
    except Exception:
        return resolved
    return resolved


def collect_due_cards_from_progress(
    progress: LearningProgress,
    *,
    now: float | None = None,
    practice_db_path: Path | None = None,
) -> list[DueReviewCard]:
    ref_now = float(now) if now is not None else time.time()
    cards: list[DueReviewCard] = []
    seen_kcs: set[str] = set()
    path_subject = str(progress.atlas_subject_id or "").strip()

    kp_meta: dict[str, tuple[str, str]] = {}
    for mod in progress.modules:
        for kp in mod.knowledge_points:
            kid = kp.atlas_kc_id or kp.id
            kp_meta[kp.id] = (kid, mod.id)
            kp_meta[kid] = (kid, mod.id)

    for kp_id, rep in progress.repetition_states.items():
        if is_kp_folded(progress, kp_id):
            continue
        if rep.next_review_at > ref_now:
            continue
        atlas_kid, mod_id = kp_meta.get(kp_id, (kp_id, ""))
        tier: MasteryTier = (
            "verified_mastered"
            if (kp_id in progress.delayed_recall_verified_kps or atlas_kid in progress.delayed_recall_verified_kps)
            else ("provisional_mastered" if rep.review_count >= 1 else "practiced_assisted")
        )
        cards.append(
            DueReviewCard(
                card_id=f"rep:{kp_id}",
                kc_id=atlas_kid,
                module_id=mod_id,
                mastery_tier=tier,
                review_count=max(1, rep.review_count),
                last_review_at=rep.last_review_at,
                effective_anchor_at=rep.effective_anchor_at,
                stability=max(0.5, float(rep.stability or 1.0)),
                difficulty=float(rep.difficulty),
                due_at=float(rep.next_review_at),
                lapse_count=int(rep.lapse_count or 0),
            )
        )
        seen_kcs.add(atlas_kid)

    if practice_db_path is not None and Path(practice_db_path).is_file():
        try:
            with open_sqlite(practice_db_path, timeout=3.0, row_factory=sqlite3.Row) as conn:
                r_cols = {
                    row[1]
                    for row in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()
                }
                n_cols = {
                    row[1]
                    for row in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
                }
                if r_cols and "entry_id" in r_cols and "knowledge_point_id" in n_cols:
                    where_parts = ["r.due_at <= ?"]
                    params: list[Any] = [ref_now]
                    if "suspended" in r_cols:
                        where_parts.append("COALESCE(r.suspended, 0) = 0")
                    if "suppress_fsrs" in n_cols:
                        where_parts.append("COALESCE(n.suppress_fsrs, 0) = 0")
                    if progress.book_id and "mastery_path_id" in n_cols:
                        where_parts.append(
                            "(n.mastery_path_id = ? OR n.mastery_path_id = '' OR n.mastery_path_id IS NULL)"
                        )
                        params.append(progress.book_id)
                    path_select = (
                        "n.mastery_path_id AS joined_mastery_path_id"
                        if "mastery_path_id" in n_cols
                        else "'' AS joined_mastery_path_id"
                    )
                    subj_select = (
                        "n.subject_id AS joined_subject_id"
                        if "subject_id" in n_cols
                        else "'' AS joined_subject_id"
                    )
                    rows = conn.execute(
                        f"SELECT r.*, n.knowledge_point_id AS joined_kc_id, {path_select}, {subj_select} "
                        "FROM practice_review_state r "
                        "JOIN notebook_entries n ON n.id = r.entry_id "
                        f"WHERE {' AND '.join(where_parts)}",  # nosec B608 - fixed column checks; values bound
                        tuple(params),
                    ).fetchall()
                    for row in rows:
                        raw_kid = str(row["joined_kc_id"] or "").strip()
                        if not raw_kid:
                            continue
                        row_path_id = str(row["joined_mastery_path_id"] or "").strip()
                        row_subj_id = str(row["joined_subject_id"] or "").strip()
                        if (
                            path_subject
                            and row_subj_id
                            and row_subj_id.casefold() != path_subject.casefold()
                        ):
                            continue
                        atlas_kid, mod_id = kp_meta.get(raw_kid, (raw_kid, ""))
                        if not row_path_id:
                            in_kp_meta = (raw_kid in kp_meta) or (atlas_kid in kp_meta)
                            matches_subj_prefix = bool(
                                path_subject
                                and (
                                    raw_kid.startswith(f"{path_subject}.")
                                    or atlas_kid.startswith(f"{path_subject}.")
                                )
                            )
                            if not (in_kp_meta or matches_subj_prefix):
                                continue
                        if (
                            atlas_kid in seen_kcs
                            or is_kp_folded(progress, raw_kid)
                            or is_kp_folded(progress, atlas_kid)
                        ):
                            continue
                        rev_cnt = int(row["review_count"] if "review_count" in r_cols else 0)
                        tier_db: MasteryTier = (
                            "verified_mastered"
                            if (
                                raw_kid in progress.delayed_recall_verified_kps
                                or atlas_kid in progress.delayed_recall_verified_kps
                            )
                            else ("provisional_mastered" if rev_cnt >= 1 else "practiced_assisted")
                        )
                        cards.append(
                            DueReviewCard(
                                card_id=f"entry:{row['entry_id']}",
                                kc_id=atlas_kid,
                                module_id=mod_id,
                                mastery_tier=tier_db,
                                review_count=max(1, rev_cnt),
                                last_review_at=row["last_review_at"] if "last_review_at" in r_cols else None,
                                effective_anchor_at=row["effective_anchor_at"] if "effective_anchor_at" in r_cols else None,
                                stability=row["stability"] if "stability" in r_cols else None,
                                interval_days=row["interval_days"] if "interval_days" in r_cols else None,
                                difficulty=row["difficulty"] if "difficulty" in r_cols else None,
                                due_at=row["due_at"] if "due_at" in r_cols else None,
                                lapse_count=int(row["lapses"] or 0) if "lapses" in r_cols else 0,
                            )
                        )
                        seen_kcs.add(atlas_kid)
                elif r_cols and "kc_id" in r_cols:
                    rows = conn.execute(
                        "SELECT * FROM practice_review_state WHERE due_at <= ?",
                        (ref_now,),
                    ).fetchall()
                    for row in rows:
                        kc_id = str(row["kc_id"] or "").strip()
                        if not kc_id:
                            continue
                        if "mastery_path_id" in r_cols:
                            r_path_id = str(row["mastery_path_id"] or "").strip()
                            if progress.book_id and r_path_id and r_path_id != progress.book_id:
                                continue
                        if path_subject and "subject_id" in r_cols:
                            r_subj_id = str(row["subject_id"] or "").strip()
                            if r_subj_id and r_subj_id.casefold() != path_subject.casefold():
                                continue
                        atlas_kid, mod_id = kp_meta.get(kc_id, (kc_id, ""))
                        in_kp_meta = (kc_id in kp_meta) or (atlas_kid in kp_meta)
                        matches_subj_prefix = bool(
                            path_subject
                            and (
                                kc_id.startswith(f"{path_subject}.")
                                or atlas_kid.startswith(f"{path_subject}.")
                            )
                        )
                        if not (in_kp_meta or matches_subj_prefix):
                            continue
                        if (
                            atlas_kid in seen_kcs
                            or is_kp_folded(progress, kc_id)
                            or is_kp_folded(progress, atlas_kid)
                        ):
                            continue
                        cards.append(
                            DueReviewCard(
                                card_id=str(row["entry_id"] if "entry_id" in r_cols else kc_id),
                                kc_id=atlas_kid,
                                module_id=mod_id,
                                review_count=int(row["review_count"] if "review_count" in r_cols else 1) or 1,
                                last_review_at=row["last_review_at"] if "last_review_at" in r_cols else None,
                                effective_anchor_at=row["effective_anchor_at"] if "effective_anchor_at" in r_cols else None,
                                stability=row["stability"] if "stability" in r_cols else None,
                                interval_days=row["interval_days"] if "interval_days" in r_cols else None,
                                difficulty=row["difficulty"] if "difficulty" in r_cols else None,
                                due_at=row["due_at"] if "due_at" in r_cols else None,
                                lapse_count=int(row["lapses"] or 0) if "lapses" in r_cols else 0,
                            )
                        )
                        seen_kcs.add(atlas_kid)
        except Exception:
            pass

    return cards


def collect_weekly_telemetry(
    progress: LearningProgress,
    *,
    now: float | None = None,
    due_count: int = 0,
    learning_db_path: Path | None = None,
    user_id: str = "local",
    workspace_id: str = "default",
) -> WeeklyTelemetry:
    ref_now = float(now) if now is not None else time.time()
    timestamps: list[float] = []
    for att in progress.quiz_attempts:
        timestamps.append(float(att.timestamp))
    for ev in progress.learning_evidence:
        timestamps.append(float(ev.timestamp))
    for sess in progress.step_scaffold_sessions.values():
        timestamps.append(float(sess.updated_at or sess.created_at))

    if timestamps:
        latest_ts = max(timestamps)
        days_inactive = max(0, int((ref_now - latest_ts) // _DAY_SECONDS))
    else:
        days_inactive = 0

    week_ago = ref_now - 7.0 * _DAY_SECONDS
    recent = [a for a in progress.quiz_attempts if float(a.timestamp) >= week_ago]
    if recent:
        recent_pass_rate = sum(1 for a in recent if a.is_correct) / len(recent)
    else:
        recent_pass_rate = 1.0

    unit_time_ratio = 1.0
    subj_id = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    if learning_db_path is not None and subj_id:
        try:
            from deeptutor.learning.duration_calibrator import compute_duration_calibration

            unit_time_ratio, _ = compute_duration_calibration(
                learning_db_path,
                user_id=user_id,
                workspace_id=workspace_id,
                subject_id=subj_id,
                now=ref_now,
            )
        except Exception:
            unit_time_ratio = 1.0

    return WeeklyTelemetry(
        days_inactive=days_inactive,
        unit_time_ratio=unit_time_ratio,
        recent_pass_rate=round(recent_pass_rate, 4),
        overdue_count=max(0, int(due_count)),
    )


def _count_fire_saved_reviews_7d(
    practice_db_path: Path | None,
    *,
    now: float | None = None,
) -> int:
    if practice_db_path is None:
        return 0
    db_path = Path(practice_db_path)
    if not db_path.is_file():
        return 0
    cutoff = (float(now) if now is not None else time.time()) - 7.0 * _DAY_SECONDS
    try:
        with open_sqlite(db_path, timeout=3.0) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_implicit_credit_events'"
            ).fetchone()
            if not has_tbl:
                return 0
            cols = {
                row[1]
                for row in conn.execute("PRAGMA table_info(practice_implicit_credit_events)").fetchall()
            }
            if "revoked_at" in cols and "credited_at" in cols:
                row = conn.execute(
                    "SELECT COUNT(*) FROM practice_implicit_credit_events WHERE revoked_at IS NULL AND credited_at >= ?",
                    (cutoff,),
                ).fetchone()
            elif "credited_at" in cols:
                row = conn.execute(
                    "SELECT COUNT(*) FROM practice_implicit_credit_events WHERE credited_at >= ?",
                    (cutoff,),
                ).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) FROM practice_implicit_credit_events").fetchone()
            return int(row[0] or 0) if row is not None else 0
    except Exception:
        return 0


def _curriculum_plan_from_progress(progress: LearningProgress) -> CurriculumPlanV2:
    units: list[AtlasUnitV2] = []
    for order_idx, mod in enumerate(progress.modules, start=1):
        kc_tiers: dict[KnowledgeTier, list[str]] = {"A": [], "B": [], "C": []}
        sub_ids: list[str] = []
        total_min = 0
        for kp in mod.knowledge_points:
            kid = kp.atlas_kc_id or kp.id
            t_key: KnowledgeTier = kp.tier if getattr(kp, "tier", "A") in {"A", "B", "C"} else "A"
            kc_tiers[t_key].append(kid)
            sub_ids.append(kid)
            total_min += max(5, int(getattr(kp, "est_minutes", 8) or 8))
        units.append(
            AtlasUnitV2(
                unit_id=mod.id,
                module_id=mod.id,
                order=mod.order or order_idx,
                name_zh=mod.name or mod.id,
                core_literacy_goals_zh=[mod.objective] if mod.objective else [mod.name or mod.id],
                kc_tiers=kc_tiers,
                recommended_hours=round(total_min / 60.0, 2),
                topics=[
                    AtlasTopicV2(
                        topic_id=f"{mod.id}.t01",
                        unit_id=mod.id,
                        title_zh=mod.name or mod.id,
                        est_minutes=max(5, total_min),
                        sub_kc_ids=sub_ids,
                    )
                ],
            )
        )
    return CurriculumPlanV2(
        schema_version="custom_pdf_plan_v1",
        subject_id=progress.atlas_subject_id or "general",
        discipline_family="math",
        grade_band="university",
        units=units,
    )


def _enrich_plan_with_progress(
    plan: WeeklyPacingPlan,
    *,
    path_id: str,
    progress: LearningProgress,
    fire_saved_7d: int,
) -> None:
    kp_titles: dict[str, str] = {}
    for mod in progress.modules:
        for kp in mod.knowledge_points:
            kid = kp.atlas_kc_id or kp.id
            if kp.name:
                kp_titles[kid] = kp.name
                kp_titles[kp.id] = kp.name

    checkins = progress.daily_plan_checkins or {}
    fam_map = progress.familiar_progress or {}
    for slot in plan.days:
        day_checkins = checkins.get(slot.iso_date) or {}
        for task in slot.tasks:
            if (
                task.title_zh == task.kp_id or task.title_zh == _FALLBACK_TASK_TITLE_ZH
            ) and task.kp_id in kp_titles:
                cand_title = kp_titles[task.kp_id]
                if cand_title and not _is_raw_internal_kc_id(cand_title):
                    task.title_zh = cand_title
            if _is_raw_internal_kc_id(task.title_zh):
                task.title_zh = _FALLBACK_TASK_TITLE_ZH
            if task.bucket == "new_lesson" and float(fam_map.get(task.kp_id, 0.0) or 0.0) >= 0.8:
                task.recommended_action = "zen_practice"
            stage_q = "learn" if task.recommended_action == "learn_whiteboard" else "practice"
            if path_id:
                task.action_href = f"/learning/mastery/{path_id}/sessions?kc={quote(task.kp_id, safe='')}&stage={stage_q}"
            task.completed = bool(day_checkins.get(task.task_id, False))

    today_slot = next((d for d in plan.days if d.is_today), plan.days[0] if plan.days else None)
    today_tasks = today_slot.tasks if today_slot is not None else []
    done_cnt = sum(1 for t in today_tasks if t.completed)
    rem_min = sum(t.est_minutes for t in today_tasks if not t.completed)
    plan.kpi_summary.today_done_count = done_cnt
    plan.kpi_summary.today_total_count = len(today_tasks)
    plan.kpi_summary.today_remaining_minutes = rem_min
    plan.kpi_summary.fire_saved_reviews_7d = max(0, int(fire_saved_7d))


def weekly_plan_to_response_dict(
    plan: WeeklyPacingPlan,
    *,
    path_id: str = "",
    learner_profile: LearnerProfile | None = None,
    active_unfolded_tiers: Sequence[KnowledgeTier] | None = None,
) -> dict[str, Any]:
    """Convert :class:`WeeklyPacingPlan` into a dict conforming strictly to ``WeeklyPacingPlanResponse``."""
    tiers: list[KnowledgeTier] = list(active_unfolded_tiers or ["A", "B", "C"])
    if not tiers:
        tiers = ["A"]
    return {
        "path_id": path_id,
        "subject_id": plan.subject_id,
        "week_start": plan.week_start,
        "today_iso": plan.today_iso or plan.week_start,
        "study_goal": plan.study_goal,
        "weekly_minutes_budget": plan.weekly_minutes_budget,
        "study_days_per_week": (
            int(learner_profile.study_days_per_week)
            if learner_profile is not None
            else max(2, len(plan.days) or 5)
        ),
        "daily_budget_minutes": plan.daily_budget_minutes,
        "target_exam_date": learner_profile.target_exam_date if learner_profile else None,
        "current_school_unit_id": learner_profile.current_school_unit_id if learner_profile else None,
        "active_unfolded_tiers": tiers,
        "overdue_cap_applied": plan.overdue_cap_applied,
        "deferred_overdue_count": plan.deferred_overdue_count,
        "deferred_c_tier_kcs": list(plan.deferred_c_tier_kcs),
        "burnout_rescheduled": plan.burnout_rescheduled,
        "burnout_notice_zh": plan.burnout_notice_zh,
        "burnout_notice_en": plan.burnout_notice_en,
        "kaoyan_track": plan.kaoyan_track,
        "kaoyan_track_active_count": plan.kaoyan_track_active_count,
        "kaoyan_track_pruned_count": plan.kaoyan_track_pruned_count,
        "kaoyan_track_notice_zh": plan.kaoyan_track_notice_zh,
        "kaoyan_track_notice_en": plan.kaoyan_track_notice_en,
        "kaoyan_pruned_kc_ids": list(plan.kaoyan_pruned_kc_ids),
        "kpi_summary": plan.kpi_summary.model_dump(),
        "gantt_stages": [s.model_dump() for s in plan.gantt_stages],
        "five_phase_milestones": [m.model_dump() for m in plan.five_phase_milestones],
        "days": [slot.model_dump() for slot in plan.days],
    }


def _resolve_plan_v2_for_progress(
    progress: LearningProgress,
    *,
    registry: AtlasRegistry,
) -> CurriculumPlanV2:
    subject_id = progress.atlas_subject_id or (
        progress.modules[0].knowledge_points[0].subject_id
        if progress.modules and progress.modules[0].knowledge_points
        else ""
    )
    if subject_id and subject_id != "general" and (
        registry.get_v2_plan(subject_id) is not None or registry.get_subject_or_none(subject_id) is not None
    ):
        return curriculum_plan_for_subject(subject_id, registry=registry)
    if progress.modules:
        return _curriculum_plan_from_progress(progress)
    return curriculum_plan_for_subject(subject_id or "j_math", registry=registry)


def get_weekly_pacing_plan_for_path(
    path_id: str,
    *,
    learning_store: LearningStore | None = None,
    registry: AtlasRegistry | None = None,
    practice_db_path: Path | None = None,
    today: date | None = None,
    now: float | None = None,
    telemetry_override: WeeklyTelemetry | None = None,
) -> dict[str, Any]:
    store = learning_store or LearningStore()
    progress = store.load(path_id)
    if progress is None:
        raise FileNotFoundError(f"Learning path not found: {path_id!r}")

    reg = registry or get_atlas_registry()
    plan_v2 = _resolve_plan_v2_for_progress(progress, registry=reg)
    profile = progress.learner_profile or LearnerProfile()
    kst_state = derive_kst_frontier_from_progress(progress, registry=reg)
    due_cards = collect_due_cards_from_progress(
        progress, now=now, practice_db_path=practice_db_path
    )
    telemetry = telemetry_override or collect_weekly_telemetry(
        progress,
        now=now,
        due_count=len(due_cards),
        learning_db_path=store.db_path,
    )
    planner = WeeklyPacingPlanner()
    prereq_map = build_prerequisite_map(plan_v2, registry=reg, progress=progress)
    ref_now_eff = float(now) if now is not None else time.time()
    near_due_cards: list[DueReviewCard] = []
    due_kc_ids = {c.kc_id for c in due_cards}
    kp_meta_nd: dict[str, tuple[str, str]] = {}
    for mod in progress.modules:
        for kp in mod.knowledge_points:
            kid = kp.atlas_kc_id or kp.id
            kp_meta_nd[kp.id] = (kid, mod.id)
            kp_meta_nd[kid] = (kid, mod.id)
    for kp_id, rep in progress.repetition_states.items():
        if is_kp_folded(progress, kp_id) or int(rep.review_count or 0) < 1:
            continue
        near_due_cutoff = ref_now_eff + _domino_near_due_window_days(rep.stability) * _DAY_SECONDS
        if not (ref_now_eff < rep.next_review_at <= near_due_cutoff):
            continue
        atlas_kid, mod_id = kp_meta_nd.get(kp_id, (kp_id, ""))
        if atlas_kid in due_kc_ids:
            continue
        near_due_cards.append(
            DueReviewCard(
                card_id=f"near:{kp_id}",
                kc_id=atlas_kid,
                module_id=mod_id,
                mastery_tier="verified_mastered"
                if (kp_id in progress.delayed_recall_verified_kps or atlas_kid in progress.delayed_recall_verified_kps)
                else ("provisional_mastered" if rep.review_count >= 1 else "practiced_assisted"),
                review_count=max(1, rep.review_count),
                last_review_at=rep.last_review_at,
                effective_anchor_at=rep.effective_anchor_at,
                stability=max(0.5, float(rep.stability or 1.0)),
                difficulty=float(rep.difficulty),
                due_at=float(rep.next_review_at),
                lapse_count=int(rep.lapse_count or 0),
                is_near_due=True,
            )
        )
    weekly_plan = planner.build_weekly_plan(
        plan_v2,
        profile,
        kst_state,
        due_cards,
        telemetry,
        today=today,
        now=now,
        registry=reg,
        active_unfolded_tiers=progress.active_unfolded_tiers,
        folded_kc_ids=progress.folded_kc_ids,
        practice_db_path=practice_db_path,
        prerequisite_map=prereq_map,
        near_due_pool=near_due_cards,
    )
    fire_saved_7d = _count_fire_saved_reviews_7d(practice_db_path, now=now)
    _enrich_plan_with_progress(
        weekly_plan,
        path_id=path_id,
        progress=progress,
        fire_saved_7d=fire_saved_7d,
    )
    return weekly_plan_to_response_dict(
        weekly_plan,
        path_id=path_id,
        learner_profile=profile,
        active_unfolded_tiers=progress.active_unfolded_tiers,
    )


def recompute_pacing_plan_for_path(
    path_id: str,
    *,
    study_goal: StudyGoal | None = None,
    target_exam_date: str | None = None,
    weekly_minutes_budget: int | None = None,
    days_inactive_override: int | None = None,
    learning_store: LearningStore | None = None,
    registry: AtlasRegistry | None = None,
    practice_db_path: Path | None = None,
    today: date | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Recompute pacing via AntiBurnoutRescheduler + exam triage without mutating FSRS/verified mastery."""
    store = learning_store or LearningStore()
    reg = registry or get_atlas_registry()
    telemetry_override: WeeklyTelemetry | None = None

    with store.transaction(path_id, create=False) as tx:
        progress = tx.progress
        profile = (progress.learner_profile or LearnerProfile()).model_copy(deep=True)
        if study_goal is not None:
            profile.study_goal = study_goal
        if target_exam_date is not None:
            profile.target_exam_date = target_exam_date or None
        if weekly_minutes_budget is not None:
            profile.weekly_minutes_budget = max(60, min(1200, int(weekly_minutes_budget)))
        progress.learner_profile = profile

        plan_v2 = _resolve_plan_v2_for_progress(progress, registry=reg)
        kst_state = derive_kst_frontier_from_progress(progress, registry=reg)
        due_cards = collect_due_cards_from_progress(
            progress, now=now, practice_db_path=practice_db_path
        )
        telemetry = collect_weekly_telemetry(
            progress,
            now=now,
            due_count=len(due_cards),
            learning_db_path=store.db_path,
        )
        if days_inactive_override is not None:
            telemetry.days_inactive = max(0, int(days_inactive_override))
        telemetry_override = telemetry

        goal = profile.study_goal
        w_new, w_inter, w_delay, _ = STUDY_GOAL_WEIGHTS[goal]
        daily_budget = max(
            15,
            int(profile.weekly_minutes_budget) // max(1, int(profile.study_days_per_week)),
        )
        c_due = DailyBudgetAllocator.compute_overdue_cap(
            daily_budget,
            w_inter,
            w_delay,
            grade_band=plan_v2.grade_band or "junior_high",
            w_new=w_new,
        )
        weeks_to_exam: float | None = None
        if profile.target_exam_date:
            try:
                ref_d = today or date.today()
                exam_d = date.fromisoformat(str(profile.target_exam_date)[:10])
                weeks_to_exam = max(0.5, (exam_d - ref_d).days / 7.0)
            except ValueError:
                weeks_to_exam = None
        _, _, _, deferred_c, triggered, _, _ = AntiBurnoutRescheduler.reschedule(
            study_goal=goal,
            w_new=w_new,
            w_inter=w_inter,
            w_delay=w_delay,
            curriculum_plan=plan_v2,
            known_set=set(kst_state.known_set),
            telemetry=telemetry,
            due_count=len(due_cards),
            c_due=c_due,
            weekly_minutes_budget=profile.weekly_minutes_budget,
            weeks_to_exam=weeks_to_exam,
            registry=reg,
        )
        if triggered and deferred_c:
            AntiBurnoutRescheduler.sync_folded_state_to_progress(
                progress, deferred_c, collapse_tier_c=False
            )
        else:
            rebuild_unfolded_review_queue(progress)
        tx.touch()

    return get_weekly_pacing_plan_for_path(
        path_id,
        learning_store=store,
        registry=reg,
        practice_db_path=practice_db_path,
        today=today,
        now=now,
        telemetry_override=telemetry_override,
    )


def toggle_daily_task_checkin_for_path(
    path_id: str,
    task_id: str,
    *,
    iso_date: str | None = None,
    completed: bool | None = None,
    learning_store: LearningStore | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Toggle a daily task check-in inside ``LearningProgress.daily_plan_checkins`` (0 FSRS mutation)."""
    store = learning_store or LearningStore()
    clean_tid = str(task_id or "").strip()
    if not clean_tid:
        raise ValueError("task_id must not be empty")
    inferred_date = str(iso_date or "").strip()
    if not inferred_date and ":" in clean_tid:
        head = clean_tid.split(":", 1)[0]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", head):
            inferred_date = head
    resolved_date = inferred_date or (today or date.today()).isoformat()

    with store.transaction(path_id, create=False) as tx:
        progress = tx.progress
        day_map = dict(progress.daily_plan_checkins.get(resolved_date) or {})
        prev_val = bool(day_map.get(clean_tid, False))
        new_val = (not prev_val) if completed is None else bool(completed)
        day_map[clean_tid] = new_val
        progress.daily_plan_checkins[resolved_date] = day_map
        tx.touch()
        done_cnt = sum(1 for v in day_map.values() if v)
        total_seen = len(day_map)

    return {
        "path_id": path_id,
        "task_id": clean_tid,
        "iso_date": resolved_date,
        "completed": new_val,
        "today_done_count": done_cnt,
        "today_total_count": total_seen,
        "mutates_fsrs": False,
        "mutates_verified_mastered": False,
    }


def update_pacing_preferences_for_path(
    path_id: str,
    preferences: Mapping[str, Any] | BaseModel,
    *,
    learning_store: LearningStore | None = None,
    registry: AtlasRegistry | None = None,
    practice_db_path: Path | None = None,
    today: date | None = None,
    now: float | None = None,
    _sync_from_scheduler: bool = False,
) -> dict[str, Any]:
    """Update pacing preferences & folded tiers on a path, then return recomputed weekly plan."""
    store = learning_store or LearningStore()
    prefs_dict = (
        preferences.model_dump(exclude_unset=True)
        if isinstance(preferences, BaseModel)
        else dict(preferences)
    )

    exam_date_updated = False
    synced_exam_date: str | None = None
    synced_subject_id = ""

    with store.transaction(path_id, create=False) as tx:
        progress = tx.progress
        profile = (progress.learner_profile or LearnerProfile()).model_copy(deep=True)
        prev_exam_date = profile.target_exam_date
        for field in (
            "study_goal",
            "weekly_minutes_budget",
            "study_days_per_week",
            "target_exam_date",
            "current_school_unit_id",
        ):
            if field in prefs_dict and prefs_dict[field] is not None:
                setattr(profile, field, prefs_dict[field])
        if "target_exam_date" in prefs_dict and profile.target_exam_date != prev_exam_date:
            exam_date_updated = True
        subject_id = str(progress.atlas_subject_id or "").strip()
        if not subject_id and progress.modules:
            for mod in progress.modules:
                if mod.id == "M0" or mod.id.endswith(".m0") or mod.order == 0:
                    continue
                if mod.knowledge_points:
                    subject_id = str(mod.knowledge_points[0].subject_id or "").strip()
                    if subject_id:
                        break
        synced_subject_id = subject_id
        if "kaoyan_track" in prefs_dict and prefs_dict["kaoyan_track"] is not None:
            if subject_id in UNIV_MATH_SUBJECTS:
                raw_kt = str(prefs_dict["kaoyan_track"]).strip()
                if raw_kt.lower() == "all":
                    profile.kaoyan_track = "all"
                elif raw_kt.upper() in {"M1", "M2", "M3"}:
                    profile.kaoyan_track = raw_kt.upper()  # type: ignore[assignment]
                else:
                    raise ValueError(f"Invalid kaoyan_track: {prefs_dict['kaoyan_track']!r}")
        if subject_id not in UNIV_MATH_SUBJECTS:
            profile.kaoyan_track = None
        progress.learner_profile = profile
        synced_exam_date = profile.target_exam_date

        if "active_unfolded_tiers" in prefs_dict and prefs_dict["active_unfolded_tiers"] is not None:
            raw_tiers = [str(t).strip().upper() for t in prefs_dict["active_unfolded_tiers"] if str(t).strip()]
            if not raw_tiers:
                raise ValueError("active_unfolded_tiers must contain at least one tier.")
            progress.active_unfolded_tiers = raw_tiers  # type: ignore[assignment]
            if "C" in progress.active_unfolded_tiers and progress.folded_kc_ids:
                reg = registry or get_atlas_registry()
                kept_folded: list[str] = []
                for kid in progress.folded_kc_ids:
                    kc = reg.get_kc_or_none(kid)
                    if kc is not None and kc.tier == "C":
                        continue
                    kept_folded.append(kid)
                progress.folded_kc_ids = kept_folded

        rebuild_unfolded_review_queue(progress)
        tx.touch()

    if exam_date_updated and not _sync_from_scheduler and synced_exam_date:
        try:
            from deeptutor.services.practice.scheduler import save_study_target

            sig = inspect.signature(save_study_target)
            if "_sync_from_pacing" in sig.parameters:
                save_study_target(
                    exam_date=synced_exam_date,
                    subject_id=synced_subject_id or None,
                    _sync_from_pacing=True,
                )
        except (TypeError, Exception):
            pass

    return get_weekly_pacing_plan_for_path(
        path_id,
        learning_store=store,
        registry=registry,
        practice_db_path=practice_db_path,
        today=today,
        now=now,
    )


def inject_exam_roi_into_pacing(
    path_id: str,
    *,
    active_exam_set_ids: Sequence[str] | None = None,
    target_exam_date: str | None = None,
    learning_store: LearningStore | None = None,
    registry: AtlasRegistry | None = None,
    practice_db_path: Path | None = None,
    today: date | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Re-weight and reorder weekly pacing tasks using Exam Heatmap ROI & Q3_defer folding."""
    from deeptutor.services.exam_heatmap.roi_engine import compute_exam_overlay

    store = learning_store or LearningStore()
    reg = registry or get_atlas_registry()
    ref_today = today or date.today()
    ref_now = float(now) if now is not None else time.time()

    with store.transaction(path_id, create=False) as tx:
        progress = tx.progress
        profile = (progress.learner_profile or LearnerProfile()).model_copy(deep=True)
        changed = False
        if active_exam_set_ids is not None:
            clean_sets = [str(s).strip() for s in active_exam_set_ids if str(s).strip()]
            profile.active_exam_set_ids = clean_sets
            changed = True
        if target_exam_date is not None:
            clean_date = str(target_exam_date).strip() or None
            profile.target_exam_date = clean_date
            changed = True
        if changed:
            progress.learner_profile = profile
            tx.touch()

    progress = store.load(path_id)
    if progress is None:
        raise FileNotFoundError(f"Learning path not found: {path_id!r}")

    profile = progress.learner_profile or LearnerProfile()
    plan_v2 = _resolve_plan_v2_for_progress(progress, registry=reg)
    kst_state = derive_kst_frontier_from_progress(progress, registry=reg)
    due_cards = collect_due_cards_from_progress(
        progress, now=ref_now, practice_db_path=practice_db_path
    )
    telemetry = collect_weekly_telemetry(
        progress,
        now=ref_now,
        due_count=len(due_cards),
        learning_db_path=store.db_path,
    )

    subject_id = str(progress.atlas_subject_id or plan_v2.subject_id or "").strip()
    raw_track = str(getattr(profile, "kaoyan_track", None) or "M1").strip().upper()
    track: Literal["M1", "M2", "M3"] = raw_track if raw_track in {"M1", "M2", "M3"} else "M1"  # type: ignore[assignment]
    set_id = profile.active_exam_set_ids[0] if profile.active_exam_set_ids else None

    overlay: dict[str, Any] = {}
    try:
        scope_kind = "atlas_subject" if subject_id and subject_id != "general" else "custom_path"
        scope_id = subject_id if scope_kind == "atlas_subject" else path_id
        overlay = compute_exam_overlay(
            scope_kind=scope_kind,
            scope_id=scope_id,
            path_id=path_id,
            track=track,
            set_id=set_id,
            mode="blended" if set_id else "official_only",
            now=ref_now,
        )
    except Exception:
        overlay = {}

    kc_heat: dict[str, dict[str, Any]] = overlay.get("kc_heat") or {}
    unit_heat: dict[str, dict[str, Any]] = overlay.get("unit_heat") or {}

    planner = WeeklyPacingPlanner()
    weekly_plan = planner.build_weekly_plan(
        plan_v2,
        profile,
        kst_state,
        due_cards,
        telemetry,
        today=ref_today,
        now=ref_now,
        registry=reg,
        active_unfolded_tiers=progress.active_unfolded_tiers,
        folded_kc_ids=progress.folded_kc_ids,
        practice_db_path=practice_db_path,
    )
    fire_saved_7d = _count_fire_saved_reviews_7d(practice_db_path, now=ref_now)
    _enrich_plan_with_progress(
        weekly_plan,
        path_id=path_id,
        progress=progress,
        fire_saved_7d=fire_saved_7d,
    )

    days_to_exam = weekly_plan.kpi_summary.exam_countdown_days
    behind_pct = max(0, 50 - int(weekly_plan.kpi_summary.plan_progress_pct or 0))
    should_fold_q3 = (days_to_exam is not None and days_to_exam < 90) or (behind_pct > 20) or weekly_plan.burnout_rescheduled

    def _task_roi_rank(task: DailyTaskItem) -> tuple[int, float]:
        info = kc_heat.get(task.kp_id) or {}
        q = str(info.get("quadrant") or "")
        roi = float(info.get("roi") or 0.0)
        q_prio = {"Q1_goldmine": 0, "Q2_guard": 1, "Q4_ballast": 2, "Q3_defer": 3}.get(q, 2)
        return (q_prio, -roi)

    deferred_q3_kcs = list(weekly_plan.deferred_c_tier_kcs)
    deferred_q3_set = set(deferred_q3_kcs)

    for slot in weekly_plan.days:
        for task in slot.tasks:
            info = kc_heat.get(task.kp_id) or {}
            q = str(info.get("quadrant") or "")
            if q == "Q1_goldmine":
                task.quadrant = "high_yield_weak"
                task.tag_zh = "高产黄金矿"
            elif q == "Q2_guard":
                task.quadrant = "high_yield_decaying"
                task.tag_zh = "高频防遗忘"
            elif q == "Q3_defer":
                task.quadrant = "low_yield_defer"
                if should_fold_q3:
                    task.tag_zh = "低产边角·可展开"
                    if task.kp_id not in deferred_q3_set:
                        deferred_q3_set.add(task.kp_id)
                        deferred_q3_kcs.append(task.kp_id)
        slot.tasks.sort(key=_task_roi_rank)

    if should_fold_q3 and unit_heat:
        for stage in weekly_plan.gantt_stages:
            uid = stage.unit_id or ""
            uinfo = unit_heat.get(uid) or {}
            u_weight = float(uinfo.get("exam_weight") or 0.0)
            q1_cnt = int(uinfo.get("q1_count") or 0)
            if uid in unit_heat and u_weight < 0.20 and q1_cnt == 0 and stage.status != "completed":
                stage.status = "compressed"

    weekly_plan.deferred_c_tier_kcs = deferred_q3_kcs

    return weekly_plan_to_response_dict(
        weekly_plan,
        path_id=path_id,
        learner_profile=profile,
        active_unfolded_tiers=progress.active_unfolded_tiers,
    )


__all__ = [
    "AntiBurnoutRescheduler",
    "DOMINO_BONUS_PER_WEIGHTED_PREREQ",
    "DOMINO_HIGH_DIFFICULTY_NORM_THRESHOLD",
    "DOMINO_HIGH_RISK_THRESHOLD",
    "DOMINO_MAX_BONUS",
    "DOMINO_MIN_COVERED_PREREQS",
    "DOMINO_NEAR_DUE_WINDOW_DAYS",
    "DailyBudgetAllocator",
    "DueReviewCard",
    "GRADE_BAND_CONFIG",
    "GradeBand",
    "GradeBandSpec",
    "KAOYAN_7_STAGE_WEIGHTS",
    "KAOYAN_TOTAL_HOURS",
    "KstFrontierState",
    "STUDY_GOAL_WEIGHTS",
    "StudyGoal",
    "WeeklyPacingPlanner",
    "build_prerequisite_map",
    "collect_due_cards_from_progress",
    "collect_weekly_telemetry",
    "compute_kaoyan_7_stage_hours",
    "curriculum_plan_for_subject",
    "derive_kst_frontier_from_progress",
    "get_weekly_pacing_plan_for_path",
    "inject_exam_roi_into_pacing",
    "recompute_pacing_plan_for_path",
    "toggle_daily_task_checkin_for_path",
    "update_pacing_preferences_for_path",
    "validate_zero_tier_c_deadlock",
    "weekly_plan_to_response_dict",
]
