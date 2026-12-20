"""Publish owner-local documents to KB collections and migrate existing source identities."""

import asyncio
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import time

from deeptutor.reading.material_lock import material_lock
from deeptutor.services.file_io import atomic_write_json

from .catalog import DocumentHub

_IMAGE_PLACEHOLDER_RE = re.compile(r"\[图片\s*\d+(?::[^\]]*)?\]")


def _clean_placeholder_only_units(units: tuple[str, ...]) -> tuple[str, ...]:
    """Ensure scanned/image-only pages never emit [图片 N] placeholder-only ir_chunks."""
    return tuple(
        "" if not _IMAGE_PLACEHOLDER_RE.sub("", str(unit or "")).strip() else unit
        for unit in units
    )

IR_INPUT_EXTENSIONS = {
    ".pdf",
    ".epub",
    ".docx",
    ".pptx",
    ".md",
    ".markdown",
    ".txt",
    ".srt",
    ".vtt",
    ".html",
    ".htm",
}
_RECEIPT = "doc-ir-index.json"


_HISTORY = ".doc-ir-confirmed.json"


@dataclass(frozen=True)
class Publication:
    state: str
    payload: dict | None = None

    @property
    def documents(self) -> set[str]:
        return set(self.payload["documents"]) if self.payload and self.payload["ready"] else set()

    def writable(self):
        if self.state == "damaged" or (self.state == "pending" and self.payload["documents"]):
            raise ValueError(
                "Unreadable document publication. Restore a confirmed receipt before writing."
            )
        return self


def _validated(payload):
    if not isinstance(payload, dict) or payload.get("schema") != "lucern.doc-ir.v1":
        raise ValueError("Invalid document receipt schema")
    docs = payload.get("documents")
    if (
        type(payload.get("ready")) is not bool
        or not isinstance(docs, list)
        or not all(isinstance(d, str) and re.fullmatch("[0-9a-f]{16}", d) for d in docs)
        or len(set(docs)) != len(docs)
    ):
        raise ValueError("Invalid document receipt")
    paths = payload.get("path_documents", {})
    members = set(docs)
    if not isinstance(paths, dict) or any(
        not isinstance(k, str)
        or not k
        or ":" in k
        or "\\" in k
        or k.startswith("/")
        or ".." in PurePosixPath(k).parts
        or PurePosixPath(k).as_posix() != k
        or not isinstance(v, str)
        or v not in members
        for k, v in paths.items()
    ):
        raise ValueError("Invalid document path receipt")
    return payload


def _checksum(payload):
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _confirmed(kb_dir):
    history = json.loads((kb_dir / _HISTORY).read_text(encoding="utf-8"))
    if not isinstance(history, dict) or history.get("kb") != kb_dir.name:
        raise ValueError("Invalid publication history")
    payload = _validated(history.get("receipt"))
    if not payload["ready"] or history.get("sha256") != _checksum(payload):
        raise ValueError("Invalid publication checksum")
    return payload


def read_publication(kb_dir) -> Publication:
    """Never infer a published set from attachments after a receipt read failure."""
    kb_dir = Path(kb_dir)
    missing = False
    try:
        record = _validated(json.loads((kb_dir / _RECEIPT).read_text(encoding="utf-8")))
        return Publication("ready" if record["ready"] else "pending", record)
    except FileNotFoundError:
        missing = True
    except (OSError, ValueError):
        pass
    try:
        return Publication("damaged", _confirmed(kb_dir))
    except FileNotFoundError:
        return Publication("missing" if missing else "damaged")
    except (OSError, ValueError):
        return Publication("damaged")


def ready_documents(kb_dir):
    return read_publication(kb_dir).documents


def restore_confirmed_publication(kb_dir):
    """Explicit repair only. A missing historical mount must not be resurrected."""
    kb_dir = Path(kb_dir)
    with material_lock(kb_dir, "doc-ir-publish"):
        current = read_publication(kb_dir)
        if current.state != "damaged" or current.payload is None:
            raise ValueError("No confirmed publication to restore")
        if not current.documents <= DocumentHub.for_kb(kb_dir).collection_ids(kb_dir.name):
            raise ValueError("Confirmed document is no longer mounted")
        atomic_write_json(kb_dir / _RECEIPT, current.payload)
        if read_publication(kb_dir) != Publication("ready", current.payload):
            raise OSError("Restored publication could not be verified")
        return current.documents


def _commit_receipt(kb_dir, receipt, previous):
    """Advance the recovery copy only after read-back. Undo a lost write reply too."""
    target = kb_dir / _RECEIPT
    history = kb_dir / _HISTORY
    updating_history = False
    try:
        atomic_write_json(target, _validated(receipt))
        if read_publication(kb_dir) != Publication("ready", receipt):
            raise OSError("Publication receipt verification failed")
        updating_history = True
        atomic_write_json(
            history,
            {"kb": kb_dir.name, "receipt": receipt, "sha256": _checksum(receipt)},
        )
        if _confirmed(kb_dir) != receipt:
            raise OSError("Publication history verification failed")
    except BaseException:
        if previous.payload is None:
            target.unlink(missing_ok=True)
        else:
            atomic_write_json(target, previous.payload)
        if updating_history:
            if previous.state == "ready":
                atomic_write_json(
                    history,
                    {
                        "kb": kb_dir.name,
                        "receipt": previous.payload,
                        "sha256": _checksum(previous.payload),
                    },
                )
            else:
                history.unlink(missing_ok=True)
        raise


