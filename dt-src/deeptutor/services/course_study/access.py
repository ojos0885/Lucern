"""Check live ownership and material versions even on a cache hit."""

from __future__ import annotations

from deeptutor.multi_user.learning_access import (
    assert_learning_material,
    assert_learning_path_access,
)
from deeptutor.reading.models import MaterialManifest, ReadingError

from .models import (
    PutStudySettings,
    StudyCitation,
    StudyLink,
    StudyMaterial,
    StudyModel,
    StudySelection,
    StudySettings,
    StudySource,
)
from .store import StudyError, StudyRecords, StudyStore, check_version, is_locked


class IndependentLock(StudyModel):
    attempt_id: str = ""


def active_attempt(records: StudyRecords) -> str:
    lock = records.get("independent", IndependentLock)
    return lock.attempt_id if lock else ""


def require_study_aids(records: StudyRecords) -> None:
    if is_locked():
        raise StudyError("strict_lock", 403)
    if active_attempt(records):
        raise StudyError("independent_attempt", 409)


def inspect_source(store: StudyStore, material_id: str) -> MaterialManifest:
    try:
        assert_learning_material(material_id)
        manifest = store.reader.manifest(material_id)
    except (OSError, ReadingError, PermissionError) as exc:
        raise StudyError("material_unavailable", 403) from exc
    if manifest.material_id != material_id:
        raise StudyError("material_unavailable", 403)
    return manifest


def require_link(settings: StudySettings, source: StudySource) -> StudyLink:
    for link in settings.materials:
        if link.material_id == source.material_id:
            if link.revision != source.revision:
                raise StudyError("source_changed", 409)
            return link
    raise StudyError("not_in_course", 403)


def check_source(
    store: StudyStore, settings: StudySettings, source: StudySource
) -> MaterialManifest:
    require_link(settings, source)
    manifest = inspect_source(store, source.material_id)
    if source.revision != manifest.revision:
        raise StudyError("source_changed", 409)
    locator = getattr(source, "locator", None)
    if locator is not None and not 1 <= locator <= manifest.unit_count:
        raise StudyError("invalid_locator")
    return manifest


def read_unit(store: StudyStore, source: StudySource, locator: int) -> str:
    try:
        return store.reader.revision_unit_text(source.material_id, source.revision, locator)
    except (OSError, ReadingError) as exc:
        raise StudyError("source_changed", 409) from exc


def check_excerpt(
    store: StudyStore,
    settings: StudySettings,
    source: StudySelection | StudyCitation,
) -> MaterialManifest:
    manifest = check_source(store, settings, source)
    if source.locator and source.quote:
        text = read_unit(store, source, source.locator)
        if isinstance(source, StudyCitation):
            if text[source.offset : source.offset + len(source.quote)] != source.quote:
                raise StudyError("source_changed", 409)
        elif source.quote not in text:
            raise StudyError("selection_not_found", 409)
    return manifest


def source_display_title(manifest: MaterialManifest) -> str:
    """Prefer meaningful document titles; fall back to filename when PDF metadata is generic 'untitled'."""
    raw = (manifest.title or "").strip()
    if raw and raw.lower() not in {"untitled", "document", "none", "anonymous", "(anonymous)"}:
        return raw
    return (manifest.filename or raw or "").strip()


def describe_source(store: StudyStore, link: StudyLink) -> StudyMaterial:
    try:
        manifest = inspect_source(store, link.material_id)
    except StudyError:
        # Do not echo the former title, text, thumbnail or unit count.
        return StudyMaterial(
            **link.model_dump(), title="", unit="", unit_count=0, format="", status="unavailable"
        )
    return StudyMaterial(
        **link.model_dump(),
        title=source_display_title(manifest),
        unit=manifest.unit,
        unit_count=manifest.unit_count,
        format=manifest.render_mode,
        current_revision=manifest.revision,
        status="ready" if link.revision == manifest.revision else "changed",
    )


def check_path(store: StudyStore, path_id: str) -> None:
    if not any(r.kind == "mastery_path" and r.ref_id == path_id for r in store.course.resources):
        raise StudyError("not_in_course", 403)
    assert_learning_path_access(path_id)
    from deeptutor.learning.service import LearningService

    if not any(
        (r.get("path_id") or r.get("book_id")) == path_id
        for r in LearningService().list_path_overviews()
    ):
        raise StudyError("path_unavailable", 404)


def put_settings(store: StudyStore, request: PutStudySettings) -> None:
    with store.transaction(write=True) as records:
        require_study_aids(records)
        if records.receipt("settings", request, request.request_id):
            return
        version, current = records.settings()
        check_version(request.base_version, version)
        if request.path_id:
            check_path(store, request.path_id)
        ids: set[str] = set()
        for link in request.materials:
            if link.material_id in ids:
                raise StudyError("duplicate_material")
            ids.add(link.material_id)
            if link in current.materials:
                # A previously revoked item may be removed or left untouched.
                # It cannot be queried until access has been granted again.
                continue
            manifest = inspect_source(store, link.material_id)
            if manifest.revision != link.revision:
                raise StudyError("source_changed", 409)
        records.put("settings", StudySettings(materials=request.materials, path_id=request.path_id))
        records.record("settings", request, request.request_id)
