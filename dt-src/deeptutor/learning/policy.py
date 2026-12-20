"""Mastery Path policy — pure decisions over a :class:`LearningProgress`.

No LLM calls, no I/O. This is the engine the chat-loop tutor consults each
turn. It answers three questions:

* **is this objective mastered?** (:func:`is_mastered` — a HARD, per-type gate)
* **what should the learner work on next?** (:func:`next_objective`)
* **what does the whole map look like?** (:func:`map_summary`)

The gate is the heart of mastery-based learning. An objective only counts as
mastered when the evidence clears its threshold, and :func:`next_objective`
keeps returning the same objective until it does — advancement is *computed
from what is mastered*, never tracked by a stage counter. Objective ordering
follows module order then knowledge-point order; an objective the learner has
already proven is skipped (the "test out" / compression path) because the gate
reads proven mastery, not a fixed sequence of stages.
"""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any

from deeptutor.learning.mastery import compute_mastery
from deeptutor.learning.models import (
    UNIV_MATH_SUBJECTS,
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    RepetitionState,
    ReviewTask,
    normalize_template_quality,
)
from deeptutor.learning.pending import PublicPendingQuestion, public_pending_question

# Quantitative gate for objective knowledge types: the learner must reach this
# mastery (recency-weighted accuracy; see ``mastery.compute_mastery``) before
# the objective unlocks. ~0.9 mirrors Alpha School's "90% before you advance".
QUANTITATIVE_GATE: dict[KnowledgeType, float] = {
    KnowledgeType.MEMORY: 0.9,
    KnowledgeType.PROCEDURE: 0.9,
}

# CONCEPT / DESIGN are gated qualitatively — a Feynman-style explanation judged
# by the tutor via ``mastery_assess`` — rather than by string-graded accuracy,
# because there is rarely a single canonical right answer to match against.
QUALITATIVE_TYPES: frozenset[KnowledgeType] = frozenset(
    {KnowledgeType.CONCEPT, KnowledgeType.DESIGN}
)

# Display mastery a qualitative pass maps to, so the map's colours agree with
# the gate even though qualitative mastery is a boolean, not a score. (The
# fail-side display is handled in ``LearningService.record_qualitative``.)
_QUALITATIVE_PASS_DISPLAY = 1.0


def path_display_name(progress: LearningProgress) -> str:
    """What to call this path, everywhere it is named.

    A path's own :attr:`~deeptutor.learning.models.LearningProgress.name` wins.
    Without one the first module's name stands in, and failing that the storage
    id — the behaviour every surface implemented separately before this
    function existed, which is why rebuilding a map used to rename the path
    (``mastery_build`` replaces module one) and why three surfaces could
    disagree about the same path.

    Derivation is the fallback, never the record: a named path keeps its name
    across every rebuild.
    """
    named = str(progress.name or "").strip()
    if named:
        return named
    first_module = progress.modules[0].name.strip() if progress.modules else ""
    return first_module or progress.book_id


def gate_threshold(kp_type: KnowledgeType) -> float:
    """The quantitative mastery bar for *kp_type* (qualitative types report
    their pass-display value so callers have a single number to show)."""
    if kp_type in QUALITATIVE_TYPES:
        return _QUALITATIVE_PASS_DISPLAY
    return QUANTITATIVE_GATE.get(kp_type, 0.9)


def _placement_test_out_for_kp(progress: LearningProgress, kp: KnowledgePoint):
    if kp.id in progress.placement_test_outs:
        return progress.placement_test_outs[kp.id]
    if kp.atlas_kc_id and kp.atlas_kc_id in progress.placement_test_outs:
        return progress.placement_test_outs[kp.atlas_kc_id]
    return None


def is_valid_placement_test_out(progress: LearningProgress, kp: KnowledgePoint) -> bool:
    """Return True iff *kp* has a ``"dedicated_verified"`` (or legacy ``"dedicated"``) placement test-out entry."""
    tout = _placement_test_out_for_kp(progress, kp)
    return (
        tout is not None
        and normalize_template_quality(getattr(tout, "template_quality", "dedicated"))
        == "dedicated_verified"
    )


def _is_generic_placement_kp(progress: LearningProgress, kp: KnowledgePoint) -> bool:
    tout = _placement_test_out_for_kp(progress, kp)
    return (
        tout is not None
        and normalize_template_quality(getattr(tout, "template_quality", "dedicated"))
        != "dedicated_verified"
    )


def _advisory_score(progress: LearningProgress, kp: KnowledgePoint) -> float:
    if kp.id in progress.placement_advisory_scores:
        return float(progress.placement_advisory_scores[kp.id])
    if kp.atlas_kc_id and kp.atlas_kc_id in progress.placement_advisory_scores:
        return float(progress.placement_advisory_scores[kp.atlas_kc_id])
    return 0.5


