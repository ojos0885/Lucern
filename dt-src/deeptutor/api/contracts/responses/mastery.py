"""Response fields serialized by the mastery API."""

from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from deeptutor.learning.models import (
    CbmConfidence,
    DisciplineFamily,
    KaoyanTrack,
    KnowledgeTier,
    KnowledgeType,
    LearnerProfile,
    LearningModule,
    MasteryEvent,
    MasteryTier,
    PathKind,
    ReviewStrategyTemplate,
    SourceSliceRef,
    StopLineSpec,
    TemplateQuality,
    TopicMetadata,
    TopicSource,
)
from deeptutor.learning.whiteboard_compiler import (
    LessonPhaseLiteral,
    WhiteboardLessonDeck,
    WhiteboardLessonFrame,
    WhiteboardNarration,
    WhiteboardQuickCheckSpec,
    WhiteboardSourceMode,
)

from . import ResponsePayload


class ListTopicsResponseTopicsItemNext(ResponsePayload):
    action: str
    forgetting_risk: int | float
    gate: str
    knowledge_point_id: str
    knowledge_point_name: str
    knowledge_point_type: str
    mastery: int | float
    module_id: str
    module_name: str
    pending_prompt: str
    reason: str
    session_id: str
    status: str
    threshold: int | float


class ListTopicsResponseTopicsItemReviewSettings(ResponsePayload):
    desired_retention: int | float
    scope: str


class ListTopicsResponseTopicsItemReviewsItem(ResponsePayload):
    desired_retention: int | float
    due: bool
    due_at: int | float
    evidence_id: str
    evidence_source: str
    forgetting_risk: int | float
    id: str
    knowledge_point_id: str
    lapse_count: int
    priority: int
    reason: str
    recent_failure: bool
    retrievability: int | float
    stability: int | float


class ListTopicsResponseTopicsItem(ResponsePayload):
    atlas_subject_id: str | None = None
    content_workspace_id: str | None = None
    content_workspace_name: str | None = None
    grade_band: str | None = None
    learner_profile: LearnerProfile | None
    metadata: TopicMetadata
    name: str
    next: ListTopicsResponseTopicsItemNext
    path_id: str
    path_kind: PathKind = "curriculum"
    path_revision: int
    placement_completed: bool = False
    placement_exempted_count: int = 0
    review_settings: ListTopicsResponseTopicsItemReviewSettings
    reviews: list[ListTopicsResponseTopicsItemReviewsItem]
    session_count: int
    sources: list[TopicSource]
    sprint_deliverable: str = ""
    updated_at: int | float
    weak_prereq_count: int = 0


class ListTopicsResponse(ResponsePayload):
    topics: list[ListTopicsResponseTopicsItem]


class ListTopicIndexResponseTopicsItem(ResponsePayload):
    content_workspace_id: str | None = None
    content_workspace_name: str | None = None
    emoji: str | None = None
    name: str
    path_id: str | None = None


class ListTopicIndexResponse(ResponsePayload):
    topics: list[ListTopicIndexResponseTopicsItem]


class GenerateTopicRouteResponseCoverageMissingItem(ResponsePayload):
    document: str
    label: str


class GenerateTopicRouteResponseCoverage(ResponsePayload):
    covered: int
    documents: int
    missing: list[GenerateTopicRouteResponseCoverageMissingItem]
    reported: bool


class GenerateTopicRouteResponse(ResponsePayload):
    coverage: GenerateTopicRouteResponseCoverage
    description: str
    discarded_module_count: int
    module_limit: int
    modules: list[LearningModule]
    path_kind: PathKind = "curriculum"
    sources: list[TopicSource]
    sprint_deliverable: str = ""


class CreateTopicResponseLearnerProfileOption1(ResponsePayload):
    kaoyan_track: KaoyanTrack | None = None
    notes: str
    preferences: str
    prior_knowledge: str
    target_level: str
    teaching_strategy: Literal["probe_first"] | Literal["teach_first"] = None
    time_budget: str
    updated_at: int | float


class CreateTopicResponseMapCounts(ResponsePayload):
    learning: int | float
    mastered: int | float
    new: int | float
    total: int | float


class CreateTopicResponseMapModulesItemKnowledgePointsItem(ResponsePayload):
    acquisition_score: int | float = None
    decay_warning: bool = None
    deferred: bool = None
    id: str
    live_mastery: int | float = None
    mastery: int | float
    mastery_source: Literal[""] | Literal["system"] | Literal["learner"]
    name: str
    override_note: str
    prerequisite_ids: list[str]
    retention_state: (
        Literal["new"]
        | Literal["learning"]
        | Literal["verified"]
        | Literal["pending_confirmation"]
        | Literal["decay_warning"]
        | Literal["decaying"]
        | Literal["familiar"]
    ) = None
    review_lapse_streak: int | float = None
    status: Literal["new"] | Literal["learning"] | Literal["mastered"]
    topic_source_ids: list[str]
    type: str


class CreateTopicResponseMapModulesItem(ResponsePayload):
    boss_best_score_pct: int | float | None = None
    boss_checkpoint_passed: bool = None
    gain_delta_pct: int | float | None = None
    id: str
    knowledge_points: list[CreateTopicResponseMapModulesItemKnowledgePointsItem]
    mastered: int | float
    name: str
    objective: str
    order: int | float
    pretest_score_pct: int | float | None = None
    source_slices: list[SourceSliceRef] = Field(default_factory=list)
    stop_line: StopLineSpec | None = None
    total: int | float


class CreateTopicResponseMap(ResponsePayload):
    complete: bool
    counts: CreateTopicResponseMapCounts
    due_reviews: int | float
    modules: list[CreateTopicResponseMapModulesItem]
    name: str
    path_kind: PathKind = "curriculum"
    sprint_deliverable: str = ""


class CreateTopicResponseReviewSettingsStrategyOption1(ResponsePayload):
    builtin: bool
    desired_retention: float | None
    intervals: dict[str, list[int]]
    name: str
    template_id: str


class CreateTopicResponseReviewSettings(ResponsePayload):
    desired_retention: int | float
    scope: Literal["path"]
    strategy: CreateTopicResponseReviewSettingsStrategyOption1 | None = None