def _publish(kb_dir, docs, *, replace, paths=None, commit_summary=None, hub=None):
    from .catalog import compute_searchable_text_ratio

    kb_dir = Path(kb_dir)
    with material_lock(kb_dir, "doc-ir-publish"):
        previous = read_publication(kb_dir).writable()
        current = set() if replace else previous.documents
        references = {} if replace else dict((previous.payload or {}).get("path_documents", {}))
        displaced = {references[key] for key in (paths or {}) if key in references}
        references.update(paths or {})
        current.difference_update(displaced - set(references.values()))
        all_docs = sorted(current | set(docs))
        ratios: list[float] = []
        toc_source_seen: str | None = None
        printed_offset_seen: int | None = None
        outline_count_total = 0
        hub = hub or DocumentHub.for_kb(kb_dir)
        if all_docs and hub.db_path.is_file():
            try:
                with hub.connect(read_only=True) as conn:
                    for doc_id in all_docs:
                        row = conn.execute(
                            "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?",
                            (doc_id,),
                        ).fetchone()
                        ratio_val = None
                        if row and row[0]:
                            try:
                                meta = json.loads(row[0])
                                raw_ratio = meta.get("searchable_text_ratio")
                                if isinstance(raw_ratio, (int, float)) and not isinstance(raw_ratio, bool):
                                    ratio_val = float(raw_ratio)
                                raw_outline = meta.get("outline")
                                if isinstance(raw_outline, list):
                                    outline_count_total += sum(
                                        1
                                        for e in raw_outline
                                        if isinstance(e, dict)
                                        and not e.get("synthesised")
                                        and str(e.get("title") or "").strip()
                                    )
                                if not toc_source_seen and isinstance(meta.get("toc_source"), str) and meta["toc_source"] != "none":
                                    toc_source_seen = str(meta["toc_source"])
                                if printed_offset_seen is None and isinstance(meta.get("printed_page_offset"), int):
                                    printed_offset_seen = int(meta["printed_page_offset"])
                            except (ValueError, TypeError):
                                ratio_val = None
                        if ratio_val is None:
                            doc_row = conn.execute(
                                "SELECT active_rev FROM documents WHERE doc_id=?",
                                (doc_id,),
                            ).fetchone()
                            if doc_row is not None:
                                unit_rows = conn.execute(
                                    """SELECT u.canonical_text FROM ir_units u WHERE u.doc_id=?
                                    AND u.rev=(SELECT max(v.rev) FROM ir_units v WHERE v.doc_id=u.doc_id AND v.locator=u.locator AND v.rev<=?)
                                    ORDER BY u.locator""",
                                    (doc_id, doc_row[0]),
                                ).fetchall()
                                ratio_val = compute_searchable_text_ratio(r[0] for r in unit_rows)
                        if ratio_val is not None:
                            ratios.append(ratio_val)
            except Exception:
                if commit_summary:
                    raise
                ratios = []
        overall_ratio = round(sum(ratios) / len(ratios), 4) if ratios else None
        readiness_state: str | None = None
        if overall_ratio is not None:
            if overall_ratio >= 0.05:
                readiness_state = "full_text_ready"
            elif outline_count_total > 0:
                readiness_state = "smart_toc_ready"
            else:
                readiness_state = "scan_unindexed"
        receipt: dict[str, object] = dict(
            schema="lucern.doc-ir.v1",
            ready=True,
            documents=all_docs,
            path_documents=references,
        )
        if overall_ratio is not None:
            receipt["searchable_text_ratio"] = overall_ratio
            receipt["scan_ocr_required"] = overall_ratio < 0.05
            receipt["readiness_state"] = readiness_state
            receipt["outline_count"] = outline_count_total
            if len(all_docs) == 1 and toc_source_seen:
                receipt["toc_source"] = toc_source_seen
        if len(all_docs) == 1 and printed_offset_seen is not None:
            receipt["printed_page_offset"] = printed_offset_seen
        if commit_summary:
            if len(ratios) != len(all_docs):
                raise ValueError("Cannot verify all documents for library aggregation")
            commit_summary(receipt)
        _commit_receipt(kb_dir, receipt, previous)
        if commit_summary:
            return receipt
        metadata_path = kb_dir / "metadata.json"
        if overall_ratio is not None and metadata_path.is_file():
            try:
                kb_meta = json.loads(metadata_path.read_text(encoding="utf-8"))
                if isinstance(kb_meta, dict):
                    kb_meta["searchable_text_ratio"] = overall_ratio
                    kb_meta["scan_ocr_required"] = overall_ratio < 0.05
                    kb_meta["readiness_state"] = readiness_state
                    kb_meta["outline_count"] = outline_count_total
                    if toc_source_seen:
                        kb_meta["toc_source"] = toc_source_seen
                    if len(all_docs) == 1 and printed_offset_seen is not None:
                        kb_meta["printed_page_offset"] = printed_offset_seen
                    else:
                        kb_meta.pop("printed_page_offset", None)
                    atomic_write_json(metadata_path, kb_meta)
            except (OSError, ValueError):
                pass
        if overall_ratio is not None:
            try:
                from deeptutor.services.config.knowledge_base_config import (
                    KnowledgeBaseConfigService,
                )

                cfg_file = kb_dir.parent / "kb_config.json"
                if cfg_file.is_file():
                    cfg_svc = KnowledgeBaseConfigService.get_instance(cfg_file)
                    patch: dict[str, object] = {
                        "searchable_text_ratio": overall_ratio,
                        "readiness_state": readiness_state,
                        "outline_count": outline_count_total,
                    }
                    if toc_source_seen:
                        patch["toc_source"] = toc_source_seen
                    patch["printed_page_offset"] = receipt.get("printed_page_offset")
                    cfg_svc.set_kb_config(kb_dir.name, patch)
            except Exception:
                pass

        return receipt


