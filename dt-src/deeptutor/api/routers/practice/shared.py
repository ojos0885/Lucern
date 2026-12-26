"""Practice API shared Pydantic schemas & scoped store helpers."""

from __future__ import annotations

import asyncio
import csv
import io
import sqlite3
import time
from typing import Any, Literal
import zipfile

from defusedxml.ElementTree import ParseError
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, with_config
from typing_extensions import NotRequired, TypedDict

from deeptutor.services.practice.answers import check_answer
from deeptutor.services.practice.hints import (
    PROMPT_VERSION,
    HintGenerationError,
    generate_hint,
)
from deeptutor.services.practice.importing import MAX_APKG_BYTES, MAX_BYTES, preview
from deeptutor.services.practice.modality import AssessmentModality
from deeptutor.services.practice.scheduler import (
    ConfidenceLevel,
    Rating,
    day_bounds,
    enrich_state_with_fsrs,
    load_study_target,
    save_study_target,
)
from deeptutor.services.practice.storage import PracticeStore, ReviewConflict
from deeptutor.services.session import get_sqlite_session_store

from ..question_notebook import NotebookEntryItem, _course_session_ids


class PracticeSummary(BaseModel):
    total: int
    mistakes: int
    due: int
    overdue: int
    reviewed_today: int
    unseen_bank_total: int = 0
    new_cards_per_day: int = 15
    new_completed_today: int = 0
    extra_new_today: int = 0
    new_available: int = 0
    new_throttled_by_reviews: bool = False
    next_due_at: float | None
    day_end: float
    timezone: str
    avg_retrievability: float = 1.0
    projected_retrievability: float = 1.0
    reviewed_due_count: int = 0
    reviewed_due_retrievability: float | None = None
    exam_date: str | None = None
    exam_source: str = "none"
    days_to_exam: int | None = None
    daily_budget: int = 20
    desired_retention: float = 0.9
    pre_exam_coverage_pct: float = 100.0
    overview_only_no_debt: bool = False
    suppressed_due_count: int = 0
    active_goal_tier: str | None = None
    safe_dr_clamped: bool = False
    vacation_active: bool = False
    vacation_start_date: str | None = None
    vacation_until: str | None = None
    vacation_days: int | None = None
    vacation_daily_cap: int = 0
    vacation_note: str = ""
    vacation_suppressed_due_count: int = 0
    needs_post_vacation_ramp: bool = False
    fire_saved_reviews_7d: int = 0


def _mastery_due(now: float) -> tuple[int, int, float | None]:
    """Due knowledge points across every mastery path.

    The learning service owns this schedule (``progress.review_queue``), so the
    card reads it rather than guessing from practice rows. Any failure here
    must not cost the learner the mistake group: report zero instead.
    """
    try:
        from deeptutor.learning.service import get_learning_service
        from deeptutor.multi_user.learning_access import (
            assigned_reading_material_ids,
            is_learning_path_allowed,
        )

        allowed_mids = assigned_reading_material_ids()
        service = get_learning_service()
        due = overdue = 0
        earliest: float | None = None
        for book_id in service.list_progress().get("books", []) or []:
            bid = str(book_id.get("book_id") or "")
            if not bid or not is_learning_path_allowed(bid, allowed_mids):
                continue
            progress = service.get_or_create(bid)
            for task in getattr(progress, "review_queue", []) or []:
                due_at = getattr(task, "due_at", None)
                if due_at is None:
                    continue
                if due_at <= now:
                    due += 1
                    if due_at < now - 86400:
                        overdue += 1
                if earliest is None or due_at < earliest:
                    earliest = due_at
        return due, overdue, earliest
    except Exception:
        return 0, 0, None


def _course_study_due(
    now: float, course_id: str = ""
) -> tuple[int, int, int, float | None]:
    """Due past-exam / course_study tasks across active courses (read-only, fail-closed)."""
    try:
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids
        from deeptutor.services.course_study.progress import summarize_due_course_study_tasks

        summary = summarize_due_course_study_tasks(
            course_id=course_id,
            now=now,
            allowed_material_ids=assigned_reading_material_ids(),
        )
        return (
            int(summary.get("due") or 0),
            int(summary.get("overdue") or 0),
            int(summary.get("estimate_minutes") or 0),
            summary.get("next_due_at"),
        )
    except Exception:
        return 0, 0, 0, None


