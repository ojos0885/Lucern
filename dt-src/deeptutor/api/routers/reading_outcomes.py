"""Learning outputs: authenticated by the parent reading router's dependencies."""

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from deeptutor.api.contracts.media import WireResponse, media_response
from deeptutor.api.contracts.responses import library as library_responses
from deeptutor.multi_user.learning_access import (
    allowed_reading_extensions,
    assert_learning_material,
)
from deeptutor.reading import ReadingStore
from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict
from deeptutor.reading.outcomes import (
    OutcomeStore,
    cancel_comparison,
    comparison_markdown,
    digest,
    export_markdown,
    source_snapshot,
    start_comparison,
)

router = APIRouter(prefix="/outcomes")


class SourceSelection(BaseModel):
    material_id: str = Field(min_length=1, max_length=200)
    locator: int = Field(ge=1)
    revision: int = Field(ge=1)


class ComparisonRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=300)
    sources: list[SourceSelection] = Field(min_length=2, max_length=2)
    locale: str = Field(default="zh", max_length=20)
    retry_of: str = Field(default="", max_length=64)


class SaveRequest(BaseModel):
    kind: Literal["note", "card", "mistake", "comparison"] = "note"
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(default="", max_length=100000)
    prompt: str = Field(default="", max_length=4000)
    sources: list[SourceSelection] = Field(default_factory=list, max_length=2)
    job_id: str = Field(default="", max_length=64)
    confirmed: Literal[True]
    enqueue_fsrs: bool | None = None
    session_id: str = Field(default="", max_length=200)
    message_id: str = Field(default="", max_length=200)
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class EditRequest(BaseModel):
    revision: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=100000)
    prompt: str = Field(default="", max_length=4000)


def _authorized(row):
    for source in row.get("sources", []):
        _allow_material(source["material_id"])
    return row


def _allow_material(identity):
    try:
        assert_learning_material(identity)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc


def _store():
    return OutcomeStore(ReadingStore())


def _error(exc):
    if isinstance(exc, HTTPException):
        return exc
    return HTTPException(409 if isinstance(exc, ReadingUpgradeConflict) else 400, str(exc))


def _public_job(row):
    return {
        k: v for k, v in row.items() if k not in {"pid", "process_started_at", "base_signature"}
    }


@router.get(
    "",
    response_model=library_responses.ListOutputsResponse,
    response_model_exclude_unset=True,
    openapi_extra={"x-contract-surface": "browser"},
)
def list_outputs(
    path_id: str = "",
    kp_id: str = "",
    include_body: bool = False,
):
    clean_path = path_id.strip()
    clean_kp = kp_id.strip()
    result = []
    for row in _store().list():
        try:
            _authorized(row)
        except HTTPException:
            continue
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        if clean_path and str(meta.get("path_id") or "").strip() != clean_path:
            continue
        if clean_kp and str(meta.get("kp_id") or "").strip() != clean_kp:
            continue
        excluded = {"sources"} if include_body else {"body", "sources"}
        item = {k: v for k, v in row.items() if k not in excluded}
        item["metadata"] = meta
        item["source_count"] = len(row.get("sources", []))
        result.append(item)
    return result


@router.get("/comparisons")
def comparisons():
    result = []
    for row in _store().jobs():
        try:
            _authorized(row)
        except HTTPException:
            continue
        result.append(_public_job(row))
    return result


@router.post("/comparisons")
async def compare(payload: ComparisonRequest):
    from deeptutor.services.llm.config import get_llm_config

    store = _store()
    try:
        allowed = allowed_reading_extensions()
        if allowed is not None and "guided_learning" not in allowed:
            raise HTTPException(403, "This learning account cannot generate source comparisons.")
        if payload.sources[0] == payload.sources[1]:
            raise ReadingError("Choose two different source pages or sections.")
        for source in payload.sources:
            _allow_material(source.material_id)
        sources = await asyncio.to_thread(
            lambda: [source_snapshot(store.reading, s.model_dump()) for s in payload.sources]
        )
        cfg = get_llm_config()
        model = digest(
            {
                "provider": cfg.provider_name,
                "model": cfg.model,
                "url": cfg.effective_url,
                "reasoning": cfg.reasoning_effort,
            }
        )
        row, created = await asyncio.to_thread(
            store.create_job,
            payload.topic.strip(),
            sources,
            payload.locale,
            model,
            payload.retry_of,
        )
        if created:
            start_comparison(store, row)
        return _public_job(row)
    except (ReadingError, ValueError) as exc:
        raise _error(exc) from exc


