"""Public types for course-scoped reading. The browser never supplies an owner."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

StudyRole = Literal["lecture", "textbook", "paper", "assignment", "solution", "rubric"]
StudyMode = Literal["reading", "exam"]
StudyLanguage = Literal["zh", "en"]
StudyKey = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9_.-]+$")]
StudyTitle = Annotated[str, Field(min_length=1, max_length=160)]
StudyIndex = Annotated[int, Field(ge=1, le=1_000_000)]


class StudyModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class StudyMutation(StudyModel):
    request_id: StudyKey
    base_version: int = Field(ge=0)


class StudySource(StudyModel):
    material_id: StudyKey
    revision: StudyIndex


class StudyLink(StudySource):
    role: StudyRole
    year: int | None = Field(default=None, ge=1800, le=2200)

    @model_validator(mode="after")
    def year_is_for_papers(self):
        if self.role != "paper" and self.year is not None:
            raise ValueError("Only papers have an exam year.")
        return self


class StudyMaterial(StudyLink):
    title: str
    unit: str
    unit_count: int
    format: str
    status: Literal["ready", "changed", "unavailable"]
    current_revision: int | None = None


class StudySettings(StudyModel):
    materials: list[StudyLink] = Field(default_factory=list, max_length=96)
    path_id: StudyKey | None = None


class PutStudySettings(StudyMutation, StudySettings):
    pass


class StudySelection(StudySource):
    locator: StudyIndex | None = None
    quote: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def quote_has_locator(self):
        if self.quote and self.locator is None:
            raise ValueError("A selected passage needs a locator.")
        return self


class StudyCitation(StudySource):
    locator: StudyIndex
    quote: str = Field(min_length=1, max_length=2400)
    role: StudyRole
    title: str
    offset: int = Field(ge=0)


class StudyConsultation(StudyModel):
    request_id: StudyKey
    question: str = Field(min_length=1, max_length=1000)
    sources: list[StudySelection] = Field(min_length=1, max_length=8)
    explain: bool = False
    language: StudyLanguage = "zh"
    question_id: StudyKey | None = None
    step: str = Field(default="", max_length=400)
    response_style: Literal["default", "four_step"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    playbook_excerpt: str | None = Field(
        default=None, max_length=2000, exclude_if=lambda v: v is None
    )
    knowledge_point: str | None = Field(
        default=None, max_length=160, exclude_if=lambda v: v is None
    )


StudyStop = Literal[
    "monthly_limit",
    "operation_limit",
    "need_rate",
    "check_budget",
    "provider_quota",
    "rate_limited",
]


class StudyUsage(StudyModel):
    # Only expose the locally measured terms, never provider IDs, keys or hosts.
    local: bool = False
    has_price: bool | None = None
    status: str
    tokens: int | None = None
    estimated: bool = False
    currency: str | None = None
    cost_low: float | None = None
    cost_high: float | None = None


class StudyLookup(StudyModel):
    lookup_id: StudyKey
    searched: list[StudySelection]
    matches: list[StudyCitation]
    citations: list[StudyCitation]
    status: Literal["no_match", "excerpt", "explained", "unverified", "unavailable"]
    explanation: str = ""
    usage: list[StudyUsage] = Field(default_factory=list)
    metering_complete: bool = True
    stopped_by: StudyStop | None = None


class SaveStudyNote(StudyModel):
    request_id: StudyKey
    lookup_id: StudyKey
    text: str = Field(default="", max_length=4000)
    include_explanation: bool = False


RecallRating = Literal["again", "remembered"]


class ReadingChoice(StudyModel):
    model_config = ConfigDict(str_strip_whitespace=False)
    citation: int
    before: str
    after: str
    options: list[str]


class ReadingAnswer(StudyModel):
    selection: str
    matches: bool
    saved_at: float


class ReadingRecall(StudyModel):
    card_id: StudyKey
    version: int = 0
    rating: RecallRating | None = None
    rated_at: float | None = None
    question: ReadingChoice | None = None
    attempts: int = 0
    recent: list[ReadingAnswer] = Field(default_factory=list, max_length=6)


class StudyNote(StudyModel):
    note_id: StudyKey
    text: str
    question: str
    explanation: str
    citations: list[StudyCitation]
    saved_at: float
    unavailable: bool = False
    # Loaded from progress only after the original excerpt has passed the
    # access check. Never persist this projection as part of a note snapshot.
    recall: ReadingRecall | None = Field(default=None, exclude_if=lambda v: v is None)


class StudyLesson(StudyModel):
    # Existing courses can use localized lesson IDs. These are never used as paths.
    id: str = Field(min_length=1)
    title: StudyTitle
    source: StudySelection | None = None
    topics: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        default_factory=list, max_length=20
    )
    covered: bool = False


class StudyOutline(StudyModel):
    version: int = 0
    lessons: list[StudyLesson] = Field(default_factory=list)
    held: int = 0
    syllabus_version: str = ""


class StudyPageRange(StudyModel):
    first: int = Field(ge=1, le=1_000_000, strict=True)
    last: int = Field(ge=1, le=1_000_000, strict=True)

    @model_validator(mode="after")
    def bounded(self):
        if not 0 <= self.last - self.first < 100:
            raise ValueError("Choose between one and one hundred consecutive units.")
        return self


class ProposeStudyOutline(StudyModel):
    page_range: StudyPageRange | None = None
    goal: str = Field(default="", max_length=400)
    sources: list[StudySelection] = Field(default_factory=list, max_length=8)
    language: StudyLanguage = "zh"

    @model_validator(mode="after")
    def unambiguous_range(self):
        if self.page_range is not None and (
            len(self.sources) != 1 or self.sources[0].locator is not None
        ):
            raise ValueError("A page range requires one whole course material.")
        return self


class ConfirmStudyOutline(StudyMutation):
    syllabus_version: str = Field(min_length=1, max_length=80)
    lessons: list[StudyLesson] = Field(min_length=1, max_length=100)


class StudyReceipt(StudyModel):
    lookup_id: StudyKey
    created_at: float
    status: Literal["explained", "unverified", "unavailable", "interrupted"]
    usage: list[StudyUsage] = Field(default_factory=list)
    metering_complete: bool = False
    stopped_by: StudyStop | None = None


class CourseStudyView(StudyModel):
    course_id: str
    name: str
    archived: bool = False
    version: int
    materials: list[StudyMaterial]
    path_id: str | None = None
    outline: StudyOutline
    strict: bool
    active_attempt_id: str | None = None
    receipts: list[StudyReceipt] = Field(default_factory=list)
    notes: list[StudyNote] = Field(default_factory=list)
