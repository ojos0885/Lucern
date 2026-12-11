"""Lucern PDF boundary. Native libraries load only when a PDF is opened."""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

from .structure_types import ExtractedPdfImage, PageGeometry, PdfAnnotationSpec, PdfImageRef
from .types import (
    ImagePlacement,
    PdfDocument,
    PdfEncryptedError,
    PdfLink,
    PdfPage,
    PdfReadError,
    PdfRect,
    TextBlock,
    TextLine,
    TocEntry,
    is_indexed_ocr_extractor,
    is_native_pdf_extractor,
    is_scan_pending_extractor,
)


def open_pdf(path: str | Path) -> PdfDocument:
    from .pdfium_engine import PdfDocument as PdfiumDocument

    return PdfiumDocument(Path(path))


def open_pdf_bytes(data: bytes) -> PdfDocument:
    from .pdfium_engine import PdfDocument as PdfiumDocument

    return PdfiumDocument(data)


def __getattr__(name: str):
    modules = {
        "export_annotated_pdf_bytes": ".annotations",
        "extract_pdfium_layout_blocks": ".pdfium_engine",
        "merge_pdf_overlays": ".pypdf_ops",
        "scale_pdf_pages": ".pypdf_ops",
        "write_cropped_single_page_pdf": ".pypdf_ops",
    }
    if name not in modules:
        raise AttributeError(name)
    return getattr(import_module(modules[name], __name__), name)


__all__ = [
    "ExtractedPdfImage",
    "ImagePlacement",
    "PageGeometry",
    "PdfAnnotationSpec",
    "PdfDocument",
    "PdfEncryptedError",
    "PdfImageRef",
    "PdfLink",
    "PdfPage",
    "PdfReadError",
    "PdfRect",
    "TextBlock",
    "TextLine",
    "TocEntry",
    "export_annotated_pdf_bytes",
    "extract_pdfium_layout_blocks",
    "is_indexed_ocr_extractor",
    "is_native_pdf_extractor",
    "is_scan_pending_extractor",
    "merge_pdf_overlays",
    "open_pdf",
    "open_pdf_bytes",
    "scale_pdf_pages",
    "write_cropped_single_page_pdf",
]