@router.get("/comparisons/{identity}")
def comparison(identity: str):
    try:
        return _public_job(_authorized(_store().job(identity)))
    except ReadingError as exc:
        raise _error(exc) from exc


@router.post("/comparisons/{identity}/cancel")
async def cancel(identity: str):
    store = _store()
    try:
        _authorized(await asyncio.to_thread(store.job, identity))
        return _public_job(await cancel_comparison(store, identity))
    except ReadingError as exc:
        raise _error(exc) from exc


@router.get(
    "/from-session/{session_id}",
    response_model=library_responses.AnswerDraftResponse,
    response_model_exclude_unset=True,
)
async def answer_draft(session_id: str):
    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    sessions = get_sqlite_session_store()
    session = await sessions.get_session(session_id)
    if not session:
        raise HTTPException(404, "Conversation not found.")
    if session.get("active_turn_id"):
        raise HTTPException(409, "Wait for the current answer to finish before saving it.")
    messages = await sessions.get_messages(session_id)
    for message in reversed(messages):
        if message.get("role") == "assistant" and str(message.get("content") or "").strip():
            return {
                "title": session.get("title") or "",
                "body": str(message["content"]),
                "session_id": session_id,
                "message_id": str(message.get("id", "")),
            }
    raise HTTPException(404, "No completed answer found.")


async def _sync_outcome_to_fsrs(
    saved: dict[str, Any],
    *,
    explicit_opt_in: bool = False,
) -> bool:
    """R73 P4-2: Idempotently capture 'card' / 'mistake' outcomes into FSRS notebook_entries."""
    if not isinstance(saved, dict) or saved.get("kind") not in {"card", "mistake"}:
        return False
    outcome_id = str(saved.get("id") or "").strip()
    question = str(saved.get("prompt") or saved.get("title") or "").strip()
    answer = str(saved.get("body") or "").strip()
    if not outcome_id or not question or not answer:
        return False
    sources = saved.get("sources") or []
    first_src = sources[0] if isinstance(sources, list) and sources and isinstance(sources[0], dict) else {}
    material_id = str(first_src.get("material_id") or "")

    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    if not enforce_paper_fsrs_guard(
        material_id,
        explicit_opt_in=explicit_opt_in,
        source="reading_outcomes",
    ).allowed:
        return False

    from deeptutor.services.session.sqlite_store import get_sqlite_session_store

    item = {
        "origin_type": "document_analysis",
        "origin_ref": f"outcome:{outcome_id}",
        "turn_id": "",
        "question_id": f"outcome:{outcome_id}",
        "question": question[:4000],
        "question_type": "short_answer",
        "correct_answer": answer[:4000],
        "explanation": answer[:8000],
        "source": "immersive_reading",
        "material_id": material_id,
        "material_title": str(first_src.get("title") or saved.get("title") or ""),
        "section_id": str(first_src.get("locator") or ""),
        "section_title": str(saved.get("title") or ""),
        "assessment_type": "review",
        "result": "incorrect",
        "is_correct": False,
        "suppress_fsrs": 0,
    }
    try:
        count = await get_sqlite_session_store().upsert_notebook_entries(None, [item])
        return count > 0
    except Exception:  # noqa: BLE001
        return False


