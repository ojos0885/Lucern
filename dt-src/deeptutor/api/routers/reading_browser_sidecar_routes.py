"""Desktop Learning Browser Sidecar, Lecture Workbench & Browser Diagnostics routes.

Included into :mod:`deeptutor.api.routers.reading` so every route inherits the
parent reading router's auth dependencies and URL prefix without changing any
public endpoint path.
"""

from __future__ import annotations

import asyncio
from contextlib import aclosing
import hashlib
import json as _json
import re as _re
import time as _time
from typing import Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import library as library_responses
from deeptutor.api.routers._streaming import StreamingResponse, stream_disconnected
from deeptutor.core.document_boundary import wrap_untrusted_document
from deeptutor.multi_user.learning_access import assert_learning_surface
from deeptutor.reading import MaterialNotFound, ReadingError
from deeptutor.reading.ingestion import normalize_url, url_material_id, youtube_video_id
from deeptutor.services.browser_connection import (
    BrowserDiagnosticsResponse,
    BrowserRepairRequest,
    BrowserRepairResponse,
)
from deeptutor.video_learning.canonical_url import (
    LectureIdentityError,
    bilibili_identity,
    canonicalize_lecture_url,
    delete_lecture_checkpoint,
    legacy_disk_root,
    list_lecture_checkpoints,
    require_resolved_lecture,
    upsert_lecture_checkpoint,
)
from deeptutor.video_learning.lecture_workbench import (
    SIDECAR_MESSAGES,
    SIDECAR_NOTES,
    SIDECAR_TRANSCRIPT_CHARS,
    SidecarQuotaError,
)

router = APIRouter()


def _reading():
    from deeptutor.api.routers import reading as reading_mod

    return reading_mod


LectureProvider = Literal[
    "youtube",
    "bilibili",
    "mooc",
    "baidu_pan",
    "quark_pan",
    "xuetangx",
    "chaoxing",
    "coursera",
    "edx",
    "yuketang",
    "ocw",
    "open163",
    "smartedu",
    "trusted",
    "local",
]


class BrowserSidecarOpenRequest(BaseModel):
    create: bool = True
    source_material_id: str = Field(default="", max_length=160)
    url: str = Field(min_length=4, max_length=2048)
    title: str = Field(default="", max_length=300)
    provider: LectureProvider = "bilibili"
    bvid: str = Field(default="", max_length=32)
    episode: int = Field(default=1, ge=1, le=999)


def _require_writable_disk_material(material_id: str) -> None:
    for provider in ("baidu_pan", "quark_pan"):
        if material_id.startswith(f"lec_{provider}_"):
            source = _reading()._ingestion().catalog.get_material(material_id)
            if source is None or legacy_disk_root(provider, source.source_url or ""):
                raise LectureIdentityError("The legacy netdisk binding is read-only.")


class SidecarHistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class BrowserSidecarAskRequest(BaseModel):
    history: list[SidecarHistoryTurn] = Field(default_factory=list, max_length=8)
    title: str = Field(default="", max_length=300)
    timestamp_seconds: int = Field(default=0, ge=0, le=86400)
    question: str = Field(min_length=1, max_length=4000)
    recent_subtitles: str = Field(default="", max_length=6000)
    image_base64: str = Field(default="", max_length=18000000)
    language: str = Field(default="zh", max_length=16)
    workspace_id: str = Field(default="", max_length=160)
    material_id: str = Field(default="", max_length=160)
    keyframe_id: str = Field(default="", max_length=80)
    rag_mode: Literal["auto", "workspace", "library", "off"] = "workspace"
    include_cognition: bool = True


class LectureSegmentPayload(BaseModel):
    start: float = Field(default=0, ge=0, le=86400)
    end: float | None = Field(default=None, ge=0, le=86400)
    text: str = Field(default="", max_length=2000)
    source: str = Field(default="subtitle", max_length=32)


class LectureBlackboardNotePayload(BaseModel):
    timestamp_seconds: int = Field(default=0, ge=0, le=86400)
    text: str = Field(default="", max_length=4000)
    ocr_text: str = Field(default="", max_length=4000)
    context_transcript: str = Field(default="", max_length=3000)


class LectureTranscribeChunkRequest(BaseModel):
    audio_base64: str = Field(min_length=1, max_length=18000000)
    mime_type: str = Field(default="audio/webm", max_length=64)
    start_seconds: int = Field(default=0, ge=0, le=86400)
    language: str = Field(default="zh", max_length=16)


class LectureDigestRequest(BaseModel):
    include_saved: bool = False
    workspace_id: str = Field(default="", max_length=160)
    expected_updated_at: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    title: str = Field(default="", max_length=300)
    provider: LectureProvider = "bilibili"
    material_id: str = Field(default="", max_length=160)
    segments: list[LectureSegmentPayload] = Field(default_factory=list, max_length=1500)
    raw_transcript: str = Field(default="", max_length=200000)
    blackboard_notes: list[LectureBlackboardNotePayload] = Field(
        default_factory=list, max_length=60
    )
    board_timestamps: list[float] = Field(default_factory=list, max_length=80)
    window_seconds: int = Field(default=180, ge=30, le=900)
    language: str = Field(default="zh", max_length=16)
    enhance_with_llm: bool = True


class LectureGenerateCardsRequest(BaseModel):
    title: str = Field(default="", max_length=300)
    source_url: str = Field(default="", max_length=2048)
    provider: LectureProvider = "bilibili"
    material_id: str = Field(default="", max_length=160)
    chapters: list[dict[str, Any]] = Field(default_factory=list, max_length=40)
    segments: list[LectureSegmentPayload] = Field(default_factory=list, max_length=1500)
    raw_transcript: str = Field(default="", max_length=200000)
    blackboard_notes: list[LectureBlackboardNotePayload] = Field(
        default_factory=list, max_length=60
    )
    limit: int = Field(default=8, ge=1, le=20)
    language: str = Field(default="zh", max_length=16)
    use_llm: bool = True


class LectureBlackboardToCardRequest(BaseModel):
    title: str = Field(default="", max_length=300)
    source_url: str = Field(default="", max_length=2048)
    provider: LectureProvider = "bilibili"
    material_id: str = Field(default="", max_length=160)
    timestamp_seconds: int = Field(default=0, ge=0, le=86400)
    image_base64: str = Field(default="", max_length=18000000)
    context_transcript: str = Field(default="", max_length=4000)
    save_to_fsrs: bool = True
    language: str = Field(default="zh", max_length=16)


