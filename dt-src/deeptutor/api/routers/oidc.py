"""Optional self-hosted OIDC login and callback endpoints (lazy-loaded)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Cookie, HTTPException, Query, status
from fastapi.responses import RedirectResponse

router = APIRouter()


def _get_oidc_transport() -> Any:
    """Extension/test hook for injecting an httpx transport."""
    return None


def _is_auth_and_oidc_active() -> bool:
    from deeptutor.api.routers import auth as auth_router
    from deeptutor.services import auth as auth_service
    from deeptutor.services.oidc import is_oidc_enabled

    auth_on = bool(getattr(auth_router, "AUTH_ENABLED", False)) or bool(
        getattr(auth_service, "AUTH_ENABLED", False)
    )
    return auth_on and is_oidc_enabled()


@router.get(
    "/login",
    operation_id="oidc_login",
    openapi_extra={"x-contract-surface": "internal"},
)
async def oidc_login(
    next: str = Query(default="/", max_length=1024),
) -> RedirectResponse:
    """Initiate OIDC Authorization Code + PKCE S256 redirect."""
    if not _is_auth_and_oidc_active():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="OIDC is not enabled",
        )

    from deeptutor.api.routers import auth as auth_router
    from deeptutor.services.oidc import OIDC_STATE_COOKIE, OidcError, begin_oidc_login

    try:
        authorization_url, state_cookie = await begin_oidc_login(
            next_path=next,
            transport=_get_oidc_transport(),
        )
    except OidcError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    response = RedirectResponse(url=authorization_url, status_code=status.HTTP_302_FOUND)
    response.set_cookie(
        key=OIDC_STATE_COOKIE,
        value=state_cookie,
        httponly=True,
        samesite="lax",
        secure=bool(getattr(auth_router, "_SECURE", False)),
        max_age=600,
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get(
    "/callback",
    operation_id="oidc_callback",
    openapi_extra={"x-contract-surface": "internal"},
)
async def oidc_callback(
    code: str | None = Query(default=None, max_length=4096),
    state: str | None = Query(default=None, max_length=1024),
    error: str | None = Query(default=None, max_length=256),
    dt_oidc_state: str | None = Cookie(default=None, alias="dt_oidc_state"),
) -> RedirectResponse:
    """Verify OIDC state/PKCE/ID token, provision user, and mint ``dt_token`` cookie."""
    if not _is_auth_and_oidc_active():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="OIDC is not enabled",
        )

    if error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OIDC provider returned error: {error}",
        )
    if not code or not state or not dt_oidc_state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing OIDC authorization code or state",
        )

    from deeptutor.api.routers import auth as auth_router
    from deeptutor.services.oidc import OIDC_STATE_COOKIE, OidcError, complete_oidc_callback

    try:
        username, record, next_path = await complete_oidc_callback(
            code=code,
            state=state,
            state_cookie=dt_oidc_state,
            transport=_get_oidc_transport(),
        )
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except (OidcError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if bool(record.get("disabled", False)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account disabled",
        )

    token = auth_router.create_token(
        username,
        str(record.get("role") or "user"),
        str(record.get("id") or ""),
    )
    response = RedirectResponse(url=next_path, status_code=status.HTTP_302_FOUND)
    response.set_cookie(
        value=token,
        max_age=auth_router._COOKIE_MAX_AGE,
        **auth_router._cookie_attrs(),
    )
    response.delete_cookie(
        key=OIDC_STATE_COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=bool(getattr(auth_router, "_SECURE", False)),
    )
    response.headers["Cache-Control"] = "no-store"
    return response
