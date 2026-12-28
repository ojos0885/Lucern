from __future__ import annotations

import inspect
import logging
import math
import time
from typing import TYPE_CHECKING, Any, Literal
import uuid

from deeptutor.learning.grading import classify_error, grade_answer
from deeptutor.learning.mastery import (
    VerificationAttempt,
    _check_detour_eligibility,
    compute_mastery,
    evaluate_dual_verification,
    project_learner_mastery_from_evidence,
)
from deeptutor.learning.models import (
    DeferredObjective,
    DetourFrame,
    ErrorRecord,
    InteractionStatus,
    KnowledgePoint,
    KnowledgeType,
    LearnerMasteryOverride,
    LearnerProfile,
    LearningEvidence,
    LearningModule,
    LearningProgress,
    LearningStage,
    MasteryInteraction,
    PathKind,
    PendingOption,
    PendingQuestion,
    QuizAttempt,
    RetryAttempt,
    StopLineSpec,
    TopicMetadata,
    TopicSource,
    normalize_template_quality,
)
from deeptutor.learning.objective_relations import (
    ObjectiveRelationError,
    RelationRefs,
    resolve_relation_refs,
    validate_objective_relations,
)
from deeptutor.learning.storage import LearningStore

if TYPE_CHECKING:
    from deeptutor.learning.scheduler import SpacedRepetitionScheduler


# Long enough for a course title, short enough that a list row stays a row.
# Matches the cap module and objective names already use.
_MAX_PATH_NAME_LEN = 200
#: One intake answer. Free text, but a paragraph is an answer and a chapter is
#: a paste — and the whole profile is injected into every turn's status.
_MAX_PROFILE_FIELD_LEN = 600
#: The intake fields a caller may set. Named here so the tool schema, the REST
#: layer and this merge cannot drift apart.
_LEARNER_PROFILE_FIELDS: tuple[str, ...] = (
    "prior_knowledge",
    "target_level",
    "time_budget",
    "preferences",
    "teaching_strategy",
    "notes",
)


def _source_page_key(source: dict) -> tuple | None:
    """Conservative physical-page identity, shared by native visual/lesson refs."""
    ref = source.get("source_ref") or source.get("ref") or source
    if not isinstance(ref, dict):
        return None
    kb = ref.get("kb_ref") or ref.get("kb_name")
    document = ref.get("document_key") or ref.get("source_path")
    digest = ref.get("source_digest") or ref.get("source_hash")
    page = ref.get("page_index")
    if page is None and type(ref.get("page")) is int:
        page = ref["page"] - 1
    if not kb or not document or not digest or type(page) is not int or page < 0:
        return None
    # Crops do not establish that a nearby printed answer was absent.
    return kb, document, digest, page


def _question_source_pages(question: PendingQuestion) -> set[tuple]:
    sources = question.source_evidence.get("sources", [])
    citations = question.source_evidence.get("assessment_contract", {}).get("citations", [])
    if citations:
        indices = {row.get("index") for row in citations}
        sources = [row for index, row in enumerate(sources) if index in indices]
    return {
        key
        for source in [*sources, *question.visual_context.get("sources", [])]
        if (key := _source_page_key(source)) is not None
    }


def _apply_source_assistance(progress: LearningProgress, question: PendingQuestion) -> None:
    """Attach exposure to this attempt, never to lifelong knowledge of a page.

    Same-turn pre-card display may disclose the question/key. A later receipt
    can assist an already pending question only in its registration session.
    Legacy exposures without native identity are not inferred from history.
    """
    context = question.assistance_context
    session_id, turn_id = context.get("session_id"), context.get("turn_id")
    if not session_id or not turn_id:
        return
    # Receipts are appended in the same transaction stream as registrations.
    # Two turns can share a clock tick. Only legacy cards need the time heuristic.
    boundary = context.get("source_count_at_registration")
    first_later = int(boundary) if boundary is not None else None
    exposed = {
        key
        for index, source in enumerate(progress.source_exposures)
        if (key := _source_page_key(source)) is not None
        and source.get("session_id") == session_id
        and (
            source.get("turn_id") == turn_id
            or (
                index >= first_later
                if first_later is not None
                else source.get("created_at", 0) >= question.created_at
            )
        )
    }
    pages = _question_source_pages(question)
    # Without a source identity, independence after public source display is
    # unknown. Preserve practice without inventing independent credit.
    if exposed and (not pages or exposed.intersection(pages)):
        question.assistance_used = True


def _question_independent(question: PendingQuestion) -> bool:
    vc = question.visual_context if isinstance(question.visual_context, dict) else {}
    if question.assistance_used or vc.get("hints_used"):
        return False
    if vc.get("independent") is False:
        return False
    if any(
        bool(vc.get(flag))
        for flag in (
            "assisted",
            "scaffold_assisted",
            "sub_scaffold_answered",
            "answer_revealed",
            "worked_example_referenced",
            "self_report",
        )
    ):
        return False
    if str(vc.get("zpd_attempt_kind") or "").strip().lower() == "assisted_pass":
        return False
    return True


def _objective_fingerprint(kp: KnowledgePoint) -> tuple[str, str]:
    return (str(kp.name or "").strip().casefold(), kp.type.value)


def _unique_fingerprint_map(
    points: list[KnowledgePoint],
) -> dict[tuple[str, str], KnowledgePoint]:
    counts: dict[tuple[str, str], int] = {}
    for kp in points:
        fingerprint = _objective_fingerprint(kp)
        counts[fingerprint] = counts.get(fingerprint, 0) + 1
    return {
        _objective_fingerprint(kp): kp for kp in points if counts[_objective_fingerprint(kp)] == 1
    }


def _reserved_objective_ids(progress: LearningProgress) -> set[str]:
    ids = {kp.id for module in progress.modules for kp in module.knowledge_points}
    ids.update(progress.mastery_levels)
    ids.update(progress.knowledge_types)
    ids.update(progress.qualitative_mastery)
    ids.update(progress.repetition_states)
    ids.update(progress.learner_mastery_overrides)
    ids.update(progress.feynman_retries)
    ids.update(progress.feynman_explanations)
    ids.update(progress.deferred_objectives)
    ids.update(progress.explained_objectives)
    ids.update(attempt.knowledge_point_id for attempt in progress.quiz_attempts)
    ids.update(record.knowledge_point_id for record in progress.error_records)
    ids.update(task.knowledge_point_id for task in progress.review_queue)
    ids.update(event.knowledge_point_id for event in progress.learning_evidence)
    ids.discard("")
    return ids


def _new_objective_id(module_id: str, reserved: set[str]) -> str:
    prefix = f"{module_id}_kp"
    while True:
        candidate = f"{prefix}_{uuid.uuid4().hex[:12]}"
        if candidate not in reserved:
            reserved.add(candidate)
            return candidate


_QUIZ_EVIDENCE_TYPES = ("quiz", "review")
_QUIZ_EVIDENCE_WINDOW = 2.0
MAX_DETOUR_DEPTH = 2
DETOUR_COOLDOWN_SECONDS = 86400.0

# Math Academy FIRe circuit-breaker thresholds (equivalent to `speed < 1` drop rule)
FIRE_HIGH_DIFFICULTY_NORM_THRESHOLD = (
    0.65  # D10 >= 6.85 -> drop implicit credit, force explicit review
)
FIRE_HIGH_FORGETTING_RISK_THRESHOLD = 0.55  # high forgetting risk -> drop implicit credit
FIRE_MIN_RETRIEVABILITY_FOR_CREDIT = 0.60  # deeply decayed prerequisite -> require explicit review
FIRE_CHRONIC_LAPSE_THRESHOLD = 3


def should_block_fire_implicit_credit(
    state: Any,
    progress: LearningProgress,
    kp_id: str,
    scheduler: SpacedRepetitionScheduler,
    *,
    now: float,
) -> tuple[bool, str, float]:
    """Math Academy ``speed < 1`` FIRe circuit breaker for high-difficulty / high-risk prerequisites.

    Returns ``(blocked, reason, learning_speed_proxy)``. When ``blocked`` is True, downward
    implicit FIRe credit MUST be dropped so the learner gets an explicit review.
    """
    raw_d_attr = getattr(state, "difficulty", None)
    raw_d = 0.3 if raw_d_attr is None else float(raw_d_attr)
    if not math.isfinite(raw_d):
        return True, "high_difficulty_circuit_breaker", 0.0
    d_norm = (min(10.0, raw_d) - 1.0) / 9.0 if raw_d > 1.0 else max(0.0, min(1.0, raw_d))
    # Continuous proxy aligned with Math Academy speed: speed < 1.0 iff d_norm > threshold.
    speed_proxy = round(1.0 + (FIRE_HIGH_DIFFICULTY_NORM_THRESHOLD - d_norm) * 1.5, 4)

    if d_norm >= FIRE_HIGH_DIFFICULTY_NORM_THRESHOLD:
        return True, "high_difficulty_circuit_breaker", min(speed_proxy, 0.9999)

    lapses = int(getattr(state, "lapse_count", 0) or 0)
    if lapses >= FIRE_CHRONIC_LAPSE_THRESHOLD and d_norm >= 0.55:
        return True, "chronic_lapse_circuit_breaker", min(speed_proxy, 0.95)

    try:
        r_now = float(scheduler.retrievability(state, now=now))
    except Exception:  # noqa: BLE001
        r_now = 1.0
    if r_now < FIRE_MIN_RETRIEVABILITY_FOR_CREDIT:
        return True, "high_forgetting_risk_circuit_breaker", speed_proxy

    try:
        risk = float(scheduler.forgetting_risk(state, progress, kp_id, now=now))
    except Exception:  # noqa: BLE001
        risk = max(0.0, 1.0 - r_now)
    if risk >= FIRE_HIGH_FORGETTING_RISK_THRESHOLD:
        return True, "high_forgetting_risk_circuit_breaker", speed_proxy

    return False, "", speed_proxy


def _objective_fingerprint_or_detour(progress: LearningProgress, kp_id: str) -> str:
    from deeptutor.learning.lesson_evidence import objective_fingerprint
    from deeptutor.learning.policy import resolve_active_objective
    from deeptutor.learning.semantic_assessment import fingerprint

    if kp_id.startswith("detour:"):
        vkp, _, _ = resolve_active_objective(progress, kp_id)
        return fingerprint(vkp.model_dump() if vkp is not None else kp_id)
    return objective_fingerprint(progress, kp_id)


def _revoke_fire_evidence_for_question(progress: LearningProgress, question_id: str) -> list[str]:
    """Remove any ``fire_implicit`` evidence (credit or penalty) emitted by *question_id*."""
    qid = str(question_id or "").strip()
    if not qid:
        return []
    affected: list[str] = []
    penalty_warn_revoked: set[str] = set()
    kept: list[LearningEvidence] = []
    for event in progress.learning_evidence:
        if event.source == "fire_implicit" and event.fire_source_question_id == qid:
            if event.knowledge_point_id and event.knowledge_point_id not in affected:
                affected.append(event.knowledge_point_id)
            if event.knowledge_point_id and bool(
                (event.visual_context or {}).get("raised_decay_warning")
            ):
                penalty_warn_revoked.add(event.knowledge_point_id)
            continue
        kept.append(event)
    progress.learning_evidence = kept
    for kp_id in penalty_warn_revoked:
        if int(progress.review_decay_warnings.get(kp_id, 0) or 0) == 1:
            last_explicit_pass_ts = max(
                (
                    float(ev.timestamp)
                    for ev in kept
                    if ev.knowledge_point_id == kp_id
                    and ev.source != "fire_implicit"
                    and ev.result == "correct"
                ),
                default=float("-inf"),
            )
            still_warned = any(
                ev.knowledge_point_id == kp_id
                and ev.source == "fire_implicit"
                and float(ev.timestamp) > last_explicit_pass_ts
                and (
                    bool((ev.visual_context or {}).get("raised_decay_warning"))
                    or ev.result == "incorrect"
                    or float(getattr(ev, "fire_gamma", 0.0) or 0.0) < 0.0
                )
                for ev in kept
            )
            if not still_warned:
                progress.review_decay_warnings.pop(kp_id, None)
    return affected


def _call_grade_answer(
    user_answer: str,
    expected_answer: str,
    question_type: str = "short",
    *,
    subject_id: str = "",
) -> bool:
    try:
        params = inspect.signature(grade_answer).parameters
    except (TypeError, ValueError):
        params = {}
    if subject_id and "subject_id" in params:
        return grade_answer(user_answer, expected_answer, question_type, subject_id=subject_id)
    return grade_answer(user_answer, expected_answer, question_type)


def _resolve_subject_id_for_progress(progress: LearningProgress, kp_id: str = "") -> str:
    subj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    if subj:
        return subj
    if kp_id:
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                if kp.id == kp_id or kp.atlas_kc_id == kp_id:
                    kp_subj = str(getattr(kp, "subject_id", "") or "").strip()
                    if kp_subj:
                        return kp_subj
        if "." in kp_id:
            return kp_id.split(".", 1)[0].strip()
    return ""


def push_detour_frame(
    progress: LearningProgress,
    *,
    parent_kp_id: str,
    target_atlas_kc_id: str,
    target_name_zh: str = "",
    trigger_misconception_code: str = "",
    now: float | None = None,
    enforce_backward_only: bool = True,
) -> DetourFrame | None:
    """Push a prerequisite detour frame while enforcing depth<=2, dedup, acyclicity, folded-tier & backward-only & 24h cooldown."""
    target_id = str(target_atlas_kc_id or "").strip()
    parent_id = str(parent_kp_id or "").strip()
    if not target_id or not parent_id:
        return None
    if len(progress.detour_stack) >= MAX_DETOUR_DEPTH:
        return None
    if target_id == parent_id or parent_id.endswith(f":{target_id}"):
        return None
    if any(
        frame.target_atlas_kc_id == target_id
        or frame.parent_kp_id == target_id
        or frame.parent_kp_id.endswith(f":{target_id}")
        for frame in progress.detour_stack
    ):
        return None
    if target_id in progress.completed_detour_kc_ids:
        return None
    eligible, _reason = _check_detour_eligibility(
        progress,
        target_id,
        parent_kp_id=parent_id,
        enforce_backward_only=enforce_backward_only,
    )
    if not eligible:
        return None
    moment = time.time() if now is None else float(now)
    deferred_until = float(progress.detour_deferred_atlas_ids.get(target_id, 0.0) or 0.0)
    if deferred_until > moment:
        return None

    resolved_name = str(target_name_zh or "").strip()
    if not resolved_name:
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            resolved_name = get_atlas_registry().get_kc(target_id).name_zh
        except Exception:  # noqa: BLE001
            resolved_name = target_id

    frame = DetourFrame(
        detour_id=f"dt_{uuid.uuid4().hex[:10]}",
        target_atlas_kc_id=target_id,
        target_name_zh=resolved_name,
        parent_kp_id=parent_id,
        trigger_misconception_code=str(trigger_misconception_code or "").strip(),
        depth=len(progress.detour_stack) + 1,
        stage="hook",
        created_at=moment,
    )
    progress.detour_stack.append(frame)
    return frame


def pop_detour_frame(
    progress: LearningProgress,
    *,
    scope: Literal["top", "all"] = "top",
    defer_cooldown: bool = True,
    completed: bool = False,
    now: float | None = None,
) -> list[DetourFrame]:
    """Pop top or all detour frames, clearing parent miss streaks & applying cooldown or completion."""
    if not progress.detour_stack:
        return []
    moment = time.time() if now is None else float(now)
    if scope == "all":
        popped = list(reversed(progress.detour_stack))
        progress.detour_stack.clear()
    else:
        popped = [progress.detour_stack.pop()]

    for frame in popped:
        progress.consecutive_miss_streaks[frame.parent_kp_id] = 0
        virtual_id = f"detour:{frame.detour_id}:{frame.target_atlas_kc_id}"
        progress.consecutive_miss_streaks.pop(virtual_id, None)
        if (
            progress.pending_question is not None
            and progress.pending_question.knowledge_point_id == virtual_id
        ):
            progress.pending_question = None
        if completed and frame.target_atlas_kc_id not in progress.completed_detour_kc_ids:
            progress.completed_detour_kc_ids.append(frame.target_atlas_kc_id)
        if defer_cooldown:
            progress.detour_deferred_atlas_ids[frame.target_atlas_kc_id] = (
                moment + DETOUR_COOLDOWN_SECONDS
            )
    return popped


def _quiz_evidence_matches_attempt(event: LearningEvidence, attempt: QuizAttempt) -> bool:
    if (
        event.knowledge_point_id != attempt.knowledge_point_id
        or event.assessment_type not in _QUIZ_EVIDENCE_TYPES
    ):
        return False
    if event.question_id:
        return event.question_id == attempt.question_id
    # Legacy evidence predates question linkage. Keep its narrow timestamp
    # match so old paths remain repairable without risking newer linked rows.
    return abs(event.timestamp - attempt.timestamp) <= _QUIZ_EVIDENCE_WINDOW


def _drop_quiz_evidence_for_attempts(
    progress: LearningProgress, attempts: list[QuizAttempt]
) -> None:
    if not attempts:
        return
    unmatched = list(attempts)
    kept: list[LearningEvidence] = []
    for event in progress.learning_evidence:
        match_index = next(
            (
                index
                for index, attempt in enumerate(unmatched)
                if _quiz_evidence_matches_attempt(event, attempt)
            ),
            None,
        )
        if match_index is not None:
            unmatched.pop(match_index)
            continue
        kept.append(event)
    leftover_by_kp: dict[str, int] = {}
    for attempt in unmatched:
        leftover_by_kp[attempt.knowledge_point_id] = (
            leftover_by_kp.get(attempt.knowledge_point_id, 0) + 1
        )
    if leftover_by_kp:
        rebuilt: list[LearningEvidence] = []
        for event in reversed(kept):
            leftover = leftover_by_kp.get(event.knowledge_point_id, 0)
            if leftover and not event.question_id and event.assessment_type in _QUIZ_EVIDENCE_TYPES:
                leftover_by_kp[event.knowledge_point_id] = leftover - 1
                continue
            rebuilt.append(event)
        kept = list(reversed(rebuilt))
    progress.learning_evidence = kept


def _update_quiz_evidence_for_attempts(
    progress: LearningProgress, attempts: list[QuizAttempt]
) -> None:
    if not attempts:
        return
    unmatched = list(attempts)
    for event in progress.learning_evidence:
        match_index = next(
            (
                index
                for index, attempt in enumerate(unmatched)
                if _quiz_evidence_matches_attempt(event, attempt)
            ),
            None,
        )
        if match_index is None:
            continue
        attempt = unmatched.pop(match_index)
        event.result = attempt.result or ("correct" if attempt.is_correct else "incorrect")
        event.quality = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0}[event.result]
        if event.hints_used and attempt.is_correct:
            event.quality = min(event.quality, 0.6)


def assign_objective_identities(
    progress: LearningProgress,
    modules: list[LearningModule],
    *,
    identity_mode: str,
) -> dict[str, list[str] | str]:
    """Rewrite *modules* in place so IDs never inherit unrelated evidence.

    ``semantic`` (full replace) preserves an ID only when ``(name, type)`` is
    unique in both maps. ``explicit`` (targeted revise / topic edits) keeps
    caller-supplied IDs unless the same ID now names different content.
    """
    mode = "semantic" if identity_mode == "semantic" else "explicit"
    old_points = [kp for module in progress.modules for kp in module.knowledge_points]
    old_by_id = {kp.id: kp for kp in old_points}
    old_ids = set(old_by_id)
    reserved = _reserved_objective_ids(progress)
    preserved: list[str] = []
    minted: list[str] = []
    used_old_ids: set[str] = set()

    if mode == "semantic" and old_points:
        old_unique = _unique_fingerprint_map(old_points)
        new_unique = _unique_fingerprint_map(
            [kp for module in modules for kp in module.knowledge_points]
        )
        for module in modules:
            for kp in module.knowledge_points:
                fingerprint = _objective_fingerprint(kp)
                matched = None
                if fingerprint in new_unique and fingerprint in old_unique:
                    candidate = old_unique[fingerprint]
                    if candidate.id not in used_old_ids:
                        matched = candidate
                if matched is not None:
                    kp.id = matched.id
                    used_old_ids.add(matched.id)
                    preserved.append(kp.id)
                elif kp.id not in reserved:
                    reserved.add(kp.id)
                    minted.append(kp.id)
                else:
                    kp.id = _new_objective_id(module.id, reserved)
                    minted.append(kp.id)
                kp.module_id = module.id
    else:
        for module in modules:
            for kp in module.knowledge_points:
                old = old_by_id.get(kp.id)
                if old is not None and _objective_fingerprint(old) == _objective_fingerprint(kp):
                    preserved.append(kp.id)
                    reserved.add(kp.id)
                elif kp.id in reserved:
                    kp.id = _new_objective_id(module.id, reserved)
                    minted.append(kp.id)
                else:
                    reserved.add(kp.id)
                    minted.append(kp.id)
                kp.module_id = module.id

    new_ids = {kp.id for module in modules for kp in module.knowledge_points}
    return {
        "mode": mode,
        "preserved": preserved,
        "minted": minted,
        "dropped": sorted(old_ids - new_ids),
    }


class MasteryInteractionError(RuntimeError):
    """Base error for invalid durable question lifecycle transitions."""


class NoPendingInteractionError(MasteryInteractionError):
    """Raised when grading or resuming without an outstanding question."""


class StaleInteractionError(MasteryInteractionError):
    """Raised when a caller submits an answer for a superseded question."""

    def __init__(self, submitted_id: str, current_id: str) -> None:
        self.submitted_id = submitted_id
        self.current_id = current_id
        super().__init__(
            f"Question {submitted_id!r} is no longer pending; answer {current_id!r} instead"
        )