class LectureSaveToLibraryRequest(BaseModel):
    include_saved: bool = False
    expected_updated_at: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    title: str = Field(default="", max_length=300)
    source_url: str = Field(default="", max_length=2048)
    provider: LectureProvider = "bilibili"
    workspace_id: str = Field(default="", max_length=160)
    source_material_id: str = Field(default="", max_length=160)
    chapters: list[dict[str, Any]] = Field(default_factory=list, max_length=40)
    segments: list[LectureSegmentPayload] = Field(default_factory=list, max_length=1500)
    raw_transcript: str = Field(default="", max_length=200000)
    blackboard_notes: list[LectureBlackboardNotePayload] = Field(
        default_factory=list, max_length=60
    )
    concept_map: dict[str, Any] | None = None
    language: str = Field(default="zh", max_length=16)


class SidecarWorkspaceLinkRequest(BaseModel):
    material_id: str = Field(min_length=1, max_length=160)
    target_workspace_id: str = Field(min_length=1, max_length=160)


class LectureSidecarStateSaveRequest(BaseModel):
    expected_updated_at: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    workspace_id: str = Field(min_length=1, max_length=160)
    material_id: str = Field(min_length=1, max_length=160)
    notes: list[dict[str, Any]] = Field(default_factory=list, max_length=SIDECAR_NOTES)
    subtitles: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    messages: list[dict[str, Any]] = Field(default_factory=list, max_length=SIDECAR_MESSAGES)
    digest: dict[str, Any] | None = None
    raw_transcript: str = Field(default="", max_length=SIDECAR_TRANSCRIPT_CHARS)


