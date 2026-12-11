"""OpenRouter PKCE OAuth flow (one-click zero-API-key free-tier onboarding)."""

from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import hmac
import html
import ipaddress
import secrets
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.api.local_origin_guard import FRONTEND_HOST_HEADER
from deeptutor.api.routers.auth import require_admin
from deeptutor.multi_user.context import (
    get_current_user_or_none,
    reset_current_user,
    set_current_user,
)
from deeptutor.multi_user.models import CurrentUser
from deeptutor.multi_user.paths import admin_scope
from deeptutor.runtime.network import extract_hostname, is_loopback_hostname
from deeptutor.utils.pinned_http import pinned_async_client
from deeptutor.utils.secrets_vault import LIVE_SECRETS

from . import common

router = APIRouter()
public_router = APIRouter()

OPENROUTER_AUTH_URL = "https://openrouter.ai/auth"
OPENROUTER_KEY_EXCHANGE_URL = "https://openrouter.ai/api/v1/auth/keys"
DEFAULT_OPENROUTER_FREE_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
OPENROUTER_PKCE_PROFILE_ID = "openrouter-pkce"

_PKCE_TTL_S = 300.0
_STATUS_TTL_S = 600.0
_MAX_PENDING_STATES = 16
_MAX_OUTCOME_STATES = 32
_LOOPBACK_PEERS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


@dataclass(frozen=True)
class _PkcePending:
    state: str
    code_verifier: str
    admin_user_id: str
    created_at: float
    expires_at: float


@dataclass(frozen=True)
class _PkceOutcome:
    status: str
    admin_user_id: str
    updated_at: float
    provider_id: str | None = None
    model_id: str | None = None
    error_code: str | None = None