def _configured_extraction(parser, source, snapshot, engine):
    from dataclasses import replace
    from hashlib import file_digest

    from deeptutor.reading.cached_ocr import _page_text
    from deeptutor.reading.extract import extract_material

    parsed = parser.parse(source, engine=engine)
    with snapshot.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    if parsed.source_hash and not digest.startswith(parsed.source_hash):
        raise ValueError("Source changed during extraction")
    if snapshot.suffix.lower() == ".pdf":
        native = extract_material(snapshot)
        located = _page_text(parsed.blocks, len(native.units)) if parsed.blocks else None
        if not located:
            return native
        return replace(
            native,
            extractor=parsed.engine,
            native_units=native.units,
            units=_clean_placeholder_only_units(
                tuple(page or native.units[i] for i, page in enumerate(located))
            ),
        )
    return _non_pdf_extraction(source, parsed.engine, parsed.markdown, parsed.blocks)


def _non_pdf_extraction(source, engine, markdown, blocks):
    """Convert both fresh and verified cached IR with identical empty-output semantics."""
    from deeptutor.reading.extract import (
        Extraction,
        split_into_sections,
        split_markdown_by_headings,
    )
    from deeptutor.services.rag.source_pages import is_page_furniture, page_block_text

    if markdown and markdown.strip():
        md_units, md_outline = split_markdown_by_headings(markdown)
        if md_units:
            return Extraction(
                units=md_units,
                unit="section",
                extractor=engine,
                title=source.stem,
                outline=md_outline,
            )

    if blocks:
        joined = "\n\n".join(
            txt
            for block in blocks
            if isinstance(block, dict)
            and not is_page_furniture(block)
            and (txt := page_block_text(block))
        )
        if joined.strip():
            return Extraction(
                units=split_into_sections(joined),
                unit="section",
                extractor=engine,
                title=source.stem,
            )
    raise ValueError("The selected parser returned no readable text")


def _outline_from_cached_blocks(blocks, searchable: set[int]):
    from deeptutor.reading.headings import derive_indexed_outline
    from deeptutor.reading.models import OutlineEntry

    derived = derive_indexed_outline(blocks, searchable)
    if derived:
        return derived
    entries: list[OutlineEntry] = []
    seen: set[tuple[int, str]] = set()
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        index = block.get("page_idx", block.get("page_index"))
        level = block.get("text_level")
        raw_text = block.get("text")
        if (
            type(index) is not int
            or index not in searchable
            or type(level) is not int
            or not 1 <= level <= 3
            or not isinstance(raw_text, str)
        ):
            continue
        title = " ".join(raw_text.split()).strip()
        if not (2 <= len(title) <= 90):
            continue
        key = (index + 1, title)
        if key in seen:
            continue
        seen.add(key)
        entries.append(OutlineEntry(locator=index + 1, title=title, level=level, synthesised=False))
        if len(entries) >= 400:
            break
    return tuple(entries)


def _cached_extraction_from_dir(source: Path, snapshot: Path, cache_dir: Path):
    from deeptutor.reading.cached_ocr import _page_text
    from deeptutor.reading.extract import (
        Extraction,
        extract_material,
        split_markdown_by_headings,
    )
    from deeptutor.reading.models import OutlineEntry
    from deeptutor.services.parsing import cache

    manifest = cache.read_manifest(cache_dir) or {}
    cached_engine = str(manifest.get("engine") or "mineru")
    is_pdf = snapshot.suffix.lower() == ".pdf"
    markdown, blocks, _ = cache.load_ir(cache_dir, source_pdf=snapshot if is_pdf else None)

    if is_pdf:
        native_units: tuple[str, ...] = ()
        pdf_outline: tuple[OutlineEntry, ...] = ()
        title = source.stem
        page_labels: tuple[str, ...] = ()
        try:
            from deeptutor.reading.extract import _pdf_outline, pdf_page_label
            from deeptutor.services.pdf_backend import open_pdf

            with open_pdf(snapshot) as pdf_doc:
                native_units = tuple(page.extract_text() for page in pdf_doc)
                pdf_outline = _pdf_outline(pdf_doc, page_count=len(native_units))
                title = str((pdf_doc.metadata or {}).get("title") or "").strip() or source.stem
                try:
                    if pdf_doc.page_labels():
                        page_labels = tuple(pdf_page_label(page) for page in pdf_doc)
                except Exception:
                    page_labels = ()
        except Exception:
            native_units = ()

        page_count = len(native_units)
        if page_count <= 0 and blocks:
            max_idx = max(
                (
                    b.get("page_idx", b.get("page_index"))
                    for b in blocks
                    if isinstance(b, dict) and type(b.get("page_idx", b.get("page_index"))) is int
                ),
                default=-1,
            )
            page_count = max_idx + 1

        if blocks and page_count > 0:
            located = _page_text(blocks, page_count)
            if located and any(p.strip() for p in located):
                units = _clean_placeholder_only_units(
                    tuple(
                        located[i] or (native_units[i] if i < len(native_units) else "")
                        for i in range(page_count)
                    )
                )
                searchable = {i for i, page in enumerate(located) if page and page.strip()}
                outline = pdf_outline if len(pdf_outline) >= 3 else _outline_from_cached_blocks(blocks, searchable)
                if not outline and pdf_outline:
                    outline = pdf_outline
                return Extraction(
                    units=units,
                    unit="page",
                    extractor=cached_engine,
                    has_raw_view=True,
                    title=title,
                    outline=outline,
                    render_mode="pdf",
                    native_units=native_units or units,
                    page_labels=page_labels if any(page_labels) else (),
                )

        if markdown.strip():
            md_units, md_outline = split_markdown_by_headings(markdown)
            if md_units:
                return Extraction(
                    units=md_units,
                    unit="section",
                    extractor=cached_engine,
                    has_raw_view=True,
                    title=title,
                    # Bookmark locations address sheets, not Markdown sections.
                    outline=md_outline,
                    render_mode="pdf",
                )
        return extract_material(snapshot)

    return _non_pdf_extraction(source, cached_engine, markdown, blocks)


