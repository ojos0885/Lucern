"""Data model for immersive reading — materials, locators, annotations.

The central abstraction is the **locator**: a 1-indexed address into a material
that means "page" for a PDF, "chapter" for an EPUB, "slide" for a deck and
"section" for a flat text file. Every tool, API route and UI affordance speaks
locators, so nothing downstream branches on the source format; only
:mod:`deeptutor.reading.extract` knows how a format is cut into units, and the
manifest records which word to show the user (:attr:`MaterialManifest.unit`).

Rectangles on an annotation are stored **normalised** (0..1 of the unit's
width/height, origin top-left, y growing downwards). That is the browser's
coordinate space and also the PDF backend's visual page space, so highlights survive zoom,
re-render and export without a second transform.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import re
import time
from typing import Any, Literal

from deeptutor.services.pdf_backend.types import is_scan_pending_extractor

# What one locator addresses, per source format. Purely presentational for the
# model and the UI ("page 12" vs "chapter 3"); the addressing is identical.
UnitKind = Literal["page", "chapter", "slide", "section", "segment"]
RenderMode = Literal["text", "pdf", "epub", "video", "audio"]
ContentFormat = Literal["plain_text", "web_markdown"]

AnnotationKind = Literal["highlight", "underline", "note", "citation"]
TextSelectorType = Literal["TextQuoteSelector", "TextPositionSelector"]

AnnotationResolution = Literal["resolved", "unresolved", "ambiguous"]

MAX_TEXT_SELECTOR_CHARS = 2000

# Palette offered by the reader toolbar. Kept server-side too so an annotation
# arriving from an older client (or a tool call) can be validated rather than
# trusted, and so the PDF export can map a name to real ink.
ANNOTATION_COLORS: dict[str, tuple[float, float, float]] = {
    "yellow": (0.99, 0.87, 0.35),
    "green": (0.55, 0.86, 0.58),
    "blue": (0.48, 0.75, 0.98),
    "pink": (0.98, 0.63, 0.78),
    "purple": (0.78, 0.68, 0.98),
}

DEFAULT_ANNOTATION_COLOR = "yellow"


class ReadingError(RuntimeError):
    """A reading operation failed in a way the user should see.

    Carries a user-facing message; the API layer maps it to a 4xx and the tool
    layer returns it as a failed :class:`~deeptutor.core.tool_protocol.ToolResult`
    so the model can recover instead of the turn dying.
    """


class MaterialNotFound(ReadingError):
    """The requested material id does not exist in this user's store."""


class ReadingUpgradeConflict(ReadingError):
    """A source-faithful upgrade would invalidate existing annotations."""


@dataclass(frozen=True, slots=True)
class Rect:
    """A normalised rectangle within one unit: 0..1, origin top-left."""

    x0: float
    y0: float
    x1: float
    y1: float

    def clamped(self) -> "Rect":
        """Order the corners and clip to the unit box.

        A selection dragged past the page edge, or bottom-up, still yields a
        usable rectangle instead of an inverted or out-of-bounds one.
        """

        def clip(value: float) -> float:
            return min(1.0, max(0.0, float(value)))

        x0, x1 = sorted((clip(self.x0), clip(self.x1)))
        y0, y1 = sorted((clip(self.y0), clip(self.y1)))
        return Rect(x0=x0, y0=y0, x1=x1, y1=y1)

    @property
    def is_degenerate(self) -> bool:
        """Whether the rectangle encloses no area (a zero-width caret)."""
        return (self.x1 - self.x0) <= 0 or (self.y1 - self.y0) <= 0

    def to_list(self) -> list[float]:
        return [self.x0, self.y0, self.x1, self.y1]

    @classmethod
    def from_any(cls, value: Any) -> "Rect | None":
        """Parse a rectangle from a list/tuple or a mapping, or return None.

        Tolerant by design: rectangles arrive from the browser, from stored
        JSON and (potentially) from a model tool call, and one malformed row
        must not discard an otherwise valid annotation.
        """
        if isinstance(value, Rect):
            return value.clamped()
        if isinstance(value, (list, tuple)) and len(value) == 4:
            try:
                return cls(*(float(v) for v in value)).clamped()
            except (TypeError, ValueError):
                return None
        if isinstance(value, dict):
            try:
                return cls(
                    x0=float(value["x0"]),
                    y0=float(value["y0"]),
                    x1=float(value["x1"]),
                    y1=float(value["y1"]),
                ).clamped()
            except (KeyError, TypeError, ValueError):
                return None
        return None


