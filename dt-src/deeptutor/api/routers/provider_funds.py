"""Admin-only provider funds; uses saved credentials, never credentials in payloads."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from deeptutor.api.contracts.provider_funds import ProviderFundsView
from deeptutor.multi_user.context import get_current_user
from deeptutor.services.settings import provider_funds as service
from deeptutor.services.settings.provider_funds_store import FundsConflict, FundsUnavailable

router = APIRouter()


class ProviderRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection_id: str | None = Field(None, min_length=1, max_length=200, pattern=r"^[\w.-]+$")
    service: Literal["llm", "task", "embedding", "search", "tts", "stt", "imagegen", "videogen"] | None = None
    profile_id: str | None = Field(None, min_length=1, max_length=200, pattern=r"^[\w.-]+$")

    @model_validator(mode="after")
    def one_identity(self):
        if not ((self.connection_id and not self.service and not self.profile_id) or
                (not self.connection_id and self.service and self.profile_id)):
            raise ValueError("Choose exactly one saved provider.")
        return self


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: ProviderRef
    connection_revision: str = Field(pattern=r"^[a-f0-9]{64}$")


class ManualRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: str = Field(min_length=1, max_length=32, pattern=r"^\d+(\.\d{1,8})?$")
    currency: Literal["CNY", "USD", "EUR", "GBP", "JPY", "HKD"]
    observed_at: float = Field(ge=946684800, allow_inf_nan=False)
    expires_at: float = Field(ge=946684800, allow_inf_nan=False)


class ManualRequest(RefreshRequest):
    expected_version: int = Field(ge=0, le=2**53 - 1)
    kind: Literal["snapshot", "budget"]
    record: ManualRecord | None
    request_id: str = Field(min_length=8, max_length=100, pattern=r"^[\w-]+$")


def authorize(response: Response):
    response.headers["Cache-Control"] = "no-store"
    if not get_current_user().is_admin:
        raise HTTPException(403, detail="Provider funds are available only to administrators.")


def translate(exc: Exception):
    if isinstance(exc, FundsConflict):
        raise HTTPException(409, detail="Provider or funds changed. Reload the saved state; your draft can be retained.") from None
    if isinstance(exc, FundsUnavailable):
        raise HTTPException(503, detail="Saved funds records could not be read or confirmed.") from None
    raise HTTPException(400, detail="Invalid provider or funds record.") from None


@router.get("", response_model=ProviderFundsView, response_model_exclude_unset=True)
def get_funds(response: Response, connection_id: str | None = Query(None, max_length=200),
              service_name: str | None = Query(None, alias="service", max_length=20),
              profile_id: str | None = Query(None, max_length=200)):
    authorize(response)
    try:
        ref = ProviderRef(connection_id=connection_id, service=service_name, profile_id=profile_id)
        return service.view(ref.model_dump(exclude_none=True))
    except (ValueError, FundsUnavailable) as exc:
        translate(exc)


@router.post("/refresh", response_model=ProviderFundsView, response_model_exclude_unset=True)
async def refresh_funds(payload: RefreshRequest, response: Response):
    authorize(response)
    try:
        return await service.refresh(payload.ref.model_dump(exclude_none=True), payload.connection_revision)
    except (ValueError, FundsUnavailable) as exc:
        translate(exc)


@router.put("/manual", response_model=ProviderFundsView, response_model_exclude_unset=True)
def save_funds(payload: ManualRequest, response: Response):
    authorize(response)
    try:
        return service.save_manual(payload.ref.model_dump(exclude_none=True), payload.connection_revision,
                                   payload.expected_version, payload.kind,
                                   payload.record.model_dump() if payload.record else None, payload.request_id)
    except (ValueError, FundsUnavailable) as exc:
        translate(exc)
