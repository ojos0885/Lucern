"""Public PDF value objects. Importing these does not initialize a native library."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
import math
from typing import Any, Protocol

from .structure_types import ExtractedPdfImage, PageGeometry, PdfImageRef


class PdfReadError(RuntimeError):
    """The document or requested PDF operation could not be read safely."""


class PdfEncryptedError(PdfReadError):
    """The document requires a password."""


@dataclass(frozen=True, slots=True)
class PdfRect:
    """Visual coordinates in points, from the top left, or fractions for clip_norm."""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return self.x0, self.y0, self.x1, self.y1

    def intersection(self, other: PdfRect) -> PdfRect:
        return PdfRect(
            max(self.x0, other.x0),
            max(self.y0, other.y0),
            min(self.x1, other.x1),
            min(self.y1, other.y1),
        )

    def union(self, other: PdfRect) -> PdfRect:
        return PdfRect(
            min(self.x0, other.x0),
            min(self.y0, other.y0),
            max(self.x1, other.x1),
            max(self.y1, other.y1),
        )

    def contains(self, other: PdfRect, tolerance: float = 0.0) -> bool:
        return (
            self.x0 - tolerance <= other.x0
            and self.y0 - tolerance <= other.y0
            and self.x1 + tolerance >= other.x1
            and self.y1 + tolerance >= other.y1
        )

    def normalized(self, page: PdfRect) -> PdfRect:
        if not page.width or not page.height:
            raise PdfReadError("Empty page bounds")
        return PdfRect(
            (self.x0 - page.x0) / page.width,
            (self.y0 - page.y0) / page.height,
            (self.x1 - page.x0) / page.width,
            (self.y1 - page.y0) / page.height,
        )

    def in_page(self, page: PdfRect) -> PdfRect:
        if not all(math.isfinite(v) for v in self.bounds):
            raise PdfReadError("Non-finite PDF crop")
        return PdfRect(
            page.x0 + self.x0 * page.width,
            page.y0 + self.y0 * page.height,
            page.x0 + self.x1 * page.width,
            page.y0 + self.y1 * page.height,
        ).intersection(page)


@dataclass(frozen=True, slots=True)
class TextLine:
    text: str
    bbox: PdfRect
    max_font_size: float


@dataclass(frozen=True, slots=True)
class TextBlock:
    text: str
    bbox: PdfRect


@dataclass(frozen=True, slots=True)
class TocEntry:
    level: int
    title: str
    page: int  # Physical PDF page, one-based.


@dataclass(frozen=True, slots=True)
class PdfLink:
    bbox: PdfRect
    target_index: int  # Zero-based.
    target_y: float | None = None


@dataclass(frozen=True, slots=True)
class ImagePlacement:
    bbox: PdfRect
    width: int
    height: int


class PdfPage(Protocol):
    """A read-only page in the rotated CropBox coordinate system."""

    index: int

    @property
    def rect(self) -> PdfRect: ...
    @property
    def rotation(self) -> int: ...
    def page_label(self) -> str: ...
    def extract_text(
        self, *, clip_norm: PdfRect | None = None, sort: bool = False, safe: bool = True
    ) -> str: ...
    def text_layout(self) -> tuple[str, list[TextLine], list[TextBlock]]: ...
    def text_lines(self, *, clip_norm: PdfRect | None = None) -> list[TextLine]: ...
    def text_blocks(
        self, *, clip_norm: PdfRect | None = None, safe: bool = True
    ) -> list[TextBlock]: ...
    def render_png(
        self,
        *,
        dpi: float = 144,
        clip_norm: PdfRect | None = None,
        max_pixels: int | None = None,
        rotate_override: int | None = None,
    ) -> bytes: ...
    def render_jpeg(
        self,
        *,
        dpi: float = 110,
        quality: int = 82,
        clip_norm: PdfRect | None = None,
        max_pixels: int | None = None,
        rotate_override: int | None = None,
    ) -> bytes: ...
    def image_placements(self) -> tuple[ImagePlacement, ...]: ...
    def image_count(self) -> int: ...
    def drawing_count(self) -> int: ...
    def internal_links(self) -> list[PdfLink]: ...
    def visual_primitives(self) -> dict[str, list[dict[str, Any]]]: ...
    def ocr_signals(self) -> dict[str, float]: ...
    def inspect_ocr_signals(self) -> dict[str, float]: ...
    def inspect_visual_primitives(
        self, *, visible_only: bool = True
    ) -> dict[str, list[dict[str, Any]]]: ...


class PdfDocument(Protocol):
    """Owned document handle returned by open_pdf and open_pdf_bytes."""

    page_count: int
    is_encrypted: bool

    @property
    def metadata(self) -> dict[str, str]: ...
    def __enter__(self) -> PdfDocument: ...
    def __exit__(self, *exc: object) -> None: ...
    def close(self) -> None: ...
    def __len__(self) -> int: ...
    def __iter__(self) -> Iterator[PdfPage]: ...
    def __getitem__(self, index: int) -> PdfPage: ...
    def toc(self) -> list[TocEntry]: ...
    def page_labels(self) -> list[str]: ...
    def inspect_geometry(self, index: int) -> PageGeometry: ...
    def image_refs(self, index: int) -> tuple[PdfImageRef, ...]: ...
    def extract_image(self, ref: PdfImageRef) -> ExtractedPdfImage | None: ...
    def extract_images_lowmem(
        self, index: int, *, min_px: int = 64, max_images: int = 12
    ) -> list[ExtractedPdfImage]: ...
    def image_raw_hashes(self, index: int) -> list[str]: ...
    def has_inline_images(self, index: int) -> bool: ...


def is_native_pdf_extractor(tag: str | None) -> bool:
    return tag in {"pymupdf", "pdfbackend"}


def is_scan_pending_extractor(tag: str | None) -> bool:
    return tag in {"pymupdf+scan_pending", "pdfbackend+scan_pending"}


def is_indexed_ocr_extractor(tag: str | None) -> bool:
    return tag in {"pymupdf+indexed_ocr", "pdfbackend+indexed_ocr"}