@dataclass(frozen=True, slots=True)
class OutlineEntry:
    """One row of a material's outline.

    ``level`` is 1-based nesting depth. ``title`` is the document's own heading
    when the format carries one (PDF bookmarks, EPUB spine titles), otherwise a
    synthesised first-line label so the model can still navigate by meaning
    rather than by guessing locators.
    """

    locator: int
    title: str
    level: int = 1
    synthesised: bool = False
    source_href: str = ""
    source_anchor: str = ""
    printed_page: int | None = None

    def verified_locator(self, unit_count: int, toc_source: str, offset: int | None) -> bool:
        """Also check old visual outlines that may contain clamped or guessed locators."""
        if self.synthesised or not 1 <= self.locator <= unit_count:
            return False
        if toc_source != "vision_smart_toc":
            return True
        return (
            type(offset) is int and type(self.printed_page) is int and self.printed_page > 0
            and self.printed_page + offset == self.locator
        )

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "locator": self.locator,
            "title": self.title,
            "level": self.level,
            "synthesised": self.synthesised,
            "source_href": self.source_href,
            "source_anchor": self.source_anchor,
        }
        if self.printed_page is not None:
            payload["printed_page"] = self.printed_page
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OutlineEntry":
        raw_printed = data.get("printed_page")
        printed_page = (
            int(raw_printed)
            if isinstance(raw_printed, int) and not isinstance(raw_printed, bool)
            else None
        )
        return cls(
            locator=max(1, int(data["locator"])),
            title=str(data.get("title") or ""),
            level=max(1, int(data.get("level") or 1)),
            synthesised=bool(data.get("synthesised")),
            source_href=str(data.get("source_href") or ""),
            source_anchor=str(data.get("source_anchor") or ""),
            printed_page=printed_page,
        )


@dataclass(frozen=True, slots=True)
class UnitReference:
    """Source address for one numeric locator in a faithful renderer."""

    locator: int
    source_href: str = ""
    title: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "locator": self.locator,
            "source_href": self.source_href,
            "title": self.title,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "UnitReference":
        return cls(
            locator=max(1, int(data.get("locator") or 1)),
            source_href=str(data.get("source_href") or ""),
            title=str(data.get("title") or ""),
        )


@dataclass(frozen=True, slots=True)
class SearchHit:
    """One search match, addressed by locator with surrounding context."""

    locator: int
    snippet: str
    offset: int
    match: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "locator": self.locator,
            "snippet": self.snippet,
            "offset": self.offset,
            "match": self.match,
        }


