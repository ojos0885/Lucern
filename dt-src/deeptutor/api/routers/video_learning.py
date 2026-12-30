"""Authenticated video providers and administrator provider settings."""

from __future__ import annotations

import asyncio
from contextlib import suppress
import re
from typing import Any
from urllib.parse import urljoin, urlparse

from anyio import CancelScope
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
import httpx
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import reading as reading_responses
from deeptutor.api.contracts.responses import settings as settings_responses
from deeptutor.api.routers._stream_cleanup import cancel_and_drain, wait_for_cleanup
from deeptutor.api.routers._streaming import StreamingResponse, listen_for_peer_loss
from deeptutor.multi_user.learning_access import assert_learning_material
from deeptutor.multi_user.paths import current_owner_id
from deeptutor.services.notebook.service import NotebookCorruptedError
from deeptutor.video_learning import (
    TimedMediaError,
    TimedMediaNotFound,
    create_mark,
    delete_mark,
    get_mark,
    get_timed_media_store,
    invidious_account,
    load_video_learning_settings,
    marks_list,
    material_with_playback,
    refresh_invidious_transcript,
    resolve_material,
    save_video_learning_settings,
    suggest_marks,
    test_invidious_connection,
    update_mark,
)
from deeptutor.video_learning import notes as video_notes

router = APIRouter()
settings_router = APIRouter()
STREAM_TIMEOUT_SECONDS = 30.0
MAX_STREAM_REDIRECTS = 3
RANGE_HEADER_RE = re.compile(r"^bytes=(?:[0-9]+-[0-9]*|-[0-9]+)$")


class ResolveRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    language: str = Field(default="", max_length=32)
    provider_override: str | None = Field(default=None, max_length=32)


class ProgressRequest(BaseModel):
    time_seconds: float = Field(ge=0, le=24 * 60 * 60)
    duration_seconds: float = Field(default=0, ge=0, le=24 * 60 * 60)


class CreateVideoNoteRequest(BaseModel):
    body: str = Field(min_length=1, max_length=20_000)
    time_seconds: float = Field(ge=0, le=24 * 60 * 60)


class UpdateVideoNoteRequest(BaseModel):
    body: str = Field(min_length=1, max_length=20_000)


class MarkCreateRequest(BaseModel):
    kind: str = Field(min_length=1, max_length=32)
    start_seconds: float = Field(ge=0, le=24 * 60 * 60)
    end_seconds: float = Field(ge=0, le=24 * 60 * 60)
    start_locator: int = Field(default=0, ge=0)
    end_locator: int = Field(default=0, ge=0)
    quote: str = Field(default="", max_length=4000)
    note: str = Field(default="", max_length=2000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MarkPatchRequest(BaseModel):
    kind: str | None = Field(default=None, max_length=32)
    start_seconds: float | None = Field(default=None, ge=0, le=24 * 60 * 60)
    end_seconds: float | None = Field(default=None, ge=0, le=24 * 60 * 60)
    start_locator: int | None = Field(default=None, ge=0)
    end_locator: int | None = Field(default=None, ge=0)
    quote: str | None = Field(default=None, max_length=4000)
    note: str | None = Field(default=None, max_length=2000)
    reviewed: bool | None = None
    metadata: dict[str, Any] | None = None


class MarkSuggestionRequest(BaseModel):
    time_seconds: float = Field(default=0.0, ge=0, le=24 * 60 * 60)


class YouTubeSettings(BaseModel):
    transcript_provider: str = Field(default="youtube_transcript_api", max_length=64)


class InvidiousSettings(BaseModel):
    api_base_url: str = Field(default="", max_length=2048)
    public_base_url: str = Field(default="", max_length=2048)


class VideoLearningSettingsRequest(BaseModel):
    version: int = 1
    default_provider: str = Field(default="youtube", max_length=32)
    youtube: YouTubeSettings = Field(default_factory=YouTubeSettings)
    invidious: InvidiousSettings = Field(default_factory=InvidiousSettings)


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, invidious_account.AccountUnavailable):
        return HTTPException(
            status_code=503,
            detail={
                "code": "invidious_account_unavailable",
                "retryable": True,
            },
        )
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, TimedMediaNotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, TimedMediaError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="Video learning could not complete the request.")


def _note_error(exc: Exception) -> HTTPException:
    if isinstance(exc, NotebookCorruptedError):
        return HTTPException(
            status_code=409,
            detail={
                "code": "notebook_unreadable",
                "notebook_id": exc.notebook_id,
                "message": str(exc),
            },
        )
    return _http_error(exc)


