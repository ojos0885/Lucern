"""Standalone FastAPI router for Universal Custom Lecture Whiteboard (`/api/whiteboard/custom-lecture*`).

v1.3.5 Boost #6B:
- `POST /api/whiteboard/custom-lecture`: Synchronous JSON compilation returning
  `CustomLectureResponse` (100% `WhiteboardLessonDeck`-compatible + `custom_meta`).
- `POST /api/whiteboard/custom-lecture/stream`: SSE streaming endpoint emitting
  `verified_facts` -> [`degraded`] -> `frame_ready` (frame 1 fast-first, then 2..N)
  -> `done`. Never terminates with HTTP 500 on missing API key / HTTP 429 / timeout.

Mount note: `router` carries `prefix="/api/whiteboard"`, so attach directly via
`app.include_router(custom_lecture.router)` without repeating the prefix.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.learning.custom_lecture_compiler import (
    CustomLectureCompiler,
    CustomLectureRequest,
    CustomLectureResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/whiteboard", tags=["whiteboard"])


def get_custom_lecture_compiler() -> CustomLectureCompiler:
    """FastAPI dependency returning a `CustomLectureCompiler` instance."""
    return CustomLectureCompiler()


def _format_sse_event(event_name: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event_name}\ndata: {payload}\n\n"


@router.post(
    "/custom-lecture",
    response_model=CustomLectureResponse,
    operation_id="compile_custom_whiteboard_lecture",
    summary="Compile a SymPy-grounded 3-6 frame whiteboard lecture from any problem, mistake, PDF excerpt, or free question",
    openapi_extra={"x-contract-surface": "browser"},
)
async def compile_custom_lecture_endpoint(
    payload: CustomLectureRequest,
    compiler: CustomLectureCompiler = Depends(get_custom_lecture_compiler),
) -> CustomLectureResponse:
    """Synchronously compile and return a complete `CustomLectureResponse`."""
    return await compiler.compile(payload)


@router.post(
    "/custom-lecture/stream",
    response_class=WireResponse,
    responses=media_response("text/event-stream"),
    operation_id="stream_custom_whiteboard_lecture",
    summary="Stream SymPy verified facts and interactive whiteboard frames over SSE",
    openapi_extra={"x-contract-surface": "browser"},
)
async def stream_custom_lecture_endpoint(
    payload: CustomLectureRequest,
    request: Request,
    compiler: CustomLectureCompiler = Depends(get_custom_lecture_compiler),
) -> StreamingResponse:
    """Stream `verified_facts`, `frame_ready`, optional `degraded`, and `done` SSE events."""

    async def event_stream() -> AsyncGenerator[str, None]:
        gen = compiler.stream(payload)
        try:
            async for item in gen:
                if await request.is_disconnected():
                    break
                event_name = str(item.get("event") or "message")
                raw_data = item.get("data")
                data = dict(raw_data) if isinstance(raw_data, dict) else {}
                yield _format_sse_event(event_name, data)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Custom lecture SSE stream degraded unexpectedly: %s", exc)
            yield _format_sse_event(
                "degraded",
                {
                    "reason": "stream_error",
                    "preserved_verified_facts": False,
                    "message": (
                        "Stream encountered a transient error; please retry."
                        if payload.language == "en"
                        else "讲题流遇到临时波动，已安全结束，可随时重试。"
                    ),
                },
            )
        finally:
            await gen.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


__all__ = [
    "get_custom_lecture_compiler",
    "router",
]