@dataclass(frozen=True, slots=True)
class MaterialManifest:
    """Everything about a material except its text and its annotations."""

    material_id: str
    filename: str
    unit: UnitKind
    unit_count: int
    mime: str = ""
    title: str = ""
    source_hash: str = ""
    extractor: str = ""
    byte_size: int = 0
    char_count: int = 0
    created_at: float = field(default_factory=time.time)
    # Present only when the raw file can be rendered faithfully in the browser
    # (today: PDF). Other formats read from extracted text, so the reader shows
    # its text view and the export falls back to a Markdown excerpt.
    has_raw_view: bool = False
    # Selects the faithful renderer without overloading ``has_raw_view``.
    # The legacy boolean remains PDF-only until every client understands EPUB.
    render_mode: RenderMode = "text"
    # Embedded images stored under ``media/`` (DOCX/PPTX today; PDFs render
    # their own images in the raw view). Zero for older materials.
    media_count: int = 0
    # Captured web pages and uploaded Markdown files render as Markdown (math
    # included); every other text source stays literal.
    content_format: ContentFormat = "plain_text"
    source_type: str = "upload"
    source_url: str = ""
    revision: int = 1
    # A page repair publishes one immutable text snapshot by replacing only
    # the manifest. Original/raw paths never move during publication.
    text_revision: int = 0
    page_repair_id: str = ""
    # 1-indexed PDF page locators flagged during fast extraction as sparse-scan
    # or garbled-formula pages eligible for lazy on-demand VLM OCR.
    scan_empty_pages: tuple[int, ...] = ()
    garbled_text_pages: tuple[int, ...] = ()
    formula_review_pages: tuple[int, ...] = ()
    visual_page_buckets_known: bool = True
    # R82-B1: Optional research paper classification & enriched metadata so
    # ReaderPane activates Paper Mode seamlessly without bothering general books.
    material_kind: Literal["general", "paper"] = "general"
    classification_source: Literal["auto", "user"] = "auto"
    paper_meta: dict[str, Any] = field(default_factory=dict)
    toc_source: str = "none"
    printed_page_offset: int | None = None
    kb_id: str | None = None
    page_labels: tuple[str, ...] = ()

    @property
    def needs_vision_ocr_pages(self) -> tuple[int, ...]:
        return tuple(sorted(set(self.scan_empty_pages + self.garbled_text_pages + self.formula_review_pages)))

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "material_id": self.material_id,
            "filename": self.filename,
            "unit": self.unit,
            "unit_count": self.unit_count,
            "mime": self.mime,
            "title": self.title,
            "source_hash": self.source_hash,
            "extractor": self.extractor,
            "byte_size": self.byte_size,
            "char_count": self.char_count,
            "created_at": self.created_at,
            "has_raw_view": self.has_raw_view,
            "render_mode": self.render_mode,
            "media_count": self.media_count,
            "content_format": self.content_format,
            "source_type": self.source_type,
            "source_url": self.source_url,
            "revision": self.revision,
            "text_revision": self.text_revision,
            "page_repair_id": self.page_repair_id,
            "scan_empty_pages": list(self.scan_empty_pages),
            "garbled_text_pages": list(self.garbled_text_pages),
            "formula_review_pages": list(self.formula_review_pages),
            "needs_vision_ocr_pages": list(self.needs_vision_ocr_pages),
            "material_kind": self.material_kind,
            "classification_source": self.classification_source,
            "toc_source": self.toc_source,
        }
        if not self.visual_page_buckets_known:
            payload["visual_page_buckets_known"] = False
        if self.paper_meta:
            payload["paper_meta"] = dict(self.paper_meta)
        if self.printed_page_offset is not None:
            payload["printed_page_offset"] = self.printed_page_offset
        if self.kb_id is not None:
            payload["kb_id"] = self.kb_id
        if self.page_labels:
            payload["page_labels"] = list(self.page_labels)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MaterialManifest":
        unit = str(data.get("unit") or "page")
        render_mode = str(data.get("render_mode") or "")
        if render_mode not in ("text", "pdf", "epub", "video", "audio"):
            render_mode = "pdf" if data.get("has_raw_view") else "text"
        source_type = str(data.get("source_type") or "upload")
        source_url = str(data.get("source_url") or "")
        extractor = str(data.get("extractor") or "")
        filename = str(data.get("filename") or "")
        if source_type == "upload" and render_mode == "video" and extractor in {
            "youtube-captions", "youtube-no-captions", "youtube-local-whisper", "youtube-imported-captions",
        }:
            from deeptutor.reading.youtube_urls import youtube_video_id

            name = re.fullmatch(r"youtube-([A-Za-z0-9_-]{11})\.vtt", filename)
            url_id = youtube_video_id(source_url) if source_url else None
            if url_id and (not name or name[1] == url_id):
                source_type = "youtube"
            elif name and not source_url:
                source_type, source_url = "youtube", f"https://youtu.be/{name[1]}"
        content_format = str(data.get("content_format") or "")
        if content_format not in ("plain_text", "web_markdown"):
            content_format = "plain_text"
        def page_numbers(key: str) -> tuple[int, ...]:
            return tuple(sorted({p for p in data.get(key, ()) or () if type(p) is int and p >= 1}))

        scan_pages = page_numbers("scan_empty_pages")
        review_pages = page_numbers("formula_review_pages")
        buckets_known = data.get("visual_page_buckets_known", True) and any(
            k in data for k in ("scan_empty_pages", "garbled_text_pages", "formula_review_pages")
        )
        if not buckets_known:
            # Older manifests did not separate optional review from necessary OCR.
            legacy = page_numbers("needs_vision_ocr_pages")
            if is_scan_pending_extractor(extractor):
                scan_pages = legacy or tuple(range(1, int(data.get("unit_count") or 0) + 1))
            else:
                review_pages = legacy
        return cls(
            material_id=str(data.get("material_id") or ""),
            filename=filename,
            unit=(unit if unit in ("page", "chapter", "slide", "section", "segment") else "page"),  # type: ignore[arg-type]
            unit_count=int(data.get("unit_count") or 0),
            mime=str(data.get("mime") or ""),
            title=str(data.get("title") or ""),
            source_hash=str(data.get("source_hash") or ""),
            extractor=extractor,
            byte_size=int(data.get("byte_size") or 0),
            char_count=int(data.get("char_count") or 0),
            created_at=float(data.get("created_at") or 0.0),
            has_raw_view=bool(data.get("has_raw_view")),
            render_mode=render_mode,  # type: ignore[arg-type]
            media_count=int(data.get("media_count") or 0),
            content_format=content_format,  # type: ignore[arg-type]
            source_type=source_type,
            source_url=source_url,
            revision=max(1, int(data.get("revision") or 1)),
            text_revision=max(0, int(data.get("text_revision") or 0)),
            page_repair_id=str(data.get("page_repair_id") or ""),
            scan_empty_pages=scan_pages,
            garbled_text_pages=page_numbers("garbled_text_pages"),
            formula_review_pages=review_pages,
            visual_page_buckets_known=bool(buckets_known or is_scan_pending_extractor(extractor)),
            material_kind=(
                "paper" if str(data.get("material_kind") or "") == "paper" else "general"
            ),
            classification_source=(
                "user" if str(data.get("classification_source") or "") == "user" else "auto"
            ),
            paper_meta=(
                dict(data["paper_meta"])
                if isinstance(data.get("paper_meta"), dict)
                else {}
            ),
            toc_source=str(data.get("toc_source") or "none").strip() or "none",
            printed_page_offset=(
                int(data["printed_page_offset"])
                if isinstance(data.get("printed_page_offset"), int)
                and not isinstance(data.get("printed_page_offset"), bool)
                else None
            ),
            kb_id=(
                str(data["kb_id"]).strip()
                if isinstance(data.get("kb_id"), str) and str(data["kb_id"]).strip()
                else None
            ),
            page_labels=tuple(
                str(label or "").strip()
                for label in (data.get("page_labels") or ())
                if isinstance(label, str)
            )
            if isinstance(data.get("page_labels"), (list, tuple))
            else (),
        )


