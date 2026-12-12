"""Wire models for practicing one verified item. No checker state in the question."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from .models import (
    StudyIndex,
    StudyKey,
    StudyLanguage,
    StudyModel,
    StudyMutation,
    StudySelection,
    StudySource,
)

AttemptMode = Literal["example", "guided", "independent"]
AttemptVariant = Literal["original", "sibling", "reverse", "delayed"]
AttemptPhase = Literal["working", "submitted", "left"]
ReviewDecision = Literal["understood", "revisit", "dispute"]
WorkLine = Annotated[str, Field(max_length=2000)]


class AttemptSource(StudySource):
    version: StudyIndex
    item_id: StudyKey


class BeginStudyAttempt(StudyModel):
    request_id: StudyKey
    source: AttemptSource
    mode: AttemptMode
    variant: AttemptVariant = "original"
    language: StudyLanguage = "zh"
    prior_result_id: StudyKey | None = None


class StudyWork(StudyModel):
    # Saving between two keystrokes must not trim the student's whitespace.
    model_config = ConfigDict(str_strip_whitespace=False)
    focus: int = Field(default=0, ge=0, le=100)
    responses: dict[StudyKey, WorkLine] = Field(default_factory=dict, max_length=24)
    reasoning: str = Field(default="", max_length=12_000)
    final: str = Field(default="", max_length=4000)


class WriteStudyDraft(StudyMutation):
    work: StudyWork
    check_step: StudyKey | None = None


class HintStudyAttempt(StudyMutation):
    step_id: StudyKey


class SubmitStudyAttempt(StudyMutation):
    work: StudyWork


class ReviewStudyAttempt(StudyMutation):
    decision: ReviewDecision
    comment: str = Field(default="", max_length=2000)


class LeaveStudyAttempt(StudyModel):
    request_id: StudyKey
    base_version: int | None = Field(default=None, ge=0)
    work: StudyWork | None = None


class StudyAttemptExit(StudyModel):
    attempt_id: StudyKey
    status: Literal["left"] = "left"


class AttemptArea(StudyModel):
    area_id: StudyKey
    page: int
    kind: Literal["figure", "table"]


class AttemptImage(StudyModel):
    png: str


class StudyAttemptGiven(StudyModel):
    number: str
    use: Literal["shared", "given", "result"]
    prompt: str
    conditions: str
    carried: str | None = None


class StudyAttemptQuestion(StudyModel):
    number: str
    page: int
    prompt: str
    conditions: str
    given: list[StudyAttemptGiven]
    areas: list[AttemptArea]
    vertices: list[tuple[float, float]] | None = None


class AttemptCheck(StudyModel):
    step_id: str
    outcome: Literal["match", "mismatch", "unknown", "missing"]
    message: str
    observed: str


class StudyAttemptResult(StudyModel):
    status: Literal["verified", "result_only", "revise", "review"]
    checks: list[AttemptCheck]
    first_difference: AttemptCheck | None = None
    summary: str
    scope: str
    independent: bool
    first_exposure: bool
    help_count: int
    decision: ReviewDecision | None = None
    comment: str = ""


class StudyAttemptStep(StudyModel):
    step_id: str
    prompt: str
    hints: list[str]
    basis: str | None = None
    explanation: str | None = None
    latest_check: AttemptCheck | None = None


class MappingFigure(StudyModel):
    # Two-dimensional readings only. The renderer does not evaluate expressions.
    points: list[tuple[float, float]]
    offset: int
    factor: int
    given_axis: str
    target_axis: str


class StudyAttemptGuide(StudyModel):
    method: str
    goal: str
    distinguish: str
    principle: str
    steps: list[StudyAttemptStep]
    variants: list[AttemptVariant]
    compact: str | None = None
    alternate: str | None = None
    variation: str | None = None
    solution: StudySelection | None = None
    rubric: StudySelection | None = None
    diagram: MappingFigure | None = None


class StudyAttemptView(StudyModel):
    attempt_id: StudyKey
    version: int
    source: AttemptSource
    mode: AttemptMode
    variant: AttemptVariant
    status: AttemptPhase
    question: StudyAttemptQuestion
    work: StudyWork
    updated_at: float
    guide: StudyAttemptGuide | None = None
    result: StudyAttemptResult | None = None
    superseded: bool = False
