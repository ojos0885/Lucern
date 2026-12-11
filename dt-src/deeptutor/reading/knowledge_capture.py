"""Turn reading annotations into durable Notebook and Mastery sources."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from deeptutor.multi_user.learning_access import assert_learning_surface
from deeptutor.reading.catalog_models import MaterialRecord, WorkspaceRecord
from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.models import ReadingError
from deeptutor.reading.store import ReadingStore


@dataclass(frozen=True, slots=True)
class OrganizedReadingNotes:
    workspace_id: str
    title: str
    markdown: str
    annotation_count: int
    material_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "workspace_id": self.workspace_id,
            "title": self.title,
            "markdown": self.markdown,
            "annotation_count": self.annotation_count,
            "material_ids": list(self.material_ids),
        }


def _select_workspace_material_ids(
    workspace: Any,
    material_ids: Sequence[str],
    *,
    not_in_workspace_error: str,
) -> list[str]:
    """Select workspace tab material IDs while enforcing multi-user reading-material ACL."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    ordered_tab_ids = [tab.material.material_id for tab in workspace.tabs]
    tab_set = set(ordered_tab_ids)
    acl_allowed = assigned_reading_material_ids()

    if material_ids:
        selected = list(dict.fromkeys(material_ids))
        if any(mid not in tab_set for mid in selected):
            raise ReadingError(not_in_workspace_error)
        if acl_allowed is not None and any(mid not in acl_allowed for mid in selected):
            raise PermissionError("This reading material is not assigned to this learning account.")
        return selected

    if acl_allowed is not None:
        permitted = [mid for mid in ordered_tab_ids if mid in acl_allowed]
        if ordered_tab_ids and not permitted:
            raise PermissionError(
                "No reading materials in this workspace are assigned to this learning account."
            )
        return permitted
    return ordered_tab_ids


def _selected_materials(workspace: WorkspaceRecord, requested: Sequence[str]) -> dict[str, MaterialRecord]:
    materials = {tab.material.material_id: tab.material for tab in workspace.tabs}
    selected = _select_workspace_material_ids(
        workspace,
        requested,
        not_in_workspace_error="Source does not belong to this reading workspace",
    )
    return {key: materials[key] for key in selected}


def organize_workspace_notes(
    workspace_id: str,
    *,
    material_ids: Sequence[str] = (),
    catalog: ReadingCatalogStore | None = None,
    reading_store: ReadingStore | None = None,
) -> OrganizedReadingNotes:
    assert_learning_surface("reading")
    catalog = catalog or ReadingCatalogStore()
    reading_store = reading_store or ReadingStore(catalog.root)
    workspace = catalog.get_workspace(workspace_id)
    if workspace is None:
        raise ReadingError(f"reading workspace {workspace_id!r} not found")
    selected = _selected_materials(workspace, material_ids)
    lines = [f"# {workspace.title}", "", "Organized from Immersive Reading."]
    annotation_count = 0
    for material_id, material in selected.items():
        lines.extend(("", f"## {material.title}"))
        annotations = reading_store.annotations(material_id)
        if not annotations:
            lines.extend(("", "_No highlights or notes captured yet._"))
            continue
        outline = reading_store.outline(material_id)
        headings = {entry.locator: entry.title for entry in outline}
        current_locator = 0
        for annotation in annotations:
            annotation_count += 1
            if annotation.locator != current_locator:
                current_locator = annotation.locator
                label = (
                    headings.get(current_locator)
                    or f"{reading_store.manifest(material_id).unit.title()} {current_locator}"
                )
                lines.extend(("", f"### {label}"))
            if annotation.quote:
                lines.extend(("", f"> {annotation.quote.strip()}"))
            if annotation.note:
                lines.extend(("", annotation.note.strip()))
            lines.append(
                f"_Source: {material.title}, locator {annotation.locator}; "
                f"revision {annotation.material_revision}; resolution {annotation.resolution}; "
                f"annotation `{annotation.annotation_id}`_"
            )
    return OrganizedReadingNotes(
        workspace_id=workspace_id,
        title=workspace.title,
        markdown="\n".join(lines).strip() + "\n",
        annotation_count=annotation_count,
        material_ids=tuple(selected),
    )


def send_workspace_to_notebook(
    workspace_id: str,
    notebook_ids: Sequence[str],
    *,
    material_ids: Sequence[str] = (),
    title: str = "",
    summary: str = "",
    catalog: ReadingCatalogStore | None = None,
    reading_store: ReadingStore | None = None,
    notebook_manager=None,
) -> dict[str, Any]:
    notes = organize_workspace_notes(
        workspace_id,
        material_ids=material_ids,
        catalog=catalog,
        reading_store=reading_store,
    )
    if not notebook_ids:
        raise ReadingError("choose at least one notebook")
    if notebook_manager is None:
        from deeptutor.services.notebook import notebook_manager
    result = notebook_manager.add_record(
        notebook_ids=list(notebook_ids),
        record_type="reading",
        title=(title or notes.title).strip(),
        summary=summary.strip(),
        user_query="Organize my Immersive Reading notes",
        output=notes.markdown,
        metadata={
            "reading_workspace_id": workspace_id,
            "reading_material_ids": list(notes.material_ids),
            "annotation_count": notes.annotation_count,
        },
    )
    if not result.get("added_to_notebooks"):
        raise ReadingError("none of the selected notebooks exists")
    return {**result, "notes": notes.to_dict()}


def mastery_source_records(
    workspace_id: str,
    *,
    material_ids: Sequence[str] = (),
    catalog: ReadingCatalogStore | None = None,
    reading_store: ReadingStore | None = None,
    max_chars_per_material: int = 12_000,
) -> list[dict[str, str]]:
    """Build bounded, source-labelled inputs for Mastery Path generation."""
    assert_learning_surface("reading")
    catalog = catalog or ReadingCatalogStore()
    reading_store = reading_store or ReadingStore(catalog.root)
    workspace = catalog.get_workspace(workspace_id)
    if workspace is None:
        raise ReadingError(f"reading workspace {workspace_id!r} not found")
    selected = _selected_materials(workspace, material_ids)
    records: list[dict[str, str]] = []
    for material_id in list(selected)[:20]:
        manifest = reading_store.manifest(material_id)
        chunks: list[str] = []
        remaining = max(500, max_chars_per_material)
        for locator, text in reading_store.iter_units(material_id):
            block = f"[{manifest.unit} {locator}] {text.strip()}"
            chunks.append(block[:remaining])
            remaining -= len(chunks[-1])
            if remaining <= 0:
                break
        records.append(
            {
                "id": material_id,
                "type": "reading",
                "title": selected[material_id].title,
                "output": "\n\n".join(chunks),
            }
        )
    return records


__all__ = [
    "OrganizedReadingNotes",
    "mastery_source_records",
    "organize_workspace_notes",
    "send_workspace_to_notebook",
]
