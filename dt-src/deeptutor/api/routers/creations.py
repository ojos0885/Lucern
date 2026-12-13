"""Create mode review API: read and approve a Skill/Persona draft.

Drafts are produced by the chat loop's ``propose_creation`` tool
(:mod:`deeptutor.capabilities.creator`); this router is the only place a
draft is turned into a real Skill or Persona, through the owning
``CreationKind.publish`` (``SkillService`` / ``PersonaService``), exactly
like one authored on the Skills/Personas pages. Modelled on the Partner
draft routes in ``deeptutor/api/routers/partners.py``.

Mounted at ``/api/creations`` via ``deeptutor/modules/manifests/server.json``,
next to the Skills and Personas routers.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any
from weakref import WeakValueDictionary

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from deeptutor.api.contracts.responses import workspace as workspace_responses
from deeptutor.multi_user.context import get_current_user
from deeptutor.services.creations import CreationDraftStore, get_creation_kind
from deeptutor.services.creations.drafts import object_locks
from deeptutor.services.creations.kinds import CreationKind

router = APIRouter()

# Coalesce local waiters without tying up worker threads. The store also locks
# the draft across loops and processes, including after an HTTP disconnect.
_approve_locks: WeakValueDictionary[tuple, asyncio.Lock] = WeakValueDictionary()
_approve_locks_mutex = threading.Lock()


def _get_approve_lock(draft_id: str) -> asyncio.Lock:
    key = (asyncio.get_running_loop(), get_current_user().id, draft_id)
    with _approve_locks_mutex:
        return _approve_locks.setdefault(key, asyncio.Lock())


class ApproveCreationRequest(BaseModel):
    """Editable fields accepted by the explicit draft-approval step."""

    name: str | None = None
    description: str | None = None
    content: str | None = None
    tags: list[str] | None = None


def _classify(draft: Any, kind: CreationKind, name: str) -> str:
    """``create`` | ``update`` | ``conflict`` | ``done`` for ``name``."""
    if draft.status == "created":
        return "done"
    if not kind.name_in_use(name):
        return "create"
    store = CreationDraftStore()
    if store.owns_target(draft) or store.created_by_session(draft.session_id, kind.key, name):
        return "update"
    return "conflict"


def _load_draft(draft_id: str) -> tuple[Any, CreationKind]:
    try:
        draft = CreationDraftStore().get(draft_id)
    except ValueError:
        draft = None
    if draft is None:
        raise HTTPException(status_code=404, detail="Creation draft not found")
    kind = get_creation_kind(draft.kind)
    if kind is None:
        # The kind this draft was authored under is no longer registered.
        raise HTTPException(status_code=404, detail="Creation draft not found")
    return draft, kind


@router.get(
    "/drafts/{draft_id}",
    response_model=workspace_responses.GetCreationDraftResponse,
    response_model_exclude_unset=True,
)
def get_creation_draft(draft_id: str) -> dict[str, Any]:
    draft, kind = _load_draft(draft_id)
    return {"draft": draft.to_dict(), "approval": _classify(draft, kind, draft.name)}


@router.post(
    "/drafts/{draft_id}/approve",
    response_model=workspace_responses.ApproveCreationDraftResponse,
    response_model_exclude_unset=True,
)
async def approve_creation_draft(draft_id: str, payload: ApproveCreationRequest) -> dict[str, Any]:
    async with _get_approve_lock(draft_id):
        return await asyncio.to_thread(_approve_creation_draft, draft_id, payload)


def _approve_creation_draft(draft_id: str, payload: ApproveCreationRequest) -> dict[str, Any]:
    store = CreationDraftStore()
    try:
        lock = store.approval_lock(draft_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Creation draft not found") from None
    with lock:
        draft, kind = _load_draft(draft_id)
        return _publish_or_confirm(store, draft, kind, payload)


def _publish_or_confirm(
    store: CreationDraftStore,
    draft: Any,
    kind: CreationKind,
    payload: ApproveCreationRequest,
) -> dict[str, Any]:
    if draft.status == "created":
        return {
            "draft": draft.to_dict(),
            "saved_name": draft.created_name,
            "replaced": draft.replaced,
            "already_created": True,
            "href": kind.href,
        }

    edits = payload.model_dump(exclude_none=True)
    fields = {
        "name": edits.get("name", draft.name),
        "description": edits.get("description", draft.description),
        "content": edits.get("content", draft.content),
        "tags": edits.get("tags", draft.tags),
        # References are not editable through Approve; only re-validated.
        "references": [dict(reference) for reference in draft.references],
    }
    try:
        normalized = kind.normalize(fields)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    name = normalized["name"]
    if name != draft.name and store.owns_target(draft):
        raise HTTPException(status_code=409, detail="Confirm the existing publication first.")
    draft.name = name
    draft.description = normalized["description"]
    draft.content = normalized["content"]
    draft.tags = normalized.get("tags") or []
    draft.references = normalized.get("references") or []

    with object_locks(store.target(draft).parent):
        replace = kind.name_in_use(name)
        published = replace and store.owns_target(draft)
        if published:
            replace = draft.publication["replace"]
            saved_name = name
        else:
            if replace and not store.created_by_session(draft.session_id, kind.key, name):
                raise HTTPException(
                    status_code=409,
                    detail=f"A {kind.label.lower()} named “{name}” already exists. Rename the draft.",
                )
            try:
                with store.preparing(draft, replace=replace):
                    saved_name = kind.publish(draft, replace=replace)
            except Exception as exc:  # noqa: BLE001 - mapped to HTTP status below
                mapped = _map_publish_error(exc)
                if mapped is not None:
                    raise mapped from exc
                raise

        store.mark_created(draft, created_name=saved_name, replaced=replace)
    return {
        "draft": draft.to_dict(),
        "saved_name": saved_name,
        "replaced": replace,
        "already_created": published,
        "href": kind.href,
    }


def _map_publish_error(exc: Exception) -> HTTPException | None:
    """Known Skill/Persona service errors to HTTP status; ``None`` to re-raise."""
    from deeptutor.services.persona import PersonaExistsError, PersonaNotFoundError
    from deeptutor.services.skill.service import (
        SkillExistsError,
        SkillImportError,
        SkillNotFoundError,
        SkillReadOnlyError,
    )

    if isinstance(exc, (SkillExistsError, PersonaExistsError)):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(
        exc,
        (
            SkillImportError,
            SkillNotFoundError,
            SkillReadOnlyError,
            PersonaNotFoundError,
            ValueError,
        ),
    ):
        return HTTPException(status_code=400, detail=str(exc))
    return None


__all__ = ["router"]