class CreateTopicResponseReviewsItem(ResponsePayload):
    desired_retention: int | float
    due: bool
    due_at: int | float
    evidence_id: str = None
    evidence_source: str = None
    forgetting_risk: int | float
    id: str
    knowledge_point_id: str
    knowledge_point_name: str
    knowledge_type: str
    lapse_count: int
    priority: int
    reason: str
    recent_failure: bool
    retrievability: int | float
    stability: int | float


class CreateTopicResponse(ResponsePayload):
    atlas_subject_id: str | None = None
    content_workspace_id: str | None = None
    content_workspace_name: str | None = None
    grade_band: str | None = None
    learner_profile: CreateTopicResponseLearnerProfileOption1 | None
    map: CreateTopicResponseMap
    metadata: TopicMetadata
    name: str
    next: ListTopicsResponseTopicsItemNext
    path_id: str
    path_kind: PathKind = "curriculum"
    path_revision: int
    placement_completed: bool = False
    placement_exempted_count: int = 0
    review_settings: CreateTopicResponseReviewSettings = None
    reviews: list[CreateTopicResponseReviewsItem]
    session_count: int
    sources: list[TopicSource]
    sprint_deliverable: str = ""
    updated_at: int | float
    weak_prereq_count: int = 0


GetTopicResponse = ListTopicsResponseTopicsItem


UpdateLearnerProfileResponse = ListTopicsResponseTopicsItem


GetReviewSettingsResponse = ListTopicsResponseTopicsItemReviewSettings


UpdateReviewSettingsResponse = CreateTopicResponse


class ListReviewStrategiesResponse(ResponsePayload):
    strategies: list[ReviewStrategyTemplate]


GetReviewStrategyResponse = ReviewStrategyTemplate


UpdateReviewStrategyResponse = ReviewStrategyTemplate


class DeleteReviewStrategyResponse(ResponsePayload):
    deleted: bool


UpdatePathReviewStrategyResponse = CreateTopicResponse


EditTopicMapResponse = CreateTopicResponse


class SetLearnerOverrideResponseMapCounts(ResponsePayload):
    learning: int
    mastered: int
    new: int
    total: int


class SetLearnerOverrideResponseMapModulesItemKnowledgePointsItem(ResponsePayload):
    acquisition_score: int | float = None
    decay_warning: bool = None
    deferred: bool = None
    id: str
    live_mastery: int | float = None
    mastery: int | float
    mastery_source: Literal[""] | Literal["system"] | Literal["learner"]
    name: str
    override_note: str
    prerequisite_ids: list[str]
    retention_state: (
        Literal["new"]
        | Literal["learning"]
        | Literal["verified"]
        | Literal["pending_confirmation"]
        | Literal["decay_warning"]
        | Literal["decaying"]
        | Literal["familiar"]
    ) = None
    review_lapse_streak: int = None
    status: Literal["new"] | Literal["learning"] | Literal["mastered"]
    topic_source_ids: list[str]
    type: str


class SetLearnerOverrideResponseMapModulesItem(ResponsePayload):
    boss_best_score_pct: int | float | None = None
    boss_checkpoint_passed: bool = None
    gain_delta_pct: int | float | None = None
    id: str
    knowledge_points: list[SetLearnerOverrideResponseMapModulesItemKnowledgePointsItem]
    mastered: int
    name: str
    objective: str
    order: int
    pretest_score_pct: int | float | None = None
    source_slices: list[SourceSliceRef] = Field(default_factory=list)
    stop_line: StopLineSpec | None = None
    total: int


class SetLearnerOverrideResponseMap(ResponsePayload):
    complete: bool
    counts: SetLearnerOverrideResponseMapCounts
    due_reviews: int
    modules: list[SetLearnerOverrideResponseMapModulesItem]
    name: str
    path_kind: PathKind = "curriculum"
    sprint_deliverable: str = ""


class SetLearnerOverrideResponse(ResponsePayload):
    map: SetLearnerOverrideResponseMap
    path_revision: int
    status: str


class ListTopicSessionsResponseSessionsItem(ResponsePayload):
    active_turn_id: str
    archived: bool
    created_at: int | float
    has_pending_question: bool
    last_message: str
    message_count: int
    pinned: bool
    session_id: str
    status: str
    title: str
    updated_at: int | float


class ListTopicSessionsResponse(ResponsePayload):
    path_id: str
    sessions: list[ListTopicSessionsResponseSessionsItem]


class SetSessionModeResponse(ResponsePayload):
    mode: str
    session_id: str


class GetTopicAskHintResponse(ResponsePayload):
    generated_at: int | float
    hint: str = None
    knowledge_point_id: str


class ListAllProgressResponseErrorsItem(ResponsePayload):
    book_id: str
    error: str


class ListAllProgressResponseSummariesItem(ResponsePayload):
    avg_mastery_pct: int | float
    book_id: str
    current_stage: str
    kp_count: int | float
    modules_count: int | float
    name: str
    updated_at: int | float


class ListAllProgressResponse(ResponsePayload):
    errors: list[ListAllProgressResponseErrorsItem]
    summaries: list[ListAllProgressResponseSummariesItem]


class GetProgressResponseModulesItemKnowledgePointsItem(ResponsePayload):
    id: str
    name: str
    required_visual_tasks: list[str] = None
    type: str


class GetProgressResponseModulesItem(ResponsePayload):
    id: str
    knowledge_points: list[GetProgressResponseModulesItemKnowledgePointsItem]
    name: str
    order: int | float
    pass_threshold: int | float
    source_slices: list[SourceSliceRef] = Field(default_factory=list)
    stop_line: StopLineSpec | None = None


class GetProgressResponsePendingQuestion(ResponsePayload):
    prompt: str
    question_id: str
    question_type: str


class GetProgressResponse(ResponsePayload):
    book_id: str
    current_module_id: str = None
    current_stage: str = None
    mastery_levels: dict[str, int | float]
    modules: list[GetProgressResponseModulesItem]
    path_kind: PathKind = "curriculum"
    pending_question: GetProgressResponsePendingQuestion | None = None
    sprint_deliverable: str = ""