@dataclass(frozen=True, slots=True)
class TextQuoteSelector:
    """W3C TextQuoteSelector used to re-anchor text after content reflows."""

    exact: str
    prefix: str = ""
    suffix: str = ""
    type: Literal["TextQuoteSelector"] = "TextQuoteSelector"

    def to_dict(self) -> dict[str, Any]:
        row: dict[str, Any] = {"type": self.type, "exact": self.exact}
        if self.prefix:
            row["prefix"] = self.prefix
        if self.suffix:
            row["suffix"] = self.suffix
        return row


@dataclass(frozen=True, slots=True)
class TextPositionSelector:
    """W3C TextPositionSelector in a rendered unit's text-content space."""

    start: int
    end: int
    type: Literal["TextPositionSelector"] = "TextPositionSelector"

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, "start": self.start, "end": self.end}


TextSelector = TextQuoteSelector | TextPositionSelector


def parse_text_selectors(value: Any) -> tuple[TextSelector, ...]:
    """Parse only the two bounded selector shapes supported by the reader."""

    if not isinstance(value, (list, tuple)):
        return ()
    parsed: list[TextSelector] = []
    for raw in value[:2]:
        if not isinstance(raw, dict):
            continue
        selector_type = str(raw.get("type") or "")
        if selector_type == "TextQuoteSelector":
            exact = str(raw.get("exact") or "")[:2000]
            if exact:
                parsed.append(
                    TextQuoteSelector(
                        exact=exact,
                        # W3C prefix is the text immediately before ``exact``;
                        # when legacy data exceeds the bound, its tail is the
                        # part that still touches the selection.
                        prefix=str(raw.get("prefix") or "")[-128:],
                        suffix=str(raw.get("suffix") or "")[:128],
                    )
                )
        elif selector_type == "TextPositionSelector":
            try:
                start = max(0, int(raw.get("start") or 0))
                end = max(start, int(raw.get("end") or 0))
            except (TypeError, ValueError):
                continue
            if end > start:
                parsed.append(TextPositionSelector(start=start, end=end))
    return tuple(parsed)


