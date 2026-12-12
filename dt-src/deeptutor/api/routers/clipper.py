"""Zero-Security-Compromise Browser Clipper Router (`/api/clipper`) (R91 · RT-03).

Security invariants:
1. Token minting/listing/revocation (`/api/clipper/tokens`) is strictly restricted
   to the local loopback host admin (same bar as `/api/lan-pairing`).
2. `POST /api/clipper/ingest` accepts ONLY `Authorization: Bearer dt_clip_...`
   scoped write-only tokens (never admin/session hijack, never reads vault).
3. Chrome/Edge Private Network Access (`Access-Control-Allow-Private-Network: true`)
   and extension CORS headers are emitted EXCLUSIVELY on `/api/clipper/ingest` and
   EXCLUSIVELY for verified `chrome-extension://` or `moz-extension://` origins.
   Arbitrary web origins (`https://evil.com`) are rejected with HTTP 403.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from deeptutor.api.contracts.media import WireResponse
from deeptutor.api.contracts.responses import workspace as workspace_responses
from deeptutor.api.local_origin_guard import (
    FRONTEND_HOST_HEADER,
    extract_hostname,
    is_allowed_clipper_extension_origin,
    is_loopback_hostname,
)
from deeptutor.api.routers.auth import require_admin
from deeptutor.services.clipper_idempotency import ClipConflict, save_clip
from deeptutor.services.clipper_tokens import (
    CLIPPER_TOKEN_PREFIX,
    list_clipper_tokens,
    mint_clipper_token,
    revoke_clipper_token,
    verify_clipper_token,
)
from deeptutor.services.deterministic_sync import DeterministicSyncStore

router = APIRouter()

_ARXIV_ID_RE = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|arxiv[:\s])(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")


def _require_loopback_host_admin(request: Request, _admin=Depends(require_admin)) -> None:
    peer = request.client.host if request.client else ""
    if peer != "testclient" and not is_loopback_hostname(peer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clipper token administration is restricted to the local host.",
        )
    forwarded_host = request.headers.get(FRONTEND_HOST_HEADER, "").strip()
    if forwarded_host:
        hostname = extract_hostname(forwarded_host)
        if hostname and not is_loopback_hostname(hostname):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Clipper token administration is restricted to the local host.",
            )


def _clipper_cors_headers(request: Request) -> dict[str, str]:
    origin = request.headers.get("origin", "").strip()
    headers: dict[str, str] = {"Cache-Control": "no-store", "Vary": "Origin"}
    if origin and is_allowed_clipper_extension_origin(origin):
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        if request.headers.get("access-control-request-private-network", "").lower() == "true":
            headers["Access-Control-Allow-Private-Network"] = "true"
    return headers


def _detect_academic_identifier(url: str, text: str) -> str:
    combined = f"{url}\n{text}"
    m_arxiv = _ARXIV_ID_RE.search(combined)
    if m_arxiv:
        return m_arxiv.group(1)
    m_doi = _DOI_RE.search(combined)
    if m_doi:
        return m_doi.group(1).rstrip(".,;)")
    return ""


class MintClipperTokenRequest(BaseModel):
    label: str = Field(default="Lucern Browser Clipper", max_length=80)


class ClipperIngestRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)
    title: str = Field(default="", max_length=200)
    excerpt: str = Field(default="", max_length=8000)
    tags: list[str] = Field(default_factory=list, max_length=10)
    operation_id: str = Field(default="", max_length=96, pattern=r"^(?:[A-Za-z0-9][A-Za-z0-9._:-]*)?$")


@router.post(
    "/tokens",
    dependencies=[Depends(_require_loopback_host_admin)],
    response_model=workspace_responses.CreateClipperTokenResponse,
    response_model_exclude_unset=True,
)
def create_clipper_token(
    payload: MintClipperTokenRequest,
    response: Response,
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return mint_clipper_token(payload.label)


@router.get(
    "/tokens",
    dependencies=[Depends(_require_loopback_host_admin)],
    response_model=workspace_responses.GetClipperTokensResponse,
    response_model_exclude_unset=True,
)
def get_clipper_tokens(response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {"tokens": list_clipper_tokens()}


@router.delete(
    "/tokens/{token_id}",
    dependencies=[Depends(_require_loopback_host_admin)],
    response_model=workspace_responses.DeleteClipperTokenResponse,
    response_model_exclude_unset=True,
)
def delete_clipper_token(token_id: str, response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    if not revoke_clipper_token(token_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clipper token not found or already revoked.",
        )
    return {"revoked": True, "token_id": token_id}


@router.options("/ingest", response_class=WireResponse, status_code=204)
def clipper_ingest_preflight(request: Request) -> Response:
    """Single-route Chrome/Edge MV3 Private Network Access preflight (extension origins only)."""
    origin = request.headers.get("origin", "").strip()
    if origin and not is_allowed_clipper_extension_origin(origin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clipper preflight is restricted to verified browser extension origins.",
        )
    headers = _clipper_cors_headers(request)
    headers["Access-Control-Max-Age"] = "600"
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=headers)


@router.post(
    "/ingest",
    response_model=workspace_responses.ClipperIngestResponse,
    response_model_exclude_unset=True,
)
def clipper_ingest(
    payload: ClipperIngestRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """Write-only web/paper clip ingestion authenticated strictly by `dt_clip_...` bearer token."""
    origin = request.headers.get("origin", "").strip()
    if origin and not is_allowed_clipper_extension_origin(origin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clipper ingest rejects non-extension cross-origin callers.",
        )
    for k, v in _clipper_cors_headers(request).items():
        response.headers[k] = v

    auth_header = request.headers.get("authorization", "").strip()
    token_value = ""
    if auth_header.lower().startswith("bearer "):
        candidate = auth_header[7:].strip()
        if candidate.startswith(CLIPPER_TOKEN_PREFIX):
            token_value = candidate

    token_rec = verify_clipper_token(token_value)
    if token_rec is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid scoped dt_clip_ bearer token is required.",
        )

    detected_id = _detect_academic_identifier(payload.url, payload.excerpt)
    clean_tags = list(dict.fromkeys([*payload.tags, "clipper", *(["paper"] if detected_id else [])]))[:10]

    try:
        capture_id, hwm = save_clip(
            DeterministicSyncStore(),
            {
                "kind": "web_clip",
                "title": payload.title.strip() or payload.url.strip(),
                "content": payload.excerpt.strip(),
                "source_url": payload.url.strip(),
                "tags": clean_tags,
                "device_id": f"clipper:{token_rec.token_id}",
            },
            token_id=token_rec.token_id,
            operation_id=payload.operation_id,
            payload=payload.model_dump(exclude={"operation_id"}),
        )
    except ClipConflict as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return {
        "ok": True,
        "capture_id": capture_id,
        "detected_academic_id": detected_id,
        "lamport_hwm": hwm,
        "scope": token_rec.scope,
    }