def is_assessed_mastered(progress: LearningProgress, kp: KnowledgePoint) -> bool:
    """Whether ``kp`` clears its mastery gate.

    * MEMORY / PROCEDURE: recency-weighted accuracy ≥ the type's threshold.
    * CONCEPT / DESIGN: a recorded qualitative pass (``mastery_assess``).
    * Review decay warnings >= 2 revoke assessed mastery (M8-A / M8-STEM).
    * Generic placement entries and stray ``plc_`` attempts on non-dedicated KCs
      never grant assessed mastery.
    """
    if int(progress.review_decay_warnings.get(kp.id, 0) or 0) >= 2:
        return False
    if not set(kp.required_visual_tasks).issubset(visual_achievements(progress, kp.id)):
        return False
    if kp.type in QUALITATIVE_TYPES:
        return bool(progress.qualitative_mastery.get(kp.id, False))
    has_plc_attempt = any(
        a.knowledge_point_id == kp.id
        and not a.voided
        and a.independent
        and str(a.question_id or "").startswith("plc_")
        for a in progress.quiz_attempts
    )
    if _is_generic_placement_kp(progress, kp) or (
        has_plc_attempt and not is_valid_placement_test_out(progress, kp)
    ):
        non_plc_correctness = [
            0.5 if a.result == "partial" else a.is_correct
            for a in progress.quiz_attempts
            if a.knowledge_point_id == kp.id
            and not a.voided
            and a.independent
            and not str(a.question_id or "").startswith("plc_")
        ]
        return compute_mastery(non_plc_correctness) >= gate_threshold(kp.type)
    return progress.mastery_levels.get(kp.id, 0.0) >= gate_threshold(kp.type)


def visual_achievements(progress: LearningProgress, kp_id: str) -> list[str]:
    """Independent source-verified visual tasks, separate from generic text scores."""
    return sorted(
        {
            event.visual_context["task"]
            for event in progress.learning_evidence
            if event.knowledge_point_id == kp_id
            and event.result == "correct"
            and event.visual_context.get("task")
            and event.visual_context.get("key_status") == "verified"
            and not event.hints_used
        }
    )


def _has_dedicated_placement_test_out(
    progress: LearningProgress,
    kp_id: str,
    kp: KnowledgePoint | None = None,
) -> bool:
    if kp is not None:
        return is_valid_placement_test_out(progress, kp)
    for mod in progress.modules:
        for candidate in mod.knowledge_points:
            if candidate.id == kp_id:
                return is_valid_placement_test_out(progress, candidate)
    tout = progress.placement_test_outs.get(kp_id)
    return (
        tout is not None
        and normalize_template_quality(getattr(tout, "template_quality", "dedicated"))
        == "dedicated_verified"
    )


def learning_stage(
    progress: LearningProgress,
    kp_id: str,
    *,
    kp: KnowledgePoint | None = None,
) -> str:
    allow_plc = _has_dedicated_placement_test_out(progress, kp_id, kp=kp)
    attempts = [
        item
        for item in progress.quiz_attempts
        if item.knowledge_point_id == kp_id
        and not item.voided
        and (not str(item.question_id or "").startswith("plc_") or allow_plc)
    ]
    evidence = [
        item
        for item in progress.learning_evidence
        if item.knowledge_point_id == kp_id and item.source != "fire_implicit"
    ]
    if any(item.independent and item.is_correct for item in attempts) or any(
        item.assessment_type == "qualitative" and item.result == "correct" and not item.hints_used
        for item in evidence
    ):
        return "independently_demonstrated"
    if any(not item.independent for item in attempts) or any(item.hints_used for item in evidence):
        return "practiced_with_help"
    if attempts or evidence:
        return "practiced_not_demonstrated"
    explained = progress.explained_objectives.get(kp_id)
    if not explained:
        return "not_yet_covered"
    if (
        explained.get("coverage") == "partial"
        and explained.get("explanation_quote")
        and explained.get("delivery", {}).get("turn_id")
    ):
        return "partially_explained"
    # Keep historical notes, but do not invent proof of published teaching or
    # imply that a summary covered every part of a composite objective.
    return "teaching_record_unverified"


def mastery_source(progress: LearningProgress, kp: KnowledgePoint) -> str:
    """Return ``system``, ``placement``, or ``learner`` provenance for a cleared waypoint."""

    if is_assessed_mastered(progress, kp):
        return "system"
    if is_valid_placement_test_out(progress, kp):
        return "placement"
    if kp.id in progress.learner_mastery_overrides:
        return "learner"
    return ""


def is_mastered(progress: LearningProgress, kp: KnowledgePoint) -> bool:
    """Whether the route may advance past ``kp``.

    The deterministic assessed gate remains available through
    :func:`is_assessed_mastered`.  An explicit learner claim may advance the
    route, but every public report exposes that different provenance.
    """

    return bool(mastery_source(progress, kp))


def display_mastery(progress: LearningProgress, kp: KnowledgePoint) -> float:
    """A 0..1 number for the map UI. Qualitatively-mastered points show full;
    otherwise the recency-weighted accuracy stands in."""
    if kp.type in QUALITATIVE_TYPES and progress.qualitative_mastery.get(kp.id):
        return _QUALITATIVE_PASS_DISPLAY
    return float(progress.mastery_levels.get(kp.id, 0.0))