class TodayGroup(BaseModel):
    """One "what is due" group in the daily review card."""

    key: Literal["mistakes", "mastery", "course_study"]
    due: int
    overdue: int
    reason: str
    estimate_minutes: int
    paused: bool = False


class TodaySummary(BaseModel):
    date: str
    timezone: str
    groups: list[TodayGroup]
    next_due_at: float | None
    total_due: int
    estimate_minutes: int
    #: Coefficient used for the estimate; surfaced so the UI can say "估算".
    minutes_per_question: float
    overview_only_no_debt: bool = False
    suppressed_due_count: int = 0


class DeferRequest(BaseModel):
    group: Literal["mistakes", "mastery", "course_study"] = "mistakes"
    days: int = Field(default=1, ge=1, le=30)


class PauseRequest(BaseModel):
    group: Literal["mistakes", "mastery", "course_study"] = "mistakes"


class PracticeEntryView(NotebookEntryItem):
    """The question as the client may see it before answering.

    ``correct_answer`` and ``explanation`` are excluded at serialization time:
    they are only reachable through the explicit reference/reveal endpoints, so
    the answer is not in the payload the practice page loads (F12 included).
    """

    correct_answer: str | None = Field(default=None, exclude=True)
    explanation: str | None = Field(default=None, exclude=True)


@with_config(ConfigDict(extra="allow"))
class PracticeQuestionState(TypedDict):
    version: int
    review_count: int
    is_mistake: bool | int
    due_at: float | None
    lapses: NotRequired[int]
    stability: NotRequired[float | None]
    difficulty: NotRequired[float | None]
    card_state: NotRequired[Literal["new", "learning", "review", "relearning"]]
    retrievability: NotRequired[float]
    schedule_reason: NotRequired[str]
    pending_confirmation: NotRequired[bool]
    ready_for_strict_recheck: NotRequired[bool]
    rephrased_question: NotRequired[str | None]
    kc_p_mastery: NotRequired[float | None]
    adaptive_recall_first: NotRequired[bool]


class PracticeQuestion(BaseModel):
    entry: PracticeEntryView
    state: PracticeQuestionState
    assessment_modality: AssessmentModality | None = None
    content_workspace_id: str = ""
    content_workspace_name: str = ""


class PracticeCounts(BaseModel):
    questions: int
    mistakes: int
    reviews: int
    # H2 accuracy, counted per graded attempt. `graded` excludes attempts where
    # the answer had been revealed (and ones retracted by an undo); `revealed`
    # is that excluded count, shown so the denominator is not silently narrowed.
    # Older responses predate these keys, hence the defaults.
    graded: int = 0
    correct: int = 0
    revealed: int = 0


class PracticeDailyCounts(PracticeCounts):
    date: str


class PracticeSourceCounts(PracticeCounts):
    source: str


class PracticeCalibration(BaseModel):
    samples: int = 0
    brier_score: float | None = None
    calibration_accuracy_pct: float | None = None
    hypercorrection_traps: int = 0
    lucky_guesses_intercepted: int = 0
    overconfidence_rate: float = 0.0


class DelayedRetentionBucket(BaseModel):
    key: str
    label: str
    samples: int = 0
    hits: int = 0
    rate_pct: float | None = None


class DelayedRetentionMetrics(BaseModel):
    samples: int = 0
    hits: int = 0
    rate_pct: float | None = None
    sufficient_samples: bool = False
    buckets: list[DelayedRetentionBucket] = Field(default_factory=list)


class TransferMasteryMetrics(BaseModel):
    samples: int = 0
    passed: int = 0
    rate_pct: float | None = None
    sufficient_samples: bool = False


class SchedulerCalibrationBin(BaseModel):
    label: str
    samples: int = 0
    predicted_avg_pct: float | None = None
    actual_avg_pct: float | None = None


class SchedulerCalibrationMetrics(BaseModel):
    samples: int = 0
    log_loss: float | None = None
    expected_calibration_error: float | None = None
    sufficient_samples: bool = False
    bins: list[SchedulerCalibrationBin] = Field(default_factory=list)


class LocalExperimentArmMetrics(BaseModel):
    kcs: int = 0
    delayed_samples: int = 0
    delayed_hits: int = 0
    delayed_rate_pct: float | None = None
    transfer_samples: int = 0
    transfer_rate_pct: float | None = None


