"""Unified single-copy book ingestion across DocumentHub, ReadingStore, and global KBs."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime
import hashlib
import json
import logging
from pathlib import Path
import re
from typing import Any, Literal
import unicodedata

from deeptutor.core.book_contracts import (
    DocReadinessState,
    SmartTocEntryPayload,
    SmartTocExtractResponse,
    TocSource,
    UnifiedBookIngestResponse,
)
from deeptutor.knowledge.naming import validate_knowledge_base_name
from deeptutor.multi_user.paths import get_account_path_service
from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.extract import extract_material
from deeptutor.reading.material_lock import material_lock
from deeptutor.reading.models import OutlineEntry, ReadingError
from deeptutor.reading.smart_toc import (
    SmartTocResult,
    calibrate_printed_page_offset,
    estimate_toc_max_page,
    extract_smart_toc,
    extract_text_layer_smart_toc,
    finalize_smart_toc_entries,
    is_scanned_without_toc,
    is_text_layer_toc,
    normalize_cached_toc_hints,
)
from deeptutor.reading.store import ReadingStore, _safe_filename
from deeptutor.services.config.vault_settings import read_kb_config, write_kb_config
from deeptutor.services.doc_hub.catalog import DocumentHub, compute_searchable_text_ratio
from deeptutor.services.doc_hub.ingest import (
    _cached_extraction_from_dir,
    _ensure_source_meta_ratio,
    _publish,
    begin_publication,
    read_publication,
    settle_worker,
)
from deeptutor.services.doc_hub.ingest import (
    ready_documents as _ready_documents,
)
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.parsing import cache as parse_cache
from deeptutor.services.rag.vector_retrieval import index_native_vectors
from deeptutor.utils.vault_fields import credential_file_lock

logger = logging.getLogger(__name__)

_FORBIDDEN_KB_CHARS_RE = re.compile(r'[<>:"/\\|?*#%\x00-\x1f\x7f]')

_TIER1_SUBJECT_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "u_prob",
        re.compile(
            r"(?:概率论|数理统计|概率统计|浙大|盛骤|probability|stochastic|statistics|casella|ross)",
            re.I,
        ),
    ),
    (
        "u_calc",
        re.compile(
            r"(?:高等数学|微积分|数学分析|同济|常微分方程|复变函数|实变函数|calculus|real\s+analysis|rudin|stewart)",
            re.I,
        ),
    ),
    (
        "u_linalg",
        re.compile(
            r"(?:线性代数|线代|矩阵论|高等代数|strang|居余马|linear\s+algebra|matrix)",
            re.I,
        ),
    ),
)

_TIER2_SUBJECT_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "j_phys",
        re.compile(r"(?:(?:初中|初二|初三|八年级|九年级|中考).*物理)", re.I),
    ),
    (
        "h_phys",
        re.compile(
            r"(?:(?:高中|高一|高二|高三|高考|必修|选择性必修).*物理|物理.*(?:必修|选择性必修))",
            re.I,
        ),
    ),
    (
        "j_chem",
        re.compile(r"(?:(?:初中|初三|九年级|中考).*化学)", re.I),
    ),
    (
        "h_chem",
        re.compile(
            r"(?:(?:高中|高一|高二|高三|高考|必修|选择性必修).*化学|化学.*(?:必修|选择性必修))",
            re.I,
        ),
    ),
    (
        "h_bio",
        re.compile(
            r"(?:(?:高中|初中|高一|高二|高三|必修|选择性必修).*生物|生物学|分子与细胞|遗传与进化|biology)",
            re.I,
        ),
    ),
    (
        "j_math",
        re.compile(r"(?:初中数学|初一|初二|初三|七年级数学|八年级数学|九年级数学|中考数学)", re.I),
    ),
    (
        "h_math",
        re.compile(
            r"(?:高中数学|高一|高二|高三|必修|选择性必修|人教[AB]版.*数学|高考数学)", re.I
        ),
    ),
)

_TIER3_SUBJECT_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("math_general", re.compile(r"(?:数学|math(?:ematics)?|algebra|geometry)", re.I)),
    ("physics_general", re.compile(r"(?:物理|physics|mechanics|electromagnet)", re.I)),
    ("chemistry_general", re.compile(r"(?:化学|chemistry|organic|inorganic)", re.I)),
    ("biology_general", re.compile(r"(?:生物|biology|genetics|cell)", re.I)),
)


def infer_material_subject(name: str, file_names: list[str] | tuple[str, ...] = ()) -> str:
    """4-tier deterministic subject classifier aligned with the frontend taxonomy."""
    haystack = " ".join([str(name or ""), *(str(f or "") for f in file_names)])
    for rules in (_TIER1_SUBJECT_RULES, _TIER2_SUBJECT_RULES, _TIER3_SUBJECT_RULES):
        for subject_id, pattern in rules:
            if pattern.search(haystack):
                return subject_id
    return "general"


def _normalize_parse_cache_engine(
    raw: str | None,
) -> Literal["mineru", "docling", "vision_ocr", "rapidocr"] | None:
    val = str(raw or "").strip().lower()
    for engine in ("mineru", "docling", "vision_ocr", "rapidocr"):
        if val == engine or val.startswith(engine):
            return engine  # type: ignore[return-value]
    return None


def _sanitize_kb_candidate(raw: str, *, fallback_doc_id: str) -> str:
    cleaned = unicodedata.normalize("NFC", str(raw or ""))
    cleaned = _FORBIDDEN_KB_CHARS_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(". ")
    if not cleaned or cleaned in {".", ".."}:
        cleaned = f"book-{fallback_doc_id[:8]}"
    if len(cleaned) > 100:
        cleaned = cleaned[:100].rstrip(". ")
    return cleaned or f"book-{fallback_doc_id[:8]}"


def _resolve_kb_name(
    hub: DocumentHub,
    kb_base_dir: Path,
    *,
    doc_id: str,
    requested_kb_name: str | None,
    title_or_stem: str,
    existing_kbs: list[str],
) -> str:
    if requested_kb_name and requested_kb_name.strip():
        return validate_knowledge_base_name(requested_kb_name)

    for existing_name in existing_kbs:
        candidate_dir = kb_base_dir / existing_name
        if candidate_dir.is_dir() and doc_id in _ready_documents(candidate_dir):
            return existing_name

    base_name = _sanitize_kb_candidate(title_or_stem, fallback_doc_id=doc_id)
    candidate = validate_knowledge_base_name(base_name)
    kb_dir = kb_base_dir / candidate
    if kb_dir.exists() and doc_id not in _ready_documents(kb_dir):
        suffix = f"-{doc_id[:6]}"
        trimmed = candidate[: max(1, 120 - len(suffix))].rstrip(". ")
        candidate = validate_knowledge_base_name(f"{trimmed}{suffix}")
    return candidate


def _outline_to_smart_entries(
    outline: tuple[OutlineEntry, ...],
    unit_count: int,
    *,
    existing_ir_rows: list[dict[str, Any]] | None = None,
) -> list[SmartTocEntryPayload]:
    real_rows = [
        entry for entry in outline
        if not entry.synthesised and entry.title.strip() and 1 <= entry.locator <= unit_count
    ]
    if not real_rows:
        return []

    by_key: dict[tuple[int, str], dict[str, Any]] = {}
    for row in existing_ir_rows or ():
        title = str(row.get("title") or "").strip()
        start_p = int(row.get("start_page") or 0)
        if title and start_p >= 1:
            by_key.setdefault((start_p, title), row)

    sorted_rows = sorted(
        enumerate(real_rows),
        key=lambda item: (item[1].locator, int(item[1].level), item[0]),
    )

    entries: list[SmartTocEntryPayload] = []
    stack: list[tuple[int, str]] = []
    max_page = max(1, unit_count)
    for idx, (_orig_idx, entry) in enumerate(sorted_rows):
        start_p = entry.locator
        level_raw = int(entry.level or 1)
        level: Literal[1, 2, 3] = 1 if level_raw <= 1 else (2 if level_raw == 2 else 3)
        ir_match = by_key.get((start_p, entry.title.strip()))
        end_p = max_page
        if ir_match and isinstance(ir_match.get("end_page"), int):
            end_p = max(start_p, min(max_page, int(ir_match["end_page"])))
        else:
            for _, later in sorted_rows[idx + 1 :]:
                later_start = later.locator
                later_level = max(1, min(3, int(later.level or 1)))
                if later_level <= level and later_start > start_p:
                    end_p = later_start - 1
                    break
            end_p = max(start_p, min(max_page, end_p))
        while stack and stack[-1][0] >= level:
            stack.pop()
        node_id = str(ir_match["node_id"]) if ir_match and ir_match.get("node_id") else f"n{idx}"
        parent_id = (
            ir_match.get("parent_id")
            if ir_match and "parent_id" in ir_match
            else (stack[-1][1] if stack else None)
        )
        entries.append(
            SmartTocEntryPayload(
                node_id=node_id,
                parent_id=parent_id,
                level=level,
                title=entry.title.strip(),
                printed_page=entry.printed_page,
                start_page=start_p,
                end_page=end_p,
            )
        )
        stack.append((level, node_id))
    return entries


def _project_smart_toc(result: SmartTocResult, unit_count: int):
    """Only physical rows may enter IR, the reader outline and the typed preview."""
    outline = tuple(
        row for entry in result.entries
        if (row := entry.to_outline_entry()) is not None
        and row.verified_locator(unit_count, result.toc_source, result.printed_page_offset)
    )
    hints = [entry.to_dict() for entry in result.entries if not entry.calibrated]
    return outline, _outline_to_smart_entries(outline, unit_count), hints


def _persist_smart_toc_to_hub(
    hub: DocumentHub,
    doc_id: str,
    smart_entries: SequenceLike,
    outline_entries: tuple[OutlineEntry, ...],
    *,
    toc_source: TocSource,
    printed_page_offset: int | None,
    readiness_state: DocReadinessState,
    global_reading_book: bool = False,
    navigation_hints: list[dict[str, Any]] | None = None,
    max_toc_page: int | None = None,
) -> None:
    with material_lock(hub.root, doc_id), hub.connect() as conn:
        row = conn.execute(
            "SELECT active_rev FROM documents WHERE doc_id=?", (doc_id,)
        ).fetchone()
        if row is None:
            return
        rev = int(row["active_rev"])
        conn.execute("BEGIN IMMEDIATE")
        # A generated text outline must replace the page stubs in the same
        # transaction as its metadata. A reused parse with PDF bookmarks
        # passes no smart entries and keeps its original navigation.
        write_outline = toc_source == "vision_smart_toc" or (
            bool(smart_entries) and is_text_layer_toc(toc_source, printed_page_offset)
        )
        if write_outline:
            conn.execute("DELETE FROM ir_outline WHERE doc_id=? AND rev=?", (doc_id, rev))
            conn.executemany(
                "INSERT INTO ir_outline VALUES(?,?,?,?,?,?,?)",
                (
                    (
                        doc_id,
                        rev,
                        entry.node_id,
                        entry.parent_id,
                        int(entry.start_page),
                        int(entry.end_page),
                        entry.title,
                    )
                    for entry in smart_entries
                ),
            )
        meta_row = conn.execute(
            "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc_id,)
        ).fetchone()
        meta = json.loads(meta_row[0]) if meta_row else {}
        if navigation_hints is not None:
            meta["smart_toc_hints"] = navigation_hints
        if max_toc_page is not None and max_toc_page > 0:
            meta["smart_toc_max_toc_page"] = int(max_toc_page)
        if write_outline:
            meta["outline"] = [entry.to_dict() for entry in outline_entries]
        meta["toc_source"] = toc_source
        meta["printed_page_offset"] = printed_page_offset
        meta["readiness_state"] = readiness_state
        if global_reading_book:
            meta["global_reading_book"] = True
        conn.execute(
            "INSERT OR REPLACE INTO ir_source_meta VALUES(?,?)",
            (doc_id, json.dumps(meta, ensure_ascii=False)),
        )


SequenceLike = Any


def _hub_doc_state(
    hub: DocumentHub, doc_id: str
) -> tuple[bool, list[str], list[str], dict[str, Any], list[dict[str, Any]]]:
    if not hub.db_path.is_file():
        return False, [], [], {}, []
    with hub.connect(read_only=True) as conn:
        doc_row = conn.execute(
            "SELECT active_rev FROM documents WHERE doc_id=?", (doc_id,)
        ).fetchone()
        if doc_row is None:
            return False, [], [], {}, []
        rev = int(doc_row["active_rev"])
        kb_rows = conn.execute(
            "SELECT collection_id FROM collection_documents WHERE collection_kind='kb' AND doc_id=?",
            (doc_id,),
        ).fetchall()
        reading_rows = conn.execute(
            "SELECT collection_id FROM collection_documents WHERE collection_kind='reading' AND doc_id=?",
            (doc_id,),
        ).fetchall()
        meta_row = conn.execute(
            "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc_id,)
        ).fetchone()
        outline_rows = conn.execute(
            "SELECT node_id, parent_id, start_page, end_page, title FROM ir_outline WHERE doc_id=? AND rev=? ORDER BY rowid",
            (doc_id, rev),
        ).fetchall()
    meta = json.loads(meta_row[0]) if meta_row else {}
    return (
        True,
        [str(r[0]) for r in kb_rows],
        [str(r[0]) for r in reading_rows],
        meta if isinstance(meta, dict) else {},
        [dict(r) for r in outline_rows],
    )


def ensure_account_unified_material_in_store(
    material_id: str,
    target_store: ReadingStore,
    target_catalog: ReadingCatalogStore | None = None,
) -> bool:
    """Mirror an account-unified material into an active workspace ReadingStore with 0 extra blob bytes."""
    account_paths = get_account_path_service()
    account_reading_dir = account_paths.get_reading_dir().resolve()
    if target_store.root.resolve() == account_reading_dir:
        return False
    catalog = target_catalog or ReadingCatalogStore(target_store.root)
    if target_store.has_manifest(material_id) and catalog.get_material(material_id) is not None:
        return True

    hub = DocumentHub(account_paths.get_user_root())
    hub.reading_dir = account_paths.get_reading_dir()
    if not hub.db_path.is_file():
        return False

    account_store = ReadingStore(account_reading_dir)
    if not account_store.has_manifest(material_id):
        return False

    try:
        doc_id = hub.attach(material_id, "reading", material_id)
    except KeyError:
        return False

    with hub.connect(read_only=True) as conn:
        meta_row = conn.execute(
            "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc_id,)
        ).fetchone()
        is_unified = (
            conn.execute(
                "SELECT 1 FROM collection_documents WHERE doc_id=? AND collection_kind='kb' LIMIT 1",
                (doc_id,),
            ).fetchone()
            is not None
        )
    if not is_unified:
        return False
    try:
        meta = json.loads(meta_row[0]) if meta_row else {}
    except Exception:
        meta = {}
    if not meta.get("global_reading_book"):
        return False

    acc_manifest = account_store.manifest(material_id)
    raw_source = account_store.raw_path(material_id) or hub.resolve_raw(doc_id)
    if not raw_source or not raw_source.is_file():
        return False
    extraction = hub.extraction(doc_id)
    acc_outline = account_store.outline(material_id)
    if acc_outline and not extraction.outline:
        extraction = replace(extraction, outline=tuple(acc_outline))

    manifest = target_store.ingest(
        raw_source,
        filename=acc_manifest.filename,
        extraction=extraction,
        material_kind=acc_manifest.material_kind,
        classification_source=acc_manifest.classification_source,
        hub=hub,
        toc_source=acc_manifest.toc_source,
        printed_page_offset=acc_manifest.printed_page_offset,
        kb_id=acc_manifest.kb_id,
    )
    if acc_outline:
        manifest = target_store.update_outline(
            material_id,
            acc_outline,
            toc_source=acc_manifest.toc_source,
            printed_page_offset=acc_manifest.printed_page_offset,
            kb_id=acc_manifest.kb_id,
        )
    catalog.register_manifest(manifest)
    return True


def sync_account_unified_materials_to_store(
    target_store: ReadingStore,
    target_catalog: ReadingCatalogStore | None = None,
) -> None:
    """Mirror all account-unified books into *target_store* with zero duplicate blob bytes."""
    account_paths = get_account_path_service()
    account_reading_dir = account_paths.get_reading_dir().resolve()
    if target_store.root.resolve() == account_reading_dir:
        return
    hub = DocumentHub(account_paths.get_user_root())
    if not hub.db_path.is_file():
        return
    with hub.connect(read_only=True) as conn:
        rows = conn.execute(
            """SELECT DISTINCT r.doc_id, m.metadata_json
               FROM collection_documents r
               JOIN collection_documents k
                 ON k.doc_id = r.doc_id AND k.collection_kind = 'kb'
               LEFT JOIN ir_source_meta m
                 ON m.doc_id = r.doc_id
               WHERE r.collection_kind = 'reading'"""
        ).fetchall()
    catalog = target_catalog or ReadingCatalogStore(target_store.root)
    for row in rows:
        mid = str(row[0])
        try:
            meta = json.loads(row[1]) if row[1] else {}
        except Exception:
            meta = {}
        if not meta.get("global_reading_book"):
            continue
        if not target_store.has_manifest(mid) or catalog.get_material(mid) is None:
            try:
                ensure_account_unified_material_in_store(mid, target_store, catalog)
            except Exception:  # noqa: BLE001
                logger.debug("Account unified sync skipped for %s", mid, exc_info=True)


def _json_object(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read existing {path.name}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Invalid existing {path.name}")
    return value


def _validate_target(kb_dir: Path):
    """Validate raw provider names before any normalizer can silently coerce them."""
    from deeptutor.services.rag.factory import COMPATIBLE_NATIVE_PROVIDERS

    if kb_dir.is_symlink() or kb_dir.resolve().parent != kb_dir.parent.resolve():
        raise ValueError("Invalid knowledge base location")
    read_publication(kb_dir).writable()
    metadata = _json_object(kb_dir / "metadata.json")
    config = _json_object(kb_dir.parent / "kb_config.json") or {}
    entries = config.get("knowledge_bases", {})
    if not isinstance(entries, dict) or not isinstance(entries.get(kb_dir.name, {}), dict):
        raise ValueError("Invalid existing knowledge base configuration")
    entry = entries.get(kb_dir.name, {})
    for record in (metadata or {}, entry):
        if (
            str(record.get("type") or "indexed").strip().lower() != "indexed"
            or record.get("external_path")
            or record.get("vault_path")
            or (record.get("path") and record["path"] != kb_dir.name)
        ):
            raise ValueError("Book imports require a managed, indexed knowledge base")
        provider = str(record.get("rag_provider") or "").strip().lower()
        if provider and provider not in COMPATIBLE_NATIVE_PROVIDERS:
            raise ValueError("Incompatible knowledge base provider for book import")
        for field in ("file_hashes", "vector_status"):
            if not isinstance(record.get(field, {}), dict):
                raise ValueError(f"Invalid knowledge base {field}")
    return metadata, entry


def _reserve_book_target(hub, base, digest, intent, resolved_title, existing_kbs):
    """Remember the selected target before either the reading or KB mount."""
    key = hashlib.sha256(json.dumps(intent, sort_keys=True).encode()).hexdigest()
    journal = hub.root / "pending-book-imports" / f"{digest}-{key}.json"
    with material_lock(hub.root, "book-targets"):
        previous = _json_object(journal)
        if previous is not None:
            if previous.get("sha256") != digest or previous.get("intent") != intent:
                raise ValueError("Pending book identity mismatch")
            name = validate_knowledge_base_name(previous.get("target"))
            if intent["kb"] and name != intent["kb"]:
                raise ValueError("Pending book target mismatch")
        else:
            name = _resolve_kb_name(
                hub,
                base,
                doc_id=digest[:16],
                requested_kb_name=intent["kb"],
                title_or_stem=resolved_title,
                existing_kbs=existing_kbs,
            )
        kb_dir = base / name
        _validate_target(kb_dir)
        if previous is None:
            atomic_write_json(journal, {"sha256": digest, "intent": intent, "target": name})
        begin_publication(kb_dir)
    return name, journal


def _link_raw_and_mount_sync(
    hub: DocumentHub,
    kb_dir: Path,
    doc_id: str,
    display_name: str,
    resolved_kb_name: str,
) -> Path:
    raw_dir = kb_dir / "raw"
    blob = hub.resolve_raw(doc_id)
    digest = parse_cache.source_digest_from_path(blob)
    if digest[:16] != doc_id:
        raise ValueError("Invalid book blob")
    with material_lock(kb_dir, "doc-ir-publish"), material_lock(kb_dir, "doc-ir-raw"):
        _validate_target(kb_dir)
        raw_dir.mkdir(parents=True, exist_ok=True)
        if raw_dir.resolve().parent != kb_dir.resolve():
            raise ValueError("Invalid book source directory")
        display = Path(display_name)
        targets = [raw_dir / display, raw_dir / f"{display.stem}-{doc_id}{display.suffix}"]
        available = None
        for target in targets:
            if not target.exists():
                available = available or target
                continue
            if target.is_symlink() or not target.is_file():
                continue
            try:
                same = target.samefile(blob)
            except OSError:
                same = False
            if same or parse_cache.source_digest_from_path(target) == digest:
                break
        else:
            if available is None:
                raise ValueError("Collection contains conflicting source filenames")
            target = available
            hub.link_raw(doc_id, target)
            if parse_cache.source_digest_from_path(target) != digest:
                target.unlink()
                raise OSError("Copied book failed verification")
        hub.mount_kb(doc_id, resolved_kb_name)
        return target


async def _book_vector_state(hub, kb_name, doc_id):
    from deeptutor.services.parsing.progress import _redact

    chunks = await asyncio.to_thread(lambda: list(hub.iter_chunks(doc_id)))
    state = dict(mode="no_text", expected_chunks=0, confirmed_chunks=0, last_error=None)
    if not chunks:
        return state
    try:
        result = await settle_worker(
            index_native_vectors(
                hub,
                kb_id=kb_name,
                doc_id=doc_id,
                chunks=chunks,
            )
        )
        if result["mode"] == "lexical":
            return {**state, "mode": "lexical"}
        state.update(
            mode="vector",
            expected_chunks=len(chunks),
            signature=result.get("signature"),
            confirmed_chunks=result["confirmed_chunks"],
        )
        if state["confirmed_chunks"] != len(chunks):
            raise ValueError("Incomplete text vectors")
    except Exception as exc:
        state.update(
            mode="partial",
            expected_chunks=len(chunks),
            signature=getattr(exc, "signature", state.get("signature")),
            confirmed_chunks=getattr(exc, "confirmed_chunks", state["confirmed_chunks"]),
            last_error=_redact(str(exc) or type(exc).__name__),
        )
        logger.warning("Book vector indexing incomplete for %s: %s", kb_name, state["last_error"])
    return state


@dataclass(frozen=True)
class _Book:
    doc_id: str
    digest: str
    filename: str
    title: str
    subject: str
    vectors: dict


def _commit_library(kb_dir: Path, *, hub=None, book: _Book | None = None):
    """Re-read and merge both library files under the same lock as the receipt."""
    name = kb_dir.name
    metadata_file = kb_dir / "metadata.json"
    config_file = kb_dir.parent / "kb_config.json"
    with (
        material_lock(kb_dir, "doc-ir-publish"),
        credential_file_lock(config_file),
        ExitStack() as rollback,
    ):
        original, existing_entry = _validate_target(kb_dir)
        original_config = read_kb_config(config_file)
        config = deepcopy(original_config)
        entry = config.setdefault("knowledge_bases", {}).setdefault(name, {})
        if existing_entry and not entry:
            raise ValueError("Cannot safely merge existing knowledge base configuration")
        metadata = deepcopy(original or {})
        paths = {}
        if book is not None:
            if parse_cache.source_digest_from_path(kb_dir / "raw" / book.filename) != book.digest:
                raise ValueError("Book source changed before publication")
            paths[book.filename] = book.doc_id
            hashes = metadata.setdefault("file_hashes", {})
            hashes[book.filename] = book.digest
            if "file_hashes" in entry:
                entry["file_hashes"][book.filename] = book.digest
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            metadata.setdefault("name", name)
            metadata.setdefault("created_at", now)
            metadata.setdefault("description", f"Knowledge base: {name}")
            metadata.setdefault("version", "1.0")
            metadata.update(
                last_updated=now,
                last_indexed_at=now,
                last_indexed_count=len(hashes),
                last_indexed_action="upload" if original else "create",
            )
            provider = metadata.get("rag_provider") or entry.get("rag_provider") or "native"
            if not metadata.get("rag_provider"):
                metadata["rag_provider"] = provider
            if not entry.get("rag_provider"):
                entry["rag_provider"] = provider
            entry.setdefault("path", name)
            entry.setdefault("status", "ready")
            if book.subject:
                entry.update(subject_id=book.subject, subject_source="user_override")
            elif not entry.get("subject_id"):
                entry.update(
                    subject_id=infer_material_subject(book.title or name, [book.filename]),
                    subject_source="inferred",
                )

        def save_summary(receipt):
            summary = {
                key: receipt[key]
                for key in (
                    "searchable_text_ratio",
                    "scan_ocr_required",
                    "readiness_state",
                    "outline_count",
                )
                if key in receipt
            }
            if len(receipt["documents"]) == 1:
                summary.update(
                    toc_source=receipt.get("toc_source", "none"),
                    printed_page_offset=receipt.get("printed_page_offset"),
                )
            if book is not None:
                vectors = {**entry.get("vector_status", {}), **metadata.get("vector_status", {})}
                vectors[book.doc_id] = book.vectors
                active = {
                    doc: state for doc, state in vectors.items() if doc in receipt["documents"]
                }
                incomplete = any(state["mode"] == "partial" for state in active.values())
                other_rebuild = any(
                    target.get("needs_reindex") and not target.get("vector_reindex_only")
                    for target in (metadata, entry)
                )
                summary.update(
                    vector_status=active,
                    needs_reindex=incomplete or other_rebuild,
                    vector_reindex_only=incomplete and not other_rebuild,
                )
            for target in (metadata, entry):
                if len(receipt["documents"]) > 1:
                    target.pop("printed_page_offset", None)
                    target.pop("toc_source", None)
                target.update(summary)
            if original is None:
                rollback.callback(metadata_file.unlink, missing_ok=True)
            else:
                rollback.callback(atomic_write_json, metadata_file, original)
            atomic_write_json(metadata_file, metadata)
            rollback.callback(write_kb_config, config_file, original_config, previous=config)
            write_kb_config(config_file, config, previous=original_config)

        _publish(
            kb_dir,
            set(paths.values()),
            paths=paths,
            replace=False,
            commit_summary=save_summary,
            hub=hub,
        )
        rollback.pop_all()


async def unified_book_ingest(
    source_path: Path | str,
    *,
    filename: str | None = None,
    kb_name: str | None = None,
    subject_id: str | None = None,
    title: str | None = None,
    reuse: bool = True,
    reading_store: ReadingStore | None = None,
    material_kind: Literal["general", "paper"] | None = None,
    classification_source: Literal["auto", "user"] | None = None,
    vision_client: Any | None = None,
    offset_probe_fn: Any | None = None,
    global_reading: bool | None = None,
) -> UnifiedBookIngestResponse:
    """Ingest one document into account doc_hub, ReadingStore(s), Smart TOC, and account:kb:<name>."""
    path = Path(source_path)
    if not path.is_file():
        raise ReadingError(f"{path.name}: file not found")
    byte_size = path.stat().st_size
    if byte_size <= 0:
        raise ReadingError(f"{path.name} is empty")

    display_name = _safe_filename(filename or path.name, fallback=path.name)
    sha256 = await asyncio.to_thread(parse_cache.source_digest_from_path, path)
    doc_id = sha256[:16]

    account_paths = get_account_path_service()
    hub = DocumentHub(account_paths.get_user_root())
    hub.reading_dir = account_paths.get_reading_dir()
    kb_base_dir = account_paths.get_knowledge_bases_root()
    kb_base_dir.mkdir(parents=True, exist_ok=True)
    account_reading_dir = account_paths.get_reading_dir()
    if kb_name is not None and kb_name.strip():
        kb_name = validate_knowledge_base_name(kb_name)
        await asyncio.to_thread(_validate_target, kb_base_dir / kb_name)

    already_in_hub, existing_kbs, existing_readings, existing_meta, existing_ir_rows = (
        await asyncio.to_thread(_hub_doc_state, hub, doc_id)
    )
    deduplicated = bool(already_in_hub and reuse and (existing_kbs or existing_readings))

    # 1. Priority <1s global parse_cache hydration
    cache_dir = await asyncio.to_thread(parse_cache.lookup_best_ready, sha256)
    parse_cache_reused = False
    parse_cache_engine: Literal["mineru", "docling", "vision_ocr", "rapidocr"] | None = None

    if cache_dir is not None:
        cache_manifest = parse_cache.read_manifest(cache_dir) or {}
        raw_engine = str(cache_manifest.get("engine") or "mineru")
        parse_cache_engine = _normalize_parse_cache_engine(raw_engine)
        cached_ext = await asyncio.to_thread(_cached_extraction_from_dir, path, path, cache_dir)
        if cached_ext is not None:
            parse_cache_reused = True
            if not already_in_hub:
                await asyncio.to_thread(
                    hub.register, path, filename=display_name, extraction=cached_ext
                )
            else:
                prev_ratio = float(existing_meta.get("searchable_text_ratio", 0.0) or 0.0)
                if prev_ratio < 0.05 and compute_searchable_text_ratio(cached_ext.units) >= 0.05:
                    await asyncio.to_thread(hub.update_transcript, doc_id, cached_ext)
            await asyncio.to_thread(
                _ensure_source_meta_ratio, hub, doc_id, cache_engine=raw_engine
            )

    if not parse_cache_reused:
        if not already_in_hub:
            extracted = await asyncio.to_thread(extract_material, path)
            await asyncio.to_thread(
                hub.register, path, filename=display_name, extraction=extracted
            )
        await asyncio.to_thread(_ensure_source_meta_ratio, hub, doc_id)

    extraction = await asyncio.to_thread(hub.extraction, doc_id)
    _, existing_kbs, existing_readings, existing_meta, existing_ir_rows = await asyncio.to_thread(
        _hub_doc_state, hub, doc_id
    )
    searchable_text_ratio = compute_searchable_text_ratio(extraction.units)

    # 2. Judge the effective extraction even when a cached parse was reused.
    toc_source: TocSource = "none"
    printed_page_offset: int | None = None
    smart_entries: list[SmartTocEntryPayload] = []
    navigation_hints = None

    if (
        already_in_hub
        and existing_meta.get("toc_source") == "vision_smart_toc"
        and (extraction.outline or vision_client is None)
    ):
        toc_source = "vision_smart_toc"
        raw_off = existing_meta.get("printed_page_offset")
        printed_page_offset = raw_off if type(raw_off) is int else None
        extraction = replace(extraction, outline=tuple(
            e for e in extraction.outline
            if e.verified_locator(len(extraction.units), toc_source, printed_page_offset)
        ))
        smart_entries = _outline_to_smart_entries(
            extraction.outline, len(extraction.units), existing_ir_rows=existing_ir_rows
        )
    elif (
        already_in_hub
        and extraction.outline
        and is_text_layer_toc(
            existing_meta.get("toc_source"), existing_meta.get("printed_page_offset")
        )
    ):
        toc_source = "parse_cache"
        printed_page_offset = 0
    elif is_scanned_without_toc(extraction):
        try:
            smart_res = await extract_smart_toc(
                path,
                extraction,
                vision_client=vision_client,
                allow_client_resolution=False,  # automatic ingest requires an explicit client
                offset_probe_fn=offset_probe_fn,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Smart TOC extraction failed open for %s: %s", doc_id, exc)
            smart_res = None
        if smart_res is not None and smart_res.entries:
            toc_source = "vision_smart_toc"
            printed_page_offset = smart_res.printed_page_offset
            outline_tuple, smart_entries, navigation_hints = _project_smart_toc(
                smart_res, len(extraction.units)
            )
            extraction = replace(extraction, outline=outline_tuple)
    elif extraction.outline and any(not e.synthesised for e in extraction.outline):
        toc_source = "parse_cache" if parse_cache_reused else "pdf_bookmarks"

    if not smart_entries and extraction.outline:
        smart_entries = _outline_to_smart_entries(
            extraction.outline, len(extraction.units), existing_ir_rows=existing_ir_rows
        )

    readiness_state: DocReadinessState
    if searchable_text_ratio >= 0.05:
        readiness_state = "full_text_ready"
    elif smart_entries:
        readiness_state = "smart_toc_ready"
    else:
        readiness_state = "scan_unindexed"

    from deeptutor.services.workspace.context import current_workspace_id

    is_global_reading = (
        bool(global_reading) if global_reading is not None else (not current_workspace_id())
    )

    # Persist Smart TOC + readiness metadata into DocumentHub
    await asyncio.to_thread(
        _persist_smart_toc_to_hub,
        hub,
        doc_id,
        smart_entries if toc_source == "vision_smart_toc" else (),
        extraction.outline if toc_source == "vision_smart_toc" else (),
        toc_source=toc_source,
        printed_page_offset=printed_page_offset,
        readiness_state=readiness_state,
        global_reading_book=is_global_reading,
        navigation_hints=navigation_hints,
    )

    # 3. Resolve target global KB name & account:kb:<name>
    resolved_title = (title or "").strip() or extraction.title or Path(display_name).stem
    if await asyncio.to_thread(parse_cache.source_digest_from_path, path) != sha256:
        raise ValueError("Book source changed during import")
    intent = {
        "kb": (kb_name or "").strip(),
        "title": (title or "").strip(),
        "filename": display_name,
        "subject": (subject_id or "").strip(),
        "kind": material_kind,
        "global": is_global_reading,
    }
    resolved_kb_name, pending = await asyncio.to_thread(
        _reserve_book_target, hub, kb_base_dir, sha256, intent, resolved_title, existing_kbs
    )
    kb_id = f"account:kb:{resolved_kb_name}"

    # 4. Sync to ReadingStore(s) + ReadingCatalogStore (single-copy hard-linked raw)
    material_id = doc_id
    extraction_with_title = (
        replace(extraction, title=resolved_title) if resolved_title != extraction.title else extraction
    )

    def _sync_reading_target(target_store: ReadingStore) -> None:
        manifest = target_store.ingest(
            path,
            filename=display_name,
            extraction=extraction_with_title,
            material_kind=material_kind,
            classification_source=classification_source,
            hub=hub,
            toc_source=toc_source,
            printed_page_offset=printed_page_offset,
            kb_id=kb_id,
        )
        if toc_source == "vision_smart_toc":
            manifest = target_store.update_outline(
                material_id,
                extraction_with_title.outline,
                toc_source=toc_source,
                printed_page_offset=printed_page_offset,
                kb_id=kb_id,
            )
        ReadingCatalogStore(target_store.root).register_manifest(manifest)

    account_reading_store = ReadingStore(account_reading_dir)
    caller_store = reading_store if reading_store is not None else ReadingStore()
    if is_global_reading or caller_store.root.resolve() == account_reading_store.root.resolve():
        await asyncio.to_thread(_sync_reading_target, account_reading_store)

    if caller_store.root.resolve() != account_reading_store.root.resolve():
        await asyncio.to_thread(_sync_reading_target, caller_store)

    await asyncio.to_thread(hub.attach, doc_id, "reading", material_id)

    # 5. Mount global account:kb:<name> with zero-copy hub.link_raw (off-loop)
    kb_dir = kb_base_dir / resolved_kb_name
    raw_target = await settle_worker(
        asyncio.to_thread(
            _link_raw_and_mount_sync,
            hub,
            kb_dir,
            doc_id,
            display_name,
            resolved_kb_name,
        )
    )
    vectors = await _book_vector_state(hub, resolved_kb_name, doc_id)

    # 6. The reservation survives any interrupted commit, including a failed receipt write.
    book = _Book(doc_id, sha256, raw_target.name, resolved_title, intent["subject"], vectors)
    await settle_worker(asyncio.to_thread(_commit_library, kb_dir, hub=hub, book=book))
    pending.unlink(missing_ok=True)

    return UnifiedBookIngestResponse(
        doc_id=doc_id,
        sha256=sha256,
        material_id=material_id,
        kb_id=kb_id,
        deduplicated=deduplicated,
        parse_cache_reused=parse_cache_reused,
        parse_cache_engine=parse_cache_engine,
        readiness_state=readiness_state,
        searchable_text_ratio=searchable_text_ratio,
        toc_source=toc_source,
        printed_page_offset=printed_page_offset,
        outline_count=len(smart_entries),
        outline_preview=smart_entries[:50],
    )


def _resolve_target_doc_and_pdf(
    hub: DocumentHub,
    kb_base_dir: Path,
    *,
    kb_name: str | None = None,
    material_id: str | None = None,
    doc_id: str | None = None,
    reading_stores: list[ReadingStore],
) -> tuple[str | None, Path | None, list[str], str | None]:
    """Locate ``(doc_id, pdf_path, kb_names, material_id)`` from any of kb_name / material_id / doc_id."""
    resolved_doc_id = (doc_id or "").strip() or None
    resolved_material_id = (material_id or "").strip() or None
    clean_kb_name = (kb_name or "").strip()
    if clean_kb_name.startswith("account:kb:"):
        clean_kb_name = clean_kb_name[len("account:kb:") :].strip()
    if clean_kb_name:
        clean_kb_name = validate_knowledge_base_name(clean_kb_name)
    kb_names: list[str] = []
    if clean_kb_name:
        kb_names.append(clean_kb_name)

    if resolved_doc_id is None and resolved_material_id:
        if hub.db_path.is_file():
            with hub.connect(read_only=True) as conn:
                row = conn.execute(
                    """SELECT doc_id FROM collection_documents
                       WHERE collection_kind='reading' AND collection_id=? LIMIT 1""",
                    (resolved_material_id,),
                ).fetchone()
                if row:
                    resolved_doc_id = str(row[0])
                elif conn.execute(
                    "SELECT 1 FROM documents WHERE doc_id=?", (resolved_material_id,)
                ).fetchone():
                    resolved_doc_id = resolved_material_id

    if resolved_doc_id is None and clean_kb_name:
        kb_dir = kb_base_dir / clean_kb_name
        docs = sorted(_ready_documents(kb_dir)) if kb_dir.is_dir() else []
        if docs:
            resolved_doc_id = docs[0]
        elif hub.db_path.is_file():
            with hub.connect(read_only=True) as conn:
                row = conn.execute(
                    """SELECT doc_id FROM collection_documents
                       WHERE collection_kind='kb' AND collection_id=? LIMIT 1""",
                    (clean_kb_name,),
                ).fetchone()
                if row:
                    resolved_doc_id = str(row[0])

    pdf_path: Path | None = None
    if resolved_doc_id and hub.db_path.is_file():
        _, mounted_kbs, mounted_readings, _, _ = _hub_doc_state(hub, resolved_doc_id)
        for name in mounted_kbs:
            if name and name not in kb_names:
                kb_names.append(name)
        if resolved_material_id is None and mounted_readings:
            resolved_material_id = mounted_readings[0]
        try:
            cand = hub.resolve_raw(resolved_doc_id)
            if cand and cand.is_file():
                pdf_path = cand
        except Exception:  # noqa: BLE001
            pdf_path = None

    if pdf_path is None and resolved_material_id:
        for store in reading_stores:
            if store.has_manifest(resolved_material_id):
                cand = store.raw_path(resolved_material_id)
                if cand and cand.is_file():
                    pdf_path = cand
                    break

    if pdf_path is None and clean_kb_name:
        raw_dir = kb_base_dir / clean_kb_name / "raw"
        if raw_dir.is_dir():
            pdfs = sorted(p for p in raw_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")
            if pdfs:
                pdf_path = pdfs[0]

    return resolved_doc_id, pdf_path, kb_names, resolved_material_id


async def extract_smart_toc_for_target(
    *,
    kb_name: str | None = None,
    material_id: str | None = None,
    doc_id: str | None = None,
    force: bool = False,
    reextract_toc: bool = False,
    refresh_text_toc: bool = False,
    body_page_one_physical_page: int | None = None,
    manual_printed_page_offset: int | None = None,
    vision_client: Any | None = None,
    offset_probe_fn: Any | None = None,
    reading_store: ReadingStore | None = None,
) -> SmartTocExtractResponse:
    """On-demand VLM Smart TOC extraction for an existing scanned PDF in a KB or ReadingStore."""

    account_paths = get_account_path_service()
    hub = DocumentHub(account_paths.get_user_root())
    hub.reading_dir = account_paths.get_reading_dir()
    kb_base_dir = account_paths.get_knowledge_bases_root()
    account_reading_store = ReadingStore(account_paths.get_reading_dir())
    caller_store = reading_store if reading_store is not None else ReadingStore()
    reading_stores: list[ReadingStore] = [caller_store]
    if account_reading_store.root.resolve() != caller_store.root.resolve():
        reading_stores.append(account_reading_store)

    resolved_doc_id, pdf_path, kb_names, resolved_material_id = await asyncio.to_thread(
        _resolve_target_doc_and_pdf,
        hub,
        kb_base_dir,
        kb_name=kb_name,
        material_id=material_id,
        doc_id=doc_id,
        reading_stores=reading_stores,
    )
    from deeptutor.multi_user.learning_access import assert_learning_material

    assert_learning_material(resolved_material_id or resolved_doc_id or "")
    primary_kb_id = f"account:kb:{kb_names[0]}" if kb_names else None
    if pdf_path is None or not pdf_path.is_file():
        return SmartTocExtractResponse(
            ok=False,
            doc_id=resolved_doc_id or "",
            material_id=resolved_material_id,
            kb_id=primary_kb_id,
            readiness_state="scan_unindexed",
            toc_source="none",
            outline_count=0,
            outline_preview=[],
            vision_required=False,
            message="未找到可用于目录识别的 PDF 原文件。",
        )

    extraction = None
    existing_meta: dict[str, Any] = {}
    existing_ir_rows: list[dict[str, Any]] = []
    if resolved_doc_id and hub.db_path.is_file():
        try:
            extraction = await asyncio.to_thread(hub.extraction, resolved_doc_id)
            _, _, _, existing_meta, existing_ir_rows = await asyncio.to_thread(
                _hub_doc_state, hub, resolved_doc_id
            )
        except Exception:  # noqa: BLE001
            extraction = None
    if extraction is None:
        extraction = await asyncio.to_thread(extract_material, pdf_path)

    unit_count = len(extraction.units)
    manual_offset: int | None = None
    if body_page_one_physical_page is not None:
        if body_page_one_physical_page < 1 or body_page_one_physical_page > unit_count:
            raise ValueError(
                f"正文第 1 页对应的 PDF 页码必须在 1 到 {unit_count} 之间。"
            )
        manual_offset = int(body_page_one_physical_page) - 1
    elif manual_printed_page_offset is not None:
        if manual_printed_page_offset < 0 or manual_printed_page_offset >= unit_count:
            raise ValueError(
                f"正文页码偏移量必须在 0 到 {max(0, unit_count - 1)} 之间。"
            )
        manual_offset = int(manual_printed_page_offset)

    searchable_text_ratio = compute_searchable_text_ratio(extraction.units)
    real_existing = tuple(
        e for e in (extraction.outline or ()) if e.title.strip() and e.verified_locator(
            unit_count, existing_meta.get("toc_source", ""), existing_meta.get("printed_page_offset")
        )
    )
    if real_existing and not (force or reextract_toc or refresh_text_toc) and manual_offset is None:
        toc_src_raw = str(existing_meta.get("toc_source") or "pdf_bookmarks")
        toc_source: TocSource = (
            toc_src_raw
            if toc_src_raw in {"pdf_bookmarks", "parse_cache", "vision_smart_toc"}
            else "pdf_bookmarks"
        )  # type: ignore[assignment]
        entries = _outline_to_smart_entries(
            real_existing, unit_count, existing_ir_rows=existing_ir_rows
        )
        readiness: DocReadinessState = (
            "full_text_ready" if searchable_text_ratio >= 0.05 else "smart_toc_ready"
        )
        raw_off = existing_meta.get("printed_page_offset")
        offset_val = int(raw_off) if isinstance(raw_off, int) else None
        return SmartTocExtractResponse(
            ok=True,
            doc_id=resolved_doc_id or "",
            material_id=resolved_material_id,
            kb_id=primary_kb_id,
            readiness_state=readiness,
            toc_source=toc_source,
            printed_page_offset=offset_val,
            outline_count=len(entries),
            outline_preview=entries[:50],
            vision_required=False,
            message=f"已有 {len(entries)} 条目录项。",
        )

    cached_hints = (
        normalize_cached_toc_hints(existing_meta.get("smart_toc_hints"))
        if not reextract_toc and (not real_existing or manual_offset is not None)
        else []
    )
    raw_saved_max_toc = existing_meta.get("smart_toc_max_toc_page")
    saved_max_toc_page = (
        int(raw_saved_max_toc)
        if isinstance(raw_saved_max_toc, int)
        and not isinstance(raw_saved_max_toc, bool)
        and raw_saved_max_toc > 0
        else 0
    )

    smart_res: SmartTocResult | None = None
    resolved_max_toc_page = saved_max_toc_page
    if refresh_text_toc:
        # Explicit local repair of a previous text extraction. Never fall
        # through to a model, even if no heading survives the new filters.
        if is_text_layer_toc(
            existing_meta.get("toc_source"), existing_meta.get("printed_page_offset")
        ):
            smart_res = await asyncio.to_thread(extract_text_layer_smart_toc, extraction)
        if not smart_res or not smart_res.entries:
            return SmartTocExtractResponse(
                ok=False,
                doc_id=resolved_doc_id or "",
                material_id=resolved_material_id,
                kb_id=primary_kb_id,
                readiness_state="full_text_ready"
                if searchable_text_ratio >= 0.05
                else "scan_unindexed",
                toc_source="none",
                outline_count=0,
                outline_preview=[],
                vision_required=False,
                error_reason="text_outline_unchanged",
                message="未识别到可替换的正文标题，已保留原目录。",
            )
    elif cached_hints and manual_offset is not None:
        # Offline instant calibration from already-extracted hints (0 VLM calls).
        calibrated_entries = finalize_smart_toc_entries(
            cached_hints,
            offset=manual_offset,
            unit_count=unit_count,
        )
        smart_res = SmartTocResult(
            entries=calibrated_entries,
            toc_source="vision_smart_toc",
            printed_page_offset=manual_offset,
        )
    elif not cached_hints and not is_scanned_without_toc(extraction):
        # Clean digital-text PDFs (even when formula_review_pages flags math symbols)
        # can extract headings deterministically from their text layer without a VLM.
        text_toc = await asyncio.to_thread(extract_text_layer_smart_toc, extraction)
        if text_toc.entries:
            smart_res = text_toc

    if smart_res is None:
        client = vision_client
        if client is None:
            try:
                from deeptutor.services.llm.vision_bridge import resolve_vision_client

                client, _ = await asyncio.to_thread(resolve_vision_client)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Smart TOC vision client resolution failed: %s", exc)
                client = None
        if client is None:
            return SmartTocExtractResponse(
                ok=False,
                doc_id=resolved_doc_id or "",
                material_id=resolved_material_id,
                kb_id=primary_kb_id,
                readiness_state="full_text_ready" if searchable_text_ratio >= 0.05 else "scan_unindexed",
                toc_source="vision_smart_toc" if cached_hints else "none",
                outline_count=0,
                uncalibrated_count=len(cached_hints),
                calibration_required=bool(cached_hints),
                outline_preview=[],
                vision_required=True,
                message="请先在设置中配置支持视觉能力的模型，再进行扫描版目录识别。",
            )

        if cached_hints:
            # Reuse persisted hints and run ONLY stage-2 offset calibration (0 TOC VLM calls).
            if resolved_max_toc_page <= 0:
                resolved_max_toc_page = await asyncio.to_thread(
                    estimate_toc_max_page, pdf_path, extraction
                )
            calibration_diag: dict[str, str] = {}
            offset = await calibrate_printed_page_offset(
                pdf_path,
                cached_hints,
                extraction,
                max_toc_page=resolved_max_toc_page,
                client=client,
                timeout_sec=50.0,
                offset_probe_fn=offset_probe_fn,
                error_sink=calibration_diag,
            )
            calibrated_entries = finalize_smart_toc_entries(
                cached_hints,
                offset=offset,
                unit_count=unit_count,
            )
            cal_err = calibration_diag.get("error") if offset is None else None
            smart_res = SmartTocResult(
                entries=calibrated_entries,
                toc_source="vision_smart_toc",
                printed_page_offset=offset,
                error_reason=cal_err,
                calibration_error=cal_err,
            )
        else:
            smart_res = await extract_smart_toc(
                pdf_path,
                extraction,
                vision_client=client,
                offset_probe_fn=offset_probe_fn,
                manual_offset=manual_offset,
            )
            if smart_res.candidate_pages:
                resolved_max_toc_page = max(smart_res.candidate_pages)

    if not smart_res.entries:
        reason = getattr(smart_res, "error_reason", None)
        if reason == "timeout":
            err_msg = "视觉模型识别目录超时，请稍后重试，或在设置中切换响应更快的视觉模型。"
        elif reason and reason.startswith("vlm_error:"):
            err_msg = "视觉模型调用失败，请检查设置中的视觉模型配置、API 余额或网络连接。"
        else:
            err_msg = "未能在前 18 页识别到有效印刷目录，请确认 PDF 前部包含目录页或检查视觉模型连通性。"
        return SmartTocExtractResponse(
            ok=False,
            doc_id=resolved_doc_id or "",
            material_id=resolved_material_id,
            kb_id=primary_kb_id,
            readiness_state="full_text_ready" if searchable_text_ratio >= 0.05 else "scan_unindexed",
            toc_source="none",
            outline_count=0,
            uncalibrated_count=0,
            calibration_required=False,
            error_reason=reason,
            outline_preview=[],
            vision_required=False,
            message=err_msg,
        )

    outline_tuple, smart_entries, hints = _project_smart_toc(smart_res, unit_count)
    resolved_toc_source: TocSource = (
        smart_res.toc_source
        if smart_res.toc_source in {"pdf_bookmarks", "parse_cache", "vision_smart_toc"}
        else "vision_smart_toc"
    )
    readiness_state: DocReadinessState = (
        "full_text_ready" if searchable_text_ratio >= 0.05 else
        "smart_toc_ready" if smart_entries else "scan_unindexed"
    )

    if resolved_doc_id and hub.db_path.is_file():
        await asyncio.to_thread(
            _persist_smart_toc_to_hub,
            hub,
            resolved_doc_id,
            smart_entries,
            outline_tuple,
            toc_source=resolved_toc_source,
            printed_page_offset=smart_res.printed_page_offset,
            readiness_state=readiness_state,
            navigation_hints=hints,
            max_toc_page=resolved_max_toc_page or None,
        )

    def _sync_stores_and_kbs() -> None:
        if resolved_material_id:
            for store in reading_stores:
                if store.has_manifest(resolved_material_id):
                    manifest = store.update_outline(
                        resolved_material_id,
                        outline_tuple,
                        toc_source=resolved_toc_source,
                        printed_page_offset=smart_res.printed_page_offset,
                    )
                    ReadingCatalogStore(store.root).register_manifest(manifest)
        for name in kb_names:
            directory = kb_base_dir / name
            if directory.is_dir() and resolved_doc_id in _ready_documents(directory):
                _commit_library(directory, hub=hub)

    await asyncio.to_thread(_sync_stores_and_kbs)

    if not smart_entries and hints:
        cal_reason = (
            getattr(smart_res, "calibration_error", None)
            or getattr(smart_res, "error_reason", None)
            or "offset_calibration_failed"
        )
        if cal_reason == "offset_calibration_timeout":
            cal_msg = (
                f"已识别 {len(hints)} 条目录，但正文页码偏移校准超时；"
                "可直接点击「重新校准」或手动指定正文第 1 页对应的 PDF 页码。"
            )
        else:
            cal_msg = (
                f"已识别 {len(hints)} 条目录，但未能自动确认正文页码偏移；"
                "请点击「重新校准」或手动指定正文第 1 页对应的 PDF 页码。"
            )
        return SmartTocExtractResponse(
            ok=False,
            doc_id=resolved_doc_id or "",
            material_id=resolved_material_id,
            kb_id=primary_kb_id,
            readiness_state=readiness_state,
            toc_source=resolved_toc_source,
            printed_page_offset=None,
            outline_count=0,
            uncalibrated_count=len(hints),
            calibration_required=True,
            error_reason=cal_reason,
            outline_preview=[],
            vision_required=False,
            message=cal_msg,
        )

    return SmartTocExtractResponse(
        ok=True,
        doc_id=resolved_doc_id or "",
        material_id=resolved_material_id,
        kb_id=primary_kb_id,
        readiness_state=readiness_state,
        toc_source=resolved_toc_source,
        printed_page_offset=smart_res.printed_page_offset,
        outline_count=len(smart_entries),
        uncalibrated_count=len(hints),
        calibration_required=False,
        error_reason=None,
        outline_preview=smart_entries[:50],
        vision_required=False,
        message=(
            f"已从教材文本层提取 {len(smart_entries)} 条章节目录。"
            if resolved_toc_source == "parse_cache"
            else (
                f"已校准 {len(smart_entries)} 条章节目录。"
                + (f"另有 {len(hints)} 条未校准，仅供导航。" if hints else "")
            )
        ),
    )


__all__ = [
    "ensure_account_unified_material_in_store",
    "extract_smart_toc_for_target",
    "infer_material_subject",
    "sync_account_unified_materials_to_store",
    "unified_book_ingest",
]