class GetProgressMapResponse(ResponsePayload):
    book_id: str
    map: CreateTopicResponseMap
    name: str
    next: ListTopicsResponseTopicsItemNext
    path_kind: PathKind = "curriculum"
    path_revision: int | float
    sprint_deliverable: str = ""


class GetProgressBoardResponseCardsItemPosition(ResponsePayload):
    column: int | float
    row: int | float


class GetProgressBoardResponseCardsItem(ResponsePayload):
    decay_warning: bool
    id: str
    live_mastery: int | float = None
    mastery_level: int | float
    module_id: str
    module_name: str
    name: str
    next_review_at: int | float | None
    position: GetProgressBoardResponseCardsItemPosition
    retention_state: (
        Literal["new"]
        | Literal["learning"]
        | Literal["verified"]
        | Literal["pending_confirmation"]
        | Literal["decay_warning"]
        | Literal["decaying"]
        | Literal["familiar"]
    ) = None
    review_lapse_streak: int
    status: Literal["new"] | Literal["learning"] | Literal["mastered"]
    type: str


class GetProgressBoardResponseModulesItem(ResponsePayload):
    cards: list[GetProgressBoardResponseCardsItem]
    id: str
    mastered: int | float
    name: str
    order: int | float
    total: int | float


class GetProgressBoardResponse(ResponsePayload):
    book_id: str
    cards: list[GetProgressBoardResponseCardsItem]
    modules: list[GetProgressBoardResponseModulesItem]
    name: str
    path_revision: int | float


class GetObjectiveReportResponse(ResponsePayload):
    book_id: str


class GetProgressEventsResponse(ResponsePayload):
    book_id: str
    events: list[MasteryEvent]


class GetProgressSessionsResponse(ResponsePayload):
    book_id: str
    session_ids: list[str]


class InitModulesResponse(ResponsePayload):
    module_count: int
    path_revision: int
    status: str


ImportFromBookResponse = InitModulesResponse


class RenameProgressResponse(ResponsePayload):
    name: str
    path_revision: int
    status: str


class DeleteProgressResponse(ResponsePayload):
    status: str


SkipPendingQuestionResponse = DeleteProgressResponse


class RedoProgressResponse(ResponsePayload):
    path_revision: int
    status: str


class GenerateFromNotebookResponseModulesItemKnowledgePointsItem(ResponsePayload):
    client_ref: str = None
    id: str
    module_id: str
    name: str
    prerequisite_ids: list[str] = None
    prerequisite_refs: list[str] = None
    topic_source_ids: list[str] = None
    topic_source_refs: list[str] = None
    type: str


class GenerateFromNotebookResponseModulesItem(ResponsePayload):
    id: str
    knowledge_points: list[GenerateFromNotebookResponseModulesItemKnowledgePointsItem]
    name: str
    order: int | float
    pass_threshold: int | float = None


class GenerateFromNotebookResponse(ResponsePayload):
    module_count: int
    modules: list[GenerateFromNotebookResponseModulesItem]
    path_revision: int
    status: str


GenerateFromReadingResponse = InitModulesResponse


class GetLearningProposalResponsePayload(ResponsePayload):
    kind: Literal["study_plan", "mastery_course"]
    proposal_id: str
    summary: str
    title: str


class GetLearningProposalResponseResultOption1(ResponsePayload):
    created_id: str
    kind: Literal["study_plan", "mastery_course"]
    kp_count: int
    module_count: int
    path_id: str
    route: str
    title: str


class GetLearningProposalResponse(ResponsePayload):
    applied_at: int | float | None
    created_at: int | float
    kind: Literal["study_plan", "mastery_course"]
    payload: GetLearningProposalResponsePayload
    proposal_id: str
    result: GetLearningProposalResponseResultOption1 | None
    status: Literal["pending", "applying", "applied"]
    summary: str
    title: str


class ApplyLearningProposalResponse(ResponsePayload):
    already_applied: bool
    created_id: str = None
    kind: str = None
    kp_count: int = None
    module_count: int = None
    ok: bool
    path_id: str = None
    proposal_id: str
    route: str = None
    title: str = None


class VerifyStopLineResponse(ResponsePayload):
    feedback: str
    missing_criterion: str = ""
    module_id: str
    passed: bool
    stop_line: StopLineSpec
    suggest_advance: bool


# ── Phase 1 Strictly Typed DTOs (Zero `dict[str, Any]`) ─────────────────────


