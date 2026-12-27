"""Whole-page raster fallback for the reading viewport.

Slide-exported PDFs draw their figures as vectors, so ``page.get_images()``
yields only shadow fragments and a vision model has nothing to read. When the
open page carries enough vector primitives, rasterising the whole page — figure
labels and all — into one JPEG is the only way a vision model sees the figure.

The rules live here, in the reading engine, rather than in
``services.session``: the per-turn attachment injection and the capability's
viewport narration share one implementation, and the reading layer never has to
import back into ``services``. Best-effort throughout — every failure degrades
to "no render" so a page quirk can never break a turn.
"""

from __future__ import annotations

from collections import OrderedDict
import logging
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from deeptutor.reading.store import ReadingStore

logger = logging.getLogger(__name__)

#: Page raster DPI for the "whole page is drawn" fallback. 110 dpi at JPEG
#: quality 82 measures ~132 KB / 60-80 ms per page — small enough to ride along
#: with every turn, sharp enough to read the figure labels.
PAGE_RENDER_DPI = 110

#: A page with at least this many vector drawing objects is a diagram page
#: (slide exports hit 40+; prose-only pages stay at 0-7), so a full-page
#: render adds signal instead of duplicating the text channel.
PAGE_RENDER_MIN_DRAWINGS = 8


def page_render_record(material_id: str, locator: int) -> dict | None:
    """Render the locator's page to a JPEG when it is mainly drawn.

    Returns one attachment record shaped like the session's embedded-image
    records, or ``None`` when the material has no raw PDF, the locator is out
    of range, or the page has too few vector primitives (prose-only pages are
    already covered by the text channel, so rendering them is wasted work).
    Any failure logs and returns ``None``.
    """
    try:
        if not material_id or locator <= 0:
            return None
        import base64

        from deeptutor.reading import ReadingStore
        from deeptutor.services.pdf_backend import open_pdf

        raw = ReadingStore().render_path(material_id)
        if raw is None or raw.suffix.lower() != ".pdf" or not raw.is_file():
            return None
        with open_pdf(raw) as doc:
            if not 1 <= locator <= doc.page_count:
                return None
            page = doc[locator - 1]
            if page.drawing_count() < PAGE_RENDER_MIN_DRAWINGS:
                return None
            image_bytes = page.render_jpeg(dpi=PAGE_RENDER_DPI, quality=82)
        return {
            "type": "image",
            "url": "",
            "base64": base64.b64encode(image_bytes).decode("ascii"),
            "filename": f"{raw.stem}-page-{locator}.jpg",
            "mime_type": "image/jpeg",
            "id": f"rp-{material_id[:12]}-{locator}",
            "embedded": True,
        }
    except Exception:
        logger.warning("reading page render failed", exc_info=True)
        return None


def page_has_render(material_id: str, locator: int) -> bool:
    """Whether the locator's page qualifies for a full-page render (probe only).

    Same gate as :func:`page_render_record` — raw PDF and enough vector
    primitives — without paying the rasterisation, so capability narration can
    mention the page image cheaply. Failures return ``False``.
    """
    try:
        if not material_id or locator <= 0:
            return False
        from deeptutor.reading import ReadingStore
        from deeptutor.services.pdf_backend import open_pdf

        raw = ReadingStore().render_path(material_id)
        if raw is None or raw.suffix.lower() != ".pdf" or not raw.is_file():
            return False
        with open_pdf(raw) as doc:
            if not 1 <= locator <= doc.page_count:
                return False
            return doc[locator - 1].drawing_count() >= PAGE_RENDER_MIN_DRAWINGS
    except Exception:
        logger.warning("reading page render probe failed", exc_info=True)
        return False


# Small, in-memory only. Authorization and source state are rechecked on every lookup.
_REGION_CACHE: OrderedDict[tuple[Any, ...], bytes] = OrderedDict()
_REGION_LOCK = threading.Lock()


def render_studio_region_png(
    material_id: str,
    locator: int,
    *,
    clip_norm: tuple[float, float, float, float] | Any | None = None,
    crop_norm_01: tuple[float, float, float, float] | Any | None = None,
    dpi: float = 300.0,
    max_pixels: int = 12_000_000,
    respect_backpressure: bool = True,
    store: ReadingStore | None = None,
) -> bytes | None:
    """High-DPI PNG region render bypass for Asset Studio (leaves PAGE_RENDER_DPI=110 untouched)."""
    try:
        if not material_id or locator <= 0:
            return None
        from deeptutor.reading import ReadingStore
        from deeptutor.services.pdf_backend import PdfRect, open_pdf

        reading_store = store if store is not None else ReadingStore()
        raw = reading_store.render_path(material_id)
        if raw is None or raw.suffix.lower() != ".pdf" or not raw.is_file():
            return None

        norm_input = clip_norm if clip_norm is not None else crop_norm_01
        clip_rect: PdfRect | None = None
        if norm_input is not None:
            if isinstance(norm_input, PdfRect):
                clip_rect = norm_input
            else:
                x0, y0, x1, y1 = (float(v) for v in norm_input)
                x0 = max(0.0, min(1.0, x0))
                y0 = max(0.0, min(1.0, y0))
                x1 = max(0.0, min(1.0, x1))
                y1 = max(0.0, min(1.0, y1))
                if x1 <= x0 or y1 <= y0:
                    return None
                clip_rect = PdfRect(x0, y0, x1, y1)

        key = None
        if clip_rect is not None and isinstance(reading_store, ReadingStore):
            from deeptutor.multi_user.context import current_account_id
            from deeptutor.multi_user.learning_access import assert_learning_material
            from deeptutor.services.workspace.context import current_workspace_id

            assert_learning_material(material_id)
            manifest = reading_store.manifest(material_id)
            stat = raw.stat()
            key = (
                current_account_id(),
                current_workspace_id(),
                material_id,
                manifest.source_hash,
                manifest.revision,
                locator,
                clip_rect.bounds,
                raw.resolve(),
                stat.st_ino,
                stat.st_mtime_ns,
                stat.st_size,
                float(dpi),
                int(max_pixels),
                respect_backpressure,
            )
            with _REGION_LOCK:
                cached = _REGION_CACHE.get(key)
                if cached is not None:
                    _REGION_CACHE.move_to_end(key)
                    return cached

        # Interactive crops must not occupy the PDF or a worker indefinitely.
        # A large resident document can itself keep the host in PRESSURE.
        if respect_backpressure:
            from deeptutor.runtime.resource_guard import NORMAL, PRESSURE, get_resource_guard

            guard = get_resource_guard()
            if guard.level == PRESSURE:
                guard.wait_background_slot_sync(timeout=0.25)
            level = guard.level
            if level == PRESSURE:
                max_pixels = min(int(max_pixels), 1_500_000)
                # Never reuse the lower-resolution fallback after memory recovers.
                key = None
            elif level != NORMAL:
                return None
        with open_pdf(raw) as doc:
            if not 1 <= locator <= doc.page_count:
                return None
            page = doc[locator - 1]
            data = page.render_png(
                dpi=float(dpi),
                clip_norm=clip_rect,
                max_pixels=int(max_pixels),
                respect_backpressure=False,  # already gated before opening the file
            )
        if key is not None and data and len(data) <= 2_000_000:
            with _REGION_LOCK:
                _REGION_CACHE[key] = data
                _REGION_CACHE.move_to_end(key)
                while len(_REGION_CACHE) > 8:
                    _REGION_CACHE.popitem(last=False)
        return data
    except Exception:
        logger.warning("studio region render failed", exc_info=True)
        return None
