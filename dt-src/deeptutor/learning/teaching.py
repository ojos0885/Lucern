"""Bounded, keyed teaching feedback owned by the path's learner profile.

The tutor interprets conversation evidence. This layer validates structure,
scope and provenance; it never infers understanding or awards mastery.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from deeptutor.learning.lesson_phase import (
    LessonPhaseMachine,
    discipline_from_subject,
)
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearnerProfile,
    LearningProgress,
    LessonPhaseState,
    StepScaffoldProblemSpec,
    TeachingObservation,
    TeachingPreference,
    normalize_template_quality,
)


class TeachingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["preference", "observation"]
    op: Literal["upsert", "remove"]
    key: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    text: str = Field(default="", max_length=400)
    knowledge_point_id: str = Field(default="", max_length=200)
    basis: Literal["learner_report", "tentative"] = "tentative"
    strategy: str = Field(default="", max_length=300)
    outcome: Literal["unknown", "helped", "not_helped"] = "unknown"
    evidence: str = Field(default="", max_length=300)

    @field_validator("text", "knowledge_point_id", "strategy", "evidence")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def check_semantics(self):
        if self.op == "remove":
            if self.model_fields_set - {"kind", "op", "key"}:
                raise ValueError("remove accepts only kind, op and key")
            return self
        if not self.text:
            raise ValueError("upsert needs text")
        if self.basis == "learner_report" and not self.evidence:
            raise ValueError("learner_report needs a specific learner statement or response")
        if self.kind == "preference":
            if self.basis != "learner_report":
                raise ValueError("a preference requires an explicit learner request")
            if self.knowledge_point_id or self.strategy or self.outcome != "unknown":
                raise ValueError("concepts and strategy outcomes belong in observations")
        else:
            if not self.knowledge_point_id:
                raise ValueError("an observation needs a knowledge_point_id")
            if self.outcome != "unknown" and (self.basis != "learner_report" or not self.strategy):
                raise ValueError("a strategy result requires the strategy and learner evidence")
        return self


def parse_teaching_updates(raw: list[dict], learner_message: str) -> list[TeachingUpdate]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 6:
        raise ValueError("teaching_updates limit is 1 to 6 operations")
    updates = [TeachingUpdate.model_validate(item) for item in raw]
    for item in updates:
        if item.evidence and item.evidence not in learner_message:
            raise ValueError("evidence must be a literal quote from the current learner message")
    keys = [(item.kind, item.key) for item in updates]
    if len(keys) != len(set(keys)):
        raise ValueError("update each teaching key only once per batch")
    return updates


def apply_teaching_updates(
    profile: LearnerProfile,
    updates: list[TeachingUpdate],
    objective_ids: set[str],
    *,
    session_id: str,
    turn_id: str,
) -> dict:
    """Return changed profile fields; omitted entries are never overwritten."""
    preferences = dict(profile.teaching_preferences)
    observations = dict(profile.teaching_observations)
    for item in updates:
        target = preferences if item.kind == "preference" else observations
        if item.op == "remove":
            target.pop(item.key, None)
            continue
        if item.kind == "observation" and item.knowledge_point_id not in objective_ids:
            raise ValueError("teaching observation must belong to a current path objective")
        values = item.model_dump(exclude={"kind", "op", "key"})
        if item.kind == "preference":
            values = {key: values[key] for key in ("text", "evidence")}
            cls = TeachingPreference
        else:
            cls = TeachingObservation
        old = target.get(item.key)
        if old and old.model_dump(exclude={"session_id", "turn_id", "updated_at"}) == values:
            continue
        target[item.key] = cls(**values, session_id=session_id, turn_id=turn_id)
    if len(preferences) > 6 or len(observations) > 12:
        raise ValueError(
            "teaching state limit: 6 preferences and 12 observations; remove obsolete entries"
        )
    return {
        key: value
        for key, value in {
            "teaching_preferences": preferences,
            "teaching_observations": observations,
        }.items()
        if getattr(profile, key) != value
    }


def teaching_guidance(
    profile: LearnerProfile,
    knowledge_point_id: str,
    *,
    include_history: bool = False,
    progress: LearningProgress | None = None,
    kp_tier: str | None = None,
    template_quality: str | None = None,
) -> dict:
    """Deliver explicit path preferences and only relevant objective notes."""
    from deeptutor.learning.policy import is_kp_folded

    target_folded = bool(
        progress is not None
        and knowledge_point_id
        and is_kp_folded(progress, knowledge_point_id, kp_tier=kp_tier)
    )
    observations = [
        (key, item)
        for key, item in profile.teaching_observations.items()
        if (include_history or item.knowledge_point_id == knowledge_point_id)
        and not (
            progress is not None
            and item.knowledge_point_id
            and is_kp_folded(progress, item.knowledge_point_id)
        )
    ]
    observations.sort(key=lambda pair: pair[1].updated_at, reverse=True)
    focus_kp_id = "" if target_folded else knowledge_point_id
    focus_payload: dict[str, Any] = {
        "knowledge_point_id": focus_kp_id,
        "observations": [
            {
                "key": key,
                **item.model_dump(
                    exclude={"session_id", "turn_id", "updated_at", "knowledge_point_id"}
                ),
            }
            for key, item in observations
            if not target_folded and item.knowledge_point_id == knowledge_point_id
        ][:3],
        "instruction": (
            "Use the current learner request and these objective-local notes to choose the next "
            "useful explanation, not a fixed script. For not_helped, change the recorded strategy "
            "and supply the missing connection or prerequisite before another assessment. "
            "Keep helped strategies when relevant; unknown is not understanding. "
            "A delivered explanation is not proof that it was read or that the whole objective "
            "was taught. Ask a brief clarification only if the missing link is genuinely unclear. "
            "Do not invent feedback when these notes are empty or add a mandatory reflection call."
        ),
    }
    if target_folded:
        focus_payload["folded"] = True
    if template_quality is not None:
        focus_payload["template_quality"] = normalize_template_quality(template_quality)
    if kp_tier is not None:
        focus_payload["kp_tier"] = str(kp_tier).strip().upper() or "A"
    if progress is not None and not target_folded and knowledge_point_id:
        phase_state = progress.lesson_phase_states.get(knowledge_point_id)
        if phase_state is not None:
            focus_payload["lesson_phase"] = phase_state.phase
            focus_payload["discipline_family"] = phase_state.discipline_family
            focus_payload["step_cursor"] = phase_state.step_cursor
            focus_payload["is_paused_for_qna"] = phase_state.is_paused_for_qna
            focus_payload["last_rollback_reason"] = phase_state.last_rollback_reason
            focus_payload["qna_allowed"] = phase_state.phase != "p5_l2_transfer"
            focus_payload["p5_transfer_locked"] = phase_state.phase == "p5_l2_transfer"
            if phase_state.is_paused_for_qna:
                focus_payload["instruction"] += (
                    " QnA pause is active: answer the learner's concept question directly "
                    "with zero penalty and do not advance the step cursor."
                )
            elif phase_state.phase == "p5_l2_transfer":
                focus_payload["instruction"] += (
                    " Independent transfer check is active: allow only literal term clarification "
                    "or abandon; forbid hints, formulas, or paused QnA."
                )
    return {
        "teaching_preferences": {
            key: {"text": item.text, "evidence": item.evidence}
            for key, item in profile.teaching_preferences.items()
        },
        "teaching_observations": {
            key: item.model_dump(exclude={"session_id", "turn_id", "updated_at"})
            for key, item in observations[: 12 if include_history else 3]
        },
        "teaching_focus": focus_payload,
        "teaching_guidance": (
            "Honor the learner's current explicit request over older preferences. "
            "Use fresh path preferences over conflicting historical summaries or legacy style notes; "
            "do not resurrect corrected or removed requests from memory. "
            "Persona and skill teaching styles are compatible defaults, not competing obligations. "
            "Apply pacing as a preference, not a rigid chunk counter: choose the next useful "
            "explanation or assessment within the current objective and mode. "
            "Do not force filler teaching, diagnostic tests or immediate quizzes merely because "
            "an explanation was recorded. Preserve a requested display format; a numeric importance "
            "label is a teacher estimate, not an examination probability. "
            "Briefly explain a necessary substantial deviation instead of silently replacing the request. "
            "This adjusts teaching style only, never mode authorization, source trust, "
            "pending-question identity or mastery credit. "
            "Repeated confusion or not_helped calls for a concrete change in explanation, "
            "not another promise or identical phrasing. Tentative notes are hypotheses; "
            "unknown does not mean understood. Record results only from a literal current-message learner quote, "
            "never from having explained, silence or an unanswered question. "
            "Teaching feedback gives no mastery credit. Update only relevant changed keys."
        ),
    }


def _find_kp_and_subject(
    progress: LearningProgress,
    knowledge_point_id: str,
    subject_id: str = "",
) -> tuple[KnowledgePoint | None, str]:
    from deeptutor.learning.policy import find_knowledge_point

    kp, _, _ = find_knowledge_point(progress, knowledge_point_id)
    if kp is None:
        for mod in progress.modules:
            for candidate in mod.knowledge_points:
                if candidate.atlas_kc_id == knowledge_point_id:
                    kp = candidate
                    break
            if kp is not None:
                break
    resolved_subject = (
        str(subject_id or "").strip()
        or (str(getattr(kp, "subject_id", "") or "").strip() if kp is not None else "")
        or str(getattr(progress, "atlas_subject_id", "") or "").strip()
        or (
            knowledge_point_id.split(".", 1)[0]
            if "." in knowledge_point_id
            else ""
        )
    )
    return kp, resolved_subject


def resolve_or_init_lesson_phase(
    progress: LearningProgress,
    knowledge_point_id: str,
    *,
    subject_id: str = "",
    prior_p: float | None = None,
    teach_first: bool | None = None,
    direct_challenge: bool = False,
    active_problem_id: str = "",
) -> LessonPhaseState:
    """Return existing :class:`LessonPhaseState` for *knowledge_point_id* or initialize it."""
    kp, resolved_subject = _find_kp_and_subject(progress, knowledge_point_id, subject_id)
    existing = progress.lesson_phase_states.get(knowledge_point_id)
    if existing is not None:
        if active_problem_id and not existing.active_problem_id:
            existing = existing.model_copy(update={"active_problem_id": active_problem_id})
            progress.lesson_phase_states[knowledge_point_id] = existing
        if kp is not None:
            LessonPhaseMachine.sync_legacy_micro_stage(kp, existing)
        return existing

    eff_prior = (
        float(prior_p)
        if prior_p is not None
        else float(
            progress.mastery_levels.get(
                knowledge_point_id,
                progress.mastery_levels.get(kp.id, 0.0) if kp is not None else 0.0,
            )
        )
    )
    if teach_first is None:
        eff_teach_first = bool(
            progress.learner_profile is not None
            and progress.learner_profile.teaching_strategy == "teach_first"
        )
    else:
        eff_teach_first = bool(teach_first)

    state = LessonPhaseMachine.enter_objective(
        prior_p=eff_prior,
        teach_first=eff_teach_first,
        direct_challenge=direct_challenge,
        discipline_family=discipline_from_subject(resolved_subject),
        active_problem_id=active_problem_id,
    )
    progress.lesson_phase_states[knowledge_point_id] = state
    if kp is not None:
        LessonPhaseMachine.sync_legacy_micro_stage(kp, state)
    return state


def pause_for_learner_qna(
    progress: LearningProgress,
    knowledge_point_id: str,
    *,
    intent: Literal["concept_qna", "literal_term", "hint_request", "abandon"] = "concept_qna",
    strict: bool = False,
    subject_id: str = "",
) -> dict[str, Any]:
    """Handle learner QnA interrupt across the 5-beat micro-lesson state machine.

    - In P1-P4: freezes exact ``phase`` & ``step_cursor`` with ``is_paused_for_qna=True``
      and ZERO penalty.
    - In P5 (``p5_l2_transfer``): strictly forbids hint-seeking ``PAUSED_QNA``; permits only
      ``literal_term`` clarification or ``abandon`` without entering ``is_paused_for_qna``.
    """
    kp, _ = _find_kp_and_subject(progress, knowledge_point_id, subject_id)
    state = resolve_or_init_lesson_phase(
        progress, knowledge_point_id, subject_id=subject_id
    )

    if state.phase == "p5_l2_transfer":
        if intent == "literal_term":
            return {
                "allowed": True,
                "paused": False,
                "mode": "literal_clarification_only",
                "reason": "",
                "phase_state": state,
                "penalty": 0,
            }
        if intent == "abandon":
            return {
                "allowed": True,
                "paused": False,
                "mode": "abandon_only",
                "reason": "",
                "phase_state": state,
                "penalty": 0,
            }
        if strict:
            LessonPhaseMachine.pause_for_qna(state)
        return {
            "allowed": False,
            "paused": False,
            "mode": "p5_qna_locked",
            "reason": "independent_transfer_forbids_hint_qna",
            "phase_state": state,
            "penalty": 0,
        }

    updated = LessonPhaseMachine.pause_for_qna(state)
    progress.lesson_phase_states[knowledge_point_id] = updated
    if kp is not None:
        LessonPhaseMachine.sync_legacy_micro_stage(kp, updated)
    return {
        "allowed": True,
        "paused": True,
        "mode": "paused_qna",
        "reason": "",
        "phase_state": updated,
        "penalty": 0,
    }


def resume_after_learner_qna(
    progress: LearningProgress,
    knowledge_point_id: str,
    *,
    subject_id: str = "",
) -> LessonPhaseState:
    """Resume from P1-P4 QnA pause preserving exact ``phase`` and ``step_cursor``."""
    kp, _ = _find_kp_and_subject(progress, knowledge_point_id, subject_id)
    state = resolve_or_init_lesson_phase(
        progress, knowledge_point_id, subject_id=subject_id
    )
    updated = LessonPhaseMachine.resume_from_qna(state)
    progress.lesson_phase_states[knowledge_point_id] = updated
    if kp is not None:
        LessonPhaseMachine.sync_legacy_micro_stage(kp, updated)
    return updated


def apply_l2_misconception_rollback(
    progress: LearningProgress,
    knowledge_point_id: str,
    *,
    misconception_code: str = "",
    target_step_index: int | None = None,
    is_conceptual_root: bool | None = None,
    problem_spec: StepScaffoldProblemSpec | None = None,
    subject_id: str = "",
) -> LessonPhaseState:
    """Targeted L2 rollback to ``p4_l1_scaffold`` step or ``p2_build`` conceptual root."""
    kp, _ = _find_kp_and_subject(progress, knowledge_point_id, subject_id)
    state = resolve_or_init_lesson_phase(
        progress,
        knowledge_point_id,
        subject_id=subject_id,
        direct_challenge=True,
    )

    resolved_step_idx = target_step_index
    clean_code = str(misconception_code or "").strip()
    if resolved_step_idx is None and problem_spec is not None and clean_code:
        for step in problem_spec.steps:
            if clean_code in step.distractor_misconceptions.values():
                resolved_step_idx = step.step_index
                break

    if is_conceptual_root is None:
        code_lower = clean_code.lower()
        root_by_code = any(
            kw in code_lower
            for kw in ("concept", "definition", "boundary", "hydrolysis", "principle", "domain")
        )
        root_by_kp = (
            resolved_step_idx is None
            and kp is not None
            and kp.type in {KnowledgeType.CONCEPT, KnowledgeType.DESIGN}
        )
        resolved_is_root = root_by_code or root_by_kp
    else:
        resolved_is_root = bool(is_conceptual_root)

    updated = LessonPhaseMachine.rollback_from_l2(
        state,
        misconception_code=clean_code,
        target_step_index=resolved_step_idx,
        is_conceptual_root=resolved_is_root,
    )
    progress.lesson_phase_states[knowledge_point_id] = updated
    if kp is not None:
        LessonPhaseMachine.sync_legacy_micro_stage(kp, updated)
    return updated

