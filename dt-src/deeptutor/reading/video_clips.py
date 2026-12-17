"""Save a revision-bound video excerpt in the existing board or review deck."""

from __future__ import annotations

import hashlib
import json
from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel

from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict
from deeptutor.reading.video_citations import source_path
from deeptutor.services.workspace.context import workspace_url


class ClipSource(BaseModel):
    material_id: str
    revision: int
    first_locator: int
    last_locator: int
    start_seconds: float
    end_seconds: float | None
    end_source: Literal["caption", "next_cue", "duration", "unknown"]
    href: str


class ClipReview(BaseModel):
    page_id: str
    card_id: str
    status: Literal["saved", "due", "scheduled"]
    reviewed_at: float | None
    due_at: float | None
    href: str | None = None


class ClipBoard(BaseModel):
    card_id: str
    status: Literal["todo", "doing", "done"]
    archived: bool
    href: str | None = None


class ClipDestinations(BaseModel):
    source: ClipSource
    review: ClipReview | None
    board: ClipBoard | None


def _identity(scope, material, revision=None, first=None, last=None):
    fields = ["video-review", scope, material, revision, first, last]
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()[:32]


def _flashcard(storage, deck_id, block_id):
    from deeptutor.notes.review import page_cards, review_schedule

    doc = storage.load_document(deck_id)
    if doc is None:
        return None
    card = next((item for item in page_cards(doc) if item["block_id"] == block_id), None)
    if card is None:
        return None
    schedule = review_schedule(storage, deck_id, card["card_id"])
    href = workspace_url(f"/co-writer/{quote(deck_id, safe='')}#{quote(block_id, safe='')}")
    return ClipReview(page_id=deck_id, card_id=card["card_id"], href=href, **schedule)


def _save_review(storage, deck_key, block_id, title, source, excerpt):
    from deeptutor.notes.blocks import walk_blocks
    from deeptutor.notes.doc_store import RevisionConflict
    from deeptutor.notes.review import page_cards
    from deeptutor.reading.ingestion import _clock

    time_capsule = _clock(source.start_seconds)
    block = {
        "id": block_id,
        "type": "learning",
        "props": {
            "kind": "flashcards",
            "title": title,
            "sourceUrl": source.href,
            "data": json.dumps(
                {
                    "cards": [
                        {
                            "front": f"回想《{title}》这一片段的核心内容：讲者说明了什么？",
                            "back": excerpt,
                            "time_capsule": time_capsule,
                            "timestamp_seconds": source.start_seconds,
                        }
                    ]
                },
                ensure_ascii=False,
            ),
        },
    }
    # A video has one editable deck. Concurrent additions to different blocks
    # merge with the latest document without discarding the learner's edits.
    for _ in range(8):
        doc = storage.create_document(
            title=f"视频复习 · {title}"[:200], blocks=[block], creation_key=deck_key
        )
        if any(existing.get("id") == block_id for existing in walk_blocks(doc.blocks)):
            if any(card["block_id"] == block_id for card in page_cards(doc)):
                return
            raise ReadingUpgradeConflict("The saved block was edited and no longer contains a flashcard.")
        if doc.blocks is None:
            raise ReadingUpgradeConflict("The review deck was converted to plain text.")
        try:
            saved = storage.update_document(
                doc.id, blocks=[*doc.blocks, block], expected_revision=doc.revision
            )
        except RevisionConflict:
            continue
        if saved is not None:
            return
    raise ReadingUpgradeConflict("The review deck changed while saving. Retry this clip.")


def clip_destinations(material_id, revision, first, last, workspace_id, target=None):
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.notes.doc_store import document_id_for_key, get_co_writer_storage
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.reading.media_jobs import MediaJobService
    from deeptutor.reading.subtitle_timing import transcript_range
    from deeptutor.reading.video_study import check_revision
    from deeptutor.services.workspace.context import current_workspace_id

    assert_learning_material(material_id)
    catalog, store = ReadingCatalogStore(), ReadingStore()
    group = catalog.get_workspace(workspace_id)
    material = (
        next((t.material for t in group.tabs if t.material.material_id == material_id), None)
        if group
        else None
    )
    if material is None:
        from deeptutor.reading.models import MaterialNotFound

        raise MaterialNotFound("This video is unavailable in the selected collection")
    scope = current_workspace_id() or ""
    block_id = _identity(scope, material_id, revision, first, last)
    deck_key = "video-review:" + _identity(scope, material_id)
    notes = get_co_writer_storage()
    # A transcript correction cannot interleave between reading the excerpt and
    # saving it. Board and review are independent user actions.
    with store._locked(material_id):
        manifest = store.manifest(material_id)
        check_revision(manifest, revision)
        if (
            manifest.render_mode not in {"audio", "video"}
            or manifest.unit != "segment"
            or manifest.extractor in {"media-pending", "media-no-transcript", "youtube-no-captions"}
            or not 1 <= first <= last <= manifest.unit_count
        ):
            raise ReadingError("Select a range in the available timed subtitles")
        timing, _, _ = transcript_range(
            store,
            material,
            manifest,
            first,
            last,
            first,
            MediaJobService(store).directory(material_id),
        )
        if timing["start_seconds"] is None:
            raise ReadingError("This subtitle has no playback time")
        path = source_path(workspace_id, "", material_id, revision, scope)
        at = f"{timing['start_seconds']:.3f}".rstrip("0").rstrip(".")
        source = ClipSource(
            material_id=material_id,
            revision=revision,
            **timing,
            href=f"{path}&at={at}&cue={first}",
        )
        if target == "review":
            rows, truncated = store.read_units(material_id, range(first, last + 1), max_chars=1800)
            excerpt = "\n".join(text for _, text in rows).strip()
            if not excerpt:
                raise ReadingError("The selected subtitles have no readable text")
            _save_review(
                notes,
                deck_key,
                block_id,
                material.title,
                source,
                excerpt + ("…" if truncated else ""),
            )
        elif target == "board":
            raise ReadingError("Task board has been moved to branch side/exam-rails-and-gamification.")
    return ClipDestinations(
        source=source,
        review=_flashcard(notes, document_id_for_key(deck_key), block_id),
        board=None,
    )
