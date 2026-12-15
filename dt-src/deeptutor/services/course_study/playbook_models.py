"""Typed schemas for the v1.3.0 Exam Playbook, chapter score weights, NL plan adjustment, and Step-0 recognition drills."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .attempt_models import AttemptSource
from .models import StudyIndex, StudyKey, StudyLanguage, StudyModel

ChapterPriority = Literal["high", "medium", "low"]
ChapterStatus = Literal["focus", "normal", "skipped"]


class PlaybookAnchor(StudyModel):
    material_id: StudyKey
    revision: StudyIndex
    version: int = Field(default=0, ge=0)
    item_id: StudyKey
    paper_title: str
    year: int | None = None
    number: str
    page: StudyIndex
    region_box: list[float] | None = Field(default=None, min_length=4, max_length=4)
    marks: float | None = None
    prompt_excerpt: str = ""


class MotherQuestionSummary(StudyModel):
    item_id: StudyKey
    material_id: StudyKey
    revision: StudyIndex
    version: int = Field(default=0, ge=0)
    paper_title: str
    year: int | None = None
    number: str
    page: StudyIndex
    region_box: list[float] | None = Field(default=None, min_length=4, max_length=4)
    method: str
    marks: float | None = None
    frequency: int = Field(default=1, ge=1)
    prompt_excerpt: str = ""


class ChapterScoreWeight(StudyModel):
    chapter_id: StudyKey
    chapter_number: int | None = None
    label: str
    total_marks: float = Field(default=0.0, ge=0)
    mark_share: float = Field(default=0.0, ge=0, le=1)
    question_count: int = Field(default=0, ge=0)
    paper_occurrences: int = Field(default=0, ge=0)
    priority: ChapterPriority = "medium"
    status: ChapterStatus = "normal"
    weight_multiplier: float = Field(default=1.0, ge=0, le=5.0)
    allocated_minutes: int = Field(default=0, ge=0)
    allocated_days: float = Field(default=0.0, ge=0)
    mother_questions: list[MotherQuestionSummary] = Field(default_factory=list)


class ExamDiagnosticReport(StudyModel):
    total_scored_marks: float = Field(default=0.0, ge=0)
    scored_question_count: int = Field(default=0, ge=0)
    unscored_question_count: int = Field(default=0, ge=0)
    top_focus_chapters: list[str] = Field(default_factory=list)
    priority_summary: str
    adjustment_note: str = ""
    days_budget: int | None = None
    daily_minutes: int | None = None


class RecognitionRule(StudyModel):
    rule_id: StudyKey
    pattern_name: str
    see_cue: str
    do_action: str
    pitfall: str
    frequency: int = Field(default=1, ge=1)
    marks_total: float = Field(default=0.0, ge=0)
    anchors: list[PlaybookAnchor] = Field(default_factory=list)


class SopStep(StudyModel):
    step_number: int = Field(ge=1, le=4)
    title: str
    action: str
    formula_hint: str = ""
    checkpoint: str = ""


class SopWorkedExample(StudyModel):
    anchor: PlaybookAnchor
    question_stem: str
    step_walkthrough: list[str] = Field(min_length=4, max_length=4)
    key_takeaway: str


class SopTemplate(StudyModel):
    template_id: StudyKey
    pattern_name: str
    core_principle: str
    steps: list[SopStep] = Field(min_length=4, max_length=4)
    worked_example: SopWorkedExample


class PlaybookChapter(StudyModel):
    chapter_id: StudyKey
    chapter_number: int | None = None
    title: str
    total_marks: float = Field(default=0.0, ge=0)
    mark_share: float = Field(default=0.0, ge=0, le=1)
    question_count: int = Field(default=0, ge=0)
    priority: ChapterPriority = "medium"
    status: ChapterStatus = "normal"
    allocated_minutes: int = Field(default=0, ge=0)
    recognition_rules: list[RecognitionRule] = Field(default_factory=list)
    sop_templates: list[SopTemplate] = Field(default_factory=list)


class RecognitionDrillOption(StudyModel):
    option_id: StudyKey
    pattern_name: str
    first_move: str
    is_correct: bool = False
    distractor_reason: str = ""


class RecognitionDrillItem(StudyModel):
    drill_id: StudyKey
    anchor: PlaybookAnchor
    chapter_label: str
    stem_preview: str
    marks: float | None = None
    weight_score: float = Field(default=1.0, ge=0)
    recommended_seconds: int = Field(default=3, ge=1, le=60)
    correct_pattern: str
    correct_first_move: str
    cue_highlight: str
    options: list[RecognitionDrillOption] = Field(min_length=2, max_length=6)
    explanation: str


class ExamPlaybook(StudyModel):
    course_title: str
    total_marks: float = Field(default=0.0, ge=0)
    chapter_count: int = Field(default=0, ge=0)
    chapters: list[PlaybookChapter] = Field(default_factory=list)
    triage_deck: list[RecognitionDrillItem] = Field(default_factory=list)


class PlanAdjustmentInput(StudyModel):
    instruction: str = Field(default="", max_length=600)
    language: StudyLanguage = "zh"
    preview_only: bool = False
    reset: bool = False


class AdjustedChapterPlan(StudyModel):
    chapter_id: StudyKey
    chapter_number: int | None = None
    label: str
    status: ChapterStatus = "normal"
    weight_multiplier: float = Field(default=1.0, ge=0, le=5.0)
    mark_share: float = Field(default=0.0, ge=0, le=1)
    allocated_minutes: int = Field(default=0, ge=0)
    allocated_days: float = Field(default=0.0, ge=0)


class PlanAdjustmentState(StudyModel):
    instruction: str
    skipped_chapters: list[int] = Field(default_factory=list)
    skipped_keywords: list[str] = Field(default_factory=list)
    boosted_chapters: list[int] = Field(default_factory=list)
    boosted_keywords: list[str] = Field(default_factory=list)
    days_limit: int | None = None
    daily_minutes: int | None = None
    chapter_plan: list[AdjustedChapterPlan] = Field(default_factory=list)
    reordered_task_sources: list[AttemptSource] = Field(default_factory=list)
    summary: str
    updated_at: float


class SubmitRecognitionDrill(StudyModel):
    drill_id: StudyKey
    source: AttemptSource
    selected_pattern: str = Field(min_length=1, max_length=160)
    selected_first_move: str = Field(default="", max_length=400)
    elapsed_ms: int = Field(ge=0, le=600_000)
    language: StudyLanguage = "zh"


class RecognitionDrillReceipt(StudyModel):
    drill_id: StudyKey
    correct: bool
    within_target: bool
    expected_pattern: str
    expected_first_move: str
    cue_highlight: str
    feedback_reason: str
    ready_for_practice: bool
    streak: int = Field(default=0, ge=0)
    total_checked: int = Field(default=0, ge=0)
    total_correct: int = Field(default=0, ge=0)


class RecognitionStats(StudyModel):
    streak: int = Field(default=0, ge=0)
    total_checked: int = Field(default=0, ge=0)
    total_correct: int = Field(default=0, ge=0)
    fast_correct: int = Field(default=0, ge=0)