def objective_status(progress: LearningProgress, kp: KnowledgePoint) -> str:
    """``"mastered"`` | ``"learning"`` | ``"new"`` for one knowledge point."""
    if is_mastered(progress, kp):
        return "mastered"
    seen = any(a.knowledge_point_id == kp.id for a in progress.quiz_attempts) or (
        kp.id in progress.qualitative_mastery
    )
    return "learning" if seen else "new"


def _resolve_ext_kcs(
    progress: LearningProgress, ext_kcs: set[str] | frozenset[str] | None = None
) -> set[str]:
    ext = set(ext_kcs or ())
    target_subj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    for mod in progress.modules:
        is_m0 = mod.id == "M0" or mod.id.endswith(".m0") or mod.order == 0
        for kp in mod.knowledge_points:
            kp_subj = str(getattr(kp, "subject_id", "") or "").strip()
            if is_m0 or (target_subj and kp_subj and kp_subj != target_subj):
                ext.add(kp.id)
                if kp.atlas_kc_id:
                    ext.add(kp.atlas_kc_id)
    return ext


KAOYAN_ACTIVE_TRACKS: frozenset[str] = frozenset({"M1", "M2", "M3"})


def active_kaoyan_track(progress: LearningProgress) -> str | None:
    """Return active Kaoyan exam track (``"M1"``/``"M2"``/``"M3"``) for university math paths."""
    subj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    if not subj:
        for mod in getattr(progress, "modules", ()) or ():
            if mod.id == "M0" or mod.id.endswith(".m0") or mod.order == 0:
                continue
            for kp in getattr(mod, "knowledge_points", ()) or ():
                kp_subj = str(getattr(kp, "subject_id", "") or "").strip()
                if kp_subj:
                    subj = kp_subj
                    break
            if subj:
                break
    if subj not in UNIV_MATH_SUBJECTS:
        return None
    profile = getattr(progress, "learner_profile", None)
    raw = getattr(profile, "kaoyan_track", None) if profile is not None else None
    clean = str(raw or "").strip().upper()
    return clean if clean in KAOYAN_ACTIVE_TRACKS else None


def is_kp_kaoyan_pruned(
    progress: LearningProgress,
    kp_id: str,
    *,
    registry: Any | None = None,
) -> bool:
    """Return True iff *kp_id* belongs to university math and is outside the active Kaoyan track."""
    track = active_kaoyan_track(progress)
    if track is None:
        return False
    raw_id = str(kp_id or "").strip()
    if not raw_id:
        return False
    lookup_id = (
        raw_id.split(":", 2)[2]
        if raw_id.startswith("detour:") and raw_id.count(":") >= 2 and raw_id.split(":", 2)[2]
        else raw_id
    )

    kp_obj, _, _ = find_knowledge_point(progress, lookup_id)
    if kp_obj is None:
        for mod in progress.modules:
            for candidate in mod.knowledge_points:
                if candidate.atlas_kc_id == lookup_id:
                    kp_obj = candidate
                    break
            if kp_obj is not None:
                break
    eff_id = (kp_obj.atlas_kc_id or kp_obj.id) if kp_obj is not None else lookup_id

    reg = registry
    if reg is None:
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            reg = get_atlas_registry()
        except Exception:
            reg = None

    def _lookup_kc(cand_id: str) -> Any | None:
        if reg is None or not cand_id:
            return None
        getter = getattr(reg, "get_kc_or_none", None)
        if callable(getter):
            return getter(cand_id)
        try:
            return reg.get_kc(cand_id)
        except Exception:
            return None

    kc_spec = _lookup_kc(eff_id)
    if kc_spec is None and eff_id != lookup_id:
        kc_spec = _lookup_kc(lookup_id)

    if kc_spec is not None:
        kc_subj = str(getattr(kc_spec, "subject_id", "") or "").strip()
        if kc_subj not in UNIV_MATH_SUBJECTS:
            return False
        return track not in set(getattr(kc_spec, "kaoyan_tracks", ()) or ())

    if reg is not None:
        resolver = getattr(reg, "resolve_v2_kc_ids", None)
        v2_ids = resolver(eff_id) if callable(resolver) else []
        if not v2_ids and eff_id != lookup_id and callable(resolver):
            v2_ids = resolver(lookup_id)
        if v2_ids:
            v2_specs = [spec for spec in (_lookup_kc(vid) for vid in v2_ids) if spec is not None]
            if v2_specs:
                if all(
                    str(getattr(s, "subject_id", "") or "").strip() not in UNIV_MATH_SUBJECTS
                    for s in v2_specs
                ):
                    return False
                return not any(
                    str(getattr(s, "subject_id", "") or "").strip() in UNIV_MATH_SUBJECTS
                    and track in set(getattr(s, "kaoyan_tracks", ()) or ())
                    for s in v2_specs
                )

    kc_subj = str(getattr(kp_obj, "subject_id", "") or "").strip() if kp_obj is not None else ""
    if not kc_subj and "." in eff_id:
        kc_subj = eff_id.split(".", 1)[0].strip()
    if kc_subj and kc_subj not in UNIV_MATH_SUBJECTS:
        return False
    if kp_obj is not None and ("kaoyan_tracks" in kp_obj.model_fields_set or kp_obj.kaoyan_tracks):
        return track not in set(kp_obj.kaoyan_tracks)
    if str(getattr(progress, "atlas_subject_id", "") or "").strip() == "u_prob" and track == "M2":
        return True
    return False


