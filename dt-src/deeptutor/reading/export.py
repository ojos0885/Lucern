"""Export a material together with the marks the reader made on it.

Two shapes, because they answer different needs:

* **PDF** (``fmt="pdf"``) appends native highlights, underlines, and notes to a copy
  of the original PDF. It requires the material's original bytes.
* **Markdown** (``fmt="markdown"``) — the marks themselves, in locator order,
  each with its quote and note. Works for every format, and is what a user
  actually wants to paste into their own notes.

"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from deeptutor.reading.models import (
    ANNOTATION_COLORS,
    DEFAULT_ANNOTATION_COLOR,
    Annotation,
    MaterialManifest,
    ReadingError,
)
from deeptutor.reading.store import ReadingStore

ExportFormat = Literal["auto", "pdf", "markdown"]

@dataclass(frozen=True, slots=True)
class ExportResult:
    """A ready-to-download artefact."""

    filename: str
    media_type: str
    data: bytes

    @property
    def byte_size(self) -> int:
        return len(self.data)


def export_material(
    store: ReadingStore,
    material_id: str,
    *,
    fmt: ExportFormat = "auto",
) -> ExportResult:
    """Export *material_id*, choosing the richest available shape for ``auto``."""
    manifest = store.manifest(material_id)
    annotations = store.annotations(material_id)

    resolved = fmt
    if resolved == "auto":
        resolved = "pdf" if manifest.has_raw_view else "markdown"
    if resolved == "pdf" and not manifest.has_raw_view:
        raise ReadingError(
            f"{manifest.filename} has no original PDF to annotate — export it as Markdown instead."
        )

    if resolved == "pdf":
        return _export_pdf(store, manifest, annotations)
    return _export_markdown(store, manifest, annotations)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def _export_pdf(
    store: ReadingStore,
    manifest: MaterialManifest,
    annotations: list[Annotation],
) -> ExportResult:
    raw_path = store.raw_path(manifest.material_id)
    if raw_path is None or not raw_path.is_file():
        raise ReadingError(f"{manifest.filename}: the original file is no longer available")

    stem = _stem(manifest.filename)
    filename = f"{stem}-annotated.pdf"

    if not annotations:
        # Nothing to draw — hand back the original bytes rather than paying a
        # re-serialisation that could only degrade the file.
        return ExportResult(
            filename=filename,
            media_type="application/pdf",
            data=raw_path.read_bytes(),
        )

    from deeptutor.services.pdf_backend import (
        PdfAnnotationSpec,
        PdfRect,
        export_annotated_pdf_bytes,
    )

    by_page: dict[int, list[PdfAnnotationSpec]] = {}
    for annotation in annotations:
        unresolved = annotation.resolution in {"unresolved", "ambiguous"}
        boxes = () if unresolved else tuple(
            PdfRect(box.x0, box.y0, box.x1, box.y1)
            for rect in annotation.rects
            if not (box := rect.clamped()).is_degenerate
        )
        kind = annotation.kind if annotation.kind in ("underline", "note") else "highlight"
        color = ANNOTATION_COLORS.get(annotation.color, ANNOTATION_COLORS[DEFAULT_ANNOTATION_COLOR])
        body = (annotation.note or "").strip()
        if unresolved:
            body = (f"Source location needs review (revision {annotation.material_revision}).\n"
                    f"{annotation.quote or ''}\n{body}").strip()
        if kind == "note" or not boxes:
            kind = "note"
            body = body or annotation.quote or "Note"
        spec = PdfAnnotationSpec(kind, boxes, color, body)
        by_page.setdefault(annotation.locator - 1, []).append(spec)

    try:
        data = export_annotated_pdf_bytes(raw_path, by_page)
    except Exception as exc:
        raise ReadingError(f"{manifest.filename}: failed to write annotations ({exc})") from exc

    return ExportResult(filename=filename, media_type="application/pdf", data=data)


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def _export_markdown(
    store: ReadingStore,
    manifest: MaterialManifest,
    annotations: list[Annotation],
) -> ExportResult:
    unit_word = manifest.unit.capitalize()
    lines: list[str] = [f"# {manifest.title or _stem(manifest.filename)}", ""]
    lines.append(f"*{manifest.filename} — {manifest.unit_count} {manifest.unit}s*")
    lines.append("")

    if not annotations:
        lines.append("_No annotations yet._")
        lines.append("")
    else:
        current: int | None = None
        for annotation in annotations:
            if annotation.locator != current:
                current = annotation.locator
                lines.append(f"## {unit_word} {current}")
                lines.append("")
            if annotation.kind == "citation":
                lines.append("**Citation**")
                lines.append("")
            quote = " ".join((annotation.quote or "").split())
            if quote:
                lines.append(f"> {quote}")
                lines.append("")
            note = (annotation.note or "").strip()
            if note:
                for note_line in note.splitlines():
                    lines.append(note_line.rstrip())
                lines.append("")
            if not quote and not note:
                lines.append(f"_({annotation.kind} with no text)_")
                lines.append("")

    text = "\n".join(lines).rstrip() + "\n"
    return ExportResult(
        filename=f"{_stem(manifest.filename)}-annotations.md",
        media_type="text/markdown; charset=utf-8",
        data=text.encode("utf-8"),
    )


def _stem(filename: str) -> str:
    from pathlib import Path

    stem = Path(filename or "material").stem.strip()
    return stem or "material"


__all__ = ["ExportFormat", "ExportResult", "export_material"]