class LocalExperimentSummary(BaseModel):
    experiment_id: str
    title_zh: str
    title_en: str
    treatment_label_zh: str
    treatment_label_en: str
    control_label_zh: str
    control_label_en: str
    enabled: bool = True
    override: str = "auto"
    treatment: LocalExperimentArmMetrics = Field(default_factory=LocalExperimentArmMetrics)
    control: LocalExperimentArmMetrics = Field(default_factory=LocalExperimentArmMetrics)
    sufficient_samples: bool = False
    min_samples_per_arm: int = 30
    posterior_prob_treatment_better_pct: float | None = None


class TutorGuardMetrics(BaseModel):
    problem_turns: int = 0
    leaked_turns: int = 0
    first_turn_leakage_rate_pct: float | None = None
    try_first_turns: int = 0
    student_try_first_rate_pct: float | None = None
    consistency_mismatches: int = 0


class RoiWeaknessItem(BaseModel):
    kc_id: str
    kc_label: str
    mastery_pct: int = 0
    retrievability_pct: int = 0
    due_cards: int = 0
    lapses: int = 0
    roi_score: float = 0.0
    status: str = "weak"
    action_href: str = "/learning/practice?autostart=daily&limit=5"


class PracticeNorthStar(BaseModel):
    delayed_retention: DelayedRetentionMetrics = Field(default_factory=DelayedRetentionMetrics)
    transfer_mastery: TransferMasteryMetrics = Field(default_factory=TransferMasteryMetrics)
    scheduler_calibration: SchedulerCalibrationMetrics = Field(
        default_factory=SchedulerCalibrationMetrics
    )
    tutor_guard: TutorGuardMetrics = Field(default_factory=TutorGuardMetrics)
    experiments: list[LocalExperimentSummary] = Field(default_factory=list)
    top_roi_weaknesses: list[RoiWeaknessItem] = Field(default_factory=list)


class ExperimentUpdatePayload(BaseModel):
    enabled: bool | None = None
    override: Literal["auto", "treatment", "control"] | None = None


class StagedCardDecisionPayload(BaseModel):
    action: Literal["accept", "discard"]
    edited_question: str | None = Field(default=None, max_length=2000)
    edited_answer: str | None = Field(default=None, max_length=1000)


class StagedCardBatchDecisionPayload(BaseModel):
    draft_ids: list[str] = Field(min_length=1, max_length=50)
    action: Literal["accept", "discard"]


class PracticeAnalytics(BaseModel):
    timezone: str
    days: int
    start_date: str
    end_date: str
    updated_at: float
    daily: list[PracticeDailyCounts]
    sources: list[PracticeSourceCounts]
    totals: PracticeCounts
    calibration: PracticeCalibration = Field(default_factory=PracticeCalibration)
    north_star: PracticeNorthStar = Field(default_factory=PracticeNorthStar)


class AnswerRequest(BaseModel):
    answer: str = Field(default="", max_length=20000)
    language: str = Field(default="zh", max_length=16)
    pyodide_stdout: str | None = Field(default=None, max_length=20000)


class ReferenceRequest(BaseModel):
    phase: Literal["pre_attempt_peek", "post_attempt_flip"] = "pre_attempt_peek"


