"""Zero-LLM document role classification, persistence, and dual-pool routing helpers.

Classifies knowledge-base documents into 4 orthogonal roles:
- ``syllabus``  — exam syllabus / curriculum outline / scope specification
- ``past_exam`` — past exam papers / mock tests / real test papers
- ``slides``    — instructor PPT / lecture slides / class handouts
- ``textbook``  — reference textbooks / thick monographs (default fallback)

Two retrieval pools are derived from these roles:
- ``exam_target`` = ``{"syllabus", "past_exam"}``
- ``reference``   = ``{"textbook", "slides"}``
"""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
from pathlib import Path
import re
import threading
from typing import Any, Literal

from deeptutor.services.file_io import atomic_write_json

DocRole = Literal["syllabus", "past_exam", "slides", "textbook"]
DocRoleSource = Literal["manual", "auto"]

VALID_DOC_ROLES: frozenset[str] = frozenset({"syllabus", "past_exam", "slides", "textbook"})
EXAM_TARGET_ROLES: frozenset[str] = frozenset({"syllabus", "past_exam"})
REFERENCE_ROLES: frozenset[str] = frozenset({"textbook", "slides"})

_SLIDES_EXTENSIONS: frozenset[str] = frozenset({".ppt", ".pptx", ".key", ".odp"})
_TEXT_EXTENSIONS: frozenset[str] = frozenset({".md", ".markdown", ".txt", ".rst", ".csv"})

_SYLLABUS_NAME_RE = re.compile(
    r"(?:考纲|考试大纲|教学大纲|复习大纲|课程大纲|大纲|考点清单|考核说明|考核大纲|考查范围"
    r"|syllabus|exam[\s_-]*outline|exam[\s_-]*scope|course[\s_-]*outline|curriculum|blueprint)",
    re.I,
)
_PAST_EXAM_NAME_RE = re.compile(
    r"(?:真题|试卷|试题|模拟卷|模拟题|样卷|押题卷|期末卷|期中卷|期中考试|期末考试|统考|联考|历年"
    r"|past[\s_-]*exam|exam[\s_-]*paper|mock[\s_-]*exam|midterm|final[\s_-]*exam|test[\s_-]*paper|quiz[\s_-]*paper"
    r"|(?:19|20)\d{2}\s*年?.*(?:卷|试题|真题|期末|期中|paper|test|midterm|final))",
    re.I,
)
_SLIDES_NAME_RE = re.compile(
    r"(?:讲义|课件|板书|复习笔记|课堂笔记|第\s*\d+\s*讲|ppt|slides?|lecture|handout|lec\s*\d+|ch\d+[\s_-]*slides?)",
    re.I,
)
_TEXTBOOK_NAME_RE = re.compile(
    r"(?:教材|教科书|参考书|全书|教程|导论|概论|原理|指南|手册|第[一二三四五六七八九十\d]+版"
    r"|textbook|handbook|manual|monograph|edition)",
    re.I,
)

# First-page / opening-text heuristic signals (0-LLM)
_PAST_EXAM_TEXT_SIGNALS: tuple[re.Pattern[str], ...] = (
    re.compile(r"每(?:小)?题\s*\d+(?:\.\d+)?\s*分"),
    re.compile(r"(?:试卷)?满分\s*[:：]?\s*\d+(?:\.\d+)?\s*分"),
    re.compile(r"考试时间\s*[:：]?\s*\d+\s*分钟"),
    re.compile(r"(?:总分|卷面分)\s*[:：]?\s*\d+"),
    re.compile(r"一\s*[、.．]\s*(?:单项)?选择题"),
    re.compile(r"(?:答题卡|考号|准考证号|密封线)"),
    re.compile(r"(?:total\s+(?:score|points|marks)\s*[:=]?\s*\d+|time\s+allowed\s*[:=]?\s*\d+|points?\s+each)", re.I),
    re.compile(r"(?:part\s+[i1]\s*[:.-]?\s*multiple\s+choice|answer\s+all\s+questions)", re.I),
)