@router.post(
    "/browser-sidecar/open",
    response_model=library_responses.OpenBrowserSidecarStudyResponse,
    response_model_exclude_unset=True,
)
def open_browser_sidecar_study(payload: BrowserSidecarOpenRequest) -> dict[str, Any]:
    """R73/R77: Bind the Desktop native browser player to an episode-scoped study workspace."""
    reading_mod = _reading()
    try:
        assert_learning_surface("reading")
        require_resolved_lecture(payload.url)
        if payload.create:
            reading_mod.assert_learning_material("", upload=True)
        service = reading_mod._ingestion()
        bvid = ""
        if payload.provider == "bilibili":
            bvid, ep, canonical_url = bilibili_identity(
                payload.url,
                bvid=payload.bvid,
                episode=payload.episode if "episode" in payload.model_fields_set else None,
                material_id=payload.source_material_id,
            )
            workspace_id = f"rw_bili_{bvid.lower()}"
            material_id = f"bili_{bvid.lower()}_p{ep}"
            clean_title = (payload.title or f"Bilibili {bvid} P{ep}").strip()[:200]
        elif payload.provider == "youtube":
            url = canonicalize_lecture_url("youtube", normalize_url(payload.url))
            video_id = youtube_video_id(url)
            if not video_id:
                raise ReadingError("Choose a YouTube video to study.")
            if not payload.create:
                with service.catalog._connect() as conn:
                    match = service.catalog._video_match(
                        conn, video_id, reading_mod._assigned_material_ids()
                    )
                if not match or not match["workspace_id"]:
                    raise MaterialNotFound("This episode has no saved study workspace.")
                return {
                    "workspace_id": match["workspace_id"],
                    "material_id": match["material_id"],
                    "provider": "youtube",
                    "bvid": "",
                    "episode": 1,
                    "title": match["title"],
                    "canonical_url": url,
                }
            material, workspace, _resumed = service.catalog.open_video_collection(
                video_id,
                url_material_id(url),
                payload.title.strip(),
                allowed_ids=reading_mod._assigned_material_ids(),
            )
            return {
                "workspace_id": workspace.workspace_id,
                "material_id": material.material_id,
                "provider": "youtube",
                "bvid": "",
                "episode": 1,
                "title": material.title,
                "canonical_url": url,
            }

        else:
            # R77/V2-P0: Canonicalize URL to strip volatile sign/token/timestamp params before hashing
            canonical_url = canonicalize_lecture_url(
                payload.provider, payload.url, episode=payload.episode
            )
            ep = max(1, min(999, int(payload.episode or 1)))
            lec_hash = hashlib.sha1(
                f"{payload.provider}|{canonical_url}".encode("utf-8"), usedforsecurity=False
            ).hexdigest()[:12]
            workspace_id = f"rw_lec_{payload.provider}_{lec_hash}"
            material_id = f"lec_{payload.provider}_{lec_hash}_p{ep}"
            clean_title = (payload.title or f"{payload.provider} lecture").strip()[:200]

        if payload.source_material_id and payload.source_material_id != material_id:
            raise LectureIdentityError("This material does not match the selected lecture.")
        if payload.create and legacy_disk_root(payload.provider, canonical_url):
            raise LectureIdentityError("This legacy netdisk address is read-only. Select a file.")
        reading_mod.assert_learning_material(material_id)
        if not payload.create:
            with service.catalog._connect() as conn:
                linked = conn.execute(
                    "SELECT 1 FROM reading_workspace_materials WHERE workspace_id=? AND material_id=?",
                    (workspace_id, material_id),
                ).fetchone()
            if not linked:
                raise MaterialNotFound("This episode has no saved study workspace.")
            return {
                "workspace_id": workspace_id,
                "material_id": material_id,
                "provider": payload.provider,
                "bvid": bvid,
                "episode": ep,
                "title": clean_title,
                "canonical_url": canonical_url,
            }
        now = _time.time()
        content_id = hashlib.sha256(
            f"sidecar:{payload.provider}:{canonical_url}:p{ep}".encode("utf-8")
        ).hexdigest()[:16]
        with service.catalog._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            mat_row = conn.execute(
                "SELECT material_id, content_id FROM reading_materials WHERE material_id = ?",
                (material_id,),
            ).fetchone()
            if mat_row is None:
                conn.execute(
                    """INSERT INTO reading_materials
                       (material_id, content_id, filename, title, source_kind, source_url, mime,
                        render_mode, status, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, 'text/plain', 'video', 'ready', ?, ?)""",
                    (
                        material_id,
                        content_id,
                        f"{material_id}.url",
                        clean_title,
                        "bilibili" if bvid else "video",
                        canonical_url,
                        now,
                        now,
                    ),
                )
            else:
                existing_cid = str(mat_row["content_id"] or "").strip().lower()
                if not _re.fullmatch(r"[0-9a-f]{8,64}", existing_cid):
                    conn.execute(
                        "UPDATE reading_materials SET content_id = ?, updated_at = ? WHERE material_id = ?",
                        (content_id, now, material_id),
                    )
                else:
                    content_id = existing_cid
            ws_row = conn.execute(
                "SELECT workspace_id FROM reading_workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
            if ws_row is None:
                service.catalog._insert_workspace(
                    conn,
                    workspace_id,
                    clean_title,
                    [material_id],
                    "",
                    "",
                    now,
                )
            else:
                exists_link = conn.execute(
                    "SELECT 1 FROM reading_workspace_materials WHERE workspace_id = ? AND material_id = ?",
                    (workspace_id, material_id),
                ).fetchone()
                if exists_link is None:
                    next_pos = conn.execute(
                        "SELECT COALESCE(MAX(tab_order), -1) + 1 FROM reading_workspace_materials WHERE workspace_id = ?",
                        (workspace_id,),
                    ).fetchone()[0]
                    conn.execute(
                        """INSERT INTO reading_workspace_materials
                           (workspace_id, material_id, tab_order, pinned, opened, added_at)
                           VALUES (?, ?, ?, 0, 1, ?)""",
                        (workspace_id, material_id, next_pos, now),
                    )
                conn.execute(
                    "UPDATE reading_workspaces SET active_material_id = ?, updated_at = ? WHERE workspace_id = ?",
                    (material_id, now, workspace_id),
                )
        # T-02: Ensure a valid ReadingStore manifest.json exists so bookshelf opening never 404s.
        reading_store = getattr(service, "reading_store", None) or getattr(service, "store", None)
        if reading_store is not None and not reading_store.has_manifest(material_id):
            from deeptutor.reading.ingestion import TRANSCRIPT_UNAVAILABLE_TEXT

            reading_store.ingest_units(
                material_id,
                filename=f"{material_id}.url",
                units=[TRANSCRIPT_UNAVAILABLE_TEXT],
                unit="segment",
                title=clean_title,
                mime="text/plain",
                render_mode="video",
                extractor=f"{payload.provider}-sidecar",
                source_type="bilibili" if bvid else "video",
                source_url=canonical_url,
            )
        return {
            "workspace_id": workspace_id,
            "material_id": material_id,
            "provider": payload.provider,
            "bvid": bvid,
            "episode": ep,
            "title": clean_title,
            "canonical_url": canonical_url,
        }
    except LectureIdentityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/browser-sidecar/ask",
    response_model=library_responses.AskBrowserSidecarResponse,
    response_model_exclude_unset=True,
)
async def ask_browser_sidecar(payload: BrowserSidecarAskRequest) -> dict[str, Any]:
    """R73 P1-3: Multimodal blackboard Q&A for the split-screen learning browser sidecar."""
    from deeptutor.services.llm import complete
    from deeptutor.services.llm.vision_bridge import (
        primary_llm_supports_vision,
        transcribe_image_with_vision_bridge,
    )

    assert_learning_surface("reading")
    zh = (payload.language or "zh").lower().startswith("zh")
    mins, secs = divmod(max(0, int(payload.timestamp_seconds or 0)), 60)
    clock = f"{mins:02d}:{secs:02d}"
    system_prompt = (
        "你是用户的视频网课研习助教。结合当前时间点、画面板书截图和屏幕字幕，直接、清晰地讲解关键公式、概念或推导步骤。"
        "用 Markdown 和 LaTeX（$...$）清晰排版，不要废话。"
        if zh
        else "You are the learner's video lecture study assistant. Explain the key formulas, concepts, or derivation steps clearly using the blackboard snapshot and subtitles. Format cleanly with Markdown and LaTeX."
    )
    user_parts = [
        wrap_untrusted_document(payload.title or "Video Lecture", source="lecture title"),
        clock,
    ]
    if payload.recent_subtitles.strip():
        user_parts.append(
            wrap_untrusted_document(payload.recent_subtitles.strip()[:3000], source="subtitles")
        )
    user_parts.append(f"学生提问：{payload.question.strip()}")
    user_prompt = "\n\n".join(user_parts)

    history = [
        {"role": "system", "content": system_prompt},
        *[turn.model_dump() for turn in payload.history],
    ]

    async def ask(content: Any, *, timeout: float) -> str:
        wire = [*history, {"role": "user", "content": content}]
        return await asyncio.wait_for(
            complete("", messages=wire, temperature=0.3, max_tokens=1100), timeout=timeout
        )

    img = (payload.image_base64 or "").strip()
    if img and not img.startswith("data:image/"):
        img = f"data:image/jpeg;base64,{img}"

    vision_used = False
    try:
        if img:
            if primary_llm_supports_vision():
                vision_used = True
                answer = await ask(
                    [
                        {"type": "text", "text": user_prompt},
                        {"type": "image_url", "image_url": {"url": img}},
                    ],
                    timeout=35.0,
                )
            else:
                bridged = await transcribe_image_with_vision_bridge(
                    img,
                    purpose="slide_check",
                    context_hint=user_prompt[:500],
                    language=payload.language,
                    timeout_sec=22.0,
                )
                if bridged.get("ok") and bridged.get("text"):
                    vision_used = True
                    ocr = wrap_untrusted_document(str(bridged["text"]), source="blackboard OCR")
                    answer = await ask(f"{user_prompt}\n\n{ocr}", timeout=30.0)
                else:
                    return {
                        "answer": (
                            "当前主模型不支持看图且尚未配置视觉模型（VLM），暂无法读取黑板截图。请前往「设置 → 模型与视觉」绑定视觉模型，或在右侧记下时间戳笔记。"
                            if zh
                            else "Your active LLM is text-only and no Vision model (VLM) is configured yet. Bind a vision model in Settings -> Models & Vision, or save a timestamped note."
                        ),
                        "vision_used": False,
                        "vision_required": True,
                    }
        else:
            answer = await ask(user_prompt, timeout=30.0)
        return {
            "answer": (answer or "").strip(),
            "vision_used": vision_used,
            "vision_required": False,
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc) or "Model call failed") from exc


def _sse_event(name: str, payload: dict[str, Any]) -> str:
    return f"event: {name}\ndata: {_json.dumps(payload, ensure_ascii=False)}\n\n"


def _retrieval_progress(mode: str, stats: dict, hits: list[str], zh: bool) -> dict[str, str]:
    if mode == "off":
        return {"status": "skipped", "detail": "检索已关闭" if zh else "Retrieval disabled"}
    if stats.get("timed_out"):
        detail = (
            "检索超时，已降级为仅使用当前上下文"
            if zh
            else "Retrieval timed out. Using current context only."
        )
    elif stats.get("degraded") == "busy":
        detail = (
            "检索繁忙，已降级为仅使用当前上下文"
            if zh
            else "Retrieval busy. Using current context only."
        )
    else:
        for key, label in (
            ("transcript_hits", "字幕" if zh else "transcript"),
            ("margin_note_hits", "批注" if zh else "notes"),
        ):
            if stats.get(key):
                hits.append(f"{stats[key]} {label}")
        return {
            "status": "done",
            "detail": " · ".join(hits) or ("无匹配资料" if zh else "No matching sources"),
        }
    return {"status": "skipped", "detail": detail}