@settings_router.get(
    "",
    response_model=settings_responses.GetVideoLearningSettingsResponse,
    response_model_exclude_unset=True,
)
def get_video_learning_settings() -> dict[str, Any]:
    return load_video_learning_settings()


@settings_router.put(
    "",
    response_model=settings_responses.UpdateVideoLearningSettingsResponse,
    response_model_exclude_unset=True,
)
def update_video_learning_settings(payload: VideoLearningSettingsRequest) -> dict[str, Any]:
    try:
        return save_video_learning_settings(payload.model_dump())
    except Exception as exc:
        raise _http_error(exc) from exc


@settings_router.post(
    "/test-invidious",
    response_model=settings_responses.TestInvidiousResponse,
    response_model_exclude_unset=True,
)
async def test_invidious(payload: VideoLearningSettingsRequest) -> dict[str, Any]:
    try:
        return await test_invidious_connection(payload.model_dump())
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/invidious/account/authorize")
def authorize_invidious_account() -> dict[str, str]:
    try:
        url = invidious_account.begin_invidious_account_authorization(
            owner_id=current_owner_id(),
            redirect_uri=invidious_account.invidious_redirect_uri(),
        )
    except Exception as exc:
        raise _http_error(exc) from exc
    return {"authorize_url": url}


@router.get("/invidious/account/callback", response_class=WireResponse, status_code=303)
async def invidious_account_callback(token: str = "", state: str = "") -> RedirectResponse:
    result = "connected"
    try:
        await invidious_account.complete_invidious_account_authorization(
            owner_id=current_owner_id(),
            state=state,
            token=token,
        )
    except Exception as exc:
        result = invidious_account.authorization_failure_code(exc, has_token=bool(token))
    return RedirectResponse(
        f"/reading?account={result}",
        status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.get(
    "/invidious/browse/{kind}",
    response_model=reading_responses.BrowseInvidiousResponse,
    response_model_exclude_unset=True,
)
async def browse_invidious(
    kind: str,
    q: str = Query(default="", max_length=500),
    page: int = Query(default=1, ge=1, le=1000),
    playlist_id: str = Query(default="", max_length=100),
) -> JSONResponse:
    try:
        payload = await invidious_account.browse_invidious(
            owner_id=current_owner_id(),
            kind=kind,
            query=q,
            page=page,
            playlist_id=playlist_id,
        )
    except Exception as exc:
        raise _http_error(exc) from exc
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


@router.get(
    "/invidious/account/status",
    response_model=reading_responses.GetInvidiousAccountStatusResponse,
    response_model_exclude_unset=True,
)
def get_invidious_account_status() -> dict[str, Any]:
    try:
        return invidious_account.invidious_account_status(current_owner_id(), strict=True)
    except invidious_account.AccountUnavailable as exc:
        raise _http_error(exc) from exc


@router.post(
    "/invidious/account/disconnect",
    response_model=reading_responses.DisconnectInvidiousAccountResponse,
    response_model_exclude_unset=True,
)
async def disconnect_invidious_account() -> dict[str, Any]:
    try:
        return await invidious_account.disconnect_invidious_account(owner_id=current_owner_id())
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/resolve",
    response_model=reading_responses.ResolveVideoResponse,
    response_model_exclude_unset=True,
)
async def resolve_video(payload: ResolveRequest) -> dict[str, Any]:
    try:
        from deeptutor.video_learning.service import material_id_for, parse_youtube_url

        assert_learning_material(material_id_for(parse_youtube_url(payload.url).video_id))
        if payload.provider_override not in {None, "youtube", "invidious"}:
            raise TimedMediaError("Unsupported provider override.")
        return await resolve_material(
            payload.url,
            payload.language,
            provider_override=payload.provider_override,
        )
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}",
    response_model=reading_responses.GetVideoMaterialResponse,
    response_model_exclude_unset=True,
)
async def get_video_material(material_id: str) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        return await material_with_playback(material_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/transcript/refresh",
    response_model=reading_responses.RefreshVideoTranscriptResponse,
    response_model_exclude_unset=True,
)
async def refresh_video_transcript(material_id: str) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        return await refresh_invidious_transcript(material_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.put("/materials/{material_id}/progress")
def save_video_progress(material_id: str, payload: ProgressRequest) -> dict[str, float]:
    try:
        assert_learning_material(material_id)
        store = get_timed_media_store()
        with store.lock(material_id):
            material = store.get(material_id, lock_held=True)
            known_duration = float(material.get("metadata", {}).get("duration_seconds") or 0)
            duration = known_duration or float(payload.duration_seconds or 0)
            position = min(payload.time_seconds, duration) if duration > 0 else payload.time_seconds
            material.setdefault("learning", {})["last_position"] = position
            if duration > 0:
                material.setdefault("metadata", {})["duration_seconds"] = duration
            store.save(material)
        return {"time_seconds": position, "duration_seconds": duration}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/materials/{material_id}/notes",
    response_model=reading_responses.ListVideoNotesResponse,
    response_model_exclude_unset=True,
)
def list_video_notes(material_id: str) -> list[dict[str, Any]]:
    try:
        assert_learning_material(material_id)
        return video_notes.list_notes(video_notes.get_notebook_manager(), material_id)
    except Exception as exc:
        raise _note_error(exc) from exc


