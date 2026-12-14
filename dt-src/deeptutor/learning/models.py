from __future__ import annotations

from enum import Enum
import re
import time
from typing import Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

TemplateQuality = Literal["generic", "module_level", "dedicated_verified"]
AuditStatus = Literal["verified", "quarantined", "pending_review"]
MasteryTier = Literal[
    "unseen",
    "placement_provisional",
    "practiced_assisted",
    "provisional_mastered",
    "verified_mastered",
]
ConfidenceTier = Literal["low", "medium", "high"]
DisciplineFamily = Literal["math", "physics", "chemistry", "biology"]
CbmConfidence = Literal["certain", "unsure", "guess"]
KnowledgeTier = Literal["A", "B", "C"]
KaoyanTrack = Literal["all", "M1", "M2", "M3"]
UNIV_MATH_SUBJECTS: frozenset[str] = frozenset({"u_calc", "u_linalg", "u_prob"})

_KNOWLEDGE_TIER_ORDER: dict[str, int] = {"A": 0, "B": 1, "C": 2}


def normalize_template_quality(value: str | None) -> TemplateQuality:
    """Normalize legacy and v2 template quality labels into the canonical 3-tier enum."""
    norm = str(value or "").strip().lower()
    if norm in {"dedicated", "dedicated_verified"}:
        return "dedicated_verified"
    if norm == "module_level":
        return "module_level"
    return "generic"


def normalize_audit_status(value: str | None) -> AuditStatus:
    """Normalize problem audit status into the canonical 3-state enum."""
    norm = str(value or "").strip().lower()
    if norm == "verified":
        return "verified"
    if norm == "quarantined":
        return "quarantined"
    return "pending_review"

_KNOWLEDGE_TYPE_LEGACY: dict[str, str] = {
    "记忆型": "memory",
    "概念型": "concept",
    "程序型": "procedure",
    "设计型": "design",
}

_ERROR_TYPE_LEGACY: dict[str, str] = {
    "知识结构性": "structural",
    "理解偏差型": "deviation",
    "应用错误": "application",
    "元认知型": "metacognitive",
}


class KnowledgeType(str, Enum):
    MEMORY = "memory"
    CONCEPT = "concept"
    PROCEDURE = "procedure"
    DESIGN = "design"

    @classmethod
    def _missing_(cls, value: object) -> KnowledgeType | None:
        mapped = _KNOWLEDGE_TYPE_LEGACY.get(str(value))
        return cls(mapped) if mapped else None


class ErrorType(str, Enum):
    KNOWLEDGE_STRUCTURAL = "structural"
    UNDERSTANDING_DEVIATION = "deviation"
    APPLICATION_ERROR = "application"
    METACOGNITIVE = "metacognitive"

    @classmethod
    def _missing_(cls, value: object) -> ErrorType | None:
        mapped = _ERROR_TYPE_LEGACY.get(str(value))
        return cls(mapped) if mapped else None


# Stages removed in the Mastery Path simplification are mapped onto the nearest
# surviving stage so progress persisted by the older engine still deserializes.
_STAGE_LEGACY: dict[str, str] = {
    "diagnostic_phase1": "diagnostic",
    "diagnostic_phase2": "diagnostic",
    "metacognitive_intro": "explain",
    "plan": "explain",
    "pretest": "explain",
    "practice_quiz": "practice",
    "module_test": "review",
}


class LearningStage(str, Enum):
    """The Mastery Path loop: diagnose once, then per knowledge point teach and
    check understanding, then practice the module, diagnose errors, and schedule
    spaced review."""

    DIAGNOSTIC = "diagnostic"
    EXPLAIN = "explain"
    FEYNMAN_CHECK = "feynman_check"
    PRACTICE = "practice"
    ERROR_DIAGNOSIS = "error_diagnosis"
    REVIEW = "review"
    COMPLETED = "completed"

    @classmethod
    def _missing_(cls, value: object) -> LearningStage | None:
        mapped = _STAGE_LEGACY.get(str(value))
        return cls(mapped) if mapped else None


PathKind = Literal["curriculum", "project_sprint"]
StopLineVerificationMode = Literal["self_check_only", "open_check", "boss_or_open"]
StopLineStatus = Literal["in_progress", "self_checked", "verified", "dismissed"]