def _is_kp_tier_folded(
    progress: LearningProgress,
    kp_id: str,
    *,
    kp_tier: str | None = None,
    ext_kcs: set[str] | frozenset[str] | None = None,
) -> bool:
    """Return True if *kp_id* is folded via ``folded_kc_ids`` or ``active_unfolded_tiers``.

    External prerequisites (M0 / cross-subject ``ext_kcs``) are exempt from target-subject
    tier folding unless explicitly listed in ``progress.folded_kc_ids``.
    """
    raw_id = str(kp_id or "").strip()
    if not raw_id:
        return False
    lookup_id = raw_id
    if raw_id.startswith("detour:"):
        parts = raw_id.split(":", 2)
        if len(parts) == 3 and parts[2]:
            lookup_id = parts[2]
    folded_set = set(getattr(progress, "folded_kc_ids", None) or ())
    if raw_id in folded_set or lookup_id in folded_set:
        return True
    kp_obj, _, _ = find_knowledge_point(progress, lookup_id)
    if kp_obj is None:
        for mod in progress.modules:
            for candidate in mod.knowledge_points:
                if candidate.atlas_kc_id == lookup_id:
                    kp_obj = candidate
                    break
            if kp_obj is not None:
                break
    if kp_obj is not None and kp_obj.atlas_kc_id and kp_obj.atlas_kc_id in folded_set:
        return True
    ext_set = _resolve_ext_kcs(progress, ext_kcs)
    if raw_id in ext_set or lookup_id in ext_set:
        return False
    target_subj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    if kp_obj is None and target_subj and "." in lookup_id:
        kc_subj = lookup_id.split(".", 1)[0]
        if kc_subj and kc_subj != target_subj:
            return False
    tier = kp_tier
    if tier is None and kp_obj is not None:
        tier = getattr(kp_obj, "tier", None)
    if tier is None and "." in lookup_id:
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            kc_spec = get_atlas_registry().get_kc(lookup_id)
            kc_subj = str(getattr(kc_spec, "subject_id", "") or "").strip()
            if target_subj and kc_subj and kc_subj != target_subj:
                return False
            tier = getattr(kc_spec, "tier", None)
        except Exception:
            pass
    eff_tier = str(tier or "A").strip().upper() or "A"
    unfolded = {
        str(t).strip().upper()
        for t in (getattr(progress, "active_unfolded_tiers", None) or ("A", "B", "C"))
        if str(t).strip()
    }
    if not unfolded:
        unfolded = {"A", "B", "C"}
    return eff_tier not in unfolded


def is_kp_folded(
    progress: LearningProgress,
    kp_id: str,
    *,
    kp_tier: str | None = None,
    ext_kcs: set[str] | frozenset[str] | None = None,
    include_kaoyan_track: bool = True,
) -> bool:
    """Return True if *kp_id* is folded via tiers/explicit list or Kaoyan track pruning."""
    if _is_kp_tier_folded(progress, kp_id, kp_tier=kp_tier, ext_kcs=ext_kcs):
        return True
    if include_kaoyan_track and is_kp_kaoyan_pruned(progress, kp_id):
        return True
    return False


def rebuild_unfolded_review_queue(progress: LearningProgress, sched: Any | None = None) -> list[str]:
    """Prune folded runtime pointers and rebuild ``progress.review_queue`` immediately."""
    if progress.detour_stack:
        progress.detour_stack = [
            frame
            for frame in progress.detour_stack
            if not is_kp_folded(progress, frame.target_atlas_kc_id)
        ]
    if progress.pending_question is not None and is_kp_folded(
        progress, progress.pending_question.knowledge_point_id
    ):
        progress.pending_question = None
    if sched is None:
        from deeptutor.learning.review_strategy import scheduler_for_progress

        sched = scheduler_for_progress(progress)
    progress.review_queue = sched.build_review_queue(progress)
    return [task.knowledge_point_id for task in progress.review_queue]


def reviewable_tasks(progress: LearningProgress) -> list[ReviewTask]:
    """Scheduled items for unfolded objectives that have cleared the mastery gate.

    Failed attempts can also carry retry schedules, but review mode is limited
    to work the learner has already mastered.
    """
    mastered_ids = {
        kp.id
        for module in progress.modules
        for kp in module.knowledge_points
        if not is_kp_folded(progress, kp.id, kp_tier=getattr(kp, "tier", None))
        and is_mastered(progress, kp)
    }
    return [
        task
        for task in progress.review_queue
        if task.knowledge_point_id in mastered_ids
        and not is_kp_folded(progress, task.knowledge_point_id)
    ]


def due_reviews(progress: LearningProgress, *, now: float | None = None) -> list[ReviewTask]:
    """Mastered spaced-repetition tasks whose ``due_at`` has passed, highest forgetting
    risk first. Pure read over ``progress.review_queue`` (built by the scheduler)."""
    from deeptutor.learning.scheduler import review_sort_key

    moment = time.time() if now is None else now
    due = [task for task in reviewable_tasks(progress) if task.due_at <= moment]
    due.sort(key=lambda task: review_sort_key(task, now=moment))
    return due


