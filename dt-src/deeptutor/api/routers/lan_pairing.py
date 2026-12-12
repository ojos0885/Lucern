"""LAN Companion Pairing Router (``/api/lan-pairing``).

Provides secure 6-digit PIN + pairing-code enrollment so local single-user
installs can pair an iPad or mobile companion over Wi-Fi without ever exposing
host administration or unauthenticated API access to the rest of the LAN.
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
from deeptutor.services.config import load_system_settings
from deeptutor.services.lan_pairing import (
    PairingRateLimitedError,
    claim_pairing_session,
    create_pairing_session,
    list_lan_devices,
    revoke_lan_device,
)
from deeptutor.services.practice.family_proxy_server import ensure_family_proxy_server_started

router = APIRouter()


def _require_loopback_host_admin(request: Request, _admin=Depends(require_admin)) -> None:
    """Only the local computer itself may mint, list, or revoke LAN companion tokens."""
    peer = request.client.host if request.client else ""
    if peer != "testclient" and not is_loopback_hostname(peer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="LAN pairing administration is restricted to the local host",
        )
    forwarded_host = request.headers.get(FRONTEND_HOST_HEADER, "").strip()
    if forwarded_host:
        hostname = extract_hostname(forwarded_host)
        if hostname and not is_loopback_hostname(hostname):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="LAN pairing administration is restricted to the local host",
            )


class CreatePairingSessionRequest(BaseModel):
    device_hint: str = Field(default="", max_length=80)
    ttl_seconds: int = Field(default=300, ge=60, le=600)
    scope: Literal["companion", "family_proxy"] = "companion"
    allowed_models: list[str] = Field(default_factory=list, max_length=64)
    daily_req_limit: int = Field(default=120, ge=1, le=5000)
    daily_token_limit: int = Field(default=200000, ge=1000, le=10000000)
    expires_in_hours: int = Field(default=720, ge=1, le=8760)


class ClaimPairingRequest(BaseModel):
    pairing_code: str = Field(min_length=16, max_length=128)
    pin: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    device_name: str = Field(default="", max_length=80)


@router.post(
    "/sessions",
    dependencies=[Depends(_require_loopback_host_admin)],
    response_model=workspace_responses.CreateSessionResponse,
    response_model_exclude_unset=True,
)
def create_session(
    payload: CreatePairingSessionRequest, response: Response
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    system = load_system_settings()
    backend_port = int(system.get("backend_port") or 8001)
    frontend_port = int(system.get("frontend_port") or 3782)
    # Finish fallible setup before publishing or evicting any one-time sessions.
    proxy_port = ensure_family_proxy_server_started() if payload.scope == "family_proxy" else None
    session = create_pairing_session(
        device_hint=payload.device_hint,
        ttl_seconds=payload.ttl_seconds,
        scope=payload.scope,
        allowed_models=payload.allowed_models,
        daily_req_limit=payload.daily_req_limit,
        daily_token_limit=payload.daily_token_limit,
        expires_in_hours=payload.expires_in_hours,
    )
    if proxy_port is not None:
        session["proxy_port"] = proxy_port
    return {
        **session,
        "backend_port": backend_port,
        "frontend_port": frontend_port,
    }


@router.post(
    "/claim",
    response_model=workspace_responses.ClaimSessionResponse,
    response_model_exclude_unset=True,
)
def claim_session(
    payload: ClaimPairingRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    client_ip = request.client.host if request.client else ""
    try:
        claimed = claim_pairing_session(
            pairing_code=payload.pairing_code,
            pin=payload.pin,
            device_name=payload.device_name,
            client_ip=client_ip,
        )
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Pairing store unavailable. Retry before expiry or request a new code.",
        ) from exc
    except PairingRateLimitedError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    if claimed is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid, expired, or locked pairing credentials",
        )
    # Issue HttpOnly SameSite=Lax companion cookie so browser WebSockets over
    # paired LAN sessions do not need query-string token transport.
    response.set_cookie(
        key="dt_lan_token",
        value=claimed["token"],
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )
    return claimed


@router.get(
    "/devices",
    dependencies=[Depends(_require_loopback_host_admin)],
    response_model=workspace_responses.GetDevicesResponse,
    response_model_exclude_unset=True,
)
def get_devices(response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {"devices": list_lan_devices()}


@router.delete(
    "/devices/{device_id}",
    dependencies=[Depends(_require_loopback_host_admin)],
    response_model=workspace_responses.DeleteDeviceResponse,
    response_model_exclude_unset=True,
)
def delete_device(device_id: str, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    if not revoke_lan_device(device_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Companion device not found or already revoked",
        )
    return {"revoked": True, "device_id": device_id}