class StopLineCriterion(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    criterion_id: str = Field(min_length=1, max_length=48)
    text: str = Field(min_length=4, max_length=240)
    checked: bool = False


class SourceSliceRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    material_id: str = Field(min_length=1, max_length=128)
    label: str = Field(default="", max_length=160)
    locator_from: int = Field(ge=1)
    locator_to: int = Field(ge=1)


class StopLineSpec(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    summary: str = Field(min_length=4, max_length=240)
    criteria: list[StopLineCriterion] = Field(min_length=1, max_length=3)
    anti_rabbit_hole_note: str = Field(default="", max_length=240)
    verification_prompt: str = Field(default="", max_length=400)
    verification_mode: StopLineVerificationMode = "open_check"
    status: StopLineStatus = "in_progress"
    verified_at: float | None = None


class KnowledgePoint(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    type: KnowledgeType
    module_id: str
    # Required objectives, not a presentation order. Empty on legacy paths.
    prerequisite_ids: list[str] = Field(default_factory=list)
    # Selected non-goal sources that justify this objective. They are curriculum
    # provenance, not proof of factual correctness or retrieval permission.
    topic_source_ids: list[str] = Field(default_factory=list)
    required_visual_tasks: list[
        Literal["identification", "relationship", "table_graph", "comparison"]
    ] = Field(default_factory=list)
    # M8-STEM Atlas metadata & dual-layer prerequisite isolation
    atlas_kc_id: str = ""
    subject_id: str = ""
    grade_band: str = ""
    atlas_prerequisite_ids: list[str] = Field(default_factory=list)
    stem_micro_stage: Literal["", "hook", "bridge", "ladder", "verify"] = ""
    tier: KnowledgeTier = "A"
    soft_reference_ids: list[str] = Field(default_factory=list)
    kaoyan_tracks: list[str] = Field(default_factory=list)

    @field_validator("tier", mode="before")
    @classmethod
    def _default_tier(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return "A"
        return value.strip().upper() if isinstance(value, str) else value


class LearningModule(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    order: int
    pass_threshold: float = 0.7
    # What this module is *for*, in one sentence, written when the outline was
    # designed. Two things read it: the learner, who otherwise sees a bare noun
    # where a purpose belongs, and ``mastery_revise``, which may only reshape
    # knowledge points in ways this sentence still covers. Empty means an
    # outline built before the field existed — every reader degrades to the
    # module name, so no migration is needed.
    objective: str = ""
    knowledge_points: list[KnowledgePoint] = Field(default_factory=list)
    stop_line: StopLineSpec | None = None
    source_slices: list[SourceSliceRef] = Field(default_factory=list)


class DiagnosticResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    total_questions: int = 0
    correct_count: int = 0
    module_mastery: dict[str, float] = Field(default_factory=dict)


class QuizAttempt(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question_id: str
    knowledge_point_id: str
    module_id: str = ""
    is_correct: bool
    result: Literal["correct", "partial", "incorrect"] | None = None
    user_answer: Any = None
    error_type: ErrorType | None = None
    self_attribution: str = ""
    mastery_estimate: float = 0.0
    timestamp: float = Field(default_factory=time.time)
    # Invalid questions / wrong answer keys are kept for audit, but voided
    # attempts are excluded from mastery, errors, and spaced repetition.
    voided: bool = False
    void_reason: str = ""
    independent: bool = True
    confidence: CbmConfidence | None = None
    visual_context: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _legacy_result(self):
        if self.result is None:
            self.result = "correct" if self.is_correct else "incorrect"
        return self


class RetryAttempt(BaseModel):
    model_config = ConfigDict(extra="ignore")

    timestamp: float
    is_correct: bool
    attempt_number: int


class ErrorRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    question_id: str
    knowledge_point_id: str
    module_id: str
    error_type: ErrorType
    self_attribution: str = ""
    ai_confirmation: str = ""
    retry_history: list[RetryAttempt] = Field(default_factory=list)
    status: Literal["active", "retrying", "review", "graduated"] = "active"
    created_at: float = Field(default_factory=time.time)


class LearningEvidence(BaseModel):
    """One durable review/assessment event that can recompute retention state.

    Quality is a normalized 0..1 review strength inferred from the outcome
    (not a learner self-rating). Trusted linked assessments may originate in
    another learning surface.
    """

    model_config = ConfigDict(extra="ignore")

    evidence_id: str = ""
    question_id: str = ""
    knowledge_point_id: str
    timestamp: float = Field(default_factory=time.time)
    source: str = "mastery_path"
    assessment_type: Literal["quiz", "qualitative", "review"] = "quiz"
    result: Literal["correct", "incorrect", "partial"] = "incorrect"
    quality: float | None = None
    hints_used: int = 0
    attempt_count: int = 1
    confidence: float | None = None
    cbm_confidence: CbmConfidence | None = None
    learner_answer: str = ""
    feedback: str = ""
    response_time: float | None = None
    session_id: str = ""
    turn_id: str = ""
    visual_context: dict[str, Any] = Field(default_factory=dict)
    # FIRe implicit credit replay metadata
    fire_source_question_id: str = ""
    fire_source_kp_id: str = ""
    fire_gamma: float = 0.0
    fire_hop: int = 0
    # EduGraph Stage 2 dual-role grounding & explicit abstention metadata:
    # - question_target_kc: concept targeted by the question itself
    # - learner_issue_kc: prerequisite/root misconception concept ONLY when grounded
    # - learner_issue_status: "grounded" | "abstained" (abstained NEVER deducts prereqs)
    question_target_kc: str = ""
    learner_issue_kc: str | None = None
    learner_issue_status: Literal["grounded", "abstained"] = "abstained"
    misconception_code: str = ""
    evidence_confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _enforce_dual_role_abstention_invariant(self) -> LearningEvidence:
        if not self.question_target_kc and self.knowledge_point_id:
            self.question_target_kc = self.knowledge_point_id
        clean_issue = str(self.learner_issue_kc or "").strip() or None
        if self.learner_issue_status == "abstained" or clean_issue is None:
            self.learner_issue_status = "abstained"
            self.learner_issue_kc = None
        else:
            self.learner_issue_kc = clean_issue
        return self


class RepetitionState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    interval_index: int = 0
    consecutive_correct: int = 0
    consecutive_wrong: int = 0
    next_review_at: float
    # Retention fields. Absent on state written before adaptive SRS; defaults
    # keep old JSON loadable. ``stability == 0`` means "never hydrated" —
    # the scheduler fills it from ``interval_index`` without changing due time.
    difficulty: float = 0.3
    stability: float = 0.0
    retrievability: float = 1.0
    desired_retention: float = 0.9
    review_count: int = 0
    lapse_count: int = 0
    last_review_at: float | None = None
    # The review (or initial schedule) that set ``next_review_at``. Practice
    # inside one session updates ``last_review_at`` but keeps this anchor, so
    # changing the target cannot silently postpone a previously due review.
    last_scheduled_at: float | None = None
    scheduled_after_failure: bool = False
    # FIRe x FSRS-6 dual-interval & zombie-guard columns (None, never 0.0 sentinel)
    effective_anchor_at: float | None = None
    last_explicit_stability: float | None = None
    consecutive_implicit_count: int = 0
    last_fire_credit_at: float | None = None


class ReviewTask(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    knowledge_point_id: str
    knowledge_type: KnowledgeType
    due_at: float
    priority: int
    state: RepetitionState
    forgetting_risk: float = 0.0
    reason: str = ""
    evidence_source: str = ""
    evidence_id: str = ""


#: One review round's interval is measured in days. Zero is only meaningful as
#: the first round ("review again today"); later rounds must be positive so a
#: strategy cannot pin a learner into an endless same-day loop.
_REVIEW_INTERVAL_MAX_DAYS = 365
_REVIEW_INTERVAL_MAX_ROUNDS = 16
_TEMPLATE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-_]{1,63}$")


def _validate_review_intervals(value: dict[KnowledgeType, list[int]]) -> dict:
    missing = [kt.value for kt in KnowledgeType if kt not in value]
    if missing:
        raise ValueError(f"intervals must define every knowledge type; missing: {missing}")
    for kt, rounds in value.items():
        if not isinstance(rounds, list) or not rounds:
            raise ValueError(f"intervals[{kt.value}] must be a non-empty list of round intervals")
        if len(rounds) > _REVIEW_INTERVAL_MAX_ROUNDS:
            raise ValueError(
                f"intervals[{kt.value}] exceeds {_REVIEW_INTERVAL_MAX_ROUNDS} review rounds"
            )
        for index, days in enumerate(rounds):
            if isinstance(days, bool) or not isinstance(days, int):
                raise ValueError(f"intervals[{kt.value}][{index}] must be a whole number of days")
            if days < 0 or days > _REVIEW_INTERVAL_MAX_DAYS:
                raise ValueError(
                    f"intervals[{kt.value}][{index}] must be between 0 and "
                    f"{_REVIEW_INTERVAL_MAX_DAYS} days"
                )
            if days == 0 and index > 0:
                raise ValueError(
                    f"intervals[{kt.value}][{index}]: only the first round may repeat same day"
                )
            if index and days < rounds[index - 1]:
                raise ValueError(f"intervals[{kt.value}][{index}]: rounds must not get shorter")
    return value


class ReviewStrategyTemplate(BaseModel):
    """A named set of per-round review intervals, one sequence per knowledge type.

    Preset templates ship with the product (``builtin=True``) and live in code;
    custom templates are learner-created and persisted by the learning store.
    Every round carries its own interval, which is what lets one strategy cram
    with same-day repeats while another stretches rounds over months.
    """

    model_config = ConfigDict(extra="ignore")

    template_id: str
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    builtin: bool = False
    #: Optional recall target applied when the strategy is bound to a path.
    #: ``None`` keeps the path's existing ``desired_retention``.
    desired_retention: float | None = Field(default=None, ge=0.7, le=0.99, allow_inf_nan=False)
    scheduler_engine: Literal["baseline", "fsrs"] = "fsrs"
    intervals: dict[KnowledgeType, list[StrictInt]]
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)

    @field_validator("template_id")
    @classmethod
    def _validate_template_id(cls, value: str) -> str:
        if not _TEMPLATE_ID_PATTERN.match(value or ""):
            raise ValueError("template_id must be a lowercase slug (a-z, 0-9, '-', '_')")
        return value

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        if not (value or "").strip():
            raise ValueError("name must not be blank")
        return value.strip()

    @field_validator("intervals")
    @classmethod
    def _validate_intervals(cls, value: dict[KnowledgeType, list[int]]) -> dict:
        return _validate_review_intervals(value)

    def as_binding(self, *, bound_at: float | None = None) -> ReviewStrategyBinding:
        """Snapshot this template onto a path binding.

        The binding carries its own copy of the intervals so scheduling stays
        reproducible even if the template is later edited or deleted.
        """
        return ReviewStrategyBinding(
            template_id=self.template_id,
            name=self.name,
            builtin=self.builtin,
            desired_retention=self.desired_retention,
            scheduler_engine=self.scheduler_engine,
            intervals=self.intervals,
            bound_at=bound_at if bound_at is not None else time.time(),
        )


class ReviewStrategyBinding(BaseModel):
    """The strategy a mastery path schedules with: a frozen template snapshot.

    ``None`` on ``LearningProgress`` means the path uses the built-in default
    sequences, which is also how every aggregate persisted before customizable
    strategies reads back — no migration needed.
    """

    model_config = ConfigDict(extra="ignore")

    template_id: str
    name: str
    builtin: bool = False
    desired_retention: float | None = Field(default=None, ge=0.7, le=0.99, allow_inf_nan=False)
    scheduler_engine: Literal["baseline", "fsrs"] = "fsrs"
    intervals: dict[KnowledgeType, list[StrictInt]]
    bound_at: float = Field(default_factory=time.time)

    @field_validator("intervals")
    @classmethod
    def _validate_intervals(cls, value: dict[KnowledgeType, list[int]]) -> dict:
        return _validate_review_intervals(value)


class PendingOption(BaseModel):
    """One choice a mastery question offers: a stable label and its answer text.

    Two fields rather than one ``"A: body"`` string because they are two
    different things — the learner picks the label, the card renders the body,
    and grading compares labels. The flat string was inherited from the
    generic ``ask_user`` card, and it had to be split back apart with a regex
    on every read: that is how the maths option ``"x - 1 = 0"`` once
    registered as label ``X`` with the body ``"1 = 0"``. Mastery questions now
    carry the split the tutor made.
    """

    model_config = ConfigDict(extra="ignore")

    label: str
    body: str


class PendingQuestion(BaseModel):
    """A question posed to the learner and awaiting their answer.

    Persisted so grading is deterministic across turns: the expected answer
    lives here server-side and never round-trips through the model. The tutor
    poses a question with ``mastery_quiz`` (storing this), the learner answers
    on a later turn, and ``mastery_grade`` scores the stored answer.
    """

    model_config = ConfigDict(extra="ignore")

    question_id: str
    knowledge_point_id: str
    module_id: str = ""
    prompt: str = ""
    question_type: str = "short"
    expected_answer: str = ""
    options: list[PendingOption] = Field(default_factory=list)
    # Reference explanation and difficulty, captured when the question is
    # posed. Server-side like ``expected_answer`` — ``public_pending_question``
    # never projects them, so an explanation cannot leak the answer into the
    # card the learner is about to answer. They travel with the attempt into
    # the question bank, which is what makes a mastery mistake reviewable
    # later instead of a bare right/wrong.
    explanation: str = ""
    difficulty: str = ""
    # Server-side provenance snapshot; never projected onto an answer card.
    source_evidence: dict[str, Any] = Field(default_factory=dict)
    # Server-owned exposure evidence, independent of visual-task metadata.
    # Never included in the learner's question/answer-key projection.
    assistance_used: bool = False
    # Native registration identity; later teaching must not contaminate an
    # unrelated question merely because it cites the same physical page.
    assistance_context: dict[str, str] = Field(default_factory=dict)
    created_at: float = Field(default_factory=time.time)
    visual_context: dict[str, Any] = Field(default_factory=dict)
    accepted_answers: list[str] = Field(default_factory=list)
    # One active interaction can present multiple independent questions. The
    # parent owns lifecycle only; answer keys and credit remain on its leaves.
    questions: list[PendingQuestion] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_group(self) -> PendingQuestion:
        if self.question_type != "group":
            if self.questions:
                raise ValueError("Only a group may contain questions")
            return self
        if not 2 <= len(self.questions) <= 4:
            raise ValueError("A question group needs two to four questions")
        ids = [q.question_id for q in self.questions]
        if len(set(ids)) != len(ids) or self.question_id in ids or not all(ids):
            raise ValueError("Group question ids must be distinct and nonempty")
        question_keys = {(q.knowledge_point_id, q.prompt.strip()) for q in self.questions}
        if len(question_keys) != len(self.questions):
            raise ValueError(
                "A group needs distinct questions, not copies of the same objective prompt"
            )
        if any(
            q.question_type not in {"choice", "short", "open"}
            or q.questions
            or not q.expected_answer.strip()
            or not q.prompt.strip()
            or not q.knowledge_point_id.strip()
            for q in self.questions
        ):
            raise ValueError("Group leaves need independent, non-nested answer contracts")
        if self.expected_answer or self.options or self.visual_context:
            raise ValueError("A group parent cannot carry an answer key or visual task")
        return self

    @field_validator("options", mode="before")
    @classmethod
    def _read_legacy_option_strings(cls, value: Any) -> Any:
        """Read the ``["A: body", …]`` rows written before options were split.

        The regex inference lives here, on the way in, so it runs once for a
        question stored by an older version instead of on every read — and
        never for a question posed since.
        """
        if not isinstance(value, list) or not value:
            return value
        if not all(isinstance(entry, str) for entry in value):
            return value
        from deeptutor.learning.pending import parse_options

        return [{"label": label, "body": body} for label, body in parse_options(value).items()]

    @property
    def choice_map(self) -> dict[str, str]:
        """The ``{label: body}`` form grading and the question bank compare on."""
        return {option.label: option.body for option in self.options}


class InteractionStatus(str, Enum):
    """Durable lifecycle for one learner-facing mastery interaction.

    The chat runtime may disappear at any point; this state is the source of
    truth for whether a question still needs an answer or has already been
    graded.  Terminal interactions are retained for idempotent retries and
    audit history.
    """

    REGISTERED = "registered"
    AWAITING_INPUT = "awaiting_input"
    ANSWERED = "answered"
    GRADED = "graded"
    ABANDONED = "abandoned"


class MasteryInteraction(BaseModel):
    """A persisted question/answer transaction for a mastery path."""

    model_config = ConfigDict(extra="ignore")

    interaction_id: str
    path_id: str
    question: PendingQuestion
    status: InteractionStatus = InteractionStatus.REGISTERED
    session_id: str = ""
    turn_id: str = ""
    user_answer: str = ""
    answers: dict[str, str] = Field(default_factory=dict)
    confidence: CbmConfidence | None = None
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)


class MasteryEvent(BaseModel):
    """Committed path event consumed by recovery and future live UIs."""

    model_config = ConfigDict(extra="ignore")

    id: int = 0
    path_id: str
    revision: int
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    session_id: str = ""
    turn_id: str = ""
    created_at: float = Field(default_factory=time.time)


class MasteryPathLease(BaseModel):
    """The one active mutating turn allowed for a mastery path."""

    model_config = ConfigDict(extra="ignore")

    path_id: str
    session_id: str
    turn_id: str
    acquired_at: float = Field(default_factory=time.time)


class TopicSourceKind(str, Enum):
    """What a learner may point a mastery goal at.

    Everything DeepTutor already holds for them is fair game: their library
    (``BOOK``), their notes (``NOTEBOOK``), an indexed corpus or one document
    inside it (``KNOWLEDGE_BASE`` / ``FILE``), and — added with the mastery
    goal rework — the working history that shows what they have actually been
    doing: past conversations, their own wrong answers, drafts they are
    writing, and study partner transcripts.
    """

    GOAL = "goal"
    BOOK = "book"
    NOTEBOOK = "notebook"
    KNOWLEDGE_BASE = "knowledge_base"
    FILE = "file"
    #: One chat session. ``source_id`` is its session id, or a
    #: ``partner:{pid}:{session_key}`` reference for a study partner's.
    CHAT = "chat"
    #: One question-bank entry — a question the learner has already answered.
    #: ``source_id`` is its numeric entry id.
    QUESTION_BANK = "question_bank"
    #: One Co-Writer draft. ``source_id`` is the document id.
    COWRITER = "cowriter"
    #: One partner-group conversation, as ``{group_id}:{session_key}``.
    PARTNER_GROUP = "partner_group"


class TopicSource(BaseModel):
    """One ordered source selected while designing a learning topic."""

    model_config = ConfigDict(extra="ignore")

    id: str
    kind: TopicSourceKind
    source_id: str = ""
    label: str
    excerpt: str = ""
    position: int = 0
    available: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: float = Field(default_factory=time.time)


class TopicMetadata(BaseModel):
    """Product-level identity around the deterministic learning aggregate."""

    model_config = ConfigDict(extra="ignore")

    path_id: str
    goal: str = ""
    description: str = ""
    emoji: str = "🧭"
    map_seed: int = 0
    status: Literal["active", "archived"] = "active"
    path_kind: PathKind = "curriculum"
    sprint_deliverable: str = ""
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)


class MasteryTopic(BaseModel):
    model_config = ConfigDict(extra="ignore")

    metadata: TopicMetadata
    sources: list[TopicSource] = Field(default_factory=list)


class LearnerMasteryOverride(BaseModel):
    """Explicit learner claim that bypasses, but never impersonates, evidence."""

    model_config = ConfigDict(extra="ignore")

    knowledge_point_id: str
    note: str = ""
    created_at: float = Field(default_factory=time.time)


class DeferredObjective(BaseModel):
    """Learner asked to leave this objective for now without claiming mastery."""

    model_config = ConfigDict(extra="ignore")

    knowledge_point_id: str
    note: str = ""
    created_at: float = Field(default_factory=time.time)


class TeachingPreference(BaseModel):
    """An explicit path-local request, independent of other preferences."""

    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=400)
    evidence: str = Field(min_length=1, max_length=300)
    session_id: str = ""
    turn_id: str = ""
    updated_at: float = Field(default_factory=time.time)


class TeachingObservation(BaseModel):
    """A teaching attempt or difficulty; never an assessment of mastery."""

    model_config = ConfigDict(extra="forbid")
    knowledge_point_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=400)
    basis: Literal["learner_report", "tentative"] = "tentative"
    strategy: str = Field(default="", max_length=300)
    outcome: Literal["unknown", "helped", "not_helped"] = "unknown"
    evidence: str = Field(default="", max_length=300)
    session_id: str = ""
    turn_id: str = ""
    updated_at: float = Field(default_factory=time.time)


class LearnerProfile(BaseModel):
    """Who is learning this goal — collected once, honoured every turn.

    An outline used to be designed from the goal and the materials alone, so
    the same "I want to learn linear algebra" produced the same route for a
    second-year undergraduate and for a backend engineer with six evenings.
    These are the things only the learner knows; the tutor can read the
    material's own difficulty for itself.

    Intake answers are free text on purpose. The useful answer to "how much time do
    you have" is "两周，每天晚上一小时", not an enum the learner has to be
    translated into. Empty means never asked, which is why nothing here is
    required: a goal created before intake existed reads as a profile with
    nothing in it, and the tutor simply asks.
    """

    model_config = ConfigDict(extra="ignore")

    #: What they can already do — where the route should start, and where
    #: ``probe`` should aim.
    prior_knowledge: str = ""
    #: What "done" means to them. "Read papers in the field" and "implement it
    #: myself" are different routes over the same subject.
    target_level: str = ""
    #: How much time they have. Sizes the outline.
    time_budget: str = ""
    #: How they want it taught — language, worked examples over prose,
    #: intuition before formalism.
    preferences: str = ""
    #: Explicit sequencing preference. Existing paths keep the diagnostic default.
    teaching_strategy: Literal["probe_first", "teach_first"] = "probe_first"
    #: Anything else worth carrying that the four fields above do not hold.
    notes: str = ""
    teaching_preferences: dict[str, TeachingPreference] = Field(default_factory=dict)
    teaching_observations: dict[str, TeachingObservation] = Field(default_factory=dict)
    # Phase 0 incremental pacing & curriculum alignment fields
    study_goal: Literal["sync_class", "self_study", "remediate_gaps", "exam_sprint"] = "self_study"
    weekly_minutes_budget: int = Field(default=180, ge=60, le=1200)
    study_days_per_week: int = Field(default=5, ge=2, le=7)
    target_exam_date: str | None = None
    current_school_unit_id: str | None = None
    kaoyan_track: KaoyanTrack | None = None
    active_exam_set_ids: list[str] = Field(default_factory=list)
    updated_at: float = Field(default_factory=time.time)

    @field_validator("kaoyan_track", mode="before")
    @classmethod
    def _normalize_kaoyan_track(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                return None
            low = cleaned.lower()
            if low == "all":
                return "all"
            up = cleaned.upper()
            if up in {"M1", "M2", "M3"}:
                return up
        return value

    def is_empty(self) -> bool:
        """Whether intake has produced nothing yet."""
        return not any(
            (
                self.prior_knowledge.strip(),
                self.target_level.strip(),
                self.time_budget.strip(),
                self.preferences.strip(),
                self.teaching_strategy != "probe_first",
                self.notes.strip(),
                self.teaching_preferences,
                self.study_goal != "self_study",
                self.weekly_minutes_budget != 180,
                self.study_days_per_week != 5,
                bool((self.target_exam_date or "").strip()),
                bool((self.current_school_unit_id or "").strip()),
                self.kaoyan_track not in (None, "all"),
                bool(self.active_exam_set_ids),
            )
        )


ReadingExtensionResultType = Literal[
    "card",
    "quiz",
    "feedback",
    "browser_speech",
]


class ReadingProgressRecord(BaseModel):
    """One material's Reading progress in an account's learning records."""

    model_config = ConfigDict(extra="ignore")

    material_id: str
    latest_locator: int = Field(ge=1)
    latest_percentage: float = Field(ge=0.0, le=1.0)
    furthest_locator: int = Field(ge=1)
    furthest_percentage: float = Field(ge=0.0, le=1.0)
    updated_at: float = Field(default_factory=time.time)


class ReadingActivityRecord(BaseModel):
    """One successful Reading-extension action, without source content."""

    model_config = ConfigDict(extra="ignore")

    activity_id: str
    material_id: str
    extension_id: str
    action: str
    locator: int = Field(ge=1)
    result_type: ReadingExtensionResultType
    created_at: float = Field(default_factory=time.time)


class ReadingLearningRecords(BaseModel):
    """Account-scoped Reading summary for reporting surfaces."""

    model_config = ConfigDict(extra="ignore")

    progress: list[ReadingProgressRecord] = Field(default_factory=list)
    activities: list[ReadingActivityRecord] = Field(default_factory=list)


class DetourFrame(BaseModel):
    model_config = ConfigDict(extra="ignore")

    detour_id: str
    target_atlas_kc_id: str
    target_name_zh: str = ""
    parent_kp_id: str
    trigger_misconception_code: str = ""
    depth: int = Field(default=1, ge=1, le=2)
    stage: Literal["hook", "worked_example", "micro_check"] = "hook"
    created_at: float = Field(default_factory=time.time)


class PlacementTestOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mode: Literal["probed_direct", "inferred_ancestor"] = "probed_direct"
    posterior: float = Field(default=0.85, ge=0.0, le=1.0)
    tested_at: float = Field(default_factory=time.time)
    template_quality: Literal["dedicated", "generic", "module_level", "dedicated_verified"] = "dedicated"
    confidence_tier: ConfidenceTier | None = None
    spot_check_due_at: float | None = None
    outer_fringe_snapshot: list[str] = Field(default_factory=list)

    @property
    def normalized_template_quality(self) -> TemplateQuality:
        return normalize_template_quality(self.template_quality)


class StepHintLevel(BaseModel):
    """One progressive hint level inside a step-scaffold problem."""

    model_config = ConfigDict(extra="ignore")

    level: Literal[1, 2, 3]
    kind: Literal["text_hint", "sub_scaffold", "worked_step"]
    prompt_zh: str
    prompt_en: str = ""
    sub_answer_type: Literal["", "numeric", "symbolic", "equation", "choice", "short"] = ""
    sub_expected: str = ""
    sub_options: list[str] | dict[str, str] = Field(default_factory=list)
    sub_checker: str = ""
    quantity_kind: Literal["default", "temp_point", "temp_diff"] = "default"
    enforce_target_unit: bool = False
    unit_suffix: str | None = None


class ProblemStepSpec(BaseModel):
    """Authoritative step contract for OATutor-style L0/L1/L2 scaffolding."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    step_id: str
    step_index: int = Field(ge=1)
    kc_id: str
    prompt_zh: str
    prompt_en: str = ""
    action_zh: str
    why_zh: str
    answer_type: Literal["numeric", "symbolic", "equation", "choice", "short"]
    expected_answer: str
    checker: str = ""
    options: list[str] | dict[str, str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("options", "step_options"),
    )
    quantity_kind: Literal["default", "temp_point", "temp_diff"] = "default"
    enforce_target_unit: bool = False
    unit_suffix: str | None = None
    distractor_misconceptions: dict[str, str] = Field(default_factory=dict)
    hints: list[StepHintLevel] = Field(min_length=1, max_length=3)


class StepScaffoldProblemSpec(BaseModel):
    """Unified L0/L1/L2 step-scaffold problem specification."""

    model_config = ConfigDict(extra="ignore")

    problem_id: str
    atlas_kc_id: str
    subject_id: str
    template_quality: TemplateQuality = "dedicated_verified"
    variant_family: str = "pre"
    angle: str = ""
    supports_unseen_transfer: bool = True
    difficulty_b: float = 0.0
    stem_zh: str
    stem_en: str = ""
    steps: list[ProblemStepSpec] = Field(default_factory=list)
    final_answer: str
    final_options: list[dict[str, str]] = Field(default_factory=list)
    concept_rubric: list[dict[str, Any]] = Field(default_factory=list)
    symbolic_proof_mode: Literal["sympy_proved", "plugin_proved", "rubric_and_audit"] = "sympy_proved"
    audit_status: AuditStatus = "pending_review"
    reference_solver: str = ""
    instantiated_params: dict[str, Any] = Field(default_factory=dict)
    diagram_svg: str = ""
    lab_param_overrides: dict[str, Any] = Field(default_factory=dict)

    @field_validator("template_quality", mode="before")
    @classmethod
    def _normalize_tq(cls, value: Any) -> TemplateQuality:
        return normalize_template_quality(value if isinstance(value, str) or value is None else str(value))

    @field_validator("audit_status", mode="before")
    @classmethod
    def _normalize_as(cls, value: Any) -> AuditStatus:
        return normalize_audit_status(value if isinstance(value, str) or value is None else str(value))


class LessonPhaseState(BaseModel):
    """Serializable 5-phase micro-lesson state machine snapshot."""

    model_config = ConfigDict(extra="ignore")

    phase: Literal["p1_hook", "p2_build", "p3_l0_demo", "p4_l1_scaffold", "p5_l2_transfer"] = "p1_hook"
    discipline_family: DisciplineFamily = "math"
    active_problem_id: str = ""
    step_cursor: int = Field(default=0, ge=0)
    hint_level_per_step: dict[str, int] = Field(default_factory=dict)
    is_paused_for_qna: bool = False
    fast_tracked: bool = False
    last_rollback_reason: str = ""


class CrossSubjectBridgeRef(BaseModel):
    """Three-state cross-subject prerequisite/reference edge in split v2 Atlas."""

    model_config = ConfigDict(extra="ignore")

    source_kc_id: str = ""
    target_subject: str
    target_kc_id: str = ""
    legacy_v1_hint: str = ""
    relation: Literal["hard_prereq", "soft_reference"] = "hard_prereq"
    status: Literal["resolved_v2", "legacy_v1_fallback", "pending_bridge"] = "resolved_v2"
    concept_zh: str = ""


class AtlasSubKcV2(BaseModel):
    """Atomic sub-KC node in the split 10-subject v2 Atlas."""

    model_config = ConfigDict(extra="ignore")

    sub_kc_id: str
    subject_id: str
    unit_id: str
    topic_id: str
    name_zh: str
    kp_type: KnowledgeType
    tier: KnowledgeTier = "A"
    est_minutes: int = Field(default=6, ge=1)
    difficulty_tier: int = Field(default=3, ge=1, le=5)
    is_placement_anchor: bool = False
    semester_order: int = 1
    hs_term: int | None = None
    global_semester_order: int | None = None
    course_phase: int | None = None
    kaoyan_tracks: list[str] = Field(default_factory=list)
    prerequisite_ids: list[str] = Field(default_factory=list)
    soft_reference_ids: list[str] = Field(default_factory=list)
    cross_subject_bridges: list[CrossSubjectBridgeRef] = Field(default_factory=list)
    legacy_v1_kc_ids: list[str] = Field(default_factory=list)
    misconception_codes: list[str] = Field(default_factory=list)
    verifier_binding: dict[str, str] = Field(default_factory=dict)
    visualizer_binding: dict[str, Any] = Field(default_factory=dict)
    template_quality: TemplateQuality = "generic"

    @field_validator("template_quality", mode="before")
    @classmethod
    def _normalize_tq(cls, value: Any) -> TemplateQuality:
        return normalize_template_quality(value if isinstance(value, str) or value is None else str(value))


class AtlasTopicV2(BaseModel):
    """Lesson-sized topic grouping sub-KCs inside a unit."""

    model_config = ConfigDict(extra="ignore")

    topic_id: str
    unit_id: str
    title_zh: str
    textbook_section: str = ""
    est_minutes: int = 0
    tier: KnowledgeTier = "A"
    kaoyan_tracks: list[str] = Field(default_factory=list)
    legacy_v1_kc_ids: list[str] = Field(default_factory=list)
    sub_kc_ids: list[str] = Field(default_factory=list)


class AtlasUnitV2(BaseModel):
    """Unit specification inside a subject's curriculum plan & v2 Atlas."""

    model_config = ConfigDict(extra="ignore")

    unit_id: str
    module_id: str = ""
    semester_id: str = ""
    semester_order: int = 1
    hs_term: int | None = None
    global_semester_order: int | None = None
    course_phase: int | None = None
    order: int = 1
    name_zh: str
    core_literacy_goals_zh: list[str] = Field(default_factory=list)
    prereq_units: list[str] = Field(default_factory=list)
    successor_units: list[str] = Field(default_factory=list)
    core_problem_models_zh: list[str] = Field(default_factory=list)
    misconception_alerts: list[str] = Field(default_factory=list)
    mandatory_experiments: list[str] = Field(default_factory=list)
    kc_tiers: dict[KnowledgeTier, list[str]] = Field(default_factory=dict)
    recommended_hours: float = 0.0
    lesson_splits: list[dict[str, Any]] = Field(default_factory=list)
    unit_exit_criteria: dict[str, float] = Field(default_factory=dict)
    topics: list[AtlasTopicV2] = Field(default_factory=list)


class CurriculumPlanV2(BaseModel):
    """Machine-readable subject curriculum plan (`curriculum_plan.json`)."""

    model_config = ConfigDict(extra="ignore")

    schema_version: str = "curriculum_plan_v1"
    subject_id: str
    discipline_family: DisciplineFamily
    grade_band: str
    official_standard_ref: dict[str, Any] = Field(default_factory=dict)
    edition_aliases: list[str] = Field(default_factory=list)
    curriculum_spine_zh: str = ""
    semesters: list[dict[str, Any]] = Field(default_factory=list)
    units: list[AtlasUnitV2] = Field(default_factory=list)


class StepAttemptRecord(BaseModel):
    """Single deterministic step submission record inside a scaffold session."""

    model_config = ConfigDict(extra="ignore")

    step_id: str
    step_index: int = Field(ge=1)
    kc_id: str
    attempt_number: int = Field(default=1, ge=1)
    user_answer: str = ""
    is_correct: bool
    hint_level_used: int = Field(default=0, ge=0, le=3)
    sub_scaffold_answered: bool = False
    assisted: bool = False
    misconception_code: str = ""
    grading_tier: str = ""
    confidence: CbmConfidence | None = None
    timestamp: float = Field(default_factory=time.time)


class StepScaffoldSessionState(BaseModel):
    """Serializable OATutor-style step-scaffold session snapshot."""

    model_config = ConfigDict(extra="ignore")

    session_id: str
    path_id: str
    problem_id: str
    atlas_kc_id: str
    subject_id: str
    mode: Literal["L0", "L1", "L2"] = "L1"
    phase: Literal[
        "p1_hook",
        "p2_build",
        "p3_l0_demo",
        "p4_l1_scaffold",
        "p5_l2_transfer",
    ] = "p4_l1_scaffold"
    current_step_index: int = Field(default=0, ge=0)
    total_steps: int = Field(default=0, ge=0)
    hint_levels_used: dict[str, int] = Field(default_factory=dict)
    completed_step_ids: list[str] = Field(default_factory=list)
    attempts: list[StepAttemptRecord] = Field(default_factory=list)
    completed_step_results: dict[str, dict[str, Any]] = Field(default_factory=dict)
    explicit_worked_example_mode: bool = False
    worked_example_revealed: bool = False
    unseen: bool = False
    completed: bool = False
    independent_pass: bool = False
    seed: int | str = 0
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)


class WeeklyTelemetry(BaseModel):
    """Learner pacing & fatigue telemetry for anti-burnout rescheduling."""

    model_config = ConfigDict(extra="ignore")

    days_inactive: int = Field(default=0, ge=0)
    unit_time_ratio: float = Field(default=1.0, ge=0.0)
    recent_pass_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    overdue_count: int = Field(default=0, ge=0)


class DailyTaskItem(BaseModel):
    """Single actionable study task inside a daily schedule slot."""

    model_config = ConfigDict(extra="ignore")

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


class PacingKpiSummary(BaseModel):
    """Top 4-metric KPI strip for the 4-in-1 schedule panel."""

    model_config = ConfigDict(extra="ignore")

    plan_progress_pct: int = Field(default=0, ge=0, le=100)
    exam_countdown_days: int | None = None
    weekly_days: int = Field(default=5, ge=1, le=7)
    weekly_minutes: int = Field(default=180, ge=0)
    today_done_count: int = Field(default=0, ge=0)
    today_total_count: int = Field(default=0, ge=0)
    today_remaining_minutes: int = Field(default=0, ge=0)
    fire_saved_reviews_7d: int = Field(default=0, ge=0)


class PacingGanttStage(BaseModel):
    """Unit-level Gantt stage bar for the schedule timeline."""

    model_config = ConfigDict(extra="ignore")

    stage_id: str
    unit_id: str | None = None
    label_zh: str
    start_date: str
    end_date: str
    progress_pct: int = Field(default=0, ge=0, le=100)
    status: Literal["completed", "active", "upcoming", "compressed"] = "upcoming"


class FivePhaseMilestone(BaseModel):
    """5-phase milestone stepper entry for the schedule timeline."""

    model_config = ConfigDict(extra="ignore")

    phase_index: Literal[1, 2, 3, 4, 5]
    label_zh: str
    status: Literal["done", "current", "pending"] = "pending"
    target_date: str | None = None


class DailyPlanSlot(BaseModel):
    """Single study-day allocation across the 3 pacing buckets."""

    model_config = ConfigDict(extra="ignore")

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
    tasks: list[DailyTaskItem] = Field(default_factory=list)


class WeeklyPacingPlan(BaseModel):
    """Macro weekly curriculum pacing plan with anti-burnout elasticity."""

    model_config = ConfigDict(extra="ignore")

    subject_id: str
    week_start: str
    today_iso: str = ""
    study_goal: Literal["sync_class", "self_study", "remediate_gaps", "exam_sprint"] = "self_study"
    weekly_minutes_budget: int = Field(default=180, ge=60, le=1200)
    daily_budget_minutes: int = Field(default=36, ge=1)
    overdue_cap_applied: bool = False
    deferred_overdue_count: int = Field(default=0, ge=0)
    deferred_c_tier_kcs: list[str] = Field(default_factory=list)
    burnout_rescheduled: bool = False
    burnout_notice_zh: str = ""
    burnout_notice_en: str = ""
    kaoyan_track: KaoyanTrack | None = None
    kaoyan_track_active_count: int | None = None
    kaoyan_track_pruned_count: int | None = None
    kaoyan_track_notice_zh: str = ""
    kaoyan_track_notice_en: str = ""
    kaoyan_pruned_kc_ids: list[str] = Field(default_factory=list)
    kpi_summary: PacingKpiSummary = Field(default_factory=PacingKpiSummary)
    gantt_stages: list[PacingGanttStage] = Field(default_factory=list)
    five_phase_milestones: list[FivePhaseMilestone] = Field(default_factory=list)
    days: list[DailyPlanSlot] = Field(default_factory=list)


class TextbookKcLink(BaseModel):
    """Non-FSRS bridge link connecting a textbook page slice to an Atlas KC/unit."""

    model_config = ConfigDict(extra="ignore")

    link_id: str
    material_id: str
    subject_id: str
    unit_id: str = ""
    atlas_kc_id: str
    kc_name_zh: str = ""
    locator_from: int = Field(default=1, ge=1)
    locator_to: int = Field(default=1, ge=1)
    label: str = ""
    path_id: str = ""
    created_at: float = Field(default_factory=time.time)


class LearningProgress(BaseModel):
    model_config = ConfigDict(extra="ignore")

    book_id: str
    # Who is learning this goal. Absent on every path created before intake
    # existed, and on any goal whose learner has not been asked yet — readers
    # treat both the same way, so no migration is needed.
    learner_profile: LearnerProfile | None = None
    # The learner-facing name of this path. Empty means "never named": the
    # display name is then derived (``policy.path_display_name``), which is how
    # every path behaved before this field existed — so an aggregate persisted
    # without it needs no migration.
    name: str = ""
    path_kind: PathKind = "curriculum"
    sprint_deliverable: str = ""
    diagnostic: DiagnosticResult | None = None
    modules: list[LearningModule] = Field(default_factory=list)
    current_module_id: str = ""
    current_stage: LearningStage = LearningStage.DIAGNOSTIC
    current_kp_index: int = 0
    mastery_levels: dict[str, float] = Field(default_factory=dict)
    # Qualitative gate for CONCEPT / DESIGN knowledge points: True once the
    # tutor judges the learner's explanation sufficient (``mastery_assess``).
    # The quantitative ``mastery_levels`` gate covers MEMORY / PROCEDURE.
    qualitative_mastery: dict[str, bool] = Field(default_factory=dict)
    knowledge_types: dict[str, KnowledgeType] = Field(default_factory=dict)
    lesson_evidence: dict[str, dict[str, Any]] = Field(default_factory=dict)
    # Objective-scoped packets that authorize assessment, kept apart from the
    # single ``lesson_evidence`` slot so a later focus/teaching preparation
    # (which overwrites that slot) cannot invalidate an assessment-bound packet.
    # Only objective-scoped packets are stored here; assessment falls back to
    # ``lesson_evidence`` when no preserved packet exists.
    assessment_evidence: dict[str, dict[str, Any]] = Field(default_factory=dict)
    source_grounded: bool = False
    # Exact pages authorized for learner display, kept with the native path.
    # A private retrieval or lesson packet is not a public exposure receipt.
    source_exposures: list[dict[str, Any]] = Field(default_factory=list)
    quiz_attempts: list[QuizAttempt] = Field(default_factory=list)
    error_records: list[ErrorRecord] = Field(default_factory=list)
    # Durable review history used to recompute retention. Distinct from
    # ``quiz_attempts`` (mastery evidence) so the two can evolve separately.
    learning_evidence: list[LearningEvidence] = Field(default_factory=list)
    # One target per learning path; older aggregates load at the baseline 0.9.
    # It is copied into each repetition state when that state is created.
    desired_retention: float = Field(default=0.9, ge=0.7, le=0.99, allow_inf_nan=False)
    # Which review interval strategy this path schedules with. ``None`` is the
    # built-in default template — also how every pre-strategy aggregate reads.
    review_strategy: ReviewStrategyBinding | None = None
    repetition_states: dict[str, RepetitionState] = Field(default_factory=dict)
    review_queue: list[ReviewTask] = Field(default_factory=list)
    # A learner may explicitly claim prior mastery.  Policy exposes this as a
    # separate provenance (``mastery_source=learner``); assessed mastery and
    # its evidence remain untouched and can take over later.
    learner_mastery_overrides: dict[str, LearnerMasteryOverride] = Field(default_factory=dict)
    # Temporarily skipped objectives. These never count as mastered; routing
    # just prefers any other eligible waypoint until only deferred ones remain.
    deferred_objectives: dict[str, DeferredObjective] = Field(default_factory=dict)
    explained_objectives: dict[str, dict[str, Any]] = Field(default_factory=dict)
    # A single outstanding question; grading reads its expected answer so the
    # model never has to recall it across turns.
    pending_question: PendingQuestion | None = None
    feynman_retries: dict[str, int] = Field(default_factory=dict)
    feynman_explanations: dict[str, str] = Field(default_factory=dict)
    stage_failure_counts: dict[str, int] = Field(default_factory=dict)
    stage_failure_notes: dict[str, str] = Field(default_factory=dict)
    # Round 69 P1 (Q5): Consecutive Daily Review lapse counter per KP (`1` = amber decay warning
    # without hijacking forward `next_objective`; `>= 2` = revokes `is_assessed_mastered`).
    review_decay_warnings: dict[str, int] = Field(default_factory=dict)
    # M8-STEM Atlas placement & prerequisite detour stack
    atlas_subject_id: str = ""
    atlas_version: str = ""
    placement_completed: bool = False
    placement_test_outs: dict[str, PlacementTestOut] = Field(default_factory=dict)
    placement_advisory_scores: dict[str, float] = Field(default_factory=dict)
    detour_stack: list[DetourFrame] = Field(default_factory=list)
    detour_deferred_atlas_ids: dict[str, float] = Field(default_factory=dict)
    completed_detour_kc_ids: list[str] = Field(default_factory=list)
    consecutive_miss_streaks: dict[str, int] = Field(default_factory=dict)
    # Phase 0 folded-tier lifecycle, KST outer fringe, delayed recall & 5-phase state machine
    active_unfolded_tiers: list[KnowledgeTier] = Field(
        default_factory=lambda: ["A", "B", "C"],
        min_length=1,
    )
    folded_kc_ids: list[str] = Field(default_factory=list)
    outer_fringe_ids: list[str] = Field(default_factory=list)
    delayed_recall_verified_kps: list[str] = Field(default_factory=list)
    lesson_phase_states: dict[str, LessonPhaseState] = Field(default_factory=dict)
    step_scaffold_sessions: dict[str, StepScaffoldSessionState] = Field(default_factory=dict)
    worked_example_viewed: dict[str, Any] = Field(default_factory=dict)
    familiar_progress: dict[str, float] = Field(default_factory=dict)
    whiteboard_last_frame: dict[str, str] = Field(default_factory=dict)
    whiteboard_deck_ids: dict[str, str] = Field(default_factory=dict)
    quick_check_passed_ids: dict[str, list[str]] = Field(default_factory=dict)
    daily_plan_checkins: dict[str, dict[str, bool]] = Field(default_factory=dict)
    textbook_kc_links: list[TextbookKcLink] = Field(default_factory=list)
    version: int = 0
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)

    @field_validator("active_unfolded_tiers", mode="before")
    @classmethod
    def _normalize_active_unfolded_tiers(cls, value: Any) -> Any:
        if value is None:
            return ["A", "B", "C"]
        if not isinstance(value, (list, tuple, set)):
            return value
        items = list(value)
        if not items:
            return []
        deduped: list[Any] = []
        seen: set[Any] = set()
        for item in items:
            key = item.strip().upper() if isinstance(item, str) else item
            if key not in seen:
                seen.add(key)
                deduped.append(key)
        deduped.sort(key=lambda tier: _KNOWLEDGE_TIER_ORDER.get(str(tier), 99))
        return deduped