@dataclass(frozen=True)
class NextStep:
    """What the tutor should do next, decided by the gate — not a stage cursor.

    ``action`` is advisory for the model's pedagogy; the binding fact is the
    objective and whether it is mastered. Values:

    * ``answer_pending`` — a posed question awaits the learner's answer.
    * ``review`` — a spaced-repetition item is due.
    * ``probe`` — an untouched objective; test out before teaching.
    * ``teach`` — teach an untouched objective before assessing it, by request.
    * ``practice`` — a quantitative objective below its gate.
    * ``assess`` — a qualitative objective awaiting a Feynman-style check.
    * ``complete`` — every objective mastered, nothing due.
    """

    action: str
    module_id: str = ""
    module_name: str = ""
    knowledge_point_id: str = ""
    knowledge_point_name: str = ""
    knowledge_point_type: str = ""
    status: str = ""
    gate: str = ""
    mastery: float = 0.0
    threshold: float = 0.0
    reason: str = ""
    forgetting_risk: float = 0.0
    pending_prompt: str = ""
    pending_question: PublicPendingQuestion | None = None
    session_id: str = ""
    detour_depth: int = 0
    detour_parent_kp_id: str = ""
    detour_reason: str = ""

    def to_dict(self) -> dict:
        return {
            "action": self.action,
            "module_id": self.module_id,
            "module_name": self.module_name,
            "knowledge_point_id": self.knowledge_point_id,
            "knowledge_point_name": self.knowledge_point_name,
            "knowledge_point_type": self.knowledge_point_type,
            "status": self.status,
            "gate": self.gate,
            "mastery": round(self.mastery, 3),
            "threshold": round(self.threshold, 3),
            "reason": self.reason,
            "forgetting_risk": round(self.forgetting_risk, 3),
            "pending_prompt": self.pending_prompt,
            "pending_question": (
                self.pending_question.to_dict() if self.pending_question is not None else None
            ),
            "session_id": self.session_id,
            "detour_depth": self.detour_depth,
            "detour_parent_kp_id": self.detour_parent_kp_id,
            "detour_reason": self.detour_reason,
        }


def find_knowledge_point(
    progress: LearningProgress, kp_id: str
) -> tuple[KnowledgePoint | None, str, str]:
    """Return ``(kp, module_id, module_name)`` for *kp_id*, or ``(None, "", "")``."""
    for module in progress.modules:
        for kp in module.knowledge_points:
            if kp.id == kp_id:
                return kp, module.id, module.name
    return None, "", ""


def resolve_active_objective(
    progress: LearningProgress,
    kp_id: str,
    *,
    registry: object | None = None,
) -> tuple[KnowledgePoint | None, str, str]:
    """Resolve an objective inside ``progress.modules`` OR a virtual cross-subject DetourFrame."""
    kp, mod_id, mod_name = find_knowledge_point(progress, kp_id)
    if kp is not None:
        return kp, mod_id, mod_name
    raw_id = str(kp_id or "").strip()
    if not raw_id.startswith("detour:"):
        return None, "", ""
    parts = raw_id.split(":", 2)
    if len(parts) < 3 or not parts[1] or not parts[2]:
        return None, "", ""
    _, detour_id, atlas_kc_id = parts
    frame = next(
        (
            f
            for f in progress.detour_stack
            if f.detour_id == detour_id and f.target_atlas_kc_id == atlas_kc_id
        ),
        None,
    )
    if frame is None:
        frame = next(
            (f for f in progress.detour_stack if f.target_atlas_kc_id == atlas_kc_id),
            None,
        )
    if frame is None:
        return None, "", ""

    kc_spec = None
    reg = registry
    if reg is None:
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            reg = get_atlas_registry()
        except (ImportError, FileNotFoundError, OSError, ValueError):
            reg = None
    if reg is not None:
        try:
            kc_spec = reg.get_kc(atlas_kc_id)
        except (KeyError, LookupError, ValueError):
            kc_spec = None

    kp_type_raw = str(getattr(kc_spec, "kp_type", "procedure") or "procedure")
    try:
        kp_type = KnowledgeType(kp_type_raw)
    except ValueError:
        kp_type = KnowledgeType.PROCEDURE
    name = (
        str(getattr(kc_spec, "name_zh", "") or "")
        or frame.target_name_zh
        or atlas_kc_id
    )
    stage_map = {
        "hook": "hook",
        "worked_example": "ladder",
        "micro_check": "verify",
    }
    virtual_kp = KnowledgePoint(
        id=raw_id,
        name=name,
        type=kp_type,
        module_id=f"detour_mod:{detour_id}",
        atlas_kc_id=atlas_kc_id,
        subject_id=str(getattr(kc_spec, "subject_id", "") or ""),
        grade_band=str(getattr(kc_spec, "grade_band", "") or ""),
        atlas_prerequisite_ids=list(getattr(kc_spec, "prerequisite_ids", ()) or ()),
        stem_micro_stage=stage_map.get(frame.stage, "hook"),  # type: ignore[arg-type]
    )
    return virtual_kp, f"detour_mod:{detour_id}", f"先修地基补丁 · {name}"