class ReviewRequest(AnswerRequest):
    self_report: bool = False
    request_id: str = Field(min_length=16, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    version: int = Field(ge=0)
    rating: Rating
    grade_token: str = Field(default="", max_length=80)
    confidence: ConfidenceLevel | None = None
    timezone: str = Field(default="UTC", max_length=64)
    partner_id: str = Field(default="", max_length=80)
    language: str = Field(default="zh", max_length=16)
    response_time_ms: int | None = Field(default=None, ge=0, le=600_000)
    manual_rating: bool = False
    session_run_id: str = Field(default="", max_length=80)
    cram_only: bool = False
    misconception_code: str = Field(default="", max_length=64)


class FluencyOverrideRequest(BaseModel):
    request_id: str = Field(min_length=16, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")


class StudyTargetPayload(BaseModel):
    exam_date: str | None = Field(default=None, max_length=20)
    daily_budget: int | None = Field(default=None, ge=5, le=120)
    new_cards_per_day: int | None = Field(default=None, ge=0, le=100)
    add_extra_new_today: int | None = Field(default=None, ge=1, le=100)
    desired_retention: float | None = Field(default=None, ge=0.75, le=0.97)
    timezone: str = Field(default="UTC", max_length=64)


class VacationModePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: int | None = Field(default=None, ge=1, le=60)
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)
    daily_cap: int = Field(default=0, ge=0, le=20)
    note: str = Field(default="", max_length=80)
    timezone: str = Field(default="UTC", max_length=64)


class VacationResumePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spread_days: int = Field(default=3, ge=2, le=14)
    keep_today: int = Field(default=15, ge=5, le=60)
    timezone: str = Field(default="UTC", max_length=64)


class RoundRecapRequest(BaseModel):
    ids: list[int] = Field(default_factory=list, max_length=100)
    again_ids: list[int] = Field(default_factory=list, max_length=100)
    partner_id: str = Field(default="linyu", max_length=80)
    language: str = Field(default="zh", max_length=16)
    duration_sec: int = Field(default=0, ge=0, le=86400)
    capture_memory: bool = True
    session_run_id: str = Field(default="", max_length=80)


class FeynmanDefuseRequest(BaseModel):
    explanation: str = Field(default="", max_length=4000)
    language: str = Field(default="zh", max_length=16)


def _practice_scope() -> tuple[str, str]:
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.services.workspace.context import current_workspace_id

    return current_account_id(), current_workspace_id()


class CommitRequest(BaseModel):
    include_entry_ids: bool = False
    token: str = Field(min_length=32, max_length=32, pattern=r"^[a-f0-9]+$")


# ---- T14 drafts ------------------------------------------------------------
# A draft is the answer text as it exists *before* it is graded. Scope names the
# surface (practice question vs quiz card) and the key names the exact question,
# so returning to a half-written derivation restores it instead of asking the
# learner to remember where they were.
DraftScope = Literal["practice", "quiz"]


class DraftSaveRequest(BaseModel):
    scope: DraftScope
    key: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_.:-]+$")
    payload: dict = Field(default_factory=dict)
    status: str = Field(default="", max_length=32)
    expected_updated_at: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class DraftItem(BaseModel):
    scope: str
    key: str
    payload: dict
    status: str
    updated_at: float


class DraftReadResponse(BaseModel):
    item: DraftItem | None = None
    items: list[DraftItem] = Field(default_factory=list)


