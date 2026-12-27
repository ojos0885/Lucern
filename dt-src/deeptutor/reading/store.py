"""On-disk store for reading materials and their annotations.

Layout, one directory per extracted content::

    <root>/<content_id>/
        manifest.json        # MaterialManifest
        outline.json         # OutlineEntry rows (document's own, or synthesised)
        units/0001.txt       # one file per locator
        raw/<filename>       # the original bytes, for the faithful viewer
        annotations/<material_id>.json
        positions/<material_id>.json

One file per unit is the point of the layout: ``read_material(locator=12)``
opens one small file instead of deserialising the whole document, so a 600-page
PDF costs the same per read as a 3-page one.

``content_id`` is the content hash, so extracted units and source bytes are
shared. Catalog ``material_id`` values identify independent titles, annotations,
and reading positions over that shared content.

Writes go through :func:`_atomic_write` (temp file in the same directory, then
``os.replace``) under a per-material re-entrant lock, so a concurrent annotation
save and export can never observe a half-written JSON file — the failure mode
that produced the corrupted-notebook reports.
"""

from __future__ import annotations

from collections import OrderedDict
from contextlib import closing, contextmanager
from dataclasses import replace as dataclass_replace
import hashlib
import json
import logging
import os
from pathlib import Path
import posixpath
import re
import shutil
import sqlite3
import threading
import time
from typing import Any, Iterator, Literal, Mapping, Sequence
import uuid

from deeptutor.reading.extract import (
    MARKDOWN_SUFFIXES,
    PreparedPdf,
    extract_material,
    synthesise_outline,
)
from deeptutor.reading.models import (
    MAX_TEXT_SELECTOR_CHARS,
    Annotation,
    MaterialManifest,
    MaterialNotFound,
    OutlineEntry,
    ReadingBookmark,
    ReadingError,
    ReadingPosition,
    ReadingUpgradeConflict,
    TextPositionSelector,
    TextQuoteSelector,
    TextSelector,
    UnitReference,
)
from deeptutor.services.file_io import atomic_write_text as _atomic_write
from deeptutor.services.path_service import get_path_service
from deeptutor.services.pdf_backend.types import is_indexed_ocr_extractor
from deeptutor.services.session.selection_grounding import rendered_markdown_text

logger = logging.getLogger(__name__)

MANIFEST_NAME = "manifest.json"
OUTLINE_NAME = "outline.json"
ANNOTATIONS_NAME = "annotations.json"
POSITION_NAME = "position.json"
ANNOTATIONS_DIR = "annotations"
POSITIONS_DIR = "positions"
BOOKMARKS_DIR = "bookmarks"
# A ceiling rather than a design limit: bookmarks are a short list a reader
# scans, and the file is rewritten whole on every change.
MAX_BOOKMARKS = 200
UNIT_REFS_NAME = "unit_refs.json"
UNITS_DIR = "units"
RAW_DIR = "raw"
MEDIA_DIR = "media"
MEDIA_INDEX_NAME = "media.json"
KEYFRAMES_DIR = "keyframes"
RENDER_DIR = "render"
ASSETS_DIR = "assets"
REVISIONS_DIR = "revisions"

# Both content hashes and separately minted catalog ids are path-safe. Content
# directories themselves remain hashes only (legacy sidecar ids also tolerated).
_CONTENT_ID_RE = re.compile(r"^[0-9a-f]{8,64}$")
_MATERIAL_ID_RE = re.compile(
    r"^(?:[0-9a-f]{8,64}|rm_[0-9a-f]{12}|bili_bv[0-9a-z]{10}_p\d{1,3}|lec_[a-z0-9_]+_[0-9a-f]{8,16}_p\d{1,3})$"
)
_ID_LENGTH = 16

# Hard ceiling on how much unit text one tool call may return, so a model asking
# for "1-400" cannot blow the turn's context budget. The tool reports the
# truncation rather than silently trimming.
MAX_READ_CHARS = 60_000


def _normalise_selector_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _find_quote_span(text: str, selector: TextQuoteSelector) -> tuple[int, int] | None:
    """Resolve a quote while preserving offsets into the unnormalised source."""

    words = re.findall(r"\S+", selector.exact)
    if not words:
        return None
    pattern = re.compile(r"\s+".join(re.escape(word) for word in words))
    for match in pattern.finditer(text):
        span = (match.start(), match.end())
        if _quote_context_matches(text, span, selector):
            return span
    return None


def _quote_context_matches(
    text: str,
    span: tuple[int, int],
    selector: TextQuoteSelector,
) -> bool:
    wanted_prefix = _normalise_selector_text(selector.prefix)
    wanted_suffix = _normalise_selector_text(selector.suffix)
    preceding = _normalise_selector_text(text[: span[0]])
    following = _normalise_selector_text(text[span[1] :])
    return (not wanted_prefix or preceding.endswith(wanted_prefix)) and (
        not wanted_suffix or following.startswith(wanted_suffix)
    )


def _find_all_quote_spans(text: str, selector: TextQuoteSelector) -> list[tuple[int, int]]:
    """All spans matching the quote, preferring context-filtered matches.

    When the quote occurs multiple times but only once carries the stored
    prefix/suffix context, only the contextual hit is returned — the other
    occurrences are coincidence. When context eliminates everything (the
    surrounding text shifted), the raw occurrences are returned so the caller
    can still distinguish a unique reflow from true ambiguity.
    """
    words = re.findall(r"\S+", selector.exact)
    if not words:
        return []
    pattern = re.compile(r"\s+".join(re.escape(word) for word in words))
    all_spans = [match.span() for match in pattern.finditer(text)]
    contextual = [span for span in all_spans if _quote_context_matches(text, span, selector)]
    return contextual if contextual else all_spans


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        logger.warning("Unreadable reading-store file: %s", path, exc_info=True)
        return None


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:_ID_LENGTH]


_STAT_CACHE_LOCK = threading.RLock()
_CATALOG_ROW_CACHE: OrderedDict[
    tuple[str, str], tuple[tuple[int, int, int, int], dict[str, Any] | None]
] = OrderedDict()
_MANIFEST_CACHE: OrderedDict[
    tuple[str, str], tuple[tuple[int, int, int, int, int, int], MaterialManifest]
] = OrderedDict()
_CATALOG_CACHE_MAXSIZE = 1024
_MANIFEST_CACHE_MAXSIZE = 512