def gate_kind(kp: KnowledgePoint) -> str:
    """Which gate ``kp`` has to clear — ``qualitative`` or ``quantitative``.

    Public because the tutor's tools report it too: a quiz attempt on a
    qualitative objective moves ``mastery_levels`` without moving the gate,
    so every surface that shows a mastery number has to be able to say which
    kind of gate that number is being read against.
    """
    return "qualitative" if kp.type in QUALITATIVE_TYPES else "quantitative"


def next_objective(
    progress: LearningProgress,
    *,
    now: float | None = None,
    pending_session_id: str = "",
) -> NextStep:
    """Decide the next thing to work on. Order of precedence:

    1. an outstanding posed question (grade it before moving on);
    1.5. top frame on ``progress.detour_stack`` (3-minute prerequisite patch);
    2. a due spaced-repetition review (don't let mastered ground decay);
    3. the first not-yet-mastered objective in module/KP order (the gate IS
       the cursor — mastered objectives are skipped);
    4. otherwise the path is complete.
    """
    pending = progress.pending_question
    if pending is not None and not is_kp_folded(progress, pending.knowledge_point_id):
        kp, module_id, module_name = resolve_active_objective(progress, pending.knowledge_point_id)
        return NextStep(
            action="answer_pending",
            module_id=module_id or pending.module_id,
            module_name=module_name,
            knowledge_point_id=pending.knowledge_point_id,
            knowledge_point_name=kp.name if kp else "",
            knowledge_point_type=kp.type.value if kp else "",
            status=objective_status(progress, kp) if kp else "learning",
            gate=gate_kind(kp) if kp else "",
            mastery=display_mastery(progress, kp) if kp else 0.0,
            threshold=gate_threshold(kp.type) if kp else 0.0,
            reason="A posed question is awaiting the learner's answer; grade it with mastery_grade.",
            pending_prompt=pending.prompt,
            pending_question=public_pending_question(pending),
            session_id=str(pending_session_id or ""),
        )

    if progress.detour_stack:
        for top in reversed(progress.detour_stack):
            if is_kp_folded(progress, top.target_atlas_kc_id):
                continue
            virtual_id = f"detour:{top.detour_id}:{top.target_atlas_kc_id}"
            kp, module_id, module_name = resolve_active_objective(progress, virtual_id)
            if kp is not None:
                reason_code = top.trigger_misconception_code or top.target_name_zh or top.target_atlas_kc_id
                return NextStep(
                    action="detour_patch",
                    module_id=module_id,
                    module_name=module_name,
                    knowledge_point_id=virtual_id,
                    knowledge_point_name=kp.name,
                    knowledge_point_type=kp.type.value,
                    status="learning",
                    gate=gate_kind(kp),
                    mastery=display_mastery(progress, kp),
                    threshold=gate_threshold(kp.type),
                    reason=f"先修地基补丁（层级 {top.depth}/2）：{reason_code}",
                    detour_depth=top.depth,
                    detour_parent_kp_id=top.parent_kp_id,
                    detour_reason=reason_code,
                )

    deferred_ids = set(progress.deferred_objectives)
    due = [
        task
        for task in due_reviews(progress, now=now)
        if task.knowledge_point_id not in deferred_ids
        and not is_kp_folded(progress, task.knowledge_point_id)
    ]
    if due:
        kp, module_id, module_name = find_knowledge_point(progress, due[0].knowledge_point_id)
        if kp is not None:
            task = due[0]
            return NextStep(
                action="review",
                module_id=module_id,
                module_name=module_name,
                knowledge_point_id=kp.id,
                knowledge_point_name=kp.name,
                knowledge_point_type=kp.type.value,
                status=objective_status(progress, kp),
                gate=gate_kind(kp),
                mastery=display_mastery(progress, kp),
                threshold=gate_threshold(kp.type),
                reason=(task.reason or "This objective is due for spaced-repetition review."),
                forgetting_risk=task.forgetting_risk,
            )

    def _step_for_kp(module, kp: KnowledgePoint) -> NextStep:
        status = objective_status(progress, kp)
        gate = gate_kind(kp)
        if status == "new":
            explicit_strategy = (
                progress.learner_profile.teaching_strategy
                if progress.learner_profile is not None
                else ""
            )
            if explicit_strategy == "teach_first":
                action = "teach"
            elif explicit_strategy == "probe_first":
                action = "probe"
            elif (
                progress.placement_completed
                and (not progress.placement_test_outs or _advisory_score(progress, kp) <= 0.50)
                and not any(
                    a.knowledge_point_id == kp.id
                    and not a.voided
                    and a.independent
                    and not str(a.question_id or "").startswith("plc_")
                    for a in progress.quiz_attempts
                )
                and not any(
                    e.knowledge_point_id == kp.id
                    and e.source != "fire_implicit"
                    and not e.hints_used
                    for e in progress.learning_evidence
                )
            ):
                action = "teach"
            else:
                action = "probe"
        elif gate == "qualitative":
            action = "assess"
        else:
            action = "practice"
        return NextStep(
            action=action,
            module_id=module.id,
            module_name=module.name,
            knowledge_point_id=kp.id,
            knowledge_point_name=kp.name,
            knowledge_point_type=kp.type.value,
            status=status,
            gate=gate,
            mastery=display_mastery(progress, kp),
            threshold=gate_threshold(kp.type),
            reason=(
                (
                    "Untouched objective — teach before assessing, as the learner requested."
                    if action == "teach"
                    else "Untouched objective — probe first to let the learner test out."
                )
                if status == "new"
                else "Objective is below its mastery gate; keep working it until it clears."
            ),
        )

    def _is_m0_module(mod: LearningModule) -> bool:
        return mod.id == "M0" or mod.id.endswith(".m0") or mod.order == 0

    m0_kp_ids: set[str] = set()
    for m in progress.modules:
        if _is_m0_module(m):
            for kp in m.knowledge_points:
                m0_kp_ids.add(kp.id)
                if kp.atlas_kc_id:
                    m0_kp_ids.add(kp.atlas_kc_id)

    mastered_ids = {
        kp.id
        for m in progress.modules
        for kp in m.knowledge_points
        if not is_kp_folded(progress, kp.id, kp_tier=getattr(kp, "tier", None))
        and is_mastered(progress, kp)
    }
    ordered_modules = sorted(progress.modules, key=lambda m: (1 if _is_m0_module(m) else 0, m.order))
    deferred_fallback: NextStep | None = None
    for module in ordered_modules:
        is_m0 = _is_m0_module(module)
        unmastered = [
            kp
            for kp in module.knowledge_points
            if not is_kp_folded(progress, kp.id, kp_tier=getattr(kp, "tier", None))
            and not is_mastered(progress, kp)
        ]
        if not unmastered:
            continue
        non_deferred = [kp for kp in unmastered if kp.id not in deferred_ids]
        if not non_deferred:
            if deferred_fallback is None:
                kp = min(unmastered, key=lambda item: _advisory_score(progress, item))
                deferred_fallback = _step_for_kp(module, kp)
            continue
        ready = [
            kp
            for kp in non_deferred
            if all(
                pid in mastered_ids
                or is_kp_folded(progress, pid)
                or (not is_m0 and pid in m0_kp_ids)
                for pid in kp.prerequisite_ids
            )
        ]
        candidates = ready or non_deferred
        chosen = min(candidates, key=lambda item: _advisory_score(progress, item))
        return _step_for_kp(module, chosen)

    if deferred_fallback is not None:
        return deferred_fallback

    return NextStep(action="complete", reason="All objectives are mastered and no reviews are due.")


