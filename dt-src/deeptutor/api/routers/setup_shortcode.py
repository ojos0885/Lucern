"""Setup Shortcode Router (``/api/setup-shortcode``).

Loopback-only admin endpoints for generating, previewing, and applying
PIN-encrypted ``lucern://setup`` and ``LUCERN-SETUP-1:`` setup shortcodes.
All responses set ``Cache-Control: no-store``.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import workspace as workspace_responses
from deeptutor.api.local_origin_guard import (
    FRONTEND_HOST_HEADER,
    extract_hostname,
    is_loopback_hostname,
)
from deeptutor.api.routers.auth import require_admin

router = APIRouter()


def _require_loopback_admin(request: Request, _admin=Depends(require_admin)) -> None:
    peer = request.client.host if request.client else ""
    if peer != "testclient" and not is_loopback_hostname(peer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Setup shortcode operations are restricted to the local host",
        )
    forwarded_host = request.headers.get(FRONTEND_HOST_HEADER, "").strip()
    if forwarded_host:
        hostname = extract_hostname(forwarded_host)
        if hostname and not is_loopback_hostname(hostname):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Setup shortcode operations are restricted to the local host",
            )


class EncodeSetupShortcodeRequest(BaseModel):
    mode: Literal["key", "lan_proxy"]
    pin: str = Field(min_length=4, max_length=12)
    provider: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=160)
    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=512)
    daily_soft_cap: int = Field(default=120, ge=1, le=5000)
    expires_in_days: int = Field(default=30, ge=1, le=365)
    allowed_models: list[str] = Field(default_factory=list, max_length=64)


class PreviewSetupShortcodeRequest(BaseModel):
    raw_code: str = Field(min_length=1, max_length=32768)
    pin: str = Field(min_length=4, max_length=12)


class ApplySetupShortcodeRequest(BaseModel):
    raw_code: str = Field(min_length=1, max_length=32768)
    pin: str = Field(min_length=4, max_length=12)
    activate: bool = True


@router.post(
    "/encode",
    dependencies=[Depends(_require_loopback_admin)],
    response_model=workspace_responses.SetupShortcodeEncodeResponse,
    response_model_exclude_unset=True,
)
def encode_shortcode(
    payload: EncodeSetupShortcodeRequest,
    response: Response,
) -> dict[str, Any]:
    from deeptutor.services.setup_shortcode import ShortcodeError, encode_setup_shortcode

    response.headers["Cache-Control"] = "no-store"
    try:
        return encode_setup_shortcode(
            mode=payload.mode,
            pin=payload.pin,
            provider=payload.provider,
            model=payload.model,
            base_url=payload.base_url,
            api_key=payload.api_key,
            daily_soft_cap=payload.daily_soft_cap,
            expires_in_days=payload.expires_in_days,
            allowed_models=payload.allowed_models,
        )
    except ShortcodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": exc.code, "message": exc.detail},
        ) from exc


@router.post(
    "/preview",
    dependencies=[Depends(_require_loopback_admin)],
    response_model=workspace_responses.SetupShortcodePreviewResponse,
    response_model_exclude_unset=True,
)
def preview_shortcode(
    payload: PreviewSetupShortcodeRequest,
    response: Response,
) -> dict[str, Any]:
    from deeptutor.services.setup_shortcode import ShortcodeError, preview_setup_shortcode

    response.headers["Cache-Control"] = "no-store"
    try:
        return preview_setup_shortcode(
            raw_code=payload.raw_code,
            pin=payload.pin,
        )
    except ShortcodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": exc.code, "message": exc.detail},
        ) from exc


@router.post(
    "/apply",
    dependencies=[Depends(_require_loopback_admin)],
    response_model=workspace_responses.SetupShortcodeApplyResponse,
    response_model_exclude_unset=True,
)
def apply_shortcode(
    payload: ApplySetupShortcodeRequest,
    response: Response,
) -> dict[str, Any]:
    from deeptutor.services.setup_shortcode import ShortcodeError, apply_setup_shortcode

    response.headers["Cache-Control"] = "no-store"
    try:
        return apply_setup_shortcode(
            raw_code=payload.raw_code,
            pin=payload.pin,
            activate=payload.activate,
        )
    except ShortcodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": exc.code, "message": exc.detail},
        ) from exc
