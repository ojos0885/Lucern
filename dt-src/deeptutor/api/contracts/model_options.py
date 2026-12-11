"""Redacted options for authorized model selections."""

from pydantic import BaseModel, ConfigDict


class LLMOption(BaseModel):
    model_config = ConfigDict(extra="allow")
    profile_id: str
    model_id: str
    model: str
    provider: str
    supported_reasoning_efforts: list[str] | None = None


class LLMOptionsResponse(BaseModel):
    active: dict[str, str] | None
    options: list[LLMOption]
