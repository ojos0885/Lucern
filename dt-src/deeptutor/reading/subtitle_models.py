"""Caption provenance and the saved range of an optional model translation."""

from typing import Literal

from pydantic import BaseModel, Field


class ChineseCue(BaseModel):
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)
    text: str


class SubtitleBatch(BaseModel):
    first_locator: int
    last_locator: int
    start_seconds: float | None
    end_seconds: float | None
    status: Literal["ready", "not_requested", "retry_required"]
    operation_id: str | None = None


class ChineseSubtitleTrack(BaseModel):
    material_id: str
    revision: int
    target_language: Literal["zh-Hans"]
    track_language: str | None
    display_source: Literal[
        "native_zh",
        "platform_translation",
        "legacy_provider",
        "local_whisper",
        "model_translation",
        "none",
    ]
    provider_source: Literal[
        "native_zh", "platform_translation", "legacy_provider", "local_whisper", "none"
    ]
    transcript_source: Literal[
        "youtube_captions", "local_whisper", "imported_captions", "material", "unavailable"
    ]
    status: Literal["ready", "translation_available", "transcription_required", "retry_required"]
    provider_status: Literal[
        "ready", "unavailable", "disabled", "dependency_missing", "not_applicable"
    ]
    cues: list[ChineseCue]
    translations: dict[str, str]
    batch: SubtitleBatch | None
