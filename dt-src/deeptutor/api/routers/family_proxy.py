"""Scoped LAN Family Proxy API Router (``/api/family-proxy``).

Authenticated strictly via paired ``dt_lan_...`` tokens with ``scope == "family_proxy"``.
Manages deterministic shutdown of the isolated LAN socket listener via router lifespan
so ``api/main.py`` stays untouched.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import workspace as workspace_responses
from deeptutor.services.lan_pairing import (
    DEVICE_TOKEN_PREFIX,
    LanCompanionDevice,
    verify_lan_token,
)
from deeptutor.services.practice.family_proxy_server import (
    FamilyProxyError,
    build_models_payload,
    build_quota_payload,
    prepare_family_proxy_stream,
    run_family_proxy_chat_completion,
    stop_family_proxy_server,
    stream_prepared_family_proxy_sse,
)


@asynccontextmanager
async def _lifespan(_app: Any):
    try:
        yield
    finally:
        stop_family_proxy_server()


router = APIRouter(lifespan=_lifespan)


def _extract_token(authorization: str | None, dt_lan_token: str | None) -> str:
    if authorization:
        parts = authorization.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            candidate = parts[1].strip()
            if candidate.startswith(DEVICE_TOKEN_PREFIX):
                return candidate
    if dt_lan_token and dt_lan_token.startswith(DEVICE_TOKEN_PREFIX):
        return dt_lan_token.strip()
    return ""


def _require_family_proxy_device(
    authorization: str | None = Header(default=None, alias="Authorization"),
    dt_lan_token: str | None = Cookie(default=None, alias="dt_lan_token"),
) -> LanCompanionDevice:
    token = _extract_token(authorization, dt_lan_token)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Family proxy requires a dt_lan_ bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    device = verify_lan_token(token)
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, expired, or revoked family proxy token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if device.scope != "family_proxy":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Companion tokens cannot access family-proxy endpoints",
        )
    return device


class FamilyProxyChatCompletionRequest(BaseModel):
    model: str = Field(min_length=1, max_length=160)
    messages: list[dict[str, Any]] = Field(min_length=1, max_length=256)
    stream: bool = False
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=32768)


@router.get(
    "/v1/models",
    response_model=workspace_responses.FamilyProxyModelsResponse,
    response_model_exclude_unset=True,
)
def list_family_proxy_models(
    response: Response,
    device: LanCompanionDevice = Depends(_require_family_proxy_device),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return build_models_payload(device)


@router.get(
    "/v1/quota",
    response_model=workspace_responses.FamilyProxyQuotaResponse,
    response_model_exclude_unset=True,
)
def get_family_proxy_device_quota(
    response: Response,
    device: LanCompanionDevice = Depends(_require_family_proxy_device),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    try:
        return build_quota_payload(device)
    except FamilyProxyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/v1/chat/completions",
    response_model=workspace_responses.FamilyProxyChatCompletionResponse,
    response_model_exclude_unset=True,
)
async def create_family_proxy_chat_completion(
    payload: FamilyProxyChatCompletionRequest,
    response: Response,
    device: LanCompanionDevice = Depends(_require_family_proxy_device),
) -> Any:
    response.headers["Cache-Control"] = "no-store"
    body = payload.model_dump(exclude_none=True)
    if payload.stream:
        from deeptutor.api.routers._streaming import StreamingResponse

        try:
            model, system_prompt, messages, prompt_tokens, temperature, max_tokens = (
                prepare_family_proxy_stream(device, body)
            )
        except FamilyProxyError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return StreamingResponse(
            stream_prepared_family_proxy_sse(
                device,
                model=model,
                system_prompt=system_prompt,
                messages=messages,
                prompt_tokens=prompt_tokens,
                temperature=temperature,
                max_tokens=max_tokens,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
    try:
        return await run_family_proxy_chat_completion(device, body)
    except FamilyProxyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