_SYLLABUS_TEXT_SIGNALS: tuple[re.Pattern[str], ...] = (
    re.compile(r"考核目标|考查目标|教学目标"),
    re.compile(r"考试范围|考查范围|考核范围"),
    re.compile(r"考试大纲|教学大纲|课程大纲"),
    re.compile(r"考试要求|考核要求|考核要点|考核内容"),
    re.compile(r"试卷结构|题型比例|分值比例"),
    re.compile(r"(?:掌握|熟悉|了解).{0,80}(?:掌握|熟悉|了解)", re.S),
    re.compile(r"(?:exam\s+scope|exam\s+outline|learning\s+outcomes|assessment\s+objectives|syllabus)", re.I),
)

# Intent regex for auto-locking the exam_target pool when dual-pool isolation is active
EXAM_TARGET_QUERY_RE = re.compile(
    r"(?:考纲|大纲|考点|考试范围|考查范围|考核范围|考核目标|考核要点|考试重点|考查重点|考核重点|复习重点|期末重点|期中重点|考试要点|考哪些|高频|占分|分值|考频|真题|历年|题型|重点模块|必考|考什么|怎么考"
    r"|\bsyllabus\b"
    r"|\b(?:exam|midterm|final|course)\s+(?:exam\s+)?(?:scope|outline|weights?|focus|topics?|blueprint|coverage|(?:study\s+)?guide)\b"
    r"|\bpast\s+exams?\b|\bhigh[- ]frequency\b)",
    re.I,
)

ROLE_LABELS: dict[str, dict[str, str]] = {
    "zh": {
        "syllabus": "考纲",
        "past_exam": "真题",
        "slides": "讲义",
        "textbook": "教材",
    },
    "en": {
        "syllabus": "syllabus",
        "past_exam": "past_exam",
        "slides": "slides",
        "textbook": "textbook",
    },
}


def normalize_doc_role(raw: Any, *, default: DocRole = "textbook") -> DocRole:
    """Normalize a raw role string into a valid orthogonal role."""
    cleaned = str(raw or "").strip().lower()
    if cleaned in VALID_DOC_ROLES:
        return cleaned  # type: ignore[return-value]
    return default


def resolve_doc_role_filter(doc_role: str | None) -> frozenset[str] | None:
    """Resolve a caller-supplied ``doc_role`` selector into concrete roles for ``RetrievalScope``.

    Explicit ``doc_role="textbook"`` locks to the reference knowledge pool
    (``textbook`` + ``slides``) so textbook-slicing and concept lookup exclude
    syllabus and past-exam noise while retaining instructor handouts.
    """
    cleaned = str(doc_role or "").strip().lower()
    if not cleaned or cleaned == "all":
        return None
    if cleaned == "exam_target":
        return EXAM_TARGET_ROLES
    if cleaned in {"textbook", "reference"}:
        return REFERENCE_ROLES
    if cleaned in VALID_DOC_ROLES:
        return frozenset({cleaned})
    return None


def is_exam_target_query(query: str) -> bool:
    """Return True when ``query`` expresses an exam-scope / syllabus / frequency intent."""
    return bool(EXAM_TARGET_QUERY_RE.search(str(query or "")))


_EXAM_FRAMING_STRIP_RE = re.compile(
    r"(?:请问|请帮我|帮我|告诉我|查一下|查询|看看|一下"
    r"|这门课程?的?|本门?课程?的?|该课程?的?|此课程?的?|本学科的?|该学科的?|本科目的?|该科目的?|这门科目的?|这科的?|这门的?|期末考试的?|期中考试的?|期末的?|期中的?|复习的?"
    r"|(?:[是在])?(?:考试大纲|教学大纲|课程大纲|复习大纲|考纲|大纲|考试范围|考查范围|考核范围|考核目标|考核要点|考核要求|考核内容|考试重点|考查重点|考核重点|复习重点|期末重点|期中重点|考试要点|高频考点|重点模块|真题|历年|试卷|考点|题型|占分|分值|考频|必考|高频|重点|内容|范围|概况|总览|考试|考查|考核)(?:里面?|之中|中)?(?:的)?"
    r"|有没有|有哪些|有什么|是什么|怎么考|考什么|考哪些|考频高吗|必考吗|高频吗|重点吗|要求是什么|有哪些要求|要求|在不在|属不属于|高吗"
    r"|\b(?:what|which|how|is|are|does|do|the|this|that|my|our|in|on|of|for|about|course|subject|class|syllabus"
    r"|(?:exam|midterm|final)\s+(?:scope|outline|weights?|focus|topics?|blueprint|coverage|(?:study\s+)?guide)"
    r"|past\s+exams?|high[- ]frequency|study\s+guide|guide|scope|overview|topics?|exam|exams|final|midterm|main|key\s+points?|requirements?|covered|cover|included|include)\b)",
    re.I,
)


