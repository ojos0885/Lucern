"""Sanitized observations from a provider's read-only account API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class FreeDailyRequestObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["openrouter_key_api"]
    window: Literal["utc_day"]
    used: int = Field(ge=0)
    limit: int = Field(ge=0)
    remaining: int = Field(ge=0)
    observed_at: float
    expires_at: float
    resets_at: int


class OfficialFundsObservation(BaseModel):
    model_config = ConfigDict(extra="allow")
    free_model_daily_requests: FreeDailyRequestObservation | None = None


class ProviderFundsView(BaseModel):
    model_config = ConfigDict(extra="allow")
    schema_version: Literal[1]
    official: OfficialFundsObservation | None