def _ensure_source_meta_ratio(
    hub: DocumentHub,
    doc: str,
    *,
    cache_engine: str | None = None,
    force_recompute: bool = False,
) -> None:
    from .catalog import compute_searchable_text_ratio

    with hub.connect() as conn:
        row = conn.execute(
            "SELECT d.active_rev, m.metadata_json FROM documents d JOIN ir_source_meta m ON m.doc_id=d.doc_id WHERE d.doc_id=?",
            (doc,),
        ).fetchone()
        if row is None:
            return
        meta = json.loads(row["metadata_json"])
        changed = False
        if force_recompute or "searchable_text_ratio" not in meta:
            unit_rows = conn.execute(
                """SELECT u.canonical_text FROM ir_units u WHERE u.doc_id=?
                AND u.rev=(SELECT max(v.rev) FROM ir_units v WHERE v.doc_id=u.doc_id AND v.locator=u.locator AND v.rev<=?)
                ORDER BY u.locator""",
                (doc, row["active_rev"]),
            ).fetchall()
            meta["searchable_text_ratio"] = compute_searchable_text_ratio(r[0] for r in unit_rows)
            changed = True
        if cache_engine:
            meta["parse_cache_reused"] = True
            meta["parse_cache_engine"] = cache_engine
            changed = True
        ratio_val = meta.get("searchable_text_ratio")
        if isinstance(ratio_val, (int, float)) and not isinstance(ratio_val, bool):
            scan_required = float(ratio_val) < 0.05
            if meta.get("scan_ocr_required") != scan_required:
                meta["scan_ocr_required"] = scan_required
                changed = True
            if not scan_required:
                if meta.get("scan_empty_pages"):
                    meta["scan_empty_pages"] = []
                    changed = True
                if force_recompute and meta.get("garbled_text_pages"):
                    meta["garbled_text_pages"] = []
                    changed = True
                if cache_engine:
                    cur_ext = str(meta.get("extractor") or "").strip().lower()
                    if not cur_ext or cur_ext == "pdfbackend+scan_pending" or "scan_pending" in cur_ext:
                        meta["extractor"] = cache_engine
                        changed = True
        if changed:
            conn.execute(
                "UPDATE ir_source_meta SET metadata_json=? WHERE doc_id=?",
                (json.dumps(meta, ensure_ascii=False), doc),
            )


def maybe_upgrade_doc_from_parse_cache(
    hub: DocumentHub,
    doc_id: str,
    *,
    source_path: Path | None = None,
    kb_dir: Path | None = None,
) -> bool:
    """Upgrade a scan_pending/empty-shell IR document in-place when data/parse_cache has OCR/MinerU text."""
    import os
    import shutil
    from tempfile import TemporaryDirectory

    from deeptutor.services.parsing import cache as parse_cache
    from deeptutor.services.path_service import get_parse_cache_roots

    from .catalog import compute_searchable_text_ratio

    if not hub.db_path.is_file():
        return False
    # The fast miss and the full digest check must use the same authorized
    # roots, even when the account cache is outside the active workspace.
    roots = get_parse_cache_roots()
    if not parse_cache.may_have_entry(doc_id, cache_roots=roots):
        return False
    with hub.connect(read_only=True) as conn:
        row = conn.execute(
            "SELECT doc_id, sha256, filename, external_path, active_rev FROM documents WHERE doc_id=?",
            (doc_id,),
        ).fetchone()
        if row is None:
            return False
        meta_row = conn.execute(
            "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?",
            (doc_id,),
        ).fetchone()
        prev_ratio: float | None = None
        if meta_row and meta_row[0]:
            try:
                parsed_meta = json.loads(meta_row[0])
                raw_ratio = parsed_meta.get("searchable_text_ratio")
                if isinstance(raw_ratio, (int, float)) and not isinstance(raw_ratio, bool):
                    prev_ratio = float(raw_ratio)
            except (ValueError, TypeError):
                prev_ratio = None
        if prev_ratio is None:
            unit_rows = conn.execute(
                """SELECT u.canonical_text FROM ir_units u WHERE u.doc_id=?
                AND u.rev=(SELECT max(v.rev) FROM ir_units v WHERE v.doc_id=u.doc_id AND v.locator=u.locator AND v.rev<=?)
                ORDER BY u.locator""",
                (doc_id, row["active_rev"]),
            ).fetchall()
            prev_ratio = compute_searchable_text_ratio(r[0] for r in unit_rows)
        if prev_ratio >= 0.05:
            return False

    source_digest = str(row["sha256"] or "").strip()
    if not source_digest:
        return False
    hit_dir = parse_cache.lookup_best_ready(source_digest, cache_roots=roots)
    if hit_dir is None:
        return False

    manifest = parse_cache.read_manifest(hit_dir) or {}
    cached_engine = str(manifest.get("engine") or "mineru")
    filename = str(row["filename"] or f"{doc_id}.pdf")
    raw_candidate = source_path
    if raw_candidate is None or not Path(raw_candidate).is_file():
        ext_path = row["external_path"]
        raw_candidate = Path(ext_path) if ext_path else (hub.root / "blobs" / source_digest)
    if not raw_candidate.is_file():
        return False

    upgraded = None
    expected_suffix = Path(filename).suffix.lower()
    if raw_candidate.suffix.lower() == expected_suffix:
        upgraded = _cached_extraction_from_dir(Path(filename), raw_candidate, hit_dir)
    else:
        with TemporaryDirectory(dir=hub.root) as stage:
            staged = Path(stage) / Path(filename).name
            try:
                os.link(raw_candidate, staged)
            except OSError:
                shutil.copyfile(raw_candidate, staged)
            upgraded = _cached_extraction_from_dir(Path(filename), staged, hit_dir)

    if upgraded is None or compute_searchable_text_ratio(upgraded.units) < 0.05:
        return False

    hub.update_transcript(doc_id, upgraded)
    _ensure_source_meta_ratio(hub, doc_id, cache_engine=cached_engine, force_recompute=True)
    if kb_dir is not None:
        _publish(Path(kb_dir), {doc_id}, replace=False)
    return True