@router.get(
    "/materials/{material_id}/notes.md",
    response_class=WireResponse,
    responses=media_response("text/markdown"),
)
def export_video_notes(material_id: str) -> Response:
    try:
        assert_learning_material(material_id)
        markdown = video_notes.export_notes(video_notes.get_notebook_manager(), material_id)
        return Response(
            markdown,
            media_type="text/markdown",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": 'attachment; filename="video-notes.md"',
            },
        )
    except Exception as exc:
        raise _note_error(exc) from exc


@router.post(
    "/materials/{material_id}/notes",
    response_model=reading_responses.CreateVideoNoteResponse,
    response_model_exclude_unset=True,
)
def create_video_note(material_id: str, payload: CreateVideoNoteRequest) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        return video_notes.create_note(
            video_notes.get_notebook_manager(),
            material_id,
            payload.body,
            payload.time_seconds,
        )
    except Exception as exc:
        raise _note_error(exc) from exc


@router.put(
    "/materials/{material_id}/notes/{note_id}",
    response_model=reading_responses.UpdateVideoNoteResponse,
    response_model_exclude_unset=True,
)
def update_video_note(
    material_id: str, note_id: str, payload: UpdateVideoNoteRequest
) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        return video_notes.update_note(
            video_notes.get_notebook_manager(), material_id, note_id, payload.body
        )
    except Exception as exc:
        raise _note_error(exc) from exc


@router.delete("/materials/{material_id}/notes/{note_id}")
def delete_video_note(material_id: str, note_id: str) -> dict[str, str]:
    try:
        assert_learning_material(material_id)
        deleted = video_notes.delete_note(video_notes.get_notebook_manager(), material_id, note_id)
        return {"status": "deleted" if deleted else "missing"}
    except Exception as exc:
        raise _note_error(exc) from exc


@router.get("/materials/{material_id}/marks")
def list_video_marks(material_id: str) -> list[dict[str, Any]]:
    try:
        assert_learning_material(material_id)
        material = get_timed_media_store().get(material_id)
        return marks_list(material)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get("/materials/{material_id}/marks/{mark_id}")
def get_video_mark(material_id: str, mark_id: str) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        material = get_timed_media_store().get(material_id)
        return get_mark(material, mark_id)
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post("/materials/{material_id}/marks", status_code=201)
def create_video_mark(material_id: str, payload: MarkCreateRequest) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        store = get_timed_media_store()
        with store.lock(material_id):
            material = store.get(material_id, lock_held=True)
            mark = create_mark(material, payload.model_dump())
            store.save(material)
        return mark
    except Exception as exc:
        raise _http_error(exc) from exc


@router.patch(
    "/materials/{material_id}/marks/{mark_id}",
    response_model=reading_responses.UpdateVideoMarkResponse,
    response_model_exclude_unset=True,
)
def update_video_mark(material_id: str, mark_id: str, payload: MarkPatchRequest) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        store = get_timed_media_store()
        fields = payload.model_dump(exclude_unset=True)
        with store.lock(material_id):
            material = store.get(material_id, lock_held=True)
            mark = update_mark(material, mark_id, fields)
            store.save(material)
        return mark
    except Exception as exc:
        raise _http_error(exc) from exc


@router.delete("/materials/{material_id}/marks/{mark_id}")
def delete_video_mark(material_id: str, mark_id: str) -> dict[str, bool]:
    try:
        assert_learning_material(material_id)
        store = get_timed_media_store()
        with store.lock(material_id):
            material = store.get(material_id, lock_held=True)
            delete_mark(material, mark_id)
            store.save(material)
        return {"ok": True}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.post(
    "/materials/{material_id}/mark-suggestions",
    response_model=reading_responses.SuggestVideoMarksResponse,
    response_model_exclude_unset=True,
)
async def suggest_video_marks(material_id: str, payload: MarkSuggestionRequest) -> dict[str, Any]:
    try:
        assert_learning_material(material_id)
        material = get_timed_media_store().get(material_id)
        suggestions = await suggest_marks(material, payload.time_seconds)
        return {"suggestions": suggestions}
    except Exception as exc:
        raise _http_error(exc) from exc