class _PkceStateStore:
    """In-memory, bounded, burn-on-first-use PKCE state store (never persisted)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: OrderedDict[str, _PkcePending] = OrderedDict()
        self._outcomes: OrderedDict[str, _PkceOutcome] = OrderedDict()

    def _purge_locked(self, now: float) -> None:
        expired_pending = [key for key, item in self._pending.items() if now > item.expires_at]
        for key in expired_pending:
            item = self._pending.pop(key)
            self._record_outcome_locked(
                key,
                _PkceOutcome(
                    status="expired",
                    admin_user_id=item.admin_user_id,
                    updated_at=now,
                    error_code="state_expired",
                ),
            )
        expired_outcomes = [
            key
            for key, item in self._outcomes.items()
            if (now - item.updated_at) > _STATUS_TTL_S
        ]
        for key in expired_outcomes:
            self._outcomes.pop(key, None)

    def _record_outcome_locked(self, state: str, outcome: _PkceOutcome) -> None:
        self._outcomes[state] = outcome
        self._outcomes.move_to_end(state)
        while len(self._outcomes) > _MAX_OUTCOME_STATES:
            self._outcomes.popitem(last=False)

    def create(self, *, admin_user_id: str) -> _PkcePending:
        now = time.monotonic()
        state = secrets.token_urlsafe(24)
        code_verifier = secrets.token_urlsafe(48)
        entry = _PkcePending(
            state=state,
            code_verifier=code_verifier,
            admin_user_id=admin_user_id,
            created_at=now,
            expires_at=now + _PKCE_TTL_S,
        )
        with self._lock:
            self._purge_locked(now)
            while len(self._pending) >= _MAX_PENDING_STATES:
                evicted_key, evicted = self._pending.popitem(last=False)
                self._record_outcome_locked(
                    evicted_key,
                    _PkceOutcome(
                        status="expired",
                        admin_user_id=evicted.admin_user_id,
                        updated_at=now,
                        error_code="state_evicted",
                    ),
                )
            self._pending[state] = entry
            self._pending.move_to_end(state)
        return entry

    def pop_verified(
        self,
        provided_state: str,
        *,
        expected_admin_user_id: str | None = None,
    ) -> tuple[_PkcePending | None, str | None]:
        """Verify state via constant-time compare and burn immediately before network exchange."""
        candidate = str(provided_state or "").strip()
        if not candidate:
            return None, "missing_state"
        now = time.monotonic()
        with self._lock:
            self._purge_locked(now)
            matched_key: str | None = None
            for key in list(self._pending.keys()):
                if hmac.compare_digest(key, candidate):
                    matched_key = key
                    break
            if matched_key is None:
                for key, outcome in self._outcomes.items():
                    if hmac.compare_digest(key, candidate) and outcome.status == "expired":
                        return None, "state_expired"
                return None, "invalid_or_used_state"
            entry = self._pending[matched_key]
            if expected_admin_user_id is not None and not hmac.compare_digest(
                entry.admin_user_id, expected_admin_user_id
            ):
                return None, "admin_mismatch"
            self._pending.pop(matched_key)
            if now > entry.expires_at:
                self._record_outcome_locked(
                    matched_key,
                    _PkceOutcome(
                        status="expired",
                        admin_user_id=entry.admin_user_id,
                        updated_at=now,
                        error_code="state_expired",
                    ),
                )
                return None, "state_expired"
            return entry, None

    def mark_completed(self, state: str, *, admin_user_id: str, model_id: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._record_outcome_locked(
                state,
                _PkceOutcome(
                    status="completed",
                    admin_user_id=admin_user_id,
                    updated_at=now,
                    provider_id="openrouter",
                    model_id=model_id,
                    error_code=None,
                ),
            )

    def mark_error(self, state: str, *, admin_user_id: str, error_code: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._record_outcome_locked(
                state,
                _PkceOutcome(
                    status="error",
                    admin_user_id=admin_user_id,
                    updated_at=now,
                    error_code=error_code,
                ),
            )

    def get_status(self, provided_state: str, *, admin_user_id: str) -> dict[str, Any]:
        candidate = str(provided_state or "").strip()
        now = time.monotonic()
        with self._lock:
            self._purge_locked(now)
            for key, entry in self._pending.items():
                if hmac.compare_digest(key, candidate):
                    if not hmac.compare_digest(entry.admin_user_id, admin_user_id):
                        return {
                            "status": "expired",
                            "error_code": "state_expired_or_unknown",
                        }
                    return {"status": "pending"}
            for key, outcome in self._outcomes.items():
                if hmac.compare_digest(key, candidate):
                    if not hmac.compare_digest(outcome.admin_user_id, admin_user_id):
                        break
                    payload: dict[str, Any] = {"status": outcome.status}
                    if outcome.provider_id is not None:
                        payload["provider_id"] = outcome.provider_id
                    if outcome.model_id is not None:
                        payload["model_id"] = outcome.model_id
                    if outcome.error_code is not None:
                        payload["error_code"] = outcome.error_code
                    return payload
        return {
            "status": "expired",
            "error_code": "state_expired_or_unknown",
        }

    def clear(self) -> None:
        with self._lock:
            self._pending.clear()
            self._outcomes.clear()


_PKCE_STORE = _PkceStateStore()


def _current_admin_id() -> str:
    user = common.get_current_user()
    return str(getattr(user, "id", None) or getattr(user, "user_id", None) or "local-admin")


def _is_loopback_peer(host: str | None) -> bool:
    raw = str(host or "").strip().lower()
    if raw.startswith("::ffff:"):
        raw = raw[7:]
    if raw in _LOOPBACK_PEERS:
        return True
    if is_loopback_hostname(raw):
        return True
    try:
        return ipaddress.ip_address(raw).is_loopback
    except ValueError:
        return False


def _require_loopback_request(request: Request) -> None:
    peer = request.client.host if request.client else ""
    forwarded_host = request.headers.get(FRONTEND_HOST_HEADER, "")
    if not _is_loopback_peer(peer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="OpenRouter OAuth callback is restricted to loopback requests.",
        )
    if forwarded_host and not is_loopback_hostname(extract_hostname(forwarded_host)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="OpenRouter OAuth callback is restricted to loopback hosts.",
        )


def _code_challenge_s256(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _resolve_callback_base_url(request: Request, requested: str | None) -> str:
    cleaned = str(requested or "").strip().rstrip("/")
    if cleaned:
        parsed = urlparse(cleaned)
        host = (parsed.hostname or "").strip().lower()
        try:
            port = parsed.port
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid callback_base_url port.",
            ) from exc
        if (
            parsed.scheme.lower() != "http"
            or host not in {"127.0.0.1", "localhost"}
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or (parsed.path not in {"", "/"})
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="callback_base_url must be http://127.0.0.1:<port> or http://localhost:<port>.",
            )
        if port is not None:
            return f"http://{host}:{port}"
        return f"http://{host}"

    req_host = (request.url.hostname or "").strip().lower()
    if req_host in {"127.0.0.1", "localhost"}:
        port = request.url.port
        return f"http://{req_host}:{port}" if port else f"http://{req_host}"
    try:
        backend_port = int(
            common.get_runtime_settings_service().load_system(include_process_overrides=True)[
                "backend_port"
            ]
        )
    except Exception:
        backend_port = 8001
    return f"http://127.0.0.1:{backend_port}"


async def _exchange_openrouter_code(code: str, code_verifier: str) -> str:
    async with pinned_async_client(timeout=15.0, follow_redirects=False) as client:
        resp = await client.post(
            OPENROUTER_KEY_EXCHANGE_URL,
            json={
                "code": code,
                "code_verifier": code_verifier,
                "code_challenge_method": "S256",
            },
        )
    if resp.status_code != 200:
        raise ValueError(f"openrouter_exchange_http_{resp.status_code}")
    payload = resp.json()
    raw_key = payload.get("key") if isinstance(payload, dict) else None
    api_key = raw_key.strip() if isinstance(raw_key, str) else ""
    if not api_key:
        raise ValueError("openrouter_missing_key")
    return api_key


def _persist_openrouter_pkce_profile(api_key: str) -> None:
    from deeptutor.api.routers.settings_domains.catalog import _runtime_catalog_write
    from deeptutor.services.settings.provider_edit import merge_provider_edit

    LIVE_SECRETS.register(api_key)
    service = common.get_model_catalog_service()
    current = service.load()
    llm_profiles = (current.get("services") or {}).get("llm", {}).get("profiles") or []
    old = next((p for p in llm_profiles if p.get("id") == OPENROUTER_PKCE_PROFILE_ID), {})
    models = [m for m in old.get("models", []) if m.get("id") != "openrouter-free"]
    models.append(
        {
            "id": "openrouter-free",
            "model": DEFAULT_OPENROUTER_FREE_MODEL,
            "name": DEFAULT_OPENROUTER_FREE_MODEL,
        }
    )
    profile = {
        **old,
        "id": OPENROUTER_PKCE_PROFILE_ID,
        "name": "OpenRouter (Free PKCE)",
        "binding": "openrouter",
        "provider": "openrouter",
        "base_url": "https://openrouter.ai/api/v1",
        "api_key": api_key,
        "models": models,
    }
    proposed = merge_provider_edit(
        current,
        "llm",
        profile,
        active_model_id="openrouter-free",
        activate=True,
    )
    with _runtime_catalog_write():
        service.apply(proposed)


def _warm_paper_callback_html(*, ok: bool, title: str, body: str) -> str:
    safe_title = html.escape(title)
    safe_body = html.escape(body)
    badge_bg = "#E8F3EB" if ok else "#FCEAE8"
    badge_fg = "#1E5E36" if ok else "#9A2B20"
    badge_text = "Connected" if ok else "Action Needed"
    auto_close_js = (
        "<script>setTimeout(function(){try{window.close();}catch(e){}},600);</script>"
        if ok
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>
  body {{
    margin: 0;
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #FAF7F2;
    color: #1E1B18;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }}
  .card {{
    max-width: 420px;
    padding: 28px 32px;
    background: #FFFDF9;
    border: 1px solid #E5DED2;
    border-radius: 16px;
    box-shadow: 0 6px 24px rgba(30, 27, 24, 0.06);
  }}
  .badge {{
    display: inline-block;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 13px;
    font-weight: 600;
    background: {badge_bg};
    color: {badge_fg};
    margin-bottom: 12px;
  }}
  h1 {{ font-size: 20px; margin: 0 0 10px 0; }}
  p {{ font-size: 14px; line-height: 1.6; color: #575049; margin: 0; }}
</style>
</head>
<body>
  <main class="card">
    <span class="badge">{badge_text}</span>
    <h1>{safe_title}</h1>
    <p>{safe_body}</p>
  </main>
  {auto_close_js}
</body>
</html>"""