@router.post("/browser-sidecar/ask/stream")
async def ask_browser_sidecar_stream(
    payload: BrowserSidecarAskRequest,
    request: Request,
) -> StreamingResponse:
    """ADR-VID-200 V2-P2 §5.1 & §5.2: Streaming multimodal blackboard Q&A with real SSE
    LiveProgressChecklist steps (`prepare_frame`, `vision`, `cross_rag`, `generate`),
    verified 4-layer cross-material workspace RAG citations, and disconnect cancellation."""
    from deeptutor.services.llm.factory import stream as llm_stream
    from deeptutor.services.llm.vision_bridge import (
        primary_llm_supports_vision,
        transcribe_image_with_vision_bridge,
    )
    from deeptutor.services.session import get_sqlite_session_store
    from deeptutor.video_learning.sidecar_rag import assemble_sidecar_rag_context

    assert_learning_surface("reading")
    reading_mod = _reading()
    if payload.material_id:
        reading_mod.assert_learning_material(payload.material_id)

    zh = (payload.language or "zh").lower().startswith("zh")
    mins, secs = divmod(max(0, int(payload.timestamp_seconds or 0)), 60)
    clock = f"{mins:02d}:{secs:02d}"

    async def event_generator():
        started = _time.monotonic()
        steps = [
            {
                "id": "prepare_frame",
                "title": "裁剪板书画面" if zh else "Prepare blackboard frame",
                "status": "in_progress",
                "detail": "",
            },
            {
                "id": "vision",
                "title": "公式与板书视觉识别" if zh else "Read board formulas & diagrams",
                "status": "pending",
                "detail": "",
            },
            {
                "id": "cross_rag",
                "title": "联查关联教材与错题" if zh else "Search linked materials & review notes",
                "status": "pending",
                "detail": "",
            },
            {
                "id": "generate",
                "title": "生成推导讲解" if zh else "Generate step-by-step explanation",
                "status": "pending",
                "detail": "",
            },
        ]

        def _snap():
            return _sse_event("steps_snapshot", {"steps": steps})

        yield _snap()

        # Step 1: Prepare frame (reuse stored keyframe_id if provided without re-uploading Base64)
        img = (payload.image_base64 or "").strip()
        if not img and payload.keyframe_id and payload.material_id:
            try:
                import base64 as _b64

                from deeptutor.reading.video_keyframes import _keyframes_dir, list_video_keyframes

                store = reading_mod._store()
                listing = await asyncio.to_thread(list_video_keyframes, store, payload.material_id)
                kf = next(
                    (
                        item
                        for item in listing.get("items") or []
                        if item.get("id") == payload.keyframe_id
                    ),
                    None,
                )
                if kf:
                    url = str(kf.get("full_image_url") or kf.get("image_url") or "")
                    fname = url.rsplit("/", 1)[-1] if "/" in url else ""
                    p = _keyframes_dir(store, payload.material_id) / fname
                    if fname and p.is_file():
                        img = "data:image/jpeg;base64," + _b64.b64encode(p.read_bytes()).decode(
                            "ascii"
                        )
            except Exception:
                img = ""

        if img and not img.startswith("data:image/"):
            img = f"data:image/jpeg;base64,{img}"

        if img:
            steps[0]["status"] = "done"
            steps[0]["detail"] = clock
            steps[1]["status"] = "in_progress"
        else:
            steps[0]["status"] = "skipped"
            steps[1]["status"] = "skipped"
            steps[2]["status"] = "in_progress"
        yield _snap()

        if await stream_disconnected(request):
            return

        # Step 2: Vision / OCR bridge when a board frame is attached
        vision_used = False
        vision_required = False
        board_ocr = ""
        use_direct_vision = False

        if img:
            if primary_llm_supports_vision():
                use_direct_vision = True
                vision_used = True
                steps[1]["status"] = "done"
                steps[1]["detail"] = "VLM"
            else:
                try:
                    bridged = await transcribe_image_with_vision_bridge(
                        img,
                        purpose="slide_check",
                        context_hint=f"{payload.title} [{clock}] {payload.question[:200]}",
                        language=payload.language,
                        timeout_sec=22.0,
                    )
                    if bridged.get("ok") and bridged.get("text"):
                        vision_used = True
                        board_ocr = str(bridged["text"]).strip()
                        steps[1]["status"] = "done"
                        steps[1]["detail"] = "OCR"
                    else:
                        vision_required = True
                        steps[1]["status"] = "failed"
                        steps[1]["detail"] = (
                            "未绑定视觉模型" if zh else "No vision model configured"
                        )
                except Exception:
                    vision_required = True
                    steps[1]["status"] = "failed"
            steps[2]["status"] = "in_progress"
            yield _snap()

        if await stream_disconnected(request):
            return

        # Step 3: 4-Layer Cross-Material Workspace RAG (strictly ACL-scoped & <= 1.2s bounded)
        service = reading_mod._ingestion()
        reading_store = getattr(service, "reading_store", None) or getattr(service, "store", None)
        acl_allowed = reading_mod._assigned_material_ids()
        db_path = get_sqlite_session_store().db_path

        rag_res = await assemble_sidecar_rag_context(
            question=payload.question,
            timestamp_seconds=payload.timestamp_seconds,
            recent_subtitles=payload.recent_subtitles,
            board_ocr=board_ocr,
            workspace_id=payload.workspace_id,
            material_id=payload.material_id,
            rag_mode=payload.rag_mode,
            include_cognition=payload.include_cognition,
            reading_store=reading_store,
            catalog=getattr(service, "catalog", None),
            session_db_path=db_path,
            acl_allowed_ids=acl_allowed,
            timeout_seconds=1.2,
        )
        citations = list(rag_res.get("citations") or [])
        rag_stats = dict(rag_res.get("stats") or {})
        detail_bits: list[str] = []
        if rag_stats.get("textbook_hits"):
            detail_bits.append(
                f"{rag_stats['textbook_hits']} 处教材"
                if zh
                else f"{rag_stats['textbook_hits']} textbook hits"
            )
        if rag_stats.get("weakness_hits"):
            detail_bits.append(
                f"{rag_stats['weakness_hits']} 条薄弱项"
                if zh
                else f"{rag_stats['weakness_hits']} weak KCs"
            )
        steps[2].update(_retrieval_progress(payload.rag_mode, rag_stats, detail_bits, zh))
        steps[3]["status"] = "in_progress"
        yield _snap()

        if citations:
            yield _sse_event("citations", {"sources": citations})

        if await stream_disconnected(request):
            return

        # Step 4: Stream explanation with real disconnect cancellation
        if vision_required and img and not board_ocr:
            msg = (
                "当前主模型不支持看图且尚未配置视觉模型（VLM），暂无法读取黑板截图。请前往「设置 → 模型与视觉」绑定视觉模型，或在右侧记下时间戳笔记。"
                if zh
                else "Your active LLM is text-only and no Vision model (VLM) is configured yet. Bind a vision model in Settings -> Models & Vision, or save a timestamped note."
            )
            steps[3]["status"] = "done"
            yield _snap()
            yield _sse_event("delta", {"text": msg})
            yield _sse_event(
                "done",
                {
                    "vision_used": False,
                    "vision_required": True,
                    "finish_reason": "vision_required",
                    "elapsed_ms": int((_time.monotonic() - started) * 1000),
                },
            )
            return

        system_prompt = (
            "你是用户的视频网课研习助教。结合当前时间点、画面板书、关联教材/讲义片段和薄弱点，清晰、结构化地讲解核心公式与推导步骤。"
            "引用视频时间点请用 `[mm:ss]`，引用已提供的教材片段请严格使用对应的 `[S1 p.X]` 标记，禁止编造未提供的页码。"
            "用 Markdown 和 LaTeX（$...$）排版，不要废话。"
            if zh
            else "You are the learner's video lecture study assistant. Explain formulas and derivations clearly using the blackboard, transcript, and linked workspace materials. Cite video moments as `[mm:ss]` and provided material excerpts strictly as `[S1 p.X]` without inventing pages."
        )
        user_parts = [
            wrap_untrusted_document(payload.title or "Video Lecture", source="lecture title"),
            f"[{clock}]",
        ]
        if rag_res.get("context_block"):
            user_parts.append(str(rag_res["context_block"]))
        if board_ocr:
            user_parts.append(wrap_untrusted_document(board_ocr, source="blackboard OCR"))
        user_parts.append(f"{'学生提问：' if zh else 'Question: '}{payload.question.strip()}")
        user_prompt = "\n\n".join(user_parts)

        user_content: Any = (
            [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": img}},
            ]
            if (img and use_direct_vision)
            else user_prompt
        )
        wire_messages = [
            {"role": "system", "content": system_prompt},
            *[turn.model_dump() for turn in payload.history],
            {"role": "user", "content": user_content},
        ]

        emitted_any = False
        try:
            chunks = llm_stream("", messages=wire_messages, temperature=0.3, max_tokens=1400)
            async with aclosing(chunks):
                async for chunk in chunks:
                    if await stream_disconnected(request):
                        return
                    if chunk:
                        emitted_any = True
                        yield _sse_event("delta", {"text": chunk})
            steps[3]["status"] = "done"
            yield _snap()
            yield _sse_event(
                "done",
                {
                    "vision_used": vision_used,
                    "vision_required": vision_required,
                    "finish_reason": "stop",
                    "elapsed_ms": int((_time.monotonic() - started) * 1000),
                },
            )
        except Exception as exc:  # noqa: BLE001
            steps[3]["status"] = "failed"
            yield _snap()
            yield _sse_event(
                "error",
                {
                    "code": "model_stream_failed",
                    "message": str(exc)
                    or ("模型流式响应中断。" if zh else "Model stream interrupted."),
                    "retryable": True,
                    "partial_preserved": emitted_any,
                },
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/browser-sidecar/transcribe-chunk",
    response_model=library_responses.TranscribeBrowserSidecarChunkResponse,
    response_model_exclude_unset=True,
)
async def transcribe_browser_sidecar_chunk(
    payload: LectureTranscribeChunkRequest,
) -> dict[str, Any]:
    """R77 Phase 4: Transcribe a live Electron tab audio slice into timed transcript cues."""
    from deeptutor.video_learning.lecture_workbench import transcribe_lecture_audio_chunk

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material("", upload=True)
        return await transcribe_lecture_audio_chunk(
            payload.audio_base64,
            mime_type=payload.mime_type,
            start_seconds=payload.start_seconds,
            language=payload.language,
        )
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