async def settle_worker(awaitable):
    """A cancelled coroutine must not race its still-running filesystem/SQLite worker."""
    worker = asyncio.ensure_future(awaitable)
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        while not worker.done():
            try:
                await asyncio.shield(worker)
            except (asyncio.CancelledError, Exception):
                continue
        if not worker.cancelled():
            worker.exception()
        raise


async def _thread(fn, *args, **kwargs):
    return await settle_worker(asyncio.to_thread(fn, *args, **kwargs))


def begin_publication(kb_dir):
    with material_lock(kb_dir, "doc-ir-publish"):
        if read_publication(kb_dir).writable().state == "missing":
            atomic_write_json(
                kb_dir / _RECEIPT, dict(schema="lucern.doc-ir.v1", ready=False, documents=[])
            )


def discard_unpublished(hub, kb_dir, introduced):
    if not introduced:
        return
    with material_lock(kb_dir, "doc-ir-publish"):
        current = read_publication(kb_dir)
        if current.state == "damaged" and current.payload is None:
            return
        for doc in (introduced - current.documents) & hub.collection_ids(kb_dir.name):
            hub.detach_kb(doc, kb_dir.name)


async def ingest_kb_sources(
    kb_dir,
    files,
    *,
    replace,
    run=None,
    indexed_file_callback=None,
    progress_callback=None,
    phase_callback=None,
    parsing_progress_callback=None,
    vision_client=None,
):
    """Use shared IR for managed files. Linked collections keep their original external source."""
    from deeptutor.knowledge.kb_types import is_connected_kb

    kb_dir = Path(kb_dir).resolve()
    raw = kb_dir / "raw"
    paths = [Path(path) for path in files]
    if not paths or any(
        not p.is_file()
        or p.suffix.lower() not in IR_INPUT_EXTENSIONS
        or not p.resolve().is_relative_to(raw)
        for p in paths
    ):
        return False
    if not replace:
        from deeptutor.services.rag.index_probe import requires_legacy_append

        if any(
            requires_legacy_append(kb_dir, provider)
            for provider in ("native", "llamaindex", "pageindex-oss")
        ):
            # Adding one file cannot replace a historical index of many documents.
            return False
    metadata = kb_dir / "metadata.json"
    if metadata.is_file() and is_connected_kb(json.loads(metadata.read_text(encoding="utf-8"))):
        return False
    begin_publication(kb_dir)
    hub = DocumentHub.for_kb(kb_dir)
    introduced = set()
    try:
        return await _prepare_and_publish(
            hub,
            kb_dir,
            paths,
            introduced,
            replace=replace,
            run=run,
            indexed_file_callback=indexed_file_callback,
            progress_callback=progress_callback,
            phase_callback=phase_callback,
            parsing_progress_callback=parsing_progress_callback,
            vision_client=vision_client,
        )
    finally:
        discard_unpublished(hub, kb_dir, introduced)


