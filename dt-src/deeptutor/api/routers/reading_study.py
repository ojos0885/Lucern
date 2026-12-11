"""Chapter goals, confirmed checkpoints and exact-session resumption. No LLM calls."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from deeptutor.api.contracts.responses import library as library_responses
from deeptutor.multi_user.learning_access import assert_learning_material
from deeptutor.reading import ReadingStore
from deeptutor.reading.chapter_study import ChapterCheckpoint, ChapterStudyStore, chapter_study_id
from deeptutor.reading.models import MaterialNotFound, ReadingUpgradeConflict
from deeptutor.services.session import get_session_store, get_sqlite_session_store

from .reading import _http_error

router = APIRouter()


async def _validate(study: dict[str, Any], *, current_revision: bool = True) -> None:
    assert_learning_material(study["material_id"])
    catalog = ChapterStudyStore()
    owner = catalog.session_material(study["session_id"])
    workspace = catalog.get_workspace(study["workspace_id"])
    if not owner or owner[0] != study["workspace_id"] or workspace is None:
        raise MaterialNotFound("Chapter session no longer belongs to this collection")
    if study["material_id"] not in {tab.material.material_id for tab in workspace.tabs}:
        raise MaterialNotFound("Chapter material no longer belongs to this collection")
    if await get_session_store().get_session(study["session_id"]) is None:
        raise MaterialNotFound("Chapter session no longer exists")
    manifest = ReadingStore(catalog.root).manifest(study["material_id"])
    if current_revision and manifest.revision != study["material_revision"]:
        raise ReadingUpgradeConflict("The textbook version changed. Start a new chapter plan for this version.")
    if current_revision and not 1 <= study["page_from"] <= study["resume_locator"] <= study["page_to"] <= manifest.unit_count:
        raise ReadingUpgradeConflict("Chapter range is outside the current material")


@router.get(
    "/studies",
    response_model=library_responses.ListChapterStudiesResponse,
    response_model_exclude_unset=True,
)
async def list_chapter_studies(
    session_id: str = Query(default="", max_length=128), all_workspaces: bool = False
) -> dict[str, Any]:
    try:
        if all_workspaces:
            from deeptutor.multi_user.learning_access import learning_surface_allowed
            from deeptutor.services.workspace.navigation import read_workspace_indexes

            if not learning_surface_allowed("reading"):
                return {"studies": [], "unavailable_workspaces": []}

            async def read() -> list[dict[str, Any]]:
                return (await list_chapter_studies(session_id="", all_workspaces=False))["studies"]

            rows, unavailable = await read_workspace_indexes(read)
            rows.sort(key=lambda row: (-row["updated_at"], row["content_workspace_id"], row["study_id"]))
            return {"studies": rows[:30], "unavailable_workspaces": unavailable}
        result = []
        for study in ChapterStudyStore().list_studies(session_id):
            try:
                await _validate(study)
                result.append({**study, "resume_available": True})
            except ReadingUpgradeConflict:
                result.append({**study, "resume_available": False})
            except (MaterialNotFound, PermissionError):
                # Never reveal a study for a removed/inaccessible source.
                continue
        return {"studies": result}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.put(
    "/studies",
    response_model=library_responses.SaveChapterCheckpointResponse,
    response_model_exclude_unset=True,
)
async def save_chapter_checkpoint(payload: ChapterCheckpoint) -> dict[str, Any]:
    try:
        await _validate(payload.model_dump())
        return {"study": ChapterStudyStore().checkpoint(payload)}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/studies/lookup",
    response_model=library_responses.LookupChapterStudyResponse,
    response_model_exclude_unset=True,
)
async def lookup_chapter_study(
    workspace_id: str = Query(max_length=128), session_id: str = Query(max_length=128),
    material_id: str = Query(max_length=128), material_revision: int = Query(ge=1),
    page_from: int = Query(ge=1), page_to: int = Query(ge=1),
) -> dict[str, Any]:
    scope = dict(workspace_id=workspace_id, session_id=session_id, material_id=material_id,
                 material_revision=material_revision, page_from=page_from, page_to=page_to)
    try:
        await _validate({**scope, "resume_locator": page_from})
        try:
            study = ChapterStudyStore().get_study(chapter_study_id(**scope))
        except MaterialNotFound:
            study = None
        return {"study": study}
    except Exception as exc:
        raise _http_error(exc) from exc


@router.get(
    "/studies/{study_id}",
    response_model=library_responses.GetChapterStudyResponse,
    response_model_exclude_unset=True,
)
async def get_chapter_study(
    study_id: str, before_version: int = Query(default=2147483647, ge=1)
) -> dict[str, Any]:
    try:
        store = ChapterStudyStore()
        study = store.get_study(study_id)
        await _validate(study, current_revision=False)
        available = True
        try:
            await _validate(study)
        except ReadingUpgradeConflict:
            available = False
        entries = store.entries(study_id, before_version)
        # These are recorded answers, not the learner's goal checkboxes.
        session_store = get_sqlite_session_store()
        listing = await session_store.list_notebook_entries(
            session_ids=[study["session_id"]], material_id=study["material_id"], limit=200,
        )
        # The question bank is a mutable projection; source revisions live in
        # immutable assessment receipts. Positional question ids are reused
        # across turns, so always join the complete origin identity.
        def identity(row: dict[str, Any]) -> tuple[str, str, str, str]:
            return (row.get("origin_type") or "conversation", row.get("origin_ref") or row.get("session_id") or "",
                    row.get("turn_id") or "", row.get("question_id") or "")

        sources = {}
        for attempt in await session_store.list_assessment_attempts(study["session_id"]):
            context = attempt.get("visual_context") or {}
            source = context.get("reading_source") if isinstance(context, dict) else None
            if isinstance(source, dict) and source.get("material_id") == study["material_id"]:
                sources[identity(attempt)] = source
        questions = []
        for item in listing["items"]:
            source = sources.get(identity(item), {})
            locator = int(source.get("locator") or 0)
            if source.get("revision") != study["material_revision"] or not study["page_from"] <= locator <= study["page_to"]:
                continue
            questions.append({"entry_id": item["id"], "result": item.get("result", "ungraded"), "locator": locator})
        return {"study": {**study, "resume_available": available}, "entries": entries,
                "next_before_version": entries[-1]["version"] if len(entries) == 30 else None,
                "recorded_answers": questions, "answers_truncated": listing["total"] > 200}
    except Exception as exc:
        raise _http_error(exc) from exc