class OpenRouterOAuthStartRequest(BaseModel):
    callback_base_url: str | None = Field(default=None, max_length=256)


class OpenRouterOAuthCompleteRequest(BaseModel):
    state: str = Field(default="", max_length=256)
    code: str | None = Field(default=None, max_length=512)
    callback_url: str | None = Field(default=None, max_length=2048)


@router.post(
    "/oauth/openrouter/start",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.OpenRouterOAuthStartResponse,
    response_model_exclude_unset=True,
)
async def start_openrouter_oauth(
    request: Request,
    response: Response,
    payload: OpenRouterOAuthStartRequest | None = None,
) -> dict[str, Any]:
    """Create a one-time PKCE challenge and return the OpenRouter authorize URL."""
    common._require_settings_admin()
    _require_loopback_request(request)
    response.headers["Cache-Control"] = "no-store"

    callback_base = _resolve_callback_base_url(
        request, payload.callback_base_url if payload else None
    )
    entry = _PKCE_STORE.create(admin_user_id=_current_admin_id())
    callback_url = (
        f"{callback_base}/api/settings/oauth/openrouter/callback?"
        f"{urlencode({'state': entry.state})}"
    )
    challenge = _code_challenge_s256(entry.code_verifier)
    authorize_url = (
        f"{OPENROUTER_AUTH_URL}?"
        f"{urlencode({'callback_url': callback_url, 'code_challenge': challenge, 'code_challenge_method': 'S256'})}"
    )
    return {
        "authorize_url": authorize_url,
        "state": entry.state,
        "callback_url": callback_url,
        "expires_in_seconds": int(_PKCE_TTL_S),
    }


