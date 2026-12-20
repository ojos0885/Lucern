"""Immersive reading engine — materials, locators, annotations, export.

A *material* is a file the user reads: it is cut once into **units** and stored
per-unit, so every later operation addresses it by **locator** (a 1-indexed unit
number that means page / chapter / slide / section depending on the format).
That one abstraction is what lets a model cite "page 12" and the reader scroll
to page 12 without either side knowing the file is a PDF.

Layering, bottom-up — each layer depends only on the ones above it in this list:

* :mod:`.models` — dataclasses and errors. No I/O, no imports from siblings.
* :mod:`.extract` — file → units. The only module that knows about formats.
* :mod:`.search` — pure locator-addressed matching over ``(locator, text)``.
* :mod:`.store` — durable per-material layout, atomic writes, annotations.
* :mod:`.service` — the composition callers use (read / search / outline /
  quote verification).
* :mod:`.export` — the annotated artefacts a user can take away.

Nothing here imports the chat loop, the tool registry or FastAPI, so the engine
is testable on its own and the capability that drives it
(:mod:`deeptutor.capabilities.reading`) stays a thin shell.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

# Lazy desktop routers may import this package and its model submodule on
# different threads. Do not wait on a sibling while holding the package's
# import lock. Preserve the public imports for callers and type checkers.
if TYPE_CHECKING:
    from deeptutor.reading.catalog_models import (
        IngestionStatus,
        MaterialRecord,
        ReadingSessionRecord,
        SourceKind,
        WorkspaceRecord,
        WorkspaceTab,
    )
    from deeptutor.reading.catalog_store import ReadingCatalogStore
    from deeptutor.reading.epub_bilingual import (
        create_epub_pairing,
        delete_epub_pairing,
        list_epub_pairings,
        recommend_epub_candidates,
    )
    from deeptutor.reading.export import ExportFormat, ExportResult, export_material
    from deeptutor.reading.extract import Extraction, extract_material
    from deeptutor.reading.models import (
        ANNOTATION_COLORS,
        Annotation,
        AnnotationKind,
        MaterialManifest,
        MaterialNotFound,
        OutlineEntry,
        ReadingBookmark,
        ReadingError,
        ReadingPosition,
        ReadingUpgradeConflict,
        Rect,
        RenderMode,
        SearchHit,
        TextPositionSelector,
        TextQuoteSelector,
        TextSelector,
        UnitKind,
        UnitReference,
    )
    from deeptutor.reading.search import SearchResult, search_units
    from deeptutor.reading.service import (
        QuoteCheck,
        RenderedUnits,
        format_outline,
        material_summary,
        parse_locators,
        render_outline,
        render_units,
        search_material,
        unit_timestamps,
        verify_quote,
    )
    from deeptutor.reading.store import ReadingStore, content_hash

__all__ = [
    "ANNOTATION_COLORS",
    "Annotation",
    "AnnotationKind",
    "ExportFormat",
    "ExportResult",
    "Extraction",
    "IngestionStatus",
    "MaterialRecord",
    "MaterialManifest",
    "MaterialNotFound",
    "OutlineEntry",
    "QuoteCheck",
    "ReadingError",
    "ReadingCatalogStore",
    "ReadingBookmark",
    "ReadingPosition",
    "ReadingSessionRecord",
    "ReadingUpgradeConflict",
    "ReadingStore",
    "Rect",
    "RenderedUnits",
    "SearchHit",
    "SearchResult",
    "SourceKind",
    "RenderMode",
    "TextPositionSelector",
    "TextQuoteSelector",
    "TextSelector",
    "UnitKind",
    "UnitReference",
    "WorkspaceRecord",
    "WorkspaceTab",
    "content_hash",
    "create_epub_pairing",
    "delete_epub_pairing",
    "export_material",
    "extract_material",
    "format_outline",
    "list_epub_pairings",
    "material_summary",
    "parse_locators",
    "render_outline",
    "recommend_epub_candidates",
    "render_units",
    "unit_timestamps",
    "search_material",
    "search_units",
    "verify_quote",
]

_MODULES = {
    "ExportFormat": "export",
    "ExportResult": "export",
    "Extraction": "extract",
    "IngestionStatus": "catalog_models",
    "MaterialRecord": "catalog_models",
    "QuoteCheck": "service",
    "ReadingCatalogStore": "catalog_store",
    "ReadingSessionRecord": "catalog_models",
    "ReadingStore": "store",
    "RenderedUnits": "service",
    "SearchResult": "search",
    "SourceKind": "catalog_models",
    "WorkspaceRecord": "catalog_models",
    "WorkspaceTab": "catalog_models",
    "content_hash": "store",
    "create_epub_pairing": "epub_bilingual",
    "delete_epub_pairing": "epub_bilingual",
    "export_material": "export",
    "extract_material": "extract",
    "format_outline": "service",
    "list_epub_pairings": "epub_bilingual",
    "material_summary": "service",
    "parse_locators": "service",
    "recommend_epub_candidates": "epub_bilingual",
    "render_outline": "service",
    "render_units": "service",
    "search_material": "service",
    "search_units": "search",
    "unit_timestamps": "service",
    "verify_quote": "service",
}


def __getattr__(name: str):
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = _MODULES.get(name, "models")
    value = getattr(import_module(f"{__name__}.{module}"), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
