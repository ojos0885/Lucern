"""A learner-facing result rebuilt from the original turn and its verified reads."""

from __future__ import annotations

import asyncio
import re
from typing import Literal

from pydantic import BaseModel, Field

from deeptutor.reading.models import MaterialNotFound
from deeptutor.reading.video_citations import cited_times, link_article, source_path
from deeptutor.reading.video_study import requested_kind


class VideoResultCitation(BaseModel):
    seconds: int = Field(ge=0)
    locator: int = Field(ge=1)
    href: str


class VideoResultCoverage(BaseModel):
    complete_segments: int
    total_segments: int | None
    partial_segments: list[int]
    status: Literal["complete", "partial", "unknown"]


class VideoStudyResult(BaseModel):
    turn_id: str
    session_id: str
    workspace_id: str
    material_id: str
    revision: int
    current_revision: int
    task: Literal["points", "article"]
    status: Literal["queued", "running", "waiting_input", "completed", "failed", "cancelled"]
    answer: str
    article_id: str | None
    coverage: VideoResultCoverage
    citations: list[VideoResultCitation]


def _collection_revision(workspace, session_id, material_id):
    from deeptutor.reading import ReadingCatalogStore, ReadingStore

    catalog = ReadingCatalogStore()
    owner = catalog.session_material(session_id)
    group = catalog.get_workspace(workspace)
    if (
        (owner and owner[0] != workspace)
        or not group
        or not any(tab.material.material_id == material_id for tab in group.tabs)
    ):
        raise MaterialNotFound("Video study result not found in this collection")
    return ReadingStore().manifest(material_id).revision


async def _request_snapshot(store, session_id, turn_id):
    get_snapshot = getattr(store, "get_turn_request_snapshot", None)
    if callable(get_snapshot):
        return await get_snapshot(session_id, turn_id)
    # Older session stores expose the same durable receipt through messages.
    matches = []
    for row in await store.get_messages(session_id):
        meta = row.get("metadata") or {}
        if row.get("role") == "user" and meta.get("turn_id") == turn_id:
            matches.append(meta.get("request_snapshot") or meta.get("requestSnapshot"))
    return matches[0] if len(matches) == 1 else None


def project_result(events, *, turn, snapshot, current_revision, scope, load_article):
    from deeptutor.core.stream import StreamEvent, StreamEventType
    from deeptutor.services.llm.utils import clean_thinking_tags
    from deeptutor.services.session._turn_runtime_shared import _should_capture_assistant_content

    workspace = snapshot["readingWorkspaceId"]
    material = snapshot["readingMaterialId"]
    revision = snapshot.get("readingMaterialRevision")
    kind = requested_kind(snapshot.get("config"))
    if not kind or type(revision) is not int or revision < 1:
        raise MaterialNotFound("Video study result has no original source revision")
    path = source_path(workspace, turn["session_id"], material, revision, scope)
    times, complete, partial = {}, set(), set()
    total, note_id = None, None
    final_chunks = []
    for event in events:
        meta = event.get("metadata") or {}
        event_type = event.get("type")
        if event_type == "content":
            if _should_capture_assistant_content(
                StreamEvent(type=StreamEventType.CONTENT, metadata=meta)
            ):
                final_chunks.append(event.get("content") or "")
            continue
        if event_type not in {"tool_call", "tool_result"}:
            continue
        final_chunks.clear()
        if event_type != "tool_result":
            continue
        data = meta.get("tool_metadata") or {}
        if meta.get("tool") == "write_note" and kind == "article":
            candidate = data.get("video_article_id")
            if isinstance(candidate, str) and re.fullmatch(r"[0-9a-f]{12}|[0-9a-f]{32}", candidate):
                note_id = candidate
        if (
            meta.get("tool") != "read_material"
            or data.get("material_id") != material
            or data.get("material_revision") != revision
            or data.get("video_path") != path
        ):
            continue
        locators = {value for value in data.get("locators", ()) if type(value) is int and value > 0}
        unfinished = data.get("partial_locator")
        if unfinished in locators:
            partial.add(unfinished)
            locators.remove(unfinished)
        complete.update(locators)
        count = data.get("video_total_segments")
        if type(count) is int and count > 0:
            total = count
        times.update(data.get("video_times") or {})
    partial.difference_update(complete)
    coverage = VideoResultCoverage(
        complete_segments=len(complete),
        total_segments=total,
        partial_segments=sorted(partial),
        status="unknown"
        if total is None
        else "complete"
        if len(complete) == total and not partial
        else "partial",
    )
    answer, article_id, citations = "", None, []
    if turn["status"] == "completed":
        answer = "".join(final_chunks)
        if note_id:
            article = load_article(note_id)
            if article is not None:
                answer, article_id = article.content, article.id
        proof = {"path": path, "times": times}
        answer = link_article(clean_thinking_tags(answer).strip(), proof)
        citations = [
            VideoResultCitation(
                seconds=seconds, locator=locator, href=f"{path}&at={seconds}&cue={locator}"
            )
            for seconds, locator in cited_times(answer, proof)
        ]
    return VideoStudyResult(
        turn_id=turn["id"],
        session_id=turn["session_id"],
        workspace_id=workspace,
        material_id=material,
        revision=revision,
        current_revision=current_revision,
        task=kind,
        status=turn["status"],
        answer=answer,
        coverage=coverage,
        article_id=article_id,
        citations=citations,
    )


async def get_video_result(material_id, turn_id):
    from deeptutor.notes.doc_store import get_co_writer_storage
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.services.session import get_session_store
    from deeptutor.services.workspace.context import current_workspace_id

    assert_learning_material(material_id)
    store = get_session_store()
    turn = await store.get_turn(turn_id)
    if turn is None or await store.get_session(turn["session_id"]) is None:
        raise MaterialNotFound("Video study result not found")
    events = await store.get_turn_events(turn_id)
    admission = next(
        (
            event
            for event in events
            if event.get("type") == "session" and event.get("source") == "turn_runtime"
        ),
        {},
    )
    snapshot = (admission.get("metadata") or {}).get("video_study_source")
    if snapshot is None:
        snapshot = await _request_snapshot(store, turn["session_id"], turn_id)
    if (
        not isinstance(snapshot, dict)
        or snapshot.get("readingMaterialId") != material_id
        or not snapshot.get("readingWorkspaceId")
        or not requested_kind(snapshot.get("config"))
    ):
        raise MaterialNotFound("Video study result not found for this source")
    revision = await asyncio.to_thread(
        _collection_revision, snapshot["readingWorkspaceId"], turn["session_id"], material_id
    )
    return await asyncio.to_thread(
        project_result,
        events,
        turn=turn,
        snapshot=snapshot,
        current_revision=revision,
        scope=current_workspace_id(),
        load_article=lambda note_id: get_co_writer_storage().load_document(note_id),
    )