@dataclass(frozen=True, slots=True)
class Annotation:
    """One user (or model) mark on a material.

    ``quote`` is the text the mark covers — it is what makes an annotation
    portable: the Markdown export, the chat context and the "jump back to this
    mark" affordance all read the quote, not the geometry. ``rects`` is optional
    for exactly that reason; a note attached to a whole unit has none.
    """

    annotation_id: str
    locator: int
    # Content revision the verified locator/selectors were captured against.
    # Legacy rows predate revisioned web snapshots and therefore resolve to 1.
    material_revision: int = 1
    kind: AnnotationKind = "highlight"
    color: str = DEFAULT_ANNOTATION_COLOR
    quote: str = ""
    note: str = ""
    rects: tuple[Rect, ...] = ()
    # Opaque renderer-native position. EPUB clients store a CFI here.
    source_anchor: str = ""
    # Portable W3C selectors for reflowing text. Existing annotations omit
    # them and continue to resolve through ``quote`` and/or ``rects``.
    selectors: tuple[TextSelector, ...] = ()
    # Selector validity against the current content revision. Legacy rows
    # predate this field and default to ``resolved`` so they are not hidden
    # from readers who already had them visible. Revision migration flips
    # rows to ``unresolved`` or ``ambiguous`` when the stored quote no longer
    # identifies exactly one passage in the new unit text.
    resolution: AnnotationResolution = "resolved"
    author: str = "user"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def touched(self, **changes: Any) -> "Annotation":
        return replace(self, updated_at=time.time(), **changes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "annotation_id": self.annotation_id,
            "locator": self.locator,
            "material_revision": self.material_revision,
            "kind": self.kind,
            "color": self.color,
            "quote": self.quote,
            "note": self.note,
            "rects": [r.to_list() for r in self.rects],
            "source_anchor": self.source_anchor,
            "selectors": [selector.to_dict() for selector in self.selectors],
            "resolution": self.resolution,
            "author": self.author,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Annotation":
        kind = str(data.get("kind") or "highlight")
        color = str(data.get("color") or DEFAULT_ANNOTATION_COLOR)
        rects = tuple(
            rect
            for rect in (Rect.from_any(raw) for raw in (data.get("rects") or []))
            if rect is not None and not rect.is_degenerate
        )
        return cls(
            annotation_id=str(data.get("annotation_id") or ""),
            locator=max(1, int(data.get("locator") or 1)),
            material_revision=max(1, int(data.get("material_revision") or 1)),
            kind=(kind if kind in ("highlight", "underline", "note", "citation") else "highlight"),  # type: ignore[arg-type]
            color=color if color in ANNOTATION_COLORS else DEFAULT_ANNOTATION_COLOR,
            quote=str(data.get("quote") or ""),
            note=str(data.get("note") or ""),
            rects=rects,
            source_anchor=str(data.get("source_anchor") or ""),
            selectors=parse_text_selectors(data.get("selectors")),
            resolution=(
                data["resolution"]
                if data.get("resolution") in ("resolved", "unresolved", "ambiguous")
                else "resolved"
            ),
            author=str(data.get("author") or "user"),
            created_at=float(data.get("created_at") or 0.0),
            updated_at=float(data.get("updated_at") or 0.0),
        )


@dataclass(frozen=True, slots=True)
class ReadingBookmark:
    """A place in a material the reader chose to keep.

    Distinct from the reading position, which the reader never asks for: that
    is one automatically-updated "where I got to", overwritten every time they
    move. A bookmark is deliberate and plural — the three passages worth
    coming back to in a 400-page book — so it is addressed by its own id and
    carries a label.

    The label is optional. An empty one means "this page", and the reader sees
    the outline heading for that locator instead of a name they had to invent
    before they were allowed to save the spot.
    """

    bookmark_id: str
    locator: int
    label: str = ""
    # Opaque renderer-native position, for formats where the locator alone is
    # coarse. EPUB clients store a CFI here, exactly as annotations do.
    source_anchor: str = ""
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "bookmark_id": self.bookmark_id,
            "locator": self.locator,
            "label": self.label,
            "source_anchor": self.source_anchor,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReadingBookmark":
        return cls(
            bookmark_id=str(data.get("bookmark_id") or ""),
            locator=max(1, int(data.get("locator") or 1)),
            label=str(data.get("label") or ""),
            source_anchor=str(data.get("source_anchor") or ""),
            created_at=float(data.get("created_at") or 0.0),
        )


@dataclass(frozen=True, slots=True)
class ReadingPosition:
    """Last durable viewport for a material."""

    locator: int = 1
    source_anchor: str = ""
    percentage: float = 0.0
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "locator": self.locator,
            "source_anchor": self.source_anchor,
            "percentage": self.percentage,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReadingPosition":
        return cls(
            locator=max(1, int(data.get("locator") or 1)),
            source_anchor=str(data.get("source_anchor") or ""),
            percentage=min(1.0, max(0.0, float(data.get("percentage") or 0.0))),
            updated_at=float(data.get("updated_at") or 0.0),
        )


__all__ = [
    "ANNOTATION_COLORS",
    "DEFAULT_ANNOTATION_COLOR",
    "Annotation",
    "AnnotationKind",
    "AnnotationResolution",
    "ContentFormat",
    "MaterialManifest",
    "MaterialNotFound",
    "OutlineEntry",
    "ReadingBookmark",
    "ReadingError",
    "ReadingPosition",
    "ReadingUpgradeConflict",
    "RenderMode",
    "Rect",
    "SearchHit",
    "TextPositionSelector",
    "TextQuoteSelector",
    "TextSelector",
    "TextSelectorType",
    "UnitKind",
    "UnitReference",
]