class StrictMasteryPayload(ResponsePayload):
    """Strictly typed Phase 1 DTO base disallowing untyped extra fields."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class StepScaffoldRubricItemView(StrictMasteryPayload):
    id: str = ""
    point_zh: str
    required: bool = True


class StepScaffoldStepView(StrictMasteryPayload):
    """Server-safe step view without `expected_answer` exposure in L1/L2."""

    step_id: str
    step_index: int = Field(ge=1)
    kc_id: str
    prompt_zh: str
    prompt_en: str = ""
    answer_type: Literal["numeric", "symbolic", "equation", "choice", "short"]
    options: list[str] | dict[str, str] = Field(default_factory=list)
    quantity_kind: Literal["default", "temp_point", "temp_diff"] = "default"
    enforce_target_unit: bool = False
    unit_suffix: str | None = None
    completed: bool = False
    hint_level_used: int = Field(default=0, ge=0, le=3)
    max_hints: int = Field(default=3, ge=0, le=3)
    action_zh: str = ""
    why_zh: str = ""
    worked_answer: str | None = None


class StepScaffoldSessionResponse(StrictMasteryPayload):
    """OATutor-style L0/L1/L2 step-scaffold session response."""

    session_id: str
    path_id: str
    problem_id: str
    atlas_kc_id: str
    subject_id: str
    unit_id: str = ""
    kc_name_zh: str = ""
    mode: Literal["L0", "L1", "L2"]
    phase: Literal[
        "p1_hook",
        "p2_build",
        "p3_l0_demo",
        "p4_l1_scaffold",
        "p5_l2_transfer",
    ]
    discipline_family: DisciplineFamily = "math"
    mastery_tier: MasteryTier = "unseen"
    stem_zh: str
    stem_en: str = ""
    angle: str = ""
    unseen: bool = False
    explicit_worked_example_mode: bool = False
    can_use_hints: bool = True
    cbm_required: bool = False
    current_step_index: int = Field(default=0, ge=0)
    total_steps: int = Field(default=0, ge=0)
    completed_step_ids: list[str] = Field(default_factory=list)
    hint_levels_used: dict[str, int] = Field(default_factory=dict)
    steps: list[StepScaffoldStepView] = Field(default_factory=list)
    concept_rubric: list[StepScaffoldRubricItemView] = Field(default_factory=list)
    completed: bool = False
    independent_pass: bool = False
    visualizer_engine: str = ""
    visualizer_template_id: str = ""
    visualizer_html: str = ""
    diagram_svg: str = ""
    remix_available: bool = False
    recommended_remix_seed: int | None = None
    kaoyan_enrichment: KaoyanEnrichmentSummary | None = None

    @model_validator(mode="after")
    def _enforce_no_answer_leak_in_l1_l2(self) -> StepScaffoldSessionResponse:
        if self.mode in ("L1", "L2"):
            self.explicit_worked_example_mode = False
            for step in self.steps:
                step.worked_answer = None
                if not step.completed:
                    step.action_zh = ""
                    step.why_zh = ""
            if self.mode == "L2":
                self.can_use_hints = False
                self.cbm_required = True
                for step in self.steps:
                    step.max_hints = 0
        return self


class StepScaffoldStartRequest(StrictMasteryPayload):
    atlas_kc_id: str = Field(..., min_length=1, max_length=160)
    mode: Literal["L0", "L1", "L2"] = "L1"
    seed: int = Field(default=0, ge=0)
    language: Literal["zh", "en"] = "zh"


class StepSubmitRequest(StrictMasteryPayload):
    session_id: str = Field(min_length=1, max_length=128)
    step_id: str = Field(min_length=1, max_length=128)
    answer: str = Field(default="", max_length=2000)
    confidence: CbmConfidence | None = None
    sub_scaffold_answer: str | None = Field(default=None, max_length=1000)
    language: Literal["zh", "en"] = "zh"


class StepSubmitResponse(StrictMasteryPayload):
    session_id: str
    step_id: str
    step_index: int = Field(ge=1)
    is_correct: bool
    sub_scaffold_correct: bool | None = None
    hint_level_used: int = Field(default=0, ge=0, le=3)
    misconception_code: str = ""
    misconception_tag_zh: str = ""
    bridge_zh: str = ""
    bridge_en: str = ""
    feedback_zh: str = ""
    feedback_en: str = ""
    grading_tier: str = ""
    next_step_index: int = Field(default=0, ge=0)
    session_completed: bool = False
    independent_pass: bool = False
    mastery_updated: bool = False
    mastery_tier: MasteryTier = "unseen"
    verified_attempts_incremented: bool = False
    assisted: bool = False
    phase: Literal[
        "p1_hook",
        "p2_build",
        "p3_l0_demo",
        "p4_l1_scaffold",
        "p5_l2_transfer",
    ] = "p4_l1_scaffold"
    rollback_target_phase: Literal["", "p2_build", "p4_l1_scaffold"] = ""
    rollback_step_index: int | None = None
    confidence: CbmConfidence | None = None
    cbm_quadrant: str = ""
    fire_credited_labels: list[str] = Field(default_factory=list)
    fire_credited_kp_ids: list[str] = Field(default_factory=list)


class StepHintRequest(StrictMasteryPayload):
    session_id: str = Field(min_length=1, max_length=128)
    step_id: str = Field(min_length=1, max_length=128)
    level: Literal[1, 2, 3] | None = None
    sub_answer: str | None = Field(default=None, max_length=1000)
    language: Literal["zh", "en"] = "zh"


class StepHintResponse(StrictMasteryPayload):
    session_id: str
    step_id: str
    step_index: int = Field(ge=1)
    level: Literal[1, 2, 3]
    kind: Literal["text_hint", "sub_scaffold", "worked_step"]
    prompt_zh: str
    prompt_en: str = ""
    sub_answer_type: Literal["", "numeric", "symbolic", "equation", "choice", "short"] = ""
    sub_options: list[str] | dict[str, str] = Field(default_factory=list)
    quantity_kind: Literal["default", "temp_point", "temp_diff"] = "default"
    enforce_target_unit: bool = False
    unit_suffix: str | None = None
    sub_answer_checked: bool | None = None
    sub_answer_correct: bool | None = None
    worked_step: str | None = None
    why_zh: str = ""
    hint_level_used: int = Field(ge=1, le=3)
    mastery_blocked: bool = True

    @model_validator(mode="after")
    def _enforce_worked_step_level3_only(self) -> StepHintResponse:
        if self.level != 3 or self.kind != "worked_step":
            self.worked_step = None
        if self.hint_level_used > 0:
            self.mastery_blocked = True
        return self


class DailyTaskItemResponse(StrictMasteryPayload):
    task_id: str
    kp_id: str
    title_zh: str
    bucket: Literal["m0_patch", "new_lesson", "interleave_review", "delayed_recall"]
    tag_zh: str
    est_minutes: int = Field(default=10, ge=1)
    quadrant: Literal["high_yield_weak", "high_yield_decaying", "core_new", "low_yield_defer"] = "core_new"
    retention_pct: int | None = None
    recommended_action: Literal["learn_whiteboard", "zen_practice", "review_notes"] = "learn_whiteboard"
    action_href: str = ""
    completed: bool = False


class PacingKpiSummaryResponse(StrictMasteryPayload):
    plan_progress_pct: int = Field(default=0, ge=0, le=100)
    exam_countdown_days: int | None = None
    weekly_days: int = Field(default=5, ge=1, le=7)
    weekly_minutes: int = Field(default=180, ge=0)
    today_done_count: int = Field(default=0, ge=0)
    today_total_count: int = Field(default=0, ge=0)
    today_remaining_minutes: int = Field(default=0, ge=0)
    fire_saved_reviews_7d: int = Field(default=0, ge=0)


class PacingGanttStageResponse(StrictMasteryPayload):
    stage_id: str
    unit_id: str | None = None
    label_zh: str
    start_date: str
    end_date: str
    progress_pct: int = Field(default=0, ge=0, le=100)
    status: Literal["completed", "active", "upcoming", "compressed"] = "upcoming"


class FivePhaseMilestoneResponse(StrictMasteryPayload):
    phase_index: Literal[1, 2, 3, 4, 5]
    label_zh: str
    status: Literal["done", "current", "pending"] = "pending"
    target_date: str | None = None


class DailyPlanSlotResponse(StrictMasteryPayload):
    day_index: int = Field(ge=1, le=7)
    iso_date: str = ""
    weekday_slot: Literal["mon", "tue", "wed", "thu", "fri", "weekend"] = "mon"
    is_today: bool = False
    budget_minutes: int = Field(ge=0)
    buckets: dict[str, int] = Field(default_factory=dict)
    m0_patch_kcs: list[str] = Field(default_factory=list)
    new_lesson_kcs: list[str] = Field(default_factory=list)
    interleave_review_kcs: list[str] = Field(default_factory=list)
    delayed_recall_kcs: list[str] = Field(default_factory=list)
    unit_checkpoint_id: str | None = None
    why_scheduled_zh: str = ""
    why_scheduled_en: str = ""
    tasks: list[DailyTaskItemResponse] = Field(default_factory=list)


class WeeklyPacingPlanResponse(StrictMasteryPayload):
    path_id: str = ""
    subject_id: str
    week_start: str
    today_iso: str = ""
    study_goal: Literal["sync_class", "self_study", "remediate_gaps", "exam_sprint"]
    weekly_minutes_budget: int = Field(ge=60, le=1200)
    study_days_per_week: int = Field(default=5, ge=2, le=7)
    daily_budget_minutes: int = Field(ge=1)
    target_exam_date: str | None = None
    current_school_unit_id: str | None = None
    active_unfolded_tiers: list[KnowledgeTier] = Field(default_factory=lambda: ["A", "B", "C"])
    overdue_cap_applied: bool = False
    deferred_overdue_count: int = Field(default=0, ge=0)
    deferred_c_tier_kcs: list[str] = Field(default_factory=list)
    burnout_rescheduled: bool = False
    burnout_notice_zh: str = ""
    burnout_notice_en: str = ""
    kaoyan_track: KaoyanTrack | None = None
    kaoyan_track_active_count: int | None = Field(default=None, ge=0)
    kaoyan_track_pruned_count: int | None = Field(default=None, ge=0)
    kaoyan_track_notice_zh: str = ""
    kaoyan_track_notice_en: str = ""
    kaoyan_pruned_kc_ids: list[str] = Field(default_factory=list)
    kpi_summary: PacingKpiSummaryResponse = Field(default_factory=PacingKpiSummaryResponse)
    gantt_stages: list[PacingGanttStageResponse] = Field(default_factory=list)
    five_phase_milestones: list[FivePhaseMilestoneResponse] = Field(default_factory=list)
    days: list[DailyPlanSlotResponse] = Field(default_factory=list)


class PacingPreferencesUpdateRequest(StrictMasteryPayload):
    study_goal: Literal["sync_class", "self_study", "remediate_gaps", "exam_sprint"] | None = None
    weekly_minutes_budget: int | None = Field(default=None, ge=60, le=1200)
    study_days_per_week: int | None = Field(default=None, ge=2, le=7)
    target_exam_date: str | None = None
    current_school_unit_id: str | None = None
    active_unfolded_tiers: list[KnowledgeTier] | None = Field(default=None, min_length=1)
    kaoyan_track: KaoyanTrack | None = None


class AtlasOutlineSubKcNode(StrictMasteryPayload):
    sub_kc_id: str
    name_zh: str
    kp_type: KnowledgeType
    tier: KnowledgeTier = "A"
    est_minutes: int = Field(default=6, ge=1)
    difficulty_tier: int = Field(default=3, ge=1, le=5)
    is_placement_anchor: bool = False
    template_quality: TemplateQuality = "generic"
    prerequisite_ids: list[str] = Field(default_factory=list)
    soft_reference_ids: list[str] = Field(default_factory=list)
    mastery_tier: MasteryTier = "unseen"


class AtlasOutlineTopicNode(StrictMasteryPayload):
    topic_id: str
    unit_id: str
    title_zh: str
    textbook_section: str = ""
    est_minutes: int = 0
    tier: KnowledgeTier = "A"
    sub_kcs: list[AtlasOutlineSubKcNode] = Field(default_factory=list)


class AtlasOutlineUnitNode(StrictMasteryPayload):
    unit_id: str
    module_id: str = ""
    semester_id: str = ""
    semester_order: int = 1
    order: int = 1
    name_zh: str
    core_literacy_goals_zh: list[str] = Field(default_factory=list)
    recommended_hours: float = 0.0
    mandatory_experiments: list[str] = Field(default_factory=list)
    prereq_units: list[str] = Field(default_factory=list)
    successor_units: list[str] = Field(default_factory=list)
    topics: list[AtlasOutlineTopicNode] = Field(default_factory=list)


class AtlasSubjectOutlineResponse(StrictMasteryPayload):
    subject_id: str
    name_zh: str
    name_en: str = ""
    grade_band: str
    discipline_family: DisciplineFamily
    schema_version: str = "stem_atlas_v2"
    curriculum_spine_zh: str = ""
    total_units: int = Field(default=0, ge=0)
    total_topics: int = Field(default=0, ge=0)
    total_sub_kcs: int = Field(default=0, ge=0)
    total_hours: float = Field(default=0.0, ge=0.0)
    units: list[AtlasOutlineUnitNode] = Field(default_factory=list)
    default_edition_id: str = ""
    editions: list[AtlasEditionSummaryView] = Field(default_factory=list)
    active_edition: AtlasEditionOutlineResponse | None = None


class OfflinePitfallItem(StrictMasteryPayload):
    code: str
    tip_zh: str


class OfflineFeynmanCardView(StrictMasteryPayload):
    sub_kc_id: str
    subject_id: str
    unit_id: str = ""
    topic_id: str = ""
    tier: str = "A"
    name_zh: str = ""
    intuition_30s_zh: str = ""
    why_invent_zh: str = ""
    boundary_counterexample_zh: str = ""
    top3_pitfalls_zh: list[OfflinePitfallItem] = Field(default_factory=list)


class OfflineStepBranchView(StrictMasteryPayload):
    step_id: str
    why_this_step_zh: str = ""
    everyday_analogy_zh: str = ""


class OfflineMisconceptionBranchView(StrictMasteryPayload):
    code: str
    socratic_zh: str = ""


class OfflineKcPackResponse(StrictMasteryPayload):
    kc_id: str
    subject_id: str
    feynman_card: OfflineFeynmanCardView | None = None
    step_branches: dict[str, OfflineStepBranchView] = Field(default_factory=dict)
    misconception_branches: dict[str, OfflineMisconceptionBranchView] = Field(default_factory=dict)
    has_prebaked_tree: bool = False


class RevealWorkedExampleRequest(ResponsePayload):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["stuck", "compare_method", "quick_review"] = "stuck"
    language: Literal["zh", "en"] = "zh"


class WorkedExampleStepView(StrictMasteryPayload):
    step_index: int
    title_zh: str
    derivation_markdown: str
    formula_latex: str | None = None
    pitfall_note_zh: str | None = None


class RevealWorkedExampleResponse(StrictMasteryPayload):
    session_id: str
    kp_id: str
    problem_id: str
    worked_example_steps: list[WorkedExampleStepView] = Field(default_factory=list)
    final_answer_markdown: str
    worked_example_view_count: int = Field(ge=1)
    independent_pass: Literal[False] = False
    mutates_verified_mastered: Literal[False] = False
    mutates_fsrs: Literal[False] = False
    remix_available: bool = False
    recommended_remix_seed: int | None = None


class StrictLockForbiddenDetail(ResponsePayload):
    error_code: Literal["STRICT_LOCK_ACTIVE"] = "STRICT_LOCK_ACTIVE"
    message_zh: str
    requires_pin: bool


class LearnerIntakeRequest(ResponsePayload):
    model_config = ConfigDict(extra="forbid")
    claimed_known_kc_ids: list[str] = Field(default_factory=list)
    study_pace_mode: Literal["exam_sprint", "systematic"] = "systematic"
    target_exam_date: str | None = None
    weekly_minutes_budget: int = Field(default=180, ge=30, le=2000)
    skipped: bool = False


class LearnerIntakeResponse(StrictMasteryPayload):
    path_id: str
    applied_override_count: int
    mastery_source: Literal["learner_self_report"] = "learner_self_report"
    mutates_verified_mastered: Literal[False] = False
    mutates_fsrs: Literal[False] = False
    recommended_first_kp_id: str
    recommended_first_kp_title: str = ""
    recommended_entry_href: str
    next_kst_placement_available: bool


WhiteboardLessonDeckResponse = WhiteboardLessonDeck


class QuickCheckGradeRequest(StrictMasteryPayload):
    deck_id: str | None = Field(default=None, min_length=1, max_length=512)
    kp_id: str = Field(min_length=1, max_length=160)
    check_id: str = Field(min_length=1, max_length=200)
    frame_id: str = Field(min_length=1, max_length=120)
    learner_answer: str = Field(default="", max_length=2000)
    guidance_policy: Literal["direct_walkthrough", "guided_flexible", "strict_lock"] | None = None
    language: Literal["zh", "en"] = "zh"


class QuickCheckGradeResponse(StrictMasteryPayload):
    check_id: str
    kp_id: str
    verdict: Literal["correct", "partial", "misconception", "uncertain"]
    tier_hit: Literal["tier1_sympy", "tier2_anchor", "tier3_tutor"]
    latency_ms: int = Field(ge=0)
    feedback_zh: str
    feedback_en: str = ""
    matched_misconception_code: str | None = None
    jump_anchor_id: str | None = None
    familiar_progress: float = Field(ge=0.0, le=1.0)
    mutates_verified_mastered: Literal[False] = False
    mutates_fsrs: Literal[False] = False


RawMasteryState = Literal["unseen", "familiar", "practicing", "verified", "decaying"]
UiMasteryBucket = Literal["verified", "learning", "review_due", "unseen"]


class KnowledgeMapStateCounts(StrictMasteryPayload):
    verified: int = Field(default=0, ge=0)
    learning: int = Field(default=0, ge=0)
    review_due: int = Field(default=0, ge=0)
    unseen: int = Field(default=0, ge=0)


class KnowledgeMapCrossBridge(StrictMasteryPayload):
    bridge_id: str
    source_kc_id: str
    target_subject_id: str
    target_subject_name_zh: str
    target_kc_id: str
    target_kc_name_zh: str
    relation_zh: str
    target_pack_installed: bool = True
    target_pack_size_bytes: int = 0


class KnowledgeMapSubKcNode(StrictMasteryPayload):
    sub_kc_id: str
    name_zh: str
    kp_type: KnowledgeType
    tier: KnowledgeTier = "A"
    est_minutes: int = Field(default=6, ge=1)
    raw_state: RawMasteryState
    ui_state: UiMasteryBucket
    familiar_progress: float = Field(default=0.0, ge=0.0, le=1.0)
    prerequisite_ids: list[str] = Field(default_factory=list)
    priority_consolidate: bool = False
    fire_implicitly_refreshed: bool = False
    whiteboard_ready: bool = False
    cross_subject_bridges: list[KnowledgeMapCrossBridge] = Field(default_factory=list)


class KnowledgeMapTopicNode(StrictMasteryPayload):
    topic_id: str
    unit_id: str
    title_zh: str
    textbook_section: str = ""
    est_minutes: int = 0
    prereq_topic_ids: list[str] = Field(default_factory=list)
    prereq_badge: Literal["prereq_first", "current_focus", "next_unlock", "completed"] = "next_unlock"
    sub_kcs: list[KnowledgeMapSubKcNode] = Field(default_factory=list)


class KnowledgeMapUnitNode(StrictMasteryPayload):
    unit_id: str
    order: int = 1
    layer: int = Field(default=0, ge=0)
    column_hint: int = Field(default=0, ge=0)
    name_zh: str
    core_literacy_goals_zh: list[str] = Field(default_factory=list)
    mandatory_experiments: list[str] = Field(default_factory=list)
    prereq_units: list[str] = Field(default_factory=list)
    successor_units: list[str] = Field(default_factory=list)
    segment_counts: KnowledgeMapStateCounts = Field(default_factory=KnowledgeMapStateCounts)
    topics: list[KnowledgeMapTopicNode] = Field(default_factory=list)


class KnowledgeMapCurrentFocus(StrictMasteryPayload):
    unit_id: str
    topic_id: str
    sub_kc_id: str
    reason_zh: str


class KnowledgeMapStarEdge(StrictMasteryPayload):
    from_unit_id: str
    to_unit_id: str
    edge_kind: Literal["hard_prereq", "soft_ref"] = "hard_prereq"


class KnowledgeMapResponse(StrictMasteryPayload):
    path_id: str
    source_kind: Literal["stem_atlas_v2", "custom_pdf_path"]
    subject_id: str
    title_zh: str
    overall_mastery_pct: int = Field(default=0, ge=0, le=100)
    state_summary: KnowledgeMapStateCounts = Field(default_factory=KnowledgeMapStateCounts)
    current_focus: KnowledgeMapCurrentFocus | None = None
    units: list[KnowledgeMapUnitNode] = Field(default_factory=list)
    star_map_edges: list[KnowledgeMapStarEdge] = Field(default_factory=list)
    cross_subject_bridges: list[KnowledgeMapCrossBridge] = Field(default_factory=list)


class AtlasEditionSummaryView(StrictMasteryPayload):
    subject_id: str
    edition_id: str
    edition_name_zh: str
    edition_name_en: str = ""
    publisher_zh: str = ""
    is_default: bool = False
    aliases: list[str] = Field(default_factory=list)
    volume_count: int = Field(default=0, ge=0)
    chapter_count: int = Field(default=0, ge=0)
    section_count: int = Field(default=0, ge=0)
    sub_kc_count: int = Field(default=0, ge=0)


class AtlasSubjectEditionsResponse(StrictMasteryPayload):
    subject_id: str
    default_edition_id: str = ""
    total_editions: int = Field(default=0, ge=0)
    editions: list[AtlasEditionSummaryView] = Field(default_factory=list)


class AtlasAllEditionsResponse(StrictMasteryPayload):
    total_subjects: int = Field(default=0, ge=0)
    total_editions: int = Field(default=0, ge=0)
    subjects: dict[str, list[AtlasEditionSummaryView]] = Field(default_factory=dict)


class AtlasEditionSubKcNode(StrictMasteryPayload):
    sub_kc_id: str
    name_zh: str
    kp_type: KnowledgeType = KnowledgeType.CONCEPT
    tier: KnowledgeTier = "A"
    est_minutes: int = Field(default=6, ge=1)
    mastery_tier: MasteryTier = "unseen"
    raw_state: RawMasteryState = "unseen"
    ui_state: UiMasteryBucket = "unseen"


class AtlasEditionSectionNode(StrictMasteryPayload):
    section_id: str
    title_zh: str
    topic_ids: list[str] = Field(default_factory=list)
    sub_kc_ids: list[str] = Field(default_factory=list)
    sub_kcs: list[AtlasEditionSubKcNode] = Field(default_factory=list)
    total_sub_kcs: int = Field(default=0, ge=0)
    completed_sub_kcs: int = Field(default=0, ge=0)
    progress_pct: float = Field(default=0.0, ge=0.0, le=100.0)


class AtlasEditionChapterNode(StrictMasteryPayload):
    chapter_id: str
    title_zh: str
    sections: list[AtlasEditionSectionNode] = Field(default_factory=list)
    total_sub_kcs: int = Field(default=0, ge=0)
    completed_sub_kcs: int = Field(default=0, ge=0)
    progress_pct: float = Field(default=0.0, ge=0.0, le=100.0)


class AtlasEditionVolumeNode(StrictMasteryPayload):
    volume_id: str
    title_zh: str
    chapters: list[AtlasEditionChapterNode] = Field(default_factory=list)
    total_sub_kcs: int = Field(default=0, ge=0)
    completed_sub_kcs: int = Field(default=0, ge=0)
    progress_pct: float = Field(default=0.0, ge=0.0, le=100.0)


class AtlasEditionOutlineResponse(StrictMasteryPayload):
    schema_version: str = "lucern.edition_view.v1"
    subject_id: str
    edition_id: str
    edition_name_zh: str
    edition_name_en: str = ""
    publisher_zh: str = ""
    is_default: bool = False
    total_sub_kcs: int = Field(default=0, ge=0)
    completed_sub_kcs: int = Field(default=0, ge=0)
    progress_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    state_summary: KnowledgeMapStateCounts = Field(default_factory=KnowledgeMapStateCounts)
    next_sub_kc_id: str | None = None
    volumes: list[AtlasEditionVolumeNode] = Field(default_factory=list)


class PacingRecomputeRequest(StrictMasteryPayload):
    study_goal: Literal["sync_class", "self_study", "remediate_gaps", "exam_sprint"] | None = None
    target_exam_date: str | None = None
    weekly_minutes_budget: int | None = Field(default=None, ge=60, le=1200)
    days_inactive_override: int | None = Field(default=None, ge=0, le=365)


class DailyTaskToggleRequest(StrictMasteryPayload):
    iso_date: str | None = Field(default=None, max_length=16)
    completed: bool | None = None


class DailyTaskToggleResponse(StrictMasteryPayload):
    path_id: str
    task_id: str
    iso_date: str
    completed: bool
    today_done_count: int = Field(ge=0)
    today_total_count: int = Field(ge=0)
    mutates_fsrs: Literal[False] = False
    mutates_verified_mastered: Literal[False] = False


# ── v1.0.1 Enrichment, International & Audio DTOs (Zero `dict[str, Any]`) ───


class KaoyanDistractorItem(StrictMasteryPayload):
    expr: str = ""
    misconception_code: str = ""
    trap_diagnosis_zh: str = ""


class KaoyanTrapItem(StrictMasteryPayload):
    item_id: str
    sub_kc_id: str
    subject_id: str = ""
    unit_id: str = ""
    name_zh: str = ""
    kaoyan_tracks: list[str] = Field(default_factory=list)
    stem_zh: str = ""
    answer_expr: str = ""
    distractors: list[KaoyanDistractorItem] = Field(default_factory=list)
    socratic_hint_zh: str = ""
    solution_zh: str = ""
    trap_takeaway_zh: str = ""


class KaoyanStep0BranchItem(StrictMasteryPayload):
    route_name_zh: str = ""
    trigger_condition_zh: str = ""
    is_optimal: bool = False
    outcome_zh: str = ""


class KaoyanStep0TreeItem(StrictMasteryPayload):
    item_id: str
    sub_kc_id: str
    subject_id: str = ""
    unit_id: str = ""
    name_zh: str = ""
    routing_family_id: str = ""
    kaoyan_tracks: list[str] = Field(default_factory=list)
    stem_zh: str = ""
    step0_visual_signal_zh: str = ""
    decision_branches: list[KaoyanStep0BranchItem] = Field(default_factory=list)
    chosen_route_zh: str = ""
    primary_misconception_code: str = ""
    solution_steps_zh: list[str] = Field(default_factory=list)
    final_answer_zh: str = ""


class KaoyanMultiMethodCardItem(StrictMasteryPayload):
    card_id: str
    sub_kc_id: str
    subject_id: str = ""
    unit_id: str = ""
    name_zh: str = ""
    kaoyan_tracks: list[str] = Field(default_factory=list)
    mini_example_stem_zh: str = ""
    standard_method_zh: str = ""
    fast_shortcut_zh: str = ""
    counterexample_elimination_zh: str = ""
    applicability_boundary_zh: str = ""


class KaoyanVariantSummaryItem(StrictMasteryPayload):
    sub_kc_id: str
    subject_id: str = ""
    variant_family: str = ""
    craft_pattern_id: str = ""
    winner_tag: str = ""
    unique_stems: int = Field(default=0, ge=0)


class KaoyanBilingualBundle(StrictMasteryPayload):
    has_enrichment: bool = False
    traps: list[KaoyanTrapItem] = Field(default_factory=list)
    step0_trees: list[KaoyanStep0TreeItem] = Field(default_factory=list)
    multi_method_cards: list[KaoyanMultiMethodCardItem] = Field(default_factory=list)
    variant_items: list[KaoyanVariantSummaryItem] = Field(default_factory=list)


class KaoyanEnrichmentSummary(StrictMasteryPayload):
    kc_id: str
    traps: list[KaoyanTrapItem] = Field(default_factory=list)
    step0_trees: list[KaoyanStep0TreeItem] = Field(default_factory=list)
    multi_method_cards: list[KaoyanMultiMethodCardItem] = Field(default_factory=list)
    trap_count: int = Field(default=0, ge=0)
    step0_count: int = Field(default=0, ge=0)
    multi_method_count: int = Field(default=0, ge=0)


class SourceSliceRefView(StrictMasteryPayload):
    sub_kc_id: str = ""
    book_id: str = ""
    book_title: str = ""
    page_num: int = 1
    chunk_id: str = ""
    confidence: str | float | None = None


class MasteryKpEnrichmentResponse(StrictMasteryPayload):
    kp_id: str
    subject_id: str = ""
    kaoyan_bilingual: KaoyanBilingualBundle = Field(default_factory=KaoyanBilingualBundle)
    source_slice_refs: list[SourceSliceRefView] = Field(default_factory=list)
    variant_count: int = Field(default=0, ge=0)
    has_opus_audio: bool = False


class UnitBossProblemSummary(StrictMasteryPayload):
    boss_id: str
    unit_id: str
    fused_sub_kc_ids: list[str] = Field(default_factory=list)
    kaoyan_track: str | None = None
    stem_zh: str = ""
    title_zh: str = ""


class MasteryUnitEnrichmentResponse(StrictMasteryPayload):
    subject_id: str
    unit_id: str
    boss_count: int = Field(default=0, ge=0)
    unit_boss_problems: list[UnitBossProblemSummary] = Field(default_factory=list)
    source_slice_refs: list[SourceSliceRefView] = Field(default_factory=list)


class MasteryBridgeEnrichmentResponse(StrictMasteryPayload):
    edge_id: str
    local_subject_id: str
    local_sub_kc_id: str
    local_name_zh: str = ""
    target_subject_id: str
    target_sub_kc_ids: list[str] = Field(default_factory=list)
    target_names_zh: list[str] = Field(default_factory=list)
    relation: str = ""
    bridge_hook_zh: str = ""
    common_transfer_trap_zh: str = ""
    target_pack_installed: bool = True
    target_pack_size_bytes: int = 0
    download_hint_zh: str = ""


class InternationalKcMetadataItem(StrictMasteryPayload):
    kc_id: str
    course_id: str
    unit_id: str = ""
    unit_en: str = ""
    unit_zh: str = ""
    kc_en: str = ""
    kc_zh: str = ""
    license: str = "Apache-2.0"
    has_whiteboard: bool = False
    has_diagram: bool = False
    has_feynman: bool = False
    has_problem: bool = False


class InternationalUnitCatalogItem(StrictMasteryPayload):
    unit_id: str
    unit_en: str = ""
    unit_zh: str = ""
    kcs: list[InternationalKcMetadataItem] = Field(default_factory=list)


class InternationalCourseCatalogItem(StrictMasteryPayload):
    course_id: str
    course_en: str
    course_zh: str = ""
    license: str = "Apache-2.0"
    kc_count: int = Field(default=0, ge=0)
    whiteboard_count: int = Field(default=0, ge=0)
    total_kcs: int = Field(default=0, ge=0)
    units: list[InternationalUnitCatalogItem] = Field(default_factory=list)
    kcs: list[InternationalKcMetadataItem] = Field(default_factory=list)


class InternationalCatalogResponse(StrictMasteryPayload):
    total_courses: int = Field(default=0, ge=0)
    total_kcs: int = Field(default=0, ge=0)
    total_rows: int = Field(default=0, ge=0)
    courses: list[InternationalCourseCatalogItem] = Field(default_factory=list)


StepScaffoldSessionResponse.model_rebuild()
AtlasSubjectOutlineResponse.model_rebuild()