async def _prepare_and_publish(
    hub,
    kb_dir,
    paths,
    introduced,
    *,
    replace,
    run,
    indexed_file_callback,
    progress_callback,
    phase_callback,
    parsing_progress_callback,
    vision_client,
):
    from deeptutor.services.parsing import cache as parse_cache
    from deeptutor.services.parsing import get_parse_service
    from deeptutor.services.parsing.progress import IndexingCancelled, _redact, failure_code
    from deeptutor.services.rag.vector_retrieval import index_native_vectors

    raw = kb_dir / "raw"
    parser = get_parse_service()
    engine = parser.active_engine()
    published = set()
    successful_paths = {}
    failures = []
    total_files = max(1, len(paths))

    def _emit_step(
        file_idx: int,
        source_path: Path,
        step: str,
        pct_in_file: int,
        *,
        sub_current: int | None = None,
        sub_total: int | None = None,
    ) -> None:
        if parsing_progress_callback is None:
            return
        overall = min(99, max(1, int(((file_idx * 100) + pct_in_file) / total_files)))
        payload: dict[str, object] = {
            "file_name": source_path.name,
            "step": step,
            "unit": "percent",
            "current": overall,
            "total": 100,
            "step_started_at": time.time(),
            "step_seconds": {},
        }
        if sub_current is not None and sub_total is not None and sub_total > 0:
            payload["sub_current"] = int(sub_current)
            payload["sub_total"] = int(sub_total)
        try:
            parsing_progress_callback(payload)
        except Exception:  # noqa: BLE001
            pass

    if phase_callback is not None:
        try:
            phase_callback("parsing")
        except Exception:  # noqa: BLE001
            pass

    def mount(doc):
        with material_lock(kb_dir, "doc-ir-publish"):
            if doc not in hub.collection_ids(kb_dir.name):
                introduced.add(doc)
            hub.mount_kb(doc, kb_dir.name)

    for file_idx, source in enumerate(paths):
        if run:
            run.check()
            run.document(source, "parsing")
        _emit_step(file_idx, source, "parser", 12)
        try:
            extract = None
            parsed_for_registration = False
            cached_hit_dir = None
            cached_engine = None
            cached_extraction = None

            source_digest = await _thread(parse_cache.source_digest_from_path, source)
            cached_hit_dir = await _thread(parse_cache.lookup_best_ready, source_digest)
            if cached_hit_dir is not None:
                manifest = parse_cache.read_manifest(cached_hit_dir) or {}
                cached_engine = str(manifest.get("engine") or "mineru")

                def extract(snapshot, original=source, hit_dir=cached_hit_dir):
                    nonlocal cached_extraction
                    cached_extraction = _cached_extraction_from_dir(original, snapshot, hit_dir)
                    if cached_extraction is not None:
                        return cached_extraction
                    if engine != "text_only" and parser.supports(original, engine=engine):
                        nonlocal parsed_for_registration
                        parsed_for_registration = True
                        return _configured_extraction(parser, original, snapshot, engine)
                    from deeptutor.reading.extract import extract_material

                    return extract_material(snapshot)

            elif engine != "text_only" and parser.supports(source, engine=engine):
                # The cache and journal use the source's real identity. The hub only
                # invokes this callback when the shared content has not been parsed.
                def extract(snapshot, original=source):
                    nonlocal parsed_for_registration
                    parsed_for_registration = True
                    return _configured_extraction(parser, original, snapshot, engine)

            doc = await _thread(hub.register, source, extractor=extract)
            did_upgrade = False
            if cached_hit_dir is not None and cached_extraction is None:
                # Document already existed in hub (e.g., previously registered as an empty shell);
                # upgrade it in-place from the ready parse_cache if it had low searchable text.
                with hub.connect(read_only=True) as conn:
                    meta_row = conn.execute(
                        "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc,)
                    ).fetchone()
                prev_ratio = (
                    float(json.loads(meta_row[0]).get("searchable_text_ratio", 0.0))
                    if meta_row
                    else 0.0
                )
                if prev_ratio < 0.05:
                    upgraded = await _thread(
                        _cached_extraction_from_dir, source, source, cached_hit_dir
                    )
                    if upgraded is not None:
                        from .catalog import compute_searchable_text_ratio

                        if compute_searchable_text_ratio(upgraded.units) >= 0.05:
                            await _thread(hub.update_transcript, doc, upgraded)
                            did_upgrade = True
            await _thread(
                _ensure_source_meta_ratio,
                hub,
                doc,
                cache_engine=cached_engine,
                force_recompute=did_upgrade,
            )
            _emit_step(file_idx, source, "page_evidence", 40)
            if source.suffix.lower() == ".pdf":
                try:
                    from deeptutor.reading.smart_toc import (
                        extract_smart_toc,
                        is_scanned_without_toc,
                    )
                    from deeptutor.services.doc_hub.unified_book import (
                        _persist_smart_toc_to_hub,
                        _project_smart_toc,
                    )

                    doc_ext = await _thread(hub.extraction, doc)
                    if is_scanned_without_toc(doc_ext):
                        _emit_step(file_idx, source, "smart_toc", 50)

                        def _on_toc_progress(
                            stage: str, done: int, total: int, _fi: int = file_idx, _src: Path = source
                        ) -> None:
                            if stage == "scan_candidates":
                                _emit_step(_fi, _src, "smart_toc", 53)
                            elif stage == "toc_page":
                                denom = max(1, int(total))
                                pct = 54 + int(round(20.0 * min(denom, max(0, int(done))) / denom))
                                _emit_step(
                                    _fi,
                                    _src,
                                    "smart_toc",
                                    min(74, pct),
                                    sub_current=int(done),
                                    sub_total=denom,
                                )
                            elif stage == "calibrate_offset":
                                _emit_step(_fi, _src, "smart_toc_offset", 76)

                        smart_res = await extract_smart_toc(
                            source,
                            doc_ext,
                            vision_client=vision_client,
                            allow_client_resolution=False,  # on-demand extraction resolves its own client
                            timeout_sec=65.0,
                            on_progress=_on_toc_progress,
                        )
                        if smart_res.entries:
                            outline_tuple, smart_payloads, hints = _project_smart_toc(
                                smart_res, len(doc_ext.units)
                            )
                            await _thread(
                                _persist_smart_toc_to_hub,
                                hub,
                                doc,
                                smart_payloads,
                                outline_tuple,
                                toc_source="vision_smart_toc",
                                printed_page_offset=smart_res.printed_page_offset,
                                readiness_state="smart_toc_ready" if smart_payloads else "scan_unindexed",
                                navigation_hints=hints,
                            )
                        _emit_step(file_idx, source, "document_ready", 80)
                except (IndexingCancelled, asyncio.CancelledError):
                    raise
                except Exception:  # noqa: BLE001
                    pass
            _emit_step(file_idx, source, "document_ready", 84)
            if run:
                run.phase("embedding", source=source)
                run.document(source, "embedding")
                if (extract is not None and not parsed_for_registration) or cached_hit_dir is not None:
                    run.document(source, "embedding", parse_reused=True)
            if phase_callback is not None:
                try:
                    phase_callback("embedding")
                except Exception:  # noqa: BLE001
                    pass
            if doc != source_digest[:16] or (
                run
                and run.data["documents"][run.source_key(source)]["source_hash"] != source_digest
            ):
                raise ValueError("Source changed during registration")
            await _thread(mount, doc)
            if run:
                run.document(source, "embedding", doc_id=doc, introduced=doc in introduced)
            vectors = await settle_worker(
                index_native_vectors(
                    hub, kb_id=kb_dir.name, doc_id=doc, chunks=hub.iter_chunks(doc)
                )
            )
            _emit_step(file_idx, source, "document_ready", 96)
            if run:
                run.document(
                    source,
                    "prepared",
                    doc_id=doc,
                    embedding_reused=bool(vectors["reused"]),
                    confirmed_chunks=vectors.get("confirmed_chunks", 0),
                )
            published.add(doc)
            successful_paths[source] = (source_digest, extract)
        except (IndexingCancelled, asyncio.CancelledError):
            raise
        except Exception as exc:
            if run:
                run.check()
                run.document(
                    source,
                    "failed",
                    reason=failure_code(exc),
                    detail=_redact(str(exc)),
                    confirmed_chunks=getattr(exc, "confirmed_chunks", 0),
                )
            failures.append(exc)
    if not published:
        raise RuntimeError(
            "No source could be indexed: " + _redact(str(failures[0]))
        ) from failures[0]
    if run:
        await _thread(run.verify_sources)
    else:
        for source, (digest, _) in successful_paths.items():
            if await _thread(parse_cache.source_digest_from_path, source) != digest:
                raise RuntimeError("Source changed during indexing")

    references = {
        path.resolve().relative_to(raw).as_posix(): digest[:16]
        for path, (digest, _) in successful_paths.items()
    }
    # No await between the final ownership check and the verified receipt.
    with run.publication() if run else nullcontext():
        _publish(kb_dir, published, paths=references, replace=replace and not failures)
        if run:
            run.data["usable_version"] = _RECEIPT
    for count, source in enumerate(successful_paths, 1):
        if run:
            run.document(source, "completed", embedding_checkpoint=True)
        if progress_callback is not None:
            try:
                progress_callback(count, total_files)
            except Exception:  # noqa: BLE001
                pass
    if indexed_file_callback is not None:
        indexed_file_callback(sorted(map(str, successful_paths)))

    for source, (digest, extract) in successful_paths.items():
        doc = digest[:16]
        # Ensure uploaded readable textbooks/docs also appear immediately in
        # Learning -> Materials Library (`ReadingCatalogStore`) without needing
        # an extra "Open reader" click first (fail-open, scoped to real workspace).
        if source.suffix.lower() in {
            ".pdf",
            ".md",
            ".markdown",
            ".txt",
            ".epub",
            ".docx",
            ".pptx",
        }:
            try:
                from deeptutor.reading.catalog_store import ReadingCatalogStore
                from deeptutor.reading.store import ReadingStore
                from deeptutor.services.path_service import get_path_service

                kb_root = get_path_service().get_knowledge_bases_root().resolve()
                if kb_dir.resolve().is_relative_to(kb_root):
                    def _sync_reading_catalog(
                        _src=source,
                        _doc_id=doc,
                        _kb_name=kb_dir.name,
                        _extract=extract,
                    ) -> None:
                        catalog = ReadingCatalogStore()
                        if catalog.get_material(_doc_id) is not None:
                            return
                        rstore = ReadingStore(catalog.root)
                        manifest = rstore.ingest(
                            _src,
                            filename=_src.name,
                            extraction=_extract,
                            kb_id=_kb_name,
                        )
                        if int(getattr(manifest, "unit_count", 0) or 0) > 0:
                            catalog.register_manifest(manifest)

                    await _thread(_sync_reading_catalog)
            except Exception as exc:  # noqa: BLE001
                import logging

                logging.getLogger(__name__).warning(
                    "Failed to auto-register %s in ReadingCatalogStore: %s",
                    source.name,
                    exc,
                )
        try:
            from deeptutor.knowledge.doc_roles import (
                infer_document_role,
                load_stored_document_roles,
                set_kb_document_role,
                sync_doc_role_to_hub,
            )

            raw_dir = kb_dir / "raw"
            try:
                rel_source = source.resolve().relative_to(raw_dir.resolve()).as_posix()
            except ValueError:
                rel_source = source.name
            stored_roles, _stored_srcs = await _thread(
                load_stored_document_roles, kb_dir
            )
            if rel_source in stored_roles:
                await _thread(
                    sync_doc_role_to_hub,
                    kb_dir,
                    rel_source,
                    stored_roles[rel_source],
                    doc_id=doc,
                )
            else:
                inferred_role = await _thread(
                    infer_document_role, source, filename=rel_source
                )
                await _thread(
                    set_kb_document_role,
                    kb_dir,
                    rel_source,
                    inferred_role,
                    manual=False,
                    doc_id=doc,
                )
        except Exception:  # noqa: BLE001
            pass
    return True


