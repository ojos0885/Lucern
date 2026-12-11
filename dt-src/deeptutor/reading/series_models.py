"""The course directory used by the reading API and its on-disk metadata cache."""

from typing import Literal

from pydantic import BaseModel, Field


class CourseEpisode(BaseModel):
    position: int = Field(ge=1)
    id: str
    title: str
    available: bool
    unavailable_reason: Literal["private", "deleted", "restricted", "unavailable"] | None = None
    duplicate_of: int | None = Field(default=None, ge=1)


class CourseChoice(BaseModel):
    id: str
    title: str = ""


class CourseSnapshot(CourseChoice):
    items: list[CourseEpisode] = Field(default_factory=list)
    complete: bool = False
    expected: int | None = Field(default=None, ge=0)
    checked: float = Field(default=0, ge=0, allow_inf_nan=False)
    reason: Literal["source_unavailable", "pagination_interrupted", "hidden_entries", "count_mismatch", "total_unknown"] | None = None


class VideoSeriesResponse(CourseSnapshot):
    items: list[CourseEpisode]
    complete: bool
    expected: int | None
    status: Literal["needs_playlist", "ambiguous", "complete", "partial", "stale", "unavailable"]
    source: Literal["none", "selected", "source_link", "saved", "cached_membership", "known_course"]
    received: int
    membership_confirmed: bool
    stale: bool = False
    candidates: list[CourseChoice] = Field(default_factory=list)
