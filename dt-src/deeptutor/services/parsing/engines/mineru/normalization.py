"""Opt-in working copies for abnormally small, high-density scanned pages.

The source is never rewritten. This preserves compressed image/soft-mask
streams, not arbitrary PDF signatures or interactive-document semantics.
Rotated, cropped, annotated, vector, and non-default UserUnit pages are skipped.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import logging
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from .config import MinerUConfig, MinerUError

POLICY = "tiny-scan-v1"
logger = logging.getLogger(__name__)


def _plan(source: Path) -> list[tuple[int, float]]:
    from deeptutor.services.pdf_backend import PdfEncryptedError, open_pdf

    changes: list[tuple[int, float]] = []
    try:
        with open_pdf(source) as document:
            if document.is_encrypted:
                return changes
            for index in range(document.page_count):
                page = document[index]
                geom = document.inspect_geometry(index)
                rect = page.rect
                if (
                    geom.rotation or geom.crop_box != geom.media_box or geom.user_unit != 1
                    or geom.has_annotations or min(rect.width, rect.height) <= 0
                    or max(rect.width, rect.height) >= 144
                    or not 0.4 <= rect.width / rect.height <= 2.5
                    or page.extract_text(safe=True).strip() or page.drawing_count()
                ):
                    continue
                sizes = {(ref.width, ref.height) for ref in document.image_refs(index)}
                if not sizes or document.has_inline_images(index):
                    continue
                for image in page.image_placements():
                    box = image.bbox
                    if (image.width, image.height) not in sizes or min(box.width, box.height) <= 0:
                        continue
                    intersection = box.intersection(rect)
                    coverage = intersection.width * intersection.height / (rect.width * rect.height)
                    density = min(image.width, image.height) * 72 / max(box.width, box.height)
                    if min(image.width, image.height) >= 1000 and coverage >= 0.8 and density >= 1200:
                        changes.append((index, 768 / max(rect.width, rect.height)))
                        break
    except PdfEncryptedError:
        return []
    return changes


def _image_streams(path: Path) -> list[list[str]]:
    from deeptutor.services.pdf_backend import open_pdf

    with open_pdf(path) as document:
        return [document.image_raw_hashes(index) for index in range(document.page_count)]


@contextmanager
def working_copy(
    source: Path,
    output: Path,
    config: MinerUConfig,
    on_progress: Callable[[str], None] | None = None,
) -> Iterator[Path]:
    url = urlsplit(config.api_base_url)
    if (
        not config.normalize_tiny_scans
        or not config.is_cloud
        or source.suffix.lower() != ".pdf"
        or url.scheme != "https"
        or url.hostname not in {"mineru.net", "www.mineru.net"}
    ):
        yield source
        return
    changes = _plan(source)
    if not changes:
        yield source
        return

    from deeptutor.services.pdf_backend import scale_pdf_pages

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mineru-normalized-", dir=output.parent) as tmp:
        target = Path(tmp) / source.name
        before = _image_streams(source)
        scale_pdf_pages(source, changes, target)
        if _image_streams(target) != before:
            raise MinerUError("PDF normalization changed image streams; refusing upload")
        if on_progress:
            try:
                on_progress(
                    f"MinerU: normalized {len(changes)} tiny scanned page(s) in a temporary copy"
                )
            except Exception:
                logger.debug("Normalization progress callback failed", exc_info=True)
        yield target