# ---- T15 corrections -------------------------------------------------------
class UndoRequest(BaseModel):
    request_id: str = Field(min_length=16, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")


AppealReason = Literal["condition_missing", "calculation_error", "proof_gap", "other"]


class AppealRequest(BaseModel):
    reason: AppealReason = "other"
    note: str = Field(default="", max_length=2000)
    request_id: str = Field(default="", max_length=100)
    answer: str = Field(default="", max_length=20000)


class AppealItem(BaseModel):
    id: str
    entry_id: int
    reason: str
    note: str
    original_answer: str
    original_rating: str
    original_correct: bool | None = None
    status: str
    created_at: float
    resolved_at: float | None = None


def _validate_timezone(timezone: str) -> tuple[float, float]:
    try:
        return day_bounds(timezone, time.time())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


async def _entry(entry_id: int) -> dict:
    store = get_sqlite_session_store()
    if not await asyncio.to_thread(PracticeStore(store.db_path).is_visible, entry_id):
        raise HTTPException(404, "Question not found")
    entry = await store.get_notebook_entry(entry_id)
    if entry is None:
        raise HTTPException(404, "Question not found")
    from ..question_notebook import _assert_notebook_entry_access

    _assert_notebook_entry_access(entry)
    return entry


# Closed-loop practice requests
class PedagogyModePayload(BaseModel):
    mode: Literal["auto", "direct", "coach"]


class SmartImportExtractPayload(BaseModel):
    target: Literal["mistakes", "bank"] = "mistakes"
    raw_text: str = Field(default="", max_length=60000)
    file_base64: str = Field(default="", max_length=22000000)
    filename: str = Field(default="", max_length=240)
    mime_type: str = Field(default="", max_length=120)
    language: str = Field(default="zh", max_length=16)
    page_start: int | None = Field(default=None, ge=1, le=5000)
    page_end: int | None = Field(default=None, ge=1, le=5000)
    material_id: str = Field(default="", max_length=128)
    locator: int = Field(default=0, ge=0, le=100000)
    bbox: list[int] | None = None
    strict_vision: bool = False


class SmartImportCommitPayload(BaseModel):
    token: str = Field(min_length=4, max_length=80)
    selected_ids: list[str] | None = None
    overrides: list[dict] = Field(default_factory=list)
    target: Literal["mistakes", "bank"] | None = None


class AnnotationToCardPayload(BaseModel):
    quote: str = Field(min_length=4, max_length=4000)
    note: str = Field(default="", max_length=2000)
    material_id: str = Field(default="", max_length=128)
    material_title: str = Field(default="", max_length=300)
    locator: int = Field(default=0, ge=0, le=100000)
    timestamp_seconds: float = Field(default=0.0, ge=0.0, le=86400.0)
    source_kind: Literal["reading", "video"] = "reading"
    image_url: str = Field(default="", max_length=1_500_000)
    language: str = Field(default="zh", max_length=16)


class AnnotationBatchItemInput(BaseModel):
    annotation_id: str = Field(default="", max_length=128)
    kind: str = Field(default="highlight", max_length=32)
    locator: int = Field(default=0, ge=0, le=100000)
    quote: str = Field(default="", max_length=4000)
    note: str = Field(default="", max_length=2000)


class AnnotationBatchPreviewPayload(BaseModel):
    material_id: str = Field(min_length=1, max_length=128)
    material_title: str = Field(default="", max_length=300)
    annotations: list[AnnotationBatchItemInput] = Field(default_factory=list, max_length=80)
    language: str = Field(default="zh", max_length=16)


class AnnotationBatchCommitPayload(BaseModel):
    token: str = Field(min_length=4, max_length=80)
    selected_ids: list[str] | None = None
    overrides: list[dict] = Field(default_factory=list)


class SprintRecallItemPayload(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    expected_answer: str = Field(default="", max_length=4000)
    user_answer: str = Field(default="", max_length=4000)
    locator: int = Field(default=0, ge=0, le=100000)
    subject_id: str = Field(default="", max_length=120)
    knowledge_point_id: str = Field(default="", max_length=160)
    verifier_plugin: str = Field(default="", max_length=80)
    checker: str = Field(default="", max_length=80)


class SprintGradeRecallPayload(BaseModel):
    plan_title: str = Field(default="", max_length=240)
    topic_title: str = Field(default="", max_length=240)
    material_id: str = Field(default="", max_length=128)
    subject_id: str = Field(default="", max_length=120)
    items: list[SprintRecallItemPayload] = Field(default_factory=list, max_length=30)
    language: str = Field(default="zh", max_length=16)


class KaoyanSubjectInput(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    label: str = Field(default="", max_length=120)


class KaoyanAutoPlanPayload(BaseModel):
    subjects: list[KaoyanSubjectInput] = Field(default_factory=list, max_length=12)
    week_start: str = Field(default="", max_length=32)
    language: str = Field(default="zh", max_length=16)


class MicroCheckGeneratePayload(BaseModel):
    user_prompt: str = Field(default="", max_length=4000)
    assistant_answer: str = Field(min_length=10, max_length=24000)
    session_id: str = Field(default="", max_length=128)
    turn_id: str = Field(default="", max_length=128)
    material_id: str = Field(default="", max_length=128)
    material_title: str = Field(default="", max_length=300)
    locator: int = Field(default=0, ge=0, le=100000)
    mode: Literal["choice", "generative"] = "choice"
    language: str = Field(default="zh", max_length=16)


class MicroCheckCommitPayload(BaseModel):
    check_id: str = Field(min_length=4, max_length=80)
    user_answer: str = Field(min_length=1, max_length=1200)
    session_title: str = Field(default="", max_length=300)
    language: str = Field(default="zh", max_length=16)


class TransferChallengePayload(BaseModel):
    user_answer: str = Field(default="", max_length=4000)
    was_correct: bool = False
    mode: Literal["choice", "generative"] = "choice"
    focus_bug: str = Field(default="", max_length=200)
    language: str = Field(default="zh", max_length=16)


class TransferVerifyPayload(BaseModel):
    challenge_id: str = Field(min_length=4, max_length=80)
    answer: str = Field(min_length=1, max_length=1200)


class StepDiagnosePayload(BaseModel):
    steps_text: str = Field(min_length=2, max_length=6000)
    language: str = Field(default="zh", max_length=16)


class MasteryPlacementGeneratePayload(BaseModel):
    path_id: str = Field(min_length=1, max_length=128)
    max_questions: int = Field(default=5, ge=1, le=8)
    language: str = Field(default="zh", max_length=16)


class MasteryPlacementSubmitPayload(BaseModel):
    path_id: str = Field(min_length=1, max_length=128)
    token: str = Field(min_length=4, max_length=80)
    answers: dict[str, str] = Field(default_factory=dict)
    language: str = Field(default="zh", max_length=16)
