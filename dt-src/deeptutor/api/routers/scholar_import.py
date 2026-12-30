"""Standalone FastAPI router for SSRF-hardened academic paper URL resolution & import.

Exports ``router`` exposing:
- ``POST /api/scholar/resolve``: validates/normalizes arXiv, OpenReview, DOI, and PubMed
  links with strict SSRF checks and returns structured metadata + stage telemetry.
- ``POST /api/scholar/import``: runs a clear multi-stage import pipeline (with optional
  Server-Sent Events streaming via ``stream: true``) so UI actions always report live
  progress and actionable errors instead of silent/hanging uploads.

Note: Kept standalone without editing ``deeptutor/api/main.py`` during parallel Boost #7B.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import json
import time
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.api.routers._streaming import StreamingResponse
from deeptutor.services.web_source.scholar_url_importer import (
    ScholarImportError,
    ScholarSSRFBlockedError,
    ScholarUnsupportedUrlError,
    ScholarUrlImporter,
    normalize_scholar_input,
)

router = APIRouter(prefix="/api/scholar", tags=["scholar"])

_default_importer = ScholarUrlImporter(resolve_dns=True)


def get_scholar_importer() -> ScholarUrlImporter:
    """FastAPI dependency returning the active ``ScholarUrlImporter`` (overrideable in tests)."""
    return _default_importer


class ScholarResolveRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    url: str = Field(
        ..., min_length=1, max_length=2048, description="arXiv, OpenReview, DOI, or PubMed URL/ID"
    )
    fetch_metadata: bool = Field(
        default=True, description="Whether to fetch upstream bibliographic metadata"
    )


class ScholarImportRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    url: str = Field(
        ..., min_length=1, max_length=2048, description="arXiv, OpenReview, DOI, or PubMed URL/ID"
    )
    subject_id: str | None = Field(
        default=None, max_length=64, description="Target single-subject workspace scope"
    )
    workspace_id: str | None = Field(default=None, max_length=128)
    fetch_metadata: bool = Field(default=True)
    stream: bool = Field(default=False, description="When true, stream SSE stage progress events")


def _stage_event(
    stage: str, status_label: str, progress_pct: int, message: str, **extra: Any
) -> dict[str, Any]:
    return {
        "stage": stage,
        "status": status_label,
        "progress_pct": progress_pct,
        "message": message,
        "timestamp": round(time.time(), 3),
        **extra,
    }


def _sse_line(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/resolve")
async def resolve_scholar_url(
    body: ScholarResolveRequest,
    importer: ScholarUrlImporter = Depends(get_scholar_importer),
) -> dict[str, Any]:
    """Validate SSRF safety, recognize provider, and extract structured paper metadata."""
    stages: list[dict[str, Any]] = [
        _stage_event(
            "validating_url",
            "completed",
            20,
            "Input received; checking scholarly URL format and SSRF safety.",
        )
    ]
    try:
        ref, metadata = await importer.resolve(body.url, fetch_metadata=body.fetch_metadata)
    except ScholarSSRFBlockedError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": exc.code,
                "stage": "ssrf_blocked",
                "message": str(exc),
            },
        ) from exc
    except ScholarUnsupportedUrlError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error_code": exc.code,
                "stage": "validation_failed",
                "message": str(exc),
            },
        ) from exc
    except ScholarImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "error_code": exc.code,
                "stage": "metadata_failed",
                "message": str(exc),
            },
        ) from exc

    stages.append(
        _stage_event(
            "ssrf_checked",
            "completed",
            50,
            f"Verified public scholarly endpoint ({ref.provider}).",
            provider=ref.provider,
        )
    )
    stages.append(
        _stage_event(
            "resolved",
            "completed",
            100,
            f"Extracted structured metadata for {metadata.title}.",
        )
    )
    return {
        "ok": True,
        "stage": "resolved",
        "progress_pct": 100,
        "normalized": ref.to_dict(),
        "metadata": metadata.to_dict(),
        "stages": stages,
    }


@router.post("/import")
async def import_scholar_paper(
    body: ScholarImportRequest,
    importer: ScholarUrlImporter = Depends(get_scholar_importer),
):
    """Import an academic paper by URL with deterministic staged status or SSE streaming."""
    import_id = f"sch_{uuid.uuid4().hex[:12]}"

    # Pre-validate before opening an SSE stream (offloading DNS lookup off the event loop
    # when resolve_dns=True) so SSRF or invalid URL errors return immediate HTTP 400/422.
    try:
        if importer.resolve_dns:
            pre_ref = await asyncio.to_thread(
                normalize_scholar_input,
                body.url,
                resolve_dns=True,
                fail_closed_dns=True,
            )
        else:
            pre_ref = normalize_scholar_input(
                body.url,
                resolve_dns=False,
                fail_closed_dns=False,
            )
    except ScholarSSRFBlockedError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": exc.code,
                "stage": "ssrf_blocked",
                "message": str(exc),
            },
        ) from exc
    except ScholarUnsupportedUrlError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error_code": exc.code,
                "stage": "validation_failed",
                "message": str(exc),
            },
        ) from exc

    if body.stream:

        async def _event_stream() -> AsyncIterator[str]:
            yield _sse_line(
                "stage",
                _stage_event(
                    "validating_url",
                    "completed",
                    15,
                    "Academic reference format validated.",
                    import_id=import_id,
                    provider=pre_ref.provider,
                ),
            )
            yield _sse_line(
                "stage",
                _stage_event(
                    "ssrf_checked",
                    "completed",
                    35,
                    f"SSRF security check passed for {pre_ref.provider}.",
                    import_id=import_id,
                    canonical_url=pre_ref.canonical_url,
                ),
            )
            yield _sse_line(
                "stage",
                _stage_event(
                    "resolving_metadata",
                    "running",
                    60,
                    "Fetching bibliographic metadata and PDF source link…",
                    import_id=import_id,
                ),
            )
            try:
                ref, metadata = await importer.resolve(body.url, fetch_metadata=body.fetch_metadata)
            except ScholarImportError as exc:
                yield _sse_line(
                    "error",
                    _stage_event(
                        "failed",
                        "failed",
                        100,
                        str(exc),
                        import_id=import_id,
                        error_code=exc.code,
                    ),
                )
                return
            except Exception as exc:
                yield _sse_line(
                    "error",
                    _stage_event(
                        "failed",
                        "failed",
                        100,
                        f"Unexpected import error: {exc}",
                        import_id=import_id,
                        error_code="internal_import_error",
                    ),
                )
                return

            yield _sse_line(
                "stage",
                _stage_event(
                    "preparing_document",
                    "completed",
                    90,
                    f"Prepared paper entry: {metadata.title}",
                    import_id=import_id,
                    subject_id=body.subject_id,
                ),
            )
            yield _sse_line(
                "complete",
                {
                    "ok": True,
                    "import_id": import_id,
                    "stage": "completed",
                    "progress_pct": 100,
                    "subject_id": body.subject_id,
                    "workspace_id": body.workspace_id,
                    "normalized": ref.to_dict(),
                    "metadata": metadata.to_dict(),
                },
            )

        return StreamingResponse(
            _event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    stages = [
        _stage_event("validating_url", "completed", 15, "Academic reference format validated."),
        _stage_event(
            "ssrf_checked",
            "completed",
            35,
            f"SSRF security check passed for {pre_ref.provider}.",
            provider=pre_ref.provider,
        ),
    ]
    try:
        ref, metadata = await importer.resolve(body.url, fetch_metadata=body.fetch_metadata)
    except ScholarSSRFBlockedError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": exc.code, "stage": "ssrf_blocked", "message": str(exc)},
        ) from exc
    except ScholarUnsupportedUrlError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error_code": exc.code, "stage": "validation_failed", "message": str(exc)},
        ) from exc
    except ScholarImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error_code": exc.code, "stage": "metadata_failed", "message": str(exc)},
        ) from exc

    stages.append(
        _stage_event(
            "resolving_metadata", "completed", 70, f"Resolved metadata for {metadata.title}."
        )
    )
    stages.append(
        _stage_event(
            "preparing_document",
            "completed",
            90,
            "Normalized paper record ready for workspace ingestion.",
            subject_id=body.subject_id,
            workspace_id=body.workspace_id,
        )
    )
    stages.append(_stage_event("completed", "completed", 100, "Scholar paper import ready."))

    return {
        "ok": True,
        "import_id": import_id,
        "status": "ready",
        "current_stage": "completed",
        "progress_pct": 100,
        "subject_id": body.subject_id,
        "workspace_id": body.workspace_id,
        "normalized": ref.to_dict(),
        "metadata": metadata.to_dict(),
        "stages": stages,
    }


__all__ = [
    "ScholarImportRequest",
    "ScholarResolveRequest",
    "get_scholar_importer",
    "router",
]
