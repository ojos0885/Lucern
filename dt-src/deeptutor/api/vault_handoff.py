"""Desktop vault handoff must work before a protected auth signing key can be read.

Keep this module independent of the settings router and its admin dependencies.
The loopback endpoint verifies the desktop instance before calling this module.
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator

from deeptutor.utils.secrets_vault import SecretUnavailable, VaultConflictError, get_vault

Kid = Annotated[str, Field(pattern=r"^[a-f0-9]{8}$")]
Slot = Literal["electron_safestorage", "windows_dpapi", "passphrase"]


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


def _refresh(request, status):
    from deeptutor.services.config.vault_refresh import enqueue_vault_refresh

    enqueue_vault_refresh(request, status)
    return status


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