def _vtt_timestamp(value: Any) -> str:
    milliseconds = int(round(max(0.0, float(value or 0)) * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, milliseconds = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


@router.get(
    "/materials/{material_id}/subtitles.vtt",
    response_class=WireResponse,
    responses=media_response("text/vtt"),
)
def get_video_subtitles(material_id: str) -> Response:
    try:
        assert_learning_material(material_id)
        material = get_timed_media_store().get(material_id)
        cues = material.get("transcript", {}).get("cues") or []
        lines = ["WEBVTT", ""]
        for index, cue in enumerate(cues, start=1):
            if not isinstance(cue, dict) or not str(cue.get("text") or "").strip():
                continue
            text = " ".join(str(cue["text"]).split())
            text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            lines.extend(
                [
                    str(index),
                    f"{_vtt_timestamp(cue.get('start'))} --> {_vtt_timestamp(cue.get('end'))}",
                    text,
                    "",
                ]
            )
        return Response(
            "\n".join(lines), media_type="text/vtt", headers={"Cache-Control": "no-store"}
        )
    except Exception as exc:
        raise _http_error(exc) from exc


def _allowed_stream_url(value: str, invidious_base: str, public_base: str = "") -> str:
    absolute = urljoin(f"{invidious_base}/", value)
    parsed = urlparse(absolute)
    trusted_origins = [urlparse(invidious_base)]
    if public_base:
        trusted_origins.append(urlparse(public_base))
    try:
        parsed_port = parsed.port
        trusted_ports = [origin.port for origin in trusted_origins]
    except ValueError as exc:
        raise TimedMediaError("Invidious returned a stream URL with an invalid port.") from exc
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
        raise TimedMediaError("Invidious returned an invalid stream URL.")
    same_origin = any(
        host == (origin.hostname or "").lower().rstrip(".")
        and parsed.scheme == origin.scheme
        and parsed_port == trusted_port
        for origin, trusted_port in zip(trusted_origins, trusted_ports, strict=True)
    )
    google_media = (
        (host == "googlevideo.com" or host.endswith(".googlevideo.com"))
        and parsed.scheme == "https"
        and parsed_port in {None, 443}
    )
    if not same_origin and not google_media:
        raise TimedMediaError("Invidious returned a stream outside its allowed media hosts.")
    return absolute


async def _live_stream_url(material_id: str, format_id: str) -> tuple[str, str]:
    if not format_id.isdigit() or len(format_id) > 6:
        raise TimedMediaNotFound("Video format was not found.")
    material = get_timed_media_store().get(material_id)
    source = material.get("source") if isinstance(material.get("source"), dict) else {}
    video_id = str(source.get("video_id") or "")
    settings = load_video_learning_settings()
    base = settings["invidious"]["api_base_url"]
    configured_formats = material.get("provider_cache", {}).get("invidious_formats") or []
    if not base or not any(
        str(row.get("format_id") or "") == format_id for row in configured_formats
    ):
        raise TimedMediaError("Stream proxy is available only for an Invidious descriptor.")
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
        response = await client.get(f"{base}/api/v1/videos/{video_id}")
    if response.status_code >= 400:
        raise TimedMediaError(f"Invidious request failed with HTTP {response.status_code}.")
    try:
        metadata = response.json()
    except ValueError as exc:
        raise TimedMediaError("Invidious returned invalid video metadata.") from exc
    if not isinstance(metadata, dict):
        raise TimedMediaError("Invidious returned invalid video metadata.")
    for row in metadata.get("formatStreams") or []:
        if isinstance(row, dict) and str(row.get("itag") or "") == format_id:
            mime = str(row.get("type") or "video/mp4").split(";", 1)[0]
            if mime != "video/mp4":
                raise TimedMediaError("Invidious changed the selected stream format.")
            return _allowed_stream_url(
                str(row.get("url") or ""),
                base,
                settings["invidious"]["public_base_url"],
            ), mime
    raise TimedMediaNotFound("Video format was not found.")


async def _close_upstream(
    client: httpx.AsyncClient, response: httpx.Response | None = None
) -> None:
    # The peer may already be gone. A failed socket close must not skip the pool
    # or replace an upstream HTTP status with a secondary transport error.
    with CancelScope(shield=True):
        try:
            if response is not None:
                with suppress(httpx.TransportError, OSError):
                    await response.aclose()
        finally:
            with suppress(httpx.TransportError, OSError):
                await client.aclose()


async def _open_upstream(
    url: str, mime: str, range_header: str | None
) -> tuple[httpx.AsyncClient, httpx.Response]:
    settings = load_video_learning_settings()
    base = settings["invidious"]["api_base_url"]
    public_base = settings["invidious"]["public_base_url"]
    client = httpx.AsyncClient(timeout=STREAM_TIMEOUT_SECONDS, follow_redirects=False)
    headers = {"User-Agent": "DeepTutor/1.0", "Accept": mime}
    if range_header:
        headers["Range"] = range_header
    current = url
    try:
        for _ in range(MAX_STREAM_REDIRECTS + 1):
            response = await client.send(
                client.build_request("GET", current, headers=headers), stream=True
            )
            if not response.is_redirect:
                return client, response
            location = response.headers.get("location")
            await wait_for_cleanup(response.aclose())
            # Deliver a cancelled outer scope before following the redirect.
            await asyncio.sleep(0)
            if not location:
                break
            current = _allowed_stream_url(urljoin(current, location), base, public_base)
        raise TimedMediaError("Video stream returned too many redirects.")
    except BaseException:
        # Cancellation before hand-off is also an unsuccessful open.
        await wait_for_cleanup(_close_upstream(client))
        raise


@router.get(
    "/materials/{material_id}/stream/{format_id}",
    operation_id="stream_video_get",
    response_class=WireResponse,
    responses=media_response("*/*"),
)
@router.head(
    "/materials/{material_id}/stream/{format_id}",
    operation_id="stream_video_head",
    response_class=WireResponse,
)
async def stream_video(material_id: str, format_id: str, request: Request):
    upstream = None
    try:
        assert_learning_material(material_id)
        range_header = request.headers.get("range")
        if range_header and not RANGE_HEADER_RE.fullmatch(range_header.strip()):
            raise HTTPException(status_code=416, detail="Only a single byte range is supported.")

        async def prepare() -> str:
            nonlocal upstream
            url, mime = await _live_stream_url(material_id, format_id)
            if request.method != "HEAD":
                # Publish the handles to the outer finally even if the transport
                # completes just as the caller cancels this task.
                upstream = await _open_upstream(url, mime, range_header)
            return mime

        receive = getattr(request, "receive", None)
        if callable(receive):
            # GET/HEAD have no remaining body consumer. End this temporary
            # listener before the streaming response takes ownership of receive.
            listener = asyncio.create_task(listen_for_peer_loss(receive))
            opening = asyncio.create_task(prepare())
            try:
                done, _ = await asyncio.wait(
                    (listener, opening), return_when=asyncio.FIRST_COMPLETED
                )
                if listener in done:
                    listener.result()
                    return StreamingResponse(
                        iter(()), status_code=499, headers={"Content-Length": "0"}
                    )
                mime = opening.result()
            finally:
                await cancel_and_drain(listener, opening)
        else:
            mime = await prepare()
        if request.method == "HEAD":
            return Response(
                status_code=200, headers={"Content-Type": mime, "Accept-Ranges": "bytes"}
            )
        assert upstream is not None
        client, response = upstream
        if response.status_code not in {200, 206}:
            status_code = response.status_code
            if status_code >= 400:
                raise HTTPException(status_code=status_code, detail="Upstream video stream failed.")
            raise HTTPException(
                status_code=502, detail="Upstream video stream returned an invalid status."
            )
        upstream_ct = (
            (response.headers.get("content-type") or mime or "application/octet-stream")
            .split(";")[0]
            .strip()
            .lower()
        )
        safe_ct = (
            upstream_ct
            if upstream_ct.startswith(("video/", "audio/"))
            else (
                mime if str(mime).startswith(("video/", "audio/")) else "application/octet-stream"
            )
        )
        headers = {
            "Content-Type": safe_ct,
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "X-Content-Type-Options": "nosniff",
        }
        for key in ("content-length", "content-range", "etag", "last-modified"):
            if response.headers.get(key):
                headers[key.title()] = response.headers[key]

        stream = StreamingResponse(
            response.aiter_bytes(),
            status_code=response.status_code,
            headers=headers,
            background=BackgroundTask(_close_upstream, client, response),
        )
        upstream = None  # The response owns both handles once construction succeeds.
        return stream
    except HTTPException:
        raise
    except Exception as exc:
        raise _http_error(exc) from exc
    finally:
        if upstream is not None:
            await wait_for_cleanup(_close_upstream(*upstream))


__all__ = ["router", "settings_router"]