async def mount_reading_document(reading, material_id, kb_dir, *, allowed_doc_ids):
    """Expose a bookshelf document to a managed knowledge base without uploading its bytes."""
    from deeptutor.services.rag.vector_retrieval import index_native_vectors

    kb_dir = Path(kb_dir).resolve()
    hub = DocumentHub.for_reading(reading.root)
    if hub.root != DocumentHub.for_kb(kb_dir).root:
        raise PermissionError("Cannot write to another owner's collection")
    material = await asyncio.to_thread(reading.manifest, material_id)
    try:
        doc = await asyncio.to_thread(
            hub.attach, material_id, "reading", material_id, allowed_doc_ids=allowed_doc_ids
        )
    except KeyError:
        doc, _ = await asyncio.to_thread(
            publish_reading_units,
            reading,
            material,
            (text for _, text in reading.iter_units(material_id)),
            hub,
        )
        if not doc:
            raise FileNotFoundError("Reading source is unavailable")
    raw = kb_dir / "raw"
    raw.mkdir(exist_ok=True)
    if raw.resolve().parent != kb_dir:
        raise ValueError("Invalid managed source directory")
    if not read_publication(kb_dir).writable().documents:
        # Do not select a partial native index over an existing, complete legacy one.
        files = [path for path in raw.rglob("*") if path.is_file()]
        if files and not await ingest_kb_sources(kb_dir, files, replace=True):
            raise ValueError(
                "This knowledge base contains sources that require its existing retrieval engine"
            )
    blob = await asyncio.to_thread(hub.resolve_raw, doc, allowed_doc_ids=allowed_doc_ids)
    display = Path(material.filename).name
    if display in {"", ".", ".."} or ":" in display:
        display = doc + ".txt"
    # Synthetic transcripts have no downloadable original. Expose them through IR only.
    has_source = reading.raw_path(material_id) or reading._find_raw(reading._dir(material_id))
    if has_source:
        with material_lock(kb_dir, "doc-ir-raw"):
            target = raw / display
            if target.exists() and not target.samefile(blob):
                target = raw / (Path(display).stem + "-" + doc + Path(display).suffix)
            if target.exists():
                if not target.samefile(blob):
                    raise ValueError("Collection contains a conflicting source filename")
            else:
                hub.link_raw(doc, target, allowed_doc_ids=allowed_doc_ids)
    begin_publication(kb_dir)
    introduced = {doc} - hub.collection_ids(kb_dir.name)
    try:
        await _thread(hub.mount_kb, doc, kb_dir.name, allowed_doc_ids=allowed_doc_ids)
        vectors = await settle_worker(
            index_native_vectors(
                hub,
                kb_id=kb_dir.name,
                doc_id=doc,
                chunks=hub.iter_chunks(doc, allowed_doc_ids=allowed_doc_ids),
            )
        )
        _publish(kb_dir, {doc}, replace=False, paths={target.name: doc} if has_source else {})
    finally:
        discard_unpublished(hub, kb_dir, introduced)
    return {
        "material_id": material_id,
        "document_id": doc,
        "knowledge_base": kb_dir.name,
        "embedded": vectors["embedded"],
        "reused": vectors["reused"],
        "mode": vectors["mode"],
    }


