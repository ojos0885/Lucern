"""Validated request config for the AudioOverview 2.0 capability."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AudioOverviewRequestConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(default="", max_length=500)
    target_minutes: int = Field(default=5, ge=1, le=15)
    host_voice: str | None = Field(default=None, min_length=1, max_length=64)
    expert_voice: str | None = Field(default=None, min_length=1, max_length=64)
    max_context_chunks: int = Field(default=6, ge=1, le=12)

    # ADR-AUDIO-2.0 structured sources & pedagogy modes (100% backward-compatible defaults)
    source_kind: Literal["kb", "note", "reading_range", "fsrs_review", "video_lecture"] = "kb"
    pedagogy_mode: Literal["dialogue", "monologue", "exam_drill"] = "dialogue"
    script_style: Literal["two_stage_conversational", "single_pass_legacy"] = (
        "two_stage_conversational"
    )
    material_id: str | None = Field(default=None, max_length=128)
    workspace_id: str | None = Field(default=None, max_length=128)
    page_from: int | None = Field(default=None, ge=1)
    page_to: int | None = Field(default=None, ge=1)
    fsrs_scope: Literal["mistakes", "due", "cram"] = "due"
    entry_ids: list[int] = Field(default_factory=list, max_length=20)
    time_range_sec: tuple[int, int] | None = None
    episode_id: str | None = Field(default=None, max_length=80)


__all__ = ["AudioOverviewRequestConfig"]