def map_summary(progress: LearningProgress, *, now: float | None = None) -> dict:
    """A compact, render-ready snapshot of the whole path for the tutor's
    ``mastery_status`` tool and the dashboard."""
    counts = {"mastered": 0, "learning": 0, "new": 0, "total": 0}
    modules_out: list[dict] = []
    for module in sorted(progress.modules, key=lambda m: m.order):
        kps_out: list[dict] = []
        mastered = 0
        active_total = 0
        for kp in module.knowledge_points:
            if is_kp_folded(
                progress,
                kp.id,
                kp_tier=getattr(kp, "tier", None),
                include_kaoyan_track=False,
            ):
                continue
            pruned_by_kaoyan = is_kp_kaoyan_pruned(progress, kp.id)
            status = objective_status(progress, kp)
            if not pruned_by_kaoyan:
                counts[status] += 1
                counts["total"] += 1
                active_total += 1
                if status == "mastered":
                    mastered += 1
            kp_entry: dict[str, Any] = {
                "id": kp.id,
                "name": kp.name,
                "type": kp.type.value,
                "tier": getattr(kp, "tier", "A"),
                "prerequisite_ids": list(kp.prerequisite_ids),
                "topic_source_ids": list(kp.topic_source_ids),
                "status": status,
                "mastery": round(display_mastery(progress, kp), 3),
                "mastery_source": mastery_source(progress, kp),
                "override_note": (
                    progress.learner_mastery_overrides[kp.id].note
                    if kp.id in progress.learner_mastery_overrides
                    else ""
                ),
                "deferred": kp.id in progress.deferred_objectives,
                "decay_warning": int(progress.review_decay_warnings.get(kp.id, 0) or 0) > 0,
                "review_lapse_streak": int(progress.review_decay_warnings.get(kp.id, 0) or 0),
            }
            if pruned_by_kaoyan:
                kp_entry["kaoyan_pruned"] = True
            kps_out.append(kp_entry)
        modules_out.append(
            {
                "id": module.id,
                "name": module.name,
                # What the module is for. Empty on outlines built before the
                # field existed; every reader falls back to the name.
                "objective": module.objective,
                "order": module.order,
                "mastered": mastered,
                "total": active_total,
                "knowledge_points": kps_out,
                "stop_line": module.stop_line.model_dump(mode="json")
                if module.stop_line is not None
                else None,
                "source_slices": [item.model_dump(mode="json") for item in module.source_slices],
            }
        )
    return {
        "name": path_display_name(progress),
        "path_kind": progress.path_kind,
        "sprint_deliverable": progress.sprint_deliverable,
        "counts": counts,
        "due_reviews": len(due_reviews(progress, now=now)),
        "complete": counts["total"] > 0 and counts["mastered"] == counts["total"],
        "modules": modules_out,
    }


