"""Local administration of the credential vault. No API response contains a key or passphrase."""

from __future__ import annotations

import asyncio
from collections import deque
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator

from deeptutor.api.routers.auth import require_admin
from deeptutor.utils.secrets_vault import SecretUnavailable, VaultConflictError, get_vault

from . import common

Kid = Annotated[str, Field(pattern=r"^[a-f0-9]{8}$")]
Passphrase = Annotated[SecretStr, Field(min_length=8, max_length=4096)]
Slot = Literal["electron_safestorage", "windows_dpapi", "passphrase"]
MAX_BODY = 32 * 1024
RATE_WINDOW = 60
RATE_CAP = 8


class VaultIssue(BaseModel):
    file: str
    field: str
    reason: str

    @field_validator("file")
    @classmethod
    def display_filename(cls, value: str) -> str:
        return value.replace("\\", "/").rsplit("/", 1)[-1]


class VaultStatus(BaseModel):
    status: Literal["unlocked", "locked", "unconfigured"]
    kid: Kid | None
    slots: list[Slot]
    reason: str | None
    issues: list[VaultIssue]


class PrivateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class VaultPassphrase(PrivateRequest):
    passphrase: Passphrase


class VaultReset(PrivateRequest):
    confirmed: bool
    expected_kid: Kid | None
    passphrase: Passphrase | None = None


class DesktopUnlock(PrivateRequest):
    kid: Kid
    kek_b64: Annotated[SecretStr, Field(min_length=44, max_length=44)]
    source: Slot | None = None
    previous_kid: Kid | None = None


def _bounded_request(request: Request, limit: int) -> Request:
    if (
        request.headers.get("content-type", "").partition(";")[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(415, "Expected a JSON vault request.")
    size = 0

    async def receive():
        nonlocal size
        message = await request.receive()
        size += len(message.get("body", b""))
        if size > limit:
            raise HTTPException(413, "Vault request is too large.")
        return message

    return Request(request.scope, receive)


class _VaultRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handle(request: Request):
            return await original(
                _bounded_request(request, MAX_BODY) if request.method == "POST" else request
            )

        return handle


def _admin(response: Response, _user=Depends(require_admin)):
    common._require_settings_admin()
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/vault", route_class=_VaultRoute, dependencies=[Depends(_admin)])

# The vault is shared by local administrators. Reserve each attempt before starting
# scrypt, so parallel requests cannot all enter the expensive operation together.
_attempts: deque[float] = deque()
_attempt_lock = Lock()


def _admit_mutation() -> None:
    now = monotonic()
    with _attempt_lock:
        while _attempts and now - _attempts[0] >= RATE_WINDOW:
            _attempts.popleft()
        if len(_attempts) >= RATE_CAP:
            retry = max(1, int(RATE_WINDOW - (now - _attempts[0])) + 1)
            raise HTTPException(
                429,
                "Too many vault requests.",
                headers={"Retry-After": str(retry), "Cache-Control": "no-store"},
            )
        _attempts.append(now)


def _refresh(request, status):
    from deeptutor.services.config.vault_refresh import enqueue_vault_refresh

    enqueue_vault_refresh(request, status)
    return status


@router.get("/status", response_model=VaultStatus)
async def vault_status():
    return await asyncio.to_thread(get_vault().status)


@router.post("/unlock", response_model=VaultStatus)
async def vault_unlock(request: Request, body: VaultPassphrase):
    _admit_mutation()
    status = await asyncio.to_thread(
        get_vault().unlock_with_passphrase, body.passphrase.get_secret_value()
    )
    return _refresh(request, status)


@router.post("/passphrase", response_model=VaultStatus)
async def vault_set_passphrase(request: Request, body: VaultPassphrase):
    _admit_mutation()
    status = await asyncio.to_thread(
        get_vault().add_passphrase_slot, body.passphrase.get_secret_value()
    )
    return _refresh(request, status)


@router.post("/reset", response_model=VaultStatus)
async def vault_reset(request: Request, body: VaultReset):
    _admit_mutation()
    status = await asyncio.to_thread(
        get_vault().reset,
        confirmed=body.confirmed,
        expected_kid=body.expected_kid,
        passphrase=body.passphrase.get_secret_value() if body.passphrase is not None else None,
    )
    return _refresh(request, status)


async def unlock_from_desktop_request(request: Request):
    """Called only after the instance-capability and loopback checks in api.main."""
    from fastapi.responses import JSONResponse

    try:
        body = DesktopUnlock.model_validate_json(await _bounded_request(request, 4096).body())
    except ValidationError:
        raise HTTPException(422, "Invalid vault request.") from None
    vault = get_vault()
    await asyncio.to_thread(
        vault.unlock_from_desktop,
        body.kid,
        body.kek_b64.get_secret_value(),
        previous_kid=body.previous_kid,
    )
    public = VaultStatus.model_validate(_refresh(request, await asyncio.to_thread(vault.status)))
    return JSONResponse(public.model_dump(mode="json"), headers={"Cache-Control": "no-store"})


def secret_unavailable_response(exc: SecretUnavailable):
    from fastapi.responses import JSONResponse

    if isinstance(exc, VaultConflictError):
        return JSONResponse(
            {"detail": "The vault has changed. Refresh its status.", "code": "vault_conflict"},
            status_code=409,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(
        {"detail": "Unlock or configure the credential vault.", "code": "vault_locked"},
        status_code=428,
        headers={"Cache-Control": "no-store", "X-Lucern-Vault": "required"},
    )