def publish_reading_units(reading, material, units, hub=None):
    """Bind one catalog identity and publish pre-extracted text (including old URL imports)."""
    from tempfile import TemporaryDirectory

    from deeptutor.reading.extract import Extraction, MediaItem

    hub = hub or DocumentHub.for_reading(reading.root)
    mid = material.material_id
    units = tuple(units)
    source = reading.raw_path(mid) or reading._find_raw(reading._dir(mid))
    media = []
    for item in reading.media_items(mid):
        name = item["name"]
        asset = reading.media_path(mid, name)
        if asset is not None and asset.is_file():
            media.append(
                MediaItem(
                    name,
                    item.get("mime") or item.get("mime_type", "application/octet-stream"),
                    asset.read_bytes(),
                    item.get("locator", 1),
                )
            )
    extracted = Extraction(
        units=units,
        unit=material.unit,
        extractor=material.extractor,
        title=material.title,
        has_raw_view=material.has_raw_view,
        render_mode=material.render_mode,
        outline=tuple(reading.outline(mid)),
        unit_refs=tuple(reading.unit_references(mid)),
        media=tuple(media),
    )
    try:
        doc = hub.attach(mid, "reading", mid)
    except KeyError:
        if source is not None and source.is_file():
            doc = hub.register(
                source, filename=material.filename, extraction=extracted, aliases=(mid,)
            )
        elif units and (material.render_mode == "text" or material.source_url):
            hub.root.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=hub.root) as directory:
                snapshot = Path(directory) / "reading-units.json"
                with snapshot.open("w", encoding="utf-8", newline="\n") as output:
                    json.dump(
                        {"format": "lucern.reading-units.v1", "material_id": mid, "units": units},
                        output,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                doc = hub.register(
                    snapshot, filename=material.filename, extraction=extracted, aliases=(mid,)
                )
        else:
            return None, False
        hub.attach(doc, "reading", mid)
    hub.update_transcript(doc, extracted)
    return doc, source is None


def migrate_reading(reading, hub):
    """Bind legacy aliases and catch up interrupted transcript publications."""
    counts = {"documents": 0, "aliases": 0, "missing_sources": 0, "text_snapshots": 0}
    for material in reading.list_materials():
        mid = material.material_id
        doc, snapshot = publish_reading_units(
            reading, material, (text for _, text in reading.iter_units(mid)), hub
        )
        if doc is None:
            counts["missing_sources"] += 1
            continue
        counts["documents"] += 1
        counts["aliases"] += int(doc != mid)
        counts["text_snapshots"] += int(snapshot)
    return counts
