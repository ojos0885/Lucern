"""Text-only corrections for revisioned video/audio transcripts."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .catalog_store import ReadingCatalogStore
from .models import MaterialManifest, MaterialNotFound, ReadingError, ReadingUpgradeConflict
from .subtitle_timing import cue_seconds, read_transcript_timing, transcript_source
from .transcript_index import cue_references, read_transcript


class SubtitleEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_revision: int = Field(ge=1, strict=True)
    text: str = Field(min_length=1, max_length=8192)


class SubtitleCueDetail(BaseModel):
    material_id: str
    revision: int
    locator: int
    text: str
    start_seconds: float
    end_seconds: float | None
    end_source: Literal["caption", "next_cue", "duration", "unknown"]
    transcript_source: Literal["local_whisper", "youtube_captions", "imported_captions", "material"]
    source: Literal[
        "local_whisper", "youtube_captions", "imported_captions", "material", "user_edit"
    ]
    previous_source: (
        Literal["local_whisper", "youtube_captions", "imported_captions", "material", "user_edit"]
        | None
    ) = None
    previous_text: str | None = None
    previous_revision: int | None = None
    edited_at: datetime | None = None


class SubtitleConflictDetail(BaseModel):
    code: Literal["subtitle_revision_changed", "transcription_in_progress", "material_busy"]
    current_revision: int | None
    locator: int


class SubtitleConflictResponse(BaseModel):
    detail: SubtitleConflictDetail


class SubtitleEditConflict(ReadingUpgradeConflict):
    def __init__(self, code: str, revision: int):
        super().__init__(code)
        self.code = code
        self.revision = revision


def _state(directory: Path, revision: int) -> dict:
    path = directory / "subtitle-review.json"
    try:
        record = json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}
    if record.get("revision") != revision:
        raise ReadingError("Invalid subtitle revision metadata")
    return record


def has_reviewed_cues(store, material_id, manifest):
    return bool(_state(store._dir(material_id), manifest.revision).get("cues"))


def _cue(store, material_id, locator, manifest, directory, review):
    if (
        manifest.render_mode not in {"audio", "video"}
        or manifest.source_type == "bilibili"
        or manifest.extractor.startswith("bilibili-")
    ):
        raise ReadingError("Choose a playable audio or video transcript")
    if not 1 <= locator <= manifest.unit_count:
        raise MaterialNotFound("Subtitle cue not found")
    source = transcript_source(manifest)
    refs = {
        ref.locator: ref
        for ref in cue_references(directory, (locator, locator + 1), manifest.unit_count)
    }
    start = cue_seconds(refs[locator]) if locator in refs else None
    if start is None or source == "unavailable":
        raise ReadingError("This material has no timed subtitle at this position")
    end = cue_seconds(refs[locator + 1]) if locator + 1 in refs else None
    end_source = "next_cue" if end is not None and end > start else "unknown"
    timing = (
        review.get("timing")
        if "timing" in review
        else read_transcript_timing(store, material_id, manifest, directory=directory)
    )
    segments = timing.get("segments", [])
    if locator <= len(segments):
        exact = segments[locator - 1].get("end")
        if isinstance(exact, (int, float)) and math.isfinite(exact) and start < exact:
            end, end_source = exact, "caption"
    if end_source == "unknown":
        end = None
        record = store._catalog_row(material_id)
        duration = (
            record["duration_seconds"]
            if record is not None and "duration_seconds" in record.keys()
            else 0
        )
        if locator == manifest.unit_count and duration and duration > start:
            end, end_source = float(duration), "duration"
    edit = review.get("cues", {}).get(str(locator), {})
    return SubtitleCueDetail(
        material_id=material_id,
        revision=manifest.revision,
        locator=locator,
        text=store.revision_unit_text(material_id, manifest.revision, locator),
        start_seconds=start,
        end_seconds=end,
        end_source=end_source,
        transcript_source=source,
        source="user_edit" if edit else source,
        **edit,
    )


def read_cue(store, material_id: str, locator: int, revision: int | None = None):
    with store._locked(material_id):
        manifest = store.manifest(material_id)
        directory = store._dir(material_id)
        if revision is not None and revision != manifest.revision:
            directory = directory / "revisions" / f"{revision:06d}"
            try:
                manifest = MaterialManifest.from_dict(
                    json.loads((directory / "manifest.json").read_bytes())
                )
            except FileNotFoundError as exc:
                raise MaterialNotFound("Subtitle revision not found") from exc
        return _cue(
            store, material_id, locator, manifest, directory, _state(directory, manifest.revision)
        )


def correct_cue(store, material_id: str, locator: int, base_revision: int, text: str):
    from .media_jobs import ACTIVE, MediaJobService

    text = text.strip().replace("\r\n", "\n").replace("\r", "\n")
    if not text or len(text) > 8192:
        raise ReadingError("Enter between 1 and 8192 characters of subtitle text")
    service = MediaJobService(store)
    with store._locked(material_id):
        manifest = store.manifest(material_id)
        if base_revision != manifest.revision:
            raise SubtitleEditConflict("subtitle_revision_changed", manifest.revision)
        aliases = {material_id}
        if (store.root / "_catalog.sqlite3").is_file():
            aliases.update(
                ReadingCatalogStore(store.root).material_ids_for_content(manifest.source_hash)
            )
        if any((job := service._current(alias)) and job["state"] in ACTIVE for alias in aliases):
            raise SubtitleEditConflict("transcription_in_progress", manifest.revision)
        directory = store._dir(material_id)
        review = _state(directory, base_revision)
        old = _cue(store, material_id, locator, manifest, directory, review)
        if text == old.text:
            return old

        index, _ = read_transcript(store, material_id)
        units = [row["text"] for row in index["segments"]]
        # The HTTP index is byte-limited; a tail cue can still be edited.
        units.extend(
            store._unit_file(directory, i, manifest=manifest).read_text("utf8")
            for i in range(len(units) + 1, manifest.unit_count + 1)
        )
        units[locator - 1] = text
        edit = {
            "previous_revision": base_revision,
            "previous_source": old.source,
            "previous_text": old.text,
            "edited_at": datetime.now(timezone.utc).isoformat(),
        }
        cues = {**review.get("cues", {}), str(locator): edit}
        timing = read_transcript_timing(store, material_id, manifest, directory=directory)
        if locator <= len(timing.get("segments", [])):
            timing["segments"][locator - 1]["text"] = text
        if timing:
            timing["revision"] = base_revision + 1
        store.ingest_units(
            material_id,
            filename=manifest.filename,
            title=manifest.title,
            mime=manifest.mime,
            unit=manifest.unit,
            units=units,
            extractor=manifest.extractor,
            render_mode=manifest.render_mode,
            content_format=manifest.content_format,
            source_type=manifest.source_type,
            source_url=manifest.source_url,
            carry_source=True,
            unit_refs=store.unit_references(material_id),
            outline=store.outline(material_id),
            corrected_locator=locator,
            subtitle_review={"revision": base_revision + 1, "cues": cues, "timing": timing},
        )
        return old.model_copy(
            update={
                "revision": base_revision + 1,
                "text": text,
                "source": "user_edit",
                **edit,
                "edited_at": datetime.fromisoformat(edit["edited_at"]),
            }
        )