__all__ = [
    "TemplateQuality",
    "AuditStatus",
    "MasteryTier",
    "ConfidenceTier",
    "DisciplineFamily",
    "CbmConfidence",
    "KnowledgeTier",
    "KaoyanTrack",
    "UNIV_MATH_SUBJECTS",
    "normalize_template_quality",
    "normalize_audit_status",
    "PathKind",
    "StopLineVerificationMode",
    "StopLineStatus",
    "StopLineCriterion",
    "SourceSliceRef",
    "StopLineSpec",
    "LearnerProfile",
    "KnowledgeType",
    "ErrorType",
    "LearningStage",
    "KnowledgePoint",
    "LearningModule",
    "DiagnosticResult",
    "QuizAttempt",
    "RetryAttempt",
    "ErrorRecord",
    "LearningEvidence",
    "RepetitionState",
    "ReviewTask",
    "ReviewStrategyTemplate",
    "ReviewStrategyBinding",
    "PendingQuestion",
    "InteractionStatus",
    "MasteryInteraction",
    "MasteryEvent",
    "MasteryPathLease",
    "TopicSourceKind",
    "TopicSource",
    "TopicMetadata",
    "MasteryTopic",
    "LearnerMasteryOverride",
    "DeferredObjective",
    "ReadingActivityRecord",
    "ReadingLearningRecords",
    "ReadingProgressRecord",
    "DetourFrame",
    "PlacementTestOut",
    "StepHintLevel",
    "ProblemStepSpec",
    "StepScaffoldProblemSpec",
    "LessonPhaseState",
    "CrossSubjectBridgeRef",
    "AtlasSubKcV2",
    "AtlasTopicV2",
    "AtlasUnitV2",
    "CurriculumPlanV2",
    "StepAttemptRecord",
    "StepScaffoldSessionState",
    "WeeklyTelemetry",
    "DailyPlanSlot",
    "WeeklyPacingPlan",
    "TextbookKcLink",
    "LearningProgress",
]