def _file_stat_sig(path: Path) -> tuple[int, int]:
    try:
        st = path.stat()
        return (int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return (0, 0)


def _catalog_stat_sig(root: Path) -> tuple[int, int, int, int]:
    return (
        *_file_stat_sig(root / "_catalog.sqlite3"),
        *_file_stat_sig(root / "_catalog.sqlite3-wal"),
    )


def _invalidate_reading_store_cache(
    root: Path | None = None, material_id: str | None = None
) -> None:
    with _STAT_CACHE_LOCK:
        if root is None:
            _CATALOG_ROW_CACHE.clear()
            _MANIFEST_CACHE.clear()
            return
        root_key = str(root)
        if material_id is None:
            for cache in (_CATALOG_ROW_CACHE, _MANIFEST_CACHE):
                for key in [k for k in cache if k[0] == root_key]:
                    cache.pop(key, None)
            return
        mid = str(material_id).strip().lower()
        _CATALOG_ROW_CACHE.pop((root_key, mid), None)
        _MANIFEST_CACHE.pop((root_key, mid), None)


def clear_reading_store_cache() -> None:
    """Clear process-local catalog/manifest mtime_ns caches (used in tests)."""
    _invalidate_reading_store_cache()


class ReadingStore:
    """Materials and annotations for one user's workspace."""

    def __init__(self, root: Path | str | None = None) -> None:
        from deeptutor.services.workspace.context import get_workspace_scope

        self._root_override = (
            Path(root)
            if root is not None
            else (
                get_path_service().get_workspace_feature_dir("reading")
                if get_workspace_scope() is not None
                else None
            )
        )
        self._locks_guard = threading.Lock()
        self._locks: dict[str, threading.RLock] = {}

    # -- paths ------------------------------------------------------------

    @property
    def root(self) -> Path:
        """The materials root, resolved lazily.

        Lazy so tests (and the pure-engine tests especially) can construct a
        store against a temp dir without booting the path service, and so a
        per-user path service installed after construction is still honoured.
        """
        if self._root_override is not None:
            return self._root_override
        return get_path_service().get_workspace_feature_dir("reading")

    def _dir(self, material_id: str) -> Path:
        return self.root / self._content_id(material_id)

    @staticmethod
    def _validate_id(material_id: str) -> str:
        candidate = str(material_id or "").strip().lower()
        if not _MATERIAL_ID_RE.match(candidate):
            raise ReadingError(f"invalid material id: {material_id!r}")
        return candidate

    def _catalog_row(self, material_id: str) -> sqlite3.Row | dict[str, Any] | None:
        db_path = self.root / "_catalog.sqlite3"
        sig = _catalog_stat_sig(self.root)
        if sig[:2] == (0, 0):
            return None
        root_key = str(self.root)
        cache_key = (root_key, material_id)
        with _STAT_CACHE_LOCK:
            cached = _CATALOG_ROW_CACHE.get(cache_key)
            if cached is not None and cached[0] == sig:
                _CATALOG_ROW_CACHE.move_to_end(cache_key)
                return dict(cached[1]) if cached[1] is not None else None
        try:
            from deeptutor.services.storage.sqlite_conn import connect_sqlite

            with closing(connect_sqlite(db_path, timeout=30.0, row_factory=sqlite3.Row)) as conn:
                row = conn.execute(
                    "SELECT * FROM reading_materials WHERE material_id = ?",
                    (material_id,),
                ).fetchone()
            row_dict = dict(row) if row is not None else None
            if _catalog_stat_sig(self.root) == sig:
                with _STAT_CACHE_LOCK:
                    _CATALOG_ROW_CACHE[cache_key] = (sig, row_dict)
                    _CATALOG_ROW_CACHE.move_to_end(cache_key)
                    while len(_CATALOG_ROW_CACHE) > _CATALOG_CACHE_MAXSIZE:
                        _CATALOG_ROW_CACHE.popitem(last=False)
            return dict(row_dict) if row_dict is not None else None
        except sqlite3.Error:
            logger.warning(
                "Could not resolve reading catalog material %s", material_id, exc_info=True
            )
            return None

    def _content_id(self, material_id: str) -> str:
        resolved_id = self._validate_id(material_id)
        row = self._catalog_row(resolved_id)
        content_id = str(row["content_id"] if row else resolved_id).strip().lower()
        if not _CONTENT_ID_RE.fullmatch(content_id):
            if content_id.startswith(("bili_", "lec_")) and _MATERIAL_ID_RE.match(content_id):
                return content_id
            raise ReadingError(f"invalid content id for material {material_id!r}")
        return content_id

    def has_manifest(self, material_id: str) -> bool:
        try:
            content_id = self._content_id(material_id)
        except ReadingError:
            return False
        return self._load_manifest(content_id) is not None

    def _state_path(self, material_id: str, state_dir: str) -> Path:
        resolved_id = self._validate_id(material_id)
        return self._dir(resolved_id) / state_dir / f"{resolved_id}.json"

    def _legacy_state_path(self, material_id: str, filename: str) -> Path | None:
        resolved_id = self._validate_id(material_id)
        content_id = self._content_id(resolved_id)
        return self.root / content_id / filename if resolved_id == content_id else None

    @staticmethod
    def _unit_file(
        material_dir: Path, locator: int, *, manifest: MaterialManifest | None = None
    ) -> Path:
        if manifest is None:
            data = _read_json(material_dir / MANIFEST_NAME)
            manifest = MaterialManifest.from_dict(data) if isinstance(data, dict) else None
        if manifest is not None and manifest.text_revision:
            if manifest.text_revision != manifest.revision or not re.fullmatch(
                r"[0-9a-f]{32}", manifest.page_repair_id
            ):
                raise ReadingError("Invalid page-repair snapshot identity")
            material_dir = (
                material_dir
                / ".page-revisions"
                / (f"{manifest.text_revision:06d}-{manifest.page_repair_id}")
            )
        return material_dir / UNITS_DIR / f"{locator:04d}.txt"

    @contextmanager
    def _locked(self, material_id: str) -> Iterator[None]:
        from deeptutor.reading.material_lock import material_lock

        lock_id = self._content_id(material_id)
        with material_lock(self.root, lock_id):
            yield

    # -- ingest -----------------------------------------------------------

    def ingest(
        self,
        source: Path | str,
        *,
        filename: str | None = None,
        prepared_pdf: PreparedPdf | None = None,
        material_kind: Literal["general", "paper"] | None = None,
        classification_source: Literal["auto", "user"] | None = None,
        extraction: Any | None = None,
        hub: Any | None = None,
        toc_source: str | None = None,
        printed_page_offset: int | None = None,
        kb_id: str | None = None,
    ) -> MaterialManifest:
        """Extract *source* into the store and return its manifest.

        Idempotent on content: a file whose hash is already present is not
        re-extracted, and its annotations are left untouched.
        """
        path = Path(source)
        is_epub = path.suffix.lower() == ".epub"
        try:
            with path.open("rb") as handle:
                byte_size = os.fstat(handle.fileno()).st_size
                source_data = handle.read() if is_epub else None
                digest = (
                    hashlib.sha256(source_data)
                    if source_data is not None
                    else hashlib.file_digest(handle, "sha256")
                )
        except OSError as exc:
            raise ReadingError(f"{path.name}: could not be read ({exc})") from exc
        if not byte_size:
            raise ReadingError(f"{path.name} is empty")
        data = source_data
        if is_epub:
            from deeptutor.utils.document_extractor import (
                DocumentExtractionError,
                normalize_epub_archive,
            )

            try:
                data = normalize_epub_archive(source_data, path.name)
            except DocumentExtractionError as exc:
                raise ReadingError(f"{path.name}: failed to read EPUB ({exc})") from exc

        # Content identity and /raw describe the uploaded bytes. The repaired
        # archive is a separate browser view so an older import keeps its ID.
        sha256 = digest.hexdigest()
        if prepared_pdf and (path.suffix.lower() != ".pdf" or sha256 != prepared_pdf.sha256):
            raise ReadingError("The packaged PDF does not match its prepared pages.")
        material_id = sha256[:_ID_LENGTH]
        display_name = (filename or path.name).strip() or path.name

        with self._locked(material_id):
            existing = self._load_manifest(material_id)
            if existing is not None and self._is_complete(material_id, existing):
                wants_epub_upgrade = (
                    path.suffix.lower() == ".epub" and existing.render_mode != "epub"
                )
                needs_render_archive = (
                    is_epub
                    and data != source_data
                    and not (self._dir(material_id) / RENDER_DIR).is_dir()
                )
                if not wants_epub_upgrade and not needs_render_archive:
                    manifest_updates: dict[str, Any] = {}
                    if material_kind in {"general", "paper"} and (
                        classification_source == "user" or existing.classification_source != "user"
                    ):
                        next_src: Literal["auto", "user"] = (
                            "user"
                            if classification_source == "user"
                            else existing.classification_source
                        )
                        if (
                            existing.material_kind != material_kind
                            or existing.classification_source != next_src
                        ):
                            manifest_updates["material_kind"] = material_kind
                            manifest_updates["classification_source"] = next_src
                    if toc_source is not None and existing.toc_source != toc_source:
                        manifest_updates["toc_source"] = toc_source
                    if (
                        printed_page_offset is not None
                        and existing.printed_page_offset != printed_page_offset
                    ):
                        manifest_updates["printed_page_offset"] = printed_page_offset
                    if kb_id is not None and existing.kb_id != kb_id:
                        manifest_updates["kb_id"] = kb_id
                    if manifest_updates:
                        updated_existing = dataclass_replace(existing, **manifest_updates)
                        _atomic_write(
                            self._dir(material_id) / MANIFEST_NAME,
                            json.dumps(updated_existing.to_dict(), ensure_ascii=False, indent=2),
                        )
                        _invalidate_reading_store_cache(self.root, material_id)
                        return self.manifest(material_id)
                    return existing
                if self.annotations(material_id):
                    raise ReadingUpgradeConflict(
                        "This EPUB was imported by the legacy text reader and has annotations. "
                        "Export those annotations before replacing it with the source-faithful version."
                    )

            from deeptutor.services.doc_hub import DocumentHub

            resolved_hub = hub if hub is not None else DocumentHub.for_reading(self.root)
            provided_extraction = prepared_pdf.extraction if prepared_pdf else extraction
            doc_id = resolved_hub.register(
                path,
                filename=display_name,
                extraction=provided_extraction,
                extractor=lambda input_path: extract_material(
                    input_path, data=data if is_epub else None
                ),
            )
            if doc_id != material_id:
                raise ReadingError("Source changed while it was being imported")
            extraction = (
                provided_extraction
                if provided_extraction is not None
                else resolved_hub.extraction(doc_id)
            )
            resolved_hub.attach(doc_id, "reading", material_id)
            material_dir = self._dir(material_id)
            stage_dir = self.root / f".{material_id}.{uuid.uuid4().hex[:8]}.staging"
            backup_dir = self.root / f".{material_id}.{uuid.uuid4().hex[:8]}.backup"
            units_dir = stage_dir / UNITS_DIR
            units_dir.mkdir(parents=True, exist_ok=True)

            for index, unit in enumerate(extraction.units, start=1):
                self._unit_file(stage_dir, index).write_text(unit, encoding="utf-8")

            # Embedded pictures (DOCX/PPTX): bytes under media/, addresses in
            # media.json. Written before the manifest so a reader that trusts
            # the manifest never finds a missing image behind it.
            media_rows: list[dict[str, Any]] = []
            if extraction.media:
                media_dir = stage_dir / MEDIA_DIR
                media_dir.mkdir(parents=True, exist_ok=True)
                for item in extraction.media:
                    (media_dir / item.name).write_bytes(item.data)
                    media_rows.append(
                        {
                            "name": item.name,
                            "locator": item.locator,
                            "mime": item.mime_type,
                            "bytes": len(item.data),
                        }
                    )
                _atomic_write(
                    stage_dir / MEDIA_INDEX_NAME, json.dumps(media_rows, ensure_ascii=False)
                )

            if extraction.render_mode != "text":
                raw_dir = stage_dir / RAW_DIR
                raw_dir.mkdir(parents=True, exist_ok=True)
                raw_path = raw_dir / _safe_filename(display_name, fallback=path.name)
                resolved_hub.link_raw(doc_id, raw_path)
                if is_epub and data != source_data:
                    render_dir = stage_dir / RENDER_DIR
                    render_dir.mkdir(parents=True, exist_ok=True)
                    (render_dir / raw_path.name).write_bytes(data)

            # A PDF page's first text line is not a table of contents. It is
            # often a figure caption, running header, or reference entry, so
            # presenting those labels as document structure is actively
            # misleading. PDFs either keep their native bookmarks or expose no
            # outline; the client can still offer an honest page navigator.
            outline = (
                extraction.outline
                if extraction.outline or extraction.render_mode == "pdf"
                else synthesise_outline(extraction.units)
            )
            outline_data: list | dict = [entry.to_dict() for entry in outline]
            if not outline and is_indexed_ocr_extractor(extraction.extractor):
                # The verified parser output was already checked during this import.
                outline_data = {"indexed_outline_revision": 1, "entries": []}
            _atomic_write(stage_dir / OUTLINE_NAME, json.dumps(outline_data, ensure_ascii=False))
            _atomic_write(
                stage_dir / UNIT_REFS_NAME,
                json.dumps([entry.to_dict() for entry in extraction.unit_refs], ensure_ascii=False),
            )

            explicit_user_kind = material_kind if material_kind in {"general", "paper"} else None
            existing_user_locked = existing is not None and existing.classification_source == "user"
            detected_classification_source: Literal["auto", "user"] = (
                "user"
                if (explicit_user_kind is not None and classification_source == "user")
                or existing_user_locked
                else "auto"
            )
            detected_kind: Literal["general", "paper"] = (
                explicit_user_kind
                if explicit_user_kind is not None
                and (classification_source == "user" or not existing_user_locked)
                else (existing.material_kind if existing is not None else "general")
            )
            detected_paper_meta: dict[str, Any] = (
                dict(existing.paper_meta or {}) if existing is not None else {}
            )
            if (
                existing is None
                and explicit_user_kind is None
                and extraction.render_mode == "pdf"
                and extraction.units
            ):
                from .paper_guard import paper_front_matter

                detected_paper_meta = paper_front_matter(extraction.units[0])
                if detected_paper_meta:
                    detected_kind = "paper"

            manifest = MaterialManifest(
                material_id=material_id,
                filename=display_name,
                unit=extraction.unit,
                unit_count=len(extraction.units),
                mime=_guess_mime(display_name),
                title=extraction.title or Path(display_name).stem,
                source_hash=material_id,
                extractor=extraction.extractor,
                byte_size=byte_size,
                char_count=extraction.char_count,
                created_at=time.time(),
                # Compatibility: old clients route this boolean directly to
                # pdf.js. EPUB dispatch is carried by ``render_mode`` instead.
                has_raw_view=extraction.render_mode == "pdf",
                render_mode=extraction.render_mode,
                media_count=len(media_rows),
                # Markdown files are written to be rendered; showing their
                # source leaves every formula as raw ``$...$``.
                content_format=(
                    "web_markdown" if path.suffix.lower() in MARKDOWN_SUFFIXES else "plain_text"
                ),
                scan_empty_pages=extraction.scan_empty_pages,
                garbled_text_pages=extraction.garbled_text_pages,
                formula_review_pages=extraction.formula_review_pages,
                material_kind=detected_kind,
                classification_source=detected_classification_source,
                paper_meta=detected_paper_meta,
                toc_source=(
                    toc_source
                    or (
                        "pdf_bookmarks"
                        if extraction.render_mode == "pdf"
                        and any(not entry.synthesised for entry in outline)
                        else "none"
                    )
                ),
                printed_page_offset=printed_page_offset,
                kb_id=kb_id,
                page_labels=extraction.page_labels,
            )
            # Manifest last: its presence is the "this material is usable"
            # signal, so it must not appear before the units it describes.
            _atomic_write(
                stage_dir / MANIFEST_NAME,
                json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2),
            )

            # A repair or compatible re-ingest keeps user-owned state. EPUB
            # legacy upgrades with annotations were rejected above because
            # their old locators cannot be mapped safely to the spine.
            state_names: tuple[str, ...] = (ANNOTATIONS_NAME, POSITION_NAME)
            state_dirs: tuple[str, ...] = (
                ANNOTATIONS_DIR,
                POSITIONS_DIR,
                BOOKMARKS_DIR,
            )
            if existing is not None and existing.render_mode != "epub":
                # A legacy text-reader position can point past the shorter
                # source-faithful spine. Annotations are protected above;
                # the viewport safely resets to chapter one — which has to
                # drop the per-material viewports too, not just the legacy
                # file, or the stale locator simply survives in the new path.
                state_names = (ANNOTATIONS_NAME,)
                # A bookmark is a place the reader chose, so it is kept for the
                # same reason an annotation is; only the automatic viewport
                # resets when the spine changes under it.
                state_dirs = (ANNOTATIONS_DIR, BOOKMARKS_DIR)
            for state_name in state_names:
                source_state = material_dir / state_name
                if source_state.is_file():
                    shutil.copy2(source_state, stage_dir / state_name)
            for state_dir in state_dirs:
                source_state_dir = material_dir / state_dir
                if source_state_dir.is_dir():
                    shutil.copytree(
                        source_state_dir,
                        stage_dir / state_dir,
                        dirs_exist_ok=True,
                    )

            # Install the fully written directory in one swap. If the second
            # rename fails, put the previous material back before surfacing the
            # error; readers never observe a half-written unit set.
            try:
                if material_dir.exists():
                    os.replace(material_dir, backup_dir)
                try:
                    os.replace(stage_dir, material_dir)
                except Exception:
                    if backup_dir.exists() and not material_dir.exists():
                        os.replace(backup_dir, material_dir)
                    raise
            finally:
                shutil.rmtree(stage_dir, ignore_errors=True)
                shutil.rmtree(backup_dir, ignore_errors=True)
            _invalidate_reading_store_cache(self.root, material_id)
            self._sync_fts_material(manifest, extraction.units)
            return manifest

    def _sync_fts_material(
        self,
        manifest: MaterialManifest,
        units: Sequence[str] | None = None,
    ) -> None:
        """Keep the store-local SQLite FTS5 index synchronized on ingest/refresh."""
        try:
            from deeptutor.reading.fts_index import FTS_DB_FILENAME, ReadingFtsIndex

            fts = ReadingFtsIndex(self.root / FTS_DB_FILENAME)
            if units is not None:
                pairs = [(idx, str(txt or "")) for idx, txt in enumerate(units, start=1)]
            else:
                pairs = [
                    (loc, self.unit_text(manifest.material_id, loc))
                    for loc in range(1, max(0, int(manifest.unit_count)) + 1)
                ]
            rev = str(
                getattr(manifest, "revision", "") or getattr(manifest, "source_hash", "") or "1"
            )
            fts.index_material_units(
                material_id=manifest.material_id,
                title=manifest.title or manifest.filename or manifest.material_id,
                revision=rev,
                units=pairs,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("ReadingStore FTS sync skipped for %s: %s", manifest.material_id, exc)

    def _delete_fts_material(self, material_id: str) -> None:
        try:
            from deeptutor.reading.fts_index import FTS_DB_FILENAME, ReadingFtsIndex

            fts_path = self.root / FTS_DB_FILENAME
            if fts_path.exists():
                ReadingFtsIndex(fts_path).delete_material(material_id)
        except Exception as exc:  # noqa: BLE001
            logger.debug("ReadingStore FTS delete skipped for %s: %s", material_id, exc)

    def refresh_document(self, material_id: str) -> MaterialManifest:
        """Re-extract a material in place from its stored original bytes.

        Used to pick up extractor improvements (embedded-image captions, a
        better text layer) without asking the user to re-upload: the source
        bytes under ``raw/`` are parsed again and the units, media and manifest
        are replaced atomically. User-owned state — annotations, positions,
        bookmarks and preserved revisions — is carried across untouched.

        The whole result is computed and validated *before* anything is
        written. If the raw bytes are gone, or re-extraction would change the
        unit count (locators would silently shift under the annotations and
        reading positions), this raises :class:`ReadingError` and leaves every
        file exactly as it was.
        """
        resolved_id = self._validate_id(material_id)
        with self._locked(resolved_id):
            existing = self._load_manifest(resolved_id)
            if existing is None:
                raise MaterialNotFound(f"material {material_id!r} not found")
            if existing.text_revision:
                raise ReadingUpgradeConflict(
                    "This PDF has reviewed page corrections. Use page reprocessing to preserve its revisions."
                )
            material_dir = self._dir(resolved_id)
            raw_path = self._find_raw(material_dir)
            if raw_path is None:
                raise ReadingError(
                    f"{existing.filename}: the original file is no longer stored, "
                    "so this material cannot be re-extracted."
                )

            # Validate the new extraction fully before touching the store.
            extraction = extract_material(raw_path)
            if len(extraction.units) != existing.unit_count:
                raise ReadingError(
                    f"{existing.filename}: re-extraction produced "
                    f"{len(extraction.units)} units, not the stored "
                    f"{existing.unit_count}; refusing to shift locators."
                )

            # Extraction order can rename image-01.png to a different figure.
            # Carry captions forward only when the image bytes still match.
            previous_captions: dict[str, str] = {}
            conflicting_hashes: set[str] = set()
            digest_by_name: dict[str, str | None] = {}
            for row in self.media_items(resolved_id):
                caption = str(row.get("caption") or "").strip()
                if not caption:
                    continue
                name = str(row.get("name") or "")
                if name not in digest_by_name:
                    path = self.media_path(resolved_id, name)
                    try:
                        digest_by_name[name] = (
                            hashlib.sha256(path.read_bytes()).hexdigest()
                            if path is not None
                            else None
                        )
                    except OSError:
                        digest_by_name[name] = None
                digest = digest_by_name[name]
                if digest is None:
                    continue
                if digest in previous_captions and previous_captions[digest] != caption:
                    conflicting_hashes.add(digest)
                else:
                    previous_captions[digest] = caption
            for digest in conflicting_hashes:
                previous_captions.pop(digest, None)

            stage_dir = self.root / f".{resolved_id}.{uuid.uuid4().hex[:8]}.staging"
            backup_dir = self.root / f".{resolved_id}.{uuid.uuid4().hex[:8]}.backup"
            (stage_dir / UNITS_DIR).mkdir(parents=True, exist_ok=True)
            for index, unit in enumerate(extraction.units, start=1):
                self._unit_file(stage_dir, index).write_text(unit, encoding="utf-8")

            media_rows: list[dict[str, Any]] = []
            if extraction.media:
                media_dir = stage_dir / MEDIA_DIR
                media_dir.mkdir(parents=True, exist_ok=True)
                for item in extraction.media:
                    (media_dir / item.name).write_bytes(item.data)
                    media_row: dict[str, Any] = {
                        "name": item.name,
                        "locator": item.locator,
                        "mime": item.mime_type,
                        "bytes": len(item.data),
                    }
                    caption = previous_captions.get(hashlib.sha256(item.data).hexdigest())
                    if caption:
                        media_row["caption"] = caption
                    media_rows.append(media_row)
                _atomic_write(
                    stage_dir / MEDIA_INDEX_NAME,
                    json.dumps(media_rows, ensure_ascii=False),
                )

            outline = (
                extraction.outline
                if extraction.outline or extraction.render_mode == "pdf"
                else synthesise_outline(extraction.units)
            )
            _atomic_write(
                stage_dir / OUTLINE_NAME,
                json.dumps([entry.to_dict() for entry in outline], ensure_ascii=False),
            )
            _atomic_write(
                stage_dir / UNIT_REFS_NAME,
                json.dumps(
                    [entry.to_dict() for entry in extraction.unit_refs],
                    ensure_ascii=False,
                ),
            )
            manifest = MaterialManifest(
                material_id=existing.material_id,
                filename=existing.filename,
                unit=extraction.unit,
                unit_count=len(extraction.units),
                mime=existing.mime,
                title=extraction.title or existing.title,
                source_hash=existing.source_hash,
                extractor=extraction.extractor,
                byte_size=raw_path.stat().st_size,
                char_count=extraction.char_count,
                created_at=existing.created_at,
                has_raw_view=existing.has_raw_view,
                render_mode=existing.render_mode,
                media_count=len(media_rows),
                content_format=existing.content_format,
                source_type=existing.source_type,
                source_url=existing.source_url,
                revision=existing.revision + 1,
                scan_empty_pages=extraction.scan_empty_pages,
                garbled_text_pages=extraction.garbled_text_pages,
                formula_review_pages=extraction.formula_review_pages,
                material_kind=existing.material_kind,
                classification_source=existing.classification_source,
                paper_meta=dict(existing.paper_meta or {}),
                page_labels=extraction.page_labels or existing.page_labels,
            )
            _atomic_write(
                stage_dir / MANIFEST_NAME,
                json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2),
            )

            # Keep the original bytes (linked, not duplicated) and every
            # user-owned side file, exactly as a re-ingest would. Generated
            # rasters live under assets/; re-extraction does not rewrite them,
            # so they must be carried across or a web snapshot would lose its
            # images.
            _carry_dir(material_dir / RAW_DIR, stage_dir / RAW_DIR)
            _carry_dir(material_dir / ASSETS_DIR, stage_dir / ASSETS_DIR)
            for state_dir in (ANNOTATIONS_DIR, POSITIONS_DIR, BOOKMARKS_DIR, REVISIONS_DIR):
                source_state_dir = material_dir / state_dir
                if source_state_dir.is_dir():
                    shutil.copytree(source_state_dir, stage_dir / state_dir, dirs_exist_ok=True)
            for state_name in (ANNOTATIONS_NAME, POSITION_NAME):
                source_state = material_dir / state_name
                if source_state.is_file():
                    shutil.copy2(source_state, stage_dir / state_name)

            try:
                if material_dir.exists():
                    os.replace(material_dir, backup_dir)
                try:
                    os.replace(stage_dir, material_dir)
                except Exception:
                    if backup_dir.exists() and not material_dir.exists():
                        os.replace(backup_dir, material_dir)
                    raise
            finally:
                shutil.rmtree(stage_dir, ignore_errors=True)
                shutil.rmtree(backup_dir, ignore_errors=True)
            _invalidate_reading_store_cache(self.root, resolved_id)
            refreshed = self.manifest(resolved_id)
            self._sync_fts_material(refreshed, extraction.units)
            return refreshed

    def ingest_units(
        self,
        material_id: str,
        *,
        filename: str,
        units: Sequence[str],
        unit: str = "section",
        title: str = "",
        mime: str = "text/markdown",
        extractor: str = "pre-extracted",
        render_mode: str = "text",
        raw_data: bytes | None = None,
        outline: Sequence[OutlineEntry] | None = None,
        unit_refs: Sequence[UnitReference] = (),
        content_format: Literal["plain_text", "web_markdown"] = "plain_text",
        source_type: str = "upload",
        source_url: str = "",
        assets: Mapping[str, bytes] | None = None,
        carry_source: bool = False,
        subtitle_review: dict[str, Any] | None = None,
        corrected_locator: int | None = None,
        material_kind: Literal["general", "paper"] | None = None,
        classification_source: Literal["auto", "user"] | None = None,
        paper_meta: Mapping[str, Any] | None = None,
    ) -> MaterialManifest:
        """Install trusted, already-extracted units (web pages and transcripts).

        The regular :meth:`ingest` path owns local document parsing. URL and
        media importers already have structured text plus, optionally, playable
        bytes; this entrypoint gives them the same atomic on-disk contract
        without creating fake temporary document formats.
        """
        material_id = self._validate_id(material_id)
        content_id = self._content_id(material_id)
        clean_units = tuple(str(value).strip() for value in units if str(value).strip())
        if render_mode in {"audio", "video"}:
            # Match the line-normalizing file reader for Windows and legacy captions.
            clean_units = tuple(
                text.replace("\r\n", "\n").replace("\r", "\n") for text in clean_units
            )
        if not clean_units:
            raise ReadingError(f"{filename}: no readable content was extracted")
        if unit not in {"page", "chapter", "slide", "section", "segment"}:
            raise ReadingError(f"unsupported reading unit: {unit}")
        if render_mode not in {"text", "pdf", "epub", "video", "audio"}:
            raise ReadingError(f"unsupported render mode: {render_mode}")
        if content_format not in {"plain_text", "web_markdown"}:
            raise ReadingError(f"unsupported content format: {content_format}")
        remote_video = render_mode == "video" and (
            extractor.startswith(("youtube-", "bilibili-", "lecture-"))
            or extractor.endswith("-sidecar")
        )
        carried = carry_source and self._has_raw(material_id)
        if render_mode != "text" and not raw_data and not remote_video and not carried:
            raise ReadingError(f"{render_mode} materials require playable source bytes")

        display_name = (filename or "material").strip() or "material"
        with self._locked(material_id):
            existing = self._load_manifest(content_id)
            if existing is not None and existing.text_revision:
                raise ReadingUpgradeConflict(
                    "This material has reviewed page corrections; use a new page candidate."
                )
            material_dir = self._dir(material_id)
            stage_dir = self.root / f".{material_id}.{uuid.uuid4().hex[:8]}.staging"
            backup_dir = self.root / f".{material_id}.{uuid.uuid4().hex[:8]}.backup"
            (stage_dir / UNITS_DIR).mkdir(parents=True, exist_ok=True)
            for index, text in enumerate(clean_units, start=1):
                target = stage_dir / UNITS_DIR / f"{index:04d}.txt"
                if corrected_locator is not None and index != corrected_locator:
                    _link_or_copy(self._unit_file(material_dir, index, manifest=existing), target)
                else:
                    target.write_text(text, encoding="utf-8")

            if assets:
                assets_dir = stage_dir / ASSETS_DIR
                assets_dir.mkdir(parents=True, exist_ok=True)
                for name, data in assets.items():
                    safe_name = _safe_filename(str(name), fallback="asset")
                    (assets_dir / safe_name).write_bytes(bytes(data))
            elif carry_source:
                _carry_dir(material_dir / ASSETS_DIR, stage_dir / ASSETS_DIR)

            if raw_data is not None:
                raw_dir = stage_dir / RAW_DIR
                raw_dir.mkdir(parents=True, exist_ok=True)
                (raw_dir / _safe_filename(display_name, fallback="material")).write_bytes(raw_data)
            elif carry_source:
                # Re-ingesting the *same* bytes with better text — a transcript
                # replacing its placeholder. Linking beats re-reading a
                # multi-hundred-megabyte upload back through memory.
                _carry_dir(material_dir / RAW_DIR, stage_dir / RAW_DIR)

            resolved_outline = tuple(outline or synthesise_outline(clean_units))
            _atomic_write(
                stage_dir / OUTLINE_NAME,
                json.dumps([entry.to_dict() for entry in resolved_outline], ensure_ascii=False),
            )
            _atomic_write(
                stage_dir / UNIT_REFS_NAME,
                json.dumps([entry.to_dict() for entry in unit_refs], ensure_ascii=False),
            )
            existing_locked = existing is not None and existing.classification_source == "user"
            preserved_classification_source: Literal["auto", "user"] = (
                "user" if classification_source == "user" or existing_locked else "auto"
            )
            preserved_kind: Literal["general", "paper"] = (
                material_kind
                if material_kind in {"general", "paper"}
                and (classification_source == "user" or not existing_locked)
                else (existing.material_kind if existing is not None else "general")
            )
            preserved_meta: dict[str, Any] = (
                dict(existing.paper_meta or {}) if existing is not None else {}
            )
            if paper_meta:
                for mk, mv in paper_meta.items():
                    if mv not in (None, "", []) or mk not in preserved_meta:
                        preserved_meta[mk] = mv
            manifest = MaterialManifest(
                material_id=content_id,
                filename=display_name,
                unit=unit,  # type: ignore[arg-type]
                unit_count=len(clean_units),
                mime=mime,
                title=(title or Path(display_name).stem).strip(),
                source_hash=content_id,
                extractor=extractor,
                byte_size=(
                    len(raw_data)
                    if raw_data is not None
                    else (existing.byte_size if carry_source and existing else 0)
                ),
                char_count=sum(len(value) for value in clean_units),
                created_at=existing.created_at if existing else time.time(),
                has_raw_view=render_mode == "pdf",
                render_mode=render_mode,  # type: ignore[arg-type]
                content_format=content_format,
                source_type=source_type,
                source_url=source_url,
                revision=(existing.revision + 1 if existing else 1),
                material_kind=preserved_kind,
                classification_source=preserved_classification_source,
                paper_meta=preserved_meta,
            )
            _atomic_write(
                stage_dir / MANIFEST_NAME,
                json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2),
            )
            if render_mode in {"audio", "video"}:
                from .transcript_index import build_index, save_index

                save_index(stage_dir, build_index(manifest, unit_refs, clean_units))
                if subtitle_review is not None:
                    # The same directory swap publishes the text and who changed it.
                    _atomic_write(
                        stage_dir / "subtitle-review.json",
                        json.dumps(
                            {**subtitle_review, "revision": manifest.revision}, ensure_ascii=False
                        ),
                    )
            if existing is not None and material_dir.is_dir():
                previous_revisions = material_dir / REVISIONS_DIR
                if previous_revisions.is_dir():
                    shutil.copytree(
                        previous_revisions,
                        stage_dir / REVISIONS_DIR,
                        dirs_exist_ok=True,
                        copy_function=_link_or_copy,
                    )
                revision_dir = stage_dir / REVISIONS_DIR / f"{existing.revision:06d}"
                if not revision_dir.exists():
                    revision_dir.mkdir(parents=True, exist_ok=True)
                    for filename in (
                        MANIFEST_NAME,
                        OUTLINE_NAME,
                        UNIT_REFS_NAME,
                        "subtitle-review.json",
                    ):
                        source = material_dir / filename
                        if source.is_file():
                            shutil.copy2(source, revision_dir / filename)
                    for dirname in (UNITS_DIR, ASSETS_DIR):
                        source_dir = material_dir / dirname
                        if source_dir.is_dir():
                            shutil.copytree(
                                source_dir, revision_dir / dirname, copy_function=_link_or_copy
                            )
                    # Preserve the pre-migration annotations alongside the
                    # old revision so the previous state survives for audit.
                    annotations_state = material_dir / ANNOTATIONS_DIR
                    if annotations_state.is_dir():
                        shutil.copytree(annotations_state, revision_dir / ANNOTATIONS_DIR)
            for state_name in (ANNOTATIONS_NAME, POSITION_NAME):
                source_state = material_dir / state_name
                if source_state.is_file():
                    shutil.copy2(source_state, stage_dir / state_name)
            for state_dir in (ANNOTATIONS_DIR, POSITIONS_DIR, BOOKMARKS_DIR):
                source_state_dir = material_dir / state_dir
                if source_state_dir.is_dir():
                    shutil.copytree(
                        source_state_dir,
                        stage_dir / state_dir,
                        dirs_exist_ok=True,
                    )
            # T-02: Preserve board keyframes & media sidecar artifacts via hard-link carry
            # so re-ingesting transcript/guide revisions never silently wipes saved frames.
            for media_dir_name in (KEYFRAMES_DIR, MEDIA_DIR):
                source_media_dir = material_dir / media_dir_name
                if source_media_dir.is_dir():
                    _carry_dir(source_media_dir, stage_dir / media_dir_name)
            # Re-anchor selectors against the new revision's text while the
            # material directory is still staged. A failure here leaves the
            # original annotations untouched and the swap still proceeds.
            if existing is not None:
                self._reanchor_annotations(stage_dir, manifest.revision)
            try:
                if material_dir.exists():
                    os.replace(material_dir, backup_dir)
                try:
                    os.replace(stage_dir, material_dir)
                except Exception:
                    if backup_dir.exists() and not material_dir.exists():
                        os.replace(backup_dir, material_dir)
                    raise
            finally:
                shutil.rmtree(stage_dir, ignore_errors=True)
                shutil.rmtree(backup_dir, ignore_errors=True)
            _invalidate_reading_store_cache(self.root, material_id)
            _invalidate_reading_store_cache(self.root, content_id)
            updated_manifest = self.manifest(material_id)
            self._sync_fts_material(updated_manifest, clean_units)
            from deeptutor.services.doc_hub.ingest import publish_reading_units

            publish_reading_units(self, updated_manifest, clean_units)
            return updated_manifest

    def revisions(self, material_id: str) -> list[MaterialManifest]:
        """List immutable prior manifests, oldest first."""
        current = self.manifest(material_id)
        root = self._dir(material_id) / REVISIONS_DIR
        if not root.is_dir():
            return []
        rows: list[MaterialManifest] = []
        for child in sorted(root.iterdir()):
            if not child.is_dir() or not re.fullmatch(r"\d{6}", child.name):
                continue
            data = _read_json(child / MANIFEST_NAME)
            if isinstance(data, dict):
                row = MaterialManifest.from_dict(data)
                if row.revision < current.revision:
                    rows.append(row)
        return rows

    def revision_unit_text(self, material_id: str, revision: int, locator: int) -> str:
        """Read a unit from a preserved prior web-snapshot revision."""
        current = self.manifest(material_id)
        if revision < 1 or locator < 1:
            raise ReadingError("revision and locator must be positive")
        if revision == current.revision:
            if locator > current.unit_count:
                raise ReadingError(
                    f"{current.unit} {locator} is out of range — this material has {current.unit_count}."
                )
            return self._unit_file(self._dir(material_id), locator, manifest=current).read_text(
                "utf8"
            )
        revision_dir = self._dir(material_id) / REVISIONS_DIR / f"{revision:06d}"
        data = _read_json(revision_dir / MANIFEST_NAME)
        if not isinstance(data, dict):
            raise MaterialNotFound(f"revision {revision} not found")
        manifest = MaterialManifest.from_dict(data)
        if locator > manifest.unit_count:
            raise ReadingError(
                f"{manifest.unit} {locator} is out of range for revision {revision}."
            )
        path = self._unit_file(revision_dir, locator)
        if not path.is_file():
            raise MaterialNotFound(f"revision {revision} unit {locator} not found")
        return path.read_text(encoding="utf-8")

    def _is_complete(self, material_id: str, manifest: MaterialManifest) -> bool:
        """Whether a previously ingested material is still fully on disk."""
        material_dir = self._dir(material_id)
        if manifest.unit_count <= 0:
            return False
        if not self._unit_file(material_dir, manifest.unit_count).exists():
            return False
        if manifest.render_mode != "text" and self._find_raw(material_dir) is None:
            return False
        return True

    # -- read -------------------------------------------------------------

    def _load_manifest(self, material_id: str) -> MaterialManifest | None:
        resolved_id = self._validate_id(material_id)
        content_id = self._content_id(resolved_id)
        manifest_path = self.root / content_id / MANIFEST_NAME
        cat_sig = _catalog_stat_sig(self.root)
        mf_sig = _file_stat_sig(manifest_path)
        root_key = str(self.root)
        cache_key = (root_key, resolved_id)
        if mf_sig == (0, 0):
            with _STAT_CACHE_LOCK:
                _MANIFEST_CACHE.pop(cache_key, None)
            return None
        full_sig = (*cat_sig, *mf_sig)
        with _STAT_CACHE_LOCK:
            cached = _MANIFEST_CACHE.get(cache_key)
            if cached is not None and cached[0] == full_sig:
                _MANIFEST_CACHE.move_to_end(cache_key)
                return dataclass_replace(cached[1], paper_meta=dict(cached[1].paper_meta))
        data = _read_json(manifest_path)
        if not isinstance(data, dict):
            return None
        manifest = MaterialManifest.from_dict(data)
        if not manifest.material_id:
            return None
        row = self._catalog_row(resolved_id)
        if row is None:
            resolved_manifest = dataclass_replace(manifest, material_id=resolved_id)
        else:
            render_mode = str(row["render_mode"] or manifest.render_mode)
            resolved_manifest = dataclass_replace(
                manifest,
                material_id=resolved_id,
                filename=str(row["filename"] or manifest.filename),
                title=str(row["title"] or manifest.title),
                mime=str(row["mime"] or manifest.mime),
                render_mode=render_mode,  # type: ignore[arg-type]
                has_raw_view=render_mode == "pdf",
                created_at=float(row["created_at"] or manifest.created_at),
            )
        if _catalog_stat_sig(self.root) == cat_sig and _file_stat_sig(manifest_path) == mf_sig:
            with _STAT_CACHE_LOCK:
                _MANIFEST_CACHE[cache_key] = (full_sig, resolved_manifest)
                _MANIFEST_CACHE.move_to_end(cache_key)
                while len(_MANIFEST_CACHE) > _MANIFEST_CACHE_MAXSIZE:
                    _MANIFEST_CACHE.popitem(last=False)
        return dataclass_replace(resolved_manifest, paper_meta=dict(resolved_manifest.paper_meta))

    def manifest(self, material_id: str) -> MaterialManifest:
        manifest = self._load_manifest(material_id)
        if manifest is None:
            raise MaterialNotFound(f"material {material_id!r} not found")
        return manifest

    def update_paper_meta(
        self,
        material_id: str,
        patch: Mapping[str, Any] | None = None,
        *,
        material_kind: Literal["general", "paper"] | None = None,
        classification_source: Literal["auto", "user"] | None = None,
    ) -> MaterialManifest:
        """Atomically update ``material_kind``, ``classification_source``, and/or ``paper_meta`` on manifest.json."""
        resolved_id = self._validate_id(material_id)
        with self._locked(resolved_id):
            mat_dir = self._dir(resolved_id)
            manifest_path = mat_dir / MANIFEST_NAME
            raw = _read_json(manifest_path)
            if not isinstance(raw, dict):
                raise MaterialNotFound(f"material {material_id!r} not found")
            current = MaterialManifest.from_dict(raw)
            merged_meta = dict(current.paper_meta)
            if patch:
                for k, v in patch.items():
                    merged_meta[str(k)] = v
            # Never allow an automatic update to downgrade a user-locked classification.
            if current.classification_source == "user" and classification_source != "user":
                next_source: Literal["auto", "user"] = "user"
                next_kind = current.material_kind
            else:
                next_source = (
                    classification_source
                    if classification_source in ("auto", "user")
                    else current.classification_source
                )
                next_kind = (
                    material_kind
                    if material_kind in ("general", "paper")
                    else current.material_kind
                )
            # When explicitly reclassified to textbook ("general"), drop stale auto paper triage noise
            # unless the caller explicitly passed those keys in `patch`.
            if next_kind == "general" and next_source == "user":
                explicit_keys = set(patch.keys()) if patch else set()
                has_real_paper_id = bool(
                    merged_meta.get("arxiv_id")
                    or merged_meta.get("doi")
                    or merged_meta.get("venue")
                )
                if not has_real_paper_id:
                    for stale_key in ("pass_stage", "verdict", "integrity_status"):
                        if stale_key not in explicit_keys:
                            merged_meta.pop(stale_key, None)
            updated = dataclass_replace(
                current,
                material_kind=next_kind,
                classification_source=next_source,
                paper_meta=merged_meta,
            )
            _atomic_write(
                manifest_path,
                json.dumps(updated.to_dict(), ensure_ascii=False, indent=2),
            )
            _invalidate_reading_store_cache(self.root, resolved_id)
            return self.manifest(resolved_id)

    def update_outline(
        self,
        material_id: str,
        outline: Sequence[OutlineEntry],
        *,
        toc_source: str | None = None,
        printed_page_offset: int | None = None,
        kb_id: str | None = None,
    ) -> MaterialManifest:
        """Atomically persist a material's outline and optional TOC/KB metadata."""
        resolved_id = self._validate_id(material_id)
        with self._locked(resolved_id):
            current = self.manifest(resolved_id)
            mat_dir = self._dir(resolved_id)
            _atomic_write(
                mat_dir / OUTLINE_NAME,
                json.dumps([entry.to_dict() for entry in outline], ensure_ascii=False),
            )
            changes: dict[str, Any] = {}
            if toc_source is not None:
                changes["toc_source"] = str(toc_source or "none").strip() or "none"
            if printed_page_offset is not None:
                changes["printed_page_offset"] = int(printed_page_offset)
            elif toc_source == "vision_smart_toc":
                changes["printed_page_offset"] = None
            if kb_id is not None:
                cleaned_kb = str(kb_id).strip()
                changes["kb_id"] = cleaned_kb or None
            if changes:
                updated = dataclass_replace(current, **changes)
                _atomic_write(
                    mat_dir / MANIFEST_NAME,
                    json.dumps(updated.to_dict(), ensure_ascii=False, indent=2),
                )
            _invalidate_reading_store_cache(self.root, resolved_id)
            return self.manifest(resolved_id)

    def exists(self, material_id: str) -> bool:
        try:
            return self._load_manifest(material_id) is not None
        except ReadingError:
            return False

    def list_materials(self) -> list[MaterialManifest]:
        """All usable materials, newest first. Unreadable dirs are skipped."""
        root = self.root
        if not root.is_dir():
            return []
        found: list[MaterialManifest] = []
        for child in root.iterdir():
            if not child.is_dir() or not _CONTENT_ID_RE.fullmatch(child.name):
                continue
            manifest = self._load_manifest(child.name)
            if manifest is not None:
                found.append(manifest)
        return sorted(found, key=lambda m: m.created_at, reverse=True)

    def unit_text(self, material_id: str, locator: int) -> str:
        """Text of one unit. Raises when the locator is out of range."""
        manifest = self.manifest(material_id)
        if not 1 <= locator <= manifest.unit_count:
            raise ReadingError(
                f"{manifest.unit} {locator} is out of range — "
                f"this material has {manifest.unit_count}."
            )
        path = self._unit_file(self._dir(material_id), locator, manifest=manifest)
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""
        except OSError as exc:
            raise ReadingError(f"could not read {manifest.unit} {locator} ({exc})") from exc

    def read_units(
        self,
        material_id: str,
        locators: Sequence[int],
        *,
        max_chars: int = MAX_READ_CHARS,
    ) -> tuple[list[tuple[int, str]], bool]:
        """Read several units in ascending order, bounded by *max_chars*.

        Returns ``(rows, truncated)``. Bounding here rather than at the tool
        keeps every caller (tool, API, export) honest about the same ceiling,
        and ``truncated`` lets the caller say so out loud instead of silently
        dropping evidence.
        """
        manifest = self.manifest(material_id)
        wanted = sorted({int(loc) for loc in locators if 1 <= int(loc) <= manifest.unit_count})
        rows: list[tuple[int, str]] = []
        budget = max(0, int(max_chars))
        truncated = False
        for locator in wanted:
            text = self.revision_unit_text(material_id, manifest.revision, locator)
            if len(text) > budget:
                if budget > 0:
                    rows.append((locator, text[:budget]))
                truncated = True
                break
            rows.append((locator, text))
            budget -= len(text)
        if len(wanted) < len({int(loc) for loc in locators}):
            truncated = True
        return rows, truncated

    def outline(self, material_id: str) -> list[OutlineEntry]:
        """The material's outline, rebuilt from units if the file is missing."""
        manifest = self.manifest(material_id)
        rows = _read_json(self._dir(material_id) / OUTLINE_NAME)
        if isinstance(rows, list):
            entries: list[OutlineEntry] = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                try:
                    entries.append(OutlineEntry.from_dict(row))
                except (KeyError, TypeError, ValueError):
                    continue
            if manifest.render_mode == "epub":
                entries = self._upgrade_epub_outline(material_id, entries)
            if manifest.render_mode == "pdf":
                if manifest.toc_source == "vision_smart_toc":
                    return [
                        entry
                        for entry in entries
                        if entry.verified_locator(
                            manifest.unit_count, manifest.toc_source, manifest.printed_page_offset
                        )
                    ]
                # Migrate legacy PDF imports in place at read time: older
                # versions persisted one synthesised row per page. Returning
                # no outline here immediately removes those false contents
                # without requiring users to re-import their files.
                if any(not entry.synthesised for entry in entries):
                    return entries
            elif entries:
                return entries
        if manifest.render_mode == "pdf":
            if not is_indexed_ocr_extractor(manifest.extractor) or (
                isinstance(rows, dict) and rows.get("indexed_outline_revision") == manifest.revision
            ):
                return []
            return self._restore_indexed_outline(material_id, manifest, rows)
        units = tuple(
            self.unit_text(material_id, locator) for locator in range(1, manifest.unit_count + 1)
        )
        return list(synthesise_outline(units))

    def _restore_indexed_outline(
        self, material_id: str, manifest: MaterialManifest, old_rows: object
    ) -> list[OutlineEntry]:
        """Backfill only the contents of an already OCR-backed PDF, once per revision."""
        from deeptutor.reading.cached_ocr import cached_pdf_pages

        try:
            raw = self.render_path(material_id)
            cached = cached_pdf_pages(raw, page_count=manifest.unit_count) if raw else None
            if cached is None:
                return []
            path = self._dir(material_id) / OUTLINE_NAME
            with self._locked(material_id):
                if self.manifest(material_id).revision != manifest.revision:
                    return []
                if _read_json(path) == old_rows:
                    rows = [row.to_dict() for row in cached.outline]
                    data = rows or {"indexed_outline_revision": manifest.revision, "entries": []}
                    _atomic_write(path, json.dumps(data, ensure_ascii=False))
            return list(cached.outline)
        except (OSError, ReadingError):
            logger.debug("Could not restore indexed outline for %s", material_id, exc_info=True)
            return []

    def _upgrade_epub_outline(
        self,
        material_id: str,
        entries: list[OutlineEntry],
    ) -> list[OutlineEntry]:
        """Restore publisher anchors in outlines written before they persisted.

        Existing EPUB imports are content-addressed and idempotent, so their
        extracted ``outline.json`` would otherwise keep the pre-anchor shape
        forever. The raw package remains available; re-reading it once and
        writing the enriched rows in place upgrades those books without
        touching units, annotations, or reading positions.
        """
        if not entries or any(row.source_href for row in entries):
            return entries
        try:
            raw_path = self.raw_path(material_id)
            if raw_path is None:
                return entries
            from deeptutor.utils.document_extractor import (
                DocumentExtractionError,
                extract_epub_spine,
            )

            _, navigation = extract_epub_spine(raw_path.read_bytes(), raw_path.name)
            if len(navigation) != len(entries) or any(
                row.locator != entry.locator for row, entry in zip(navigation, entries, strict=True)
            ):
                return entries
            upgraded = [
                dataclass_replace(
                    entry,
                    locator=row.locator,
                    level=row.level,
                    source_href=row.source_href,
                    source_anchor=row.source_anchor,
                )
                for row, entry in zip(navigation, entries, strict=True)
            ]
            if upgraded == entries:
                return entries
            with self._locked(material_id):
                _atomic_write(
                    self._dir(material_id) / OUTLINE_NAME,
                    json.dumps([entry.to_dict() for entry in upgraded], ensure_ascii=False),
                )
            return upgraded
        except (OSError, ValueError, ReadingError, DocumentExtractionError):
            logger.warning(
                "Could not restore EPUB navigation anchors for %s",
                material_id,
                exc_info=True,
            )
            return entries

    def iter_units(self, material_id: str) -> Iterator[tuple[int, str]]:
        """Stream every unit in order — for search and export."""
        manifest = self.manifest(material_id)
        for locator in range(1, manifest.unit_count + 1):
            yield locator, self.revision_unit_text(material_id, manifest.revision, locator)

    def raw_path(self, material_id: str) -> Path | None:
        """The stored original file, or None for text-only materials."""
        manifest = self.manifest(material_id)
        if manifest.render_mode == "text":
            return None
        return self._find_raw(self._dir(material_id))

    def media_items(self, material_id: str) -> list[dict[str, Any]]:
        """The embedded-image index: name / locator / mime / byte size rows."""
        rows = _read_json(self._dir(material_id) / MEDIA_INDEX_NAME)
        if not isinstance(rows, list):
            return []
        return [row for row in rows if isinstance(row, dict) and row.get("name")]

    def media_items_at(self, material_id: str, locator: int) -> list[dict[str, Any]]:
        """Embedded images attached to one locator, in extraction order."""
        return [row for row in self.media_items(material_id) if row.get("locator") == locator]

    def media_path(self, material_id: str, name: str) -> Path | None:
        """Resolve a media file by index-validated name (no traversal)."""
        clean = posixpath.basename(str(name or "").replace("\\", "/"))
        if not clean:
            return None
        if not any(row.get("name") == clean for row in self.media_items(material_id)):
            return None
        path = self._dir(material_id) / MEDIA_DIR / clean
        return path if path.is_file() else None

    def update_media_captions(self, material_id: str, captions: Mapping[str, str]) -> int:
        """Write per-image captions into the media index. Returns rows changed.

        *captions* maps an image name to its text. Names absent from the index
        are ignored silently (extraction may have dropped a figure), and an
        empty value leaves the existing caption alone rather than erasing it.
        The index is only rewritten when something actually changed, under the
        same per-material lock every other write uses.
        """
        wanted = {
            str(name): str(value).strip()
            for name, value in captions.items()
            if str(value or "").strip()
        }
        if not wanted:
            return 0
        index_path = self._dir(material_id) / MEDIA_INDEX_NAME
        with self._locked(material_id):
            rows = _read_json(index_path)
            if not isinstance(rows, list):
                return 0
            changed = 0
            for row in rows:
                if not isinstance(row, dict):
                    continue
                name = str(row.get("name") or "")
                caption = wanted.get(name)
                if caption and str(row.get("caption") or "") != caption:
                    row["caption"] = caption
                    changed += 1
            if changed:
                _atomic_write(index_path, json.dumps(rows, ensure_ascii=False))
            return changed

    def render_path(self, material_id: str) -> Path | None:
        """Browser-ready archive, repaired built-in chapter, or original file."""
        manifest = self.manifest(material_id)
        if manifest.render_mode == "text":
            return None
        material_dir = self._dir(material_id)
        path = self._find_file_in_dir(material_dir / RENDER_DIR) or self._find_raw(material_dir)
        if manifest.render_mode == "pdf" and path is not None and path.stat().st_size <= 2048:
            from deeptutor.services.practice.sample_packs import experience_chapter_view

            return experience_chapter_view(self.root, material_id, path)
        return path

    def _has_raw(self, material_id: str) -> bool:
        """Whether original bytes are already on disk, without loading them."""
        try:
            content_id = self._content_id(material_id)
        except ReadingError:
            return False
        return self._find_raw(self._dir(content_id)) is not None

    def unit_references(self, material_id: str) -> list[UnitReference]:
        """Source-native addresses aligned with the numeric locator space."""
        manifest = self.manifest(material_id)
        rows = _read_json(self._dir(material_id) / UNIT_REFS_NAME)
        if not isinstance(rows, list):
            return [UnitReference(locator=index) for index in range(1, manifest.unit_count + 1)]
        refs = [UnitReference.from_dict(row) for row in rows if isinstance(row, dict)]
        return [row for row in refs if 1 <= row.locator <= manifest.unit_count]

    def page_labels(self, material_id: str) -> tuple[str, ...]:
        """Return PDF /PageLabels indexed by 1-based physical page, lazily reading older PDFs."""
        manifest = self.manifest(material_id)
        if manifest.page_labels:
            return manifest.page_labels
        if manifest.render_mode != "pdf" or not manifest.has_raw_view:
            return ()
        cache_path = self._dir(material_id) / "page_labels.json"
        cached = _read_json(cache_path)
        if isinstance(cached, list):
            cleaned = tuple(str(item or "").strip() for item in cached)
            return cleaned if any(cleaned) else ()
        raw = self.render_path(material_id)
        if raw is None or not raw.is_file():
            return ()
        labels: list[str] = []
        try:
            from deeptutor.reading.extract import pdf_page_label
            from deeptutor.services.pdf_backend import open_pdf

            with open_pdf(raw) as doc:
                if doc.page_labels():
                    labels = [pdf_page_label(page) for page in doc]
        except Exception:
            return ()
        try:
            _atomic_write(cache_path, json.dumps(labels, ensure_ascii=False))
        except OSError:
            pass
        return tuple(labels) if any(labels) else ()

    def saved_position(
        self, material_id: str, *, content_id: str | None = None
    ) -> ReadingPosition | None:
        """Read a real saved viewport. A catalog caller can supply its already resolved content ID."""
        resolved = self._validate_id(material_id)
        content_id = self._content_id(resolved) if content_id is None else content_id
        if not _CONTENT_ID_RE.fullmatch(content_id):
            raise ReadingError("invalid content id for reading position")
        directory = self.root / content_id
        current = directory / POSITIONS_DIR / f"{resolved}.json"
        row = _read_json(current)
        if row is None and resolved == content_id and not current.exists():
            row = _read_json(directory / POSITION_NAME)
        if not isinstance(row, dict) or "locator" not in row:
            return None
        try:
            return ReadingPosition.from_dict(row)
        except (ValueError, TypeError, OverflowError):
            logger.warning("Invalid saved position for material %s", resolved)
            return None

    def position(self, material_id: str) -> ReadingPosition:
        """Default to the first locator only when opening the reader itself."""
        self.manifest(material_id)
        return self.saved_position(material_id) or ReadingPosition()

    def has_position(self, material_id: str) -> bool:
        """Whether this material has a current or eligible legacy viewport."""
        self.manifest(material_id)
        return self.saved_position(material_id) is not None

    def save_position(self, material_id: str, position: ReadingPosition) -> ReadingPosition:
        """Validate and atomically persist a material viewport."""
        manifest = self.manifest(material_id)
        if not 1 <= position.locator <= manifest.unit_count:
            raise ReadingError(
                f"{manifest.unit} {position.locator} is out of range — "
                f"this material has {manifest.unit_count}."
            )
        if len(position.source_anchor) > 4096:
            raise ReadingError("source anchor is too long")
        if not 0.0 <= position.percentage <= 1.0:
            raise ReadingError("position percentage must be between 0 and 1")
        stored = dataclass_replace(position, updated_at=time.time())
        with self._locked(material_id):
            _atomic_write(
                self._state_path(material_id, POSITIONS_DIR),
                json.dumps(stored.to_dict(), ensure_ascii=False, indent=2),
            )
        return stored

    @classmethod
    def _find_raw(cls, material_dir: Path) -> Path | None:
        return cls._find_file_in_dir(material_dir / RAW_DIR)

    @staticmethod
    def _find_file_in_dir(directory: Path) -> Path | None:
        if not directory.is_dir():
            return None
        for candidate in sorted(directory.iterdir()):
            if candidate.is_file():
                return candidate
        return None

    def asset_path(self, material_id: str, asset_name: str) -> Path | None:
        """Resolve one generated raster without permitting traversal.

        Web snapshots name their images by content hash; media imports store a
        single poster frame under a fixed name. Both are server-generated, and
        the pattern is what keeps a request from walking out of the directory.
        """
        self.manifest(material_id)
        name = str(asset_name or "").strip().lower()
        if not re.fullmatch(r"(?:[0-9a-f]{20}|cover)\.(?:png|jpg|gif|webp)", name):
            return None
        path = self._dir(material_id) / ASSETS_DIR / name
        return path if path.is_file() else None

    @contextmanager
    def staged_delete(self, material_id: str) -> Iterator[bool]:
        """Stage a recoverable material deletion around catalog cleanup.

        The catalog and content store cannot share one database transaction.
        Moving the material aside first gives their coordinator a rollback
        point: if catalog cleanup fails, the content is restored before the
        error reaches the caller. A successful boundary permanently removes
        the staged directory and its EPUB pairings.
        """

        material_dir = self._dir(material_id)
        if not material_dir.is_dir():
            yield False
            return
        content_id = material_dir.name
        staged_dir = self.root / f".{material_id}.{uuid.uuid4().hex[:8]}.deleting"
        with self._locked(material_id):
            os.replace(material_dir, staged_dir)
            try:
                yield True
            except BaseException:
                os.replace(staged_dir, material_dir)
                raise
            else:
                shutil.rmtree(staged_dir, ignore_errors=True)
                _invalidate_reading_store_cache(self.root, material_id)
                if content_id and content_id != material_id:
                    _invalidate_reading_store_cache(self.root, content_id)
                from deeptutor.reading.epub_bilingual import (
                    delete_epub_pairings_for_material,
                )

                delete_epub_pairings_for_material(self, material_id)
                self._delete_fts_material(material_id)
                if content_id and content_id != material_id:
                    self._delete_fts_material(content_id)
                try:
                    from deeptutor.services.doc_hub.catalog import DocumentHub

                    hub = DocumentHub.for_reading(self.root)
                    hub.detach_reading(material_id)
                    if content_id and content_id != material_id:
                        hub.detach_reading(content_id)
                except Exception:
                    pass

    def delete(self, material_id: str) -> bool:
        with self.staged_delete(material_id) as removed:
            return removed

    def delete_material_state(self, material_id: str, *, content_id: str | None = None) -> None:
        """Remove only one catalog material's state, preserving shared content."""
        resolved_id = self._validate_id(material_id)
        resolved_content = str(content_id or "").strip().lower() or self._content_id(resolved_id)
        if not _CONTENT_ID_RE.fullmatch(resolved_content):
            raise ReadingError(f"invalid content id for material {material_id!r}")
        content_dir = self.root / resolved_content
        with self._locked(resolved_content):
            for state_dir in (ANNOTATIONS_DIR, POSITIONS_DIR):
                state_path = content_dir / state_dir / f"{resolved_id}.json"
                state_path.unlink(missing_ok=True)
                try:
                    (content_dir / state_dir).rmdir()
                except OSError:
                    pass
        from deeptutor.reading.epub_bilingual import delete_epub_pairings_for_material

        delete_epub_pairings_for_material(self, resolved_id)

    # -- annotations ------------------------------------------------------

    def annotations(self, material_id: str) -> list[Annotation]:
        """All annotations, ordered by locator then creation time."""
        manifest = self.manifest(material_id)
        state_path = self._state_path(material_id, ANNOTATIONS_DIR)
        rows = _read_json(state_path)
        if rows is None and not state_path.exists():
            legacy_path = self._legacy_state_path(material_id, ANNOTATIONS_NAME)
            rows = _read_json(legacy_path) if legacy_path is not None else None
        if not isinstance(rows, list):
            return []
        parsed = [
            Annotation.from_dict(row)
            for row in rows
            if isinstance(row, dict) and row.get("annotation_id")
        ]
        if manifest.text_revision:
            from deeptutor.reading.page_snapshots import project_annotations

            parsed = project_annotations(self, material_id, manifest, parsed)
        return sorted(parsed, key=lambda a: (a.locator, a.created_at))

    def _reanchor_annotations(
        self,
        stage_dir: Path,
        new_revision: int,
    ) -> None:
        """Re-anchor selectors after a revision upgrade.

        Called while the new material directory is still staged, before the
        atomic swap. Reads the annotations that were just copied forward and
        re-resolves each quote against the new unit texts. Reliable matches
        are migrated (locator, selectors, and revision bumped); ambiguous or
        vanished quotes keep their original locator and revision but are
        marked so the reader can show an explicit review state instead of
        painting the wrong passage.
        """
        annotation_files = sorted((stage_dir / ANNOTATIONS_DIR).glob("*.json"))
        if not annotation_files:
            return

        new_unit_texts: dict[int, str] = {}
        units_dir = stage_dir / UNITS_DIR
        if units_dir.is_dir():
            for unit_file in sorted(units_dir.iterdir()):
                if unit_file.suffix == ".txt":
                    locator = int(unit_file.stem)
                    new_unit_texts[locator] = unit_file.read_text(encoding="utf-8")

        for annotations_path in annotation_files:
            rows_data = _read_json(annotations_path)
            if not isinstance(rows_data, list) or not rows_data:
                continue
            rows = [
                Annotation.from_dict(row)
                for row in rows_data
                if isinstance(row, dict) and row.get("annotation_id")
            ]
            if not rows:
                continue

            changed = False
            migrated: list[Annotation] = []
            for row in rows:
                quote_selectors = [s for s in row.selectors if isinstance(s, TextQuoteSelector)]
                if not quote_selectors:
                    # A numeric position alone cannot be trusted after the text
                    # changes. Leave it pinned to the archived revision for review.
                    migrated.append(dataclass_replace(row, resolution="unresolved"))
                    changed = True
                    continue
                quote_selector = quote_selectors[0]
                matches: list[tuple[int, tuple[int, int]]] = []
                for locator, text in sorted(new_unit_texts.items()):
                    for span in _find_all_quote_spans(text, quote_selector):
                        matches.append((locator, span))
                if len(matches) == 1:
                    locator, (start, end) = matches[0]
                    unit_text = new_unit_texts[locator]
                    canonical_exact = unit_text[start:end]
                    new_quote = dataclass_replace(quote_selector, exact=canonical_exact)
                    new_selectors: list[TextSelector] = []
                    for s in row.selectors:
                        if s is quote_selector:
                            new_selectors.append(new_quote)
                        elif isinstance(s, TextPositionSelector):
                            new_selectors.append(TextPositionSelector(start=start, end=end))
                        else:
                            new_selectors.append(s)
                    migrated.append(
                        dataclass_replace(
                            row,
                            locator=locator,
                            quote=canonical_exact,
                            selectors=tuple(new_selectors),
                            material_revision=new_revision,
                            resolution="resolved",
                        )
                    )
                    changed = True
                elif len(matches) > 1:
                    migrated.append(dataclass_replace(row, resolution="ambiguous"))
                    changed = True
                else:
                    migrated.append(dataclass_replace(row, resolution="unresolved"))
                    changed = True

            if changed:
                _atomic_write(
                    annotations_path,
                    json.dumps(
                        [row.to_dict() for row in migrated],
                        ensure_ascii=False,
                        indent=2,
                    ),
                )

    def _write_annotations(self, material_id: str, rows: Sequence[Annotation]) -> None:
        _atomic_write(
            self._state_path(material_id, ANNOTATIONS_DIR),
            json.dumps([row.to_dict() for row in rows], ensure_ascii=False, indent=2),
        )

    def save_annotation(self, material_id: str, annotation: Annotation) -> Annotation:
        """Insert or update one annotation and return the stored row.

        Read-modify-write under the material lock, so two rapid highlights from
        the same reader cannot clobber each other.
        """
        manifest = self.manifest(material_id)
        if not 1 <= annotation.locator <= manifest.unit_count:
            raise ReadingError(
                f"{manifest.unit} {annotation.locator} is out of range — "
                f"this material has {manifest.unit_count}."
            )
        if len(annotation.source_anchor) > 4096:
            raise ReadingError("source anchor is too long")
        quote_selectors = [
            selector for selector in annotation.selectors if isinstance(selector, TextQuoteSelector)
        ]
        position_selectors = [
            selector
            for selector in annotation.selectors
            if isinstance(selector, TextPositionSelector)
        ]
        if len(quote_selectors) > 1 or len(position_selectors) > 1:
            raise ReadingError("annotations may contain at most one selector of each type")
        quote_selector = quote_selectors[0] if quote_selectors else None
        position_selector = position_selectors[0] if position_selectors else None
        if annotation.selectors:
            unit_text = self.unit_text(material_id, annotation.locator)
        else:
            unit_text = ""
        # Markdown units are rendered before display, and the browser measures
        # TextPositionSelectors against that rendered text — a coordinate space
        # the raw unit cannot reproduce (``**bold**`` loses its asterisks,
        # ``$x^2$`` becomes KaTeX markup). For those units positions are stored
        # as sent. Ground the quote in the same conservative Markdown projection
        # used by chat selections; unsupported math rendering is never guessed.
        rendered_positions = manifest.content_format == "web_markdown"
        quote_text = rendered_markdown_text(unit_text) if rendered_positions else unit_text
        position_text = ""
        if position_selector:
            if not rendered_positions and position_selector.end > len(unit_text):
                raise ReadingError("TextPositionSelector extends past this reading unit")
            if position_selector.end - position_selector.start > MAX_TEXT_SELECTOR_CHARS:
                raise ReadingError("TextPositionSelector span is too long")
            if not rendered_positions:
                position_text = unit_text[position_selector.start : position_selector.end]
        if quote_selector:
            normalised_exact = _normalise_selector_text(quote_selector.exact)
            if not normalised_exact:
                raise ReadingError("TextQuoteSelector exact text is empty")
            if annotation.quote and _normalise_selector_text(annotation.quote) != normalised_exact:
                raise ReadingError("annotation quote does not match its TextQuoteSelector")
            if position_selector and not rendered_positions:
                if _normalise_selector_text(position_text) != normalised_exact:
                    raise ReadingError("text quote and position selectors describe different text")
                if not _quote_context_matches(
                    unit_text,
                    (position_selector.start, position_selector.end),
                    quote_selector,
                ):
                    raise ReadingError("TextQuoteSelector context does not match this reading unit")
                canonical_exact = position_text
            else:
                span = _find_quote_span(quote_text, quote_selector)
                if span is None:
                    raise ReadingError("TextQuoteSelector does not occur in this reading unit")
                canonical_exact = quote_text[slice(*span)]
            canonical_quote = dataclass_replace(quote_selector, exact=canonical_exact)
            annotation = dataclass_replace(
                annotation,
                quote=canonical_exact,
                selectors=tuple(
                    canonical_quote if selector is quote_selector else selector
                    for selector in annotation.selectors
                ),
            )
        elif position_selector and rendered_positions:
            # Browser offsets are not server offsets. Without a grounded quote
            # there is no authoritative text to attach to this position.
            span = _find_quote_span(quote_text, TextQuoteSelector(exact=annotation.quote))
            if span is None:
                raise ReadingError("Markdown positions require a quote from this reading unit")
            annotation = dataclass_replace(annotation, quote=quote_text[slice(*span)])
        elif position_selector:
            if annotation.quote and _normalise_selector_text(
                annotation.quote
            ) != _normalise_selector_text(position_text):
                raise ReadingError("annotation quote does not match its TextPositionSelector")
            annotation = dataclass_replace(annotation, quote=position_text)
        with self._locked(material_id):
            if self.manifest(material_id).revision != manifest.revision:
                raise ReadingUpgradeConflict(
                    "The page changed while saving this annotation. Reload it first."
                )
            existing = self.annotations(material_id)
            stored = annotation
            if not stored.annotation_id:
                stored = dataclass_replace(stored, annotation_id=uuid.uuid4().hex[:12])
            now = time.time()
            index = next(
                (i for i, row in enumerate(existing) if row.annotation_id == stored.annotation_id),
                None,
            )
            if index is None:
                stored = dataclass_replace(
                    stored,
                    material_revision=manifest.revision,
                    created_at=stored.created_at or now,
                    updated_at=now,
                )
                existing.append(stored)
            else:
                stored = dataclass_replace(
                    stored,
                    material_revision=existing[index].material_revision,
                    created_at=existing[index].created_at or now,
                    updated_at=now,
                )
                existing[index] = stored
            self._write_annotations(material_id, existing)
            return stored

    # -- bookmarks ---------------------------------------------------------

    def bookmarks(self, material_id: str) -> list[ReadingBookmark]:
        """Every kept place in this material, in reading order."""
        self.manifest(material_id)
        rows = _read_json(self._state_path(material_id, BOOKMARKS_DIR))
        if not isinstance(rows, list):
            return []
        parsed = [
            ReadingBookmark.from_dict(row)
            for row in rows
            if isinstance(row, dict) and row.get("bookmark_id")
        ]
        return sorted(parsed, key=lambda row: (row.locator, row.created_at))

    def add_bookmark(
        self,
        material_id: str,
        locator: int,
        label: str = "",
        source_anchor: str = "",
    ) -> ReadingBookmark:
        """Keep one place, or return the one already kept for that locator.

        Idempotent per locator on purpose: the affordance is a toggle on the
        reader's own toolbar, so the honest answer to "bookmark this page"
        when the page is already bookmarked is the existing bookmark, not a
        second identical row in the list.
        """
        manifest = self.manifest(material_id)
        target = int(locator)
        if not 1 <= target <= manifest.unit_count:
            raise ReadingError(
                f"{manifest.unit} {target} is out of range — "
                f"this material has {manifest.unit_count}."
            )
        trimmed = str(label or "").strip()[:200]
        anchor_value = str(source_anchor or "")[:4096]
        with self._locked(material_id):
            existing = self.bookmarks(material_id)
            for row in existing:
                if row.locator == target:
                    return row
            if len(existing) >= MAX_BOOKMARKS:
                raise ReadingError(
                    f"this material already has {MAX_BOOKMARKS} bookmarks — "
                    "remove one before adding another."
                )
            created = ReadingBookmark(
                bookmark_id=f"bm_{uuid.uuid4().hex[:12]}",
                locator=target,
                label=trimmed,
                source_anchor=anchor_value,
            )
            self._write_bookmarks(material_id, [*existing, created])
            return created

    def delete_bookmark(self, material_id: str, bookmark_id: str) -> bool:
        self.manifest(material_id)
        target = str(bookmark_id or "").strip()
        if not target:
            return False
        with self._locked(material_id):
            existing = self.bookmarks(material_id)
            remaining = [row for row in existing if row.bookmark_id != target]
            if len(remaining) == len(existing):
                return False
            self._write_bookmarks(material_id, remaining)
            return True

    def _write_bookmarks(self, material_id: str, rows: Sequence[ReadingBookmark]) -> None:
        _atomic_write(
            self._state_path(material_id, BOOKMARKS_DIR),
            json.dumps([row.to_dict() for row in rows], ensure_ascii=False, indent=2),
        )

    def delete_annotation(self, material_id: str, annotation_id: str) -> bool:
        self.manifest(material_id)
        target = str(annotation_id or "").strip()
        if not target:
            return False
        with self._locked(material_id):
            existing = self.annotations(material_id)
            remaining = [row for row in existing if row.annotation_id != target]
            if len(remaining) == len(existing):
                return False
            self._write_annotations(material_id, remaining)
            return True


