"""Local administration of the credential vault. No API response contains a key or passphrase."""

from __future__ import annotations

import asyncio
from collections import deque
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.routing import APIRoute
from pydantic import Field, SecretStr

from deeptutor.api.routers.auth import require_admin
from deeptutor.api.vault_handoff import Kid, PrivateRequest, VaultStatus, _bounded_request, _refresh
from deeptutor.utils.secrets_vault import get_vault

from . import common

Passphrase = Annotated[SecretStr, Field(min_length=8, max_length=4096)]
MAX_BODY = 32 * 1024
RATE_WINDOW = 60
RATE_CAP = 8


class VaultPassphrase(PrivateRequest):
    passphrase: Passphrase


class VaultReset(PrivateRequest):
    confirmed: bool
    expected_kid: Kid | None
    passphrase: Passphrase | None = None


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
