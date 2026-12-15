"""Reviewable original questions. Identity, source order and marks are independent."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .models import (
    StudyIndex,
    StudyKey,
    StudyLanguage,
    StudyModel,
    StudyMutation,
    StudySelection,
    StudySource,
)
from .playbook_models import ChapterScoreWeight, ExamDiagnosticReport, ExamPlaybook

Coord = Annotated[float, Field(ge=0, le=1)]
PartLabel = Annotated[str, Field(min_length=1, max_length=60)]
ShortText = Annotated[str, Field(min_length=1, max_length=160)]


class PaperRegion(StudyModel):
    page: StudyIndex
    box: list[Coord] = Field(min_length=4, max_length=4)
    kind: Literal["question", "figure", "table"] = "question"

    @model_validator(mode="after")
    def nonempty(self):
        x0, y0, x1, y1 = self.box
        if x1 <= x0 or y1 <= y0:
            raise ValueError("Empty page selection")
        return self


class PaperPrerequisite(StudyModel):
    item_id: StudyKey
    use: Literal["given", "result"]


class PaperItem(StudyModel):
    item_id: StudyKey
    parent_id: StudyKey | None = None
    number: PartLabel
    prompt: str = Field(max_length=16_000)
    regions: list[PaperRegion] = Field(min_length=1, max_length=48)
    marks: float | None = Field(default=None, gt=0, le=1000)
    method: str = Field(default="", max_length=120)
    concepts: list[ShortText] = Field(default_factory=list, max_length=16)
    conditions: str = Field(default="", max_length=1500)
    level: Literal["basic", "standard", "advanced"] | None = None
    level_reason: str = Field(default="", max_length=300)
    dependencies: list[PaperPrerequisite] = Field(default_factory=list, max_length=12)
    solution: StudySelection | None = None
    rubric: StudySelection | None = None
    needs_figure: bool = False
    checked: bool = False

    @model_validator(mode="after")
    def valid_review(self):
        if self.level and not self.level_reason:
            raise ValueError("A difficulty rating needs a reason")
        if any(item and not item.locator for item in (self.solution, self.rubric)):
            raise ValueError("Please specify the page for each reference.")
        return self


class PreviewPaper(StudySource):
    language: StudyLanguage = "zh"


class ConfirmPaper(StudyMutation):
    revision: StudyIndex
    fingerprint: StudyKey
    items: list[PaperItem] = Field(min_length=1, max_length=400)
    change: str = Field(default="", max_length=400)


class PaperEdition(StudySource):
    version: int
    fingerprint: StudyKey
    items: list[PaperItem]
    change: str = ""
    reviewed_at: float | None = None


class PaperView(PaperEdition):
    title: str
    pages: int
    year: int | None = None
    role: Literal["paper", "assignment"]
    issues: dict[str, list[str]]
    unattached_pages: list[int]
    ready_count: int
    unlinked_references: int = 0


class PaperOrigin(StudySource):
    version: int
    item_id: StudyKey
    number: str
    page: int
    method: str
    concepts: list[str]
    identity: str
    ready: bool
    issues: list[str]
    result_items: list[StudyKey] = Field(default_factory=list)
    marks: float | None = None
    prompt_excerpt: str = ""
    region_box: list[float] | None = Field(default=None, min_length=4, max_length=4)


class PaperCount(StudySource):
    title: str
    role: Literal["paper", "assignment"]
    year: int | None = None
    version: int = 0
    duplicate_of: StudyKey | None = None
    available: bool = True
    origins: list[PaperOrigin] = Field(default_factory=list)
    total_marks: float | None = None
    complete_marks: bool = False


class PaperIndex(StudyModel):
    papers: list[PaperCount]
    paper_count: int
    dated_count: int
    years: list[int]
    ready_count: int
    unique_count: int
    held_count: int
    chapter_weights: list[ChapterScoreWeight] = Field(default_factory=list)
    diagnostic: ExamDiagnosticReport | None = None
    playbook: ExamPlaybook | None = None