def _lecture_inputs(
    payload: LectureDigestRequest | LectureSaveToLibraryRequest,
    material_id: str,
) -> dict[str, Any]:
    """Freeze the authorized note revision and read all cue pages in one SQLite snapshot."""
    from deeptutor.services.session import get_sqlite_session_store
    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.video_learning.lecture_workbench import (
        SidecarReadError,
        load_lecture_sidecar_state,
    )
    from deeptutor.video_learning.workbench.transcript_store import TRANSCRIPTS_DB_FILENAME

    segments = [s.model_dump() for s in payload.segments]
    notes = [n.model_dump() for n in payload.blackboard_notes]
    raw = payload.raw_transcript
    if not payload.include_saved:
        return {"segments": segments, "blackboard_notes": notes, "raw_transcript": raw}
    if not material_id:
        raise HTTPException(
            status_code=422, detail="A material is required for saved lecture data."
        )
    reading = _reading()
    reading.assert_learning_material(material_id)
    if payload.workspace_id:
        workspace = reading._ingestion().catalog.get_workspace(payload.workspace_id)
        if not workspace or not any(
            tab.material.material_id == material_id for tab in workspace.tabs
        ):
            raise HTTPException(status_code=403, detail="Lecture workspace mismatch.")
        try:
            saved = load_lecture_sidecar_state(
                get_sqlite_session_store().db_path,
                workspace_id=payload.workspace_id,
                material_id=material_id,
            )
        except SidecarReadError as exc:
            raise HTTPException(status_code=503, detail="Could not read saved lecture.") from exc
        if payload.expected_updated_at is not None and payload.expected_updated_at != (
            saved["updated_at"] or 0
        ):
            raise HTTPException(
                status_code=409, detail="Lecture changed. Reload before continuing."
            )
        raw = raw or saved["raw_transcript"]
        stored = [
            {**note, "timestamp_seconds": note.get("seconds", note.get("timestamp_seconds", 0))}
            for note in saved["notes"]
        ]
        known = {(n["timestamp_seconds"], n.get("text", "")) for n in stored}
        notes = stored + [n for n in notes if (n["timestamp_seconds"], n["text"]) not in known]
        segments.extend(
            {
                "start": row.get("seconds", 0),
                "text": row.get("text", ""),
                "source": row.get("source"),
            }
            for row in saved["subtitles"]
        )

    path = reading._store().root / TRANSCRIPTS_DB_FILENAME
    frozen: list[dict[str, Any]] = []
    try:
        path.stat()
    except FileNotFoundError:
        pass
    else:
        with open_sqlite(
            path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=5
        ) as conn:
            cursor = conn.execute(
                "SELECT start_ms, end_ms, text, source FROM media_transcript_cues "
                "WHERE material_id=? ORDER BY start_ms, seq",
                (material_id,),
            )
            while page := cursor.fetchmany(1000):
                frozen.extend(
                    {"start": start / 1000, "end": end / 1000, "text": text, "source": source}
                    for start, end, text, source in page
                )
    # A cached subtitle can be the same cue with its time rounded to seconds.
    seen = {(int(row["start"]), row["text"].strip()) for row in frozen}
    for row in segments:
        key = (int(row["start"]), row["text"].strip())
        if key not in seen:
            frozen.append(row)
            seen.add(key)
    frozen.sort(key=lambda row: row["start"])
    return {"segments": frozen, "blackboard_notes": notes, "raw_transcript": raw}


