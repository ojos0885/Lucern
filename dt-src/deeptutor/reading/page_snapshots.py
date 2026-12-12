"""Immutable single-page text revisions; the manifest is the commit point.

Preparing/cancelling a candidate does not alter the live document. Publication
never renames its directory or raw PDF, so concurrent source reads stay valid.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from typing import TYPE_CHECKING

from deeptutor.services.file_io import atomic_write_json

from .models import Annotation, ReadingError, ReadingUpgradeConflict
from .ocr_evidence import needs_page_ocr

if TYPE_CHECKING:
    from .store import ReadingStore


class PageRepairCancelled(ReadingError):
    pass


def _json(path: Path, fallback=None):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return fallback


def _row_hash(row: Annotation) -> str:
    return hashlib.sha256(
        json.dumps(row.to_dict(), sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def _link(source: Path, dest: Path):
    if source.is_symlink() or getattr(source, "is_junction", lambda: False)():
        raise ReadingError("Linked reading snapshots are not supported")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, dest)
    except OSError:
        shutil.copyfile(source, dest)


def _snapshot_dir(store, material_id, manifest):
    return store._unit_file(store._dir(material_id), 1, manifest=manifest).parent.parent


def project_annotations(store, material_id, manifest, rows):
    """Apply the committed migration only to unchanged, still-existing rows.

    Deleting learning records cannot resurrect notes from a source revision.
    User edits made after publication always win over the projection.
    """
    path = (
        _snapshot_dir(store, material_id, manifest)
        / "annotations"
        / f".projection-{material_id}.json"
    )
    mapping = _json(path, {})
    result = []
    for row in rows:
        if row.material_revision >= manifest.revision:
            result.append(row)
            continue
        entry = mapping.get(row.annotation_id)
        if entry and entry.get("before") == _row_hash(row):
            result.append(Annotation.from_dict(entry["after"]))
        else:
            result.append(replace(row, resolution="unresolved"))
    return result


@dataclass(frozen=True)
class OcrPageBase:
    source_hash: str
    locator: int
    revision: int
    page_text_hash: str
    edit_id: str
    candidate: bool


def page_edit_id(store: ReadingStore, material_id: str, manifest, locator: int) -> str:
    """Pre-existing snapshots recorded a view key even for edits without a view."""
    if not manifest.page_repair_id:
        return ""
    snapshot = _snapshot_dir(store, material_id, manifest)
    edit_id = _json(snapshot / "page-edit-ids.json", {}).get(str(locator), "")
    if not edit_id and str(locator) in _json(snapshot / "page-views.json", {}):
        return "legacy"
    return edit_id


def capture_ocr_base(store: ReadingStore, material_id: str, locator: int) -> OcrPageBase:
    """Pin the page before rendering or consulting a cache, including an empty edit."""
    with store._locked(material_id):
        manifest = store.manifest(material_id)
        if manifest.render_mode != "pdf" or not 1 <= locator <= manifest.unit_count:
            raise ReadingError("Visual OCR requires a valid PDF page locator.")
        text = store.revision_unit_text(material_id, manifest.revision, locator)
        edit_id = page_edit_id(store, material_id, manifest, locator)
        return OcrPageBase(
            manifest.source_hash, locator, manifest.revision,
            hashlib.sha256(text.encode()).hexdigest(), edit_id,
            not edit_id and needs_page_ocr(text, flagged=locator in manifest.needs_vision_ocr_pages),
        )


def page_view(store, material_id: str, locator: int) -> dict:
    manifest = store.manifest(material_id)
    return _json(_snapshot_dir(store, material_id, manifest) / "page-views.json", {}).get(
        str(locator), {}
    )


def page_identity(store, material_id: str, revision: int, locator: int) -> dict[str, str]:
    """Read a published page under the material lock, never an orphan candidate."""
    current = store.manifest(material_id)
    if revision == current.revision:
        directory = _snapshot_dir(store, material_id, current)
        manifest = current.to_dict()
    elif 0 < revision < current.revision:
        directory = store._dir(material_id) / "revisions" / f"{revision:06d}"
        manifest = _json(directory / "manifest.json", {})
    else:
        raise ReadingUpgradeConflict("Unknown page revision")
    if manifest.get("revision") != revision:
        raise ReadingUpgradeConflict("The page archive is unavailable")
    views = _json(directory / "page-views.json", {})
    view = json.dumps(views.get(str(locator), {}), sort_keys=True)
    edit = _json(directory / "page-edit-ids.json", {}).get(str(locator))
    text = store.revision_unit_text(material_id, revision, locator)
    return {
        "source": manifest.get("source_hash") or manifest["material_id"],
        "edit": edit or ("legacy" if str(locator) in views else ""),
        "text": hashlib.sha256(text.encode()).hexdigest(),
        "view": hashlib.sha256(view.encode()).hexdigest(),
    }


def _annotation_inputs(store, material_id):
    directory = store._dir(material_id)
    paths = list((directory / "annotations").glob("*.json"))
    legacy = directory / "annotations.json"
    if legacy.exists():
        paths.append(legacy)
    result = {}
    for path in paths:
        alias = path.stem if path != legacy else directory.name
        if not re.fullmatch(r"(?:[0-9a-f]{8,64}|rm_[0-9a-f]{12})", alias):
            continue
        value = _json(path, [])
        if isinstance(value, list):
            raw = [
                Annotation.from_dict(row)
                for row in value
                if isinstance(row, dict) and row.get("annotation_id")
            ]
            result[alias] = (raw, store.annotations(alias))
    return result


def _publish_document_page(store, material_id, locator, text):
    from deeptutor.services.doc_hub import DocumentHub

    hub = DocumentHub.for_reading(store.root)
    if not hub.db_path.exists():
        return
    try:
        hub.active_revision(material_id)
    except KeyError:
        # The legacy material will be indexed by migrate-doc-ir.
        return
    hub.revise_page(material_id, locator, text)


def apply_page_text(
    store: ReadingStore,
    material_id: str,
    *,
    locator: int,
    text: str,
    expected_revision: int,
    repair_id: str,
    view: dict | None = None,
    keep_formula_review: bool = False,
    cancelled=lambda: False,
    before_commit=lambda: None,
) -> dict:
    """Publish one reviewed candidate with CAS; retry of a committed ID is safe.

    before_commit may prepare/check an index activation, but it must not expose
    that index before this manifest's repair ID is visible.
    """
    if not re.fullmatch(r"[0-9a-f]{32}", repair_id):
        raise ReadingError("Invalid repair identity")
    if type(locator) is not int or not isinstance(text, str) or len(text) > 100_000:
        raise ReadingError("Invalid page text or locator")
    with store._locked(material_id):
        current = store.manifest(material_id)
        if current.page_repair_id == repair_id:
            _publish_document_page(
                store,
                material_id,
                locator,
                store.revision_unit_text(material_id, current.revision, locator),
            )
            return {"revision": current.revision, "repair_id": repair_id, "already_applied": True}
        if current.revision != expected_revision:
            raise ReadingUpgradeConflict(
                "The material changed. Review a new candidate before applying."
            )
        if (
            current.unit != "page"
            or current.render_mode != "pdf"
            or not 1 <= locator <= current.unit_count
        ):
            raise ReadingError("Page correction requires an existing PDF page")
        if current.revision >= 999999:
            raise ReadingError("Material revision limit reached")
        if cancelled():
            raise PageRepairCancelled("Page repair cancelled")
        directory = store._dir(material_id)
        if shutil.disk_usage(directory).free < 32 * 1024 * 1024 + len(text.encode()) * 2:
            raise ReadingError("Not enough free disk space to prepare a page revision")
        old_text = store.revision_unit_text(material_id, current.revision, locator)
        next_manifest = replace(
            current,
            material_id=directory.name,
            revision=current.revision + 1,
            text_revision=current.revision + 1,
            page_repair_id=repair_id,
            char_count=current.char_count - len(old_text) + len(text),
            scan_empty_pages=tuple(p for p in current.scan_empty_pages if p != locator),
            garbled_text_pages=tuple(p for p in current.garbled_text_pages if p != locator),
            formula_review_pages=(
                current.formula_review_pages
                if keep_formula_review
                else tuple(p for p in current.formula_review_pages if p != locator)
            ),
        )
        versions = directory / ".page-revisions"
        versions.mkdir(exist_ok=True)
        stage = versions / (".candidate-" + repair_id)
        final = versions / f"{next_manifest.revision:06d}-{repair_id}"
        if stage.exists():
            # An interrupted preparatory attempt is never an active snapshot.
            if stage.is_symlink() or getattr(stage, "is_junction", lambda: False)():
                raise ReadingError("Invalid candidate directory")
            shutil.rmtree(stage)
        stage.mkdir()
        try:
            for page in range(1, current.unit_count + 1):
                target = stage / "units" / f"{page:04d}.txt"
                source = store._unit_file(directory, page, manifest=current)
                if page == locator:
                    target.parent.mkdir(exist_ok=True)
                    from deeptutor.services.file_io import atomic_write_text

                    atomic_write_text(target, text)
                else:
                    _link(source, target)
            for name in ("outline.json", "unit_refs.json"):
                if (directory / name).exists():
                    _link(directory / name, stage / name)
            previous_views = _json(
                _snapshot_dir(store, material_id, current) / "page-views.json", {}
            )
            saved_view = previous_views.get(str(locator), {}) if view is None else view
            atomic_write_json(
                stage / "page-views.json", {**previous_views, str(locator): saved_view}
            )
            # A same-text review must also invalidate an in-flight OCR candidate.
            previous_ids = _json(_snapshot_dir(store, material_id, current) / "page-edit-ids.json", {})
            atomic_write_json(stage / "page-edit-ids.json", {**previous_ids, str(locator): repair_id})
            # Snapshot metadata addresses its own flat units, never another revision.
            atomic_write_json(
                stage / "manifest.json", replace(next_manifest, text_revision=0).to_dict()
            )
            inputs = _annotation_inputs(store, material_id)
            for alias, (_, visible) in inputs.items():
                atomic_write_json(
                    stage / "annotations" / f"{alias}.json", [row.to_dict() for row in visible]
                )
            store._reanchor_annotations(stage, next_manifest.revision)
            for alias, (raw, _) in inputs.items():
                migrated = {
                    row["annotation_id"]: row
                    for row in _json(stage / "annotations" / f"{alias}.json", [])
                }
                atomic_write_json(
                    stage / "annotations" / f".projection-{alias}.json",
                    {
                        row.annotation_id: {
                            "before": _row_hash(row),
                            "after": migrated[row.annotation_id],
                        }
                        for row in raw
                        if row.annotation_id in migrated
                    },
                )
            archive = directory / "revisions" / f"{current.revision:06d}"
            if not archive.exists():
                archive_stage = stage / "previous"
                archive_stage.mkdir()
                for page in range(1, current.unit_count + 1):
                    _link(
                        store._unit_file(directory, page, manifest=current),
                        archive_stage / "units" / f"{page:04d}.txt",
                    )
                for name in ("outline.json", "unit_refs.json"):
                    if (directory / name).exists():
                        _link(directory / name, archive_stage / name)
                for alias, (_, visible) in inputs.items():
                    atomic_write_json(
                        archive_stage / "annotations" / f"{alias}.json",
                        [row.to_dict() for row in visible],
                    )
                atomic_write_json(archive_stage / "page-views.json", previous_views)
                atomic_write_json(archive_stage / "page-edit-ids.json", previous_ids)
                atomic_write_json(
                    archive_stage / "manifest.json", replace(current, text_revision=0).to_dict()
                )
                archive.parent.mkdir(exist_ok=True)
                os.replace(archive_stage, archive)
            else:
                archived = _json(archive / "manifest.json")
                if not archived or archived.get("revision") != current.revision:
                    raise ReadingError(
                        "Previous revision archive is incomplete; current material remains usable"
                    )
            if cancelled():
                raise PageRepairCancelled("Page repair cancelled")
            before_commit()
            if final.exists():
                # Failed publication left a complete immutable candidate. Reuse
                # only after comparing its text and snapshot identity.
                if any(
                    _json(final / name) != _json(stage / name)
                    for name in ("manifest.json", "page-views.json", "page-edit-ids.json")
                ) or (final / "units" / f"{locator:04d}.txt").read_text("utf8") != text:
                    raise ReadingUpgradeConflict(
                        "Candidate identity was reused with different content"
                    )
                shutil.rmtree(stage)
            else:
                os.replace(stage, final)
            if cancelled():
                raise PageRepairCancelled("Page repair cancelled")
            latest = store.manifest(material_id)
            if latest.revision != current.revision or latest.source_hash != current.source_hash:
                raise ReadingUpgradeConflict("The page changed while preparing its revision.")
            atomic_write_json(directory / "manifest.json", next_manifest.to_dict())
            _publish_document_page(store, material_id, locator, text)
            return {
                "revision": next_manifest.revision,
                "repair_id": repair_id,
                "already_applied": False,
            }
        finally:
            if stage.exists():
                shutil.rmtree(stage)
