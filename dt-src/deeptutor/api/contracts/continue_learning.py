"""The home card's durable source location, in the original medium's units."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses.settings import LearningProfileSummary

RenderMode = Literal["text", "pdf", "epub", "video", "audio"]


class SavedPlayback(BaseModel):
    kind: Literal["time"]
    seconds: float = Field(ge=0, allow_inf_nan=False)
    duration_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None
    source: Literal["saved_playback"]


class SavedPage(BaseModel):
    kind: Literal["page"]
    page: int = Field(ge=1)
    total_pages: int = Field(ge=1)
    source: Literal["saved_reader"]


class SavedUnit(BaseModel):
    kind: Literal["unit"]
    unit: Literal["chapter", "slide", "section", "segment"]
    locator: int = Field(ge=1)
    total_units: int = Field(ge=1)
    source: Literal["saved_reader"]


class ResumeMaterial(BaseModel):
    material_id: str
    title: str
    render_mode: RenderMode
    # Kept for clients predating typed progress. For media these are cue locators.
    page: int
    page_offset: int
    total_pages: int
    percentage: float
    last_opened_at: float


class ReadingResume(BaseModel):
    material: ResumeMaterial
    workspace_id: str
    saved_at: float | None
    progress: Annotated[SavedPlayback | SavedPage | SavedUnit, Field(discriminator="kind")] | None


class ContinueChat(BaseModel):
    session_id: str
    title: str
    capability: str
    updated_at: float
    summary: str


class ContinueLearningResponse(BaseModel):
    resume: ReadingResume | None
    session: ContinueChat | None
    server_time: float
    cognitive_profile: LearningProfileSummary | None = None
    sample_packs: list[str] | None = None

    def model_dump(self, **kwargs: Any) -> dict[str, Any]:
        data = super().model_dump(**kwargs)
        if not kwargs.get("exclude_unset"):
            for field_name in ("cognitive_profile", "sample_packs"):
                if field_name not in self.model_fields_set:
                    data.pop(field_name, None)
        return data
