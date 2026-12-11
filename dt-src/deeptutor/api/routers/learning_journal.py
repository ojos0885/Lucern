"""Read & CRUD view of the workspace's conversational learning journal (R73 P2-1)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from deeptutor.api.contracts.responses import learning as learning_responses
from deeptutor.services.learning_journal import get_learning_journal_store

router = APIRouter()


class MissionUpdateRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=200)
    why: str = Field(default="", max_length=800)
    level: str = Field(default="", max_length=40)


class SessionNoteUpdateRequest(BaseModel):
    summary: str = Field(default="", max_length=800)
    next_focus: str = Field(default="", max_length=400)


class JournalRecordCreateRequest(BaseModel):
    title: str = Field(default="", max_length=120)
    insight: str = Field(min_length=1, max_length=800)


class JournalRecordPatchRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    insight: str | None = Field(default=None, max_length=800)


@router.get(
    "", response_model=learning_responses.OverviewResponse, response_model_exclude_unset=True
)
def overview():
    try:
        return get_learning_journal_store().overview()
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=409,
            detail="Learning journal could not be read. Its original file has been preserved.",
        ) from exc


@router.put(
    "/mission",
    response_model=learning_responses.UpdateMissionResponse,
    response_model_exclude_unset=True,
)
def update_mission(payload: MissionUpdateRequest):
    store = get_learning_journal_store()
    res = store.set_mission(topic=payload.topic, why=payload.why, level=payload.level, manual=True)
    if not res.accepted:
        raise HTTPException(status_code=400, detail=res.message)
    return store.overview()


@router.delete(
    "/mission",
    response_model=learning_responses.DeleteMissionResponse,
    response_model_exclude_unset=True,
)
def delete_mission():
    store = get_learning_journal_store()
    store.clear_mission()
    return store.overview()


@router.put(
    "/last-session",
    response_model=learning_responses.UpdateLastSessionResponse,
    response_model_exclude_unset=True,
)
def update_last_session(payload: SessionNoteUpdateRequest):
    store = get_learning_journal_store()
    res = store.note_session(summary=payload.summary, next_focus=payload.next_focus, manual=True)
    if not res.accepted:
        raise HTTPException(status_code=400, detail=res.message)
    return store.overview()


@router.delete(
    "/last-session",
    response_model=learning_responses.DeleteLastSessionResponse,
    response_model_exclude_unset=True,
)
def delete_last_session():
    store = get_learning_journal_store()
    store.clear_last_session()
    return store.overview()


@router.post(
    "/records",
    response_model=learning_responses.CreateRecordResponse,
    response_model_exclude_unset=True,
)
def create_record(payload: JournalRecordCreateRequest):
    store = get_learning_journal_store()
    res = store.add_record(title=payload.title, insight=payload.insight, manual=True)
    if not res.accepted:
        raise HTTPException(status_code=400, detail=res.message)
    return {"record_id": res.record_id, "overview": store.overview()}


@router.patch(
    "/records/{record_id}",
    response_model=learning_responses.PatchRecordResponse,
    response_model_exclude_unset=True,
)
def patch_record(record_id: str, payload: JournalRecordPatchRequest):
    store = get_learning_journal_store()
    res = store.update_record(record_id, title=payload.title, insight=payload.insight)
    if not res.accepted:
        status_code = 404 if "not found" in res.message.lower() else 400
        raise HTTPException(status_code=status_code, detail=res.message)
    return {"record_id": res.record_id, "overview": store.overview()}


@router.delete(
    "/records/{record_id}",
    response_model=learning_responses.RemoveRecordResponse,
    response_model_exclude_unset=True,
)
def remove_record(record_id: str):
    store = get_learning_journal_store()
    res = store.delete_record(record_id)
    if not res.accepted:
        raise HTTPException(status_code=404, detail=res.message)
    return {"deleted": record_id, "overview": store.overview()}
