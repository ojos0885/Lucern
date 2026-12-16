"""An editable, course-local review order and an answer-free progress report."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field, model_validator

from .attempt_models import AttemptMode, AttemptPhase, AttemptSource, AttemptVariant, ReviewDecision
from .models import (
    ReadingRecall,
    RecallRating,
    StudyIndex,
    StudyKey,
    StudyModel,
    StudyMutation,
    StudySource,
)
from .playbook_models import (
    PlanAdjustmentInput,
    PlanAdjustmentState,
    RecognitionDrillReceipt,
    RecognitionStats,
    SubmitRecognitionDrill,
)


class CourseReadingPoint(StudySource):
    locator: StudyIndex
    zoom: float = Field(default=1, ge=0.75, le=2.25)
    lesson_id: str | None = Field(default=None, min_length=1, max_length=180)


class CourseReviewBudget(StudyModel):
    minutes: int = Field(default=30, ge=0, le=720, strict=True)
    exam_on: date | None = Field(default=None, ge=date(1900, 1, 1), le=date(2200, 12, 31))


class SaveReadingRecall(StudyModel):
    note_id: StudyKey
    card_id: StudyKey
    rating: RecallRating | None = None
    selection: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def single_observation(self):
        if (self.rating is None) == (self.selection is None):
            raise ValueError("Send either a self-rating or a reading choice.")
        return self


class UpdateCourseProgress(StudyMutation):
    # Separate compare-and-swap counters keep scrolling from overwriting a
    # budget edit, and vice versa. An omitted field never clears the other.
    reading: CourseReadingPoint | None = None
    budget: CourseReviewBudget | None = None
    # Old requests must keep their original idempotency fingerprint.
    recall: SaveReadingRecall | None = Field(default=None, exclude_if=lambda v: v is None)
    plan_adjustment: PlanAdjustmentInput | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    recognition: SubmitRecognitionDrill | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def one_change(self):
        if (
            sum(
                v is not None
                for v in (
                    self.reading,
                    self.budget,
                    self.recall,
                    self.plan_adjustment,
                    self.recognition,
                )
            )
            != 1
        ):
            raise ValueError(
                "Update one reading position, time budget, note review, plan adjustment or recognition drill."
            )
        return self


class CourseProgressUpdateReceipt(StudyModel):
    # Return only the acknowledged revision. A reading location update should
    # not hydrate the whole paper shelf or history on every page turn.
    version: int
    saved_at: float
    recall: ReadingRecall | None = Field(default=None, exclude_if=lambda v: v is None)
    plan_adjustment: PlanAdjustmentState | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    recognition: RecognitionDrillReceipt | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class ConfirmCourseReviewPlan(StudyMutation):
    catalog_key: StudyKey
    order: list[AttemptSource] = Field(min_length=1, max_length=500)


class WithdrawCourseReviewPlan(StudyMutation):
    plan_id: StudyKey


class CourseReviewPlan(StudyModel):
    version: int = 0
    plan_id: StudyKey | None = None
    confirmed_at: float | None = None
    # Only validated, visible entries; never return an outdated document label.
    order: list[AttemptSource] = Field(default_factory=list)
    needs_review: bool = False


class CoursePracticeVisit(StudyModel):
    attempt_id: StudyKey
    source: AttemptSource
    number: str
    mode: AttemptMode
    variant: AttemptVariant
    status: AttemptPhase
    updated_at: float
    first_exposure: bool
    focus: int
    steps: int
    help_count: int
    outcome: Literal["verified", "result_only", "revise", "review"] | None = None
    first_difference: int | None = None
    message: str = ""
    decision: ReviewDecision | None = None
    delayed: bool = False
    superseded: bool = False
    can_carry: bool = False


class CourseReviewCounts(StudyModel):
    # Count distinct reviewed originals for coverage. Other counts describe
    # attempts, not a mastery estimate or grade for a whole paper.
    available: int = 0
    opened: int = 0
    examples: int = 0
    with_help: int = 0
    used_hints: int = 0
    independent: int = 0
    originals_submitted: int = 0
    originals_verified: int = 0
    verified: int = 0
    fresh: int = 0
    fresh_verified: int = 0
    transfer_verified: int = 0
    delayed: int = 0
    delayed_verified: int = 0


ReviewReason = Literal[
    "resume",
    "review_error",
    "compare",
    "retry",
    "start",
    "try_alone",
    "transfer",
    "delayed",
    "repeat",
    "waiting",
]


class CourseReviewTask(StudyModel):
    source: AttemptSource
    identity: StudyKey
    reason: ReviewReason
    minutes: int
    mode: AttemptMode
    variant: AttemptVariant
    # Continue a draft or compare a past submission. Omit for a fresh sheet.
    attempt_id: StudyKey | None = None
    latest: CoursePracticeVisit | None = None
    due_at: float | None = None
    in_plan: bool = False
    today: bool = False


class CourseStudyProgress(StudyModel):
    catalog_key: StudyKey
    budget: CourseReviewBudget
    budget_version: int
    reading: CourseReadingPoint | None = None
    reading_version: int
    read_at: float | None = None
    plan: CourseReviewPlan
    counts: CourseReviewCounts
    tasks: list[CourseReviewTask]
    history: list[CoursePracticeVisit]
    history_count: int
    today_minutes: int
    days_left: int | None = None
    server_time: float
    path_schedule: bool = False
    plan_adjustment: PlanAdjustmentState | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    plan_adjustment_version: int = 0
    recognition_stats: RecognitionStats | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