@router.post(
    "",
    response_model=library_responses.SaveOutputResponse,
    response_model_exclude_unset=True,
    openapi_extra={"x-contract-surface": "browser"},
)
async def save_output(payload: SaveRequest):
    store = _store()
    try:
        if not payload.title.strip():
            raise ReadingError("Enter a title.")
        if payload.kind in {"card", "mistake"} and not payload.prompt.strip():
            raise ReadingError("Enter a recall question or describe the mistake.")
        origin = {}
        if payload.session_id:
            draft = await answer_draft(payload.session_id)
            if payload.message_id != draft["message_id"]:
                raise ReadingUpgradeConflict("The answer changed. Open the latest answer again.")
            origin = {"session_id": payload.session_id, "message_id": payload.message_id}
        for source in payload.sources:
            _allow_material(source.material_id)
        if payload.job_id:
            job = _authorized(await asyncio.to_thread(store.job, payload.job_id))
            if job["state"] != "completed":
                raise ReadingError("The comparison is not ready.")
            body, sources = comparison_markdown(job), job["sources"]
            origin = {"comparison_id": job["id"], "operation_id": job["operation_id"]}
        else:
            sources = await asyncio.to_thread(
                lambda: [source_snapshot(store.reading, s.model_dump()) for s in payload.sources]
            )
            body = payload.body.strip()
        if not body:
            raise ReadingError("Enter the reviewed explanation.")
        saved = await asyncio.to_thread(
            store.save,
            {
                "kind": payload.kind,
                "title": payload.title.strip(),
                "body": body,
                "prompt": payload.prompt.strip(),
                "sources": sources,
                "origin": origin,
                "template": "reviewed-output-v1",
                "confirmed": True,
                "metadata": dict(payload.metadata or {}),
            },
        )
        if saved.get("kind") in {"card", "mistake"}:
            if payload.enqueue_fsrs is False:
                fsrs_synced = False
            else:
                fsrs_synced = await _sync_outcome_to_fsrs(
                    saved,
                    explicit_opt_in=bool(payload.enqueue_fsrs),
                )
            saved = {**saved, "fsrs_synced": fsrs_synced}
        return saved
    except ReadingError as exc:
        raise _error(exc) from exc


@router.post(
    "/{identity}/to-fsrs",
    response_model=library_responses.SendOutputToFsrsResponse,
    response_model_exclude_unset=True,
)
async def send_output_to_fsrs(identity: str):
    """R73 P4-2: Idempotently push an existing card/mistake outcome into the FSRS queue."""
    try:
        row = _authorized(await asyncio.to_thread(_store().get, identity))
        if row.get("kind") not in {"card", "mistake"}:
            raise ReadingError("Only recall cards and mistake notes can enter FSRS review.")
        synced = await _sync_outcome_to_fsrs(row, explicit_opt_in=True)
        return {"ok": synced, "outcome_id": row["id"]}
    except ReadingError as exc:
        raise _error(exc) from exc


@router.get("/{identity}/versions")
def versions(identity: str):
    try:
        store = _store()
        _authorized(store.get(identity))
        return [
            {"revision": r["revision"], "title": r["title"], "updated_at": r["updated_at"]}
            for r in store.versions(identity)
        ]
    except ReadingError as exc:
        raise _error(exc) from exc


@router.post("/{identity}/restore/{revision}")
def restore(identity: str, revision: int):
    try:
        store = _store()
        _authorized(store.get(identity, revision))
        return store.restore(identity, revision)
    except ReadingError as exc:
        raise _error(exc) from exc


@router.get(
    "/{identity}/export", response_class=WireResponse, responses=media_response("text/markdown")
)
def export(identity: str):
    try:
        row = _authorized(_store().get(identity))
        return Response(
            export_markdown(row),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="learning-{row["id"]}.md"'},
        )
    except ReadingError as exc:
        raise _error(exc) from exc


@router.get("/{identity}")
def get_output(identity: str):
    try:
        return _authorized(_store().get(identity))
    except ReadingError as exc:
        raise _error(exc) from exc


@router.put("/{identity}")
def edit_output(identity: str, payload: EditRequest):
    try:
        store = _store()
        row = _authorized(store.get(identity))
        if not payload.title.strip() or not payload.body.strip():
            raise ReadingError("Title and explanation cannot be empty.")
        if row["kind"] in {"card", "mistake"} and not payload.prompt.strip():
            raise ReadingError("Enter a recall question or describe the mistake.")
        return store.edit(
            identity,
            payload.revision,
            title=payload.title.strip(),
            body=payload.body.strip(),
            prompt=payload.prompt.strip(),
        )
    except ReadingError as exc:
        raise _error(exc) from exc