@router.post(
    "/browser-sidecar/digest",
    response_model=library_responses.BuildBrowserSidecarDigestResponse,
    response_model_exclude_unset=True,
)
async def build_browser_sidecar_digest(payload: LectureDigestRequest) -> dict[str, Any]:
    """R77/V2-P2 §5.3: Three-signal chaptering + deterministic Mermaid DAG + 0-Token fallback."""
    from deeptutor.video_learning.workbench.digest_engine import build_lecture_digest_v2

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(payload.material_id or "", upload=True)
        board_ts = list(payload.board_timestamps or [])
        if not board_ts and payload.material_id:
            try:
                from deeptutor.reading.video_keyframes import list_video_keyframes

                kf = await asyncio.to_thread(
                    list_video_keyframes, reading_mod._store(), payload.material_id
                )
                board_ts = [float(it.get("timestamp") or 0.0) for it in kf.get("items") or []]
            except Exception:
                board_ts = []
        inputs = await asyncio.to_thread(_lecture_inputs, payload, payload.material_id)
        return await build_lecture_digest_v2(
            title=payload.title or "Video Lecture",
            provider=payload.provider,
            **inputs,
            board_timestamps=board_ts,
            language=payload.language,
            enhance_with_llm=payload.enhance_with_llm,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/browser-sidecar/generate-cards",
    response_model=library_responses.GenerateBrowserSidecarCardsResponse,
    response_model_exclude_unset=True,
)
async def generate_browser_sidecar_cards(
    payload: LectureGenerateCardsRequest,
) -> dict[str, Any]:
    """R77 Phase 4: Generate timestamp-anchored FSRS recall cards from lecture chapters."""
    from deeptutor.services.session import get_sqlite_session_store
    from deeptutor.video_learning.lecture_workbench import generate_lecture_fsrs_cards

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(payload.material_id)
        db_path = get_sqlite_session_store().db_path
        return await generate_lecture_fsrs_cards(
            db_path,
            title=payload.title or "Video Lecture",
            source_url=payload.source_url,
            provider=payload.provider,
            chapters=payload.chapters,
            segments=[s.model_dump() for s in payload.segments],
            raw_transcript=payload.raw_transcript,
            blackboard_notes=[n.model_dump() for n in payload.blackboard_notes],
            material_id=payload.material_id,
            limit=payload.limit,
            language=payload.language,
            use_llm=payload.use_llm,
        )
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/browser-sidecar/blackboard-to-card",
    response_model=library_responses.BlackboardFrameToFsrsCardResponse,
    response_model_exclude_unset=True,
)
async def blackboard_frame_to_fsrs_card(
    payload: LectureBlackboardToCardRequest,
) -> dict[str, Any]:
    """R77 Phase 4: 1-click Blackboard Frame OCR + 30s audio context -> FSRS recall card."""
    from deeptutor.services.session import get_sqlite_session_store
    from deeptutor.video_learning.lecture_workbench import capture_blackboard_to_card

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(payload.material_id)
        db_path = get_sqlite_session_store().db_path
        return await capture_blackboard_to_card(
            db_path,
            title=payload.title or "Video Lecture",
            source_url=payload.source_url,
            provider=payload.provider,
            timestamp_seconds=payload.timestamp_seconds,
            image_base64=payload.image_base64,
            context_transcript=payload.context_transcript,
            material_id=payload.material_id,
            save_to_fsrs=payload.save_to_fsrs,
            language=payload.language,
        )
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/browser-sidecar/save-to-library",
    response_model=library_responses.SaveBrowserSidecarToLibraryResponse,
    response_model_exclude_unset=True,
)
async def save_browser_sidecar_to_library(
    payload: LectureSaveToLibraryRequest,
) -> dict[str, Any]:
    """V2-P2 §4.3: Idempotent illustrated lecture guide archive into Reading Library (zero duplicate .md)."""
    from deeptutor.video_learning.workbench.library_archive import (
        GuideArchiveError,
        archive_lecture_guide_idempotent,
    )

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(payload.source_material_id or "", upload=True)
        service = reading_mod._ingestion()
        inputs = await asyncio.to_thread(_lecture_inputs, payload, payload.source_material_id)
        return await asyncio.to_thread(
            archive_lecture_guide_idempotent,
            title=payload.title or "Video Lecture",
            source_url=payload.source_url,
            provider=payload.provider,
            source_material_id=payload.source_material_id,
            chapters=payload.chapters,
            **inputs,
            concept_map=payload.concept_map,
            reading_store=getattr(service, "reading_store", None)
            or getattr(service, "store", None),
            catalog=service.catalog,
            workspace_id=payload.workspace_id,
            language=payload.language,
        )
    except LectureIdentityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except HTTPException:
        raise
    except GuideArchiveError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "stage": exc.stage,
                "guide_id": exc.guide_id,
                "workspace_id": exc.workspace_id,
                "retryable": True,
            },
        ) from exc
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/browser-sidecar/workspace-link",
    response_model=library_responses.LinkSidecarWorkspaceResponse,
    response_model_exclude_unset=True,
)
def link_sidecar_to_workspace(
    payload: SidecarWorkspaceLinkRequest,
) -> dict[str, Any]:
    """D-VID-4: Associate an online lecture material with an existing subject reading workspace."""
    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(payload.material_id, upload=True)
        _require_writable_disk_material(payload.material_id)
        service = reading_mod._ingestion()
        ws = service.catalog.get_workspace(payload.target_workspace_id)
        if ws is None:
            raise MaterialNotFound("Target reading workspace not found.")
        service.catalog.add_material(payload.target_workspace_id, payload.material_id)
        linked = service.catalog.get_workspace(payload.target_workspace_id)
        if not linked or not any(
            tab.material.material_id == payload.material_id for tab in linked.tabs
        ):
            raise ReadingError("Workspace membership was not confirmed.")
        return {
            "ok": True,
            "material_id": payload.material_id,
            "workspace_id": payload.target_workspace_id,
            "workspace_title": getattr(ws, "title", ""),
        }
    except LectureIdentityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.get(
    "/browser-sidecar/state",
    response_model=library_responses.GetBrowserSidecarStateResponse,
    response_model_exclude_unset=True,
)
async def get_browser_sidecar_state(
    workspace_id: str = Query(min_length=1, max_length=160),
    material_id: str = Query(min_length=1, max_length=160),
) -> dict[str, Any]:
    """R78 Batch 78.3: Restore persisted notes, subtitles, Q&A, and digest for an episode."""
    from deeptutor.services.session import get_sqlite_session_store
    from deeptutor.video_learning.lecture_workbench import (
        SidecarReadError,
        load_lecture_sidecar_state,
    )

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(material_id)
        db_path = get_sqlite_session_store().db_path
        return await asyncio.to_thread(
            load_lecture_sidecar_state,
            db_path,
            workspace_id=workspace_id,
            material_id=material_id,
        )
    except SidecarReadError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.put(
    "/browser-sidecar/state",
    response_model=library_responses.PutBrowserSidecarStateResponse,
    response_model_exclude_unset=True,
)
async def put_browser_sidecar_state(
    payload: LectureSidecarStateSaveRequest,
) -> dict[str, Any]:
    """R78 Batch 78.3: Persist sidecar notes, subtitles, Q&A, and digest to SQLite."""
    from deeptutor.services.session import get_sqlite_session_store
    from deeptutor.video_learning.lecture_workbench import (
        SidecarConflict,
        SidecarReadError,
        save_lecture_sidecar_state,
    )

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(payload.material_id)
        _require_writable_disk_material(payload.material_id)
        db_path = get_sqlite_session_store().db_path
        return await asyncio.to_thread(
            save_lecture_sidecar_state,
            db_path,
            workspace_id=payload.workspace_id,
            material_id=payload.material_id,
            expected_updated_at=(
                payload.expected_updated_at or 0.0
                if "expected_updated_at" in payload.model_fields_set
                else None
            ),
            state={
                "notes": payload.notes,
                "subtitles": payload.subtitles,
                "messages": payload.messages,
                "digest": payload.digest,
                "raw_transcript": payload.raw_transcript,
            },
        )
    except SidecarQuotaError as exc:
        raise HTTPException(
            status_code=413, detail={"code": "sidecar_quota", "limit": str(exc)}
        ) from exc
    except (SidecarConflict, LectureIdentityError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SidecarReadError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


class LectureCheckpointUpsertRequest(BaseModel):
    position_verified: bool = False
    canonical_url: str = Field(min_length=4, max_length=2048)
    title: str = Field(default="", max_length=240)
    provider: LectureProvider = "trusted"
    episode: int = Field(default=1, ge=1, le=999)
    current_seconds: float = Field(default=0.0, ge=0.0, le=86400.0)
    playback_rate: float = Field(default=1.0, ge=0.5, le=3.0)
    scroll_y: float = Field(default=0.0, ge=0.0, le=1_000_000.0)
    workspace_id: str = Field(default="", max_length=160)
    material_id: str = Field(default="", max_length=160)


@router.get(
    "/browser-sidecar/checkpoints",
    response_model=library_responses.ListLectureCheckpointsResponse,
    response_model_exclude_unset=True,
)
async def get_browser_sidecar_checkpoints(
    limit: int = Query(default=6, ge=1, le=12),
) -> dict[str, Any]:
    """V2-P0 C5: Return recent lightweight lecture session checkpoints (max 6)."""
    from deeptutor.services.session import get_sqlite_session_store

    assert_learning_surface("reading")
    db_path = get_sqlite_session_store().db_path
    items = await asyncio.to_thread(list_lecture_checkpoints, db_path, limit=limit)
    return {"checkpoints": items}


@router.put(
    "/browser-sidecar/checkpoints",
    response_model=library_responses.PutLectureCheckpointResponse,
    response_model_exclude_unset=True,
)
async def put_browser_sidecar_checkpoint(
    payload: LectureCheckpointUpsertRequest,
) -> dict[str, Any]:
    """V2-P0 C5: Persist playback/scroll checkpoint for 1-click resume after hide/dispose."""
    from deeptutor.services.session import get_sqlite_session_store

    reading_mod = _reading()
    try:
        assert_learning_surface("reading")
        if payload.material_id:
            reading_mod.assert_learning_material(payload.material_id)
        db_path = get_sqlite_session_store().db_path
        item = await asyncio.to_thread(
            upsert_lecture_checkpoint,
            db_path,
            canonical_url=payload.canonical_url,
            title=payload.title,
            provider=payload.provider,
            episode=payload.episode if "episode" in payload.model_fields_set else None,
            current_seconds=payload.current_seconds,
            position_verified=payload.position_verified,
            playback_rate=payload.playback_rate,
            scroll_y=payload.scroll_y,
            workspace_id=payload.workspace_id,
            material_id=payload.material_id,
        )
        return {"ok": True, "checkpoint": item}
    except LectureIdentityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.delete(
    "/browser-sidecar/checkpoints/{tab_id}",
    response_model=library_responses.DeleteLectureCheckpointResponse,
    response_model_exclude_unset=True,
)
async def delete_browser_sidecar_checkpoint(tab_id: str) -> dict[str, Any]:
    """V2-P0 C5: Close and remove a single lightweight lecture checkpoint tab."""
    from deeptutor.services.session import get_sqlite_session_store

    reading_mod = _reading()
    try:
        assert_learning_surface("reading")
        db_path = get_sqlite_session_store().db_path
        deleted = await asyncio.to_thread(delete_lecture_checkpoint, db_path, tab_id)
        return {"ok": True, "deleted": deleted, "tab_id": tab_id}
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


class TranscriptCueAppendItem(BaseModel):
    start_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    end_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    start: float | None = Field(default=None, ge=0.0, le=86400.0)
    end: float | None = Field(default=None, ge=0.0, le=86400.0)
    text: str = Field(min_length=1, max_length=2000)
    translated_text: str = Field(default="", max_length=2000)
    source: str = Field(default="cc", max_length=32)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class TranscriptAppendRequest(BaseModel):
    cues: list[TranscriptCueAppendItem] = Field(min_length=1, max_length=200)
    stitch: bool = True
    title: str = Field(default="", max_length=240)


@router.post(
    "/materials/{material_id}/transcript/append",
    response_model=library_responses.AppendMediaTranscriptCuesResponse,
    response_model_exclude_unset=True,
)
async def append_material_transcript_cues(
    material_id: str,
    payload: TranscriptAppendRequest,
) -> dict[str, Any]:
    """V2-P1 §2.2: Append unlimited timed cues into SQLite `_media_transcripts.sqlite3` with overlap stitching."""
    from deeptutor.reading.fts_index import ReadingFtsIndex
    from deeptutor.services.rag.doc_fts import FTS_DB_FILENAME
    from deeptutor.video_learning.workbench.transcript_store import (
        append_material_cues,
    )

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(material_id)
        _require_writable_disk_material(material_id)
        store = reading_mod._store()
        fts = ReadingFtsIndex(store.root / FTS_DB_FILENAME)
        return await asyncio.to_thread(
            append_material_cues,
            store,
            material_id,
            [c.model_dump() for c in payload.cues],
            stitch=payload.stitch,
            fts_index=fts,
            material_title=payload.title,
        )
    except LectureIdentityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.get(
    "/materials/{material_id}/transcript/cues",
    response_model=library_responses.ListMediaTranscriptCuesResponse,
    response_model_exclude_unset=True,
)
async def get_material_transcript_cues(
    material_id: str,
    offset: int = Query(default=0, ge=0, le=500_000),
    limit: int = Query(default=200, ge=1, le=2000),
    q: str = Query(default="", max_length=200),
) -> dict[str, Any]:
    """V2-P1 §2.2: Paginated unlimited SQLite transcript cues for 90-min+ courses."""
    from deeptutor.video_learning.workbench.transcript_store import (
        TRANSCRIPTS_DB_FILENAME,
        list_transcript_cues,
    )

    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material(material_id)
        store = reading_mod._store()
        db_path = store.root / TRANSCRIPTS_DB_FILENAME
        return await asyncio.to_thread(
            list_transcript_cues,
            db_path,
            material_id,
            offset=offset,
            limit=limit,
            query=q,
        )
    except Exception as exc:
        raise reading_mod._http_error(exc) from exc


@router.post(
    "/browser-sidecar/transcribe-wav",
    response_model=library_responses.TranscribeBrowserSidecarChunkResponse,
    response_model_exclude_unset=True,
)
async def transcribe_browser_sidecar_wav(
    file: UploadFile = File(...),
    start_seconds: float = Form(default=0.0),
    language: str = Form(default="zh"),
    workspace_id: str = Form(default=""),
    material_id: str = Form(default=""),
) -> dict[str, Any]:
    """V2-P1 §2.1: Binary multipart 16 kHz mono PCM WAV transcription (zero Base64 bloat, zero ffmpeg/av)."""
    from deeptutor.video_learning.workbench.asr_router import (
        build_workspace_hotword_prompt,
        transcribe_wav_bytes,
    )
    from deeptutor.video_learning.workbench.transcript_store import (
        append_material_cues,
        transcript_parent,
    )

    reading_mod = _reading()
    max_bytes = 12 * 1024 * 1024
    try:
        reading_mod.assert_learning_material(material_id or "", upload=True)
        raw = await file.read(max_bytes + 1)
        if not raw:
            raise HTTPException(status_code=400, detail="Empty audio upload.")
        if len(raw) > max_bytes:
            raise HTTPException(status_code=413, detail="Audio chunk exceeds 12 MB ceiling.")
        service = reading_mod._ingestion()
        reading_store = getattr(service, "reading_store", None) or getattr(service, "store", None)
        parent = None
        if material_id:
            if reading_store is None:
                raise HTTPException(status_code=404, detail="Transcript material not found.")
            parent = await asyncio.to_thread(transcript_parent, reading_store, material_id)
        initial_prompt = (
            await asyncio.to_thread(
                build_workspace_hotword_prompt,
                reading_store=reading_store,
                catalog=service.catalog,
                workspace_id=workspace_id,
            )
            if workspace_id
            else ""
        )
        result = await transcribe_wav_bytes(
            raw,
            filename=file.filename or "lecture_chunk.wav",
            content_type=file.content_type or "audio/wav",
            start_seconds=start_seconds,
            language=language,
            initial_prompt=initial_prompt,
        )
        if (
            material_id
            and result.get("ok")
            and result.get("segments")
            and reading_store is not None
        ):
            import hashlib

            digest = await asyncio.to_thread(hashlib.sha256, raw)
            await asyncio.to_thread(
                append_material_cues,
                reading_store,
                material_id,
                result["segments"],
                parent=parent,
                chunk_key=f"wav:{round(start_seconds * 1000)}:{digest.hexdigest()}",
                stitch=True,
            )
        return result
    except HTTPException:
        raise
    except Exception as exc:
        if getattr(exc, "code", "") == "memory_critical":
            raise HTTPException(
                status_code=503,
                detail="memory_critical",
                headers={"Retry-After": "15"},
            ) from exc
        raise reading_mod._http_error(exc) from exc


@router.get("/browser-diagnostics", response_model=BrowserDiagnosticsResponse)
async def browser_diagnostics(
    refresh: bool = Query(default=True), target_url: str = Query(default="", max_length=2048)
) -> BrowserDiagnosticsResponse:
    """Run an end-to-end Learning Browser connectivity diagnostic without exposing secrets."""
    from deeptutor.api.local_origin_guard import get_lan_companion_device
    from deeptutor.multi_user.context import get_current_user
    from deeptutor.services.browser_connection import diagnose_browser_connection

    if get_lan_companion_device() is not None or not get_current_user().is_admin:
        raise HTTPException(
            status_code=403, detail="Host network diagnostics require administrator privileges."
        )
    reading_mod = _reading()
    try:
        reading_mod.assert_learning_material("", upload=True)
        return await diagnose_browser_connection(refresh=refresh, target_url=target_url)
    except PermissionError as exc:
        raise reading_mod._http_error(exc) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="browser_diagnostics_failed") from exc


@router.post("/browser-repair", response_model=BrowserRepairResponse)
async def browser_repair(payload: BrowserRepairRequest | None = None) -> BrowserRepairResponse:
    """Execute 1-click Learning Browser self-repair and return updated diagnostics."""
    from deeptutor.api.local_origin_guard import get_lan_companion_device
    from deeptutor.multi_user.context import get_current_user
    from deeptutor.services.browser_connection import repair_browser_connection

    reading_mod = _reading()
    if get_lan_companion_device() is not None or not get_current_user().is_admin:
        raise HTTPException(
            status_code=403, detail="Network configuration is managed by an administrator."
        )
    try:
        reading_mod.assert_learning_material("", upload=True)
        req = payload or BrowserRepairRequest()
        return await repair_browser_connection(
            strategy=req.strategy,
            target_url=req.target_url,
            local_port=req.local_port,
        )
    except PermissionError as exc:
        raise reading_mod._http_error(exc) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail="browser_repair_failed") from exc