@public_router.get("/oauth/openrouter/callback", response_class=HTMLResponse)
async def openrouter_oauth_callback(
    request: Request,
    code: str = Query(default="", max_length=512),
    state: str = Query(default="", max_length=256),
    error: str = Query(default="", max_length=128),
) -> HTMLResponse:
    """Handle the OpenRouter system-browser PKCE redirect on loopback without session cookies."""
    try:
        _require_loopback_request(request)
    except HTTPException:
        return HTMLResponse(
            content=_warm_paper_callback_html(
                ok=False,
                title="Local Access Required",
                body="OpenRouter login callbacks are only accepted from this device.",
            ),
            status_code=status.HTTP_403_FORBIDDEN,
            headers={"Cache-Control": "no-store"},
        )

    if error:
        if state:
            entry, _ = _PKCE_STORE.pop_verified(state)
            if entry is not None:
                _PKCE_STORE.mark_error(
                    entry.state, admin_user_id=entry.admin_user_id, error_code="oauth_denied"
                )
        return HTMLResponse(
            content=_warm_paper_callback_html(
                ok=False,
                title="Authorization Cancelled",
                body="OpenRouter authorization was cancelled. You can close this tab and try again in Lucern.",
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
            headers={"Cache-Control": "no-store"},
        )

    clean_code = str(code or "").strip()
    if not clean_code or not str(state or "").strip():
        return HTMLResponse(
            content=_warm_paper_callback_html(
                ok=False,
                title="Missing Authorization Code",
                body="The callback did not include a valid authorization code and state. Return to Lucern and retry.",
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
            headers={"Cache-Control": "no-store"},
        )

    entry, err = _PKCE_STORE.pop_verified(state)
    if entry is None:
        return HTMLResponse(
            content=_warm_paper_callback_html(
                ok=False,
                title="Session Expired",
                body="This login session has expired or was already used. Return to Lucern to start a fresh connection.",
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
            headers={"Cache-Control": "no-store"},
        )

    try:
        api_key = await _exchange_openrouter_code(clean_code, entry.code_verifier)
        LIVE_SECRETS.register(api_key)

        def _save_under_admin() -> None:
            token = None
            if get_current_user_or_none() is None:
                token = set_current_user(
                    CurrentUser(
                        id=entry.admin_user_id,
                        username=entry.admin_user_id,
                        role="admin",
                        scope=admin_scope(),
                    )
                )
            try:
                _persist_openrouter_pkce_profile(api_key)
            finally:
                if token is not None:
                    reset_current_user(token)

        await asyncio.to_thread(_save_under_admin)
        _PKCE_STORE.mark_completed(
            entry.state,
            admin_user_id=entry.admin_user_id,
            model_id=DEFAULT_OPENROUTER_FREE_MODEL,
        )
    except Exception:
        _PKCE_STORE.mark_error(
            entry.state,
            admin_user_id=entry.admin_user_id,
            error_code="token_exchange_failed",
        )
        return HTMLResponse(
            content=_warm_paper_callback_html(
                ok=False,
                title="Connection Failed",
                body="Could not complete OpenRouter key exchange. Return to Lucern and paste the callback URL or retry.",
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
            headers={"Cache-Control": "no-store"},
        )

    return HTMLResponse(
        content=_warm_paper_callback_html(
            ok=True,
            title="OpenRouter Connected",
            body="Your OpenRouter free-tier model is ready in Lucern. You may close this tab.",
        ),
        status_code=status.HTTP_200_OK,
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/oauth/openrouter/complete",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.OpenRouterOAuthCompleteResponse,
    response_model_exclude_unset=True,
)
async def complete_openrouter_oauth(
    payload: OpenRouterOAuthCompleteRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """Manual fallback: complete OpenRouter PKCE exchange from pasted code or callback URL."""
    common._require_settings_admin()
    _require_loopback_request(request)
    response.headers["Cache-Control"] = "no-store"

    state = str(payload.state or "").strip()
    code = str(payload.code or "").strip()
    if payload.callback_url:
        parsed = urlparse(str(payload.callback_url).strip())
        query = parse_qs(parsed.query)
        if not code:
            code = str((query.get("code") or [""])[0]).strip()
        if not state:
            state = str((query.get("state") or [""])[0]).strip()

    if not state or not code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both state and authorization code are required.",
        )

    admin_id = _current_admin_id()
    entry, err = _PKCE_STORE.pop_verified(state, expected_admin_user_id=admin_id)
    if entry is None:
        code_status = (
            status.HTTP_403_FORBIDDEN if err == "admin_mismatch" else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code_status, detail=err or "invalid_state")

    try:
        api_key = await _exchange_openrouter_code(code, entry.code_verifier)
        LIVE_SECRETS.register(api_key)
        await asyncio.to_thread(_persist_openrouter_pkce_profile, api_key)
        _PKCE_STORE.mark_completed(
            entry.state,
            admin_user_id=entry.admin_user_id,
            model_id=DEFAULT_OPENROUTER_FREE_MODEL,
        )
    except Exception as exc:
        _PKCE_STORE.mark_error(
            entry.state,
            admin_user_id=entry.admin_user_id,
            error_code="token_exchange_failed",
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="OpenRouter key exchange failed.",
        ) from exc

    return {
        "ok": True,
        "provider_id": "openrouter",
        "model_id": DEFAULT_OPENROUTER_FREE_MODEL,
    }


@router.get(
    "/oauth/openrouter/status",
    dependencies=[Depends(require_admin)],
    response_model=settings_responses.OpenRouterOAuthStatusResponse,
    response_model_exclude_none=True,
)
async def get_openrouter_oauth_status(
    response: Response,
    state: str = Query(..., min_length=1, max_length=256),
) -> dict[str, Any]:
    """Poll OpenRouter PKCE completion status without exposing any credentials."""
    common._require_settings_admin()
    response.headers["Cache-Control"] = "no-store"
    return _PKCE_STORE.get_status(state, admin_user_id=_current_admin_id())