def strip_exam_intent_framing(query: str) -> str:
    """Strip conversational exam-intent wrapper words without mangling CJK terms containing ``里`` or ``中``."""
    cleaned = _EXAM_FRAMING_STRIP_RE.sub(" ", str(query or ""))
    cleaned = re.sub(r"[?？。！!、，,；;：:（）()\[\]【】《》\"'“”‘’]+", " ", cleaned)
    # Remove only standalone boundary particles or trailing question particles, never interior CJK characters.
    cleaned = re.sub(r"(?:^|\s)(?:的|在|是|吗|呢|里|中)+(?=\s|$)", " ", cleaned)
    cleaned = re.sub(r"(?:^|\s)的+|的+(?:\s|$)", " ", cleaned)
    cleaned = re.sub(r"[吗呢]+(?=\s|$)", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _probe_file_signals(path: Path) -> tuple[int | None, str]:
    """Lazily inspect page count and opening text without heavy top-level imports."""
    suffix = path.suffix.lower()
    if not path.is_file():
        return None, ""
    if suffix == ".pdf":
        try:
            from deeptutor.services.pdf_backend import open_pdf

            with open_pdf(path) as doc:
                page_count = len(doc)
                chunks: list[str] = []
                for idx in range(min(2, page_count)):
                    txt = str(doc[idx].extract_text() or "").strip()
                    if txt:
                        chunks.append(txt[:2000])
                return page_count, "\n".join(chunks)
        except Exception:
            return None, ""
    if suffix in _TEXT_EXTENSIONS:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")[:4000]
            return None, text
        except OSError:
            return None, ""
    return None, ""


def _score_text_signals(text: str) -> tuple[int, int]:
    """Return ``(past_exam_hits, syllabus_hits)`` on opening text."""
    if not text:
        return 0, 0
    exam_hits = sum(1 for pat in _PAST_EXAM_TEXT_SIGNALS if pat.search(text))
    syl_hits = sum(1 for pat in _SYLLABUS_TEXT_SIGNALS if pat.search(text))
    return exam_hits, syl_hits


def infer_document_role(
    path: Path | str | None = None,
    *,
    filename: str | None = None,
    page_count: int | None = None,
    first_page_text: str | None = None,
) -> DocRole:
    """Infer one of the 4 orthogonal document roles using deterministic 0-LLM rules."""
    resolved_path = Path(path) if path is not None else None
    display_name = str(filename or (resolved_path.name if resolved_path is not None else "")).strip()
    suffix = Path(display_name).suffix.lower() if display_name else (
        resolved_path.suffix.lower() if resolved_path is not None else ""
    )

    # 1. Explicit presentation formats always belong to slides unless filename screams exam/syllabus.
    if suffix in _SLIDES_EXTENSIONS:
        if _SYLLABUS_NAME_RE.search(display_name):
            return "syllabus"
        if _PAST_EXAM_NAME_RE.search(display_name):
            return "past_exam"
        return "slides"

    # 2. Filename signals — never short-circuit when textbook/slides hints conflict or page count is thick.
    syl_name = bool(_SYLLABUS_NAME_RE.search(display_name))
    exam_name = bool(_PAST_EXAM_NAME_RE.search(display_name))
    slides_name = bool(_SLIDES_NAME_RE.search(display_name))
    book_name = bool(_TEXTBOOK_NAME_RE.search(display_name))

    unambiguous_syl = syl_name and not exam_name and not book_name and not slides_name
    unambiguous_exam = exam_name and not syl_name and not book_name and not slides_name

    # Fast path only when we don't have a conflicting page_count or local file to probe.
    if resolved_path is None and page_count is None and first_page_text is None:
        if unambiguous_syl:
            return "syllabus"
        if unambiguous_exam:
            return "past_exam"
        if slides_name and not book_name:
            return "slides"
        if book_name:
            return "textbook"

    # 3. Probe opening text & page count when available (needed to protect thick textbooks from false exam/syllabus hits).
    probed_pages = page_count
    probed_text = first_page_text
    if resolved_path is not None and (probed_pages is None or probed_text is None):
        p_pages, p_text = _probe_file_signals(resolved_path)
        if probed_pages is None:
            probed_pages = p_pages
        if probed_text is None:
            probed_text = p_text

    exam_hits, syl_hits = _score_text_signals(probed_text or "")

    # Thick document (>= 80 pages) without strong exam-paper header is a textbook.
    if probed_pages is not None and probed_pages >= 80 and exam_hits == 0:
        return "textbook"

    # Strong exam-paper opening header overrides ambiguous filename unless thick textbook without header.
    if exam_hits >= 2 and (probed_pages is None or probed_pages < 60 or exam_name):
        return "past_exam"
    if exam_hits >= 1 and exam_name and not book_name:
        return "past_exam"

    if syl_hits >= 2 and (probed_pages is None or probed_pages < 60) and not book_name:
        return "syllabus"
    if syl_hits >= 1 and syl_name and not book_name:
        return "syllabus"

    if unambiguous_syl:
        return "syllabus"
    if unambiguous_exam:
        return "past_exam"
    if slides_name and not book_name:
        return "slides"
    if book_name:
        return "textbook"
    if syl_name and not exam_name:
        return "syllabus"
    if exam_name:
        return "past_exam"

    # Single strong header signal on short documents (< 25 pages).
    if probed_pages is None or probed_pages < 25:
        if exam_hits >= 1 and exam_hits > syl_hits:
            return "past_exam"
        if syl_hits >= 1 and syl_hits > exam_hits:
            return "syllabus"

    return "textbook"


def infer_document_role_from_metadata(
    filename: str,
    metadata: Mapping[str, Any] | None = None,
) -> DocRole:
    """Fast metadata-only inference used inside SQLite read paths (no extra file I/O)."""
    meta = metadata or {}
    stored = str(meta.get("doc_role") or "").strip().lower()
    if stored in VALID_DOC_ROLES:
        return stored  # type: ignore[return-value]
    raw_pages = meta.get("unit_count")
    page_count = int(raw_pages) if isinstance(raw_pages, int) and not isinstance(raw_pages, bool) else None
    title = str(meta.get("title") or "").strip()
    outline = meta.get("outline")
    outline_sample = ""
    if isinstance(outline, list):
        outline_sample = "\n".join(
            str(entry.get("title") or "")
            for entry in outline[:12]
            if isinstance(entry, dict) and entry.get("title")
        )
    sample_text = "\n".join(part for part in (title, outline_sample) if part)
    return infer_document_role(
        None,
        filename=filename,
        page_count=page_count,
        first_page_text=sample_text,
    )


_METADATA_LOCKS_GUARD = threading.Lock()
_METADATA_LOCKS: dict[str, threading.Lock] = {}


def _kb_metadata_lock(kb_dir: Path) -> threading.Lock:
    key = str(Path(kb_dir).resolve())
    with _METADATA_LOCKS_GUARD:
        lock = _METADATA_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _METADATA_LOCKS[key] = lock
        return lock


def _normalize_rel_path(rel_path: str) -> str:
    return str(rel_path or "").replace("\\", "/").strip("/")


def resolve_hub_document_roles(
    docs: Mapping[str, Mapping[str, Any]],
    meta_by_doc: Mapping[str, Mapping[str, Any]],
    stored_roles: Mapping[str, str],
) -> dict[str, DocRole]:
    """Resolve collision-safe roles for DocumentHub rows.

    Precedence:
    1. Exact ``doc_id`` or exact normalized relpath match in ``stored_roles``.
    2. Persisted ``ir_source_meta.doc_role`` on the DocumentHub document row.
    3. Unambiguous legacy bare-basename fallback ONLY when at least one side has
       no directory prefix (``"/" not in norm_name or "/" not in stored_key``)
       and the basename is unique in both ``docs`` and ``stored_roles``.
    4. Fast metadata-only inference via ``infer_document_role_from_metadata``.
    """
    norm_stored: dict[str, DocRole] = {}
    stored_base_counts: dict[str, int] = {}
    stored_by_base: dict[str, tuple[str, DocRole]] = {}
    for raw_key, raw_role in stored_roles.items():
        nk = _normalize_rel_path(str(raw_key))
        nr = str(raw_role or "").strip().lower()
        if not nk or nr not in VALID_DOC_ROLES:
            continue
        norm_stored[nk] = nr  # type: ignore[assignment]
        base_k = nk.rsplit("/", 1)[-1]
        stored_base_counts[base_k] = stored_base_counts.get(base_k, 0) + 1
        stored_by_base[base_k] = (nk, nr)  # type: ignore[assignment]

    doc_base_counts: dict[str, int] = {}
    for info in docs.values():
        nf = _normalize_rel_path(str(info.get("filename") or ""))
        bf = nf.rsplit("/", 1)[-1] if nf else ""
        if bf:
            doc_base_counts[bf] = doc_base_counts.get(bf, 0) + 1

    resolved: dict[str, DocRole] = {}
    for doc_id, info in docs.items():
        filename = str(info.get("filename") or "")
        norm_name = _normalize_rel_path(filename)
        basename = norm_name.rsplit("/", 1)[-1] if norm_name else ""
        doc_meta = meta_by_doc.get(doc_id) or {}
        hub_role = str(doc_meta.get("doc_role") or "").strip().lower()

        exact = norm_stored.get(doc_id) or (norm_stored.get(norm_name) if norm_name else None)
        if exact is not None:
            resolved[doc_id] = exact
            continue
        if hub_role in VALID_DOC_ROLES:
            resolved[doc_id] = hub_role  # type: ignore[assignment]
            continue
        if (
            basename
            and doc_base_counts.get(basename, 0) == 1
            and stored_base_counts.get(basename, 0) == 1
        ):
            stored_key, base_role = stored_by_base[basename]
            # Legacy bare-basename fallback only; never cross-match distinct subdirs (a/x.md vs b/x.md).
            if "/" not in norm_name or "/" not in stored_key:
                resolved[doc_id] = base_role
                continue
        resolved[doc_id] = infer_document_role_from_metadata(filename, doc_meta)
    return resolved


def _read_metadata_dict(kb_dir: Path) -> dict[str, Any]:
    meta_path = Path(kb_dir) / "metadata.json"
    if not meta_path.is_file():
        return {}
    try:
        parsed = json.loads(meta_path.read_text(encoding="utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_metadata_dict(kb_dir: Path, data: dict[str, Any]) -> None:
    meta_path = Path(kb_dir) / "metadata.json"
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(meta_path, data)


def load_stored_document_roles(kb_dir: Path) -> tuple[dict[str, DocRole], dict[str, DocRoleSource]]:
    """Read persisted ``document_roles`` and ``document_role_sources`` from ``metadata.json``."""
    meta = _read_metadata_dict(kb_dir)
    raw_roles = meta.get("document_roles")
    raw_sources = meta.get("document_role_sources")
    roles: dict[str, DocRole] = {}
    sources: dict[str, DocRoleSource] = {}
    if isinstance(raw_roles, dict):
        for key, val in raw_roles.items():
            norm_key = _normalize_rel_path(str(key))
            norm_val = str(val or "").strip().lower()
            if norm_key and norm_val in VALID_DOC_ROLES:
                roles[norm_key] = norm_val  # type: ignore[assignment]
                src = (
                    str(raw_sources.get(key) or raw_sources.get(norm_key) or "").strip().lower()
                    if isinstance(raw_sources, dict)
                    else ""
                )
                sources[norm_key] = "manual" if src == "manual" else "auto"
    return roles, sources


def sync_doc_role_to_hub(
    kb_dir: Path,
    rel_path: str,
    role: DocRole,
    *,
    doc_id: str | None = None,
) -> int:
    """Synchronize ``doc_role`` into ``DocumentHub.ir_source_meta.metadata_json``.

    Never creates a new SQLite database if DocumentHub has not been initialized yet.
    """
    from deeptutor.services.doc_hub.catalog import DocumentHub

    kb_path = Path(kb_dir)
    hub = DocumentHub.for_kb(kb_path)
    if not hub.db_path.is_file():
        return 0

    norm_rel = _normalize_rel_path(rel_path)
    basename = Path(norm_rel).name
    candidate_doc_ids: set[str] = set()
    if doc_id:
        candidate_doc_ids.add(str(doc_id))

    raw_file = kb_path / "raw" / norm_rel if norm_rel else None
    file_doc_id: str | None = None
    if raw_file is not None and raw_file.is_file():
        try:
            with raw_file.open("rb") as handle:
                file_doc_id = hashlib.file_digest(handle, "sha256").hexdigest()[:16]
            candidate_doc_ids.add(file_doc_id)
        except OSError:
            file_doc_id = None

    updated = 0
    try:
        with hub.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """
                SELECT DISTINCT d.doc_id, d.filename, m.metadata_json
                FROM collection_documents c
                JOIN documents d ON d.doc_id = c.doc_id
                LEFT JOIN ir_source_meta m ON m.doc_id = d.doc_id
                WHERE c.collection_kind = 'kb' AND c.collection_id IN (?, ?)
                """,
                (kb_path.name, f"account:kb:{kb_path.name}"),
            ).fetchall()
            exact_matches: list[tuple[str, str | None]] = []
            basename_matches: list[tuple[str, str, str | None]] = []
            for row in rows:
                r_doc_id = str(row["doc_id"])
                r_name = _normalize_rel_path(str(row["filename"] or ""))
                if r_doc_id in candidate_doc_ids or (norm_rel and r_name == norm_rel):
                    exact_matches.append((r_doc_id, row["metadata_json"]))
                elif (
                    basename
                    and Path(r_name).name == basename
                    and ("/" not in r_name or "/" not in norm_rel)
                ):
                    # Legacy bare-basename fallback only; never match distinct subdirs (a/x.md vs b/x.md).
                    basename_matches.append((r_doc_id, r_name, row["metadata_json"]))
            # Never clobber sibling subfolders or an existing distinct root file sharing a basename.
            matched_ids: list[tuple[str, str | None]] = []
            if exact_matches:
                matched_ids = exact_matches
            elif len(basename_matches) == 1:
                b_doc_id, b_name, b_meta = basename_matches[0]
                distinct_existing_file = False
                if b_name and norm_rel and b_name != norm_rel:
                    cand_raw = kb_path / "raw" / b_name
                    if cand_raw.is_file():
                        distinct_existing_file = True
                if not distinct_existing_file:
                    matched_ids = [(b_doc_id, b_meta)]
            for r_doc_id, raw_meta in matched_ids:
                meta_obj: dict[str, Any] = {}
                if isinstance(raw_meta, str) and raw_meta.strip():
                    try:
                        parsed = json.loads(raw_meta)
                        if isinstance(parsed, dict):
                            meta_obj = parsed
                    except ValueError:
                        meta_obj = {}
                if meta_obj.get("doc_role") == role:
                    continue
                meta_obj["doc_role"] = role
                encoded = json.dumps(meta_obj, ensure_ascii=False)
                if raw_meta is None:
                    conn.execute(
                        "INSERT OR REPLACE INTO ir_source_meta VALUES(?, ?)",
                        (r_doc_id, encoded),
                    )
                else:
                    conn.execute(
                        "UPDATE ir_source_meta SET metadata_json = ? WHERE doc_id = ?",
                        (encoded, r_doc_id),
                    )
                updated += 1
    except Exception:
        return updated
    return updated


def resolve_kb_document_roles(
    kb_dir: Path,
    *,
    persist_auto: bool = False,
    sync_hub: bool = False,
) -> tuple[dict[str, DocRole], dict[str, DocRoleSource]]:
    """Resolve roles for every raw document in ``kb_dir/raw`` (preserving manual overrides)."""
    kb_path = Path(kb_dir)
    raw_dir = kb_path / "raw"
    stored_roles, stored_sources = load_stored_document_roles(kb_path)
    resolved_roles: dict[str, DocRole] = {}
    resolved_sources: dict[str, DocRoleSource] = {}
    dirty = False

    if raw_dir.is_dir():
        for entry in sorted(raw_dir.rglob("*"), key=lambda p: str(p).lower()):
            if not entry.is_file() or entry.name.startswith("."):
                continue
            if any(part.startswith(".") for part in entry.relative_to(raw_dir).parts):
                continue
            rel = entry.relative_to(raw_dir).as_posix()
            if rel in stored_roles:
                role = stored_roles[rel]
                source = stored_sources.get(rel, "auto")
            else:
                role = infer_document_role(entry, filename=rel)
                source = "auto"
                dirty = True
            resolved_roles[rel] = role
            resolved_sources[rel] = source

    if persist_auto and dirty:
        with _kb_metadata_lock(kb_path):
            meta = _read_metadata_dict(kb_path)
            existing_roles = dict(meta.get("document_roles") or {}) if isinstance(meta.get("document_roles"), dict) else {}
            existing_sources = (
                dict(meta.get("document_role_sources") or {})
                if isinstance(meta.get("document_role_sources"), dict)
                else {}
            )
            # Preserve any concurrent manual overrides written while we inferred roles.
            merged_roles = dict(resolved_roles)
            merged_sources = dict(resolved_sources)
            for k, v in existing_roles.items():
                nk = _normalize_rel_path(str(k))
                if nk in merged_roles and existing_sources.get(k, existing_sources.get(nk)) == "manual":
                    merged_roles[nk] = normalize_doc_role(v)
                    merged_sources[nk] = "manual"
            meta["document_roles"] = merged_roles
            meta["document_role_sources"] = merged_sources
            _write_metadata_dict(kb_path, meta)
            resolved_roles = merged_roles
            resolved_sources = merged_sources

    if sync_hub:
        for rel, role in resolved_roles.items():
            sync_doc_role_to_hub(kb_path, rel, role)

    return resolved_roles, resolved_sources


def set_kb_document_role(
    kb_dir: Path,
    filename: str,
    role: str,
    *,
    manual: bool = True,
    doc_id: str | None = None,
) -> dict[str, Any]:
    """Persist a document's role in ``metadata.json`` and sync ``DocumentHub``."""
    clean_role = str(role or "").strip().lower()
    if clean_role not in VALID_DOC_ROLES:
        raise ValueError(
            f"Invalid doc_role {role!r}. Expected one of: {', '.join(sorted(VALID_DOC_ROLES))}."
        )
    kb_path = Path(kb_dir)
    norm_rel = _normalize_rel_path(filename)
    if not norm_rel:
        raise ValueError("filename is required")

    with _kb_metadata_lock(kb_path):
        meta = _read_metadata_dict(kb_path)
        roles = dict(meta.get("document_roles") or {}) if isinstance(meta.get("document_roles"), dict) else {}
        sources = (
            dict(meta.get("document_role_sources") or {})
            if isinstance(meta.get("document_role_sources"), dict)
            else {}
        )
        roles[norm_rel] = clean_role
        sources[norm_rel] = "manual" if manual else "auto"
        meta["document_roles"] = roles
        meta["document_role_sources"] = sources
        _write_metadata_dict(kb_path, meta)

    synced = sync_doc_role_to_hub(kb_path, norm_rel, clean_role, doc_id=doc_id)  # type: ignore[arg-type]
    all_roles, _ = resolve_kb_document_roles(kb_path, persist_auto=False, sync_hub=False)
    all_roles[norm_rel] = clean_role  # type: ignore[assignment]
    return {
        "filename": norm_rel,
        "doc_role": clean_role,
        "doc_role_source": "manual" if manual else "auto",
        "hub_synced_docs": synced,
        "pool_summary": summarize_kb_pools(all_roles),
    }


def relocate_kb_document_role(kb_dir: Path, old_rel: str, new_rel: str) -> None:
    """Keep persisted role overrides attached when a raw file or folder is moved."""
    kb_path = Path(kb_dir)
    old_norm = _normalize_rel_path(old_rel)
    new_norm = _normalize_rel_path(new_rel)
    if not old_norm or not new_norm or old_norm == new_norm:
        return
    with _kb_metadata_lock(kb_path):
        meta = _read_metadata_dict(kb_path)
        raw_roles = meta.get("document_roles")
        if not isinstance(raw_roles, dict):
            return
        raw_sources = meta.get("document_role_sources")
        sources = dict(raw_sources) if isinstance(raw_sources, dict) else {}
        roles = dict(raw_roles)
        changed = False
        prefix = f"{old_norm}/"
        for key in list(roles.keys()):
            norm_k = _normalize_rel_path(key)
            if norm_k == old_norm:
                val = roles.pop(key)
                roles[new_norm] = val
                if key in sources:
                    sources[new_norm] = sources.pop(key)
                changed = True
            elif norm_k.startswith(prefix):
                suffix = norm_k[len(prefix) :]
                updated_key = f"{new_norm}/{suffix}"
                val = roles.pop(key)
                roles[updated_key] = val
                if key in sources:
                    sources[updated_key] = sources.pop(key)
                changed = True
        if changed:
            meta["document_roles"] = roles
            meta["document_role_sources"] = sources
            _write_metadata_dict(kb_path, meta)


def remove_kb_document_role(kb_dir: Path, rel_path: str) -> None:
    """Drop persisted role metadata when a raw file or folder is deleted."""
    kb_path = Path(kb_dir)
    norm_rel = _normalize_rel_path(rel_path)
    if not norm_rel:
        return
    with _kb_metadata_lock(kb_path):
        meta = _read_metadata_dict(kb_path)
        raw_roles = meta.get("document_roles")
        if not isinstance(raw_roles, dict):
            return
        roles = dict(raw_roles)
        raw_sources = meta.get("document_role_sources")
        sources = dict(raw_sources) if isinstance(raw_sources, dict) else {}
        prefix = f"{norm_rel}/"
        removed = False
        for key in list(roles.keys()):
            norm_k = _normalize_rel_path(key)
            if norm_k == norm_rel or norm_k.startswith(prefix):
                roles.pop(key, None)
                sources.pop(key, None)
                sources.pop(norm_k, None)
                removed = True
        if removed:
            meta["document_roles"] = roles
            meta["document_role_sources"] = sources
            _write_metadata_dict(kb_path, meta)


def summarize_kb_pools(roles_by_file: Mapping[str, str]) -> dict[str, Any]:
    """Summarize role counts and whether dual-pool physical isolation is active."""
    counts = {"syllabus": 0, "past_exam": 0, "slides": 0, "textbook": 0}
    for role in roles_by_file.values():
        norm = normalize_doc_role(role)
        counts[norm] += 1
    exam_target_count = counts["syllabus"] + counts["past_exam"]
    reference_count = counts["textbook"] + counts["slides"]
    dual_pool_active = exam_target_count > 0 and reference_count > 0
    return {
        "counts": counts,
        "exam_target_count": exam_target_count,
        "reference_count": reference_count,
        "dual_pool_active": dual_pool_active,
        "total_files": sum(counts.values()),
    }


def role_badge_label(role: str, *, language: str = "en") -> str:
    lang = "zh" if str(language or "en").lower().startswith("zh") else "en"
    norm = normalize_doc_role(role)
    return ROLE_LABELS[lang][norm]


def format_pool_summary_line(pool_summary: Mapping[str, Any], *, language: str = "en") -> str:
    """Format a compact one-line pool summary for ``kb_files(action='list')``."""
    lang = "zh" if str(language or "en").lower().startswith("zh") else "en"
    counts = pool_summary.get("counts") or {}
    syl = int(counts.get("syllabus") or 0)
    exam = int(counts.get("past_exam") or 0)
    slides = int(counts.get("slides") or 0)
    book = int(counts.get("textbook") or 0)
    dual = bool(pool_summary.get("dual_pool_active"))
    if lang == "zh":
        status = "双池隔离已启用" if dual else "单池模式"
        return (
            f"文档角色汇总（{status}）："
            f"考纲 {syl} 份 · 真题 {exam} 份 · 讲义 {slides} 份 · 教材 {book} 份"
        )
    status = "dual-pool isolation active" if dual else "single-pool"
    return (
        f"Document pools ({status}): "
        f"syllabus {syl} · past_exam {exam} · slides {slides} · textbook {book}"
    )


__all__ = [
    "EXAM_TARGET_QUERY_RE",
    "EXAM_TARGET_ROLES",
    "REFERENCE_ROLES",
    "ROLE_LABELS",
    "VALID_DOC_ROLES",
    "DocRole",
    "DocRoleSource",
    "format_pool_summary_line",
    "infer_document_role",
    "infer_document_role_from_metadata",
    "is_exam_target_query",
    "load_stored_document_roles",
    "normalize_doc_role",
    "relocate_kb_document_role",
    "remove_kb_document_role",
    "resolve_doc_role_filter",
    "resolve_hub_document_roles",
    "resolve_kb_document_roles",
    "role_badge_label",
    "set_kb_document_role",
    "strip_exam_intent_framing",
    "summarize_kb_pools",
    "sync_doc_role_to_hub",
]