def _review_report(
    progress: LearningProgress,
    kp_id: str,
    state: RepetitionState | None,
    due_at: float | None,
    *,
    now: float,
) -> dict | None:
    if state is None:
        return None
    task = next((item for item in progress.review_queue if item.knowledge_point_id == kp_id), None)
    from deeptutor.learning.review_strategy import scheduler_for_progress

    scheduler = scheduler_for_progress(progress)
    recall = scheduler.retrievability(state, now=now)
    risk = (
        task.forgetting_risk
        if task is not None
        else scheduler.forgetting_risk(state, progress, kp_id, now=now)
    )
    reason = (
        task.reason
        if task is not None
        else scheduler.review_reason(state, progress, kp_id, now=now)
    )
    return {
        "due_at": due_at,
        "interval_index": state.interval_index,
        "consecutive_correct": state.consecutive_correct,
        "consecutive_wrong": state.consecutive_wrong,
        "stability": round(state.stability, 3),
        "retrievability": round(recall, 3),
        "desired_retention": state.desired_retention,
        "lapse_count": state.lapse_count,
        "forgetting_risk": round(risk, 3),
        "reason": reason,
        "recent_failure": bool(
            state.consecutive_wrong
            or any(
                record.knowledge_point_id == kp_id and record.status in ("active", "retrying")
                for record in progress.error_records
            )
        ),
    }


def objective_report(
    progress: LearningProgress, kp_id: str, *, now: float | None = None
) -> dict | None:
    """Everything the engine knows about one objective, for review.

    ``map_summary`` stays deliberately thin because the tutor reads it on every
    turn; this is the opposite trade — the whole evidence trail behind a single
    objective, read only when someone opens it. ``None`` when *kp_id* is not on
    the path.
    """
    kp, module_id, module_name = find_knowledge_point(progress, kp_id)
    if kp is None:
        return None

    attempts = [
        {
            "question_id": attempt.question_id,
            "is_correct": attempt.is_correct,
            "independent": attempt.independent,
            "answer": str(attempt.user_answer or ""),
            "error_type": attempt.error_type.value if attempt.error_type else "",
            "at": attempt.timestamp,
        }
        for attempt in progress.quiz_attempts
        if attempt.knowledge_point_id == kp_id
    ]
    state = progress.repetition_states.get(kp_id)
    due_at = next(
        (task.due_at for task in progress.review_queue if task.knowledge_point_id == kp_id),
        None,
    )
    moment = time.time() if now is None else now
    return {
        "id": kp.id,
        "name": kp.name,
        "type": kp.type.value,
        "module_id": module_id,
        "module_name": module_name,
        "status": objective_status(progress, kp),
        "gate": gate_kind(kp),
        "mastered": is_mastered(progress, kp),
        "assessed_mastered": is_assessed_mastered(progress, kp),
        "mastery_source": mastery_source(progress, kp),
        "override_note": (
            progress.learner_mastery_overrides[kp_id].note
            if kp_id in progress.learner_mastery_overrides
            else ""
        ),
        "mastery": round(display_mastery(progress, kp), 3),
        "threshold": round(gate_threshold(kp.type), 3),
        "decay_warning": int(progress.review_decay_warnings.get(kp_id, 0) or 0) > 0,
        "review_lapse_streak": int(progress.review_decay_warnings.get(kp_id, 0) or 0),
        "attempts": attempts,
        "correct_count": sum(1 for attempt in attempts if attempt["is_correct"]),
        # The learner's own words, kept as the evidence behind a qualitative pass.
        "explanation": progress.feynman_explanations.get(kp_id, ""),
        "explained": progress.explained_objectives.get(kp_id),
        "required_visual_tasks": kp.required_visual_tasks,
        "demonstrated_visual_tasks": visual_achievements(progress, kp_id),
        "review": _review_report(progress, kp_id, state, due_at, now=moment),
        "errors": [
            {
                "id": record.id,
                "error_type": record.error_type.value,
                "status": record.status,
                "self_attribution": record.self_attribution,
                "retries": len(record.retry_history),
                "created_at": record.created_at,
            }
            for record in progress.error_records
            if record.knowledge_point_id == kp_id
        ],
    }


__all__ = [
    "QUANTITATIVE_GATE",
    "QUALITATIVE_TYPES",
    "NextStep",
    "gate_kind",
    "gate_threshold",
    "is_assessed_mastered",
    "is_mastered",
    "is_valid_placement_test_out",
    "mastery_source",
    "display_mastery",
    "objective_status",
    "objective_report",
    "due_reviews",
    "find_knowledge_point",
    "active_kaoyan_track",
    "is_kp_kaoyan_pruned",
    "is_kp_folded",
    "rebuild_unfolded_review_queue",
    "resolve_active_objective",
    "next_objective",
    "map_summary",
    "path_display_name",
]