class LearningService:
    def __init__(self, store: LearningStore | None = None) -> None:
        self._store = store or LearningStore()

    @property
    def store(self) -> LearningStore:
        """Expose the persistence boundary for read-only interaction queries."""
        return self._store

    def get_or_create(self, book_id: str) -> LearningProgress:
        # The store serializes creation under BEGIN IMMEDIATE, so two callers
        # cannot both manufacture revision 1 and race to overwrite one another.
        with self._store.transaction(book_id, create=True) as tx:
            return tx.progress

    def init_modules(self, progress: LearningProgress, modules: list[LearningModule]) -> None:
        """Initialize the runnable module set (replace semantics)."""
        self.replace_modules(progress, modules)

    @staticmethod
    def _resolve_final_relations(
        applied: list[LearningModule],
        submitted: list[LearningModule],
        relation_refs: dict[str, RelationRefs],
        source_aliases: dict[str, str],
        sources: list[TopicSource],
        *,
        existing_modules: list[LearningModule] | None = None,
    ) -> None:
        """Resolve request references after durable objective IDs have been assigned."""
        aliases = {
            point.id: point.id
            for module in existing_modules or []
            for point in module.knowledge_points
        }
        final_refs: dict[str, RelationRefs] = {}
        for submitted_module, final_module in zip(submitted, applied, strict=True):
            for submitted_point, final_point in zip(
                submitted_module.knowledge_points, final_module.knowledge_points, strict=True
            ):
                # An append request may reuse a provisional ID that already belongs
                # to an existing objective. Its client_ref disambiguates the new one.
                if submitted_point.id not in aliases:
                    aliases[submitted_point.id] = final_point.id
                aliases[final_point.id] = final_point.id
                specs = relation_refs.get(submitted_point.id)
                if specs is not None:
                    final_refs[final_point.id] = specs

        for final_id, specs in final_refs.items():
            alias = specs.client_ref.strip()
            if not alias:
                continue
            if alias in aliases and aliases[alias] != final_id:
                raise ObjectiveRelationError(f"Objective reference {alias!r} is ambiguous")
            aliases[alias] = final_id

        resolve_relation_refs(
            applied,
            final_refs,
            prerequisite_aliases=aliases,
            source_aliases=source_aliases,
            sources=sources,
        )

    def replace_modules(self, progress: LearningProgress, modules: list[LearningModule]) -> None:
        """Replace all modules and clean stale KP state."""
        new_kp_ids = {kp.id for m in modules for kp in m.knowledge_points}

        # Clean stale KP state
        for key in list(progress.mastery_levels.keys()):
            if key not in new_kp_ids:
                del progress.mastery_levels[key]
        for key in list(progress.knowledge_types.keys()):
            if key not in new_kp_ids:
                del progress.knowledge_types[key]
        for key in list(progress.qualitative_mastery.keys()):
            if key not in new_kp_ids:
                del progress.qualitative_mastery[key]
        for key in list(progress.repetition_states.keys()):
            if key not in new_kp_ids:
                del progress.repetition_states[key]
        for key in list(progress.learner_mastery_overrides.keys()):
            if key not in new_kp_ids:
                del progress.learner_mastery_overrides[key]
        for key in list(progress.deferred_objectives.keys()):
            if key not in new_kp_ids:
                del progress.deferred_objectives[key]
        for key in list(progress.explained_objectives):
            if key not in new_kp_ids:
                del progress.explained_objectives[key]
        progress.error_records = [
            r for r in progress.error_records if r.knowledge_point_id in new_kp_ids
        ]
        progress.quiz_attempts = [
            attempt
            for attempt in progress.quiz_attempts
            if attempt.knowledge_point_id in new_kp_ids
        ]
        progress.learning_evidence = [
            event for event in progress.learning_evidence if event.knowledge_point_id in new_kp_ids
        ]
        progress.feynman_retries = {
            k: v for k, v in progress.feynman_retries.items() if k in new_kp_ids
        }
        progress.feynman_explanations = {
            k: v for k, v in progress.feynman_explanations.items() if k in new_kp_ids
        }
        progress.review_queue = [
            t for t in progress.review_queue if t.knowledge_point_id in new_kp_ids
        ]
        # Clear global stage failure records — different modules should not share failure counts
        progress.stage_failure_counts = {}
        progress.stage_failure_notes = {}

        # Set new modules
        progress.modules = list(modules)
        for mod in modules:
            for kp in mod.knowledge_points:
                progress.knowledge_types[kp.id] = kp.type

    def advance_stage(self, progress: LearningProgress, next_stage: LearningStage) -> None:
        progress.current_stage = next_stage
        progress.updated_at = time.time()

    def switch_module(self, progress: LearningProgress, module_id: str) -> bool:
        """Point the session at ``module_id`` and reset it to that module's
        first teaching stage (EXPLAIN). Mutates ``progress`` in place and returns
        whether the module exists. The caller is responsible for persisting
        (``save``) — typically *after* cancelling any in-flight turn so the
        turn's teardown cannot overwrite the switch with stale progress.
        """
        found = any(m.id == module_id for m in progress.modules)
        if found:
            progress.current_module_id = module_id
            progress.current_kp_index = 0
            progress.current_stage = LearningStage.EXPLAIN
            progress.updated_at = time.time()
        return found

    def record_quiz_attempt(self, progress: LearningProgress, attempt: QuizAttempt) -> None:
        if not attempt.is_correct and attempt.error_type is not None:
            # Find existing error record for this question + knowledge point.
            existing = None
            for rec in progress.error_records:
                if (
                    rec.question_id == attempt.question_id
                    and rec.knowledge_point_id == attempt.knowledge_point_id
                ):
                    existing = rec
                    break

            if existing is not None:
                existing.retry_history.append(
                    RetryAttempt(
                        timestamp=time.time(),
                        is_correct=False,
                        attempt_number=len(existing.retry_history) + 1,
                    )
                )
                existing.status = "retrying"
            else:
                record = ErrorRecord(
                    id=uuid.uuid4().hex,
                    question_id=attempt.question_id,
                    knowledge_point_id=attempt.knowledge_point_id,
                    module_id=attempt.module_id,
                    error_type=attempt.error_type,
                    self_attribution=attempt.self_attribution,
                    status="active",
                )
                progress.error_records.append(record)

        elif attempt.is_correct:
            # Graduate any active error record for this question + knowledge point.
            for rec in progress.error_records:
                if (
                    rec.question_id == attempt.question_id
                    and rec.knowledge_point_id == attempt.knowledge_point_id
                    and rec.status in ("active", "retrying")
                ):
                    rec.retry_history.append(
                        RetryAttempt(
                            timestamp=time.time(),
                            is_correct=True,
                            attempt_number=len(rec.retry_history) + 1,
                        )
                    )
                    rec.status = "graduated"
                    break

        progress.quiz_attempts.append(attempt)
        progress.updated_at = time.time()

    @staticmethod
    def _has_dedicated_placement_test_out(progress: LearningProgress, kp_id: str) -> bool:
        tout = progress.placement_test_outs.get(kp_id)
        if tout is None:
            for mod in progress.modules:
                for kp in mod.knowledge_points:
                    if kp.id == kp_id and kp.atlas_kc_id:
                        tout = progress.placement_test_outs.get(kp.atlas_kc_id)
                        break
                if tout is not None:
                    break
        return (
            tout is not None
            and normalize_template_quality(getattr(tout, "template_quality", "dedicated"))
            == "dedicated_verified"
        )

    def calculate_mastery(self, progress: LearningProgress, kp_id: str) -> float:
        """Mastery 0..1 for *kp_id* from its attempt history (policy in mastery.py)."""
        allow_plc = self._has_dedicated_placement_test_out(progress, kp_id)
        correctness = [
            0.5 if a.result == "partial" else a.is_correct
            for a in progress.quiz_attempts
            if a.knowledge_point_id == kp_id
            and not a.voided
            and a.independent
            and (not str(a.question_id or "").startswith("plc_") or allow_plc)
        ]
        return compute_mastery(correctness)

    def update_mastery(self, progress: LearningProgress, kp_id: str, level: float) -> None:
        progress.mastery_levels[kp_id] = level
        progress.updated_at = time.time()

    @staticmethod
    def project_evidence_mastery(
        progress: LearningProgress,
        *,
        prerequisite_penalty_weight: float = 0.25,
    ) -> dict[str, dict[str, Any]]:
        """Project per-KC EduGraph dual-role mastery state from ``progress.learning_evidence``.

        Strictly enforces the explicit abstention invariant: ``abstained`` events
        never deduct prerequisite mastery; only ``grounded`` root-cause attribution
        applies a bounded remediation signal to ``learner_issue_kc``.
        """
        return project_learner_mastery_from_evidence(
            progress.learning_evidence,
            prerequisite_penalty_weight=prerequisite_penalty_weight,
        )

    def build_edugraph_learner_state(
        self,
        progress: LearningProgress,
        *,
        prerequisite_penalty_weight: float = 0.25,
    ) -> dict[str, Any]:
        """Build a production EduGraph learner_state dict combining direct mastery
        and grounded dual-role evidence projections (ready for ``plan_remediation_path``).
        """
        projected = self.project_evidence_mastery(
            progress, prerequisite_penalty_weight=prerequisite_penalty_weight
        )
        mastery_by_kc: dict[str, float] = {
            kc_id: round(max(0.0, min(1.0, float(score or 0.0))), 4)
            for kc_id, score in progress.mastery_levels.items()
        }
        grounded_issue_hits: dict[str, int] = {}
        for kc_id, row in projected.items():
            hits = int(row.get("grounded_issue_hits") or 0)
            proj_score = float(row.get("mastery_score") or 0.0)
            if hits > 0:
                grounded_issue_hits[kc_id] = hits
                if kc_id in mastery_by_kc:
                    # Apply bounded downward projection for grounded prerequisite gaps only
                    # when there are recorded evidence outcomes, or damp existing mastery cleanly.
                    if int(row.get("event_count") or 0) > 0:
                        mastery_by_kc[kc_id] = round(min(mastery_by_kc[kc_id], proj_score), 4)
                    else:
                        damped = mastery_by_kc[kc_id] * (
                            (1.0 - prerequisite_penalty_weight) ** hits
                        )
                        mastery_by_kc[kc_id] = round(max(0.0, min(1.0, damped)), 4)
                else:
                    mastery_by_kc[kc_id] = round(proj_score, 4)
            elif kc_id not in mastery_by_kc and int(row.get("event_count") or 0) > 0:
                mastery_by_kc[kc_id] = round(proj_score, 4)

        mastered_kc_ids = sorted(kc for kc, sc in mastery_by_kc.items() if sc >= 0.80)
        weak_kc_ids = sorted(
            kc
            for kc, sc in mastery_by_kc.items()
            if sc < 0.60 or grounded_issue_hits.get(kc, 0) > 0
        )
        return {
            "mastery_by_kc": mastery_by_kc,
            "mastered_kc_ids": mastered_kc_ids,
            "weak_kc_ids": weak_kc_ids,
            "grounded_issue_hits": grounded_issue_hits,
            "evidence_projection": projected,
        }

    def sync_grounded_prerequisite_projection(
        self,
        progress: LearningProgress,
        evidence: LearningEvidence,
        *,
        prerequisite_penalty_weight: float = 0.25,
    ) -> str | None:
        """If *evidence* carries a grounded prerequisite root-cause on a non-correct
        outcome, project the bounded remediation signal onto ``progress.mastery_levels``.

        When ``evidence.learner_issue_status != "grounded"`` (explicit abstention),
        strictly returns ``None`` with ZERO mutation to any prerequisite KC.
        """
        if (
            evidence.learner_issue_status != "grounded"
            or not evidence.learner_issue_kc
            or evidence.result == "correct"
        ):
            return None
        target_kc = (evidence.question_target_kc or evidence.knowledge_point_id or "").strip()
        issue_kc = evidence.learner_issue_kc.strip()
        if not issue_kc or issue_kc == target_kc:
            return None

        projected = self.project_evidence_mastery(
            progress, prerequisite_penalty_weight=prerequisite_penalty_weight
        )
        row = projected.get(issue_kc)
        if not row or int(row.get("grounded_issue_hits") or 0) <= 0:
            return None

        if issue_kc in progress.mastery_levels:
            current = float(progress.mastery_levels.get(issue_kc) or 0.0)
            if int(row.get("event_count") or 0) > 0:
                new_level = round(min(current, float(row["mastery_score"])), 4)
            else:
                # Damp existing prereq mastery strictly once per grounded hit (bounded).
                damped = current * (1.0 - max(0.0, min(1.0, prerequisite_penalty_weight)))
                new_level = round(max(0.0, min(1.0, damped)), 4)
            if new_level < current:
                self.update_mastery(progress, issue_kc, new_level)
        return issue_kc

    def record_open_scene_evidence(
        self,
        progress: LearningProgress,
        *,
        question_target_kc: str,
        result: Literal["correct", "incorrect", "partial"],
        source: Literal["chat", "reading", "practice", "review", "course_study", "btw"] = "chat",
        learner_issue_kc: str | None = None,
        learner_issue_status: Literal["grounded", "abstained"] = "abstained",
        misconception_code: str = "",
        evidence_confidence: float | None = None,
        question_id: str = "",
        session_id: str = "",
        turn_id: str = "",
        evidence_id: str = "",
    ) -> tuple[LearningEvidence, dict[str, dict[str, Any]]]:
        """Record dual-role EduGraph evidence from open scenes (chat/reading/btw/practice)
        and return ``(evidence, projected_mastery)``.

        Strictly enforces explicit abstention: if ``learner_issue_status != "grounded"``
        or ``learner_issue_kc`` is empty, ``learner_issue_kc`` is cleared to ``None``
        and prerequisite KCs incur zero deduction.
        """
        target = str(question_target_kc or "").strip()
        if not target:
            raise ValueError("question_target_kc is required for open-scene evidence")

        raw_status = str(learner_issue_status or "abstained").strip().lower()
        clean_issue = str(learner_issue_kc or "").strip() or None
        grounded = raw_status == "grounded" and clean_issue is not None and result != "correct"
        ev_id = str(evidence_id or "").strip() or f"ev_open_{uuid.uuid4().hex[:12]}"

        # Idempotent dedup by evidence_id
        existing = next(
            (item for item in progress.learning_evidence if item.evidence_id == ev_id),
            None,
        )
        if existing is not None:
            return existing, self.project_evidence_mastery(progress)

        quality = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0}[result]
        evidence = LearningEvidence(
            evidence_id=ev_id,
            question_id=question_id,
            knowledge_point_id=target,
            source=source,
            assessment_type="review" if source == "review" else "quiz",
            result=result,
            quality=quality,
            session_id=session_id,
            turn_id=turn_id,
            question_target_kc=target,
            learner_issue_kc=clean_issue if grounded else None,
            learner_issue_status="grounded" if grounded else "abstained",
            misconception_code=str(misconception_code or "").strip(),
            evidence_confidence=evidence_confidence,
        )
        progress.learning_evidence.append(evidence)
        projected = self.project_evidence_mastery(progress)

        # Update target KC projected score if tracked on this path, and apply grounded prereq signal only
        target_row = projected.get(target)
        if target_row is not None and (
            target in progress.mastery_levels or target in progress.knowledge_types
        ):
            self.update_mastery(progress, target, float(target_row["mastery_score"]))
        self.sync_grounded_prerequisite_projection(progress, evidence)
        progress.updated_at = time.time()
        return evidence, projected

    def grade_and_record(
        self,
        progress: LearningProgress,
        *,
        question_id: str,
        knowledge_point_id: str,
        module_id: str,
        user_answer: str,
        expected_answer: str,
        question_type: str = "short",
        self_attribution: str = "",
        scheduler: SpacedRepetitionScheduler | None = None,
        session_id: str = "",
        turn_id: str = "",
    ) -> bool:
        """Grade one answer and fold it through the full post-answer pipeline.

        record attempt -> recompute mastery -> advance the spaced-repetition
        state -> rebuild the review queue -> persist. This is the single source
        of truth for what happens when a student answers, shared by every
        interactive stage. Grading is fail-closed: with no stored expected
        answer the attempt is recorded wrong, never right.
        """
        is_correct = self._apply_grade(
            progress,
            question_id=question_id,
            knowledge_point_id=knowledge_point_id,
            module_id=module_id,
            user_answer=user_answer,
            expected_answer=expected_answer,
            question_type=question_type,
            self_attribution=self_attribution,
            scheduler=scheduler,
            session_id=session_id,
            turn_id=turn_id,
        )
        self.save(progress)
        return is_correct

    @staticmethod
    def _record_virtual_detour_cognition(
        *,
        progress: LearningProgress,
        target_kc_id: str,
        detour_id: str,
        question_id: str,
        knowledge_point_id: str,
        kp_type: KnowledgeType | None,
        observed_at: float,
    ) -> None:
        """Write cognitive_evidence_log for non-M0 virtual detour completions."""
        clean_kc = str(target_kc_id or "").strip()
        if not clean_kc:
            return
        try:
            from pathlib import Path

            from deeptutor.services.cognition.identity import follow_kc, scope_keys
            from deeptutor.services.cognition.schema import (
                ensure_cognition_schema,
                project_stem_atlas_to_cognition,
            )
            from deeptutor.services.cognition.store import append_cognitive_evidence
            from deeptutor.services.session.sqlite_store import get_sqlite_session_store
            from deeptutor.services.storage.sqlite_conn import open_sqlite

            db_path = Path(get_sqlite_session_store().db_path)
            user, workspace = scope_keys(None, None)
            with open_sqlite(db_path, timeout=3.0) as conn:
                ensure_cognition_schema(conn)

                def _lookup_kc() -> str | None:
                    found = follow_kc(conn, user, workspace, clean_kc.casefold())
                    if found is not None:
                        return found
                    row = conn.execute(
                        """SELECT kc_id FROM cognitive_kcs
                        WHERE user_id = ? AND workspace_id = ? AND canonical_slug = ?
                          AND status = 'active' AND deleted_at IS NULL
                        LIMIT 1""",
                        (user, workspace, clean_kc),
                    ).fetchone()
                    if row:
                        found = follow_kc(conn, user, workspace, str(row[0]))
                        if found is not None:
                            return found
                    arow = conn.execute(
                        """SELECT kc_id FROM kc_aliases
                        WHERE user_id = ? AND workspace_id = ? AND alias_norm = ?
                          AND alias_kind IN ('legacy_kc_id', 'legacy_kp_id')
                        LIMIT 1""",
                        (user, workspace, clean_kc.casefold()),
                    ).fetchone()
                    if arow:
                        return follow_kc(conn, user, workspace, str(arow[0]))
                    return None

                resolved_kc = _lookup_kc()
                if resolved_kc is None:
                    project_stem_atlas_to_cognition(
                        conn,
                        user_id=user,
                        workspace_id=workspace,
                        kc_ids=None if workspace == "default" else [clean_kc],
                    )
                    resolved_kc = _lookup_kc()
                if resolved_kc is None:
                    return
                append_cognitive_evidence(
                    conn,
                    user_id=user,
                    workspace_id=workspace,
                    event={
                        "event_id": f"detour:{detour_id}:{question_id}",
                        "kc_id": resolved_kc,
                        "source_brain": "mastery_path",
                        "source_ref_id": question_id,
                        "path_id": progress.book_id,
                        "objective_id": knowledge_point_id,
                        "material_id": "",
                        "event_kind": "quiz_attempt",
                        "is_generative": int(kp_type == KnowledgeType.PROCEDURE),
                        "is_correct": 1,
                        "score": 1.0,
                        "fsrs_rating": 3,
                        "grading_tier": "deterministic",
                        "hint_level": 0,
                        "answer_revealed": 0,
                        "evidence_weight": 1.0,
                        "observed_at": observed_at,
                    },
                )
                conn.commit()
        except Exception:  # noqa: BLE001
            return

    def _apply_grade(
        self,
        progress: LearningProgress,
        *,
        question_id: str,
        knowledge_point_id: str,
        module_id: str,
        user_answer: str,
        expected_answer: str,
        question_type: str,
        self_attribution: str = "",
        scheduler: SpacedRepetitionScheduler | None = None,
        session_id: str = "",
        turn_id: str = "",
        visual_context: dict[str, Any] | None = None,
        assistance_used: bool = False,
        verdict: dict[str, Any] | None = None,
    ) -> bool:
        """Mutate one aggregate with a grade without performing I/O."""
        is_correct = (
            verdict["result"] == "correct"
            if verdict
            else bool(expected_answer)
            and _call_grade_answer(
                user_answer,
                expected_answer,
                question_type,
                subject_id=_resolve_subject_id_for_progress(progress, knowledge_point_id),
            )
        )
        # Capture the active retry before recording this answer graduates it.
        # Past retries on this or another question must not weaken later reviews.
        retrying = any(
            rec.question_id == question_id
            and rec.knowledge_point_id == knowledge_point_id
            and rec.status in ("active", "retrying")
            for rec in progress.error_records
        )
        already_scheduled = knowledge_point_id in progress.repetition_states
        self.record_quiz_attempt(
            progress,
            QuizAttempt(
                question_id=question_id,
                knowledge_point_id=knowledge_point_id,
                module_id=module_id,
                is_correct=is_correct,
                result=verdict["result"] if verdict else ("correct" if is_correct else "incorrect"),
                user_answer=user_answer,
                self_attribution=self_attribution,
                error_type=None
                if is_correct or verdict and verdict["result"] == "partial"
                else classify_error(user_answer),
                independent=not assistance_used and not (visual_context or {}).get("hints_used"),
                visual_context=visual_context or {},
            ),
        )
        evidence = None
        if knowledge_point_id:
            progress.deferred_objectives.pop(knowledge_point_id, None)
            evidence = self._record_quiz_evidence(
                progress,
                knowledge_point_id,
                question_id=question_id,
                is_correct=is_correct,
                retrying=retrying,
                session_id=session_id,
                turn_id=turn_id,
                assessment_type="review" if already_scheduled else "quiz",
            )
            evidence.visual_context = visual_context or {}
            if user_answer and not evidence.learner_answer:
                evidence.learner_answer = user_answer
            evidence.hints_used = max(
                int((visual_context or {}).get("hints_used") or 0), int(assistance_used)
            )
            if evidence.hints_used and is_correct:
                evidence.quality = min(evidence.quality or 1.0, 0.6)
                evidence.visual_context = {
                    **evidence.visual_context,
                    "independent": False,
                    "assisted": True,
                    "zpd_attempt_kind": "assisted_pass",
                }
            if verdict:
                evidence.result = verdict["result"]
                evidence.quality = {"correct": 1.0, "partial": 0.5, "incorrect": 0.0}[
                    verdict["result"]
                ]
                evidence.confidence = verdict.get("confidence")
                evidence.learner_answer = user_answer
                evidence.feedback = verdict.get("feedback", "")
                if evidence.hints_used and is_correct:
                    evidence.quality = min(evidence.quality, 0.6)

            # EduGraph dual-role attribution: always record question_target_kc;
            # ONLY attach learner_issue_kc when explicitly grounded on a non-correct outcome.
            evidence.question_target_kc = str(
                (verdict or {}).get("question_target_kc") or knowledge_point_id
            ).strip()
            ev_misc = str(
                (verdict or {}).get("misconception_code")
                or (visual_context or {}).get("misconception_code")
                or ""
            ).strip()
            if ev_misc:
                evidence.misconception_code = ev_misc
            raw_issue_status = (
                str(
                    (verdict or {}).get("learner_issue_status")
                    or (visual_context or {}).get("learner_issue_status")
                    or "abstained"
                )
                .strip()
                .lower()
            )
            raw_issue_kc = (
                str(
                    (verdict or {}).get("learner_issue_kc")
                    or (visual_context or {}).get("learner_issue_kc")
                    or ""
                ).strip()
                or None
            )
            if raw_issue_status == "grounded" and raw_issue_kc and evidence.result != "correct":
                evidence.learner_issue_status = "grounded"
                evidence.learner_issue_kc = raw_issue_kc
            else:
                evidence.learner_issue_status = "abstained"
                evidence.learner_issue_kc = None

            self.update_mastery(
                progress, knowledge_point_id, self.calculate_mastery(progress, knowledge_point_id)
            )
            self.sync_grounded_prerequisite_projection(progress, evidence)
            from deeptutor.learning.policy import resolve_active_objective

            resolved_kp, _, _ = resolve_active_objective(progress, knowledge_point_id)
            kp_type = progress.knowledge_types.get(knowledge_point_id) or (
                resolved_kp.type if resolved_kp is not None else None
            )
            if (
                kp_type is not None
                and scheduler is not None
                and progress.path_kind != "project_sprint"
                and not knowledge_point_id.startswith("detour:")
            ):
                state = progress.repetition_states.get(
                    knowledge_point_id
                ) or scheduler.get_initial_state(
                    kp_type, desired_retention=progress.desired_retention
                )
                progress.repetition_states[knowledge_point_id] = state
                scheduler.schedule_review(state, kp_type, evidence)
                progress.review_queue = scheduler.build_review_queue(progress)

            # M8-STEM DetourStack & miss-streak state machine
            is_independent = not assistance_used and not (visual_context or {}).get("hints_used")
            if is_correct:
                progress.consecutive_miss_streaks[knowledge_point_id] = 0
                if knowledge_point_id.startswith("detour:") and progress.detour_stack:
                    top_frame = progress.detour_stack[-1]
                    top_vid = f"detour:{top_frame.detour_id}:{top_frame.target_atlas_kc_id}"
                    if top_vid == knowledge_point_id:
                        if not is_independent:
                            if top_frame.stage == "hook":
                                top_frame.stage = "worked_example"
                            elif top_frame.stage == "worked_example":
                                top_frame.stage = "micro_check"
                        else:
                            # Independent pass completes the detour patch and pops the stack.
                            pop_detour_frame(
                                progress,
                                scope="top",
                                defer_cooldown=False,
                                completed=True,
                            )
                            # If target exists inside M0 (or path modules), record real attempt credit.
                            target_kc = top_frame.target_atlas_kc_id
                            m0_kp = next(
                                (
                                    kp_item
                                    for mod in progress.modules
                                    for kp_item in mod.knowledge_points
                                    if kp_item.id == target_kc or kp_item.atlas_kc_id == target_kc
                                ),
                                None,
                            )
                            if m0_kp is not None:
                                self.record_quiz_attempt(
                                    progress,
                                    QuizAttempt(
                                        question_id=f"{question_id}_detour_sync",
                                        knowledge_point_id=m0_kp.id,
                                        module_id=m0_kp.module_id,
                                        is_correct=True,
                                        result="correct",
                                        user_answer=user_answer,
                                        independent=True,
                                    ),
                                )
                                self.update_mastery(
                                    progress,
                                    m0_kp.id,
                                    self.calculate_mastery(progress, m0_kp.id),
                                )
                            else:
                                self._record_virtual_detour_cognition(
                                    progress=progress,
                                    target_kc_id=target_kc,
                                    detour_id=top_frame.detour_id,
                                    question_id=question_id,
                                    knowledge_point_id=knowledge_point_id,
                                    kp_type=kp_type,
                                    observed_at=float(
                                        evidence.timestamp if evidence is not None else time.time()
                                    ),
                                )
            else:
                streak = int(progress.consecutive_miss_streaks.get(knowledge_point_id, 0) or 0) + 1
                progress.consecutive_miss_streaks[knowledge_point_id] = streak
                misconception_code = str(
                    (verdict or {}).get("misconception_code")
                    or (visual_context or {}).get("misconception_code")
                    or ""
                ).strip()
                prereq_target = str(
                    (verdict or {}).get("prerequisite_atlas_id")
                    or (visual_context or {}).get("prerequisite_atlas_id")
                    or ""
                ).strip()
                if resolved_kp is not None:
                    from deeptutor.learning.policy import is_kp_folded

                    # Clean any non-dedicated placement entries and revoke test-out on downstream miss.
                    for stale_pid, stale_tout in list(progress.placement_test_outs.items()):
                        if (
                            normalize_template_quality(
                                getattr(stale_tout, "template_quality", "dedicated")
                            )
                            != "dedicated_verified"
                        ):
                            progress.placement_test_outs.pop(stale_pid, None)
                    for cand_pid in (
                        *(resolved_kp.prerequisite_ids or ()),
                        *(resolved_kp.atlas_prerequisite_ids or ()),
                    ):
                        if cand_pid in progress.placement_test_outs and (
                            streak >= 2 or (prereq_target and cand_pid == prereq_target)
                        ):
                            progress.placement_test_outs.pop(cand_pid, None)
                    if not prereq_target and streak >= 2:
                        # Prefer weakest unfolded backward intra-path prerequisite (< 0.70), else first unfolded atlas prereq.
                        weak_intra = [
                            pid
                            for pid in (resolved_kp.prerequisite_ids or ())
                            if float(progress.mastery_levels.get(pid, 0.0) or 0.0) < 0.70
                            and pid not in progress.completed_detour_kc_ids
                            and not is_kp_folded(progress, pid)
                            and _check_detour_eligibility(
                                progress,
                                pid,
                                parent_kp_id=knowledge_point_id,
                                enforce_backward_only=True,
                            )[0]
                        ]
                        if weak_intra:
                            weak_intra.sort(
                                key=lambda p: float(progress.mastery_levels.get(p, 0.0) or 0.0)
                            )
                            prereq_target = weak_intra[0]
                        elif resolved_kp.atlas_prerequisite_ids:
                            for apid in resolved_kp.atlas_prerequisite_ids:
                                if (
                                    apid not in progress.completed_detour_kc_ids
                                    and not is_kp_folded(progress, apid)
                                    and _check_detour_eligibility(
                                        progress,
                                        apid,
                                        parent_kp_id=knowledge_point_id,
                                        enforce_backward_only=True,
                                    )[0]
                                ):
                                    prereq_target = apid
                                    break
                pushed_frame = None
                if streak >= 2 and prereq_target:
                    pushed_frame = push_detour_frame(
                        progress,
                        parent_kp_id=knowledge_point_id,
                        target_atlas_kc_id=prereq_target,
                        trigger_misconception_code=misconception_code,
                        enforce_backward_only=True,
                    )
                if streak >= 2 and pushed_frame is None and misconception_code:
                    try:
                        from deeptutor.services.practice.misconceptions import (
                            get_misconception_meta,
                        )

                        meta = get_misconception_meta(misconception_code) or {}
                        bridge_zh = str(meta.get("bridge_zh") or "").strip()
                        if bridge_zh:
                            progress.stage_failure_notes[knowledge_point_id] = bridge_zh
                            if evidence is not None and not evidence.feedback:
                                evidence.feedback = bridge_zh
                    except Exception:
                        pass
        return is_correct

    def _record_quiz_evidence(
        self,
        progress: LearningProgress,
        kp_id: str,
        *,
        question_id: str = "",
        is_correct: bool,
        retrying: bool = False,
        session_id: str = "",
        turn_id: str = "",
        assessment_type: Literal["quiz", "qualitative", "review"] = "quiz",
    ) -> LearningEvidence:
        attempt_count = sum(
            1
            for attempt in progress.quiz_attempts
            if attempt.knowledge_point_id == kp_id and not attempt.voided
        )
        evidence = LearningEvidence(
            question_id=question_id,
            knowledge_point_id=kp_id,
            assessment_type=assessment_type,
            result="correct" if is_correct else "incorrect",
            quality=(0.6 if retrying else 1.0) if is_correct else 0.0,
            attempt_count=max(1, attempt_count),
            session_id=session_id,
            turn_id=turn_id,
        )
        progress.learning_evidence.append(evidence)
        return evidence

    # ── Loop-driven tutoring helpers ─────────────────────────────────────

    def set_pending_question(self, progress: LearningProgress, pending: PendingQuestion) -> None:
        """Store the question the tutor just posed so its expected answer can
        be graded deterministically on a later turn (never via the model)."""
        for question in pending.questions or [pending]:
            _apply_source_assistance(progress, question)
        progress.pending_question = pending
        progress.updated_at = time.time()
        self.save(progress)

    def clear_pending_question(self, progress: LearningProgress) -> None:
        progress.pending_question = None
        progress.updated_at = time.time()
        self.save(progress)

    def present_sources(
        self,
        book_id: str,
        sources: list[dict],
        purpose: str,
        *,
        session_id: str = "",
        turn_id: str = "",
    ) -> list[dict]:
        """Authorize explicit page display and persist assistance before delivery.

        Called only by the trusted runtime after exact-source retrieval. A
        failed delivery may conservatively leave a receipt; it cannot grant
        independent credit after a possibly delivered answer-bearing page.
        """
        from deeptutor.services.rag.source_pages import SourceRef, public_source, resolve_source

        if purpose not in {"teaching", "reveal"} or not 1 <= len(sources) <= 6:
            raise MasteryInteractionError("Presentation needs one to six exact source pages")
        refs = []
        for source in sources:
            try:
                ref = SourceRef.model_validate(source.get("source_ref"))
            except ValueError as exc:
                raise MasteryInteractionError(
                    "Presentation requires an exact verified source page"
                ) from exc
            resolve_source(ref)
            refs.append(ref)
        rows = [public_source(ref) for ref in refs]
        for row in rows:
            # A full-file link bypasses a page/crop presentation boundary.
            row.pop("url", None)
        pages = {_source_page_key(row) for row in rows}

        def present(tx):
            active = tx.active_interaction() or self._interaction_from_legacy_pending(tx.progress)
            if active:
                final_ids = {
                    row["question_id"]
                    for row in active.result.get("results", [])
                    if row.get("final", True)
                }
                unresolved = [
                    q
                    for q in active.question.questions or [active.question]
                    if q.question_id not in final_ids
                ]
                if purpose == "reveal" and unresolved:
                    raise MasteryInteractionError(
                        "Answer every pending question before revealing source pages"
                    )
                if any(
                    not _question_source_pages(q) or pages.intersection(_question_source_pages(q))
                    for q in unresolved
                ):
                    raise MasteryInteractionError(
                        "This source may disclose a pending answer; resolve the question before presentation"
                    )
            known = {
                (_source_page_key(row), row.get("session_id"), row.get("turn_id"))
                for row in tx.progress.source_exposures
            }
            for row in rows:
                key = (_source_page_key(row), session_id, turn_id)
                if key not in known:
                    tx.progress.source_exposures.append(
                        {
                            "source_ref": row["source_ref"],
                            "purpose": purpose,
                            "session_id": session_id,
                            "turn_id": turn_id,
                            "created_at": time.time(),
                        }
                    )
                    known.add(key)
                    tx.touch()
            return rows

        _, authorized = self._store.mutate(book_id, present)
        return authorized

    @staticmethod
    def _interaction_from_legacy_pending(
        progress: LearningProgress,
        *,
        session_id: str = "",
        turn_id: str = "",
    ) -> MasteryInteraction | None:
        pending = progress.pending_question
        if pending is None:
            return None
        return MasteryInteraction(
            interaction_id=pending.question_id,
            path_id=progress.book_id,
            question=pending,
            status=InteractionStatus.REGISTERED,
            session_id=session_id,
            turn_id=turn_id,
        )

    def register_question(
        self,
        book_id: str,
        pending: PendingQuestion | None,
        *,
        pending_action: str = "retain",
        replace_question_id: str = "",
        resume_question_id: str = "",
        session_id: str = "",
        turn_id: str = "",
    ) -> tuple[LearningProgress, MasteryInteraction, bool]:
        """Atomically register one outstanding question.

        Retrying ``mastery_quiz`` while a question is active returns the
        existing interaction instead of overwriting its expected answer.
        """

        if pending_action not in {"retain", "replace", "resume"}:
            raise MasteryInteractionError("pending_action must be retain, replace or resume")
        if pending_action == "resume":
            if pending is not None or replace_question_id or not resume_question_id:
                raise MasteryInteractionError(
                    "Resume needs only the exact pending parent question_id"
                )
        elif pending is None or resume_question_id:
            raise MasteryInteractionError(
                "A new question contract cannot include resume_question_id"
            )

        def register(tx):
            active = tx.active_interaction()
            if active is None:
                active = self._interaction_from_legacy_pending(
                    tx.progress, session_id=session_id, turn_id=turn_id
                )
                if active is not None:
                    persisted = tx.get_interaction(active.interaction_id)
                    if persisted is not None and persisted.status in {
                        InteractionStatus.GRADED,
                        InteractionStatus.ABANDONED,
                    }:
                        # Repair a legacy aggregate whose compatibility field
                        # survived after the durable interaction completed.
                        tx.progress.pending_question = None
                        tx.touch()
                        active = None
                    elif persisted is not None:
                        active = persisted
                    else:
                        tx.put_interaction(active)
            if pending_action == "resume":
                if active is None or active.interaction_id != resume_question_id:
                    raise StaleInteractionError(
                        resume_question_id, active.interaction_id if active else ""
                    )
                if active.status not in {
                    InteractionStatus.REGISTERED,
                    InteractionStatus.AWAITING_INPUT,
                    InteractionStatus.ANSWERED,
                }:
                    raise MasteryInteractionError(
                        "This question is no longer awaiting input; refresh mastery_status"
                    )
                from deeptutor.learning.lesson_evidence import LessonUnavailable

                graded_ids = {
                    result["question_id"]
                    for result in (active.result or {}).get("results", [])
                    if result.get("final", True)
                }
                reviewed_ids = {
                    result["question_id"] for result in (active.result or {}).get("results", [])
                }
                if set(active.answers) - reviewed_ids:
                    raise MasteryInteractionError(
                        "Grade the committed answers before re-presenting the remaining card"
                    )
                known_ids = {
                    kp.id for module in tx.progress.modules for kp in module.knowledge_points
                }
                try:
                    from deeptutor.learning.policy import resolve_active_objective

                    for question in active.question.questions or [active.question]:
                        if question.question_id in graded_ids:
                            continue
                        if (
                            question.knowledge_point_id not in known_ids
                            and resolve_active_objective(tx.progress, question.knowledge_point_id)[
                                0
                            ]
                            is None
                        ):
                            raise MasteryInteractionError(
                                "The pending objective changed; refresh mastery_status"
                            )
                        if not question.knowledge_point_id.startswith("detour:"):
                            from deeptutor.learning.semantic_assessment import validate_question

                            validate_question(self._store, tx.progress, question)
                except LessonUnavailable as exc:
                    raise MasteryInteractionError(str(exc)) from exc
                return active, False
            if active is not None and pending_action == "retain":
                if bool(pending.questions) != bool(active.question.questions):
                    raise MasteryInteractionError(
                        "An incompatible question is already pending; retain it or explicitly "
                        "replace its question_id before creating a group"
                    )
                if pending.questions and self._group_contract(pending) != self._group_contract(
                    active.question
                ):
                    raise MasteryInteractionError(
                        "A different group is already pending; explicitly replace its question_id"
                    )
                return active, False
            if pending_action == "replace" and (
                active is None or active.interaction_id != replace_question_id
            ):
                raise StaleInteractionError(
                    replace_question_id, active.interaction_id if active else ""
                )

            from deeptutor.learning.policy import resolve_active_objective

            leaves = pending.questions or [pending]
            for question in leaves:
                resolved_kp, _, _ = resolve_active_objective(
                    tx.progress, question.knowledge_point_id
                )
                if resolved_kp is None:
                    raise MasteryInteractionError(
                        f"Unknown objective {question.knowledge_point_id!r}; refresh mastery_status"
                    )
            from deeptutor.learning.lesson_evidence import LessonUnavailable, question_snapshot

            try:
                for question in leaves:
                    if question.knowledge_point_id.startswith("detour:"):
                        question.source_evidence = {}
                    elif question.source_evidence.get("assessment_contract"):
                        from deeptutor.learning.semantic_assessment import validate_question

                        validate_question(self._store, tx.progress, question)
                    else:
                        question.source_evidence = question_snapshot(
                            self._store, tx.progress, question.knowledge_point_id
                        )
                    question.assistance_context = {
                        "session_id": session_id,
                        "turn_id": turn_id,
                        "source_count_at_registration": str(len(tx.progress.source_exposures)),
                    }
                    question.created_at = time.time()
                    _apply_source_assistance(tx.progress, question)
            except LessonUnavailable as exc:
                raise MasteryInteractionError(str(exc)) from exc
            if active is not None:
                active.status = InteractionStatus.ABANDONED
                tx.put_interaction(active)
                tx.emit(
                    "interaction.abandoned",
                    {
                        "interaction_id": active.interaction_id,
                        "reason": "explicit_replacement",
                        "replacement_id": pending.question_id,
                    },
                    session_id=session_id,
                    turn_id=turn_id,
                )

            interaction = MasteryInteraction(
                interaction_id=pending.question_id,
                path_id=book_id,
                question=pending,
                status=InteractionStatus.REGISTERED,
                session_id=session_id,
                turn_id=turn_id,
            )
            tx.progress.pending_question = pending
            for question in leaves:
                tx.progress.deferred_objectives.pop(question.knowledge_point_id, None)
            tx.put_interaction(interaction)
            from deeptutor.learning.pending import public_pending_question

            tx.emit(
                "interaction.registered",
                {
                    "interaction_id": interaction.interaction_id,
                    "knowledge_point_id": pending.knowledge_point_id,
                    "question": public_pending_question(pending).to_dict(),
                },
                session_id=session_id,
                turn_id=turn_id,
            )
            return interaction, True

        progress, result = self._store.mutate(book_id, register)
        interaction, created = result
        return progress, interaction, created

    def mark_question_awaiting(
        self,
        book_id: str,
        *,
        interaction_id: str = "",
        session_id: str = "",
        turn_id: str = "",
    ) -> MasteryInteraction | None:
        """Persist that an interaction card has been presented to the learner."""

        def mark(tx):
            interaction = (
                tx.get_interaction(interaction_id) if interaction_id else tx.active_interaction()
            )
            if interaction is None:
                active = tx.active_interaction()
                if active is not None and interaction_id:
                    raise StaleInteractionError(interaction_id, active.interaction_id)
                interaction = self._interaction_from_legacy_pending(
                    tx.progress, session_id=session_id, turn_id=turn_id
                )
                if interaction is None:
                    return None
                if interaction_id and interaction.interaction_id != interaction_id:
                    raise StaleInteractionError(interaction_id, interaction.interaction_id)
            if interaction.status == InteractionStatus.REGISTERED:
                interaction.status = InteractionStatus.AWAITING_INPUT
                interaction.session_id = session_id or interaction.session_id
                interaction.turn_id = turn_id or interaction.turn_id
                tx.put_interaction(interaction)
                tx.emit(
                    "interaction.awaiting_input",
                    {"interaction_id": interaction.interaction_id},
                    session_id=interaction.session_id,
                    turn_id=interaction.turn_id,
                )
            return interaction

        _, interaction = self._store.mutate(book_id, mark)
        return interaction

    def record_question_answer(
        self,
        book_id: str,
        answer: str,
        *,
        answers: dict[str, str] | None = None,
        interaction_id: str = "",
        session_id: str = "",
        turn_id: str = "",
    ) -> MasteryInteraction | None:
        """Durably record a reply before the LLM gets another reasoning round."""

        def record(tx):
            interaction = (
                tx.get_interaction(interaction_id) if interaction_id else tx.active_interaction()
            )
            if interaction is None:
                active = tx.active_interaction()
                if active is not None and interaction_id:
                    raise StaleInteractionError(interaction_id, active.interaction_id)
                interaction = self._interaction_from_legacy_pending(
                    tx.progress, session_id=session_id, turn_id=turn_id
                )
            if interaction is None:
                return None
            if interaction_id and interaction.interaction_id != interaction_id:
                raise StaleInteractionError(interaction_id, interaction.interaction_id)
            if interaction.question.questions:
                if interaction.status == InteractionStatus.ABANDONED:
                    raise NoPendingInteractionError("The question was abandoned")
                submitted = self._merge_group_answers(interaction, answers)
                if submitted == interaction.answers:
                    return interaction
                interaction.answers = submitted
                complete = len(submitted) == len(interaction.question.questions)
                interaction.status = (
                    InteractionStatus.ANSWERED if complete else InteractionStatus.AWAITING_INPUT
                )
                interaction.session_id = session_id or interaction.session_id
                interaction.turn_id = turn_id or interaction.turn_id
                tx.put_interaction(interaction)
                tx.emit(
                    "interaction.answered" if complete else "interaction.answers_recorded",
                    {"interaction_id": interaction.interaction_id, "complete": complete},
                    session_id=interaction.session_id,
                    turn_id=interaction.turn_id,
                )
                return interaction
            if interaction.status in {
                InteractionStatus.REGISTERED,
                InteractionStatus.AWAITING_INPUT,
            }:
                interaction.status = InteractionStatus.ANSWERED
                interaction.user_answer = str(answer or "")
                interaction.session_id = session_id or interaction.session_id
                interaction.turn_id = turn_id or interaction.turn_id
                tx.put_interaction(interaction)
                tx.emit(
                    "interaction.answered",
                    {"interaction_id": interaction.interaction_id},
                    session_id=interaction.session_id,
                    turn_id=interaction.turn_id,
                )
            elif (
                interaction.status == InteractionStatus.ANSWERED
                and interaction.result.get("final") is False
            ):
                tx.emit(
                    "assessment.revised",
                    {
                        "question_id": interaction.interaction_id,
                        "previous_answer": interaction.user_answer,
                        "previous_result": interaction.result,
                    },
                    session_id=session_id,
                    turn_id=turn_id,
                )
                interaction.user_answer = str(answer or "")
                interaction.session_id = session_id or interaction.session_id
                interaction.turn_id = turn_id or interaction.turn_id
                tx.put_interaction(interaction)
            elif (
                interaction.status == InteractionStatus.ANSWERED
                and interaction.question.question_type == "choice"
            ):
                # Recover from a prior unreadable composer commit (#1004): allow
                # a later readable pick to replace the stalled user_answer.
                from deeptutor.learning.pending import is_readable_choice_answer

                stored = str(interaction.user_answer or "")
                incoming = str(answer or "")
                option_map = interaction.question.choice_map
                if not is_readable_choice_answer(stored, option_map) and is_readable_choice_answer(
                    incoming, option_map
                ):
                    interaction.user_answer = incoming
                    interaction.session_id = session_id or interaction.session_id
                    interaction.turn_id = turn_id or interaction.turn_id
                    tx.put_interaction(interaction)
                    tx.emit(
                        "interaction.answered",
                        {"interaction_id": interaction.interaction_id},
                        session_id=interaction.session_id,
                        turn_id=interaction.turn_id,
                    )
            return interaction

        _, interaction = self._store.mutate(book_id, record)
        return interaction

    def grade_interaction(
        self,
        book_id: str,
        *,
        answer: str,
        question_id: str = "",
        answers: dict[str, str] | None = None,
        answer_for_grading: str | None = None,
        expected_answer: str | None = None,
        resolved_choice_options: dict[str, str] | None = None,
        scheduler: SpacedRepetitionScheduler | None = None,
        session_id: str = "",
        turn_id: str = "",
        _assessment: dict | None = None,
    ) -> tuple[LearningProgress, MasteryInteraction, bool]:
        """Grade and resolve an interaction in one idempotent transaction.

        Returns ``(progress, interaction, replayed)``.  A retry carrying the
        same ``question_id`` returns the stored result and never appends a
        second attempt.
        """

        def grade(tx):
            interaction = tx.get_interaction(question_id) if question_id else None
            if interaction is None and not question_id:
                interaction = tx.active_interaction()
            if interaction is None:
                legacy = self._interaction_from_legacy_pending(
                    tx.progress, session_id=session_id, turn_id=turn_id
                )
                if legacy is not None and (not question_id or legacy.interaction_id == question_id):
                    interaction = legacy
                    tx.put_interaction(interaction)
            if interaction is None:
                active = tx.active_interaction()
                if active is not None and question_id:
                    raise StaleInteractionError(question_id, active.interaction_id)
                raise NoPendingInteractionError("No question is awaiting an answer")
            if question_id and interaction.interaction_id != question_id:
                raise StaleInteractionError(question_id, interaction.interaction_id)
            if interaction.status == InteractionStatus.GRADED:
                if interaction.question.questions and answers is not None:
                    self._merge_group_answers(interaction, answers)
                return interaction, True
            if interaction.status == InteractionStatus.ABANDONED:
                raise NoPendingInteractionError("The question was abandoned")
            if _assessment:
                from deeptutor.learning.semantic_assessment import fingerprint

                if fingerprint(interaction.model_dump()) != _assessment["state"] or any(
                    _objective_fingerprint_or_detour(tx.progress, key) != value
                    for key, value in _assessment["objectives"].items()
                ):
                    raise MasteryInteractionError(
                        "The question, answer or objective changed during assessment; retry."
                    )
                for question in interaction.question.questions or [interaction.question]:
                    if question.question_id in _assessment.get("sources", {}):
                        question.source_evidence = _assessment["sources"][question.question_id]

            if interaction.question.questions:
                return self._grade_group(
                    tx,
                    interaction,
                    answers=answers,
                    scheduler=scheduler,
                    session_id=session_id,
                    turn_id=turn_id,
                    verdicts=_assessment["verdicts"] if _assessment else None,
                )

            from deeptutor.learning.lesson_evidence import LessonUnavailable

            if not interaction.question.knowledge_point_id.startswith("detour:"):
                try:
                    from deeptutor.learning.semantic_assessment import validate_question

                    validate_question(self._store, tx.progress, interaction.question)
                except LessonUnavailable as exc:
                    raise MasteryInteractionError(str(exc)) from exc

            raw_answer, is_correct, visual_result, visual_diagnosis = self._evaluate_question(
                tx,
                interaction,
                answer=answer,
                answer_for_grading=answer_for_grading,
                expected_answer=expected_answer,
                resolved_choice_options=resolved_choice_options,
                scheduler=scheduler,
                session_id=session_id,
                turn_id=turn_id,
                verdict=(_assessment or {})
                .get("verdicts", {})
                .get(interaction.question.question_id),
            )
            pending = interaction.question
            receipt = (_assessment or {}).get("verdicts", {}).get(pending.question_id, {})
            if visual_result == "ungraded" and not receipt:
                receipt = {
                    "result": "ungraded",
                    "final": False,
                    "needs_clarification": True,
                    "feedback": visual_diagnosis,
                    "confidence": None,
                    "is_correct": None,
                }
            if (
                tx.progress.pending_question is not None
                and tx.progress.pending_question.question_id == pending.question_id
                and receipt.get("final", True)
            ):
                tx.progress.pending_question = None
            interaction.status = (
                InteractionStatus.GRADED
                if receipt.get("final", True)
                else InteractionStatus.ANSWERED
            )
            interaction.user_answer = raw_answer
            interaction.session_id = session_id or interaction.session_id
            interaction.turn_id = turn_id or interaction.turn_id
            interaction.result = {
                "is_correct": is_correct,
                "knowledge_point_id": pending.knowledge_point_id,
                **receipt,
                "independent": _question_independent(pending),
            }
            if pending.visual_context:
                interaction.result.update(
                    {
                        "result": visual_result,
                        "diagnosis": visual_diagnosis,
                        "visual_context": pending.visual_context,
                        "independent": _question_independent(pending),
                    }
                )
            tx.put_interaction(interaction)
            tx.emit(
                "practice.ungraded" if visual_result == "ungraded" else "attempt.recorded",
                {
                    "interaction_id": interaction.interaction_id,
                    "knowledge_point_id": pending.knowledge_point_id,
                    "is_correct": is_correct,
                },
                session_id=interaction.session_id,
                turn_id=interaction.turn_id,
            )
            if visual_result != "ungraded" and tx.progress.learning_evidence:
                latest = tx.progress.learning_evidence[-1]
                if latest.knowledge_point_id == pending.knowledge_point_id:
                    tx.emit(
                        "evidence.recorded",
                        {
                            "knowledge_point_id": latest.knowledge_point_id,
                            "assessment_type": latest.assessment_type,
                            "result": latest.result,
                            "quality": latest.quality,
                        },
                        session_id=interaction.session_id,
                        turn_id=interaction.turn_id,
                    )
            if (
                visual_result != "ungraded"
                and is_correct is True
                and _question_independent(pending)
                and not pending.knowledge_point_id.startswith("detour:")
            ):
                self._propagate_mastery_fire_credit(
                    tx.progress,
                    source_kp_id=pending.knowledge_point_id,
                    source_question_id=pending.question_id,
                    scheduler=scheduler,
                    now=time.time(),
                    session_id=interaction.session_id,
                    turn_id=interaction.turn_id,
                )
            elif (
                visual_result not in ("ungraded", "partial")
                and receipt.get("result") != "partial"
                and is_correct is False
                and not pending.knowledge_point_id.startswith("detour:")
            ):
                self._propagate_mastery_fire_penalty(
                    tx.progress,
                    source_kp_id=pending.knowledge_point_id,
                    source_question_id=pending.question_id,
                    scheduler=scheduler,
                    now=time.time(),
                    session_id=interaction.session_id,
                    turn_id=interaction.turn_id,
                )
            tx.emit(
                "interaction.graded",
                dict(interaction.result),
                session_id=interaction.session_id,
                turn_id=interaction.turn_id,
            )
            return interaction, False

        progress, result = self._store.mutate(book_id, grade)
        interaction, replayed = result
        return progress, interaction, replayed

    @staticmethod
    def _group_contract(pending: PendingQuestion) -> list[tuple]:
        # Choice shuffling changes labels, not the answer contract. Ignore new
        # generated ids when a duplicate tool call re-presents the same group.
        return [
            (
                q.knowledge_point_id,
                q.prompt,
                q.question_type,
                tuple(sorted(q.choice_map.values())),
                q.choice_map.get(q.expected_answer, q.expected_answer),
                q.explanation,
                q.difficulty,
                q.visual_context,
            )
            for q in pending.questions
        ]

    @staticmethod
    def _validate_group_answers(
        pending: PendingQuestion,
        answers: Any,
        *,
        allow_semantic_choice: bool = False,
    ) -> dict[str, str]:
        ids = {question.question_id for question in pending.questions}
        if (
            not isinstance(answers, dict)
            or not answers
            or not set(answers).issubset(ids)
            or any(
                not isinstance(value, str) or not value.strip() or len(value) > 10000
                for value in answers.values()
            )
        ):
            raise MasteryInteractionError(
                "Supply at least one actual answer using its exact group question_id"
            )
        from deeptutor.learning.pending import (
            can_semantically_judge_choice,
            resolve_choice_submission,
        )

        for question in pending.questions:
            if (
                question.question_id in answers
                and question.question_type == "choice"
                and not resolve_choice_submission(
                    answers[question.question_id], question.choice_map
                )
            ):
                if allow_semantic_choice and (
                    can_semantically_judge_choice(
                        answers[question.question_id], question.choice_map
                    )
                    or (
                        question.choice_map
                        and not resolve_choice_submission(
                            question.expected_answer, question.choice_map
                        )
                    )
                ):
                    continue
                raise MasteryInteractionError(
                    "Choose one unambiguous option for each choice question"
                )
        return {key: value.strip() for key, value in answers.items()}

    def _merge_group_answers(
        self,
        interaction: MasteryInteraction,
        answers: Any,
        *,
        allow_semantic_choice: bool = False,
    ) -> dict[str, str]:
        submitted = self._validate_group_answers(
            interaction.question,
            interaction.answers if answers is None else answers,
            allow_semantic_choice=allow_semantic_choice,
        )
        revisable = {
            row["question_id"]
            for row in interaction.result.get("results", [])
            if row.get("final") is False
        }
        if any(
            key in interaction.answers
            and interaction.answers[key] != value
            and key not in revisable
            for key, value in submitted.items()
        ):
            raise MasteryInteractionError("This group already has a different committed answer")
        return {**interaction.answers, **submitted}

    @staticmethod
    def _group_result(pending: PendingQuestion, results: list[dict]) -> dict:
        values = [result["is_correct"] for result in results]
        graded_ids = {result["question_id"] for result in results if result.get("final", True)}
        remaining = [q.question_id for q in pending.questions if q.question_id not in graded_ids]
        complete = not remaining
        outcomes = {
            row.get("result") or ("correct" if row["is_correct"] else "incorrect")
            for row in results
        }
        return {
            "question_id": pending.question_id,
            "question_type": "group",
            "results": results,
            "complete": complete,
            "final": complete,
            "needs_clarification": any(row.get("needs_clarification", False) for row in results),
            "remaining_question_ids": remaining,
            "is_correct": None if not complete or None in values else all(values),
            "result": "ungraded"
            if not complete
            else next(iter(outcomes))
            if len(outcomes) == 1
            else "mixed",
        }

    def _grade_group(
        self,
        tx,
        interaction: MasteryInteraction,
        *,
        answers,
        scheduler=None,
        session_id="",
        turn_id="",
        verdicts=None,
    ) -> tuple[MasteryInteraction, bool]:
        """Commit new replies once; unanswered siblings remain awaiting input."""
        from deeptutor.learning.policy import resolve_active_objective

        pending = interaction.question
        submitted = self._merge_group_answers(
            interaction, answers, allow_semantic_choice=bool(verdicts)
        )
        if any(
            resolve_active_objective(tx.progress, q.knowledge_point_id)[0] is None
            for q in pending.questions
        ):
            raise MasteryInteractionError("An objective changed; refresh the question group")
        from deeptutor.learning.lesson_evidence import LessonUnavailable
        from deeptutor.learning.question_card import build_grade_result

        leaves = []
        for question in pending.questions:
            if question.question_id not in submitted:
                continue
            stored = tx.get_interaction(question.question_id)
            if stored is not None and (
                stored.result.get("group_question_id") != pending.question_id
                or stored.question.knowledge_point_id != question.knowledge_point_id
                or stored.user_answer != submitted[question.question_id]
                and stored.result.get("final", True)
            ):
                raise MasteryInteractionError("This child belongs to another interaction or reply")
            if (
                stored is None
                or stored.status != InteractionStatus.GRADED
                or not stored.result.get("final", True)
            ):
                if not question.knowledge_point_id.startswith("detour:"):
                    try:
                        from deeptutor.learning.semantic_assessment import validate_question

                        validate_question(self._store, tx.progress, question)
                    except LessonUnavailable as exc:
                        raise MasteryInteractionError(str(exc)) from exc
            leaves.append((question, stored))

        results = []
        new_results = False
        for question, stored in leaves:
            if (
                stored is not None
                and stored.status == InteractionStatus.GRADED
                and stored.result.get("final", True)
            ):
                results.append(self._group_leaf_result(stored))
                continue
            new_results = True
            if stored:
                tx.emit(
                    "assessment.revised",
                    {
                        "question_id": question.question_id,
                        "previous_answer": stored.user_answer,
                        "previous_result": stored.result,
                    },
                    session_id=session_id,
                    turn_id=turn_id,
                )
            leaf = MasteryInteraction(
                interaction_id=question.question_id,
                path_id=interaction.path_id,
                question=question,
                status=InteractionStatus.ANSWERED,
                user_answer=submitted[question.question_id],
            )
            raw, correct, visual_result, diagnosis = self._evaluate_question(
                tx,
                leaf,
                answer=submitted[question.question_id],
                scheduler=scheduler,
                session_id=session_id,
                turn_id=turn_id,
                verdict=(verdicts or {}).get(question.question_id),
            )
            result = build_grade_result(
                question_id=question.question_id,
                is_correct=bool(correct),
                learner_answer=raw,
                correct_label=question.expected_answer if correct is not None else "",
                choice_options=question.choice_map,
                explanation=question.explanation if correct is not None else diagnosis,
                result=visual_result,
                final=correct is not None,
                needs_clarification=correct is None,
                feedback=diagnosis,
                independent=_question_independent(question),
            )
            result["is_correct"] = correct
            result.update((verdicts or {}).get(question.question_id, {}))
            result["knowledge_point_id"] = question.knowledge_point_id
            if diagnosis:
                result["diagnosis"] = diagnosis
            results.append(result)
            leaf.session_id = session_id or interaction.session_id
            leaf.turn_id = turn_id or interaction.turn_id
            leaf.status = InteractionStatus.GRADED
            leaf.result = {**result, "group_question_id": pending.question_id}
            tx.put_interaction(leaf)
            tx.emit(
                "practice.ungraded" if correct is None else "attempt.recorded",
                {
                    "interaction_id": interaction.interaction_id,
                    "question_id": question.question_id,
                    "knowledge_point_id": question.knowledge_point_id,
                    "is_correct": correct,
                },
                session_id=session_id,
                turn_id=turn_id,
            )
            if correct is not None or result.get("result") == "partial":
                evidence = tx.progress.learning_evidence[-1]
                tx.emit(
                    "evidence.recorded",
                    {
                        "knowledge_point_id": evidence.knowledge_point_id,
                        "assessment_type": evidence.assessment_type,
                        "result": evidence.result,
                        "quality": evidence.quality,
                    },
                    session_id=session_id,
                    turn_id=turn_id,
                )
            if (
                correct is True
                and _question_independent(question)
                and not question.knowledge_point_id.startswith("detour:")
            ):
                self._propagate_mastery_fire_credit(
                    tx.progress,
                    source_kp_id=question.knowledge_point_id,
                    source_question_id=question.question_id,
                    scheduler=scheduler,
                    now=time.time(),
                    session_id=session_id,
                    turn_id=turn_id,
                )
            elif (
                correct is False
                and visual_result != "partial"
                and result.get("result") != "partial"
                and not question.knowledge_point_id.startswith("detour:")
            ):
                self._propagate_mastery_fire_penalty(
                    tx.progress,
                    source_kp_id=question.knowledge_point_id,
                    source_question_id=question.question_id,
                    scheduler=scheduler,
                    now=time.time(),
                    session_id=session_id,
                    turn_id=turn_id,
                )
        if not new_results:
            return interaction, True
        interaction.result = self._group_result(pending, results)
        complete = interaction.result["complete"]
        interaction.status = (
            InteractionStatus.GRADED
            if complete
            else InteractionStatus.ANSWERED
            if interaction.status == InteractionStatus.ANSWERED
            else InteractionStatus.AWAITING_INPUT
        )
        interaction.answers = submitted
        interaction.session_id = session_id or interaction.session_id
        interaction.turn_id = turn_id or interaction.turn_id
        if complete:
            tx.progress.pending_question = None
        tx.put_interaction(interaction)
        tx.emit(
            "interaction.graded" if complete else "interaction.partially_graded",
            dict(interaction.result),
            session_id=interaction.session_id,
            turn_id=interaction.turn_id,
        )
        return interaction, False

    def _evaluate_question(
        self,
        tx,
        interaction: MasteryInteraction,
        *,
        answer: str,
        answer_for_grading: str | None = None,
        expected_answer: str | None = None,
        resolved_choice_options: dict[str, str] | None = None,
        scheduler: SpacedRepetitionScheduler | None = None,
        session_id: str = "",
        turn_id: str = "",
        verdict: dict | None = None,
    ) -> tuple[str, bool | None, str, str]:
        """Shared leaf grader: never creates a parent attempt or commits separately."""
        pending = interaction.question
        _apply_source_assistance(tx.progress, pending)
        raw_answer = str(answer or "")
        if interaction.status == InteractionStatus.ANSWERED:
            stored = str(interaction.user_answer or "")
            if pending.question_type == "choice":
                from deeptutor.learning.pending import (
                    has_option_bodies,
                    is_readable_choice_answer,
                    resolve_choice_submission,
                )

                option_map = pending.choice_map
                if is_readable_choice_answer(stored, option_map):
                    raw_answer = stored
                elif is_readable_choice_answer(raw_answer, option_map):
                    # Prior commit was unreadable clarifying text (#1004) —
                    # accept the fresh readable answer and rewrite storage.
                    interaction.user_answer = raw_answer
                else:
                    raw_answer = stored
                if has_option_bodies(option_map):
                    graded_answer = resolve_choice_submission(raw_answer, option_map) or raw_answer
                else:
                    # Legacy questions may need option bodies recovered by
                    # the trusted tool adapter from the original turn.
                    graded_answer = raw_answer if answer_for_grading is None else answer_for_grading
            else:
                raw_answer = stored
                graded_answer = raw_answer
        else:
            graded_answer = raw_answer if answer_for_grading is None else answer_for_grading
        authoritative_answer = (
            pending.expected_answer if expected_answer is None else expected_answer
        )
        if pending.question_type == "choice" and resolved_choice_options:
            # Bodies recovered for a legacy question (see the tool
            # adapter): store them in the structured form so nothing has
            # to recover them again.
            pending.options = [
                PendingOption(label=label, body=body)
                for label, body in resolved_choice_options.items()
            ]
            pending.expected_answer = authoritative_answer
            interaction.question = pending
        visual_result = ""
        visual_diagnosis = ""
        if pending.visual_context:
            from deeptutor.learning.visual_practice import (
                account_for_recent_assistance,
                evaluate_visual,
            )

            pending.visual_context = account_for_recent_assistance(
                pending.visual_context, tx.progress.quiz_attempts, pending.knowledge_point_id
            )
            visual_result, visual_diagnosis = evaluate_visual(pending, raw_answer)
            if (
                tx.progress.explained_objectives.get(pending.knowledge_point_id, {}).get(
                    "timestamp", 0
                )
                > pending.created_at
            ):
                pending.visual_context["hints_used"] = max(
                    1, pending.visual_context.get("hints_used", 0)
                )
                pending.visual_context["teaching_after_question"] = True
            if visual_result == "correct":
                graded_answer = authoritative_answer
            if verdict and verdict["final"]:
                from deeptutor.learning.visual_practice import verified_visual_images

                try:
                    verified_visual_images(pending)
                except ValueError as exc:
                    raise MasteryInteractionError(str(exc)) from exc
                visual_result = verdict["result"]
        is_correct = (
            None
            if visual_result == "ungraded" or verdict and not verdict["final"]
            else self._apply_grade(
                tx.progress,
                question_id=pending.question_id,
                knowledge_point_id=pending.knowledge_point_id,
                module_id=pending.module_id,
                user_answer=graded_answer,
                expected_answer=authoritative_answer,
                question_type=pending.question_type,
                scheduler=scheduler,
                session_id=session_id,
                turn_id=turn_id,
                visual_context=pending.visual_context,
                assistance_used=pending.assistance_used,
                verdict=verdict,
            )
        )
        if verdict:
            is_correct = verdict["is_correct"]
            visual_result = verdict["result"]
            visual_diagnosis = verdict["feedback"]
        return raw_answer, is_correct, visual_result, visual_diagnosis

    def replace_modules_for_path(
        self,
        book_id: str,
        modules: list[LearningModule],
        *,
        append: bool = False,
        name: str = "",
        path_kind: PathKind | None = None,
        sprint_deliverable: str | None = None,
        event_type: str = "path.modules_replaced",
        session_id: str = "",
        turn_id: str = "",
        identity_mode: str = "explicit",
        relation_refs: dict[str, RelationRefs] | None = None,
        source_aliases: dict[str, str] | None = None,
        topic_sources: list[TopicSource] | None = None,
        fresh_identity: bool = False,
    ) -> LearningProgress:
        """Install a module set, optionally naming a path that has no name yet.

        ``name`` is applied only when the path is still unnamed, in the same
        transaction as the modules so a built path is never briefly nameless.
        Replacing the map deliberately does NOT rename: the map is what the
        path teaches, the name is which path it is — deriving one from the
        other is what made a rebuild look like a different course.

        ``identity_mode`` is ``semantic`` for a full outline replace (unique
        ``(name, type)`` mapping) and ``explicit`` for targeted revise / topic
        edits that already carry durable IDs. Position never establishes identity.
        """

        progress, _ = self._store.mutate(
            book_id,
            lambda tx: self._replace_module_set(
                tx,
                modules,
                append=append,
                name=name,
                path_kind=path_kind,
                sprint_deliverable=sprint_deliverable,
                event_type=event_type,
                session_id=session_id,
                turn_id=turn_id,
                identity_mode=identity_mode,
                relation_refs=relation_refs,
                source_aliases=source_aliases,
                topic_sources=topic_sources,
                fresh_identity=fresh_identity,
            ),
            create=True,
        )
        return progress

    def _replace_module_set(
        self,
        tx,
        modules: list[LearningModule],
        *,
        append: bool = False,
        name: str = "",
        path_kind: PathKind | None = None,
        sprint_deliverable: str | None = None,
        event_type: str = "path.modules_replaced",
        session_id: str = "",
        turn_id: str = "",
        identity_mode: str = "explicit",
        relation_refs: dict[str, RelationRefs] | None = None,
        source_aliases: dict[str, str] | None = None,
        topic_sources: list[TopicSource] | None = None,
        fresh_identity: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Shared identity, relation and question effects for preview and save."""
        active_interaction_removed = False
        book_id = tx.progress.book_id
        if name.strip() and not tx.progress.name.strip():
            tx.progress.name = name.strip()[:_MAX_PATH_NAME_LEN]
        if path_kind is not None:
            tx.progress.path_kind = path_kind
        if sprint_deliverable is not None:
            tx.progress.sprint_deliverable = str(sprint_deliverable).strip()[:240]
        applied_modules = [module.model_copy(deep=True) for module in modules]
        identity_map: dict[str, list[str] | str] = {
            "mode": "append" if append else ("fresh" if fresh_identity else identity_mode),
            "preserved": [],
            "minted": [],
            "dropped": [],
        }
        if append:
            reserved = _reserved_objective_ids(tx.progress)
            offset = len(tx.progress.modules)
            minted: list[str] = []
            for index, module in enumerate(applied_modules, start=offset):
                module.id = f"{book_id}_m{index}"
                module.order = index
                for kp_index, kp in enumerate(module.knowledge_points):
                    kp.module_id = module.id
                    candidate = f"{module.id}_kp{kp_index}"
                    if candidate in reserved:
                        kp.id = _new_objective_id(module.id, reserved)
                    else:
                        kp.id = candidate
                        reserved.add(candidate)
                    tx.progress.knowledge_types[kp.id] = kp.type
                    minted.append(kp.id)
            identity_map["minted"] = minted
            existing_modules = tx.progress.modules
            self._resolve_final_relations(
                applied_modules,
                modules,
                relation_refs or {},
                source_aliases or {},
                tx.topic_sources() if topic_sources is None else topic_sources,
                existing_modules=existing_modules,
            )
            validate_objective_relations(
                [*existing_modules, *applied_modules],
                tx.topic_sources() if topic_sources is None else topic_sources,
            )
            tx.progress.modules.extend(applied_modules)
            if not tx.progress.current_module_id and applied_modules:
                tx.progress.current_module_id = applied_modules[0].id
                tx.progress.current_kp_index = 0
        else:
            current_kp_id = ""
            for current_module in tx.progress.modules:
                if current_module.id != tx.progress.current_module_id:
                    continue
                if 0 <= tx.progress.current_kp_index < len(current_module.knowledge_points):
                    current_kp_id = current_module.knowledge_points[tx.progress.current_kp_index].id
                break
            pending_kp_id = (
                tx.progress.pending_question.knowledge_point_id
                if tx.progress.pending_question is not None
                else ""
            )
            active_interaction = tx.active_interaction()
            active_kp_id = (
                active_interaction.question.knowledge_point_id
                if active_interaction is not None
                else ""
            )

            if fresh_identity:
                reserved = _reserved_objective_ids(tx.progress)
                for module in applied_modules:
                    for kp in module.knowledge_points:
                        kp.id = _new_objective_id(module.id, reserved)
                        kp.module_id = module.id
                identity_map["minted"] = [
                    kp.id for module in applied_modules for kp in module.knowledge_points
                ]
                identity_map["dropped"] = sorted(
                    {kp.id for module in tx.progress.modules for kp in module.knowledge_points}
                )
            else:
                identity_map = assign_objective_identities(
                    tx.progress,
                    applied_modules,
                    identity_mode=identity_mode,
                )
            sources = tx.topic_sources() if topic_sources is None else topic_sources
            self._resolve_final_relations(
                applied_modules,
                modules,
                relation_refs or {},
                source_aliases or {},
                sources,
            )
            validate_objective_relations(applied_modules, sources)
            self.replace_modules(tx.progress, applied_modules)
            objective_locations = {
                kp.id: (module.id, kp_index)
                for module in applied_modules
                for kp_index, kp in enumerate(module.knowledge_points)
            }

            if current_kp_id in objective_locations:
                (
                    tx.progress.current_module_id,
                    tx.progress.current_kp_index,
                ) = objective_locations[current_kp_id]
            elif applied_modules:
                tx.progress.current_module_id = applied_modules[0].id
                tx.progress.current_kp_index = 0
            else:
                tx.progress.current_module_id = ""
                tx.progress.current_kp_index = 0

            if tx.progress.pending_question is not None:
                pending_leaves = tx.progress.pending_question.questions or [
                    tx.progress.pending_question
                ]
                if pending_kp_id not in objective_locations or any(
                    q.knowledge_point_id not in objective_locations for q in pending_leaves
                ):
                    tx.progress.pending_question = None
                else:
                    tx.progress.pending_question.module_id = objective_locations[pending_kp_id][0]
                    for question in pending_leaves:
                        question.module_id = objective_locations[question.knowledge_point_id][0]

            if active_interaction is not None:
                active_leaves = active_interaction.question.questions or [
                    active_interaction.question
                ]
                active_interaction_removed = active_kp_id not in objective_locations or any(
                    q.knowledge_point_id not in objective_locations for q in active_leaves
                )
                if active_interaction_removed:
                    if not dry_run:
                        tx.abandon_active_interactions()
                else:
                    active_module_id = objective_locations[active_kp_id][0]
                    active_changed = (
                        active_interaction.question.module_id != active_module_id
                        or any(
                            question.module_id
                            != objective_locations[question.knowledge_point_id][0]
                            for question in active_leaves
                        )
                    )
                    active_interaction.question.module_id = active_module_id
                    for question in active_leaves:
                        question.module_id = objective_locations[question.knowledge_point_id][0]
                    if active_changed and not dry_run:
                        tx.put_interaction(active_interaction)
        if not dry_run:
            tx.touch()
            tx.emit(
                event_type,
                {
                    "mode": "append" if append else "replace",
                    "identity_map": identity_map,
                    "module_count": len(applied_modules),
                    "knowledge_point_count": sum(
                        len(module.knowledge_points) for module in applied_modules
                    ),
                },
                session_id=session_id,
                turn_id=turn_id,
            )
        return {
            "identity_map": identity_map,
            "active_interaction_removed": active_interaction_removed,
        }

    def preview_module_revision(
        self,
        book_id: str,
        modules: list[LearningModule],
        *,
        expected_revision: int,
        session_id: str,
        request_id: str = "",
    ) -> tuple[dict[str, Any], LearningProgress]:
        """Run the real replacement engine on a copy, then record the reviewed draft."""
        from deeptutor.learning.outline_revision import exact_diff, state_digest
        from deeptutor.learning.storage import LearningConflictError

        with self._store.transaction(book_id) as tx:
            if tx.base_revision != expected_revision:
                raise LearningConflictError(book_id, expected_revision, tx.base_revision)
            original = tx.progress
            tx.progress = original.model_copy(deep=True)
            try:
                effects = self._replace_module_set(tx, modules, dry_run=True)
                proposed = tx.progress.model_copy(deep=True)
            finally:
                tx.progress = original
            # Save-time bookkeeping is not a curriculum change or progress reset.
            exclude = {"version", "updated_at"}
            changes = exact_diff(
                original.model_dump(mode="json", exclude=exclude),
                proposed.model_dump(mode="json", exclude=exclude),
            )
            if not changes:
                raise ValueError("This plan changes nothing. Leave the current outline in place.")
            payload = {
                "base_revision": expected_revision,
                "request_id": request_id,
                "before_digest": state_digest(original),
                "after_digest": state_digest(proposed),
                "modules": [module.model_dump(mode="json") for module in proposed.modules],
                "changes": changes,
                "effects": effects,
                "before_module_order": [module.id for module in original.modules],
                "proposed_module_order": [module.id for module in proposed.modules],
            }
            preview_id = tx.record_module_preview(payload, session_id=session_id)
        return {
            "preview_id": preview_id,
            "base_revision": expected_revision,
            "changes": changes,
            "effects": effects,
            "before_module_order": payload["before_module_order"],
            "proposed_module_order": payload["proposed_module_order"],
            "module_order_changed": (
                payload["before_module_order"] != payload["proposed_module_order"]
            ),
        }, proposed

    def commit_module_revision(
        self,
        book_id: str,
        preview_id: int,
        *,
        session_id: str,
        turn_id: str = "",
        request_id: str = "",
    ) -> tuple[LearningProgress, dict[str, Any]]:
        """Apply only the persisted draft; stale state rolls back instead of overwriting."""
        from deeptutor.learning.outline_revision import state_digest
        from deeptutor.learning.storage import LearningConflictError

        with self._store.transaction(book_id) as tx:
            draft = tx.module_preview(preview_id, session_id=session_id)
            replayed = draft["committed_revision"] is not None
            if not replayed:
                if draft.get("request_id") and (
                    not request_id or request_id == draft["request_id"]
                ):
                    raise ValueError(
                        "Inspect this preview in a later model round before committing it."
                    )
                expected = int(draft["base_revision"])
                if expected != tx.base_revision:
                    raise LearningConflictError(book_id, expected, tx.base_revision)
                if state_digest(tx.progress) != draft["before_digest"]:
                    raise ValueError(
                        "The outline state changed. Create and review a fresh preview."
                    )
                self._replace_module_set(
                    tx,
                    [LearningModule.model_validate(m) for m in draft["modules"]],
                    session_id=session_id,
                    turn_id=turn_id,
                )
                if state_digest(tx.progress) != draft["after_digest"]:
                    raise ValueError(
                        "The preview no longer matches the engine result. Nothing was saved."
                    )
                tx.emit(
                    "path.modules_revision_committed",
                    {"preview_id": preview_id},
                    session_id=session_id,
                    turn_id=turn_id,
                )
            receipt = {
                "preview_id": preview_id,
                "replayed": replayed,
                "applied_revision": draft["committed_revision"]
                if replayed
                else tx.base_revision + 1,
                "applied_module_order": [module["id"] for module in draft["modules"]],
            }
        return tx.progress, receipt

    def create_topic(
        self,
        book_id: str,
        *,
        name: str,
        modules: list[LearningModule],
        metadata: TopicMetadata,
        sources: list[TopicSource],
        relation_refs: dict[str, RelationRefs] | None = None,
        source_aliases: dict[str, str] | None = None,
    ) -> LearningProgress:
        """Create a confirmed topic, sources, and route in one transaction."""

        if self._store.exists(book_id):
            raise ValueError(f"Mastery topic {book_id!r} already exists")

        def create(tx):
            tx.progress.name = str(name or "").strip()[:_MAX_PATH_NAME_LEN]
            tx.progress.path_kind = metadata.path_kind
            tx.progress.sprint_deliverable = str(metadata.sprint_deliverable or "").strip()[:240]
            tx.put_topic(metadata, sources)
            applied_modules = [module.model_copy(deep=True) for module in modules]
            self._resolve_final_relations(
                applied_modules,
                modules,
                relation_refs or {},
                source_aliases or {},
                sources,
            )
            validate_objective_relations(applied_modules, sources)
            self.replace_modules(tx.progress, applied_modules)
            tx.progress.current_module_id = applied_modules[0].id if applied_modules else ""
            tx.progress.current_kp_index = 0
            tx.touch()
            tx.emit(
                "topic.created",
                {
                    "path_kind": metadata.path_kind,
                    "module_count": len(modules),
                    "knowledge_point_count": sum(
                        len(module.knowledge_points) for module in modules
                    ),
                    "source_count": len(sources),
                },
            )

        progress, _ = self._store.mutate(book_id, create, create=True)
        return progress

    def rename_path(self, book_id: str, name: str) -> LearningProgress:
        """Set (or clear) the learner-facing name of a path.

        Clearing it is meaningful, not a no-op: an empty name hands the path
        back to the derived display name, which is the only way to undo a
        rename without inventing a second "auto" flag.
        """
        cleaned = str(name or "").strip()[:_MAX_PATH_NAME_LEN]

        def rename(tx):
            if tx.progress.name == cleaned:
                return cleaned
            tx.progress.name = cleaned
            tx.touch()
            tx.emit("path.renamed", {"name": cleaned})
            return cleaned

        progress, _ = self._store.mutate(book_id, rename)
        return progress

    def record_learner_profile(
        self,
        book_id: str,
        *,
        fields: dict[str, str],
        session_id: str = "",
        turn_id: str = "",
        teaching_updates: list[dict] | None = None,
        expected_revision: int | None = None,
        learner_message: str = "",
        clear_fields: list[str] | None = None,
        clear_request: str = "",
    ) -> tuple[LearningProgress, list[str]]:
        """Merge intake answers into this goal's learner profile.

        Merge, never replace: intake is not a single moment. The first session
        asks four questions, and months later "我时间变少了" has to be able to
        change one of them without wiping the other three. Only fields the
        caller actually names are touched, so an omitted field keeps whatever
        the learner said about it before.

        Returns the progress and the names of the fields that really changed,
        so the caller can tell the learner what it recorded rather than
        claiming to have recorded everything it was handed.
        """
        cleaned = {
            key: str(value or "").strip()[:_MAX_PROFILE_FIELD_LEN]
            for key, value in fields.items()
            if key in _LEARNER_PROFILE_FIELDS and value is not None and str(value).strip()
        }
        # Optional schema placeholders are not learner-authored deletions.
        # Deletion has its own explicit, quoted, revision-fenced operation.
        if clear_fields is not None and (
            not isinstance(clear_fields, list)
            or any(
                not isinstance(key, str)
                or key not in _LEARNER_PROFILE_FIELDS
                or key == "teaching_strategy"
                for key in clear_fields
            )
        ):
            raise ValueError("clear_fields must name intake text fields")
        if clear_fields:
            if (
                not isinstance(clear_request, str)
                or not clear_request.strip()
                or clear_request not in learner_message
            ):
                raise ValueError(
                    "clear_request must be a literal quote from the current learner message"
                )
            if any(key in cleaned for key in clear_fields):
                raise ValueError("Cannot update and clear the same profile field")
            if type(expected_revision) is not int or expected_revision < 0:
                raise ValueError("clear_fields requires the current path revision")
            cleaned.update({key: "" for key in clear_fields})
        from deeptutor.learning.teaching import apply_teaching_updates, parse_teaching_updates

        updates = (
            parse_teaching_updates(teaching_updates, learner_message)
            if teaching_updates is not None
            else []
        )
        if updates and (type(expected_revision) is not int or expected_revision < 0):
            raise ValueError("teaching_updates requires the current path revision")
        if "teaching_strategy" in cleaned and cleaned["teaching_strategy"] not in {
            "probe_first",
            "teach_first",
        }:
            raise ValueError("teaching_strategy must be probe_first or teach_first")

        def record(tx):
            profile = tx.progress.learner_profile or LearnerProfile()
            teaching_fields = (
                apply_teaching_updates(
                    profile,
                    updates,
                    {kp.id for module in tx.progress.modules for kp in module.knowledge_points},
                    session_id=session_id,
                    turn_id=turn_id,
                )
                if updates
                else {}
            )
            changed = [key for key, value in cleaned.items() if getattr(profile, key) != value]
            changed.extend(teaching_fields)
            if not changed:
                return []
            if (updates or clear_fields) and tx.progress.version != expected_revision:
                from deeptutor.learning.storage import LearningConflictError

                raise LearningConflictError(book_id, expected_revision, tx.progress.version)
            updated = profile.model_copy(
                update={**cleaned, **teaching_fields, "updated_at": time.time()}
            )
            tx.progress.learner_profile = updated
            tx.touch()
            tx.emit(
                "path.learner_profile_recorded",
                {"fields": changed},
                session_id=session_id,
                turn_id=turn_id,
            )
            return changed

        return self._store.mutate(book_id, record, create=not bool(updates or clear_fields))

    def abandon_active_question(self, book_id: str) -> tuple[LearningProgress, bool]:
        """Drop the outstanding question so the path can move on.

        A posed question outranks everything in ``policy.next_objective`` and
        blocks ``register_question`` from posing another, which is what keeps
        the gate honest — but it also means a question the learner can no
        longer answer (its conversation is gone, the card was never shown)
        would stall the path with no way out short of resetting all progress.
        Abandoning is deliberately explicit rather than automatic: an
        unanswered question is normally resumable across turns, so only the
        learner can say this one is not.

        Returns the progress and whether anything was outstanding.
        """

        def abandon(tx):
            interaction = tx.active_interaction()
            abandoned = tx.abandon_active_interactions() > 0
            if tx.progress.pending_question is not None:
                tx.progress.pending_question = None
                abandoned = True
            if not abandoned:
                return False
            tx.touch()
            tx.emit(
                "interaction.abandoned",
                {"interaction_id": interaction.interaction_id if interaction else ""},
            )
            return True

        return self._store.mutate(book_id, abandon)

    def reset_path(self, book_id: str) -> LearningProgress:
        def reset(tx):
            progress = tx.progress
            progress.current_stage = LearningStage.DIAGNOSTIC
            progress.mastery_levels = {}
            progress.qualitative_mastery = {}
            progress.quiz_attempts = []
            progress.error_records = []
            progress.learning_evidence = []
            progress.repetition_states = {}
            progress.review_queue = []
            progress.learner_mastery_overrides = {}
            progress.deferred_objectives = {}
            progress.explained_objectives = {}
            progress.pending_question = None
            progress.feynman_retries = {}
            progress.feynman_explanations = {}
            progress.stage_failure_counts = {}
            progress.stage_failure_notes = {}
            progress.diagnostic = None
            progress.current_kp_index = 0
            progress.current_module_id = progress.modules[0].id if progress.modules else ""
            tx.abandon_active_interactions()
            tx.touch()
            tx.emit("path.reset", {})

        progress, _ = self._store.mutate(book_id, reset)
        return progress

    def set_learner_mastery_override(
        self,
        book_id: str,
        kp_id: str,
        *,
        mastered: bool,
        note: str = "",
    ) -> LearningProgress:
        """Set or clear an explicit learner claim without changing evidence."""

        def update(tx):
            from deeptutor.learning.policy import find_knowledge_point

            kp, _, _ = find_knowledge_point(tx.progress, kp_id)
            if kp is None:
                raise MasteryInteractionError(f"Unknown objective {kp_id!r}")
            if mastered:
                tx.progress.learner_mastery_overrides[kp_id] = LearnerMasteryOverride(
                    knowledge_point_id=kp_id,
                    note=str(note or "").strip()[:500],
                )
                tx.progress.deferred_objectives.pop(kp_id, None)
                event_type = "mastery.overridden"
            else:
                if kp_id not in tx.progress.learner_mastery_overrides:
                    return
                tx.progress.learner_mastery_overrides.pop(kp_id, None)
                event_type = "mastery.override_cleared"
            tx.touch()
            tx.emit(
                event_type,
                {"knowledge_point_id": kp_id, "mastered": bool(mastered)},
            )

        progress, _ = self._store.mutate(book_id, update)
        return progress

    def _propagate_mastery_fire_credit(
        self,
        progress: LearningProgress,
        *,
        source_kp_id: str,
        source_question_id: str,
        scheduler: SpacedRepetitionScheduler | None,
        now: float,
        session_id: str = "",
        turn_id: str = "",
        source_evidence: LearningEvidence | None = None,
    ) -> list[str]:
        """Propagate 2-hop FIRe implicit credit to mastered prerequisites in Mastery Path.

        ZPD Honesty Hard Invariant: any ``assisted_pass`` (hinted, scaffold-assisted,
        stem-echo/boilerplate, self-report, or non-independent repeat) is strictly
        blocked from emitting FIRe downward implicit credit.
        """
        if scheduler is None or progress.path_kind == "project_sprint":
            return []
        from deeptutor.learning.mastery import (
            classify_zpd_attempt,
            verification_attempt_from_event,
        )
        from deeptutor.learning.policy import find_knowledge_point, is_mastered
        from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard
        from deeptutor.services.practice.scheduler import load_study_target

        resolved_source_ev = source_evidence
        if resolved_source_ev is None:
            for ev in reversed(progress.learning_evidence):
                if ev.source == "fire_implicit":
                    continue
                if ev.knowledge_point_id == source_kp_id and (
                    not source_question_id or ev.question_id == source_question_id
                ):
                    resolved_source_ev = ev
                    break
        if resolved_source_ev is not None:
            ev_vc = (
                dict(resolved_source_ev.visual_context)
                if isinstance(resolved_source_ev.visual_context, dict)
                else {}
            )
            if (
                int(resolved_source_ev.hints_used or 0) > 0
                or ev_vc.get("independent") is False
                or bool(ev_vc.get("assisted"))
                or bool(ev_vc.get("scaffold_assisted"))
                or bool(ev_vc.get("answer_revealed"))
                or str(ev_vc.get("zpd_attempt_kind") or "").strip().lower() == "assisted_pass"
            ):
                return []
            prior_assisted_same_q = any(
                ev is not resolved_source_ev
                and ev.source != "fire_implicit"
                and ev.knowledge_point_id == source_kp_id
                and bool(source_question_id)
                and ev.question_id == source_question_id
                and (
                    int(ev.hints_used or 0) > 0
                    or bool((ev.visual_context or {}).get("assisted"))
                    or (ev.visual_context or {}).get("independent") is False
                )
                for ev in progress.learning_evidence
            )
            zpd_event: dict[str, Any] = {
                **ev_vc,
                "passed": resolved_source_ev.result == "correct",
                "is_correct": resolved_source_ev.result == "correct",
                "hints_used": int(resolved_source_ev.hints_used or 0),
                "learner_answer": str(resolved_source_ev.learner_answer or ""),
                "question_id": str(resolved_source_ev.question_id or source_question_id or ""),
                "repeated_same_item_after_assistance": (
                    bool(ev_vc.get("repeated_same_item_after_assistance")) or prior_assisted_same_q
                ),
            }
            if (
                classify_zpd_attempt(verification_attempt_from_event(zpd_event))
                != "independent_pass"
            ):
                return []

        source_kp, _, _ = find_knowledge_point(progress, source_kp_id)
        if source_kp is None:
            return []

        topic = None
        try:
            topic = self._store.get_topic(progress.book_id, progress=progress)
        except Exception:  # noqa: BLE001
            topic = None
        mat_by_source_id: dict[str, str] = {}
        if topic is not None:
            for src in getattr(topic, "sources", ()) or ():
                if getattr(src.kind, "value", str(src.kind)) in {"book", "file"}:
                    mat_id = str(getattr(src, "source_id", "") or "").strip()
                    if mat_id:
                        mat_by_source_id[src.id] = mat_id

        global_target = load_study_target(now=now)
        overview_ids = set(global_target.get("overview_only_material_ids") or ())

        def _material_allows_fire(material_ids: list[str]) -> bool:
            for mid in material_ids:
                if not mid:
                    continue
                if not enforce_paper_fsrs_guard(mid, source="fire_implicit").allowed:
                    return False
                if mid in overview_ids:
                    return False
                t_cfg = load_study_target(now=now, material_id=mid)
                if bool(t_cfg.get("overview_only_no_debt")):
                    return False
            return True

        src_mats = [
            mat_by_source_id[sid] for sid in source_kp.topic_source_ids if sid in mat_by_source_id
        ]
        if not src_mats:
            src_mats = list(mat_by_source_id.values())
        if not _material_allows_fire(src_mats):
            return []

        kp_by_id: dict[str, KnowledgePoint] = {}
        kp_by_atlas: dict[str, KnowledgePoint] = {}
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                kp_by_id[kp.id] = kp
                if kp.atlas_kc_id:
                    kp_by_atlas[kp.atlas_kc_id] = kp

        def _direct_prereqs(node: KnowledgePoint) -> list[KnowledgePoint]:
            seen: set[str] = set()
            out: list[KnowledgePoint] = []
            for pid in (*(node.prerequisite_ids or ()), *(node.atlas_prerequisite_ids or ())):
                target = kp_by_id.get(pid) or kp_by_atlas.get(pid)
                if target is not None and target.id != node.id and target.id not in seen:
                    seen.add(target.id)
                    out.append(target)
            return out

        weights_by_kp: dict[str, tuple[float, int]] = {}
        for p1 in _direct_prereqs(source_kp):
            w_prev, h_prev = weights_by_kp.get(p1.id, (0.0, 99))
            weights_by_kp[p1.id] = (w_prev + 0.40, min(h_prev, 1))
            for p2 in _direct_prereqs(p1):
                if p2.id == source_kp.id or p2.id == p1.id:
                    continue
                w2_prev, h2_prev = weights_by_kp.get(p2.id, (0.0, 99))
                weights_by_kp[p2.id] = (w2_prev + 0.15, min(h2_prev, 2))

        credited_ids: list[str] = []
        for kp_id, (raw_w, min_hop) in weights_by_kp.items():
            w_eff = round(min(0.60, raw_w), 6)
            if w_eff <= 0.0:
                continue
            kp_u = kp_by_id.get(kp_id)
            if kp_u is None or not is_mastered(progress, kp_u):
                continue
            if int(progress.review_decay_warnings.get(kp_id, 0) or 0) >= 2:
                continue
            state = progress.repetition_states.get(kp_id)
            if state is None or state.scheduled_after_failure:
                continue
            if state.review_count < 1 and state.last_review_at is None:
                continue

            # Math Academy FIRe `speed < 1` circuit breaker: drop implicit credit for
            # high-difficulty / high-forgetting-risk prerequisites to force explicit review.
            blocked, _block_reason, _speed_proxy = should_block_fire_implicit_credit(
                state,
                progress,
                kp_id,
                scheduler,
                now=now,
            )
            if blocked:
                continue

            tgt_mats = [
                mat_by_source_id[sid] for sid in kp_u.topic_source_ids if sid in mat_by_source_id
            ]
            if not _material_allows_fire(tgt_mats):
                continue

            try:
                from deeptutor.services.practice.experiments import is_treatment_active

                if not is_treatment_active("exp_fire_credit", kp_u.atlas_kc_id or kp_u.id):
                    continue
            except Exception:  # noqa: BLE001
                pass

            fire_ev = LearningEvidence(
                evidence_id=f"fire_{source_question_id}_{kp_id}_{int(now * 1000)}",
                question_id=source_question_id,
                knowledge_point_id=kp_id,
                timestamp=now,
                source="fire_implicit",
                assessment_type="review",
                result="correct",
                quality=1.0,
                fire_source_question_id=source_question_id,
                fire_source_kp_id=source_kp_id,
                fire_gamma=w_eff,
                fire_hop=min_hop,
                session_id=session_id,
                turn_id=turn_id,
            )
            prev_ts = state.last_fire_credit_at
            scheduler.schedule_review(state, kp_u.type, fire_ev, now=now)
            if state.last_fire_credit_at == now and state.last_fire_credit_at != prev_ts:
                progress.learning_evidence.append(fire_ev)
                credited_ids.append(kp_id)

        if credited_ids:
            progress.review_queue = scheduler.build_review_queue(progress, now=now)
        return credited_ids

    def _propagate_mastery_fire_penalty(
        self,
        progress: LearningProgress,
        *,
        source_kp_id: str,
        source_question_id: str,
        scheduler: SpacedRepetitionScheduler | None,
        now: float,
        session_id: str = "",
        turn_id: str = "",
    ) -> list[str]:
        """Propagate conservative bounded FIRe Penalty Trickle-Up on prerequisite failure.

        Enforces strict anti-cycle (origin exclusion + depth <= 2), anti-avalanche
        (bounded w_eff <= 0.30, 24h per-node cooldown, no recursive secondary propagation),
        anti-friendly-fire (high-stability shield & decay_warning capped at amber=1 without
        revoking assessed mastery), and explicit cumulative stability floor invariants.
        """
        if scheduler is None or progress.path_kind == "project_sprint":
            return []
        from deeptutor.learning.policy import find_knowledge_point, is_kp_folded
        from deeptutor.learning.scheduler import (
            FIRE_PENALTY_HOP1_WEIGHT,
            FIRE_PENALTY_HOP2_WEIGHT,
            FIRE_PENALTY_MAX_WEIGHT,
        )
        from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard
        from deeptutor.services.practice.scheduler import load_study_target

        source_kp, _, _ = find_knowledge_point(progress, source_kp_id)
        if source_kp is None:
            return []

        topic = None
        try:
            topic = self._store.get_topic(progress.book_id, progress=progress)
        except Exception:  # noqa: BLE001
            topic = None
        mat_by_source_id: dict[str, str] = {}
        if topic is not None:
            for src in getattr(topic, "sources", ()) or ():
                if getattr(src.kind, "value", str(src.kind)) in {"book", "file"}:
                    mat_id = str(getattr(src, "source_id", "") or "").strip()
                    if mat_id:
                        mat_by_source_id[src.id] = mat_id

        global_target = load_study_target(now=now)
        overview_ids = set(global_target.get("overview_only_material_ids") or ())

        def _material_allows_fire(material_ids: list[str]) -> bool:
            for mid in material_ids:
                if not mid:
                    continue
                if not enforce_paper_fsrs_guard(mid, source="fire_implicit").allowed:
                    return False
                if mid in overview_ids:
                    return False
                t_cfg = load_study_target(now=now, material_id=mid)
                if bool(t_cfg.get("overview_only_no_debt")):
                    return False
            return True

        src_mats = [
            mat_by_source_id[sid] for sid in source_kp.topic_source_ids if sid in mat_by_source_id
        ]
        if not src_mats:
            src_mats = list(mat_by_source_id.values())
        if not _material_allows_fire(src_mats):
            return []

        kp_by_id: dict[str, KnowledgePoint] = {}
        kp_by_atlas: dict[str, KnowledgePoint] = {}
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                kp_by_id[kp.id] = kp
                if kp.atlas_kc_id:
                    kp_by_atlas[kp.atlas_kc_id] = kp

        # Reverse index: prereq_id -> direct higher-order dependent KPs (self-loops stripped).
        dependents_by_id: dict[str, list[KnowledgePoint]] = {}
        dep_seen_edges: set[tuple[str, str]] = set()
        for kp in kp_by_id.values():
            for pid in (*(kp.prerequisite_ids or ()), *(kp.atlas_prerequisite_ids or ())):
                prereq_kp = kp_by_id.get(pid) or kp_by_atlas.get(pid)
                if prereq_kp is None or prereq_kp.id == kp.id:
                    continue
                edge_key = (prereq_kp.id, kp.id)
                if edge_key not in dep_seen_edges:
                    dep_seen_edges.add(edge_key)
                    dependents_by_id.setdefault(prereq_kp.id, []).append(kp)

        # Strict 2-hop bounded BFS; origin is excluded so cycles & pseudo-cycles strictly terminate.
        weights_by_kp: dict[str, tuple[float, int]] = {}
        for d1 in dependents_by_id.get(source_kp.id, ()):
            if d1.id == source_kp.id:
                continue
            w_prev, h_prev = weights_by_kp.get(d1.id, (0.0, 99))
            weights_by_kp[d1.id] = (w_prev + FIRE_PENALTY_HOP1_WEIGHT, min(h_prev, 1))
            for d2 in dependents_by_id.get(d1.id, ()):
                if d2.id == source_kp.id or d2.id == d1.id:
                    continue
                w2_prev, h2_prev = weights_by_kp.get(d2.id, (0.0, 99))
                weights_by_kp[d2.id] = (w2_prev + FIRE_PENALTY_HOP2_WEIGHT, min(h2_prev, 2))

        if not weights_by_kp:
            return []

        last_explicit_pass_by_kp: dict[str, float] = {}
        for ev in progress.learning_evidence:
            if ev.source != "fire_implicit" and ev.result == "correct":
                prev_pass = last_explicit_pass_by_kp.get(ev.knowledge_point_id)
                if prev_pass is None or float(ev.timestamp) > prev_pass:
                    last_explicit_pass_by_kp[ev.knowledge_point_id] = float(ev.timestamp)

        last_penalty_by_kp: dict[str, float] = {}
        prior_fire_warn_kps: set[str] = set()
        for ev in progress.learning_evidence:
            if ev.source == "fire_implicit" and (
                ev.result == "incorrect" or float(getattr(ev, "fire_gamma", 0.0) or 0.0) < 0.0
            ):
                prev_ts = last_penalty_by_kp.get(ev.knowledge_point_id)
                if prev_ts is None or float(ev.timestamp) > prev_ts:
                    last_penalty_by_kp[ev.knowledge_point_id] = float(ev.timestamp)
                if bool((ev.visual_context or {}).get("raised_decay_warning")) and float(
                    ev.timestamp
                ) > last_explicit_pass_by_kp.get(ev.knowledge_point_id, float("-inf")):
                    prior_fire_warn_kps.add(ev.knowledge_point_id)

        penalized_ids: list[str] = []
        for kp_id, (raw_w, min_hop) in weights_by_kp.items():
            w_pen = round(min(FIRE_PENALTY_MAX_WEIGHT, raw_w), 6)
            if w_pen <= 0.0:
                continue
            kp_u = kp_by_id.get(kp_id)
            if kp_u is None or is_kp_folded(progress, kp_id):
                continue
            state = progress.repetition_states.get(kp_id)
            if state is None or int(state.review_count or 0) < 1:
                continue

            tgt_mats = [
                mat_by_source_id[sid] for sid in kp_u.topic_source_ids if sid in mat_by_source_id
            ]
            if not _material_allows_fire(tgt_mats):
                continue

            existing_warn = int(progress.review_decay_warnings.get(kp_id, 0) or 0)
            owns_amber_warning = existing_warn == 0 or (
                existing_warn == 1 and kp_id in prior_fire_warn_kps
            )
            penalty_ev = LearningEvidence(
                evidence_id=f"fire_pen_{source_question_id}_{kp_id}_{int(now * 1000)}",
                question_id=source_question_id,
                knowledge_point_id=kp_id,
                timestamp=now,
                source="fire_implicit",
                assessment_type="review",
                result="incorrect",
                quality=0.0,
                fire_source_question_id=source_question_id,
                fire_source_kp_id=source_kp_id,
                fire_gamma=-w_pen,
                fire_hop=min_hop,
                session_id=session_id,
                turn_id=turn_id,
                visual_context={
                    "fire_direction": "penalty_trickle_up",
                    "raised_decay_warning": owns_amber_warning,
                },
            )
            prev_s = float(state.stability)
            prev_due = float(state.next_review_at)
            scheduler.apply_fire_penalty(
                state,
                kp_u.type,
                penalty_ev,
                now=now,
                last_fire_penalty_at=last_penalty_by_kp.get(kp_id),
            )
            if state.stability < prev_s - 1e-6 or state.next_review_at < prev_due - 1e-6:
                if existing_warn == 0:
                    # Raise advisory amber decay warning (=1) without ever revoking mastery (>=2).
                    progress.review_decay_warnings[kp_id] = 1
                if owns_amber_warning:
                    prior_fire_warn_kps.add(kp_id)
                progress.learning_evidence.append(penalty_ev)
                last_penalty_by_kp[kp_id] = float(now)
                penalized_ids.append(kp_id)

        if penalized_ids:
            progress.review_queue = scheduler.build_review_queue(progress, now=now)
        return penalized_ids

    def pop_detour(
        self,
        book_id: str,
        *,
        scope: Literal["top", "all"] = "top",
    ) -> tuple[LearningProgress, list[DetourFrame]]:
        """One-click pop of the prerequisite detour stack with 24h cooldown."""

        def _do_pop(tx):
            popped = pop_detour_frame(
                tx.progress,
                scope=scope,
                defer_cooldown=True,
                completed=False,
            )
            if popped:
                tx.touch()
                tx.emit(
                    "detour.popped",
                    {
                        "scope": scope,
                        "popped": [f.model_dump(mode="json") for f in popped],
                    },
                )
            return popped

        return self._store.mutate(book_id, _do_pop)

    def _recompute_objective_state(
        self,
        progress: LearningProgress,
        kp_id: str,
        scheduler: SpacedRepetitionScheduler | None,
    ) -> None:
        if not kp_id:
            return
        self.update_mastery(progress, kp_id, self.calculate_mastery(progress, kp_id))
        if scheduler is None or progress.path_kind == "project_sprint":
            return
        kp_type = progress.knowledge_types.get(kp_id)
        attempts = [
            attempt
            for attempt in progress.quiz_attempts
            if attempt.knowledge_point_id == kp_id and not attempt.voided
        ]
        events = [
            event for event in progress.learning_evidence if event.knowledge_point_id == kp_id
        ]
        if kp_type is None or (not attempts and not events):
            tout = progress.placement_test_outs.get(kp_id)
            if (
                tout is not None
                and normalize_template_quality(getattr(tout, "template_quality", "dedicated"))
                == "dedicated_verified"
                and kp_type is not None
            ):
                anchor_ts = float(tout.tested_at or time.time())
                st = scheduler.get_initial_state(
                    kp_type,
                    now=anchor_ts,
                    desired_retention=progress.desired_retention,
                )
                spot_days = 3.0 if tout.mode == "probed_direct" else 2.0
                st.next_review_at = anchor_ts + spot_days * 86400.0
                progress.repetition_states[kp_id] = st
            else:
                if (
                    tout is not None
                    and normalize_template_quality(getattr(tout, "template_quality", "dedicated"))
                    != "dedicated_verified"
                ):
                    progress.placement_test_outs.pop(kp_id, None)
                progress.repetition_states.pop(kp_id, None)
        elif events:
            progress.repetition_states[kp_id] = scheduler.replay(
                kp_type,
                # Live transitions follow durable append order. A linked
                # assessment can arrive after a newer one with an older source
                # timestamp; sorting it here would make repair diverge (#1541).
                events,
                desired_retention=progress.desired_retention,
            )
        else:
            synthesized = [
                LearningEvidence(
                    question_id=attempt.question_id,
                    knowledge_point_id=kp_id,
                    timestamp=attempt.timestamp,
                    assessment_type="quiz",
                    result="correct" if attempt.is_correct else "incorrect",
                    quality=1.0 if attempt.is_correct else 0.0,
                    attempt_count=index,
                )
                for index, attempt in enumerate(
                    sorted(attempts, key=lambda item: item.timestamp),
                    start=1,
                )
            ]
            progress.repetition_states[kp_id] = scheduler.replay(
                kp_type, synthesized, desired_retention=progress.desired_retention
            )
        progress.review_queue = scheduler.build_review_queue(progress)

    def repair_question(
        self,
        book_id: str,
        question_id: str = "",
        *,
        action: str,
        expected_answer: str = "",
        reason: str = "",
        scheduler: SpacedRepetitionScheduler | None = None,
        session_id: str = "",
        turn_id: str = "",
        _assessment: dict | None = None,
    ) -> tuple[LearningProgress, dict]:
        """Void or re-key one question and rebuild that objective's evidence."""

        action_name = str(action or "").strip().lower()
        if action_name not in {"void", "correct"}:
            raise MasteryInteractionError("action must be 'void' or 'correct'")
        note = str(reason or "").strip()[:500]
        if not note:
            raise MasteryInteractionError("A reason is required so the repair can be audited")
        if action_name == "correct" and not str(expected_answer or "").strip():
            raise MasteryInteractionError("correcting a question requires the new expected_answer")

        def repair(tx):
            requested_id = str(question_id or "").strip()
            interaction = tx.get_interaction(requested_id) if requested_id else None
            if interaction is None and not requested_id:
                interaction = tx.active_interaction()
            pending = tx.progress.pending_question
            if interaction is not None:
                resolved_id = interaction.interaction_id
            elif requested_id:
                resolved_id = requested_id
            elif pending is not None:
                resolved_id = pending.question_id
            else:
                latest = next(
                    (
                        attempt.question_id
                        for attempt in reversed(tx.progress.quiz_attempts)
                        if not attempt.voided
                    ),
                    "",
                )
                resolved_id = latest
            if not resolved_id:
                raise NoPendingInteractionError("No question is available to repair")
            if interaction is None:
                interaction = tx.get_interaction(resolved_id)
            if pending is not None and pending.question_id != resolved_id:
                pending = None
            elif (
                pending is None
                and tx.progress.pending_question is not None
                and tx.progress.pending_question.question_id == resolved_id
            ):
                pending = tx.progress.pending_question

            attempts = [
                attempt
                for attempt in tx.progress.quiz_attempts
                if attempt.question_id == resolved_id
            ]
            question = interaction.question if interaction is not None else pending
            original_expected = question.expected_answer if question is not None else ""
            previous_result = dict(interaction.result) if interaction else {}
            if (
                action_name == "correct"
                and previous_result.get("confidence") is not None
                and not _assessment
            ):
                raise MasteryInteractionError(
                    "A semantic verdict requires semantic re-evaluation; use repair_question_semantic."
                )
            if _assessment:
                from deeptutor.learning.lesson_evidence import LessonUnavailable
                from deeptutor.learning.semantic_assessment import fingerprint, validate_question

                if (
                    interaction is None
                    or fingerprint(interaction.model_dump()) != _assessment["state"]
                    or _objective_fingerprint_or_detour(tx.progress, question.knowledge_point_id)
                    != _assessment["objective"]
                ):
                    raise MasteryInteractionError(
                        "Question or answer changed during correction; retry."
                    )
                question = _assessment["question"].model_copy(deep=True)
                if not question.knowledge_point_id.startswith("detour:"):
                    try:
                        validate_question(self._store, tx.progress, question)
                    except LessonUnavailable as exc:
                        raise MasteryInteractionError(str(exc)) from exc
                interaction.question = question
            if question is not None and question.questions:
                raise MasteryInteractionError(
                    "A group has no aggregate answer key; review or challenge an individual child question_id"
                )
            kp_id = (question.knowledge_point_id if question is not None else "") or (
                attempts[0].knowledge_point_id if attempts else ""
            )
            module_id = (question.module_id if question is not None else "") or (
                attempts[0].module_id if attempts else ""
            )
            question_type = question.question_type if question is not None else "short"
            previous_expected = original_expected
            previous_is_correct = attempts[0].is_correct if attempts else None
            if action_name == "correct" and question is not None and question.visual_context:
                from deeptutor.learning.visual_practice import prepare_visual

                candidate_answer = str(expected_answer or question.expected_answer)
                if not question.visual_context.get("pixels_inspected"):
                    raise MasteryInteractionError(
                        "This visual practice had no verified pixel inspection. Void it and pose a supported replacement; a challenge cannot create mastery evidence."
                    )
                try:
                    corrected_visual, corrected_aliases = prepare_visual(
                        {
                            **question.visual_context,
                            "accepted_answers": [],
                            "key_status": "verified",
                        },
                        expected_answer=candidate_answer,
                        options=question.choice_map,
                    )
                except (OSError, ValueError, TypeError) as exc:
                    raise MasteryInteractionError(
                        "Visual correction lacks current source support; void the assessment and pose a supported replacement."
                    ) from exc
                if corrected_visual["key_status"] != "verified":
                    raise MasteryInteractionError(
                        "Visual correction lacks a source-supported key; void the assessment instead of granting unsupported mastery."
                    )
                question.accepted_answers = corrected_aliases
                question.visual_context = corrected_visual
            user_answer = (interaction.user_answer if interaction is not None else "") or (
                str(attempts[0].user_answer or "") if attempts else ""
            )

            repaired_correct: bool | None = previous_is_correct
            new_expected = previous_expected
            if action_name == "void":
                for attempt in attempts:
                    attempt.voided = True
                    attempt.void_reason = note
                tx.progress.error_records = [
                    record
                    for record in tx.progress.error_records
                    if record.question_id != resolved_id
                ]
                if pending is not None:
                    tx.progress.pending_question = None
                active = tx.active_interaction()
                if active is not None and active.interaction_id == resolved_id:
                    tx.abandon_active_interactions()
                elif interaction is not None and interaction.status != InteractionStatus.ABANDONED:
                    interaction.result = {
                        **dict(interaction.result or {}),
                        "voided": True,
                        "reason": note,
                    }
                    tx.put_interaction(interaction)
                _drop_quiz_evidence_for_attempts(tx.progress, attempts)
                repaired_correct = None
            else:
                new_expected = str(expected_answer or "").strip()
                from deeptutor.learning.lesson_evidence import LessonUnavailable, validate_evidence

                try:
                    if kp_id.startswith("detour:"):
                        pass
                    elif _assessment:
                        validate_question(self._store, tx.progress, question)
                    else:
                        validate_evidence(
                            self._store,
                            tx.progress,
                            kp_id,
                            question.source_evidence if question else {},
                        )
                except LessonUnavailable as exc:
                    raise MasteryInteractionError(str(exc)) from exc
                if question is not None:
                    question.expected_answer = new_expected
                if interaction is not None:
                    interaction.question.expected_answer = new_expected
                if (
                    tx.progress.pending_question is not None
                    and tx.progress.pending_question.question_id == resolved_id
                ):
                    tx.progress.pending_question.expected_answer = new_expected
                if attempts:
                    for attempt in attempts:
                        if attempt.voided:
                            continue
                        receipt = _assessment.get("receipt") if _assessment else None
                        is_correct = (
                            receipt["result"] == "correct"
                            if receipt
                            else bool(new_expected)
                            and _call_grade_answer(
                                str(attempt.user_answer or ""),
                                new_expected,
                                question_type,
                                subject_id=_resolve_subject_id_for_progress(tx.progress, kp_id),
                            )
                        )
                        attempt.is_correct = is_correct
                        attempt.result = (
                            receipt["result"]
                            if receipt
                            else ("correct" if is_correct else "incorrect")
                        )
                        attempt.error_type = (
                            None
                            if is_correct or attempt.result == "partial"
                            else classify_error(str(attempt.user_answer or ""))
                        )
                        repaired_correct = is_correct
                        if is_correct:
                            for record in tx.progress.error_records:
                                if record.question_id == resolved_id:
                                    record.status = "graduated"
                        elif attempt.result == "partial":
                            tx.progress.error_records = [
                                record
                                for record in tx.progress.error_records
                                if record.question_id != resolved_id
                            ]
                        elif not any(
                            record.question_id == resolved_id
                            for record in tx.progress.error_records
                        ):
                            tx.progress.error_records.append(
                                ErrorRecord(
                                    id=uuid.uuid4().hex,
                                    question_id=resolved_id,
                                    knowledge_point_id=kp_id,
                                    module_id=module_id,
                                    error_type=attempt.error_type
                                    or classify_error(str(attempt.user_answer or "")),
                                    status="active",
                                )
                            )
                if interaction is not None:
                    repair_receipt = (_assessment or {}).get("receipt") or {
                        "result": "correct" if repaired_correct else "incorrect",
                        "final": True,
                        "needs_clarification": False,
                        "feedback": note,
                        "confidence": None,
                    }
                    if _assessment and _assessment.get("receipt"):
                        repaired_correct = repair_receipt["is_correct"]
                    interaction.result = {
                        **dict(interaction.result or {}),
                        "is_correct": repaired_correct,
                        "corrected": True,
                        "reason": note,
                        **repair_receipt,
                    }
                    tx.put_interaction(interaction)
                _update_quiz_evidence_for_attempts(
                    tx.progress,
                    [attempt for attempt in attempts if not attempt.voided],
                )

            self._recompute_objective_state(tx.progress, kp_id, scheduler)
            repaired_result_str = (
                (interaction.result or {}).get("result")
                if interaction is not None and isinstance(interaction.result, dict)
                else None
            )
            verdict_changed = previous_is_correct != repaired_correct or (
                previous_result.get("result") == "incorrect" and repaired_result_str == "partial"
            )
            if action_name == "void" or (
                action_name == "correct"
                and (
                    verdict_changed
                    or (previous_is_correct is None and repaired_correct is not True)
                )
            ):
                affected_fire_kps = _revoke_fire_evidence_for_question(tx.progress, resolved_id)
                for fire_kp_id in affected_fire_kps:
                    self._recompute_objective_state(tx.progress, fire_kp_id, scheduler)
            if interaction is not None and interaction.result.get("group_question_id"):
                self._refresh_group_result(tx, interaction)
            tx.touch()
            tx.emit(
                "assessment.voided" if action_name == "void" else "assessment.corrected",
                {
                    "question_id": resolved_id,
                    "knowledge_point_id": kp_id,
                    "reason": note,
                    "previous_expected": previous_expected,
                    "expected_answer": new_expected,
                    "previous_is_correct": previous_is_correct,
                    "previous_result": previous_result,
                    "learner_answer": user_answer,
                    "is_correct": repaired_correct,
                },
                session_id=session_id or (interaction.session_id if interaction else ""),
                turn_id=turn_id or (interaction.turn_id if interaction else ""),
            )
            return {
                "action": action_name,
                "question_id": resolved_id,
                "knowledge_point_id": kp_id,
                "module_id": module_id,
                "reason": note,
                "previous_expected": previous_expected,
                "expected_answer": new_expected,
                "previous_is_correct": previous_is_correct,
                "is_correct": repaired_correct,
                "result": interaction.result.get("result", "") if interaction else "",
                "feedback": interaction.result.get("feedback", "") if interaction else "",
                "user_answer": user_answer,
                "question_type": question_type,
                "prompt": question.prompt if question is not None else "",
                "options": question.choice_map if question is not None else {},
                "explanation": question.explanation if question is not None else "",
                "difficulty": question.difficulty if question is not None else "",
                "session_id": session_id or (interaction.session_id if interaction else ""),
                "turn_id": turn_id or (interaction.turn_id if interaction else ""),
            }

        progress, details = self._store.mutate(book_id, repair)
        from deeptutor.services.cognition.repairs import reconcile_mastery_repair
        from deeptutor.services.session.sqlite_store import get_sqlite_session_store

        reconcile_mastery_repair(
            get_sqlite_session_store().db_path, path_id=book_id, details=details
        )
        return progress, details

    @staticmethod
    def _group_leaf_result(stored: MasteryInteraction) -> dict:
        """Project a committed leaf, including later repairs, without regrading."""
        from deeptutor.learning.question_card import build_grade_result

        correct = None if stored.result.get("voided") else stored.result.get("is_correct")
        result = build_grade_result(
            question_id=stored.interaction_id,
            is_correct=bool(correct),
            learner_answer=stored.user_answer,
            correct_label=stored.question.expected_answer if correct is not None else "",
            choice_options=stored.question.choice_map,
            explanation=stored.question.explanation
            if correct is not None
            else str(stored.result.get("reason") or stored.result.get("diagnosis") or ""),
            result="ungraded" if correct is None else "",
            independent=stored.result.get("independent", _question_independent(stored.question)),
        )
        result.update(
            {"is_correct": correct, "knowledge_point_id": stored.question.knowledge_point_id}
        )
        result.update(
            {
                key: stored.result[key]
                for key in ("result", "final", "needs_clarification", "feedback", "confidence")
                if key in stored.result
            }
        )
        if stored.result.get("diagnosis"):
            result["diagnosis"] = stored.result["diagnosis"]
        return result

    def _refresh_group_result(self, tx, leaf: MasteryInteraction) -> None:
        """Keep a complete or partial parent consistent after a native leaf repair."""
        parent = tx.get_interaction(leaf.result["group_question_id"])
        if parent is None:
            return
        results = []
        questions = []
        for question in parent.question.questions:
            stored = tx.get_interaction(question.question_id)
            if stored is None or stored.result.get("group_question_id") != parent.interaction_id:
                questions.append(question)
                continue
            questions.append(stored.question)
            results.append(self._group_leaf_result(stored))
        parent.question.questions = questions
        parent.result = self._group_result(parent.question, results)
        if (
            tx.progress.pending_question is not None
            and tx.progress.pending_question.question_id == parent.interaction_id
        ):
            tx.progress.pending_question = parent.question
        tx.put_interaction(parent)

    def defer_objective(
        self,
        book_id: str,
        kp_id: str = "",
        *,
        note: str = "",
        session_id: str = "",
        turn_id: str = "",
    ) -> tuple[LearningProgress, dict]:
        """Skip this objective for now without recording mastery."""

        def defer(tx):
            from deeptutor.learning.policy import (
                is_mastered,
                next_objective,
                resolve_active_objective,
            )

            target_id = str(kp_id or "").strip()
            if not target_id:
                pending = tx.progress.pending_question
                if pending is not None:
                    target_id = pending.knowledge_point_id
                else:
                    target_id = next_objective(tx.progress).knowledge_point_id
            kp, _, _ = resolve_active_objective(tx.progress, target_id)
            if kp is None:
                raise MasteryInteractionError(f"Unknown objective {target_id!r}")
            if is_mastered(tx.progress, kp):
                raise MasteryInteractionError(
                    f"{kp.name!r} is already mastered, so there is nothing to defer"
                )
            abandoned = False
            pending = tx.progress.pending_question
            if pending is not None and any(
                q.knowledge_point_id == target_id for q in pending.questions or [pending]
            ):
                tx.progress.pending_question = None
                abandoned = True
            active = tx.active_interaction()
            if active is not None and any(
                q.knowledge_point_id == target_id
                for q in active.question.questions or [active.question]
            ):
                tx.abandon_active_interactions()
                abandoned = True
            if target_id.startswith("detour:"):
                pop_detour_frame(tx.progress, scope="top", defer_cooldown=True, completed=False)
            else:
                tx.progress.deferred_objectives[target_id] = DeferredObjective(
                    knowledge_point_id=target_id,
                    note=str(note or "").strip()[:500],
                )
            tx.touch()
            tx.emit(
                "objective.deferred",
                {
                    "knowledge_point_id": target_id,
                    "note": str(note or "").strip()[:500],
                    "abandoned_question": abandoned,
                },
                session_id=session_id,
                turn_id=turn_id,
            )
            return {"knowledge_point_id": target_id, "abandoned_question": abandoned}

        return self._store.mutate(book_id, defer)

    def record_qualitative(
        self,
        progress: LearningProgress,
        kp_id: str,
        *,
        passed: bool,
        evidence: str = "",
        scheduler: SpacedRepetitionScheduler | None = None,
        independent: bool = True,
        unprompted_recall: bool = True,
        after_direct_explanation: bool | None = None,
        angle: str = "canonical",
        hints_used: int = 0,
        enforce_dual_verification: bool = False,
    ) -> None:
        """Record the qualitative (CONCEPT / DESIGN) gate outcome.

        The boolean is the gate of record; ``mastery_levels`` is nudged only so
        the map's colour matches the gate (full on pass, capped on fail).

        Every assessment applies the same retention transition that evidence
        replay uses. This keeps the persisted state reproducible and lets an
        initial failure schedule the prompt repair it demonstrably needs.
        """
        self.record_qualitative_in_memory(
            progress,
            kp_id,
            passed=passed,
            evidence=evidence,
            scheduler=scheduler,
            independent=independent,
            unprompted_recall=unprompted_recall,
            after_direct_explanation=after_direct_explanation,
            angle=angle,
            hints_used=hints_used,
            enforce_dual_verification=enforce_dual_verification,
        )
        self.save(progress)

    def record_qualitative_for_path(
        self,
        book_id: str,
        kp_id: str,
        *,
        passed: bool,
        evidence: str = "",
        scheduler: SpacedRepetitionScheduler | None = None,
        session_id: str = "",
        turn_id: str = "",
        _assessment: dict | None = None,
        independent: bool = True,
        unprompted_recall: bool = True,
        after_direct_explanation: bool | None = None,
        angle: str = "canonical",
        hints_used: int = 0,
        enforce_dual_verification: bool = False,
    ) -> LearningProgress:
        def record(tx):
            from deeptutor.learning.policy import QUALITATIVE_TYPES, resolve_active_objective

            kp, _, _ = resolve_active_objective(tx.progress, kp_id)
            if kp is None:
                raise MasteryInteractionError(
                    f"Unknown objective {kp_id!r}; refresh mastery_status"
                )
            if kp.type not in QUALITATIVE_TYPES:
                raise MasteryInteractionError(
                    f"Objective {kp.name!r} must be graded with mastery_quiz + mastery_grade"
                )
            from deeptutor.learning.lesson_evidence import (
                LessonUnavailable,
                assessment_evidence,
                validate_evidence,
            )

            if not kp_id.startswith("detour:"):
                try:
                    packet = assessment_evidence(tx.progress, kp_id)
                    validate_evidence(self._store, tx.progress, kp_id, packet)
                    if _assessment:
                        from deeptutor.learning.lesson_evidence import objective_fingerprint
                        from deeptutor.learning.semantic_assessment import fingerprint

                        if (
                            objective_fingerprint(tx.progress, kp_id) != _assessment["objective"]
                            or fingerprint(packet) != _assessment["source"]
                        ):
                            raise MasteryInteractionError(
                                "Objective or source changed during assessment; retry."
                            )
                except LessonUnavailable as exc:
                    raise MasteryInteractionError(str(exc)) from exc
            applied = self.record_qualitative_in_memory(
                tx.progress,
                kp_id,
                passed=passed,
                evidence=evidence,
                scheduler=scheduler,
                session_id=session_id,
                turn_id=turn_id,
                verdict=_assessment["receipt"] if _assessment else None,
                independent=independent,
                unprompted_recall=unprompted_recall,
                after_direct_explanation=after_direct_explanation,
                angle=angle,
                hints_used=hints_used,
                enforce_dual_verification=enforce_dual_verification,
            )
            if not applied:
                return
            tx.touch()
            tx.emit(
                "mastery.assessed",
                {
                    "knowledge_point_id": kp_id,
                    "passed": bool(tx.progress.qualitative_mastery.get(kp_id, False)),
                },
                session_id=session_id,
                turn_id=turn_id,
            )
            if tx.progress.learning_evidence:
                latest = tx.progress.learning_evidence[-1]
                if latest.knowledge_point_id == kp_id:
                    tx.emit(
                        "evidence.recorded",
                        {
                            "knowledge_point_id": latest.knowledge_point_id,
                            "assessment_type": latest.assessment_type,
                            "result": latest.result,
                            "quality": latest.quality,
                        },
                        session_id=session_id,
                        turn_id=turn_id,
                    )

        progress, _ = self._store.mutate(book_id, record)
        return progress

    @staticmethod
    def record_qualitative_in_memory(
        progress: LearningProgress,
        kp_id: str,
        *,
        passed: bool,
        evidence: str = "",
        scheduler: SpacedRepetitionScheduler | None = None,
        session_id: str = "",
        turn_id: str = "",
        verdict: dict | None = None,
        independent: bool = True,
        unprompted_recall: bool = True,
        after_direct_explanation: bool | None = None,
        angle: str = "canonical",
        hints_used: int = 0,
        enforce_dual_verification: bool = False,
    ) -> bool:
        evidence_id = ""
        if session_id or turn_id:
            evidence_id = uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"deeptutor:qualitative:{session_id}:{turn_id}:{kp_id}",
            ).hex
            if any(item.evidence_id == evidence_id for item in progress.learning_evidence):
                return False

        cur_hints = max(int(hints_used or 0), int((verdict or {}).get("hints_used") or 0))
        cur_independent = (
            bool(independent) and bool((verdict or {}).get("independent", True)) and cur_hints == 0
        )
        cur_unprompted = bool(unprompted_recall) and bool(
            (verdict or {}).get("unprompted_recall", True)
        )
        explained_rec = progress.explained_objectives.get(kp_id)
        has_explained = bool(explained_rec)
        if after_direct_explanation is not None:
            cur_after_direct = bool(after_direct_explanation)
        elif verdict and "after_direct_explanation" in verdict:
            cur_after_direct = bool(verdict["after_direct_explanation"])
        else:
            cur_after_direct = has_explained
        cur_angle = str((verdict or {}).get("angle") or angle or "canonical").strip() or "canonical"
        explained_angle = str((explained_rec or {}).get("angle") or "canonical")

        attempts: list[VerificationAttempt] = []
        for ev in progress.learning_evidence:
            if ev.knowledge_point_id != kp_id or ev.assessment_type != "qualitative":
                continue
            vc = ev.visual_context or {}
            ev_passed: bool | float = (
                1.0 if ev.result == "correct" else (ev.quality if ev.quality is not None else 0.0)
            )
            attempts.append(
                VerificationAttempt(
                    passed=ev_passed,
                    independent=not bool(ev.hints_used) and bool(vc.get("independent", True)),
                    unprompted_recall=bool(vc.get("unprompted_recall", True)),
                    after_direct_explanation=bool(vc.get("after_direct_explanation", False)),
                    angle=str(vc.get("angle") or "canonical"),
                )
            )
        cur_passed_val: bool | float = (
            1.0
            if passed
            else (
                {"correct": 1.0, "partial": 0.5, "incorrect": 0.0}[verdict["result"]]
                if verdict and verdict.get("result") in {"correct", "partial", "incorrect"}
                else 0.0
            )
        )
        attempts.append(
            VerificationAttempt(
                passed=cur_passed_val,
                independent=cur_independent,
                unprompted_recall=cur_unprompted,
                after_direct_explanation=cur_after_direct,
                angle=cur_angle,
            )
        )

        direct_given = has_explained or any(a.after_direct_explanation for a in attempts)
        has_restricted = any((not a.independent) or (not a.unprompted_recall) for a in attempts)
        require_dual = (
            direct_given
            or has_restricted
            or bool(enforce_dual_verification)
            or bool((verdict or {}).get("enforce_dual_verification"))
        )
        if require_dual:
            decision = evaluate_dual_verification(
                attempts,
                direct_explanation_given=direct_given,
                explained_angle=explained_angle,
            )
        else:
            decision = evaluate_dual_verification(
                attempts,
                direct_explanation_given=False,
                explained_angle=explained_angle,
                threshold=0.0,
                min_independent=1,
                min_unprompted=1,
            )

        promoted = bool(passed) and decision.eligible_for_promotion
        progress.qualitative_mastery[kp_id] = promoted
        progress.deferred_objectives.pop(kp_id, None)
        current = progress.mastery_levels.get(kp_id, 0.0)
        if promoted:
            progress.mastery_levels[kp_id] = max(current, 1.0)
        elif passed:
            progress.mastery_levels[kp_id] = min(max(current, decision.score), 0.8)
        else:
            progress.mastery_levels[kp_id] = min(current, 0.4)
        if evidence:
            progress.feynman_explanations[kp_id] = evidence
        moment = time.time()
        review_evidence = LearningEvidence(
            evidence_id=evidence_id,
            knowledge_point_id=kp_id,
            timestamp=moment,
            assessment_type="qualitative",
            result=verdict["result"] if verdict else ("correct" if passed else "partial"),
            quality={"correct": 1.0, "partial": 0.5, "incorrect": 0.0}[verdict["result"]]
            if verdict
            else ((1.0 if evidence else 0.9) if passed else 0.2),
            hints_used=cur_hints,
            confidence=verdict.get("confidence") if verdict else None,
            learner_answer=evidence,
            feedback=verdict.get("feedback", "") if verdict else "",
            attempt_count=1,
            session_id=session_id,
            turn_id=turn_id,
            visual_context={
                "angle": cur_angle,
                "unprompted_recall": cur_unprompted,
                "after_direct_explanation": cur_after_direct,
                "independent": cur_independent,
            },
        )
        progress.learning_evidence.append(review_evidence)
        kp_type = progress.knowledge_types.get(kp_id)
        if kp_type is not None and scheduler is not None and progress.path_kind != "project_sprint":
            state = progress.repetition_states.get(kp_id) or scheduler.get_initial_state(
                kp_type,
                now=review_evidence.timestamp,
                desired_retention=progress.desired_retention,
            )
            progress.repetition_states[kp_id] = state
            scheduler.schedule_review(
                state,
                kp_type,
                review_evidence,
                now=review_evidence.timestamp,
            )
            progress.review_queue = scheduler.build_review_queue(progress)
        progress.updated_at = moment
        return True

    @staticmethod
    def _progress_dedup_metrics(progress: LearningProgress) -> tuple[int, int, int, int, float]:
        """Return `(has_progress, mastered_kps, learning_kps, total_kps, updated_at)` for dedup."""
        from deeptutor.learning import policy

        counts = policy.map_summary(progress)["counts"]
        mastered = int(counts.get("mastered") or 0)
        learning = int(counts.get("learning") or 0)
        total_kps = int(counts.get("total") or 0)
        has_progress = 1 if (mastered > 0 or learning > 0) else 0
        updated_at = float(getattr(progress, "updated_at", 0.0) or 0.0)
        return (has_progress, mastered, learning, total_kps, updated_at)

    @classmethod
    def _deduplicate_atlas_progress(
        cls,
        entries: list[tuple[LearningProgress, str, str]],
    ) -> list[tuple[LearningProgress, str, str, int]]:
        """Non-destructively deduplicate active paths sharing the same `atlas_subject_id`.

        Chooses primary per subject by `(completed_kps > 0, max total_kps, latest updated_at)`.
        Never drops any path with `completed_kps > 0`; only folds zero-progress duplicates in view.
        Returns `(progress, workspace_id, workspace_name, deduped_legacy_count)`.
        """
        grouped: dict[
            str, list[tuple[int, LearningProgress, str, str, tuple[int, int, int, int, float]]]
        ] = {}
        for idx, (progress, ws_id, ws_name) in enumerate(entries):
            asubj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
            if not asubj:
                continue
            rank = cls._progress_dedup_metrics(progress)
            grouped.setdefault(asubj, []).append((idx, progress, ws_id, ws_name, rank))

        primary_idx_by_subj: dict[str, int] = {}
        folded_counts_by_idx: dict[int, int] = {}
        folded_indices: set[int] = set()
        for asubj, group in grouped.items():
            if len(group) <= 1:
                continue
            primary = max(group, key=lambda item: item[4])
            primary_idx_by_subj[asubj] = primary[0]
            folded_n = 0
            for idx, _prog, _ws_id, _ws_name, rank in group:
                if idx == primary[0]:
                    continue
                if rank[0] == 0:
                    folded_indices.add(idx)
                    folded_n += 1
            if folded_n > 0:
                folded_counts_by_idx[primary[0]] = folded_n

        out: list[tuple[LearningProgress, str, str, int]] = []
        for idx, (progress, ws_id, ws_name) in enumerate(entries):
            if idx in folded_indices:
                continue
            out.append((progress, ws_id, ws_name, folded_counts_by_idx.get(idx, 0)))
        return out

    def _collect_cross_workspace_progress(
        self,
        *,
        record_errors: list[dict] | None = None,
    ) -> list[tuple[LearningProgress, str, str, int]]:
        from pathlib import Path

        logger = logging.getLogger(__name__)
        collected: list[tuple[LearningProgress, str, str]] = []
        seen_ids: set[str] = set()

        def _scan_store(target_store: LearningStore, ws_id: str, ws_name: str) -> None:
            for pid in target_store.list_all():
                if pid in seen_ids:
                    continue
                try:
                    progress = target_store.load(pid)
                except Exception:
                    logger.warning("Failed to load mastery path %s, skipping", pid, exc_info=True)
                    if record_errors is not None:
                        record_errors.append({"book_id": pid, "error": "Failed to load"})
                    continue
                if progress is None:
                    continue
                seen_ids.add(pid)
                collected.append((progress, ws_id, ws_name))

        cur_ws_id = ""
        is_default_root = False
        try:
            from deeptutor.services.path_service import get_path_service
            from deeptutor.services.workspace.context import current_workspace_id

            cur_ws_id = current_workspace_id()
            learning_dir = (get_path_service().get_workspace_dir() / "learning").resolve()
            store_root = Path(self._store._root).resolve()
            is_default_root = type(self._store) is LearningStore and store_root in {
                learning_dir,
                (learning_dir / "mastery").resolve(),
            }
        except Exception:
            is_default_root = False

        _scan_store(self._store, cur_ws_id, "")

        if is_default_root and cur_ws_id == "":
            try:
                from deeptutor.services.workspace.context import workspace_context
                from deeptutor.services.workspace.service import get_content_workspace_service

                svc = get_content_workspace_service()
                if not svc.is_single_workspace_mode():
                    for ws_row in svc.list_workspaces():
                        if (
                            ws_row.get("subject_id")
                            and not ws_row.get("archived")
                            and ws_row.get("kind") == "workspace"
                        ):
                            sub_ws_id = str(ws_row["workspace_id"])
                            sub_ws_name = str(ws_row.get("display_name") or "")
                            with workspace_context(sub_ws_id):
                                _scan_store(LearningStore(), sub_ws_id, sub_ws_name)
            except Exception:
                logger.debug("Cross-workspace progress scan skipped", exc_info=True)

        return self._deduplicate_atlas_progress(collected)

    def list_path_overviews(self) -> list[dict]:
        """Gate-accurate one-line state for every path the learner owns.

        ``list_progress`` reports an *average* mastery percentage, which is the
        right number for a progress bar and the wrong one for deciding what is
        finished: mastery is a per-objective gate, so "3 of 4 cleared" is the
        fact, and an average can sit at 75% with nothing actually mastered.
        This reports the counts the gate itself produces.
        """
        from deeptutor.learning import policy

        overviews: list[dict] = []
        for progress, ws_id, ws_name, deduped_count in self._collect_cross_workspace_progress():
            summary = policy.map_summary(progress)
            counts = summary["counts"]
            item: dict[str, Any] = {
                "path_id": progress.book_id,
                "name": policy.path_display_name(progress),
                "objectives": counts["total"],
                "mastered": counts["mastered"],
                "learning": counts["learning"],
                "not_started": counts["new"],
                "due_reviews": summary["due_reviews"],
                "complete": summary["complete"],
                "open_question": progress.pending_question is not None,
                "updated_at": progress.updated_at,
            }
            asubj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
            if asubj:
                item["atlas_subject_id"] = asubj
            if ws_id:
                item["content_workspace_id"] = ws_id
                item["content_workspace_name"] = ws_name
            if deduped_count > 0:
                item["deduped_legacy_count"] = deduped_count
            overviews.append(item)
        overviews.sort(key=lambda overview: overview["updated_at"], reverse=True)
        return overviews

    def list_progress(self) -> dict:
        """Return summary of all book progress with per-book error info."""
        from deeptutor.learning import policy

        summaries = []
        errors: list[dict] = []
        for progress, ws_id, ws_name, deduped_count in self._collect_cross_workspace_progress(
            record_errors=errors
        ):
            # Only count KPs from current modules (exclude stale IDs)
            current_kp_ids = {kp.id for m in progress.modules for kp in m.knowledge_points}
            total_kps = len(current_kp_ids)
            total_mastery = sum(progress.mastery_levels.get(kp_id, 0) for kp_id in current_kp_ids)
            item: dict[str, Any] = {
                "book_id": progress.book_id,
                "name": policy.path_display_name(progress),
                "modules_count": len(progress.modules),
                "kp_count": total_kps,
                "current_stage": progress.current_stage.value if progress.current_stage else "",
                # Average mastery across current KPs (not the % of KPs mastered).
                "avg_mastery_pct": round(total_mastery / total_kps * 100) if total_kps else 0,
                "updated_at": progress.updated_at,
            }
            asubj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
            if asubj:
                item["atlas_subject_id"] = asubj
            if ws_id:
                item["content_workspace_id"] = ws_id
                item["content_workspace_name"] = ws_name
            if deduped_count > 0:
                item["deduped_legacy_count"] = deduped_count
            summaries.append(item)
        return {"summaries": summaries, "errors": errors}

    def save(self, progress: LearningProgress) -> None:
        self._store.save(progress)

    async def assess_qualitative_semantic(
        self, book_id, kp_id, *, learner_answer, config=None, **kwargs
    ):
        from deeptutor.learning import semantic_assessment as semantic
        from deeptutor.learning.lesson_evidence import (
            LessonUnavailable,
            assessment_evidence,
            objective_fingerprint,
            validate_evidence,
        )
        from deeptutor.learning.policy import resolve_active_objective

        answer = str(learner_answer or "").strip()
        if not answer or len(answer) > 10000:
            raise MasteryInteractionError(
                "Assessment needs the actual learner explanation, at most 10000 characters."
            )
        progress = self._store.load(book_id)
        kp, module_id, _ = resolve_active_objective(progress, kp_id)
        if kp is None:
            raise MasteryInteractionError("Unknown objective")
        session_id, turn_id = kwargs.get("session_id", ""), kwargs.get("turn_id", "")
        if session_id or turn_id:
            evidence_id = uuid.uuid5(
                uuid.NAMESPACE_URL, f"deeptutor:qualitative:{session_id}:{turn_id}:{kp_id}"
            ).hex
            existing = next(
                (item for item in progress.learning_evidence if item.evidence_id == evidence_id),
                None,
            )
            if existing:
                return progress, semantic.Verdict(
                    result=existing.result,
                    confidence=existing.confidence if existing.confidence is not None else 1.0,
                    feedback=existing.feedback or "Previously saved assessment.",
                ).receipt()
        # A reply to a clarification request or to a partial grade completes
        # the earlier explanation in this session; grading it alone would
        # mark a full answer partial.
        pending = ""
        if session_id:
            _, pending = self._store.mutate(
                book_id,
                lambda tx: tx.pending_explanation(kp_id, session_id=session_id, turn_id=turn_id),
            )
        if pending and len(pending) + len(answer) + 2 <= 10000:
            answer = f"{pending}\n\n{answer}"
        else:
            pending = ""
        evidence = {} if kp_id.startswith("detour:") else assessment_evidence(progress, kp_id)
        try:
            if kp_id.startswith("detour:"):
                objective = semantic.fingerprint(kp.model_dump())
            else:
                validate_evidence(self._store, progress, kp_id, evidence)
                objective = objective_fingerprint(progress, kp_id)
            decisions = await semantic.judge_answers(
                config,
                [
                    {
                        "question_id": kp_id,
                        "prompt": "Explain this objective in your own words: " + kp.name,
                        "expected_answer": "A complete, accurate explanation of the objective and its relationships; do not infer mastery from acknowledgements or requests.",
                        "objective": kp.model_dump(),
                        "module_id": module_id,
                        "answer": answer,
                        "source_evidence": evidence,
                    }
                ],
            )
        except (semantic.AssessmentUnavailable, LessonUnavailable) as exc:
            raise MasteryInteractionError(str(exc)) from exc
        receipt = decisions[kp_id].receipt()
        if not receipt["final"]:
            if session_id:
                self._store.mutate(
                    book_id,
                    lambda tx: tx.record_pending_explanation(
                        kp_id, answer, base=pending, session_id=session_id, turn_id=turn_id
                    ),
                )
            return progress, receipt
        progress = self.record_qualitative_for_path(
            book_id,
            kp_id,
            passed=receipt["result"] == "correct",
            evidence=answer,
            _assessment={
                "objective": objective,
                "source": semantic.fingerprint(evidence),
                "receipt": receipt,
            },
            **kwargs,
        )
        if receipt["result"] == "partial" and session_id:
            # The learner usually answers a partial grade with the missing
            # part only. Keep what was graded so that reply completes it
            # instead of being graded alone (and found partial again).
            self._store.mutate(
                book_id,
                lambda tx: tx.record_pending_explanation(
                    kp_id, answer, base=pending, session_id=session_id, turn_id=turn_id
                ),
            )
        return progress, receipt

    async def grade_interaction_semantic(self, book_id: str, *, config=None, **kwargs):
        """Evaluate outside the transaction, then fence every input at commit."""
        from deeptutor.learning import semantic_assessment as semantic
        from deeptutor.learning.lesson_evidence import LessonUnavailable, objective_fingerprint

        question_id = kwargs.get("question_id", "")
        interaction = (
            self._store.get_interaction(book_id, question_id)
            if question_id
            else self._store.get_active_interaction(book_id)
        )
        if interaction is None:
            legacy_progress = self._store.load(book_id)
            legacy = legacy_progress.pending_question if legacy_progress else None
            if legacy is not None and (not question_id or legacy.question_id == question_id):
                interaction = self.record_question_answer(
                    book_id,
                    kwargs.get("answer", ""),
                    answers=kwargs.get("answers"),
                    interaction_id=question_id,
                    session_id=kwargs.get("session_id", ""),
                    turn_id=kwargs.get("turn_id", ""),
                )
        if interaction is None or interaction.status in {
            InteractionStatus.GRADED,
            InteractionStatus.ABANDONED,
        }:
            return self.grade_interaction(book_id, **kwargs)
        progress = self._store.load(book_id)
        state = semantic.fingerprint(interaction.model_dump())
        pending = interaction.question
        answers = (
            self._merge_group_answers(
                interaction, kwargs.get("answers"), allow_semantic_choice=True
            )
            if pending.questions
            else {
                pending.question_id: interaction.user_answer
                if interaction.status == InteractionStatus.ANSWERED
                else kwargs.get("answer", "")
            }
        )
        if not pending.questions and pending.question_type == "choice":
            from deeptutor.learning.pending import is_readable_choice_answer

            if not is_readable_choice_answer(
                answers[pending.question_id], pending.choice_map
            ) and kwargs.get("answer"):
                answers[pending.question_id] = kwargs.get("answer", "")
        verdicts, items, objectives, source_updates = {}, [], {}, {}
        try:
            for question in pending.questions or [pending]:
                if question.question_id not in answers:
                    continue
                if len(answers[question.question_id]) > 10000:
                    raise MasteryInteractionError(
                        "An assessment answer must be at most 10000 characters."
                    )
                stored = (
                    self._store.get_interaction(book_id, question.question_id)
                    if pending.questions
                    else None
                )
                if (
                    stored
                    and stored.status == InteractionStatus.GRADED
                    and stored.result.get("final", True)
                ):
                    continue
                if question.knowledge_point_id.startswith("detour:"):
                    from deeptutor.learning.policy import resolve_active_objective

                    vkp, _, _ = resolve_active_objective(progress, question.knowledge_point_id)
                    objectives[question.knowledge_point_id] = semantic.fingerprint(
                        vkp.model_dump() if vkp is not None else question.knowledge_point_id
                    )
                else:
                    if question.source_evidence and not question.source_evidence.get(
                        "assessment_contract"
                    ):
                        await semantic.bind_question(self._store, progress, question, config)
                        source_updates[question.question_id] = question.source_evidence
                    semantic.validate_question(self._store, progress, question)
                    objectives[question.knowledge_point_id] = objective_fingerprint(
                        progress, question.knowledge_point_id
                    )
                if question.visual_context:
                    from deeptutor.learning.visual_practice import (
                        evaluate_visual,
                        verified_visual_images,
                    )

                    visual_result, diagnosis = evaluate_visual(
                        question, answers[question.question_id]
                    )
                    if visual_result in {"correct", "incorrect"}:
                        continue
                    try:
                        images = verified_visual_images(question)
                    except ValueError:
                        # A failed source/key/pixel check remains ungraded; a
                        # semantic model cannot promote missing authority.
                        verdicts[question.question_id] = semantic.Verdict(
                            result="ungraded", confidence=0, feedback=diagnosis
                        ).receipt()
                        continue
                    if question.question_type == "choice":
                        verdicts[question.question_id] = semantic.Verdict(
                            result="ungraded", confidence=0, feedback=diagnosis
                        ).receipt()
                        continue
                    items.append(
                        {
                            **semantic.question_contract(question),
                            "answer": answers[question.question_id],
                            "source_evidence": {},
                            "_visual_images": images,
                        }
                    )
                    continue
                exact = semantic.exact_verdict(question, answers[question.question_id])
                if exact:
                    verdicts[question.question_id] = exact.receipt()
                else:
                    items.append(
                        {
                            **semantic.question_contract(question),
                            "answer": answers[question.question_id],
                            "source_evidence": question.source_evidence,
                        }
                    )
            if items:
                decisions = await semantic.judge_answers(config, items)
                verdicts.update({key: value.receipt() for key, value in decisions.items()})
        except (semantic.AssessmentUnavailable, LessonUnavailable) as exc:
            raise MasteryInteractionError(str(exc)) from exc
        return self.grade_interaction(
            book_id,
            _assessment={
                "state": state,
                "objectives": objectives,
                "verdicts": verdicts,
                "sources": source_updates,
            },
            **kwargs,
        )

    async def repair_question_semantic(self, book_id, question_id="", *, config=None, **kwargs):
        """A challenged grade is corrected durably, with the same source/answer fences."""
        if kwargs.get("action") != "correct":
            return self.repair_question(book_id, question_id, **kwargs)
        from deeptutor.learning import semantic_assessment as semantic
        from deeptutor.learning.lesson_evidence import LessonUnavailable

        progress = self._store.load(book_id)
        interaction = (
            self._store.get_interaction(book_id, question_id)
            if question_id
            else self._store.get_active_interaction(book_id)
        )
        if interaction is None and not question_id and progress.quiz_attempts:
            interaction = self._store.get_interaction(
                book_id, progress.quiz_attempts[-1].question_id
            )
        if interaction is None or interaction.question.questions:
            raise MasteryInteractionError(
                "Correct an exact stored leaf question_id; otherwise void the unsupported record."
            )
        question = interaction.question.model_copy(deep=True)
        question.expected_answer = str(kwargs.get("expected_answer") or "").strip()
        if question.expected_answer != interaction.question.expected_answer:
            question.accepted_answers = []
        if not question.expected_answer:
            raise MasteryInteractionError("Correcting a question requires its answer key.")
        if question.question_type == "choice" and question.choice_map:
            from deeptutor.learning.pending import resolve_choice_submission

            corrected_label = resolve_choice_submission(
                question.expected_answer, question.choice_map
            )
            if not corrected_label:
                raise MasteryInteractionError("The corrected key must identify one stored option.")
            question.expected_answer = corrected_label
            kwargs["expected_answer"] = corrected_label
        answers = {
            str(a.user_answer or "")
            for a in progress.quiz_attempts
            if a.question_id == interaction.interaction_id and not a.voided
        }
        if len(answers) > 1:
            raise MasteryInteractionError(
                "This legacy question has multiple distinct attempts; void it rather than overwriting their independent decisions."
            )
        answer = next(iter(answers), interaction.user_answer)
        receipt = None
        try:
            if question.visual_context:
                from deeptutor.learning.visual_practice import (
                    prepare_visual,
                    verified_visual_images,
                )

                question.visual_context, question.accepted_answers = prepare_visual(
                    {**question.visual_context, "accepted_answers": [], "key_status": "verified"},
                    expected_answer=question.expected_answer,
                    options=question.choice_map,
                )
                images = verified_visual_images(question)
            else:
                images = []
            if not question.knowledge_point_id.startswith("detour:"):
                await semantic.bind_question(self._store, progress, question, config)
            if answer:
                exact = semantic.exact_verdict(question, answer)
                if exact:
                    receipt = exact.receipt()
                else:
                    decisions = await semantic.judge_answers(
                        config,
                        [
                            {
                                **semantic.question_contract(question),
                                "answer": answer,
                                "source_evidence": question.source_evidence,
                                "_visual_images": images,
                            }
                        ],
                    )
                    receipt = decisions[question.question_id].receipt()
                if not receipt["final"]:
                    raise MasteryInteractionError(
                        "The challenged grade remains uncertain; clarify or void it. No correction was saved."
                    )
        except (semantic.AssessmentUnavailable, LessonUnavailable, ValueError) as exc:
            raise MasteryInteractionError(str(exc)) from exc
        return self.repair_question(
            book_id,
            interaction.interaction_id,
            _assessment={
                "state": semantic.fingerprint(interaction.model_dump()),
                "objective": _objective_fingerprint_or_detour(
                    progress, question.knowledge_point_id
                ),
                "question": question,
                "receipt": receipt,
            },
            **kwargs,
        )

    def toggle_stop_line_criterion(
        self,
        book_id: str,
        module_id: str,
        criterion_id: str,
        checked: bool,
    ) -> StopLineSpec:
        """Toggle a single StopLine criterion and recompute its status."""

        def toggle(tx):
            module = next(
                (item for item in tx.progress.modules if item.id == module_id),
                None,
            )
            if module is None:
                raise MasteryInteractionError(f"Module {module_id!r} not found")
            if module.stop_line is None:
                raise MasteryInteractionError(f"Module {module_id!r} has no stop_line configured")
            criterion = next(
                (item for item in module.stop_line.criteria if item.criterion_id == criterion_id),
                None,
            )
            if criterion is None:
                raise MasteryInteractionError(f"Stop-line criterion {criterion_id!r} not found")
            criterion.checked = bool(checked)
            all_checked = all(item.checked for item in module.stop_line.criteria)
            if all_checked:
                if module.stop_line.verification_mode == "self_check_only":
                    module.stop_line.status = "verified"
                    if module.stop_line.verified_at is None:
                        module.stop_line.verified_at = time.time()
                elif module.stop_line.status != "verified":
                    module.stop_line.status = "self_checked"
            else:
                if module.stop_line.status in {"self_checked", "verified"}:
                    module.stop_line.status = "in_progress"
                module.stop_line.verified_at = None
            tx.touch()
            tx.emit(
                "stop_line.criterion_toggled",
                {
                    "module_id": module_id,
                    "criterion_id": criterion_id,
                    "checked": bool(checked),
                    "status": module.stop_line.status,
                },
            )
            return module.stop_line.model_copy(deep=True)

        _, updated = self._store.mutate(book_id, toggle)
        return updated

    def record_stop_line_verification(
        self,
        book_id: str,
        module_id: str,
        *,
        passed: bool,
        feedback: str = "",
        verified_at: float | None = None,
    ) -> StopLineSpec:
        """Persist the outcome of an open-check stop-line verification."""

        def verify(tx):
            module = next(
                (item for item in tx.progress.modules if item.id == module_id),
                None,
            )
            if module is None:
                raise MasteryInteractionError(f"Module {module_id!r} not found")
            if module.stop_line is None:
                raise MasteryInteractionError(f"Module {module_id!r} has no stop_line configured")
            if passed:
                module.stop_line.status = "verified"
                module.stop_line.verified_at = (
                    float(verified_at) if verified_at is not None else time.time()
                )
            else:
                all_checked = all(item.checked for item in module.stop_line.criteria)
                module.stop_line.status = "self_checked" if all_checked else "in_progress"
                module.stop_line.verified_at = None
            tx.touch()
            tx.emit(
                "stop_line.verified",
                {
                    "module_id": module_id,
                    "passed": bool(passed),
                    "status": module.stop_line.status,
                    "feedback": str(feedback or "").strip()[:300],
                },
            )
            return module.stop_line.model_copy(deep=True)

        _, updated = self._store.mutate(book_id, verify)
        return updated


__all__ = [
    "LearningService",
    "MasteryInteractionError",
    "NoPendingInteractionError",
    "StaleInteractionError",
    "_check_detour_eligibility",
    "pop_detour_frame",
    "push_detour_frame",
]