def _link_or_copy(source: Path, destination: Path) -> None:
    """Link immutable reading content when the filesystem supports it."""
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


def _carry_dir(source: Path, target: Path) -> None:
    """Bring a previous revision's directory into the staging copy.

    Hard links first: the payload here is the untouched original upload, so
    copying it would double a large file on disk for no reason. Falls back to a
    real copy across filesystems, where linking is not available.
    """
    if not source.is_dir():
        return
    target.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        if not entry.is_file():
            continue
        destination = target / entry.name
        if destination.exists():
            continue
        _link_or_copy(entry, destination)


_MAX_FILENAME_CHARS = 180


def _safe_filename(name: str, *, fallback: str) -> str:
    """A filesystem-safe basename for the stored original.

    The display name is echoed back in downloads, so it is sanitised rather
    than trusted: no directory parts, no traversal, bounded length.
    """
    base = Path(str(name or "")).name.strip()
    base = re.sub(r"[\x00-\x1f]", "", base)
    base = base.replace(os.sep, "_")
    if os.altsep:
        base = base.replace(os.altsep, "_")
    base = base.strip(". ") or Path(fallback).name or "material"
    if len(base) <= _MAX_FILENAME_CHARS:
        return base
    # Cut the stem, not the extension: the stored original is found again by
    # its suffix (a PDF is only re-extracted when the raw file ends in .pdf).
    suffix = Path(base).suffix
    if len(suffix) > 16:
        suffix = ""
    stem = base[: len(base) - len(suffix)][: _MAX_FILENAME_CHARS - len(suffix)]
    return stem.rstrip(". ") + suffix


def _guess_mime(filename: str) -> str:
    # Windows registry associations can override the standard EPUB MIME type.
    if Path(filename).suffix.lower() == ".epub":
        return "application/epub+zip"

    import mimetypes

    mime, _ = mimetypes.guess_type(filename)
    return mime or "application/octet-stream"


__all__ = [
    "ANNOTATIONS_NAME",
    "MANIFEST_NAME",
    "MAX_READ_CHARS",
    "OUTLINE_NAME",
    "RAW_DIR",
    "UNITS_DIR",
    "ReadingStore",
    "clear_reading_store_cache",
    "content_hash",
]
